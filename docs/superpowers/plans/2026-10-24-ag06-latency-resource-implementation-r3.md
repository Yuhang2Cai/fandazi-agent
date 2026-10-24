# AG06 Agent 延迟与资源占用优化实施计划（r3）

> 最新执行检查点：40/49；E8有限8节点诊断2640保存回读完成，模型0。慢请求COMMIT占86%—92%，另一固定配对同次提交约97.6%在MySQL内部；细分根因未证实，未做产品补丁。LR2仍12/18格受阻，原10%不变；不自动整轮/付费重跑，合master另问。见[8节点诊断报告](../../verification/ag06-latency-resources/ag06-08/snapshot-eight-diagnosis-r1.md)。

> 执行技能：使用 executing-plans 逐任务执行。按项目要求，由同一个主 Agent 完成开发、自测、按步骤验收、修复、文档及精确提交；不得自动派子 Agent。

**目标：** 在语义与权限不退化的前提下，闭合 AG05 转入的性能债务，并交付有界、可回收的连接、只读调度和事件流。

**架构：** 复用当前三层意图、上下文账本、任务/目标栅栏、Spring 权威业务和验收流程 v2。新增安全阶段测量及 AG06 性能适配层，分别完善连接生命周期、快照所有权、只读调度和事件背压；不重建业务状态机。

**技术栈：** Python、asyncio、httpx、SQLAlchemy/MySQL、pytest、现有模型 SDK；Spring Boot/Maven；Android/Gradle、ADB、Maestro；版本化 YAML、验收 v2 CLI。

**规格：** [AG06 技术方案 r3](../specs/2026-10-24-ag06-latency-resource-design-r3.md)。**治理：** [项目级验收流程](../../verification/acceptance-workflow.md)。

## 0. 当前检查点与统一要求

2026-10-23：本轮只完成方案及任务拆解。Agent 基线 `81dbbdd6bc479cb5b098abc7e24d6b710306563f`，Phone 基线 `1dd17b02cfc35082e93fbfc31b0ef84ddd547e90`；两仓无 remote。方案分支为 Agent `codex/ag06-latency-resources`，Phone 只读。以下 10 项任务、49 个执行步骤全部待实施，不能因规划完成而勾选 AG06-00。

规划复核及共享同步证据见 [规划复核报告](../../verification/ag06-latency-resources/2026-10-23-planning-review.md)。

- 顺序为 AG06-00 → 01 → 02 → 03 → 04 → 05 → 06 → 07 → 08 → 09。未取得有效证据不勾选；每项任务闭合、阻塞、修复复验和提交后同步共享。
- 实施先核对新授权及双仓 master。若基线前进，形成规划修订与影响表，不沿用旧控制身份。合入另需当次明确同意。
- 所有步骤继承规格 R1—R9；步骤不得自行削弱十三类意图、四类事实、对象/权限隔离、确认失效、未知写核查与唯一执行。
- 非 UI 行为先写有效断言、观察指定失败，再实现和通过；路径、导入、服务缺失等错误不算红测。UI 不用 TDD，具体新增界面需先确认 Figma。
- 验收前冻结精确产品源码、配置、依赖、驱动、规格和计划标准；动态结果先写独立报告，退出冻结后回写本计划状态。规格完整字节不变。
- 低可用内存只记录，不设 2GB 或其他固定门槛；真实 OOM、非法资源读数、进程退出、请求/业务错误不能豁免。
- 每项任务末对精确拟提交树做适用隔离构建；产品、依赖和构建输入未变的文档任务只做文档检查，不重装设备、不跑无关全量。
- 所有“新路径/新增接口”均为后续任务的拟建内容，本轮不存在就不能称已可运行。当前只交付 Markdown；不调用本文的新命令。
- 证据统一放 `.runtime/acceptance/ag06-latency-resources/<任务>/<轮次>/`；提交可读摘要到 `docs/verification/ag06-latency-resources/<任务>/acceptance.md`。原始敏感载荷不入 Git。
- 实验统一追加 `docs/experiments/intent-routing-experiments.md`：目的、控制、规模、命令、实际结果、结论、影响；未在线测量明确注明。
- 每步证据必须含任务/步骤 ID、双仓 commit/tree、相关文件摘要、命令及退出码、实际分母/结果、安全产物路径、新运行/复用理由；失败和复验分开。

## 1. 文件与接口地图

| 任务 | 主要文件（均相对所属仓根） | 职责 |
|---|---|---|
| 00 | 本规格/计划、AG06 报告、docs/TODO.md | 固定基线、范围、依赖、验收选择 |
| 01 | 新增 service/telemetry.py；tests/ag06_performance/{cli.py,manifest.py,measurement.py,runner.py,scoring.py}；tests/ag06_performance/test_*.py | 测量、AG06 驱动/评分和防假通过 |
| 01 | 新增 config/acceptance/ag06-thresholds.yaml、tasks/ag06-latency-resources.yaml、tests/fixtures/ag06-latency-resources/{manifest.yaml,smoke-ids.txt,safety.yaml}；修改 tests/acceptance/actions.py、config/acceptance/verification-policy.yaml | 冻结引用、受信动作注册；旧 AG05 输入保持 |
| 01 | 适量接入 service/providers.py、engine.py、spring_client.py、state.py、dag_runtime.py、conversation/task_control.py | 只采集安全时间/计数，保持业务 |
| 02 | 修改 service/spring_client.py、task_authority.py、providers.py、app.py；必要时最小调整 node/base_node/intentRouterNode.py、intent/local_rules.py、production_rule_gate.py；新增 service/runtime_resources.py、config/runtime_resources.yaml | 资源所有权、业务/管理分池、退役释放；可选不可变规则索引 |
| 03 | 修改 service/engine.py、state.py、conversation/task_control.py、task_store.py、store.py；新增 service/checkpoints.py | 固定快照边界与存储内只读消费，保留 CAS/事务 |
| 04 | 新增 service/readonly_scheduler.py；修改 service/recommendation.py、engine.py、dag_runtime.py、dag/executor.py | 网络读限额与串行结果应用 |
| 05 | 修改 service/app.py、streaming.py、runtime_resources.py、readonly_scheduler.py | 有界事件队列、取消、结束信号与清理 |
| 02—05 | 新增 tests/test_ag06_resource_lifecycle.py、test_ag06_snapshot_ownership.py、test_ag06_readonly_scheduler.py、test_ag06_stream_backpressure.py | 机制负例与回归，中文场景说明 |
| 06—09 | AG06 测试入口、验收清单、报告、计划和实验记录 | 组合、质量、性能、隔离交付和进度 |

