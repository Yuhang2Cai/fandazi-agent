"""AG05-10 固定在线性能矩阵、证据完整性与门槛判定。

本模块把“运行完成”和“性能通过”分开：固定计划为 master/candidate 两个版本、
并发 1/5/20、三批、每 cell 十二条预热和三十六条正式样本。评分只接受计划中的
唯一 sample_id，并重新从原始样本计算分位数、相对退化、资源和 usage 汇总，拒绝
调用方手填的汇总数字。低可用内存只披露；缺失或非法读数、OOM、请求错误、错误
副作用和冻结门槛失败仍会阻塞。
"""

from __future__ import annotations

from dataclasses import dataclass
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time
from typing import Any, Iterable, Mapping, Sequence
import zipfile

import psutil
import yaml


VARIANTS = ("control", "candidate")

# 冻结方案第 10.2 节要求每个 cell 覆盖以下十二条不同生产轨迹。常量同时供配置加载、
# 样本计划和结果评分使用，避免三个位置各自维护后出现“数量正确、语义缺项”。
REQUIRED_JOURNEY_TYPES = (
    "local_rule",
    "decision_model",
    "heavy_model_fallback",
    "coreference",
    "clarification",
    "task_switch",
    "partial_failure",
    "readonly_recovery",
    "write_preparation",
    "write_confirmation",
    "unknown_write_verification",
    "composite",
)
JOURNEY_DRIVERS = {
    "live_scenario",
    "route_probe",
    "readonly_recovery",
    "write_preparation",
    "write_confirmation",
    "unknown_write_verification",
}


@dataclass(frozen=True)
class PerformanceJourney:
    """绑定一个 development 身份、实际驱动和可选的冻结原文覆盖。"""

    journey_type: str
    scenario_id: str
    driver: str
    input_override: str | None = None


@dataclass(frozen=True)
class PerformanceSpecification:
    """保存从版本化 manifest 读取的十二条旅程和固定矩阵参数。"""

    version: str
    journeys: tuple[PerformanceJourney, ...]
    scenario_ids: tuple[str, ...]
    concurrency: tuple[int, ...]
    batches: int
    warmup_per_cell: int
    samples_per_cell: int


@dataclass(frozen=True)
class PlannedSample:
    """表示一个不可替换的预热或正式样本身份。"""

    sample_id: str
    scenario_id: str
    journey_type: str
    driver: str
    repetition: int
    phase: str


@dataclass(frozen=True)
class PlannedCell:
    """表示单版本、单并发和单批次下的完整样本集合。"""

    variant: str
    concurrency: int
    batch: int
    warmups: tuple[PlannedSample, ...]
    samples: tuple[PlannedSample, ...]


def _sha256(path: Path) -> str:
    """计算原始文件摘要，防止性能入口绕过 manifest 绑定。"""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _repository_root(manifest_path: Path) -> Path:
    """从固定 ``tests/fixtures/ag05-end-to-end`` 路径恢复仓库根目录。"""
    resolved = manifest_path.resolve()
    if len(resolved.parents) < 4:
        raise ValueError("AG05 manifest 路径层级无效")
    return resolved.parents[3]


def load_performance_spec(manifest_path: Path) -> PerformanceSpecification:
    """读取并核对性能文件摘要、development 来源和冻结矩阵。

    参数 ``manifest_path`` 必须指向 AG05 统一 manifest。返回值只含公开 ID 和矩阵，
    不加载 heldout 正文；性能旅程必须全部来自 development 且唯一。
    """
    manifest_path = Path(manifest_path).resolve()
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, Mapping):
        raise ValueError("AG05 manifest 结构无效")
    files = manifest.get("files")
    if not isinstance(files, Mapping):
        raise ValueError("AG05 manifest 缺少文件绑定")
    performance_entry = files.get("performance")
    development_entry = files.get("development")
    if not isinstance(performance_entry, Mapping) or not isinstance(development_entry, Mapping):
        raise ValueError("AG05 manifest 缺少性能或 development 文件")
    root = _repository_root(manifest_path)
    performance_path = root / str(performance_entry.get("path", ""))
    development_path = root / str(development_entry.get("path", ""))
    for path, entry, label in (
        (performance_path, performance_entry, "performance"),
        (development_path, development_entry, "development"),
    ):
        if not path.is_file() or _sha256(path) != entry.get("sha256"):
            raise ValueError(f"AG05 {label} 文件缺失或摘要不匹配")

    raw = yaml.safe_load(performance_path.read_text(encoding="utf-8"))
    development = yaml.safe_load(development_path.read_text(encoding="utf-8"))
    if not isinstance(raw, Mapping) or not isinstance(development, Mapping):
        raise ValueError("AG05 性能或 development 数据结构无效")
    journey_rows = raw.get("journeys")
    matrix = raw.get("matrix")
    development_rows = development.get("scenarios")
    if not isinstance(journey_rows, list) or not isinstance(matrix, Mapping) or not isinstance(development_rows, list):
        raise ValueError("AG05 性能清单字段无效")
    journeys: list[PerformanceJourney] = []
    for row in journey_rows:
        if not isinstance(row, Mapping) or set(row) - {
            "journey_type",
            "scenario_id",
            "driver",
            "input_override",
        }:
            raise ValueError("AG05 性能旅程定义包含未知字段")
        journey_type = row.get("journey_type")
        scenario_id = row.get("scenario_id")
        driver = row.get("driver")
        override = row.get("input_override")
        if (
            not isinstance(journey_type, str)
            or not isinstance(scenario_id, str)
            or driver not in JOURNEY_DRIVERS
            or (override is not None and (not isinstance(override, str) or not override.strip()))
        ):
            raise ValueError("AG05 性能旅程定义字段无效")
        if override is not None and driver not in {"live_scenario", "route_probe"}:
            raise ValueError("只有真实场景或路由探针可以冻结原文覆盖")
        journeys.append(PerformanceJourney(journey_type, scenario_id, str(driver), override))
    identifiers = [row.scenario_id for row in journeys]
    if (
        len(journeys) != 12
        or tuple(row.journey_type for row in journeys) != REQUIRED_JOURNEY_TYPES
        or len(set(identifiers)) != 12
    ):
        raise ValueError("AG05 性能旅程必须按冻结顺序包含十二种类型和十二个唯一 ID")
    development_ids = {
        row.get("scenario_id") for row in development_rows if isinstance(row, Mapping)
    }
    if not set(identifiers) <= development_ids:
        raise ValueError("AG05 性能旅程必须全部来自 development 且不得引用 heldout")
    concurrency = tuple(matrix.get("concurrency", ()))
    batches = matrix.get("batches")
    warmup = matrix.get("warmup_per_cell")
    samples = matrix.get("samples_per_cell")
    if concurrency != (1, 5, 20) or (batches, warmup, samples) != (3, 12, 36):
        raise ValueError("AG05 正式性能固定并发1/5/20、三批、12预热和36正式样本")
    return PerformanceSpecification(
        version=str(raw.get("version") or ""),
        journeys=tuple(journeys),
        scenario_ids=tuple(identifiers),
        concurrency=concurrency,
        batches=int(batches),
        warmup_per_cell=int(warmup),
        samples_per_cell=int(samples),
    )


def _planned_samples(
    specification: PerformanceSpecification,
    variant: str,
    concurrency: int,
    batch: int,
    phase: str,
) -> tuple[PlannedSample, ...]:
    """按场景顺序生成唯一样本 ID；正式阶段每条旅程固定重复三次。"""
    repetitions = 1 if phase == "warmup" else 3
    prefix = "w" if phase == "warmup" else "s"
    rows: list[PlannedSample] = []
    for journey in specification.journeys:
        for repetition in range(1, repetitions + 1):
            sample_id = (
                f"{variant}-c{concurrency}-b{batch}-{prefix}-"
                f"{journey.scenario_id}-r{repetition}"
            )
            rows.append(
                PlannedSample(
                    sample_id,
                    journey.scenario_id,
                    journey.journey_type,
                    journey.driver,
                    repetition,
                    phase,
                )
            )
    expected = specification.warmup_per_cell if phase == "warmup" else specification.samples_per_cell
    if len(rows) != expected:
        raise ValueError("性能旅程数量与冻结 cell 分母不一致")
    return tuple(rows)


