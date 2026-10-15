# 饭搭子多轮任务切换与恢复实施计划

> 执行方式：使用 `executing-plans`，同一主 Agent 顺序完成开发、自测、冻结、按步骤验收、修复、精确提交和文档回写。项目用户规范优先于技能默认的多Agent流程；不另派开发或验收Agent。

**目标：** 同一会话可安全插入、暂停、取消和恢复任务，保留任务事实与停点，防止错误填槽、确认串用和重复业务执行。

**架构：** Spring管理任务目录、焦点版本、持久控制命令与业务资格；Agent管理检查点、输入归属和执行代次；沿用AG02账本与原DAG，通过短事务栅栏及幂等回执完成跨服务交接。

**技术栈：** Python/FastAPI/Pydantic/SQLAlchemy/MySQL、Java/Spring/Flyway、Kotlin/XML、版本化YAML、pytest/JUnit/Maestro；不新增工作流平台或向量库。

**规格：** [AG03技术方案](../specs/2026-10-12-ag03-task-lifecycle-design.md)，版本`ag03-task-lifecycle-r2`。日期2026-10-12。状态：TL-00夹具/基线已验收提交，TL-01已按步骤验收提交，TL-02已按步骤验收提交，TL-03已按步骤验收提交，TL-04已按步骤验收提交，TL-05已按步骤验收提交，TL-06已按步骤验收提交，TL-07已按步骤验收提交，TL-08已按步骤验收提交，TL-09已按步骤验收提交，TL-10已按步骤验收提交；TL-11后端342项及隔离package通过，Agent编译/1659项收集通过，最终必需回归、精确提交和本次双仓master集成已闭合，合入后适用复验通过；下文命令和数量为验收要求，只有报告核对通过后才勾选。

本次r2在任何TL步骤开始前修正设计基线，保留TL-00至TL-11和60个步骤编号；新增S21—S26，场景总数26。原r1的文档核查仅说明当时交付，不代表本轮发现的问题已被产品测试覆盖。见[二次复核报告](../../verification/ag03-task-lifecycle/2026-10-12-design-review-r2.md)。

## 当前执行检查点

2026-10-12：用户授权从TL-00顺序执行r2计划，合入master前另问。Agent沿用方案分支，Phone从`0b057716667b183677682e225153b8c513df1ca5`创建同名分支，目录`D:/project/phone-agent/.worktrees/codex/ag03-task-lifecycle`。TL-00已完成夹具/基线按步骤验收并提交：Agent `18287b949f2ef9a9e97c27e10aff9e38977ea33d`，Phone `e145cddab6b313db0f7a791fd036b20bdbde3427`；夹具38＋跨仓34、隔离编译0/package0，功能场景运行0。TL-01已验收：Python97/Java26、隔离编译/package通过，Agent `a38dd4bcaf30d8d05ccfc50eabdd953bc3975a54`、Phone `035c82616751c2352bc242d9fbf575e6f26b58ba`；[TL-01报告](../../verification/ag03-task-lifecycle/2026-10-12-tl-01-acceptance.md)。TL-02已验收：隔离Python91/H2 30/MySQL18、编译/package及同JAR真实JWT重启回读通过；Agent `baa7c709de1419fe3696dcf2a03354446b85ee4d`、Phone `4a01301d41b54cdd5d1df7323563628afd8b82ad`；[TL-02报告](../../verification/ag03-task-lifecycle/2026-10-12-tl-02-acceptance.md)。TL-03已按步骤验收提交，TL-04已按步骤验收提交，TL-05已按步骤验收提交，TL-06已按步骤验收提交，TL-07已按步骤验收提交。详见[TL-00报告](../../verification/ag03-task-lifecycle/2026-10-12-tl-00-acceptance.md)。以下原“本轮文档范围”是方案阶段记录，不限制本次已授权的开发；验收标准保持r2。

TL-03已验收提交：隔离Python91/H2 51/MySQL39、compileall/package通过；Phone `e43ba41437d01e49fc9551e972b2dbc9228ab033`、Agent `e4721630e9c6db41fec9e40676450ecfbfd71347`。[TL-03报告](../../verification/ag03-task-lifecycle/2026-10-12-tl-03-acceptance.md)。仅组件控制通过，真实Agent/跨库/模型/UI/性能仍待后续；TL-04已按步骤验收提交，TL-05已按步骤验收提交，TL-06已按步骤验收提交，TL-07已按步骤验收提交。

TL-04已按步骤验收提交：Python91/H2 84/MySQL63、隔离compileall/package退出0，真实MySQL双连接竞争通过。Phone `f37e9832f1af9eccace4d43843bcbd96e20ccd1f`，Agent `f520b30d3251ede17c940692015d003a531e5487`；报告与冻结记录已同步共享。TL-05已按步骤验收提交，TL-06已按步骤验收提交，TL-07已按步骤验收提交。


## 当前安排与前置记录

方案基线：Agent master `58a3314973c611e1482612a1863b5f9d8352afe8`；Phone master `0b057716667b183677682e225153b8c513df1ca5`。Agent已从该master新建`codex/ag03-task-lifecycle`，目录`C:/Users/caid0/.codex/worktrees/ag03-task-lifecycle/-Demo-master`。Phone本轮只读，实施TL-00时再核对最新master并记录新分支起点。

本轮文档范围：本计划、配套规格、`docs/TODO.md`、`docs/verification/ag03-task-lifecycle/`文档核查记录。项目共享副本为`D:/project/-Demo-master`同路径，禁止覆盖共享AGENTS、其他方案或原dirty。无需修改Phone代码/台账或AG02签名证据；共享8080/8091、专用MySQL和设备均不启动、不改动。本轮不运行模型实验，不能引用AG02通过数替代AG03验收。

| 任务 | 交付 | 当前状态 | 前置 |
|---|---|---|---|
| TL-00 | 双仓基线、场景金标和证据模板冻结 | 已按步骤验收并提交 | 方案审阅及实施指令 |
| TL-01 | 2.2协议和新工具传输契约 | 已按步骤验收并提交 | TL-00 |
| TL-02 | Spring任务目录、版本与私有查询 | 已按步骤验收并提交 | TL-01 |
| TL-03 | Spring持久控制命令和焦点交接 | 已按步骤验收并提交 | TL-02 |
| TL-04 | 工具栅栏、确认撤销及权威执行回读 | 已按步骤验收并提交 | TL-03 |
| TL-05 | Agent控制收件箱、安全停点与恢复 | 已按步骤验收并提交 | TL-04 |
| TL-06 | 输入归属解释、事实隔离及十三类门控 | 已按步骤验收并提交 | TL-05 |
| TL-07 | Android任务入口、历史及新确认展示 | 已按步骤验收提交：87/lint/双APK、八屏及受影响换号复验；清理43包 | TL-06、相关Figma确认 |
| TL-08 | 并发、崩溃、晚响应与写入不明验收 | 已按步骤验收提交：551/46/15、原生两库/双进程/真实写入及模型故障 | TL-07 |
| TL-09 | 真实模型/服务组合链路与留出质量 | TL09已按步骤验收并精确提交：707/58复用、31含一次完整定向复验、15故障、首次120全门槛及目录安全通过 | TL-08 |
| TL-10 | 固定条件性能及最新APK Maestro | 已完成：6300/630、423单测/lint/双APK、指定10场景八屏及实际断网/换号通过；清理4包478017256字节，精确提交Agent 4c69725da59b / Phone 68466a03f24d，原失败及测量局限保留。模型额度影响TL11最终在线回归 | TL-09 |
| TL-11 | 最终精确构建、回归、清理和交付 | 60步骤、精确提交和本次双仓master集成已完成；合入后规格状态行摘要缺陷恢复原文，隔离104全过、master原失败1及编译通过；448/1179非文档对象无漂移，原失败及42基线skip保留 | TL-10 |

## 全局约束与验收方法

