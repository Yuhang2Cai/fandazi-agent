"""AG06 计时口径：产品响应与证据整理分离，跨进程时钟分组处理。"""
from __future__ import annotations
import math

def _timestamp(value):
    """拒绝布尔、负数、无穷和缺失时间，不把非法观测转换成成功零值。"""
    if type(value) not in (int,float) or not math.isfinite(value) or value<0:
        raise ValueError("时间读数必须为有限非负数")
    return value

class ContentTimeline:
    """保存同一客户端单调时钟上的产品事件，只使用各事件首次到达。"""

    def __init__(self,started_ns):
        """绑定旅程实际发请求的起点；前置数据建立和线程工位等待不进入。"""
        self.started_ns=_timestamp(started_ns)
        self.events={}

    def mark(self,kind,timestamp_ns):
        """登记固定事件；HTTP完成用于原正式门槛，SSE内容仅作为独立指标。"""
        if kind not in {"first_event","effective_content","http_completed","evidence_completed","terminal"}:
            raise ValueError("未知计时事件")
        timestamp_ns=_timestamp(timestamp_ns)
        if timestamp_ns<self.started_ns:
            raise ValueError("事件早于实际请求起点")
        self.events.setdefault(kind,timestamp_ns)

    def result(self):
        """返回安全耗时与完整性；未收到产品响应时保持None而非补零。"""
        def elapsed(kind):
            """按共同起点计算已观察事件，不使用其他事件替补缺失。"""
            value=self.events.get(kind)
            return None if value is None else (value-self.started_ns)/1_000_000
        first=elapsed("http_completed")
        terminal=elapsed("terminal")
        return {"first_event_ms":elapsed("first_event"),"sse_content_ms":elapsed("effective_content"),
                "first_content_ms":first,"terminal_ms":terminal,
                "complete":first is not None and terminal is not None and first<=terminal}

def summarize_spans(rows):
    """按进程合并重叠区间，返回包络墙钟与并集占用，避免直接累加并行耗时。"""
    groups={}
    for row in rows:
        start=_timestamp(row["start_ns"])
        end=_timestamp(row["end_ns"])
        if end<start:
            raise ValueError("阶段结束早于开始")
        groups.setdefault(str(row["process_id"]),[]).append((start,end))
    result={}
    for process,intervals in groups.items():
        intervals.sort()
        begin,end=intervals[0]
        first=begin
        busy=0
        # 仅同进程单调时钟可比较；区间重叠计一次，占用外的空隙只计入墙钟。
        for next_begin,next_end in intervals[1:]:
            if next_begin<=end:
                end=max(end,next_end)
            else:
                busy+=end-begin
                begin,end=next_begin,next_end
        busy+=end-begin
        result[process]={"wall_ms":(end-first)/1_000_000,"busy_ms":busy/1_000_000}
    return result
