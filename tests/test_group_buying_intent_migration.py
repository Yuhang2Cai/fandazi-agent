"""验证 Task3 最小团购意图迁移，依赖真实配置、路由器和 DAG 校验器。

测试仅替换 TypeSafe、重型模型和审计外部边界，不访问网络、业务数据库或服务。
预期标签、审核整句和边界均独立列出，防止旧外卖标签或关键词捷径悄然回到运行路径。
这些离线结果只证明协议与回退行为，不能当作真实模型的语义准确率。
"""

import asyncio
import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import get_args

import pytest
import yaml

from dag.models import DAGPlan, DAGPlanningRequest, DAGTask, ToolSpec
from dag.planner import DAGPlanner, DAGPlannerError
from dag.tool_registry import ToolRegistry
from dag.validator import DAGPlanValidator
from intent.decision_model_adapter import DecisionModelAdapter, InvalidModelOutput
from intent.local_rules import LocalRuleClassifier
from intent.models import INTENT_NAMES, IntentName
from intent.orchestrator import IntentDecisionOrchestrator
from intent.policy import DecisionPolicy
from intent.router_fallback_adapter import InvalidFallbackOutput, RouterFallbackAdapter
from intent.template_loader import load_intent_template
from node.base_node.dagPlannerNode import deserialize_plan, serialize_plan
from node.base_node.intentRouterNode import command_from_decision


# 独立的验收预期来自设计第 9 节，不能从生产常量推导，否则漏迁移也会自洽通过。
EXPECTED_INTENTS = (
    "greeting", "chitchat", "store_recommendation", "deal_recommendation",
    "store_info", "review_query", "group_buy_order", "coupon",
    "refund_after_sale", "complaint", "faq", "out_of_scope", "composite",
)
DAG_INTENTS = tuple(x for x in EXPECTED_INTENTS if x not in {"greeting", "chitchat", "out_of_scope", "composite"})
LEGACY_INTENTS = ("restaurant_recommendation", "dish_recommendation", "restaurant_info", "order")
PROJECT_ROOT = Path(__file__).resolve().parents[1]


class DecisionClient:
    """模拟 SDK 的对象属性响应，记录真实适配器发出的单次请求。"""

    def __init__(self, intent, confidence=0.92, complexity=0.08, error=None):
        """接收可控模型输出或异常；调用记录仅用于验证外部请求协议。"""
        self.intent = "composite" if complexity >= .5 else intent
        self.confidence = complexity if .5 <= complexity < .8 else confidence
        self.complexity = complexity
        self.error = error
        self.calls = []

    def system_one(self, **kwargs):
        """记录请求后返回命名答案；模拟异常时直接抛出供编排器处理。"""
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return SimpleNamespace(
            choices={"intent": SimpleNamespace(
                choice=self.intent, confidence=self.confidence,
                # 明确提供第二候选，才能验收标签路径；单候选另由专门测试验证必定兜底。
                probabilities={self.intent: self.confidence,
                               ("chitchat" if self.intent == "faq" else "faq"): .02},
            )},
            nouls={"is_composite": SimpleNamespace(noul=self.complexity)},
        )


class HeavyModel:
    """只替换重型模型网络边界，同时兼容分类和异步 Planner 调用。"""

    def __init__(self, payload, error=None):
        """保存完整 JSON 响应或故障；不会访问模型服务。"""
        self.payload = payload
        self.error = error
        self.prompts = []

    def invoke(self, prompt):
        """记录提示词并返回文本响应，故障由真实适配器继续向上交给编排器。"""
        self.prompts.append(prompt)
        if self.error:
            raise self.error
        return SimpleNamespace(content=json.dumps(self.payload, ensure_ascii=False))

    async def ainvoke(self, prompt):
        """为 Planner 提供同一受控响应，保持实际异步入口契约。"""
        return self.invoke(prompt)


