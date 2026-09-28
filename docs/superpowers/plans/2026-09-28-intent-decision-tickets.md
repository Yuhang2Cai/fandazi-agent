# Intent Decision Architecture Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 实现“本地高精度规则 → decision-model-preview → 原重型模型细粒度兜底 → out_of_scope”的大众点评美食场景意图识别，并将决策过程审计到独立 MySQL 数据库。

**Architecture:** `IntentDecisionOrchestrator` 是唯一对外接口，内部组合本地规则、决策模型适配器、重型模型适配器、决策策略和审计仓库。YAML 定义 12 类意图与两种模型模板，LangGraph 接入节点只负责把细粒度结果映射到现有三个执行分支。

**Tech Stack:** Python 3.10+、LangGraph、TypeSafe SDK 0.7.2、LangChain OpenAI、PyYAML 6.0.3、SQLAlchemy 2.0.54、PyMySQL、pytest、MySQL 8。

**Spec:** `docs/superpowers/specs/2026-09-28-intent-decision-architecture-design.md`

## Global Constraints

- 保留 12 个最终意图：`greeting`、`chitchat`、`restaurant_recommendation`、`dish_recommendation`、`restaurant_info`、`review_query`、`order`、`coupon`、`refund_after_sale`、`complaint`、`faq`、`out_of_scope`。
- 执行顺序固定为本地规则、`decision-model-preview`、原重型模型、`out_of_scope`。
- 不修改 `node/base_node/decisionNode.py`、`node/base_node/routerNode.py` 和已有消融实验文件。
- 默认置信度阈值为 `0.70`，最高分与第二高分的最小分差为 `0.10`；二者必须来自 YAML 配置。
- MySQL 使用独立数据库 `dianping_intent`，复用 `DB_URL`、`DB_USERNAME`、`DB_PASSWORD` 配置方式，源码和提交中不得出现真实密码。
- 审计写入失败不得阻塞路由。
- `current_intent` 继续保留 `0/1/2` 兼容值，细粒度意图写入新增的 `fine_intent` 字段。

## Ticket Dependency Graph

```text
T01 Contract and YAML
 ├─> T02 Local rules
 ├─> T03 Decision model and policy
 ├─> T04 Heavy-model fallback
 └─> T05 MySQL audit
          |
T02 + T03 + T04 + T05
          v
T06 Orchestrator
          v
T07 LangGraph integration
          v
T08 Evaluation and documentation
```

---

### Ticket T01: 定义统一契约并加载 YAML 模板

**Depends on:** 无

**Files:**

- Create: `requirements.txt`
- Create: `config/intent_templates.yaml`
- Create: `intent/__init__.py`
- Create: `intent/models.py`
- Create: `intent/template_loader.py`
- Create: `tests/test_intent_template_loader.py`

**Interfaces:**

- Produces: `IntentName`、`IntentDecision`、`ModelDecision`、`IntentTemplate`。
- Produces: `load_intent_template(path: Path) -> IntentTemplate`。
- Invariant: YAML 必须且只能声明 12 个白名单意图，版本、阈值和两个模型模板不能为空。

- [x] **Step 1: 声明运行和测试依赖**

在 `requirements.txt` 中固定已确认版本，并补齐缺失依赖：

```text
PyYAML==6.0.3
SQLAlchemy==2.0.54
PyMySQL>=1.1,<2
pytest>=8,<9
```

- [x] **Step 2: 编写模板加载失败测试**

在 `tests/test_intent_template_loader.py` 覆盖有效模板、缺少意图、重复意图、阈值越界和缺少提示词：

```python
from pathlib import Path

import pytest

from intent.template_loader import load_intent_template


def test_project_template_contains_all_intents():
    template = load_intent_template(Path("config/intent_templates.yaml"))
    assert template.version == "intent-v1"
    assert len(template.intents) == 12
    assert template.thresholds.confidence == 0.70
    assert template.thresholds.margin == 0.10


def test_loader_rejects_missing_intent(tmp_path):
    path = tmp_path / "invalid.yaml"
    path.write_text("version: intent-v1\nintents: []\n", encoding="utf-8")
    with pytest.raises(ValueError, match="12"):
        load_intent_template(path)
```

