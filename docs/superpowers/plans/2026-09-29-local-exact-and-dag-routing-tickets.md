# Local Exact Intent And DAG Routing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将现有意图架构升级为“精准整句规则 -> 一次请求完成复杂度与主意图判断 -> 重模型分类兜底 -> 复合请求独立规划、校验和执行”的可审计实现。

**Architecture:** 第一层对安全清洗后的文本执行人工审核整句哈希匹配；第二层和第三层只返回 `IntentDecision`，不生成执行计划；仅当 `is_composite=true` 时，独立重模型 Planner 才生成 `DAGPlan`，计划必须通过工具白名单、参数 Schema、依赖和风险校验后才能由 Executor 执行。

**Tech Stack:** Python 3.10+、LangGraph、TypeSafe SDK 0.7.2、LangChain OpenAI、PyYAML 6.0.3、SQLAlchemy 2.0.54、PyMySQL、pytest、MySQL 8。

**Spec:** `docs/architecture/intent-dag-technical-design.md`

## Global Constraints

- 保留 12 个意图：`greeting`、`chitchat`、`restaurant_recommendation`、`dish_recommendation`、`restaurant_info`、`review_query`、`order`、`coupon`、`refund_after_sale`、`complaint`、`faq`、`out_of_scope`。
- 不修改 `node/base_node/decisionNode.py`、`node/base_node/routerNode.py` 和历史实验脚本的基线逻辑。
- `IntentDecision` 只表达分类结果和复杂度，不得包含 `plan`、工具参数或依赖关系。
- 第一层只允许规范化后的整句精确匹配，不得回退到子串、前缀、模糊相似度或宽泛正则分类。
- 第一层不终结 `out_of_scope`；规则配置异常或清洗有损时必须进入第二层。
- 第二层继续采用一次 `system_one` 请求返回 `is_composite + intent`；第三层只在第二层不满足策略时调用。
- DAG Planner 只在最终分类结果 `is_composite=true` 时调用，且不得覆盖已确认的主意图。
- 模型产生的 DAG 不得直接执行；必须先完整通过 Validator，禁止部分计划执行。
- 写操作、退款和投诉提交必须经过显式用户确认；首版 DAG 最多 8 个任务节点。
- 所有新增或修改的代码、测试和配置说明必须使用详细中文注释，并同步更新 `AGENTS.md` 中已过时的第一层约束。
- 所有新增实验必须写入 `docs/experiments/intent-routing-experiments.md`，包含目的、数据规模、控制变量、命令、实测数据和结论。
- 不提交密钥、真实用户数据和本地生成的数据库文件；不得改动 `node/agent/rag/chroma_db/chroma.sqlite3`。

## Ticket Dependency Graph

```text
T01 契约解耦
 ├─> T02 安全文本清洗
 │     └─> T03 规则配置与哈希索引
 │            └─> T04 规则语料与人工审核
 │                   └─> T05 第一层分类与路由接入
 │                          └─> T06 审计扩展
 └─> T07 工具注册表
        └─> T08 重模型 DAG Planner
               └─> T09 DAG Validator
                      └─> T10 DAG Executor

T05 + T06 + T08 + T09 + T10
               └─> T11 LangGraph 端到端接入
                         └─> T12 影子实验、回归验证与文档收口
```

---

### Ticket T01: 解耦意图分类契约与 DAG 契约

**Depends on:** 无

**Files:**

- Modify: `intent/models.py`
- Modify: `node/base_node/intentRouterNode.py`
- Create: `dag/__init__.py`
- Create: `dag/models.py`
- Modify: `states/QueryState.py`
- Modify: `tests/test_intent_router_node.py`
- Create: `tests/test_dag_models.py`

**Interfaces:**

- `ModelDecision` 和 `IntentDecision` 保留 `is_composite` 与 `complexity_confidence`，删除 `plan`。
- `DAGPlanningRequest` 接收原始查询、主意图、追踪 ID 和允许使用的工具描述。
- `DAGPlan`、`DAGTask`、`DAGExecutionResult` 迁移到独立 `dag` 模块。
- `intentRouterNode` 只写分类状态和 `execution_mode`，不创建 `dag_plan`。

