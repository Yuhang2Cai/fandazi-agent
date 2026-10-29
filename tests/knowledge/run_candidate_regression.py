"""AG08候选阶段回归：复用已核测试集合，补入新知识测试，开启本任务真实MySQL组件。

这不是在线模型/Android/正式性能的替代；所有原始退出码、跳过和首次失败原样保存。
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tests.knowledge.private_mysql import ROOT


def main(attempt='r3'):
    """按登记轮次独占证据，核对私有数据库，再运行既有集合和全部知识测试。"""
    if attempt not in {'r3','r4','r5','r6','r7','r8'}:raise ValueError('候选回归轮次未登记')
    repository=Path(__file__).resolve().parents[2]
    old=json.loads((ROOT/'clean-regression-r1-selection.json').read_text('utf-8'))
    files=sorted({name.replace('\\','/') for name in old['selected']}|
        {p.relative_to(repository).as_posix() for p in (repository/'tests/knowledge').glob('test_*.py')})
    private=ROOT/'goal-component-private.json';config=json.loads(private.read_text('utf-8'))
    db=json.loads((ROOT/'clean-database-r1-selection.json').read_text('utf-8'))
    if config['port']!=19336 or db['port']!=19336 or not db['database'].startswith('cc_test_'):
        raise RuntimeError('私有组件数据库身份不符')
    # 每次候选变化都写新前缀与新pytest临时目录，绝不覆盖或拼接早先的通过/失败。
    prefix=ROOT/('candidate-regression-'+attempt)
    with prefix.with_suffix('.json').open('x',encoding='utf-8') as output:
        json.dump(dict(role='阶段完整组件回归，在线及正式评测单列',files=files,excluded_online=old['excluded_online'],
            hashes={name:hashlib.sha256((repository/name).read_bytes()).hexdigest() for name in files},
            database=db['database'],port=19336),output,ensure_ascii=False,indent=2)
    environment=dict(os.environ,PYTHONUTF8='1',AG03_TASK_MYSQL_CONFIG=str(private),AG03_TASK_MYSQL_PORT='19336',
        AG04_GOAL_MYSQL_CONFIG=str(private),CONTEXT_TEST_MYSQL_ENV=str(ROOT/'context-component-private.env'),
        CONTEXT_TEST_MYSQL_DATABASE=db['database'],MOBILE_PROJECT_ROOT='D:/project/phone-agent/.worktrees/codex/ag08-knowledge-qa')
    command=[sys.executable,'-m','pytest',*files,'-q','--basetemp='+str(ROOT/('pytest-candidate-regression-'+attempt)),
        '--junitxml='+str(prefix.with_suffix('.xml'))]
    with prefix.with_suffix('.log').open('xb') as log:
        result=subprocess.run(command,env=environment,cwd=repository,stdout=log,stderr=subprocess.STDOUT,timeout=1800)
    with (ROOT/('candidate-regression-'+attempt+'-exit.json')).open('x',encoding='utf-8') as output:
        json.dump(dict(exit_code=result.returncode,files=len(files)),output)
    print(json.dumps(dict(exit_code=result.returncode,files=len(files))))
    return result.returncode


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='运行AG08精确候选Python回归，不覆盖历史轮次')
    parser.add_argument('--attempt',default='r3',choices=['r3','r4','r5','r6','r7','r8'])
    args=parser.parse_args();raise SystemExit(main(args.attempt))
