"""响应前断连的同步线程网络反例：使用真实本机TCP，不把协程结束当作线程已回收。

合成端点只验证取消与连接归属，不能代替真实模型、工具及正式质量验收。
"""
import asyncio
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import httpx2
import jwt
import pytest


@pytest.mark.parametrize('library',[httpx,httpx2])
@pytest.mark.parametrize('proxy',[False,True])
def test_disconnect_interrupts_only_its_active_sync_socket(library,proxy):
    """一个请求断开时，其同步读必须及时结束；共享客户端另一请求仍取得完整响应。"""
    from service.request_deadline import RequestDeadlineMiddleware,current_deadline
    from service.sync_deadline import protect_sync_client
    received=threading.Event();done=threading.Event();results={}

    class Handler(BaseHTTPRequestHandler):
        """故障请求在响应头前等待一秒，正常请求独立返回，不模拟任何模型答案。"""
        def do_GET(self):
            """记录故障连接已经抵达服务器，避免在尚未创建套接字时误判取消成功。"""
            if self.path.endswith('/blocked'):received.set();time.sleep(1)
            else:time.sleep(.15)
            try:
                self.send_response(200);self.send_header('Content-Length','2');self.end_headers()
                self.wfile.write(b'ok')
            except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
        def log_message(self,*args):
            """不输出本机合成请求细节，测试结果仅保留断言。"""

    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
    url='http://127.0.0.1:'+str(server.server_port)
    client=protect_sync_client(library.Client(trust_env=False,timeout=3,proxy=url if proxy else None))
    if proxy:url='http://synthetic.invalid'
    async def scenario():
        incoming=asyncio.Queue();await incoming.put({'type':'http.request','body':b'{}','more_body':False})
        def blocking():
            """记录真正同步线程的finally，而非asyncio包装任务的取消状态。"""
            results['deadline']=current_deadline()
            try:results['blocked_response']=client.get(url+'/blocked').status_code
            except Exception as error:results['error']=type(error).__name__
            finally:done.set()
        async def app(scope,receive,send):
            """复制请求期限到工作线程，路径与真实同步分类使用to_thread一致。"""
            await receive();await asyncio.to_thread(blocking)
        async def send(message):raise AssertionError('断连后不应发送任何响应')
        token=jwt.encode({'sub':'synthetic','exp':int(time.time())+30},'synthetic-disconnect-test-key-0123456789',algorithm='HS256')
        scope={'type':'http','method':'POST','path':'/internal/v2/agent/task-inputs/interpret',
            'headers':[(b'authorization',('Bearer '+token).encode())]}
        task=asyncio.create_task(RequestDeadlineMiddleware(app,secret='synthetic-disconnect-test-key-0123456789',seconds=3)(scope,incoming.get,send))
        assert await asyncio.to_thread(received.wait,2)
        healthy=asyncio.create_task(asyncio.to_thread(client.get,url+'/healthy'))
        await incoming.put({'type':'http.disconnect'});await task
        results['cancelled']=results['deadline']._cancelled.is_set()
        released=await asyncio.to_thread(done.wait,.3)
        response=await healthy
        assert response.status_code==200 and response.text=='ok','取消不能关闭共享池或另一请求的连接'
        assert released and 'blocked_response' not in results,f'协程已取消但同步网络线程仍然占用：{results}'
        # 被中断的连接不可回到池里假装可用；后续新请求仍能正常发送且没有自动重试故障请求。
        assert (await asyncio.to_thread(client.get,url+'/after')).text=='ok'
    try:asyncio.run(scenario())
    finally:
        done.wait(4);client.close();server.shutdown();server.server_close();worker.join(2)
