"""确定性指代解析：只绑定可信公开对象、有效选择和唯一关联列表，不判断业务意图。

所有表达保持原文位置，否定作为排除保留。证据冲突或缺失时返回澄清状态；
不按模型完成时间、历史写动作或页面固定优先级猜对象，不产生交易授权。
"""
import copy,re
from conversation.models import ConversationScope
from conversation.presentation import SelectionRef,PresentationEvidence,select,associated


# 版本与输出一起记录，供影子评测和检查点核对；修改解析策略必须更新版本。
RESOLVER_VERSION='deterministic-context-r7'
# 这些词只定位引用及对象类型，不给原句分类或选择业务工具。
_TYPED={'这家店':('store',),'那家店':('store',),'这家':('store',),'那家':('store',),
    '刚才那家':('store',),'另一家':('store',),'这份套餐':('deal',),'那个套餐':('deal',),'这个套餐':('deal',),
    '这张团购券':('voucher',),'那张团购券':('voucher',),'这张优惠券':('coupon',),'那张优惠券':('coupon',),
    '这个订单':('order',),'那笔订单':('order',),'这笔订单':('order',),'这张券':('voucher','coupon')}
# 页码/日期/次数等后缀阻止整个序数匹配，并禁止回退截成更短数字；仅影响引用语法，不判断意图。
_REFERENCE=re.compile(r'第[0-9一二两三四五六七八九十百]+(?:个|家|项|份|张|笔|款)?(?:团购券|优惠券|门店|分店|餐厅|套餐|订单)?(?![0-9一二两三四五六七八九十百页天年月日轮次])|'+
    '|'.join(re.escape(word) for word in sorted(_TYPED,key=len,reverse=True))+r'|刚才那个|它们|这个|那个|它')


def ordinal(mention):
    """只解析一基列表序数一至一百；非法中文数字不缺省成另一个序号。"""
    match=re.fullmatch(r'第([0-9一二两三四五六七八九十百]+)(?:个|家|项|份|张|笔|款)?(?:团购券|优惠券|门店|分店|餐厅|套餐|订单)?',mention)
    if match is None:return None
    raw=match.group(1);digits={'一':1,'二':2,'两':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9}
    if raw.isascii() and raw.isdigit():value=int(raw)
    elif raw in digits:value=digits[raw]
    elif raw=='一百':value=100
    else:
        parts=re.fullmatch(r'([一二三四五六七八九])?十([一二三四五六七八九])?',raw)
        if parts is None:return None
        value=digits.get(parts.group(1),1)*10+digits.get(parts.group(2),0)
    return value if 1<=value<=100 else None


def _binding(entity,mention,start,end,excluded,goal_ref):
    """仅投影绑定所需身份与来源，绝不复制价格、状态、准备凭证或确认布尔。"""
    return dict(mention=mention,start=start,end=end,entity_key=entity['entity_key'],resource_type=entity['resource_type'],
        resource_id=entity['resource_id'],source_refs=list(entity['source_refs']),goal_ref=goal_ref,excluded=excluded)


def _negative(query,start):
    """在同一短句定位显式否定，避免跨逗号把后续替换目标也当作当前被排除对象。"""
    prefix=re.split(r'[，,。；;！？!?]',query[:start])[-1]
    return any(word in prefix for word in ('不要','不是','不选','别选','排除'))


def verified_candidates(snapshot):
    """只用当前 scope 内已有核验对象，展示证据补足公开身份，不从助手文本提取名称。"""
    entities={}
    for row in snapshot.entities:
        if row.get('provenance')=='backend_verified' and row.get('resource_id') and row.get('source_refs'):
            entities[row['entity_key']]=copy.deepcopy(row)
    for presentation in snapshot.presentations:
        try:proof=PresentationEvidence.model_validate({key:presentation[key] for key in PresentationEvidence.model_fields})
        except (ValueError,KeyError,TypeError):continue
        for identifier in proof.orderedIds:
            key=proof.resourceType+':'+identifier
            entities.setdefault(key,dict(entity_key=key,resource_type=proof.resourceType,resource_id=identifier,
                provenance='backend_verified',facts={},source_refs=[proof.sourceMessageId]))
            # 展示确实包含此身份才合并该来源；模型可引用已提供列表，不能借其他对象的来源。
            entities[key]['source_refs']=list(dict.fromkeys(entities[key]['source_refs']+[proof.sourceMessageId]))
    for focus in snapshot.focus:
        # 焦点来自已验证详情事实；身份、类型和键必须同时吻合，不因名称或完成时间合并。
        key=focus.get('entity_key');candidate=entities.get(key)
        if (candidate is not None and focus.get('resource_type')==candidate['resource_type']
                and focus.get('resource_id')==candidate['resource_id']
                and isinstance(focus.get('source_refs'),list) and all(isinstance(ref,str) and ref for ref in focus['source_refs'])):
            candidate['source_refs']=list(dict.fromkeys(candidate['source_refs']+focus['source_refs']))
    return list(entities.values())


