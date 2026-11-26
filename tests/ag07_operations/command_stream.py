"""AG07验收命令流：固定argv、有限队列/输入/输出、单调期限，不修改宿主进程和网络。

本模块只持有本次创建的本机命令进程。Docker客户端退出不证明容器内操作退出，
失败时上层必须保持目标关闭并核查自有容器，不能据此签发正常停写证明。
"""
from pathlib import Path
import queue
import subprocess
import threading
import time


def stream_command(argv,*,timeout,max_bytes,input_path=None,cwd=None,env=None):
    """流式返回stdout块；非零退出/字节超限/静默超时均抛错，部分字节不能算有效归档。

输入文件最多256MiB，输出最多256MiB，stderr只消费不公开正文且最多1MiB。
生成器调用方须完整消费或显式close，结束时回收本次本机子进程与读取线程。
"""
    if (not isinstance(argv,list) or not argv or any(not isinstance(x,str) for x in argv)
            or not Path(argv[0]).is_absolute() or type(timeout) not in (int,float) or not 0<timeout<=120
            or type(max_bytes) is not int or not 0<max_bytes<=256*1024*1024):
        raise ValueError('invalid_command_budget')
    source=None;process=None;workers=[];stopping=threading.Event();completed=threading.Event()
    chunks=queue.Queue(maxsize=4);errors=[]
    try:
        if input_path is not None:
            path=Path(input_path)
            if not path.is_file() or path.is_symlink() or path.stat().st_size>256*1024*1024:
                raise ValueError('command_input_budget')
            source=path.open('rb')
        process=subprocess.Popen(argv,cwd=cwd,env=env,stdin=source or subprocess.DEVNULL,
            stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        deadline=time.monotonic()+timeout

        def output_reader():
            """有限队列为stdout施加背压，父方退出后不继续填充证据。"""
            try:
                while not stopping.is_set():
                    chunk=process.stdout.read(65536)
                    if not chunk:break
                    while not stopping.is_set():
                        try:chunks.put(chunk,timeout=.05);break
                        except queue.Full:pass
            except OSError:errors.append('command_output_read_failed')
            finally:completed.set()

        def error_reader():
            """持续排空错误管道避免死锁；不保存可能含SQL或凭据的原文。"""
            count=0
            try:
                while not stopping.is_set():
                    data=process.stderr.read(65536)
                    if not data:break
                    count+=len(data)
                    if count>1024*1024:errors.append('command_stderr_budget');break
            except OSError:errors.append('command_stderr_read_failed')

        workers=[threading.Thread(target=output_reader,name='ag07-command-output',daemon=True),
                 threading.Thread(target=error_reader,name='ag07-command-error',daemon=True)]
        for worker in workers:worker.start()
        size=0
        while True:
            if time.monotonic()>=deadline:raise TimeoutError('command_deadline')
            if errors:raise RuntimeError(errors[0])
            try:chunk=chunks.get(timeout=.05)
            except queue.Empty:
                if completed.is_set() and process.poll() is not None:break
                continue
            size+=len(chunk)
            if size>max_bytes:raise ValueError('command_output_budget')
            yield chunk
        # stderr尾部也必须消费完成，不能在最后一次输出后漏掉失败或超限。
        workers[1].join(max(.001,deadline-time.monotonic()))
        if workers[1].is_alive():raise TimeoutError('command_deadline')
        if errors:raise RuntimeError(errors[0])
        if process.returncode!=0:raise RuntimeError('command_failed:'+str(process.returncode))
    finally:
        stopping.set()
        if process is not None:
            # 这里只终止本次持有的命令句柄；绝不按进程名扫描或终止服务写者。
            if process.poll() is None:process.kill()
            process.wait(timeout=5)
            for worker in workers:worker.join(5)
            process.stdout.close();process.stderr.close()
            if any(worker.is_alive() for worker in workers):raise RuntimeError('command_reader_cleanup_incomplete')
        if source is not None:source.close()
