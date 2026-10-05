# Task15.10 九项组合按步骤验收与性能判定

2026-10-05，同一主Agent开发、自测、冻结、亲验；手机前置`7fa7478c41472c863b4faf9ddcdaae5f5723bc10`，本仓前置`70d81ad4c9b96df85a7c3c688bcdfeb01578f72d`，六项精确拟提交树`fc30129e7c19e9b164ed9d7a374780493622faed`。全部适用组合和源码验收通过，正式性能受阻，Task15整体保持未完成。报告先登记，退出冻结后才回写原计划。

| 步骤 | 结果 | 实际动作及输出 |
|---|---|---|
| 15.10-S01 | 通过 | O1–O9实际提交、祖先关系、源树及报告摘要逐项核对；296非ASR覆盖当前组合版本。实现闭合与尚待正式性能逐项分列。 |
| 15.10-S02 | 参考测量通过；正式性能受阻 | 相同冻结源码、设备/驱动/固定回放三批五场全部OK(5 tests)，启动每批10次；另三批六类设备方法共27测试通过。初始启动有三批、其他场仅一批，比较保留全部帧样本和批间范围；不能补造初始样本或正式全指标。 |
| 15.10-S03 | 通过 | 六段同APK组合：1000事件压力→真实HTTP回答→200条历史真实进程死亡恢复/上翻→20轮四Tab→筛选取消/实际照片→详情局部失败/重试。草稿/锚点保持，订单0→0，恢复无重发，详情重试读1→1。 |
| 15.10-S04 | 构建/测试/APK及视觉通过；真机指标受阻 | r2新目录62套296非ASR、0失败/错误/跳过，lint0错误/657警告，应用/设备/测量产物构建退出0。r2调试应用与测试APK和r1逐字相同；实际组合夹具/Maestro及产品源码未变，明确复用r1六段/11截图。测量入口变化后另跑完整三批，未复用失败批。 |
| 15.10-S05 | 实现/可靠性通过；性能无法确认 | ≥20%主要改善及其他≤5%退化无法以x86_64和不足初始批次判定。冷暖、组件/端到端分别记录；所有模拟器百分比只是观察，不预填PASS。 |
| 15.10-S06 | 适用修复/精确交付闭合；Task15整体不通过 | Perfetto误转修复后冷启动原场景十次通过，完整三批复验通过；环境恢复、原暂存保护，六项精确提交及文档回写。正式真机和既有未测性能仍受阻，不能勾Task15整体；依规格6.12继续Task16。 |

| 目标 | 子任务 | 实际手机提交 | 范围 |
|---|---|---|---|
| O1 | 15.6 | `8f4b65487c7576e6bd589e789768e1f6d4c71c9b` | 聊天四类RecyclerView |
| O2 | 15.4 | `40a2e53faab73fa4b7893db40f5e2b0a03daaf79` | 图片缓存/版本/局部重试 |
| O3 | 15.1 | `bb34ad5a6733c3c7dc3648ab7da1c7083f70c426` | SSE有界背压/完整交付 |
| O4 | 15.7 | `87ec869f156597b1002c1ca8cbb58e3c9fb0342f` | 六类业务RecyclerView |
| O5 | 15.2 | `eb07d9ccba0c3bf6d7d24d37ed7716f4f74b034d` | 普通HTTP取消 |
| O6 | 15.3 | `1531816aba3937088edc689b88debde0329b480f` | 后台JSON解析 |
| O7 | 15.5 | `c1ce35cf2b747f1d9924b631e624e033b4dfc7e9` | 薄状态/服务端完整历史 |
| O8 | 15.8 | `9fd242b9a6a32ff4033feb9b123422138cf3787d` | 顶层导航栈及身份边界 |
| O9 | 15.9 | `7fa7478c41472c863b4faf9ddcdaae5f5723bc10` | 可信详情先显/选项局部失败 |

源码范围仅一个组合Maestro、四个运行器/夹具和`android-app/app/build.gradle.kts`测量入口。benchmarkApiBaseUrl默认沿用debug入口，本次显式18094；debug实际Spring18080和release均保持。backend/data/contracts/compose、Android业务源码/布局/图标/颜色及驱动完整树与前置一致，摘要见[实现摘要](task15-10-implementation-summary.json)。后端18项与真实模拟购买等既有证据按明确版本/影响范围复用；本次没有新业务写入、未来对比/Room或ASR验证混入。

## 命令、条件及实际证据

`build.py submit-r2`：`--offline -PdebugApiBaseUrl=http://10.0.2.2:18080/api/ -PbenchmarkApiBaseUrl=http://10.0.2.2:18094/api/ -I .../asr-exclusion.init.gradle :app:testDebugUnitTest :app:lintDebug :app:assembleDebug :app:assembleDebugAndroidTest :app:assembleBenchmark :benchmark:assembleBenchmark --max-workers=1 --no-daemon -Dhttp.proxyHost= -Dhttps.proxyHost=`，退出0，296测试。AAR/model仅固定兼容编译，未运行ASR测试/录音/权限/推理/UI或性能。