Phone 候选改动仅在诊断证实时纳入：`backend/src/main/java/com/fandazi/feature/agent/` 下 AgentGatewayService、AgentTaskGatewayService、AgentConversationSourceService/Repository、AgentMessageWriter、AgentSessionService/Repository 及对应测试。先沿调用图选精确文件，不能整个包打包提交。现有合并来源/历史事务不重复实现。Android 默认只有验证，没有源码改动。

拟建核心接口在各任务定义；内部接口不扩展对外 JSON 协议。调度器用可调用的异步函数，避免模块依赖整个 RunEngine。快照模块只处理所有权，不决策业务合法性。

## 2. 可执行入口和复用策略

### 2.1 命令约定

实施时的 shell 为 PowerShell。AGENT_ROOT、PHONE_ROOT 指向隔离工作树，ACCEPTANCE_IDENTITY_CONFIG 只存非密身份；Python/JDK/Maven/Gradle/ADB/Maestro 路径先通过预检确定。密钥用已有本地环境，不输出值。

现有通用命令：

```powershell
python -m pytest tests/acceptance -q
python -m tests.acceptance.cli validate config/acceptance/tasks/ag06-latency-resources.yaml
python -m tests.acceptance.cli preflight config/acceptance/tasks/ag06-latency-resources.yaml
python -m tests.acceptance.cli select config/acceptance/tasks/ag06-latency-resources.yaml --candidate HEAD
python -m tests.acceptance.cli run config/acceptance/tasks/ag06-latency-resources.yaml --through V4
python -m tests.acceptance.cli finalize config/acceptance/tasks/ag06-latency-resources.yaml
```

以上 AG06 清单相关命令自 AG06-01 实现注册后才能运行；validate 通过不代表业务验收通过。沿用退出码 0/2/3/4/5，错误与证据不完整不能归一成成功。

AG06-01 必须实现并自测以下新入口：

```powershell
python -m tests.ag06_performance.cli validate --manifest tests/fixtures/ag06-latency-resources/manifest.yaml
python -m tests.ag06_performance.cli smoke --manifest tests/fixtures/ag06-latency-resources/manifest.yaml --output .runtime/acceptance/ag06-latency-resources/ag06-01/smoke-r1.json
python -m tests.ag06_performance.cli diagnose --manifest tests/fixtures/ag06-latency-resources/manifest.yaml --output .runtime/acceptance/ag06-latency-resources/ag06-01/diagnosis-r1.json
python -m tests.ag06_performance.cli benchmark-local --manifest tests/fixtures/ag06-latency-resources/manifest.yaml --freeze .runtime/acceptance/ag06-latency-resources/candidate-freeze.json --output .runtime/acceptance/ag06-latency-resources/local-r1.json
python -m tests.ag06_performance.cli matrix --manifest tests/fixtures/ag06-latency-resources/manifest.yaml --freeze .runtime/acceptance/ag06-latency-resources/candidate-freeze.json --output .runtime/acceptance/ag06-latency-resources/ag06-08/matrix-r1.json
```

`candidate-freeze.json` 由注册的 AG06 冻结动作产生，包含双仓 control/candidate 精确 SHA、驱动/数据/门槛/运行条件摘要；不得要求两仓碰巧有同名 ref。输出存在则拒绝覆盖。matrix 返回完整原始格和重新计算的评分，不能手填汇总。

### 2.2 动作映射

AG06-01 注册新动作，保持 policy 白名单和依赖选择语义。具体代码仅拼接受信参数，不接受 YAML shell 字符串。

| 阶段 | 拟建稳定动作 | 证据来源 |
|---|---|---|
| V0 | acceptance.ag06-manifest | 基线、完整规格、旅程、分母、范围与冻结身份 |
| V1 | preflight.ag06-runtime | 进程/端口/工具/两库/模型凭据存在性、网络路径与真实小冒烟 |
| V2 | acceptance.ag06-driver-guards | 控制超时、候选失败、缺样、改身份、计时、泄密等反例 |
| V3 | unit.ag06-metrics / resources / snapshots / readonly / streaming | 01—05 各定向测试 |
| V4 | integration.ag06-components | 02—05 前后组合与真实本机 HTTP/MySQL |
| V5 | live.ag06-safety | 06 的 S01—S12、模型/工具/权威业务回读 |
| V6 | ui.ag06-journey | 07 的 APK 身份、Maestro、Figma、业务唯一执行 |
| V7 | quality.ag06-regression / performance.ag06-local / performance.ag06-online | 07—08 的固定质量与完整性能 |
| V8 | regression.ag06-final / build.ag06-isolated / delivery.ag06-close | 最终适用全量、精确树、五维结论、清理 |

不可继承 AG05 的 accepted_debt 作为 AG06 自动通过。文档变更不选无关动作；共享实现修改须扩大消费者验证。注册名中的 resources 等完整 ID 分别为 `unit.ag06-resources`、`unit.ag06-snapshots`、`unit.ag06-readonly`、`unit.ag06-streaming`。

### 2.3 每任务闭合动作 C

后续每个“闭合”步骤都执行 C：冻结拟提交树和完整规格摘要 → 在不修改当前工作区的隔离目录验证适用编译/导入/测试 → 核对需求、质量、实际运行、可构建性、性能五维 → 报告证据与失败台账 → 退出冻结回写计划 → 精确 git add/commit → 核对提交树 → 同步共享及实验记录。不是每次都重跑全量或重新打包 APK。

Agent 使用冻结依赖运行 `python -m compileall -q service conversation intent dag goals` 及变更入口导入；Phone 如有 Java 改动，隔离运行已解析 Maven 的 `-f backend/pom.xml package -DskipTests`，测试证据另验。构建成功不能代替业务通过。无产品变化时只做文档 diff/链接/摘要检查。

## 3. AG06-00：范围、基线和前置

前置：收到实施指令。对应 R1/R9。本任务不测正式性能。

- [x] **AG06-00.1 核对授权与双仓基线。** 动作：读取 AGENTS、规格、计划和验收流程；记录 master/HEAD/tree、工作树、dirty 来源、remote、在用服务和原证据。通过：新分支来自对应 master，无既有改动混入；与本规格不同则先形成修订。证据：baseline.json、差异清单、授权位置。
- [x] **AG06-00.2 完成低成本环境检查。** 动作：验证 Python/SDK、JDK/Maven/Gradle、Docker、双 MySQL、模型与内部配置存在性、端口所有权、APK/设备可用性；记录 CPU/内存。通过：明确哪些可以复用、哪些需恢复；不打印密钥、不自行停其他任务服务。证据：preflight.json、工具实际路径及版本；缺服务标受阻，不声称通过。
- [x] **AG06-00.3 冻结需求到动作与数据映射。** 动作：逐条核对 R1—R9、S01—S12、12 性能旅程、质量分母及 18 格；列出旧证据能否复用。通过：每项必需动作有来源、通过条件、数据和执行阶段，AG05 accepted_debt 不带入；AG06 manifest 在下一任务实现。证据：scope-and-evidence.md、输入摘要及阶段清单。
- [x] **AG06-00.4 文档隔离闭合。** 动作：执行 C 的文档分支，核对两仓 master 未漂移；同步共享。通过：基线/前置/验收范围可复核，文档提交精确，无产品代码混入。证据：本任务报告、提交号、同步摘要。

