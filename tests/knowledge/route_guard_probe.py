"""AG08保守兜底候选实验：真实快模型后仅对未验证的边界标签强制原重型兜底，不修改生产策略。"""

import asyncio
import hashlib
import json
import os
import time
import uuid
from pathlib import Path
from dotenv import dotenv_values
from tests.knowledge.private_mysql import ROOT
from tests.knowledge.route_probe import CASES


def main():
    """固定12开发题及保守策略，全部使用真实两层模型/私有审计；只作为采用决策前证据。"""
    output=ROOT/"route-guard-r1.jsonl";freeze=ROOT/"route-guard-r1-freeze.json"
    if output.exists() or freeze.exists():raise RuntimeError("已有候选证据，禁止覆盖")
    repository=Path(__file__).resolve().parents[2]
    model=dotenv_values("D:/project/-Demo-master/.env")
    for key in ("QWEN_KEY","QWEN_NAME","QWEN_URL","DASHSCOPE_API_KEY","MODEL_HTTP_PROXY"):
        if model.get(key):os.environ[key]=model[key]
    private=json.loads((ROOT/"mysql-private.json").read_text("utf-8"))
    os.environ.update(DB_URL="jdbc:mysql://127.0.0.1:19336/dianping_intent",DB_USERNAME=private["username"],DB_PASSWORD=private["password"])
    from service.providers import ProductionClassifier
    from node.base_node.intentRouterNode import _build_orchestrator
    from intent.local_rules import LocalRuleClassifier
    from intent.production_rule_gate import ProductionRuleGate
    from persistence.mysql_audit_repository import MySqlAuditRepository
    from persistence.mysql_connection import create_mysql_engine
    from sqlalchemy.orm import Session
    from sqlalchemy import text

    class GuardedPolicy:
        """只收紧快模型接受范围，不修改置信门槛、不跳过本地和快层，也不按输入词串分类。"""
        def __init__(self,original):
            """保留原策略供审计记录既有阈值，候选边界只存在当前实验进程。"""
            self.original=original
            self.confidence_threshold=original.confidence_threshold;self.margin_threshold=original.margin_threshold
        def evaluate(self,result):
            """已证实高置信误判的四类交由既有重型层；其它类仍按原分数门槛。"""
            accepted,reason=self.original.evaluate(result)
            if accepted and result.intent in {"faq","coupon","complaint","composite"}:
                return False,"knowledge_boundary_unverified"
            return accepted,reason

    freeze.write_text(json.dumps(dict(cases=CASES,guarded_intents=["faq","coupon","complaint","composite"],
        expected="12分类及审计全对，无执行错误；候选单次不超过35秒；正式采用还须全十三类质量及完整预算验证",
        role="开发候选，非正式质量与容量",template_sha256=hashlib.sha256((repository/"config/intent_templates.yaml").read_bytes()).hexdigest(),
        script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()),ensure_ascii=False,indent=2),"utf-8")
    engine=create_mysql_engine(os.environ["DB_URL"],private["username"],private["password"])
    owner=ProductionClassifier(engine);rows=[]
    try:
        dependencies=owner._classification_dependencies(True)
        with output.open("x",encoding="utf-8") as stream:
            for index,(query,expected) in enumerate(CASES,1):
                row=dict(id=index,query=query,expected=expected,trace=str(uuid.uuid4()));started=time.perf_counter()
                try:
                    with Session(engine) as session:
                        router=_build_orchestrator(audit_repository=MySqlAuditRepository(session),task_model_limits=True,
                            local_classifier=ProductionRuleGate(LocalRuleClassifier(),repository/"config/local_exact_intents.yaml"),model_dependencies=dependencies)
                        router._policy=GuardedPolicy(router._policy)
                        decision=router.decide(query,row["trace"])
                    row.update(predicted=decision.intent,source=decision.source,audit_error=bool(decision.audit_error),fallback_reason=decision.fallback_reason)
                except Exception as error:row["error_type"]=type(error).__name__
                row["elapsed_ms"]=round((time.perf_counter()-started)*1000,2)
                with engine.connect() as connection:
                    row["audit"]=[dict(item) for item in connection.execute(text("SELECT final_intent,source FROM intent_decision_audit WHERE trace_id=:trace"),{"trace":row["trace"]}).mappings()]
                row["passed"]=row.get("predicted")==expected and len(row["audit"])==1 and row["audit"][0]["final_intent"]==expected and not row.get("audit_error") and row["elapsed_ms"]<=35000
                stream.write(json.dumps(row,ensure_ascii=False)+"\n");stream.flush();rows.append(row)
                print(json.dumps({key:row.get(key) for key in ("id","predicted","expected","passed","elapsed_ms")},ensure_ascii=False),flush=True)
    finally:
        asyncio.run(owner.aclose());engine.dispose()
    summary=dict(total=len(rows),passed=sum(row["passed"] for row in rows),failures=[row["id"] for row in rows if not row["passed"]])
    (ROOT/"route-guard-r1-summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),"utf-8")
    return 0 if summary["passed"]==len(CASES) else 2


if __name__=="__main__":
    raise SystemExit(main())
