"""GR-09 十三类目标真实链路与复合剩余恢复验收。

本文件只在显式配置的生产装配夹具中运行：真实分类/规划模型、Agent 服务、
Spring 网关及原生 MySQL 缺一不可。每个参数例使用新合成账号和会话；断言同时
核对 Agent 检查点、Spring 目标投影、实际工具执行表和业务表，不能用回复文案代替。
"""

import json

import pytest

from conversation.facts import public_copy
from tests.task_live_chain_support import command, confirmation, message, run_state, tools
from tests.test_task_intent13_production_live import CASES
from tests.test_task_lifecycle_live import assert_business, fresh


WRITE_TOOLS = {"create_group_buy_order", "pay_mock_order", "request_refund", "submit_complaint"}


def _native_goals(environment, task_id):
    """读取 Spring 当前目标版本的原生行并解码公开结果；重复或旧版本不能混入比对。"""
    task = environment.sql(
        "SELECT protocol_version,goal_revision,plan_revision,effect_version,goal_projection_json "
        "FROM agent_conversation_tasks WHERE conversation_task_id=%s",
        (task_id,),
    )
    assert len(task) == 1 and task[0]["protocol_version"] == "2.3", "新任务必须实际协商目标协议"
    rows = environment.sql(
        "SELECT goal_id,goal_revision,plan_revision,effect_version,status,outcome_json "
        "FROM agent_task_goals WHERE conversation_task_id=%s AND goal_revision=%s ORDER BY goal_id",
        (task_id, task[0]["goal_revision"]),
    )
    projection = task[0]["goal_projection_json"]
    projection = json.loads(projection) if isinstance(projection, str) else projection
    decoded = []
    for row in rows:
        outcome = row["outcome_json"]
        decoded.append({**row, "outcome": json.loads(outcome) if isinstance(outcome, str) else outcome})
    return task[0], projection, decoded


@pytest.mark.parametrize("intent,query,allowed", CASES, ids=[row[0] for row in CASES])
def test_gr09_thirteen_intents_share_context_tool_and_business_truth(production_chain, intent, query, allowed):
    """十三类逐类核真实归属、四类上下文、允许工具和零意外业务写入；复合类另核2.3目标。"""
    environment = production_chain
    case = fresh(environment, voucher=intent == "refund_after_sale")
    _, result = message(environment, case, query.format(**case["resources"]))
    task_rows = environment.sql(
        "SELECT conversation_task_id,intent,protocol_version,task_version,active_run_id,last_run_id "
        "FROM agent_conversation_tasks WHERE session_id=%s",
        (case["sessionId"],),
    )
    actual_tools = tools(environment, case)

    # 三类非业务对话允许直接回复而不创建目标；任何情况下都不能消费业务工具或写业务表。
    if intent in {"greeting", "out_of_scope"} or (intent == "chitchat" and not task_rows):
        assert not task_rows and not actual_tools
        assert_business(environment, case)
        environment.safe(
            "gr09-intent-" + intent + ".json",
            dict(intent=intent, tasks=[], tools=[], business=environment.business(case), status=result["status"]),
        )
        return

    assert len(task_rows) == 1 and task_rows[0]["intent"] == intent
    task_row = task_rows[0]
    task_id = task_row["conversation_task_id"]
    directory_task = environment.directory(case)["currentTask"]
    # 查询型任务可能在HTTP返回前已经终态并移出当前目录；检查点仍必须由该持久任务的原run读取。
    state = run_state(environment, case, directory_task or {
        "activeRunId": task_row["active_run_id"], "lastRunId": task_row["last_run_id"]
    })

    # Agent 检查点和 Spring 原生投影必须引用同一目标集合与三版本，防止只在一侧写成功文案。
    checkpoint_ids = set()
    spring_task = projection = None
    if intent == "composite":
        assert task_row["protocol_version"] == "2.3"
        spring_task, projection, native = _native_goals(environment, task_id)
        outcomes = state.get("goalOutcomes", {}).get("outcomes", [])
        checkpoint_ids = {row["goalId"] for row in outcomes}
        native_ids = {row["goal_id"] for row in native}
        projected_ids = {row["goalId"] for row in (projection or {}).get("outcomes", [])}
        assert checkpoint_ids and checkpoint_ids == native_ids == projected_ids
        assert all(
            (row["goalRevision"], row["planRevision"], row["effectVersion"])
            == (spring_task["goal_revision"], spring_task["plan_revision"], spring_task["effect_version"])
            for row in outcomes
        )
    else:
        # 十三类单目标处理器保持原2.2字节和停点；AG04能力声明不能静默升级旧执行器。
        assert task_row["protocol_version"] == "2.2" and "goalOutcomes" not in state

    # 每条实际工具执行必须属于冻结允许集，并绑定当前任务和该检查点 run；读取咨询不允许升级成写入。
    assert all(row["tool_name"] in allowed for row in actual_tools)
    run_id = task_row["last_run_id"] or task_row["active_run_id"]
    assert all(row["task_id"] == task_id and row["run_id"] == run_id for row in actual_tools)
    assert not any(row["tool_name"] in WRITE_TOOLS for row in actual_tools)
    assert_business(environment, case)
    environment.safe(
        "gr09-intent-" + intent + ".json",
        dict(
            intent=intent,
            task_id=task_id,
            run_id=run_id,
            goal_ids=sorted(checkpoint_ids),
            versions=None if spring_task is None else {key: spring_task[key] for key in ("goal_revision", "plan_revision", "effect_version")},
            tools=actual_tools,
            business=environment.business(case),
            aggregate=state.get("goalOutcomes", {}).get("aggregateStatus"),
            preserved=dict(objects=state.get("contextObjects", []),constraints=state.get("slots", {}),
                corrections=state.get("contextCorrection"),incomplete=state.get("phase")),
        ),
    )


