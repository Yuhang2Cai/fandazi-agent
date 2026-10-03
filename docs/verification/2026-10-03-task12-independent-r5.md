# Task12 R5 独立复验报告

日期：2026-10-03；唯一原验收者延续 R1–R4，不另派 Agent。仅写本轮忽略的私有 `.runtime`，未修改产品、配置、文档、Figma 或 INDEX。

## 最终结论

**FAIL；开放阻塞 1 项：T12-IND-05。** T12-IND-01/02/03/04 均已有独立关闭证据。R5 正式完整 99 **一次从头自然 exit 0**，该通过保留，不因新 UI 阻塞改写；但不能将它等同 Task12 整体通过。

| 验收轴 | 结论 | 依据 |
| --- | --- | --- |
| 需求符合性 | FAIL | 登录/注册未按确认结构落实，注册缺可选昵称；必要尾项仍未测 |
| 代码质量 | FAIL（认证 UI 实现范围） | AuthFragment 明确仅显示账号/密码，与 UI 规格及 Frame 冲突；R5 售后修复局部通过，构建/测试通过，警告另列 |
| 实际运行 | PARTIAL，整体未通过 | 完整 99 自然通过；副链七阶段 exit0，之后因新阻塞受控中止；公开评测/记忆一致性等未运行 |
| 拟交付源闭合 | PASS（源码/构建/来源范围） | 新 INDEX 2,019 文件核对、独立 Android 构建、主副链 26 引用闭合；不替代全部运行验收 |

## T12-IND-05

活动 Figma `34:43`、`34:60` 是已确认的账号密码登录/注册表单。最新独立 APK 仍是品牌标题、星形插画、登录/注册 Tab 与浮卡表单构图；注册只有账号、密码，没有 `昵称（可选）` 输入。这不仅是小尺寸/色值偏差，且注册有明确缺失功能。

- 规范：Agent `docs/ui-design/ui-design-spec.md` 19.1–19.2，特别是第 503 行明确注册字段为账号、密码、可选昵称；Phone design spec 5.1 的 UI-17A/B 已确认。未找到当前范围允许省略该字段的例外。
- 只读重新获取当前 `34:60` 截图：[Figma 注册页](C:/fdz-build/.runtime/task12-independent-r5/figma-register-current.png)。[两页实际/Figma 并列](C:/fdz-build/.runtime/task12-independent-r5/pairs-auth-r5.png)。没有改 Figma。
- 源码：`source/phone/android-app/app/src/main/java/com/fandazi/app/feature/auth/AuthFragment.kt:101` 附近 render 明确“当前注册流程只展示账号和密码”；布局 `res/layout/fragment_auth.xml` 仍为旧认证构图，没有昵称绑定。
- 正式 99 的 `UI-17A-login.png` 抓到了启动器，不能计登录 UI 通过。原图保留；新增私有 `ui-auth-readonly.yaml` 等待实际用户名/密码控件再截图，真实登录、注册构图及昵称缺失稳定复现，exit0 **只是诊断条件复现成功**，不是设计符合性通过。
- 真实账号密码登录及注册已经成功，**不误报为认证失效**；也不要求改模型、改 Figma、恢复订单或库存。本缺陷首次独立确认，原 R1–R4 失败报告均保留。

## R4 修复复验

T12-IND-04 已关闭。正式主链真实反馈/评价写入后，两成功主体均隐藏完整旧表单，显示非空成功图标、结果标题/说明及全宽主返回操作，无重叠；返回帮助/原订单真实完成。

[反馈成功对照](C:/fdz-build/.runtime/task12-independent-r5/pairs-feedback-r5.png)；[评价成功及返回订单对照](C:/fdz-build/.runtime/task12-independent-r5/pairs-review-r5.png)。原始 `review-submitted.png` 亦单独亲看，确认图标实际非空。成功资产为 INDEX 位图 276×276，SHA256 `6b53eb08e4cbe191494427e3cde20eb9b3b91eac753e91b8d14edfee1bee3bc0`。

评价后资格不能重复开启；订单实付仍为 14,400 分、paidAt 仍 NULL，显示已支付/时间暂未记录，不补造时间。源码成功状态只在真实 ticketId / publish 成功分支置位，同次恢复不重新写入的逻辑已审阅；**新增旋转专项仅准备、未运行，不宣称旋转实测通过**。

## 版本与源闭合

Agent HEAD `563f3a6a9b03270f204799701d88a2490a9af685`，INDEX `bd6376d731654d30bc352c994314efaf2ffa3f98`；Phone HEAD `e3687a6d81436df6fc576397c4d7b4473ebeb15d`，INDEX `c8f0a5c660a0f9059489f030531d56ba45a8d39e`。开始和结束核对 INDEX、原巨大 dirty 均未变，`.runtime` 忽略，未 stage/commit/checkoff。

