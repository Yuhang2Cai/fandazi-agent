# Task15.5 长会话状态与最小恢复契约按步骤验收

2026-10-05，同一主Agent完成开发、自测、冻结、验收和修复。需求符合性、代码质量、实际运行与精确源码构建通过；正式arm64/三批全指标性能未测，ASR按用户要求未运行。本报告先登记步骤结果，退出冻结后再精确提交并回写计划，不改验收标准。

前置手机提交`40a2e53faab73fa4b7893db40f5e2b0a03daaf79`，本仓前置`d26602c84de0c00f72d3ea27284616c29a39c883`。最终拟提交树`2e7f9ffa2606ecad5ad0bfa93b5511f48a67cad7`，源码范围32项，逐文件规范Git源码SHA见安全摘要。最终APK SHA256=`00e6691b71844414351a878b3ed4af3ff49ab3796bd7747e3ecff26c81bc2ce1`。规格/计划冻结SHA分别`cc73f1ed6b397c68bbc56fc1208a5b548130aa76ca3c5b5321bdcd4d3dc10e63`、`d1b97887ebd54c76872a5fb57f9be08394f4776ec163731ef806541a39b41b9d`。Windows工作树CRLF和提交LF按既有Git过滤器核对Blob，原始与提交摘要分别冻结。

## 步骤与实际证据

| 步骤 | 结果 | 实际输出与证据 |
|---|---|---|
| 15.5-S01 | 通过 | 沿原引用与真实消息表确认消息持久化缺失；backend-red-r2在指定“Expected size:2 but was:0”失败，空旧表不造消息。red-r1列长错误不计指定失败；首次日志保留。 |
| 15.5-S02 | 通过 | 网关完整用户/助手记录，13500/10800字符正文不截断；重复终态保留首条，同展示键重试不增用户气泡；展示键不作业务幂等键，两次显式网关调用仍执行两次。注入记录异常不重执业务、历史503；V17持久缺口使服务对象重建后仍503。 |
| 15.5-S03 | 通过 | 真实50/200消息分别2/5页，每页消息+事件≤50；单测默认50/最大100、双上界冻结后新内容不混页、跨账号404/跨会话游标400/改MAC400。真实未认证401、非法0/101及游标400。V16/V17均在隔离MySQL成功应用，旧迁移未改。 |
| 15.5-S04 | 通过 | 历史事件与实时事件复用递归公开脱敏出口，分隔符/大小写别名凭证及自动授权均剔除；恢复卡historicalReadOnly=true、confirmationIdentity=null，当前ViewModel拒绝历史确认，发送计数0。没有从历史恢复待确认资格或自动授权。 |
| 15.5-S05 | 通过 | 全部快照页应用后才以throughEventId续接SSE；分页等待期间不订阅、不发送。取消/跨账号/HTTP迟到与空历史覆盖。完整历史展示key与client键/trace关联，正文相同不同轮保留。新增无事件旧消息迟到trace及未完成恢复进度串轮红测命中后修复，活动进度与最终回复只含自身trace，旧delta/终态只推进游标，不增气泡。 |
| 15.5-S06 | 通过 | SavedState移除旧正文/事件/卡片/授权等9个大字段，仅薄索引/草稿/锚点；2048字实际草稿完整保留，超过预算仅提示、不截断。真实Activity保存树两种规模均Agent4704字节、整页15488字节；不新增私人Room或磁盘库。 |
| 15.5-S07 | 通过 | 原eventId或数据库id或run+trace+sequence任一命中即重放；重复不扩张别名，顺序保持，新trace同序号独立。2000唯一+2000重放结果一致，账号切换清索引、待恢复任务和私有状态。 |
| 15.5-S08 | 通过 | r3新冻结APK实际恢复50/200长正文，2项设备测试通过；九个UI阶段、4次真实am kill进程死亡、断网保草稿/只读重试、未完成请求仅续接、退出清旧历史/草稿并禁用输入通过。200→201→202仅明确发送新增一条用户、一条助手；服务器原run=succeeded且最后一对trace相同，本人订单摘要不变。定向保存状态/索引分配实测见下表，正式arm64三批未测。 |
| 15.5-S09 | 通过 | 32项精确源码隔离导出，7套58非ASR及5套33Spring零失败/错误/跳过；构建退出0，lint0错误646警告，2设备测试及同APK九UI阶段通过。Android↔Spring V1恢复契约变化，Agent模型/共享manifest无变化；公共出口兼容测试通过。G01–G05及原暂存保护见下文。 |

