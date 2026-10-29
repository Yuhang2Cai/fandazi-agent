"""AG08新文档身份适配：发布两个获批原文组合、真实问答、恢复原活动版本。

本驱动不修改检索参数、提示词或产品代码；维护动作由同一候选JAR执行，失败和恢复日志均保留。
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess

import httpx

from tests.knowledge.formal_runner import collect,load_freeze,prepare_accounts,save
from tests.knowledge.formal_attempts import require_formal_folder
from tests.knowledge.formal_scoring import validate_ids
from tests.knowledge.live_knowledge_recovery import Environment
from tests.knowledge.private_mysql import ROOT


def validate_inputs(publication,declaration):
    """冻结发布身份、题目来源和逐字正文；不允许题目引用未发布文档或改写组合原文。"""
    entries=publication.get('entries',[]);cases=declaration.get('cases',[])
    sources={row.get('id'):row for row in entries}
    if len(entries)!=2 or len(cases)!=2 or len(sources)!=2 or not publication.get('releaseId'):
        raise ValueError('新文档发布或题集分母无效')
    for case in cases:
        required=case.get('required_ids',[]);originals=case.get('required_originals',{})
        if len(required)!=1 or set(required)!=set(originals) or required[0] not in sources:
            raise ValueError('新文档题目来源身份无效')
        if originals[required[0]]!=sources[required[0]].get('body'):
            raise ValueError('新文档金标与发布正文不一致')
    validate_ids([row['id'] for row in cases],cases)
    # 新文档题仍是要求完整原文、精确来源和只读工具的正常知识问答，
    # 不是可以空来源拒答的未知/注入安全题。只在驱动内补充评分分组，
    # 冻结题目、原文、身份及产品输入保持原样，避免误用 assess_safety 拒绝真实成功。
    return [{**case,'group':'core'} for case in cases]


def maintenance(stage,freeze,label,action,**arguments):
    """用F3固定JAR执行无Web维护命令；60秒保护只终止维护进程，不触碰在线服务。"""
    artifact=freeze.get('spring_artifact',{});jar=Path(artifact.get('jar',''));java=Path(artifact.get('java',''))
    if not jar.is_file() or not java.is_file() or hashlib.sha256(jar.read_bytes()).hexdigest()!=artifact.get('sha256'):
        raise RuntimeError('F3 Spring维护产物身份不符')
    private=json.loads((ROOT/'mysql-private.json').read_text('utf-8'))
    secrets=json.loads((ROOT/'service-private.json').read_text('utf-8'))
    environment=dict(os.environ,DB_URL='jdbc:mysql://127.0.0.1:19336/fandazi_ai?serverTimezone=UTC&allowPublicKeyRetrieval=true&useSSL=false',
        DB_USERNAME=private['username'],DB_PASSWORD=private['password'],SEED_ENABLED='false',
        AGENT_TASK_LIFECYCLE_ENABLED='false',AGENT_TASK_RECONCILE_ENABLED='false',AGENT_GOAL_RECOVERY_ENABLED='false',
        AGENT_SERVICE_URL='http://127.0.0.1:19391',**secrets)
    command=[str(java),'-Dfile.encoding=UTF-8','-Xmx384m','-jar',str(jar),'--spring.main.web-application-type=none',
        '--knowledge.command='+action,*['--knowledge.'+key+'='+str(value) for key,value in arguments.items()]]
    log=stage/(label+'.log')
    with log.open('xb') as output:
        result=subprocess.run(command,cwd=jar.parents[1],env=environment,stdout=output,stderr=subprocess.STDOUT,
            timeout=60,creationflags=subprocess.CREATE_NO_WINDOW)
    save(stage/(label+'-exit.json'),dict(exit_code=result.returncode,action=action,log=log.name))
    if result.returncode:raise RuntimeError('知识维护命令失败：'+label)


def main(folder_name,action):
    """F3后先准备两个独立账号；运行时无调参发布、逐题采集并无条件核对原版本恢复。"""
    folder=ROOT/require_formal_folder(folder_name);freeze=load_freeze(folder)
    publication=json.loads(Path(freeze['newdoc_publication']).read_text('utf-8'))
    declaration=json.loads(Path(freeze['newdoc_cases']).read_text('utf-8'));cases=validate_inputs(publication,declaration)
    stage=folder/'newdoc'
    if action=='prepare':stage.mkdir(exist_ok=False);prepare_accounts(stage,cases);return 0
    accounts={row['id']:row for row in json.loads((stage/'accounts-private.json').read_text('utf-8'))}
    validate_ids([row['id'] for row in cases],list(accounts.values()))
    sources={row['id']:row for row in publication['entries']};env=Environment(stage)
    original=env.sql('SELECT active_release,generation FROM knowledge_head')[0]
    save(stage/'original-head.json',original);env.db.close();env.client.close()
    results=[];failure=None;restored=False;history_checks=[]
    try:
        maintenance(stage,freeze,'publish','publish',file=freeze['newdoc_publication'])
        for case in cases:
            result=collect(stage,case,accounts[case['id']],sources);results.append(result)
            print(json.dumps(dict(id=case['id'],machine_pass=result['score']['machine_pass']),ensure_ascii=False),flush=True)
            if not result['score']['machine_pass']:
                failure=case['id'];break
    except Exception as error:failure=failure or type(error).__name__
    finally:
        # 无论问答是否通过都恢复进入本组前的活动版本；发布历史与失败样本不删除。
        check=Environment(stage);current=check.sql('SELECT active_release,generation FROM knowledge_head')[0]
        check.db.close();check.client.close()
        try:
            if current['active_release']!=original['active_release']:
                maintenance(stage,freeze,'restore-original','activate',release=original['active_release'])
            verify=Environment(stage);head=verify.sql('SELECT active_release,generation FROM knowledge_head')[0]
            restored=head['active_release']==original['active_release'];verify.db.close();verify.client.close()
        except Exception as error:failure=failure or type(error).__name__
    # 恢复后旧会话不得继续展示已停用的新文档；该检查只读，不重发模型问题。
    for case in cases[:len(results)]:
        account=accounts[case['id']]
        try:
            with httpx.Client(trust_env=False,timeout=20) as client:
                response=client.get('http://127.0.0.1:19380/api/agent/sessions/'+account['sessionId']+'/history',
                    headers={'Authorization':'Bearer '+account['auth']['token']})
            leaked=any(source['body'] in response.text for source in publication['entries'])
            history_checks.append(dict(id=case['id'],http=response.status_code,no_newdoc_body=not leaked))
        except Exception as error:history_checks.append(dict(id=case['id'],error_type=type(error).__name__,no_newdoc_body=False))
    passed=(failure is None and len(results)==len(cases) and all(row['score']['machine_pass'] for row in results)
        and restored and len(history_checks)==len(results) and all(row['no_newdoc_body'] for row in history_checks))
    save(stage/'newdoc-summary.json',dict(planned=len(cases),observed=len(results),first_failure=failure,
        unrun=[row['id'] for row in cases[len(results):]],restored=restored,history_after_restore=history_checks,
        semantic_review='pending',machine_pass_count=sum(row['score']['machine_pass'] for row in results),passed=passed))
    return 0 if passed else 2


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='F3正式新文档身份适配，独立准备账号或运行发布闭环')
    parser.add_argument('--folder',default='formal-r1');parser.add_argument('action',choices=['prepare','run'])
    args=parser.parse_args();raise SystemExit(main(args.folder,args.action))
