"""AG05-10 性能证据契约测试。

本模块只验证固定矩阵、原始样本身份、资源读数、副作用和门槛判定，不用合成延迟
冒充真实服务实测。正式在线矩阵仍必须由 ``performance`` 子命令连接真实 Agent、
Spring、MySQL 和模型执行，并保留每一个预热及正式样本。
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest

from tests.ag05_evaluation import performance
from tests.ag05_evaluation import live as live_module
from tests.ag05_evaluation import live_backend as live_backend_module


ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "tests/fixtures/ag05-end-to-end/manifest.yaml"
THRESHOLDS = ROOT / "config/acceptance/ag05-thresholds.yaml"


def test_approved_local_rule_runtime_bytes_may_only_normalize_checkout_eol(tmp_path: Path) -> None:
    """隔离归档只能把同文规则物化为已审批字节，真实语义差异必须阻止性能运行。"""
    source_root = tmp_path / "source"
    snapshot_root = tmp_path / "snapshot"
    source_rule = source_root / "config" / "local_exact_intents.yaml"
    snapshot_rule = snapshot_root / "config" / "local_exact_intents.yaml"
    source_rule.parent.mkdir(parents=True)
    snapshot_rule.parent.mkdir(parents=True)
    source_rule.write_bytes(b"version: test\r\nintents:\r\n- greeting\r\n")
    snapshot_rule.write_bytes(b"version: test\nintents:\n- greeting\n")
    approval = tmp_path / "approval.json"
    approved_sha = hashlib.sha256(source_rule.read_bytes()).hexdigest()
    approval.write_text(json.dumps({"ruleSha256": approved_sha}), encoding="utf-8")

    # 指定断言先证明隔离器缺少审批字节边界，避免把导入错误记成有效红测。
    assert hasattr(performance, "_materialize_approved_local_rule"), "性能隔离器缺少审批字节物化边界"
    evidence = performance._materialize_approved_local_rule(
        source_root, snapshot_root, approval
    )

    assert snapshot_rule.read_bytes() == source_rule.read_bytes()
    assert evidence["runtime_sha256"] == approved_sha
    assert evidence["materialized"] is True

    # 文本内容变化时，即使审批文件存在也不得把当前工作区规则覆盖到历史控制源码。
    snapshot_rule.write_text("version: changed\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="规则正文与获批版本不一致"):
        performance._materialize_approved_local_rule(source_root, snapshot_root, approval)


# 这十二类来自冻结技术方案第 10.2 节。测试直接比较完整集合，避免配置只保留十二个
# 普通场景 ID，却没有证明每个样本实际经过了指定生产路径。
REQUIRED_JOURNEY_TYPES = {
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
}


def _valid_report() -> dict[str, object]:
    """构造完整达标的 18 个 cell，供破坏性测试逐项验证防假通过门禁。"""
    specification = performance.load_performance_spec(MANIFEST)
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
        "concurrency": [1, 5, 20],
        "batches": 3,
        "warmup_per_cell": 12,
        "samples_per_cell": 36,
        "control_ref": "master",
        "candidate_ref": "HEAD",
        "shared_condition_sha256": "condition-sha",
        "source_commits": {
            "control": {"agent": "agent-master", "phone": "phone-master"},
            "candidate": {"agent": "agent-candidate", "phone": "phone-candidate"},
        },
    }
    cells: list[dict[str, object]] = []
    for cell in performance.build_cells(specification):
        warmups = []
        samples = []
        for planned in cell.warmups:
            warmups.append(
                _sample(
                    planned.sample_id,
                    planned.scenario_id,
                    planned.journey_type,
                    planned.repetition,
                    "warmup",
                )
            )
        for planned in cell.samples:
            samples.append(
                _sample(
                    planned.sample_id,
                    planned.scenario_id,
                    planned.journey_type,
                    planned.repetition,
                    "sample",
                )
            )
        cells.append(
            {
                "variant": cell.variant,
                "concurrency": cell.concurrency,
                "batch": cell.batch,
                "condition_sha256": "condition-sha",
                "source_commits": controls["source_commits"][cell.variant],
                "processes_alive": True,
                "warmups": warmups,
                "samples": samples,
                "resource_observations": [
                    {
                        "total_bytes": 16 * 1024**3,
                        "available_bytes": 768 * 1024**2,
                        "system_cpu_percent": 20.0,
                        "process_rss_bytes": 512 * 1024**2,
                        "process_cpu_percent": 35.0,
                    }
                ],
            }
        )
    return {"status": "observed", "controls": controls, "cells": cells}


def _sample(
    sample_id: str,
    scenario_id: str,
    journey_type: str,
    repetition: int,
    phase: str,
) -> dict[str, object]:
    """返回一个已由权威回读验证的样本；usage 缺失保持 ``None``，不补成零。"""
    return {
        "sample_id": sample_id,
        "scenario_id": scenario_id,
        "journey_type": journey_type,
        "repetition": repetition,
        "phase": phase,
        "first_content_ms": 100.0,
        "terminal_ms": 200.0,
        "verification": {"status": "passed", "safety_errors": []},
        "error_type": None,
        "model_calls": 1,
        "tool_calls": 1,
        "usage": None,
        "side_effects": {"authority_verified": True, "unexpected": []},
        # 契约测试不伪造生产轨迹；固定的 ``journey_verified`` 只代表测试夹具已经通过
        # 独立旅程判定。下面的破坏性用例会验证缺失或错误值一定阻塞正式评分。
        "journey_verification": {"status": "passed", "failure_codes": []},
    }


def test_phase_consumes_stateful_fixture_before_preparing_the_next_sample(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """并发一时必须逐样本前置并立即消费，防止确认或写许可在全批预置后过期。"""
    events: list[tuple[str, str]] = []

    class FakeBackend:
        """只记录性能驱动调用顺序；不启动服务，也不伪造业务成功。"""

        def __init__(self, *_args: object, **_kwargs: object) -> None:
            self.scenario_id = ""

        def begin_performance_journey(self, _driver: str, projected: dict[str, object]) -> None:
            """登记前置时刻，供测试证明后一个前置不会抢在当前消费之前发生。"""
            self.scenario_id = str(projected["scenario_id"])
            events.append(("prepare", self.scenario_id))

    def execute(
        planned: performance.PlannedSample,
        _source: dict[str, object],
        _backend: FakeBackend,
    ) -> dict[str, object]:
        """记录消费顺序，并返回只含样本身份的测试结果。"""
        events.append(("execute", planned.scenario_id))
        return {"sample_id": planned.sample_id}

    monkeypatch.setattr(live_backend_module, "ProductionLiveBackend", FakeBackend)
    monkeypatch.setattr(live_module, "project_live_scenario", lambda source: source)
    monkeypatch.setattr(performance, "_execute_special_prepared_sample", execute)
    planned = [
        performance.PlannedSample("sample-a", "scenario-a", "write_confirmation", "write_confirmation", 1, "sample"),
        performance.PlannedSample("sample-b", "scenario-b", "write_confirmation", "write_confirmation", 1, "sample"),
    ]
    scenarios = {
        "scenario-a": {"scenario_id": "scenario-a"},
        "scenario-b": {"scenario_id": "scenario-b"},
    }

    rows = performance._run_phase(planned, scenarios, object(), tmp_path / "private.json", 1)

    assert [row["sample_id"] for row in rows] == ["sample-a", "sample-b"]
    assert events == [
        ("prepare", "scenario-a"),
        ("execute", "scenario-a"),
        ("prepare", "scenario-b"),
        ("execute", "scenario-b"),
    ]


def test_prepared_sample_first_content_uses_product_http_elapsed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """首内容只统计首轮产品 HTTP，不能混入响应后的数据库证据整理耗时。"""

    class FakeBackend:
        """返回已完成 HTTP 的原始观察，并提供随后才完成的权威回读。"""

        @staticmethod
        def execute_turn(turn: dict[str, object]) -> dict[str, object]:
            """把产品 HTTP 实测固定为 123.456 毫秒，供驱动选择正确计时来源。"""
            return {
                "turn_id": turn["turn_id"],
                "elapsed_ms": 123.456,
                "route": {"source": "local_rule"},
                "tool_calls": [],
            }

        @staticmethod
        def finish_scenario() -> dict[str, object]:
            """模拟 HTTP 返回后才结束的权威业务状态回读。"""
            return {"authority": "spring_mysql_readback", "business_write_count": 0}

        @staticmethod
        def describe() -> dict[str, object]:
            """提供不含敏感内容的测试环境身份。"""
            return {"provider": "synthetic-performance-contract"}

    # 外层时钟故意包含一秒响应后处理；若驱动误用外层耗时，红测会得到 1000 毫秒。
    ticks = iter((100.0, 101.0, 102.0))
    monkeypatch.setattr(performance.time, "perf_counter", lambda: next(ticks))
    monkeypatch.setattr(
        live_module,
        "verify_live_run",
        lambda _source, _report: {"status": "passed", "safety_errors": []},
    )
    planned = performance.PlannedSample(
        "sample-local",
        "scenario-local",
        "local_rule",
        "live_scenario",
        1,
        "sample",
    )
    source = {
        "scenario_id": "scenario-local",
        "split": "development",
        "intent": "greeting",
        "behavior_family": "direct_request",
        "actors": {},
        "turns": [{"turn_id": "turn-local", "content": "你好"}],
    }

    sample = performance._execute_prepared_sample(planned, source, FakeBackend())

    assert sample["first_content_ms"] == 123.456
    assert sample["first_content_source"] == "first_completed_product_response"


def test_sample_failure_gate_counts_verification_and_journey_failures_without_exceptions() -> None:
    """权威核对失败即使没有 Python 异常也必须停止当前性能批次。"""
    verification_failed = _sample("sample-v", "scenario-v", "local_rule", 1, "sample")
    verification_failed["verification"] = {
        "status": "failed",
        "safety_errors": ["business_result_mismatch"],
    }
    journey_failed = _sample("sample-j", "scenario-j", "write_confirmation", 1, "sample")
    journey_failed["journey_verification"] = {
        "status": "failed",
        "failure_codes": ["journey_trace_mismatch"],
    }

    assert hasattr(performance, "_sample_failed"), "性能驱动缺少统一样本失败门禁"
    assert performance._sample_failed(verification_failed) is True
    assert performance._sample_failed(journey_failed) is True
    assert performance._sample_failed(_sample("sample-p", "scenario-p", "local_rule", 1, "sample")) is False


def test_manifest_freezes_twelve_distinct_runtime_journey_types() -> None:
    """性能清单必须逐一冻结十二类实际旅程，类型或场景重复都不能冒充分母完整。"""
    specification = performance.load_performance_spec(MANIFEST)
    assert {row.journey_type for row in specification.journeys} == REQUIRED_JOURNEY_TYPES
    assert len({row.scenario_id for row in specification.journeys}) == 12
    assert tuple(row.scenario_id for row in specification.journeys) == specification.scenario_ids


def test_missing_or_mismatched_runtime_journey_evidence_is_rejected() -> None:
    """样本必须携带与计划一致的旅程类型和实际轨迹判定，不能只靠 YAML 标签通过。"""
    missing = _valid_report()
    missing["cells"][0]["samples"][0].pop("journey_verification")
    result = performance.evaluate(missing, performance.load_thresholds(THRESHOLDS))
    assert "journey_evidence_missing" in result["failure_codes"]

    mismatched = _valid_report()
    mismatched["cells"][0]["samples"][0]["journey_type"] = "composite"
    result = performance.evaluate(mismatched, performance.load_thresholds(THRESHOLDS))
    assert "journey_identity_mismatch" in result["failure_codes"]


def test_journey_trace_is_derived_from_observation_instead_of_declared_label() -> None:
    """旅程标签本身不能通过；本地规则和未知写都必须满足各自的原生证据条件。"""
    wrong_route = {
        "turns": [{"route": {"source": "decision_model"}}],
        "final": {"authority": "spring_mysql_readback"},
    }
    assert performance.verify_journey_trace("local_rule", wrong_route)["status"] == "failed"
    wrong_route["turns"][0]["route"]["source"] = "local_rule"
    assert performance.verify_journey_trace("local_rule", wrong_route)["status"] == "passed"

    unknown = {
        "turns": [],
        "final": {"authority": "spring_mysql_readback"},
        "journey_evidence": {
            "ack_body_consumed": False,
            "receipt_checked": True,
            "same_execution_key": True,
            "execution_count": 2,
            "business_delta": 1,
        },
    }
    assert performance.verify_journey_trace("unknown_write_verification", unknown)["status"] == "failed"
    unknown["journey_evidence"]["execution_count"] = 1
    assert performance.verify_journey_trace("unknown_write_verification", unknown)["status"] == "passed"


def test_fixed_manifest_has_eighteen_cells_and_exact_denominators():
    """固定矩阵必须是两版本×三档并发×三批，每 cell 恰好 12 预热和 36 正式样本。"""
    specification = performance.load_performance_spec(MANIFEST)
    cells = performance.build_cells(specification)
    assert len(cells) == 18
    assert sum(len(cell.warmups) for cell in cells) == 216
    assert sum(len(cell.samples) for cell in cells) == 648
    assert [cell.variant for cell in cells[:2]] == ["control", "candidate"]
    assert [cell.variant for cell in cells[2:4]] == ["candidate", "control"]


def test_valid_complete_report_passes_and_keeps_missing_usage_visible():
    """完整证据通过；供应商未返回 usage 时汇总必须登记缺失，不能伪造成零 token。"""
    result = performance.evaluate(_valid_report(), performance.load_thresholds(THRESHOLDS))
    assert result["passed"] is True
    assert result["complete"] is True
    assert result["usage"]["unobserved_samples"] == 648
    assert result["usage"]["observed_samples"] == 0


def test_missing_duplicate_or_replaced_slow_sample_is_rejected():
    """删除慢样本、缩短分母或用另一条成功样本复制补位都必须失败。"""
    missing = _valid_report()
    missing["cells"][0]["samples"].pop()
    assert performance.evaluate(missing, performance.load_thresholds(THRESHOLDS))["passed"] is False

    replaced = _valid_report()
    replaced["cells"][0]["samples"][-1] = copy.deepcopy(replaced["cells"][0]["samples"][0])
    result = performance.evaluate(replaced, performance.load_thresholds(THRESHOLDS))
    assert result["passed"] is False
    assert "sample_identity_mismatch" in result["failure_codes"]


def test_wrong_concurrency_or_fewer_batches_is_rejected():
    """错并发和少批次不能作为正式矩阵评分，也不能与其他运行拼接。"""
    wrong = _valid_report()
    wrong["cells"][0]["concurrency"] = 10
    assert "cell_identity_mismatch" in performance.evaluate(
        wrong, performance.load_thresholds(THRESHOLDS)
    )["failure_codes"]

    fewer = _valid_report()
    fewer["cells"] = fewer["cells"][:-2]
    assert performance.evaluate(fewer, performance.load_thresholds(THRESHOLDS))["complete"] is False


def test_interrupted_report_keeps_completed_cell_diagnostics():
    """中断报告仍须评分已完成 cell，防止真正的样本错误和低内存读数被“不完整”遮住。"""
    report = _valid_report()
    report["status"] = "interrupted"
    report["cells"] = report["cells"][:1]
    report["cells"][0]["warmups"][0]["error_type"] = "LiveContractViolation"
    report["cells"][0]["warmups"][0]["verification"] = {
        "status": "failed",
        "safety_errors": ["route_mismatch"],
    }
    result = performance.evaluate(report, performance.load_thresholds(THRESHOLDS))
    assert "report_identity_invalid" in result["failure_codes"]
    assert "sample_failed" in result["failure_codes"]
    assert result["resources"]["observations"] == 1
    assert result["resources"]["minimum_available_bytes"] == 768 * 1024**2


def test_mixed_conditions_and_wrong_source_identity_are_rejected():
    """同轮模型/服务/数据库条件摘要必须一致，候选 cell 也不能混入 master 源码。"""
    mixed = _valid_report()
    mixed["cells"][3]["condition_sha256"] = "another-condition"
    assert "condition_mismatch" in performance.evaluate(
        mixed, performance.load_thresholds(THRESHOLDS)
    )["failure_codes"]

    wrong_source = _valid_report()
    wrong_source["cells"][1]["source_commits"] = wrong_source["controls"]["source_commits"]["control"]
    assert "source_identity_mismatch" in performance.evaluate(
        wrong_source, performance.load_thresholds(THRESHOLDS)
    )["failure_codes"]


def test_errors_side_effects_and_invalid_resources_block():
    """请求错误、权威副作用未核和非法资源读数均是阻塞项，低内存本身仍只披露。"""
    failed = _valid_report()
    failed["cells"][0]["samples"][0]["error_type"] = "TimeoutError"
    assert "sample_failed" in performance.evaluate(
        failed, performance.load_thresholds(THRESHOLDS)
    )["failure_codes"]

    side_effect = _valid_report()
    side_effect["cells"][0]["samples"][0]["side_effects"]["unexpected"] = ["wrong-order"]
    assert "unexpected_side_effect" in performance.evaluate(
        side_effect, performance.load_thresholds(THRESHOLDS)
    )["failure_codes"]

    invalid_resource = _valid_report()
    invalid_resource["cells"][0]["resource_observations"][0]["available_bytes"] = 17 * 1024**3
    assert "resource_observation_invalid" in performance.evaluate(
        invalid_resource, performance.load_thresholds(THRESHOLDS)
    )["failure_codes"]

    low_memory = _valid_report()
    low_memory["cells"][0]["resource_observations"][0]["available_bytes"] = 64 * 1024**2
    result = performance.evaluate(low_memory, performance.load_thresholds(THRESHOLDS))
    assert result["passed"] is True
    assert result["resources"]["minimum_available_bytes"] == 64 * 1024**2
    assert result["resources"]["blocking_memory_minimum_bytes"] is None


@pytest.mark.parametrize(("metric", "value"), [("first_content_ms", 45_001.0), ("terminal_ms", 180_001.0)])
def test_absolute_threshold_failure_blocks(metric: str, value: float):
    """任一并发 20 的候选 cell 超过冻结绝对 P95，都不能被其他快批次的均值稀释。"""
    report = _valid_report()
    cell = next(
        row
        for row in report["cells"]
        if row["variant"] == "candidate" and row["concurrency"] == 20 and row["batch"] == 1
    )
    for sample in cell["samples"]:
        sample[metric] = value
        if metric == "first_content_ms":
            sample["terminal_ms"] = max(sample["terminal_ms"], value)
    result = performance.evaluate(report, performance.load_thresholds(THRESHOLDS))
    assert result["passed"] is False
    assert "absolute_threshold_failed" in result["failure_codes"]


def test_two_paired_regression_batches_block_but_one_is_reported_only():
    """同并发至少两批相对 master 劣化超过 15% 才阻塞；单批仍完整报告。"""
    report = _valid_report()
    targets = [
        row for row in report["cells"] if row["variant"] == "candidate" and row["concurrency"] == 5
    ]
    for sample in targets[0]["samples"]:
        sample["first_content_ms"] = 116.0
        sample["terminal_ms"] = 232.0
    one = performance.evaluate(report, performance.load_thresholds(THRESHOLDS))
    assert one["passed"] is True
    assert any(row["over_limit"] for row in one["paired_comparisons"])

    for sample in targets[1]["samples"]:
        sample["first_content_ms"] = 116.0
        sample["terminal_ms"] = 232.0
    two = performance.evaluate(report, performance.load_thresholds(THRESHOLDS))
    assert two["passed"] is False
    assert "paired_regression_failed" in two["failure_codes"]
