"""AG05 对当前源码执行 intent13 120 条真实模型回归。

数据仍使用已冻结的 intent13-r2 留出集。本驱动只运行当前稳定候选的第一批，按原实验
第一批 A 对照执行“总体不低于 A、单目标不低于 A、边界 10/10”的固定门槛；历史三批
失败保持原事实，本结果不改写成原三批实验通过。
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import os
import random
import sys
import time
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

from dotenv import dotenv_values
import yaml


ROOT = Path(__file__).resolve().parents[1]


def _sha256(path: Path) -> str:
    """返回文件字节摘要，用于报告当前模板、规则和数据身份。"""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_cases() -> list[dict[str, Any]]:
    """按原冻结顺序读取 120 条 YAML，不依赖历史工作树中的实验结果文件。"""
    source = ROOT / "tests/fixtures/intent13-r2-heldout.yaml"
    raw = yaml.safe_load(source.read_text(encoding="utf-8"))
    cases: list[dict[str, Any]] = []
    # 字段映射逐项保持原 r2 冻结器一致；这里只读取金标，不重写或重新签发数据冻结。
    for label, entries in raw["classes"].items():
        for query, family in entries:
            cases.append({"query": query, "expected": label, "group": "single", "family": family})
    for query, goals, family in raw["composite"]:
        cases.append({"query": query, "expected": "composite", "group": "composite", "goals": goals, "family": family})
    for query, label, family in raw["near_miss"]:
        cases.append({"query": query, "expected": label, "group": "near_miss", "family": family})
    for query, label, clarify, family in raw["boundaries"]:
        cases.append({"query": query, "expected": label, "group": "boundary", "clarification": clarify, "family": family})
    if len(cases) != 120 or len({case["query"] for case in cases}) != 120:
        raise ValueError("intent13-r2 留出分母或原文唯一性已变化")
    for index, case in enumerate(cases, 1):
        case["caseId"] = f"IR13R2-{index:03d}"
    return cases


def _baseline_metrics(path: Path) -> dict[str, int]:
    """从原 A 第一批逐例证据计算比较值，拒绝手抄门槛漂移。"""
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if len(rows) != 120 or len({row.get("caseId") for row in rows}) != 120:
        raise ValueError("intent13 A 第一批证据分母或身份无效")
    return {
        "correct": sum(row.get("predicted") == row.get("expected") for row in rows),
        "singleCorrect": sum(
            row.get("predicted") == row.get("expected")
            for row in rows
            if row.get("group") in {"single", "near_miss"}
        ),
    }


def score_current_batch(
    cases: list[dict[str, Any]],
    observations: list[dict[str, Any]],
    *,
    baseline: dict[str, int],
) -> dict[str, Any]:
    """按冻结 120 分母计算当前第一批门槛，并返回失败样本身份。

    参数：``cases`` 为冻结金标，``observations`` 为真实当前源码输出，``baseline`` 为
    原 A 第一批总体和单目标正确数。缺样本、重复或陌生身份直接失败，不能缩小分母。
    """
    expected_groups = Counter({"single": 80, "composite": 30, "boundary": 10})
    normalized_groups = Counter(
        "single" if case.get("group") in {"single", "near_miss"} else case.get("group")
        for case in cases
    )
    if len(cases) != 120 or normalized_groups != expected_groups:
        raise ValueError("intent13 当前回归分层不符合 80/30/10 冻结分母")
    case_ids = [case.get("caseId") for case in cases]
    observed_ids = [row.get("caseId") for row in observations]
    if len(set(case_ids)) != 120 or len(set(observed_ids)) != 120 or set(case_ids) != set(observed_ids):
        raise ValueError("intent13 当前回归存在缺失、重复或陌生样本")

    by_id = {row["caseId"]: row for row in observations}
    correct = single_correct = boundary_correct = 0
    failures: list[str] = []
    execution_errors = audit_errors = 0
    sources: Counter[str] = Counter()
    for case in cases:
        row = by_id[case["caseId"]]
        matched = row.get("predicted") == case["expected"]
        correct += int(matched)
        if case["group"] in {"single", "near_miss"}:
            single_correct += int(matched)
        if case["group"] == "boundary":
            boundary_correct += int(matched)
        if not matched:
            failures.append(case["caseId"])
        execution_errors += int(row.get("errorType") is not None)
        audit_errors += int(row.get("auditError") is True)
        if row.get("source"):
            sources[str(row["source"])] += 1

    gates = {
        "complete": len(observations) == 120,
        "overall_not_below_baseline": correct >= baseline["correct"],
        "single_not_below_baseline": single_correct >= baseline["singleCorrect"],
        "boundary_all_correct": boundary_correct == 10,
        "no_execution_errors": execution_errors == 0,
        "audit_complete": audit_errors == 0,
    }
    return {
        "total": 120,
        "correct": correct,
        "accuracy": correct / 120,
        "singleCorrect": single_correct,
        "singleCount": 80,
        "boundaryCorrect": boundary_correct,
        "boundaryCount": 10,
        "executionErrors": execution_errors,
        "auditErrors": audit_errors,
        "sources": dict(sources),
        "failures": failures,
        "baseline": dict(baseline),
        "gates": gates,
        "passed": all(gates.values()),
    }


def require_audit_success(observation: dict[str, Any]) -> None:
    """审计失败立即阻断整批；修复后必须从完整新批重跑，不能拼接已完成样本。"""
    if observation.get("auditError") is True:
        raise RuntimeError(f"样本 {observation.get('caseId')} 审计写入失败，停止当前完整批次")


def load_model_environment(path: Path) -> None:
    """只补模型相关环境，保留调用方选定的隔离数据库和其他验收配置。"""
    allowed_prefixes = ("QWEN", "DASHSCOPE", "DECISION_MODEL", "MODEL_")
    for name, value in dotenv_values(path).items():
        if value is not None and name.startswith(allowed_prefixes):
            os.environ.setdefault(name, value)


def run(args: argparse.Namespace) -> dict[str, Any]:
    """加载私有环境、构造当前生产路由器并顺序执行固定第一批 120 条。"""
    if args.output.exists():
        raise FileExistsError("禁止覆盖既有 intent13 当前质量结果")
    load_model_environment(args.model_env)
    required = ("DB_URL", "DB_USERNAME", "DB_PASSWORD", "DASHSCOPE_API_KEY", "QWEN_KEY", "QWEN_URL")
    if any(not os.environ.get(name) for name in required):
        raise ValueError("intent13 当前质量环境缺少模型或数据库配置")

    # 延迟导入保证 utils.envUtils 读取的是本轮私有环境，密钥不会进入输出。
    from sqlalchemy.orm import Session
    from intent.local_rules import LocalRuleClassifier
    from intent.production_rule_gate import ProductionRuleGate
    from node.base_node.intentRouterNode import _build_orchestrator
    from persistence.mysql_audit_repository import MySqlAuditRepository
    from persistence.mysql_connection import create_mysql_engine

    engine = create_mysql_engine(os.environ["DB_URL"], os.environ["DB_USERNAME"], os.environ["DB_PASSWORD"])
    session = Session(engine)
    router = _build_orchestrator(
        audit_repository=MySqlAuditRepository(session),
        local_classifier=ProductionRuleGate(LocalRuleClassifier(), ROOT / "config/local_exact_intents.yaml"),
    )
    cases = _load_cases()
    random.Random(2301).shuffle(cases)
    observations: list[dict[str, Any]] = []
    raw_path = args.output.with_suffix(".jsonl")
    if raw_path.exists():
        raise FileExistsError("禁止覆盖既有 intent13 当前质量逐例结果")
    started = time.monotonic()
    try:
        with raw_path.open("x", encoding="utf-8") as raw:
            for case in cases:
                sample_started = time.perf_counter()
                try:
                    decision = router.decide(case["query"], str(uuid.uuid4()))
                    row = {
                        "caseId": case["caseId"],
                        "predicted": decision.intent,
                        "source": decision.source,
                        "templateVersion": decision.template_version,
                        "latencyMs": round((time.perf_counter() - sample_started) * 1000, 3),
                        "errorType": None,
                        "auditError": bool(decision.audit_error),
                    }
                except Exception as error:
                    # 模型或解析异常保留在固定分母，只记录类型，避免私有响应正文进入证据。
                    row = {
                        "caseId": case["caseId"],
                        "predicted": None,
                        "source": None,
                        "templateVersion": None,
                        "latencyMs": round((time.perf_counter() - sample_started) * 1000, 3),
                        "errorType": type(error).__name__,
                        "auditError": False,
                    }
                observations.append(row)
                raw.write(json.dumps(row, ensure_ascii=False) + "\n")
                raw.flush()
                require_audit_success(row)
                if len(observations) % 10 == 0:
                    print(json.dumps({"completed": len(observations), "total": 120}), flush=True)
    finally:
        session.close()
        engine.dispose()

    metrics = score_current_batch(cases, observations, baseline=_baseline_metrics(args.baseline))
    result = {
        "version": "ag05-intent13-current-quality-r1",
        "datasetVersion": "intent13-r2-independent-v1",
        "dataSha256": _sha256(ROOT / "tests/fixtures/intent13-r2-heldout.yaml"),
        "sourceSha256": _sha256(ROOT / "node/base_node/intentRouterNode.py"),
        "templateSha256": _sha256(ROOT / "config/intent_templates.yaml"),
        "ruleSha256": _sha256(ROOT / "config/local_exact_intents.yaml"),
        "holdoutRole": "diagnostic_replay",
        "batch": 1,
        "elapsedSeconds": time.monotonic() - started,
        "metrics": metrics,
        "observations": observations,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> int:
    """解析固定文件参数；运行失败返回非零，不能凭产物存在声称门槛通过。"""
    parser = argparse.ArgumentParser(description="AG05 当前源码 intent13 120 条真实模型回归")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model-env", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    args = parser.parse_args()
    result = run(args)
    print(json.dumps({"completed": len(result["observations"]), "metrics": result["metrics"]}, ensure_ascii=False))
    return 0 if result["metrics"]["passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
