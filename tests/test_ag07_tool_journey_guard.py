"""02.4 实采前的固定顺序/次数守卫；拒绝路径不能消费真实发送。"""
import importlib
from pathlib import Path

import pytest


def api():
    """以缺类指定失败建立前置，不启动容器或服务。"""
    assert (Path(__file__).resolve().parents[1]/'tests/ag07_operations/tool_journey_guard.py').exists(), '缺少02.4预算守卫'
    return importlib.import_module('tests.ag07_operations.tool_journey_guard')


def test_fixed_sequence_reserves_before_send_and_no_second_round():
    """唯一写入发送前先扣次数，丢响应只允许回查，不重新分配写额度。"""
    gate=api().ToolJourneyGate()
    for operation in ('write_lost','receipt','denied','receipt'):
        gate.reserve(operation)
    assert gate.snapshot()=={'reserved':4,'new_write_limit':1,'new_write_reserved':1,'model_sends':0,'finished':True}
    with pytest.raises(ValueError,match='journey_exhausted'):gate.reserve('write_lost')


@pytest.mark.parametrize('first',['receipt','denied','model','another_write'])
def test_order_or_extra_action_rejected_before_counter(first):
    """固定次序不可被调用方扩成更多动作；失败不会悄悄推进下一步。"""
    gate=api().ToolJourneyGate()
    with pytest.raises(ValueError,match='journey_order_mismatch'):gate.reserve(first)
    assert gate.snapshot()['reserved']==0


def test_error_stops_remaining_reservations():
    """指定丢响应由方案预期处理，其它失败终止整轮，不选择性重试。"""
    gate=api().ToolJourneyGate();gate.reserve('write_lost');gate.fail('unexpected')
    with pytest.raises(ValueError,match='journey_failed'):gate.reserve('receipt')


def test_network_only_allows_declared_numeric_loopback_ports():
    """拒绝外部模型、DNS别名和其它任务端口，不读取凭据或发探测请求。"""
    check=api().check_destination
    for address in [('127.0.0.1',13372),('127.0.0.1',18073),('127.0.0.1',18074)]:check(address)
    for address in [('127.0.0.1',3306),('localhost',18073),('8.8.8.8',443),('::1',18073)]:
        with pytest.raises(ValueError,match='unregistered_network_destination'):check(address)


def test_async_resolver_numeric_bytes_are_same_fixed_destination():
    """AnyIO将IP转ASCII字节，允许等价字面地址但不放开域名或其它端口。"""
    api().check_destination((b'127.0.0.1',18073))
    with pytest.raises(ValueError,match='unregistered_network_destination'):
        api().check_destination((b'localhost',18073))
