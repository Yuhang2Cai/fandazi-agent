"""记忆安全回归：使用临时 SQL 测试库验证状态规则，不代表生产 MySQL 在线验收。"""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine

from memory.service import MemoryService, MemoryStore


class FakeIndex:
    """可注入失败的测试索引，模拟残留向量；生产使用独立 Chroma。"""

    def __init__(self):
        self.rows = {}
        self.fail = False

    def upsert(self, row):
        """索引故障发生在主记录提交后，用于检查补偿队列。"""
        if self.fail:
            raise RuntimeError("测试故障")
        self.rows[row["id"]] = row.copy()

    def delete(self, memory_id):
        """删除失败时保留旧索引，确保召回仍复核主记录。"""
        if self.fail:
            raise RuntimeError("测试故障")
        self.rows.pop(memory_id, None)

    def search(self, user_id, query, limit):
        """故意返回其他用户候选，验证权威库二次归属校验。"""
        return list(self.rows)[:limit]


@pytest.fixture
def service():
    """临时内存 SQL 仅用于单元测试；没有真实用户和持久化运行库。"""
    return MemoryService(MemoryStore(create_engine("sqlite://")), FakeIndex())


def test_explicit_and_repeated_authorization(service):
    """一次偏好不能写入，重复只产生待确认，用户确认后才可注入。"""
    candidate = dict(key="cuisine", value="川菜", evidence="喜欢川菜", stable=True, confidence=.9)
    assert service.observe("u", "r1", "我一直喜欢川菜", [candidate]) == []
    row = service.observe("u", "r2", "我一直喜欢川菜", [candidate])[0]
    assert row["status"] == "pending"
    assert service.recall("u", "推荐") == []
    service.confirm("u", row["id"], False, row["version"])
    assert service.recall("u", "推荐")[0]["value"] == "川菜"


def test_sensitive_requires_separate_confirmation(service):
    """明确记忆授权仍不能绕过敏感确认；不能以普通确认偷换敏感授权。"""
    row = service.observe("u", "r1", "记住我花生过敏", [dict(key="allergy", value="花生", evidence="花生", stable=True, confidence=1)])[0]
    assert row["status"] == "pending_sensitive"
    with pytest.raises(ValueError):
        service.confirm("u", row["id"], False, row["version"])
    service.confirm("u", row["id"], True, row["version"])
    assert service.recall("u", "推荐")[0]["key"] == "allergy"


def test_deletion_survives_index_failure_and_restart(service):
    """索引失败的删除提交依然停止召回，新服务重启后补偿不能复活数据。"""
    row = service.observe("u", "r1", "记住我喜欢川菜", [dict(key="cuisine", value="川菜", evidence="川菜", stable=True, confidence=1)])[0]
    service.index.fail = True
    service.delete("u", row["id"])
    assert service.recall("u", "川菜") == []
    assert service.store.pending_count() > 0
    restarted = MemoryService(service.store, service.index)
    restarted.index.fail = False
    restarted.sync()
    assert restarted.recall("u", "川菜") == []
    assert row["id"] not in restarted.index.rows


def test_owner_ttl_conflict_and_budget(service):
    """主记录防止越权、过期、冲突及超预算注入，版本冲突不能静默覆盖。"""
    row = service.observe("u", "r1", "记住喜欢川菜", [dict(key="cuisine", value="川菜", evidence="川菜", stable=True, confidence=1)])[0]
    assert service.recall("other", "川菜") == []
    with pytest.raises(KeyError):
        service.delete("other", row["id"])
    assert service.recall("u", "川菜", budget=1) == []
    service.clock = lambda: datetime.now(timezone.utc) + timedelta(days=366)
    assert service.recall("u", "川菜") == []


@pytest.mark.parametrize("query,key,value", [("不要记住我喜欢川菜", "cuisine", "川菜"), ("今晚想吃川菜", "cuisine", "川菜"), ("记住订单金额88", "price", "88"), ("记住我的密码abc", "password", "abc")])
def test_denied_and_business_facts(service, query, key, value):
    """否定授权、一次需求和交易事实不进入长期记忆，即使候选模型声称稳定。"""
    assert service.observe("u", "r1", query, [dict(key=key, value=value, evidence=value, stable=True, confidence=1)]) == []