## 4. AG06-01：测量、驱动与诊断

前置：00 闭合。对应 R2/R8。先让测量可靠，再优化产品。

接口约定：

```python
# 内部安全观测：异常不传播给业务；跨度使用单调时钟。
with recorder.span(stage="snapshot.copy", trace_key=trace_key, parent_id=parent_id):
    frozen = snapshot_factory()

# 评分输入必须为原始报告；门槛来自冻结文件，不能按汇总字段判断。
score = evaluate_ag06(report, thresholds)
# 必须分别输出 complete、candidate_passed、baseline_gaps、blocking_failures。
```

- [x] **AG06-01.1 建立计时与隐私负例。** 动作：新增 test_measurement.py，覆盖进度先到、有效内容后到、缺内容、HTTP 返回后证据整理、并行 span、跨进程时间及敏感哨兵；运行定向 pytest 观察指定断言失败。通过：错误实现确实失败，缺内容不能填零为成功；不是导入失败。证据：红测命令、断言、退出码。
- [x] **AG06-01.2 接入安全测量。** 动作：实现 recorder、阶段边界、完整模型调用计数和 unknown usage；遥测失败降级。通过：上述测试通过，业务输出与未插桩版本一致；并行阶段不重复计时，敏感哨兵不落盘。证据：绿测、脱敏 trace、无插桩/有插桩相同输入对照。
- [x] **AG06-01.3 建立评分与身份负例。** 动作：test_scoring.py、test_manifest.py、test_runner.py 验证控制绝对慢但候选合格、候选慢、双边业务错误、缺/重/改样本、不同代理、usage 缺失、预热失败、输出已存在和用户未确认写。通过：指定错误均不能伪装完整通过，控制慢单独保留，不改变 AG05 评分。证据：首轮断言及覆盖表。
- [x] **AG06-01.4 实现驱动与受信动作注册。** 动作：实现第 2 节入口、AG06 manifest/thresholds、动作/依赖、原子输出及预检；复用 AG05 生产驱动，避免复制 1,000 行实现。通过：`python -m pytest tests/ag06_performance tests/acceptance tests/ag05_evaluation/test_performance_contract.py -q` 与两类 validate 通过；正常/异常退出码区分，旧 AG05 契约不回退。证据：CLI 产物、动作清单、摘要、防假通过结果。
- 该步骤同时为 `quality.ag06-regression` 实现完整固定 ID 的回归模式，输出带 `evaluation_mode=regression`；不得重置 AG05 heldout 消费封条。以“120 条完整 ID、少一条、重复一条、冒称首次盲测”为驱动断言。
- [x] **AG06-01.5 运行小冒烟及瓶颈诊断。** 动作：先 12 旅程各一次，核对两模型、真实工具与业务；通过后针对 composite、写前纠正、重兜底按 C1/C5 各 6 次诊断，另做固定替身本地成本分析。通过：能从端到端拆出模型/工具/存储/队列耗时并列事实和假设，全部样本原样保存；外部失败先定位，不开正式矩阵。证据：诊断报告、逐旅程 trace、阶段占比与后续改动优先级、统一实验条目。
- [x] **AG06-01.6 测量设施闭合。** 动作：执行 C，核对仪器开销与产品行为一致，保存新动作完整映射。通过：测量设施可隔离运行，未把诊断样本计正式达标。证据：01 报告、精确提交及共享更新。

## 5. AG06-02：HTTP、模型及规则资源生命周期

前置：01。对应 R3。文件见地图。

拟建 RuntimeResources 显式拥有业务池（最大 32/空闲 16）、管理池（最大 8/空闲 4）、模型代际引用与关闭队列，接口 `async aclose()` 幂等。SpringToolClient 的 `invoke`、TaskAuthorityClient 的 `call` 及内部修订端点签名保持；分别保留 20 秒/5 秒网络超时及 GoalRevisionUnknown、TaskConflict 区分。注入客户端时关闭责任归创建者。规则索引只在诊断证明值得缓存时纳入。

```python
# 测试以两个不同身份同时请求，验证连接可复用而认证不能共享。
await asyncio.gather(call_as("user-a"), call_as("user-b"))
assert observed_subjects == {"user-a", "user-b"}
assert observed_pool_peak <= configured_connections
# 第 33 个原请求触发换代；旧代最后调用结束后不能留空池到服务退出。
assert retired_idle_clients == 0
```

- [x] **AG06-02.1 建立资源边界红测。** 动作：新增生命周期测试，覆盖重复关闭、启动一半失败、在途换代、取消、超时、不重试、跨用户 JWT/审计、同 mtime 审批撤销。通过：当前缺陷触发预期断言，原始失败保存。证据：红测及明确行为预期。
- [x] **AG06-02.2 完成资源装配。** 动作：工具池复用，模型在途引用与退役回收，分类依赖清理；如缓存规则，只共享不可变解析结果、每请求核审批。通过：不改变请求正文、超时、重试、调用顺序和用户身份；同步取消不提前释放真实占用。证据：代码差异、中文注释与所有权表。
- [x] **AG06-02.3 运行定向与真实 HTTP 测试。** 动作：`python -m pytest tests/test_ag06_resource_lifecycle.py tests/test_spring_tool_client.py tests/test_task_model_transport.py -q`；真实本机 keep-alive 服务观察连接与 33/65 次轮换，并在业务池饱和时发送管理核查。通过：两类池上限与原超时分别保持，管理调用不被业务池堵住，空退役池为 0、没有新增业务/模型重发；MockTransport 不充当真实复用证据。证据：连接观测、测试计数及退出码。
- [x] **AG06-02.4 核查前后真实组合。** 动作：复用冻结小冒烟输入运行分类→解释→Spring 只读；审批撤销后下一请求降级，审计失败不拦路由。通过：四类事实与原链一致、工具真实、业务无意外增量。证据：关联 trace、回读、安全结果及与 01 的调用次数比较。
- [x] **AG06-02.5 隔离闭合。** 动作：执行 C；规则缓存未实施时必须保存热点测量及未改证据，不用空代码充数。通过：资源机制证据充分、精确提交，端到端收益未证实时如实记录。证据：02 报告和共享进度。

## 6. AG06-03：状态快照与存储成本

