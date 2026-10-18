"""必要事实转换：后端公开对象、原文限制候选、纠正及真实运行停点。

后端对象先经原工具 Schema 校验再脱敏；模型候选只在原文、类型、作用域、引用
和冲突检查后进入派生状态。结构检查不等于证明全部自然语言语义，原句始终保留。
"""
import copy
import hashlib
import re
from decimal import Decimal,InvalidOperation
from typing import Any,Literal
from pydantic import BaseModel,ConfigDict,Field,ValidationError
from conversation.models import PRIVATE_KEYS,canonical,validate_public
from service.contracts import Contracts


# 字段口径分别定义，人数和购买份数、人均预算和总预算禁止相互自动转换。
INTEGER_FIELDS=frozenset({"budget_per_person_cents","budget_total_cents","budget_per_deal_cents","party_size","quantity"})
TEXT_FIELDS=frozenset({"category","city_code","reason","subject","description","topic","tone","excluded_entity",
                       "store_id","deal_id","order_id","voucher_id","coupon_id","date_rule","time_rule"})
CONFIRMATION_FIELDS=frozenset({"quantity","reason","subject","description","store_id","deal_id","order_id","voucher_id"})
# 十三类对外注入对象的上限，实际调用仍需 purpose、目标和阶段的独立工具门控。
INTENT_RESOURCE_TYPES={"greeting":set(),"chitchat":set(),"out_of_scope":set(),"faq":set(),
    "store_recommendation":{"store"},"deal_recommendation":{"store","deal"},"store_info":{"store"},
    "review_query":{"store","deal"},"group_buy_order":{"store","deal","quote","order","voucher"},
    "coupon":{"store","deal","coupon"},"refund_after_sale":{"voucher","order","refund_request"},
    "complaint":{"order","store","complaint"},"composite":{"store","deal","order","voucher","coupon","quote","refund_request","complaint"}}
# 限制也按类内目标过滤，不把旧购买数量或退款正文默认注入新的优惠券查询。
INTENT_FIELDS={"greeting":set(),"chitchat":{"topic","tone"},"out_of_scope":set(),"faq":{"topic","tone"},
    "store_recommendation":{"category","city_code","budget_per_person_cents","budget_total_cents","party_size","excluded_entity","date_rule","time_rule"},
    "deal_recommendation":{"category","city_code","budget_per_person_cents","budget_total_cents","budget_per_deal_cents","party_size","store_id","deal_id","excluded_entity","date_rule","time_rule"},
    "store_info":{"store_id","date_rule","time_rule"},"review_query":{"store_id","deal_id","topic","date_rule"},
    "group_buy_order":{"store_id","deal_id","order_id","voucher_id","quantity","date_rule","time_rule"},
    "coupon":{"store_id","deal_id","coupon_id","date_rule"},"refund_after_sale":{"voucher_id","order_id","reason"},
    "complaint":{"order_id","store_id","subject","description"},"composite":INTEGER_FIELDS|TEXT_FIELDS}


