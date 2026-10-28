# 用户活动 RN 模块实施计划

> 执行者：同一个主 Agent 按步骤执行，不委派开发或验收 Agent。UI 确认后使用 executing-plans 流程续做；用户当前只授权文档和 Figma，本计划不构成产品开发授权。

**目标：** 在 Android 五 Tab 中接入 RN 活动中心，形成领取任务、订单达标、手动领奖和金币明细闭环。

**架构：** 原生导航/认证宿主＋可复用 RN 活动模块＋现有 Spring 业务库内的活动与金币服务。首期查询订单计算进度，领奖用数据库事务和唯一凭据保证一次入账。

**技术栈：** Kotlin/XML、React Native/TypeScript/Hermes、Spring/MySQL、Maestro、Figma。RN 精确版本由 ACT-02 前置锁定。

**规格：** [技术方案](../specs/2026-10-28-activity-rn-design.md)。**流程：** [项目级验收流程](../../verification/acceptance-workflow.md)。

## 全局约束与当前检查点

- 2026-10-28：方案方向已获用户确认；先文档，再 Figma；UI 确认前不编写产品代码。当前产品步骤均未运行。
- Android 集成，iOS 后续验收；底栏：首页、AI助手、订单、活动、我的。
- 统计使用北京时间、领取后的支付事实、多份一单；金币不可提现/抵扣；真实支付及退款执行不随本任务启用。
- RN 页面遵循 Figma，UI 不 TDD；服务端和非 UI 行为按适用定向失败断言与修复测试。新增/修改代码、测试及复杂配置注释全部中文。
- 设计示例奖励10/30/50非运营承诺；配置快照、并发唯一奖励、身份隔离和未知写回读为必需。
- 每步证据有效后才勾选；冻结期间先更新独立报告，退出冻结再回写本计划。未运行不计通过。
- Agent master `4e1b753f4502f7458e47f6b7144bb3be929bf983`；Phone master `afa44da6826c07b33a06ece4d3797082904aaa23`。本轮文档分支 `codex/activity-rn-design`。
- 分支起点重新核查、精确提交、隔离构建、APK清理及每次 master 合并另获明确授权。

## 文件与接口范围

以下新增产品路径为计划交付位置，本轮不创建源码。既有文件已按 master 核对；Flyway 新迁移编号在执行时从目标分支最大版本后取下一个，避免与其他任务冲突。

| 范围 | 文件位置 | 职责 |
|---|---|---|
| 本轮方案 | `docs/superpowers/specs/2026-10-28-activity-rn-design.md` | 冻结需求、业务规则和边界 |
| 本轮计划 | 本文件 | 稳定步骤、证据、动态进度 |
| 本轮 UI 清单 | `docs/ui-design/activity-rn-r1.md`、`activity-rn-r1.json` | 节点、链接、示例说明和用户确认记录 |
| 本轮报告 | `docs/verification/activity-rn/2026-10-28-design-review.md` | 文档/画布核验、原始失败与结果 |
| RN 入口与依赖 | Phone `activity-rn/package.json`、锁文件、`index.js`、`src/ActivityApp.tsx` | 版本锁定、入口注册和页面装配 |
| RN 宿主协议 | `activity-rn/src/host/ActivityHost.ts`、`AndroidActivityHost.ts` | 白名单认证、网络和导航接口 |
| RN 视图 | `activity-rn/src/screens/ActivityHomeScreen.tsx`、`TaskDetailScreen.tsx`、`CoinHistoryScreen.tsx`、`ActivityRulesScreen.tsx` | 对应已确认稿 |
| RN 数据 | `activity-rn/src/api/ActivityApi.ts`、`ActivityModels.ts`、`src/state/ActivitySession.ts` | 受控请求、类型和账号代际隔离 |
| RN 组件 | `activity-rn/src/components/TaskCard.tsx`、`StreakDays.tsx`、`RewardFeedback.tsx`、`src/theme/activityTheme.ts` | 设计组件/样式复用 |
| 原生宿主 | `android-app/app/src/main/java/com/fandazi/app/feature/activity/ActivityHostFragment.kt`、`ActivityHostModule.kt` | RN 挂载、生命周期及平台适配 |
| 原生已有入口 | `MainActivity.kt`、`FandaziApplication.kt`、`core/navigation/TopLevelNavigator.kt`、`res/menu/bottom_navigation_menu.xml`、`res/navigation/nav_graph.xml`、相关 Gradle 文件 | 五根导航、认证恢复、运行时配置 |
| 活动服务 | `backend/src/main/java/com/fandazi/feature/activity/` 下 ActivityTaskController、ActivityTaskService、ActivityProgressCalculator、ActivityTaskDefinition、ActivityTaskInstance、相应 Repository | 版本、领取与权威进度 |
| 金币服务 | `backend/src/main/java/com/fandazi/feature/coin/` 下 CoinController、CoinRewardService、CoinAccount、CoinTransaction、RewardGrant、RewardOrderEvidence、相应 Repository | 原子奖励、凭据、明细及冲正 |
| 退款协调 | 现有 `feature/refund/RefundService.java` 与活动补偿适配 | 只补必要事务协调，不实现真实退款执行 |
| 后端测试 | `backend/src/test/java/com/fandazi/feature/activity/`、`feature/coin/` | 规则/事务/真实 MySQL 与隔离 |
| RN 测试 | `activity-rn/src/__tests__/ActivitySession.test.ts`、`RewardRequest.test.ts` | 换号/请求状态/重试；不以 UI 快照代替验收 |
| 端到端 | Phone `maestro/activity/` | 与冻结源码相符 APK 的完整真实操作 |

