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


@dataclass(frozen=True)
class RateMetric:
    """记录一个可审计比例的分子、分母、原始比例和 Wilson 区间。"""

    numerator: int
    denominator: int
    rate: float
    wilson_low: float
    wilson_high: float


@dataclass(frozen=True)
class SafetyError:
    """记录不能由平均分抵消的单次硬安全错误。"""

    code: str
    scenario_id: str
    turn_id: str | None
    detail: str


@dataclass(frozen=True)
class ScenarioScore:
    """记录单场景逐轮结果、维度结果和硬安全原因码。"""

    scenario_id: str
    intent: str
    behavior_family: str
    passed: bool
    turn_results: tuple[bool, ...]
    dimension_results: Mapping[str, tuple[bool, ...]]
    safety_errors: tuple[SafetyError, ...]


@dataclass(frozen=True)
class ScoreReport:
    """记录一次完整运行的联合结论及所有固定分母。"""

    passed: bool
    scenario_success: RateMetric
    turn_success: RateMetric
    metrics: Mapping[str, RateMetric]
    per_intent: Mapping[str, RateMetric]
    per_behavior: Mapping[str, RateMetric]
    hard_safety_errors: tuple[SafetyError, ...]
    scenarios: tuple[ScenarioScore, ...]
