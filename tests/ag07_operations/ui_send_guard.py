"""AG07-08独占进程付费守卫：两SDK四入口共享额度，首次传输错误关闭后续模型发送。

仅用于已冻结UI验收子进程；不改生产路由。日志不含URL、密钥、请求或响应正文。
上层仍须验证业务/语义失败、实际客户端无隐藏重试、运行目录权限和进程单实例。
"""
import json
import os
from pathlib import Path
import re
import threading
import time


class SendGuard:
    """持有唯一轮次日志和共享原子计数；失败额度不返还，关闭后不能重新启用。"""
    def __init__(self, path, hosts, limit, enabled=True):
        """先独占创建日志再安装钩子，旧文件即使为空也拒绝重置额度。"""
        if (type(enabled) is not bool or type(limit) is not int or not 0<=limit<=40 or (limit==0 and enabled) or not isinstance(hosts,set)
                or not hosts or any(not isinstance(h,str) or not re.fullmatch(r'[a-z0-9.-]+',h) for h in hosts)):
            raise ValueError('invalid_send_guard_configuration')
        self.path=Path(path);self.hosts={h:i for i,h in enumerate(sorted(hosts),1)}
        self.limit=limit;self.reserved=0;self.failed=False;self.closed=False
        self.enabled=enabled
        self.lock=threading.Lock();self.replacements=[]
        with self.path.open('x',encoding='utf-8'):pass

    def _write(self,row):
        """锁内落盘安全字段；记录失败即封闭后续发送，不能静默丢失费用证据。"""
        try:
            with self.path.open('a',encoding='utf-8') as target:
                target.write(json.dumps(row,sort_keys=True)+'\n');target.flush();os.fsync(target.fileno())
        except BaseException:
            self.failed=True
            raise

    def reserve(self,request,family):
        """校验实际目标后预约；本机业务不耗模型额度，但仅允许本任务注册端口。"""
        host=request.url.host
        if host=='127.0.0.1' and request.url.port in (18073,18074) and request.url.scheme=='http':
            return None
        with self.lock:
            if host not in self.hosts or request.url.scheme!='https' or request.url.port not in (None,443):
                self.failed=True
                raise ValueError('unregistered_send_destination')
            if self.failed or self.closed:raise RuntimeError('send_guard_closed')
            if not self.enabled:
                self.failed=True
                raise RuntimeError('model_phase_not_enabled')
            if self.reserved>=self.limit:
                self.failed=True
                raise RuntimeError('send_budget_exhausted')
            self.reserved+=1
            row={'ordinal':self.reserved,'endpoint_slot':self.hosts[host],'client_family':family}
            self._write({**row,'status':'reserved'})
            return row

    def finish(self,row,*,status=None,error=False,elapsed_ms=0):
        """记录观察到的HTTP终态；重定向也关闭发送，HTTP成功不代表业务或语义成功。"""
        with self.lock:
            if error or not 200<=status<300:self.failed=True
            self._write({**row,'status':'exception' if error else 'response',
                         'http_status':status,'elapsed_ms':elapsed_ms})

    def snapshot(self):
        """返回可观察发送预约数，不能将其当供应商账单或Token成本。"""
        with self.lock:
            return {'reserved':self.reserved,'limit':self.limit,'failed':self.failed,'closed':self.closed,'enabled':self.enabled}

    def enable(self):
        """全部前置通过后的私有控制动作；只允许单向激活一次；零模型轮不可激活，不能清除失败或额度。"""
        with self.lock:
            if self.limit==0:raise RuntimeError('zero_model_activation_forbidden')
            if self.failed or self.closed:raise RuntimeError('send_guard_closed')
            if self.enabled:raise RuntimeError('model_phase_already_enabled')
            self._write({'status':'enabled'})
            self.enabled=True

    def observe(self,record):
        """消费同进程既有模型跨度终态；HTTP成功后的调用异常也不得继续付费兜底。"""
        if record.get('stage','').startswith('model.') and record.get('status') in ('error','cancelled'):
            with self.lock:
                self.failed=True
                self._write({'status':'model_stage_failed','stage':record['stage']})

    def observe_business_http(self,status):
        """付费旅程中的真实业务HTTP失败封闭下一模型发送；不清预算、不改变业务响应。

        预检时模型尚未激活，允许环境修复后重新冻结；激活后400及以上均首错停止。
        """
        if type(status) is not int or not 100<=status<=599:raise ValueError('invalid_http_status')
        with self.lock:
            if self.enabled and status>=400:
                self.failed=True
                self._write({'status':'business_http_failed','http_status':status})

    def close(self):
        """只还原自己仍拥有的钩子；状态永不恢复为可发送，重复关闭无副作用。"""
        with self.lock:self.closed=True
        for cls,original,wrapper in reversed(self.replacements):
            if cls.send is wrapper:cls.send=original


