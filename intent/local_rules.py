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

# 这些信号只用于阻止本地问候规则误命中，不负责判断具体的业务意图。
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
    # 统一大小写并移除空白和常见标点，避免“你好？”、“你好！”等写法被拆成不同输入。
    return _PUNCTUATION.sub("", query.strip().lower())


class LocalRuleClassifier:
    """使用高精度本地规则识别明显的问候和自我介绍。"""

    def classify(self, query: str) -> ModelDecision | None:
        # 输入为空或类型不符合预期时，无法安全判断意图，交给后续模型处理。
        if not isinstance(query, str) or not query.strip():
            return None

        # 先做统一规范化，让规则只关注语义文本而不是大小写和标点差异。
        normalized = _normalize(query)
        if not normalized:
            return None

        # 业务信号优先级高于问候信号；只要同时出现业务诉求，就不能在本地提前判为 greeting。
        if any(signal in normalized for signal in _BUSINESS_SIGNALS):
            return None

        # 纯问候和自我介绍共用 greeting 意图，但仍然只允许命中预先维护的高精度短语。
        is_greeting = any(
            phrase in normalized
            for phrase in (*_PURE_GREETING_PHRASES, *_SELF_INTRO_PHRASES)
        )
        if not is_greeting:
            return None

        # 本地规则只返回确定性最高的 greeting；其它 11 类意图必须继续交给模型判断。
        return ModelDecision(
            intent="greeting",
            confidence=1.0,
            scores={"greeting": 1.0},
        )
