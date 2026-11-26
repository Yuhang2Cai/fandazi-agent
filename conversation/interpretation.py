"""类内目的和对象解释：核对模型结构/来源，并解析已有任务的确定字段，不识别新意图。

依赖原槽位模型、十三类策略和固定上下文会话。模型提出一次候选，程序检查原文、
页面与已验证绑定，不从任意模型文本创造身份、确认、资格或工具成功事实。
"""
import copy
import math
from conversation.intent_policy import PURPOSES,OBJECT_FIELDS
from service.models import Slots
from conversation.models import validate_public


def _exact_deal_budget(query):
    """匹配完整单份/单套预算上限句，返回金额分值及是否为显式纠正。

    三种固定次序覆盖“预算改为每份…”，“把单份预算改为…”和“套餐单份预算…”。
    每个分支都锚定整句、单位、上限词和句末标点；附加购买、第二目标、下限或裸金额
    均不命中，继续进入原严格模型校验。
    """
    import re
    from conversation.facts import budget_amount_cents
    amount=r'(?P<amount>(?:0|[1-9][0-9]{0,6})(?:\.[0-9]{1,2})?|[零一二两三四五六七八九十百千万]{1,16})'
    unit=r'(?:(?:每|单)(?:份|套)(?:套餐)?|套餐单(?:份|套))'
    budget=r'(?:的)?(?:预算|价格)?'
    upper=r'(?P<upper>控制在|上限(?:为|是)?|不超过|不高于|最多(?:花)?)?'
    ending=r'(?P<ending>以内|以下)?[。！？!?]?'
    correction=r'(?:改成|改为|调整为|调整成)'
    patterns=(
        (r'(?:把)?(?:预算|价格)'+correction+unit+budget+upper+amount+r'元'+ending,True),
        (r'(?:把)?'+unit+r'(?:的)?(?:预算|价格)'+correction+upper+amount+r'元'+ending,True),
        (unit+budget+upper+amount+r'元'+ending,False),
    )
    for pattern,is_correction in patterns:
        match=re.fullmatch(pattern,query)
        if match is None or not (match['upper'] or match['ending']):continue
        cents=budget_amount_cents(match['amount'])
        if cents is not None:return cents,is_correction
    return None


def exact_task_selection_filter(query,context,intent,session):
    """解析确定的售后只读目的、已核选择购买数量或同任务每份上限，未命中时交原模型。

    仅用于2.2已确定一级意图、已核展示或已有任务范围；不重新分类、不支持拼接指令，
    不处理自由文本或裸金额。确定结果仍交原解释/事实校验器，不能生成确认或执行授权。
    """
    import re
    # 两种确定路径都必须属于2.2任务会话，且本轮原句在当前可信来源中完整出现。
    if session.task_run_ids is None or session.snapshot.source_gap:return None
    current=[row for row in session.snapshot.events if row.kind=='user' and row.source_id==session.current_source_id]
    if len(current)!=1 or current[0].body.get('text')!=query:return None

    # 投诉/退款的完整状态查询在一级意图已确定后只表达只读目的。使用有限动词、所属短语、
    # 业务名词和状态结尾的整句语法；提交、申请或读写混合句无法整句匹配，继续走严格模型。
    read_targets={
        'complaint':r'(?:团购)?投诉(?:处理)?(?:结果|状态|进度)',
        'refund_after_sale':r'(?:团购)?退款(?:申请|处理)?(?:结果|状态|进度|资格|到哪一步)',
    }
    target=read_targets.get(intent)
    if target is not None:
        from intent.control_focus import focus_business_request
        # 与分类层复用同一任务控制句法；purpose_evidence 仍是完整原文中的连续后缀，
        # 不把裁剪结果写回账本，也不让控制前缀改变后续任务修订语义。
        read_text=focus_business_request(query)
        read_query=re.fullmatch(r'(?:(?:继续(?:刚才|之前)的话题)[，,])?(?:帮我)?(?:查询|查看|查一下|查)'
            r'(?:我(?:的|之前提交的)|之前提交的)?'+target+r'[。！？!?]?',read_text)
        if read_query is not None:
            # 这里只固定query和当前原句证据；投诉能力缺口由真实执行路径说明，不能伪造工单结果。
            value=dict(purpose='query',purpose_evidence=read_text,confidence=1.0,turn_role='new_task',slots={},
                candidates=[],capability_gap=True,unsupported_conditions=[])
            return validate_interpretation(value,query,context,intent,session)

    # Spring 已重查展示引用后，解析器会给“这个套餐”绑定唯一套餐。只有固定整句和1—99
    # 份数量进入确定路径；附加支付、其他对象、越界数量或缺绑定均继续由严格模型验证。
    purchase=re.fullmatch(r'购买这个套餐，数量(?P<quantity>[1-9][0-9]?)份[。！？!?]?',query)
    if intent=='group_buy_order' and purchase is not None:
        bindings=[row for row in (session.resolution or {}).get('bindings',[])
            if not row.get('excluded') and row.get('resource_type')=='deal'
            and isinstance(row.get('start'),int) and isinstance(row.get('end'),int)
            and query[row['start']:row['end']]=='这个套餐']
        if len(bindings)!=1:return None
        # 这里只准备购买目的和显式数量；套餐对象由下方统一来源校验从已核绑定投影。
        value=dict(purpose='purchase',purpose_evidence=query,confidence=1.0,turn_role='new_task',
            slots={'quantity':int(purchase['quantity'])},candidates=[],capability_gap=False,unsupported_conditions=[])
        return validate_interpretation(value,query,context,intent,session)

    # 金额快捷路径必须有同任务成功查询范围，不能把任意新任务金额变成已知选择限制。
    if intent!='deal_recommendation' or (session.resolution or {}).get('reasonCode')!='same_task_query_scope':return None
    # 完整句法负责单位、上限词和词序，金额转换保持十进制精度并拒绝非法中文数字。
    # 未命中不会局部提取金额，也不会改变原模型、置信门槛或工具授权策略。
    parsed=_exact_deal_budget(query)
    if parsed is None:return None
    cents,is_correction=parsed
    prior=[row for row in session.facts(intent)['constraints'] if row.get('field')=='budget_per_deal_cents']
    # 多个旧事实无法确定替换目标；明确纠正文案又没有旧事实时也必须交严格模型澄清。
    if len(prior)>1 or (is_correction and not prior):return None
    candidate=dict(field='budget_per_deal_cents',value=cents,raw=query,start=0,end=len(query),
        operation='replace' if prior else 'set',scope='current_run',confidence=1.0)
    if prior:candidate['supersedes']=prior[0]['fact_id']
    # 只固定明确的只读目的/字段，不携带任何交易确认；对象仍由已有来源绑定及后续工具核查。
    value=dict(purpose='query',purpose_evidence=query,confidence=1.0,turn_role='correction',slots={},
        candidates=[candidate],capability_gap=False,unsupported_conditions=[])
    return validate_interpretation(value,query,context,intent,session)


