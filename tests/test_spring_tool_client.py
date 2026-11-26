"""补充 Spring 工具客户端的离线开发测试，使用真实契约校验及 httpx.MockTransport。

本模块覆盖 17 工具白名单、内部 JWT 身份、派生幂等键、响应结构及写结果不确定。
所有业务结果与凭证均为明确的合成夹具；不会连接在线 Spring、模型或数据库。
失败用于反馈父侧修复，测试通过也不表示独立验收或真实业务操作成功。
"""

import asyncio
import copy
import json
import time
import uuid

import httpx
import jwt
import pytest

from service.models import RunRequest, ToolFailure
from service.spring_client import SpringToolClient


# 独立列出设计要求的 17 个名称，避免从生产白名单生成预期而掩盖遗漏或旧工具混入。
EXPECTED_TOOLS = (
    "search_stores", "get_store_detail", "list_deal_packages", "get_deal_detail",
    "search_reviews", "list_user_orders", "get_order_detail", "list_user_vouchers",
    "create_purchase_quote", "prepare_refund", "prepare_complaint", "create_group_buy_order",
    "pay_mock_order", "request_refund", "query_coupon", "query_faq", "submit_complaint",
)
# 只有这四个工具提交业务写入；报价和准备工具不属于最终提交，错误分类不能混淆两者。
WRITE_TOOLS = ("create_group_buy_order", "pay_mock_order", "request_refund", "submit_complaint")


def run_request(trace_id="client-trace"):
    """返回 v2 运行请求；工具调用仍使用独立的 v1 工具信封与可信身份。"""
    return RunRequest(
        schemaVersion="2.0", userId="isolated-user", sessionId="isolated-session",
        traceId=trace_id, runId="isolated-run", query="合成工具测试", context={},
    )


def tool_case(name):
    """返回指定工具的完整合法输入和输出，未知测试名称抛 KeyError，避免宽松兜底。

    空列表表示真实包装结构的合成空结果，详情和写结果提供全部必需字段；夹具由测试
    独立定义，不从生产 Schema 自动补字段，确保协议不兼容时会明确失败。
    """
    store_id, deal_id, order_id, voucher_id = (f"isolated-{kind}" for kind in ("store", "deal", "order", "voucher"))
    store = {
        "publicId": store_id, "name": "合成门店", "brandName": "合成品牌", "cityCode": "310100",
        "address": "合成地址", "category": "火锅", "averageSpendCents": 5650,
        "latitude": 31.23, "longitude": 121.47, "open": True, "openingHours": "10:00-22:00",
    }
    deal = {
        "publicId": deal_id, "storeId": store_id, "title": "合成双人套餐", "description": "合成内容",
        "priceCents": 5650, "originalPriceCents": 8000, "inventory": 5,
        "validFrom": "2026-10-01", "validTo": "2030-01-01", "purchaseLimit": 2,
    }
    voucher = {
        "publicId": voucher_id, "orderId": order_id, "dealId": deal_id, "dealTitle": "合成双人套餐",
        "storeId": store_id, "storeName": "合成门店", "status": "UNUSED", "canRefund": True,
        "expiresAt": "2030-01-01T00:00:00Z", "redeemedAt": None,
    }
    order = {
        "orderId": order_id, "dealId": deal_id, "storeId": store_id, "quantity": 1, "totalCents": 5650,
        "status": "PENDING_PAYMENT", "voucherCount": 0, "createdAt": "2026-10-01T00:00:00Z",
        "canReview": False, "vouchers": [], "storeName": "合成门店", "dealTitle": "合成双人套餐",
    }
    paid_order = {**order, "status": "PAID", "voucherCount": 1, "vouchers": [voucher]}
    # 合成确认引用只出现在私有工具结果中，不用它们代替用户确认或真实 Spring 授权。
    quote = {
        "quoteId": "isolated-quote", "dealId": deal_id, "quantity": 1, "subtotalCents": 5650,
        "discountCents": 0, "totalCents": 5650, "expiresAt": "2030-01-01T00:00:00Z",
        "confirmationGrantId": "isolated-confirmation", "dealVersion": 1,
        "confirmationExpiresAt": "2030-01-01T00:00:00Z", "confirmationRuleVersion": "deal-v1",
    }
    refund_preparation = {
        "voucherId": voucher_id, "orderId": order_id, "dealTitle": "合成双人套餐", "amountCents": 5650,
        "expiresAt": "2030-01-01T00:00:00Z", "confirmationGrantId": "isolated-confirmation",
        "confirmationExpiresAt": "2030-01-01T00:00:00Z", "confirmationRuleVersion": "refund-v1",
    }
    refund_input = {"voucherId": voucher_id, "reason": "合成退款原因", "confirmationGrantId": "isolated-confirmation"}
    cases = {
        "search_stores": ({"cityCode": "310100", "category": "火锅"}, {"stores": [store]}),
        "get_store_detail": ({"storeId": store_id}, {"store": store}),
        "list_deal_packages": ({"storeId": store_id}, {"deals": [deal]}),
        "get_deal_detail": ({"dealId": deal_id}, {"deal": deal}),
        "search_reviews": ({"storeId": store_id}, {"reviews": []}),
        "list_user_orders": ({}, {"orders": [order]}),
        "get_order_detail": ({"orderId": order_id}, {"order": order}),
        "list_user_vouchers": ({}, {"vouchers": [voucher]}),
        "create_purchase_quote": ({"dealId": deal_id, "quantity": 1}, quote),
        "prepare_refund": ({"voucherId": voucher_id}, refund_preparation),
        "prepare_complaint": ({}, {"orderId": "", "confirmationGrantId": "isolated-confirmation"}),
        "create_group_buy_order": ({"quoteId": "isolated-quote", "confirmationGrantId": "isolated-confirmation"}, order),
        "pay_mock_order": ({"orderId": order_id, "confirmationGrantId": "isolated-confirmation"}, paid_order),
        "request_refund": (refund_input, {
            "requestId": "isolated-refund", "voucherId": voucher_id, "status": "REQUESTED",
            "reason": "合成退款原因", "createdAt": "2026-10-01T00:00:00Z",
        }),
        "query_coupon": ({}, {"coupons": []}),
        "query_faq": ({"question": "团购退款规则是什么"}, {"faqs": []}),
        "submit_complaint": ({"subject": "服务问题", "description": "合成投诉内容", "confirmationGrantId": "isolated-confirmation"}, {
            "ticketId": "isolated-ticket", "status": "OPEN", "subject": "服务问题", "createdAt": "2026-10-01T00:00:00Z",
        }),
    }
    return copy.deepcopy(cases[name])


