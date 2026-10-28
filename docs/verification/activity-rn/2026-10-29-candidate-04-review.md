# 活动 RN candidate-04 按步骤验收检查点

> 后续更新：用户明确授权后，真实429于本轮实际通过；Phone已精确提交bd3498c，未合master。见[最终验收报告](2026-10-29-final-acceptance.md)。下文保留授权前检查点事实。

2026-10-29。同一个主 Agent 完成实现、自测、真实服务组合、设备验收和本报告。**主体功能已实现；真实 429 限流验收尚未运行，整体未完成、未提交、未合入 master。** 本文是最新结论；[此前报告](2026-10-28-implementation-acceptance.md)保留首次失败及各时点事实，不用本报告覆盖历史。

## 范围与版本

用户确认的是 [r2 彩色游乐园设计](../../ui-design/activity-rn-r2.md)，确认记录见 [UI 授权](2026-10-28-ui-approval.md)。已实现五个原生底部入口（首页、AI助手、订单、活动、我的）及 RN 活动首页、连续任务详情、领取/领奖反馈、金币明细、规则和各异常状态。业务来自 Spring/MySQL；支付仍为项目既有模拟支付。iOS、金币兑换/提现、真实支付及退款渠道、运营后台、Agent 意图扩展不在本次交付范围。

| 身份 | 冻结值 |
|---|---|
| 文档工作树 | `C:/Users/caid0/.codex/worktrees/activity-rn-design/-Demo-master`；分支 `codex/activity-rn-design`，HEAD `31352df2e76a91d312ecafdec8f61b8fb4b78bc8` |
| 文档分支起点 master | `4e1b753f4502f7458e47f6b7144bb3be929bf983` |
| Phone 工作树 | `D:/project/phone-agent/.worktrees/codex/activity-rn`；分支 `codex/feat-activity-rn` |
| Phone HEAD / 分支起点 master | `afa44da6826c07b33a06ece4d3797082904aaa23` |
| candidate-03 产品树 | `6d14881874f223e718e306768b3d5bc19db2f23e`，相对 HEAD 81 文件 |
| candidate-04 拟提交树 | `3179184410fa22a8ec283b5820413312d21779a0`，相对 HEAD 102 文件；相对 candidate-03 的 22 个变化全部为测试/驱动及说明 |
| 隔离源码 | `D:/rn-act-03`；全部 2358 个归档文件核对，无实质差异，22 个测试文本只有 CRLF/LF 差异 |
| 完整规格 SHA256 | `DD791E9839B95EC818E46158C0B96E8C0B331EE6952336E62BE95A06394DB598`，包括状态行保持不变 |
| 验收时计划 SHA256 | `9DF0C795237AA21E9C5E639A8FFE007BD8693BEA491F5034D45FDEBB93AA77B1`；退出冻结后只回写进度 |
| 应用 APK | `D:/rn-act-03/android-app/app/build/outputs/apk/benchmark/app-benchmark.apk`，293631063 字节，SHA256 `EBE369B164DB6C292424182693820678314E26124ADA3F5646EA5B5B71B30AB3` |
| 设备测试 APK | `D:/rn-act-03/android-app/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk`，SHA256 `EC58535668C9ED278014ED3B447B46C45EF5F5B68963B40FCCBBDE24522AD24B` |

证据根目录 `D:/project/phone-agent/.worktrees/codex/activity-rn/.runtime/acceptance/activity-rn/`，下文 `C03/`、`C04/` 分别指该目录中的 candidate-03、candidate-04。开发定向证据 `R/` 指 Phone 的 `.runtime/activity-rn/`。完整路径、摘要、退出码和复用理由见 [selection.json](D:/project/phone-agent/.worktrees/codex/activity-rn/.runtime/acceptance/activity-rn/candidate-04/selection.json)，冻结清单见 [manifest.json](D:/project/phone-agent/.worktrees/codex/activity-rn/.runtime/acceptance/activity-rn/candidate-04/manifest.json)。私有账户、密码、JWT 和完整凭据输入日志不进入提交。

## 证据选择与步骤结论

构建与性能条件为已授权现有 `emulator-5580`、API 36.1、x86_64、4 核/2GB、1080×2340/density440，benchmark 内置 Hermes Bundle、无 Metro；360dp 检查时改为 density480 后恢复。RN 0.86.3 / React 19.2.3 / Node 24.20 / JDK 17.0.17 / Gradle 8.13 / AGP 8.12 / Kotlin 2.1.20。未新建、克隆、导入或重建模拟器。

