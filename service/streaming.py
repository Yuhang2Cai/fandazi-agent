"""公开 NDJSON 构造：事件身份取自可信请求，序号在本轮 traceId 中严格递增。"""

import json
import uuid


class EventStream:
    """对所有工作流使用同一事件格式和发送前契约检查。"""

    def __init__(self, request, contracts, queue):
        """绑定当前身份和异步队列，不允许模型修改 runId、traceId 或 eventId。"""
        self.request, self.contracts, self.queue = request, contracts, queue
        self.sequence = 0

    async def emit(self, kind, payload, status="running", plan_id=None):
        """验证后发送一行事件；确认凭证只能留在私有状态，不能出现在公开载荷。"""
        # 事件版本来自已验证的内部请求，卡片和工具仍使用各自独立的 1.1 契约。
        event = dict(schemaVersion=self.request.schema_version, eventId=str(uuid.uuid4()), eventType=kind,
                     runId=self.request.run_id, traceId=self.request.trace_id, sequence=self.sequence,
                     status=status, payload=payload)
        if plan_id is not None:
            event["planId"] = plan_id
        self.contracts.event(event)
        self.sequence += 1
        await self.queue.put((json.dumps(event, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8"))
