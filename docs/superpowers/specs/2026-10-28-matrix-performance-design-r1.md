# MP：Matrix 移动性能监控与 Web 分析技术方案 r1.1

日期：2026-10-28。文档状态：待用户审阅的设计稿；Matrix 选型和独立 Web 展示方向已获授权，本稿的接口、阈值和实施范围尚未作为运行验收结果。审阅后冻结全文，进度只记实施计划和验收报告。

设备修订依据：用户明确“真机只有一台”，本稿在实施冻结前调整为一台现有真机配合模拟器。真机型号、Android版本、ABI和页大小在MP-00实查，不预先认定现有手机满足arm64要求。不同档次/不同厂商真机对比移至后续扩展，不作为本轮交付前置；本轮结论仅覆盖实际设备与模拟器矩阵，不能外推为全机型通过。每设备样本数和性能门槛不变，无产品运行结果被重判。

关联：[实施计划](../plans/2026-10-28-matrix-performance-implementation-r1.md) · [场景与证据矩阵](../../verification/matrix-performance/acceptance-matrix-r1.md) · [本轮规划核查](../../verification/matrix-performance/planning-review-r1.md) · [项目验收流程](../../verification/acceptance-workflow.md)。

## 1. 决策、边界和基线

用户已接受包体积增加，选择 Matrix，要求覆盖 ANR、卡顿、冷启动、内存泄漏及 Web 可视化。用户 App 中不出现性能浮窗、入口、通知或泄漏弹窗；诊断数据仅在受权限保护的内部 Web 展示。

本次编写文档，不运行构建、设备、真实模型或数据库。不创建性能事件、不启用上传、不部署服务。实施仍由同一主 Agent 顺序完成，按 AV00—AV08 验收，合入 master 须取得该次明确同意。

| 项目 | 本轮读取的事实 |
|---|---|
| Agent master | `4e1b753f4502f7458e47f6b7144bb3be929bf983` |
| Phone/Android/Spring master | `afa44da6826c07b33a06ece4d3797082904aaa23` |
| 文档工作区 | `C:/Users/caid0/.codex/worktrees/matrix-performance-plan/-Demo-master`，从上述 Agent master 建立 `codex/docs-matrix-performance-20261028` |
| Android | AGP 8.10.1、Gradle 8.13、Kotlin 2.1.20、JVM 17、KSP 2.1.20-2.0.1，minSdk 26、compile/targetSdk 35；XML/Fragment；release 暂未开启混淆 |
| 构建资产 | 存在 sherpa-onnx AAR 和固定摘要的本地模型，隔离构建沿用受控导入，不能把未跟踪模型误当遗漏功能或上传 Git |
| 服务端 | Spring Boot 3.4.5、Java17、JPA/Flyway/MySQL；已有 AG07 业务观测，无通用移动性能 Web 前端 |
| 已有性能驱动 | `android-app/benchmark/.../FandaziJourneyBenchmark.kt` 使用 Macrobenchmark 1.3.4；现有冷启动每轮清数据，不能代表全部日常冷启动 |

实施时从各仓届时 master 创建新分支并重记完整 SHA；若基线变化，先做差异影响分析，不从文档分支或旧未提交工作区派生产品分支。Python 意图路由、提示词、Agent 业务与既有性能债务不在本次修改范围；旧失败和未测项不能由新平台改成通过。

## 2. 可验收需求

| 需求 | 结果 | 必需实现步骤 |
|---|---|---|
| R01 ANR | 捕获 Matrix 异常和支持系统上的退出证据，疑似/确认区分、关联去重、补报可见 | MP-01/04/05/09/12 |
| R02 卡顿 | 帧分布、严重卡顿、慢方法轨迹及 Fragment 页面归属，能从问题下钻样本 | MP-01/04/06/09/11/12 |
| R03 冷启动 | 区分口径和启动类型，首屏/业务可用/失败，趋势、分位数、单次阶段时间线 | MP-04/07/09/11/12 |
| R04 内存 | Activity/Fragment/View/ViewModel 滞留和引用链；Native 分配诊断、线程泄漏受控验证 | MP-01/08/09/11/12 |
| R05 可靠交付 | 有界暂存、重试、幂等、服务重启不丢已确认事件、采集降级可见 | MP-02/03/04/12 |
| R06 Web | 内部登录、总览、启动、卡顿/ANR、内存、问题状态、版本和采集健康 | MP-09/10/11 |
| R07 数据和权限 | 独立采集身份/管理员身份、无业务正文、隔离权限、限流、审计和留存 | MP-02/03/08/09/10/12 |
| R08 性能和交付 | SDK 自身开销、跨版本兼容、新APK Maestro、真实端到端及精确隔离构建 | MP-01/12/13/14 |

