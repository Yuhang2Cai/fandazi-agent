"""TL-08受控真实进程驱动：记录PID/创建时间/端口归属，精确停止并原环境重启。

只管理当前驱动亲自启动的进程，不按进程名批量结束；依赖psutil核对PID复用及监听者。
环境包含本地凭证，始终留在内存，不写入安全记录或命令行。
"""
from pathlib import Path
import subprocess
import time
import httpx
import psutil


# Spring 就绪必须覆盖 Web 与数据库目录链路，但不能读取会随长期验收累积的全量门店正文。
# 城市目录仍执行真实数据库查询，响应规模只随城市种类变化，适合作为所有夹具的统一探针。
SPRING_READINESS_PATH = '/api/stores/cities'


class OwnedTaskProcess:
    """拥有一个独立Agent/Spring服务；重启仅重载同一源码/配置和数据库，不初始化业务。"""
    def __init__(self,role,args,cwd,env,port,evidence_dir):
        """调用方提供明确命令及环境；日志写独占验收目录，端口被占用即拒绝启动。"""
        self.role=role;self.args=list(args);self.cwd=Path(cwd).resolve();self.env=dict(env)
        self.port=port;self.evidence_dir=Path(evidence_dir);self.process=None;self.starts=[]
        self.evidence_dir.mkdir(parents=True,exist_ok=True)

    def owners(self):
        """只读查询精确监听端口；无法核对权限时抛错，不猜测所属任务。"""
        return {row.pid for row in psutil.net_connections(kind='tcp') if row.status=='LISTEN' and row.laddr.port==self.port}

    def start(self,health_path,headers=None,timeout=90):
        """启动前拒绝未知端口占用；健康探针只有真实服务回应成功才结束等待。"""
        if self.owners():raise RuntimeError('验收端口已有监听者，拒绝覆盖')
        count=len(self.starts)+1
        with (self.evidence_dir/f'{self.role}-{count}-stdout-private.log').open('wb') as out,(self.evidence_dir/f'{self.role}-{count}-stderr-private.log').open('wb') as err:
            self.process=subprocess.Popen(self.args,cwd=self.cwd,env=self.env,stdout=out,stderr=err,
                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        actual=psutil.Process(self.process.pid);self.created=actual.create_time();self.command=actual.cmdline()
        self.starts.append(dict(role=self.role,pid=self.process.pid,created=self.created,port=self.port,source=str(self.cwd)))
        deadline=time.monotonic()+timeout
        with httpx.Client(timeout=2,trust_env=False) as client:
            while time.monotonic()<deadline:
                if self.process.poll() is not None:raise RuntimeError(self.role+'启动进程提前退出')
                try:
                    response=client.get('http://127.0.0.1:'+str(self.port)+health_path,headers=headers)
                    if response.status_code==200 and self.owners()=={self.process.pid}:return self.starts[-1]
                except httpx.HTTPError:pass
                time.sleep(.2)
        raise TimeoutError(self.role+'真实健康检查超时')

    def stop(self):
        """硬中断仅针对当前拥有且创建时间/命令/端口都匹配的进程；不结束其他任务。"""
        if self.process is None or self.process.poll() is not None:return
        actual=psutil.Process(self.process.pid)
        if actual.create_time()!=self.created or actual.cmdline()!=self.command:raise RuntimeError('PID身份变化，拒绝终止')
        owners=self.owners()
        if owners and owners!={self.process.pid}:raise RuntimeError('端口归属变化，拒绝终止')
        actual.kill();self.process.wait(timeout=15)
        deadline=time.monotonic()+5
        while self.owners() and time.monotonic()<deadline:time.sleep(.05)
        if self.owners():raise RuntimeError('终止后端口未释放')

    def restart(self,health_path,headers=None):
        """使用同一参数与内存环境重启；调用方不能在恢复阶段偷偷换源码/配置。"""
        self.stop();return self.start(health_path,headers)
