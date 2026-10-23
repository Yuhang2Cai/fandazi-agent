"""公开 NDJSON 构造：事件身份取自可信请求，序号在本轮 traceId 中严格递增。"""


# 阶段观测只记录时长及安全计数，不改变请求、返回、权限或异常传播。
from service.telemetry import observed
import json
import uuid


def make_event(request,contracts,sequence,kind,payload,status='running',plan_id=None):
    """按可信请求构造唯一事件；任务协议补全taskContext，先验证再进入持久完成回执。"""
    event=dict(schemaVersion=request.schema_version,eventId=str(uuid.uuid4()),eventType=kind,runId=request.run_id,traceId=request.trace_id,sequence=sequence,status=status,payload=payload)
    if plan_id is not None:event['planId']=plan_id
    if request.schema_version in {'2.2','2.3'}:
        fence=request.context['taskAdmission']['fence'];event['taskContext']={key:fence[key] for key in ('conversationTaskId','turnId','taskVersion','focusVersion','executionGeneration')}
    contracts.event(event);return event


class EventStream:
    """对所有工作流使用同一事件格式和发送前契约检查。"""

    def __init__(self, request, contracts, queue):
        """绑定当前身份和异步队列，不允许模型修改 runId、traceId 或 eventId。"""
        self.request, self.contracts, self.queue = request, contracts, queue
        self.sequence = 0

    @observed("stream.enqueue")
    async def emit(self, kind, payload, status="running", plan_id=None,task_event=None):
        """验证后发送一行事件；确认凭证只能留在私有状态，不能出现在公开载荷。"""
        # 事件版本来自已验证的内部请求，卡片和工具仍使用各自独立的 1.1 契约。
        event=task_event if task_event is not None else make_event(self.request,self.contracts,self.sequence,kind,payload,status,plan_id)
        # 补交成功后发送原事件身份，不能重建eventId造成事件去重失效。
        if event['runId']!=self.request.run_id or event['traceId']!=self.request.trace_id or event['sequence']!=self.sequence:raise ValueError('公开事件身份或顺序无效')
        if task_event is not None:self.contracts.event(event)
        self.sequence += 1
        # MySQL JSON可能重排对象键；持久任务协议固定顺序保证同一事件回放字节稳定，旧版原序列化保持。
        await self.queue.put((json.dumps(event, ensure_ascii=False, allow_nan=False,sort_keys=self.request.schema_version in {'2.2','2.3'}) + "\n").encode("utf-8"))
