# 意图识别与 DAG 执行架构技术文档

## 1. 文档目的

本文定义大众点评类美食 APP 的最终意图识别结果契约，以及复合请求进入 DAG 任务编排的技术边界。

本文解决四个问题：

1. 第一层如何通过人工审核文案安全终结确定性请求。
2. 第二层如何在一次模型请求中同时判断复杂度和主意图。
3. 第二层何时结束主流程，何时触发第三层兜底。
4. 简单请求和复合请求分别返回什么，后续节点如何消费结果。

第一层精准规则、第二层双问题请求、第三层完整契约、DAG Planner、Validator、Executor 和 LangGraph 状态传递均已实现。本文描述当前代码行为；在线 Planner 质量评测仍按实验文档持续积累。

## 2. 最终架构

```text
用户输入
   |
   v
第一层：LocalExactIntentClassifier
        输入校验 -> 有限规范化 -> 整句哈希查询
   |-- 唯一命中 -> 返回人工审核的本地意图
   `-- 未命中/规则不可用 -> 第二层
        |
        v
第二层：DecisionModelAdapter
        一次 system_one 请求
        |-- noul: is_composite
        `-- choice: intent
             |
             |-- 结果完整且通过策略
             |      |-- false -> 单意图业务流程
             |      `-- true  -> DAG Planner（独立重模型）
             |
             `-- 结果异常/低置信度/候选冲突 -> 第三层
                    |
                    v
第三层：RouterFallbackAdapter
        重新返回 is_composite + intent
             |-- 合法且 false -> 单意图业务流程
             |-- 合法且 true  -> DAG Planner（独立重模型）
             `-- 失败 -> out_of_scope
```

第二层是正常主路径，第三层是可靠性兜底。第三层重模型只负责分类纠错，不生成执行计划。DAG Planner 是复合状态确认后的独立重模型调用，负责将原始请求转换为可校验、可执行的任务图。

## 3. 第一层精准意图规则

### 3.1 背景与目标

旧版第一层通过短语包含关系识别 `greeting`，业务请求全部进入 `decision-model-preview`。当前实现已替换为人工审核文案的规范化整句哈希匹配，避免包含匹配把复杂表达误判为简单问候。

第一层目标重构为：**基于人工审核文案的规范化整句哈希匹配层**。

设计目标：

- 只终结语义明确、经过人工审核的固定表达。
- 使用只读哈希表实现低延迟整句查询。
- 禁止关键词包含、前缀、模糊相似度和宽泛正则分类。
- 未命中时无条件进入第二层，不猜测意图。
- 允许逐步增加确定文案，提高第一层终结率。
- 保持“本地规则 -> 决策模型 -> 重型模型 -> `out_of_scope`”的顺序。

“绝对安全”是设计目标，不代表自然语言场景下可以给出数学上的零误判保证。

### 3.2 第一层处理流程

```text
用户输入
  |
  v
输入合法性检查
  |
  v
有限文本规范化
  |
  v
只读哈希表整句查询
  |-- 唯一命中 -> 返回本地意图
  `-- 未命中   -> 第二层 decision-model-preview
```

第一层不处理候选意图竞争，不执行概率评分，也不判断复合任务。复合句不会与单句规则完全相等，因此自然进入第二层，由第二层同时判断 `is_composite + intent`。

### 3.3 规则边界

第一层可以处理问候、自我介绍和业务意图，但仅限人工审核后、规范化整句完全匹配的确定文案。禁止根据单个关键词、包含关系、前缀、模糊相似度或宽泛正则直接分类。

`decisionNode.py`、`routerNode.py` 和历史实验文件继续作为基线保留，不因第一层重构而修改。

第一层不终结 `out_of_scope`。平台外表达空间过大，固定文案无法覆盖其开放边界，相关输入统一进入模型层判断。

### 3.4 规则数据文件

已实现：

```text
config/local_exact_intents.yaml
```

`config/intent_templates.yaml` 继续作为 12 类意图定义、边界、模型示例和阈值的配置源。`local_exact_intents.yaml` 只保存第一层确定文案及规范化版本，不重复定义意图含义。

