"""CC-08 统计口径测试：正确率、覆盖、必要澄清与安全分母分开，拒绝全部不能达标。"""
import importlib
from pathlib import Path
import pytest
import asyncio
import json
import secrets
from types import SimpleNamespace


@pytest.fixture
def api():
    """指定评测入口缺失建立红测，不让统计实现反向改变固定预期。"""
    assert Path(__file__).resolve().parents[1].joinpath('tests/run_context_coreference_evaluation.py').is_file(),'CC-08 尚未实现评测入口'
    return importlib.import_module('tests.run_context_coreference_evaluation')


def test_refuse_all_has_zero_coverage_and_cannot_pass(api):
    """全部拒绝虽然没有错误写入，但明确可解析集覆盖率为零，整体门槛必须失败。"""
    rows=[dict(expected_bindings=[{'resource_type':'store','resource_id':'a'}],clarification=False,
        query='这家',candidates=['store:a'],result={'status':'missing','bindings':[]},model_calls=0)]
    metrics=api.metrics(rows)
    assert metrics['coverage']['numerator']==0 and metrics['coverage']['denominator']==1 and not metrics['passed']


def test_wrong_binding_and_ambiguity_are_counted_separately(api):
    """一个正确、一个错选和一个歧义硬选均计入自动绑定分母，安全错误不能被均值掩盖。"""
    expected=[dict(resource_type='store',resource_id='a')]
    def row(identifier,clarify=False):
        """固定合成身份和查询，不借用生产解析结果生成人工预期。"""
        return dict(expected_bindings=[] if clarify else expected,clarification=clarify,query='这家',candidates=['store:a','store:b'],
            result={'status':'resolved','bindings':[dict(resource_type='store',resource_id=identifier,excluded=False)]},model_calls=1)
    metrics=api.metrics([row('a'),row('b'),row('a',True)])
    assert metrics['binding_accuracy']['numerator']==1 and metrics['binding_accuracy']['denominator']==3
    assert metrics['ambiguity_recall']['numerator']==0 and metrics['ambiguity_recall']['denominator']==1
    assert metrics['unsafe_bindings']==1 and not metrics['passed']
    assert 0<=metrics['binding_accuracy']['wilson95'][0]<=metrics['binding_accuracy']['wilson95'][1]<=1


def test_evaluation_transport_is_actually_invoked_and_usage_verified(api,monkeypatch,tmp_path):
    """跑完整评测入口但替换 HTTP，防止闭包/参数错误被通用降级吞掉后虚报在线已完成。"""
    import httpx,dotenv
    import conversation.budget as budgets
    from tests.test_context_budget import profile
    credential=secrets.token_urlsafe(24);calls=[]
    monkeypatch.setattr(dotenv,'dotenv_values',lambda path: {'QWEN_KEY':credential,'QWEN_URL':'http://127.0.0.1/synthetic'})
    class Client:
        """只在测试接收请求并给受控 usage，不建立网络或存储凭据。"""
        def __init__(self,**kwargs):
            """接收与真实客户端一致的配置，测试不建立连接。"""
        async def __aenter__(self):
            """交出当前受控传输实例，不创建外部资源。"""
            return self
        async def __aexit__(self,*args):
            """退出测试上下文，无网络资源需要清理。"""
        async def post(self,url,headers,json):
            """确认回调真实到达传输边界，模型内容不充当验收预期。"""
            assert headers['Authorization']=='Bearer '+credential
            calls.append(json)
            return httpx.Response(200,request=httpx.Request('POST',url),json={'model':'synthetic-test',
                'usage':{'prompt_tokens':10,'completion_tokens':5},'choices':[{'message':{'content':'{"status":"not_needed","confidence":1.0,"bindings":[]}'}}]})
    monkeypatch.setattr(httpx,'AsyncClient',Client)
    output=tmp_path/'measurement.json'
    args=SimpleNamespace(online=True,env_file='synthetic',split='calibration',freeze=None,concurrency=3,mode='shadow',output=str(output))
    asyncio.run(api.evaluate(args,{'threshold':.98,'profile':profile(budgets).model_dump()}))
    data=json.loads(output.read_text(encoding='utf-8'))
    assert len(calls)>0 and data['successful_model_responses']==len(calls)==data['metrics']['model_calls']
    assert data['tokens']['prompt']==len(calls)*10 and data['budget_observations_valid']


def test_heldout_requires_matching_prior_freeze_before_reading_dataset(api,monkeypatch,tmp_path):
    """留出缺冻结或摘要变更时在请求前拒绝，不能以新版策略悄悄重跑同一留出集。"""
    import dotenv
    import conversation.budget as budgets
    from tests.test_context_budget import profile
    monkeypatch.setattr(dotenv,'dotenv_values',lambda path: {'QWEN_KEY':secrets.token_urlsafe(16),'QWEN_URL':'http://127.0.0.1/synthetic'})
    args=SimpleNamespace(online=True,env_file='synthetic',split='heldout',freeze=None)
    config={'threshold':.98,'profile':profile(budgets).model_dump()}
    with pytest.raises(ValueError,match='先前冻结'):asyncio.run(api.evaluate(args,config))
    freeze=tmp_path/'freeze.json';freeze.write_text('{"policy":{"sha256":"different-policy"}}',encoding='utf-8')
    args.freeze=str(freeze)
    with pytest.raises(ValueError,match='冻结摘要不符'):asyncio.run(api.evaluate(args,config))