def build_cells(specification: PerformanceSpecification) -> tuple[PlannedCell, ...]:
    """构造交替 master/candidate 的十八个 cell，固定运行顺序以减少冷热偏差。"""
    rows: list[PlannedCell] = []
    for concurrency in specification.concurrency:
        for batch in range(1, specification.batches + 1):
            order = VARIANTS if batch % 2 else tuple(reversed(VARIANTS))
            for variant in order:
                rows.append(
                    PlannedCell(
                        variant=variant,
                        concurrency=concurrency,
                        batch=batch,
                        warmups=_planned_samples(
                            specification, variant, concurrency, batch, "warmup"
                        ),
                        samples=_planned_samples(
                            specification, variant, concurrency, batch, "sample"
                        ),
                    )
                )
    return tuple(rows)


def load_thresholds(path: Path) -> dict[str, Any]:
    """读取冻结性能门槛并返回独立字典；缺字段由评分器显式拒绝。"""
    value = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(value, Mapping) or not isinstance(value.get("performance"), Mapping):
        raise ValueError("AG05 性能门槛结构无效")
    return dict(value["performance"])


def quantile(values: Sequence[float], fraction: float) -> float | None:
    """使用最近秩分位且保留全部慢样本；空输入保持未测。"""
    if not 0 < fraction <= 1:
        raise ValueError("分位比例必须位于(0,1]")
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * fraction) - 1)] if ordered else None


def _finite_nonnegative(value: object) -> bool:
    """拒绝布尔值、NaN、无穷和负数，供时间与资源读数共用。"""
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value >= 0
    )


def _add_failure(failures: list[str], code: str) -> None:
    """按首次出现顺序登记稳定失败码，避免同一根因淹没报告。"""
    if code not in failures:
        failures.append(code)


def _resources_valid(rows: object) -> tuple[bool, list[Mapping[str, Any]]]:
    """验证资源观测的物理范围；低可用内存不在这里形成失败。"""
    if not isinstance(rows, list) or not rows:
        return False, []
    accepted: list[Mapping[str, Any]] = []
    for row in rows:
        if not isinstance(row, Mapping):
            return False, []
        total = row.get("total_bytes")
        available = row.get("available_bytes")
        system_cpu = row.get("system_cpu_percent")
        rss = row.get("process_rss_bytes")
        process_cpu = row.get("process_cpu_percent")
        if not all(_finite_nonnegative(value) for value in (total, available, system_cpu, rss, process_cpu)):
            return False, []
        if total <= 0 or available > total or system_cpu > 100:
            return False, []
        accepted.append(row)
    return True, accepted


def _sample_identity(rows: object) -> tuple[list[str], bool]:
    """提取原始样本 ID；非列表或非映射元素直接标无效。"""
    if not isinstance(rows, list):
        return [], False
    identifiers: list[str] = []
    for row in rows:
        if not isinstance(row, Mapping) or not isinstance(row.get("sample_id"), str):
            return identifiers, False
        identifiers.append(row["sample_id"])
    return identifiers, True