- 不新增业务意图或业务工具。意图顺序、本地整句审核规则、十三类定义及原17工具集合保持；`decisionNode.py`、`routerNode.py`和历史实验保留。
- 每会话最多一个前台非终态任务、五个暂停任务；歧义不按最近任务猜测；取消不能撤销已提交业务事实。
- `conversationTaskId`区别于DAG task_id；一个task可有多个run，最多一个非终态run。恢复在途run沿用原键，已结束推荐的追问新建同task run；终态run不复活。trace/source/turn按输入独立，版本各司其职。
- 生命周期控制与普通轮次受理分开；只撤销受影响task的确认，普通确认、无变更短回复及取消后台任务不得误伤前台。恢复先核验停点/写入事实并取得只读许可，再重查对象/资格、重准备/新确认；uncertain不重发。
- 2.2内部run和工具栅栏同时启用；旧2.0/2.1活动run不迁移，旧契约原字节不变。2.2不能绕回无栅栏旧工具入口。
- 控制候选必须返回两个合法决策分，领先分0.90/差值0.15；自由文本先归属后填槽，新请求从原文区间截取。60开发/120新留出（60明确控制跟进＋30非控制＋30歧义），质量分母及门槛按规格9冻结，均非实测。
- 所有新增模块、公开函数、重要分支、测试及配置写准确中文注释；不提交密钥、权重、真实用户数据或原未提交内容。
- 每步先记录前置提交、范围、原dirty及共享依赖；红测须触发固定业务断言，导入/命令/环境错误不算建立成功。非UI代码按适用TDD；Android按确认Figma到XML，不采用UI TDD。
- 每Task完成自测后冻结精确拟提交树及规格/金标，在不改开发工作区的隔离Git快照执行适用构建与验收。报告先记录命令、退出码、版本、实际输出和证据，再勾选本计划；修复退出冻结并重跑受影响场景。
- 证据报告：`docs/verification/ag03-task-lifecycle/YYYY-MM-DD-tl-NN-acceptance.md`；安全JSON/公开摘要可提交，私有日志/配置/截图原件放任务`.runtime/ag03-task-lifecycle/`。真实模型实验统一追加`docs/experiments/intent-routing-experiments.md`。
- 定向测试只覆盖本步，阶段结束组合回归；最终必需AG03场景不允许skip。基线环境门控skip逐项说明，不能当通过。五维分别报告需求、质量、实际运行、可构建性、适用性能。
- Android新增UI须先确认Figma，验收使用与冻结源码一致的最新APK；默认保留测试应用数据以覆盖恢复，只有明确的合成冷启动用例才重置本任务应用。不卸载无关应用、不清理其他任务设备状态；同字节且未受影响的安装证据可复用。新包通过后按规范清理替代/临时APK并记录统计。
- 未获本次明确同意不合入master；方案编制授权不扩大为代码实施、生产留存、部署或推送授权。

## 文件与接口分工

以下均为拟新增或拟修改的实现清单，不代表已创建源码。Phone相对路径以`D:/project/phone-agent`为仓库根。

| 模块 | 拟文件 | 职责 |
|---|---|---|
| 权威协议 | Phone `contracts/agent-protocol-v2.2.yaml`、`agent-tools-v2.yaml`；Agent `config/contracts/`镜像/manifest/source说明 | 控制请求、事件、任务投影、带栅栏工具传输；旧协议哈希不变 |
| Spring目录及轮次 | `backend/src/main/java/com/fandazi/feature/agent/AgentTaskEntity.java`、`AgentTaskRepository.java`、`AgentTaskRegistryService.java`、`AgentTaskController.java`；`AgentTaskRunEntity.java`、`AgentTaskTurnEntity.java`及仓储、`AgentTaskTurnService.java` | task—run一对多、普通轮次受理/完成、唯一租约、版本CAS及只读目录 |
| Spring命令 | 同目录`AgentTaskCommandEntity.java`、`AgentTaskCommandRepository.java`、`AgentTaskControlService.java`、`AgentTaskReconciliationService.java`、`AgentTaskEventOutbox.java` | 预备/回执/提交、重对账和事件投递 |
| Spring栅栏 | 同目录`AgentTaskFenceService.java`、`InternalV2ToolController.java`、`InternalV2ToolRequest.java`、`AgentTaskToolBridge.java`、`AgentToolReceiptController.java`、`AgentTaskPaymentPreparationService.java`及内部控制器 | 当前代次校验、按task撤销、共用17工具执行/领域逻辑、执行回读和已有订单支付重准备 |
| Spring既有接入 | `AgentSession.java`、`AgentSessionService.java`、`AgentGatewayService.java`、`AgentConversationSourceService.java`、`ConfirmationGrantService.java`、`ConfirmationGrantEntity.java`、`AgentV1ToolBridge.java`、`AgentToolSchemaValidator.java`、`AgentServiceClient.java`、`AgentProtocolValidator.java`、`AgentConversationCompletionService.java`、`AgentEventService.java`、`AgentHistoryService.java` | 2.2受控受理/完成、任务事件水位、来源先于归属、拒绝旧入口消费新凭证；不整体改写旧服务 |
| Spring迁移 | `backend/src/main/resources/db/migration/V2026101201__conversation_tasks.sql`、`V2026101202__task_control_commands.sql` | task/run/turn/command/outbox、焦点/代次/凭证绑定；TL-00先检查版本未占用，有冲突明确改号并更新冻结清单 |
| Agent控制 | `conversation/tasks.py`、`conversation/task_store.py`、`conversation/task_control.py`、`conversation/task_interpreter.py`、`service/task_controls.py` | 类型、收件箱/检查点事务、安全停点、控制解释、私有控制端点与无工具回复 |
| Agent既有接入 | `service/app.py`、`models.py`、`contracts.py`、`state.py`、`engine.py`、`providers.py`、`conversation/session.py`、`facts.py`、`dag/executor.py` | 协议装配、代次检查、恢复原节点、事实作用域和HTTP栅栏传播 |
| Agent配置/迁移 | `config/task_lifecycle.yaml`、`database/schema/006_task_control_inbox.sql` | 默认关闭、合成限制、解释阈值、控制收件箱、轮次认领/完成回执与检查点CAS |
| Android | `android-app/app/src/main/java/com/fandazi/app/feature/agent/AgentTaskModels.kt`、`AgentTaskRepository.kt`、`AgentTaskControlPolicy.kt`、`AgentTaskViewHolder.kt`；既有`AgentModels.kt`、`AgentViewModel.kt`、`AgentRepository.kt`、`AgentHistoryRecovery.kt`、`AgentChatFragment.kt`及对应XML | 当前/暂停任务目录、版本化控制、历史只读和新确认 |

接口命名冻结：`TaskControlInterpreter.interpret(query, directory, checkpoint, source_ref) -> TaskDecision`为纯建议；`TaskControlHandler.apply(command) -> ControlAck`只保存控制检查点；`TaskControlStore.apply_once(command, checkpoint, public_events) -> ControlAck`原子持久；`TaskDirectoryClient.get_admission(turn_id, scope) -> TurnAdmission`核验普通轮次许可，`get_committed(command_id, scope) -> CommittedControl`只核验生命周期命令；`apply_once`同时处理退出墓碑，不接受迟到ack反转退出。TaskFence/TurnAdmission等类型在`conversation/tasks.py`定义，私有凭证不进入TaskDecision。

Spring `AgentTaskRegistryService.directory(scope)`返回含任务事件水位的TaskDirectory；`AgentTaskTurnService.admitTurn(scope, request)`与`complete(turnId, result)`管理普通轮次许可/幂等完成；`AgentTaskControlService.prepare(scope, request)`、`commit(commandId, ack)`管理生命周期命令；`AgentTaskFenceService.requireCurrent(fence)`在工具及完成事务核验不可变TaskFence。校验/幂等/领域执行集中复用，不能复制v1业务分派。请求ID同键异文409，不更新版本；价格/凭证不由调用方任选。

## TL-00 基线、金标与验收冻结

**交付：** 可复现双仓起点、固定场景金标、测试驱动接口和验收证据模板。覆盖TS-S01至TS-S26的预期，不执行产品迁移或业务。

**文件：** Agent新增`tests/fixtures/task-lifecycle/scenarios.yaml`、`manifest.json`、`tests/task_lifecycle_harness.py`、`tests/test_task_lifecycle_fixture_contract.py`；Phone新增对应测试夹具；报告新增`tl00-freeze.json`。不复制真实用户历史。

