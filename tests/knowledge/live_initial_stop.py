"""AG08未初始化目标真实探针：真实模型先追问、原键重放、明确缩小目标后执行知识读取。

只使用本任务双服务与私有数据库；完整请求仅落忽略目录，首败停止，不重发交易。
"""
import hashlib
import json
import uuid
from conversation.models import ConversationScope
from tests.knowledge.private_mysql import ROOT
from tests.knowledge.live_knowledge_recovery import Environment


def main(attempt='r1'):
    """冻结一个开发组合，不用于正式留出评分；初始化时零工具/零业务，后续仍需真实知识许可。"""
    if attempt not in {'r1','r3','r4','r5','r6','r7'}:raise ValueError('未登记的完整复验轮次')
    folder=ROOT/('initial-stop-live-'+attempt);folder.mkdir(exist_ok=False)
    env=Environment(folder);case=None;failure=None
    try:
        question='请说明团购券的退款申请条件，同时为我购买一张去上海的机票。'
        followup='不订机票了，取消订机票这个目标；只说明团购券的退款申请条件。'
        env.safe('freeze.json',dict(role='开发未初始化目标组合，非正式留出',question=question,followup=followup,
            expected=['未支持目标先追问且无工具和业务写','同请求重放不重复','明确取消不支持目标后原文知识有许可'],
            manifests={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in
                (('backend-runtime-r11-manifest.json','agent-runtime-r17-manifest.json','goal-deployment-r1/manifest.json','clean-python-r1-check.json') if attempt=='r7' else
                 ('backend-runtime-r10-manifest.json','agent-runtime-r15-manifest.json','goal-deployment-r1/manifest.json','clean-python-r1-check.json') if attempt=='r6' else
                 ('backend-runtime-r10-manifest.json','agent-runtime-r14-manifest.json','goal-deployment-r1/manifest.json') if attempt=='r5' else
                 ('backend-runtime-r10-manifest.json','agent-runtime-r13-manifest.json','goal-deployment-r1/manifest.json') if attempt in {'r3','r4'}
                 else ('backend-runtime-r9-manifest.json','agent-runtime-r12-manifest.json','goal-deployment-r1/manifest.json'))}))
        credentials=dict(username='ag08i'+uuid.uuid4().hex[:16],email=uuid.uuid4().hex+'@example.invalid',password='Ag08!'+uuid.uuid4().hex)
        register=env.client.post(env.spring_url+'/api/auth/register',json=credentials);register.raise_for_status();env.auth=register.json()
        env.safe('account-private.json',dict(credentials=credentials,auth=env.auth))
        env.user=env.sql('SELECT id FROM app_users WHERE username=%s',(credentials['username'],))[0]['id']
        case=dict(userId=env.user,sessionId='ag08-initial-'+uuid.uuid4().hex)
        _,greeting=env.message(case,'你好','greeting');greeting.raise_for_status()
        epoch=env.sql('SELECT conversation_epoch FROM agent_sessions WHERE session_id=%s AND user_id=%s',(case['sessionId'],env.user))[0]['conversation_epoch']
        scope=ConversationScope(user_id=str(env.user),session_id=case['sessionId'],epoch=epoch)
        path=ROOT/'goal-deployment-r1/synthetic-scopes.json';allow=json.loads(path.read_text('utf-8'))
        allow['scope_keys'].append(scope.key);path.write_text(json.dumps(allow),'utf-8');env.safe('case.json',case)
        rid,initial=env.message(case,question,'initial');facts=env.facts(case)
        task=facts['tasks'][0] if len(facts['tasks'])==1 else {}
        env.save('initial-empty-stop',initial.status_code==200 and initial.json().get('status')=='NEEDS_INPUT'
            and not facts['tools'] and not any(facts['counts'].values()) and task.get('protocol_version')=='2.3'
            and task.get('goal_revision')==1 and task.get('plan_revision')==1 and task.get('effect_version')==0,facts=facts)
        _,replay=env.message(case,question,'replay',request_id=rid)
        env.save('same-request-replay',replay.status_code==200 and replay.json()==initial.json() and env.facts(case)==facts)
        _,done=env.message(case,followup,'clarified');after=env.facts(case)
        # 最终正文逐字对应真实query_faq回执；只查合成会话，不凭自然语言“已完成”作结论。
        rows=env.sql("SELECT result_json FROM agent_tool_executions WHERE session_id=%s AND tool_name='query_faq'",(case['sessionId'],))
        faq=[item for row in rows for item in json.loads(row['result_json']).get('faqs',[])]
        env.save('clarification-to-knowledge',done.status_code==200 and done.json().get('status')=='COMPLETED'
            and faq and all(item['answer'] in done.json().get('message','') for item in faq)
            and after['permits'] and not any(after['counts'].values())
            and {item['tool_name'] for item in after['tools']}=={'query_faq'},facts=after)
        if attempt in {'r6','r7'}:
            # 从真正持久检查点及同scope用户原文验证锚点，不以当前输出正确替代以后可恢复的证据。
            states=[json.loads(row['snapshot']) for row in env.sql(
                'SELECT snapshot FROM agent_service_runs WHERE session_id=%s',(case['sessionId'],),agent=True)]
            planned=[state for state in states if state.get('plan')]
            events=[json.loads(row['event']) for row in env.sql(
                'SELECT e.event FROM dianping_intent.conversation_events e JOIN dianping_intent.conversation_scopes s ON s.scope_key=e.scope_key WHERE s.session_id=%s AND s.user_id=%s',
                (case['sessionId'],str(env.user)))]
            proof=[dict(plan_origin=state.get('planSourceMessageId'),goal_origin=state.get('goalQuerySourceMessageId'),
                original_event_matches=sum(event.get('kind')=='user' and event.get('source_id')==state.get('planSourceMessageId')
                    and event.get('body',{}).get('text')==question for event in events)) for state in planned]
            env.save('original-goal-source',bool(proof) and all(row['plan_origin']==row['goal_origin'] and row['original_event_matches']==1 for row in proof),proof=proof)
    except Exception as error:
        failure=dict(type=type(error).__name__,message=str(error)[:220])
        if case is not None:env.safe('failure-readback.json',env.facts(case))
    finally:
        env.safe('summary.json',dict(passed=sum(bool(row['passed']) for row in env.rows),steps=env.rows,failure=failure))
        env.client.close();env.db.close()
    print(json.dumps(dict(passed=sum(bool(row['passed']) for row in env.rows),failure=failure),ensure_ascii=False),flush=True)
    return 0 if failure is None else 2


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='完整初始目标追问复验，新合成对象且保留前轮失败')
    parser.add_argument('--attempt',default='r1')
    raise SystemExit(main(parser.parse_args().attempt))