```yaml
# 第一层仅允许规范化后的整句完全匹配。
version: local-exact-v1

normalization:
  unicode: NFKC
  lowercase_ascii: true
  trim_whitespace: true
  trim_terminal_punctuation: true
  collapse_repeated_punctuation: true
  remove_line_breaks: true
  remove_emoji: true
  strip_html_tags: true
  remove_invalid_urls: true
  remove_redundant_decorations: true

intents:
  greeting:
    - "你好"
    - "您好"
    - "哈喽"

  dish_recommendation:
    - "给我推荐一道菜"
    - "给我推荐一个套餐"

  restaurant_recommendation:
    - "给我推荐一家餐厅"
    - "推荐一家附近的火锅店"
```

当前规则集包含 1760 条人工审核文案，覆盖除 `out_of_scope` 外的 11 个意图，每类 160 条。规则上线前仍需完成人工审查，文案数量不是验收目标。

### 3.5 文案准入规则

每条文案必须满足：

- 只表达一个意图。
- 不包含复合请求或多个处理目标。
- 不包含作用范围不明确的否定。
- 不依赖上文、图片、位置选择或指代对象。
- 不使用正则、占位符或变量。
- 不包含订单号、手机号、地址等真实数据。
- 不存在可归入多个意图的合理解释。
- 规范化后不能与同意图或其他意图规则重复。

“给我推荐一道菜”可以收录；“推荐一个菜单”可能表示菜品、套餐或完整菜单，不能收录。

### 3.6 文本规范化

规范化只执行以下有限操作，并按固定顺序处理：

1. 校验输入为非空字符串。
2. 使用 Unicode `NFKC` 统一全角和半角。
3. 移除 `\r`、`\n`、`\t` 等换行和控制空白，并替换为单个普通空格。
4. 移除经过安全解析确认的 HTML 标签，保留标签内的可见文本。
5. 移除独立出现且无法通过 URL 解析的无效 URL 噪声；合法 URL 或包含业务参数的 URL 触发第一层放弃匹配。
6. 移除 emoji 和 Unicode 图形表情，但保留普通中英文、数字和业务标点。
7. 将连续的同类语气标点折叠为一个，例如 `！！！` 变为 `！`、`？？？` 变为 `？`。
8. 移除连续波浪线、星号等装饰性冗余符号，例如 `~~~`、`***`；正文中的乘号、Markdown 语义或不确定符号不做猜测性删除。
9. 将 ASCII 英文字母转换为小写。
10. 去除首尾空白，并将连续空白压缩为单个空格。
11. 去除句尾普通语气标点。
12. 再次去除首尾空白。

不删除有语义的句中标点，不删除否定词、数字和业务参数，不替换同义词，不调整词序。

```text
“你好！”              -> “你好”
“ Hello ”             -> “hello”
“你好！！！   ”        -> “你好”
“你好\n\n”             -> “你好”
“<b>你好</b>”         -> “你好”
“你好😊”              -> “你好”
“~~~你好***”          -> “你好”
“你好，推荐一家餐厅”   -> 保留完整内容，不匹配“你好”
“我不想退款”          -> 保留否定词
```

句尾标点、emoji、HTML 标签、URL 和装饰符号必须使用显式规则或结构化解析器处理，不能使用会吞掉正文字符的宽泛正则。

### 3.7 清洗安全边界

清洗过程需要同时返回 `normalized_query` 和清洗事件列表，例如：

```json
{
  "normalized_query": "你好",
  "cleaning_events": ["collapsed_punctuation", "removed_emoji"],
  "lossy_cleanup": false
}
```

以下清洗属于允许的展示噪声处理，可以继续执行整句哈希查询：

- 连续语气标点折叠。
- 多余空格和换行合并。
- 明确的 emoji 表情移除。
- 结构完整的 HTML 展示标签移除并保留正文。
- 位于文本边界的连续波浪线、星号等装饰符号移除。

以下情况可能携带业务信息，必须设置 `lossy_cleanup=true` 并跳过第一层，直接进入第二层：

- 输入包含合法 URL、短链、深链接或 URL 查询参数。
- HTML 标签包含链接、表单、脚本、样式或自定义属性。
- 星号、波浪线或特殊符号位于数字、订单号、金额、菜名等正文内部。
- 移除内容后文本为空，或清洗前后无法确认语义保持一致。
- 输入包含未闭合 HTML、混淆编码或无法可靠识别的 URL 片段。

