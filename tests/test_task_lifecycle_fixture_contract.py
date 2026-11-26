"""TL-00验收夹具与观测隔离测试；不把这些测试计为AG03业务场景实跑。"""

from dataclasses import FrozenInstanceError
import json
import os
from pathlib import Path
import shutil

import pytest
import yaml

from task_lifecycle_harness import (
    FIXTURE_ROOT, SCENARIO_IDS, TaskLifecycleHarness, assert_task_ownership,
    content_sha256, load_cases,
)


# 十三类与六分量直接来自冻结需求，不能从被测文件推导期望集合。
INTENTS = {"greeting", "chitchat", "store_recommendation", "deal_recommendation", "store_info",
           "review_query", "group_buy_order", "coupon", "refund_after_sale", "complaint", "faq",
           "out_of_scope", "composite"}
COMPONENTS = {"ownership", "objects", "constraints", "corrections", "pending", "tools"}


def test_tampered_task_ownership_is_rejected():
    """篡改退款任务归属必须触发固定业务断言，防止错误task观测被验收为正确。"""
    expected = {"refund": "11111111-1111-4111-8111-111111111111"}
    observed = {"refund": "22222222-2222-4222-8222-222222222222"}
    rejected = False
    try:
        assert_task_ownership(observed, expected)
    except AssertionError as error:
        rejected = "任务金标归属不一致" in str(error)
    assert rejected, "任务金标归属不一致：驱动必须拒绝被篡改的观测"


@pytest.mark.parametrize("case_id", SCENARIO_IDS)
def test_each_frozen_case_has_actionable_inputs_expected_and_evidence(case_id):
    """只核查各场景金标结构，防止没有预期/证据的空场景被登记完成。"""
    case = load_cases()[case_id]
    assert case["scope"]["user_id"] != case["scope"]["other_user_id"]
    assert case["setup"]["task_ids"] == case["expected"]["task_ids"]
    assert case["inputs"] and case["expected"]["assertions"] and case["evidence_requirements"]
    assert set(case["expected"]["business_delta"]) >= {"orders", "refunds", "complaints"}


def test_spec_and_matrix_are_frozen_separately_from_online_measurement():
    """规格摘要、13×6结构及性能分母固定；不把结构检查计为78次功能/在线运行。"""
    manifest = json.loads((FIXTURE_ROOT / "manifest.json").read_text(encoding="utf-8"))
    spec = Path(__file__).parents[1] / "docs/superpowers/specs/2026-10-12-ag03-task-lifecycle-design.md"
    assert manifest["spec_sha256"] == content_sha256(spec)
    matrix = yaml.safe_load((FIXTURE_ROOT / "intent13_matrix.yaml").read_text(encoding="utf-8"))["intents"]
    assert len(matrix) == 13 and {row["intent"] for row in matrix} == INTENTS
    assert all(set(row["components"]) == COMPONENTS for row in matrix)
    case = load_cases()["TS-S20"]
    assert case["setup"]["performance_total_samples"] == 6300
    assert case["setup"]["performance_total_warmup"] == 630


def test_fixture_tamper_cannot_silently_change_gold(tmp_path):
    """预期文件在冻结后被改必须拒绝，不能继续拿新金标解释旧证据。"""
    shutil.copytree(FIXTURE_ROOT, tmp_path / "gold")
    target = tmp_path / "gold/scenarios.yaml"
    target.write_text(target.read_text(encoding="utf-8") + "\n# 篡改\n", encoding="utf-8")
    with pytest.raises(ValueError, match="夹具摘要不一致"):
        load_cases(tmp_path / "gold")


def test_frozen_expected_is_deeply_readonly():
    """顶层及嵌套限制都不能修改，防止驱动反向改预算预期。"""
    expected = load_cases()["TS-S01"]["expected"]
    with pytest.raises(TypeError):
        expected["original_budget"] = 1
    with pytest.raises(TypeError):
        expected["business_delta"]["orders"] = 99


