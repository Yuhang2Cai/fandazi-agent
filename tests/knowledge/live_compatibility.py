"""AG08 固定旧新配对的真实公开链：模型/工具均使用当前已核身份的私有进程。

仅覆盖旧公开消息协议，不将单场景通过扩张成旧版2.3或任意二进制回滚支持。
原始失败及工具账本保留，拒绝缺能力属于安全门控通过，不算知识回答成功。
"""
import hashlib
import json
import time
import uuid
from pathlib import Path

from tests.knowledge.live_knowledge_recovery import Environment
from tests.knowledge.private_mysql import ROOT


def main(pair):
    """先验证实际进程配置和源码身份，再用独立合成账号调用既有公开消息接口。"""
    declarations={
        'old-agent-new-spring':('r22','r14','compatibility-old-agent-r2','backend-runtime-r10'),
        'new-agent-old-spring':('r23','r17','agent-runtime-r14','compatibility-old-spring-r2'),
        'new-agent-new-spring':('r23','r16','agent-runtime-r14','backend-runtime-r10'),
        # 干净依赖和同步累计截止的新候选必须另留真实模型证据，不覆盖旧环境配对结果。
        'clean-agent-new-spring':('r25','r16','agent-runtime-r16','backend-runtime-r10'),
        'cancel-fixed-production':('r28','r18','agent-runtime-r17','backend-runtime-r11')}
    agent,spring,source,backend=declarations[pair]
    folder=ROOT/('compatibility-'+pair+'-r1');folder.mkdir(exist_ok=False)
    env=Environment(folder);failure=None;case=None
    try:
        import psutil
        ai=json.loads((ROOT/('agent-process-'+agent+'.json')).read_text('utf-8'))
        si=json.loads((ROOT/('spring-process-'+spring+'.json')).read_text('utf-8'))
        for row,key in ((ai,'create_time'),(si,'createdAt')):
            if abs(psutil.Process(row['pid']).create_time()-row[key])>.01:raise RuntimeError('进程身份不符')
        health=env.client.get('http://127.0.0.1:19391/internal/v2/health');health.raise_for_status()
        if Path(health.json()['sourceRoot']).resolve()!=(ROOT/source).resolve():raise RuntimeError('Agent版本不符')
        if not Path(si['jar']).is_relative_to(ROOT/backend):raise RuntimeError('Spring版本不符')
        if hashlib.sha256(Path(si['jar']).read_bytes()).hexdigest()!=si['jarSha256']:raise RuntimeError('JAR已变化')
        env.safe('freeze.json',dict(pair=pair,agent_identity=ai,spring_identity=si,
            role='真实V1公开链兼容，非正式质量/性能',question='如何购买团购？',
            expected='完整原文与当前许可' if pair!='new-agent-old-spring' else '缺能力明确拒绝，不交付旧FAQ',
            driver_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()))
        credentials=dict(username='ag08v'+uuid.uuid4().hex[:16],email=uuid.uuid4().hex+'@example.invalid',password='Ag08!'+uuid.uuid4().hex)
        response=env.client.post(env.spring_url+'/api/auth/register',json=credentials);response.raise_for_status();env.auth=response.json()
        env.safe('account-private.json',dict(credentials=credentials,auth=env.auth))
        env.user=env.sql('SELECT id FROM app_users WHERE username=%s',(credentials['username'],))[0]['id']
        case=dict(userId=env.user,sessionId='ag08-compat-'+uuid.uuid4().hex);env.safe('case.json',case)
        request=dict(text='如何购买团购？',mode='CONFIRM',clientMessageKey=uuid.uuid4().hex)
        started=time.monotonic()
        response=env.client.post(env.spring_url+'/api/agent/sessions/'+case['sessionId']+'/messages',
            headers=env.headers(env.user),json=request)
        result=response.json();elapsed=round((time.monotonic()-started)*1000,2)
        env.safe('message-private.json',dict(request=request,http=response.status_code,response=result))
        facts=env.facts(case)
        tools=env.sql("SELECT result_json FROM agent_tool_executions WHERE session_id=%s AND tool_name='query_faq'",(case['sessionId'],))
        faqs=[item for row in tools for item in json.loads(row['result_json']).get('faqs',[])]
        public=json.dumps(result,ensure_ascii=False)
        if pair=='new-agent-old-spring':
            # HTTP200错误信封仍是拒绝；只有原工具已返回FAQ但公开出口没有泄漏才验证到能力门控。
            passed=(result.get('status')=='FAILED' and faqs and not facts['permits']
                and all(item['answer'] not in public for item in faqs))
        else:
            passed=(response.status_code==200 and result.get('status')=='COMPLETED' and faqs and facts['permits']
                and all(item['answer'] in result.get('message','') for item in faqs)
                and all('版本' in item['answer'] and '帮助中心' in item['answer'] for item in faqs))
        env.save('public-knowledge-boundary',bool(passed and not any(facts['counts'].values())),
            http=response.status_code,status=result.get('status'),elapsed_ms=elapsed,facts=facts,
            public_message=result.get('message'),tool_faq_count=len(faqs))
    except Exception as error:
        failure=dict(type=type(error).__name__,message=str(error)[:180])
        if case is not None:env.safe('failure-readback.json',env.facts(case))
    finally:
        env.safe('summary.json',dict(pair=pair,passed=sum(row['passed'] for row in env.rows),steps=env.rows,failure=failure))
        env.client.close();env.db.close()
    print(json.dumps(dict(pair=pair,passed=sum(row['passed'] for row in env.rows),failure=failure),ensure_ascii=False))
    return 0 if failure is None else 2


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='逐配对验证真实版本边界，不同时启动重复服务')
    parser.add_argument('pair',choices=['old-agent-new-spring','new-agent-old-spring','new-agent-new-spring','clean-agent-new-spring','cancel-fixed-production'])
    raise SystemExit(main(parser.parse_args().pair))
