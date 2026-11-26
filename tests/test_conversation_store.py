"""CC-02 真实 MySQL 验收：作用域、幂等、版本竞争、重放、失活及保留检查点。

显式 CONTEXT_TEST_MYSQL_ENV 指向任务私有连接配置；不读取生产 .env，未配置则
明确跳过，不能把跳过写为数据库并发通过。所有身份与正文仅为合成测试数据。
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import importlib
import json
import os
import uuid

import pytest
from dotenv import dotenv_values
from sqlalchemy import create_engine, text
from service.providers import service_database_url
from tests.context_mysql_isolation import isolated_context_url


@pytest.fixture
def repository():
    """创建独占合成库连接；模块缺失必须触发指定开发红测，不能由 skip 掩盖。"""
    assert Path(__file__).resolve().parents[1].joinpath("conversation/store.py").is_file(), "CC-02 尚未实现事件账本"
    configured=os.getenv("CONTEXT_TEST_MYSQL_ENV")
    if not configured:
        pytest.skip("未提供隔离 MySQL 配置，此例未完成在线数据库测量")
    values=dotenv_values(configured)
    # 生产连接规范化会固定审计库，配置URL中的新库名不能提供隔离；测试层显式选择本轮空库。
    # 缺名称时直接失败，不让全库保留期测试静默扫描历史验收数据。
    target_database=os.getenv("CONTEXT_TEST_MYSQL_DATABASE")
    private_path=os.getenv('AG03_TASK_MYSQL_CONFIG')
    private=json.loads(Path(private_path).read_text('utf-8')) if private_path else None
    expected_port=int(os.getenv('AG03_TASK_MYSQL_PORT','13326')) if private_path else None
    # 只将已核对的任务凭据和端口传给隔离守卫；专用库名仍须逐轮新建，不复用服务审计库。
    url=isolated_context_url(service_database_url(values["DB_URL"],values["DB_USERNAME"],values["DB_PASSWORD"]),target_database,
                             private_config=private,expected_port=expected_port)
    engine=create_engine(url,pool_pre_ping=True)
    # Docker 后端磁盘同步故障时允许同任务 Windows 原生实例；仍禁止连接其他主机/端口。
    # AG03复用原AG02短事务回归时使用其独占原生13326；须额外提供该任务私有配置，不能借新端口访问线上。
    allowed_ports={13315,13316}
    if private_path:allowed_ports.add(expected_port)
    assert engine.url.host=='127.0.0.1' and engine.url.port in allowed_ports, "本验收仅允许明确任务的隔离端口"
    assert engine.dialect.name=="mysql"
    with engine.connect() as connection:
        # 在建表、写入或清理前核实服务端实际库，防止配置或URL转换再次越过测试范围。
        assert connection.execute(text("SELECT DATABASE()")).scalar()==target_database, "实际连接未进入本轮隔离库"
        assert str(connection.execute(text("SELECT VERSION()")).scalar()).startswith("8.")
    store=importlib.import_module("conversation.store").ConversationStore(engine)
    models=importlib.import_module("conversation.models")
    scope=models.ConversationScope(user_id="synthetic-owner",session_id=str(uuid.uuid4()),epoch="epoch-a")
    yield store,scope,models
    engine.dispose()


def event(models, source="source-1", turn=1, body=None, kind="user", seq=0):
    """使用人工给定输入身份和顺序，不通过被测存储生成预期版本。"""
    return models.ConversationEvent(source_id=source,turn_seq=turn,event_seq=seq,run_id="synthetic-run",
                                    trace_id="synthetic-trace",kind=kind,body=body or {"text":"合成原文"})


def test_scope_isolation_and_exact_version_snapshot(repository):
    """相同 source 在不同用户/会话/epoch 中独立，历史版本不能混入新事件。"""
    store,scope,m=repository
    assert store.append_events(scope,(event(m),),0).status=="accepted"
    assert store.append_events(scope,(event(m,"source-2",2),),1).version==2
    assert len(store.load_snapshot(scope,1).events)==1
    assert len(store.load_snapshot(scope).events)==2
    for changed in ({"user_id":"other"},{"session_id":"other"},{"epoch":"epoch-b"}):
        other=scope.model_copy(update=changed)
        assert store.load_snapshot(other).events==()


def test_duplicate_body_is_idempotent_and_changed_body_conflicts(repository):
    """旧版本重试同正文也不重复写；同来源改正文拒绝整个批次。"""
    store,scope,m=repository
    first=event(m)
    store.append_events(scope,(first,),0)
    assert store.append_events(scope,(first,),0).status=="duplicate"
    changed=event(m,body={"text":"改了正文"})
    assert store.append_events(scope,(changed,event(m,"new",2)),1).status=="conflict"
    assert store.load_snapshot(scope).version==1
    assert len(store.load_snapshot(scope).events)==1


def test_competing_old_versions_have_exactly_one_winner(repository):
    """两个请求都基于版本 0 推进时最多一个成功；不能最后写入覆盖。"""
    store,scope,m=repository
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda source:store.append_events(scope,(event(m,source),),0),["race-a","race-b"]))
    assert sorted(row.status for row in results)==["accepted","conflict"]
    assert store.load_snapshot(scope).version==1
    assert len(store.load_snapshot(scope).events)==1


def test_late_completion_does_not_reorder_trusted_input_sequence(repository):
    """晚完成的第一轮追加到新版本后仍按输入顺序重放，不冒充最新用户纠正。"""
    store,scope,m=repository
    store.append_events(scope,(event(m,"second",2,body={"text":"预算改60元"}),),0)
    store.append_events(scope,(event(m,"first",1,body={"text":"预算80元"}),),1)
    snapshot=store.load_snapshot(scope)
    assert [row.turn_seq for row in snapshot.events]==[1,2]
    assert snapshot.events[-1].body["text"]=="预算改60元"
    assert store.load_snapshot(scope,1).source_gap is True
    assert snapshot.source_gap is False


def test_rebuild_and_repeated_schema_initialization_preserve_raw_events(repository):
    """重启、重复建表和重放不改变事实版本；旧 snapshot 仍可复核。"""
    store,scope,m=repository
    store.append_events(scope,(event(m),),0)
    rebuilt=type(store)(store.engine)
    assert rebuilt.load_snapshot(scope)==store.load_snapshot(scope)
    assert rebuilt.rebuild_snapshot(scope).events==store.load_snapshot(scope).events


def test_idle_epoch_rejects_late_append_and_new_epoch_starts_empty(repository):
    """受控时钟使旧 epoch 失活，迟到提交失败；新 epoch 不自动召回旧对象。"""
    store,scope,m=repository
    store.append_events(scope,(event(m),),0)
    future=datetime.now(timezone.utc)+timedelta(hours=25)
    result=store.cleanup(now=future,idle_hours=24,derived_days=30,synthetic_only=True)
    assert result["deactivated"]>=1
    assert store.append_events(scope,(event(m,"late",2),),1).status=="conflict"
    assert store.load_snapshot(scope).active is False
    assert store.load_snapshot(scope.model_copy(update={"epoch":"new-epoch"})).events==()


def test_retention_preserves_uncertain_write_and_never_deletes_run_store(repository):
    """派生清理不能抹掉写入不明事实；独立业务检查点表不是会话清理目标。"""
    store,scope,m=repository
    from service.state import MySqlRunStore
    run_store=MySqlRunStore(store.engine)
    checkpoint=dict(runId="synthetic-protected-"+scope.session_id,userId=scope.user_id,sessionId=scope.session_id,
                    status="failed",inFlightWrite={"taskId":"write-1"})
    run_store.save(checkpoint)
    store.append_events(scope,(event(m,body={"phase":"waiting_confirmation","inFlightWrite":{"taskId":"write-1"}},kind="pending"),),0)
    result=store.cleanup(now=datetime.now(timezone.utc)+timedelta(days=31),idle_hours=24,derived_days=30,synthetic_only=True)
    assert result["protected"]>=1
    assert store.load_snapshot(scope).events
    assert store.load_snapshot(scope).events[0].body["inFlightWrite"]["taskId"]=="write-1"
    assert run_store.load(checkpoint["runId"])==checkpoint


def test_retention_cannot_be_enabled_for_real_user_data_by_default(repository):
    """草案保留期只授权合成环境，不能通过省略环境配置直接清理真实新增历史。"""
    store,scope,m=repository
    store.append_events(scope,(event(m),),0)
    with pytest.raises(ValueError,match="合成"):
        store.cleanup(now=datetime.now(timezone.utc)+timedelta(days=31),synthetic_only=False)


@pytest.mark.parametrize("key",["confirmationGrantId","paymentConfirmationGrantId","confirmationAccepted"])
def test_public_event_cannot_persist_preparation_credentials(repository,key):
    """公开会话材料不保存 prepared 凭证，私有 run 检查点仍由原存储独立负责。"""
    _,_,m=repository
    with pytest.raises(ValueError):
        event(m,kind="tool_result",body={"data":{key:"synthetic-never-public"}})


def test_migration_creates_real_mysql_tables_and_can_run_twice(repository):
    """实际执行迁移两次，临时前缀避免已有 create_all 表掩盖 SQL 错误。"""
    from sqlalchemy import inspect
    store,_,_=repository
    root=Path(__file__).resolve().parents[1]
    migration=root.joinpath("database/schema/004_conversation_context.sql").read_text(encoding="utf-8")
    prefix="cc02_"+uuid.uuid4().hex[:10]+"_"
    expected={"scopes","events","snapshots","entities","presentations","summary_jobs","summary_segments"}
    script=migration.replace("conversation_",prefix)
    try:
        with store.engine.begin() as connection:
            for _ in range(2):
                for statement in script.split(";"):
                    if statement.strip():connection.exec_driver_sql(statement)
        inspector=inspect(store.engine)
        assert {name.removeprefix(prefix) for name in inspector.get_table_names() if name.startswith(prefix)}==expected
        assert {column["name"] for column in inspector.get_columns(prefix+"events")}=={
            "scope_key","source_id","event_seq","turn_seq","accepted_version","fingerprint","event"}
        assert {index["name"] for index in inspector.get_indexes(prefix+"events")}=={"ix_context_replay"}
    finally:
        # 只删除本例刚创建的随机前缀表，既有会话和业务数据不属于清理范围。
        assert prefix.startswith("cc02_") and prefix.endswith("_")
        with store.engine.begin() as connection:
            for suffix in expected:
                connection.exec_driver_sql("DROP TABLE IF EXISTS `"+prefix+suffix+"`")


def test_mixed_duplicate_and_new_events_commit_one_new_version(repository):
    """批次中已落库事实不重复插入，新事件统一推进一次版本，不按条目乱增。"""
    store,scope,m=repository
    prior=event(m)
    store.append_events(scope,(prior,),0)
    result=store.append_events(scope,(prior,event(m,"source-2",2)),1)
    assert result.status=="accepted" and result.version==2
    assert len(store.load_snapshot(scope).events)==2
    assert store.append_events(scope,(event(m,"stale",3),),0).reason=="stale_version"


def test_terminal_checkpoint_allows_derived_cleanup_without_reviving_epoch(repository):
    """等待停点结束后旧事实可按合成期限清理；墓碑阻止旧 epoch 被迟到请求重建。"""
    store,scope,m=repository
    store.append_events(scope,(event(m,kind="pending",body={"phase":"waiting_confirmation"}),),0)
    store.append_events(scope,(event(m,"terminal",2,kind="pending",body={"phase":"completed"}),),1)
    result=store.cleanup(now=datetime.now(timezone.utc)+timedelta(days=31),synthetic_only=True)
    assert result["purged"]>=1
    assert store.append_events(scope,(event(m,"late",3),),2).reason=="epoch_inactive"
    with pytest.raises(ValueError,match="清理"):
        store.load_snapshot(scope)
