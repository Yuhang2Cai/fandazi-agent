"""团购任务状态机：分类只决定入口，单目标工作流与复合 DAG 分别执行真实 Spring 工具。"""


# 阶段观测只记录时长及安全计数，不改变请求、返回、权限或异常传播。
from service.telemetry import observed,trace_copy
from service.checkpoints import freeze_checkpoint
import asyncio
import copy
import logging
import re
import time
from dataclasses import dataclass
from weakref import WeakValueDictionary
from datetime import datetime, timezone

from fastapi import HTTPException
from pydantic import TypeAdapter, ValidationError

from service.contracts import Contracts
from service.models import Slots, ToolFailure


# 标准解析器支持 Java Instant 纳秒格式；Python 3.10 的 fromisoformat 仅支持部分小数精度。
_CONFIRMATION_TIME = TypeAdapter(datetime)
_CONTEXT_LOG = logging.getLogger(__name__)


@dataclass(repr=False)
class _PreparedCall:
    """内部调用票据：只含已校验网络输入和来源锚点，不持共享state；禁用repr避免暴露正文。"""
    name: str
    payload: dict
    label: str
    task_id: str
    version: int
    call_ref: object
    network_request: object
    task_runtime: object
    context_task_id: object
    readonly: bool
    writing: bool
    started_ns: int
    deadline: object = None


@dataclass(repr=False)
class ReadOutcome:
    """同批只读实际结果或异常；按输入顺序交串行消费者，不对外序列化原始响应/异常。"""
    result: object = None
    error: object = None
    started_ns: int = 0


