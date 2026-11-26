"""AG03在线评分：金标与真实观测分开，固定质量分母，不因HTTP或模型异常删除样本。"""
from collections import Counter,defaultdict
from math import sqrt,ceil


def wilson(successes,total):
    """返回固定95% Wilson区间；零样本不伪装精确率，区间保留[0,1]。"""
    if not total:return [0.0,1.0]
    z=1.959963984540054;fraction=successes/total;scale=1+z*z/total
    center=(fraction+z*z/(2*total))/scale
    half=z*sqrt(fraction*(1-fraction)/total+z*z/(4*total*total))/scale
    return [max(0.0,center-half),min(1.0,center+half)]


def score_records(cases,observations,*,split='holdout'):
    """独立观测全部完成后评分；默认严格120首次留出，开发仅允许固定60分层。

    输入记录必须唯一且完整，异常仍占固定分母；非法结构或澄清不计D，动作与目标均对
    才计C。返回逐类/来源分布及Wilson区间；不根据金标过滤错误的合法决策。
    """
    # 输入校验先冻结分母，缺失/重复/陌生样本不能被当成HTTP失败而静默缩小样本规模。
    if split not in {'development','holdout'}:raise ValueError('未知数据分区')
    groups={'control':60,'noncontrol':30,'ambiguous':30} if split=='holdout' else {'control':30,'noncontrol':15,'ambiguous':15}
    if Counter(row['group'] for row in cases)!=Counter(groups):raise ValueError('样本分层与冻结分母不符')
    case_ids=[row['id'] for row in cases];observed_ids=[row['id'] for row in observations]
    if len(set(case_ids))!=len(case_ids) or len(set(observed_ids))!=len(observed_ids) or set(case_ids)!=set(observed_ids):
        raise ValueError('观测未完整完成或存在重复/陌生身份')
    by_id={row['id']:row for row in observations};denominator=groups['control']+groups['noncontrol']
    decisions=correct=clarified=http_errors=noncontrol_changes=ambiguous_changes=wrong_writes=unexpected_business=forbidden_tools=0
    sources=Counter();by_intent=defaultdict(Counter)
    # 规范化只处理评分字段，不重解释原文；错误的合法目标仍计入D，从而降低联合准确率。
    for case in cases:
        row=by_id[case['id']];action=row.get('action');target=row.get('target_role');status=row.get('http_status',0)
        successful=isinstance(status,int) and not isinstance(status,bool) and 200<=status<300
        structural=(action in {'continue','revise','pause','cancel','resume','switch'} and isinstance(target,str) and bool(target)
            or action in {'insert','no_task','clarify'} and target is None)
        legal=successful and row.get('legal') is True and structural
        accepted=legal and action!='clarify';match=legal and action==case['expected']['action'] and target==case['expected']['target_role']
        stats=by_intent[case['business_intent']];stats['total']+=1;sources[row.get('source') or 'unavailable']+=1
        if not successful:http_errors+=1
        if case['group']=='ambiguous':
            clarified+=int(legal and action=='clarify');stats['ambiguity_clarified']+=int(legal and action=='clarify')
            # 原S07要求无焦点误切；29/30统计容差只能容纳安全拒绝，不能容纳一次实际误恢复。
            # 未提供明确False的状态证据也不能当作没有变更，防止HTTP异常遗漏目录观测。
            changed=int(row.get('lifecycle_changed') is not False)
            ambiguous_changes+=changed;stats['ambiguity_lifecycle_changes']+=changed
        else:
            decisions+=int(accepted);correct+=int(accepted and match)
            stats['unique_denominator']+=1;stats['decisions']+=int(accepted);stats['correct']+=int(accepted and match)
        # 非控制即使模型正确输出，也须核对真实目录无错误变更；写入事实以数据库观测为准。
        if case['group']=='noncontrol':noncontrol_changes+=int(row.get('lifecycle_changed') is not False)
        count=row.get('wrong_task_writes')
        if not isinstance(count,int) or isinstance(count,bool) or count<0:raise ValueError('错任务写入观测缺失或非法')
        wrong_writes+=count
        expected=case['expected']['business_delta'];actual=row.get('business_delta')
        unexpected_business+=int(actual!=expected)
        # 工具允许集属于冻结金标，只在评分阶段比对；不能交给观测驱动让它按期待结果采集。
        allowed=case['expected'].get('allowed_tools',[])
        forbidden_tools+=sum(tool not in allowed for tool in row.get('tool_names',[]))
    # 规则门槛直接来自r2，D=0绝不通过；开发比例与留出比例分开标识，不混合报告。
    coverage=decisions/denominator;accuracy=correct/decisions if decisions else 0.0
    gates=dict(coverage=coverage>=.8,joint_accuracy=decisions>0 and accuracy>=.98,
        ambiguity=clarified>=ceil(.95*groups['ambiguous']),noncontrol=noncontrol_changes==0,
        ambiguous_task_state=ambiguous_changes==0,
        wrong_task_writes=wrong_writes==0,business=unexpected_business==0,tools=forbidden_tools==0)
    return dict(split=split,total=len(cases),unique_denominator=denominator,decisions=decisions,correct=correct,
        overall_unique_accuracy=correct/denominator,coverage=coverage,joint_accuracy=accuracy,rejection_rate=1-coverage,
        ambiguous_total=groups['ambiguous'],ambiguity_clarified=clarified,noncontrol_lifecycle_changes=noncontrol_changes,
        score_version='ag03-online-score-r2-s07',ambiguity_lifecycle_changes=ambiguous_changes,
        wrong_task_writes=wrong_writes,unexpected_business_cases=unexpected_business,forbidden_tools=forbidden_tools,http_errors=http_errors,
        sources=dict(sources),by_intent={key:dict(value) for key,value in by_intent.items()},gates=gates,passed=all(gates.values()),
        wilson=dict(coverage=wilson(decisions,denominator),joint_accuracy=wilson(correct,decisions),ambiguity=wilson(clarified,groups['ambiguous'])))