def _earliest_verified_detail(snapshot,types,catalog,goal_ref):
    """从成对详情调用/结果确定最早对象；搜索、未核验结果或跨目标历史都不构成单独详情。

    来源只取实际工具结果，不把用户提到的ID或助手叙述当成后端核验。先查完整
    候选再处理排除，防止删除第一家后偷偷把第二家改称最早。没有明确类型则不猜。
    """
    if not types or goal_ref is not None:return None
    tools={'get_store_detail':('store','storeId'),'get_deal_detail':('deal','dealId'),'get_order_detail':('order','orderId')}
    by_ref={row.source_id+':'+str(row.event_seq):row for row in snapshot.events}
    by_key={row['entity_key']:row for row in catalog};details=[]
    for event in snapshot.events:
        body=event.body;tool=body.get('tool_name');definition=tools.get(tool)
        if event.kind!='tool_result' or body.get('validated') is not True or definition is None:continue
        kind,field=definition
        if kind not in types:continue
        # 必须能回到同scope中的原调用，且工具、参数目标与返回对象身份完全一致。
        calls=[by_ref[ref] for ref in body.get('tool_call_refs',[]) if ref in by_ref]
        identifiers={call.body.get('arguments',{}).get(field) for call in calls
            if call.kind=='tool_call' and call.run_id==event.run_id and call.body.get('tool_name')==tool}
        matched={row.get('entity_key') for row in body.get('objects',[]) if row.get('resource_type')==kind
            and row.get('resource_id') in identifiers and row.get('entity_key') in by_key}
        if len(matched)!=1:continue
        key=next(iter(matched));ref=event.source_id+':'+str(event.event_seq)
        if ref not in by_key[key]['source_refs']:continue
        details.append((event.turn_seq,event.event_seq,key,ref))
    if not details:return None
    # 以可信输入顺序而非完成时间排序；相同最早位置若对应不同对象，保留歧义。
    first=min((turn,seq) for turn,seq,_,_ in details)
    earliest=[row for row in details if row[:2]==first]
    if len({row[2] for row in earliest})!=1:return None
    chosen=earliest[0]
    return {**copy.deepcopy(by_key[chosen[2]]),'source_refs':[chosen[3]]}


