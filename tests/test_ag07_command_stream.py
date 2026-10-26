"""有界外部命令适配的真实本地子进程测试；不连接Docker、数据库或模型。"""
import importlib
from pathlib import Path
import sys
import pytest


def api():
    """模块缺失形成指定失败，不以缺少外部服务代替红测。"""
    assert Path('tests/ag07_operations/command_stream.py').exists(),'缺少有界命令流适配'
    return importlib.import_module('tests.ag07_operations.command_stream')


def command(code):
    """本测试只运行当前Python解释器的固定合成程序。"""
    return [sys.executable,'-u','-c',code]


def test_binary_output_and_large_stderr_do_not_deadlock():
    """stdout正确保留二进制，stderr超出公开摘要大小仍必须被消费，不能堵住导出。"""
    data=b''.join(api().stream_command(command('import sys; sys.stderr.write("x"*100000); sys.stdout.buffer.write(bytes([0,255,10]))'),timeout=5,max_bytes=8))
    assert data==b'\x00\xff\n'


def test_nonzero_exit_never_yields_success():
    """即使已收到部分dump，子命令失败也必须向上抛错，不能签发完整备份。"""
    with pytest.raises(RuntimeError,match='command_failed'):
        list(api().stream_command(command('import sys; print("partial"); sys.exit(3)'),timeout=5,max_bytes=100))


def test_output_limit_stops_only_own_child():
    """超限必须实际停止本次子进程；外部Docker内的操作状态另由上层核查，不能推断。"""
    with pytest.raises(ValueError,match='command_output_budget'):
        list(api().stream_command(command('import sys; sys.stdout.buffer.write(b"x"*10000)'),timeout=5,max_bytes=100))


def test_silent_child_has_deadline():
    """空输出也要受总时限控制，防止在read阻塞时无法执行父驱动清理。"""
    with pytest.raises(TimeoutError,match='command_deadline'):
        list(api().stream_command(command('import time; time.sleep(5)'),timeout=.2,max_bytes=100))


def test_input_file_is_streamed_and_not_shell_interpreted(tmp_path):
    """实际二进制stdin用于导入，路径及内容不拼接shell，文件只读且有输入预算。"""
    source=tmp_path/'source';source.write_bytes(b'abc\x00\xff')
    result=b''.join(api().stream_command(command('import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())'),
        timeout=5,max_bytes=10,input_path=source))
    assert result==b'abc\x00\xff'
