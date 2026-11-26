"""TL-09组合链路辅助：合成目录资源前置、正式消息/按钮与两库只读回查。

依赖完整OnlineTaskEnvironment；仅资源种子使用本任务MySQL事务，不构造Agent检查点、
业务确认、控制ACK或预期结果。订单/券前置明确标为已有历史，计数基线在前置完成后取。
"""
from contextlib import contextmanager
from datetime import datetime,timedelta,timezone
import hashlib,json,time,uuid
import pymysql


@contextmanager
def fixture_database(environment):
    """只连接已登记的本地合成Spring库；事务失败回滚，不连接共享业务库。"""
    config=environment.config;database=config['database']
    assert config['spring_database']=='fandazi_ag03_tl09_r1' and database['port']==13326
    connection=pymysql.connect(host='127.0.0.1',port=13326,user=database['user'],password=database['password'],
        database=config['spring_database'],charset='utf8mb4',autocommit=False)
    try:
        yield connection
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:connection.close()


def seed_resources(environment,case,*,voucher=False):
    """建立真实套餐/门店及可选已付款历史券，返回实际公开ID；不调用或模拟任何业务工具。

    目录资源金额固定88元，库存20，人数2，有效期覆盖本次运行；所有身份随机且合成。
    券场景已有订单只作为历史前置，不能算本轮Agent建单成功；调用方必须随后取基线。
    """
    # 与正式领域V13后的公开身份形状一致，各资源使用独立UUID，不能把测试前缀当生产引用协议。
    suffix=str(uuid.uuid4());public=dict(storeId=str(uuid.uuid4()),dealId=str(uuid.uuid4()))
    now=datetime.now(timezone.utc).replace(tzinfo=None);later=now+timedelta(days=20)
    with fixture_database(environment) as connection:
        with connection.cursor() as cursor:
            # 金额使用当前领域权威DECIMAL元列，避免用迁移遗留整数列猜测实际价格。
            cursor.execute('INSERT INTO stores (public_id,brand_name,name,city_code,address,phone,category,latitude,longitude,average_spend_amount,open,opening_hours) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,TRUE,%s)',
                (public['storeId'],'合成品牌','上下文验收门店','310000','合成地址','合成电话','中餐','31.2','121.4','88.00','09:00-22:00'))
            store=cursor.lastrowid
            cursor.execute('INSERT INTO deal_packages (public_id,store_id,title,description,price_amount,original_price_amount,inventory,valid_from,valid_to,active,purchase_limit,version,people_count,usage_rules) VALUES (%s,%s,%s,%s,%s,%s,20,%s,%s,TRUE,5,1,2,%s)',
                (public['dealId'],store,'上下文验收双人套餐','合成固定套餐','88.00','128.00',now.date()-timedelta(days=1),later.date(),'营业时间可用'))
            deal=cursor.lastrowid
            if voucher:
                # 直接种历史事实不产生Agent执行记录；请求退款时仍由正式领域资格接口重查。
                public.update(orderId=str(uuid.uuid4()),voucherId=str(uuid.uuid4()))
                # PAID标签不足以证明支付，领域资格还要求真实支付快照；前置同时保留paid_total_amount和paid_at。
                cursor.execute('INSERT INTO group_buy_orders (public_id,user_id,store_id,deal_id,idempotency_key,quantity,total_amount,status,created_at,expires_at,request_fingerprint,paid_total_amount,paid_at) VALUES (%s,%s,%s,%s,%s,1,%s,%s,%s,%s,%s,%s,%s)',
                    (public['orderId'],case['userId'],store,deal,'tl09-history-'+suffix,'88.00','PAID',now,later,'synthetic-history','88.00',now))
                order=cursor.lastrowid
                cursor.execute('INSERT INTO vouchers (public_id,order_id,user_id,deal_id,status,qr_token,expires_at,created_at,allocated_amount) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                    (public['voucherId'],order,case['userId'],deal,'UNUSED','tl09-qr-'+suffix,later,now,'88.00'))
    return public


def message(environment,case,text,**extra):
    """一次正式消息，保留实际请求关联键和响应摘要；不重试、不保存grant或完整确认载荷。"""
    request,response=environment.message(case,text,**extra)
    environment.safe('message-'+request+'.json',dict(request_id=request,session_id=case['sessionId'],
        query_sha256=hashlib.sha256(text.encode()).hexdigest(),http_status=response.status_code,
        response_sha256=hashlib.sha256(response.content).hexdigest()))
    assert response.status_code==200, '正式业务链路HTTP失败：'+str(response.status_code)
    result=response.json();assert result.get('status')!='FAILED','实际Agent业务失败'
    return request,result


def command(environment,case,action,target=None,*,versions=None):
    """正式五字段按钮控制；202/prepared 后只读原命令直到终态，绝不重发控制动作。"""
    directory=environment.directory(case)
    tasks=[row for row in [directory['currentTask'],*directory['pausedTasks']] if row]
    task=next(row for row in tasks if row['conversationTaskId']==target) if target else directory['currentTask']
    body=versions or dict(requestId=str(uuid.uuid4()),action=action,targetTaskId=task['conversationTaskId'],
        expectedTaskVersion=task['taskVersion'],expectedFocusVersion=directory['focusVersion'])
    response=environment.client.post(environment.spring_url+'/api/agent/sessions/'+case['sessionId']+'/task-commands',
        json=body,headers=environment.headers(case['userId']))
    initial_status=response.status_code;initial=response.json() if response.status_code in {200,202} else None;polls=0
    if initial is not None:
        # 控制协调器异步提交；轮询固定 commandId 只观察同一请求，不生成新 requestId 或第二次业务副作用。
        command_id=initial.get('commandId');deadline=time.monotonic()+30
        while initial.get('state') not in {'committed','aborted','rejected'}:
            assert isinstance(command_id,str) and command_id,'异步控制缺少固定命令身份'
            assert time.monotonic()<deadline,'控制命令未在有界时间内进入终态'
            time.sleep(.025);polls+=1
            response=environment.client.get(environment.spring_url+'/api/agent/sessions/'+case['sessionId']+
                '/task-commands/'+command_id,headers=environment.headers(case['userId']))
            response.raise_for_status();initial=response.json()
    environment.safe('command-'+body['requestId']+'.json',dict(request=body,initial_http_status=initial_status,
        final_http_status=response.status_code,polls=polls,result=initial))
    return response


def run_state(environment,case,task=None):
    """按本人当前目录的真实run读取Agent持久检查点；只供断言，含私有准备的原值不落报告。"""
    task=task or environment.directory(case)['currentTask'];run=task['activeRunId'] or task['lastRunId']
    rows=environment.sql('SELECT snapshot FROM agent_service_runs WHERE run_id=%s AND user_id=%s AND session_id=%s',
        (run,case['userId'],case['sessionId']),agent=True)
    assert len(rows)==1,'实际业务run检查点必须唯一存在'
    value=rows[0]['snapshot'];return json.loads(value) if isinstance(value,str) else value


def await_current_task(environment,case,task_id,*,timeout=30):
    """有界只读等待原返回控制提交，返回本人权威目录任务；超时断言失败，不重发消息或业务。

    查询完成触发的返回控制可由后台先认领，消息HTTP结束不等于交接已提交。等待只
    使用公开GET，每次仍验证同一固定task_id，不能取最近任务或用测试控制代替返回。
    """
    deadline=time.monotonic()+timeout;polls=0
    while True:
        task=environment.directory(case)['currentTask'];polls+=1
        # 焦点提交后原返回登记的completed可能稍后落库；同一原登记也要完成，不能只等UI焦点。
        receipts=environment.sql("SELECT state,return_status FROM agent_task_commands WHERE session_id=%s AND return_status IS NOT NULL",(case['sessionId'],))
        complete=len(receipts)==1 and receipts[0]['state']=='committed' and receipts[0]['return_status']=='completed'
        if task is not None and task['conversationTaskId']==task_id and complete:
            environment.safe('return-read-'+case['sessionId']+'.json',dict(expected_task=task_id,polls=polls,matched=True))
            return task
        if time.monotonic()>=deadline:
            environment.safe('return-read-'+case['sessionId']+'.json',dict(expected_task=task_id,polls=polls,matched=False))
            raise AssertionError('原返回控制未在有界时间内恢复指定任务')
        time.sleep(.1)


def confirmation(environment,case,result):
    """只取本轮后端实际展示摘要与当前目录版本；不从测试期望制造确认资格。"""
    directory=environment.directory(case);task=directory['currentTask'];assert result['status']=='AWAITING_CONFIRMATION'
    summary=result['candidateCart'];assert summary and isinstance(summary,dict),'真实确认摘要不得为空'
    return dict(taskId=task['conversationTaskId'],taskVersion=task['taskVersion'],focusVersion=directory['focusVersion'],summary=summary)


def tools(environment,case):
    """返回真实执行表中的名称/任务/run/原幂等键摘要，不能用HTTP事件数量冒充唯一领域执行。"""
    rows=environment.sql('SELECT tool_name,conversation_task_id,run_id,execution_key FROM agent_tool_executions WHERE user_id=%s AND session_id=%s ORDER BY created_at,execution_key',
        (case['userId'],case['sessionId']))
    return [dict(tool_name=row['tool_name'],task_id=row['conversation_task_id'],run_id=row['run_id'],
        execution_key_sha256=hashlib.sha256(str(row['execution_key']).encode()).hexdigest()) for row in rows]
