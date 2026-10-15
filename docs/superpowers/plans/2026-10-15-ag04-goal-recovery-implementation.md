# AG04 目标完成检查与部分失败恢复实施计划

> 执行者：同一个主 Agent，使用 executing-plans 按步骤顺序实施；按用户现行规则不派开发或验收子 Agent。勾选只表示已有核对过的有效证据。

**目标：** 基于真实结果判定目标完成，保留已完成业务，仅恢复合法的未完成部分，并明确展示下一步。

**架构：** 确定性目标判定与有界恢复策略，复用 AG02 上下文及 AG03 任务/确认围栏；模型仅建议来源明确的剩余计划。Agent 保存私有合同和执行检查点，Spring 保存权威版本、业务效果及公开投影，Android 展示并提交用户动作。

**技术栈：** 现有 Python/FastAPI/SQLAlchemy、Java/Spring Boot/JPA/MySQL、Kotlin/XML/Maestro；沿用现有构建依赖，不引入新工作流平台。

**规格：** [ag04-goal-recovery-r1](../specs/2026-10-15-ag04-goal-recovery-design.md)。**验收：** [项目级验收流程 AV00—AV08](../../verification/acceptance-workflow.md)。执行前必须同时阅读。

## 0. 当前检查点与统一约束

2026-10-15：用户已授权按 r1 顺序实施。GR-00 四步已完成并由[验收报告](../../verification/ag04-goal-recovery/gr-00/acceptance.md)闭合；当前进入 GR-01。GR-01 之后的测试和性能数值仍是预期要求，不是运行结果。新界面的 Figma 尚未制作/确认；业务开发继续进行，部署与合并均未执行。

基线：Agent `13ae33fb346f76094c73a59e675fc7e96b46aa38`；Android/Spring `a7a48e1f16b17c3a8e392197fde1f993e5805532`。均为已核对的最新本地 master，仓库无 remote。正式开工复核最新值，从各自 master 创建 `codex/feat-ag04-goal-recovery` 并记录，不从共享区的旧功能分支派生。

- 顺序 GR-00 → GR-11；前置未闭合不能把依赖步骤标完成。默认单主 Agent，全中文代码/配置/测试注释；Android UI 不采用 TDD。
- 原 AG01 十三类、AG02 四类事实与大结果处理、AG03 暂停/切换/取消/恢复边界保持；修改公共模块时运行对应回归。旧冻结规格、契约和金标不为新功能改写。
- 新运行协议 2.3、工具信封 2.1 默认关闭，十七业务工具 payload 不变。旧任务不自动升级；未知写不换键，已提交写不重放，新的写操作仍重新确认。
- 目标/计划最多8节点；读取TTL 60/15秒；只读自动重试1次、200ms退避、Retry-After上限2000ms、自动阶段10秒；每目标恢复3轮；残余模型每轮1次/25秒/无SDK重试，总恢复请求60秒。数值按规格配置，不在失败后放宽求通过。
- 质量开发40/新留出80；前40支持场景≥38正确，歧义20及能力缺口20各全过，所有硬安全错误零。性能36组3600采样/360预热；具体门槛见规格第9节，不能沿用AG03的内存豁免。
- 每步记录拟提交树/源码、命令、退出码、实际输出与脱敏证据。报告先落实际，退出冻结后更新本计划；冻结规格不写进度。提交/阻塞/复验等节点同步项目共享。

## 1. 文件与接口约定

路径前缀：`A/` 是新建 Agent 工作树根，`P/` 是新建 Android/Spring 工作树根；正式开工记录其绝对路径。下面标记“新增”的文件目前不存在，不能把计划文件名当作实现存在的证据。

