"""MySQL 会话事件账本：原子追加、工作版本 CAS、精确快照及合成留存清理。

依赖 SQLAlchemy 与 MySQL 8。事务中只执行本地确定性数据处理，不调用模型或
外部工具；业务运行检查点和交易表不属于此模块的清理范围。
"""

# 阶段观测只记录时长及安全计数，不改变请求、返回、权限或异常传播。
from service.telemetry import observed
from datetime import datetime, timedelta, timezone
import copy
import hashlib
import uuid
from contextlib import nullcontext
from sqlalchemy import (Boolean,Column,DateTime,Index,Integer,JSON,MetaData,String,Table,UniqueConstraint,
                        delete,func,literal,select,union_all,update)
from sqlalchemy.dialects.mysql import insert
from conversation.models import AppendResult,ContextSnapshot,ConversationEvent,ConversationScope,canonical


def utc_naive(value=None):
    """数据库统一存 UTC 无时区时间；传入受控时钟用于验收，避免本地时区影响失活判断。"""
    return (value or datetime.now(timezone.utc)).astimezone(timezone.utc).replace(tzinfo=None)


class ConversationStore:
    """只使用真实 MySQL 事务，不以 runId 锁或 SQLite 替代会话并发控制。"""

    def __init__(self,engine):
        """创建本模块拥有的表；重复初始化安全，错误直接暴露而非退回内存存储。"""
        if engine.dialect.name!="mysql":
            raise ValueError("会话账本必须使用 MySQL")
        self.engine=engine
        metadata=MetaData()
        self.scopes=Table("conversation_scopes",metadata,
            Column("scope_key",String(64),primary_key=True),Column("user_id",String(100),nullable=False),
            Column("session_id",String(100),nullable=False),Column("epoch",String(100),nullable=False),
            Column("version",Integer,nullable=False),Column("active",Boolean,nullable=False),
            Column("updated_at",DateTime,nullable=False),Index("ix_context_idle","active","updated_at"))
        self.events=Table("conversation_events",metadata,
            Column("scope_key",String(64),primary_key=True),Column("source_id",String(100),primary_key=True),
            Column("event_seq",Integer,primary_key=True),Column("turn_seq",Integer,nullable=False),
            Column("accepted_version",Integer,nullable=False),Column("fingerprint",String(64),nullable=False),
            Column("event",JSON,nullable=False),Index("ix_context_replay","scope_key","turn_seq","event_seq"))
        self.snapshots=Table("conversation_snapshots",metadata,Column("scope_key",String(64),primary_key=True),
            Column("version",Integer,primary_key=True),Column("snapshot",JSON,nullable=False))
        # 当前公开实体和展示独立存储，后续大结果省略不影响序数证据；历史以版本快照复核。
        self.entities=Table("conversation_entities",metadata,Column("scope_key",String(64),primary_key=True),
            Column("entity_key",String(140),primary_key=True),Column("version",Integer,nullable=False),Column("fact",JSON,nullable=False))
        self.presentations=Table("conversation_presentations",metadata,Column("scope_key",String(64),primary_key=True),
            Column("presentation_id",String(100),primary_key=True),Column("presentation_version",Integer,primary_key=True),
            Column("fact",JSON,nullable=False))
        # 摘要任务独立持久化；租约和结果提交与业务运行表隔离，不靠进程协程保存队列。
        self.summary_jobs=Table("conversation_summary_jobs",metadata,Column("job_id",String(64),primary_key=True),
            Column("scope_key",String(64),nullable=False),Column("source_hash",String(64),nullable=False),
            Column("from_seq",Integer,nullable=False),Column("through_seq",Integer,nullable=False),
            Column("expected_version",Integer,nullable=False),Column("policy_version",String(100),nullable=False),
            Column("status",String(20),nullable=False),Column("attempts",Integer,nullable=False),
            Column("lease_owner",String(100)),Column("lease_until",DateTime),Column("error_code",String(100)),
            UniqueConstraint("scope_key","from_seq","through_seq","source_hash","policy_version",name="ux_context_summary_range"))
        self.summary_segments=Table("conversation_summary_segments",metadata,Column("scope_key",String(64),primary_key=True),
            Column("job_id",String(64),primary_key=True),Column("segment",JSON,nullable=False))
        self.metadata=metadata
        metadata.create_all(engine)

    def _read_append_material(self,connection,scope,source_id=None):
        """一次读取追加所需的 scope、原事件和摘要段，并可计算指定来源的下个序号。

        返回值只在当前活动事务内有效；调用方随后仍须执行带版本条件的 UPDATE，不能把本次
        一致性读取当成写锁或授权。把三类记录放进 UNION ALL，避免正常控制轮分别读取同一
        scope 的版本、来源序号和历史材料。
        """
        statement=union_all(
            select(self.events.c.source_id,self.events.c.event_seq,self.events.c.fingerprint,
                self.events.c.event.label('payload'),literal('event').label('record_kind'),
                literal(None).label('scope_version'),literal(None).label('scope_active'))
                .where(self.events.c.scope_key==scope.key),
            select(literal(None),literal(None),literal(None),self.summary_segments.c.segment,
                literal('summary'),literal(None),literal(None))
                .where(self.summary_segments.c.scope_key==scope.key),
            select(literal(None),literal(None),literal(None),literal(None),literal('scope'),
                self.scopes.c.version,self.scopes.c.active)
                .where(self.scopes.c.scope_key==scope.key))
        current=None;existing=[];segments=[];highest=0
        for row in connection.execute(statement).mappings():
            if row['record_kind']=='scope':
                current=dict(version=row['scope_version'],active=bool(row['scope_active']))
            elif row['record_kind']=='event':
                existing.append(dict(source_id=row['source_id'],event_seq=row['event_seq'],
                    fingerprint=row['fingerprint'],event=row['payload']))
                if source_id is not None and row['source_id']==source_id:highest=max(highest,row['event_seq'])
            else:
                segments.append(row['payload'])
        return dict(scope_key=scope.key,source_id=source_id,scope=current,existing=tuple(existing),
            segments=tuple(segments),next_seq=highest+1,_connection=connection)

    def prepare_append(self,scope,source_id,*,connection):
        """在调用方事务内冻结一次追加材料，供同连接构造事件后直接执行条件 CAS。

        参数 ``connection`` 必须属于当前账本且已开启事务；``source_id`` 只用于计算派生事件
        序号。返回对象不得跨事务或跨 scope 复用，``append_events`` 会再次校验这些边界。
        """
        if connection is None or connection.engine is not self.engine or not connection.in_transaction():
            raise ValueError('追加准备需要同引擎的活动事务')
        scope=ConversationScope.model_validate(scope)
        if not isinstance(source_id,str) or not source_id or len(source_id)>100:
            raise ValueError('追加来源身份无效')
        return self._read_append_material(connection,scope,source_id)

    def append_events(self,scope,events,expected_version,*,connection=None,preparation=None):
        """原子追加并CAS；可复用同引擎的调用方事务，让控制状态与公开事实一起提交或回滚。

        connection为空时本模块管理事务；提供连接时必须已有事务且来自同一引擎，
        调用方负责最终提交，不允许借此跨库写入或自动提交半份状态。``preparation`` 只能来自
        同一连接的 ``prepare_append``，用于省去重复读取；冲突不追加事件。
        """
        if connection is not None and (connection.engine is not self.engine or not connection.in_transaction()):
            raise ValueError('会话追加需要同引擎的活动事务')
        scope=ConversationScope.model_validate(scope)
        # 深复制可变正文后再锁定事务，防止调用方在等待数据库期间改变待验收事实。
        events=tuple(ConversationEvent.model_validate(copy.deepcopy(row.model_dump() if isinstance(row,ConversationEvent) else row)) for row in events)
        if not events or isinstance(expected_version,bool) or not isinstance(expected_version,int) or expected_version<0:
            raise ValueError("追加事件及期望版本无效")
        # 同批次自身也可能有重复或冲突，先在持锁前固定输入，禁止静默最后一条覆盖。
        unique={}
        for event in events:
            key=(event.source_id,event.event_seq)
            if key in unique and unique[key].fingerprint!=event.fingerprint:
                return AppendResult(status="conflict",version=self.load_snapshot(scope).version,reason="source_body_conflict")
            unique[key]=event
        # 共用连接仅用于本地事务闭合，不在持锁期间执行模型或外部工具。
        with (self.engine.begin() if connection is None else nullcontext(connection)) as connection:
            # 零版本可能是首次并发输入，保留原子初始化；非零版本不能重建已删除的旧epoch。
            if expected_version==0:self._ensure_scope(connection,scope)
            if preparation is None:
                material=self._read_append_material(connection,scope)
            else:
                # 准备材料携带连接对象只用于进程内身份校验，绝不会写入日志、数据库或公开结果。
                valid=(isinstance(preparation,dict) and preparation.get('_connection') is connection
                    and preparation.get('scope_key')==scope.key
                    and all(event.source_id==preparation.get('source_id') for event in events))
                if not valid:raise ValueError('追加准备不属于当前事务、scope或来源')
                material=preparation
            current=material['scope']
            if current is None and expected_version!=0:
                return AppendResult(status='conflict',version=0,reason='scope_missing')
            if current is not None and not current['active']:
                return AppendResult(status='conflict',version=current['version'],reason='epoch_inactive')
            version=0 if current is None else current['version']
            existing=list(material['existing']);segments=list(material['segments'])
            known={(row["source_id"],row["event_seq"]):row for row in existing}
            new=[]
            for key,event in unique.items():
                prior=known.get(key)
                if prior is not None and prior["fingerprint"]!=event.fingerprint:
                    # 正文冲突是异常分支；锁读 scope 只为返回权威版本并保持失活优先级，不影响正常追加往返数。
                    current=connection.execute(select(self.scopes.c.version,self.scopes.c.active)
                        .where(self.scopes.c.scope_key==scope.key).with_for_update()).mappings().one_or_none()
                    if current is None:return AppendResult(status='conflict',version=0,reason='scope_missing')
                    if not current['active']:
                        return AppendResult(status='conflict',version=current['version'],reason='epoch_inactive')
                    return AppendResult(status="conflict",version=current['version'],reason="source_body_conflict")
                if prior is None:
                    new.append(event)
            if not new:
                # 幂等返回仍复核 scope 存在且有效；与旧实现一样，重复正文不受调用方旧版本影响。
                current=connection.execute(select(self.scopes.c.version,self.scopes.c.active)
                    .where(self.scopes.c.scope_key==scope.key).with_for_update()).mappings().one_or_none()
                if current is None:return AppendResult(status='conflict',version=0,reason='scope_missing')
                if not current['active']:
                    return AppendResult(status='conflict',version=current['version'],reason='epoch_inactive')
                return AppendResult(status="duplicate",version=current['version'])
            if version!=expected_version:
                return AppendResult(status='conflict',version=version,reason='stale_version')
            # 单条条件 UPDATE 原子核对 active/version、推进版本并取得行锁；事件和快照仍在同一事务提交。
            changed=connection.execute(update(self.scopes).where(self.scopes.c.scope_key==scope.key,
                self.scopes.c.version==expected_version,self.scopes.c.active.is_(True))
                .values(version=expected_version+1,updated_at=utc_naive()))
            if changed.rowcount!=1:
                # 失败路径使用锁定读取得提交后的权威状态；不凭 UPDATE 行数猜测失活、缺失或竞争。
                current=connection.execute(select(self.scopes.c.version,self.scopes.c.active)
                    .where(self.scopes.c.scope_key==scope.key).with_for_update()).mappings().one_or_none()
                if current is None:return AppendResult(status='conflict',version=0,reason='scope_missing')
                if not current['active']:
                    return AppendResult(status='conflict',version=current['version'],reason='epoch_inactive')
                if current['version']!=expected_version:
                    return AppendResult(status='conflict',version=current['version'],reason='stale_version')
                raise RuntimeError("会话 CAS 原子更新失败")
            version=expected_version
            connection.execute(insert(self.events),[dict(scope_key=scope.key,source_id=event.source_id,event_seq=event.event_seq,
                turn_seq=event.turn_seq,accepted_version=version+1,fingerprint=event.fingerprint,event=event.model_dump(mode="json")) for event in new])
            # 投影只依赖可信输入顺序；晚到的旧轮事实不能覆盖较新纠正。
            all_events=[ConversationEvent.model_validate(row["event"]) for row in existing]+new
            snapshot=self._with_summaries(connection,self._project(scope,version+1,all_events),segments=segments)
            connection.execute(insert(self.snapshots).values(scope_key=scope.key,version=version+1,snapshot=snapshot.model_dump(mode="json")))
            # 版本快照与当前实体索引一起提交，列表大正文后续省略仍能定位公开对象出处。
            # 只有受控工具结果能够产生实体；原历史与新快照均无对象时，索引必为空。
            # 文本控制轮次跳过无意义DELETE，仍保留事件、版本快照和CAS的同事务提交。
            had_entities=any(row['event'].get('kind')=='tool_result' and
                row['event'].get('body',{}).get('validated') is True and row['event'].get('body',{}).get('objects')
                for row in existing)
            if snapshot.entities or had_entities:
                connection.execute(delete(self.entities).where(self.entities.c.scope_key==scope.key))
            if snapshot.entities:
                connection.execute(insert(self.entities),[dict(scope_key=scope.key,entity_key=row["entity_key"],
                    version=version+1,fact=row) for row in snapshot.entities])
            # 展示当前版本与事件/快照原子推进，恢复读取不依赖某进程最近完成的列表。
            # 任何历史展示事件都要求原维护路径，包括被修订为空的旧列表，不能留下可用旧顺序。
            had_presentations=any(row['event'].get('kind')=='presentation' for row in existing)
            if snapshot.presentations or had_presentations:
                connection.execute(delete(self.presentations).where(self.presentations.c.scope_key==scope.key))
            if snapshot.presentations:
                connection.execute(insert(self.presentations),[dict(scope_key=scope.key,presentation_id=row["presentationId"],
                    presentation_version=row["version"],fact=row) for row in snapshot.presentations])
            return AppendResult(status="accepted",version=version+1)

    def _ensure_scope(self,connection,scope):
        """首次输入原子初始化版本 0；已存在范围只保持原键，不重置版本或重新激活旧 epoch。"""
        statement=insert(self.scopes).values(scope_key=scope.key,user_id=scope.user_id,session_id=scope.session_id,
            epoch=scope.epoch,version=0,active=True,updated_at=utc_naive())
        connection.execute(statement.on_duplicate_key_update(scope_key=statement.inserted.scope_key))

    @staticmethod
    @observed("snapshot.project")
    def _project(scope,version,events):
        """按可信顺序重放；缺输入轮或显式历史故障保持缺口，不能包装成完整历史。"""
        ordered=tuple(sorted(events,key=lambda row:(row.turn_seq,row.event_seq,row.source_id)))
        turns={row.turn_seq for row in ordered if row.kind=="user"}
        gap=any(row.kind=="source_gap" for row in ordered) or bool(turns and turns!=set(range(1,max(turns)+1)))
        from conversation.projection import project_facts
        return project_facts(ContextSnapshot(scope=scope,version=version,events=ordered,source_gap=gap))

    def load_append_position(self,scope,source_id,*,connection=None):
        """一次只读查询取得CAS版本及本来源下个派生序号，不加载正文或快照。

        返回(version,next_seq)，未知会话为(0,1)；可复用同引擎活动事务减少连接借用。
        查询与提交之间允许竞争，最终追加仍在行锁内复核版本/来源/epoch，读取不是授权。
        """
        if connection is not None and (connection.engine is not self.engine or not connection.in_transaction()):
            raise ValueError('追加位置读取需要同引擎活动事务')
        scope=ConversationScope.model_validate(scope)
        if not isinstance(source_id,str) or not source_id or len(source_id)>100:
            raise ValueError('追加来源身份无效')
        # 标量子查询限定完整scope和来源；只读索引列，不反序列化历史JSON。
        highest=select(func.coalesce(func.max(self.events.c.event_seq),0)).where(
            self.events.c.scope_key==scope.key,self.events.c.source_id==source_id).scalar_subquery()
        with (self.engine.connect() if connection is None else nullcontext(connection)) as connection:
            row=connection.execute(select(self.scopes.c.version,highest).where(
                self.scopes.c.scope_key==scope.key)).one_or_none()
        # 用户原句占序号0，派生事实从1开始；不存在时不初始化或重新激活epoch。
        return (0,1) if row is None else (row[0],row[1]+1)

    def load_snapshot(self,scope,version=None):
        """读取精确工作版本；未知版本拒绝，空会话返回版本 0，不拼入未来事件。"""
        scope=ConversationScope.model_validate(scope)
        with self.engine.connect() as connection:
            current=connection.execute(select(self.scopes).where(self.scopes.c.scope_key==scope.key)).mappings().one_or_none()
            if current is None:
                if version not in (None,0):
                    raise ValueError("会话版本不存在")
                return ContextSnapshot(scope=scope)
            wanted=current["version"] if version is None else version
            if wanted==0:
                return ContextSnapshot(scope=scope,active=current["active"])
            payload=connection.execute(select(self.snapshots.c.snapshot).where(self.snapshots.c.scope_key==scope.key,
                self.snapshots.c.version==wanted)).scalar_one_or_none()
            if payload is None:
                raise ValueError("会话版本不存在或已按策略清理")
            snapshot=ContextSnapshot.model_validate(copy.deepcopy(payload))
            return snapshot.model_copy(update={"active":current["active"]})

    def rebuild_snapshot(self,scope):
        """从原始受控事件复算用于一致性核对，不推进工作版本或覆盖已验收快照。"""
        current=self.load_snapshot(scope)
        with self.engine.connect() as connection:
            events=connection.execute(select(self.events.c.event).where(self.events.c.scope_key==scope.key,
                self.events.c.accepted_version<=current.version)).scalars().all()
            rebuilt=self._with_summaries(connection,self._project(scope,current.version,[ConversationEvent.model_validate(row) for row in events]))
        return rebuilt.model_copy(update={"active":current.active})

    def _with_summaries(self,connection,snapshot,*,segments=None):
        """重放当前版本可见不可变段；可接收同事务合并读取的原段，仍重新校验范围与来源哈希。

        未提供segments时保留原查询，用于摘要提交及独立重建；空列表表示已实际查明没有段，
        不能重复查询。追加后的迟到事件仍会使旧段失效，不把缓存边界当成有效摘要证据。
        """
        from conversation.summary import closed_source
        if segments is None:
            segments=connection.execute(select(self.summary_segments.c.segment).where(self.summary_segments.c.scope_key==snapshot.scope.key)).scalars().all()
        visible=[]
        for row in segments:
            if row.get('committed_version',0)>snapshot.version:continue
            try:source=closed_source(snapshot,row['from_seq'],row['through_seq'],row['policy_version'])
            except ValueError:continue
            # 迟到原始事件使旧片段不再覆盖该范围；不可变旧段保留供旧版本核查。
            if source['source_hash']==row['source_hash']:visible.append(copy.deepcopy(row))
        visible.sort(key=lambda row:(row['from_seq'],-row['committed_version']))
        through=0;contiguous=[]
        for segment in visible:
            if segment['from_seq']<=through:continue
            if segment['from_seq']!=through+1:break
            contiguous.append(segment);through=segment['through_seq']
        return snapshot.model_copy(update=dict(summaries=tuple(contiguous),summary_through_seq=through))

    def summary_scope(self,key):
        """从内部任务范围键还原可信身份；该接口不接受客户端引用或扩大数据归属。"""
        with self.engine.connect() as db:
            row=db.execute(select(self.scopes).where(self.scopes.c.scope_key==key)).mappings().one()
        return ConversationScope(user_id=row['user_id'],session_id=row['session_id'],epoch=row['epoch'])

    def enqueue_summary(self,scope,from_seq,through_seq,policy_version):
        """锁定范围后幂等登记连续闭合原始范围；不持锁生成摘要，不重置失败次数。"""
        from conversation.summary import closed_source
        scope=ConversationScope.model_validate(scope)
        with self.engine.begin() as db:
            current=db.execute(select(self.scopes).where(self.scopes.c.scope_key==scope.key).with_for_update()).mappings().one_or_none()
            if current is None or not current['active']:raise ValueError('摘要范围已失活或不存在')
            payload=db.execute(select(self.snapshots.c.snapshot).where(self.snapshots.c.scope_key==scope.key,self.snapshots.c.version==current['version'])).scalar_one()
            snapshot=ContextSnapshot.model_validate(payload)
            source=closed_source(snapshot,from_seq,through_seq,policy_version)
            identity=hashlib.sha256(canonical([scope.key,from_seq,through_seq,source['source_hash'],policy_version]).encode()).hexdigest()
            previous=db.execute(select(self.summary_jobs).where(self.summary_jobs.c.job_id==identity)).mappings().one_or_none()
            if previous is not None:return dict(previous)
            if from_seq!=snapshot.summary_through_seq+1:raise ValueError('摘要范围必须连续且不覆盖旧段')
            row=dict(job_id=identity,scope_key=scope.key,source_hash=source['source_hash'],from_seq=from_seq,
                through_seq=through_seq,expected_version=current['version'],policy_version=policy_version,status='pending',attempts=0,
                lease_owner=None,lease_until=None,error_code=None)
            db.execute(insert(self.summary_jobs).values(**row))
            return row

    def claim_summary(self,owner,*,scope=None,now=None,lease_seconds=60,max_attempts=3):
        """短事务跳过其他 worker 已锁任务；过期租约再次领取递增次数，三次后永久失败。"""
        if not isinstance(owner,str) or not owner or len(owner)>60:raise ValueError('摘要领取者无效')
        if type(max_attempts) is not int or not 1<=max_attempts<=3 or type(lease_seconds) is not int or lease_seconds<=0:raise ValueError('摘要租约/次数非法')
        clock=utc_naive(now)
        with self.engine.begin() as db:
            query=select(self.summary_jobs).where((self.summary_jobs.c.status=='pending')|
                ((self.summary_jobs.c.status=='running')&(self.summary_jobs.c.lease_until<=clock)))
            if scope is not None:query=query.where(self.summary_jobs.c.scope_key==ConversationScope.model_validate(scope).key)
            rows=db.execute(query.order_by(self.summary_jobs.c.job_id).with_for_update(skip_locked=True)).mappings().all()
            for row in rows:
                current=db.execute(select(self.scopes).where(self.scopes.c.scope_key==row['scope_key'])).mappings().one_or_none()
                if row['attempts']>=max_attempts or current is None or not current['active']:
                    db.execute(update(self.summary_jobs).where(self.summary_jobs.c.job_id==row['job_id']).values(status='failed',error_code='attempts_exhausted_or_inactive',lease_owner=None,lease_until=None));continue
                # 每次领取都用新随机令牌，防止同一进程名重用后旧回调越过新租约。
                claimed={**row,'status':'running','attempts':row['attempts']+1,'lease_owner':owner+':'+uuid.uuid4().hex,
                    'lease_until':clock+timedelta(seconds=lease_seconds),'error_code':None}
                db.execute(update(self.summary_jobs).where(self.summary_jobs.c.job_id==row['job_id']).values(**{key:claimed[key] for key in ('status','attempts','lease_owner','lease_until','error_code')}))
                return claimed
        return None

    def fail_summary(self,job_id,lease_owner,error_code,*,max_attempts=3):
        """只由当前租约标记失败；保存稳定错误码，有限重试刷新工作版本但不更改来源哈希。"""
        allowed={'stale_version','source_changed','epoch_inactive','invalid_summary','range_changed','lease_expired','context_too_large','model_or_worker_error'}
        if error_code not in allowed:error_code='model_or_worker_error'
        if type(max_attempts) is not int or not 1<=max_attempts<=3:raise ValueError('摘要次数非法')
        with self.engine.begin() as db:
            row=db.execute(select(self.summary_jobs).where(self.summary_jobs.c.job_id==job_id).with_for_update()).mappings().one_or_none()
            if row is None or row['status']!='running' or row['lease_owner']!=lease_owner:return False
            current=db.execute(select(self.scopes).where(self.scopes.c.scope_key==row['scope_key'])).mappings().one_or_none()
            retry=row['attempts']<max_attempts and current is not None and current['active'] and error_code not in {'source_changed','epoch_inactive','range_changed'}
            db.execute(update(self.summary_jobs).where(self.summary_jobs.c.job_id==job_id).values(status='pending' if retry else 'failed',
                error_code=error_code,lease_owner=None,lease_until=None,expected_version=current['version'] if retry else row['expected_version']))
            return True

    def commit_summary(self,job_id,lease_owner,response,*,now=None):
        """同一事务核对租约/epoch/来源/工作版本，并提交不可变段、边界与新版本快照。"""
        from conversation.summary import closed_source,validate_response
        clock=utc_naive(now)
        with self.engine.begin() as db:
            initial=db.execute(select(self.summary_jobs).where(self.summary_jobs.c.job_id==job_id)).mappings().one_or_none()
            if initial is None:return dict(status='rejected',reason='lease_expired')
            # 所有写路径先锁 scope 再锁任务，避免与事件追加/入队反向持锁造成死锁。
            current=db.execute(select(self.scopes).where(self.scopes.c.scope_key==initial['scope_key']).with_for_update()).mappings().one()
            job=db.execute(select(self.summary_jobs).where(self.summary_jobs.c.job_id==job_id).with_for_update()).mappings().one()
            if job['status']=='succeeded':
                return dict(status='duplicate',version=current['version'])
            if job['status']!='running' or job['lease_owner']!=lease_owner or job['lease_until']<=clock:return dict(status='rejected',reason='lease_expired')
            if not current['active']:return dict(status='rejected',reason='epoch_inactive')
            payload=db.execute(select(self.snapshots.c.snapshot).where(self.snapshots.c.scope_key==job['scope_key'],self.snapshots.c.version==current['version'])).scalar_one()
            snapshot=ContextSnapshot.model_validate(payload)
            try:source=closed_source(snapshot,job['from_seq'],job['through_seq'],job['policy_version'])
            except ValueError:return dict(status='rejected',reason='source_changed')
            if source['source_hash']!=job['source_hash']:return dict(status='rejected',reason='source_changed')
            if current['version']!=job['expected_version']:return dict(status='rejected',reason='stale_version')
            if snapshot.summary_through_seq+1!=job['from_seq']:return dict(status='rejected',reason='range_changed')
            try:segment=validate_response(response,source)
            except (ValueError,TypeError):return dict(status='rejected',reason='invalid_summary')
            version=current['version']+1;segment['committed_version']=version
            db.execute(insert(self.summary_segments).values(scope_key=job['scope_key'],job_id=job_id,segment=segment))
            next_snapshot=snapshot.model_copy(update=dict(version=version,summaries=snapshot.summaries+(segment,),summary_through_seq=job['through_seq']))
            db.execute(insert(self.snapshots).values(scope_key=job['scope_key'],version=version,snapshot=next_snapshot.model_dump(mode='json')))
            changed=db.execute(update(self.scopes).where(self.scopes.c.scope_key==job['scope_key'],self.scopes.c.version==current['version']).values(version=version))
            if changed.rowcount!=1:raise RuntimeError('摘要工作版本 CAS 失败')
            # 内容虽未改变，实体索引仍须标记同一工作版本，防止下游误判快照/索引分裂。
            db.execute(update(self.entities).where(self.entities.c.scope_key==job['scope_key']).values(version=version))
            db.execute(update(self.summary_jobs).where(self.summary_jobs.c.job_id==job_id).values(status='succeeded',error_code=None))
            return dict(status='committed',version=version)

    def cleanup(self,now=None,idle_hours=24,derived_days=30,synthetic_only=False):
        """仅清理显式合成环境的派生数据；保留待确认/写入不明事实，不访问业务检查点表。"""
        if synthetic_only is not True:
            raise ValueError("尚未授权真实用户留存清理，仅允许合成环境")
        if idle_hours<=0 or derived_days<=0:
            raise ValueError("保留期限必须为正数")
        clock=utc_naive(now);result=dict(deactivated=0,purged=0,protected=0)
        with self.engine.begin() as connection:
            scopes=connection.execute(select(self.scopes).where(self.scopes.c.updated_at<clock-timedelta(hours=idle_hours)).with_for_update()).mappings().all()
            for scope in scopes:
                key=scope["scope_key"]
                if scope["active"]:
                    connection.execute(update(self.scopes).where(self.scopes.c.scope_key==key).values(active=False))
                    result["deactivated"]+=1
                rows=connection.execute(select(self.events.c.event).where(self.events.c.scope_key==key)).scalars().all()
                # 按输入顺序取每个运行最后一个停点；旧等待已被终态覆盖时不会无限保留。
                latest={}
                for row in sorted(rows,key=lambda item:(item["turn_seq"],item["event_seq"])):
                    if row["kind"]=="pending":
                        latest[row["run_id"]]=row["body"]
                protected=any(body.get("inFlightWrite") or body.get("phase") in {"waiting_input","waiting_confirmation","waiting_context"}
                              for body in latest.values())
                if protected:
                    result["protected"]+=1
                    continue
                if scope["updated_at"]>=clock-timedelta(days=derived_days):
                    continue
                if not rows:
                    continue
                for table in (self.events,self.snapshots,self.entities,self.presentations,self.summary_jobs,self.summary_segments):
                    connection.execute(delete(table).where(table.c.scope_key==key))
                # 保留失活墓碑阻止迟到重建；业务 runs 与审计、交易完全不在写集内。
                result["purged"]+=1
        return result
