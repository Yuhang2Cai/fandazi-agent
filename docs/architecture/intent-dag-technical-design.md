# 意图识别与 DAG 执行架构技术文档

## 1. 文档目的

本文定义大众点评类美食 APP 的最终意图识别结果契约，以及复合请求进入 DAG 任务编排的技术边界。

本文解决三个问题：

1. 第二层如何在一次模型请求中同时判断复杂度和主意图。
2. 第二层何时结束主流程，何时触发第三层兜底。
3. 简单请求和复合请求分别返回什么，后续节点如何消费结果。

## 2. 最终架构

```text
用户输入
   |
   v
第一层：LocalRuleClassifier
   |-- 纯问候/自我介绍 -> greeting，直接结束
   `-- 未命中 -> 第二层
        |
        v
第二层：DecisionModelAdapter
        一次 system_one 请求
        |-- noul: is_composite
        `-- choice: intent
             |
             |-- 结果完整且通过策略
             |      |-- false -> 单意图业务流程
             |      `-- true  -> DAG Planner
             |
             `-- 结果异常/低置信度/候选冲突 -> 第三层
                    |
                    v
第三层：RouterFallbackAdapter
        重新返回 is_composite + intent
             |-- 合法 -> 单意图流程或 DAG Planner
             `-- 失败 -> out_of_scope
```

第二层是正常主路径，第三层是可靠性兜底。DAG 不是第三层；DAG 是在复合状态已经确认后，对多个后端任务进行拆解和执行的后续阶段。

## 3. 第二层请求契约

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

### 3.1 `is_composite` 判定规则

判定为 `true` 的条件：

- 包含多个独立业务动作。
- 包含多个查询目标。
- 存在明确先后依赖。
- 一个动作的结果需要作为另一个动作的输入。

判定为 `false` 的条件：

- 只有一个主要任务。
- 礼貌性问候不算独立任务。
- “你好，帮我推荐一家川菜馆”仍然是单一餐厅推荐请求。

### 3.2 `intent` 判定规则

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

## 4. 第二层到第三层的关系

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

## 5. 统一返回对象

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
    plan=None,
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
| `source` | `local_rule`、`decision_model`、`router_fallback` 或 `fallback` |
| `fallback_reason` | 记录为什么进入下一层 |
| `plan` | 可选 DAG 计划；意图识别阶段可以为空 |

## 6. 简单请求与复合请求

简单请求不创建 DAG 计划：

```json
{
  "is_composite": false,
  "intent": "order",
  "confidence": 0.91,
  "source": "decision_model",
  "plan": null
}
```

复合请求使用同一个外层结果，但增加 DAG 计划：

```json
{
  "is_composite": true,
  "intent": "restaurant_recommendation",
  "confidence": 0.88,
  "source": "decision_model",
  "plan": {
    "plan_id": "plan-001",
    "tasks": [
      {
        "task_id": "search_restaurants",
        "intent": "restaurant_recommendation",
        "tool": "restaurant_search_api",
        "depends_on": [],
        "status": "pending"
      },
      {
        "task_id": "query_reviews",
        "intent": "review_query",
        "tool": "restaurant_review_api",
        "depends_on": ["search_restaurants"],
        "status": "pending"
      },
      {
        "task_id": "query_coupon",
        "intent": "coupon",
        "tool": "coupon_api",
        "depends_on": ["search_restaurants"],
        "status": "pending"
      }
    ]
  }
}
```

意图识别返回的是“如何路由”，DAG 执行器返回的是“任务执行结果”：

```text
IntentDecision -> DAG Planner -> DAG Executor -> DAGExecutionResult
```

## 7. LangGraph 状态变化

`QueryState` 新增：

```python
is_composite: NotRequired[bool]
complexity_confidence: NotRequired[float]
execution_mode: NotRequired[str]
dag_plan: NotRequired[dict]
```

路由节点写入：

- `execution_mode="single_intent"`：进入已有单意图流程。
- `execution_mode="dag"`：标记为复合任务，后续由 DAG Planner/Executor 消费。
- `dag_plan`：存在已生成计划时写入普通字典，便于 LangGraph checkpoint 序列化。

当前旧业务子图仍作为兼容入口；复合请求已经通过状态字段标记为 DAG 模式，后续 DAG 执行器应优先读取 `execution_mode` 和 `dag_plan`。

## 8. DAG 与后端工具调用

DAG 可以看作“有依赖关系的后端工具调用图”，但节点不一定都是接口调用：

- 查询餐厅接口节点。
- 查询评价接口节点。
- 查询优惠券接口节点。
- 本地排序/筛选节点。
- 条件判断节点。
- 结果汇总节点。
- 最终自然语言生成节点。

有依赖的节点串行执行，没有依赖的节点可以并行执行。DAG Planner 决定节点和依赖，DAG Executor 负责实际调用工具并记录每个节点状态。

## 9. 实验依据

复合请求实验使用 120 条数据：简单请求 60 条，复合请求 60 条。

| 指标 | 一次请求返回两个问题 | 两个并发隔离请求 |
|---|---:|---:|
| 复杂度准确率 | 83.33% | 83.33% |
| 主意图准确率 | 55.00% | 55.00% |
| 联合准确率 | 47.50% | 47.50% |
| 平均耗时 | 825.77 ms | 1873.38 ms |
| P95 | 1521 ms | 3355 ms |
| 平均 API 调用次数 | 1 | 2 |

实验只证明第二层请求组织方式的选择：一次多问题请求没有降低准确率，但减少了延迟和成本。第三层的价值来自失败兜底，不属于这组并发对照实验的变量。

## 10. 文件职责与实现边界

| 文件 | 职责 |
|---|---|
| `intent/models.py` | 定义 `ModelDecision`、`IntentDecision`、`DAGPlan` 和 `DAGTask` |
| `intent/decision_model_adapter.py` | 一次读取 `is_composite + intent` |
| `intent/router_fallback_adapter.py` | 第三层返回完整 JSON 契约 |
| `intent/orchestrator.py` | 控制第二层接受或第三层回退 |
| `node/base_node/intentRouterNode.py` | 将结果写入 LangGraph 状态 |
| `states/QueryState.py` | 保存复杂度和 DAG 执行信息 |
| `config/intent_templates.yaml` | 保存意图定义和模型提示词 |
| `tests/compare_compound_intent_requests.py` | 验证一次多问题请求与并发请求 |

本次改造完成统一结果契约、第二层双问题请求、第三层完整字段校验和 LangGraph 状态传递。DAG 计划对象已经可以被返回和序列化，但具体 Planner、Executor 以及餐厅搜索、评价、优惠券等后端工具节点仍应在业务接口明确后独立实现。