- [x] **Step 1: 编写契约隔离测试**

在 `tests/test_dag_models.py` 和 `tests/test_intent_router_node.py` 断言：

```python
def test_intent_decision_does_not_expose_plan_field():
    assert "plan" not in IntentDecision.__dataclass_fields__


def test_composite_route_only_selects_dag_execution_mode():
    command = command_from_decision(sample_composite_decision())
    assert command.update["execution_mode"] == "dag"
    assert "dag_plan" not in command.update
```

- [x] **Step 2: 运行测试并确认失败**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_dag_models.py tests/test_intent_router_node.py -v`

Expected: FAIL，当前 `IntentDecision` 仍含 `plan`，且 DAG 独立模型尚不存在。

- [x] **Step 3: 建立独立 DAG 数据契约**

`dag/models.py` 至少提供：

```python
@dataclass(frozen=True)
class DAGPlanningRequest:
    query: str
    primary_intent: IntentName
    trace_id: str
    allowed_tools: tuple["ToolSpec", ...]


@dataclass(frozen=True)
class DAGTask:
    task_id: str
    intent: IntentName
    tool: str
    arguments: Mapping[str, Any]
    depends_on: tuple[str, ...] = ()
    requires_confirmation: bool = False


@dataclass(frozen=True)
class DAGPlan:
    plan_id: str
    planner_model: str
    planner_version: str
    tasks: tuple[DAGTask, ...]


@dataclass(frozen=True)
class DAGExecutionResult:
    plan_id: str
    status: Literal["completed", "failed", "waiting_confirmation"]
    task_results: Mapping[str, "DAGTaskResult"]
```

- [x] **Step 4: 删除意图对象中的规划职责**

从 `intent/models.py` 删除 `DAGTask`、`DAGPlan` 及两个 `plan` 字段；更新 `intentRouterNode.py`，复合请求只设置 `execution_mode="dag"`。

- [x] **Step 5: 补齐 LangGraph 可序列化状态字段**

在 `QueryState` 中保留普通字典形态的 `dag_plan`，并补充 `dag_plan_id`、`dag_planner_version`、`dag_execution_result`、`dag_error`；中文注释明确这些字段由 DAG 节点写入，不属于意图分类结果。

- [x] **Step 6: 运行契约测试与现有意图回归测试**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_dag_models.py tests/test_intent_router_node.py tests/test_intent_orchestrator.py -v`

Expected: PASS。

- [x] **Step 7: 提交 T01**

Run: `git add intent/models.py dag/__init__.py dag/models.py node/base_node/intentRouterNode.py states/QueryState.py tests/test_dag_models.py tests/test_intent_router_node.py && git commit -m "refactor: separate intent and dag contracts"`

---

### Ticket T02: 实现第一层安全文本清洗器

**Depends on:** T01

**Files:**

- Create: `intent/local_text_cleaner.py`
- Create: `tests/test_local_text_cleaner.py`

**Interfaces:**

```python
@dataclass(frozen=True)
class CleaningResult:
    normalized_query: str
    cleaning_events: tuple[str, ...]
    lossy_cleanup: bool


def normalize_for_exact_match(query: str) -> CleaningResult:
    """按固定顺序清洗输入；无法证明语义不变时设置有损标记。"""
```

- [x] **Step 1: 编写无损清洗测试**

覆盖 `NFKC`、英文小写、连续标点、空格、换行、emoji、安全展示型 HTML、首尾 `~~~`/`***` 和句尾语气标点，断言标准文本及 `cleaning_events`。

- [x] **Step 2: 编写有损短路测试**

覆盖合法 URL、短链、带属性或脚本的 HTML、未闭合标签、正文内部星号/波浪线、混淆 URL、清洗后为空，断言 `lossy_cleanup is True`。