Native 内存分配轨迹、Java 引用链与 OOM 是不同概念：分配未释放只作为线索，不能将全部未释放块判成泄漏。Fragment 等生命周期泄漏属于必需范围，不能用 Activity 示例替代。Native/线程支持矩阵不通过时标该项受阻；不得偷偷删除模块以宣称 R04 全部完成。

范围外：耗电、SQLiteLint、IOCanary、OpenGL 泄漏、MemGuard 内存越界、完整 Java/Native 崩溃平台、网络请求正文追踪、用户行为录屏、外部飞书/邮件通知、自动修改业务和自动回滚。Matrix 某个平台具备能力，不代表 Android 本方案自动开启。APK Checker 可在构建验证使用，但不是线上页面。

## 3. 架构与部署选择

```mermaid
flowchart LR
  A[Matrix Trace/Resource/Hook] --> B[归一化与本地有界队列]
  X[系统退出与启动补充] --> B
  B --> C[独立性能接收服务]
  C --> D[(性能专库)]
  C --> E[受限诊断附件]
  D --> F[解析 聚类 聚合 告警]
  E --> F
  F --> G[内部 Web]
  H[构建身份和映射文件] --> F
```

采用独立 `performance-server/` Spring 服务，位于 Phone 仓，同一 Java17/Spring3.4.5 技术系；使用独立 MySQL schema `fandazi_performance`、独立账户与连接池。业务服务和 `dianping_intent` 均不增加遥测表。选独立服务是为了隔离上传洪峰、解析失败、管理员身份与业务JWT，不让遥测阻塞下单/聊天。

前端位于 Phone 仓 `performance-web/`，React + TypeScript + Vite + ECharts，Playwright 做浏览器验收。MP-01 用 registry 元数据和一次干净安装确定精确兼容版本，生成 `package-lock.json`、Node/npm 版本清单并固定；禁止浮动 latest 或把候选选择写成已验证。Node要求满足所选 Vite 官方 engines，建议22系受支持补丁；不为前端升级 Android/后端工具链。

第一期单实例部署：Web静态资源由性能服务打包同源提供，生产构建先 `npm ci/build` 后 Maven 显式复制 `dist`；缺产物或旧构建身份时打包失败。开发代理仅转发到本任务性能服务。首期不用 Kafka、Redis、Elasticsearch 或 ClickHouse；用 MySQL 事务、索引和独立解析线程池完成当前容量目标，扩容须实测后设计。

私有部署目录和数据库凭据由 `PERF_DB_URL/PERF_DB_USERNAME/PERF_DB_PASSWORD/PERF_ATTACHMENT_ROOT/PERF_INGEST_SIGNING_KEY` 提供；这些均只保存变量名。服务不能复用业务数据库超级用户。管理员初始化使用私有配置中的密码摘要，不提供默认密码或公开注册。

Android 新增独立 `:performance-monitor` 库，仅提供公开窄接口；Matrix Issue、JSON、网络和数据库不泄露到业务层。使用独立 OkHttp dispatcher、连接池和遥测队列，不套用业务 `OfflineWriteInterceptor`、身份续期和业务写重放机制；不修改它们的语义。初始化按主进程限定，排除堆分析子进程，防止递归自监控。

## 4. Matrix版本与兼容门槛

### 4.1 依赖和插桩

起始候选为官方 Android 2.1.0及其源码tag；实际可交付版本必须在MP-01登记tag/完整commit、制品SHA256、许可证、依赖树和补丁。master不是稳定版本号，任何跟随master的模块必须固定commit并重新验证，不能与2.1.0模块无说明混装。

AGP官方已在8.0移除旧Transform接口。MP-01先在最小真实样本和当前应用验证原插件；不能仅根据旧文认定必失败或必可用。如果不兼容，在仓内 `android-app/build-logic/` 做受控适配：使用AGP公开Instrumentation/Scoped Artifacts接口、保留Matrix runtime方法ID协议，建立入口/正常出口/异常出口、Kotlin协程/内联、重复插桩、mapping一致性测试；不降级项目AGP/Kotlin。适配应独立测试和锁版本，不能把社区fork未经审核替换官方依赖。

插桩范围：首期业务包 `com.fandazi.app`；排除监控库自身、生成的Binding/Room/BuildConfig/R类及已过滤的简单访问器。第三方包只在证据表明需要后按明确清单扩展。所有选择影响诊断覆盖，记录覆盖摘要和遗漏边界；release原有minify=false保持，不通过打开R8改变对照条件。测试另加压缩样本验证mapping链路，不能等同正式混淆APK已验收。

