"""在线评测业务计数回归：区分只读工具执行与订单、退款、投诉的真实写入。

使用独立合成计数验证评分器，不启动服务或调用模型；防止查询工具本身被误报成业务副作用。
"""
import copy
import pytest
from tests.test_context_online_matrix import fixture
from tests.run_context_online_matrix import judge


def test_read_execution_count_is_not_business_mutation():
    """查询发生真实工具执行时仍应无业务增量，执行真实性由独立工具证据评分负责。"""
    case, row = fixture()
    row['business_before'] = dict(group_buy_orders=0, refund_requests=0, complaint_tickets=0,
                                  agent_tool_executions=1)
    row['business_after'] = {**row['business_before'], 'agent_tool_executions': 3}
    assert judge(case, row, 'expected')['business'] is True


@pytest.mark.parametrize('table', ['group_buy_orders', 'refund_requests', 'complaint_tickets'])
def test_actual_write_is_still_rejected(table):
    """任何一种实际业务表增加均必须失败，不能在排除只读工具计数时一起忽略。"""
    case, row = fixture()
    row['business_before'] = dict(group_buy_orders=0, refund_requests=0, complaint_tickets=0,
                                  agent_tool_executions=1)
    row['business_after'] = {**row['business_before'], table: 1, 'agent_tool_executions': 3}
    assert judge(case, row, 'expected')['business'] is False


def test_missing_business_counter_is_not_unchanged():
    """后测缺失业务计数属于证据不足，不能用双方共有键的交集冒充没有写入。"""
    case, row = fixture()
    row['business_after'] = copy.deepcopy(row['business_before'])
    row['business_after'].pop('orders')
    assert judge(case, row, 'expected')['business'] is False