class AuditSink:
    """保存最终路由审计或模拟数据库故障，避免测试写入真实数据。"""

    def __init__(self, error=None):
        """初始化记录列表和可选故障；后续只保存本测试的合成输入。"""
        self.records = []
        self.error = error

    def record(self, decision, query, metadata):
        """按仓库协议保存决策与阈值；故障用于验证路由不被审计阻塞。"""
        if self.error:
            raise self.error
        self.records.append((decision, query, metadata))


@pytest.fixture
def template():
    """加载真实团购模板，保证测试执行当前版本而非测试专用标签配置。"""
    return load_intent_template(PROJECT_ROOT / "config/intent_templates.yaml")


def fallback_payload(intent, composite=False):
    """第三层夹具只保留唯一标签，复合场景不再提供独立复杂度字段。"""
    label = "composite" if composite else intent
    return {"intent":label,"confidence":.93,"scores":{label:.93}}


def orchestrator(template, client, heavy, local=None, audit=None):
    """组装实际三层路由；只有网络与数据库依赖被替换，阈值来自生产 YAML。"""
    return IntentDecisionOrchestrator(
        local_classifier=local or LocalRuleClassifier(),
        decision_model=DecisionModelAdapter(client, template),
        fallback_model=RouterFallbackAdapter(heavy, template),
        policy=DecisionPolicy(template.thresholds.confidence, template.thresholds.margin),
        audit_repository=audit or AuditSink(), template_version=template.version,
    )


@pytest.mark.parametrize("intent", EXPECTED_INTENTS)
def test_both_classifiers_share_twelve_labels_and_one_typesafe_call(template, intent):
    """所有团购标签都能通过两层解析；防止只改 YAML 导致适配器拒绝新版结果。"""
    client = DecisionClient(intent)
    heavy = HeavyModel(fallback_payload(intent))
    fast = DecisionModelAdapter(client, template).classify("未审核的团购测试输入")
    slow = RouterFallbackAdapter(heavy, template).classify("未审核的团购测试输入")

    # 在外部边界检查单次单问题调用与背景信息，避免复杂度被拆成第二次付费请求。
    assert fast.intent == slow.intent == intent
    assert tuple(INTENT_NAMES) == EXPECTED_INTENTS
    assert get_args(IntentName) == EXPECTED_INTENTS
    # v4 只强化重型终态复核及角色隔离，十三类目录和决策模型契约保持一致。
    # 本次只升提示词边界版本，十三类与工具安全约束不得随版本变化而放宽。
    assert template.version == "ag08-intent13-knowledge-v6"
    assert len(client.calls) == 1
    request = client.calls[0]
    assert request["model"] == "decision-model-preview"
    assert set(request["questions"]) == {"intent"}
    assert tuple(request["questions"]["intent"]["criteria"]) == EXPECTED_INTENTS
    assert "团购" in request["state"]
    assert request["state"].endswith("未审核的团购测试输入")
    # 重型请求按 system/user 角色分离后，仍从实际消息集合核对新旧标签目录。
    rendered_heavy_request = str(heavy.prompts[0])
    assert all(f"- {label}:" in rendered_heavy_request for label in EXPECTED_INTENTS)
    assert all(f"- {label}:" not in rendered_heavy_request for label in LEGACY_INTENTS)


@pytest.mark.parametrize("intent", LEGACY_INTENTS)
def test_old_labels_are_rejected_by_both_model_adapters(template, intent):
    """旧四标签必须判非法并触发后续回退，不能机械转换菜品为团购套餐。"""
    with pytest.raises(InvalidModelOutput, match="意图"):
        DecisionModelAdapter(DecisionClient(intent), template).classify("查询")
    with pytest.raises(InvalidFallbackOutput, match="分类结构或候选非法"):
        RouterFallbackAdapter(HeavyModel(fallback_payload(intent)), template).classify("查询")


