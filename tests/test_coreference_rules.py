"""CC-07 确定性引用测试：人工固定对象/列表/否定与冲突，不依赖模型或最近完成时间。"""
from pathlib import Path
import importlib
import pytest
from conversation.models import ContextSnapshot,ConversationScope
from conversation.presentation import import_evidence


@pytest.fixture
def api():
    """指定模块缺失断言建立红测，之后使用冻结解析入口。"""
    assert Path(__file__).resolve().parents[1].joinpath('conversation/resolver.py').is_file(), 'CC-07 尚未实现确定性解析'
    return importlib.import_module('conversation.resolver')


def entity(kind='store',identifier='store-a',**changes):
    """只构造合成后端已核验对象，未核验对象测试显式覆盖 provenance。"""
    return dict(entity_key=kind+':'+identifier,resource_type=kind,resource_id=identifier,
        provenance='backend_verified',facts={'name':'合成'+identifier},source_refs=['source-1:2'],observed_turn=1,**changes)


def snapshot(entities=(),presentations=(),**changes):
    """固定会话版本，范围不依赖查询正文或客户端候选数组。"""
    return ContextSnapshot(scope=ConversationScope(user_id='synthetic',session_id='session',epoch='epoch'),version=5,
        entities=tuple(entities),presentations=tuple(presentations),**changes)


def presentation(identifier='list-a',ids=('store-a','store-b','store-c'),kind='store',associated='current-source'):
    """登记顺序由可信服务端证据确定，客户端关联只绑定本轮来源。"""
    return import_evidence(dict(presentationId=identifier,version=1,resourceType=kind,orderedIds=list(ids),sourceMessageId='source-1'),associated)


@pytest.mark.parametrize('query,kind',[('这家评分怎么样','store'),('这个套餐规则是什么','deal'),
    ('这张团购券过期了吗','voucher'),('这张优惠券有什么规则','coupon'),('这个订单状态是什么','order')])
def test_unique_typed_reference(api,query,kind):
    """类型唯一焦点可绑定；订单/套餐/购买券/优惠券不互换，绑定不携带授权或价格。"""
    result=api.resolve(query,snapshot([entity(kind,kind+'-a')]))
    assert result['status']=='resolved' and result['bindings'][0]['resource_type']==kind
    assert result['bindings'][0]['resource_id']==kind+'-a'
    assert not {'confirmationAccepted','confirmationGrantId','price'}.intersection(result['bindings'][0])


def test_ordinal_uses_only_current_associated_order(api):
    """A/B/C 第二项是 B；后完成的另一列表不能抢占当前关联列表。"""
    snap=snapshot([], [presentation(),presentation('late-list',('other-a','other-b'),associated='other-source')])
    result=api.resolve('第二个呢',snap,source_id='current-source')
    assert result['status']=='resolved' and result['bindings'][0]['resource_id']=='store-b'
    assert result['bindings'][0]['mention']=='第二个'


@pytest.mark.parametrize('query',['查看第1页评价','第十二页','第三天可用吗','第二次查询'])
def test_nonresource_number_units_are_not_list_references(api,query):
    """页码、日期及次数不是列表对象序数，防止正常筛选被误当成选第几个门店。"""
    result=api.resolve(query,snapshot([entity()],[presentation()]),source_id='current-source')
    assert result['status']=='not_needed' and result['bindings']==[]


def test_ordinal_keeps_resource_noun_instead_of_truncating_to_wrong_list(api):
    """序数带套餐名词时不能截断成无类型的第二而误选门店列表，缺套餐列表应澄清。"""
    snap=snapshot([entity('deal','deal-a'),entity('deal','deal-b')],[presentation()])
    result=api.resolve('第二款套餐被怎么评价',snap,source_id='current-source')
    assert result['status']=='missing' and result['bindings']==[]


def test_multiple_associated_lists_block_pronoun_focus_shortcut(api):
    """当前关联两份不同顺序门店列表时，那家不能借旧详情焦点消除实际来源冲突。"""
    snap=snapshot([entity(identifier='store-a'),entity(identifier='store-b')],
        [presentation(),presentation('list-b',('store-b','store-a'))],
        focus=({'entity_key':'store:store-a','resource_type':'store','resource_id':'store-a','source_refs':['detail-1'],'turn_seq':1},))
    result=api.resolve('同名门店有两家，我说的那家是哪家',snap,source_id='current-source')
    assert result['status']=='ambiguous' and result['bindings']==[]


@pytest.mark.parametrize('case',['no_association','many_lists','old_version','out_of_range','source_gap'])
def test_invalid_or_nonunique_ordinal_never_guesses(api,case):
    """没有唯一关联、旧版本、越界或来源缺口均不能默认最新项/第一项。"""
    lists=[presentation(associated=None if case=='no_association' else 'current-source')]
    if case=='many_lists':lists.append(presentation('list-b',('b-a','b-b')))
    snap=snapshot([],lists,source_gap=case=='source_gap')
    selection={'presentationId':'list-a','version':2} if case=='old_version' else None
    result=api.resolve('第九个' if case=='out_of_range' else '第二个',snap,selection,source_id='current-source')
    assert result['status'] in {'missing','ambiguous','conflict'} and result['bindings']==[]