`buildId`由产品源码树、构建配置、依赖锁、插桩配置、mapping摘要和变体产生，APK打包后另登记SHA；不把APK自身SHA塞回APK导致循环身份。构建时生成的method mapping和Native符号属于受保护的构建产物，上传服务端以buildId绑定。

### 4.2 必需矩阵

| 编号 | 输入/环境 | 必须核查 | 不通过时 |
|---|---|---|---|
| C01 | 固定AGP8.10.1/Gradle8.13/Kotlin2.1.20/JDK17/KSP | 原构建与插桩debug/release/benchmark、增量和clean、异常出口、无重复插桩 | 阻止SDK正式集成；先修适配再重新冻结 |
| C02 | Android API26—36，各API启动/前后台/导航冒烟；26/29/30/31/34/35/36重点功能 | 无初始化崩溃；能力表按OS/ABI输出；30起系统退出信息，35起系统启动信息 | 不支持的能力必须显式unsupported；承诺支持项仍阻塞 |
| C03 | 一台现有真机，执行前核实arm64-v8a；x86_64模拟器 | 真机验证Hook/信号/取堆及性能；模拟器验证其支持能力；报告注明单设备代表性边界 | 若现有手机非arm64或不支持必需能力，相关项标受阻并记录事实，不以模拟器冒充 |
| C04 | 当前APK实际所有ABI | 与既有sherpa/onnx、libc++等同时装载；不删除既有ABI | 逐ABI保留失败，不用pickFirst掩盖符号冲突 |
| C05 | API35/36的16KiB环境与4KiB对照 | 整个APK的ELF和ZIP对齐，`getconf PAGE_SIZE`真实为16384、实际运行 | 区分既有ASR库与新增SDK问题；不能因既有问题删依赖或降低门槛 |
| C06 | 重建、后台拉起、非主进程、系统省电、断网、调试器 | 启动类型、无重复hook、补报、debugger不制造ANR告警、无浮窗通知 | 有误报或业务副作用则阻塞 |
| C07 | Chrome/Edge各当前稳定版；1280×800与1920×1080 | 浏览器真实查询、图表、详情、登录权限、键盘操作 | UI自动化缺浏览器只记未运行 |

API27/28/32/33基础冒烟不能从不存在的证据推定；重点矩阵外的深入场景按能力等价说明，不声称全设备证明。所有系统版本和ABI以实际执行清单为准。若16KiB/API36触发既有阻塞，报告明确不能完整交付当前矩阵，需要用户单独修订范围，不能在验收时改规格。

模拟器可串行切换系统镜像，不要求同时运行多台；其证据须保留对应API/ABI。C05允许使用支持16KiB的模拟器，必须实际读取页大小并验证该环境APK；这不证明现有手机或其他arm64设备已通过16KiB。C04的其他ABI以构建、静态检查及实际可用运行环境分别登记，缺少运行环境的部分不伪装为动态验证通过。第二台真机不再是阻塞项，其他必需兼容能力缺失仍按原规则处理。

## 5. Android采集与诊断

### 5.1 生命周期和公共接口

`PerformanceMonitors.initialize(Application, MonitorOptions): PerformanceMonitor`只允许主进程且每进程一次；无网不抛出业务异常。`setScene(scene: SceneId)`只传安全枚举；`markReady(startupId, outcome, source)`只终结对应启动。`recordIssue(DiagnosticIssue)`是采集适配器内部入口，不公开给业务；`shutdownForTest()`仅测试用于验证资源释放。

场景枚举固定 `home/search/store_detail/deal_detail/checkout/orders/voucher/profile/auth/agent/memory/help/unknown`，不上传门店ID、关键词、聊天内容、订单信息、账户、定位。通过NavController目的地与Fragment生命周期更新，事件保留开始场景及检测场景，避免后台线程处理时误归到新页面。

进程、会话、启动均使用独立随机ID。安装标识本地随机生成、重装重置、30天轮换，不读取IMEI/MAC/Android ID；日志和告警不携带业务用户ID。系统trace先提取白名单结构再入队，不原样上传文件路径、intent参数或异常消息正文。

### 5.2 ANR

Matrix TraceCanary作为主采集，SignalAnrTracer能力按固定版本确认；系统历史退出API作补充证据。事件状态分 `suspected/system_confirmed/unknown`，证据来源分 `matrix_trace/matrix_signal/application_exit_info`；单纯主线程长阻塞不能写system_confirmed。

保存主线程及最多8个关联线程、每线程最多64帧、锁关系、阻塞时长、前后台、调试器状态、最近受限方法轨迹和系统原因。超过32KiB事件限制时裁剪并设置 `truncated=true`，不能伪装完整。system_confirmed需系统ANR原因/可靠系统trace；SIGQUIT本身不视为证明。

