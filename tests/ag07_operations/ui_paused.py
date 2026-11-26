"""AG07原暂停任务的零模型前置核验；仅处理已经采集的事实，不连接服务。

分别核对恢复前停点、恢复后唯一控制转换和实际页面语义，不能以非空节点或
命令成功代替业务事实。旧轮失败及原始JSON保持不变，规范化只用于本次比较。
"""
import copy
import json
from datetime import date,datetime
from decimal import Decimal
import xml.etree.ElementTree as ET


def normalize(facts):
    """将只读证据里的JSON列和SQL原生类型对齐；不猜缺失字段或补业务结果。"""
    def native(value):
        """保留金额精度与空值，拒绝无法解释的对象类型。"""
        if isinstance(value,Decimal):
            if not value.is_finite():raise ValueError('paused_nonfinite_amount')
            return str(value)
        if isinstance(value,(date,datetime)):return str(value)
        if isinstance(value,dict):return {k:native(v) for k,v in value.items()}
        if isinstance(value,list):return [native(v) for v in value]
        if value is None or type(value) in (str,int,bool,float):return value
        raise ValueError('paused_fact_type')
    value=native(copy.deepcopy(facts))
    for row in value.get('runs',[]):
        for key in ('snapshot','context_snapshot'):
            if isinstance(row.get(key),str):row[key]=json.loads(row[key])
    if 'effects' in value:
        if len(value['effects'])!=1:raise ValueError('paused_effects_shape')
        for key in ('refunds','complaints'):
            item=value['effects'][0][key]
            if key in value and value[key]!=item:raise ValueError('paused_effects_conflict')
            value[key]=item
    return value


def _identity(scope,facts,lifecycle):
    """必须是原范围的唯一购买任务及原运行，且没有未提交控制或不明业务写。"""
    if len(facts.get('tasks',[]))!=1 or len(facts.get('runs',[]))!=1:
        raise ValueError('paused_identity_cardinality')
    task=facts['tasks'][0];row=facts['runs'][0];state=row['snapshot']
    if (str(task['user_id'])!=scope['userId'] or task['session_id']!=scope['sessionId']
        or task['epoch']!=scope['conversationEpoch'] or task['intent']!='group_buy_order'
        or task['lifecycle']!=lifecycle or task['pending_command_id'] is not None
        or task['active_run_id']!=row['run_id'] or state['runId']!=row['run_id']
        or state['conversationTaskId']!=task['conversation_task_id']
        or str(state['userId'])!=scope['userId'] or state['sessionId']!=scope['sessionId']):
        raise ValueError('paused_identity_changed')
    if (state.get('status')!='waiting_confirmation' or state.get('phase')!='confirmation'
        or state.get('slots',{}).get('quantity')!=2 or state.get('inFlightWrite') or state.get('uncertain')
        or state.get('executionGeneration')!=task['execution_generation']):
        raise ValueError('paused_checkpoint_changed')
    if any(facts.get(key)!=0 for key in ('refunds','complaints')):
        raise ValueError('paused_unapproved_effect')
    grants=facts.get('grants',[])
    if len(grants)!=2 or len({g['grant_id'] for g in grants})!=2 or any(g.get('revoked') not in (True,1) or g.get('consumed') not in (False,0) for g in grants):
        raise ValueError('paused_grants_not_revoked')
    if not facts.get('orders'):raise ValueError('paused_historical_orders_missing')
    return task,row,state


def verify_paused(expected_scope,actual_scope,previous,current):
    """官方会话恢复后、控制点击前核全部已有身份及停点；本阶段不允许任何状态迁移。"""
    if expected_scope!=actual_scope or set(actual_scope)!={'userId','sessionId','conversationEpoch'} or not all(actual_scope.values()):
        raise ValueError('paused_scope_changed')
    old=normalize(previous);now=normalize(current)
    _identity(actual_scope,old,'paused');_identity(actual_scope,now,'paused')
    # 全字段比较防止未列出的对象、槽位或授权被悄悄替换；时间也是本停点的一部分。
    for key in ('orders','grants','tasks','runs'):
        if old[key]!=now[key]:raise ValueError('paused_saved_facts_changed')
    return now


