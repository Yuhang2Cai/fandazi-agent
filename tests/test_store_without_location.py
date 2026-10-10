"""无定位推荐及退款资格文案回归：执行真实状态机和工具契约，只隔离外部 HTTP。"""

import pytest

from tests.test_agent_service_api import Tools, build, events, send
from tests.test_agent_service_reads import build_read_app, store_row, assert_successful_read, CITY_CODE


@pytest.mark.parametrize("slots", [{}, {"category": "火锅"}])
def test_no_location_recommends_a_real_store_without_inventing_city(slots):
    """缺少城市与坐标时直接搜索目录，保留品类，只展示实际返回的首家门店。"""
    first = store_row()
    second = {**first, "publicId": "00000000-0000-4000-8000-000000000102"}
    client, secret, _, calls, _, _ = build_read_app(
        "store_recommendation", slots, "search_stores", {"stores": [first, second]})
    output = events(send(client, secret, "推荐一家餐厅"))
    assert_successful_read(output, "search_stores")
    assert calls[0]["body"]["payload"] == {**slots, "sort": "RECOMMENDED"}
    cards = [row["payload"]["card"] for row in output if row["eventType"] == "card"]
    assert len(cards) == 1 and cards[0]["resourceId"] == first["publicId"]
    assert "未获取定位" in output[-1]["payload"]["message"]
    assert not any(row["eventType"] == "input_required" for row in output)


def test_empty_catalog_does_not_fabricate_recommendation():
    """目录真的没有匹配门店时保留明确空态，不能用静态餐厅完成推荐。"""
    client, secret, _, calls, _, _ = build_read_app(
        "store_recommendation", {}, "search_stores", {"stores": []})
    output = events(send(client, secret, "推荐一家餐厅"))
    assert_successful_read(output, "search_stores")
    assert len(calls) == 1
    assert not any(row["eventType"] == "card" for row in output)
    assert output[-1]["payload"]["message"] == "没有找到符合条件的门店"


@pytest.mark.parametrize("answer, extracted, expected", [
    ("推荐一家餐厅", {}, {"category": "火锅", "sort": "RECOMMENDED"}),
    ("目录城市代码310100", {"cityCode": CITY_CODE}, {"cityCode": CITY_CODE, "category": "火锅"}),
])
def test_old_city_question_reextracts_answer_instead_of_using_whole_sentence(answer, extracted, expected):
    """本版本保存的城市追问经正常槽位抽取恢复，重复推荐句不能成为城市过滤条件。"""
    client, secret, repository, calls, classifier, extractor = build_read_app(
        "store_recommendation", extracted, "search_stores", {"stores": [store_row()]})
    repository.save(dict(runId="fixture-run", userId="42", sessionId="fixture-session",
                         intent="store_recommendation", intentSchemaVersion="2.0", phase="cityCode",
                         slots={"category": "火锅"}, status="waiting_input"))
    output = events(send(client, secret, answer))
    assert_successful_read(output, "search_stores")
    assert calls[0]["body"]["payload"] == expected
    assert classifier.calls == [] and len(extractor.calls) == 1
    assert repository.load("fixture-run")["slots"].get("cityCode") != "推荐一家餐厅"


def test_known_city_still_filters_real_catalog():
    """已知目录城市沿用原筛选，不因通用推荐回退扩大已指定的范围。"""
    client, secret, _, calls, _, _ = build_read_app(
        "store_recommendation", {"cityCode": CITY_CODE}, "search_stores", {"stores": [store_row()]})
    output = events(send(client, secret, "推荐指定城市餐厅"))
    assert_successful_read(output, "search_stores")
    assert calls[0]["body"]["payload"] == {"cityCode": CITY_CODE}


def test_existing_ineligible_voucher_is_not_reported_as_missing():
    """有券但资格为假时不声称没有券，也不能猜测已退款或重复准备申请。"""
    tools = Tools()
    for voucher in tools.vouchers:
        voucher["canRefund"] = False
    client, secret, _, _, _ = build(tools=tools)
    output = events(send(client, secret, "我要退款"))
    assert output[-1]["payload"]["message"] == "已查到你的团购券，但当前没有可申请退款的券。请进入券详情查看退款资格或已有申请进度。"
    assert [call[0] for call in tools.calls] == ["list_user_vouchers"]
    assert not any(row["eventType"] in {"card", "confirmation_required"} for row in output)