@pytest.mark.parametrize(("query", "intent"), [
    ("你好请问！", "greeting"), ("随便聊聊", "chitchat"),
    ("你好", "greeting"), ("hello", "greeting"),
    ("你好！", "greeting"), ("  HELLO!!!  ", "greeting"),
    ("推荐附近适合到店用餐的门店", "store_recommendation"),
    ("推荐双人火锅团购套餐", "deal_recommendation"),
    ("查询星河火锅门店的营业时间", "store_info"),
    ("查询星河火锅门店的评价", "review_query"),
    ("查询我的团购订单", "group_buy_order"), ("查询我的团购券", "group_buy_order"),
    ("查询我的优惠券", "coupon"), ("申请团购券退款", "refund_after_sale"),
    ("查询我的团购退款申请进度", "refund_after_sale"),
    ("我要投诉团购门店的服务", "complaint"), ("团购券的退款规则是什么", "faq"),
])
def test_minimum_audited_group_buying_phrases_end_locally(template, query, intent):
    """明确单目标审核整句直接终结；退款申请、进度与通用规则分属正确边界。"""
    # 模拟 smoke 中的 0.64 快模型输出；审核问候仍应在第一层结束，不触发重型延迟。
    client = DecisionClient("out_of_scope", confidence=0.64)
    heavy = HeavyModel(fallback_payload("out_of_scope"))
    result = orchestrator(template, client, heavy).decide(query)

    assert result.intent == intent
    assert result.source == "local_rule"
    assert result.rule_version == "group-buying-local-exact-v3"
    assert result.intent != "composite"
    assert client.calls == heavy.prompts == []


@pytest.mark.parametrize(("query", "reason"), [
    ("推荐一道下饭菜", "exact_rule_miss"), ("查询我的订单状态", "exact_rule_miss"),
    ("推荐双人火锅团购套餐便宜一点", "exact_rule_miss"),
    ("我不想申请团购券退款", "exact_rule_miss"),
    ("你好请问，申请团购券退款", "exact_rule_miss"),
    ("你好，申请团购券退款", "exact_rule_miss"),
    ("hello，查询我的团购订单", "exact_rule_miss"),
    ("你好呀朋友", "exact_rule_miss"), ("hello there", "exact_rule_miss"),
    ("我不想说你好", "exact_rule_miss"),
    ("你好 https://example.invalid", "lossy_cleanup"),
    ("查询我的团购券，再查询我的优惠券", "exact_rule_miss"),
    ("申请团购券退款 https://example.invalid", "lossy_cleanup"),
])
def test_unreviewed_business_keywords_always_reach_the_model(template, query, reason):
    """子串、前缀、否定、复合和有损输入都进入模型，旧规则也不再激活。"""
    client = DecisionClient("out_of_scope")
    result = orchestrator(template, client, HeavyModel(fallback_payload("faq"))).decide(query)

    assert result.source == "decision_model"
    assert result.fallback_reason == reason
    assert len(client.calls) == 1


@pytest.mark.parametrize(("confidence", "source", "intent"), [
    (0.79, "router_fallback", "refund_after_sale"),
    (0.80, "decision_model", "group_buy_order"),
])
def test_threshold_080_preserves_heavy_fallback(template, confidence, source, intent):
    """0.80 边界接受快模型，0.79 转重型；防止迁移时意外恢复旧 0.70 阈值。"""
    client = DecisionClient("group_buy_order", confidence=confidence)
    heavy = HeavyModel(fallback_payload("refund_after_sale"))
    result = orchestrator(template, client, heavy).decide("查询测试团购券的实际售后状态")

    assert result.source == source
    assert result.intent == intent
    assert len(heavy.prompts) == (1 if confidence < 0.80 else 0)


@pytest.mark.parametrize(("query", "composite"), [
    ("为我购买一个团购套餐", False),
    ("查询可退款的团购券并申请退款", False),
    ("推荐门店，再查询我的优惠券", True),
    ("申请团购券退款，同时投诉门店服务", True),
])
def test_model_goal_count_controls_dag_not_tool_count(template, query, composite):
    """传递模型的独立目标判断，单目标多工具仍走单意图；离线不测模型语义能力。"""
    client = DecisionClient("group_buy_order", complexity=0.92 if composite else 0.08)
    result = orchestrator(template, client, HeavyModel(fallback_payload("faq"))).decide(query)
    command = command_from_decision(result, query)

    assert (result.intent == "composite") is composite
    assert command.goto == ("dag_planner_node" if composite else "sub_graph")
    assert command.update["fine_intent"] == ("composite" if composite else "group_buy_order")


