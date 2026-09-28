import re

from intent.models import ModelDecision


_PURE_GREETING_PHRASES = (
    "你好",
    "您好",
    "哈喽",
    "hello",
    "hi",
    "嗨",
    "早安",
    "早上好",
    "下午好",
    "晚上好",
    "很高兴认识你",
    "初次见面你好",
)

_SELF_INTRO_PHRASES = (
    "你是谁",
    "你是什么助手",
    "你是机器人吗",
    "你是人工客服吗",
    "你叫什么",
    "你的名字是什么",
    "你来自哪里",
    "你能做什么",
    "你会做什么",
    "你有什么能力",
    "你能帮我什么",
    "介绍一下你自己",
    "介绍你自己",
    "能介绍你吗",
    "你可以提供哪些服务",
)

# These signals only veto local greeting handling. They are intentionally not
# used to decide a fine-grained business intent.
_BUSINESS_SIGNALS = (
    "推荐",
    "餐厅",
    "餐馆",
    "火锅",
    "川菜",
    "菜品",
    "菜",
    "菜单",
    "订单",
    "配送",
    "外卖",
    "退款",
    "售后",
    "投诉",
    "优惠",
    "优惠券",
    "团购",
    "会员",
    "积分",
    "餐品",
    "商家",
    "骑手",
    "发票",
    "营业",
    "地址",
    "电话",
    "人均",
    "评分",
    "评价",
    "口碑",
    "想吃",
    "找吃",
    "点餐",
    "下单",
)

_PUNCTUATION = re.compile(r"[\s\u3000\r\n\t，。！？、：；,.!?;:‘’“”\"'（）()【】\[\]{}<>《》…]+")


def _normalize(query: str) -> str:
    return _PUNCTUATION.sub("", query.strip().lower())


class LocalRuleClassifier:
    """High-precision local classifier for obvious social greetings."""

    def classify(self, query: str) -> ModelDecision | None:
        if not isinstance(query, str) or not query.strip():
            return None

        normalized = _normalize(query)
        if not normalized:
            return None

        if any(signal in normalized for signal in _BUSINESS_SIGNALS):
            return None

        is_greeting = any(
            phrase in normalized
            for phrase in (*_PURE_GREETING_PHRASES, *_SELF_INTRO_PHRASES)
        )
        if not is_greeting:
            return None

        return ModelDecision(
            intent="greeting",
            confidence=1.0,
            scores={"greeting": 1.0},
        )
