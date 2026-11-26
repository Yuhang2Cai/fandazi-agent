"""CC-10真实事务补充验收：数量纠正及复合购买的两次确认。

复用本任务真实服务与合成账户夹具；每轮先保存公开结果、唯一工具执行及业务增量，
再按人工冻结预期断言。此处不提供模型替身，不修改后端种子及确认凭证。
"""
import os
import subprocess
import sys
import uuid
from sqlalchemy import text
from tests.test_context_e2e_live import (
    pytestmark, environment, account, message, business_counts, execution_proof, save_proof, WRITES,
)


def test_live_quantity_correction_requotes_without_order(environment, account):
    """报价后把一份改两份必须重新报价和确认，不能沿用旧报价或提前写入订单。"""
    client, owner = account
    session = str(uuid.uuid4())
    deals = client.get('/api/stores/' + environment['stores'][0]['publicId'] + '/deals').json()
    deal = deals[1]['publicId']
    before = business_counts(environment, owner)
    turns = []

    def send(query):
        """每轮证据立即落盘，后续失败仍可定位首次状态与真实调用。"""
        result, elapsed = message(client, session, query)
        turns.append(dict(query=query, status=result['status'], message=result.get('message'),
                          summary=result.get('candidateCart'), elapsed_ms=elapsed))
        save_proof('quantity-correction', dict(session=session, turns=turns,
            execution=execution_proof(environment, owner, session), business_before=before,
            business_after=business_counts(environment, owner)))
        return result

    # 输入初始购买只授权准备报价；第一次等待时业务订单仍应为零。
    first = send('购买套餐' + deal + '，数量1份')
    assert first['status'] == 'AWAITING_CONFIRMATION'
    assert business_counts(environment, owner) == before
    previous = execution_proof(environment, owner, session)
    # 用户纠正是新输入事实；不能将纠正文本误认成旧动作的确认。
    revised = send('数量改为2份')
    assert revised['status'] == 'AWAITING_CONFIRMATION', '数量纠正必须重新进入确认'
    proof = execution_proof(environment, owner, session)
    quotes = [row for row in proof['calls'] if row['tool'] == 'create_purchase_quote']
    assert len(quotes) == 2 and [row['arguments'].get('quantity') for row in quotes] == [1, 2]
    assert quotes[1]['action_version'] > quotes[0]['action_version'], '纠正必须更新动作版本'
    assert proof['executions'] > previous['executions']
    assert not WRITES.intersection(row['tool'] for row in proof['calls'])
    assert business_counts(environment, owner) == before
    cancelled = send('取消')
    assert cancelled['status'] == 'COMPLETED' and cancelled.get('nextAction') == 'cancelled'
    assert business_counts(environment, owner) == before


def test_live_composite_purchase_requires_separate_payment_confirmation(environment, account):
    """复合购买与优惠券查询分目标执行；确认下单只建一个待支付订单，第二次才模拟支付。"""
    client, owner = account
    session = str(uuid.uuid4())
    deals = client.get('/api/stores/' + environment['stores'][0]['publicId'] + '/deals').json()
    deal = deals[1]['publicId']
    before = business_counts(environment, owner)
    turns = []

    def send(query):
        """保存每个确认边界的公开摘要和实际业务状态，不保存内部授权。"""
        result, elapsed = message(client, session, query)
        with environment['spring'].connect() as connection:
            orders = [dict(row) for row in connection.execute(text(
                'SELECT public_id,status,quantity FROM group_buy_orders WHERE user_id=:owner'),
                dict(owner=owner)).mappings()]
        turns.append(dict(query=query, status=result['status'], message=result.get('message'),
                          summary=result.get('candidateCart'), orders=orders, elapsed_ms=elapsed))
        save_proof('composite-buy-two-confirmations', dict(session=session, turns=turns,
            execution=execution_proof(environment, owner, session), business_before=before,
            business_after=business_counts(environment, owner)))
        return result

    first = send('购买套餐' + deal + '，数量1份并模拟支付；另外查询我的优惠券')
    observed = next((row['payload'].get('intent') for row in first.get('events', [])
                     if row['type'] == 'intent_decided'), None)
    assert observed == 'composite', '复合入口必须保留两项目标'
    assert first['status'] == 'AWAITING_CONFIRMATION'
    assert business_counts(environment, owner) == before
    second = send('确认下单')
    assert second['status'] == 'AWAITING_CONFIRMATION', '第一次确认后仍应等待支付确认'
    calls = execution_proof(environment, owner, session)['calls']
    assert sum(row['tool'] == 'create_group_buy_order' for row in calls) == 1
    assert not any(row['tool'] == 'pay_mock_order' for row in calls)
    assert business_counts(environment, owner) == {**before, 'group_buy_orders': 1}
    # 显式指定任务生命周期脚本时，在支付确认前真实重启Agent；数据库、会话和客户端保持原样。
    # 脚本只操作本任务校验过的PID，不能用重新构造检查点替代进程恢复验收。
    restart=os.getenv('CONTEXT_RESTART_AGENT_SCRIPT')
    if restart:
        subprocess.run([sys.executable,restart,'restart','full','agent'],check=True)
        turns.append(dict(event='agent_process_restarted_before_payment',persisted_orders=1))
    third = send('确认支付')
    assert third['status'] == 'COMPLETED'
    calls = execution_proof(environment, owner, session)['calls']
    assert sum(row['tool'] == 'create_group_buy_order' for row in calls) == 1
    assert sum(row['tool'] == 'pay_mock_order' for row in calls) == 1
    assert any(row['tool'] == 'query_coupon' for row in calls), '独立只读目标不能因购买暂停而丢失'
    assert business_counts(environment, owner) == {**before, 'group_buy_orders': 1}
    with environment['spring'].connect() as connection:
        status = connection.execute(text('SELECT status FROM group_buy_orders WHERE user_id=:owner'),
                                    dict(owner=owner)).scalar_one()
    assert status == 'PAID', '公开完成必须有数据库支付事实'
