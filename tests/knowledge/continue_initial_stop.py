"""AG08初始追问原会话复验：保留首次失败，修复后只重放原键，再明确缩小为知识读取。

使用原合成用户、原会话和原请求身份；不重新提交机票目标，不发起任何交易确认。
"""
import hashlib
import json
from tests.knowledge.live_knowledge_recovery import Environment
from tests.knowledge.private_mysql import ROOT


def main():
    """验证原追问逐字段恢复及后续真实知识链；每步落证据，失败立即保存原对象回读。"""
    original=ROOT/'initial-stop-live-r1'
    folder=ROOT/'initial-stop-live-r2';folder.mkdir(exist_ok=False)
    env=Environment(folder);failure=None
    case=json.loads((original/'case.json').read_text('utf-8'));env.user=case['userId']
    try:
        # 先恢复认证并核对原权威状态，不能把环境变化或其他轮次结果拼到原失败上。
        private=json.loads((original/'account-private.json').read_text('utf-8'))
        login=env.client.post(env.spring_url+'/api/auth/login',json={key:private['credentials'][key] for key in ('username','password')})
        login.raise_for_status();env.auth=login.json();env.safe('login-private.json',env.auth)
        env.safe('freeze.json',dict(previous='initial-stop-live-r1',
            previous_summary_sha256=hashlib.sha256((original/'summary.json').read_bytes()).hexdigest(),
            expected=['原对象事实不变','原键重放公开响应完整相等','明确缩小目标后完整知识和许可且零业务写'],
            reuse='Agent运行源码r12和私有数据库未改；仅替换Spring公开终态映射，原失败不覆盖',
            manifests={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in
                ('backend-runtime-r10-manifest.json','agent-runtime-r12-manifest.json')}))
        facts=env.facts(case);previous=json.loads((original/'failure-readback.json').read_text('utf-8'))
        env.save('original-scope-unchanged',facts==previous and not facts['tools'] and not any(facts['counts'].values()),facts=facts)
        initial=json.loads((original/'initial-private.json').read_text('utf-8'))
        request=initial['request']
        _,replay=env.message(case,request['text'],'replay',request_id=request['requestId'])
        env.save('same-request-public-replay',replay.status_code==200 and replay.json()==initial['response'] and env.facts(case)==facts)
        # 用户明确移除未支持目标后才执行下一轮；所有答案逐字核对真实工具回执与交付许可。
        followup=json.loads((original/'freeze.json').read_text('utf-8'))['followup']
        _,done=env.message(case,followup,'clarified');after=env.facts(case)
        rows=env.sql("SELECT result_json FROM agent_tool_executions WHERE session_id=%s AND tool_name='query_faq'",(case['sessionId'],))
        faq=[item for row in rows for item in json.loads(row['result_json']).get('faqs',[])]
        env.save('clarification-to-knowledge',done.status_code==200 and done.json().get('status')=='COMPLETED'
            and bool(faq) and all(item['answer'] in done.json().get('message','') for item in faq)
            and bool(after['permits']) and not any(after['counts'].values())
            and {item['tool_name'] for item in after['tools']}=={'query_faq'},facts=after)
    except Exception as error:
        failure=dict(type=type(error).__name__,message=str(error)[:220])
        env.safe('failure-readback.json',env.facts(case))
    finally:
        env.safe('summary.json',dict(passed=sum(bool(row['passed']) for row in env.rows),steps=env.rows,failure=failure))
        env.client.close();env.db.close()
    print(json.dumps(dict(passed=sum(bool(row['passed']) for row in env.rows),failure=failure),ensure_ascii=False),flush=True)
    return 0 if failure is None else 2


if __name__=='__main__':raise SystemExit(main())