同一进程/启动中的时间重叠事件关联为一个incident，多证据保留，版本化关联算法不得仅靠堆栈相同吞掉不同发生。历史退出timestamp属于墙钟，需结合已存进程区间和退出元数据；匹配不确定时标未关联，不强行合并。退出游标只能在本地可靠入队后前进，网络确认前不得删除队列。进程未重启时退出补报自然不可见。

ANR时不在主线程同步联网或等待数据库；先依赖轻量现场和异步落盘，遭SIGKILL前未落盘不能保证恢复。平台分别显示 `occurredAt/receivedAt`，失效覆盖明确列出。验收通过真实输入分发超时建立系统证据，不仅Thread.sleep心跳测试。

### 5.3 卡顿与慢方法

Matrix帧统计和方法轨迹为主。每60秒形成一个前台可见窗口，记录总帧、jank帧、各刷新率帧预算和耗时桶；按Fragment业务场景拆分。未绘制静止页面不按0 FPS当卡顿。配置刷新率变化时拆桶；16.67ms不能硬套120Hz。必要时以FrameMetrics/JankStats作交叉验证，不能双计同一窗口。

默认诊断阈值：主线程单次连续阻塞≥700ms作为严重卡顿；方法轨迹用于解释包含子调用的耗时，不把父子inclusive时间相加当总时长。正常帧只上报聚合；方法轨迹按安装/日稳定10%抽样，每安装每天最多20份、同问题每10分钟最多1份，超额只累加计数。测试配置固定100%且记录策略版本，性能基线仍按真实正式配置。

### 5.4 冷启动与业务就绪

同时保留三种命名，不混算：

| 指标 | 起止与用途 |
|---|---|
| `matrix_startup_ms` | 选定Matrix版本真实定义；MP-01读源码与运行trace锁定起止点，来源和口径版本随事件保存 |
| `system_ttid_ms` | API35+ ApplicationStartInfo可取得的启动时间点；缺失时null。验收以Macrobenchmark/Perfetto系统时间核对 |
| `app_ready_ms` | 本次用户启动入口时间到首个目标页面必要内容提交且下一次有效绘制完成；旧API只能从应用内最早可测点开始，`measurementSource=app_observed`，不称系统TTFD |

支持且口径可对齐时调用`reportFullyDrawn()`并记录系统TTFD；不能将onResume视为首页数据已可用。旧API提供应用口径首帧与就绪，Web与系统值分组。

`StartupTracker`必须为每次可观察启动产生摘要，不只接收Matrix超阈值Issue。若锁定版本仅回调慢启动，增加受控统计桥接或独立边界计时；普通启动缺少Matrix值就保留null，并显示该字段覆盖率，不能拿慢启动子集冒充全量P95。系统起点不可取得时明确应用观测起点；不同起点不相减、不合并分位数。

首页按实际 `CatalogViewModel.state`、`CatalogState`、`HomeFragment` 的列表提交回调和绘制节点接线：只有当前请求代次、loading=false、error=null、真实结果（含成功空列表）提交后才ready；缓存可用记 `source=cache`，后续刷新独立记refresh，不能重发startup。登录页作为合法启动落点独立统计，不等待用户登录；不把等待用户输入计入启动。

启动标签包含进程冷/温/热/后台预启动/未知、安装首次、升级首次、登录态枚举、缓存状态、前后台、配置恢复；进程第一次Activity与应用从后台预启动再展示不得混成普通冷启动。使用单调时钟算时长，墙钟仅供查询；系统与本地时钟源先校准，不能直接混减。

页面就绪超时30秒记`timeout`，加载失败记`failed`，离开目标页记`abandoned`，进程退出未结束记`interrupted`，缺证据记`unknown`；时长null不得填0。成功分位数必须同时展示这些分母与占比。一个startupId至多一条终态，失败后的用户重试单独记录页面加载，不重写原启动成功率。

### 5.5 Java与页面对象泄漏

Matrix ResourceCanary负责Activity监测；新增 `LifecycleRetainedWatcher` 以弱引用覆盖Fragment销毁、View的onDestroyView、ViewModel真实onCleared。处于返回栈的Fragment/ViewModel不能提前判泄漏，旋转时仍合法持有的ViewModel不得误报。监控器自身不得强持有被监控对象。

对象生命周期结束至少等待5秒并经历至少两次可观测GC观察窗口才标`retained_suspected`；正式前台不为了检测频繁强制GC。确认需取得堆中的对象身份和GC Root引用路径，状态为`leak_confirmed`；取堆失败、对象已回收、分析超时分别记录，不升级为确认。

