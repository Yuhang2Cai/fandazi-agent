# MP：Matrix 性能监控与 Web 平台实施计划 r1.1

> 执行者：同一个主 Agent，使用 executing-plans 技能按编号顺序执行开发、自测、冻结、验收、修复、文档与精确提交，不派子 Agent。本轮仅制定方案和计划；产品实施步骤尚未执行。用户审阅本稿后再开始产品实施，合入 master 仍须单独取得该次明确同意。

**目标：** 建立以 Matrix 为主的 ANR、卡顿、冷启动和内存诊断链路，在独立内部 Web 平台中查看趋势、现场、问题状态和采集健康。

**设备约束（2026-10-28修订）：** 用户仅有一台真机，本轮使用该机和串行模拟器镜像；MP-00核实型号/API/ABI/页大小，性能结论限定该设备。双档次真机比较为后续扩展，所有现有功能、单设备重复次数和开销阈值保留。启动总数调整为300次，稳态9轮、诊断10轮；服务端60000事件负载不变。所有步骤仍未运行。

**架构：** Android独立监控库封装Matrix和系统补充证据，可靠队列上传独立Spring性能服务；专库保存事件、构建身份和聚合，Web同源展示；业务服务与遥测身份/重试隔离。

**技术栈：** 现有AGP8.10.1/Gradle8.13/Kotlin2.1.20/JDK17，Matrix2.1.0起始候选与受控适配，Spring3.4.5/MySQL/Flyway，React/TypeScript/Vite/ECharts、Playwright、Macrobenchmark、Maestro。新增依赖的精确版本和摘要在MP-01闭合后锁定，后续不得漂移。

**规格：** [技术方案r1.1](../specs/2026-10-28-matrix-performance-design-r1.md)。[验收场景矩阵](../../verification/matrix-performance/acceptance-matrix-r1.md)为本计划的必需输入；两份文件和计划验收段在实施前冻结完整摘要。保留原文件路径便于共享入口接续，修订依据见[单真机修订记录](../../verification/matrix-performance/single-device-amendment.md)。

## 共同执行约束

- 新产品分支从各仓届时master创建并记录SHA。文档基线Agent `4e1b753f4502f7458e47f6b7144bb3be929bf983` / Phone `afa44da6826c07b33a06ece4d3797082904aaa23`；不能直接在旧共享功能分支开发。
- 产品主要修改Phone仓；Agent只增加本任务验收清单/驱动/报告，不修改意图、模型、Agent业务，也不改变AG06/AG07旧结论。
- 方案指定的数量、阈值、角色、上报边界和兼容矩阵全部保留；任何必需项失败/未运行则任务未完成。只缩减无关重复检查，不缩减门槛。
- 不在用户App展示性能指标、弹泄漏通知、增加诊断入口。生产代码与测试、配置说明均详细中文注释；协议字段/类名保留英文标识。
- 实现阶段每步先运行低成本定向，建立指定断言的失败，再修复并通过；Android布局若确需改变按已确认Figma而非UI TDD；Web结构先按MP-10确认稿。命令缺失或编译错误不算预期失败。
- 每Task验收前冻结候选树、规格、配置、依赖和设备；先写独立报告，退出冻结后回写本计划。必要修复先退出冻结，原失败保留，重跑受影响组合。
- 每Task按影响范围做精确隔离快照构建；产品输入相同的已有构建/测试可有据复用。默认独立报告`docs/verification/matrix-performance/mp-XX.md`，私有产物`.runtime/acceptance/matrix-performance/mp-XX/`。
- 用`scope.json`登记实际工具、资源所有者、设备序列号、PID、端口、目录和清理方式。不得使用其他任务设备或关闭他人服务；原工作区未提交文件仅记录不移动。
- 以下路径未注明“既有”的均为拟新增，不表示文件或命令现已存在。未来驱动先自测后用于业务验收，不能仅生成脚本就勾选。
- 测试账号/事件为合成输入，真实业务内容不入Git。真实模型只在MP-12必要只读组合中使用；模型费用/额度在MP-00单独冻结，未经批准不增加昂贵矩阵。

## 阶段与依赖

| 步骤 | 交付物 | 前置 | 必需场景 | 状态 |
|---|---|---|---|---|
| MP-00 | 范围/金标/环境清单、驱动入口 | 设计审阅 | G01—G03 | 未开始 |
| MP-01 | Matrix与工具链/设备兼容决策、版本锁、插桩适配 | 00 | C01—C07 | 未开始 |
| MP-02 | 权威事件与批次契约 | 01 | P01—P03 | 未开始 |
| MP-03 | 采集身份、独立接收服务与持久化 | 02 | U01—U03、S01 | 未开始 |
| MP-04 | Android装配、场景、有界队列和上传 | 03 | U04—U07、S02 | 未开始 |
| MP-05 | ANR采集、确认、关联与补报 | 04 | A01—A05 | 未开始 |
| MP-06 | 帧窗口、卡顿和慢方法轨迹 | 05 | J01—J04 | 未开始 |
| MP-07 | 启动分类、指标和真实首页就绪 | 06 | T01—T05 | 未开始 |
| MP-08 | Java生命周期、Native与线程内存诊断 | 07 | M01—M07 | 未开始 |
| MP-09 | mapping解析、聚类、查询和告警 | 08 | D01—D06、S03 | 未开始 |
| MP-10 | Web信息结构与Figma确认稿 | 09 | W01 | 未开始 |
| MP-11 | Web页面、权限与真实接口交互 | 10确认 | W02—W06、S04 | 未开始 |
| MP-12 | 真实端到端、故障恢复与业务回归 | 11 | E01—E05 | 未开始 |
| MP-13 | 监控开销、容量与真机性能矩阵 | 12 | Q01—Q07 | 未开始 |
| MP-14 | 最终适用全量、隔离构建、报告提交与清理 | 13 | F01—F04 | 未开始 |

