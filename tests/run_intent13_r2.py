"""执行输出契约/语义提示词消融，使用独立源码进程和真实模型、真实审计。

数据先冻结，结果只追加；网络与数据库凭据只读取旧实验忽略目录，日志正文保留私有。
所有版本统一外置计时和单并发，格式诊断不混入正式分类准确率。
"""
import argparse
import dataclasses
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import time
import uuid

import yaml

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / ".runtime/intent13-r2"
RESULTS = ROOT / "tests/results/intent13-contract-prompt"
ORDERS = (("A", "B0", "B1", "B2"), ("B2", "B1", "B0", "A"), ("B1", "B2", "A", "B0"))


def digest(path):
    """计算配置/数据摘要，防止恢复时串用修改后的数据。"""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze_dataset():
    """检查120条合成标签/分组、重复与已知原文泄漏，再固定预期及数据摘要。"""
    source = ROOT / "tests/fixtures/intent13-r2-heldout.yaml"
    raw = yaml.safe_load(source.read_text(encoding="utf8"))
    cases = []
    labels = {"greeting", "chitchat", "store_recommendation", "deal_recommendation", "store_info", "review_query", "group_buy_order", "coupon", "refund_after_sale", "complaint", "faq", "out_of_scope", "composite"}
    assert set(raw["classes"]) == labels - {"composite"}
    for label, entries in raw["classes"].items():
        assert len(entries) == 5
        for query, family in entries:
            cases.append(dict(query=query, expected=label, group="single", goals=[label], clarification=False, family=family))
    for query, goals, family in raw["composite"]:
        cases.append(dict(query=query, expected="composite", group="composite", goals=goals, clarification=False, family=family))
    for query, label, family in raw["near_miss"]:
        cases.append(dict(query=query, expected=label, group="near_miss", goals=[label], clarification=False, family=family))
    for query, label, clarify, family in raw["boundaries"]:
        cases.append(dict(query=query, expected=label, group="boundary", goals=[label], clarification=clarify, family=family))
    assert len(cases) == 120 and len(raw["composite"]) == 30 and len(raw["near_miss"]) == 20 and len(raw["boundaries"]) == 10
    assert len({case["query"] for case in cases}) == 120
    assert all(case["expected"] in labels for case in cases)
    old = json.loads((ROOT / "tests/results/intent13-emulator/dataset-freeze.json").read_text(encoding="utf8"))
    assert not {case["query"] for case in cases} & {case["query"] for case in old["cases"]}
    # 正式语义家族另由主 Agent 按规格核对；字符串检查不能宣称已证明语义隔离。
    for index, case in enumerate(cases, 1):
        case["caseId"] = f"IR13R2-{index:03d}"
    document = dict(version=raw["version"], sourceSha256=digest(source), cases=cases, semanticReview="目标组合/子目标与表达家族按设计人工核对；原文无重复")
    target = RESULTS / "dataset-freeze.json"
    if target.exists() and json.loads(target.read_text(encoding="utf8")) != document:
        raise RuntimeError("盲测已冻结，拒绝覆盖")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf8")
    return document


def source_for(arm):
    """选择独立源码根；A为已验证master快照，B各版本必须有冻结摘要。"""
    if arm == "A":
        return ROOT / ".runtime/intent13/baseline"
    # 验收修复使用新的快照名称，保留首次冻结失败，绝不覆盖旧清单。
    index_path = RUN / "source-index.json"
    index = json.loads(index_path.read_text(encoding="utf-8-sig")) if index_path.exists() else {}
    source_name = index.get(arm, arm)
    path = RUN / source_name
    manifest = json.loads((RUN / f"{source_name}-source-manifest.json").read_text(encoding="utf8"))
    if any(digest(path / name) != expected for name, expected in manifest.items()):
        raise RuntimeError("冻结源码已变化，停止测量")
    # 摘要相同只能说明文件没变，还必须防止冻结时已混入未经批准的实验变量。
    configs = {name: yaml.safe_load((RUN / index.get(name, name) / "config/intent_templates.yaml").read_text(encoding="utf8"))
               for name in ("B0", "B1") + (("B2",) if arm == "B2" else ())}
    # 审计非阻塞仍然保留；实验准备阶段应先保证元数据能落库，避免把连续写失败当有效证据。
    if any(not isinstance(config.get("version"), str) or not 0 < len(config["version"]) <= 32 for config in configs.values()):
        raise RuntimeError("实验模板版本必须适配审计字段32字符容量")
    b0, b1 = configs["B0"], configs["B1"]
    if b1["thresholds"] != b0["thresholds"]:
        raise RuntimeError("B1 阈值改变，不能作为输出说明消融")
    if b1["intents"] != b0["intents"] or b1["models"]["decision"] != b0["models"]["decision"] or b1["models"]["fallback"]["system_prompt"] != b0["models"]["fallback"]["system_prompt"]:
        raise RuntimeError("B1 业务定义改变，不能称为只修格式")
    if arm == "B2":
        b2 = configs["B2"]
        if b2["thresholds"] != b0["thresholds"]:
            raise RuntimeError("B2 阈值改变，拒绝污染消融")
        if b2["models"]["fallback"].get("output_instructions") != b1["models"]["fallback"].get("output_instructions"):
            raise RuntimeError("B2 输出说明不同于 B1")
    return path


def cases_for(phase):
    """正式集、旧回归集与固定开发格式集分开读取，避免合并不同分母。"""
    if phase == "CLS":
        return freeze_dataset()["cases"]
    old = json.loads((ROOT / "tests/results/intent13-emulator/dataset-freeze.json").read_text(encoding="utf8"))["cases"]
    if phase == "REG":
        return old
    # 格式诊断先固定15复合、10单目标、5边界，不按新版本输出择优挑样例。
    return [case for case in old if case["group"] == "composite"][:15] + [case for case in old if case["group"] == "single"][:10] + [case for case in old if case["group"] == "boundary"][:5]