沿用Matrix取堆/裁剪能力，扩展类型分析必要时采用隔离的Shark分析器，确切依赖由MP-01锁定。分析在独立受限进程执行；必须验证Android与Matrix/解析器的格式兼容，不能认为Activity解析器自动理解所有类型。远端仅收类名、字段名和引用边结构及摘要；禁止上传实例字段值、字符串内容、完整HPROF。测试合成HPROF可作为私有证据，不进入Git。

正式深度取堆条件：采样命中、应用不在交互关键路径、空闲磁盘≥512MiB且≥2倍预计堆大小、非低内存警告；每天最多1次，同时最多1份，文件上限256MiB，解析进程上限180秒，任务结束或最长24小时删除。低资源不取堆并上报原因，不能把无诊断结果当无泄漏。MP-08仍必须用可控合成泄漏取得真实引用链。

### 5.6 Native与线程

Matrix Memory Hook / Pthread Hook按指定目标库白名单启用，先在arm64真实设备与既有sherpa库共存验证。保留分配/释放统计和调用栈；持续存活或差额记 `native_retained_suspected`，只有有生命周期依据的测试或分析证据才标确认。线程区分运行中的合法线程和结束后未回收的资源，不能仅凭线程总数增加判泄漏。

正式深度Native采样默认1%，测试100%；选定版本若无法安全动态采样，只能在构建变体区分并如实记录，禁止虚构开关。不得启用线程栈减半等改变业务运行条件的优化，不能对监控库/解析器自身递归hook。支持失败不会阻断业务，但上报unsupported并使相应交付验收受阻。

## 6. 事件协议、传输与身份

唯一权威契约放Phone `contracts/performance-v1.schema.json`（Draft7，与已有校验库一致），JSON字段为英文标识，`description`均中文；生成Android/Java/TypeScript模型或用契约测试锁住一致性。

必需头：`schemaVersion=1, eventId(UUID), projectId, buildId, installationId, processSessionId, eventType, occurredAt, processElapsedMs, sceneId, measurementSource, definitionVersion, samplingPolicyId, sampleProbability, payload`；`receivedAt`由服务端产生，projectId由凭证约束不能信任payload。eventType为 `anr/jank_window/slow_trace/startup/retained/leak_analysis/native_memory/thread_leak/collector_health`。字段白名单、非负有界时长、有限字符串和有限数组；非法数字/未知版本/额外敏感字段明确拒绝，错误回执不回显正文。

| 接口 | 语义 |
|---|---|
| POST `/perf-ingest/v1/installations` | 随机安装身份注册，按项目/来源限流，返回仅能写遥测的24小时签名凭证；包名/签名摘要是声明而非可信证明 |
| POST `/perf-ingest/v1/events:batch` | 最多50条、解压后1MiB，每事件32KiB；gzip解压和JSON深度有界；逐事件回执 |
| GET `/perf-ingest/v1/config` | 版本化、有效期24小时、签名校验的采样/关闭配置；不接受脚本和任意URL |
| GET `/perf-admin/v1/overview`、`/startups`、`/issues`、`/issues/{id}`、`/events/{id}`、`/collector-health` | 只读查询，项目权限与环境过滤强制；默认最近24小时，最长31天 |
| PATCH `/perf-admin/v1/issues/{id}` | 更新处理状态，乐观版本号防止覆盖；审计操作者和前后状态 |
| POST `/perf-admin/v1/builds`、`/builds/{id}/artifacts` | 仅维护角色登记构建/mapping/符号，校验摘要；冲突拒绝覆盖 |
| GET `/perf-admin/v1/artifacts/{id}` | 服务端查权限后下载安全诊断附件；无公开文件URL，不接客户端文件路径 |

批次HTTP200只表示有逐项结果：`accepted/duplicate/rejected/retryable`。事务提交后才返回accepted；同(project,eventId)同摘要返回duplicate，不同摘要返回409类永久冲突。数据库不可用返回503/retryable而非假成功。连接断开重试原eventId，不新建事件。客户端只移除accepted/duplicate和已登记原因的永久拒绝，不能整批误删部分失败。

手机身份与管理身份完全分离：游客也可上报，凭证只写当前安装的事件，不能查询、注册管理员或上传构建映射。随机安装注册无法防伪造数据，服务端将客户端数据视为不可信；登记构建白名单、IP/安装限流与内部接入网关控制滥用，不把它用于业务授权。验收内部项目只接预登记测试安装；生产公开注册需部署前再次安全核查。