def test_mislabeled_sensitive_content_cannot_bypass_consent(service):
    """即使模型把过敏标为口味，原文敏感性检查仍要求单独确认。"""
    row = service.observe("u", "r1", "记住我花生过敏", [dict(key="taste", value="花生过敏", evidence="花生过敏", stable=True, confidence=1)])[0]
    assert row["key"] == "allergy" and row["status"] == "pending_sensitive"
    assert service.recall("u", "推荐") == []


def test_conflict_edit_and_clear_evidence(service):
    """冲突旧值不注入，显式纠正生效；清空不仅移除记录，还重置历史观察计数。"""
    first = service.observe("u", "r1", "记住川菜", [dict(key="cuisine", value="川菜", evidence="川菜", stable=True, confidence=1)])[0]
    second = service.observe("u", "r2", "记住粤菜", [dict(key="cuisine", value="粤菜", evidence="粤菜", stable=True, confidence=1)])[0]
    assert service.store.get(first["id"])["status"] == "conflict"
    assert [r["value"] for r in service.recall("u", "推荐")] == ["粤菜"]
    corrected = service.edit("u", second["id"], "花生过敏", second["version"])
    assert corrected["status"] == "pending_sensitive"
    service.clear("u")
    assert service.list("u") == [] and service.recall("u", "推荐") == []


@pytest.mark.parametrize("value", ["密码abc", "手机号13800000000", "订单金额88", "实时库存20", "https://example.test/private"])
def test_mislabeled_private_or_live_fact_is_rejected(service, value):
    """合法标签不能绕过内容政策，聊天候选和管理页纠正都拒绝身份秘密与实时事实。"""
    candidate = dict(key="taste", value=value, evidence=value, stable=True, confidence=1)
    assert service.observe("u", "r1", "记住" + value, [candidate]) == []
    row = service.observe("u", "r2", "记住川菜", [dict(key="cuisine", value="川菜", evidence="川菜", stable=True, confidence=1)])[0]
    with pytest.raises(ValueError):
        service.edit("u", row["id"], value, row["version"])


@pytest.mark.parametrize("query,value,evidence", [("记住我花生过敏", "花生", "花生"), ("记住我患有哮喘", "哮喘", "哮喘")])
def test_sensitive_scope_uses_original_query(service, query, value, evidence):
    """模型缩短证据或错误标签不能删掉原文中的敏感同意要求。"""
    row = service.observe("u", "r", query, [dict(key="taste", value=value, evidence=evidence, stable=True, confidence=1)])[0]
    assert row["status"] == "pending_sensitive"
    assert service.recall("u", "推荐") == []


@pytest.mark.parametrize("value", ["password=synthetic-only-value", "secret=synthetic-only-value", "API Key是synthetic-only-value", "实时价格88元", "订单已支付"])
def test_review_private_and_trade_fact_both_paths(service, value):
    """复现独立验收B02/B03：普通预算标签与管理编辑都不能保存秘密或交易事实。"""
    assert service.observe("u", "r", "记住" + value, [dict(key="budget", value=value, evidence=value, stable=True, confidence=1)]) == []
    row = service.observe("u", "s", "记住川菜", [dict(key="cuisine", value="川菜", evidence="川菜", stable=True, confidence=1)])[0]
    with pytest.raises(ValueError):
        service.edit("u", row["id"], value, row["version"])


@pytest.mark.parametrize("query", ["我不希望你记住我喜欢川菜", "请不要长期保存喜欢川菜", "我并没有要求你记下我喜欢川菜"])
def test_negated_authorization_scope(service, query):
    """否定作用于记忆动作时，即使短句证据不含否定，也不能生成生效记录。"""
    assert service.observe("u", "r", query, [dict(key="cuisine", value="川菜", evidence="喜欢川菜", stable=True, confidence=1)]) == []


def test_edit_conflict_stops_previous_active_value(service):
    """纠正冲突旧条目应显式取代同类当前值，不让相反偏好同时进入模型。"""
    first = service.observe("u", "r1", "记住川菜", [dict(key="cuisine", value="川菜", evidence="川菜", stable=True, confidence=1)])[0]
    service.observe("u", "r2", "记住粤菜", [dict(key="cuisine", value="粤菜", evidence="粤菜", stable=True, confidence=1)])
    first = service.store.get(first["id"])
    service.edit("u", first["id"], "不喜欢粤菜", first["version"])
    assert [r["value"] for r in service.recall("u", "推荐") if r["key"] == "cuisine"] == ["不喜欢粤菜"]