def test_direct_id_and_page_choice_conflict_but_list_association_does_not_override(api):
    """真正选择与语言不同需澄清；仅关联列表不能覆盖本轮明确资源 ID。"""
    snap=snapshot([entity(identifier='store-a'),entity(identifier='store-b')],[presentation()])
    selected={'presentationId':'list-a','version':1,'ordinal':1}
    assert api.resolve('查 store-b',snap,selected)['status']=='conflict'
    associated={'presentationId':'list-a','version':1}
    result=api.resolve('查 store-b',snap,associated)
    assert result['status']=='resolved' and result['bindings'][0]['resource_id']=='store-b'


@pytest.mark.parametrize('query',['刚才那家店每天几点营业','列出刚才那家店的套餐','找一下刚才那家的评论'])
def test_recent_store_reference_uses_verified_current_selection(api,query):
    """“刚才那家”应回指本轮携带的已核页面选择，不能被误当成“另一家”而排除当前对象。

    该测试只使用服务端展示证据和最小 ``selectionRef``；没有选择引用时仍由原有候选与
    澄清规则处理，避免根据“刚才”一词猜测最近完成的工具结果。
    """
    snap=snapshot([], [presentation()])
    selected={'presentationId':'list-a','version':1,'ordinal':1}

    result=api.resolve(query,snap,selected)

    assert result['status']=='resolved'
    assert [row['resource_id'] for row in result['bindings']]==['store-a']


def test_coupon_and_order_generic_pronoun_remains_ambiguous(api):
    """看过订单与优惠券后不能把它自动变成团购券，也不能用最近完成时间选对象。"""
    snap=snapshot([entity('order','order-a'),entity('coupon','coupon-a')])
    assert api.resolve('把它退了',snap)['status']=='ambiguous'
    assert api.resolve('这张团购券能退吗',snap)['status']=='missing'


def test_negated_reference_never_becomes_positive_target(api):
    """否定对象必须标为排除；另一家不明确则继续澄清，不沿用当前页面。"""
    snap=snapshot([entity(identifier='store-a'),entity(identifier='store-b'),entity(identifier='store-c')],[presentation()])
    result=api.resolve('不要这家，换刚才那家',snap,{'presentationId':'list-a','version':1,'ordinal':1})
    assert result['status']=='ambiguous'
    assert any(row['resource_id']=='store-a' and row['excluded'] for row in result['bindings'])
    assert not any(row['resource_id']=='store-a' and not row['excluded'] for row in result['bindings'])


def test_multiple_mentions_keep_individual_outcomes(api):
    """已解析第二项不能掩盖第四项越界，整体不可作为完整交易对象集执行。"""
    result=api.resolve('第二家和第四家',snapshot([], [presentation()]),source_id='current-source')
    assert result['status']=='missing' and len(result['mentions'])==2
    assert result['mentions'][0]['status']=='resolved' and result['mentions'][1]['status']=='missing'


def test_unverified_name_and_foreign_scope_are_not_candidates(api):
    """只有名称或不同 scope 不获得可信绑定，范围错误也不泄漏候选正文。"""
    row=entity();row['provenance']='user_mentioned'
    assert api.resolve('这家怎么样',snapshot([row]))['status']=='missing'
    snap=snapshot([entity()]);other=snap.scope.model_copy(update={'user_id':'other-user'})
    result=api.resolve('这家怎么样',snap,expected_scope=other)
    assert result['status']=='conflict' and result['candidates']==[]


@pytest.mark.parametrize('query',['有哪些套餐','查我的订单','推荐餐厅','我想发布评价','你叫什么'])
def test_no_reference_does_not_force_business_object(api,query):
    """列表、能力缺口及问候没有具体引用时不强索 ID，业务意图由原分类链判断。"""
    assert api.resolve(query,snapshot([entity(),entity(identifier='store-b')]))['status']=='not_needed'


def test_out_of_scope_reference_does_not_force_business_clarification(api):
    """已识别范围外目标可跳过业务引用，不因普通代词强问订单或门店。"""
    assert api.resolve('它是什么哲学概念',snapshot(),relevant=False)['status']=='not_needed'


def test_unique_detail_focus_uses_input_order_not_latest_completion(api):
    """历史多个门店时，真实详情形成唯一类型焦点；不能仅按 observed_turn 最大值猜。"""
    from conversation.models import ConversationEvent
    from conversation.projection import project_facts
    rows=[]
    for turn,kind,objects in [(1,'search_stores',[entity(identifier='store-a'),entity(identifier='store-b')]),
        (2,'get_store_detail',[entity(identifier='store-a')])]:
        rows.append(ConversationEvent(source_id=f'source-{turn}',turn_seq=turn,event_seq=1,run_id='r',trace_id='t',kind='tool_result',
            body={'tool_name':kind,'validated':True,'objects':objects,'data':{}}))
    projected=project_facts(snapshot(events=tuple(reversed(rows))))
    result=api.resolve('这家评分怎么样',projected)
    assert result['status']=='resolved' and result['bindings'][0]['resource_id']=='store-a'


def test_same_literal_id_of_different_types_needs_type_evidence(api):
    """同字符串的订单/券不能被当两个已确定目标；缺类型证据必须澄清。"""
    snap=snapshot([entity('order','shared-id'),entity('voucher','shared-id')])
    assert api.resolve('查询 shared-id',snap)['status']=='ambiguous'
    result=api.resolve('查询 shared-id',snap,expected_types=('voucher',))
    assert result['status']=='resolved' and len(result['bindings'])==1 and result['bindings'][0]['resource_type']=='voucher'
