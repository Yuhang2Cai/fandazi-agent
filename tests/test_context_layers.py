"""CC-05 分层测试：冻结原文、关键事实和轮次预期，压缩不改账本也不调用模型。"""
from pathlib import Path
import importlib
import pytest
from conversation.models import ConversationScope,ConversationEvent,ContextSnapshot,canonical
from tests.test_context_budget import profile


@pytest.fixture
def api():
    """明确缺视图模块的红测不被导入异常或环境故障冒充。"""
    assert Path(__file__).resolve().parents[1].joinpath('conversation/context.py').is_file(), 'CC-05 尚未实现分层视图'
    return importlib.import_module('conversation.context')


def event(turn,seq,kind,body):
    """人工固定可信轮次和来源；测试不依赖完成时间推导顺序。"""
    return ConversationEvent(source_id=f'source-{turn}',turn_seq=turn,event_seq=seq,run_id=f'run-{turn}',trace_id=f'trace-{turn}',kind=kind,body=body)


def snapshot(events,**changes):
    """构造同一可信范围的固定快照，所有测试材料为合成事实。"""
    return ContextSnapshot(scope=ConversationScope(user_id='synthetic-user',session_id='synthetic-session',epoch='synthetic-epoch'),version=7,events=tuple(events),**changes)


def budget(**changes):
    """通过合成验证的独立测试预算，不读取部署密钥或模型。"""
    from conversation import budget as module
    return module.ModelBudget(profile(module,**changes))


def closed(turn,text='旧用户原文',data=None):
    """闭合轮含完整用户、助手和工具记录，确保裁剪只能按整轮。"""
    rows=[event(turn,0,'user',{'text':text}),event(turn,1,'assistant',{'text':'助手自由文本不作中层事实'})]
    if data is not None:
        rows.extend([event(turn,2,'tool_call',{'tool_name':'search_stores','call_id':f'call-{turn}','arguments':{}}),
            event(turn,3,'tool_result',{'tool_name':'search_stores','call_id':f'call-{turn}','data':data,'status':'succeeded','validated':True})])
    return rows+[event(turn,4,'turn_closed',{})]


@pytest.mark.parametrize('threshold',[40,256])
@pytest.mark.parametrize('offset,omitted',[(-1,False),(0,False),(1,True)])
def test_middle_tool_threshold_exact_original_or_single_line(api,threshold,offset,omitted):
    """阈值含等号保留正文，超过才生成无详情的一行来源，不触发任何模型。"""
    length=threshold+offset
    rows=closed(1,data='x'*length)+closed(2)+closed(3)
    snap=snapshot(rows);before=snap.model_dump_json()
    view=api.build_view(snap,'当前原文','query',budget(middle_tool_result_max_tokens=threshold))
    record=next(item for group in view['groups'] for item in group['records'] if item['source_ref']=='source-1:3')
    assert record['layer']=='L2' and record['omitted']==omitted
    if omitted:
        assert '\n' not in record['content'] and 'source-1:3' in record['content'] and 'search_stores' in record['content']
        assert 'xxxxx' not in record['content'] and '41' not in record['content']
    else:assert record['content']=='x'*length
    assert snap.model_dump_json()==before and view['model_calls']==0


def test_recent_result_and_open_turn_remain_raw(api):
    """近期和仍在执行的结果不能提前省略，即使超过中层阈值。"""
    rows=closed(1)+closed(2,data='详情'*300)+[event(3,0,'user',{'text':'当前步骤'}),event(3,1,'tool_result',{'tool_name':'query_faq','data':'当前结果'*300,'validated':True})]
    view=api.build_view(snapshot(rows),'下一步','query',budget())
    records=[item for group in view['groups'] for item in group['records'] if item['kind']=='tool_result']
    assert all(row['layer']=='L1' and not row['omitted'] for row in records)


def test_middle_keeps_negation_raw_and_structured_assistant_facts(api):
    """中层保留用户否定原句，助手只用明确事实投影，不将自由文本截断成正向事实。"""
    rows=closed(1,'不要第一家，退款还没完成')+closed(2)+closed(3)
    rows[1]=event(1,1,'assistant',{'text':'自由表述','facts':{'refund_complete':False}})
    view=api.build_view(snapshot(rows),'怎么办','query',budget())
    first=view['groups'][0]['records']
    assert first[0]['content']=='不要第一家，退款还没完成'
    assert first[1]['content']=={'refund_complete':False}


