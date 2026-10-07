# Task15.6 四类聊天RecyclerView按步骤验收

2026-10-05，同一主Agent开发、自测、代码自查、冻结和逐步验收。手机前置`c1ce35cf2b747f1d9924b631e624e033b4dfc7e9`，本仓前置`21aafe8a38a1c11136a187df9534c38835c07bbd`；最终拟提交树`66a824f700835d11a04c29ecfcae1fafdc1bce78`、26项增量，最终APK SHA256=`370b170f8b3b3fb62581b3b421aa1da00c793d421a6fbb15bd63afc9c8127193`。原5项暂存与ApiClient诊断不入本Task，未来业务长列表、导航栈、对比/Room和延期核销不入本Task。

规格冻结SHA=`ff42f342054245caaf9e63782b7e5fe51a44bd78ef1011a135ab93a72bc9a5f4`，计划冻结SHA=`0982e378d80b9850ebd5132d588d039d640f8e960fff0e3fad524ef7cfe79d30`。源码/依据冻结期间只新增验收报告，未改验收标准；之后精确提交再解除冻结回写计划。ASR现场录音/识别/设备/性能按用户明确要求未运行，兼容编译和普通文字输入不视为ASR验收。

| 步骤 | 结果 | 实际结果及证据 |
|---|---|---|
| 15.6-S01 | 通过 | UI-15A–J及原Renderer全部分支逐项归四类CARD/MESSAGE/GUIDE/PROGRESS。映射见私有mapping.md；业务状态未增加ViewType。保留原布局与头/输入/底栏，动态业务图片仍由Spring返回。 |
| 15.6-S02 | 通过 | AgentMessageIdentityTest与15.5恢复/ViewModel组合断言覆盖copy、增量、最终替换、持久历史键；子行按父消息和公开资源/原事件身份区分，缺身份仅用创建时展示键。相同正文不同消息、前插消息和不同轮相同资源均独立。 |
| 15.6-S03 | 通过 | AgentRenderRowsTest覆盖顺序/父归属、重放、不可变字段、历史只读与当前动作失效。Map复制且不可修改，Diff线程不读取认证或ViewModel；主线程先冻结动作快照，点击仍复核原摘要。 |
| 15.6-S04 | 通过 | 三份共用XML和四组Holder仅创建骨架一次；3项设备交替绑定真实原ID及合成公开事实，进度21次绑定只扩容2个步骤槽。旧AgentCardRenderer与AgentSheetFragment兼容入口保持源码事实。绑定不整树inflate的0项为源码核对，不能冒称独立运行时采样计数。 |
| 15.6-S05 | 通过 | 正式消息区为RecyclerView/LinearLayoutManager，外部头/输入/底栏保持；无removeAllViews或逐token全量notifyDataSetChanged，300增量完整2100字及正文payload设备实测。Task14控制器/语音入口兼容编译，普通文字草稿实际验收；录音/识别草稿按用户明确豁免未运行，留人工验证。 |
| 15.6-S06 | 通过 | 同卡片Holder按门店→套餐→确认→历史确认→只读券→未知检查图片/金额/取消/监听；错误→用户→助手→上下文重置样式与原语义ID。真实卡片详情只在显式点击导航，原公开ID/摘要传递，Task5/Task8当前版本与历史确认拒绝测试通过，订单前后摘要不变。 |
| 15.6-S07 | 通过 | 普通展示Choreographer合帧，原ViewModel事件逐条可靠处理、终态/错误/资格同步提交；repeatOnLifecycle STARTED收集，销毁取消帧、解除Adapter/回收池/图片/动画及输入监听。生命周期取消、401、重复SSE、重放/迟到组合测试及真实后台/进程恢复通过。 |
| 15.6-S08 | 通过 | 真实触控进入DRAGGING后300增量和终态保持上翻锚点；Activity真实重建恢复同key/像素偏移和普通草稿，底部用户保存null跟随语义并重建至最新末尾。50/200历史上翻、键盘、首页/详情往返及四次真实进程死亡通过；上翻198后主动发送可见新轮进度。AgentSendFocus两项指定红测复现提前消费，再以成功提交消费，旧轮提交和拖动取消均有3项绿测。 |
| 15.6-S09 | 通过 | 3项同Holder设备验收完整覆盖指定切换，未知卡无图片/金额/动作、历史确认无执行监听、只读券只进详情；登录→空态→登录快捷动作不串，进度活动指示结束/回收清理。完整绑定为离屏payload兜底。 |
| 15.6-S10 | 通过 | 最终冻结精确树独立构建20套110非ASR、lint零错误及应用/设备测试APK；4设备测试、真实卡片详情往返和九恢复阶段/四进程死亡对应同一APK。全部最终截图本人逐屏对照Figma；性能仅定向x86_64单批，正式arm64三批未测。G01–G05及精确提交保护见下文。 |

