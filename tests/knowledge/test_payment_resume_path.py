"""复合图支付重准备只替换原已建单节点授权，再进入原图知识重验与目标判定；不执行或复制建单。"""
import copy
import pytest
import conversation.task_control as module
from conversation.tasks import TaskConflict


def example():
    """固定原订单、原支付依赖和独立知识节点；所有值均为组件合成输入，不作为线上成功证据。"""
    state=dict(phase='initial',status='waiting_confirmation',paymentResumeOrderId='own-order',waitingTaskId='pay',
        plan={'tasks':[dict(task_id='create',tool='create_group_buy_order',depends_on=['quote']),
                       dict(task_id='pay',tool='pay_mock_order',depends_on=['create'])]},
        completedTasks={'create':dict(orderId='own-order',status='PENDING_PAYMENT'),'faq':dict(faqs=[{'answer':'旧知识'}])})
    prepared=dict(summary={'resourceId':'own-order'},grant={'confirmationGrantId':'synthetic-new','expiresAt':'2099-01-01T00:00:00Z'})
    return state,prepared


def test_reprepared_payment_reenters_graph_without_recreating_order_or_skipping_knowledge():
    """只向原建单结果补新支付授权；保持initial让原图重查FAQ并产生同版目标事件，不能直接发确认结束。"""
    state,prepared=example();original=copy.deepcopy(state['plan'])
    assert hasattr(module,'restore_composite_payment'),'缺少复合图支付恢复的安全衔接'
    module.restore_composite_payment(state,prepared)
    assert state['plan']==original and set(state['completedTasks'])=={'create','faq'}
    assert state['completedTasks']['create']['orderId']=='own-order'
    assert state['completedTasks']['create']['paymentConfirmationGrantId']=='synthetic-new'
    assert state['phase']=='initial' and 'prepared' not in state and 'paymentResumeOrderId' not in state


@pytest.mark.parametrize('fault',['order','summary','tool','missing_source','multiple_sources'])
def test_foreign_or_ambiguous_payment_restore_preserves_original_checkpoint(fault):
    """错订单、错等待节点或非唯一建单依赖必须拒绝；拒绝前不破坏原检查点和未支付事实。"""
    state,prepared=example()
    if fault=='order':state['completedTasks']['create']['orderId']='other'
    elif fault=='summary':prepared['summary']['resourceId']='other'
    elif fault=='tool':state['plan']['tasks'][1]['tool']='request_refund'
    elif fault=='missing_source':state['completedTasks'].pop('create')
    else:
        state['plan']['tasks'].append(dict(task_id='another',tool='create_group_buy_order',depends_on=[]))
        state['plan']['tasks'][1]['depends_on'].append('another')
    before=copy.deepcopy(state)
    assert hasattr(module,'restore_composite_payment'),'缺少复合图支付恢复的安全衔接'
    with pytest.raises(TaskConflict):module.restore_composite_payment(state,prepared)
    assert state==before
