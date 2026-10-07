"""补充新 Agent 只读工作流的开发测试，依赖真实 RunEngine、create_app 与 SpringToolClient。

分类和槽位模型使用显式替身，Spring HTTP 使用 MockTransport，状态仓库复用现有测试
MemoryStore。测试实际发送内部请求并解析 NDJSON，不访问在线模型、数据库或 Spring。
本模块的通过结果仅表示离线开发测试，不能替代独立验收或真实业务端到端运行。
"""

import copy
import json
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient

from service.app import create_app
from service.engine import RunEngine
from service.spring_client import SpringToolClient
from tests.test_agent_service_api import Classifier, MemoryStore, events, send


# 资源与日期均为合成夹具，不来自用户或业务数据库；公开编号只用于协议与恢复测试。
STORE_ID = "00000000-0000-4000-8000-000000000101"
DEAL_ID = "00000000-0000-4000-8000-000000000201"
ORDER_ID = "00000000-0000-4000-8000-000000000301"
CITY_CODE = "310100"


class SlotExtractor:
    """模拟槽位抽取网络边界，保留实际调用记录，恢复轮次应直接使用持久化槽位。"""

    def __init__(self, slots):
        """接收本测试明确指定的业务槽位，复制后保存，不推断任何用户身份或资源。"""
        self.slots = copy.deepcopy(slots)
        self.calls = []

    async def extract(self, query, context):
        """返回独立槽位快照并记录输入，避免共享对象意外帮助状态机通过恢复测试。"""
        self.calls.append((query, copy.deepcopy(context)))
        return copy.deepcopy(self.slots)


def store_row():
    """构造工具契约要求的完整合成门店，卡片字段仍由真实状态机投影和校验。"""
    return {
        "publicId": STORE_ID, "name": "只读测试门店", "brandName": "合成品牌",
        "cityCode": CITY_CODE, "address": "合成地址", "category": "火锅",
        "averageSpendCents": 5650, "latitude": 31.23, "longitude": 121.47,
        "open": True, "openingHours": "10:00-22:00",
    }


def deal_row():
    """提供完整套餐业务包装数据，价格为整数分，日期保持契约中的业务日期格式。"""
    return {
        "publicId": DEAL_ID, "storeId": STORE_ID, "title": "只读测试双人套餐",
        "description": "合成套餐内容", "priceCents": 5650, "originalPriceCents": 8000,
        "inventory": 5, "validFrom": "2026-10-01", "validTo": "2030-01-01", "purchaseLimit": 2,
    }


def order_row():
    """提供本人订单的完整合成事实；不补造可退款或可评价资格。"""
    return {
        "orderId": ORDER_ID, "dealId": DEAL_ID, "storeId": STORE_ID, "quantity": 1,
        "totalCents": 5650, "status": "PENDING_PAYMENT", "voucherCount": 0,
        "createdAt": "2026-10-01T00:00:00Z", "canReview": False, "vouchers": [],
        "storeName": "只读测试门店", "dealTitle": "只读测试双人套餐",
    }


def test_voucher_query_is_read_only_and_emits_distinct_click_targets():
    """模型指定券查询时只查本人券；即使携带确认布尔也不准备退款，不自动导航或泄露令牌。"""
    vouchers = [{"publicId": str(uuid.uuid4()), "orderId": ORDER_ID, "dealId": DEAL_ID,
                 "dealTitle": "合成券套餐", "storeId": STORE_ID, "storeName": "合成门店",
                 "status": "UNUSED", "canRefund": False, "expiresAt": "2030-01-01T00:00:00Z",
                 "redeemedAt": None, "amountCents": None} for _ in range(2)]
    client, secret, repository, calls, _, _ = build_read_app(
        "group_buy_order", {"operation": "query", "queryTarget": "vouchers", "orderId": ORDER_ID},
        "list_user_vouchers", {"vouchers": vouchers})
    output = events(send(client, secret, "查询这个订单的团购券", confirmed=True))
    # 真实状态机和协议校验必须保留两个独立 ID，不能退回首张券或其他订单读取。
    assert_successful_read(output, "list_user_vouchers")
    assert calls[0]["body"]["payload"] == {"orderId": ORDER_ID}
    cards = [item["payload"]["card"] for item in output if item["eventType"] == "card"]
    assert [card["resourceId"] for card in cards] == [row["publicId"] for row in vouchers]
    assert all(card["actions"][0]["actionType"] == "open_voucher" for card in cards)
    assert repository.load("fixture-run")["status"] == "succeeded"


