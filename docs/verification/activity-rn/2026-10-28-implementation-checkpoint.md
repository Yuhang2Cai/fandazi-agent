# 活动 RN 实施检查点

> 最终更新：用户授权的121次本机限流验收通过，业务记录无变化。Phone精确提交bd3498c911d936fe067fc02d422bec1a969496ea，树与隔离候选一致，工作区干净；源码、实际运行及性能通过结论见[最终报告](2026-10-29-final-acceptance.md)。本任务服务已停止，累计清理101份APK约3.51GB，剩余占用/归属不明项明确记录。master未合并，等待本次明确决定。

> 2026-10-29最新状态：产品树3179184410fa22a8ec283b5820413312d21779a0，主流程、故障恢复、五Tab/Figma、适用隔离构建和性能已有证据。真实429待明确授权/未运行，整体未完成、未提交、未合master；详见[candidate-04报告](2026-10-29-candidate-04-review.md)。计划已退出冻结回写23/26步骤，原验收标准不变。自有后端/代理已停止，设备设置恢复；恢复验收须先重查前置。下文为此前开发时点记录。

本文件记录开发自测，不代替冻结后的按步骤验收报告。用户已确认 r2 UI，产品实现继续；尚未完成后端、完整页面、性能和隔离构建，不标整体通过。

## 版本与范围

- Agent HEAD：31352df2e76a91d312ecafdec8f61b8fb4b78bc8；本轮仅更新确认、计划和证据文档。
- Phone master/开发起点：afa44da6826c07b33a06ece4d3797082904aaa23。
- Phone 隔离目录：`D:/project/phone-agent/.worktrees/codex/activity-rn`，分支 `codex/feat-activity-rn`，原目录未提交文件未复制。
- 当前增量：RN 包和 Figma 静态资产、Android 五根导航/宿主/网络身份护栏、定向测试和构建适配。RN 首屏仍是兼容性挂载页面，不能当作最终活动页交付。
- 共享依赖：已有会话仓库、ApiClient、NavController、ASR 受控资产；无模型/意图路由改动。后端任务与金币仍待实施。

## 本轮已运行的开发证据

相对路径以下均相对 Phone 工作树；运行时日志位于忽略目录，仅在正式报告保存安全摘要。

| 项目 | 命令/结果 | 证据与边界 |
|---|---|---|
| 原生基线 | `:app:testDebugUnitTest --tests com.fandazi.app.core.navigation.TopLevelNavigationStateTest --tests com.fandazi.app.core.navigation.SessionRouteCoordinatorTest`，退出0，16项通过 | `.runtime/activity-rn/baseline/TEST-*.xml`；基线源码，非当前 RN 候选 |
| 基线包 | `:app:assembleBenchmark -PbenchmarkApiBaseUrl=http://10.0.2.2:8160/api/`，退出0 | `.runtime/activity-rn/baseline-build.log`；APK SHA256 4273be668fd121f522c7346d5f0b46d755864f116312ef277632b7c97df91bae |
| 设备 | 用户允许 USB 调试后 `adb devices -l` 为 device；基线安装 Success；Maestro 启动、底栏存在、打开我的通过 | emulator-5580，1080×2340/density440；`.runtime/activity-rn/baseline/profile.png`；仅环境/原生冒烟 |
| 请求白名单红测 | ActivityRequestPolicyTest，4项指定断言失败，退出1 | `.runtime/activity-rn/host-policy-red.log`、`host-policy-red.xml` |
| 会话绑定红测 | SessionBoundApiClientTest，2项指定断言失败；同时白名单4项通过，退出1 | `.runtime/activity-rn/credential-red.log`、`credential-red.xml`；首次 XML 复制命令路径错误已更正，不影响测试原始结果 |
| 护栏绿测 | 白名单4项与绑定凭据2项，退出0 | `.runtime/activity-rn/host-green.log`；真实 MockWebServer 核查旧会话写请求未发包、绑定凭据不会被全局账号替换 |
| 五 Tab 红测 | fiveTabsFollowApprovedOrder，1项数量断言失败，退出1 | `.runtime/activity-rn/nav-five-red.log`、`nav-five-red.xml`；修复后待 RN 工具链完成再跑 |
| TypeScript | `npm run typecheck`，退出0 | 最小挂载入口版本；后续页面修改后须重跑 |
| RN 请求层红绿测 | `npm test -- --silent`，首次3项指定断言失败，修复后3项通过；再次类型检查退出0 | `.runtime/activity-rn/client-red.log`、`client-green.log`、`types-host.log`；覆盖换号迟到回包、重复写合并、超时不重发 |
| RN 构建前置失败 | `:app:tasks` 因 foojay 插件解析失败，退出1 | `.runtime/activity-rn/rn-configure.log`；用户级 Gradle 代理7890与当前环境7897不一致 |
| 最小环境修复 | 仅当前命令显式设置 HTTP/HTTPS 代理7897；官方插件下载和编译成功，继续 NDK 安装 | `.runtime/activity-rn/rn-configure-proxy.log`；未改全局代理、未删除插件/安全校验，构建结果尚待核对 |
| NDK 下载诊断 | SDK 下载线程阻塞，临时包0字节；官方地址范围探针206成功。原下载客户端终止，所属 Gradle daemon 随取消正常退出 | `gradle-download-threads.txt`、`ndk-curl.log`；分段下载保留中断日志并接续，以官方仓库 SHA1 3bb7efc850cd0af7707854b7e0d5c3b6a7153703 校验后才能安装 |
| 数据库预检 | 现有 mysql-server 内只读查询返回 MySQL 8.0.44、REPEATABLE-READ | 本轮真实数据库/并发验证仍待建立独立活动合成库；未修改既有业务库 |
| NDK 复验 | 官方包781495902字节，SHA1通过，安装展开2361049983字节，Gradle已识别该版本 | `ndk-install.json`、`ndk-install.log`；清理3个已不用下载文件共795959902字节，清单 `ndk-download-cleanup.json`，此项不是 APK 清理 |
| 原生依赖前置 | RN/Hermes debug/release四个AAR按官方.module元数据校验SHA256及SHA1后进入Gradle缓存 | `native-artifacts.json`、`native-download-resume.log`；保留原代理TLS/超时失败日志。源码没有增加私有仓库、忽略校验或降级替代库 |
| 后端规则准备 | 兼容性下载期间先运行纯规则断言：`mvn -Dtest=ActivityRulesTest test`，首次6项断言失败，修复后6项通过 | `rules-red.log`、`rules-red.xml`、`rules-green.log`；仅无IO规则计算，持久化和真实后端验收仍未开始 |
| JS Bundle | `npm run bundle:android -- --max-workers 2`，退出0，JS和插画资源输出成功 | `bundle-smoke.log`；尚不代表Hermes APK实际运行通过 |