MP-00/01为前置门槛，未通过不扩展产品接线。可独立完成的文档和测试准备允许继续，但不能绕过依赖把后续任务标完成。MP-10对UI确认是唯一新增设计确认点；不反复询问已明确的Matrix方向。

## 文件与接口职责

### Phone仓

- `android-app/performance-monitor/`：新库。`src/main/java/com/fandazi/performance/`下分`api/`、`matrix/`、`startup/`、`lifecycle/`、`transport/`、`storage/`、`privacy/`，每个公开类有中文职责/输入/输出/副作用说明。
- 修改既有 `android-app/settings.gradle.kts`、`app/build.gradle.kts`、`app/proguard-rules.pro`、`app/src/main/AndroidManifest.xml`、`app/src/main/java/com/fandazi/app/FandaziApplication.kt`、`MainActivity.kt`、`feature/home/HomeFragment.kt`、`feature/home/CatalogViewModel.kt`；不使用已退役HomePresentationState做就绪金标。
- `android-app/build-logic/`：仅在MP-01证明需要时新增Matrix插件适配。`src/main/kotlin/MatrixInstrumentationPlugin.kt`、`MatrixMethodVisitor.kt`、`MethodMappingWriter.kt`与同名测试。runtime接口必须与锁定Matrix一致。
- `android-app/app/src/performanceTest/`：合成故障页面/Manifest，仅该变体存在；`android-app/performance-monitor/src/test/`与`src/androidTest/`保存测试。`android-app/benchmark/.../PerformanceMonitorBenchmark.kt`独立测监控增量，保留既有驱动。
- `contracts/performance-v1.schema.json`、`performance-api-v1.yaml`：唯一权威字段、批次回执、查询和权限定义；不改既有Agent协议。
- `performance-server/`：独立Maven应用；Java包`com.fandazi.performance`下`ingest/identity/storage/analysis/query/admin/alerts`，SQL迁移放`src/main/resources/db/migration/`，与业务backend分开。
- `performance-web/`：`src/api/`、`src/pages/`、`src/components/`、`src/auth/`；`tests/e2e/`对真实服务测试，`tests/unit/`验证格式/状态，不以mock图表代替交付。
- `scripts/performance/`：`Invoke-MatrixCompatibility.ps1`、`Invoke-PerformanceAcceptance.ps1`、`Measure-PerformanceOverhead.ps1`、`Build-PerformanceSnapshot.ps1`、`Remove-SupersededPerformanceApks.ps1`。参数与职责在MP-00固定，代码先自测。
- `docker-compose.performance.yml`、`docs/operations/performance-runbook.md`：独立受控部署与关闭/回滚/留存，凭据仅引用环境变量。

### Agent共享验收仓

- `config/acceptance/tasks/matrix-performance.yaml`、`config/acceptance/verification-policy-matrix-r1.yaml`：AV/V阶段映射与稳定动作ID。
- `tests/performance/acceptance_cases.json`、`test_acceptance_manifest.py`、`test_performance_contract.py`、`test_evidence_identity.py`、`run_acceptance.py`：冻结用例、协议/证据守卫与既有验收系统的适配，不另写绕过统一finalize的第二套通过逻辑。
- `docs/verification/matrix-performance/mp-XX.md`、`compatibility-lock.json`、`source-inventory.md`：结果和依赖身份；不存设备私有值、堆文件和敏感日志。

### 本方案定义的公共接口

```kotlin
/** 仅接收安全业务场景枚举，不能携带聊天、订单或定位正文。 */
enum class SceneId { HOME, SEARCH, STORE_DETAIL, DEAL_DETAIL, CHECKOUT, ORDERS, VOUCHER, PROFILE, AUTH, AGENT, MEMORY, HELP, UNKNOWN }
/** 结束一次启动时的事实状态；缺证据不能用成功替代。 */
enum class ReadyOutcome { SUCCESS, FAILED, TIMEOUT, ABANDONED, INTERRUPTED, UNKNOWN }
/** 表示数据来自真实网络、缓存或纯导航结构，不能编码业务内容。 */
enum class ReadySource { NETWORK, CACHE, NAVIGATION, UNKNOWN }
/** 业务层唯一入口；实现隐藏Matrix、队列与上传线程，不向业务抛遥测失败。 */
interface PerformanceMonitor {
    fun setScene(scene: SceneId)
    fun markReady(startupId: String, outcome: ReadyOutcome, source: ReadySource)
}
```