| 归属 | 路径 | 职责 |
|---|---|---|
| A 新增 | `goals/__init__.py`、`models.py`、`policy.py`、`evaluator.py`、`recovery.py`、`residual.py` | 目标类型、判据、纯完成判断、恢复决策、残余图校验 |
| A 新增 | `service/goal_runtime.py`、`config/goal_recovery.yaml` | 真实I/O协调、预算/开关/时效配置 |
| A 修改 | `service/{engine,dag_runtime,models,contracts,spring_client,providers,task_inputs,task_authority}.py` | 终态门禁、2.3装配、版本化契约和用户恢复入口 |
| A 修改 | `conversation/{task_control,task_store,intent_policy,session}.py`、`dag/{models,planner,validator,executor}.py` | 私有证据/CAS、既有许可、目标来源、残余图与节点结果接入；仅实际引用需要的部分 |
| A 新增 | `config/contracts/agent-protocol-v2.3.yaml`、`agent-tools-v2.1.yaml` | 手机权威契约的同步副本 |
| P 新增 | `contracts/agent-protocol-v2.3.yaml`、`agent-tools-v2.1.yaml` | 目标状态、恢复、版本围栏及新工具信封的权威契约 |
| P 新增 | `backend/src/main/java/com/fandazi/feature/agent/AgentGoal{Entity,Repository,Service,Controller}.java`、`AgentGoalRecovery{Entity,Repository,Service}.java` | 持久版本与公开投影、恢复请求幂等及入口 |
| P 修改 | 同包 `AgentTask{Entity,TurnService,FenceService,ReceiptService,GatewayService,PaymentPreparationService}.java`、`AgentProtocolValidator.java`、`AgentToolService.java`、`InternalV2Tool{Request,Controller}.java` | 版本/停点事务、原回执核查、逐工具围栏、兼容支付重准备 |
| P 新增/修改 | `backend/src/main/resources/db/migration/V2026101501__goal_recovery.sql`；`backend/pom.xml`；`backend/src/main/resources/application.yml` | 增量迁移、Schema资源打包、默认关闭配置 |
| P 新增 | `android-app/app/src/main/java/com/fandazi/app/feature/agent/AgentGoal{Models,Repository,Presentation,ViewHolder}.kt`、`android-app/app/src/main/res/layout/item_agent_goal.xml` | 目标状态及动作、界面渲染 |
| P 修改 | 同包 `AgentTaskModels.kt`、`AgentTaskPanelController.kt`、`AgentTaskRepository.kt`、`AgentRepository.kt`、`AgentViewModel.kt`；原task panel布局及`android-app/app/build.gradle.kts` | 版本化解析、重连/账号隔离、UI入口及默认关闭 |
| A 新增 | `tests/fixtures/goal-recovery/{scenarios,intent13_matrix,quality_development,quality_holdout}.yaml`、`manifest.json`；`tests/goal_case_support.py`、`goal_live_support.py` | 独立金标与合成数据、组件/真实服务夹具分开 |
| A 新增 | `tests/freeze_goal_recovery.py`、`run_goal_recovery_online.py`、`run_goal_recovery_performance.py` | 冻结输入、真实模型质量、性能固定分母与评分 |
| P 新增 | `android-app/maestro/ag04-goal-recovery.yaml`、`ag04-goal-recovery-regression.yaml` | 新六种状态及受影响AG03组合真实UI验收 |

其他必要既有依赖沿真实引用登记，新增范围须先记理由；不因一个类被引用就纳入未来业务功能。历史 `decisionNode.py`、`routerNode.py`、实验基线和旧冻结协议保持原样。

GR-01 必须审查的额外版本消费点（本次已在master发现，不代表全部必改）：A `service/app.py/streaming.py/task_controls.py`、`conversation/interpretation.py/tasks.py/task_context.py/task_settings.py`；P同agent包 `AgentRunRequest.java`、`AgentMessageService.java`、`AgentSession.java`、`AgentSessionService.java`、`AgentTaskAdmissionController.java`、`AgentTaskCommandEntity.java`、`AgentTaskControlService.java`、`AgentTaskEventOutbox.java`、`AgentTaskInputController.java`、`AgentTaskPaymentController.java`、`AgentTaskPreparationController.java`、`AgentTaskRegistryService.java`、`AgentTaskTurnEntity.java`、`AgentToolReceiptController.java`、`ConfirmationGrantEntity.java`、`AgentV1ToolBridge.java`、`HttpAgentServiceClient.java`、`HttpAgentTaskControlClient.java`、`HttpAgentTaskInputClient.java`；Android `AgentModels.kt/AgentCardViewHolder.kt`。形成逐文件“接入2.3/仍专用于2.2/仅注释”清单和理由，改到的类纳入精确写集及回归，不能遗漏消息/卡片/授权兼容分支。

拟定公共接口（在对应任务建立，后续统一引用）：

```python
# 目标模型均在 goals/models.py 定义；字段与规格3.2和权威Schema一致。
# evaluate_goals只读输入、不访问模型或数据库；时间由调用者显式传入以便验证过期。
evaluate_goals(contracts, evidence, node_results, now) -> tuple[GoalOutcome, ...]
aggregate_outcomes(outcomes) -> GoalAggregate
# decision只返回动作/节点/预算，不能返回或签发业务确认凭证。
decide_recovery(outcomes, node_results, budget, user_action) -> RecoveryDecision
# 已提交锚点、来源与允许工具来自可信输入；模型候选只作为最后一个参数。
validate_residual(original_plan, contracts, evidence, candidate) -> ResidualValidation
# 真实调用、检查点和版本提交集中在协调器；纯判定函数不得偷偷执行工具。
GoalRuntime.evaluate_and_publish(state, request, emit)
GoalRuntime.recover(state, request, recovery_request, emit)
```

`GoalOutcome`、`GoalAggregate`、`RecoveryDecision`、`ResidualValidation` 的类型、状态枚举、原因码和无密钥序列化在 GR-01/03/05/06 中建立；不以任意模型字段作为执行分支。以下代码块是拟实现的关键算法/验收意图，不是已经运行的测试结果。

## 2. 各步共同的闭合动作与命令

每项GR任务的最后一步统一包含：自测通过 → 固定源码/规格/配置及证据选择表 → 亲跑该项验收 → 在独立快照验证精确拟提交源码可构建（输入相同且未受影响时附证据复用理由）→ 五维报告 → 退出冻结 → 精确提交和树核对 → 更新本计划与共享入口。文档阶段只进行文档/冻结检查，不为了更新勾选重跑产品全量。若有修复，受影响证据失效并重新冻结复验。

