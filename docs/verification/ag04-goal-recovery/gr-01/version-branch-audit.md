# GR-01 协议版本分支与兼容矩阵审计

日期：2026-10-15。范围：Agent 分支 `codex/feat-ag04-goal-recovery` 与 Phone 分支
`codex/feat-ag04-goal-recovery` 的 GR-01 候选树。本文只核对协议选择、默认开关和公开边界；
目标持久化、执行接入及 Android 展示分别由 GR-02、GR-04、GR-07 验收。

## 1. 审计结论

- 2.3 运行协议与 2.1 工具信封均采用显式版本查表；未知版本失败，不存在“取最新版本”兜底。
- Phone `contracts/` 是权威文件，Agent `config/contracts/` 是逐字节副本。原 2.2/2.0 文件没有修改。
- 新工具目录与 1.1/2.0 的 17 项 `tools` 完整对象相等，不只比较工具名称。
- Agent 的 2.3 HTTP 入口在默认关闭或未装配 `goal_runtime` 时于授权前返回 503；不会落入 2.2 执行路径。
- Spring 只有自身任务开关、目标开关、Agent 能力与客户端能力同时具备时才为新任务选择 2.3。
  已有任务始终保留持久版本；关闭能力只禁止 2.3 变更，不把任务降级为 2.2。
- GR-S28 对应默认关闭、混合部署和未知版本矩阵；GR-S32 对应公开 DTO 的额外字段拒绝及私有字段隔离。

## 2. Agent 硬编码 `2.2` 消费点

| 分类 | 文件 | 本轮决定及后续约束 |
|---|---|---|
| 已接入显式 2.3 | `service/contracts.py`、`service/models.py`、`service/app.py` | 完整加载 2.3/2.1，模型接受显式 2.3，默认关闭时拒绝执行；未知版本不回退。 |
| GR-04 扩展 | `service/engine.py`、`service/dag_runtime.py`、`service/streaming.py` | 当前仍把持久任务执行委托限定为 2.2。GR-04 接入 `goal_runtime` 时必须将 2.3 走独立目标协调顺序，不能简单把比较条件改成集合后复用旧终态。 |
| GR-05/06 扩展 | `service/providers.py`、`service/spring_client.py`、`service/task_authority.py` | 工具信封、恢复回查、目标三版本和剩余计划写入必须使用 2.1/2.3；在对应步骤具备 Spring 事务入口前保持关闭。 |
| 保持 AG03 专用 | `service/task_controls.py`、`service/task_inputs.py`、`conversation/interpretation.py`、`conversation/tasks.py`、`conversation/task_context.py`、`conversation/task_settings.py`、`conversation/task_control.py`、`conversation/task_store.py`、`conversation/session.py`、`config/task_lifecycle.yaml` | 这些入口当前定义 AG03 的 2.2 控制、输入归属、目录或旧持久行。GR-02/04 通过目标层组合它们；未经目标版本事务验证，不直接宣称支持 2.3。 |
| 历史契约/测试 | `config/contracts/agent-protocol-v2.2.yaml`、`config/contracts/agent-tools-v2.yaml`、任务生命周期 fixtures、support 与回归测试 | 固定旧行为与字节基线，继续保留 2.2 常量；不得批量替换。新增 GR-01 测试只引用它们构造独立反例。 |

## 3. Phone/Spring/Android 硬编码 `2.2` 消费点

