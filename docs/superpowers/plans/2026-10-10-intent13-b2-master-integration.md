# B2 十三类意图合入 master 实施与验收计划

日期：2026-10-10。状态：本轮适用集成验收及 MI-08 双仓合并完成；MI-04 共享部署切换未运行，继续延期。下列冻结验收动作和实际结果以按步骤验收报告为准。

由同一主 Agent 使用 executing-plans 顺序实施；不派子 Agent。依据 `../specs/2026-10-10-intent13-b2-master-integration-design.md`。用户已选择未扩充 B2，复杂分类精度优化延期；本计划只验证集成和工程正确性，不恢复停止的扩样 A/B 实验。设备与服务使用前登记，验收标准在实现前冻结。

## 执行前约定

- Agent master 设计检查点：`2904033a364f7d3ead1cc223285b711647cf8801`；手机 master：`11e7c83bad711394e38da82cf03e77149209dfd9`。开始时重新核对，采用各自最新 master。
- 两仓新分支均为 `codex/refactor-intent13-b2-integration`，新建前确认名称未被其他任务使用。记录 worktree 绝对路径，优先使用 D 盘。现有实验目录只读提取；不重置其中的未提交改动。
- B2 来源为旧实验 `.runtime/intent13-r2/acceptance-r2/`，根据冻结清单逐文件核对；模板版本 goals-v3，SHA256 `ea2a2c0e00f2d7a41893a889d94bde27a860a9175f843b42143f423d19299178`。
- Agent 产品、Spring/Android 产品、历史基线和实验资料分别列入精确文件清单；密钥、APK、私有日志、模型资产和数据库不入库。
- 以下命令是执行计划，不代表本轮已运行。Python 使用项目已配置环境；Maven/Gradle 使用项目固定工具链。命令退出码、环境、实际数量、失败与复验分别登记。

## MI-01：登记双仓基线与移植清单

- [x] 在两仓分别运行 `git status --short`、`git rev-parse master`、`git log --oneline` 与 `git worktree list`，登记原未提交改动和所属任务。
- [x] 从各自 master 创建集成分支；已有同名分支时核对后复用，不强制覆盖。
- [x] 核对 B2 243 文件验收清单，标记运行时必需文件、配置、测试、旧依赖和不用移植的实验资料。对照手机实验分支实际 diff，排除未跟踪 assets。
- [x] 生成 `source-selection.json`：每个选入文件记来源、SHA256、目标路径、移植方式；记录两仓 master 到旧实验起点的差异。

通过条件：新分支起点等于读取的 master，原工作区无本任务覆盖；B2 源码可追溯，当前扩样配置不混入；设计列出的 master 修复均有保留责任文件。证据：基线状态摘要、来源清单、两仓 HEAD。状态：已通过；实际命令、退出码及树摘要见 `../../verification/intent13-b2-master/2026-10-10-integration-report.md`。

## MI-02：集成 Agent 单标签、DAG 与最新业务修复

- [x] 移植设计第六节的分类、路由、DAG、审计和协议增量，`service/engine.py` 以最新 master 为底稿合并。模板逐字节使用未扩充 B2。
- [x] 先核对已有定向测试；新增或改变的非 UI 行为补充能证明缺陷的中文测试，保留首次指定失败与修复结果，不为纯移植重复编写同构测试。
- [x] 对 B2 分类输出、低置信度兜底、九类任务白名单、目标覆盖、确认/幂等和旧任务拒绝恢复执行定向测试。
- [x] 将 master 的退款中途问候与无定位推荐测试并入同批组合验证；DAG 门店搜索读取最新可选城市工具契约，保留不能伪造定位的约束。

在 Agent 集成目录执行：

```powershell
python -m pytest -q tests/test_single_label_intent.py tests/test_intent13_output_contract.py tests/test_intent13_fault_paths.py tests/test_composite_goal_coverage.py tests/test_intent13_protocol.py tests/test_agent_service_dag.py tests/test_refund_greeting.py tests/test_store_without_location.py
python -m compileall -q intent dag service node/base_node states persistence
```

通过条件：上述机制与 master 业务回归实际通过；不存在运行路径依赖模型 `is_composite`；`composite` 不进入子任务白名单；B2 模板摘要一致。发现规划工具错配/目标遗漏时定向修复执行路径并重新冻结，不把修复冒充旧 B2 原始成绩。证据：实际命令、退出码、JUnit/日志、修改文件清单。状态：已通过；实际命令、退出码及树摘要见 `../../verification/intent13-b2-master/2026-10-10-integration-report.md`。

## MI-03：集成双仓契约、Spring 与部署入口

