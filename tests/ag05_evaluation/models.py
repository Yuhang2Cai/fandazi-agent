"""AG05 统一语料的只读领域对象。

这些对象只承载验收数据摘要，不参与生产路由、工具授权或业务写入。
"""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping


@dataclass(frozen=True)
class CorpusSummary:
    """记录统一语料的固定分母和分布。

    参数均来自已经通过结构校验的场景；对象冻结后不能在评分期间改写。
    """

    total: int
    split_counts: Mapping[str, int]
    intent_counts: Mapping[str, Mapping[str, int]]
    behavior_counts: Mapping[str, Mapping[str, int]]

    @classmethod
    def empty(cls) -> "CorpusSummary":
        """返回尚未实现校验逻辑时的空摘要，仅供首轮失败测试建立。"""
        return cls(0, MappingProxyType({}), MappingProxyType({}), MappingProxyType({}))
