"""AG07有限UI复验的累计读取、既有审计迁移和订单事实守卫；仅供独占验收驱动。

本模块不自行连接服务或重试业务。所有读取必须事前登记；只有全新缺表才允许
运行冻结的既有迁移，部分结构异常保持原状并阻止付费激活。
"""
import hashlib,json,os
from pathlib import Path
from decimal import Decimal


class ReadBudget:
    """父驱动唯一累计账本；子进程及存储过程读取在启动前预扣。"""
    def __init__(self,path):
        """独占建立日志，禁止从旧轮额度或文件继续累计。"""
        self.path=Path(path);self.used=0
        with self.path.open('x'):pass
    def reserve(self,label,count=1):
        """先落盘后授予；不支持负数返还，达到60立即拒绝下一读取。"""
        if type(count) is not int or count<1 or self.used+count>60:raise ValueError('read_budget')
        self.used+=count
        with self.path.open('a',encoding='utf-8') as stream:
            stream.write(json.dumps({'label':label,'count':count,'cumulative':self.used})+'\n')
            stream.flush();os.fsync(stream.fileno())


def sql_statements(source):
    """解析本仓四份固定迁移的行终止符；保留过程内分号，不支持任意外部SQL。"""
    delimiter=';';buffer=[];result=[]
    for line in source.splitlines():
        stripped=line.strip()
        if not stripped or stripped.startswith('--'):continue
        if stripped.startswith('DELIMITER '):
            if buffer:raise ValueError('sql_unterminated_block')
            delimiter=stripped.split()[1];continue
        buffer.append(line)
        if stripped.endswith(delimiter):
            result.append('\n'.join(buffer).rstrip()[:-len(delimiter)].strip());buffer=[]
    if buffer:raise ValueError('sql_unterminated_block')
    return result


def schema_action(columns):
    """只允许完整结构复用或完全缺表迁移；部分结构不能靠重建掩盖历史状态。"""
    from persistence.mysql_audit_repository import _INSERT_CONTEXT_AUDIT
    required={c.strip() for c in str(_INSERT_CONTEXT_AUDIT).split('(',1)[1].split(')',1)[0].split(',')}
    if not columns:return 'migrate'
    if not required<=columns.keys() or any(columns.get(k)!='YES' for k in ('is_composite','complexity_confidence','context_ref_json')):
        raise ValueError('partial_audit_schema')
    return 'reuse'


def migrate_audit(connection,source,budget,output):
    """由已核身份的自有Agent连接执行固定001/002/003/005；异常不重试或回填历史。"""
    import pymysql
    def columns():
        budget.reserve('audit_columns')
        with connection.cursor(pymysql.cursors.DictCursor) as cursor:
            cursor.execute("SELECT COLUMN_NAME,IS_NULLABLE FROM information_schema.COLUMNS WHERE TABLE_SCHEMA='dianping_intent' AND TABLE_NAME='intent_decision_audit'")
            return {r['COLUMN_NAME']:r['IS_NULLABLE'] for r in cursor.fetchall()}
    before=columns();action=schema_action(before);records=[]
    if action=='migrate':
        # 内部十次information_schema SELECT计入同一个60上限，不藏在CALL里。
        budget.reserve('audit_procedure_internal_selects',10)
        for name in ('001_create_dianping_intent.sql','002_extend_intent_audit.sql','003_single_label_audit.sql','005_context_audit_reference.sql'):
            path=Path(source)/'database/schema'/name;raw=path.read_bytes()
            row={'file':name,'sha256':hashlib.sha256(raw).hexdigest(),'completed_statements':0};records.append(row)
            for statement in sql_statements(raw.decode('utf-8')):
                try:
                    with connection.cursor() as cursor:
                        cursor.execute(statement)
                        while cursor.nextset():pass
                    row['completed_statements']+=1
                finally:Path(output).write_text(json.dumps({'action':action,'files':records},indent=2),'utf-8')
        after=columns()
        if schema_action(after)!='reuse':raise ValueError('audit_migration_incomplete')
    else:after=before
    Path(output).write_text(json.dumps({'action':action,'files':records,'columns':after},indent=2),'utf-8')


