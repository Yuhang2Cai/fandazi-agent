"""AG06固定资源长运行：10轮×65次本机合成模型HTTP，混合背压、过载及取消。

只监听/连接回环TCP，不读取模型凭据或连接远程模型。原传输/调度/事件通道是被测实现；
固定替身仅给机械响应，不冒称模型质量、真实业务或正式端到端性能通过。
"""
from __future__ import annotations

import asyncio
import gc
import hashlib
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from importlib.metadata import version
import json
import math
import os
import platform
from pathlib import Path
import socket
import threading
import time

import psutil

from service.contracts import Contracts
from service.providers import TaskModelTransport
from service.readonly_scheduler import ReadonlyRejected
from service.runtime_resources import RuntimeResources
from service.streaming import EventChannel,EventStream
from tests.test_spring_tool_client import run_request


def source_identity(root=None):
    """在调用前冻结实际相关源码、配置、完整标准和依赖；只含摘要/版本，不采集.env或凭据。"""
    root=Path(root) if root is not None else Path(__file__).resolve().parents[2]
    paths=('service/providers.py','service/runtime_resources.py','config/runtime_resources.yaml',
        'service/readonly_scheduler.py','service/streaming.py','tests/ag06_performance/resource_stress.py',
        'tests/test_ag06_stream_backpressure.py','docs/superpowers/specs/2026-10-23-ag06-latency-resource-design.md',
        'tests/fixtures/ag06-latency-resources/r1-implementation-frozen.md')
    return {'files':{relative:hashlib.sha256((root/relative).read_bytes()).hexdigest() for relative in paths},
        'python':platform.python_version(),'dependencies':{name:version(name) for name in ('httpx','httpcore','anyio','psutil','pytest')},
        'network':'loopback_tcp_no_model_proxy','rounds':10,'model_calls_per_round':65,
        'machine_sha256':hashlib.sha256(str(platform.uname()).encode()).hexdigest()}


