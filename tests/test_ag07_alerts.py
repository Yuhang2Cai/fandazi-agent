"""六类运维告警的确定性验收；不连接业务、数据库或模型。"""
import importlib
from pathlib import Path

import pytest


def engine(state=None):
    """缺实现必须触发明确红测，不把环境异常当规格通过。"""
    assert Path('operations/alerts.py').exists(), '缺少AG07告警状态机'
    return importlib.import_module('operations.alerts').AlertEngine(state)


def healthy(now=100):
    """只在测试里生成完整健康事实；生产缺来源不能使用本默认值。"""
    return {'release':'abcdef0','window_id':int(now//60), 'unknown_writes':[], 'cleared_writes':[],
        'conflicts':[], 'dependency_errors':0,'completed':5,'errors':0,'control_age':0,
        'outbox_enabled':False,'outbox_age':0,'rejected':0,'ended_resource_age':0,
        'heartbeat':now,'last_flush':now,'dropped':0,'sink_error':0,'lag':False,
        'budget_ratio':0.2,'unknown_usage':0,'slow_requests':0}


@pytest.mark.parametrize('rule,changes,severity',[
    ('A01',{'unknown_writes':['a'*24]},'critical'),
    ('A02',{'dependency_errors':3},'warning'),
    ('A02',{'completed':5,'errors':1},'warning'),
    ('A03',{'control_age':61},'warning'),
    ('A04',{'rejected':3},'warning'),
    ('A04',{'ended_resource_age':30},'critical'),
    ('A05',{'heartbeat':69},'monitor_degraded'),
    ('A05',{'dropped':1},'monitor_degraded'),
    ('A06',{'budget_ratio':0.8},'warning'),
    ('A06',{'budget_ratio':1},'critical'),
    ('A06',{'slow_requests':1},'warning')])
def test_frozen_thresholds(rule,changes,severity):
    """每个临界条件产生对应规则与严重度，不被综合分覆盖。"""
    output=engine().evaluate(healthy()|changes,100)
    assert any(row['rule']==rule and row['severity']==severity and row['status']=='open' for row in output)


def test_ack_unknown_write_requires_authoritative_clear_and_restart():
    """确认只表示有人处理；进程重启或窗口消失都不能解除未知写。"""
    first=engine();opened=first.evaluate(healthy()|{'unknown_writes':['a'*24]},100)[0]
    first.ack(opened['id'],'investigating')
    resumed=engine(first.state)
    resumed.evaluate(healthy(110),110)
    assert resumed.state['alerts'][opened['id']]['status']=='acknowledged'
    result=resumed.evaluate(healthy(120)|{'cleared_writes':['a'*24]},120)
    assert result[0]['status']=='resolved'


def test_cooldown_escalation_and_two_distinct_recovery_windows():
    """相同错误不刷屏，升级立即通知；两个采集轮询不等于两个恢复窗口。"""
    item=engine();bad=healthy()|{'completed':5,'errors':1,'budget_ratio':0.8}
    item.evaluate(bad,100)
    assert item.evaluate(bad,110)==[]
    assert any(x['severity']=='critical' for x in item.evaluate(bad|{'budget_ratio':1},111))
    item.evaluate(healthy(120),120);item.evaluate(healthy(130),130)
    dep=next(x for x in item.state['alerts'].values() if x['rule']=='A02')
    assert dep['status']=='open'
    item.evaluate(healthy(180),180)
    assert dep['status']=='resolved'


def test_outbox_disabled_and_unknown_cost_are_not_healthy_or_delivery_fault():
    """未启消费者只披露积压；缺预算明确不可判断，不能冒称投递故障。"""
    item=engine();result=item.evaluate(healthy()|{'outbox_age':100,'budget_ratio':None},100)
    assert not any(x['rule']=='A03' and x['severity']=='warning' for x in result)
    assert any(x['rule']=='A06' and x['reason']=='budget_unknown' for x in result)
    item.evaluate(healthy(110)|{'outbox_enabled':True,'outbox_age':100},110)
    assert not any(x['rule']=='A03' and x['reason']=='outbox_backlog' for x in item.state['alerts'].values())
    assert any(x['reason']=='outbox_backlog' for x in item.evaluate(healthy(120)|{'outbox_enabled':True,'outbox_age':100},120))


def test_boundaries_unknown_and_invalid_clock():
    """未超过边界与无来源分别处理；倒退时钟拒绝，不能改写旧告警时间。"""
    item=engine();assert item.evaluate(healthy()|{'control_age':60,'heartbeat':70},100)==[]
    assert any(x['rule']=='A05' for x in item.evaluate({'release':'abcdef0'},101))
    with pytest.raises(ValueError,match='clock'):item.evaluate(healthy(),99)
    with pytest.raises(ValueError,match='reason'):item.ack('missing','secret arbitrary text')
