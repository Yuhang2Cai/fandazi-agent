"""实现第一层人工审核整句规则分类。

第一层只允许查询 ``local_exact_intents.yaml`` 构建的规范化整句索引，不执行关键词、
前缀、子串或模糊匹配。规则配置加载失败时整个第一层进入禁用状态，所有请求继续交给
第二层模型处理，避免部分配置导致错误的本地终结。
团购默认仅加载最小新版；config/baselines/ 中的完整旧语料不自动合并或作为后备配置。
"""

from pathlib import Path

from intent.local_exact_template_loader import LocalExactTemplate, load_local_exact_template
from intent.local_text_cleaner import normalize_for_exact_match
from intent.models import INTENT_NAMES, ModelDecision
from utils.logger_handler import logger


class LocalRuleClassifier:
    """使用人工审核的规范化整句哈希索引执行高精度本地分类。"""

    def __init__(self, template_path: Path | None = None):
        """加载一次本地规则文件，并在配置异常时永久禁用当前实例。"""
        project_root = Path(__file__).resolve().parents[1]
        self._template_path = template_path or project_root / "config" / "local_exact_intents.yaml"
        self._template: LocalExactTemplate | None = None
        self._last_failure_reason = "local_rule_unavailable"

        # 规则只在实例创建时加载一次；失败后不在每个请求中重复读取和刷屏报错。
        # 仅传入当前团购标签白名单；即便显式指定整份旧基线，也会因旧标签而整体禁用。
        try:
            self._template = load_local_exact_template(
                self._template_path,
                INTENT_NAMES,
            )
        except (OSError, ValueError) as exc:
            logger.error(
                "第一层本地规则加载失败 path=%s error_type=%s error=%s，已禁用本地规则",
                self._template_path,
                type(exc).__name__,
                str(exc),
            )

    @property
    def last_failure_reason(self) -> str:
        """返回最近一次未命中的稳定原因，供三层编排日志和审计统计使用。"""
        return self._last_failure_reason

    @property
    def available(self) -> bool:
        """返回本实例是否成功加载完整规则索引，供影子评测区分配置异常。"""
        return self._template is not None

    def classify(self, query: str) -> ModelDecision | None:
        """清洗输入并执行一次整句哈希查询，命中失败时返回 None。"""
        # 配置加载失败时不使用任何残缺索引，避免错误意图直接终结请求。
        if self._template is None:
            self._last_failure_reason = "local_rule_unavailable"
            return None

        cleaning = normalize_for_exact_match(query)
        if "invalid_input" in cleaning.cleaning_events or not cleaning.normalized_query:
            self._last_failure_reason = "empty_input"
            return None

        # URL、危险 HTML、正文装饰符等可能改变语义的清洗结果不得进入第一层。
        if cleaning.lossy_cleanup:
            self._last_failure_reason = "lossy_cleanup"
            return None

        # 只有规范化后的整句作为哈希键完全存在时才允许本地终结。
        intent = self._template.index.get(cleaning.normalized_query)
        if intent is None:
            self._last_failure_reason = "exact_rule_miss"
            return None

        self._last_failure_reason = "matched"
        return ModelDecision(
            intent=intent,
            confidence=1.0,
            scores={intent: 1.0},
            rule_version=self._template.version,
            normalized_query=cleaning.normalized_query,
            cleaning_events=cleaning.cleaning_events,
            lossy_cleanup=False,
        )
