"""AG03执行协调器：唯一持久认领、每个边界复核、恢复重准备及完成补交。

依赖TaskStore、Spring权威管理客户端和原RunEngine。ContextVar只关联本请求认领，
业务安全仍以MySQL/Spring栅栏为准，不用进程锁或网络断线判断业务是否提交。
"""

# 阶段观测只记录时长及安全计数，不改变请求、返回、权限或异常传播。
from service.telemetry import trace_copy
from service.checkpoints import freeze_checkpoint
import asyncio
import copy
import time
import uuid
from dataclasses import asdict
from contextvars import ContextVar
from fastapi import HTTPException
from conversation.tasks import TaskConflict,TaskFenced,digest


# 业务写入已完成节点不可重放；准备/读取可以在新代次重新取当前事实。
WRITES=frozenset({'create_group_buy_order','pay_mock_order','request_refund','submit_complaint'})


def refresh_checkpoint(state,generation):
    """恢复保留原槽位/图/已提交写，清理旧授权并先推进动作版本，再允许新的准备键。

    不明写不能升版本绕过；已成功run也不能被恢复成running。大结果仍保留AG02原引用，
    本方法不把私有准备、凭证或完整工具响应复制进任务公开事实。
    """
    if state.get('inFlightWrite') or state.get('uncertain'):raise TaskConflict('写入结果尚待核查')
    if state.get('status') in {'succeeded','cancelled','failed'}:raise TaskConflict('终态run不能恢复')
    value=copy.deepcopy(state);old_phase=value.get('phase');old_action=value.get('action');summary=value.get('summary',{})
    value['actionVersion']=value.get('actionVersion',1)+1;value['executionGeneration']=generation;value.pop('taskControlStop',None)
    # 从已验证图或实际调用记录辨认节点工具，不能用“名字看起来像写”来猜执行事实。
    node_tools={row['task_id']:row['tool'] for row in value.get('plan',{}).get('tasks',[])};node_tools.update(value.get('taskNodeTools',{}))
    if any(key not in node_tools for key in value.get('completedTasks',{})):raise TaskConflict('已完成节点缺可信工具归属')
    completed=copy.deepcopy(value.get('completedTasks',{}))
    # HTTP结果已保存但DAG外层尚未来得及登记节点时，仍依据实际提交回执恢复已完成写，不能重发。
    for node,action in value.get('taskActions',{}).items():
        if action['tool'] in WRITES and action.get('outcome')=='committed' and isinstance(action.get('result'),dict):completed[node]=action['result'];node_tools[node]=action['tool']
    if value.get('plan'):
        # 只刷新未完成支路依赖的读取/准备；已提交写节点构成不可跨越的边界，其历史前置节点无需再跑。
        by_id={row['task_id']:row for row in value['plan']['tasks']};refresh=set()
        def visit(node):
            """逆依赖遍历只决定哪些旧读取失效，不修改图/goal归属或生成新工具。"""
            if node in completed and node_tools.get(node) in WRITES:return
            if node in refresh:return
            refresh.add(node)
            for parent in by_id[node].get('depends_on',[]):visit(parent)
        for node in by_id:
            if node not in completed:visit(node)
        value['completedTasks']={node:result for node,result in completed.items() if node not in refresh or node_tools[node] in WRITES}
    else:value['completedTasks']={node:result for node,result in completed.items() if node_tools.get(node) in WRITES}
    from conversation.facts import public_copy
    value['completedTasks']=public_copy(value['completedTasks'])
    for key in ('prepared','summary','action','confirmedTasks','contextConfirmedVersion','confirmationDealTitle','taskPreparationInvalidation'):value.pop(key,None)
    # 已提交控制由Spring原子撤销受影响任务授权；恢复用新代次，不能重发旧turn的参数撤销并误伤新准备。
    # 输入停点恢复只展示原待填字段；“继续”不能被补进退款原因/投诉正文。
    if old_phase=='confirmation':
        value['phase']='initial'
        if old_action=='pay_mock_order':value['paymentResumeOrderId']=summary['resourceId']
        elif old_action=='create_group_buy_order':
            created=next((row['result'] for row in value.get('taskActions',{}).values() if row['tool']=='create_group_buy_order' and row.get('outcome')=='committed' and row.get('result',{}).get('status')=='PENDING_PAYMENT'),None)
            if created is not None:
                if value.get('plan'):
                    pay=next((row for row in value['plan']['tasks'] if row['tool']=='pay_mock_order' and value.get('waitingTaskId') in row.get('depends_on',[])),None)
                    if pay is not None:value['waitingTaskId']=pay['task_id'];value['paymentResumeOrderId']=created['orderId']
                else:value['paymentResumeOrderId']=created['orderId']
        elif not value.get('plan'):
            done=next((row for row in value.get('taskActions',{}).values() if row['tool']==old_action and row.get('outcome')=='committed' and isinstance(row.get('result'),dict)),None)
            if done is not None:value['completedActionReceipt']=dict(tool=done['tool'],result=public_copy(done['result']))
    elif value.get('status')=='waiting_input':value['displayRestoredInput']=True
    value['freshActionGeneration']=generation
    return value


