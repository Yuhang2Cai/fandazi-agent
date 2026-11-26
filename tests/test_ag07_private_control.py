"""私有控制管道的真实本机子进程验证；不连接服务，不发送模型或业务。"""
import os
from pathlib import Path
import sys
import json
import time
import pytest
from tests.ag07_operations.owned_process import OwnedProcess


def api():
    """先验证缺少的父侧控制通道，避免把导入错误当预期断言。"""
    assert Path('tests/ag07_operations/private_control.py').exists(), '缺少一次发送的私有控制通道'
    from tests.ag07_operations.private_control import PrivateControl
    return PrivateControl


def child(tmp_path,mode):
    """有限子进程按两段发布回执，模拟真实文件尚未写完；STOP仍走正常退出。"""
    source='''import sys,json,time,pathlib
root=pathlib.Path(sys.argv[1]);mode=sys.argv[2]
(root/'child.ready').touch()
for line in sys.stdin:
 if line.strip()=='STOP':break
 command=json.loads(line)
 if mode=='silent':continue
 result={'status':'failed','errorType':'Injected'} if mode=='failed' else {'status':'ok','result':{'pid':1}}
 text=json.dumps(result)
 with (root/(command['id']+'.json')).open('x') as f:
  f.write(text[:4]);f.flush();time.sleep(.1);f.write(text[4:]);f.flush()
'''
    proc=OwnedProcess([sys.executable,'-u','-c',source,str(tmp_path),mode],tmp_path,os.environ,tmp_path/'child.log')
    started=time.monotonic();proc.start()
    # 子进程导入/启动不是通道请求耗时；先等它实际进入读取循环，仍保留原0.5秒请求截止。
    # 原用例在新虚拟环境中把启动延迟算作失败回执延迟，导致未测试到指定的拒绝分支。
    while not (tmp_path/'child.ready').exists() and time.monotonic()-started<5:
        time.sleep(.01)
    (tmp_path/'startup-observation.txt').write_text(json.dumps({'ready':(tmp_path/'child.ready').exists(),
        'elapsed_seconds':time.monotonic()-started}),encoding='utf-8')
    if not (tmp_path/'child.ready').exists():
        proc.stop(timeout=3)
        raise AssertionError('私有控制合成子进程未就绪，尚未测量请求截止')
    return proc


def test_partial_reply_is_not_resent_or_accepted(tmp_path,monkeypatch):
    """读到半份JSON只能等待同一次回执，不能重发维护命令。"""
    cls=api();monkeypatch.setattr('operations.local_files.verify_private',lambda p:None)
    proc=child(tmp_path,'ok')
    try:
        channel=cls(proc,tmp_path);assert channel.request('status',timeout=3)=={'pid':1}
        assert channel.sent==1 and len(list(tmp_path.glob('*.json')))==1
    finally:proc.stop(timeout=3)


@pytest.mark.parametrize('mode,error',[('failed',ValueError),('silent',TimeoutError)])
def test_failure_never_retries_or_returns_success(tmp_path,monkeypatch,mode,error):
    """失败回执或截止时间耗尽都终止通道；不得自动重复同一副作用。"""
    cls=api();monkeypatch.setattr('operations.local_files.verify_private',lambda p:None)
    proc=child(tmp_path,mode)
    try:
        channel=cls(proc,tmp_path)
        with pytest.raises(error):channel.request('status',timeout=.5)
        with pytest.raises(ValueError,match='control_channel_failed'):channel.request('status')
        assert channel.sent==1
    finally:proc.stop(timeout=3)


def test_unregistered_command_rejected_before_send(tmp_path,monkeypatch):
    """禁止私有运维通道扩大成任意命令/工具入口。"""
    cls=api();monkeypatch.setattr('operations.local_files.verify_private',lambda p:None)
    proc=child(tmp_path,'ok')
    try:
        channel=cls(proc,tmp_path)
        with pytest.raises(ValueError):channel.request('shell')
        with pytest.raises(ValueError):channel.request('bridge',payload={'op':'execute'})
        assert channel.sent==0
    finally:proc.stop(timeout=3)


def test_ui_profile_allows_only_its_three_commands(tmp_path,monkeypatch):
    """UI私有通道扩展不扩大07默认权限；错误profile/命令必须在管道发送前拒绝。"""
    cls=api();monkeypatch.setattr('operations.local_files.verify_private',lambda p:None)
    proc=child(tmp_path,'ok')
    try:
        channel=cls(proc,tmp_path,profile='ui_spring')
        with pytest.raises(ValueError):channel.request('enable_models')
        with pytest.raises(ValueError):channel.request('maintenance_on')
        assert channel.sent==0
        assert channel.request('hold_ordinary',timeout=3)=={'pid':1}
        assert channel.request('release_ordinary',timeout=3)=={'pid':1}
        with pytest.raises(ValueError):cls(proc,tmp_path,profile='unknown')
    finally:proc.stop(timeout=3)


def test_ui_binding_payload_rejects_before_process(tmp_path,monkeypatch):
    """空会话前置只许规范身份，非法附带SQL或布尔账号在进程/数据库访问前被拒绝。"""
    import pytest
    from tests.ag07_operations.private_control import PrivateControl
    monkeypatch.setattr('operations.local_files.verify_private',lambda root:None)
    control=PrivateControl(None,tmp_path,profile='ui_spring')
    for payload in ({'userId':True,'sessionId':'58f389f9-87c1-47af-946a-2a69108fb621'},
                    {'userId':1,'sessionId':'bad'}, {'userId':1,'sessionId':'58f389f9-87c1-47af-946a-2a69108fb621','sql':'bad'}):
        with pytest.raises(ValueError):control.request('bind_session',payload=payload)
    assert control.sent==0