Web使用独立管理员会话，HttpOnly/Secure/SameSite Cookie、CSRF、短会话和退出失效；viewer可读，maintainer可更新issue和构建，角色均按project绑定。普通业务JWT、采集凭证对管理接口均拒绝。仅允许同源，页面不把凭证保存localStorage，不关闭全局CSRF来迁就上传接口。远程配置采用非对称签名，客户端只内置公钥，私钥只在服务端私有配置；拒绝过期、回滚版本和不匹配项目配置，签名算法与轮换协议在MP-02契约中锁定。

本地队列：内存256条，独立SQLite/Room文件（不复用业务缓存），落盘10,000条或20MiB先到为止，7天TTL；按单事务写入。优先保留ANR/泄漏摘要，普通窗口可合并/淘汰，丢弃有分类计数和采集健康事件；不能无声丢弃。采集线程不得阻塞主线程等待IO；极端杀进程未落盘的尾部损失明确记录能力边界。

上传：前台每15秒或累计50条触发；网络超时连接5秒/整体10秒；429尊重Retry-After，5xx指数退避15秒至6小时加抖动；401仅刷新采集身份一次且不触发业务登出。后台使用系统约束任务调度，不能承诺精确时延；无权限/无网络不启前台服务通知。业务API不可达不阻止独立可达的遥测上传。

持久数据从系统备份排除，不恢复旧安装身份或旧队列；设备重启后单调时间不能跨boot相减。遥测关闭仅停止采集/发送并按保留规则清理，不关闭原业务网络；已有磁盘积压的处置由明确`pause/drop`配置决定并计数。

## 7. 服务端存储、分析与留存

Flyway管理专库：`perf_installations`、`perf_builds`、`perf_events`、`perf_incidents`、`perf_issue_samples`、`perf_rollup_minutes`、`perf_artifacts`、`perf_jobs`、`perf_admins`、`perf_sessions`、`perf_audit`、`perf_alerts`。项目ID为所有唯一键和访问路径的组成部分；独立DB账号没有业务库权限。

`perf_events`含(project,eventId)唯一键与(project,build,eventType,occurredAt)索引；原始安全payload和接收时间保留。聚合worker使用任务租约、事务和输入游标，重启幂等；不对已过期数据再次计入。事件落库后即进入查询，解析状态queued/processing/parsed/failed/unsupported，图表不把未解析事件当不存在。

堆栈按buildId找到mapping解析，mapping缺失显示unresolved；禁止用新版本mapping解析旧事件。Issue指纹=项目+事件族+已规范化责任栈+场景+指纹算法版本，构建版本单列以便对比；重复事件去重与相似问题聚类分开。新增映射后的重解析有版本与审计，不改变发生总数。

统计：启动分位数按同definitionVersion/measurementSource/启动标签的原始样本排序，最近秩法`ceil(p*n)`，不平均P95；7天窗口用精确样本，超过200,000条的任意查询返回需缩小范围，不悄悄截取。正常启动摘要100%采集；详细trace按采样，界面显示sampled与概率；不能用诊断样本估总体发生率。启动成功分位数同时展示总启动数和失败/未完成数；jank率=同口径jankFrames/totalFrames。ANR次数与受影响安装数分列，未完成活跃安装分母时不命名用户ANR率。

原始事件留30天、聚合90天、安全诊断附件7天、审计90天、构建mapping至少覆盖其事件留存并额外7天。诊断附件私有根总上限10GiB，单个2MiB，仅由服务端对已接收的白名单结构化事件生成；本期手机无二进制附件上传接口，禁止任意zip/HPROF上传，超过32KiB的手机报告按事件裁剪规则处理。写入使用临时文件+校验+原子改名，读路径由服务器ID解析；截断、越权、路径穿越、压缩炸弹拒绝。达到限额保留摘要并显示附件缺失原因。管理员删除/到期清理有审计，不删除仍被有效事件引用的mapping。

构建产物与诊断附件分区：仅maintainer可通过builds/artifacts上传固定格式的文本mapping（单个≤50MiB）或逐个Native ELF符号文件（单个≤256MiB、每build≤512MiB），总配额20GiB。先校验长度/摘要/格式/build绑定，再在受限worker中解析；不执行上传内容，不接受压缩包。配额不足明确拒绝，不能覆盖旧版本；现有包的实际符号大小在MP-01登记，若超过拟定上限先修订设计再冻结，不能临时绕过限制。

接收线程池/连接池有界，解析worker1个、队列100项、单作业60秒，超时可重试最多3次后failed；高峰不让解析占满接收资源。每项本机时间与磁盘读数只作为该服务证据，不代表业务性能。

## 8. Web页面与告警

