from intent.models import ModelDecision


class DecisionPolicy:
    """根据置信度和候选分差判断模型结果是否值得直接采用。"""

    def __init__(self, confidence_threshold: float, margin_threshold: float):
        """保存两个回退阈值，并在启动时拒绝非法配置。"""
        if not 0 <= confidence_threshold <= 1:
            raise ValueError("confidence_threshold 必须在 0 到 1 之间")
        if not 0 <= margin_threshold <= 1:
            raise ValueError("margin_threshold 必须在 0 到 1 之间")
        self.confidence_threshold = confidence_threshold
        self.margin_threshold = margin_threshold

    def evaluate(self, result: ModelDecision) -> tuple[bool, str | None]:
        """返回是否接受结果以及不接受时的稳定原因编码。"""
        # 置信度是模型对最终选择的整体判断，超出概率范围说明响应本身非法。
        if not 0 <= result.confidence <= 1:
            raise ValueError("confidence 必须在 0 到 1 之间")
        if not 0 <= result.complexity_confidence <= 1:
            raise ValueError("complexity_confidence 必须在 0 到 1 之间")

        # 先检查置信度，避免低质量结果因为候选分数看似分离而被误接受。
        if result.confidence < self.confidence_threshold:
            return False, "low_confidence"

        # 复杂度决定是否进入 DAG；复杂度判断不可靠时必须交给第三层重新确认。
        if result.complexity_confidence < self.confidence_threshold:
            return False, "low_complexity_confidence"

        # 只比较最高和次高候选；分数过近表示模型在两个意图之间没有做出清晰选择。
        scores = sorted(result.scores.values(), reverse=True)
        if len(scores) >= 2 and scores[0] - scores[1] < self.margin_threshold:
            return False, "ambiguous_scores"

        return True, None
