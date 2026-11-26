# 大众点评美食场景意图识别架构设计

## 1. 背景与目标

当前项目同时存在 `decisionNode.py` 决策模型路由和原 `routerNode.py` 重型路由。实验表明，决策模型在问候、闲聊等边界输入上容易误判，而原路由在粗粒度分类上较稳定。本设计借鉴 `intelligent_customer` 的编排、模板版本和决策审计思想，使用项目现有的 `decision-model-preview`，为大众点评类美食 APP 提供可追踪的细粒度意图识别。

首版目标：

- 支持 12 个细粒度意图：`greeting`、`chitchat`、`restaurant_recommendation`、`dish_recommendation`、`restaurant_info`、`review_query`、`order`、`coupon`、`refund_after_sale`、`complaint`、`faq`、`out_of_scope`。
- 保留现有 LangGraph 业务流程和 `decisionNode.py` 文件，不直接重写原实现。
- 采用三层顺序：本地高精度规则、`decision-model-preview`、原 `routerNode`。
- 所有决策和兜底过程写入独立 MySQL 数据库 `dianping_intent`。
- 使用 YAML 管理意图定义和提示词模板，并通过版本号支持实验对比和回滚。

## 2. 核心架构

```text
用户输入
   |
   v
IntentDecisionOrchestrator
   |
   +-- LocalRuleAdapter
   |      `-- 命中高精度问候/自我介绍 -> greeting
   |
   +-- DecisionModelAdapter
   |      `-- 可信 -> 返回 12 类细粒度意图
   |
   +-- RouterFallbackAdapter
   |      `-- 原重型模型 + 12 类提示词 -> 细粒度兜底
   |
   `-- 无法明确判断 -> out_of_scope
          |
          v
   LangGraph 后续节点
          |
          v
   MySQL intent_decision_audit
```

上层调用方只依赖 `IntentDecisionOrchestrator.decide(query)`，不感知内部经过了几层判断。统一返回对象包含：

```python
IntentDecision(
    intent="restaurant_recommendation",
    confidence=0.91,
    scores={...},
    source="decision_model",
    fallback_reason=None,
    template_version="intent-v1",
    latency_ms=420,
)
```

## 3. 三层决策策略

### 3.1 第一层：本地高精度规则

本地规则只处理确定性很高的简单输入，首版范围为纯问候和纯自我介绍，例如“你好”“你是谁”“介绍一下你自己”。规则必须同时确认没有明显业务请求，避免把“你好，帮我找附近火锅店”拦截成 `greeting`。

本地规则不负责覆盖全部业务意图，也不使用宽泛关键词直接判断订单、优惠券或退款。这样可以降低子串匹配和语义否定造成的误判。

### 3.2 第二层：决策模型

模型使用 YAML 中的意图定义、正反例、混淆边界和输出约束。模型返回必须包含合法意图、置信度和候选分数。

以下情况视为模型结果不可信并进入第三层：

- 请求异常或超时；
- 返回内容无法解析；
- 返回未知意图或缺少必需字段；
- 最高置信度低于 `0.70`；
- 最高分与第二高分差值小于 `0.10`。

阈值由配置提供，审计记录保留实际阈值和模板版本，便于后续校准。

### 3.3 第三层：原重型模型的细粒度兜底

第三层不再沿用旧 `routerNode` 的 `0/1/2` 输出契约。原因是旧契约只能区分闲聊、业务和问候，无法覆盖新增的细粒度意图。

新架构通过 `RouterFallbackAdapter` 复用原重型模型的调用能力和稳定性，但为它提供独立的 12 类细粒度提示词，要求返回与第二层一致的意图名、置信度和候选分数。它是一个新的适配器和提示词契约，不修改当前 `decisionNode.py`，也不要求现有主图立即迁移到旧 `routerNode` 的新返回格式。

第三层结果只有在满足以下条件时才接受：

- 意图属于 12 类白名单；
- 输出格式完整且可解析；
- 置信度达到第三层自己的最低阈值；
- 不存在无法解决的候选分数冲突。

第三层仍然失败时，最终返回 `out_of_scope`。失败包括请求异常、返回值非法、置信度不足、候选冲突或模型无法将输入归入明确意图。

## 4. YAML 模板

模板文件位于 `config/intent_templates.yaml`，随 Git 版本管理。模板包括：

- 模板版本；
- 意图名称和中文说明；
- 正例与反例；
- 混淆意图边界；
- 问候与业务请求的优先级规则；
- JSON 输出格式要求。

YAML 只保存模型配置，不保存用户输入和运行时决策。每次决策记录 `template_version`，支持离线比较不同模板的准确率、耗时和高置信度错误。

## 5. MySQL 审计

复用手机 Agent 的本机 `mysql-server` 实例和 `DB_URL`、`DB_USERNAME`、`DB_PASSWORD` 配置方式，但新建独立数据库 `dianping_intent`，不写入现有 `fandazi_ai`。

首版使用核心表 `intent_decision_audit`，保存：

