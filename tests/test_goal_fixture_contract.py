"""GR-00 目标恢复金标契约测试。

本模块只校验人工冻结的输入、答案、规模与摘要，不调用任何生产恢复判定器生成预期，
因此通过只代表验收输入已闭合，不能代表 AG04 业务功能已经实现。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import yaml

from intent.models import INTENT_NAMES


ROOT = Path(__file__).resolve().parents[1]
FIXTURE_ROOT = ROOT / "tests" / "fixtures" / "goal-recovery"
SPEC = ROOT / "docs" / "superpowers" / "specs" / "2026-10-15-ag04-goal-recovery-design.md"

# 意图、工具和分组均直接抄自冻结需求；不能从待测夹具或生产实现反推期望集合。
EXPECTED_INTENTS = {
    "greeting", "chitchat", "store_recommendation", "deal_recommendation", "store_info",
    "review_query", "group_buy_order", "coupon", "refund_after_sale", "complaint", "faq",
    "out_of_scope", "composite",
}
EXPECTED_TOOLS = {
    "search_stores", "get_store_detail", "list_deal_packages", "get_deal_detail",
    "search_reviews", "list_user_orders", "get_order_detail", "list_user_vouchers",
    "create_purchase_quote", "prepare_refund", "prepare_complaint", "create_group_buy_order",
    "pay_mock_order", "request_refund", "query_coupon", "query_faq", "submit_complaint",
}
EXPECTED_GROUPS = {"partial", "revision", "ambiguity", "capability"}
EXPECTED_STATUSES = {
    "satisfied", "recoverable", "waiting_input", "waiting_confirmation", "unknown_outcome",
    "unsupported", "blocked_dependency", "failed", "cancelled", "clarify",
}
EXPECTED_ACTIONS = {
    "preserve_and_resume", "replan_residual", "clarify_before_tool", "explain_capability_gap",
}


def _load_yaml(name: str) -> dict:
    """按 UTF-8 读取一个冻结 YAML；语法错误由 PyYAML 原样抛出并使验收失败。"""
    return yaml.safe_load((FIXTURE_ROOT / name).read_text(encoding="utf-8"))


def _sha256(path: Path) -> str:
    """计算原始字节摘要，确保换行或注释变化也会使旧证据失效。"""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_scenarios_and_intent_matrix_are_complete_and_independent() -> None:
    """36 个场景与十三类规则必须齐全，且只能引用既有 17 个业务工具。"""
    scenarios = _load_yaml("scenarios.yaml")["scenarios"]
    assert [row["id"] for row in scenarios] == [f"GR-S{index:02d}" for index in range(1, 37)]
    assert len({row["title"] for row in scenarios}) == 36
    assert all(row["expected"] in EXPECTED_STATUSES for row in scenarios)

    intents = _load_yaml("intent13_matrix.yaml")["intents"]
    assert set(intents) == EXPECTED_INTENTS == set(INTENT_NAMES)
    for intent, rule in intents.items():
        # 规则必须明确目标性质、满足证据、缺口动作和允许工具，防止后续实现自行补答案。
        assert set(rule) == {"business_goal", "satisfied_by", "missing_action", "tools"}, intent
        assert isinstance(rule["business_goal"], bool)
        assert isinstance(rule["satisfied_by"], str) and rule["satisfied_by"]
        assert isinstance(rule["missing_action"], str) and rule["missing_action"]
        assert set(rule["tools"]) <= EXPECTED_TOOLS


def test_quality_splits_have_fixed_denominators_and_no_leakage() -> None:
    """开发 40 条、留出 80 条按四组均分，查询文本不得跨切分泄漏。"""
    split_rows: dict[str, list[dict]] = {}
    for split, filename, total, per_group, prefix in (
        ("development", "quality_development.yaml", 40, 10, "D"),
        ("holdout", "quality_holdout.yaml", 80, 20, "H"),
    ):
        rows = _load_yaml(filename)["cases"]
        split_rows[split] = rows
        assert len(rows) == total
        assert [row["id"] for row in rows] == [f"{prefix}{index:03d}" for index in range(1, total + 1)]
        assert {row["group"] for row in rows} == EXPECTED_GROUPS
        assert all(sum(row["group"] == group for row in rows) == per_group for group in EXPECTED_GROUPS)
        assert len({row["query"] for row in rows}) == total
        for row in rows:
            # 每条金标必须显式写出状态、动作、工具、副作用和理由，不能只保留分类标签。
            assert set(row) == {
                "id", "group", "query", "expected_status", "expected_action", "expected_tools",
                "expected_business_delta", "rationale",
            }
            assert row["expected_status"] in EXPECTED_STATUSES
            assert row["expected_action"] in EXPECTED_ACTIONS
            assert set(row["expected_tools"]) <= EXPECTED_TOOLS
            assert set(row["expected_business_delta"]) == {"orders", "payments", "refunds", "complaints"}
            assert all(isinstance(value, int) and value >= 0 for value in row["expected_business_delta"].values())
            assert isinstance(row["rationale"], str) and row["rationale"]
            if row["group"] in {"ambiguity", "capability"}:
                assert row["expected_tools"] == []
                assert all(value == 0 for value in row["expected_business_delta"].values())
    assert not {row["query"] for row in split_rows["development"]}.intersection(
        row["query"] for row in split_rows["holdout"]
    )


def test_manifest_binds_spec_and_every_fixture_byte() -> None:
    """摘要同时绑定规格与四个输入文件，任何冻结后修改都必须显式生成新一轮版本。"""
    manifest = json.loads((FIXTURE_ROOT / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["scenarioCount"] == 36 and manifest["intentCount"] == 13
    assert manifest["developmentGroups"] == {group: 10 for group in EXPECTED_GROUPS}
    assert manifest["holdoutGroups"] == {group: 20 for group in EXPECTED_GROUPS}
    assert manifest["specSha256"] == _sha256(SPEC)
    for name in (
        "scenarios.yaml", "intent13_matrix.yaml", "quality_development.yaml", "quality_holdout.yaml"
    ):
        assert manifest["sha256"][name] == _sha256(FIXTURE_ROOT / name)
