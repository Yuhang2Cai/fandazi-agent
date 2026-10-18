"""任务控制前缀的分类焦点提取。

本模块不识别业务意图，也不修改审计原文；它只在人工限定的完整句法成立时，
把“保留已完成结果、这次只要……”之后的非空业务子句提供给第二、三层模型。
"""
import re
from typing import Any


_CONTROL_FOCUS = re.compile(
    r"^(?:请)?保留(?:已经|此前|之前)?完成的(?:结果|事项|部分)[，,]\s*"
    r"(?:这次|现在)?只(?:需要|要)(?P<focus>.+)$"
)


def focus_business_request(query: Any) -> Any:
    """返回可供模型分类的业务焦点；结构不完整或非前置控制句时原样返回。

    参数 query 是完整用户原文；返回值始终是原文自身或其中的连续后缀，因而不能
    创造新的业务词。调用方仍须把完整 query 用于本地整句规则、审计和任务控制。
    """
    # 非文本输入交还既有校验链处理，避免该纯文本辅助函数吞掉类型错误。
    if not isinstance(query, str):
        return query
    match = _CONTROL_FOCUS.fullmatch(query.strip())
    if match is None:
        return query
    # 只返回原文中的连续非空后缀；空后缀仍保留原句，交给模型按原规则判断。
    focus = match["focus"].strip()
    return focus or query