| 页面/路由 | 内容与交互 | 空缺和权限状态 |
|---|---|---|
| `/performance/login` | 管理员登录/退出 | 失败不泄露账号存在性，超时返回登录 |
| `/performance/overview` | 首屏/业务可用P50/P95/P99、启动失败、jank、ANR和泄漏摘要；版本对比和趋势 | 无数据/样本不足/采集关闭/迟到数据分开，无数据不画0 |
| `/performance/startups` | 顶部直接展示所选版本最近一次冷启动的首帧/业务可用时长与发生时间、P50/P95/P99；类型/版本/机型/OS/缓存筛选、分布、阶段时间线、失败样本 | 不同口径不可直接叠加；null阶段显示未采集，最近单次值与整体分位数清楚分开 |
| `/performance/issues` | ANR/卡顿问题排名、首次/最近版本、影响安装数、处理状态 | suspected/system_confirmed明确标签 |
| `/performance/issues/:id` | 代表样本、线程/锁、方法调用树、发生前后页面、版本分布 | 解析中/缺mapping/裁剪/附件失败显式显示 |
| `/performance/memory` | 对象类型、引用链、Native分配线索、线程、资源趋势 | 滞留和确认泄漏区分，Java/Native不混单位 |
| `/performance/builds`与`/performance/health` | 构建身份、mapping、采样/能力矩阵、上传延迟、丢弃、拒绝、解析失败 | viewer只读，维护角色操作二次确认并审计 |

UI基于独立Figma页面确认后实现，至少覆盖7类页面和加载/无数据/失败/无权限/诊断不完整状态；不改用户App业务Figma。表格可键盘操作，图表配数值表，时间默认Asia/Shanghai但明确时区；后端统一UTC。详情里的堆栈按文本转义，URL不自动作为可执行链接。所有展示来自真实性能服务；合成数据仅用于标记的测试环境。

内置告警写性能平台，不发送外部消息：AL01同口径启动P95相对选定基线版本恶化≥20%且≥100ms、每组≥100样本、连续3个5分钟窗口；AL02 jank率≥5%且≥1000帧、连续3窗口；AL03同问题确认ANR在10分钟≥3次；AL04确认泄漏在24小时≥3安装；AL05已登记在线测试/活跃采集群上传连续5分钟无数据或丢弃>0。未知活跃状态不能判全网断流。冷却30分钟，acknowledged不等于resolved；条件恢复连续3窗口后resolved，重现可reopen。指标阈值是本方案拟定初值，不引用大厂数字冒充本项目基线。

## 9. 性能预算与实验设计

以下是待本稿确认后冻结的交付门槛，不是实测结论。MP-13分别测B0原始无SDK、B1含SDK/插桩但采集关闭、B2正式配置开启，保留所有样本；B1不代表没有插桩调用开销。不得删慢样本、替换失败轮次或比较不同编译模式。

| 项目 | 固定条件和样本 | 通过条件 |
|---|---|---|
| 首屏与就绪开销 | 1台固定arm64真机，每B组：日常冷启动30次、清数据首次启动10次、温启动10次；CompilationMode.None与Partial各一组，共300次；同服务/100条合成目录/图片与缓存矩阵 | B2相对B0同条件P95增量≤max(50ms,基线5%)；B1用于解释静态接入成本，不替代B2 |
| 平稳资源 | 各设备固定10分钟场景×3轮，包含首页滑动/20次Tab切换/5次已有历史只读打开；采集/上传开启，排除故障注入但不排普通GC | 稳态PSS中位增量≤20MiB；进程CPU归一为总设备容量后平均增量≤2个百分点；jank率增加≤1个百分点；无新增崩溃/ANR |
| 诊断开销 | Java泄漏取堆与Native诊断分别5轮，固定同一合成泄漏 | 无监控引起的ANR/崩溃；取堆/解析资源峰值完整报告并满足第5节时间/磁盘上限；不能用平稳预算掩盖峰值 |
| 上报时延 | 网络可达且前台运行，100条受控异常摘要，单事件计时 | 发生到服务持久化P95≤30秒，事件到Web查询可见P95≤60秒；后台/杀进程单列，不套前台承诺 |
| 离线恢复 | 断网1000条安全事件后恢复网络，进程存活且前台 | 5分钟内全部持久化或返回明确永久拒绝；正常有效样本不得丢；重复发不重复计数 |
| 服务容量 | 专用4vCPU/8GiB服务环境+独立MySQL；100事件/秒×10分钟，批次50、事件中位2KiB；同步10个查询并发 | 有效事件落库唯一数60000；非注入请求5xx/丢失=0；接收P95≤500ms、1小时图表查询P95≤2秒；实际机器不足标受阻 |
| Web交互 | 上述固定数据与冻结浏览器，10次过滤/详情旅程 | 无无限渲染/错误数据，核心查询结果展示P95≤3秒；无权限不显示旧缓存 |
| 包体积 | B0/B1/B2同变体、ABI、压缩与资产 | 报告DEX/so/总包增量，无固定包体积阻塞线；新增非必要库/敏感资源仍阻塞 |