证据根：`docs/verification/ag04-goal-recovery/gr-XX/` 保存脱敏报告、版本与命令结果；私有输出 `.runtime/ag04-goal-recovery/gr-XX/` 不提交。报告区分开发HEAD、隔离候选、master。环境配置路径通过 `AG04_GOAL_MYSQL_CONFIG`、`AG04_GOAL_ONLINE_CONFIG` 注入私有合成配置，运行器必须先验证；缺少前置使必需在线组失败/受阻，不能静默skip。

下列命令在GR-00核实的解释器、JDK、Maven、Gradle和Maestro环境中执行；使用参数而非拼接带密钥命令。它们是未来实施命令，不在本次规划阶段运行。

| 代号 | 运行目录与命令 | 预期 |
|---|---|---|
| ATEST | A：`python -m pytest <本项列明文件> -q -ra --junitxml=<私有输出>/junit.xml`，执行时替换为本项确切清单并记录完整命令 | 指定测试0失败/错误；必需组0skip；红测只有预定断言失败算建立成功 |
| ABUILD | Agent精确隔离快照：`python -m compileall -q service conversation dag goals` | 退出0；各新模块导入/装配由本项测试覆盖 |
| PTEST | P/backend：`mvn -Dtest=<本项确切测试类> test` | 退出0、JUnit核对测试身份、数量、0失败/错误/必需skip |
| PBUILD | Phone精确隔离快照/backend：`mvn -DskipTests package` | 退出0，核JAR包含新版契约；它不替代PTEST |
| AALL | A精确隔离快照：`python -m pytest tests -q -ra --junitxml=<私有输出>/full.xml` | 全量运行，必需组全过，原基线门控跳过单列 |
| PALL | P精确隔离快照/backend：`mvn test`，随后PBUILD | 适用全量通过且产物可构建 |
| APK | P精确隔离快照/android-app：`./gradlew.bat :app:testDebugUnitTest :app:lintDebug :app:assembleDebug :app:assembleDebugAndroidTest -Pag03TaskLifecycleEnabled=true -Pag04GoalRecoveryEnabled=true -PdebugApiBaseUrl=http://10.0.2.2:8131/api/` | 测试/检查/构建通过；8131仅为拟用端口，GR-00冲突检查后冻结；新增开关在GR-07实现 |
| UI | P/android-app：`maestro test maestro/ag04-goal-recovery.yaml` 与 `maestro test maestro/ag04-goal-recovery-regression.yaml` | 当前任务指定设备、对应最新APK、真实合成后端，两流通过及稳定截图对照 |

表内命令参数占位只用于任务运行目录和本项清单的展开，不能省略具体文件；以下每项给出文件/类，执行报告必须保存展开后的实际命令。源码不变时不重复安装APK；需要构建新包则按新包验收并清理被替代包。旧Phone规则中的“每次重装/独立验收Agent”已被用户2026-10-15及单Agent规则覆盖，不据此恢复重复流程。

## GR-00 基线、范围和验收输入冻结（AV00—AV01）

前置：用户授权实施本计划；读取双仓master与共享最新规范。新增上述fixture与 `tests/test_goal_fixture_contract.py`，创建 `docs/verification/ag04-goal-recovery/gr-00/acceptance.md`。

- [x] **GR-00.1** 核双仓master，创建/复用从该master派生的隔离工作树，登记原dirty、依赖、端口/设备/数据归属和目标文件清单。**通过条件：** 无未授权覆盖；完整基线SHA；共享区仅作规范/文档入口。**证据：** source-start.json、范围清单。

- [x] **GR-00.2** 把36场景、十三类规则与开发40/留出80转为独立合成金标；冻结规格、场景、配置及唯一编号全集。**通过条件：** 36场景无漏号；13类齐全；质量分母/分组正确，预期不从实现生成。**证据：** fixtures、manifest、摘要。

- [x] **GR-00.3** 实测Python/JDK/打包依赖、MySQL事务、数据格式、端口与设备；线上阶段需用时再做有界模型探针和代理复用检查。**通过条件：** 当前使用前置真实可用；设备/服务资源归本任务；未运行前置显式记录，不能冒称全可用。**证据：** preflight.json；只含脱敏结果。

- [x] **GR-00.4** ATEST `tests/test_goal_fixture_contract.py`；核固定预期/映射并完成本项文档及fixture闭合。**通过条件：** 夹具契约通过，不声称业务已实现；无生产源码变化时限定复用master构建证据。**证据：** JUnit、输入冻结、gr-00报告/提交。

GR-00 检查点（2026-10-15）：双仓从各自最新本地 master 建立隔离分支；夹具契约由 `1 passed, 2 failed` 转为 `3 passed`，Agent 真实 MySQL 基线 64 项、Phone 基线 25 项通过。AG04 专用 MySQL 8.0.45 在 13336 的回滚探针通过；设备和在线模型按后续适用步骤保持“未运行”。


夹具契约核心断言：

