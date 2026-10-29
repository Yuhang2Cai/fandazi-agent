"""AG08目标协议前置：只复制既有通过质量门控的公开证据与无密钥配置到本任务隔离快照。"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import yaml
from tests.knowledge.private_mysql import ROOT


def main():
    """保持原预算及原质量结果，开启本地合成部署；禁止改摘要、伪造通过或读取共享凭据。"""
    source=Path(__file__).resolve().parents[2]
    destination=ROOT/'agent-runtime-r3'
    output=ROOT/'goal-deployment-r1'
    output.mkdir(exist_ok=False)
    approved=Path('C:/Users/caid0/.codex/worktrees/ag06-latency-resources/-Demo-master/.runtime/acceptance/ag07-operations/ag07-08/private/context-config.yaml')
    context=yaml.safe_load(approved.read_text('utf-8'))
    if set(context)!=set(yaml.safe_load((source/'config/conversation_context.yaml').read_text('utf-8'))):
        raise ValueError('原合成配置结构与候选不一致')
    reference=context['quality']['release_ref']
    release=json.loads((source/reference).read_text('utf-8'))
    # 已运行快照不改任何既有字节；只补齐原快照排除的、运行门控实际依赖的公开证据。
    names=set(release['files'])|{reference,'tests/run_context_coreference_evaluation.py'}
    supplemented={}
    for name in sorted(names):
        original=(source/name).resolve();target=(destination/name).resolve()
        if not original.is_relative_to(source) or not target.is_relative_to(destination):raise ValueError('证据引用越界')
        content=original.read_bytes();digest=hashlib.sha256(content).hexdigest()
        if name in release['files'] and digest!=release['files'][name]:raise ValueError('原质量证据漂移')
        if target.exists():
            if target.read_bytes()!=content:raise ValueError('隔离候选已有文件不同，禁止替换')
        else:
            target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(original,target)
        supplemented[name]=digest
    for label,value in [('context',context),('task',yaml.safe_load((source/'config/task_lifecycle.yaml').read_text('utf-8'))),
                        ('goal',yaml.safe_load((source/'config/goal_recovery.yaml').read_text('utf-8')))]:
        if label=='task':value['task_lifecycle']['enabled']=True
        if label=='goal':value['goal_recovery']['enabled']=True
        (output/(label+'-config.yaml')).write_text('# AG08私有合成验收配置，不改变共享部署或原预算。\n'+yaml.safe_dump(value,allow_unicode=True,sort_keys=False),'utf-8')
    (output/'synthetic-scopes.json').write_text(json.dumps(dict(purpose='cc10_synthetic_only',
        database=dict(host='127.0.0.1',port=19336,name='dianping_intent'),scope_keys=[])),'utf-8')
    environment=dict(os.environ,PYTHONUTF8='1',CONVERSATION_SYNTHETIC_ONLY='1',
        CONVERSATION_CONTEXT_CONFIG=str(output/'context-config.yaml'),TASK_LIFECYCLE_CONFIG=str(output/'task-config.yaml'),
        GOAL_RECOVERY_CONFIG=str(output/'goal-config.yaml'),PYTHONPATH=str(destination))
    # 启动前用真实配置加载器重新校验原源码/样本/模型预算，任何失败都在服务切换前保存。
    command=[sys.executable,'-c','from conversation.settings import load_settings; from conversation.task_settings import load_task_settings; from goals.settings import load_goal_settings; s=load_settings(); assert load_task_settings(s)["task_lifecycle"]["enabled"]; assert load_goal_settings()["goal_recovery"]["enabled"]; print("verified")']
    result=subprocess.run(command,cwd=destination,env=environment,capture_output=True,timeout=30)
    (output/'preflight.log').write_bytes(result.stdout+result.stderr)
    manifest=dict(original_config=str(approved),original_config_sha256=hashlib.sha256(approved.read_bytes()).hexdigest(),
        supplemented=supplemented,exit_code=result.returncode,
        model=context['budget']['profiles']['coreference']['model'],
        config_sha256={path.name:hashlib.sha256(path.read_bytes()).hexdigest() for path in output.glob('*.yaml')})
    (output/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),'utf-8')
    print(json.dumps(dict(exit_code=result.returncode,public_files=len(supplemented),directory=str(output))))
    return result.returncode


if __name__=='__main__':
    raise SystemExit(main())