def interpretation_response_schema(intent):
    """返回当前意图的完整解释信封，用于模型提示，不代替后续语义和来源校验。

    轮次、目的、槽位及限制使用同一份既有契约；枚举缺失会诱使模型创造followup等值。
    置信度仍保留真实取值范围，不能靠提示要求模型虚报高分来跨过执行阈值。
    """
    from conversation.facts import ConstraintCandidate
    properties = dict(
        purpose={'type': 'string', 'enum': sorted(PURPOSES.get(intent, set()))},
        purpose_evidence={'type': 'string', 'minLength': 1},
        confidence={'type': 'number', 'minimum': 0, 'maximum': 1},
        turn_role={'type': 'string', 'enum': ['new_task', 'answer', 'correction', 'control']},
        slots=Slots.model_json_schema(),
        candidates={'type': 'array', 'maxItems': 8, 'items': ConstraintCandidate.model_json_schema()},
        capability_gap={'type': 'boolean'},
        unsupported_conditions={'type': 'array', 'maxItems': 8, 'items': {'type': 'string'}})
    # 只声明既有八字段，禁止模型将确认、身份或任意附加说明塞入解释信封。
    return dict(type='object', additionalProperties=False, required=list(properties), properties=properties)


def _same_waiting_object(session,query,intent,field,named,*,quantity=None):
    """核同run真实字段/购买确认停点原对象，只准省略冗余提议，不把旧槽位升级成核验对象。

    来源、当前原句、任务绑定和停点必须同时存在；历史其他run、普通查询和来源缺口
    均不能触发。返回True也不授予工具或确认权限，领域执行仍重查原对象和归属。
    """
    allowed={'refund_after_sale':{'reason'},'complaint':{'subject','description'}}
    # 购买确认修订只有本轮已校验份数且重复原套餐才适用；不能用纯继续、支付或新对象沿用旧来源。
    purchase_revision=(intent=='group_buy_order' and field=='dealId' and type(quantity) is int and quantity>0)
    if purchase_revision:allowed[intent]={'confirmation'}
    if (session.task_run_ids is None or session.run_id not in session.task_run_ids
            or session.snapshot.source_gap or intent not in allowed):return False
    current=[row for row in session.snapshot.events if row.kind=='user' and row.run_id==session.run_id
        and row.source_id==session.current_source_id and row.body.get('text')==query]
    if len(current)!=1:return False
    # 投影停点须回查同run真实pending事件，不能仅接受模型或内存构造的objects字段。
    stops=[row for row in session.snapshot.pending if row.get('run_id')==session.run_id
        and row.get('intent')==intent and row.get('status')==('waiting_confirmation' if purchase_revision else 'waiting_input')
        and row.get('business_phase') in allowed[intent] and row.get('object_provenance')=='unverified_slots']
    if len(stops)!=1 or stops[0].get('objects',{}).get(field)!=named:return False
    stop=stops[0]
    return any(row.kind=='pending' and row.run_id==session.run_id and row.turn_seq<current[0].turn_seq
        and row.source_id+':'+str(row.event_seq) in stop.get('source_refs',[])
        and row.body.get('objects',{}).get(field)==named and row.body.get('business_phase')==stop['business_phase']
        for row in session.snapshot.events)