def worker(phase, arm, batch):
    """单进程固定一种源码，追加真实结果；异常只保存类型，不输出敏感错误正文。"""
    source = source_for(arm)
    private = json.loads((ROOT / ".runtime/intent13/private.json").read_text(encoding="utf-8-sig"))
    os.environ.update(private["model"])
    os.environ.update(DB_URL="mysql://127.0.0.1:13313/dianping_intent", DB_USERNAME="root", DB_PASSWORD=private["db_password"])
    sys.path.insert(0, str(source))
    from node.base_node.intentRouterNode import _build_orchestrator
    from intent.local_rules import LocalRuleClassifier
    from intent.production_rule_gate import ProductionRuleGate
    from persistence.mysql_connection import create_mysql_engine
    from persistence.mysql_audit_repository import MySqlAuditRepository
    from sqlalchemy.orm import Session
    engine = create_mysql_engine(os.environ["DB_URL"], "root", private["db_password"])
    session = Session(engine)
    router = _build_orchestrator(audit_repository=MySqlAuditRepository(session), local_classifier=ProductionRuleGate(LocalRuleClassifier(), source / "config/local_exact_intents.yaml"))
    captured = {}
    # 外置包装两层实际调用，所有组一致，原异常继续交真实编排器处理。
    for name, adapter in (("fast", router._decision_model), ("heavy", router._fallback_model)):
        original = adapter.classify
        def timed(query, original=original, name=name):
            """记录层耗时和合法安全结构，异常保持原样传播，绝不增加调用。"""
            started = time.perf_counter()
            try:
                result = original(query)
                captured[name + "Result"] = dataclasses.asdict(result)
                return result
            except Exception as error:
                captured[name + "ErrorType"] = type(error).__name__
                raise
            finally:
                captured[name + "Ms"] = round((time.perf_counter() - started) * 1000, 3)
        adapter.classify = timed
    target = RESULTS / f"{phase}-{arm}-{batch}.jsonl"
    completed = {json.loads(line)["caseId"] for line in target.read_text(encoding="utf8").splitlines()} if target.exists() else set()
    cases = list(cases_for(phase))
    random.Random(2300 + batch).shuffle(cases)
    # 每组两次同等开发原文预热，不计分；恢复已有文件时不重复预热影响缓存。
    if not target.exists():
        for query in ("你好", "查询我昨天的团购订单"):
            if phase == "FMT":
                try:
                    router._fallback_model.classify(query)
                except Exception:
                    pass
            else:
                router.decide(query, str(uuid.uuid4()))
    for case in cases:
        if case["caseId"] in completed:
            continue
        captured.clear()
        started = time.perf_counter()
        trace = str(uuid.uuid4())
        try:
            if phase == "FMT":
                decision = router._fallback_model.classify(case["query"])
                predicted, result = decision.intent, dataclasses.asdict(decision)
                format_valid = True
            else:
                decision = router.decide(case["query"], trace)
                predicted = "composite" if arm == "A" and decision.is_composite else decision.intent
                result = dataclasses.asdict(decision)
                result["audit_error"] = bool(decision.audit_error)
                format_valid = None
            error_type = None
        except Exception as error:
            predicted, result, error_type = None, {}, type(error).__name__
            format_valid = False if phase == "FMT" else None
        row = dict(phase=phase, arm=arm, batch=batch, caseId=case["caseId"], expected=case["expected"], group=case["group"], predicted=predicted,
                   result=result, elapsedMs=round((time.perf_counter()-started)*1000, 3), formatValid=format_valid, errorType=error_type,
                   traceId=trace, tokenUsage=None, templateSha256=digest(source / "config/intent_templates.yaml"), **captured)
        with target.open("a", encoding="utf8") as output:
            output.write(json.dumps(row, ensure_ascii=False) + "\n")
        # 生产路由已成功返回且不因审计阻塞；实验必须暂停继续采样，避免证据连续丢失。
        if result.get("audit_error"):
            raise RuntimeError("实验审计写失败，首次结果已保留，停止本批继续采样")
        print(f"{phase} {arm} batch={batch} case={case['caseId']} predicted={predicted} elapsedMs={row['elapsedMs']}", flush=True)
    session.close()
    engine.dispose()


def main():
    """冻结数据或串行调度固定测量；子进程失败停止，不把环境错误冒称模型结果。"""
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze-only", action="store_true")
    parser.add_argument("--phase", choices=["FMT", "REG", "CLS"], default="CLS")
    parser.add_argument("--arm", choices=["A", "B0", "B1", "B2"])
    parser.add_argument("--batch", type=int, default=1)
    args = parser.parse_args()
    if args.freeze_only:
        print(json.dumps({"cases": len(freeze_dataset()["cases"]), "sourceSha256": digest(ROOT / "tests/fixtures/intent13-r2-heldout.yaml")}, ensure_ascii=False))
    elif args.arm:
        worker(args.phase, args.arm, args.batch)
    else:
        orders = (("B0", "B1"), ("B1", "B0"), ("B0", "B1")) if args.phase == "FMT" else (("B0", "B1", "B2"),) if args.phase == "REG" else ORDERS
        for batch, arms in enumerate(orders, 1):
            for arm in arms:
                with (RUN / f"{args.phase}-{arm}-{batch}-private.log").open("a", encoding="utf8") as log:
                    subprocess.run([sys.executable, __file__, "--phase", args.phase, "--arm", arm, "--batch", str(batch)], stdout=log, stderr=log, check=True)
                print(f"finished {args.phase} {arm} {batch}", flush=True)


if __name__ == "__main__":
    main()
