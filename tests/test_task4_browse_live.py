"""Task4 在线开发自测：游客读真实目录，隔离账号通过公开 Spring 网关调用新 Agent；不写交易。"""

import json
import os
import uuid
from pathlib import Path

import httpx
import pytest


pytestmark = pytest.mark.skipif(os.getenv("RUN_TASK4_LIVE") != "1", reason="需要最新双服务与真实 MySQL")
EVIDENCE = Path("C:/fdz-build/docs/verification/task4-evidence")


@pytest.fixture
def backend():
    """仅建立无代理 HTTP 客户端；目录测试保持游客，不读取原有账号或 fixture 清单。"""
    with httpx.Client(base_url="http://127.0.0.1:8080", trust_env=False, timeout=120) as client:
        yield client


def read(client, path, **params):
    """公开 GET 必须成功；错误状态不能被转换成空列表冒充业务事实。"""
    response = client.get(path, params=params)
    assert response.status_code == 200, (path, response.status_code)
    return response.json()


def save(name, value):
    """只保存公开目录与去身份的推荐证据，禁止把注册 token、密码或私有授权写入报告目录。"""
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    (EVIDENCE / name).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def test_real_directory_sort_filter_null_location_and_distinct_packages(backend):
    """比较排序、AND 筛选、可空距离、真实菜单及不同套餐详情，不能用固定业务名称过关。"""
    stores = read(backend, "/api/stores")
    cities = read(backend, "/api/stores/cities")
    assert stores and cities
    assert all(str(uuid.UUID(row["publicId"])) == row["publicId"] for row in stores)
    assert all(row["distanceMeters"] is None for row in stores)
    assert all(sum(row["reviewDistribution"]) == row["reviewCount"] for row in stores)
    assert {row["cityCode"] for row in cities} == {row["cityCode"] for row in stores}
    # 服务端人均排序与范围筛选分别校验；不依赖 Android 二次整理结果。
    ascending = read(backend, "/api/stores", sort="PRICE_ASC")
    descending = read(backend, "/api/stores", sort="PRICE_DESC")
    values = [row["averageSpendCents"] for row in ascending]
    assert values == sorted(values)
    assert [row["averageSpendCents"] for row in descending] == sorted(values, reverse=True)
    drinks = read(backend, "/api/stores", category="奶茶咖啡", cityCode=cities[0]["cityCode"])
    assert drinks and all(row["category"] in {"饮品", "奶茶", "咖啡"} for row in drinks)
    assert read(backend, "/api/stores", keyword="task4-no-match", category="火锅") == []
    limited = read(backend, "/api/stores", minPrice=values[0], maxPrice=values[0])
    assert limited and all(row["averageSpendCents"] == values[0] for row in limited)
    for params in ({"sort": "DISTANCE"}, {"sort": "DISTANCE", "latitude": 91, "longitude": 0},
                   {"minPrice": -1}, {"minPrice": 2, "maxPrice": 1}):
        assert backend.get("/api/stores", params=params).status_code == 400
    located = read(backend, "/api/stores", sort="DISTANCE", latitude=stores[0]["latitude"], longitude=stores[0]["longitude"])
    assert located[0]["publicId"] == stores[0]["publicId"] and located[0]["distanceMeters"] == 0
    assert [row["distanceMeters"] for row in located] == sorted(row["distanceMeters"] for row in located)
    # 从实际数据选取具备三个 Tab 和多个不同套餐的门店，不创建或重新初始化种子。
    for store in stores:
        deals = read(backend, f"/api/stores/{store['publicId']}/deals")
        dishes = read(backend, f"/api/stores/{store['publicId']}/dishes")
        reviews = read(backend, f"/api/stores/{store['publicId']}/reviews")
        if len(deals) >= 2 and dishes and reviews and store["imageUrl"]:
            break
    else:
        pytest.fail("真实目录缺少具备图片、三个 Tab 与不同套餐的门店")
    first, second = deals[:2]
    # 正向门店关键词与分类仍是 AND，中文专名不能因分类独立而退化为全量返回。
    matched = read(backend, "/api/stores", keyword=store["name"], category=store["category"])
    assert matched and store["publicId"] in {row["publicId"] for row in matched}
    assert all(row["category"] == store["category"] for row in matched)
    assert first["publicId"] != second["publicId"] and first["title"] != second["title"]
    assert read(backend, f"/api/deals/{first['publicId']}") == first
    assert read(backend, f"/api/deals/{second['publicId']}") == second
    assert all(row["storePublicId"] == store["publicId"] for row in deals)
    assert len(reviews) <= 20 and len(reviews) <= store["reviewCount"]
    assert all(type(row["priceCents"]) is int for row in dishes)
    save("browse-api.json", {"stores": stores, "cities": cities, "ascendingIds": [row["publicId"] for row in ascending],
        "descendingIds": [row["publicId"] for row in descending], "drinkIds": [row["publicId"] for row in drinks],
        "locatedIds": [row["publicId"] for row in located], "selectedStore": store, "deals": deals, "dishes": dishes,
        "latestReviewCount": len(reviews), "negativeParameterStatus": 400})