- [x] **Step 3: 运行测试并确认失败**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_local_text_cleaner.py -v`

Expected: FAIL，清洗模块尚不存在。

- [x] **Step 4: 实现固定顺序清洗流水线**

使用 `unicodedata.normalize`、`html.parser.HTMLParser` 和 `urllib.parse.urlparse` 等结构化能力；仅对格式明确的展示噪声清洗。不得用一个宽泛正则同时删除 emoji、HTML、URL 和业务字符。

- [x] **Step 5: 记录稳定清洗事件**

事件名称固定为 `normalized_nfkc`、`removed_control_whitespace`、`stripped_safe_html`、`removed_invalid_url_noise`、`removed_emoji`、`collapsed_punctuation`、`removed_edge_decorations`、`lowercased_ascii`、`collapsed_whitespace`、`trimmed_terminal_punctuation`；同一事件每次请求最多记录一次。

- [x] **Step 6: 运行测试**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_local_text_cleaner.py -v`

Expected: PASS。

- [x] **Step 7: 提交 T02**

Run: `git add intent/local_text_cleaner.py tests/test_local_text_cleaner.py && git commit -m "feat: add safe local intent text normalization"`

---

### Ticket T03: 实现精准规则配置加载与只读哈希索引

**Depends on:** T02

**Files:**

- Create: `config/local_exact_intents.yaml`
- Create: `intent/local_exact_template_loader.py`
- Create: `tests/test_local_exact_template_loader.py`

**Interfaces:**t

```python
@dataclass(frozen=True)
class LocalExactTemplate:
    version: str
    normalization_version: str
    index: Mapping[str, IntentName]


def load_local_exact_template(
    path: Path,
    allowed_intents: Collection[str],
) -> LocalExactTemplate:
    """严格校验 YAML，并返回不可变的规范化整句索引。"""
```

- [x] **Step 1: 创建最小合法配置与失败测试**

先加入每类 2 至 3 条人工可核对样例；测试未知意图、`out_of_scope`、空文案、额外字段、不支持版本、同意图重复、跨意图规范化冲突和会产生有损清洗的规则。

- [x] **Step 2: 运行测试并确认失败**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_local_exact_template_loader.py -v`

Expected: FAIL，加载器尚不存在。

- [x] **Step 3: 实现严格 YAML 校验**

加载器调用 T02 的同一规范化函数构建索引；任何规则产生 `lossy_cleanup=true` 都视为配置错误。发现任一错误时整体加载失败，不保留部分规则。

- [x] **Step 4: 构建只读哈希映射**

用 `MappingProxyType` 包装 `normalized_query -> intent`；加载阶段允许 `O(N x L)`，请求查询必须为单次哈希查找，不遍历全部规则。

- [x] **Step 5: 运行配置测试**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_local_exact_template_loader.py -v`

Expected: PASS。

- [x] **Step 6: 提交 T03**

Run: `git add config/local_exact_intents.yaml intent/local_exact_template_loader.py tests/test_local_exact_template_loader.py && git commit -m "feat: load exact intent rules into immutable index"`

---

### Ticket T04: 扩充并审核第一层规则语料

**Depends on:** T03

**Files:**

- Modify: `config/local_exact_intents.yaml`
- Create: `docs/reviews/local-exact-v1-review.md`
- Create: `tests/test_local_exact_corpus.py`

**Interfaces and Quality Gates:**

- 覆盖除 `out_of_scope` 外的 11 个意图。
- 当前目标规模为 1760 条，即除 `out_of_scope` 外的 11 类意图各 160 条；本轮额外覆盖以“请”或“帮我”开头文案的去礼貌前缀变体，准确性优先于条数，不以凑数作为验收标准。
- 每条文案必须是单意图、不依赖上下文、不含变量和真实数据、无合理的跨意图解释。

- [x] **Step 1: 编写语料完整性测试**

测试所有意图均有规则、`out_of_scope` 无规则、规范化后全局无冲突、无 URL/HTML/隐私数据形态、无空白文案，并输出各意图条数供审核。

- [x] **Step 2: 分批增加候选文案**

按 `greeting/chitchat`、推荐查询、餐厅信息与评价、订单优惠售后、投诉与 FAQ 分组，每批新增后立即运行加载器和语料测试。