“无效 URL”仅指独立出现、没有合法协议/域名且可确定为复制噪声的 URL 形态文本。无法确定时不得删除后继续命中，应直接放弃第一层分类。

### 3.8 哈希表构建与查询

应用启动时读取 YAML，完成校验后展开为只读映射：

```text
规范化文案 -> {intent, rule_version}
```

构建时间复杂度为 `O(N x L)`，查询时间复杂度为 `O(Q)`；`N` 为规则数量，`L` 为平均规则长度，`Q` 为请求长度。几百到几千条规则的内存和构建成本不会成为主要性能瓶颈。

哈希键必须是规范化后的完整文本。查询过程不得退化为遍历全部规则，也不得在未命中后尝试子串或近似匹配。

### 3.9 配置校验与降级

加载时必须检查：

- 意图是否存在于 `intent_templates.yaml` 的白名单。
- 是否存在空文案、非法字段或不支持的配置版本。
- 同一意图内是否出现规范化重复。
- 不同意图间是否出现规范化冲突。
- 规范化配置是否属于当前实现支持的固定版本。
- 清洗规则是否与版本声明一致，是否包含未注册的过滤器。

生产环境发现任一配置错误时，禁止加载部分规则。第一层整体进入不可用状态并记录高优先级错误，所有请求直接进入第二层。配置错误不能导致错误意图终结，也不能阻止应用继续提供模型路由能力。

### 3.10 第一层返回与审计

命中后返回的统一结果至少包含：

```text
intent: 配置对应意图
confidence: 1.0
source: local_exact_rule
rule_version: local-exact-v1
normalized_query: 规范化文本
cleaning_events: 本次触发的清洗事件
lossy_cleanup: false
is_composite: false
complexity_confidence: 1.0
```

`confidence=1.0` 和 `complexity_confidence=1.0` 表示确定性规则命中，不代表统计模型概率。只有满足单意图准入规则的文案才能进入本地表，因此本地命中固定返回 `is_composite=false`。

审计写入失败不得阻塞路由，但必须记录可定位错误。审计数据需要区分 `template_version` 和 `rule_version`，并记录 `cleaning_events`，以便模型模板、本地规则和清洗行为分别回放与回滚。

### 3.11 测试与验收

测试必须覆盖：

- 所有配置文案能够命中对应意图。
- 在短规则前后增加业务内容后不能误命中。
- 否定句、复合句和多意图表达不能误终结。
- 允许的大小写、全半角、空白和句尾标点变体能够命中。
- 连续标点、多余空格、换行、emoji、安全 HTML 标签和边界装饰符号能够按规则清洗后命中。
- 合法 URL、危险 HTML、正文内部特殊符号和不确定 URL 片段必须跳过第一层。
- 清洗后为空字符串的输入不能命中任何规则。
- 每种清洗操作都能产生对应 `cleaning_events`，有损清洗能够设置 `lossy_cleanup=true`。
- 规范化冲突、未知意图、重复文案和非法配置能够被发现。
- 配置整体不可用时请求能够进入第二层。
- 本地未命中后能够正常进入第二层双问题请求。
- 审计失败不影响最终分类。
- 数据文件不包含真实用户数据。

验收指标：

- 精准规则测试集准确率为 `100%`。
- 复杂意图误终结数为 `0`。
- 有损清洗后的本地终结数为 `0`。
- 规范化冲突数为 `0`。
- 本地规则查询不发起网络请求。
- 第一层终结率只作为观察指标，不以牺牲准确率换取超过 `50%`。
- 上线前先影子运行，确认误命中风险后再开启真实终结。

### 3.12 实施顺序

1. 生成并人工审查 `local_exact_intents.yaml`。
2. 增加配置加载与冲突校验测试。
3. 实现有限规范化、清洗事件审计和有损清洗短路。
4. 实现只读哈希表构建。
5. 将 `LocalRuleClassifier` 重构为整句查询分类器。
6. 增加路由集成测试和离线评估。
7. 影子运行并统计命中率、准确率、清洗分布和复杂意图泄漏率。
8. 验证通过后开启第一层真实终结。

