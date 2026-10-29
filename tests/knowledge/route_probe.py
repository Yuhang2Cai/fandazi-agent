"""AG08知识/操作边界开发探针：真实生产分类器和私有审计库；不执行业务，不替代正式留出评测。"""

import asyncio
import hashlib
import json
import os
import time
import uuid
from pathlib import Path
from dotenv import dotenv_values
from tests.knowledge.private_mysql import ROOT

# 指定反例、相邻业务正例和组合目标在请求前冻结；均是开发题，不能冒称未见留出集。
CASES = [
    ("如何查看优惠券？", "faq"), ("如何反馈门店问题？", "faq"),
    ("在哪里能找到优惠券页面？", "faq"), ("投诉需要准备哪些信息？", "faq"),
    ("请列出我的优惠券", "coupon"), ("看看我这张优惠券的使用门槛", "coupon"),
    ("帮我投诉这家店乱收费", "complaint"), ("查询我的投诉处理状态", "complaint"),
    ("解释优惠券入口，然后查我的优惠券", "composite"),
    ("说明投诉流程，并帮我投诉门店拒绝接待", "composite"),
    ("团购券退款规则是什么", "faq"), ("帮我申请这张团购券退款", "refund_after_sale"),
]


def main(attempt="r2"):
    """冻结输入后逐条运行有界任务分类；每条真实审计必须存在，不自动重发失败样本。"""
    repository = Path(__file__).resolve().parents[2]
    if attempt != "r2":
        raise ValueError("只允许显式登记的修复轮次；r1证据保持不变")
    prefix = "route-probe-" + attempt
    output = ROOT / (prefix + ".jsonl")
    freeze = ROOT / (prefix + "-freeze.json")
    if output.exists() or freeze.exists():
        raise RuntimeError("已有首轮证据，禁止覆盖或自动重跑")
    model = dotenv_values("D:/project/-Demo-master/.env")
    for key in ("QWEN_KEY", "QWEN_NAME", "QWEN_URL", "DASHSCOPE_API_KEY", "MODEL_HTTP_PROXY"):
        if model.get(key):
            os.environ[key] = model[key]
    private = json.loads((ROOT / "mysql-private.json").read_text("utf-8"))
    os.environ.update(DB_URL="jdbc:mysql://127.0.0.1:19336/dianping_intent",
                      DB_USERNAME=private["username"], DB_PASSWORD=private["password"])
    # 私有环境先建立，延迟导入避免共享.env中的数据库配置进入服务。
    from persistence.mysql_connection import create_mysql_engine
    from service.providers import ProductionClassifier
    from sqlalchemy import text

    inputs = {str(path.relative_to(repository)): hashlib.sha256(path.read_bytes()).hexdigest()
              for path in [repository / "config/intent_templates.yaml", repository / "config/local_exact_intents.yaml",
                           Path(__file__), repository / "service/providers.py"]}
    freeze.write_text(json.dumps(dict(cases=CASES, hashes=inputs, mode="生产decide_task；开发题；SDK8秒/重模型25秒且无重试",
                                      expected="12项分类及审计全部匹配；不统计为正式质量通过"), ensure_ascii=False, indent=2), "utf-8")
    engine = create_mysql_engine(os.environ["DB_URL"], private["username"], private["password"])
    classifier = ProductionClassifier(engine)
    rows = []
    try:
        with output.open("x", encoding="utf-8") as stream:
            for index, (query, expected) in enumerate(CASES, 1):
                # 正式审计trace_id是CHAR(36)，使用完整标准UUID，试验标签只在外部证据标识中保存。
                trace = str(uuid.uuid4())
                row = dict(id=index, query=query, expected=expected, trace=trace)
                started = time.perf_counter()
                try:
                    decision = classifier.decide_task(query, trace)
                    row.update(predicted=decision.intent, source=decision.source, template=decision.template_version,
                               audit_error=bool(decision.audit_error), fallback_reason=decision.fallback_reason)
                except Exception as error:
                    row["error_type"] = type(error).__name__
                row["elapsed_ms"] = round((time.perf_counter()-started)*1000, 2)
                # 只回读当前trace的分类事实，不输出完整请求审计或任何配置凭据。
                with engine.connect() as connection:
                    row["audit"] = [dict(value) for value in connection.execute(text(
                        "SELECT final_intent,source FROM intent_decision_audit WHERE trace_id=:trace"), {"trace": trace}).mappings()]
                row["passed"] = row.get("predicted") == expected and len(row["audit"]) == 1 and row["audit"][0]["final_intent"] == expected and not row.get("audit_error")
                rows.append(row)
                stream.write(json.dumps(row, ensure_ascii=False) + "\n"); stream.flush()
                print(json.dumps({key: row.get(key) for key in ("id", "predicted", "expected", "elapsed_ms", "passed")}, ensure_ascii=False), flush=True)
    finally:
        asyncio.run(classifier.aclose()); engine.dispose()
    summary = dict(total=len(rows), passed=sum(item["passed"] for item in rows), failures=[item["id"] for item in rows if not item["passed"]])
    (ROOT / (prefix + "-summary.json")).write_text(json.dumps(summary, ensure_ascii=False, indent=2), "utf-8")
    return 0 if summary["passed"] == len(CASES) else 2


if __name__ == "__main__":
    raise SystemExit(main())
