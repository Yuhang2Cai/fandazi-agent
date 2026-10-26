"""私有控制管道的真实本机子进程验证；不连接服务，不发送模型或业务。"""
import os
from pathlib import Path
import sys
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
    proc.start();return proc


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