接口生产/消费依赖：ACT-03 产出 tasks/accept/detail；ACT-04 产出 claim/account/transactions；ACT-02 产出 ActivityHost；ACT-05 消费上述接口和 ACT-01 确认稿。准确 HTTP 路径与返回字段见规格第6节，不重复另立协议。

## 执行步骤与通过条件

每项证据写入 `.runtime/acceptance/activity-rn/<步骤编号>/`；安全摘要与链接写入单独报告。下表的“证据”均要求候选树、命令、退出码和实际输出，设计步骤改为工具回执、节点清单与截图。

### ACT-00 文档与范围（AV00）

- [x] **ACT-00.1 基线记录。** 核对双仓 master、分支和原未提交来源；从 master 创建隔离文档分支。通过：本任务未复制共享未提交源码、Phone 未变。证据：rev-parse、status、文件范围。
- [x] **ACT-00.2 方案和计划落盘。** 逐条映射用户授权与方案章节；检查相对链接、步骤唯一性及无误勾完成。通过：范围、规则、数据、错误、设计、验收均有执行步骤。证据：文档差异、检查结果。
- [ ] **ACT-00.3 实施前测量协议。** UI 确认后明确设备序列、RN工具链、固定合成数据、编译模式、缓存/网络、预热次数和样本分母，确认规格第9节建议门槛。通过：先固定门槛再开发/测量；当前标待运行。证据：性能协议及确认记录。

### ACT-01 Figma 设计（AV00、AV02）

- [x] **ACT-01.1 设计资产盘点。** 核对现有文件字体、变量、公共底栏和按钮。通过：复用有依据，缺失资产明确；不修改历史确认稿。证据：页面/组件/变量清单。
- [x] **ACT-01.2 创建五 Tab 组件。** 建立首页/AI助手/订单/活动/我的，默认和选中可辨；完整底栏五种选中态。通过：顺序一致，五项可点区域≥44，矢量图标无占位，实例引用有效。证据：组件ID、结构回读、截图。
- [x] **ACT-01.3 创建活动状态页。** 覆盖规格 ACT-UI-01—09，重点主首页、连续任务、领奖及明细；页面393×852，布局可编辑。通过：状态语义一致、自动布局、无整屏栅格覆盖、无内容遮挡。证据：节点ID/类型统计、字体回读、截图。
- [x] **ACT-01.4 现有四页底栏对照。** 复制实际既有首页/AI助手/订单/我的稿到新版区域，只替换底栏；不重写原业务页。通过：五 Tab 与活动一致，原稿保持。证据：来源与复制节点映射、截图。
- [ ] **ACT-01.5 用户确认 UI。** 提供设计链接和本轮范围，等待明确确认。通过：用户指定版本通过；修改意见先落设计再复核。本轮必须停在这里，不勾选、不进入 ACT-02。证据：用户确认内容、版本、节点集合。

### ACT-02 RN 兼容性与宿主（AV01—03）

