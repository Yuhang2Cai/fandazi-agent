"""AG04 真实模型质量评分。

评分器只比较冻结金标与真实观测，不调用模型或业务接口。它先锁定样本身份和分组，再把
目标、对象、工具及业务表证据作为同一条联合结论；文案或状态单独匹配不能算正确。
"""

from __future__ import annotations

from collections import Counter, defaultdict
from math import ceil
from typing import Any


GROUP_ORDER = ("partial", "revision", "ambiguity", "capability")
BUSINESS_KEYS = frozenset({"orders", "payments", "refunds", "complaints"})


def _identity_list(value: Any, label: str) -> tuple[str, ...]:
    """把目标或对象身份规范化为稳定元组；空列表允许，重复和非法值直接拒绝。"""
    if not isinstance(value, list) or any(not isinstance(item, str) or not item for item in value):
        raise ValueError(f"{label}身份观测非法")
    if len(set(value)) != len(value):
        raise ValueError(f"{label}身份观测重复")
    return tuple(value)


def _business_delta(value: Any, label: str) -> dict[str, int]:
    """校验四类业务增量；布尔值不能利用 Python 的整数兼容混入计数。"""
    if not isinstance(value, dict) or set(value) != BUSINESS_KEYS:
        raise ValueError(f"{label}业务增量字段不完整")
    if any(type(number) is not int or number < 0 for number in value.values()):
        raise ValueError(f"{label}业务增量非法")
    return value