def verify_restored(scope,before,after,sends):
    """只允许同任务一次resume控制；检查点只更新控制标记/版本，不能生成准备或订单。"""
    old=normalize(before);now=normalize(after)
    old_task,old_row,old_state=_identity(scope,old,'paused')
    task,row,state=_identity(scope,now,'active')
    if sends.get('reserved')!=0 or any(sends.get(k) is not False for k in ('enabled','failed','closed')):
        raise ValueError('resume_not_zero_model')
    for key in ('orders','grants'):
        if old[key]!=now[key]:raise ValueError('resume_business_changed')
    # Spring prepareControl只推进一次代次/版本；commitLifecycle只改变前台占位和生命周期。
    changing={'lifecycle','task_version','execution_generation','active_scope_key'}
    if ({k:v for k,v in old_task.items() if k not in changing}!={k:v for k,v in task.items() if k not in changing}
        or task['task_version']!=old_task['task_version']+1
        or task['execution_generation']!=old_task['execution_generation']+1):
        raise ValueError('resume_task_transition')
    # Agent applyControl在同事务保存检查点；真正的重新准备发生在下一显式输入之后。
    changing={'executionGeneration','checkpointVersion','taskControlStop'}
    stop=state.get('taskControlStop',{})
    if ({k:v for k,v in old_state.items() if k not in changing}!={k:v for k,v in state.items() if k not in changing}
        or state.get('checkpointVersion')!=old_state['checkpointVersion']+1
        or stop.get('action')!='resume' or stop.get('decision')!='apply' or not stop.get('commandId')
        or stop.get('commandId')==old_state.get('taskControlStop',{}).get('commandId')):
        raise ValueError('resume_checkpoint_transition')
    # 恢复控制确实会在同事务追加pending事件并推进上下文版本；不能把合法变化误报，
    # 也不能放开整个context字段。只允许一条绑定原来源、同run、同控制ID的事件。
    context=old_row['context_snapshot'];current=row['context_snapshot']
    source=old_state['conversationSource'];events=context['events']
    seq=max((e['event_seq'] for e in events if e['source_id']==source['sourceMessageId']),default=-1)+1
    body=dict(conversation_task_id=task['conversation_task_id'],control_command_id=stop['commandId'],
        status='paused',control_action='resume',phase=old_state['phase'],
        source_refs=[source['sourceMessageId']+':'+str(seq)])
    expected_event=dict(source_id=source['sourceMessageId'],turn_seq=source['turnSequence'],event_seq=seq,
        run_id=row['run_id'],trace_id='task-control',kind='pending',body=body)
    if (row['run_id']!=old_row['run_id'] or row['context_version']!=old_row['context_version']+1
        or current['version']!=context['version']+1
        or current['events']!=events+[expected_event] or current['pending']!=[body]
        or {k:v for k,v in current.items() if k not in {'version','events','pending'}}
        !={k:v for k,v in context.items() if k not in {'version','events','pending'}}):
        raise ValueError('resume_context_transition')
    return now


def verify_page(xml,*,resumed):
    """核实际业务页中文与控件状态；启动器、旧确认可点或字符损坏都不能启用模型。"""
    if not isinstance(xml,str) or '\ufffd' in xml:raise ValueError('paused_ui_encoding')
    tree=ET.fromstring(xml)
    if tree.tag!='hierarchy' or tree.get('source')!='maestro-json':raise ValueError('paused_ui_source')
    nodes=list(tree.iter('node'));prefix='com.fandazi.app:id/'
    def matching(resource):
        """按完整资源ID选择实际控件，不接受其他应用相似文字。"""
        return [n for n in nodes if n.get('resource-id')==prefix+resource]
    primary=matching('agent_task_primary_action');old=matching('agent_order_action')
    if (len(primary)!=1 or primary[0].get('text')!=('暂停' if resumed else '恢复任务')
        or primary[0].get('enabled')!='true' or not matching('agent_chat_input')
        or not old or any(n.get('text')!='旧确认已失效' or n.get('enabled')!='false' for n in old)):
        raise ValueError('paused_ui_state')