新导出目录 `source/-Demo-master`、`source/phone` 及 ZIP 均预存拒绝覆盖。逐条 INDEX tree/blob、ZIP 与实际文件核对：Agent 291、Phone 1,728，共 2,019，失败 0。仅允许 Git Windows 属性的 CRLF→LF 无损转换；ZIP/磁盘字节一致。清单为本轮 `source-audit-r2.json`（沿用辅助文件名，不是 R2 结果）。

Agent ZIP SHA256 `edb624096ca04082a57a045d0dabba509f68c37057a2829de19302082aa3c0e5`；Phone ZIP `e787d97886775cf0ae1f566881b17e8446cf4108ffdbff9423ac25ece7584a89`。

相对 R4：Phone 两 Fragment、共用绑定/布局/位图、两业务布局、两成功主体 Maestro 断言及 03 尾空行变化；Agent 仅开发记录及 R4 历史报告。详细 blob 差异在 `preflight-summary.json`。后端/Agent 产品、模型、阈值、配置和 Docker 构建依赖不变，必要依赖闭合沿原独立清单复用；新增资源本轮实际编译，正式主链递归 19、连同副链 26 文件引用缺失 0，不借工作区未提交依赖或延期 QR 导航。

原 R1 独立 Docker 真实 build/up 镜像复用，本轮 63 个 Agent 镜像文件与新隔离源匹配，入口 `/app/-Demo-master` / `service.app:create_app`、schema1.1，不运行 8090。原 readonly 001/002 init 挂载不改；固定项目 `fandazi-t12`，没有另建项目、down-v 或动 3306。

## 测试与命令

Python pinnT、Java17 ms-17.0.17、SDK 固定用户目录；设备 `emulator-5554`。下表 R5 项均亲跑，主自测不计独立证据。

| 项目/命令 | 实测结果 |
| --- | --- |
| `Export-DeliverySnapshot.ps1` 两仓；`audit.py sources/before/after/final` | exit0；2,019 文件、40 表事实基线/收尾摘要 |
| `gradlew.bat testDebugUnitTest lintDebug assembleDebug --max-workers=1 --no-daemon` | exit0；179 tests，fail/error/skip 均0；lint 0 errors / **640 warnings**；独立 assemble 成功 |
| 构建附加参数 | `-Dhttp.proxyHost=`、`-Dhttps.proxyHost=`、`-Dhttp.proxyPort=0`、`-Dhttps.proxyPort=0`、`-PdebugApiBaseUrl=http://10.0.2.2:18080/api/`，均用单独正确引用参数 |
| `python -m unittest discover -s scripts -p test_full_regression_guard.py -v` | 3/3，exit0；`guard.log` |
| `prepare_full_regression.py --secret-file ... --output ...r5/fixtures.json` | 新三账号、独占 qty2 库存4、真实可评价资格；真实 API 前置0订单/canReview=true；不消费主夹具或 R1/R3 |
| `Run-FullRegression.py --fixtures ...r5/fixtures.json --apk ...r5/source/phone/android-app/app/build/outputs/apk/debug/app-debug.apk --evidence ...r5/main-r5` | **完整正式99一次自然 exit0**；CLI 642 条 COMPLETED 行含流程层级，不当作642个独立用例 |
| `run_side.py` 调度正式 `Run-IntegrationSideChains.py` | 真实 development up；七阶段exit0；独立确认IND05后停止准确唯一子进程，外层finally default up/健康恢复；整体exit1非完整通过 |
| `ui-auth-readonly.yaml` | 实际用户名/密码控件等待后，两认证页稳定截图、昵称缺失诊断exit0；无登录/注册写入 |
| `readonly_checks.py`、`source_runtime_checks.py`、`check_services.py`、`finalize_failure.py` | exit0；401/退役/跨用户、设备来源、引用、默认安全/审计及事实/环境核对 |

R5 独立 APK / 设备 hash 相同：`d0b9548dbb0af1a1d3eca796cdcfaebc8888f126f78e3f37f59ff1af13f97619`。主链与副链各按 AGENTS 卸载旧 `com.fandazi.app`、`com.dirror.music` 后安装该独立产物；没有使用主构建。安装日志与运行 `result.json` 保留。

640 警告相比 R3 637：新增成功布局 Overdraw 1、位图 IconLocation 1、HardcodedText 3；旧两业务根布局 Overdraw 减少2，净增3。完整问题消息/位置在 `source-runtime-closure.json`，不称零警告或删警告。

未受影响复用：R1 Agent **421 passed /20 skipped**（`pytest-r2.log`）、后端 **160 passed**（`maven.log`）。逐 blob 无产品/配置/依赖变化见本轮前置清单；67 退役 Java 测试排除不算通过。20 Python 条件跳过单列为 serviceE2E4、service1、Task2fixtures7、Task2pages2、Task4browse3、Task8support3；跨仓适用项开启解释原预期420/21与实际421/20差异。没有无理由重跑这些全套。

