"""计时与隐私金标：防止进度、证据整理或并行重复累计制造加速结论。"""
import importlib
import importlib.util
import math
import pytest

def module(name):
    """先用指定断言表达缺失能力，避免把导入错误误记成有效红测。"""
    assert importlib.util.find_spec(name) is not None, "缺少AG06安全测量边界"
    return importlib.import_module(name)

def test_content_uses_product_completion_and_excludes_evidence_work():
    """产品10毫秒完成，99毫秒证据整理不得混入正式首内容。"""
    value=module("tests.ag06_performance.measurement").ContentTimeline(started_ns=0)
    value.mark("first_event",1_000_000)
    value.mark("effective_content",4_000_000)
    value.mark("http_completed",10_000_000)
    value.mark("evidence_completed",99_000_000)
    value.mark("terminal",100_000_000)
    result=value.result()
    assert result["first_event_ms"]==1
    assert result["sse_content_ms"]==4
    assert result["first_content_ms"]==10
    assert result["terminal_ms"]==100

def test_no_product_content_is_missing_instead_of_zero_success():
    """只有进度或证据不是有效首内容，缺失必须保持不可评分。"""
    value=module("tests.ag06_performance.measurement").ContentTimeline(started_ns=0)
    value.mark("first_event",2_000_000)
    value.mark("terminal",20_000_000)
    assert value.result()["first_content_ms"] is None
    assert value.result()["complete"] is False

@pytest.mark.parametrize("timestamp",[-1,True,float("nan"),float("inf")])
def test_invalid_clock_reading_is_rejected(timestamp):
    """非法时钟不能转成零值而让慢请求通过。"""
    value=module("tests.ag06_performance.measurement").ContentTimeline(started_ns=0)
    with pytest.raises(ValueError):
        value.mark("http_completed",timestamp)

def test_parallel_spans_use_union_and_keep_process_clocks_separate():
    """两段重叠跨度墙钟15毫秒；另一个进程的时钟只独立汇总。"""
    api=module("tests.ag06_performance.measurement")
    result=api.summarize_spans([
        {"process_id":"a","start_ns":0,"end_ns":10_000_000},
        {"process_id":"a","start_ns":5_000_000,"end_ns":15_000_000},
        {"process_id":"b","start_ns":99_000_000,"end_ns":100_000_000}])
    assert result["a"]["wall_ms"]==15
    assert result["a"]["busy_ms"]==15
    assert result["b"]["wall_ms"]==1

def test_recorder_whitelists_payload_and_contains_sink_failure():
    """业务抛错仍原样上抛；记录器失败、用户原文与无效计数不得污染业务或证据。"""
    api=module("service.telemetry")
    records=[]
    recorder=api.Recorder(sink=records.append,clock=iter([0,2_000_000]).__next__)
    with recorder.span("tool.http",trace_key="敏感正文哨兵") as span:
        span.count("tool_calls",1)
        span.count("用户原文",42)
    assert len(records)==1
    assert records[0]["duration_ms"]==2
    assert records[0]["counters"]=={"tool_calls":1}
    assert "敏感正文哨兵" not in str(records)
    def broken(_record):
        """模拟遥测输出故障，不改变工具或意图处理结果。"""
        raise OSError("敏感日志错误哨兵")
    with api.Recorder(sink=broken).span("tool.http"):
        result=17
    assert result==17
    with pytest.raises(LookupError,match="业务失败"):
        with api.Recorder(sink=broken).span("tool.http"):
            raise LookupError("业务失败")

def test_nested_spans_have_parent_and_unknown_usage_stays_unknown():
    """嵌套观测可以追踪关键路径，供应商缺失usage不能制造零成本。"""
    api=module("service.telemetry")
    records=[]
    recorder=api.Recorder(sink=records.append)
    with recorder.span("run.total") as parent:
        with recorder.span("model.task") as child:
            child.model_usage(None)
    assert records[0]["parent_id"]==parent.span_id
    assert records[0]["usage"] is None
    assert records[0]["counters"]["model_calls"]==1