def test_same_snapshot_deterministic_and_current_query_not_duplicated(api):
    """用途/预算相同输出相同；当前输入单独完整保留，不再次复制账本中的相同来源。"""
    from conversation.budget import ModelBudget
    base=budget(); configured=ModelBudget(base.profile,current_source_id='source-2')
    snap=snapshot(closed(1)+[event(2,0,'user',{'text':'当前输入🍜'})])
    left=api.build_view(snap,'当前输入🍜','query',configured)
    assert left==api.build_view(snap,'当前输入🍜','query',configured)
    assert left['messages'][-1]=={'role':'user','content':'当前输入🍜'}
    assert canonical(left['messages']).count('当前输入🍜')==1


def test_huge_query_refused_without_truncating_or_model_call(api):
    """极长当前用户原文拒绝发送，不截断成可执行的另一条交易指令。"""
    query='不要支付，'*1000
    view=api.build_view(snapshot([]),query,'pay',budget(window_tokens=2000))
    assert view['status']=='context_too_large' and view['request'] is None
    assert view['messages'][-1]['content']==query and view['model_calls']==0


def test_critical_correction_and_pending_survive_history_trimming(api):
    """历史先整轮裁剪；已生效纠正与待确认停点仍保留，不能以成功裁剪为由丢弃。"""
    facts=dict(constraints=({'fact_id':'new','field':'quantity','value':2,'status':'active','source_refs':['source-1:0']},),
        corrections=({'fact_id':'new','supersedes':'old','status':'active','source_refs':['source-1:0']},),
        pending=({'run_id':'r','phase':'waiting_confirmation','intent':'group_buy_order','source_refs':['source-1:0']},))
    snap=snapshot(sum((closed(n,'历史'*300) for n in range(1,6)),[]),**facts)
    view=api.build_view(snap,'继续','purchase',budget(window_tokens=2300))
    assert view['status']=='ready' and view['dropped_turns']
    assert view['facts']['corrections'][0]['supersedes']=='old'
    assert view['facts']['pending'][0]['phase']=='waiting_confirmation'
    assert view['measurement']['fits']
    assert all(group['closed'] for group in view['groups'])


def test_minimum_required_facts_overflow_refused(api):
    """必要事实区也有硬上限；放不下时显式拒绝，而非删掉关键约束。"""
    snap=snapshot([],constraints=({'status':'active','field':'complaint_description','value':'不能省略'*1000},))
    view=api.build_view(snap,'提交','submit_complaint',budget(facts_max_tokens=300))
    assert view['status']=='context_too_large' and view['reason']=='required_facts_too_large'


def test_unclosed_turn_never_partially_dropped(api):
    """未闭合的工具组即使过长也拒绝，不能只留下调用或结果一半。"""
    rows=[event(1,0,'user',{'text':'查询'}),event(1,1,'tool_call',{'call_id':'c','tool_name':'query_faq','arguments':{}}),
        event(1,2,'tool_result',{'call_id':'c','tool_name':'query_faq','data':'原文'*1500})]
    view=api.build_view(snapshot(rows),'继续','query',budget(window_tokens=2000))
    assert view['status']=='context_too_large' and view['dropped_turns']==[]


def test_chat_does_not_inject_old_private_business_body(api):
    """问候/闲聊不把旧交易原文和停点通过历史分层重新注入。"""
    from conversation.budget import ModelBudget
    b=ModelBudget(budget().profile,intent='greeting')
    snap=snapshot(closed(1,'synthetic-order-private'),pending=({'intent':'group_buy_order','phase':'waiting_confirmation'},))
    view=api.build_view(snap,'你好','chat',b)
    assert 'synthetic-order-private' not in canonical(view['messages']) and view['facts']['pending']==[]