`MonitorOptions`由`enabled/projectId/ingestBaseUrl/buildId/policyVersion`组成，不含静态管理密钥；初始化静态工厂`PerformanceMonitors.initialize(application, options): PerformanceMonitor`。库内部`EventQueue.offer(event): OfferResult`、`BatchUploader.flush(): UploadResult`、`LifecycleRetainedWatcher.watch(instance, kind, reason)`、`MatrixIssueAdapter.normalize(issue): List<PerformanceEvent>`由对应任务定义并契约测试。`OfferResult`为accepted/dropped/rejected，`UploadResult`包含各eventId逐项回执，`PerformanceEvent`完全遵循MP-02 schema。

公共测试命令在创建文件的任务完成后才可运行：Android在`android-app`工作目录用`./gradlew.bat`，Maven从Phone根用`mvn -f ...`，Web用`npm.cmd --prefix performance-web ...`。所有可执行路径由scope清单实际发现，不因PATH缺失推定工具不存在或自动安装大套工具链。

## MP-00 范围、金标、资源与验收驱动

文件：Agent新增上述清单/策略/用例/驱动；Phone新增五个scripts/performance脚本的参数契约和自测，新增`docs/verification/matrix-performance/source-inventory.md`。

- [ ] **MP-00.1** 核对双master、共享文档和源文件调用关系；新建实现分支，登记原改动来源、主进程/所有ABI/Native依赖及当前服务。通过：scope中对象唯一、所有拟修改现有路径存在；证据Git命令/源清单/退出码，无法确认资源归属则不启动。
- [ ] **MP-00.2** 将本方案和矩阵各caseId写入acceptance_cases.json；定义每case步骤、expected、mandatory、环境与产物。通过：无重复/缺需求/静默跳过；证据清单校验结果与规格全文SHA。
- [ ] **MP-00.3** 编写证据守卫负例：错APK/错mapping/缺退出码/将未运行填passed/非自有设备均拒绝。通过：指定断言失败成立后修复，所有负例通过；证据首次失败与回归JUnit。
- [ ] **MP-00.4** 亲查工具和少量真实环境：ADB只读库存、JDK/Gradle/Maven版本、MySQL专用实例与HTTP健康；只在自有目标生成合成探针。通过：候选环境身份明确；缺真机/16KiB等写受阻，不把计划存在算可用。证据preflight与资源清单。

脚本约定：`Invoke-MatrixCompatibility.ps1 -Manifest <scope.json> -Stage C01`；`Invoke-PerformanceAcceptance.ps1 -Manifest <scope.json> -Case A01`；`Measure-PerformanceOverhead.ps1 -Manifest <scope.json> -VariantSet B0,B1,B2`；`Build-PerformanceSnapshot.ps1 -Manifest <scope.json> -SourceTree <完整Git树>`；`Remove-SupersededPerformanceApks.ps1 -Manifest <scope.json> -KeepInventory <json>`。只读清单和allowlist动作，不拼接任意shell字符串。

```python
# 缺少真实退出码的“通过”必须被证据守卫拒绝，防止文档替代运行。
with pytest.raises(InvalidEvidence):
    validate_record({"caseId": "A01", "status": "passed", "exitCode": None})
```

`InvalidEvidence/validate_record`定义在本任务`tests/performance/test_evidence_identity.py`配套驱动模块中。执行`python -m pytest tests/performance/test_acceptance_manifest.py tests/performance/test_evidence_identity.py -q`；先读`python -m tests.acceptance.cli --help`及实际schema接入统一入口。每个action登记可执行argv、结果和安全路径，禁止编造CLI参数。

## MP-01 兼容验证与依赖冻结

文件：新增Phone `android-app/performance-monitor/build.gradle.kts`、最小库入口与Android测试样本；必要build-logic适配及其测试；新增`compatibility-lock.json`，前端/性能服务最小构建描述与lock。未出现真实不兼容时不先重写插件。

- [ ] **MP-01.1** 固定Matrix官方tag/commit/下载摘要，验证原插件与工程编译；原失败完整留档。通过：C01有可复现结论，不能从404、Gradle未找到或依赖下载失败推断SDK不兼容；证据依赖树、日志和失败分类。
- [ ] **MP-01.2** 若原插件不兼容，按规格做公开AGP API适配，验证方法正常/异常出口及mapping；比较无插桩/有插桩DEX。通过：指定方法真实进入轨迹、可解析，无双插桩；证据测试报告、DEX检查和method mapping SHA。不能仅凭编译通过勾选。
- [ ] **MP-01.3** 按C02—C06运行安装/启动/Native装载和4KiB/16KiB，测试真实ANR/取堆最小样本；冻结各能力支持矩阵。通过：必需平台可运行并明确缺口；证据设备API/ABI/page size、ELF检查、APK身份、样本结果。失败阻止相关正式能力接线。
- [ ] **MP-01.4** 固定前端/后端依赖和浏览器版本，clean构建三端最小候选，生成锁清单。通过：无浮动依赖，无密钥；隔离样本构建和小规模运行均成功，C07环境子项有浏览器身份；证据lock/版本/隔离构建。C07产品页面子项依赖MP-11，到时再验收，本步不提前标C07整体通过。