- [x] TL-00.1：重新读取本规格和两仓master，记录完整SHA；Agent方案分支若基线变化先评估，Phone新分支必须从其当时master创建。保存原dirty清单、端口/AVD/数据库归属、范围、合成事件/幂等记录保留窗口及已提交前置；通过条件是起点可核对且没有从实验或dirty派生。
- [x] TL-00.2：为S01—S26各写固定合成身份、资源、输入/故障阶段、期望task/run/phase、允许工具、业务增量和失败原因；将S18的13×6组件与真实模型样本分开编号。manifest存各数据SHA及spec版本，红测故意篡改任务归属，须触发`任务金标归属不一致`断言。
- [x] TL-00.3：实现驱动`run_case(case_id, *, transport, fault=None) -> CaseObservation`，transport只取`component/live`；输出`task_ids, run_ids, turns, focus, slots, facts, phases, commands, event_watermarks, tool_receipts, unique_executions, business_delta, error_codes, source_refs`，另外只读`frozen_expected`来自调用前的冻结金标。facts按任务公开投影四类事实；限制键来自已验证事实而非给Slots新增未支持字段。live必须从真实接口/数据库读取，不可拿金标替身当观测；组件替身明确标注。
- [x] TL-00.4：运行`python -m pytest tests/test_task_lifecycle_fixture_contract.py -q`，26个场景均有输入/预期/证据字段且SHA校验通过；命令退出0。报告记录schema检查并明确尚未运行26个功能场景。
- [x] TL-00.5：冻结拟提交树，在Git归档重跑夹具校验及编译；仅提交夹具、驱动、报告和本任务进度。报告先写“夹具/基线通过，功能未验收”，再勾选TL-00；Phone提交另记，master不变。

测试契约示例（这里的Observation字段由本任务驱动定义）：

```python
def test_frozen_case_defines_no_write_during_switch(frozen_cases):
    # 预期来自冻结规格，不能从实现返回的工具列表反推允许写入。
    case = frozen_cases["TS-S01"]
    assert case["business_delta"] == {"orders": 0, "refunds": 0, "complaints": 0}
    assert case["resume_keeps_original_conditions"] is True
```

## TL-01 2.2协议与带栅栏工具传输

**交付：** 新协议严格校验及旧协议原字节兼容；此时功能仍默认关闭。

**文件：** 新增权威/镜像两个YAML，修改manifest及服务协议选择；测试`tests/test_task_lifecycle_protocol.py`、Phone `backend/src/test/java/com/fandazi/feature/agent/AgentTaskProtocolContractTest.java`。读取现有`service/contracts.py`与`AgentProtocolValidator`，不通过放松旧additionalProperties实现。

- [x] TL-01.1：冻结task/run/turn许可、目录水位/事件补读、命令退出/对账、支付重准备、control_reply和工具栅栏字段；旧2.0/2.1、旧工具YAML SHA保存。用新增2.2完整合法样例对原校验器建立红测：指定断言`合法2.2必须可校验`失败，不能以导入错误算红测。
- [x] TL-01.2：实现2.2独立Schema、内部控制和新版工具传输，沿用17个业务名称/payload允许集；未提供任何栅栏、未知动作、伪造身份/价格/授权字段严格拒绝。
- [x] TL-01.3：运行`python -m pytest tests/test_task_lifecycle_protocol.py tests/test_cross_repo_contracts.py -q`及`mvn -q -Dtest=AgentTaskProtocolContractTest test`，旧哈希全部相同，新权威/副本相同，缺字段/多字段测试通过；退出码均0。
- [x] TL-01.4：冻结双仓拟提交输入，在隔离归档执行上述测试及Agent编译、Spring package；报告分别给出旧兼容和新schema通过，不能声称调度功能已实现。
- [x] TL-01.5：精确提交权威Phone契约后再提交Agent镜像与适配，登记组合SHA、报告并更新进度；不得把旧契约重新格式化进提交。

```python
def test_old_protocol_does_not_accept_control_fields(contracts, legacy_request):
    # 新权限只能来自新协议，不能借可选字段穿透原入口。
    legacy_request["context"]["taskAdmission"] = {"conversationTaskId": "synthetic-task"}
    with pytest.raises(ContractViolation):
        contracts.request(legacy_request)
```

## TL-02 Spring任务目录、版本与只读查询

**交付：** 任务归属/epoch、唯一焦点、五暂停上限及只读投影；没有业务执行副作用。

**文件：** 目录四类及第一迁移；修改AgentSession/SessionService；测试`AgentTaskRegistryTest.java`、`AgentTaskDirectoryHttpTest.java`、`AgentTaskMigrationTest.java`。禁止只在进程内Map保存任务。

- [x] TL-02.1：先建立S07/S08/S09的金标断言：重复前台被拒、越权不可见、超容量的插入/暂停被拒且已有任务交换可行；旧实现不满足时指定状态/数量断言失败。
- [x] TL-02.2：实现session行锁下task—run一对多与单个在途run、focusVersion/taskVersion和目录水位；五个paused不含terminal，稳定排序不用于歧义绑定；明确404与409，不泄露存在性。
- [x] TL-02.3：运行`mvn -q -Dtest=AgentTaskRegistryTest,AgentTaskDirectoryHttpTest,AgentTaskMigrationTest test`；用真实任务MySQL重复同一session的并发建立，须最多一个active；只读GET工具调用/业务增量均0；S21推荐run结束后task仍可跟进，查询task结束则清空其焦点。
- [x] TL-02.4：隔离精确快照运行迁移、定向测试/package，重启Spring后目录仍可回读；数据库仅本任务合成范围，迁移失败不清空原库。
- [x] TL-02.5：报告记录H2单测与真实MySQL证据的区别、命令/退出码/计数，精确提交并回写；未跑真实库不得勾选本Task完成。

```java
@Test void cannotReadAnotherOwnersTask() {
    // 任务ID不是访问凭证；具体合成用户与任务由冻结夹具建立。
    assertEquals(404, http.directoryAs(otherUser, ownerSession).statusCode());
    assertEquals(0, observations.businessWrites());
}
```

## TL-03 持久控制命令与焦点交接

**交付：** 生命周期控制的提交/安全退出及普通轮次许可，失败/超时不虚报完成。

**文件：** 命令/控制/重对账/outbox五类及第二迁移；测试`AgentTaskControlTest.java`、`AgentTaskCommandHttpTest.java`。Agent控制在本步用明确替身测试接口，真实跨服务留待TL-05/TL-08，功能不得部署启用。

- [x] TL-03.1：先覆盖S01/S06/S07/S10：目标版本错409不改焦点，同requestId同正文只一次推进，异文409，取消后台不动前台资格（S22），普通受理不同于控制预备（S25）；建立指定版本/状态红测。
- [x] TL-03.2：实现控制预检/预备/回执/提交/安全退出，按规格7.2限定重试与needs_attention；同时实现admitTurn/complete及持久单执行租约。只更改受影响task，普通确认不撤销自身grant；完成投影与outbox原子提交，不持锁等待模型/HTTP。
- [x] TL-03.3：运行`mvn -q -Dtest=AgentTaskControlTest,AgentTaskCommandHttpTest test`，注入回执丢失/重复/伪造/旧版本、安全退出与迟到ack（S23）、普通轮次完成补交（S25），唯一结果可回读；租约和重试到期不产生业务执行。
- [x] TL-03.4：冻结快照定向验收及package，验证控制本身无准备/业务写工具；记录每个prepared/ack/commit版本和原停点。
- [x] TL-03.5：精确提交命令状态机、测试和报告；只标组件控制通过，真实跨库对账仍待后续步骤。

```java
@Test void repeatedCommandDoesNotAdvanceVersionTwice() {
    // 重试必须读取首次命令，不重新暂停、撤销或生成新输入来源。
    var first = controls.prepare(userId, sessionId, request);
    var again = controls.prepare(userId, sessionId, request);
    assertEquals(first.commandId(), again.commandId());
    assertEquals(first.focusVersion(), again.focusVersion());
}
```

## TL-04 工具栅栏与确认撤销

**交付：** 旧代次在业务提交前被拒、恢复必须新确认，结果不明可读权威执行事实。

