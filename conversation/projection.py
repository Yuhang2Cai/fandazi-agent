"""事件事实投影：按可信输入顺序重放，只追加纠正关系，保留原文和未解析候选。

此模块是纯本地转换，可在工作版本事务内执行；不调用模型、工具或长期偏好写入。
"""
import copy
from conversation.facts import validate_candidate


def project_facts(snapshot):
    """从原始事件重建四类必要事实；晚到旧轮不覆盖新轮，助手自由文本不能造对象或停点。"""
    entities={};constraints=[];corrections=[];pending={};queries={};presentations=[];focus={}
    ordered=sorted(snapshot.events,key=lambda row:(row.turn_seq,row.event_seq,row.source_id))
    for event in ordered:
        source_ref=event.source_id+":"+str(event.event_seq)
        body=event.body
        if event.kind=="user":queries[event.source_id]=body.get("text","")
        elif event.kind=="tool_result" and body.get("validated") is True:
            # 对象注册只接受统一工具结果转换器产生的受控公开项，不解析助手文本中的 JSON。
            for row in body.get("objects",[]):
                if row.get("provenance")!="backend_verified" or not row.get("resource_id"):continue
                key=row["entity_key"]
                previous=entities.get(key,{})
                entities[key]={**copy.deepcopy(row),"source_refs":list(dict.fromkeys(previous.get("source_refs",[])+row["source_refs"]))}
            # 列表不自动创建唯一焦点；仅详情工具的主资源可形成该类型话题。
            target_type={'get_store_detail':'store','get_deal_detail':'deal','get_order_detail':'order'}.get(body.get('tool_name'))
            if target_type:
                current=focus.get(target_type,[])
                if current and current[0]['turn_seq']<event.turn_seq:current=[]
                for row in body.get('objects',[]):
                    if row.get('resource_type')!=target_type or row.get('provenance')!='backend_verified':continue
                    # 同一输入轮的两个目标各自保留，不能让后完成详情抢占全局焦点。
                    if not any(item['entity_key']==row['entity_key'] for item in current):
                        current.append(dict(entity_key=row['entity_key'],resource_type=target_type,resource_id=row['resource_id'],
                            source_refs=[source_ref],turn_seq=event.turn_seq))
                focus[target_type]=current
        elif event.kind in {"constraint","correction"}:
            # 原句来自该来源实际用户事件；候选不能自行上传另一份“原文”绕过 span 核验。
            query=queries.get(event.source_id,"")
            goal_refs=tuple(goal["goal_id"] for item in pending.values() for goal in item.get("goals",[]))
            user_ref=event.source_id+":0"
            stop=pending.get(event.run_id,{})
            # 重放不信任已保存validation：必须再次找到同run先前真实数量停点；其他run/自由文本字段均不授予裸数字单位。
            typed=('quantity' if body.get('typedField')=='quantity' and stop.get('intent')=='group_buy_order'
                and stop.get('status')=='waiting_input' and stop.get('business_phase')=='quantity' else None)
            # 文本类型也须回查同run真实字段停点；保存过的validation和typedField本身不是授权证据。
            # 因此投诉正文中的取消叙述可原文保留，缺停点或跨意图不能借类型标记绕过否定校验。
            text_fields={'refund_after_sale':{'reason'},'complaint':{'subject','description'}}
            proposed=body.get('typedField')
            if (proposed in text_fields.get(stop.get('intent'),set()) and stop.get('status')=='waiting_input'
                    and stop.get('business_phase')==proposed):typed=proposed
            fact=validate_candidate(query,body.get("candidate",{}),user_ref,tuple(constraints),goal_refs,tuple(entities.values()),typed_field=typed)
            if fact["status"]=="active" and fact.get("supersedes"):
                for prior in constraints:
                    if prior["fact_id"]==fact["supersedes"]:prior["status"]="superseded"
                for prior in corrections:
                    if prior["fact_id"]==fact["supersedes"]:prior["status"]="superseded"
            if fact["status"]=="active" and fact.get("invalidates_confirmation"):
                for run_id,checkpoint in pending.items():
                    matches_goal=fact.get("goal_ref") is None or any(goal["goal_id"]==fact["goal_ref"] for goal in checkpoint.get("goals",[]))
                    if run_id==event.run_id and matches_goal and checkpoint.get("phase")=="waiting_confirmation":
                        # 这里只记录必须重确认，绝不生成新的确认或复制私有 prepared 凭证。
                        checkpoint["confirmation_invalidated_by"]=source_ref
            if event.kind=="correction":corrections.append(copy.deepcopy(fact))
            if fact["status"]=="active" and fact.get("operation")=="remove":
                # 撤销事件本身保留为纠正证据，但不能继续作为正向生效限制参与筛选。
                fact["status"]="removed"
            constraints.append(fact)
        elif event.kind=="pending":
            # 只有实际检查点事件可产生未完成事项，保留最后输入停点而不是最后模型完成时间。
            incoming=copy.deepcopy(body);previous=pending.get(event.run_id,{})
            if previous.get("confirmation_invalidated_by") and previous.get("action_version")==incoming.get("action_version"):
                incoming["confirmation_invalidated_by"]=previous["confirmation_invalidated_by"]
            pending[event.run_id]=incoming
        elif event.kind=="presentation":
            # 证据来自已校验的 Spring 信封；同 ID 同版本内容冲突拒绝，迟到旧版不覆盖新顺序。
            from conversation.presentation import import_evidence,merge
            imported=import_evidence(body["evidence"],body.get("association_source_id"))
            presentations=list(merge(tuple(presentations),imported))
    return snapshot.model_copy(update=dict(entities=tuple(entities.values()),constraints=tuple(constraints),
        corrections=tuple(corrections),pending=tuple(pending.values()),presentations=tuple(presentations),
        focus=tuple(row for rows in focus.values() for row in rows)))