- [ ] **Step 3: 完成人工审核记录**

`docs/reviews/local-exact-v1-review.md` 记录规则版本、各意图数量、审核日期、准入标准、删除的歧义表达及删除原因；不得将“脚本校验通过”等同于“人工语义审核完成”。

- [x] **Step 4: 验证复合句和否定句不会误命中**

在测试中为短规则追加前后业务内容，并加入“我不想退款”“查询订单并申请退款”等反例，断言其规范化文本不在索引中。

- [x] **Step 5: 运行语料测试**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_local_exact_template_loader.py tests/test_local_exact_corpus.py -v`

Expected: PASS，控制台显示 11 类条数且规范化冲突数为 0。

- [x] **Step 6: 提交 T04**

Run: `git add config/local_exact_intents.yaml docs/reviews/local-exact-v1-review.md tests/test_local_exact_corpus.py && git commit -m "data: add reviewed exact intent phrase corpus"`

---

### Ticket T05: 重构第一层分类器并接入三层编排

**Depends on:** T04

**Files:**

- Modify: `intent/models.py`
- Modify: `intent/local_rules.py`
- Modify: `intent/orchestrator.py`
- Modify: `node/base_node/intentRouterNode.py`
- Modify: `tests/test_intent_local_rules.py`
- Modify: `tests/test_intent_orchestrator.py`

**Interfaces:**

- `LocalRuleClassifier.classify(query: str) -> ModelDecision | None` 保持调用形态，内部改为整句哈希查询。
- 本地命中的 `ModelDecision` 携带 `rule_version`、`normalized_query`、`cleaning_events`、`lossy_cleanup=False`。
- 配置不可用、未命中或有损清洗均返回 `None`，由编排器进入第二层。

- [x] **Step 1: 将现有包含匹配测试改为整句契约测试**

断言审核文案命中；文案前后增加业务内容不命中；有损输入不命中；本地命中不会调用两个模型；未命中和配置错误会调用第二层。

- [x] **Step 2: 运行测试并确认失败**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_intent_local_rules.py tests/test_intent_orchestrator.py -v`

Expected: FAIL，当前实现仍使用 greeting 子串和业务信号否决逻辑。

- [x] **Step 3: 替换本地分类实现**

删除 `_PURE_GREETING_PHRASES`、`_SELF_INTRO_PHRASES`、`_BUSINESS_SIGNALS` 和包含判断；初始化时加载只读索引，分类时只执行清洗、安全短路和一次 `index.get(normalized_query)`。

- [x] **Step 4: 实现配置故障降级**

加载失败时记录高优先级日志并禁用第一层，不在每次请求重复加载或重复报错；模型路由仍可正常工作。

- [x] **Step 5: 更新编排结果映射和逐层日志**

本地未命中日志必须区分 `empty_input`、`lossy_cleanup`、`exact_rule_miss`、`local_rule_unavailable`；命中日志记录规则版本和清洗事件，但不得记录密钥或完整敏感参数。

- [x] **Step 6: 运行第一层和编排回归测试**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_local_text_cleaner.py tests/test_local_exact_template_loader.py tests/test_local_exact_corpus.py tests/test_intent_local_rules.py tests/test_intent_orchestrator.py -v`

Expected: PASS。

- [x] **Step 7: 提交 T05**

Run: `git add intent/models.py intent/local_rules.py intent/orchestrator.py node/base_node/intentRouterNode.py tests/test_intent_local_rules.py tests/test_intent_orchestrator.py && git commit -m "feat: route exact local intent matches"`

---

### Ticket T06: 扩展意图与清洗审计

**Depends on:** T05

**Files:**

- Create: `database/schema/002_extend_intent_audit.sql`
- Modify: `persistence/mysql_audit_repository.py`
- Modify: `tests/test_mysql_audit_repository.py`

**Interfaces:**

- 审计新增 `is_composite`、`complexity_confidence`、`rule_version`、`normalized_query`、`cleaning_events_json`、`lossy_cleanup`、`execution_mode`。
- 迁移只允许增加字段和索引，不修改或删除历史审计数据。
- 审计失败只写入 `audit_error` 和日志，不改变路由结果。

- [x] **Step 1: 编写序列化测试**

分别覆盖本地命中、第二层成功、第三层兜底和审计异常，断言 JSON 使用 `ensure_ascii=False` 且新增字段参数化写入。

- [x] **Step 2: 运行测试并确认失败**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_mysql_audit_repository.py -v`