def build_read_app(intent, slots, expected_tool, result, *, store=None):
    """创建真实应用和状态机，返回客户端、短时测试密钥、仓库及 HTTP 调用记录。

    MockTransport 仅允许指定读取工具，任何购买准备或额外 HTTP 调用都会报错，
    后续断言仍检查实际 NDJSON 与 HTTP 载荷，不能只凭替身没有异常判断业务成功。
    """
    secret = uuid.uuid4().hex + uuid.uuid4().hex
    repository = store if store is not None else MemoryStore()
    classifier, extractor, calls = Classifier(intent), SlotExtractor(slots), []

    def respond(request):
        """接收真实客户端序列化的请求，仅返回本测试允许的合成业务数据。"""
        payload = json.loads(request.content)
        calls.append({"path": request.url.path, "body": payload})
        assert request.url.path == f"/internal/v1/tools/{expected_tool}", "只读流程调用了额外工具"
        return httpx.Response(200, json={
            "schemaVersion": "1.1", "ok": True, "data": copy.deepcopy(result), "error": None,
        })

    # 保持 Spring 客户端、状态机、公开事件构造和契约校验全部真实，只隔离 HTTP 网络。
    tools = SpringToolClient("https://spring-read-test.invalid", secret, httpx.MockTransport(respond))
    engine = RunEngine(classifier, extractor, tools, repository)
    client = TestClient(create_app(engine=engine, internal_secret=secret))
    return client, secret, repository, calls, classifier, extractor


def assert_successful_read(output, expected_tool):
    """检查业务终态、工具摘要和本轮事件顺序，防止把 HTTP 200 或进度事件当作成功。"""
    assert output[-1]["eventType"] == "run_completed", output
    assert output[-1]["status"] == "succeeded", output
    assert not any(item["eventType"] in {"confirmation_required", "error"} for item in output)
    tool_results = [item["payload"]["toolName"] for item in output if item["eventType"] == "tool_result"]
    assert tool_results == [expected_tool]
    assert [item["sequence"] for item in output] == list(range(len(output)))


@pytest.mark.parametrize("with_order_id", [False, True])
def test_order_query_never_prepares_a_purchase_even_with_deal_and_confirmation(with_order_id):
    """订单查询即使带套餐编号和确认布尔，也只能读订单，不能创建报价、订单或支付。"""
    slots = {"operation": "query", "dealId": DEAL_ID}
    if with_order_id:
        slots["orderId"] = ORDER_ID
    expected_tool = "get_order_detail" if with_order_id else "list_user_orders"
    response_data = {"order": order_row()} if with_order_id else {"orders": [order_row()]}
    client, secret, repository, calls, classifier, extractor = build_read_app(
        "group_buy_order", slots, expected_tool, response_data,
    )

    # 输入明确指定查询操作，可信确认不能把当前只读目标升级成另一个购买目标。
    output = events(send(client, secret, "查询我的团购订单", confirmed=True))

    assert_successful_read(output, expected_tool)
    assert [call["path"] for call in calls] == [f"/internal/v1/tools/{expected_tool}"]
    assert calls[0]["body"]["payload"] == ({"orderId": ORDER_ID} if with_order_id else {})
    cards = [item["payload"]["card"] for item in output if item["eventType"] == "card"]
    assert len(cards) == 1
    assert cards[0]["cardType"] == "order"
    assert cards[0]["data"]["orderId"] == ORDER_ID
    assert cards[0]["data"]["totalCents"] == 5650
    assert repository.load("fixture-run")["status"] == "succeeded"
    assert classifier.calls == ["查询我的团购订单"]
    assert len(extractor.calls) == 1