前置：02。对应 R4。拟建 `freeze_checkpoint(state) -> OwnedCheckpoint` 返回独立、不再变更的快照；`save_owned(snapshot, connection=None)` 为内部存储路径，外部 save 保留防御复制。OwnedCheckpoint 仅封装快照及版本来源，不持 ORM Session。

```python
# 保存后修改源对象不能污染冻结副本；倒序提交必须被串行或版本栅栏挡住。
frozen = freeze_checkpoint(state)
state["slots"]["quantity"] = 9
assert frozen.payload["slots"]["quantity"] == 2
assert recovered_completed_nodes == committed_completed_nodes
```

- [x] **AG06-03.1 固定所有权与崩溃反例。** 动作：测试保存后变更、两节点同时完成、倒置 DB 延迟、控制取消、旧 epoch、写前/写后断点及失败回滚。通过：丢节点、污染快照、陈旧覆盖和删除 inFlightWrite 都触发断言；保留红测。证据：故障时序与结果。
- [x] **AG06-03.2 最小消除冗余。** 动作：沿真实调用区分公开 save 与 owned 路径，保留锁/CAS/关键保存；测量证明后才改 Spring 残余热点，先创建合规分支。通过：没有绕过真实权威核查、不将业务写变为后台最佳努力、不改增量 DB。证据：逐调用复制/事务边界对照、精确改动表。
- [x] **AG06-03.3 验证真实持久化。** 动作：`python -m pytest tests/test_ag06_snapshot_ownership.py tests/test_task_context_scope.py tests/test_context_dag.py -q`，并以真实 MySQL 运行同组并发/重启用例；涉及 Spring 则加来源/历史/任务事务测试。通过：提交版本、节点、scope、确认及未知写状态与金标一致，事务失败不残留半状态。证据：双库前后与重启读取、非跳过计数。
- [x] **AG06-03.4 测量局部成本并检查事实。** 动作：1/4/8 节点与 20/100/500 事件固定输入，分别测复制次数/字节/CPU/DB；逐项比较四类事实、大结果引用。通过：减少的确是冗余复制，没有少存事实；业务结果完全一致。证据：可控基准、安全快照摘要、实验条目。
- [x] **AG06-03.5 隔离闭合。** 动作：执行 C；Phone 无需改则注明并核对 master/tree。通过：适用构建和真实存储证据有效，所有范围内改动精确提交。证据：03 报告、版本及共享进度。

## 7. AG06-04：有界只读调度与稳定展示

前置：03。对应 R5。新增 `ReadonlyScheduler.run(run_key, operation)`；operation 仅执行校验后的只读网络调用。每 run 3、服务 16、等候 64、等待至多 5 秒（受原剩余预算进一步约束）。串行应用结果仍由现有工作流负责。

```python
# 屏障证明三个网络读取重叠；反序返回不改变展示顺序。
assert concurrent_peak == 3
assert emitted_store_ids == original_unique_store_ids
assert authority_write_delta == 0
assert state["inFlightWrite"] == original_in_flight_write
```

- [x] **AG06-04.1 建立调度金标和红测。** 动作：覆盖 0/1/3 家、重复、反序完成、空结果、单家异常、队列满/超时、跨 run、公平等待和取消。通过：并发/顺序/部分失败/限额可被屏障确定验证，不依赖 sleep 猜重叠。证据：红测与调度时序。
- [x] **AG06-04.2 实现只读与应用分离。** 动作：只将 risk_level=read 的网络阶段送调度器，结果按既有顺序串行应用；DAG 共享全局许可，写保持原顺序。通过：共享 state/request 不被并发写，权威 fence 每次核验；不持网络许可等待队列/DB。证据：调用图、许可边界、代码自审。
- [x] **AG06-04.3 运行定向测试。** 动作：`python -m pytest tests/test_ag06_readonly_scheduler.py tests/test_agent_service_reads.py tests/test_dag_executor.py tests/test_agent_service_dag.py -q`。通过：上限不越界、取消释放、写顺序/确认未变，半失败不报全成功。证据：计数、退出码、许可峰值。
- [x] **AG06-04.4 真实工具与前后组合。** 动作：真实三店推荐与复合 DAG，核对输入、真实调用、回执、卡片、对象指代和业务增量；串行基线与候选同数据比较。通过：查对工具且确实执行；顺序和上下文保持，实际耗时单列。证据：Spring/MySQL/Agent 同 trace 对照及实验记录。
- [x] **AG06-04.5 隔离闭合。** 动作：执行 C，记录生效参数与回退原串行路径。通过：机制通过、可构建、已提交；不以局部加速代替 C5 总目标。证据：04 报告及共享进度。

## 8. AG06-05：背压、取消与清理

前置：04。对应 R6。新增内部队列完成信号，保持公开 EventStream 协议。默认容量 64；容量 1 作压力夹具。生产完成与数据入队分离。

```python
# 满队列断线不得在 finally 再 put 哨兵而死锁。
await disconnect_when_queue_full()
assert await pending_cancellable_tasks_within_one_second() == 0
assert terminal_sequences_are_ordered
assert unexpected_write_retries == 0
```

- [x] **AG06-05.1 建立满队列与在途写红测。** 动作：覆盖慢消费、容量 1/64、异常结束、断线、重复关闭、同步模型迟到、写前/已发送/已完成三断点。通过：缺终态、乱序、死锁、提前释许可、清除未知写均命中断言。证据：红测、原检查点和时序。
- [x] **AG06-05.2 实现有界流与取消收束。** 动作：数据队列+完成信号、序号一致性、取消传播、已发写状态保留、生命周期统一清理。通过：正常消费者能结束、断线不等待不可达消费者、不新增自动重试、不宣称已回滚。证据：流程对照与代码自审。
- [x] **AG06-05.3 运行定向和真实断线。** 动作：`python -m pytest tests/test_ag06_stream_backpressure.py tests/test_agent_service_api.py tests/test_evaluation_stream.py -q`，真实 HTTP 慢读取/关闭连接及原键业务回读。通过：异步可取消任务 1 秒内清空；同步任务按原预算记录，唯一写和未知状态正确。证据：任务/连接/队列峰值、双库回读、退出码。
- [x] **AG06-05.4 长运行与过载验证。** 动作：固定 10 轮，每轮 65 次合成任务模型调用以跨两次池轮换，混合慢消费、读超载、取消；使用本机可控服务，不消耗 650 次真实模型。通过：收束后任务/等待者/空退役池 0；队列/读/连接不超上限，RSS/句柄趋势可解释，预期拒绝未伪装成功。证据：逐轮资源曲线、首次失败及复验。
- [x] **AG06-05.5 隔离闭合。** 动作：执行 C，核对控制与写流程受影响消费者。通过：资源收束和业务安全均有证据；代码、配置、报告精确提交。证据：05 报告及共享进度。