def build_client(handler):
    """建立真实 Spring 客户端，记录实际 HTTP 请求；handler 决定隔离边界响应或异常。"""
    secret, calls = uuid.uuid4().hex + uuid.uuid4().hex, []

    def respond(request):
        """保存真实序列化结果后调用响应函数，不替换客户端内部校验或错误处理。"""
        calls.append(request)
        return handler(request)

    client = SpringToolClient("https://spring-client-test.invalid", secret, httpx.MockTransport(respond))
    return client, secret, calls


def success(data):
    """返回合法信封；FAQ明确模拟具备交付能力的新版实例，旧版拒绝另由兼容反例验证。"""
    headers={"X-Knowledge-Authority":"delivery-v1"} if "faqs" in data else {}
    return httpx.Response(200, headers=headers,json={"schemaVersion": "1.1", "ok": True, "data": data, "error": None})


@pytest.mark.parametrize("name", EXPECTED_TOOLS)
def test_all_seventeen_tools_use_subject_jwt_and_derived_idempotency(name):
    """17 工具全部经过真实 HTTP 客户端，内部 JWT 与幂等键取自可信请求身份。"""
    payload, data = tool_case(name)
    client, secret, calls = build_client(lambda request: success(data))
    before = int(time.time())
    result = asyncio.run(client.invoke(name, payload, run_request(), "isolated-task", action_version=3))
    after = int(time.time())

    # 白名单数量和名称由独立预期约束；检查具体返回值，而非仅检查替身被调用。
    assert set(client.contracts.by_name) == set(EXPECTED_TOOLS)
    assert result == data
    assert len(calls) == 1
    request = calls[0]
    assert request.method == "POST"
    assert request.url.host == "spring-client-test.invalid"
    assert request.url.path == f"/internal/v1/tools/{name}"
    claims = jwt.decode(request.headers["Authorization"].removeprefix("Bearer "), secret, algorithms=["HS256"])
    assert claims["sub"] == "isolated-user"
    assert before + 60 <= claims["exp"] <= after + 60
    assert json.loads(request.content) == {
        "schemaVersion": "1.1", "userId": "isolated-user", "sessionId": "isolated-session",
        "traceId": "client-trace", "runId": "isolated-run", "taskId": "isolated-task",
        "actionVersion": 3, "idempotencyKey": "isolated-run:isolated-task:3", "payload": payload,
    }


@pytest.mark.parametrize("name", ["top_menu", "claim_coupon", "request_refund/other", "https://example.invalid/tool"])
def test_unknown_or_model_supplied_tool_names_are_blocked_before_http(name):
    """旧工具、未开放写工具及模型指定地址不得访问 HTTP 边界。"""
    client, _, calls = build_client(lambda request: success({}))
    with pytest.raises(ValueError, match="白名单"):
        asyncio.run(client.invoke(name, {}, run_request(), "blocked-task"))
    assert calls == []


