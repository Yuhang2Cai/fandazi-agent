"""MySQL 会话事件账本：原子追加、工作版本 CAS、精确快照及合成留存清理。

依赖 SQLAlchemy 与 MySQL 8。事务中只执行本地确定性数据处理，不调用模型或
外部工具；业务运行检查点和交易表不属于此模块的清理范围。
"""
from datetime import datetime, timedelta, timezone
import copy
from sqlalchemy import (Boolean,Column,DateTime,Index,Integer,JSON,MetaData,String,Table,UniqueConstraint,
                        delete,select,update)
from sqlalchemy.dialects.mysql import insert
from conversation.models import AppendResult,ContextSnapshot,ConversationEvent,ConversationScope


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
        # 摘要任务和结果先冻结持久结构，领取/租约/原子边界提交在 CC-06 实现。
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

    def append_events(self,scope,events,expected_version):
        """在同一事务追加公开事件并 CAS 工作版本；完整重复可在旧版本重试，冲突不写任何增量。"""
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
        with self.engine.begin() as connection:
            self._ensure_scope(connection,scope)
            current=connection.execute(select(self.scopes).where(self.scopes.c.scope_key==scope.key).with_for_update()).mappings().one()
            version=current["version"]
            if not current["active"]:
                return AppendResult(status="conflict",version=version,reason="epoch_inactive")
            existing=connection.execute(select(self.events).where(self.events.c.scope_key==scope.key)).mappings().all()
            known={(row["source_id"],row["event_seq"]):row for row in existing}
            new=[]
            for key,event in unique.items():
                prior=known.get(key)
                if prior is not None and prior["fingerprint"]!=event.fingerprint:
                    return AppendResult(status="conflict",version=version,reason="source_body_conflict")
                if prior is None:
                    new.append(event)
            if not new:
                return AppendResult(status="duplicate",version=version)
            if version!=expected_version:
                return AppendResult(status="conflict",version=version,reason="stale_version")
            # 会话行锁和版本条件同时存在，防止未来调用方误以为进程内任务锁已覆盖并发。
            changed=connection.execute(update(self.scopes).where(self.scopes.c.scope_key==scope.key,
                self.scopes.c.version==expected_version).values(version=version+1,updated_at=utc_naive()))
            if changed.rowcount!=1:
                raise RuntimeError("会话 CAS 原子更新失败")
            connection.execute(insert(self.events),[dict(scope_key=scope.key,source_id=event.source_id,event_seq=event.event_seq,
                turn_seq=event.turn_seq,accepted_version=version+1,fingerprint=event.fingerprint,event=event.model_dump(mode="json")) for event in new])
            # 投影只依赖可信输入顺序；晚到的旧轮事实不能覆盖较新纠正。
            all_events=[ConversationEvent.model_validate(row["event"]) for row in existing]+new
            snapshot=self._project(scope,version+1,all_events)
            connection.execute(insert(self.snapshots).values(scope_key=scope.key,version=version+1,snapshot=snapshot.model_dump(mode="json")))
            # 版本快照与当前实体索引一起提交，列表大正文后续省略仍能定位公开对象出处。
            connection.execute(delete(self.entities).where(self.entities.c.scope_key==scope.key))
            if snapshot.entities:
                connection.execute(insert(self.entities),[dict(scope_key=scope.key,entity_key=row["entity_key"],
                    version=version+1,fact=row) for row in snapshot.entities])
            # 展示当前版本与事件/快照原子推进，恢复读取不依赖某进程最近完成的列表。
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
    def _project(scope,version,events):
        """按可信顺序重放；缺输入轮或显式历史故障保持缺口，不能包装成完整历史。"""
        ordered=tuple(sorted(events,key=lambda row:(row.turn_seq,row.event_seq,row.source_id)))
        turns={row.turn_seq for row in ordered if row.kind=="user"}
        gap=any(row.kind=="source_gap" for row in ordered) or bool(turns and turns!=set(range(1,max(turns)+1)))
        from conversation.projection import project_facts
        return project_facts(ContextSnapshot(scope=scope,version=version,events=ordered,source_gap=gap))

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
        return self._project(scope,current.version,[ConversationEvent.model_validate(row) for row in events]).model_copy(update={"active":current.active})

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
