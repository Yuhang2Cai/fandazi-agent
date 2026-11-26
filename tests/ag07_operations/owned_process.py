"""AG07仅自有进程的正常关闭驱动，环境仅驻内存，不按名称终止或自动强杀。

部署/维护使用STOP私有stdin通道；未知写及实际排空由上层先验证，本模块只证明进程退出。
"""
from pathlib import Path
import subprocess
import psutil


class OwnedProcess:
    """保存本次亲自创建的PID/创建时间/argv；不允许接管外部进程或复用已退出对象。"""
    def __init__(self,args,cwd,env,log):
        """参数来自冻结驱动而非业务输入；日志目录需由上层先核私有ACL。"""
        self.args=list(args);self.cwd=Path(cwd);self.env=dict(env);self.log=Path(log)
        self.process=None;self.created=None;self.command=None;self.closed=None

    def start(self):
        """一次新建后台子进程，日志独占避免覆盖旧失败；不使用shell解析。"""
        if self.process is not None:raise ValueError('owned_process_already_started')
        with self.log.open('xb') as output:
            self.process=subprocess.Popen(self.args,cwd=self.cwd,env=self.env,stdin=subprocess.PIPE,
                stdout=output,stderr=output,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        actual=psutil.Process(self.process.pid)
        self.created=actual.create_time();self.command=actual.cmdline()
        return {'pid':self.process.pid,'created':self.created}

    def stop(self,*,timeout=120):
        """只请求正常STOP并有界等待；超时抛错保留进程，不能以强杀冒充停写完成。"""
        if self.closed is not None:
            # 重复清理保留首次异常事实；只有正常退出才可复用为停写证明。
            if self.closed['exit']!=0:raise ValueError('owned_process_abnormal_exit')
            return dict(self.closed)
        if self.process is None:raise ValueError('owned_process_not_started')
        if not isinstance(timeout,(int,float)) or isinstance(timeout,bool) or not 0<timeout<=120:
            raise ValueError('invalid_shutdown_deadline')
        if self.process.poll() is None:
            actual=psutil.Process(self.process.pid)
            if actual.create_time()!=self.created or actual.cmdline()!=self.command:
                raise ValueError('owned_process_identity_changed')
            # 私有管道由父进程持有，不能通过公开HTTP或用户聊天字段触发停机。
            self.process.stdin.write(b'STOP\n');self.process.stdin.flush()
        try:
            code=self.process.wait(timeout=timeout)
        finally:
            if self.process.poll() is not None and self.process.stdin is not None:self.process.stdin.close()
        self.closed={'pid':self.process.pid,'created':self.created,'exit':code,'forced':False}
        if code!=0:raise ValueError('owned_process_abnormal_exit')
        return dict(self.closed)