```kotlin
// 合成方法在正常与异常返回后都必须闭合，防止调用树污染下一次卡顿。
assertEquals(0, decodedTrace.unclosedFrameCount)
assertEquals("syntheticSlowMethod", decodedTrace.resolve(methodId))
```

`decodedTrace`为本任务fixture通过选定mapping解析的结果，测试文件`MatrixInstrumentationTest.kt`。运行`./gradlew.bat :performance-monitor:testDebugUnitTest :app:assembleDebug :app:assembleRelease :app:assembleBenchmark`、`zipalign -c -P 16 -v 4 <候选APK>`与设备`getconf PAGE_SIZE`；尖括号由scope绑定，缺身份拒绝执行。C01—C07全有结论后才结束此任务。

## MP-02 协议与跨端模型

文件：新增两份权威契约；Android `api/PerformanceEvent.kt`、`privacy/EventSanitizer.kt`；服务`ingest/PerformanceEvent.java`、`BatchReceipt.java`；Web `src/api/performance-types.ts`；测试`PerformanceContractTest`、`EventSanitizerTest`与Agent`test_performance_contract.py`。

- [ ] **MP-02.1** 编写统一合成正反样本：每eventType至少一例，额外字段/NaN/负时长/无概率/未知schema/超长栈均拒绝。通过：P01的每个错误准确指向指定字段；证据schema校验和跨端一致结果。
- [ ] **MP-02.2** 定义batch逐项回执、查询分页与错误码，生成或实现三端类型。通过：同eventId/body摘要语义一致，null不是0；证据P02协议快照，不手抄第二套schema。
- [ ] **MP-02.3** 实现白名单归一化，合成密码/聊天/绝对路径哨兵不得出现在事件或错误日志。通过：P03扫描0命中，合法类/字段名保留；证据脱敏样本/扫描结果。
- [ ] **MP-02.4** 单独冻结契约摘要并做三端定向与精确隔离编译。通过：规格一致、无修改旧Agent契约；证据契约摘要与JUnit/编译退出0。

```python
# 业务正文即使被误传，也不能进入任何遥测持久化输出。
assert "合成敏感哨兵" not in serialize_safe_event(raw_with_forbidden_fields)
assert validate_batch_receipt(partial_receipt).retry_ids == [retry_event_id]
```

上述函数由本任务契约测试的跨端适配fixture定义，不接触真实用户。命令：`python -m pytest tests/performance/test_performance_contract.py -q`、`mvn -f performance-server/pom.xml -Dtest=PerformanceContractTest test`、Android对应EventSanitizerTest和Web类型检查。

## MP-03 独立接收服务、身份和持久化

文件：服务`PerformanceApplication.java`、`identity/IngestIdentityService.java`、`ingest/BatchIngestController.java`、`storage/EventRepository.java`、`storage/EventIngestService.java`，SQL `V1__performance_ingest.sql`，`BatchIngestTest.java`、`IngestSecurityTest.java`、`MySqlIngestIntegrationTest.java`，Compose本地部署。

- [ ] **MP-03.1** 建专库迁移和最小权限角色，测试业务库访问拒绝。通过：S01采集令牌不能查询管理接口，普通业务JWT也不能写管理数据；证据权限/迁移/真实MySQL回执。
- [ ] **MP-03.2** 实现事务入库与逐条幂等，注入提交前失败及提交后丢响应。通过：U01/U02最终唯一行与accepted语义精确，未落库不得accepted；证据HTTP/SQL回读，不只查全表数量。
- [ ] **MP-03.3** 实现速率、体积、解压深度/时间、JSON深度与凭证期限限制。通过：U03/S01按预定错误码拒绝且不回显恶意正文；证据接收拒绝计数与无副作用SQL。
- [ ] **MP-03.4** 服务重启、数据库短断后复验原事件，精确隔离package。通过：已确认事件仍在、同键重复不增量，业务服务无变更；证据实际PID/JAR/DB版本与集成JUnit。

```java
// 事务已提交但客户端未收到响应时，只能返回重复回执，不能新增一条事件。
assertEquals("duplicate", resendSameEvent().status());
assertEquals(1, repository.countByProjectAndEventId(projectId, eventId));
```

命令`mvn -f performance-server/pom.xml -Dtest=BatchIngestTest,IngestSecurityTest,MySqlIngestIntegrationTest test`，真实DB配置由scope私有环境提供；H2通过不能替代MySQL结果。

## MP-04 Android装配、场景与可靠上传

文件：库`api/PerformanceMonitors.kt`、`api/MonitorOptions.kt`、`matrix/MatrixIssueAdapter.kt`、`storage/EventQueue.kt`、`storage/PerformanceDatabase.kt`、`transport/BatchUploader.kt`、`transport/UploadWorker.kt`、`lifecycle/SceneTracker.kt`；既有Application/MainActivity最小接线、Manifest备份排除规则；测试`EventQueueTest.kt`、`BatchUploaderTest.kt`、`MonitorLifecycleTest.kt`。

