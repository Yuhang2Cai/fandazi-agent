"""AG08召回评估：只判定冻结来源与样本身份，不将来源匹配冒充语义正确。"""

import json
from collections import Counter
from pathlib import Path


def assess_retrieval(case, rows):
    """返回完整召回、精确来源和正确空集；语义审核始终留待真实逐主张判断。"""
    required = set(case["required_ids"])
    actual = {row["id"] for row in rows}
    # 一些问法可由不同已审核条目独立回答，备选集合必须在看到结果之前固定。
    alternatives = [required] + [set(values) for values in case.get("source_alternatives", [])]
    return {
        "complete_recall": case["answerable"] and any(values <= actual for values in alternatives),
        "exact_sources": any(values == actual for values in alternatives),
        "correct_abstention": not case["answerable"] and not actual,
        "actual_ids": sorted(actual),
        "semantic_review": "pending",
    }


def validate_observations(cases, observations):
    """核对全部观测的唯一身份，缺行、多行或重复都会抛出ValueError。"""
    expected = [case["id"] for case in cases]
    actual = [row["id"] for row in observations]
    if len(set(expected)) != len(expected) or len(set(actual)) != len(actual):
        raise ValueError("题集或结果存在重复身份")
    if set(expected) != set(actual):
        raise ValueError(f"样本缺失或多余：缺失={sorted(set(expected)-set(actual))}；多余={sorted(set(actual)-set(expected))}")


def evaluate(cases, observations):
    """按冻结分母汇总逐题召回，明确不产出语义正确率或HTTP成功率。"""
    validate_observations(cases, observations)
    by_id = {row["id"]: row for row in observations}
    results = []
    for case in cases:
        observation = by_id[case["id"]]
        if observation.get("question") != case["question"]:
            raise ValueError("结果问题与冻结输入不一致：" + case["id"])
        results.append({"id": case["id"], "topic": case["topic"], "question": case["question"], **assess_retrieval(case, observation["rows"])})
    answerable = sum(case["answerable"] for case in cases)
    return {
        "scope": "仅真实组件召回统计；语义和HTTP/模型链路未验证",
        "total": len(cases), "answerable": answerable, "unanswerable": len(cases)-answerable,
        "complete_recall_count": sum(row["complete_recall"] for row in results),
        "correct_abstention_count": sum(row["correct_abstention"] for row in results),
        "exact_source_count": sum(row["exact_sources"] for row in results),
        "topics": dict(Counter(case["topic"] for case in cases)), "results": results,
    }


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="核查AG08冻结输入与真实组件观测")
    parser.add_argument("cases", type=Path)
    parser.add_argument("observations", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    cases = json.loads(args.cases.read_text(encoding="utf-8"))["cases"]
    observations = json.loads(args.observations.read_text(encoding="utf-8"))["observations"]
    summary = evaluate(cases, observations)
    # 输出必须另建，不能覆盖首次失败或前一代统计。
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(summary, stream, ensure_ascii=False, indent=2)
    print(json.dumps({key: value for key, value in summary.items() if key not in {"results", "topics"}}, ensure_ascii=False))
