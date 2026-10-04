# Task15.2 普通HTTP取消按步骤验收

2026-10-04，同一主Agent按Oct3规格6.4及计划5.4开发、冻结、验收、修复和精确提交。手机前置`bb34ad5a6733c3c7dc3648ab7da1c7083f70c426`，本仓前置`a774b90c0c6211b0877ba1dc93632bb936ffb9da`。通过条件在验收期间未修改，依据摘要见[安全记录](task15-2-implementation-summary.json)。

## 版本、范围和冻结

手机提交`eb07d9ccba0c3bf6d7d24d37ed7716f4f74b034d`，精确树`4409b7cebe17a3d82d081becf27d5f03d1e0930f`。12项清单见安全记录：统一执行器、ApiClient、Agent普通HTTP、Application认证失效装配、ViewModel离页取消、4项测试及Maestro/透传代理/运行器。Application和ViewModel是实际认证与离页链路所需，不包含后续历史、RecyclerView或离线功能。默认索引原五项逐blob保留；ApiClient原诊断日志仅留工作树，未提交。

冻结导出`C:/fdz-build/.runtime/task15-2-submit`。首次树`d679e2c6d545ab8234210c560d5cab29e9060aef`完成构建和三个设备阶段后发现订单统计脚本误计空数组；退出冻结修正统计，重新冻结。两树`android-app`子树相同，最终APK SHA256=`D6EF89C440F190320AE70375C709F9B60EC53BBBB914D7D06DAC147B1978165E`不变。83项测试、隔离构建和筛选/详情设备证据可复用；变化的统计函数建立指定失败检查、修复检查，并以最终APK重新运行聊天及前后业务事实。

## 步骤结果

| 步骤 | 结果 | 实际动作、退出码和证据 |
|---|---|---|
| 15.2-S01 | 通过 | `red-r1`退出1，7例中4例在延迟响应头、响应体、GET首次失败后取消及旧筛选Call释放的指定断言失败；真实MockWebServer和OkHttp计数证明问题。聊天离页`page-red-r1`5例中1例指定失败，执行器4例通过。 |
| 15.2-S02 | 通过 | 执行器使用可取消挂起等待，取消挂接真实Call，响应在use内关闭；预取消不发请求，取消仍传播CancellationException。延迟头/体取消及bodyEnd、callEnd、dispatcher归零断言通过。 |
| 15.2-S03 | 通过 | GET最多2次，取消后不重试；POST/PATCH各1次。真实Application的当前401清身份、迟到旧401保留新登录、403/503不失效3例通过；AgentSessionExpiryTest4例通过。 |
| 15.2-S04 | 通过 | ApiClient和Agent普通HTTP复用执行器；SSE连接路径保持15.1独立生命周期。HttpAgentRepositoryTest11例、背压6例及相关ViewModel/会话/确认回归通过。 |
| 15.2-S05 | 通过 | 最终APK设备filter/detail/chat三场景均退出0，各延迟请求1、取消1、迟到交付0。新筛选展示实际门店；详情离页后无旧购买栏；聊天离页无“已回滚交易”。实际HTTP离页测试还验证返回只续接原会话、不重复POST。本人合成空订单账号前后均0订单/0券，摘要相同，无交易写入。 |
| 15.2-S06 | 通过 | 精确隔离构建`build-submit-r1`退出0，58任务全部执行，11套83项非ASR测试0失败/0错误/0跳过；lint0错误659警告。修正统计后的chat复验退出0、同APK，精确提交及原改动保留检查通过。 |

## 命令和证据

私有证据根`.runtime/advanced/task15-2-stage/`保留红灯XML、所有首次失败、修复和复验日志、冻结/源码/原索引摘要及`submit-results/`最终JUnit。构建命令使用既有Java17/Android SDK，debug业务地址固定真实Spring18080，所有单测加入`--init-script .runtime/advanced/asr-exclusion.init.gradle`；最终逐测试名核对无ASR/speech/voice用例。受控本地模型仅导入供编译，未录音或推理。

```powershell
# 在精确隔离android-app中，--tests逐项选择83项非ASR所在测试类。
.\gradlew.bat :app:testDebugUnitTest --tests '*ApiClientCancellationTest' --tests '*ApiClientIdentityTest' --tests '*ApiClientTest' --tests '*CoroutineCallExecutorTest' --tests '*AgentPageCancellationTest' --tests '*AgentSessionExpiryTest' --tests '*AgentStreamBackpressureTest' --tests '*AgentViewModelTest' --tests '*HttpAgentRepositoryTest' --tests '*Task5ChatStateTest' --tests '*Task5ConfirmationActionTest' --init-script D:/project/-Demo-master/.runtime/advanced/asr-exclusion.init.gradle :app:assembleDebug :app:lintDebug --max-workers=1 '-PdebugApiBaseUrl=http://10.0.2.2:18080/api/'
.\scripts\Run-AdvancedRequestCancellation.ps1 -ApkPath <最终APK> -FixturePath <私有既有合成账号> -EvidenceDirectory <私有目录>
```

设备`emulator-5560`，API36.1/x86_64/1080×2400/420dpi/60Hz。真实Spring18080、Agent18091及既有隔离数据库；代理18082仅延迟真实响应、不伪造业务行。最终通过ADB隧道接代理，运行器finally恢复全局代理`:0`并移除本次反向转发，只关闭自己启动的Python进程。凭据、订单正文和查询内容不进入安全摘要。

首次失败如实保留：green-r1的构造参数遮蔽导致编译失败，不算业务红灯；随后修正`this.client`。设备r1–r4的直接模拟器NAT代理新请求出现响应截断，私人临时诊断显示ProtocolException；宿主真实JVM同请求完整通过，改辅助传输为ADB隧道后r5三段通过，最终冻结APK三段再通过。没有由此断言NAT内部根因，也没有改产品错误映射绕过失败。诊断测试和Android日志不在最终提交。

验收统计首次将空数组包装成一项，报告不能据此写1笔订单。`order-facts-red-r1`退出1且触发指定“空订单必须0订单/0券”断言；修复使用显式JSON数组解析并剔除null券，green退出0。`maestro-submit-r2-chat`实际复验前后0/0，SHA均`4F53CDA18C2BAA0C0354BB5F9A3ECBE5ED12AB4D8E11BA873C2F11161202B945`。首次错误统计保留，未覆盖。

最终截图filter/detail来自`maestro-submit-r1`，chat来自`maestro-submit-r2-chat`，亲阅并对照已确认Figma UI01(63:2)、UI03(64:2)/UI06(64:225)的结构及导航，无新增重叠或不可点击。门店、套餐、图片及未知评分/距离来自当前后端；Figma示例文案不替代业务事实。

## 五轴结论

需求符合性：取消、有限重试、响应关闭、身份失效和离页语义通过。代码质量：共享内部执行器，公开API保持，中文注释覆盖取消竞争、错误/身份判断及测试目的；不混入未来功能。实际运行：三个最终APK场景及修正后的真实业务事实通过。源码可构建：精确Android子树隔离构建、83项测试通过，659项lint警告保留。适用性能：连接释放可靠性有实测证据，未进行arm64真机速度收益测量，不宣称性能达标。

Task14人工ASR/模型许可、Task15.0正式真机指标仍待办；按用户授权立即进入15.3。
