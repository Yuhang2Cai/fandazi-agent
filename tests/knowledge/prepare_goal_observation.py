"""为AG08目标失败定位补齐私有审计迁移并冻结纯观察装配；不回填首次失败、不修改共享环境。"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import pymysql
from tests.knowledge.private_mysql import ROOT,MYSQL_BIN


def main():
    """先核验缺失列，再执行当前源码原005迁移；失败记录与观察源码均只写本任务目录。"""
    target=ROOT/'goal-observer-r1';target.mkdir(exist_ok=False)
    private=json.loads((ROOT/'mysql-private.json').read_text('utf-8'))
    connection=pymysql.connect(host='127.0.0.1',port=19336,user=private['username'],password=private['password'],database='dianping_intent',autocommit=True)
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM information_schema.columns WHERE table_schema='dianping_intent' AND table_name='intent_decision_audit' AND column_name='context_ref_json'")
            before=cursor.fetchone()[0]
        if before:raise RuntimeError('原缺列条件已变化，停止以免重复DDL')
        migration=ROOT/'agent-runtime-r3/database/schema/005_context_audit_reference.sql'
        command=[str(MYSQL_BIN/'mysql.exe'),'--protocol=TCP','-h127.0.0.1','-P19336','-u'+private['username'],'--default-character-set=utf8mb4']
        result=subprocess.run(command,input=migration.read_bytes(),capture_output=True,env=dict(os.environ,MYSQL_PWD=private['password']),timeout=30)
        (target/'migration.log').write_bytes(result.stdout+result.stderr)
        if result.returncode:raise RuntimeError('原005迁移失败，已保留日志')
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM information_schema.columns WHERE table_schema='dianping_intent' AND table_name='intent_decision_audit' AND column_name='context_ref_json'")
            after=cursor.fetchone()[0]
    finally:connection.close()
    source=Path(__file__).with_name('goal_observed_app.py');destination=target/'ag08_observed_app.py'
    shutil.copyfile(source,destination)
    evidence=dict(before_columns=before,after_columns=after,exit_code=result.returncode,
        migration_sha256=hashlib.sha256(migration.read_bytes()).hexdigest(),observer_sha256=hashlib.sha256(destination.read_bytes()).hexdigest(),
        backfilled=False,role='诊断观察装配，模型/工具仍为原生产实现，不作为未观察条件性能数据')
    (target/'manifest.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),'utf-8')
    print(json.dumps(evidence,ensure_ascii=False))
    return 0 if after==1 else 2


if __name__=='__main__':
    raise SystemExit(main())