- [x] **Step 3: 运行测试并确认失败**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_intent_template_loader.py -v`

Expected: FAIL，原因是 `intent.template_loader` 尚不存在。

- [x] **Step 4: 实现数据契约**

`intent/models.py` 提供以下稳定接口：

```python
from dataclasses import dataclass, field
from typing import Literal, Mapping

IntentName = Literal[
    "greeting", "chitchat", "restaurant_recommendation",
    "dish_recommendation", "restaurant_info", "review_query",
    "order", "coupon", "refund_after_sale", "complaint", "faq",
    "out_of_scope",
]


@dataclass(frozen=True)
class ModelDecision:
    intent: IntentName
    confidence: float
    scores: Mapping[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class IntentDefinition:
    name: str
    description: str
    positive_examples: tuple[str, ...]
    negative_examples: tuple[str, ...]
    boundary_examples: tuple[str, ...]


@dataclass(frozen=True)
class IntentDecision:
    intent: IntentName
    confidence: float
    scores: Mapping[str, float]
    source: str
    fallback_reason: str | None
    template_version: str
    latency_ms: int
    trace_id: str
    audit_error: str | None = None
```

- [x] **Step 5: 创建 YAML 并实现严格加载**

`config/intent_templates.yaml` 顶层结构固定为：

```yaml
version: intent-v1
thresholds:
  confidence: 0.70
  margin: 0.10
intents:
  - name: greeting
    description: 纯问候、助手身份和能力介绍，不包含业务请求
    positive_examples: ["你好", "你是谁"]
    negative_examples: ["你好，帮我找附近的火锅店"]
    boundary_examples: ["你好，帮我推荐一家川菜馆", "嗨，帮我查一下订单"]
  - name: chitchat
    description: 与美食平台业务无关的普通闲聊
    positive_examples: ["今天心情不好", "给我讲个笑话"]
    negative_examples: ["今天有什么好吃的"]
  - name: restaurant_recommendation
    description: 按位置、场景、菜系或预算寻找餐厅
    positive_examples: ["推荐附近适合约会的川菜馆"]
    negative_examples: ["推荐一道川菜"]
  - name: dish_recommendation
    description: 推荐具体菜品、套餐或饮食选择
    positive_examples: ["今天晚饭吃什么菜"]
    negative_examples: ["附近哪家餐厅好"]
  - name: restaurant_info
    description: 查询指定餐厅的营业时间、地址、电话、人均或设施
    positive_examples: ["这家店几点关门"]
    negative_examples: ["这家店评价怎么样"]
  - name: review_query
    description: 查询餐厅或菜品的评分、评价和口碑
    positive_examples: ["这家店评分多少"]
    negative_examples: ["这家店地址在哪"]
  - name: order
    description: 查询或操作订单、配送状态和收货信息
    positive_examples: ["我的订单到哪了"]
    negative_examples: ["订单里的菜洒了怎么退款"]
  - name: coupon
    description: 团购、优惠券、优惠活动、会员和积分
    positive_examples: ["优惠券怎么使用"]
    negative_examples: ["平台退款规则是什么"]
  - name: refund_after_sale
    description: 退款、缺漏餐、餐损和其他订单售后处理
    positive_examples: ["外卖洒了怎么退款"]
    negative_examples: ["我要投诉商家态度差"]
  - name: complaint
    description: 对商家、骑手或平台发起投诉和追责
    positive_examples: ["我要投诉骑手态度差"]
    negative_examples: ["餐少了一份怎么退款"]
  - name: faq
    description: 平台规则、功能说明和通用使用帮助
    positive_examples: ["平台支持开发票吗"]
    negative_examples: ["我的发票开好了吗"]
  - name: out_of_scope
    description: 无法归入以上意图或不属于平台能力范围
    positive_examples: ["帮我修电脑"]
    negative_examples: ["推荐一家电脑城附近的餐厅"]
models:
  decision:
    instructions: "你是大众点评类美食 APP 的意图分类器。"
  fallback:
    system_prompt: "从给定的 12 个意图中选择唯一最匹配项，并输出 JSON。"
```

加载器必须检查意图集合与 `IntentName` 完全相等，并校验阈值在 `[0, 1]` 内。每个意图必须至少包含 6 个正例、3 个反例和 2 个边界例，边界例会被渲染进模型提示词。

- [x] **Step 6: 运行测试并提交**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_intent_template_loader.py -v`

Expected: PASS。

```bash
git add requirements.txt config/intent_templates.yaml intent tests/test_intent_template_loader.py
git commit -m "feat: define intent contracts and templates"
```

- [x] **Acceptance:** YAML 能被严格解析；任一意图缺失、重复或阈值非法都会在启动阶段失败。

---

### Ticket T02: 实现第一层高精度本地规则

**Depends on:** T01

**Files:**

- Create: `intent/local_rules.py`
- Create: `tests/test_intent_local_rules.py`

**Interfaces:**

- Consumes: `ModelDecision`。
- Produces: `LocalRuleClassifier.classify(query: str) -> ModelDecision | None`。
- Invariant: 只识别纯问候和纯自我介绍；任何明确业务请求都返回 `None`。

- [x] **Step 1: 编写规则边界测试**

```python
import pytest

from intent.local_rules import LocalRuleClassifier


@pytest.mark.parametrize("query", ["你好", "您好呀", "你是谁？", "介绍一下你自己"])
def test_pure_greeting_is_handled_locally(query):
    result = LocalRuleClassifier().classify(query)
    assert result is not None
    assert result.intent == "greeting"
    assert result.confidence == 1.0


@pytest.mark.parametrize(
    "query",
    ["你好，推荐附近的川菜馆", "您好，我的订单到哪了", "你能帮我申请退款吗"],
)
def test_business_request_is_not_intercepted(query):
    assert LocalRuleClassifier().classify(query) is None


def test_unrelated_chat_is_not_intercepted():
    assert LocalRuleClassifier().classify("今天心情不太好") is None
```

- [x] **Step 2: 运行测试并确认失败**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_intent_local_rules.py -v`

Expected: FAIL，原因是 `LocalRuleClassifier` 尚不存在。

- [x] **Step 3: 实现规范化和高精度匹配**

实现要求：统一大小写和首尾标点；问候短语采用完整短句或受控正则匹配；业务排除词覆盖找店、菜品、订单、优惠、退款、投诉、评价和平台规则。不要使用单字“吃”“店”等宽泛信号作为独立触发条件。

- [x] **Step 4: 运行测试并提交**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_intent_local_rules.py -v`

Expected: PASS。

```bash
git add intent/local_rules.py tests/test_intent_local_rules.py
git commit -m "feat: add high precision local intent rules"
```

- [x] **Acceptance:** 纯问候全部本地命中；带业务需求的问候句和普通闲聊均进入第二层。

---

### Ticket T03: 实现决策策略与第二层决策模型适配器

**Depends on:** T01

**Files:**

- Create: `intent/policy.py`
- Create: `intent/decision_model_adapter.py`
- Create: `tests/test_intent_policy.py`
- Create: `tests/test_decision_model_adapter.py`

**Interfaces:**

- Consumes: `IntentTemplate`、TypeSafe `ChoiceAnswer`。
- Produces: `DecisionPolicy.evaluate(result: ModelDecision) -> tuple[bool, str | None]`。
- Produces: `DecisionModelAdapter.classify(query: str) -> ModelDecision`。

- [x] **Step 1: 编写阈值和分差测试**

```python
from intent.models import ModelDecision
from intent.policy import DecisionPolicy


def test_policy_accepts_confident_separated_result():
    policy = DecisionPolicy(confidence_threshold=0.70, margin_threshold=0.10)
    result = ModelDecision("order", 0.82, {"order": 0.82, "refund_after_sale": 0.12})
    assert policy.evaluate(result) == (True, None)


def test_policy_rejects_low_confidence():
    policy = DecisionPolicy(0.70, 0.10)
    result = ModelDecision("order", 0.69, {"order": 0.69, "refund_after_sale": 0.20})
    assert policy.evaluate(result) == (False, "low_confidence")


def test_policy_rejects_close_candidates():
    policy = DecisionPolicy(0.70, 0.10)
    result = ModelDecision("order", 0.76, {"order": 0.76, "refund_after_sale": 0.70})
    assert policy.evaluate(result) == (False, "ambiguous_scores")
```

- [x] **Step 2: 编写 TypeSafe 结果归一化测试**

使用 fake client 返回具有 `choice`、`confidence` 和 `probabilities` 属性的对象，验证适配器通过 `result.choices["intent"]` 读取，不再使用下标访问 `ChoiceAnswer`。

```python
def test_adapter_reads_choice_answer_attributes(fake_template):
    client = FakeTypeSafeClient(choice="coupon", confidence=0.88)
    result = DecisionModelAdapter(client, fake_template).classify("有什么优惠券")
    assert result.intent == "coupon"
    assert result.confidence == 0.88
```

- [x] **Step 3: 运行两组测试并确认失败**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_intent_policy.py tests/test_decision_model_adapter.py -v`

Expected: FAIL，原因是策略和适配器尚不存在。

- [x] **Step 4: 实现策略和适配器**

适配器调用形态固定为：

```python
result = self._client.system_one(
    model="decision-model-preview",
    state=query,
    questions={"intent": self._template.to_choice_question()},
)
answer = result.choices["intent"]
return ModelDecision(
    intent=answer.choice,
    confidence=float(answer.confidence),
    scores={key: float(value) for key, value in answer.probabilities.items()},
)
```

未知意图、缺少字段和非数值分数抛出 `InvalidModelOutput`，由编排器转换为第三层回退原因。

- [x] **Step 5: 运行测试并提交**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_intent_policy.py tests/test_decision_model_adapter.py -v`

Expected: PASS。

```bash
git add intent/policy.py intent/decision_model_adapter.py tests/test_intent_policy.py tests/test_decision_model_adapter.py
git commit -m "feat: add decision model intent adapter"
```

- [x] **Acceptance:** 正确使用 `ChoiceAnswer` 属性；低置信度、候选接近和非法输出均产生稳定的回退原因。

---

### Ticket T04: 实现第三层重型模型细粒度兜底

**Depends on:** T01

**Files:**

- Create: `intent/router_fallback_adapter.py`
- Create: `tests/test_router_fallback_adapter.py`

**Interfaces:**

- Consumes: YAML 中的 `models.fallback.system_prompt`、现有 `router_graph_llms`。
- Produces: `RouterFallbackAdapter.classify(query: str) -> ModelDecision`。
- Invariant: 不调用旧 `router_node()`，不接受旧 `0/1/2` 结果，只接受 12 类 JSON 输出。

- [x] **Step 1: 编写 JSON 解析测试**

```python
import pytest

from intent.router_fallback_adapter import InvalidFallbackOutput, RouterFallbackAdapter


def test_fallback_parses_fine_grained_json(fake_template):
    llm = FakeChatModel('{"intent":"refund_after_sale","confidence":0.86,"scores":{"refund_after_sale":0.86,"complaint":0.10}}')
    result = RouterFallbackAdapter(llm, fake_template).classify("餐洒了怎么退款")
    assert result.intent == "refund_after_sale"


@pytest.mark.parametrize("content", ["1", "order", '{"intent":"unknown"}'])
def test_fallback_rejects_old_or_invalid_output(content, fake_template):
    with pytest.raises(InvalidFallbackOutput):
        RouterFallbackAdapter(FakeChatModel(content), fake_template).classify("查询")
```

- [x] **Step 2: 运行测试并确认失败**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_router_fallback_adapter.py -v`

Expected: FAIL，原因是适配器尚不存在。

- [x] **Step 3: 实现细粒度提示词和严格 JSON 解析**

适配器将 YAML 中 12 类定义渲染到提示词，要求返回：

```json
{"intent":"order","confidence":0.91,"scores":{"order":0.91,"faq":0.05}}
```

使用 `json.loads` 解析，拒绝 Markdown 代码块、额外文本、未知意图、缺失字段和 `[0,1]` 以外的数值。网络异常原样抛给编排器记录。

- [x] **Step 4: 运行测试并提交**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_router_fallback_adapter.py -v`

Expected: PASS。

```bash
git add intent/router_fallback_adapter.py tests/test_router_fallback_adapter.py
git commit -m "feat: add fine grained heavy model fallback"
```

- [x] **Acceptance:** 第三层能输出 12 类统一契约，并明确拒绝旧三分类结果。

---

### Ticket T05: 建立 MySQL 审计存储

**Depends on:** T01

**Files:**

- Create: `database/schema/001_create_dianping_intent.sql`
- Create: `persistence/__init__.py`
- Create: `persistence/mysql_connection.py`
- Create: `persistence/mysql_audit_repository.py`
- Create: `tests/test_mysql_audit_repository.py`
- Modify: `utils/envUtils.py:9`

**Interfaces:**

- Produces: `build_mysql_url(db_url: str, username: str, password: str) -> str`。
- Produces: `MySqlAuditRepository.record(decision: IntentDecision, query: str, metadata: dict) -> None`。
- Invariant: 目标数据库固定为 `dianping_intent`；写入异常由调用方降级处理。

- [x] **Step 1: 编写 URL 转换和审计测试**

```python
from persistence.mysql_connection import build_mysql_url


def test_jdbc_url_is_converted_to_sqlalchemy_url():
    url = build_mysql_url(
        "jdbc:mysql://localhost:3306/dianping_intent?serverTimezone=Asia/Shanghai",
        "fandazi",
        "p@ss word",
    )
    assert url.startswith("mysql+pymysql://fandazi:p%40ss+word@localhost:3306/dianping_intent")


def test_repository_serializes_scores(fake_session, sample_intent_decision):
    MySqlAuditRepository(fake_session).record(sample_intent_decision, "查订单", {})
    params = fake_session.last_params
    assert params["final_intent"] == "order"
    assert '"order"' in params["scores_json"]
```

- [x] **Step 2: 运行测试并确认失败**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_mysql_audit_repository.py -v`

Expected: FAIL，原因是持久化模块尚不存在。

- [x] **Step 3: 创建数据库脚本**

`001_create_dianping_intent.sql` 使用以下确定结构：

```sql
CREATE DATABASE IF NOT EXISTS dianping_intent
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE dianping_intent;

CREATE TABLE IF NOT EXISTS intent_decision_audit (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  trace_id CHAR(36) NOT NULL,
  query_text TEXT NOT NULL,
  final_intent VARCHAR(64) NOT NULL,
  confidence DECIMAL(6,5) NOT NULL,
  scores_json JSON NOT NULL,
  source VARCHAR(32) NOT NULL,
  fallback_reason VARCHAR(64) NULL,
  template_version VARCHAR(32) NOT NULL,
  confidence_threshold DECIMAL(6,5) NOT NULL,
  margin_threshold DECIMAL(6,5) NOT NULL,
  latency_ms INT UNSIGNED NOT NULL,
  error_message TEXT NULL,
  created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uk_intent_audit_trace_id (trace_id),
  KEY idx_intent_audit_intent (final_intent),
  KEY idx_intent_audit_created_at (created_at)
) ENGINE=InnoDB;
```

- [x] **Step 4: 实现连接和参数化写入**

使用 SQLAlchemy `create_engine(pool_pre_ping=True, pool_recycle=1800)`；仓库使用 `sqlalchemy.text()` 和参数绑定，不拼接用户输入。`utils/envUtils.py` 新增：

```python
DB_URL = os.getenv("DB_URL", "jdbc:mysql://localhost:3306/dianping_intent")
DB_USERNAME = os.getenv("DB_USERNAME", "fandazi")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
```

- [x] **Step 5: 运行测试并提交**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_mysql_audit_repository.py -v`

Expected: PASS，不要求测试机存在真实 MySQL。

```bash
git add database persistence tests/test_mysql_audit_repository.py utils/envUtils.py
git commit -m "feat: add mysql intent decision audit"
```

- [x] **Acceptance:** JDBC 配置可转换，密码正确编码，审计采用参数化 SQL，单元测试不依赖真实数据库。

---

### Ticket T06: 编排三层意图识别和非阻塞审计

**Depends on:** T02、T03、T04、T05

**Files:**

- Create: `intent/orchestrator.py`
- Create: `tests/test_intent_orchestrator.py`

**Interfaces:**

- Consumes: `LocalRuleClassifier`、两个模型适配器、`DecisionPolicy`、审计仓库。
- Produces: `IntentDecisionOrchestrator.decide(query: str, trace_id: str | None = None) -> IntentDecision`。
- Invariant: 只在前一层未命中或不可信时调用下一层；第三层失败返回 `out_of_scope`。

- [x] **Step 1: 编写顺序和短路测试**

```python
def test_local_hit_skips_both_models(orchestrator_fakes):
    decision = orchestrator_fakes.orchestrator.decide("你好")
    assert decision.intent == "greeting"
    assert decision.source == "local_rule"
    assert orchestrator_fakes.decision_model.calls == 0
    assert orchestrator_fakes.fallback_model.calls == 0


def test_low_confidence_calls_heavy_fallback(orchestrator_fakes):
    orchestrator_fakes.decision_model.result = model_result("order", 0.51)
    orchestrator_fakes.fallback_model.result = model_result("refund_after_sale", 0.88)
    decision = orchestrator_fakes.orchestrator.decide("餐洒了怎么退款")
    assert decision.intent == "refund_after_sale"
    assert decision.source == "router_fallback"
    assert decision.fallback_reason == "low_confidence"


def test_all_layers_fail_returns_out_of_scope(orchestrator_fakes):
    orchestrator_fakes.decision_model.error = TimeoutError("decision timeout")
    orchestrator_fakes.fallback_model.error = TimeoutError("fallback timeout")
    decision = orchestrator_fakes.orchestrator.decide("???")
    assert decision.intent == "out_of_scope"
    assert decision.source == "fallback"
```

- [x] **Step 2: 编写审计降级测试**

```python
def test_audit_failure_does_not_break_decision(orchestrator_fakes):
    orchestrator_fakes.audit.error = RuntimeError("mysql unavailable")
    decision = orchestrator_fakes.orchestrator.decide("你好")
    assert decision.intent == "greeting"
    assert "mysql unavailable" in decision.audit_error
```

- [x] **Step 3: 运行测试并确认失败**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_intent_orchestrator.py -v`

Expected: FAIL，原因是编排器尚不存在。

- [x] **Step 4: 实现编排器**

`decide()` 必须用 `time.perf_counter()` 统计总耗时，用 `uuid.uuid4()` 生成默认 trace id，并按固定顺序执行。回退原因使用稳定枚举文本：`local_miss`、`low_confidence`、`ambiguous_scores`、`invalid_output`、`decision_model_error`、`router_fallback_error`。

模型异常不得向 LangGraph 冒泡；编程错误如构造参数缺失可以在启动时失败。

- [x] **Step 5: 运行测试并提交**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_intent_orchestrator.py -v`

Expected: PASS。

```bash
git add intent/orchestrator.py tests/test_intent_orchestrator.py
git commit -m "feat: orchestrate layered intent decisions"
```

- [x] **Acceptance:** 三层调用顺序、短路条件、最终兜底和审计降级均由测试证明。

---

### Ticket T07: 接入现有 LangGraph 主流程

**Depends on:** T06

**Files:**

- Create: `node/base_node/intentRouterNode.py`
- Create: `tests/test_intent_router_node.py`
- Modify: `states/QueryState.py:5`
- Modify: `graph/main_graph.py:11`

**Interfaces:**

- Consumes: `IntentDecisionOrchestrator.decide()`。
- Produces: `router_node(query_state: QueryState) -> Command`。
- State additions: `fine_intent`、`intent_confidence`、`intent_source`、`intent_template_version`、`intent_trace_id`。

- [x] **Step 1: 编写细粒度到现有节点的映射测试**

```python
import pytest

from node.base_node.intentRouterNode import command_from_decision


@pytest.mark.parametrize(
    ("intent", "goto", "legacy"),
    [
        ("greeting", "FixedResponseNode", 2),
        ("chitchat", "ChatNode", 0),
        ("out_of_scope", "ChatNode", 0),
        ("restaurant_recommendation", "sub_graph", 1),
        ("order", "sub_graph", 1),
        ("complaint", "sub_graph", 1),
    ],
)
def test_route_mapping(intent, goto, legacy, sample_decision):
    command = command_from_decision(sample_decision(intent), "用户问题")
    assert command.goto == goto
    assert command.update["current_intent"] == legacy
    assert command.update["fine_intent"] == intent
```

- [x] **Step 2: 运行测试并确认失败**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_intent_router_node.py -v`

Expected: FAIL，原因是新节点尚不存在。

- [x] **Step 3: 扩展状态并实现接入节点**

`current_intent` 保持整数兼容字段；新增字段使用 `NotRequired`，避免已有测试构造的最小状态失效。`ChatNode` 路由继续补充 `HumanMessage(content=query)`。

业务意图集合固定为：

```python
BUSINESS_INTENTS = {
    "restaurant_recommendation", "dish_recommendation", "restaurant_info",
    "review_query", "order", "coupon", "refund_after_sale", "complaint", "faq",
}
```

- [x] **Step 4: 切换主图入口**

仅将 `graph/main_graph.py` 的导入从旧 `routerNode` 改为新 `intentRouterNode`；图节点名称仍使用 `routerNode`，避免修改边和可视化结构。

- [x] **Step 5: 运行接入测试和旧测试收集**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_intent_router_node.py tests/test_intent_orchestrator.py -v`

Expected: PASS。

- [x] **Step 6: 提交**

```bash
git add node/base_node/intentRouterNode.py states/QueryState.py graph/main_graph.py tests/test_intent_router_node.py
git commit -m "feat: route langgraph with fine grained intents"
```

- [x] **Acceptance:** 12 类结果均能稳定映射到现有三个执行分支，旧 `current_intent` 消费者继续工作。

---

### Ticket T08: 建立 100 条细粒度评测并完善运行文档

**Depends on:** T07

**Files:**

- Create: `tests/evaluate_intent_architecture.py`
- Modify: `README.md`
- Modify: `.gitignore`

**Interfaces:**

- Consumes: `IntentDecisionOrchestrator` 和 100 条带细粒度标签的数据。
- Produces: 控制台汇总和 `tests/results/intent_architecture_results.json`。
- Invariant: 核心集按 12 个意图各 8 条，共 96 条；再增加 4 条“问候加业务”等混合边界样例组成 100 条。每条只有一个主标签，报告同时给出 96 条核心集和 100 条全集指标。

- [x] **Step 1: 创建均衡细粒度数据集**

不要继续沿用旧三分类期望值。数据必须覆盖纯问候、问候加业务、否定表达、投诉与退款边界、餐厅与菜品推荐边界、餐厅信息与评价边界。

- [x] **Step 2: 实现评测指标**

脚本输出：总体准确率、每类 precision/recall、平均耗时、P95 耗时、本地规则命中率、第二层接受率、第三层调用率、`out_of_scope` 率、高置信度错误数和模板版本。结果 JSON 不包含 API key 或数据库密码。

- [x] **Step 3: 编写指标计算单元测试**

将纯计算函数放在评测脚本中，并验证混淆矩阵和高置信度错误统计：

```python
def test_metrics_count_high_confidence_errors():
    rows = [
        {"expected": "order", "predicted": "order", "confidence": 0.91},
        {"expected": "order", "predicted": "coupon", "confidence": 0.92},
    ]
    metrics = calculate_metrics(rows, high_confidence=0.85)
    assert metrics["accuracy"] == 0.5
    assert metrics["high_confidence_errors"] == 1
```

- [x] **Step 4: 更新运行文档和忽略项**

README 必须写明：

```powershell
mysql -u root -p < database/schema/001_create_dianping_intent.sql
$env:DB_URL = "jdbc:mysql://localhost:3306/dianping_intent?useUnicode=true&characterEncoding=utf8&serverTimezone=Asia/Shanghai"
$env:DB_USERNAME = "fandazi"
$env:DB_PASSWORD = "<local-db-password>"
C:\Users\caid0\anaconda3\envs\pinnT\python.exe tests\evaluate_intent_architecture.py
```

`.gitignore` 增加 `tests/results/`，但不得忽略 `config/intent_templates.yaml` 和 `database/schema/`。

- [x] **Step 5: 运行全部离线测试**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_intent_*.py tests/test_decision_model_adapter.py tests/test_router_fallback_adapter.py tests/test_mysql_audit_repository.py -v`

Expected: PASS，且不调用真实远程模型。

- [x] **Step 6: 在凭据可用时运行在线评测**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe tests/evaluate_intent_architecture.py`

Expected: 完成 100 条测试，输出所有规定指标，并将逐条结果写入 `tests/results/intent_architecture_results.json`。

- [x] **Step 7: 提交**

```bash
git add tests/evaluate_intent_architecture.py README.md .gitignore
git commit -m "test: evaluate layered intent architecture"
```

- [x] **Acceptance:** 离线测试全绿；在线评测可重复运行；结果能够区分提示词错误、阈值错误和各层回退行为。

---

## Final Verification

- [ ] Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest -v`
- [ ] Run: `git diff --check`
- [ ] Run: `git status --short`，确认没有密钥、MySQL 数据文件或评测输出进入提交。
- [ ] 在 MySQL 中执行：`SELECT source, final_intent, COUNT(*) FROM dianping_intent.intent_decision_audit GROUP BY source, final_intent;`
- [ ] 手工验证“你好”命中本地规则，“你好，推荐一家川菜馆”进入业务识别，两个远程模型均异常时返回 `out_of_scope`。
