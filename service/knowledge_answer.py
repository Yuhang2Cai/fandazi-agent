"""审核知识正文的共同消费边界：保留完整片段，结构不完整时拒绝形成成功回答。

输入只来自已校验的Spring工具结果；本模块不解析引用字符串授予信任，也不替代Spring
数据库中的来源绑定、版本撤回和最终交付许可。它不调用模型、不改写正文、不访问用户记忆。
"""

from collections.abc import Mapping


def knowledge_fragments(result):
    """返回完整且来源ID唯一的正文列表；空、畸形或重复来源返回空列表供调用者澄清。

    不截断答案或限制为首条/五条，因为任何后续片段都可能包含退款例外等必要条件。
    已有工具Schema负责网络结构检查，这里仍防御旧检查点与内部恢复直接传来的不完整数据。
    """
    rows = result.get("faqs") if isinstance(result, Mapping) else None
    if not isinstance(rows, list) or not rows:
        return []
    seen, answers = set(), []
    for row in rows:
        # 先检查完整来源与原文；一条坏片段会使整组未知，不能丢掉该条件后报告其余已足够。
        if not isinstance(row, Mapping) or any(not isinstance(row.get(key), str) or not row[key].strip()
                                               for key in ("id", "question", "answer")):
            return []
        if row["id"] in seen:
            return []
        seen.add(row["id"])
        answers.append(row["answer"])
    return answers