私有安全证据根为`.runtime/advanced/task15-5-stage/`：`freeze.json`、`backend-submit-r4.log/.exit`及隔离Surefire、`build-submit-r5.log/.exit`及JUnit/lint、`api-submit-safe.json`、`device-submit-r3/safe-result.json`、`maestro-submit-r3/safe-result.json`、`visual-review.json`。报告只公开实际计数、状态、路径和摘要；认证参数、完整环境及Maestro原metadata不公开或提交。所有业务内容是合成夹具，实际业务字段由Spring返回。

## 命令、构建和运行

独立源码目录`C:/fdz-build/.runtime/task15-5-submit-r3`；Java17、专用emulator-5560/API36.1/x86_64/60Hz/1080×2400/420dpi，Spring18080、隔离业务数据库13307与Agent数据库13308。未访问独立3306，未重建其他服务或提取容器内部令牌。Spring仍是已验证r1部署：r1/r2/r3的backend Git子树均为`239e69cc4780b8c4de7b96d63e8143854ff27cea`，33项后端测试又从r3独立执行通过，因此服务证据可复用；变化仅Android恢复归档字段和当前轮进度归属，无后端/配置/环境变化。

```powershell
# 精确快照执行58项非ASR测试、lint及应用/设备测试入口构建，退出0。
.\gradlew.bat -PdebugApiBaseUrl=http://10.0.2.2:18080/api/ -I D:/project/-Demo-master/.runtime/advanced/asr-exclusion.init.gradle --max-workers=1 :app:testDebugUnitTest --tests '*AgentHistoryHttpRepositoryTest' --tests '*ApiClientCancellationTest' --tests '*AgentHistoryRecoveryTest' --tests '*AgentViewModelTest' --tests '*AgentEventIdentityIndexTest' --tests '*HttpAgentRepositoryTest' --tests '*AgentStateCheckpointTest' :app:lintDebug :app:assembleDebug :app:assembleDebugAndroidTest
mvn.cmd -q -Dtest=AgentHistoryRecoveryTest,AgentGatewayTest,AgentGatewayV1ContractTest,AgentProtocolBoundaryTest,AgentRunIdentityTest test
# 设备入口只执行AgentHistoryDeviceTest两项，实际输出OK (2 tests)，不执行录音、识别或ASR类。
adb -s emulator-5560 shell am instrument -w -r -e class com.fandazi.app.feature.agent.AgentHistoryDeviceTest <私有合成账号/50与200会话参数> com.fandazi.app.test/androidx.test.runner.AndroidJUnitRunner
python scripts/Run-AdvancedHistoryRecovery.py --apk <r3最终APK> --evidence <maestro-submit-r3> --fixture <忽略的私有合成夹具>
```

## 定向状态与分配观察

| 消息规模/草稿 | Agent Bundle | 整Activity Bundle | 全历史恢复ms | PSS KB |
|---|---:|---:|---:|---:|
| 50条/2048字 | 4704 | 15488 | 444.8409 | 166699 |
| 200条/2048字 | 4704 | 15488 | 678.1906 | 137571 |

冻结预算Agent32768字节、整Activity131072字节，两种规模均实测满足。Task15.0旧保存状态50/200条同2048字草稿分别Agent171468/668140、整页182252/678924字节；前后正文/恢复来源不同，列出状态职责变化观察，不能据此宣称正式收益百分比。恢复时延和累计分配也只作本次开发观察。

同设备同4000事件输入（2000唯一+2000重放），原逐项扫描/列表复制与新索引结果、顺序完全一致：原分配207077376字节、耗时1723.2798ms；索引分配487424字节、耗时3.4064ms。这是受控x86_64/debug单批定向测量，不是arm64三批/全链路20%目标证明。

## 首次失败、修复与视觉

