"""AG03任务上下文投影：在聚合和指代解析前按可信task—run绑定重放公开事件。

依赖原AG02事实投影；不读私有检查点、不复制准备凭证、不修改原账本。允许集合只能
由TaskStore完整scope绑定提供，客户端或模型的taskId/goal字符串不能扩大召回范围。
"""
import copy
import re

from conversation.models import ContextSnapshot
from conversation.projection import project_facts
from conversation.tasks import TaskConflict


# 本人资源集合属于新查询范围，不指向上一轮候选。该规则只在核心解析没有发现任何
# 具体指代时标记结果；“我的订单里那个”等已识别回指仍走原候选消歧链路。
_SELF_OWNED_COLLECTION=re.compile(r'我的(?:团购订单|订单|团购券|优惠券|退款申请|退款|投诉记录|投诉|评价)')


def resolve_task_context(query,snapshot,selection=None,**options):
    """执行核心解析，并收窄处理任务入口中已核页面选择的“刚才那家店”。

    核心 CC08 解析策略把“刚才那家”用于离开当前焦点寻找历史对象，已经绑定独立发布
    证据，不能由后续任务开发直接改写。本适配只服务任务输入通道的 Spring ``selectionRef``：
    原句恰有一个完整门店回指、没有否定或其他引用，且引用能在本轮唯一展示中解析到
    门店时，把它解释为客户端刚刚选择的当前门店。冲突、排除、无 ordinal、过期版本、
    多引用和非门店选择全部保留核心结果，不扩展模型或工具权限。
    """
    from conversation.presentation import SelectionRef,select
    from conversation.resolver import resolve,verified_candidates
    result=resolve(query,snapshot,selection,**options)
    if (selection is None and result.get('status')=='not_needed' and not result.get('mentions')
            and not result.get('bindings') and _SELF_OWNED_COLLECTION.search(query)):
        # reasonCode 只供任务执行层拒绝候选模型的错误覆盖；不改变核心 CC08 冻结策略，
        # 也不推断订单、券、退款或投诉的具体业务意图与工具权限。
        result=copy.deepcopy(result)
        result['reasonCode']='task_self_owned_collection'
    if selection is None or result.get('status')=='conflict':return result
    matches=list(re.finditer(r'刚才那家(?:店)?',query))
    # 仅单一完整回指适用；核心检测到其他指代时不得用页面选择覆盖实际歧义。
    mentions=result.get('mentions',[])
    if len(matches)!=1 or len(mentions)!=1:return result
    match=matches[0]
    # 否定既可能位于指代前，也可能位于同一短句后；整段检查避免“不是我要的”被当正选。
    left=max((query.rfind(mark,0,match.start()) for mark in '，,。；;！？!?'),default=-1)+1
    right=min((position for mark in '，,。；;！？!?' if (position:=query.find(mark,match.end()))!=-1),default=len(query))
    clause=query[left:right]
    if any(word in clause for word in ('不要','不是','不选','别选','排除')):return result
    try:
        reference=SelectionRef.model_validate(selection)
        if reference.ordinal is None:return result
        linked=[row for row in snapshot.presentations
            if row['presentationId']==reference.presentationId and row['version']==reference.version]
        if len(linked)!=1:return result
        chosen=select(linked[0],selection)
        candidates={row['entity_key']:row for row in verified_candidates(snapshot)}
        selected=candidates.get(chosen['resource_type']+':'+chosen['resource_id'])
        if selected is None or selected['resource_type']!='store':return result
    except (ValueError,KeyError,TypeError):return result
    binding=dict(mention=match.group(),start=match.start(),end=match.end(),entity_key=selected['entity_key'],
        resource_type='store',resource_id=selected['resource_id'],source_refs=list(selected['source_refs']),
        goal_ref=options.get('goal_ref'),excluded=False)
    resolved=copy.deepcopy(result)
    resolved.update(status='resolved',bindings=[binding],mentions=[dict(mention=match.group(),start=match.start(),
        end=match.end(),status='resolved',reasonCode='task_current_selection_reference')],
        candidates=[copy.deepcopy(selected)],clarification=None,reasonCode='task_current_selection_reference')
    return resolved