`Run-AdvancedPerformanceBatches.py --target <r2 app-benchmark.apk> --driver <r2 benchmark-benchmark.apk> --fixture <15.0固定回放> --evidence <benchmark-submit-r2> --port 18094`：前两批instrumentation退出0，各五方法OK(5 tests)；第三批实际输出OK(5 tests)/INSTRUMENTATION_CODE=-1，但随后D盘Free=0使adb pull失败，原整个入口退出1，局部方法尚未开始。第三批adb进程退出码未另落盘，公开摘要该值明确null，不能补造0。将本Task自产trace文件夹完整移动到C盘专用忽略目录并保留原路径映射，`recover-third-export.py`只恢复设备上的同一批26trace和JSON，27文件逐一设备/本地SHA一致，导出复验退出0，未重新采样。第三批精确请求开始/结束快照遗失，差分明确缺失，当前累计只留私有诊断，不能冒充本批差分；因此正式全指标仍受阻。前两批messageRequests各15、每次五轮由同驱动硬断言亲核，第三批同断言实际通过但独立请求差分缺失。

三批Macrobenchmark1.3.4、CompilationMode.None、startupProfiles=false，仅允许EMULATOR告警。每批100目录输入；冷/暖滚动各5次×24swipe，Tab/文字聊天各3次，启动10次。与15.0相同驱动/数据/编译/缓存动作，端口18080→18094为隔离只读回放直连差异；回放没有业务写入。服务端或模型等待不算Android收益。全原始trace/仪表日志、磁盘截断文件及首次失败均在忽略目录保留。该环境导出修复不改变冻结源码或已完成采样，仅重试受影响导出；局部方法之后单独运行精确冻结入口。

`Run-AdvancedLocalMetricBatches.py --apk <r2 debug> --test-apk <r2 androidTest> --identity <Task-owned私有参数> --evidence <local-submit-r2>`：三批每批历史/事件分配2、聊天1、解析1、图片1、复用3、导航1，共27方法实际通过。每类独立instrumentation退出0/准确OK数量；真实Spring专属50/200条长正文历史，合成公开解析30/100/500、真实Glide、本地事件回放200消息/300增量、4类Holder和20轮导航，全部只读。局部指标数据尺度/源与最初回放不完全相同，不能跨尺度制造改善率。ART累计分配/GC及点PSS不是峰值；六类业务列表18规模场景和可信详情171ms/3243ms沿用源码一致15.7/15.9证据，未冒称此处又测三批。

设备固定emulator-5560/API36.1/Android16/x86_64、1080×2400/420dpi/60Hz、4核心2GB/SwiftShader；Java17/Gradle8.13，设备/服务无其他任务变更。应用APK=`49c9ccab3243cc3f3f49d7d0a153e03438ecda4a31a6fc33bc3795744841c75b`；设备测试=`a2f853ae4c2532a6d4f7a5a8989fe94b88718d08ba220d5bdc415c85d36a1ad2`；测量目标=`accc02ce4fcdd636217f80dc0d3c5d7d5d681bb3d3041a10652aaf8680878479`；驱动=`dea05c56eb9fa79105c14671f84646764be06913714522834ea26f802fc636e0`。结束实际pm path/sha256核对一致，代理恢复`:0`。纯数值[三批宏测量](final/emulator-reference-summary.json)、[局部测量](final/local-device-reference.json)、[目标映射](final/objective-map.json)与源码/APK分别对应，不把debug局部与benchmark帧样本混算。

以下是模拟器参考观察，各列使用批次统计的中位数；时间单位ms，错过截止时间为0–1比例，变化负值代表该参考量下降。批间范围来自全部三批，不是置信区间；初始单批项、设备噪声及缺失正式指标使这些百分比不能作为20%/5%通过判定。

| 场景 | 指标 | 初始参考 | 当前参考 | 观察变化 | 当前三批范围 |
|---|---|---|---|---|---|
| coldStartup | frameDurationCpuMs/P95 | 242.4187（3批） | 422.0986（3批） | +74.1% | 51.5282 |
| coldStartup | timeToInitialDisplayMs/median | 984.4222（3批） | 1825.8697（3批） | +85.5% | 45.9079 |
| coldStartup | missedDeadlineRatio/median-of-batches | 1.0000（3批） | 1.0000（3批） | +0.0% | 0.0278 |
| catalogScrollCold | frameDurationCpuMs/P95 | 23.4125（1批） | 54.2393（3批） | +131.7% | 4.0957 |
| catalogScrollCold | missedDeadlineRatio/median-of-batches | 0.7871（1批） | 0.8243（3批） | +4.7% | 0.0015 |
| catalogScrollWarm | frameDurationCpuMs/P95 | 23.4410（1批） | 29.5042（3批） | +25.9% | 0.3557 |
| catalogScrollWarm | missedDeadlineRatio/median-of-batches | 0.8126（1批） | 0.7762（3批） | -4.5% | 0.0226 |
| tabRoundTrips | frameDurationCpuMs/P95 | 43.9099（1批） | 33.2726（3批） | -24.2% | 0.6821 |
| tabRoundTrips | missedDeadlineRatio/median-of-batches | 0.4096（1批） | 0.6297（3批） | +53.8% | 0.0316 |
| chatRounds | frameDurationCpuMs/P95 | 26.5016（1批） | 86.9907（3批） | +228.2% | 18.8274 |
| chatRounds | missedDeadlineRatio/median-of-batches | 0.2163（1批） | 0.8000（3批） | +269.9% | 0.0321 |