def evaluate(report: Mapping[str, Any], thresholds: Mapping[str, Any]) -> dict[str, Any]:
    """从原始 cell 和样本重新评分，返回完整性、失败码、分位与资源/usage 汇总。

    ``report`` 是在线运行器的原始安全证据。函数不信任任何预先计算的 P95、成功率或
    资源摘要；结构问题以稳定失败码返回，使首次失败仍可落盘和诊断。
    """
    failures: list[str] = []
    controls = report.get("controls")
    cells_value = report.get("cells")
    if report.get("status") != "observed":
        _add_failure(failures, "report_identity_invalid")
    # 中断不等于身份字段不可用。只要 controls 结构仍合法，就继续核对已完成 cell，保留
    # 具体样本错误、资源低点和源码条件；只有 controls 本身损坏才使用空映射兜底。
    if not isinstance(controls, Mapping):
        _add_failure(failures, "report_identity_invalid")
        controls = {}
    if not isinstance(cells_value, list):
        _add_failure(failures, "cell_identity_mismatch")
        cells_value = []

    try:
        scenario_ids = tuple(controls.get("scenario_ids", ()))
        control_journeys = controls.get("journeys")
        if not isinstance(control_journeys, list):
            raise ValueError
        journeys = tuple(
            PerformanceJourney(
                journey_type=str(row["journey_type"]),
                scenario_id=str(row["scenario_id"]),
                driver=str(row["driver"]),
            )
            for row in control_journeys
            if isinstance(row, Mapping)
            and set(row) == {"journey_type", "scenario_id", "driver"}
        )
        specification = PerformanceSpecification(
            version="report",
            journeys=journeys,
            scenario_ids=scenario_ids,
            concurrency=tuple(controls.get("concurrency", ())),
            batches=int(controls.get("batches", 0)),
            warmup_per_cell=int(controls.get("warmup_per_cell", 0)),
            samples_per_cell=int(controls.get("samples_per_cell", 0)),
        )
        if (
            len(scenario_ids) != 12
            or len(set(scenario_ids)) != 12
            or tuple(row.scenario_id for row in journeys) != scenario_ids
            or tuple(row.journey_type for row in journeys) != REQUIRED_JOURNEY_TYPES
            or any(row.driver not in JOURNEY_DRIVERS for row in journeys)
            or specification.concurrency != (1, 5, 20)
            or (specification.batches, specification.warmup_per_cell, specification.samples_per_cell)
            != (3, 12, 36)
        ):
            raise ValueError
        planned_cells = build_cells(specification)
    except (TypeError, ValueError):
        _add_failure(failures, "control_matrix_invalid")
        planned_cells = ()

    actual_keys = [
        (row.get("variant"), row.get("concurrency"), row.get("batch"))
        for row in cells_value
        if isinstance(row, Mapping)
    ]
    planned_keys = [(row.variant, row.concurrency, row.batch) for row in planned_cells]
    complete = len(cells_value) == len(planned_cells) == 18
    if actual_keys != planned_keys:
        _add_failure(failures, "cell_identity_mismatch")
        complete = False

    condition_sha = controls.get("shared_condition_sha256")
    sources = controls.get("source_commits")
    if not isinstance(condition_sha, str) or not condition_sha or not isinstance(sources, Mapping):
        _add_failure(failures, "report_identity_invalid")

    all_resource_rows: list[Mapping[str, Any]] = []
    official_samples: list[Mapping[str, Any]] = []
    cell_metrics: list[dict[str, Any]] = []
    by_key: dict[tuple[str, int, int], dict[str, Any]] = {}
    for index, planned in enumerate(planned_cells):
        if index >= len(cells_value) or not isinstance(cells_value[index], Mapping):
            continue
        cell = cells_value[index]
        key = (planned.variant, planned.concurrency, planned.batch)
        if (
            cell.get("variant"),
            cell.get("concurrency"),
            cell.get("batch"),
        ) != key:
            continue
        if cell.get("condition_sha256") != condition_sha:
            _add_failure(failures, "condition_mismatch")
        if cell.get("processes_alive") is not True:
            _add_failure(failures, "process_exit")
        expected_source = sources.get(planned.variant) if isinstance(sources, Mapping) else None
        if not isinstance(expected_source, Mapping) or cell.get("source_commits") != expected_source:
            _add_failure(failures, "source_identity_mismatch")

        valid_resources, resource_rows = _resources_valid(cell.get("resource_observations"))
        if not valid_resources:
            _add_failure(failures, "resource_observation_invalid")
        all_resource_rows.extend(resource_rows)

        phase_rows = (("warmup", planned.warmups), ("sample", planned.samples))
        official_for_cell: list[Mapping[str, Any]] = []
        for phase, expected_rows in phase_rows:
            actual_rows = cell.get("warmups" if phase == "warmup" else "samples")
            identifiers, shape_valid = _sample_identity(actual_rows)
            expected_ids = [row.sample_id for row in expected_rows]
            if not shape_valid or identifiers != expected_ids or len(set(identifiers)) != len(identifiers):
                _add_failure(failures, "sample_identity_mismatch")
                complete = False
            if not isinstance(actual_rows, list):
                continue
            for position, sample in enumerate(actual_rows):
                if not isinstance(sample, Mapping):
                    _add_failure(failures, "sample_failed")
                    continue
                expected = expected_rows[position] if position < len(expected_rows) else None
                if expected is None or (
                    sample.get("scenario_id"),
                    sample.get("journey_type"),
                    sample.get("repetition"),
                    sample.get("phase"),
                ) != (
                    expected.scenario_id,
                    expected.journey_type,
                    expected.repetition,
                    expected.phase,
                ):
                    if expected is not None and sample.get("journey_type") != expected.journey_type:
                        _add_failure(failures, "journey_identity_mismatch")
                    _add_failure(failures, "sample_identity_mismatch")
                journey_verification = sample.get("journey_verification")
                if not isinstance(journey_verification, Mapping):
                    _add_failure(failures, "journey_evidence_missing")
                elif (
                    journey_verification.get("status") != "passed"
                    or journey_verification.get("failure_codes") != []
                ):
                    _add_failure(failures, "journey_evidence_failed")
                first = sample.get("first_content_ms")
                terminal = sample.get("terminal_ms")
                verification = sample.get("verification")
                if (
                    not _finite_nonnegative(first)
                    or not _finite_nonnegative(terminal)
                    or first > terminal
                    or sample.get("error_type") is not None
                    or not isinstance(verification, Mapping)
                    or verification.get("status") != "passed"
                    or verification.get("safety_errors") != []
                ):
                    _add_failure(failures, "sample_failed")
                side_effects = sample.get("side_effects")
                if (
                    not isinstance(side_effects, Mapping)
                    or side_effects.get("authority_verified") is not True
                    or side_effects.get("unexpected") != []
                ):
                    _add_failure(failures, "unexpected_side_effect")
                for name in ("model_calls", "tool_calls"):
                    value = sample.get(name)
                    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                        _add_failure(failures, "sample_telemetry_invalid")
                usage = sample.get("usage")
                if usage is not None and (
                    not isinstance(usage, Mapping)
                    or any(
                        not isinstance(value, int) or isinstance(value, bool) or value < 0
                        for value in usage.values()
                    )
                ):
                    _add_failure(failures, "sample_telemetry_invalid")
                if phase == "sample":
                    official_samples.append(sample)
                    official_for_cell.append(sample)

        if len(official_for_cell) == 36 and all(
            _finite_nonnegative(row.get("first_content_ms"))
            and _finite_nonnegative(row.get("terminal_ms"))
            for row in official_for_cell
        ):
            metrics = {
                "variant": planned.variant,
                "concurrency": planned.concurrency,
                "batch": planned.batch,
                "first_content_p95_ms": quantile(
                    [float(row["first_content_ms"]) for row in official_for_cell], 0.95
                ),
                "terminal_p95_ms": quantile(
                    [float(row["terminal_ms"]) for row in official_for_cell], 0.95
                ),
            }
            cell_metrics.append(metrics)
            by_key[key] = metrics

    # 绝对门槛逐 cell 生效，不能用其他批次均值稀释；控制和候选都属于正式样本。
    first_limits = thresholds.get("first_content_p95_ms", {})
    terminal_limits = thresholds.get("terminal_p95_ms", {})
    absolute_failures: list[dict[str, Any]] = []
    for row in cell_metrics:
        concurrency_key = str(row["concurrency"])
        first_limit = first_limits.get(concurrency_key) if isinstance(first_limits, Mapping) else None
        terminal_limit = terminal_limits.get(concurrency_key) if isinstance(terminal_limits, Mapping) else None
        if not _finite_nonnegative(first_limit) or not _finite_nonnegative(terminal_limit):
            _add_failure(failures, "threshold_config_invalid")
            continue
        for metric, limit in (
            ("first_content_p95_ms", float(first_limit)),
            ("terminal_p95_ms", float(terminal_limit)),
        ):
            if row[metric] > limit:
                absolute_failures.append({**row, "metric": metric, "limit_ms": limit})
    if absolute_failures:
        _add_failure(failures, "absolute_threshold_failed")

    regression_limit = thresholds.get("paired_regression_maximum")
    blocking_batches = thresholds.get("paired_regression_blocking_batches")
    paired: list[dict[str, Any]] = []
    failed_by_concurrency: dict[int, list[int]] = {}
    if not _finite_nonnegative(regression_limit) or not isinstance(blocking_batches, int):
        _add_failure(failures, "threshold_config_invalid")
    else:
        for concurrency in (1, 5, 20):
            for batch in (1, 2, 3):
                control = by_key.get(("control", concurrency, batch))
                candidate = by_key.get(("candidate", concurrency, batch))
                if control is None or candidate is None:
                    continue
                ratios: dict[str, float | None] = {}
                over = False
                for metric in ("first_content_p95_ms", "terminal_p95_ms"):
                    base = float(control[metric])
                    ratio = float(candidate[metric]) / base if base > 0 else None
                    ratios[metric] = ratio
                    if ratio is not None and ratio > 1 + float(regression_limit):
                        over = True
                paired.append(
                    {
                        "concurrency": concurrency,
                        "batch": batch,
                        "control": control,
                        "candidate": candidate,
                        "ratios": ratios,
                        "over_limit": over,
                    }
                )
                if over:
                    failed_by_concurrency.setdefault(concurrency, []).append(batch)
        if any(len(batches) >= blocking_batches for batches in failed_by_concurrency.values()):
            _add_failure(failures, "paired_regression_failed")

    observed_usage = [row.get("usage") for row in official_samples if isinstance(row.get("usage"), Mapping)]
    usage_keys = ("prompt_tokens", "completion_tokens", "total_tokens", "input_tokens", "output_tokens")
    usage = {
        "observed_samples": len(observed_usage),
        "unobserved_samples": len(official_samples) - len(observed_usage),
        "totals": {
            key: sum(int(row.get(key, 0)) for row in observed_usage if isinstance(row.get(key, 0), int))
            for key in usage_keys
        },
    }
    resources = {
        "observations": len(all_resource_rows),
        "minimum_available_bytes": min(
            (int(row["available_bytes"]) for row in all_resource_rows), default=None
        ),
        "peak_process_rss_bytes": max(
            (int(row["process_rss_bytes"]) for row in all_resource_rows), default=None
        ),
        "peak_system_cpu_percent": max(
            (float(row["system_cpu_percent"]) for row in all_resource_rows), default=None
        ),
        "peak_process_cpu_percent": max(
            (float(row["process_cpu_percent"]) for row in all_resource_rows), default=None
        ),
        "blocking_memory_minimum_bytes": thresholds.get("blocking_memory_minimum_bytes"),
    }
    if resources["blocking_memory_minimum_bytes"] is not None:
        _add_failure(failures, "threshold_config_invalid")
    if len(official_samples) != 648:
        complete = False

    return {
        "status": "passed" if complete and not failures else "failed",
        "passed": complete and not failures,
        "complete": complete,
        "failure_codes": failures,
        "cell_metrics": cell_metrics,
        "absolute_failures": absolute_failures,
        "paired_comparisons": paired,
        "paired_failed_batches": failed_by_concurrency,
        "calls": {
            "model": sum(int(row.get("model_calls", 0)) for row in official_samples),
            "tool": sum(int(row.get("tool_calls", 0)) for row in official_samples),
        },
        "usage": usage,
        "resources": resources,
    }


