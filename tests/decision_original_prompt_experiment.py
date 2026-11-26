"""使用原 routerNode 提示词规则调用当前决策模型的对照实验。

实验目的：
    保持当前决策模型不变，将原 routerNode 的提示词规则和示例迁移到
    system_one 的结构化 choice 配置中，且不添加本地规则或置信度后处理，
    用于观察提示词变化对准确率的影响。

运行方式：
    C:/Users/caid0/anaconda3/envs/pinnT/python.exe tests/decision_original_prompt_experiment.py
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


# 保留原 router_prompt 的分类规则、优先级和示例，但通过当前决策模型的
# system_one 接口提交，避免普通 ChatOpenAI 接口找不到 decision-model-preview。
ORIGINAL_PROMPT_QUESTION = {
    "type": "choice",
    "instructions": (
        "你是一个智能外卖平台的意图分析助手，负责解析用户输入的 Query，并将其分发到对应的处理逻辑。"
        "只返回阿拉伯数字。"
        "返回 1 表示业务处理：需要查询后端数据（菜品、订单、优惠券、规则）才能回答，"
        "包括找吃的、查推荐、查订单状态、查物流、咨询优惠活动、查客服政策、具体点餐需求。"
        "返回 2 表示自我介绍/问候：仅包含打招呼或咨询 AI 自身（身份、能力、制作者），"
        "包括你好、早安、你是谁、你能做什么、介绍一下你自己。"
        "返回 0 表示其他闲聊：既不涉及业务，也不是标准的自我介绍，"
        "包括问天气（除非外卖相关）、心情吐槽、无意义符号、逻辑问题以及其他内容。"
        "分类优先级为 1 > 0 > 2；如果包含多个意图，优先按照业务需求返回。"
        "如果用户说‘你好，有什么推荐的’，必须返回 1。"
        "只返回 0、1 或 2，不要包含解释、标点或其他文字。"
        "示例：你好呀->2；你是谁？->2；你能帮我点外卖吗？->2；"
        "我想吃麻婆豆腐->1；查看我昨天的订单->1；外卖洒了怎么退款->1；"
        "今天心情不好->0；到底在搞什么鬼->0；今天有什么推荐的美食->1；"
        "今天天气怎么样->0；现在有什么划算的优惠券吗->1。"
    ),
    "criteria": {
        "0": "其他非外卖闲聊，包括天气、心情、逻辑问题、无意义符号和不能归入业务或自我介绍的内容。",
        "1": "外卖业务处理，包括菜品、餐厅、订单、配送、退款、优惠券、活动、会员、客服政策和点餐需求。",
        "2": "仅限问候或询问助手身份、能力、名字、制作者等自我介绍内容。",
    },
}


def parse_route(choice: str) -> str:
    route_map = {
        "0": "ChatNode",
        "1": "sub_graph",
        "2": "FixedResponseNode",
    }
    if choice not in route_map:
        raise ValueError(f"模型返回了未知路由: {choice!r}")
    return route_map[choice]


def main() -> None:
    logging.disable(logging.CRITICAL)
    results = []
    started_at = time.perf_counter()

    for index, test_case in enumerate(TEST_CASES, start=1):
        query_started_at = time.perf_counter()
        predicted = "ERROR"
        error = ""
        raw_content = ""
        try:
            response = decisionNode.client.system_one(
                model="decision-model-preview",
                state=test_case["query"],
                questions={"route": ORIGINAL_PROMPT_QUESTION},
            )
            answer = response.choices["route"]
            raw_content = str(answer.choice).strip()
            predicted = parse_route(raw_content)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"

        results.append(
            {
                "index": index,
                "query": test_case["query"],
                "expected": test_case["expected"],
                "predicted": predicted,
                "correct": predicted == test_case["expected"] and not error,
                "elapsed": time.perf_counter() - query_started_at,
                "error": error,
                "raw": raw_content,
            }
        )

        if index % 10 == 0:
            print(f"已完成 {index}/{len(TEST_CASES)}")

    total_elapsed = time.perf_counter() - started_at
    correct = sum(item["correct"] for item in results)

    print("\n当前决策模型 + 原 routerNode 提示词")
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
        detail = f" | 原始输出={item['raw']}" if item["raw"] else ""
        if item["error"]:
            detail += f" | 错误={item['error']}"
        print(
            f"{item['index']:>3}. {item['query']} | "
            f"期望={item['expected']} | 预测={item['predicted']}{detail}"
        )


if __name__ == "__main__":
    main()