启动参考慢于初始，追加了同当前环境的旧版→新版单批A/B，各10次，原三批全部保留不替换。原初始三批中位数984.42ms；相同旧版APK在当前环境2292.11ms（相对原参考+132.8%）；当前新版同环境单批2074.78ms（相对同环境旧版-9.5%）。这只能帮助区分历史环境变化与版本差异，单次顺序A/B不是正式控制实验或20%/5%通过依据。Application启动加密装配、SessionRepository/EncryptedSessionStorage及登录XML相对初始未改变，仅认证拒绝回调有必要兼容增量；没有凭观察先修改被明确延期的启动加密优化。原始trace及[启动诊断](final/startup-drift-diagnostic.json)保留，仍须正式设备进一步定位。诊断后已实际装回当前debug并核对哈希、恢复代理。

六段组合通过原拟提交运行器执行，身份/历史/订单/真实照片由Spring13307隔离数据库支撑；1000突发为明确注入压力，完整交付/顺序另由本版背压测试验证，不以截图文字计数推导999增量都渲染。真实进程PID25731→25987，真实历史200条未重发；旧确认只读且购买仍需现有实时资格。11张实际截图主Agent逐屏对照Figma FxsWKGs10z7BL1MhFAOqFN的UI01/03/06与UI15B/C/G/J；第9张缩略预览异常后原1080×2400 RGB图亲核正常。当前90元/库存50/实际有效期来自后端，未照抄Figma例子；原禁用红色购买栏为颜色观察，实际不可点击不进入结算。ASR相关控件没有操作。

## 首次失败、修复与版本复用

开发组合r1注册/登录JWT不同，压力夹具识别错误导致终态断言失败；只从真实Spring当前合成账号登录成功更新内存匹配。r2已真实杀进程，但pidof正常无进程退出1被运行器当命令错误；只允许精确pidof空输出1，其他命令仍严格。有限心跳避免压力终态后的空流重连；r3六段通过后固定首版，最终同APK六段亦通过。Git导出CRLF/LF造成准备原始字节直接比较失败，明确检查冻结原始SHA及解释器文本一致，不重写冻结源或放宽业务断言。

验收索引首版将O2/O4/O5标签误对应到业务列表/HTTP取消/图片，保留原错误JSON后按冻结规格6.1直接解析编号→Task关系并重跑九项提交/树/报告/祖先检查：正确为O2→15.4图片、O4→15.7业务列表、O5→15.2 HTTP取消。原九项实现始终全部存在，这一更正只影响验收元数据，源码、需求标准、设备及测量条件未改；S01以重建后的精确映射为证据。

首版树`5f6e14ce2355fe442830c0519e64ba5a4bd13673`全量构建通过，第一次宏测量在采样前失败：全局HTTP代理将Perfetto localhost `/status`误转业务回放13469次，没有可用帧样本。仅强停专用驱动，恢复代理，保留r1源树/索引/失败。退出冻结后增加测量专用API入口并设系统代理:0，冷启动pilot10次OK(1 test)、误转0；再次固定本r2树，新目录全量构建和三批宏/局部全部实际复验。没有把pilot替代最终三批，benchmark新目标摘要独立登记。

r2普通应用APK和设备测试APK与r1逐字相同，产品完整源码/backend/data/contracts、组合Maestro和公开夹具逻辑未变；因此版本一致的六段组合/11张视觉和原真实购买按规范复用，测量入口/运行器受影响部分全部重测。精确范围不包含原三项暂存、ApiClient诊断、私人日志/凭据、未来功能或延期核销。

需求符合性：O1–O9适用实现/组合满足。代码质量：中文职责/安全边界、可取消代次、复用/只读协议核对，lint0错误/657警告。实际运行：296非ASR、组合六段、宏15方法及局部27方法通过；无新增崩溃/ANR观察，不据有限场景声明绝无泄漏。源码可构建性：六项精确树新目录构建/实际安装身份闭合。性能：完整模拟器帧参考和部分局部指标可读，但arm64真机、正式全指标及充分初始重复样本未完成，≥20%/≤5%无法确认，Task15整体不勾。ASR、许可及既有未验收项保持原状态。

G01前置/范围/原dirty与共享依赖记录；G02实际开发失败/修复/自测；G03冻结依据及精确树新构建/实际APK与Figma；G04首失败保留、受影响复验和未影响复用均有版本理由；G05报告先登记，精确提交后退出冻结回写。不改原验收标准。

手机六项精确提交`027c1e94e497d7c5c1e0d093f7916fafc71ec133`、树`fc30129e7c19e9b164ed9d7a374780493622faed`；原三项暂存及ApiClient诊断保持。依原规格6.12继续Task16，不能声明整份计划已完成。