- `id`、`trace_id`、`query`；
- `final_intent`、`confidence`、`scores_json`；
- `source`、`fallback_reason`；
- `template_version`、阈值配置和总耗时；
- `error_message`、`created_at`。

审计写入失败不能阻塞意图路由；失败应记录本地日志，并在返回结果中保留可观测的审计错误标记。

## 6. 测试与评估

- 单元测试：YAML 解析、规则边界、模型结果校验、阈值判断、三层回退顺序和粗粒度映射。
- 集成测试：使用 mock 模型、mock 原路由和测试 MySQL 验证完整编排。
- 评测测试：沿用现有 100 条均衡数据，统计准确率、平均耗时、模型调用率、各层命中率、回退率和高置信度错误数。
- 回归要求：纯问候、纯闲聊不应被误送入业务流程；包含明确业务请求的问候句必须继续进入业务识别。

## 7. 最终文件清单

### 7.1 新增文件

```text
config/
  intent_templates.yaml

intent/
  __init__.py
  models.py
  template_loader.py
  local_rules.py
  policy.py
  decision_model_adapter.py
  router_fallback_adapter.py
  orchestrator.py

persistence/
  __init__.py
  mysql_connection.py
  mysql_audit_repository.py

database/
  schema/
    001_create_dianping_intent.sql

node/
  base_node/
    intentRouterNode.py

tests/
  test_intent_template_loader.py
  test_intent_local_rules.py
  test_intent_policy.py
  test_intent_orchestrator.py
  test_mysql_audit_repository.py
  evaluate_intent_architecture.py

requirements.txt
```

各文件职责如下：

- `config/intent_templates.yaml`：12 类意图定义、示例、混淆边界、两种模型提示词和模板版本。
- `intent/models.py`：`IntentDecision`、模型原始结果和审计事件等数据结构。
- `intent/template_loader.py`：读取并校验 YAML，向两个模型适配器提供同一版本的意图定义。
- `intent/local_rules.py`：第一层高精度问候和自我介绍规则。
- `intent/policy.py`：输出合法性检查、置信度阈值、候选分差和回退条件。
- `intent/decision_model_adapter.py`：第二层 `decision-model-preview` 调用及结果归一化。
- `intent/router_fallback_adapter.py`：第三层原重型模型调用，使用独立的 12 类细粒度提示词契约。
- `intent/orchestrator.py`：唯一对外决策接口，编排三层识别、兜底、耗时统计和审计。
- `persistence/mysql_connection.py`：加载 `DB_URL`、`DB_USERNAME`、`DB_PASSWORD`，将手机 Agent 使用的 JDBC URL 规范化为 SQLAlchemy MySQL URL，并管理连接池。
- `persistence/mysql_audit_repository.py`：写入 `intent_decision_audit`；数据库异常只记录日志，不阻塞路由。
- `database/schema/001_create_dianping_intent.sql`：创建独立数据库和审计表，不修改 `fandazi_ai`。
- `node/base_node/intentRouterNode.py`：把 `IntentDecision` 转换为 LangGraph 的 `Command` 和状态更新。
- `tests/test_intent_*.py`：覆盖模板、规则、策略、编排顺序和异常回退。
- `tests/test_mysql_audit_repository.py`：覆盖审计序列化与数据库写入行为。
- `tests/evaluate_intent_architecture.py`：使用现有 100 条均衡数据统计准确率、耗时、各层命中率、回退率和高置信度错误。
- `requirements.txt`：声明 `PyYAML`、`SQLAlchemy`、`PyMySQL` 以及项目现有运行依赖。

### 7.2 修改文件

```text
graph/main_graph.py
states/QueryState.py
utils/envUtils.py
.gitignore
README.md
```

- `graph/main_graph.py`：将入口路由切换到 `intentRouterNode.router_node`，后续业务子图保持不变。
- `states/QueryState.py`：保留兼容字段并增加细粒度意图、置信度、决策来源、模板版本和 trace id。
- `utils/envUtils.py`：增加数据库和意图模板配置读取，不在源码中保存密码。
- `.gitignore`：忽略本地密钥、测试输出和运行时审计文件，不忽略 YAML 模板和建库脚本。
- `README.md`：补充 MySQL 初始化、环境变量、启动方式和评测命令。

### 7.3 保持不动的文件

```text
node/base_node/decisionNode.py
node/base_node/routerNode.py
node/prompts/router_prompt.py
tests/compare_intent_routing.py
tests/ablation_intent_routing.py
tests/ablation_score_analysis.py
tests/decision_original_prompt_experiment.py
tests/decision_prompt_v2_experiment.py
```

旧节点和已有实验文件作为基线保留。新架构通过独立适配器复用模型能力，不直接修改这些文件，保证历史实验仍可复现。

## 8. 非目标

- 首版不增加模板管理后台。
- 首版不把模板存入 MySQL。
- 首版不改动现有业务子图和具体订单、菜单、RAG 节点。
- 首版不把旧 `0/1/2` 粗粒度结果强行映射成未经证实的细粒度意图；第三层使用独立的 12 类细粒度兜底契约。
