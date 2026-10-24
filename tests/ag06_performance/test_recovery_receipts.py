"""恢复原键回执绑定：202、GET与原POST身份/目标/三版本必须逐项相符。"""
import importlib
import importlib.util
import json
import httpx
import pytest


def api():
    """指定缺功能断言用于建立有效红测，真实JVM调用由组合验收验证。"""
    name='tests.ag06_performance.recovery_receipts'
    assert importlib.util.find_spec(name) is not None,'缺少恢复POST与原键GET逐项绑定'
    return importlib.import_module(name)


def request_and_receipt():
    """手工原始协议，不通过被测构造器计算预期，防错误字段名随实现一起变化。"""
    request={'schemaVersion':'2.3','requestId':'r1','goalIds':['g1'],'action':'retry_reads',
        'expectedGoalRevision':1,'expectedPlanRevision':2,'expectedEffectVersion':0}
    receipt={'schemaVersion':'2.3','requestId':'r1','goalIds':['g1'],'action':'retry_reads','state':'accepted',
        'goalRevision':1,'planRevision':2,'effectVersion':0,'allowedActions':['retry_reads']}
    return request,receipt


def test_http_post_and_original_get_are_bound_without_recording_headers():
    """真实HTTPX请求/响应回调只存协议锚点，Authorization不会进入可共享证明。"""
    module=api();journal=module.RecoveryReceiptJournal();request,body=request_and_receipt()
    base='http://127.0.0.1:8117/api/agent/sessions/s1/tasks/t1/goal-recoveries'
    def handler(incoming):
        """只用于仪器协议测试，不作为业务或数据库成功证据。"""
        return httpx.Response(202 if incoming.method=='POST' else 200,json=body)
    with httpx.Client(transport=httpx.MockTransport(handler),event_hooks={'request':[journal.request],'response':[journal.response]}) as client:
        client.post(base,json=request,headers={'Authorization':'Bearer synthetic-secret-do-not-log'})
        client.get(base+'/r1',headers={'Authorization':'Bearer synthetic-secret-do-not-log'})
    summary=journal.audit(1)
    assert summary['posts']==summary['original_gets']==1
    assert 'synthetic-secret' not in json.dumps(summary)


@pytest.mark.parametrize('damage',['requestId','goalIds','goalRevision','planRevision','effectVersion','missing_get','wrong_scope'])
def test_wrong_original_receipt_or_missing_readback_is_rejected(damage):
    """错误原键/目标/三版本、缺GET和跨task回读都必须失败，即使正文仍是accepted。"""
    module=api();journal=module.RecoveryReceiptJournal();request,body=request_and_receipt()
    base='http://127.0.0.1:8117/api/agent/sessions/s1/tasks/t1/goal-recoveries'
    post=httpx.Request('POST',base,json=request);journal.request(post)
    journal.response(httpx.Response(202,json=body,request=post))
    if damage!='missing_get':
        get=httpx.Request('GET',(base.replace('/t1/','/t2/') if damage=='wrong_scope' else base)+'/r1')
        if damage in body:body[damage]=['different'] if damage=='goalIds' else 'different'
        with pytest.raises(ValueError):
            journal.request(get);journal.response(httpx.Response(200,json=body,request=get));journal.audit(1)
    else:
        with pytest.raises(ValueError):journal.audit(1)
