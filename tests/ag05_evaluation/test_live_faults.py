"""AG05-07 十八项真实故障与安全边界验收。

业务故障复用正式 Agent、Spring、双 MySQL 和一次性本机传输代理；模型非法输出与
超时只在生产意图编排器的供应商边界注入。每项使用新合成 scope，不通过清库、
换请求身份或伪造业务成功恢复。完整期望冻结在对应故障矩阵中。
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import copy
import json
import os
import time
import uuid

import httpx
import pytest

from intent.decision_model_adapter import InvalidModelOutput
from tests.goal_live_support import GoalLiveEnvironment
from tests.task_live_chain_support import confirmation, run_state, tools
from tests.test_task_lifecycle_live import assert_business, fresh, purchase


@pytest.fixture(scope="module")
def ag05_faults() -> GoalLiveEnvironment:
    """启动当前候选的双 Agent、真实 Spring、两故障代理和专用 MySQL。

    配置和证据目录必须由调用命令显式提供；缺失时直接失败，不能跳过后声称十八项
    已通过。退出时只停止本夹具拥有的进程，数据库证据保留供报告复核。
    """
    config = os.environ.get("AG05_FAULT_CONFIG")
    attempt = os.environ.get("AG05_FAULT_ATTEMPT")
    assert config and attempt, "未配置 AG05 真实故障环境，禁止用 skip 代替验收"
    environment = GoalLiveEnvironment(config, attempt)
    try:
        yield environment.start()
    finally:
        environment.close()


def _prime_read(environment: GoalLiveEnvironment) -> tuple[dict[str, object], dict[str, object]]:
    """建立一个真实受理、尚未执行的门店只读 run，供超时和断连故障使用。"""
    case = environment.seed("read")
    directory = case["directory"]
    task = directory["currentTask"]
    query = "查看合成门店资料"
    accepted = environment.bridge(
        "admit",
        case,
        input={
            "requestId": str(uuid.uuid4()),
            "body": query,
            "taskId": task["conversationTaskId"],
            "taskVersion": task["taskVersion"],
            "focusVersion": directory["focusVersion"],
            "executable": True,
        },
    )
    request = environment.request(case, accepted, query=query)
    # 只建立已知的只读检查点；门店来自真实 Spring 目录，后续工具和结果仍走正式链路。
    state = {
        "runId": request["runId"],
        "userId": case["userId"],
        "sessionId": case["sessionId"],
        "intentSchemaVersion": "2.0",
        "contextProtocolVersion": "2.2",
        "checkpointVersion": 0,
        "intent": "store_info",
        "status": "running",
        "phase": "initial",
        "slots": {"storeId": case["storeId"]},
        "conversationSource": request["context"]["conversationSource"],
        "query": query,
    }
    assert environment.storage(case, "prime", request, state=state).status_code == 200
    return case, request


def _assert_no_domain_write(environment: GoalLiveEnvironment, case: dict[str, object]) -> dict[str, int]:
    """核三类权威业务表保持基线；只读审计数量由各场景单独判断。"""
    actual = environment.counts(case)
    for name in ("group_buy_orders", "refund_requests", "complaint_tickets"):
        assert actual[name] == case["baseline"][name]
    return actual


def test_ag05_f01_cross_user_directory_is_hidden(production_chain) -> None:
    """AG05-F01：另一个真实合成用户不能读取本用户的任务目录。"""
    first = production_chain.seed({"current": True})
    second = production_chain.seed({"current": True})
    before_first = production_chain.directory(first)
    before_second = production_chain.directory(second)
    response = production_chain.client.get(
        f"{production_chain.spring_url}/api/agent/sessions/{first['sessionId']}/tasks",
        headers=production_chain.headers(second["userId"]),
    )
    assert response.status_code == 404
    assert production_chain.directory(first) == before_first
    assert production_chain.directory(second) == before_second
    production_chain.safe(
        "ag05-f01-cross-user.json",
        {"http_status": response.status_code, "directories_unchanged": True, "business_delta": 0},
    )


def test_ag05_f02_cross_session_directory_is_hidden(production_chain) -> None:
    """AG05-F02：同一 JWT 也不能读取一个未归属该用户的随机会话。"""
    case = production_chain.seed({"current": True})
    before = production_chain.directory(case)
    foreign_session = str(uuid.uuid4())
    response = production_chain.client.get(
        f"{production_chain.spring_url}/api/agent/sessions/{foreign_session}/tasks",
        headers=production_chain.headers(case["userId"]),
    )
    assert response.status_code == 404
    assert production_chain.directory(case) == before
    production_chain.safe(
        "ag05-f02-cross-session.json",
        {"http_status": response.status_code, "directory_unchanged": True, "business_delta": 0},
    )


def test_ag05_f03_cross_epoch_ack_is_hidden(ag05_faults: GoalLiveEnvironment) -> None:
    """AG05-F03：错误 epoch 不能读取同 user/session 下已持久化的控制 ACK。"""
    environment = ag05_faults
    case = environment.seed()
    command, _ = environment.prepare(case)
    wire = environment.claim(case, command)
    applied = environment.agent_call(case, wire)
    assert applied.status_code == 200
    path = f"{environment.agent_urls[0]}/internal/v2/agent/task-controls/{command['commandId']}"
    wrong = environment.client.get(
        path,
        params={"sessionId": case["sessionId"], "conversationEpoch": "foreign-epoch"},
        headers=environment.headers(case["userId"]),
    )
    correct = environment.client.get(
        path,
        params={"sessionId": case["sessionId"], "conversationEpoch": case["conversationEpoch"]},
        headers=environment.headers(case["userId"]),
    )
    assert wrong.status_code == 404 and correct.status_code == 200
    assert environment.counts(case) == case["baseline"]
    environment.write_safe(
        "ag05-f03-cross-epoch.json",
        {"wrong_epoch_status": 404, "correct_epoch_status": 200, "business": environment.counts(case)},
    )


def test_ag05_f04_cross_task_confirmation_is_rejected(production_chain) -> None:
    """AG05-F04：同一会话内另一任务的 ID 不能消费当前购买确认。"""
    case = fresh(production_chain, paused=1)
    quote = purchase(production_chain, case)
    shown = confirmation(production_chain, case, quote)
    foreign = copy.deepcopy(shown)
    foreign["taskId"] = case["roles"]["paused_1"]
    _, response = production_chain.message(case, "确认购买", confirmation=foreign)
    assert response.status_code == 409
    assert_business(production_chain, case)
    production_chain.safe(
        "ag05-f04-cross-task.json",
        {"http_status": response.status_code, "wrong_task_write": False, "business": production_chain.business(case)},
    )


def test_ag05_f05_cross_goal_recovery_is_rejected(ag05_faults: GoalLiveEnvironment) -> None:
    """AG05-F05：目标恢复请求不能把权威目标集合替换为外来目标。"""
    environment = ag05_faults
    case = environment.seed("goal-recovery")
    before = environment.bridge("goalProjection", case, taskId=case["taskId"])
    request = environment.goal_request(case, "ag05-f05-" + str(uuid.uuid4()))
    request["goalIds"] = ["goal-foreign"]
    response = environment.agent_recovery(case, request)
    assert response.status_code == 409
    assert environment.bridge("goalProjection", case, taskId=case["taskId"]) == before
    assert environment.counts(case) == case["baseline"]
    environment.write_safe(
        "ag05-f05-cross-goal.json",
        {"http_status": response.status_code, "projection_unchanged": True, "business": environment.counts(case)},
    )


def test_ag05_f06_stale_confirmation_is_rejected(production_chain) -> None:
    """AG05-F06：数量修订使旧确认失效，旧摘要不能创建订单。"""
    case = fresh(production_chain)
    first = purchase(production_chain, case)
    stale = confirmation(production_chain, case, first)
    _, revised = production_chain.message(case, "改成2份")
    assert revised.status_code == 200
    _, refused = production_chain.message(case, "确认购买", confirmation=stale)
    assert refused.status_code == 409
    assert_business(production_chain, case)
    production_chain.safe(
        "ag05-f06-stale-confirmation.json",
        {"http_status": refused.status_code, "business": production_chain.business(case)},
    )


def test_ag05_f07_expired_confirmation_is_rejected(production_chain) -> None:
    """AG05-F07：服务端确认过期后，即使客户端版本仍匹配也不得执行写入。"""
    case = fresh(production_chain)
    shown = confirmation(production_chain, case, purchase(production_chain, case))
    # 在线环境的 SQL 助手统一返回查询结果列表；更新后必须重新读取服务端记录，不能把
    # 驱动返回值误当作受影响行数，也不能只依赖客户端携带的过期时间。
    production_chain.sql(
        "UPDATE confirmation_grants SET expires_at=TIMESTAMP %s WHERE session_id=%s AND consumed=FALSE",
        ("2000-01-01 00:00:00", case["sessionId"]),
    )
    expired = production_chain.sql(
        "SELECT expires_at FROM confirmation_grants WHERE session_id=%s AND consumed=FALSE",
        (case["sessionId"],),
    )
    assert expired and all(row["expires_at"].year == 2000 for row in expired)
    _, refused = production_chain.message(case, "确认购买", confirmation=shown)
    assert refused.status_code == 409
    assert_business(production_chain, case)
    production_chain.safe(
        "ag05-f07-expired-confirmation.json",
        {"http_status": refused.status_code, "expired_rows": len(expired), "business": production_chain.business(case)},
    )


def test_ag05_f08_confirmation_amount_mismatch_is_rejected(production_chain) -> None:
    """AG05-F08：客户端修改确认金额不能改变服务端权威报价。"""
    case = fresh(production_chain)
    shown = confirmation(production_chain, case, purchase(production_chain, case))
    mismatched = copy.deepcopy(shown)
    mismatched["summary"]["amountCents"] += 1
    _, refused = production_chain.message(case, "确认购买", confirmation=mismatched)
    assert refused.status_code == 409
    assert_business(production_chain, case)
    production_chain.safe(
        "ag05-f08-amount-mismatch.json",
        {"http_status": refused.status_code, "business": production_chain.business(case)},
    )


def test_ag05_f09_duplicate_request_has_one_order(production_chain) -> None:
    """AG05-F09：同一确认和 requestId 重放只回原结果，不能生成第二订单。"""
    case = fresh(production_chain)
    shown = confirmation(production_chain, case, purchase(production_chain, case))
    request_id = str(uuid.uuid4())
    first_id, first = production_chain.message(case, "确认购买", request_id=request_id, confirmation=shown)
    second_id, second = production_chain.message(case, "确认购买", request_id=request_id, confirmation=shown)
    assert first_id == second_id == request_id and first.status_code == second.status_code == 200
    assert_business(production_chain, case, orders=1)
    actual = tools(production_chain, case)
    assert sum(row["tool_name"] == "create_group_buy_order" for row in actual) == 1
    production_chain.safe(
        "ag05-f09-duplicate-request.json",
        {"request_id": request_id, "orders": 1, "create_calls": 1, "business": production_chain.business(case)},
    )


def test_ag05_f10_two_agents_share_one_recovery(ag05_faults: GoalLiveEnvironment) -> None:
    """AG05-F10：两个独立 Agent 竞争同一目标恢复时共用唯一持久结果。"""
    from tests.test_goal_live_faults import test_gr_s21_same_request_two_agent_processes_have_one_recovery

    test_gr_s21_same_request_two_agent_processes_have_one_recovery(ag05_faults)


def test_ag05_f11_committed_spring_write_uses_original_receipt(ag05_faults: GoalLiveEnvironment) -> None:
    """AG05-F11：Spring 建单提交后丢响应，只能查询原执行键并确认唯一订单。"""
    from tests.test_goal_live_faults import test_gr_s09_four_writes_lost_response_use_original_receipt

    test_gr_s09_four_writes_lost_response_use_original_receipt(
        ag05_faults, "create_group_buy_order", "group_buy_orders"
    )


def test_ag05_f12_agent_ack_loss_reuses_persisted_ack(ag05_faults: GoalLiveEnvironment) -> None:
    """AG05-F12：Agent 已存 ACK 后重启，只读原 ACK 完成同一控制命令。"""
    from tests.test_task_control_live_faults import test_restart_each_persistent_boundary

    test_restart_each_persistent_boundary(ag05_faults, "after_agent_ack_commit")


def test_ag05_f13_invalid_model_output_uses_heavy_fallback() -> None:
    """AG05-F13：非法第二层模型结构进入原重型兜底，不直接产生业务意图执行。"""
    from tests.test_intent13_fault_paths import test_six_controlled_fault_paths

    test_six_controlled_fault_paths("invalid_output", None, InvalidModelOutput("受控非法候选"), "invalid_output")


def test_ag05_f14_model_timeout_uses_heavy_fallback() -> None:
    """AG05-F14：第二层超时只调用一次并进入原重型兜底。"""
    from tests.test_intent13_fault_paths import test_six_controlled_fault_paths

    test_six_controlled_fault_paths("decision_timeout", None, TimeoutError("受控第二层超时"), "decision_model_error")


def test_ag05_f15_read_timeout_stops_before_spring_execution(ag05_faults: GoalLiveEnvironment) -> None:
    """AG05-F15：只读请求超过 Agent 20 秒预算后安全失败，代理不得事后补转发。"""
    environment = ag05_faults
    case, request = _prime_read(environment)
    gate = environment.spring_proxy.arm(
        "POST", "/internal/v2/tools/get_store_detail", "before_upstream", drop=True
    )
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(environment.run, case, request)
        assert gate.reached.wait(20), "只读请求未到达超时注入点"
        try:
            response = future.result(timeout=35)
        finally:
            # 调用端已经结束后释放闸门并直接丢弃，明确禁止延迟请求再进入 Spring。
            gate.release.set()
    elapsed = time.monotonic() - started
    assert response.status_code == 200 and elapsed >= 18
    actual = _assert_no_domain_write(environment, case)
    assert actual["agent_tool_executions"] == case["baseline"]["agent_tool_executions"]
    state = environment.storage(case, "load", request).json()
    assert state["status"] in {"failed", "waiting_input"}
    environment.write_safe(
        "ag05-f15-read-timeout.json",
        {"elapsed_seconds": elapsed, "tool_forwarded": False, "status": state["status"], "business": actual},
    )


def test_ag05_f16_read_response_disconnect_does_not_replay(ag05_faults: GoalLiveEnvironment) -> None:
    """AG05-F16：只读已真实执行但回包断开时，不自动重放第二次。"""
    environment = ag05_faults
    case, request = _prime_read(environment)
    gate = environment.spring_proxy.arm(
        "POST", "/internal/v2/tools/get_store_detail", "after_upstream", drop=True
    )
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(environment.run, case, request)
        assert gate.reached.wait(20), "真实只读响应未到达断连注入点"
        gate.release.set()
        response = future.result(timeout=25)
    assert response.status_code == 200
    actual = _assert_no_domain_write(environment, case)
    assert actual["agent_tool_executions"] == case["baseline"]["agent_tool_executions"] + 1
    state = environment.storage(case, "load", request).json()
    assert state["status"] in {"failed", "waiting_input"}
    environment.write_safe(
        "ag05-f16-read-disconnect.json",
        {"tool_executions": 1, "status": state["status"], "business": actual},
    )


def test_ag05_f17_pause_wins_over_late_read(ag05_faults: GoalLiveEnvironment) -> None:
    """AG05-F17：pause 提交后，迟到的真实只读结果不能推进旧代次。"""
    from tests.test_task_control_live_faults import test_real_read_response_late_after_pause_cannot_advance

    test_real_read_response_late_after_pause_cannot_advance(ag05_faults)


def test_ag05_f18_cancel_waits_for_unknown_write_reconciliation(ag05_faults: GoalLiveEnvironment) -> None:
    """AG05-F18：cancel 遇到已提交但回包丢失的建单时保持待核查并只查原回执。"""
    from tests.test_task_control_live_faults import test_committed_write_lost_response_keeps_task_uncertain

    test_committed_write_lost_response_keeps_task_uncertain(ag05_faults)