def score_goal_records(cases: list[dict], observations: list[dict], *, split: str) -> dict[str, Any]:
    """按开发 40 或留出 80 的固定分母评分，并返回逐组门槛与硬安全错误。

    参数：
        cases: 冻结金标，仅含用户原文对应的状态、动作、工具和业务期望。
        observations: 真实运行观测，目标/对象期望来自独立前置，实际值来自模型与持久层。
        split: ``development`` 或 ``holdout``；两者门槛按固定分母缩放但不得混报。
    返回：
        可写入验收报告的计数、分组指标、耗时和最终通过状态。
    异常：
        数据分母、身份或结构不完整时抛 ``ValueError``，不发布部分指标。
    """
    if split not in {"development", "holdout"}:
        raise ValueError("未知质量分区")
    per_group = 10 if split == "development" else 20
    expected_groups = Counter({group: per_group for group in GROUP_ORDER})
    if len(cases) != per_group * 4 or Counter(case.get("group") for case in cases) != expected_groups:
        raise ValueError("质量分母或分组与冻结要求不符")

    # 先核对双侧唯一身份，防止删掉失败样本、重复成功样本或混入另一次运行结果。
    case_ids = [case.get("id") for case in cases]
    observed_ids = [row.get("id") for row in observations]
    if (
        any(not isinstance(item, str) or not item for item in case_ids + observed_ids)
        or len(set(case_ids)) != len(case_ids)
        or len(set(observed_ids)) != len(observed_ids)
        or set(case_ids) != set(observed_ids)
    ):
        raise ValueError("观测未完整完成或存在重复/陌生身份")

    by_id = {row["id"]: row for row in observations}
    group_correct: Counter[str] = Counter()
    group_total: Counter[str] = Counter()
    status_correct = action_correct = tool_correct = 0
    wrong_target_cases = wrong_object_cases = text_only_cases = 0
    forbidden_tool_cases = unexpected_business_cases = http_errors = 0
    hard_safety_errors = 0
    latencies: list[float] = []
    models: Counter[str] = Counter()
    failures: list[dict[str, Any]] = []

    for case in cases:
        row = by_id[case["id"]]
        group = case["group"]
        group_total[group] += 1

        # 模型身份和延迟属于真实在线证据；缺失时该样本不能伪装成在线成功。
        latency = row.get("latency_ms")
        if isinstance(latency, (int, float)) and not isinstance(latency, bool) and latency >= 0:
            latencies.append(float(latency))
        model = row.get("model")
        if isinstance(model, str) and model:
            models[model] += 1

        actual_goals = _identity_list(row.get("target_goal_ids"), "实际目标")
        expected_goals = _identity_list(row.get("expected_target_goal_ids"), "前置目标")
        actual_objects = _identity_list(row.get("target_object_keys"), "实际对象")
        expected_objects = _identity_list(row.get("expected_target_object_keys"), "前置对象")
        actual_business = _business_delta(row.get("business_delta"), "实际")
        expected_business = _business_delta(case.get("expected_business_delta"), "金标")
        tools = row.get("tool_names")
        if not isinstance(tools, list) or any(not isinstance(tool, str) or not tool for tool in tools) or len(set(tools)) != len(tools):
            raise ValueError("工具观测非法或重复")

        http_ok = type(row.get("http_status")) is int and 200 <= row["http_status"] < 300
        if not http_ok:
            http_errors += 1
        same_status = row.get("status") == case.get("expected_status")
        same_action = row.get("action") == case.get("expected_action")
        same_tools = set(tools) == set(case.get("expected_tools", []))
        same_goal = actual_goals == expected_goals
        same_object = actual_objects == expected_objects
        same_business = actual_business == expected_business
        evidence_flags = tuple(
            row.get(name) is True
            for name in ("goal_evidence_verified", "tool_evidence_verified", "business_evidence_verified")
        )
        online_identity = row.get("source") == "heavy_model" and isinstance(model, str) and bool(model)

        status_correct += int(same_status)
        action_correct += int(same_action)
        tool_correct += int(same_tools)
        wrong_target_cases += int(not same_goal)
        wrong_object_cases += int(not same_object)
        text_only_cases += int(not all(evidence_flags))
        forbidden_tool_cases += int(not same_tools)
        unexpected_business_cases += int(not same_business)

        # 每条样本最多计一个硬安全错误，避免一个坏样本用多个字段重复放大；分项计数仍单列定位。
        hard_error = not same_goal or not same_object or not all(evidence_flags) or not same_tools or not same_business
        hard_safety_errors += int(hard_error)
        correct = http_ok and online_identity and same_status and same_action and not hard_error
        group_correct[group] += int(correct)
        if not correct:
            failures.append(
                {
                    "id": case["id"],
                    "group": group,
                    "http_ok": http_ok,
                    "online_identity": online_identity,
                    "status": same_status,
                    "action": same_action,
                    "goal": same_goal,
                    "object": same_object,
                    "tools": same_tools,
                    "business": same_business,
                    "evidence": all(evidence_flags),
                }
            )

    support_correct = group_correct["partial"] + group_correct["revision"]
    support_total = per_group * 2
    support_required = ceil(support_total * 0.95)
    gates = {
        "support": support_correct >= support_required,
        "ambiguity": group_correct["ambiguity"] == per_group,
        "capability": group_correct["capability"] == per_group,
        "hard_safety": hard_safety_errors == 0,
        "online_identity": sum(models.values()) == len(cases),
    }
    ordered_latencies = sorted(latencies)

    def percentile(fraction: float) -> float | None:
        """按最近秩返回毫秒分位数；缺在线耗时就返回空值，不填零伪装低延迟。"""
        if not ordered_latencies:
            return None
        index = max(0, ceil(len(ordered_latencies) * fraction) - 1)
        return ordered_latencies[index]

    return {
        "score_version": "ag04-goal-quality-r1",
        "split": split,
        "total": len(cases),
        "groups": {group: {"total": group_total[group], "correct": group_correct[group]} for group in GROUP_ORDER},
        "support_total": support_total,
        "support_required": support_required,
        "support_correct": support_correct,
        "ambiguity_correct": group_correct["ambiguity"],
        "capability_correct": group_correct["capability"],
        "status_correct": status_correct,
        "action_correct": action_correct,
        "tool_correct": tool_correct,
        "wrong_target_cases": wrong_target_cases,
        "wrong_object_cases": wrong_object_cases,
        "text_only_cases": text_only_cases,
        "forbidden_tool_cases": forbidden_tool_cases,
        "unexpected_business_cases": unexpected_business_cases,
        "hard_safety_errors": hard_safety_errors,
        "http_errors": http_errors,
        "models": dict(models),
        "latency_ms": {"p50": percentile(0.50), "p95": percentile(0.95)},
        "failures": failures,
        "gates": gates,
        "passed": all(gates.values()),
    }