class RunEngine:
    """管理单轮执行与跨轮恢复；模型不决定身份、价格、资格、凭证或幂等键。"""

    def __init__(self, classifier, extractor, tools, store, planner=None, memory=None, conversation_store=None,context_resolver=None,
                 context_settings=None,intent_policy=None,context_model_resolver=None,task_runtime=None,readonly_scheduler=None):
        """注入三层分类、槽位模型、Spring 工具、持久化和独立重型 Planner。"""
        self.classifier, self.extractor, self.tools, self.store, self.planner = classifier, extractor, tools, store, planner
        # 可选注入保留既有测试/基线；生产装配必须提供真实记忆管理器。
        self.memory = memory
        # 会话采集默认不装配；独立于必须保存的业务 run 检查点，生产留存不开启隐式降级。
        self.conversation_store = conversation_store
        # 解析须显式装配，单纯采集不会改变旧工作流；生产开关与统一装配在调用接入层管理。
        if context_resolver is not None and conversation_store is None:raise ValueError('指代解析需要可信会话账本')
        self.context_resolver=context_resolver
        # 模型入口由通过发布校验的合成部署装配，不替代本地分类和Spring业务确认。
        if context_model_resolver is not None and (context_resolver is None or context_settings is None):
            raise ValueError('模型指代需要规则解析及统一会话')
        self.context_model_resolver=context_model_resolver
        # 注入与采集分离；新语义路径必须有账本和严格工具策略，不能半装配后沿旧写流程兜底。
        if context_settings is not None and (conversation_store is None or intent_policy is None):
            raise ValueError('上下文执行需要可信账本和完整工具策略')
        self.context_settings=copy.deepcopy(context_settings);self.intent_policy=intent_policy
        self.contracts = Contracts()
        # 2.2/2.3只经显式装配的持久任务协调器；旧2.0/2.1不使用新认领或检查点表。
        self.task_runtime=task_runtime
        # 所有run共享生产owner注入的网络调度器；None明确回退串行批次，不在引擎内各建全局池。
        self.readonly_scheduler=readonly_scheduler
        # 2.3入口用该显式标记判断目标协调器是否真正接线；只有TaskRuntime存在时才允许加载合同和证据。
        if task_runtime is not None:
            from service.goal_runtime import GoalRuntime
            self.goal_runtime=GoalRuntime
        else:
            self.goal_runtime=None
        # 正在执行/等待锁的协程持有强引用；任务离开后可回收锁，避免按历史 runId 永久增长。
        self.locks = WeakValueDictionary()
        # 同进程会话采集按短数据库段串行，避免并行DAG节点同时分配同一轮内序号。
        # 不持该锁执行模型或业务HTTP；跨进程仍由真实MySQL CAS负责。
        self.context_locks=WeakValueDictionary()

    async def save(self, state, *, record_pending=True):
        """先固定私有检查点再落库；终态可由调用者将公开停点与答复/闭合一并原子追加。"""
        # 只有明确无写入不明的取消进入此标记；终态包装器会在发送前同事务保存全部事实。
        if state.get('_contextAtomicCancel'):return
        if self.task_runtime is not None and self.task_runtime.active():await self.task_runtime.save(state)
        else:
            # 当前run锁内、交接线程前固定一份独立快照；原生仓储消费所有权，不再第二次复制。
            # 旧测试/兼容仓储只有公开save时保持原防御交接，不能假设任意实现接受私有对象。
            save_owned=getattr(self.store,'save_owned',None)
            if callable(save_owned):await asyncio.to_thread(save_owned,freeze_checkpoint(state))
            else:await asyncio.to_thread(self.store.save,trace_copy(state))
        if record_pending and self.conversation_store is not None and state.get("conversationSource"):
            from conversation.facts import public_pending
            # 私有检查点先成功保存，再投影公开停点；会话记录故障不抹掉已有写入不明检查点。
            await self._record_context(state,"pending",public_pending(state,"checkpoint:"+state["runId"]))

    @staticmethod
    def _bind_conversation_source(state,request):
        """仅绑定 2.1 已校验来源；2.0 不猜 epoch、输入顺序或自动获得列表绑定能力。"""
        if request.schema_version in {"2.1","2.2","2.3"} and request.context.get("conversationSource"):
            state["conversationSource"]=copy.deepcopy(request.context["conversationSource"])
            state["conversationTraceId"]=request.trace_id
            state["contextPolicyVersion"]="context-intent13-r1"

    async def _record_context(self,state,kind,body):
        """单条事件复用批量CAS路径；返回已提交来源引用，工具调用定位保持原协议。"""
        if self.task_runtime is not None and self.task_runtime.active():await self.task_runtime.guard()
        return await self._record_context_batch(state,((kind,body),))

    async def _record_context_batch(self,state,items,*,checkpoint=None):
        """同scope短锁内一次CAS；可附加同库检查点共用事务，不在锁内执行模型或业务HTTP。"""
        source=state.get('conversationSource')
        if self.conversation_store is None or not source:return
        key=(state['userId'],state['sessionId'],source['conversationEpoch'])
        lock=self.context_locks.setdefault(key,asyncio.Lock())
        async with lock:return await self._append_context_batch(state,items,checkpoint=checkpoint)

    def _append_context_checkpoint(self,scope,events,version,checkpoint,*,connection=None,preparation=None):
        """同一MySQL事务追加控制事实并保存私有状态；私有保存异常使公开事件整体回滚。

        仅复用已确认相同引擎的两仓储，不执行外部调用。CAS冲突不更新检查点，
        由上层重新读取版本有限重试；``preparation`` 只允许与当前连接一起复用本轮读取材料，
        成功返回原追加结果供来源定位。
        """
        if self.store.engine is not self.conversation_store.engine:raise ValueError('控制事务不能跨引擎')
        if connection is None:
            if preparation is not None:raise ValueError('追加准备不能跨事务复用')
            with self.store.engine.begin() as active:
                return self._append_context_checkpoint(scope,events,version,checkpoint,connection=active)
        # 连接合法性由两仓储分别复核；提供者负责提交，不能在保存公开事实后提前提交私有状态。
        result=self.conversation_store.append_events(scope,events,version,connection=connection,preparation=preparation)
        if result.status in {'accepted','duplicate'}:self.store.save(checkpoint,connection=connection)
        return result

    async def _append_context_batch(self,state,items,*,checkpoint=None):
        """固定公开输入后一次原子追加，有限CAS重试；冲突不能留下半份终态或伪造完整历史。

        普通业务私有检查点先独立保存，纯取消可附加检查点共用事务。投影失败标记contextFault并记录类型，
        不重发业务工具，不覆盖写入不明状态，也不能通过换用户序号掩盖原文冲突。
        """
        source=state.get('conversationSource')
        if self.conversation_store is None or not source:return
        from conversation.models import ConversationScope
        items=copy.deepcopy(tuple(items));label=','.join(kind for kind,_ in items)
        try:
            scope=ConversationScope(user_id=state['userId'],session_id=state['sessionId'],epoch=source['conversationEpoch'])
            # 先冻结身份和正文；同一个受限工作线程完成位置读取、递归校验及CAS，
            # 避免并发会话在主事件循环反复构造JSON事件，也不在两次线程切换间扩大竞争窗口。
            reference,reason=await asyncio.to_thread(self._append_context_attempts,scope,copy.deepcopy(source),
                state['runId'],state['conversationTraceId'],items,checkpoint)
            if reference is not None:return reference
            _CONTEXT_LOG.warning('会话记录未提交 runId=%s kind=%s reason=%s',state['runId'],label,reason)
        except Exception as error:
            _CONTEXT_LOG.warning('会话记录故障 runId=%s kind=%s type=%s',state['runId'],label,type(error).__name__)
        state['contextFault']=True

    def _append_context_attempts(self,scope,source,run_id,trace_id,items,checkpoint):
        """工作线程内有限重试，返回已提交引用或拒绝原因；不修改调用方状态、不执行外部HTTP。"""
        from conversation.models import ConversationEvent
        for _ in range(3):
            # 每次竞争重试都使用新的事务快照；一次准备同时取得版本、来源序号、事件和摘要，
            # 随后的条件 UPDATE 才取得写锁并执行 CAS。准备与追加必须共用连接，不能跨事务复用旧视图。
            with self.conversation_store.engine.begin() as connection:
                preparation=self.conversation_store.prepare_append(scope,source['sourceMessageId'],connection=connection)
                current=preparation['scope'];version=0 if current is None else current['version'];next_seq=preparation['next_seq']
                events=[]
                for kind,body in items:
                    # 原文始终使用序号0；派生事实连续分配并建立同批来源引用。
                    seq=0 if kind=='user' else next_seq
                    if kind!='user':next_seq+=1
                    public_body=copy.deepcopy(body)
                    if kind in {'tool_result','pending'}:
                        event_ref=source['sourceMessageId']+':'+str(seq)
                        if kind=='tool_result':public_body['tool_call_refs']=public_body.get('source_refs',[])
                        public_body['source_refs']=[event_ref]
                        for entity in public_body.get('objects',[]) if kind=='tool_result' else []:entity['source_refs']=[event_ref]
                    events.append(ConversationEvent(source_id=source['sourceMessageId'],turn_seq=source['turnSequence'],event_seq=seq,
                        run_id=run_id,trace_id=trace_id,kind=kind,body=public_body))
                # 只有确定性控制可共用私有检查点；普通事实只保存公开事件，提交完成才返回引用。
                if checkpoint is None:
                    result=self.conversation_store.append_events(scope,tuple(events),version,connection=connection,preparation=preparation)
                else:
                    result=self._append_context_checkpoint(scope,tuple(events),version,checkpoint,connection=connection,
                        preparation=preparation)
            if result.status in {'accepted','duplicate'}:return source['sourceMessageId']+':'+str(events[-1].event_seq),''
            collision=(all(kind!='user' for kind,_ in items) and result.reason=='source_body_conflict' and result.version>version)
            if result.reason!='stale_version' and not collision:break
        return None,result.reason

    async def preflight(self, request):
        """准入前只读核验：所有者及协议优先，2.2权威来源回读绝不认领turn。"""
        state = await asyncio.to_thread(self.store.load, request.run_id)
        RunEngine._verify_state_owner(state, request)
        if request.schema_version in {'2.2','2.3'}:
            if self.task_runtime is None:raise HTTPException(503,'任务生命周期执行链路尚未装配')
            await self.task_runtime.preflight(request)
        return state

    @staticmethod
    def _verify_state_owner(state, request):
        """复用同一归属/协议断言；只判断已读状态，不打开事务或改变输入。"""
        if state and (state['userId'] != request.user_id or state['sessionId'] != request.session_id):
            raise HTTPException(403, '任务不属于当前会话')
        if state and state.get('intentSchemaVersion') != '2.0':
            raise HTTPException(409, '任务版本不兼容，请在原版本继续或新建会话')
        if state and state.get('contextProtocolVersion', '2.0') != request.schema_version:
            raise HTTPException(409, '上下文协议不兼容，请先在原版本结束当前任务')

    async def authorize(self, request):
        """复核归属及协议后返回同一检查点；拒绝跨用户/会话或版本冲突，避免检查后另读未鉴权状态。"""
        if request.schema_version in {'2.2','2.3'} and (self.task_runtime is None or not self.task_runtime.active()):
            if self.task_runtime is None:raise HTTPException(503,'任务生命周期执行链路尚未装配')
            await self.task_runtime.admit(request)
        state = await asyncio.to_thread(self.store.load, request.run_id)
        # 认领后的当前读仍重新核验，入口预读不能取代事务内/执行时的最新状态边界。
        RunEngine._verify_state_owner(state, request)
        return state

    @observed("run.total",trace_argument="request")
    async def execute(self, request, emit):
        """按已协商协议执行；持久任务协议委托协调器，不落入旧版取消/填槽流程兜底。"""
        if request.schema_version in {'2.2','2.3'}:
            if self.task_runtime is None:raise HTTPException(503,'任务生命周期执行链路尚未装配')
            return await self.task_runtime.execute(self,request,emit)
        if request.schema_version=='2.0' and self.context_settings is not None:
            # 2.0契约禁止可信来源字段，不能要求旧活动run满足新上下文供应器的前置。
            # 仅为本次请求建立执行视图，不原地切换共享开关，避免并发2.1/2.2请求丢失栅栏。
            # 浅拷贝保留分类/模型/工具/仓库/调度器以及同run互斥锁；不创建连接或新的资源所有者。
            legacy=copy.copy(self)
            legacy.context_settings=None;legacy.context_resolver=None;legacy.context_model_resolver=None
            legacy.intent_policy=None;legacy.conversation_store=None
            legacy.task_runtime=None;legacy.goal_runtime=None
            # 原工作流仍在锁内重新核归属与检查点版本；不能靠选择2.0执行其他用户或新协议run。
            return await legacy._execute_workflow(request,emit)
        return await self._execute_workflow(request,emit)

    async def _execute_workflow(self, request, emit):
        """执行一轮并保存暂停或终态；同一任务串行处理，不能重复提交等待中的写操作。"""
        lock = self.locks.setdefault(request.run_id, asyncio.Lock())
        async with lock:
            # 任务锁内重新鉴权并复用其精确快照；入口预检查不能替代这里的最新归属/版本校验。
            state = await self.authorize(request)
            before_context=None
            if self.context_resolver is not None and state and state.get('contextClarification'):
                # 澄清答案先核对输入追加前的版本；本轮用户事件本身不应使冻结候选立即过期。
                try:before_context=await self._context_snapshot(request,require_current=False)
                except Exception:before_context=None
            context_identity=dict(runId=request.run_id,userId=request.user_id,sessionId=request.session_id)
            self._bind_conversation_source(context_identity,request)
            deferred_events=[]
            atomic_cancel=(request.schema_version not in {'2.2','2.3'} and state is not None and state.get('status') in {'waiting_input','waiting_confirmation'}
                and not state.get('inFlightWrite') and request.query.strip() in {'取消','取消操作','取消退款','取消投诉'}
                and context_identity.get('conversationSource') and self.conversation_store is not None
                and getattr(self.store,'engine',None) is self.conversation_store.engine)
            if atomic_cancel:
                # 不执行模型/工具的确定性控制可把本轮完整事实一次提交；不会推迟任何业务授权校验。
                state['_contextAtomicCancel']=True;deferred_events.append(('user',{'text':request.query}))
            else:await self._record_context(context_identity,"user",{"text":request.query})
            if context_identity.get("conversationSource",{}).get("historyRecorded") is False:
                if atomic_cancel:deferred_events.append(('source_gap',{'reason':'spring_history_not_recorded'}))
                else:await self._record_context(context_identity,"source_gap",{"reason":"spring_history_not_recorded"})
            if context_identity.get("conversationSource"):
                # 候选数组只能来自 Spring 的已校验证据；客户端只有 selectionRef，不能自行上传证据。
                selection=request.context.get("selectionRef",{})
                for evidence in request.context.get("presentationEvidence",[]):
                    associated=(evidence["presentationId"]==selection.get("presentationId") and evidence["version"]==selection.get("version"))
                    body=dict(evidence=evidence,association_source_id=context_identity['conversationSource']['sourceMessageId'] if associated else None)
                    if atomic_cancel:deferred_events.append(('presentation',body))
                    else:await self._record_context(context_identity,'presentation',body)
            if state is not None:self._bind_conversation_source(state,request)
            # 同一输入的所有模型共享一次固定快照。供应器在线程中读取，只在本地未中或
            # 后续确需抽槽时调用；绝不把改写句送回本地规则，也不在重型兜底换版本。
            context_session=None
            def context_supplier():
                """在分类线程内延迟构造固定会话；来源/预算失败由前台恢复澄清。"""
                nonlocal context_session
                if context_session is None:
                    from conversation.models import ConversationScope
                    from conversation.session import ContextSession,ContextUnavailable
                    source=context_identity.get('conversationSource')
                    if request.schema_version not in {'2.1','2.2','2.3'} or not source or context_identity.get('contextFault'):
                        raise ContextUnavailable('本轮可信来源未就绪，请重新选择对象')
                    scope=ConversationScope(user_id=request.user_id,session_id=request.session_id,epoch=source['conversationEpoch'])
                    task_runs=None
                    if request.schema_version in {'2.2','2.3'}:
                        # 指代解析也必须先隔离，不能先在全会话解析退款对象再过滤模型窗口。
                        active=self.task_runtime.current.get() if self.task_runtime is not None else None
                        if active is None:raise ContextUnavailable('任务上下文缺少可信执行认领')
                        task_runs=self.task_runtime.store.runs_for_task(active['fence'],active['owner'])
                        # 2.2按同库受理清单核对每轮原文，控制占用全局序号不代表本任务丢失历史。
                        snapshot=self.task_runtime.store.task_context_snapshot(scope,request.run_id,task_runs)
                    else:
                        # 旧协议仍使用原全会话缺口规则；2.2分支不重复加载同一大快照。
                        snapshot=self.conversation_store.load_snapshot(scope)
                    if not snapshot.active or snapshot.source_gap:raise ContextUnavailable('会话来源不完整，请重新选择对象')
                    if not any(row.kind=='user' and row.source_id==source['sourceMessageId'] and row.body.get('text')==request.query for row in snapshot.events):
                        raise ContextUnavailable('本轮原文未保存，请稍后重试')
                    resolution=self.context_resolver(request.query,snapshot,request.context.get('selectionRef'),source_id=source['sourceMessageId']) if self.context_resolver else None
                    context_session=ContextSession(snapshot,request.run_id,self.context_settings,current_source_id=source['sourceMessageId'],resolution=resolution,task_run_ids=task_runs)
                return context_session
            downstream_emit=emit
            async def record_emit(kind,payload,status='running',**metadata):
                """登记实际最终输出及闭合事件，不生成原生工具消息或用户已看见的虚假证明。"""
                owner=state if state is not None else context_identity
                terminal=kind in {'run_completed','input_required','confirmation_required','error'}
                if terminal:
                    from conversation.facts import public_copy,public_pending
                    items=list(deferred_events)
                    # 完成状态的私有检查点已保存，公开停点与答复/闭合一次CAS；暂停已有停点不重复追加。
                    if kind=='run_completed':items.append(('pending',public_pending(owner,'checkpoint:'+owner['runId'])))
                    if kind!='error':items.append(('assistant',dict(intent=owner.get('intent'),event_type=kind,**public_copy(payload))))
                    items.append(('turn_closed',dict(status=status)))
                    checkpoint=copy.deepcopy(owner) if owner.pop('_contextAtomicCancel',False) else None
                    if checkpoint is not None:checkpoint.pop('_contextAtomicCancel',None)
                    committed=await self._record_context_batch(owner,tuple(items),checkpoint=checkpoint)
                    if checkpoint is not None and committed is None:
                        # 原子取消失败不能对外承诺已取消；原文保留给随后错误出口重新登记，绝不调用业务工具。
                        raise ToolFailure('UNAVAILABLE','取消状态保存失败，请稍后核查当前任务状态',retryable=True)
                    deferred_events.clear()
                    if kind=='input_required' and owner.get('contextClarification') and not owner.get('contextFault'):
                        # 最终追问/闭合也会推进工作版本；先冻结私有候选版本，断流后不再依赖任何写入。
                        final=await self._context_snapshot(request)
                        owner['contextClarification']['context_version']=final.version
                        await asyncio.to_thread(self.store.save,copy.deepcopy(owner))
                    if getattr(self,'summary_worker',None) is not None and not owner.get('contextFault'):
                        # Spring见到任一终态会结束NDJSON读取；摘要只持久入队，必须早于终态发送避免取消丢队列。
                        from conversation.summary import enqueue_remote_turns
                        from conversation.models import ConversationScope
                        source=owner.get('conversationSource')
                        # 总输入轮尚未超过近期窗口时，不可能有远期完整轮，省去必然空的数据库读取。
                        if source and source['turnSequence']>self.summary_worker.budget.profile.recent_turns:
                            scope=ConversationScope(user_id=request.user_id,session_id=request.session_id,epoch=source['conversationEpoch'])
                            try:await asyncio.to_thread(enqueue_remote_turns,self.conversation_store,scope,self.summary_worker.budget.profile,
                                'context-intent13-r1',self.summary_worker.model_parameters)
                            except Exception as error:_CONTEXT_LOG.warning('摘要触发未完成 runId=%s type=%s',request.run_id,type(error).__name__)
                elif kind in {'card','text_delta'}:
                    from conversation.facts import public_copy
                    await self._record_context(owner,'assistant',dict(intent=owner.get('intent'),event_type=kind,**public_copy(payload)))
                # 只有本轮公开事实及必要入队已处理后才发布；账本故障仍由contextFault保留，不伪装完整。
                await downstream_emit(kind,payload,status,**metadata)
            emit=record_emit
            await emit("run_started", {})
            try:
                if state is None or state.get('contextClassificationPending'):
                    # 入口仅输出十三类唯一标签；复合任务不再附带另一个主意图或复杂度布尔。
                    await emit("progress", dict(stepId="classify", label="正在理解请求", stepStatus="running"))
                    validated_input=state.get('taskInputDecision') if request.schema_version in {'2.2','2.3'} and state else None
                    if validated_input and validated_input.get('intent'):
                        # 分类来自同库归属回执且原文摘要已与Spring许可匹配，不能再分类反向改变已创建task。
                        from types import SimpleNamespace
                        decision=SimpleNamespace(intent=validated_input['intent'])
                    else:
                        decision = await asyncio.to_thread(self.classifier.decide, request.query, request.trace_id,
                            **({'context_supplier':context_supplier} if self.context_settings is not None else {}))
                    await emit("intent_decided", dict(intent=decision.intent))
                    await emit("progress", dict(stepId="classify", label="已理解请求", stepStatus="succeeded"))
                    checkpoint_version=state.get('checkpointVersion',0) if state is not None else 0
                    state = dict(runId=request.run_id, userId=request.user_id, sessionId=request.session_id,
                                 intent=decision.intent, intentSchemaVersion="2.0", contextProtocolVersion=request.schema_version,
                                 phase="initial", slots={}, status="running")
                    if request.schema_version in {'2.2','2.3'}:state['checkpointVersion']=checkpoint_version
                    if validated_input:state['taskInputDecision']=copy.deepcopy(validated_input)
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
                    if (self.context_settings is None and not request.context.get("comparisonDeals")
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
                if request.schema_version not in {'2.2','2.3'} and request.query.strip() in {"取消", "取消操作", "取消退款", "取消投诉"}:
                    await self._finish(state, emit, "已取消本次操作", "cancelled")
                    return
                # 暂停的退款先辨别新自由文本；问候结束旧任务，不能被补成原因或继续确认。
                if request.schema_version not in {'2.2','2.3'} and await self._interrupt_refund_with_greeting(state, request, emit,
                        context_supplier=context_supplier if self.context_settings is not None else None):
                    return
                # 已受理的重准备只重用原计划，不把“重新准备”再次解释为对旧报价/套餐的模糊指代。
                # 仍构造本轮可信来源快照，随后DAG重新核验原目标/对象、重新读取知识并取得新准备。
                refresh_plan=False
                if self.context_settings is not None:
                    if state['intent'] in {'greeting','out_of_scope'} and not request.context.get('comparisonDeals'):
                        # 已命中的无工具常量回复不依赖历史，派生采集故障不能强迫读取供应器。
                        state['contextPurpose']='chat' if state['intent']=='greeting' else 'unsupported'
                    else:
                        session=await asyncio.to_thread(context_supplier)
                        if context_identity.get('contextFault'):state['contextFault']=True
                        state['contextVersion']=session.snapshot.version
                        refresh_plan=self._trusted_plan_refresh(state,request)
                        # 已确认原动作沿原凭证链继续；对象修订仍先由下面的独立消歧层使旧确认失效。
                        pure_control=request.query.strip() in {'确认','确认退款','确认投诉','确认购买','确认下单','确认支付','确认创建团购订单',
                            '确认模拟支付','确认提交退款申请','确认提交投诉','confirm','就这个'}
                        if (state['intent']=='composite' and state.get('plan') and state.get('phase')=='confirmation'
                                and not state.get('contextClarification') and (not pure_control or request.context.get('selectionRef',{}).get('ordinal'))):
                            # 本期不自动重规划已准备复合图；修订文字/新对象选择不能消费原计划确认。
                            await self._context_pause(state,request,emit,session.snapshot,[],
                                '当前复合计划已准备。修改内容请回复“取消当前任务”后重新发起；保留原计划请回复“继续当前任务”。','task_switch')
                            return
                        purpose_wait=state.get('contextClarification',{}).get('kind')=='purpose'
                        if (not refresh_plan and not request.context.get('comparisonDeals') and not (state.get('phase')=='confirmation' and pure_control and not purpose_wait)
                                and (not state.get('contextClarification') or purpose_wait)):
                            # 纯确认、候选澄清答案和非业务类不额外调用模型；固定结果供解释和执行共享。
                            if (self.context_model_resolver is not None and not state.get('contextClarification')
                                    and not self._awaiting_goal_definition(state)
                                    and state['intent'] not in {'greeting','chitchat','faq','out_of_scope'}
                                    and not self._strict_quantity_answer(state,request)
                                    and self._explicit_quantity_correction(state,request.query,session,
                                        allow_short_revision=request.schema_version in {'2.2','2.3'}) is None
                                    and not self._explicit_id_without_reference(request.query,session.resolution)):
                                session.resolution=await self.context_model_resolver(request.query,session,request.context.get('selectionRef'))
                            if not await self._interpret_context(state,request,emit,session):return
                if not refresh_plan and await self._handle_context_reference(state,request,emit,before_context,session=context_session):
                    return
                # 用户在对比页显式选择了只读比较；原三层分类仍已执行并记录，执行范围限制为可信公开事实回答。
                # 任意问题或确认布尔都不能让该入口准备/执行交易，也不把选择字段当作新的关键词意图分类。
                if request.context.get("comparisonDeals"):
                    from service.compare import compare_selected
                    await compare_selected(self, state, request, emit,session=context_session)
                elif state["intent"] == "composite":
                    await self._dag(state, request, emit,context_session=context_session)
                elif self.context_settings is not None and (state.get('contextPurpose')=='unsupported' or
                        state.get('contextPurpose')=='pay' and not state.get('prepared',{}).get('paymentConfirmationGrantId')):
                    await self._finish(state,emit,'当前工具暂不支持该操作；请在对应业务详情或支付入口查看和处理。')
                elif self.context_settings is not None and state.get('contextPurpose')=='query' and state['intent'] in {'refund_after_sale','complaint'}:
                    await self._context_read(state,request,emit)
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
                        message = (await self.extractor.chat(chat_query) if self.context_settings is None
                                   else await self.extractor.chat(chat_query,session=context_session))
                    else:
                        message = "你好，我是饭搭子助手。" if state["intent"] == "greeting" else "暂时无法处理这个请求。"
                    await self._finish(state, emit, message)
                else:
                    await self._read(state, request, emit)
            except ValueError as error:
                from conversation.session import ContextUnavailable
                # 只有上下文稳定错误可恢复为追问；其他编程/协议错误交原HTTP异常边界处理。
                if not isinstance(error,ContextUnavailable) and '所需上下文暂不可用' not in str(error):raise
                # 尚未得到分类时保存明确的待分类检查点；None不是一级标签，不发intent_decided，
                # 恢复后仍从原句整句规则入口重试，不能把来源故障固化为out_of_scope。
                state=state or dict(runId=request.run_id,userId=request.user_id,sessionId=request.session_id,intent=None,
                    contextClassificationPending=True,intentSchemaVersion='2.0',contextProtocolVersion=request.schema_version,
                    phase='initial',slots={},query=request.query)
                self._bind_conversation_source(state,request)
                await self._pause(state,emit,'query','上下文来源或预算暂不可用，请缩小范围或重新选择对象。')
            except ToolFailure as error:
                # 写结果不确定不能承诺未发生，也不能诱导盲目重试；先保留状态供后续事实核查。
                state = state or dict(runId=request.run_id, userId=request.user_id, sessionId=request.session_id)
                # 2.2未知写仍属于原活动任务；保留原等待停点和执行键，协调器不向Spring补交失败终态。
                # 旧2.0/2.1的既有失败行为不变；明确拒绝且可证明未写入时仍正常结束失败。
                if request.schema_version in {'2.2','2.3'} and error.uncertain:
                    state.update(uncertain=True)
                else:state.update(status="failed", uncertain=error.uncertain)
                await self.save(state)
                await emit("error", dict(code=error.code, message=str(error), retryable=error.retryable and not error.uncertain), "failed")

    @staticmethod
    def _explicit_id_without_reference(query,resolution):
        """只省去本轮明确UUID的历史候选网络请求，不分类、不授信资源，也不取消冲突检查。

        规则已发现代词、序数、页面冲突时不能走此门；新UUID仍须原句槽位校验和
        Spring真实查证。边界限制防止从较长标识中截出另一资源ID。
        """
        return ((resolution or {}).get('status')=='not_needed' and re.search(
            r'(?<![0-9a-zA-Z])[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}(?![0-9a-zA-Z])',query) is not None)

    @staticmethod
    def _explicit_quantity_correction(state,query,session,*,allow_short_revision=False):
        """只解释已等待确认的购买任务中完整、明确的份数修订，不参与一级意图识别。

        必须有同run唯一活跃数量事实且与私有槽位一致；缺事实、复合目标、其他文案、
        超范围数值一律交原模型/澄清路径，不猜目的、对象或授权。
        allow_short_revision仅由2.2请求协议决定；允许完整“改成N份”，旧协议仍只接受原表达。
        """
        # 恢复转换器会清授权并把确认阶段退回initial；只认它生成的同代次标记，不能把任意初始购买当旧任务修订。
        generation=state.get('executionGeneration')
        restored=(allow_short_revision and state.get('phase')=='initial' and state.get('status')=='waiting_confirmation'
            and type(generation) is int and generation>1 and state.get('freshActionGeneration')==generation
            and not any(state.get(key) for key in ('prepared','plan','inFlightWrite','uncertain','paymentResumeOrderId','completedActionReceipt')))
        if (state.get('intent')!='group_buy_order' or state.get('contextPurpose')!='purchase'
                or not (state.get('phase')=='confirmation' or restored)):return None
        # 审核的完整字段表达均只限定购买份数；2.2可带“购买数量”字段名，不能附加新目标。
        # 仅在唯一真实旧数量事实/原购买目的/确认停点成立时适用，人数、否定或复合指令仍交原校验。
        pattern=(r'(?:(?:购买)?数量(?:改为|改成|修改成)|改成)([1-9][0-9]?|100)份'
            if allow_short_revision else r'数量改为([1-9][0-9]?|100)份')
        match=re.fullmatch(pattern,query.strip())
        if not match:return None
        prior=[row for row in session.facts('group_buy_order')['constraints'] if row.get('field')=='quantity'
            and row.get('status')=='active' and row.get('scope')=='current_run' and row.get('goal_ref') is None]
        if len(prior)!=1 or prior[0].get('value')!=state.get('slots',{}).get('quantity'):return None
        # 程序只引用真实旧fact_id；新原句仍由原候选验证器核验单位、区间、范围和替代关系。
        return dict(status='ready',purpose='purchase',purpose_evidence=query,turn_role='correction',
            slots={'quantity':int(match[1])},objects=[],unsupported_conditions=[],candidates=[dict(field='quantity',
                value=int(match[1]),operation='replace',scope='current_run',raw=query,start=0,end=len(query),
                confidence=1.,supersedes=prior[0]['fact_id'])])

    @staticmethod
    def _trusted_task_text_answer(state,request,session):
        """返回已受理首次自由文本字段的原文解释，条件不全返回None交原模型。

        仅2.2的同task continue回执、正文摘要和同run真实pending/user事件同时成立时
        适用；只填未提供的退款原因或投诉主题/正文，不识别新意图、不处理修订、
        不继承对象核验或确认。保留完整用户原文，避免重复模型抽取制造错误区间。
        """
        import hashlib
        field=state.get('phase');intent=state.get('intent');decision=state.get('taskInputDecision') or {}
        purposes={'refund_after_sale':('prepare_refund',{'reason':500}),
            'complaint':('prepare_complaint',{'subject':255,'description':2000})}
        # 输入校验：受理阶段已验证归属，仍逐项核对私有停点、目标与本轮原文，不能凭模型原因码绕过。
        if (request.schema_version not in {'2.2','2.3'} or intent not in purposes or state.get('status')!='waiting_input'
                or state.get('contextPurpose')!=purposes[intent][0] or field not in purposes[intent][1]
                or state.get('slots',{}).get(field) or any(state.get(key) for key in ('plan','prepared','uncertain','inFlightWrite'))
                or not 1<=len(request.query.strip())<=purposes[intent][1][field]
                or decision.get('action')!='continue' or decision.get('targetTaskId')!=state.get('conversationTaskId')
                or decision.get('reasonCode') in {'show_current_stop','reviewed_exact','verified_confirmation'}
                or not state.get('conversationTaskId') or decision.get('newRequest') is not None
                or decision.get('executionQuerySha256')!=hashlib.sha256(request.query.encode()).hexdigest()):return None
        # 来源规范化：只接受当前任务绑定run中的本轮user，以及更早同run同字段pending的真实事件引用。
        if (session.task_run_ids is None or session.run_id not in session.task_run_ids
                or state.get('runId')!=session.run_id or session.snapshot.source_gap):return None
        users=[row for row in session.snapshot.events if row.kind=='user' and row.run_id==session.run_id
            and row.source_id==session.current_source_id and row.body.get('text')==request.query]
        stops=[row for row in session.snapshot.pending if row.get('run_id')==session.run_id and row.get('intent')==intent
            and row.get('status')=='waiting_input' and row.get('business_phase')==field]
        if len(users)!=1 or len(stops)!=1:return None
        if not any(row.kind=='pending' and row.run_id==session.run_id and row.turn_seq<users[0].turn_seq
            and row.source_id+':'+str(row.event_seq) in stops[0].get('source_refs',[])
            and row.body.get('business_phase')==field and row.body.get('status')=='waiting_input'
            for row in session.snapshot.events):return None
        # 已有字段事实属于纠正流程，本入口不替换它；新字段完整区间继续交现有事实校验和领域准备。
        if any(row.get('field')==field and row.get('status')=='active' for row in session.facts(intent)['constraints']):return None
        return dict(status='ready',purpose=purposes[intent][0],purpose_evidence=request.query,turn_role='answer',
            slots={field:request.query},objects=[],unsupported_conditions=[],candidates=[dict(field=field,value=request.query,
                raw=request.query,start=0,end=len(request.query),operation='set',scope='current_run',confidence=1.)])

    @staticmethod
    def _awaiting_goal_definition(state):
        """判断是否仅在等待初始目标说明，不把“这个目标”解释为订单或券的对象指代。

        状态来自已鉴权检查点；只有尚未建立计划、无准备/动作/效果的复合目标追问适用。
        本分流不接受计划或授予工具权限，补充原文仍交Planner及逐目标来源/对象/授权校验。
        已有对象澄清或未知写必须留在原安全门控，不用此路径清除历史冲突。
        """
        return (state.get('intent')=='composite' and state.get('phase')=='goal_clarification'
            and state.get('status')=='waiting_input'
            and not any(state.get(key) for key in ('plan','taskActions','completedTasks','prepared',
                'uncertain','inFlightWrite','contextClarification','goalOutcomes','goalEvidenceRefs')))

    @staticmethod
    def _trusted_plan_refresh(state,request):
        """本轮可信受理与恢复检查点一致时，允许直接重验原图，绝不授予写入或旧确认权限。

        仅由已完成认领及来源核验的执行流程调用。正文摘要、原任务/run、恢复代次都要匹配；
        修订、新请求、旧准备或未知写入不适用，继续走原解释和澄清流程。
        """
        import hashlib
        decision=state.get('taskInputDecision') or {}
        fence=request.context.get('taskAdmission',{}).get('fence',{})
        generation=fence.get('executionGeneration')
        return (request.schema_version=='2.3' and state.get('intent')=='composite' and bool(state.get('plan'))
            and state.get('phase')=='initial' and state.get('status') in {'waiting_input','waiting_confirmation'}
            and not any(state.get(key) for key in ('prepared','uncertain','inFlightWrite','contextClarification'))
            and state.get('runId')==request.run_id==fence.get('runId')
            and bool(state.get('conversationTaskId')) and state['conversationTaskId']==fence.get('conversationTaskId')==decision.get('targetTaskId')
            and type(generation) is int and generation>0 and state.get('freshActionGeneration')==generation
            and decision.get('action')=='continue' and decision.get('reasonCode')=='refresh_action_confirmation'
            and decision.get('newRequest') is None
            and decision.get('executionQuerySha256')==hashlib.sha256(request.query.encode()).hexdigest())

    @staticmethod
    def _strict_quantity_answer(state,request):
        """可信数量归属与私有停点双重匹配；仅完整ASCII整数可跳过模型，不承接其他字段或复合指令。"""
        return (request.schema_version in {'2.2','2.3'} and state.get('taskInputDecision',{}).get('reasonCode')=='strict_quantity'
            and state.get('intent')=='group_buy_order' and state.get('contextPurpose')=='purchase' and state.get('phase')=='quantity'
            and state.get('status')=='waiting_input' and request.query.isascii() and request.query.isdecimal() and 1<=int(request.query)<=99)

    @staticmethod
    def _trusted_parameterless_purpose(state,request):
        """复用同一原文已持久验证的无参数优惠券目的，条件不完整时返回 ``None``。

        受理层已经用十三类分类和类内解释器核验新任务，并把原文摘要、意图与目的原子保存。
        本入口仅消除执行阶段对相同原文的第二次随机解释；对象仍由可信账本解析，工具仍经
        目的策略和 Spring 身份边界核验。任何旧协议、跟进任务、摘要不一致或跨意图结果
        都继续走原模型，不能借本地快速路径补目的或扩大工具权限。
        """
        import hashlib
        decision=state.get('taskInputDecision') or {}
        # 目前只有本人优惠券读取/能力边界不需要业务槽位；其他意图仍须解释对象和限制。
        if (request.schema_version not in {'2.2','2.3'} or state.get('intent')!='coupon'
                or decision.get('action')!='insert' or decision.get('targetTaskId') is not None
                or decision.get('intent')!='coupon' or decision.get('purpose') not in {'query','unsupported'}
                or decision.get('newRequest')!=request.query
                or decision.get('executionQuerySha256')!=hashlib.sha256(request.query.encode()).hexdigest()):return None
        return dict(status='ready',purpose=decision['purpose'],purpose_evidence=request.query,turn_role='new_task',
            slots={},objects=[],unsupported_conditions=[],candidates=[])

    async def _interpret_context(self,state,request,emit,session):
        """解释当前目的并保存经原文校验的限制；失败保持等待，不能沿历史写目的兜底。"""
        intent=state['intent']
        if intent in {'greeting','chitchat','out_of_scope','faq'}:
            state['contextPurpose']={'greeting':'chat','chitchat':'chat','out_of_scope':'unsupported','faq':'explain'}[intent]
            return True
        if intent=='composite':return True
        # 明确的同任务数量修订已有完整依据，无需让模型重新猜测原购买对象及纠正引用。
        typed_quantity=self._strict_quantity_answer(state,request)
        # 裸数字只有可信归属回执与私有数量停点同时匹配才按份数解释；不补写“份”到用户原句。
        result=(dict(status='ready',purpose='purchase',purpose_evidence=request.query,turn_role='answer',slots={'quantity':int(request.query)},
            objects=[],unsupported_conditions=[],candidates=[]) if typed_quantity else self._explicit_quantity_correction(
                state,request.query,session,allow_short_revision=request.schema_version in {'2.2','2.3'}))
        # 无参数优惠券目标已在受理事务中核验过；复用同原文回执，避免重复模型出现目的漂移。
        if result is None:result=self._trusted_parameterless_purpose(state,request)
        text_answer=self._trusted_task_text_answer(state,request,session) if result is None else None
        if text_answer is not None:result=text_answer
        if result is None:result=await self.extractor.interpret(request.query,request.context,intent,session)
        if result['status']!='ready':
            # 原始模型正文可能包含私有上下文，检查点只保存程序校验器给出的稳定原因码。
            # 非标准适配器缺码时仍拒绝，并使用通用码，不把任意异常文字扩散到诊断结果。
            reason=result.get('reasonCode')
            if not isinstance(reason,str) or not re.fullmatch(r'[a-z_]{1,80}',reason):reason='invalid_result'
            state['contextInterpretationFailure']={'reasonCode':reason}
            # 类内解释与对象选择拥有独立等待，业务原因/正文/确认阶段不能被统一query覆盖。
            await self._context_pause(state,request,emit,session.snapshot,[],
                '当前目的或对象存在歧义，请明确要查询的信息或要申请的操作。','purpose');return False
        expected=(state.get('taskInputDecision',{}).get('purpose') or state.get('contextPurpose')) if request.schema_version in {'2.2','2.3'} else None
        if expected is not None and result['purpose']!=expected:
            # 新run在切换前已验证目的，在途run沿原目的；抽槽不能把只读查询升级为办理，或把原订单支付改为再购买。
            await self._context_pause(state,request,emit,session.snapshot,[],
                '本轮业务目的与已受理目标不一致，请明确继续查询还是发起新的办理任务。','purpose');return False
        # 本轮解释已有效，清除旧拒绝停点的诊断，避免成功状态被上一次失败标记污染。
        state.pop('contextInterpretationFailure',None)
        if state.get('contextClarification',{}).get('kind')=='purpose':state.pop('contextClarification',None)
        # 新任务建议只触发切换询问；不能把它当原业务原因或自动调度另一任务。
        if (request.schema_version not in {'2.2','2.3'} and state.get('contextPurpose')
                and state.get('status') in {'waiting_input','waiting_confirmation'} and result['turn_role']=='new_task'):
            await self._context_pause(state,request,emit,session.snapshot,[],
                '当前还有未完成事项，请回复继续原任务或取消原任务。','task_switch');return False
        old_slots=copy.deepcopy(state['slots']);changes=result['slots']
        from conversation.facts import validate_candidate
        source=session.current_source_id+':0';existing=copy.deepcopy(session.facts(intent)['constraints']);unresolved=[]
        candidates=copy.deepcopy(result['candidates'])
        # 槽位数量已通过本轮原句及份/套单位校验，也必须保留为有出处的已知限制。
        # 模型显式提交过数量候选时仍逐条严格校验，不自动修补其非法下标或纠正引用。
        if intent=='group_buy_order' and result['purpose']=='purchase' and 'quantity' in changes and not any(
                row.get('field')=='quantity' for row in candidates):
            prior=[row for row in existing if row.get('field')=='quantity' and row.get('status')=='active'
                and row.get('scope')=='current_run' and row.get('goal_ref') is None]
            if len(prior)!=1 or prior[0].get('value')!=changes['quantity']:
                # 只引用唯一真实旧事实；多旧值不猜目标，由原验证器拒绝冲突并触发澄清。
                old=prior[0] if len(prior)==1 else None
                candidates.append(dict(field='quantity',value=changes['quantity'],operation='replace' if old else 'set',
                    scope='current_run',raw=request.query,start=0,end=len(request.query),confidence=1.,
                    supersedes=old['fact_id'] if old else None))
        for candidate in candidates:
            typed_field='quantity' if typed_quantity else state['phase'] if text_answer is not None else None
            fact=validate_candidate(request.query,candidate,source,existing,entities=session.snapshot.entities,typed_field=typed_field)
            # 账本保存原始候选，投影器再从真实用户原句校验；不能把已验证派生结构冒充候选字段。
            await self._record_context(state,'correction' if candidate.get('operation') in {'replace','remove','exclude'} else 'constraint',
                dict(candidate=candidate,validation=fact,**({'typedField':typed_field} if typed_field is not None else {})))
            if fact.get('status')=='active' and fact.get('supersedes'):
                for previous in existing:
                    if previous['fact_id']==fact['supersedes']:previous['status']='superseded'
            if fact.get('operation')=='remove' and fact.get('status')=='active':fact['status']='removed'
            existing.append(fact)
            # 首次原文对象可能被模型重复放入限制；它仍不生效，只允许已校验同值槽位继续后端查证。
            # 孤立候选、替换/排除、其他目标或不在原文的ID仍必须澄清，不能借此授信模型对象。
            deferred_object=(fact.get('reason')=='unverified_object' and fact.get('operation')=='set'
                and fact.get('scope')=='current_run' and fact.get('goal_ref') is None and fact.get('supersedes') is None
                and isinstance(fact.get('value'),str) and fact['value'] in fact.get('raw','')
                and any(fact.get('field')==row['resource_type']+'_id' and fact['value']==row['resource_id']
                    and row['provenance']=='user_explicit' for row in result['objects']))
            if fact.get('status') not in {'active','removed'} and not deferred_object:unresolved.append(fact)
        state['contextConstraints']=existing
        if unresolved:
            # 必要限制未解析不能忽略后报全部满足；保留原候选和原业务停点供本轮澄清。
            await self._context_pause(state,request,emit,session.snapshot,[],
                '部分限制的口径、范围或纠正对象不明确，请补充；预算请说明人均、总价或每份。','purpose');return False
        # 所有原文候选通过后才应用槽位与撤销；非法/低置信度纠正仅澄清，保留原准备、版本和授权期限。
        changed_fields=sorted(key for key,value in changes.items() if old_slots.get(key)!=value
            and key in {'voucherId','dealId','orderId','quantity','reason','subject','description'})
        if state.get('prepared') and changed_fields:
            state.setdefault('contextInvalidatedActions',[]).append({key:copy.deepcopy(state.get(key)) for key in ('prepared','summary','action','actionVersion')})
            for key in ('prepared','summary','action','contextConfirmedVersion'):state.pop(key,None)
            state['actionVersion']=state.get('actionVersion',1)+1;state['phase']='initial'
            if request.schema_version in {'2.2','2.3'}:
                state['taskPreparationInvalidation']=dict(actionVersion=state['actionVersion'],changedFields=changed_fields,status='pending')
        state['contextPurpose']=result['purpose'];state['contextPurposeEvidence']=result.get('purpose_evidence')
        # 只记录能力观测，不以此布尔值授予任何工具或写入权限；执行仍经目的/阶段门控。
        state['contextCapabilityGap']=bool(result.get('capability_gap',False))
        state['slots'].update(changes);state['contextObjects']=result['objects']
        if intent=='group_buy_order' and result['purpose'] in {'query','purchase'}:state['slots']['operation']=result['purpose']
        state['unsupportedConditions']=result['unsupported_conditions']
        # 筛选只采用对应口径的明确有效值，人均预算不能直接作为每份套餐总价筛选。
        state['contextFilters']={}
        for fact in existing:
            if fact.get('status')!='active':continue
            # 已校验的城市和品类必须进入后端筛选，不能只保存在账本里而依赖模型再次填写槽位。
            # 固定字段映射仅覆盖现有目录读取能力，不允许任意候选字段变成工具参数。
            if intent in {'store_recommendation','deal_recommendation'} and fact.get('field') in {'city_code','category'}:
                state['contextFilters'][{'city_code':'cityCode','category':'category'}[fact['field']]]=fact['value']
            if fact.get('field')=='budget_per_person_cents' and intent=='store_recommendation':
                state['contextFilters']['maxPriceCents']=fact['value']
            if fact.get('field') in {'budget_total_cents','budget_per_deal_cents','party_size','date_rule','time_rule'}:
                state['unsupportedConditions'].append(fact.get('raw') or fact.get('source_text','该条件'))
        return True

    async def _context_read(self,state,request,emit):
        """类内纯查询保持只读；没有进度工具时明确能力缺口，不冒称查到申请结果。"""
        if state['intent']=='complaint':
            await self._finish(state,emit,'当前没有投诉处理结果查询工具，请在投诉记录或客服入口查看实际进度。');return
        result=await self._call(state,request,emit,'list_user_vouchers',{},'正在查询本人团购券')
        rows=[row for row in result['vouchers'] if not state['slots'].get('voucherId') or row['publicId']==state['slots']['voucherId']]
        for row in rows:await emit('card',{'card':self._card('voucher',row,'open_voucher')})
        await self._finish(state,emit,'已读取本人团购券及后端退款资格；具体退款申请进度请进入退款记录查看。' if rows else '没有找到对应的本人团购券。')

    async def _context_snapshot(self,request,require_current=True):
        """读取本轮可信范围；自动绑定依赖的账本缺失时停止，不把采集失败当完整证据。"""
        from conversation.models import ConversationScope
        source=request.context.get('conversationSource')
        if request.schema_version not in {'2.1','2.2','2.3'} or not source or self.conversation_store is None:return None
        scope=ConversationScope(user_id=request.user_id,session_id=request.session_id,epoch=source['conversationEpoch'])
        if request.schema_version in {'2.2','2.3'}:
            active=self.task_runtime.current.get() if self.task_runtime is not None else None
            if active is None:raise ToolFailure('DEPENDENCY_UNAVAILABLE','任务上下文缺少可信执行认领')
            allowed=await asyncio.to_thread(self.task_runtime.store.runs_for_task,active['fence'],active['owner'])
            # 指代澄清/确认复查也按持久受理清单读取，不能重新继承控制导致的全局序号缺口。
            snapshot=await asyncio.to_thread(self.task_runtime.store.task_context_snapshot,scope,request.run_id,allowed)
        else:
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
        # 终态包装器会原子记录追问/闭合，并冻结最终候选版本后才向Spring发布。
        # 不在emit之后写检查点：NDJSON消费者读到终态即可断开，后续协程可能被取消。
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
                if state.get('contextProtocolVersion') in {'2.2','2.3'}:
                    # 指代消歧改换资源与字段纠正走同一撤销屏障；只保存字段名，不公开旧grant。
                    state['taskPreparationInvalidation']=dict(actionVersion=state['actionVersion'],changedFields=[field],status='pending')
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

    async def _handle_context_reference(self,state,request,emit,before_context=None,*,session=None):
        """歧义/澄清门控先于填槽和工具；上下文答案不变成原因，确认仍走原后端凭证路径。"""
        if self.context_resolver is None or request.schema_version not in {'2.1','2.2','2.3'}:return False
        # 初始目标尚无业务对象，先让规划器解释目标补充；每个具体目标仍经过DAG的独立指代校验。
        if self._awaiting_goal_definition(state):return False
        # 无业务对象的回复无需读取候选账本；话题视图已由有预算回复入口管理。
        if state.get('intent') in {'greeting','chitchat','faq','out_of_scope'} and not state.get('contextClarification'):return False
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
        proposed=session.resolution if session is not None else None
        if (proposed is not None and proposed.get('model_calls')==1 and resolution['status']!='conflict'
                and resolution.get('reasonCode')!='task_self_owned_collection'):
            # 新限制可能追加工作版本；复用前重新核对身份、来源和排除，不能复活刚被纠正的对象。
            # “我的订单/优惠券”已由任务适配层确定为本人集合，不能再被候选模型覆盖成上一轮对象澄清。
            catalog={row['entity_key']:row for row in verified_candidates(snapshot)}
            excluded_now={row.get('value') for row in snapshot.constraints if row.get('status')=='active' and row.get('field')=='excluded_entity'}
            valid=all((candidate:=catalog.get(row['entity_key'])) is not None and
                candidate['resource_type']==row['resource_type'] and candidate['resource_id']==row['resource_id'] and
                set(row['source_refs'])<=set(candidate['source_refs']) and (row.get('excluded') or row['resource_id'] not in excluded_now)
                for row in proposed.get('bindings',[]))
            if valid and resolution['status']!='resolved':resolution=copy.deepcopy(proposed)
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

    async def _interrupt_refund_with_greeting(self, state, request, emit,context_supplier=None):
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
        decision = await asyncio.to_thread(self.classifier.decide, request.query, request.trace_id,
            **({'context_supplier':context_supplier} if context_supplier is not None else {}))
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

    async def _call(self, state, request, emit, name, payload, label, task_id=None,*,context_task_id=None):
        """校验并调用工具；context_task_id只供内部辅助读取关联原DAG目标，凭证不穿透公开事件。"""
        prepared=await self._prepare_call(state,request,emit,name,payload,label,task_id,context_task_id=context_task_id)
        try:result=await self._invoke_call(prepared)
        except Exception as error:return await self._apply_call(state,request,emit,prepared,error=error)
        return await self._apply_call(state,request,emit,prepared,result=result)

    async def _prepare_call(self,state,request,emit,name,payload,label,task_id=None,*,context_task_id=None,timeout_seconds=None,_started_ns=None):
        """串行完成原策略/来源/动作版本/进度；只读冻结请求与参数，网络阶段不能修改共享对象。"""
        started_ns=time.monotonic_ns() if _started_ns is None else _started_ns
        task_id = task_id or name
        task_runtime=self.task_runtime if self.task_runtime is not None and self.task_runtime.active() else None
        readonly=self.contracts.by_name.get(name,{}).get('risk')=='READ_ONLY'
        writing=name in {'create_group_buy_order','pay_mock_order','request_refund','submit_complaint'}
        # 分配动作版本先落库，绝不能先构造旧键发准备HTTP，再在返回后声称已推进版本。
        version=await task_runtime.action_version(state,task_id,name,payload) if task_runtime is not None else state.get('actionVersion',1)
        # 本轮调用证据必须使用账本实际接受的事件引用；trace/task拼接只是旧审计标识。
        call_ref=None
        if self.context_settings is not None:
            # 先核验完整原Schema及本轮策略，必须早于inFlightWrite和HTTP发送；allow不代表
            # 后端执行成功，Spring继续校验归属、当前资格、授权绑定和原业务幂等键。
            self.contracts.tool_input(name,payload)
            if state.get('contextFault'):raise ToolFailure('DEPENDENCY_UNAVAILABLE','上下文来源未完整保存，请稍后重试')
            purpose=state.get('contextPurpose');phase=state.get('phase','initial')
            confirmed=bool(phase=='confirmation' and state.get('action')==name and self._confirmation_ready(state,request))
            # 申请/提交目的只能从同一原准备动作和有效确认升级，不能按将调用的工具倒推目的。
            if confirmed and purpose=='prepare_refund' and name=='request_refund':purpose='apply_refund'
            if confirmed and purpose=='prepare_complaint' and name=='submit_complaint':purpose='submit_complaint'
            objects=copy.deepcopy(state.get('contextObjects',[]))+copy.deepcopy(state.get('contextVerifiedObjects',[]))
            for binding in state.get('contextBindings',[]):
                if not binding.get('excluded'):objects.append({**binding,'provenance':'backend_verified','goal_ref':binding.get('goal_ref')})
            goals=[None]
            if state.get('intent')=='composite':
                # 每个节点必须在其全部关联目标允许集内，不能用composite工具并集放行。
                plan=state.get('plan',{});task=next((row for row in plan.get('tasks',[]) if row['task_id']==(context_task_id or task_id)),None)
                goals=[row for row in plan.get('goals',[]) if task and row['goal_id'] in task.get('goal_ids',[])]
                if not goals:raise ToolFailure('VALIDATION_ERROR','执行节点缺少合法目标')
                # 图中旧写节点的全局等待阶段不能传播到后续读取/准备节点；
                # 只有当前显示摘要对应的waitingTaskId能够消费本轮确认。
                if self.contracts.by_name[name]['risk']!='WRITE':phase='initial';confirmed=False
                else:confirmed=confirmed and state.get('waitingTaskId')==task_id
            for goal in goals:
                if goal is not None and confirmed:
                    # 目标原目的仍保留；只给本次已确认原写节点升级提交阶段的临时目的。
                    goal=copy.deepcopy(goal)
                    if goal.get('purpose')=='prepare_refund' and name=='request_refund':goal['purpose']='apply_refund'
                    if goal.get('purpose')=='prepare_complaint' and name=='submit_complaint':goal['purpose']='submit_complaint'
                    if goal.get('purpose')=='purchase' and goal.get('intent')=='group_buy_order' and name=='pay_mock_order':goal['purpose']='pay'
                decision=self.intent_policy.evaluate(state['intent'],purpose,phase,name,goal=goal,payload=payload,objects=objects,
                    conditions=state.get('contextConditions',[]),confirmed=confirmed,action_version=state.get('actionVersion',1),
                    confirmed_version=state.get('contextConfirmedVersion'))
                if decision['verdict']!='allow':raise ToolFailure('VALIDATION_ERROR','工具目的、对象来源或本轮确认未通过校验')
            from conversation.facts import public_copy
            call_ref=await self._record_context(state,'tool_call',dict(tool_name=name,task_id=task_id,arguments=public_copy(payload),
                intent=state['intent'],purpose=purpose,context_version=state.get('contextVersion')))
            if state.get('contextFault'):raise ToolFailure('DEPENDENCY_UNAVAILABLE','工具调用来源保存失败，请稍后重试')
        # 节点目标来自任务协调器已核验并激活的合同；辅助详情读取沿其原确认节点归属。
        # 网络请求使用独立副本保存只读归属，不缩小全局goalContext，也不污染并行兄弟节点。
        network_request=request.model_copy(deep=True) if readonly else request
        network_request._tool_goal_ids=None
        if request.schema_version=='2.3' and task_runtime is not None:
            goal_runtime=task_runtime.active().get('goal_runtime')
            if goal_runtime is not None:
                ids=tuple(contract.goal_id for contract in goal_runtime.contracts
                    if not contract.cancelled and (context_task_id or task_id) in contract.node_ids)
                if not ids:raise ToolFailure('VALIDATION_ERROR','工具节点没有活动目标归属')
                network_request._tool_goal_ids=ids
        if writing:
            # 写请求发出前保存进行中标记。进程中断后不能假定未提交，必须先核查后端事实。
            state["inFlightWrite"] = task_id
            if task_runtime is not None:await task_runtime.action_outcome(state,task_id,'inflight')
            else:await self.save(state)
        await emit("progress", dict(stepId=task_id, label=label, stepStatus="running"))
        return _PreparedCall(name,copy.deepcopy(payload) if readonly else payload,label,task_id,version,call_ref,
            network_request,task_runtime,context_task_id,readonly,writing,started_ns,
            None if timeout_seconds is None else started_ns/1_000_000_000+timeout_seconds)

    async def _invoke_call(self,prepared):
        """原DAG期限同时覆盖权威核查、读排队与HTTP，不能在等待后重新起算网络预算。"""
        if prepared.deadline is None:return await self._invoke_call_owned(prepared)
        remaining=prepared.deadline-time.monotonic()
        if remaining<=0:raise asyncio.TimeoutError
        return await asyncio.wait_for(self._invoke_call_owned(prepared),timeout=remaining)

    async def _invoke_call_owned(self,prepared):
        """仅执行本次网络；权威guard在读许可之外，后端仍按每个fence重新校验，禁止缓存权限。"""
        from service.readonly_scheduler import ReadonlyRejected
        if prepared.task_runtime is not None:await prepared.task_runtime.guard()
        async def network():
            """当前协程只操作票据私有请求，不等待DB或事件缓冲，不读写共享state。"""
            return await self.tools.invoke(prepared.name,prepared.payload,prepared.network_request,prepared.task_id,prepared.version)
        if not prepared.readonly or self.readonly_scheduler is None:return await network()
        request=prepared.network_request
        remaining=None if prepared.deadline is None else prepared.deadline-time.monotonic()
        try:
            return await self.readonly_scheduler.run((request.user_id,request.session_id,request.run_id),network,remaining_seconds=remaining)
        except ReadonlyRejected as error:
            # 拒绝是本次读取未完成，不伪造空数组；不新增恢复次数或自行重发，交原恢复策略决定。
            raise ToolFailure('DEPENDENCY_UNAVAILABLE','只读查询等候超限或服务正在关闭',retryable=True) from error

    async def _apply_call(self,state,request,emit,prepared,*,result=None,error=None):
        """串行执行原回执、围栏、事实与动作保存；网络许可已释放，晚到结果不能越过guard。"""
        name=prepared.name;task_id=prepared.task_id;label=prepared.label
        task_runtime=prepared.task_runtime;call_ref=prepared.call_ref;context_task_id=prepared.context_task_id
        try:
            if error is not None:raise error
            # 2.3工具成功信封携带事务结束时的权威目标版本；必须先同步本地CAS和原认领请求，再做下一次围栏复核。
            if task_runtime is not None and request.schema_version=='2.3':
                await task_runtime.synchronize_goal_context(state,request)
            if task_runtime is not None:await task_runtime.guard()
        except ToolFailure as error:
            # 可信后端明确拒绝写入时清除进行中标记；只有响应丢失或结果不确定才保留核查状态。
            # 任务仍进入失败终态，不会因清除此标记而自动重放退款、投诉或支付。
            if prepared.writing and not error.uncertain and state.get("inFlightWrite") == task_id:
                state.pop("inFlightWrite", None)
            if task_runtime is not None:await task_runtime.action_outcome(state,task_id,'uncertain' if error.uncertain else 'rejected')
            await emit("progress", dict(stepId=task_id, label=label, stepStatus="failed"))
            raise
        await emit("progress", dict(stepId=task_id, label=label, stepStatus="succeeded"))
        # 读取和准备成功不代表另一项未知写已经结算，只允许当前写调用清除它自己的进行中标记。
        if prepared.writing and state.get('inFlightWrite')==task_id:state.pop('inFlightWrite',None)
        if task_runtime is not None:await task_runtime.action_outcome(state,task_id,'committed',result)
        if self.conversation_store is not None and state.get("conversationSource"):
            from conversation.facts import public_tool_result
            try:
                # 仍使用完整真实响应校验，再去除准备/支付凭证；只把公开投影交给会话账本。
                # 注入模式保留同scope、同run的真实调用→结果关系；旧关闭路径的审计标识不构成该证明。
                body=public_tool_result(name,result,call_ref or "tool:"+request.trace_id+":"+task_id,
                                        state["conversationSource"]["turnSequence"])
                recorded=await self._record_context(state,"tool_result",body)
                if self.context_settings is not None and recorded:
                    # 已核验对象证明只来自完整真实响应，当前 run 内可用于随后准备，失败结果不登记。
                    objects=copy.deepcopy(body['objects'])
                    goal_ids=[None]
                    if state.get('intent')=='composite':
                        task=next((row for row in state.get('plan',{}).get('tasks',[]) if row['task_id']==(context_task_id or task_id)),None)
                        goal_ids=task.get('goal_ids',[]) if task else []
                    objects=[{**row,'source_refs':[recorded],'goal_ref':goal_id} for row in objects for goal_id in goal_ids]
                    state.setdefault('contextVerifiedObjects',[]).extend(objects)
                    if name=='get_deal_detail' and isinstance(result.get('deal'),dict):
                        # 真实套餐响应的所属门店ID是只读关联证明，不虚构门店详情或准备资格。
                        state.setdefault('contextObjects',[]).extend(dict(resource_type='store',resource_id=result['deal']['storeId'],
                            source_refs=[recorded],provenance='backend_relation',goal_ref=goal_id) for goal_id in goal_ids)
            except (ValueError,TypeError,KeyError) as error:
                _CONTEXT_LOG.warning("工具公开事实不可登记 runId=%s tool=%s type=%s",state["runId"],name,type(error).__name__)
                if self.context_settings is not None:
                    # 严格注入模式不能消费不完整事实后继续准备；日志不等于响应有效。
                    # 业务HTTP可能已经完成，写工具保持结果待核查，不能引导用户盲目重试。
                    state['contextFault']=True
                    write=self.contracts.by_name[name]['risk']=='WRITE'
                    if write:state['inFlightWrite']=task_id
                    raise ToolFailure('DEPENDENCY_UNAVAILABLE','工具响应未通过完整校验，请核查后重试',uncertain=write) from error
        # 公开摘要仅表示实际工具成功，不包含 grant、原始响应、推理或私人业务内容。
        await emit("tool_result", dict(toolName=name, ok=True, data={"completed": True}, error=None))
        return result

    async def read_many(self,state,request,emit,calls,*,on_result=None,timeout_seconds=None):
        """只读准备串行、网络有界并发、结果按输入序串行应用；回调在每结果后保存节点/发卡片。"""
        from conversation.tasks import TaskConflict,TaskFenced
        calls=tuple(calls)
        batch_started_ns=time.monotonic_ns()
        # 必须先核完整风险目录，WRITE_PREVIEW也不属于只读；禁止一个非法项把准备/写混进批次。
        if any(self.contracts.by_name.get(call['name'],{}).get('risk')!='READ_ONLY' for call in calls):
            raise ToolFailure('VALIDATION_ERROR','只读批次不能包含准备、确认或写入')
        outcomes=[]
        if self.readonly_scheduler is None:
            # 可信配置关闭时回到真正串行调用，不保留旧DAG整工作流gather的共享状态竞争。
            for call in calls:
                outcome=ReadOutcome(started_ns=time.monotonic_ns() if timeout_seconds is None else batch_started_ns)
                try:
                    if timeout_seconds is None:outcome.result=await self._call(state,request,emit,**call)
                    else:
                        remaining=timeout_seconds-(time.monotonic_ns()-batch_started_ns)/1_000_000_000
                        if remaining<=0:raise asyncio.TimeoutError
                        outcome.result=await asyncio.wait_for(self._call(state,request,emit,**call),remaining)
                except (ToolFailure,TimeoutError) as error:outcome.error=error
                outcomes.append(outcome)
                if on_result is not None:await on_result(call,outcome)
            return outcomes
        prepared=[]
        for call in calls:
            started=time.monotonic_ns() if timeout_seconds is None else batch_started_ns
            try:
                remaining=None if timeout_seconds is None else timeout_seconds-(time.monotonic_ns()-batch_started_ns)/1_000_000_000
                if remaining is not None and remaining<=0:raise asyncio.TimeoutError
                operation=self._prepare_call(state,request,emit,**call,timeout_seconds=timeout_seconds,_started_ns=started)
                prepared.append(await operation if remaining is None else await asyncio.wait_for(operation,remaining))
            except (ToolFailure,TimeoutError) as error:prepared.append(ReadOutcome(error=error,started_ns=started))
        tasks=[asyncio.create_task(self._invoke_call(item)) if isinstance(item,_PreparedCall) else None for item in prepared]
        try:
            for call,item,task in zip(calls,prepared,tasks):
                if task is None:outcome=item
                else:
                    # 任务同时发送网络，但按输入顺序等待/应用；前项完成即可保存，不必等最慢后项。
                    # 后项即使先返回也只保存在私有Task结果中，不能并发修改state/request。
                    outcome=ReadOutcome(started_ns=item.started_ns)
                    try:value=await task
                    except Exception as error:value=error
                    try:
                        outcome.result=await self._apply_call(state,request,emit,item,
                            error=value if isinstance(value,Exception) else None,result=None if isinstance(value,Exception) else value)
                    except (TaskConflict,TaskFenced):raise
                    except Exception as error:outcome.error=error
                outcomes.append(outcome)
                # 成功节点的事实/保存/卡片先闭合，之后才处理下一结果；不合并关键检查点。
                if on_result is not None:await on_result(call,outcome)
        finally:
            for task in tasks:
                if task is not None and not task.done():task.cancel()
            await asyncio.gather(*(task for task in tasks if task is not None),return_exceptions=True)
        return outcomes

    async def _pause(self, state, emit, key, question, candidates=()):
        """持久化缺失槽位后结束本轮；不把正常追问伪装成失败或 run_completed。"""
        state.update(phase=key, status="waiting_input")
        if self.task_runtime is not None and self.task_runtime.active():state['awaitingQuestion']=question
        await self.save(state)
        await emit("input_required", dict(question=question, inputKey=key, candidates=list(candidates)), "waiting_input")

    async def _confirm(self, state, emit, action, summary):
        """摘要只使用后端准备事实；确认动作与取消都由用户显式点击或输入。"""
        state.update(phase="confirmation", action=action, summary=summary, status="waiting_confirmation")
        if self.context_settings is not None:
            # 冻结摘要对应动作版本；本轮可信确认也不能消费被修订后版本的旧摘要。
            state['contextConfirmedVersion']=state.get('actionVersion',1)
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
        if self.context_settings is not None and state.get('unsupportedConditions'):
            # 查询可以返回已核验部分，但不能用“符合条件”掩盖没有相应字段/工具的条件。
            message+='\n以下条件尚未核验：'+'、'.join(dict.fromkeys(state['unsupportedConditions']))+'。'
        state["status"] = status
        await self.save(state,record_pending=False)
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
        if self.context_settings is not None and not any(row.get('resource_type')=='voucher' and row.get('resource_id')==slots['voucherId']
                for row in state.get('contextVerifiedObjects',[])+state.get('contextBindings',[])):
            # 明确券号仍须查本人实际券；不因模型提及了ID就直接签发准备授权。
            result=await self._call(state,request,emit,'list_user_vouchers',{},'正在核验本人团购券')
            if not any(row['publicId']==slots['voucherId'] and row['canRefund'] for row in result['vouchers']):
                await self._finish(state,emit,'当前未找到可申请退款的对应本人团购券，请在券详情核查。');return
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
        if self.context_settings is not None and slots.get('orderId'):
            await self._call(state,request,emit,'get_order_detail',{'orderId':slots['orderId']},'正在核验本人订单')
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
                if self.context_settings is not None:
                    # 仅真实建单响应提供的第二份授权可进入支付确认，独立旧订单没有此升级路径。
                    state['contextPurpose']='pay'
                    state['prepared']['paymentConfirmationGrantId']=result['paymentConfirmationGrantId']
                await self._confirm(state, emit, "pay_mock_order", dict(action="pay_mock_order", resourceId=result["orderId"],
                                    title="确认模拟支付", amountCents=result["totalCents"], ruleVersion="pay-v1",
                                    expiresAt=result["paymentConfirmationExpiresAt"]))
                return
            await self._finish(state, emit, "订单已创建，请在订单中完成支付" if action == "create_group_buy_order" else "模拟支付完成")
            return
        # 新路径先查真实套餐再准备报价；旧2.0基线顺序保留，准备工具仍重查现价和资格。
        detail=await self._call(state,request,emit,'get_deal_detail',{'dealId':slots['dealId']},'正在核验套餐') if self.context_settings is not None else None
        prepared = await self._call(state, request, emit, "create_purchase_quote", dict(dealId=slots["dealId"], quantity=slots.get("quantity", 1)), "正在核对套餐与报价")
        if detail is None:detail = await self._call(state, request, emit, "get_deal_detail", {"dealId": prepared["dealId"]}, "正在读取套餐详情")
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
        if self.context_settings is not None and intent=='review_query' and slots.get('dealId'):
            # 套餐评价必须用当前真实套餐所属门店，不把页面上一家门店沿用为本套餐归属。
            detail=await self._call(state,request,emit,'get_deal_detail',{'dealId':slots['dealId']},'正在核验套餐所属门店')
            actual=detail['deal']['storeId']
            if slots.get('storeId') and slots['storeId']!=actual:
                await self._pause(state,emit,'storeId','当前门店与套餐归属不一致，请明确查询对象。');return
            slots['storeId']=actual
        if self.context_settings is None and state["phase"] == "cityCode" and intent == "store_recommendation":
            # 兼容升级前的城市追问：重新抽取明确条件，不能把重复推荐句整句写成城市代码。
            extracted = Slots.model_validate(await self.extractor.extract(request.query, request.context))
            slots.pop("cityCode", None)
            slots.update({key: value for key, value in extracted.model_dump(exclude_none=True).items()
                          if key in {"cityCode", "category"}})
        elif self.context_settings is None and state["phase"] in {"storeId", "cityCode"}:
            slots[state["phase"]] = request.query.strip()
            Slots.model_validate(slots)
        if intent in {"store_info", "review_query"} and not slots.get("storeId"):
            await self._pause(state, emit, "storeId", "请先选择门店，或提供门店编号")
            return
        if intent == "store_recommendation":
            # 本轮已验证的明确限制优先于页面旧地区；同时决定展示分支，避免错误截成无范围推荐。
            filters=state.get('contextFilters',{}) if self.context_settings is not None else {}
            city = filters.get('cityCode') or request.context.get("cityCode") or slots.get("cityCode")
            # 城市只是可选范围；没有定位也查询真实目录，不编造默认城市或让用户填写内部代码。
            payload = {"cityCode": city} if city else {"sort": "RECOMMENDED"}
            if slots.get("category"):
                payload["category"] = slots["category"]
            if self.context_settings is not None:
                payload.update(state.get('contextFilters',{}))
                if slots.get('sort'):payload['sort']=slots['sort']
                if payload.get('sort')=='DISTANCE' and not (request.context.get('latitude') is not None and request.context.get('longitude') is not None):
                    await self._pause(state,emit,'query','按距离筛选需要当前位置，请提供位置或选择其他排序。');return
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
            payload={'storeId':slots['storeId']}
            if self.context_settings is not None:payload.update({key:slots[key] for key in ('dealId','rating','keyword','page') if key in slots})
            result = await self._call(state, request, emit, "search_reviews", payload, "正在查询真实评价")
            message = "\n".join(row["content"] for row in result["reviews"][:5]) or "这家门店暂时没有评价"
        elif intent == "group_buy_order":
            # 资源目标来自经过严格模型校验的槽位，不按用户原文关键词绕过三层识别。
            # 券查询只用已有只读工具，可按本人订单收窄；未指定目标的历史检查点保留订单查询行为。
            voucher_query = slots.get("queryTarget") == "vouchers"
            tool = "list_user_vouchers" if voucher_query else ("get_order_detail" if slots.get("orderId") else "list_user_orders")
            payload = {"orderId": slots["orderId"]} if slots.get("orderId") else {}
            if self.context_settings is not None:
                # 只传实际工具支持的筛选；券列表无page，订单列表无orderId，详情无额外status。
                fields={'list_user_orders':('status','page'),'list_user_vouchers':('status','orderId'),'get_order_detail':('orderId',)}[tool]
                payload={key:slots[key] for key in fields if key in slots}
            result = await self._call(state, request, emit, tool, payload, "正在查询团购券" if voucher_query else "正在查询团购订单")
            rows = result["vouchers"] if voucher_query else ([result["order"]] if tool == "get_order_detail" else result["orders"])
            for row in rows:
                # 每张卡独立绑定真实资源，只有用户点击 open 动作才导航；不准备退款或签发核销令牌。
                await emit("card", {"card": self._card("voucher" if voucher_query else "order", row, "open_voucher" if voucher_query else "open_order")})
            name = "张团购券" if voucher_query else "个团购订单"
            message = f"查询到 {len(rows)} {name}" if rows else ("当前没有团购券" if voucher_query else "当前没有团购订单")
        elif intent == "coupon":
            payload={key:slots[key] for key in ('storeId','dealId') if key in slots} if self.context_settings is not None else {}
            result = await self._call(state, request, emit, "query_coupon", payload, "正在查询优惠券")
            for row in result["coupons"]:
                await emit("card", {"card": self._card("coupon", row)})
            message = "已查询优惠券" if result["coupons"] else "当前没有可用优惠券"
        elif intent == "faq":
            result = await self._call(state, request, emit, "query_faq", {"question": state["query"]}, "正在查询平台帮助")
            from service.knowledge_answer import knowledge_fragments
            fragments = knowledge_fragments(result)
            # 无完整证据只能追问，不能把HTTP成功或数组查询完成当作知识目标成功。
            if not fragments:
                await self._pause(state, emit, "query", "没有找到完整且有效的帮助内容，请进一步说明问题")
                return
            message = "\n".join(fragments)
        else:
            raise ToolFailure("VALIDATION_ERROR", "当前意图没有可执行工作流")
        await self._finish(state, emit, message)

    async def _dag(self, state, request, emit,context_session=None):
        """复合请求由独立重型 Planner 规划，具体执行与恢复交给 DAG 服务适配器。"""
        if self.planner is None:
            raise ToolFailure("DEPENDENCY_UNAVAILABLE", "复合任务规划暂不可用", True)
        # 目标修订会替换活动图并撤销旧确认，只允许显式2.3三版本围栏；
        # 即使上游归属回执或持久状态异常，2.2也不能进入残余规划器。
        if state.get('taskInputDecision',{}).get('action')=='revise' and request.schema_version!='2.3':
            raise ToolFailure('VALIDATION_ERROR','旧任务协议不支持修改复合计划，请在原版本完成或新建任务')
        from service.dag_runtime import execute_composite
        from dag.planner import DAGPlannerError
        try:
            await execute_composite(self, state, request, emit,context_session=context_session)
        except DAGPlannerError as error:
            # 结构化模型失败是已知规划边界，不是可忽略编程异常。保存稳定码并经原失败事务关闭空初始化轮次。
            # 不公开模型原文或供应商报错；已有图/写的目标完成门禁仍生效，不能借此掩盖未知写入。
            state['plannerFailureCode']=error.code if error.code in {'planner_invalid_output','planner_model_error','planner_config_error'} else 'planner_error'
            code='VALIDATION_ERROR' if error.code=='planner_invalid_output' else 'DEPENDENCY_UNAVAILABLE'
            raise ToolFailure(code,'暂时无法生成安全执行计划，请将目标拆开说明') from error