def verify_order(before,facts):
    """核新增订单唯一性、业务值与真实工具执行键；历史订单必须逐行保持。"""
    ids={r['public_id'] for r in before};orders=facts['orders']
    if [r for r in orders if r['public_id'] in ids]!=before:raise ValueError('historical_order_changed')
    new=[r for r in orders if r['public_id'] not in ids]
    if len(new)!=1:raise ValueError('order_cardinality')
    order=new[0]
    if order['quantity']!=2 or Decimal(str(order['total_amount']))!=Decimal('176.00') or order['status']!='PENDING_PAYMENT' or order['paid_at'] is not None:
        raise ValueError('order_value')
    writes=[r for r in facts['tools'] if r['tool_name']=='create_group_buy_order']
    if len(writes)!=1 or writes[0]['execution_key']!=order['idempotency_key']:raise ValueError('order_receipt_binding')
    if facts['refunds'] or facts['complaints'] or any(r['tool_name'] in ('pay_mock_order','request_refund','submit_complaint') for r in facts['tools']):
        raise ValueError('unapproved_effect')
    return writes[0]


def verify_sources(facts,exchanges,scope,*,zero_tool_before=None):
    """用同次数据库快照交叉核实际工具身份及四类事实；没有来源就失败，不生成预期事实。"""
    tasks={r['conversation_task_id']:r for r in facts['tasks']}
    turns={r['turn_id']:r for r in facts['turns']}
    runs={r['run_id']:r for r in facts['runs']}
    if not tasks or not turns or not runs:raise ValueError('phase_native_sources_missing')
    for row in runs.values():
        state=row['snapshot'];context=row.get('context_snapshot')
        if not isinstance(state,dict) or state.get('runId')!=row['run_id'] or state.get('conversationTaskId') not in tasks or not state.get('intent'):
            raise ValueError('phase_run_identity')
        if not isinstance(context,dict) or any(not isinstance(context.get(k),list) for k in ('entities','constraints','corrections','pending')):
            raise ValueError('phase_context_facts_missing')
        native=context.get('scope',{})
        if any(str(native.get(k))!=str(scope[v]) for k,v in [('user_id','userId'),('session_id','sessionId'),('epoch','conversationEpoch')]):
            raise ValueError('phase_context_scope')
    pending={}
    for row in exchanges:
        call=row['call_id']
        if row['phase']=='request':
            if call in pending:raise ValueError('duplicate_tool_request')
            body=row['request'];fence=body['taskFence'];turn=turns.get(fence['turnId'])
            if body['runId'] not in runs or not turn or turn['run_id']!=body['runId'] or turn['conversation_task_id']!=fence['conversationTaskId'] or turn['epoch']!=scope['conversationEpoch']:
                raise ValueError('phase_tool_identity')
            pending[call]=True
        elif row['phase']=='response':
            if pending.get(call) is not True or row['http_status']>=400 or row['response'].get('ok') is not True:raise ValueError('phase_tool_response')
            pending[call]=False
        else:raise ValueError('phase_tool_error')
    if not pending:
        # 缺少原因的退款只澄清，不应为了凑工具证据而执行请求；但空日志自身不构成证明。
        if zero_tool_before is None:raise ValueError('phase_tool_pair_missing')
        verify_zero_tool_phase(zero_tool_before,facts)
    elif any(pending.values()):raise ValueError('phase_tool_pair_missing')


def verify_resume(expected_scope,actual_scope,previous,current):
    """恢复前核旧身份、原任务/运行、订单和授权未变；不允许创建新范围代替原上下文。"""
    if expected_scope!=actual_scope or any(not actual_scope.get(k) for k in ('userId','sessionId','conversationEpoch')):
        raise ValueError('resume_scope_changed')
    # 对账先于模型激活；原任务必须仍是同一可接续购买任务，空结果不能通过集合等值。
    for key in ('orders','grants','tasks','runs'):
        if not previous.get(key) or not current.get(key):raise ValueError('resume_sources_missing')
    def persisted(value):
        """仅将SQL原生金额/日期转为既有证据格式；不改数值、空值、身份或授权布尔语义。"""
        from datetime import date,datetime
        if isinstance(value,Decimal):
            if not value.is_finite():raise ValueError('resume_nonfinite_amount')
            return str(value)
        if isinstance(value,(datetime,date)):return str(value)
        if isinstance(value,dict):return {k:persisted(v) for k,v in value.items()}
        if isinstance(value,list):return [persisted(v) for v in value]
        if value is None or type(value) in (str,int,float,bool):return value
        raise ValueError('resume_unsupported_fact_type')
    # 历史JSON已将Decimal/时间保存为字符串，新数据库结果仍是原生类型；比较前对齐表示。
    if persisted(previous['orders'])!=persisted(current['orders']) or persisted(previous['grants'])!=persisted(current['grants']):
        raise ValueError('resume_business_or_grant_changed')
    def identities(facts):
        """只提取稳定身份与业务停点，自动时间戳不被误当身份；不修改原始记录。"""
        tasks={(x['conversation_task_id'],x['epoch'],x['intent'],x['lifecycle']) for x in facts['tasks']}
        runs={(x['run_id'],x['snapshot'].get('runId'),x['snapshot'].get('conversationTaskId'),x['snapshot'].get('status')) for x in facts['runs']}
        return tasks,runs
    old_tasks,old_runs=identities(previous);tasks,runs=identities(current)
    if tasks!=old_tasks or runs!=old_runs:raise ValueError('resume_task_run_changed')
    if len(tasks)!=1 or next(iter(tasks))[1:]!=(actual_scope['conversationEpoch'],'group_buy_order','active'):
        raise ValueError('resume_task_not_active_purchase')
    if len(runs)!=1 or next(iter(runs))[3]!='waiting_confirmation':raise ValueError('resume_run_not_waiting_confirmation')


