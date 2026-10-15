"""加载AG04目标恢复部署配置并拒绝不完整或被放宽的预算。"""

from __future__ import annotations

import os
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PATH = ROOT / "config" / "goal_recovery.yaml"
EXPECTED_KEYS = {
    "enabled", "read_retry_limit", "retry_delay_ms", "retry_after_max_ms",
    "automatic_recovery_deadline_ms", "residual_model_attempts", "residual_model_timeout_ms",
    "recovery_request_deadline_ms", "max_recovery_rounds_per_goal", "max_plan_nodes",
    "public_read_ttl_seconds", "owned_read_ttl_seconds",
}


def load_goal_settings(path: str | Path | None = None) -> dict:
    """读取固定r1配置；返回普通字典，非法版本、字段或数值立即阻止服务启动。"""
    source = Path(path or os.getenv("GOAL_RECOVERY_CONFIG") or DEFAULT_PATH)
    value = yaml.safe_load(source.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or value.get("version") != "ag04-r1":
        raise ValueError("目标恢复配置版本无效")
    settings = value.get("goal_recovery")
    if not isinstance(settings, dict) or set(settings) != EXPECTED_KEYS:
        raise ValueError("目标恢复配置字段不完整")
    if type(settings["enabled"]) is not bool:
        raise ValueError("目标恢复开关必须为明确布尔值")
    # r1预算全部是正整数；禁止以0、负值或布尔值绕过重试、超时和图规模限制。
    for key in EXPECTED_KEYS - {"enabled"}:
        if type(settings[key]) is not int or settings[key] <= 0:
            raise ValueError(f"目标恢复配置必须为正整数：{key}")
    if settings["read_retry_limit"] != 1 or settings["residual_model_attempts"] != 1:
        raise ValueError("r1自动重试和残余模型尝试次数不得放宽")
    if settings["max_plan_nodes"] != 8 or settings["max_recovery_rounds_per_goal"] != 3:
        raise ValueError("r1计划规模或恢复轮数与冻结规格不一致")
    return value
