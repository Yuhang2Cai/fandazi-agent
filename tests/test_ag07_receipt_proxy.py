"""F01专属只读原回执代理的离线守卫，禁止把故障通道变成业务写或任意转发。"""
import importlib
from pathlib import Path
import pytest


def api():
    """指定缺实现断言，不把模块导入失败当红测证据。"""
    assert Path('tests/ag07_operations/receipt_proxy.py').exists(),'缺少有界原回执代理'
    return importlib.import_module('tests.ag07_operations.receipt_proxy')


def test_proxy_scope_is_exact_and_readonly():
    """唯一路径和完整查询必须相符；别的账号、重复参数、POST均不转发。"""
    gate=api().ReceiptProxyGate('/internal/v2/task-executions/key',{'userId':'1','sessionId':'s'})
    gate.reserve('GET','/internal/v2/task-executions/key?userId=1&sessionId=s')
    for method,path in [('POST','/internal/v2/task-executions/key?userId=1&sessionId=s'),
        ('GET','/internal/v2/task-executions/key?userId=2&sessionId=s'),
        ('GET','/internal/v2/task-executions/key?userId=1&sessionId=s&userId=1')]:
        with pytest.raises(ValueError):gate.reserve(method,path)
    assert gate.sent==1


def test_proxy_only_one_fault_and_one_recovery():
    """故障必须发生在有真实基线回读后，恢复后不能重复注入下一轮。"""
    gate=api().ReceiptProxyGate('/internal/v2/task-executions/key',{})
    with pytest.raises(ValueError):gate.inject()
    gate.reserve('GET','/internal/v2/task-executions/key');gate.inject()
    assert gate.refusing
    gate.recover();assert not gate.refusing
    with pytest.raises(ValueError):gate.inject()
    with pytest.raises(ValueError):gate.recover()


def test_proxy_has_six_read_hard_limit():
    """基线1、故障3、恢复2，所有请求先扣额度，无第二轮或隐式重试。"""
    gate=api().ReceiptProxyGate('/internal/v2/task-executions/key',{})
    for _ in range(6):gate.reserve('GET','/internal/v2/task-executions/key')
    with pytest.raises(ValueError):gate.reserve('GET','/internal/v2/task-executions/key')


def test_single_read_tool_post_cannot_change_body_or_become_write():
    """HTTP用POST不等于业务写；只允许冻结get_order_detail正文，禁止任意工具或新对象。"""
    import inspect
    assert 'body' in inspect.signature(api().ReceiptProxyGate).parameters,'缺少冻结只读工具正文守卫'
    gate=api().ReceiptProxyGate('/internal/v2/tools/get_order_detail',{},body={'payload':{'orderId':'original'}})
    gate.reserve('POST','/internal/v2/tools/get_order_detail',{'payload':{'orderId':'original'}})
    with pytest.raises(ValueError):gate.reserve('POST','/internal/v2/tools/get_order_detail',{'payload':{'orderId':'other'}})
    with pytest.raises(ValueError):api().ReceiptProxyGate('/internal/v2/tools/create_group_buy_order',{},body={})