- [ ] **MP-04.1** 在测试先证明主进程一次装配、场景变更保留发生时身份、解析子进程排除。通过：无Activity/Fragment强引用，初始化异常不阻断业务；证据生命周期测试与线程检查。
- [ ] **MP-04.2** 实现队列容量/TTL/优先级与丢弃计数，跨重启恢复。通过：U04所有边界恰好触发且没有无界增长；证据数据库大小/条数/健康事件。
- [ ] **MP-04.3** 实现逐项回执、退避、采集凭证刷新和独立网络；真实断网/429/503/部分失败/重启。通过：U05—U07不丢有效已落盘样本、不重计、不登出业务、不重放交易；证据手机队列与服务SQL逐ID对照。
- [ ] **MP-04.4** 最新APK运行Maestro首页/游客/登录导航，冻结后隔离构建。通过：S02无浮窗通知、无新增危险权限、退出登录后遥测不泄露旧身份；证据APK SHA、截图和业务零写回读。

```kotlin
// 部分回执只能删除已经确认的事件，失败项保持同一eventId等待补报。
assertEquals(setOf(retryId), queue.pendingIds())
assertEquals(originalBusinessSession, businessSessionAfterTelemetry401)
```

运行`./gradlew.bat :performance-monitor:testDebugUnitTest :app:testDebugUnitTest :app:lintDebug :app:assembleDebug`和自有设备的`maestro test maestro/performance/no-user-ui.yaml`；此YAML在本任务建立，截图对照既有Figma。

## MP-05 ANR与补报

文件：库`matrix/MatrixAnrCollector.kt`、`matrix/ExitInfoCollector.kt`、`matrix/IncidentCorrelator.kt`；performanceTest故障Activity；测试`AnrEvidenceTest.kt`、`AnrDeviceTest.kt`；Maestro `anr-recovery.yaml`。

- [ ] **MP-05.1** 单测确认来源、疑似升级、时间误差/错进程关联、调试器排除。通过：A02/A03不得把SIGQUIT或单纯超时标系统确认；证据断言和事件对照。
- [ ] **MP-05.2** 在自有设备执行输入超时和锁等待故障，读取系统证据与Matrix轨迹。通过：A01每个固定故障均可定位对应受控函数/锁或明确unknown；系统确认不缺依据；证据系统记录、脱敏栈、caseId。
- [ ] **MP-05.3** 受控进程退出/重启、网络断开后补报，同一incident多来源关联。通过：A04/A05发生次数不重复、来源保留、游标不越过未持久化事件；证据本地记录与服务端回读。
- [ ] **MP-05.4** 检查release无故障入口，最新APK恢复主流程、精确构建并报告。通过：正式包无导出触发器且业务恢复，所有A组通过；证据Manifest/DEX检查、Maestro、构建。

```kotlin
// SIGQUIT只能建立观察证据，必须有系统原因才能升级为确认ANR。
assertEquals(SUSPECTED, correlate(signalOnly).confirmation)
assertEquals(1, correlate(matrixAndExitEvidence).incidentCount)
```

`SUSPECTED`为本任务AnrConfirmation枚举；fixture构造全部合成。设备命令使用`Invoke-PerformanceAcceptance.ps1 -Manifest <scope> -Case A01`等，脚本保存本轮APK及系统证据身份；不以单测替代真ANR。

## MP-06 卡顿、帧窗口与轨迹

文件：库`matrix/FrameWindowCollector.kt`、`matrix/SlowTraceCollector.kt`、`matrix/TraceSamplingPolicy.kt`；测试`FrameWindowTest.kt`、`TraceSamplingTest.kt`、`JankDeviceTest.kt`；故障用例与`maestro/performance/jank-scenes.yaml`。

- [ ] **MP-06.1** 固定60/90/120Hz合成帧与静止窗口，验证换刷新率分桶、分母和页面归属。通过：J02/J03按冻结期望精确计数；证据桶和比例断言。
- [ ] **MP-06.2** 运行单次慢函数、多次短调用累积、锁等待等受控故障。通过：J01方法ID可解析，inclusive/exclusive不混算；证据真实方法轨迹和Perfetto对照。
- [ ] **MP-06.3** 运行采样、限频和高频重复故障。通过：J04计数完整但诊断份数不越限，健康页能区分“发生”与“采到详情”；证据策略/事件数/队列上限。
- [ ] **MP-06.4** 新APK验证真实首页滚动和Tab返回，冻结并隔离构建。通过：无新布局/操作回归，A与J交叉事件不双计；证据Maestro/截图/组合断言。

```kotlin
// 静止页面没有产生可统计帧，不能绘制成“0 FPS异常”。
assertNull(idleWindow.fps)
assertEquals(expectedJankFrames, activeWindow.jankFrames)
```

运行`./gradlew.bat :performance-monitor:testDebugUnitTest :app:assemblePerformanceTest`后执行J01—J04设备驱动；performanceTest仅用于故障，业务UI还须最新正常debug包验证。

## MP-07 启动口径与首页就绪

文件：库`startup/StartupTracker.kt`、`StartupClock.kt`、`StartupClassifier.kt`、`SystemStartupReader.kt`；既有Application/MainActivity/HomeFragment/CatalogViewModel接线；测试`StartupTrackerTest.kt`、`StartupReadinessTest.kt`、`StartupDeviceTest.kt`；新benchmark类。

