"""AG03验收转发契约回归：上游逐跳保活声明不得冒充测试代理自身的连接能力。"""
import importlib
import importlib.util

def implementation():
    """缺失实现必须触发指定红测断言，不能把导入或环境错误当作预期失败。"""
    assert importlib.util.find_spec('tests.task_ui_proxy_headers'), '尚未实现逐跳响应头过滤'
    return importlib.import_module('tests.task_ui_proxy_headers')

def test_response_never_forwards_upstream_connection_lifetime():
    """源服务声明60秒不能经由默认5秒代理转给客户端；解压后的正文长度也须重新计算。"""
    module=implementation()
    headers={'Connection':'keep-alive, X-Transport','Keep-Alive':'timeout=60','X-Transport':'合成逐跳值',
        'Content-Length':'1','Content-Encoding':'gzip','Transfer-Encoding':'chunked','Content-Type':'application/json','ETag':'synthetic-etag','Cache-Control':'no-store'}
    result=module.forward_headers(headers,request=False)
    assert result=={'Content-Type':'application/json','ETag':'synthetic-etag','Cache-Control':'no-store'}

def test_request_preserves_end_to_end_identity_and_strips_hop_credentials():
    """只删除代理逐跳字段，不能误删本人端到端认证或正文类型并改变真实业务调用。"""
    module=implementation()
    headers={'Host':'synthetic.invalid','Connection':'Upgrade, X-Internal','Upgrade':'websocket','X-Internal':'合成逐跳值',
        'Proxy-Authorization':'合成代理身份','Authorization':'合成用户身份','Content-Type':'application/json','X-Trace-Id':'synthetic-trace'}
    assert module.forward_headers(headers,request=True)=={'Authorization':'合成用户身份','Content-Type':'application/json','X-Trace-Id':'synthetic-trace'}