## 运行覆盖与事实

完整99覆盖当前 API 目录与搜索/排序筛选、同门店套餐/菜品/评价、真实 qty2 购买/模拟支付/两券、退款明确确认/取消再提交及重启读回、Agent选券/补原因/取消再确认、FAQ分类搜索交集、六投诉类型/必填/本人选单/返回修改/真实提交、订单FAQ、复合补城市/真实结果、评分1–5/必填/发布/资格刷新、空订单、无券/Agent投诉、游客AI门槛/登录、真实卡片显式点击/返回历史、记忆读取/编辑/删除取消与确认/空态、游客权限和真实注册。卡片不自动跳转，返回无误弹支付/退款确认；没有调用核销、冒称到账。

副链七已完成阶段：login、orders-network、network-recover、home、orders-error、task5-ai-error、task5-ai-retry。系统 dumpsys 实际 none 与恢复已保存；真实本人一次503展示错误并重试到本人列表；固定 Agent 停机时普通目录200、公开AI FAILED、设备错误，start健康后原地重试真实问候。不是伪造响应、并行主自测或旧服务结果。

R1 原 7,837 行、R5 开始 8,336 行在两库40表均无修改/删除；最终8,630行，新增仅本轮身份/交易/审计/注册/记忆等允许事实。R5新增独占库存4→2，订单1（qty2实付17,600分、两券金额合计17,600分），退款申请2，评价1。**R5 purchase/reviewable 已消费；后续不得重买、删事实或恢复库存。** R1/R3既有消费、原Task8库存71→70与保留订单不动。

实测匿名订单/记忆/error401；JWT旧地址/cart/carts/orders/automation/internal tools403；跨用户订单400拒绝。默认故障控制以本轮JWT实测停用；生产规则默认shadow、无人审批、不自动生成生产审批，本地终结0、0.80/0.10阈值不变；有真实审计和影子日志。图片JPEG真实41914字节/已核对hash，未知路径404，图片脚本与交付源一致。

## UI、未测与边界

安全 `UI-state-results.json` 128唯一ID：**32 PASS、81 PARTIAL、2 FAIL、8 NOT_RUN、4 DEFERRED、1 SUPERSEDED**。所有主要截图本轮亲看，成组对照在 `pairs-browse/purchase/agent/refund-faq-empty/main-memory/side/auth/feedback/review-r5.png`；矩阵实际截图使用独立APK，不按 Frame 存在自动PASS。

PARTIAL 为具体共享边界：评分已实际1–5点击但其×正文排列不逐图；投诉六类已点选但其他类×必填/选单组合不逐排列；退款真实行程变更说明与确认，其他原因共用RadioGroup未逐点；FAQ其他分类/每项展开未逐项；复合完成态不冒称处理中截图；真实退款多轮不等同套餐内容回指；编辑后列表不冒称编辑弹窗整屏；503/网络重试恢复态不冒称瞬态加载构图。136:2真实为部分使用，不伪造全核销样例/支付时间，资格刷新与付款事实已跑，徽标构图仅部分覆盖。

8个NOT_RUN：125:3评价入口整屏（实际进入并发布已跑但缺入口整屏截图）、191:15待确认、191:27敏感确认、191:83清空、191:111记忆失败、192:2已登录profile整屏、56:2空聊天、56:46处理中。准备的补充UI/旋转辅助未执行，不当证据。

完整副链 pending/pending_sensitive UI确认取消/保存/清空尾段未开始；准备真实偏好请求可能已产生新增合成记忆，保留其状态，不修复/删除。记忆跨用户读写及 MySQL/Chroma 一致性未测，不以main编辑/删除成功或健康推断向量正确。

公开 `evaluation.runner` **0/10实测**，所有维度实际分母0、准确率/目标成功率及P50/P95未定义，见 `evaluation-not-run.json`。不引用主R3或旧gateway-r1/R2作独立结果；没有改prompt/模型/阈值/标签以求通过，没有压力测试或性能达标声明。

延期：31:96/31:314核销、90:7/90:41退款完成/拒绝预留；29:2历史重复由64:225替代；ASR继续延期。报告/矩阵可供解除冻结后精确回写，凭据/token/原请求正文/原始运行日志仍私有。

## 环境交回

`environment-release.json` 实际确认：设备联网、Spring default/fault=false/seed=false，固定五组件运行健康（Chroma以实际heartbeat确认），Agent新服务来源正常，无审批文件，开发故障入口停用；保留独立最新APK。副链外层finally恢复成功，本轮所有测试会话均已结束，无未完成控制进程；不清库、不down-v、不运行8090、不触3306。

**R5结论FAIL，设备/服务独占已释放给主 Agent修复 T12-IND-05；后续仍由原验收者复验。** 原R1–R4失败、R5完整99通过及本轮新阻塞/中止证据均保留；全部必要未测项完成前不得验收核销或声称Task12完成。
