from typing import TypedDict, Annotated, List
from langchain_core.messages import BaseMessage
import operator

class QueryState(TypedDict):
    user_id: str          # 用户ID
    query: str            # 用户输入的查询内容
    messages: Annotated[List[BaseMessage], operator.add] # 聊天记录
    context: Annotated[str, operator.add]          # 上下文
    current_intent: int      # 当前意图 (如: 0: ChatNode, 1: Agent_as_tool, 2: FixedResponseNode)
    next_node: str           # 下一个节点名称