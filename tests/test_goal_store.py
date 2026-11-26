"""GR-02 Agent目标候选、ACK激活与恢复预算的真实MySQL测试。

测试使用AG04独占数据库和合成身份；候选中的私有来源只保存在Agent，公开投影不含执行键或凭证。
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import uuid
from pathlib import Path

import pytest
from sqlalchemy import URL, create_engine, text

from conversation.models import ConversationScope
from conversation.tasks import TaskConflict
from service.models import RunRequest


def test_goal_store_exposes_candidate_ack_and_budget_boundaries():
    """红测接口清单：缺任一持久边界都不能用临时字典替代后继续开发。"""
    from conversation.task_store import TaskStore

    required = {
        "stage_goal_revision", "pending_goal_revision", "activate_goal_revision",
        "goal_state", "consume_recovery_round", "consume_recovery_budget", "recovery_rounds",
    }
    assert required <= set(dir(TaskStore)), "TaskStore尚未提供完整目标候选/ACK/预算边界"


@pytest.fixture
def goal_case():
    """建立一条2.3受理轮次；数据库配置缺失属于必需前置失败，不能静默跳过。"""
    configured = os.getenv("AG04_GOAL_MYSQL_CONFIG")
    assert configured, "缺少AG04_GOAL_MYSQL_CONFIG，GR-02真实MySQL测试不能跳过"
    values = json.loads(Path(configured).read_text(encoding="utf-8"))
    # 明确私有配置才可选历史AG04或本轮AG07独占组件实例；不借用共享13336服务。
    port=values["port"]
    allowed_ports = {13326,13336}
    # 新任务只接受同时登记的私有端口与同一凭据文件，不能单靠任意端口环境变量扩大访问。
    isolated_config = os.getenv('AG03_TASK_MYSQL_CONFIG')
    if isolated_config:
        isolated = json.loads(Path(isolated_config).read_text(encoding='utf-8'))
        expected = int(os.getenv('AG03_TASK_MYSQL_PORT','13326'))
        assert isolated == values and isolated['port'] == expected
        allowed_ports.add(expected)
    assert type(port) is int and port in allowed_ports
    engine = create_engine(
        URL.create(
            "mysql+pymysql",
            username=values["user"],
            password=values["password"],
            host="127.0.0.1",
            port=port,
            database="dianping_intent",
            query={"charset": "utf8mb4"},
        ),
        pool_pre_ping=True,
    )
    with engine.connect() as connection:
        assert str(connection.execute(text("SELECT VERSION()" )).scalar()).startswith("8.")

    from conversation.store import ConversationStore
    from conversation.task_store import TaskStore
    from service.state import MySqlRunStore

    runs = MySqlRunStore(engine)
    store = TaskStore(runs, ConversationStore(engine))
    suffix = uuid.uuid4().hex
    scope = ConversationScope(user_id="910001", session_id="goal-session-" + suffix, epoch="epoch-goal")
    wire_scope = {"userId": scope.user_id, "sessionId": scope.session_id, "conversationEpoch": scope.epoch}
    source = {
        "sourceMessageId": "goal-source-" + suffix,
        "conversationEpoch": scope.epoch,
        "turnSequence": 1,
        "historyRecorded": True,
    }
    fence = {
        "scope": wire_scope,
        "conversationTaskId": "goal-task-" + suffix,
        "runId": "goal-run-" + suffix,
        "turnId": "goal-turn-" + suffix,
        "focusVersion": 0,
        "taskVersion": 2,
        "executionGeneration": 1,
    }
    admission = {
        "fence": fence,
        "sourceMessageId": source["sourceMessageId"],
        "protocolVersion": "2.3",
        "admissionState": "admitted",
        "mayExecuteTools": True,
        "commandId": None,
    }
    context = {
        "conversationSource": source,
        "taskAdmission": admission,
        "goalContext": {"goalRevision": 1, "planRevision": 1, "effectVersion": 0, "goalIds": ["goal-store"]},
    }
    request = RunRequest(
        schemaVersion="2.3",
        userId=scope.user_id,
        sessionId=scope.session_id,
        runId=fence["runId"],
        traceId="goal-trace-" + suffix,
        query="找一家预算内的火锅店",
        context=context,
    )
    authority = {
        "traceId": request.trace_id,
        "bodySha256": hashlib.sha256(request.query.encode()).hexdigest(),
        "source": source,
        "admission": admission,
        "completedResult": None,
    }
    claim = store.claim(request, authority)
    assert claim["disposition"] == "claimed"
    yield {
        "store": store,
        "runs": runs,
        "engine": engine,
        "scope": scope,
        "source": source,
        "fence": fence,
        "owner": claim["owner"],
        "request": request,
        "request_id": "goal-revision-" + suffix,
    }
    engine.dispose()


def test_v23_control_can_checkpoint_only_closed_goal_state(goal_case):
    """2.3运行的活动目标态已落库且无待定候选时可安全暂停，不能被旧2.2硬编码误报缺检查点。"""
    case=goal_case;request=case["request"]
    # 生产链路在首次DAG执行前创建目标活动态；测试显式走同一入口，不能用手写数据库行伪造已闭合状态。
    assert case["store"].goal_state(case["fence"])["pendingRequestId"] is None
    state={
        "runId":request.run_id,"userId":request.user_id,"sessionId":request.session_id,
        "contextProtocolVersion":"2.3","status":"waiting_confirmation","phase":"confirmation",
        "conversationSource":copy.deepcopy(case["source"]),"completedTasks":{},"taskActions":{},
    }
    case["store"].save_checkpoint(case["fence"],case["owner"],state)
    target={
        "conversationTaskId":case["fence"]["conversationTaskId"],"runId":request.run_id,
        "expectedTaskVersion":case["fence"]["taskVersion"]+1,
        "expectedGeneration":case["fence"]["executionGeneration"]+1,"checkpointRef":request.run_id,
    }
    command={
        "schemaVersion":"2.2","commandId":"goal-control-"+uuid.uuid4().hex,
        "scope":{"userId":case["scope"].user_id,"sessionId":case["scope"].session_id,
            "conversationEpoch":case["scope"].epoch},
        "action":"pause","decision":"apply","focusVersion":1,"targets":[target],
        "sourceMessageId":case["source"]["sourceMessageId"],
    }

    ack=case["store"].apply_once(command)

    assert ack["status"]=="checkpoint_saved" and ack["writeOutcome"]=="none",ack
    saved=case["runs"].load(request.run_id)
    assert saved["contextProtocolVersion"]=="2.3" and saved["taskControlStop"]["action"]=="pause"


def candidate(case: dict) -> dict:
    """返回人工目标候选；公开投影与私有来源并列，不能由生产返回值反推预期。"""
    goal_id = "goal-store"
    outcome = {
        "goalId": goal_id,
        "description": "找到预算内的火锅店",
        "status": "pending",
        "reasonCode": "awaiting_execution",
        "resourceSummary": None,
        "completedConditionLabels": [],
        "missingConditionLabels": ["store_candidates"],
        "allowedActions": [],
        "goalRevision": 2,
        "planRevision": 2,
        "effectVersion": 0,
    }
    return {
        "goalRevision": 2,
        "planRevision": 2,
        "effectVersion": 0,
        "goalContracts": [
            {
                "goalId": goal_id,
                "intent": "store_recommendation",
                "purpose": "selection",
                "sourceRef": {
                    "sourceMessageId": case["source"]["sourceMessageId"],
                    "conversationEpoch": case["scope"].epoch,
                    "start": 0,
                    "end": 10,
                },
                "objectBindings": {},
                "constraintRefs": ["budget"],
                "supersedes": [],
                "incompleteItems": ["store_candidates"],
                "predicateId": "store_candidates_match",
                "expectedEffect": "read_store_candidates",
                "nodeIds": ["read-stores"],
            }
        ],
        "plan": {"nodes": [{"nodeId": "read-stores", "goalIds": [goal_id], "tool": "search_stores"}]},
        "projection": {
            "schemaVersion": "2.3",
            "conversationTaskId": case["fence"]["conversationTaskId"],
            "taskVersion": case["fence"]["taskVersion"],
            "goalRevision": 2,
            "planRevision": 2,
            "effectVersion": 0,
            "aggregateStatus": "partial",
            "outcomes": [outcome],
            "availableActions": [],
        },
    }


def receipt(pending: dict) -> dict:
    """模拟Spring已提交的权威回执；摘要必须与本地候选完全一致。"""
    return {
        "schemaVersion": "2.3",
        "requestId": pending["requestId"],
        "state": "committed",
        "candidateHash": pending["candidateHash"],
        "goalRevision": 2,
        "planRevision": 2,
        "effectVersion": 0,
    }


def test_candidate_is_not_active_until_matching_spring_ack(goal_case):
    """GR-S24：本地先存候选，Spring ACK前不能把新合同当作可执行活动版本。"""
    case = goal_case
    pending = case["store"].stage_goal_revision(
        case["fence"], case["owner"], case["request_id"],
        {"goalRevision": 1, "planRevision": 1, "effectVersion": 0}, candidate(case),
    )
    before = case["store"].goal_state(case["fence"])
    assert before["goalRevision"] == 1 and before["pendingRequestId"] == case["request_id"]
    assert before["goalContracts"] == []
    case["store"].activate_goal_revision(case["fence"], case["owner"], receipt(pending))
    after = case["store"].goal_state(case["fence"])
    assert (after["goalRevision"], after["planRevision"], after["effectVersion"]) == (2, 2, 0)
    assert after["pendingRequestId"] is None and after["goalContracts"][0]["goalId"] == "goal-store"


def test_tool_success_synchronizes_only_the_next_authoritative_effect(goal_case):
    """Spring工具成功可把私有效果同步一版；同版幂等，跳版和另一目标集合均拒绝。"""
    case=goal_case
    pending=case["store"].stage_goal_revision(case["fence"],case["owner"],case["request_id"],
        {"goalRevision":1,"planRevision":1,"effectVersion":0},candidate(case))
    case["store"].activate_goal_revision(case["fence"],case["owner"],receipt(pending))
    advanced={"goalRevision":2,"planRevision":2,"effectVersion":1,"goalIds":["goal-store"]}
    assert case["store"].synchronize_goal_effect(case["fence"],case["owner"],advanced)["changed"] is True
    assert case["store"].goal_state(case["fence"])["effectVersion"]==1
    assert case["store"].synchronize_goal_effect(case["fence"],case["owner"],advanced)["changed"] is False
    with pytest.raises(TaskConflict,match="不连续"):
        case["store"].synchronize_goal_effect(case["fence"],case["owner"],{**advanced,"effectVersion":3})
    with pytest.raises(TaskConflict,match="活动计划"):
        case["store"].synchronize_goal_effect(case["fence"],case["owner"],{**advanced,"goalIds":["goal-other"]})


def test_same_request_is_idempotent_but_changed_candidate_and_cross_scope_source_fail(goal_case):
    """GR-S11/S21：同体回原候选，异体或跨epoch来源不能覆盖已保存候选。"""
    case = goal_case
    first = case["store"].stage_goal_revision(
        case["fence"], case["owner"], case["request_id"],
        {"goalRevision": 1, "planRevision": 1, "effectVersion": 0}, candidate(case),
    )
    same = case["store"].stage_goal_revision(
        case["fence"], case["owner"], case["request_id"],
        {"goalRevision": 1, "planRevision": 1, "effectVersion": 0}, candidate(case),
    )
    assert same == first
    changed = candidate(case)
    changed["goalContracts"][0]["constraintRefs"] = ["different-budget"]
    with pytest.raises(TaskConflict, match="候选冲突"):
        case["store"].stage_goal_revision(
            case["fence"], case["owner"], case["request_id"],
            {"goalRevision": 1, "planRevision": 1, "effectVersion": 0}, changed,
        )
    cross_scope = candidate(case)
    cross_scope["goalContracts"][0]["sourceRef"]["conversationEpoch"] = "other-epoch"
    with pytest.raises(TaskConflict, match="来源"):
        case["store"].stage_goal_revision(
            case["fence"], case["owner"], case["request_id"] + "-cross",
            {"goalRevision": 1, "planRevision": 1, "effectVersion": 0}, cross_scope,
        )


def test_stale_versions_and_mismatched_ack_do_not_activate_candidate(goal_case):
    """GR-S24/S35：旧CAS或错误摘要保持原活动版本，错误ACK进入待核查而不执行。"""
    case = goal_case
    with pytest.raises(TaskConflict, match="目标版本"):
        case["store"].stage_goal_revision(
            case["fence"], case["owner"], case["request_id"],
            {"goalRevision": 2, "planRevision": 1, "effectVersion": 0}, candidate(case),
        )
    pending = case["store"].stage_goal_revision(
        case["fence"], case["owner"], case["request_id"],
        {"goalRevision": 1, "planRevision": 1, "effectVersion": 0}, candidate(case),
    )
    wrong = receipt(pending)
    wrong["candidateHash"] = "0" * 64
    with pytest.raises(TaskConflict, match="回执"):
        case["store"].activate_goal_revision(case["fence"], case["owner"], wrong)
    state = case["store"].goal_state(case["fence"])
    assert state["goalRevision"] == 1 and state["pendingState"] == "needs_attention"


def test_recovery_budget_survives_store_rebuild_and_revision_changes(goal_case):
    """GR-S05/S21：恢复轮数持久化，重启、重连和revision变化都不能清零。"""
    from conversation.store import ConversationStore
    from conversation.task_store import TaskStore
    from service.state import MySqlRunStore

    case = goal_case
    for expected in (1, 2, 3):
        assert case["store"].consume_recovery_round(case["fence"], case["owner"], "goal-store", 3) == expected
    with pytest.raises(TaskConflict, match="预算"):
        case["store"].consume_recovery_round(case["fence"], case["owner"], "goal-store", 3)
    rebuilt = TaskStore(MySqlRunStore(case["engine"]), ConversationStore(case["engine"]))
    assert rebuilt.recovery_rounds(case["fence"], "goal-store") == 3


def test_shared_read_budget_is_atomic_and_survives_store_rebuild(goal_case):
    """GR-S04/S05：共享读取的全部目标预算同事务消费，任一耗尽时不能只推进另一目标。"""
    from conversation.store import ConversationStore
    from conversation.task_store import TaskStore
    from service.state import MySqlRunStore

    case = goal_case
    keys = ("automatic-read:goal-a:read-stores:" + "a" * 64, "automatic-read:goal-b:read-stores:" + "a" * 64)
    assert case["store"].consume_recovery_budget(case["fence"], case["owner"], keys, 1) == {keys[0]: 1, keys[1]: 1}
    with pytest.raises(TaskConflict, match="预算"):
        case["store"].consume_recovery_budget(case["fence"], case["owner"], keys, 1)

    rebuilt = TaskStore(MySqlRunStore(case["engine"]), ConversationStore(case["engine"]))
    assert [rebuilt.recovery_rounds(case["fence"], key) for key in keys] == [1, 1]


def test_lost_ack_can_be_reconciled_only_with_original_candidate_hash(goal_case):
    """GR-S24：模拟Spring提交后ACK丢失；重启只用原requestId和摘要补记，不创建新候选。"""
    from conversation.store import ConversationStore
    from conversation.task_store import TaskStore
    from service.state import MySqlRunStore

    case = goal_case
    pending = case["store"].stage_goal_revision(
        case["fence"], case["owner"], case["request_id"],
        {"goalRevision": 1, "planRevision": 1, "effectVersion": 0}, candidate(case),
    )
    rebuilt = TaskStore(MySqlRunStore(case["engine"]), ConversationStore(case["engine"]))
    assert rebuilt.pending_goal_revision(case["fence"], case["request_id"])["candidateHash"] == pending["candidateHash"]
    rebuilt.activate_goal_revision(case["fence"], case["owner"], receipt(pending))
    assert rebuilt.goal_state(case["fence"])["goalRevision"] == 2