- [x] 手机仓权威 v2 契约与 Agent 副本逐字节一致；工具契约保留最新 master，重新生成 manifest 与来源摘要。
- [x] 移植 Java 版本化校验、请求路径与事件消费；新增 `application.yml` 协议配置。版本不匹配、旧检查点、半截流和未知终态必须转成明确客户端失败，不自动重放。
- [x] 核对 `backend/pom.xml` 资源打包；补充 `Intent13ProtocolTest`，同时保留 1.1 历史事件与旧调用方测试。
- [x] 调整 Agent `Dockerfile` 健康探针；登记 compose、`start-fandazi-services.ps1`、`start-fandazi-agent.ps1` 和它们实际调用脚本，统一目标版本/地址/源码目录。旧证据脚本不改。
- [x] 明确设置 `FANDAZI_NEW_AGENT_ROOT` 指向本轮验收源码，防止启动脚本默认进入仍处于旧功能分支的 `D:/project/-Demo-master`。版本冲突在 HTTP 客户端、`AgentGatewayService.java` 与任务绑定处单列处理，不自动重放旧确认。
- [x] 验证实际 Spring 超时为配置的 90000ms，缺配置/错误版本显式失败；不以扩大超时掩盖无终态问题。

命令：Agent `python -m pytest -q tests/test_cross_repo_contracts.py tests/test_agent_service_api.py tests/test_spring_tool_client.py`；手机 `backend` 目录执行 `mvn test`、`mvn -DskipTests package`。Agent 测试设置 `MOBILE_PROJECT_ROOT` 为本次手机集成 worktree 的绝对路径，防止误读旧契约。

通过条件：两版合法事件分别通过；v2 拒绝旧复合布尔、跨 run/trace/序号/版本混用；JAR 内含 v2 契约；真实 v2 健康和最小运行请求成功。部署构建、迁移或服务不可用单列受阻。证据：契约 SHA、测试/打包日志、探针和脱敏事件序列。状态：已通过；实际命令、退出码及树摘要见 `../../verification/intent13-b2-master/2026-10-10-integration-report.md`。

## MI-04：数据库迁移与旧任务切换演练

- [ ] 在隔离 MySQL 建立旧版审计行、已完成任务、等待确认任务与结果不确定任务，记录基线计数；不使用真实用户数据。
- [ ] 执行可空迁移并复查，验证重复运行不改变历史事实；旧写入与新版 NULL 字段写入均可读。
- [ ] 演练旧任务仍未完成时拒绝切换；通过原版本完成或明确取消后再切换，不能直接删除状态或把旧任务标为 v2。
- [ ] 演练新版服务拒绝旧 runId，Spring/Android 展示版本提示；新版服务重启可恢复本版本检查点，写操作只发生一次。
- [ ] 演练返回旧部署版本时仍不把 v2 暂停任务交给 A；保留新版历史和可空字段。

通过条件：旧记录数量/内容不受迁移破坏，审计故障不阻断路由；不存在自动跨版本续跑或重复写入；运行任务未清空时不能声称切换完成。证据：迁移前后 Schema/安全计数、任务状态、接口退出状态、合成后端写入计数、切换与回退记录。状态：隔离迁移与旧任务拒绝演练通过；共享旧任务仍有未完成项，实际部署切换未运行。

## MI-05：Android 消费兼容与最新 APK

- [x] 在 master 最新 `AgentRenderRows.kt` 上补入 `intent=composite` 展示判断，保留旧历史 `isComposite` 兼容和终态隐藏进度逻辑。
- [x] 核对 `AgentRepository.kt`、ViewModel、历史恢复、确认卡片、事件身份索引和错误映射。只修改实际不兼容点；内部 2.0 不改变公开历史接口的 1.0。
- [x] 在 `AgentRenderRowsTest.kt` 及实际受影响的历史/确认测试补充 v2、旧历史、终态和重放场景；UI 不使用 TDD 代替真实设备验收。
- [x] 从本轮冻结手机源码的隔离快照构建，API 地址按登记端口设置。核对 APK 包名、来源与 SHA256。

在手机 `android-app` 的隔离快照执行：

```powershell
.\gradlew.bat :app:testDebugUnitTest :app:lintDebug :app:assembleDebug :app:assembleDebugAndroidTest -PdebugApiBaseUrl=http://10.0.2.2:18182/api/ --no-daemon --max-workers=2
```

18182 若被其他任务占用，冻结前登记空闲端口，并同步构建参数及证据；不能安装指向错误服务的 APK。现有依赖/资产按受控来源提供，不把旧工作区未知 assets 复制入源码。通过条件：适用单测、lint、编译通过；未运行设备验收时仅记构建通过。证据：源码树、构建日志、APK 摘要。状态：已通过；实际命令、退出码及树摘要见 `../../verification/intent13-b2-master/2026-10-10-integration-report.md`。

## MI-06：真实链路与 Maestro 按步骤验收