逐屏核对最终22张截图：真实卡片6张、恢复14张、空态稳态补验2张，路径和SHA保存在`visual-review.json`。原空态初次截图缺页头/输入/底栏，追加同一冻结APK的三项可见性断言、等待动画及菜单往返，两张稳态截图均完整；保留初次截图，不凭Maestro退出0判断视觉。滚动即时截图和返回稳态存在背景绘制瞬间差异，稳态无重叠/不可点击。原0尺寸消息头像、页头固定副标题和Task14输入为既有外观，未修改范围外资源。

安全证据根`.runtime/advanced/task15-6-stage/`：`freeze.json`、`build-submit-r2.log/.exit`及隔离JUnit/lint、`device-submit-r2/safe-result.json`、`render-submit-r2/safe-result.json`、`cards-submit-r2/safe-result.json`、`maestro-submit-r2/safe-result.json`和`visual-review.json`。完整环境、认证头、合成凭据与Maestro原metadata只留忽略目录，不进入提交或工具输出。业务数据由真实Spring提供，设备直接绑定合成事实只用于回收断言。

## 实际命令、版本和指标

隔离导出目录`C:/fdz-build/.runtime/task15-6-submit-r2`；Java17、Gradle8.13、RecyclerView1.3.2。既有本地代理127.0.0.1:7890不可用时仅在构建命令清空代理Host，不改变全局配置。导出目录依赖通过Import-RedBookAsr -IncludeLocalModel仅复制和编译，未运行模型或音频。专用emulator-5560/API36.1/x86_64/60Hz/1080×2400/420dpi，Spring18080及已部署Task15.5后端，隔离数据库13307/13308；本Task无后端/共享协议增量，前置33项Spring及真实历史契约证据按同后端版本/配置复用，没有访问3306。

`build.py submit-r2`实际执行`testDebugUnitTest`加20个明确测试类过滤（110项）、`lintDebug assembleDebug assembleDebugAndroidTest --max-workers=1 --no-daemon -PdebugApiBaseUrl=http://10.0.2.2:18080/api/ -I .../asr-exclusion.init.gradle -Dhttp.proxyHost= -Dhttps.proxyHost=`，退出0，JUnit零失败/错误/跳过，lint0错误/670警告。类名、逐报告SHA在安全摘要中，没有零匹配冒称通过。

`run-recycling.py submit-r2`安装同树APK并仅instrument AgentChatRecyclingTest（3项）；`run-rendering.py submit-r2`仅instrument AgentChatRenderingDeviceTest（1项）；`run-cards.py submit-r2`跑advanced-15-chat-recyclerview.yaml；`Run-AdvancedChatRecycling.py --apk ... --evidence ... --fixture 私有夹具`跑advanced-15-chat-history.yaml九实际阶段。全部退出0，9阶段、4次真正am kill/PID改变、持久消息50→200→201→202、原run succeeded且末轮单trace、本人订单不变。

| 定向观察 | 最终APK实际值 | 边界 |
|---|---|---|
| 200条完整历史首次Holder创建 | [0, 6, 0, 0]，合计6 | 仅当前可见区域，非200行全创建 |
| 300个固定增量 | 完整2100字，正文payload 3次，展示帧35次 | 业务增量逐条处理，展示合帧；非模型耗时 |
| 主线程投影/提交 | 总34.135ms，单帧最大2.887ms | 不含后台Diff、GPU或网络；非完整FrameTiming |
| 固定回放耗时/PSS | 1400.97ms/171673KB | x86_64 debug单批点位，非峰值全程/arm64三批 |
| 跨内容进度槽 | 1个进度Holder，21次绑定，仅2个槽位 | 直接同Holder绑定设备计数；图文/引导分别有断言 |
| 真实端到端 | 门店/套餐只读→显式详情→返回、九恢复阶段通过 | 未精确采集首token/可操作延迟，不据此声称20%目标 |