启动测量块按预先固定顺序交错B0/B1/B2；设备温度/电量/屏幕刷新率/网络/后端数据与CPU编译条件记录。受系统限流或热状态不满足时在轮次开始前停，已执行失败保留；不采后剔除。模拟器性能仅参考，不能替代真机。

## 10. 交付、回滚与未通过处置

计划MP-00—MP-14为唯一执行顺序。每步都有验收动作/通过条件/证据，详见矩阵；真实系统信号、真实取堆、真实HTTP/MySQL和Web必须亲跑。执行前登记设备/端口/服务占用，默认建议性能API18130、管理Web同源、MySQL13340，实际空闲与归属核对后才能使用，不终止其他任务。

本任务独占测试设备；故障注入只出现在`src/performanceTest/`变体或外部instrumentation，正式release/benchmark不能包含故障入口。设备上最新APK与冻结源码一致；Maestro覆盖既有首页/搜索/登录/聊天已有历史/订单只读等受影响旅程，逐屏对照已确认Figma，确认无性能浮窗/通知/权限打扰。所有数据由真实业务服务提供，不用硬编码UI数据。

普通遥测验证不依赖模型；应用级组合仍需1次真实生产模型配置的只读问答及真实工具/业务回读，记录实际发送数、超时与输出，不新增交易。接口不可用则该项受阻，不用模拟模型顶替；已有未受影响完整模型质量证据可按项目流程限定复用。

发布默认采集关闭，部署/开启灰度另列操作并取得对应授权；交付验收用明确配置开启。保留本地硬关闭开关、远程签名关闭配置和服务端接收熔断；SDK初始化失败只降级监控。数据库迁移只增性能schema，回滚应用可保留数据，不能自动DROP。远程开关不能控制支付/工具或业务行为。

每Task稳定候选做不改开发工作区的精确快照构建；输入未变的证据按来源/摘要/环境记录复用。最终全量Android/JVM、原业务Spring、性能服务、Web，真实Maestro/浏览器、接口与数据回读、性能矩阵、权限及唯一执行都闭合才完成。失败先退出冻结再修复并复验受影响前后组合。规格全文含状态行摘要保持不变。

新APK验证通过后，按项目规则清理同用途已替代和临时包，核绝对路径、版本/SHA和占用，记录数量/字节/磁盘前后及保留原因；B0/B1对照包在MP-13完成前属于在用，完成后保留报告与SHA并清理。无需再次询问例行APK清理；不删源码、配置、截图与报告。

## 11. 来源与证据边界

- [Matrix官方模块与集成说明](https://github.com/Tencent/matrix/blob/master/README.md)：模块能力与平台区别。
- [Matrix发布记录](https://github.com/Tencent/matrix/releases)：候选2.1.0来源，不证明适配AGP8.10.1。
- [TraceCanary原理](https://github.com/Tencent/matrix/wiki/Matrix-Android-TraceCanary)：历史插桩/轨迹设计，不沿用历史开销结论。
- [Matrix数据格式](https://github.com/Tencent/matrix/wiki/Matrix-Android--data-format)：method_mapping和资源诊断，具体版本以锁定源码为准。
- [ActivityRefWatcher源码](https://github.com/Tencent/matrix/blob/master/matrix/matrix-android/matrix-resource-canary/matrix-resource-canary-android/src/main/java/com/tencent/matrix/resource/watcher/ActivityRefWatcher.java)：默认Activity生命周期边界。
- [AGP API变化](https://developer.android.com/build/releases/gradle-plugin-api-updates)：Transform移除与公开API迁移。
- [16KiB支持](https://developer.android.com/guide/practices/page-sizes)：检查整个Native依赖链及实际设备页面大小。
- [ApplicationStartInfo](https://developer.android.com/reference/android/app/ApplicationStartInfo)、[启动指标](https://developer.android.com/topic/performance/issues/launch-time)、[ApplicationExitInfo](https://developer.android.com/reference/android/app/ApplicationExitInfo)：系统补充能力与缺失边界。
- [Vite运行要求](https://vite.dev/guide/)：所选版本的Node约束需锁定。

本稿不声称Matrix原插件、Native Hook、16KiB、Fragment泄漏或Web容量已通过；上游源码路径探索中的404不作为兼容结论。详细门槛与用例是拟定验收输入，真实结果必须在单独报告中产生。