- [ ] **ACT-02.1 依赖冒烟。** 检查 Node、JDK、SDK、Gradle、Hermes/ABI；选定支持版本后做最小RN挂载与带Bundle构建。通过：固定锁文件可复现，不能只在Metro连接时成功。证据：依赖清单、构建日志、实际启动。
- [ ] **ACT-02.2 五根导航与认证适配。** 修改原生菜单/导航/会话映射，装配ActivityHost；记录登录恢复、返回键、tab保存/重选。通过：五项正确选中，无双底栏，无旧业务叶子重放；换号销毁旧状态。证据：导航定向测试与新APK操作。
- [ ] **ACT-02.3 生命周期验证。** 首进懒加载、离开停止刷新、旋转/重建、后台返回、初始化失败重试。通过：无重复运行时/请求、账号变化后迟到响应不能污染。证据：定向测试、生命周期日志及截图。

### ACT-03 活动定义、领取与进度（AV02—04）

- [ ] **ACT-03.1 规则定向失败断言。** 建立合成订单与可控时钟，断言领取前付款排除、多份一单、跨日、三日连续中断、无支付时间排除。通过：失败来自指定断言，非命令/环境错误。证据：首次失败输出。
- [ ] **ACT-03.2 实现定义和领取。** 新迁移、版本快照、每日周期唯一与连续周期唯一；同键同请求返回原实例。通过：同键异载荷拒绝、领取窗口有效、任务配置异常不能产生实例。证据：定向通过及迁移空库/已有库验证。
- [ ] **ACT-03.3 实现批量权威进度。** 按本人/支付时间读取，退款申请排除、周期判断在服务端。通过：两用户互不串、截止前达成可在宽限期领奖、无N+1查询。证据：真实MySQL数据/查询计划及接口回读。

### ACT-04 金币与唯一执行（AV02—05）

- [ ] **ACT-04.1 原子发放失败断言。** 覆盖同实例并发、两个不同任务并发、同键异内容、写入中途异常。通过：红测对应重复账/余额/回滚断言。证据：首次失败。
- [ ] **ACT-04.2 实现发放和明细。** 固定任务/订单/退款/账户锁序，唯一grant与流水，余额和状态同事务。通过：20并发请求同任务仅1个奖励/1条发放流水，返回同回执；事务故障无半账。证据：真实MySQL并发日志及逐用户账本守恒。
- [ ] **ACT-04.3 退款协调与冲正。** 真实申请冻结；受控终态适配测试成功退款重算、冗余订单保留奖励、重复终态只冲正一次。通过：申请与领奖竞争无穿透，发放/冲正不死锁、不负数；受控测试与真实服务证据分开。证据：组合测试、锁序图、账本回读。
- [ ] **ACT-04.4 未知写与权限。** 在提交后断开响应，查询原回执；他人实例、不同账号同键、JWT失效、限流和服务故障。通过：不新造请求重发、不泄露他人事实。证据：HTTP及数据库对应记录。

### ACT-05 RN 页面与组合（AV02—04、AV06 UI）

- [ ] **ACT-05.1 按确认稿实现。** 任务/进度/反馈/明细组件与真实接口接线；示例数据不得进入生产展示。通过：所有ACT-UI状态可达、按钮动作与服务端allowedActions一致。证据：类型检查、定向非UI测试、页面截图。
- [ ] **ACT-05.2 真实主流程。** 领取→原生下单/模拟支付→回活动→领奖→明细，覆盖普通购买入口。通过：后端订单、任务、唯一流水与UI一致；支付后未自动领奖。证据：Maestro、实际截图、逐对象数据库回读。
- [ ] **ACT-05.3 边界组合。** 换号/401、双击、领奖超时、断网、空任务、过期/中断、进程重建；五Tab及AI/订单回归。通过：无假成功、旧账号数据、不可点击/重叠。证据：对应APK SHA256、场景结果、Figma逐屏对照。

### ACT-06 最终闭合（AV03—08）