**文件：** 新栅栏服务、v2控制器/DTO/桥、receipt控制器；修改ConfirmationGrant两类、AgentV1ToolBridge以拒绝旧入口消费新grant。测试`AgentTaskFenceTest.java`、`AgentTaskGrantIsolationTest.java`、`AgentTaskReceiptTest.java`。

- [x] TL-04.1：建立S05/S13/S15/S17红测：旧task/focus/generation仍能写、新grant走旧入口、购买确认串支付须拒绝；补正常确认仍可写、暂停后新准备不能读旧缓存、支付重准备不新建订单的正例，冻结执行键及数量。
- [x] TL-04.2：按session→task→run/turn→command→grant→execution核对/统一相关锁序；栅栏校验、凭证消费、领域写入和执行记录同一Spring事务。取消/暂停/切换只撤销相关task未消费grant，取消后台不影响前台；提取共用17工具领域/幂等路径并回归旧协议。实现绑定原订单/支付停点的内部支付重准备，核验越权/已支付/重复请求/限流，只签新凭证不支付。
- [x] TL-04.3：实现内部执行记录只读回查：核验JWT/本人会话/原执行键，只返回提交状态、资源ID与安全摘要，不接受模型指定SQL/任意用户；查不到不能断言未执行。不是第18个模型业务工具。
- [x] TL-04.4：运行`mvn -q -Dtest=AgentTaskFenceTest,AgentTaskGrantIsolationTest,AgentTaskReceiptTest test`；真实MySQL双连接竞争“控制先提交/业务先提交”各一组，须旧写拒绝或业务恰一次，无死锁/跨HTTP长锁；隔离package退出0。
- [x] TL-04.5：报告区分HTTP接收次数和唯一执行次数，精确提交并回写。未核对真实竞争时保持待验收，不以mock锁测试替代。

```java
@Test void oldGenerationCannotCreateOrder() {
    // 先提交暂停栅栏，再发送原代次；订单和执行记录均不能新增。
    fixture.commitPause();
    assertEquals("CONFLICT", v2Tools.call(oldGenerationCreateOrder).code());
    assertEquals(0, fixture.newOrders());
    assertEquals(0, fixture.newExecutions());
}
```

## TL-05 Agent安全停点、收件箱与恢复

**交付：** task停点和在途run可幂等恢复，推荐终态run后的追问分配新run，旧响应及已完成节点不重放。

**文件：** `conversation/tasks.py/task_store.py/task_control.py`、`service/task_controls.py`、006迁移；修改state/app/engine/providers/dag executor。测试`tests/test_task_control_store.py`、`test_task_checkpoints.py`、`test_task_execution_fence.py`。

- [x] TL-05.1：先对S02/S04/S11/S12/S14/S21/S25建立行为红测：暂停后原run/slots/已完成节点必须保留、旧响应不得推进下一工具；导入不存在类不算红测成功。
- [x] TL-05.2：实现TaskDecision/TaskFence/TurnAdmission/ControlAck/CommittedControl类型、可信task—run归属和同库apply_once事务；相同commandId同内容回读、异内容拒绝；pending事件、检查点和ack共同提交，不将prepared私有凭证写公开账本。
- [x] TL-05.3：每次模型结果应用/工具/完成核对轮次许可及代次；控制安全停点ack，uncertain保留。区分awaiting_followup和在途run恢复；新鲜读取/准备先持久推进actionVersion，同一逻辑调用重试不换键；已有写节点保持原键。完成持久回执补交Spring后才发布有效任务投影。
- [x] TL-05.4：运行`python -m pytest tests/test_task_control_store.py tests/test_task_checkpoints.py tests/test_task_execution_fence.py -q`，真实MySQL事务回滚/重复命令与原AG02短事务回归通过；隔离compileall退出0。
- [x] TL-05.5：冻结并验收task—run关系、taskVersion、轮次来源、工具发送/执行和四类事实，精确提交；报告标明本步尚未完成真实模型控制识别。

```python
def test_resume_does_not_repeat_completed_write(task_harness):
    # 场景先完成第一个写节点，再暂停；恢复只能处理剩余节点。
    seen = task_harness.run_case("TS-S14", transport="component")
    assert seen.unique_executions["first_write"] == 1
    assert seen.phases["remaining_goal"] == "waiting_confirmation"
```

## TL-06 输入归属、事实隔离与十三类规则

**交付：** 输入归属先于填槽/确认，普通确认与控制分流，跟进新run仍分类，任务事实不互相污染。

**文件：** `conversation/task_interpreter.py`、`config/task_lifecycle.yaml`；修改session/facts/engine及无工具control_reply出口。测试`tests/test_task_input_ownership.py`、`test_task_context_scope.py`、`test_task_intent13_matrix.py`。

- [x] TL-06.1：冻结S03/S07/S18/S19和60条开发语料：等待退款原因遇“先查营业时间”、投诉正文含取消、取消订单、纯问候、两个暂停候选等；指定错误填槽/错任务断言建立红测。
- [x] TL-06.2：实现按钮/确认→审核整句→严格类型字段→语义归属→一问澄清；自由文本先归属，候选必须两个合法分数，缺候选/非法/低分不改状态。新请求仅取原文码点区间；新run沿用原分类器，task跟进表不符则插入/澄清，新目标分类失败不先暂停原task。
- [x] TL-06.3：按可信task—run索引和goal归属投影有效对象/限制/纠正，pending只来自在途节点；终态pending/grant不复制。短回复不覆盖原业务trace/确认，FAQ工具插问新建task；显式返回指令保存原来源/目标版本，成功后只恢复焦点/停点（S26）。
- [x] TL-06.4：运行`python -m pytest tests/test_task_input_ownership.py tests/test_task_context_scope.py tests/test_task_intent13_matrix.py tests/test_context_intent_rule_matrix.py -q`；13×6=78新增组件断言及原AG02矩阵分别记录，不能相加当真实模型次数。
- [x] TL-06.5：隔离快照定向回归/编译及抽查实际序列化模型请求，确认未携带其他任务私有字段；报告/精确提交/进度回写。提示词/阈值更改同步实验版本，未在线测量明确标记。

```python
def test_inserted_question_is_not_refund_reason(task_harness):
    # 临时目标必须属于新任务；原退款原因等待仍然存在。
    seen = task_harness.run_case("TS-S02", transport="component")
    assert "reason" not in seen.slots["refund"]
    assert seen.business_delta["refunds"] == 0
    assert seen.task_ids["refund"] != seen.task_ids["store_info"]
```

## TL-07 Android任务入口、历史与确认展示

**交付：** 可见、可操作且只读恢复的任务目录，旧确认失效可辨认。

**文件：** 上述Android新文件、既有聊天文件/XML；新增`AgentTaskControlPolicyTest.kt`、`AgentTaskHistoryRecoveryTest.kt`和`android-app/maestro/ag03-task-lifecycle.yaml`。不写UI TDD。

- [x] TL-07.1：基于已确认聊天Figma绘制/确认当前任务条、暂停列表、处理中及过期按钮状态；记录Figma文件/node/截图与确认。未确认只做设计，不能开始XML；此依赖不阻塞本轮方案编制。
- [x] TL-07.2：实现只读目录水位、任务事件补读、taskVersion/focusVersion归并和控制requestId查询；恢复不带旧grant或重发原业务文字，冷启动/换账号只读加载，终态无恢复按钮；停点及未完成事项可见；needs_attention说明原因并提供只读重查，过期事件游标只读重载，短回复后有效确认与历史旧确认区别展示。
- [x] TL-07.3：运行Android定向非UI策略单测`./gradlew.bat :app:testDebugUnitTest --tests '*AgentTask*' :app:lintDebug`（Windows对应gradlew.bat），输出无失败/新阻塞lint；XML尺寸/颜色/图标逐项沿实际引用核对。
- [x] TL-07.4：精确快照编译最新app及androidTest APK，按合成用例选择保留数据更新安装或应用内重置，不卸载无关应用，运行`maestro test android-app/maestro/ag03-task-lifecycle.yaml`覆盖S01/S05/S07/S16/S21/S22/S24/S26，截图逐屏对照Figma；业务工具/副作用证据由服务读取。
- [x] TL-07.5：报告记录APK SHA、源码树、流程退出码、截图/服务端版本关联及清理统计；新包通过才清理替代包，精确提交Android/流程/报告并回写。缺设备或Figma不能勾选通过。

