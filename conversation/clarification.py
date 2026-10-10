"""独立上下文澄清：冻结候选顺序与原运行，答案只生成引用，不改业务 phase 或确认。

此模块处理检查点副本，由原 RunStore 保存；不承担新任务调度，不调用模型或工具。
"""
import copy,uuid
from conversation.models import canonical
from conversation.resolver import ordinal


def begin(state,snapshot,candidates,question):
    """返回带独立等待状态的检查点副本；只冻结核验身份、显示名及来源，私有 prepared 不投影。"""
    if not isinstance(question,str) or not question.strip():raise ValueError('澄清问题无效')
    if state.get('userId')!=snapshot.scope.user_id or state.get('sessionId')!=snapshot.scope.session_id:raise ValueError('澄清范围不符')
    choices=[];known=set()
    for row in candidates:
        if row.get('provenance')!='backend_verified' or not row.get('resource_id') or not row.get('source_refs'):continue
        if row['entity_key'] in known:continue
        known.add(row['entity_key']);facts=row.get('facts',{})
        choices.append(dict(entity_key=row['entity_key'],resource_type=row['resource_type'],resource_id=row['resource_id'],
            source_refs=list(row['source_refs']),label=facts.get('name') or facts.get('title') or facts.get('dealTitle') or row['resource_id']))
    if len(choices)>100:raise ValueError('澄清候选超过上限')
    result=copy.deepcopy(state)
    result['contextClarification']=dict(clarificationId=str(uuid.uuid4()),version=1,presentationId='clarification-'+uuid.uuid4().hex,
        scope_key=snapshot.scope.key,context_version=snapshot.version,run_id=state['runId'],business_phase=state['phase'],
        candidates=choices,question=question)
    return result


def answer(state,snapshot,query,reference=None):
    """只解析冻结候选内的精确 ID/文本序号或可信澄清引用；失效时不填业务字段。"""
    result=copy.deepcopy(state);waiting=result.get('contextClarification')
    def outcome(status,binding=None):
        """统一返回原阶段检查点，成功仅清除独立等待并附带公开绑定。"""
        return dict(status=status,binding=binding,state=result)
    if not waiting:return outcome('invalid')
    if waiting['scope_key']!=snapshot.scope.key or waiting['run_id']!=state['runId'] or waiting['context_version']!=snapshot.version:
        return outcome('expired')
    if state['phase']!=waiting['business_phase']:return outcome('expired')
    choices=waiting['candidates'];number=None
    if reference is not None:
        expected={'clarificationId','version','presentationId','ordinal'}
        if not isinstance(reference,dict) or set(reference)!=expected:return outcome('invalid')
        # Python 的 True==1 不能充当协议整数校验，必须先核对精确类型。
        if type(reference['version']) is not int or reference['version']<1 or any(not isinstance(reference[key],str) for key in ('clarificationId','presentationId')):
            return outcome('invalid')
        if any(reference[key]!=waiting[key] for key in ('clarificationId','version','presentationId')):return outcome('expired')
        number=reference['ordinal']
        if type(number) is not int:return outcome('invalid')
    else:
        number=ordinal(query.strip())
        if number is None:
            matches=[index+1 for index,row in enumerate(choices) if query.strip()==row['resource_id']]
            if len(matches)==1:number=matches[0]
    if number is None or not 1<=number<=len(choices):return outcome('invalid')
    row=choices[number-1]
    binding=dict(mention=query,start=0,end=len(query),entity_key=row['entity_key'],resource_type=row['resource_type'],
        resource_id=row['resource_id'],source_refs=row['source_refs'],goal_ref=None,excluded=False)
    # 保留原 slots/phase/私有准备，只有调用方进一步校验对象及原确认版本后才能继续业务。
    result.pop('contextClarification',None);result['contextBindings']=[binding]
    return outcome('resolved',binding)