- [ ] **ACT-06.1 冻结候选。** 保存精确拟提交树、完整规格/计划摘要、依赖、输入数据和证据选择表。通过：新运行/复用/未运行分类完整，复用能证明不受影响。证据：manifest和selection。
- [ ] **ACT-06.2 固定性能。** 在ACT-00.3环境测活动首进/再进、列表与领奖接口、20次切换PSS、包体增量。通过：预先确认门槛全部满足；未测/失败单列。证据：原始样本、分位数计算和资源曲线。
- [ ] **ACT-06.3 全量与隔离构建。** 非开发目录快照中运行后端测试/打包、RN类型/行为检查、Android单元/lint/构建；运行该APK无Metro主链路。通过：不依赖未提交资源；缺既有ASR资产按既有受控导入规则补齐，不规避校验。证据：树摘要、命令、退出码、产物SHA256。
- [ ] **ACT-06.4 报告与精确提交。** 汇总需求/质量/实际运行/可构建/性能五维，记录原失败、修复复验及延期。通过：必需项有通过证据，无阻塞再标整体完成。证据：报告、差异、精确提交号。
- [ ] **ACT-06.5 清理与合并询问。** 核实同用途旧APK绝对路径、摘要、占用，清理已替代包及本任务临时包，记录数量/字节/磁盘前后；释放自有服务。通过：保留最新验证包及有明确用途保留项；询问该次master合并并等授权。证据：清理清单和合并授权。本轮无APK，不执行清理。

## 运行命令入口与证据表

文档阶段使用 `git diff --check`、本任务Markdown相对链接存在性及步骤编号检查，Figma使用节点回读和截图。产品阶段先读取实际构建入口，再在报告写入实际使用的完整命令，不把下列计划命令当成已运行：

- Phone/backend：`mvn test`、`mvn package`；真实MySQL使用项目既有测试配置与环境变量，不写入凭据。
- Phone/android-app：`./gradlew.bat :app:testDebugUnitTest :app:lintDebug :app:assembleDebug`；发布Bundle按固定验收变体另构建。
- Phone/activity-rn：锁文件确定后 `npm ci`、`npm run typecheck`、`npm test -- --runInBand`，脚本随ACT-02装配。
- Phone：`maestro test maestro/activity/`，实际设备、API入口和APK身份写入证据。

| 步骤 | 本轮变化 | 证据方式 | 原版本与环境 | 实际结果/路径 | 理由 |
|---|---|---|---|---|---|
| ACT-00.1/00.2、ACT-01.1—01.4 | 文档与Figma | 本轮新运行，已通过设计/文档自检 | 双master及Figma当前文件 | 见设计报告 | 本轮授权范围 |
| ACT-01.5 | 用户UI确认 | 待确认 | 本轮设计版本 | 用户确认前不得通过 | 明确的人审边界 |
| ACT-00.3、ACT-02—06 | 产品实现与验收 | 未运行 | UI确认后固定 | 无产品测试或性能结果 | 本轮不写代码 |

## 自审映射

规格1—3→ACT-00/02；规格4→ACT-03/04；规格5—6→ACT-03/04/05；规格7→ACT-02/05；规格8→ACT-01/05；规格9→ACT-00.3/06。未将iOS、真实支付、真实退款处理、兑换或Agent扩展混入完成条件。

## 2026-10-28 设计交付检查点

ACT-00.1/00.2及ACT-01.1—01.4已按本轮文档和设计证据闭合。共26个稳定执行步骤，本轮勾选6项；15张活动状态页、5张业务页底栏对照和1张导航总览完成。ACT-01.5等待用户明确确认，ACT-00.3及ACT-02—06未运行。详见[设计报告](../../verification/activity-rn/2026-10-28-design-review.md)。

## 2026-10-28 游乐园视觉 r2 修订

用户明确要求活动页彩色、有游乐园感觉。以[视觉修订说明](../../ui-design/activity-rn-r2.md)补充原规格，原技术规格完整摘要保持不变。

- [x] **ACT-01.R2.1 首页视觉改版。** 验收动作：回读及查看245:33。通过条件：彩色游乐园插画、任务票券、连续路线和清晰余额/按钮；证据：r2首页PNG及节点清单。
- [x] **ACT-01.R2.2 关联状态同步。** 验收动作：逐屏查看16张更新画板并核查原型。通过条件：游客/进行中/已领取/详情/反馈风格一致，处理中、未知与失败不混淆；证据：r2总览、状态文案与原型目标回读。
- [x] **ACT-01.R2.3 设计与文档检查。** 验收动作：21屏边界/字体/原型核查，截图导出，冻结摘要、文档链接和索引隔离快照校验。通过条件：越界与失效目标为0，文件可解析、图片完整、原规格不变；证据：[r2报告](../../verification/activity-rn/2026-10-28-design-r2-review.md)、validation-r2.json。

ACT-01.5继续等待用户明确确认当前r2；ACT-00.3与ACT-02—06未运行。原26步骤完成6项不变，本次单列3项设计修订自检。无产品代码或APK，不将UI自检记作业务验收。
