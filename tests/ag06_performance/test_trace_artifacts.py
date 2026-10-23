"""阶段产物读取：跨进程只合并安全字段，未知usage保持未知，坏行不能静默消失。"""
import importlib
import importlib.util
import json

def test_summary_keeps_unknown_usage_and_invalid_record_count(tmp_path):
    """读取真实日志格式时只统计允许字段，避免把正文或非法读数带入共享报告。"""
    name="tests.ag06_performance.trace_artifacts"
    assert importlib.util.find_spec(name) is not None,"缺少安全阶段证据汇总"
    api=importlib.import_module(name)
    path=tmp_path/"sample-trace-1.jsonl"
    path.write_text(json.dumps({"process_id":"1","stage":"model.task","duration_ms":12,
        "counters":{"model_calls":1},"usage":None})+'\n{invalid\n',encoding="utf-8")
    result=api.collect_trace_summary(tmp_path/"sample.json")
    assert result["model_invocations"]==1
    assert result["usage_observed_calls"]==0
    assert result["invalid_records"]==1
    assert result["stage_metrics"]["model.task"]["p95_ms"]==12

def test_spring_json_is_parsed_without_exposing_log_text(tmp_path):
    """Spring只接受固定标记后的安全JSON，普通日志与正文不作为观测转发。"""
    name="tests.ag06_performance.trace_artifacts"
    assert importlib.util.find_spec(name) is not None,"缺少安全阶段证据汇总"
    api=importlib.import_module(name)
    spring=tmp_path/"spring";spring.mkdir()
    (spring/"spring-1-stdout-private.log").write_text('普通敏感日志哨兵\nINFO AgentStageMetrics AG06_METRIC '+json.dumps({
        "stage":"spring.history","durationMs":3.0,"status":"ok","traceKey":"a"*24,
        "processId":2,"startNs":1,"endNs":3_000_001})+'\n',encoding="utf-8")
    result=api.collect_trace_summary(tmp_path/"sample.json",spring_directories=[spring])
    assert result["stage_metrics"]["spring.history"]["p95_ms"]==3
    assert "敏感" not in str(result)
