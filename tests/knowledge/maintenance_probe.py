"""AG08真实维护命令探针：私有同库无Web进程激活当前发布，验证真实命令可运行及数据库回读。"""

import hashlib
import json
import os
import subprocess
from pathlib import Path
import pymysql
from tests.knowledge.private_mysql import ROOT


def main():
    """只激活本任务当前发布，保留首败；不借共享配置，不执行发布/撤回真实内容。"""
    output=ROOT/"maintenance-live-r1.json"
    if output.exists():raise RuntimeError("维护命令证据已存在")
    private=json.loads((ROOT/"mysql-private.json").read_text("utf-8"))
    secrets=json.loads((ROOT/"service-private.json").read_text("utf-8"))
    source=json.loads((ROOT/"spring-process-r3.json").read_text("utf-8"))
    jar=Path(source["jar"])
    if hashlib.sha256(jar.read_bytes()).hexdigest()!=source["jarSha256"]:raise RuntimeError("运行JAR身份变化")
    database=pymysql.connect(host="127.0.0.1",port=19336,user=private["username"],password=private["password"],database="fandazi_ai",autocommit=True,cursorclass=pymysql.cursors.DictCursor)
    def head():
        """只回读活动发布和代次，不取用户或凭据数据。"""
        with database.cursor() as cursor:
            cursor.execute("SELECT active_release,generation FROM knowledge_head WHERE singleton_id=1")
            return cursor.fetchone()
    before=head()
    environment=dict(os.environ,DB_URL="jdbc:mysql://127.0.0.1:19336/fandazi_ai?serverTimezone=UTC&allowPublicKeyRetrieval=true&useSSL=false",
        DB_USERNAME=private["username"],DB_PASSWORD=private["password"],SEED_ENABLED="false",AGENT_TASK_LIFECYCLE_ENABLED="false",
        AGENT_TASK_RECONCILE_ENABLED="false",AGENT_GOAL_RECOVERY_ENABLED="false",AGENT_SERVICE_URL="http://127.0.0.1:19391",**secrets)
    command=[source["executable"],"-Dfile.encoding=UTF-8","-Xmx384m","-jar",str(jar),"--spring.main.web-application-type=none",
             "--knowledge.command=activate","--knowledge.release="+before["active_release"]]
    result=dict(before=before,jar_sha256=source["jarSha256"],command=command,timeout=60)
    try:
        with (ROOT/"maintenance-live-r1.log").open("xb") as log:
            executed=subprocess.run(command,cwd=jar.parents[1],env=environment,stdout=log,stderr=subprocess.STDOUT,timeout=60,creationflags=subprocess.CREATE_NO_WINDOW)
        result["exit_code"]=executed.returncode
    except subprocess.TimeoutExpired:
        result["error_type"]="TimeoutExpired"
    finally:
        result["after"]=head();database.close()
        result["passed"]=result.get("exit_code")==0 and result["after"]["active_release"]==before["active_release"] and result["after"]["generation"]==before["generation"]+1
        output.write_text(json.dumps(result,ensure_ascii=False,indent=2),"utf-8")
    print(json.dumps({key:value for key,value in result.items() if key!="command"},ensure_ascii=False))
    return 0 if result["passed"] else 2


if __name__=="__main__":
    raise SystemExit(main())