## 4. 第二层请求契约

第二层使用一次 TypeSafe SDK 请求提交两个命名问题：

```python
result = client.system_one(
    model="decision-model-preview",
    state=build_decision_state(query),
    questions={
        "is_composite": template.to_complexity_question(),
        "intent": template.to_choice_question(),
    },
)
```

结果读取方式：

```python
complexity_answer = result.nouls["is_composite"]
intent_answer = result.choices["intent"]

is_composite_probability = float(complexity_answer.noul)
is_composite = is_composite_probability >= 0.5
intent = intent_answer.choice
```

`ChoiceAnswer` 和 `NoulAnswer` 都是 SDK 对象，必须读取对象属性，不能把答案对象当成字典下标访问。

### 4.1 `is_composite` 判定规则

判定为 `true` 的条件：

- 包含多个独立业务动作。
- 包含多个查询目标。
- 存在明确先后依赖。
- 一个动作的结果需要作为另一个动作的输入。

判定为 `false` 的条件：

- 只有一个主要任务。
- 礼貌性问候不算独立任务。
- “你好，帮我推荐一家川菜馆”仍然是单一餐厅推荐请求。

### 4.2 `intent` 判定规则

`intent` 必须属于 YAML 中定义的 12 类之一：

```text
greeting
chitchat
restaurant_recommendation
dish_recommendation
restaurant_info
review_query
order
coupon
refund_after_sale
complaint
faq
out_of_scope
```

礼貌性开场词不能覆盖真实业务任务。模型应优先识别“帮我推荐餐厅”“查询订单”“申请退款”等后续任务。

## 5. 第二层到第三层的关系

第二层只有在以下条件全部满足时才算成功：

1. `is_composite` 能被解析为布尔判断。
2. `intent` 属于 12 类白名单。
3. `intent` 的置信度达到配置阈值，当前为 `0.80`。
4. `intent` 候选最高分与次高分差值达到 `0.10`。
5. 复杂度判断和意图判断都具有合法置信度。

任一条件失败，编排器进入第三层，并记录稳定的 `fallback_reason`：

```text
low_confidence
low_complexity_confidence
ambiguous_scores
invalid_output
decision_model_error
```

第三层不是与第二层并发执行，也不是每次都调用。它只处理第二层无法安全路由的请求，并必须返回完整契约：

```json
{
  "is_composite": true,
  "complexity_confidence": 0.91,
  "intent": "restaurant_recommendation",
  "confidence": 0.86,
  "scores": {
    "restaurant_recommendation": 0.86,
    "review_query": 0.10
  }
}
```

如果第三层仍失败，最终结果为 `intent=out_of_scope`，并记录第三层失败原因，防止错误结果继续进入单意图或 DAG 流程。

## 6. 意图识别返回对象

项目内部统一使用 `IntentDecision`：

```python
IntentDecision(
    intent="restaurant_recommendation",
    confidence=0.91,
    scores={"restaurant_recommendation": 0.91},
    source="decision_model",
    fallback_reason=None,
    template_version="intent-v1",
    latency_ms=820,
    trace_id="trace-001",
    is_composite=True,
    complexity_confidence=0.94,
)
```

字段职责：

| 字段 | 作用 |
|---|---|
| `is_composite` | 决定进入单意图流程还是 DAG 流程 |
| `intent` | 表示主意图或复合请求的主要业务方向 |
| `confidence` | 主意图置信度 |
| `complexity_confidence` | 复合状态判断置信度 |
| `scores` | 主意图候选分数，用于分差判断和审计 |
| `source` | `local_exact_rule`、`decision_model`、`router_fallback` 或 `fallback` |
| `fallback_reason` | 记录为什么进入下一层 |
| `rule_version` | 第一层命中时记录规则版本，模型层结果为空 |
| `normalized_query` | 第一层命中时记录规范化文本，供审计定位 |

`IntentDecision` 不包含 `plan`。意图识别层只回答“请求是什么、是否复合、下一步走哪条路径”，不负责决定工具、参数和依赖关系。

## 7. 简单请求与复合请求

简单请求返回 `IntentDecision` 后直接进入单意图业务流程：