非UI策略断言示例：

```kotlin
@Test fun historicalConfirmationCannotBeExecutedAfterResume() {
    // 页面可读不等于恢复授权，按钮资格必须来自最新服务端代次。
    assertFalse(policy.canConfirm(oldCard, resumedTask))
    assertEquals(TaskControlAction.RESUME, policy.resumeRequest(pausedTask).action)
}
```

## TL-08 并发、崩溃、晚响应和不确定写入

**交付：** 两库交接与真实进程故障可恢复，业务副作用可核对。

**文件：** `tests/test_task_control_live_faults.py`、`task_fault_proxy.py`、`task_process_driver.py`；Phone `AgentTaskConcurrentControlTest.java`及必要最小修复。每次修复退出冻结，重新签发受影响候选，不改原故障金标。

- [x] TL-08.1：按S10—S13及S23—S25逐项冻结故障点：Spring预备后、Agent本地提交后、Spring焦点提交后、事件发出前，以及真实写入已提交/响应截断；另覆盖普通完成补交/安全退出/租约接手/目录水位竞态，记录进程端口归属，禁止杀其他任务进程。
- [x] TL-08.2：运行`mvn -q -Dtest=AgentTaskConcurrentControlTest test`和真实两个Agent服务进程/两个请求竞争（由同一主Agent验收）；核对一个active、同命令一次版本、异文409、原来源不重复、锁序无死锁。
- [x] TL-08.3：亲跑`python -m pytest tests/test_task_control_live_faults.py -q`，逐故障终止本任务进程并重启，覆盖上述四个持久边界、普通完成/退出边界、晚响应与目录事件补读；重试上限后needs_attention、安全退出后迟到ack不能复活，事件游标过期只读重载；无双焦点或自动业务。
- [x] TL-08.4：真实数据库核对写已提交但响应丢失时cancel/switch/resume全部保持待核查；receipt和业务记录唯一，核实后保留已完成节点，不能把“HTTP失败”当“业务未提交”。故障测试全数0skip。
- [x] TL-08.5：报告逐项保存首次失败/修复/复验、实际退出码和安全关联键；隔离快照构建受影响仓库，精确提交并回写；所有故障金标通过前不能开始最终在线留出。

```python
def test_committed_write_with_lost_response_is_not_reissued(live_harness):
    # 故障代理只截断真实已提交响应，不用假的成功计数代替业务数据库。
    seen = live_harness.run_case("TS-S13", transport="live", fault="drop_after_commit")
    assert seen.unique_executions["create_group_buy_order"] == 1
    assert "awaiting_reconciliation" in seen.error_codes
```

## TL-09 真实组合链路与新留出质量

**交付：** 真实模型、Spring、MySQL与Agent共同证明控制行为；质量指标明确分母。

**文件：** `tests/run_task_lifecycle_online.py`、`freeze_task_lifecycle_online.py`、`test_task_lifecycle_live.py`；新增`tests/fixtures/task-lifecycle-online-r1/`60开发/120首次留出/manifest。统一实验文档新增AG03实验编号，不覆盖AG02数据。

- [x] TL-09.1：冻结双仓源码/模型版本/提示词/阈值/数据SHA/合成白名单，开发集校准完成后才能首次调用120留出；按60明确控制跟进/30非控制/30歧义分层、每类≥4留出边界，冻结action/目标/澄清金标；检查未见性及不含凭证/真实用户信息。
- [x] TL-09.2：运行`python -m pytest tests/test_task_lifecycle_live.py -q`，真实S01—S09、S14—S19、S21/S22/S26组合链路全部通过，S23—S25复用同精确版本TL-08故障证据；咨询只读、任务控制无业务写入、购买/支付各自明确确认、目标/条件/来源和执行键逐项回查。
- [x] TL-09.3：运行`python tests/run_task_lifecycle_online.py --manifest tests/fixtures/task-lifecycle-online-r2/manifest.json --output tests/results/ag03-online-r2.json`，全部请求完成才计算门槛；按90个唯一判断样本计算D/90≥80%及C/D≥98%，30个歧义至少29个澄清，30个非控制错误生命周期变更0，错任务写入0；另核原S07歧义焦点/生命周期实际误变更0，统计容差不豁免任何错任务。异常不删分母，报告逐类/规则与模型占比、HTTP及业务记录和Wilson区间。旧r1首留出及其误恢复安全阻塞完整保留；策略修复后仅使用未调用的新r2留出。
- [x] TL-09.4：失败保留原结果，修复后重跑受影响确定链路；任何策略/提示词改变重新冻结新未见留出版本，不把旧留出改成开发后继续称首次。复用13类B2已接受误判必须单列，不能改目标金标以掩盖AG03错误控制。
- [x] TL-09.5：隔离候选组合回归/编译，报告按证据区分78组件、真实服务和120在线；实际实验目的/控制变量/命令/规模/结论写统一实验文档，精确提交及进度回写。

```python
def test_resume_keeps_original_filters(live_harness):
    # 查订单产生的对象/状态不能污染原套餐条件。
    seen = live_harness.run_case("TS-S01", transport="live")
    assert seen.facts["resumed_deal"]["constraints"]["budget"] == seen.frozen_expected["original_budget"]
    assert "orderId" not in seen.slots["resumed_deal"]
    assert seen.business_delta == {"orders": 0, "refunds": 0, "complaints": 0}
```

## TL-10 性能和最终APK真实验收

2026-10-14操作者调整：本轮显式`--allow-low-memory`豁免本地2GiB内存保留量；仍保留全程实际资源观测并披露局限。该项仅是本地测试资源前置调整，下列固定业务/性能金标和步骤通过条件均保持不变。

**交付：** 固定条件性能门槛、最新产品的完整UI链路、替代APK清理。

**文件：** `tests/run_task_lifecycle_performance.py`、`tests/task_control_profile_app.py`、Phone `android-app/maestro/ag03-task-lifecycle-regression.yaml`；报告`tl10-performance.json`及`tl10-ui-verification.json`。

- [x] TL-10.1：冻结同版本两个原能力场景的开/关对照，以及pause/switch/resume三个新控制场景；固定设备/源码/数据/缓存/编译/连接池/数据库持久性，登记占用与干扰，不通过关闭fsync等改变控制变量达标。
- [x] TL-10.2：运行`python tests/run_task_lifecycle_performance.py --concurrency 1,5,20 --batches 3 --samples 100 --warmup 10 --output tests/results/ag03-performance-r1.json`，每场景每条件900采样＋90预热：原能力2场景×2条件=3600＋360，新控制3场景=2700＋270，总计6300＋630。脚本manifest显式列出全部场景/条件，不用循环偶然次数解释分母；错误0/业务写入增量0。同能力任一场景/并发档至少两批P95退化>10%阻塞；新增控制只报绝对值。
- [x] TL-10.3：最终双仓产品冻结后隔离构建Android最新APK，定向修复不变的证据说明版本与复用理由；实际Maestro覆盖S01/S04/S05/S06/S07/S16/S21/S22/S24/S26，截图逐屏核对Figma，断网/重启/旧按钮/取消新建全部验证。
- [x] TL-10.4：核对模型/HTTP首响应与总耗时、P50/P95/P99、错误/锁等待、任务状态及业务数量；仅编译的instrumentation标未运行，未测Android帧率不称达标。
- [x] TL-10.5：新APK通过后按路径/用途/版本/SHA/占用清理替代/临时APK，实际复查并记录数量、字节、磁盘前后及保留原因；完成报告/精确提交/进度回写，原性能失败不得删除。

## TL-11 最终回归、源码闭合和交付

**交付：** 两仓可追溯产品、所有必需步骤的通过证据、共享状态及新一次合并询问。

**文件：** 两仓仅本任务明确增量，`docs/verification/ag03-task-lifecycle/`最终报告/交付JSON，更新本计划/规格状态/TODO及Phone分支台账。AG03以外延期不勾选。

