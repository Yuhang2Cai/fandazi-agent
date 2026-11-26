"""GR-04 统一终态门禁测试：遗漏目标、版本不一致和可恢复结果都不能伪装完成。"""

from datetime import datetime, timezone

from dag.models import DAGTaskResult
from goals.models import GoalContract, GoalScope, SourceRef
from service.contracts import Contracts
from service.goal_runtime import GoalRuntime


NOW = datetime(2026, 10, 16, 3, 0, tzinfo=timezone.utc)
SCOPE = GoalScope("user-terminal", "session-terminal", "epoch-terminal", "task-terminal")


def contract(goal_id: str, node_id: str) -> GoalContract:
    """返回来源、版本和节点归属齐全的合成查询目标。"""
    return GoalContract(
        scope=SCOPE,
        goal_id=goal_id,
        goal_revision=3,
        plan_revision=4,
        effect_version=1,
        execution_generation=2,
        intent="store_recommendation",
        purpose="query",
        description="完成门店目标 " + goal_id,
        source_ref=SourceRef("source-terminal", SCOPE.epoch, 0, 4),
        object_bindings={},
        constraints={"query_mode": "find_match"},
        supersedes=(),
        incomplete_items=("candidate_found",),
        predicate_id="store_candidates_match",
        expected_effect="read_store_candidates",
        node_ids=(node_id,),
    )


def test_missing_goal_evidence_blocks_finish_and_builds_same_version_projection():
    """遗漏目标即使另一节点成功也不能 finish；公开事件与 Spring 投影必须使用同一组三版本。"""
    runtime = GoalRuntime((contract("goal-done", "done"), contract("goal-missing", "missing")), "run-terminal", "turn-terminal", now=lambda: NOW)
    runtime.capture_success(
        "done",
        "search_stores",
        {},
        {"stores": [{"publicId": "store-done", "name": "合成门店"}]},
        action_version=2,
    )

    terminal = runtime.evaluate({"done": DAGTaskResult("done", "completed", output={})})
    projection = terminal.projection("task-terminal", task_version=9)

    assert terminal.can_finish is False
    assert terminal.run_status == "waiting_input"
    assert projection.goal_revision == 3 and projection.plan_revision == 4 and projection.effect_version == 1
    assert projection.outcomes == terminal.payload.outcomes
    assert projection.available_actions == terminal.available_actions


def test_every_goal_satisfied_is_the_only_success_path():
    """所有保留目标都有当前真实证据时才允许成功终态，普通节点完成数量不能替代该门禁。"""
    runtime = GoalRuntime((contract("goal-a", "read-a"), contract("goal-b", "read-b")), "run-terminal", "turn-terminal", now=lambda: NOW)
    for node, store in (("read-a", "store-a"), ("read-b", "store-b")):
        runtime.capture_success(
            node,
            "search_stores",
            {},
            {"stores": [{"publicId": store, "name": "合成门店"}]},
            action_version=1,
        )

    terminal = runtime.evaluate(
        {
            "read-a": DAGTaskResult("read-a", "completed", output={}),
            "read-b": DAGTaskResult("read-b", "completed", output={}),
        }
    )

    assert terminal.can_finish is True
    assert terminal.run_status == "succeeded"
    assert terminal.stop_field is None


def test_public_goal_payload_omits_empty_resource_fields_but_keeps_missing_summary_null():
    """2.3公开载荷须通过冻结Schema：摘要内部空字段省略，未取得资源的目标仍显式为null。"""
    runtime = GoalRuntime((contract("goal-done", "done"), contract("goal-missing", "missing")), "run-terminal", "turn-terminal", now=lambda: NOW)
    runtime.capture_success(
        "done",
        "search_stores",
        {},
        {"stores": [{"publicId": "store-done", "name": "合成门店"}]},
        action_version=1,
    )

    terminal = runtime.evaluate({"done": DAGTaskResult("done", "completed", output={})})
    payload = terminal.payload.public_dump()

    Contracts().goal_payload("goalOutcomePayload", payload)
    assert payload["outcomes"][0]["resourceSummary"] == {
        "resourceType": "store",
        "resourceId": "store-done",
        "title": "合成门店",
    }
    assert payload["outcomes"][1]["resourceSummary"] is None
