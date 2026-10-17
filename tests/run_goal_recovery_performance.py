"""GR-10 固定目标恢复性能矩阵及评分器。

正式运行只接受规格冻结的 36 组、3600 个计时样本和 360 个预热。兼容路径比较
同并发同批开关，新增投影读取与只读恢复逐批使用绝对门槛；所有请求、错误、逐任务
副作用和宿主资源观测都进入证据，不能删慢样本或用全局计数抵消错误对象。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import time
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence


# 两类新增能力使用规格冻结的逐批 P95 上限，不能用全矩阵均值稀释单批超限。
ABSOLUTE_P95_LIMITS = {"goal_projection": 1000.0, "readonly_recovery": 2000.0}


class ResourcePressure(RuntimeError):
    """资源读数缺失或非法时中止长矩阵，并保留已经完成的原始证据。"""


class PerformanceRegression(RuntimeError):
    """已出现不可逆的门槛失败时终止余下采样，避免把重复运行拼接成通过。"""


def build_manifest(concurrency: Iterable[int], batches: int, samples: int, warmup: int) -> list[dict[str, Any]]:
    """返回固定 36 组矩阵；任何参数漂移都拒绝与正式实验横向比较。

    每档并发、每批依次安排兼容开关关/开、目标投影读取和纯只读恢复。偶数批交换
    开关顺序，以减少固定冷热顺序对兼容比较的影响；新增场景始终在开关开启条件运行。
    """
    levels = list(concurrency)
    if levels != [1, 5, 20] or (batches, samples, warmup) != (3, 100, 10):
        raise ValueError("正式性能固定1/5/20并发、三批、100采样和10预热")
    rows: list[dict[str, Any]] = []
    for parallel in levels:
        for batch in range(1, batches + 1):
            switch_order = [False, True] if batch % 2 else [True, False]
            for enabled in switch_order:
                rows.append(
                    {
                        "scenario": "checkpoint_submit",
                        "enabled": enabled,
                        "concurrency": parallel,
                        "batch": batch,
                        "samples": samples,
                        "warmup": warmup,
                    }
                )
                # 开启条件后紧接两个新增读取场景，避免偶数批为同一开关重复冷启动服务。
                if enabled:
                    for scenario in ("goal_projection", "readonly_recovery"):
                        rows.append(
                            {
                                "scenario": scenario,
                                "enabled": True,
                                "concurrency": parallel,
                                "batch": batch,
                                "samples": samples,
                                "warmup": warmup,
                            }
                        )
    return rows


def quantile(values: Sequence[float], fraction: float) -> float | None:
    """按最近秩计算分位数并保留全部慢请求；空输入明确返回未测。"""
    if not 0 < fraction <= 1:
        raise ValueError("分位比例必须位于(0,1]")
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * fraction) - 1)] if ordered else None


def summarize_resources(observations: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """核验全部宿主资源观测并保留最低可用内存；低内存只披露，不作为通过门槛。"""
    valid = bool(observations)
    totals: list[float] = []
    available: list[float] = []
    for row in observations:
        total = row.get("total_bytes")
        free = row.get("available_bytes")
        legal = all(
            isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
            for value in (total, free)
        )
        legal = bool(legal and total > 0 and 0 <= free <= total)
        valid = valid and legal
        if legal:
            totals.append(float(total))
            available.append(float(free))
    # 同一轮宿主物理内存总量应稳定；异常变化说明观测来源不一致，不能继续评分。
    valid = bool(valid and len(set(totals)) == 1)
    minimum = min(available) if available else None
    return {
        "valid": valid,
        "accepted": valid,
        "minimum_available_bytes": minimum,
        # 用户于 2026-10-17 取消固定空闲内存门槛；显式空值防止消费者误用历史 2GiB 标准。
        "blocking_minimum_available_bytes": None,
        "observations": len(observations),
    }


def resource_snapshot() -> dict[str, Any]:
    """只读宿主整体内存和 CPU 供环境诊断，不读取其他进程正文或凭证。"""
    import psutil

    memory = psutil.virtual_memory()
    return {
        "total_bytes": memory.total,
        "available_bytes": memory.available,
        "system_cpu_percent": psutil.cpu_percent(interval=None),
        "timestamp": time.time(),
    }


def evaluate_preflight(evidence: Mapping[str, Any]) -> dict[str, Any]:
    """判定长矩阵前置：两服务、原生数据库、候选身份和合法资源观测缺一不可。"""
    service_checks = []
    for name in ("spring", "agent"):
        row = evidence.get(name)
        service_checks.append(
            bool(isinstance(row, Mapping) and row.get("ok") is True and isinstance(row.get("artifact"), str) and row["artifact"])
        )
    database = evidence.get("database")
    database_ok = bool(
        isinstance(database, Mapping)
        and database.get("ok") is True
        and database.get("engine") == "MySQL"
        and database.get("durability") is True
    )
    resources = summarize_resources(evidence.get("resources", []))
    return {
        "services_ok": all(service_checks),
        "database_ok": database_ok,
        "resources": resources,
        "passed": all(service_checks) and database_ok and resources["accepted"],
    }


def _identity(row: Mapping[str, Any]) -> tuple[Any, Any, Any, Any]:
    """用冻结四元组定位一组测量，列表顺序不参与配对。"""
    return row.get("scenario"), row.get("enabled"), row.get("concurrency"), row.get("batch")


def _finite_nonnegative(value: Any) -> bool:
    """只接受非布尔的有限非负数，拒绝 NaN、无穷或字符串宽松转换。"""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0


def _task_effects_valid(row: Mapping[str, Any]) -> bool:
    """逐任务核预热与正式对象的业务和工具变化，禁止全局正负相抵。"""
    effects = row.get("task_effects")
    expected = int(row.get("samples", -1)) + int(row.get("warmup", -1))
    if not isinstance(effects, list) or len(effects) != expected:
        return False
    identities: set[str] = set()
    for effect in effects:
        if not isinstance(effect, Mapping):
            return False
        task_id = effect.get("task_id")
        if not isinstance(task_id, str) or not task_id or task_id in identities:
            return False
        identities.add(task_id)
        # 读取和恢复场景允许夹具定义预期工具次数，但任何业务写或偏离预期都阻塞。
        if effect.get("business_delta") != 0 or effect.get("tool_delta") != effect.get("expected_tool_delta"):
            return False
    return True


def known_regressions(reports: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """找出兼容停点提交同并发至少两批 P95 超过开关关闭条件 10% 的情况。"""
    indexed = {_identity(row): row for row in reports}
    if len(indexed) != len(reports):
        return []
    regressions: list[dict[str, Any]] = []
    for concurrency in (1, 5, 20):
        failed: list[int] = []
        for batch in (1, 2, 3):
            off = indexed.get(("checkpoint_submit", False, concurrency, batch))
            on = indexed.get(("checkpoint_submit", True, concurrency, batch))
            if off is None or on is None:
                continue
            values = [item.get("elapsed_ms", {}).get("p95") for item in (off, on)]
            if all(_finite_nonnegative(value) for value in values) and values[1] > values[0] * 1.1:
                failed.append(batch)
        if len(failed) >= 2:
            regressions.append(
                {"scenario": "checkpoint_submit", "concurrency": concurrency, "failed_batches": failed}
            )
    return regressions


def evaluate(reports: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """按完整分母、逐任务正确性、资源、兼容退化和绝对门槛评定正式矩阵。"""
    manifest = build_manifest([1, 5, 20], 3, 100, 10)
    expected = {_identity(row) for row in manifest}
    indexed = {_identity(row): row for row in reports}
    complete = len(reports) == len(manifest) and len(indexed) == len(manifest) and set(indexed) == expected
    valid = True
    for row in reports:
        elapsed = row.get("elapsed_ms")
        p95 = elapsed.get("p95") if isinstance(elapsed, Mapping) else None
        measured = elapsed.get("measured") if isinstance(elapsed, Mapping) else None
        valid = bool(
            valid
            and row.get("samples") == 100
            and row.get("warmup") == 10
            and row.get("actual_samples") == 100
            and row.get("actual_warmups") == 10
            and measured == 100
            and row.get("errors") == 0
            and row.get("warmup_errors") == 0
            and row.get("verified") is True
            and _finite_nonnegative(p95)
            and _task_effects_valid(row)
            and summarize_resources(row.get("resource_observations", []))["accepted"]
        )

    regressions = known_regressions(reports) if complete else []
    threshold_failures: list[dict[str, Any]] = []
    if complete:
        for row in reports:
            limit = ABSOLUTE_P95_LIMITS.get(row.get("scenario"))
            if limit is None:
                continue
            p95 = row.get("elapsed_ms", {}).get("p95")
            if _finite_nonnegative(p95) and p95 > limit:
                threshold_failures.append(
                    {
                        "scenario": row["scenario"],
                        "concurrency": row["concurrency"],
                        "batch": row["batch"],
                        "p95_ms": p95,
                        "limit_ms": int(limit),
                    }
                )

    comparisons: list[dict[str, Any]] = []
    if complete:
        for concurrency in (1, 5, 20):
            for batch in (1, 2, 3):
                off = indexed[("checkpoint_submit", False, concurrency, batch)]["elapsed_ms"]["p95"]
                on = indexed[("checkpoint_submit", True, concurrency, batch)]["elapsed_ms"]["p95"]
                comparisons.append(
                    {
                        "scenario": "checkpoint_submit",
                        "concurrency": concurrency,
                        "batch": batch,
                        "off_p95_ms": off,
                        "on_p95_ms": on,
                        "ratio": on / off if off else None,
                        "over_ten_percent": on > off * 1.1,
                    }
                )
    return {
        "complete": complete,
        "valid": valid,
        "regressions": regressions,
        "threshold_failures": threshold_failures,
        "comparisons": comparisons,
        "passed": complete and valid and not regressions and not threshold_failures,
    }


def summarize(rows: Sequence[Mapping[str, Any]], field: str) -> dict[str, Any]:
    """从完整请求行计算分位数；字段缺失单列未测，不用其他耗时补齐。"""
    values = [row[field] for row in rows if row.get(field) is not None]
    return {
        "p50": quantile(values, 0.5),
        "p95": quantile(values, 0.95),
        "p99": quantile(values, 0.99),
        "measured": len(values),
        "unmeasured": len(rows) - len(values),
    }


async def run(args: argparse.Namespace) -> None:
    """延迟导入真实环境并执行正式矩阵；测试评分器时不会启动服务或读取私有配置。"""
    from tests.goal_performance_support import GoalPerformanceRun

    driver = GoalPerformanceRun(Path(os.environ["AG04_GOAL_PERFORMANCE_CONFIG"]), Path(args.output))
    if args.preflight_only:
        await driver.preflight()
    else:
        await driver.run(build_manifest([int(value) for value in args.concurrency.split(",")], args.batches, args.samples, args.warmup))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="AG04固定36组目标恢复真实性能验收")
    parser.add_argument("--concurrency", default="1,5,20")
    parser.add_argument("--batches", type=int, default=3)
    parser.add_argument("--samples", type=int, default=100)
    parser.add_argument("--warmup", type=int, default=10)
    parser.add_argument("--output", required=True)
    parser.add_argument("--preflight-only", action="store_true", help="只执行资源、服务、数据库及三场景真实冒烟")
    asyncio.run(run(parser.parse_args()))
