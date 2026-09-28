"""决策模型提示词 v2 实验。

本实验只新增提示词实验代码，不修改当前 decisionNode.py。
模型、接口和 100 条测试数据保持不变，用于比较提示词 v2 的分类效果。
"""

from __future__ import annotations

import logging
import sys
import time
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from node.base_node import decisionNode
from tests.compare_intent_routing import TEST_CASES


PROMPT_V2_QUESTION = {
    "type": "choice",
    "instructions": (
        "你是外卖平台的意图分类器，不要回答用户问题，只返回一个路由编号。"
        "必须严格按照以下顺序判断："
        "第一步，判断用户是否明确提出外卖业务需求；"
        "第二步，如果不是外卖业务，再判断是否只是问候或询问助手身份；"
        "第三步，剩余内容全部归为普通闲聊。"
        "只有出现外卖领域证据时才能选择业务处理。外卖领域证据包括订单、外卖、"
        "餐厅、商家、菜品、菜单、点餐、配送、骑手、退款、售后、优惠券、优惠活动、"
        "会员积分、收货地址、配送费、发票，以及明确的食物或用餐需求。"
        "如果一句话同时包含问候和外卖需求，选择业务处理。"
        "如果只是‘你好’‘你是谁’‘你能做什么’等问候或自我介绍，选择自我介绍/问候。"
        "如果没有外卖领域证据，也不是问候或自我介绍，选择普通闲聊。"
        "‘你好，有什么推荐的’在本外卖场景中视为业务处理。"
        "禁止根据‘有什么’‘帮我’‘想要’‘推荐’等泛化词单独判断为业务，"
        "但‘推荐美食’‘推荐餐厅’‘推荐菜品’属于业务。"
        "只返回数字 0、1 或 2，不要输出解释、标点、Markdown 或其他文字。"
    ),
    "criteria": {
        "0": (
            "普通闲聊：没有外卖领域证据，也不是问候或自我介绍。包括天气、心情、"
            "笑话、故事、数学、学习、翻译、电影、新闻、科学问题、无意义符号等。"
            "例如：今天心情不好；今天天气怎么样；给我讲个笑话；什么是人工智能；"
            "请翻译hello；测试一下你在不在。"
        ),
        "1": (
            "外卖业务处理：明确涉及外卖平台业务或食物用餐需求。包括餐厅、商家、"
            "菜品、菜单、点餐、订单、配送、骑手、退款、售后、优惠券、活动、会员、"
            "积分、发票、收货地址、配送费，以及具体食物或用餐推荐。"
            "例如：我想吃麻婆豆腐；查看我的订单；外卖洒了怎么退款；"
            "有没有低脂餐推荐；你好，有什么推荐的。"
        ),
        "2": (
            "自我介绍或问候：只包含打招呼，或询问助手的身份、名字、能力、来源。"
            "不能包含任何外卖业务需求。包括：你好；您好；你是谁；你叫什么名字；"
            "你能做什么；介绍一下你自己；hello。"
        ),
    },
}


ROUTE_MAP = {
    "0": "ChatNode",
    "1": "sub_graph",
    "2": "FixedResponseNode",
}


def classify(query: str) -> str:
    response = decisionNode.client.system_one(
        model="decision-model-preview",
        state=query,
        questions={"route": PROMPT_V2_QUESTION},
    )
    choice = str(response.choices["route"].choice)
    if choice not in ROUTE_MAP:
        raise ValueError(f"模型返回了未知路由: {choice!r}")
    return ROUTE_MAP[choice]


def main() -> None:
    logging.disable(logging.CRITICAL)
    results = []
    started_at = time.perf_counter()

    for index, case in enumerate(TEST_CASES, start=1):
        case_started_at = time.perf_counter()
        predicted = "ERROR"
        error = ""
        try:
            predicted = classify(case["query"])
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"

        results.append(
            {
                "index": index,
                "query": case["query"],
                "expected": case["expected"],
                "predicted": predicted,
                "correct": predicted == case["expected"] and not error,
                "elapsed": time.perf_counter() - case_started_at,
                "error": error,
            }
        )

        if index % 10 == 0:
            print(f"已完成 {index}/{len(TEST_CASES)}")

    total_elapsed = time.perf_counter() - started_at
    correct = sum(item["correct"] for item in results)
    print("\n当前决策模型 + 提示词 v2")
    print("=" * 65)
    print(f"准确率: {correct}/{len(results)} ({correct / len(results):.2%})")
    print(f"总耗时: {total_elapsed:.3f}s")
    print(f"平均耗时: {total_elapsed / len(results):.3f}s/次")
    print(f"异常数: {sum(bool(item['error']) for item in results)}")

    print("\n各意图准确率")
    for label in ("ChatNode", "sub_graph", "FixedResponseNode"):
        group = [item for item in results if item["expected"] == label]
        group_correct = sum(item["correct"] for item in group)
        print(f"{label}: {group_correct}/{len(group)} ({group_correct / len(group):.2%})")

    wrong = [item for item in results if not item["correct"]]
    print(f"\n错误样例: {len(wrong)} 条")
    for item in wrong:
        detail = f" | 错误={item['error']}" if item["error"] else ""
        print(
            f"{item['index']:>3}. {item['query']} | "
            f"期望={item['expected']} | 预测={item['predicted']}{detail}"
        )


if __name__ == "__main__":
    main()