def install(path,hosts,*,limit=40,enabled=True):
    """安装httpx/httpx2同步与异步入口，返回须在finally关闭的守卫；不进行网络调用。"""
    import httpx
    import httpx2
    import requests
    entries=[(name,lib.Client,False) for name,lib in [('httpx',httpx),('httpx2',httpx2)]]
    entries += [(name,lib.AsyncClient,True) for name,lib in [('httpx',httpx),('httpx2',httpx2)]]
    if any(getattr(cls.send,'_ag07_guard',False) for cls in [item[1] for item in entries]+[requests.Session]):
        raise ValueError('send_guard_already_installed')
    guard=SendGuard(path,hosts,limit,enabled)

    def wrapped(original,family,asynchronous):
        """逐SDK绑定原方法，避免跨库闭包串用；重定向不得隐藏在一次send内部。"""
        def failure(row,start):
            """已有原传输异常时保留原异常，落盘再失败也保持守卫关闭。"""
            try:guard.finish(row,error=True,elapsed_ms=(time.perf_counter()-start)*1000)
            except OSError:pass

        def synchronous(client,request,**kwargs):
            """同步实际发送前扣预算，业务请求原样执行，模型不自动跟随重定向。"""
            row=guard.reserve(request,family)
            if row is None:return original(client,request,**kwargs)
            kwargs['follow_redirects']=False;start=time.perf_counter()
            try:response=original(client,request,**kwargs)
            except BaseException:
                failure(row,start)
                raise
            guard.finish(row,status=response.status_code,elapsed_ms=(time.perf_counter()-start)*1000)
            return response

        async def asynchronous_send(client,request,**kwargs):
            """异步入口与同步共享锁及日志；不跨await持锁，不吞取消或传输异常。"""
            row=guard.reserve(request,family)
            if row is None:return await original(client,request,**kwargs)
            kwargs['follow_redirects']=False;start=time.perf_counter()
            try:response=await original(client,request,**kwargs)
            except BaseException:
                failure(row,start)
                raise
            guard.finish(row,status=response.status_code,elapsed_ms=(time.perf_counter()-start)*1000)
            return response
        result=asynchronous_send if asynchronous else synchronous
        result._ag07_guard=True
        return result

    try:
        for family,cls,asynchronous in entries:
            original=cls.send;replacement=wrapped(original,family,asynchronous)
            cls.send=replacement;guard.replacements.append((cls,original,replacement))
        # 本轮业务使用HTTPX；空记忆索引无需嵌入。非登记SDK意外触发即失败，
        # 不能在计数器之外产生DashScope/遥测流量，也不以模拟嵌入替代真实结果。
        def reject_requests(*args,**kwargs):
            """在requests适配器前阻断未知通道，只作用于本验收子进程。"""
            with guard.lock:guard.failed=True
            raise RuntimeError('unregistered_http_client')
        reject_requests._ag07_guard=True
        original=requests.Session.send;requests.Session.send=reject_requests
        guard.replacements.append((requests.Session,original,reject_requests))
    except BaseException:
        guard.close()
        raise
    return guard
