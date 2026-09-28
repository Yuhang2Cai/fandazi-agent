import json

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
        intent="order",
        confidence=0.91,
        scores={"order": 0.91, "faq": 0.05},
        source="decision_model",
        fallback_reason=None,
        template_version="intent-v1",
        latency_ms=120,
        trace_id="trace-001",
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
            "confidence_threshold": 0.70,
            "margin_threshold": 0.10,
        },
    )

    params = session.last_params
    assert params["final_intent"] == "order"
    assert json.loads(params["scores_json"])["order"] == 0.91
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