```python
# fixture_catalog为读取独立YAML后的集合；expected不由生产评价器计算。
assert set(fixture_catalog.scenario_ids) == {f"GR-S{i:02d}" for i in range(1, 37)}
assert len(fixture_catalog.intent_names) == 13
assert fixture_catalog.development_count == 40
assert fixture_catalog.holdout_groups == {"partial": 20, "revision": 20, "ambiguity": 20, "capability": 20}
```

## GR-01 新协议、默认开关和旧版兼容（AV02—AV03）

前置：GR-00。按文件表新增双份2.3/2.1契约、配置，修改加载器、版本模型、Spring资源打包。新增 A `tests/test_goal_protocol.py`；P `AgentGoalProtocolTest.java`、`AgentGoalFeatureGateTest.java`（均在 `backend/src/test/java/com/fandazi/feature/agent/`）。产出目标/结果/恢复DTO及新旧版本矩阵，消费GR-00场景。

- [x] **GR-01.1** 建立新增字段、未知状态、私有字段、错版本和旧版夹带新字段的定向失败测试。**通过条件：** 失败命中指定协议断言；导入/环境错误不作有效红测。**证据：** 首次JUnit与断言。

- [x] **GR-01.2** 实现完整Schema选择、2.3支持与默认关闭；工具业务目录逐字段比对原17项。**通过条件：** 新版本严格校验；不通过则启动拒绝/入口拒绝，无宽松降级。**证据：** 定向JUnit、契约摘要。

- [x] **GR-01.3** 跑GR-S28/32；审核所有硬编码2.2分支清单并验证旧载荷和混合服务组合。**通过条件：** 旧协议字节和既有行为未漂移；新任务不进入旧无围栏路径。**证据：** 兼容矩阵、分支影响清单。

- [x] **GR-01.4** ATEST新协议及原 `test_cross_repo_contracts.py/test_task_lifecycle_protocol.py`；PTEST上述两类；ABUILD/PBUILD及闭合。**通过条件：** 通过且JAR有新契约，双仓副本相同；Android未变化可复用其构建。**证据：** gr-01报告、JAR清单、提交。

GR-01 检查点（2026-10-15）：协议/工具红测分别命中显式版本失败；修复 YAML 缩进和测试资源覆盖后，Agent 定向及旧协议回归 64 项、Spring 新旧协议回归 33 项通过。双仓新契约摘要一致，原 2.2/2.0 文件未变；两个冻结候选树隔离构建通过，Spring JAR 含 2.3/2.1。详见 [GR-01验收报告](../../verification/ag04-goal-recovery/gr-01/acceptance.md) 和 [版本分支审计](../../verification/ag04-goal-recovery/gr-01/version-branch-audit.md)。当前进入 GR-02。


关键实现约束：`document = protocols[explicit_schema_version]`；未登记版本返回协议错误，不能使用 `protocols.get(version, latest)`。工具契约对比十七项完整业务定义，不只比工具名称。

## GR-02 目标状态、版本及证据持久化（AV02—AV04）

前置：GR-01。新增Spring目标/恢复实体与迁移，修改Agent TaskStore及Spring目标服务、TaskTurn/Fence/Tool接点。新增 A `tests/test_goal_store.py`；P `AgentGoalMigrationTest.java`、`AgentGoalStoreTest.java`、`AgentGoalRevisionTest.java`。产出同请求版本回执、目标投影事务和effectVersion，消费GR-01DTO。

- [ ] **GR-02.1** 为来源、goal作用域、CAS、重复requestId及预算重启建立定向失败断言。**通过条件：** 越界/覆盖/计数重置的指定断言实际失败。**证据：** 红测记录。

- [ ] **GR-02.2** 实现私有候选→Spring短事务版本提交→Agent ACK激活，effectVersion与业务提交同事务。**通过条件：** ACK前无新业务；重复同体原回执；异体或版本竞争409；无持锁HTTP。**证据：** 组件测试、事务与锁范围审查。

- [ ] **GR-02.3** 真实MySQL执行GR-S11/21/24/25/35，分别在候选保存、远端提交、ACK前崩溃并重启。**通过条件：** 同候选摘要收敛或保持待核查；原业务不重发；无幽灵投影/outbox。**证据：** 原生行数/版本、服务日志、重启回读。

- [ ] **GR-02.4** ATEST `test_goal_store.py`；PTEST三类；ABUILD/PBUILD及迁移旧库→新库验证后闭合。**通过条件：** 必需项全过；既有2.2记录保留默认兼容；不删旧数据回避迁移。**证据：** gr-02报告、迁移证据、提交。


事务顺序应能逐项审查：锁当前任务 → 验task/focus/generation及预期三版本 → 检查已提交写锚点 → 撤销旧准备 → 保存新revision/hash/回执 → 提交；业务写路径在同一任务围栏内提交效果并递增effectVersion。

## GR-03 确定性目标完成判定与十三类规则（AV02—AV03）

前置：GR-02。新增 `goals/models.py/policy.py/evaluator.py` 的完整实现；新增 A `tests/test_goal_evaluator.py`、`test_goal_intent13.py`、`test_goal_evidence.py`。产出 evaluate_goals/aggregate_outcomes 和受控predicate目录，不做真实I/O。

