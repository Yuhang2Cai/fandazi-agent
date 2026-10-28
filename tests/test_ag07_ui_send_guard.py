"""08付费保护的离线验证：真实HTTPX客户端只接MockTransport，不访问模型或数据库。"""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

import httpx
import httpx2
import pytest

from tests.ag07_operations import ui_send_guard


def install(path, **kwargs):
    """先断言实际安装接口存在，接口失败不冒称任何真实发送验收。"""
    factory = getattr(ui_send_guard, 'install', None)
    assert callable(factory), '必须实现共享发送守卫接口'
    return factory(path, {'model.example.invalid'}, **kwargs)


def test_two_sdk_families_share_limit_and_local_business_is_not_paid(tmp_path):
    """同步httpx与异步httpx2共用额度，本机已登记业务不计付费；第三次不得进入传输。"""
    calls=[]
    guard=install(tmp_path/'sends.jsonl',limit=2)
    try:
        with httpx.Client(transport=httpx.MockTransport(lambda r:(calls.append('httpx') or httpx.Response(200)))) as client:
            client.get('http://127.0.0.1:18073/health')
            client.get('https://model.example.invalid/a')
            async def other():
                """另一SDK族走异步发送，共享同一计数和日志，不创建真实网络。"""
                async with httpx2.AsyncClient(transport=httpx2.MockTransport(lambda r:(calls.append('httpx2') or httpx2.Response(200)))) as second:
                    await second.get('https://model.example.invalid/b')
            asyncio.run(other())
            with pytest.raises(RuntimeError,match='send_budget_exhausted'):
                client.get('https://model.example.invalid/c')
        assert calls==['httpx','httpx','httpx2'] and guard.snapshot()['reserved']==2
        records=[json.loads(s) for s in (tmp_path/'sends.jsonl').read_text().splitlines()]
        assert [r['ordinal'] for r in records if r['status']=='reserved']==[1,2]
    finally:guard.close()


@pytest.mark.parametrize('mode',['exception','http_error'])
def test_first_transport_error_blocks_cross_sdk_fallback(tmp_path,mode):
    """首个HTTP错误或底层异常关闭下一次发送，不能让上层兜底再次产生费用。"""
    calls=[];guard=install(tmp_path/'sends.jsonl')
    def fail(request):
        """构造真实客户端错误；异常对象原样传播，不把失败替换成模型答案。"""
        calls.append(1)
        if mode=='exception':raise httpx.ConnectError('synthetic',request=request)
        return httpx.Response(429)
    try:
        with httpx.Client(transport=httpx.MockTransport(fail)) as client:
            if mode=='exception':
                with pytest.raises(httpx.ConnectError):client.get('https://model.example.invalid/a')
            else:assert client.get('https://model.example.invalid/a').status_code==429
        with httpx2.Client(transport=httpx2.MockTransport(lambda r:(calls.append(2) or httpx2.Response(200)))) as other:
            with pytest.raises(RuntimeError,match='send_guard_closed'):other.get('https://model.example.invalid/a')
        assert calls==[1] and guard.snapshot()['failed']
    finally:guard.close()


def test_existing_journal_prevents_process_budget_reset(tmp_path):
    """不接受已有轮次文件，包含空文件；进程重启不得把40额度重置。"""
    path=tmp_path/'sends.jsonl';path.write_text('')
    original=httpx.Client.send
    with pytest.raises(FileExistsError):install(path)
    assert httpx.Client.send is original


@pytest.mark.parametrize('url',['https://other.example.invalid/a','http://127.0.0.1:3306/','http://model.example.invalid/a'])
def test_unknown_destination_never_enters_transport(tmp_path,url):
    """未登记远程目标、其他任务端口和不加密模型地址都在发送前失败。"""
    calls=[];guard=install(tmp_path/'sends.jsonl')
    try:
        with httpx.Client(transport=httpx.MockTransport(lambda r:(calls.append(1) or httpx.Response(200)))) as client:
            with pytest.raises(ValueError,match='unregistered_send_destination'):client.get(url)
        assert not calls and guard.snapshot()['reserved']==0
    finally:guard.close()


def test_journal_failure_blocks_send_before_transport(tmp_path,monkeypatch):
    """预约证据无法落盘时不能继续发送；不吞日志错误造成实际费用不可计数。"""
    path=tmp_path/'sends.jsonl';guard=install(path);calls=[];original=Path.open
    def denied(self,*args,**kwargs):
        """只拒绝本测试发送日志的追加，不修改客户端本体或其他任务文件。"""
        if self==path and args and args[0]=='a':raise OSError('synthetic journal failure')
        return original(self,*args,**kwargs)
    try:
        monkeypatch.setattr(Path,'open',denied)
        with httpx.Client(transport=httpx.MockTransport(lambda r:(calls.append(1) or httpx.Response(200)))) as client:
            with pytest.raises(OSError):client.get('https://model.example.invalid/a')
        assert not calls and guard.snapshot()['failed']
    finally:guard.close()