@pytest.mark.parametrize(("name", "payload"), [
    ("search_stores", {"latitude": 100}),
    ("list_deal_packages", {}),
    ("query_coupon", {"userId": "another-user"}),
    ("query_coupon", {"idempotencyKey": "model-controlled"}),
    ("query_coupon", {"url": "https://example.invalid"}),
])
def test_invalid_inputs_cannot_override_required_scope_or_trusted_identity(name, payload):
    """非法坐标/缺门店与私有身份、幂等键、地址字段均在发请求前被实际契约校验拒绝。"""
    client, _, calls = build_client(lambda request: success({}))
    with pytest.raises(ValueError, match="协议结构"):
        asyncio.run(client.invoke(name, payload, run_request(), "invalid-task"))
    assert calls == []


def test_trace_changes_preserve_idempotency_but_task_or_action_changes_do_not():
    """重连 traceId 改变不产生新写动作，任务与动作版本改变才派生不同幂等身份。"""
    payload, data = tool_case("request_refund")
    client, _, calls = build_client(lambda request: success(data))

    async def invoke_rounds():
        """依次发四次隔离请求，覆盖同动作重连与两个新动作，不进行自动重试。"""
        for trace, task, version in (
            ("trace-a", "refund", 1), ("trace-b", "refund", 1),
            ("trace-c", "other-refund", 1), ("trace-d", "refund", 2),
        ):
            await client.invoke("request_refund", payload, run_request(trace), task, version)

    asyncio.run(invoke_rounds())
    bodies = [json.loads(request.content) for request in calls]
    assert [body["idempotencyKey"] for body in bodies] == [
        "isolated-run:refund:1", "isolated-run:refund:1",
        "isolated-run:other-refund:1", "isolated-run:refund:2",
    ]
    assert [body["traceId"] for body in bodies] == ["trace-a", "trace-b", "trace-c", "trace-d"]


def test_goal_protocol_uses_v21_envelope_and_persisted_goal_fence():
    """2.3运行必须携带2.1目标围栏；不能落回无目标版本的1.1或2.0工具信封。"""
    payload, data = tool_case("list_user_orders")
    goal = {"goalRevision": 4, "planRevision": 5, "effectVersion": 2, "goalIds": ["goal-a"]}
    client, _, calls = build_client(lambda request: httpx.Response(
        200, json={"schemaVersion": "2.1", "ok": True, "data": data, "error": None, "goalContext": goal}))
    fence = {"scope": {"userId": "isolated-user", "sessionId": "isolated-session", "conversationEpoch": "epoch-goal"},
             "conversationTaskId": "conversation-goal", "runId": "isolated-run", "turnId": "turn-goal",
             "focusVersion": 2, "taskVersion": 3, "executionGeneration": 1}
    request = RunRequest(schemaVersion="2.3", userId="isolated-user", sessionId="isolated-session",
                         traceId="trace-goal", runId="isolated-run", query="查询原订单",
                         context={"taskAdmission": {"fence": fence}, "goalContext": goal})

    assert asyncio.run(client.invoke("list_user_orders", payload, request, "read-orders", 6)) == data
    sent = json.loads(calls[0].content)
    assert calls[0].url.path == "/internal/v2/tools/list_user_orders"
    assert sent["schemaVersion"] == "2.1" and sent["taskFence"] == fence and sent["goalFence"] == goal


def test_goal_write_accepts_only_same_or_next_authoritative_effect_version():
    """业务成功后采用Spring返回版本；跨目标、跳版或倒退都按结果不明处理，不能继续执行。"""
    payload,data=tool_case("create_group_buy_order")
    before={"goalRevision":2,"planRevision":2,"effectVersion":0,"goalIds":["goal-order"]}
    after={**before,"effectVersion":1}
    client,_,_=build_client(lambda request:httpx.Response(200,json={
        "schemaVersion":"2.1","ok":True,"data":data,"error":None,"goalContext":after}))
    fence={"scope":{"userId":"isolated-user","sessionId":"isolated-session","conversationEpoch":"epoch-goal"},
        "conversationTaskId":"conversation-goal","runId":"isolated-run","turnId":"turn-goal",
        "focusVersion":2,"taskVersion":3,"executionGeneration":1}
    request=RunRequest(schemaVersion="2.3",userId="isolated-user",sessionId="isolated-session",
        traceId="trace-goal",runId="isolated-run",query="确认购买",
        context={"taskAdmission":{"fence":fence},"goalContext":dict(before)})

    assert asyncio.run(client.invoke("create_group_buy_order",payload,request,"write-order",1))==data
    assert request.context["goalContext"]==after