def project_task_snapshot(snapshot,run_id,run_ids,*,source_receipts=None):
    """返回同任务公开快照；先隔离原始事件再重建，避免同资源ID被外任务覆盖后泄漏。

    snapshot是同scope固定版本；run_id必须在服务端绑定集合。汇总摘要缺逐事实task
    归属，故不能复用全会话摘要；保留本任务原始事件交原预算器裁剪，超限仍明确澄清。
    """
    allowed=frozenset(run_ids)
    if not allowed or run_id not in allowed:raise TaskConflict('当前运行缺少可信任务归属')
    # 输入隔离先于聚合，纠正只能看本任务此前事实；同名goal和同资源ID均不会穿透边界。
    events=tuple(row for row in snapshot.events if row.run_id in allowed)
    gap=snapshot.source_gap
    if source_receipts is not None:
        import hashlib
        # 2.2共享输入序号还包含控制/短回复；以同库认领时固定的来源清单逐一核对，
        # 不能简单删除全局缺口标记。旧协议和未提供受理证明的调用保持原保守行为。
        users={(row.run_id,row.source_id):row for row in events if row.kind=='user'}
        expected={};valid=True;covered=set()
        for receipt in source_receipts:
            proof=receipt['source_evidence'];owner=receipt['run_id']
            if not isinstance(proof,dict) or owner not in allowed:
                valid=False;continue
            key=(owner,proof.get('sourceMessageId'));event=users.get(key)
            if key in expected and expected[key]!=proof:valid=False
            expected[key]=proof;covered.add(owner)
            # 序号、epoch、历史落库状态和原文字节摘要均须相等；缺任一项不能声明完整。
            if (event is None or proof.get('historyRecorded') is not True
                    or proof.get('conversationEpoch')!=snapshot.scope.epoch
                    or proof.get('turnSequence')!=event.turn_seq
                    or hashlib.sha256(event.body.get('text','').encode('utf-8')).hexdigest()!=proof.get('bodySha256')):
                valid=False
        # 未在持久清单中的用户事件同样拒绝，避免删除回执后借剩余来源宣称完整。
        gap=(not valid or covered!=allowed or set(users)!=set(expected)
            or any(row.kind=='source_gap' for row in events))
    base=ContextSnapshot(scope=snapshot.scope,version=snapshot.version,active=snapshot.active,events=events,
        recent_from_seq=snapshot.recent_from_seq,source_gap=gap)
    result=project_facts(base)
    # 未完成事项只取当前在途run；历史推荐的终态run保留对象和条件，不恢复其旧确认。
    pending=tuple(row for row in result.pending if row.get('run_id')==run_id and
        row.get('status') not in {'succeeded','cancelled','failed'} and row.get('phase') not in {'succeeded','cancelled','failed','completed'})
    return result.model_copy(update={'pending':pending})


def selection_query_scope(snapshot,run_id,current_source_id,resolution):
    """给已隔离的同任务跟进补回唯一原查询门店范围；不生成确认或完整门店核验事实。

    只有旧run原文明确包含ID、实际套餐读取调用和成功结果成对存在才可复用。
    返回user_explicit来源绑定，后续业务工具仍核查资源；多范围、缺源、当前新ID或
    已有指代结果均不替换。调用方必须先按服务端task—run集合隔离snapshot。
    """
    import copy
    import re
    # 输入校验：失败/歧义的解析与不完整账本不能被范围继承掩盖，旧协议不调用此入口。
    if (not snapshot.active or snapshot.source_gap or resolution is None
            or resolution.get('status')!='not_needed' or resolution.get('bindings')):
        return resolution
    users={row.source_id:row for row in snapshot.events if row.kind=='user'}
    current=users.get(current_source_id)
    if current is None or current.run_id!=run_id:return resolution
    query=current.body.get('text','')
    # 本轮明确提供另一资源UUID时优先让原解析/抽槽处理，不把旧门店默认附到新目标。
    if re.search(r'(?<![A-Za-z0-9_-])[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}(?![A-Za-z0-9_-])',query):
        return resolution
    # 未解析排除同样代表用户范围待确认；不能为获得唯一候选而偷偷忽略它。
    if any(row.get('field')=='excluded_entity' and row.get('status') in {'active','unresolved'} for row in snapshot.constraints):
        return resolution
    by_ref={row.source_id+':'+str(row.event_seq):row for row in snapshot.events};scopes={}
    for result in snapshot.events:
        body=result.body
        if (result.kind!='tool_result' or result.run_id==run_id or body.get('validated') is not True
                or body.get('tool_name')!='list_deal_packages'):continue
        # 来源关联必须同时匹配run、输入来源、工具和查询目的；另一任务/另一次调用不能冒充证明。
        for ref in body.get('tool_call_refs',[]):
            call=by_ref.get(ref);original=users.get(result.source_id)
            if (call is None or original is None or call.kind!='tool_call'
                    or call.run_id!=result.run_id or original.run_id!=result.run_id
                    or call.source_id!=result.source_id or call.body.get('tool_name')!='list_deal_packages'
                    or call.body.get('intent')!='deal_recommendation' or call.body.get('purpose')!='query'):continue
            identifier=call.body.get('arguments',{}).get('storeId')
            if not isinstance(identifier,str) or not identifier:continue
            # 原文逐字ID是原查询范围的证据；工具参数本身或模型历史复制不能单独造用户选择。
            pattern=r'(?<![A-Za-z0-9_-])'+re.escape(identifier)+r'(?![A-Za-z0-9_-])'
            if re.search(pattern,original.body.get('text','')) is None:continue
            scopes.setdefault(identifier,[]).extend([original.source_id+':0',ref,result.source_id+':'+str(result.event_seq)])
    # 不按时间或列表排序选默认；同task曾有多个门店范围也必须重新明确对象。
    if len(scopes)!=1:return resolution
    identifier,refs=next(iter(scopes.items()))
    binding=dict(mention='',start=0,end=0,entity_key='store:'+identifier,resource_type='store',resource_id=identifier,
        source_refs=list(dict.fromkeys(refs)),goal_ref=None,excluded=False,provenance='user_explicit')
    return {**copy.deepcopy(resolution),'status':'resolved','bindings':[binding],'reasonCode':'same_task_query_scope'}