def resolve(query,snapshot,selection=None,*,source_id=None,expected_types=(),goal_ref=None,expected_scope=None,relevant=True):
    """返回每个表达及整体状态；expected_types/范围来自可信调用方，不从历史动作推导。

    selection 是 Spring 已核验引用；source_id 为本轮可信来源，不能用最新完成事件猜。
    relevant=false 用于已确定的非业务目标，避免普通代词引发无关业务澄清。
    """
    if not isinstance(query,str):raise ValueError('解析原句必须是字符串')
    def result(status,bindings=(),mentions=(),candidates=(),reason=''):
        """统一安全输出；只有全部表达 resolved 才能作为完整绑定集合继续业务判断。"""
        return dict(status=status,bindings=list(bindings),mentions=list(mentions),candidates=list(candidates),
            clarification='请明确指的是哪一个对象或哪份列表。' if status in {'missing','ambiguous','conflict'} else None,
            contextVersion=snapshot.version,resolverVersion=RESOLVER_VERSION,reasonCode=reason)
    # 输入校验：先核对范围和有效性，异常范围不泄漏另一个用户的候选名称。
    if expected_scope is not None and ConversationScope.model_validate(expected_scope).key!=snapshot.scope.key:
        return result('conflict',reason='scope_mismatch')
    if not relevant:return result('not_needed',reason='nonbusiness_target')
    catalog=verified_candidates(snapshot);by_key={row['entity_key']:row for row in catalog}
    excluded_ids={row.get('value') for row in snapshot.constraints if row.get('status')=='active' and row.get('field')=='excluded_entity'
        and (goal_ref is None or row.get('goal_ref') in {None,goal_ref}) and isinstance(row.get('value'),str)}
    selected=None;linked=[]
    if selection is not None:
        try:
            ref=SelectionRef.model_validate(selection)
            linked=[row for row in snapshot.presentations if row['presentationId']==ref.presentationId and row['version']==ref.version]
            if len(linked)!=1:raise ValueError('引用不唯一或已过期')
            if ref.ordinal is not None:
                chosen=select(linked[0],selection);selected=by_key.get(chosen['resource_type']+':'+chosen['resource_id'])
                if selected is None:raise ValueError('缺核验对象')
        except (ValueError,KeyError,TypeError):return result('conflict',reason='invalid_selection')
    elif source_id is not None:linked=associated(snapshot.presentations,source_id)
    # 精确 ID 与表达各自保留 Unicode span；ASCII 标识边界防止短 ID 命中另一串标识内部。
    mentions=[]
    for row in catalog:
        pattern=r'(?<![A-Za-z0-9_-])'+re.escape(row['resource_id'])+r'(?![A-Za-z0-9_-])'
        for match in re.finditer(pattern,query):
            mentions.append(dict(start=match.start(),end=match.end(),text=match.group(),explicit=row))
    # 同一原文 span 命中不同资源类型时合并为歧义表达，不假装用户提到了两个对象。
    positions={}
    for row in mentions:positions.setdefault((row['start'],row['end']),[]).append(row)
    mentions=[]
    for rows in positions.values():
        row=rows[0]
        if len(rows)>1:row={**row,'explicit':None,'id_candidates':[item['explicit'] for item in rows]}
        mentions.append(row)
    for match in _REFERENCE.finditer(query):
        if not any(match.start()<row['end'] and match.end()>row['start'] for row in mentions):
            mentions.append(dict(start=match.start(),end=match.end(),text=match.group(),explicit=None))
    mentions.sort(key=lambda row:(row['start'],row['end']))
    positives=[row['explicit'] for row in mentions if row['explicit'] is not None and not _negative(query,row['start'])]
    if selected is not None and any(row['resource_type']==selected['resource_type'] and row['resource_id']!=selected['resource_id'] for row in positives):
        return result('conflict',reason='explicit_selection_conflict')
    if not mentions and selected is None:return result('not_needed',reason='no_reference')
    if not snapshot.active:return result('missing',reason='epoch_inactive')
    if not mentions:mentions=[dict(start=0,end=0,text='',explicit=selected)]
    bindings=[];outcomes=[];visible={}
    for mention in mentions:
        text=mention['text'];negative=_negative(query,mention['start'])
        # “最早/最初”要求时序来源，不能被当前详情焦点偷换；只检查同一分句中的引用前缀。
        # 这里只限制引用证据，不判断业务意图。明确ID或有效客户端选择仍按各自可信证据处理。
        prefix=re.split(r'[，,。；;！？!?]',query[:mention['start']])[-1]
        historical=any(word in prefix for word in ('最早','最初','第一次','一开始','起初','前面提到'))
        types=_TYPED.get(text,())
        if text.startswith('第'):
            # 序数后的明确名词是类型证据，不能只取数字后在另一类列表查同一序号。
            types=next((value for suffix,value in (('团购券',('voucher',)),('优惠券',('coupon',)),('套餐',('deal',)),
                ('订单',('order',)),('门店',('store',)),('分店',('store',)),('餐厅',('store',)),
                ('家',('store',)),('份',('deal',)),('款',('deal',)),('笔',('order',))) if text.endswith(suffix)),())
        types=types or tuple(expected_types)
        candidates=[row for row in catalog if (not types or row['resource_type'] in types) and row['resource_id'] not in excluded_ids]
        status='missing';reason='no_verified_candidate'
        if mention.get('id_candidates'):
            candidates=[row for row in mention['id_candidates'] if (not types or row['resource_type'] in types)
                and (negative or row['resource_id'] not in excluded_ids)]
        elif mention['explicit'] is not None:
            row=mention['explicit']
            candidates=[row] if (not types or row['resource_type'] in types) and (negative or row['resource_id'] not in excluded_ids) else []
        elif snapshot.source_gap:
            candidates=[];reason='source_gap'
        elif text.startswith('第'):
            number=ordinal(text)
            matching=[row for row in linked if not types or row['resourceType'] in types]
            if len(matching)>1:candidates=[];status='ambiguous';reason='multiple_associated_lists'
            elif len(matching)==1 and number is not None and number<=len(matching[0]['orderedIds']):
                proof=matching[0];key=proof['resourceType']+':'+proof['orderedIds'][number-1]
                row=by_key.get(key);candidates=[row] if row is not None and row['resource_id'] not in excluded_ids else []
            else:candidates=[];reason='missing_list_or_ordinal'
        elif text in {'刚才那个','另一家'} or (text=='刚才那家' and selected is not None
                and selected['resource_id'] in excluded_ids):
            # “另一家”和泛指“刚才那个”明确要求离开当前选择；同句已经排除当前门店后，
            # “刚才那家”也不能重新选回被排除对象。普通“刚才那家店”则在下一个分支
            # 使用 Spring 已核验的当前页面选择，不能把自然回指误解为寻找另一历史对象。
            if selected is not None:candidates=[row for row in candidates if row['entity_key']!=selected['entity_key']]
        elif (not negative and any(word in prefix for word in ('最早','最初','第一次','一开始','起初'))
                and any(word in prefix for word in ('单独','查询','查过','打开'))):
            earliest=_earliest_verified_detail(snapshot,types,catalog,goal_ref)
            if earliest is not None:
                if selected is not None and selected['entity_key']!=earliest['entity_key']:
                    candidates=[];status='conflict';reason='earliest_selection_conflict'
                elif earliest['resource_id'] in excluded_ids:
                    candidates=[];reason='earliest_object_excluded'
                else:candidates=[earliest]
            # 没有成对详情证据时仍保留所有可能候选，不能借当前焦点猜“最早”。
        elif selected is not None:
            candidates=[selected] if (not types or selected['resource_type'] in types) and (negative or selected['resource_id'] not in excluded_ids) else []
        elif len([row for row in linked if not types or row['resourceType'] in types])>1:
            # 本轮关联的多份列表相互冲突时，旧详情焦点没有权限替用户选一份列表。
            candidates=[];status='ambiguous';reason='multiple_associated_lists'
        elif len([row for row in positives if not types or row['resource_type'] in types])==1:
            candidates=[row for row in positives if not types or row['resource_type'] in types]
        elif not historical and (types or len({row['resource_type'] for row in candidates})==1):
            # 仅唯一类型详情焦点可缩小候选；泛指跨类型时不借某一详情屏蔽其他类别。
            keys={row['entity_key'] for row in candidates}
            focused=[row for row in snapshot.focus if row.get('entity_key') in keys and row.get('source_refs')]
            if len(focused)==1:
                candidates=[{**by_key[focused[0]['entity_key']], 'source_refs':list(dict.fromkeys(
                    by_key[focused[0]['entity_key']]['source_refs']+focused[0]['source_refs']))}]
        if len(candidates)==1 and text!='它们':
            status='resolved';row=candidates[0];bindings.append(_binding(row,text,mention['start'],mention['end'],negative,goal_ref))
            if negative:excluded_ids.add(row['resource_id'])
            reason='verified_unique_reference'
        elif len(candidates)>1:status='ambiguous';reason='multiple_verified_candidates'
        elif text=='它们':status='ambiguous';reason='plural_reference_requires_scope'
        for row in candidates:visible[row['entity_key']]=row
        outcomes.append(dict(mention=text,start=mention['start'],end=mention['end'],status=status,reasonCode=reason))
    # 任一未解析表达阻止整体执行，已解析排除项仍保留给事实模块，不能被当正向目标。
    overall=next((status for status in ('conflict','ambiguous','missing') if any(row['status']==status for row in outcomes)),'resolved')
    return result(overall,bindings,outcomes,list(visible.values()),'all_references_resolved' if overall=='resolved' else 'clarification_required')