class LocalResourceServer:
    """本任务独占HTTP/1.1服务，统计真实连接/唯一调用，以线程屏障固定16路实际网络在途。"""
    def __init__(self):
        """端口0由系统分配；状态只含整数/集合/闸门，不保存请求头、用户正文或密钥。"""
        self.lock=threading.Lock();self.full=threading.Event();self.release=threading.Event()
        self.models=set();self.model_requests=0;self.read_requests=0;self.active_reads=0;self.peak_reads=0
        self.model_connections=set();self.connections=0;self.peak_connections=0;self.gate_timeouts=0
        self.sockets=set();self.forced_socket_closures=0;self._closed=False
        owner=self
        class Server(ThreadingHTTPServer):
            """积压128避免操作系统默认5个监听排队改变限额金标；仅本机合成网络。"""
            # 驱动关闭也要join自己的处理线程，不能让daemon线程在最终资源采样之后才退出。
            daemon_threads=False
            request_queue_size=128
            def get_request(self):
                """实际accept后登记本服务socket，失败清理只关闭明确归本任务所有的连接。"""
                request,address=super().get_request()
                with owner.lock:owner.sockets.add(request)
                return request,address
            def close_request(self,request):
                """完成真实OS关闭后再移除，不能用handler结束的较早时刻冒充连接已释放。"""
                try:super().close_request(request)
                finally:
                    with owner.lock:owner.sockets.discard(request)
            def handle_error(self,request,address):
                """取消读会关闭TCP，禁止基础HTTP服务打印无关连接栈或请求信息。"""
                return
        class Handler(BaseHTTPRequestHandler):
            """连接保活并显式长度；关闭/取消只停止传输，不生成替代成功业务响应。"""
            protocol_version='HTTP/1.1'
            def setup(self):
                """观察真实已接受socket数，不能用客户端对象数假定连接回收。"""
                super().setup();self.connection.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
                with owner.lock:
                    owner.connections+=1;owner.peak_connections=max(owner.peak_connections,owner.connections)
            def finish(self):
                """客户端取消/代际关闭均须让真实socket处理线程离开，计数在finally归还。"""
                try:super().finish()
                except OSError:pass
                finally:
                    with owner.lock:owner.connections-=1
            def reply(self,value):
                """固定合成JSON，不转发请求体或认证；断线不再次尝试发送。"""
                encoded=json.dumps(value).encode()
                try:
                    self.send_response(200);self.send_header('Content-Length',str(len(encoded)));self.end_headers();self.wfile.write(encoded)
                except OSError:pass
            def do_POST(self):
                """只计一次本机合成任务调用，重复索引作为明确失败信号保留在计数差异中。"""
                value=json.loads(self.rfile.read(int(self.headers.get('Content-Length','0'))))
                assert self.path=='/v1/chat/completions' and type(value['index']) is int
                with owner.lock:
                    owner.model_requests+=1;owner.models.add(value['index']);owner.model_connections.add(self.client_address[1])
                self.reply({'ok':True,'index':value['index']})
            def do_GET(self):
                """16路读到达后由驱动取消/释放；屏障超时是失败，不能用睡眠猜网络重叠。"""
                assert self.path.startswith('/hold/')
                with owner.lock:
                    owner.read_requests+=1;owner.active_reads+=1;owner.peak_reads=max(owner.peak_reads,owner.active_reads)
                    if owner.active_reads==16:owner.full.set()
                try:
                    if not owner.release.wait(5):
                        with owner.lock:owner.gate_timeouts+=1
                    self.reply({'ok':True})
                finally:
                    with owner.lock:owner.active_reads-=1
            def log_message(self,*args):
                """不记录HTTP访问日志，响应与请求内容无需成为长运行证据。"""
                return
        self.server=Server(('127.0.0.1',0),Handler)
        self.thread=threading.Thread(target=lambda:self.server.serve_forever(poll_interval=.01),daemon=True)

    @property
    def url(self):
        """仅返回本任务动态回环地址，调用方不能把真实模型地址传给本长运行。"""
        return 'http://127.0.0.1:'+str(self.server.server_port)

    def start(self):
        """启动独占服务，完成后必须由close释放本线程与监听。"""
        self.thread.start();return self

    def close(self):
        """异常也先释放本任务闸门再关监听，不终止其他进程或服务。"""
        if self._closed:return
        self._closed=True;self.release.set();self.server.shutdown()
        # 正常产品资源已经关闭时此集合应为空；失败时仍须释放驱动自己的保活连接以免污染后续组。
        with self.lock:sockets=tuple(self.sockets)
        self.forced_socket_closures=len(sockets)
        for connection in sockets:
            try:connection.shutdown(socket.SHUT_RDWR)
            except OSError:pass
            # socket.makefile的读写引用会延后普通close，Windows阻塞read可能继续等保活超时。
            # 只有失败兜底才转移并关闭本服务已登记FD；正常profile必须证明未使用这个兜底。
            descriptor=connection.detach()
            if descriptor>=0:socket.close(descriptor)
        self.server.server_close();self.thread.join(timeout=2)
        assert not self.thread.is_alive(),'合成本机HTTP服务线程未退出'


async def _until(predicate,timeout=1):
    """依据真实计数/屏障有界等候，轮询只是让出事件循环，不用固定sleep判定已完成。"""
    deadline=time.perf_counter()+timeout
    while not predicate():
        assert time.perf_counter()<deadline,'真实资源没有在1秒内收束'
        await asyncio.sleep(.001)


def _resources():
    """采样本进程实际RSS/线程/句柄/CPU；Windows CPU分辨率较粗，原值不填伪精度。"""
    process=psutil.Process();cpu=process.cpu_times()
    return {'rss_bytes':process.memory_info().rss,'threads':process.num_threads(),
        'handles':process.num_handles() if hasattr(process,'num_handles') else process.num_fds(),
        'cpu_seconds':cpu.user+cpu.system,'available_memory_bytes':psutil.virtual_memory().available}