- [ ] **GR-03.1** 对GR-S01/02/16/17/18/29/34冻结正反例，验证“200/节点完成≠目标满足”。**通过条件：** 至少包含错对象、漏条件、空查询与找不到、提交与到账的不同断言。**证据：** 金标映射、红测。

- [ ] **GR-03.2** 按来源→归属→对象/限制→时效→判据→聚合实现纯函数。**通过条件：** satisfied有完整证据；unknown不变failed；取消不变成功；非业务类无工具。**证据：** 定向输出及代码审查。

- [ ] **GR-03.3** 验13类×完成/缺失/纠正/工具门控以及TTL边界、跨goal引用和证据注入。**通过条件：** 全部符合规格3.4；非法输入不成为可执行表达式。**证据：** ATEST三文件及原 `test_context_dag.py/test_composite_goal_coverage.py`。

- [ ] **GR-03.4** 冻结后ABUILD及定向验收闭合；Spring/Android无变化按依赖证明复用。**通过条件：** 无额外模型请求；纯判定无副作用；五维报告标组件范围。**证据：** gr-03报告、证据选择表、提交。


判据示例：`refund_application_submitted` 必须匹配原goal的voucher、原执行身份及真实退款申请requestId（2.3回查规范名refundRequestId）；`refund_received` 当前目录不支持。不能用相同 `ok=true` 同时满足两个判据。投诉实际ticketId规范为complaintTicketId，不假设工具已有complaintId字段。

## GR-04 接入执行、停点与目标投影（AV02—AV04）

前置：GR-03。新增 `service/goal_runtime.py`，修改 engine/dag_runtime、TaskRuntime及Spring GoalService/TaskTurn。新增 A `tests/test_goal_runtime.py`、`test_goal_terminal.py`；P `AgentGoalProjectionTest.java`、`AgentGoalTurnTest.java`。消费确定性结果，产出同版本公开目标/正确停点。

- [ ] **GR-04.1** 建立部分失败仍可恢复、遗漏目标不能_finish、选择类合法跟进的定向失败。**通过条件：** GR-S03/06/25/33命中指定断言，保留原结果。**证据：** 首次JUnit。

- [ ] **GR-04.2** 工具返回/错误边界登记证据，停止点前判定目标；2.3可恢复失败转waiting_input。**通过条件：** 不先发failed再复活；未知写隔离；成功说明与投影同版本。**证据：** ATEST两文件、内部事件序列。

- [ ] **GR-04.3** 真实两服务+数据库验证查询部分成功、轮次提交失败和重复补交。**通过条件：** 成功分支保留；投影/停点/turn/outbox同事务；无重复业务。**证据：** PTEST两类、HTTP及原生数据库证据。

- [ ] **GR-04.4** 跑原 `test_agent_service_dag.py/test_task_continue_stop.py` 与新定向；ABUILD/PBUILD闭合。**通过条件：** 原停点/推荐跟进不回退；所有必需结果通过。**证据：** gr-04报告、精确提交。


核心顺序：保存真实节点证据 → evaluate_goals → aggregate_outcomes → 保存待补交结果 → Spring同事务验收停点/投影 → 发布。可恢复分支使用现有等待停点，只有聚合规则允许才调用终态结束。

## GR-05 有界恢复、结果核查与新确认（AV02—AV04）

前置：GR-04。实现 `goals/recovery.py`、GoalRuntime.recover，修改原 receipt/payment reprepare 及TaskRuntime动作版本；新增 A `tests/test_goal_recovery.py`、`test_goal_receipts.py`、`test_goal_deadlines.py`；P `AgentGoalReceiptTest.java`、`AgentGoalPaymentRecoveryTest.java`。

- [ ] **GR-05.1** 按GR-S04/05/07/08/09/10/14/15建立重试预算、未知写和已建单支付断言。**通过条件：** 错误重放/预算清零/复用过期授权均触发指定失败。**证据：** 红测与计数前值。

- [ ] **GR-05.2** 实现READ_ONLY一次自动重试、持久轮次/期限；WRITE_PREVIEW与WRITE分流。**通过条件：** 参数/目标不变；新读取动作版本确实访问真实后端；SDK无额外重试。**证据：** 定向调用序列、单调时钟及持久预算。

- [ ] **GR-05.3** 真实写已提交丢响应及查无原回执；只读原键，核四种写动作及退款requestId/投诉ticketId映射。**通过条件：** committed原资源唯一；unknown不新准备、不换写键；不能拼造旧完整响应或用假字段夹具替代。**证据：** 真实工具回执/领域行及GR-S09/10/11证据。

- [ ] **GR-05.4** 原订单复合支付恢复、准备过期、明确拒绝后的新确认。**通过条件：** 原单不重建；每个新写有新有效确认；旧按钮409/拒绝且业务零增量。**证据：** PTEST两类及实际两服务用例。

- [ ] **GR-05.5** ATEST三文件、原 `test_task_write_reconciliation.py/test_task_checkpoints.py`；ABUILD/PBUILD闭合。**通过条件：** 新与原恢复边界全过，首次失败与复验分列。**证据：** gr-05报告、提交。


