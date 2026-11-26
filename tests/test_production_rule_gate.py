"""生产审核门槛测试：缺审批、规则变更、版本不一致时均不能本地终结。"""
import hashlib
import json
from pathlib import Path
from intent.production_rule_gate import ProductionRuleGate
from intent.local_rules import LocalRuleClassifier

ROOT = Path(__file__).resolve().parents[1]


def test_production_default_shadow():
    """即便确定问候命中千级配置，默认也必须交模型；保留影子候选便于统计。"""
    gate = ProductionRuleGate(LocalRuleClassifier(), ROOT / "config/local_exact_intents.yaml")
    assert gate.classify("你好") is None
    assert gate.shadow_intent == "greeting"
    assert gate.last_failure_reason == "human_approval_required"


def test_approval_binds_exact_file_and_normalization(tmp_path):
    """测试专用审批仅在临时目录，实际文件字节变化后批准立即失效。"""
    source = ROOT / "config/local_exact_intents.yaml"
    path = tmp_path / "approval.json"
    approval = {"schemaVersion": "1", "reviewedBy": "测试审核者", "reviewedAt": "2026-10-03",
                "ruleSha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                "normalizationVersion": "local-exact-normalization-v1", "decision": "approved"}
    path.write_text(json.dumps(approval), encoding="utf-8")
    gate = ProductionRuleGate(LocalRuleClassifier(), source, path)
    assert gate.classify("你好").intent == "greeting"
    approval["ruleSha256"] = "0" * 64
    path.write_text(json.dumps(approval), encoding="utf-8")
    rejected = ProductionRuleGate(LocalRuleClassifier(), source, path)
    assert rejected.classify("你好") is None
