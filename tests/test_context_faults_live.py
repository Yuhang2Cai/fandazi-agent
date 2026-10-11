"""CC-10真实传输故障：实际Spring写入后截断响应，核对不确定状态和禁止自动重发。

仅在本机故障代理已显式启动、完整Agent已指向代理时运行；账户、凭证与工具仍由
真实服务生成。控制文件只指定一次故障，不向模型或业务数据库注入虚构结果。
"""
from pathlib import Path
import json
import os
import uuid
import pytest
from sqlalchemy import text
from tests.test_context_e2e_live import (
    environment, account, message, business_counts, execution_proof, save_proof,
)


pytestmark = pytest.mark.skipif(os.getenv('RUN_CONTEXT_FAULT_LIVE') != '1',
    reason='需要显式启用本任务真实传输故障代理')


def arm(owner, session, tool, mode):
    """限定忽略目录控制文件和本例的合成scope；仅影响一个指定工具请求。"""
    path = Path(os.environ['CONTEXT_FAULT_CONTROL']).resolve()
    assert path.parent == Path(__file__).resolve().parents[1].joinpath('.runtime/context-coreference').resolve()
    assert path.name == 'cc10-fault-control.json'
    path.write_text(json.dumps(dict(armed=True, owner=owner, session=session, tool=tool, mode=mode)), encoding='utf-8')


def audit(owner, session):
    """仅读取当前合成scope的传输计数，与Spring唯一业务执行分别核对。"""
    path = Path(os.environ['CONTEXT_FAULT_AUDIT'])
    rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()] if path.exists() else []
    return [row for row in rows if row['userId'] == owner and row['sessionId'] == session]


def test_live_read_fault_stops_without_business_write(environment, account):
    """真实只读请求在转发前收到一次503，应明确失败，无Spring执行或业务增量。"""
    client, owner = account
    session = str(uuid.uuid4())
    before = business_counts(environment, owner)
    arm(owner, session, 'get_store_detail', 'fail_before_read')
    result, elapsed = message(client, session, '查询门店' + environment['stores'][0]['publicId'] + '的地址')
    rows = audit(owner, session)
    with environment['spring'].connect() as connection:
        count = connection.execute(text('SELECT COUNT(*) FROM agent_tool_executions WHERE user_id=:u AND session_id=:s'),
                                   dict(u=owner, s=session)).scalar_one()
    save_proof('fault-read', dict(session=session, status=result['status'], message=result.get('message'),
        elapsed_ms=elapsed, transport=rows, spring_executions=count, business_before=before,
        business_after=business_counts(environment, owner)))
    assert result['status'] == 'FAILED'
    assert len(rows) == 1 and rows[0]['forwarded'] is False
    assert count == 0 and business_counts(environment, owner) == before


def test_live_committed_order_with_lost_response_is_uncertain_and_never_replayed(environment, account):
    """Spring已建单而响应截断时必须保留inFlightWrite/uncertain，重复确认不能再次建单或支付。"""
    client, owner = account
    session = str(uuid.uuid4())
    deals = client.get('/api/stores/' + environment['stores'][0]['publicId'] + '/deals').json()
    before = business_counts(environment, owner)
    first, _ = message(client, session, '购买套餐' + deals[1]['publicId'] + '，数量1份')
    assert first['status'] == 'AWAITING_CONFIRMATION'
    arm(owner, session, 'create_group_buy_order', 'drop_after_commit')
    result, elapsed = message(client, session, '确认下单')
    with environment['agent'].connect() as connection:
        row = connection.execute(text("SELECT run_id,JSON_EXTRACT(snapshot,'$.uncertain') uncertain,"
            "JSON_EXTRACT(snapshot,'$.inFlightWrite') in_flight FROM agent_service_runs "
            "WHERE user_id=:u AND session_id=:s AND JSON_EXTRACT(snapshot,'$.uncertain')=true"),
            dict(u=owner, s=session)).mappings().one_or_none()
    # 先保存失败后的真实增量，再重复确认验证不自动重发，避免后续断言遮蔽首次故障。
    proof = execution_proof(environment, owner, session)
    save_proof('fault-lost-write', dict(session=session, status=result['status'], elapsed_ms=elapsed,
        uncertain=row is not None, in_flight=bool(row and row['in_flight']), execution=proof,
        transport=audit(owner, session), business_before=before, business_after=business_counts(environment, owner)))
    assert result['status'] == 'FAILED' and row is not None and row['in_flight']
    assert business_counts(environment, owner) == {**before, 'group_buy_orders': 1}
    repeated, repeat_elapsed = message(client, session, '确认下单')
    after = execution_proof(environment, owner, session)
    writes = [call for call in after['calls'] if call['tool'] in {'create_group_buy_order', 'pay_mock_order'}]
    save_proof('fault-lost-write-repeat', dict(session=session, status=repeated['status'],
        elapsed_ms=repeat_elapsed, uncertain_run=row['run_id'], execution=after,
        transport=audit(owner, session), business_before=before, business_after=business_counts(environment, owner)))
    assert len(writes) == 1 and writes[0]['tool'] == 'create_group_buy_order'
    assert business_counts(environment, owner) == {**before, 'group_buy_orders': 1}
