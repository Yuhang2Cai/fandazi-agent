"""Task4 推荐回归：单目标先找真实门店再读套餐，测试网络边界而保持状态机与协议真实。"""

import copy
import json
import uuid
import asyncio
import pytest
from types import SimpleNamespace

import httpx
from fastapi.testclient import TestClient

from service.app import create_app
from service.engine import RunEngine
from service.spring_client import SpringToolClient
from service.providers import ModelExtractor
from tests.test_agent_service_api import Classifier, MemoryStore, events, send
from tests.test_agent_service_reads import SlotExtractor, store_row, deal_row, STORE_ID, CITY_CODE


def test_single_deal_goal_can_search_store_then_list_packages_without_dag():
    """只有推荐套餐一个目标，即使调用两工具也保持 isComposite=false，且不准备购买。"""
    secret = uuid.uuid4().hex + uuid.uuid4().hex
    calls = []

    def respond(request):
        """返回明确合成资源；严格检查实际工具路径，任何写工具或额外调用都失败。"""
        payload = json.loads(request.content)["payload"]
        calls.append((request.url.path, payload))
        if request.url.path.endswith("search_stores"):
            assert payload == {"cityCode": CITY_CODE, "category": "火锅"}
            data = {"stores": [store_row()]}
        else:
            assert request.url.path.endswith("list_deal_packages")
            assert payload == {"storeId": STORE_ID}
            data = {"deals": [deal_row()]}
        return httpx.Response(200, json={"schemaVersion": "1.1", "ok": True, "data": copy.deepcopy(data), "error": None})

    engine = RunEngine(Classifier("deal_recommendation"), SlotExtractor({"cityCode": CITY_CODE, "category": "火锅"}),
                       SpringToolClient("https://task4.invalid", secret, httpx.MockTransport(respond)), MemoryStore())
    output = events(send(TestClient(create_app(engine=engine, internal_secret=secret)), secret, "推荐我所在城市的火锅团购套餐"))
    # 核对工具序列、套餐身份、简单任务与终态，不将 HTTP 200 当作完成。
    assert [path.rsplit("/", 1)[1] for path, _ in calls] == ["search_stores", "list_deal_packages"]
    decided = next(item for item in output if item["eventType"] == "intent_decided")
    # 多工具完成一个套餐推荐目标仍为单标签，内部 2.0 不发送额外布尔。
    assert decided["payload"] == {"intent": "deal_recommendation"}
    cards = [item["payload"]["card"] for item in output if item["eventType"] == "card"]
    assert cards[0]["data"]["storeId"] == STORE_ID
    assert output[-1]["status"] == "succeeded"


def test_extractor_prompt_distinguishes_category_from_store_name_and_allows_catalog_city_code():
    """槽位提示必须明确品类与专名边界，避免在线模型把火锅塞入随后不会参与品类筛选的 keyword。"""
    class Model:
        """只验证模型调用边界，不在生产引入关键词意图分类或抽取捷径。"""
        async def ainvoke(self, prompt):
            """检查提示包含原始城市代码规则和品类规范，响应仍按严格 Slots 校验。"""
            assert "keyword 仅用于明确的门店或品牌专名" in prompt
            assert "用户明确提供的目录城市代码原样保留" in prompt
            return SimpleNamespace(content=json.dumps({"cityCode": "demo", "category": "火锅"}))
    assert asyncio.run(ModelExtractor(Model()).extract("目录城市代码demo，推荐火锅套餐", {})) == {"cityCode": "demo", "category": "火锅"}


@pytest.mark.parametrize("invalid", ["   ", "x" * 21, "bad city", "\t\n"])
def test_missing_city_invalid_reply_and_engine_recreation_keep_single_read_goal(invalid):
    """无范围先追问城市，非法补充不结束任务；重建后保留品类，真实客户端依次发 search/list。"""
    store, calls = MemoryStore(), []
    def respond(request):
        """仅允许两种读取，检查恢复后输入确为城市而不是错误的 storeId。"""
        name = request.url.path.rsplit("/", 1)[1]
        payload = json.loads(request.content)["payload"]
        calls.append((name, payload))
        if name == "search_stores":
            assert payload == {"cityCode": CITY_CODE, "category": "火锅"}
            data = {"stores": [store_row()]}
        else:
            assert name == "list_deal_packages" and payload == {"storeId": STORE_ID}
            data = {"deals": [deal_row()]}
        return httpx.Response(200, json={"schemaVersion": "1.1", "ok": True, "data": data, "error": None})
    def app():
        """每轮显式重建依赖，模拟服务重启；只靠持久化快照恢复，不复用本地临时变量。"""
        secret = uuid.uuid4().hex + uuid.uuid4().hex
        classifier, extractor = Classifier("deal_recommendation"), SlotExtractor({"category": "火锅"})
        engine = RunEngine(classifier, extractor, SpringToolClient("https://task4.invalid", secret, httpx.MockTransport(respond)), store)
        return TestClient(create_app(engine=engine, internal_secret=secret)), secret, classifier, extractor
    client, secret, _, _ = app()
    first = events(send(client, secret, "推荐火锅团购套餐"))
    assert first[-1]["payload"]["inputKey"] == "cityCode" and not calls
    client, secret, classifier, extractor = app()
    rejected = events(send(client, secret, invalid))
    assert rejected[-1]["status"] == "waiting_input" and rejected[-1]["payload"]["inputKey"] == "cityCode"
    assert store.load("fixture-run")["slots"] == {"category": "火锅"} and not calls
    # 空消息在入口严格拒绝，但不改变已有等待快照，后续合法输入仍可恢复。
    assert send(client, secret, "").status_code == 422
    assert store.load("fixture-run")["status"] == "waiting_input"
    recovered = events(send(client, secret, CITY_CODE))
    assert recovered[-1]["status"] == "succeeded"
    assert [name for name, _ in calls] == ["search_stores", "list_deal_packages"]
    assert classifier.calls == extractor.calls == []
