"""AG03 MySQL任务仓储：持久认领、检查点CAS、控制收件箱与完成补交。

依赖MySqlRunStore及同引擎ConversationStore；短事务只做本地校验和写库，禁止HTTP/
模型等待。生产不使用SQLite或内存兜底，进程租约到期只供核查，不能重跑未知执行。
"""

# 阶段观测只记录时长及安全计数，不改变请求、返回、权限或异常传播。
from service.telemetry import observed
from service.checkpoints import OwnedCheckpoint,freeze_checkpoint
import copy
import uuid
from datetime import datetime,timezone,timedelta
from sqlalchemy import Table,Column,MetaData,String,Integer,JSON,DateTime,Boolean,select,update
from sqlalchemy.dialects.mysql import insert
from conversation.models import ConversationScope,ConversationEvent
from conversation.tasks import TaskFence,ControlAck,TaskConflict,TaskFenced,digest
from service.contracts import Contracts


def now():
    """数据库统一UTC；不通过过期时间推断业务尚未执行。"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class TaskStore:
    """同scope先锁范围再锁task，run归属不可变；控制、公开pending及ACK一起提交。"""

    def __init__(self,runs,ledger):
        """装配同库私有与公开仓储；配置缺失/跨引擎时明确失败。"""
        if runs.engine.dialect.name!='mysql' or ledger.engine is not runs.engine:raise ValueError('任务仓储需要同一MySQL引擎')
        self.runs,self.ledger,self.engine=runs,ledger,runs.engine;self.contracts=Contracts();m=MetaData()
        self.scopes=Table('agent_task_scopes',m,Column('scope_key',String(64),primary_key=True),Column('scope',JSON,nullable=False))
        self.tasks=Table('agent_task_registry',m,Column('task_key',String(64),primary_key=True),Column('scope_key',String(64),nullable=False),
            Column('task_id',String(100),nullable=False),Column('task_version',Integer,nullable=False),Column('generation',Integer,nullable=False),
            Column('blocked_command',String(100)),Column('checkpoint_version',Integer,nullable=False),Column('last_run_id',String(100)))
        self.bindings=Table('agent_task_run_bindings',m,Column('run_id',String(100),primary_key=True),Column('task_key',String(64),nullable=False))
        self.turns=Table('agent_task_turn_receipts',m,Column('turn_id',String(100),primary_key=True),Column('task_key',String(64),nullable=False),
            Column('run_id',String(100),nullable=False),Column('request_hash',String(64),nullable=False),Column('fence',JSON,nullable=False),
            # 来源证明与原文事件同事务保存；历史空值不得根据可变检查点猜填。
            Column('source_evidence',JSON),
            Column('owner',String(100),nullable=False),Column('state',String(30),nullable=False),Column('lease_until',DateTime,nullable=False),
            Column('active_task_key',String(64),unique=True),Column('completion',JSON),Column('submitted',Boolean,nullable=False))
        self.inbox=Table('agent_task_control_inbox',m,Column('command_id',String(100),primary_key=True),Column('scope_key',String(64),nullable=False),
            Column('request_hash',String(64),nullable=False),Column('request',JSON,nullable=False),Column('decision',String(10),nullable=False),
            Column('ack',JSON,nullable=False),Column('updated_at',DateTime,nullable=False))
        # 归属解释和新run分类先于Spring任务切换；同requestId持久复用，重试不能重新解释反向改任务。
        self.inputs=Table('agent_task_input_decisions',m,Column('input_key',String(64),primary_key=True),Column('scope_key',String(64),nullable=False),
            Column('request_id',String(100),nullable=False),Column('fingerprint',String(64),nullable=False),Column('result',JSON,nullable=False))
        # 私有目标活动态与候选分表：候选在Spring ACK前绝不覆盖活动合同，重启后仍可按原摘要补查。
        self.goal_states=Table('agent_private_goal_states',m,Column('task_key',String(64),primary_key=True),Column('scope_key',String(64),nullable=False),
            Column('goal_revision',Integer,nullable=False),Column('plan_revision',Integer,nullable=False),Column('effect_version',Integer,nullable=False),
            Column('goal_contracts',JSON,nullable=False),Column('evidence_refs',JSON,nullable=False),Column('goal_outcomes',JSON,nullable=False),
            Column('plan_revisions',JSON,nullable=False),Column('recovery_counters',JSON,nullable=False),Column('active_request_id',String(100)),
            Column('pending_request_id',String(100)))
        self.goal_candidates=Table('agent_private_goal_candidates',m,Column('request_key',String(64),primary_key=True),
            Column('request_id',String(100),nullable=False),Column('task_key',String(64),nullable=False),Column('scope_key',String(64),nullable=False),
            Column('request_hash',String(64),nullable=False),Column('candidate_hash',String(64),nullable=False),Column('expected',JSON,nullable=False),
            Column('candidate',JSON,nullable=False),Column('state',String(30),nullable=False),Column('receipt',JSON),Column('created_at',DateTime,nullable=False))
        self.metadata=m;m.create_all(self.engine)

    def _scope(self,c,scope):
        """原子初始化范围再锁行，避免缺行并发插入的间隙锁竞争。"""
        stmt=insert(self.scopes).values(scope_key=scope.key,scope=scope.model_dump())
        c.execute(stmt.on_duplicate_key_update(scope_key=stmt.inserted.scope_key))
        return c.execute(select(self.scopes).where(self.scopes.c.scope_key==scope.key).with_for_update()).mappings().one()

    def _task(self,c,key):
        """调用方先持范围锁；按完整task索引读取，不能只凭模型task字符串。"""
        return c.execute(select(self.tasks).where(self.tasks.c.task_key==key).with_for_update()).mappings().one_or_none()

    def _run(self,c,run):
        """共用当前事务读取原私有检查点，避免另开连接得到不同版本。"""
        return copy.deepcopy(c.execute(select(self.runs.runs.c.snapshot).where(self.runs.runs.c.run_id==run).with_for_update()).scalar_one_or_none())

    def _guard(self,c,fence,owner=None):
        """输入校验→固定锁序→代次/认领核验；旧模型/工具结果不能保存下一检查点。"""
        f=TaskFence.parse(fence);self._scope(c,f.scope);task=self._task(c,f.task_key)
        if task is None or task['blocked_command'] is not None or task['generation']!=f.value['executionGeneration'] or task['task_version']!=f.value['taskVersion']:
            raise TaskFenced('任务许可已变化')
        turn=c.execute(select(self.turns).where(self.turns.c.turn_id==f.value['turnId']).with_for_update()).mappings().one_or_none()
        if turn is None or turn['task_key']!=f.task_key or turn['state']!='running' or digest(turn['fence'])!=digest(f.value) or (owner is not None and turn['owner']!=owner):
            raise TaskFenced('轮次认领已失效')
        return f,task,turn

    def guard(self,fence,owner=None):
        """模型前后/工具前后的短事务本地复核；HTTP权威复核由服务协调器另行完成。"""
        with self.engine.begin() as c:self._guard(c,fence,owner)

    def runs_for_task(self,fence,owner):
        """返回同scope当前可信task的不可变run集合；先复核认领，不接受请求上传的候选集合。

        该短事务只读取本地绑定，不在锁内调用Spring或模型；协调器另行回读权威许可。
        """
        with self.engine.begin() as c:
            f,task,turn=self._guard(c,fence,owner)
            rows=c.execute(select(self.bindings.c.run_id).where(self.bindings.c.task_key==f.task_key)).scalars().all()
            if f.value['runId'] not in rows:raise TaskFenced('任务运行绑定缺失')
            return frozenset(rows)

    def task_history_runs(self,scope,task_id):
        """受理前读取本人同epoch的公开历史run绑定；无绑定返回空，不将目录版本当执行许可。"""
        # 与TaskFence.task_key共用唯一编码，避免自行拼接task字符串形成跨scope索引。
        from conversation.tasks import task_key
        key=task_key(scope,task_id)
        with self.engine.connect() as c:
            return frozenset(c.execute(select(self.bindings.c.run_id).where(self.bindings.c.task_key==key)).scalars().all())

    def input_decision(self,scope,request_id,fingerprint):
        """同来源重试只回原解释；不同正文/按钮不能借同请求ID消费旧分类。"""
        key=digest([scope.key,request_id])
        with self.engine.connect() as c:row=c.execute(select(self.inputs).where(self.inputs.c.input_key==key)).mappings().one_or_none()
        if row is None:return None
        if row['scope_key']!=scope.key or row['fingerprint']!=fingerprint:raise TaskConflict('同输入身份正文冲突')
        return copy.deepcopy(row['result'])

    def task_context_snapshot(self,scope,run_id,run_ids):
        """只读核验本人任务每个已受理输入的来源后投影；缺证或缺原文保留缺口。

        run_ids来自本库绑定，调用方还须完成当前执行栅栏检查。控制与短回复不属于
        业务run，不能要求其序号连续；也不能因此忽略本任务实际丢失的任何输入。
        """
        from conversation.task_context import project_task_snapshot
        allowed=frozenset(run_ids)
        if run_id not in allowed:raise TaskConflict('上下文运行不在任务范围')
        # 同scope、同task的不可变绑定必须完整匹配，防止调用方扩入其他任务或账号。
        with self.engine.connect() as c:
            bindings=c.execute(select(self.bindings.c.run_id,self.bindings.c.task_key)
                .join(self.tasks,self.tasks.c.task_key==self.bindings.c.task_key)
                .where(self.tasks.c.scope_key==scope.key,self.bindings.c.run_id.in_(allowed))).all()
            if {row.run_id for row in bindings}!=allowed or len({row.task_key for row in bindings})!=1:
                raise TaskConflict('上下文任务绑定不完整')
            receipts=c.execute(select(self.turns.c.run_id,self.turns.c.source_evidence)
                .where(self.turns.c.run_id.in_(allowed))).mappings().all()
        # 公开快照与受理回执分别只读；并发新增导致缺证时保守拒绝，绝不持锁调用模型。
        snapshot=self.ledger.load_snapshot(scope)
        return project_task_snapshot(snapshot,run_id,allowed,source_receipts=receipts)

    def save_input_decision(self,scope,request_id,fingerprint,result):
        """模型结束后短事务写入唯一解释；并发先写者胜出，后来者回读同结果，不持锁等待模型。"""
        key=digest([scope.key,request_id])
        with self.engine.begin() as c:
            self._scope(c,scope)
            row=c.execute(select(self.inputs).where(self.inputs.c.input_key==key).with_for_update()).mappings().one_or_none()
            if row is not None:
                if row['fingerprint']!=fingerprint:raise TaskConflict('同输入身份正文冲突')
                return copy.deepcopy(row['result'])
            c.execute(self.inputs.insert().values(input_key=key,scope_key=scope.key,request_id=request_id,fingerprint=fingerprint,result=copy.deepcopy(result)))
            return copy.deepcopy(result)

    @staticmethod
    def verify_claim_identity(request,authoritative):
        """纯校验同次权威来源与主体；可用于准入前，不执行_scope或建立持久记录。"""
        raw=request.model_dump(by_alias=True);admission=raw['context']['taskAdmission'];f=TaskFence.parse(admission['fence'])
        # 来源、原文、trace及许可都与Spring回读相等；JWT本身不允许调用方编造已受理输入。
        source=raw['context']['conversationSource']
        if authoritative['traceId']!=request.trace_id or authoritative['bodySha256']!=__import__('hashlib').sha256(request.query.encode()).hexdigest() or authoritative['source']!=source:
            raise TaskConflict('本轮原文或来源与受理记录不同')
        if f.value['runId']!=request.run_id or f.scope.user_id!=request.user_id or f.scope.session_id!=request.session_id:raise TaskConflict('运行身份不符')
        return raw,admission,f,source

    def claim(self,request,authoritative,require_input_decision=False):
        """Spring只读受理核对后唯一认领；重复/过期均不产生第二个执行者。"""
        raw,admission,f,source=self.verify_claim_identity(request,authoritative)
        with self.engine.begin() as c:
            self._scope(c,f.scope);task=self._task(c,f.task_key)
            input_result=None
            if require_input_decision:
                # 受理记录的requestId由Spring回读；请求JSON或模型不能自行指定另一个归属回执。
                request_id=authoritative.get('requestId')
                if not isinstance(request_id,str):raise TaskConflict('缺少可信输入归属回执')
                input_result=c.execute(select(self.inputs.c.result).where(self.inputs.c.input_key==digest([f.scope.key,request_id]),
                    self.inputs.c.scope_key==f.scope.key)).scalar_one_or_none()
                if input_result is None or input_result.get('action') not in {'continue','revise','insert'} or input_result.get('executionQuerySha256')!=authoritative['bodySha256']:
                    raise TaskConflict('输入归属与本轮原文不符')
                if input_result['action'] in {'continue','revise'} and input_result['targetTaskId']!=f.value['conversationTaskId']:
                    raise TaskConflict('输入归属目标与许可不符')
            prior=c.execute(select(self.turns).where(self.turns.c.turn_id==f.value['turnId']).with_for_update()).mappings().one_or_none()
            if prior is not None:
                if prior['task_key']!=f.task_key or prior['request_hash']!=digest(raw):raise TaskConflict('同轮次正文冲突')
                return dict(disposition='completed' if prior['completion'] is not None else 'processing',owner=None,completion=copy.deepcopy(prior['completion']))
            if authoritative['admission']!=admission or not admission['mayExecuteTools'] or admission['admissionState']!='admitted':raise TaskFenced('本轮不可执行')
            if task is not None and (task['generation']>f.value['executionGeneration'] or task['task_version']>f.value['taskVersion']):raise TaskFenced('旧代次不能认领')
            if task is not None and task['blocked_command']:
                previous=c.execute(select(self.inbox.c.ack).where(self.inbox.c.command_id==task['blocked_command'])).scalar_one_or_none()
                if previous is None or previous['status'] not in {'checkpoint_saved','aborted'}:raise TaskFenced('控制仍待核查')
                # 当前Spring回读已核验pendingCommand为空及唯一焦点；提交不必再加一次代次，不能臆造额外版本。
            binding=c.execute(select(self.bindings).where(self.bindings.c.run_id==request.run_id).with_for_update()).mappings().one_or_none()
            if binding is not None and binding['task_key']!=f.task_key:raise TaskConflict('run已属于其他任务')
            snapshot=self._run(c,request.run_id)
            if snapshot is not None and (snapshot.get('userId')!=request.user_id or snapshot.get('sessionId')!=request.session_id
                    or snapshot.get('contextProtocolVersion')!=request.schema_version or snapshot.get('status') in {'succeeded','cancelled','failed'}):
                raise TaskConflict('终态或异主run不能重开')
            values=dict(task_version=f.value['taskVersion'],generation=f.value['executionGeneration'],blocked_command=None,last_run_id=request.run_id)
            # checkpointVersion属于具体run，新跟进run从零开始，旧run历史版本保持不可变。
            if task is not None and task['last_run_id']!=request.run_id:values['checkpoint_version']=0
            if task is None:c.execute(self.tasks.insert().values(task_key=f.task_key,scope_key=f.scope.key,task_id=f.value['conversationTaskId'],checkpoint_version=0,**values))
            else:c.execute(update(self.tasks).where(self.tasks.c.task_key==f.task_key).values(**values))
            if binding is None:c.execute(self.bindings.insert().values(run_id=request.run_id,task_key=f.task_key))
            if c.execute(select(self.turns.c.turn_id).where(self.turns.c.active_task_key==f.task_key)).first() is not None:raise TaskConflict('任务已有待核查认领')
            if snapshot is None:
                # 认领与最小待分类检查点/原文同事务；接收后立刻崩溃也能证明尚未发送工具，而不是丢失检查点。
                shell=dict(runId=request.run_id,userId=request.user_id,sessionId=request.session_id,intentSchemaVersion='2.0',contextProtocolVersion=request.schema_version,intent=None,
                    contextClassificationPending=True,phase='initial',slots={},status='running',query=request.query,conversationSource=copy.deepcopy(source),
                    conversationTaskId=f.value['conversationTaskId'],executionGeneration=f.value['executionGeneration'],checkpointVersion=0)
                if input_result is not None:
                    # 新run复用已验证的原13类分类，不由第二次分类反向改变任务；初始工作流仍正常构造。
                    if input_result.get('intent') is None:raise TaskConflict('新运行缺少归属阶段业务分类')
                    shell['taskInputDecision']=copy.deepcopy(input_result)
                self.runs.save(shell,connection=c)
            elif input_result is not None:
                snapshot['taskInputDecision']=copy.deepcopy(input_result);self.runs.save(snapshot,connection=c)
            # 每个新turn都登记本轮原文，恢复只展示停点时也不能遗漏可信输入来源。
            ledger_version,_=self.ledger.load_append_position(f.scope,source['sourceMessageId'],connection=c)
            event=ConversationEvent(source_id=source['sourceMessageId'],turn_seq=source['turnSequence'],event_seq=0,run_id=request.run_id,trace_id=request.trace_id,kind='user',body={'text':request.query})
            result=self.ledger.append_events(f.scope,(event,),ledger_version,connection=c)
            if result.status not in {'accepted','duplicate'}:raise TaskConflict('原输入来源冲突')
            owner=str(uuid.uuid4());c.execute(self.turns.insert().values(turn_id=f.value['turnId'],task_key=f.task_key,run_id=request.run_id,request_hash=digest(raw),fence=f.value,
                source_evidence={**copy.deepcopy(source),'bodySha256':authoritative['bodySha256']},
                owner=owner,state='running',lease_until=now()+timedelta(seconds=90),active_task_key=f.task_key,submitted=False))
            return dict(disposition='claimed',owner=owner,completion=None)

    def save_checkpoint(self,fence,owner,state):
        """公开保存固定防御副本；后续调用者变化不能修改正在校验/提交的检查点。"""
        return self.save_checkpoint_owned(fence,owner,freeze_checkpoint(state))

    @observed("snapshot.db")
    def save_checkpoint_owned(self,fence,owner,snapshot):
        """受认领者保存CAS检查点；控制与业务争用同scope锁，晚响应不能覆盖安全停点。"""
        if not isinstance(snapshot,OwnedCheckpoint):raise TypeError('任务内部保存需要独占快照')
        with self.engine.begin() as c:
            f,task,turn=self._guard(c,fence,owner)
            if snapshot.identity!=(turn['run_id'],f.scope.user_id,f.scope.session_id):raise TaskConflict('检查点归属不符')
            if snapshot.source_checkpoint_version!=task['checkpoint_version']:raise TaskConflict('检查点版本已变化')
            # 只有数据库行锁/版本与归属核对通过才写持久元数据；完整业务字典只读转交底层。
            version=task['checkpoint_version']+1
            snapshot.stamp_task_checkpoint(f.value['conversationTaskId'],f.value['executionGeneration'],version)
            save_owned=getattr(self.runs,'save_owned',None)
            if callable(save_owned):save_owned(snapshot,connection=c)
            else:self.runs.save(snapshot.take_for_storage(),connection=c)
            c.execute(update(self.tasks).where(self.tasks.c.task_key==f.task_key).values(checkpoint_version=version))
            return version

    def complete(self,fence,owner,completion,goal_update=None):
        """首次完整结果及可选目标结果同事务持久化；HTTP补交失败只读此结果，不重跑业务。"""
        self.contracts.task_payload('turnCompletionRequest',completion)
        with self.engine.begin() as c:
            # 完成已保存后先比原结果，不能因state不再running而要求重跑工作流。
            f=TaskFence.parse(fence);self._scope(c,f.scope);self._task(c,f.task_key)
            previous=c.execute(select(self.turns).where(self.turns.c.turn_id==f.value['turnId']).with_for_update()).mappings().one_or_none()
            if previous is not None and previous['completion'] is not None:
                if previous['task_key']!=f.task_key or previous['owner']!=owner or digest(previous['completion'])!=digest(completion):raise TaskConflict('同轮次完成结果冲突')
                return
            f,task,turn=self._guard(c,fence,owner)
            if digest(completion['fence'])!=digest(f.value) or completion['turnId']!=f.value['turnId']:raise TaskConflict('完成许可不符')
            if completion.get('schemaVersion')=='2.3' and goal_update is None:
                # 不能只信协调器内存断言：同scope/task锁下回读持久检查点和目标活动态，关闭并发绕过。
                from conversation.goal_completion import is_uninitialized_stop
                row=self._goal_state_locked(c,f)
                original=dict(self._goal_versions(row),goalContracts=row['goal_contracts'],evidenceRefs=row['evidence_refs'],
                    goalOutcomes=row['goal_outcomes'],planRevisions=row['plan_revisions'],activeRequestId=row['active_request_id'],pendingRequestId=row['pending_request_id'])
                snapshot=c.execute(select(self.runs.runs.c.snapshot).where(self.runs.runs.c.run_id==turn['run_id'])).scalar_one_or_none()
                if not is_uninitialized_stop(snapshot,completion['result'],original):raise TaskConflict('缺少目标结果且非空初始化停点')
            if goal_update is not None:
                # 目标证据和公开结果与本地turn完成共用事务；任何版本或身份不符都会整体回滚。
                if completion.get('schemaVersion')!='2.3' or not isinstance(goal_update,dict) or set(goal_update)!={'evidenceRefs','outcomes'}:
                    raise TaskConflict('目标完成结构无效')
                goal_state=self._goal_state_locked(c,f)
                # 事件流允许在目标结果前后包含卡片或文字；按唯一事件身份查找，不能依赖固定倒数位置。
                goal_events=[event for event in completion['result']['events'] if event.get('eventType')=='goal_outcomes']
                expected=goal_events[0]['payload'] if len(goal_events)==1 else None
                if expected is None or expected.get('outcomes')!=goal_update['outcomes']:
                    raise TaskConflict('目标完成事件与保存结果不一致')
                identifiers=[row.get('goalId') for row in goal_update['outcomes'] if isinstance(row,dict)]
                contracts=goal_state['goal_contracts'] or []
                if (len(identifiers)!=len(goal_update['outcomes']) or set(identifiers)!={row.get('goalId') for row in contracts}
                        or any(row.get('goalRevision')!=goal_state['goal_revision'] or row.get('planRevision')!=goal_state['plan_revision']
                            or row.get('effectVersion')!=goal_state['effect_version'] for row in goal_update['outcomes'])):
                    raise TaskConflict('目标完成版本或身份不一致')
                c.execute(update(self.goal_states).where(self.goal_states.c.task_key==f.task_key).values(
                    evidence_refs=copy.deepcopy(goal_update['evidenceRefs']),goal_outcomes=copy.deepcopy(goal_update['outcomes'])))
            c.execute(update(self.turns).where(self.turns.c.turn_id==f.value['turnId']).values(state='completed',completion=copy.deepcopy(completion),active_task_key=None))

    def mark_submitted(self,fence,completion):
        """Spring确已接受同结果后记录投影已提交；失败保留待补交状态。"""
        f=TaskFence.parse(fence)
        with self.engine.begin() as c:
            self._scope(c,f.scope);row=c.execute(select(self.turns).where(self.turns.c.turn_id==f.value['turnId']).with_for_update()).mappings().one()
            if row['task_key']!=f.task_key or digest(row['completion'])!=digest(completion):raise TaskConflict('完成回执不同')
            c.execute(update(self.turns).where(self.turns.c.turn_id==f.value['turnId']).values(submitted=True))

    def lookup(self,scope,command_id):
        """只读原收件箱；未知返回None，不能写库或推断业务未执行。"""
        with self.engine.connect() as c:
            row=c.execute(select(self.inbox).where(self.inbox.c.command_id==command_id)).mappings().one_or_none()
            if row is None:return None
            if row['scope_key']!=scope.key:raise TaskConflict('命令范围不符')
            return copy.deepcopy(row['ack'])

    def preflight_control(self,raw):
        """控制准入前只读已有命令及引用检查点归属；缺检查点继续原uncertain流程，不伪造安全ACK。"""
        self.contracts.task_payload('taskControlRequest',raw)
        s=raw['scope'];scope=ConversationScope(user_id=s['userId'],session_id=s['sessionId'],epoch=s['conversationEpoch'])
        self.lookup(scope,raw['commandId'])
        # 没有本地run的合法新控制仍由Spring签名scope授权，apply_once保留全部事务栅栏。
        with self.engine.connect() as c:
            for target in raw['targets']:
                ref=target.get('checkpointRef') or target.get('runId')
                if ref is None:continue
                state=self._run(c,ref)
                if state is not None and (state.get('userId')!=scope.user_id or state.get('sessionId')!=scope.session_id):
                    raise TaskConflict('控制检查点范围不符')

    def known_task(self,fence):
        """只读是否已有同scope任务；关新建开关不能把未知任务当已有任务自动建立。"""
        f=TaskFence.parse(fence)
        with self.engine.connect() as c:return c.execute(select(self.tasks.c.task_key).where(self.tasks.c.task_key==f.task_key)).first() is not None

    def control_reconciliation_candidates(self,scope,command_id):
        """短事务提取原不明写的精确核查身份；不在数据库锁内查询Spring或重发写工具。

        仅write_outcome_uncertain可自动核查；缺检查点、缺执行键、终态及不唯一原turn均
        保留待核查，不能从当前焦点或最近一次执行猜测原写入身份。
        """
        with self.engine.begin() as c:
            self._scope(c,scope)
            inbox=c.execute(select(self.inbox).where(self.inbox.c.command_id==command_id).with_for_update()).mappings().one_or_none()
            if inbox is None or inbox['scope_key']!=scope.key:return []
            ack=inbox['ack']
            if ack.get('status')!='uncertain' or ack.get('reasonCode')!='write_outcome_uncertain':return []
            result=[]
            for target in sorted(inbox['request']['targets'],key=lambda row:digest([scope.key,row['conversationTaskId']])):
                ref=target['checkpointRef'];key=digest([scope.key,target['conversationTaskId']]);task=self._task(c,key)
                state=self._run(c,ref) if ref else None
                if state is None or task is None or task['blocked_command']!=command_id:continue
                if state.get('status') in {'succeeded','failed','cancelled'}:continue
                node=state.get('inFlightWrite');action=state.get('taskActions',{}).get(node)
                # 动作账本在HTTP之前持久；没有这份原键证据，就不能因receipt接口可用而解除围栏。
                if not node or not action or action.get('tool') not in {'create_group_buy_order','pay_mock_order','request_refund','submit_complaint'}:continue
                if action.get('outcome') not in {'inflight','uncertain'}:continue
                turns=c.execute(select(self.turns).where(self.turns.c.task_key==key,self.turns.c.run_id==ref,
                    self.turns.c.active_task_key==key)).mappings().all()
                if len(turns)!=1:continue
                result.append(dict(conversationTaskId=target['conversationTaskId'],runId=ref,node=node,tool=action['tool'],
                    executionKey=f"{ref}:{node}:{action['version']}",fingerprint=action['fingerprint'],version=action['version'],
                    checkpointVersion=task['checkpoint_version'],fence=copy.deepcopy(turns[0]['fence'])))
            return result

    def settle_control_write(self,scope,command_id,candidate,receipt):
        """核验原scope/turn/键/工具回执后CAS保存完成节点；unknown/非法证据一律不改变状态。

        网络回执由协调器在事务外取得；本方法只更新Agent私有检查点，不创建/撤销业务，
        不恢复旧grant。并发检查点变化抛TaskConflict，调用方须重新读取，不能覆写。
        """
        resource={'create_group_buy_order':'orderId','pay_mock_order':'orderId','request_refund':'refundId','submit_complaint':'complaintId'}.get(candidate.get('tool'))
        expected=dict(schemaVersion='2.2',state='committed',conversationTaskId=candidate['conversationTaskId'],runId=candidate['runId'],
            turnId=candidate['fence']['turnId'],executionKeyHash=digest(candidate['executionKey']),toolName=candidate['tool'])
        if any(receipt.get(key)!=value for key,value in expected.items()):return False
        resources=receipt.get('resources',{});summary=receipt.get('summary',{})
        if not resource or not isinstance(resources,dict) or not isinstance(resources.get(resource),str) or not resources[resource] or len(resources[resource])>100:return False
        if not isinstance(summary,dict) or not isinstance(summary.get('status'),str):return False
        # 仅保存必要资源与公开状态；回执即便意外增加字段也不能把凭证带入完成节点。
        settled={resource:resources[resource],'status':summary['status']}
        key=digest([scope.key,candidate['conversationTaskId']])
        with self.engine.begin() as c:
            self._scope(c,scope);task=self._task(c,key)
            inbox=c.execute(select(self.inbox).where(self.inbox.c.command_id==command_id).with_for_update()).mappings().one_or_none()
            if inbox is None or inbox['scope_key']!=scope.key or task is None or task['blocked_command']!=command_id:raise TaskConflict('原控制范围已变化')
            target=next((row for row in inbox['request']['targets'] if row['conversationTaskId']==candidate['conversationTaskId']),None)
            if target is None or target['checkpointRef']!=candidate['runId'] or task['generation']!=target['expectedGeneration']:raise TaskConflict('原控制代次已变化')
            state=self._run(c,candidate['runId'])
            if state is None or task['checkpoint_version']!=candidate['checkpointVersion'] or state.get('checkpointVersion')!=candidate['checkpointVersion']:
                raise TaskConflict('核查期间检查点已变化')
            if state.get('userId')!=scope.user_id or state.get('sessionId')!=scope.session_id or state.get('contextProtocolVersion')!='2.2':
                raise TaskConflict('原检查点归属已变化')
            action=state.get('taskActions',{}).get(candidate['node'])
            turn=c.execute(select(self.turns).where(self.turns.c.turn_id==candidate['fence']['turnId']).with_for_update()).mappings().one_or_none()
            if turn is None or turn['task_key']!=key or turn['run_id']!=candidate['runId'] or digest(turn['fence'])!=digest(candidate['fence']):raise TaskConflict('原执行轮次已变化')
            if turn['state']!='running' or turn['active_task_key']!=key:raise TaskConflict('原执行认领已变化')
            if not action or any(action.get(k)!=candidate[k] for k in ['tool','version','fingerprint']) or state.get('inFlightWrite')!=candidate['node']:
                raise TaskConflict('原写入执行键已变化')
            # 原写节点已被权威证实提交；保存完成事实，再清不明标志，后续恢复只从未完成节点推进。
            action.update(outcome='committed',result=copy.deepcopy(settled))
            state.setdefault('completedTasks',{})[candidate['node']]=copy.deepcopy(settled)
            state.setdefault('taskNodeTools',{})[candidate['node']]=candidate['tool']
            state.pop('inFlightWrite',None);state['uncertain']=False
            state['checkpointVersion']=task['checkpoint_version']+1
            self.runs.save(state,connection=c)
            c.execute(update(self.tasks).where(self.tasks.c.task_key==key).values(checkpoint_version=state['checkpointVersion']))
            return True

    def refresh_control_ack(self,scope,command_id):
        """只对原未知写ACK重新核验停点；不重放控制业务或重建命令，退出决定仍单向。"""
        with self.engine.begin() as c:
            self._scope(c,scope)
            row=c.execute(select(self.inbox).where(self.inbox.c.command_id==command_id)).mappings().one_or_none()
            if row is None or row['scope_key']!=scope.key:return None
            if row['ack'].get('status')!='uncertain' or row['ack'].get('reasonCode')!='write_outcome_uncertain':return copy.deepcopy(row['ack'])
            # 任何原目标仍缺证/不明时，GET必须逐字回读旧ACK，不额外推进检查点或堆积pending事件。
            for target in row['request']['targets']:
                state=self._run(c,target['checkpointRef']) if target['checkpointRef'] else None
                if ((target['runId'] is not None and state is None) or (state is not None and (state.get('inFlightWrite') or state.get('uncertain')
                    or (target['runId'] is not None and state.get('status') in {'succeeded','failed','cancelled'})))):return copy.deepcopy(row['ack'])
        return self.apply_once(row['request'],_refresh_uncertain=True)

    def apply_once(self,raw,*,_refresh_uncertain=False):
        """同命令同正文回读；退出决定单向墓碑，安全检查点/公开pending/ACK同一事务。

        已发写入的不明状态禁止安全ACK；模型和只读请求可由代次隔离后舍弃晚响应。
        检查点缺失必须uncertain，不能凭内存未见过推断未执行。
        """
        self.contracts.task_payload('taskControlRequest',raw);raw=copy.deepcopy(raw);s=raw['scope'];scope=ConversationScope(user_id=s['userId'],session_id=s['sessionId'],epoch=s['conversationEpoch'])
        body={**raw};body.pop('decision');fingerprint=digest(body)
        with self.engine.begin() as c:
            self._scope(c,scope);keys=sorted(((digest([scope.key,t['conversationTaskId']]),t) for t in raw['targets']),key=lambda item:item[0])
            if len({key for key,_ in keys})!=len(keys):raise TaskConflict('控制目标重复')
            tasks={key:self._task(c,key) for key,_ in keys}
            old=c.execute(select(self.inbox).where(self.inbox.c.command_id==raw['commandId']).with_for_update()).mappings().one_or_none()
            if old is not None:
                if old['scope_key']!=scope.key or old['request_hash']!=fingerprint:raise TaskConflict('同命令正文冲突')
                # 重复收件只回原回执；uncertain必须另走权威receipt核查，重复派发不能偷偷改检查点版本。
                refresh=(_refresh_uncertain and old['ack'].get('status')=='uncertain' and old['ack'].get('reasonCode')=='write_outcome_uncertain'
                    and raw['decision']==old['decision'])
                if not refresh and (old['decision']=='abort' or raw['decision']==old['decision']):return copy.deepcopy(old['ack'])
            blocked=False;reason=None;checkpoints=[];changes=[]
            for key,target in keys:
                task=tasks[key];version=target['expectedTaskVersion'];generation=target['expectedGeneration']
                if task is not None:
                    if task['generation']>generation or task['task_version']>version:raise TaskConflict('控制代次冲突')
                    if task['blocked_command'] not in {None,raw['commandId']}:
                        # 暂停到恢复之间通常没有普通输入；上个安全ACK的栅栏可被Spring签发的新代次控制替代。
                        prior_ack=c.execute(select(self.inbox.c.ack).where(self.inbox.c.command_id==task['blocked_command'])).scalar_one_or_none()
                        if prior_ack is None or prior_ack['status'] not in {'checkpoint_saved','aborted'} or generation<=task['generation']:raise TaskConflict('原控制仍未停稳')
                ref=target['checkpointRef'];state=self._run(c,ref) if ref else None
                binding=c.execute(select(self.bindings.c.task_key).where(self.bindings.c.run_id==ref)).scalar_one_or_none() if ref else None
                protocol=state.get('contextProtocolVersion') if state is not None else None
                goal_state=None
                if protocol=='2.3':
                    # 2.3 暂停必须同时冻结目标活动态；候选 ACK 未闭合时不能把旧计划标成安全检查点。
                    goal_state=c.execute(select(self.goal_states).where(self.goal_states.c.task_key==key).with_for_update()).mappings().one_or_none()
                goal_unready=protocol=='2.3' and (goal_state is None or goal_state['pending_request_id'] is not None)
                missing=(target['runId'] is not None and ref!=target['runId']) or (ref is not None and (
                    state is None or binding!=key or state.get('userId')!=scope.user_id or state.get('sessionId')!=scope.session_id
                    or protocol not in {'2.2','2.3'} or goal_unready))
                uncertain=state is not None and (state.get('inFlightWrite') or state.get('uncertain'))
                if missing or uncertain:blocked=True;reason='checkpoint_missing' if missing else 'write_outcome_uncertain'
                terminal=state is not None and state.get('status') in {'succeeded','cancelled','failed'}
                # Agent已完成但Spring还认为run在途时，先核查持久完成回执；不能把它恢复成可执行旧run。
                if terminal and target['runId'] is not None:blocked=True;reason='completion_pending'
                if state is not None and target['runId'] is None and not terminal:blocked=True;reason='checkpoint_status_conflict'
                change_checkpoint=state is not None and not missing and not terminal and target['runId'] is not None
                cp=(task['checkpoint_version'] if task else 0)+(1 if change_checkpoint else 0)
                values=dict(task_version=version,generation=generation,blocked_command=raw['commandId'],checkpoint_version=cp)
                if task is None:c.execute(self.tasks.insert().values(task_key=key,scope_key=scope.key,task_id=target['conversationTaskId'],last_run_id=ref,**values))
                else:c.execute(update(self.tasks).where(self.tasks.c.task_key==key).values(**values))
                if change_checkpoint:
                    # 保留原slots/plan/已完成节点；只登记控制停点，原业务终态不会变成可运行状态。
                    state.update(checkpointVersion=cp,executionGeneration=generation,taskControlStop=dict(commandId=raw['commandId'],action=raw['action'],decision=raw['decision']))
                    self.runs.save(state,connection=c);changes.append((target,state))
                checkpoints.append(dict(conversationTaskId=target['conversationTaskId'],runId=target['runId'],checkpointVersion=cp))
            ack=dict(schemaVersion='2.2',commandId=raw['commandId'],scope=s,status='uncertain' if blocked else 'aborted' if raw['decision']=='abort' else 'checkpoint_saved',
                writeOutcome='uncertain' if blocked else 'none',checkpoints=checkpoints,reasonCode=reason)
            self.contracts.task_payload('controlAck',ack)
            # 只有安全停点才释放执行占位；不明写保留原turn/key用于receipt核查。
            if not blocked:
                for key,_ in keys:
                    # 活动占位在claim时固定为自身task_key，唯一索引可直接锁定本任务的一行。
                    # 仅按非索引task_key扫描会锁住其他scope的主键，并与其完成回执释放占位形成死锁。
                    # 继续保留task_key归属条件；未知写仍由blocked分支保留，不扩大控制作用范围。
                    c.execute(update(self.turns).where(self.turns.c.active_task_key==key,
                        self.turns.c.task_key==key).values(state='fenced',active_task_key=None))
            if changes:
                # pending属于原run最后可信输入来源；控制协议不含turnSequence，禁止猜测新控制输入的顺序。
                # 逐条沿同事务真实位置追加，ACK/检查点/公开事件在最后一起提交。
                for target,state in changes:
                    source=state.get('conversationSource')
                    if not source:raise TaskConflict('检查点缺可信来源')
                    ledger_version,seq=self.ledger.load_append_position(scope,source['sourceMessageId'],connection=c)
                    event=ConversationEvent(source_id=source['sourceMessageId'],turn_seq=source['turnSequence'],event_seq=seq,
                        run_id=target['runId'] or target['checkpointRef'],trace_id='task-control',kind='pending',
                        body=dict(conversation_task_id=target['conversationTaskId'],control_command_id=raw['commandId'],
                            status='awaiting_reconciliation' if blocked else 'paused',
                            control_action=raw['action'],
                            phase=state.get('phase','initial'),source_refs=[source['sourceMessageId']+':'+str(seq)]))
                    result=self.ledger.append_events(scope,(event,),ledger_version,connection=c)
                    if result.status not in {'accepted','duplicate'}:raise TaskConflict('控制公开停点冲突')
            values=dict(scope_key=scope.key,request_hash=fingerprint,request=raw,decision=raw['decision'],ack=ack,updated_at=now())
            if old is None:c.execute(self.inbox.insert().values(command_id=raw['commandId'],**values))
            else:c.execute(update(self.inbox).where(self.inbox.c.command_id==raw['commandId']).values(**values))
            return copy.deepcopy(ack)

    def _goal_state_locked(self,c,f):
        """在已持scope/task锁的事务中初始化并锁定目标活动态；旧任务默认1/1/0但不自动升级协议。"""
        stmt=insert(self.goal_states).values(task_key=f.task_key,scope_key=f.scope.key,goal_revision=1,plan_revision=1,effect_version=0,
            goal_contracts=[],evidence_refs=[],goal_outcomes=[],plan_revisions=[],recovery_counters={})
        c.execute(stmt.on_duplicate_key_update(task_key=stmt.inserted.task_key))
        return c.execute(select(self.goal_states).where(self.goal_states.c.task_key==f.task_key).with_for_update()).mappings().one()

    @staticmethod
    def _goal_versions(row):
        """将数据库列转换为协议字段；字段名固定，调用方不能用缺省最新值绕过CAS。"""
        return dict(goalRevision=row['goal_revision'],planRevision=row['plan_revision'],effectVersion=row['effect_version'])

    def stage_goal_revision(self,fence,owner,request_id,expected,candidate):
        """验证来源和三版本后持久化私有候选；短事务内不调用Spring、模型或领域工具。"""
        if not isinstance(request_id,str) or not request_id or len(request_id)>100:raise TaskConflict('目标请求身份无效')
        if not isinstance(expected,dict) or set(expected)!={'goalRevision','planRevision','effectVersion'} or any(type(v) is not int or v<0 for v in expected.values()):
            raise TaskConflict('目标版本无效')
        if not isinstance(candidate,dict) or set(candidate)!={'goalRevision','planRevision','effectVersion','goalContracts','plan','projection'}:
            raise TaskConflict('目标候选结构无效')
        # 公开投影先过2.3 Schema，避免私有候选持久化后才发现无法安全发布。
        self.contracts.goal_payload('goalProjection',candidate['projection'])
        candidate_hash=digest(candidate);request_hash=digest(dict(expected=expected,candidate=candidate))
        with self.engine.begin() as c:
            f,task,turn=self._guard(c,fence,owner);state=self._goal_state_locked(c,f)
            request_key=digest([f.scope.key,request_id])
            previous=c.execute(select(self.goal_candidates).where(self.goal_candidates.c.request_key==request_key).with_for_update()).mappings().one_or_none()
            if previous is not None:
                if previous['task_key']!=f.task_key or previous['request_hash']!=request_hash:raise TaskConflict('同请求目标候选冲突')
                return dict(requestId=request_id,candidateHash=previous['candidate_hash'],state=previous['state'],
                    **{name:previous['candidate'][name] for name in ('goalRevision','planRevision','effectVersion')})
            if expected!=self._goal_versions(state):raise TaskConflict('目标版本已变化')
            # 候选只能基于当前业务效果，目标/计划各至多前进一版且至少一个实际变化。
            proposed={name:candidate[name] for name in ('goalRevision','planRevision','effectVersion')}
            if (proposed['effectVersion']!=state['effect_version'] or proposed['goalRevision'] not in {state['goal_revision'],state['goal_revision']+1}
                    or proposed['planRevision'] not in {state['plan_revision'],state['plan_revision']+1}
                    or (proposed['goalRevision'],proposed['planRevision'])==(state['goal_revision'],state['plan_revision'])):
                raise TaskConflict('候选目标版本无效')
            projection=candidate['projection']
            if (projection['conversationTaskId']!=f.value['conversationTaskId'] or projection['taskVersion']!=f.value['taskVersion']
                    or any(projection[key]!=proposed[key] for key in ('goalRevision','planRevision','effectVersion'))):
                raise TaskConflict('公开投影版本或任务归属不符')
            contracts=candidate['goalContracts']
            if not isinstance(contracts,list) or not 1<=len(contracts)<=8:raise TaskConflict('目标合同数量无效')
            goal_ids=[item.get('goalId') for item in contracts if isinstance(item,dict)]
            outcome_ids=[item.get('goalId') for item in projection['outcomes']]
            if len(goal_ids)!=len(contracts) or len(set(goal_ids))!=len(goal_ids) or set(goal_ids)!=set(outcome_ids):raise TaskConflict('目标合同与公开结果不一致')
            # 初始合同来源必须是当前受理原文；后续修订可原样保留旧合同来源，或把受影响目标改绑到
            # 当前纠正原文。除此以外的sourceMessageId没有本任务证据，不能由模型或客户端注入。
            trusted=turn['source_evidence'] or {}
            previous={item.get('goalId'):item for item in (state['goal_contracts'] or []) if isinstance(item,dict)}
            for contract in contracts:
                source=contract.get('sourceRef')
                prior=previous.get(contract.get('goalId'),{}).get('sourceRef')
                current=(isinstance(source,dict) and source.get('conversationEpoch')==f.scope.epoch
                    and source.get('sourceMessageId')==trusted.get('sourceMessageId'))
                unchanged=isinstance(prior,dict) and source==prior
                if not current and not unchanged:raise TaskConflict('目标来源不属于当前可信任务')
            c.execute(self.goal_candidates.insert().values(request_key=request_key,request_id=request_id,task_key=f.task_key,scope_key=f.scope.key,
                request_hash=request_hash,candidate_hash=candidate_hash,expected=copy.deepcopy(expected),candidate=copy.deepcopy(candidate),state='pending',created_at=now()))
            c.execute(update(self.goal_states).where(self.goal_states.c.task_key==f.task_key).values(pending_request_id=request_id))
            return dict(requestId=request_id,candidateHash=candidate_hash,state='pending',**proposed)

    def pending_goal_revision(self,fence,request_id):
        """按原scope/requestId回读候选摘要；不接受另一任务或账号借同字符串查询。"""
        f=TaskFence.parse(fence);request_key=digest([f.scope.key,request_id])
        with self.engine.connect() as c:
            task=c.execute(select(self.tasks).where(self.tasks.c.task_key==f.task_key)).mappings().one_or_none()
            row=c.execute(select(self.goal_candidates).where(self.goal_candidates.c.request_key==request_key)).mappings().one_or_none()
        if task is None or row is None or row['task_key']!=f.task_key or row['scope_key']!=f.scope.key:raise TaskConflict('目标候选不存在')
        value={name:copy.deepcopy(row[name]) for name in ('request_id','candidate_hash','state','expected','receipt')}
        return dict(requestId=value['request_id'],candidateHash=value['candidate_hash'],state=value['state'],
            expected=value['expected'],receipt=value['receipt'])

    def activate_goal_revision(self,fence,owner,receipt):
        """仅匹配原requestId、候选摘要和三版本的Spring回执；不匹配时持久标记待核查。"""
        mismatch=False
        with self.engine.begin() as c:
            f,task,turn=self._guard(c,fence,owner);state=self._goal_state_locked(c,f)
            request_id=receipt.get('requestId') if isinstance(receipt,dict) else None
            request_key=digest([f.scope.key,request_id]) if isinstance(request_id,str) else ''
            row=c.execute(select(self.goal_candidates).where(self.goal_candidates.c.request_key==request_key).with_for_update()).mappings().one_or_none()
            if row is None or row['task_key']!=f.task_key:raise TaskConflict('目标回执没有原候选')
            candidate=row['candidate'];expected=row['expected'];proposed={name:candidate[name] for name in ('goalRevision','planRevision','effectVersion')}
            if row['state']=='active':
                if digest(row['receipt'])!=digest(receipt):raise TaskConflict('同目标回执冲突')
                return self._goal_versions(state)
            valid=(receipt.get('schemaVersion')=='2.3' and receipt.get('state')=='committed'
                and receipt.get('candidateHash')==row['candidate_hash']
                and all(receipt.get(name)==proposed[name] for name in ('goalRevision','planRevision','effectVersion'))
                and self._goal_versions(state)==expected)
            if not valid:
                c.execute(update(self.goal_candidates).where(self.goal_candidates.c.request_key==request_key).values(state='needs_attention',receipt=copy.deepcopy(receipt)))
                mismatch=True
            else:
                histories=list(state['plan_revisions'] or []);histories.append(dict(requestId=request_id,planRevision=proposed['planRevision'],plan=candidate['plan']))
                c.execute(update(self.goal_states).where(self.goal_states.c.task_key==f.task_key).values(
                    goal_revision=proposed['goalRevision'],plan_revision=proposed['planRevision'],effect_version=proposed['effectVersion'],
                    goal_contracts=copy.deepcopy(candidate['goalContracts']),goal_outcomes=copy.deepcopy(candidate['projection']['outcomes']),
                    plan_revisions=histories,active_request_id=request_id,pending_request_id=None))
                c.execute(update(self.goal_candidates).where(self.goal_candidates.c.request_key==request_key).values(state='active',receipt=copy.deepcopy(receipt)))
        if mismatch:raise TaskConflict('Spring目标回执与原候选不一致')
        return proposed

    def goal_state(self,fence):
        """读取私有活动态和待核查状态；返回副本，调用方修改不会绕过数据库CAS。"""
        f=TaskFence.parse(fence)
        with self.engine.begin() as c:
            self._scope(c,f.scope);task=self._task(c,f.task_key)
            if task is None:raise TaskConflict('目标任务不存在')
            row=self._goal_state_locked(c,f);pending=None
            if row['pending_request_id']:
                key=digest([f.scope.key,row['pending_request_id']])
                pending=c.execute(select(self.goal_candidates.c.state).where(self.goal_candidates.c.request_key==key)).scalar_one_or_none()
            return dict(goalRevision=row['goal_revision'],planRevision=row['plan_revision'],effectVersion=row['effect_version'],
                goalContracts=copy.deepcopy(row['goal_contracts']),evidenceRefs=copy.deepcopy(row['evidence_refs']),
                goalOutcomes=copy.deepcopy(row['goal_outcomes']),planRevisions=copy.deepcopy(row['plan_revisions']),
                recoveryCounters=copy.deepcopy(row['recovery_counters']),activeRequestId=row['active_request_id'],
                pendingRequestId=row['pending_request_id'],pendingState=pending)

    def synchronize_goal_effect(self,fence,owner,authoritative):
        """按工具成功信封同步Spring已提交的effectVersion，且最多前进一个版本。

        该操作不判断业务成功，也不生成效果；业务事实已经由同一Spring工具事务提交。
        本地只接受相同目标/计划/目标集合的当前版本或下一版本，避免跨任务响应推进私有状态。
        """
        fields={'goalRevision','planRevision','effectVersion','goalIds'}
        if (not isinstance(authoritative,dict) or set(authoritative)!=fields
                or any(type(authoritative[name]) is not int or authoritative[name]<0
                    for name in ('goalRevision','planRevision','effectVersion'))
                or not isinstance(authoritative['goalIds'],list) or not authoritative['goalIds']
                or any(not isinstance(item,str) or not item for item in authoritative['goalIds'])
                or len(set(authoritative['goalIds']))!=len(authoritative['goalIds'])):
            raise TaskConflict('权威目标效果版本无效')
        with self.engine.begin() as c:
            f,task,turn=self._guard(c,fence,owner);row=self._goal_state_locked(c,f)
            contracts=row['goal_contracts'] or [];goal_ids=[item.get('goalId') for item in contracts if isinstance(item,dict)]
            if (row['pending_request_id'] is not None or row['goal_revision']!=authoritative['goalRevision']
                    or row['plan_revision']!=authoritative['planRevision'] or set(goal_ids)!=set(authoritative['goalIds'])):
                raise TaskConflict('权威目标效果不属于当前活动计划')
            current=row['effect_version'];target=authoritative['effectVersion']
            if target==current:return dict(changed=False,**self._goal_versions(row))
            if target!=current+1:raise TaskConflict('权威目标效果版本不连续')
            # 既有公开结果仍表达相同目标状态，只统一版本；当前写节点的新结果将在本轮完成时覆盖状态和资源摘要。
            outcomes=[]
            for value in row['goal_outcomes'] or []:
                outcome=copy.deepcopy(value);outcome['effectVersion']=target;outcomes.append(outcome)
            c.execute(update(self.goal_states).where(self.goal_states.c.task_key==f.task_key).values(
                effect_version=target,goal_outcomes=outcomes))
            return dict(changed=True,goalRevision=row['goal_revision'],planRevision=row['plan_revision'],effectVersion=target)

    def consume_recovery_round(self,fence,owner,goal_id,limit):
        """在任务围栏内原子消费一次目标恢复轮；revision变化不删除既有计数。"""
        if not isinstance(goal_id,str) or not goal_id or type(limit) is not int or limit<=0:raise TaskConflict('恢复预算参数无效')
        with self.engine.begin() as c:
            f,task,turn=self._guard(c,fence,owner);row=self._goal_state_locked(c,f);counters=dict(row['recovery_counters'] or {})
            current=counters.get(goal_id,0)
            if type(current) is not int or current<0:raise TaskConflict('恢复预算数据损坏')
            if current>=limit:raise TaskConflict('目标恢复预算已耗尽')
            counters[goal_id]=current+1;c.execute(update(self.goal_states).where(self.goal_states.c.task_key==f.task_key).values(recovery_counters=counters))
            return counters[goal_id]

    def consume_recovery_budget(self,fence,owner,budget_keys,limit):
        """在一个围栏事务内消费多个恢复预算键，任一耗尽时全部不变。

        共享读取节点可能同时服务多个目标，因此不能逐目标提交后在中途失败。调用方传入
        已带目标、节点和参数摘要的私有键；这些键只用于计数，不进入公开投影。
        """
        keys=tuple(dict.fromkeys(budget_keys))
        if (not keys or any(not isinstance(key,str) or not key or len(key)>300 for key in keys)
                or type(limit) is not int or limit<=0):
            raise TaskConflict('恢复预算参数无效')
        with self.engine.begin() as c:
            f,task,turn=self._guard(c,fence,owner);row=self._goal_state_locked(c,f);counters=dict(row['recovery_counters'] or {})
            # 先校验全部当前值，再统一写回；避免共享节点只消费部分目标后留下不可解释的半状态。
            current={}
            for key in keys:
                value=counters.get(key,0)
                if type(value) is not int or value<0:raise TaskConflict('恢复预算数据损坏')
                if value>=limit:raise TaskConflict('目标恢复预算已耗尽')
                current[key]=value
            for key,value in current.items():counters[key]=value+1
            c.execute(update(self.goal_states).where(self.goal_states.c.task_key==f.task_key).values(recovery_counters=counters))
            return {key:counters[key] for key in keys}

    def recovery_rounds(self,fence,goal_id):
        """只读返回持久恢复轮数；缺记录为零，但损坏数据明确拒绝。"""
        f=TaskFence.parse(fence)
        with self.engine.connect() as c:row=c.execute(select(self.goal_states.c.recovery_counters).where(self.goal_states.c.task_key==f.task_key,self.goal_states.c.scope_key==f.scope.key)).scalar_one_or_none()
        if row is None:return 0
        value=(row or {}).get(goal_id,0)
        if type(value) is not int or value<0:raise TaskConflict('恢复预算数据损坏')
        return value
