from typing import TypedDict, Annotated, List
from typing_extensions import NotRequired
from langchain_core.messages import BaseMessage
import operator

class QueryState(TypedDict):
    user_id: str          # 用户ID
    query: str            # 用户输入的查询内容
    messages: Annotated[List[BaseMessage], operator.add] # 聊天记录
    context: Annotated[str, operator.add]          # 上下文
    current_intent: int      # 当前意图 (如: 0: ChatNode, 1: Agent_as_tool, 2: FixedResponseNode)
    next_node: str           # 下一个节点名称
    # 以下字段由细粒度意图路由节点写入，使用 NotRequired 保持旧状态构造兼容。
    fine_intent: NotRequired[str]
    intent_confidence: NotRequired[float]
    intent_source: NotRequired[str]
    intent_template_version: NotRequired[str]
    intent_trace_id: NotRequired[str]
    intent_audit_error: NotRequired[str]
    intent_rule_version: NotRequired[str]
    intent_normalized_query: NotRequired[str]
    intent_cleaning_events: NotRequired[tuple[str, ...]]
    intent_lossy_cleanup: NotRequired[bool]
    is_composite: NotRequired[bool]
    complexity_confidence: NotRequired[float]
    execution_mode: NotRequired[str]
    # 下面的计划字段只供后续 DAG 节点使用，意图路由节点不得提前创建计划。
    dag_plan: NotRequired[dict]
    dag_plan_id: NotRequired[str]
    dag_planner_version: NotRequired[str]
    dag_plan_valid: NotRequired[bool]
    dag_planner_attempts: NotRequired[int]
    dag_validation_errors: NotRequired[tuple[str, ...]]
    dag_confirmed_task_ids: NotRequired[tuple[str, ...]]
    dag_execution_result: NotRequired[dict]
    dag_error: NotRequired[str]