def test_invalid_telemetry_clock_cannot_suppress_business_failure():
    """结束时钟倒退只能丢弃遥测，不得吞掉原工具或事务异常。"""
    api=module("service.telemetry")
    records=[]
    recorder=api.Recorder(sink=records.append,clock=iter([10,1]).__next__)
    with pytest.raises(RuntimeError,match="业务失败"):
        with recorder.span("snapshot.db"):
            raise RuntimeError("业务失败")
    assert records==[]

def test_actual_model_boundary_counts_failure_once_without_request_body(monkeypatch):
    """观测应围绕实际模型调用，失败也计一次；请求正文和异常正文不落盘。"""
    import asyncio
    api=module("service.telemetry")
    assert hasattr(api,"traced_ainvoke"),"缺少实际异步模型调用观测"
    records=[]
    monkeypatch.setattr(api,"recorder",api.Recorder(sink=records.append))
    async def success(_prompt):
        """模拟模型边界响应；结果只返回给业务，观测只能提取usage数值。"""
        return {"usage":{"total_tokens":7},"content":"敏感模型返回哨兵"}
    async def failure(_prompt):
        """模型网络异常必须按原类型传播，不能重试以凑成功。"""
        raise ConnectionError("敏感模型异常哨兵")
    assert asyncio.run(api.traced_ainvoke("model.task",success,"敏感输入哨兵"))["content"]=="敏感模型返回哨兵"
    with pytest.raises(ConnectionError):
        asyncio.run(api.traced_ainvoke("model.task",failure,"敏感输入哨兵"))
    assert [row["counters"]["model_calls"] for row in records]==[1,1]
    assert records[0]["usage"]=={"total_tokens":7}
    assert records[1]["status"]=="error"
    assert "敏感" not in str(records)

def test_observed_async_boundary_preserves_result_and_correlates_children(monkeypatch):
    """外层业务返回和调用次数不变，子阶段继承同一摘要关联身份。"""
    import asyncio
    from types import SimpleNamespace
    api=module("service.telemetry")
    assert hasattr(api,"observed"),"缺少业务阶段的透明观测边界"
    records=[]
    monkeypatch.setattr(api,"recorder",api.Recorder(sink=records.append))
    @api.observed("run.total",trace_argument="request")
    async def execute(request):
        """返回原业务值，不把请求对象交给日志接收器。"""
        with api.recorder.span("snapshot.copy"):
            return 19
    assert asyncio.run(execute(SimpleNamespace(trace_id="本轮追踪"))) == 19
    assert records[0]["trace_key"]==records[1]["trace_key"]
    assert records[0]["parent_id"]==records[1]["span_id"]

def test_copy_boundary_keeps_snapshot_independent_without_logging_state(monkeypatch):
    """测量深拷贝时仍保持原复制行为，且不序列化私有检查点进入遥测。"""
    api=module("service.telemetry")
    assert hasattr(api,"trace_copy"),"缺少检查点复制观测"
    records=[]
    monkeypatch.setattr(api,"recorder",api.Recorder(sink=records.append))
    state={"slots":{"quantity":2},"private":"敏感检查点哨兵"}
    frozen=api.trace_copy(state)
    state["slots"]["quantity"]=9
    assert frozen["slots"]["quantity"]==2
    assert records[0]["counters"]["copies"]==1
    assert "敏感" not in str(records)

def test_vendor_usage_property_failure_does_not_change_model_result(monkeypatch):
    """模型已正常返回时，供应商usage属性异常只能变成未知，不能触发业务兜底。"""
    import asyncio
    api=module("service.telemetry");records=[]
    monkeypatch.setattr(api,"recorder",api.Recorder(sink=records.append))
    class Response:
        """模拟正文可用但统计扩展读取失败的SDK响应。"""
        @property
        def usage_metadata(self):
            """统计字段不是业务成功条件，故障应被观测边界隔离。"""
            raise RuntimeError("统计扩展失败")
    response=Response()
    async def invoke():
        """返回原对象，用对象身份验证观测没有重建或替换模型结果。"""
        return response
    assert asyncio.run(api.traced_ainvoke("model.task",invoke)) is response
    assert records[0]["usage"] is None
    assert records[0]["status"]=="ok"
