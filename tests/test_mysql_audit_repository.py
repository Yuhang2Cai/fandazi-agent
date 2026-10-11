"""验证当前团购意图契约的离线回归，依赖真实模块与受控外部替身。

本次将现行测试输入迁移到团购标签；历史实验脚本和结果保持原版本，不能横向混比。
"""

import json
from pathlib import Path

import pytest

from intent.models import IntentDecision
from persistence.mysql_audit_repository import MySqlAuditRepository
from persistence.mysql_connection import build_mysql_url


class FakeSession:
    """记录 SQL 和参数，验证仓库不依赖真实 MySQL。"""

    def __init__(self):
        self.statement = None
        self.last_params = None
        self.committed = False

    def execute(self, statement, params):
        self.statement = statement
        self.last_params = params

    def commit(self):
        self.committed = True


def sample_intent_decision() -> IntentDecision:
    """构造包含审计全部核心字段的统一决策结果。"""
    return IntentDecision(
        intent="group_buy_order",
        confidence=0.91,
        scores={"group_buy_order": 0.91, "faq": 0.05},
        source="decision_model",
        fallback_reason=None,
        template_version="group-buying-intent-v1",
        latency_ms=120,
        trace_id="trace-001",
    )


def rich_intent_decision(source: str, is_composite: bool) -> IntentDecision:
    """构造包含本地清洗审计和唯一意图标签的完整决策结果。"""
    return IntentDecision(
        intent="composite" if is_composite else "store_recommendation",
        confidence=0.93,
        scores={("composite" if is_composite else "store_recommendation"): 0.93, "faq": 0.02},
        source=source,
        fallback_reason="low_confidence" if source == "router_fallback" else None,
        template_version="group-buying-intent-v1",
        latency_ms=240,
        trace_id=f"trace-{source}",
        rule_version="group-buying-local-exact-v1" if source == "local_rule" else None,
        normalized_query="推荐附近适合到店用餐的门店" if source == "local_rule" else None,
        cleaning_events=("normalized_nfkc", "trimmed_terminal_punctuation")
        if source == "local_rule"
        else (),
        lossy_cleanup=False,
    )


def test_jdbc_url_is_converted_to_sqlalchemy_url():
    """手机 Agent 的 JDBC 配置应转换为 Python SQLAlchemy MySQL URL。"""
    url = build_mysql_url(
        "jdbc:mysql://localhost:3306/dianping_intent?serverTimezone=Asia/Shanghai",
        "fandazi",
        "p@ss word",
    )

    assert url.startswith(
        "mysql+pymysql://fandazi:p%40ss+word@localhost:3306/dianping_intent"
    )
    assert "serverTimezone=Asia%2FShanghai" in url


def test_repository_serializes_scores_and_commits():
    """审计仓库应使用 JSON 保存分数，并在写入成功后提交事务。"""
    session = FakeSession()
    repository = MySqlAuditRepository(session)

    repository.record(
        sample_intent_decision(),
        "查订单",
        {
            "confidence_threshold": 0.80,
            "margin_threshold": 0.10,
        },
    )

    params = session.last_params
    assert params["final_intent"] == "group_buy_order"
    assert json.loads(params["scores_json"])["group_buy_order"] == 0.91
    assert params["query_text"] == "查订单"
    assert session.committed is True
    assert "INSERT INTO intent_decision_audit" in str(session.statement)


def test_repository_preserves_fallback_metadata():
    """发生兜底时，审计记录应保留来源和回退原因。"""
    session = FakeSession()
    decision = sample_intent_decision()
    decision = IntentDecision(
        **{
            **decision.__dict__,
            "source": "router_fallback",
            "fallback_reason": "low_confidence",
        }
    )

    MySqlAuditRepository(session).record(decision, "查询订单", {})

    assert session.last_params["source"] == "router_fallback"
    assert session.last_params["fallback_reason"] == "low_confidence"


@pytest.mark.parametrize(
    ("source", "is_composite"),
    [("local_rule", False), ("decision_model", False), ("router_fallback", True)],
)
def test_repository_serializes_extended_decision_fields(source, is_composite):
    """本地、第二层和第三层结果都必须参数化写入新增审计字段。"""
    session = FakeSession()

    MySqlAuditRepository(session).record(
        rich_intent_decision(source, is_composite),
        "推荐附近适合到店用餐的门店",
        {},
    )

    params = session.last_params
    assert params["is_composite"] is None
    assert params["complexity_confidence"] is None
    assert params["execution_mode"] == ("dag" if is_composite else "single_intent")
    assert params["rule_version"] == ("group-buying-local-exact-v1" if source == "local_rule" else None)
    assert json.loads(params["cleaning_events_json"]) == list(
        rich_intent_decision(source, is_composite).cleaning_events
    )
    assert params["lossy_cleanup"] is False


def test_repository_preserves_chinese_cleaning_events_as_utf8_json():
    """清洗事件 JSON 使用 UTF-8 序列化，不能把中文转成 ASCII 转义序列。"""
    session = FakeSession()
    decision = rich_intent_decision("local_rule", False)
    decision = IntentDecision(
        **{
            **decision.__dict__,
            "cleaning_events": ("移除表情", "压缩连续标点"),
        }
    )

    MySqlAuditRepository(session).record(decision, "你好", {})

    assert "\\u79fb" not in session.last_params["cleaning_events_json"]
    assert "移除表情" in session.last_params["cleaning_events_json"]


def test_context_reference_is_persisted_without_changing_legacy_insert():
    """有上下文时写新增可空JSON列，默认关闭时仍使用原SQL，不要求旧部署先迁移。"""
    session=FakeSession();reference={'context_version':5,'source_id':'synthetic-source','policy_version':'context-intent13-r1'}
    MySqlAuditRepository(session).record(sample_intent_decision(),'那家',{'context_reference':reference})
    assert json.loads(session.last_params['context_ref_json'])==reference and 'context_ref_json' in str(session.statement)
    old=FakeSession();MySqlAuditRepository(old).record(sample_intent_decision(),'查询',{})
    assert 'context_ref_json' not in str(old.statement)


def test_t06_migration_only_adds_columns_and_indexes():
    """T06 迁移必须只追加新增字段和索引，不能删除或改写历史审计数据。"""
    migration = Path("database/schema/002_extend_intent_audit.sql").read_text(
        encoding="utf-8"
    )

    for field in (
        "is_composite",
        "complexity_confidence",
        "rule_version",
        "normalized_query",
        "cleaning_events_json",
        "lossy_cleanup",
        "execution_mode",
    ):
        assert field in migration
    assert "DROP TABLE" not in migration.upper()
    assert "DELETE FROM" not in migration.upper()
    assert "idx_intent_audit_source" in migration
    assert "idx_intent_audit_rule_version" in migration
    assert "idx_intent_audit_composite" in migration
