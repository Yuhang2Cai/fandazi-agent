"""短期任务持久化：独立 Agent MySQL 保存暂停槽位和内部凭证，公开事件不含这些私有字段。"""


# 阶段观测只记录时长及安全计数，不改变请求、返回、权限或异常传播。
from service.telemetry import observed
from service.checkpoints import OwnedCheckpoint,freeze_checkpoint
import copy
from contextlib import nullcontext
from datetime import datetime, timezone

from sqlalchemy import JSON, Column, DateTime, MetaData, String, Table, select


class MySqlRunStore:
    """只接受 MySQL 引擎，生产不使用内存、SQLite 或旧外卖工作流文件作隐式降级。"""

    def __init__(self, engine):
        """创建本服务拥有的任务表；MySQL 不可用时启动失败，避免丢失确认恢复状态。"""
        if engine.dialect.name != "mysql":
            raise ValueError("生产任务状态必须使用 MySQL")
        self.engine = engine
        metadata = MetaData()
        self.runs = Table("agent_service_runs", metadata,
                          Column("run_id", String(100), primary_key=True),
                          Column("user_id", String(100), nullable=False),
                          Column("session_id", String(100), nullable=False),
                          Column("snapshot", JSON, nullable=False),
                          Column("updated_at", DateTime, nullable=False))
        metadata.create_all(engine)

    def load(self, run_id):
        """按任务取独立 JSON 快照；会话与用户归属由入口在流开始前复核。"""
        with self.engine.connect() as connection:
            value = connection.execute(select(self.runs.c.snapshot).where(self.runs.c.run_id == run_id)).scalar_one_or_none()
            return copy.deepcopy(value)

    def save(self, state, *, connection=None):
        """公开保存保留防御复制，调用者后续修改不能污染提交；事务和异常语义不变。"""
        return self.save_owned(freeze_checkpoint(state),connection=connection)

    @observed("snapshot.db")
    def save_owned(self, snapshot, *, connection=None):
        """保存恢复检查点；同引擎活动连接可与公开控制事实共用事务，异常交调用方整体回滚。

        输入必须是独占OwnedCheckpoint，只消费一次，不再复制。默认由本模块提交，
        明确传入活动事务才延迟提交；不接受跨库连接，也不改变完整JSON存储格式。
        """
        if not isinstance(snapshot,OwnedCheckpoint):raise TypeError('内部保存需要独占快照')
        if connection is not None and (connection.engine is not self.engine or not connection.in_transaction()):
            raise ValueError('运行检查点需要同引擎的活动事务')
        from sqlalchemy.dialects.mysql import insert
        # 交接后只有当前存储持有字典，JSON绑定/执行期间不会再被事件循环或旧凭证修改。
        state=snapshot.take_for_storage()
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        statement = insert(self.runs).values(run_id=state["runId"], user_id=state["userId"],
                                             session_id=state["sessionId"], snapshot=state, updated_at=now)
        statement = statement.on_duplicate_key_update(snapshot=statement.inserted.snapshot, updated_at=statement.inserted.updated_at)
        # 复用事务时不自行提交，确保取消检查点失败不会留下公开的取消成功记录。
        with (self.engine.begin() if connection is None else nullcontext(connection)) as connection:
            connection.execute(statement)
