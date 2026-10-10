"""类内目的和对象解释：只校验模型结构及来源，不承担第十四类意图识别。

依赖原槽位模型、十三类策略和固定上下文会话。模型提出一次候选，程序检查原文、
页面与已验证绑定，不从任意模型文本创造身份、确认、资格或工具成功事实。
"""
import copy
import math
from conversation.intent_policy import PURPOSES,OBJECT_FIELDS
from service.models import Slots
from conversation.models import validate_public


def validate_interpretation(value,query,context,intent,session):
    """返回 ready/conflict/invalid 及公开解释；失败不携带可执行目的或槽位。

    purpose_evidence 必须逐字来自本轮原句，历史写目的不能成为新一轮默认目的。
    confidence 仅作为低信号拒绝条件，不声称经过概率校准。
    """
    rejected=dict(status='invalid',purpose=None,slots={},objects=[],candidates=[],unsupported_conditions=[],turn_role=None)
    keys={'purpose','purpose_evidence','confidence','turn_role','slots','candidates','capability_gap','unsupported_conditions'}
    try:
        # 输入校验：精确字段阻止模型把确认布尔、凭证和新工具伪装成抽取结果。
        validate_public(value)
        if not isinstance(value,dict) or set(value)!=keys:return rejected
        purpose=value['purpose'];confidence=value['confidence'];evidence=value['purpose_evidence']
        if purpose not in PURPOSES.get(intent,set()):return rejected
        if type(confidence) not in (int,float) or not math.isfinite(confidence) or confidence<.95 or confidence>1:return rejected
        if not isinstance(evidence,str) or not evidence or evidence not in query:return rejected
        if value['turn_role'] not in {'new_task','answer','correction','control'} or type(value['capability_gap']) is not bool:return rejected
        if value['capability_gap'] and purpose!='unsupported':return rejected
        if not isinstance(value['candidates'],list) or len(value['candidates'])>8 or any(not isinstance(row,dict) for row in value['candidates']):return rejected
        conditions=value['unsupported_conditions']
        if not isinstance(conditions,list) or len(conditions)>8 or any(not isinstance(row,str) or not row or row not in query for row in conditions):return rejected
        slots=Slots.model_validate(value['slots']).model_dump(exclude_none=True)
        if slots.get('quantity') is not None:
            from conversation.facts import _explicit_number
            # 数量必须在原文有份/套单位；用餐人数或旧默认值不能被模型升级为购买数量。
            if not _explicit_number(query,'quantity',slots['quantity']):return rejected
        all_bindings=(session.resolution or {}).get('bindings',[])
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
                return {**rejected,'status':'conflict'}
            if named and named not in query and named!=page and named not in bound:return rejected
            if named and page and named!=page:return {**rejected,'status':'conflict'}
            if named and bound and named not in bound:return {**rejected,'status':'conflict'}
            resource=named or (next(iter(bound)) if len(bound)==1 else None) or page
            if resource:
                slots[field]=resource
                proof=bound.get(resource)
                objects.append(dict(resource_type=resource_type,resource_id=resource,goal_ref=None,
                    provenance='backend_verified' if proof else 'user_explicit',
                    source_refs=copy.deepcopy(proof['source_refs']) if proof else [str(session.current_source_id or 'current')+':0']))
        # 自由文本原因/投诉内容必须来自本轮原文；不会把模型改写作为用户授权内容。
        if any(slots.get(field) and slots[field] not in query for field in ('reason','subject','description')):return rejected
        return dict(status='ready',purpose=purpose,slots=slots,objects=objects,candidates=copy.deepcopy(value['candidates']),
            unsupported_conditions=conditions,turn_role=value['turn_role'],purpose_evidence=evidence)
    except (ValueError,TypeError,KeyError):return rejected