```json
{
  "is_composite": false,
  "intent": "order",
  "confidence": 0.91,
  "source": "decision_model"
}
```

复合请求在意图识别阶段仍然只返回 `IntentDecision`：

```json
{
  "is_composite": true,
  "intent": "restaurant_recommendation",
  "confidence": 0.88,
  "source": "decision_model"
}
```

路由器看到 `is_composite=true` 后，将原始用户请求和 `IntentDecision` 交给 DAG Planner。Planner 生成独立的 `DAGPlan`，执行器再返回 `DAGExecutionResult`：

```text
IntentDecision -> DAG Planner -> DAG Executor -> DAGExecutionResult
```

## 8. DAG Planner 重模型

### 8.1 职责边界

DAG Planner 使用独立重模型，只在 `is_composite=true` 时调用。它负责：

- 从原始请求中拆出多个可执行子任务。
- 将子任务映射到工具白名单中的后端能力。
- 生成符合工具 Schema 的结构化参数。
- 建立子任务之间的依赖关系。
- 标记可以并行执行的无依赖任务。

DAG Planner 不重新决定请求是否复合，也不覆盖意图层已经确认的主意图。第三层 `RouterFallbackAdapter` 与 DAG Planner 可以使用同一基础大模型服务，但必须使用不同提示词、输出 Schema、适配器和审计来源。

### 8.2 规划输入

```python
DAGPlanningRequest(
    query="先查询订单状态，再为这笔订单申请退款",
    primary_intent="refund_after_sale",
    trace_id="trace-001",
    allowed_tools=(...),
)
```

Planner 必须接收当前工具注册表及其参数 Schema，不能根据模型记忆虚构后端接口。

### 8.3 规划输出

```json
{
  "plan_id": "plan-001",
  "planner_model": "heavy-planner-model",
  "planner_version": "dag-planner-v1",
  "tasks": [
    {
      "task_id": "search_order",
      "intent": "order",
      "tool": "search_orders",
      "arguments": {"order_id": "示例订单标识"},
      "depends_on": []
    },
    {
      "task_id": "submit_refund",
      "intent": "refund_after_sale",
      "tool": "submit_refund_request",
      "arguments": {"order_id": "${search_order.order_id}"},
      "depends_on": ["search_order"],
      "requires_confirmation": true
    }
  ]
}
```

`DAGPlan` 是 Planner 的独立返回对象，不属于 `IntentDecision`。

### 8.4 执行前校验

重模型输出不能直接执行。计划校验器必须检查：

- 所有 `task_id` 唯一。
- 工具名称存在于服务端工具白名单。
- 参数符合对应工具的 JSON Schema。
- `depends_on` 只引用计划中存在的节点。
- 依赖图无环。
- 节点数量不超过配置上限，首版建议最多 8 个。
- 模型不能直接生成 URL、SQL、Shell 命令或任意代码作为工具。
- 写操作、退款、投诉提交等高风险动作必须插入用户确认节点。

校验失败时不得执行部分计划。系统记录 `plan_validation_error`，可以重新规划一次；再次失败则转入澄清或受控失败响应，不能直接把规划失败归为 `out_of_scope`。

## 9. LangGraph 状态变化

`QueryState` 新增：

```python
is_composite: NotRequired[bool]
complexity_confidence: NotRequired[float]
execution_mode: NotRequired[str]
dag_plan: NotRequired[dict]
dag_plan_id: NotRequired[str]
dag_planner_version: NotRequired[str]
dag_plan_valid: NotRequired[bool]
dag_planner_attempts: NotRequired[int]
dag_validation_errors: NotRequired[tuple[str, ...]]
dag_confirmed_task_ids: NotRequired[tuple[str, ...]]
dag_execution_result: NotRequired[dict]
dag_error: NotRequired[str]
```

路由节点写入：

- `execution_mode="single_intent"`：进入已有单意图流程。
- `execution_mode="dag"`：标记为复合任务并路由到 `dag_planner_node`。

`dag_planner_node` 在计划通过校验后写入：

- `dag_plan`：经过校验的普通字典，便于 LangGraph checkpoint 序列化。
- `dag_plan_id`：用于规划、执行和审计关联。
- `dag_planner_version`：用于回放和版本回滚。

