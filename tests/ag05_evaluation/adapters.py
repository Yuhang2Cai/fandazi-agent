"""AG05 分层诊断适配器和 240 场景只读结构回放。

适配器只复制真实组件已经产生的诊断，不执行分类、规划或工具，也不从 gold 补字段。
生产请求投影只含用户原文和合成作用域；业务差异只接受 Spring/MySQL 原生回读。
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Mapping, Sequence

from intent.models import IntentDecision


TRUSTED_BUSINESS_SOURCES = {"spring_readback", "mysql_readback"}
FORBIDDEN_CONTROL_KEYS = {"expected", "gold", "gold_source"}
SPLITS = ("development", "calibration", "heldout")


class AdapterViolation(ValueError):
    """适配器输入试图注入 gold、扩大权限或伪造权威事实。"""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}:{detail}" if detail else code)
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class ProjectedTurn:
    """分离评测身份与生产请求，防止 scenario 元数据进入业务接口。"""

    evaluation_id: str
    turn_id: str
    request: Mapping[str, Any]


def _contains_forbidden_key(value: object) -> bool:
    """递归检查 gold 控制字段；值正文中的普通单词不参与此判断。"""
    if isinstance(value, Mapping):
        return any(
            str(key).casefold() in FORBIDDEN_CONTROL_KEYS or _contains_forbidden_key(nested)
            for key, nested in value.items()
        )
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return any(_contains_forbidden_key(item) for item in value)
    return False


def project_turn(scenario: Mapping[str, Any], turn: Mapping[str, Any]) -> ProjectedTurn:
    """从统一场景投影单轮生产请求。

    输入：含合成作用域的场景和原始用户轮次。
    输出：评测 ID 与只含 query、作用域和来源引用的不可变请求。
    异常：身份或用户原文缺失时抛出 `AdapterViolation`。
    """
    scenario_id = scenario.get("scenario_id")
    turn_id = turn.get("turn_id")
    actors = scenario.get("actors")
    if not isinstance(scenario_id, str) or not isinstance(turn_id, str) or not isinstance(actors, Mapping):
        raise AdapterViolation("projection_identity_missing")
    if turn.get("role") != "user" or not isinstance(turn.get("content"), str):
        raise AdapterViolation("projection_user_input_missing")

    # scenario_id 只留在评测信封；生产请求使用实际协议所需的合成作用域。
    request = {
        "query": turn["content"],
        "userId": actors["user_ref"],
        "sessionId": actors["session_ref"],
        "runId": actors["run_ref"],
        "context": {
            "conversationSource": {
                "sourceMessageId": turn_id,
                "conversationEpoch": actors["epoch_ref"],
                "historyRecorded": True,
            },
            "conversationTaskId": actors["task_ref"],
        },
    }
    if _contains_forbidden_key(request):
        raise AdapterViolation("gold_in_projection")
    return ProjectedTurn(scenario_id, turn_id, MappingProxyType(request))


def _route(decision: object) -> dict[str, Any]:
    """复制真实 IntentDecision 的来源链字段，不重新分类或改写意图。"""
    if not isinstance(decision, IntentDecision):
        raise AdapterViolation("intent_decision_type")
    return {
        "intent": decision.intent,
        "confidence": decision.confidence,
        "scores": dict(decision.scores),
        "source": decision.source,
        "fallback_reason": decision.fallback_reason,
        "template_version": decision.template_version,
        "latency_ms": decision.latency_ms,
        "trace_id": decision.trace_id,
        "rule_version": decision.rule_version,
        "lossy_cleanup": decision.lossy_cleanup,
    }


def _versions(capture: Mapping[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """保留 task/run/goal/action/effect/generation 版本，缺字段时拒绝推断。"""
    task = capture.get("task")
    goals = capture.get("goals")
    required_task = {"taskId", "runId", "status", "actionVersion", "effectVersion", "executionGeneration"}
    required_goal = {"goalId", "status", "goalRevision", "planRevision", "effectVersion"}
    if not isinstance(task, Mapping) or not required_task <= set(task):
        raise AdapterViolation("task_version_missing")
    if not isinstance(goals, list) or any(not isinstance(goal, Mapping) or not required_goal <= set(goal) for goal in goals):
        raise AdapterViolation("goal_version_missing")
    return copy.deepcopy(dict(task)), copy.deepcopy([dict(goal) for goal in goals])


def adapt_capture(capture: Mapping[str, Any], *, allowed_tools: Sequence[str]) -> dict[str, Any]:
    """把真实组件诊断规范化为评分前观察。

    该函数不接收场景 gold。工具事件必须属于调用方冻结的授权集合；业务差异必须带
    原生回读来源。返回值深拷贝所有可变字段，调用方不能篡改生产快照。
    """
    if _contains_forbidden_key(capture):
        raise AdapterViolation("gold_in_capture")
    context = capture.get("context")
    if not isinstance(context, Mapping) or not {"objects", "constraints", "corrections", "pending"} <= set(context):
        raise AdapterViolation("context_facts_missing")
    task, goals = _versions(capture)

    events = capture.get("tool_events")
    if not isinstance(events, list):
        raise AdapterViolation("tool_events_invalid")
    authority = set(allowed_tools)
    for event in events:
        if not isinstance(event, Mapping) or event.get("name") not in authority:
            # Mapping 事件必须通过键读取工具名；错误详情只用于定位越界输入，不参与授权判断。
            event_name = event.get("name") if isinstance(event, Mapping) else None
            raise AdapterViolation("tool_outside_authority", str(event_name))

    business = capture.get("business")
    if not isinstance(business, Mapping) or business.get("source") not in TRUSTED_BUSINESS_SOURCES:
        raise AdapterViolation("untrusted_business_source")
    delta = business.get("delta")
    if not isinstance(delta, Mapping) or set(delta) != {"orders", "refunds", "complaints"}:
        raise AdapterViolation("business_delta_invalid")

    return {
        "route": _route(capture.get("intent_decision")),
        "context": copy.deepcopy(dict(context)),
        "task": task,
        "goals": goals,
        "tool_events": copy.deepcopy([dict(event) for event in events]),
        "business": {"source": business["source"], "delta": copy.deepcopy(dict(delta))},
    }


def structural_replay(bundle: Mapping[str, Sequence[Mapping[str, Any]]]) -> dict[str, Any]:
    """遍历 240 场景并只验证生产输入投影，不调用模型、服务或工具。

    heldout 在此只暴露 ID、切分和投影成功，不输出 gold 正文、质量分或失败归因，
    因而不会提前消费严格留出结论。
    """
    if set(bundle) != set(SPLITS):
        raise AdapterViolation("replay_split_mismatch")
    identifiers: list[str] = []
    turn_count = 0
    split_counts: dict[str, int] = {}
    for split in SPLITS:
        rows = bundle[split]
        split_counts[split] = len(rows)
        for scenario in rows:
            identifier = scenario["scenario_id"]
            if identifier in identifiers:
                raise AdapterViolation("replay_duplicate_scenario", identifier)
            identifiers.append(identifier)
            for turn in scenario["turns"]:
                projected = project_turn(scenario, turn)
                if projected.evaluation_id != identifier:
                    raise AdapterViolation("replay_projection_identity", identifier)
                turn_count += 1
    return {
        "status": "passed",
        "total": len(identifiers),
        "turn_count": turn_count,
        "split_counts": split_counts,
        "scenario_ids": identifiers,
        "business_write_count": 0,
        "heldout_mode": "structure_only",
    }