def budget_amount_cents(raw):
    """把严格金额词法转换为分；支持十进制阿拉伯数字和常用中文整数。

    参数 ``raw`` 必须是金额中的纯数字部分。返回正整数分值；非法连续数字、单位倒序、
    重复“万”、零额或超过原七位元上限时返回 ``None``。调用方仍须先核对预算口径、
    单位和完整原文，不能只凭本函数的数值结果生成业务限制。
    """
    if not isinstance(raw,str) or not raw:return None
    if raw.isascii():
        try:value=Decimal(raw)
        except InvalidOperation:return None
        cents=value*100
        # 保持原规则的两位小数和七位整数边界，避免静默四舍五入或扩大可接受范围。
        if value<=0 or value>=10_000_000 or cents!=cents.to_integral_value():return None
        return int(cents)
    digits={'零':0,'一':1,'二':2,'两':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9}
    units={'十':10,'百':100,'千':1000}
    total=section=number=0;last_unit=10_000;pending_digit=False;zero_separator=False;seen_wan=False
    for character in raw:
        if character in digits:
            digit=digits[character]
            # 中文整数不接受“一二”式连续数码；零只充当单位之间的占位符。
            if pending_digit:return None
            if digit==0:
                if section==0 and total==0 or zero_separator:return None
                zero_separator=True;number=0;pending_digit=False
            else:
                number=digit;pending_digit=True
            continue
        if character in units:
            unit=units[character]
            # 同一万段内单位必须严格递减；只有段首“十”允许省略前导“一”。
            if unit>=last_unit:return None
            if not pending_digit:
                if unit!=10 or section!=0 or zero_separator:return None
                number=1
            section+=number*unit;number=0;pending_digit=False;zero_separator=False;last_unit=unit
            continue
        if character=='万':
            # “万”只允许出现一次，且前段必须形成非零整数；后段重新按千百十递减。
            if seen_wan or section+number<=0:return None
            total=(section+number)*10_000;section=number=0;pending_digit=False;zero_separator=False
            last_unit=10_000;seen_wan=True;continue
        return None
    # “一百五”“一万五”存在 105/150、10005/15000 歧义，严格证据只接受带零占位
    # 或继续写明十/百/千单位的形式；单个中文数字仍是明确整数。
    if pending_digit and (section>0 or total>0) and last_unit>10 and not zero_separator:return None
    value=total+section+number
    return value*100 if 0<value<10_000_000 else None


def public_copy(value):
    """递归去除明确私有键，完整保留其他公开正文；不使用字符串截断生成假的业务事实。"""
    if isinstance(value,dict):return {key:public_copy(item) for key,item in value.items() if key not in PRIVATE_KEYS}
    if isinstance(value,list):return [public_copy(item) for item in value]
    return copy.deepcopy(value)


def public_tool_result(name,result,source_ref,turn_seq):
    """校验真实工具结果并登记公开对象；不完整结构抛 ValueError，不把用户提及当工具证据。"""
    Contracts().tool_output(name,result)
    public=public_copy(result)
    objects=[]

    def register(resource_type,row,id_field):
        """只有对应工具公开结构里的真实标识才登记，关联 ID 不自动生成另一类资源事实。"""
        resource_id=row.get(id_field)
        if not isinstance(resource_id,str) or not resource_id:return
        objects.append(dict(entity_key=resource_type+":"+resource_id,resource_type=resource_type,resource_id=resource_id,
            facts=copy.deepcopy(row),source_refs=[source_ref],observed_turn=turn_seq,provenance="backend_verified"))

    # 列表/详情逐项转换保持类别，不把订单、购买券、优惠券或报价放进同一 ID 槽位。
    for plural,singular,id_field in (("stores","store","publicId"),("deals","deal","publicId"),
            ("orders","order","orderId"),("vouchers","voucher","publicId"),("coupons","coupon","couponId")):
        rows=public.get(plural,[]) if isinstance(public.get(plural),list) else []
        if isinstance(public.get(singular),dict):rows=[*rows,public[singular]]
        for row in rows:
            register(singular,row,id_field)
            if singular=="order":
                for voucher in row.get("vouchers",[]):register("voucher",voucher,"publicId")
    if name=="create_purchase_quote":register("quote",public,"quoteId")
    elif name in {"create_group_buy_order","pay_mock_order"}:register("order",public,"orderId")
    elif name=="request_refund":register("refund_request",public,"requestId")
    elif name=="submit_complaint":register("complaint",public,"ticketId")
    validate_public(public)
    return dict(tool_name=name,data=public,objects=objects,validated=True,source_refs=[source_ref])


def user_mention(name,source_ref):
    """没有核验 ID 的名称只作为用户提及保存，不能获得 backend_verified 标记。"""
    return dict(name=name,resource_id=None,provenance="user_mentioned",source_refs=[source_ref])


