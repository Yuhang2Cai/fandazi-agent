"""AG08 上下文组件空库的审计迁移前置；仅作用于本轮登记的 cc_test 随机库。

原服务 dianping_intent 不动；测试命名空间替换有单独摘要，不能作为生产迁移修改。
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from tests.knowledge.private_mysql import ROOT, MYSQL_BIN


def main():
    """核对固定端口与随机测试库，依次运行原迁移并保留每个退出码，不手写替代表结构。"""
    result_path=ROOT/'context-schema-r1.json'
    if result_path.exists():
        raise RuntimeError('已有迁移证据，禁止覆盖')
    selection=json.loads((ROOT/'clean-database-r1-selection.json').read_text('utf-8'))
    database=selection['database']
    if selection['port']!=19336 or re.fullmatch(r'cc_test_[0-9a-f]{32}',database) is None:
        raise RuntimeError('组件库身份无效')
    private=json.loads((ROOT/'mysql-private.json').read_text('utf-8'))
    environment=dict(os.environ,MYSQL_PWD=private['password'])
    records=[]
    for name in ('001_create_dianping_intent.sql','002_extend_intent_audit.sql','003_single_label_audit.sql','005_context_audit_reference.sql'):
        source=Path('database/schema')/name
        original=source.read_bytes()
        # 只替换测试库命名空间，记录前后摘要；其它SQL、类型和索引继续使用仓库原迁移。
        script=('USE '+database+';\n'+original.decode('utf-8').replace('dianping_intent',database)).encode('utf-8')
        output=subprocess.run([str(MYSQL_BIN/'mysql.exe'),'--protocol=TCP','-h127.0.0.1','-P19336',
                               '-u'+private['username'],'--default-character-set=utf8mb4'],
                              input=script,env=environment,capture_output=True,timeout=30)
        (ROOT/('context-schema-r1-'+name+'.log')).write_bytes(output.stdout+output.stderr)
        records.append(dict(name=name,original_sha256=hashlib.sha256(original).hexdigest(),
                            isolated_sha256=hashlib.sha256(script).hexdigest(),exit_code=output.returncode))
        result_path.write_text(json.dumps(dict(database=database,port=19336,steps=records),ensure_ascii=False,indent=2),'utf-8')
        if output.returncode:
            return output.returncode
    print(json.dumps(dict(migrations=len(records),exit_code=0)))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