## 当前保留与待验收

基线 APK 用于同条件包体/启动比较，暂保留 `.runtime/activity-rn/baseline/native-benchmark.apk`；它不是 RN 交付包。当前尚无验证通过的 RN APK，不能据此删除最近可用基线。新候选验证通过后按既有清理规则复查重复包及临时包并记录数量、字节和磁盘空间。

ACT-00.3 环境协议已先固定，兼容性前置仍进行中；ACT-02 各步骤未勾选。接下来依次验证内置 Bundle 实际挂载、导航/会话/生命周期，再进入任务及金币后端和 RN 完整 UI。完整规格不变，进度只写计划与报告。

## 19:04 后续开发检查点（未冻结）

- 原生定向绿测：13项导航、4项会话绑定网络、4项宿主白名单，共21项通过，退出0；证据 `rn-host-green.log` 及对应 JUnit XML。新增的结构化错误回读先出现指定失败，再修复；普通 ApiClient 错误行为保持原样。
- RN benchmark 构建退出0，用时10分51秒，114项任务；证据 `rn-apk-smoke-bounded.log`。为控制本机内存，Gradle并发2、CMake编译/链接池1、Metro并发2；先前未限额构建中止保留 `rn-apk-smoke-first.log`，不记为构建成功。
- 新 APK SHA256：`d1af7caa03f2a58234504886cedc7551973a1e1f42f361a738bc03a126165bd6`。ADB安装返回Success，Maestro启动并点击activityFragment、断言“金币游乐园”成功；截图 `rn-host-smoke.png` 实际查看，日志 `rn-host-logcat.log` 包含 Running FandaziActivity，未见RN启动异常。宿主握手后进入加载文案，仍是兼容性页面，不能当成任务/金币联调成功。
- 五项图标使用确认稿SVG转换后的VectorDrawable，截图确认底栏顺序和选中态，无RN重复底栏。最终布局、返回键、生命周期及全部页面仍待后续验证。
- 本任务创建独立数据库 `fandazi_activity_rn_20261028`，真实迁移和事务测试开始；账号凭据只在进程环境及Git忽略目录使用。其他业务库和Docker任务保持不变。
- 基线APK继续用于性能/体积比较；当前唯一RN候选输出直接覆盖构建目标，尚无已被下一份通过包替代的RN包。最终任务结束仍须执行APK复查清理，不能以此检查点代替。

## 20:06 后续开发检查点（未冻结，产品验收尚未闭合）

