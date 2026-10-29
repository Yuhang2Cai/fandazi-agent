"""AG08隔离后端完整构建：固定源码清单、显式私有MySQL测试库，保存全部失败与跳过。

不修改原工作区，不切换正在运行的JAR；知识状态测试库与会话并发测试库均与业务库分离。
"""
import hashlib
import json
import os
import subprocess
from pathlib import Path
import pymysql
from tests.knowledge.private_mysql import ROOT


def main():
    """只构建已登记r12候选；报告POM历史排除项，不能把未运行旧测试算通过。"""
    folder=ROOT/'backend-runtime-r12/backend';manifest=json.loads((ROOT/'backend-runtime-r12-manifest.json').read_text('utf-8'))
    for name,digest in manifest['files'].items():
        if hashlib.sha256((folder.parent/name).read_bytes()).hexdigest()!=digest:raise RuntimeError('候选源码漂移')
    private=json.loads((ROOT/'mysql-private.json').read_text('utf-8'))
    db=pymysql.connect(host='127.0.0.1',port=19336,user=private['username'],password=private['password'])
    try:
        with db.cursor() as cursor:
            # 固定字面库名只用于本任务隔离验收，保留既有数据，不DROP或借用服务fandazi_ai库。
            cursor.execute('CREATE DATABASE IF NOT EXISTS ag08_backend_acceptance_r1 CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
    finally:db.close()
    environment=dict(os.environ,JAVA_HOME='C:/Users/caid0/.jdks/ms-17.0.17',
        JAVA_TOOL_OPTIONS='-Dfile.encoding=UTF-8 -Dsun.stdout.encoding=UTF-8 -Dsun.stderr.encoding=UTF-8',
        AG08_CATALOG_MYSQL_URL='jdbc:mysql://127.0.0.1:19336/ag08_knowledge_acceptance?useSSL=false&allowPublicKeyRetrieval=true&serverTimezone=UTC',
        AG08_CATALOG_MYSQL_USER=private['username'],AG08_CATALOG_MYSQL_PASSWORD=private['password'],
        AG06_B01_MYSQL_ENABLED='true',
        AG06_B01_DB_URL='jdbc:mysql://127.0.0.1:19336/ag08_backend_acceptance_r1?useSSL=false&allowPublicKeyRetrieval=true&serverTimezone=UTC',
        AG06_B01_DB_USER=private['username'],AG06_B01_DB_PASSWORD=private['password'])
    command=['D:/software/IntelliJ IDEA 2025.2.4/plugins/maven/lib/maven3/bin/mvn.cmd','package']
    log=ROOT/'backend-candidate-r12-package-r1.log'
    with log.open('xb') as output:
        result=subprocess.run(command,cwd=folder,env=environment,stdout=output,stderr=subprocess.STDOUT,timeout=1800)
    with (ROOT/'backend-candidate-r12-package-r1-exit.json').open('x',encoding='utf-8') as output:
        json.dump(dict(exit_code=result.returncode,command=command,source_manifest='backend-runtime-r12-manifest.json',
            private_mysql_port=19336,role='按默认POM适用集合完整构建；历史排除项单列'),output,ensure_ascii=False,indent=2)
    print(json.dumps(dict(exit_code=result.returncode,log=log.name)))
    return result.returncode


if __name__=='__main__':raise SystemExit(main())