- [x] 先固定设计 UI-01 至 UI-07 的请求、夹具、预期标签/目标、允许工具、确认及禁止副作用；标出已接受的 B2 分类例外，不按结果修改预期。
- [x] 记录设备/服务归属；首次安装前卸载旧饭搭子及薄荷音乐，安装 MI-05 的最新 APK，实查 API 地址和两服务构建来源。
- [x] 新增手机 `android-app/maestro/intent13-b2-single.yaml`、`intent13-b2-composite.yaml`、`intent13-b2-confirmation.yaml`、`intent13-b2-recovery.yaml`、`intent13-b2-errors.yaml`，实际运行完整用户路径。
- [x] 实跑已有 `chat-progress-lifecycle.yaml`、`chat-store-without-location.yaml`、`refund-greeting-ending.yaml`、`store-tab-stability.yaml`；为其他现有 Maestro 流程建立适用矩阵并执行综合回归。
- [x] 每个场景关联 runId/traceId、协议版本、服务标签、DAG 目标、工具事实、客户端截图；与已确认 Figma 逐屏核对。
- [x] 用实际客户端时间点记录发送到首次进度/最终回复，分类时间另记。失败和慢请求保留，模型故障与设备断连分别统计，不重跑覆盖首次记录。

单流程命令形式：`maestro --device emulator-5560 test android-app/maestro/intent13-b2-composite.yaml`，其余按清单逐个执行并保存退出码。设备若更换，重新登记环境，不能拼接为同一性能批次。

通过条件：UI 有真实接口数据，全部必需操作可达；补槽/确认/取消/恢复正确，目标无执行遗漏，未确认写入为零，失败不报成功，无新增崩溃/ANR/错误进度。分类例外与执行失败分列；分类例外不自动使涉及业务副作用的场景通过。旧版未完成 UI 验收不能复用为本轮通过证据。状态：按本轮适用场景通过；十二类逐条记录与网络故障截图见独立报告，分类误判仍作为已接受限制。

## MI-07：冻结精确交付树与隔离综合验证

- [x] 自测结束后冻结两仓产品源码、配置、依赖、规格/计划及夹具，生成摘要；由同一主 Agent 在独立快照进入验收。
- [x] Agent 执行适用综合 `pytest` 与 `compileall`；两个固定十二类历史评测单列在 A 基线验证，不改其预期适配十三类。需真实服务的测试在本轮环境实跑或明确标记未运行，不把 skip 当通过。
- [x] Spring 运行完整适用 Maven 测试与 package，Android 运行 MI-05 构建检查；新组合不同于旧快照，不仅引用旧 585 项通过记录。
- [x] 在最终快照产物上完成 MI-06；若验收发现源码/配置需修改，退出冻结、保留失败、修复后重跑受影响测试及组合链路。
- [x] 报告需求符合性、代码质量、实际运行、源码可构建性、性能五项结论；记录 B2 已接受的分类与耗时限制。
- [x] 核对新旧 APK 用途与摘要，按项目规则清理被替代/临时包，记录数量、字节、空间及保留原因。

通过条件：冻结摘要验前验后相同，必需工程步骤均有实际证据，执行正确性阻塞为零。报告先登记实际状态，退出冻结后只回写本计划勾选，不修改标准。状态：精确树隔离验收、最新 APK、实测耗时和 APK 清理已通过；小样本无 P95 达标推论。

## MI-08：精确提交、双仓合入与核对

- [x] 检查 `git diff --check` 与逐文件暂存清单，形成两仓精确提交，登记依赖和对应版本；不使用全仓暂存混入旧实验或其他任务内容。
- [x] 报告拟合入提交、验收结果与已接受限制，按用户既有约定询问本次是否合入 master。用户明确同意该次合并后执行。
- [x] 再核对两仓 master 是否仍为验收基线；若变化，先重新集成并验证受影响组合，不直接把旧验收结论套给新合并树。
- [x] 依次合入两仓并记录合并前后 SHA/树摘要；核对合并树的产品范围与已验收树一致。若不一致，重新构建和验证差异范围。
- [x] 更新两仓台账、本轮报告及 `docs/experiments/intent-routing-experiments.md` 的 `IR13-B2-MERGE` 记录。实际服务切换遵守 MI-04，Git 已合并不自动记部署完成。

通过条件：两仓版本配套，合并树与验收来源可追溯，适用合并后回归通过，最终 APK/服务状态与报告一致；单仓成功或仅构建成功不能宣布整体完成。状态：用户本轮明确回复“同意合入”，Agent 合并 `73ce5c6`、手机合并 `c4c3b16`；两合并树与批准来源一致，合并后 Agent 610 通过/20 跳过、Spring 202 通过及打包成功。APK 与隔离快照产品源码一致，复用已通过证据；实际共享部署切换仍按 MI-04。

## 证据位置与当前结论

- Agent 本地报告：`docs/verification/intent13-b2-master/2026-10-10-integration-report.md`。
- 安全结果：`tests/results/intent13-b2-master/`；私有材料进入忽略运行目录，不输出凭据。
- 手机仓同步报告与 `docs/development/branch-management.md` 登记跨仓组合。
- 本轮在线测量、Android 真实联调、精确拟提交树隔离验收、Git 提交与双仓 master 合并已完成，合并后回归通过；关键结果与树摘要见按步骤验收报告。先登记报告后回写本计划，冻结验收标准未修改。共享旧任务未收尾，实际部署切换未运行，不将 MI-04 未执行项勾选通过。
