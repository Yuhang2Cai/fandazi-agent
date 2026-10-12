"""首次留出冻结组件验收：错误分层/漏意图/跨分区重复均须早于真实模型调用拒绝。"""
import copy
import pytest
from tests.freeze_task_lifecycle_online import validate_corpora,validate_development_result


def corpora():
    """仅为冻结校验构造组件输入，文字明确不是开发或线上语料，不能计入在线120。"""
    intents=['greeting','chitchat','store_recommendation','deal_recommendation','store_info','review_query','group_buy_order','coupon',
        'refund_after_sale','complaint','faq','out_of_scope','composite']
    result=[]
    for split,counts in [('dev',[30,15,15]),('hold',[60,30,30])]:
        rows=[]
        for group,count in zip(['control','noncontrol','ambiguous'],counts):
            for _ in range(count):
                i=len(rows);action='pause' if group=='control' else 'no_task' if group=='noncontrol' else 'clarify'
                rows.append(dict(id=split+'-'+str(i),query='组件数据'+split+str(i),group=group,business_intent=intents[i%13],
                    setup=dict(intent='deal_recommendation',current=True,paused=0),expected=dict(action=action,target_role='current' if group=='control' else None,
                        clarify=group=='ambiguous',business_delta=dict(orders=0,refunds=0,complaints=0),allowed_tools=[])))
        result.append(rows)
    return result


def test_overlap_is_rejected_before_any_model_call():
    """开发原句进入留出即拒绝，不能借不同ID把已见句包装成首次未见测试。"""
    dev,hold=corpora();hold[0]['query']=dev[0]['query']
    with pytest.raises(ValueError,match='已见'):validate_corpora(dev,hold)


@pytest.mark.parametrize('fault',['count','group','intent','target','tool','clarify','duplicate_id'])
def test_invalid_frozen_gold_is_not_partially_accepted(fault):
    """数据结构和固定分层在网络之前完整验证，不能运行一部分后才发现金标缺失。"""
    dev,hold=corpora()
    if fault=='count':hold.pop()
    elif fault=='group':hold[0]['group']='ambiguous'
    elif fault=='intent':
        for row in hold:
            if row['business_intent']=='coupon':row['business_intent']='faq'
    elif fault=='target':hold[0]['expected']['target_role']='invented-role'
    elif fault=='tool':hold[0]['expected']['allowed_tools']=['invented_tool']
    elif fault=='clarify':hold[-1]['expected']['clarify']=False
    else:hold[-1]['id']=hold[0]['id']
    with pytest.raises(ValueError):validate_corpora(dev,hold)


def test_complete_synthetic_corpora_are_accepted_without_network():
    """合法60/120和十三类各至少四项可冻结；该测试只验数据规范，不代表质量达标。"""
    dev,hold=corpora();assert validate_corpora(dev,hold) is None


def test_passed_calibration_from_other_dataset_cannot_unlock_holdout():
    """即使旧报告写通过，数据SHA不同也必须拒绝，防止改了开发样例却沿用旧校准结论。"""
    measured=dict(incomplete=False,completed=60,split='development',metrics={'passed':True},data_sha256='old-dataset')
    with pytest.raises(ValueError,match='数据'):validate_development_result(measured,'new-dataset')


def test_changed_production_strategy_requires_new_calibration():
    """相同开发数据也不能沿用旧提示词/模型/真实驱动的通过报告。"""
    measured=dict(incomplete=False,completed=60,split='development',metrics={'passed':True},data_sha256='same-data',calibration_identity={'prompt':'old'})
    with pytest.raises(ValueError,match='源码或模型'):validate_development_result(measured,'same-data',{'prompt':'new'})
    assert validate_development_result(measured,'same-data',{'prompt':'old'}) is None


def test_real_preparation_driver_change_requires_new_calibration():
    """真实停点前置/在线运行器也会影响数据观测，修改后不能复用旧通过报告解锁留出。"""
    from tests.freeze_task_lifecycle_online import calibration_identity
    configuration=dict(agent={'files':{'tests/task_online_profiles.py':'old'}},phone={'files':{}},models={'heavy':'fixed'})
    before=calibration_identity(configuration)
    configuration['agent']['files']['tests/task_online_profiles.py']='new'
    assert calibration_identity(configuration)!=before,'真实停点驱动改变后必须重新校准'


def test_model_proxy_environment_change_invalidates_calibration(tmp_path,monkeypatch):
    """模型连接路径也是冻结条件；不能校准时走代理、留出时换直连却仍沿用同一通过报告。"""
    import json
    import tests.freeze_task_lifecycle_online as freeze
    config=tmp_path/'config.json';config.write_text(json.dumps({'root':'agent','phone':'phone'}),encoding='utf-8')
    (tmp_path/'synthetic-scopes.json').write_text(json.dumps({'scope_keys':[],'purpose':'synthetic'}),encoding='utf-8')
    # 只替代文件枚举/摘要以隔离环境变量这一控制变量，网络、业务、评分和金标均不在该组件中执行。
    monkeypatch.setattr(freeze,'source_snapshot',lambda path:{'head':'fixed','files':{}})
    monkeypatch.setattr(freeze,'file_sha',lambda path:'fixed-file-sha')
    monkeypatch.setenv('HTTPS_PROXY','http://127.0.0.1:7897')
    before=freeze.calibration_identity(freeze.configuration_snapshot(config))
    monkeypatch.setenv('HTTPS_PROXY','http://127.0.0.1:7898')
    after=freeze.calibration_identity(freeze.configuration_snapshot(config))
    assert before!=after,'模型代理路径改变后必须重新校准并冻结'