def validate_interpretation(value,query,context,intent,session):
    """返回 ready/conflict/invalid 及公开解释；失败不携带可执行目的或槽位。

    purpose_evidence 必须逐字来自本轮原句，历史写目的不能成为新一轮默认目的。
    confidence 仅作为低信号拒绝条件，不声称经过概率校准。
    """
    rejected=dict(status='invalid',purpose=None,slots={},objects=[],candidates=[],unsupported_conditions=[],turn_role=None)
    def reject(code):
        """只返回程序指定原因码，不保留模型原始响应或异常文本，方便定位安全拒绝。"""
        return {**rejected, 'reasonCode': code}
    keys={'purpose','purpose_evidence','confidence','turn_role','slots','candidates','capability_gap','unsupported_conditions'}
    try:
        # 输入校验：精确字段阻止模型把确认布尔、凭证和新工具伪装成抽取结果。
        if not isinstance(value,dict) or set(value)!=keys:return reject('invalid_fields')
        validate_public(value)
        purpose=value['purpose'];confidence=value['confidence'];evidence=value['purpose_evidence']
        if purpose not in PURPOSES.get(intent,set()):return reject('invalid_purpose')
        if type(confidence) not in (int,float) or not math.isfinite(confidence) or confidence<.95 or confidence>1:return reject('low_confidence')
        if not isinstance(evidence,str) or not evidence or evidence not in query:return reject('purpose_evidence_not_in_query')
        if value['turn_role'] not in {'new_task','answer','correction','control'}:return reject('invalid_turn_role')
        if type(value['capability_gap']) is not bool:return reject('invalid_capability_gap')
        # 查询目的与读取能力是两个维度：缺少部分状态信息不会把查询升级为申请或变成歧义。
        # 缺口只作观测，不能扩大任何工具集合；准备、提交、支付遇到缺口仍停止，防止不完整写流程。
        if value['capability_gap'] and purpose not in {'query','explain','chat','unsupported'}:
            return reject('capability_purpose_conflict')
        if not isinstance(value['candidates'],list) or len(value['candidates'])>8 or any(not isinstance(row,dict) for row in value['candidates']):return reject('invalid_candidates')
        # excluded_entity 只表示独立指代解析器已经核验的排除对象。模型若把“参考这家店”
        # 或“不要扩大范围”等正向/范围文字伪造成排除实体，会把合法查询错误变成硬澄清；
        # 因此候选值还必须命中解析器的 excluded 绑定，模型自身不能创造对象身份。
        all_bindings=(session.resolution or {}).get('bindings',[])
        excluded_binding_values={row.get('resource_id') for row in all_bindings if row.get('excluded')}
        candidates=[]
        for candidate in value['candidates']:
            raw=candidate.get('raw')
            if (candidate.get('field')=='excluded_entity' and isinstance(raw,str)
                    and (not any(word in raw for word in ('不要','不选','不看','别','排除','剔除'))
                        or candidate.get('value') not in excluded_binding_values)):
                continue
            normalized=copy.deepcopy(candidate)
            # 品类是只读推荐过滤条件；模型若按字节或闭区间给错位置，但 raw/value 是本轮唯一同一子串，
            # 程序可安全重算Python Unicode半开区间。重复原文、纠正、目标范围和其他字段仍保持严格拒绝。
            if (intent in {'store_recommendation','deal_recommendation'} and purpose=='query'
                    and candidate.get('field')=='category' and candidate.get('operation')=='set'
                    and candidate.get('scope')=='current_run' and candidate.get('goal_ref') is None
                    and candidate.get('supersedes') is None and isinstance(raw,str) and raw
                    and candidate.get('value')==raw and query.count(raw)==1):
                normalized['start']=query.index(raw);normalized['end']=normalized['start']+len(raw)
            candidates.append(normalized)
        conditions=value['unsupported_conditions']
        if not isinstance(conditions,list) or len(conditions)>8 or any(not isinstance(row,str) or not row or row not in query for row in conditions):return reject('unsupported_condition_not_in_query')
        slots=Slots.model_validate(value['slots']).model_dump(exclude_none=True)
        # 城市值只能来自当前文字或可信页面；历史详情中的隐藏目录码不等于用户本轮指定城市。
        # 不建立未经后端核实的城市名称→代码映射，非法值仍拒绝，原句与模型候选均不自动改写。
        city=slots.get('cityCode')
        if city and city not in query and city!=context.get('cityCode'):return reject('city_without_current_evidence')
        if slots.get('quantity') is not None:
            from conversation.facts import _explicit_number
            # 数量必须在原文有份/套单位；用餐人数或旧默认值不能被模型升级为购买数量。
            if not _explicit_number(query,'quantity',slots['quantity']):return reject('quantity_without_unit_evidence')
        bindings=[row for row in all_bindings if not row.get('excluded')]
        objects=[]
        # 对象规范化：模型 ID 只在原句、页面或受控解析内出现才可用于只读查证。
        # 明确语言与页面冲突不能用页面覆盖；准备/提交还须后续真实工具核验。
        for field,resource_type in OBJECT_FIELDS.items():
            named=slots.get(field);page=context.get({'storeId':'selectedStoreId','dealId':'selectedDealId'}.get(field,''))
            bound={row['resource_id']:row for row in bindings if row['resource_type']==resource_type}
            # 模型省略ID并不消除语言/页面冲突；排除对象也不能通过页面选择重新入槽。
            excluded={row['resource_id'] for row in all_bindings if row.get('excluded') and row['resource_type']==resource_type}
            if named in excluded or page in excluded or page and bound and page not in bound:
                return {**reject('object_conflict'),'status':'conflict'}
            if named and named not in query and named!=page and named not in bound:
                if _same_waiting_object(session,query,intent,field,named,quantity=slots.get('quantity')):
                    # 字段回答/份数修订曾重复抄写原对象；删除抽取结果冗余ID，原状态槽位原样保留。
                    # 不构造objects或backend_verified证明，之后仍由本人券读取和准备工具重新核验。
                    slots.pop(field);named=None
                else:return reject('object_without_evidence')
            if named and page and named!=page:return {**reject('object_conflict'),'status':'conflict'}
            if named and bound and named not in bound:return {**reject('object_conflict'),'status':'conflict'}
            resource=named or (next(iter(bound)) if len(bound)==1 else None) or page
            if resource:
                slots[field]=resource
                proof=bound.get(resource)
                objects.append(dict(resource_type=resource_type,resource_id=resource,goal_ref=None,
                    # 任务范围继承只证明用户明确选过该查询范围，不冒充完整资源详情核验。
                    provenance=proof.get('provenance','backend_verified') if proof else 'user_explicit',
                    source_refs=copy.deepcopy(proof['source_refs']) if proof else [str(session.current_source_id or 'current')+':0']))
        # 初次对象 ID 已由 slots→objects 的独立来源校验覆盖，不再把模型重复生成的 *_id set
        # 候选当作业务限制。这样可避免重复候选的错位 span 阻塞合法查询；replace/remove/exclude、
        # 带 supersedes 或目标范围候选仍保留，继续承担纠正、撤销和目标隔离语义。
        object_candidates={'store_id':'store','deal_id':'deal','order_id':'order','voucher_id':'voucher','coupon_id':'coupon'}
        verified={(row['resource_type'],row['resource_id']) for row in objects}
        candidates=[candidate for candidate in candidates if not (
            candidate.get('field') in object_candidates and candidate.get('operation')=='set'
            and candidate.get('scope')=='current_run' and candidate.get('goal_ref') is None
            and candidate.get('supersedes') is None
            and (object_candidates[candidate['field']],candidate.get('value')) in verified)]
        # 自由文本原因/投诉内容必须来自本轮原文；不会把模型改写作为用户授权内容。
        if any(slots.get(field) and slots[field] not in query for field in ('reason','subject','description')):return reject('free_text_not_in_query')
        return dict(status='ready',purpose=purpose,slots=slots,objects=objects,candidates=candidates,
            unsupported_conditions=conditions,turn_role=value['turn_role'],purpose_evidence=evidence,
            capability_gap=value['capability_gap'])
    except (ValueError,TypeError,KeyError):return reject('invalid_structure')