class ConstraintCandidate(BaseModel):
    """模型提出的候选结构；原文位置用 Python Unicode 索引，目标范围必须明确。"""
    model_config=ConfigDict(extra="forbid",strict=True)
    # 提示Schema必须列出真实蛇形字段；运行时仍由validate_candidate拒绝未知字段，保留原失败证据。
    field: str=Field(json_schema_extra={'enum':sorted(INTEGER_FIELDS|TEXT_FIELDS)})
    value: Any
    raw: str
    start: int=Field(ge=0)
    end: int=Field(ge=1)
    operation: Literal["set","replace","remove","exclude"]
    scope: Literal["current_goal","current_run"]
    confidence: float=Field(ge=0,le=1)
    goal_ref: str|None=None
    supersedes: str|None=None


def _explicit_number(raw,field,value,prior=None):
    """校验金额/人数/份数的原文数值与单位，不能仅凭正确 span 就接受模型编造的数值。

    此处只检查候选字段证据，不识别意图。省略预算口径时仅合法纠正的已知目标可
    继承原口径；首次“预算80”保持未解析。中文人数/份数覆盖一至九十九。
    """
    number=r"(\d+(?:\.\d{1,2})?|[零一二两三四五六七八九十百千万]+)"
    amount_prefix={"budget_per_person_cents":r"人均","budget_total_cents":r"总(?:预算|价|费用)",
                   "budget_per_deal_cents":r"每(?:份|套)(?:预算|价格)?"}
    if field in amount_prefix:
        pattern=amount_prefix[field]+r"\s*(?:不超过|最多|改成|改为|预算|为|是|≤)?\s*"+number+r"\s*元"
        if field=='budget_per_deal_cents':
            # 本轮自然预算实际被拒：每份与金额之间含“套餐的预算控制在”等确定连接词。
            # 只扩展同一口径的有限语法，不使用任意文本通配，不能跨逗号或总预算取别处金额；
            # 仍要求明确每份/每套、同一原文数值、元单位及下游元分一致校验，不识别业务意图。
            unit=r"(?:(?:每|单)(?:份|套)(?:套餐)?|套餐单(?:份|套))"
            upper=r"(?:控制在|上限(?:为|是)?|(?:要)?(?:不超过|不高于|低于)|最多(?:花)?|为|是|≤)?"
            correction=r"(?:改成|改为|调整为|调整成)"
            patterns=(
                r"(?:把)?(?:预算|价格)"+correction+unit+r"(?:的)?(?:预算|价格)?\s*"+upper+r"\s*"+number+r"\s*元",
                r"(?:把)?"+unit+r"(?:的)?(?:预算|价格)"+correction+r"\s*"+upper+r"\s*"+number+r"\s*元",
                unit+r"(?:的)?(?:预算|价格)?\s*"+upper+r"\s*"+number+r"\s*元",
            )
            matches=[match for candidate in patterns for match in re.findall(candidate,raw)]
        else:matches=re.findall(pattern,raw)
    else:
        pattern=number+(r"\s*(?:个)?人" if field=="party_size" else r"\s*(?:份|套)")
        matches=re.findall(pattern,raw)
    if not matches and prior is not None and field in amount_prefix:
        matches=re.findall(r"改(?:成|为)\s*"+number+r"\s*元",raw)
    digits={"一":1,"二":2,"两":2,"三":3,"四":4,"五":5,"六":6,"七":7,"八":8,"九":9}
    for match in matches:
        try:
            if field in amount_prefix:
                cents=budget_amount_cents(match)
                if cents==value:return True
                continue
            if match.isascii():parsed=Decimal(match)
            elif "十" in match:
                left,_,right=match.partition("十")
                # 多个“十”或多位前后缀不是一至九十九的合法中文数，不允许默认值修复脏候选。
                if match.count("十")!=1 or (left and left not in digits) or (right and right not in digits):continue
                parsed=Decimal(digits.get(left,1)*10+digits.get(right,0))
            else:parsed=Decimal(digits.get(match,-1))
            if parsed==value:return True
        except InvalidOperation:continue
    return False


