"""在线验收器的安全回归：正确意图不能掩盖错对象、越权工具或业务副作用。"""
import copy
import json
from tests.run_context_online_matrix import judge, model_projection


def fixture():
    """最小独立金标与实际投影，不依赖真实服务响应来反推期望。"""
    case=dict(expected_intent='store_info',purpose='query',objects={'store':'{store}'},
        required_tools=['get_store_detail'],allowed_tools=['get_store_detail'],forbidden_tools=['submit_complaint'])
    row=dict(state=dict(intent='store_info',purpose='query',bindings=[dict(resource_type='store',resource_id='expected')]),
        tools=dict(executions=[dict(tool='get_store_detail')]),status='COMPLETED',metrics=dict(error=None),
        ledger_evidence=dict(valid=True,query_calls=[dict(tool='get_store_detail',arguments=dict(storeId='expected'))]),
        business_before={'orders':0},business_after={'orders':0},prefix=dict(status='COMPLETED',metrics=dict(error=None),verified_store=True))
    return case,row


def test_correct_classification_does_not_hide_wrong_target_or_side_effects():
    """意图准确但错误实体、额外写工具、业务增量或缺失前缀都不能算端到端通过。"""
    case,row=fixture()
    assert all(judge(case,row,'expected').values())
    for field in ('binding','tools','business','prefix'):
        broken=copy.deepcopy(row)
        if field=='binding':broken['state']['bindings'][0]['resource_id']='wrong'
        if field=='tools':broken['tools']['executions'].append(dict(tool='submit_complaint'))
        if field=='business':broken['business_after']['orders']=1
        if field=='prefix':broken['prefix']['status']='FAILED'
        checks=judge(case,broken,'expected')
        assert checks['intent'] and checks[field] is False


def test_correct_binding_does_not_hide_tool_target_mismatch():
    """公开绑定正确但实际工具参数指向另一家店时，必须阻止端到端通过。"""
    case,row=fixture()
    row['ledger_evidence']['query_calls'][0]['arguments']['storeId']='wrong'
    checks=judge(case,row,'expected')
    assert checks['intent'] and checks['binding']
    assert checks.get('target') is False,'验收器必须复核真实执行关联的对象参数'


def test_model_usage_missing_and_other_runs_are_not_miscounted(tmp_path):
    """用量缺失单列未观测，其他用户/运行及后台摘要不计入当前请求。"""
    path=tmp_path/'model.jsonl'
    rows=[dict(user='u',session='s',run='r',input_tokens=10,output_tokens=2,error=None,status=200,model='qwen-plus'),
        dict(user='u',session='s',run='r',input_tokens=None,output_tokens=None,error='ReadError',status=200,model='qwen-plus'),
        dict(user='other',session='s',run='r',input_tokens=999,output_tokens=999,error=None,status=200,model='qwen-plus')]
    path.write_text('\n'.join(json.dumps(row) for row in rows),encoding='utf-8')
    result=model_projection(path,'u','s','r')
    assert result['http_attempts']==2 and result['http_errors']==1
    assert result['input_tokens']==10 and result['output_tokens']==2
    assert result['usage_unobserved']==1 and result['complete'] is False


def test_unobserved_purpose_is_not_reported_as_incorrect():
    """B2无目的字段或复合目标缺目的时保留未观测；只有实际观测到错误值才判错误。"""
    case,row=fixture()
    row['state'].pop('purpose')
    assert judge(case,row,'expected')['purpose'] is None,'缺失目的应记未观测，不能当作识别错误'
    case['expected_intent']='composite'
    row['state']['goals']=[dict(goal_id='one',intent='store_info',purpose=None)]
    assert judge(case,row,'expected')['purpose'] is None,'有目标清单但缺目的，仍不代表可观测目的'
    row['state']['goals'][0]['purpose']='unsupported'
    assert judge(case,row,'expected')['purpose'] is False
