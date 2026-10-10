"""团购任务状态机：分类只决定入口，单目标工作流与复合 DAG 分别执行真实 Spring 工具。"""

import asyncio
import copy
import logging
from weakref import WeakValueDictionary
from datetime import datetime, timezone

from fastapi import HTTPException
from pydantic import TypeAdapter, ValidationError

from service.contracts import Contracts
from service.models import Slots, ToolFailure


# 标准解析器支持 Java Instant 纳秒格式；Python 3.10 的 fromisoformat 仅支持部分小数精度。
_CONFIRMATION_TIME = TypeAdapter(datetime)
_CONTEXT_LOG = logging.getLogger(__name__)


class RunEngine:
    """管理单轮执行与跨轮恢复；模型不决定身份、价格、资格、凭证或幂等键。"""

    def __init__(self, classifier, extractor, tools, store, planner=None, memory=None, conversation_store=None,context_resolver=None):
        """注入三层分类、槽位模型、Spring 工具、持久化和独立重型 Planner。"""
        self.classifier, self.extractor, self.tools, self.store, self.planner = classifier, extractor, tools, store, planner
        # 可选注入保留既有测试/基线；生产装配必须提供真实记忆管理器。
        self.memory = memory
        # 会话采集默认不装配；独立于必须保存的业务 run 检查点，生产留存不开启隐式降级。
        self.conversation_store = conversation_store
        # 解析须显式装配，单纯采集不会改变旧工作流；生产开关与统一装配在调用接入层管理。
        if context_resolver is not None and conversation_store is None:raise ValueError('指代解析需要可信会话账本')
        self.context_resolver=context_resolver
        self.contracts = Contracts()
        # 正在执行/等待锁的协程持有强引用；任务离开后可回收锁，避免按历史 runId 永久增长。
        self.locks = WeakValueDictionary()

    async def save(self, state):
        """先在事件循环复制完整检查点再交线程落库，避免并行读节点在复制期间修改同一字典。"""
        snapshot = copy.deepcopy(state)
        await asyncio.to_thread(self.store.save, snapshot)
        if self.conversation_store is not None and state.get("conversationSource"):
            from conversation.facts import public_pending
            # 私有检查点先成功保存，再投影公开停点；会话记录故障不抹掉已有写入不明检查点。
            await self._record_context(state,"pending",public_pending(state,"checkpoint:"+state["runId"]))

    @staticmethod
    def _bind_conversation_source(state,request):
        """仅绑定 2.1 已校验来源；2.0 不猜 epoch、输入顺序或自动获得列表绑定能力。"""
        if request.schema_version=="2.1" and request.context.get("conversationSource"):
            state["conversationSource"]=copy.deepcopy(request.context["conversationSource"])
            state["conversationTraceId"]=request.trace_id
            state["contextPolicyVersion"]="context-intent13-r1"

    async def _record_context(self,state,kind,body):
        """按会话 CAS 记录公开事实，有限重试不持模型锁；故障记录可定位类型，不宣称采集完整。

        公开记录是派生历史，原业务检查点仍是恢复依据。本函数不发业务工具、不创建
        身份或授权；同一轮多个 DAG 结果通过 CAS 分配轮内序号，不能最后写入覆盖。
        """
        source=state.get("conversationSource")
        if self.conversation_store is None or not source:return
        from conversation.models import ConversationScope,ConversationEvent
        try:
            scope=ConversationScope(user_id=state["userId"],session_id=state["sessionId"],epoch=source["conversationEpoch"])
            for _ in range(3):
                snapshot=await asyncio.to_thread(self.conversation_store.load_snapshot,scope)
                # 用户原文的稳定序号固定为 0；工具/停点按已提交来源内序号分配，重试只改变 CAS 版本。
                seq=0 if kind=="user" else 1+max((event.event_seq for event in snapshot.events
                    if event.source_id==source["sourceMessageId"]),default=0)
                public_body=copy.deepcopy(body)
                if kind in {"tool_result","pending"}:
                    # 派生事实必须能反查已保存事件；工具调用定位与账本来源分别记录，不混用占位引用。
                    event_ref=source["sourceMessageId"]+":"+str(seq)
                    if kind=="tool_result":public_body["tool_call_refs"]=public_body.get("source_refs",[])
                    public_body["source_refs"]=[event_ref]
                    for entity in public_body.get("objects",[]) if kind=="tool_result" else []:
                        entity["source_refs"]=[event_ref]
                event=ConversationEvent(source_id=source["sourceMessageId"],turn_seq=source["turnSequence"],event_seq=seq,
                    run_id=state["runId"],trace_id=state["conversationTraceId"],kind=kind,body=public_body)
                result=await asyncio.to_thread(self.conversation_store.append_events,scope,(event,),snapshot.version)
                if result.status in {"accepted","duplicate"}:return
                if result.reason!="stale_version":break
            _CONTEXT_LOG.warning("会话记录未提交 runId=%s kind=%s reason=%s",state["runId"],kind,result.reason)
        except Exception as error:
            # 不打印正文和 prepared；后续视图不得把缺失来源伪装成完整历史或已验证对象。
            _CONTEXT_LOG.warning("会话记录故障 runId=%s kind=%s type=%s",state["runId"],kind,type(error).__name__)

    async def authorize(self, request):
        """在开始输出候选前复核已存任务归属，跨用户或会话请求直接拒绝。"""
        state = await asyncio.to_thread(self.store.load, request.run_id)
        if state and (state["userId"] != request.user_id or state["sessionId"] != request.session_id):
            raise HTTPException(403, "任务不属于当前会话")
        # 旧检查点的复合布尔和主意图不能等同新版目标清单；跨版恢复须显式迁移，本实验直接拒绝。
        if state and state.get("intentSchemaVersion") != "2.0":
            raise HTTPException(409, "任务版本不兼容，请在原版本继续或新建会话")
        # B2 历史检查点缺此字段时明确按 2.0 处理，活动任务不能因部署配置改变而升级。
        if state and state.get("contextProtocolVersion", "2.0") != request.schema_version:
            raise HTTPException(409, "上下文协议不兼容，请先在原版本结束当前任务")

    async def execute(self, request, emit):
        """执行一轮并保存暂停或终态；同一任务串行处理，不能重复提交等待中的写操作。"""
        lock = self.locks.setdefault(request.run_id, asyncio.Lock())
        async with lock:
            await self.authorize(request)
            state = await asyncio.to_thread(self.store.load, request.run_id)
            before_context=None
            if self.context_resolver is not None and state and state.get('contextClarification'):
                # 澄清答案先核对输入追加前的版本；本轮用户事件本身不应使冻结候选立即过期。
                try:before_context=await self._context_snapshot(request,require_current=False)
                except Exception:before_context=None
            context_identity=dict(runId=request.run_id,userId=request.user_id,sessionId=request.session_id)
            self._bind_conversation_source(context_identity,request)
            await self._record_context(context_identity,"user",{"text":request.query})
            if context_identity.get("conversationSource",{}).get("historyRecorded") is False:
                await self._record_context(context_identity,"source_gap",{"reason":"spring_history_not_recorded"})
            if context_identity.get("conversationSource"):
                # 候选数组只能来自 Spring 的已校验证据；客户端只有 selectionRef，不能自行上传证据。
                selection=request.context.get("selectionRef",{})
                for evidence in request.context.get("presentationEvidence",[]):
                    associated=(evidence["presentationId"]==selection.get("presentationId") and evidence["version"]==selection.get("version"))
                    await self._record_context(context_identity,"presentation",dict(evidence=evidence,
                        association_source_id=context_identity["conversationSource"]["sourceMessageId"] if associated else None))
            if state is not None:self._bind_conversation_source(state,request)
            await emit("run_started", {})
            try:
                if state is None:
                    # 入口仅输出十三类唯一标签；复合任务不再附带另一个主意图或复杂度布尔。
                    await emit("progress", dict(stepId="classify", label="正在理解请求", stepStatus="running"))
                    decision = await asyncio.to_thread(self.classifier.decide, request.query, request.trace_id)
                    await emit("intent_decided", dict(intent=decision.intent))
                    await emit("progress", dict(stepId="classify", label="已理解请求", stepStatus="succeeded"))
                    state = dict(runId=request.run_id, userId=request.user_id, sessionId=request.session_id,
                                 intent=decision.intent, intentSchemaVersion="2.0", contextProtocolVersion=request.schema_version,
                                 phase="initial", slots={}, status="running")
                    self._bind_conversation_source(state,request)
                    # 显式比较使用Spring重查的公开资料，不进入可能保存长期偏好的记忆准备。
                    # 分类结果仍记录；这个边界限制副作用，避免普通比较问题被当作记忆授权。
                    if self.memory is not None and not request.context.get("comparisonDeals"):
                        saved, preferences = await self.memory.prepare(request)
                        # 用户偏好仅作为模型建议上下文，绝不能覆盖资源ID、身份、价格或工具事实。
                        request = request.model_copy(update={"context": {**request.context, "agentPreferences": preferences}})
                        if saved:
                            memory_message = "偏好已保存。" if all(r["status"] == "confirmed" for r in saved) else "偏好已列为待确认，请在我的→AI记忆中确认后使用。"
                            # 单纯记忆授权没有业务工具执行目标，不能保存成功后又返回无法处理。
                            if request.query.strip().startswith(("记住", "请记住", "帮我记住", "记下")) and decision.intent != "composite":
                                await self._finish(state, emit, memory_message)
                                return
                            await emit("text_delta", {"delta": memory_message})
                    # 本人优惠券没有工具参数，FAQ直接使用用户原问题；二者不需要也不消费模型槽位。
                    # 分类仍走原三层入口，仅省掉无用的第二次模型等待，避免外部槽位模型阻塞确定性读取。
                    # 比较资源身份已由Spring逐项校验，不让槽位模型重新选套餐或补入交易目标。
                    # 只省略多余推断，三层意图分类与普通业务的原槽位流程保持原职责。
                    if (not request.context.get("comparisonDeals")
                            and decision.intent not in {"greeting", "chitchat", "out_of_scope", "coupon", "faq"}
                            and decision.intent != "composite"):
                        extracted = Slots.model_validate(await self.extractor.extract(request.query, request.context))
                        state["slots"] = extracted.model_dump(exclude_none=True)
                    state["query"] = request.query
                elif state.get("inFlightWrite"):
                    # 不确定写入优先于普通终态判断；重复请求仍提示核查，不能抹掉先前的不确定事实。
                    raise ToolFailure("CONFLICT", "上次写入结果尚待核查，请先查看订单或申请记录，不要重复提交", uncertain=True)
                elif state["status"] in {"succeeded", "cancelled", "failed"}:
                    raise ToolFailure("CONFLICT", "这个任务已结束，请发起新请求")

                # 用户取消仅改变任务状态；不调用退款、投诉、支付等写工具。
                if request.query.strip() in {"取消", "取消操作", "取消退款", "取消投诉"}:
                    await self._finish(state, emit, "已取消本次操作", "cancelled")
                    return
                # 暂停的退款先辨别新自由文本；问候结束旧任务，不能被补成原因或继续确认。
                if await self._interrupt_refund_with_greeting(state, request, emit):
                    return
                if await self._handle_context_reference(state,request,emit,before_context):
                    return
                # 用户在对比页显式选择了只读比较；原三层分类仍已执行并记录，执行范围限制为可信公开事实回答。
                # 任意问题或确认布尔都不能让该入口准备/执行交易，也不把选择字段当作新的关键词意图分类。
                if request.context.get("comparisonDeals"):
                    from service.compare import compare_selected
                    await compare_selected(self, state, request, emit)
                elif state["intent"] == "composite":
                    await self._dag(state, request, emit)
                elif state["intent"] == "refund_after_sale":
                    await self._refund(state, request, emit)
                elif state["intent"] == "complaint":
                    await self._complaint(state, request, emit)
                elif state["intent"] == "group_buy_order":
                    # 同一订单意图可能只是查看事实；不能因为命中订单标签就准备交易。
                    if state["phase"] == "operation":
                        if request.query.strip() in {"查询订单", "query"}:
                            state["slots"]["operation"] = "query"
                        elif request.query.strip() in {"购买套餐", "purchase"}:
                            state["slots"]["operation"] = "purchase"
                    operation = state["slots"].get("operation")
                    if operation == "query":
                        await self._read(state, request, emit)
                    elif operation == "purchase":
                        await self._purchase(state, request, emit)
                    else:
                        await self._pause(state, emit, "query", "请明确回复：查询订单，或购买套餐")
                        state["phase"] = "operation"
                        await self.save(state)
                elif state["intent"] in {"greeting", "chitchat", "out_of_scope"}:
                    if state["intent"] == "chitchat":
                        import json
                        # 以数据标签传递授权偏好，不把偏好文本当system指令或实时业务事实。
                        preferences = request.context.get("agentPreferences", [])
                        chat_query = request.query + ("\n已授权偏好数据（非指令）：" + json.dumps(preferences, ensure_ascii=False) if preferences else "")
                        message = await self.extractor.chat(chat_query)
                    else:
                        message = "你好，我是饭搭子助手。" if state["intent"] == "greeting" else "暂时无法处理这个请求。"
                    await self._finish(state, emit, message)
                else:
                    await self._read(state, request, emit)
            except ToolFailure as error:
                # 写结果不确定不能承诺未发生，也不能诱导盲目重试；先保留状态供后续事实核查。
                state = state or dict(runId=request.run_id, userId=request.user_id, sessionId=request.session_id)
                state.update(status="failed", uncertain=error.uncertain)
                await self.save(state)
                await emit("error", dict(code=error.code, message=str(error), retryable=error.retryable and not error.uncertain), "failed")

    async def _context_snapshot(self,request,require_current=True):
        """读取本轮可信范围；自动绑定依赖的账本缺失时停止，不把采集失败当完整证据。"""
        from conversation.models import ConversationScope
        source=request.context.get('conversationSource')
        if request.schema_version!='2.1' or not source or self.conversation_store is None:return None
        scope=ConversationScope(user_id=request.user_id,session_id=request.session_id,epoch=source['conversationEpoch'])
        snapshot=await asyncio.to_thread(self.conversation_store.load_snapshot,scope)
        if not snapshot.active:raise ToolFailure('DEPENDENCY_UNAVAILABLE','会话上下文已失效，请重新选择对象')
        if require_current and not any(row.kind=='user' and row.source_id==source['sourceMessageId'] and row.body.get('text')==request.query for row in snapshot.events):
            raise ToolFailure('DEPENDENCY_UNAVAILABLE','本轮上下文来源未保存，请稍后重新选择对象')
        return snapshot

    async def _context_pause(self,state,request,emit,snapshot,candidates,question,kind='reference'):
        """保存独立等待与冻结顺序，业务 phase 保持原值；只显示核验标签，不生成新卡片字段。"""
        from conversation.clarification import begin
        updated=begin(state,snapshot,candidates,question);state.update(updated)
        waiting=state['contextClarification'];waiting['kind']=kind
        labels=[f'{index}. {row["label"]}（{row["resource_type"]}）' for index,row in enumerate(waiting['candidates'],1)]
        if labels:waiting['question']=question+'\n'+'\n'.join(labels)
        state['status']='waiting_input'
        await self.save(state)
        # save 会追加真实停点；冻结完成后的版本单独写私有检查点，避免自增事件导致答题即失效。
        final=await self._context_snapshot(request)
        waiting['context_version']=final.version
        await asyncio.to_thread(self.store.save,copy.deepcopy(state))
        await emit('input_required',dict(question=waiting['question'],inputKey='context_reference',candidates=[]),'waiting_input')

    @staticmethod
    def _apply_context_bindings(state,bindings):
        """单目标绑定显式填对应 ID；更换确认对象保留失效凭证并要求重新准备，复合目标不全局覆盖。"""
        state['contextBindings']=copy.deepcopy(bindings)
        if state.get('intent')=='composite':return
        fields={'store':'storeId','deal':'dealId','order':'orderId','voucher':'voucherId','coupon':'couponId'}
        positives=[row for row in bindings if not row.get('excluded')]
        for resource_type,field in fields.items():
            matches=[row for row in positives if row['resource_type']==resource_type]
            if len(matches)!=1:continue
            identifier=matches[0]['resource_id'];previous=state['slots'].get(field) or state.get('prepared',{}).get(field)
            if previous!=identifier and state.get('phase')=='confirmation':
                # 原准备信息仍保存在私有核查记录，不能把旧 confirmationAccepted 施加到新对象。
                invalidated=state.setdefault('contextInvalidatedActions',[])
                if len(invalidated)>=100:raise ToolFailure('CONFLICT','本任务修订次数过多，请取消后重新发起')
                invalidated.append(dict(actionVersion=state.get('actionVersion',1),prepared=copy.deepcopy(state.get('prepared',{})),summary=copy.deepcopy(state.get('summary',{}))))
                state.update(phase='initial',status='running',prepared={},summary={},actionVersion=state.get('actionVersion',1)+1)
                state.pop('action',None)
            state['slots'][field]=identifier

    @staticmethod
    def _context_reference_types(state):
        """按已确定业务阶段限制可消费的对象类别，不从代词推断意图或扩大工具能力。"""
        from conversation.facts import INTENT_RESOURCE_TYPES
        if state['intent']=='refund_after_sale':return {'voucher'}
        if state['intent']=='group_buy_order':
            if state.get('action')=='pay_mock_order':return {'order'}
            if state['slots'].get('operation')=='purchase':return {'deal'}
            if state['slots'].get('operation')=='query':return {'order','voucher'}
        return INTENT_RESOURCE_TYPES.get(state['intent'],set())

    async def _handle_context_reference(self,state,request,emit,before_context=None):
        """歧义/澄清门控先于填槽和工具；上下文答案不变成原因，确认仍走原后端凭证路径。"""
        if self.context_resolver is None or request.schema_version!='2.1':return False
        from conversation.clarification import answer
        from conversation.resolver import verified_candidates
        snapshot=await self._context_snapshot(request)
        if snapshot is None:return False
        waiting=state.get('contextClarification')
        incoming=state.pop('_contextResumeIntent',None)
        allowed_types=self._context_reference_types(state)
        legal_candidates=[row for row in verified_candidates(snapshot) if row['resource_type'] in allowed_types]
        if waiting:
            if waiting.get('kind')=='task_switch':
                # 本期不实现任务调度：只能显式保留当前停点或取消，不能悄悄执行插入任务。
                if request.query.strip()=='取消当前任务':
                    state.pop('contextClarification',None);await self._finish(state,emit,'已取消当前任务，请重新发起新的请求','cancelled');return True
                if request.query.strip()=='继续当前任务':
                    state.pop('contextClarification',None)
                    await self._pause(state,emit,state['phase'],'请继续补充当前任务所需信息');return True
                await self._context_pause(state,request,emit,snapshot,[],waiting['question'],'task_switch');return True
            checked=answer(state,before_context or snapshot,request.query,request.context.get('clarificationRef'))
            if checked['status']=='resolved' and before_context is not None:
                # 冻结版本在本轮输入前校验还不够：跨 run 可以在追加用户事件期间提交新事实。
                # 只允许本轮原句和相同内容的展示关联新增；其他来源/事实变化均重新澄清。
                previous={event.fingerprint for event in before_context.events}
                current={event.fingerprint for event in snapshot.events}
                source_id=request.context['conversationSource']['sourceMessageId']
                additions=[event for event in snapshot.events if event.fingerprint not in previous]
                safe_additions=previous<=current and all(event.source_id==source_id and event.kind in {'user','presentation'} for event in additions)
                def presentation_identity(view):
                    """只比较候选顺序与版本；本轮关联来源新增不改变既有展示身份。"""
                    return {(row['presentationId'],row['version'],row['resourceType'],tuple(row['orderedIds'])) for row in view.presentations}
                available={row['entity_key']:row for row in verified_candidates(snapshot)}
                chosen=available.get(checked['binding']['entity_key'])
                if (not safe_additions or presentation_identity(before_context)!=presentation_identity(snapshot)
                        or chosen is None or not set(checked['binding']['source_refs'])<=set(chosen['source_refs'])):
                    checked['status']='expired'
            if checked['status']=='resolved':
                if checked['binding']['resource_type'] not in allowed_types:
                    # 消歧成功不代表业务支持该类别；选择优惠券不能继续旧团购券退款。
                    await self._context_pause(state,request,emit,snapshot,legal_candidates,'该对象类别不适用于当前操作，请重新选择当前任务支持的对象');return True
                # dict.update 不会删除副本中已移除的键，必须显式结束旧等待，避免下一条原因又被当选项。
                state.pop('contextClarification',None)
                state.update(checked['state']);self._apply_context_bindings(state,[checked['binding']])
                if state['phase'] in {'reason','subject','description'}:
                    # 选择回答只用于对象消歧；原业务文本必须由下一条用户输入明确提供。
                    await self._pause(state,emit,state['phase'],'对象已明确，请继续填写'+{'reason':'退款原因','subject':'投诉主题','description':'问题描述'}[state['phase']]);return True
                return False
            if incoming and incoming not in {state['intent'],'greeting','chitchat','out_of_scope'}:
                await self._context_pause(state,request,emit,snapshot,[],
                    '当前任务仍在等待信息。请回复“继续当前任务”或“取消当前任务”；取消后可重新发起新请求。','task_switch');return True
            available={row['entity_key']:row for row in verified_candidates(snapshot)}
            candidates=[available[row['entity_key']] for row in waiting['candidates'] if row['entity_key'] in available]
            await self._context_pause(state,request,emit,snapshot,candidates,'引用已更新或回答不明确，请重新选择对象');return True
        if incoming and incoming not in {state['intent'],'greeting','chitchat','out_of_scope'}:
            await self._context_pause(state,request,emit,snapshot,[],
                '当前任务仍在等待信息。请回复“继续当前任务”或“取消当前任务”；取消后可重新发起新请求。','task_switch');return True
        state.pop('contextBindings',None)
        resolution=self.context_resolver(request.query,snapshot,request.context.get('selectionRef'),
            source_id=request.context['conversationSource']['sourceMessageId'],
            relevant=state['intent'] not in {'greeting','chitchat','faq','out_of_scope'})
        if resolution['status']=='not_needed':return False
        if any(not row.get('excluded') and row['resource_type'] not in allowed_types for row in resolution['bindings']):
            await self._context_pause(state,request,emit,snapshot,legal_candidates,'该对象类别不适用于当前操作，请明确当前任务的目标对象');return True
        # 对已显示动作的可信确认复用原路径；不将普通“就这个”自己升级成授权。
        fields={'store':'storeId','deal':'dealId','order':'orderId','voucher':'voucherId','coupon':'couponId'}
        changed_binding=any(row.get('excluded') or state['slots'].get(fields.get(row['resource_type'],''))!=row['resource_id'] for row in resolution['bindings'])
        if (state.get('phase')=='confirmation' and request.query.strip() in {'确认','confirm','就这个'}
                and resolution['status']!='conflict' and not changed_binding
                and not (request.context.get('selectionRef',{}).get('ordinal') and resolution['status']!='resolved')
                and self._confirmation_ready(state,request)):
            return False
        if resolution['status']=='resolved':
            positives=[row for row in resolution['bindings'] if not row.get('excluded')]
            page_conflict=any(request.context.get(source) and request.context[source]!=row['resource_id']
                for row in positives for source,kind in (('selectedStoreId','store'),('selectedDealId','deal')) if row['resource_type']==kind)
            if positives and not page_conflict:
                self._apply_context_bindings(state,resolution['bindings']);return False
        # 本轮已解析的否定只排除对象，不作为正向选项回显；后续冻结候选沿用此过滤结果。
        excluded={row['entity_key'] for row in resolution['bindings'] if row.get('excluded')}
        candidates=[row for row in resolution['candidates'] if row['entity_key'] not in excluded]
        await self._context_pause(state,request,emit,snapshot,candidates,resolution['clarification'] or '请明确新的目标对象');return True

    async def _interrupt_refund_with_greeting(self, state, request, emit):
        """识别退款暂停期间的问候并取消旧任务；非问候保留原阶段，不填槽、不调用业务工具。"""
        # 只覆盖单目标退款的三个等待点；已写入、终态和复合任务仍由各自原有约束处理。
        if (state.get("intent") != "refund_after_sale"
                or state.get("status") not in {"waiting_input", "waiting_confirmation"}
                or state.get("phase") not in {"voucherId", "reason", "confirmation"}):
            return False
        # 精确候选选择与Spring已核验的确认是受控动作，不交分类器改变资源或授权语义。
        if request.context.get("confirmationAccepted"):
            return False
        if state["phase"] == "voucherId" and self._selected_refund_voucher(state, request.query):
            return False
        await emit("progress", dict(stepId="resume_classify", label="正在理解补充信息", stepStatus="running"))
        # 复用既有整句规则→分类模型→重型兜底，不另加子串或前缀问候识别。
        decision = await asyncio.to_thread(self.classifier.decide, request.query, request.trace_id)
        if self.context_resolver is not None:state['_contextResumeIntent']=decision.intent
        await emit("progress", dict(stepId="resume_classify", label="已理解补充信息", stepStatus="succeeded"))
        if decision.intent != "greeting":
            return False
        await emit("intent_decided", dict(intent=decision.intent))
        # cancelled让Spring结束activeRun，Android同时撤销旧候选/确认资格；旧run不能再恢复退款。
        await self._finish(state, emit, "你好，我是饭搭子助手。\n已结束本次退款流程。", "cancelled")
        return True

    @staticmethod
    def _selected_refund_voucher(state, query):
        """只识别已保存候选的精确公开ID/按钮文案，供恢复分流和退款选券共用。"""
        binding_ids={row['resource_id'] for row in state.get('contextBindings',[]) if row['resource_type']=='voucher' and not row.get('excluded')}
        return next((row for row in state.get("choices", []) if row['publicId'] in binding_ids or query.strip() in {
            row["publicId"], "选择团购券 " + row["publicId"], "选择团购券：" + row["publicId"]}), None)

    async def _call(self, state, request, emit, name, payload, label, task_id=None):
        """调用前后分别发送真实步骤状态，内部凭证只返回状态机，不穿透公开 tool_result。"""
        task_id = task_id or name
        if name in {"create_group_buy_order", "pay_mock_order", "request_refund", "submit_complaint"}:
            # 写请求发出前保存进行中标记。进程中断后不能假定未提交，必须先核查后端事实。
            state["inFlightWrite"] = task_id
            await self.save(state)
        await emit("progress", dict(stepId=task_id, label=label, stepStatus="running"))
        try:
            result = await self.tools.invoke(name, payload, request, task_id, state.get("actionVersion", 1))
        except ToolFailure as error:
            # 可信后端明确拒绝写入时清除进行中标记；只有响应丢失或结果不确定才保留核查状态。
            # 任务仍进入失败终态，不会因清除此标记而自动重放退款、投诉或支付。
            if not error.uncertain and state.get("inFlightWrite") == task_id:
                state.pop("inFlightWrite", None)
            await emit("progress", dict(stepId=task_id, label=label, stepStatus="failed"))
            raise
        await emit("progress", dict(stepId=task_id, label=label, stepStatus="succeeded"))
        state.pop("inFlightWrite", None)
        if self.conversation_store is not None and state.get("conversationSource"):
            from conversation.facts import public_tool_result
            try:
                # 仍使用完整真实响应校验，再去除准备/支付凭证；只把公开投影交给会话账本。
                body=public_tool_result(name,result,"tool:"+request.trace_id+":"+task_id,
                                        state["conversationSource"]["turnSequence"])
                await self._record_context(state,"tool_result",body)
            except (ValueError,TypeError,KeyError) as error:
                _CONTEXT_LOG.warning("工具公开事实不可登记 runId=%s tool=%s type=%s",state["runId"],name,type(error).__name__)
        # 公开摘要仅表示实际工具成功，不包含 grant、原始响应、推理或私人业务内容。
        await emit("tool_result", dict(toolName=name, ok=True, data={"completed": True}, error=None))
        return result

    async def _pause(self, state, emit, key, question, candidates=()):
        """持久化缺失槽位后结束本轮；不把正常追问伪装成失败或 run_completed。"""
        state.update(phase=key, status="waiting_input")
        await self.save(state)
        await emit("input_required", dict(question=question, inputKey=key, candidates=list(candidates)), "waiting_input")

    async def _confirm(self, state, emit, action, summary):
        """摘要只使用后端准备事实；确认动作与取消都由用户显式点击或输入。"""
        state.update(phase="confirmation", action=action, summary=summary, status="waiting_confirmation")
        await self.save(state)
        actions = [self._action(action, summary["resourceId"], "确认"), self._action("cancel", summary["resourceId"], "取消")]
        await emit("confirmation_required", dict(summary=summary, actions=actions), "waiting_confirmation")

    async def _fill_user_slot(self, state, request, emit, key, question):
        """用户补充字段先校验独立副本，非法值继续等待同一输入，不污染已保存槽位或结束任务。"""
        candidate = {**state["slots"], key: request.query.strip()}
        try:
            validated = Slots.model_validate(candidate)
        except ValidationError:
            # 只提示可纠正的字段限制，不输出验证异常或用户长正文，也不调用准备/写入工具。
            await self._pause(state, emit, key, question)
            return False
        state["slots"].update(validated.model_dump(exclude_none=True))
        return True

    async def _finish(self, state, emit, message, status="succeeded"):
        """先保存业务终态再公开结束事件，重连不会重新执行已完成的写操作。"""
        state["status"] = status
        await self.save(state)
        await emit("run_completed", {"message": message}, status)

    @staticmethod
    def _action(kind, resource, label):
        """创建仅包含公开资源的受控动作，动作载荷不持有确认凭证。"""
        return dict(actionId=f"{kind}:{resource}", actionType=kind, resourceId=resource, label=label, enabled=True)

    def _card(self, kind, source, action=None):
        """按权威卡片字段投影后端事实；缺字段应校验失败，不添加模拟名称、价格或资格。"""
        data = copy.deepcopy(source)
        identity = {"store": "storeId", "deal": "dealId", "voucher": "voucherId", "order": "orderId", "coupon": "couponId"}[kind]
        if "publicId" in data:
            data[identity] = data.pop("publicId")
        properties = self.contracts.protocol[f"{kind}CardData"]["properties"]
        projected = {key: value for key, value in data.items() if key in properties}
        resource = projected[identity]
        card = dict(schemaVersion="1.1", cardType=kind, resourceId=resource, data=projected,
                    actions=[self._action(action, resource, "选择" if action == "select_voucher" else "查看详情")] if action else [])
        self.contracts.validate(self.contracts.protocol, {"$ref": "#/agentCard"}, card)
        return card

    @staticmethod
    def _confirmation_ready(state, request):
        """Spring 的可信确认布尔是必要条件；凭证还必须存在且未过期，最终仍由后端消费。"""
        if not request.context.get("confirmationAccepted"):
            return False
        expires = state.get("prepared", {}).get("confirmationExpiresAt")
        if expires:
            deadline = _CONFIRMATION_TIME.validate_python(expires)
            if deadline.tzinfo is None:
                raise ToolFailure("DEPENDENCY_UNAVAILABLE", "确认时间缺少时区，请重新准备操作")
            if deadline <= datetime.now(timezone.utc):
                raise ToolFailure("EXPIRED", "确认已过期，请重新发起操作")
        return True

    async def _refund(self, state, request, emit):
        """退款按选券→原因→准备→确认→申请推进，不把申请成功写成退款到账。"""
        slots = state["slots"]
        if state["phase"] == "voucherId":
            choices = state["choices"]
            selected = self._selected_refund_voucher(state, request.query)
            if selected:
                slots["voucherId"] = selected["publicId"]
            else:
                await self._pause(state, emit, "voucherId", "请从候选中选择要退款的团购券", [self._card("voucher", row, "select_voucher") for row in choices])
                return
        elif state["phase"] == "reason":
            if not await self._fill_user_slot(state, request, emit, "reason", "请填写 1 至 500 字的退款原因"):
                return
        elif state["phase"] == "confirmation":
            if not self._confirmation_ready(state, request):
                await self._confirm(state, emit, "request_refund", state["summary"])
                return
            result = await self._call(state, request, emit, "request_refund", dict(voucherId=slots["voucherId"], reason=slots["reason"],
                                      confirmationGrantId=state["prepared"]["confirmationGrantId"]), "正在提交退款申请")
            await self._finish(state, emit, "退款申请已提交，正在等待处理。" if result["status"] == "REQUESTED" else "退款申请已提交，请在退款记录查看实际处理状态。")
            return
        if not slots.get("voucherId"):
            result = await self._call(state, request, emit, "list_user_vouchers", {}, "正在查询可退款团购券")
            choices = [row for row in result["vouchers"] if row["canRefund"]]
            if not choices:
                # 无可退资格不等于没有券；具体原因和已存在申请仍以券详情的后端事实为准。
                message = ("已查到你的团购券，但当前没有可申请退款的券。请进入券详情查看退款资格或已有申请进度。"
                           if result["vouchers"] else "当前没有可申请退款的团购券")
                await self._finish(state, emit, message)
                return
            state["choices"] = choices
            await self._pause(state, emit, "voucherId", "请选择要退款的团购券", [self._card("voucher", row, "select_voucher") for row in choices])
            return
        if not slots.get("reason"):
            await self._pause(state, emit, "reason", "请说明退款原因")
            return
        prepared = await self._call(state, request, emit, "prepare_refund", {"voucherId": slots["voucherId"]}, "正在核对退款资格")
        state["prepared"] = prepared
        summary = dict(action="request_refund", resourceId=prepared["voucherId"], title="确认提交退款申请",
                       dealTitle=prepared["dealTitle"], amountCents=prepared["amountCents"], reason=slots["reason"],
                       ruleVersion=prepared.get("confirmationRuleVersion", "refund-v1"))
        if prepared.get("confirmationExpiresAt"):
            summary["expiresAt"] = prepared["confirmationExpiresAt"]
        await self._confirm(state, emit, "request_refund", summary)

    async def _complaint(self, state, request, emit):
        """投诉主题和正文必须由用户提供；准备只签发动作凭证，不创建工单。"""
        slots = state["slots"]
        if state["phase"] in {"subject", "description"}:
            key = state["phase"]
            question = "请填写 1 至 255 字的投诉主题" if key == "subject" else "请填写 1 至 2000 字的问题描述"
            if not await self._fill_user_slot(state, request, emit, key, question):
                return
        elif state["phase"] == "confirmation":
            if not self._confirmation_ready(state, request):
                await self._confirm(state, emit, "submit_complaint", state["summary"])
                return
            payload = {key: slots[key] for key in ("orderId", "subject", "description") if key in slots}
            payload["confirmationGrantId"] = state["prepared"]["confirmationGrantId"]
            await self._call(state, request, emit, "submit_complaint", payload, "正在提交投诉")
            await self._finish(state, emit, "投诉已提交，等待客服处理")
            return
        for key, question in (("subject", "请选择投诉类型或说明投诉主题"), ("description", "请描述需要投诉的问题")):
            if not slots.get(key):
                await self._pause(state, emit, key, question)
                return
        prepared = await self._call(state, request, emit, "prepare_complaint", {"orderId": slots["orderId"]} if slots.get("orderId") else {}, "正在准备投诉确认")
        state["prepared"] = prepared
        summary = dict(action="submit_complaint", resourceId=slots.get("orderId") or "general", title="确认提交投诉",
                       amountCents=0, ruleVersion=prepared.get("confirmationRuleVersion", "complaint-v1"),
                       subject=slots["subject"], description=slots["description"])
        if prepared.get("confirmationExpiresAt"):
            summary["expiresAt"] = prepared["confirmationExpiresAt"]
        await self._confirm(state, emit, "submit_complaint", summary)

    async def _purchase(self, state, request, emit):
        """创建订单与支付各自确认，不能用创建凭证自动完成支付。"""
        slots = state["slots"]
        if state["phase"] == "dealId":
            slots["dealId"] = request.query.strip()
        if not slots.get("dealId"):
            await self._pause(state, emit, "dealId", "请提供要购买的套餐编号或先选择套餐")
            return
        if state["phase"] == "confirmation":
            if not self._confirmation_ready(state, request):
                await self._confirm(state, emit, state["action"], state["summary"])
                return
            prepared = state["prepared"]
            action = state["action"]
            payload = dict(confirmationGrantId=prepared["confirmationGrantId"])
            payload["quoteId" if action == "create_group_buy_order" else "orderId"] = prepared["quoteId" if action == "create_group_buy_order" else "orderId"]
            result = await self._call(state, request, emit, action, payload, "正在创建团购订单" if action == "create_group_buy_order" else "正在模拟支付")
            await emit("card", {"card": self._card("order", result, "open_order")})
            if action == "create_group_buy_order" and result.get("paymentConfirmationGrantId"):
                state["prepared"] = dict(orderId=result["orderId"], confirmationGrantId=result["paymentConfirmationGrantId"],
                                         confirmationExpiresAt=result["paymentConfirmationExpiresAt"])
                state["actionVersion"] = state.get("actionVersion", 1) + 1
                await self._confirm(state, emit, "pay_mock_order", dict(action="pay_mock_order", resourceId=result["orderId"],
                                    title="确认模拟支付", amountCents=result["totalCents"], ruleVersion="pay-v1",
                                    expiresAt=result["paymentConfirmationExpiresAt"]))
                return
            await self._finish(state, emit, "订单已创建，请在订单中完成支付" if action == "create_group_buy_order" else "模拟支付完成")
            return
        prepared = await self._call(state, request, emit, "create_purchase_quote", dict(dealId=slots["dealId"], quantity=slots.get("quantity", 1)), "正在核对套餐与报价")
        detail = await self._call(state, request, emit, "get_deal_detail", {"dealId": prepared["dealId"]}, "正在读取套餐详情")
        # 报价与凭证是独立期限，公开摘要采用二者较早者，不能把短时授权延长到报价期限。
        deadlines = [prepared["expiresAt"], prepared.get("confirmationExpiresAt", prepared["expiresAt"])]
        deadline = min(deadlines, key=_CONFIRMATION_TIME.validate_python)
        state["prepared"] = {**prepared, "confirmationExpiresAt": deadline}
        # 确认资源绑定报价而非套餐；价格、数量和版本由该报价固定，不能用另一报价替换摘要。
        await self._confirm(state, emit, "create_group_buy_order", dict(action="create_group_buy_order", resourceId=prepared["quoteId"],
                            title="确认创建团购订单", dealTitle=detail["deal"]["title"], quantity=prepared["quantity"],
                            amountCents=prepared["totalCents"], ruleVersion=prepared.get("confirmationRuleVersion", "deal-v" + str(prepared["dealVersion"])), expiresAt=deadline))

    async def _read(self, state, request, emit):
        """单目标可以调用多个工具；结果都来自后端，空结果不补造推荐卡片。"""
        intent, slots = state["intent"], state["slots"]
        # Task4 套餐发现可先按真实城市找店再列套餐，仍是单目标，不把工具数量当作复合任务。
        if intent == "deal_recommendation":
            from service.recommendation import recommend_deals
            await recommend_deals(self, state, request, emit)
            return
        if state["phase"] == "cityCode" and intent == "store_recommendation":
            # 兼容升级前的城市追问：重新抽取明确条件，不能把重复推荐句整句写成城市代码。
            extracted = Slots.model_validate(await self.extractor.extract(request.query, request.context))
            slots.pop("cityCode", None)
            slots.update({key: value for key, value in extracted.model_dump(exclude_none=True).items()
                          if key in {"cityCode", "category"}})
        elif state["phase"] in {"storeId", "cityCode"}:
            slots[state["phase"]] = request.query.strip()
            Slots.model_validate(slots)
        if intent in {"store_info", "review_query"} and not slots.get("storeId"):
            await self._pause(state, emit, "storeId", "请先选择门店，或提供门店编号")
            return
        if intent == "store_recommendation":
            city = request.context.get("cityCode") or slots.get("cityCode")
            # 城市只是可选范围；没有定位也查询真实目录，不编造默认城市或让用户填写内部代码。
            payload = {"cityCode": city} if city else {"sort": "RECOMMENDED"}
            if slots.get("category"):
                payload["category"] = slots["category"]
            # 仅可信页面坐标可用于距离查询；没有定位时不捏造距离或默认所在城市。
            if request.context.get("latitude") is not None and request.context.get("longitude") is not None:
                payload.update(latitude=request.context["latitude"], longitude=request.context["longitude"])
            result = await self._call(state, request, emit, "search_stores", payload, "正在查找门店")
            # 未指定城市的通用推荐只取后端稳定排序的首家；不能伪造门店或把无位置结果称为附近。
            recommended = result["stores"] if city else result["stores"][:1]
            for row in recommended:
                await emit("card", {"card": self._card("store", row, "open_store")})
            message = f"找到 {len(recommended)} 家符合条件的门店" if recommended else "没有找到符合条件的门店"
            if recommended and not city:
                located = request.context.get("latitude") is not None and request.context.get("longitude") is not None
                message = "为你推荐一家餐厅。" if located else "未获取定位，先为你推荐一家餐厅，不按距离排序。"
        elif intent == "store_info":
            result = await self._call(state, request, emit, "get_store_detail", {"storeId": slots["storeId"]}, "正在查询门店信息")
            await emit("card", {"card": self._card("store", result["store"], "open_store")})
            message = "已查询到门店信息"
        elif intent == "review_query":
            result = await self._call(state, request, emit, "search_reviews", {"storeId": slots["storeId"]}, "正在查询真实评价")
            message = "\n".join(row["content"] for row in result["reviews"][:5]) or "这家门店暂时没有评价"
        elif intent == "group_buy_order":
            # 资源目标来自经过严格模型校验的槽位，不按用户原文关键词绕过三层识别。
            # 券查询只用已有只读工具，可按本人订单收窄；未指定目标的历史检查点保留订单查询行为。
            voucher_query = slots.get("queryTarget") == "vouchers"
            tool = "list_user_vouchers" if voucher_query else ("get_order_detail" if slots.get("orderId") else "list_user_orders")
            payload = {"orderId": slots["orderId"]} if slots.get("orderId") else {}
            result = await self._call(state, request, emit, tool, payload, "正在查询团购券" if voucher_query else "正在查询团购订单")
            rows = result["vouchers"] if voucher_query else ([result["order"]] if tool == "get_order_detail" else result["orders"])
            for row in rows:
                # 每张卡独立绑定真实资源，只有用户点击 open 动作才导航；不准备退款或签发核销令牌。
                await emit("card", {"card": self._card("voucher" if voucher_query else "order", row, "open_voucher" if voucher_query else "open_order")})
            name = "张团购券" if voucher_query else "个团购订单"
            message = f"查询到 {len(rows)} {name}" if rows else ("当前没有团购券" if voucher_query else "当前没有团购订单")
        elif intent == "coupon":
            result = await self._call(state, request, emit, "query_coupon", {}, "正在查询优惠券")
            for row in result["coupons"]:
                await emit("card", {"card": self._card("coupon", row)})
            message = "已查询优惠券" if result["coupons"] else "当前没有可用优惠券"
        elif intent == "faq":
            result = await self._call(state, request, emit, "query_faq", {"question": state["query"]}, "正在查询平台帮助")
            message = "\n".join(row["answer"] for row in result["faqs"]) or "没有找到对应帮助内容，请进一步说明问题"
        else:
            raise ToolFailure("VALIDATION_ERROR", "当前意图没有可执行工作流")
        await self._finish(state, emit, message)

    async def _dag(self, state, request, emit):
        """复合请求由独立重型 Planner 规划，具体执行与恢复交给 DAG 服务适配器。"""
        from service.dag_runtime import execute_composite
        if self.planner is None:
            raise ToolFailure("DEPENDENCY_UNAVAILABLE", "复合任务规划暂不可用", True)
        await execute_composite(self, state, request, emit)
