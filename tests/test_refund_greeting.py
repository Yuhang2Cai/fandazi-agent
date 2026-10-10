"""退款中途问候回归：执行真实服务和协议，检查结束旧流程且不产生退款工具副作用。"""

import copy

import pytest

from tests.test_agent_service_api import build, events, send


def waiting_refund(phase):
    """通过真实多轮接口进入指定暂停阶段，合成工具只替代外部业务系统。"""
    client, secret, store, tools, classifier = build()
    events(send(client, secret, "我要退款"))
    if phase in {"reason", "confirmation"}:
        events(send(client, secret, "选择团购券 fixture-voucher-1"))
    if phase == "confirmation":
        events(send(client, secret, "行程改变"))
    assert store.load("fixture-run")["phase"] == phase
    return client, secret, store, tools, classifier


@pytest.mark.parametrize("phase", ["voucherId", "reason", "confirmation"])
def test_greeting_cancels_waiting_refund_without_consuming_slots_or_tools(phase):
    """三个暂停点都先识别问候，结束退款并回复；你好不能变成原因或触发准备/提交。"""
    client, secret, store, tools, classifier = waiting_refund(phase)
    before = store.load("fixture-run")
    calls = copy.deepcopy(tools.calls)
    classifier.intent = "greeting"
    output = events(send(client, secret, "你好"))
    assert classifier.calls[-1] == "你好"
    assert output[-1]["eventType"] == "run_completed"
    assert output[-1]["status"] == "cancelled"
    assert output[-1]["payload"]["message"] == "你好，我是饭搭子助手。\n已结束本次退款流程。"
    assert store.load("fixture-run")["status"] == "cancelled"
    assert store.load("fixture-run")["slots"] == before["slots"]
    assert tools.calls == calls
    assert all(event["eventType"] not in {"input_required", "confirmation_required", "card"} for event in output)
    # 旧确认即使带可信布尔也不能复活已结束任务；新任务由上游使用新的runId重新开始。
    rejected = events(send(client, secret, "确认退款", confirmed=True))
    assert rejected[-1]["eventType"] == "error"
    assert rejected[-1]["payload"]["code"] == "CONFLICT"
    assert tools.calls == calls
    classifier.intent = "refund_after_sale"
    fresh = events(send(client, secret, "我要退款", run="new-refund-run"))
    assert fresh[-1]["payload"]["inputKey"] == "voucherId"
    assert store.load("new-refund-run")["slots"] == {}


def test_greeting_after_engine_restart_ends_persisted_refund():
    """恢复进程仍对新自由文本识别意图，而不因已有检查点吞掉问候。"""
    _, _, store, tools, _ = waiting_refund("reason")
    client, secret, _, _, classifier = build("greeting", store=store, tools=tools)
    count = len(tools.calls)
    output = events(send(client, secret, "您好"))
    assert classifier.calls == ["您好"]
    assert output[-1]["status"] == "cancelled"
    assert len(tools.calls) == count


def test_business_reason_containing_greeting_is_not_keyword_cancelled():
    """是否问候只服从已有分类器；含问候字样的业务原因不能被子串匹配误取消。"""
    client, secret, store, tools, classifier = waiting_refund("reason")
    reason = "店员只说了你好就不理人了，我要退款"
    output = events(send(client, secret, reason))
    assert classifier.calls[-1] == reason
    assert output[-1]["eventType"] == "confirmation_required"
    assert store.load("fixture-run")["slots"]["reason"] == reason
    assert tools.calls[-1][0] == "prepare_refund"
    assert not any(call[0] == "request_refund" for call in tools.calls)


def test_trusted_voucher_choice_and_confirmation_bypass_free_text_classification():
    """精确候选选择和可信确认沿用任务，不让分类模型改写已选择资源或确认动作。"""
    client, secret, _, tools, classifier = waiting_refund("voucherId")
    count = len(classifier.calls)
    classifier.intent = "greeting"
    selected = events(send(client, secret, "选择团购券 fixture-voucher-2"))
    assert selected[-1]["payload"]["inputKey"] == "reason"
    assert len(classifier.calls) == count
    classifier.intent = "refund_after_sale"
    events(send(client, secret, "行程改变"))
    count = len(classifier.calls)
    classifier.intent = "greeting"
    confirmed = events(send(client, secret, "确认退款", confirmed=True))
    assert confirmed[-1]["status"] == "succeeded"
    assert len(classifier.calls) == count
    assert sum(call[0] == "request_refund" for call in tools.calls) == 1


def test_uncertain_write_is_not_disguised_as_cancelled_by_greeting():
    """写入结果不确定优先核查，不能承诺问候已撤销可能发出的退款申请。"""
    client, secret, store, tools, classifier = waiting_refund("confirmation")
    state = store.load("fixture-run")
    state["inFlightWrite"] = "request_refund"
    store.save(state)
    classifier.intent = "greeting"
    count = len(classifier.calls)
    tool_count = len(tools.calls)
    output = events(send(client, secret, "你好"))
    assert output[-1]["eventType"] == "error"
    assert output[-1]["payload"]["code"] == "CONFLICT"
    assert len(classifier.calls) == count
    assert len(tools.calls) == tool_count
    assert store.load("fixture-run")["uncertain"] is True