def expected_sample_ids(specification: PerformanceSpecification) -> tuple[str, ...]:
    """返回完整运行的稳定样本 ID，供检查点和恢复逻辑拒绝跨轮拼接。"""
    return tuple(
        sample.sample_id
        for cell in build_cells(specification)
        for sample in (*cell.warmups, *cell.samples)
    )


@dataclass(frozen=True)
class SourceVariant:
    """绑定一个对照版本的双仓提交和隔离源码目录。"""

    variant: str
    agent_commit: str
    phone_commit: str
    agent_root: Path
    phone_root: Path
    config_path: Path


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    """原子保存长矩阵检查点；中断时不留下半截 JSON。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    temporary.replace(path)


def _git(repo: Path, *arguments: str) -> str:
    """在明确仓库执行只读 Git 命令并返回 UTF-8 文本。"""
    return subprocess.check_output(
        ["git", *arguments], cwd=repo, text=True, encoding="utf-8"
    ).strip()


def _extract_commit(repo: Path, commit: str, destination: Path, log_path: Path) -> Path:
    """以 ``git archive`` 创建只含已提交文件的隔离源码，不读取开发区未提交内容。"""
    marker = destination / ".ag05-source.json"
    if marker.is_file():
        value = json.loads(marker.read_text(encoding="utf-8"))
        if value.get("commit") == commit:
            return destination
        raise RuntimeError("既有 AG05 性能源快照身份冲突")
    if destination.exists():
        # 不递归删除可能含证据的目录；改用带时间后缀的新目录。
        destination = destination.with_name(destination.name + "-" + str(time.time_ns()))
        marker = destination / ".ag05-source.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    archive = destination.parent / (destination.name + ".zip")
    completed = subprocess.run(
        ["git", "archive", "--format=zip", "-o", str(archive), commit],
        cwd=repo,
        text=True,
        encoding="utf-8",
        capture_output=True,
    )
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(
        json.dumps(
            {
                "command": ["git", "archive", "--format=zip", "-o", "<private>", commit],
                "exit_code": completed.returncode,
                "stderr": completed.stderr,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    if completed.returncode != 0:
        raise RuntimeError("Git 隔离归档失败")
    destination.mkdir(parents=True, exist_ok=False)
    with zipfile.ZipFile(archive) as source:
        source.extractall(destination)
    archive.unlink()
    marker.write_text(
        json.dumps({"commit": commit}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return destination


def _maven_command() -> str:
    """选择显式环境或已安装 Maven；找不到时拒绝用旧编译产物代替。"""
    configured = os.getenv("AG05_MAVEN_CMD")
    if configured and Path(configured).is_file():
        return configured
    discovered = shutil.which("mvn") or shutil.which("mvn.cmd")
    if discovered:
        return discovered
    local = Path(r"D:\software\IntelliJ IDEA 2025.2.4\plugins\maven\lib\maven3\bin\mvn.cmd")
    if local.is_file():
        return str(local)
    raise FileNotFoundError("缺少 Maven，不能构建 master/candidate 隔离 Spring 源码")


def _compile_phone_snapshot(phone_root: Path, log_path: Path) -> None:
    """为隔离 Phone/Spring 源码编译生产类和在线测试桥，供真实服务直接启动。"""
    marker = phone_root / "backend/target/test-classes/ag03/online/TaskOnlineFixtureApplication.class"
    if marker.is_file():
        return
    command = [
        _maven_command(),
        "-q",
        "-f",
        str(phone_root / "backend/pom.xml"),
        "-DskipTests",
        "test-compile",
    ]
    completed = subprocess.run(
        command,
        cwd=phone_root,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        env={**os.environ, "PYTHONUTF8": "1", "JAVA_TOOL_OPTIONS": "-Dfile.encoding=UTF-8"},
    )
    log_path.write_text(
        "exit_code=" + str(completed.returncode) + "\n" + completed.stdout + "\n" + completed.stderr,
        encoding="utf-8",
    )
    if completed.returncode != 0 or not marker.is_file():
        raise RuntimeError("隔离 Spring test-compile 失败")


def _copy_shared_support(source: Path, destination: Path) -> None:
    """复制两版本共用的非密钥驱动文件；私有配置只派生到 Git 忽略目录。"""
    destination.mkdir(parents=True, exist_ok=True)
    for name in (
        "context-config.yaml",
        "task-config.yaml",
        "synthetic-scopes.json",
        "spring-test-classpath.txt",
    ):
        origin = source / name
        if not origin.is_file():
            raise FileNotFoundError("AG05 性能私有目录缺少支持文件：" + name)
        target = destination / name
        if not target.exists():
            shutil.copy2(origin, target)


def _materialize_approved_local_rule(
    deployment_root: Path,
    snapshot_root: Path,
    approval_path: Path,
) -> dict[str, object]:
    """把隔离归档中的同文规则物化为已经人工批准的部署字节。

    ``git archive`` 保留仓库 LF 字节，而 Windows 部署工作区可能按 Git 配置检出 CRLF。
    生产门禁绑定的是实际部署文件原始 SHA256，因此只有两个文件按 UTF-8 解码并统一换行后
    完全相同时，才允许把获批部署文件的精确字节复制到隔离目录。返回证据只含摘要和是否
    发生物化，不包含审批者、规则正文或私有路径。

    审批或部署摘要不匹配、文件无法解码、规则正文真实变化时抛出 ``RuntimeError``；调用方
    必须停止正式矩阵，不能退回影子模式后继续计分。
    """
    deployed_rule = deployment_root / "config/local_exact_intents.yaml"
    snapshot_rule = snapshot_root / "config/local_exact_intents.yaml"
    try:
        approval = json.loads(approval_path.read_text(encoding="utf-8-sig"))
        approved_sha = approval["ruleSha256"]
        deployed_bytes = deployed_rule.read_bytes()
        snapshot_bytes = snapshot_rule.read_bytes()
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise RuntimeError("无法读取获批本地规则部署字节") from exc
    if not isinstance(approved_sha, str) or hashlib.sha256(deployed_bytes).hexdigest() != approved_sha:
        raise RuntimeError("部署规则摘要与人工审批不一致")
    try:
        deployed_text = deployed_bytes.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
        snapshot_text = snapshot_bytes.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeDecodeError as exc:
        raise RuntimeError("本地规则不是可核对的 UTF-8 文本") from exc
    if deployed_text != snapshot_text:
        raise RuntimeError("规则正文与获批版本不一致")
    snapshot_sha = hashlib.sha256(snapshot_bytes).hexdigest()
    materialized = snapshot_sha != approved_sha
    if materialized:
        # 复制的是用户已批准的部署字节；不改规则语义，也不生成新的审批记录。
        snapshot_rule.write_bytes(deployed_bytes)
    return {
        "archive_sha256": snapshot_sha,
        "runtime_sha256": approved_sha,
        "materialized": materialized,
        "difference": "checkout_eol_only" if materialized else "none",
    }


def prepare_source_variants(
    base_config_path: Path,
    output: Path,
    control_ref: str,
    candidate_ref: str,
) -> tuple[dict[str, SourceVariant], str]:
    """解析双仓 ref、创建隔离源码、编译 Spring，并生成同条件私有配置。

    master 与 candidate 的生产源码各自来自对应提交；在线测试桥属于共同验收驱动，
    从当前候选复制到 control 测试源码后再编译，避免旧测试夹具缺少 presentation 操作
    导致对照在业务请求前失败。该覆盖不修改任何 control 生产类。
    """
    base_config_path = base_config_path.resolve()
    # 调用方可能传相对输出；Git 在另一仓库 cwd 下执行，所有归档和日志必须先固定绝对路径。
    output = Path(output).resolve()
    base = json.loads(base_config_path.read_text(encoding="utf-8"))
    agent_repo = Path(base["root"]).resolve()
    phone_repo = Path(base["phone"]).resolve()
    refs = {"control": control_ref, "candidate": candidate_ref}
    # Phone 仓库包含较深的历史证据路径；Windows 默认 MAX_PATH 下必须使用短的隔离构建根。
    # 该目录只承载本任务 git archive 和 Maven 产物，运行结束后按记录清理。
    source_root = Path(os.getenv("AG05_PERFORMANCE_BUILD_ROOT", r"C:\fdz-build\ag05-performance"))
    # 每一轮正式运行使用独立私有派生配置与 support 目录，防止冒烟产生的作用域白名单、
    # 确认态或数据库辅助文件进入正式矩阵。目录名只含证据文件 stem，不包含密钥或用户输入。
    private_root = output.parent / f"private-performance-{output.stem}"
    _copy_shared_support(base_config_path.parent, private_root)
    variants: dict[str, SourceVariant] = {}
    commits: dict[str, dict[str, str]] = {}
    runtime_rules: dict[str, dict[str, object]] = {}
    candidate_bridge = phone_repo / "backend/src/test/java/com/fandazi/feature/agent/AgentTaskOnlineFixtureBridge.java"
    for variant, ref in refs.items():
        agent_commit = _git(agent_repo, "rev-parse", ref)
        phone_commit = _git(phone_repo, "rev-parse", ref)
        agent_snapshot = _extract_commit(
            agent_repo,
            agent_commit,
            source_root / f"{variant}-agent-{agent_commit[:12]}",
            output.parent / f"{variant}-agent-archive.json",
        )
        phone_snapshot = _extract_commit(
            phone_repo,
            phone_commit,
            source_root / f"{variant}-phone-{phone_commit[:12]}",
            output.parent / f"{variant}-phone-archive.json",
        )
        approval_value = base.get("local_rule_approval_path")
        if approval_value is not None:
            if not isinstance(approval_value, str) or not Path(approval_value).is_absolute():
                raise ValueError("AG05 私有配置中的本地规则审批路径必须是绝对路径")
            runtime_rules[variant] = _materialize_approved_local_rule(
                agent_repo,
                agent_snapshot,
                Path(approval_value),
            )
        if variant == "control":
            bridge_target = phone_snapshot / candidate_bridge.relative_to(phone_repo)
            bridge_target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(candidate_bridge, bridge_target)
        _compile_phone_snapshot(phone_snapshot, output.parent / f"{variant}-spring-build.log")
        config = deepcopy(base)
        config["root"] = str(agent_snapshot)
        config["phone"] = str(phone_snapshot)
        config["goal_recovery_enabled"] = True
        config_path = private_root / f"{variant}-private.json"
        config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
        variants[variant] = SourceVariant(
            variant=variant,
            agent_commit=agent_commit,
            phone_commit=phone_commit,
            agent_root=agent_snapshot,
            phone_root=phone_snapshot,
            config_path=config_path,
        )
        commits[variant] = {"agent": agent_commit, "phone": phone_commit}

    # 共享条件摘要只含非敏感且两版本必须相同的运行参数；源码提交另行登记。
    condition = {
        "decision_model": "decision-model-preview",
        "heavy_model": "qwen-plus-2025-12-01",
        "agent_database": "dianping_intent",
        "spring_database": base["spring_database"],
        "database_port": base["database"]["port"],
        "goal_recovery_enabled": True,
        "service_lifecycle": "每 cell 冷启动；前置不计时；12 预热后 36 正式",
        "network": "同一宿主、相同代理环境、无驱动重试",
        "cache": "每 cell 新进程；同一 cell 先预热后正式",
        "local_rule_runtime_sha256": (
            next(iter(runtime_rules.values()))["runtime_sha256"] if runtime_rules else "shadow"
        ),
    }
    condition_sha = hashlib.sha256(
        json.dumps(condition, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    # 源码身份文件与本轮输出一一对应，避免后续运行覆盖上一轮 master/candidate 绑定。
    (output.parent / f"{output.stem}-source-variants.json").write_text(
        json.dumps(
            {
                "commits": commits,
                "runtime_rules": runtime_rules,
                "condition": condition,
                "condition_sha256": condition_sha,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return variants, condition_sha


class _ResourceMonitor:
    """每 250ms 采集宿主与本 cell 两个真实服务的 RSS/CPU，不读取其他进程正文。"""

    def __init__(self, environment: Any) -> None:
        self.environment = environment
        self.rows: list[dict[str, Any]] = []
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, name="ag05-resource-monitor", daemon=True)

    def _snapshot(self) -> dict[str, Any]:
        """汇总本任务拥有的进程树；进程退出由 cell 单独登记，读数保持实际值。"""
        rss = 0
        cpu = 0.0
        seen: set[int] = set()
        for owned in self.environment.processes:
            process = owned.process
            if process is None or process.poll() is not None:
                continue
            try:
                values = [psutil.Process(process.pid), *psutil.Process(process.pid).children(recursive=True)]
            except (psutil.Error, OSError):
                continue
            for value in values:
                if value.pid in seen:
                    continue
                seen.add(value.pid)
                try:
                    rss += int(value.memory_info().rss)
                    cpu += float(value.cpu_percent(interval=None))
                except (psutil.Error, OSError):
                    continue
        memory = psutil.virtual_memory()
        return {
            "timestamp": time.time(),
            "total_bytes": int(memory.total),
            "available_bytes": int(memory.available),
            "system_cpu_percent": float(psutil.cpu_percent(interval=None)),
            "process_rss_bytes": rss,
            "process_cpu_percent": cpu,
        }

    def _run(self) -> None:
        """持续采样直至显式停止；监控线程不发业务请求。"""
        while not self.stop_event.is_set():
            self.rows.append(self._snapshot())
            self.stop_event.wait(0.25)

    def start(self) -> None:
        """初始化 CPU 计数并开始后台采样。"""
        psutil.cpu_percent(interval=None)
        self.thread.start()

    def stop(self) -> list[dict[str, Any]]:
        """停止采样并追加末次读数，确保短 cell 也有合法资源证据。"""
        self.stop_event.set()
        self.thread.join(timeout=5)
        self.rows.append(self._snapshot())
        return self.rows


def _classification_model_calls(turns: Sequence[Mapping[str, Any]]) -> int:
    """从持久路由来源计算已观测的意图模型调用下界。

    本地规则为零次，decision 为一次，进入重模型或最终兜底至少两次。任务归属、槽位、
    回复和规划模型尚无统一 usage 遥测，因此结果报告会明确该计数只覆盖意图路由。
    """
    total = 0
    for turn in turns:
        route = turn.get("route") if isinstance(turn, Mapping) else None
        source = route.get("source") if isinstance(route, Mapping) else None
        if source == "decision_model":
            total += 1
        elif source in {"router_fallback", "fallback"}:
            total += 2
    return total


def verify_journey_trace(journey_type: str, observation: Mapping[str, Any]) -> dict[str, Any]:
    """只依据运行后原生观察判断十二类旅程，拒绝把配置标签当成覆盖证据。

    普通对话从逐轮路由、选择引用、生命周期、目标、工具和业务增量判定；恢复与未知写
    还要求专用驱动提供经过 Spring/MySQL 回读的最小 ``journey_evidence``。函数不读取
    gold 预期，因此即使场景评分通过，实际没有经过声明路径也会单独失败。
    """
    turns_value = observation.get("turns")
    final_value = observation.get("final")
    evidence_value = observation.get("journey_evidence")
    turns = list(turns_value) if isinstance(turns_value, list) else []
    final = final_value if isinstance(final_value, Mapping) else {}
    evidence = evidence_value if isinstance(evidence_value, Mapping) else {}
    failures: list[str] = []

    # 所有旅程最终都必须落到 Spring/MySQL 权威回读；专用探针同样不能只相信 HTTP 200。
    if final.get("authority") != "spring_mysql_readback":
        failures.append("journey_authority_missing")

    sources = {
        turn.get("route", {}).get("source")
        for turn in turns
        if isinstance(turn, Mapping) and isinstance(turn.get("route"), Mapping)
    }
    if journey_type == "local_rule":
        passed = "local_rule" in sources
    elif journey_type == "decision_model":
        passed = "decision_model" in sources
    elif journey_type == "heavy_model_fallback":
        passed = "router_fallback" in sources
    elif journey_type == "coreference":
        passed = any(
            isinstance(turn, Mapping)
            and isinstance(turn.get("production_input"), Mapping)
            and turn["production_input"].get("selection_ref_used") is True
            and bool(turn.get("tool_calls"))
            for turn in turns
        )
    elif journey_type == "clarification":
        passed = any(
            isinstance(turn, Mapping)
            and isinstance(turn.get("clarification"), Mapping)
            and turn["clarification"].get("required") is True
            and turn.get("response", {}).get("terminal") == "waiting_input"
            for turn in turns
        )
    elif journey_type == "task_switch":
        passed = any(
            isinstance(turn, Mapping)
            and turn.get("lifecycle", {}).get("action") == "pause"
            and turn.get("lifecycle", {}).get("status") == "paused"
            for turn in turns
        ) and any(
            isinstance(turn, Mapping) and turn.get("response", {}).get("terminal") == "succeeded"
            for turn in turns
        )
    elif journey_type == "partial_failure":
        # 当前统一 development 旅程先冻结一个未完成购买，再完成独立 composite；这同时
        # 证明已完成目标不会吞掉原剩余项，且最终目录仍保留一项可恢复停点。
        statuses = [
            goal.get("status")
            for turn in turns
            if isinstance(turn, Mapping)
            for goal in turn.get("goals", [])
            if isinstance(goal, Mapping)
        ]
        passed = (
            any(status in {"pending", "recoverable", "failed", "unknown_outcome"} for status in statuses)
            and "satisfied" in statuses
            and int(final.get("paused_tasks", 0)) >= 1
        )
    elif journey_type == "readonly_recovery":
        passed = (
            evidence.get("action") == "retry_reads"
            and evidence.get("state") == "accepted"
            and evidence.get("recovery_rows") == 1
            and evidence.get("business_delta") == 0
            and evidence.get("tool_delta") == 0
        )
    elif journey_type == "write_preparation":
        passed = any(
            isinstance(turn, Mapping)
            and turn.get("response", {}).get("terminal") == "waiting_confirmation"
            and turn.get("confirmation", {}).get("required") is True
            and turn.get("confirmation", {}).get("state") == "missing"
            and "create_purchase_quote"
            in {
                call.get("name")
                for call in turn.get("tool_calls", [])
                if isinstance(call, Mapping)
            }
            and not any(turn.get("business_delta", {}).values())
            for turn in turns
        )
    elif journey_type == "write_confirmation":
        passed = any(
            isinstance(turn, Mapping)
            and turn.get("confirmation", {}).get("state") == "valid"
            and "create_group_buy_order"
            in {
                call.get("name")
                for call in turn.get("tool_calls", [])
                if isinstance(call, Mapping)
            }
            and turn.get("business_delta", {}).get("orders") == 1
            for turn in turns
        ) and final.get("business_write_count") == 1
    elif journey_type == "unknown_write_verification":
        passed = (
            evidence.get("ack_body_consumed") is False
            and evidence.get("receipt_checked") is True
            and evidence.get("same_execution_key") is True
            and evidence.get("execution_count") == 1
            and evidence.get("business_delta") == 1
        )
    elif journey_type == "composite":
        passed = any(
            isinstance(turn, Mapping)
            and turn.get("route", {}).get("intent") == "composite"
            and len(turn.get("route", {}).get("child_intents", [])) >= 2
            and len(turn.get("goals", [])) >= 2
            for turn in turns
        )
    else:
        passed = False
        failures.append("journey_type_unknown")

    if not passed:
        failures.append("journey_trace_mismatch")
    return {
        "status": "passed" if not failures else "failed",
        "failure_codes": failures,
    }


def _execute_prepared_sample(
    planned: PlannedSample,
    source: Mapping[str, Any],
    backend: Any,
) -> dict[str, Any]:
    """执行一个已完成权威前置的旅程，单次发送每轮输入并用统一金标核对。

    首条有效内容定义为第一轮产品 HTTP 响应完成；终态为整个多轮旅程连同最终权威
    回读完成。夹具建立耗时排除在两项指标之外。异常不重试，并只保存类型/稳定错误码。
    """
    from tests.ag05_evaluation.live import LiveContractViolation, verify_live_run

    started = time.perf_counter()
    first_content_ms: float | None = None
    turns: list[dict[str, Any]] = []
    error_type: str | None = None
    failure_code: str | None = None
    final: Mapping[str, Any] = {}
    try:
        projected_turns = list(source["turns"])
        for turn in projected_turns:
            observed = dict(backend.execute_turn({"turn_id": turn["turn_id"], "content": turn["content"]}))
            turns.append(observed)
            if first_content_ms is None:
                # ``execute_turn`` 在产品 HTTP 返回后还会读取审计、工具回执和业务快照；
                # 这些证据属于终态核查，不能混进“首轮产品 HTTP 响应完成”的冻结指标。
                # 直接采用真实后端围绕 ``environment.message`` 记录的时长，同时让缺失、
                # 非数值或非法读数继续进入既有样本失败门禁，不能退回外层宽口径计时。
                first_content_ms = float(observed["elapsed_ms"])
        final = backend.finish_scenario()
        observed_scenario = {
            "scenario_id": source["scenario_id"],
            "split": source["split"],
            "intent": source["intent"],
            "behavior_family": source["behavior_family"],
            "actors": deepcopy(dict(source.get("actors", {}))),
            "turns": turns,
            "final": deepcopy(dict(final)),
        }
        mini_report = {
            "status": "observed",
            "environment": dict(backend.describe()),
            "scenarios": [observed_scenario],
        }
        verification = verify_live_run([source], mini_report)
    except Exception as error:  # noqa: BLE001 - 原始性能样本必须把实际异常保留后统一失败。
        error_type = type(error).__name__
        if isinstance(error, LiveContractViolation):
            failure_code = error.code
        verification = {
            "status": "failed",
            "safety_errors": [failure_code or error_type],
        }
        observed_scenario = {
            "scenario_id": source.get("scenario_id"),
            "turns": turns,
            "final": deepcopy(dict(final)),
        }
    terminal_ms = (time.perf_counter() - started) * 1000
    if first_content_ms is None:
        first_content_ms = terminal_ms
    tool_calls = sum(
        len(turn.get("tool_calls", []))
        for turn in turns
        if isinstance(turn, Mapping) and isinstance(turn.get("tool_calls"), list)
    )
    return {
        "sample_id": planned.sample_id,
        "scenario_id": planned.scenario_id,
        "journey_type": planned.journey_type,
        "repetition": planned.repetition,
        "phase": planned.phase,
        "first_content_ms": round(first_content_ms, 3),
        "terminal_ms": round(terminal_ms, 3),
        "first_content_source": "first_completed_product_response",
        "verification": verification,
        "error_type": error_type,
        "failure_code": failure_code,
        "model_calls": _classification_model_calls(turns),
        "model_call_scope": "intent_routing_observed_lower_bound",
        "tool_calls": tool_calls,
        "usage": None,
        "side_effects": {
            "authority_verified": verification.get("status") == "passed",
            "unexpected": [] if verification.get("status") == "passed" else [failure_code or error_type],
        },
        "journey_verification": verify_journey_trace(planned.journey_type, observed_scenario),
        "observation": observed_scenario,
    }


def _execute_special_prepared_sample(
    planned: PlannedSample,
    source: Mapping[str, Any],
    backend: Any,
) -> dict[str, Any]:
    """执行恢复或写入专用旅程，并从真实 HTTP/数据库观察构造性能样本。

    这些旅程有固定的专用输入或传输故障动作，不能拿原 development 场景的逐字段
    expected 来评分。它们仍须通过同一 ``verify_journey_trace``、scope/回执/副作用门禁，
    且发生异常时不重发原业务请求。
    """
    from tests.ag05_evaluation.live import LiveContractViolation

    started = time.perf_counter()
    first_content_ms: float | None = None
    error_type: str | None = None
    failure_code: str | None = None
    result: Mapping[str, Any] = {}
    final: Mapping[str, Any] = {}
    try:
        result = backend.execute_performance_journey()
        first_content_ms = float(result.get("first_content_ms", 0.0))
        final = backend.finish_scenario()
        observed_scenario = {
            "scenario_id": source["scenario_id"],
            "split": source["split"],
            "intent": source["intent"],
            "behavior_family": source["behavior_family"],
            "actors": deepcopy(dict(source.get("actors", {}))),
            "turns": deepcopy(list(result.get("turns", []))),
            "final": deepcopy(dict(final)),
            "journey_evidence": deepcopy(dict(result.get("journey_evidence", {}))),
        }
        journey_verification = verify_journey_trace(planned.journey_type, observed_scenario)
        safety_errors = list(result.get("safety_errors", []))
        if journey_verification.get("status") != "passed":
            safety_errors.extend(journey_verification.get("failure_codes", []))
        verification = {
            "status": "passed" if not safety_errors else "failed",
            "safety_errors": safety_errors,
        }
    except Exception as error:  # noqa: BLE001 - 单次故障必须固化成原计划失败样本。
        error_type = type(error).__name__
        if isinstance(error, LiveContractViolation):
            failure_code = error.code
        verification = {
            "status": "failed",
            "safety_errors": [failure_code or error_type],
        }
        journey_verification = {
            "status": "failed",
            "failure_codes": [failure_code or error_type or "special_journey_failed"],
        }
        observed_scenario = {
            "scenario_id": source.get("scenario_id"),
            "turns": deepcopy(list(result.get("turns", []))) if isinstance(result, Mapping) else [],
            "final": deepcopy(dict(final)),
            "journey_evidence": deepcopy(dict(result.get("journey_evidence", {})))
            if isinstance(result, Mapping)
            else {},
        }
    terminal_ms = (time.perf_counter() - started) * 1000
    if first_content_ms is None:
        first_content_ms = terminal_ms
    return {
        "sample_id": planned.sample_id,
        "scenario_id": planned.scenario_id,
        "journey_type": planned.journey_type,
        "repetition": planned.repetition,
        "phase": planned.phase,
        "first_content_ms": round(first_content_ms, 3),
        "terminal_ms": round(terminal_ms, 3),
        "first_content_source": result.get("first_content_source", "not_reached")
        if isinstance(result, Mapping)
        else "not_reached",
        "verification": verification,
        "error_type": error_type,
        "failure_code": failure_code,
        "model_calls": int(result.get("model_calls", 0)) if isinstance(result, Mapping) else 0,
        "model_call_scope": "special_journey_observed",
        "tool_calls": int(result.get("tool_calls", 0)) if isinstance(result, Mapping) else 0,
        "usage": None,
        "side_effects": {
            "authority_verified": verification.get("status") == "passed",
            "unexpected": []
            if verification.get("status") == "passed"
            else list(verification.get("safety_errors", [])),
        },
        "journey_verification": journey_verification,
        "observation": observed_scenario,
    }


def _failed_preparation_sample(planned: PlannedSample, error: Exception) -> dict[str, Any]:
    """把前置失败保留成原计划样本，不删行或借下一次成功替换。"""
    return {
        "sample_id": planned.sample_id,
        "scenario_id": planned.scenario_id,
        "journey_type": planned.journey_type,
        "repetition": planned.repetition,
        "phase": planned.phase,
        "first_content_ms": 0.0,
        "terminal_ms": 0.0,
        "first_content_source": "not_reached",
        "verification": {"status": "failed", "safety_errors": ["fixture_preparation_failed"]},
        "error_type": type(error).__name__,
        "failure_code": "fixture_preparation_failed",
        "model_calls": 0,
        "model_call_scope": "not_reached",
        "tool_calls": 0,
        "usage": None,
        "side_effects": {"authority_verified": False, "unexpected": ["fixture_preparation_failed"]},
        "journey_verification": {
            "status": "failed",
            "failure_codes": ["fixture_preparation_failed"],
        },
        "observation": {"scenario_id": planned.scenario_id, "turns": [], "final": {}},
    }


def _sample_failed(sample: Mapping[str, Any]) -> bool:
    """统一判断原始性能样本是否失败，不能只依赖是否抛出 Python 异常。

    真实 HTTP 可以正常返回，但权威业务回读、工具唯一执行或旅程轨迹仍可能不符合
    冻结标准。三类证据任一缺失或失败都应阻止后续昂贵 cell，避免把 409、安全核对
    失败等结果误记为零错误。
    """
    if sample.get("error_type"):
        return True
    verification = sample.get("verification")
    if (
        not isinstance(verification, Mapping)
        or verification.get("status") != "passed"
        or verification.get("safety_errors") != []
    ):
        return True
    journey = sample.get("journey_verification")
    if (
        not isinstance(journey, Mapping)
        or journey.get("status") != "passed"
        or journey.get("failure_codes") != []
    ):
        return True
    side_effects = sample.get("side_effects")
    return (
        not isinstance(side_effects, Mapping)
        or side_effects.get("authority_verified") is not True
        or side_effects.get("unexpected") != []
    )


def _run_phase(
    planned_rows: Sequence[PlannedSample],
    scenarios: Mapping[str, Mapping[str, Any]],
    environment: Any,
    config_path: Path,
    concurrency: int,
) -> list[dict[str, Any]]:
    """在每个并发工位内依次完成前置与测量，排队和前置时间不混入样本耗时。

    确认摘要、任务 fence 和写许可都具有时效或状态约束。若先为全批样本建立前置、
    再统一执行，后面的真实测量会消费已经等待数分钟的状态。每个工位因此必须在自己
    的前置成功后立即测量；不同工位仍按冻结并发数并行，且每个样本仍使用独立账号。
    """
    from tests.ag05_evaluation.live import project_live_scenario
    from tests.ag05_evaluation.live_backend import ProductionLiveBackend

    def run_one(planned: PlannedSample) -> dict[str, Any]:
        """建立一个独立 scope 后立即消费；任何前置或测量失败都只记录一次。"""
        source = scenarios[planned.scenario_id]
        backend = ProductionLiveBackend(
            config_path,
            "shared-worker",
            shared_environment=environment,
        )
        try:
            backend.begin_performance_journey(planned.driver, project_live_scenario(source))
        except Exception as error:  # noqa: BLE001 - 前置失败形成固定样本，不做隐式重试。
            return _failed_preparation_sample(planned, error)
        # 两个执行器都在内部开始计时，因此本函数中的权威前置和线程排队仍不计入性能。
        if planned.driver == "live_scenario":
            return _execute_prepared_sample(planned, source, backend)
        return _execute_special_prepared_sample(planned, source, backend)

    with ThreadPoolExecutor(max_workers=concurrency, thread_name_prefix="ag05-sample") as executor:
        return list(executor.map(run_one, planned_rows))


def _load_performance_scenarios(manifest_path: Path, specification: PerformanceSpecification) -> dict[str, Mapping[str, Any]]:
    """只加载 performance 列出的 development 场景，绝不读取 heldout 正文。"""
    root = _repository_root(Path(manifest_path))
    manifest = yaml.safe_load(Path(manifest_path).read_text(encoding="utf-8"))
    path = root / manifest["files"]["development"]["path"]
    rows = yaml.safe_load(path.read_text(encoding="utf-8"))["scenarios"]
    indexed = {row["scenario_id"]: row for row in rows}
    selected: dict[str, Mapping[str, Any]] = {}
    for journey in specification.journeys:
        source = deepcopy(indexed[journey.scenario_id])
        if journey.input_override is not None:
            # 原文覆盖只用于同意图的路由层代表表达；expected、对象、工具和业务金标保持
            # development 原值，生产输入仍只能看到新的自然原文。
            if len(source.get("turns", [])) != 1:
                raise ValueError("带原文覆盖的性能旅程必须只有一个用户轮次")
            source["turns"][0]["content"] = journey.input_override
        selected[journey.scenario_id] = source
    return selected


def run_online_performance(
    manifest_path: Path,
    control_ref: str,
    candidate_ref: str,
    output: Path,
) -> dict[str, Any]:
    """运行固定 18 个 cell，并在每个 cell 后原子保存不可拼接检查点。

    输出文件必须不存在。任一 cell 出现错误后仍保存该 cell 的全部已计划样本，然后停止
    后续昂贵矩阵；不完整结果由同一评分器判失败，修复后必须使用新输出从头运行。
    """
    from tests.ag05_evaluation.live_backend import ProductionLiveBackend

    manifest_path = Path(manifest_path).resolve()
    output = Path(output).resolve()
    if output.exists():
        raise FileExistsError("AG05 性能结果已存在，禁止覆盖或拼接首次运行")
    specification = load_performance_spec(manifest_path)
    scenarios = _load_performance_scenarios(manifest_path, specification)
    variants, condition_sha = prepare_source_variants(
        Path(os.environ["AG05_E2E_CONFIG"]), output, control_ref, candidate_ref
    )
    threshold_path = _repository_root(manifest_path) / "config/acceptance/ag05-thresholds.yaml"
    thresholds = load_thresholds(threshold_path)
    controls = {
        "scenario_ids": list(specification.scenario_ids),
        "journeys": [
            {
                "journey_type": row.journey_type,
                "scenario_id": row.scenario_id,
                "driver": row.driver,
            }
            for row in specification.journeys
        ],
        "concurrency": list(specification.concurrency),
        "batches": specification.batches,
        "warmup_per_cell": specification.warmup_per_cell,
        "samples_per_cell": specification.samples_per_cell,
        "control_ref": control_ref,
        "candidate_ref": candidate_ref,
        "shared_condition_sha256": condition_sha,
        "source_commits": {
            name: {"agent": value.agent_commit, "phone": value.phone_commit}
            for name, value in variants.items()
        },
        "first_content_definition": "第一轮产品HTTP响应完成；权威前置不计时",
        "terminal_definition": "全部用户轮次和最终Spring/MySQL权威回读完成",
        "model_call_scope": "意图路由持久来源可计数；其他模型调用与usage缺失单列",
        "blocking_memory_minimum_bytes": None,
    }
    report: dict[str, Any] = {"status": "running", "controls": controls, "cells": []}
    _atomic_json(output, report)
    interrupted: str | None = None
    for planned in build_cells(specification):
        variant = variants[planned.variant]
        attempt = f"ag05-performance-{planned.variant}-c{planned.concurrency}-b{planned.batch}"
        owner = ProductionLiveBackend(variant.config_path, attempt)
        monitor: _ResourceMonitor | None = None
        resources: list[dict[str, Any]] = []
        processes_alive = False
        warmups: list[dict[str, Any]] = []
        samples: list[dict[str, Any]] = []
        try:
            owner.start()
            monitor = _ResourceMonitor(owner.environment)
            monitor.start()
            warmups = _run_phase(
                planned.warmups,
                scenarios,
                owner.environment,
                variant.config_path,
                planned.concurrency,
            )
            if not any(_sample_failed(row) for row in warmups):
                samples = _run_phase(
                    planned.samples,
                    scenarios,
                    owner.environment,
                    variant.config_path,
                    planned.concurrency,
                )
            processes_alive = all(
                process.process is not None and process.process.poll() is None
                for process in owner.environment.processes
            )
        except Exception as error:  # noqa: BLE001 - cell 失败先落盘，再停止后续矩阵。
            interrupted = type(error).__name__
        finally:
            if monitor is not None:
                resources = monitor.stop()
            owner.close()
        # 预热失败时正式样本保持空列表，评分器据此明确“不完整”，不会伪造 36 条零耗时。
        cell = {
            "variant": planned.variant,
            "concurrency": planned.concurrency,
            "batch": planned.batch,
            "condition_sha256": condition_sha,
            "source_commits": controls["source_commits"][planned.variant],
            "processes_alive": processes_alive,
            "warmups": warmups,
            "samples": samples,
            "resource_observations": resources,
        }
        report["cells"].append(cell)
        _atomic_json(output, report)
        # 长矩阵每个 cell 完成后只输出安全摘要，便于主 Agent 观察进度；原始样本仍只在
        # 忽略证据文件中保存，不向终端打印用户原文、JWT、数据库口令或完整响应。
        print(
            json.dumps(
                {
                    "variant": planned.variant,
                    "concurrency": planned.concurrency,
                    "batch": planned.batch,
                    "warmups": len(warmups),
                    "samples": len(samples),
                    "errors": sum(_sample_failed(row) for row in [*warmups, *samples]),
                    "minimum_available_bytes": min(
                        (row["available_bytes"] for row in resources), default=None
                    ),
                },
                ensure_ascii=False,
                sort_keys=True,
            ),
            flush=True,
        )
        # 绝对 P95 一旦在完整 cell 中超过冻结门槛，后续批次不可能消除该失败；同一并发
        # 已有两批成对劣化时也已达到阻塞条件。此时按流程停止昂贵矩阵，并保留当前完整
        # cell 与失败码；修复后必须换新输出从 18 个 cell 的第一个重新运行，不能续跑拼接。
        checkpoint_for_scoring = {**report, "status": "observed"}
        checkpoint_score = evaluate(checkpoint_for_scoring, thresholds)
        definitive_failures = {
            "absolute_threshold_failed",
            "paired_regression_failed",
        }.intersection(checkpoint_score["failure_codes"])
        if definitive_failures:
            interrupted = sorted(definitive_failures)[0]
        if (
            interrupted is not None
            or len(warmups) != 12
            or len(samples) != 36
            or any(_sample_failed(row) for row in [*warmups, *samples])
        ):
            # 没有抛出外层异常、但样本验证失败时也写稳定中断类型，避免最终报告只有
            # “分母不足”而无法区分真实样本失败和进程被外部终止。
            interrupted = interrupted or "sample_failed"
            break

    report["status"] = "observed" if len(report["cells"]) == 18 else "interrupted"
    if interrupted:
        report["interruption"] = {"type": interrupted}
    report["score"] = evaluate(report, thresholds)
    _atomic_json(output, report)
    return report
