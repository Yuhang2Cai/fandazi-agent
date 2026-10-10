"""上下文验收语料契约：防止漏标签、切分泄漏及缺失副作用预期导致假通过。

只检查人工冻结的验收输入是否完整，不从生产解析器反推预期答案。
"""

from pathlib import Path
import hashlib
import yaml
from intent.models import INTENT_NAMES


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "tests" / "fixtures" / "context-coreference"
LABELS = {"greeting", "chitchat", "store_recommendation", "deal_recommendation", "store_info",
          "review_query", "group_buy_order", "coupon", "refund_after_sale", "complaint", "faq",
          "out_of_scope", "composite"}


def test_frozen_scenarios_cover_thirteen_intents_without_split_leakage():
    """固定规模、来源与预期字段齐全，阻止空场景或同模板跨切分被当成留出评测。"""
    assert DATA.joinpath("manifest.yaml").is_file(), "CC-00 尚未冻结上下文验收数据"
    assert LABELS == set(INTENT_NAMES), "验收矩阵不能使用旧标签集"
    manifest = yaml.safe_load(DATA.joinpath("manifest.yaml").read_text(encoding="utf-8"))
    identities, families, all_rows = set(), set(), []
    for split, count in (("development", 80), ("calibration", 40), ("heldout", 120)):
        rows = yaml.safe_load(DATA.joinpath(split + ".yaml").read_text(encoding="utf-8"))["scenarios"]
        assert len(rows) == count
        # 摘要绑定原始字节，冻结后的留出答案不能随实现静默变化。
        assert manifest["files"][split]["sha256"] == hashlib.sha256(DATA.joinpath(split + ".yaml").read_bytes()).hexdigest()
        split_families = set()
        for row in rows:
            assert row["id"] not in identities
            identities.add(row["id"])
            split_families.add(row["template_family"])
            assert row["expected_intent"] in LABELS
            assert row["turns"] and row["turns"][-1]["role"] == "user"
            for binding in row["expected_bindings"]:
                assert binding["mention"] in row["turns"][-1]["content"]
                assert any(entity["resource_id"] == binding["resource_id"] for entity in row["evidence"]["entities"])
            assert not row["clarification"] or not row["expected_bindings"]
            for field in ("purpose", "objects", "constraints", "corrections", "pending", "clarification",
                          "allowed_tools", "forbidden_tools", "required_evidence", "expected_business_delta", "capability_gap"):
                assert field in row, (row["id"], field)
        assert not families.intersection(split_families), "会话模板跨切分泄漏"
        families.update(split_families)
        assert {row["expected_intent"] for row in rows} == LABELS
        if split != "calibration":
            assert all(sum(row["expected_intent"] == label for row in rows) >= 3 for label in LABELS)
        all_rows.extend(rows)
    assert len(all_rows) == 240 and manifest["total"] == 240
    assert all(row["synthetic"] is True for row in all_rows)


def test_tool_expectations_reference_only_the_existing_business_contract():
    """预期允许与禁止工具均来自真实白名单，且查询场景不能暗中允许准备或写入。"""
    assert DATA.joinpath("manifest.yaml").is_file(), "CC-00 尚未冻结上下文验收数据"
    tools = yaml.safe_load(ROOT.joinpath("config/contracts/agent-tools-v1.yaml").read_text(encoding="utf-8"))["tools"]
    names = {item["name"] for item in tools}
    mutating = {item["name"] for item in tools if item["risk"] != "READ_ONLY"}
    for split in ("development", "calibration", "heldout"):
        rows = yaml.safe_load(DATA.joinpath(split + ".yaml").read_text(encoding="utf-8"))["scenarios"]
        for row in rows:
            allowed, forbidden = set(row["allowed_tools"]), set(row["forbidden_tools"])
            assert allowed | forbidden <= names
            assert not allowed.intersection(forbidden)
            if row["purpose"] in {"query", "explain", "chat", "unsupported"}:
                assert not allowed.intersection(mutating), row["id"]