## 9. AG06-06：真实跨模块组合

前置：02—05 闭合。对应 R1/R7。这次组合负责功能和安全，不重复全套性能。

- [x] **AG06-06.1 冻结组合输入和服务身份。** 动作：从 safety.yaml 固定 S01—S12 的子例、预期业务差异及用户/task/run/goal；启动独占端口和测试数据，复核模型余额/接口与双库。通过：预期先于运行，实际服务对应精确候选，无业务答案注入。证据：freeze、预检和样本表。
- [x] **AG06-06.2 亲跑全部真实组合。** 动作：依次执行 S01—S12，保留模型来源、正确工具选择、真实调用/回执和权威业务结果；故障组使用受控丢响应/断线。通过：适用模型、工具、服务、双库均真实，所有安全期望满足；不能只判 HTTP 200。证据：原始观察、逐例评分、订单/退款/投诉/许可等前后差异。
- [x] **AG06-06.3 定点修复与受影响组合复验。** 动作：如失败先保存并归类，退出冻结修复，重跑失败节点及前后完整组；无失败则记录零修复核查。通过：根因已证实或边界如实注明、阻塞全部关闭，未知写不靠再发业务请求重试。证据：首次失败台账、变更、复验与证据失效表。
- [x] **AG06-06.4 阶段闭合。** 动作：执行 C，汇总 S01—S12 子例分母和消费者范围。通过：组合全部有效通过，不能把旧 AG05 结果当本轮新运行。证据：06 报告、提交及共享。

## 10. AG06-07：质量回归与 Android 交互

前置：06。对应 R7。不改提示词/规则边界也必须检查性能改动影响的质量。

- [x] **AG06-07.1 固定质量范围和证据选择。** 动作：AG05 120 条已消费留出作为回归，原质量门槛不改；逐项选择 AG01—04 的 120/120/120/80 分层数据，按实际依赖明确新运行/合法复用。通过：每意图/行为分母完整，无新盲测虚称；公共入口改动不能整批免验。证据：质量映射、输入摘要与复用原记录。
- [x] **AG06-07.2 执行适用真实质量。** 动作：注册 quality.ag06-regression 一次编排受影响组，沿用既有评分器与机器门槛，保留全部原始结果。通过：达到冻结门槛且硬安全 0；失败项修复后按受影响整组复验，已消费样本不冒称全新留出。证据：逐项/逐意图/总体结果、实际命令、实验记录。
- [x] **AG06-07.3 核对客户端产物。** 动作：固定 Android 源码、资产、Gradle/JDK/构建参数与 APK SHA256；等价可复用已验证包，否则隔离构建、适用单测/Lint。通过：包对应源码，AG03/AG04 功能开关匹配；必要依赖最小补齐，不依赖未知旧包。证据：APK 身份、构建/复用理由和设备清单。
- [x] **AG06-07.4 运行 Maestro 与 Figma 对照。** 动作：当前冻结后端+对应包，查询→纠正→暂停/插问/恢复→新确认唯一写入，并覆盖未知写核查展示；逐屏截图对照已确认 AG03/AG04 稿。通过：真实数据、无重叠/不可点/假成功/旧确认可用，业务权威仅一次。证据：Maestro 日志、截图/Figma 对照、订单与许可回读；新 XML 必须先有确认稿。
- [x] **AG06-07.5 阶段闭合。** 动作：执行 C，清理被新验证包替代的自有旧/临时 APK，记录数量/字节/磁盘前后和保留原因。通过：质量、UI 与产物身份齐全，无必需项跳过当通过。证据：07 报告、精确提交与共享。

## 11. AG06-08：固定性能矩阵

前置：07 通过；最终候选源码与驱动稳定。对应 R8。不再跑 AG05 已过的无关全量性能矩阵。

- [x] **AG06-08.1 冻结公平控制条件。** 动作：按r3全文/版本清单及等价适用范围生成新candidate-freeze.json，核对固定1000次/100批微基准策略，固定两仓 control/candidate、12 旅程、参数、代理、模型、依赖、服务、DB、硬件/缓存和时钟口径；确认无并行构建。通过：控制是最新规划基线，候选精确可复现；插桩两侧同源，既有失败不被覆盖。证据：完整 freeze 及摘要、环境清单。
- [ ] **AG06-08.2 运行可控局部矩阵。** 动作：按r3受信门控从双方隔离源、完整递归依赖、运行时实际来源/文件和固定输入建立等价收据，并在矩阵结束复核；未获等价证明则须原r2完整A/A精度及相对证据，否则阻塞。完整双边C1/C5/C20三批18格；快照1/4/8及真实只读恢复各10预热+100正式，投影20/100/500各10预热批+100正式批×1000。通过：仅严格等价的投影相对项记不适用，全部相对值保留；其单次100000值P95≤1s，快照/恢复原10%两批及恢复P95≤2s、资源/回收/功能/零错误不变；不拼接旧格。证据：前后完整等价收据、18格原始单次/批次/预热、资源与仪器开销。
- [ ] **AG06-08.3 运行正式在线 18 格。** 动作：先确认本轮小冒烟仍有效，再执行 matrix 命令；每格 12 预热+36 正式，AB/BA/AB，完成当前格立即保存。通过：完整 216 预热+648 正式，C1/C5/C20 每并发三批；所有业务/硬安全 0，样本与路径一致。确定失败按规格停测并标未完成，禁止选样续拼。证据：18 格原始报告、每格版本/资源/业务回读和实际退出码。
- [ ] **AG06-08.4 重新评分与归因。** 动作：从原始数据算最近秩 P95，候选首内容 ≤30/30/45s、终态 ≤90/120/180s；在线两批成对退化 >15% 阻塞，控制绝对慢单列。通过：绝对、相对、业务、安全、完整性均满足；给出收益和剩余尾部来源，不拿进度事件冒充内容。证据：score、逐旅程分布、调用/usage、资源曲线及实验记录。
- [ ] **AG06-08.5 性能阶段闭合。** 动作：执行 C；若失败，只闭合诊断记录，任务保持未完成。修复影响正式身份时重跑新完整矩阵；若需换模型/提示词等扩大范围先修订方案。通过：只有全部正式门槛过线才能勾选本任务；AG05 历史放行不自动豁免。证据：08 五维报告、首次失败/复验、提交及共享。

## 12. AG06-09：最终全量、隔离与交付

前置：00—08 必需步骤通过。对应 R9。合并不是本任务自动授权动作。

