# Task15.0：测量设施与固定基线按步骤记录

依据：原[2026-10-03进阶实施计划](../../superpowers/plans/2026-10-03-fandazi-advanced-features-implementation.md)第5.2节与对应规格6.12。主Agent顺序实施、验收和提交；不派其他Agent。当前进行中，不能视作整体验收通过。

## 开工与范围

- 前置手机提交`35d555a51221629ae17b9da14d16bce48b376d67`，根仓文档提交`ba27c3a1fe0d640c28f91049c6e2462a26f81982`。Task14按用户特批仅实施及隔离编译，ASR运行验收仍未运行。
- 手机原5项暂存和其他dirty排除；本Task从前置HEAD导出隔离源码，只加入测量配置、驱动、后端回放生成脚本、测量测试和Maestro。
- 共用Task13已审定公开图片及现有目录/聊天网络仓库；不修改生产业务实现，不添加Profiles或改变release压缩/启动存储装配。
- 设备为新专用`emulator-5560`，Android16/API36.1、x86_64、1080×2400/420dpi/60Hz、4CPU/2048MiB，SwiftShader/Vulkan关闭。原AVD空间不足已保留并关闭。参考测量与正式arm64性能结论分开，缺真机不阻止继续授权的O1–O9开发。

## 步骤与证据

| 步骤 | 状态 | 实际动作/结果/安全证据 | 剩余 |
|---|---|---|---|
| 15.0-S01 | 通过 | 精确树隔离`build-submit-r1.log`退出0（167任务全部执行/73秒）；AGP8.10.1/Kotlin2.1.20、Macrobenchmark1.3.4，目标Manifest非debuggable/profileable、API18080；release无压缩差异。最终启动3批各10次、聊天3次各5轮均通过；目录冷/暖各5次与Tab3次通过证据按未改源码复用 | 真机性能另列，不压制非debuggable/profileable检查 |
| 15.0-S02 | 通过 | 38条Spring公开目录固定来源SHA`956c371b37eda8c10403cdd775b2fa643312877bf7687a1031999b36ffbf2fa4`，夹具SHA`a9d2ecf9705da44912e752d1f3f12c35b21cbb14832154d061cb20301195ef49`；真实HTTP计数30/100/500、50/200，目录ID唯一。3项单测修复后退出0 | 不据回放认定真实业务通过 |
| 15.0-S03 | 通过 | HTTP回放1000条连续id及最后completed；MockWebServer真实消费16槽/300ms暂停，基线只交付17条且无终态。详情116ms/列表3025ms、列表503、交易405。Maestro筛选和20轮Tab复验退出0，2屏实际查看，无重叠/失效 | 丢事件作为15.1待修复瓶颈，不称可靠性通过 |
| 15.0-S04 | 通过 | `AgentSavedStateBaselineTest`实际Activity保存树Parcel编码，r9为1测试通过/4.954秒。50消息Agent171468B/Activity182252B；200消息Agent668140B/Activity678924B，含2048字草稿。冻结Agent32KiB/Activity128KiB预算及单一锚点 | [原始安全指标](baseline/initial-saved-state.json)、[预算依据](baseline/saved-state-budget.json)；预算不是平台上限 |
| 15.0-S05 | 正式性能受阻，参考指标已保存 | 最终同一APK模拟器启动3批各10次，目录/Tab/聊天仅1批。公开JSON保留逐次/逐帧样本及库P50/P95/P99/实际frameOverrun；状态测试记录PSS/分配/GC。未填收益百分比 | arm64真机、滚动/聊天三批及Holder/解析线程/恢复时延/详情首可信内容等缺项；不勾正式测量通过 |
| 15.0-S06 | 设施及精确提交闭合；整体验收受阻 | 13项增量，手机提交`0ab7ca31ef287f3f813b2452d494ca0bac869238`，树`a1c1e50ce69e28b360ea986bbf1ddf2079517f36`；精确隔离源码构建、定向单测1项和夹具3项通过，Lint0错误/659警告。5项原暂存逐blob保留，生产功能源码/XML未改 | 正式性能不勾通过，按规格6.12继续15.1及九项实现；ASR依赖仅受控导入 |

## 来源和控制边界

隔离回放服务只监听127.0.0.1，不连接数据库，交易及不支持写协议明确拒绝。合成ID、长回答只在后端生成，Android实际仓库仍解析HTTP数据；回放不证明Spring认证、持久化和交易正确性。凭据由运行时随机生成到忽略目录，不写源码或公开摘要。API未响应、来源为空或ID非法时拒绝生成。

