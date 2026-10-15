"""GR-03 十三类目标策略目录。

本模块只返回冻结枚举、澄清条件和工具允许集，不调用模型、网络、数据库，也不签发业务授权。
工具阶段、对象来源和确认凭证仍由 ``conversation.intent_policy`` 与 Spring 二次核验。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


PRESERVED_FACTS = ("objects", "constraints", "corrections", "incomplete_items")


@dataclass(frozen=True)
class IntentGoalRule:
    """单类意图的目标边界；用于建合同和澄清，不直接代表目标已经满足。"""

    business_goal: bool
    completion_basis: str
    missing_action: str
    allowed_tools: frozenset[str]
    purposes: frozenset[str]
    preserved_facts: tuple[str, ...]
    clarify_when: tuple[str, ...]
    correction_policy: str


def _rule(
    business_goal: bool,
    completion_basis: str,
    missing_action: str,
    tools: Iterable[str],
    purposes: Iterable[str],
    clarify_when: tuple[str, ...],
    correction_policy: str,
) -> IntentGoalRule:
    """集中构造不可变规则，确保每类都显式保留四类事实。"""
    return IntentGoalRule(
        business_goal=business_goal,
        completion_basis=completion_basis,
        missing_action=missing_action,
        allowed_tools=frozenset(tools),
        purposes=frozenset(purposes),
        preserved_facts=PRESERVED_FACTS,
        clarify_when=clarify_when,
        correction_policy=correction_policy,
    )


# 目录逐项对应冻结规格 3.4 和独立 intent13 金标；它描述目标语义，不扩大既有工具能力。
RULES: dict[str, IntentGoalRule] = {
    "greeting": _rule(False, "response", "respond", (), ("chat",), ("原任务存在时保留原停点",), "不覆盖原业务事实"),
    "chitchat": _rule(False, "response", "respond", (), ("chat",), ("闲聊不能补业务槽位",), "不把闲聊当作恢复授权"),
    "out_of_scope": _rule(False, "boundary", "explain_boundary", (), ("unsupported",), ("请求超出能力边界",), "保留原任务并说明边界"),
    "store_recommendation": _rule(True, "verified_store_candidates", "clarify_or_adjust", ("search_stores", "get_store_detail", "list_deal_packages"), ("query",), ("位置缺失", "限制不可验证", "没有符合候选"), "只失效受纠正条件影响的读取"),
    "deal_recommendation": _rule(True, "verified_deal_candidates", "clarify_or_adjust", ("get_deal_detail", "list_deal_packages", "search_stores", "get_store_detail"), ("query",), ("套餐对象冲突", "价格或人数不可验证", "没有符合候选"), "保留套餐对象和有效限制"),
    "store_info": _rule(True, "requested_store_fields", "clarify", ("get_store_detail", "search_stores"), ("query",), ("门店对象不唯一", "所问字段缺失"), "只替换明确纠正的对象或字段"),
    "review_query": _rule(True, "verified_review_query", "clarify_or_explain_gap", ("search_reviews", "get_store_detail", "get_deal_detail"), ("query", "unsupported"), ("评价对象不明", "发布或本人评价缺能力"), "保留筛选条件且不转成投诉"),
    "group_buy_order": _rule(True, "query_or_exact_business_receipt", "recover_or_reconfirm", ("list_user_orders", "get_order_detail", "list_user_vouchers", "get_deal_detail", "create_purchase_quote", "create_group_buy_order", "pay_mock_order"), ("query", "purchase", "pay", "unsupported"), ("数量或对象缺失", "价格变化", "写结果未知"), "已建单对象不可改写，剩余动作重新准备确认"),
    "coupon": _rule(True, "owned_coupon_query", "clarify_or_explain_gap", ("query_coupon", "get_deal_detail", "get_store_detail"), ("query", "unsupported"), ("coupon 对象不明", "领取或核销缺能力"), "coupon 与 voucher 分开保留"),
    "refund_after_sale": _rule(True, "qualification_or_refund_request_receipt", "recover_or_explain_gap", ("list_user_vouchers", "get_order_detail", "prepare_refund", "request_refund"), ("query", "prepare_refund", "apply_refund", "unsupported"), ("voucher 或原因缺失", "申请结果未知", "到账查询缺能力"), "保留原 voucher、原因和申请回执，不重复申请"),
    "complaint": _rule(True, "query_or_complaint_ticket_receipt", "recover_or_explain_gap", ("list_user_orders", "get_order_detail", "prepare_complaint", "submit_complaint"), ("query", "prepare_complaint", "submit_complaint", "unsupported"), ("主题或正文缺失", "工单结果未知", "解决状态缺能力"), "保留原工单并只修订未提交正文"),
    "faq": _rule(True, "grounded_faq_answer", "explain_gap", ("query_faq",), ("explain",), ("知识结果为空", "答案无依据"), "新问题形成新来源，不伪造旧答案"),
    "composite": _rule(True, "every_retained_child_goal", "aggregate_child_outcomes", (), (), ("任一子目标缺来源或缺证据",), "逐子目标保留四类事实并按依赖闭包失效"),
}


# 每个目的保持与现有工具策略相同的精确集合；复合入口没有全局并集。
PURPOSE_TOOLS: dict[tuple[str, str], frozenset[str]] = {
    ("greeting", "chat"): frozenset(),
    ("chitchat", "chat"): frozenset(),
    ("out_of_scope", "unsupported"): frozenset(),
    ("store_recommendation", "query"): frozenset(("search_stores", "get_store_detail", "list_deal_packages")),
    ("deal_recommendation", "query"): frozenset(("get_deal_detail", "list_deal_packages", "search_stores", "get_store_detail")),
    ("store_info", "query"): frozenset(("get_store_detail", "search_stores")),
    ("review_query", "query"): frozenset(("search_reviews", "get_store_detail", "get_deal_detail")),
    ("review_query", "unsupported"): frozenset(),
    ("group_buy_order", "query"): frozenset(("list_user_orders", "get_order_detail", "list_user_vouchers")),
    ("group_buy_order", "purchase"): frozenset(("get_deal_detail", "create_purchase_quote", "create_group_buy_order")),
    ("group_buy_order", "pay"): frozenset(("get_order_detail", "pay_mock_order")),
    ("group_buy_order", "unsupported"): frozenset(),
    ("coupon", "query"): frozenset(("query_coupon", "get_deal_detail", "get_store_detail")),
    ("coupon", "unsupported"): frozenset(),
    ("refund_after_sale", "query"): frozenset(("list_user_vouchers", "get_order_detail")),
    ("refund_after_sale", "prepare_refund"): frozenset(("list_user_vouchers", "get_order_detail", "prepare_refund")),
    ("refund_after_sale", "apply_refund"): frozenset(("request_refund",)),
    ("refund_after_sale", "unsupported"): frozenset(),
    ("complaint", "query"): frozenset(("list_user_orders", "get_order_detail")),
    ("complaint", "prepare_complaint"): frozenset(("list_user_orders", "get_order_detail", "prepare_complaint")),
    ("complaint", "submit_complaint"): frozenset(("submit_complaint",)),
    ("complaint", "unsupported"): frozenset(),
    ("faq", "explain"): frozenset(("query_faq",)),
}


# 判据目录与 intent/purpose 同时绑定；相同工具结果不能借任意 predicateId 改写业务语义。
PREDICATES: dict[tuple[str, str], frozenset[str]] = {
    ("store_recommendation", "query"): frozenset(("store_candidates_match",)),
    ("deal_recommendation", "query"): frozenset(("deal_candidates_match",)),
    ("store_info", "query"): frozenset(("requested_store_fields",)),
    ("review_query", "query"): frozenset(("verified_review_query",)),
    ("group_buy_order", "query"): frozenset(("owned_order_query",)),
    ("group_buy_order", "purchase"): frozenset(("order_created",)),
    ("group_buy_order", "pay"): frozenset(("order_paid",)),
    ("coupon", "query"): frozenset(("owned_coupon_query",)),
    ("refund_after_sale", "query"): frozenset(("refund_qualification",)),
    ("refund_after_sale", "prepare_refund"): frozenset(("refund_prepared",)),
    ("refund_after_sale", "apply_refund"): frozenset(("refund_application_submitted",)),
    ("complaint", "query"): frozenset(("complaint_query",)),
    ("complaint", "prepare_complaint"): frozenset(("complaint_prepared",)),
    ("complaint", "submit_complaint"): frozenset(("complaint_submitted",)),
    ("faq", "explain"): frozenset(("grounded_faq_answer",)),
}


def goal_rule(intent: str) -> IntentGoalRule:
    """返回已冻结规则；未知意图显式拒绝，不能回退某个相似业务类。"""
    try:
        return RULES[intent]
    except KeyError as error:
        raise ValueError("未知目标意图") from error


def allowed_tools_for(intent: str, purpose: str | None, *, conditions: Iterable[str] = ()) -> frozenset[str]:
    """按 intent/purpose/条件返回工具集合；未知输入和复合入口统一为空集合。"""
    if not isinstance(purpose, str):
        return frozenset()
    tools = PURPOSE_TOOLS.get((intent, purpose), frozenset())
    # 套餐列表对选店只是条件证据；用户未明确套餐条件时收紧该工具。
    if intent == "store_recommendation" and "specified_deal_condition" not in frozenset(conditions):
        return tools - {"list_deal_packages"}
    return tools


def predicate_allowed(intent: str, purpose: str, predicate_id: str) -> bool:
    """核对固定判据目录；未知组合返回假，调用方必须停止而不能执行表达式。"""
    return predicate_id in PREDICATES.get((intent, purpose), frozenset())