| 步骤/场景 | 证据方式与输入 | 实际结果、命令及安全路径 | 结论/复用理由 |
|---|---|---|---|
| ACT-00.3、02.1 | 本轮固定协议、隔离构建及实机运行 | [测量协议](measurement-protocol.md)先于正式测量；`npm ci`、`npm run typecheck`、`npm test -- --runInBand` 退出0；C03/npm-ci.log、rn-typecheck.log、rn-test.log | 通过，固定依赖、嵌入 Bundle 可运行 |
| ACT-02.2/02.3 | 449 项原生单元复用 C03；C04 设备/导航新增实测 | `am instrument -w -e class ...ActivityLifecycleDeviceTest ...`，`OK (1 test)`；前后台、Activity 重建、同一个 Host、受控 RN 异常和真实重试按钮均通过；C04/lifecycle-device.log、navigation-retest.log、rotation.log、session-revoked.log | 通过。只新增 androidTest，未改产品；原生鉴权绑定和 RN 代际隔离单元证据仍有效 |
| ACT-03.1、04.1 | 开发期指定失败证据，最终通过另列 | R/rules-red.xml（6 个指定断言失败）、ledger-red.xml、claim-red.xml；命令/环境异常不计红测；R/ledger-first-failure.xml 保留并发旧快照故障 | 测试建立步骤通过；中途写入指定 SQL 异常及回滚另在 C04 真实执行 |
| ACT-03.2 | C03 空库32项迁移复用；C04 新运行旧库升级 | `mvn -Dtest=ActivityMigrationMysqlTest test`，显式启用专用升级库，1项通过/退出0，C04/migration-upgrade.log。旧31项结构插入合成历史订单后只应用1项新迁移，整行不变，paid_at 仍为 null，未补造任务事实 | 通过；保留历史数据，不把缺失支付时间补成有效订单 |
| ACT-03.3 | 规则/真实账本与 HTTP 证据复用，新核对索引/状态 | R/recovery-green.log、http-combination-01/results.json；C04/final-database-readback.json。按本人一次批量读取订单；EXPLAIN 可用 idx_activity_order_paid，本次小数据实际选用户索引，不宣称强制命中新索引 | 通过；产品查询、规则及输入契约未变，边界含跨日/连续中断、领取前排除、多份一单、宽限期 |
| ACT-04.2 | C04 新运行真实 MySQL 12项，C03 真实 HTTP 并发复用 | `mvn -Dtest=ActivityLedgerMysqlTest test`，12项/0失败/0跳过，退出0；C04/ledger-midwrite.log。受控 BEFORE INSERT 异常发生于流水写入处，奖励/依据/账户/请求整体回滚，原键恢复后唯一账；HTTP20并发只有1奖励、1流水 | 通过；同库事务/当前读/唯一约束不变，逐用户核对账本守恒 |
| ACT-04.3 | 真实退款申请/竞争复用；受控终态新运行 | R/http-combination-01/results.json：实际申请成功，竞争场景退款获胜、领奖409、无发币。C04/ui-terminal-fixture-retest.log：`ActivityUiStateMysqlTest` 1项通过，内部适配两次回调只1条冲正；既有冗余订单/退款回归在全量通过 | 通过。受控终态不是实际退款资金渠道；真实申请与受控回调证据分开 |
| ACT-04.4 未知写/权限 | C04 实际服务、故障代理、JNI 桥和数据库 | C04/accept-unknown.log、accept-recovered-retest.log、recovery-present.log、recovery-cleared.log，以及 ui-claim-recovery/processing-unknown.log、pending-present.log、recreated.log、pending-cleared.log、mysql-readback.json 均退出0。原始请求只有1次POST；原键持久化、同身份桥读、只读恢复、清除、唯一账本均核实。真实401及503另有证据 | 子场景通过；**整个 ACT-04.4 保持未勾选，真实429未运行** |
| ACT-05.1/05.2 | 同一 EBE369…APK 新运行主链路及逐屏对照 | `maestro --device emulator-5580 test <单场景文件>`，主流程退出0；C03/ui-main/mysql-readback.json：用户6，领取后真实模拟支付订单，READY 时余额0，明确点击领奖后余额10、唯一奖励/流水；详见下一节 | 通过；没有自动领奖，也没有前端假余额 |
| ACT-05.3 | C03/C04 对应 APK 的组合运行 | 360dp、换号、实际401、双击、提交后丢响应、原键进程恢复、真实503、空态/加载、结束记录、旋转、五Tab回归均通过。日志见 C04/selection.json 及下节截图。真实API响应由代理透传，故障配置已恢复 | 通过本步骤列明边界；429归属 ACT-04.4，不能以此替代 |
| ACT-06.1 | C04 冻结后差异/证据核对 | manifest.json、selection.json、isolated-source-check.json、backend-product-identity.json、quality-scan.json | 通过。运行 JAR 与隔离 JAR 产品类一致；迁移仅换行差异，规范化 SQL 摘要相同 |
| ACT-06.2 | 限定复用 C03 完整性能组 | 见性能表；原样保留10月28日全部原始样本，相关源码/构建/依赖未变化 | 通过时间/稳定性门槛；包体只报告增量 |
| ACT-06.3 | C03 全量/隔离构建复用，加 C04 测试增量重新编译执行 | RN 10项通过；Android449项通过、lint0错误/742警告、benchmark构建成功。后端 `mvn -DargLine="-Xmx1024m -Dspring.test.context.cache.maxSize=2" -DforkCount=1 -DreuseForks=false package`：480项中474执行通过、6既有门控跳过。C04账本12项、升级1项、终态1项及设备测试另行通过 | 通过适用范围；不能写成新候选全部重新跑过，也不能把6跳过计通过。既有 pom 排除项未改变 |
| ACT-06.4/06.5 | 报告已写，清理已执行一轮 | 429待授权；无最终提交；已清理的旧包及保留例外见下节 | 未完成；不询问合并、不执行合并 |