- [ ] **MP-07.1** 固定进程/Activity/预启动/旋转/前后台类型，验证单调时钟和系统源分组。通过：T01/T02不把热启动或旋转写冷启动；正常快启动也有摘要，Matrix缺值不冒充0或全量；证据类型表与实际系统trace。
- [ ] **MP-07.2** 接真实CatalogState与列表提交/绘制，覆盖网络成功、缓存、空列表、失败与迟到响应。通过：T03只由当前代次形成一次终态，缓存后刷新不重报；证据页面截图、请求结果、startupId回读。
- [ ] **MP-07.3** 加入30秒超时/离开/进程中断，登录落点不等待人工输入。通过：T04空时长不是0，失败样本进入分母；证据终态与聚合对照。
- [ ] **MP-07.4** 用系统/benchmark核对同口径计时，并运行冷/温回归。通过：T05同口径边界差≤一帧预算+10ms，旧API明确不可直接对比；证据Perfetto/JSON/定义版本和精确构建。

```kotlin
// 缓存先可用后网络刷新属于一次启动，不能把两个完成时刻都计入分位数。
assertEquals(1, emitted.count { it.startupId == startId && it.isTerminal })
assertEquals(ReadyOutcome.FAILED, failedRequestOutcome)
```

运行`./gradlew.bat :performance-monitor:testDebugUnitTest :app:testDebugUnitTest`和新`PerformanceMonitorBenchmark`定向启动；每次只修改`reportFullyDrawn`依据，不修改原业务成功条件。

## MP-08 内存、对象与Native诊断

文件：库`lifecycle/LifecycleRetainedWatcher.kt`、`LeakAnalysisCoordinator.kt`、`LeakAnalysisService.kt`、`SafeLeakReport.kt`、`matrix/NativeMemoryCollector.kt`、`ThreadLeakCollector.kt`；必要Fragment/ViewModel接线与私有文件规则；测试`RetainedWatcherTest.kt`、`SafeLeakReportTest.kt`、`MemoryDeviceTest.kt`；故障变体中Java/Native合成泄漏。

- [ ] **MP-08.1** 分别建立Activity、Fragment、View、ViewModel的真泄漏和正常释放用例，包含返回栈与旋转。通过：M01/M02真实路径与生命周期匹配、无合法存活误报；证据弱引用状态/真实取堆引用链。
- [ ] **MP-08.2** 建取堆/解析受控流程，模拟低磁盘、并发、失败和超时。通过：M03/M04资源和时间上限成立，未解析不得确认泄漏，原始堆不上传；证据本地文件清单、事件及敏感哨兵扫描。
- [ ] **MP-08.3** arm64真实执行Native分配/释放与线程生命周期正反例，并与既有ASR库共存装载。通过：M05/M06安全关闭和准确状态；证据符号化栈、资源计数及Native测试。分配差额不能充当泄漏证明。
- [ ] **MP-08.4** 最新正常APK连续页面往返、分析子进程启动/关闭，冻结隔离构建。通过：M07监控自身无强引用/线程持续增长，业务UI无泄漏通知；证据30轮页面回归、私有清理和Maestro。

```kotlin
// 返回栈中的ViewModel合法存活，Fragment旧View销毁后应单独观察。
assertFalse(reportFor(backStackViewModel).isConfirmedLeak)
assertTrue(reportFor(destroyedLeakedView).rootPath.isNotEmpty())
assertFalse(uploadPayload.contains("合成隐私字符串"))
```

设备M组不得只运行JVM假堆；实际执行`Invoke-PerformanceAcceptance.ps1 -Manifest <scope> -Case M01`至M07并核原始安全证据。分析库无法覆盖对象类型时修复适配，不能以Activity结果代替。

## MP-09 解析、聚类、聚合、查询与告警

文件：服务`analysis/MappingResolver.java`、`IssueFingerprint.java`、`AnalysisWorker.java`、`query/PerformanceQueryService.java`、`alerts/PerformanceAlertEngine.java`、`admin/BuildArtifactController.java`；SQL V2；测试`MappingResolverTest`、`IssueAggregationTest`、`QueryStatisticsTest`、`AlertLifecycleTest`、`ArtifactSecurityTest`。

- [ ] **MP-09.1** 固定buildId/mapping/Native符号绑定，测试错版本、缺映射、重解析。通过：D01保留unresolved，不猜函数；证据正确与错误摘要组合。
- [ ] **MP-09.2** 实现事件去重与issue聚类分离、租约和重启幂等。通过：D02原事件数不变而同问题可跨版本聚类；证据真实MySQL逐键和worker重启回读。
- [ ] **MP-09.3** 实现同口径P50/P95/P99、失败分母、时间筛选/迟到、受限查询。通过：D03/D04与手算固定样本一致，不平均分位数、不混采样；证据输入集合与统计结果。
- [ ] **MP-09.4** 实现AL01—AL05告警、冷却、确认/恢复/重开和附件/留存权限。通过：D05/D06/S03条件前后边界精确，过期删除不破坏有效映射；证据告警状态、审计和越权/路径负例；精确隔离服务构建。

