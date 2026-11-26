"""单标签快模型拒收策略：分数不可靠或已声明语义边界未验证时进入原重型兜底。"""
import math
from intent.models import INTENT_NAMES, ModelDecision

class DecisionPolicy:
    """只决定模型结果是否可信，不独立决定复合执行模式。"""
    def __init__(self, confidence_threshold: float, margin_threshold: float, require_fallback_intents=()):
        """保存概率门槛，非法配置抛 ValueError，阻止残缺策略运行。"""
        for value in (confidence_threshold, margin_threshold):
            if isinstance(value, bool) or not math.isfinite(value) or not 0 <= value <= 1:
                raise ValueError("阈值必须是有限的 0 到 1 数值")
        self.confidence_threshold, self.margin_threshold = confidence_threshold, margin_threshold
        if not isinstance(require_fallback_intents,(tuple,list,frozenset,set)) or any(item not in INTENT_NAMES for item in require_fallback_intents):
            raise ValueError("require_fallback_intents 必须只包含合法意图")
        self.require_fallback_intents=frozenset(require_fallback_intents)

    def evaluate(self, result: ModelDecision) -> tuple[bool, str | None]:
        """输入校验后返回接受状态与稳定原因，不修改最终标签。"""
        # 独立校验直接构造的结果，防止其他调用方绕过适配器后进入执行。
        if result.intent not in INTENT_NAMES or not math.isfinite(result.confidence) or not 0 <= result.confidence <= 1:
            raise ValueError("分类标签或置信度非法")
        if any(name not in INTENT_NAMES or isinstance(score, bool) or not math.isfinite(score) or not 0 <= score <= 1 for name, score in result.scores.items()):
            raise ValueError("分类候选非法")
        if result.intent not in result.scores or result.scores[result.intent] != max(result.scores.values()):
            raise ValueError("最终标签必须是最高候选")
        # 按置信度、候选数量、分差的稳定顺序拒收；等值使用容差处理浮点运算误差。
        if result.confidence < self.confidence_threshold:
            return False, "low_confidence"
        if len(result.scores) < 2:
            return False, "insufficient_candidates"
        scores = sorted(result.scores.values(), reverse=True)
        margin = scores[0] - scores[1]
        if margin < self.margin_threshold and not math.isclose(margin, self.margin_threshold, abs_tol=1e-12):
            return False, "ambiguous_scores"
        # 分数达标不能证明已发现的规则/操作边界正确；不读取输入子串、不替快模型指定另一个标签。
        # 快层仍真实调用，拒收后由原重型层独立判定；重型失败继续范围外，禁止退回原错误选择。
        if result.intent in self.require_fallback_intents:
            return False, "knowledge_boundary_unverified"
        return True, None