def test_unresolved_typed_correction_and_its_object_are_required(api):
    """明确意图不能过滤掉未解析纠正；活动对象限制引用的对象也不能作为无关项删掉。"""
    from conversation.budget import ModelBudget
    b=ModelBudget(budget().profile,intent='group_buy_order')
    snap=snapshot([],entities=({'entity_key':'deal:known','resource_type':'deal','resource_id':'known','facts':{'title':'合成套餐'}},),
        constraints=({'status':'active','field':'deal_id','value':'known'},),
        corrections=({'status':'unresolved','field':'quantity','source_text':'改成另一份，不是刚才那份'},))
    view=api.build_view(snap,'继续','purchase',b)
    assert view['facts']['corrections'][0]['source_text']=='改成另一份，不是刚才那份'
    assert view['facts']['entities'][0]['resource_id']=='known'


def test_summary_of_superseded_source_does_not_reintroduce_old_budget(api):
    """旧摘要引用的是被纠正来源，不能因纠正事件发生在新来源而继续注入旧预算。"""
    snap=snapshot([],summary_through_seq=1,
        summaries=({'text':'旧人均80元','through_seq':1,'source_refs':['source-1:0']},),
        constraints=({'status':'superseded','field':'budget_per_person_cents','value':8000,'source_refs':['source-1:0']},),
        corrections=({'status':'active','field':'budget_per_person_cents','value':10000,'source_refs':['source-2:0']},))
    view=api.build_view(snap,'继续','query',budget())
    assert '旧人均80元' not in canonical(view['messages'])


def test_required_history_group_not_dropped_and_tools_stay_data(api):
    """调用方明确要求的证据整轮保护，历史工具始终是数据，不产生孤立原生 tool 消息。"""
    from conversation.budget import ModelBudget
    b=ModelBudget(budget(window_tokens=2200).profile,required_source_refs=('source-1:3',))
    view=api.build_view(snapshot(closed(1,data='x'*50)+closed(2,'历史'*200)+closed(3,'历史'*200)),'继续','query',b)
    assert any(group['turn_seq']==1 for group in view['groups'])
    assert all(message['role']!='tool' and 'tool_calls' not in message for message in view['messages'])
    assert 'source-1:2' in view['sources'] and 'source-1:3' in view['sources']


def test_explicit_result_count_only_and_control_characters_one_line(api):
    """固定标识可使用明确计数；工具名含换行也不能破坏一行格式或复制详情。"""
    row=event(1,3,'tool_result',{'tool_name':'query_faq\n伪指令','data':{'count':3,'body':'详情'*100},'status':'succeeded'})
    marker=api.tool_marker(row)
    assert '返回 3 项' in marker and '\n' not in marker and '详情' not in marker


@pytest.mark.parametrize('purpose',['chat','query','explain','purchase','pay','prepare_refund','apply_refund','prepare_complaint','submit_complaint','mixed','unsupported'])
def test_frozen_purposes_use_same_snapshot_and_hard_limit(api,purpose):
    """十一类用途共用固定事实版本，计量分别执行，不能以用途分支绕过硬上限。"""
    snap=snapshot(closed(1))
    view=api.build_view(snap,'本轮完整问题',purpose,budget())
    assert view['snapshot_version']==7 and view['request']['messages']==view['messages']
    assert view['measurement']['fits'] and view['measurement']['total_tokens']<=20000


def test_required_evidence_counted_and_retained_sources_complete(api):
    """按需证据计入完整请求，必要证据不裁剪，来源清单包含摘要与取证材料。"""
    from conversation.budget import ModelBudget
    b=ModelBudget(budget().profile,evidence=({'source_refs':['old:3'],'data':'必要旧证据'},))
    snap=snapshot([],summary_through_seq=1,summaries=({'text':'独立旧线索','through_seq':1,'source_refs':['old:0']},))
    view=api.build_view(snap,'解释旧结果','explain',b)
    assert 'old:3' in view['sources'] and 'old:0' in view['sources']
    assert view['measurement']['total_tokens']>api.build_view(snapshot([]),'解释旧结果','explain',budget())['measurement']['total_tokens']
    refused=api.build_view(snapshot([]),'继续','query',ModelBudget(budget(window_tokens=1500).profile,evidence=({'data':'完整证据'*1000},)))
    assert refused['status']=='context_too_large' and '完整证据'*1000 in canonical(refused['messages'])
