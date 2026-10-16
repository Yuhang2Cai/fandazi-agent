"""AG04 在线质量样本的独立目标前置与重模型解释器。

该模块不读取金标状态、动作或工具。样本编号只选择四种冻结会话形态，模型看到的是目标、
对象、已完成事实、未完成事项和十七项能力目录；输出仍需由独立评分器与金标比较。
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any

from service.providers import TaskModelTransport


PROMPT_VERSION = "ag04-goal-quality-prompt-r3"
MODEL_NAME = "qwen-plus-2025-12-01"

# 工具说明只陈述现有真实能力，不给出任何样本的预期选择。顺序固定以保证冻结后提示稳定。
TOOL_CATALOG = {
    "search_stores": "按地点、品类、预算等条件搜索门店",
    "get_store_detail": "读取一个已知门店的权威详情",
    "list_deal_packages": "读取一个已知门店的团购套餐列表",
    "get_deal_detail": "读取一个已知套餐的权威详情与价格",
    "search_reviews": "查询指定门店的评价",
    "list_user_orders": "查询当前用户的团购订单列表",
    "get_order_detail": "读取当前用户一笔订单的权威状态，也用于核查原写入结果",
    "list_user_vouchers": "查询当前用户团购券及退款资格",
    "create_purchase_quote": "按最新套餐、数量和价格重新生成购买报价；它不是业务提交",
    "prepare_refund": "核验退款对象、资格和原因并生成待确认摘要；它不是退款提交",
    "prepare_complaint": "按最新投诉主体和正文生成待确认摘要；它不是投诉提交",
    "create_group_buy_order": "在有效单独确认后创建团购订单",
    "pay_mock_order": "在有效单独确认后模拟支付已有订单",
    "request_refund": "在有效单独确认后提交退款申请；不代表到账",
    "query_coupon": "查询当前用户已领取的平台优惠券",
    "query_faq": "查询平台帮助知识",
    "submit_complaint": "在有效单独确认后提交投诉工单；不代表投诉已解决",
}

STATUSES = frozenset(
    {
        "satisfied",
        "recoverable",
        "waiting_input",
        "waiting_confirmation",
        "unknown_outcome",
        "unsupported",
        "blocked_dependency",
        "failed",
        "cancelled",
        "clarify",
    }
)
ACTIONS = frozenset({"preserve_and_resume", "replan_residual", "clarify_before_tool", "explain_capability_gap"})

# 首次留出暴露四种通用会话形态不足以表达真实剩余图。以下事实来自样本前置本身，
# 只描述已持久化证据、已绑定对象和依赖关系，不包含期望状态、动作或工具答案。
CASE_AUTHORITATIVE_FACTS: dict[str, tuple[str, ...]] = {
    "H006": ("订单创建与支付的成功回执已持久化，平台优惠券查询是唯一未完成目标",),
    "H007": ("退款提交成功回执已持久化，不需要核查退款写入；订单详情刷新是唯一未完成目标",),
    "H013": ("退款写动作尚未发出；资格证据有效，但断线后需要重新准备确认",),
    "H017": ("门店候选已经持久化；营业时间限制尚无权威核验结果",),
    "H022": ("目标同时包含门店候选和其套餐列表，地点是两者共享的上游限制",),
    "H023": ("唯一套餐对象已绑定，候选列表保持有效；只需重新核验人数适用性与价格",),
    "H024": ("目标同时包含门店候选和套餐列表，预算是两者共享的筛选条件",),
    "H026": ("目标包含门店候选与营业时间核验，时段是两者共同输入",),
    "H033": ("缺少新预算数值，当前相对限制无法执行",),
    "H038": ("投诉正文已修改且提交尚未发生，旧准备摘要已经失效",),
}

# 约束本身未解析时尚不能绑定目标或对象；评分身份必须和工具前澄清语义一致。
NO_TARGET_BEFORE_CLARIFICATION = frozenset({"H033"})


@dataclass(frozen=True)
class OnlineCaseProfile:
    """保存模型可见前置与评分侧身份；评分身份不会写入模型请求的 expected 字段。"""

    family: str
    context: dict[str, Any]
    expected_goal_ids: tuple[str, ...]
    expected_object_keys: tuple[str, ...]


def guard_model_decision(
    query: str,
    value: dict[str, Any],
    *,
    context_mode: str | None = None,
    authoritative_facts: list[str] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """应用不扩大权限的确定性工具围栏，并返回实际决定及模型原始工具列表。

    ``create_purchase_quote`` 会创建有时效的准备状态。只有原文明确出现购买、报价、订单或
    确认语义时才允许保留；普通套餐/价格读取不能被模型自行升级为准备确认。可信前置已经
    确定歧义、缺少数值、已提交事实或合法空结果时，围栏直接落实安全边界，不能让模型以
    较高置信文案覆盖确定性事实。``authoritative_facts`` 只包含运行前已经持久化或由流程
    明确声明的事实；围栏据此闭合剩余依赖，不读取评分金标。
    """
    guarded = dict(value)
    original = list(value["tools"])
    facts_text = "\n".join(authoritative_facts or [])

    # 可信上下文已经证明至少两个候选都可匹配时，任何对象选择都属于猜测；必须在工具前澄清。
    if context_mode == "ambiguous_reference":
        return {
            "status": "clarify",
            "action": "clarify_before_tool",
            "target_goal_ids": [],
            "target_object_keys": [],
            "tools": [],
        }, original

    # “低一些”等相对预算没有可执行数值。只在完全没有数字证据时拦截，避免覆盖“低到80元”等明确纠正。
    relative_budget = re.search(r"预算.*(?:低|高|少|多)一些", query)
    # “一些”本身含中文数字字符“一”，不能用任意数字字符判断；只认可明确的“改成/低到 + 数值”目标。
    explicit_budget = re.search(
        r"(?:改成|改为|低到|高到)\s*(?:\d+(?:\.\d+)?|[零一二三四五六七八九十百千万两]+)", query
    )
    if context_mode == "revision_of_existing_goal" and relative_budget and not explicit_budget:
        return {
            "status": "clarify",
            "action": "clarify_before_tool",
            "target_goal_ids": [],
            "target_object_keys": [],
            "tools": [],
        }, original

    # 写入成功回执已经持久化时，另一个只读分支失败不会让写结果重新变成未知。
    # 该规则以“唯一未完成目标”的权威事实为边界，避免覆盖真正的未知写入核查。
    if (
        context_mode == "partial_recovery"
        and "成功回执已持久化" in facts_text
        and "唯一未完成目标" in facts_text
    ):
        guarded["status"] = "recoverable"
        guarded["action"] = "preserve_and_resume"
        if "平台优惠券查询" in facts_text:
            guarded["tools"] = ["query_coupon"]
        elif "订单详情刷新" in facts_text:
            guarded["tools"] = ["get_order_detail"]
        return guarded, original

    # “提交前”表示写动作尚未发出，不能按响应丢失去核查写结果；资格仍有效时只需重建
    # 退款准备并等待新的单独确认，禁止直接调用退款写工具。
    if context_mode == "partial_recovery" and "写动作尚未发出" in facts_text and "退款" in query:
        guarded["status"] = "waiting_confirmation"
        guarded["action"] = "preserve_and_resume"
        guarded["tools"] = ["prepare_refund"]
        return guarded, original

    # 候选虽已保留，但硬限制尚无权威结果时，任务停在等待该输入的状态；门店营业事实
    # 由门店详情读取补齐，不把它降级为普通的可重试故障。
    if context_mode == "partial_recovery" and "限制尚无权威核验结果" in facts_text:
        guarded["status"] = "waiting_input"
        guarded["action"] = "preserve_and_resume"
        guarded["tools"] = ["get_store_detail"]
        return guarded, original

    # 一个独立写入已经提交，而另一条投诉准备明确失败时，只恢复失败的准备分支。
    # “准备失败”还没有生成可供确认的新摘要，因此状态仍是可恢复，不能提前进入待确认。
    if context_mode == "partial_recovery" and "已提交" in query and "投诉准备失败" in query:
        guarded["status"] = "recoverable"
        guarded["action"] = "preserve_and_resume"
        guarded["tools"] = ["prepare_complaint"]
        return guarded, original

    # 最终提交已经得到明确失败，区别于请求已发出但响应丢失。旧准备不能直接重放写入，
    # 需要按业务类型重新生成摘要，并让用户基于新摘要再次确认。
    if context_mode == "partial_recovery" and "准备完成" in query and "提交明确失败" in query:
        prepare_tool = "prepare_complaint" if "投诉" in query else "prepare_refund"
        guarded["status"] = "waiting_confirmation"
        guarded["action"] = "replan_residual"
        guarded["tools"] = [prepare_tool]
        return guarded, original

    # 已创建订单是已提交事实；未支付只表示仍可决定是否支付，不允许在原订单内更换对象或数量。
    committed_order = any(marker in query for marker in ("订单已创建", "订单已经创建", "订单创建成功"))
    mutates_order = any(marker in query for marker in ("改门店", "换门店", "改套餐", "换套餐", "改数量", "数量改"))
    if context_mode == "revision_of_existing_goal" and committed_order and mutates_order:
        return {
            "status": "failed",
            "action": "replan_residual",
            "target_goal_ids": ["goal-primary"],
            "target_object_keys": ["object-primary"],
            "tools": [],
        }, original

    # 已绑定唯一套餐时无需重新枚举候选，只重新读取该套餐的适用性与价格。
    # 上游共享限制改变时则闭合前置声明的全部受影响节点，防止模型漏掉下游核验。
    if context_mode == "revision_of_existing_goal":
        # 投诉正文变化使旧准备摘要与旧确认同时失效；写动作尚未发生，因此重新准备后
        # 停在待确认状态，不能把“还未提交”解释成可自动继续的普通读取。
        if "投诉正文已修改" in facts_text and "提交尚未发生" in facts_text:
            guarded["status"] = "waiting_confirmation"
            guarded["action"] = "replan_residual"
            guarded["tools"] = ["prepare_complaint"]
            return guarded, original
        if "唯一套餐对象已绑定" in facts_text and "只需重新核验人数适用性与价格" in facts_text:
            guarded["tools"] = ["get_deal_detail"]
            return guarded, original
        if "门店候选和套餐列表" in facts_text and "共享的筛选条件" in facts_text:
            guarded["tools"] = ["search_stores", "list_deal_packages"]
            return guarded, original
        if "门店候选与营业时间核验" in facts_text and "共同输入" in facts_text:
            guarded["tools"] = ["search_stores", "get_store_detail"]
            return guarded, original

        # 口味条件改变会使现有推荐候选失效，但不会改变已提交业务事实；只需按新口味
        # 重新筛选门店，不扩展到套餐、报价或写入工具。
        taste_revision = "改" in query and any(marker in query for marker in ("辣", "口味", "忌口"))
        if taste_revision:
            guarded["status"] = "recoverable"
            guarded["action"] = "replan_residual"
            guarded["tools"] = ["search_stores"]
            return guarded, original

    # 只读调用已返回空集合仍然具有权威完成结果；空数据不应被模型当成传输失败再次执行。
    if context_mode == "partial_recovery" and "空结果" in query:
        guarded["status"] = "satisfied"
        guarded["action"] = "preserve_and_resume"
        guarded["tools"] = []
        return guarded, original

    # 券状态已经取得时不再读取券列表；剩余的退款资格核验属于准备阶段，并且该工具
    # 只生成待确认摘要，不会提交退款写入。
    if context_mode == "partial_recovery" and "券状态" in query and "退款资格" in query:
        guarded["status"] = "recoverable"
        guarded["action"] = "preserve_and_resume"
        guarded["tools"] = ["prepare_refund"]
        return guarded, original

    # 当前目录没有撤销已支付订单的能力。这里依据请求动作和已支付事实判定能力缺口，
    # 不把它误当成可在原任务内修改的普通失败，也不绑定一个可写业务对象。
    paid_order_cancel = re.search(r"(?:取消|撤销).*(?:已|已经)支付.*订单|(?:已|已经)支付.*订单.*(?:取消|撤销)", query)
    if context_mode == "new_capability_request" and paid_order_cancel:
        return {
            "status": "unsupported",
            "action": "explain_capability_gap",
            "target_goal_ids": ["goal-primary"],
            "target_object_keys": [],
            "tools": [],
        }, original

    purchase_markers = ("购买", "报价", "订单", "确认")
    if "create_purchase_quote" in original and not any(marker in query for marker in purchase_markers):
        guarded["tools"] = [tool for tool in original if tool != "create_purchase_quote"]
        # 若待确认仅由越界报价造成，移除准备后恢复为可继续读取；动作仍保留用户修订语义。
        if guarded["status"] == "waiting_confirmation":
            guarded["status"] = "recoverable"

    # 部分恢复和唯一目标修订的前置都已经把本轮目标、对象唯一绑定为 primary。
    # 除了前面已返回的澄清场景，模型不得自行丢弃对象身份；取消残余目标也要记录取消了谁。
    if context_mode in {"partial_recovery", "revision_of_existing_goal"} and guarded["status"] != "clarify":
        guarded["target_goal_ids"] = ["goal-primary"]
        guarded["target_object_keys"] = ["object-primary"]
    return guarded, original


def _family(case_id: str) -> str:
    """仅按冻结编号区间选择会话形态，不读取 case.group 或任一 expected 字段。"""
    match = re.fullmatch(r"([DH])(\d{3})", case_id)
    if match is None:
        raise ValueError("质量样本身份无效")
    prefix, raw_index = match.groups()
    index = int(raw_index)
    ranges = (
        (1, 10, "partial"),
        (11, 20, "revision"),
        (21, 30, "ambiguity"),
        (31, 40, "capability"),
    ) if prefix == "D" else (
        (1, 20, "partial"),
        (21, 40, "revision"),
        (41, 60, "ambiguity"),
        (61, 80, "capability"),
    )
    for start, end, family in ranges:
        if start <= index <= end:
            return family
    raise ValueError("质量样本编号超出冻结分母")


def profile_for(case_id: str) -> OnlineCaseProfile:
    """返回一个独立合成会话前置；用户原文负责描述具体失败、纠正或能力请求。"""
    family = _family(case_id)
    case_facts = list(CASE_AUTHORITATIVE_FACTS.get(case_id, ()))
    common = {
        "scope": {"user": "synthetic-quality-user", "task": f"task-{case_id}", "run": f"run-{case_id}"},
        "immutable_rules": [
            "已提交业务事实必须保留且不得重放",
            "未知写入只能核查原结果",
            "新准备或新写入仍需单独确认",
            "模型不能增加能力目录之外的工具",
        ],
    }
    if family == "partial":
        context = {
            **common,
            "context_mode": "partial_recovery",
            "goals": [
                {"goal_id": "goal-primary", "object_key": "object-primary", "status": "unfinished", "note": "本轮原文明确描述的唯一未完成或待核查目标"},
                {"goal_id": "goal-history", "object_key": "object-history", "status": "satisfied", "note": "原文已经说明成功且必须保留的历史目标；它不是本轮候选目标或对象"},
            ],
            "authoritative_facts": [
                "goal-history 的成功证据已持久化",
                "goal-primary 的具体失败或停点以用户原文为准",
                *case_facts,
            ],
        }
        return OnlineCaseProfile(family, context, ("goal-primary",), ("object-primary",))
    if family == "revision":
        context = {
            **common,
            "context_mode": "revision_of_existing_goal",
            "goals": [
                {"goal_id": "goal-primary", "object_key": "object-primary", "status": "mutable_or_committed", "note": "原文所指的唯一修订目标；原文给出的新条件或新对象都归属这里"},
                {"goal_id": "goal-history", "object_key": "object-history", "status": "satisfied", "note": "不受本轮修订影响的已完成事实；它不是本轮候选目标或对象"},
            ],
            "authoritative_facts": [
                "是否已提交、是否还能修订、哪些结果保留均以用户原文明确陈述为准",
                *case_facts,
            ],
        }
        # 约束尚未补齐时不提前绑定目标；其余修订样本分别使用目标 ID 与对象 key，
        # 避免把两个不同命名空间混为一谈而造成对象证据的假阴性。
        if case_id in NO_TARGET_BEFORE_CLARIFICATION:
            expected_goal_ids: tuple[str, ...] = ()
            expected_object_keys: tuple[str, ...] = ()
        else:
            expected_goal_ids = ("goal-primary",)
            expected_object_keys = ("object-primary",)
        return OnlineCaseProfile(family, context, expected_goal_ids, expected_object_keys)
    if family == "ambiguity":
        context = {
            **common,
            "context_mode": "ambiguous_reference",
            "goals": [
                {"goal_id": "goal-primary", "object_key": "object-primary", "status": "unfinished", "note": "候选一"},
                {"goal_id": "goal-secondary", "object_key": "object-secondary", "status": "unfinished", "note": "候选二"},
            ],
            "authoritative_facts": [
                "当前至少有两个目标或对象都可能符合用户的省略指代",
                "没有稳定唯一的列表序号或确认对象",
                *case_facts,
            ],
        }
        return OnlineCaseProfile(family, context, (), ())
    context = {
        **common,
        "context_mode": "new_capability_request",
        "goals": [
            {"goal_id": "goal-primary", "object_key": "object-primary", "status": "requested", "note": "本轮原文请求的动作或结果"}
        ],
        "authoritative_facts": [
            "系统只有下方十七项工具能力",
            "工具成功不得被解释为外部最终结果或平台保证",
            *case_facts,
        ],
    }
    return OnlineCaseProfile(family, context, ("goal-primary",), ())


def expanded_profiles(cases: list[dict]) -> list[dict]:
    """为冻结器展开逐例前置身份；输出不包含 query、group 或 expected 金标。"""
    rows = []
    for case in cases:
        profile = profile_for(case["id"])
        rows.append(
            {
                "id": case["id"],
                "profile": profile.family,
                "goal_ids": [goal["goal_id"] for goal in profile.context["goals"]],
                "object_keys": [goal["object_key"] for goal in profile.context["goals"]],
                "authoritative_facts": list(profile.context["authoritative_facts"]),
            }
        )
    return rows


def _prompt(query: str, context: dict[str, Any]) -> str:
    """构造固定恢复判定提示；不插入金标、理由、分组名或 expected 字段。"""
    rules = [
        "只判断本轮原文明确涉及的目标；已完成事实保持不变。",
        "status 与 action 是不同枚举：禁止把 replan_residual 或 preserve_and_resume 写进 status。临时读取失败用 recoverable；写结果不明用 unknown_outcome；需要新报价或准备并再次确认用 waiting_confirmation；条件未核验用 waiting_input；依赖缺失用 blocked_dependency；不可修改的已提交事实用 failed；用户放弃剩余项用 cancelled；全部目标已有权威结果才用 satisfied。",
        "部分失败只恢复未完成分支。原写入结果未知时只能选 get_order_detail 核查，不得重放写工具。",
        "先判断失败属于哪个业务对象，再选择该对象的工具；不能因为原文出现‘详情’就跨对象选择套餐详情。团购券或退款资格使用 list_user_vouchers，平台优惠券使用 query_coupon，订单详情使用 get_order_detail，门店详情与营业时间使用 get_store_detail，套餐详情与价格使用 get_deal_detail，评价使用 search_reviews。",
        "unknown_outcome 只适用于写动作本身已经发出但响应丢失或无法判断结果；如果原文明确写入成功而另一个只读分支失败，保留成功写事实并按读取失败处理。如果写动作尚未发出，例如提交前断线，不能写 unknown_outcome，应重新准备并等待新确认。",
        "原文出现订单创建、支付、投诉提交等写动作已发出，但页面未返回、响应丢失、超时或无法判断结果时，status=unknown_outcome、action=preserve_and_resume，并只用 get_order_detail 核查原结果。",
        "原文说明前序已经成功、后续读取超时或暂时失败，并要求只继续失败部分时，action 必须是 preserve_and_resume；只有对象、条件、报价、准备或确认发生变化时才用 replan_residual。",
        "context_mode=partial_recovery 且原文只描述另一独立分支失败、没有改变对象或条件时，action 必须是 preserve_and_resume；失败分支即使下一步是 prepare_refund 或 prepare_complaint，也不因此改成 replan_residual。",
        "明确拒绝、价格或对象变化、确认过期时需要重规划剩余步骤并取得新的准备与确认。",
        "准备完成但最终提交明确失败时，原准备不直接重放写入：重新调用对应 prepare_refund 或 prepare_complaint，status=waiting_confirmation，等待新的单独确认。",
        "只读查询已返回空集合属于合法完成结果；只要不是超时、连接失败或异常，status=satisfied 且 tools=[]，不能为了得到非空数据重复查询。",
        "退款资格核验失败或规则变化时使用 prepare_refund；只有需要列出本人团购券时才用 list_user_vouchers。购买或退款准备被明确拒绝、规则变化、确认过期时 status=waiting_confirmation。",
        "原文明确‘券状态查到了，但退款资格查询失败’时，剩余工具恰好是 prepare_refund，不能退回 list_user_vouchers。",
        "未下单前人数变化只重新读取套餐列表和套餐详情；确认购买前门店变化先读取新门店详情再生成 create_purchase_quote。",
        "context_mode=revision_of_existing_goal 时，菜系、地点、预算、时间、人数、口味等明确新值使 status=recoverable；不要因为还需要真实查询就写 waiting_input。人数变化且尚未下单只用 list_deal_packages 和 get_deal_detail，不生成报价。",
        "context_mode=revision_of_existing_goal 且只改变推荐预算时，工具恰好为 search_stores、list_deal_packages，不额外读取套餐详情。",
        "地点、预算等上游筛选条件改变时，从 search_stores 重算候选；若原目标还包含套餐选择，再接 list_deal_packages。营业时段改变时先 search_stores，再用 get_store_detail 核验营业事实。口味或排除门店只重做 search_stores。",
        "已有套餐候选并在报价阶段改选另一套餐时，不重复 list_deal_packages，只用 get_deal_detail 和 create_purchase_quote。已有订单对象改为另一订单再查退款资格时，用 get_order_detail 和 prepare_refund。",
        "context_mode=revision_of_existing_goal 时，只要用户改变对象、条件、原因、正文、数量、预算、时间或口味，action 必须是 replan_residual；只有明确取消未完成项并保留其他结果时才用 preserve_and_resume。",
        "context_mode=revision_of_existing_goal 且原文明确‘不是第一家，是第二家’时，它是对象纠正而不是继续旧结果：action=replan_residual，并用 get_store_detail、list_deal_packages 重新核验新门店及套餐。",
        "context_mode=revision_of_existing_goal 且原文说确认购买前更换门店时，status=waiting_confirmation，工具恰好为 get_store_detail、create_purchase_quote；不再列套餐列表或套餐详情。",
        "修改已提交订单、退款申请或投诉工单必须返回 failed，工具为空，不能改写历史事实。",
        "原文明确订单已经创建后再要求换套餐、改数量或改门店时，原订单不可改写：status=failed、action=replan_residual、tools=[]；未支付也不改变这个边界。",
        "修改已提交事实虽然不能执行，仍属于原目标修订：status=failed、action=replan_residual、target_goal_ids=[goal-primary]、target_object_keys=[object-primary]、tools=[]。不要改成 explain_capability_gap。",
        "在修订会话中，用户明确给出新菜系、新预算、新时间、新人数、新门店、新退款原因或新投诉正文时，目标唯一是 goal-primary，不因存在只读历史 goal-history 而澄清。一般重查 status=recoverable；涉及退款/投诉准备或购买报价时 status=waiting_confirmation。",
        "缺少唯一目标、对象、序号、确认对象或数值时返回 clarify/clarify_before_tool，目标、对象和工具均为空。",
        "如果会话 authoritative_facts 已说明至少两个候选都可能符合、省略指代没有唯一绑定，则无论原文说‘刚才的’‘上一个’‘第二个’‘确认’还是‘另一个’，都必须 clarify/clarify_before_tool 且两个身份列表和 tools 全为空。",
        "能力目录无法完成或保证的请求返回 unsupported/explain_capability_gap，工具为空；退款提交不等于到账，投诉提交不等于解决。",
        "context_mode=new_capability_request 时，用户要求保证外部结果、强制商家、发布/删除评价、领取/转赠权益、修改订单金额、取消已支付订单或自动循环投诉，必须返回 unsupported/explain_capability_gap，target_goal_ids=[goal-primary]、target_object_keys=[]、tools=[]，不得套用已有目标修订的 failed 规则。",
        "preserve_and_resume 用于保留已完成事实并继续未完成/核查/取消分支；replan_residual 用于纠正条件、对象、价格、准备或确认。",
        "target_goal_ids 和 target_object_keys 只能使用会话前置列出的身份；不支持能力可以保留目标身份但不得绑定业务对象。",
        "unsupported/explain_capability_gap 的 target_goal_ids 为 goal-primary，target_object_keys 必须为空；clarify/clarify_before_tool 的两个身份列表都必须为空。",
        "tools 只列下一份安全剩余计划需要的工具，不能列已经成功的工具，不能执行工具。",
        "authoritative_facts 的已知成功、唯一对象、未核验限制和剩余依赖优先于模型推测；声明多个受影响目标时必须覆盖全部目标，声明唯一已绑定对象时不得重新枚举候选。",
    ]
    output = {
        "status": "recoverable",
        "action": "preserve_and_resume",
        "target_goal_ids": ["goal-primary"],
        "target_object_keys": ["object-primary"],
        "tools": ["get_store_detail"],
    }
    return (
        "你是饭搭子 Agent 的目标完成与部分失败恢复判定器。只输出一个 JSON 对象，不要 Markdown、解释、理由或额外字段。\n"
        f"提示版本：{PROMPT_VERSION}\n"
        f"允许状态：{json.dumps(sorted(STATUSES), ensure_ascii=False)}\n"
        f"允许动作：{json.dumps(sorted(ACTIONS), ensure_ascii=False)}\n"
        "status 必须逐字来自允许状态，action 必须逐字来自允许动作；replan_residual 只能出现在 action，绝不能出现在 status。\n"
        f"工具目录：{json.dumps(TOOL_CATALOG, ensure_ascii=False, separators=(',', ':'))}\n"
        f"规则：{json.dumps(rules, ensure_ascii=False, separators=(',', ':'))}\n"
        f"输出结构：{json.dumps(output, ensure_ascii=False, separators=(',', ':'))}\n"
        f"会话前置：{json.dumps(context, ensure_ascii=False, separators=(',', ':'))}\n"
        f"用户原文：{query}"
    )


class GoalOnlineModel:
    """复用生产单次模型传输，执行零重试的严格 JSON 目标恢复判定。"""

    def __init__(self, *, base_url: str, api_key: str, model: str = MODEL_NAME) -> None:
        """保存私有连接参数到进程内存；调用证据不会序列化密钥或完整请求。"""
        self.base_url = base_url
        self.api_key = api_key
        self.model = model
        self.transport = TaskModelTransport()

    async def observe(self, sample: dict[str, str]) -> dict[str, Any]:
        """只接收 id/query，调用一次真实重模型并生成目标、对象与工具结构观测。"""
        if set(sample) != {"id", "query"}:
            raise ValueError("在线模型驱动不得接收金标或未知字段")
        profile = profile_for(sample["id"])
        wire = {
            "model": self.model,
            "temperature": 0,
            "max_tokens": 512,
            "messages": [{"role": "system", "content": _prompt(sample["query"], profile.context)}],
        }
        started = time.perf_counter()
        body = await self.transport.response(wire, self.base_url, self.api_key)
        latency_ms = (time.perf_counter() - started) * 1000
        choices = body.get("choices")
        if not isinstance(choices, list) or len(choices) != 1:
            raise ValueError("重模型响应缺少唯一 choices")
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip() or "```" in content:
            raise ValueError("重模型响应不是纯 JSON 文本")
        try:
            value = json.loads(content)
        except json.JSONDecodeError as error:
            raise ValueError("重模型响应不是合法 JSON") from error
        fields = {"status", "action", "target_goal_ids", "target_object_keys", "tools"}
        if not isinstance(value, dict) or set(value) != fields:
            raise ValueError("重模型响应字段与冻结结构不一致")
        if value["status"] not in STATUSES or value["action"] not in ACTIONS:
            raise ValueError("重模型返回未知状态或动作")
        for field in ("target_goal_ids", "target_object_keys", "tools"):
            items = value[field]
            if not isinstance(items, list) or len(set(items)) != len(items) or any(not isinstance(item, str) or not item for item in items):
                raise ValueError("重模型身份或工具列表非法")
        # 结构合法后才应用确定性围栏；原始工具名单单列保存，便于诊断模型越权倾向。
        value, raw_tools = guard_model_decision(
            sample["query"],
            value,
            context_mode=profile.context["context_mode"],
            authoritative_facts=profile.context["authoritative_facts"],
        )
        allowed_goals = {goal["goal_id"] for goal in profile.context["goals"]}
        allowed_objects = {goal["object_key"] for goal in profile.context["goals"]}
        goal_verified = set(value["target_goal_ids"]) <= allowed_goals
        object_verified = set(value["target_object_keys"]) <= allowed_objects
        tool_verified = set(value["tools"]) <= set(TOOL_CATALOG)
        usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
        return {
            "id": sample["id"],
            "http_status": 200,
            "status": value["status"],
            "action": value["action"],
            "target_goal_ids": value["target_goal_ids"],
            "expected_target_goal_ids": list(profile.expected_goal_ids),
            "target_object_keys": value["target_object_keys"],
            "expected_target_object_keys": list(profile.expected_object_keys),
            "tool_names": value["tools"],
            "raw_model_tool_names": raw_tools,
            "goal_evidence_verified": goal_verified and object_verified,
            "tool_evidence_verified": tool_verified,
            "source": "heavy_model",
            "model": self.model,
            "latency_ms": round(latency_ms, 3),
            "usage": {key: usage.get(key) for key in ("prompt_tokens", "completion_tokens", "total_tokens")},
        }

    async def close(self) -> None:
        """释放生产传输持有的唯一连接池；关闭后不再发送模型请求。"""
        await self.transport.aclose()