@pytest.mark.parametrize("name", ["list_user_orders", *WRITE_TOOLS])
@pytest.mark.parametrize("failure_kind", ["timeout", "connection"])
def test_transport_failure_marks_writes_uncertain_without_automatic_retry(name, failure_kind):
    """写响应丢失必须标记结果不确定且不可直接重试；只读连接故障可重试。"""
    payload, _ = tool_case(name)

    def fail(request):
        """在真实 HTTP 边界模拟超时或连接中断，避免假返回成功数据掩盖错误。"""
        error_type = httpx.ReadTimeout if failure_kind == "timeout" else httpx.ConnectError
        raise error_type("隔离测试内部诊断", request=request)

    client, _, calls = build_client(fail)
    with pytest.raises(ToolFailure) as caught:
        asyncio.run(client.invoke(name, payload, run_request(), "uncertain-task"))
    error = caught.value
    assert error.code == "DEPENDENCY_UNAVAILABLE"
    assert error.uncertain is (name in WRITE_TOOLS)
    assert error.retryable is (name not in WRITE_TOOLS)
    assert "隔离测试内部诊断" not in str(error)
    assert len(calls) == 1


@pytest.mark.parametrize("name", ["list_user_orders", "request_refund"])
@pytest.mark.parametrize("failure_kind", ["not_json", "missing_envelope", "contradictory_envelope", "http_failure"])
def test_invalid_http_or_result_envelopes_have_stable_failure_and_write_uncertainty(name, failure_kind):
    """非法 JSON、缺字段、矛盾成功标记及错误 HTTP 状态不能被误当成业务成功。"""
    payload, data = tool_case(name)

    def malformed(request):
        """每次仅改变一个响应边界，定位客户端对信封和 HTTP 状态的处理。"""
        if failure_kind == "not_json":
            return httpx.Response(200, text="隔离测试内部非 JSON 内容")
        if failure_kind == "missing_envelope":
            return httpx.Response(200, json={"ok": True, "data": data})
        if failure_kind == "contradictory_envelope":
            return httpx.Response(200, json={
                "schemaVersion": "1.1", "ok": True, "data": data,
                "error": {"code": "INTERNAL_ERROR", "message": "合成错误", "retryable": False},
            })
        return httpx.Response(500, json={"schemaVersion": "1.1", "ok": True, "data": data, "error": None})

    client, _, calls = build_client(malformed)
    with pytest.raises(ToolFailure) as caught:
        asyncio.run(client.invoke(name, payload, run_request(), "malformed-task"))
    assert caught.value.code == "DEPENDENCY_UNAVAILABLE"
    assert caught.value.uncertain is (name in WRITE_TOOLS)
    assert caught.value.retryable is (name not in WRITE_TOOLS)
    assert len(calls) == 1


@pytest.mark.parametrize(("name", "data"), [
    ("list_user_orders", {"orders": [{}]}),
    ("request_refund", {"requestId": "isolated-refund", "voucherId": "isolated-voucher", "status": "ALREADY_PAID",
                        "reason": "合成原因", "createdAt": "2026-10-01T00:00:00Z"}),
    ("create_group_buy_order", {**tool_case("create_group_buy_order")[1], "totalCents": 1.25}),
])
def test_invalid_business_data_uses_tool_failure_and_preserves_write_uncertainty(name, data):
    """合法信封里的损坏业务字段也须转稳定错误，写请求已发出时不能丢失不确定标记。"""
    payload, _ = tool_case(name)
    client, _, calls = build_client(lambda request: success(data))
    # 三个边界分别为订单必填字段缺失、退款状态越界和金额非整数分；不能仅校验外层信封。
    with pytest.raises(ToolFailure) as caught:
        asyncio.run(client.invoke(name, payload, run_request(), "invalid-data-task"))
    # 后端已收到合法输入，损坏响应不能证明写入未发生，因此必须保留安全的错误分类。
    assert caught.value.code == "DEPENDENCY_UNAVAILABLE"
    assert caught.value.uncertain is (name in WRITE_TOOLS)
    assert caught.value.retryable is (name not in WRITE_TOOLS)
    assert len(calls) == 1


@pytest.mark.parametrize(("status", "code", "uncertain"), [
    (403, "FORBIDDEN", False), (500, "INTERNAL_ERROR", True),
])
def test_backend_rejection_and_server_failure_have_different_write_certainty(status, code, uncertain):
    """明确授权拒绝与服务端故障分别处理；后者可能已经写入，不能等同于明确未提交。"""
    payload, _ = tool_case("request_refund")
    client, _, calls = build_client(lambda request: httpx.Response(status, json={
        "schemaVersion": "1.1", "ok": False, "data": {},
        "error": {"code": code, "message": "合成后端失败", "retryable": False},
    }))
    with pytest.raises(ToolFailure) as caught:
        asyncio.run(client.invoke("request_refund", payload, run_request(), "backend-error-task"))
    assert caught.value.code == code
    assert caught.value.uncertain is uncertain
    assert len(calls) == 1