- [x] TL-11.1：先核对S01—S26映射与TL-00—TL-10报告，每个必需步骤有实际证据，阻塞0；四类事实、13类边界、真实工具执行/正确工具允许集和业务副作用分别有结论。
- [x] TL-11.2：冻结最终精确拟提交树，运行Agent `python -m pytest tests -q`、`python -m compileall -q conversation intent dag service evaluation`；Phone `mvn -q test`及`mvn -q -DskipTests package`；Android `gradlew.bat :app:testDebugUnitTest :app:lintDebug :app:assembleDebug :app:assembleDebugAndroidTest`。新增必需AG03测试0skip，无失败；基线环境skip单列。Windows带点Gradle参数单独加引号。
- [x] TL-11.3：沿实际引用审查源码/配置/契约/依赖/布局/图标/导航，精确清单区分任务增量、必要依赖和延期；签名、密钥扫描、原dirty/ASR资产保留核对。源代码/配置改变使对应旧测试/UI证据失效时重新验收。
- [x] TL-11.4：隔离归档对精确拟提交源码实际构建，适用产物运行或按同字节证据复用记录理由；先写五维报告和遗留项，再精确提交，记录双仓SHA，勾选已通过步骤并同步共享副本。
- [x] TL-11.5：APK清理、设备/服务占用释放及原状态复查，所有必需步骤实际通过后询问用户是否本次合入两个master；只有本次明确同意才merge。生产开关/留存/部署仍不自动启用。

## 场景到任务与证据映射

| 场景 | 主验收任务 | 必需证据 |
|---|---|---|
| S01/S02 | TL-05/06/09/10 | 任务ID/原字段/条件、真实工具记录、暂停及恢复截图 |
| S03/S19 | TL-06/09 | 原句证据、解释输出、低分/非法输出拒绝、错误控制0 |
| S04 | TL-05/08/10 | 真实进程重启、两库停点、恢复前无工具、UI |
| S05/S15 | TL-04/05/09/10 | 旧新actionVersion/grant资格、唯一订单、购买支付分开确认 |
| S06/S07/S08/S09 | TL-02/03/06/09/10 | 终态/新task、歧义候选、容量无变更、跨作用域拒绝 |
| S10/S11/S12/S13 | TL-04/05/08 | 实际双进程/双连接、控制收件/回执/焦点、晚响应及唯一写入 |
| S14 | TL-05/08/09 | 真实复合图第一节点只执行一次、剩余阶段/新确认 |
| S16 | TL-07/10 | GET/SSE无业务、同键命令回读、换账号与冷启动UI |
| S17 | TL-01/04/09/11 | 旧哈希/原路径回归、新grant旧入口拒绝、开关/降级检查 |
| S18 | TL-06/09 | 78组件、真实13类及在线留出分开记数 |
| S20 | TL-10 | 6300采样/630预热分场景分条件原始记录、分位数/门槛判断 |
| S21 | TL-02/05/06/07/09/10 | 推荐run成功后task停点、新run关联、有效事实保留及无旧授权 |
| S22 | TL-03/04/06/07/09/10 | 正常确认成功、后台取消不影响前台、短回复不延长授权 |
| S23 | TL-03/05/08 | 六次或60秒上限、needs_attention、退出墓碑、迟到ack拒绝 |
| S24 | TL-02/03/07/08/10 | 目录水位、乱序/重复/缺口补读、终态墓碑和过期游标 |
| S25 | TL-03/05/08 | 双服务进程单执行租约、普通完成补交及唯一业务记录 |
| S26 | TL-06/07/09/10 | 明确返回原来源、目标变更失效、仅展示停点不自动业务 |

文档中SNN是TS-SNN的简写。TL-00夹具已按步骤验收，功能/性能/在线/UI验收均未执行，任何勾选只允许在实际验收报告写入并核对输出后发生。

TL-04已验收提交：Python91/H2 84/MySQL63、隔离compileall/package通过，真实双连接竞争通过；Phone `f37e9832f1af9eccace4d43843bcbd96e20ccd1f`、Agent `f520b30d3251ede17c940692015d003a531e5487`。[TL-04报告](../../verification/ag03-task-lifecycle/2026-10-12-tl-04-acceptance.md)。TL-05已按步骤验收提交，TL-06已按步骤验收提交，TL-07执行中。

TL-05已按步骤验收提交：隔离Python193/H2 87/MySQL66、compileall/package通过；Phone `6e1e1af480605d24371d78c8cefc64b32e248e7c`、Agent `61fc4f57e04d808fbfa38a34667e1bd2ce2d31ce`。[TL-05报告](../../verification/ag03-task-lifecycle/2026-10-12-tl-05-acceptance.md)。TL-06已按步骤验收提交，TL-07执行中，跨库故障/在线模型/UI/性能仍待后续。



TL-06已按步骤验收提交：Python441/H2 107/MySQL80、隔离compileall/package通过；Phone `22117e5dc11fd7d40ad5ea3f8ab514154b892140`、Agent `184e2bb19729407d592b38d57065daf90842cb4b`。[TL-06报告](../../verification/ag03-task-lifecycle/2026-10-12-tl-06-acceptance.md)。TL-07执行中，先完善具体Figma状态并确认，尚未开始XML。

TL-07设计检查点：8个完整Figma Frame已绘制，节点237:7/71/140/199/259/323/395/459；当前停点/暂停列表/处理中/核查/旧确认失效/新确认/歧义选择/返回已覆盖。[设计确认稿](../../ui-design/ag03-task-lifecycle-r2.md)已同步共享，待用户确认具体Frame；未开始XML，TL-07.1未勾选。

TL-07用户确认检查点：2026-10-12用户明确确认8屏作为实现与验收基线；TL-07.1证据先记入[执行记录](../../verification/ag03-task-lifecycle/2026-10-12-tl-07-progress.md)，现勾选。TL-07.2开发中，Android测试/实际APK/Maestro未执行。

TL-07后续实际检查点：r1隔离Android组合80项及MySQL19项通过，lint/APK/JAR构建退出0、双APK安装成功；真实Maestro发现全新会话404轮询误锁首条输入，已退出冻结修复，定向红测6项中指定1项失败、组合复验运行中。此前“未开始XML/未构建APK”均为历史检查点，当前以[执行记录](../../verification/ag03-task-lifecycle/2026-10-12-tl-07-progress.md)和[验收报告](../../verification/ag03-task-lifecycle/2026-10-12-tl-07-acceptance.md)为准。TL-07.2–5继续未勾选，不更改r2验收标准。

TL-07最新实际检查点：r2 Android82/lint/APK通过，真实Maestro又定位新内部Java客户端h2c丢正文；退出冻结补回归并固定HTTP/1.1。空目录归属模型非法目标另补合法示例、独立版本提示词，未改阈值或金标。r3隔离Python442/原生MySQL及HTTP41、编译/package通过，app/契约子树与r2相同，APK证据复用、UI重新验收。执行前补齐流程同步等待并重冻r4；实际结果持续记入报告，TL-07.2–5尚未闭合，未开始TL-08。


TL-07 r5实际UI退出1（353.51秒），定位控制占全局来源序号导致业务上下文误报缺口。已退出冻结，以同事务受理来源证明逐轮校验2.2任务历史；缺证/原文丢失/跨scope仍拒绝，旧2.0/2.1不变。新增008迁移保留旧行NULL不猜填；审计001/002/003/005依赖已正式补齐。来源/上下文/API开发定向22项通过，源码将重新冻结r6；原真实UI通过数仍0，TL-07.2–5不勾选。


TL-07 r7：隔离Python455项0失败/错误/跳过、编译通过；首套餐真实结果和插问订单读取均已发生。续验定位恢复提交与预备同版本时客户端静默忽略状态，Maestro仍失败，已退出冻结。定向归并7项红测指定2项断言失败，现补同版本差异整批拒绝并只读重载，固定r8后重测并构建最新APK。TL-07仍未完成，未执行TL-08。


