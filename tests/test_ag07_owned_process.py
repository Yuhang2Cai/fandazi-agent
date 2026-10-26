"""AG07自有进程关闭证明：真实无网络子进程，不能把PID重用或强杀当正常排空。"""
from pathlib import Path
import importlib
import os
import sys
import pytest


def api():
    """缺少守卫先形成指定红测，不启动真实服务。"""
    assert Path('tests/ag07_operations/owned_process.py').exists(), '缺少正常关闭的自有进程驱动'
    return importlib.import_module('tests.ag07_operations.owned_process')


def test_owned_child_closes_via_stdin_and_returns_identity(tmp_path):
    """子进程只读STOP并正常退出；记录实际PID/创建时间，不使用进程名扫描清理。"""
    module=api();proc=module.OwnedProcess([sys.executable,'-u','-c','import sys; assert sys.stdin.readline().strip()=="STOP"'],
        tmp_path,os.environ,tmp_path/'child.log')
    proc.start()
    result=proc.stop(timeout=5)
    assert result['exit']==0 and result['forced'] is False and result['pid']>0
    assert proc.stop(timeout=5)==result


def test_pid_identity_mismatch_does_not_terminate_child(tmp_path):
    """记录被篡改时拒绝关闭；恢复原身份后才能清理本测试子进程。"""
    module=api();proc=module.OwnedProcess([sys.executable,'-u','-c','import sys; sys.stdin.readline()'],
        tmp_path,os.environ,tmp_path/'child.log');proc.start();original=proc.created
    try:
        proc.created=-1
        with pytest.raises(ValueError):proc.stop(timeout=5)
        assert proc.process.poll() is None
    finally:
        proc.created=original;proc.stop(timeout=5)


def test_abnormal_exit_remains_failure_on_repeated_close(tmp_path):
    """防止第一次异常退出被第二次幂等关闭包装为成功停写凭证。"""
    proc=api().OwnedProcess([sys.executable,'-u','-c','import sys; sys.stdin.readline(); sys.exit(7)'],
        tmp_path,os.environ,tmp_path/'bad-child.log');proc.start()
    for _ in range(2):
        with pytest.raises(ValueError,match='owned_process_abnormal_exit'):
            proc.stop(timeout=5)
    assert proc.process.poll()==7
