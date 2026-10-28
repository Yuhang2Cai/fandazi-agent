"""AG07有限真实工具传输采集，仅测试子进程启用；保留实际参数/回执，不记录鉴权头。

身份取受信父进程已核合成会话；每次调用记录先写盘再发送，失败不重试，结果原样返回。
仅拦本任务Spring工具端点，32工具/512KiB单正文/16MiB总日志是证据保护上限。
"""
import hashlib,json,os,threading
from pathlib import Path


def redact(value):
    """递归将协议凭证替换为摘要以便关联，不保存可执行token；不改原请求对象。"""
    if isinstance(value,dict):
        return {k:({'redacted_sha256':hashlib.sha256(str(v).encode()).hexdigest()} if any(s in k.lower() for s in ('token','secret','password','authorization')) else redact(v)) for k,v in value.items()}
    if isinstance(value,list):return [redact(v) for v in value]
    return value


class ToolCapture:
    """只拥有本进程的一层HTTPX采集钩子，关闭时核指针归属；不打开额外连接。"""
    def __init__(self,path,scope_provider,max_calls=32,failure=lambda:None,forbid_domain_writes=False):
        """独占证据文件；scope_provider每次返回真实已绑定范围，空范围禁止发送；forbid_domain_writes用于已建单后无确认续验。"""
        self.path=Path(path);self.scope_provider=scope_provider;self.max_calls=max_calls;self.failure=failure
        self.forbid_domain_writes=forbid_domain_writes
        self.count=0;self.bytes=0;self.lock=threading.Lock();self.previous=None;self.wrapper=None
        with self.path.open('x',encoding='utf-8'):pass

    def write(self,row):
        """同线程成对落盘；写盘失败向上传播，不能用日志成功外观掩盖缺失来源。"""
        data=(json.dumps(redact(row),ensure_ascii=True,separators=(',',':'))+'\n').encode()
        with self.lock:
            if self.bytes+len(data)>16*1024*1024:raise ValueError('capture_total_bytes')
            with self.path.open('ab') as out:out.write(data);out.flush();os.fsync(out.fileno())
            self.bytes+=len(data)

    def request(self,request):
        """先检查真实URL/正文/范围/配额，拒绝非本任务工具请求，不读取请求头。"""
        if len(request.content)>512*1024:raise ValueError('capture_body_budget')
        body=json.loads(request.content);scope=self.scope_provider();fence=body.get('taskFence',{})
        if (not isinstance(scope,dict) or set(scope)!={'userId','sessionId','conversationEpoch'}
            or str(body.get('userId'))!=str(scope['userId']) or body.get('sessionId')!=scope['sessionId']
            or any(str(fence.get('scope',{}).get(k))!=str(v) for k,v in scope.items())
            or any(not body.get(k) for k in ('runId','idempotencyKey'))
            or any(fence.get(k) is None for k in ('conversationTaskId','turnId','executionGeneration'))):
            raise ValueError('capture_scope')
        # 已建单续验没有领域写许可；必须在发送和计数之前拒绝，不能依赖事后查库补救。
        if self.forbid_domain_writes and request.url.path.rsplit('/',1)[1] in {'create_group_buy_order','pay_mock_order','request_refund','submit_complaint'}:
            raise ValueError('post_order_domain_write_forbidden')
        with self.lock:
            if self.count>=self.max_calls:raise ValueError('capture_call_budget')
            self.count+=1;call=self.count
        self.write({'call_id':call,'phase':'request','tool':request.url.path.rsplit('/',1)[1],'request':body})
        return call

    def install(self):
        """采集实际AsyncClient.send；工具生产端只用该入口，其他请求不保存。"""
        import httpx
        if self.previous is not None:raise ValueError('capture_already_installed')
        previous=httpx.AsyncClient.send;owner=self
        async def captured(client,request,**kwargs):
            """原调用一次且不改参数；响应错误/业务失败由上层首错守卫处理。"""
            target=request.url.host=='127.0.0.1' and request.url.port==18073 and request.url.path.startswith('/internal/v2/tools/')
            if not target:return await previous(client,request,**kwargs)
            call=None
            try:
                call=owner.request(request)
                response=await previous(client,request,**kwargs)
                if len(response.content)>512*1024:raise ValueError('capture_response_budget')
                body=response.json()
                owner.write({'call_id':call,'phase':'response','http_status':response.status_code,'response':body})
                if response.status_code>=400 or not isinstance(body,dict) or body.get('ok') is not True:owner.failure()
                return response
            except BaseException as error:
                owner.failure()
                owner.write({'call_id':call,'phase':'error','error_type':type(error).__name__});raise
        self.previous=previous;self.wrapper=captured;httpx.AsyncClient.send=captured

    def close(self):
        """仅还原本层仍拥有的方法，不覆盖别人的新钩子或重复释放共享客户端。"""
        import httpx
        if self.previous is not None and httpx.AsyncClient.send is self.wrapper:httpx.AsyncClient.send=self.previous