- backend-red-r1旧事件摘要列长错误不计指定红测；red-r2消息数0命中指定断言。首次新记录器错误覆盖同名既有AgentMessageService导致编译失败，恢复其原HEAD字节，新增独立AgentHistoryRecordingService。H2多ALTER语法失败改为兼容逐字段新迁移，真实MySQL已通过；V16应用后故障标记只新增V17。递归历史别名凭证泄漏、助手重复首条正文误冲突、服务重建遗忘内存故障各保留指定失败并复验通过。
- Android先发生私有Fake类型不可访问及URL类型编译错误，不计预期失败；checkpoint-red-r2两项指定旧SavedState大列表断言失败后修复。旧委托测试新四参数调用绕过三参数替身，按实际接口修正测试；原保存完整历史测试按已冻结规格改为后端恢复，未改规格迎合实现。
- 设备第一次默认8080接错服务、第二次把夹具正文字符数估错；改为18080并逐字核对真正夹具。UI原启动Intent不匹配创建第二Activity、恢复IME导致目标离屏、无IME时hideKeyboard触发Back退出页面均按实际系统状态修正运行器。退出登录原断言要求隐藏输入与已确认UI-15H冲突，改验草稿清空/输入和发送禁用，未改产品设计。
- r1精确构建SDK冒号未转义被lint拒绝；修正忽略配置后lint仍复用旧缓存，强制重跑通过，未改产品源码。r1实际九UI阶段通过，但收尾发现完整助手消息无配套事件时归档trace遗漏；退出冻结后late-archive-red-r2指定断言失败（r1缺SDK不计），由消息自身trace还原归档，57项组合及r2最新APK重新验收。旧树`4ad5e2450d1161af3e615763572942572461c4ce`和旧APK/日志全部保留，未沿用其受影响恢复证据。
- r2虽然九UI阶段退出0，但亲看最终截图发现当前进度串入旧轮同名步骤；progress-trace-red-r1命中指定归属断言，退出冻结后将全历史索引与当前trace活动事件分开、最终回复仅附自身trace，58项组合及r3新APK完整复验通过。主Agent亲看r3最终九张截图，逐屏对照已确认UI-15C/B/H/I：气泡左右、进度、错误/只读重试、登录引导、Task14已确认的麦克风与草稿输入、底部导航无重叠。长正文在消息区滚动，头/输入/底栏可见；只读恢复提示复用现有文字气泡，未新增设计布局。完整安全截图索引见visual-review；未操作麦克风。

## G01–G05与结论

提交前检查发现原Maven命令含三个不存在的类名，退出0实际仅两套12项，精确提交脚本断言拦下且未提交。原日志保留；按真实类名从同冻结树补跑五套33项、零失败/错误/跳过，证据改为backend-submit-r4，不改变源码、规格或APK。

G01：仅32项长会话恢复实际引用增量；旧AgentMessageService、AgentSheetFragment原dirty、未来RecyclerView/Room/套餐对比及延期核销未混入。G02：主Agent亲跑上述开发自测，已运行范围与ASR/真机未运行分开。G03：源码与验收依据冻结；r3独立构建、对应最终APK设备和UI实际通过。G04：失败日志保留，归档修复退出冻结、重新固定树及完整受影响场景复验；旧证据不替代新APK。G05：提交前再次核对树/源码摘要、原5暂存Blob与ApiClient诊断SHA，提交号随后回写；不会全仓暂存。

需求符合性通过：完整已持久历史可分页恢复，空旧历史如实声明，无网不造历史、不重发，旧确认只读。代码质量通过：中文模块/关键分支/测试说明，事务与记录故障边界、签名游标、双上界与会话代际取消明确；原已应用迁移与内部协议保持。实际运行通过：真实数据库/权限接口、2设备测试、9UI阶段/4次真实进程死亡、服务器终态及本人订单不变均实证。源码可构建通过：精确r3双端定向构建与测试、lint0错误，646警告未宣称清零。适用性能仅上表定向观察通过，正式arm64/三批全指标仍受阻；全计划/Task15.0/15.10性能与ASR人工/许可待办继续保留，不影响按用户授权顺序进入15.6。

手机精确提交`c1ce35cf2b747f1d9924b631e624e033b4dfc7e9`，树`2e7f9ffa2606ecad5ad0bfa93b5511f48a67cad7`，32项源码和原5暂存/ApiClient诊断保护已复核。源码先验收提交，随后本仓回写结果并按精确文档清单提交；当前顺序进入Task15.6。
