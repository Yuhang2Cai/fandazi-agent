"""AG08隔离候选真实链路：固定十条开发探针，逐会话回读工具、绑定、许可与正文，不重发失败。"""

import hashlib
import json
import time
import uuid
from pathlib import Path
import httpx
import psutil
import pymysql
from tests.knowledge.private_mysql import ROOT
from tests.knowledge.live_baseline import readback


def main(attempt="r2"):
    """首条先作真实冒烟，失败立即停止依赖批次；通过后顺序执行其余冻结题。"""
    if attempt!="r2":raise ValueError("仅允许已登记的认证前置修复轮次")
    prefix="candidate-live-"+attempt
    output=ROOT/(prefix+".jsonl");freeze=ROOT/(prefix+"-freeze.json")
    if output.exists() or freeze.exists():raise RuntimeError("已有候选证据，不能覆盖")
    repository=Path(__file__).resolve().parents[2]
    source=json.loads((repository/"tests/knowledge/d1-cases-r1.json").read_text("utf-8"))["cases"]
    ids=["D1-"+topic+"-01" for topic in ("purchase-flow","voucher-use","refund-eligibility","account-login","platform-rules","review-eligibility","coupon-use","complaint")]
    ids.extend(["D1-unknown-02","D1-unknown-04"])
    cases=[next(case for case in source if case["id"]==key) for key in ids]
    freeze.write_text(json.dumps(dict(role="开发链路复验，非正式质量",cases=cases,protection_timeout=120,
        source_manifests={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in ("backend-runtime-r1-manifest.json","backend-runtime-r1-seed-supplement.json","agent-runtime-r1-manifest.json")},
        expected="有答案题须COMPLETED、完整必要来源、正文逐字来自工具、同run许可、审计FAQ；未知不得产生知识许可；首条失败停止"),ensure_ascii=False,indent=2),"utf-8")
    # 记录实际服务父子进程供后续只清理本任务；创建时间和源码工作目录防止PID复用误伤。
    identity=json.loads((ROOT/"agent-process-r3.json").read_text("utf-8"))
    parent=psutil.Process(identity["pid"])
    processes=[parent,*parent.children(recursive=True)]
    observed=[dict(pid=item.pid,create_time=item.create_time(),exe=item.exe(),cwd=item.cwd(),cmdline=item.cmdline()) for item in processes]
    # 原轮次已记录身份；新探针只核对相同实例，不覆盖首次身份凭证。
    observed_path=ROOT/"agent-process-r3-observed.json"
    if observed_path.exists():
        if json.loads(observed_path.read_text("utf-8"))!=observed:raise RuntimeError("候选Agent进程发生变化")
    else:observed_path.write_text(json.dumps(observed,indent=2),"utf-8")
    credentials=json.loads((ROOT/"test-user-r2-private.json").read_text("utf-8"))
    if time.time()*1000>=credentials["auth"]["accessExpiresAtEpochMs"]:raise RuntimeError("访问凭据已过期，不能启动模型探针")
    private=json.loads((ROOT/"mysql-private.json").read_text("utf-8"))
    db=pymysql.connect(host="127.0.0.1",port=19336,user=private["username"],password=private["password"],database="fandazi_ai",charset="utf8mb4",autocommit=True,cursorclass=pymysql.cursors.DictCursor)
    rows=[]
    try:
        with httpx.Client(trust_env=False,timeout=120) as client,output.open("x",encoding="utf-8") as stream:
            health=client.get("http://127.0.0.1:19391/internal/v2/health");health.raise_for_status()
            for case in cases:
                row=dict(id=case["id"],question=case["question"],session="ag08-candidate-"+uuid.uuid4().hex)
                started=time.perf_counter()
                try:
                    response=client.post("http://127.0.0.1:19380/api/agent/sessions/"+row["session"]+"/messages",
                        headers={"Authorization":"Bearer "+credentials["auth"]["token"]},json=dict(text=case["question"],mode="CONFIRM",clientMessageKey=uuid.uuid4().hex))
                    row.update(status=response.status_code,response=response.json())
                except Exception as error:row["error_type"]=type(error).__name__
                row["elapsed_ms"]=round((time.perf_counter()-started)*1000,2)
                row["readback"]=readback(row)
                with db.cursor() as cursor:
                    cursor.execute("SELECT execution_key,run_id,task_id,release_id,sources_json FROM knowledge_bindings WHERE session_id=%s",(row["session"],))
                    row["bindings"]=cursor.fetchall()
                    cursor.execute("SELECT p.permit_id,p.execution_key,p.delivery_ref,p.generation,p.sources_json FROM knowledge_delivery_permits p JOIN knowledge_bindings b ON p.execution_key=b.execution_key WHERE b.session_id=%s",(row["session"],))
                    row["permits"]=cursor.fetchall()
                facts=[json.loads(item["result_json"]) for item in row["readback"]["tools"] if item["tool_name"]=="query_faq"]
                faqs=[item for fact in facts for item in fact.get("faqs",[])]
                message=row.get("response",{}).get("message","")
                audits=row["readback"]["audit"]
                if case["answerable"]:
                    row["passed"]=bool(row.get("status")==200 and row["response"].get("status")=="COMPLETED"
                        and set(case["required_ids"]).issubset({item["id"] for item in faqs})
                        and all(item["answer"] in message for item in faqs) and row["permits"]
                        and len(audits)==1 and audits[0]["final_intent"]=="faq")
                else:
                    row["passed"]=row.get("status")==200 and not faqs and not row["permits"] and len(audits)==1 and audits[0]["final_intent"]=="out_of_scope"
                stream.write(json.dumps(row,ensure_ascii=False,default=str)+"\n");stream.flush();rows.append(row)
                print(json.dumps(dict(id=row["id"],http=row.get("status"),result=row.get("response",{}).get("status"),ms=row["elapsed_ms"],permits=len(row["permits"]),passed=row["passed"])),flush=True)
                if not row["passed"]:break
    finally:db.close()
    summary=dict(planned=len(cases),executed=len(rows),passed=sum(row["passed"] for row in rows),failures=[row["id"] for row in rows if not row["passed"]],unrun=ids[len(rows):])
    (ROOT/(prefix+"-summary.json")).write_text(json.dumps(summary,ensure_ascii=False,indent=2),"utf-8")
    return 0 if summary["passed"]==len(cases) else 2


if __name__=="__main__":
    raise SystemExit(main())
