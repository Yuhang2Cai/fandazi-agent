"""AG03任务上下文投影：在聚合和指代解析前按可信task—run绑定重放公开事件。

依赖原AG02事实投影；不读私有检查点、不复制准备凭证、不修改原账本。允许集合只能
由TaskStore完整scope绑定提供，客户端或模型的taskId/goal字符串不能扩大召回范围。
"""
from conversation.models import ContextSnapshot
from conversation.projection import project_facts
from conversation.tasks import TaskConflict


def project_task_snapshot(snapshot,run_id,run_ids):
    """返回同任务公开快照；先隔离原始事件再重建，避免同资源ID被外任务覆盖后泄漏。

    snapshot是同scope固定版本；run_id必须在服务端绑定集合。汇总摘要缺逐事实task
    归属，故不能复用全会话摘要；保留本任务原始事件交原预算器裁剪，超限仍明确澄清。
    """
    allowed=frozenset(run_ids)
    if not allowed or run_id not in allowed:raise TaskConflict('当前运行缺少可信任务归属')
    # 输入隔离先于聚合，纠正只能看本任务此前事实；同名goal和同资源ID均不会穿透边界。
    events=tuple(row for row in snapshot.events if row.run_id in allowed)
    base=ContextSnapshot(scope=snapshot.scope,version=snapshot.version,active=snapshot.active,events=events,
        recent_from_seq=snapshot.recent_from_seq,source_gap=snapshot.source_gap)
    result=project_facts(base)
    # 未完成事项只取当前在途run；历史推荐的终态run保留对象和条件，不恢复其旧确认。
    pending=tuple(row for row in result.pending if row.get('run_id')==run_id and
        row.get('status') not in {'succeeded','cancelled','failed'} and row.get('phase') not in {'succeeded','cancelled','failed','completed'})
    return result.model_copy(update={'pending':pending})