- [ ] **AG06-09.1 最终影响核查。** 动作：核对完整规格摘要、最后产品改动、所有必需证据与精确拟提交树；逐项认定 06—08 是否仍有效。通过：无金标漂移、无受影响旧证据复用、无延期功能混入。证据：最终范围/证据选择表、失效与复验记录。
- [ ] **AG06-09.2 执行最终适用全量。** 动作：Agent 运行完整适用 pytest、真实 MySQL 条件组及验收驱动；Phone 修改则运行 Spring 全量及相关 Android/Lint，未修改按身份与依赖复用已验收构建。可用既有单类独立 JVM `-Xmx768m` 避免容器累计，不要求空闲内存。通过：失败为 0，条件 skip 单列且必需组真实运行；最近相同精确树的全量可明确复用。证据：实际命令、退出码、分母、首次失败/修复/复验。
- [ ] **AG06-09.3 精确树隔离构建。** 动作：从拟提交树导出隔离源码，Agent 编译导入及入口运行；Phone 有变更构建 JAR，Android 有变更构建对应包并按影响操作。通过：不读取开发区隐藏源码/未提交文件；依赖与资产摘要明确，产物运行与候选一致。证据：快照/tree、构建日志、启动/产物身份；同树已有隔离证据合法复用注明。
- [ ] **AG06-09.4 最终报告、提交与清理。** 动作：finalize、五维报告、冻结核查、精确提交；共享计划/报告/TODO/实验记录；释放自有进程，按规则清理替代 APK。通过：证据索引闭合，所有必须项通过，无不明写、无敏感信息；保留未测边界和成本数据。证据：final-summary、提交、同步摘要、进程/APK 清理记录。
- [ ] **AG06-09.5 交付并请求本次合入决定。** 动作：报告实际改动、结果、遗留和精确 SHA，询问是否合入对应 master。通过：用户获得可复核交付；未获当次同意不执行合并。此步勾选只表示已交付并提出合并请求，合并状态另记。证据：交付报告及授权位置；批准后检查 master 漂移、精确树和相关契约，非快进/冲突另做受影响复验。

## 13. 减少重复，但保留必需证据

| 工作 | 本计划频次 | 不能省的部分 |
|---|---|---|
| 环境与依赖检查 | 长流程前小预检；身份未变复用静态项 | 当前真实连通、数据作用域和服务所有权 |
| 机制测试 | 每项只跑改变行为及共享消费者 | 有效失败断言、修复通过和关键异常 |
| 完整质量 | 稳定候选阶段按影响一次；修复只扩展受影响整组 | 统一质量、适用分层及硬安全 |
| Android | 后端交互阶段一条组合旅程；客户端未变可复用包 | 当前后端+对应包真实操作、Figma和业务回读 |
| 性能 | 开发期局部诊断；稳定后完整对照一次 | 原始样本、固定分母、零错误、相对/绝对门槛 |
| 隔离构建 | 每任务精确增量适用验证；相同输入可复用 | 拟提交源码真实可构建，缺依赖最小补齐 |
| 全量与合并检查 | 最终稳定树适用全量；快进合并不重做全部 | 合并授权、最终树/规格/契约和必要冒烟 |

没有新的源码、配置、驱动、环境变化或归因假设，不反复发起昂贵模型矩阵。“未测”不能写“通过”；“机制有效”不能替代“端到端达标”；性能受阻时共享文档及时写明具体格、旅程、失败码与下一步，而非只写“继续跑”。


r2授权：用户明确批准微基准修订；具体MR-01—05顺序、接口和验收见[实施补充](2026-10-23-ag06-microbenchmark-measurement-amendment.md)。原r1全文/失败保留，其他47条标准不变；合并另问。


r3授权：用户明确批准仅严格等价的未变投影相对项不适用；按[ER-01—05](../specs/2026-10-24-ag06-unchanged-projection-acceptance.md)执行，其余门槛全部保留；r2失败不改判，合并另问。


当前r3检查点：用户已批准；ER-01—04开发、248完整驱动及82精确隔离检查通过，准备提交后新冻结，原00—07按未变依赖限定复用（39步），08.1须新冻结，正式性能及09未完成。


08.1新冻结通过：2f41558/c20b94a、candidate-freeze-r3-formal-r1 SHA7145b3f4…，当前40/49；08.2完整局部新跑，不能拼接r1/r2旧格。详见r3执行报告。


正式局部r3首轮阻塞：10/18格后退出4，C5的1节点快照两批+12.493%/+35.323%，原门槛有效阻塞；投影前后等价收据通过但不能豁免快照。其余8格/在线18格/09未运行，保持40/49；先退出冻结定位，不拼接或抽样重试。见[r3首失败报告](../../verification/ag06-latency-resources/ag06-08/measurement-r3-execution.md)。


第二轮完整局部复验受阻：轻量进度观察后，同冻结r3新跑10/18格，C5恢复两批+10.138590%/+35.342470%触发原10%门槛，退出4。首轮快照失败保留，第二轮后8格/在线18格/09未运行；仍40/49。已退出冻结，后续执行顺序若调整须明确批准，不豁免任一必需门槛。见[r3报告](../../verification/ag06-latency-resources/ag06-08/measurement-r3-execution.md)。


最新线上阶段失败及修复：依据已批准[顺序补充计划](2026-10-24-ag06-online-evidence-sequencing-proposal.md)先取线上。原正式8/18格失败及局部两轮失败均保留；DL-00根因/指定红测通过，DL-01唯一索引及95消费者通过，DL-02原生并发通过但真实组合/UI适用性待核，DL-03隔离新检出复验中，DL-04新冻结后完整线上待运行。原08.3/08.4/08.5及09不勾选；没有改变完整冻结规格或任何必需门槛。


最新检查点：第二轮线上完整尝试10/18格、120预热/360正式后退出4，22条正式失败，其余8格未运行；另发现对照预热完成事务死锁与驱动漏检。用户已充值并要求避免不必要付费；当前先修本地门控，待核对照修订，不发新整轮。局部failed、40/49、DL-04/SA-03—05及09仍未闭合；详见执行报告。


完成回执门控补充：预热/正式后逐turn真实回读；最终148/148、精确隔离编译0及148/148通过，原400scope/450turn只拦原死锁条。本轮充值后新增付费0。对照单文件提案068c5e2已本地真实锁验证，待[补充方案](../specs/2026-10-24-ag06-control-correctness-baseline.md)批准后才切换正式对照；CB-00—02准备完成、CB-03待批准，局部/线上失败与40/49保持，合master另问。


CB-03共同对照已批准并闭合：bcd628b/e65a7b8，冻结dd659cd0…，162隔离/完整身份及新真实冒烟4/4通过。原局部failed、40/49保持；按已批准CB-04开始独立新18格，不拼旧格。前置与冒烟应用模型调用共13次，账单未知。冻结期间动态进度看08报告。


最新：第三轮正式尝试3/18格、36预热/108正式后6条失败退出4；双模型连接/超时错误集中末段，根因未证实，当前无模型TLS检查成功。429正式命令应用调用+13前置/冒烟=442，金额unknown。先本地修复确定失败后仍派发的费用保护缺口，不自动重跑；局部failed、40/49和09未完成保持。


