# Task15.8 顶层Tab导航按步骤验收

2026-10-05，同一主Agent顺序开发、自测、冻结、验收及修复。手机前置`87ec869f156597b1002c1ca8cbb58e3c9fb0342f`、本仓前置`5f8014d277da6da1d4e399e94cd6c4a621870226`；13项精确增量、拟提交树`8e2b3d0b73334bc2cad409de5ab09b72375bfd06`。最终应用APK SHA256=`324bea8276283a88f9faf35abd41d830f1348cd0c158bd7a5f47bba6e0a96668`。规格/计划字节摘要见安全摘要及私有freeze.json；冻结期间未改验收依据，步骤先在本报告登记再退出冻结回写。源码、配置、测试、APK和实际安装摘要逐项核对。

| 步骤 | 结果 | 实际动作/结果和证据 |
|---|---|---|
| 15.8-S01 | 通过 | 原菜单四项映射及实际平铺nav_graph核对：home/orders/profile映射既有正式ID，agentAssistantTab显式映射agentChatFragment；游客沿已确认登录卡片→明确登录→正式聊天。重选当前所属公开分支保持、非首页根系统返回首页、详情逐级返回、首页原退出语义、登录合法原目标冻结在预检表。有效认证基线8测试四个指定失败和设备20轮栈81，既有15.7原界面截图作外观基线。 |
| 15.8-S02 | 通过 | TopLevelNavigationStateTest共11项实际MainActivity/Menu/NavController；重选/20轮/同一首页Entry及实际生产VM/筛选/搜索分支/实际系统返回/AI卡片详情重新进入正式聊天/交易结果清叶子通过。图根popUpTo/saveState保留完整分支，Home/Orders模型由对应NavEntryStore保留；最新设备maxDepth=1、首页Entry=1。Maestro真实Spring20轮与500条公开查询/第20行锚点往返通过。 |
| 15.8-S03 | 通过 | SessionTokenInvalidation两例存储失败/互斥与旧令牌并发，SessionRepository十例、AgentSessionExpiry四例及导航清栈/新令牌/聊天401/订单401断言通过。Main先解绑旧Agent，遍历clearBackStack销毁保存VM/任务，再建立当前身份根；令牌只内存比较。真实UI注入401先无旧订单，明确登录回新订单根，后退无旧查询；退出换新空账号无旧订单/聊天。401是HTTP边界注入，非自然JWT过期测量；实际Auth和本人订单读取透传Spring。 |
| 15.8-S04 | 通过 | 首页所属搜索关键词advanced-match和第20行锚点恢复；订单“已完成”分段保留但onResume强制新读。本Task新演示待支付订单在公开页可见时经实际Spring mock-pay，返回真实PAID/待使用及canRefund=true；详情返回原公开搜索。另一新账户真实UI显式报价、取消、双击提交/模拟支付后仅1个PAID订单，成功“返回订单”到正式根，系统返回不能恢复支付确认/结果。对比只保留未来接口边界，未宣称Task16已交付。 |
| 15.8-S05 | 通过 | 全新精确导出树九套48非ASR、lint0错误/657警告、应用及设备APK退出0。最新APK指定设备方法20轮/21点、真实Maestro20轮及全部10阶段退出0；本人逐屏核对已确认Figma。有效同条件合成认证基线与当前栈/Entry/仓库调用及PSS点样本见下表。源码构建、实际接口/导航/点击、身份隔离及G01–G05适用门槛闭合；正式arm64三批与总收益仍受阻，依规格6.12继续O9。 |

## 精确范围及实际引用

13文件清单/逐项SHA见[安全摘要](task15-8-implementation-summary.json)。MainActivity菜单、重选、系统返回、认证边界及pending合法根→TopLevelNavigator；HomeFragment和OrdersFragment实际模型改用对应导航条目Store，公开查询和订单段保留；AgentChatFragment的明确首页菜单/引导、Orders空态去逛逛、PaymentSuccess返回订单使用同一路径。仅支付成功的明确返回先删除交易叶子，不保存旧报价/确认。XML、nav_graph、menu、购买协议、加密存储和ASR行为未改。必要既有Main聊天401增量及SessionToken两例原暂存已明确归因纳入，另三项原暂存、ApiClient诊断和其他dirty保持。

测试新增真实导航状态11项及单个设备方法；既有MerchantNavigationPagesTest四项仅适配已交付RecyclerView，实际生产Adapter点击完整UUID、局部错误文案仍保留原预期。状态行从“正在加载优惠”真正转为指定错误后才断言，不能因Header/Tabs/Status同为三行就误当请求完成。两份Maestro分别常规导航和实际购买返回；可复现HTTP夹具脚本只在测试边界响应公开规模或明确401，正常认证/私人资格/写接口始终透传实际Spring。

## 实际构建和运行

证据根`.runtime/advanced/task15-8-stage/`，freeze.json固定树/源码/依据/原暂存。`prepare-snapshot-build.py`只补local SDK和固定AAR/model复制；`build.py submit-r1`于新导出android-app运行`testDebugUnitTest --tests '*TopLevelNavigationStateTest'`及另八个明确类、`lintDebug assembleDebug assembleDebugAndroidTest --offline --max-workers=1 --no-daemon -PdebugApiBaseUrl=http://10.0.2.2:18080/api/ -I .../asr-exclusion.init.gradle -Dhttp.proxyHost= -Dhttps.proxyHost=`。九套48、0失败/错误/跳过，实际Gradle退出0。