r8真实Maestro退出1，409.27秒，购买确认断言失败。恢复同版本状态已在真实UI显示“已恢复”，但S21只看150元以内被new_goal_invalid拒绝，购买被invalid_semantics澄清；业务仍为1订单/0退款/0投诉，无写入增量。截图step-090-assertCondition-确认.png，回执ui-audit-r8-purchase.json。只读同目录购买模型探测HTTP200/6.60秒，返回continue同时附newRequestSpan，违反正式动作契约；不放宽校验、不改金标。退出r8冻结，继续定位S21抽取原因，补回归及提示词动作字段约束后重新冻结。S21不能以进度行消失计通过。TL-07.2–5未完成，TL-08尚未开始。


r9开发检查点：r8实际失败与两项原因已留档。来源限定的同任务门店范围继承10项红测指定1项失败、修复后上下文组合32项通过；活跃任务归属示例红测指定1项失败，随后归属/范围93项通过。相同购买直接模型r4探测1次合法insert；明确每份预算跟进探测1次ready；规模不代表TL-09质量通过。将重新冻结r9进行隔离复验与真实APK主链路，TL-07.2–5未勾选。


r9主UI未通过S21：无口径输入已澄清，明确每份150元以内后模型仍输出raw=150元/start=2/end=5，漏元字符，原事实校验invalid_span正确拒绝，当前run停purpose。原任务范围已由成对来源证明保留，仍无业务写入增量。退出r9冻结，准备对同任务已知门店范围的完整每份金额以内补确定性字段解析，保留其余模型/原门槛；不修改金标、不自动修补任意模型下标。最终Maestro退出码待进程终结后追加。


r9 Maestro最终退出1，426.86秒；实际首次澄清通过，明确预算仍因invalid_span被拒绝。退出冻结后确定字段解析红测8项中指定1项失败，受影响组合40项通过；补整数/小数边界后范围组件21项通过。确定性分支仅在2.2同task已知原查询范围、当前原文完整匹配每份正数金额以内时启用，不分类业务意图、不兼容拼接或裸金额、不自动修补模型响应；仍交原解释和事实校验器。r10将冻结后重跑隔离组合与真实UI，其他TL未推进。


r10主Maestro退出1/481.73秒：S21明确预算跟进已回awaiting_followup，随后购买semantic_unavailable安全澄清（未记异常类别，原因未证实）。同配置/同目录只读直接探测HTTP200/6.51秒合法insert，不计生产成功或总体准确率。核对0交易task/1既有订单后，固定同树续验显式重新输入一次购买；生产回执54236e48-4a46-4d18-b0bd-d6fdc4f38ff5合法insert/group_buy_order/purchase，业务已受理。续验退出1/55.56秒，截图显示首页，原因是发送助手无条件back在键盘已收起时导航退出，agent_chat_input断言失败；不是购买成功或完整UI通过。退出冻结仅改驱动为hideKeyboard；已受理购买不得重发，接下来从现有停点读取后续验S05。Python495/编译结果仍有效，APK实现未变，其他未完成步骤不勾选。


r11续验前只读核对：本会话1ddd77c3-6b0c-4d54-998c-af1588ed1974的购买task fb8d7165-d3ab-45f8-a38c-9452c89a2f49为active/waiting_confirmation，run625a5625-ca03-4940-ba0a-c81bbaae4151同停点；原选择task已暂停、订单查询task终态，未重新发送购买。下一续验只切回助手并明确改成2份，从已有报价继续，不执行旧确认。r11只变Maestro键盘处理及文档，产品实现/配置/APK均无新增改动，将核子树一致后复用495/41/84及编译构建证据。


r12开发检查点：r11续验实际239.62秒退出1，修订未受理而安全澄清；只读同配置探测ConnectTimeout/35.84秒。补任务归属异常类别和当前公开任务ID日志，不输出原文/异常正文/凭证，不重试模型。指定日志红测1项失败；受影响组合98通过/3个本机数据库门控跳过（不得计通过），重新冻结后用原MySQL配置跑496项无跳过组合。产品其余逻辑与Android APK未变，仍从原已受理购买停点明确修订，不重发购买正文。TL-07.2–5未完成，TL-08–11未执行。


r14开发检查点：r13实际修订归属成功，类内复制旧ID拒绝已留档。补2.2完整改成N份字段解析，旧2.1原表达不变；仅同购买确认停点/唯一原数量事实可用。真实恢复转换器会清准备并退initial，新增同代次freshActionGeneration/原等待确认/无旧准备或待核写检查后允许显式份数输入，恢复本身仍无业务执行。红测：原环境门控2错误不算红测，修正后指定不用模型断言1失败；恢复前置3项指定失败。中间测试夹具漏operation及误期望prepared空键/恢复再增版本产生断言失败，按原流程校正为购买operation保留、prepared键删除、恢复版本已推进不重复撤销；未修改r2金标。最终定向34项通过/无跳过，负例覆盖旧协议、无份数、人数、非法数量、复合命令、缺事实、多事实、代次不符、旧准备、写入不明和已建订单。将冻结r14跑524项组合与真实S05续验，TL-07仍未完成。


r15开发检查点：新增可选MODEL_HTTP_PROXY只给归属/指代HTTP模型入口使用，默认直连且忽略通用代理；原官方端点/35秒/一次调用/完整预算请求不变，Spring工具与三层分类接口不修改。专用代理两项指定入口红测失败；最初接线组合因系统pytest临时目录权限错误及未配数据库产生1错误/2跳过，未计通过，改任务私有basetemp/正式MySQL配置后7项通过。最终隔离组合将为531项。本轮服务仅显式采用当前用户已有127.0.0.1:7897代理，不改全局网络或伪造模型结果；在线连接与S05仍待验收，TL-07.2–5未勾选。


TL-07 r20检查点：535/41/86隔离已通过，r18/r19真实UI已分步验证S01/S21/S05/S22及唯一2份176元待支付订单，但完整流程仍失败，TL-07.2–5不勾选。r19类内解释SDK无总时限暴露HTTP500，已退出冻结补2.2有界单次传输，4项指定红测失败、定向24通过，准备539项组合和真实UI。全部首次失败、驱动导航及scope证据见验收报告；TL-08尚未开始。


### r21冻结前检查点

r20的7项失败已保留；仅修正既有2.2合成测试的传输注入，业务预期与生产缺装配拒绝不变。r21定向45项通过、0失败/错误/跳过，11.32秒，退出0，证据green-boundary-r21.xml/log。接下来固定拟提交树，重新运行539项隔离组合与compileall，并继续真实UI；本轮主机可用内存约200MB，耗时不作为性能达标依据。TL-07.2–5不勾选，TL-08未开始。


### r21真实主UI失败：自动列表遮挡返回停点

Maestro实际834.53秒退出1，S01/S21/S05/S22/S07及唯一建单已发生；在S26等待agent_task_status退款原因失败，H及冷启动末段未通过。只读目录证实退款task12b71486-78d3-4f0c-b73f-68fec99493fc已active/v7/gen5、waiting_input/reason，营业时间工具get_store_detail恰1；本scopecreate_group_buy_order恰1，总订单从2增至3，退款/投诉仍0。实际截图live-r21-return.png显示任务列表仍打开，当前退款已恢复却只显示在列表中。源码AgentTaskPanelController.render只在无焦点/多个暂停项时设listOpen=true，焦点恢复后没有关闭自动打开列表的分支；这是H展示缺失，不能用返回键绕过金标。退出冻结后修复自动/手动列表来源，焦点恢复关闭自动列表、手动目录不被后台状态更新强关；不重发已建单/支付/退款，不改r2标准。539/compileall证据保留，Android新增修改将重新隔离构建及真实UI复验。


### r22展示修复开发检查点

AgentTaskPanelController区分自动歧义列表和手动目录；权威当前任务恢复后关闭自动列表，手动查看不被后台更新强关，停用/返回清来源标志。Maestro新增手动目录中问候后仍显示列表的断言，H原返回停点金标不变。依据项目UI不采用TDD约束，开发编译compileDebugKotlin实际退出0/42秒（dev-compile-panel-r22.log），随后冻结并隔离运行原86项策略/历史/确认单测、lint和新双APK构建，真实主流程及补充场景重新验收。Agent/后端实现未变，将沿Git子树核对后复用r21的539/compileall及r16的41/package；不复用旧APK的受影响UI结论。TL-07未完成。


### r22 retry1等待竞态及r23续验前置

