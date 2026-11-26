"""TypeSafe 十三类单标签适配器，只请求 intent，不输出独立复合标志。
非法候选抛 InvalidModelOutput，由编排器执行重型兜底；本模块不生成计划或执行工具。
"""
import math
from collections.abc import Mapping
from typing import Any
from intent.models import INTENT_NAMES, IntentTemplate, ModelDecision
from service.telemetry import capture_model_usage

class InvalidModelOutput(ValueError):
    """表示模型结果无法安全路由的稳定异常。"""

def build_decision_state(query: str) -> str:
    """提供团购背景并保留原文；独立目标边界由共享模板补充。"""
    return (
        "应用背景：大众点评类美食 APP，餐饮到店团购业务。\n"
        "范围：门店、固定团购套餐、订单与团购券、优惠券查询、退款申请、评价、投诉和帮助。\n"
        "无外卖配送、骑手、收货地址、真实退款到账或优惠券写操作。\n"
        "先按模板检查可分别交付的独立业务结果，再选择唯一 intent；两个以上独立业务目标选择 composite。\n"
        "不要按首个动作或主意图覆盖其他目标；普通类只用于一个独立业务目标。\n"
        "礼貌问候不增加目标；筛选条件、同动作批量对象、购买退款的查询准备确认不算复合。\n"
        f"用户当前输入：\n{query}"
    )

def validate_scores(choice: str, confidence: Any, probabilities: Any) -> dict[str, float]:
    """校验标签、有限概率和最高候选关系；非法值抛 InvalidModelOutput。"""
    # 输入校验：布尔值不是概率，字符串不得静默转成可信数值。
    if choice not in INTENT_NAMES:
        raise InvalidModelOutput("未知意图")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not math.isfinite(confidence) or not 0 <= confidence <= 1:
        raise InvalidModelOutput("confidence 必须是有限概率")
    if not isinstance(probabilities, Mapping) or not probabilities:
        raise InvalidModelOutput("probabilities 必须是非空映射")
    # 数据规范化：每个候选必须属于入口目录，不丢弃错误字段后拼出结果。
    scores = {}
    for name, value in probabilities.items():
        if name not in INTENT_NAMES or isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 1:
            raise InvalidModelOutput("候选标签或概率非法")
        scores[name] = float(value)
    if choice not in scores or scores[choice] != max(scores.values()):
        raise InvalidModelOutput("最终意图与最高候选不一致")
    return scores

class DecisionModelAdapter:
    """把一次 SDK 选择响应转换为唯一 ModelDecision。"""
    def __init__(self, client: Any, template: IntentTemplate):
        """注入配置好的客户端和模板，不读取密钥或生成业务计划。"""
        self._client, self._template = client, template

    def classify(self, query: str,context=None) -> ModelDecision:
        """调用一次单问题分类；可选固定会话核算实际 state/questions，异常仍交原兜底。"""
        request=dict(model='decision-model-preview',state=build_decision_state(query if context is None else ''),
            questions={'intent':self._template.to_choice_question()})
        if context is not None:
            # 原句由固定视图末条完整承载，不把补全句送回本地规则；问题结构与十三标签不变。
            request=context.render('fast_classify',query,request)
        result = self._client.system_one(**request)
        # 转换前保留供应商计数；归属外层一次逻辑调用，不改变意图契约或触发额外请求。
        capture_model_usage(result)
        # SDK 使用属性协议；不存在 nouls 是新分类契约的正常情况。
        try:
            answer = result.choices["intent"]
            scores = validate_scores(answer.choice, answer.confidence, answer.probabilities)
            return ModelDecision(answer.choice, float(answer.confidence), scores)
        except (AttributeError, KeyError, TypeError) as error:
            raise InvalidModelOutput("决策模型缺少有效 intent 结果") from error