版本选择依据：[AndroidX Benchmark发布记录](https://developer.android.com/jetpack/androidx/releases/benchmark)、[Macrobenchmark模块配置](https://developer.android.com/topic/performance/benchmarking/macrobenchmark-overview)、[测量参数](https://developer.android.com/topic/performance/benchmarking/macrobenchmark-instrumentation-args)。仅命令行标记EMULATOR参考环境，不压制debuggable/profileable检查；CompilationMode.None，不生成或安装Baseline/Startup Profiles。

## 首次失败及修复

- Python夹具3个测试首次均命中规模/顺序/非法输入业务断言（`fixture-red.log`，Python退出1）；空契约补齐后`fixture-green.log`为3项通过、退出0。日志包装命令最后读取日志的退出0不替代Python首次退出1。
- 首次公开目录捕获受系统代理影响返回HTTP502、退出1；显式ProxyHandler({})后18080公开GET退出0。没有读私人会话或数据库。
- 首个SSE测量测试错误把游标当查询参数，命中路径断言；依据真实仓库改为`Last-Event-ID`请求头，r3后定向JUnit通过，明确记录实际只交付17/1000条。
- 原模拟器首次安装因可用空间不足失败，原AVD保留；专用8GiB数据AVD从16CPU调整为4CPU后启动完成，再建立独立基线，未把不同环境结果横比。
- 状态测量首次遇到回放HTTP/1.0连接池复用时的`unexpected end of stream`。r6由只观察真实仓库的代理定位，回放改HTTP/1.1并声明响应长度后r7/r8/r9均通过。每会话独立计数后重新固定r9基线，旧全局计数r8留私有原始文件，公开基线不混用旧PSS。
- Maestro首轮选择器写成`category_recommended`导致找不到控件；核对正式布局改`category_recommend`后完整流程通过，首轮失败留存。
- Macrobenchmark首次5项运行235秒，启动10次和Tab通过；目录两项因驱动库网络安全配置拒绝本机HTTP失败，聊天因无键盘时返回退出登录页失败。新增驱动本机域名白名单，返回键按实际IME显示状态执行；不修改生产网络策略或页面。
- 第二次完整驱动运行529秒，启动/冷目录/暖目录/Tab四项通过，聊天等待“发送按钮可用”失败：发送后空草稿正常禁用按钮。驱动改为填未发送的下一轮草稿等待资格，并交叉核对后端计数；最终精确树APK仅重跑受影响聊天，1测试通过/53.156秒，三个迭代各五轮请求。未修改正常空草稿发送资格。
- 最终同版本启动额外三批各10次，三个入口均1测试通过（45.845/44.943/44.825秒）。前两次完整运行的启动输出保留为早期构建参考，未混入最终同APK三批。

## 运行入口与版本控制

构建：`gradlew :benchmark:assembleBenchmark :app:assembleBenchmark :app:assembleDebug :app:assembleDebugAndroidTest :app:testDebugUnitTest --tests '*PerformanceReplayInputTest*' :app:lintDebug -PdebugApiBaseUrl=http://10.0.2.2:18080/api/`。仅定向SSE基线单测，ASR测试仍不执行。

状态：`adb -s emulator-5560 shell am instrument ... -e class com.fandazi.app.feature.agent.AgentSavedStateBaselineTest ...`；账号参数从私有运行目录加载，不写公开命令。Maestro：`maestro --device emulator-5560 test maestro/advanced-15-baseline.yaml`。性能：独立`com.fandazi.app.benchmark.FandaziJourneyBenchmark`，仅抑制EMULATOR限制，其他可调试/可分析检查保留，CompilationMode.None。

debug APK SHA`ed84e8be60dc0c5f0b2370ca0307714aaa6343a86789e3e48de918a05b6f7dba`，与Task14相同（本Task只改测量变体/测试设施）；最终benchmark目标SHA`1755248de86ff7ec58bade240e98c0c828e8abf39bedd1645cba93677aa618cb`，235612619字节；独立驱动SHA`dea05c56eb9fa79105c14671f84646764be06913714522834ea26f802fc636e0`。状态JSON SHA`94059ef19e94a3c84aca407ea6a1e9b81580fd41f46d2bd8312a80f633d2528c`。

早期目标整体SHA`62602b98ead5bcb5b7cda797d9c0e32660fd21d279cfbb88ad6a502b26ed5848`与最终不同；逐ZIP条目核对内容无差异，不能把“内容相同”写成“APK摘要相同”。目录/Tab驱动方法和目标内容均未改，故只复用入口正确性及标明旧APK的参考指标；正式收益不跨这些APK计算。最终同APK三批启动已重跑。驱动修复前后输出分开。

私有证据根`.runtime/advanced/task15-0-stage/`：`freeze.json`、`source-hashes.json`、`fixture-http-checks.json`、`saved-state-device-r9.log`、`saved-state-baseline.json`、`maestro-baseline-r2/`、`benchmark-first-failure/`及逐版`build-r*.log`。冻结期间没有其他任务修改设备或服务；修复先退出冻结，再固定新源并复验受影响入口。

## 分轴结论与后续

- 需求符合性：测量设施、回放协议、固定数据及预算符合；正式全指标/真机条件未满足，Task15.0整体不勾完成。
- 代码质量：增量均为中文说明，驱动不注入产品业务行或凭据，后端回放与真实业务验收明确区分；Lint0错误/659警告，不宣称零警告。
- 实际运行：夹具API、SSE初始饱和、真实状态保存、Maestro筛选/20轮Tab、启动和聊天入口亲跑。Maestro页面骨架/资源均未变，复用Task13已确认Figma的结构依据并查看本轮两张实际截图；ASR新增区域未交互、不列为ASR视觉通过。
- 源码可构建性：精确13项拟提交树在独立快照全167构建任务退出0；受控ASR依赖固定SHA，源码清单及构建APK见[安全摘要](task15-0-implementation-summary.json)。
- 性能：仅[模拟器参考](baseline/emulator-reference-summary.json)，无真机、部分场景/指标缺失，收益无法确认。按规格6.12继续Task15.1，不以该受阻跳过实现。

未运行ASR测试、录音、模型推理、ASR Maestro和ASR性能。本Task设备操作仅测目录、导航、普通文本聊天及状态大小。
