"""AG08知识与模拟购买真实组合：公开确认、暂停恢复和重放；权威回读唯一订单及知识许可。

仅连接本任务19380/19336。网络调用不自动重试，故障后保存原请求身份；完整准备响应只进忽略的私有证据。
"""
import hashlib
import json
import time
import uuid
import httpx
import pymysql
from conversation.models import ConversationScope
from tests.knowledge.private_mysql import ROOT
from tests.task_live_chain_support import command, confirmation


class Environment:
    """给既有公开控制辅助函数提供本任务认证与只读数据库，不复用旧验收服务或篡改状态。"""
    spring_url='http://127.0.0.1:19380'

    def __init__(self, folder):
        """打开独占证据目录和私有数据库；凭据只用于连接，不输出。"""
        self.folder=folder;self.client=httpx.Client(trust_env=False,timeout=120);self.rows=[]
        private=json.loads((ROOT/'mysql-private.json').read_text('utf-8'))
        self.db=pymysql.connect(host='127.0.0.1',port=19336,user=private['username'],password=private['password'],
            database='fandazi_ai',autocommit=True,charset='utf8mb4',cursorclass=pymysql.cursors.DictCursor)

    def sql(self, sql, args=(), agent=False):
        """只允许SELECT；跨库仅读明确Agent检查点，所有业务修改必须经过真实HTTP。"""
        if not sql.lstrip().upper().startswith('SELECT '):raise ValueError('只能权威回读')
        with self.db.cursor() as cursor:
            if agent:sql=sql.replace('FROM agent_service_runs','FROM dianping_intent.agent_service_runs')
            # PyMySQL空集返回tuple、非空返回list；统一JSON数组形态，防止原证据回读时空集类型误报漂移。
            cursor.execute(sql,args);return list(cursor.fetchall())

    def headers(self, user):
        """从正常注册回执取当前合成账号身份；禁止调用方伪造另一个用户。"""
        if str(user)!=str(self.user):raise ValueError('测试账号身份不符')
        return {'Authorization':'Bearer '+self.auth['token']}

    def directory(self, case):
        """读取当前真实任务版本，用于确认和控制；不假造焦点。"""
        response=self.client.get(self.spring_url+'/api/agent/sessions/'+case['sessionId']+'/tasks',headers=self.headers(case['userId']))
        response.raise_for_status();return response.json()

    def safe(self,name,value):
        """独占写安全投影，不能覆盖上一轮样本。"""
        with (self.folder/name).open('x',encoding='utf-8') as stream:json.dump(value,stream,ensure_ascii=False,indent=2,default=str)

    def save(self, step, passed, **value):
        """先持久记录实际断言再中止依赖步骤；不吞首次错误。"""
        row=dict(step=step,passed=passed,**value);self.rows.append(row)
        with (self.folder/'observations.jsonl').open('a',encoding='utf-8') as stream:stream.write(json.dumps(row,ensure_ascii=False,default=str)+'\n')
        print(json.dumps(dict(step=step,passed=passed)),flush=True)
        if not passed:raise AssertionError('组合步骤未通过：'+step)

    def message(self, case, text, label, request_id=None, **extra):
        """发送一个公开请求并保留完整私有响应；安全报告不携带准备凭据。"""
        rid=request_id or str(uuid.uuid4());body=dict(schemaVersion='2.2',requestId=rid,text=text,clientCapabilities=['GOAL_RECOVERY_V1'],**extra)
        start=time.perf_counter()
        response=self.client.post(self.spring_url+'/api/agent/sessions/'+case['sessionId']+'/task-inputs',json=body,headers=self.headers(case['userId']))
        self.safe(label+'-private.json',dict(request=body,http=response.status_code,response=response.json()))
        self.safe(label+'-response.json',dict(request_id=rid,http=response.status_code,status=response.json().get('status'),
            message=response.json().get('message'),elapsed_ms=round((time.perf_counter()-start)*1000,2),response_sha256=hashlib.sha256(response.content).hexdigest()))
        return rid,response

    def facts(self,case):
        """回读本账号业务行及本会话工具/许可，不以HTTP状态替代实际提交。"""
        user=case['userId'];session=case['sessionId']
        counts={name:self.sql('SELECT COUNT(*) AS n FROM '+table+' WHERE user_id=%s',(user,))[0]['n']
            for name,table in [('orders','group_buy_orders'),('refunds','refund_requests'),('complaints','complaint_tickets')]}
        return dict(counts=counts,orders=self.sql('SELECT public_id,status,quantity,total_amount FROM group_buy_orders WHERE user_id=%s',(user,)),
            tools=self.sql('SELECT tool_name,execution_key,run_id,knowledge_goal_fence FROM agent_tool_executions WHERE session_id=%s',(session,)),
            permits=self.sql('SELECT p.permit_id,p.delivery_ref,p.execution_key FROM knowledge_delivery_permits p JOIN knowledge_bindings b ON b.execution_key=p.execution_key WHERE b.session_id=%s',(session,)),
            tasks=self.sql('SELECT conversation_task_id,protocol_version,goal_revision,plan_revision,effect_version,lifecycle,goal_projection_json FROM agent_conversation_tasks WHERE session_id=%s',(session,)))