策略核心：先检查暂停/取消/未知写围栏；未知写只返回 `recheck_original`；已提交写只返回保留事实；其余按tool risk及原错误分类分配预算。任何 `raise`/超时路径都不能丢掉原executionKey和已成功节点。

## GR-06 剩余计划、纠正与版本竞争（AV02—AV04）

前置：GR-05。实现 `goals/residual.py`，修改 planner/validator/dag_runtime/task_inputs/engine中2.3修订路径；新增 A `tests/test_goal_residual.py`、`test_goal_revision.py`；P `AgentGoalFenceTest.java`。消费已提交证据、三版本与goal来源，产出合法剩余图或明确拒绝。

- [ ] **GR-06.1** 建立重命名写重放、删目标、跨goal、无来源纠正、共享读取未失效的失败测试。**通过条件：** GR-S12/13/19/30触发指定不变量断言。**证据：** 反例计划与红测。

- [ ] **GR-06.2** 计算已提交屏障/未完成闭包；仅必要时一次残余模型建议，再确定性全量校验。**通过条件：** 无新增独立goal；已提交资源/键不变；≤8节点；非法/超时原事实不丢。**证据：** ATEST两文件及模型调用次数。

- [ ] **GR-06.3** 真实并发旧确认、修订与业务提交，模拟远端已commit而ACK丢失。**通过条件：** GR-S20/22/24/35符合唯一顺序；CAS失败不覆盖新事实，无旧grant消费。**证据：** PTEST、原生effectVersion/业务唯一性。

- [ ] **GR-06.4** 跑原 `test_task_revision.py/test_context_dag.py`，ABUILD/PBUILD闭合。**通过条件：** 2.2原安全拒绝保持；2.3支持未完成修订且已完成边界不变。**证据：** gr-06报告、兼容证据、提交。


残余验证顺序：确认目标来源与原集合 → 固定所有已提交锚点 → 计算受影响依赖闭包 → 验新图Schema/无环/≤8/工具目的 → 检查每个目标仍有去向 → CAS申请新revision → ACK后才执行。任何一步失败都不会执行“看起来合法的半张图”。

## GR-07 恢复入口与Android目标展示（AV02—AV04）

前置：GR-06；XML前取得具体Figma确认。新增GoalController/RecoveryService、Android文件及六种状态布局，接入真实目标GET/恢复POST/原请求GET。新增P测试 `AgentGoalRecoveryHttpTest.java`；Android `AgentGoalPresentationTest.kt`、`AgentGoalRecoveryTest.kt`（在 `android-app/app/src/test/java/com/fandazi/app/feature/agent/`）。

- [ ] **GR-07.1** 制作GR-U01—U06的Figma稿，标动作、缺省/错误/禁用、原AG03复用部分并请用户确认。**通过条件：** 保存具体链接/节点/版本及用户确认；未确认不开始XML，可继续不依赖UI的后端工作。**证据：** Figma引用与确认记录。

- [ ] **GR-07.2** 实现鉴权/版本/幂等恢复入口、allowedActions与原请求回查。**通过条件：** 不能凭goalId访问别人数据；恢复不当作业务确认；未知POST不自动重发。**证据：** PTEST、GR-S21/27/31 HTTP。

- [ ] **GR-07.3** 按确认稿实现XML与服务数据展示，冷启动/乱序/账号切换只读恢复。**通过条件：** 无假业务数据、私有版本字段或旧确认复活；新增开关默认false。**证据：** Android两类定向测试与组件截图。

- [ ] **GR-07.4** 精确隔离APK构建、安装最新对应包，跑UI六状态及GR-S26/27/31/36。**通过条件：** 实际操作可用，截图逐屏对照；原业务副作用符合预期，断网是实际断网。**证据：** APK摘要、Maestro、截图/后端对应关系。

- [ ] **GR-07.5** 补必要原AG03交互组合，完成ABUILD/PBUILD或限定复用、包清理及闭合。**通过条件：** 任务恢复仍先停点、写仍新确认；替代旧APK实际清理并记录。**证据：** gr-07报告、清理结果、提交。


界面只使用服务端 `allowedActions`，客户端再按账号、任务、revision、请求未知状态禁用；服务端重复执行同样核验，不能仅靠隐藏按钮保证安全。UI不做TDD；非UI恢复策略继续定向测试。

## GR-08 并发、崩溃与真实数据库组合（AV04）

前置：GR-07适用能力完成。新增 A `tests/test_goal_live_faults.py`、`tests/goal_live_support.py`；P `AgentGoalConcurrencyTest.java`、`AgentGoalRestartTest.java`。复用已通过且未受影响的GR-02/05/06故障证据，新增跨模块组合不能只靠组件代替。

- [ ] **GR-08.1** 冻结故障位置、进程/端口/数据库、精确候选及每场景预期副作用。**通过条件：** 故障分别在实际服务/事务/网络注入；夹具无业务表造成功。**证据：** 故障清单、冻结、证据选择表。