Expected: FAIL，仓库尚未写入新增字段。

- [x] **Step 3: 添加幂等迁移并更新仓库**

为筛选频繁的 `source`、`rule_version`、`is_composite` 建索引；清洗事件使用 JSON 文本保存。数据库连接继续复用环境变量，不写真实凭据。

- [x] **Step 4: 运行审计测试**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_mysql_audit_repository.py tests/test_intent_orchestrator.py -v`

Expected: PASS。

- [x] **Step 5: 提交 T06**

Run: `git add database/schema/002_extend_intent_audit.sql persistence/mysql_audit_repository.py tests/test_mysql_audit_repository.py && git commit -m "feat: audit local normalization and complexity decisions"`

---

### Ticket T07: 建立 DAG 工具白名单与 Schema 注册表

**Depends on:** T01

**Files:**

- Create: `dag/tool_registry.py`
- Create: `dag/tool_adapters.py`
- Create: `tests/test_dag_tool_registry.py`

**Interfaces:**

```python
@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: Mapping[str, Any]
    output_schema: Mapping[str, Any]
    risk_level: Literal["read", "write", "high_risk"]


class ToolRegistry:
    def specs(self) -> tuple[ToolSpec, ...]: ...
    def require(self, name: str) -> ToolSpec: ...
    async def invoke(self, name: str, arguments: Mapping[str, Any]) -> Any: ...
```

- [ ] **Step 1: 编写注册、重复名称和未知工具测试**

首版注册现有只读能力：`top_menu`、`search_menu_by_taste`、`search_orders`、`rag_search`。写操作能力只注册 Schema 和风险级别，不在没有真实后端接口时伪造成功实现。

- [ ] **Step 2: 运行测试并确认失败**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_dag_tool_registry.py -v`

Expected: FAIL，注册表尚不存在。

- [ ] **Step 3: 封装现有 LangChain 工具**

适配器把 LangChain `StructuredTool` 的调用形式转换为统一异步接口；返回值保持 JSON 可序列化，异常转换为包含工具名和稳定错误码的 `ToolExecutionError`。

- [ ] **Step 4: 固定风险分类**

查询类工具为 `read`；退款申请、投诉提交和会改变订单状态的工具必须标为 `high_risk`，后续 Validator 据此要求确认节点。

- [ ] **Step 5: 运行注册表测试**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_dag_tool_registry.py -v`

Expected: PASS。

- [ ] **Step 6: 提交 T07**

Run: `git add dag/tool_registry.py dag/tool_adapters.py tests/test_dag_tool_registry.py && git commit -m "feat: add schema driven dag tool registry"`

---

### Ticket T08: 实现独立重模型 DAG Planner

**Depends on:** T07

**Files:**

- Create: `config/dag_planner.yaml`
- Create: `dag/planner.py`
- Create: `tests/test_dag_planner.py`

**Interfaces:**

```python
class DAGPlanner:
    async def plan(self, request: DAGPlanningRequest) -> DAGPlan:
        """调用独立重模型，将复合请求转换为尚未执行的结构化计划。"""
```

- [ ] **Step 1: 编写结构化解析测试**

使用假模型覆盖合法计划、非法 JSON、未知字段、超过 8 个节点、模型改写主意图、空任务和模型异常。Planner 只负责严格解析，工具和图合法性由 T09 Validator 判断。

- [ ] **Step 2: 运行测试并确认失败**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_dag_planner.py -v`

Expected: FAIL，Planner 尚不存在。

- [ ] **Step 3: 创建版本化 Planner 模板**