def verify_zero_tool_phase(before,current):
    """核退款缺原因及其取消控制的零工具路径；必须同时有完整账本和原生停点证据。"""
    from tests.ag07_operations.ui_paused import normalize
    # 历史落盘将SQL金额/时间写为字符串；逐次实时读取仍为原生类型，先无损统一表示。
    before,current=normalize(before),normalize(current)
    for facts in (before,current):
        for row in facts.get('tools',[]):
            if isinstance(row.get('result_json'),str):row['result_json']=json.loads(row['result_json'])
    # 账本逐行相同而不是仅比数量；新调用即使只读，也不能被空传输日志掩盖。
    for key in ('orders','tools'):
        if key not in before or key not in current or before[key]!=current[key]:raise ValueError('zero_tool_ledger_changed')
    if any(current.get(k)!=0 or before.get(k)!=0 for k in ('refunds','complaints')):raise ValueError('zero_tool_business_changed')
    tasks=[t for t in current['tasks'] if t['intent']=='refund_after_sale']
    if len(tasks)!=1:raise ValueError('zero_tool_task_scope')
    task=tasks[0];rows=[r for r in current['runs'] if r['snapshot'].get('conversationTaskId')==task['conversation_task_id']]
    if len(rows)!=1:raise ValueError('zero_tool_run_scope')
    row=rows[0];state=row['snapshot'];slots=state.get('slots',{})
    if (state.get('intent')!='refund_after_sale' or state.get('phase')!='reason' or not slots.get('voucherId')
        or slots.get('reason') or state.get('action') or state.get('inFlightWrite') or state.get('uncertain')):
        raise ValueError('zero_tool_not_missing_reason')
    if task['lifecycle']=='active':
        if task.get('awaiting_field')!='reason' or state.get('status')!='waiting_input':raise ValueError('zero_tool_not_waiting')
    elif task['lifecycle']=='cancelled':
        # 取消必须接续同一个已记录等待原因的任务，不能把任意结束任务包装成控制成功。
        previous=[t for t in before['tasks'] if t['conversation_task_id']==task['conversation_task_id']]
        if len(previous)!=1 or previous[0]['lifecycle']!='active' or previous[0].get('awaiting_field')!='reason' or state.get('status')!='waiting_input' or state.get('taskControlStop',{}).get('action')!='cancel' or state.get('taskControlStop',{}).get('decision')!='apply':
            raise ValueError('zero_tool_cancel_without_previous_wait')
    else:raise ValueError('zero_tool_lifecycle')
    events=row.get('context_snapshot',{}).get('events')
    if not isinstance(events,list) or any(e.get('run_id')==row['run_id'] and e.get('kind') in ('tool_call','tool_result') for e in events):
        raise ValueError('zero_tool_context_call_or_missing')


def verify_control_resume(expected_scope,actual_scope,previous,current):
    """仅打开既有退款等待页，不重做退款输入；整份权威事实规范化后必须保持一致。"""
    from tests.ag07_operations.ui_paused import normalize
    if expected_scope!=actual_scope:raise ValueError('control_resume_scope_changed')
    old=normalize(previous);now=normalize(current)
    for value in (old,now):
        for row in value.get('tools',[]):
            if isinstance(row.get('result_json'),str):row['result_json']=json.loads(row['result_json'])
    for key in ('orders','grants','tasks','runs','tools'):
        if key not in old or old[key]!=now.get(key):raise ValueError('control_resume_facts_changed')
    verify_sources(now,[],actual_scope,zero_tool_before=old)
    active=[t for t in now['tasks'] if t['lifecycle']=='active']
    if len(active)!=1 or active[0]['intent']!='refund_after_sale' or active[0].get('awaiting_field')!='reason':
        raise ValueError('control_resume_not_waiting_refund')
