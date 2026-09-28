"""
百炼决策模型 - 外卖意图路由（可直接运行版本）
模型：decision-model-preview
"""
import os
import logging
import sys
from pathlib import Path
from typing import Literal
from dotenv import load_dotenv
load_dotenv()   # 关键：加载 .env

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from typesafe_sdk import TypeSafeClient
from langgraph.types import Command
from langchain_core.messages import HumanMessage
from states.QueryState import QueryState

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# ============ 配置 ============
# 请确保已设置环境变量 DASHSCOPE_API_KEY
# Linux/macOS: export DASHSCOPE_API_KEY="sk-xxxxxxxx"
# Windows PowerShell: $env:DASHSCOPE_API_KEY = "sk-xxxxxxxx"
client = TypeSafeClient(
    api_key=os.environ["DASHSCOPE_API_KEY"],
    base_url="https://ws-9h27jfsn38izuj2y.cn-beijing.maas.aliyuncs.com/compatible-mode",
)

# ============ 路由问题定义 ============
ROUTER_QUESTION = {
    "type": "choice",
    "instructions": (
        "你是智能外卖平台的意图路由器。只返回最匹配的路由编号。"
        "1=业务处理，2=自我介绍/问候，0=其他闲聊。"
        "如果一句话同时包含问候和业务需求，选择1。"
    ),
    "criteria": {
        "1": (
            "业务处理：需要查询或处理外卖业务的问题，包括找吃的、菜品推荐、"
            "具体点餐需求、查菜单价格、订单状态、物流配送、退款售后、客服政策、"
            "优惠券、活动、会员积分。例：我想吃麻婆豆腐；查看我昨天的订单；"
            "外卖洒了怎么退款；现在有什么划算的优惠券吗；你好，有什么推荐的。"
        ),
        "2": (
            "自我介绍/问候：仅包含打招呼或询问AI/客服自身身份能力。"
            "例：你好呀；你是谁；你能做什么；介绍一下你自己。不能包含外卖业务需求。"
        ),
        "0": (
            "其他闲聊：不涉及外卖业务，也不是标准问候或自我介绍。"
            "例：今天心情不好；今天天气怎么样；无意义符号。"
        ),
    },
}

ROUTE_MAP = {
    "0": "ChatNode",
    "1": "sub_graph",
    "2": "FixedResponseNode",
}

CONFIDENCE_THRESHOLD = 0.7

BUSINESS_SIGNALS = (
    "推荐", "有什么", "想吃", "吃", "菜", "菜单", "多少钱", "价格", "订单",
    "物流", "配送", "到哪", "退款", "退", "售后", "投诉", "优惠", "券",
    "划算", "活动", "会员", "积分", "商家", "外卖",
)

SELF_INTRO_SIGNALS = (
    "你好", "您好", "哈喽", "hello", "hi", "早安", "你是谁", "你是",
    "你叫什么", "你能做什么", "介绍一下你自己",
)


def _is_self_intro_without_business(query: str) -> bool:
    normalized_query = query.strip().lower()
    has_self_intro_signal = any(signal in normalized_query for signal in SELF_INTRO_SIGNALS)
    has_business_signal = any(signal in normalized_query for signal in BUSINESS_SIGNALS)
    return has_self_intro_signal and not has_business_signal

# ============ 路由节点 ============
def router_node(
    query_state: QueryState
) -> Command[Literal["ChatNode", "sub_graph", "FixedResponseNode"]]:
    """路由节点（百炼决策模型版）"""
    logger.info("开始执行 router_node 节点")
    query = query_state["query"]

    if _is_self_intro_without_business(query):
        logger.info("命中纯问候/自我介绍规则，路由到 FixedResponseNode")
        return Command(
            update={"current_intent": 2},
            goto="FixedResponseNode",
        )

    result = client.system_one(
        model="decision-model-preview",
        state=query,
        questions={"route": ROUTER_QUESTION},
    )


    # ✅ 正确访问方式
    answer = result.choices["route"]
    choice = answer.choice
    confidence = answer.confidence
    logger.info(
        f"决策模型判定 {choice}，置信度 {confidence:.2f}，"
        f"概率 {answer.probabilities}"
    )

    if confidence < CONFIDENCE_THRESHOLD:
        logger.warning("置信度不足，兜底到 ChatNode")
        choice = "0"

    route_target = ROUTE_MAP[choice]

    update = {"current_intent": int(choice)}
    if route_target == "ChatNode":
        update["messages"] = [HumanMessage(content=query)]

    return Command(update=update, goto=route_target)

# ============ 测试入口 ============
if __name__ == "__main__":
    test_queries = [
        "你好呀",
        "你是谁？",
        "我想吃麻婆豆腐",
        "查看我昨天的订单",
        "外卖洒了怎么退款",
        "今天心情不好",
        "现在有什么划算的优惠券吗？",
        "今天天气怎么样?",
        "你好，有什么推荐的",
    ]

    print("=" * 60)
    print("开始测试意图路由")
    print("=" * 60)

    for q in test_queries:
        state = {"query": q}
        try:
            cmd = router_node(state)
            print(f"{q!r:35} → {cmd.goto}")
        except Exception as e:
            print(f"{q!r:35} → 错误: {e}")

    print("=" * 60)
    print("测试完成")
    print("=" * 60)