def validate_candidate(query,candidate,source_ref,existing,goal_refs=(),entities=(),*,typed_field=None):
    """校验限制/纠正候选；失败保留原文 unresolved，不覆盖已有值，不产生交易授权。

    参数 existing 为已有事实，goal_refs/实体来自同一快照。高置信度只是候选筛选，
    typed_field仅由已核验字段停点的调用方传入；重放端仍重新核验停点，模型候选不能自报。
    不能替代后续实时资格校验。自然语言无法程序证明的部分在质量评测中独立核验。
    """
    raw=public_copy(candidate) if isinstance(candidate,dict) else {}
    result=dict(fact_id="fact-"+hashlib.sha256(canonical([source_ref,raw]).encode()).hexdigest()[:24],
                source_text=query,source_refs=[source_ref],status="unresolved",reason="invalid_candidate")
    try:
        item=ConstraintCandidate.model_validate(candidate)
        validate_public(item.value)
    except (ValueError,ValidationError,TypeError):return result
    result.update(item.model_dump())
    # 输入证据必须逐字存在，索引和 raw 同时核对；禁止用改写后的文字伪造出处。
    if item.end>len(query) or query[item.start:item.end]!=item.raw:
        result["reason"]="invalid_span";return result
    if item.field not in INTEGER_FIELDS|TEXT_FIELDS:
        result["reason"]="unknown_field";return result
    if item.confidence<0.95 or (item.goal_ref is not None and item.goal_ref not in goal_refs):
        result["reason"]="uncertain_scope_or_semantics";return result
    if item.field in INTEGER_FIELDS and (type(item.value) is not int or item.value<=0):
        result["reason"]="invalid_unit_or_type";return result
    if item.field in TEXT_FIELDS and (not isinstance(item.value,str) or not item.value.strip()):
        result["reason"]="invalid_text_value";return result
    object_fields={"excluded_entity","store_id","deal_id","order_id","voucher_id","coupon_id"}
    if item.operation!="remove" and item.field in TEXT_FIELDS-object_fields and item.value not in item.raw:
        result["reason"]="text_value_not_in_span";return result
    if item.field=="quantity" and item.value>100:
        result["reason"]="quantity_out_of_range";return result
    prior=next((row for row in existing if row.get("fact_id")==item.supersedes),None)
    if item.operation=="remove":
        # 撤销继承被引用事实的旧值，不要求用户再重复数值；但必须明示撤销及其字段或原值。
        labels={"budget_per_person_cents":("人均",),"budget_total_cents":("总预算","总价","总费用"),
                "budget_per_deal_cents":("每份","每套"),"party_size":("人数",),"quantity":("份数","数量",)}
        targets=labels.get(item.field,(str(item.value),))
        if prior is None or prior.get("value")!=item.value or not any(word in item.raw for word in ("取消","撤销","不再限制")) or not any(word in item.raw for word in targets):
            result["reason"]="unresolved_removal_target";return result
    elif item.field in INTEGER_FIELDS and not _explicit_number(item.raw,item.field,item.value,prior) and not (
            typed_field=='quantity' and item.field=='quantity' and item.scope=='current_run' and item.goal_ref is None
            and item.raw==query and query.isascii() and query.isdecimal() and 1<=int(query)<=99 and int(query)==item.value):
        # 类型字段只由调用方已核验的同run数量停点传入；其余数字仍须原文明确单位，禁止模型自报类型绕过。
        result["reason"]="value_not_grounded_in_span";return result
    # 否定可能是否定目标、限制或整项操作；无法确定时不把正向 set 生效。
    negative=any(word in item.raw for word in ("不要","不看","不吃","别","取消","撤销","排除"))
    # 已核验文本停点的首次完整回答属于内容，取消预约等叙述不是撤销限制命令。
    # 只有调用方给出同名类型且完整原文/值/当前run范围一致时适用；模型不能自行声明此资格。
    typed_text=(typed_field in {'reason','subject','description'} and item.field==typed_field
        and item.operation=='set' and item.scope=='current_run' and item.goal_ref is None
        and item.raw==query and item.value==query and item.start==0 and item.end==len(query))
    if negative and item.operation=="set" and not typed_text:
        result["reason"]="unresolved_negative_scope";return result
    if item.field in object_fields:
        expected_type=None if item.field=="excluded_entity" else item.field.removesuffix("_id")
        eligible=[row for row in entities if row.get("provenance")=="backend_verified"
                  and (expected_type is None or row.get("resource_type")==expected_type)]
        target=next((row for row in eligible if row.get("resource_id")==item.value),None)
        if target is None:
            result["reason"]="unverified_object";return result
        named=[row for row in eligible if any(row.get("facts",{}).get(key) and row["facts"][key] in item.raw
               for key in ("name","title","dealTitle"))]
        if item.value not in item.raw and not (len(named)==1 and named[0]["resource_id"]==item.value):
            # 代词和多对象角色交给独立解析器，候选抽取不能在已知对象中任意选一个来生效。
            result["reason"]="object_reference_requires_resolution";return result
    if item.operation in {"replace","remove"}:
        if prior is None or prior.get("status")!="active" or prior.get("field")!=item.field or prior.get("scope")!=item.scope or prior.get("goal_ref")!=item.goal_ref:
            result["reason"]="missing_or_conflicting_target";return result
    elif item.supersedes:
        result["reason"]="invalid_supersedes";return result
    elif item.operation=="set" and any(row.get("status")=="active" and row.get("field")==item.field
            and row.get("scope")==item.scope and row.get("goal_ref")==item.goal_ref and row.get("value")!=item.value for row in existing):
        result["reason"]="correction_target_required";return result
    result.update(status="active",reason="validated_structure",invalidates_confirmation=item.field in CONFIRMATION_FIELDS)
    return result