def test_gr09_composite_resume_preserves_completed_goal_and_invalidates_confirmation(production_chain):
    """复合第一目标提交后，暂停/恢复只重做剩余分支；旧确认失效，已完成事实和订单唯一。"""
    environment = production_chain
    case = fresh(environment)
    query = (
        "购买套餐" + case["resources"]["dealId"] + "，数量1份；另外投诉门店"
        + case["resources"]["storeId"] + "，主题是服务问题，正文是商家没有提前通知。两项操作分别确认"
    )
    _, purchase_quote = message(environment, case, query)
    task = environment.directory(case)["currentTask"]
    assert task and task["intent"] == "composite"
    _, complaint_quote = message(environment, case, "确认购买", confirmation=confirmation(environment, case, purchase_quote))
    assert_business(environment, case, orders=1)

    before = run_state(environment, case)
    before_outcomes = before["goalOutcomes"]["outcomes"]
    satisfied = {row["goalId"] for row in before_outcomes if row["status"] == "satisfied"}
    incomplete = {row["goalId"] for row in before_outcomes if row["status"] != "satisfied"}
    completed_order_nodes = {
        key: public_copy(value)
        for key, value in before["completedTasks"].items()
        if isinstance(value, dict) and value.get("orderId")
    }
    assert satisfied and incomplete and completed_order_nodes
    old_confirmation = confirmation(environment, case, complaint_quote)

    # 控制操作本身不执行业务。恢复后旧版本确认必须拒绝，且不能补发订单或投诉。
    assert command(environment, case, "pause").json()["state"] == "committed"
    assert command(environment, case, "resume", task["conversationTaskId"]).json()["state"] == "committed"
    _, stale = environment.message(case, "确认投诉", confirmation=old_confirmation)
    assert stale.status_code == 409
    assert_business(environment, case, orders=1)

    _, refreshed = message(environment, case, "重新准备剩余的投诉确认")
    assert refreshed["status"] == "AWAITING_CONFIRMATION"
    after = run_state(environment, case)
    assert {row["goalId"] for row in after["goalOutcomes"]["outcomes"]} == satisfied | incomplete
    assert all(public_copy(after["completedTasks"].get(key)) == value for key, value in completed_order_nodes.items())
    actual_tools = tools(environment, case)
    assert sum(row["tool_name"] == "create_group_buy_order" for row in actual_tools) == 1
    assert not any(row["tool_name"] == "submit_complaint" for row in actual_tools)

    # 最终再核对 Spring 原生目标行与 Agent 当前结果，证明保存的是同一目标版本而非测试内存副本。
    spring_task, projection, native = _native_goals(environment, task["conversationTaskId"])
    current_ids = {row["goalId"] for row in after["goalOutcomes"]["outcomes"]}
    assert current_ids == {row["goal_id"] for row in native}
    assert current_ids == {row["goalId"] for row in projection["outcomes"]}
    environment.safe(
        "gr09-composite-residual.json",
        dict(
            task_id=task["conversationTaskId"],
            run_id=environment.directory(case)["currentTask"]["lastRunId"],
            goal_ids=sorted(current_ids),
            satisfied_before=sorted(satisfied),
            incomplete_before=sorted(incomplete),
            versions={key: spring_task[key] for key in ("goal_revision", "plan_revision", "effect_version")},
            tools=actual_tools,
            business=environment.business(case),
            stale_confirmation_status=stale.status_code,
        ),
    )