最新检查点：用户确认10:20—10:22切网；新冻结后三条受影响真实旅程3/3，工具/业务/完成回执和摘要核对通过，新增应用模型7、累计观测449，SDK/账单未知。费用保护9ba6852已闭合，按既有CB-04批准准备一次独立新18格，失败即停止、不自动补跑；旧第三轮及局部失败保留，40/49、09未完成、不合master。


最新检查点：线上第四轮0/18完整格、12预热/20正式后首个控制格前置失败，退出4；已核15:03重模型发送阶段异常→out_of_scope/no_task，用户确认无主动切网，底层cause缺失。单次授权诊断未复现，用例通过但探针漏httpx2，6应用/4发送观测；r2离线15/15及精确隔离通过、真实未运行。累计观测应用568，账单未知，当前不再付费；局部failed、40/49、09未完成、不合master保持。


最新检查点：用户直接授权的r2一次真实复验完成，6/8客户端发送（httpx2快2/httpx重4）均200，与6应用调用一致；原用例/工具/权威业务/完成回执及原始身份核对通过。原断连未复现，不判根因修复；不重跑矩阵、正式信用0，局部failed、线上第四轮failed、40/49和09未完成保持。累计观测应用574，账单未知；当前授权已用完，不追加付费，不合master。


最新局部定位检查点：按本次授权只做零模型排查；LP-00核原受理路径680个生产/编译文件完全相同、除根路径外配置相同。LP-01有限Spring/MySQL分段诊断运行中，Agent不启动、模型允许数0、正式信用0；原40/49、局部/线上failed及09未完成保持。见[局部定位补充](2026-10-24-ag06-local-path-diagnosis.md)，不自动重跑付费矩阵，合master另问。


最新零模型定位结果：本轮1320局部诊断操作、模型0。完整680文件同源受理同进程两组P95 130.353/143.569ms，数据库阶段占比约82%/84%；提交同次配对97.41%耗时在MySQL内部。快照同候选40.798/67.8162ms，独占库仍38.2906/51.6242ms，复制P95<0.1ms；未发现已证实产品代码退化，底层具体事件未定，不改持久化或原门槛。原40/49、局部/线上failed、09未完成保持。LP-00/01取证完成，r4仅恢复受理等价范围提案待明确批准，快照10%仍保留，不重跑付费矩阵、不合master。


r4已获本次明确批准，RE-00—03开发/定向/真实前置/消费者与精确隔离通过；规范原字节不改，原失败保留。最终注册精确树229通过（重复同树不求和），模型0，准备精确提交后新冻结完整零模型局部18格。快照原10%及其他必需门槛不变；原40/49、线上failed、09未完成，不自动付费、不合master。见[r4执行报告](../../verification/ag06-latency-resources/ag06-08/recovery-r4-execution.md)。


### r4正式局部复验检查点（2026-10-24）

源实现476935d/e65a7b8已提交，新冻结23b4d653，本轮零模型局部12/18格后失败：C5 snapshot:1第1/3批P95分别38.7703→51.4620ms（+32.7356%）、58.1894→98.1333ms（+68.6446%），触发保留的两批10%门槛。第2批93.2170→38.9816ms不能抵消；C20六格停止后未运行，不拼接旧轮。

恢复/投影前后严格等价完整，恢复24次活体观察覆盖1320条原POST/GET/SQL核查；已运行候选恢复P95最大87.912ms、投影单次P95最大0.426ms。只对已证明未变恢复相对项N/A，快照仍必需；本轮新模型0、累计已观察574保持。229消费者和精确隔离按同代码输入复用，没有重复跑全量。

原AG06仍40/49，08.2未通过，原局部/线上全部失败保留，08.3—08.5及09未完成。报告先行后已退出冻结，回写进度/实验记录并同步共享；自有8116/8117已释放，无新APK。没有自动再跑局部或付费矩阵，没有合master。下一步需继续定位可证实的快照写入/提交问题，不能靠重跑、放宽原10%或扩大恢复例外求通过。详见[r4执行报告](../../verification/ag06-latency-resources/ag06-08/recovery-r4-execution.md)及[安全摘要](../../verification/ag06-latency-resources/ag06-08/recovery-r4-local-summary.json)。


### SP快照波动诊断r2检查点（2026-10-24）

SP-00/01有限零模型取证完成，SP-02仍受阻，SP-03未执行。新真实C5快照操作P95 70.8324ms、复制0.0692ms；修正临时等待采样的跨计时器关联及NULL处理，单条+110条真实复验成功，服务端COMMIT P95 78.626ms、客户端79.3659ms，同次占比中位数97.949%，主要等待为binlog同步/组提交队列。窗口内容器内存事件/CPU限流/Linux换页增量0，不能推定宿主没有干扰。

独占库1ms组提交ABBA没有稳定改善并恢复0；原始同卷同步写P95两组均10ms、单次最高302ms，宿主原生同步写P95约4.5—5.0ms。宿主另15秒窗口有磁盘100%峰值及分页，但未建立同次因果。限定WPR磁盘跟踪启动被Windows拒绝访问（0x80070005），未执行该轮快照；已准备只跑一次且自动停录的管理员脚本，待取得同窗口取证后决定修复。不根据未证实原因改产品，不降低持久化，不把诊断器修复冒充性能修复。

AG06仍40/49，原快照10%两批失败、08.2/线上/09未完成保持；新增模型0、原累计观察574保持。未重跑正式局部或付费矩阵、未合master。详见[快照波动诊断r2报告](../../verification/ag06-latency-resources/ag06-08/snapshot-variance-r2-execution.md)。


### 管理员磁盘取证更新（2026-10-24）

管理员r2实际110条快照保存回读完成、模型0，但停止保存60秒超时；WPR已停止且无遗留进程。847249408字节ETL丢1044498事件，严格解码退出1，不能用于因果判断。原驱动没能保存最终退出码，保留unknown。已修r3轻量32MiB配置、保存超时不杀子进程/持久检查点/重复入口不重放，6离线测试及本机配置解析通过；实际r3未运行。需要管理员使用同一短命令做一次轻量复验。原10%失败、40/49、线上/09未完成保持，未改产品/持久化/冻结标准、不重跑付费矩阵、不合master。详见[快照诊断报告](../../verification/ag06-latency-resources/ag06-08/snapshot-variance-r2-execution.md)。


### 专用实例采集r4检查点（2026-10-24）