`run-navigation-device.py submit-r1`明确仅TopLevelNavigationDeviceTest单方法，实际OK，真实NavController/Fragment/Menu20轮，每次等待事务/生命周期；仅存储和空目录/订单外部边界为合成认证，生产无测试setter。`run-ui.py submit-r1`前七阶段通过，第八阶段在Maestro连接ADB时超时、尚未进入UI动作；ADB/设备随后正常，原应用进程仍存活。`submit-r1-tail`实际复验登录返回/换账号两阶段，通过后核对原PID不变，结合相同冻结源码/APK/配置/设备/服务的七阶段记录，`ui-submit-r1-combined.json`关联全部九项实际通过，不覆盖首次失败。`submit-r1-purchase`购买阶段通过，全部实际安装SHA相同。独占演示账号及订单只在本Task隔离Spring18080/业务13307/Agent13308，模拟支付不是实际资金交易，无3306/清库/库存重置。公开500行夹具在切订单前关闭，订单与付款资格来自实际Spring，401显式注入。finally清控制文件并恢复专用设备原代理。

Spring/backend/data/contracts/compose完整树与15.7前置相同，复用15.7冻结部署/四套18后端通过证据；本Task实际认证、真实目录、报价、模拟付款和订单资格另行亲跑。Java17/Gradle8.13/Navigation2.8.5，专用emulator-5560/API36.1/Android16/x86_64、1080×2400/420dpi/60Hz、四核心2GB/SwiftShader。原日志/夹具含测试身份留忽略目录，公开只记摘要/数量/状态。ASR单测、设备方法、录音/推理/语音UI/音频性能全部未运行，固定资源只兼容编译；无Release/推送。

## 定向测量与边界

| 同条件合成认证20轮指标 | 原导航 | 最新精确树 |
|---|---|---|
| 最大活动业务栈深 | 81 | 1 |
| 不同首页Entry | 21 | 1 |
| 公开仓库读取调用 | 21 | 1 |
| 订单规定读取调用 | 20 | 20 |
| 最大存活Fragment | 1 | 1 |
| 21点PSS范围KB | [118618, 142371] | [121247, 148790] |

基线APK=`9ab58836f23f58ff0567c3b92009a00f726238c2b241879d259c9f22c0ce2aab`，最新=`324bea8276283a88f9faf35abd41d830f1348cd0c158bd7a5f47bba6e0a96668`，方法/合成认证边界/20轮/设备/编译一致。仓库调用计数不是实际HTTP请求数；存活Fragment与保存的NavEntry/VM不同统计，不把合法视图重建当泄漏。PSS仅点采样不是峰值，未完成正式arm64三批/启动控制/冷暖全矩阵，不能用单批范围证明≥20%收益或≤5%其他退化。实例/栈有界和公开复用实际成立，订单必要实时读取未省略；性能结论“实现符合，正式收益无法确认”，不勾Task15整体或15.10性能。

## 首次失败及修复复验

原有效认证`navigation-red-auth`八测试四个指定失败：20轮栈增长、实际Home VM/查询丢失、系统返回回历史Tab和旧支付叶子可恢复；基线设备方法确实20轮后命中指定断言，非命令错误。先前误用游客驱动隐藏菜单的工作负载已标作废，不能当性能基线或通过；原日志保留。首次NavOptions复用Entry仍未保住首页Fragment VM，实际publicReads仍21；改NavEntryStore后真实VM断言及设备计数通过。AI从卡片门店换Tab再回菜单的一项指定失败，显式AI/订单/我的入口恢复后回正式根；Home仍恢复完整公开分支。

`order-401-red`单方法命中“订单401登录后须回原明确订单入口”，旧APK真实UI`ui-candidate-r2/401-return`登录误回首页的截图本人核对。原因是全局身份广播先清页面，订单Fragment回调来不及留目标；Main只保留当时订单/AI根ID，在新身份重新读取，旧授权和写确认不保留。修复后48测试、修复版四UI复验及最终冻结全部阶段通过。

首次游客脚本误把既有引导直接断言登录页、控件ID错误、旧线性容器、异步loading/error同行数、Windows¥参数转问号/购买页既有去末尾零格式、legacy PowerShell缺Get-FileHash、编译/命令错误均保留；按已确认规格/真实资源/独立金额预期修正测试，环境补齐使用现有pwsh运行同一冻结复制脚本，未改产品预期或当作指定红测成功。最终ADB启动超时按相同版本/原应用PID证明复验未通过两阶段；所有功能通过记录来自精确树最新APK，不用旧APK或部分开发测试代替验收。

## G01–G05与五轴结论

G01：两仓前置/13写集/实际引用/两项必要原暂存明确，未来功能及其他dirty排除。G02：主Agent亲跑定向自测及修复，保留首次失败。G03：固定树及依据，新目录构建、最新安装APK、设备20轮及真实Maestro/Figma本人核对。G04：每个实际阻塞有首次失败和最新复验，旧游客基线作废，源树改动使受影响旧证据不作最终通过。G05：精确清单/私有索引/默认暂存和诊断保护核对，报告先登记再源码提交及回写。手机精确提交`9fd242b9a6a32ff4033feb9b123422138cf3787d`，树`8e2b3d0b73334bc2cad409de5ab09b72375bfd06`，13项。原Main401入口及SessionToken两项必要依赖已吸收，另三项原暂存保持；ApiClient诊断未提交。立即顺序继续Task15.9。

需求符合性：适用导航/公开状态/实时资格/原目标/账号清栈通过。代码质量：中文模块/方法/核心分支说明、生命周期/取消/薄状态和安全范围核对，lint0错误/657既有警告。实际运行：48非ASR、设备20轮和全部10 UI阶段通过，真实Spring事实及逐屏已确认外观核对。源码可构建性：精确树新目录及最新APK对应，既有依赖最小纳入。性能：栈/Entry/仓库读取实际计数有效；正式真机/三批总收益未运行，无法确认，ASR仍按用户要求未验收。依规格6.12立即顺序继续Task15.9，不宣称整份计划完成。
