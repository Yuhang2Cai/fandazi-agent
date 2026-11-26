"""AG08已建单后的知识与支付恢复组合：真实模型/工具、旧确认失效和原订单唯一支付。

每次使用新合成账号，失败即停止依赖步骤并回读原对象；不会为验证未知写重新发起购买。
"""
import hashlib
import json
import uuid
from conversation.models import ConversationScope
from tests.knowledge.private_mysql import ROOT
from tests.knowledge.live_knowledge_recovery import Environment
from tests.task_live_chain_support import command, confirmation


def main(attempt='r1'):
    """固定开发链逐步执行；完整凭据/准备响应仅写忽略目录，报告只记录安全事实。"""
    if attempt not in {'r1','r2','r3','r4','r5','r6','r7'}:raise ValueError('未登记诊断轮次')
    folder=ROOT/('partial-write-recovery-'+attempt);folder.mkdir(exist_ok=False)
    e=Environment(folder);case=None;failure=None
    try:
        e.client.get('http://127.0.0.1:19391/internal/v2/health',timeout=5).raise_for_status()
        e.safe('freeze.json',dict(role='开发部分成功恢复，非正式质量',observer=attempt in {'r2','r3'},expected=['先准备不写','确认仅建单等待支付','暂停恢复不重建',
            '旧支付确认拒绝','重新准备原订单','确认仅支付原订单','完整知识许可','重放不重复'],
            manifests={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in
                (['backend-runtime-r11-manifest.json','agent-runtime-r17-manifest.json','goal-deployment-r1/manifest.json','clean-python-r1-check.json'] if attempt=='r7' else
                 ['backend-runtime-r7-manifest.json','agent-runtime-r10-manifest.json' if attempt=='r6' else 'agent-runtime-r9-manifest.json' if attempt=='r5' else 'agent-runtime-r8-manifest.json','goal-deployment-r1/manifest.json'] if attempt in {'r4','r5','r6'} else
                 ['backend-runtime-r6-manifest.json','agent-runtime-r7-manifest.json' if attempt=='r3' else 'agent-runtime-r6-manifest.json','goal-deployment-r1/manifest.json'])}))
        unique=uuid.uuid4().hex[:16]
        credentials=dict(username='ag08p'+unique,email='ag08p'+unique+'@example.invalid',password='Ag08!'+uuid.uuid4().hex)
        register=e.client.post(e.spring_url+'/api/auth/register',json=credentials);register.raise_for_status();e.auth=register.json()
        e.safe('account-private.json',dict(credentials=credentials,auth=e.auth))
        e.user=e.sql('SELECT id FROM app_users WHERE username=%s',(credentials['username'],))[0]['id']
        case=dict(userId=e.user,sessionId='ag08-partial-'+uuid.uuid4().hex)
        _,greeting=e.message(case,'你好','greeting');greeting.raise_for_status()
        epoch=e.sql('SELECT conversation_epoch FROM agent_sessions WHERE session_id=%s AND user_id=%s',(case['sessionId'],e.user))[0]['conversation_epoch']
        scope=ConversationScope(user_id=str(e.user),session_id=case['sessionId'],epoch=epoch)
        allow_path=ROOT/'goal-deployment-r1/synthetic-scopes.json';allow=json.loads(allow_path.read_text('utf-8'))
        allow['scope_keys'].append(scope.key);allow_path.write_text(json.dumps(allow),'utf-8')
        deal=e.sql('SELECT public_id FROM deal_packages WHERE active=TRUE AND inventory>0 AND valid_to>=CURRENT_DATE ORDER BY id LIMIT 1')[0]['public_id']
        e.safe('case.json',dict(**case,dealId=deal))
        _,initial=e.message(case,'先说明购买团购的一般流程，另外购买套餐'+deal+'，数量1份，然后进行模拟支付。','initial')
        facts=e.facts(case)
        e.save('initial',initial.status_code==200 and initial.json().get('status')=='AWAITING_CONFIRMATION' and facts['counts']['orders']==0,facts=facts)
        purchase=confirmation(e,case,initial.json())
        _,created=e.message(case,'确认购买','create',confirmation=purchase)
        facts=e.facts(case)
        e.save('created-wait-payment',created.status_code==200 and created.json().get('status')=='AWAITING_CONFIRMATION'
            and facts['counts']==dict(orders=1,refunds=0,complaints=0) and facts['orders'][0]['status']=='PENDING_PAYMENT',facts=facts)
        original_order=facts['orders'][0]['public_id'];old=confirmation(e,case,created.json());task=e.directory(case)['currentTask']
        e.save('pause',command(e,case,'pause').json()['state']=='committed',facts=e.facts(case))
        e.save('resume',command(e,case,'resume',task['conversationTaskId']).json()['state']=='committed',facts=e.facts(case))
        # r5修正为公开网关已支持的确认文案；r1—r4原始失败输入保持可追溯。
        payment_text='确认支付' if attempt in {'r5','r6','r7'} else '确认模拟支付'
        _,stale=e.message(case,payment_text,'stale',confirmation=old)
        e.save('stale-denied',stale.status_code==409 and e.facts(case)['orders']==facts['orders'],http=stale.status_code)
        _,renewed=e.message(case,'重新准备剩余的支付确认','renew')
        e.save('renew-original-order',renewed.status_code==200 and renewed.json().get('status')=='AWAITING_CONFIRMATION'
            and e.facts(case)['orders']==facts['orders'],facts=e.facts(case))
        payment=confirmation(e,case,renewed.json())
        rid,paid=e.message(case,payment_text,'pay',confirmation=payment)
        after=e.facts(case)
        faq=e.sql("SELECT result_json FROM agent_tool_executions WHERE session_id=%s AND tool_name='query_faq' ORDER BY created_at DESC LIMIT 1",(case['sessionId'],))
        answers=json.loads(faq[0]['result_json'])['faqs'] if faq else []
        writes=[row for row in after['tools'] if row['tool_name'] in {'create_group_buy_order','pay_mock_order'}]
        e.save('paid-original-once',paid.status_code==200 and paid.json().get('status')=='COMPLETED'
            and after['counts']==dict(orders=1,refunds=0,complaints=0) and after['orders'][0]['public_id']==original_order
            and after['orders'][0]['status']=='PAID' and len(writes)==2
            and bool(answers) and all(row['answer'] in paid.json().get('message','') for row in answers) and bool(after['permits']),facts=after)
        _,replayed=e.message(case,payment_text,'replay',request_id=rid,confirmation=payment)
        final=e.facts(case)
        e.save('replay-once',replayed.status_code==200 and replayed.json().get('status')=='COMPLETED'
            and final['orders']==after['orders'] and final['tools']==after['tools'],facts=final)
    except Exception as error:
        failure=dict(type=type(error).__name__,message=str(error)[:300])
        if case is not None:
            try:e.safe('failure-readback.json',e.facts(case))
            except Exception as read_error:failure['readback_error']=type(read_error).__name__
    finally:
        e.safe('summary.json',dict(passed=sum(row['passed'] for row in e.rows),steps=e.rows,failure=failure))
        e.client.close();e.db.close()
    print(json.dumps(dict(passed=sum(row['passed'] for row in e.rows),failure=failure),ensure_ascii=False))
    return 0 if failure is None else 2


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='真实部分写恢复，逐轮保留原失败')
    parser.add_argument('--attempt',default='r1')
    raise SystemExit(main(parser.parse_args().attempt))