本轮没有模型或 Agent 工具变更，不运行无关模型实验。AI 回归为原生入口、页面和返回可用，非新增模型能力验收。

## APK 与确认稿逐屏对照

设计文件 `FxsWKGs10z7BL1MhFAOqFN`，r2 页面 `245:32`；设计 PNG 在 `docs/ui-design/activity-rn-r2/`，四个既有业务页底栏对照在 r1。截图根目录为 `C:/Users/caid0/.maestro/tests/`；下表目录均为该目录下实际 Maestro 运行，不是 HTML 预览。已查看相应截图并对照确认稿。

| 规格/页面 | Figma 节点 | 实际截图目录/文件 | 对照结论 |
|---|---|---|---|
| ACT-UI-01 彩色首页、领取/达标/已领取 | 245:33、250:1253、250:1332 | `2026-10-28_222323/formal-main/takeScreenshot/` 的 formal-accepted、formal-ready-no-auto-reward；恢复后的页面及窄屏首页 | 乐园插画、彩色票券、金币区域与原生五Tab结构一致；余额/奖励为后端实值 |
| ACT-UI-02 游客 | 245:34 | `2026-10-29_002937/formal-guest/takeScreenshot/formal-guest.png` | 登录入口可用，详情只读不产生领取 |
| ACT-UI-03 连续任务详情 | 245:35 | 同目录 `formal-public-detail.png`，360dp详情 | 三日路线、规则与动作清楚，窄屏可滚动 |
| ACT-UI-04 成功反馈 | 245:36 | `2026-10-28_222323/formal-main/takeScreenshot/formal-success.png` | 真实成功回执后显示金币到账 |
| ACT-UI-05 明细/撤回 | 245:37 | 主流程 `formal-ledger.png`；`2026-10-29_001730/formal-terminal/takeScreenshot/formal-reversal-ledger.png` | 奖励+10、冲正-10及余额0与账本一致 |
| ACT-UI-06 规则 | 245:38 | `2026-10-29_002937/formal-guest/takeScreenshot/formal-rules.png` | 六张规则卡、返回入口可用 |
| ACT-UI-07 中断/到期/领奖过期 | 245:39 | `2026-10-28_234055/formal-ended/`、`2026-10-29_001730/formal-terminal/` | 蓝色结束记录、明确原因，无再次领取金币入口 |
| ACT-UI-08 网络/空/加载 | 245:40/41/42 | `2026-10-28_233928/formal-service-unavailable/`、`235847/formal-empty/`、`235957/formal-loading/`（后两者前缀亦为2026-10-28_） | 真实503不伪装空数据；空态及加载分别呈现，随后可回正常任务 |
| ACT-UI-09 处理中/待核查 | 245:43/44 | `2026-10-29_000830/formal-claim-processing/takeScreenshot/formal-claim-processing.png`、`formal-claim-unknown.png` | 处理中禁用；未知结果不显示成功/加余额，有原请求核查入口 |
| 明确失败 | 245:45 | `2026-10-29_001824/formal-definite-failure/` | 实际409后显示失败，无误发币；429仍未测 |
| 首页/AI助手/订单/我的底栏 | r1 250:877/977/1050/1139 | `2026-10-29_002422/formal-navigation-retest/takeScreenshot/final-tab-*.png` | 五项顺序、选中态、切换及返回正确，无双底栏；既有业务页面保持现有实现 |
| 窄屏与旋转 | r2 页面结构 | `2026-10-28_223412/formal-narrow/`；`2026-10-29_002656/formal-rotation/takeScreenshot/formal-landscape.png` | 360dp无遮挡。横屏插画占高较大，任务需纵向滚动；可达、无重叠，不声称专门横屏设计 |