@pytest.mark.parametrize(("intent", "tool", "result"), [
    ("store_info", "get_store_detail", {"store": store_row()}),
    ("review_query", "search_reviews", {"reviews": []}),
    ("deal_recommendation", "list_deal_packages", {"deals": [deal_row()]}),
])
def test_store_id_question_resumes_after_engine_recreation(intent, tool, result):
    """门店/评价缺门店时追问编号，套餐发现缺范围时追问城市；完整 UUID 补充仍能恢复门店读取。"""
    client, secret, repository, first_calls, classifier, extractor = build_read_app(intent, {}, tool, result)
    first = events(send(client, secret, "查询合成门店信息"))
    persisted = repository.load("fixture-run")

    # 先实际执行恢复轮，再检查首轮事件；契约未融合时仍能留下恢复行为的失败定位证据。
    restored, next_secret, _, second_calls, next_classifier, next_extractor = build_read_app(
        intent, {}, tool, result, store=repository,
    )
    second = events(send(restored, next_secret, STORE_ID))

    assert first_calls == []
    expected_key = "cityCode" if intent == "deal_recommendation" else "storeId"
    assert persisted["phase"] == expected_key
    assert persisted["status"] == "waiting_input"
    assert_successful_read(second, tool)
    assert second_calls[0]["body"]["payload"] == {"storeId": STORE_ID}
    assert classifier.calls == ["查询合成门店信息"]
    assert len(extractor.calls) == 1
    assert next_classifier.calls == next_extractor.calls == []
    assert first[-1]["eventType"] == "input_required", first
    assert first[-1]["payload"]["inputKey"] == expected_key
    assert first[-1]["status"] == "waiting_input"
    assert {item["runId"] for item in first + second} == {"fixture-run"}
    assert first[0]["traceId"] != second[0]["traceId"]


def test_deal_discovery_requires_scope_even_if_extractor_returns_deal_id():
    """单独套餐编号不能替代城市/门店范围；缺范围继续等待城市，不能触发购买准备。"""
    client, secret, repository, calls, _, _ = build_read_app(
        "deal_recommendation", {"dealId": DEAL_ID}, "list_deal_packages", {"deals": []},
    )
    output = events(send(client, secret, "推荐团购套餐"))

    assert calls == []
    assert repository.load("fixture-run")["phase"] == "cityCode"
    assert output[-1]["eventType"] == "input_required", output
    assert output[-1]["payload"]["inputKey"] == "cityCode"
    assert output[-1]["status"] == "waiting_input"


def test_city_code_question_restores_category_in_the_correct_spring_field():
    """无城市时先追问，恢复后把原品类放到 category，不能误用 keyword 或默认城市。"""
    client, secret, repository, first_calls, classifier, _ = build_read_app(
        "store_recommendation", {"category": "火锅"}, "search_stores", {"stores": [store_row()]},
    )
    first = events(send(client, secret, "推荐附近的团购火锅门店"))
    paused = repository.load("fixture-run")
    restored, next_secret, _, calls, next_classifier, next_extractor = build_read_app(
        "store_recommendation", {}, "search_stores", {"stores": [store_row()]}, store=repository,
    )
    second = events(send(restored, next_secret, CITY_CODE))

    # 输入补充必须恢复原条件且仅调用一次搜索，不在缺定位时构造经纬度或距离筛选。
    assert first_calls == []
    assert paused["slots"] == {"category": "火锅"}
    assert paused["phase"] == "cityCode"
    assert_successful_read(second, "search_stores")
    assert calls[0]["body"]["payload"] == {"cityCode": CITY_CODE, "category": "火锅"}
    assert next_classifier.calls == next_extractor.calls == []
    assert classifier.calls == ["推荐附近的团购火锅门店"]
    assert first[-1]["eventType"] == "input_required", first
    assert first[-1]["payload"]["inputKey"] == "cityCode"
    assert first[-1]["status"] == "waiting_input"
    assert repository.load("fixture-run")["slots"] == {"cityCode": CITY_CODE, "category": "火锅"}


@pytest.mark.parametrize(("intent", "tool", "query", "result", "payload"), [
    ("coupon", "query_coupon", "查询我的优惠券", {"coupons": []}, {}),
    ("faq", "query_faq", "团购券退款规则是什么", {"faqs": []}, {"question": "团购券退款规则是什么"}),
])
def test_parameter_free_reads_do_not_wait_for_unused_slot_model(intent, tool, query, result, payload):
    """没有缺失参数的已分类读取不调用槽位模型，避免模型超时挡住本可直接执行的真实工具。"""
    client, secret, repository, calls, classifier, extractor = build_read_app(intent, {}, tool, result)
    output = events(send(client, secret, query))
    assert_successful_read(output, tool)
    # 仍执行三层分类与真实客户端/Schema，优化的只是业务上无用的后续槽位调用。
    assert classifier.calls == [query] and extractor.calls == []
    assert calls[0]["body"]["payload"] == payload and repository.load("fixture-run")["slots"] == {}