| 分类 | 文件 | 本轮决定及后续约束 |
|---|---|---|
| 已接入显式 2.3 | `AgentProtocolValidator.java`、`AgentRunRequest.java`、`AgentGoalFeatureGate.java`、`AgentToolSchemaValidator.java`、`application.yml` | 加载并校验新契约、受控选择新任务版本、保留旧任务版本、默认关闭。 |
| GR-02/04/06 扩展 | `AgentSession.java`、`AgentSessionService.java`、`AgentTaskRegistryService.java`、`AgentTaskTurnEntity.java`、`AgentTaskTurnService.java`、`AgentTaskFenceService.java`、`AgentTaskReceiptService.java`、`AgentTaskGatewayService.java`、`AgentTaskAdmissionController.java`、`AgentTaskEventOutbox.java` | 这些类拥有任务版本、轮次、围栏、回执和事件事务。目标表与三版本 CAS 就绪后才能接入 2.3；本轮不把 2.3 请求导入无目标围栏的 2.2 路径。 |
| GR-05/06 扩展 | `AgentTaskPaymentPreparationService.java`、`AgentTaskPaymentController.java`、`AgentTaskPreparationController.java`、`AgentToolReceiptController.java`、`ConfirmationGrantEntity.java`、`AgentV1ToolBridge.java`、`HttpAgentServiceClient.java`、`HttpAgentTaskInputClient.java`、`HttpAgentTaskControlClient.java` | 后续分别处理重准备、原回执核查、旧确认失效和 2.1 工具围栏；当前 2.2 常量继续保护原入口。 |
| 保持 AG03 专用 | `AgentMessageService.java`、`AgentTaskCommandEntity.java`、`AgentTaskControlService.java` | AG03 控制回执和命令日志继续使用 2.2 任务契约；目标恢复动作使用独立 2.3 DTO，不借控制命令取得业务权限。 |
| GR-07 扩展 | Android `AgentModels.kt`、`AgentTaskRepository.kt`、`AgentCardViewHolder.kt`、`AgentViewModel.kt` | 新界面和客户端能力尚未实现/确认，不得提前宣告 2.3 能力；当前只消费 2.2 任务目录与事件。 |

## 4. GR-S28 混合部署矩阵

| Spring任务开关 | Spring目标开关 | Agent目标能力 | 客户端能力 | 新任务版本 | 已有任务行为 |
|---:|---:|---:|---:|---|---|
| 关 | 任意 | 任意 | 任意 | 保持 2.2/入口关闭 | 按持久版本只读或受原门禁处理 |
| 开 | 关 | 开 | 有 | 2.2 | 2.3 任务仍记作 2.3，但目标变更被拒绝 |
| 开 | 开 | 关 | 有 | 2.2 | 2.3 任务不降级，目标变更被拒绝 |
| 开 | 开 | 开 | 无 | 2.2 | 不向旧客户端发送它未声明支持的目标动作 |
| 开 | 开 | 开 | 有 `GOAL_RECOVERY_V1` | 2.3 | 2.2 任务仍保持 2.2；2.3 任务按目标门禁处理 |

补充拒绝项：持久版本不是 2.2/2.3 时 Spring 抛出协议错误；Agent 收到 2.4 或工具 2.2
时返回结构错误；2.2 请求夹带 `goalContext`、2.0 工具夹带 `goalFence` 均拒绝。

## 5. GR-S32 公开边界

公开 `GoalOutcome`、`GoalProjection`、`GoalRecoveryRequest/Result` 均设置
`additionalProperties: false`，并由固定入口校验。`executionKey`、`executionKeyHash`、
`confirmationGrantId`、`confirmationGrant`、`token`、`fullToolResult` 不在公开模型中；
测试已验证额外私有字段、伪 `succeeded` 和未知状态无法通过。协议错误只记录路径，
不输出载荷值。后续日志、模型输入和 Android 投影仍须在 GR-04/07/09 的真实链路复验。

## 6. 未提前核销事项

- `AgentGoalFeatureGate` 已能给出版本选择，但 `AgentTaskGatewayService` 的 2.3 创建及持久化要等
  GR-02 数据模型和 GR-04 协调器完成后接线。
- 2.1 工具 Schema 已打包并严格校验；真实工具控制器与逐工具目标围栏在 GR-04/05 接入。
- Android 本轮无源码变化，不能以 Spring 构建结果替代 GR-07 的 APK、Maestro 与 Figma 对照。