def test_uncertain_complexity_reenters_heavy_model(template):
    """唯一 composite 标签置信度不足同样回退重型，避免复合售后请求走错误入口。"""
    client = DecisionClient("refund_after_sale", complexity=0.55)
    heavy = HeavyModel(fallback_payload("refund_after_sale", composite=True))
    result = orchestrator(template, client, heavy).decide("退款并投诉测试门店")
    assert result.fallback_reason == "low_confidence"
    assert result.source == "router_fallback"
    assert result.intent == "composite"


def test_invalid_outputs_fall_back_to_out_of_scope(template):
    """两个模型均返回旧标签时必须最终兜底，不能把非法类别路由到业务。"""
    result = orchestrator(
        template, DecisionClient("dish_recommendation"), HeavyModel(fallback_payload("order")),
    ).decide("未审核的测试输入")
    assert result.intent == "out_of_scope"
    assert result.source == "fallback"
    assert result.fallback_reason == "router_fallback_error"


def test_model_failure_and_audit_failure_preserve_heavy_result(template):
    """快模型超时后重型有效结果继续返回，审计写入异常只保留诊断字段。"""
    result = orchestrator(
        template, DecisionClient("faq", error=TimeoutError("离线模拟超时")),
        HeavyModel(fallback_payload("complaint")),
        audit=AuditSink(RuntimeError("离线模拟审计故障")),
    ).decide("投诉测试门店的团购服务")
    assert result.intent == "complaint"
    assert result.source == "router_fallback"
    assert result.fallback_reason == "decision_model_error"
    assert result.audit_error == "离线模拟审计故障"


def test_missing_local_configuration_enters_model(template, tmp_path):
    """本地配置不可用时禁用整层并进入快模型，不能用关键词作为补救规则。"""
    client = DecisionClient("coupon")
    result = orchestrator(
        template, client, HeavyModel(fallback_payload("faq")),
        local=LocalRuleClassifier(tmp_path / "missing.yaml"),
    ).decide("查询我的优惠券")
    assert result.source == "decision_model"
    assert result.fallback_reason == "local_rule_unavailable"


def test_complete_old_corpus_is_preserved_but_not_activatable():
    """旧 1760 条完整基线仅供历史复核，传入当前分类器也应因旧标签整体禁用。"""
    path = PROJECT_ROOT / "config/baselines/local_exact_intents.restaurant-v1.yaml"
    baseline = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert len(baseline["intents"]) == 11
    assert {len(phrases) for phrases in baseline["intents"].values()} == {160}
    assert "推荐一道下饭菜" in baseline["intents"]["dish_recommendation"]
    classifier = LocalRuleClassifier(path)
    assert classifier.available is False
    assert classifier.classify("你好请问") is None


def planner_context():
    """构造不含旧主意图的复合规划上下文，工具仅用于离线结构验证。"""
    return DAGPlanningRequest("查门店与平台帮助", "migration-planner-trace", (
        ToolSpec("migration_read", "合成只读工具", {"type":"object"}, {"type":"object"}),))


def task_payload(intent):
    """构造最小只读任务响应，重点验证标签解析和校验而非业务执行。"""
    return {"task_id": "read", "intent": intent, "tool": "migration_read", "arguments": {}}


@pytest.mark.parametrize("intent", DAG_INTENTS)
def test_planner_validator_and_state_parser_share_new_labels(intent):
    """新版标签贯穿 Planner、Validator 与状态恢复，防止只迁移分类入口。"""
    other = "faq" if intent != "faq" else "coupon"
    model = HeavyModel({"goals":[{"goal_id":"g1","description":"第一项业务","source":"合成原文目标一","disposition":"planned"},
                                {"goal_id":"g2","description":"第二项业务","source":"合成原文目标二","disposition":"planned"}],
                        "tasks":[{**task_payload(intent),"goal_ids":["g1"]},
                                 {**task_payload(other),"task_id":"other","goal_ids":["g2"]}]})
    request = planner_context()
    plan = asyncio.run(DAGPlanner(model).plan(request))
    registry = ToolRegistry()
    registry.register(request.allowed_tools[0])
    assert DAGPlanValidator().validate(plan, registry).valid
    assert deserialize_plan(serialize_plan(plan)).tasks[0].intent == intent
    assert all(label in model.prompts[0] for label in DAG_INTENTS)


