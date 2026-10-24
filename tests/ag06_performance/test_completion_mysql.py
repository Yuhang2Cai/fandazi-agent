"""真实MySQL完成门控：复用独占task夹具，只读/本地事务，不调用任何付费模型。"""
from types import SimpleNamespace
from sqlalchemy import select
from tests.task_test_support import task_case
from tests.test_task_checkpoints import completion
from tests.ag06_performance.completion import verify_completed_turns


def reader(case):
    """把真实夹具引擎接入验收只读接口，SQL及JOIN由门控自身实际执行。"""
    def sql(query,args=(),*,agent=False):
        """仅读取同一合成库；不把查询替身作为真实持久化证据。"""
        assert agent is True
        with case['store'].engine.connect() as connection:
            return [dict(row) for row in connection.exec_driver_sql(query,args).mappings()]
    return SimpleNamespace(scopes=[case['scope'].key],sql=sql)


def test_mysql_checkpoint_success_with_running_receipt_is_rejected(task_case):
    """复现已观察的死锁后状态：私有检查点成功，但完成事务未提交必须失败。"""
    c=task_case
    c['store'].save_checkpoint(c['fence'],c['owner'],{**c['state'],'status':'succeeded'})
    result=verify_completed_turns(reader(c))
    assert result['status']=='failed' and result['runs_checked']==1
    assert 'turn_not_completed' in {row['code'] for row in result['failures']}
    # 门控只能读原run，不得自行补写完成或清空未知占位来制造通过。
    with c['store'].engine.connect() as connection:
        row=connection.execute(select(c['store'].turns).where(c['store'].turns.c.run_id==c['request'].run_id)).mappings().one()
    assert row['state']=='running' and row['active_task_key'] is not None and row['completion'] is None


def test_mysql_committed_and_submitted_receipt_passes(task_case):
    """真实保存完成及Spring提交标记后通过；没有提交标记仍阻断，不重发业务。"""
    c=task_case;value=completion(c)
    c['store'].complete(c['fence'],c['owner'],value)
    assert verify_completed_turns(reader(c))['status']=='failed'
    c['store'].mark_submitted(c['fence'],value)
    result=verify_completed_turns(reader(c))
    assert result['status']=='passed' and result['runs_checked']==1 and result['failures']==[]


def test_mysql_bound_run_missing_receipt_is_not_hidden_by_join(task_case):
    """保留真实绑定但删除本例回执，LEFT JOIN必须暴露缺行，不能当无任务通过。"""
    c=task_case
    with c['store'].engine.begin() as connection:
        connection.execute(c['store'].turns.delete().where(c['store'].turns.c.run_id==c['request'].run_id))
    result=verify_completed_turns(reader(c))
    assert result['status']=='failed' and result['runs_checked']==1
    assert 'turn_receipt_missing' in {row['code'] for row in result['failures']}