```java
// 固定1到100毫秒的100个同口径启动样本，最近秩法P95应为95。
assertEquals(95, queryResult.p95Ms());
assertEquals("unresolved", resolveWithWrongBuild().status());
assertNotEquals("resolved", acknowledgeOpenAlert().status());
```

执行`mvn -f performance-server/pom.xml -Dtest=MappingResolverTest,IssueAggregationTest,QueryStatisticsTest,AlertLifecycleTest,ArtifactSecurityTest test`，再运行真实SQL/HTTP组合。

## MP-10 Web信息结构与确认稿

文件：Agent `docs/ui-design/matrix-performance-r1.md`及页面清单/导出图；Phone `performance-web/docs/page-contract.md`。此任务只设计，不先写产品页面。

- [ ] **MP-10.1** 依据真实查询契约整理7类页面、筛选项和单位，不临时增加供应商无证据指标。通过：每组件映射接口/字段，未知/null/样本不足都有状态；证据字段映射。
- [ ] **MP-10.2** 使用适用Figma技能创建确认稿，覆盖桌面两尺寸、加载/无数据/错误/无权/未解析。通过：W01场景列表完整、图表有数值替代、无用户App改动；证据Figma链接和导出图。
- [ ] **MP-10.3** 自查权限、键盘顺序、长堆栈和大表格，修订确认稿。通过：无重叠/不可达/误将未知画0；证据状态检查表。
- [ ] **MP-10.4** 提交用户审阅并记录明确确认的页面版本。通过：得到确认后才进入MP-11；未确认保持待验收，不能自行认定批准。证据确认消息和Figma版本。

验收动作是读取/核对设计与契约，不运行APK或模型。Figma不可用标受阻，不能把未确认的实现截图当确认稿。

## MP-11 Web实现与权限

文件：`performance-web/src/pages/{Login,Overview,Startups,Issues,IssueDetail,Memory,Builds,Health}.tsx`、`src/api/client.ts`、`src/auth/session.ts`、`src/components/{MetricCard,TraceTree,ReferenceGraph,FilterBar,DataState}.tsx`；服务admin认证/会话/CSRF；测试`tests/e2e/performance.spec.ts`、`authorization.spec.ts`、`states.spec.ts`及格式/状态单测。

- [ ] **MP-11.1** 依确认稿实现登录与公共布局，权限在服务端执行；测试跨项目、采集令牌、普通JWT、会话退出/过期。通过：S04/W02无任何越权数据或旧缓存残留；证据真实401/403、截图、审计。
- [ ] **MP-11.2** 实现总览和启动筛选、趋势、分布、单次时间线。通过：W03值与真实查询/SQL一致，口径筛选互斥，null不是0；证据浏览器操作视频/截图和API回读。
- [ ] **MP-11.3** 实现问题树、内存引用链、构建和采集健康，状态变更乐观锁。通过：W04/W05能从事件找到对应源方法，维护操作有审计，文本注入无执行；证据真实样本、mapping和XSS负例。
- [ ] **MP-11.4** 两浏览器/两视窗全流程，与Figma逐屏对照；同源生产打包。通过：W06无假数据、不可点击、遮挡、控制台未处理错误；缺旧dist不能出包；证据Playwright、截图差异观察和隔离build/package。

```typescript
// 未采集时不能显示0ms；测试服务返回真实空样本结果。
await expect(page.getByText('暂无启动样本')).toBeVisible();
await expect(page.getByText('0 ms', { exact: true })).toHaveCount(0);
```

运行`npm.cmd --prefix performance-web ci`、`npm.cmd --prefix performance-web run typecheck`、`npm.cmd --prefix performance-web run test:unit`、`npm.cmd --prefix performance-web run test:e2e`、`npm.cmd --prefix performance-web run build`。这些scripts在本任务package.json明确定义；Playwright target必须是真实自有服务。

## MP-12 真实组合、故障恢复与业务隔离

文件：Phone `maestro/performance/combined.yaml`、服务真实集成测试、Web组合测试；Agent`tests/performance/run_acceptance.py`接线与本Task报告；不新增功能范围。

- [ ] **MP-12.1** 固定源码/配置/规格/依赖/APK，亲跑设备异常→队列→HTTP→MySQL→解析→Web链路。通过：E01四类核心事件逐ID可追溯，矩阵声明的确认与缺失状态正确；证据端到端索引。
- [ ] **MP-12.2** 断网、进程退出、服务重启、DB不可用、错mapping与满配额分别故障注入并恢复。通过：E02/E03无重复计数、无假accepted、无无界积压；证据原失败/恢复原键/唯一行。
- [ ] **MP-12.3** 正常包真实首页/搜索/登录/订单只读/聊天已有历史回归，运行1次真实模型只读问答并核实际工具与业务结果。通过：E04无性能UI、无重复业务执行/交易写入，模型/工具失败如实判阻塞；证据Maestro/Figma/回执/SQL与调用次数。
- [ ] **MP-12.4** 采集关闭/远程配置过期或篡改/后台限制/卸载重装组合。通过：E05业务保持可用，身份和数据按预期清理，签名失败不能开采集或执行代码；证据关闭前后与隔离构建。