模板必须包含大众点评类背景、主意图只读约束、工具白名单及输入 Schema、依赖引用格式、高风险操作确认要求、禁止生成 URL/SQL/Shell/任意代码等规则。

- [ ] **Step 4: 实现严格 JSON 到数据类转换**

拒绝模型输出中的额外顶层字段和任务字段；服务端生成或校验 `plan_id`，不得信任模型提供的可执行对象。

- [ ] **Step 5: 运行 Planner 测试**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_dag_planner.py -v`

Expected: PASS。

- [ ] **Step 6: 提交 T08**

Run: `git add config/dag_planner.yaml dag/planner.py tests/test_dag_planner.py && git commit -m "feat: add heavy model dag planner"`

---

### Ticket T09: 实现 DAG 计划校验器

**Depends on:** T08

**Files:**

- Create: `dag/validator.py`
- Create: `tests/test_dag_validator.py`

**Interfaces:**

```python
@dataclass(frozen=True)
class PlanValidationResult:
    valid: bool
    errors: tuple["PlanValidationError", ...]


class DAGPlanValidator:
    def validate(self, plan: DAGPlan, registry: ToolRegistry) -> PlanValidationResult: ...
```

- [ ] **Step 1: 编写完整拒绝矩阵测试**

覆盖重复任务 ID、未知工具、参数缺失/多余/类型错误、未知依赖、自依赖、循环依赖、节点超限、URL/SQL/Shell/代码字段、高风险工具缺少确认节点以及合法并行图。

- [ ] **Step 2: 运行测试并确认失败**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_dag_validator.py -v`

Expected: FAIL，Validator 尚不存在。

- [ ] **Step 3: 按固定顺序执行校验**

顺序固定为结构上限、ID 唯一性、工具白名单、参数 JSON Schema、依赖存在性、无环检测、危险内容、确认要求；错误使用稳定代码，便于审计和 Planner 重试提示。

- [ ] **Step 4: 保证全有或全无**

任一错误存在时只返回错误列表，不返回“部分可执行任务”；Validator 不调用任何工具，也不修改计划。

- [ ] **Step 5: 运行校验器测试**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_dag_validator.py -v`

Expected: PASS。

- [ ] **Step 6: 提交 T09**

Run: `git add dag/validator.py tests/test_dag_validator.py && git commit -m "feat: validate dag plans before execution"`

---

### Ticket T10: 实现依赖感知 DAG Executor

**Depends on:** T09

**Files:**

- Create: `dag/executor.py`
- Create: `tests/test_dag_executor.py`

**Interfaces:**

```python
class DAGExecutor:
    async def execute(
        self,
        plan: DAGPlan,
        registry: ToolRegistry,
        confirmed_task_ids: frozenset[str] = frozenset(),
    ) -> DAGExecutionResult: ...
```

- [ ] **Step 1: 编写执行顺序和并发测试**

使用可控假工具断言：依赖节点串行、同层节点通过 `asyncio.gather` 并发、参数中的 `${task_id.field}` 只从已完成结果解析、失败节点阻止其后继但不误执行依赖它的任务。

- [ ] **Step 2: 编写确认与失败测试**

高风险任务未确认时返回 `waiting_confirmation` 且不调用工具；工具超时、输出不可序列化和引用字段不存在时返回稳定失败结果，并记录已完成节点。

- [ ] **Step 3: 运行测试并确认失败**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_dag_executor.py -v`

Expected: FAIL，Executor 尚不存在。

- [ ] **Step 4: 实现拓扑分层执行**

Executor 只接受已经通过 Validator 的计划；每层执行前解析参数引用，同层并发调用，层结束后统一写入任务结果，再释放下一层。

- [ ] **Step 5: 实现稳定状态与错误码**

任务状态限定为 `pending/running/completed/failed/blocked/waiting_confirmation`；异常不得直接泄漏堆栈或敏感参数到用户响应。

