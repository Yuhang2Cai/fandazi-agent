"""已受理的原计划重准备只刷新原图，不能再次把引用解析随机结果当作新目标或凭证。"""
import hashlib
from types import SimpleNamespace
import pytest
from service.engine import RunEngine


def fixture():
    """构造同任务、同轮次、同代次的受理证明；只测试确定性分流，不声称真实服务验收。"""
    query='重新准备剩余的购买确认'
    fence=dict(conversationTaskId='task',executionGeneration=3,turnId='turn',runId='run')
    request=SimpleNamespace(schema_version='2.3',query=query,run_id='run',context={'taskAdmission':{'fence':fence}})
    state=dict(intent='composite',phase='initial',status='waiting_input',runId='run',conversationTaskId='task',freshActionGeneration=3,
        plan={'tasks':[{'task_id':'quote','tool':'create_purchase_quote'}]},
        taskInputDecision=dict(action='continue',reasonCode='refresh_action_confirmation',targetTaskId='task',newRequest=None,
            executionQuerySha256=hashlib.sha256(query.encode()).hexdigest()))
    return state,request


def test_verified_refresh_uses_existing_plan_instead_of_resolving_old_quote_again():
    """线上旧报价与套餐成为两候选：已经受理的重准备不得再次询问该选谁，原图仍由DAG重新核验。"""
    state,request=fixture()
    assert hasattr(RunEngine,'_trusted_plan_refresh'),'缺少可信原计划重准备分流'
    assert RunEngine._trusted_plan_refresh(state,request)


@pytest.mark.parametrize('change',['other_task','other_run','generation','hash','revise','old_protocol','new_request','prepared','uncertain','no_plan'])
def test_unverified_refresh_cannot_skip_normal_interpretation(change):
    """本轮正文/目标/代次不一致或已准备、未知写时，不允许凭reasonCode跳过原解释和澄清。"""
    state,request=fixture();decision=state['taskInputDecision']
    if change=='other_task':decision['targetTaskId']='other'
    elif change=='other_run':request.run_id='other'
    elif change=='generation':state['freshActionGeneration']=2
    elif change=='hash':decision['executionQuerySha256']='wrong'
    elif change=='revise':decision['action']='revise'
    elif change=='old_protocol':request.schema_version='2.0'
    elif change=='new_request':decision['newRequest']='另买一份'
    elif change=='prepared':state['prepared']={'quoteId':'old'}
    elif change=='uncertain':state['uncertain']=True
    elif change=='no_plan':state.pop('plan')
    assert hasattr(RunEngine,'_trusted_plan_refresh'),'缺少可信原计划重准备分流'
    assert not RunEngine._trusted_plan_refresh(state,request)