```python
# Web中的事件必须与设备产生、服务持久化的同一事件对应，不能拼接不同APK证据。
assert device_event["eventId"] == stored_event["eventId"] == web_event["eventId"]
assert device_event["buildId"] == frozen_build_id
assert business_write_count_after == business_write_count_before
```

统一执行驱动对指定stage登记action后调用既有run/finalize；结果写私有evidence-index并由主Agent核对关键输出。E04不允许仅用mock回答或聊天文字“成功”代替真实工具/只读业务事实。

## MP-13 正式性能与容量

文件：新benchmark类与`Measure-PerformanceOverhead.ps1`、服务负载驱动和Web性能旅程；新增`docs/verification/matrix-performance/performance-report.md`。不写入意图实验台账，因为本任务测移动监控而非意图/模型实验；若另改意图实验则按项目台账另记。

- [ ] **MP-13.1** 固定B0/B1/B2精确树、同变体/编译/缓存、一台真机与服务负载；记录设备型号/API/ABI/页大小、温度/电量/刷新率。通过：Q01输入不混淆，全部正式样本编号预生成，性能结论限定该设备；证据freeze/环境与APK SHA。
- [ ] **MP-13.2** 跑规格第9节启动/帧/CPU/PSS和诊断峰值矩阵。通过：Q02/Q03/Q04全部相对门槛成立，失败样本不剔除；证据Macrobenchmark/Perfetto/资源序列和统计脚本。
- [ ] **MP-13.3** 跑100异常时延、1000离线补报、60000事件负载及10并发查询。通过：Q05/Q06逐ID唯一、时延和容量达标；证据事件发生/提交/Web可见时间及SQL回读。
- [ ] **MP-13.4** 跑Web交互与包体增量，汇总基线、绝对值、增量和不确定性。通过：Q07和所有性能门槛成立；设备缺失/资源不足不能标通过，必要停止本轮并保留首次失败。

```python
# 以冻结分组逐组判断，不能用总平均掩盖低端机或首次启动退化。
assert candidate_p95_ms - baseline_p95_ms <= max(50, baseline_p95_ms * 0.05)
assert unique_valid_ingested_events == 60000
assert candidate_jank_rate - baseline_jank_rate <= 0.01
```

记录所有实测命令、退出码、源版本、图表输入、分母与环境，普通慢样本全部保留；只有预先定义的前置失败可以阻止启动新轮次。性能失败不得通过修改本规格阈值消除。

## MP-14 最终闭合、文档与提交

文件：报告`final-acceptance.md`、`evidence-index.json`、`failure-ledger.json`、`apk-cleanup.md`、Phone运维手册与共享TODO/分支台账。规格不回写进度。

- [ ] **MP-14.1** 审核全部caseId、需求映射和证据身份，精确拟提交树隔离构建Android/业务后端/性能服务/Web。通过：F01必需项有有效新运行或限定复用、候选无私有依赖遗漏；证据构建身份和全文规格摘要。
- [ ] **MP-14.2** 对稳定候选完成最终适用全量与关键实际产物冒烟。通过：F02 Android/JVM/lint、业务Spring、性能服务、Web、必要UI/真实链路/性能证据完整；被影响源码改变即重跑相应场景，旧APK不能顶替。
- [ ] **MP-14.3** 最终报告五维结论，审核安全与精确文件清单，退出冻结后回写计划并提交。通过：F03提交只含验收范围、全文规格不变、提交树匹配；证据提交SHA与来源检查。不推送、不部署、不自动合master。
- [ ] **MP-14.4** 按已授权规则清理替代APK/临时包和自有资源，复查磁盘；报告遗留并询问该次master合并。通过：F04删除清单/字节/磁盘前后/保留原因完整，他人服务不受影响；只有收到当次同意才执行合并与复核。

最终常规入口：`./gradlew.bat :performance-monitor:testDebugUnitTest :app:testDebugUnitTest :app:lintDebug :app:assembleDebug :app:assembleRelease :app:assembleBenchmark`；`mvn -f backend/pom.xml verify`；`mvn -f performance-server/pom.xml verify`；Web四项scripts；Maestro/Playwright与统一验收finalize。命令退出0只证明对应动作，不证明尚未运行的项。

## 证据格式与复用

每项记录`taskId/caseId/evidenceId/sourceTree/specSha/planAcceptanceSha/configSha/dependencyLockSha/buildId/apkSha/deviceOrServiceIdentity/command/exitCode/actualResult/artifactPaths`；敏感参数仅保留变量名。证据选择表逐项写new_run/reused_exact/reused_unaffected/not_run/blocked/not_applicable，复用必须列原版本、输入摘要、环境、原结果和不受影响理由。

每Task报告分别给出需求符合性、代码质量、实际运行、源码可构建性和适用性能。文档/纯服务Task可按依赖证明UI不适用，不能省略最终真实APK/平台链路；故障驱动负例不是产品故障验收的替代。

## 本轮规划检查点

本计划所有MP执行复选框保持未勾选。2026-10-28仅核查现有源码与上游文档、形成设计和矩阵；没有安装依赖、编译、运行设备或部署。文档检查结果见[规划核查](../../verification/matrix-performance/planning-review-r1.md)，它不代表任何C/A/J/T/M/Q场景已通过。