- [ ] **Step 6: 运行 Executor 测试**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_dag_executor.py -v`

Expected: PASS。

- [ ] **Step 7: 提交 T10**

Run: `git add dag/executor.py tests/test_dag_executor.py && git commit -m "feat: execute validated dag plans by dependency"`

---

### Ticket T11: 将 Planner、Validator 和 Executor 接入 LangGraph

**Depends on:** T05、T06、T08、T09、T10

**Files:**

- Create: `node/base_node/dagPlannerNode.py`
- Create: `node/base_node/dagExecutorNode.py`
- Modify: `node/base_node/intentRouterNode.py`
- Modify: `graph/main_graph.py`
- Modify: `states/QueryState.py`
- Create: `tests/test_dag_nodes.py`
- Create: `tests/test_main_graph_routing.py`

**Routing Contract:**

```text
IntentDecision(is_composite=false) -> 现有单意图路径
IntentDecision(is_composite=true)  -> dag_planner_node
dag_planner_node(valid)            -> dag_executor_node
dag_planner_node(invalid once)     -> 重新规划一次
dag_planner_node(invalid twice)    -> clarification/controlled_failure
dag_executor_node(completed)       -> response_node
dag_executor_node(waiting)         -> 用户确认路径
```

- [ ] **Step 1: 编写图路由测试**

用假 Orchestrator、Planner、Validator、Executor 覆盖简单请求、复合请求、首次校验失败后重试成功、连续两次失败、等待确认和执行失败。

- [ ] **Step 2: 运行测试并确认失败**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_dag_nodes.py tests/test_main_graph_routing.py -v`

Expected: FAIL，图中尚无 DAG 节点和条件边。

- [ ] **Step 3: 实现 Planner 节点与一次重试**

节点从 `query`、`fine_intent`、`intent_trace_id` 和注册表构造 `DAGPlanningRequest`；校验失败时把稳定错误代码反馈给 Planner，仅允许一次重试。第二次失败写入 `dag_error`，不得改写为 `out_of_scope`。

- [ ] **Step 4: 实现 Executor 节点**

节点只能读取已经通过校验并序列化到状态的计划；将 `DAGExecutionResult` 转换为普通字典写入 `dag_execution_result`，供响应节点汇总。

- [ ] **Step 5: 修改主图条件边**

简单请求保持现有 `ChatNode/sub_graph/FixedResponseNode` 行为；复合请求进入新增 DAG 路径。旧调用方未提供新增状态字段时仍可启动。

- [ ] **Step 6: 增加逐阶段日志**

日志至少包含 `trace_id`、`plan_id`、节点数、校验结果、重试次数、任务状态和总耗时；不得输出订单详情、用户地址或工具完整敏感返回。

- [ ] **Step 7: 运行端到端图测试与全部单元测试**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest tests/test_dag_nodes.py tests/test_main_graph_routing.py tests -v`

Expected: PASS，且现有简单请求路由无回归。

- [ ] **Step 8: 提交 T11**

Run: `git add node/base_node/dagPlannerNode.py node/base_node/dagExecutorNode.py node/base_node/intentRouterNode.py graph/main_graph.py states/QueryState.py tests/test_dag_nodes.py tests/test_main_graph_routing.py && git commit -m "feat: integrate composite dag flow into langgraph"`

---

### Ticket T12: 影子实验、全量验证与文档收口

**Depends on:** T11

**Files:**

- Create: `tests/evaluate_local_exact_shadow.py`
- Create: `tests/evaluate_dag_planning.py`
- Create: `tests/data/dag_planning_cases.yaml`
- Create: `tests/results/local_exact_shadow.json`
- Create: `tests/results/dag_planning_evaluation.json`
- Modify: `docs/experiments/intent-routing-experiments.md`
- Modify: `docs/architecture/intent-dag-technical-design.md`
- Modify: `AGENTS.md`

**Metrics:**

- 第一层：命中率、命中准确率、复杂请求误终结数、有损清洗终结数、各清洗事件分布、P50/P95 延迟。
- DAG：任务拆解完整率、工具选择准确率、参数 Schema 通过率、依赖正确率、计划首次可执行率、重试后可执行率、平均节点数、Planner P50/P95 延迟。
- 端到端：简单请求三层调用率、复合请求 Planner 调用率、执行成功率、澄清率、受控失败率。

- [ ] **Step 1: 创建独立评测数据集**

第一层数据至少包含规则命中、近似未命中、否定、复合、有损输入五组；DAG 数据至少包含串行、并行、串并混合、高风险确认和不可执行五组。评测数据不得直接复制 Planner few-shot 示例。

- [ ] **Step 2: 编写评测脚本单元测试**

用固定假结果验证指标计算，防止准确率、调用率、P95 和重试率统计错误。

- [ ] **Step 3: 运行离线单元测试和全量回归**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe -m pytest -v`