def observation():
    """显式组件测试数据，与冻结预期无关；只用于观测接口单测，不模拟业务通过。"""
    return dict(task_ids={"observed": "component-task"}, run_ids={}, turns={}, focus=None,
                slots={}, facts={}, phases={}, commands={}, event_watermarks={}, tool_receipts={},
                unique_executions={}, business_delta={"orders": 0}, error_codes=[], source_refs={},
                evidence_source="component_stub", evidence=[])


def test_driver_does_not_receive_expected_and_observation_stays_independent():
    """驱动看不到expected；返回观测与金标分别保留，不能以相同来源自证正确。"""
    harness = TaskLifecycleHarness()
    def collect(request, *, fault):
        # 只能读取输入与前置；明确检查接口没有泄露金标或断言清单。
        assert "expected" not in request and "evidence_requirements" not in request
        return observation()
    harness.register_driver("component", collect)
    seen = harness.run_case("TS-S01", transport="component")
    assert seen.task_ids == {"observed": "component-task"}
    assert "observed" not in seen.frozen_expected["task_ids"]
    with pytest.raises(FrozenInstanceError):
        seen.focus = "changed"
    with pytest.raises(TypeError):
        seen.task_ids["observed"] = "changed"


@pytest.mark.parametrize("transport", ["component", "live"])
def test_no_driver_means_not_run_instead_of_fake_pass(transport):
    """缺实现时明确拒绝；TL-00不能默认返回金标后冒称业务功能通过。"""
    with pytest.raises(RuntimeError, match="不能执行功能场景"):
        TaskLifecycleHarness().run_case("TS-S01", transport=transport)


def test_component_stub_cannot_be_reported_as_live():
    """真实链路标签与组件替身不相容，防止组件结果进入真实通过计数。"""
    harness = TaskLifecycleHarness()
    harness.register_driver("live", lambda request, fault: observation())
    with pytest.raises(ValueError, match="组件替身不能冒充"):
        harness.run_case("TS-S01", transport="live")


def test_live_result_without_actual_evidence_file_is_rejected():
    """仅声称live_service仍不足，必须有落盘证据，内容真实性后续TL再核对。"""
    harness = TaskLifecycleHarness()
    payload = {**observation(), "evidence_source": "live_service"}
    harness.register_driver("live", lambda request, fault: payload)
    with pytest.raises(ValueError, match="必须有证据文件"):
        harness.run_case("TS-S01", transport="live")


def test_driver_cannot_return_gold_as_observation():
    """驱动自行附带expected时拒绝，防止改写运行前冻结的答案。"""
    harness = TaskLifecycleHarness()
    harness.register_driver("component", lambda request, fault: {**observation(), "frozen_expected": {}})
    with pytest.raises(ValueError, match="包含金标/未知字段"):
        harness.run_case("TS-S01", transport="component")


def test_unknown_fault_and_transport_are_rejected():
    """运行器不能用未冻结故障替换必需故障，非法传输也不能隐式降为组件。"""
    harness = TaskLifecycleHarness()
    harness.register_driver("component", lambda request, fault: observation())
    with pytest.raises(ValueError, match="故障点不属于"):
        harness.run_case("TS-S01", transport="component", fault="unfrozen")
    with pytest.raises(ValueError, match="只允许component/live"):
        harness.run_case("TS-S01", transport="mock")


def test_phone_fixture_mirror_is_identical_when_explicitly_configured():
    """双仓验收设置Phone路径后核对统一换行内容；离线单测不依赖电脑绝对路径。"""
    configured = os.environ.get("MOBILE_PROJECT_ROOT")
    if configured is None:
        # 离线只验证Agent侧manifest；TL-00正式命令必须显式传入Phone根目录。
        assert len(load_cases()) == 26
        return
    mirror = Path(configured) / "backend/src/test/resources/task-lifecycle"
    for name in ("scenarios.yaml", "intent13_matrix.yaml", "manifest.json"):
        assert content_sha256(mirror / name) == content_sha256(FIXTURE_ROOT / name)
