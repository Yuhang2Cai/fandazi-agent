"""接续原AG08购买停点：明确请求重新准备，不重发原购买，也不改变原失败证据。"""
import hashlib
import json
from tests.knowledge.live_knowledge_recovery import Environment
from tests.knowledge.private_mysql import ROOT
from tests.task_live_chain_support import confirmation


def main(attempt='r3'):
    """在原会话核验零订单后推进重新确认、唯一提交和原请求重放，任何失败保存原回读。"""
    if attempt not in {'r3','r4'}:raise ValueError('未登记轮次')
    original=ROOT/'knowledge-recovery-r2';folder=ROOT/('knowledge-recovery-'+attempt);folder.mkdir(exist_ok=False)
    e=Environment(folder);failure=None
    case=json.loads((original/'case.json').read_text('utf-8'));e.user=case['userId']
    try:
        private=json.loads((original/'account-private.json').read_text('utf-8'))
        login=e.client.post(e.spring_url+'/api/auth/login',json={key:private['credentials'][key] for key in ['username','password']})
        login.raise_for_status();e.auth=login.json();e.safe('login-private.json',e.auth)
        facts=e.facts(case)
        e.safe('freeze.json',dict(previous='knowledge-recovery-r2',previous_summary_sha256=hashlib.sha256((original/'summary.json').read_bytes()).hexdigest(),
            expected='同任务重新准备后知识重验；只建一笔PENDING_PAYMENT订单、不支付；重复原请求不增加工具或订单',
            correction='继续是查看当前停点，重新准备才刷新凭证；订单未支付状态按原领域枚举PENDING_PAYMENT，不是UNPAID',
            manifests={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in ['backend-runtime-r4-manifest.json','agent-runtime-r4-manifest.json']}))
        previous=json.loads((original/'failure-readback.json').read_text('utf-8'))
        e.save('original-scope-unchanged',facts==previous and facts['counts']==dict(orders=0,refunds=0,complaints=0),facts=facts)
        _,response=e.message(case,'重新准备剩余的购买确认','refresh')
        result=response.json();after=e.facts(case)
        e.save('refresh',response.status_code==200 and result.get('status')=='AWAITING_CONFIRMATION'
            and after['counts']==facts['counts'] and after['tasks'][0]['conversation_task_id']==facts['tasks'][0]['conversation_task_id'],facts=after)
        current=confirmation(e,case,result)
        rid,committed=e.message(case,'确认购买','commit',confirmation=current)
        facts=e.facts(case)
        faq=e.sql("SELECT result_json FROM agent_tool_executions WHERE session_id=%s AND tool_name='query_faq' ORDER BY created_at DESC LIMIT 1",(case['sessionId'],))
        answers=json.loads(faq[0]['result_json'])['faqs'] if faq else []
        e.save('commit-once',committed.status_code==200 and committed.json().get('status')=='COMPLETED'
            and facts['counts']==dict(orders=1,refunds=0,complaints=0) and facts['orders'][0]['status']=='PENDING_PAYMENT'
            and bool(answers) and all(row['answer'] in committed.json().get('message','') for row in answers) and bool(facts['permits']),facts=facts)
        _,replay=e.message(case,'确认购买','replay',request_id=rid,confirmation=current)
        after=e.facts(case)
        e.save('replay-once',replay.status_code==200 and replay.json().get('status')=='COMPLETED'
            and facts['orders']==after['orders'] and facts['tools']==after['tools'],facts=after)
    except Exception as error:
        failure=dict(type=type(error).__name__,message=str(error)[:300])
        try:e.safe('failure-readback.json',e.facts(case))
        except Exception as read_error:failure['readback_error']=type(read_error).__name__
    finally:
        e.safe('summary.json',dict(passed=sum(row['passed'] for row in e.rows),steps=e.rows,failure=failure));e.client.close();e.db.close()
    print(json.dumps(dict(failure=failure,passed=sum(row['passed'] for row in e.rows)),ensure_ascii=False))
    return 0 if failure is None else 2


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='从原停点接续，保持失败证据')
    parser.add_argument('--attempt',default='r3')
    raise SystemExit(main(parser.parse_args().attempt))