Expected: 全部 PASS；若存在依赖外部服务的测试，必须单独报告跳过原因，不能把跳过当作通过。

- [ ] **Step 4: 执行第一层影子评测**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe tests/evaluate_local_exact_shadow.py --output tests/results/local_exact_shadow.json`

Acceptance: 精准规则测试集准确率 `100%`、复杂请求误终结 `0`、有损清洗终结 `0`、规范化冲突 `0`。

- [ ] **Step 5: 执行 DAG Planner 在线评测**

Run: `C:/Users/caid0/anaconda3/envs/pinnT/python.exe tests/evaluate_dag_planning.py --output tests/results/dag_planning_evaluation.json`

Acceptance: 结果必须记录实际样本数和每项指标；未实际调用模型时标记“未完成在线测量”，不得填写估算数据。

- [ ] **Step 6: 更新实验文档**

在 `docs/experiments/intent-routing-experiments.md` 新增实验编号，写清目的、数据、控制变量、命令、逐项实测结果、错误案例、结论和对上线开关的影响。

- [ ] **Step 7: 更新架构与开发规范**

将技术文档中的“计划新增/尚未实现”改为真实状态；更新文件职责表。将 `AGENTS.md` 的旧约束“本地规则只处理纯问候”改为“只处理人工审核、规范化整句完全匹配的确定性意图”。

- [ ] **Step 8: 检查仓库状态与敏感信息**

Run: `git status --short`

Run: `git diff --check`

Run: `rg -n "(api[_-]?key|password|secret|token)\s*[:=]\s*['\"][^'\"]+" config intent dag node tests docs -g "*.py" -g "*.yaml" -g "*.md"`

Expected: 只有本任务预期文件；无空白错误和真实密钥；`node/agent/rag/chroma_db/chroma.sqlite3` 不进入提交。

- [ ] **Step 9: 提交 T12**

Run: `git add tests/evaluate_local_exact_shadow.py tests/evaluate_dag_planning.py tests/data/dag_planning_cases.yaml tests/results/local_exact_shadow.json tests/results/dag_planning_evaluation.json docs/experiments/intent-routing-experiments.md docs/architecture/intent-dag-technical-design.md AGENTS.md && git commit -m "test: evaluate exact intent and dag routing architecture"`

## Final Verification

- [ ] `IntentDecision` 不包含 `plan`，意图层和执行层职责已经分离。
- [ ] 第一层只执行安全清洗和整句哈希查询，没有子串、前缀、模糊匹配或宽泛正则分类。
- [ ] 配置错误、有损清洗和规则未命中都会进入第二层。
- [ ] 第二层一次请求返回 `is_composite + intent`，策略失败才调用第三层。
- [ ] 第三层只做分类兜底，不生成 DAG 计划。
- [ ] 只有最终 `is_composite=true` 才调用独立重模型 Planner。
- [ ] 所有 DAG 在执行前通过工具、Schema、依赖、环、节点上限和风险校验。
- [ ] 高风险任务未经确认不会执行；计划失败不会被错误归类为 `out_of_scope`。
- [ ] 简单请求仍走现有流程，未增加 Planner 调用延迟。
- [ ] MySQL 审计失败不阻塞分类和执行流程。
- [ ] 所有新增代码、测试、配置均有准确的中文注释。
- [ ] 所有实验包含真实结果数据，未运行的在线实验明确标记未完成。
- [ ] 全量测试通过，技术文档、实验文档和 `AGENTS.md` 与实现一致。