确认稿金额、名称、日期是样例，实际截图使用合成验收账户的真实后端数据，不以替换为设计假数据追求像素一致。微小间距、系统字体渲染差别不作像素级一致承诺。

## 固定性能与包体

全部正式性能样本在 **2026-10-28** 完成，沿用[事先协议](measurement-protocol.md)，没有拼接跨日数据；后续测试改动不触及性能输入。证据为 C03/perf-cold.json、perf-warm.json、perf-memory.json、perf-http/measurements.json、perf-http/ledger-verification.json、apk-size-comparison.json。

| 项目 | 完整分母及结果 | 预设门槛/结论 |
|---|---|---|
| 首进本地结构可交互 | 3预热+20样本，nearest-rank P95 534ms | ≤2000ms，通过；不是任务网络加载完成时间 |
| 再次进入 | 3预热+30样本，P95 108ms | ≤500ms，通过 |
| 任务列表接口 | 5预热+50样本，P95 40.4632ms | ≤500ms，通过 |
| 领奖接口 | 5预热+50个不同实例，P95 90.3767ms | ≤500ms，通过；55个含预热用户逐对象余额10/奖励1/流水1/CLAIM1 |
| 20轮切换内存 | 首5轮PSS中位149826KiB，末5轮146185KiB，差-3641KiB；末尾静置141746KiB，所有runtimeCount=1 | 未持续增长，增量未超过10MiB，通过 |
| APK体积 | 原生236204018 → RN293631063字节；+57427045字节（54.77MiB） | 如实记录，无包体通过门槛；无帧率实测结论 |

## 首次失败、修复与代码质量

- F-01 并发旧快照：写事务读取改为当前读后，真实MySQL及20并发HTTP通过；F-02 原键/身份/跨日恢复与 F-03 连续周期：定向失败后修复，真实设备及接口复验通过。
- F-04 运行JAR覆盖、F-05 文案/输入法驱动、F-06 磁盘耗尽和外部清理均保留原记录；最终采用独立运行JAR和短路径隔离源，新APK完整主链路成功。未把原支付超时后的API补偿冒称原生完整链路。
- F-07 查看详情误领取：指定断言复现后修复；最终APK游客/登录详情均只读。F-08 故障代理漏传 Content-Encoding：代理修复后按原请求核对完整JNI薄引用和只读恢复，领取与领奖分别通过，产品未变。
- F-09 历史验收订单缺少券导致既有订单解析拒绝：修复合成夹具的券数及金额关系，终态测试和五Tab前后组合复验通过；首次失败在 C04/navigation-final.log，不删除该记录。
- 后端全量前三次堆耗尽记录保留；改为完整组、单fork、每类回收进程后通过。未删用例，未声称已证明环境根因。设备验收驱动抽象类构造和按类查询互操作模块失败也保留，最终按实际模块注册名验证。
- 按实际引用自审了原生导航、会话绑定、Host生命周期与持久原键、RN状态机/白名单动作、事务锁序与唯一账本、退款协调、SQL、构建与资产。当前未发现新的阻塞产品缺陷；真实429证据缺口仍阻塞验收。测试新增部分均在隔离源编译运行。
- Android lint 0错误、742警告，包含活动背景重复绘制/静态菜单文案及既有项目警告；不宣称零警告。102文件敏感模式扫描0命中；英文注释扫描命中仅.gitignore未修改旧行。扫描不是绝对无秘密保证，私有夹具和凭据仍排除提交。