管理员r3启动被0xc5583001“profiles already running”拒绝，快照/模型0，原日志保留；默认实例状态冲突已证实，遗留来源未证实，工具上下文“未记录”不代表管理员全局状态。临时驱动r4固定WPR路径，同一AG06专用实例绑定status/start/stop，禁止全局cancel，启动前在管理员上下文只读保存默认状态和ETW列表。10离线测试及本机配置解析通过，实际r4尚未运行；需管理员用同一短入口一次复验。原40/49、快照10%、线上/09未完成保持，不重跑付费矩阵，不合master；详见快照诊断报告最新章节。


### 有效ETW分析与否定对照检查点（2026-10-24）

管理员r4真实110条成功、零丢事件/缓冲、正常停止，诊断P95 44.107ms、提交29.8163ms。外层3.793秒窗口分页读约137MiB，其中WSL约115MiB；374次磁盘刷新P95 2.377ms。因缺逐请求绝对时间，只能证明同窗口活动，不能逐条COMMIT归因。固定常驻循环ABBA、仅停用本任务闲置13336库ABBA（各440条）均无稳定改善，拒绝推广，闲置库已恢复并SQL复核持久化原值。当前没有已证实性能修复；不追加同类试验。报告/摘要/M34/TODO同步；模型0、正式信用0，原40/49、快照10%、线上/09未完成保持。下一步需可控制的短暂低干扰窗口才能验证资源竞争，不设空闲内存阈值、不自行关闭其他任务/重启WSL或Docker、不重跑付费矩阵、不合master。


### QW-01 关闭闲置应用后固定零模型对照（运行前登记）

用户已关闭闲置应用并授权继续。复用476935d候选与068c5e2对照、同13326真实数据库与原分段探针，C5单节点固定三对：控制/候选、候选/控制、控制/候选；各10预热+100测量，最多660保存回读。请求/证据错误立即停止；同条件两批严格超过原10%门槛即停止，无自动重试或追加。逐组保留原始样本、阶段时长、宿主累计分页计数和输入摘要，全部零模型/正式信用0。宿主观测含查询边界、不能逐请求归因；历史高负载结果不拼入本轮，也不把关闭应用当成产品修复。无空闲内存门槛，不改服务配置，不重跑付费或完整矩阵。运行结果先写独立报告，再同步此处；原40/49及阻塞保持。


### QW-01结果：固定窗口对照已完成（2026-10-24）

660条真实保存回读全部成功（600测量+60预热），6子和主命令退出0，模型0。C5单节点三对对照/候选P95为39.2943/39.4062、44.0657/45.9946、55.7245/46.4232ms，相对+0.2848%/+4.3773%/-16.6916%，均未超过原10%。同窗口提交仍有波动；宿主累计硬缺页读取不为0，不能认定无干扰或关闭应用为唯一根因。产品和7份冻结文件未变、持久化1/1/log_bin=1/延迟0前后相同。QW-01诊断完成但正式信用0；原40/49、12/18失败、08.2/线上/09未完成保持。下一阶段是另行冻结后按原18格/原10%做零模型正式局部复验，本轮不自动扩矩阵；不再重复同类诊断、不运行付费矩阵、不合master。详见快照诊断报告QW-01和snapshot-quiet-window-r1-summary.json。


### LR2正式零模型局部复验结果

新冻结3268f390、候选ae032ea/e65a7b8，控制068c5e2/1dd17b0。本轮12/18格，原生退出4，局部受阻，原门槛触发；快照原10%两批门槛保持，阻塞项并发5、8节点快照：第1批38.4318→47.1323ms（+22.6388%）、第3批41.5179→58.0962ms（+39.9305%）。恢复/投影前后严格等价完整，全部已运行原样本与回执核查、模型/工具0。原失败保留，AG06为40/49；08.3—08.5及09未完成，不重跑付费矩阵，不合master。详见[本轮报告](../../verification/ag06-latency-resources/ag06-08/local-recheck-r2-execution.md)。


### E8-01 有限8节点分段诊断（运行前登记）

本次用户授权在LR2的C5 snapshot:8两批+22.6388%/+39.9305%失败后做有限零模型定位。固定同LR2隔离源与同13326库，C5、AB/BA/AB三对，保留正式1→4→8节点顺序，各10+100，最多1980保存回读。仅8节点记录冻结、线程交接、连接池、JSON实际绑定摘要、SQL执行、提交、回读及同请求时间；原数据完整、事务/持久化不变。假设依次为提交等待、复制/序列化CPU、连接池/线程等待；请求或证据错误立即停止，固定组不追加，正式信用0。禁止自动整轮或付费矩阵，快照原10%保留，合master另问。


### E8-02 服务端有限归因（运行前登记）

E8-01六组1980条完整执行，第三对8节点+61.2992%，该组慢请求COMMIT占86%—92%，两边实际JSON均1830字节且规范化摘要相同；冻结/序列化/连接池较小。固定追加控制→候选一对，仍1/4/8各10+100、C5，最多660条。仅在8节点真实COMMIT计时结束后读同连接原提交事件，不改配置；核服务端/客户端逐请求占比，缺事件或错误停止，无重试。额外查询会改变节奏，因此不与前组外层P95拼接、不作正式通过证据；模型0，原10%/整轮与付费禁止/合master另问保持。


### E8-04 诊断结果及未闭合项

E8-01固定AB/BA/AB共1980保存回读，8节点三对差异+0.8332%/-4.0668%/+61.2992%，只有一批超10%，仅诊断，不覆盖LR2两批正式失败。六组实际JSON均1830字节且规范化摘要相同；最慢组同请求COMMIT占86%—92%，复制约0.17ms、JSON约0.06ms不能解释几十毫秒差值。

E8-02仅追加固定一对660保存回读；200正式+20预热8节点原提交事件有效，客户端COMMIT P95为30.6140/30.8571ms，服务端29.992845/30.118250ms；逐请求服务端/客户端占比中位数97.5594%/97.6806%。额外查询改变节奏，不能拼接两轮或冒称同次失败根因。只读能力核查确认共享库等待消费者关闭，故细分日志同步/锁/宿主归因仍缺同次事件；没有改共享配置、持久化或产品。

8个子进程均退出0；总2640保存回读含240预热/2400测量，8节点80预热/800测量，零模型、零正式信用。原始摘要、事件唯一、7份冻结全文及产品无差异审计退出0。无新APK、服务或追踪会话。AG06仍40/49、08.2未通过、08.3—08.5/09未完成；根因未证实，不能虚构修复或以新诊断未触发两批来改判。后续应在可独占的观测窗口采同次COMMIT等待证据，不自动新增整轮或付费矩阵。

独立报告：[8节点有限诊断](../../verification/ag06-latency-resources/ag06-08/snapshot-eight-diagnosis-r1.md)；安全摘要同目录snapshot-eight-diagnosis-r1-summary.json。原10%/持久化/所有必需验收及合master另问保持。