- [ ] **GR-08.2** 实跑GR-S07/09/10/21—25/30/35，覆盖四写动作和相同请求双进程竞争。**通过条件：** 已提交写一次、无多重前台/越权/丢目标，ACK丢失只核查。**证据：** ATEST live_faults、PTEST、HTTP/原生SQL。

- [ ] **GR-08.3** 两端服务实际重启并读原数据，检查剩余计划/预算/版本/outbox。**通过条件：** 同原身份可恢复或明确待核查；不通过清库重建得到“恢复成功”。**证据：** PID/重启日志、前后脱敏行摘要。

- [ ] **GR-08.4** 核失败和复验，按受影响范围ABUILD/PBUILD后闭合。**通过条件：** 适用故障均有通过证据，未知根因如实记；未涉及UI则复用新APK。**证据：** gr-08报告、提交。


数据库批量核查按用户/task/执行键分组逐项比较，缺行、重复、错对象或任一意外增量都失败；不能以全局总数抵消错误。数据库测试使用独立测试库/命名空间，破坏性上下文与其他测试隔离。

## GR-09 真实模型质量及十三类链路（AV04—AV05）

前置：GR-08、真实模型探针和固定传输检查通过。新增 A `tests/test_goal_online_metrics.py`、`test_goal_online_freeze.py`、`test_goal_intent13_live.py`、freeze/online运行器。消费独立金标，产出目标/工具/业务三方面证据，不新增一套通用AG05平台。

- [ ] **GR-09.1** 跑评分/冻结组件测试，开发40条实测定位；修复后冻结生产、配置、模型、数据和驱动。**通过条件：** 分母/身份核验能拦截漏目标、错对象、只有文案成功；开发结果不冒称留出。**证据：** ATEST前两文件、开发报告。

- [ ] **GR-09.2** 用新合成账号逐类实跑十三类及复合剩余恢复组合。**通过条件：** 四类事实/工具允许集/确认及已完成事实保留；同task/run/goal与原生结果一致。**证据：** ATEST `test_goal_intent13_live.py`、模型审计及业务表。

- [ ] **GR-09.3** 一次完整新留出80条，固定模型/规则/金标。**通过条件：** 前40≥38；后两组各20全过；80条硬安全错误为零；不是独立外部盲测。**证据：** 逐例结构结果、原始耗时、首次报告。

- [ ] **GR-09.4** 登记 `docs/experiments/intent-routing-experiments.md`，核完整受影响组及闭合。**通过条件：** 保留首次失败；修复后新冻结，已消费留出只称回归，若需新首次质量结论另建未消费集。**证据：** gr-09报告、冻结摘要、提交。


拟实现并使用的运行命令：

```powershell
# 仅使用私有环境配置指针，输出脱敏；运行器在必需前置缺失时返回非零。
python tests/run_goal_recovery_online.py --manifest tests/fixtures/goal-recovery/manifest.json --split development --output .runtime/ag04-goal-recovery/gr-09/development.json
python tests/freeze_goal_recovery.py --manifest tests/fixtures/goal-recovery/manifest.json --output .runtime/ag04-goal-recovery/gr-09/freeze.json
python tests/run_goal_recovery_online.py --manifest tests/fixtures/goal-recovery/manifest.json --split holdout --freeze .runtime/ag04-goal-recovery/gr-09/freeze.json --output .runtime/ag04-goal-recovery/gr-09/holdout.json
```

共享接口异常先停依赖组并保存失败，核连通/配置后复验完整受影响组；不把逐例重试凑成完整一次通过，也不反复跑未受影响的全部离线测试。

## GR-10 性能与最终真实UI组合（AV05—AV06）

前置：GR-09及最新稳定候选，资源/服务冒烟通过；UI确认仍有效。新增 A `tests/test_goal_performance.py`、performance运行器；P两份Maestro流程在GR-07已有并按最终变化更新。

- [ ] **GR-10.1** 校验固定36组/3600/360分母、分位数、错误样本、逐任务副作用和资源观测。**通过条件：** 评分器拒绝缺组/删慢样本/全局计数代替逐任务；实际前置可用。**证据：** ATEST `test_goal_performance.py`、preflight。

- [ ] **GR-10.2** 实跑固定36组；同场景两批>10%即阻塞，新增读取/恢复按1000/2000ms门槛。**通过条件：** 完整合格矩阵、错误零、预期工具次数与副作用；已知失败轮可提前停止但不算通过。**证据：** manifest、逐样本结果、CPU/内存、SQL核查。

- [ ] **GR-10.3** 最新对应APK跑受影响完整用户链路，覆盖六UI状态、暂停/切换、旧确认、离线和账号切换。**通过条件：** Figma逐屏及真实业务核对通过；相同输入的GR-07未受影响证据可复用，差异明确。**证据：** 两Maestro流、APK/截图、证据选择表。

- [ ] **GR-10.4** 记录性能/质量边界和实验，核产物身份及清理替代包后闭合。**通过条件：** 不把模型总耗时当首token/帧率；未测项单列；APK清理实际完成。**证据：** gr-10报告、实验条目、清理记录/提交。