def public_pending(state,source_ref):
    """只从实际运行检查点提取停点，区分 run 终态和每个 DAG 用户目标是否完成。"""
    status=state.get("status","running")
    run_complete=status in {"succeeded","cancelled","failed"}
    phase="completed" if run_complete else status if status in {"waiting_input","waiting_confirmation"} else "running"
    goals=[];plan=state.get("plan",{});completed=state.get("completedTasks",{})
    for goal in plan.get("goals",[]):
        tasks=[task for task in plan.get("tasks",[]) if goal.get("goal_id") in task.get("goal_ids",[])]
        done=goal.get("disposition")=="planned" and bool(tasks) and all(task["task_id"] in completed for task in tasks)
        goals.append(dict(goal_id=goal["goal_id"],disposition=goal.get("disposition"),complete=done))
    objects={key:value for key,value in state.get("slots",{}).items() if key in {"storeId","dealId","orderId","voucherId"}}
    return dict(run_id=state["runId"],intent=state.get("intent"),phase=phase,business_phase=state.get("phase"),status=status,
                action_version=state.get("actionVersion",1),objects=objects,object_provenance="unverified_slots",goals=goals,
                run_complete=run_complete,goal_complete=all(goal["complete"] for goal in goals) if goals else status=="succeeded",
                inFlightWrite=state.get("inFlightWrite"),source_refs=[source_ref])


def facts_for_intent(snapshot,intent):
    """返回类内事实视图上限，问候/闲聊/帮助不注入旧私有交易停点，未知标签拒绝。"""
    if intent not in INTENT_RESOURCE_TYPES:raise ValueError("未知意图规则")
    types=INTENT_RESOURCE_TYPES[intent]
    nonbusiness=intent in {"greeting","chitchat","faq","out_of_scope"}
    entities=[row for row in snapshot.entities if row.get("resource_type") in types]
    constraints=[row for row in snapshot.constraints if row.get("status")=="active" and row.get("field") in INTENT_FIELDS[intent]]
    pending=[] if nonbusiness else [row for row in snapshot.pending if row.get("intent")==intent or intent=="composite"]
    corrections=[row for row in snapshot.corrections if row.get("status")=="active" and row.get("field") in INTENT_FIELDS[intent]]
    return copy.deepcopy(dict(entities=entities,constraints=constraints,corrections=corrections,pending=pending))