def test_public_gateway_real_single_goal_recommendation(backend):
    """模型保持现行分类，单推荐目标调用门店与套餐两个只读工具；卡片逐个对照真实 API。"""
    with httpx.Client(base_url="http://127.0.0.1:8091", trust_env=False, timeout=10) as health:
        probe = health.get("/internal/v1/health").json()
        assert probe["entryPoint"] == "service.app:create_app"
    cities = read(backend, "/api/stores/cities")
    registration = backend.post("/api/auth/register", json={"username": "task4_" + uuid.uuid4().hex[:16], "password": uuid.uuid4().hex})
    assert registration.status_code == 201
    backend.headers["Authorization"] = "Bearer " + registration.json()["token"]
    session = str(uuid.uuid4())
    query = f"城市代码是{cities[0]['cityCode']}，请推荐火锅团购套餐，只需要推荐，不购买。"
    result = backend.post(f"/api/agent/sessions/{session}/messages", json={"text": query, "mode": "CONFIRM"})
    assert result.status_code == 200
    value = result.json()
    # 不在失败时打印完整会话身份；保留可定位的状态、步骤、工具与错误摘要。
    save("recommendation-online.json", {"query": query, "status": value.get("status"), "message": value.get("message"),
         "events": [{key: event[key] for key in ("type", "toolName", "payload", "message") if key in event}
                    for event in value.get("events", []) if event.get("type") in {"intent_decided", "tool_result"}],
         "cards": value.get("cards", []), "error": value.get("error"), "health": probe})
    assert value["status"] == "COMPLETED", {"status": value["status"], "error": value.get("error")}
    decided = next(event for event in value["events"] if event["type"] == "intent_decided")
    assert decided["payload"]["isComposite"] is False
    tools = [event["toolName"] for event in value["events"] if event["type"] == "tool_result"]
    assert tools == ["search_stores", "list_deal_packages"]
    assert value["cards"]
    for card in value["cards"]:
        assert card["type"] == "deal"
        row = read(backend, f"/api/deals/{card['publicId']}")
        assert card["storeId"] == row["storePublicId"]
        assert card["priceCents"] == row["priceCents"]
        assert read(backend, f"/api/stores/{card['storeId']}")["category"] == "火锅"


def test_public_gateway_missing_city_then_reply_restores_real_recommendation(backend):
    """公开网关两轮恢复同一简单目标：首轮缺城市不调用工具，第二轮补实际代码才 search/list。"""
    city = read(backend, "/api/stores/cities")[0]["cityCode"]
    registration = backend.post("/api/auth/register", json={"username": "task4_" + uuid.uuid4().hex[:16], "password": uuid.uuid4().hex})
    assert registration.status_code == 201
    backend.headers["Authorization"] = "Bearer " + registration.json()["token"]
    session = str(uuid.uuid4())
    def message(query):
        """仅使用公开文本入口，不伪造内部 run/trace/授权。"""
        response = backend.post(f"/api/agent/sessions/{session}/messages", json={"text": query, "mode": "CONFIRM"})
        assert response.status_code == 200
        return response.json()
    first = message("请推荐火锅团购套餐，我还没有选择城市或门店。")
    assert first["status"] == "NEEDS_INPUT" and first["candidateCart"]["inputKey"] == "cityCode"
    assert not any(event["type"] == "tool_result" for event in first["events"])
    second = message(city)
    save("recommendation-city-resume.json", {"firstStatus": first["status"], "inputKey": first["candidateCart"]["inputKey"],
        "cityCode": city, "secondStatus": second["status"], "message": second["message"], "cards": second["cards"],
        "tools": [event["toolName"] for event in second["events"] if event["type"] == "tool_result"]})
    assert second["status"] == "COMPLETED"
    assert [event["toolName"] for event in second["events"] if event["type"] == "tool_result"] == ["search_stores", "list_deal_packages"]
    assert second["cards"]
    assert all(read(backend, f"/api/stores/{card['storeId']}")["category"] == "火锅" for card in second["cards"])
