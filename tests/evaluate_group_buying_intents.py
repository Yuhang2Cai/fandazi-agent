"""实际运行团购三层意图评测，区分语义留出集、规则命中和复杂度均衡子集。

本模块依赖生产编排器与合成 YAML，不替换模型，不执行业务工具。仅替换审计为
内存计数，避免评测污染 MySQL 业务/用户历史；结果只包含合成文本及观测指标。
网络异常不会伪造正确答案；保存逐条结果后可由独立验收重算全部指标。
"""

import argparse
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
import logging
import math
from pathlib import Path
import sys
import time

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from intent.local_rules import LocalRuleClassifier
from intent.models import INTENT_NAMES
from intent.template_loader import load_intent_template


class CountingAudit:
    """替换数据库写边界，只统计实际调用，分类模型和策略仍用生产实现。"""

    def __init__(self):
        """建立本次进程专用计数，不保存密钥、身份或模型原始响应。"""
        self.count = 0

    def record(self, decision, query, metadata):
        """仅记完成次数；评测合成输入不写入生产审计表。"""
        self.count += 1


def load_cases(path: Path) -> list[dict]:
    """校验标签均衡与复杂度均衡，返回确定顺序的独立样例列表。"""
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    # 历史 12 类数据集保留原分组；新版 composite 由复杂度子集承载，不改写旧标注。
    legacy_intents = set(INTENT_NAMES) - {"composite"}
    if set(payload["intent_cases"]) != legacy_intents:
        raise ValueError("意图评测必须覆盖 12 类")
    cases = []
    for intent, queries in payload["intent_cases"].items():
        if len(queries) != 10:
            raise ValueError(f"{intent} 必须为 10 条")
        cases.extend({"id": f"intent-{intent}-{index:02d}", "group": "intent", "query": query,
                      "expected_intent": intent, "expected_composite": False}
                     for index, query in enumerate(queries, 1))
    # 多目标没有唯一正确主标签；单独评分复杂度，不随意指定一个意图以制造准确率。
    for composite, key in ((False, "simple_cases"), (True, "composite_cases")):
        if len(payload[key]) != 24:
            raise ValueError("复杂度子集必须各 24 条")
        cases.extend({"id": f"{key}-{index:02d}", "group": "complexity", "query": query,
                      "expected_intent": None, "expected_composite": composite}
                     for index, query in enumerate(payload[key], 1))
    if len({case["id"] for case in cases}) != len(cases):
        raise ValueError("评测标识重复")
    return cases


def percentile(values: list[float], quantile: float) -> float:
    """使用最近秩计算实际延迟分位数，空子集返回零而非声称已测量。"""
    return sorted(values)[max(0, math.ceil(len(values) * quantile) - 1)] if values else 0.0


def metrics(rows: list[dict]) -> dict:
    """重算逐条观测结果，保留分组、各层调用率和正确/错误置信度。"""
    total = len(rows)
    sources = Counter(row["source"] for row in rows)
    labelled = [row for row in rows if row["expected_intent"] is not None]
    heldout = [row for row in labelled if not row["initial_local_hit"]]
    complexity = [row for row in rows if row["group"] == "complexity"]
    correct = [row for row in labelled if row["predicted_intent"] == row["expected_intent"]]
    wrong = [row for row in labelled if row not in correct]
    count_sources = {"local": total, "decision": total - sources["local_rule"],
                     "heavy": sources["router_fallback"] + sources["fallback"]}
    return {
        "count": total, "intent_count": len(labelled), "intent_correct": len(correct),
        "intent_accuracy": len(correct) / len(labelled) if labelled else None,
        "heldout_count": len(heldout),
        "heldout_accuracy": sum(row["predicted_intent"] == row["expected_intent"] for row in heldout) / len(heldout) if heldout else None,
        "per_intent": {label: {"support": sum(row["expected_intent"] == label for row in labelled),
                               "correct": sum(row["expected_intent"] == label for row in correct)} for label in INTENT_NAMES if label != "composite"},
        "complexity_count": len(complexity),
        "complexity_correct": sum(row["is_composite"] == row["expected_composite"] for row in complexity),
        "complexity_accuracy": sum(row["is_composite"] == row["expected_composite"] for row in complexity) / len(complexity) if complexity else None,
        "sources": dict(sources), "layer_call_count": count_sources,
        "layer_call_rate": {key: value / total for key, value in count_sources.items()} if total else {},
        "correct_mean_confidence": sum(row["confidence"] for row in correct) / len(correct) if correct else None,
        "incorrect_mean_confidence": sum(row["confidence"] for row in wrong) / len(wrong) if wrong else None,
        "p50_latency_ms": percentile([row["latency_ms"] for row in rows], .50),
        "p95_latency_ms": percentile([row["latency_ms"] for row in rows], .95),
    }


def run(cases: list[dict], output: Path) -> dict:
    """实际按序调用生产三层分类器，逐条落盘，意外中断保留已测数据。"""
    from node.base_node.intentRouterNode import _build_orchestrator
    from intent.decision_model_adapter import build_decision_state
    audit = CountingAudit()
    classifier = _build_orchestrator(audit_repository=audit)
    local = LocalRuleClassifier()
    template = load_intent_template(ROOT / "config/intent_templates.yaml")
    report = {"measurement_status": "running_online", "started_at": datetime.now(timezone.utc).isoformat(),
              "template_version": template.version, "rule_version": local.rule_version if hasattr(local, "rule_version") else "group-buying-local-exact-v3",
              "thresholds": asdict(template.thresholds), "rows": [],
              "hashes": {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest() for path in (
                  ROOT / "config/intent_templates.yaml", ROOT / "config/local_exact_intents.yaml",
                  ROOT / "tests/data/group_buying_intent_evaluation.yaml")},
              "state_sha256": hashlib.sha256(build_decision_state("固定校验输入").encode()).hexdigest(),
              "audit_mode": "in_memory_count_only", "network_concurrency": 1}
    output.parent.mkdir(parents=True, exist_ok=True)
    for case in cases:
        # 本地是否命中仅用于标记留出子集；真正结果依然由完整生产编排器产生。
        initial_hit = local.classify(case["query"]) is not None
        started = time.perf_counter()
        decision = classifier.decide(case["query"])
        report["rows"].append({**case, "initial_local_hit": initial_hit, "predicted_intent": decision.intent,
                               "is_composite": decision.intent == "composite", "source": decision.source,
                               "confidence": decision.confidence, "complexity_confidence": decision.scores.get("composite"),
                               "fallback_reason": decision.fallback_reason,
                               "latency_ms": round((time.perf_counter() - started) * 1000, 3)})
        report["metrics"] = metrics(report["rows"])
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"已测 {len(report['rows'])}/{len(cases)}", flush=True)
    # 仅全部实际完成才标记完成；不会把仅导入或模拟响应当成在线测量。
    report["measurement_status"] = "completed_online"
    report["audit_count"] = audit.count
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> None:
    """读取合成数据并运行在线测量，关闭网络库详细日志防止秘密进入公共输出。"""
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "tests/results/task9-group-buying-online.json")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    cases = load_cases(ROOT / "tests/data/group_buying_intent_evaluation.yaml")
    result = run(cases[:args.limit] if args.limit else cases, args.output)
    print(json.dumps(result["metrics"], ensure_ascii=False))


if __name__ == "__main__":
    main()