def restore_composite_payment(state,prepared):
    """核对原支付节点与唯一已提交订单，再将权威新授权接回原图；不执行写入或直接生成目标结果。

    prepared必须已经通过管理接口Schema和原订单校验。这里继续交叉核对私有图与回执对象，
    完成全部校验后才更新检查点，后续原工作流负责重新验证知识、目标和新的确认停点。
    """
    order=state.get('paymentResumeOrderId');nodes=state.get('plan',{}).get('tasks',[])
    waiting=[row for row in nodes if row.get('task_id')==state.get('waitingTaskId')]
    if len(waiting)!=1 or waiting[0].get('tool')!='pay_mock_order':raise TaskConflict('原支付等待节点不可核验')
    sources=[row for row in nodes if row.get('task_id') in waiting[0].get('depends_on',[]) and row.get('tool')=='create_group_buy_order']
    if len(sources)!=1:raise TaskConflict('原支付建单依赖必须唯一')
    original=state.get('completedTasks',{}).get(sources[0]['task_id'])
    if (not isinstance(order,str) or not order or not isinstance(original,dict) or original.get('orderId')!=order
            or prepared.get('summary',{}).get('resourceId')!=order):raise TaskConflict('支付恢复对象与原建单不一致')
    grant=prepared.get('grant',{})
    if not isinstance(grant.get('confirmationGrantId'),str) or not grant['confirmationGrantId'] or not grant.get('expiresAt'):
        raise TaskConflict('支付恢复授权不完整')
    # 原订单和执行键不变，只更新同一节点的支付准备信息；phase保持initial以走完整原图停点计算。
    original.update(paymentConfirmationGrantId=grant['confirmationGrantId'],paymentConfirmationExpiresAt=grant['expiresAt'])
    state.pop('paymentResumeOrderId');state.pop('prepared',None);state['phase']='initial'