## 清理与资源

已核对绝对路径、SHA256、用途和占用再删除旧APK。20:43 清理8份，共2233720742字节；本轮再次实际删除91份，共1267254813字节，合计99份/3500975555字节。最新完整结果在 [apk-cleanup-result.json](D:/project/phone-agent/.worktrees/codex/activity-rn/.runtime/acceptance/activity-rn/candidate-04/apk-cleanup-result.json)。第二轮磁盘可用空间：C盘39447994368→40479170560字节；D盘96321970176→96559665152字节，磁盘同时有系统活动，不将变化量当删除量。

保留最新应用及测试APK；两份最新Maestro配套包暂供剩余429 UI验收，结束后清理。四份系统临时目录Maestro包缺少本任务归属证据，保持原位，其中两份为10月23日、两份为10月28日15:11。旧应用副本 `C:/Users/caid0/AppData/Local/Temp/tmp1370540452058387463.apk`（SHA256 `83F7DFE57F13B08B2A7D38312F0D7EEA725D75ACA8877F20CBAE2A00D5C4ACAE`）被占用，未终止归属不明的进程；释放占用后再清理。源码、日志、截图、原失败和原始样本均保留。

专用库为 `fandazi_activity_rn_20261028`、`fandazi_activity_ui_20261028`、`fandazi_activity_upgrade_20261029`。三个任务定义已恢复启用，故障触发器与依赖故障已撤销，故障代理控制为空；用户63最终余额0，对应+10/-10同回执、CLAIM只有一次。01:04核对命令归属后停止本任务后端61028和代理47200，释放8160/8161；恢复density440、自动旋转1/角度0、触笔设置原值null，模拟器保持运行。旧包占用者为共享Maestro MCP进程4176，未终止该进程。详见 C04/resource-release.json；恢复429验收须重新启动服务并核对前置。未操作其他设备或重启共享Docker。

清理后只读复查见 C04/closeout-readback.json：33个选用证据摘要一致；91个删除路径均不存在，9个保留包摘要一致。退出冻结后只回写23/26个原计划步骤状态；三个待办为ACT-04.4/06.4/06.5，原26个步骤正文逐字核对不变。冻结时完整计划和规格另存C04/frozen-plan.md、frozen-spec.md；不重签原验收金标。

最终文档核对 C04/documentation-check.json：完整规格摘要仍一致，26个原步骤正文逐字一致，本次新增失效链接0，双仓差异格式检查通过；候选临时索引仍得到原树3179184410fa22a8ec283b5820413312d21779a0，工作区相对该树无源码差异。105个本地链接中，TODO的10个AG04历史链接在HEAD已经缺失，单列保留，不改其他任务内容；首次链接检查失败也保留。

## 五维结论与待办

| 维度 | 本轮结论 |
|---|---|
| 需求符合性 | 彩色RN活动、五Tab、领取/支付进度/手动领奖/明细已验证；429必需边界尚缺实际证据，整体未完成 |
| 代码质量 | 定向失败与回归、全量适用组、自审及敏感信息检查已完成；保留lint警告和既有跳过 |
| 实际运行 | 对应最新APK的主链路、故障恢复、权限、终态及Figma对照已通过；真实429未运行 |
| 源码可构建性 | 隔离产品构建通过，C04新增测试从匹配归档的隔离源编译执行；当前无构建阻塞 |
| 性能 | 固定环境时间和内存门槛通过；包体增加54.77MiB；iOS及帧率未验收 |

唯一剩余功能验收项是 ACT-04.4 的真实HTTP/UI 429。已准备本机验收草稿，仅用本任务合成账号，对 `127.0.0.1:8160` 的不存在任务顺序发送最多121次请求，遇429立即停止，不创建订单/任务，不并发。相关工具操作被自动审批拒绝，唯一返回理由为 **`blocked by policy`**；已询问明确授权，未执行被拒绝的请求，也未以更换工具绕过。

收到授权后先核对服务、账号及设备前置，再执行429和页面反馈验收、恢复资源、清理剩余自有临时包，最后精确提交。若不执行该项，仍保留待验收状态，不能勾选ACT-04.4/06.4/06.5，也不能以单元限流测试替代。全部必需项通过后才询问本次是否合入master。
