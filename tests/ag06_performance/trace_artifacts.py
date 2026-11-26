"""AG06阶段证据汇总：保留原始文件摘要，仅输出安全计数和分位，不转发日志正文。"""
from pathlib import Path
import json
import math
from tests.ag05_evaluation.performance import quantile
from tests.ag06_performance.manifest import file_sha
from service.telemetry import STAGES

SPRING_STAGES=frozenset({"spring.task_source","spring.task_interpret","spring.source_history",
    "spring.agent_run","spring.history","spring.presentation","spring.complete"})
"""只接受Java观测器固定标签，普通日志不能借动态字段泄露用户原文。"""

def collect_trace_summary(output,*,spring_directories=()):
    """汇总一次命令的观测；包含前置/预热时明确标记，不冒充正式样本的纯调用数。"""
    output=Path(output)
    rows=[];invalid=0;files=[]
    for path in output.parent.glob(output.stem+"*trace-*.jsonl"):
        files.append({"name":path.name,"sha256":file_sha(path)})
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                value=json.loads(line)
                duration=value["duration_ms"]
                calls=value.get("counters",{}).get("model_calls",0)
                if value.get("stage") not in STAGES or type(calls) is not int or calls<0:
                    raise ValueError("非法阶段或模型计数")
                if type(duration) not in (int,float) or not math.isfinite(duration) or duration<0:
                    raise ValueError("非法阶段时长")
                # 只选取观测器协议字段；即使文件额外带正文，也不会传播到汇总。
                rows.append({"stage":value["stage"],"duration":duration,
                    "model_calls":calls,
                    "usage":value.get("usage")})
            except (ValueError,TypeError,KeyError,AttributeError):
                invalid+=1
    for directory in spring_directories:
        for path in Path(directory).glob("spring-*-stdout-private.log"):
            files.append({"name":path.name,"sha256":file_sha(path)})
            for line in path.read_text(encoding="utf-8",errors="replace").splitlines():
                if "AgentStageMetrics" not in line or "AG06_METRIC " not in line:
                    continue
                try:
                    value=json.loads(line.split("AG06_METRIC ",1)[1])
                    duration=value["durationMs"]
                    if value["stage"] not in SPRING_STAGES or type(duration) not in (int,float) or not math.isfinite(duration) or duration<0:
                        raise ValueError("非法Spring时长")
                    rows.append({"stage":value["stage"],"duration":duration,"model_calls":0,"usage":None})
                except (ValueError,TypeError,KeyError,AttributeError):
                    invalid+=1
    stages={}
    for row in rows:
        stages.setdefault(row["stage"],[]).append(row["duration"])
    return {"scope":"整个命令的服务调用，包含旅程前置和预热；原正式样本分类下界另保留",
        "model_invocations":sum(r["model_calls"] for r in rows),
        "model_wire_attempts":"unknown，SDK内部重试不冒充单次网络请求",
        "usage_observed_calls":sum(r["usage"] is not None for r in rows),
        "records":len(rows),"invalid_records":invalid,"files":files,
        "stage_metrics":{stage:{"count":len(values),"p50_ms":quantile(values,.5),
            "p95_ms":quantile(values,.95),"maximum_ms":max(values)} for stage,values in stages.items()}}
