"""CC-09原句审计和上下文引用的真实MySQL回读，迁移仅由任务独占实例准备。

本测试复用隔离连接范围，使用UUID合成trace，不连接真实用户库或输出连接密码。
"""
import json
import uuid
from sqlalchemy import inspect,text
from sqlalchemy.orm import Session
from persistence.mysql_audit_repository import MySqlAuditRepository
from tests.test_mysql_audit_repository import sample_intent_decision
from tests.test_conversation_store import repository


def test_original_query_and_context_reference_round_trip_mysql(repository):
    """实际执行新增列INSERT并回读原句/固定版本；SQL或迁移错误不能以替身成功覆盖。"""
    from dataclasses import replace
    store,scope,_=repository;engine=store.engine
    assert 'context_ref_json' in {row['name'] for row in inspect(engine).get_columns('intent_decision_audit')}
    trace=str(uuid.uuid4());decision=replace(sample_intent_decision(),trace_id=trace)
    reference={'context_version':5,'source_id':'synthetic-source','policy_version':'context-intent13-r1'}
    with Session(engine) as session:
        MySqlAuditRepository(session).record(decision,'那家几点关门',{'context_reference':reference})
    with engine.connect() as connection:
        row=connection.execute(text('SELECT query_text, context_ref_json FROM intent_decision_audit WHERE trace_id=:trace'),{'trace':trace}).one()
    assert row.query_text=='那家几点关门' and json.loads(row.context_ref_json)==reference
