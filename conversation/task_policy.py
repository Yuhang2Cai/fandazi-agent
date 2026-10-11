"""AG03十三类任务归属策略：新run沿用原分类器，任务类型和允许跟进由审核表确定。

不识别自然语言，不扩展17工具白名单；purpose由原结构化解释验证。跨task只能显式引用
并经后端核验对象，限制/纠正/停点/确认不能跨任务复制；复合自动重规划仍留给AG04。
"""
from conversation.intent_policy import PURPOSES
from conversation.tasks import TaskConflict


# 新目标类型按实际业务目的分开；group_buy_order的query不能误建购买交易任务。
TASK_KINDS={'store_recommendation':'selection','deal_recommendation':'selection','store_info':'lookup',
    'review_query':'lookup','coupon':'lookup','faq':'lookup','refund_after_sale':'transaction','complaint':'transaction',
    'greeting':None,'out_of_scope':None,'chitchat':'chat','composite':'composite'}
# 仅选择任务可以在推荐完成后继续读取同对象信息；购买始终建立独立交易任务。
SELECTION_FOLLOWUPS={'store_recommendation':frozenset({'store_recommendation','store_info','review_query','deal_recommendation'}),
    'deal_recommendation':frozenset({'deal_recommendation','store_info','review_query'})}


def task_kind(intent,purpose):
    """按真实分类和受控目的返回任务类型或无任务；非法目的抛TaskConflict，不先暂停原任务。"""
    if intent=='composite':
        if purpose!='mixed':raise TaskConflict('复合目标目的无效')
        return 'composite'
    if intent not in PURPOSES or purpose not in PURPOSES[intent]:raise TaskConflict('目标意图或目的无效')
    if purpose=='unsupported' or intent in {'greeting','out_of_scope'}:return None
    if intent=='group_buy_order':return 'lookup' if purpose=='query' else 'transaction'
    return TASK_KINDS[intent]


def same_task_followup(task,intent,purpose,*,object_source_verified=False,independent_goal=False):
    """终态run跟进归属校验；新run仍分类且对象有明确来源，不复活终态task或借表扩大当前run权限。"""
    if task is None or task.get('lifecycle')!='active' or independent_goal:return False
    if task.get('activeRunId') is not None:raise TaskConflict('在途run不得重新分类改变意图')
    kind=task_kind(intent,purpose)
    if task.get('taskKind')=='chat':return intent=='chitchat' and kind=='chat'
    if task.get('taskKind')!='selection' or task.get('stopPoint',{}).get('kind')!='awaiting_followup':return False
    if intent not in SELECTION_FOLLOWUPS.get(task['intent'],()):return False
    # 同类筛选可仅沿用本任务有效条件；换信息维度/跨推荐类必须核验同对象显式引用。
    return intent==task['intent'] or object_source_verified