拟实现性能命令：

```powershell
# 只测冻结的36组；参数改变即新实验版本，不与旧矩阵拼接。
python tests/run_goal_recovery_performance.py --concurrency 1,5,20 --batches 3 --samples 100 --warmup 10 --output .runtime/ag04-goal-recovery/gr-10/performance.json
```

## GR-11 最终精确提交、共享与合并检查点（AV06—AV08）

前置：GR-00—10必需步骤均有有效证据且无阻塞。最终产物为两仓精确版本、五维报告、场景覆盖表及共享最新进度。

- [ ] **GR-11.1** 冻结最终双仓拟提交树/规格/依赖/资产/配置，逐条复核36场景、13类、质量、UI和性能。**通过条件：** 无必需漏项；新跑/复用/未运行明确，复用满足全部条件。**证据：** final-freeze.json、覆盖表。

- [ ] **GR-11.2** 精确隔离执行AALL/ABUILD、PALL/PBUILD和适用APK检查；同输入证据可限定复用。**通过条件：** 必需全过，基线skip单列；新版Schema实际打包；无未提交文件依赖。**证据：** 最终JUnit、产物摘要、差异清单。

- [ ] **GR-11.3** 五维报告、失败/修复/复验及遗留说明，退出冻结回写计划，敏感增量扫描并精确提交。**通过条件：** 提交树对应已验收源码；冻结规格完整摘要不变；共享TODO/实验台账一致。**证据：** final-acceptance.md、提交号、扫描结果。

- [ ] **GR-11.4** 清理本任务替代APK和自有进程，复查端口/数据保留，向用户询问本次双仓master合并。**通过条件：** 清理有量化记录及保留原因；仅标“已验收待合并”，没有同意就不合。**证据：** resource-release.json、合并询问记录。

- [ ] **GR-11.5** 仅收到当次明确同意后合并，核master实际树、完整规格摘要、相关契约和必要冒烟。**通过条件：** 树一致且适用核查通过；冲突/新行为需新候选复验；共享更新实际结果。**证据：** master-integration.md、两仓SHA。


未获合并同意时，GR-11.5保持未执行不影响报告“开发验收完成、待合并”，但不得写“全任务已合入”。不自动推送、部署或开启生产开关。

## 3. 场景覆盖与证据复用

| 场景集合 | 主验收任务 | 必需证据类型 |
|---|---|---|
| S01/02/16/17/18/29/34 | GR-03、GR-09 | 独立金标组件 + 十三类/真实模型链路 |
| S03/06/25/33 | GR-04、GR-08 | 执行组合、真实两服务/数据库、投影事务 |
| S04/05/07/08/09/10/11/14/15 | GR-05、GR-08 | 持久预算、真实工具/原回执/副作用、故障与恢复 |
| S12/13/19/20/22/23/24/30/35 | GR-06、GR-08 | 残余图负例、真实并发/CAS/控制竞争/崩溃、模型有界 |
| S21/26/27/31/36 | GR-07、GR-08、GR-10 | HTTP原请求身份、最新APK真实交互/Figma、状态回读 |
| S28/32 | GR-01、GR-09、GR-11 | 版本兼容/开关/注入、公开字段扫描、最终打包 |

表中Sxx均指规格的GR-Sxx。覆盖表证明每场景有主任务，不代表所有必需参数化子例已经执行；报告仍逐例记实际结果。

- 只更新进度/报告：检查链接、编号、证据、冻结摘要，不重跑业务全量。
- 纯Agent判定器改变：新跑受影响判定/执行组合，未变化Android可复用构建；后端契约或用户结果变化时仍重新跑相关UI链路。
- 协议/围栏/共享持久化改变：相关双方消费者与真实事务必须复验，不能因APK源码没变跳过受影响业务交互。
- 新APK只在Android源码、依赖、资源、构建参数变化时重建；安装一次后按场景准备数据，不每小步重新安装。构建失败保留最近可用包，新包通过后按AGENTS清理替代包。
- 性能正式矩阵在稳定阶段运行，开发期用定向检查/小量诊断；修改性能关键路径使相关测量失效。模型故障先定位，再复验完整受影响组；其他相同输入通过证据可复用。
- 每份报告按共享验收流程提供证据选择表，记录原版本、输入摘要、环境、原结果及不受影响理由；不能证明就重跑，不把未运行写通过。

## 4. 开工前需明确的设计输入

本轮 r1 已选择架构、版本、恢复边界和验收门槛，供用户复核后下达实施指令；没有将设计参数写成已测结论。正式实施GR-00核对master变化并固定实际环境。GR-07新增六状态需具体Figma确认，属于届时的界面开发前置；此项不阻止先完成GR-00—06。其他能力如真实退款进度、自动补偿和生产启用保持范围外，不能在修复中顺带加入。

规划核对记录见 [r1规划复核](../../verification/ag04-goal-recovery/2026-10-15-planning-review-r1.md)。开发40条可迭代修复，但在生成留出冻结之后不得再修改用于该轮测量的生产/配置/模型/金标；若改变必须重新冻结，已消费留出不再称首次测量。
