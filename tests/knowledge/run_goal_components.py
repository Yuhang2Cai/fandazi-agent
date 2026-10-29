"""AG08真实MySQL协调组件回归：仅使用19336私有实例，凭据不打印，原失败日志不覆盖。"""
import json
import os
from pathlib import Path
import subprocess
import sys
from tests.knowledge.private_mysql import ROOT


def main(attempt='r3'):
    """生成本任务忽略目录内的测试凭据，顺序运行指定影响集并返回真实退出码。"""
    private=json.loads((ROOT/'mysql-private.json').read_text('utf-8'))
    config=ROOT/'goal-component-private.json'
    # 已存在时先核验身份而非覆盖，防止把后续轮次悄悄切换到别的数据库。
    expected=dict(user=private['username'],password=private['password'],port=19336)
    if config.exists():
        if json.loads(config.read_text('utf-8'))!=expected:raise RuntimeError('私有数据库身份变化')
    else:
        with config.open('x',encoding='utf-8') as stream:json.dump(expected,stream)
    environment=dict(os.environ,PYTHONUTF8='1',AG03_TASK_MYSQL_CONFIG=str(config),AG03_TASK_MYSQL_PORT='19336')
    if attempt not in {'r2','r3'}:raise ValueError('未登记的组件轮次')
    target=ROOT/('goal-action-green-'+attempt+'.log')
    cases=['tests/knowledge/test_goal_tool_scope.py','tests/knowledge/test_answer_consumers.py',
           'tests/test_spring_tool_client.py','tests/test_goal_runtime.py','tests/test_agent_service_dag.py',
           'tests/test_task_execution_fence.py','tests/test_task_write_reconciliation.py']
    with target.open('xb') as output:
        result=subprocess.run([sys.executable,'-m','pytest',*cases,'-q','--basetemp='+str(ROOT/('pytest-goal-action-green-'+attempt))],
            env=environment,cwd=Path(__file__).resolve().parents[2],stdout=output,stderr=subprocess.STDOUT)
    print(json.dumps(dict(exit_code=result.returncode,log=str(target),database_port=19336)))
    return result.returncode


if __name__=='__main__':
    raise SystemExit(main())