def main(attempt='r1'):
    """按固定八步核对知识+模拟购买，不自动支付；失败即停止并保留未知写入的权威回读。"""
    if attempt not in {'r1','r2','r5','r6'}:raise ValueError('未登记轮次')
    folder=ROOT/('knowledge-recovery-'+attempt);folder.mkdir(exist_ok=False)
    e=Environment(folder);failure=None;case=None
    try:
        e.client.get('http://127.0.0.1:19391/internal/v2/health',timeout=5).raise_for_status()
        e.safe('freeze.json',dict(role='开发真实组合，非正式留出',expected=['知识与购买两目标','准备无订单','暂停恢复不执行','旧确认拒绝',
            '新确认只建一单不支付','原请求重放不重复','完整知识及重新许可'],timeout_seconds=120,
            manifests={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in
                (['backend-runtime-r5-manifest.json','agent-runtime-r6-manifest.json' if attempt=='r6' else 'agent-runtime-r5-manifest.json','goal-deployment-r1/manifest.json'] if attempt in {'r5','r6'}
                 else ['backend-runtime-r4-manifest.json','agent-runtime-r4-manifest.json','goal-deployment-r1/manifest.json'])}))
        unique=uuid.uuid4().hex[:16];credentials=dict(username='ag08r'+unique,email='ag08r'+unique+'@example.invalid',password='Ag08!'+uuid.uuid4().hex)
        register=e.client.post(e.spring_url+'/api/auth/register',json=credentials);register.raise_for_status();e.auth=register.json()
        e.safe('account-private.json',dict(credentials=credentials,auth=e.auth))
        # 用户身份从注册后的数据库唯一用户名读取，不能用请求任意选择别人的scope。
        e.user=e.sql('SELECT id FROM app_users WHERE username=%s',(credentials['username'],))[0]['id']
        case=dict(userId=e.user,sessionId='ag08-recovery-'+uuid.uuid4().hex)
        _,greeting=e.message(case,'你好','greeting');greeting.raise_for_status()
        owner=e.sql('SELECT conversation_epoch FROM agent_sessions WHERE session_id=%s AND user_id=%s',(case['sessionId'],e.user))[0]
        scope=ConversationScope(user_id=str(e.user),session_id=case['sessionId'],epoch=owner['conversation_epoch'])
        allow_path=ROOT/'goal-deployment-r1/synthetic-scopes.json';allow=json.loads(allow_path.read_text('utf-8'))
        allow['scope_keys'].append(scope.key);allow_path.write_text(json.dumps(allow),'utf-8')
        deal=e.sql('SELECT public_id FROM deal_packages WHERE active=TRUE AND inventory>0 AND valid_to>=CURRENT_DATE ORDER BY id LIMIT 1')[0]['public_id']
        e.safe('case.json',dict(**case,dealId=deal))
        _,response=e.message(case,'先说明购买团购的一般流程，另外购买套餐'+deal+'，数量1份。只购买，不支付。','initial')
        result=response.json();facts=e.facts(case)
        e.save('initial',response.status_code==200 and result.get('status')=='AWAITING_CONFIRMATION' and facts['counts']['orders']==0
            and len(facts['tasks'])==1 and facts['tasks'][0]['protocol_version']=='2.3'
            and {'query_faq','create_purchase_quote'}<={row['tool_name'] for row in facts['tools']},facts=facts)
        old=confirmation(e,case,result);task=e.directory(case)['currentTask']
        e.save('pause',command(e,case,'pause').json()['state']=='committed',facts=e.facts(case))
        e.save('resume',command(e,case,'resume',task['conversationTaskId']).json()['state']=='committed',facts=e.facts(case))
        _,stale=e.message(case,'确认购买','stale',confirmation=old)
        e.save('stale-denied',stale.status_code==409 and e.facts(case)['counts']['orders']==0,http=stale.status_code)
        # 原协议明确区分查看当前停点与重新准备；原r2的“继续”错误预期已保存，不改产品来迎合驱动。
        _,continued=e.message(case,'重新准备剩余的购买确认','continue');new_result=continued.json()
        e.save('renew-confirmation',continued.status_code==200 and new_result.get('status')=='AWAITING_CONFIRMATION'
            and e.facts(case)['counts']['orders']==0,facts=e.facts(case))
        current=confirmation(e,case,new_result)
        rid,committed=e.message(case,'确认购买','commit',confirmation=current)
        facts=e.facts(case)
        faq=e.sql("SELECT result_json FROM agent_tool_executions WHERE session_id=%s AND tool_name='query_faq' ORDER BY created_at DESC LIMIT 1",(case['sessionId'],))
        answers=json.loads(faq[0]['result_json'])['faqs'] if faq else []
        e.save('commit-once',committed.status_code==200 and committed.json().get('status')=='COMPLETED'
            and facts['counts']==dict(orders=1,refunds=0,complaints=0) and facts['orders'][0]['status']=='PENDING_PAYMENT'
            and bool(answers) and all(row['answer'] in committed.json().get('message','') for row in answers) and bool(facts['permits']),facts=facts)
        # 回执同时含门店、套餐和订单身份，公开目标摘要必须引用刚创建的本人订单，不借关联门店ID。
        projection=json.loads(facts['tasks'][0]['goal_projection_json'])
        order_summaries=[row['resourceSummary'] for row in projection['outcomes'] if (row.get('resourceSummary') or {}).get('resourceType')=='order']
        e.save('order-goal-identity',len(order_summaries)==1 and order_summaries[0]['resourceId']==facts['orders'][0]['public_id'],summaries=order_summaries)
        _,replay=e.message(case,'确认购买','replay',request_id=rid,confirmation=current)
        after=e.facts(case)
        e.save('replay-once',replay.status_code==200 and replay.json().get('status')=='COMPLETED'
            and facts['orders']==after['orders'] and facts['tools']==after['tools'],facts=after)
    except Exception as error:
        failure=dict(type=type(error).__name__,message=str(error)[:300])
        # 写入状态不明时先回读本账号原行；不为排查另外创建购买或补发确认。
        if case is not None:
            try:e.safe('failure-readback.json',e.facts(case))
            except Exception as read_error:failure['readback_error']=type(read_error).__name__
    finally:
        e.safe('summary.json',dict(passed=sum(row['passed'] for row in e.rows),steps=e.rows,failure=failure));e.client.close();e.db.close()
    print(json.dumps(dict(failure=failure,passed=sum(row['passed'] for row in e.rows)),ensure_ascii=False))
    return 0 if failure is None else 2


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='真实知识与购买恢复组合，逐轮保留失败')
    parser.add_argument('--attempt',default='r1')
    raise SystemExit(main(parser.parse_args().attempt))