`dag_executor_node` 只能读取已通过校验的 `dag_plan`，并将最终结果写入 `dag_execution_result`。意图路由节点不得创建或写入计划内容。

## 10. DAG 与后端工具调用

DAG 可以看作“有依赖关系的后端工具调用图”，但节点不一定都是接口调用。当前白名单已接入热门菜品、按口味查询菜品、订单查询和平台规则检索；退款和投诉仅提供 Schema 与确认边界，未绑定真实写接口。后续接入餐厅、评价和优惠券工具时，必须先补充注册表 Schema、Validator 测试和 Planner 评测样例。

有依赖的节点串行执行，没有依赖的节点可以并行执行。DAG Planner 决定节点和依赖，计划校验器建立执行边界，DAG Executor 负责实际调用工具并记录每个节点状态。

## 11. 实验依据

复合请求实验使用 120 条数据：简单请求 60 条，复合请求 60 条。

| 指标 | 一次请求返回两个问题 | 两个并发隔离请求 |
|---|---:|---:|
| 复杂度准确率 | 83.33% | 83.33% |
| 主意图准确率 | 55.00% | 55.00% |
| 联合准确率 | 47.50% | 47.50% |
| 平均耗时 | 825.77 ms | 1873.38 ms |
| P95 | 1521 ms | 3355 ms |
| 平均 API 调用次数 | 1 | 2 |

实验只证明第二层请求组织方式的选择：一次多问题请求没有降低准确率，但减少了延迟和成本。它没有验证 DAG Planner 的拆解质量。第三层分类兜底和 DAG 规划都不属于这组并发对照实验的变量，后续必须为 Planner 单独建立任务完整率、依赖正确率、工具选择准确率和计划可执行率评测。

## 12. 文件职责与实现边界

| 文件 | 职责 |
|---|---|
| `config/local_exact_intents.yaml` | 保存第一层人工审核整句和规范化版本 |
| `intent/models.py` | 定义 `ModelDecision` 和不含执行计划的 `IntentDecision` |
| `intent/local_text_cleaner.py` | 执行有限清洗、记录清洗事件并标记有损输入 |
| `intent/local_exact_template_loader.py` | 校验本地规则配置、版本和规范化冲突 |
| `intent/local_rules.py` | 执行有限规范化和只读哈希表整句查询 |
| `intent/decision_model_adapter.py` | 一次读取 `is_composite + intent` |
| `intent/router_fallback_adapter.py` | 第三层返回完整 JSON 契约 |
| `intent/orchestrator.py` | 控制第二层接受或第三层回退 |
| `node/base_node/intentRouterNode.py` | 将结果写入 LangGraph 状态 |
| `states/QueryState.py` | 保存复杂度和 DAG 执行信息 |
| `config/intent_templates.yaml` | 保存意图定义和模型提示词 |
| `tests/compare_compound_intent_requests.py` | 验证一次多问题请求与并发请求 |
| `dag/models.py` | 定义 `DAGPlanningRequest`、`DAGPlan`、`DAGTask` 和执行结果 |
| `dag/planner.py` | 调用独立重模型生成结构化计划，并接收一次校验反馈 |
| `dag/validator.py` | 校验工具、参数、依赖、环、危险内容和确认约束 |
| `dag/executor.py` | 按依赖顺序串行或并行调用后端工具 |
| `node/base_node/dagPlannerNode.py` | 接收复合路由结果、重试一次并写入已校验计划 |
| `node/base_node/dagExecutorNode.py` | 执行 DAG 并提供确认、澄清和失败出口 |
| `tests/evaluate_local_exact_shadow.py` | 统计第一层影子命中、误终结、清洗事件和延迟 |
| `tests/evaluate_dag_planning.py` | 统计 Planner 的任务、工具、依赖、Schema、重试和延迟指标 |

当前 `IntentDecision` 不包含 `plan`；`DAGPlan`、校验结果和执行结果均位于独立 `dag` 模块。复合请求由 `intentRouterNode` 路由到 `dag_planner_node`，有效计划才进入 `dag_executor_node`；规划两次失败、等待确认和执行失败均走受控节点，不能错误归类为 `out_of_scope`。