async def _rounds(server,report,save):
    """固定10轮，各65次真实本机模型HTTP、16在途/64排队/1拒绝、慢流及满队列断线。"""
    owner=RuntimeResources(server.url);scheduler=owner.readonly
    model=owner.own('synthetic_task_model',TaskModelTransport())
    assert (scheduler.per_run_limit,scheduler.global_limit,scheduler.max_waiters,scheduler.queue_timeout)==(3,16,64,5)
    try:
        for round_index in range(10):
            # 模型传输只收合成索引，每65次至少跨两次32请求换代；不消耗真实模型调用。
            for index in range(round_index*65,(round_index+1)*65):
                value=await model.response({'index':index},server.url+'/v1','synthetic-only')
                assert value=={'ok':True,'index':index}
            assert model._active==0 and model.retired_idle_clients==0 and not model._retired
            assert len(server.models)==server.model_requests==(round_index+1)*65
            assert len(server.model_connections)==math.ceil(server.model_requests/32)

            # 固定默认限额：每run最多3，服务16在途，64个额外等候不得发网络，第81个明确拒绝。
            server.full.clear();server.release.clear()
            async def network():
                """只含实际本机HTTP，不在网络许可内等待事件队列或数据库。"""
                response=await owner.business.get('/hold/'+str(round_index));response.raise_for_status();return response.json()
            active=[asyncio.create_task(scheduler.run((round_index,index//3),network)) for index in range(16)]
            queued=[]
            try:
                await _until(server.full.is_set)
                queued=[asyncio.create_task(scheduler.run((round_index,0),network)) for _ in range(64)]
                await asyncio.sleep(0)
                assert scheduler.stats['active']==16 and scheduler.stats['waiting']==64
                try:await scheduler.run((round_index,'overflow'),network)
                except ReadonlyRejected as error:assert error.reason=='queue_full'
                else:raise AssertionError('第81项读取没有按队满拒绝')
                cancelled_at=time.perf_counter()
                for task in [*queued,*active[:8]]:task.cancel()
                results=await asyncio.wait_for(asyncio.gather(*queued,*active[:8],return_exceptions=True),1)
                assert all(isinstance(result,asyncio.CancelledError) for result in results)
                cancel_ms=(time.perf_counter()-cancelled_at)*1000
                server.release.set();assert await asyncio.gather(*active[8:])==[{'ok':True}]*8
            finally:
                server.release.set()
                for task in [*queued,*active]:
                    if not task.done():task.cancel()
                await asyncio.gather(*queued,*active,return_exceptions=True)
            await _until(lambda:server.active_reads==0)
            assert scheduler.stats['active']==scheduler.stats['waiting']==scheduler.stats['active_runs']==0
            assert scheduler.stats['peak_active']==16 and scheduler.stats['peak_per_run']==3
            assert server.read_requests==(round_index+1)*16 and server.gate_timeouts==0

            # 默认64先填满再逐条慢读；终态完整，之后容量1断线不得留下生产者或队列等待。
            channel=EventChannel();stream=EventStream(run_request('stress-'+str(round_index)),Contracts(),channel)
            async def produce():
                """当前连接仅生成合成公开文本；完成与排队彻底分离。"""
                try:
                    for index in range(65):await stream.emit('text_delta',{'delta':str(index)})
                    await stream.emit('run_completed',{'message':'合成长运行完成'},'succeeded')
                finally:channel.finish()
            producer=asyncio.create_task(produce());await asyncio.sleep(0);assert channel.qsize()==64
            rows=[]
            async for raw in channel.events():rows.append(json.loads(raw));await asyncio.sleep(.001)
            await producer
            assert [row['sequence'] for row in rows]==list(range(66)) and rows[-1]['eventType']=='run_completed'
            small=EventChannel(1)
            async def blocked():
                """第二条必然等待，取消finally不能依赖余量发送结束哨兵。"""
                try:await small.put(b'first');await small.put(b'second')
                finally:small.finish()
            blocked_task=asyncio.create_task(blocked());await asyncio.sleep(0)
            small.abort();blocked_task.cancel();cancelled=await asyncio.wait_for(asyncio.gather(blocked_task,return_exceptions=True),1)
            assert isinstance(cancelled[0],asyncio.CancelledError) and small.qsize()==small.stats['put_waiters']==0
            assert channel.stats['peak']==64 and channel.qsize()==0
            # 观测集合中的任务均已结束；本服务在独立线程，不占asyncio任务数。
            assert len(asyncio.all_tasks())==1,'结束后仍有自有异步任务残留'
            gc.collect()
            report['rounds'].append({'round':round_index+1,'model_requests':server.model_requests,'model_generations':len(server.model_connections),
                'read_requests':server.read_requests,'expected_queue_full':1,'cancelled_waiters':64,'cancelled_active_reads':8,
                'read_cancel_ms':cancel_ms,'read_stats':scheduler.stats,'event_stats':channel.stats,
                'pending_owned_tasks':0,'retired_idle_clients':model.retired_idle_clients,'resources':_resources()})
            save()
    finally:
        server.release.set();await owner.aclose()
        await _until(lambda:server.connections==0 and not server.sockets)
    report['final']={'model_requests':server.model_requests,'unique_model_requests':len(server.models),
        'model_generations':len(server.model_connections),'read_requests':server.read_requests,'peak_read_network':server.peak_reads,
        'open_connections':server.connections,'peak_connections':server.peak_connections,'pending_owned_tasks':len(asyncio.all_tasks())-1,
        'retired_idle_clients':model.retired_idle_clients,'read_waiters':scheduler.stats['waiting'],'resources':_resources()}
    assert report['final']['model_requests']==report['final']['unique_model_requests']==650
    assert report['final']['read_requests']==160 and report['final']['open_connections']==report['final']['pending_owned_tasks']==0
    # 当前固定工位只有16个读及串行模型；观测总连接也不超过32，不能靠客户端对象数掩盖空代际泄漏。
    assert server.peak_connections<=32


def run_stress(output):
    """排他运行固定输入并持续保存首个失败；返回完整报告，不因期望拒绝把正式性能写通过。"""
    if os.getenv('MODEL_HTTP_PROXY'):raise ValueError('本机合成压力测试必须清除模型代理')
    path=Path(output);path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x',encoding='utf-8') as target:json.dump({'status':'reserved'},target)
    identity=source_identity()
    report={'status':'running','mode':'fixed_local_synthetic_resources','formal_performance':False,'source_identity':identity,
        'expected_rounds':10,'expected_model_requests':650,'real_remote_model_requests':0,'before':_resources(),'rounds':[]}
    def save():
        """逐轮保存安全资源观测，异常时保留已有分母/失败，不覆盖其他轮次文件。"""
        path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    server=LocalResourceServer().start()
    try:
        # 首条调用前就把身份写入报告，结束再核字节；动态进度不修改完整规格或冻结计划副本。
        save();asyncio.run(_rounds(server,report,save))
        assert source_identity()==identity,'长运行期间输入身份漂移'
        server.close()
        workers=getattr(server.server,'_threads',[])
        report['driver_cleanup']={'forced_socket_closures':server.forced_socket_closures,
            'owned_threads_alive':int(server.thread.is_alive())+sum(thread.is_alive() for thread in workers) if isinstance(workers,list) else int(server.thread.is_alive())}
        assert report['driver_cleanup']=={'forced_socket_closures':0,'owned_threads_alive':0},'资源未由被测owner关闭，驱动清理不能代替通过'
        report['status']='passed'
    except BaseException as error:report['status']='failed';report['failure_type']=type(error).__name__;raise
    finally:
        server.close()
        workers=getattr(server.server,'_threads',[])
        report['driver_cleanup']={'forced_socket_closures':server.forced_socket_closures,
            'owned_threads_alive':int(server.thread.is_alive())+sum(thread.is_alive() for thread in workers) if isinstance(workers,list) else int(server.thread.is_alive())}
        report['after_server_close']=_resources();save()
    return report