- 真实 MySQL 32项迁移成功；领奖并发首次出现 RR 旧快照导致回执不可见，保留 `ledger-first-failure.log/xml`，写事务回执改为当前读后复验通过。`refund-green.log` 共23项通过（活动规则6、活动真实账本9、既有退款8），退出0；包括20并发唯一奖励、不同任务并行、事务回滚、申请冻结/拒绝恢复、终态只冲正一次和冗余订单保留奖励。
- HTTP 输入/限流4项定向测试先建立指定断言失败，修复后 `http-boundary-green.log` 通过。真实 HTTP 全边界、退款申请与领奖竞争、最终全量仍待运行，不能以这些单元测试代替。
- 创建独立 UI 库 `fandazi_activity_ui_20261028`，与账本测试夹具隔离。第一次在账本库启动时被既有种子数据完整性校验阻止，保留 `backend-first-start-failure.log`；换独立 UI 库后迁移/种子完成。当前自有服务8160、PID53044，未改其他任务服务。
- RN 按 r2 实现首页、连续详情、账户明细、规则、结束记录、加载/网络/空态及领奖反馈；所有任务和余额来自后端。类型检查通过，状态/请求6项测试通过，保留请求字段契约首次失败与修复记录 `session-contract-red.log`、`session-contract-green.log`。
- 完整 UI 首次 APK 构建退出0，日志 `rn-ui-first-build.log`，SHA256 `83f7dfe57f13b08b2a7d38312f0d7eea725d75aca8877f20cbae2a00d5c4acae`。安装成功，Maestro 游客活动页/登录入口通过，实际查看 `ui-guest-first.png`。这是开发冒烟，尚未逐屏完成验收；之后点击区/底栏颜色修改使对应视觉证据待更新。
- 登录驱动首次把未注入变量作为文本；第二次被模拟器首次触笔输入引导遮挡。保留私有驱动日志与截图，凭据不进入报告/提交；关闭本任务设备触笔引导后复验中。这两次是驱动/设备前置失败，不计产品通过或有效业务红测。
- 尚待：完整原生下单支付领奖链路、未知请求持久引用与进程重建、历史周期投影、全部 UI/Figma 对照、固定性能、精确源码隔离构建及最终清理。计划产品步骤继续未勾选，完整规格不变。

## 20:47 后续开发检查点（仍未冻结）

- 新增未知写薄引用，原生在发包前同步写入 `noBackupFilesDir` 原子文件；只含认证身份摘要、动作、公开目标、版本与原键。新身份隔离、进程重建、磁盘失败及其他任务不能覆盖未知请求均有定向测试。`native-pending-red-assertion.log` 的3项指定失败与 `native-pending-green.log` 的7项通过保留；先前SDK环境变量遗漏、PowerShell参数拆分失败不算有效红测。
- RN未知写跨任务覆盖/重建2项先失败后通过；跨天误认新实例另建立指定失败并修复。最新 `pending-final-green.log` 为9项通过，`pending-final-types.log` 类型检查通过。只读核查在既有 tasks 接口增加可选 requestId，按本人原键关联原实例；不增加业务写入口。
- 当前周期连续任务结束后不再显示新领取入口，保留近7天结束记录及当前连续周期原实例。真实MySQL新增2项先失败后通过；`recovery-green.log` 共29项通过，包括既有退款回归。完整HTTP权限/故障/真实退款竞争仍未闭合。
- `recovery-apk-build.log` 完整Android449项单元测试无失败、benchmark构建成功；APK SHA256 `f0754008a403365c7c0bc032a49edb63340e9fd5f2afbcad52b4a0b1a3b6d49c`。已安装；截图确认彩色到账页与底栏，待最终逐屏核验。之后增加了仅benchmark输出的本地交互测量钩子，该新增源码尚待重建，不能沿用旧APK做性能验收。
- 后端第一次重新打包覆盖正在运行的目标JAR，打包因占用失败且旧服务随后出现类读取错误，保留 `backend-recovery-package.log`、`backend-live-jar-failure.err.log`。核对并停止自有PID53044，重新打包成功，复制到独立运行JAR后以PID47136启动8160。后续打包不再操作运行副本。
- UI合成账号经Maestro真实领取、原生购买创建订单 `a7512059-e810-4180-8007-9b99d9dfd336`；首次模拟支付受上述服务故障影响超时，数据库确认仍待支付且无金币。更新包重建后旧支付页已离开，使用同一原订单真实模拟支付接口完成恢复（保存原键和PAID回执），没有创建替代订单。此组合不能计作完整原生支付链路通过，正式验收另跑完整流程。
- 新APK回读READY、领奖前余额0、手动领奖显示“金币已到账！”与10金币，Maestro实际点击明细。首次明细标题断言漏了返回前缀，保留 `claim-ledger-disk-retest.log`，实际层级为“返回，金币明细”、余额10、任务奖励+10，驱动只读复验中，不重复领奖。
- C盘被Maestro提取的大APK副本耗尽，截图命令失败保留 `claim-ledger-smoke.log`。核对绝对路径、SHA256、最新保留包和文件占用后，删除8份重复APK共2233720742字节；清单 `apk-cleanup-2043.json`。一份被MCP占用的旧副本和一份截断副本暂保留待后续核验；基线包继续用于比较。已释放自有构建进程24840与其子Kotlin进程4588，未停止其他任务进程。
- 完整规格SHA256仍为 `dd791e9839b95ec818e46158c0b96e8c0b331ee6952336e62be95a06394db598`。全部产品步骤仍未最终勾选；性能、精确隔离构建、真实边界组合与完整UI验收不能由上述冒烟替代。