class TaskRuntime:
    """把原工作流包在持久许可内；输出先保存/补交Spring，再发布同一事件身份。"""
    def __init__(self,store,authority,enabled=False,require_input_decision=False):
        """默认关闭新2.2受理；已有控制仓储独立可用，不跨协议恢复旧快照。"""
        self.store=store;self.authority=authority;self.enabled=enabled
        # 生产2.2装配必须开启；旧TL-05组件替身只验执行协调时显式保留默认关闭，不能作集成证据。
        self.require_input_decision=require_input_decision
        self.current=ContextVar('ag03-turn-'+str(uuid.uuid4()),default=None)

    def active(self):
        """仅返回当前异步请求可信认领上下文，不向模型或公开事件输出owner。"""
        return self.current.get()

    @staticmethod
    def _bind_goal_context(ctx,request,value):
        """同步工作流请求副本与认领原请求的权威目标版本。

        ``RunEngine`` 可能为受控偏好创建请求副本，但任务权威复核始终持有最初认领对象。
        目标 CAS 成功后两者必须同时前进，值只能来自已经校验的 Spring 回执和本地合同。
        """
        request.context['goalContext']=copy.deepcopy(value)
        claimed=ctx.get('request')
        if claimed is not None and claimed is not request:
            claimed.context['goalContext']=copy.deepcopy(value)

    async def prepare_goal_runtime(self,state,request,plan):
        """为2.3轮次加载一次活动目标合同；版本或候选未闭合时禁止进入业务节点。

        读取在数据库短事务中完成，随后纯协调器只处理本轮安全证据。恢复证据来自原私有
        检查点与目标表引用，不从客户端 ``goalContext`` 反向构造已完成事实。
        """
        if request.schema_version!='2.3':return None
        ctx=self.active()
        if ctx is None:raise TaskConflict('目标运行缺少可信任务认领')
        if ctx.get('goal_runtime') is not None:return ctx['goal_runtime']
        from service.goal_runtime import GoalRuntime,build_initial_goal_contracts
        goal_state=await asyncio.to_thread(self.store.goal_state,ctx['fence'])
        if not goal_state.get('goalContracts'):
            # 首次2.3复合任务先以服务端taskId占位；真实DAG已经完成校验后，必须在任何工具调用前
            # 通过原候选→Spring CAS→本地激活顺序建立子目标合同，不能拿占位ID登记业务证据。
            contracts=build_initial_goal_contracts(goal_state,request,plan)
            from service.dag_runtime import _contract_wire,_revision_projection
            goal_ids=tuple(item.goal_id for item in contracts);next_goal=goal_state['goalRevision']+1;next_plan=goal_state['planRevision']+1
            projection=_revision_projection(goal_state,contracts,ctx['fence'],goal_ids,next_goal,next_plan)
            candidate=dict(goalRevision=next_goal,planRevision=next_plan,effectVersion=goal_state['effectVersion'],
                goalContracts=[_contract_wire(item) for item in contracts],plan=asdict(plan),projection=projection)
            await self.apply_goal_revision(state,request,candidate,request_id=ctx['fence']['turnId']+'-goal-bootstrap')
            goal_state=await asyncio.to_thread(self.store.goal_state,ctx['fence'])
        refs=state.get('goalEvidenceRefs') or goal_state.get('evidenceRefs') or []
        runtime=GoalRuntime.from_private_state(goal_state,request,plan,evidence_refs=refs)
        ctx['goal_runtime']=runtime
        # 证据引用立即绑定到私有检查点，后续每个工具边界覆盖同目标/节点的当前结果。
        state['goalEvidenceRefs']=runtime.evidence_refs()
        return runtime

    async def synchronize_goal_context(self,state,request):
        """在工具成功后把Spring权威效果版本同步到私有目标态和两份请求。

        工具成功信封已通过2.1 Schema与连续性校验；这里仍以当前认领围栏执行本地CAS。
        同版本表示幂等结果回读，下一版本表示本次真实业务提交，二者都不能自行推导目标身份。
        """
        if request.schema_version!='2.3':return
        ctx=self.active()
        if ctx is None:raise TaskConflict('目标效果同步缺少可信任务认领')
        goal_context=copy.deepcopy(request.context.get('goalContext'))
        result=await asyncio.to_thread(self.store.synchronize_goal_effect,ctx['fence'],ctx['owner'],goal_context)
        self._bind_goal_context(ctx,request,goal_context)
        runtime=ctx.get('goal_runtime')
        if runtime is not None:runtime.synchronize_effect_version(goal_context['effectVersion'])
        if result['changed']:
            # 本轮旧公开状态只更新版本；写节点证据随后由调用方登记，再统一生成新的目标结果。
            for outcome in state.get('goalOutcomes',{}).get('outcomes',[]):outcome['effectVersion']=goal_context['effectVersion']
            await self.save(state)

    async def apply_goal_revision(self,state,request,candidate,*,request_id,invalidated_node_ids=()):
        """提交2.3剩余计划候选，并在权威 ACK 后更新本轮目标围栏与私有检查点。

        该方法只接收已经通过 ``ResidualPlanner`` 全量校验的候选。Spring 提交与本地候选
        激活由 ``GoalRevisionCoordinator`` 按唯一顺序完成；明确冲突、错误摘要或待核查状态
        都不会修改 ``state``。成功后清除旧确认展示，业务工具只能使用新的三版本围栏。
        """
        if request.schema_version!='2.3':raise TaskConflict('旧协议不能提交目标修订')
        ctx=self.active()
        if ctx is None:raise TaskConflict('目标修订缺少可信任务认领')
        current=await asyncio.to_thread(self.store.goal_state,ctx['fence'])
        expected={name:current[name] for name in ('goalRevision','planRevision','effectVersion')}
        supplied=request.context.get('goalContext') or {}
        if any(supplied.get(name)!=value for name,value in expected.items()):
            raise TaskConflict('目标修订请求版本不是当前活动版本')
        from service.goal_runtime import GoalRevisionCoordinator
        coordinator=GoalRevisionCoordinator(self.store,self.authority)
        receipt=await coordinator.apply(request,ctx['fence'],ctx['owner'],request_id,expected,candidate,state,
            invalidated_node_ids=invalidated_node_ids)
        goal_ids=tuple(item['goalId'] for item in candidate['goalContracts'] if not item.get('cancelled',False))
        goal_context=dict(goalRevision=receipt['goalRevision'],planRevision=receipt['planRevision'],
            effectVersion=receipt['effectVersion'],goalIds=list(goal_ids))
        self._bind_goal_context(ctx,request,goal_context)
        # Spring修订事务已经撤销本任务旧grant；本地同时清除旧摘要与确认版本，避免界面旧按钮被再次解释。
        state['actionVersion']=state.get('actionVersion',1)+1
        for key in ('prepared','summary','action','waitingTaskId','confirmedTasks','contextConfirmedVersion',
                'confirmationDealTitle','taskPreparationInvalidation'):
            state.pop(key,None)
        state['phase']='initial';state['goalRevisionApplied']=request_id
        # 本轮曾为旧版本构造的纯协调器已经失效；后续执行必须从激活后的合同重新构造。
        ctx.pop('goal_runtime',None)
        await self.save(state)
        return receipt

    async def reconcile_control(self,scope,command_id):
        """只读原执行receipt核实未知写，网络在事务外；成功保存原完成节点后才刷新原ACK。

        不存在、暂不可用、错误归属或检查点CAS变化均保持原uncertain；该入口不调用
        业务工具、不生成新执行键，不把GET核查当成新的购买/支付/退款授权。
        """
        original=await asyncio.to_thread(self.store.lookup,scope,command_id)
        if original is None or original.get('status')!='uncertain':return original
        from types import SimpleNamespace
        candidates=await asyncio.to_thread(self.store.control_reconciliation_candidates,scope,command_id)
        try:
            for candidate in candidates:
                request=SimpleNamespace(user_id=scope.user_id,session_id=scope.session_id,run_id=candidate['runId'],
                    context={'taskAdmission':{'fence':candidate['fence']}})
                proof=await self.authority.receipt(request,candidate['executionKey'])
                await asyncio.to_thread(self.store.settle_control_write,scope,command_id,candidate,proof)
            return await asyncio.to_thread(self.store.refresh_control_ack,scope,command_id)
        except TaskConflict:
            # 核查失败只保留原回执；不能把暂时读不到事实降级为“未执行”。
            return original

    async def guard(self):
        """先读Spring权威、再短事务本地栅栏；任一不符停止后续结果应用/工具。"""
        ctx=self.active()
        if ctx is None:return
        authority=await self.authority.admission(ctx['request']);admission=authority['admission']
        if admission!=ctx['request'].context['taskAdmission'] or not admission['mayExecuteTools']:raise TaskFenced('权威轮次许可已变化')
        await asyncio.to_thread(self.store.guard,ctx['fence'],ctx['owner'])

    async def save(self,state):
        """本请求异步序列化本地保存；数据库CAS继续防跨进程/控制竞争，不持锁调用HTTP。"""
        ctx=self.active()
        async with ctx['save_lock']:
            await self.guard()
            # 保存锁与真实权威guard仍在。只在事件循环冻结一次，线程内继续核scope/owner/CAS。
            save_owned=getattr(self.store,'save_checkpoint_owned',None)
            if callable(save_owned):
                version=await asyncio.to_thread(save_owned,ctx['fence'],ctx['owner'],freeze_checkpoint(state))
            else:
                # 老组件替身和兼容仓储保持原公开接口，不能绕过它们已明确提供的保存行为。
                version=await asyncio.to_thread(self.store.save_checkpoint,ctx['fence'],ctx['owner'],trace_copy(state))
            state['checkpointVersion']=version

    async def action_version(self,state,node,tool,payload):
        """动作键分配先持久化；同一逻辑重试沿用原键，新鲜读取/准备换版本后才发HTTP。"""
        # 新读取/准备和业务写入均先结算已持久修订，HTTP失败不得越过屏障分配新动作键。
        await self.settle_invalidation(state)
        ctx=self.active()
        async with ctx['action_lock']:
            await self.guard();actions=state.setdefault('taskActions',{});old=actions.get(node)
            generation=ctx['fence']['executionGeneration'];fingerprint=digest([tool,payload])
            # FAQ可在修订后保留同节点同问句却服务不同目标；归属变化必须新查询，不能把旧键绑定偷换给新目标。
            goal_ids=None
            if tool=='query_faq' and ctx.get('request') is not None and ctx['request'].schema_version=='2.3':
                runtime=ctx.get('goal_runtime')
                if runtime is not None:
                    goal_ids=sorted(item.goal_id for item in runtime.contracts if not item.cancelled and node in item.node_ids)
                elif len(ctx['request'].context['goalContext']['goalIds'])==1:
                    goal_ids=sorted(ctx['request'].context['goalContext']['goalIds'])
                if not goal_ids:raise TaskConflict('知识动作缺少确定目标归属')
            same_goals=goal_ids is None or (old is not None and old.get('knowledgeGoalIds')==goal_ids)
            if old is not None and old['tool']==tool and old['fingerprint']==fingerprint and same_goals and (old['generation']==generation or tool in WRITES):return old['version']
            if old is not None and tool in WRITES and old.get('outcome') in {'inflight','uncertain','committed'}:raise TaskConflict('原写动作须保持原执行键并核查')
            version=max(state.get('actionVersion',1),(old['version']+1) if old else 1)
            actions[node]=dict(tool=tool,fingerprint=fingerprint,generation=generation,version=version,outcome='reserved')
            if goal_ids is not None:actions[node]['knowledgeGoalIds']=goal_ids
            state.setdefault('taskNodeTools',{})[node]=tool;state['actionVersion']=version
            await self.save(state);return version

    async def prepare_read_retry(self,state,node,tool,payload,decision):
        """消费持久读取预算并保存新动作版本，成功返回后调用方才可再次访问真实后端。

        参数摘要、目标集合和动作记录必须与首次失败完全一致。预算先于新版本提交；若期间
        发生暂停、切换或取消，围栏复核会停止执行，已经消费的预算不会因重连而清零。
        """
        from goals.recovery import RecoveryDisposition
        if (decision.disposition!=RecoveryDisposition.RETRY_READ or not decision.requires_new_action_version
                or tool in WRITES or decision.argument_digest!=digest(payload)):
            raise TaskConflict('读取恢复裁决与原动作不一致')
        ctx=self.active()
        if ctx is None:raise TaskConflict('读取恢复缺少可信任务认领')
        keys=tuple('automatic-read:'+goal_id+':'+node+':'+decision.argument_digest for goal_id in decision.goal_ids)
        # Spring许可先复核，随后在本地目标表行锁中一次消费全部关联目标预算。
        await self.guard()
        await asyncio.to_thread(self.store.consume_recovery_budget,ctx['fence'],ctx['owner'],keys,decision.retry_limit)
        async with ctx['action_lock']:
            await self.guard();actions=state.setdefault('taskActions',{});old=actions.get(node)
            fingerprint=digest([tool,payload]);generation=ctx['fence']['executionGeneration']
            if old is None or old.get('tool')!=tool or old.get('fingerprint')!=fingerprint or old.get('outcome') not in {'rejected','reserved'}:
                raise TaskConflict('原读取动作已变化，不能应用恢复版本')
            # 新读取必须生成严格更大的动作版本，确保后端收到真实新请求而不是回放首次失败键。
            version=max(state.get('actionVersion',1),old['version'])+1
            actions[node]=dict(tool=tool,fingerprint=fingerprint,generation=generation,version=version,outcome='reserved')
            # 自动读取重试仍服务原目标，不能丢失归属后在下一次调用中无谓再分配动作版本。
            if 'knowledgeGoalIds' in old:actions[node]['knowledgeGoalIds']=list(old['knowledgeGoalIds'])
            state.setdefault('taskNodeTools',{})[node]=tool;state['actionVersion']=version
            await self.save(state);return version

    async def read_retry_status(self,state,node,decision):
        """读取跨重启预算并持久化自动恢复期限，返回已用次数、耗时和剩余毫秒。

        持久窗口使用 UTC epoch 毫秒用于跨进程恢复；单次进程内的实际等待和第二次调用仍由
        ``RecoveryDeadline`` 的单调时钟收紧。系统时间回拨只把耗时钳为零，不扩大已保存期限。
        """
        from goals.settings import load_goal_settings
        ctx=self.active()
        if ctx is None:raise TaskConflict('读取恢复缺少可信任务认领')
        keys=tuple('automatic-read:'+goal_id+':'+node+':'+decision.argument_digest for goal_id in decision.goal_ids)
        await self.guard()
        counts=await asyncio.gather(*(asyncio.to_thread(self.store.recovery_rounds,ctx['fence'],key) for key in keys))
        now_ms=time.time_ns()//1_000_000;settings=load_goal_settings()['goal_recovery'];total=settings['automatic_recovery_deadline_ms']
        window_key=digest(['automatic-read-window',node,decision.argument_digest,decision.goal_ids])
        windows=state.setdefault('goalRecoveryWindows',{});window=windows.get(window_key)
        if window is None:
            window=dict(startedAtEpochMs=now_ms,deadlineAtEpochMs=now_ms+total);windows[window_key]=window
            await self.save(state)
        if (not isinstance(window,dict) or type(window.get('startedAtEpochMs')) is not int
                or type(window.get('deadlineAtEpochMs')) is not int
                or window['deadlineAtEpochMs']-window['startedAtEpochMs']!=total):
            raise TaskConflict('读取恢复期限数据损坏')
        # 墙钟回拨时最多恢复到原始总预算，不能得到超过冻结上限的新窗口；前跳则正常耗尽。
        remaining=min(total,max(0,window['deadlineAtEpochMs']-now_ms));elapsed=total-remaining
        return max(counts,default=0),elapsed,remaining

    async def reconcile_goal_write(self,state,node,tool):
        """只读核查原写动作键；committed 收敛原动作，unknown 保持不确定且不保存新键。

        回执只恢复目标判定所需的最小资源/状态，不能伪造原完整工具响应、准备凭证或后继
        读取字段。账号、task、run、turn 与 epoch 仍由 ``TaskAuthorityClient`` 逐项复核。
        """
        from goals.recovery import ReceiptMismatch, normalize_committed_receipt
        ctx=self.active()
        if ctx is None or tool not in WRITES:raise TaskConflict('写入核查缺少可信任务或写工具')
        action=state.get('taskActions',{}).get(node)
        if (action is None or action.get('tool')!=tool or action.get('outcome')!='uncertain'
                or type(action.get('version')) is not int or action['version']<=0):
            raise TaskConflict('原写动作不处于待核查状态')
        execution_key=ctx['request'].run_id+':'+node+':'+str(action['version'])
        await self.guard();proof=await self.authority.receipt(ctx['request'],execution_key);await self.guard()
        try:result=normalize_committed_receipt(tool,execution_key,proof)
        except ReceiptMismatch as error:raise TaskConflict('原执行回执与写动作不一致') from error
        if result is None:return None
        if state.get('inFlightWrite')==node:state.pop('inFlightWrite',None)
        # 仅当所有历史动作都已离开 uncertain，才清除整轮不确定标记；其他原写仍须继续核查。
        action['outcome']='committed';action['result']=copy.deepcopy(result)
        state['uncertain']=any(row.get('outcome')=='uncertain' for row in state.get('taskActions',{}).values())
        await self.save(state);return result

    async def settle_invalidation(self,state):
        """先保存待撤销检查点，再调用固定内部管理入口；原回执重试不会撤销后续新准备。"""
        pending=state.get('taskPreparationInvalidation')
        if pending is None or pending.get('status')=='completed':return
        if state.get('inFlightWrite') or state.get('uncertain'):raise TaskConflict('写入结果未知，不能通过纠正换键')
        # save自身只做许可/CAS，不调用此方法，避免递归；网络调用在两个本地短事务之间。
        await self.save(state)
        await self.authority.invalidate_preparation(self.active()['request'],pending['actionVersion'],pending['changedFields'])
        await self.guard();pending['status']='completed';await self.save(state)

    async def action_outcome(self,state,node,outcome,result=None):
        """保存已发送/已提交/不明结果，控制ACK读取同一私有检查点；不以HTTP次数计算业务数。"""
        if node in state.get('taskActions',{}):state['taskActions'][node]['outcome']=outcome
        # 仅写入回执需要在DAG外层节点保存前留原事实；大读取结果继续沿AG02原引用/检查点，不重复堆入动作账本。
        if result is not None and state['taskActions'][node]['tool'] in WRITES:state['taskActions'][node]['result']=copy.deepcopy(result)
        await self.save(state)

    async def _submit(self,request,completion,emit):
        """只补交首次完整结果，成功后发布原eventId/sequence，网络失败不重跑模型或工具。"""
        await self.authority.complete(request,completion)
        await asyncio.to_thread(self.store.mark_submitted,completion['fence'],completion)
        for event in completion['result']['events']:
            await emit(event['eventType'],event['payload'],event['status'],plan_id=event.get('planId'),task_event=event)

    async def execute(self,engine,request,emit):
        """权威回读→唯一认领→检查点恢复→工作流→持久完成→补交→公开投影，均禁止隐式降级。"""
        accepted=request._task_claim or await self.admit(request)
        # 入口认领只消费一次；同Python请求对象再次调用也必须回读持久完成/占用状态。
        request._task_claim=None
        if accepted['disposition']=='completed':return await self._submit(request,accepted['completion'],emit)
        fence=request.context['taskAdmission']['fence'];ctx=dict(request=request,fence=fence,owner=accepted['owner'],save_lock=asyncio.Lock(),action_lock=asyncio.Lock())
        token=self.current.set(ctx);events=[]
        async def collect(kind,payload,status='running',plan_id=None,**unused):
            """模型结果应用前复核；暂存完整有效事件，旧代次不发布确认或有效任务投影。"""
            await self.guard()
            from service.streaming import make_event
            events.append(make_event(request,engine.contracts,len(events),kind,payload,status,plan_id))
        try:
            state=await asyncio.to_thread(engine.store.load,request.run_id)
            if state is not None:engine._bind_conversation_source(state,request)
            if state is not None and state.get('taskControlStop'):
                state=refresh_checkpoint(state,fence['executionGeneration']);await self.save(state)
            if state is not None and state.pop('displayRestoredInput',False):
                # 控制恢复只展示原字段和问题，不把恢复文案当作业务字段答案。
                await collect('run_started',{});await engine._pause(state,collect,state['phase'],state.get('awaitingQuestion','请补充原任务待填信息'))
            elif state is not None and state.get('completedActionReceipt'):
                # 已提交写回执先于最终文字落库的崩溃，只补完成展示，不再发原写请求。
                await collect('run_started',{});receipt=state.pop('completedActionReceipt')
                message={'request_refund':'退款申请已提交，请查看实际处理状态。','submit_complaint':'投诉已提交，等待客服处理。','pay_mock_order':'原订单模拟支付已完成。'}[receipt['tool']]
                await engine._finish(state,collect,message)
            elif state is not None and state.get('paymentResumeOrderId'):
                await collect('run_started',{});version=await self.action_version(state,'internal-payment','internal_reprepare_payment',{'orderId':state['paymentResumeOrderId']})
                prepared=await self.authority.reprepare_payment(request,state['paymentResumeOrderId'],version);await self.guard()
                # 复合图支付恢复同样仅展示原订单的新确认；图中已提交写节点保留，不能再次建单。
                if state.get('plan'):
                    restore_composite_payment(state,prepared);await self.save(state)
                    # 不能直接发confirmation_required跳过目标结果与FAQ重验；原图仍以未确认支付节点停下。
                    await engine._execute_workflow(request,collect)
                else:
                    state['prepared']=dict(orderId=state.pop('paymentResumeOrderId'),confirmationGrantId=prepared['grant']['confirmationGrantId'],confirmationExpiresAt=prepared['grant']['expiresAt'],paymentConfirmationGrantId=prepared['grant']['confirmationGrantId'])
                    await engine._confirm(state,collect,'pay_mock_order',prepared['summary'])
            else:await engine._execute_workflow(request,collect)
            await self.guard();state=await asyncio.to_thread(engine.store.load,request.run_id)
            if state.get('inFlightWrite') or state.get('uncertain'):
                # 传输失败不能生成业务失败终态：Spring仍须保留原task/run/执行占位，供原键只读核查。
                # 公开错误只说明待核查，不补交failed完成、不释放认领、更不重复发送原写工具。
                if events and events[-1]['eventType']=='error':
                    event=events[-1]
                    await emit(event['eventType'],event['payload'],event['status'],task_event=event)
                return
            # 纠正后若先停在其他待填字段，也须在完成响应前撤销旧准备，不能依赖未来一定会调用新工具。
            await self.settle_invalidation(state)
            if not events or events[-1]['eventType'] not in {'run_completed','error','input_required','confirmation_required'}:raise TaskConflict('轮次缺完整停点结果')
            result=dict(schemaVersion=request.schema_version,runId=request.run_id,traceId=request.trace_id,status=events[-1]['status'],intent=state.get('intent') or 'out_of_scope',events=events)
            if result['status']=='failed':result['error']=events[-1]['payload']
            completion=dict(schemaVersion=request.schema_version,turnId=fence['turnId'],fence=fence,sourceMessageId=request.context['taskAdmission']['sourceMessageId'],result=result)
            goal_update=None
            if request.schema_version=='2.3':
                # 目标结果事件必须先于最终停点产生，并与私有证据同版本；缺任一项都不能补交完成。
                goal_events=[event for event in events if event['eventType']=='goal_outcomes']
                if len(goal_events)==1 and state.get('goalOutcomes')==goal_events[0]['payload']:
                    goal_update=dict(evidenceRefs=state.get('goalEvidenceRefs',[]),outcomes=goal_events[0]['payload']['outcomes'])
                else:
                    # 尚未建立合同的失败或目标/城市追问保留原停点；有计划/动作的轮次仍必须有目标结果。
                    from conversation.goal_completion import is_uninitialized_stop
                    original_goals=await asyncio.to_thread(self.store.goal_state,fence)
                    if not is_uninitialized_stop(state,result,original_goals):
                        raise TaskConflict('目标轮次缺少唯一同版本结果')
            await asyncio.to_thread(self.store.complete,fence,ctx['owner'],completion,goal_update)
            await self._submit(request,completion,emit)
        finally:self.current.reset(token)

    async def preflight(self,request):
        """只读Spring许可并核对主体/来源；保存本次返回供后续原事务认领，绝不写任务。"""
        if not self.enabled and not await asyncio.to_thread(self.store.known_task,request.context['taskAdmission']['fence']):
            raise HTTPException(503,'任务生命周期执行链路尚未启用')
        authority=await self.authority.admission(request)
        try:self.store.verify_claim_identity(request,authority)
        except TaskConflict as error:raise HTTPException(409,'轮次来源或当前许可冲突') from error
        request._admission_authority=authority

    async def admit(self,request):
        """在发送NDJSON响应头前完成持久认领，重复在途返回409；原完成结果仍可补交。"""
        if not self.enabled and not await asyncio.to_thread(self.store.known_task,request.context['taskAdmission']['fence']):raise HTTPException(503,'任务生命周期执行链路尚未启用')
        authority=request._admission_authority
        request._admission_authority=None
        if authority is None:authority=await self.authority.admission(request)
        try:accepted=await asyncio.to_thread(self.store.claim,request,authority,self.require_input_decision)
        except TaskConflict as error:raise HTTPException(409,'轮次来源或当前许可冲突') from error
        if accepted['disposition']=='processing':raise HTTPException(409,'原轮次正在执行或等待核查')
        request._task_claim=accepted;return accepted
