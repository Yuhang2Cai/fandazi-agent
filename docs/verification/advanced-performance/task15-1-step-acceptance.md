# Task15.1 SSE可靠交付按步骤验收

2026-10-04，同一主Agent开发、自测、冻结、验收、修复和精确提交。依据Oct3规格6.3及计划5.3；冻结依据的SHA在[安全摘要](task15-1-implementation-summary.json)中，验收未修改通过条件。

## 版本和写集

手机前置`0ab7ca31ef287f3f813b2452d494ca0bac869238`，本仓前置`fcca0e5156f1465e3501b95f16e3f64b668b0994`。本Task四项：`AgentRepository.kt`、`AgentStreamBackpressureTest.kt`、`maestro/advanced-15-sse-delivery.yaml`、`scripts/Run-AdvancedSseDelivery.ps1`。四项目标在开工前无原dirty；没有修改AgentViewModel、布局、ASR或未来历史/RecyclerView功能。已有MockWebServer及`group-buying-05-login.yaml`是必要依赖，来自前置提交。

手机精确提交`bb34ad5a6733c3c7dc3648ab7da1c7083f70c426`，树`9bb4bc9b8faab52a10c5e400ae8fa46c47274b94`。独立索引仅四项，默认索引原五项逐Git blob保持一致，其他原改动未纳入。隔离导出`C:/fdz-build/.runtime/task15-1-submit`；按既有导入入口补受控本地模型仅供编译，未推理。

最新debug APK SHA256=`C9727435AEEB1346ABBA496A68048BC9CA9DD873277D5FC0F963A30967720CFA`。开发候选和精确树隔离APK实际SHA完全一致；因此可复用同APK的进度/错误/重试阶段。注销选择器修复仅改变Maestro脚本，退出旧冻结重新固定树，确认/注销重新运行；Android源码和规格依据未变化。

## 步骤结果

| 步骤 | 结果 | 实际动作、退出码和通过证据 |
|---|---|---|
| 15.1-S01 | 通过 | 真实OkHttp/MockWebServer1000事件，16槽，首条后停消费300ms。`red-r2.log`退出1，6例中4个指定业务断言失败：两处仅交付17/1000，SSE行id7被JSON999覆盖，缺行id时错误使用999。首次`red-r1`是测试访问私有异常类导致编译失败，不算业务红灯；已保留。 |
| 15.1-S02 | 通过 | 有界`callbackFlow`中使用可挂起`send`，成功交付后推进连接游标；空行和EOF兼容路径一致。新增6例最终全通过；1000事件顺序1–1000且最后completed，取消满队列后消费仅1条，活动Call取消且运行Call数归零。无丢弃、合并或无界队列。 |
| 15.1-S03 | 通过 | HttpAgentRepositoryTest11例、AgentSessionExpiryTest4例及新增预算/游标场景通过；503请求恰3次停连，403追加1次停连。SSE行id7对应续接头7，JSON sequence99保持协议字段；缺行id继续头0。401按实际请求凭据回调，迟到旧401不注销新身份。 |
| 15.1-S04 | 通过 | 满队列取消和400→401续接真实连接测试全通过，续接头0/400，结果完整1000。AgentViewModelTest25例覆盖双通道/旧结果，Task5ChatStateTest10例及Task5ConfirmationActionTest9例覆盖换账号清理和迟到确认回调。最新APK注销→登录页→游客→聊天门槛，旧取消消息/确认/错误不残留；旧Call释放有真实连接证据。 |
| 15.1-S05 | 通过 | 精确树`build-submit-r1`退出0，58任务全部执行；脚本修复重新冻结后`build-submit-r2`退出0，65例/0失败/0错误/0跳过，lint0错误659警告。真实Maestro进度、完成、错误、恢复重试、准备确认并明确取消、注销6阶段均退出0；实际截图亲阅。精确提交及原暂存核对通过。 |

## 命令、失败与复验

私有证据根`.runtime/advanced/task15-1-stage/`，包含红灯XML、冻结记录、源码摘要、原暂存blob、构建日志及`submit-results/`最终6套JUnit XML。命令入口：

```powershell
# 精确隔离android-app；每组只执行指定非ASR类，排除脚本确保历史语音桩不混入。
.\gradlew.bat :app:testDebugUnitTest --tests '*AgentStreamBackpressureTest' --tests '*HttpAgentRepositoryTest' --tests '*AgentSessionExpiryTest' --tests '*AgentViewModelTest' --tests '*Task5ChatStateTest' --tests '*Task5ConfirmationActionTest' --init-script D:/project/-Demo-master/.runtime/advanced/asr-exclusion.init.gradle :app:assembleDebug :app:lintDebug --max-workers=1 '-PdebugApiBaseUrl=http://10.0.2.2:18080/api/'
# 私有夹具路径、APK及证据目录通过参数注入；原始Maestro日志不公开。
.\scripts\Run-AdvancedSseDelivery.ps1 -ApkPath <最新APK> -FixturePath <既有隔离夹具> -EvidenceDirectory <私有目录>
```

设备固定`emulator-5560`、API36.1/x86_64/1080×2400/60Hz；真实Spring18080和Agent18091，13307/13308隔离库。仅暂停/停止具名Agent，finally恢复运行且不暂停；健康入口实际是`/internal/v1/health`。没有读取容器内部令牌，也没有使用回放数据冒充真实业务。

首轮UI失败保留：r1进度误等固定“正在为你处理”，根据实际资源与已确认Figma改为进度标题和进行中；r2三阶段通过但runner误查`/health`导致恢复误超时，修正真实健康路径；r3重试通过，原名refundable的旧账号已无可退券，后端读资格改选现有合成账号；r4确认取消通过，注销误等我的页入口；r5在已注销页重跑依赖登录态的注销段失败，不算复验通过；修正正式导航后r6确认和注销均通过。上述问题均为验收脚本/夹具问题，不篡改产品预期来消除失败。

分段通过证据：r2的progress/terminal/error，r3的retry，r6的confirmation/logout，各目录`safe-result.json`记录退出0及同一APK摘要。r6确认金额来自真实后端，确认凭据不展示，终态无进行中；仅取消，未点击退款确认。前后只读本人订单事实：7个既有测试账号订单数和可退款券数均一致，可退款账号仍有1张，未创建/退款订单。

开发首轮范围过宽，误运行1个历史`asrResultRefillsComposerWithoutSending`草稿桩；没有运行迁移录音、JNI推理或语音设备验收。已向用户说明，后续加入排除脚本，最终65项XML核对无ASR/speech/voice用例。ASR人工验证仍未运行，不将此桩称ASR验证。

## 结论与边界

需求符合性：本Task可靠交付、顺序、取消、身份和确认语义通过。代码质量：改动集中在真实仓库背压/数据库身份，中文注释覆盖交付顺序、取消竞争、身份区别及测试意图；没有未来功能混入。

实际运行：6个设备阶段均通过，截图与已确认Figma15B/15C/15H/15I对应结构核对，无本Task新增重叠/不可点击；业务进度和退款摘要使用后端当前文案。既有聊天布局整体重构与滚动问题留15.6，不在此项假称已升级。源码可构建：精确树隔离构建及65测试通过；lint659警告如实保留。

适用性能：这是可靠性修复，不依赖20%速度收益；没有宣称真机性能达标。Task14人工ASR和模型许可、Task15.0正式真机测量继续待办，不阻断按授权进入15.2。