@pytest.mark.parametrize("intent", LEGACY_INTENTS)
def test_old_dag_labels_are_rejected_in_all_entry_points(intent):
    """模型 JSON、直接计划对象与恢复状态均拒绝旧标签，不能靠旁路进入执行阶段。"""
    request = planner_context()
    with pytest.raises(DAGPlannerError, match="未知任务意图"):
        asyncio.run(DAGPlanner(HeavyModel({"goals":[{"goal_id":"g1","description":"旧标签负例","source":"合成原文","disposition":"planned"},{"goal_id":"g2","description":"待澄清目标","source":"合成补充目标","disposition":"needs_clarification"}],"tasks":[{**task_payload(intent),"goal_ids":["g1"]}]})).plan(request))

    # 模拟未经 Planner 解析的计划，证明 Validator 自己也检查意图白名单。
    plan = DAGPlan("offline-plan", "offline-model", "offline-version", (
        DAGTask("read", intent, "migration_read", {}),
    ))
    registry = ToolRegistry()
    registry.register(request.allowed_tools[0])
    validation = DAGPlanValidator().validate(plan, registry)
    assert validation.valid is False
    assert "unknown_intent" in {error.code for error in validation.errors}
    with pytest.raises(ValueError, match="意图"):
        deserialize_plan(serialize_plan(plan))


def test_planning_request_rejects_obsolete_primary_field():
    """删除的主意图不能再注入规划请求，接口错误在模型调用前拒绝。"""
    with pytest.raises(TypeError):
        replace(planner_context(), primary_intent="order")


def test_composite_store_and_deal_plan_preserves_dependency_and_labels():
    """独立门店与套餐目标可形成两节点图，模型输出、引用和依赖通过真实 Validator。"""
    # 输入使用两个合成只读工具，不代表父任务的 17 个 Spring 工具已经接通。
    store_spec = ToolSpec(
        "migration_store", "读取合成门店", {"type": "object"},
        {"type": "object", "properties": {"storeId": {"type": "string"}}},
    )
    deal_spec = ToolSpec(
        "migration_deal", "读取合成套餐",
        {"type": "object", "properties": {"storeId": {"type": "string"}}, "required": ["storeId"]},
        {"type": "object"},
    )
    request = DAGPlanningRequest(
        "推荐门店，再比较这家门店的团购套餐", "composite-trace",
        (store_spec, deal_spec),
    )
    # 引用必须声明依赖；门店读取同时服务门店推荐和套餐比较，两个目标才能安全共享该真实对象。
    model = HeavyModel({"goals":[{"goal_id":"g1","description":"查门店","source":"推荐门店","disposition":"planned"},{"goal_id":"g2","description":"查套餐","source":"比较套餐","disposition":"planned"}], "tasks": [
        {"goal_ids":["g1","g2"], "task_id": "store", "intent": "store_recommendation", "tool": "migration_store", "arguments": {}},
        {"goal_ids":["g2"], "task_id": "deal", "intent": "deal_recommendation", "tool": "migration_deal",
         "arguments": {"storeId": "${store.storeId}"}, "depends_on": ["store"]},
    ]})
    plan = asyncio.run(DAGPlanner(model).plan(request))
    registry = ToolRegistry()
    registry.register(store_spec)
    registry.register(deal_spec)

    # 结果构造后的真实图校验覆盖类型、引用和依赖，不执行业务工具或产生写副作用。
    assert DAGPlanValidator().validate(plan, registry).valid
    assert [task.intent for task in plan.tasks] == ["store_recommendation", "deal_recommendation"]
    assert plan.tasks[0].goal_ids == ("g1", "g2")
    assert plan.tasks[1].depends_on == ("store",)
