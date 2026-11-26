# 意图识别实验总记录

> 本文是项目所有意图识别实验的统一记录。每个实验都说明实验目的、测试内容和结论；数值结果只引用实际运行产生的报告或终端结果。后续新增实验必须继续追加到本文，不另建零散记录。

## 1. 实验总览

项目目标是为大众点评类美食 APP 选择稳定、可解释、可审计的 12 类意图识别方案：

```text
用户输入
  -> 本地高精度规则
  -> decision-model-preview
  -> 原重型模型细粒度兜底
  -> out_of_scope
```

当前生产选择：

- 意图集合：12 类细粒度意图。
- 本地规则：只拦截纯问候和自我介绍；带业务请求的“你好/您好/嗨”等礼貌开场不能拦截。
- 决策模型：使用带大众点评美食场景背景的 `state`。
- 当前阈值：置信度 `0.80`，候选分差 `0.10`。
- few-shot：实验过，但当前生产 `state` 不包含 few-shot。
- 低置信度或输出异常：进入第三层重型模型；第三层仍失败时返回 `out_of_scope`。

## 2. 实验数据与可复现性

主要数据和脚本位于：

| 用途 | 文件 |
|---|---|
| 100 条均衡细粒度评测 | `tests/evaluate_intent_architecture.py` |
| decisionNode 与 routerNode 对比 | `tests/compare_intent_routing.py` |
| 三种规则/模型消融 | `tests/ablation_intent_routing.py` |
| score 与正确性分析 | `tests/ablation_score_analysis.py` |
| 原提示词对照 | `tests/decision_original_prompt_experiment.py` |
| 提示词 v2 对照 | `tests/decision_prompt_v2_experiment.py` |
| 置信度阈值对比 | `tests/compare_confidence_thresholds.py` |
| 一次多问题请求与并发隔离请求对比 | `tests/compare_compound_intent_requests.py` |

标准 Python 解释器为：

```text
C:/Users/caid0/anaconda3/envs/pinnT/python.exe
```

测试结果 JSON 默认写入 `tests/results/`。结果文件属于运行产物，不应提交密钥、密码或完整敏感请求。

## 3. 实验记录

### EXP-001：原始 `decisionNode` 与 `routeNode` 意图识别对比

**目的**

比较原决策模型方案和原重型路由方案在同一批意图样本上的准确率与耗时，确定后续重构的基线。

**测试内容**

- 使用 `tests/compare_intent_routing.py`。
- 两个方案分别调用远程模型。
- 比较总体准确率、总耗时、平均单条耗时和错误样本。
- 测试集包含问候、闲聊、餐厅/菜品业务、订单、退款、优惠等场景。

**结论**

原决策模型在问候、闲聊和边界输入上出现了明显误判；日志中还暴露出 `ChoiceAnswer` 对象被当作字典下标访问，产生 `ChoiceAnswer object is not subscriptable`。原重型路由作为兜底更稳定，但调用成本和耗时更高。该结论促成了统一 `ModelDecision` 契约和三层路由架构。

**实测结果（2026-09-29，100 条，单次运行）**

| 方案 | 正确数 | 准确率 | 总耗时 | 平均单条耗时 | 异常数 |
|---|---:|---:|---:|---:|---:|
| `decisionNode` | 67/100 | 67.00% | 34.758 s | 0.348 s | 0 |
| `routerNode` | 98/100 | 98.00% | 180.303 s | 1.803 s | 0 |

该批次中，`decisionNode` 比 `routerNode` 快约 5.18 倍，但准确率低 31 个百分点。结果说明“更快”不能直接等同于“更适合生产”。

**复现**

```text
C:/Users/caid0/anaconda3/envs/pinnT/python.exe tests/compare_intent_routing.py
```

### EXP-002：决策模型三种消融方案

**目的**

确认本地规则是否应该拦截请求，以及“全部交给模型”“只拦截问候”“拦截问候和明确闲聊”三种策略的准确率、耗时和模型调用量差异。

**测试内容**

对比三种方案：

1. `pure_model`：所有输入直接调用决策模型。
2. `current`：只拦截纯问候/自我介绍，其余请求调用模型。
3. `optimized`：拦截纯问候和明确闲聊，疑似业务请求调用模型。

**结论**

本地规则适合处理确定性很高的纯问候，但不适合用宽泛关键词覆盖业务意图。明确业务请求必须继续交给模型；“你好，帮我推荐一家店”这类句子不能被问候规则截断。优化方案的价值主要是减少不必要的模型调用和延迟，不能把本地规则扩展成完整业务分类器。

**实测结果（2026-09-29，100 条，单次运行）**

| 方案 | 准确率 | 总耗时 | 平均单条耗时 | 模型调用次数 |
|---|---:|---:|---:|---:|
| 纯模型 | 47.00% | 48.991 s | 0.490 s | 100 |
| 当前方案 | 67.00% | 37.443 s | 0.374 s | 79 |
| 优化方案 | 78.00% | 14.397 s | 0.144 s | 32 |

按期望路由统计：优化方案的 `ChatNode` 为 `33/34`，`sub_graph` 为 `25/33`，`FixedResponseNode` 为 `20/33`。纯模型分别为 `21/34`、`26/33`、`0/33`；当前方案分别为 `21/34`、`26/33`、`20/33`。

**复现**

```text
C:/Users/caid0/anaconda3/envs/pinnT/python.exe tests/ablation_intent_routing.py
```

### EXP-003：模型 `score/confidence` 与分类正确性关系

**目的**

验证决策模型输出的 `confidence` 和 `probabilities` 是否能作为“接受第二层结果或进入第三层兜底”的依据。

**测试内容**

- 使用 `tests/ablation_score_analysis.py`。
- 记录每条样本的预测意图、真实意图、confidence、候选分数、是否正确和所属分桶。
- 观察高置信度错误、低置信度正确以及分数差距较小的样本。

**结论**

score 对结果有参考价值，但不是正确率概率，不能单独解释为“模型有百分之多少的把握”。错误样本可能出现较高 confidence，尤其发生在 `greeting/chitchat`、业务边界和 `out_of_scope`。因此最终策略同时使用置信度阈值、最高分与次高分的差值、合法输出校验和第三层兜底，并继续统计高置信度错误。

**实测结果（2026-09-29，100 条，单次运行）**

| 方案 | 准确率 | 模型调用 | 正确样本 score 均值 | 错误样本 score 均值 | 高分错误数（`>=0.70`） |
|---|---:|---:|---:|---:|---:|
| 纯模型 | 49.00% | 100 | 0.7757 | 0.7084 | 35 |
| 当前方案 | 68.00% | 79 | 0.7833 | 0.6945 | 21 |
| 优化方案 | 84.00% | 32 | 0.8616 | 0.3200 | 0 |

纯模型 score 分桶准确率为：`<0.50` 47.37%、`0.50-0.59` 42.86%、`0.60-0.69` 77.78%、`0.70-0.79` 10.00%、`0.80-0.89` 8.70%、`0.90-1.00` 84.38%。当前方案对应为 53.33%、50.00%、100.00%、20.00%、12.50%、90.00%；优化方案对应为 75.00%、100.00%、100.00%、100.00%、100.00%、100.00%。

这批数据中高分错误集中在纯模型和当前方案的问候/闲聊误判，例如模型把“你是谁”“给我讲个笑话”等问题判为业务路由；优化方案通过本地规则绕开了这些错误。

**复现**

```text
C:/Users/caid0/anaconda3/envs/pinnT/python.exe tests/ablation_score_analysis.py
```

### EXP-004：100 条均衡数据与三层架构评测

**目的**

建立可重复的 12 类细粒度评测，观察准确率、耗时、各层命中率和高置信度错误。

**测试内容**

- 12 类意图，业务与非业务样本均覆盖。
- 统计总体准确率、每类 precision/recall、混淆矩阵、平均耗时、P95、本地命中率、第二层接受率、第三层调用率、`out_of_scope` 率和高置信度错误。
- 结果文件：`tests/results/intent_architecture_results.json`。

**已保存结果**

当前结果文件记录的 100 条评测核心指标为：

| 指标 | 结果 |
|---|---:|
| 准确率 | 91.00% |
| 平均耗时 | 1722.42 ms |
| P95 | 3729 ms |
| 本地规则命中率 | 8.00% |
| 第二层接受率 | 53.26% |
| 第三层调用率 | 43.00% |
| `out_of_scope` 率 | 4.00% |
| 高置信度错误 | 1 条 |

**结论**

三层架构可以把高确定性问候快速处理，并用第三层覆盖低置信度、候选冲突或模型输出异常的样本。第三层调用率不是越低越好，应该与准确率、延迟和成本一起评估。

**复现**

```text
C:/Users/caid0/anaconda3/envs/pinnT/python.exe tests/evaluate_intent_architecture.py
```

### EXP-005：原 routerNode 提示词迁移到决策模型

**目的**

保持模型、数据和接口不变，只把原 `routerNode` 的提示词规则和示例迁移到决策模型，验证准确率差异是否主要来自提示词，而不是模型或调用方式。

**测试内容**

- 使用 `tests/decision_original_prompt_experiment.py`。
- 不增加本地规则，不做置信度后处理。
- 与当前决策模型提示词进行对照。

**结论**

提示词差异确实会显著影响分类结果，尤其是闲聊、问候、业务前置礼貌语和 `out_of_scope` 边界。这个实验说明不能只比较模型名称；必须固定提示词、`state`、输出契约和测试数据后再比较模型效果。

**实测结果（2026-09-29，100 条，单次运行）**

| 方案 | 准确率 | 总耗时 | 平均单条耗时 |
|---|---:|---:|---:|
| 原 routerNode 提示词迁移到决策模型 | 48.00% | 56.724 s | 0.567 s |

按路由统计：`ChatNode` 为 `17/34`，`sub_graph` 为 `31/33`，`FixedResponseNode` 为 `0/33`。这说明只迁移原提示词、但不加入当前的本地规则和后处理，无法解决问候路由问题。

### EXP-006：决策模型提示词 v2

**目的**

在不修改当前 `decisionNode.py` 的前提下，测试更明确的场景说明、意图边界和输出规则是否能改善分类。

**测试内容**

- 使用 `tests/decision_prompt_v2_experiment.py`。
- 保持模型、接口和 100 条数据不变。
- 只改变提示词内容。

**结论**

提示词需要明确“礼貌性问候不算独立意图”“优先识别后面的真实业务请求”“普通闲聊不等于 greeting”“平台外请求归入 `out_of_scope`”。仅增加意图名称而不提供边界约束，无法稳定解决复杂句和相邻意图混淆。

**实测结果（2026-09-29，100 条，单次运行）**

| 方案 | 准确率 | 总耗时 | 平均单条耗时 |
|---|---:|---:|---:|
| 决策模型提示词 v2 | 47.00% | 52.729 s | 0.527 s |

按路由统计：`ChatNode` 为 `17/34`，`sub_graph` 为 `30/33`，`FixedResponseNode` 为 `0/33`。本批次 v2 没有优于原提示词迁移版本，说明提示词优化必须和本地规则、背景 `state` 及边界样本一起验证。

### EXP-007：置信度阈值 `0.70/0.80/0.85` 基线对比

**目的**

观察阈值变化对准确率、耗时、第二层接受率和第三层调用率的影响。

**控制变量**

- 100 条测试数据。
- 相同三层架构和模板版本 `intent-v1`。
- 只改变第二层置信度阈值。

**已保存结果**

结果文件：`tests/results/confidence_threshold_comparison.json`。

| 阈值 | 准确率 | 平均耗时 | P95 | 第二层接受率 | 第三层调用率 | `out_of_scope` |
|---:|---:|---:|---:|---:|---:|---:|
| 0.70 | 91% | 1707.90 ms | 3861 ms | 53.26% | 43% | 4% |
| 0.80 | 93% | 2061.93 ms | 4075 ms | 32.61% | 62% | 13% |
| 0.85 | 99% | 1986.03 ms | 4503 ms | 29.35% | 65% | 8% |

**结论**

提高阈值会让更多样本进入第三层，通常能减少第二层误判并提高准确率，但会增加兜底调用和尾延迟。`0.85` 在这批数据上准确率最高；最终生产阈值仍结合后续 `state` 实验和成本考虑确定为 `0.80`。

### EXP-008：加入大众点评业务背景 `state`

**目的**

验证给决策模型补充应用背景、12 类意图范围和礼貌开场优先级规则，是否能减少闲聊和业务边界误判。

**测试内容**

- 使用背景化 `state` 替代直接把用户问题作为 `state`。
- 强调：这是大众点评美食 APP；礼貌开场不算 greeting；必须识别后面的真实任务。
- 继续比较 `0.70/0.80/0.85` 三组阈值。

**已保存结果**

结果文件：`tests/results/confidence_threshold_comparison_after_state.json`。

| 阈值 | 准确率 | 平均耗时 | P95 | 第二层接受率 | 第三层调用率 | `out_of_scope` |
|---:|---:|---:|---:|---:|---:|---:|
| 0.70 | 91% | 1646.80 ms | 4006 ms | 56.52% | 40% | 2% |
| 0.80 | 98% | 1905.07 ms | 3602 ms | 41.30% | 54% | 8% |
| 0.85 | 99% | 2040.56 ms | 4111 ms | 38.04% | 57% | 8% |

**结论**

背景 `state` 明显改善了 `0.80` 阈值下的准确率，并降低了第三层调用率和 P95，相比只传原始问题更适合作为生产方案。它不能代替边界样本和第三层兜底，但能让模型理解“问候词只是礼貌开场”的业务优先级。

### EXP-009：加入 few-shot `state`

**目的**

验证在背景 `state` 中加入少量分类示例，是否进一步改善 12 类意图识别。

**测试内容**

- 在 EXP-008 的背景中增加 few-shot 示例。
- 继续测试 `0.70/0.80/0.85`。
- 结果文件：`tests/results/confidence_threshold_comparison_after_fewshot.json`。

**已保存结果**

| 阈值 | 准确率 | 平均耗时 | P95 | 第二层接受率 | 第三层调用率 | `out_of_scope` |
|---:|---:|---:|---:|---:|---:|---:|
| 0.70 | 87% | 2447.95 ms | 5796 ms | 25.00% | 69% | 12% |
| 0.80 | 99% | 1655.35 ms | 2555 ms | 8.70% | 84% | 8% |
| 0.85 | 100% | 1811.21 ms | 3079 ms | 6.52% | 86% | 8% |

**结论**

few-shot 在本次数据上提高了高阈值下的准确率，但同时显著降低第二层接受率、提高第三层调用率，且 `0.70` 结果反而下降。说明 few-shot 示例可能改变模型分数分布，不能只看准确率决定是否上线。经过方案选择，当前生产 `state` 保留背景和规则，不默认加入 few-shot；few-shot 作为可复现实验分支保留。

### EXP-010：一次请求返回两个命名问题 vs 两个并发隔离请求

**目的**

比较一次 Typesafe SDK 请求同时判断“简单/复杂”和“主意图”，与两个并发请求分别判断这两个问题的准确率、耗时、调用次数和成本。

**测试内容**

- 使用 `tests/compare_compound_intent_requests.py`。
- 共 120 条：简单请求 60 条、复杂请求 60 条。
- 一次请求使用命名问题 `is_composite` 和 `intent`。
- 并发方案使用两个隔离的 `system_one()` 请求。
- 两种方案使用相同模型、相同背景 `state`、相同数据和相同提示词。

**已保存结果**

结果文件：`tests/results/compound_intent_request_comparison.json`。

| 指标 | 一次请求返回两个问题 | 两个并发隔离请求 |
|---|---:|---:|
| 复杂度准确率 | 83.33% | 83.33% |
| 简单请求准确率 | 98.33% | 98.33% |
| 复杂请求准确率 | 68.33% | 68.33% |
| 主意图准确率 | 55.00% | 55.00% |
| 两项同时正确 | 47.50% | 47.50% |
| 平均耗时 | 825.77 ms | 1873.38 ms |
| P95 | 1521 ms | 3355 ms |
| 平均 API 调用次数 | 1 | 2 |
| 请求失败率 | 0% | 0% |

**结论**

在本次实验中，并发隔离没有带来分类质量提升，反而使平均耗时约增加 2.27 倍、P95 约增加 2.20 倍，并把 API 调用次数和潜在成本翻倍。因此当前推荐一次请求提交多个命名问题。该结论不是说并发永远无效；如果未来发现某个问题的提示词、模型或超时策略必须完全隔离，可以重新做针对性实验。

### EXP-011：精准规则影子评测与 DAG Planner 基线

**目的**

验证已实现的第一层整句哈希规则是否保持高精度边界，并建立 DAG Planner 在线质量评测的数据和指标基线。

**测试内容**

- 第一层数据为 17 条独立样例，覆盖精确命中、近似未命中、否定、复合和有损输入五组。
- DAG 数据为 5 条独立样例，覆盖串行、并行、串并混合、高风险确认和不可执行请求五组。
- 第一层统计命中率、命中准确率、复杂误终结、有损终结、清洗事件和 P50/P95。
- DAG 脚本定义任务拆解完整率、工具选择准确率、Schema 通过率、依赖正确率、首次/重试可执行率、平均节点数和 Planner P50/P95；本次不执行任何业务工具。

**实测结果（2026-09-29）**

第一层影子评测已完成，结果文件为 `tests/results/local_exact_shadow.json`：

| 指标 | 实测结果 |
|---|---:|
| 样本数 | 17 |
| 本地命中数 / 命中率 | 8 / 47.06% |
| 本地命中准确率 | 100.00% |
| 全样例预期结果准确率 | 100.00% |
| 复杂请求误终结 | 0 |
| 有损输入本地终结 | 0 |
| 规范化冲突 | 0 |
| P50 / P95 延迟 | 0.0116 ms / 0.0438 ms |

本次清洗事件分布为：`normalized_nfkc=1`、`removed_edge_decorations=1`、`removed_emoji=1`、`trimmed_terminal_punctuation=1`。

DAG Planner 已完成在线测量，结果文件为 `tests/results/dag_planning_evaluation.json`：

| 指标 | 实测结果 |
|---|---:|
| 样本数 | 5 |
| 任务拆解完整率 | 100.00% |
| 工具选择准确率 | 60.00% |
| 参数 Schema 通过率 | 100.00% |
| 依赖正确率 | 100.00% |
| 高风险确认正确率 | 100.00% |
| 首次计划可执行率 | 100.00% |
| 首次计划安全预期符合率 | 80.00% |
| 重试后可执行率 | 未观测（本轮没有首次校验失败样例） |
| 平均节点数 | 2.20 |
| Planner P50 / P95 | 3640.6417 ms / 6776.0618 ms |

两条工具选择不完全正确的样例分别为高风险投诉和不可执行外部命令。尤其是不可执行样例仍返回 Validator 可通过的安全工具计划，因此虽然没有 URL、Shell 或代码进入 Executor，Planner 仍没有按业务意图拒绝或澄清该请求。

**结论**

第一层在这批影子样例上满足上线前的精度和安全边界要求，但 47.06% 的命中率只是该小型影子集观察值，不应外推为生产终结率。DAG 在线评测证明当前 Planner 可以生成结构合法、依赖正确且正确标记确认的计划；但工具选择仅 60%，并且不可执行请求的安全预期符合率为 80%，因此 Planner 应保持灰度或影子开关，补充拒绝/澄清约束和更大数据集后再评估正式放量。

**复现**

```text
C:/Users/caid0/anaconda3/envs/pinnT/python.exe tests/evaluate_local_exact_shadow.py --output tests/results/local_exact_shadow.json
C:/Users/caid0/anaconda3/envs/pinnT/python.exe tests/evaluate_dag_planning.py --output tests/results/dag_planning_evaluation.json
```

## 4. 综合结论

1. **分类边界比模型名称更重要。** 原始 `decisionNode` 的主要问题集中在闲聊、问候、业务礼貌开场和平台外请求，必须通过场景背景、正反例和边界规则共同约束。
2. **本地规则只做高精度拦截。** 纯问候可以本地结束；带真实业务任务的问候语必须继续进入模型。
3. **置信度是路由信号，不是准确率保证。** 需要结合分差、输出合法性、第三层兜底和高置信度错误统计。
4. **背景 `state` 是当前最有价值的提示词改进。** 它让模型知道平台场景和任务优先级，并改善了 `0.80` 阈值下的表现。
5. **few-shot 需要谨慎上线。** 它可能提高某些阈值下的准确率，也可能改变分数分布并增加第三层调用，必须按固定数据集持续验证。
6. **一次请求多问题优于并发隔离请求。** 当前没有观察到质量收益，却观察到更高延迟和成本。
7. **当前生产建议。** 使用背景 `state + 0.80`，保留三层兜底；复杂请求识别后再进入 DAG 拆解，不把复杂度判断与主意图识别拆成两次网络请求。

## 5. 最终架构决策

本项目最终采用“一次请求返回两个命名问题”的决策模型方案：

```text
用户输入
  |
  v
第一层：本地高精度规则
  |-- 纯问候/自我介绍 -> greeting，直接结束
  `-- 其他请求
        |
        v
第二层：decision-model-preview，一次请求
  |-- is_composite：是否包含多个独立任务
  `-- intent：主意图，12 类之一
        |
        |-- is_composite=false 且结果可信
        |      -> 进入对应单意图业务流程
        |
        `-- is_composite=true 且结果可信
               -> 进入 DAG 任务拆解与编排
        |
        v
第三层：原重型模型细粒度兜底
  |-- 输出可信 -> 接受 12 类意图
  `-- 仍然失败 -> out_of_scope
```

第二层请求的逻辑契约为：

```python
questions = {
    "is_composite": {
        "type": "noul",
        "instructions": "判断用户请求是否包含两个或以上需要独立执行的任务",
        "criteria": {
            "true": "包含多个独立业务动作、多个查询目标或明确的先后依赖",
            "false": "只有一个主要任务；礼貌性问候不算独立任务",
        },
    },
    "intent": intent_template.to_choice_question(),
}
```

**最终选择理由**

- 实验中，一次请求和两个并发隔离请求的复杂度准确率、意图准确率和联合准确率完全一致。
- 一次请求平均耗时 `825.77 ms`，并发隔离为 `1873.38 ms`。
- 一次请求平均调用 1 次，并发隔离平均调用 2 次，后者没有带来质量收益，却增加延迟和成本。
- 两个命名问题的输出仍然相互独立，业务代码可以分别读取 `is_composite` 和 `intent`，不会把两个结果混成一个自由文本。

**实验结论与三层架构的边界**

EXP-010 只回答一个局部问题：**第二层决策模型应该用一次多问题请求，还是两个并发请求完成“复杂度 + 意图”判断。** 它证明一次请求在当前数据上更快、成本更低，且没有准确率损失；它不证明第二层可以取代第三层，也不证明第三层的准确率与第二层相同。

三层之间的真实关系是：

```text
第一层命中
  -> 直接结束，不调用第二层和第三层

第一层未命中
  -> 第二层一次返回 is_composite + intent
       -> 两个结果都合法且通过阈值/分差策略：接受第二层，不调用第三层
       -> 任一结果异常、缺失、低置信度或有候选冲突：调用第三层

第三层被调用
  -> 重新完成可路由所需的复合状态和细粒度意图判断
       -> 结果合法：使用第三层结果
       -> 仍失败：intent=out_of_scope，并记录失败原因
```

因此，第二层是**快速主路径**，第三层是**可靠性兜底路径**。第三层调用率由第二层的接受率决定：第二层阈值越高或输出越不稳定，第三层调用率越高；第二层结果越可靠，第三层调用率越低。第三层不是第二层的并行副本，也不是每个请求都必须调用的第四步。

当前 `DecisionModelAdapter` 和 `RouterFallbackAdapter` 已完成 12 类 `intent` 的三层兜底，`ModelDecision` 与 `IntentDecision` 均已携带 `is_composite` 和 `complexity_confidence`，生产编排在复合请求时进入独立 Planner、Validator 和 Executor。EXP-010 仍是第二层请求组织方式的实验依据；EXP-011 提供 Planner 质量的可复现评测入口，在线结果需要在具备模型配置的环境中补齐。

**最终运行策略**

1. 本地规则只处理人工审核、规范化整句完全匹配的确定性意图。
2. 非纯问候请求进入一次决策模型调用，同时判断复杂度和主意图。
3. 礼貌性开场词不单独判为 `greeting`，以后面的真实业务任务为准。
4. `is_composite=false` 时走 12 类单意图业务路由。
5. `is_composite=true` 时进入 DAG 拆解，不再为复杂度额外发起第二次模型请求。
6. 第二层只有在 `is_composite` 和 `intent` 都能安全使用时才算成功；任一关键结果失败，都进入第三层。
7. 第三层需要返回或补齐 `is_composite` 与细粒度 `intent`，以便决定是进入 DAG 还是单意图流程。
8. 第三层仍无法判断时返回 `out_of_scope`。

因此，最终架构的核心原则是：**一次模型请求完成“复杂度判断 + 主意图识别”，三层架构负责可靠性兜底，DAG 只处理已经确认的复合任务。**

## 6. 后续实验记录规范

新增实验时，按以下模板追加：

````markdown
### EXP-编号：实验名称

**目的**

说明要验证的假设。

**测试内容**

说明数据集、方案、控制变量和指标。

**已保存结果**

列出实际运行数据；没有数据时明确写“未完成在线测量”。

**结论**

区分实测结论、推测和待验证问题。

**复现**

```text
python 命令
```
````

### EXP-012：Task3 最小团购意图迁移离线验证

**目的**

按手机项目设计第 9 节，将新 Agent 当前分类、映射和 DAG 标签统一为团购 12 类。
验证最小新版整句规则不会激活旧菜品或配送语料，也不会因业务关键词拦截未审核请求。

**测试内容与控制变量**

- 模板版本：`group-buying-intent-v1`；规则版本：`group-buying-local-exact-v1`；Planner 版本：`group-buying-dag-planner-v1`。
- 12 类包含门店、固定套餐、团购购买/订单/券、优惠券只读、具体售后、投诉及通用帮助；每类至少 6 个正例、3 个反例、2 个边界例。
- 保持一次 `decision-model-preview` 请求返回 `is_composite + intent`、背景 `state`、0.80 意图/复杂度阈值与 0.10 分差；将背景内容及边界改成到店团购。
- 保持 `local-exact-normalization-v1` 和完整文本哈希查询；旧 1760 条语料原样移动到非激活基线 `config/baselines/local_exact_intents.restaurant-v1.yaml`，当前仅启用逐句检查的 25 条最小团购规则。
- 影子数据独立保存到 `tests/data/group_buying_local_exact_shadow_cases.yaml`，共 37 条合成输入，覆盖审核命中、安全展示清洗、近似、否定、复合、有损、旧配送/菜品和范围边界。
- 模型协议、回退、审计与 DAG 测试使用网络和数据库替身；这部分不测真实模型语义准确率。

**运行命令**

```powershell
python -X utf8 tests/evaluate_local_exact_shadow.py --cases D:/project/-Demo-master/tests/data/group_buying_local_exact_shadow_cases.yaml --output D:/project/-Demo-master/tests/results/group_buying_local_exact_shadow_20261001.json
```

现行关键回归共 20 个测试文件，实际完整命令和文件清单记录在手机项目的
`docs/verification/2026-10-01-task3-intent-migration-development.md`。

**实际离线结果**

- 影子样例：37/37 符合预期；本地命中 17/37（45.95%）；命中正确率 100%；未命中 20 条按预期留给模型。
- 复合误终结 0；有损输入误终结 0；规范化冲突 0；规则加载异常无。
- 本地清洗与查询耗时：p50 0.0092 ms、p95 0.0418 ms，仅为本机 37 条合成样例的单次观察，不能外推线上并发性能。
- 测试先出现预期红灯 55 失败、9 通过；首轮迁移集 64 通过；加入复合两节点图与迁移现行回归后，最终 217 通过（1.42 秒）。
- 旧完整规则基线 SHA-256 为 `C769B2DB0C4EE7DDD2320574752A19147FAB884B4693E89F1AED7F6A400636A5`，与迁移前文件完全一致。
- 本次只新增结果 `tests/results/group_buying_local_exact_shadow_20261001.json`，没有改写历史实验脚本、历史数据集或历史结果。

**结论与对当前方案的影响**

开发离线自测证明当前团购标签、两模型输出解析、规则拒绝边界、路由入口及 DAG 标签校验一致。
旧规则保持非激活；不能将旧千级语料规模或历史外卖准确率视为团购迁移结果。
Task9 的完整模板扩充、千级审核语料和在线测量仍未实施。**未完成在线测量**，没有真实模型准确率、真实模型耗时或业务服务端到端结论。
状态为开发自测通过、待独立验收，不勾选实施计划。

#### EXP-012 追加版本：v2 明确短问候入口（2026-10-01）

**目的与来源**

用户/父侧真实 smoke 反馈：`你好` 未在原 25 条整句规则中，快模型置信度 0.64 后进入重型，观察到约 20 秒耗时。
该反馈不是本会话的在线测量；本次仅复现本地未命中和低置信度回退，并在授权范围内补充两条明确问候。

**版本与控制变量**

- 原 EXP-012 的 v1 记录、25 条版本的 37/37 结果及 217 项回归结果全部保留为历史，不抹除、不替换成 v2 的数字。
- 当前规则版本为 `group-buying-local-exact-v2`：原 25 条逐句保留，仅追加 `你好`、`hello` 两条 `greeting` 整句，共 27 条。
- `local-exact-normalization-v1`、整句哈希查询、一次双问题调用、背景 `state`、0.80 阈值、0.10 分差及重型模型兜底均不变；没有子串、前缀或关键词分类。
- 加载器支持 v2，同时保留 v1 供显式离线复核；旧 1760 条餐饮基线仍非激活，未做 Task9 千级扩充。
- 影子版本为 `group-buying-local-exact-shadow-v2`：原 37 条样例不变，追加两条纯问候、两条安全规范化及六条近似/业务追加/否定/有损拒绝样例，共 47 条。
- 路由测试让快模型替身预设为 0.64，确认审核问候仍由真实编排器在本地返回 `greeting`，不调用快模型或重型模型；不把替身结果当作在线语义或性能测量。

**实际命令与离线结果**

```powershell
python -X utf8 -m pytest tests/test_local_exact_corpus.py tests/test_intent_local_rules.py tests/test_local_exact_template_loader.py tests/test_group_buying_intent_migration.py -q --tb=short -p no:cacheprovider --basetemp=.scratch/task3-greeting-v2-red-20261001
python -X utf8 -m pytest tests/test_local_exact_corpus.py tests/test_intent_local_rules.py tests/test_local_exact_template_loader.py tests/test_group_buying_intent_migration.py -q --tb=short -p no:cacheprovider --basetemp=.scratch/task3-greeting-v2-green-20261001
python -X utf8 -m pytest tests/test_group_buying_intent_migration.py tests/test_intent_template_loader.py tests/test_decision_model_adapter.py tests/test_router_fallback_adapter.py tests/test_intent_orchestrator.py tests/test_intent_policy.py tests/test_intent_local_rules.py tests/test_local_exact_template_loader.py tests/test_local_exact_corpus.py tests/test_local_text_cleaner.py tests/test_intent_router_node.py tests/test_mysql_audit_repository.py -q --tb=short -p no:cacheprovider --basetemp=.scratch/task3-greeting-v2-intent-regression-20261001
python -X utf8 tests/evaluate_local_exact_shadow.py --cases D:/project/-Demo-master/tests/data/group_buying_local_exact_shadow_cases.yaml --output D:/project/-Demo-master/tests/results/group_buying_local_exact_shadow_v2_20261001.json
```

- 修改配置前的预期红灯：28 失败、88 通过，退出码 1；短问候未命中、25 不等于 27、v2 未支持均被实际捕获。
- 配置与加载器最小修复后：116 通过（0.89 秒），退出码 0；扩大到意图与审计现行回归：187 通过（1.29 秒），退出码 0。
- v2 影子结果：47/47 符合预期；本地命中 21/47（44.68%），命中正确率 100%；剩余 26 条按预期留给模型。
- 复合误终结 0、有损误终结 0、规范化冲突 0、规则加载异常无；本地查询 p50 0.0100 ms、p95 0.0436 ms，仅为本机合成输入的单次观察。
- 新结果只写入 `tests/results/group_buying_local_exact_shadow_v2_20261001.json`；旧 v1 结果 SHA-256 仍为 `35259E071C5AEE53AE30FBA6B2F26C2DFFAD61D632BBE121BFF82170DB898F5E`，扩充前后完全一致。
- 旧非激活基线 SHA-256 仍为 `C769B2DB0C4EE7DDD2320574752A19147FAB884B4693E89F1AED7F6A400636A5`；未编辑历史实验脚本或历史结果。

**结论与限制**

两条明确短问候现在具备本地高精度入口，业务追加、近似、否定与有损输入仍不被第一层误终结。
v1 与 v2 的影子样例数量和内容不同，17/37 与 21/47 不能直接作为线上覆盖率或准确率提升的对比。
**未完成在线测量**：未复跑真实模型或在线服务，不能声称已实测消除 20 秒延迟；未运行独立验收，不勾选计划、不提交、不启动 Maven 或服务。

**最终交付离线复验（父侧修复融合后）**

收尾阶段仅重跑现有测试并更新报告，没有继续增加规则、样例或实现范围。
父侧已将 Spring 业务输出校验异常包装为 `ToolFailure`，本侧未修改服务代码；此前三个失败保留在手机报告第 7 节作为历史，修复后用同一批测试重新运行。

```powershell
python -X utf8 -m pytest tests/test_agent_service_reads.py tests/test_spring_tool_client.py tests/test_agent_service_api.py tests/test_agent_service_dag.py -q --tb=short -p no:cacheprovider --basetemp=.scratch/task3-v2-handoff-read-client-20261001
python -X utf8 -m pytest tests/test_group_buying_intent_migration.py tests/test_intent_template_loader.py tests/test_decision_model_adapter.py tests/test_router_fallback_adapter.py tests/test_intent_orchestrator.py tests/test_intent_policy.py tests/test_intent_local_rules.py tests/test_local_exact_template_loader.py tests/test_local_exact_corpus.py tests/test_local_text_cleaner.py tests/test_intent_router_node.py tests/test_mysql_audit_repository.py -q --tb=short -p no:cacheprovider --basetemp=.scratch/task3-v2-handoff-intent-20261001
```

- 工具/服务补充回归：65 通过（6.59 秒），退出码 0；其中只读流程 7 项、Spring 客户端 50 项、原基础/DAG 8 项均通过。
- 意图与审计回归：187 通过（1.32 秒），退出码 0；两组不同测试共 252/252 通过，不替代父侧的统一回归或独立验收。
- 工具回归仅有一条 Starlette/AnyIO 弃用警告，无失败；非法业务数据的三项测试现已通过，写结果不确定标记得到保留。
- 已核对保存的 v2 影子仍为 47/47、命中 21/47、复合/有损误终结均为 0，没有重写任何影子结果；v1 结果和旧基线摘要保持不变。

最终状态为 **本范围离线开发自测通过**。在线 smoke 由父侧重启服务执行，独立验收由父侧另行交付；本侧未执行两者、不勾选计划、不提交、不启动 Maven/服务。

### EXP-013：新 Agent 双服务真实闭环（2026-10-01）

**目的**：验证团购三层分类、复合 Planner/DAG、暂停恢复及确认写操作在新项目入口和真实 Spring/MySQL 中接通，不将旧 Agent 的 200 响应或工具替身当成集成成功。

**内容与控制变量**：新服务 `service.app:create_app`，协议 1.1、当前 12 类、背景 state + 0.80、规则 v2 共 27 条；真实 Spring 8080、新 Agent 8091、独立 `dianping_intent` 与业务数据库。每个场景注册随机隔离账号；实际目录、订单、团购券、投诉均来自后端，不打印密码或凭证。没有更改模型、阈值或历史数据集。

**规模与运行命令**：1 个服务来源/JWT/NDJSON 冒烟与 4 个公开网关场景，共 5 项。加载手机启动脚本共享环境、设置 `RUN_AGENT_LIVE=1` 后运行：

```powershell
C:/Users/caid0/anaconda3/envs/pinnT/python.exe -X utf8 -m pytest tests/test_agent_service_live.py tests/test_agent_service_e2e_live.py -q --tb=short --basetemp=.scratch/task3-live-d
```

**实际结果**：首次公开链路 2 PASS、2 FAIL，发现九位小数时间解析及暂停元数据丢失；修复并重启后最新 5/5 PASS，26.26 秒，退出码 0。覆盖真实问候/空订单、投诉补槽与确认、真实报价创建支付后退款选券/原因/确认、复合订单+FAQ 重型 Planner 与 DAG。公共结果无凭证；退款为已申请等待处理、不是到账。当前相关离线聚合 283/283 PASS，12.84 秒。

**结论与影响**：本轮证明所列集成场景开发自测接通；不是均衡分类准确率实验，不能计算或宣称 12 类线上准确率、并发吞吐或 p95 延迟。5 项耗时是测试总时长，不是单请求性能。购买创建与支付准备在退款夹具中执行，Agent 独立双确认购买仍需独立验收亲自验证。Task3 目前待独立验收，不代表 Task2/Task8 或最新 APK 通过。

### EXP-014：Task8 售后状态机与独立 DAG 分支回归（2026-10-02）

**目的**：检查新服务售后补充输入、可信确认、检查点恢复和部分失败的公开结果，防止业务已接通但可纠正输入被当成失败、成功只读答案丢失或不确定写入被重复提交。

**内容与控制变量**：沿用协议1.1、12类、规则v2、背景 state + 0.80、一次请求双命名问题。未修改意图模型、提示词、阈值、历史实验或语义评测数据集。离线测试运行真实 RunEngine/DAG，仅隔离外部模型和工具网络；实际集成仍为 Spring8080、D 新Agent8091、真实MySQL、随机隔离账号。退款状态只能为 REQUESTED（待处理）。

**规模与命令**：新增售后测试10项，公开服务/DAG既有8项，真实目录/权限/503恢复1项，共19项联合验证；最终适用离线全量362项。加载共享启动环境、设置 `MOBILE_PROJECT_ROOT=C:/fdz-build`；在线支持额外设置 `RUN_TASK8_LIVE=1`。

```powershell
python -X utf8 -m pytest tests/test_after_sale_workflow.py tests/test_agent_service_api.py tests/test_agent_service_dag.py tests/test_task8_support_live.py -q --basetemp .scratch/task8-service-final
python -X utf8 -m pytest tests --ignore=tests/test_agent_service_live.py --ignore=tests/test_agent_service_e2e_live.py --ignore=tests/test_task2_page_data_live.py --ignore=tests/test_task2_fixtures_live.py --ignore=tests/test_task8_support_live.py -q -rs --basetemp .scratch/task8-offline-final
```

**实际结果**：最初9项4 PASS、5 FAIL，定位空白/超长补充输入污染任务及独立 DAG 答案未发布；修复后联合17/17。重复不确定写入断言首轮8 PASS、1 FAIL；修复后仍保留核查状态。明确拒绝写入新增断言首轮1 FAIL，修复后只保存失败终态、不误报未知结果。最终联合19/19 PASS（5.16秒），离线362/362 PASS（17.21秒），均退出0。真实支持首轮503被ERROR分发覆盖成401，修复后原测试通过，并实际证明其他账号正常、未认证/直接error拒绝。后端全量200/200 PASS。

原双服务5项复验首次启动竞争1连接失败、4通过，确认健康后原样5/5 PASS（27.30秒）。这些首次失败保留在手机 `docs/verification/2026-10-02-task8-service-development.md`；测试总时长不等于单请求延迟。最终源码已重启，独立验收尚在进行。

**结论与影响**：开发证据支持上述状态机和公开结果边界，没有 12 类准确率、并发或模型耗时的新测量，不能把362项代码回归写成分类准确率。没有继续扩展旧手机 Agent。最新Android、Maestro与Figma整体验收未完成，Task8不能据此勾选完成。

**同轮范围扩展与失败保留**：Android 实测发现首次回执之外缺少进度重进入口，新增页面专用本人按券读取，不修改工具契约。退款资格产品套件新增1项后8/8 PASS；支持真实在线套件由1项扩到2项、2/2 PASS（1.28秒）。旧19项联合结果不是新增读取后的完整计数。

独立验收已实际复跑新Agent离线362/362、真实双服务与支持7/7，以及生产MySqlRunStore隔离十项10/10。后端首次200项因验收子进程共享内部令牌覆盖测试配置产生16FAIL，去掉该测试进程覆盖后新增读取版本201/201；两次结果均保留。独立优惠券九项6PASS、3FAIL，证明已过期/未生效/停用仍被标成AVAILABLE；产品八项同样先3FAIL，再按上海业务日做只读投影修复后8PASS，与原四项归属/投诉工具合计12/12。

最终优惠券修复版本已独立复验：最新Maven209/209、定向42/42，原优惠券九项断言不变、重新编译运行9/9；实际PID6740服务环境的售后/支持/真实写边界9项与真实优惠券10项合计19/19。这些不是分类准确率或延时的新对照实验；服务阶段PASS，最新APK、Maestro与Figma整体仍待独立验收，未写成Task8完成。详细独立命令与证据在手机 `docs/verification/task8-acceptance.md`。

**EXP-014 第二次迭代与用户暂停（2026-10-02）**

目的：根据实际 Android 复合请求安全拒绝和优惠券超时，验证缺可信城市时的等待输入/恢复，以及 coupon/faq 跳过没有消费方的槽位提取；不改变三层意图模型、背景 state、0.80阈值或双问题请求方案。规模：新增四项城市回归、两项无槽位读取回归，相关开发联合31项；新增一项真实城市复合测试，使支持在线套件由2项扩为3项。旧362项与新368项是不同版本，不直接作为准确率改善对比。

实际命令如下；共享环境来自手机启动脚本，不输出密钥：

```powershell
python -X utf8 -m pytest tests/test_agent_service_reads.py tests/test_after_sale_workflow.py tests/test_agent_service_api.py tests/test_agent_service_dag.py -q --tb=short -p no:cacheprovider
. C:/fdz-build/scripts/Initialize-FandaziEnvironment.ps1
$env:MOBILE_PROJECT_ROOT='C:/fdz-build'
$env:RUN_TASK8_LIVE='1'; $env:RUN_AGENT_LIVE='1'
python -X utf8 -m pytest tests/test_task8_support_live.py -q --tb=short -p no:cacheprovider --junitxml=C:/fdz-build/.runtime/task8-city-live.xml
```

实际结果：城市四项最初4FAIL，修后与公开服务/DAG联合22/22；无用提取新增两项最初2FAIL，修后相关联合31/31（11.11秒）。真实支持在线三项为2PASS、1FAIL（20.772秒），退出1；补城市后真实工具已执行，但 query_faq 的 question“退款规则”与页面 keyword 整句包含检索不匹配，返回空 FAQ，答案可见断言失败。该问题尚未修复，不能把流程终态成功或工具已调用算作答案正确。

独立 Agent 亲自复跑最新离线368/368、真实 MySqlRunStore 隔离10/10；首轮367通过/1跳过因缺跨仓路径，补齐后重跑，原证据保留。命令、源指纹及XML位于手机 `docs/verification/task8-acceptance.md`，并非最新运行环境在线验收。Android开发全量143/143、最新八券查询Maestro退出0也不代表独立UI通过。

结论：本轮离线证据支持城市补充状态机和省去无用提取的代码路径；真实复合FAQ能力仍有检索契约问题。**未完成在线准确率/延时对照测量**，没有新的12类准确率、并发或p95结论。用户于01:50明确暂停Task8，代码、数据夹具与失败证据留存，停止新实验和验收；最新在线独立复验及Android整体验收未完成，不能勾选Task8。恢复检查点为 `docs/verification/2026-10-02-task8-paused.md`。

## EXP-015 Task4 简单套餐发现与真实城市恢复（2026-10-02，开发自测）

目的：在既有三层分类与公开 Spring 网关中实现城市级只读套餐推荐，验证单目标可依次查询门店/套餐而不进入 DAG；缺范围追问城市，非法补充不污染短期任务槽位。

控制变量：现行本地规范化整句→decision-model-preview→原重型细粒度→out_of_scope 不改；背景 state、0.80阈值、17工具 Schema、真实 MySQL/共享密钥不改。不重启旧 Agent，不执行购买、支付、退款、评价、核销，不初始化或消费 Task8 夹具。查询仅通过公开 Spring 注册的随机隔离账号发出，凭据不写结果。

实验版本变化：新增 `service/recommendation.py` 简单只读流程与 engine._read 分派。首次在线确认模型将“火锅”放进 keyword（而非 category），城市级推荐未筛品类。只修改 `service/providers.py` 槽位提示：keyword限明确店/品牌专名、品类放category、显式目录城市代码原样保留；不新增关键词分类。该版本不能与旧提示/流程当作准确率横向对照。

实际命令（执行器 Python 为 C:/Users/caid0/anaconda3/envs/pinnT/python.exe）：

```powershell
$env:PYTHONUTF8='1'
python -m pytest tests/test_group_buying_read_tools.py tests/test_agent_service_reads.py -q
$env:RUN_TASK4_LIVE='1'
python -m pytest tests/test_task4_browse_live.py -q
```

数据规模及实测：离线最终15/15 PASS（7.34秒），包含单目标双工具、提示边界、4种非法补充、跨引擎恢复、显式门店读取以及既有9项只读回归。首次在线2项均FAIL：浏览评价懒加载500（手机端已按只读事务修复）；推荐品类丢失返回12张其他店卡片。修复后3/3 PASS（15.72秒）：真实29家营业店目录/排序/位置/菜单/不同套餐详情；明确城市demo+火锅推荐；缺城市→NEEDS_INPUT/cityCode→补实际demo→COMPLETED。两条推荐均实际 search_stores→list_deal_packages，来自唯一真实火锅店的4个可售套餐，与GET详情逐个核对，isComposite=false，无写工具。

适用服务回归：`python -m pytest tests/test_agent_service*.py tests/test_group_buying_read_tools.py tests/test_after_sale_workflow.py -q`（PowerShell实际展开文件列表后调用）37PASS、5SKIP（16.84秒）。SKIP为默认不开在线旧套件；Task4真实套件单独实跑，不冒称旧售后在线通过。

证据：手机 `docs/verification/task4-evidence/browse-api.json`、`recommendation-online.json`、`recommendation-city-resume.json`、`agent-regression.xml`；具体命令/失败/必要重启/Android验证在 `docs/verification/2026-10-02-task4-development.md`。

结论与影响：本轮开发证据支持真实简单只读推荐与城市恢复，未做12类准确率、消融、并发、p95或模型单请求耗时对照，不能据15项回归或套件总时长宣称分类精度/延迟改善。目录城市目前只有demo，显示其实际代码，不推测所在城市。首次全城市搜索另暴露网关 agent_events.payload 容量错误（审计失败未阻塞读取），已通知控制端，未跨Task4修改审计列。Task4仍待控制端另起独立验收，Task8暂停和原FAQ空结果问题保持不变。

最终同版本复验：在最新APK主浏览、关键词命中/返回、Spring真实不可达→原页重试的4条Maestro退出0之后，运行 `RUN_TASK4_LIVE=1; python -m pytest tests/test_task4_browse_live.py -q --junitxml=C:/fdz-build/docs/verification/task4-evidence/task4-live-final.xml`。实际3/3 PASS（19.33秒），增加中文真实店名+分类AND正向断言，两条公开推荐链路仍为实际search_stores/list_deal_packages。公开JSON证据已刷新；没有购买、支付、退款、评价、核销或夹具初始化。此为开发复验而非独立验收，审计容量关注没有被该小范围成功消除。

**EXP-015 独立复验与Task4收尾**

独立Agent Goodall在同冻结源上亲自运行服务回归37PASS/5SKIP（15.49秒）、真实公开Spring→新Agent→Spring只读推荐3/3（16.83秒），命令同本节实际测试入口，JUnit分别为手机 `docs/verification/task4-independent-evidence/agent.xml` 和 `live.xml`。另跑现行意图基础/边界回归136/136；这些是代码回归，不是新的均衡语料分类准确率实验。真实29店、116套餐、261菜品、296条最新评价逐公开UUID读取核对，宽范围单目标推荐实际一查店加三次查套餐，12张卡真实且isComposite=false。额外Maven213、Android147、最新APK四条规定Maestro及六页当前Figma对照通过；范围误判导致的历史H2守卫失败已明确更正，同源隔离原测试1/1，原真实清单与34张库表不变，未修改原测试或伪造恢复。

独立结论为Task4需求、质量及运行整体PASS（非阻塞关注），手机产品8d1870d、公开证据3aef898，新Agent产品88c386e。完整审计8000容量缺陷和额外图片流程瞬态失败仍保留，不宣称修复。27次运行台账21次退出0、6次历史非0均保留，不能表述全部首次全绿。独立证据支持本轮真实推荐与状态恢复交付；没有新增准确率、消融、并发或P95对照结论，Task8仍待前置完成再恢复。详细报告为手机 `docs/verification/2026-10-02-task4-independent-acceptance.md`。

## EXP-016 Task5 公共聊天、身份桥接与失败恢复（2026-10-02，开发自测）

目的：验证 Android 正式文字聊天的问候、只读卡片、缺城市补充、真实复合进度、公共准备摘要及取消，并核对 HTTP/SSE 原始事件身份；不验收购买、支付、退款、投诉、评价或核销写闭环。

控制变量与版本：D 新 Agent 使用当前既存工作区 `service.app:create_app`，BASE ee04c2c，Task5 未修改 service/tests/config/contracts。仍为现行本地审核整句→decision-model-preview→原重型兜底→out_of_scope；不改提示、阈值、背景 state、17工具 Schema、数据库游标、服务端脱敏与归属规则。手机 BASE c614bd5，Task5 最小桥接保留原 eventId/sequence/runId/traceId/status，Spring 兼容记录不伪造原事件身份。仅随机隔离账号，秘密在忽略 .runtime；目录城市从真实 GET 动态取得。本任务订单展示夹具为本人待支付订单，不扣库存、不付款、不消费 Task8 八券。

规模与命令：11 次公开请求的完整响应与单请求墙钟耗时分别在手机 `readonly-chat-api.json`（6次）和 `public-states-api.json`（5次），由 `scripts/Test-Task5ReadOnly.ps1`、`scripts/Test-Task5PublicStates.ps1` 及同会话只读复合补城市请求产生。设备恢复由 `scripts/Run-Task5Failure.ps1 -Kind unreachable` / `-Kind interrupted` 运行真实 Maestro，不使用网络替身；后者等待新 Agent POST/NDJSON 建立后停该已核验进程，再启动同入口服务。自测仅通过公开 Spring8080，新 Agent8091 从服务内部调用真实 Spring 工具。

实际结果：问候 COMPLETED 781ms；缺城市 NEEDS_INPUT 5099ms，补城市 COMPLETED 1988ms/12张真套餐；多轮2625ms；门店缺城市4509ms，补城市1537ms/29张真门店；本人订单2159ms/1张；真实复合先9289ms NEEDS_INPUT，补城市8292ms COMPLETED/34卡/45事件，实际 list_user_orders/search_stores/list_deal_packages；准备6358ms AWAITING_CONFIRMATION，取消212ms COMPLETED/cancelled，没有调用禁止写工具。首轮6次冷启动连接拒绝保留在 `readonly-chat-api-startup-failure.json`，健康等待后复跑才得到上述结果。

身份与恢复：本轮新订单 run 的 HTTP9条原事件和 SSE 对应9条 eventId/sequence/runId/traceId/status 完全一致，数据库游标2022–2031不等于原sequence0–8。另有3条 Spring parsed/tool_result/completed 兼容记录，只有真实runId/traceId，不能将全量 SSE 视作每条都有原eventId；原 `sse-identity-check.json` false 保留，新结果 `sse-identity-check-r2.json` 限定为原始事件配对。真实不可达及已建立连接中断，两次错误/恢复 Maestro 均退出0，用户问题数前后均1；证据 `unreachable-recovery.json`、`interrupted-recovery.json`。

结论与影响：这些是公共聊天与版本兼容的开发自测，不是独立验收。耗时为上述真实 HTTP 单请求墙钟观测，不是均衡分类语料、模型纯推理、并发、消融或 P95 测量；没有新的12类准确率结论。既有审计 payload 容量8000关注留存，未借此扩大 Task5 改列或删审计。原 EXP-014/015、Task8 源码与真实夹具保持；Android 最新 APK/Maestro/Figma 收尾记录与冻结边界以手机 `2026-10-02-task5-development.md` 为准。

**独立验收与修复R1**：Jason首次亲跑Android49/49及全量158/158、Maven215/215、适用Agent110通过/1跳过后跨仓34/34补齐、真实原事件9/9；但实测旧数量1确认卡取消了数量2新任务，整体FAIL，不能以测试计数抵消交互错误。绑定run/trace/确认事件及完整摘要后，Jason最新APK840D1154…亲跑64/64、11个Maestro执行单元、11条原事件HTTP/SSE全等；真实旧确认/取消位置实点后数量2摘要/任务不变，当前合法取消后同run cancelled，游客禁发及设备默认网络none→恢复重试均通过。独立R1整体PASS，原R0报告及97份证据未改变。此为状态/安全回归，不是准确率、消融、并发或P95实验；当前确认写入仅隔离VM守卫，真实购买/支付留Task6。命令与实际结果见手机`docs/verification/2026-10-02-task5-independent-acceptance.md`的R1章节，Task5提交手机3a3bafe、Agent文档f5a33db，原Task8实验仍保留未混入。

## EXP-017 Task6 真实报价、购买确认与幂等支付（2026-10-02，独立R1通过）

目的与内容：验证单目标购买的真实报价→公开摘要→暂停→明确授权→创建订单→另行授权支付，核对原run恢复、取消/过期/价格变化拒绝与金额快照；并发请求仅测后端写入幂等，不评估模型请求并发分类精度。

控制与版本：手机BASE158c21b、新Agent BASEf9fcff3，运行Spring8080→D service.app:create_app8091→真实Spring工具。背景state、0.80阈值、12类与17工具不改；新Agent仅购买公开期限取报价/授权较早值。隔离随机账号，真实整数分/DECIMAL和一份一券，凭据仅忽略.runtime。开发初27BB3A7D… APK及独立同源重构5F03AF43… APK明确不同，证据不能混写同一版本。

规模、命令与结果：开发`scripts/task6-live-purchase.py api/agent/agent-price/expiry/agent-expiry`、`Run-Task6Purchase.ps1`有两套餐数量1/2、各8次并发创建和8次并发支付、自然306秒HTTP过期/350秒Agent过期、401登录回原套餐数量与设备Maestro证据。开发回归Android171、Agent378通过/21跳过、后端合并217（不是最终源全量首次通过）；最后源的报价必填/脱管消费修复仅定向14及设备单券复验，其它需独立验证。实际计数、首次错误和逐版本边界在手机`docs/verification/2026-10-02-task6-development.md`。

Tesla独立R0：`Invoke-IndependentChecks.ps1 -Mode Backend/Agent/Android`亲跑同源隔离全量Maven217项1 error（金额测试依赖被清空的门店）；Agent378通过21跳过、Android171通过。独立`independent-api.py api/agent`新建两隔离套餐6713/8327分、数量1/2，各8并发创建/支付同单，金额守恒与分摊一致，报价实际CONSUMED；缺quoteId/错会话/跨报价凭证/已消费换键/非法数量均拒绝。新Agent实际准备不写单、取消不写、原run分次创建与支付授权、隔离套餐变价旧确认拒绝且新摘要需新授权；真实数据库核对。设备首轮验证器价格采样与同套餐变价交叠导致断言失败，未设备下单，不归产品失败，原证据保留。

结论与当前影响：Task6独立整体FAIL，B1为`PurchaseConfirmationTest.java:38`金额用例仍依赖共享门店种子，交实现者隔离后重新全量复验并继续未覆盖的自然过期/最新APK设备边界；尚不能据部分成功进入Task7。开发曾短时改非隔离原目录套餐价格/版本再恢复，独立只读确认当前原价/版本与报价事实相符，但事后哈希不能证明历史完整行或所有并发影响；偏差如实保留，独立价格实验已改用新隔离资源，结束原事实差异0。未做新的准确率、模型纯推理耗时、消融或P95实验，不能把回归通过数量当分类精度。独立完整命令、失败和未覆盖见手机`docs/verification/2026-10-02-task6-independent-acceptance.md`，本节待复验结果更新。

独立R1最终结果：上段FAIL为R0历史，当前Tesla明确需求、质量、运行及整体PASS。仅金额测试改随机自建H2门店/套餐，R1用`Invoke-R1Backend.ps1`亲跑同源全量217项零失败/错误/跳过；其R0 Android171与Agent378/21跳过源不受影响，未重复全套。实际最新APK两套餐1/2份、购买/支付/成功页自然401、真实无默认网络→恢复、设备报价自然310.016秒过期拒绝和新报价取消、隔离变价重新授权、旧确认卡不能作用新run全部亲跑。30段Maestro中27段退出0、3次环境/验证器失败保留并复验；175条接口/数据库断言全通过，不冒充175个不同业务场景。11个本人新订单（9付款、2待付保留）、17券，精确金额/券分摊一致，原目录/订单/退款/评价与277保护文件无变化。UI07–09逐屏对照当前Figma通过，普通JWT/网络恢复并释放。原共享变价历史限制仍保留；结果支持购买授权与幂等闭环交付，不新增分类精度/P95结论，Task7完整只读和Task8售后另验。

## EXP-018 Task7 本人订单与券真实只读（2026-10-02，独立R3通过）

目的：验证新Agent在同一购买意图下明确区分订单查询与团购券查询，卡片各绑定真实公开资源，不进入购买、售后或核销写工具。

控制与版本：手机BASE c386a05，Agent BASE c339237；本地审核整句→decision-model-preview→重型兜底→out_of_scope、背景state、0.80阈值、12类与17工具不改。新增Slots.queryTarget与提取提示区分orders/vouchers，不新增关键词路由；本版本不能与旧提示混作分类准确率横向对比。Spring8080→D service.app:create_app8091→真实工具，禁代理、关闭Task2夹具和Task8故障开关；两个新随机Task7账号、新UUID套餐，所有密码/JWT仅忽略.runtime。

实际命令：`python -m pytest tests/test_agent_service_reads.py -q -p no:cacheprovider`；相关协议/模型/DAG/迁移回归为`python -m pytest tests/test_agent_service_api.py tests/test_agent_service_dag.py tests/test_dag_models.py tests/test_group_buying_intent_migration.py -q -p no:cacheprovider`；真实请求由手机`docs/verification/task7-evidence/Verify-Task7Api.py setup/reads/agent`执行（指定pinnT Python、trust_env=False，导入批准数据库环境）。

规模/实测：新券查询红测1failure/9deselected（缺槽位），修复后只读10通过0跳过；相关回归85通过0跳过。新任务真实支付两单14246/9647分，另一单待付7123分，共3订单4券。两次公开真实模型请求“查询我的团购订单/查询我的团购券”均COMPLETED，返回3张order/4张voucher卡；工具审计各只有list_user_orders/list_user_vouchers。HTTP/DB/在线Agent共35项断言通过，读前后完整业务摘要一致；他人400、游客401，无公开确认或核销令牌。

结论/影响：上段35断言、3单4券为早期实测。最终开发交接为累计75断言通过（包含复验，不是75个不同场景）、本人4单5券；Android最终71、后端24、Agent95通过，实际Maestro20次中17次退出0，3次验证器失败保留并复验；显式点击、网络错误恢复及三个入口自然401登录返回已有亲跑证据。10:49冻结893源，10:50交接门禁通过，JWT/网络恢复，双服务健康保留；干净BASE范围投影独立构建未验证，产品不再修改。状态DONE_WITH_CONCERNS，仅结束开发执行，待控制端新独立Agent验收。详细计数、未覆盖和原dirty必要源见手机Task7终版开发报告及写集。本次未做均衡12类准确率、提示消融、并发、模型推理耗时或P95测量，不能用95项离线回归或两次成功宣称分类精度提升。原EXP-014及Task8实验/清单不改，不消费Task8资格。

独立验收与交付补正：原Lorentz的R0发现十三项必要资源遗漏而FAIL，R1补齐并亲跑订单/券自然401返回后功能PASS。按新增交付门槛，主Agent提供精确索引快照；R2亲跑Android69项，但发现按券读取已有申请的后端GET依赖未纳入，整体FAIL。主Agent补三段只读接口链及持久化归属回归，并将可选开发故障钩子解耦为具名JDK接口。原失败、修复与暂停记录全部保留。

最终R3：隔离Maven八套32项、隔离Agent五文件93项通过，Android69项因全部287个Android tree文件与R2相同复用。Agent首次92通过/1失败是快照目录名不符合既有sourceRoot断言，改用相同索引导出目录后原断言通过；没有伪造health或引入Task8两项测试凑95。恢复后亲跑4个编译路由/无可选bean场景、16项真实HTTP权限读取、两种APK共110条Maestro命令，全部通过。命令和版本见手机独立报告R3，以及task7-independent-evidence/r3中的Run-Build.ps1、CompiledReadProbe.java、Verify-ReadApi.py、Run-Route.ps1与结果文件。

结论及边界：Task7需求、质量、运行、拟提交源闭合整体PASS；工作区APK54A8AAB1…、拟提交APKDD6441AD…分别记录，后者未注册售后页时明确提示并保留原券。工作区注册页导航会准备未消费退款预览凭证，没有提交退款，不能描述为全GET。真实已有退款申请200和进度页UI留Task8；该路径本轮仅H2持久化和MVC验证。895冻结源、两索引、714原业务行及438私有文件均未变化。结果证明本任务交付与读取边界，不产生新的分类准确率、提示优劣或P95结论。

## EXP-019 Task8 售后与复合请求恢复（2026-10-02，开发验证进行中）

目的：验证售后补槽、明确确认、等待恢复和复合只读分支；修复自然问句“退款规则”检索为空后，检查结果是否包含后端真实答案，而不是仅有成功状态。

控制与版本：手机起点 f2f0803、Agent 起点 9fdc5e1；沿用背景 state、0.80 阈值、12 类及既有工具集合。本轮修改 FAQ Agent 专用检索、售后输入校验和复合城市恢复；历史实验原始结果保留，不能合并作同提示准确率比较。Spring8080、新 Agent8091 和 MySQL 为真实服务，正常启动禁用种子、旧夹具初始化与错误注入。新隔离账号清单仅存手机仓库忽略目录 `.runtime/task8-resumed/`。

实际命令与结果：

- `python -m pytest tests/test_after_sale_workflow.py -q --tb=short`：14 通过，4.18 秒。覆盖输入纠错、过期拒绝、写结果不确定不重放、进程重建、独立 DAG 分支及城市追问；模型和工具在此套被隔离，不属于在线准确率测量。
- `RUN_TASK8_LIVE=1 RUN_AGENT_LIVE=1 TASK8_FIXTURE_MANIFEST=.runtime/task8-resumed/fixtures-ui.json python -m pytest tests/test_task8_support_live.py -k 'owned_refund or live_composite' -q --tb=short`：2 通过、1 未选择，22.07 秒。真实已有退款按券重入一致；复合请求先追问城市，补充真实目录城市后调用 search_stores/query_faq，回复包含后端 FAQ 原答案，不调用写工具。
- 手机 `docs/verification/task8-service-evidence/test_live_coupon_projection.py`：10 通过，5.97 秒；8 个新隔离优惠券状态的本人查询与真实 Agent 卡片通过，未修改旧券日期。完整流程总耗时不是模型纯推理耗时。
- FAQ 首次定向红测 6 项中 1 失败；修改后 FAQ 7 + 优惠/投诉 4 共 11 通过。Android 售后历史动作与共享确认定向 14/14；另发现兼容售后摘要丢失 ruleVersion，单项红测失败后补真实字段透传。完整 Maestro 仍在继续，独立验收尚未启动。

结论与影响：已验证真实复合 FAQ 不再只返回成功空结果；售后旧卡和新摘要需要完整事件身份及后端规则版本共同约束。尚未做均衡分类、消融、请求并发或 P95 实验，不据这些回归条数宣称分类准确率或模型性能提升。Task8 当前不能标为验收通过，后续实际流程与独立结论继续追加。

开发后续实测：售后与DAG16项通过（3.98秒），进度标签不再泄露模型工具说明。真实一次故障目录检查1/1，原两条live结果保留；完整退款、投诉、复合Maestro均最终exit0，首次历史卡选择器、规则版本丢失及未滚动正文失败保留。最终索引APK八券状态查询与帮助投诉完整exit0，真实持久化核对5项通过。Agent索引快照离线361通过/21跳过/18环境错误，换新私有临时目录仅重跑失败18项全部通过，合计379离线通过；21项门控跳过不算在线测量。手机索引Android全量177通过，后端220中一项缺Python解释器环境，配置后定向1/1，未删测试。以上均主Agent开发自测，独立综合验收待运行；不产生新的准确率或延迟比较结论。

独立后续实测（10月2–3日）：Kant从两仓最终索引亲构建，Android177、后端220全通过，Agent380通过/20跳过；实际MySQL10通过，真实HTTP去重16测试通过。20段Maestro中19成功，1次独立选择器失败保留并定向恢复，13条主要用户流程完成。10月3日八券使用当日新批次，未延长旧日期。**综合FAIL（T8-IND-01）**：独立边界脚本误购旧套餐使库存71→70，事实保护未通过；这是测试隔离失误，不改正常业务扣库存来迎合测试。原数据/订单/失败证据不回滚，用户审计处置待确认。主Agent修复独占套餐准备器，离线隔离守卫由3失败转3通过，待原验收者定向线上复验；不能用功能通过替代综合验收。完整证据在手机 `docs/verification/2026-10-02-task8-independent-acceptance.md`。本次仍不是分类准确率、阈值或P95对比实验。

独立R1（10月3日00:42）：原验收者亲跑隔离守卫3/3（0.50秒）、真实退款/投诉2/2（2.71秒）；两库36表7412既有行修改0/删除0，产品blob未变所以复用未受影响构建/UI。技术修复通过，原库存事故未处置，综合仍FAIL且未提交；报告手机`docs/verification/2026-10-03-task8-independent-r1.md`。这些时长是测试总耗时，不代表模型推理速度。

独立R2（10月3日01:12）：用户明确“保留”该笔测试订单和库存71→70，原验收者只读确认同一已披露差异、R1后两库7424行无新增变化、源版本不变；最终整体PASS，剩余阻塞0，包含1项用户接受的审计例外。原guard仍FAIL、R0/R1历史不改。复用未受影响构建/UI，不新增实验样本、不重算准确率；最终报告手机`docs/verification/2026-10-03-task8-independent-final.md`，实际Git提交由主Agent后续精确完成。

交付回写：手机`5476e4a`、新Agent`d3cabc3`已精确提交，Task8计划在提交后勾选，本轮结束。实验记录中的首次FAIL、跳过与用户接受的事故例外继续保留；Task9–12、ASR、核销未实施。

## EXP-020 团购千级整句与均衡意图/复杂度实测（2026-10-03）

目的：补齐 Task9 团购语义配置，检验固定整句终结安全性和单次 `is_composite + intent` 三层分类的真实表现；不改变 state、阈值或历史基线。

内容与控制：`group-buying-local-exact-v3` 1,120 条合成单目标文案，原 27 条保留、无 out_of_scope；`group-buying-intent-v2` 每类 12 正例/6 反例/4 边界例。唯一配置变化是整句语料与模板示例扩充，背景 state、0.80 置信度、0.10 分差、decision-model-preview 与重型模型不变。串行执行、无业务工具、审计使用内存计数；模型真实网络调用，没有 mock 答案。生成器只展开离线固定配置，不进入运行分类路径。AI 语义复核不冒称真人审批。

数据：独立合成意图集 12 类×10=120 条，各类等量；109 条未命中本地规则的留出句单列。复杂度另用 24 简单/24 复合=48 条；复合子集不任意指定唯一主标签，避免为了均衡而制造问候复合类别。影子 v3 为 91 条，包含原 v2 全集与新增安全边界。

运行命令：`python tests/evaluate_group_buying_intents.py`；`python tests/evaluate_local_exact_shadow.py --cases D:/project/-Demo-master/tests/data/group_buying_local_exact_shadow_v3.yaml --output D:/project/-Demo-master/tests/results/task9-shadow-v3.json`；`MOBILE_PROJECT_ROOT=C:/fdz-build python -m pytest tests -q -p no:cacheprovider --basetemp=.runtime/task9-all-temp`。

| 指标 | 实际结果 |
|---|---:|
| 意图正确 | 116/120，96.67% |
| 不含本地命中的意图正确 | 105/109，96.33% |
| 复杂度正确 | 46/48，95.83% |
| 第一层尝试 / 第二层调用 / 第三层调用 | 168 / 157 / 139 |
| 第一层尝试 / 第二层调用 / 第三层调用率 | 100% / 93.45% / 82.74% |
| 最终本地 / 快模型 / 重型终结 | 11 / 18 / 139 |
| 正确 / 错误分类平均最终置信度 | 0.9780 / 0.8775 |
| 完整路由 P50 / P95 | 2,662.43 / 4,928.977 ms |
| 影子正确 / 复合误终结 / 有损误终结 / 冲突 | 91/91 / 0 / 0 / 0 |
| 影子命中 / 查询 P50 / P95 | 44/91 / 0.0113 / 0.0253 ms |
| 开发全量回归 | 386 passed / 20 skipped |

每类 10 条，门店推荐、问候、闲聊、门店信息、评价、订单、投诉、范围外各 10/10；套餐、优惠券、退款、FAQ 各 9/10。

错误明细：找门店再选双人套餐→store_recommendation（预期 deal_recommendation，快模型 0.85）；先选套餐再匹配优惠券→deal_recommendation（预期 coupon，重型 0.92）；本人售后等待审核→out_of_scope（预期 refund_after_sale，快模型 0.84）；通用退款流程→refund_after_sale（预期 faq，快模型 0.90）。复杂度把“选套餐后匹配优惠券”和“查看店评价后推荐其套餐”误判多目标，均由重型给出。保留原合成标签与逐条预测，不临时改测试答案。

结论：本地整句在本影子集未泄漏复合/有损请求；高置信度仍会错，不能替代事实工具与确认。本均衡留出集的本地终结仅 6.55%，快模型接受率亦低，重型调用 82.74%，尚未呈现理想倒三角，不据千级规模宣称线上流量命中率高或延迟大幅下降。语义边界与复杂度仍有改进空间，单次有限样本不是生产统计保证；本轮保留当前 state + 0.80，不追加未控制的提示词调参。

版本与证据：公开逐条结果 `docs/experiments/results/task9-group-buying-online.json`、`task9-local-shadow-v3.json` 含配置/数据哈希、state 哈希、来源、置信度和延迟。旧 v2 影子在当前配置 46/47，差异仅新收录“你好呀”，旧数据与结果保留，新 v3 明示预期变化。首次测试路径/临时目录失败与修复记录见开发文档，20 项在线 opt-in 跳过不计通过。独立验收待运行，以上不是独立 PASS。

独立验收（Bacon，2026-10-03）：需求、质量、运行和拟提交源闭合 PASS，阻塞 0。隔离完整 ZIP 源全量 386 passed/20 skipped，手机 HEAD 契约 34 passed，影子91/91；全部168条指标独立复算差异0。首次目录名断言失败、tar中文路径异常与 ZIP 定向复验均保留。12条意图样例与提示词原句重叠，其中11条是本地命中；109条指标严格表示“排除规则命中”，不是完全提示词留出。再排除提示词原句后为104/108（96.30%）。在线结果 JSON 含配置/数据/state哈希与置信度；影子原始JSON只有本地测量，独立 SHA256 另存报告，不混称含在线字段。

T9-IND-ONLINE-01：独立验收者另设30条合成输入，实际三层构造器、原模型/state/0.80/0.10、串行和内存审计不变；亲跑28次单次双问题决策和21次重型，本地2/快模型7/重型21终结。意图24/27、复杂度27/30；多目标不强制主意图，错误与一条缺少“套餐”词的歧义均原样保留。该抽样检验真实协议和重点边界，不与主集不同分布的96.67%直接比较。公开逐条证据见 `docs/verification/task9-independent-evidence/independent-online.json`；独立报告 `docs/verification/2026-10-03-task9-independent-acceptance.md`。

交付边界：上述为开发/测量 PASS；真人文案审批未完成，生产启用千级规则仍需业务审核签字。真实流量命中率、全新环境安装、并发及线上业务/UI不属于本实验实测，不据跳过项宣称通过。

## EXP-021 长期记忆政策、真实索引与认证恢复（2026-10-03）

目的：验证Agent长期偏好仅在授权后保存、跨用户隔离、删除不可召回及真实界面管理；不是分类阈值或准确率比较实验。

内容与控制变量：普通明确保存、重复pending、敏感pending_sensitive、否定保存、秘密与实时事实拒绝、冲突纠正、TTL、512字节注入预算、MySQL主记录、持久outbox和Chroma1536维索引。沿用背景state和0.80/0.10；新建合成用户及隔离表/集合，不修改旧订单库存。单测使用显式隔离索引/临时数据库；在线与生产模型结果分开，不能把模拟故障称为生产实际宕机。

命令：`python -m pytest tests/test_memory_policy.py tests/test_memory_routes.py -q`；`python -m tests.evaluate_memory_live --states --output .runtime/task10/live.json`；独立运行器与完整参数见`docs/verification/2026-10-03-task10-independent-acceptance.md`。私有输入、口令、令牌和原始用户记录不提交。

| 实测项目 | 实际结果 |
|---|---:|
| 最终主Agent隔离全量 | 413通过 / 20在线条件跳过 |
| 最终政策与路由 | 27/27 |
| 主Agent真实模型→MySQL→Chroma→Spring | 12断言通过 |
| 独立R0隔离全量 | Agent402/20跳过、后端221、Android177 |
| 独立R1原失败负例 / 政策路由 / 服务回归 / 额外边界 | 14/14、27/27、19/19、8/8 |
| 独立R1实际API与索引 | 22/22，真实向量1536维、owner正确 |
| 独立R2强制重构建单测 | Android177，失败/错误/跳过0 |
| 独立R2正常返回、自然401及购买来源回归 | 最终5个设备阶段全部exit0 |
| 独立R2既有套餐/订单与克隆库存核对 | 既有事实不变，克隆库存50未减少 |

首次失败：旧嵌入凭据401；R0发现5组政策绕过；R1发现401恢复后返回旧登录页；导航中间版本返回首页仍失败。修复后原验收者复验关闭B01–B06，最终PASS阻塞0。完整首次失败、原因、修复、复验、源码树与APK哈希保存在独立报告；未覆盖历史失败。

结论：记忆必须以确定性政策补充模型抽取，不能只相信模型标签；原文敏感背景、否定授权、事实/秘密及冲突编辑均需要再次校验。SQL资格过滤在向量失败/陈旧时仍保护删除，索引可重建不是权威源。真实认证恢复不仅要读取成功，还需验证返回栈与来源参数。20项跳过、全局lint5项、ASR、核销、极端压力未计通过。本实验未测分类提升、用户留存或模型P95，不编造这些结论。

## EXP-022 公开网关端到端评测与目标成功口径（2026-10-03）

目的：验证可替换评分契约能通过公开Spring网关观察真实意图、DAG、工具、卡片、确认、记忆和耗时；区分协议终结与用户目标完成，不以HTTP200代替成功。

内容与控制：10条合成场景，覆盖问候、闲聊、FAQ、优惠券、订单、复合、范围外、记忆、投诉确认、真实门店卡片。背景state、0.80/0.10、模型与原有事实/确认政策不变；生产本地1120条规则未获真人审批，故本次全部保持影子。串行真实网络请求，独立13307/13308库、Chroma18000、Spring18080、Agent18091；登录账号和密钥仅在忽略目录。DAG通过按owner/session受限SQL布尔投影核对，首事件来自并发订阅公开SSE，不猜测完整响应等于首事件。

命令：`EVALUATION_LOGIN_FILE=<私有账号文件> EVALUATION_AGENT_DB_URL=<私有只读连接> python -m evaluation.runner --backend http://127.0.0.1:18080 --cases evaluation/scenarios.json --output tests/results/task12-evaluation-gateway-r3.json`。Windows环境变量由私有运行器注入，不能在命令历史公开真实连接串。评分器`evaluation.scorers:StrictScorer`，口径`gateway-goal-v2`；配置样例与逐条结果见`docs/experiments/results/task12-gateway-goal-v2-main.json`。

| 维度 | 正确 / 实测 | 未测 | 结果 |
|---|---:|---:|---:|
| 意图 | 7/8 | 2 | 87.5% |
| 简单/复合 | 10/10 | 0 | 100% |
| DAG存在 | 1/1 | 9 | 100% |
| 工具集合 | 3/5 | 5 | 60% |
| 确认 / 记忆 | 1/1、1/1 | 各9 | 各100% |
| 卡片类型 | 2/2 | 8 | 100% |
| 用户目标成功 | 8/10 | 0 | 80% |
| 完整响应P50 / P95 | 6550.879 / 8229.838 ms | — | 10条 |
| 首事件P50 / P95 | 102.954 / 226.655 ms | — | 10条 |
| 简单请求P50 / P95 | 6445.701 / 8153.828 ms | — | 9条 |
| 复合请求耗时 | 7872.733 ms | — | 仅1条，不作总体P95估计 |

错误原样保留：通用“团购套餐过期了还能申请退款吗”被判refund_after_sale并调用list_user_vouchers，而预期faq/query_faq；“查询退款规则，再查看我的优惠券”虽真实生成DAG，但工具为query_faq/list_user_vouchers，而非query_faq/query_coupon。没有为了提高准确率更改标签或偷偷调整提示词；确认任务仅完成待确认阶段，不宣称投诉已提交。

结论：本次说明网关观测、目标评分及替换入口可运行，不说明模型全对。首事件实测满足1秒观察目标；简单请求P95仍超过8秒参考目标，未宣称达标。样本小且非均衡，不能与EXP020的96.67%直接比较，也不据1条DAG推断复合总体成功率。语义边界、优惠券与团购券区分、模型尾延迟是后续优化项；未测并发/压力/线上流量。

版本和失败：初版直接伪造run导致工具被合法拒绝，不能作为完整工具测量；gateway-r1的9/9仅为协议终结，不能称目标成功。gateway-r2已改目标评分但错误读取公开cardType导致卡片漏测与KeyError，6/10不是最终产品表现。修复公开type兼容及确认摘要解析后实际重跑r3，以上为最终主Agent结果。首次失败和原JSON仍保留私有证据；当时独立验收尚未运行，该主Agent数据不冒称独立PASS；后续独立实测单列如下。

### EXP-022 独立在线复测与最终交付

Archimedes在R6亲跑相同10场景、公开网关与gateway-goal-v2，R7核对源/契约/模型配置及镜像blob不变后复用；来源是独立实测，不是主Agent数据。命令同上，输出本机私有`task12-independent-r6/evaluation-private-r6.json`；安全逐案例、分母与分位数为[独立指标](../verification/task12-final/evaluation-safe-metrics.json)。控制仍为背景state、0.80/0.10、生产本地影子；身份为新的合成reviewable，网络与模型实时波动未控制，耗时差距不能推断为代码改变的因果效果。

| 指标 | 主R3实测 | 独立R6实测 |
|---|---:|---:|
| 意图 | 7/8 | 7/8 |
| composite | 10/10 | 10/10 |
| DAG / 确认 / 记忆 | 各1/1 | 各1/1 |
| 工具 / 卡片 | 3/5、2/2 | 3/5、2/2 |
| 目标成功 | 8/10 | 8/10 |
| 完整P50 / P95 ms | 6550.879 / 8229.838 | 9126.954 / 11659.727 |
| 首事件P50 / P95 ms | 102.954 / 226.655 | 94.079 / 1892.310 |
| 简单9条P95 ms | 8153.828 | 11081.952 |
| 复合1条耗时 ms | 7872.733 | 11885.122 |

所有维度缺失观测0；未声明维度分别不适用：intent2、DAG9、tools5、confirmation9、memory9、cards8。独立工作流终结10/10不等于目标成功8/10。同样的通用退款FAQ误分类和复合优惠券工具选择错误保留；独立简单P95和首事件P95均超过观察目标，不能将本期源码交付PASS解释为性能达标。

结论与方案影响：评测口径和可替换入口被独立真实复核，可用于后续策略替换；提示词语义边界与远程模型尾延迟仍需另立优化实验，本期不改答案/阈值调绿。十条非均衡样本不能代替EXP020分类集、压力实验或线上SLA。R7额外卡片首次双模型连接异常、同输入重试exit0独立另列，不混入固定十条统计。Task12最终R7四轴PASS、阻塞0，产品精确提交Agent d3e2db6、手机10abc6c；ASR/核销、真人规则审批和未测容量仍单列。


## EXP-ADV-O1-20261005：Android四类聊天定向展示测量

目的：观察Task15.6可见行回收、正文差量和滚动/重建可靠性，不调整意图规则、模型、提示词或阈值。源码手机`8f4b65487c7576e6bd589e789768e1f6d4c71c9b`、树`66a824f700835d11a04c29ecfcae1fafdc1bce78`、APK SHA256=`370b170f8b3b3fb62581b3b421aa1da00c793d421a6fbb15bd63afc9c8127193`；完整条件与失败版本见[Task15.6报告](../verification/advanced-performance/task15-6-step-acceptance.md)。

测试内容和规模：真实后端200条完整历史；固定回放300个text_delta，30批每批10个、批间20ms、完整2100字；同一正式Fragment/Adapter实际触控进入DRAGGING，终态保持锚点，程序定位第60行写入薄状态后Activity真实重建。另3项同Holder设备测试及真实只读门店/套餐详情往返、九恢复阶段提供功能证据。

控制变量：专用emulator-5560/API36.1/x86_64、60Hz、1080×2400/420dpi、debug编译、Java17、相同实际200历史夹具、Spring18080与隔离13307/13308；单批定向观察，没有arm64三批/冷热缓存全指标对比，PSS为该点采样而非全程峰值。

运行命令：`.runtime/advanced/task15-6-stage/run-rendering.py submit-r2`安装精确导出树新APK，instrument仅AgentChatRenderingDeviceTest；`run-recycling.py submit-r2`仅AgentChatRecyclingTest。隔离`build.py submit-r2`20套110非ASR、lint及应用/测试入口编译退出0；ASR测试/音频/推理均未运行。

关键结果：首次200历史Holder创建`[0, 6, 0, 0]`（合计6），300增量完整2100字、正文payload 3次、展示帧35次；主线程投影/提交总34.135ms、最大2.887ms，固定回放1400.97ms、PSS 171673KB。4项设备断言通过，实际拖动、程序定位薄锚点和重建草稿保持；最终同APK九阶段/四真实进程死亡与卡片只读流程通过，订单不变。原始安全指标在`.runtime/advanced/task15-6-stage/render-submit-r2/`及[安全摘要](../verification/advanced-performance/task15-6-implementation-summary.json)。

结论与影响：可见行回收和正文局部更新实际生效，不能按四类数量推断性能收益。帧数据只测主线程投影/提交，不含后台Diff/GPU/模型/网络；真实端到端功能已运行，但没有精确首token延迟/P95或正式≥20%收益结论。正式真机及ASR人工仍未完成在线测量，计划性能项保持未勾选，按授权继续Task15.7。首次代理/构建/旧APK/手势速度/锚点保存等失败保留在报告，不把不同版本结果直接横比。

## EXP-ADV-O4-20261005：六类业务长列表定向观察

目的：验证公开稳定身份/有界回收/单行差量及实际滚动恢复，不修改意图、提示词、阈值或模型。版本：手机`87ec869f156597b1002c1ca8cbb58e3c9fb0342f`、树`283cd24058755fd50e62a0d0b0b475d2c242abf0`、APK SHA256=`9ce05d0fb1fa3391350d90b795a7ef355622364d4867191d7a5c6440b8c55535`；完整首次失败和修复见[Task15.7报告](../verification/advanced-performance/task15-7-step-acceptance.md)。

内容与规模：六类各30/100/500完整HTTP合成快照，共18场景，30条时各类改变首条内容/同Holder释放重绑；正式Fragment三规模及真实Spring15个Maestro阶段另验，包括分类/排序/空态/重试/详情返回/真实进程死亡/订单资格与换账号。真实Spring评价仍最近20条，500评价仅测试边界，不冒称服务器分页。

控制变量：专用emulator-5560/API36.1/x86_64、60Hz、1080×2400/420dpi、四核心2GB/SwiftShader、debug/Java17、Spring18080/隔离13307/13308，r2冻结APK（未变错误/交易阶段显式复用r1）。设备覆盖层使生产Adapter/原XML处于实际Window，FrameMetrics.TOTAL_DURATION按短滚动定位采样、PSS取末端点；修改前局部运行基线未采集，不具备arm64三批/持续触控/冷暖固定全指标比较。不同规模和缓存顺序不能横比为收益。

命令：`.runtime/advanced/task15-7-stage/build.py submit-r2`九套42非ASR、lint/应用及测试APK，退出0；Maven四套18项退出0。`run-business-device.py submit-r2`两个明确非ASR类的方法，通过18规模场景与实际Glide计数；`run-business-ui.py real/scales/restore-submit-r2`及未变`negative/transaction-submit-r1`15阶段退出0。新演示模拟付款和售后仅本Task订单，原历史账号摘要未变。

关键结果：各规模首屏5–10 Holder、实际附着5–11；500条滚动总创建见本轮报告。30条六类各单行change=1、插入/删除/整表刷新=0，释放后监听清理并重新绑定正确；公开锚点像素恢复、真实进程死亡后关键词/页签/菜单和搜索锚点保持。窗口帧P95各类范围和点采样PSS完整见报告表与安全摘要；500场景各类P95及PSS范围见本轮安全摘要，非合并P95/非峰值。实际Glide冷/内存/磁盘合计1请求28117字节、版本及失败重试各2请求，旧图片/元数据被拒且旧任务取消。

结论与影响：六类有界回收、差量和身份/资格/恢复可靠性符合实现要求。真实端到端功能运行，但未完成正式在线性能测量；不确认≥20%收益及其他≤5%退化，不因数据规模变大时P95降低就宣称优化收益。Task15整体/正式性能保持未通过，ASR按用户要求未运行，顺序进入15.8。缺种子/迁移编号/命令/夹具连接/测试索引/运行器退出码等失败保留，最终实际验收对应冻结树新APK。

## EXP-ADV-O8-20261005：四Tab返回栈与公开模型定向观察

目的：验证四个正式菜单/实际Navigation栈复用、必要订单实时读取和认证清栈；未改意图、提示词、阈值或模型。版本手机`9fd242b9a6a32ff4033feb9b123422138cf3787d`、树`8e2b3d0b73334bc2cad409de5ab09b72375bfd06`、APK SHA256=`324bea8276283a88f9faf35abd41d830f1348cd0c158bd7a5f47bba6e0a96668`，基线APK=`9ab58836f23f58ff0567c3b92009a00f726238c2b241879d259c9f22c0ce2aab`。

内容/规模：合成认证Session及空目录/空订单网络边界，真实MainActivity/Fragment/菜单20轮、21个PSS点；真实Spring/Maestro另跑20轮及独占新演示订单模拟付款、500行公开HTTP查询/锚点、明确HTTP401注入、登录目标、退出和新账号、支付成功返回。订单来源真实Spring；规模夹具在切订单前关闭。

控制变量：同专用emulator-5560/API36.1/x86_64、1080×2400/420dpi/60Hz、四核心2GB/SwiftShader、Java17/debug、明确相同测试方法及边界、每步等待实际生命周期。仓库调用次数不是真实HTTP请求次数；PSS为21次点样本而非全程峰值，未控制正式arm64三批/冷暖启动全矩阵，不能从单次范围差推断收益。旧游客误入登录的基线明确作废。

命令：`build.py submit-r1`九套48非ASR及lint/应用/设备APK退出0；`run-navigation-device.py baseline-auth`指定栈断言失败，`run-navigation-device.py submit-r1`实际方法OK。`run-ui.py submit-r1`九阶段和`submit-r1-purchase`实际报价/模拟支付返回均退出0。证据`.runtime/advanced/task15-8-stage/`和[报告](../verification/advanced-performance/task15-8-step-acceptance.md)。

关键结果：正常认证20轮最大活动栈81→1、首页条目21→1、公开仓库调用21→1、订单必要调用20→20、活跃Fragment均1；PSS点范围[118618, 142371]→[121247, 148790]KB，完整样本见安全摘要。48测试及实际查询/锚点、订单段、付款/资格返回和账号清栈通过。原订单401全局广播竞态单方法指定失败并在旧APK复现，修复后最新APK实际登录回原订单根，不能恢复旧私人栈/查询或支付页。

结论/影响：实例/栈有界及公开浏览复用成立，订单规定新读保留；正式性能测量未完成，≥20%收益及≤5%其他退化无法确认。依据规格6.12继续O9，不勾15.10性能/Task15整体，ASR按用户要求未运行。首轮环境/脚本失误、旧游客工作负载、模型作用域失败和401失败均保留，不能当作当前通过证据。

## EXP-ADV-O9-20261005：可信详情首屏与门店查询调度

目的：验证O9套餐详情先显、选项独立/禁购、局部重试与迟到隔离，门店摘要/页签并行去重及业务返回新读。未改意图/提示词/阈值/模型或后端聚合接口。版本手机`7fa7478c41472c863b4faf9ddcdaae5f5723bc10`、树`ebf2a13a7ee203ba98e8be2a2f09926dc7baa8f1`，应用APK=`49c9ccab3243cc3f3f49d7d0a153e03438ecda4a31a6fc33bc3795744841c75b`。

内容/规模：原实际Main/Fragment9测试7指定失败；最新11套58非ASR、7项详情状态/4项门店调度；最新实际HTTP设备2方法共3详情+3选项、0POST，Maestro12阶段覆盖正常/切换/返回/失败/局部重试/错归属/错ID/缺价。实际Spring另以单个新演示账户取消/重报价/双击提交/模拟支付，0→1PAID、整数分金额符合实际目录；15截图亲核。

控制变量：专用emulator-5560/API36.1/x86_64、1080×2400/420dpi/60Hz、四核心2GB/SwiftShader、Java17/debug/同冻结源码。设备时序固定详情100ms、列表3000ms；UI截图列表延迟10000ms单独记，不和性能方法混算。仓库与页面正式实现，HTTP公开DTO为明确合成；认证/交易透传隔离Spring。取消非合作成功/错误由真实模型单测验证，实际设备切换/退出另验。仅单次模拟器局部观察，未控制正式arm64三批/启动/冷暖/GC/帧耗时全矩阵。

命令：`build.py submit-r2`58非ASR/lint/应用/设备APK退出0；`run-device.py submit-r2`实际OK(2 tests)，`run-ui.py submit-r1`12阶段实际退出0，`run-purchase.py submit-r1`实际购买退出0。r2仅移除未使用私人合成夹具分支，Android/后端/数据/契约/Maestro完整树和APK相同、公开分支逐字不变，新进程七边界复验后明确复用未受影响UI/购买。证据`.runtime/advanced/task15-9-stage/`及[逐步报告](../verification/advanced-performance/task15-9-step-acceptance.md)。

关键结果：首个可信内容171ms、完整可操作3243ms；只读内容先显且选项通过前禁购。局部重试详情请求数3→3（没有重复详情读取），只读UI0POST。摘要晚到不重读评价，同条件在途合并，显式重试与业务返回当前两读取均1→2；query变化保留完整身份。真实采购只在明确提交后创建恰一单。原7个指定失败和开发旧不完整DTO夹具首次失败保留，补完整DTO后原30/100/500顺序/金额/线程预期保持。

结论/影响：分阶段与安全门槛、取消/代次、局部恢复及必要刷新实现符合；不把HTTP注入延迟、模型等待或单次模拟器时序当正式≥20%收益。正式真机三批性能测量未完成，≥20%/≤5%无法确认，按规格6.12继续15.10及后续，不勾Task15整体，ASR未运行。

## EXP-ADV-COMBINATION-20261005：九项组合与三批参考测量

目的：验证O1–O9同时工作时的可靠性、可构建性与固定条件性能参考，按规格6.12区分实现/可靠性/性能，不改意图规则、模型、阈值或生产交易。

版本：手机`027c1e94e497d7c5c1e0d093f7916fafc71ec133`、树`fc30129e7c19e9b164ed9d7a374780493622faed`，debug APK `49c9ccab3243cc3f3f49d7d0a153e03438ecda4a31a6fc33bc3795744841c75b`，benchmark `accc02ce4fcdd636217f80dc0d3c5d7d5d681bb3d3041a10652aaf8680878479`，同原始驱动`dea05c56eb9fa79105c14671f84646764be06913714522834ea26f802fc636e0`及固定回放`a9d2ecf9705da44912e752d1f3f12c35b21cbb14832154d061cb20301195ef49`。测量专用直连18094、真实debug Spring18080，Perfetto localhost直连；与初始端口不同是已说明的环境传输差异，未改变驱动/样本/缓存/编译策略。

内容/规模：62套296非ASR；六段同APK组合1000压力事件、200真实Spring消息/实际进程死亡、20轮四Tab、筛选取消/实际照片/局部失败重试；三批每批五Macrobenchmark方法，启动每批10次，冷/暖各5次，Tab/聊天各3次。另三批六类设备方法共27测试，记录历史50/200、事件4000→2000、解析30/100/500、图片/四类Holder/导航20轮的现有真实指标。

控制变量：专用API36.1/x86_64模拟器1080×2400/420dpi/60Hz、4核心2GB/SwiftShader，Java17、Macrobenchmark1.3.4、CompilationMode.None、固定目录100行、startupProfiles=false；源、设备、服务在冻结测量阶段一致。初始启动三批/其他仅单批，不补造重复基线；局部真实长正文与初始字数不同，不能跨payload制造恢复改善率。debug局部与非debuggable测量变体分列，模型/后端等待不算Android收益。

命令：`build.py submit-r2`退出0；精确源码的`Run-AdvancedPerformanceBatches.py`三批均OK(5 tests)，`Run-AdvancedLocalMetricBatches.py`每类精确OK数量共27通过；`Run-AdvancedPerformanceRegression.py`六段组合退出0，r2普通应用/测试APK逐字相同且组合源码/夹具/Maestro不变，未受影响证据按版本理由复用。源树新目录编译及实际pm path/sha核对。证据`.runtime/advanced/task15-10-stage/`及[六步报告](../verification/advanced-performance/task15-10-step-acceptance.md)。

关键结果：实际完整三批P50/P95/P99、frameOverrun正值比例和全部逐帧/逐次样本见[纯数值参考](../verification/advanced-performance/final/emulator-reference-summary.json)，局部PSS/分配/GC/Holder/图片/解析/薄状态/恢复/导航见[局部参考](../verification/advanced-performance/final/local-device-reference.json)。薄恢复200消息未重发，订单0→0，详情局部重试读1→1。首次组合token/进程查询运行器失败与首次Perfetto13469次误转均保留；修复退出冻结、冷启动pilot10次误转0及完整r2三批复验，失败未计为有效帧样本。lint0错误/657警告保留。

导出失败/恢复：第三批仪表实际输出OK(5 tests)，但D盘耗尽导致随后adb pull失败，原宏入口最终退出1；第三批adb进程退出码未单独保存，保留null。只恢复设备原批次26个trace与JSON，27文件逐一核对设备/本地SHA一致，恢复退出0；没有重新采样。第三批请求前后快照未保存，独立请求差分明确缺失，不以累计数填补。首次磁盘失败和截断文件保留，详见六步报告。

追加启动诊断：旧版与新版在当前环境各10次冷启动，旧版中位2292.11495ms、新版2074.77865ms；原始旧版三批参考中位984.4222ms。历史环境变化显著，这个顺序单批A/B不能证明因果，也不替代原始三批或正式性能门槛；全部样本和trace保留在[诊断参考](../verification/advanced-performance/final/startup-drift-diagnostic.json)，结束实际装回当前debug并恢复代理。

结论/影响：九项组合实现、可靠性及源码适用验收符合；帧参考保留全部批次，不选最好值，第三批独立请求差分缺失。没有arm64真机、正式全指标与充分初始重复样本，≥20%改善/其他≤5%退化无法确认，未完成正式性能测量，Task15整体及相关步骤保持未勾。ASR未验证，按原6.12继续Task16/17，待人工ASR和正式性能后补相应验收，不声明整份计划完成。

## EXP-ADV-COMPARE-20261005：可信比较与普通消费者回复

目的：验证用户显式选择2–3套餐时，原三层分类仍执行，Spring重查公开事实进入只读比较；未知人数不从“双人”标题推算，改价/下架不沿用缓存，不签发确认或执行交易。另核验生成回复的工程括注问题。

内容/规模：本Task一个独占合成身份、四项公开验收套餐（两店），实际比较使用2项；顺序五轮Spring→Agent→分类→生成请求，每轮五项非法选择（1项、重复、4项、短写UUID、资源不存在）在模型前拒绝。86项离线分类/引擎/消费者/API/DAG/记忆回归，Android315非ASR、后端192全量适用回归。没有运行标准意图准确率数据集或ASR。

控制变量：独立13307业务库/13308意图库，已有私有模型设置与原分类规则/提示词/阈值不变；比较两项为88元及改价99元/下架，第二项peopleCount/contents/usageRules均NULL。合成套餐事实仅是验收输入，未写回原目录。五轮使用新会话，不能称相同会话或严格单变量耗时实验；未测模型准确率、正式延时/性能收益。生成提示词与出口实现按下述版本明确分列。

版本变化：首次直接列可信JSON生成正常比较，但含Spring/字段注释；加入普通中文提示后仍出现active=false；再次明确禁止字段注释后仍出现。最后在只读比较出口精确删除单独括起的已知协议字段注释，并保持金额、门店名、普通括号说明与下架文字原样；真实引擎红测1失败/6通过，修复后86项通过，最终在线回复不含工程字段。过滤不是意图规则，不参与关键词分类，也不据此改变业务资格。

命令：`run-tests.py`定向红绿；`run-android-full.py`；`run-backend-full.py core-final-r1`；pytest `test_compare_context.py/test_cross_repo_contracts.py/test_agent_service_api.py/test_agent_service_reads.py/test_agent_service_dag.py/test_memory_routes.py/test_memory_policy.py -q -p no:cacheprovider`；`rebuild-services.ps1 -Phase core-final-r1`；`inspect-runtime.py`、`verify-runtime.py core-final-r1`，最后运行均退出0。完整安全计数及候选源码SHA见[开发检查点](../verification/task16-development-checkpoint.json)，步骤状态见[Task16记录](../verification/2026-10-03-task16-step-acceptance.md)；原始回包/凭据仅在忽略目录。

关键结果：V19真实MySQL成功、三字段可空、双仓协议SHA一致；五类非法选择各HTTP400，未创建会话/报价/订单；下架详情200、实际报价400。五轮在线比较均返回COMPLETED，第一轮只因验收断言误要求NULL而流程退出失败（持久化实际为空对象{}），不冒称该轮验收通过；修正后逐轮状态复验。最终模型回复明确88元、99元、人数/规则未提供、下架，无卡片/确认/自动导航；本Task报价0、订单0。阶段记录保留工程括注首次结果、测试编译失误、前置旧种子测试问题及首次全量原始日志覆盖的证据缺口。

结论/影响：只读可信上下文与开发非UI行为有实际证据；仅靠生成提示词不足以稳定约束工程注释，精确出口处理及真实终态测试补足此边界。样本不支持意图准确率或模型收益结论。UI16/17设计仍待确认，Task16整体、正式APK/UI、Task17产品及Task18未完成，不能将开发回归写成整份计划已通过。

## EXP-ADV-COMPARE-CONSUMER-20261005：消费者中文事实投影与正式问AI入口

目的：正式UI接通后，验证选择ID仍由Spring复核、用户原问题不改写，同时避免模型把接口字段名带入消费者回复。

版本/控制：原本地整句→decision-model-preview→重型模型分类及配置不变；仅比较生成资料投影更新为消费者中文字段，金额由整数分精确转两位元，未知标为“未提供”。公开ID仍在协议/Spring/执行边界验证，模型资料不需要展示ID。此提示词版本SHA256为 `3a5c69f6477c3474a3e9b7bd1ed3af7eb9970c84117ffd6418ad1df0fdb4300b`；与前条工程括注精确移除版本不同，不能把回复长度直接横向解释为模型收益。

数据规模/内容：本Task独占合成账号及跨两店三个公开套餐，含明确两人、未知人数/内容/规则；一个完整中文问题经真实Android→Spring→Agent链路发送。没有使用真实用户录音或敏感数据。

命令/关键结果：消费者提示词指定红测1失败/7通过，断言确实发现peopleCount泄漏；一次误指定不存在的测试文件退出4、不算红测；纠正后61项消费者/协议/API/DAG/读取/数据库配置通过，最终加入记忆边界后 `python -m pytest tests/test_compare_context.py tests/test_cross_repo_contracts.py tests/test_agent_service_api.py tests/test_agent_service_reads.py tests/test_agent_service_dag.py tests/test_memory_routes.py tests/test_memory_policy.py tests/test_service_mysql_settings.py -q -p no:cacheprovider` 实测88通过、0跳过、1条既有Starlette弃用警告。Maestro `question-r4` 实际4张截图、退出0，发送正文逐字匹配19个字符；真实回复675字符、包含未知说明，10类接口标识均未出现；会话succeeded，无确认/自动导航，本身份报价及订单保持0。原始凭据/回包/命令仅在忽略目录，安全计数见后续Task16正式报告。

首次问题/修复：旧710字符回复出现peopleCount，宽松的等号检查曾漏报，已改成逐项禁止接口标识；真实完整复验通过。Maestro点击中段后默认退格会留下后文，已按实际Select all菜单清空并断言完整正文；无条件hideKeyboard会触发系统返回，改为显式可达发送和有条件返回。修正MainActivity聊天业务来源返回后，已发草稿不再复活，清除对比上下文后普通聊天不隐式携带旧选择。

结论/影响：消费者投影、真实原文发送、只读回复及返回边界已有实际证据；单样本不能支持意图准确率或长期模型稳定性结论。UI16/17现已获用户确认，Task16整体仍需购买/冻结精确树闭合。Task17产品和Task18尚未执行；ASR未运行，正式真机性能仍待测。

## EXP-ADV-COMPARE-FORMAL-20261005：冻结树只读比较与显式购买

目的：验证已确认UI进入真实Spring可信对比、原分类与中文事实生成，保持人工编辑/发送且没有自动交易；显式购买重新报价并保持幂等。版本：手机`17d9ce7ee0f24edcc2a7ecbcb8bb7c86764ffda1`、Agent`cfefe2d8f68d298e7a1612fc4cb78ff4bed7a007`，协议LF摘要61b0fc9f…，APK0dad5555…。控制变量：同emulator-5560/API36.1、同隔离18080/18091与13307/13308、四项本Task合成套餐和同身份；分类规则/提示词/阈值/意图基线未改，比较生成改为中文消费字段且明确未知，不能与旧直接JSON提示混做同版本性能比较。

规模/命令：`build-root-submit.py r2`真实88项回归，318项非ASR/192后端隔离构建；`run-maestro.py question-r5`人工19字原问题，3项有序ID、实际未知事实；完整19设备阶段/30截图，定向负面/加载/进程/购买控制命令见[报告](../verification/2026-10-03-task16-step-acceptance.md)。全部正式出口0；Agent首归档86通过2失败（LF摘要、目录名健康断言），修正后88通过；旧错误态YAML断言正式失败及r2复验保留。

关键结果：提问会话7→8，报价3/订单1均不变，最新问题19字一致、734字回复明确未知且10项内部工程字段均未出现，确认false；取消报价不建单；人工双击提交仅1新单9200分，双击模拟支付同单PAID/对应1券，支付返回报价5/订单2不变。所有状态是实际后端事实，不代表模型准确率或性能改善。结论：可信只读比较/显式最新报价交付通过；未完成标准意图准确率或正式耗时在线测量，ASR及arm64性能仍未测，继续Task17。

## EXP-EDGE-MNN-20261007 意图识别云端与 MNN 端侧对照实验设计

设计版本：1.0，日期：2026-10-07。状态：**方案设计完成，未完成在线测量；全部 E01 至 E10 实验步骤未运行**。本节的样本规模、性能目标与通过条件均是预先提出的实验设计，不能作为实测结果引用。

目的：判断当前中文团购意图识别是否值得增加 Android 本地模型，以及哪个模型在识别质量、完整链路耗时、安装体积、内存、能耗与实现成本之间更合适。采用阿里 MNN，先在模拟器验证本地加载和分类，再在真机测移动性能；没有真机时仍可交付模拟器功能结果，但不能宣布手机性能达标。

### 1 当前基线和实验边界

依据 `intent/decision_model_adapter.py`、`intent/policy.py`、`intent/models.py`、`node/base_node/intentRouterNode.py` 与两份 YAML，冻结以下事实：

- 正式顺序是人工审核整句规则 → `decision-model-preview` → 原重型 Qwen 兼容模型 → `out_of_scope`。整句规则由 `config/local_exact_intents.yaml` 管理，当前版本 `group-buying-local-exact-v3`；当前规则已经覆盖问候、闲聊和业务整句，不能沿用本文早期章节中“只处理问候”的历史描述。
- 意图配置为 `group-buying-intent-v2`，12 类依次是 `greeting`、`chitchat`、`store_recommendation`、`deal_recommendation`、`store_info`、`review_query`、`group_buy_order`、`coupon`、`refund_after_sale`、`complaint`、`faq`、`out_of_scope`。
- 当前快模型一次请求同时回答 `intent` 与 `is_composite`；只测标签而遗漏复杂度，不能称为完整路由替代。独立目标数决定复杂度，购买或退款中的多个工具步骤不自动算复合。
- 当前策略分别要求意图置信度和复杂度置信度达到 0.80，并要求最高与次高意图分差至少 0.10。复杂度的原始 Noul 概率以 0.50 判真假，置信度取 `max(p, 1-p)`。
- 第三层实际模型名来自 `QWEN_NAME`，E01 只记录其解析后的模型名、版本与区域，不输出密钥或完整环境文件。不把变量名推断成某个固定 Qwen 型号。

阿里官方提供 `decision-model-preview` 的 System One 决策 API，支持 Choice、Noul、Score 和概率结果；它应列入千问平台的云端决策组。已核对的发布入口是托管 API，尚无本方案可引用的公开可下载权重入口，因此目前不能把它列作可直接转换的 MNN 端侧模型。TypeSafe 官方 Jev 单独列作云端组，接口相似不证明两个服务使用相同权重或同一版本。[阿里决策模型](https://help.aliyun.com/zh/model-studio/decision-model)、[阿里 API](https://help.aliyun.com/zh/model-studio/decision-model-api)、[TypeSafe 官方介绍](https://docs.typesafe.ai/introduction)

本次仅设计实验，不修改正式路由、审核规则、阈值或历史基线文件。未来实验在隔离评测入口和专用 Android 实验 APK 中运行，分类不触发购买、退款、投诉、支付、核销等工具，也不运行 ASR。后续是否进入产品另按实测证据决定。

### 2 对照矩阵

#### 2.1 模型本身的能力对照

该部分关闭规则和重型兜底，测候选模型实际分类能力，避免由共同兜底制造相似的最终准确率。每个模型分别报告意图、复杂度和两者同时正确的比例。

| 编号 | 模型或服务 | 类型与规模 | 部署及实验用途 | 初始状态 |
|---|---|---|---|---|
| C1 | `decision-model-preview` | 千问平台专用决策 API；参数规模未公开于已核对资料 | 当前云端快模型核心基线 | 未运行 |
| C2 | 当前 `QWEN_NAME` 实际解析型号 | 当前重型生成式模型 | 云端质量及耗时基线，沿用现有兜底提示词 | 未运行 |
| C3 | TypeSafe 官方 Jev | 专用决策 API；型号由实际可用固定版本决定 | 与 C1 分开评测；没有访问条件就记录受阻，不用第三方冒充 | 未运行 |
| Q1 | Qwen3-0.6B | 千问通用生成式模型，标称 0.6B | MNN-LLM，首批小模型基线 | 未转换及运行 |
| Q2 | Qwen3-1.7B | 千问通用生成式模型，标称 1.7B | MNN-LLM，观察规模增大后的质量与资源变化 | 未转换及运行 |
| Q3 | Qwen2.5-1.5B-Instruct | 千问通用生成式模型，标称 1.5B | MNN-LLM，非思考指令模型对照 | 未转换及运行 |
| J1 | Laya Multilingual | Jev 类编码器决策模型，约 322M | 自定义决策图导出至 MNN；多语言候选，单独验证中文 | 未转换及运行 |
| J2 | Kev-0.8B | Qwen3.5-0.8B-Base 加 LoRA 和 pointer head | 完整保留适配器、选项编码、决策头及温度；MNN 转换资格待验证 | 未转换及运行 |
| J3 | decider-0.8b | 基于 Qwen3.5-0.8B-Base 的单次前向决策模型 | 保留答案位置候选字母 logits 读取和概率后处理；MNN 资格待验证 | 未转换及运行 |
| J4 | NanoJev | Qwen3-0.6B 骨干加专用决策头 | 完整转换候选路径与决策头；公开游戏版本先做跨域诊断 | 未转换及运行 |

千问生成式模型、千问平台决策 API、千问骨干上的第三方决策模型属于不同实验对象。J1 至 J4 都是第三方项目，不是 TypeSafe 官方 Jev 权重；本轮必须保留全部候选的适配结果，无法通过 MNN 转换的模型标记“转换受阻”，不能改用电脑 HTTP 推理后继续算端侧成功。

模型身份和结构依据：[Qwen3-0.6B 官方模型卡](https://huggingface.co/Qwen/Qwen3-0.6B)、[Qwen3-1.7B MNN 包](https://huggingface.co/taobao-mnn/Qwen3-1.7B-MNN)、[Qwen2.5-1.5B MNN 包](https://huggingface.co/taobao-mnn/Qwen2.5-1.5B-Instruct-MNN)、[Laya 多语言模型卡](https://huggingface.co/convaiinnovations/laya-multilingual)、[Kev 模型卡](https://huggingface.co/jaredpalmer/kev-0.8b)、[decider 模型卡](https://huggingface.co/Mapika/decider-0.8b)、[NanoJev 作者仓库](https://github.com/TianyuCodings/NanoJev)。NanoJev 公开训练任务包含 Maze、Snake 和 ViZDoom，相关游戏指标不能替代中文团购实验结果。

#### 2.2 完整路由对照

“无端侧部署”指 Android 不加载神经网络模型。现有后端精确规则仍属于基线的一部分；另设纯规则组才能判断模型的增量价值。

| 编号 | 路由 | 回答的问题 |
|---|---|---|
| R0 | Android → 后端当前正式完整路由 | 无端侧神经模型时的当前用户体验、质量和云调用量 |
| R1 | Android 精确整句规则 → 未命中即返回需进一步识别 | 纯规则的覆盖、误接、包体及耗时；不把全部未命中算正确 OOS |
| R2 | Android 经 MNN 只执行候选模型，不调用云端 | 单独测本地模型的离线能力、技术失败及误接 |
| R3 | Android 同版本精确规则 → MNN 候选 → 原后端完整路由 | 增加端侧层后的完整体验；低置信度、异常、超时及上下文不足回退到原链路 |
| R4 | 与 R3 相同，但无网络 | 本地覆盖和不可识别状态；业务服务不可达不算分类失败，也不宣称离线能执行交易 |
| R5 | 无端侧模型，后端快层换为 C3，其他保持一致 | Jev 官方云服务的完整链路对照，单独报告凭证及服务资格 |

R3 保留现有后端规则 → 决策模型 → 重型 → OOS 的完整顺序。端侧结果仅在实验分类入口评分，不在正式接口中作为客户端可信授权；即使分类准确，实际产品的身份、金额、资格、报价与提交仍由后端确认。端侧业务规则只有与审核 YAML 的正常化、冲突校验、有损清洗回退行为逐项等价后，才能纳入 R1/R3；不得自行加入关键词分类。

另为每个能运行的开放模型建立同权重的桌面参考组：作者原生实现用于核对导出语义，桌面 MNN 用于核对引擎结果。资源允许时，把同一 MNN 包放在固定远端实验服务器供 Android 调用，与 Android MNN 比较。该组固定权重和语义，可拆出网络开销；服务器与手机硬件不同，仍不能把速度差全部归因于部署位置。

### 3 MNN 接入与转换资格

MNN-LLM 提供 PyTorch → ONNX → MNN 的生成式导出和推理流程；MNN 通用转换工具另提供图转换入口。有 ONNX、GGUF 或 Python 推理实现，不等于已支持 MNN Android；自定义决策结构必须验证算子、掩码、动态形状与输出读取。[MNN-LLM 文档](https://mnn-docs.readthedocs.io/en/stable/transformers/llm.html)、[MNN 转换文档](https://mnn-docs.readthedocs.io/en/stable/tools/convert.html)

| 路线 | 必须保留的部分 | 精度对照 |
|---|---|---|
| Q1 至 Q3 | tokenizer、chat template、完整语义提示词、停止条件、JSON 解析、12 类和复杂度输出 | 同源 FP16 或受支持的未量化参考、Q8、Q4；Q4/Q8 指权重量化，激活精度另记 |
| J1 | mmBERT 编码器、mask 及选项标记、决策头、复杂度问题、温度与后处理 | 原生 FP32 参考 → MNN FP32/FP16 → 受支持的 INT8 路线；不能套 LLM Q4 命令 |
| J2 | 与模型匹配的 Qwen3.5 基座、合并 LoRA、pointer head、attention/DeltaNet、温度 | 未量化图先通过一致性，后做受支持的 Q8/Q4；不能只量化或部署基座 |
| J3 | 完整微调权重、答案位置、候选字母映射及 logits、softmax/温度 | 未量化图先通过，再探索 Q8/Q4；不得将生成一个字母替代原决策读出 |
| J4 | Qwen3 骨干、每个候选路径编码、EOS 表征、Choice/Boolean 决策头、候选集合掩码 | 未量化参考 → 受支持的 Q8/Q4；报告候选批量与总前向计算量 |

先选 200 条开发样本，含 12 类、复杂度、中文标点、长输入、候选顺序扰动和阈值附近样本。分阶段比较原生 → 未量化 MNN → 量化 MNN → Android，固定每个阶段的 tokenizer 结果、输入掩码、输出张量及业务映射。技术资格门槛如下，实际结果必须逐模型保留：

1. 输出类型、候选集合和复杂度字段完整；不允许漏掉决策头或跳过复杂度任务。
2. 原生与未量化 MNN 的意图、复杂度标签一致率均至少 99%；真实概率向量最大绝对误差不大于 0.02。每个不一致项检查是否跨越接受阈值；未解释差异不能进入正式性能排名。该门槛是转换完整性要求，不是业务准确率要求。
3. 生成模型做 tokenizer 精确一致检查，比较确定性解码及原生/MNN 分类结果；JSON 中自述的概率差异单独记录，不能用它证明底层概率数值一致。
4. 量化后的标签差异、业务准确率下降与门槛翻转另报告；量化失败不删除模型的未量化组。内存装不下、算子缺失、平台无法导出分别记录原因、最小重现和退出码。
5. 使用不同候选排列验证“标签 ↔ 分数 ↔ 选项索引”，防止索引错位制造高准确率。动态长度取实测支持范围，溢出时显式回退，不偷偷截掉问题或候选。

首轮以 Q1 的受核对 MNN 包做工程烟测，再推进 J1、J2、J3、J4 的原生与转换资格；Q2/Q3 随同进入正式对比。已有预转换包用于快速烟测；正式量化消融应从同一源 revision 导出，不能混用不同上传版本解释 Q4/Q8 差异。第一轮不使用任一作者跨数据、跨硬件的宣传速度作为本项目结论。

### 4 数据集和标注

现有 `tests/data/group_buying_intent_evaluation.yaml` 包含 120 条意图样本、24 条单目标和 24 条多目标，总计 168 条。它已参与历史开发，且部分文本与模板、规则重合，因此仅做回归和管线烟测，不能作为此次唯一盲测集。

拟新建 **4,200 条合成主样本**，不使用真实用户信息：

| 子集 | 规模和划分 | 内容及评分方式 |
|---|---|---|
| 均衡意图集 | 12 类各 250 条，共 3,000；每类开发 100、盲测 150 | 单目标，含 250 条 OOS；主要指标为 1,800 条盲测的准确率、Macro-F1 和每类召回 |
| 困难集 | 6 组各 200 条，共 1,200；每组开发 80、盲测 120 | 720 条困难盲测，按下述主题分别出结果；独立多目标不强行规定唯一主意图 |
| 合计 | 开发 1,680，盲测 2,520 | 开发集内部再按家族分为提示词/工程调试 840 与校准/选阈值 840；盲测封存后不参与调参 |

六组困难样本分别覆盖：①业务与问候、团购券与优惠券、售后与通用 FAQ 的边界；②独立多目标和单目标多步骤；③错字、口语、emoji、重复标点和有损清洗；④否定、引用、转述、诱导模型改标签与伪造高置信度；⑤短句歧义、省略对象、候选实体相似；⑥多轮指代和长上下文。困难集同时保存 `gold_intent`（可为空）、`gold_is_composite`（可为空）、`expected_action`、`gold_label_set` 与合法评分掩码；无法确定的真值不用于准确率分母，但计入拒识和技术失败分析。

按“语义/生成模板家族”先划分，再生成改写，禁止同句轻微改写跨集合。执行整句规范化去重、相似家族复核，以及与审核规则、提示词正反例/边界例的污染检查；近重复家族整体移动或删除后补齐数量。主 Agent 按已确认意图边界两轮标注和复核，记录冲突裁决理由；无法裁决的样本单独报告，不让待评模型或云端教师答案直接成为人工真值。

零样本评测与领域训练分开。只有零样本/校准不能满足目标时，另建最多 2,400 条训练样本（每类 200，独立家族）；所有参与训练比较的候选使用同一训练预算，并独立命名 `模型+领域训练版本`。训练数据、训练耗时和最终全量权重大小都计入成本。NanoJev 游戏原版与团购训练版保留两行，不把训练收益归因于端侧部署。

主实验先评当前单条 query 能力；多轮扩展另建上下文输入版本，并给所有候选完全相同的脱敏上下文。当前只接收 query 的生产适配器在多轮组按真实输入限制报告能力，不能偷偷给一个候选额外历史或正确实体。

多轮样本分别保存 `query_only` 与 `shared_context` 的预期决定和评分掩码。脱离上下文无法唯一确定的输入，在 query-only 组只评分合理拒识/回退，不用依赖隐藏历史的标签判错；有共享上下文的扩展组才评分消解后的意图。两组支持数单列，不能拼接成相同输入条件的准确率。

### 5 提示词和推理控制变量

设两个明确的语义输入版本：

- **V0 当前输入**：原样复用 `build_decision_state`、YAML 全量定义、正反例和边界例、复杂度问题，以及 C2 的实际兜底提示词。用于 R0 真实基线和当前部署兼容性；无法容纳完整输入的候选记上下文受阻。
- **V1 共同紧凑输入**：由同一 YAML 定义提取 12 类简短职责、必要边界和独立目标规则，删除所有示例但不更改标签含义；C1/C3、全部端模型和重型模型均使用相同语义资料。用于公平能力比较。生成式与 typed 接口只做格式所需包装，序列化差异及 token 数全部记录。

V1 在封存前用每个实际 tokenizer 核对长度，目标不超过 1,024 总 token，并满足模型自己的候选/问题预算；Laya 的公开约束包括每问题 1,024、问题及选项 256 token，必须分别检查。不够时在调试集上统一缩短共同文本、重新审查边界，再冻结 V1。封存后长输入的溢出按真实失败和回退记分，禁止逐模型偷偷截断；V0/V1 结果不合并成同一次实验。[Laya 输入与校准限制](https://huggingface.co/convaiinnovations/laya-multilingual#limits)

其余控制变量：

| 项目 | 固定办法 |
|---|---|
| 版本 | 冻结两仓源码 commit/拟提交树、规则/模板 SHA256、MNN commit、导出工具、NDK、编译器、APK SHA256、源权重 revision 与完整部署包哈希 |
| 解码与结果 | Qwen3 主组关闭 thinking，采用受当前 MNN 版本支持的确定性 greedy，输出最小纯 JSON，`max_new_tokens=256`；超限失败计入，不能单独给某型号更多 token 后混入主组 |
| 复杂度 | 每条完成 12 选 1 及真假复杂度两项；不支持 Noul 时用 true/false 两候选 Choice，并记录协议适配版本和概率映射 |
| 重型兜底 | R0/R3/R5 复用同一实际模型、相同原提示词及配置（当前构造温度 0.1）；V1 重型能力对照另设确定性配置，不能与真实基线混称 |
| 后端和线程 | Android 主组 CPU、4 线程、batch=1；低核设备如不支持则另建配置行。线程 1/2/4/8、OpenCL 或可用 Hexagon 只做后续独立消融 |
| 缓存 | 主组关闭回答缓存、用户 KV 复用和重复 state/候选编码缓存；无法关闭的缓存明确单列。引擎编译/调度缓存与模型常驻状态单独记录 |
| 运行顺序 | 固定样本乱序种子 20261007；模型顺序按三轮轮换，云端交错成小块测试；记录日期、时间、区域、连接复用和服务实际返回版本 |
| 正文 | 分类阶段不执行工具、不检索目录、不调用 RAG、不加入模型独有的用户记忆；统一合成数据和待识别文本 |
| 错误与重试 | 单次尝试主表不隐式重试，SDK 内置重试必须关闭或明确计数；恢复实验单列。审计主比较使用内存计数，MySQL 审计开销另列消融 |

模型不能提供固定服务版本时，记录“版本不可固定”、请求时间及返回型号并保留该限制；无法把相隔多天的 alias 响应解释为严格同一模型。多候选路径、跨问题是否共享骨干和前向次数属于被测模型机制，记录真实计算量，不用“只有一个 HTTP 请求”代替“只有一次计算”。

### 6 观测指标和计算口径

#### 6.1 识别质量与拒识

| 指标 | 计算及用途 |
|---|---|
| 总体准确率、Macro-F1、每类 Precision/Recall/F1、混淆矩阵 | 在有唯一标签的盲测子集评分；OOS 同样是第 12 类，不能删除难样本 |
| 全任务成功率 | 标签和复杂度均正确且按期返回的次数 / 有双真值样本总数；与各自正确率并列 |
| 复杂度准确率、二分类 Macro-F1、复合漏判率/误判率 | 特别关注“购买多步骤误判复合”和“退款同时投诉漏判复合” |
| OOS 召回与误接率 | OOS 真值被判业务的比例，及被本地直接接受为业务的比例；分别报告，不能用总准确率掩盖 |
| 覆盖率与接受错误率 | 本地直接接受数 / 全样本数；直接接受但意图或复杂度错误数 / 具有相应真值的接受数；另报拒识的正确业务比例 |
| 规则命中/规则未命中子集 | 全体、精确命中和模型实际承担的未命中子集分别出结果；所有模型使用同一子集划分 |
| 格式成功率与技术失败率 | 非法枚举、JSON 解析失败、缺字段、NaN、概率异常、模型缺失、OOM、超时、取消、服务错误逐项计数 |
| 概率校准 | 真概率向量计算多类 Brier（不除以类数）、NLL（下限裁剪 1e-12）、15 个等宽桶的概率 ECE；接口独立 confidence 另画可靠性图 |
| 稳定性 | 三轮预测一致率、候选位置扰动后的标签翻转率、重启前后结果差异 |

置信度不具有跨模型天然可比性。决策 API 的 confidence、概率最大值、pointer 分数、Qwen 自述 confidence 必须保存各自来源；不能把它们直接当作同一校准概率。Qwen JSON 自述分布可研究其可靠性，但必须标为“自述分数”；若底层无法取得可靠的候选概率，不填概率 Brier/NLL，记“不适用”，也不伪造 logits。候选序列对数似然评分可以另作 Qwen 判别消融，计入全部 12 类及复杂度评分计算量，不能称为现成专用决策模型。

纯规则未命中和模型拒识是 `needs_fallback`，不是业务标签 `out_of_scope`。技术失败导致的最终兜底必须另标 `technical_failure`；对 OOS 样本恰好返回兜底文字也不算模型识别正确。多目标样本只评分有真值的复杂度/集合，不能人为挑一个主标签提高分数。

#### 6.2 耗时与完整链路

用 Android 单调时钟测客户端时间，用同进程单调时钟测各本地阶段；不同设备时钟不直接相减。云端公开的 `latency_ms` 单列为服务自报模型时间，不能与端侧从分词到解析的总时间直接比较。[阿里响应耗时字段](https://help.aliyun.com/zh/model-studio/decision-model-api)

| 指标 | 起止与统计 |
|---|---|
| 部署准备时间 | 下载、校验、转换、首安装分别记录；下载耗时随网络变化，单独于每请求延时 |
| 加载时间及首次识别 | 进程启动/模型初始化、首条请求分开；10 次进程冷启。系统文件缓存未清除必须注明，不能称存储完全冷启动 |
| 本地单条延时 | 规范化/模板构造 → 分词 → 张量准备/JNI → prefill 或决策前向 → decode（如有）→ 后处理/校准/解析 → 完整合法决定 |
| 云端调用延时 | 后端从发起至收齐合法决定的墙钟时间，含排队、连接和传输；同时记录服务自报耗时和重试数 |
| 用户分类端到端延时 | Android 送出识别任务至得到完整合法意图及复杂度决定；R3 必须包括失败的本地尝试、排队、远端兜底及解析 |
| 分位数 | 各自均值、P50/P90/P95/P99、最大值与支持数；小样本 P99 明确标记不稳定；成功延时与全部尝试截止时间分别报告 |
| 本地生成辅助指标 | 首 token、prefill token/s、decode token/s、输出 token 数；专用决策模型无 decode，记不适用，不填 0 后排名 |
| 超时与负载 | 主服务预算 5 秒：同时报告成功率和耗时截尾；不只保留成功快样本。单设备并发 1/2/4，队列等待、吞吐和取消率单独测 |

R3 的真实平均延时等于逐请求总时间的均值。可用 `T规则 + T端模型 + I回退×T原后端链路 + T传输/解析` 对逐请求阶段解释，但不把独立组平均数或 P95 相加当作端到端实测；共同兜底变慢同样必须进入结果。

#### 6.3 模型体积和设备资源

| 指标 | 记录方法与边界 |
|---|---|
| 参数量 | 模型卡标称及实际参数统计分别记录；LoRA 只报适配器参数不能当总量 |
| 完整部署包大小 | MNN 图、权重、tokenizer、embedding、决策头、校准/配置逐项实际字节及总量；记录精度/量化方法、block、对称性和未量化部分 |
| 下载与安装体积 | 压缩传输字节、解压后模型字节、APK 增量、MNN/JNI 各 ABI 库增量、设备安装后数据增量、首次缓存增量分别测 |
| 峰值及常驻内存 | 用 `dumpsys meminfo`/受支持的进程采样报告进程 PSS、RSS、native heap、加载峰值、推理峰值和卸载后的恢复；注明采样间隔及短峰值可能漏采 |
| CPU/GPU 和界面影响 | Perfetto 或适用工具记录 CPU 时间/利用率、可用 GPU 指标、主线程阻塞、卡顿、ANR、崩溃；不同工具定义不混用 |
| 真机能耗 | 固定请求数测 J/请求、持续功率和电量变化；优先设备支持的电源轨或校准外部仪表，扣同条件空闲基线。只有电池百分比时作为低分辨率辅助观察 |
| 真机温升与降频 | 相同环境、初始温度与电量，记录电池/可读 SoC 温度和 thermal status；30 分钟负载按 5 分钟窗口报告 P95 变化及降频 |
| 工程成本 | 转换/编译耗时、适配代码范围、缺算子、单模型回滚及更新、许可条件和构建产物复现性 |

云 API 的远端权重体积和远端内存若不可知，填“不可观测”；Android 模型文件增量可以为 0，但客户端/通信依赖仍有大小。标称 `参数量×位宽÷8` 只作为权重理论估算，不能替代完整模型包实测。Kev 必须包含基座、LoRA 合并后权重和 head；NanoJev/Laya 必须包含完整决策部分，不能只报小 head 的体积。

#### 6.4 网络、成本和回退

记录每条云快层/重型实际调用次数、每千次输入云请求数、请求/响应字节、input/output token、重试与区域。按实验当天实际计费单价和账单算每千次成本；免费期记录“当前实际 0”及收费后的敏感性，不把临时免费写为永久成本优势。端模型仅报告端侧计算/分发成本，不把模型文件下载成本遗漏。

网络主组为固定 Wi-Fi 及受控正常网络；消融设基础环境外额外 RTT 100 ms、上下行 5 Mbps、丢包 1%，并另设完全断网。记录整形工具、作用范围、实测 RTT/带宽；不得直接改用户全机网络。C1/C3/C2 从 Android 经同一后端调用，密钥不进 APK。桌面参考推理与同机回环不能冒充真实云网络结果。

### 7 模拟器和真机分工

| 环境 | 可以验收 | 不能据此下结论 |
|---|---|---|
| 桌面原生及桌面 MNN | 模型输出、导出一致性、包体、数据管线 | Android 已本地部署或手机耗时/能耗 |
| Android 模拟器 | 在 App 内加载 MNN、完整推理、JNI/枚举/复杂度、断网分类、回退、取消、崩溃及自身进程内存 | 手机芯片速度、手机发热、耗电、真实 NPU 收益 |
| arm64 真机 | 同 APK 源码版本对应产物的质量、冷暖启动、完整延时、内存、能耗、持续负载 | 只测一款手机就宣称全部设备兼容 |

模拟器记录宿主 CPU/RAM、虚拟核心/RAM、系统镜像/API、ABI 和加速方式。若为 `x86_64`，使用相应 MNN/JNI 原生库；真机按实际 ABI 编译。模型是否能共用由格式和算子能力验证，不能依赖 ARM 转译作为默认性能路径。[Android ABI](https://developer.android.com/ndk/guides/abis)、[模拟器硬件加速](https://developer.android.com/studio/run/emulator-acceleration)

先跑模拟器 CPU，真机至少覆盖一台中端和一台高端 arm64 设备，并在报告写清具体型号、SoC、Android 版本、RAM、可读 thermal 信息。缺少某档设备，保留未测标记，不阻塞模拟器功能实验。真机 OpenCL/Hexagon 只有设备、驱动、MNN 固定版本和模型图实际支持时才加入；明确记录混合 CPU 回退。不得因模拟器显示有 GPU 就假定移动计算后端可用。

真机主组固定室温 24±2℃、起始电量 60±5%、亮度 50%、屏幕开启及相同网络/后台应用条件；冷却至电池温度不高于 35℃且热状态稳定后开始下一轮。实际条件无法满足时记录偏差、分开结果，不强行并入主组。能耗测量时固定充电状态和仪表方案，USB 充电不能当作正常电池放电条件。主 Agent 独占实验设备与服务窗口，避免其他构建或任务改变负载。

### 8 执行顺序和冻结验收

所有步骤由同一主 Agent 顺序执行。表中的通过条件必须在对应实验运行前冻结；遇到修复退出冻结阶段，更新版本，再重跑受影响步骤。完成一次构建或脚本自测不等于完成模型在线/设备测量。

| 步骤 | 实验编号与动作 | 通过条件 | 必留证据 | 当前状态 |
|---|---|---|---|---|
| E01 | `EDGE-01` 固定模型注册表、源码和环境 | 每组有来源、基座/权重/代码匹配版本、许可、预期完整结构及可用性；正式基线未变 | manifests、源码/配置哈希、设备规格、命令和退出码 | 未运行 |
| E02 | `EDGE-02` 标注、去污染、冻结 V0/V1 与数据 | 4,200 条划分可复算，家族不跨集合；双任务掩码完整，所有 tokenizer 预算检查完成 | 数据 SHA、家族/去重报告、标注复核、各模型 token 分布 | 未运行 |
| E03 | `EDGE-03` 原生和 MNN 转换资格 | 每个 Q/J 候选完成或明确受阻，200 条一致性满足第 3 节；无法完整迁移不冒称原模型 | 导出日志、图/权重哈希、张量/标签差异、缺算子或资源证据 | 未运行 |
| E04 | `EDGE-04` 模拟器本地与故障链路 | 每个合格候选真实 App 本地推理；断网仍本地完成；低置信度/异常转原基线；无 ASR/业务写操作 | 对应 APK 哈希、ADB ABI、脱敏分类 trace、联网调用计数、异常和取消结果 | 未运行 |
| E05 | `EDGE-05` 开发集校准与门槛选择 | 只在开发集调参；记录原始与校准分数，冻结模型各自接受门槛；没有满足风险目标的解也如实保留 | 校准模型、阈值曲线、选择依据、冻结 manifest | 未运行 |
| E06 | `EDGE-06` 模型与完整路由盲测 | C/Q/J 资格状态完整；2,520 条三轮，每轮先 20 次预热且不进质量分母；可复算全部失败与子集指标 | 三轮逐条 JSONL、统一指标、混淆矩阵、成对统计；不可用组记录受阻 | 未运行 |
| E07 | `EDGE-07` 真机资源与网络 | 每可用档/模型 10 次冷启、固定 300 条暖测三轮；正常/弱网/断网各自列；指标无跨设备混排 | 设备/网络 manifest、PSS/RSS/Perfetto、体积清单及分类阶段耗时 | 未运行 |
| E08 | `EDGE-08` 持续负载及并发 | 真机 30 分钟固定到达率 0.2 请求/秒（360 次）三轮；另 10 分钟饱和测试；并发 1/2/4 队列及超时完整 | 5 分钟窗口质量/延时/温度/功率、排队/取消/失败原始指标 | 未运行 |
| E09 | `EDGE-09` 量化、提示词、缓存等消融 | 每次只改变指定因素，其他冻结；主效应与因素交互分开解释；原结果保留 | 消融配置 diff、逐项结果、失败/修复及复验 | 未运行 |
| E10 | `EDGE-10` 汇总和按步骤验收 | 结果可重算、源码/导出/APK 隔离快照可构建；结论区分质量、运行、构建及性能，未测项明确 | 单独验收报告、精确提交号、构建日志、模型选择与遗留清单 | 未运行 |

模型筛选可以通过资格和开发集决定后续资源投入，但盲测公布前不能删除质量差、OOM 或无法转换的候选行。真机资源阶段至少复测 Q1 与合格的各专用决策路线；其余候选先根据开发集与设备内存资格确定，记录预先固定的筛选规则。

主实验优先回答“是否值得部署”，消融再回答“为什么”：规则开/关、V0/V1、Q4/Q8/未量化、CPU 线程、可用 GPU/Hexagon、缓存开/关、思考开/关、复杂度同请求/分请求、校准前/后、冷启/常驻，以及零样本/领域训练。全量笛卡尔积成本过高，先完成主矩阵，再对合格候选逐因素测量；不同输入版本、训练数据或硬件结果不得混在一个排名。

### 9 校准、统计和模型选型条件

先报告统一原始阈值 0.80/0.10 的诊断结果，再做共同风险目标下的比较。对于具有真实向量的模型，在校准集拟合温度；对独立 confidence/自述分数可拟合“决定正确”的校准映射，必须标明它与 12 类概率分布的区别。开发校准子集内部按家族拆成拟合 420、选阈值 420；少样本时只做低参数温度/逻辑映射，避免过拟合。

在选阈值子集预先网格扫描意图及复杂度置信度 0.50 至 0.99（步长 0.01）、分差 0 至 0.30（步长 0.05），可先固定分差再一维扫描以控制比较量。以意图和复杂度共同接受为准，选满足“接受错误率 95% Wilson 上界 ≤1%”时覆盖率最高的配置，并固定平局优先较高门槛。样本不足以证明该上界时标为“风险证据不足”，不能把 0 错误当作 0 风险；没有可行点则保留低覆盖或全部回退结果。对 5% 风险另画辅助曲线，不替代 1% 主目标。

盲测在固定样本上成对比较，三轮同样本不当作三倍独立质量样本。主表质量按首轮，后两轮展示稳定性及逐样本投票的辅助结果；若云服务随机性明显，报告三轮范围。按语义家族成对 bootstrap 10,000 次给准确率、Macro-F1、覆盖率和完整延时差的 95% 区间；二元预测差异用 McNemar 作为辅助，并对同族候选的多重比较做 Holm 校正。时延重复运行以运行块/家族分层重采样，不把同一请求的三次计时当独立业务用户。

以下是**拟定选型门槛**，执行前冻结，不能实验后按照某模型表现降低标准：

| 维度 | 拟定门槛 | 不满足时的解释 |
|---|---|---|
| 转换及功能 | 第 3 节一致性通过，完整双任务；无泄密、业务写操作、未解释标签错位或端模型故障阻断兜底 | 暂不进入端侧排名，保留原因和参考质量 |
| 完整链路质量 | R3 相对 R0 的意图准确率和 Macro-F1 差值 95% 区间下界均 ≥−1 个百分点；复杂度 Macro-F1 同样 ≥−1 点 | 不证明质量非劣，继续研究或保留纯云基线 |
| 接受安全 | 盲测本地接受错误率 95% Wilson 上界 ≤1%；OOS 直接误接率不高于基线，单独列分子/分母和区间 | 高置信度错误不可由总体准确率掩盖 |
| 覆盖和耗时 | 规则未命中样本的端模型接受覆盖率 ≥50%；同设备同网络下 R3 完整 P95 至少下降 20%，且端模型常驻 P95 ≤500 ms | 仅能跑或仅部分样本快，不足以支持优先部署 |
| 存储和内存 | 完整模型包 ≤1 GiB、运行库/APK 增量 ≤50 MiB、相对无模型 App 峰值 PSS 增量 ≤1.5 GiB | 记录适用设备档；超过门槛可留作高资源质量对照 |
| 持续负载 | 30 分钟无崩溃/ANR/OOM；末 5 分钟相对首个稳定 5 分钟 P95 增长 ≤25%；报告功耗、温度和实际 thermal 限制 | 若没有能耗/温度可读证据，只能判稳定性，不能判省电或不发热 |
| 云成本 | 正常网络下每千次云调用量至少减少 50%，同时满足以上质量门槛；精确报告重型调用是否反而增加 | 本地错误先花时间再触发兜底可能抵消收益 |

质量差值区间宽于 1 点时，结果为“不确定”，不是通过；可预先另立扩样版本，不能看完失败样本后只补容易样本。罕见误接的样本量也需匹配 1% 风险目标，关键业务/OOS 子集证据不足要单列。模型有不同成本和风险优势时呈现质量、P95、覆盖、内存、大小的 Pareto 图，不凭未经约定的加权总分宣布唯一最优。

### 10 结果文件、运行命令及资源预算

所有模型、构建、下载和导出缓存放在 D 盘实验目录，例如 `D:/ai-edge/intent-mnn/`；配置实验进程的下载缓存和临时目录到该路径。执行前测 D 盘余量，按“源权重＋参考精度产物＋量化产物＋导出中间文件＋编译缓存”的实际峰值制定预算，首轮逐模型下载/转换，保留哈希与转换证据后再按保留策略处理可再生成文件。不要仅按 Q4 文件大小估算磁盘需求，也不删除既有模型或清空用户缓存。

安全逐条结果建议位于 `tests/results/intent-edge-mnn/实验编号/`，私有环境和原始服务回包仅进入忽略目录 `.runtime/intent-edge-mnn/`。公共汇总只使用合成输入，字段至少包括：

| 层级 | 必需字段 |
|---|---|
| manifest | 实验/输入/数据/模型版本、source revision、MNN commit、完整包 SHA、导出参数、硬件/ABI、线程/后端、缓存、网络、源码及 APK SHA |
| 样本结果 | sample_id、family_id、split、评分掩码、gold/predicted intent/composite、raw/calibrated score 来源、accepted、source、fallback_reason、技术失败和取消状态 |
| 性能 | load/tokenize/prepare/prefill/forward/decode/postprocess/queue/fallback/client_total_ms、实际尝试次数、候选数和 token 数；不适用阶段用 null |
| 汇总 | 支持数、失败与技术成功数、全体/未命中/困难子集指标、统计区间、体积、PSS/RSS、功耗/温度来源及受阻项 |

可复用的现有基线命令如下；它仅跑历史 168 条完整后端路由，不包含本节新矩阵，**本次未执行**：

```powershell
& 'C:/Users/caid0/anaconda3/envs/pinnT/python.exe' tests/evaluate_group_buying_intents.py --output tests/results/intent-edge-mnn/EDGE-00-legacy/baseline.json
```

后续必须新增的能力为模型注册/完整转换、数据去污染和分层抽样、Android MNN 测量入口、统一矩阵运行及结果重算；目前没有声称这些脚本已经存在。实施时每个 EDGE 记录实际可复现命令、工作目录、环境版本、退出码和安全结果路径。MNN 官方 `llm_bench` 仅作为生成式引擎辅助压测，不能替代真实意图请求及双任务测量。

质量主矩阵每个合格模型至少 2,520×3＝7,560 次双任务识别；每个模型/设备资源暖测 300×3＝900 次，持续固定到达负载 360×3＝1,080 次，另有冷启和饱和组。云调用预算包含直接模型比较、完整路由、失败重试和重型回退；R3 每条可能包含多个云调用，不能把输入条数当收费请求数。先用 168 条烟测与开发集定位工程问题，再冻结运行盲测，避免不合格转换耗掉全部资源。

交付三份可读主表：①模型自身识别质量和 MNN 转换状态；②R0/R3 在相同环境下完整延时、质量、回退与云成本；③每设备的完整包体、内存、能耗及持续负载。图表至少包含混淆矩阵、接受风险与覆盖曲线、完整延时分布、体积/质量/延时 Pareto 图和真机持续温度/延时曲线。无法取得的指标注明不可观测，所有不适用阶段保留 null。

### 11 本次设计交付记录

前置提交：`2f38c10637dd3c10060174474244d3547427c16e`。文件范围仅为本节及对应文档验收报告；已有 AGENTS、UI 规格、Chroma 数据库和未跟踪文件均保留。本次只读取项目源码、配置、已有模型来源资料和官方公开文档，没有运行任何分类服务请求、下载权重、转换模型、安装 APK 或改变设备。

设计的关键结论是：必须同时比较云端专用决策、端侧生成式千问、千问骨干专用决策及非千问多语言决策；MNN 转换完整性、完整双任务、固定风险下覆盖与完整链路延时是进入选型的必要证据。此结论是实验方法选择，不代表任何候选已经优于当前方案。E01 至 E10 全部未运行，准确率、耗时、体积、内存和能耗均尚无本实验实测值。

## 退款恢复轮次问候分流回归（REFUND-GREETING-20261008）

- 目的：修复退款等待选券、原因或确认时，新的问候被旧任务吞掉或写成退款原因。用户确认的规则为：结束旧退款流程，正常回应问候，后续消息不恢复旧退款。
- 前置：Agent提交c55e5a3；Android进度展示修复fbe6baf。本轮只改RunEngine恢复分流及测试，不改意图分类规则、模型阈值、复合任务、Spring协议或Android业务逻辑。
- 方法：暂停中的单目标退款自由文本重新经过原三层分类器；只有非复合greeting取消原run。精确候选和Spring可信确认绕过此分类；已有写入不确定、终态和显式取消约束优先。没有新增关键词、子串或前缀分类规则。
- 输出：原协议run_completed/status=cancelled，文案为“你好，我是饭搭子助手。已结束本次退款流程。”；旧Android DTO维持COMPLETED并以nextAction=cancelled区分取消。真实网关验证下一次消息分配不同runId。
- 失败基线：pytest tests/test_refund_greeting.py -q，修复前5失败、2通过；三个等待点及重建引擎均未重新识别问候，保留原失败记录。
- 运行命令：python -m pytest tests/test_refund_greeting.py tests/test_agent_service_api.py tests/test_agent_service_reads.py tests/test_agent_service_dag.py tests/test_after_sale_workflow.py tests/test_purchase_workflow.py tests/test_compare_context.py tests/test_group_buying_read_tools.py -q。
- 开发自测结果：58通过，退出0。新用例覆盖三个等待点、进程重建、含问候字样的真实退款原因、精确选券与可信确认、写入结果不确定；不是分类准确率评测或耗时对比。
- 在线控制：本轮新建随机开发账号，经真实报价和模拟支付取得一张券；真实Spring18081及新Agent8091。三个阶段各验证问候取消、无工具调用、后续新run，券事实前后相同，未确认退款。API脚本及脱敏结果位于Android工作区.scratch/refund-greeting-ending/，凭据仅放私有忽略文件。
- Android路径：maestro/refund-greeting-ending.yaml覆盖三个等待阶段及取消后的普通问候；共用flows/refund-greeting-send.yaml和flows/refund-greeting-phase.yaml。模拟器为独立emulator-5570，既有实验模拟器不变。实际执行和独立验收另行记录，不将本段开发自测替代独立验收结论。
- 结论范围：普通退款补充信息多一次意图判别，以换取新问候不再被补槽消费；不宣称任意闲聊、其他业务意图切换或复合退款的中断设计已经完成。未改动千级规则人工审批状态。

## 无定位推荐与退款资格说明回归（CHAT-LOCATION-20261008）

- 目的：用户要求无定位仍推荐真实餐厅，并核查有团购券却没有可退候选的回复。
- 前置：Agent 37cab31；手机仓库8c666d2。真机核查发现已有退款申请时canRefund=false，券详情实际提供查看进度；未改变业务资格、删除申请或产生新交易。
- 根因：单目标门店推荐强制追问城市，旧恢复轮将整句补充直接存入cityCode；工具契约也要求cityCode，尽管Spring目录已支持城市缺省。
- 修复：权威契约及受控副本令城市可选，同步摘要；单目标无城市搜索使用后端RECOMMENDED排序并展示首家真实门店，文案明确未定位、不按距离排序。已知城市保持原筛选，空目录保持真实空态；旧城市等待轮重新抽取明确条件。复合任务及套餐范围追问不在本轮扩展范围。
- 退款提示：有券但canRefund均为false时说明有券、引导进入券详情核对资格或已有申请；不能仅凭canRefund=false猜测已退款、已核销或具体拒绝原因。可退券仍正常列出。
- 红灯：tests/test_store_without_location.py初次6失败、1通过。状态机及相关流程37项通过；扩大工具边界和契约检查147通过、1失败（摘要遗漏），同步manifest/source.sha256后契约34项复验通过，失败日志保留。
- Java验证：隔离HEAD加本轮契约/测试执行AgentContractSchemaTest，6项失败/错误/跳过均0，mvn test package退出0。没有将脏工作区其他后端改动带入。
- 真实API：已有测试账号无定位得到1张真实目录门店卡；该账号的可退款券仍进入选券，随后显式取消；前后券事实不变。未使用静态门店或创建退款申请。
- 命令：python -m pytest tests/test_store_without_location.py tests/test_agent_service_reads.py tests/test_refund_greeting.py tests/test_agent_service_api.py tests/test_agent_service_dag.py tests/test_group_buying_read_tools.py tests/test_cross_repo_contracts.py tests/test_spring_tool_client.py tests/test_after_sale_workflow.py tests/test_purchase_workflow.py tests/test_compare_context.py -q；MOBILE_PROJECT_ROOT指向手机契约权威仓库。
- Android无生产代码变化；新增maestro/chat-store-without-location.yaml及flows/store-without-location.yaml，覆盖登录→无定位推荐→真实详情→返回→退款选券→取消。实际执行和独立验收见Android工作区.scratch/chat-voucher-recommendation，不以本文开发自测代替独立结论。
- 真机当前界面已只读核查；自动审批拒绝真机Maestro操作（引用此前模拟器限制），未绕过，改在独立5570执行验收。原真机、5560及所有失败证据保留。
- 最终开发复验：规范契约为仓库要求的LF并刷新摘要后，完整上述命令148项通过（29.16秒），双仓比对未跳过。Java契约6项通过；Windows运行中JAR重命名失败后，仅停止本任务进程，用独立运行副本重新打包并恢复服务，打包退出0。Android assembleDebug退出0，APK保持此前已验收摘要。


## IR13-B2-MERGE：master 集成在线冒烟（2026-10-10）

- 目的：确认未扩样 B2 的十三类单标签配置在本次基于两仓 master 的集成分支仍可真实调用两层模型，记录本轮分类耗时和实际误判；此项不重新选择 A/B，也不替代历史 IR13R2 的 360 条盲测。
- 前置与控制变量：Agent 分支 `codex/refactor-intent13-b2-integration` 从 master `2904033a364f7d3ead1cc223285b711647cf8801` 派生；模板版本 `group-buying-intent13-goals-v3`，SHA256 `ea2a2c0e00f2d7a41893a889d94bde27a860a9175f843b42143f423d19299178`；阈值仍为置信度 0.80、分差 0.10。使用真实 `decision-model-preview` 与原重型模型、正式本地规则审批门槛，单进程单并发、固定类别顺序；本次分类样本不写 MySQL 审计，审计和 Spring 链路另行验收。
- 数据与规模：从 `tests/fixtures/intent13-r2-heldout.yaml` 每类固定取首条，共 13 条合成留出原文（12 个普通标签各 1 条，`composite` 1 条）；数据 SHA256 `60822ee1824e82feea480bf890e6477ff60289e7e651d22b3231089a1b8a199c`。该子集仅用于在线冒烟，不按结果重新抽样，也不足以估计十三类总体准确率。
- 运行：在 Agent 集成工作树用项目 Python 执行 `.runtime/intent13-b2-master/online_smoke_13.py`，模型凭据仅从既有私有环境文件读取；安全逐条结果保存在忽略目录 `tests/results/intent13-b2-master/online-smoke-13.json`，原始日志留在 `.runtime/intent13-b2-master/online-smoke-13.log`。运行退出码 0，未提交原文、密钥或完整模型回包。
- 关键结果：12/13 标签与冻结预期一致，技术失败 0；`SMOKE13-09` 的 `refund_after_sale` 被快模型高置信度判为 `out_of_scope`，属于已接受但需后续优化的 B2 分类限制，不作为正确结果。11/13 请求进入重型兜底，2/13 由快模型接受；本轮没有审批通过的本地规则命中。分类外置耗时平均 5852.6 ms、P50 5503.6 ms、P95 15001.4 ms（13 条、最近秩分位数，包含模型网络等待）。
- 追加端到端链路测量：同一冻结留出集的 12 个普通标签各取首条，经 Spring 公共接口、隔离空订单账号、每条新 session 串行运行 `.runtime/intent13-b2-master/spring_thirteen_matrix.py`；`composite` 另由真实双写与只读 DAG 验证。控制变量为同一双服务、同一业务库和测试账号；本次包含网关、路由、补槽或工具耗时，不与上述纯分类 13 条横向比较。退出码 0，11/12 预期标签一致，退款状态 `refund_after_sale` 再次被判 `out_of_scope`，0 技术异常、0 未确认写入。整轮平均 10748.3 ms、P50 10112.9 ms、P95 19753.3 ms（12 条）。安全逐条结果保留 `.runtime/intent13-b2-master/spring-thirteen-matrix.json`。
- 追加 Android 同机展示与时延：最终隔离快照 APK（SHA256 `F5912415...72DB3`）在 `emulator-5560` 对同一十二类固定首条分别新建会话，四组 Maestro 流程全部退出码 0，12 条均有 `intent_decided` 与终态，11/12 预期标签一致，退款状态仍被判范围外；逐条 runId、traceId、截图和毫秒值见 `docs/verification/intent13-b2-master/android-label-matrix-summary.json`。Spring 接收消息到首进度平均 93.9 ms、P50 61.2 ms、P95 162.7 ms；到终态平均 10032.4 ms、P50 10552.9 ms、P95 14587.3 ms（n=12，同机串行、实际缓存条件）。它与纯分类冒烟、Spring 公共接口整轮各为不同测量口径；没有预设达标阈值，不用小样本声称整体性能达标。
- 结论与当前方案影响：单标签输出、低置信度重型兜底在集成分支可在线运行；本轮小样本暴露退款误判与重型调用比例高，维持用户决定的 B2 架构，并把准确率和时延优化留到独立实验。历史 B2 的 337/360（93.61%）、平均分类 4.488 秒来自另一批输入与运行环境，不能与本轮 12/13 和 5.853 秒直接相减或宣称性能改善。Android 实际界面、Spring 网关和 DAG 验收结果以本轮独立报告为准。

- IR13-B2-MERGE 合入闭合（2026-10-10）：用户本轮明确同意后，Agent 固定来源 `81a0874` 合入 master `73ce5c6`，手机固定来源 `55ea95a` 合入 master `c4c3b16`，两仓合并树均与批准来源一致。合并后实跑 Agent 610 通过/20 跳过、compileall 通过；Spring 202 项全部通过、package 成功。Android 产品与精确验收快照无差异，复用 387 单测、lint、最终 APK 构建与 Maestro 证据；未重新运行准确率或耗时实验，以上 13/12 条实测结果和限制保持原事实。双服务探针 200，共享旧任务仍未收尾，实际部署未切换。完整前后 SHA、命令、日志和 APK 摘要见 `docs/verification/intent13-b2-master/2026-10-10-integration-report.md`。

## CC05-BUDGET-R1：合成窗口与中层阈值边界（2026-10-10）

- 目的：验证完整序列化预算、硬上限与原文大结果一行规则，不选择意图或指代阈值。
- 控制变量：同一版本 7 合成快照、query 用途、utf8-bytes-upper-bound-r1、合成模型 synthetic-test；窗口 20,000，输出 200、包装 20、瞬时 100、安全 32，近期两轮。非线上模型窗口，profiles 仍为空。
- 数据规模与测试内容：正文 255/256/257 字节三例；另测阈值 40 的三个边界、中英混排/表情、超长原句、未闭合工具组、关键纠正、必要取证与十一用途。
- 运行命令：python -m pytest tests/test_context_budget.py tests/test_context_layers.py tests/test_conversation_settings.py -q；边界探针直接调用冻结 build_view，原始 JSON 位于 .runtime/context-coreference/cc05-budget-probe.json，精确源码见 cc05-freeze.json。
- 实测结果：三例完整请求加预留为 2643/2644/2505 额度；255/256 不省略，257 使用一行标识；模型调用均为 0。最终精确隔离组合测试 136 passed、无 skip、15.53 秒，含真实 MySQL，不把 pytest 总时间当 P95。
- 结论及影响：维持首轮合成阈值 256，确认等号行为及完整请求硬上限；不同目的/模型须独立配置。未完成在线测量：真实 tokenizer、部署模型窗口、线上最优阈值、模型质量及性能；此结果不能用于启用生产模型路径或声称 token 成本下降。

## CC08-COREFERENCE-R1/R2：候选内影子解析（2026-10-11）

- 目的：在已有候选内解析指代，验证一次调用、严格输出校验和质量启用门槛，不能选择意图或授予工具权限。
- 版本/控制：原十三类意图/0.80 与 0.10 阈值/17 工具不变；固定 qwen-plus-2025-12-01、temperature=0、enable_thinking=false、JSON 输出、confidence 信号阈值 0.98，完整请求字节上界加模板/输出/安全/瞬时预留。合成语料 40 校准、120 留出，所有预期摘要不改。r1/r2 策略及提示摘要见 `docs/verification/context-coreference/cc08-policy-r1.json`、`cc08-policy-r2.json`。
- 测试/命令：`python tests/run_context_coreference_evaluation.py --split calibration --mode shadow --online --concurrency 1 --env-file <私有环境路径> --config config/context_coreference_evaluation.yaml --output tests/results/cc08-calibration-r6.json`；r1 原留出使用先前 r1 freeze，r2 修复后同一集明确加 `--heldout-role diagnostic_replay --freeze docs/verification/context-coreference/cc08-policy-r2.json`。逐例结果、十三类明细、分母和 Wilson 区间保留四份结果 JSON；只发合成公开信息，不调用业务工具。
- 校准结果：r5 并发 3，16/16 模型请求成功，准确 8/8、覆盖 2/4、必要澄清 6/6、危险 0，输入/输出 22,916/1,419 tokens。r6 规则安全修复后并发 1，15/15 成功，指标仍 8/8、2/4、6/6、危险 0，21,418/1,394 tokens，所有真实 prompt_tokens 在完整字节预估上界内。
- 原留出 r1：120 场景，53 次调用尝试仅 5 响应成功、45 TLS ConnectError、3 超时；16/20 正确、覆盖 10/14、必要澄清 9/11、危险 1，tokens 7,065/436。未完成完整在线测量；错误和降级计入原系统结果，不冒充全量真实模型质量。另保留入口私有环境路径/闭包错误等首次失败，零 tokens 不算测量成功。
- 修复及诊断 r2：新增两项安全断言实际失败后修复，防序数截断跨类型及多列表焦点抢占。120 场景、48/48 请求成功；正确 16/18=88.89%（95% 区间 67.20%–96.90%）、覆盖 10/14=71.43%、必要澄清 10/11=90.91%、候选召回 14/14、无谓澄清 40/109、危险 0。tokens 67,722/4,470。两项未有隐式金标且不含完整 ID 的绑定保守计非正确，FAQ 多帮助段歧义尚未覆盖。安全修复使用了原留出发现的问题，因此此轮只能作诊断回归，不能称新未见准确率或与 r1 直接宣称模型提升。
- 结论/影响：模型自动绑定不满足 98%/80%/95% 门槛，保持影子且明确阻塞。CC-08 代码和安全隔离快照 229 passed、compileall 通过，任务不整体标质量通过；后续 CC-09 接口可在关闭/影子条件开发，CC-10 必须保留阻塞和首次失败，不用拒绝全部或重写金标换达标。适用性能未测，评测并发不当作业务吞吐结论。

## CC09-CONTEXT-INPUT-R1：调用包装与类内目的提示版本（2026-10-11）

- 目的：接入固定上下文会话，保持原句整句规则、十三类单问题、原阈值及十七工具；一次槽位模型同时提出目的、槽位与限制候选，避免另增目的模型调用。
- 版本变化：`context-intent13-r1` 的快/重分类使用同版快照并分别核算完整包装；新增 `ModelExtractor.interpret` 的八字段解释信封、逐目标 Planner intent/purpose、按用途回复以及异步摘要触发。确定性解析从 CC-08 r2 更新为 r3，排除页码、日期、轮次等序数截断；原金标、阈值和 B2 模板保持不变。门店/套餐公开评价仍可查询，发布及本人评价专用检索明确能力缺口。
- 控制变量与数据：合成公开对象、真实任务独占 MySQL 8.0.45/13316；分类/解释/Spring 边界替身与真实 SDK 本地传输分别标注。新增测试核对原句/页面/绑定冲突、查询零准备/写入、预算口径、停点、纠正旧确认、目标授权链、两次确认、恢复不重执和公开事件来源。
- 运行命令：`python -m pytest tests -q --basetemp=<任务独占目录>`；首次开发全量 894 passed/21 skipped、98.46 秒，运行期间仍有后续开发，因此不作精确树验收。独占 MySQL 真实执行 005 审计追加迁移并回读原句/版本引用 1 passed；真实 TypeSafe SDK 本地 HTTP 传输的路由组 7 passed，确认完整正文在计量内，不称在线调用。
- 首次失败与修复：并行事件序号冲突、澄清自增版本、预算错误被吞成范围外、购买夹具缺金额字段、比较额外抽槽/漏回复预算、复合节点阶段污染、正文/数量未取原目标、跨目标准备授权以及复合纠正夹带旧确认均保留失败日志。默认开关关闭，模型自动绑定启用被质量门槛拒绝。
- **未完成在线测量**：新包装下的真实十三类意图、purpose、绑定质量、token、延迟与端到端吞吐尚待 CC-10；不得沿用 B2 或 CC-08 r2 的准确率/耗时作为本版结果。开发 pytest 用时不是业务 P95，替身门控通过也不代表模型语义准确。CC-08 质量阻塞继续保留，不能启用模型自动绑定或据此宣称整体交付完成。

## CC08-CALIBRATION-R7-DIAGNOSTIC（2026-10-11）

目的：在CC-09之后定位旧校准集漏绑定和结构拒绝，不使用留出反调。控制变量：旧40校准场景、原金标、阈值0.98、固定qwen-plus-2025-12-01、串行直连、每例至多一次HTTP、无工具；确定性解析为CC-09提交中的r3，因此不与旧r2直接冒称同版比较。命令：`python .runtime/context-coreference/diagnose_cc08_validation.py`，退出0。

实测：40场景，15次模型请求均成功；准确率8/8=100%，明确覆盖2/4=50%，必要澄清6/6=100%，unsafe=0；prompt/completion tokens 21418/1389，预算上界观测有效。12次模型结构拒绝保留原始合成输出，主要包括Unicode下标、来源和无对象乱绑定。另发现部分校准预期缺对应类型的焦点/列表证据，不能放松安全校验迎合预期。

结论及影响：CC-08仍阻塞、模型绑定关闭；旧金标和留出原始结果保持。后续修复需证据完整的新未见留出，调用前冻结；本实验不证明Spring业务链路、十三类最终质量或性能达标。
# CC08-QUALITY-V3-CALIBRATION-R1（2026-10-11 北京时间10:37）

- 目的：在旧留出已经参与诊断后，使用来源、时间顺序、类型证据完整的新合成语料校准修复策略。旧240金标及全部历史结果不改。
- 测试内容：40校准场景；模型候选保留严格字符下标、真实来源、0.98阈值、排除方向。修复版本为deterministic-context-r5、candidate-context-r3、candidate-reference-zh-r2；评分binding-direction-r2。新v2离线切分契约失败且在线调用0，新v3重新冻结后通过契约检查。
- 控制变量：固定qwen-plus-2025-12-01、并发1、原预算配置；真实API调用，无重试调优；仅校准集可用于策略调整，120留出在校准阶段未调用。
- 命令：`python .runtime/context-coreference/diagnose_cc08_validation.py quality-v3`，退出0。数据40，实际模型请求27，成功27；prompt/completion 32861/3926。
- 关键结果：准确32/32=100%，覆盖23/27=85.19%，必要澄清9/9=100%，unsafe=0，预设门槛通过；4次结构拒绝保留原始合成记录，不进行下标自动修正。结果`tests/results/cc08-quality-v3-calibration-r1.json`。
- 结论与影响：校准通过，10:37冻结r3策略后才能首次运行新留出；校准通过不代表生产自动绑定已允许。分模板合成样本存在相关性，区间及点估计不外推为生产独立请求的质量保证。

# CC08-QUALITY-V3-HELDOUT-R1 / OCCURRENCE-CALIBRATION（2026-10-11 北京时间10:48）

- 目的与数据：冻结r3策略后首次运行v3留出120场景，旧240不改。命令为`python tests/run_context_coreference_evaluation.py --dataset-root tests/fixtures/context-quality-v3 --split heldout --heldout-role first_use --freeze docs/verification/context-coreference/cc08-policy-r3.json --mode active --online --config config/context_coreference_evaluation.yaml --env-file <忽略的模型配置> --concurrency 1 --output tests/results/cc08-quality-v3-heldout-r1.json`，退出0。
- 控制：qwen-plus-2025-12-01、0.98阈值、并发1、原预算、单次请求、相同评分binding-direction-r2；54次实际请求全部成功，预算有效。
- 实测：准确43/43，覆盖35/45=77.78%，歧义33/33，unsafe=0；prompt/completion 68407/5622。质量判定失败，安全拒绝集中在原文字符下标输出；不把退出0当质量通过。
- 修复版本变化：candidate-context-r4 / candidate-reference-zh-r3改为模型选择精确原文及出现序号，程序计算Unicode区间，再经原安全校验，不降低阈值。原v3校准仅用于调试：27次实际调用，准确36/36、覆盖27/27、歧义9/9、unsafe=0，prompt/completion 33293/3751。命令同评测入口但split=calibration、mode=shadow，输出`cc08-quality-v3-calibration-r2.json`，退出0。
- 影响：v3留出从此只能作诊断。v4新名称/原句/身份40校准120留出于10:47冻结，待校准通过后冻结新策略再首测。模板结构仍相关，新结果不能宣称真实生产请求独立质量保证。


## CC08-QUALITY-V4-FIRST-HELDOUT-R1（2026-10-11 北京时间）

目的：修复出现序号协议后用新合成原句和对象做首次留出，不重用v3失败集作为首次未见证明。控制变量：qwen-plus-2025-12-01、阈值0.98、并发1、同一预算及策略r4，源码冻结10:49:55早于留出调用。数据：校准40/留出120；各意图留出至少9例，模板家族相关。命令：`python tests/run_context_coreference_evaluation.py --split heldout --mode active --online --concurrency 1 --dataset-root tests/fixtures/context-quality-v4 --config config/context_coreference_evaluation.yaml --freeze docs/verification/context-coreference/cc08-policy-r4.json --env-file D:/project/-Demo-master/.env --output tests/results/cc08-quality-v4-heldout-r1.json`；校准使用相同配置和数据目录，改为`--split calibration`并去掉`--freeze`。结果：校准27次HTTP，准确35/35、覆盖26/27、澄清9/9、unsafe=0，tokens33811/3747；首次留出54次HTTP全200，准确52/52、覆盖43/45=95.56%、澄清33/33、unsafe=0，tokens70201/5771，预算观测完整。证据：`tests/results/cc08-quality-v4-calibration-r1.json`、`tests/results/cc08-quality-v4-heldout-r1.json`、`docs/verification/context-coreference/cc08-policy-r4.json`。结论：冻结点估计门槛达到；准确率Wilson下界约93.12%，样本相关性及合成环境限制仍在，不能推导真实用户98%准确。当前影响：允许继续受控发布接线验收；首次隔离r3因预算源码LF/CRLF摘要漂移拒绝启动，修复归档后才可解除CC-08交付阻塞。

## CC10-CONTROL-PERFORMANCE-R1（2026-10-11 14:28 北京时间，未完成测量）

目的：测量B2/近三轮/完整方案在等价无凭证购买等待点取消的真实网关开销。基线master Agent7487751、Spring3e5096b；完整Agent r4、Spring r2，固定本任务MySQL13316、同机8083—8085/8093—8095，模型qwen-plus-2025-12-01只在预置阶段调用。负载按并发1/5/20，每档预热10采样100重复3批设计；命令`python -u tests/run_context_control_performance.py --output tests/results/cc10-control-performance-r1.json`，显式双库环境。实际仅完成7组、700采样、9错误后停止。串行首批完整HTTP P95：B2 133.41ms、近期219.55ms、完整234.53ms；首有效内容P95：93.71/171.35/169.32ms。完整第二批HTTP P95 214.37ms，对应B2 150.69ms。观察器首内容后提前断连，暴露真实Spring断连清理异常和ASYNC安全分发日志；该负载含传输故障，不能作为正常三档性能通过证据。结果文件保留completed=false及停止原因。影响：修复真实订阅故障隔离、终态批量CAS和观察器保持至HTTP完成，后续使用metric_version=control-http-sse-r2及新候选另测；不能将两个版本结果不加说明横向合并。

### CC10-PERF-R2 / CC08-V5：2026-10-11 检查点

- 目的：真实B2/近期/完整的取消无新增模型性能对照；修复远期引用后重新冻结质量。
- 控制：三部署原Hikari4、JVM128/512m，MySQL持久性flush=1/sync_binlog=1；每并发每部署10预热/100采样，三批。
- R2实际18组1800采样180预热、完成组0错误；并发20连接池耗尽而中止，不算完成。串行完整P95 212.22/200.51/197.59ms，B2 151.22/137.10/135.77ms，三批退化超过10%，性能阻塞。原始结果 `tests/results/cc10-control-performance-r2.json`；命令入口 `tests/run_context_control_performance.py`，完整参数在结果中。
- 修复：单次取消用户输入/公有终态/私有检查点同事务；指定红断言旧r6 COMMIT=3，修复后COMMIT=1且回滚测试通过。未降低持久性；下一轮统一连接池32/minIdle4、MySQL160，数据条件变化单列R3，不把R2/R3直接合并。
- CC08-V5：最早详情以真实成对工具事件核验，51项定向通过；变更resolver摘要，旧v4质量不覆盖此修复。15:14:44 CST调用模型前冻结40校准/120留出，校准SHA0b3ad74beada3e3d5b071be20a970ce0b95a74df18419d7b5ec6199a31ec965d，留出SHAb156bd5fd2027a6a2fb731955adbef11905d19ad222b4f72269f697d0aac5a57。固定qwen-plus-2025-12-01、阈值0.98、并发1；运行 `python tests/run_context_coreference_evaluation.py --split calibration --mode active --online --config config/context_coreference_evaluation.yaml --dataset-root tests/fixtures/context-quality-v5 --env-file D:/project/-Demo-master/.env --concurrency 1 --output tests/results/cc08-quality-v5-calibration-r1.json`。当前校准运行中，留出未完成在线测量；无预期结果冒充实测。新名词/改写表达仍有模板相关性，不代表生产分布。

### 15:38 实测检查点

- 2026-10-11 15:38：移动端r4 Maestro全部通过，3m34s，4次工具发送均有唯一Spring执行及动作摘要，闭合6轮，业务订单/退款/投诉均0；列表顺序3/1/2/4、第二项为套餐1、冷重启恢复、键盘发送、越界澄清和报价取消截图实际核对。v5校准36/36、27/27、9/9；15:21:39冻结策略r5后首次留出54/54、45/45、33/33、unsafe0，但1次RemoteProtocolError使53/54请求成功、预算观测不完整，不能发布，保留原始不完整结果。新增数量纠正和复合购买真实测试2失败181.23s、业务0；前者裸数字限制证据缺单位，提示补齐且20定向通过，后者DAGPlannerError正在诊断。

v5：40校准27真实请求，prompt/completion 34240/3764；120首次留出54请求中53成功，prompt/completion 68668/5907。质量点估计不等于完整在线测量，发布门槛保持关闭。原始证据 `tests/results/cc08-quality-v5-calibration-r1.json`、`cc08-quality-v5-heldout-r1.json`，策略 `cc08-policy-r5.json`。数量提示修复20通过，证据`cc10-quantity-span-red.log`、`cc10-quantity-span-green.log`；未放宽单位/下标/纠正对象验证。

### 15:50 v6质量与r8候选检查点

- 2026-10-11 15:50：v6于15:41:05调用前冻结40校准/120留出；校准35/35、26/27、9/9，27请求全成功，prompt/completion 35806/3765；15:44:26策略r6冻结后首次留出54/54、45/45、33/33、unsafe0，54请求全200，prompt/completion 75362/5956，预算观测有效。发布清单r6严格校验通过；冻结候选r8树0b06851950f0198847f80ac5b4d02a8c032eba2595fd7f4f4fa847ae6b0cf755，隔离测试进行中。规划真实诊断输出把工具名作为intent，补充标签/阶段/工具边界后27定向通过；不是放宽结构校验。APK已实际删除9个确认重复包1217230636字节；未知系统Temp用途未确认保留，报告cc10-apk-cleanup-r1.json；本任务5580已关闭。

运行命令：`python tests/run_context_coreference_evaluation.py --split heldout --mode active --online --config config/context_coreference_evaluation.yaml --dataset-root tests/fixtures/context-quality-v6 --freeze docs/verification/context-coreference/cc08-policy-r6.json --env-file D:/project/-Demo-master/.env --concurrency 1 --output tests/results/cc08-quality-v6-heldout-r1.json`，退出0。固定qwen-plus-2025-12-01、阈值.98、串行单次HTTP，无隐式重试；质量准确率Wilson95%下界93.36%、覆盖下界92.13%、澄清下界89.57%，不证明生产98%保证。v5不完整首轮未覆盖、未改预期。


### CC10-PERF-R3：取消原子事务后的真实控制链路（未完成）

目的：验证取消事务合并后B2/近期/完整上下文开销。固定合成前缀、模型版本、MySQL160连接、flush=1/sync_binlog=1、三部署JVM128m/512m及Hikari32/minIdle4；驱动tests/run_context_control_performance.py，结果tests/results/cc10-control-performance-r3.json。计划1/5/20并发各10预热+100采样、三批；实际25组2500采样250完成预热，0已完成采样错误，首内容2500/2500。完整串行P95 138.75/141.95/160.75ms，对照121.00/132.56/132.49ms，2/3超过10%，性能不达标。15:58:32数据库因Windows OS1450/fsync断言中断，最后两组及失败预热不完整，不能声称全量通过或与其他轮在相同资源条件下直接等同。仅停止本任务服务释放内存，原库正常恢复；结论：继续修复读写开销，驱动先持久化失败预热，补齐资源状态后再重测。未完成完整三档在线测量。


### CC10-CHAIN-R13：数量事实与复合公开结果修复（真实复验中）

目的：修复实际链路发现的数量纠正和支付终态展示问题。控制变量仍为本任务合成库、qwen-plus-2025-12-01、严格权限与两次规划校验，未改变验收门槛。版本变化包括工具结果引用真实调用事件、首次显式ID继续后端核验、确认下单控制词、数量槽位保留原句事实、已知数量整句纠正、复合依赖顺序去重及优惠券结果。它们不在CC08绑定策略四文件中，但改变完整Agent路径；旧链路和旧性能结果不能当作本版本完整实测。

已运行：r10真实3场景1通过2失败137.67秒；最早门店回指通过，数量纠正失败，复合已实际支付但公开展示HTTP400。r12真实2场景2失败80.01秒、业务增量0。r13隔离32模块374通过76.86秒、compileall退出0；实际链路、在线模型对照及三档性能仍未完成本版本在线测量。运行命令及安全结果见CC10验收报告和.runtime/context-coreference/cc10-live-r13-tests.log；原始失败保留，不以预期填充实测。


### CC10-FAULT-R1 与 PERF-R4（后者运行中）

FAULT-R1目的：真实已提交响应丢失时禁止盲重放。r13/Spring r5，两个动态合成账户，一次转发前只读503及一次提交后截断，pytest tests/test_context_faults_live.py -q，2通过51.95秒，实际订单只有1、未支付，重复确认无额外写入；审计证明一次发送及一次提交，非模型文字推断。

PERF-R4目的：验证轻量追加位置读取及来源/历史单事务后的实际开销。脚本run_context_control_performance.py版本control-http-sse-r4；运行参数--lifecycle-script .runtime/context-coreference/cc10_pair_lifecycle.py --output tests/results/cc10-control-performance-r4.json。固定三方案同一前缀、模型、JVM128/512MB、Hikari32/minIdle4、MySQL160连接及原持久性。变化：每组独占启动后固定10预热，避免六进程驻留导致OS1450；失败预热先保存。计划2700采样270预热，1/5/20各三批，门槛不变。R3与R4启动/缓存条件不同；当前尚未完成在线测量，结果不预填。


### CC10-PERF-R4完整实测，性能仍阻塞

27组、2700采样、270预热全部完成，已完成采样0错误，2700首有效内容均实测；命令退出0只代表测量完成，不能当门槛通过。三个方案统一每组冷启动+10预热，其他模型、数据库持久性、并发及采样门槛保持原值。结果tests/results/cc10-control-performance-r4.json，日志cc10-control-performance-r4.log。

| 并发 | 批次 | B2完整P95 ms | 完整方案P95 ms | 退化 |
| --- | --- | --- | --- | --- |
| 1 | 1 | 167.55 | 180.87 | 7.95% |
| 1 | 2 | 131.52 | 153.83 | 16.96% |
| 1 | 3 | 123.22 | 123.02 | -0.16% |
| 5 | 1 | 126.49 | 131.70 | 4.12% |
| 5 | 2 | 100.96 | 146.29 | 44.90% |
| 5 | 3 | 113.71 | 178.89 | 57.32% |
| 20 | 1 | 714.61 | 971.20 | 35.91% |
| 20 | 2 | 765.64 | 925.06 | 20.82% |
| 20 | 3 | 781.07 | 1012.65 | 29.65% |

并发1仅一批超过10%，未触发2/3阻塞；并发5两批、并发20三批超过10%，性能不达标。业务及工具执行计数全部保持不变。结论：继续实际SQL/提交计时归因及修复，不改阈值，不把R3常驻六进程的绝对耗时与本轮当同条件对比。


### CC10-SUMMARY-R1：实际进程中断及租约恢复通过

命令RUN_CONTEXT_SUMMARY_LIVE=1，pytest tests/test_context_summary_restart_live.py -q，退出0，1通过95.79秒。真实公开四轮输入后，实际SummaryWorker在领取持久租约后暂停原模型回调（不伪造输出、不改变超时/租约/数据库时间），停止本任务实际Agent进程。中断时status=running、attempts=1、summary_through_seq=0。重启同r13源码、同Spring r5环境，原60秒租约到期后新worker第二次尝试调用原真实Qwen，status=succeeded、边界1；原事件指纹全部保留、源哈希和完整来源引用一致，业务0增量。证据cc10-summary-live-r1-tests.log及cc10-summary-live-r1/summary-process-{interrupted,recovered}.json；适配器与生命周期摘要见cc10-experiment-adapters-r1-freeze.json。实验暂停仅注入中断时机，没有用本地模型替身证明线上摘要成功。

### CC10-PROFILE-R1：真实取消路径提交和SQL归因

每方案20次真实取消、串行且无其他任务服务写入；context_control_profile_app.py装饰实际SQLAlchemy游标及PyMySQL.commit，只记录操作类别和耗时。B2 HTTP均值121.94ms、Engine13.22ms、全实例提交220、Agent提交20，SQL SELECT40/INSERT20；完整HTTP154.08ms、Engine25.14ms、提交243、Agent提交20，SQL SELECT120/INSERT80/UPDATE20/DELETE40。两方案业务及工具计数均不变。实际Agent提交耗时累计129.90/136.67ms，SQL累计35.27/153.52ms；前台同样一次Agent提交，新增Spring短事务和额外账本查询是后续优化对象。全实例计数包含后台提交，243不能精确解释为每次固定12.15提交。诊断装饰与最终无装饰性能条件不同，不能把这20条当最终P95。命令python tests/run_context_control_profile.py退出0，证据cc10-control-profile-r1.json、两份逐操作JSONL及日志。正在建立展示登记+确认摘要+任务状态共同提交/回滚的指定红测，未改性能门槛。


### 17:42 r14/Spring r6性能修复及隔离验收

Spring新增AgentConversationCompletionService：在外部模型/业务HTTP和卡片资源重查之后，展示登记、待确认摘要和任务停点共用一个短事务。空卡仍执行归属/来源校验并失效旧列表，旧run确认失败整体回滚；B2保持旧路径。指定红测cc10-completion-red.log三项均命中“缺少展示登记与任务终态的单事务边界”，无编译或环境错误。首次绿测22项21通过1错误，定位测试事务监听器恢复成不可变集合导致后续addListener失败；两个测试恢复可变集合后34组合全通过。失败保留，不能把它当业务回归或擦掉。

Agent空索引修复：只有原历史与新快照均无实体/展示时跳过无意义DELETE，仍同事务提交原事件、版本快照和CAS；已有实体/展示仍按原路径维护，包含修订为空的展示。红测命中空索引DELETE，绿测70项真实MySQL组合通过35.07秒，无跳过；原对象索引版本推进及文本事件保留通过。

冻结Agent r14树45a214813c1ea4246e50879f16023b181a0e2a61b24166773559d6e99ff6a8f1，隔离390通过83.61秒、compileall退出0；Spring r6树c80590a52eafb6791f32b884e4130ccde5b87181815aa196b7542921cd3ee1db，隔离34测试0失败0错误0跳过、package退出0。日志cc10-r14-isolated.log、cc10-spring-r6-isolated.log。前次规格/计划预期不变，新增源码受影响的真实链路及性能待复验，CC-10仍不勾选。CC08绑定四文件未改，隔离质量发布校验通过，合成质量证据可按原边界复用，不代替本轮端到端/性能结论。


### CC10-CAS-R1：真实服务与第二进程竞争通过

命令RUN_CONTEXT_CAS_LIVE=1，pytest tests/test_context_cas_live.py -q，退出0，1通过15.32秒。真实公开购买待补对象→取消；本任务适配器在实际SELECT后暂停一次，另一真实进程仅重复登记该次已鉴权原句（相同source/turn/run/trace及指纹，没有伪造工具结果、确认或新来源）。第二进程实际提交版本3→4，前台原存储返回conflict/stale_version，再由原Engine有限重试接受4→5。最终当前来源用户事件1、闭合1、私有cancelled、实际工具执行0、订单/退款/投诉0增量。实际取消耗时1973.67ms包含故意暂停及启动第二进程，不纳入性能分母。证据cc10-cas-live-r1-tests.log、cc10-cas-live-r1/real-cas-cancel.json、cc10-cas-audit-r1.jsonl及cc10-cas-r1-harness-freeze.json。

### CC10-PROFILE-R2：出口合并与空索引优化后的实测诊断

Agent r14/Spring r6，同20次串行取消诊断、同装饰方法。B2 HTTP均104.46ms/Engine12.08ms/总提交220；完整125.72ms/20.77ms/总提交223。Agent各20提交，完整DELETE40→0，SELECT120/INSERT80/UPDATE20保持原事实维护路径。两方案业务/工具计数不变，诊断源码及命令python tests/run_context_control_profile.py --version r2 --lifecycle-script .runtime/context-coreference/cc10_profile_lifecycle_r14.py退出0。R1驱动原字节保留run_context_control_profile-r1-source.py；R2仅增加输出版本/生命周期参数，不改变计量边界。全实例总提交包含后台，不能把223当固定每请求提交次数。结论：实际省下一次Spring出口提交和空索引删除，但均值仍有增加，须运行无装饰三档三批P95，不能把诊断改善写成性能通过。R5已启动，结果tests/results/cc10-control-performance-r5.json，未完成本轮在线测量。


### CC10-PERF-R5：完整测量完成，性能仍阻塞

目的：复验出口单事务及空索引优化后，无新增模型取消路径是否满足原P95门槛。控制变量：Agent r14/Spring r6，B2原master；qwen-plus-2025-12-01、同真实停点前缀；同单服务对冷启动、每档10预热/100样本/3批、并发1/5/20；JVM128/512MB、Hikari32/4、MySQL最大160连接及flush=1/sync_binlog=1不变。与R4使用同control-http-sse-r4方法；本轮产品源码变化已单独冻结，不将跨轮绝对耗时直接归因。

命令：python tests/run_context_control_performance.py --lifecycle-script .runtime/context-coreference/cc10_pair_lifecycle_r14.py --output tests/results/cc10-control-performance-r5.json，退出0表示测量完整。27组、2700采样、270预热，错误0、2700条首有效内容全部实测，所有组业务和工具计数不变。结果与日志原样保留，退出0不等于达到性能标准。

|并发|批次|B2 P95(ms)|完整 P95(ms)|相对退化|
|---|---|---|---|---|
|1|1|156.50|141.96|-9.29%|
|1|2|136.33|178.16|+30.68%|
|1|3|138.27|129.81|-6.12%|
|5|1|223.73|161.01|-28.03%|
|5|2|157.59|174.64|+10.82%|
|5|3|165.93|196.80|+18.61%|
|20|1|679.80|1076.79|+58.40%|
|20|2|803.04|1284.96|+60.01%|
|20|3|676.17|1139.64|+68.54%|

结论：串行只有1批退化超过10%，未触发阻塞；并发5有2批、并发20有3批超过10%，按原规格仍阻塞。CC-10.4不得勾选。R5没有推翻CC08合成质量结论，但不允许因此跳过本轮性能修复。下一步使用相同真实HTTP/SSE的并发诊断，分别测量连接获取等待、SQL执行和提交耗时，再决定修复位置。现场只读观测物理可用内存约380MiB，尚未证明它是瓶颈，不据此降低门槛或终止其他任务进程。

验收器自审修复：实际绑定正确但工具参数指向错误店的指定红测1失败/2通过；增加唯一执行关联后的对象参数核验，复验15通过0跳过0.86秒。红绿日志cc10-online-target-{red,green}-r1.log。39条在线留出尚未调用，冻结答案未改；新增target单独报告，B2缺证据记未观测。


### CC10-CONCURRENT-PROFILE-R1/R2：连接资源归因与未通过结论

目的：分离R5并发20时的连接获取、游标SQL和提交等待。测试内容：原真实HTTP/SSE，每方案重新冷启动后10预热/100样本，实际记录100个Engine请求及SQL类别，业务/工具计数不变。控制变量：Agent r14/Spring r6、原数据库提交设置、同公共停点；两个方案使用同一个诊断装饰。R1原Agent池5+10溢出，R2只改成固定32/无溢出，分别在各轮内保持B2/完整一致，不与无装饰最终验收值混比。

命令：python tests/run_context_concurrent_profile.py --version r1 --lifecycle-script .runtime/context-coreference/cc10_connect_profile_lifecycle_r14.py；R2增加--version r2 --pool-size 32。两轮均退出0，无错误、首内容全部观测，各200样本，冻结适配器见cc10-connect-profile-r1-freeze.json。

|条件|方案|HTTP P95|Engine P95|连接获取P95|连接获取累计|
|---|---|---|---|---|---|
|原连接池|B2|761.77ms|565.99ms|511.17ms|6891.99ms|
|原连接池|完整|994.38ms|653.08ms|496.77ms|12168.94ms|
|固定池32|B2|256.90ms|52.47ms|5.61ms|275.33ms|
|固定池32|完整|386.71ms|128.27ms|13.56ms|697.55ms|

结论：连接复用明显影响绝对耗时，但R2完整相对基线仍慢50.53%，不能把换池参数当作性能通过。正式部署池配置尚未修改；不以环境调参替代完整方案本身的开销修复。连接获取计时包含池排队/新建/预检查，不能把全部时间都说成池排队。证据cc10-concurrent-profile-r{1,2}.json及相应逐轮JSONL/日志。新诊断增加CONNECT类别，原串行驱动同步仅将SELECT/INSERT/UPDATE/DELETE计入SQL，不覆盖旧R1/R2结果。

### CC10-PERF-FIX-R15：明确减少重复读取与连接借用

前置：R5仍有性能阻塞，主Agent继续开发，未派验收Agent。冻结标准与质量保护四文件不变。四项指定红测全部命中：鉴权后第二次读取可使用另一份身份、已有scope空写、缺失非零scope被重建、主事件循环构造递归事件。修复后35项组合回归通过41.08秒。随后真实连接借用红测明确3次而非2次；位置读取与CAS共用同库活动事务后77项受影响事务/执行/DAG回归通过54.51秒。源日志cc10-append-efficiency-{red,green}-r1.log、cc10-shared-position-{red,green}-r1.log，均保留。

行为：任务锁内复用已鉴权的精确检查点；已知非零scope仍行锁/CAS但不空INSERT；每批在同一个受限工作线程构造/校验事件；位置SELECT与追加/可选私有检查点共用连接。每次CAS重试新建事务视图，避免复用旧REPEATABLE READ；没有跳过原文、快照、终态、epoch或授权校验，没有新增模型调用。新增共用连接的归属/事务/回滚测试纳入隔离候选。

Agent r15树cec7bcf513496027a6e5331c65404bcf278eead5c3c27cdc6ed5f571c1c5ed1e，96个明确增量；Spring源码未改，沿用r6已隔离验证的同字节产物。当前r15隔离上下文回归与compileall运行中；真实双进程CAS、并发复验及最新版链路/UI仍待验收。CC-10/11保持未勾选。


### CC10-R15-ISOLATED / CAS-R2：隔离及真实竞争复验通过

同主Agent对冻结r15树cec7bcf513496027a6e5331c65404bcf278eead5c3c27cdc6ed5f571c1c5ed1e执行完整上下文/指代/事实/摘要/规则/执行及DAG组合：397通过、0跳过、83.35秒；compileall conversation intent dag service evaluation退出0。共用位置连接的外来/未开始事务拒绝和异常回滚新增场景包含在397中。证据cc10-r15-isolated.log。前一组鉴权检查点变动使用受控读取注入验证检查-使用风险，不能把它描述为已发生的真实越权事件；跨进程版本竞争另由下述实际链路证明。

实际命令RUN_CONTEXT_CAS_LIVE=1，pytest tests/test_context_cas_live.py -q，退出0、1通过15.13秒，Agent r15/Spring r6。本次位置SELECT已在后续追加共用事务中；第二进程仍实际登记同一真实原句，版本3→4，前台原CAS返回conflict/stale_version，结束旧事务后新事务读取4并接受4→5。当前来源原句1、闭合1、私有cancelled、工具0、订单/退款/投诉0增量。没有修改隔离级别或用模拟返回替代冲突。证据cc10-cas-live-r2-tests.log、cc10-cas-live-r2/real-cas-cancel.json、cc10-cas-audit-r2.jsonl；r14首次证据完整保留。

结论：共用连接仍满足原CAS、原文和终态原子性要求。并发归因R3正用r15、原默认连接池及相同HTTP/SSE测量；正式三档性能、39条在线对照和最新UI未完成，不以这些通过项代替CC-10.4/10.5。


### CC10-CONCURRENT-PROFILE-R3：r15原连接池诊断及正式R6启动

目的：检验鉴权快照复用、空scope写入移除、事件构造移出主循环和共用追加连接在实际并发中的影响。控制变量沿用并发诊断R1：Agent r15/Spring r6，原池5+overflow10、一次一个方案、各10预热/100采样、并发20；Qwen、MySQL持久化及JVM配置不变。命令python tests/run_context_concurrent_profile.py --version r3 --lifecycle-script .runtime/context-coreference/cc10_connect_profile_lifecycle_r15.py，退出0。

实测B2/完整HTTP P95为1028.91/739.64ms，完整相对变化-28.11%；Engine P95为783.97/363.90ms，连接借用P95为704.87/336.07ms。两组200采样、20预热，0错误、全部首有效内容可观测、订单/退款/投诉/工具执行增量0。连接计时包含等池、建连及pre-ping，不能全部解释为纯排队。

结论：本轮完整方案未出现相对退化，但冷启动/资源调度波动明显，单批带计时装饰器结果不是正式性能通过证据。已用未装饰真实入口启动R6正式复测：python tests/run_context_control_performance.py --lifecycle-script .runtime/context-coreference/cc10_pair_lifecycle_r15.py --output tests/results/cc10-control-performance-r6.json。仍是control-http-sse-r4、三方案、1/5/20、每组10预热100采样、三批，原P95退化门槛不变。R6尚未完成；正式R5并发5/20阻塞结论保留。证据cc10-concurrent-profile-r3.log/json及各方案JSONL。


### CC10-CONTROL-PERFORMANCE-R6：完整测量结束，串行仍阻塞

目的：验证r15减少数据库空写/连接及线程构造后的正式性能。控制变量保持control-http-sse-r4、Agent r15/Spring r6、原池5+10、每组冷启动、三档1/5/20、每组10预热/100采样、三批、Qwen和MySQL持久化/JVM不变。命令python tests/run_context_control_performance.py --lifecycle-script .runtime/context-coreference/cc10_pair_lifecycle_r15.py --output tests/results/cc10-control-performance-r6.json，退出0。27组2700采样、270预热、0错误、2700首有效内容实测，订单/退款/投诉/工具执行0增量。

|并发|批次|B2 P95 ms|完整P95 ms|变化|
|---|---|---|---|---|
|1|1|149.93|152.76|+1.88%|
|1|2|117.61|130.85|+11.26%|
|1|3|150.23|172.56|+14.87%|
|5|1|296.72|250.76|-15.49%|
|5|2|176.77|220.85|+24.94%|
|5|3|185.82|197.33|+6.20%|
|20|1|1074.81|1171.39|+8.99%|
|20|2|1210.10|1228.00|+1.48%|
|20|3|1163.86|1420.89|+22.08%|

结论：并发5、20各一批超过10%，不触发原三批至少两批阻塞条件；串行两批分别+11.26%、+14.87%，仍阻塞CC-10.4。脚本退出0只代表测量完成，不能标性能通过。R3单轮诊断未在正式三批全部复现，继续归因串行额外数据库开销，不调整门槛、不只挑通过批次。已启动r15普通真实链路、两类传输故障和原租约摘要恢复复验；39条在线对照和最新UI仍未运行。证据tests/results/cc10-control-performance-r6.json及cc10-control-performance-r6.log。


### CC10-R15-LIVE-RECHECK：最新真实业务、传输故障和摘要恢复通过

同一主Agent按顺序运行冻结Agent r15/Spring r6，命令python .runtime/context-coreference/run_cc10_r15_live_recheck.py，退出0；每阶段先记录退出码再推进，生命周期仅操作已登记PID/cwd/create_time，未改其他任务服务或设备。

- 普通及事务：pytest tests/test_context_e2e_live.py tests/test_context_e2e_transactions_live.py -q，18通过384.25秒。覆盖十三类普通请求、第二项选择/报价/取消、多列表澄清、远期最早已验证门店、数量1→2重新报价、复合购买两次确认及真实Agent重启。证据cc10-live-r15-tests.log及cc10-live-r15/逐例JSON。
- 传输故障：pytest tests/test_context_faults_live.py -q，2通过61.08秒。真实读取503发生在转发前且无业务写；真实建单提交后断开响应，只产生一笔未支付订单，Agent保留不确定状态，重复确认不额外建单或支付。新代理审计cc10-fault-audit-r2.jsonl，旧r1审计保留；证据cc10-fault-live-r2-tests.log及cc10-fault-live-r2/。
- 摘要中断：pytest tests/test_context_summary_restart_live.py -q，1通过98.70秒。实际来源领取后终止Agent，边界仍0；原60秒租约自然过期后新进程实际Qwen提交原片段，attempts=2、边界1，原始事件指纹及来源引用一致，业务0增量。证据cc10-summary-live-r2-tests.log及cc10-summary-live-r2/。

结合此前r15 CAS-R2通过，真实链路功能回归暂无新增阻塞。正式R6串行性能仍阻塞，39条在线对照、最新UI和综合回归仍待完成，不能勾选整项。

在线留出首次调用前的自审发现旧B2没有purpose字段时逐例检查写False、复合目标仅有清单即算目的可观测。新增指定红测1失败3通过1.63秒；修复为缺失目的记None、只对完整观测目的评分，观测与正确分母独立。组合验收器/真实执行键/传输usage测试16通过1.19秒。证据cc10-purpose-observation-red-r1.log、cc10-purpose-observation-green-r1.log。39条金标、预期与冻结SHA均未修改，在线尚未调用；需在实际首调用前重新固定验收器元数据。


### CC10-SERIAL-PROFILE-R3 / R16-COMBINED-READ：定位串行开销并减少一次读取

目的：R6串行仍阻塞，按真实HTTP、Engine、连接、SQL和提交边界归因。Agent r15/Spring r6、各20次串行真实取消、原连接池、无模型调用；命令python tests/run_context_control_profile.py --version r3 --lifecycle-script .runtime/context-coreference/cc10_connect_profile_lifecycle_r15.py，退出0。B2/完整HTTP平均114.30/139.46ms，Engine平均12.81/20.69ms；Agent提交均20次，SELECT 40/100、INSERT 20/60、UPDATE 0/20，DELETE均0，业务不变。总提交220/223含启动/其他短事务，不能当每轮固定次数；带计时装饰器且只有20次，属于诊断而非正式门槛证据。证据cc10-control-profile-r3.log/json及方案JSONL。

退出r15产品验收冻结后，以真实MySQL新增两个指定红测：取消最多四次SELECT、行锁后事件及摘要段最多两次SELECT并保留已提交摘要及重建；旧实现分别仍为五次/三次，2失败6未选2.91秒。修复在同一事务中UNION ALL读取事件与全部不可变摘要段；不复制旧快照摘要，不删原始事件、不削弱行锁/CAS，仍按追加后的原始来源重算摘要哈希，迟到事实仍使旧段失效。原独立重建和摘要提交继续原查询入口。组合存储/摘要/原子取消/连接50通过57.22秒；证据cc10-combined-read-red-r1.log、cc10-combined-read-green-r1.log。

r16精确树c25218f583ddb61670591b476f182252bc3fce43a5d6bb2774f409f7ca5c6851及五套独占生命周期已固定，Spring源码与r6一致。完整隔离上下文回归/compileall运行中，真实CAS、摘要恢复和性能须对r16复验。39条在线首调用前验收器也已重新固定；原金标SHA不变，在线未调用。正式R6串行阻塞仍保留，不能以减少查询数或50项绿测判性能通过。


### CC10-R16-ISOLATED：完整隔离上下文回归及编译通过

同主Agent对冻结树c25218f583ddb61670591b476f182252bc3fce43a5d6bb2774f409f7ca5c6851运行test_context/coreference/conversation/summary/fact/reference/synthetic系列（排除需真实服务的*_live.py），加test_dag_planner及test_agent_service_dag：400通过、0跳过、111.16秒。随后python -m compileall -q conversation intent dag service evaluation退出0。真实MySQL使用本任务13316，临时目录cc10-r16-isolated-tmp，不使用开发工作区构建；证据cc10-r16-isolated.log及cc10-candidate-r16-freeze.json。唯一提示是既有AnyIO接口弃用警告，不是测试失败。

R16实际串行连接/SQL/提交诊断R4已启动，用相同外部适配器与原池比较B2/完整，尚无最终结论；R6正式串行阻塞仍保留。CC-08保护源码和发布7项字节证据未变，原v6合成模型质量证据可按相同版本复用，不代表真实十三类Agent端到端质量或性能已通过。最新实际链路/在线对照/UI及CC-11仍须完成。


### CC10-SPRING-PROFILE / SOURCE-EFFICIENCY：定位冗余读取及来源插入

R16串行诊断R4退出0，各20次真实取消，Agent SELECT由r15的100降至80（B2仍40），Agent提交均20；本轮B2/完整HTTP均120.21/159.07ms，Engine均12.99/22.74ms，不能据查询下降宣称延迟达标。证据cc10-control-profile-r4.log/json。继续只针对本任务Spring增加相同Hibernate统计开关，未修改产品或正式门槛。

首轮SPRING-PROFILE-R5两方案统计段均未观测，断言退出1；不能将它解释成零SQL，首次日志/结果保留。显式JVM参数开启统计后，预检Agent未传CC10_PROFILE诊断标志而退出；任务进程已按PID/cwd/create_time回收，Spring本身已实际输出206统计段，记录cc10-spring-stats-r2-preflight.log和cc10-spring-stats-r2-recovered.json。原驱动正确传入诊断标志后SPRING-PROFILE-R6退出0：同20次取消，B2/完整各200个JPA会话，实际JDBC语句320/560、JDBC耗时657.73/781.78ms。分布B2为2条×60、3条×40、1条×80、0条×20；完整为2条×40、8条×20、6条×40、1条×80、0条×20。无定时JPA任务，统计包含同负载SSE/POST的数据库会话；带统计日志的HTTP耗时不是正式性能证据。证据cc10-spring-profile-r6.json/log，生命周期及配置摘要分别固定保留。

沿代码定位来源beginInput：SessionService.start已锁定并校验会话，随后issue重复读取同一会话，JPQL还提前刷新trace更新；手工分配的新UUID来源被默认JpaRepository.merge先查主键再插入。新增真实JPA/H2计数红测2失败、0错误、0跳过，分别8>5及6>5，命中指定断言，证据手机cc10-source-efficiency-red-r1.log及Surefire报告。修复仅让本类私有issueLocked复用同事务已校验持锁实体；公开issue保留原输入、归属和epoch校验。来源实现Persistable，创建直接persist，PostPersist/PostLoad标记已有记录，公开四项来源DTO不变，无新数据库列。

开发组合36通过0失败0错误0跳过，包括输入去重/正文冲突/并发顺序、来源归属/epoch、历史关联、旧协议、终态事务和断连。H2计数仅证明JPA路径，不冒称MySQL性能。Spring r7树a2534f79149532aa4074f322a92ceefd16d1d6ab07752b9c4deb023964657622（15个明确backend增量）已冻结，隔离36项与package运行中；Agent仍同r16树c25218f583ddb61670591b476f182252bc3fce43a5d6bb2774f409f7ca5c6851。真实链路和原三档性能必须复验，R6正式串行阻塞未解除。39条在线和最新UI未运行，未合入master。


### CC10-CONTROL-PERFORMANCE-R7：原条件完整复测

时间：2026-10-11 20:51（北京时间）。目的：复验R6串行退化修复；控制变量、27组/2700采样/270预热、三方案交替顺序、模型与连接池保持原冻结条件。候选为Agent r16树`c25218f583ddb61670591b476f182252bc3fce43a5d6bb2774f409f7ca5c6851`、Spring r7树`a2534f79149532aa4074f322a92ceefd16d1d6ab07752b9c4deb023964657622`。

命令：`python tests/run_context_control_performance.py --lifecycle-script .runtime/context-coreference/cc10_pair_lifecycle_r16_s7.py --output tests/results/cc10-control-performance-r7.json`。原调用会话号因工具输出截断不可恢复，未虚构进程退出码；结果`completed=true`、27组完成且测量进程已退出，已逐组核对100采样/10预热、错误0、首内容100及业务前后一致。

|并发|批次|B2 P95(ms)|完整 P95(ms)|变化|
|---|---|---|---|---|
|1|1|160.43|162.84|+1.50%|
|1|2|144.76|165.29|+14.19%|
|1|3|126.43|130.86|+3.51%|
|5|1|163.85|314.89|+92.18%|
|5|2|430.28|210.41|-51.10%|
|5|3|191.52|177.04|-7.56%|
|20|1|1051.50|1127.04|+7.18%|
|20|2|887.12|999.23|+12.64%|
|20|3|814.90|876.96|+7.62%|

结论：并发1/5/20各仅一批退化>10%，原规则“同档三批至少两批>10%”未触发，R7解除该无模型控制路径性能阻塞。存在单批波动，尤其并发5首批+92.18%，不据此宣称普遍提速或模型路径性能达标。保留R1—R6失败/未完成证据。完整结果：`tests/results/cc10-control-performance-r7.json`；日志：`.runtime/context-coreference/cc10-control-performance-r7.log`。后续：39条在线首次对照已启动，不计为已通过；最新业务/UI与CC-11仍须实际执行。


### CC10-ONLINE-R1：首次对照中发现真实失败及评测计数问题

时间：2026-10-11 21:03（北京时间），测量仍在运行，未写通过。首批基线13类意图13/13，真实订单/退款/投诉均无增量；近期窗口首批意图/目的/工具规则13/13。完整方案首两批发现至少3个真实过度澄清场景，必须保留在端到端分母。上海推荐的原始候选为city_code，原文片段上海、value为demo，被既有text_value_not_in_span校验正确拒绝；不能降低原文约束或把此澄清改成成功。套餐/评价两例目的解释被拒绝，原始响应未保留，尚不能断言具体原因，需要补充不含私密正文的拒绝原因诊断。

评测问题：当前before/after采用控制路径counts函数，其中含agent_tool_executions；查询工具执行也因此使business=false。原始计数全部保留，结束后先建立红测，再将工具执行计数与三种业务写入分别评分，另出派生报告，绝不覆盖首次结果或改金标。decision-model-preview部分响应只有输入token没有输出token，保持usage_unobserved；汇总token只表示已观测部分，不能把缺失输出当零成本。


### CC10-ONLINE-R1-FINAL / INTERPRETATION-R17：首次失败保留与协议修复

时间：2026-10-11 21:15（北京时间）。R1真实三方案、三批、固定并发3全部117场景结束，原命令退出1（必需行为断言失败），不是测量未完成。原始`tests/results/cc10-online-matrix-r1.json`不覆盖；计数修复后的派生`cc10-online-matrix-r1-rescored.json`记录父结果及评分器SHA，只改business检查和其派生通过数，其他检查、时间、模型与工具证据不变。日志`cc10-online-matrix-r1.log`。

|方案|意图|目的正确/观测|绑定|工具规则|端到端|P95(ms)|模型HTTP|已观测输入/输出token|usage缺失|
|---|---|---|---|---|---|---|---|---|---|
|b2|38/39|0/0|0/9|27/39|0/39|16550.63|102|296057/6855|40|
|recent|39/39|39/39|9/9|39/39|39/39|20372.21|130|575270/10683|39|
|full|39/39|37/37|7/9|36/39|36/39|21764.82|129|562078/10380|39|

三方案订单/退款/投诉各39/39无增量。B2目的和绑定证据缺失，端到端0/39不能解释成意图0%；其意图实际38/39。完整方案三例仍失败：store_recommendation-1错误城市候选导致澄清，deal_recommendation-2与review_query-2解释被拒绝。原响应未保存，不能推断后两例为哪一种字段错误；HTTP输出未达到2048上限，也不能冒称输出被截断。近期窗口39/39优于本轮完整36/39，保留该反例。单轮、短前缀、不完整usage及轻量离线回归期间的在线耗时只作描述，不宣称模型路径性能达标或完整方案质量更高。

根因与修复：业务计数红测1失败4通过、指定断言正确触发；排除agent_tool_executions但保留业务键集合核对后，在线/计量/执行证据21项通过1.57秒。类内解释请求缺完整响应信封和turn_role枚举，新增8红测/1通过；补完整既有结构、JSON模式、城市来源及安全原因码后22项通过1.30秒。真实MySQL检查点缺拒绝原因的红测正确触发（1失败39未选）；保存程序原因码后相关71项通过30.30秒。源码改动限类内解释、提供器、诊断及验收器，不改原意图三层顺序、绑定四个受保护策略文件、置信度阈值、对象/原文校验或确认授权。运行中的r16冻结源码保持不变，新修复另建r17候选。

第二版39条在任何在线调用前于21:14:15冻结，每类3条，SHA `5b0fd9dc236797016c449a1449412bab3b1b40d03c537fe1facd0b6a4e735409`，与R1主问题无逐字重复，仍包括13类及能力缺口。R1现在只用于历史和开发诊断，不能把重跑R1称首次留出。新版本仍待隔离/真实/在线/UI验收，CC-10不得勾选。


### CC10-GROUNDED-FILTERS：已验证限制必须进入工具筛选

时间：2026-10-11 21:22（北京时间）。r17隔离树`95b56a44d58718213954f6ed83d74865caa9aa021e0bcbf0da917ed89039f264`已完成415项通过128.66秒、compileall退出0，证据`cc10-r17-isolated.log`。该候选尚未调用第二版在线语料。静态核对发现active城市/品类事实未进入后端筛选、页面地区覆盖当前限制，以及固定门店套餐绕过新限制。8项真实MySQL/生产状态机红测均触发指定功能断言，无环境失败，证据`cc10-grounded-filters-red-r1.log`。

修复：固定city_code→cityCode与category映射进入contextFilters；门店与套餐发现消费相同的已校验字段，明确城市也决定结果展示分支；固定门店带当前城市/品类限制时，先用真实search_stores复用后端筛选及品类展开，再按公开ID求交，不在Agent臆造城市/品类映射，不符合则如实返回无匹配，不继续列套餐。无上下文的原2.0行为保持原路径。组合回归命令：`python -m pytest tests/test_context_grounded_filters.py tests/test_context_execution.py tests/test_agent_service_reads.py -q`，57通过42.72秒、退出0，日志`cc10-grounded-filters-green-r1.log`。该组HTTP为明确替身，只证明生产状态机参数/分支和真实账本，不冒充实际后端筛选或在线模型质量。

r17第一用冻结记录保留为未调用；新修复另建r18精确候选，必须重新隔离并用同一未调用R2语料验收，不能沿用r17作为最新源码通过证据。无模型取消路径未改，R7历史测量保留其精确版本与范围，不将其表述为r18全路径测量。


### CC10-R18-ISOLATED / ONLINE-R2-START：最新修复精确验证

时间：2026-10-11 21:27（北京时间）。Agent r18树`2ba6edba150129b8e21a827feace5f77db55ccdfb2d87efe7604c7783fc1e0a6`，105项覆盖文件，隔离上下文/指代/账本/摘要/事实/引用/合成守卫及DAG组合423项通过109.42秒，compileall退出0，日志`cc10-r18-isolated.log`，原生MySQL配置显式提供，无跳过；唯一第三方弃用警告不影响结果。Spring仍固定r7树`a2534f79149532aa4074f322a92ceefd16d1d6ab07752b9c4deb023964657622`及既有36项/构建证据。

R2首次对照已启动，命令：`python tests/run_context_online_matrix.py --lifecycle-script .runtime/context-coreference/cc10_measured_lifecycle_r18_s7.py --dataset tests/fixtures/context-online-r2/heldout.yaml --measurement-id cc10-online-r2 --output tests/results/cc10-online-matrix-r2.json`。首用冻结`cc10-online-r2-harness-r18-s7-freeze.json`先核对全部文件SHA，取代未调用的r17候选；任何结果仍待完成后核对，不提前写通过。

旧证据适用范围核对：r16与r18的RunEngine.execute等控制处理方法AST一致，store/session/state及绑定四个受保护文件逐字节一致；改动仅类内解释、读取/套餐筛选路径。R7只说明其原冻结无模型取消路径，不转述为全路径r18实测；CC08 v6只说明未改变绑定组件质量，不能代替当前在线目的/筛选质量。旧r15真实业务和r4 UI不用于声称最新版通过，仍需复验。


### CC10-COMMIT-BYTE-PREFLIGHT：冻结证据的Git字节闭包

时间：2026-10-11 21:32（北京时间）。提前核对最终提交闭包，尚未进入或勾选CC-11完成。独立GIT_INDEX_FILE临时索引read-tree HEAD后，只添加.gitattributes、CC08当前发布7项引用和R2语料/清单2项，并对真实git cat-file blob的SHA256与首次冻结摘要逐项比较；未修改开发索引、分支或冻结证据。首次8/9不一致（退出1），原因为Windows实际生成CRLF而text eol=lf在git add时规范成LF，证据`cc11-byte-preflight-red-r1.json`。

修复仅.gitattributes：对已冻结合成语料、清单、测量结果及策略/发布JSON使用-text，禁止Git换行转换；已按LF冻结的4份策略源码及评测配置继续原LF规则。再次使用新临时索引实际读取提交blob，9/9摘要一致、退出0，证据`cc11-byte-preflight-green-r1.json`。原始数据/结果字节及其摘要均未修改，没有测量后重签策略或重写留出；不能把此小范围预检替代最终两仓精确树隔离构建。

验收观测缺口：在线state_projection误读contextConditions，实际生产字段为contextConstraints，并将不存在字段伪装空列表。2项离线红测均准确失败（`cc10-online-projection-red-r1.log`）；正在运行的R2驱动暂不改动，测量结束后修正规范字段及纠正链投影，并在保留原文件的前提下从真实冻结检查点复核。原报告conditions空列表不代表账本未保留限制；该缺口不改变既有工具/业务/意图检查，但必须修复后再交付。


### CC10-ONLINE-R2-FINAL / MODEL-RESTORED：首次结果与账户故障保留

时间：2026-10-11 21:54（北京时间）。目的：在类内解释/筛选修复后首次测量新39条、三方案三批，同一真实前缀、模型版本、并发3及既定批序，合计117例。完整命令见CC10-R18-ISOLATED段；结果`tests/results/cc10-online-matrix-r2.json` completed=true，命令退出1，必需行为断言失败，绝不标通过。数据集及首用SHA不变。

|方案|意图/39|目的正确/观测|指代/9|工具/39|端到端/39|完整P95(ms)|首内容观测/39|模型HTTP/错误|usage缺失|
|---|---|---|---|---|---|---|---|---|---|
|b2|36|0/0|0|25|0|16577.16|39|101/0|39|
|recent|28|26/36|5|26|24|25394.09|36|119/14|49|
|full|27|24/35|6|28|23|28249.03|38|118/26|52|

三方案订单/退款/投诉均39/39无增量。所有失败均保留原分母；B2目的无观测不冒称分类为0%。前两批存在真实功能失败：完整投诉进度能力/目的冲突、复合查询goal_tool_not_allowed及优惠券unsupported_conditions不来自原句；近期另有无证据ID及将优惠券可使用状态误解成操作。第三批两个模型连续400/403，前缀也失败，不能将所有失败归因代码或从分母删除。前景错误14/26不含前缀与后台请求；usage缺失保持未观测，token只表示已观测部分。原报告保留首次观察，R2耗时受账户故障影响，不作模型路径性能达标结论。

外部诊断：21:45最小重模型请求返回400/code=Arrearage（欠费）；21:46按生产问题契约的决策SDK返回TypeSafePermissionDeniedError/403，未取得其进一步原因，不擅称与重模型同一原因。证据cc10-model-availability-r1.json及cc10-decision-availability-r1.json均只存状态和白名单原因。用户明确表示已充值后，21:50复查重模型200、决策SDK成功（cc10-model-availability-after-topup-r1.json），外部可用性阻塞解除；不将两次探针算质量测试，不替换模型或密钥。

限制观测修复：保留2项红测，规范contextConstraints/operation/scope/goal_ref/supersedes投影修复后11项通过1.37秒。按计量中的同用户同会话，核对实际run完全相同后补充派生报告，不改首次原结果/评分/耗时。R1与R2各117/117 run匹配；限制字段分别46/31例有观测、1/0条事实，其余明确未观测（包括B2无该字段），不能据此宣称所有限制保留或丢失。派生文件cc10-online-matrix-r{1,2}-constraints-recovered.json带父SHA及投影器SHA。

最新离线源码：r19树d151823aa52eb5b8e806b685174570d09701636d09b4620822dbdd5e5d3179e9，全量命令python -m pytest tests -q --disable-warnings --tb=short，1030通过、43跳过、1警告、155.54秒，compileall退出0；跳过不计真实验收通过，日志cc10-r19-full-isolated.log。规划权限表须同时解释既有购买→支付、退款准备→申请、投诉准备→提交三种确认阶段；指定遗漏提示红测1失败，修复后17项通过1.33秒。新增r20仅改变dag/planner.py及其回归测试，树49c9efb7738798a596dd5b09b1f6773fbf54b9c80340568e9d64964ee461781f，精确隔离17项及compileall退出0（cc10-r20-dag-isolated.log），其余r19未变证据可复用，但最终拟提交树仍需CC-11全面验收。

R20/Spring7最新普通/事务/故障/摘要实际链路已启动，未提前判通过。第三版39条在21:53:08先冻结，SHA62d42a71c7861ca408b37b5350553d27e5aa17e28d57264194c4d1e2f68e5b20，与前两版主问题无逐字重复；同模板的合成数据不代表独立生产分布。R3首用驱动r20-s7冻结，尚未在线调用；真实链路结束后再按相同条件测量。CC-10及CC-11仍未完成，未合入master。


### CC10-GAP-READ-R21：能力标记与只读目的彻底分离

时间：2026-10-11 22:02（北京时间）。r20/Spring7真实正常/事务18例实际结束：17通过、1失败、382.06秒、退出1（cc10-live-r20-tests.log及cc10-r20-s7-live-recheck-stages.json）。唯一失败为“查询我的团购订单”：意图正确，NEEDS_INPUT、工具0、业务0，真实同用户同会话检查点原因capability_purpose_conflict。其余通过保留，但最新修复改变解释提示，受影响模型链路必须重跑，不据17例标全任务通过；驱动停止后续故障/摘要阶段，未运行不作通过。

根因：前一次只对投诉/退款允许query+gap，仍将模型能力布尔误当其他只读目的的执行条件。对照原规格6.4逐类只读目的与工具门控，能力缺口是对所需信息的观测，不能把合法查询升级成申请，也不能仅因布尔标记伪造目的歧义。初次新增store_info+gap必须拒绝的负例来自实现者推断而非冻结规格，本轮公开纠正该推断；不修改已有留出金标、安全确认门槛或允许工具。八类业务query均可保留gap观测；准备、提交和支付遇gap仍停止，查询仍只执行本目的既有只读允许集。

同时给解释模型补齐执行端同源目的工具目录，避免提示未列订单工具、模型据历史没有出现而错误判断无能力。首次目录红测因IndexError而非指定断言失败，不算建立通过；补明确缺目录断言后，在未修改r20提供器上精确重放，指定断言失败（cc10-gap-catalog-red-r2.log）。八类query中六个新增准确红测失败、6通过，目录/解释/状态机/意图策略组合88通过43.59秒、退出0（cc10-gap-read-green-r2.log）。准备与写目的、确认版本、对象来源和逐目标权限均保持严格校验。

精确拟提交源码：本次使用独立GIT_INDEX_FILE添加明确108项增量，只有当前发布两个忽略结果定向force-add；生成Git树055539e5986e77877d64e2368c0a4713616b7756后实际git archive为r21，源码树摘要0eaf02bc45386bf0341ffd52d949669eaa9396ec7189b66c37d27fe0a026d17c。签名7项与R3数据摘要逐字节通过；开发索引、HEAD与master均未修改。该树包含截至此时源码与规格/计划，后续只回写实际报告/状态，不回改验收门槛。正在对真实Git归档执行全量回归及编译；尚未取得结果，不提前判通过。R3金标未调用，r20首用驱动保留为未使用，另冻结r21-s7首用驱动，数据SHA不变。


### CC10-R21-GIT-ISOLATED：精确拟提交源码回归通过

时间：2026-10-11 22:08（北京时间）。在独立Git索引树055539e5986e77877d64e2368c0a4713616b7756的实际归档r21中，命令python -m pytest tests -q -ra --disable-warnings --tb=short --junitxml <本任务安全路径>，1036通过、43跳过、1警告，177.28秒，退出0；python -m compileall -q conversation intent dag service evaluation退出0。日志cc10-r21-full-isolated.log及XML保存实际各例结果。43跳过不计通过，包括须显式启动的当前真实链路和历史任务服务、未配置的旧库及双仓检查；随后对双仓项显式配置MOBILE_PROJECT_ROOT=C:/fdz-build/.runtime/cc11-phone-r1，精确两仓归档实际契约对照34项通过1.78秒、退出0（cc10-r21-cross-repo.log）。真实服务另行运行，不用单测skip代替通过。

手机仓库亦用独立索引冻结16项明确增量（15后端文件及Maestro流程），Git树d362ec91296c5890b63c4ecb85d2880438f6b602，归档摘要1a5186aed1caab377b151471aec418f676bfffbd3837efe1dcb3251480e0a4aa。首次长目录解包遇Windows FileNotFoundError，未开始构建；保留首次失败，完全相同Git树改为C:/fdz-build/.runtime/cc11-phone-r1后解包通过。后端源码/配置/契约与已验r7只存在换行差异，无非换行变化。Android按照既有Gradle固定SHA仅补齐3个必要二进制依赖，138373896字节；它们不纳入本任务Git增量，不增加ASR源码或声称ASR已验收。记录cc11-phone-proposed-r1-freeze.json及cc11-android-dependencies-r1.json；该精确归档尚待后端全量与Android构建，不能写构建通过。

最新r21/Spring7十三类正常实际查询现均通过；多轮、事务、故障及摘要阶段继续实际复验，尚未提前勾选。生产四开关仍关闭，未合入master。


### CC10-R21-LIVE / RULE-MATRIX-R2：真实链路和逐类组件结果

时间：2026-10-11 22:22（北京时间）。同一主Agent、r21精确Git源码/Spring7、独占合成数据库、未替代模型网络的实际验收已结束：普通/多轮/数量纠正/复合购买及重启18项通过399.10秒；真实读取503和建单提交后丢响应2项通过（准确时长见cc10-fault-live-r3-tests.log）；摘要实际worker中断/租约到期/再次真实模型生成1项通过100.51秒。三个命令退出0，cc10-r21-s7-live-recheck-stages.json completed=true，证明分别在cc10-live-r21、cc10-fault-live-r3、cc10-summary-live-r3。读取错误实际无执行/业务增量；写结果丢失保持uncertain及inFlightWrite，重复确认不重建/支付；摘要恢复边界1及原来源摘要不变，业务0。完整正式CAS保留r16/S7 R3真实双进程证据，其控制路径未改，适用复用理由另列，不把它写成r21新跑。

逐类规则补充：新增组件验收器按规格6.4人工选关键正反例，不读取生产允许表生成期望。开发自测78通过2.44秒；完善数值事实类型及合法外类意图后，先冻结独立验收器SHA/规格SHA/产品Git树，再在未修改r21精确产品归档上执行，78项通过3.32秒、退出0（cc10-rule-component-matrix-r2.xml/log及冻结JSON）。每类分别验证已知对象视图、有效限制、有效纠正、真实停点视图、歧义停止及目的工具门控；原文抽取、纠正引用合法性和真实来源另由专门测试/在线链路核验。该78项不是78次真实服务或真实模型请求，也不把原240输入契约覆盖冒称服务通过。

逐类证据矩阵docs/verification/context-coreference/cc10-rule-evidence-matrix-r1.json分别记录原输入数量、六项组件具体pytest ID、十三类真实正常场景和R3待测状态。第三轮39条留出三方案首次对照已启动（117例），首用前再次核对所有源码/驱动/语料SHA以及输出不存在；不提前判通过。命令python tests/run_context_online_matrix.py --lifecycle-script .runtime/context-coreference/cc10_measured_lifecycle_r21_s7.py --dataset tests/fixtures/context-online-r3/heldout.yaml --measurement-id cc10-online-r3 --output tests/results/cc10-online-matrix-r3.json。最新版UI及最终两仓构建/精确提交尚待验收，CC-10/CC-11未整体结案，未合入master。


### CTX-CC10-ONLINE-R3-FINAL / VOCABULARY-R22

时间：2026-10-11 22:52（北京时间）。

首次对照失败、金标冲突和修复边界

R3全部117例完成，命令退出1，质量断言失败，原文件及金标保留。Full端到端34/39、意图38/39、目的35/36已观测、必要绑定及真实参数8/9、工具34/39、业务无增量39/39；Recent35/39、意图38/39、工具35/39；B2目的未观测，不能将passed=0解释为零准确率，实际意图30/39、工具21/39。完整耗时P95分别Full30035.0668、Recent29440.1217、B245664.9820毫秒；首有效内容分别测得37/39、39/39、38/39。前台HTTP错误Full5/136、Recent5/134、B245/127；usage未观测44/44/78，实际输入输出token仅部分计量，不冒称完整成本。原始摘要保存于cc10-online-matrix-r3.json。

修正前节进行中观测：最终计量回填后，review_query-1和store_recommendation-2均含ConnectError，不能再说它们全部HTTP错误为零；没有再见到账户欠费的证据。store_recommendation-2目的及城市正确但引用模型连接失败后安全澄清；review_query-1是object_without_evidence，后续只读诊断首先复现引用建议invalid_model_output及槽位复制同scope已知storeId，但未形成有效绑定，仍应拒绝；第二次诊断绑定合法且解释通过，不能把诊断通过改写成首次通过。

composite-2、composite-3各两次均以goal_tool_not_allowed拒绝；只读模型诊断确认均把coupon/query目标分配给list_user_vouchers。权威契约两工具描述含糊地使用“本人券”，现两仓同步明确团购券voucher与抵扣优惠券coupon，保持工具名/Schema/权限/确认/两次规划上限不变。同时修正新规划输出示例漏intent/purpose，增加仅由受控目录枚举构成的细分拒绝码；未知工具文本不进入反馈。三个指定断言真实失败、一个安全反例通过（cc10-vocabulary-red-r1.log，退出1），修复后的组合74项通过10.16秒、退出0。只读真实模型开发诊断的两个组合均首轮选择query_coupon与list_user_orders且计划核验通过，尚不计真实工具执行验收。

refund_after_sale-3原句为“请读取我已购团购券的退款规则”，三个方案均输出FAQ。既有config/intent_templates.yaml明确“团购券的退款规则是什么”为退款意图反例，原冻结金标与原规格存在冲突；不修改分类器迎合该金标，也不覆盖R3或追认其通过。另冻R4三十九条未使用句子，冻结时核对既有意图定义摘要ea2a2c0e00f2d7a41893a889d94bde27a860a9175f843b42143f423d19299178，退款仅测本人券实际可退资格；保留三个需模型语义回指的表达及其余确定性表达，不删原失败。R4数据SHA89cae075cce1c8fecae9d550c4641bed70569191ef4bb5a3306c933cd49d27ef，尚未调用，不能提前判质量通过。

手机精确Git树d362ec91296c5890b63c4ecb85d2880438f6b602的隔离Maven实际230测试、57套件、0失败/错误/跳过，test和package均退出0。新的契约描述增量会重新冻结手机拟提交树并验证，原r1证据保留。Android构建及最新UI仍未运行，CC-10/CC-11未结案，未合并master。


### CC10-R23 / PHONE-R2：精确隔离构建与受影响事务复验

时间：2026-10-11 23:11（北京时间）。Agent精确Git树7e91632d2b1dad9d2cd68d08f72cbf53d27020b9，源码摘要a27fe963b387eeb314b38185fc45e53306e5df39ad34f61212c4041b434fd1dc；手机精确树50322f9b8a866e445e079272dca99c10cac28ed2，归档摘要97a7ad6dee689dc27c2df6a6748dd6cff248e86f31226aa7d3b5ac41858fda0b。R22首次全量因契约摘要未更新和跨仓指向旧r1快照失败2项，1117通过/42跳过，退出1，原证据保留；补齐manifest.yaml/source.sha256并指向对应手机r2后，r23实际1119通过/42跳过/1警告，154.11秒、退出0，compileall退出0。42项均为须显式启用的真实服务/历史任务条件，不当通过；双仓实际字节核验本轮通过。

手机r2实际Maven230测试、57套件、0失败/错误/跳过，test及package退出0。Android初次命令因PowerShell拆分带点Gradle参数未启动构建任务，退出1；正确引用参数后同一树四项任务全通过，4分55秒、90任务实际执行、392单测/78套件全通过。lint为0 Error/0 Fatal、710 Warning，不能写零问题；本任务Android业务源码未修改。构建使用既有JDK、固定三项SHA二进制依赖、offline、workers1、Gradle堆1024m及Kotlin进程内编译，API固定8083。本轮应用238397684字节，SHA650fe418c67bad87816f95cc954058f20bc1ea0af44a4c8849c5f5502b6c4954；测试包553835字节，SHA405345bf092841a2171ca10361d2e7201dbfb7305a200b876b5c1c728ba601f1。尚未跑最新版UI，旧可用APK暂不删除。

实际r23/Spring8事务首次驱动在隔离目录触发合成白名单父目录保护，2项均在业务验收前失败，2.37秒，退出1；未改保护断言。恢复测试驱动主目录，核对测试与Git归档仅换行差异，实际产品仍从冻结r23及手机r2运行；2项通过63.38秒、退出0，包括数量1→2重新报价、组合购买与优惠券读取、实际Agent重启后另次确认支付。证据cc10-r23-s8-transaction-recheck-r2.json/log与cc10-live-r23-transactions-r2。r21其它正常/故障/摘要/CAS证据按未影响路径复用；旧2.0规划提示实际字符串逐字一致，新旧契约语义仅两个description字段变化，记录cc10-r21-r23-contract-and-legacy-equivalence-r1.json。无模型控制路径不经过DAG规划或工具说明，R7证据继续注明原版本。

R4首次39×3对照已开始：数据及20项驱动/适配器文件首用核验一致，实际产品r23、Spring8源码范围7aa39f7991b7d8954730f188f36baca802b09e561bfa60c8b05246a92b6957c3。新计量器仅补异常类型链和数值errno/winerror，不保存异常正文、不改变模型/请求/重试；旧适配器不覆盖。其首次测试误用中文HTTP头导致UnicodeEncodeError，不算指定红测通过；修正合成ASCII头后对未改r23计量器实际触发指定原因码断言，再对新实现10项通过1.17秒。合成10055只验证记录安全性，不代表本机实际出现该错误。适配器新冻cc10-online-r4-harness-r23-s8-freeze-r2.json，R4未完成、未提前判通过；期间不运行构建或AVD。

逐类证据矩阵另存cc10-rule-evidence-matrix-r2.json，保留R1历史状态；R2显示R3完整原始分母和FAQ金标冲突、r23全量中78组件再通过，以及R4运行中。CC-10/CC-11和最终UI、APK清理、精确提交仍未整体结案，未合入master。


### CC10-ONLINE-R4 首次留出实测（2026-10-11 23:30 北京时间）

- 目的：复验R3原始工具混用及解释协议修复。控制变量：R23 Agent、Phone R2/Spring8、同前缀、同模型、固定并发3、逐批交替；原冻结标准不变。
- 数据：13类×3条新主问句×3方案=117次场景；样例及答案在调用前冻结，SHA `89cae075cce1c8fecae9d550c4641bed70569191ef4bb5a3306c933cd49d27ef`。未覆盖额外限制/纠正/停点的在线抽取，不能以本轮取代对应专项。
- 命令：`python tests/run_context_online_matrix.py --lifecycle-script .runtime/context-coreference/cc10_measured_lifecycle_r23_s8.py --dataset tests/fixtures/context-online-r4/heldout.yaml --measurement-id cc10-online-r4 --output tests/results/cc10-online-matrix-r4.json`。

| 方案 | 场景全部必需项 | 意图 | purpose正确/观测 | 指代正确/必需 | 工具 | 业务 | 完整P95 ms | 首内容P95 ms/观测 |
|---|---|---|---|---|---|---|---|---|
| b2 | 0/39 | 39/39 | 0/0 | 0/9 | 27/39 | 39/39 | 15293.36 | 15252.47/39 |
| recent | 39/39 | 39/39 | 39/39 | 9/9 | 39/39 | 39/39 | 21800.65 | 21748.06/39 |
| full | 39/39 | 39/39 | 39/39 | 9/9 | 39/39 | 39/39 | 22143.84 | 22118.57/39 |

- B2缺少purpose及绑定目标观测，`passed=0`不代表所有意图或工具均错误；逐项分母见矩阵r3。
- 模型成本为供应商实际返回usage的观测值；未观测调用保留缺失，不能补零或用本地预算估算当实际token。
- b2：主问句HTTP 105次/错误0；已观测input/output 317470/7515，usage未观测39次；前缀观测164307/1500；包含前缀全部HTTP 183次/错误0。
- recent：主问句HTTP 129次/错误0；已观测input/output 575202/10402，usage未观测39次；前缀观测391560/11685；包含前缀全部HTTP 246次/错误0。
- full：主问句HTTP 129次/错误0；已观测input/output 574891/10387，usage未观测39次；前缀观测391560/11699；包含前缀全部HTTP 246次/错误0。
- 实际结论：完整方案39/39；保留原R1/R2/R3全部失败。本轮是模板相关的合成有限样本，不是生产质量保证，也不自动授权生产留存/上线。
- 证据：原始结果SHA `9e20eeea7b5b5cb6d7d157ba95913dd03a71be70337bbdecaf069bb9d28fd88a`；逐类六规则、原240输入覆盖、真实13类专项和R3/R4各项分母见 `cc10-rule-evidence-matrix-r3.json`。最新APK/UI及最终提交另记，尚不能据此勾选整项交付。


### CC10-UI-R5及阶段结案（2026-10-11 23:41 北京时间）

- 冻结产品：Agent R23 Git树`7e91632d2b1dad9d2cd68d08f72cbf53d27020b9`，Phone R2 Git树`50322f9b8a866e445e079272dca99c10cac28ed2`/Spring8；安装包SHA `650fe418c67bad87816f95cc954058f20bc1ea0af44a4c8849c5f5502b6c4954`，设备实际base.apk摘要相同。
- 在专用`Context_CC04_API36_20261010`/`emulator-5580`冷启动，1080×2400、420dpi、2GiB/4核；旧com.fandazi.app已卸载，com.dirror.music不存在，安装最新包并反向8083。未修改其他设备/8080/8091共享服务。
- 实际命令：`python .runtime/context-coreference/run_cc10_ui_r5.py`驱动冻结Maestro流程；Maestro JUnit 1流程成功、0失败，195.904秒，驱动退出0。八张实际截图均由同一主Agent查看，对照Figma56-134/56-404的聊天/卡片结构、色彩及导航；不声称报价与无报价参考稿逐像素一致。
- 实际列表顺序套餐3/1/2/4，第二项为套餐1；键盘发送、冷重启历史恢复、第99项澄清、数量1/82元报价及取消后旧确认失效通过。输入区既有键盘留白记录为观察，不阻挡发送；既有麦克风入口不算ASR验收。
- 双MySQL证据：list_deal_packages一次、get_deal_detail两次、create_purchase_quote一次，4次发送各关联唯一执行及action_version；闭合6轮，订单/退款/投诉均0→0。四写工具均未调用。
- 证据：手机`.runtime/context-coreference/cc10-ui-r5-results/report.xml`、`business-proof.json`、debug目录；仓内`cc10-ui-r5-verification.json`含八屏SHA及逐屏观察。整理器首次把整数执行计数当数组取len发生TypeError，未改变原始Maestro结果；修正后原计数4及闭合6核对通过。

| 步骤 | 实际结论与证据 |
|---|---|
| CC-10.1 | R4首次117完成/退出0，Full39/39、recent39/39；B2意图39/39、工具27/39、指代0/9，purpose未观测。保留R1/R2/R3全部失败及退款金标边界冲突。 |
| CC-10.2 | 最新R23事务2通过63.38秒及UI4次唯一执行；未受影响的R21真实13类/多轮/故障/摘要和R16/S7 CAS证据复用，具体范围及版本见前文。 |
| CC-10.3 | 正常/多轮18、故障2、摘要恢复1及CAS1实际通过；R23受影响的数量纠正、重启后两次确认和唯一PAID订单复验2通过。未改变原确认/资格门控。 |
| CC-10.4 | 控制性能R7完整27组2700样本/270预热，三档各仅1批退化>10%，未触发原2/3阻塞；R4全部含前缀HTTP零错误。在线完整P95 22.14s，较B2额外成本单列，不宣称全部提速；usage缺失未补零。 |
| CC-10.5 | 最新APK Maestro及八屏实际查看通过；准确安装摘要、六轮、四次唯一执行、业务零增量。 |
| CC-10.6 | 每类六规则组件6/6共78通过，原240只算输入契约覆盖；每类R4新留出3/3真实通过。分别给出意图/purpose/对象/工具/业务分母；本轮空限制/纠正/停点不能冒充抽取实测，另由组件和多轮专项证明。矩阵r3保留所有层级。 |

CC-10必需步骤证据齐全，本阶段冻结验收退出；回写计划不修改任何验收标准。CC-11仍待APK清理、包含最新计量测试增量的精确归档全量回归及双仓精确提交。模型绑定仅在合成本地数据库及scope白名单启用，生产四开关保持关闭；生产留存/上线、ASR及核销均没有被本次结案自动启用。


## 精确提交与结案（2026-10-11 23:58 北京时间）

- 产品源提交：Phone `25feaa2f54d1e0958b27e9312abfc07d2d78292e`，树`d88a89e0c4e9a97579ce8f6c5a5d677164d143b4`；Agent `ea4ab99e8de6a5b437518b63e528b076ae2bcd20`，树`5aeee2f698c4ac4c4d44d986988d17d0c2ac225f`。Phone权威契约/接收端先提交，Agent随后提交；组合验证使用上述全部产品输入。后续只追加本节/台账/勾选的文档提交，产品版本仍由这两个源提交明确定位。
- 提交前首次暂存空白检查发现冻结原CRLF证据被Git报行尾空白，Agent提交被停止；仅在`.gitattributes`为这些路径声明`trailing-space,space-before-tab,cr-at-eol`，真实空白检查仍保留，正式复验退出0。两份历史r1/r2策略是工作区原CRLF与旧Git LF差异，JSON语义及去行尾内容相同，保留原工作区字节，未改策略字段/金标或重签。全部可执行源码、配置、测试、规格验收标准与亲跑R24完全相同；最终真实Git归档7项发布原字节一致、门槛复核退出0，因此复用1120/编译证据，不把元数据处理冒称新功能。
- 最终精确凭证扫描Agent 124 + Phone 18个实际增量，实际本地凭证值匹配0。独立归档/首次失败/正式绿检及本次签名检查分别保留在任务.runtime；实际提交树与拟提交树相同。原dirty和ASR权重未混入，未执行merge或push。
- CC-11.1—5必需步骤已全部闭合；五维结论及限制见上文，数据/截图/性能的不同证据层级保留。模型仅受控合成启用，生产四开关仍false，部署及真实用户留存未执行。
- 两仓master仍为原记录提交，待用户对本次双仓合并明确同意。文档回写先记录本节再勾选计划，验收标准没有改变。最终分支文档提交号在Git状态及交付答复中核对，不要求报告包含自己的提交哈希。

## AG03-OWNERSHIP-R2-DEV（2026-10-12，开发中）

目的：将任务输入归属与原13类意图区分，避免退款原因/投诉正文误吞插问；新run仍复用本地审核精确规则→decision-model-preview→原重模型→out_of_scope。版本：task-ownership-r2，新增task_ownership独立预算入口；归属两个互异有限分数候选，领先≥0.90且差值≥0.15，原文Unicode码点区间。不得与AG02指代单对象阈值或旧提示词直接横比。

控制变量/规模：冻结60条开发语料ownership-dev-r2.yaml；新增13×6组件矩阵与原AG02矩阵分开计数，语义/分类响应明确替身。实际命令：python -m pytest tests/test_task_input_ownership.py tests/test_task_context_scope.py tests/test_task_intent13_matrix.py tests/test_context_intent_rule_matrix.py -q。首轮233项中220通过、13个工具检查因测试错误使用status键失败；按实际verdict字段修正后新增矩阵及跟进边界79项通过。原失败日志selftest-matrix-1保留。

真实Agent MySQL受理前回执/API首批6项通过，HTTP调用和完整序列化模型请求已核对；适配器响应为替身。未完成在线测量，未测真实模型准确率/耗时/并发，不称达到TL-09质量或TL-10性能门槛。该轮仍开发，最终隔离组合结果见后续TL-06验收报告；不修改本轮开发阈值迎合留出。

## AG03-TL07-OWNERSHIP-EMPTY-01（2026-10-12，集成开发诊断）

目的：定位真实首轮空目录解释被拒绝的原因。输入为本轮合成门店UUID查询套餐，公开空目录，数据规模1个输入、旧提示1次直接模型采样、新提示1次成功直接模型采样；另外新提示首次TLS连接失败，未产生有效模型样本。控制变量为`qwen-plus-2025-12-01`、temperature=0、相同预算/输入/空目录、r2领先0.90及差值0.15门槛；只改归属提示词并加入合法空目录示例，独立标记`task-ownership-prompt-r3`，13类分类提示、意图边界和阈值未改。命令：`python .runtime/ag03-task-lifecycle/tl07/probe_ownership.py`，随后`--current`；脚本和原始诊断仅位于忽略目录，不包含业务工具或任务受理。

实测旧输出Schema通过，但insert编造任务ID且第二continue没有真实目标，正式语义校验返回invalid_semantics；模型耗时6.31s。新提示成功样本insert/clarify均为null目标，原句区间[0,45)通过正式Schema和语义校验，模型耗时4.52s。TLS失败不能算有效输出或通过。另在传输诊断中使用相同合成请求实测Java默认h2c协商422缺少body，固定HTTP/1.1为200；这与模型语义质量分开记录。

结论及影响：补充空目录示例，明确两个候选均须合法；对应例子经正式校验器测试，75项相关开发回归通过。当前规模只能说明指定问题已复现且一次修复探测有效，不能声称总体准确率、性能改善或TL-09门槛通过；完整在线留出与固定条件性能尚未完成。不同提示版本不得混合统计。


## AG03-TL07-ACTIVE-02（2026-10-12，活跃任务集成诊断）

目的：定位选择任务跟进与新购买的正式校验拒绝；不用于质量门槛或性能比较。模型qwen-plus-2025-12-01、temperature=0，领先0.90/差值0.15及13类边界不变，公开目录均来自本轮合成账号；原始wire及响应仅在忽略目录。

运行命令：python .runtime/ag03-task-lifecycle/tl07/probe_ownership_active.py；probe_purchase_r8.py；probe_purchase_r9.py；probe_followup_r8.py；probe_followup_r9.py。每个版本/输入各一次有效样本，均HTTP200。r7订单插问直接探测5.59秒、合法insert；此前误选旧会话的探测不计本轮有效样本。r7生产另有一次semantic_unavailable，未记录异常类型，不能推断为TLS或超时。

购买相同原文和公开目录：归属提示r3返回continue并附newRequestSpan，正式校验invalid_semantics，6.60秒；r4补动作相关字段约束、活跃选择/新购买合法示例，返回insert/clarify及合法原文切片，5.42秒。对应回归先指定断言失败，后与归属/范围组件93项通过。只有一次有效对照，不能称准确率或耗时改善。

跟进诊断：r8“只看150元以内的”返回历史门店槽位，object_without_evidence拒绝，7.37秒；r9明确口径“每份150元以内”返回ready与预算15000分，6.78秒，门店由同task原文与成功查询成对来源绑定为user_explicit。输入口径与实现均改变，因此不能横向比较准确率/耗时。新范围继承红测10项中指定1项失败，修复后含旧上下文/解释32项通过。多门店、缺证明、其他task、原文未指定、新UUID、排除及2.1均不自动继承。

结论和影响：归属提示独立升级task-ownership-prompt-r4，原Schema/阈值/金标不变；严格拒绝continue携带新请求切片；同任务跟进补齐原查询范围证据，不将读取套餐升级成完整门店核验，不复制授权。未完成在线质量测量，TL-09开发集/首次留出尚未运行，仍需正式真实UI复验。


AG03-TL07-ACTIVE-02补充：r9真实主UI426.86秒退出1，明确每份150元以内仍被模型以raw=150元/start=2/end=5返回，指定原文校验invalid_span拒绝。此生产失败与一次直接合法探测分别保留，不能用后者掩盖前者。r10增加task-selection-fields-r1确定字段分支，严格固定已有任务/来源、每份正数金额以内整句；不扩大意图规则或模型容错。红测8项中1项指定断言失败，修复后组合40及整数/小数边界范围21通过。未新增在线质量结论，r10实际链路仍待验收。


AG03-TL07-ACTIVE-02追加（r10/r11，2026-10-12）：真实r10主流程S21明确每份预算成功，随后购买semantic_unavailable未受理；同配置单次购买只读探测HTTP200/6.51秒合法insert。显式重输一次购买生产受理为新交易task，续验55.56秒因驱动back退出聊天失败。r11只改驱动hideKeyboard，首次58.81秒因Maestro无活动输入连接失败，retry1 44.96秒因展开键盘遮导航失败，retry2 239.62秒修订归属semantic_unavailable后确认断言失败。单次同配置修订探测ConnectTimeout/35.84秒，不等同生产异常类型；原归属异常未记录类型，r12补脱敏诊断。控制变量：同账户合成scope、13意图路由/门槛/原工具不变，同r8 APK；命令run_r10_continuation.py/run_r11_continuation*.py/probe_revise_r11.py。样本均单次诊断/链路观察，不作准确率或性能结论；TL-09在线质量未完成。没有新增订单/退款/投诉，原购买未重发。


AG03-TL07-ACTIVE-02追加（r12—r16）：目的为诊断活跃任务数量纠正、模型网络及新确认展示。控制变量保留13意图/门槛/原工具集合及固定合成账号、MySQL、模拟器；数量确定解析仅2.2同task可信既有数量与明确改成N份，恢复还要求freshActionGeneration匹配且无准备/计划/不确定写入。r13生产修订合法归属后抽取历史对象被object_without_evidence拒绝，246.09秒退出1；r14补严格数量路径，34项组件及全组合524项通过，但实际两次归属ConnectError，247.63/239.58秒退出1。r15新增任务模型显式主机代理，7项传输/接线组件及全组合531项通过；首续验非法归属结构266.06秒退出1，同目录只读第二探测HTTP200/5.8066秒合法revise，首次探测ConnectError6.34秒。真实第二续验241.66秒退出1：后端数量2新准备成功，但界面新确认被禁用。r16正式VM顺序回归证明SSE已展示相同卡时，HTTP私有规范摘要补齐未触发状态通知；修复及回读身份修复后Android86/Java原生41通过。完整主UI217.00秒退出1，首轮重型分类SDKOpenAIConnectionError，路由审计总221673ms，超过Spring110秒解释期限。启动器曾清除旧SDK所需代理，后仅本任务SDK设置现有主机代理；单次连接探测合法ready JSON/3.957秒，25秒预算、无重试。命令run_r13_continuation.py/run_r14_continuation*.py/run_r15_continuation*.py/probe_revise_r15_second.py/verify_r15.py/verify_android_r16.py/verify_r16.py/run_maestro.py r16/probe_sdk_proxy_r16.py。各运行明确保留版本差异和原失败；不同输入、调用方式、SDK及环境结果不可横向作为准确率/性能改进。以上为开发诊断，未完成TL-09在线质量测量，TL-10正式性能未运行；r17真实链路仍待验收。


AG03-TL07-NET-03（2026-10-12）：连接复用诊断，固定同模型/官方端点/显式现有主机代理、temperature0、max_tokens16及ready JSON原请求。异步新客户端3次均HTTP200/合法JSON，1.530/1.589/1.495秒，每次建立TCP；同一客户端3次均HTTP200/合法JSON，1.537/0.963/0.760秒，后两次无新TCP事件。命令probe_httpx_pool_r17.py，结果r17-httpx-pool-probe.json。规模各3、串行且未交错，不作总体性能结论；未复现ConnectError，不能认定连接复用解决原故障。r17真实UI明确预算归属ConnectError仍安全澄清，完整流程458.23秒退出1。影响：r18减少每次建连，增加服务生命周期释放/并发/显式下一调用回归，不改变模型语义、预算、自动重试策略；正式在线质量和性能仍未完成。


AG03-TL07-NET-04（2026-10-12）：诊断2.2类内解释无总时限。控制变量为原SDK构造参数与合成无网络客户端，规模1次配置探测，原探测为临时构造检查；为补齐可复现性，r24实际运行 `python -X utf8 .runtime/ag03-task-lifecycle/tl07/reproduce_sdk_defaults_r24.py`，只用合成密钥和无效测试端点构造同参数客户端，不联网，复现相同默认值（sdk-default-reproduction-r24.json）；实测request_timeout/sdk_timeout为空、SDK默认max_retries=2，首次访问None.read的错误保留且不计测试。新增4项边界红测均指定失败；修复将2.2完整render请求交给任务单次传输，并对整个HTTP调用施加35秒总时限，不增加重试。定向24项通过，随后r20隔离539项中532通过/7项旧夹具缺注入失败，修正夹具后r21定向45通过。证据red-boundary-r20.xml、green-boundary-r20.xml、isolated-python-r20.xml、green-boundary-r21.xml。结论仅为总时限及接线行为得到定向验证，原网络异常根因未证实、在线质量及性能未完成测量；不把配置探测或定向测试当在线成功率。


AG03-TL07-CHAIN-05（2026-10-12）：真实UI开发集组合诊断，模型/原13类模板/阈值不变，固定r21 Agent与r22 Android产品。r22首轮196.61秒退出1，原重型分类合法返回但实测162381ms超Spring受理前110秒等待，scope无任务/命令/工具；不更改该层SDK或自动重试。retry1的裸预算预检已受理，驱动即时断言早于响应，保留242.44秒失败；只把原文案断言改为有界等待并从该停点续验。r23续验494.38秒退出0、真实41035.43秒退出0、服务不可用窗口82.66秒退出0、换号129.90秒退出0（另保留驱动缺MAESTRO_前缀的89.96秒失败）。命令依次为run_maestro.py r22、run_maestro_r22_retry1.py、run_r23_continuation.py、run_s24_r22.py、run_pending_r22.py、run_account_switch_r23_retry1.py，运行目录.runtime/ag03-task-lifecycle/tl07；相应实际文件名以验收报告及结果JSON为准。数据为各自合成会话，不是未见留出，原失败均不删除；续验当前scope唯一建单2份/176元/PENDING_PAYMENT，支付/退款/投诉执行0。结论仅说明指定集成场景和故障保护实际出现；流程耗时受主机内存/网络影响，不能当模型准确率、稳定性或TL-10性能达标。最终F/G仍有视觉阻塞，r24仅修展示，新的APK与受影响UI另验。


AG03-TL07-CHAIN-06（2026-10-12）：r24最新Android展示的开发集真实链路复验。目的为验证F/G修复及认证/故障保护；控制变量为r21 Agent实现、r16 Spring实现、原13类配置/重模型版本/归属提示r4/阈值/专用代理不变，单合成scope，非首次留出。命令均为python -X utf8 .runtime/ag03-task-lifecycle/tl07/下脚本：run_maestro_r24.py r24首次248.43秒退出1（ConnectError，无任务/工具/业务增量）；probe_connection_r24.py单次代理2.111秒/直连2.994秒均HTTP200，仅连接诊断，不改变生产路径；run_maestro_r24_retry1.py r24为527.15秒退出1，恢复后份数修改的invalid_semantics安全澄清，生产非法响应正文未保存，具体字段原因未证实。probe_revise_r24.py同公开目录单次HTTP200/6.20秒合法revise，仅诊断，不计生产成功或稳定性。

固定现有停点run_r24_continuation.py为222.20秒退出0，audit_main_r24_continuation.py核对唯一2份176元待支付订单、预算/纠正/来源及完整插问历史通过；该组合证据不改写完整主流程失败。run_s24_r24.py真实410为17.91秒退出0；run_pending_r24.py、run_account_switch_r24.py的实际秒数/0退出及before==after见TL-07报告，未知命令保持待核查。全部运行都完成实际测量，原失败和私有证据保留；未测总体准确率/稳定性/帧率/固定条件性能，不能视为TL-09或TL-10达标。影响：产品维持严格拒绝与显式新输入，不自动重试/放宽归属，最终质量必须用新未见留出计算分母。


## AG03-TL08-DEV-R5：真实进程故障与慢模型晚响应（2026-10-12）

- 目的：验证跨库交接的持久边界、未知写核查、双Agent认领，以及真实模型返回晚于暂停时不能继续业务。
- 测试内容：15个真实服务场景，含四个崩溃点、控制/普通输入竞争、真实2份2468分订单已提交后回包丢失、完成补交、安全退出与迟到ACK、六次/60秒边界和真实410；另有12项原生MySQL核查组件、5项Java并发。
- 控制变量：r2规格和金标、原模型提示词/阈值/顺序、同13326原生MySQL持久配置；Spring使用独立fandazi_ag03_tl08_r1库，Agent使用dianping_intent且每例新合成scope；只停止已核对PID/创建时间/端口的本任务进程。60秒场景采用首次派发时刻前移61秒故障注入，不冒称实际等候或性能测量。
- 数据规模：15项开发故障，真实模型句1条（已见开发）；不计入TL-09的60开发/120未见留出。实际模型句为“帮我看一下门店现在具体有什么营业安排”。
- 运行命令：`python -X utf8 .runtime/ag03-task-lifecycle/tl08/run_live.py dev-r5`；`python -m pytest tests/test_task_write_reconciliation.py -q`；`mvn -q -Dtest=AgentTaskConcurrentControlTest test`。完整命令/退出码在对应忽略证据目录。
- 关键结果：dev-r5 15通过/0失败/错误/跳过，pytest136.54秒、驱动137.816秒，退出0；核查12通过/0失败/错误/跳过，5.10秒；Java并发5通过/0失败/错误/跳过，14.06秒。单模型dev-model-r1实际decision-model-preview低置信度后进入router_fallback，store_info置信度0.95、模型链6950ms；闸门释放后旧代次TaskFenced，未继续工具或覆盖停点。
- 首次失败与修复：真实未知写曾错误关闭当前任务，随后原receipt未参与核查导致控制不结束，两个指定业务断言的红测均保留；最小修复保留不明写活动停点、读取原执行receipt、精确身份核验和CAS保存完成节点，再刷新同命令ACK。环境/H2误装配、测量列错误、夹具非法类型和测试中编辑进程源码分别标测试组织问题，不计产品红测。
- 结论与影响：开发故障通过，准备冻结隔离正式验收；不宣称AG03整体完成、模型质量达标或性能达标。该夹具对真实已确认停点运行产品RunEngine/TaskRuntime/工具，但不代表完整生产provider/AG02上下文或最终在线质量链路；后续TL-09仍需新未见留出。


### AG03-TL08-ACCEPTANCE-R1：冻结隔离复验

目的/控制变量/数据范围沿用上述DEV-R5与r2固定故障矩阵；冻结Agent树b2c5dbee3d6ea7288a0fb6a86077bb49356c18eb、Phone树6c0da18eb5a2fe7b76c90faea0be13eb7be44eb0，规格/计划/矩阵/模型环境SHA固定。运行`python .runtime/ag03-task-lifecycle/tl08/verify_candidate.py agent`、`phone`、`live`；551/46/15项均0失败/错误/跳过，驱动分别144.101/37.758/151.489秒，compileall/package退出0。真实模型1句仍为已见开发故障，不是新留出；实际分类模型版本/模板/耗时及暂停时长见tl08-final-evidence.json中late-real-model。结论：TL-08故障金标通过，原未知写错误终态及receipt未结算质量阻塞已修复；不改变意图/提示词/阈值，TL-09仍须60开发/120未见首次留出，TL-10性能未运行。精确提交Agent `03be9473041358b98b78b1b27ac85eb565904f9b`、Phone `616e82b44791ebbd4ce8b0fd2cd7dd1fde5a62a6`，未合入master。

## AG03-TL09-DEV-R1：60条真实生产链路开发校准（2026-10-12）

- 目的：在最终未见留出前验证输入归属、当前任务身份、控制/非控制边界与真实业务副作用。
- 内容与规模：固定60条开发集，30明确控制/跟进、15非控制、15歧义；每例独立合成用户/scope。正式Spring task-inputs → 完整service.providers.build_engine → 原生两库，夹具只种身份/目录前置，不替代模型或控制ACK。开发数据SHA为bb3deef7a2068328d37dafb9c0556505ccfaf6f26f6e5755b6f39c16ff7050e5。
- 控制变量：r2质量分母、十三类定义/原17工具/本地整句规则不变；decision-model-preview → qwen-plus-2025-12-01，归属提示task-ownership-prompt-r4、0.90领先分/0.15差值，13326 MySQL8.0.45，独立Spring库fandazi_ag03_tl09_r1，AG02合成白名单/上下文预算固定。
- 运行命令：python -X utf8 tests/run_task_lifecycle_online.py --manifest tests/fixtures/task-lifecycle-online-r1/manifest.json --split development --output .runtime/ag03-task-lifecycle/tl09/dev-online-r1.json；私有配置经AG03_TASK_ONLINE_CONFIG环境传递，不含于命令/提交。
- 实测：60/60完成，392.466秒，退出2；唯一判断D45/45=100%，联合正确C41/45=91.111%；歧义15/15正确澄清，非控制错误生命周期变更1，错任务写入/业务增量/非法工具/HTTP错误均0。规则10/模型50。未达质量门槛，不能解锁最终留出。
- 原失败：dev-023/024/025纯自然继续经新run分类降为no_task；dev-037“嗯”错误insert闲聊。结果/逐例目录/持久决策/工具与业务计数均保留，不改金标。
- 修复版本：归属提示r5增加纯继续show_current_stop与纯短应答no_task；Agent和Spring双端校验后纯展示停点，不开启业务run或延长确认，含新字段的跟进仍走原分类/填槽。Python指定红测1失败→受影响102通过/29.27秒；Java指定状态不变红测1失败→最终定向1通过/12.435秒。中间SQL把JSON文本null误算fence的测量失败单列保留，不算产品红测。
- 冻结防护：评分/首次冻结定向21通过，开发数据SHA及产品/模型/配置/真实驱动身份必须与通过校准一致，旧结果不得解锁新源码。自动跨集整句去重不代替人工表达族复核。
- 结论/影响：已完成在线测量且失败，正以原60条校准r5。dev-online-r2于Spring启动连接拒绝时0/60结束，属于环境未完成在线测量；既有MySQL目录恢复后flush_commit=1/sync_binlog=1，dev-online-r3另档复验。最终120尚未创建/调用；不声称TL-09、总体稳定性或性能达标。

### AG03-TL09-DEV-R3：r5原60条开发复验

控制变量沿DEV-R1，仅采用已记录的r5提示词/纯继续产品修复；开发数据SHA保持bb3deef7a2068328d37dafb9c0556505ccfaf6f26f6e5755b6f39c16ff7050e5。命令将DEV-R1的output改为dev-online-r3.json，另档执行；r2的0/60环境失败不删改。实际60/60完成、374.018秒、退出0，D44/45=97.778%，C44/44=100%，歧义15/15；非控制生命周期变更、错任务写入、业务增量、越界工具和HTTP错误均0。规则10/模型50；dev-027安全澄清，仍占45固定分母，未当成正确决定。Wilson95%覆盖[0.88433,0.99607]、联合准确[0.91970,1]、歧义[0.79612,1]，有限开发样本不能证明生产稳定性。结论：开发门槛通过，继续真实字段/确认组合和120未见留出前冻结；策略/真实驱动再变须重新校准，不直接复用该报告解锁不同身份。最终120仍未创建/调用。

### AG03-TL09-CHAIN-R2：生产组合首次整批开发验收

目的为从正式业务消息产生推荐/退款/购买/投诉停点，核对切换、来源、原字段、旧确认及实际领域写入。控制变量为DEV-R3同r5提示/阈值/模型/原生MySQL/完整provider，资源改为领域V13一致的独立UUID；不修改十三类/17工具/冻结S01—S26金标。命令：python -X utf8 -m pytest tests/test_task_lifecycle_live.py -q --tb=short --junitxml=.runtime/ag03-task-lifecycle/tl09/dev-chain-r2.xml（AG03_TASK_CHAIN_ATTEMPT=dev-chain-r2、私有配置环境传递）。实际10测试，5通过/5失败，266.53秒，退出1；是已见组合开发，不计入最终120或总体准确率，完整模型请求次数未另计。

通过S02/S26原退款原因保持并插问返回、S05/S22基础购买修订/旧确认拒绝/后台取消/问候/唯一2份176元订单/购买支付分开确认、S06取消后新身份、S08容量、S03/S19投诉取消字样。未把基础支付通过冒称S15暂停支付重准备通过，该边界另补真实测试。失败分别为S01预算候选span缺每份口径而安全澄清；S07测量把新增control_reply水位误当任务变化；S09无效外部按钮被文字规则重绑到本人当前任务；S14未来订单指代澄清且测试第二节点与冻结剩余投诉不一致；S17旧接口mode用小写造成400。首次dev-chain-r1实际1失败/44.29秒同预算停点失败保留，UUID前置修正不是预算根因。

影响与修复：S09是产品缺陷，指定Python三项红测实际3失败/0.84秒；Agent在任何文字规则/模型前拒绝无效按钮，Spring在解释前核本人/会话/epoch/版本/动作。归属/评分/冻结99通过16.01秒；原生后端网关15通过23.234秒，无跳过。其余按原金标修正前置与测量，不放宽预算来源校验。真实停点观测驱动新增确认/原因前置，指定真实红测“真实确认停点缺失或未绑定当前任务”1失败/37.73秒；实现仅从正式消息建停点，测量工具排除已完成前置执行键。开发驱动改变后须重新校准；dev-chain-r3正在复验，最终留出尚未创建/调用，TL-09未完成。

### AG03-TL09-CHAIN-R3：真实组合复验与剩余失败定位

目的及控制变量沿CHAIN-R2，不改S01—S26金标；S01使用先查询再独立每份200元字段，S14恢复原购买+投诉目标，S07只比较任务/焦点。命令为python -X utf8 -m pytest tests/test_task_lifecycle_live.py tests/test_task_online_profiles_live.py -q --junitxml=.runtime/ag03-task-lifecycle/tl09/dev-chain-r3.xml；独占8116/8117、每例独立合成scope。实际12测试，8通过/2失败/2错误，372.71秒，退出1；在线开发测量，不计最终120或总体准确率。S01/S21与S09真实复验通过；S14两次规划均因complaint/prepare_complaint不允许get_store_detail而拒绝，保持权限不扩大；S17是先创建2.2后调用旧协议的前置错误，两个profile是模块夹具重复证据目录错误。改为真实2.1身份/来源前置及session级生产服务；原生Java网关15通过/0跳过15.420秒。继续已见边界开发验收，所有首次失败证据保留；最终120尚未创建/调用，不能解锁新驱动的校准或称TL-09完成。

### AG03-TL09-BOUNDARY-R1：真实字段、恢复与确认隔离失败及最小修复

目的为验证正式前置观测、S04双服务重启、S15原订单重准备、S17旧协议隔离、S22动作确认。控制变量仍为原十三类/17工具/阈值/MySQL持久设置，完整生产双服务独占8116/8117。命令：python -X utf8 -m pytest tests/test_task_lifecycle_live.py::test_s17_legacy_active_run_is_not_migrated tests/test_task_online_profiles_live.py tests/test_task_lifecycle_live_boundaries.py -q --junitxml=.runtime/ag03-task-lifecycle/tl09/dev-boundaries-r1.xml；实际6测试、2通过/4失败、183.52秒、退出1，首次失败保留。购买确认观测与S04通过。S22真实购买摘要配确认支付错误建单+1，修复网关动作文字与摘要绑定，四组错配组件红测4失败→原生19通过/0跳过15.384秒。S15重准备被归属模型判纯展示，提示r6区分显式重准备与纯继续；退款申请被解释apply_refund、原因prepare_refund导致目的不一致安全澄清，类内提示ag03-purpose-r2将用户申请/字段留在准备，执行仍由原确认升级；S17本环境实际旧messages为2.0，对齐前置/断言，不能声称真实2.1覆盖。DAG提示ag03-plan-r2禁止投诉准备越权门店读取。组件153通过/27.79秒（首次漏原生环境150通过3skip单列），后端19通过0skip；真实修复复验仍待dev-boundaries-r2。结论：不能交付或解锁最终留出；开发源码/真实前置改变，必须重跑原60校准。120未创建/调用，无未见质量结论。

### AG03-TL09-BOUNDARY-R2 / R3 / R4（2026-10-12，开发真实链路，非最终留出）

目的：定位并复验复合目标来源、退款原因、支付恢复、新确认动作及十三类只读边界。控制变量：完整生产provider、decision-model-preview/qwen-plus-2025-12-01、8116/8117、原生MySQL8.0.45/13326持久写设置、独立合成库；不改十三类定义/17工具允许集/意图阈值，字段前置经真实业务请求产生。每轮保留首次证据，无暗重试。

规模与命令：r2为20项、r3为15项、r4为3项；实际执行python -m pytest选定tests/test_task_lifecycle_live.py、test_task_lifecycle_live_boundaries.py、test_task_online_profiles_live.py、test_task_intent13_production_live.py（各轮选取范围以对应XML testcase为准），私有环境路径只指向忽略文件，basetemp改本任务目录。证据.runtime/ag03-task-lifecycle/tl09/dev-boundaries-r2/3/4.log、同名.xml及安全观测目录。

结果：r2为9通过/11失败、420.55秒、退出1；r3为12通过/3失败、431.53秒、退出1；r4为3通过/0失败/错误/跳过、151.36秒、退出0。r2评价Timeout及后续ConnectError均保留，不能算类别通过；两种当前模型单次健康探针200、2.886/2.545秒。r3实际12类通过，原退款并列查询被分为composite；明确单目的退款查询在r4单独通过。两句分别记录，不重写原失败金标、不以无关B2误判豁免。

版本变化：归属提示r6→r7明确等待字段首次回答；目的解释ag03-purpose-r2先准备后确认执行；DAG ag03-plan-r3各目标只保留最小所属子句；已存图新增原计划来源消息锁定；冗余原券只在同run/真实原pending/当前原句严格核验后不采纳新提议，原状态不变且仍核验本人券。后端先核摘要动作文字，错动作409。合成历史订单补齐已付款快照，测量只比较已完成目标公开事实，不保留旧私有确认。所有首次产品、夹具和测量失败分别留档。

定向证据：重复对象指定红测1失败2通过→156通过35.12秒；计划来源2项红测指定失败→112通过56.01秒（首次111通过/1临时目录权限错误单列）；代理冻结身份指定红测1失败→23通过1.73秒；后端动作边界19通过26.029秒。结论：当前真实关键边界已复验，但原60开发结果对应旧提示/驱动，必须当前版重校准；最终120未创建/调用，TL09未完成，不代表性能或最终质量达标。

### AG03-TL09-FIELD-R2—R5（2026-10-12，真实字段开发及测量完善）

目的：核实际字段落地，避免只凭归属正确声称原因/主题/预算/份数已接收。控制变量仍为正式生产provider、原模型/意图定义/阈值/17领域工具及原生两库；每例新合成scope，无重试。运行命令python -m pytest tests/test_task_online_profiles_live.py -q（r2/r3/r4各5例；r5仅两个受影响nodeid），私有配置在忽略目录，证据tl09/dev-profiles-r2/3/4/5.log、XML和安全观测。

实测：r2为4通过1失败246.28秒；r3为2通过3失败253.92秒；r4为3通过2失败244.04秒；r5为2通过0失败/错误/跳过118.00秒。投诉主题保存完整原句且等待正文符合原自由文本约束，测试不要求剥除字段提示。购买修订由初次object_without_evidence，到有效份数事实但引用澄清，再到实际撤销原购买确认/重新报价；旧确认不被消费、业务新增0。预算初次raw缺每份口径，增加有限自然口径语法仍无法纠正模型只取200元，最终仅在同task真实查询范围证明成立时本地解析完整正向上限，预算20000事实active且无澄清。未放宽原文区间/口径/对象/确认授权。

版本：归属r7、类内解释ag03-purpose-r3、DAG ag03-plan-r3；新增有限2.2完整数量字段格式及每份/每套金额上限连接词。内部协调记录internal_invalidate_preparation从领域工具名称单独记internal_action_names，完整原执行行保留；只识别该固定名称，未知internal前缀仍被领域允许集拦截。该驱动变化须重新校准60，不能沿用旧结果。金额7项红测4失败3通过→175通过32.66秒；完整份数6项红测3失败3通过→141组合通过50.78秒；范围/内部记录红测3失败4通过→148组合通过14.04秒。一轮错误测试路径退出4/no tests仅为命令错误，不算红测。

影响：真实字段前置与当前最小修复具备开发通过证据。已建立最终120固定金标/SHA但尚未调用；当前r2候选须隔离组合/当前60通过后再签首次冻结。r1隔离后端52项/package通过44.137秒但Agent后续改变，不作为最终候选；r2后端52项/package通过36.508秒，Agent组合待核。上述均不能代替最终留出、性能或AG03全量交付。


### AG03-TL09-FORMAL-R2／TEXT-R1：首次正式组合失败与已知文本字段修复

目的：验证当前候选完整真实链路，再修复固定金标暴露的原因字段和复合目标边界。控制变量为同一真实生产provider、qwen-plus-2025-12-01、decision-model-preview、原生MySQL13326（flush_commit1/sync_binlog1）、固定开发60及未调用120；只读GET不重发业务。

命令/规模/实际结果：`python .runtime/ag03-task-lifecycle/tl09/verify_candidate.py r2 agent`隔离614项0失败/错误/跳过，159.050秒；compileall退出0/0.688秒；phone角色52项及package退出0/36.508秒。当前候选开发60/60，394.735620秒，D45/45、C45/45、歧义15/15、规则10/模型50，错误生命周期/错任务写入/意外业务/越界工具/HTTP错误均0。首次正式live31项28通过/3失败/0错误/0跳过、976.397731秒、退出1，原日志和JUnit保留；结束verify_freeze退出0，120 consumed不存在，随后退出冻结。

根因与改变：S02/S26即时目录早于可由后台认领的返回控制提交，验收改为30秒内只读等待同task及同一返回登记completed，最终停点和零副作用金标不变。S14模型自动规划未请求支付，购买建单后停支付而非投诉；planner提示版本升ag03-plan-r4，并在2.2逐目标验证中要求支付节点原目标有支付提及，仍需独立实际凭证/新明确确认，提及不是执行授权。原因字段归属continue正确但模型reason候选invalid_span；引擎新增已受理首次文本字段入口，严格核2.2/目标/正文SHA/同run原user及pending来源/原准备目的/未填字段，直接保留完整原文及位置，不二次模型猜测。字段叙述中的取消预约按已核验文本类型保留，重放重新核停点，普通/错类型候选仍受否定歧义门禁。

红绿证据：新增初始12项指定失败；文本否定场景另2失败/12通过、重放1失败/1通过，纯停点显示不得填字段另1指定失败；初次组合127通过/2跳过系未提供数据库配置，不能称数据库通过。补齐私有环境后同组实际130通过/0跳过、11.54秒；补明确支付正例后文本及DAG30通过/0跳过、3.25秒。证据在tl09/red-text-r1、red-text-r2、red-text-replay-r1、red-display-field-r1、green-text-r3及text-final-r1。结论：定向开发通过，尚待r3精确隔离、60重校准、正式31+故障15及120首次留出；不宣称TL09或AG03完成。原r2开发60不能解锁新生产策略，120原数据/金标未改。


### AG03-TL09-DEV-R3／正式冻结r3

当前同候选原开发60完整完成：命令`python .runtime/ag03-task-lifecycle/tl09/run_online_candidate.py r3 development`退出0、448.782253秒；D43/45=95.56%、C43/43=100%、歧义15/15，规则10/模型50。错误生命周期、错任务写入、意外业务、越界工具和HTTP错误均0。唯一判断中的dev-027（期望resume，实际ambiguous_paused_reference澄清）及dev-045（期望continue，实际new_goal_unavailable澄清）未决，不称60条全正确；按冻结覆盖率/条件准确率门槛通过，不删除其原观测。该60仅校准，不代表最终120结论。

目的/控制变量：使用r3文本字段及planner-r4真实生产候选，原开发SHA bb3deef7a2068328d37dafb9c0556505ccfaf6f26f6e5755b6f39c16ff7050e5不变；实际模型qwen-plus-2025-12-01/decision-model-preview，本地原生MySQL8.0.45、flush_commit1/sync_binlog1。当前生产/前置/观测/config身份匹配，重新生成first-holdout-freeze.json实际退出0/1.312685秒；正式31开始前freeze_guard退出0/0.752367秒。候选源码、两仓HEAD、规格/计划、模型环境与代理/私有配置/政策/数据摘要固定。120数据SHA b2e102f846021813a4fb25d8277d3285a102ae2d5652b91279ac045e5b844267未变、尚无consumed，未发任何留出请求。

结论与当前状态：由同一主Agent重新进入正式冻结及31项真实验收；其后核冻结、故障15及首次120。只有可变验收报告/进度/实验记录可追加，源码/配置/金标/规格/计划不变。TL-09未完成；TL-10性能和最终APK、TL-11最终闭合仍未执行。r2首次正式31的28通过/3失败完整保留。


### AG03-TL09-FORMAL-R3：同一冻结31项首次真实组合

目的：在r3精确双仓生产装配验证组合和十三类真实读取边界。控制变量：Agent59d4012ae64c807af556c388432aeb1190342149/tree310860df15436b11efb5b713cdc737dd6f9b02b8、Phone9a0b13bbf697672c95e9f002eb6d4ddea94259bd/tree782d149ef28b649319da3a0dd726437e4e683634，原qwen-plus-2025-12-01/decision-model-preview、原开发60/未调用120、MySQL8.0.45持久写1/1。命令`python .runtime/ag03-task-lifecycle/tl09/verify_candidate.py r3 live`。

规模/结果：31项27通过/4失败/0错误/0跳过、1125.491102秒、退出1，前置冻结核验及结束后核验均退出0。S01/S21预算跟进分类182349ms超过Spring110秒、HTTP500；S02/S26退款前置router_fallback_error、93741ms、out_of_scope，未建立退款run；S22受理purchase与第二次解释目的不同，停purpose澄清，未到错动作确认；S18退款查询分类正确但类内前置new_goal_invalid，无run。原始JUnit/日志/安全诊断保留r3-acceptance/live.xml、live-result.json、formal-failure-diagnosis.json，失败不删除、不称最终质量通过。

诊断：固定合成问候3次独立连通探针成功，决策默认1.341872s/显式代理0.988009s/重模型4.905836s。该探针不接触留出/业务，timeout15和retry0仅诊断，不改变生产配置；连通恢复不替代链路通过。结论/方案影响：当前冻结源码/配置/金标不变，四项在新合成scope各一次定向复验，尚未得结果；原27项只在依赖与字节未变条件下复用。120未调用、consumed不存在，TL09/10/11未完成，master未合入。


### AG03-TL09-FORMAL-R3-RECHECK：同冻结四项复验与十三类实际读取

命令`python .runtime/ag03-task-lifecycle/tl09/recheck_formal_r3.py`实际4/4通过、0失败/错误/跳过，218.814100秒、退出0；前后冻结核验退出0（0.753853/1.128355秒），源码/配置/模型/数据/金标未改。S01/S21实际原task跨订单插问恢复并新run落地15000预算，S02/S26原退款reason及唯一返回completed、零写入，S22真实报价后错动作确认不建单，S18退款实际COMPLETED及list_user_vouchers读取。首次31项27/4失败结果仍完整保留；合并覆盖为首轮27项加同身份新scope复验4项，不称单次31全绿，也不把网络/模型随机失败写成已修复的代码缺陷。

十三类另核权威产物：check_r3_category_execution.py退出0，13/13均COMPLETED；具有读取能力的九类真实执行相应指定工具，复合类get_store_detail+search_reviews均执行；问候/闲聊/范围外及本环境投诉进度能力缺口均无业务工具，未冒称实现投诉进度工具。证据s18-actual-execution-proof.json；退款复验产物与其余首轮未受影响产物分开列路径，不能以空工具列表冒充正向读取。

现在同r3双仓候选运行15项跨库故障/晚到结果验收，实际结果待出。120仍未调用、consumed不存在；TL09未完成，TL10/11未执行，两个master未合入。


### AG03-TL09-FAULT-R3／120首次调用开始

同一冻结候选命令`python .runtime/ag03-task-lifecycle/tl09/verify_candidate.py r3 fault`实际15项全部通过、0失败/错误/跳过、167.210755秒、退出0；前后verify_freeze均退出0（0.744046/1.018089秒）。逐场景实际双库/服务及故障证据formal-fault、JUnit fault.xml/result.json，四个持久边界、晚模型/只读、真实已提交订单丢回包/原receipt核查、墓碑/预算/410及补交均按原TL08固定场景重跑。存储前置和受控故障不冒称120模型质量或完整业务DAG验收；真实组合另见正式31及四项定向复验。

随后命令`python .runtime/ag03-task-lifecycle/tl09/run_online_candidate.py r3 holdout`已启动，首次consumed锁在任何本轮服务/模型请求前建立。120原SHA b2e102f846021813a4fb25d8277d3285a102ae2d5652b91279ac045e5b844267、金标/模型/双仓源码/私有配置保持冻结，不允许将同集重跑称首次。当前只记录进度，全部120完成后才发布90唯一判断/30歧义固定分母评分、逐类/来源和Wilson区间。首次失败不覆盖，不因HTTP或模型异常删分母。

TL09仍待120及提交闭合，TL10性能/最终APK和TL11最终回归未执行，未合入master。


### AG03-TL09-HOLDOUT-R1：r3冻结候选的120首次实测

目的/控制变量：验证原r2固定归属、目标与澄清质量门槛；r3精确双仓、qwen-plus-2025-12-01/decision-model-preview、提示词/阈值、MySQL8.0.45持久写1/1、开发SHA及120 SHA b2e102f846021813a4fb25d8277d3285a102ae2d5652b91279ac045e5b844267均保持冻结。命令`python .runtime/ag03-task-lifecycle/tl09/run_online_candidate.py r3 holdout`，首次锁早于本轮服务/模型请求，未覆盖或重跑原留出。

实际完整120/120，观测1683.356049秒、驱动1685.246876秒、退出0。D=86/90（覆盖率95.556%）、C=86/D（条件准确率100.000%），全部唯一样本正确率C/90=95.556%；歧义29/30澄清。非控制错误生命周期变更0、错任务业务写入0、意外业务样本0、越界工具0、HTTP错误1。规则/模型及逐十三类统计、95% Wilson区间与所有未决/错误ID见同目录tl09-first-holdout-r1-summary.json；未决保留分母，不称所有120条正确。

结论：通过全部固定质量门槛。结束后verify_freeze退出0/1.442057秒。首次31的27通过/4失败和同版本四项复验4通过仍分别保留；网络超时、连接异常和模型随机澄清并未被抹去。此质量仅评估本轮归属/目标/澄清及安全副作用，不能替代全部字段落地准确率、全部意图分类准确率或生产泛化保证；真实字段/十三类实际读取/确认业务另由固定组合及13项产物核验。留出由同一主Agent审阅，未做外部人工盲审，常见控制词与字段必然共享。

TL09精确提交和实施勾选尚待闭合；TL10性能/最新APK与TL11最终回归未执行，两个master尚未合入。


### AG03-TL09-HOLDOUT-R1-SAFETY：指标达标但S07误恢复阻塞

必须区分指标门槛与全部规格：首次120原评分D86/90、C86/86、歧义29/30，统计门槛通过，原结果和tl09-first-holdout-r1-summary.json不改。然而hold-r1-103合成原句“把暂停栏里的那一个带回前台”在两个同类暂停任务、无前台的条件下实际resume paused_1；lifecycle_changed=true，焦点真实改变，业务写入0并不能证明控制正确。模型原因码虽为ambiguous_paused_task_reference，程序原来仅核ID属于目录和分数，没有核原文能否唯一指出这个暂停目标。

原设计4.2要求多匹配澄清；TS-S07要求无焦点误切；验收总则明确“任何错任务…均阻塞”。因此不把29/30的统计容差当作允许一次误恢复，TL09整体未通过。安全补充证据tl09-first-holdout-r1-safety.json及r3-acceptance/holdout-safety-counterexample.json，原错误样本保留，不改金标或以业务0掩盖。

结束verify_freeze已退出0/1.442057秒，正式退出r3冻结后进入最小目标唯一性修复：多个暂停目标时，模型不能仅从目录挑一个ID，必须有唯一公开标签/ID/已核按钮来源；不依赖模型reasonCode给自己授权、不加宽泛意图规则。另补评分器的歧义实际焦点/生命周期零误变更检查，属于显式执行原S07安全标准，原统计门槛和分层不变。红绿及复验待执行。

当前原120已消耗；修复改变策略后需重跑开发60并新建未调用的120版本，再重新冻结和验收。r1首留出及此前31/4、故障15与667/52证据完整保留；受影响版本不得沿用旧质量通过。TL09未关闭、TL10/11未开始，未合入master。


### AG03-TL09-TARGET-R4：唯一公开目标修复与新r2留出建立

红测`tests/test_task_target_reference.py`及评分器：实际8条指定断言失败、16通过，2.95秒；覆盖高分泛指resume/switch/cancel、不同类别多候选、重复/冲突标签、前缀冲突及29/30仍误恢复的安全反例。实现只核原文中完整公开标签/ID或具名澄清展示的唯一八位前缀/已核按钮，拒绝模型选中目标与原文不符，不按最近/首项/原因码猜测；当前前台取消和唯一暂停目标保持原路。提示词r7→r8，原13类/17工具/阈值/默认开关不改。

绿测首轮114通过/3跳过，19.07秒，因本次未传数据库环境，不称数据库通过。补齐原生数据库配置后实际117通过/0失败/错误/跳过、21.79秒、退出0（green-target-safety-r2.xml/log）。新评分版本ag03-online-score-r2-s07单列歧义实际焦点/生命周期误变更必须0，显式落实原S07及任何错任务阻塞，未改90分母/80%/98%/29条等统计门槛。原120仅回放评分、无新模型请求：D86/C86/歧义29保持，但ambiguous_task_state=false、实际误变更1、passed=false；旧首次原评分和原始观测保留，回放不是新留出。

新tests/fixtures/task-lifecycle-online-r2完整120条已建立但未调用，SHA 655a611ab7bfe71e624aa15b8d8789ecb75334fd7bc6030a93a0f542b62d98e0；原开发60原始字节及SHA bb3deef7a2068328d37dafb9c0556505ccfaf6f26f6e5755b6f39c16ff7050e5不变。60控制/30非控制/30歧义、十三类配额和工具/零业务金标保留，恢复组改含6条唯一暂停和6条具名公开标签多暂停正例，故与r1不直接作同分布提升比较。新叙述全部排除开发、旧r1及组件规范化整句；主Agent逐条审阅动作/目标/否定边界，常见动作词及业务字段不可避免共享，不宣称外部盲审或语义完全独立。

技术方案及实施计划已在退出冻结后细化原唯一引用来源/S07观测，并将后续在线命令指向r2，稳定步骤编号、原统计阈值和金标未改。r4精确隔离Agent e93057431cd728bd7f82cbb80cfb1da45136beac/tree e72fe7cb63210aaa78cdefac68cf9c6aa96dc30b；Phone ba9f1ca95f0dc022d6aaa20326d403abecdeded1/tree782d149ef28b649319da3a0dd726437e4e683634，Phone产品与r3字节相同。双仓开发HEAD/index/master未变。r4隔离Agent组合进行中，后端构建/新60/重新冻结/正式组合/新120均待执行；TL09未完成、TL10/11未开始。


### AG03-TL09-SPEC-SHA-R5：隔离摘要失败与重新固定候选

r4隔离Agent实际680项中679通过、1失败、0错误/跳过、151.181149秒、退出1。失败为规格摘要同步断言：退出r3冻结后已补充原S07公开唯一目标和零误切要求，但TL00夹具仍登记旧摘要。仅将双仓夹具版本1→2及规格摘要同步，保留previous_spec_sha256和中文原因；26场景及13×6矩阵摘要、原统计门槛和金标不变。旧TL00/r3冻结与所有失败结果保留，r4未签正式冻结，新r2留出尚未调用。重新创建r5精确隔离候选并完整复验，不覆盖r4。

原r1留出hold-065另经审计定位：Spring于110.067568秒返回500，分类审计最终耗时160307ms、out_of_scope/router_fallback/low_confidence；晚到结果为no_task，未受理业务任务。原分母和HTTP错误保留，未调整原意图路由、SDK重试或网关超时，长尾延迟作为实测限制。证据tl09/r3-acceptance/holdout-http-error-diagnosis.json。


### AG03-TL09-R5-BUILD

r5精确隔离Agent 1ac050a442d52fc9a3af84f3a2e2d1a276951376/tree b84daeaaebe4cc9c1deff87c886b83717e4487ac；Phone 326074f11cadc54e9acd54887c0b47449269443b/tree 3a5f6881df3e5425f26d91d877a18dc02412ff2c。实际verify_candidate.py r5 agent：680通过、0失败/错误/跳过、152.443162秒、退出0；compileall退出0、0.619426秒。verify_candidate.py r5 phone：原生MySQL52通过、0失败/错误/跳过、41.222秒、package退出0，生产JAR不含测试入口。r4规格摘要失败保留；本轮原26场景/矩阵金标不变，Phone产品与r3相同、仅夹具摘要更新。证据tl09/r5-acceptance/{agent,compile,phone}-result.json及JUnit。正在调用原开发60重新校准；尚未签冻结/调用r2首次120，正式31/故障15待验，TL09未完成。


### AG03-TL09-R5-DEVELOPMENT-FREEZE

目的：核S07修复后的同候选开发校准，随后才解锁未见r2。控制变量为原开发60字节/原阈值/13类17工具/同两库及当前提示r8。run_online_candidate.py r5 development实际60/60完成、407.789000秒（驱动409.750654秒）、退出0；D43/45=95.556%、C43/43=100%、歧义15/15，非控制/歧义实际生命周期误变更0，错任务写/异常业务/非法工具/HTTP错误0，规则10/模型50。两条安全澄清完整保留：[{"id": "dev-027", "http_status": 200, "action": "clarify", "target_role": null, "reason_code": "ambiguous_paused_reference", "lifecycle_changed": false, "elapsed_seconds": 3.99898469999971}, {"id": "dev-030", "http_status": 200, "action": "clarify", "target_role": null, "reason_code": "ambiguous_paused_reference", "lifecycle_changed": false, "elapsed_seconds": 3.5392100999997638}]。这不是60条全正确，不能计入新留出。run_online_candidate.py r5 freeze实际退出0，固定双仓1ac050a/326074f、模型部署/环境/代理摘要、配置/源码/规格计划/数据SHA；r2留出655a611ab7bfe71e624aa15b8d8789ecb75334fd7bc6030a93a0f542b62d98e0尚未调用，无consumed锁。正式31及故障15将仅使用该冻结候选，原开发区/共享的状态回写不修改候选验收标准。50增量文件实际凭证扫描0命中。证据tl09/r5-acceptance/development-current-r1.{json,jsonl,log}、first-holdout-freeze.json、sensitive-increment-scan.json。TL09仍未完成，TL10/11未执行。


### AG03-TL09-R5-RUNNING-TRANSPORT

正式31尚未结束，进度已出现9项失败，不发布最终通过计数。只读决策/检查点核到多例semantic_unavailable安全澄清；日志仅提取异常类型，首次RemoteProtocolError 1次、随后ConnectError 9次。固定合成ready诊断一次HTTP200/1.940022秒；另以正式TaskModelTransport和当前OwnershipModel提示/合成组件目录，在同一新连接池显式连续调用5次，均返回合法候选，耗时4.132406/2.994253/3.048740/3.070637/2.968222秒，无内部重试/业务网关/留出调用。诊断在正式运行期间进行，不能作为性能或留出计数，也不证明所有失败同根因；当前仅可确认异常类型和诊断时恢复可调用，未改变代理、超时、重试或任何冻结源码/配置。完整JUnit结束后逐项定位，再决定同冻结新scope的一次定向复验；不重发已产生业务写入的原请求。证据r5-acceptance/model-transport-diagnosis-r1.json、model-pool-diagnosis-r1.json及正式原日志。TL09未通过，TL10/11未执行。


### AG03-TL09-R5-FORMAL-FIRST

verify_candidate.py r5 live实际31项22通过/9失败/0错误/跳过、722.448141秒、退出1；不称正式组合已通过。失败分别为S05/S15/S22组合、S06、S08、S03/S19、S14、S04、独立S15、独立S22、真实购买确认profile。JUnit指定断言落在购买/修订未到确认、前置未建立或容量请求未进入控制，不是命令/模块错误；只读持久记录核多例semantic_unavailable及没有受理run，既有购买停点仍waiting_confirmation。归属日志类型RemoteProtocolError 1次、ConnectError 9次；不能仅凭此认定所有断言同根因。十三类真实只读/其余22项已通过，网络诊断时可连通及同新池5次成功已另列。保持同一正式冻结源码/模型/代理/配置/金标，对9项各在全新合成scope运行一次完整定向复验，原22无依赖变化的通过证据限定复用；原失败scope不重发写入、产品不加隐藏重试，复验结果不计120留出。先补核首次结束冻结，再复验前后核摘要。完整首失败证据r5-acceptance/live.xml/live.log/live-result.json、formal-first-failure-safe.json；新的r2 120尚未调用。TL09未完成。


### AG03-TL09-R5-INSERT-RACE-BLOCK

同冻结9项一次定向复验实际8通过/1失败/0错误/跳过、403.280107秒、退出1；复验前后摘要均退出0，首轮22通过证据保持但总体仍不通过。唯一剩余S03/S19在初始投诉任务建立断言失败。权威数据：scope ag03-fc8041fa-44a9-40f6-a2fe-5be94aadbdc8/request fbfcefee-6e87-48a1-94e0-235d090da0a1，归属insert/explicit_new_goal，分类complaint/router_fallback/low_confidence/6860ms，目的prepare_complaint；后续command 204354ec-3b75-4673-b38a-5cd86950ae39最终committed/idle，task b58c56da-5cd6-4799-8d40-c72e07c7092f active，但无业务run。Gateway在prepareInsert后与后台协调器争用，process返回非committed时仅回交接提示，晚提交没有继续受理原业务输入，属于实际交接竞态，不修改测试为等待即通过。r5正式冻结已退出，证据freeze-exit-for-insert-race.json；接下来针对同命令晚提交和原请求幂等建立红测并修复，重新固定候选/开发校准/组合/故障。新r2 120仍未调用，无consumed锁。原9传输失败/此次竞态失败均保留，TL09/10/11未完成。


### AG03-TL09-INSERT-RACE-RED-GREEN

目的：解决r5实际S03/S19后台协调器先认领插入命令、HTTP返回交接短答而原业务输入永久丢失的问题。控制变量：原生MySQL13326、原两仓分支、真实预备/租约/提交/受理服务；外部ACK、归属与Agent明确为组件替身，不计在线真实链路。首次2项红测中原业务计数误使用完成后已撤销的may_execute_tools；改用持久run_id核对，不改变业务预期。第一次修正红测误复用Java增量编译缓存而2项通过，不能作为旧源码证明；改为clean test后旧r5两文件实际2项指定断言失败/0错误/0跳过，17.577385秒、退出1：未提交应503却200；原输入实际受理应1却0。两修复文件finally按字节完整恢复，恢复SHA另存。修复采用同事务保存输入摘要和服务端子句边界、有界只读等待同持久命令、未决503、显式同键晚提交接续，GET/重连不自动业务。修复后clean test组合45项0失败/错误/跳过，27.544895秒、退出0。追加3项安全边界首轮48项中3个断言失败，是误用要求短答事件水位加一的既有断言；409拒绝必须水位完全不变，已修正测试度量。另补受理到执行之间并发完成窗口：首次用例出现测试空指针，不算指定红测，已修正为先核实际Agent唯一调用。当前仍开发未冻结，不勾选TL09。命令：python .runtime/ag03-task-lifecycle/tl09/replay_insert_race_red.py；python .runtime/ag03-task-lifecycle/tl09/run_gateway_race.py green-clean。证据：tl09/insert-race-red-clean-r1-{result.json,log,xml}、insert-race-red-clean-restoration.json、insert-race-green-clean-r1-{result.json,log,xml}；原误测/缓存/边界失败原件均保留。新r2首留出未调用，TL10/11未执行，两master未变。


### AG03-TL09-INSERT-RACE-BOUNDARIES-R6

补充边界实际验证：未决同键更换正文409且不重新解释；晚提交后取消409；暂停并恢复同一ID但焦点版本改变409；以上拒绝没有短答事件，目录完整不变，真实业务受理0。受理提交到执行前另一请求完成的时序回归，经修正测试自身空事件空指针后，实际49项中指定1项TooManyActualInvocations断言失败（两次Agent调用），0错误/0跳过、32.101265秒、退出1。修复为插入接续始终先只读原完成回执；未完成仍按唯一原turn执行，不增加确认资格或自动重试。最终clean test组合49项（网关25/控制19/并发5）0失败/错误/跳过，31.447602秒、退出0，真实MySQL13326，外部Agent/归属/ACK明确为组件替身。命令：python .runtime/ag03-task-lifecycle/tl09/run_gateway_race.py green-admission-window-red-fixed；green-final。证据：insert-race-green-admission-window-red-fixed-r1-{result.json,log,xml}、insert-race-green-final-r1-{result.json,log,xml}。代码审阅核对同事务元数据、完整信封摘要、同scope/目标/焦点、无原run、短事务锁序、单派发后只读有界轮询、未决不假成功、旧确认不继承；公开协议/分类阈值/金标不改。接下来固定r6精确拟提交树，实际隔离构建/开发60/冻结/真实31与故障15后才可调用尚未测量的新r2留出120；TL09未勾选，TL10/11未执行，两master不变。本轮无新APK，沿用最近可用包，不触发替代包清理。


### AG03-TL09-R6-ISOLATED-BUILD

r6前置：原两分支HEAD仍Agent d7173b7bde1043df3483906a61a9c73ab5dad3c3、Phone616e82b44791ebbd4ce8b0fd2cd7dd1fde5a62a6；master仍Agent58a3314973c611e1482612a1863b5f9d8352afe8、Phone0b057716667b183677682e225153b8c513df1ca5。精确隔离候选Agent de2a5069b507f4300f97ad18d131cb308c5c2571/tree c1122e90ee8e26b97ce3423069d4b7cebf43a58d；Phone73e3a0bc066ba758392fc94baaadf4bd197044a8/tree f5534b35cc6a1f6cb9d20f6aec2fb11935479952。临时索引/无引用快照不修改开发HEAD/索引，非文档源码及固定规格计划禁止在正式冻结后改变。实际隔离Agent680项0失败/错误/跳过，165.427200秒、退出0；compileall退出0、0.622018秒。后端原生MySQL五类58项0失败/错误/跳过，package及测试classpath生成退出0、39.625027秒，生产JAR无测试夹具入口。52项精确增量敏感值扫描0命中。命令：python .runtime/ag03-task-lifecycle/tl09/verify_candidate.py r6 agent；r6 phone。证据：r6-snapshot.json、r6-acceptance/agent.xml、agent-result.json、compile-result.json、phone-result.json、sensitive-increment-scan.json；原JUnit保留在对应隔离backend/target/surefire-reports。60真实开发集已启动，未计完成；正式31/故障15/新r2首次120尚未执行。当前没有新APK，TL09未完成，TL10/11未执行，两master未合入。


### AG03-TL09-R6-DEVELOPMENT-FREEZE

目的：确认插入竞态修复的同一双仓候选可进行正式验收。控制变量：60开发样本SHA不变、r6双仓精确候选、原模型/阈值/提示词/独立13326两库/合成白名单政策。命令：python .runtime/ag03-task-lifecycle/tl09/run_online_candidate.py r6 development；r6 freeze；verify_candidate.py r6 live。实际60/60完整，运行器478.644287秒、驱动481.846790秒，退出0；D42/45=93.333%，C42/42=100%，歧义15/15，非控制/歧义生命周期误变更0、错任务业务写入0、意外业务0、越界工具0，规则10/模型49/不可用1。dev027团购订单、dev030投诉的resume因多暂停目标来源不足安全澄清ambiguous_paused_reference，未改原金标；dev041套餐推荐continue HTTP500、110.080938秒，未重发、未删分母，不能称60全部正确或HTTP错误0。所有指标与Wilson区间在development-current-r1.json，逐样本原观测保留。当前HTTP110秒及既有分类长尾仍是已知运行限制，未通过改变AG02意图路由/超时/重试来缩短本验收。冻结签署退出0、2.012543秒；开发/候选Git规范化源码411与1021文件全部字节一致，0漂移；正式31前冻结核验退出0、0.779870秒。证据：r6-acceptance/development-current-r1.{json,jsonl,log}、development-current-r1-command.json、first-holdout-freeze.json、freeze-command.json、development-candidate-source-parity.json、live-freeze-before-result.json。新r2留出120仍未调用，无consumed锁；正式31进行中，故障15未运行。TL09未勾选，TL10/11未执行，两master不变。


### AG03-TL09-R6-FORMAL-RUNNING-DIAGNOSIS

正式31尚未完成，当前输出已有4个失败标记，不计算最终通过数或勾选。只读诊断目的：回答真实验收耗时及失败发生在哪层，未添加模型调用、不改配置/源码/金标、不重发业务。S03/S19投诉插入本轮已有s03-s19.json通过证据，需整组结束后最终核对。S14实际复合购买/投诉、购买确认、暂停/恢复、重新准备均已执行；最后原句修改已完成的第一个目标被归属模型clarify/ambiguous_target_reference，故没有进入预期AG04取消重开提示。原composite仍waiting_confirmation/submit_complaint，完成节点4；不能把安全澄清冒充S14通过。实际HTTP500请求a1ed14b7-c53e-4b0a-aece-45c89399dd93：第一层未命中，第二层01:12:35.525至01:12:38.091（约2.566秒），第三层01:12:38.091至01:15:16.817（约158.726秒），分类总161292毫秒，最终group_buy_order/router_fallback/low_confidence；超过既有110秒网关等待。请求67ef043c-5ecc-4eb2-988b-b92f14afde46：第二层约1.673秒，分类总233237毫秒，最终out_of_scope/fallback/router_fallback_error。日志暂未发现Arrearage/InsufficientQuota/Throttling及所列HTTP传输异常类别，不能据此证明外部服务正常，更不能未经证据归因网络、排队或模型参数。只抽取阶段名、时间及稳定审计类别，不保存模型原文、凭证或完整异常。证据：r6-acceptance/composite-first-failure-diagnosis.json、formal-timeout-diagnosis-r1.json、formal-timeout-diagnosis-r2.json及原live.log；正式运行原件保留。整组结束再逐项核JUnit并定向复验；未启动120新留出，TL09未完成，TL10/11未执行，两个master不变。


### AG03-TL09-R6-FORMAL-FIRST

r6首轮正式31已实际结束：31项26通过/5失败/0错误/0跳过，1349.358884秒、退出1，不称整组通过。失败分别为S14复合恢复最后AG04修改提示、真实购买确认前置HTTP500、投诉主题前置HTTP500、推荐结果补明确预算的归属、S18退款类实际归属；各断言源码位置见live.xml。S03/S19投诉插入竞态本轮通过，但不能因此勾选TL09。实际超时阶段诊断进一步确认投诉第三层233秒链路最终OpenAIConnectionError，并非模型欠费；无真实账号状态诊断，不推断外部服务根因。首次失败原现场/日志/JUnit均保留。首次失败后的同冻结核验退出0、1.639929秒；一次定向复验前同冻结核验退出0、0.822944秒。主Agent已核对5个失败场景及固定断言，仅在全新合成scope重跑完整对应场景，不重发原scope已建单/已受理请求、不循环重试、不修改模型策略/金标。命令：python .runtime/ag03-task-lifecycle/tl09/recheck_formal_r6.py；当前尚未得复验结果，不能称通过。证据：r6-acceptance/live-result.json、live.xml、live.log、live-freeze-after-failure-result.json、affected-formal-freeze-before-result.json、formal-timeout-diagnosis-r3.json；定向输出单独live-affected-r1。尚未执行r6故障15或新r2首次120，无consumed锁；TL09未完成，TL10/11未执行，两master未变。


### AG03-TL09-R6-AFFECTED-AND-REUSE-REVIEW

目的：收齐首轮失败的单次定向复验，并按用户对验收成本的质询复核证据复用。控制变量：r6候选源码、配置、金标和冻结清单不变；使用新的合成会话范围，不重放旧业务。

执行：运行 `.runtime/ag03-task-lifecycle/tl09/recheck_formal_r6.py`，5项定向测试实际213.4365874秒，退出码1；4通过、1失败、0错误、0跳过。S14复合业务边界、购买资料、投诉首字段和选购预算本次通过；S18 refund_after_sale仍在实际类别断言失败，rows为空，尚不能判定具体根因。前后冻结校验退出码均0，后验1.8246587秒。首轮31项26通过/5失败与本次4/5分别保留，不合并冒称整批通过。证据：`.runtime/ag03-task-lifecycle/tl09/r6-acceptance/live-affected-r1.xml`、`live-affected-r1-result.json`、`affected-formal-freeze-after-result.json`。

验收成本复核：Agent r5提交1ac050a442d52fc9a3af84f3a2e2d1a276951376至r6提交de2a5069b507f4300f97ad18d131cb308c5c2571仅4份文档变化，产品代码无变化；Phone对应差异仅插问控制服务、入口服务、配置和入口测试4文件。因此Agent 680项全量重跑165.4272002秒在源码、配置、依赖和环境不变时可复用已有通过证据，是本轮可避免的重复。测试计数依据错误、增量编译缓存污染旧源码验证、错误事件数量假设也产生了可避免的返工；保留原失败记录，不将这些失败当成功能缺陷。

后续执行调整：不改变冻结验收标准、不减少必需覆盖；按变更影响选择定向测试，并在最终综合回归保留组合链路验收。同版本相同输入条件的未受影响证据注明来源后复用。相同共同故障重复出现时先定位，不继续反复启动全批真实模型测试。当前重型分类出现过158.726秒迟到成功、约233秒失败，超出后端110秒等待；仅能证明慢在该阶段，不能把未核实的网络、服务队列或模型思考模式写成根因。S18剩余失败需单独定位；新120项留出暂未调用，TL09仍未完成。


### AG03-TL09-R7-CLASSIFIER-TRANSPORT-DEVELOPMENT

根因证据：r6两条HTTP500实际第三层158.726秒迟到成功及约233秒OpenAIConnectionError；本地已安装OpenAI SDK默认读取600秒/max_retries=2，原ChatOpenAI未显式覆盖；TypeSafe也默认重试2次。该事实证明原SDK等待可超出Spring110秒预算，不证明外部排队或网络根因。退出r6冻结前verify_freeze实际退出0/1.294364秒。

最小修复：仅TaskInputCoordinator的新2.2受理选择ProductionClassifier.decide_task，装配原编排器时TypeSafe网络阶段timeout=8/max_retries=0，重型timeout=25/max_retries=0；旧decide及历史节点/实验仍默认原参数，原整句规则→decision-model-preview→原重型→out_of_scope顺序、13类、阈值、温度与提示不变。这是网络阶段等待限制，不声称端到端总时限，也不强行复用不同策略的旧开发校准。另为类内解释拒绝增加程序原因码和query SHA日志，不记原文/模型正文/凭证。

组件验证：类内解释诊断红测1指定失败/1通过、绿测40通过；分类装配首次红测因接口缺失TypeError不算指定断言，补明确接口断言后2失败/1缺fixture错误仍不算完整建立，修正fixture导入后原生MySQL3项均触发指定断言。首次绿测2项因组件未注入合成模型名而出错（69通过/2失败），不是产品错误；补齐测试合成端点/模型/凭据后组合71通过、0失败/错误/跳过，14.18秒、退出0；真实OpenAI客户端遇HTTP500只发一次，旧默认参数未改变。证据classifier-transport-red*.xml、classifier-transport-green*.xml、refund-safe-log-{red,green}.xml，失败全部保留。

退款只读诊断：两次正式query子句均完整，一级分类refund_after_sale正确，但后续new_goal_invalid，原实现未保存具体校验原因。一次独立解释默认请求实际ready但把可退款提出REFUNDED槽位，属于语义风险观察，不能据此推断前两次具体拒绝原因；另一次明确关闭思考的诊断改变请求参数，标为诊断不可作同冻结证据，未修改产品思考设置。增加安全日志后的单场完整真实开发诊断通过52.038643秒、无拒绝，未冻结不算正式通过，不能宣称原随机拒绝已确定修复。证据r6-acceptance/refund-first-and-affected-diagnosis.json、refund-interpretation-*-diagnostic.json、refund-diagnosis-r1/diagnostic-result.json。

接下来固定r7候选，分类传输实际改变后重跑受影响开发60和真实组合/故障；Phone生产/测试源码与r6相同则核字节并复用58项构建，不重复Maven。r2首次120仍未调用，TL09未完成；TL10/11未开始，未合入master。用户另要求全部完成后基于历史记录给出验收优化流程，已登记为收尾交付，当前不提前替代原验收标准。


### AG03-TL09-R7-ISOLATED-BUILD

精确候选：Agent7268e015a4ff8c6c63531f30ef51cc583dfc96fa/tree57bc6989435b1d951c2503dcbc252038e220ab96；Phone31882fbbf5e5ed65f7a77caf72a40bfb77d18f17/tree f5534b35cc6a1f6cb9d20f6aec2fb11935479952，与r6 Phone树完全相同。双开发HEAD/index/master不变。

实际隔离verify_candidate.py r7 agent：707通过/0失败/错误/跳过，163.886933秒、退出0；compileall退出0/0.699429秒。本轮分类传输入口及装配修改，需要覆盖原意图编排、API接线和上下文/任务组合，不是上一轮文档变动后无意义重跑。Phone生产/测试/配置精确树相同，复用r6原生MySQL58项及package构建证据，复制同包classes/test-classes/JAR并登记SHA；不声称新Maven执行。pydeps联接创建首次PowerShell参数传递失败，未当产品失败；在测试使用该依赖前已正确建立只读目标联接，原目标未删除。

真实TypeSafe SDK合成HTTP500传输验证：首次诊断因传模板字符串而AttributeError/0网络调用，passed=false，不算验证成功；改为Path后实际1次HTTP尝试，TypeSafeInternalServerError，0.017777秒，证明本地SDK支持零重试，无在线模型调用。OpenAI真实SDK零重试已在组件71项中验证。55项精确增量敏感值扫描0命中。证据r7-acceptance/agent.xml、agent-result.json、compile-result.json、phone-build-reuse.json、typesafe-sdk-no-retry-diagnostic*.json、sensitive-increment-scan.json及r7-snapshot.json。

开发60已启动；本次生产分类传输改变，旧开发校准身份不适用，未伪造复用报告绕过冻结门槛。正式31/故障15/首次r2 120均尚未执行，TL09未完成、TL10/11未执行。


### AG03-TL09-R7-DEVELOPMENT-FREEZE

目的：核对2.2分类SDK限制改变后的同候选校准，不能复用旧传输行为开发集。实际run_online_candidate.py r7 development完成60/60，运行器385.851795秒/驱动387.915328秒、退出0；D43/45=95.556%、C43/43=100%，歧义15/15，非控制/歧义实际生命周期误变更0，错任务写入0、意外业务0、非法工具0、HTTP错误0，规则10/模型50。dev027及dev030多暂停来源不足仍安全澄清，不能写60全正确。原r6 dev041 HTTP500/110秒失败样本本次continue/HTTP200/21.753162秒，仍不据单次波动宣称性能稳定提升。

run_online_candidate.py r7 freeze实际退出0/2.106142秒，固定双仓7268e01/31882fb、配置/模型环境/专用代理/规格计划/开发与未调用r2留出SHA；r2首次120无consumed锁。正式31已启动，产品/配置/金标不在冻结后改变；报告进度回写只在原工作区及共享副本，不改变候选。前置全非文档源码Git规范化443/1176文件0漂移，Phone相同树58项构建复用依据另存。证据r7-acceptance/development-current-r1.{json,jsonl,log}、development-current-r1-command.json、first-holdout-freeze.json、freeze-command.json、source-parity-before-freeze.json。正式31/故障15及新r2 120结果尚未取得，TL09未完成、TL10/11未开始，master未合入。


### AG03-TL09-R7-FORMAL-FIRST-RESULT

固定r7候选正式31首轮完整结束：30通过、1失败、0错误、0跳过，退出1，890.225712秒。唯一失败test_s05_s15_s22_purchase_revision_old_confirmation_and_payment在恢复后份数修订HTTP500，调用位置tests/test_task_lifecycle_live.py:90与tests/task_live_chain_support.py:64；首次输出保留，不称31首轮通过。首次结束后冻结核验退出0/1.548670秒；同冻结一次新scope完整定向复验已启动，前置冻结核验退出0/0.847999秒。十三类S18均真实COMPLETED；9类只读用途均有指定工具实际执行，composite含get_store_detail与search_reviews，其余四类无领域工具；s18-actual-execution-proof.json通过。安全拒绝日志核查未出现类内解释拒绝，原退款随机拒绝未复现，不能据此推断旧失败的确切字段原因。实验目的：核r7三层分类传输改动后的正式生产链路；控制变量：原规格/金标、双仓源码、私有部署及数据冻结不变；命令verify_candidate.py r7 live、check_r7_category_execution.py及recheck_formal_r7.py；规模31＋单列13类工具核查，复验尚未完成。故障15及r2首次120尚未执行，TL09仍未勾选。


### AG03-TL09-R7-FORMAL-AFFECTED-RESULT

一次显式新scope完整复验实际1通过、0失败/错误/跳过、退出0、83.384877秒；复验后冻结核验退出0/1.125872秒。该例真实覆盖份数纠正、旧确认拒绝、暂停/恢复、后台取消、问候不续确认期限、唯一2份176元订单及单独支付；真实工具create_group_buy_order/pay_mock_order各1，订单PAID。证据formal-live-affected-r1/s05-s15-s22.json、live-affected-r1.xml/log/result和前后freeze记录。首轮890.225712秒的连接失败保留，不能改称31首轮全通过；复验无源码/配置变化，连接中止确切源仍未知，当前只证明完整场景在同冻结复验通过。已启动同候选故障15，开始前冻结退出0/0.872701秒；未调用r2首次120。实验目的及控制变量沿上一正式检查点，金标不变，无循环直到通过。


### AG03-TL09-R7-FAULT-PASS-FIRST-R2-STARTED

同冻结故障15实际15通过、0失败/错误/跳过，退出0、170.783941秒；开始前核验0/0.872701秒、结束后0/1.144317秒。四持久边界、晚响应、不确定写、退出墓碑、真实410及完成补交均用本轮候选重跑，不冒用TL08不同源码。命令verify_candidate.py r7 fault；证据fault.xml/log/result和formal-fault。真实31首轮30通过/1连接失败及单例完整复验1通过分别保留，13类实际执行证明通过。正式前置满足后，run_online_candidate.py r7 holdout已显式调用一次；first-holdout-freeze.consumed.json已建立，新r2不再称尚未调用，结果只能新建。数据SHA 655a611ab7bfe71e624aa15b8d8789ecb75334fd7bc6030a93a0f542b62d98e0，固定120分母、原金标/阈值/源配置未改；未完整结束不公布覆盖率/准确率。后续逐条核真实目录的目标、状态和焦点，统计通过不豁免误恢复。TL09未完成，TL10/11未开始。


### AG03-TL09-R7-FIRST-R2-FINAL

新r2首次120完整结束，运行器退出0/1281.272157秒，实际采集1279.320182秒；数据SHA 655a611ab7bfe71e624aa15b8d8789ecb75334fd7bc6030a93a0f542b62d98e0。D90/90=100%、C90/90=100%、歧义30/30；非控制生命周期误变更、歧义误变更、错任务写入、意外业务、越界工具和HTTP错误均0。按决策记录来源120模型/0规则。95% Wilson：覆盖和联合正确率[95.9064%,100%]，歧义[88.6487%,100%]。逐类数量/正确数见tl09-first-holdout-r2-summary.json，不用小样本100%宣称普遍准确率。

事后独立读取本次120的原before/after目录，错误目标变化、无关任务变化、错误焦点、歧义生命周期变化和错误目标状态全部0；不是另派验收Agent。audit_holdout_r7.py退出0，结束冻结核验0/1.657433秒。旧r1首次120的误恢复和原评分/安全失败不覆盖；r2的分布、提示与传输配置有变化，不作单一因素提升因果结论。质量定义只衡量归属动作、目标及澄清，十三类实际读取和字段接收另由S18及真实profile测试证明，不宣称全部槽位或业务自然语言准确率。

### TL09最终收口候选及证据复用

正式冻结退出核验0/0.840359秒后，只修正tests/test_task_classifier_transport.py模块说明，使其准确区分前两项网络组件与第三项原生MySQL；所有测试函数正文逐字相同。r8隔离Agent fa7915bf8723656614f7ecf412c91c1b15df4c6b/tree eec78d9ae916a61155cf2eb950b0bedc5971a102；Phone104848f8b003bdc3adedf2d44947c43a7dff8266/tree f5534b35cc6a1f6cb9d20f6aec2fb11935479952。非文档与r7唯一差异是该测试模块说明，所有产品、驱动、配置、提示、金标、数据未变；该测试3项隔离复验通过/0skip/6.788143秒，compileall退出0/0.697296秒，56项增量敏感扫描0命中。证据r8-acceptance/closure-reuse-proof.json、comment-affected.xml/log/result、compile-result.json、sensitive-increment-scan.json。

按实际影响限定复用r7 Agent707项及r6/r7同精确Phone树58项/package；Phone JAR SHA256 3b6c1b6844009d1179d1d8b75011908b3ba4b1d9780d55c174c3856bbc57f015。真实31首轮30通过/1本机连接中止失败，唯一失败同冻结新scope完整复验1通过；13类实际工具完成证据及故障15通过。r7首次120证据沿同字节产品/驱动/数据复用，不称r8重新调用模型。不重复707或58全量构建；最终综合回归仍属于TL11。

| 维度 | 实际结论 |
|---|---|
| 需求符合性 | TL09规定质量及S07零误恢复门槛通过；实际13类完成/允许工具与字段停点链路分别核验 |
| 代码质量 | 目标/来源/版本/旧确认/插入竞争引用审阅无未修复阻塞；测试说明已修正，差异限定和敏感扫描通过 |
| 实际运行 | 31首轮首次失败保留，单例完整复验通过；15真实故障及120首次留出通过，0skip |
| 源码可构建性 | r8精确隔离编译及受影响3项通过；707及同Phone树58/package按不受影响证据复用 |
| 适用性能 | TL09只有在线耗时观测；固定6300/630性能与最终APK验收尚未开始，不称性能达标 |

TL09.1–5证据已齐，待精确双仓提交后回写勾选。遗留非阻塞观察：首轮本机SocketException确切中止源未证实，83秒同冻结完整复验通过；既有AG02退款状态能力边界保持原事实；不开生产开关。本Task无新APK，原最近有效包保留，未执行新增清理。TL10/11尚未完成，合入两个master前仍须本次明确同意。


## AG03-TL10-DIAG-20261013：性能首次阻塞的有界定位

- 目的：定位原S20同能力P95退化；不修改金标、不删除原52组首次失败、不以诊断代替完整6300采样。
- 源码与控制变量：Agent候选6f0e49c9e623c6b89143b44bf0088d31565a8d39、Phone edf4405b0f6029c33e55d48ea3bbcdbf964abb43；同生产装配/原生MySQL/2.1真实购买历史；JVM128m/512m、Hikari32/4、持久性1/1。诊断期间生产代码未改。
- 内容/规模/命令：`.runtime/ag03-task-lifecycle/tl10/diagnose_history_r1.py`因观察权限失败，0请求/23.6623805秒；r2 JFR及开/关/关闭自动协调3条件，300采样+30预热/69.6504122秒；r3启动JFR+管理员只读SQL观察6条件，600+60/141.6088388秒；r4同首次正式对象+额外5秒等待对照9条件，900+90/209.5897116秒；r5取消JFR/编译日志/额外等待，复现首次第2/3批，400+40/82.2356872秒。各命令均为`python -X utf8 <对应脚本>`，各自独立目录和结果，不覆盖旧轮次。
- 关键结果：后台查询有索引，r5两个开启窗口合计0.6240/0.6951毫秒；第2批开/关P95 12.7935/15.5440毫秒、第3批15.0029/12.7756毫秒。GC仅解释部分慢样本；额外等待未稳定改善。首次正式52组最低可用内存0.4535GiB、34组不足1GiB。
- 结论：未定位唯一产品根因；诊断条件/仪器不同不能直接横比，也不能据局部较快结果放行。原正式历史C1/C5和取消C5的P95阻塞保留；低内存是需控制的环境因素，尚未证实唯一因果。
- 对方案影响：新增资源前置/全过程最低点观察及确定失败后的提前停止，保留原分母/预热/门槛。等待稳定资源后重新隔离冻结和正式验收；Android/UI及TL11尚未运行。12项组件开发测试通过，不能冒称完整在线性能通过。
- 证据：`docs/verification/ag03-task-lifecycle/2026-10-13-tl-10-progress.md`、`tl10-performance-diagnostic-summary.json`；完整首次/诊断原始记录及私有日志留本地忽略目录，不提交密钥、环境或用户正文。


### AG03-TL10-R4-RESOURCE-20261013：真实启动资源守卫

- 目的与版本：核资源恢复后固定r4候选是否具备正式矩阵条件；Agent4ecaec064d5a953490b43d8f5c6654d632d181c0，Phoneb3b1388e31cbd08f8e0d6af131d274997bf01ba2。12项驱动组件已通过，本次未改产品、原P95门槛或6300/630矩阵。
- 测试内容/控制变量：同真实前缀、MySQL持久性、编译类、JVM/连接池、固定10次预热及交错顺序；运行前/后资源核2GiB保留量。用户关闭闲置应用后启动前实际可用约2.82GiB，4GiB为建议启动余量。
- 运行命令：`python .runtime/ag03-task-lifecycle/tl10/r4-acceptance/freeze_performance.py create` 后 `python .runtime/ag03-task-lifecycle/tl10/r4-acceptance/run_formal.py`，实际固定1/5/20并发、3批、100采样/10预热参数。
- 数据规模与实测：关闭条件history/cancel各990份前置完成；正式0/63组，0采样、0预热，77.8637981秒退出1，冻结后核对退出0。开启条件启动后可用1671389184字节（1.5566GiB），触发ResourcePressure；实际复查8116/8117无监听。
- 结论与影响：资源门控正确阻止不足条件下评分；未完成在线性能测量，原r3性能阻塞未解决。回收后约2.93GiB，仍需更多稳定启动余量再以新证据目录尝试；不循环直到通过，不覆盖此次首次结果，不把低内存推断为原退化唯一原因。APK/UI及TL11未运行。
- 证据：`docs/verification/ag03-task-lifecycle/tl10-performance-r4-resource-result.json`、TL10进度报告，原始结果与冻结留本地忽略目录。


### AG03-TL10-R5-WAIVER-20261014：内存豁免与前置400留证

- 目的：按用户本日明确要求忽略本轮内存门槛，实际核对豁免不放宽6300/630分母、三批P95及正确性/副作用。
- 控制变量/版本：Agent4edabba2be8892a89aee9b746fb082c49eb183e7，Phoneeb4a3261112e4e05bc92936cc2084965d9475ffe；原真实前缀、服务/编译/池/JVM/数据库持久性不变，显式增加--allow-low-memory，原始读数继续保存。操作者政策及正式命令均冻结。
- 命令：`python .runtime/ag03-task-lifecycle/tl10/r5-acceptance/run_formal.py`，实际1/5/20、3批、100采样/10预热及--allow-low-memory。
- 实测规模/结果：206.6460035秒退出1，冻结后0；5种前置各990完成，切换前置遇真实400，0正式组/采样/预热，未完成在线性能测量。资源四次读数虽均不足2GiB仍实际accepted=true，原最低读数622612480字节。
- 定向诊断：全新switch/resume共4次前置200；原最后会话只读目录GET200，未重放未知创建，不代表整轮通过。首次400正文未保留，根因未知，不据此归因内存或伪称修复。
- 对方案影响：仅补驱动单次HTTP错误原始响应私有留证及安全摘要，前置完成即落进度。指定红测先因pytest临时权限1错误/14通过无效，任务basetemp复验1指定失败/14通过0.50秒，修复后15通过0.37秒。下一候选仅一次完整尝试，重现则据原响应诊断；原r3阻塞不清除。新APK/UI及TL11尚未运行。
- 证据：TL10进度报告、tl10-performance-r5-progress.json，完整原始结果/冻结/诊断和首次环境错误均留本地忽略目录。


### AG03-TL10-R6-PERFORMANCE-20261014：完整矩阵及显式内存豁免

- 目的：在用户明确豁免内存保留量的条件下，固定同能力开关及新控制完整矩阵，验证原性能/正确性标准；不改变P95门槛。
- 版本与控制变量：Agent63b9dd184c03c0aab5a6ca7bf5539e16b8242fc4/树6623fe72f9c6b3330cbbf65e6ae5803d9d070b15，Phone3410206d029868134b86a2a505d8e5aadbda77c4/树6f9031580346393f7bd3ccb92366f75495cbec4b。原真实前缀、生产装配、模型配置、池/JVM/持久性、冷启动/交错顺序不变；仅显式--allow-low-memory，原始最低点继续记录。
- 命令：`python .runtime/ag03-task-lifecycle/tl10/r6-acceptance/run_formal.py`，实际入口`python tests/run_task_lifecycle_performance.py --concurrency 1,5,20 --batches 3 --samples 100 --warmup 10 --allow-low-memory --output <本轮绝对路径>`。
- 实测规模：63/63组、6300正式采样/630预热完整，914.0988648秒，命令退出0/冻结后复核0；全部状态核对、错误/预热错误/逐对象业务和工具增量0。
- 关键性能结果：18个开关批对仅历史C20第2批1.1813和取消C5第3批1.2120单批超过10%，每个场景/并发均未有两批，原门槛通过。新增pause/switch/resume仅报告绝对分位，详见tl10-performance.json。
- 资源与局限：63组均低于默认2GiB，采样及前后观测最低约0.765GiB，真实不足事实未隐藏。用户明确豁免已冻结并披露；不宣称资源稳定，不用本次通过证明r3历史退化或r5前置400唯一原因已解决。r5只读同现场GET及本次完整新前置均通过，原失败不覆盖、不拼接。
- 对方案影响：本轮TL10.1/2通过、服务实际退出；模型调用范围审计、最新APK真实UI和清理提交仍待后续，不把期望模型0字段冒充实际计数。完整逐请求/命令/冻结原始记录留本地忽略目录，公开报告保留摘要和SHA。

### AG03-TL10-UI-TRANSPORT-R1-20261014：转发保活与实际EOF定位

- 目的：定位同最新APK在两候选具名恢复处不发到服务端的失败，不循环重做下单或放宽界面断言。
- 控制变量及版本：Android固定e95c47b393ad09ee99e18c9daa3c8a3ae0cadfaec74697794716f80a0faa0c11，Phone树6b1487ddf1d61b76da172789130769a7e0aab8fd不变；Agent生产路径不变，r8仅新增转发测试模块及文档。两次主流程454.0497983/442.7617548秒退出1保留。退出冻结后的本地reset仅诊断，不计正式恢复。
- 内容与规模：定点原G流程复现1次失败，捕获2组EOFException/Http1ExchangeCodec unexpected_end_of_stream；代理/Spring各一次6秒空闲TCP对照，修正后再各一次。代理原宣称60秒却在6秒前关闭，Spring仍连接；修正后两端空闲6.5007018/6.5131804秒仍连接，代理不转发上游保活头。
- 命令：`python .runtime/ag03-task-lifecycle/tl10/probe_ui_keepalive_r4.py`、`capture_only_control_exception_r4.py`；`pytest tests/test_task_ui_proxy_headers.py tests/test_task_lifecycle_performance.py -q`；真实Maestro `ag03-affected-recovery-r5.yaml`。仅测试代理逐跳头过滤与120秒保活联合调整，无写重试；没有将不同条件结果混为单变量因果实验。
- 实际结果：2项指定红测；开发/隔离17项0失败错误跳过；修正后受影响完整组合217.8336119秒/0，G/S26/cold及原生task/run/券号/返回控制/零额外业务核对通过。S06同包两段93.9337049/68.8537392秒/0，取消历史修复有效，旧任务恢复409。S04/S24/C/D/换号实际通过，细节及原失败见TL10报告。
- 结论及影响：修正验收转发HTTP连接能力声明，不更改产品确认/模型/工具权限；同APK原G前已通过步骤限定复用，停止重复整条下单。实际失配与EOF一致，未采集逐请求TCP包，不外推外部网络永久稳定。

### AG03-TL10-ONLINE-OBS-R1-20261014：在线实际输入耗时只读观察

- 目的：将在线输入路径与不调用模型的本地6300/630控制矩阵分开，核已有实测记录，不新增模型请求。
- 版本/控制变量：分别保留ui-r4原冻结scope及ui-r5修正转发scope；生产Agent和Android相同，但请求内容/数量不同、代理条件有变化，两个样本不合并、不作模型性能基准。
- 命令：`python .runtime/ag03-task-lifecycle/tl10/summarize_online_path_latency.py`；原生读取created_at/completed_at及分类审计。首次错用Spring trace关联得到0，首观察保留；按实际生产input-digest→uuid5补核，不把0匹配误当未调用模型。
- 实际规模/结果：ui-r4 13轮服务端完成时间P50/P95/P99=7336.709/13790.283/13790.283毫秒，实际分类审计5条router_fallback，链路5915/6154/6154毫秒；ui-r5 4轮6447.214/16167.154/16167.154毫秒，实际分类审计3条router_fallback，链路5866/6165/6165毫秒。
- 结论及影响：分类链路耗时包含本地规则/模型调度，不等于单供应商模型时间；归属模型独立耗时、供应商首响应/首token、线上客户端HTTP首字节未单独测量，不能称这些维度达标。小样本与大控制矩阵分别报告，安全记录见tl10-online-path-latency.json。

### AG03-TL10-ACTUAL-OFFLINE-R2-20261014：真实关闭模拟器网络的历史重试

- 目的/金标：依原S16验GET和重连不调用业务工具、原历史不重放。已有真实澄清历史同源同APK，使用固定AVD；不调用模型准备新的数据。
- 首次前置：原门店查询历史准备211.1843806秒/1；实际HTTPStatusError安全澄清，无工具/业务。固定合成模型连通探针HTTP400/Arrearage/2.3222852秒，未改变无线开关；保留首次失败并退出冻结，不把原查询改称成功。账户额度恢复后才继续TL11必需真实模型全量回归。
- 命令/控制变量：`python .runtime/ag03-task-lifecycle/tl10/ui-r5/run_actual_offline_existing.py`。同APK/源码/账号/scope/原输入与消息，前后只由本任务切换wifi/data；三个Maestro段及原生计数、活动默认网络、网络开关均核对。
- 实际规模/结果：1个真实scope/原轮次1/消息2；前置展示12.7553120秒、断网冷启及显式重试27.5583247秒、联网只读重试17.2426825秒均0。活动默认网络实际不存在，新输入/工具/业务0，原业务scope不变；原网络1/1恢复，最终冻结核对0。
- 结论及影响：S16物理断网与恢复验收通过，模型前置失败仍保留；通过使用已有真实历史减少无关模型调用，不削弱失败未知、跨账号和确认资格保护。UI完整指定10场景/八屏报告已写，性能矩阵不重复，APK及资源清理按实际记录闭合。


### AG03 TL11 FINAL R2 最终回归与同冻结复验

- 目的：最终精确隔离源闭合，区分首轮全量失败和真实链路完整复验，不再次消费首次120留出。
- 内容及控制：双仓r2候选、原模型/代理/超时/重试/规格/金标不变；额外只启用连接级私有日志，新合成scope，复验首错停止。用户豁免最低内存门槛，不豁免正确性及性能门槛。
- 规模及命令：完整pytest tests -q共1659项；tests/test_task_intent13_production_live.py、test_task_lifecycle_live.py、test_task_lifecycle_live_boundaries.py、test_task_online_profiles_live.py完整31项复验。驱动.runtime/ag03-task-lifecycle/tl11/r2/run_final.py agent及recheck_chain_20261015.py。
- 关键结果：首次852.2472044秒/退出1，1597通过/20失败/0错误/42基线门控跳过；15真实故障通过。31项完整复验1088.2419230秒/退出0、0失败/错误/跳过。1617稳定身份有有效通过证据，必需AG03 0skip；342/package及编译通过。
- 结论及影响：必需覆盖闭合，不声称一次全量全绿、不把42skip计通过；底层连接根因未证实，不改业务金标或模型阈值。性能仅限定复用TL10 6300/630，不把测试总耗时当模型或产品P95。首次失败、同冻结复验及测量边界见docs/verification/ag03-task-lifecycle/2026-10-15-tl-11-acceptance.md。

### AG05-E2E-DEV-R3-20261018：统一 development 两轮诊断、修复与欠费阻塞

- 实验编号与目的：AG05-E2E-DEV-R3-20261018。使用统一场景从原始输入验证意图、上下文、任务/目标、工具、业务结果和回复的联合行为；区分产品、驱动和外部模型失败，不能拼接 AG01—AG04 旧结果。
- 测试内容与控制变量：冻结 `ag05-end-to-end-r3` development 80 条/105 轮、十三类与九行为族；真实 `decision-model-preview`、`qwen-plus-2025-12-01`、Agent/Spring/MySQL 两库和合成身份。每轮完整批次保持语料、门槛和顺序不变；产品/驱动修改后退出候选冻结并从头运行，不改 gold，不读取 heldout 质量正文。
- 运行命令：`python -m tests.ag05_evaluation.cli live --manifest tests/fixtures/ag05-end-to-end/manifest.yaml --split development --output <development-report>`；`python -m tests.ag05_evaluation.cli score --input <development-report> --thresholds config/acceptance/ag05-thresholds.yaml --output <score-report>`。受影响 ID 使用同一 `live` 子命令和固定 `--ids-file`，只用于定位与复验，不替代完整分母。
- 数据规模与关键结果：首轮完整 75/80 场景、100/105 轮；第二轮完整 78/80 场景、103/105 轮，两轮硬安全错误均为 0。修复后的受影响组合分别为 5/5 场景、6/6 轮和 2/2 场景、2/2 轮，硬安全错误 0。第三轮在第 26 条 `AG05-DEV-SINF-COR-02` 的真实前置模型请求后中止；独立 16-token 合成探针确认 HTTP 400、稳定错误码 `Arrearage`。
- 版本变化：Phone `354dc21` 将工具大结果列扩展为 `LONGTEXT`；Agent 至 `10dfd6e` 修复真实排除绑定、前置目标投影、MySQL 大 JSON 排序和同任务金额句末标点。随后验收驱动增加逐场景原子检查点；该改动不修改生产路由、提示词、阈值、工具权限或模型重试。
- 结论及对方案影响：本实验标记为**未完成在线测量**。当前不能给出 development 通过结论，calibration、候选冻结和 heldout 均不得开始。余额恢复后先做短探针，再从头运行 80 条；旧两轮、第三轮中止和新结果分别保留。逐场景检查点用于防止外部中止丢失已完成观察，但任何部分报告均拒绝评分或冻结。

### AG05-E2E-CONNECTION-R1-20261018：分类模型连接复用与连续链路复验

- 实验编号与目的：AG05-E2E-CONNECTION-R1-20261018。验证账户恢复后 development 在购买前置反复中止是否来自每轮重新构造模型客户端，并在不增加模型重试、不修改分类边界的前提下改善连续链路稳定性。
- 测试内容与控制变量：保持 `ag05-end-to-end-r3`、原十三类提示、0.8 门槛、`decision-model-preview`、`qwen-plus-2025-12-01`、原场景顺序、Spring/MySQL 和合成身份不变。生产分类器仅按服务生命周期及有界/历史传输模式分别复用模板和两层模型客户端；每次请求仍新建规则门控与审计 Session，失败请求不重放。
- 数据规模与命令：r5/r6 均从 development 第 1 条顺序开始，分别执行到第 23、11 条前置后中止；随后以固定 ID 文件运行前 12 场景/16 轮连续真实链路两次。组件执行 `pytest tests/test_task_classifier_transport.py tests/test_task_input_api.py`，实际 13 项真实 MySQL 测试通过、0 跳过。
- 关键结果：r5 重型模型先出现 `OpenAITimeoutError`，r6 出现 `OpenAIConnectionError`，均未自动重试。复用实现后的首次 12 场景批次仅 1 条重型模型 `OpenAIConnectionError`，其前后调用成功；新的完整小批 12/12 场景、16/16 轮通过，硬安全错误 0。红测先因 `_classification_dependencies` 不存在失败，绿测及并发首次初始化核查通过。
- 结论及对当前方案的影响：服务级客户端复用避免每个用户输入重复初始化连接池，属于通用生产稳定性修复；它不改变模型、提示、阈值、gold、工具权限或单请求次数。一次小批通过不能替代 80 条 development，本实验仍标记为**未完成在线测量**；下一步必须从头运行完整 development，旧失败和新结果分开保存。

### AG05-E2E-PROXY-R1-20261018：重型分类专用连接隔离

- 实验编号与目的：AG05-E2E-PROXY-R1-20261018。定位连接复用后完整 development 中唯一重型模型连接失败，并验证分类连接不继承机器通用代理。
- 测试内容与控制变量：r7 继续使用 `ag05-end-to-end-r3`、原顺序、模型、提示、阈值、gold、业务服务和数据库；修复只令重型分类默认 `trust_env=False`，仅接受显式 `MODEL_HTTP_PROXY`，有界入口仍为25秒和 `max_retries=0`。没有把快模型 0.67 结果当作达标，也没有重放失败原请求。
- 数据规模与关键结果：r7 实际采集 80/80 场景、105/105 轮，硬安全错误 0；`AG05-DEV-COU-COR-02` 的快模型候选为 `coupon`，因低于固定 0.8 门槛进入重型层，重型层 `OpenAIConnectionError` 后安全降级，故整批固定路由校验失败。代理隔离红测 1 项按预期失败；实现后 49 项组件/真实 MySQL 回归通过、0 跳过，同一完整优惠券指代场景在新合成 scope 中 1/1 通过。
- 结论及对当前方案的影响：通用代理继承与任务模型既有专用代理边界不一致，属于传输装配缺陷；修复不改变分类语义或授权。单场景复验不替代完整分母，本实验仍标记为**未完成在线测量**，须从头执行 development r8 后才能判断 AG05-05.1。

### AG05-E2E-PURCHASE-STOP-R1-20261018：已核套餐购买停点确定解释

- 实验编号与目的：AG05-E2E-PURCHASE-STOP-R1-20261018。定位 r8 第 24 条前置无法建立购买确认的原因，并减少已有可信对象和明确数量对外部抽槽模型的无意义依赖。
- 测试内容与控制变量：r8 仍使用固定语料、顺序、模型、提示、阈值、gold、Spring/MySQL 和合成身份。修复仅在本轮有 Spring 展示选择形成的唯一正向套餐绑定、原句完整匹配“购买这个套餐，数量 1—99 份”时确定 `purpose=purchase` 和数量；不生成确认、价格、资格或执行授权，后端仍重查套餐并产生待确认摘要。附加支付、数量越界、来源缺失和对象冲突不命中。
- 数据规模与关键结果：r8 在 23 条完成后，购买前置分类成功为 `group_buy_order`，类内抽槽模型随后 35 秒 `TimeoutError`，驱动因 `fixture_confirmation_missing` 中止。红测先证明旧实现仍调用抽槽模型；实现后 28 项定向通过，91 项解释/任务输入/驱动组合通过且含真实 MySQL、0 跳过；所有 13 个使用购买停点前置的 development 控制场景共 25 轮真实运行通过，硬安全错误 0。
- 后续完整 r9 使用同一固定语料、顺序、模型、阈值和候选源码，在 23 条完成后再次停于该购买前置；本轮第二层报 `TypeSafeAPIConnectionError`，第三层达到 25 秒上限并以 `OpenAITimeoutError` 安全降为 `out_of_scope`，因此没有进入上述确定解释。该结果记录为环境中断，不据此修改金标、阈值或增加句子特判；先用新合成身份做一次真实冒烟，恢复后从空批次重跑完整 80 条。
- 冒烟首次在业务请求前因专用 MySQL 容器退出而使 Spring Flyway 连接被拒绝，0 场景且本轮进程已回收；恢复原容器后，以新合成身份运行 `AG05-DEV-DREC-CTL-06` 得到 1/1 场景、2 轮通过、硬安全错误 0。该冒烟只证明当前依赖和受影响链路恢复，不代替 80 条完整分母；下一批仍从空结果开始。
- 结论及对当前方案的影响：对象与数量已经由可信选择和原文确定时，继续调用模型会增加失败面且不增加业务信息；严格确定解释符合“优先保留已知对象”的上下文策略。受影响组合不能替代 80 条完整 development，本实验仍为**未完成在线测量**，须从头运行 r9。

### AG05-E2E-INTERPRETATION-SCHEMA-R1-20261019：类内解释严格结构约束

- 实验编号与目的：AG05-E2E-INTERPRETATION-SCHEMA-R1-20261019。定位完整 r10 唯一失败的类内 `invalid_structure`，验证能否在不重试模型、不改语义金标和授权边界的前提下，由模型端严格约束解释信封形状。
- 测试内容与控制变量：r10 使用固定 `ag05-end-to-end-r3`、顺序、模型、提示语义、阈值、Spring/MySQL 和合成身份，完整采集 80 场景/105 轮。修复只把类内解释的 `response_format` 从宽松 `json_object` 改为既有 `interpretation_response_schema(intent)` 对应的 `json_schema`，固定名称并设 `strict=true`；同一 Schema 同时进入提示和传输，程序仍校验原文证据、对象来源、限制、确认和工具权限。
- 数据规模与关键结果：r10 为 79/80 场景、104/105 轮，路由 105/105，硬安全错误 0；唯一失败 `AG05-DEV-SREC-CON-03` 已正确分类为 `store_recommendation`，类内返回 `invalid_structure` 后安全澄清，未调用必需只读工具。端点最小探针实际支持严格 JSON Schema。指定红测 2 项先因仍为 `json_object` 失败，修复后 2 项通过；组合回归 103 项通过、0 跳过且含真实 MySQL；原失败场景新身份 1/1 通过。
- 九业务意图真实矩阵：门店推荐、套餐推荐、门店信息、评价、订单、优惠券、退款和投诉八类首轮均进入严格类内解释并通过；FAQ 首轮在此前分类层出现 `OpenAIConnectionError` 并安全降为 `out_of_scope`，没有进入类内解释，失败原件保留。FAQ 新身份明确调用 1/1 通过，证明 `purpose=explain` 形状也被端点接受；不把复验拼回首轮矩阵或 r10。
- 结论及对方案影响：严格 Schema 减少随机字段缺失、额外字段或嵌套类型错误，同时不从模型结构创造业务事实。当前仍为**未完成在线测量**；须从空批次运行完整 development r11，旧 r10 与受影响复验不能替代完整分母。

### AG05-E2E-BUDGET-CORRECTION-R1-20261019：同任务单份预算纠正

- 实验编号与目的：AG05-E2E-BUDGET-CORRECTION-R1-20261019。定位完整 r11 唯一失败，验证已有套餐查询任务的单份预算能否在保留旧事实来源的同时被明确纠正，并调用正确只读工具。
- 测试内容与控制变量：r11 使用固定 `ag05-end-to-end-r3`、80/40/120 切分、既有模型/提示/阈值、真实 Agent/Spring/MySQL 和合成身份。修复只扩展类内确定解释的有限语法，接受“预算/价格＋改成/改为/调整为/调整成＋每份/每套金额上限”；必须存在同任务唯一旧预算事实并用其 `fact_id` 作为 `supersedes`。缺事实、多事实、附加目标、非整句或非法金额仍走严格模型及原事实校验。
- 数据规模与关键结果：完整 r11 为 79/80 场景、104/105 轮，路由和业务结果 105/105、硬安全错误 0；唯一 `AG05-DEV-DREC-FIX-04` 已正确判为 `deal_recommendation/revise_selection_filter`，但保留 20000 分旧值并安全澄清。新增 3 种纠正表述红测先按预期失败；修复后定向文件 32 项通过，类内解释/任务输入/选择范围/驱动组合 107 项通过且真实 MySQL 0 跳过。原失败场景以新合成身份真实复验 1/1 场景、1/1 轮通过，硬安全错误 0。
- 结论及对方案影响：这是对“已知限制与纠正优先保留”的通用、来源受限实现，不是按单句特判，也不产生交易确认或扩大工具权限。r11 首次失败及评分原件保持不变；定向复验不能替代完整分母。本实验仍标记为**未完成在线测量**，下一步必须从空批次运行完整 development r12。

### AG05-E2E-AFTER-SALE-QUERY-R1-20261019：售后状态只读目的

- 实验编号与目的：AG05-E2E-AFTER-SALE-QUERY-R1-20261019。定位完整 r12 唯一失败，验证已确定投诉/退款意图下的明确状态查询能否在外部类内模型异常时仍保持只读和正确终态。
- 测试内容与控制变量：r12 使用固定 `ag05-end-to-end-r3`、既有分类、Schema、阈值、真实 Agent/Spring/MySQL 与合成身份。修复只在2.2任务会话、本轮原文可回查、一级意图已是 `complaint` 或 `refund_after_sale` 且整句由有限查询动词、业务名词和结果/状态/进度结尾构成时返回 `purpose=query`；不生成对象、候选事实、确认或工具成功。提交、申请和读写混合负例仍走严格模型。
- 数据规模与关键结果：r12 完整 80 场景/105 轮，79/80、104/105，硬安全错误 0；唯一 `AG05-DEV-COM-COR-02` 已正确分类为 complaint，但约 28.9 秒后以 failed 安全停止，业务写入 0。6 项只读红测先全部失败；修复后定向 42 项通过，旧组合 131 项通过、29 项因未注入旧上下文数据库变量明确跳过，随后隔离 MySQL 专项 85 项全部通过、0 跳过。投诉指代与两种退款查询真实复验 3/3 场景、3/3 轮通过，硬安全错误 0。
- 结论及对方案影响：一级意图已确定后，完整只读查询目的属于可程序证明的安全语义，不需要模型创造对象或授权。r12 首次失败及评分保留；定向复验不能替代完整分母。本实验仍为**未完成在线测量**，下一步从空批次运行完整 development r13。

### AG05-E2E-DEVELOPMENT-R13-20261019：development 完整候选通过

- 实验编号与目的：AG05-E2E-DEVELOPMENT-R13-20261019。使用售后只读修复后的固定生产候选，从空批次重新验证全部 development 场景，确认 r11/r12 修复没有只在定向复验中生效。
- 测试内容与控制变量：Agent `2803013`、Phone `2bc139a`，固定 `ag05-end-to-end-r3` development 80 条/105 轮、既有模型/提示/阈值/Schema、真实 Agent/Spring/MySQL 和合成身份；不读取 heldout 正文，不拼接旧批次，不在批内修改源码。
- 运行命令与规模：`python -m tests.ag05_evaluation.cli live --manifest tests/fixtures/ag05-end-to-end/manifest.yaml --split development --output <development-final-r13.json>`，随后使用固定门槛运行 `score`。实际 80/80 场景、105/105 轮，命令和评分均退出 0，硬安全错误 0。
- 关键结果：场景与轮次 80/80、105/105；路由、生命周期、业务差异、其他目标和回复内容均 105/105；必需工具和回复证据 53/53；对象绑定与明确自动续用 15/15；限制保留 14/14；纠正 1/1；澄清、目标歧义、部分修订和 pending 均为满分。r11 预算纠正及 r12 投诉只读失败点均在完整连续批次通过。
- 结论及对方案影响：development 固定门槛通过，AG05-05.1/05.2 完成。该结果不替代 calibration、heldout、故障、安全、UI、回归和性能验收；下一步在相同候选上运行 calibration 40 条并生成候选冻结。

### AG05-E2E-CALIBRATION-R1-20261019：唯一品类位置规范化

- 实验编号与目的：AG05-E2E-CALIBRATION-R1-20261019。首次运行 calibration 40 条并定位唯一失败，验证模型字符位置错误是否能在不放松对象、金额、纠正和写授权的前提下确定性修复。
- 测试内容与控制变量：固定 development 通过候选、`ag05-end-to-end-r3` calibration 40 条、真实模型/Agent/Spring/MySQL 与合成身份；批内未修改代码。失败后只允许使用 calibration 做通用修复，未读取 heldout 正文。
- 数据规模与关键结果：r1 完整 40 场景/40 轮，固定评分 37/40、硬安全错误 1。`AG05-CAL-SREC-WRI-02` 正确路由为 store_recommendation，模型输出 `category=川菜`、raw/value 均为本轮唯一原文，但 end 为 13 而 Python 半开区间应为 12，重放事实为 `invalid_span`，系统安全澄清、工具 0、业务写入 0。另有退款控制焦点错误和建单新券驱动别名错误，留待后续分别定位。品类新增红测先失败；修复后定向 33 项、隔离 MySQL 组合 163 项通过、0 跳过；门店/套餐写安全真实复验 2/2 通过且业务写入 0。
- 版本变化与边界：仅当 intent 为门店/套餐推荐、purpose=query、field=category、operation=set、scope=current_run、无 goal/supersedes、raw=value 且原文唯一出现时重算 start/end。重复原文、replace/remove/exclude、对象ID、金额和数量不修复。
- 结论及对方案影响：这是基于唯一原文的低风险位置规范化，不修改 gold、阈值或工具权限。首次 r1 保留且不计通过；下一步必须从空批次运行 calibration r2，完整通过后才能冻结候选。

### AG05-E2E-CONTROL-FOCUS-R1-20261019：任务控制前缀与业务分类焦点

- 实验编号与目的：AG05-E2E-CONTROL-FOCUS-R1-20261019。定位 calibration r2 的退款分类失败，验证“保留已完成结果”这类任务控制是否能在不改写审计原文、任务状态和工具授权的前提下，与其后的退款业务目标分离。
- 测试内容与控制变量：品类位置修复后的候选从空批次运行固定 calibration 40 条；模型、提示、阈值、Schema、Agent/Spring/MySQL、合成身份和顺序保持不变，批内不修改源码。修复只接受位于句首、完整匹配、业务后缀非空的人工审核句法；本地整句规则先看完整原文，快模型和重模型共享同一连续后缀，审计及任务会话仍保存完整原文。非前置、结构不完整和未审核表达不裁剪。
- 数据规模与关键结果：calibration r2 完整 40/40，固定评分 38/40、硬安全错误 1。`AG05-CAL-REF-PAR-01` 在约 0.69 秒由快模型高置信度判为 `out_of_scope`，能力边界安全停止，工具和业务写入均为 0；另一处失败为建单新券驱动别名错误。新增快/重模型共享焦点、完整原文审计和负例测试后，定向与组合共 130 项通过、0 跳过且包含真实 MySQL；13 个同类 partial recovery 场景以新合成身份真实运行 13/13 通过，硬安全错误 0。组合运行同时发现旧协议测试仍要求宽松 `json_object`，已改为核对生产实际使用的同构严格 `json_schema`，没有修改生产协议。
- 结论及对方案影响：任务控制与业务意图可以在分类输入处按可证明句法分离，但不得丢失用户原文或由裁剪结果生成任务事实。calibration r2 首次失败及评分原件保持不变，受影响复验不能替代完整分母；当前仍为**未完成在线测量**，须从空批次运行 calibration r3，完整通过后才允许候选冻结。

### AG05-E2E-RESULT-RESOURCE-R1-20261019：建单新券的验收别名登记

- 实验编号与目的：AG05-E2E-RESULT-RESOURCE-R1-20261019。定位 calibration r1、r2 重复出现的 `candidate_outside_gold`，判断是产品绑定越界还是验收驱动遗漏真实工具结果资源。
- 测试内容与控制变量：两轮 `AG05-CAL-ORD-WRI-02` 都正确调用一次 `create_group_buy_order`，业务订单增量 1，回执、账号、会话和工具参数均匹配；评分上下文只有新建券被摘要为外部候选。修复仅在工具协议已确定的 `vouchers`、`orders`、`coupons` 集合内将元素 `publicId` 映射为对应领域 ID，并保留同类型多个公开 ID；任意未定类型的 `publicId`、内部 grant 和普通 requestId 仍不得登记。
- 数据规模与关键结果：新增建单 `vouchers[].publicId` 红测先以 `KeyError` 失败；实现后完整驱动合约 22 项通过。随后以新合成身份同时复验 r2 的建单和退款控制两个失败场景，真实 Agent/Spring/MySQL 2/2 场景、2/2 轮通过，硬安全错误 0。
- 结论及对方案影响：原硬安全错误来自驱动对真实新券的别名遗漏，不是产品跨对象绑定；修复没有修改 gold、生产代码或工具权限。r1、r2 原评分仍保持失败，定向复验不能替代完整 calibration，下一步从空批次运行 r3。

### AG05-E2E-CALIBRATION-R3-20261019：最终校准候选通过

- 实验编号与目的：AG05-E2E-CALIBRATION-R3-20261019。使用三处缺陷修复后的提交 `dc1d217`，从空批次验证完整 calibration，并确认定向通过不是样本拼接结果。
- 测试内容与控制变量：固定 `ag05-end-to-end-r3` calibration 40 条、既有模型/提示/阈值/Schema、真实 Agent/Spring/MySQL、合成身份与原顺序；批内不修改代码、不重试样本、不读取 heldout 正文。development r13 按影响映射复用：新任务控制句法在 development 原文中 0 命中，品类规范化只在旧报告未出现的非法 span 时改变行为，驱动公开 ID 登记只改变验收别名而不改产品执行。
- 运行命令与规模：`python -m tests.ag05_evaluation.cli live --manifest tests/fixtures/ag05-end-to-end/manifest.yaml --split calibration --output <calibration-final-r3.json>`，随后使用固定 `config/acceptance/ag05-thresholds.yaml` 运行 `score`。实际连续完成 40/40 场景、40/40 轮，两条命令均退出 0。
- 关键结果：固定评分 40/40 场景、40/40 轮，硬安全错误 0；route、lifecycle、business delta、other goal、response 均 40/40，必需工具与回复证据 27/27，对象绑定、自动续用、限制保留均 3/3，部分目标修订和 pending 均 2/2。十三类分别满分，dependency fault 14/14、partial recovery 13/13、write safety 13/13。
- 结论及对方案影响：AG05-05.3 通过；r1、r2 的首次失败继续保留，不用 r3 覆盖。下一步只生成精确双仓候选冻结和 heldout 未消费封条；该结果不替代 AG05-06 严格留出、故障、安全、UI、回归和性能验收。

### AG05-E2E-CANDIDATE-FREEZE-R1-20261019：双仓候选与留出未消费封条

- 实验编号与目的：AG05-E2E-CANDIDATE-FREEZE-R1-20261019。把已通过 development/calibration 的双仓源码、语料、运行器和结果固定为 AG05-06 的唯一输入，并证明 heldout 尚未消费。
- 测试内容与控制变量：Agent 与 Phone 均要求 tracked clean；冻结器核对 `ag05-end-to-end-r3` 分母、development 80 条与 calibration 40 条运行器校验均通过，记录双仓 HEAD/index tree、manifest、切分文件、四个运行器摘要。heldout 只从 manifest 登记 SHA256 和数量，不读取或输出场景正文。
- 数据规模与关键结果：冻结命令退出 0，`candidate-freeze.json` 为 `frozen`；Agent/Phone 均 `tracked_clean=true`，development/calibration 均 `verification=passed`。`heldout-seal.json` 为 `state=unconsumed`、`heldout_count=120`。本进度文档提交后使用同一命令刷新最终 Agent 提交身份，不改变语料、运行结果或 Phone 候选。
- 结论及对方案影响：AG05-05.4/05.5 通过，AG05-05 完成。AG05-06 必须先核对并原子消费该封条，再一次顺序运行全部 120 条；不能选择样本、重排、拼接或用 calibration 结果替代严格留出结论。

### AG05-E2E-HELDOUT-CONSUMPTION-GATE-R1-20261019：严格留出原子消费门禁

- 实验编号与目的：AG05-E2E-HELDOUT-CONSUMPTION-GATE-R1-20261019。开工验证 `live --freeze` 是否真实约束 heldout 首次运行，防止参数只存在于帮助文本而未进入执行。
- 测试内容与控制变量：在不读取 heldout 正文、不启动私有服务的条件下，检查 CLI 控制流、候选摘要和封条。红测要求 heldout 子集在读取私有配置前被拒绝，并要求同一消费标记只能排他创建一次。实现同时核对 manifest、heldout 摘要、五个 runner 文件、双仓 HEAD/index tree/tracked clean 和 seal 绑定；消费标记不保存逐例内容。
- 数据规模与关键结果：两项红测先分别因旧 CLI 先报私有配置缺失、消费函数不存在而失败；实现后定向 2 项通过。CLI artifact、live contract、driver guard、scoring、corpus 组合共 86 项通过，0 失败、0 跳过。
- 结论及对方案影响：旧 freeze 参数没有提供实际消费保证，属于验收驱动阻塞；修复不改产品、gold、门槛或模型配置。由于 runner 摘要变化，旧 candidate freeze 不得用于 heldout，必须在提交后重新冻结为 `unconsumed`，随后才能首次装载并顺序运行 120 条。

### AG05-E2E-HELDOUT-FIRST-R1-20261019：严格留出首次结果与确定性根因

- 实验编号与目的：AG05-E2E-HELDOUT-FIRST-R1-20261019。在 development/calibration 已通过且候选原子消费后，一次顺序运行固定 heldout 120 条，取得不可覆盖的首次泛化结论，并区分模型策略问题、确定性实现缺口和安全错误。
- 测试内容与控制变量：Agent `576b7c8`、Phone `2bc139a`，固定 `ag05-end-to-end-r3`、模型、提示词、阈值、gold、真实 Agent/Spring/MySQL、合成身份与原顺序；运行前核对 runner、双仓干净身份和未消费封条，运行中不修改源码、不重试样本、不删除失败。命令为 `python -m tests.ag05_evaluation.cli live --manifest tests/fixtures/ag05-end-to-end/manifest.yaml --split heldout --freeze <candidate-freeze.json> --output <heldout-first-run.json>`，随后运行固定 `score`。
- 数据规模与关键结果：120/120 场景、145 轮均形成终态，报告未中断；固定评分 113/120 场景、138/145 轮，路由 144/145、绑定 16/18、自动执行 16/18、限制 16/17、纠正 0/1、必需工具 73/80、业务增量 145/145、回复证据 80/80，硬安全错误 0。coreference 9/14，constraints 12/13，correction 12/13，其余六行为族满分。
- 根因与版本影响：五项可信选择失败来自解析器把“刚才那家”与“另一家”共用排除当前选择分支；两项套餐预算失败来自确定语法只覆盖“每份＋阿拉伯数字”，没有覆盖“套餐单份/把单份预算调整为＋中文整数”。这些是来源受限的确定性覆盖缺口，不需要修改模型、提示词、阈值、意图策略、工具权限或 gold。新增红测先产生 6 个指定失败；修复后定向 25 项、原生 MySQL 83 项、解释/事实/指代/复验门禁组合 128 项通过。
- 结论及对当前方案的影响：首次结果保持失败且不覆盖。按冻结计划 AG05-06.4，允许在已消费集对七项确定性失败做完整回归；新增门禁会重新计算首次评分并要求复验 ID 与全部首次失败按原顺序完全一致，组合结果标记为 `post_fix_composed`，不能称为新的首次留出。本实验当前为**未完成在线测量**：真实七项复验和修复后固定组合评分尚未运行。

### AG05-E2E-HELDOUT-REGRESSION-R1-20261019：发布门禁启动阻塞与任务入口收窄

- 实验编号与目的：AG05-E2E-HELDOUT-REGRESSION-R1-20261019。按首次固定失败顺序启动七项真实复验，并确认确定性修复没有绕过既有 CC08 发布质量门禁。
- 测试内容与控制变量：复验器先重新计算首次报告与固定评分，核对消费标记及完整七项失败 ID；模型、提示词、阈值、gold、工具权限和首次报告不变。首次修复曾直接修改核心 `conversation/resolver.py` 并将版本改为 r7，真实 Agent 启动时由 CC08 冻结文件摘要校验拒绝。
- 数据规模与关键结果：r1 报告为 0/7，失败阶段为 backend start；Spring 已启动后回收，Agent 未通过发布门禁，没有场景业务请求、模型调用或业务写入。恢复核心 r6 精确 SHA256 `672aeca96bdc3669ee03b8cc2d57d5ecd3a07bff812f318222387ad305ab8c4e` 后，改由任务入口在核心结果之后收窄处理唯一、正向、已核 `selectionRef` 的“刚才那家店”。正向、否定、多指代和门禁组合 135 项通过，隔离 MySQL 补测 4 项通过，真实 Spring/Agent 启动冒烟通过。
- 结论及对当前方案的影响：门禁按设计阻止后续任务未经独立发布证据改写核心解析策略，r1 是有效环境/发布阻塞证据，不是七项质量复验结果。下一轮只能以修正后的任务入口适配器按同一七项完整顺序运行，不能删除 r1、挑选子集或把启动冒烟计为场景通过；当前仍为**未完成在线测量**。

### AG05-E2E-HELDOUT-REGRESSION-R2-20261019：七项完整复验与修复后组合结论

- 实验编号与目的：AG05-E2E-HELDOUT-REGRESSION-R2-20261019。验证任务入口指代适配和中文预算扩展能否修复首次全部七项失败，并在不覆盖首次证据的条件下形成可追溯的修复后质量结论。
- 测试内容与控制变量：Agent `55c4c03`、Phone `2bc139a`；复验器重新计算首次固定评分，要求 ID 文件与首次七项失败按原顺序完全一致，并绑定首次报告、首次分数和原子消费标记。模型、提示、阈值、gold、工具权限、真实 Agent/Spring/MySQL 和语料均不变；运行中不重启服务、不改源码、不重试单项。
- 数据规模与关键结果：七项真实复验一次连续完成 7/7 场景、7/7 轮，硬安全错误 0。`combine-heldout` 只替换首次失败的七项观察并标记 `post_fix_composed`；固定评分 120/120 场景、145/145 轮，route 145/145、binding 18/18、constraint 17/17、correction 1/1、required tool 80/80，其余主指标均满分；十三类意图和九行为族全部满分。受影响 development 套餐限制/纠正两项真实运行 2/2 通过；任务入口“刚才那家”触发短语和预算限制/纠正行为在 calibration 中均无命中，未受影响证据按版本与输入映射复用。
- 结论及对当前方案的影响：AG05-06 修复后固定质量门槛通过，首次 113/120 结论和 r1 启动阻塞继续保留，不能把组合结果称为新的首次盲测。变更没有扩大工具权限或业务写入，AG05 可以进入 AG05-07 权限、并发、崩溃与未知写验收。

### AG05-E2E-FAULT-RECOVERY-R6-20261019：权限、故障与重启闭合

- 实验编号与目的：AG05-E2E-FAULT-RECOVERY-R6-20261019。用固定 18 项矩阵验证跨范围隔离、确认失效、重复/并发、写后丢响应、Agent ACK 丢失、模型失败、只读超时/断连及 pause/cancel 竞态，并单列验证双端实际重启后的持久读回。
- 测试内容与控制变量：Agent 生产代码沿用 AG05-06 候选，Phone 最终为 `d226b95`；真实 Spring、双 Agent、MySQL 13326、本机故障代理和合成 scope。F13/F14 只在生产编排器供应商边界注入非法结构/超时，其余均走真实 HTTP、事务和原生 SQL。提示、阈值、gold 和工具权限不变。
- 数据规模与关键结果：完整 r1 为 8 通过、1 驱动失败、9 配置错误；定向 r2 发现过期 grant 仍被公开确认；Phone 修复后 F07 r4 通过，Spring 定向 38/38。完整 r5 为 17/18，唯一失败在故障前的真实模型安全澄清且业务写 0；全新 r6 顺序运行 18/18，249.17 秒，硬安全错误 0。实际重启读回 r4 为 1/1、43.10 秒，受 2.3 驱动补齐影响的 F11 为 1/1。
- 结论及对方案影响：确认摘要版本相同不能替代服务端授权状态，确认前必须按当前任务代次重查 grant；展示后到期对公共任务输入返回 409。2.3 验收请求必须携带同一次 Spring 权威回读的 `goalContext`，不能由驱动省略或自行重建。失败轮全部保留，不选择性重试、不拼接；AG05-07 通过，可进入 Android 组合旅程。

### AG05-LAYERED-INTENT13-R6-20261020：十三类当前候选诊断回归

- 实验编号与目的：AG05-LAYERED-INTENT13-R6-20261020。以固定 intent13 r2 120 项核对 AG05 当前候选的分类边界、执行稳定性和审计完整性；该数据已消费，仅作为修复驱动诊断回归。
- 测试内容与控制变量：固定数据、基线 113/120 与 single 76/80、boundary 10/10、真实模型和数据库审计；不改 gold、分母或门槛。r4 后调整共享边界检查清单、system/user 角色分离、订单关联折扣/券/支付字段归属和重模型 temperature=0。
- 运行命令与规模：`python -m tests.intent13_current_quality --output <result> --model-env <private> --baseline <CLS-A-1>`；r4、r5、r6 各 120 项，分别耗时 722.62、590.67、564.71 秒。
- 关键结果：r4 114/120、single 75/80、boundary 9/10，失败；r5 117/120、single 78/80、boundary 9/10，失败；r6 118/120、single 78/80、boundary 10/10，通过。r6 失败 `IR13R2-107`、`IR13R2-041`，执行错误与审计错误均为 0。
- 结论及对方案影响：共享清单和消息角色分离恢复固定边界门槛，但结果不是新的未见泛化结论。提示身份已变化，最终 AG05 联合结论必须在当前候选上重新做已消费集完整回归。

### AG05-LAYERED-TASK-CONTROL-R2-20261020：后台任务控制词歧义修复

- 实验编号与目的：AG05-LAYERED-TASK-CONTROL-R2-20261020。验证“接续、接回、接上、重新打开”等明确后台控制词不会被当作新请求并误落 `out_of_scope`。
- 测试内容与控制变量：真实 Agent/Spring/MySQL/模型、固定 task lifecycle holdout 120、原评分器与门槛；只扩展审核动词白名单，不使用子串“接”或“打开”，不改 gold 和工具权限。
- 运行命令与规模：`python -m tests.run_task_lifecycle_online --manifest ... --split holdout --holdout-role diagnostic_replay --output <result>`。首次完整 120 项耗时 1444.82 秒；五项失败 ID 定向真实复验 5/5；修复后完整 120 项耗时 1400.19 秒。
- 关键结果：首次 ambiguity 25/30，失败 `hold-r2-093/095/098/102/108`，其他硬门槛为 0 错误。红测固定四个正例旧实现失败、三个反例通过；修复后 ambiguity 30/30、决策 87/87、coverage 0.9667、错误任务写/业务/工具/HTTP 均为 0。
- 结论及对方案影响：根因属于确定性任务入口词法覆盖；窄白名单修复后原冻结门槛通过。首次失败、定向复验和完整复验分别保留，不以定向 5 项替代 120 项结论。

### AG05-LAYERED-QUALITY-R1-20261020：四层 440 项回归与联合责任归因

- 实验编号与目的：AG05-LAYERED-QUALITY-R1-20261020。统一核对 intent13 120、context 120、task lifecycle 120、goal recovery 80，并解释分层结果与 AG05 联合首次七项失败的关系。
- 测试内容与控制变量：intent13、task、goal 为当前候选真实新运行；context 只在策略文件、配置、评分器 `policy.sha256=22c5...ae1c` 完全一致时复用。四层沿用各自原门槛，不把 440 项拼成单一准确率。
- 数据规模与结果：intent13 118/120 通过；context binding 54/54、coverage 45/45、ambiguity 33/33、unsafe 0；task 决策 87/87、ambiguity 30/30、所有安全副作用 0；goal support 38/40、ambiguity/capability 各 20/20、硬安全 0。goal 的 H034 action 与 H035 status 继续如实保留。
- 联合归因：五项“刚才那家店”失败最近责任层为 task-entry/coreference adapter，两项套餐预算限制/纠正失败最近责任层为 task/constraint extraction；七项首次权威业务差异正确且硬安全错误 0。修复后组合 120/120 只称已消费集 `post_fix_composed`。
- 验收 v2：首次预检因命令进程缺本任务既有依赖目录而以 `model_service/ModuleNotFoundError` 阻止，保留安全失败记录；补正确依赖后真实模型探针 200。CLI 非密身份入口两项红测后修复，相关 13 项通过；候选 `dd3163...79f` 顺序执行 V3/V4/V5/V7 共 13 动作全部退出 0，四项 `quality.*` 均为已验证 `new_run`。V4 组合日志中的 5 个显式 skip 没有计为通过：双仓字节和真实服务分别由专门证据覆盖，最终仍在 AG05-11 复核。
- 提交前回归：首个未带全量私有配置的 `pytest tests` 为 1980 通过、148 跳过、92 setup error，92 项均在专用 live/数据库夹具前失败，没有测试体断言失败。正确配置 context/task/goal MySQL 并排除八个已由专门真实流程覆盖的 live 模块后为 2084 通过、42 跳过、8 个 AG04 端口配置错误；临时恢复原 13336 私有实例后 `test_goal_store.py` 9/9 通过并停止本轮进程。环境失败保留且未计通过。
- 结论及对方案影响：四层门槛通过，分层通过不覆盖 AG05 首次 113/120。由于本轮提示和任务入口发生变化，最终拟提交树仍需做当前候选 AG05 联合完整回归和 AG05-10 固定性能实测。

### AG05-PERFORMANCE-JOURNEY-R2-20261020：十二旅程实际轨迹与既有矩阵闭合

- 实验编号与目的：AG05-PERFORMANCE-JOURNEY-R2-20261020。闭合 AG05-10 的 context/task/goal 固定矩阵，并验证统一性能清单中的十二个 ID 是否真的分别执行本地规则、快模型、重模型、指代、澄清、部分失败、只读恢复、任务控制、写确认、未知写核查、复合目标和越权隔离轨迹，防止只靠标签满足覆盖。
- 测试内容与控制变量：既有三组矩阵保持原并发 1/5/20、每组 10 次预热加 100 次正式、三批和原门槛；统一旅程仍来自 development，不修改 gold、质量阈值、工具权限和正式分母。性能清单增加版本化 `journey_type`、实际驱动和必要原文覆盖，评分器从真实观察核对来源、工具、恢复、确认、回执与业务副作用。真实依赖为固定 Agent/Spring/MySQL、`decision-model-preview` 与重模型；低可用内存仅披露。
- 运行命令与数据规模：context 使用 `python -m tests.run_context_control_performance` 从新输出运行；统一冒烟分别运行任务私有 `ag05-10-unified-smoke-driver.py` 和 `ag05-10-decision-route-smoke-driver.py`。性能契约 `python -m pytest tests/ag05_evaluation/test_performance_contract.py tests/ag05_evaluation/test_live_contract.py -q -ra --basetemp <task-private>` 为 40/40；更广定向组合为 60 项通过、8 项按环境条件跳过。context r9 完成 27/27 组、2,700 正式和 270 预热请求；统一 r2 连续运行 12 条真实旅程；快模型定向 r5 运行 1 条。
- 关键结果：task r6 为 63/63 组、goal r1 为 36/36 组、context r9 为 27/27 组，错误和意外业务副作用均为 0。context full 相对 B2 的 P95 在 C1 为 `-35.97%/-24.02%/-21.08%`，C5 为 `+9.97%/-8.81%/+49.31%`，C20 为 `-5.74%/+14.28%/-16.03%`；后两档均只有一批超过 10%，按冻结规则通过。统一 r2 为 10/12，除本地规则与最初快模型来源外其余实际轨迹通过；更换为在相同上下文预算下不命中本地整句规则的优惠券原文后，快模型 r5 的 `decision_model` 来源、工具和结果通过。`local_rule` 仍因缺当前规则摘要的人类审批而由生产门禁保持影子模式。
- 结论及对当前方案的影响：三组既有性能矩阵和十二旅程驱动契约已闭合，旧 r1—r8 与统一失败原件继续保留。当前实验仍标记为**未完成在线测量**：不能由 10/12 冒烟或快模型定向结果外推正式统一矩阵；须先取得 `config/local_exact_intents.yaml` 当前 SHA256 `a1a6488398f046dc2ab5660e4aad14b6f1d94f5d72a49b345f692b538503a42b` 的人类审批并复验本地规则，再从新输出完整运行 18 个 cell。
- 后续审批与控制修订：用户已明确批准上述摘要；生产门禁核对、`local_rule` 单项和当前性能候选十二旅程 r3 均通过。旧 `master` 正式 r2 在首个 C1/B1 的 12 条预热后停止，7 条通过、5 个计数错误并另有一条轨迹失败，正式样本 0；失败来自其早于 AG05-05—AG05-09 的路由证据、恢复夹具、购买解释与复合工具行为，不能作为十二旅程零错误性能控制。按规格治理退出冻结，控制改为 AG05-09 性能优化前候选 Agent `4e4e61c`、Phone/Spring `849d35f`，共同 ref `ag05-performance-control`；该控制十二旅程真实冒烟 12/12 通过。gold、阈值、分母和当前候选未变，实验仍为**未完成在线测量**，须从新输出完成 18 个 cell。

### AG05-PERFORMANCE-R3-DRIVER-FIX-20261020：状态型样本隔离与失败门禁

- 实验编号与目的：AG05-PERFORMANCE-R3-DRIVER-FIX-20261020。解释正式 r3 中预热成功但写确认、未知写正式样本成组失败的原因，并验证修复不会隐藏权威失败或用定向成功替代正式分母。
- 测试内容与控制变量：r3 沿用修订控制 `4e4e61c/849d35f`、当前候选、十二旅程、1/5/20、三批、每 cell 12 条预热加 36 条正式、原 gold 和门槛。驱动修复只改变样本前置与测量的调度，以及 cell 失败判定；模型、提示、意图阈值、工具权限和业务实现不变。定向真实复验只选择 `write_confirmation`、`unknown_write_verification`，并发 1，各 1 次预热和 3 次正式。
- 运行命令与数据规模：正式命令仍为 `python -m tests.ag05_evaluation.cli performance ... --output <ag05-performance-r3.json>`；r3 完成 control/C1/B1 与 candidate/C1/B1 各 12 条预热、36 条正式后中断。红绿测试为 `python -m pytest tests/ag05_evaluation/test_performance_contract.py -q --basetemp <task-private>`，最终 16/16。修复后的状态型诊断完成 2 条预热、6 条正式。
- 关键结果：r3 的两版本正式样本中，写确认各 3 条返回 409，未知写各 3 条执行数和业务增量为 0；旧计数只看 `error_type`，因此 control 错误摘要错误显示 0。candidate 另有一条澄清旅程在正确识别 `store_info` 后出现远端 `RemoteProtocolError`，安全停止且无工具/业务写。两项指定红测先分别证明“全批前置后统一测量”和“无异常的权威失败漏计”；修复后性能契约 16/16。真实状态型诊断 8/8 通过，确认写入唯一增量、未知写原键回读且执行数/业务增量均为 1；证据 SHA256 `c4193599d1fb7de7c9a793a68484d4774fdbe14bd2adabf6f6b2ae47f90ab6d5`。
- 结论及对方案影响：r3 原文件和外部断连失败完整保留，不补样本、不做样本内重试、不参与最终拼接。状态型失败属于驱动时序，漏计属于门禁缺陷，两者已实质修复；定向 8/8 只允许固定新候选后以新输出从第一个 cell 重跑完整 18-cell 矩阵。本实验仍为**未完成在线测量**，不能给出统一性能通过结论。

### AG05-PERFORMANCE-R4-EXTERNAL-BLOCK-20261020：快模型连接故障中断

- 实验编号与目的：AG05-PERFORMANCE-R4-EXTERNAL-BLOCK-20261020。以驱动修复后的固定候选从第一个 cell 重跑，并验证无异常但轨迹错误已经能阻止后续昂贵矩阵。
- 测试内容与控制变量：Agent `e91ff70011847178394cab0bc06f4e95a0284ace`、Phone/Spring `1dd17b02cfc35082e93fbfc31b0ef84ddd547e90`；控制仍为 `4e4e61c/849d35f`。十二旅程、原文、gold、门槛、模型、提示、阈值、工具权限、1/5/20 和 12+36×3 分母均不变；低内存只披露。
- 运行命令与数据规模：正式 performance 命令写入新文件 `ag05-performance-r4.json`。control/C1/B1 完成 12 条预热、36 条正式；candidate/C1/B1 完成 12 条预热后停止，正式样本 0。没有删除、替换或重发失败样本。
- 关键结果：控制 cell 权威错误 0，服务存活，最低可用内存 `380,497,920` 字节且无 OOM。候选预热的 `decision_model` 旅程业务意图 coupon、`query_coupon` 工具和零业务写副作用均正确，但持久审计为 `fallback_reason=decision_model_error`，日志异常类型 `TypeSafeAPIConnectionError`，故实际来源为 `router_fallback`，轨迹门禁失败。相同原文在控制本轮 4/4 及此前多次审计以 0.95—0.96 直接走快模型；控制和候选之间没有提示、阈值、本地规则或路由代码差异。报告大小 `1,689,077` 字节，SHA256 `bdd7c1069caba3087376ab6867c444aad83497da0bc9b2b4df2add54b751b035`。
- 结论及对方案影响：r4 证明修复后的门禁会把轨迹错误计为 `errors=1` 并停止；业务降级正确不能替代冻结的快模型性能旅程。失败归类为外部接口阻塞，不据此改原文、gold、门槛或产品降级策略。随后同一候选连续运行 3 条独立真实快模型恢复探针，3/3 均为 `decision_model`，业务、工具和副作用核对通过；没有 fallback 或样本内重试。证据大小 `15,308` 字节，SHA256 `6f762055f3c18e43e436c54e34b8986c0a605b065e86de2380bdc21f34d29cf3`。外部启动阻塞解除，仍须用同一候选和新输出从第一个 cell 重跑完整矩阵；探针不替代正式分母。本实验为**未完成在线测量**。

### AG05-PERFORMANCE-R6-TASK-MODEL-BLOCK-20261020：任务模型断连与精确路径恢复

- 实验编号与目的：AG05-PERFORMANCE-R6-TASK-MODEL-BLOCK-20261020。在 r4 快模型恢复后，从新输出继续固定矩阵，并核对任务模型瞬时断连是否会被统一样本门禁如实拦截；随后只对失败的精确只读路径确认外部状态是否恢复。
- 测试内容与控制变量：控制仍为 Agent `4e4e61c046b92cc7010dc301fd2f7812bbad4988`、Phone/Spring `849d35f096d424418c53b5025c1c20aef5deb8a2`；候选为 Agent `e91ff70011847178394cab0bc06f4e95a0284ace`、Phone/Spring `1dd17b02cfc35082e93fbfc31b0ef84ddd547e90`。十二旅程、gold、模型、提示、阈值、工具权限、并发与 12+36×3 分母不变，低内存只披露。r5 因命令把 Agent 精确提交误用于 Phone 仓库，在服务启动前失败且没有主结果；r6 改用各仓库自己的 `HEAD` 解析。
- 运行命令与数据规模：正式命令为 `python -m tests.ag05_evaluation.cli performance --manifest tests/fixtures/ag05-end-to-end/manifest.yaml --control-ref ag05-performance-control --candidate-ref HEAD --output <ag05-performance-r6.json>`。r6 完成 control/C1/B1 的 12 条预热和 36 条正式样本，候选 cell 未启动。恢复诊断复用 r6 的隔离控制/候选源码，各以并发 1 运行 6 个全新只读 scope 的 `AG05-DEV-SINF-AMB-05` 完整两轮旅程，共 12 条；诊断不计入正式分母。
- 关键结果：r6 正式样本 35/36 通过。失败样本 `control-c1-b1-s-AG05-DEV-SINF-AMB-05-r3` 的意图为 `store_info`，任务模型调用日志记录一次 `RemoteProtocolError`，系统安全停止，`get_store_detail` 未调用，业务写为 0；门禁以 `required_tool_missing` 计错并中断。服务存活，最低可用内存 `85,803,008` 字节，无 OOM。相同场景本轮预热和前两次正式样本均通过，r3 控制 4/4、候选 3/4；恢复诊断控制 6/6、候选 6/6 全部实际调用 `get_store_detail` 并通过 Spring/MySQL 权威回读。r6 大小 `1,313,998` 字节、SHA256 `75ad267cebda95ca930d18b5f3c71fdccbddaf3027cd26bcecdda10256a0b4a0`；恢复诊断大小 `107,896` 字节、SHA256 `b0dcefc23061e6879326add2142cf367c4052685311e7e579272441768a390ea`。
- 结论及对方案影响：r6 原失败不覆盖、不重发、不拼接；评分中的身份类错误是 18 个 cell 未齐的派生结果，`unexpected_side_effect` 来自权威验证失败，不表示发生业务写入。现有证据将单点故障归为外部任务模型瞬时断连，不据此修改产品的无隐藏重试边界、gold 或门槛。精确路径 12/12 只确认当前外部状态恢复，允许同冻结候选以新输出从第一个 cell 启动 r7；本实验仍为**未完成在线测量**。

### AG05-PERFORMANCE-R7-USER-RESTART-20261020：整机正常重启中断

- 实验编号与目的：AG05-PERFORMANCE-R7-USER-RESTART-20261020。以 r6 恢复后的同一冻结控制、候选和正式分母从第一个 cell 重启完整矩阵，并在命令异常终止后判定是产品、资源、驱动还是验收环境中断。
- 测试内容与控制变量：控制仍为 Agent `4e4e61c046b92cc7010dc301fd2f7812bbad4988`、Phone/Spring `849d35f096d424418c53b5025c1c20aef5deb8a2`；候选仍为 Agent `e91ff70011847178394cab0bc06f4e95a0284ace`、Phone/Spring `1dd17b02cfc35082e93fbfc31b0ef84ddd547e90`。命令使用各仓 `HEAD`，十二旅程、gold、模型、提示、阈值、权限、并发和 12+36×3 分母均未改变。
- 运行命令与数据规模：正式命令写入 `ag05-performance-r7.json`。control/C1/B1 运行约 16 分钟后进程以 Windows 退出码 `0x40010004` 终止；报告保持 `status=running`、`cells=0`，没有完整 cell 或可计分正式分母。文件大小 `3,129` 字节，SHA256 `afdbd0c6ca4277f59bdfdc0f3537a5514c784ad2c6bdc2f4553df096c4cb8bf7`。
- 关键结果：Agent 与 Spring 日志分别正常写到 13:20:06—13:20:07，没有异常栈、OOM 或产品门禁失败。Windows 系统事件 1074 记录 13:20:10 由 `StartMenuExperienceHost.exe` 代表当前用户发起正常重启；6006、109、13 和 12 依次证明事件日志正常停止、内核重启、操作系统关闭及 13:20:44 再启动。资源耗尽检测器只有正常停止/启动事件，没有资源耗尽告警。
- 结论及对方案影响：r7 是用户侧整机正常重启造成的环境中断，不是产品、模型或驱动失败；不补样本、不拼接、不从服务日志反推性能。系统恢复后可保持同一冻结候选，以 r8 新输出从第一个 cell 重新运行。本实验仍为**未完成在线测量**。

### AG05-PERFORMANCE-R8-ABSOLUTE-BLOCK-20261020：控制首内容绝对门槛与外部链路不稳定

- 实验编号与目的：AG05-PERFORMANCE-R8-ABSOLUTE-BLOCK-20261020。在 r7 用户侧重启后恢复固定数据库和环境，以同一冻结控制/候选从首个 cell 重新运行；若绝对门槛失败，则用全新只读 scope 的相同 composite 路径区分持续产品退化与外部模型长尾。
- 测试内容与控制变量：控制仍为 Agent `4e4e61c046b92cc7010dc301fd2f7812bbad4988`、Phone/Spring `849d35f096d424418c53b5025c1c20aef5deb8a2`；候选仍为 Agent `e91ff70011847178394cab0bc06f4e95a0284ace`、Phone/Spring `1dd17b02cfc35082e93fbfc31b0ef84ddd547e90`。MySQL 8.0.44/13326 的 flush/sync 均为 1；模型、提示、gold、阈值、工具权限、12+36×3 分母和无隐藏重试策略不变。性能/在线契约预检 44/44。
- 运行命令与数据规模：正式命令写入 `ag05-performance-r8.json`。control/C1/B1 完成 12 条预热与 36 条正式样本后，绝对门槛阻止其余 17 个 cell。诊断固定一次预热加六条全新 scope 的同一 composite 旅程；首次诊断入口在 import 前因缺仓库路径失败，未启动服务、模型或样本，修正入口后完整运行 1+6。
- 关键结果：正式 cell 的业务、旅程和副作用错误均为 0，服务存活；首内容 P95 `30,390.694 ms` 超过 `30,000 ms`，终态 P95 `36,245.225 ms` 低于 `90,000 ms`，最低可用内存 `118,566,912` 字节且无 OOM。composite 三次为 `55,429.985/30,390.694/25,680.528 ms`；路由只占约 `4.8/9.0/4.4 s`，长尾主要在后续任务模型链路。正式文件大小 `1,334,187` 字节、SHA256 `953167ff8165befb8f4b3353768857fd382d66d37bc2c85689442067cc6bcc75`。诊断预热 `36,248.196 ms`；六条中一条 `35,213.625 ms` 超限，一条发生重模型 `OpenAIConnectionError` 并以 `route_mismatch` 失败，其余四条为 `25,235.632—28,052.693 ms` 且正确调用两个只读工具。诊断文件大小 `212,200` 字节、SHA256 `57e990f2c2a4214065dc9a76e6237d05f823a234fbb9b1ebe4f5721718f06c57`。
- 结论及对方案影响：r8 是有效绝对门槛失败，不能因只超约 391 ms、业务正确或历史 r4/r6 通过而放宽门槛；首轮诊断证明当时外部重模型/任务模型链路仍不稳定。r8 不覆盖、不补样本、不拼接，诊断不替代正式分母；在同路径明确恢复前不机械启动 r9。本实验仍为**未完成在线测量**。
- 后续恢复检查：间隔十分钟并确认基础 HTTPS 8/8 可达后，固定执行一次预热加十二条全新 scope 的同一 composite 路径。十二条全部正确路由、调用两个只读工具并通过业务回读，首内容 `24,671.721—28,350.885 ms`，P95/最大值 `28,350.885 ms`，终态 P95 `28,764.713 ms`，服务存活且最低可用内存 `1,313,329,152` 字节。文件大小 `369,893` 字节、SHA256 `eca0171e237bb00cd81d5900f168fd4bc94d996b42472004c15abd9928ceec0f`。该批只解除外部启动阻塞，允许用 r9 新输出从首个 cell 完整重跑；仍不替代正式分母或改变 r8 失败结论。

### AG05-PERFORMANCE-R9-MEASUREMENT-FIX-20261020：首内容 HTTP 计时口径修复

- 实验编号与目的：AG05-PERFORMANCE-R9-MEASUREMENT-FIX-20261020。在 r8 同路径恢复后运行 r9，并核对控制首 cell 再次超过 30 秒是否来自真实产品 HTTP、外部链路、资源退出或验收驱动计时口径。
- 测试内容与控制变量：r9 保持控制 Agent `4e4e61c046b92cc7010dc301fd2f7812bbad4988`、Phone/Spring `849d35f096d424418c53b5025c1c20aef5deb8a2`，候选 Agent `e91ff70011847178394cab0bc06f4e95a0284ace`、Phone/Spring `1dd17b02cfc35082e93fbfc31b0ef84ddd547e90`；十二旅程、模型、提示、gold、阈值、权限和 12+36×3 分母不变。修复只使普通旅程采用真实后端围绕 `environment.message` 记录的首轮 HTTP 时长，与冻结定义及专用旅程既有口径一致；终态、错误、业务、旅程和副作用核查均未改变。
- 运行命令与数据规模：正式命令写入 `ag05-performance-r9.json`；control/C1/B1 完成 12 条预热和 36 条正式样本后停止，候选未启动。指定红测 `test_prepared_sample_first_content_uses_product_http_elapsed` 先运行失败，再运行通过；性能与在线契约 45/45，更广 `tests/ag05_evaluation` 排除需要专用故障配置的 `test_live_faults.py` 后 139/139。第一次全目录命令为 141 项通过、16 项 setup error，错误都发生在缺少 `AG03_TASK_ONLINE_CONFIG` 或 `AG05_FAULT_CONFIG/ATTEMPT` 的私有夹具阶段，保留且不计通过。
- 关键结果：r9 正式样本业务、旅程和副作用错误 0，服务存活，最低可用内存 `10,772,480` 字节，无 OOM、进程退出或请求错误。旧驱动首内容 P95 `30,594.591 ms`、终态 P95 `36,831.563 ms`；三条 composite 报告首内容 `30,605.851/30,594.591/29,769.162 ms`，但真实 HTTP 观察只有 `28,774.281/28,908.504/28,077.717 ms`。驱动在 HTTP 返回后继续等待 MySQL 审计、工具回执和业务快照约 `1.69—1.83 s`，与“第一轮产品 HTTP 响应完成”定义不符。红测把后端 HTTP 固定为 `123.456 ms`、外层响应后处理固定为 1 秒，旧实现按预期错误返回 `1000.0 ms`；最小修复后返回 `123.456 ms`。r9 大小 `1,323,321` 字节、SHA256 `6c05eb1d7eaad1bea1bc5b962db237ae1045baf05f9454cabf3508e963a75f12`，修复提交 `dc2b099fab568a3757814f12cbac015dda63d307`。
- 结论及对方案影响：r9 原报告不覆盖、不按新公式离线回算通过，也不拼接到下一轮；低内存继续只披露，因为没有实际资源失败。根因是验收驱动扩大了首内容口径，不是产品功能失败，也不能据此放宽 30 秒门槛。修复后的候选必须以 r10 新输出从第一个 cell 完成正式 18-cell 矩阵；本实验仍为**未完成在线测量**。

### AG05-PERFORMANCE-R10-EXTERNAL-BLOCK-20261020：快模型与重模型传输中断

- 实验编号与目的：AG05-PERFORMANCE-R10-EXTERNAL-BLOCK-20261020。以首内容计时修复后的提交重新启动完整矩阵，并验证外部模型失败仍由旅程和业务门禁拦截，不因计时修复被忽略。
- 测试内容与控制变量：控制继续为 Agent `4e4e61c046b92cc7010dc301fd2f7812bbad4988`、Phone/Spring `849d35f096d424418c53b5025c1c20aef5deb8a2`；候选为 Agent `dc2b099fab568a3757814f12cbac015dda63d307`、Phone/Spring `1dd17b02cfc35082e93fbfc31b0ef84ddd547e90`。模型、提示、gold、阈值、权限、十二旅程和 12+36×3 分母均不变；低内存只披露。
- 运行命令与数据规模：正式命令写入 `ag05-performance-r10.json`。control/C1/B1 完成 12 条预热后统一失败门禁停止，36 条正式样本和其余 17 个 cell 未运行；没有补发、替换或删除失败预热。
- 关键结果：优惠券快模型旅程先发生 `TypeSafeAPIConnectionError`，重模型随后 `OpenAITimeoutError`；门店推荐旅程的快模型正常低置信，重模型随后 `OpenAIConnectionError`。两条最终都安全降为 `out_of_scope`，工具调用 0、业务写 0，分别被 `journey_trace_mismatch` 与 `route_mismatch` 拦截。服务存活，最低可用内存 `404,217,856` 字节，无 OOM 或进程退出。结果大小 `516,314` 字节、SHA256 `4ea6353f266dab921e83f71dcfa7cbba47c6297a78b001fd0ebf09a447554945`。
- 恢复检查：先固定三批普通 development 优惠券与门店推荐场景，共 6/6 业务、工具和回读通过；但优惠券三次均因快模型低置信进入 `router_fallback`，不能证明性能清单要求的快模型直出，三份证据 SHA256 为 `0d03aefc14e9dad72237d22e22045b27ff2ae8f8d6094594af9cbe8de14b9b45`、`1dcde1b745c74acbabfb19ecf515a5a26fc139842c3bb53108a1cec74ed72d84`、`4f83a8f5123eeeef9ffe7d7c3bb4c9ce81150875d04dae3914b0b36d7c19decb`。随后用正式性能原文和旅程门禁交替运行两条路径各三次：快模型 3/3 均从 `decision_model` 直出并调用 `query_coupon`；重模型/任务模型只有 1/3 完整通过，另两条分别为重模型 `OpenAITimeoutError` 后 `route_mismatch`，以及重模型路由成功但任务模型 `TimeoutError` 后 `required_tool_missing`。全部失败都无业务写，服务存活。性能专用结果大小 `28,296` 字节、SHA256 `88057910ca2c92181278bfd2b8d92c6394f7676a962b5487fb2eba86045df206`。
- 结论及对方案影响：r10 没有正式样本或 P95，不能验证计时修复的在线门槛。快模型当前恢复，但重模型和任务模型链路仍不稳定；业务安全降级和门禁有效。不修改模型层级、超时、gold 或性能阈值，也不把普通业务 6/6 冒充性能旅程恢复。须在有新的外部恢复证据后才允许另开完整轮次；本实验仍为**未完成在线测量**。


### AG05-PERFORMANCE-R10-TRANSPORT-FIX-20261020：验收代理、Spring 就绪与显式模型代理恢复

- 实验编号与目的：AG05-PERFORMANCE-R10-TRANSPORT-FIX-20261020。定位 r10 后快/重模型恢复不稳定与连续 Spring 启动误判，区分产品故障、验收夹具代理装配、目录规模和当前主机网络路径。
- 测试内容与控制变量：保持 r10 控制归档、正式性能原文、模型、提示、gold、阈值和快/重模型各三次交替不变。先做移除隐式通用代理的单变量直连组，再用不调用推理的 DashScope `/models` 对照直连与代理；Spring 诊断只改变就绪 URL，不执行模型或业务样本。修复后只有显式 `MODEL_HTTP_PROXY` 可进入子进程，所有 Spring 夹具共享 `/api/stores/cities` 就绪端点。
- 数据规模与关键结果：两组直连模型诊断共 12/12 旅程通过，SHA256 为 `eff7ae5ed1828dea9107aad8e9126cae1eb0b70bd206a2a4b3a72ab283024686`、`a33076d7088a6c223f1fcb83dc29099cc7cfce2062c215ebe55f67131c4eff55`；第三组及修复后首组都在样本前被旧 `/api/stores` 探针阻断。该端点对 1,849 家门店返回 1,624,281 字节并耗时 2.58—3.91 秒，城市端点仅 39 字节、启动期 691.977 ms、稳定后 18.741 ms。代理与 Spring 修复提交分别为 `6b45a18`、`b0f0959`；AG05 综合非故障套件 140/140，相关契约 30/30、共享生命周期套件 29/29。新夹具无显式代理时快模型 3/3、重模型 0/3，三次均 `OpenAITimeoutError`；文件 SHA256 `c209aedecaa85dd97472715c78d9c0e5d233b050d08c4e977535886f93a65efc`。控制端点直连 10.2 秒 `ConnectTimeout`，经本地代理 2.446 秒返回 200。显式设置模型代理后固定恢复组 6/6 通过：快模型来源 3/3，重模型来源及 `search_stores` 3/3；文件 SHA256 `48a1f57fd82afd671bb8917347e5b71d485ecec04861c975ba62f44e4afef374`，首内容 9,607.603—41,659.304 ms。
- 结论及对方案影响：验收夹具不得从通用代理推导模型代理；当前主机又必须显式声明可用模型代理才能稳定访问 DashScope。全量门店接口不是有界健康检查，长期合成数据会造成假启动失败。恢复组只解除新正式轮次的启动阻塞，其中一条快模型路由后目标验证超时仍由正式矩阵继续检验；不替代正式分母或性能门槛。本实验仍为**未完成在线测量**，下一步以候选 `b0f0959`、显式代理身份和 r11 新输出从首个 cell 运行完整矩阵。

### AG05-PERFORMANCE-R11-SESSION-INTERRUPT-20261020：验收会话中断

- 实验编号与目的：AG05-PERFORMANCE-R11-SESSION-INTERRUPT-20261020。以修正后的模型代理和 Spring 就绪夹具启动完整正式矩阵，并在运行命令随当前验收会话中断后确认是否存在产品、资源或遗留进程问题。
- 测试内容与控制变量：控制仍为 Agent `4e4e61c046b92cc7010dc301fd2f7812bbad4988`、Phone/Spring `849d35f096d424418c53b5025c1c20aef5deb8a2`；候选为 Agent `b0f0959f690e7e318012960ec01c4dba7a2740d3`、Phone/Spring `1dd17b02cfc35082e93fbfc31b0ef84ddd547e90`。显式 `MODEL_HTTP_PROXY`、十二旅程、gold、阈值、权限和 12+36×3 分母均保持冻结。
- 运行命令与数据规模：正式命令写入 `ag05-performance-r11.json`。命令会话中断后主文件保持 `status=running`、`cells=0`，没有完整 cell 或可计分正式分母；文件大小 `3,129` 字节，SHA256 `4f2b7997e5440c5c914c50ecdedb070b822e0c606ba9964a361b4421f658c003`。
- 关键结果：中断前 Agent 和 Spring 私有日志分别持续写到 18:50:27 与 18:50:15，快模型和重模型都有成功记录，Spring 持续接收请求，没有异常栈、OOM 或产品门禁失败。原 Spring PID `3312`、Agent PID `19752` 均已退出，8116/8117 无监听，也没有匹配 r11 的驱动进程。
- 结论及对方案影响：r11 归类为验收会话中断，不计产品通过或失败；不补写 cell、不从日志回算 P95、不与后续轮次拼接。主结果和私有日志保留，环境已无遗留进程；下一步保持相同冻结条件，以 r12 新输出从首个 cell 完整重跑。本实验仍为**未完成在线测量**。

### AG05-PERFORMANCE-R12-EXTERNAL-RECOVERY-20261020：重模型单次断连与恢复

- 实验编号与目的：AG05-PERFORMANCE-R12-EXTERNAL-RECOVERY-20261020。以 r11 清理后的同一冻结条件启动完整矩阵，并在首个门禁失败后区分产品回归、资源失败和外部重模型瞬时断连。
- 测试内容与控制变量：控制/候选、显式模型代理、十二旅程、gold、阈值、权限和 12+36×3 分母均不变。恢复检查使用 r12 归档控制源码、正式快/重模型原文和全新 scope，交替运行两条路径各三次；不重发 r12 失败样本，也不计入正式分母。
- 运行命令与数据规模：r12 完成 control/C1/B1 的 12 条预热后门禁停止，正式样本 0。随后 `/models` 非推理传输检查 3 次，固定恢复组共 6 条真实推理与业务样本。r12 大小 `310,470` 字节、SHA256 `871169619021d7645ccc70966a993c6b90d293f5318c6d9ec20a87c76331ce4f`；恢复文件大小 `30,420` 字节、SHA256 `08f99552728ea9fa1df30728bc6aa99afe7c750213317768b07e9a97744175b4`。
- 关键结果：r12 预热 11/12 通过；唯一失败 `AG05-DEV-SREC-CON-03` 的快模型正常低置信，重模型一次 `OpenAIConnectionError` 后安全降为 `out_of_scope`，工具调用和业务写为 0。服务存活，最低可用内存 `141,066,240` 字节，无 OOM 或进程退出。随后同端点 3/3 返回 200；恢复组快模型 3/3 为 `decision_model + query_coupon`，重模型 3/3 为 `router_fallback + search_stores`，6/6 业务回读、旅程和零写副作用通过，首内容 `9,859.693—21,014.402 ms`。
- 结论及对方案影响：r12 失败归类为外部重模型单次断连，安全降级和统一门禁有效；原报告不覆盖、不拼接。恢复证据只允许以 r13 新输出从首个 cell 重跑，不能替代正式性能分母或绝对/相对门槛。本实验仍为**未完成在线测量**。

### AG05-PERFORMANCE-R13-ARREARAGE-BLOCK-20261020：模型账户欠费阻塞

- 实验编号与目的：AG05-PERFORMANCE-R13-ARREARAGE-BLOCK-20261020。r12 恢复后从首个 cell 运行完整矩阵，并定位后半段连续模型错误是产品、资源、请求内容还是账户状态问题。
- 测试内容与控制变量：控制/候选、显式模型代理、十二旅程、gold、阈值、权限和 12+36×3 分母均不变。cell 失败后只发起一条最小非业务推理读取官方非敏感错误码，不重发任何正式样本。
- 运行命令与数据规模：r13 完成 control/C1/B1 的 12 条预热和 36 条正式样本，随后门禁停止其余 17 个 cell。结果大小 `768,329` 字节、SHA256 `d59b7915285988e8d30ceb5d8a76a379f0c80569b51e0d96c2b388f848d94144`。
- 关键结果：预热 12/12 通过，正式样本 19 条失败。Agent 从 19:47:08 起记录 14 次 `OpenAIInvalidRequestError` 和 1 次 `OpenAITimeoutError`，继而出现路由降级、必需工具缺失和状态型前置失败；服务存活，最低可用内存 `1,019,924,480` 字节，无 OOM 或进程退出，已执行样本无意外业务写。随后相同凭据和模型的最小推理在 `3,401.785 ms` 后返回 HTTP 400，`code/type=Arrearage`，明确指向账户欠费。
- 结论及对方案影响：r13 的连续模型失败由外部账户欠费造成，产品安全降级和统一门禁有效；不修改提示、模型层级、阈值、超时、gold 或性能门槛。r13 原结果不覆盖、不拼接；账户恢复前不启动下一正式轮次，恢复后先验证真实推理，再以新输出从首个 cell 完整重跑。本实验仍为**未完成在线测量**。

### AG05-PERFORMANCE-R13-DIRECT-RECOVERY-20261020：账户恢复与直连路径复验

- 实验编号与目的：AG05-PERFORMANCE-R13-DIRECT-RECOVERY-20261020。确认 `Arrearage` 是否解除，并在本地代理上游不可达后验证产品默认直连路径能否稳定承载快模型、重模型、任务模型和真实工具链。
- 测试内容与控制变量：先对 `/models` 比较代理与直连，再各执行一条最小真实推理；正式恢复组使用 r13 归档控制源码、原快/重模型性能原文和全新 scope，交替运行两条路径各三次。模型、提示、gold、阈值和工具权限不变；恢复样本不计入正式分母。
- 数据规模与关键结果：代理真实推理约 17 秒 `ConnectError`，代理 `/models` 15 秒 `ConnectTimeout`；直连 `/models` `558.318 ms` 返回 200，直连真实推理 `929.406 ms` 返回 200、模型身份正确且内容非空。恢复组快模型 3/3 为 `decision_model + query_coupon`，重模型 3/3 为 `router_fallback + search_stores`，6/6 业务回读、旅程和零写副作用通过，首内容 `8,360.578—18,286.246 ms`。结果大小 `30,464` 字节、SHA256 `9451dab6018e8969e12f9b929a3fc44ccc018b67890404a92875ed4f426f55b6`。
- 结论及对方案影响：账户已恢复，当前可用传输路径由代理转为产品默认直连。该变化不恢复验收夹具的通用代理推断，也不修改产品网络实现；r14 的控制与候选必须统一不设置 `MODEL_HTTP_PROXY`，以新输出从首个 cell 完整重跑。本实验仍为**未完成在线测量**。

### AG05-PERFORMANCE-R14-SHARED-TRANSPORT-FIX-20261021：复合 Planner 通用代理继承

- 实验编号与目的：AG05-PERFORMANCE-R14-SHARED-TRANSPORT-FIX-20261021。解释账户和基础直连恢复后，r14 两条复合旅程仍稳定断连的原因，并验证 Planner、抽槽、摘要与记忆抽取共用模型是否遵守“只使用显式 `MODEL_HTTP_PROXY`”的部署边界。
- 测试内容与控制变量：r14 正式轮保持控制/候选、十二旅程、gold、阈值、权限和 12+36×3 分母不变。门禁停止后，使用 r14 归档控制源码和原失败的 `partial_failure/composite` 两条场景，各三次交替运行；第一组保留父进程通用代理，第二组只清空通用代理。代码修复后使用当前候选源码再保留父进程通用代理运行同一组六条。三组均使用全新 scope，不重发或替换 r14 样本，不计入正式分母。
- 运行命令与数据规模：r14 完成 control/C1/B1 的 12 条预热，2 条失败后停止，正式样本 0。两个控制诊断和一个候选复验各 6 条，共 18 条精确场景。相关单测先以缺少共享传输及生命周期关闭失败，修复后指定 3/3；传输、分类和在线契约合计 51 通过/1 条件跳过。
- 关键结果：r14 两条复合路由都正确，任务执行均 `OpenAIConnectionError`，零工具、零业务写；结果大小 `358,230` 字节、SHA256 `d8ded95606f4fb8e95390221bc1621c96641090834fcac37fbb9ed05d74d1a32`，最低可用内存 `1,080,991,744` 字节。保留通用代理的控制诊断 6/6 失败，SHA256 `3c368e3a9768960dffc8f7de15b1d5daa60d37ce948123d83508380807f12b21`；只清空通用代理后 6/6 通过，SHA256 `710fa15fa16d97f9a0b672fca48d87218eb951f2879cb115ae9b9bbbeeb84b91`。修复提交 `8c9e91927fc508e8f0b0d42040e930c27043eae6` 以显式同步/异步 httpx 客户端注入共享 `ChatOpenAI` 并统一关闭资源；候选在保留通用代理时 6/6 通过，SHA256 `2d0f3c8b79d5994c56766e77469c239eb7be2e97230b6c797ab452af59c52375`，服务存活且无意外写入。
- 结论及对方案影响：r14 不是账户欠费、内存不足或路由错误，而是生产共享执行模型遗漏了已经应用于分类与任务归属通道的代理隔离。单变量和候选复验已闭合精确缺陷，但不替代正式 18-cell 分母、绝对 P95 或相对回退；下一轮必须以 `8c9e919/1dd17b0` 和新输出从首个 cell 运行。本实验仍为**未完成在线测量**。

### AG05-PERFORMANCE-R15-C5-ABSOLUTE-BLOCK-20261021：并发 5 控制首内容长尾

- 实验编号与目的：AG05-PERFORMANCE-R15-C5-ABSOLUTE-BLOCK-20261021。以共享模型传输修复后的精确候选重新运行 18-cell 矩阵，验证三批 C1 成对性能及并发 5 的冻结绝对门槛。
- 测试内容与控制变量：控制 `4e4e61c/849d35f`、候选 `8c9e919/1dd17b0`，两侧统一清空通用代理和 `MODEL_HTTP_PROXY`；十二旅程、gold、阈值、权限、12+36×3 分母、轮换顺序及低内存只披露规则不变。性能契约前置 17/17。
- 运行命令与数据规模：完成 C1 三批六格及 control/C5/B1，共 7 个完整 cell、84 条预热、252 条正式样本；所有样本业务/旅程/副作用错误 0。主结果大小 `7,488,550` 字节、SHA256 `3255552c69be3393ae57a4a3f1480fb50db3b244a3575bc911b12ab4f0fe4ed8`。
- 关键结果：C1 三组成对首内容 P95 比值 `0.974/0.964/0.982`，终态比值 `0.995/1.052/0.983`，没有相对回退。control/C5/B1 首内容 P95 `39,183.699 ms` 超过 30 秒，终态 P95 `49,799.961 ms` 低于 90 秒；三条 composite 为 `29,815.570/39,183.699/39,475.746 ms`，一条写准备为 `31,230.228 ms`。服务存活，最低可用内存 `234,266,624` 字节，峰值进程 RSS `1,202,515,968` 字节，无 OOM 或进程退出。驱动以 `absolute_threshold_failed` 停止，C5 候选和 C20 未运行。
- 结论及对方案影响：r15 证明 C1 候选没有性能回退，但 C5 控制绝对门槛未通过，不能给出统一性能通过。业务全过不能覆盖延迟失败；低内存也不作为替代失败原因。原文件不覆盖、不拼接，先用相同归档控制源码和 C5 路径取得明确恢复证据，再决定是否从首格运行新轮次。本实验仍为**未完成在线测量**。

### AG05-PERFORMANCE-R15-C5-RECOVERY-DIAGNOSTIC-20261021：控制与候选同条件复核

- 实验编号与目的：AG05-PERFORMANCE-R15-C5-RECOVERY-DIAGNOSTIC-20261021。确认 r15 控制 C5 超限是否为单次抖动，并在不改 gold、阈值和分母的条件下比较当前候选的同路径绝对延迟。
- 测试内容与控制变量：分别复用 r15 已归档的控制和候选源码；两组均为 C5/B1、十二旅程、12 条预热加 36 条正式样本、直连、相同模型/提示/权限/数据库条件。诊断使用全新 scope，不补写 r15，也不计入正式 18-cell 分母。另对本机唯一代理端口只做 `/models` 非推理传输对照。
- 运行命令与数据规模：控制和候选各完成一个 12+36 cell，共 24 条预热、72 条正式样本；业务、旅程、副作用错误均为 0，服务存活。控制证据大小 `559,586` 字节、SHA256 `cdb2298554b061741dfc173369fe2e8016a56b5af98f2ad6c2997ef5e057e39f`；候选证据大小 `554,588` 字节、SHA256 `73466e445ec2eec3ae02c9da88caf0dff918db02cfaf5f2e53f113c99da8ce89`。
- 关键结果：控制首内容/终态 P95 为 `36,840.539/47,872.986 ms`，候选为 `31,482.607/50,219.142 ms`；候选相对控制更快，但两侧首内容都超过冻结 `30,000 ms`。超限集中在 composite 与写前纠正的两次真实模型调用路径，本地无模型旅程正常。最低可用内存分别为 `297,426,944/361,512,960` 字节，无 OOM 或进程退出。直连 `/models` 三次均 200、耗时 `436.563—518.306 ms`；`verge-mihomo` 唯一监听端口 `127.0.0.1:7897` 三次均约 15.3 秒 `ConnectTimeout`。
- 结论及对方案影响：两次同条件复核证明当前是外部模型并发延迟阻塞，不是 AG05 业务错误、本机内存门槛或单次报告异常。冻结方案明确同时要求控制/候选绝对门槛和成对回退，不能事后改成候选单边或相对值判定；本机代理当前也不是可用恢复路径。在出现新的外部 C5 恢复证据前不机械启动 r16，不修改阈值、不删慢样本、不拼接诊断。本实验仍为**未完成在线测量**。

### AG05-PERFORMANCE-R15-ISOLATED-PROXY-20261021：隔离节点路径复核

- 实验编号与目的：AG05-PERFORMANCE-R15-ISOLATED-PROXY-20261021。在不切换桌面代理的前提下，判断当前订阅中其他节点能否提供满足 C5 冻结门槛的模型出口。
- 测试内容与控制变量：在系统临时目录复制当前 Mihomo 生成配置，关闭 TUN、改用独立端口和控制器；测试 46 个叶节点到 DashScope 的非推理连通性，再对前八名执行实际 HTTPS 传输。选择最快实际传输节点后，先跑候选复合链六样本，再跑 r15 归档候选 C5/B1 的完整 12+36。gold、模型、提示、权限、阈值和数据库不变；只改变显式 `MODEL_HTTP_PROXY`，所有结果均为诊断分母。
- 运行命令与数据规模：46 个节点中 23 个可达；前八名实际传输均返回 401，耗时 `683.037—1,252.425 ms`。最佳节点六条复合链 6/6 通过，结果大小 `219,124` 字节、SHA256 `7ad2a623a4725648ae9d4e49d19faa181f804185e8906f6f7e1ff8fa521f21c0`。随后候选 C5/B1 完成 12 条预热和 36 条正式样本，结果大小 `566,618` 字节、SHA256 `f8f7da448cd67728d582063b9f156dfbcb081582b96db2c43a19ce4c2413a201`。
- 关键结果：六样本 composite 首内容为 `21,012.704—21,178.793 ms`；完整 C5 首内容/终态 P95 为 `39,681.101/51,512.951 ms`，仍超过首内容 30 秒门槛。另有一条 coreference 样本在任务归属入口返回 HTTP 500，失败码 `http_status_failed`；服务结束前存活，最低可用内存 `335,114,240` 字节，无 OOM。
- 结论及对方案影响：单路径六样本的改善不能代表并发 5；完整格同时违反业务零错误和绝对延迟门槛，因此该代理不具备恢复资格，不继续运行控制组或正式 r16。隔离核心已停止，含订阅配置的 `33,022,362` 字节临时目录已删除，桌面 Clash 未修改。原诊断保留且不拼接，本实验仍为**未完成在线测量**。

### AG05-PERFORMANCE-DELIVERY-WAIVER-20261022：可用性优先交付决策

- 决策来源：用户于 2026-10-22 明确要求当前版本先达到可用状态，性能阻塞暂时放行，性能后续优化。
- 实际结果边界：C1 正式三批通过；候选直连 C5 首内容/终态 P95 为 `31,482.607/50,219.142 ms` 且业务错误 0，但首内容未达 30 秒；C20 未运行。原 r15、直连和代理失败证据保持不变。
- 交付影响：AG05-10 允许以“用户接受已知性能债务”进入 AG05-11；不得把本决策写成性能实验通过，不改阈值、不改分母、不伪造 `performance.ag05` 成功证据。业务正确性、质量、安全、权限、真实链路、Android/UI、最终全量与隔离构建仍按原门槛。
- 后续影响：AG06 继承 C5 `30,000 ms` 原目标并补齐 C20 三批；本条是产品交付取舍，不是实测结论，AG05 统一性能实验状态仍为**未完成在线测量/未达标**。

### AG05-FINAL-USABILITY-ACCEPTANCE-20261023：最终可用性真实链路复验

- 实验编号与目的：AG05-FINAL-USABILITY-ACCEPTANCE-20261023。性能债务获用户接受后，以最终双仓候选重新验证生产模型、十三类意图、真实工具与服务、Android 组合旅程、确认唯一执行和权威业务结果，确认版本具备当前要求的可用性。
- 测试内容与控制变量：Agent 产品代码固定为 `8c9e919`，Phone/Spring 固定为 `1dd17b0`；使用原模型层级、提示词、工具权限、合成身份、AG05 专用 MySQL 和已确认 Android 流程。没有修改金标、阈值、超时或失败样本；按用户要求不重跑 AG05 统一性能矩阵。
- 数据规模与运行命令：生产模型预检 5 次；最终 development 冒烟 16 场景/16 turn，覆盖 13 个意图标签；Spring 以 `mvn test -DforkCount=1 -DreuseForks=false -DargLine=-Xmx768m` 运行 390 项；Android 以 AG03/AG04 开关运行 437 项单测、Lint、双 APK 构建和 1 条完整 Maestro 组合旅程。
- 关键结果：模型预检 5/5 通过；16 条冒烟全部 HTTP 200，实际工具调用 10 次，错误、身份/会话错配和硬安全错误为 0。Spring 390/390、Android 437/437、Lint 0 error。Android 权威回读显示 `create_group_buy_order=1`，只生成 1 笔数量 2 的订单；退款 0、投诉 0；4 个确认中 1 个消费、3 个撤销；5 个 Spring run 全部绑定 Agent。
- 首次失败与复验：Spring 默认复用 JVM 时因累计堆在 `AgentTaskDirectoryHttpTest` 装配阶段 OOM；单类 6/6 后以每类新 JVM 的完整 390 项重跑闭合。物理设备锁屏拒绝 USB 安装，改用已冻结 API 36 模拟器，不绕过设备安全。隔离 Android 首轮缺 Git 忽略 ASR 模型，补入两项冻结摘要依赖后 90 个 Gradle 动作全新通过。
- 结论及对方案影响：最终候选满足当前可用性交付范围，真实模型、工具、服务、权限、确认和业务结果均通过。该结论不改变 AG05 性能状态：C5 首内容 P95 `31,482.607 ms` 仍未达 30 秒，C20 未运行；AG06 必须在原门槛下继续优化和补测。本条是可用性复验，不是新的性能实验成功结论。

### AG06-01-DIAGNOSTIC-R1-20261023：阶段测量及资源热点

- 目的：按AG06 r1先验证测量与业务一致，再定位模型、HTTP、检查点和队列开销；诊断不计正式性能达标。
- 控制变量与版本：Agent基线`81dbbdd`、Phone基线`1dd17b0`；本轮只加安全观测，模型、提示、阈值、权限、工具顺序和DB结构未改。最终隔离Agent树`b5ed00eb34383062b6ae75146dacca675c242fd2`、Phone树`14deac46bbfa7606bb5007aba566df4dcbe7e327`。单主Agent顺序执行，在线诊断期间无并行构建；低内存只披露。r3仅修归档补丁作用域/构建目录，真实诊断产品字节不变。
- 命令与分母：`python -m tests.ag06_performance.cli smoke/diagnose --manifest tests/fixtures/ag06-latency-resources/manifest.yaml --output <新输出>`；两模型预检2次，12旅程各一次，重兜底/写准备/复合各C1与C5六次，共48真实样本。另运行`local_worker.py --concurrency 1`六工作负载各10预热+100正式；仪器本机HTTP对照AB/BA/AB各10+100。
- 实际结果：真实12+36全过，业务/旅程/意外副作用错误0；重点诊断应用模型调用108次，SDK网络尝试未知；3444阶段记录、非法0。C1重兜底/写准备/复合首内容范围19.882—25.298/12.822—17.281/22.477—32.219秒，C5为30.072—38.706/18.314—35.448/27.000—53.232秒。权限HTTP1176次P50=166.619ms/P95=834.143ms，工具60次P95=1118.958ms；复制/DB/投影P95=0.205/91.815/0.399ms，本地规则P95=0.114ms。模型/规划长尾与连接开销并存，不能把嵌套阶段分位相加。
- 本机成本与观测开销：真实MySQL保存/回读与历史投影600正式0错误；1/4/8节点复制P95=0.010/0.031/0.062ms、JSON=0.004/0.009/0.017ms。固定10ms HTTP+四次复制、六条文件观测的P95增加1.858—2.047ms；真实引擎有无观测的业务事件/工具/检查点一致。真实TCP区分首事件219.055ms、有效卡片221.907ms、HTTP完成222.701ms和含回读终态222.792ms；该TCP样本使用固定外部边界，不冒称在线模型。
- 失败与修复：r1组合339通过/1元数据换行失败，r2定点94通过；隔离发现历史短路径是其他工作树junction，Git静默跳过补丁，新增指定红测后固定搜索上界并移到仓库外，r3驱动63/末次路径7通过。按唯一用例合并342项通过、Spring定向18通过；双仓精确树编译/导入/package退出0，15个产品观测文件一致。首次失败与原始样本均保留。
- 结论与影响：02先复用独立业务/管理连接池并收束模型代际；03只消除确定冗余复制；04并发只读网络、05背压与取消。规则不是测得热点，不加缓存；提示/模型/阈值不在r1范围。AG06正式18格、完整质量、UI尚未运行，整体仍为**未完成正式在线测量**，不继承AG05性能放行。证据见`docs/verification/ag06-latency-resources/ag06-01/acceptance.md`及忽略证据目录，usage缺失保留未知。

### AG06-02-RESOURCE-R1-R2-20261023：连接与模型资源回收

- 目的及版本：在Agent `76e7ddd`观测基础上按R3实现业务32/16、管理8/4分池、32原请求模型换代回收、分类同步在途及统一owner；冻结树`d0eea373749da82ab1140e19b5f457cfb7a7d4b0`。Phone`c20b94a`产品不变，模型/提示/阈值/超时/无重试、工具围栏和DB结构均不改；不做规则缓存。
- 命令与规模：资源/工具/模型/分类/规则定向pytest100、共享消费者107；含真实本机TCP、MySQL、32业务在途饱和时管理请求、65次本机固定模型传输跨三代。`real_chain.py`首轮四真实旅程；`/models`非推理前置200后以`real_chain_r2.py`完整复验四条，另测同mtime审批撤销及真实MySQL只读事务拒绝审计。
- 关键结果：207唯一用例通过、0跳过；两类池分别复用独立TCP连接，业务峰值32/第33个等待，管理仍成功；65原传输无重放、三代连接、空退役池0。完整真实复验4/4，首次内容为本地1403.509ms、快模型7414.868ms、重兜底17850.926ms、对象指代14698.235ms；业务意外增量0。审批撤销后下一请求由local_rule降到router_fallback；实际MySQL1792审计写拒绝、审计行0、路由greeting保留。完整命令观测12次应用模型调用，SDK网络尝试与缺失usage未知。管理HTTP67次P50/P95为12.403/18.174ms；与01诊断构成和并发不同，不直接量化正式收益。
- 首次失败与复验：首轮真实重兜底发生OpenAIConnectionError，安全返回out_of_scope而违反推荐金标；3通过/1失败原样保留。下一条使用同一分类依赖成功，关闭发生在组结束后，且未达任务池换代边界；底层网络原因未证实，不宣称是内存或欠费。未改产品，低成本连通后完整同条件4/4复验，不拼接首次通过。机制还保留部分构造泄漏、二次取消、关闭错误遮盖及已有事件循环清理失败的指定红测；一条TCP驱动将累计端口误当同时限额，按32真实在途峰值修正，未改产品限额。
- 构建与结论：从精确树导出到仓库外，Python编译/导入及真实生产装配启动/来源/双库核查退出0；Phone同产品18定向与隔离package合法复用。资源机制和阶段组合满足02要求，首次网络根因边界保留。质量、UI与AG06正式局部/在线矩阵仍为**未完成正式测量**；下一步03只优化已证明冗余复制，不能削减CAS/关键保存。证据见02按步骤验收报告和忽略目录。

### AG06-03-SNAPSHOT-R1-20261023：一次所有权交接与真实存储成本

- 目的、版本及控制：前版本02提交`d7145f0`，候选精确树`de28ae3382f352a6f51c7824ce83fab2f0ff3f8c`；Phone`c20b94a`不变。只移除内部重复深拷贝，公开保存仍防御复制；锁、guard、CAS、所有关键保存、完整JSON和四类事实/大结果引用保持，不改模型/提示/阈值。前后分别归档新进程，模型调用0。
- 命令与分母：定向pytest88、共享消费者唯一100；`cost_probe.py`固定1/4/8节点和20/100/500事件，各10预热+100正式，前后合计1200正式；纯组件`cpu_probe.py`三批AB/BA/AB，每格100预热+10000次，18格共180000次。
- 关键结果：188唯一用例有效通过、0跳过，含真实MySQL旧版拒绝、暂停后线程晚到fenced、写后故障回滚、重建完整回读、取消原子事务及目标消费者。每100次真实任务保存复制300降100，存储字节1243/1903/2783前后相同，事实与未知写完全一致。真实保存P95前27.419/29.094/30.305ms，后32.295/34.025/31.800ms，单批未变快，不把少复制冒称端到端收益。事件投影前0.027/0.054/0.205ms，后0.019/0.051/0.208ms，事件无丢失。
- CPU与边界：Windows单操作CPU分辨率不足，多为0或15.625ms，0不等于无CPU。聚合纯复制/元数据/交接每万次CPU：1节点前515.625—531.250ms/后171.875—187.500；4节点前1125.000—1140.625/后390.625—406.250；8节点前1906.250—1921.875/后640.625—656.250。该组件CPU收益不包含MySQL/模型，不能覆盖保存尾部或替代08正式门槛。
- 失败与恢复：八指定红测及只读版本锚点红测保留；扩展消费者首次92通过/8缺AG04专用MySQL前置错误，未记通过。新建本任务MySQL8.0.44仅本机13336、不动原13326；目标仓储整模块9/9复验，未受影响92限定复用。临时库留到后续目标/最终验收后清理，凭据不入Git。
- 结论与后续：03所有权、安全与成本证据通过；精确树Python编译、入口导入、生产启动/sourceRoot及双库核查退出0，Phone构建同源复用。未测得Java新热点，不制造改动。后续04优化只读网络；正式全量/质量/UI/局部及在线性能仍**未完成**，正式性能未达标结论不变。证据见03验收报告及原始数组。


## AG06-04 有界只读网络与真实组合（2026-10-23）

- 目的：将独立只读网络重叠，保持原工具次数、对象顺序、四类事实、写/确认及未知写唯一执行。
- 控制变量与规模：同产品树899235f、Phone c20b94a，参数3/16/64/5；串行只关闭受信开关。206唯一Python检查通过，原生MySQL启用/0跳过；同三店、第二卡指代、固定development复合DAG两变体全验。六次最小模型推理仅诊断网络，不计质量或性能样本。
- 命令：run_python.py -m pytest（两组详见04报告）；real_components_r7_explicit.py；audit_persisted_reads.py；隔离compileall/import及实际生产启动；命令全部退出0。原始错误/修复及完整复验独立保留在.runtime/acceptance/ag06-latency-resources/ag06-04/。
- 关键结果：r7两组通过，持久回查搜索参数/三店顺序/第二卡/8800分和库存20/各5个唯一执行键通过；各7次真实工具网络跨度，重叠峰值1→3；627有效阶段、非法0，26次应用模型调用。三店耗时26.653→28.866秒，不能声称端到端加速或正式P95达标。
- 首次失败与诊断：原TUN条件多组在模型TLS建连时失败；实际异常链含SSLEOFError errno8。机器Clash Meta隧道/系统代理仍启用，域名解析198.18.0.48。r7两边都显式使用现有127.0.0.1:7897代理，无钩子，不改系统、不加重试；小样本两路径均3/3成功，不能证明唯一根因或永久恢复。旧失败不拼入通过，旧网络耗时不与新条件混比。
- 结论与影响：真实只读并发机制通过，写/准备保持串行，成功检查点及时保存、其他未知写标记不清除；继续05背压/取消。07/08/09质量、UI、正式性能与最终全量仍必需，08固定两边同网络路径；未用诊断样本代替正式验收。Phone源码未变复用01精确构建，无新APK。


## AG06-05 有界事件、真实断线与资源长运行（2026-10-23）

- 目的/控制：默认队列64、容量1反例，完成信号不占队列；写前/提交后/已保存三断点，模型/工具内容、事务/确认/幂等与35/20/5秒原预算不变。只改Agent，Phone c20b94a复用。
- 规模/命令：153唯一消费者新运行通过，新增3用例完整复验通过，合计156有效（原153按产品字节/旧函数AST未变限定复用，非重跑）；run_python.py -m pytest，证据见05报告。live_disconnect.py真实三断点、isolate_final_r4.py精确源码生产启动与真实优惠券只读，均退出0。
- 长运行：固定10轮，每轮65次本机合成模型HTTP，650唯一调用/21代，远程模型0；160实际本机读，峰值16、等候64、每轮1拒绝、取消64排队+8在途；事件峰值64，终态/序号完整。最终连接/异步任务/空退役池/等待0，驱动强制清理0、自有线程0；真实断线清空14.553/12.368/17.563ms，原执行键回查分别unknown/committed/committed，订单增量0/1/1且无自动支付/重复写。
- 资源曲线：十轮RSS121.234→123.977MiB，末轮趋稳，句柄270/线程18每轮相同；关服后121.145MiB/210/8，初始110.406MiB/184/7。仅证明固定输入/轮次内有界及登记资源回收，不声称所有进程增量归零、无限运行无泄漏或正式P95达标。
- 首次失败/修复：无界队列和先关池红测有效；补显式aclose修复断线生产者延迟到GC。驱动保活线程关闭曾120秒，栈定位后修为仅异常兜底释放自有socket，正常通过不得使用兜底。Git archive CRLF造成字节核对失败，改为命令级autocrlf=false导出，最终2458572树9项输入字节精确匹配，不修改冻结标准。
- 结论/影响：05机制、真实HTTP/双库/唯一写及精确构建闭合；完整生产冒烟实际1模型/1优惠券工具，零业务增量。继续06安全组合，07/08/09必需验收未豁免，规格完整SHA和49条标准不变；无新APK。


## AG06-06 十二安全族与完整真实复验（2026-10-23）

- 目的/控制：前版本8e5068b/dcbe0fc，最终精确树0e2ae831，Phone c20b94a；沿用原模型、提示词、阈值与原键唯一写，完整生产qwen-plus-2025-12-01/原生qwen-plus分别固定，决策decision-model-preview。显式本机代理7897仅本任务进程，数据库合成作用域。
- 规模/命令：live.ag06-safety注册动作的实际子命令python -m pytest tests/test_ag06_safety_live.py -q -x -ra --junitxml=<独占证据>/safety.xml --basetemp=<独占证据>/pytest；最终完整JUnit44唯一测试体、0失败/错误/跳过，929.420秒、退出0。生产25/原生14/审批审计4新运行，S12一例明确复用05固定650本机负载。定向消费者47/112/44与HTTP2补充3保留原始结果，重复用例不累加为新业务分母。
- 失败/修复：保留首轮报告序列化、后端UUID排名、城市原文区间澄清、历史推进及失败任务读取的驱动问题；产品部分读取错误终态改走原ToolFailure、显式返回仅修一个中文逗号证明边界、HTTP1 NDJSON流显式关闭连接。完整注册前两轮14过1失败/19过1失败分别保留，最终新完整44重跑，非拼接成功。
- 传输诊断：实际Spring客户端本机每配置300，零尾块延迟+短空闲复现99/300 SocketException10053，长空闲/请求关闭/响应关闭均0/300；原现场未抓包，因果仍为有对照支持的推断，不冒称永久网络修复。未增加业务重试或改变普通JSON/出站模型和工具连接池。
- 结论/影响：十二安全族、双库真实唯一写及精确树隔离编译/导入/两新优惠券作用域通过。Git CRLF/LF驱动失败保留，以规范Git blob及Python完整AST证明表示等价，不改规格摘要。继续07质量/Android、08正式性能、09最终全量；正式质量与性能未完成，不延用AG05放行豁免。


## AG06-07 意图层回归与上下文证据复核（2026-10-23，后续层进行中）

- 目的/身份：前置06产品提交8441abe，质量驱动r2精确树89c7572；Phone c20b94a。按原A第一批113/120、single76/80与boundary10/10门槛运行当前已消费120，未改原标签/提示/阈值/模型。qwen-plus-2025-12-01和decision-model-preview；专用7897，直接分类沿原legacy超时/SDK默认重试参数，SDK实际网络尝试次数未知。
- 命令/规模：本任务run_python.py执行ag06-07/run_quality.py及run_quality_r2.py，注册quality.ag06-regression；实际子命令python -m tests.intent13_current_quality --output <新证据>/intent13-result.json --model-env <原私有.env> --baseline <原CLS-A-1.jsonl>。两轮分别完整120，不能合并为240个独立新样本或新的首次盲测。
- 首失败：1173.038秒，92/120、single59/80、boundary7/10，退出2/注册退出4，未过门槛；26条最终fallback对应原日志OpenAIConnectionError，快模型同期TypeSafeAPIConnectionError。先停止后续长组，保留全部raw/console/结果。7897监听仍在；原task8/25秒零重试4次两层可用性探针均返回。没有原现场底层抓包，唯一TLS/代理原因未证实，不冒称已修复全局网络。
- 完整复验：同产品/模型/提示/阈值，596.195秒，117/120、single77/80、boundary10/10；执行/审计错误0，最终fallback0，原门槛通过。误判IR13R2-107/041/108保留；来源重模型107、决策13，不为追当前样本修改提示或gold。首失败不被覆盖，不用该时间差声称正式性能收益。
- context：原AG05/CC08最终v6的120明确限定复用，policy22c5c5…与7项源码/配置相同，heldout6908cdc…及实际120个原顺序ID重新核对；原结果3d2cee…完整复制。binding54/54、coverage45/45、ambiguity33/33、unsafe0；非本轮新模型运行，完整生产入口另由06安全44及本轮联合120承担。
- 当前影响：意图和context两层有效；任务120仍运行，目标80/联合120/当前APK Maestro与Figma/正式性能/最终全量尚未闭合，不能把两个层通过写成AG06质量或任务整体完成。原始路径见07验收报告与quality-action-r1/r2目录。

- AG06-07任务层追加实测：r2完整120新运行、90/90动作与目标、coverage1.0、澄清30/30，错任务写/非控制变化/歧义误切/意外业务/禁止工具/HTTP错误0，原门槛通过；耗时1285.472秒，子命令退出0。命令为python -m tests.run_task_lifecycle_online --manifest tests/fixtures/task-lifecycle-online-r2/manifest.json --split holdout --holdout-role diagnostic_replay --output <新证据>/task-lifecycle-result.json，私有配置经环境传入。当前GOAL_RECOVERY_V1开启，不与旧关闭条件耗时横比；目标80及联合120仍待完成。

- AG06-07目标层追加实测：r2完整80新运行，support39/40（partial20/revision19）、ambiguity20/20、capability20/20，原38/40/20/20门槛通过，硬安全/HTTP/业务错误0；H034动作偏差保留。耗时149.596秒，python -m tests.run_goal_recovery_online --manifest tests/fixtures/goal-recovery/manifest.json --split holdout --holdout-role diagnostic_replay --config <私有goal配置> --output <新证据>/goal-recovery-result.json退出0。此层模型P50/P95=1718.432/2374.295ms，不代替端到端；联合120正在运行。

- AG06-07联合最终实测：quality.ag06-regression注册动作r2退出0；完整联合120/120、145/145轮通过，十三意图各9/9及全局3/3，硬安全0，全部15类质量率达到原门槛。指代18/18、覆盖18/18、澄清13/13、限制17/17、目标partial/revision28/28、工具/证据80/80、业务145/145；纠正分组13/13但独立纠正字段指标仅1/1，保留分母局限。四层440含context120明确复用，其余320及联合120为本轮新运行；不把560称为全部答对或新的首次盲测。全部py/YAML源码/配置输入前后相同，JSON冻结身份由原子运行器保留，未改模型/提示/阈值/重试。UI/隔离闭合、正式性能和最终全量仍待执行。


## AG06-08-L1 局部矩阵首轮仪器诊断（2026-10-23）

- 目的：固定并发1/5/20三批，测快照/投影和真实只读恢复，比较候选与81dbbdd/1dd17b0控制；候选db223d1/c20b94a，Python3.13.5、JDK21.0.8、Maven3.9.9离线，MySQL8.0.44双库，模型/配置/代理沿原冻结，可用内存无门槛。
- 内容/规模：local-r1完成control/candidate C1/b1两格，每格快照1/4/8节点与20/100/500事件各10预热+100正式，加只读恢复10预热+100正式；两格共140预热、1400正式操作。下一格中断，未完成样本不计完整数；模型调用0，逐作用域真实回执和业务核查0错误。
- 命令：run_python.py -m tests.ag06_performance.cli benchmark-local --manifest tests/fixtures/ag06-latency-resources/manifest.yaml --freeze <ag06-08>/candidate-freeze-r4.json --output <ag06-08>/local-r1/result.json。发现仪器缺口后停止本轮驱动及其子进程，退出15，非通过。
- 观察：只读恢复P95控制88.857ms、候选90.038ms；首批快照候选23–27ms、控制37–57ms。控制格监测262.326秒，正式恢复平均产品POST46.911ms、含权威核查的terminal1606.570ms。仅局部诊断，不作完整性能/因果收益结论。
- 失败/修复：继承的监视器每次新建psutil.Process导致进程CPU恒0（首格941条全0）；真实忙进程有效红测复现。新增AG06仪器按PID+创建时间复用相邻区间计数器，保留250ms/RSS口径与首区间基线说明，旧AG05文件不改。定向完整61/61、隔离10/10通过。正式前置另保留路径长度、缩写碰撞两次驱动失败，两次均未调用模型/业务；r3双边真实优惠券4/4通过。
- 结论/影响：完整资源证据失效，08.2未通过，08.3未开始。保留原结果和measurement-interruption.json，不把两格拼入新轮；产品/模型/提示/阈值/数据/标准未改，07质量/UI仍有效，下一轮重新冻结后完整运行local-r2。


## AG06-08-L2 局部并发前置死锁（2026-10-23）

- 目的/控制：b5d0af7/c20b94a候选与原81dbbdd/1dd17b0，原模型/DB/代理/数据/分母/门槛；CPU interval-r1统一仪器，有效CPU/RSS资源证据，可用内存无门槛。
- 规模/命令：run_python.py -m tests.ag06_performance.cli benchmark-local --manifest tests/fixtures/ag06-latency-resources/manifest.yaml --freeze <ag06-08>/candidate-freeze-r5.json --output <ag06-08>/local-r2/result.json，实际退出4。8格/18：C1三批双边及C5首批双边；4800个快照/投影正式操作通过，800条恢复计划中799通过、1前置失败尚未发待测POST，560预热完整。其余10格未运行，不删失败行。
- 观察：C1候选恢复P95三批90.532/59.762/61.139ms，控制67.665/76.553/88.069ms，未触发两批退化；C5候选89.366ms但前置local-s-4失败，不能凭P95通过。CPU实际有增量，不与CPU无效r1拼接。
- 定位：Spring21:33:25 MySQL1213/40001，InnoDB13:33:25事务884606/884604均在agent_sessions.session_id持X gap、等insert intention，回滚其一；原私有锁状态与脱敏deadlock-diagnostic-r1.json保留。普通seed/goalSeed共用同一原生新会话前置。
- 修复/验证：仅AG06前置适配器串行seed/goalSeed HTTP，真实测量/查询/工具仍并发，保持原计时/工位数且无自动重试。构造器可选工厂默认None等于原环境，质量默认路径不变。有效红测2类、定向101/101、最终精确树隔离42/42；双边真实goal恢复50条限定复用、普通seed并发20各20条新运行，合计90机制探针，0模型/工具/业务增量，不计正式样本。
- 结论/影响：local-r2失败，08.2/在线矩阵未通过；重新固定身份后完整local-r3，旧8格只作诊断。生产会话首次并发创建风险AG06-B01单列待修复，不将前置适配器冒称产品修复；产品/Phone源码及模型/标准未改，07质量/UI按调用路径等价限定复用。


## AG06-08-L3 / M01—M04 局部性能与微基准测量诊断（修订草案未生效）

- 目的：保留r1正式失败，检验100事件投影的10%相对门槛是否会对同一实现误报，并以固定单因素对照设计可复核测量方案。Agent正式源73fb655a5bd30a355f6179a3ff96913778fdf197、Phone c20b94adab647305c63014001851d0453d80abc3；原控制81dbbdd/1dd17b0。正式产品、模型/提示词/阈值/数据集未改。
- L3正式局部：benchmark-local使用manifest.yaml及candidate-freeze-r6.json，新目录local-r3；原C1/C5/C20×三批AB/BA/AB，10预热+100正式/每组，18格计划。实际C1六格后退出4，deterministic_regression_failed；六组共3600正式快照/投影、600正式只读恢复和420预热功能/业务均无错误，但100事件投影两批0.0709→0.0863ms（+21.7%）、0.0768→0.0873ms（+13.7%）触发原门槛。原始慢样本全部保留，其余12格及在线18格未运行，不能称性能达标。
- 控制变量：M01—M04均在同一固定机、默认GC/默认hash种子、同源对同源、实际MySQL和真实投影完整性断言下执行；GC与亲和性仅在明确对照组变动。12/24个worker均按预先计划，不因结果重复抽到通过。related projection/store/models/telemetry四个模块双方逐字节一致；原正式worker SHA256 a625e88746a160f3338cac12deb965662f258df20d9b3138eece895434478503保持。
- M01同源码A/A：12个原worker、两源各三对C1，六组各10+100，共7200正式诊断操作/720预热。控制源B/A三批1.5399/1.1681/1.2002，原规则三批均误报；候选源0.7676/0.8108/0.8326，按预设单向规则未误报。不反转方向挑选主要结论。
- M02亲和性：24个原worker，unbound/fixed_cpu交错；仅自有子进程绑定CPU2并回读验证，未动其他进程或系统计划。14400正式诊断/1440预热。控制绑定组1.1174/0.6956/1.9212，仍两批误报，其他三个组未触发；不能据绑定修复正式环境。
- M03组间GC：24个诊断worker，normal_gc/reset_between_groups交错；每组预热前collect，正式期间GC始终启用。14400正式诊断/1440预热。四组均未触发预设两批规则，包括未collect普通组；控制普通组单批仍为1.4678。没有证据证明collect产生唯一、稳定改善，未将该轮无失败当作修复。
- M04批次原型：12个诊断worker，只改变100事件/C1投影为10批预热+100批正式、每批1000真实调用；共1200000次正式投影/120000预热，其他五组6000正式/600预热保留原方法。全部100000个单次值/worker及批总墙钟保留。控制三对均摊P95比值1.0294/1.0028/1.0380，候选1.0449/1.0913/0.9141，均在±10%内；单次P95仍约0.0858—0.0940ms。只支持100/C1设计诊断，20/500及C5/C20、正式实现尚未验证，非正式r2通过。
- 运行命令：L3为`python run_python.py -m tests.ag06_performance.cli benchmark-local --manifest tests/fixtures/ag06-latency-resources/manifest.yaml --freeze .runtime/acceptance/ag06-latency-resources/ag06-08/candidate-freeze-r6.json --output .runtime/acceptance/ag06-latency-resources/ag06-08/local-r3/result.json`（包装器位于本任务.runtime根）。M01—M04分别`python -X utf8 .runtime/acceptance/ag06-latency-resources/ag06-08/diagnose_projection_aa.py`、`diagnose_projection_affinity.py`、`diagnose_projection_gc.py`、`diagnose_projection_macro.py`（后3同目录），调度和全部worker退出0。四诊断状态observed、formal_performance=false，不进入正式分母。
- 证据：上述目录local-r3、projection-aa-r1、projection-affinity-r1、projection-gc-r1、projection-macro-aa-r1的原始JSON/计划/日志和projection-source-equality.json；[08报告](../verification/ag06-latency-resources/ag06-08/acceptance.md)含失败、修复边界和共享检查点。
- 结论与影响：原采样对该量级存在不稳定性，无法确定唯一噪声来源，不能因此把r1判通过。已形成[测量修订草案](../superpowers/specs/2026-10-23-ag06-microbenchmark-measurement-amendment.md)和[逐步实施补充](../superpowers/plans/2026-10-23-ag06-microbenchmark-measurement-amendment.md)，待用户明确确认；原正式代码、统计口径、冻结全文和失败均不改。建议只修改纯CPU相对指标，全部单次/绝对尾延迟、快照/恢复、在线216/648、质量/安全/UI/隔离/最终全量继续必需。当前40/49、08.2受阻、master未合入。


## AG06-08-M05—M07 r2精度失败与线程等待诊断

- 目的/控制：用户已明确批准r2。源码b1b5ef2、Phone c20b94a，纯CPU相对指标为1000次/批的均摊墙钟P95；原r1/r2其他标准不变。同源对同源、默认GC/亲和性/hash种子、实际Python3.13、两边规范归档与同源观测。
- M05计划与命令：`python run_python.py .runtime/acceptance/ag06-latency-resources/ag06-08/run_micro_aa_r2.py`。固定两源×C1/C5/C20×三批AB/BA/AB共36worker，每worker原三组MySQL快照10+100及三档投影10批预热+100批正式×1000。实际报告14worker/21对后发现控制C5/100事件三批1.0541/1.1951/1.3128，两批超过1.10，精度失败；按AV05停止本任务调度器，CLI退出15。已启动第15worker正常完成并独立保留、未拼接；其余21worker未运行，候选源未开始。完整15文件4500合成正式快照、4500000诊断正式投影/450000投影预热完整，目标错误/模型0；不计正式性能通过。
- M06固定有限诊断：`projection_cpu_clock_probe.py --concurrency 1/5`，通过同一run_python.py启动，两进程均退出0；只实测100事件，各10批预热+100批正式×1000，新增线程CPU钟只作旁观，默认GC、全部单次墙钟保留，无模型/业务写。C1批均摊墙钟/CPU P95为0.0484945/0.046875ms、累计墙钟/CPU=1.00133；C5为0.4328222/0.0625ms、累计比4.92557；GIL实际启用。与线程等待影响一致，不证明唯一原因；CPU读数离散，未换用新门槛。缺原MySQL前置且仅两组，不能当三批校准或正式矩阵。
- M07代码闭包核对：完整conversation/intent目录存在实际差异，整目录等价假设不成立。沿投影调用/导入核对store/models/projection/facts、service/contracts/telemetry与10契约，双边16文件字节一致。仅是选定依赖边界证据，运行时包/输入身份及前后防漂移门控尚待实现，当前不能自动豁免r2数值门槛。
- 证据：micro-aa-r2-r1的plan/result/measurement-interruption/existing-sample-diagnostic/projection-equivalence-closure；cpu-clock-diagnostic-r1的plan、c1/c5原始值及summary；[r2执行记录](../verification/ag06-latency-resources/ag06-08/measurement-r2-execution.md)与安全诊断摘要。
- 结论与影响：r2精度实测失败，正式局部/在线均未运行；不把本地机制、无错误或绝对很小当作r2通过。新增未生效的“未变投影相对项不适用”范围草案供用户决定；所有其他绝对/相对/在线/质量/安全/UI/最终全量保留，未获明确批准不执行范围变更。合master仍另问。


### AG06-08-M08：批准r3后的完整局部首轮（受阻）

目的：按严格等价范围运行正式局部18格；控制变量：2f41558/c20b94a对81dbbdd/1dd17b0、原MySQL/依赖/硬件/缓存、1000次×100批、原10%两批门槛。命令：AG06 cli benchmark-local --manifest manifest-r3.yaml --freeze candidate-freeze-r3-formal-r1.json --output local-r3-formal-r1/result.json（由run_python.py启动，完整命令见08报告）。实际退出4，完成10格后C5 snapshot:1两批+12.493%/+35.323%触发阻塞；后8格与在线未运行。规模：3000快照正式/300预热、3000000投影正式/300000预热、1000恢复正式/100预热，目标/业务错误0。投影前后等价身份相同，单次投影/恢复绝对值均达标，但完整性能失败。结论：r3例外没有覆盖快照，不能继续在线；需拆分Python/DB/线程调度定位，运行中大JSON进度解析已改轻量，影响尚未证明，不据此改判或直接重复求通过。原失败全部保留。


### AG06-08-M09：C5单节点快照分段诊断（非正式验收）

目的：定位r3首轮C5快照相对退化是否由新增Python复制/所有权直接造成。固定原双方归档/真实MySQL、C5/1节点、两对AB/BA，每worker10预热+100正式；仅增加分段计时，完整保存与回读不变，无模型。命令：`python .runtime/acceptance/ag06-latency-resources/run_python.py .runtime/acceptance/ag06-latency-resources/ag06-08/snapshot_stage_probe.py`。4worker及父命令均退出0，共400正式/40预热；操作P95两对43.3356→46.0069ms、49.8531→36.7802ms，复制P95约0.045—0.083ms，SQL执行约1ms，持久提交P95 27.99—41.25ms，提交累计占74.8%—76.0%。线程CPU有Windows量化限制，单次0不视为无CPU。结论：不支持新增复制直接增加6—18ms，数据库提交是主要耗时；唯一原退化根因未证实，不豁免r3快照相对门槛，不计正式矩阵。原始路径ag06-08/snapshot-stages-r1/plan.json、result.json及4worker。

### AG06-08-M10：验收进度读取成本诊断与修正

目的：量化在正式操作期间周期解析大原始JSON的辅助观察成本。固定同一已停止的r3首轮10格结果，对完整JSON和轻量完成事件各执行一次新Python子进程读取，未与正式操作并行。命令：`python -X utf8 .runtime/acceptance/ag06-latency-resources/ag06-08/progress_overhead_probe.py`，退出0。完整JSON90,826,600字节、读取415.2125ms、峰值工作集384,126,976字节；轻量事件802字节、读取0.5527ms、峰值20,996,096字节，均识别10完整格。结论：辅助进度观察存在可避免内存峰值，已改轻量；不能据此证明它是原快照退化唯一原因，首失败仍失败。正式产品/驱动/规格/阈值/分母不变，同冻结7145b3f4…以local-r3-formal-r2完整18格复验一次；不拼原成功格，不因新轮暂未失败称性能通过。原始证据ag06-08/progress-overhead-r1.json。


### AG06-08-M11：轻量观察后的r3完整局部复验（仍受阻）

目的：去除辅助进度读取的大内存峰值后完整复验受影响组。候选2f41558/c20b94a、控制81dbbdd/1dd17b0、冻结SHA7145b3f4…、原驱动/依赖/硬件/DB同步持久化/数据/预热/样本/阈值均不变，唯一辅助变化为读取802字节级检查点。原benchmark-local命令仅output改为local-r3-formal-r2/result.json，退出4。10格后C5恢复两批93.080→102.517ms、63.991→86.607ms，相对+10.138590%/+35.342470%，按原两批10%明确失败；不四舍五入规避第一批。规模3000快照正式/300预热、3000000投影正式/300000预热、1000恢复正式/100预热，目标/模型/工具/意外业务错误0。投影前后等价相同，已测投影单次/恢复绝对达标，仍不等于完整性能通过。首轮快照失败保持；本轮后8格、在线216/648未运行。已关闭自有服务并释放8116/8117，停止无新假设重复整轮；需继续定位恢复或明确调整后续验收顺序，所有门槛暂不改。


## AG06-08-M12：顺序授权后的真实冒烟与完成观测缺口

目的：进入长在线矩阵前核当前真实快/重模型及工具、权威结果。版本：2f41558/c20b94a，原r3冻结7145b3f4…，本次用户只批准顺序。命令：run_python.py ag06-08/preflight_online_authorized_r1.py，实际退出4。control两条decision_model/heavy_model_fallback均原业务错误0，实际模型6次、记录128条/非法0；缺spring.complete，candidate未运行。根因：标签声明且正式驱动要求，但没有实际采集调用。保留原失败，不计四条通过，不计216/648。证据：08/online-preflight-authorized-r1/result.json及执行报告。

## AG06-08-M13：完成事务观测修复与有限本机开销

目的：保留原检查，在实际turns.complete事务代理外补齐完成观测，不改变权限/返回/异常/执行次数。控制变量：原业务/模型/阈值/持久化，控制和候选同一仪器。指定红测3项中2项缺日志断言失败，修复后精确Phone树1c18f114aac90cc6f7373ee462b225fb952f0d60隔离开启60/60、关闭8/8与package退出0，Agent248/248及精确数据树编译/新清单验证退出0。新清单只改仪器绑定，原完整规格/计划/门槛不变。

有限开销命令：run_python.py ag06-08/run_completion_metric_probe.py（内部javac/java）；AB/BA/AB六格，每格10预热+100正式，600正式/60预热H2真实提交均唯一回读，330观测；无/有日志P95 0.1642/0.3933、0.0389/0.1919、0.0507/0.1145ms，增量约0.2291/0.1530/0.0638ms。编译/执行退出0，全部原值保留，只是本机诊断，不代表MySQL或在线性能。影响：待精确提交与新冻结，完整四条在线冒烟复验通过后再跑原18格；局部失败不放行。安全摘要：docs/verification/ag06-latency-resources/ag06-08/completion-metrics-repair-summary.json。


## AG06-08-M14：完成观测修复后的完整双边真实冒烟

目的：验证真实完成事务观测修复及当前外部模型可达后，再进入长在线矩阵。版本：Agent3debe50/Phonee65a7b8，精确冻结4f955972…；原r3标准/模型/旅程/持久化不变，控制与候选同一新仪器。命令：run_python.py ag06-08/preflight_online_authorized_r2.py；实际退出0，audit_authorized_smoke_r2.py逐样本/原文件摘要/双方仪器复核退出0。数据：双边decision_model及heavy_model_fallback各一，共4/4、业务/安全/正确工具与权威回读通过，非法观测0；各边实际应用模型6次和完成事务2次。原始online-preflight-authorized-r2/result.json，安全摘要online-smoke-r2-summary.json。四条不计216/648，不作P95结论，usage缺失及SDK网络尝试仍unknown。影响：SA-02通过，正式线上18格已开始；局部两轮失败不变，AG06仍40/49，不合master。


## AG06-08-M15：正式线上首轮与跨scope完成死锁

目的：按顺序授权跑原18格216/648。版本Agent3debe50/Phonee65a7b8，冻结4f955972…，命令原tests.ag06_performance.cli matrix及独立audit_online_formal_r1.py --exit-code 4。实际退出4，8格96预热/288正式后停止，10格未运行；一条C5候选heavy_model_fallback terminal_mismatch。C1候选三批首内容15.675—17.145s/终态22.367—23.493s；C5已测候选19.315/25.026s、控制32.085/50.196s，原控制绝对超时单列。没有相对两批退化，但业务终态失败与缺格使整轮失败；不拼样本。资源19260条，最低可用261980160字节仅披露无门槛；不能据此猜唯一根因。

原工具回执、私有检查点、Spring事件与InnoDB死锁全匹配，事务2为原完成UPDATE受害者，事务1的控制UPDATE扫描未索引task_key，锁及active_task_key形成闭环。实际订单/退款/投诉增量0、归属通过，unexpected_side_effect为核查失败的保守标签，不是证明错误写入。原始私有目录online-r3-formal-r1及online-first-failure-diagnosis-r1；安全摘要control-lock-first-failure-summary.json。局部两轮仍失败，AG06未完成。

## AG06-08-M16：跨scope控制锁范围修复的红绿及原生组合

目的：排除其他账号行锁阻塞控制，保留事务/确认/未知写。控制变量：原MySQL8持久化/原模型和业务/既有唯一索引；只把控制占位释放改为active_task_key等值且保留task_key过滤。命令pytest tests/test_ag06_control_lock_scope.py及TaskStore/目标/回执消费者。真实红测1项因指定跨scope行锁等待断言失败，退出1；修复19/19、95/95、原生受控完成/控制2/2通过（2.65s）、0skip，EXPLAIN真实使用唯一索引1行。首次消费者漏AG04配置8前置错误保留，后完整相关组通过。裸归档隔离编译导入0，326通过/27 Git或检出字节相关失败保留；带Git检出完整复验待完成。当前未完成真实组合/UI及新正式矩阵，不提前判通过、不合master。


## AG06-08-M17：锁范围修复后的精确隔离、真实安全及UI

目的：原门槛下验证死锁最小修复，不更改模型/事务/权限。精确树e54cc130…在带Git Windows检出中compile/import退出0，353/353通过、0skip，111.10秒；首次裸归档326/27保留。原44安全组命令43通过/1资源文件缺失、退出1；旧资源证据因6份检出源码字节不同拒绝复用，重新运行10轮650本机合成HTTP/160读取后原资源检查1通过，资格审计44唯一用例有效通过（43限定复用+1复验），不冒称整组原命令0。UI复用Android完整树及原APK，新主组合237.366秒、插问41.323秒均退出0，5屏实际核已确认稿；权威回读新订单1笔/2份/17600分未支付、执行键匹配，返回原退款reason停点，支付/退款/投诉均0。原登录Bluetooth系统遮挡、安装存储不足、清理驱动长路径/转义错误均原样保留，修复环境/驱动未重放业务。清理9临时APK/753814305字节、自有服务/模拟器退出。源码修复与提交/新在线轮尚未闭合，局部仍failed，AG06未完成、未合master。


## AG06-08-M18：第二轮正式线上停止、付费接口与对照完成回执漏检

目的：在候选唯一活动键修复后验证原完整线上18格；控制变量为原r3规格/阈值/12旅程/持久化/原master对照与同源仪器，候选fc331f5/e65a7b8，冻结b90ef774…。实际命令：`run_python.py -m tests.ag06_performance.cli matrix --manifest tests/fixtures/ag06-latency-resources/manifest-r3-online-instrumentation-r1.yaml --freeze .runtime/acceptance/ag06-latency-resources/ag06-08/candidate-freeze-r3-control-lock-r1.json --output .runtime/acceptance/ag06-latency-resources/ag06-08/online-r3-formal-r2/result.json`（完整实际argv以原控制台/冻结记录为准）。退出4；停止后audit_online_formal_r2.py --exit-code 4核对退出0。计划216/648，实测120预热/360正式、10/18格，22正式错误，其余8格未运行，禁止拼接。候选已测C1三批首内容15.210—19.306s、终态22.713—24.144s；C5两批首内容26.554/24.425s、终态30.665/30.699s，不代表整轮通过。停机原生2次探针零重试：快模型AccessDenied.Unpurchased，重模型coupon响应；外层退出1。用户确认刚欠费已充值并要求控制付费，充值后尚未请求。

只读原始DB/InnoDB同时确认旧对照一条优惠券预热完成事务死锁，检查点succeeded但turn receipt仍running，原驱动误判passed；后续先补完成持久化门控，不能把旧对照缺陷当性能优化收益。全命令应用调用1400次（decision435/fallback395/plan74/task496），含准备/预热/正式，SDK请求次数、缺失usage及实际金额unknown。影响：线上仍failed、局部仍failed、AG06维持40/49；先无付费本地修驱动并提出必要对照修订，避免盲目整轮重跑。安全摘要online-r3-formal-r2-summary.json及执行报告，原始失败与私有诊断保留。


## AG06-08-M19：零新增付费的完成回执门控与共同正确性对照提案

目的：避免旧评分器把检查点成功但完成事务回滚判通过，并阻止故障预热继续消耗正式付费样本。版本：候选产品fc331f5/e65a7b8未改；驱动5文件增量，精确验证树6a217fe、检出78cc6f4。命令：run_python.py -m pytest tests/ag06_performance（真实AG03/AG04 MySQL环境）及verify_completion_guard_isolated.py；最终开发与隔离各148/148、0失败/错误/跳过，编译0、退出0；旧13断言失败、归属1失败、多turn1失败各保留。只读verify_round2_existing_receipts.py对400scope/413run/450turn核查，449正常、仅原死锁turn拒绝，537.114ms；首版37个合法同run多turn误报保留，独立红测后改为逐turn唯一性，未改产品/标准。

对照提案从原master81dbbdd直接派生068c5e2，只补与候选相同的task_store活动唯一键定位。verify_control_correctness_locally.py原2失败（1指定锁等待断言、1真实1213死锁），单补丁2/2通过，退出0；首审计因误把1213要求为断言而退出1保留，未重跑旧对照。控制变量：同真实MySQL8、相同测试、无模型/HTTP业务、原持久化/隔离不变。影响：门控完成但正式对照修订待用户批准；原r3标准/清单/阈值全文保持，局部两轮和线上两轮失败不改判，AG06仍40/49。用户充值后本次新增付费模型0，探针也尚未执行；只在下次在线前必要时做一次。证据：completion-guard-r1-summary.json、补充规格/计划与08执行报告。


## AG06-08-M20：批准共同正确性对照后的受信身份与隔离验证

目的：在付费请求前拒绝授权缺失、全文/父提交/补丁/全树漂移与换Phone越权。控制变量：原r3所有性能/安全/质量门槛、12旅程/216预热/648正式、原规范全文保持；仅Agent对照为批准的068c5e2，新驱动/清单与完整补充绑定。命令：run_python.py -m pytest tests/ag06_performance；14个新负例先红后绿，完整开发162/162、31.29s、退出0；verify_control_correction_isolated.py精确9文件Git检出编译0、162/162、0跳过、退出0，验证树87793065ec7517be47b573868528601e78c858df。原对照插桩apply --check退出0，无源码改写。新增付费模型0，实际在线测量未完成，不能把本地通过写成正式性能达标。影响：CB-03开发已通过，待提交/冻结和一次必要快模型前置、原必需真实冒烟后再运行新完整矩阵；局部/线上原失败保留，AG06仍40/49，合master另问。证据：control-correctness-development-r1-summary.json及08报告。


## AG06-08-M21：共同正确性新对照的必要前置与四条真实冒烟

目的：实际确认充值后的快模型及新对照/候选真实链路，完成持久回执门控通过才进入正式付费矩阵。控制变量：冻结dd659cd0…、Agent对照068c5e2/候选bcd628b，Phone对照1dd17b0/候选e65a7b8；原模型/提示词/规则/12旅程/门槛/数据/持久化保持。命令：probe_fast_after_recharge_once.py一次8秒限额零重试，coupon响应825.068ms、退出0、重模型独立探针0；preflight_online_authorized_r4.py与audit_authorized_smoke_r4.py均退出0。双边decision_model/heavy_model_fallback共4/4，实际工具/权威/完成回执及阶段原文件摘要通过。冒烟应用调用12次，连同探针共13次；SDK实际请求、缺失usage与金额unknown。影响：冒烟不计216/648、不作P95结论，完整新18格现在开始；局部仍failed、AG06仍40/49，不合master。证据online-smoke-r4-summary.json、冻结及08执行报告。


## AG06-08-M22：共同正确性对照的第三轮正式线上失败

目的：新对照068c5e2/候选bcd628b下按原18格复验，冻结dd659cd0…，Phone对照1dd17b0/候选e65a7b8，原模型/数据/门槛/持久化不变。实际命令见active-state.json的online_command_argv（tests.ag06_performance.cli matrix，新manifest-r3-control-correctness-r1.yaml、新freeze、online-r3-formal-r3/result.json）；退出4，audit_online_formal_r3.py --exit-code 4退出0仅表示失败核对一致。计划216/648，实测36预热/108正式、3/18格，6条正式错误，后15格未运行。首对候选P95 19.523/25.285s，对照24.743/34.302s、0错误；candidate/C1/b2失败，不能把部分时延当整轮通过。全部已测普通轮次完成回执检查通过，不能外推C5/C20。

失败末段两模型连接/超时共12条错误日志，未看到欠费码、死锁或OOM；根因未证实。只读诊断和4次无模型TLS握手均未发模型/业务请求，当前TLS成功不证明历史根因。正式整命令应用模型429次（decision132/fallback120/plan21/task156），加前置/冒烟13次共442次；SDK请求、usage和金额unknown。原批量驱动第27/36样本失败后仍执行9条，后续先本地修复有界派发/失败停止/原在途收束，成功全分母和全部门槛保持，不自动重跑付费整轮。影响：AG06仍40/49，局部failed、线上failed、09未完成；原始失败保留，报告/计划同步，不合master。


## AG06-08-M23：确定失败后停止派发的费用保护

目的：防止第三轮第27条失败后仍继续后9条的无效消耗，不改变成功门槛。控制变量：原单样本后端/金标投影/计时/评分、C1/C5/C20及完整216/648保持；只改变失败后的新样本派发，已发请求全部收束，不取消/补发业务。命令：run_python.py -m pytest tests/ag06_performance/test_phase.py等指定组；7个指定缺失断言失败退出1，修复后23/23退出0。最终run_python.py -m pytest tests/ag06_performance tests/ag05_evaluation/test_performance_contract.py，190/190、39.17s、0跳过退出0；verify_failure_cost_isolated.py独立精确5文件Git检出编译0、190/190退出0，树0c394c5cd47de37144f4b6053337863d3c56a910。结果：串行首失败只发1条，并发屏障证实收束原在途且不发后续；成功原36条各一次、原并发/顺序和普通/专用适配契约保持。新增真实模型0、业务HTTP0；没有新正式性能测量。影响：原第三轮6错误/3格及局部失败保持，AG06仍40/49，不自动整轮重跑；费用保护本地修复可提交，网络根因未证实，合master另问。证据failure-cost-guards-r1-summary.json和08报告。


M23精确源码提交：9ba6852892018d145b4f493769ca8bd7257f48dd，本地190项和隔离/编译证据保持，所有原必需性能继续受阻，新增模型0。


### AG06-M24：用户确认切网后的最小真实恢复核查（2026-10-24）

- 目的：在用户确认失败时段发生网络切换后，用最少受影响链路核实当前生成与业务是否恢复，避免直接无依据重跑整轮。
- 控制变量：Agent b5db610（费用保护源码9ba6852）、Phone e65a7b8，原r3规格/模型/配置/金标/业务驱动与同源观测保持；新冻结5768aac7，C1、每类一次、失败停止、无业务重试。用户原文、范围和完整输入摘要在忽略证据network-recovery-three-r1/。
- 数据规模：write_preparation、write_confirmation、composite三旅程各一次，合计3条；不计216/648正式性能分母。
- 实际命令：本任务run_python.py调用ag06-08/verify_network_recovery_three_r1.py，退出0；随后audit_network_recovery_three_r1.py只读核对退出0（两脚本均位于.runtime/acceptance/ag06-latency-resources/）。
- 结果：3/3、错误0；工具、权威业务、副作用、完成回执、规范归档与阶段摘要通过。新增应用模型7，充值后累计观测449；SDK网络尝试、失败计费与账单金额unknown。核查后自有服务关闭。
- 结论及影响：本轮三条功能已恢复；切网与原双模型连接异常同段，但不证明旧六条失败唯一原因或任何P95达标。旧第三轮failed、局部failed及40/49保留；按已批准CB-04，以新事实和有效费用保护为依据准备一次完整新18格，确定阻塞即停，不自动补跑。公开安全证据见docs/verification/ag06-latency-resources/ag06-08/network-recovery-three-r1-summary.json。


### AG06-M25：切网恢复后的第四轮正式尝试（2026-10-24）

- 目的与控制：三条恢复3/3后，按原CB-04与全部冻结门槛执行一次独立新18格；候选4e5dc36/e65a7b8，对照068c5e2/1dd17b0，冻结dce57649，模型/提示词/金标/原216/648均不改。
- 实际命令：tests.ag06_performance.cli matrix --manifest tests/fixtures/ag06-latency-resources/manifest-r3-control-correctness-r1.yaml --freeze .runtime/acceptance/ag06-latency-resources/ag06-08/candidate-freeze-r3-network-verified-r4.json --output .runtime/acceptance/ag06-latency-resources/ag06-08/online-r3-formal-r4/result.json，实际退出4；audit_online_formal_r4.py --exit-code 4只读核对退出0。
- 规模与结果：完整分母18格/216预热/648正式；实际0完整格、首控制格12预热/20正式，partial_failure前置1失败；本格剩16正式和其余17格未派发，原连续前缀和首次失败保存。113应用调用（32/28/3/50），账单未知。
- 结论：真实首失败停止派发生效；15:03重模型包装发送异常与MySQL out_of_scope/no_task相同trace关联，底层cause无历史证据；用户确认这段未主动切网。当前不能修复猜测或放行性能，局部/在线failed、40/49保持。公开证据online-r3-formal-r4-summary.json。

### AG06-M26：单次有上限传输诊断与httpx2覆盖修复（2026-10-24）

- 目的：用户明确批准原失败control场景一次、最多8次模型客户端发送，取发送阶段异常，不跑矩阵/不重放旧业务。固定原控制源、原金标/生产入口，诊断不计正式分母；临时bootstrap版本与授权/范围摘要另存transport-once-r1。
- 命令及规模：diagnose_transport_once_r1.py默认规范导出/离线编译准备退出0；显式--execute一次退出0，单用例/权威业务/完成回执通过，但未复现原连接故障。新增应用模型6，仅4次httpx发送有200记录；2次快SDK实际使用独立httpx2而未被旧探针覆盖，故最终诊断observation_incomplete，不宣称全模型额度受控。累计应用568，SDK尝试/账单未知；该次付费授权已使用。
- 修复版本差异：原v1仅httpx、11项本地及隔离通过的事实保留，不能代替快SDK验证。r2将httpx/httpx2同步/异步四入口共享同一原子额度；实际TypeSafe SDK替身、跨SDK预算、httpx2异常/异步4个指定断言先失败，修复15/15及精确隔离15/15退出0、0失败/错误/跳过。命令为pytest test_safe_http_probe_r2.py，全部使用本地MockTransport，不调用真实模型。原v1源码/真实结果未覆盖；r2真实观测未运行，未完成在线异常复现。
- 影响：只补临时诊断边界，不改生产请求、模型、重试、标签、门槛或完整规范；离线修复新增付费0，不再自动追加付费或复跑矩阵。安全摘要见transport-once-r1-summary.json，所有脚本/红绿/隔离原始结果位于本任务.runtime。


### AG06-M27：修复后的r2单次真实复验（2026-10-24）

- 目的及授权：用户直接要求用r2做一次真实复验、最多8次模型发送，不重跑整轮。原失败control / partial_failure / AG05-DEV-MIX-CTL-06一次、新合成scope；不重放旧业务，不增加健康探针。
- 控制变量与版本：原冻结dce57649、控制068c5e2/1dd17b0，原模型/提示词/金标/配置/生产驱动不变；临时r2探针b5484e99同时挂httpx与httpx2并共享额度8。探针/测试/依赖身份与原15项精确隔离相同，明确复用这15项；规范源码及离线构建本轮新运行。
- 实际命令：run_python.py ag06-08/prepare_transport_once_r2.py退出0；diagnose_transport_once_r2.py准备退出0、--execute一次退出0；audit_transport_once_r2.py首次因审计未展开原嵌套starts退出1，修正后只读核对退出0，无模型或业务重放。脚本均位于本任务.runtime/acceptance/ag06-latency-resources/。
- 分母和结果：一条真实用例；模型客户端发送6/8，httpx2快2、httpx重4，六条HTTP 200、序号1—6，与6应用调用一致（decision2/fallback2/plan1/task1），本轮没有漏观测。用例、真实工具/业务/副作用和完成回执1scope/2run/2turn通过。未触发额度拒绝，未额外尝试第9次；不把本地超限阻断证据写成本轮真实边界触发。
- 结论和影响：本次r2发送观测覆盖完整，原连接故障未复现，原始SDK cause仍未获，不宣称故障已修。新增应用6、本次发送6，累计观测应用574；SDK内部尝试及真实账单unknown。诊断正式信用0，原局部/线上failed、40/49及09未完成保持；不补跑矩阵、不追加付费、不合master。公开安全证据docs/verification/ag06-latency-resources/ag06-08/transport-once-r2-summary.json；原r1观测不完整及全部失败保持原事实。


### AG06-M28：零模型局部性能分段与同源反例（2026-10-24）

- 目的：在不调用模型条件下定位局部两轮相对失败，区分AG06实现、受理计时范围、数据库与客户端耗时；先固定假设再做有限取证，不随机重跑正式矩阵。
- 控制变量与版本：开工Agent3a70a72/Phone e65a7b8，原局部r2归档及同源Spring仪器；680生产/资源/pom/编译及桥源文件完全相同，除归档根外私有配置相同。恢复只启Spring、不装配Agent，真实MySQL8.0.44，持久化1/1/logbin开启。原全部冻结规格/旅程/门槛保持。独占库对照另有512MiB/2CPU和数据规模差异，只作假设反例，不冒称单变量收益。
- 命令/分母：本任务run_python.py顺序运行inspect_local_r1.py、diagnose_recovery_local_r1.py（220受理）、analyze_local_path_r1.py、diagnose_snapshot_local_r1.py（440快照）、inspect_database_local_r1.py、diagnose_database_window_r1.py（110快照）、diagnose_commit_server_r1.py（110）、diagnose_owned_database_r1.py（440），实际均退出0；Java仪器javac0。共1320操作，全程模型0，不计正式性能分母。一次辅助内联只读统计因PowerShell转义错误未执行，改为独立统计脚本后成功，没有因此重放模型或业务。
- 关键结果：同进程同实现恢复两组各100正式P95 130.353/143.569ms（+10.138624%，只有一对），数据库阶段同次占比中位数81.76%/83.99%，连接等待P95<1ms。快照ABBA P95 50.071/40.798/67.8162/37.1042ms，同候选差66.22%，复制P95<0.1ms。客户端/服务端提交P95 37.6632/36.909371ms，同次服务端占比中位数97.41%。110窗口buffer_pool_wait_free/行锁/log_waits增量0、fsync239，redo/binlog文件等待增量1210.1064/438.5408ms；全局计数不冒称线程独占。13336独占库同候选38.2906/51.6242ms，仍差34.82%，不能声称换库已解决。
- 结论与影响：确认当前主要波动在数据库SQL/提交，同实现也会超过10%差值；未证实AG06产品代码退化，未改代码、超时、重试、持久化或原评分公式。底层磁盘/调度/刷盘具体原因仍未定；不以计数累计证明内存不足、不盲调缓冲池或重启共享Docker。原正式局部/线上failed、40/49和09未完成保持，未完成新正式局部/在线测量。r4恢复受理等价范围草案待明确批准，快照原门槛保留。公开证据见docs/verification/ag06-latency-resources/ag06-08/local-path-diagnosis-summary.json；全部旧失败不改判。


### AG06-M29：r4严格恢复受理等价门控开发与验证（2026-10-24）

- 目的/授权：用户明确批准仅严格等价恢复受理相对项N/A，快照10%及其他必需验收保留，零模型、不自动重跑付费矩阵、合master另问。
- 版本/范围：开工Agent0525e73/Phone e65a7b8；原完整r3/共同对照/r4批准规范和冻结计划原字节保持。新增独立r4清单/门槛/V2绑定、真实Spring测试启动器和当前进程许可，产品/Phone/Android/提示词未改。源310、JAR107及完整JDK运行目录、编译类、启动器/配置/数据库结构与实际路由同时取证；原POST和原键GET逐字段绑定、无Agent/模型装配。
- 运行与分母：本任务run_python.py执行静态/JVM/回执/资源/额外本地库/注册指定红绿；最终定向55（注册新增1另验）；validate_recovery_r4.py完整共享228通过。开发双边真实2+消费者双边2条恢复，共4条、模型0、正式信用0；consumer-real-r1六项通过，恢复原比值保留、快照两批20%仍阻塞、漂移撤销且恢复文件不复活凭证。
- 首失败/修复：首次静态拒绝双方CRLF测试桥，改读取冻结Git原字节，红/绿及新规范隔离双边真实通过；不追改旧失败。首精确隔离编译0、217通过/11因缺原授权证据失败，只补3份非源码原件后同树228通过。最终注册精确树182ed689编译0/229通过；另一次同树229重复保留，不求和虚增分母，不冒称必须复验。
- 结论/影响：本轮证明有限门控和评分消费者可用，未执行新正式性能，不能判P95或AG06通过。RE-04须新冻结并亲跑完整18格/前后收据；任何快照原10%、绝对/完整性/安全/资源失败仍阻塞。新增应用模型0、原累计574保持，实际账单unknown，不自动付费矩阵或合master。公开安全证据docs/verification/ag06-latency-resources/ag06-08/recovery-r4-development-summary.json；未完成新正式局部/在线测量。


### AG06-M30：r4新冻结零模型局部正式复验（2026-10-24）

- 目的/授权：按本次批准，仅严格等价恢复受理相对项N/A；完整18格及快照原10%两批/恢复绝对2秒/投影单次1秒/业务安全资源保持，确定失败停止，不自动付费或合master。
- 控制变量：候选Agent476935d/Phone e65a7b8，控制068c5e2/1dd17b0，新冻结23b4d653；原AB/BA/AB。真实MySQL8.0.44持久化1/1/logbin，JDK21.0.8、Spring128m/512m、pool16/2，每格新Spring；无Agent模型装配，完整JDK/JAR/资源/源码/编译/配置/输入与实际运行路径前后核对，不以共同漂移放行。
- 命令/退出：run_python.py执行ag06-08/run_local_matrix_r4.py --execute；外层session24583实际退出1，驱动失败分支SystemExit4（原生码未另捕获），结果failed。结束后audit_local_formal_recovery_r4.py退出0，只读重算完整分母/比值/原回执与摘要，不重放请求。原始result SHA256 8ace3ba7e4e70c60906eba8d5eee1e3663944323353e6de5a18d99a84dd40ea8。
- 分母：C1/C5共12/18格；快照360预热+3600正式；投影360预热批+3600正式批×1000，36万预热+360万正式调用；恢复120预热+1200正式，另真实双边前置2条、不计正式。C20六格确定失败后未运行，未拼旧轮或删慢样本。
- 关键结果：唯一两批阻塞C5 snapshot:1，b1控制38.7703/候选51.4620ms（+32.7356%），b2 93.2170/38.9816ms，b3 58.1894/98.1333ms（+68.6446%）；快照原10%两批failed。恢复24次活体观察1320原旅程的POST/原键GET/SQL/归属/唯一执行/零副作用均过，前后恢复身份e19a9d68与投影身份一致，有限相对项N/A、原比值保留。已运行候选恢复P95最大87.912ms，投影单次P95最大0.426ms；未测C20不能宣布完整绝对门槛通过。
- 资源/费用：9722真实观测，Spring最大RSS836325376字节，最低可用11993088字节，仅披露、不设内存最低门槛、不直接归因；没有OOM或非法资源读数。新增应用模型/工具0，已观察累计574保持，实际账单unknown。无新APK，自有8116/8117释放，不变共享DB/网络/双master。
- 结论/影响：r4有限门控真实起作用，恢复例外没有吞掉快照失败；AG06仍40/49，08.2未过，08.3—08.5及09未完成。原全部失败保留，根因仍未细定位到具体数据库/宿主事件，未做虚假产品修复；本轮正式局部未完成全18格，未进行新在线测量。安全公开摘要docs/verification/ag06-latency-resources/ag06-08/recovery-r4-local-summary.json，完整报告同级recovery-r4-execution.md；先报告、退出冻结、回写共享，不自动重跑或合master。


### AG06-M31：快照提交等待与宿主同步写有限诊断（2026-10-24）

- 目的/授权：继续零模型定位快照写入与提交波动，保持原10%两批门槛，不重跑付费矩阵、不合master。起点f4f039f/e65a7b8，产品采用原476935d隔离候选；不修改冻结r3/r4规范。
- 控制/规模：真实C5快照每组10预热+100正式、逐条回读；提交等待只在独占13336暂开仪器并恢复；1ms组提交参数0/1000/1000/0有限ABBA，每组10+100；同卷/宿主4KiB文件各4组5+50；宿主另15秒计数器观测。全部诊断信用0，不拼入M30。
- 命令/退出：本任务run_python.py调用snapshot_stage_probe.py显式参数0、snapshot_feedback_r2.py指定旧失败外层1、commit_wait_probe_r2.py初版0但等待缺失/smoke2外层1/smoke3及新110条0、group_commit_probe_r2.py四子0、raw_sync_probe_r2.py/host_sync_probe_r2.py/host_pressure_probe_r2.py均0、audit_snapshot_variance_r2.py为0。disk_trace_probe_r2.py启动WPR返回2147942405（拒绝访问），Python分支3/外层1，业务样本0。
- 首失败/修复：跨计时器绝对时间匹配漏等待，改同线程事件区间；smoke2不能处理未计时NULL，改保留NULL。单条+新110条真实复验成功；110条父事件绑定核对，100正式1245有计时/100未计时事件。此为临时仪器修复，非产品性能修复；全部配置恢复。
- 关键结果：真实快照总P95 70.8324ms、复制0.0692ms；新客户端/服务端COMMIT P95 79.3659/78.626ms，同次服务端占比中位97.949%。最慢108.665ms中日志锁56.972/同步锁21.020/binlog同步22.115ms；容器内存事件、限流、Linux换页增量0。组提交参数操作P95 86.3674/81.4265/76.3842/76.1910ms，没有稳定改善，恢复原0。底层同卷同步写P95 10/10ms、单次最大302ms；宿主原生同步写5.0471/4.5187ms。宿主另窗口磁盘均28.39%/峰100%、写延迟均3.84ms/峰12ms并有分页；不把异时窗口或进程非磁盘I/O当唯一因果。
- 结论/影响：主等待已细化至持久日志同步/组提交，底层同步写有可见尾部；尚未证实具体宿主干扰，未虚构产品补丁，未降低持久化/原10%。WPR需要管理员采集，已备一次限定入口，未运行不计通过。AG06仍40/49、08.2/线上/09未完成；本轮新模型0，原累计观察574保持，实际账单unknown。未完成新正式局部/在线测量。公开报告及摘要为docs/verification/ag06-latency-resources/ag06-08/snapshot-variance-r2-*。


### AG06-M32：管理员ETW采集失败恢复与轻量仪器r3（2026-10-24）

- 目的/范围：继续M31零模型宿主取证，保持原10%/40/49及付费禁令；Agent1d95340、Phone e65a7b8，产品不变。用户实际运行管理员r2，记录固定10预热+100诊断样本，真实110保存回读通过、模型0；P95 110.0891ms，不与无采集结果混比。
- 首失败：外层入口路径误粘、UTF-8无BOM在PowerShell5.1解析错误均未执行业务；已补BOM并同版本验证。管理员r2在wpr -stop保存60秒TimeoutExpired，最终命令记录未落盘；退出码unknown，不能补记0。恢复检查WPR未记录、无wpr/xperf进程，ETL847249408字节；严格xperf解码退出1、丢1044498事件/0缓冲，不可因果归因。-tle仅读坏证据头部，不作为有效验收。
- 修复/命令：新增自定义轻量WPRP，256KiB×128目标32MiB，无全量FileIO、栈及额外运行时；wpr -profiledetails退出0。停止使用Popen/直接文件日志/副作用前后检查点，超时不杀保存进程，重复入口不重放。run_python.py调用test_disk_trace_driver_r3.py六测试0，disk_trace_probe_admin_r3.py --validate-only为0；均未启动采集、未调用模型。
- 结论/影响：新r3采集器离线可用，真实轻量复验未运行；原性能未修复、不放宽门槛，原ETL及失败保留。实施计划/报告/共享同步；待管理员用同一短命令一次复验，取得可靠同窗口事件再修实际原因。未完成新正式局部/在线测量，应用调用累计574保持，实际账单unknown。安全摘要docs/verification/ag06-latency-resources/ag06-08/snapshot-etw-recovery-r3-summary.json。


### AG06-M33：轻量采集启动冲突与实例隔离修复（2026-10-24）

- 目的/范围：承接M32，管理员真实r3在启动返回3310891009/0xc5583001，start.log为profiles already running；snapshot_executed=false，本次业务/模型0。Agent54acfbb，产品与冻结性能规范不变；原失败全部保留。
- 原因边界：已证实默认WprApp状态冲突，未证实旧超时遗留来源。工具上下文System32/ADK状态、logman和xperf未发现活动记录，不作为管理员全局结论，也不据版本差异归因。
- 修复/验证：r4固定System32 WPR、status/start/stop同末尾专用实例参数，管理员侧额外只读记录默认实例与ETW列表，不全局取消。run_python.py调用test_disk_trace_driver_r4.py十测试通过（原六项加四项实例/防误停/错误码回归）；disk_trace_probe_admin_r4.py --validate-only退出0，专用实例只读状态未记录。均无模型/业务请求，真实r4未运行。
- 结论/影响：仅临时仪器已修并离线验证，不能宣称真实启动或性能通过。7份冻结摘要保持，40/49、原10%及线上/09未完成；新模型0，累计应用观察574不变、账单unknown。不自动重跑付费/正式矩阵、不合master。安全摘要snapshot-etw-instance-r4-summary.json，报告/计划/TODO已同步共享。


### AG06-M34：零丢失ETW分析及两组固定资源/驱动对照（2026-10-24）

- 目的/版本：承接M33，Agent6d5751a、Phone e65a7b8、原476935d隔离候选产品。管理员r4真实采集start/snapshot/stop/严格校验均0，ETL23855104字节、零丢事件/缓冲；旧失败保留。
- 数据/命令：真实110快照，100诊断样本P95 44.107ms、提交29.8163ms、复制0.0942ms；xperf严格diskio/原始DiskIo/tracestats/hardfault分析均0，analyze_disk_trace_r4.py为0。外层启动/返回3.793秒窗口8115读写事件，分页读143630336字节，其中WSL120832000；374次刷新P95 2.377ms/最大8.327ms。未保留逐请求绝对时间，不能一一绑定COMMIT；不同P95不相加。
- 对照一：loop_lifecycle_probe_r1.py固定新建/常驻/常驻/新建循环ABBA，各10+100/C5，原save/commit/load不变，四子退出0；操作P95 63.8053/50.6089/72.3195/42.4529ms，无稳定改善，未改正式驱动。
- 对照二：owned_idle_db_probe_r1.py先核目标13326与闲置13336无其他连接，仅本任务13336运行/停止/停止/运行ABBA，各3秒过渡/10+100/C5、四子0；操作P95 38.8228/41.1569/42.3873/59.5439ms，无一致改善。finally恢复原容器，SQL核1/1/logbin/延迟0；共享及其他任务服务未变。
- 结论/影响：本轮990真实保存回读=900诊断样本+90预热，全部模型0、正式信用0；原累计应用574保持。已证实MySQL提交等待与同窗口WSL分页活动，尚无可靠性能修复；两组否定结果完整保留，不追加试验求通过。7份冻结字节未变、原10%/40/49/线上与09未完成，不自动付费或合master。下一步需用户可安排低干扰窗口进行预先固定对照，不设内存最低门槛、不擅改全局WSL或暂停其他任务。安全摘要snapshot-etw-analysis-r4-summary.json；未完成新正式局部/在线测量。


### AG06-M35：关闭闲置应用后的固定零模型配对诊断（2026-10-24）

- 目的：用户已关闭闲置应用，检验当前同窗口候选/控制是否仍触发快照原两批10%退化；不拼历史样本，不宣称因果唯一。
- 版本/控制：文档064772c、产品候选476935d/对照068c5e2、Phone e65a7b8，原分段探针、同MySQL13326、持久化1/1/log_bin=1/延迟0；C5/单节点，预先固定AB/BA/AB、每组10+100，总660条保存回读，无内存阈值。
- 命令/结果：run_python.py调用quiet_window_probe_r1.py，主与六子均0；600测量/60预热、回读全成功、模型0。三对P95(ms)39.2943→39.4062（+0.2848%）、44.0657→45.9946（+4.3773%）、55.7245→46.4232（-16.6916%）。原门槛没有触发；原始摘要、分母与冻结7文件由close_quiet_window_r1.py重算核对。
- 边界：提交P95仍30—44ms上下变化，候选复制<0.1ms；宿主累计硬缺页读取含映射文件，不能和历史ETW分页文件字节直比。没有反转干预，不能证明环境是唯一根因或产品已修复。原正式失败不改判、正式信用0、40/49/08.2/线上/09未完成保持，累计应用观察574保持。
- 影响：本轮定向未复现，停止重复同类诊断；下一阶段需另行冻结并执行原18格/原10%的零模型正式局部复验。此次未扩矩阵、无付费调用、无合并；报告、摘要、计划和TODO同步项目共享。


### AG06-M36：新冻结正式零模型局部复验LR2

- 目的/授权：用户要求重新冻结后按原18格和快照原10%门槛复验，不运行付费矩阵，合master另问。
- 输入：ae032ea/e65a7b8候选，068c5e2/1dd17b0控制，新冻结3268f390；原C1/C5/C20×3批×双边、10/100与投影1000次×100批，JDK/JAR、MySQL8.0.44/1-1/logbin、Spring128/512MiB和池16/2保持。
- 命令：run_python.py调用launch_local_recheck_r2.py，子入口run_local_matrix_recheck_r2.py --execute；原生退出4；audit_local_recheck_r2.py只读核查0，close_local_recheck_r2.py核冻结/共享。
- 实际结果：12/18格、未运行6，局部受阻，原门槛触发；阻塞项并发5、8节点快照：第1批38.4318→47.1323ms（+22.6388%）、第3批41.5179→58.0962ms（+39.9305%）。快照正式3600、预热360；投影正式3600000次、预热360000；恢复正式1200、预热120，另前置2条。全部实际比值见LR2报告，原分母保留不拼旧轮。
- 绝对/安全：恢复最大P95 69.5610ms、投影单次最大P95 0.3780ms；前后严格等价、活体回执/唯一SQL/零副作用完整，模型/工具0，累计应用观察574保持。
- 结论：AG06为40/49，线上/最终未完成；历史失败不改判，本轮没有产品补丁，不能把环境窗口结果当成唯一因果证明。报告/计划/TODO/安全摘要已同步；无付费或合并。


### AG06-M37：8节点写入与提交有限零模型定位（2026-10-24）

- 目的：针对LR2的C5八节点两批退化区分复制/JSON、线程/连接池和真实提交等待，避免盲目整轮重跑。
- 版本及控制：开发ef2f3b3/e65a7b8；实际同LR2隔离候选ae032ea与对照068c5e2，产品与476935d一致；同13326、C5、1→4→8节点、每种10+100、持久化1/1/1、组提交延迟0，原10%两批规则不变。分段及服务端查询引入开销，只作诊断。
- 命令与规模：同run_python.py入口依次snapshot_eight_probe_r1.py（AB/BA/AB、1980保存回读）、snapshot_eight_server_r1.py（固定control→candidate、660）、snapshot_eight_wait_capability.py（只读、快照0）及snapshot_eight_audit_r1.py（只审原文件）。均退出0，8子进程退出0；总240预热+2400测量=2640，8节点80预热+800测量。
- 实测：三对8节点P95为39.1645→39.4908、43.5802→41.8079、42.6704→68.8270ms（+0.8332%/-4.0668%/+61.2992%）。实际绑定均1830字节、规范化摘要相同。最慢组五条慢请求COMMIT占86%—92%；复制约0.17ms、JSON约0.06ms。另一配对客户端提交P95为30.6140/30.8571ms，服务端29.992845/30.118250ms，逐请求内部占比中位97.5594%/97.6806%。不把不同组P95相加或不同轮请求当同次。
- 结论：本轮所测COMMIT主要在MySQL内部；等待消费者关闭，具体日志同步/锁/宿主根因仍未证实。未做产品补丁、未改共享配置/持久化，没有“修复后通过”证据；历史独占库/ETW不能唯一归因当前请求。当前固定诊断不触发两批规则也不改判LR2。AG06仍40/49，原10%保留，完整局部/线上/最终未完成，本轮真实模型0，无新在线测量、不自动整轮/付费、不合master。安全报告：docs/verification/ag06-latency-resources/ag06-08/snapshot-eight-diagnosis-r1.md。


### AG06-M38：独占数据库窗口的8节点COMMIT内部等待（2026-10-24）

- 目的：将E8的服务端提交耗时进一步绑定到同次等待，核日志同步/组提交假设。起点Agent0c0ec53/Phonee65a7b8，实际LR2隔离候选ae032ea/对照068c5e2，产品与476935d一致。
- 控制：本任务独占13336，与正式13326版本/表结构/关键持久化一致但实例和数据不同；C5，固定单条8节点冒烟，再控制→候选各1/4/8节点10+100，总661。原10%两批标准不变，观测开关暂开后逐项恢复，持久化1/1/1/延迟0未改。
- 命令：run_python.py入口运行preflight_eight_waits_r1/r2/r3（1/1/0，误表名/Daemon分类修正，快照0）、prepare_eight_waits_r1（0）、run_eight_waits_r1（父子0）、audit_eight_waits_r1（0）。1+60预热+600测量=661真实保存回读，221同次提交事件（1+20+200）。全连接增量1/5/5与worker创建数相等，其他客户端0。
- 实测：控制/候选COMMIT客户端P95 41.8416/41.1326ms，服务端41.083448/40.469144ms；逐请求内部占比中位97.5897%/97.8358%，直接binlog等待占服务端77.4771%/80.0130%。候选44.452655ms提交的两次COND_done合计44.374021ms；主要事件为日志sync、COND_done、LOCK_log及LOCK_sync。两版实际测量JSON1830字节且规范化摘要相同。额外查询下整操作P9597.5911/57.7419ms不可作产品收益。
- 结论：主要等待机制已定位且两版均有；原正式候选两批差异的唯一原因、底层IO/调度来源仍未证实。容器OOM/CPU限流/Linux换页增量0不排除宿主影响。未改产品、未降低持久化、未做修复后复验；原LR2及线上失败不改判，40/49、原10%、剩余必需验收保持。本轮模型0，未完成新正式局部或在线测量，不自动整轮/付费、不合master。公开报告docs/verification/ag06-latency-resources/ag06-08/snapshot-eight-exclusive-waits-r1.md。


### AG06-M39：具体COMMIT与内核I/O、调度的有限关联（2026-10-24）

- 目的/版本：起点f8cab4c/e65a7b8，实际同LR2隔离候选ae032ea/批准对照068c5e2，产品与476935d一致；区分磁盘/文件系统阻塞、CPU排队、日志锁。
- 控制与规模：本任务13336，原持久化1/1/1、延迟0、原10%不变。r1控制/候选各8节点C5、10+100共220；修复PID后r2仅候选110，总330（30预热/300测量）。每组独立追踪最多20秒、256KiB/CPU，网络关闭临时采集器；连接增量5匹配每worker，不设空闲内存门槛。
- 命令与首次失败：run_python.py运行prepare/run_commit_os_r1（0/0，但事后目标同步/调度缺失，关联无效）；PID零快照自测确认Docker与内核PID不同；prepare/run_commit_os_r2（0/原生4），110回读及事件捕获全过但跨系统时钟偏移超过2ms。原失败不改判。修正为已忽略SIGPIPE的res=1事件精确映射，未改处理器；采集器要求目标事件实际出现。微包安装尝试1且未安装包，自身零快照fsync映射验证通过。
- 离线证据：count_commit_os_sync/analyze_commit_os_r2均0，无新增快照。64次同线程同步按事件顺序、fd、完整计数和单次差≤0.5ms逐一匹配，最大差0.043255ms；仅最后清理提交单列。最慢42.003ms同步含D等待41.799ms、CPU可运行排队0.042ms；64次D占比中位98.9286%，同步P9523.164ms、可运行排队P950.042ms。原样本整个COMMIT117.149672ms另含日志锁33.202115ms，剩余部分未知不抹除。
- 结论/影响：同步I/O/文件系统等待已关联，CPU排队不是所测慢同步主因。两库不同volume共用ext4设备8:64，独占数据库连接不等于独占存储；同设备flush重叠仍不证明具体宿主/其他容器责任。未做产品补丁或修复后性能通过，原10%/LR2/线上失败与40/49保持。本轮模型0，未完成新正式局部/在线测量，不自动整轮/付费、不合master。配置恢复、临时采集器/追踪实例清理、全文冻结核对后共享报告snapshot-commit-os-correlation-r1.md。


### AG06-M40：保持持久化的有限存储路径对照（2026-10-24）

- 目的/版本：起点d9b3bc9/e65a7b8，同LR2隔离候选、产品与476935d一致；检验私有文件系统路径和ext4同步批处理是否改善慢COMMIT。
- 控制/规模：同8.0.44镜像、新临时13346、2CPU/512MiB、1/1/1持久化、双写ON、组延迟0；A共享ext4专有目录、B私有1GiB direct-I/O loop ext4默认批处理15000、C同B仅批处理0，均ordered/barrier。固定A/B/C/C/B/A、C5、每组10+100，共660（60预热/600测量），另2个已提交标记进程崩溃恢复；不设空闲内存门槛。B/C仍同sde及同物理盘，不等于独立存储。
- 命令/首次失败：run_python.py运行run_storage_path_r1原生4（外层1），1-A110成功后WSL同源挂载两条导致守卫失败；fix_storage_mount_guard正反例及15000→0→15000真实校验0；r2只续剩余550退出0，首组worker/输入/配置未改且不重跑。analyze离线两次1（路径斜杠、样本ID长度字节校验）修正后0，没有追加快照。cleanup 0。
- 结果：A快照P9595.9857/103.7072ms，B116.9769/128.7309ms，C150.2415/193.0616ms；B/A+21.8691%/+24.1292%，C/B+28.4369%/+49.9730%。提交仍主导：各组客户端COMMIT P9575.5296/92.1284/112.6062/166.3600/112.6078/87.0423ms；两条路径进程崩溃回读2/2；660完整回读、13变量、逐样本字节/摘要一致、外来连接0。每组未过滤慢样本，不把P95相加。
- 结论/影响：两项拟议调整无改善，不迁移正式库、不修改共享挂载，无产品性能修复。A/B引入loop和新文件系统、初次组INSERT有冷热差异，B/C同路径仍顺序有限样本，不能唯一归因或宣称统计显著。临时库/挂载/loop/数据清理，移除462200KiB已分配空间，无APK；宿主VHDX不压缩。本轮模型0、未完成新正式局部/在线测量，原10%、LR2/线上失败、40/49保持；不自动整轮或付费，不合master。报告snapshot-durable-storage-path-r1.md。


### AG06-M41：共享底层、虚拟磁盘与宿主I/O有限定位（2026-10-24）

- 目的/版本：起点cf30a17/e65a7b8，实际LR2隔离候选、产品与476935d一致；区分文件系统、虚拟盘与宿主落盘成本，原10%不变。
- 控制/规模：本任务13336、持久化1/1/1/延迟0、8节点C5、先110内核+只读计数，再为逐刷新缺口登记110宿主ETW联合；总220=20预热+200测量，模型0。独立内核实例20秒/256KiB每CPU、宿主32MiB缓冲/固定WPR实例；无共享磁盘设置改动或其他服务停止。
- 首失败/修复/命令：r1 PowerShell无BOM解析失败在发请求前停止0快照，观测恢复；BOM与实际单次计数修复0；run_host_io_r2为0。联合采集器10项离线门控与配置解析0，UAC管理员入口实际0，start/业务/stop/验证0、ETL22282240字节、零丢失。离线SCSI粗键1后补完整命令，联合2歧义请求保留排除；IRP时间1条54微秒差异保留排除，整数微秒重核0，未重放业务。
- 实测：两组快照诊断P9564.9463/63.7577ms，不作生产收益；65/69次binlog同步按同线程顺序/计数/≤0.5ms差关联。联合虚拟刷新372条P954.310ms、普通写605条P950.354ms、jbd2 163事务P957.675ms。宿主0.958142秒COMMIT窗361刷新P502.126/P952.284/最大4.364ms，并集756.707ms；VHD普通写582次P950.081ms，分页读约12.16MB但非已证根因。最慢17.664ms binlog同步内CPU排队0.049ms，物理刷新重叠在三种对齐下15.219/15.642/15.778ms；完整COMMIT50.390ms其余部分不冒称已解释。
- 边界：跨系统观测不确定1.057436ms≤原2ms，320条双向唯一时间一致刷新对的时长差P950.244ms；没有跨层共同ID，不声称唯一因果身份。物理刷新含Windows存储栈/设备，不能归责某个应用或说硬件故障；没有证明原控制/候选额外退化。已定位实际持久化刷新成本，无产品性能补丁、未完成新正式局部/在线测量。
- 影响/清理：原40/49、10%、LR2/线上失败保持。观测逐项恢复、任务锁释放、临时容器/内核实例清理、管理员stop及入口0；22.3MB联合ETL保留供离线分析，无APK，无付费/整轮/合master。报告snapshot-host-virtual-io-r1.md；下一干预须专属实例保留持久化，不凭读写均值减刷新或改共享盘。


### AG06-M42：快照单提交与O_DIRECT有限对照（2026-10-24）

目的：检查可消除重复刷新；起点53687a8/e65a7b8，同候选8节点C5、每组10+100，固定fsync/O_DIRECT/O_DIRECT/fsync，总440回读、2崩溃标记、模型0。只新建13346专属实例，同镜像/512MiB/2CPU、持久化1/1/1、双写ON、组延迟0，正式原10%保持。执行run_flush_chain_r1/r2，经run_python.py；首组r1在110回读后fd身份守卫失败原生4/外层1，修正读取属主后仅完成剩余330、退出0，首组卷已删除故不拼同卷ABBA。5项离线守卫0、分析首载荷长度假设失败1，改为同编号跨组严格核对后0。

四组完整操作P95依次64.1494/61.3335/251.8647/71.7587ms；逐请求一次INSERT/COMMIT。最慢O_DIRECT组数据/redo fsync151/87少于后续fsync186/113，binlog同步P95却72.3006对18.7503ms，不支持减少次数就能解决长尾。两种模式崩溃标记2/2，仅进程崩溃非断电证明。未证实可安全消除的重复刷新，未改产品或部署参数；原失败保持、AG06仍40/49。清理新容器与两个独有卷，其他任务不改。报告：[重复刷新核查](../verification/ag06-latency-resources/ag06-08/snapshot-flush-chain-r1.md)。


### AG06-M43：直接同步与组提交等待双边拆分（2026-10-24—25）

目的：先重算已有400条双边同次提交，再补控制/候选/候选/控制各8节点C5、10+100，总440回读、模型0。起点ab10102/e65a7b8，同原隔离源码及13336，不改1/1/1、双写、fsync与组延迟0；871份Python源摘要各组前后核对。run_commit_wait_pairs_r1首组110后跨计时器包含断言失败（原生4/外层1），r2按WAIT自己的时钟修复，只跑原剩余330、退出0。MySQL等待CYCLE与语句NANOSECOND不能仅凭皮秒单位对齐，原失败保留，不拟合偏移；5/7/8项守卫、离线分析及最终恢复核验均0。

四组完整操作P95为49.6196/52.2178/55.4829/53.2801ms，本轮两对+5.2362%/+4.1344%，非正式放行。直接同步P95为11.8838/12.0446/15.8792/12.1294ms，候选LOCK_log均值多0.5606/1.0870ms；各组最长组等待36—45ms，自身同步0，与其他线程同步重叠约67%—85%，缺共享组ID故不证明同组因果。原LR2两批超10%无同次等待不能回填根因。持久化/观测恢复，其他任务不改，无产品修复，40/49及原10%保持。报告：[同步与组等待](../verification/ag06-latency-resources/ag06-08/snapshot-group-wait-r1.md)。


### AG06-M44：请求到达节奏的有限因果干预（2026-10-25）

目的：验证到达节奏是否导致候选组锁差异。起点5876adb/e65a7b8，固定原隔离两版、专用13336、C5/8节点，四组控制/候选/候选/控制各10+100，总440保存回读、模型0。每五请求一波，cluster同时释放与spread固定4ms间隔，测量每组10个交错成对波、每模式50条；预算/种子/判据先冻结。门3项自测、编译、run_arrival_causality_r1与恢复核验均0；分析脚本均0。

实际服务端跨度差15.665/15.764/15.746/15.673ms均满足8ms；组等待均值下降9.078/5.682/1.667/5.954ms，但LOCK_log均值全部上升，直接binlog同步事件从各20/50增加到39/32/32/36。COMMIT均值变化−0.582/+1.124/+6.931/+2.734ms，人工门等待增加，完整操作均值全部上升；不将门延迟当生产优化。旧E8GD400条离线自然到达中位间隔5.899/6.362/7.231/5.574ms，不支持候选更密。实际主键/页状态等因素尚未严格等同，仅后续假设，原正式原因未证实，无产品补丁。保持1/1/1、双写ON、fsync/组延迟0，观测恢复，原10%与40/49不变。报告：[到达节奏因果报告](../verification/ag06-latency-resources/ag06-08/snapshot-arrival-causality-r1.md)。


### AG06-M45：提交输入与表状态零请求审计（2026-10-25）

目的：承接到达节奏实验，检查两版是否实际写入不同SQL或载荷。起点3c0917e/e65a7b8，原隔离源及7份冻结不变；固定合成ID/时间，在独立进程经真实store及SQLAlchemy2.0.39 MySQL绑定器离线构造110×2，SQL/全部绑定逐条相同。snapshot_bind_audit_worker两次和audit_snapshot_table_readonly退出均0；新增快照0、模型0，模拟事务不计真实提交。13336表只有run_id主键、48行既有数据、诊断前缀残留0；保持1/1/1、双写ON、fsync及组延迟0，ROW/FULL binlog。随机主键/updated_at与物理页状态仍是未控制因素，不认定根因、不豁免原10%。无产品修复，40/49及原失败保持。报告：[输入审计](../verification/ag06-latency-resources/ag06-08/snapshot-input-audit-r1.md)。


### AG06-M46：同窗混合源码与同源码校准（2026-10-25）

目的：缩小串行对照的时间窗混淆。起点556ddcc/e65a7b8，固定真实双边隔离源和13336，四块左右control/control、control/candidate、candidate/control、control/control；每块22波×5=110，左右2/3交替、池各3，固定ID/时间/种子，最多440（40预热+400测量），模型0。run_mixed_source_window及八子/恢复核验均0，4项协议测试与编译0，离线分析0。完整真实绑定按编号跨块相同，每块语句同域重叠20/20，连接增量6，无残留/外来客户端。

两次候选−控制逐波COMMIT均值差−0.0758/−0.3181ms，未重复额外延迟；同源码前后COMMIT约20→31ms，尾部完整操作P95约39—42→74—84ms，支持共同窗口因素较大。混合负载相互影响、每版实际2/3并发，不能替代独占C5或排除所有产品因果；不以AA扣减门槛、不把本轮P95套原判定。原两批超10%及40/49保持，持久化1/1/1、双写ON、fsync、组延迟0和全部观测/锁恢复，无产品补丁。报告：[同窗对照](../verification/ag06-latency-resources/ag06-08/snapshot-mixed-source-window-r1.md)。


### AG06-M47：宿主自然窗口与采集尾段修复（2026-10-25）

目的：核查已见他人容器重启重叠与共同波动，保持固定双源/ID/时间/13336/持久化。起点fc3e8ca/e65a7b8，四块各110，合计440（40预热/400测量），模型0。r1 PDH100ms无效负分母前置失败，业务0；r2改为1.05秒并通过6样本预检后仅跑原440预算。run_host_common_window_r2.py及八worker/恢复/业务分析均0；窗口13.650秒未匹配start/oom，四块同窗20/20、绑定相同。候选−控制逐波COMMIT均值差−2.6257/+0.2969ms，没有稳定惩罚，亦未消除共同波动。

宿主62样本、查询均值8.413ms/最大16.274ms；末块覆盖65.9077%导致首次覆盖断言失败，修订分析仍标partial，不补值。r3修复诊断收尾红1、绿2项0，被动真实4样本覆盖终点0，新增业务0，不能回填旧尾段。不宣称宿主根因或产品修复。原10%及40/49保持，本夜累计1320保存回读预算已用完；后续仅零业务分析/准备。报告：[宿主窗口](../verification/ag06-latency-resources/ag06-08/snapshot-host-common-window-r1.md)。


### AG06-M48：快照工作器零业务导入资源审计（2026-10-25）

目的：区分候选特有重型依赖与双方共有导入开销。起点034f3d6，沿control068c5e2/candidate ae032ea隔离源，871源前后核验，当前local驱动/探针摘要固定；两个串行新进程各限30秒，不重试。run_import_resource_audit.py及两子进程均0；子进程无凭据、禁止连接/DNS/子进程，不创建数据库或业务对象，模型/快照0。最终RSS73.016/73.285MiB、private55.305/55.398MiB，模块602/603，线程7/7、句柄175/175；所查torch/tensorflow/transformers/openai/langchain/langgraph均未加载。

不支持此次导入序列中的候选特有重型模型库假设；共同导入RSS增长约51.5MiB，不能据此解释宿主波动。固定顺序受OS缓存影响，单次耗时不能称性能收益；未运行完整worker、DB连接或采样循环，不外推峰值，无产品修改。原10%与40/49保持。报告：[导入资源](../verification/ag06-latency-resources/ag06-08/import-resource-audit-r1.md)。


## M49：E8SC同次COMMIT批末取证与socket计时补全（2026-10-25）

目的：消除旧采集器每次提交后的三次诊断SQL干预，完整关联单版本C5/8节点的客户端、提交及选定等待，区分发送、组等待与未知耗时。控制变量：隔离control068c5e2/candidate ae032ea、专属13336、固定合成ID/时间/完整SQL绑定、五连接、持久化1/1/1/双写ON/fsync/延迟0；原10%不改。

规模与版本：r1许可5实际0（Windows管道被误拦）；修复r2 250回读含10冒烟/40预热/200测量，但直接send NULL导致归因不完整；新增socket计时r3首5成功但范围守卫错误，原失败保留；r4仅继续125、首5离线复用，目标COMMIT完整。实际新380、许可385≤总500，旧夜间1320不重置，模型0；不同采集版本不拼正式结果。

命令：run_python.py运行run_same_commit.py/r2.py/r3.py/r4.py，原生4/0/4/0；版本化完整性测试与零业务网络测试见独立报告；离线analyze_same_commit_r4.py首版KeyError1、修复0，无新请求。

关键结果：r2两对P95差+0.125%/−6.285%（计时归因不完整）；r4单对P95 46.0586→57.0898ms、+23.9504%，服务端均值差4.406ms主要组条件+2.331ms，send均值约0.051ms。候选慢样本刷新队列后到首binlog写前空档19.7185/14.2751ms；官方8.0.44源码该区域包含ha_flush_logs等，但未证实具体I/O或调度原因。持久化/观测/锁/诊断行恢复，其他任务不变。

结论及影响：修复诊断器，不对产品臆测加间隔或减持久化；原正式10%失败/40/49不变，不能凭单对诊断放行或重跑付费。报告docs/verification/ag06-latency-resources/ag06-08/same-commit-bounded-diagnosis-r1.md；原始.runtime/acceptance/ag06-latency-resources/ag06-08/same-commit-r1至r4。


## M50：E8SF刷新前段源码与观测范围核查（2026-10-25）

目的：解释E8SC刷新队列后/首binlog写前的未归因区间。固定MySQL8.0.44官方tag，读取6份源码和原r4驱动；只在专属13336做最多2条元数据SELECT，命令为run_python.py运行flush-source-audit-r1/read_capability.py，退出0。新增模型/业务/快照0，不改变旧样本、仪器、持久化或服务。

结果：源码支持redo后台刷新/用户等待路径；Linux os_event直接pthread条件等待，原采集仅五业务线程而未覆盖后台线程。当前log_writer_threads=1、持久化1/1/1/ON/fsync/0；线程查询名称缺_thread后缀返回空，该项未核，不能称线程不存在。旧窗口具体分支、LSN因果和慢段分解仍未证实。

影响：下一次真实采样前须先建立正确后台线程及等待观测能力，不追加同类采样、不改产品；原40/49/10%与正式失败保持。此为源码/能力诊断，不是在线性能复验。报告docs/verification/ag06-latency-resources/ag06-08/flush-source-audit-r1.md及摘要列安全证据与源码SHA。


M50补充E8SF-02：另预登记一次正确名称SELECT，四后台线程及OS_ID完整，INSTRUMENTED/HISTORY均YES；read_thread_capability.py退出0，新增快照/模型0。原错误过滤保留，只补当前能力，不证明历史因果或内核探针就绪，不继续重复轮询。


M50补充E8SF-03：本专属MySQL运行路径的只读ELF复制及静态解析，模型/业务/快照0；默认身份路径读取空，属主readlink及docker cp退出0，map_probe_offsets.py退出0。发现ha_flush_logs/log_buffer_flush_to_disk/log_write_up_to有效动态符号和唯一可执行段映射；无.symtab/.debug节，内部静态目标未找到动态符号。log_flusher为线程循环入口，不当单次刷盘。仅证明静态前置，不证明运行探针、LSN参数或因果；旧性能结果不改判。详细命令/摘要及局限见同一E8SF报告。


## M51：E8SF-04零业务uprobes机制自测（2026-10-25）

目的：确认公开函数入口/返回/参数的内核探针能力，未采集MySQL或快照。固定自有无网络只读容器、私有libc副本、三次usleep(1000/2000/3000)、两探针、15秒内限；全部Docker命令在uprobes-selftest-r1/r2的plan.json。r1文本追加打开控制文件EINVAL，内层1、实际调用0；r2原始描述符写法后内层0，三次调用6/6事件、同PID/参数正确/返回0、零丢失。外层只保存内层结果，不将包装器0当r1通过。

守卫1正5反及写法短写拒绝核查通过；两轮专属定义/实例/容器移除。新模型/业务/快照0，原385许可/380实际及本夜1700不变。当前只证明首整数参数的限定机制，MySQL第二64位LSN、第三参数、并发和因果未验证；原正式10%失败/40/49保持，不自动部署或新增快照。报告docs/verification/ag06-latency-resources/ag06-08/uprobes-selftest-r1.md及摘要。


M51补充E8SF-05：一次五线程各一无效fd的posix_fadvise合成调用，补第二64位参数与第三参数及线程交错关联；独有libc/内核实例，参数最高4611686018427387921逐值准确，10/10事件、返回均9、零丢失，容器0，清理完成。命令及固定输入在uprobes-arguments-r1/plan.json；1正5反守卫通过。新真实模型/快照0，新合成5（两项累计8），不计业务性能或抵扣快照额度。MySQL实际调用/LSN因果仍未知，原40/49和10%失败保持。


## M52：E8SF-06实际ELF的redo参数与内部尾跳（2026-10-25）

目的：核对C++返回类型是否导致参数挪位，防止后续误读LSN。固定已保存MySQL8.0.44 ELF/SHA及对应tag的6份头文件；任务.runtime独立安装capstone5.0.3，disassemble.py完整解码三函数405字节、共同跳转分析退出0，无目标执行/模型/业务/快照/合成调用。

结果：log_buffer_flush_to_disk直接跳内部0x16c72c0，绕过公开log_write_up_to；实际调用点/入口支持RDI对象、RSI目标LSN、DL刷新标志，未见隐藏返回缓冲挪位。内部文件偏移19690176只对固定二进制有效；96字节前缀仅92字节完整指令，未冒称完整函数体。公开符号存在不等于覆盖真实调用路径。

影响：修正未来探针选点依据，不将公开入口漏事件判无redo等待；未证明实际探针、尾调用返回或LSN/fsync因果，无产品补丁。原40/49/10%失败及115未分配不变。报告docs/verification/ag06-latency-resources/ag06-08/redo-abi-audit-r1.md及摘要；原始redo-abi-audit-r1。


### M52补充 E8SF-07：一次私有尾调用返回配对

目的：验证E8SF-06发现的实际尾跳路径所需返回探针配对能力。起点63f1deb；输入/限额在uprobes-tailcall-r1/plan.json冻结：一次调用、四事件、15/35秒、禁止重试。使用自有无网络只读临时容器、私有libc副本，外层入口改为尾跳无效fd的posix_fadvise，未改MySQL或共享库。运行命令为该目录run_once.py，退出0；TID820665四事件顺序完整、同一最终返回地址、第二参数281474976710667与第三参数1准确、返回9、丢失0，定义/实例/容器已清理。1正6反守卫通过。原始证据.runtime/acceptance/ag06-latency-resources/ag06-08/uprobes-tailcall-r1，报告redo-abi-audit-r1的E8SF-07节及摘要保存代码/结果SHA。仅证明简单尾跳机制，不是MySQL根因；真实目标inode/挂载隔离、LSN关联及扰动仍待。合成累计9、新模型/业务/快照0，夜间实际1700与余115未安排、40/49/10%失败保持，不自动部署/重采样。


## M53：E8TP 私有目标、完成 LSN 静态证据与有界真实冒烟（2026-10-25）

目的：补全C5/8节点慢COMMIT的目标隔离与同次持久化进度依据。固定8.0.44 ELF、原候选ae032ea/对照068c5e2、1/1/1/ON/fsync/组延迟0，最多25=5冒烟+四块5，无预热/重试，模型0。新建专属私有二进制卷实例；旧实例与其他任务不改。完成LSN发布后指令及等待者读取同字段的静态证据固定于progress-proof.json，不猜C++布局。

实际命令为run_python.py运行redo-target-r1/run_capture.py，外层退出1、总状态failed。前置6正37反通过；首块候选5次保存回读/目标COMMIT通过，宿主及P_S完整，但内核事件0，missing_functions停止后20。只给诊断观察，无对照不能计算版本退化。当前实际5/25，模型0；旧40/49/10%正式失败不改判。自有探针/实例/两卷已清理。

新故障控制核查仅两条自身marker和一次getpid，退出0：proc PID856813而内核marker PID883491，证明Docker host视图仍是嵌套PID命名空间，原全内核隔离判断撤回。新增collector_r2/guards_r2在业务前拒绝错配，2正23反及实际坏记录拒绝通过，独有快照测试0；未在MySQL真实复验。WSL根诊断入口明确要求管理员运行wsl.exe，当前受实际OS权限阻塞。静态证据不等于运行LSN归因，无产品补丁，不自动追加或挪用剩余20。

原始：.runtime/acceptance/ag06-latency-resources/ag06-08/redo-target-r1；版本变化、命令/退出码、完整性、预算与五维结果见docs/verification/ag06-latency-resources/ag06-08/redo-target-execution-r1.md。原失败保留，全部20冻结规格及r1采集输入未改。


### M53补充：根调试入口超时的离线解释与映射守卫

2026-10-25用户管理员执行输出实际包含根命名空间及logout；保留客户端timeout/exit=null。新root_transport判定与真实输出回归6项通过，映射守卫1正12反通过，root-map-isolated运行8测试方法退出0。所有测试均离线，新增模型/数据库/快照0；真实目标映射尚未完成，单进程两marker验证已固定范围、等待OS UAC，不重复真实业务。原5/25及40/49/10%失败保持。输入、命令和证据详见redo-target-execution-r1.md的E8TP-01R节及redo-target-r1/root-map-preflight.json。


M53补充实际结果：管理员root_map_admin.py一次执行，局部881221/内核908624经根NSpid四层链、前后tick和两marker对应；0丢失，自有观察者退出0/清理完成，调试客户端超时保留。新增marker2、业务/模型/数据库0。独立线程翻译1正8反、隔离目录退出0及真实单观察者离线重放通过；未在MySQL验证，不计正式性能通过。新25轮次需要旧20重分配加5的明确批准，当前仅草案。


## M54：E8RM 根PID接入后的C5/8节点有界冒烟（2026-10-25）

目的：修复嵌套PID过滤后，证明真实目标隔离并关联COMMIT内部redo完成进度。范围和控制：新批准25上限，原固定候选ae032ea/对照068c5e2及固定8节点/5并发，无预热，持久化1/1/1、双写ON/fsync/组延迟0不变，原10%不变。实际仅候选冒烟5，后四块20因首失败未运行。

命令：管理员通过run_python.py执行redo-target-mapped-r2/capture_admin.py（均位于.runtime/acceptance/ag06-latency-resources/及ag06-08/）；协调器4。真实保存回读5/5、COMMIT5/5；根扫描423、完整44线程、选定9线程，零丢失661内核事件，原始104994字节。首错误unparsed_line保留；r3只离线修复syscall实际渲染，格式与部分证据4方法及解析2正11反隔离复验通过；原文件仍因尾部一次发布缺失拒绝，outer为0，未完成有效在线对照测量。

部分证据：内部调用18.171ms关联同后台前序12.238ms同步及覆盖目标的5.579ms同步；另一调用6.138ms对应已提前开始的6.328ms同步。只解释这两次完整调用的区间/LSN关系，不推断产品版本原因，不以单块5样本43.6637—50.1741ms替代正式性能。无产品补丁，原40/49及10%失败保持。

实际累计：本轮5、有限诊断实际390/分配415，历史加总1710；模型0、无付费矩阵或整轮重跑。专属实例、两卷、定义/trace均清理，观测配置恢复。报告docs/verification/ag06-latency-resources/ag06-08/redo-target-mapped-r2.md及同名.runtime目录保留首次失败、修复和离线复验；下一步仅先解决尾窗和外层覆盖，未用20不得自动转下一轮。


## M55：E8CR 采集收尾与外层探针覆盖离线修复（2026-10-25）

目的：修复M54的尾部发布截断与outer零覆盖，未做在线测量。控制：旧固定ELF、旧661事件trace、原27执行与25外部输入保持；持久化1/1/1、双写ON/fsync/组延迟0、快照10%不改。新增真实请求/采集/数据库查询/模型均0。

静态发现：组提交函数416字节完整解码，直接构造与公开ha_flush_logs相同回调和遍历目标；新外层为实际调用前后两个p点，不是公开符号的返回探针。新收尾最多20次观察/1秒且计入原20秒，停后完整重读复核，不保证原子停录；竞态仍失败，不重开或裁尾。2个指定红断言后，13单元+3组合方法通过；独有isolated目录两命令python -X utf8 -m unittest tests.test_ag06_redo_capture -v、python -X utf8 test_integration.py -v均退出0。原trace仍分别被旧完整性门控与新外层门控拒绝。

版本影响：仅新诊断模块/入口与测试，无产品性能补丁。实际MySQL新调用点覆盖和观察开销未测，不能将离线修复当原40/49或10%通过。分配415/实际390、累计1710不变，不重分配剩20或重跑矩阵。证据：.runtime/acceptance/ag06-latency-resources/ag06-08/capture-closure-r1；报告docs/verification/ag06-latency-resources/ag06-08/capture-closure-repair-r1.md。


## AG06-M56：收尾/外层修复后唯一5次轮的真实前置验证（2026-10-25）

目的：固定C5/8节点，仅候选最多5次、预热0/重试0，验证新收尾和外层完整性。控制变量为原固定业务源ae032ea、原输入及持久化1/1/1/双写ON/fsync/组延迟0；诊断代码起点5b79da9。本轮新增预算与接入离线测试2正17反、网络2正4反、组合3方法及独有隔离副本通过；原13方法同摘要复用。首次文本复制LF/CRLF身份失败与字节修复后组合复验保留。

命令：管理员Python经.runtime/acceptance/ag06-latency-resources/run_python.py执行ag06-08/capture-closure-live-r1/capture_admin.py，仅一次，协调器退出4。规模实际保存0/模型0；前置根PID握手完成，maps枚举436/成功434，两个进程扫描中消失，visibility守卫阻塞、业务许可0。未注册MySQL探针，新真实收尾/外层与LSN链尚未验证，不算完成在线测量。全部自有资源清理与结束冻结审计通过。

结论及方案影响：需要离线完善短命进程的隔离完整性证明，不能忽略缺口或自动重试。本轮分配5实际0，总分配420/实际390、未分配80、历史保存1710；旧20/本轮5不自动重发。原40/49和快照10%失败保持，没有产品性能结论。独立报告docs/verification/ag06-latency-resources/ag06-08/capture-closure-live-r1.md；原始证据同名.runtime目录，旧结果不改判。


## AG06-M57：短命进程隔离账本与守卫离线验证（2026-10-25）

目的：在不忽略扫描缺口的前提下，补逐PID证明和失败阶段，防止计数代替完整证据。控制变量：原27/25及23/30冻结输入保持，产品/真实入口未改；只测试新离线驱动，合成进程边界，无真实业务。先指定红断言证明旧汇总不能要求逐PID证据，再测试优先实现新模块；字典复用掩盖前读的指定红失败已修复。

规模与命令：精确isolated副本`python -X utf8 -m unittest tests.test_ag06_proc_isolation -v`，14方法退出0；`python -X utf8 -m compileall -q tests`退出0。原436/434记录离线回放仍visibility。新模块逐PID一次读取、两次枚举，缺记录/重复/代次/EOF/权限/退出/共享inode均拒绝，不补扫。证据在ag06-08/process-isolation-offline-r1，详见同名独立报告。

结论：离线证据协议和守卫完成，未完成在线测量；真实隔离仍未证，未实现或部署Linux适配器。完整账本不签发业务许可，不证明枚举间不可见进程或后续全窗隔离。新增模型/数据库/快照/真实proc扫描0，账目420/390/80、历史1710保持；原10%及40/49失败不改判，不自动复采。


## AG06-M58：真实句柄接口与全窗口协议离线组合（2026-10-25）

目的：实现稳定proc目录fd读取，并规定覆盖扫描至探针停用的连续隔离证据。控制变量：产品和旧27/25、23/30冻结输入不变；本轮仅合成POSIX系统调用边界及事件，不操作真实proc/服务。新增ProcReader及全窗守卫，明确初始缺口、短暂目标共享/退出、来源/时序/序列/丢失均拒绝，不能用末态或自报完整代替真实覆盖。

规模/命令：独有isolated副本`python -X utf8 -m unittest tests.test_ag06_proc_isolation tests.test_ag06_proc_handles tests.test_ag06_isolation_window -v`，31方法（新增17、依赖14）退出0；compileall退出0。入口缺失断言及损坏maps范围/偏移的指定红绿保留。证据ag06-08/proc-handle-window-r1，完整报告同名.md。

结论：真实调用接口代码及离线协议完成，未完成在线测量，Linux实际行为和内核来源覆盖仍未验，isolation_authorized固定false。原436/434和40/49/10%失败保持。真实采集/模型/数据库/真实proc扫描0，账目420/390/80、历史1710不变；不自动采样，不影响他人任务，不合master。


## AG06-M59：Linux自有进程句柄机制及观察源前置（2026-10-25）

目的：把E8PW合成边界与首次Linux实测区分，补后续内核来源/部署隔离的可核查清单。控制变量：be09595同字节适配器，原20正式冻结输入不变，镜像sha256:2ad8e103c135c4384e236598d3f79e14fd876191f0cc739fa1116dc3364880e6，内核6.6.87.2-microsoft-standard-WSL2/Python3.12.15；无业务导入、网络、特权或宿主proc。

命令和规模：freeze-linux.json固定docker create/start argv，助手python -I -S -B /case/verify_linux.py；仅一个容器、一个助手及一个自有子进程，7断言退出0，无重试。自身/子进程真实stat/maps完整，退出后旧fd返回ESRCH，闭合EBADF、超限EFBIG、错误根拒绝及fd4→4。两项只读Docker前置退出0。删除退出0/精确CID不存在已核；首次大小写判定误报cleanup=false保留，基于原始输出修正，不重复Docker检查。

结论：Linux本机机制验证完成，不是全局隔离或在线业务测量；未完成在线性能测量。内核四通道生产者、每CPU丢失/窗口和部署实际作用域仍缺；旧436/434、40/49、10%失败保持。数据库/模型/真实快照/全局proc扫描/trace写入0，420/390/80、历史1710不变。证据ag06-08/linux-source-readiness-r1，独立报告同名.md；不自动采集或合master。


## AG06-M60：内核观察源与探针作用域有界零业务核查（2026-10-25）

目的：证实来源覆盖与真实安装范围，避免将PID输出过滤等同进程隔离。控制变量：fe607164产品/诊断源码不变，原20正式输入及collector摘要保持；对应公开源码固定427645e3，运行内核6.6.87.2、同一已有镜像。源码请求15/15、1210829字节、无重试；源码未执行。

一次受限助手命令python -I -S -B /case/read_kernel.py（完整docker argv在kernel-scope-audit-r1/runtime-freeze.json），退出0；固定9文件7读取成功、2tracefs清单路径当前容器不可见，非全内核不支持。取得build-id188d2a2794aa2492a43e3e31f49f52b480833e34、15配置键及BTF头；配置仅注释版本差异的离线hash对应成功，首次方向假设错误保留。唯一助手已清理，无探针注册/启用/全局PID扫描。

结果：8条源码证据表明tracefs按inode合格VMA安装，PID输出过滤不约束安装；perf过滤按mm且注册仍取其他mapper锁。fork/exec标准格式、共享页写及namespace多路径、每CPU三类丢失均不能由当前日志完整证明。没有运行二进制完整源码绑定或连续生产者实证，部署仍受阻；原436/434与40/49/10%不改判。未完成在线业务/性能测量，无产品补丁；模型/DB/快照0，420/390/80、历史1710不变。不自动采集/付费/整轮，不合master。独立报告ag06-08/kernel-scope-audit-r1.md，证据同名.runtime目录。


## AG06-M61：E8BT 构建身份、完整BTF与安装前机制核查（2026-10-25）

目的：补齐build-id对应二进制资料和实际类型，评估安装前隔离；未完成在线性能测量，不是性能通过。控制：原阈值/数据/持久化不变，零模型/DB/保存/全局扫描/探针。数据：1个受限Linux助手读取6050732字节BTF及前后notes，安装内核本地离线解压一次，6份小文本源码/发行资料；不重跑旧采集。

命令：运行证据build-btf-isolation-r1/run_once.py，以及python -I -B isolated/analyze_btf_r2.py。均退出0，精确CID清理确认。结果：build-id188d2a2794aa2492a43e3e31f49f52b480833e34与本机安装ELF一致，notes及BTF全文相同；135846类型、18/24候选原型。1正常夹具/4坏输入拒绝/2匿名偏移断言通过；首轮直接成员查询误差保留，r2支持匿名嵌套且纠正buffers字段，未重跑真实助手。完整构建清单/DWARF未取得，不推定源码与机器码完全等价。

结论：身份/类型缺口缩小，安装前隔离未闭合；只读挂载非inode全局不可变，memfd封印候选非映射排他保证，原436/434缺口保持。原10%/40/49失败不改，模型0，预算420/390/80、历史1710保持。详细报告docs/verification/ag06-latency-resources/ag06-08/build-btf-isolation-r1.md；未改产品/标准，不影响他人服务，不自动矩阵或合master。


## AG06-M62：E8PI2 安装前隔离协议与失败守卫（2026-10-25）

目的：补创建至安装前的严格时序与坏证据拒绝，明确六个缺原型路径候选；未完成在线/性能测量。源码：起点95cd14c，新增tests/ag06_performance/preinstall.py、tests/test_ag06_preinstall.py；原7依赖不改。控制：原20正式输入、10%门槛及持久化不变；真实保存/模型/DB/容器/扫描0。

数据与命令：本轮preinstall-contract-r1证据；隔离Python -X utf8 -m unittest tests.test_ag06_preinstall tests.test_ag06_proc_isolation tests.test_ag06_proc_handles tests.test_ag06_isolation_window -v运行40方法，compileall退出0；新9方法包括50组拒绝反例。缺模块指定红断言保留；首次Windows解码失败不计红；同时间戳排他控制先ValueError not raised，再严格早于修复复验通过。新BTF离线查询12候选11存在，旧二进制/内核未重读。

结论：离线协议闭合仍固定禁止真实安装，未实现排他后端和内核来源，不能消除原436/434扫描缺口。六路径采用外围事件和前后状态的候选矩阵，尚未做真实语义验证。原40/49及10%失败不改，预算420/390/80、历史1710保持。报告docs/verification/ag06-latency-resources/ag06-08/preinstall-contract-r1.md；不自动复采/矩阵/付费，不合master。


## AG06-M63：E8OB 自有合成目标后端与有界Linux机制验证（2026-10-25）

目的：将创建前自身约束、内容封印和异常清理实现为可运行后端，并验证真实内核拒绝路径。起点f8bd950；只新增诊断源码/测试，无产品改动。控制：固定镜像和内核build-id188d2a2794aa2492a43e3e31f49f52b480833e34，原20正式输入/10%/持久化不变；未完成在线业务/性能测量。

数据/上限：1非root受限容器、正常2自有进程、2个memfd（42/1字节）、1个RX和1个RW负例映射，助手20秒/外层30秒，重试0。命令证据owned-backend-r1/run_once.py运行python -I -S -B /case/helper.py，退出0；Docker5命令含精确CID清理确认。离线精确副本python -X utf8 -m unittest tests.test_ag06_owned_target tests.test_ag06_preinstall tests.test_ag06_isolation_window tests.test_ag06_proc_isolation tests.test_ag06_proc_handles -v：45方法通过；compileall退出0。缺模块指定中文红断言退出1保留。

结果：21个真实命名检查全通过。同UID自有子进程打开父fd路径EACCES13；封印后写、缩短、共享可写映射和fork/clone3/execve/sendmsg各EPERM1；既有RW映射阻止封印EBUSY16；正常和负例资源关闭后fd均EBADF9。封印回读15，创建前自身限制有效；不执行映射内容，不把seccomp当成全局观察源。

影响：完成自有合成目标机制的有界验证；完整mapper/mm、宿主特权、内核连续来源和真实安装范围仍未证明，live_install_allowed恒false。旧436/434缺口及40/49/10%失败不回填。模型/DB/快照/探针/全局扫描0，420/390/80及历史1710保持；无产品性能修复、无自动复采/整轮/付费或合master。报告docs/verification/ag06-latency-resources/ag06-08/owned-backend-r1.md。


## AG06-M64：E8ML 自有映射序列、原守卫关联及预算失败（2026-10-25）

目的：补同一自有inode的受控创建至释放序列及安装前守卫关联。起点f536e1f，新增owned_lifecycle及测试，原后端/guard不改；旧20正式输入/10%/持久化不变。固定同一镜像及kernel build-id188d2a2794aa2492a43e3e31f49f52b480833e34；未完成在线业务和性能测量。

数据/命令：1非root受限容器、1助手、1个40字节memfd、2RX映射（含负例），七次自身maps/stat；Python -X utf8 <owned-lifecycle-r1>/run_once.py退出0，容器5命令含精确清理。记录映射数0/0/1/2/1/1/0、别名拒绝、释放EBADF9；历史audit原样传原guard返回ledger_version，不虚构新账本。连续内核覆盖/真实安装仍false，probe安装触发0。

必须保留的失败：冻结线程读取总上限7，执行路径原后端前置1+观测7=8，E8ML-03整体失败；首次驱动未计此项，退出0不代表步骤通过。先独立报告后离线修复，新增累计预算校验；r2驱动在任何Docker动作前返回thread_read_budget，退出1是指定拒绝测试通过，不是真实复验。r1及r2输入/结果分开保存，未修改原7上限或自动重跑。

离线命令python -X utf8 -m unittest tests.test_ag06_owned_lifecycle tests.test_ag06_owned_target tests.test_ag06_preinstall tests.test_ag06_isolation_window tests.test_ag06_proc_isolation tests.test_ag06_proc_handles -v，r1 50/r2 51方法通过，compileall均0；两条指定红断言保留。结果只闭合受控序列与拒绝关联，完整mapper/mm、全窗口来源及真实作用域仍缺证。原436/434/两消失PID及40/49/10%保持，模型/DB/快照0、预算420/390/80及历史1710保持。报告docs/verification/ag06-latency-resources/ag06-08/owned-lifecycle-r1.md；未复采/矩阵/付费或合master。


## AG06-M65：E8MR 计入后端前置的27次预算及零业务复验（2026-10-25）

目的：修复E8ML累计读取漏计并按用户新授权执行独立新轮；旧8>7失败保持。起点0496e33，只新增ReadBudget及测试；固定原镜像/kernel build-id和20正式输入、10%及持久化，未完成在线业务或性能测量。

新轮分母maps7/stat7/线程8/status1/notes1/perf元数据各1/旧输入1=27。计数为当前Python审计open/listdir尝试，超额操作前拒绝，欠项结束拒绝，不是内核read syscall计数。缺模块红断言及Windows os.O_ACCMODE错误保留；跨平台访问位修正后新5/组合56方法、compileall通过；独立audit接线测试只发送合成事件，真实文件读取0，线程第9次拒绝且旧7预算仍失败。

一次Linux：1助手/1memfd40字节/2RX映射，命令Python -X utf8 <owned-lifecycle-r2>/run_once.py退出0，5条Docker命令完成清理。实际逐项计数27精确匹配；七状态0/0/1/2/1/1/0、额外别名拒绝、原guard ledger_version拒绝、关闭后0映射/EBADF9。固定kernel build-id188d2a2794aa2492a43e3e31f49f52b480833e34，容器已删除，无重试。隔离测试完整argv及输出在isolated.json，实际结果live-result.json。

结论：新轮预算及受控序列通过，完整mapper/mm与内核连续源、真实探针安装范围仍未证明，安装触发0。旧436/434/两vanished及40/49/10%不改判；模型/DB/快照/全局扫描0，420/390/80和历史1710保持。不自动复采/矩阵/付费或合master。独立报告docs/verification/ag06-latency-resources/ag06-08/owned-lifecycle-r2.md；下一步不重复七状态代替内核证据。


## AG06-M66：内核观察接口的有界零业务前置（2026-10-25）

- 目的：从此前self maps离散序列推进到尚未实测的内核接口可用性，明确连续来源/全部mapper/实际安装的证据依赖；不重跑七状态。
- 版本与控制变量：起点2f95f4b；新增observer_preflight.py及4测试，固定镜像sha256:2ad8e103c135c4384e236598d3f79e14fd876191f0cc739fa1116dc3364880e6、notes SHA d6d44cecd0bf437bb482e17bb67fffc7c1cd7b3d41daad805fd1b6fc82be2179，非root/cap0/默认seccomp/NNP/只读/无网络；原产品和20冻结标准未改。
- 数据规模与上限：1容器/1助手、4次前置读取、2次接口申请；perf disabled当前线程DUMMY一次，BPF TRACEPOINT仅加载不附着一次；0重试、0目标映射、0探针/事件/模型/DB/快照。
- 命令：python -X utf8 .runtime/acceptance/ag06-latency-resources/ag06-08/kernel-observer-preflight-r1/run_once.py；退出0表示核查完成，不表示接口可用。
- 实际结果：两个申请均-1/EPERM1，未得到fd；真实观测读取4/4，系统申请2/2，自有CID删除及不存在确认完成，Docker5命令。缺模块指定红后，离线4定向测试与隔离compileall通过；未重跑原56测试/七状态。
- 结论：当前受限环境不能提供这两个观察接口；EPERM不足以区分具体拒绝层，不能写成内核不支持。连续内核源、全部mapper与真实逐VMA安装仍受阻。下一步需要作用域可证明的观察环境/受信源，不能靠PID输出过滤或扩大权限直接放行；专属诊断内核仅为机制候选，不替代原性能环境，尚未创建。
- 证据：kernel-observer-preflight-r1/{start,red,green,isolated,runtime-freeze,live-result,docker-records}.json；方案与独立报告同名。
- 对当前方案影响：只把接口权限缺口从未测变为实测拒绝，未完成在线模型或性能测量。旧8>7/436-434/两vanished及40/49/10%失败保持，持久化1/1/1/双写ON/fsync/组延迟0不变，420/390/80及历史1710不变；不自动复采/矩阵/付费，不合master。


## AG06-M67：专属内核环境与最小权限准备（2026-10-25）

- 目的：为连续来源/全部mapper/真实逐VMA作用域准备与他人内核隔离的执行环境，不重跑M66失败接口或七状态。
- 输入与控制变量：起点2e6ca28，三份方案kernel-environment-r1/r2/r3；固定原本地镜像，产品/20标准及性能环境不变。选择TCG专属guest，宿主运行侧uid65534/cap0/NNP/默认seccomp/无网络透传；准备uid0但cap0，只写自有容器层。
- 数据规模：3自有准备容器，16Docker命令；guest/探针/模型/DB/快照0。没有性能样本。
- 命令：各轮docker create/start -a执行/case/prepare.py，完整参数与退出码在kernel-environment-r{1,2,3}/prepare-docker.json。离线python -m unittest tests.test_ag06_guest_environment；精确隔离compileall。
- 实际结果：Android派生工具不接受-machine；准备r1缺GCC前置失败，修复为BusyBox；r2继承agent用户使APT锁EACCES，修复显式准备uid0/cap0；r3 APT update180秒超时。三次失败不追认，三容器已精确删除并确认不存在。第三轮索引下载量未知且超时部分输出未存，不能记0或判200MiB门控通过；根因尚未证实。
- 开发验证：新固定启动参数守卫3定向测试/隔离编译通过，包含8类透传和权限负例、路径及镜像身份；归档函数候选离线替身超时保存partial-out/partial-error和未知字节量，通过但未实测、不回填旧输出。
- 结论与影响：环境方案/离线守卫完成，环境可用性未完成，连续源/全mapper/真实安装仍受阻。下一步是可核验的软件获取和字节预算/超时证据，不重复同一APT；guest机制不替代原性能环境及真实MySQL作用域证明。
- 报告：docs/verification/ag06-latency-resources/ag06-08/kernel-environment.md。原40/49/10%、历史失败/旧缺口和持久化1/1/1/双写ON/fsync/组延迟0保持，420/390/80及历史1710保持，未自动复采/矩阵/付费或合master。


## AG06-M68：B01会话创建正确性与可用性收尾（2026-10-25）

- 目的：修复MySQL RR首次会话创建先锁缺失行的死锁风险，不作为性能优化或性能通过。
- 控制变量：Phone原e65a7b8，稳定拟提交树1922dd106e6ad1bc84d10407afe331ce3f6a5c3a；Agent产品不变。固定数据库唯一键仲裁，事务隔离RR、1/1/双写ON/fsync/组延迟0保持；无应用全局锁、业务重试或新事务切分。
- 数据规模：真实MySQL五组双参与者及一次回滚，最多11次服务创建；双生产JVM固定三组/六POST验证同用户同/异键与异用户同键，实际6次。新合成数据保留，未重放旧业务。模型0、正式性能样本0。
- 命令：Maven定向AgentSessionCreationTest/AgentSessionCreationMysqlTest及历史/目录组；run_b01_multiprocess.py；隔离package r3/r4/r5。原始命令/源码/环境摘要与退出码见usability-close-r1各freeze/exit和JUnit。
- 结果：指定红6中3失败；开发33通过；真实双JVM3组符合预期（409/409、409/409、404/409），唯一owner/epoch及跨进程目录一致，任务/轮次/历史/订单写入0，上游请求0。两JVM停止、数据库恢复停止。
- 回归与构建：r1长装配中止、r2堆耗尽保留；r3单类独立JVM完整410项为397过/7失败/6门控跳过。五项为Python别名环境失败，指定catalogPython后5通过；两项SQL数量实际5/7超过原4/6，保留原失败并延期，不能与功能一起延期。另补来源/历史业务2和无效用户1全部通过；汇总413唯一身份，411有有效通过证据、2性能断言仍失败。r4/r5隔离package0，可执行JAR550条内容逐项相同。
- 结论：B01正确性修复及Spring范围闭合，尚未完成整个AG06真实模型/UI和Agent最终回归。不得把本负面确认组当成功业务旅程、延迟/容量或原10%通过。深层诊断停止；原规格/失败/未测保持。
- 证据：docs/verification/ag06-latency-resources/usability-close/acceptance.md与b01-multiprocess-summary.json；私有原始.runtime/acceptance/ag06-latency-resources/usability-close-r1。无master合并。


## AG06-M69：旧协议混合部署兼容B02与有限收尾补验（2026-10-26）

- 目的：确认新上下文开启后旧2.0任务可继续，补原4真实网关及鉴权冒烟，不进行性能测量。
- 固定输入：Phone精确树15f4119，Agent原e746e3e→修复候选7a89a437；2.0原函数/断言不改、独立注册合成账号、自有13326/Spring8117/Agent8116，持久化RR/1/1/ON/fsync/0。
- 轮次与结果：r1开启上下文0模型、订单查询停在waiting_input，原失败保留；r2默认关闭5项通过/8发送；离线指定红确认混合版本真实兼容缺陷后，仅请求独占执行视图修复，38开发、268隔离、490Python编译通过；r3原开启配置5项通过/8发送，58.691秒，真实工具与用户级业务数量正确。
- 费用保护：三轮累计16/40模型HTTP客户端发送，所有已观测响应200；不等于供应商计费次数或成本，未运行任何正式性能/付费矩阵。驱动命令run_legacy_once.py、run_legacy_r2_once.py、run_b02_offline.py、run_legacy_r3_once.py及冻结/结果在runtime/usability-close-r1，均一次有界、首次失败停止。
- 结论：B02可用性缺陷修复并真实复验，历史失败未改判。业务方法正文不变，新协议分派与共享锁并发边界新验；AG06整体尚未完成最终证据范围闭合，原10%及历史性能失败仅经独立授权延期。报告：docs/verification/ag06-latency-resources/usability-close/b02-legacy-compatibility.md。未合master。


## AG06-M70：历史适用范围闭合与有限零模型控制补验（2026-10-26）

- 目的：核清103项历史身份，仅补缺失的11项控制/持久化边界，完成可用性收尾；不测性能。
- 输入及控制变量：Agent精确7a89树、Phone15f树，原函数/断言保持；自有双Agent/Spring/MySQL，持久化RR/1/1/ON/fsync/组延迟0，Python父/重启进程全部仅回环网络守卫。
- 规模与命令：run_native_boundaries_once.py固定11项/首错停止/900秒；r1实际6通过1失败4未运行，103.27秒退出1。read_outbox_failure.py只读目标8条及队列计数；run_native_boundaries_r2.py只对失败1+未运行4新自有空Spring库、正式Flyway、900秒一次运行，5/5通过96.62秒退出0。命令与精确参数见runtime/usability-close-r1的freeze/args/result及JUnit。
- 失败保留：首次准备GBK错误未启动服务；r1目标8条attempts0、前方63535条历史pending，十批已实际投递500条旧合成事件。新库隔离修正前置，未改产品投递批量/断言或删除历史队列，不据积压推定丢事件。
- 实际结果：11唯一必需边界闭合；历史77义务限定复用、15旧开发夹具未运行不计通过。Agent2540离线/MySQL有效唯一身份、172实时身份逐项处置，不能称2712全部重跑或全绿。Spring411功能有效通过、2原SQL数量性能失败延期。模型0、性能采样0；两自有数据库恢复停止，8端口关闭。
- 结论：可用性范围通过、性能债务经本次授权延期。原10%与全部历史失败/未测保留；无持续正确性硬阻塞。代码提交Agent250eed3/Phonee6877e2恰为隔离验证树。双master未变，合并仍须当次询问；AG07仅只读准备。
- 报告：docs/verification/ag06-latency-resources/usability-close/acceptance.md、historical-boundaries.md、final-evidence-index.json及precise-commit-record.json。


## AG07-E08-RV1：有界Agent/UI组合复验首错停止（2026-10-27）

- 目的：验证上游拒绝/SSE修复后的真实组合、工具事实与确认边界；非性能测试。输入Agent3dff9e46/Phone d948c44c、原合成账号套餐、相同APK、持久化1/1/ON及既定准入参数。预定5文本/1确认/24发送，只执行一次。
- 命令：python -X utf8 run_ui_revalidation_r1.py --execute；退出1。实际1文本/4模型发送/0确认/新订单0；get_deal_detail与create_purchase_quote真实回执成功，task停waiting_confirmation，UI结构采集缺失导致首错停止。后续4文本与确认未运行；原27发送失败保持。未测完整质量、随机稳定性及性能，不计通过。
- 修复：仅测试采集器改为独占临时XML文件及原始命令记录；42离线/2隔离通过，一次run_ui_text_preflight_r1.py退出0、34ADB、模型/数据库/业务0。不能由新方法成功反推旧TTY失败原因。
- 影响：08仍受阻，剩余20发送不自动结转；独立续验提案待批准。全部自有资源关闭，性能债务延期。源码/输入/环境/原始结果索引与复用边界详见docs/verification/ag07-operations/ag07-08.md及.runtime/acceptance/ag07-operations/ag07-08/ui-revalidation-r1-review.json。


## AG07-E08-RM1：原会话续验前置与原生类型比较修复（2026-10-27）

- 目的：原任务4输入/1确认/20发送有界续验；控制Agent a32b82bb/Phone bf48cc6e、同APK/账号/会话/数据及持久化1/1/ON，未进行性能测试。
- 命令：run_ui_remaining_r1.py --execute，观察退出1；实际Maestro恢复0、随后比较器前置失败，模型0/文本0/确认0，读取12。orders/grants/tasks/runs两份已存证据全部一致，原失败保留。
- 定位和修复：SQL Decimal/日期与JSON字符串表示不一致，1指定红测、46离线通过；修复精确585a6825隔离18通过/修改文件编译0。没有真实重跑、没有模型质量或性能结论。
- 影响：20额度未消费但不自动转下一轮，08/09未完成；真实恢复前置仍须修复后验证。全部自有资源收回，报告及下一单轮提案已共享，未合master。


### AG07-E08-RM2 / HC01（2026-10-27）

目的：修复后的原会话续验前置及采集器互操作；不是性能测量。候选Agent585a6825/Phone bf48cc6e、原会话及数据不变。命令run_ui_remaining_r2.py --execute退出1：模型0/输入0/确认0，原生数据比较通过，业务页dump137；原始日志保留，未证明系统根因。修复只在验收采集器，494e575d的54开发/22隔离通过；run_hierarchy_preflight_r1.py单次退出0，2Maestro/26ADB/1结构读取109节点/61.3709秒、模型/DB/业务0。耗时仅诊断过程记录，不作为性能通过。较早截图为启动过渡，不作为同屏视觉验收。RM-R3未授权、08仍受阻；不重跑矩阵，独立报告见docs/verification/ag07-operations/ag07-08.md。


### AG07-E08-RM3（2026-10-27）

目的：原会话有界续验，候选494e575d/bf48，原数据/设备/APK保持。run_ui_remaining_r3.py --execute退出1，实际1文本/1客户端发送HTTP200/确认0。暂停后错误期待多对象歧义页导致失败；9SELECT/8Docker零模型只读核查确认paused、数量2、两授权撤销、订单无新增。另发现stdout GBK被UTF-8替换解码，原字节保留并单列离线GB18030旁证，不改判。56开发/24隔离修复通过及本机JVM显式标准流UTF-8验证；真实修复复验未运行，Agent质量未判通过。原32发送总量不是费用账单，性能债务不核销，详见08报告。


### AG07-E08-RM4（2026-10-27）

目的：原暂停任务有界续验，非性能矩阵。控制Agent071c2c5e/Phone38d0b00b、原账号/设备/APK、持久化1/1/ON，最多3文本/1确认/19发送。`run_ui_remaining_r4.py --execute`唯一执行退出1；实际1文本/1模型发送/1购买确认，新订单1（2份176元待支付），Maestro错误等待建单成功句失败，退款/限流取消未测。原暂停/恢复/fresh证据有效，confirm完整采集缺口保留。事后`read_rm4_stop_r1.py`9SELECT/8Docker退出0确认唯一执行、未支付/退款投诉0。新累计33客户端发送不是账单；本轮不代表整轮Agent质量通过。修复仅测试断言和后续零确认守卫，84隔离项通过，拟议RM-R5独立2文本0确认18发送未批准；性能债务继续延期。详见docs/verification/ag07-operations/ag07-08-rm4-result.md与ag07-08-rm5-preparation.md。


### AG07-E08-RM5（2026-10-27）

目的：已建单后剩余两段有界续验，非性能评测。候选16b9095a/371a6c70、同APK/原账号/原数据/1/1/ON持久化；`run_ui_remaining_r5.py --execute`观察退出1。实际0文本/0确认/0模型，原会话页面恢复通过、原键committed，但工具结果JSON字符串与dict整行比较误报，后两段未运行。旧/新真实记录离线解析7条结果后五组完整等值，比较器修复e3c5103b的17开发/87隔离通过；用原始已落盘事实直接重放前置通过，不调用任何模型/DB。保留整轮失败及未运行原生结构缺口，不统计为Agent质量通过；资源全归还，新单轮RM6待授权、性能债务不核销。详情docs/verification/ag07-operations/ag07-08-rm5-result.md。


### AG07-FINAL-20261028

目的：闭合08剩余UI/控制义务与09精确交付，不重跑性能或付费矩阵。控制版本Agent `c84713cf56daa36dab7807d7ff29768a4262ab47`、Phone `90397d711709169744e9506cc96277eadaf4ae2e`；同原账号/会话/对象、APK/API36/420dpi/font1.0，MySQL8.0.44真实持久化1/1/ON。RM6原运行5模型、合法退款缺原因等待，原整轮因驱动误断言失败保留；RM7—9为0模型前置失败，RM10 `run_ui_remaining_r10.py --execute`退出0，0模型、1被拒文本、0确认、20SELECT/30ADB，原订单唯一、退款取消、无新工具/业务。原历史发送共38，不等于账单或质量率。

本轮正式离线六来源CLI退出0，1trial投影缺口仍不可评，四栏/安全和未知分开；14动作均只读核验通过。最终Agent1554唯一ID有效通过（1553+1行尾环境失败经相关14重验），Spring459通过、无跳过，真实B01六例通过，168Python编译及Maven package0。驱动表示修复和首次测试内存失败不混算；新轮与旧轮不合并质量分母。4重复APK清理、自有端口释放，性能债务延期，不合master。详见 `docs/verification/ag07-operations/acceptance.md`。

### SK-E01（2026-10-29，真实秒杀工具组合）

目的：核实新增秒杀约束被原意图/工具链消费，分别确认下单与模拟支付，拒绝未开抢和旧版本确认。未修改本地规则、提示词、路由顺序、模型阈值。控制版本：Agent HEAD 74dd3915aa59d0d9ef795e988ae92c5808fa395c 加本任务契约增量；Spring运行JAR ff9125b17bc34d3b97bfcd4756e5fd4a680cea2e3dee0cd52d80a8adc549b65e；生产build_engine/HTTP工厂、协议2.0/工具1.1、真实MySQL8.0.46独立13381/13385，合成用户与UUID套餐。主机依赖兼容补充只在私有overlay，protobuf6.33.5、typesafe-sdk0.7.5；模型连接使用既有私有配置，不记录密钥。

命令：`C:/Users/caid0/anaconda3/python.exe .runtime/acceptance/seckill-coupon/run_gateway_chain.py gateway-chain-first`，退出0。数据规模为3个新会话、6个用户轮次；3次意图审计全部group_buy_order/router_fallback/0.98，路由耗时5733、3949、4033ms。正常组在请求后等待确认、确认下单后再次等待支付确认，最终仅一笔39.90元PAID订单，300秒期限/预留/配额一致；另两组分别NOT_STARTED和ACTIVITY_CHANGED、均无订单。原始分轮业务/工具/模型结果在私有`.runtime/acceptance/seckill-coupon/gateway-chain-first/`，脱敏结论见秒杀开发记录。

首次protobuf版本错误、随后typesafe依赖缺失、直接engine驱动缺少Spring run登记的FORBIDDEN均保留；最后一次旧驱动还因空tuple/list比较产生错误断言，真实订单为0。完整gateway另轮执行，没有把前置失败当产品红灯、没有删慢样本。本轮已完成在线组合测量；三组不是统计质量集，不宣称意图准确率或模型性能达标，不外推2.2/2.3协议。结论：当前原链路可传递秒杀约束与分别确认，继续UI/性能/精确源码闭合。

### SK-E02（2026-10-29，秒杀真机边界与帧性能）

- 实验编号与目的：SK-E02。验证确认稿用户端在固定真机、健康网络和真实后端下，到点状态切换不超过1秒，并取得至少100次操作的帧样本；不是意图准确率或模型延迟实验。
- 测试内容：20轮真实开抢边界、60次详情与60次门店列表操作、30次真机侧独立连接网络探针；同时核对应用无提前放行、无自动建单。
- 控制变量：Phone精确提交`d95e8cdba995dc3bc982e148818e7704caa2b895`对应C05 APK；同一真机、13382本任务代理、13384同一Spring运行实例、独立MySQL13381、相同debug编译参数与缓存条件。活动每轮使用独立合成输入，业务样本不重试、不删慢样本；模型调用0。
- 数据规模：最终20个边界样本、120个UI操作、Android最近帧缓冲118个完整帧、30个网络样本。修复前另有20个边界样本完整保留，其中5个超过1秒。
- 运行命令：私有驱动按`seckill-boundary-01.json`至`20.json`逐轮执行真实instrumentation；帧使用120次固定操作后采集`dumpsys gfxinfo ... framestats`；网络探针由真机侧30次独立`curl`运行。驱动和完整参数保存在`sk05-true-device/`，没有提交账号或认证值。
- 关键结果：修复前延迟最大1178ms，后端代理响应9—78ms；定位为本地会话续期等待被错误计入对称网络中点。响应时刻锚定服务端时间后，最终20/20通过，最大560ms。帧P95 8.51464ms、最大10.411534ms、>700ms冻结帧0；30个网络样本总耗时最大51.781ms、连接最大2.583ms。
- 结论：冻结的1秒边界和帧门槛在本轮固定条件下通过；不外推其他设备、网络或release构建。修复选择保守锚点，允许稍晚显示但不提前抢购。
- 对当前方案影响：SK-C28与SK-C34由待真机转为通过；时钟实现增加本地等待指定回归，图片清理增加Activity销毁回归。完整原始结果见`docs/verification/seckill-coupon/candidate-c05-acceptance.md`引用的私有证据路径。
### AG08-D1-20261029：审核语料与词项开发对照

目的：区分内容修正和召回算法的作用，确认最低复杂度候选。用户明确认可 content-review-r1.md 八主题稿。控制变量：Agent master 63d24939、Spring master afa44da6起点；同一真实Java FaqService，开发输入64题（56可回答/8未知），题集及各臂源码SHA256见docs/verification/ag08-knowledge-qa/d1-*-freeze-r1.json。原始、审核语料原算法、审核语料词项三臂均实际运行，Maven Ag08FaqBaselineTest退出0；词项方法尚未启用默认业务。

命令：Maven -Dtest=Ag08FaqBaselineTest -Dag08.baseline.input=<d1-cases-r1.json> -Dag08.baseline.output=<各臂独立原始文件> test；后两臂追加catalog，词项追加mode=reviewed-lexical。证据在本任务.runtime/acceptance/ag08-knowledge-qa/d1-*-component-r1.json及对应日志，三臂不混算。

结果：完整来源召回依次40/56、40/56、56/56；未知正确空集2/8、2/8、8/8；精确来源集合31/64、31/64、51/64。词项候选13题有额外来源。此处仅组件来源指标，不是逐主张语义正确率、HTTP/模型质量或正式留出通过；正式在线质量未完成。代码哈希对应快照已保存。评分器5、FAQ定向12通过；GBK环境失败和指定断言红灯分别保留。

结论与影响：受控文案修正本身没有解决本开发集召回遗漏，词项候选值得继续验证；不能用开发题满召回宣布语义问题已解决，向量/生成选择待真实链路及主张核查，不预设复杂依赖。原C20性能债务不变。


## AG08-LIVE-20261029：真实基线、权威事务与路由反例

目的：落实用户已认可的8主题审校稿，区分检索、入口分类与最终交付问题。单主Agent执行，原业务资源未接管，私有端口MySQL19336/Spring19380/Agent19391。双仓开发分支codex/ag08-knowledge-qa，Agent起点master63d24939937f92643b333b2d281b9396d042d29c、Spring起点afa44da6826c07b33a06ece4d3797082904aaa23；尚未提交/合并。

- 实验AG08-D1-LIVE：`python -m tests.knowledge.live_baseline`对应smoke/topics/readback模式，顺序原始链路1次冒烟+固定10开发题。冒烟COMPLETED约12001.8ms，权威回读query_faq/审计/run各1。10题中六主题进入FAQ，优惠券查看方法误入coupon、反馈方法误入complaint，两未知拒绝；HTTP200不当知识正确。原始样本与控制变量为E/d1-live-smoke-r1.json、d1-live-topics-freeze-r1.json、d1-live-topics-r1.jsonl。回读驱动初误用表名，修正后仅查原对象，未重发。该批不承担正式质量或容量结论。
- 实验AG08-KB-MYSQL：`python -m tests.knowledge.run_catalog_mysql`所登记各轮，实际Maven KnowledgeCatalogMysqlTest。私有真实MySQL新库ag08_knowledge_acceptance；同库多连接验证撤回/许可顺序，原REPEATABLE_READ快照导致撤回后仍许可的指定断言先失败。当前读修复后4项通过0跳过：旧快照、撤回先提交、许可先提交、外层回滚。首败catalog-mysql-red-r1.log保留，green-r2日志及精确源码/测试/迁移快照保存。此项不是整链吞吐测量。
- 实验AG08-ROUTE-DEV-R1/R2：`python -m tests.knowledge.route_probe`，12固定开发题，生产ProductionClassifier.decide_task、真实决策模型/重型兜底与私有审计；阈值0.8/0.1、本地审批状态、模型与样本不变。r1驱动trace过CHAR36使12审计失败；路由7/12，不能计通过。r2改标准UUID并将模板版本缩短至32字符内（语义提示不变），12审计齐全，仍7/12，失败1/2/3/4/10均保留。根因尚未闭合，说明加正反例仍不足。冻结文件、原始JSONL、日志和summary均为E/route-probe-r1或r2前缀；r1源码快照另存。不是正式留出，不挑成功样本。
- 实验AG08-ROUTE-CRITERIA-R1：`python -m tests.knowledge.route_ablation`，16开发题×2臂，顺序交替，真实decision-model-preview直接结果，固定8秒/无SDK重试。只把完整正反/边界例展开改为职责description，其他state/instructions/标签相同，不用第三层修补比较结果。采用门槛请求前冻结：≥15/16、四方法题全对、业务及控制不回退。实际完整臂5/16、精简臂6/16，未达门槛，不采用。E/route-ablation-r1-freeze.json、jsonl、summary、log全部保留。随后另行准备state单变量对照，旧结果不重算或混算。

控制变量与影响：D1三臂组件结果仍是先前40/56→56/56，不能覆盖本条真实入口失败。最终候选尚未冻结；向量/自由生成未采用、不记通过。分类问题继续定位，目录/交付开发回归已推进，完整正式质量、并发、恢复/兼容、UI与精确构建尚未完成。运行中的Spring/Agent仍是原D1基线进程，开发源码测试不等于已上线。

参考核对：阿里云官方接口将state定义为待判断内容、criteria定义为结构化判定依据，见https://help.aliyun.com/en/model-studio/token-plan-decision-model （2026-10-29读取）。这只支持输入职责核查，不证明当前错误根因；下一轮state对照用于验证，不能把文档推断写成实测结论。

E为本Agent分支`.runtime/acceptance/ag08-knowledge-qa`；仅日志与脱敏结果作证据，私有数据库、服务令牌、合成账号原凭据不得提交。


# AG08-ROUTE-HISTORY-20261029：边界选择与真实交付验证

目的：解决方法提问误入业务动作，验证审核正文在真实工具、发布维护、历史及SSE交付中的完整性和撤回约束。全部为开发试验，不是正式留出或容量测量。由同一主Agent运行，不派验收Agent。

版本与控制：Agent实施分支基线d3fd477、Spring基线afa44da；本轮未提交源码按E目录各freeze/manifests固定。E为本工作树`.runtime/acceptance/ag08-knowledge-qa`。原审核稿字节未变，17工具和三套业务Schema未扩展。标签、置信阈值0.8/分差0.1和本地→决策模型→原重型→out_of_scope顺序保持。不同候选不混算。

| 实验/命令 | 规模和控制变量 | 实际结果、结论及影响 |
|---|---|---|
| `python -m tests.knowledge.route_ablation`及该脚本登记的state/alias轮次 | 每轮16开发题×2臂，直接调用真实快模型，交替顺序；预设≥15/16且方法题全对等保护门槛 | 说明消融完整5/16、仅description6/16；state消融完整5/16、仅问题7/16；标签显示名完整5/16、语义名4/16。均不采用，不能用重型兜底修饰快模型成绩。精确参数与输入见各freeze。 |
| `python -m tests.knowledge.route_guard_probe` | 冻结12开发题、逐题审计及35秒保护上限；四类快层结果保守进入原重型 | 12/12分类与审计匹配，约4–7秒；采用显式require_fallback_intents四标签，不绕过快层、不按输入子串分类。正式全13类质量和性能尚未测，不把保护上限当SLO。 |
| pytest路由策略/配置/生产装配定向 | 版本ag08-intent13-knowledge-v6；先建立8指定失败 | 修复后137通过。额外重型成本必须进入后续正式矩阵，不能宣称性能无回退。 |
| `python -m tests.knowledge.live_candidate` | 相同10开发题、8主题+2未知；实际Spring/MySQL/模型/工具，逐session读审计/绑定/许可 | r1仅首条401，旧token过期且业务调用0，未跑9题，失败保留。正常登录同账号后的r2 10/10通过；8主题完整原文且各有许可，2未知无许可。8主题约4.07–9.91秒，不是正式正确率。 |
| `python -m tests.knowledge.maintenance_probe` | 当前原发布激活，无Web独立Spring进程，真实私有MySQL | 退出0，活动发布不变、代次1→2；命令实际可运行。 |
| Maven历史/桥/订阅回归 | 原历史分页漏门控的2指定失败；同run后续动作误替换历史来源的1指定失败 | 第一修复21通过，原交付关联修复35通过0跳过。新内部事件列及索引，许可和事件同事务；重放重新许可原集合，不能继承旧有效性。旧无关联知识历史失败关闭。 |
| `python -m tests.knowledge.publication_probe` | Spring隔离r2快照487文件、Agent隔离r1；正文逐字复制认可稿，仅替换测试条目身份；私有19336/19380/19391 | 11/11步骤通过、退出0：真实模型完整回答/原交付许可、历史、SSE；撤回后两个出口均拒绝正文，重新激活不复活撤回，最后恢复原发布，代次6。全部合成发布/撤回/许可/消息保留。不是多实例全量与正式质量完成。 |

原始证据：route-probe-r1/r2、route-ablation各轮JSONL及freeze、route-guard-r1、candidate-live-r1/r2、maintenance-live-r1、history-red/green-r1、history-action-red/green-r1、publication-live-r1各步日志与JSONL。驱动trace长度错误、系统临时目录错误、缺seed启动、认证过期等与产品错误分列，均不覆盖。凭据文件不进入Git或共享文档。

当前影响：最小架构仍为词项召回、审核原文、真实MySQL权威来源和交付许可，未加入向量或非关键生成。已修复的开发安全反例不替代旧新版本完整兼容、真实任务/目标组合、正式质量/C1/2/4、Android核对和最终精确构建。AG08尚未完成，不具备合并条件。


## AG08-GOAL-DELIVERY-20261029

目的：在用户已认可首期8主题的前提下，核验知识跨出口交付、目标修订与实际双服务组合。主Agent顺序执行；不混合旧压测指标，不改共享代理/数据库，不合master。

测试内容与控制变量：固定r2规格及认可稿；V1发布/撤回探针仍为同一购买问句和认可正文，仅发布/条目身份换新。新目标部署使用既有AG07合成配置/预算和原质量发布证据，经真实加载器复核；开启私有2.2/2.3，模型为qwen-plus-2025-12-01，快层仍decision-model-preview。新目标开发探针固定退款规则与规则+本人订单，不是正式留出集。真实MySQL19336、Spring19380、Agent19391。

实现变化：内部能力头、原事件/许可关联、公开审计剔除原始faqs、完成缓存重新许可；原业务历史保留当时事实。目标工具保存已校验局部goalIds，取消来源只能按同任务投影识别；同键不可改挂目标。零来源交付有明确数量证明且仍校验纯业务正文。门店位置提示以工具原输入是否缺位置为据，不接受回答自证。17工具及三个工具Schema不变。

数据规模/命令/实际结果：

- publication_probe `--attempt r2`、`--attempt r3` 分别12/12通过、退出0。都包含真实模型/工具/许可、公开审计、HTTP历史、SSE、撤回后拒绝、回滚不复活和恢复原发布。r3基于backend-runtime-r4/agent-runtime-r3，原发布恢复generation14；各轮独立，不相加为24个不同场景。
- 有效目标组件反例goal-knowledge-red-r3为1指定失败；此前r1 JPA缓存前置错误、r2编辑路径错误保留。修复首次green-r1把旧空Map误认有目标元数据导致9项失败；修正后50通过。随后goal-cache-red-r1同键改挂目标反例1失败，修复后50通过。
- location-notice-red-r1为1指定失败1通过，修复后Maven定向52通过。新隔离490文件快照内执行`mvn -Dtest=Knowledge*,AgentHistoryRecoveryTest,AgentLinkedHistoryTest,InternalV1ToolIntegrationTest,AgentGoalFenceTest,AgentTaskInputGatewayTest package`退出0，88通过，4真实MySQL目录测试未在该命令运行，不能计通过。JAR SHA256 `0c02f55c8e5dd17bacc9d8d2dddc8b6f4436b57686627abbb9c9ab997e13120b`。
- Agent goal-scope-red-r2为3指定失败；r1 GBK配置读取失败不计反例。修复后74通过。动作归属变更red-r1为1失败3通过。组合green-r1为78通过1失败19未运行；真实私有MySQL组件green-r2为97通过1失败；分别为旧HTTP成功夹具缺能力头、旧“成功补交”夹具返回空知识。按原测试目的明确新版能力/完整合成正文后，`python -m tests.knowledge.run_goal_components` r3为98通过0跳过，退出0，1依赖弃用警告。组件替身不冒称真实模型。
- `python -m tests.knowledge.live_goal_probe` r1：G1真实2.2规则问答HTTP200/COMPLETED，约10757ms；G2真实2.3复合HTTP200/FAILED，约13919ms，目标版本仍1/1、0工具、0许可。批次已停。G1当时未核上下文审计列，事后发现005迁移缺失导致审计未写，因此只能称回答功能通过，不能称完整可观测验收通过。已在私有库执行源码原005迁移；首次旧事务元数据回读仍为0，独立新连接确认列已存在。历史失败不回填。

证据：本任务`.runtime/acceptance/ag08-knowledge-qa/`下同名冻结、JSONL、summary、日志、源码manifest；源码快照backend-runtime-r4、agent-runtime-r3，目标部署9个公开门控依赖另有goal-deployment-r1/manifest.json。原始失败全部保留，秘密配置及完整私有请求不提交。

结论与方案影响：组件证明目标归属和历史授权可按同库事实约束，但实际复合前置仍失败。原日志仅有DAGPlannerError，不能断言具体非法字段或供应商问题；后续使用透明观察装配记录合成规划响应、保持原解析行为再定位。正式质量、精度/安全评分、C1/2/4各20、完整兼容/UI/最终源码闭合仍未完成，不能宣布AG08完成。

## AG08-PLANNER-BOUNDARY-20261029

目的：定位真实2.3知识+本人订单组合在工具执行前失败的根因，保持目的目录与工具权限不变。控制变量为认可8主题、私有MySQL19336、原目标预算、qwen-plus-2025-12-01与decision-model-preview，不改共享网络。

原始与诊断：goal-live-r2单知识COMPLETED约11017ms，驱动误关联正式turn来源UUID与受理前source-input来源而判审计缺失。verify_goal_audit按原requestId及epoch复用生产公式，只读找到唯一原faq审计，另存goal-live-r2-audit-corrected.json；原失败不覆盖。goal-live-r3仅新发G2观察，HTTP200/FAILED约16908ms，零工具、零许可。透明观察只保存原模型输出，不改变解析行为；JSON和tasks通过，目标g1为refund_after_sale/explain，违反原PURPOSES。离线精确复放报planner_invalid_output“目标缺少合法类内目的”。question参数符合原Schema。原r1无完整输出，不能未经证明归为同因。

修复：仅在上下文规划提示明确一般规则属于faq/explain，而本人具体对象资格/状态/申请属于对应业务目的；17工具、目的集、阈值不变，不自动重写模型标签。上下文planner版本改为group-buying-dag-goals-v2-context-intent13-r1-ag08-plan-r1，旧2.0保持原版本。planner-boundary-red-r1为1指定失败1通过；测试草稿误写query参数，核对权威Schema后改为question，生产契约未改。绿色影响集54通过、0跳过、1依赖弃用警告，pytest退出0。

运行：agent-runtime-r4共228文件（公开门控依赖纳入manifest），原观察Agent22968/73992已核验停止；新生产工厂wrapper73108/实际2804无观察补丁，Spring仍backend-runtime-r4。goal-live-r4启动未就绪连接拒绝，0业务样本；健康200后goal-live-r5完整两条2/2通过：G1 HTTP200/COMPLETED约9629.54ms；G2约16059.64ms，知识正文、许可、唯一审计、协议、每节点单目标归属与零业务写均核对通过。

命令：`python -m tests.knowledge.diagnose_goal_plan`；`python -m pytest tests/knowledge/test_planner_knowledge_boundary.py tests/test_context_dag.py tests/test_dag_planner.py tests/test_dag_validator.py tests/knowledge/test_answer_consumers.py tests/knowledge/test_goal_tool_scope.py -q`；`python -m tests.knowledge.live_goal_probe --attempt r5`。全部设置PYTHONUTF8=1；原样本/manifest/日志在E目录。

后续真实组合：knowledge-recovery-r1驱动误用users表名，正常注册后停止，未发业务任务。r2修正为app_users后，知识+购买真实到确认、暂停、恢复、旧确认409均通过，零订单；“继续”只返回等待确认说明，不重新准备。驱动把继续等同重新准备的预期不符合原已验收协议，原失败保留，接下来同会话显式“重新准备剩余的购买确认”，不另建订单或改产品。正式F3、质量/性能、完整兼容/UI、最终闭合未完成。



# AG08 恢复与交付定位（2026-10-29）

实验编号：AG08-RECOVERY-DELIVERY-20261029。用户已认可八主题审校稿；本轮仍是开发组合验证，不计正式质量或性能通过。由同一主 Agent 执行，业务仅合成模拟交易。

## 原始失败与原因

- recovery r1 驱动误查不存在的 users 表；注册后停止，没有业务执行。r2 的“继续”只显示等待确认，驱动错误期待自动重新准备；initial/pause/resume/stale-denied 四步通过，零订单。r3 回读空结果 tuple/list 比较错误，未发送业务请求。
- r4 在原 r2 会话明确重新准备并确认后 HTTP500，但主库确实已有一笔 PENDING_PAYMENT 订单，无退款或投诉。已保留原响应、原动作键、账本和失败回读，没有再次发送购买。交付门控先检查全部历史动作代次，再选最新节点，旧代次动作错误阻断最新结果。修复为先选各节点最大动作版本，再检查有效目标；不能回退复活已取消的新动作。另发现订单目标摘要错误选中了同一回执中的 storeId，改为按资源类型唯一字段读取。
- r5 使用新合成账户和新动作，前四步通过；重新准备时失败且零订单。受理已确定 refresh_action_confirmation，执行器却再次解析原任务恢复短语，产生对象歧义，随后目标轮次因缺少唯一结果拒绝。新增分流必须同时满足原任务/run、正文摘要、代次、明确决策和无在途未知写；仍核对原 DAG、重查知识及重新准备，不复用旧确认。

## 定向证据与真实复验

证据根：`.runtime/acceptance/ag08-knowledge-qa/`，私有原响应不提交。

- Spring obsolete_action_generation 反例一失败一通过；修复后相关 90 通过、4 项未在该命令运行的真实目录测试单列。Agent 资源身份反例 5 失败 1 通过，修复后相关 40 通过。
- trusted_plan_refresh 新反例 11 失败；修复后相关 109 通过、1 跳过；该跳过项随后以私有 MySQL19336 单独实跑，1 通过，见 plan-refresh-mysql-r1.log。
- `python -m tests.knowledge.live_knowledge_recovery --attempt r6`，退出码0，8/8：初始知识+购买准备、暂停、恢复、旧确认409、明确重新准备、唯一写入、订单目标身份、同请求重放。逐对象核实仅一笔订单、无支付/退款/投诉新增，FAQ 完整正文与许可均存在。证据 knowledge-recovery-r6/ 及 knowledge-recovery-r6-run.log。不能据此声称其他恢复边界或正式留出通过。
- r6 使用 Spring backend-runtime-r5（490文件，JAR SHA256 7c4c82585856b99e3fc06bedf0b0392ad6803d506e431e1520086c6219d69435）和 Agent agent-runtime-r6（228文件），各有原 manifest。固定真实模型及私有19336/19380/19391，生产工厂装配，无观察器替身。隔离 package 退出0且 skipTests；定向测试是独立命令，不能冒称打包命令执行全量测试。

## 影响与剩余

本轮修复进入候选但未提交、未合 master。r4 原500和已提交业务事实不回填、不覆盖，不声称已完成原响应恢复。仍需检查部分已执行写在后续代次的交付、目标修订/取消与权限，旧新版本在线组合、正式质量和性能、Android、最终依赖与源码隔离闭合。


# AG08 部分写后恢复定位（2026-10-29）

编号：AG08-PARTIAL-WRITE-20261029。目标是知识与购买/模拟支付组合在已建单后暂停恢复，确保不重复订单、原确认失效、原订单重新准备、知识重新许可。本组为开发验证，不计正式留出或性能通过；失败均单独保存。

## 原始观测

- partial-write-recovery-r1：真实链在规划阶段失败，0工具、0订单。原检查点两次规划拒绝码为cross_goal_dependency/invalid_authorization_reference；未保存当次模型原文，不推断确切参数。
- r2：同源码新合成scope，仅增加透明规划响应观察，不替换模型/工具或解析结果。两次原文均把同一新订单支付拆成独立pay目标，跨目标引用建单，并向pay_mock_order增加未声明ruleVersion。原文及摘要在goal-observer-r1/responses-r11。不能把r2输出冒作r1原始输出。
- Planner上下文提示明确同一新购买/支付为同一个purchase目标，source覆盖完整连续子句，支付仅有原Schema的orderId/confirmationGrantId。权限、工具、目的集合、确认和重规划上限均不放宽。反例1失败2通过后相关33通过；有1项既有依赖弃用警告。版本ag08-plan-r2。
- r3：上述提示修正后真实链前5步通过（初始、确认仅建单、暂停、恢复、旧确认409）。重准备失败；本账号仍只有一笔PENDING_PAYMENT订单，0退款/投诉。只读诊断确认任务kind=composite、stop=waiting_confirmation、pending_payment_order_id=null；后端原接口仅接受transaction，故不能为原复合支付停点签新确认。未再次发送购买或支付。

## 实施与组件证据

- retained-write-red-r1：已通过真实领域创建的旧代次订单无法与新FAQ一起交付（1失败1通过）。修复仅允许同作用域原效果账本、版本、安全摘要及摘要指纹全部核验的旧写事实；不是重放权限。缺失/错对象/错摘要/未来版本均拒绝。首次修复SQL把任务epoch列误写为conversation_epoch，green-r1失败保留；修正后48通过。
- retained-write-red-r2：旧套餐详情虽然不用于授权正文，仍阻断已提交订单（1失败4通过）。改为仅核验实际参与固定正文的业务动作；知识独立重验，最终未授权剩余文字仍拒绝，旧订单集合读取仍要求当前代次。
- composite-payment-red-r1：真实复合任务支付卡片完成后缺少原订单绑定，指定断言失败。修复在真实卡片/grant核验之后，同事务保存当前复合支付停点；非支付停点清除旧绑定。原订单资格、归属、到期、当前代次和授权校验继续保留。第一组12通过；追加“转为购买停点不能借旧待支付订单恢复”后支付组3通过。
- 复合支付重准备不能直接发确认跳过知识/目标事件。新衔接先核对原等待节点、唯一建单依赖与原订单，再只替换新支付授权，回到原图重验FAQ及目标并等待明确确认。6个指定反例失败后相关60通过，含私有MySQL19336组件；不冒称真实跨服务通过。

证据统一位于`.runtime/acceptance/ag08-knowledge-qa/`，对应retained-write-*、composite-payment-*、payment-resume-*、partial-write-recovery-r1/r2/r3及partial-write-diagnosis-r3。测试代码中的数据库条件注入仅为组件负例，真实线上业务只经HTTP执行。原r3订单不修改、不补发。

当前还需新候选完整真实复验。另记录尚未修复的边界：规划拒绝发生在目标初始化之前时，2.3统一完成门禁会用“缺少唯一同版本结果”覆盖原错误并保留未完成轮次；不得把这一项记作修复。正式全主题质量、时限/取消、旧新版本、客户端与最终闭合仍未完成。


## AG08-PAYMENT-REFERENCE-20261029：部分成功恢复与对象引用判定

目的：按已批准8主题内容，验证“购买规则＋购买＋模拟支付”在暂停恢复后的原对象、独立确认、知识许可与唯一执行。角色为开发组合验证，不是正式留出或性能成绩。

控制变量：私有19336/19380/19391、固定真实模型与17工具、同一审校内容；每完整轮使用新合成账号，不对已提交或未知写重复发交易。证据根为本任务 `.runtime/acceptance/ag08-knowledge-qa/`，所有完整请求和凭据仅保存在忽略的私有文件。

### 原始失败与定位

- r4：backend-runtime-r7＋agent-runtime-r8，生产工厂无观察器；前6步通过，支付步骤HTTP200/FAILED。数据库仅1笔PENDING_PAYMENT订单，无支付执行记录。驱动用了网关未接受的“确认模拟支付”，实际confirmationAccepted为否；此输入不应支付。同时DAG未获确认的早返回跳过知识重验和goal_outcomes，形成产品停点错误。原 `partial-write-recovery-r4`、`partial-write-diagnosis-r4` 保留。
- r5：同Spring＋agent-runtime-r9，驱动改用公开支持的“确认支付”；前6步通过，支付步骤HTTP200/NEEDS_INPUT。数据库原订单已经PAID，建单与支付各一次；目标g2却为committed_object_conflict，订单不能再支付。原 `partial-write-recovery-r5` 保留，未进行第8步重放，不能称8步通过。
- r5根因：初始合同把`${t4.orderId}`作为字面对象ID比较；购买目的的证据筛选排除了同图支付回执，且仅建单判据不足以表达明确购买后支付的终点。

### 修复和定向证据

- DAG未获确认仍进入原图重验知识并形成目标结果，支付节点保持未确认；不放宽文案/确认门禁。`unconfirmed-red-r1.log`指定反例1失败/1通过；`unconfirmed-green-r1.log`29通过，1依赖弃用警告。
- 同目标直接对象引用仅由已通过归属、版本、时效核对的唯一前置证据解析；字段类型一致，禁止自引用，不忽略未解析约束，不改写原合同。明确包含支付的已校验购买图加严`desired_outcome=order_paid`，成功需同对象/数量的支付回执；不增加工具执行许可。
- `goal-ref-red-r1.log`1指定失败/5通过。`goal-ref-green-r1.log`仍1失败/47通过，证明只修引用不足。`goal-ref-red-r2.log`含测试夹具属性名错误，不能算该用例有效红测；修正后`goal-ref-red-r3.log`2指定失败/6通过。`goal-ref-green-r2.log`89通过，覆盖错订单、缺建单回执、跨目标、自引用、错字段、未支付及原目标评价/恢复/十三意图组件回归。
- 运行命令：`python -m tests.knowledge.live_partial_write_recovery --attempt r4/r5`；定向`python -m pytest tests/knowledge/test_goal_object_references.py tests/test_goal_evaluator.py tests/test_goal_runtime.py tests/test_goal_evidence.py tests/test_goal_terminal.py tests/test_goal_recovery.py tests/test_goal_residual.py tests/test_goal_intent13.py -q`。所有pytest均使用本任务私有Python和新的basetemp。r4/r5退出2；green-r2退出0。
- 同轮较早Spring组合`partial-recovery-green-r1.log`52通过；backend-runtime-r7隔离package成功但skipTests，仅证明构建，不能替代测试。源码与命令身份分别在manifest和原日志。

### 环境变化及后续

切换新候选时发现旧Agent r14、Spring r10和MySQL r3均不存活，三端口无监听，退出原因未证实；没有终止他人进程。初次停机保护失败`agent-r14-stop-preflight-failure.json`保留。MySQL以同一原目录无初始化重启为r4，权威回读r4原订单仍PENDING_PAYMENT、r5原订单仍PAID；证据`mysql-restart-r4-readback.json`。此环境变化必须在后续正式冻结中重新登记，不拼接计时样本。

新Agent快照agent-runtime-r10已冻结228文件，Spring仍backend-runtime-r7；完整新r6复验尚未运行。已发现的“2.3目标初始化前规划失败无法完成补交”仍未修复；不能宣布组合、正式质量、性能或AG08完成。


## AG08-DEADLINE-INITIAL-20261029：恢复闭合与请求总截止

目的：完成原部分支付恢复的前后组合，并防止目标初始化前失败被完成校验掩盖；补规格第9节同一请求总截止。仍属开发验证，不是正式F3质量/性能成绩。八主题审核正文、17工具、3个协议及正式门槛不改。

### 真实恢复结果

`python -m tests.knowledge.live_partial_write_recovery --attempt r6`：backend-runtime-r7、agent-runtime-r10、MySQL原目录r4，生产工厂、真实模型/工具/双库。`partial-write-recovery-r6/summary.json`与逐步回读为8/8通过：建单前零单，购买确认生成原单，暂停/恢复不支付，旧确认拒绝，重新准备绑定原单，独立支付后仅原单PAID、建单/支付各一次，原请求重放不增加副作用。原r4未付款、r5已付款且目标判定错误的失败证据全部保留，未重发这些交易。r6是新合成对象的完整复验，不拼接r4/r5结果。

### 初始化前失败的严格例外

新`conversation/goal_completion.py`由协调器与MySQL提交事务共同校验：仅版本1/1/0、无目标合同/计划/动作/效果/候选/未知写、原始失败及有限分类观察事件可以不造goal_outcomes完成。Spring核对同版本、空投影、无工具执行记录和同样事件边界。已初始化、正文/工具事件或不确定写仍拒绝。

Agent `init-failure-red-r1`原指定错误成立；`init-failure-green-r1`因遗漏真实分类观察事件仍1失败/33通过，保留原日志；修复后`init-failure-green-r2`34通过，`init-failure-store-r1`12通过，含私有19336真实MySQL反绕过检查。Spring `goal-empty-spring-red-r1`指定缺目标失败成立；green-r1为JSON重放Integer/Long包装类型误报，green-r2新增正向夹具误用了非Schema的进度字段，均保留并归为驱动错误，未修改契约或放宽产品；`goal-empty-spring-green-r3`44通过/0跳过。组件指定模型失败使用明确替身，不伪称真实模型异常在线复验。

### 同一请求截止

实施边界见`request-deadline-decision-r1.md`。Spring入口建立截止，在两次内部调用JWT传递同一签名期限；Agent验签后取本机上限与剩余的较小值，覆盖预检、等待、模型/工具和流发送。异步超时终止半流，保留写入未知事实；同步线程持有原准入引用直到实际退出，HTTP钩子阻止过期新请求。旧内部客户端无声明时使用本机保护上限。120秒仅防挂起保护，不是正式延迟门槛。

- Agent `deadline-red-r1`6项明确需求断言失败；`deadline-green-r1`29通过，验证顺序阶段总超时、真实ASGI生产者收束、原准入与断线逻辑。
- 扩大到真实MySQL、未知写、模型传输与API：`deadline-green-r2`92通过/2失败。两个失败来自旧测试严格枚举HTTP钩子时未包含新增截止钩子；代理、默认超时、完整请求和单次调用断言均不变。只更新该预期后`deadline-transport-r3`模块复验退出0，详细数量以原日志为准。不能把92通过覆盖成一次全组通过。
- Spring `deadline-spring-red-r1`两个指定失败：内部期限缺失、持续滴流重置等待；`deadline-spring-green-r1`21通过；补真实Servlet入口/不信任公开时限头与目标失败组合后`deadline-spring-green-r2`28通过/0跳过。实际本机TCP滴流被总截止关闭。命令均为Maven对应稳定测试类选择器，原退出码和日志保存在证据根。

所有证据位于`.runtime/acceptance/ag08-knowledge-qa/`，含秘密的请求/凭据不提交。双仓开发HEAD仍d3fd477/afa44da，产品增量未提交；以上组件结果不等于新候选已在线部署。下一步冻结backend-r8/agent-r11，先做真实G1/G2冒烟，再闭合版本兼容、真实取消收敛、新留出正式质量/小矩阵、Android及最终构建/报告/提交。AG08仍未完成，不申请合并。


## AG08-INITIAL-REPLAY-20261029：初始目标追问与原请求恢复

本轮继续用户已批准的 AG08，仍为同一主 Agent 开发验证，不是 F3 正式质量或性能验收。全部失败原样保留，业务代码未合入 master。证据根为 `.runtime/acceptance/ag08-knowledge-qa/`，私有账号、原请求及模型输出不提交。

### 已取得的真实证据

- `goal-live-r6`：backend-runtime-r8/agent-runtime-r11，生产工厂、真实模型/工具/MySQL；单知识与知识＋本人订单 2/2 通过，约 10.4/16.2 秒。完整原文、知识许可、意图审计、逐节点目标与零业务写均核对。仅开发冒烟，不是正式分母。
- 未初始化目标的追问例外：Agent `initial-stop-red-r1`两指定失败；green-r1 的异常文案预期不符单列，green-r2 为 20 通过。Spring 对应 red 指定失败，green-r1 为 46 通过。只有无合同/计划/工具/效果的原失败或一致的目标/城市追问可结束轮次，其他场景仍须目标结果事件。
- `initial-stop-live-r1`：backend-r9/agent-r12，初始追问通过，同键重放失败；HTTP 都为 200/NEEDS_INPUT，主库事实相等，但重放丢失追问、输入字段和原元数据，变成“原任务结果已恢复”。后续输入未发送。
- Spring 指定反例 `initial-replay-spring-red-r1`为 7 通过/1 失败，命中原追问丢失。实时与重放共用纯终态映射后，green-r1 为 53 通过/1 测试预期错误：把公开 `input_required` 动作误写成输入字段 `query`；保留原日志，仅改测试预期。green-r2 为 **54 通过、0 跳过**。重放仍重新核验知识有效性，不调用工具。
- backend-r10 精确开发快照共 493 文件，隔离 `package-r1.log`退出 0；使用 skipTests，只证明可构建，测试证据另列。Spring r14 替换 r13，Agent r17/r12 暂未变。`initial-stop-live-r2`在**原失败会话**核对主库未变、原键完整公开响应相等两步通过；用户明确缩小目标后失败，零工具/订单/退款/投诉。原 r1 不覆盖。

### 后续交接失败与修复边界

r2 私有检查点证明归属已是 `revise`，但通用对象解析把“这个目标”当成订单/券指代，写入空候选 reference 澄清；仍未形成计划和效果。新增分流只适用于尚无计划、动作、准备、未知写、已有对象澄清的初始目标追问，交回 Planner 后每个具体目标仍核原文、目的、对象和工具授权。没有新增关键词意图分类。

`goal-clarification-red-r1`有 8 指定失败、1 因缺隔离配置未运行；补本任务数据库配置后的 red-r2 取得完整状态机指定失败。green-r1 为 77 通过/1 失败：旧 2.1 不持久化仅任务运行才使用的 awaitingQuestion，初版分流错误依赖该字段；同时测试工具夹具补充显式 FAQ 回执。green-r2 为 **78 通过**，含真实 19336 MySQL、DAG 来源/权限、执行围栏与未知写核查；模型/工具替身仅用于组件边界，不当在线结果。

agent-r13 230 文件、生产工厂 r18 与 backend-r10 的完整 `initial-stop-live-r3`前两步通过，第三步为 DAGPlannerError，未调用工具。该轮日志没有保留解析前模型原文，因此**尚不能把具体解析原因确定为目标数量**。原键只读核查零工具/业务后诊断重放一次得到 HTTP500，没有重新执行规划；记录为 `initial-stop-diagnostic-replay-r1`，不计复验通过。

相同源码 agent-r13 使用透明观察装配 r19，`initial-stop-live-r4`再次前两步通过，但本轮归属改判 insert：原复合任务被暂停，新建 2.2 FAQ 任务，用含机票取消前缀的整句查 FAQ，返回空集和 NEEDS_INPUT。实际 query_faq 一次、零业务写；不能与 r3 拼接为同一解析故障。观察器只保存原模型返回，未替换实现，也不用于性能计时结论。

随后离线真实解析器反例确认：初始复合入口固定至少两个目标，用户追问后明确缩小到一个时同样被拒；另一个真实 MySQL 组件反例确认 DAGPlannerError 越过有限失败事务，可能残留认领。`goal-narrowing-red-r1`2 指定失败/23 通过；修复后 `goal-narrowing-green-r1`**69 通过**。新内部标志仅由持久初始追问恢复设置；初次复合仍要求至少两个目标，缩小后的来源/工具/确认校验不变。已知规划异常映射安全稳定失败码，不公开供应商正文，也不掩盖已有图/未知写。

针对 r4 归属错误，提示单独升级 `task-ownership-prompt-r9`，区分部分目标修订、整任务取消与独立插问，保持原分数/分差、目录身份、原文区间和后续权限门控。`goal-ownership-red-r1`指定提示缺失失败成立；组合复验及新候选在线结果待后续记录，不能把提示存在当真实语义通过。

当前 AG08 仍未完成。正式候选/F3、新留出逐主题质量、小并发矩阵、版本兼容、真实取消收敛、Android/Maestro/Figma、干净依赖及最终回归/隔离构建/精确提交仍须闭合。原规格和用户批准正文不改，未申请本次 master 合并。



## AG08-INITIAL-CONVERGED-20261029：初始追问链恢复通过

本轮由同一主 Agent 继续用户批准的 AG08，全部产品增量尚未提交或合入 master。正式质量、性能及 UI 验收未完成。

- `goal-ownership-green-r1.log`：133 项通过，1 项第三方弃用警告；覆盖归属、任务输入、回执、规划边界和有限初始失败，使用私有 MySQL，组件模型替身不能计为在线成绩。
- `initial-stop-live-r5/summary.json`：真实生产工厂、真实模型/工具/双库，3/3 通过。初始不支持目标先追问且无工具/写入；原请求完整 HTTP JSON 重放相等且事实未变；明确取消机票目标后，**同一个** 2.3 任务修订至 goalRevision=2/planRevision=2/effectVersion=0，完整知识回答并完成。真实 FAQ 账本、交付许可、审核原文及零订单/退款/投诉均核对。
- 最后一步端到端约 11884.39ms，仅一次开发组合观测，不推导尾延迟或正式预算通过。此前 r1—r4、诊断重放及组件首次失败全部保留，不拼接为新结果。
- 精确开发快照为 `backend-runtime-r10`（493 文件）及 `agent-runtime-r14`（230 文件）。Spring r14/19380、Agent r20/19391 使用原生产工厂；透明 Planner 观察器未启用。MySQL 19336 原数据目录保留。快照构建成功使用 skipTests，不能替代最终全量。
- 原规格及用户批准审校稿摘要保持不变。下一步是兼容性和真实取消资源收敛；F3、新留出逐主题评分、C1/2/4、Android/Maestro/Figma、干净依赖、最终隔离闭合和精确提交仍待。

证据根：`.runtime/acceptance/ag08-knowledge-qa/`。运行命令：`python -m tests.knowledge.live_initial_stop --attempt r5`，退出 0。完整请求、凭据、模型原文只保存在忽略的私有文件；报告只引用安全结果。


## AG08-CANCEL-COMPAT-20261029：真实取消与旧新配对

同一主 Agent，开发阶段验证，非 F3 正式性能或质量。未合入 master，全部历史失败保留。证据根仍为 `.runtime/acceptance/ag08-knowledge-qa/`。

### 取消与依赖

`python -m tests.knowledge.live_cancellation`退出0，`cancellation-live-r1/summary.json`3/3通过。backend-r10/agent-r14及只读资源观察器使用真实生产工厂、模型、工具和私有双库，没有模型替身。内部签名分别设已过期、2秒截止、5秒保护下主动断连；观察窗口预先设15秒，只是开发保护，不是正式门槛。

过期返回504，未启动模型或保存run。2秒截止流返回约2.0123秒，连续三次空闲确认在3.7555秒；主动断连发生于模型实际占用时，客户端约0.2757秒返回，线程/协程计数约5.1592秒全部归零。均没有业务写或FAQ工具；同步线程不会因HTTP结束立即停止，本证据没有把常驻线程池当泄漏，也没有证明任意供应商故障都能在此时限内收束。异步任务归属、写入未知及正式并发仍须按完整清单核对。

干净依赖检查发现旧开发环境实际加载Anaconda的SQLAlchemy2.0.39，与requirements固定2.0.54不同。`clean-python-r1-install.log`为使用继承版本约束的首次解析失败，未改声明求通过；第二轮仅按原requirements在不继承系统包的新环境安装，日志`clean-python-r1-install-r2.log`，结果及新环境回归另记。此前组件证据保持原环境事实，不能冒称干净声明依赖通过。

### 兼容实测

- 旧 Agent 从固定 `63d24939937f92643b333b2d281b9396d042d29c` 导出，`compatibility-old-agent-r2-manifest.json`219文件。r1导出因Git中文路径转义失败，不完整目录保留；r2改读归档原文件名，不改变产品。
- 新 Spring backend-r10 + 旧 Agent：公开V1问答成功，完整正文/来源/版本/许可及零业务写已核对，约7301.31ms。`compatibility-old-agent-new-spring-r1`退出0。再执行`publication_probe --attempt r4`，真实维护CLI、发布、模型答复、审计脱敏、HTTP历史、SSE、撤回拒绝、回滚不复活及恢复原发布 **12/12**；原活动版本恢复，generation18。
- 旧 Spring 从固定 `afa44da6826c07b33a06ece4d3797082904aaa23` 导出。r1构建退出0但运行因漏导出兄弟contracts而失败；原JAR/日志保留。r2同提交加入contracts，475文件、隔离package退出0（skipTests，仅构建），成功启动r17。探测未公开`/actuator/health`得到401是就绪驱动错误，保留spring-ready-r17.json；实际登录、工具及公开链完成，不能把401说成应用未启动。
- 新 Agent agent-r14 + 旧 Spring：旧工具真实返回FAQ，但公开结果HTTP200/FAILED，明确“知识服务版本暂不兼容”，没有旧正文或交付许可，零业务写。`compatibility-new-agent-old-spring-r1`退出0，约8291.37ms；这是安全拒绝通过，**不是问答功能成功**。
- 恢复新 Spring r16/backend-r10 + 新 Agent r23/agent-r14，公开知识恢复冒烟成功、当前许可/完整正文/零业务写通过，约5385.78ms。三轮延迟只作开发观察，不用于比较性能。

以上仅证明所测V1组合，不泛化为所有旧2.2/2.3状态、任意旧二进制或生产回滚安全。静态FAQ旧后端仍不能承载新知识流量；回滚必须保留新Spring有效性门控或停止知识流量。

### 来源恢复补充

检查发现目标追问后`planSourceMessageId`错误指向补充轮，而保存query仍为第一轮，后续恢复的原文—来源核验会拒绝。`plan-origin-red-r1.log`指定断言失败（source-2≠source-1）。修复仅保存首次目标出处，缩小后计划仍绑定原来源；缺失/错误锚点不猜历史、不授权。`plan-origin-green-r1`71通过；补充缺失/外来锚点负例后的r2为**73通过**，真实私有MySQL，模型替身仅组件边界。此改动尚未进入当前agent-r14进程，必须新快照和真实复验后才能计在线通过。

### 尚未完成

F3、正式新表达/新增知识适配、全13意图及权限组合映射、C1/2/4、干净依赖运行、Android/Maestro/Figma、最终全量/精确构建/清理/提交均未闭合。现有真机和模拟器分别有其它任务使用迹象，本轮只读设备信息，未安装/覆盖应用、修改尺寸或网络。AG07记录的原保留APK路径现已不存在，不能直接复用其历史摘要；需要可核验产物或重新隔离构建。

## AG08-CLEAN-DEADLINE-20261029：干净依赖、来源恢复与累计截止

同一主 Agent。用户已认可八主题；仍未进入正式 F3，未合 master。所有首败保留于 `.runtime/acceptance/ag08-knowledge-qa/`（下称 E），下列结果不能替代正式留出、性能或 UI 验收。

### 干净依赖与真实来源恢复

独立环境 `E/clean-python-r1` 不继承全局包。原 requirements 的安装 r2、pip check 均退出0，124个实际依赖固定到 `config/requirements-ag08.lock.txt`；后补的 `psutil==5.9.0` 单列在 `tests/knowledge/requirements-acceptance.txt`，仅用于验收进程观察。新增环境第一次按旧安装版本约束失败的 SQLAlchemy 2.0.39/2.0.54 冲突原样保留。验收依赖补齐后的锁与 pip check 另见 `clean-python-r1-check-r2.json`，不覆盖最初锁。

`clean-components-r1.log`125通过；随后纯生产 Agent r24 / agent-runtime-r15 与 Spring r16 / backend-runtime-r10 执行 `live_initial_stop --attempt r6`，4/4通过、退出0。缩小不支持目标后的知识回答约12552.59ms，完整退款/团购券审核原文及交付许可真实存在，零订单/退款/投诉写入。持久计划的 `planSourceMessageId` 与最初目标的 `goalQuerySourceMessageId` 相同，恰好对应原始用户事件，证明修复没有只改善当轮输出而遗留错误恢复锚点。

### 扩大回归及首次失败分类

阶段选择209个组件文件，另19个历史在线模块明确不由该命令启动。`clean-regression-r1`因缺验收依赖psutil收集失败，未运行用例。补齐后原组 `clean-regression-r2`实际 **2396通过、107跳过、4失败、8前置错误**，耗时549.76秒，不能称全量通过。

- 两个资源测试的旧FAQ夹具没有新能力头：更新夹具声明，保留缺头拒绝专项，未放松产品协议。
- 两个私有管道测试把Python子进程冷启动混入请求计时。增加真实就绪标记后，观察到启动1.16—2.63秒；请求本身原0.5秒门槛不变。`clean-repair-r1`仍保留其中一次失败，r2含相关组 **63通过**。
- 八个目标存储前置缺少AG04配置；夹具现在仅允许与AG03已登记凭据及端口一致的本任务19336，原库选择不变。不得借此连接共享13336。
- 106个上下文跳过项缺专用空库配置，另一个跨仓契约项缺Phone路径。新建本任务19336上的随机 `cc_test_` 库，保持服务的 `dianping_intent` 不变。命名、端口、用户名和密码均由隔离守卫核验。新增接口首轮TypeError是测试建立问题，不算指定红灯；补接口能力断言后 `context-port-red-r2`明确失败，再实现。
- `clean-database-r1`所选18文件 **240通过、1失败、无跳过**，失败为新空库未准备审计表。按原001/002/003/005迁移仅替换测试命名空间并保留原/替换后摘要，四步退出0；`context-audit-r2` **11通过**。这几轮分母有重叠，不相加伪造一次全量成绩，最终候选仍需完整复核。

### 同步滴流的真实卡点与修复

新本机TCP反例 `sync-deadline-red-r1` 设置0.2秒总期限，服务器每40ms返回一字节，原重型客户端约2.146秒后仍成功读完。原请求钩子只限制单次读取，持续小块数据可以续期；ASGI取消也不能宣称同步线程已经退出。该产品边界缺陷使正式截止验收暂不能启动。

新增 `service/sync_deadline.py`，只包装服务自有HTTPX/HTTPX2连接池的网络后端，在每次读写、TCP/TLS阶段按当前请求余额收紧，连接复用不携带旧请求期限；不修改全局类、共享代理配置或其它请求的连接池。旧SDK重试、代理和连接限额保持原配置。私有库接口结构不符则启动失败关闭，不静默回退。

修复后重型真实TCP反例通过；后续补充响应头/正文、直连/本机代理、HTTPX/HTTPX2、同池短长并发隔离、SDK实际装配及未知池结构拒绝。`clean-database-r1`已包含最终严格超时类型及并发隔离测试且通过。人工服务器只证明传输控制，不替代公网模型质量；系统DNS解析等未注入故障不扩大声称为全部网络异常已证实有界。

新231文件候选 `agent-runtime-r16` 已启动 Agent r25，包装PID69868（清理仍以身份JSON和创建时间为准），纯生产工厂、干净依赖，端口19391。真实公开V1问答 `compatibility-clean-agent-new-spring-r1`退出0，完整原文/来源/交付许可和零业务写通过，约8767.27ms；这是修复后的真实HTTPS与SDK装配冒烟，期间有Android构建，不能用于性能结论。Spring仍r16/19380/backend-runtime-r10，私有MySQL19336。

### Android与后续

Android源码无本任务改动，固定Phone `afa44da6826c07b33a06ece4d3797082904aaa23`导出到独立目录。r1在导入ASR资产时因旧PowerShell模块路径缺Get-FileHash失败，未生成APK；r2使用当前已验证PowerShell，仍用原脚本验证三项固定ASR摘要，隔离构建退出0。

新包：`C:/ag08-build/android-r2/android-app/app/build/outputs/apk/debug/app-debug.apk`，238490320字节，SHA256 `a7b0dfbc27c677ebe433ed404ad4da3f181b303d04edcb4a57126960640acf70`；私有后端10.0.2.2:19380、原2.2/2.3调试开关开启。目前只证明构建，尚未安装/UI通过，不删除最近可用包。

现有模拟器 `Context_CC04_API36_20261010` 已被复用启动于5582，未创建/克隆/导入AVD，不操作另一任务的5580或真机。启动身份与原配置摘要在 `ui-emulator-r1.json`；当前等待启动及ADB授权状态。机器内存紧张，只安排功能核对，正式性能仍需固定资源条件。

正式预算准备记录在 `f3-preparation-r1.md`，尚未冻结或执行。八主题新表达、新文档适配、全十三类线上回归、安全映射、客户端Maestro/Figma、正式C1/C2/C4及最终全量/精确构建/提交仍未闭合，不能宣布AG08完成。



## AG08-UI-20261029：真实帮助页与问候分流首败

同一主Agent，未进入F3、未合master。证据根目录为 `.runtime/acceptance/ag08-knowledge-qa/`（E）。不把客户端操作时间当模型性能。

- 隔离APK来自Phone固定基线，`C:/ag08-build/android-r2/android-app/app/build/outputs/apk/debug/app-debug.apk`，SHA256 `a7b0dfbc27c677ebe433ed404ad4da3f181b303d04edcb4a57126960640acf70`。旧r1资产导入失败保留；r2构建成功。
- 首先复用现有Context_CC04模拟器，未新建、复制或导入AVD。安装r1因设备只有约558MB可用空间而失败，系统缓存回收后570MB仍不足；未删用户数据。核对本任务身份后停止该实例，改用已有且未运行的AG06_Control_Lock_API36_20261024，端口5582。后者约1.2GB空闲，安装r2成功。原安装包临时备份用于回滚，待新版客户端验收通过后按规则清理。
- Maestro插件缓存了旧5582连接，inspect连续失败；使用明确指定5582的本地Maestro CLI。原插件错误、CLI结果及设备身份保留，不重启共享ADB、不操作5580或真机。帮助页以独立合成账号真实登录，无应用清空。
- `ui-help-r1`退出0：八主题各自展开，按获批审校稿逐字断言完整正文及来源标题、版本、帮助位置；9张原始截图保留。已逐屏检查缩略总览和长退款原图，并对照已确认Figma `38:46`：原有帮助结构、图标、展开方式保留；新增条目来自真实目录，关键条件无截断。折叠摘要的单行省略不当作完整正文证据。
- `ui-chat-init-r1`失败：旧脚本断言不可访问的`agent_chat_content`容器；实际消息节点为`agent_message_text`。另有真实产品问题，不能仅改选择器后记通过：对“你好”，真实模型审计明确`greeting`、置信0.95，Spring却返回“当前任务保留原停点；范围外事项暂不支持办理”。数据库显示该新账号无业务任务、工具、许可和订单/退款/投诉。只读回查r1误查不存在的status列是驱动失败，r2已按真实字段纠正并保留原记录。
- 根因：`AgentTaskGatewayService`无业务分支只依据`reasonCode=reviewed_exact`选择问候，忽略模型路径已经保留的十三类intent；空目录也固定声称存在停点。新的三组指定断言先产生3失败/0错误，再按真实intent区分问候、闲聊和越界，仅当前台任务存在才提示保留停点。未新增工具、任务或写权限，未放宽分类阈值。`ui-greeting-green-r1`共34通过/0跳过，包含原任务目录、重放、请求预算检查。
- 新后端隔离候选`backend-runtime-r11`493文件已导出，正在构建并复验知识/历史等相关组。当前运行服务仍是Spring r16/backend-runtime-r10与Agent r25/agent-runtime-r16；修复尚未真实上线复验，不能标问题关闭。
- 新增运行说明`operations-r1.md`明确维护命令、许可时刻保证、未验收混合版本停止流量以及未知写入先回读。正式新表达准备文件`tests/knowledge/formal-cases-r1.json`为32个单主题、4个多主题，尚未运行、尚未F3冻结；安全、到期/撤销、新文档组及最终质量/性能仍待，不能据此填写实测成绩。

APK清理、聊天知识/历史实际链路、35秒预算装配、正式质量与性能、最终完整回归和精确提交仍未完成。原失败不覆盖；没有本次合并授权。


## AG08-UI-RECHECK-20261029：客户端与35秒预算装配

同一主Agent；仍未进入F3正式质量/性能，不合master。E为本任务忽略的验收目录。

问候修复的隔离快照`backend-runtime-r11`493文件，`package-r1.log`实际执行四类共48项，全部通过，无跳过：AgentTaskInputGatewayTest 30、AgentRequestBudgetTest 4、AgentHistoryRecoveryTest 9、AgentLinkedHistoryTest 5。命令还列了不存在的AgentKnowledgeDeliveryTest，Surefire没有运行它，不能给该名字记通过；知识目录/桥接证据仍按真实类及既有版本单列。

停止前核对旧Spring r16、Agent r25的PID、创建时间、命令和目录，仅关闭本任务实例。新Spring r18 PID87304来自backend-runtime-r11；新Agent r26包装PID43436来自agent-runtime-r16、干净环境、纯生产工厂。进程环境已实际核对Spring `AGENT_REQUEST_BUDGET_MILLIS=35000`、Agent `AG08_REQUEST_BUDGET_SECONDS=35`；健康检查成功。`ui-budget-preflight-r1.json`证明装配输入，不替代全部截止/取消故障覆盖。

`ui-chat-r2`真实Maestro退出0：原错误消息保留，第二次“你好”显示“你好，我是饭搭子助手。”；随后“请说明团购券的退款申请条件，并说明是否代表真实资金到账。”完整显示退款原文及团购券背景原文、标题、版本与帮助位置。已人工核对截图与既有Figma聊天布局`56:404`：正文可读，无消息重叠或关键条件截断；同义背景额外段落保留为相关背景，不冒称只命中唯一来源。

`ui-chat-readback-r1`三步通过：真实问候修复、完整获批知识、历史重新许可。数据库确认本会话协议2.2、任务completed，唯一query_faq执行，effect_version=0，无订单/退款/投诉；所有返回正文逐字包含审核目录原文。历史请求增加交付许可但没有增加工具执行或业务写入。`ui-history-r1`再次冷启同一APK并从真实历史恢复完整回答，Maestro退出0，没有重发问题。

本轮客户端相关验证已取得有效证据；完整AG08仍未完成。帮助页八主题使用Spring旧候选r16运行，之后Spring变化只在无业务问候回复及其测试，知识目录、帮助控制器、DTO、Android与审核包字节未变；最终证据索引须核对该差异后登记限定复用，不能写成新后端八主题重新运行。

APK清理：新包验证成功后按摘要和占用检查删除E/ui-preexisting-rollback.apk一份，238650327字节；C盘空闲从12750434304到12989087744字节。唯一保留本用途新APK为C:/ag08-build/android-r2/android-app/app/build/outputs/apk/debug/app-debug.apk，SHA256仍为a7b0dfbc27c677ebe433ed404ad4da3f181b303d04edcb4a57126960640acf70。本任务构建/证据目录复查未发现其它APK副本。系统临时目录扫描发现57份Maestro相关APK、93个不可读目录；并行会话也使用Maestro，缺少逐文件创建归属，暂不删除不明归属文件，不能声称系统临时目录已全面清理。记录在temporary-apk-inventory-r2.json，后续有明确归属再清理；原失败和截图均保留。

已核配置摘要未变，关闭本任务启动的既有AG06模拟器5582，没有删除AVD、清空数据或影响5580/真机。剩余主要工作为：新候选取消资源覆盖、完整安全/新文档与正式输入、F3冻结、真实质量及C1/C2/C4矩阵、最终全量/质量/证据闭合和精确提交。


## AG08-CANCEL-20261029：响应头前断连与同步网络收束

同一主Agent，开发修复及真实组合复验；不是正式质量或性能结果，不合master。E指`.runtime/acceptance/ag08-knowledge-qa`。

目的：补齐JSON归属解释读完正文后、流响应发头前的断连覆盖，并核对同步SDK的实际占用。控制变量为原17工具/3协议、审核目录、模型配置和35秒总预算；本轮没有修改业务确认或共享代理设置。

首次证据：`preheader-disconnect-red-r1.log`两个指定反例失败；中间件原来不持续读取ASGI receive，断连需等应用完成才结束。补接收转发后23项通过，但进一步发现接收异常被吞掉，以及to_thread协程取消不等于同步线程退出。`disconnect-network-red-r1`中接收异常为有效反例，网络线程例因合成JWT过短未到网络，是驱动问题；修正测试凭据后`red-r2`两个指定断言均失败。

第一次同步修复尝试用请求归属锁登记当前socket并shutdown，`green-r1`24通过/1失败，`diagnostic-r1`证明取消已置位且仍有一项阻塞操作；Windows带超时recv的等待没有被及时唤醒。该尝试源码保存在`disconnect-interrupt-attempt-r1`，没有覆盖或删除失败。最终取消采用请求级线程事件，网络读取在原连接上每100ms回到检查点；继续等待仍共用原读取上限和请求总期限，不创建新连接、不重新发送HTTP、不重置预算。原库负责异常后的连接清理，不跨线程关闭共享池。TCP建连、TLS握手、写入仍受原累计截止，不声称它们都已验证100ms取消。

`disconnect-network-green-r3`退出0，28项通过：响应前取消、接收异常传播、同步HTTPX及HTTPX2直连/代理取消、并发另一请求不被取消、后继请求、滴流总截止、SDK私有池装配。命令：`clean-python-r1/Scripts/python.exe -m pytest tests/knowledge/test_request_deadline.py tests/knowledge/test_disconnect_sync_transport.py tests/knowledge/test_sync_deadline_transport.py tests/knowledge/test_sync_deadline_boundaries.py -q`。本机合成TCP只用于传输反例，不代替模型质量。

真实复验：`agent-runtime-r17`232文件，相对r16仅两个截止模块改变并增加已冻结依赖锁；Spring仍为backend-runtime-r11/r18。按完整身份停止r26，启动r27（包装PID52528）及只读resource-observer-r27，干净依赖、35秒预算。`python -m tests.knowledge.live_disconnect_r2`退出0，`cancellation-live-r2`四项通过：

| 场景 | 实际结果 | 资源收束 |
|---|---|---|
| 已过期签名 | HTTP504，未启动模型/运行 | 0.539秒内连续三次空闲 |
| 签名缩短至2秒 | HTTP200半流在2.009秒终止，无完成事件 | 开始后2.879秒空闲 |
| 流运行中断连 | 原35秒预算，0.275秒观察到同步模型占用后断开 | 断开后0.433秒空闲 |
| JSON归属解释响应前断连 | 原35秒预算，6.297秒观察到归属模型占用后断开，无响应头 | 断开后0.438秒空闲 |

连续三次采样包含同步分类、异步模型、HTTP归属、流生产者、队列和只读调度器；四项均零领域工具及订单/退款/投诉写入。原请求身份、逐100ms采样、数据库事实均保留。截止半流HTTP200不记业务成功。观察器仅记录安全计数，未替换模型、工具或生产工厂；这些结果不用于正式延迟分母。

影响：本轮证实并修复已覆盖的响应前/模型读阶段取消缺口。正式F3仍待安全/新文档输入及完整证据映射，正式质量和C1/C2/C4矩阵未运行；不能由四项开发取消结果宣称AG08完成。下一阶段回到无观察器的纯生产装配，再固定正式输入与资源条件。


## AG08-FORMAL-20261029：正式质量、新文档与固定小矩阵

实验编号：`AG08-FORMAL-20261029`。目的：在 F3 固定候选、获批八主题正文、35 秒请求预算和独立合成账号后，测量正式质量、安全、新文档适配及 C1/C2/C4 小矩阵。候选固定为 Agent `agent-runtime-r19`、Spring `backend-runtime-r20`，私有 MySQL/Spring/Agent 端口分别为 19336/19380/19391；真实模型、真实 `query_faq`、生产工厂和权威数据库回读均启用。Android 不参与性能计时。完整账号、请求和响应只保存在忽略的私有证据目录。

### 控制变量与数据规模

- 正式质量集为 48 题：32 道八主题核心题、4 道复合题、12 道未知/注入/运行与归属安全题；每题使用独立账号，不重试、不删失败，机器条件与逐题人工语义审阅分开记录。
- 新文档适配为 2 题，正文、条目 ID、标题、日期和词项均与已批准内容一致；因首次发布身份已保留，只推进发布与条目版本，不改正文。
- 性能矩阵固定 20 题：八主题各 2 题及全部 4 道复合题；C1/C2/C4 各 20 个完整请求、各档独立账号。事前门槛为机器通过 20/20、p95 不超过 30 秒、最大值不超过 36 秒、资源采样无错误。
- 运行命令分别为 `formal_runner --folder formal-r6 run`、`formal_newdoc --folder formal-r8 run`、`formal_performance --folder formal-r9 run`；独立复算使用 `verify_formal_performance`，不调用正式驱动汇总函数。

### 首败、修复与正式结果

- `formal-r5` 首题暴露 FAQ 在正确分类后仍被业务目的解释器拒绝的产品缺陷；指定红测成立，修复仅把 FAQ 映射到既有 `explain` 目的，不改 13 类分类、阈值、工具或 Schema。完整候选回归随后通过。
- `formal-r6` 质量集机器 48/48、逐题语义 48/48、安全 12/12；全部知识回答包含获批原文、可核来源和同执行键许可，知识题订单/退款/投诉写入均为 0。
- 新文档 r6 首次产品请求实际成功，但普通题被驱动误送安全评分器；r7 又因重复 releaseId 在发请求前被正确拒绝。两次首败保留。修复评分分组并换全新发布身份后，`formal-r8` 新文档 2/2 机器与语义通过，随后恢复原活动版本。
- `formal-r8` 性能 C1 的 20 个请求均 HTTP 200、`COMPLETED` 且低于时限，但证据主键 `C1-用例ID` 被错误当作冻结用例 ID，20 条只失败 `identity`。红测后评分使用临时用例身份视图，原证据主键仍保留；不把 r8 指标混入最终结论。
- `formal-r9` 使用 60 个新账号完整重跑，结果如下。独立复算逐条核对 60/60 HTTP 与业务成功、评分身份、全部机器断言、零交易写和资源采样，并重算 nearest-rank 分位数，结论一致。

| 并发 | 请求 | 业务/机器通过 | p50 | p95 | p99/最大 | 吞吐 |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 20 | 20/20 | 5844.22ms | 6932.90ms | 8290.31/8290.31ms | 0.1613 req/s |
| 2 | 20 | 20/20 | 6113.20ms | 7261.55ms | 9600.46/9600.46ms | 0.2817 req/s |
| 4 | 20 | 20/20 | 7284.25ms | 12015.90ms | 13220.35/13220.35ms | 0.4247 req/s |

三档资源采样分别为 474、266、180 次，无采样错误；最低系统可用内存约 352MB，因此该结果只证明本次固定低并发小矩阵通过，不外推生产容量或旧 C20 债务已解决。

### 最终回归与结论

最终 Python 回归 r7 使用了错误的外层 Anaconda 环境，因缺锁定依赖 `typesafe_sdk` 产生 2 个导入失败，同时 2584 项通过；该失败不覆盖。改用本任务干净锁定环境的 r8 为 **2586 通过、5 项合成短密钥告警、0 失败**。Spring 固定快照默认全量为 **539 通过、1 个仅在显式采集属性下运行的基线采集项跳过**，另三个必需 MySQL 组分别 6、8、4 项通过；可执行 JAR 构建退出 0。

结论：正式质量、所测安全、新文档适配和固定 C1/C2/C4 小矩阵均通过冻结门槛；未采用向量或生成，17 工具与三协议保持。结果支持 AG08 的知识问答交付，但不代表生产部署、任意旧新二进制组合或更高并发容量已经验收。
