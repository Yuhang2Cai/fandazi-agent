"""本机运维CLI与持久游标守卫；所有文件为合成，不连接业务系统。"""
from datetime import datetime,timezone
import importlib
import json
from pathlib import Path

import pytest

from operations.events import make_event


def api():
    """缺实现用指定断言，CLI失败须有安全原因码。"""
    assert Path('operations/cli.py').exists(), '缺少AG07本机CLI'
    return importlib.import_module('operations.cli')


def fixture(root,monkeypatch):
    """文件守卫照常，平台ACL另由真实watch验证，不在单测修改系统权限。"""
    module=api();root.mkdir();(root/'events').mkdir()
    monkeypatch.setattr(module,'verify_private',lambda path:None)
    (root/'deployment.json').write_text(json.dumps({'release':'abcdef0'}),'utf-8')
    return module


def test_incremental_state_restart_ack_and_trace(tmp_path,monkeypatch,capsys):
    """一个真实文件事件只消费一次，重建CLI对象仍保留告警及确认，不重跑工具。"""
    root=tmp_path/'private';module=fixture(root,monkeypatch)
    now=datetime.now(timezone.utc).timestamp();stamp=datetime.fromtimestamp(now,timezone.utc).isoformat()
    event=make_event('tool',{'status':'unknown','executionKeyHash':'a'*24,'releaseId':'abcdef0','utcTime':stamp})
    (root/'events/events.jsonl').write_text(json.dumps(event)+'\n','utf-8')
    first=module.poll(root,now+0.1);second=module.poll(root,now+0.2)
    assert first['metrics']['tools']['unknown']==second['metrics']['tools']['unknown']==1
    assert second['read']['new_events']==0
    assert module.main(['--root',str(root),'trace','--key','a'*24])==0
    assert event['eventId'] in capsys.readouterr().out
    row=next(x for x in second['alerts'] if x['rule']=='A01')
    assert module.main(['--root',str(root),'alerts','ack','--id',row['id'],'--reason-code','investigating'])==0
    assert module.load_state(root)['engine']['alerts'][row['id']]['status']=='acknowledged'
    assert module.main(['status','--root',str(root)])==0
    assert next(x for x in module.load_state(root)['summary']['alerts'] if x['id']==row['id'])['status']=='acknowledged'


def test_bad_json_budget_and_redacted_error(tmp_path,monkeypatch,capsys):
    """坏内容和超大行拒绝，stderr不能回显文件正文或私有路径。"""
    root=tmp_path/'private';module=fixture(root,monkeypatch)
    (root/'events/events.jsonl').write_text('SECRET_SENTINEL\n','utf-8')
    assert module.main(['--root',str(root),'watch','--max-polls','1'])==2
    output=capsys.readouterr();assert 'SECRET_SENTINEL' not in output.err and str(root) not in output.err
    (root/'events/events.jsonl').write_text('x'*8200+'\n','utf-8')
    assert module.main(['--root',str(root),'watch','--max-polls','1'])==2


def test_lock_prevents_watch_ack_lost_updates(tmp_path,monkeypatch):
    """同一份状态不能并发更新；watch只在单轮持锁，轮询间允许确认。"""
    root=tmp_path/'private';module=fixture(root,monkeypatch)
    with module.state_lock(root):
        with pytest.raises(ValueError,match='busy'):module.poll(root,100)
    assert not (root/'monitor.lock').exists()


def test_unknown_health_and_window_scope(tmp_path,monkeypatch):
    """无观测状态不能假健康；CLI只提供有实际保留数据的窗口。"""
    root=tmp_path/'private';module=fixture(root,monkeypatch);result=module.poll(root,100)
    assert result['metrics']['status']=='no_data'
    assert any(row['rule']=='A05' for row in result['alerts'])
    assert result['coverage']['control']=='unknown'
    with pytest.raises(ValueError,match='window'):module.metrics(root,61,100)


def test_long_request_and_unscoped_unknown_survive_window(tmp_path,monkeypatch):
    """长请求不能因60秒窗口淘汰被误报恢复；缺执行键的unknown仍须告警。"""
    root=tmp_path/'private';module=fixture(root,monkeypatch)
    rows=[make_event('request',{'status':'accepted','requestKey':'b'*24,'releaseId':'abcdef0','utcTime':datetime.fromtimestamp(100,timezone.utc).isoformat()}),
          make_event('tool',{'status':'unknown','releaseId':'abcdef0','utcTime':datetime.fromtimestamp(100,timezone.utc).isoformat()})]
    (root/'events/events.jsonl').write_text(''.join(json.dumps(row)+'\n' for row in rows),'utf-8')
    first=module.poll(root,101)
    assert any(x['rule']=='A01' for x in first['alerts'])
    module.poll(root,140);result=module.poll(root,170)
    assert any(x['reason']=='slow_request' and x['status']=='open' for x in result['alerts'])


def test_clear_without_authority_receipt_cannot_resolve(tmp_path,monkeypatch):
    """health文件普通清空声明不构成原键权威闭合，未认证字段不能解除告警。"""
    root=tmp_path/'private';module=fixture(root,monkeypatch)
    stamp=lambda n:datetime.fromtimestamp(n,timezone.utc).isoformat()
    event=make_event('tool',{'status':'unknown','executionKeyHash':'a'*24,'releaseId':'abcdef0','utcTime':stamp(100)})
    (root/'events/events.jsonl').write_text(json.dumps(event)+'\n','utf-8');module.poll(root,101)
    (root/'health.json').write_text(json.dumps({'utc':stamp(102),'release':'abcdef0','cleared_writes':['a'*24]}),'utf-8')
    assert all(x['status']=='open' for x in module.poll(root,102)['alerts'] if x['rule']=='A01')
