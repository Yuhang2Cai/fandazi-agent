"""AG08真实发布/撤回/回滚组合：复制已认可正文到隔离测试版本，保留每个操作及权威回读。"""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
import uuid
import httpx
import pymysql
import psutil
from tests.knowledge.private_mysql import ROOT


def main(attempt="r1"):
    """固定单条开发问题验证真实模型、许可、消息历史及SSE；首败停批，最后恢复原活动发布。"""
    if attempt not in {"r1","r2","r3","r4"}:raise ValueError("发布验证轮次未登记")
    prefix="publication-live-"+attempt
    output=ROOT/(prefix+".jsonl")
    if output.exists() or (ROOT/(prefix+"-freeze.json")).exists():raise RuntimeError("已有发布探针证据，不覆盖")
    source=json.loads((ROOT/({'r1':'spring-process-r4.json','r2':'spring-process-r5.json','r3':'spring-process-r6.json','r4':'spring-process-r14.json'}[attempt])).read_text("utf-8"))
    jar=Path(source["jar"])
    if hashlib.sha256(jar.read_bytes()).hexdigest()!=source["jarSha256"]:raise RuntimeError("候选JAR摘要变化")
    if attempt=='r4':
        # 此轮专门覆盖旧Agent+新Spring；只核对既有就绪身份，不覆写旧观测文件。
        identity=json.loads((ROOT/'agent-process-r22.json').read_text('utf-8'))
        process=psutil.Process(identity['pid'])
        if abs(process.create_time()-identity['create_time'])>.01 or Path(identity['cwd']).name!='compatibility-old-agent-r2':
            raise RuntimeError('旧Agent兼容配对不符')
    if attempt in {"r2","r3"}:
        # 候选切换后记录实际包装器/服务进程，供后续按完整身份清理；不只信启动时父PID。
        agent_attempt='r4' if attempt=='r2' else 'r5'
        identity=json.loads((ROOT/('agent-process-'+agent_attempt+'.json')).read_text("utf-8"))
        parent=psutil.Process(identity["pid"])
        observed=[dict(pid=item.pid,create_time=item.create_time(),exe=item.exe(),cwd=item.cwd(),cmdline=item.cmdline()) for item in [parent,*parent.children(recursive=True)]]
        with (ROOT/('agent-process-'+agent_attempt+'-observed.json')).open("x",encoding="utf-8") as identity_file:json.dump(observed,identity_file,indent=2)
    private=json.loads((ROOT/"mysql-private.json").read_text("utf-8"))
    secrets=json.loads((ROOT/"service-private.json").read_text("utf-8"))
    database=pymysql.connect(host="127.0.0.1",port=19336,user=private["username"],password=private["password"],database="fandazi_ai",autocommit=True,charset="utf8mb4",cursorclass=pymysql.cursors.DictCursor)
    environment=dict(os.environ,DB_URL="jdbc:mysql://127.0.0.1:19336/fandazi_ai?serverTimezone=UTC&allowPublicKeyRetrieval=true&useSSL=false",
        DB_USERNAME=private["username"],DB_PASSWORD=private["password"],SEED_ENABLED="false",AGENT_TASK_LIFECYCLE_ENABLED="false",
        AGENT_TASK_RECONCILE_ENABLED="false",AGENT_GOAL_RECOVERY_ENABLED="false",AGENT_SERVICE_URL="http://127.0.0.1:19391",**secrets)
    rows=[]

    def query(sql,parameters=()):
        """仅向本任务私有库读取已知目录/会话字段，不查询认证秘密。"""
        with database.cursor() as cursor:
            cursor.execute(sql,parameters)
            return cursor.fetchall()

    def save(step,passed,**data):
        """每步立刻追加原始观察；失败保留，调用方中止依赖步骤。"""
        row=dict(step=step,passed=passed,**data)
        with output.open("a",encoding="utf-8") as stream:stream.write(json.dumps(row,ensure_ascii=False,default=str)+"\n")
        rows.append(row)
        print(json.dumps(dict(step=step,passed=passed)),flush=True)
        if not passed:raise AssertionError("发布探针步骤失败："+step)

    def maintenance(step,action,**arguments):
        """运行真实无Web维护进程，60秒保护；完整日志按步骤独立保存，不覆盖失败。"""
        command=[source["executable"],"-Dfile.encoding=UTF-8","-Xmx384m","-jar",str(jar),"--spring.main.web-application-type=none","--knowledge.command="+action]
        command.extend("--knowledge."+key+"="+str(value) for key,value in arguments.items())
        started=time.perf_counter()
        with (ROOT/(prefix+"-"+step+".log")).open("xb") as log:
            result=subprocess.run(command,cwd=jar.parents[1],env=environment,stdout=log,stderr=subprocess.STDOUT,timeout=60,creationflags=subprocess.CREATE_NO_WINDOW)
        save(step,result.returncode==0,exit_code=result.returncode,elapsed_ms=round((time.perf_counter()-started)*1000,2),head=query("SELECT active_release,generation FROM knowledge_head"))

    original=query("SELECT active_release,generation FROM knowledge_head")[0]
    publication=json.loads((jar.parents[1]/"src/main/resources/knowledge/reviewed-r1.json").read_text("utf-8"))
    publication["releaseId"]="ag08-publication-probe-"+attempt
    publication["approval"]="隔离发布测试：正文逐字复用用户已认可审校稿；仅变更测试身份，不作为正式新增知识"
    target=next(entry for entry in publication["entries"] if entry["id"]=="purchase-flow")
    target["id"]="ag08-probe-purchase-"+attempt
    publication_file=ROOT/(prefix+"-approved-copy.json")
    publication_file.write_text(json.dumps(publication,ensure_ascii=False,indent=2),"utf-8")
    (ROOT/(prefix+"-freeze.json")).write_text(json.dumps(dict(question="如何购买团购？",original_head=original,publication_sha256=hashlib.sha256(publication_file.read_bytes()).hexdigest(),jar_sha256=source["jarSha256"],
        expected="发布后真模型完整回答/原事件关联许可/历史/SSE通过；撤回后历史与SSE不得返回正文；重新激活不能复活撤回；最后原发布恢复",role="开发时序探针，非正式留出"),ensure_ascii=False,indent=2),"utf-8")
    failure=None
    try:
        with httpx.Client(trust_env=False,timeout=120) as client:
            # 使用原合成账号正常登录，旧凭据保持；新令牌只落忽略目录，不写观察文件。
            credentials=json.loads((ROOT/"test-user-private.json").read_text("utf-8"))
            login=client.post("http://127.0.0.1:19380/api/auth/login",json={key:credentials["credentials"][key] for key in ("username","password")})
            save("login",login.status_code==200,http=login.status_code)
            credentials["auth"]=login.json()
            private_user=ROOT/("publication-test-user-private.json" if attempt=="r1" else prefix+"-user-private.json")
            with private_user.open("x",encoding="utf-8") as private_file:json.dump(credentials,private_file)
            headers={"Authorization":"Bearer "+credentials["auth"]["token"]}
            maintenance("publish","publish",file=publication_file)
            session="ag08-publish-"+uuid.uuid4().hex
            base="http://127.0.0.1:19380/api/agent/sessions/"+session
            answer=client.post(base+"/messages",headers=headers,json=dict(text="如何购买团购？",mode="CONFIRM",clientMessageKey=uuid.uuid4().hex))
            result=answer.json()
            readback=query("SELECT e.id,e.knowledge_delivery_ref,p.execution_key,p.generation FROM agent_events e JOIN knowledge_delivery_permits p ON p.delivery_ref=e.knowledge_delivery_ref WHERE e.session_id=%s AND e.type='run_completed'",(session,))
            save("answer",answer.status_code==200 and result.get("status")=="COMPLETED" and target["body"] in result.get("message","") and bool(readback),http=answer.status_code,response=result,session=session,permits=readback)
            if attempt in {"r2","r3","r4"}:
                # 该断言是本轮新增出口检查，r1未覆盖；查询公开审计的实际持久行，不能只看最终回答。
                audit=query("SELECT id,payload FROM agent_events WHERE session_id=%s AND type='tool_result' AND tool_name='query_faq'",(session,))
                safe=bool(audit) and all(target["body"] not in json.dumps(row,ensure_ascii=False) and '"faqs"' not in row["payload"] for row in audit)
                save("audit-no-answer",safe,events=audit)
            history=client.get(base+"/history",headers=headers)
            save("history-before",history.status_code==200 and target["body"] in history.text,http=history.status_code,response=history.json())
            # 正向SSE读到终态后主动断开，防止无限连接掩盖泄漏或拖住后续撤回步骤。
            lines=[]
            with client.stream("GET",base+"/events",headers=headers,timeout=20) as stream:
                status=stream.status_code
                for line in stream.iter_lines():
                    lines.append(line)
                    if "run_completed" in line:break
            save("sse-before",status==200 and target["body"] in "\n".join(lines),http=status,lines=lines)
            maintenance("revoke","revoke",entry=target["id"],version=target["version"],reason="AG08隔离测试撤回，不撤回原审核条目")
            history=client.get(base+"/history",headers=headers)
            save("history-after",history.status_code>=400 and target["body"] not in history.text,http=history.status_code,response=history.text)
            with client.stream("GET",base+"/events",headers=headers,timeout=20) as stream:
                status=stream.status_code
                content=stream.read().decode("utf-8",errors="replace")
            save("sse-after",status>=400 and target["body"] not in content,http=status,response=content)
            maintenance("reactivate-revoked","activate",release=publication["releaseId"])
            faqs=client.get("http://127.0.0.1:19380/api/faqs",headers=headers)
            revoked=query("SELECT entry_id,entry_version FROM knowledge_revocations WHERE entry_id=%s",(target["id"],))
            save("rollback-no-revival",faqs.status_code==200 and target["body"] not in faqs.text and len(revoked)==1,http=faqs.status_code,response=faqs.json(),revocations=revoked)
    except Exception as error:
        failure=type(error).__name__
    finally:
        # 恢复活动指针也是正式维护命令；不删除合成发布、撤回、会话或许可的历史证据。
        try:maintenance("restore-original","activate",release=original["active_release"])
        except Exception as error:failure=failure or type(error).__name__
        restored=query("SELECT active_release,generation FROM knowledge_head")[0]
        database.close()
        summary=dict(executed=len(rows),passed=sum(row["passed"] for row in rows),failure=failure,restored=restored["active_release"]==original["active_release"],final_head=restored)
        (ROOT/(prefix+"-summary.json")).write_text(json.dumps(summary,ensure_ascii=False,indent=2),"utf-8")
    print(json.dumps(summary,ensure_ascii=False))
    return 0 if failure is None and summary["restored"] else 2


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description="按独立轮次运行私有发布撤回探针")
    parser.add_argument("--attempt",default="r1")
    raise SystemExit(main(parser.parse_args().attempt))
