"""AG06完成回执核查：在阶段计时外只读Agent实际持久化，不重发模型或业务。

普通seed登记的会话通过同步产品HTTP完成每一轮，所有实际认领必须具有同一
task/run/scope的完成结果和Spring提交标记；私有检查点成功不足以替代该证据。
纯问候可无run。goalSeed的只读恢复/未知写专用夹具没有普通轮次认领，继续由原
旅程按原执行键和业务增量核查，不能要求它们伪造正常轮次的完成回执。
"""
from collections import Counter
import hashlib
import json
import re
from conversation.models import ConversationScope
from conversation.tasks import task_key


def _object(value):
    """兼容MySQL驱动返回的JSON文本和对象；非法结构留给归属/完成校验拒绝。"""
    if isinstance(value,str):
        try:return json.loads(value)
        except (ValueError,TypeError):return None
    return value if isinstance(value,dict) else None


def verify_completed_turns(environment):
    """只读当前环境已登记的普通会话，返回安全摘要；查询异常明确失败。

    输入为本格OnlineTaskEnvironment，输出为状态、分母和摘要化失败列表。一次
    参数化查询覆盖实际绑定run，LEFT JOIN使丢失回执也可见；不读取其他会话，
    不用全局计数、检查点状态或其他样本的成功回执补齐当前run。
    """
    failures=[]
    result={'status':'failed','scopes_checked':0,'runs_checked':0,'turns_checked':0,'failures':failures}
    def fail(code,run_id=None):
        """公开证据只保存稳定原因码和run摘要，不泄漏scope、正文、SQL或内部许可。"""
        entry={'code':code}
        if isinstance(run_id,str):entry['run_sha256']=hashlib.sha256(run_id.encode()).hexdigest()
        failures.append(entry)
    # 白名单来自seed的可信登记，不接受模型输入或私有配置里的历史累积白名单。
    scopes=getattr(environment,'scopes',None)
    if not isinstance(scopes,list) or any(not isinstance(key,str) or not re.fullmatch('[0-9a-f]{64}',key) for key in scopes):
        fail('completion_scope_invalid');return result
    scopes=sorted(set(scopes));result['scopes_checked']=len(scopes)
    if not scopes:
        # 只有专用goalSeed夹具时没有普通认领；原旅程的真实回执校验仍须通过。
        result['status']='passed';return result
    placeholders=','.join(['%s']*len(scopes))
    query=('SELECT g.scope_key,s.scope,g.task_key,g.task_id,b.run_id,t.turn_id,t.state,t.task_key AS receipt_task_key,'
        't.active_task_key,t.completion,t.fence,t.submitted,r.user_id,r.session_id '
        'FROM agent_task_registry g JOIN agent_task_scopes s ON s.scope_key=g.scope_key '
        'JOIN agent_task_run_bindings b ON b.task_key=g.task_key '
        'LEFT JOIN agent_task_turn_receipts t ON t.run_id=b.run_id '
        'LEFT JOIN agent_service_runs r ON r.run_id=b.run_id '
        'WHERE g.scope_key IN ('+placeholders+')')
    try:rows=environment.sql(query,tuple(scopes),agent=True)
    except Exception as error:
        # 数据库不可用不是零run；只记异常类型，不把可能含凭据的正文写入公共报告。
        fail('completion_read_unavailable');result['error_type']=type(error).__name__;return result
    # 一个run允许补字段/确认等多个turn；只禁止同run、同turn出现重复，不误杀合法多轮。
    counts=Counter((row.get('run_id'),row.get('turn_id')) for row in rows)
    result['runs_checked']=len({row.get('run_id') for row in rows});result['turns_checked']=len(rows)
    for (run_id,turn_id),count in counts.items():
        if count!=1:fail('turn_receipt_not_unique',run_id)
    for row in rows:
        run_id=row.get('run_id');scope=None;raw_scope=_object(row.get('scope'))
        try:
            scope=ConversationScope.model_validate(raw_scope)
            owner_ok=(row.get('scope_key') in scopes and scope.key==row.get('scope_key')
                and row.get('task_key')==task_key(scope,row.get('task_id'))
                and row.get('receipt_task_key')==row.get('task_key')
                and row.get('user_id')==scope.user_id and row.get('session_id')==scope.session_id)
        except (ValueError,TypeError):owner_ok=False
        if not owner_ok:fail('completion_owner_mismatch',run_id)
        if not row.get('turn_id'):
            fail('turn_receipt_missing',run_id);continue
        # 当前普通HTTP旅程须实际完成；fenced/running不能冒充已返回业务的完成结果。
        if row.get('state')!='completed':fail('turn_not_completed',run_id)
        if row.get('active_task_key') is not None:fail('active_claim_not_released',run_id)
        if row.get('submitted') not in (True,1):fail('completion_not_submitted',run_id)
        completion=_object(row.get('completion'));fence=_object(row.get('fence'))
        expected_scope=({'userId':scope.user_id,'sessionId':scope.session_id,'conversationEpoch':scope.epoch}
            if scope is not None else None)
        # 必须逐run比对结果、原许可、轮次和对象，不能用“存在一个完成JSON”放行串数据。
        completion_ok=(isinstance(completion,dict) and isinstance(fence,dict)
            and completion.get('turnId')==row['turn_id'] and completion.get('fence')==fence
            and isinstance(completion.get('result'),dict) and completion['result'].get('runId')==run_id
            and fence.get('runId')==run_id and fence.get('turnId')==row['turn_id']
            and fence.get('conversationTaskId')==row.get('task_id') and fence.get('scope')==expected_scope)
        if not completion_ok:fail('completion_missing_or_mismatched',run_id)
    result['status']='failed' if failures else 'passed'
    return result