retry1实际242.44秒退出1，S01查询/插问/具名恢复已完成；S21裸预算即时assertVisible早于模型预检响应，失败截图仍是上一轮订单卡。服务端scope6bd1d555-1e5b-4651-8540-66e653487bee/epocheb7549a8-080e-4bd0-8bab-68b2f260209b，选择taskdc176639-102b-4312-95e2-587d9678f193已waiting_input/context_reference，无业务增量。后续实际截图live-r22-retry1-budget-after.png已显示原金标“部分限制的口径、范围或纠正对象不明确，请补充；预算请说明人均、总价或每份。”，不是改变预期文案。业务进度卡在归属预检期间尚未出现，因此等待它不存在不能证明HTTP完成。退出冻结仅把S21同文案即时断言改为180秒有界等待，S26增加新门店详情卡实际呈现的等待，防止旧退款状态冒充返回。Agent/后端/Android产品实现不变，r23核对复用539/41/86及r22 APK，真实UI从当前已受理澄清停点续验每份150元以内及后续S05/S22/S07/S26/S16，不重发此前查询/裸预算或已建订单。S24继续验收直接连接已经历真实410的聊天进程，不用launchApp冷启清掉旧游标；金标保持真实410后核查及只读重载。TL-07仍未完成。


### r24 展示修复与复验范围

r23 续验退出0/494.38秒，服务端四类事实/来源/唯一2份176元待支付建单核对通过；真实410退出0/35.43秒、交接未知请求冷恢复退出0/82.66秒、换号修正驱动后退出0/129.90秒。首次登录400的89.96秒失败保留，原因是Maestro环境变量缺前缀，未改产品或金标。环境中断后用原数据/同版本恢复，不重放未知请求。具体版本、命令、计数及截图见验收报告，原未确认命令仍prepared/needs_attention。

已退出r23冻结修正F/G结构：2.2新确认摘要下方独立48dp横向主次按钮，历史确认保持禁用和中性外观；复用Holder回收恢复父容器、权重和颜色，目录卡及旧协议保留既有骨架。歧义页只列暂停候选，恢复按钮带实际任务名、取消不可见；展示实际最近用户原文及选择说明。手动B目录继续允许取消和查看终态，恢复/确认围栏不变。新增G无取消断言，原金标不放宽。

开发首次compileDebugKotlin因本轮进程未设置ANDROID_HOME而退出1/19秒，未进入源码编译，不算红测；日志dev-compile-visual-r24.log保留。补同一固定SDK环境后复验退出0/43秒、19任务，日志dev-compile-visual-r24-retry1.log。r24将冻结后重新运行86项Android组合/lint/双APK隔离构建，安装最新包重跑完整主UI并逐屏核对；539项Agent/compileall及41项原生后端/package须以子树相同证据限定复用。TL-07.2–5仍不勾选，TL-08未开始，合入master前另问。


### r25精确提交前检查点

r24实际86项Android/lint/双APK隔离构建通过；同新APK完成八屏核对、222.20秒续验及服务端唯一建单/来源核对、17.91秒真实410、交接未知请求及换号补充验收。原完整主流程527.15秒归属非法安全澄清失败保留，不称一次全流程成功，模型质量另由TL-09留出验收。r24已退出冻结，代码审阅仅修正Android薄指针类说明遗漏控制requestId，行为不变。正在固定r25精确候选并隔离构建核对APK；完成替代包清理、报告与精确提交后才勾选TL-07.2–5。TL-08尚未开始，合入master前另问。


### r25新增阻塞：空会话轮询误显示任务交接

逐屏查看r24换号截图发现other-account-empty在新账号欢迎页短暂出现“任务交接中”，目录无旧任务/确认，原隔离断言通过但该展示不能接受。根因是AgentTaskSession.refresh对!established每次先loading=true，即使上次404已核实为空；面板又把独立loading当成交接显示。r24已退出冻结，r25未冻结，故在开发阶段最小修复，未改验收标准。

新增非UI协调器测试knownEmptyScopePollKeepsReadyWhileDirectoryReadIsInFlight，暂停第二次目录读取并检查在途状态。首次实际8测试/1指定断言失败、退出1/33秒，错误“已核实空会话的后台读取不能伪装任务交接”，不是命令或环境错误；red-empty-poll-r25.log。修复后定向16测试0失败/错误/跳过、退出0/27秒（green-empty-poll-r25.log/result.json）。只有初次恢复/证据失效才设loading；真实未知指针、已建立会话404仍锁定。面板仅实际当前/暂停任务、状态提示、未知或在途控制可见，普通首次只读加载不造任务卡。

r25须重新隔离运行87项Android组合/lint/双APK构建，安装新包后重跑账号切换并持续检查空页轮询期间无任务面板。A–H已有r24证据只可按不受影响分支限定复用，不能把r24空会话截图写成修复后通过。Agent/后端产品未改，539/41及编译证据按Git子树核验；TL-07仍不勾选完成。

TL-07最终闭合检查点：r25隔离Android87项/lint/双APK退出0，Agent539及后端41/编译限定复用；八屏、真实410、未知控制冷恢复、换号及空页连续轮询已按步骤核对，完整主流程失败与续验成功分别保留。已清理43份替代/临时APK、6209234545字节，保留最新应用和测试包各一份；未归属临时包及扫描权限限制有记录。Agent `cdfbdbfd5ffd92261b302fc90d5258293ec6ce54`、Phone `8898bbba3d2e4cb55f9ac0a6f9cbb7728839b512`，详见[TL-07报告](../../verification/ag03-task-lifecycle/2026-10-12-tl-07-acceptance.md)。TL-07.1–5现已勾选，TL-08–11未完成，合入master前另问。


TL-08最终闭合：Agent `03be9473041358b98b78b1b27ac85eb565904f9b`、Phone `616e82b44791ebbd4ce8b0fd2cd7dd1fde5a62a6`；r1精确隔离Agent551/compileall、后端原生MySQL46/package及真实故障15项0失败/错误/跳过，四持久边界、晚模型/只读、未知写原receipt、退出墓碑/重试预算/真实410/完成补交均通过。首次失败及环境问题分别保留，Android子树未变限定复用TL-07，不称新Maestro或性能达标；本Task无新APK。TL-08.1–5已勾选，详见[TL-08报告](../../verification/ag03-task-lifecycle/2026-10-12-tl-08-acceptance.md)。下一步TL-09开发60/未见120及真实组合，TL-09–11未完成，未合入master。


TL-09最终闭合：Agent5120d406608a05ae00caecdb7dc09667cdc139c0、Phonebcd28772d007232a5293b4c0901bb2d1c98ef563；707/58及构建按同产品证据复用，r8说明修正3项/编译通过，真实31首轮30通过/1连接失败及同冻结完整复验1通过分别保留，故障15与首次新r2共120全门槛/目录安全通过。实际提交前Agent443/Phone1176全部非文档对象无漂移，56增量敏感扫描0命中。报告先记结果再精确提交，现勾选TL09.1–5；首次勾选脚本因中文冒号与ASCII冒号不符断言失败，未修改标准，按稳定步骤前缀修正回写。TL10/11未执行，两个master未改，合入前另问。

TL-10提交闭合：Agent 4c69725da59bad47123e69bbfbd989947315965f、Phone 68466a03f24da9d4cddbb46f1a0f0907ef3997c2；所有非文档对象与已验收候选逐Git对象一致（448/1178），60步骤金标不变；最终提交29个明确增量逐实际敏感值核对0命中，Phone树与最新APK源完全相同，Agent仅文档差异。报告先写实际结果、退出冻结后回写TL10.3/4，再精确提交并勾选TL10.5。两个master未改。TL11前置为此提交，真实模型当前HTTP400/Arrearage已请求恢复，继续不依赖模型的最终检查，不跳过必需线上测试。

2026-10-15最终master集成已完成：Agent业务合入19fc983/Phone63c3a9c，规格状态行摘要问题经恢复冻结原文、隔离104及master原失败1复验闭合。冻结规格不再回写动态状态；金标未改、60步骤正文不变、Phone原9585未跟踪路径保留。详见[集成报告](../../verification/ag03-task-lifecycle/2026-10-15-master-integration.md)。