def test_redirect_is_not_followed_and_closes_next_send(tmp_path):
    """即使客户端默认跟随重定向，也不允许单次send内部隐藏第二次模型请求。"""
    calls=[];guard=install(tmp_path/'sends.jsonl')
    try:
        with httpx.Client(follow_redirects=True,transport=httpx.MockTransport(lambda r:(calls.append(1) or httpx.Response(302,headers={'location':'/next'})))) as client:
            assert client.get('https://model.example.invalid/a').status_code==302
            with pytest.raises(RuntimeError,match='send_guard_closed'):client.get('https://model.example.invalid/a')
        assert calls==[1]
    finally:guard.close()


@pytest.mark.parametrize('library',[httpx,httpx2],ids=['httpx','httpx2'])
@pytest.mark.parametrize('asynchronous',[False,True],ids=['sync','async'])
def test_each_installed_sdk_entry_is_counted_and_restored(tmp_path,library,asynchronous):
    """四入口均实际调用客户端，且finally还原原函数；未覆盖某SDK不能进入在线阶段。"""
    cls=library.AsyncClient if asynchronous else library.Client
    original=cls.send;guard=install(tmp_path/'sends.jsonl');calls=[]
    def response(request):
        """仅本机MockTransport计数，返回的真实Response不被守卫重新构造。"""
        calls.append(request);return library.Response(200)
    try:
        if asynchronous:
            async def run():
                """按该SDK真实异步生命周期关闭客户端。"""
                async with cls(transport=library.MockTransport(response)) as client:
                    assert (await client.get('https://model.example.invalid/a')).status_code==200
            asyncio.run(run())
        else:
            with cls(transport=library.MockTransport(response)) as client:
                assert client.get('https://model.example.invalid/a').status_code==200
        assert guard.snapshot()['reserved']==1 and len(calls)==1
    finally:guard.close()
    assert cls.send is original


def test_concurrent_reservations_never_exceed_shared_limit(tmp_path):
    """十二个本地预约竞争三额度，只有前三个成功；不发送网络、不扩真实旅程并发。"""
    guard=install(tmp_path/'sends.jsonl',limit=3)
    def reserve(_):
        """超限或封闭是唯一允许的竞争失败，其余异常必须使测试失败。"""
        try:return guard.reserve(httpx.Request('POST','https://model.example.invalid/a'),'httpx')['ordinal']
        except RuntimeError:return None
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(reserve,range(12)))
        assert sorted(x for x in results if x is not None)==[1,2,3]
        assert guard.snapshot()['reserved']==3
    finally:guard.close()


def test_preflight_stays_unarmed_and_activation_is_one_way(tmp_path):
    """前置阶段不能隐式消费模型额度；明确激活只能一次，失败后不能重新开闸。"""
    guard=install(tmp_path/'sends.jsonl',enabled=False)
    request=httpx.Request('POST','https://model.example.invalid/a')
    try:
        assert guard.snapshot()['enabled'] is False
        with pytest.raises(RuntimeError,match='model_phase_not_enabled'):guard.reserve(request,'httpx')
        assert guard.snapshot()['reserved']==0
        # 违规尝试已经是前置失败，不能随后激活掩盖它。
        with pytest.raises(RuntimeError,match='send_guard_closed'):guard.enable()
    finally:guard.close()
    second=install(tmp_path/'other.jsonl',enabled=False)
    try:
        second.enable()
        with pytest.raises(RuntimeError,match='model_phase_already_enabled'):second.enable()
        assert second.reserve(request,'httpx')['ordinal']==1
    finally:second.close()


def test_non_httpx_transport_is_blocked_before_adapter(tmp_path,monkeypatch):
    """未纳入预算的requests通道不得绕过；嵌入意外触发时在网络之前停止。"""
    import requests
    calls=[]
    def unexpected_send(*args,**kwargs):
        """模拟适配器返回完整成功响应，使失败仅表示守卫漏拦，绝不接触网络。"""
        calls.append(1);response=requests.Response();response.status_code=200
        response._content=b'{}';return response
    monkeypatch.setattr(requests.adapters.HTTPAdapter,'send',unexpected_send)
    original=requests.Session.send;guard=install(tmp_path/'sends.jsonl')
    try:
        with requests.Session() as client:
            with pytest.raises(RuntimeError,match='unregistered_http_client'):
                client.get('https://model.example.invalid/embedding')
        assert calls==[] and guard.snapshot()['failed'] and guard.snapshot()['reserved']==0
    finally:guard.close()
    assert requests.Session.send is original


def test_model_span_failure_closes_before_fallback(tmp_path):
    """HTTP成功后的模型解析异常仍封闭后续调用；普通记录不被改写或丢弃。"""
    guard=install(tmp_path/'sends.jsonl')
    try:
        guard.observe({'stage':'snapshot.db','status':'ok'})
        assert not guard.snapshot()['failed']
        guard.observe({'stage':'model.task','status':'error'})
        with pytest.raises(RuntimeError,match='send_guard_closed'):
            guard.reserve(httpx.Request('POST','https://model.example.invalid/a'),'httpx')
        assert guard.snapshot()['reserved']==0
    finally:guard.close()