不把四类数量、合帧次数或单批数据直接解释为正式性能收益；性能整体及真机未运行状态继续保留。

## 首次失败和修复

投影red-r1实际7项中6项命中缺行/错误投影断言后实现；依赖代理失败、错误导航符号和首设备旧testAPK ClassNotFound是环境/构建错误，不算指定红测。扩大回归发现4个旧测试文件的5个失败：替身缺15.5四参数/历史读取，旧SavedState期望恢复正文和确认资格；逐字核对生产ViewModel/Repository/HistoryRecovery仍等于前置15.5后，按已冻结规格修正测试，保留首次19套107项失败XML，未按实现修改标准。

Maestro历史r1实际发现首页返回抢到底部且普通草稿丢失：空列表尚未布局的canScrollVertically误当底部，改沿用用户/恢复following；普通EditText经TextWatcher桥接Activity级薄SavedState，语音控制器仍管理录音识别。r2的50条上翻/键盘/返回通过，200条30秒滚动不足；r3速度100连续手势不移动，两次真实截图停49/50，主Agent仅停止自己精确匹配的运行器并保留日志，改回有实际位移的40、完整数据600秒。r4前六阶段通过，但未完成请求重建实际回旧198行：程序定位不触发DRAGGING→IDLE，旧锚点没及时写入。改为onScrolled在IDLE实际布局后保存，设备增加Activity保存前薄锚点及时更新断言。开发首失败不记通过。r1冻结树在200条恢复中暴露底部用户误存旧首行49/50：退出冻结，底部薄状态改为null语义，上翻仍保存key/偏移，新增底部Activity重建断言；r2重新固定源码并用新APK重跑全部九阶段。

真实卡片r1查询仅提供专名而无城市/门店编号，Agent实际回复缺编号；沿用Task12已通过的明确城市推荐入口，未改意图识别。设备首次拖动准备等待没有保证未来vsync布局，加入实际39–40位置条件再发送真实触控；Activity重建首测试取了更早增量阶段偏移，惯性继续导致70px差异，改为紧邻重建停稳的实际key/偏移，仍严格逐像素断言，不放宽条件。首次日志全部保留。

代码自查发现主动发送标记在异步Diff前消费，两项focus-red-r1指定expected u1/u2 but null断言失败；AgentSendFocus仅在有效提交消费，旧提交/拖动取消有3绿测。补回错误/上下文原语义ID及设备/离线正向断言，避免错误缺失检查因ID丢掉而误通过。所有受影响源码纳入最终冻结并重新跑最新APK；此前旧APK仅作为失败/开发记录，不能替代最终证据。

## 范围与闭合结论

G01：精确范围见安全摘要files/sources，必要新AgentSendFocus及设备测试/四个旧测试适配属于本Task；AgentViewModel/AgentCardRenderer原字节未变则不计增量，半屏/原诊断和未来业务未混入。G02：主Agent亲跑开发定向、组合、设备与UI，ASR未运行单列。G03：冻结依据与精确树、独立构建和同APK证据一致。G04：首次失败保留，修复后重新固定版本并复验受影响行为。G05：报告先登记十步结果，精确提交脚本再次核对Blob、5原暂存与诊断SHA后提交并回写。

需求符合性、代码质量、实际运行和源码可构建在已授权范围通过。代码保留中文模块/职责/关键分支/测试说明，数据快照、线程和动作边界明确。正式arm64/三批性能与ASR人工/再分发许可仍未通过；不宣称Task15整体或全计划完成，立即按原序进入Task15.7。

手机精确提交`8f4b65487c7576e6bd589e789768e1f6d4c71c9b`，树`66a824f700835d11a04c29ecfcae1fafdc1bce78`，26项增量；原5暂存/ApiClient诊断保护再次核对。本仓仅提交此报告、安全摘要、规格/计划状态和总索引，立即继续Task15.7。
