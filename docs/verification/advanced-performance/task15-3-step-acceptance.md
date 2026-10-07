# Task15.3 后台JSON解析按步骤验收

2026-10-04，同一主Agent开发、自测、冻结、验收和精确提交。依据Oct3规格6.5与计划5.5，通过条件未在验收期间修改；依据及九项源码摘要见[安全记录](task15-3-implementation-summary.json)。

手机前置`eb07d9ccba0c3bf6d7d24d37ed7716f4f74b034d`，本仓前置`c43031d`。正式提交`1531816aba3937088edc689b88debde0329b480f`，源码树`b2aad8249b8ef8b6cc24795d9c7fde8a9fccf484`。本Task九项：目录、券订单及实际套餐仓库；目录/券既有回归、解析调度回归、真实解析设备测试；只读Maestro与运行器。必要依赖来自15.2已有ApiClient、Glide、Gson和Android测试入口，未增加库、私人缓存或后续业务。三仓库开工无dirty，默认索引原五项逐blob保留，ApiClient原日志摘要保持。没有重复迁移Agent已在后台的解析。

## 步骤与实际证据

| 步骤 | 结果 | 验收动作、退出码与关键输出 |
|---|---|---|
| 15.3-S01 | 通过 | 实际HTTP/Gson的30/100/500条目录及取消测试。red-r1退出1、4例中取消指定失败；线程名追加协程编号令首版观察断言漏识别，修正前缀判断后red-r2退出1、4例均在指定断言失败：原DTO仍在fixture-ui线程，取消后仍转换500条。UUID/缺字段/跨店、金额及归属反例最终通过。 |
| 15.3-S02 | 通过 | 三仓库可注入后台dispatcher，目录/嵌套套餐直接消费JsonObject，保留字符串解析公共入口。定向用例核对全部顺序、公开身份、可空事实、金额及资格；注入固定解析线程的券/套餐30/100/500三档共6次转换通过。静态引用核对去除目录toString→parse及嵌套重复序列化，原业务校验保持。 |
| 15.3-S03 | 通过 | 500条转换首条取消后仅转换1条，CancellationException传播且无空成功。订单与嵌套券逐项检查取消；目录必需字段/UUID/套餐归属、券整数分/状态/订单身份/分摊守恒及错误文案保留。HttpAgentRepositoryTest11例通过，Agent源码未改。 |
| 15.3-S04 | 实现、线程和源码验收通过；正式真机性能受阻 | 精确隔离树87构建任务全部执行退出0，7套39非ASR测试0失败/错误/跳过，lint0错误659警告。最终APK设备测量1例通过，30/100/500各5样本，21个Perfetto目录解析区间全部非主线程。最终APK目录20轮Tab、真实订单/券两段Maestro均退出0；前后1订单/3券及摘要一致。原版相同测试的15样本全部在主线程。数据只作模拟器单批开发参考，不宣称三批正式性能或20%目标达标；按规格6.12继续已授权后续实现。 |

最终debug APK SHA256=`2330263D1A12F05C87BFB785ABFAFA0C60422920DE37A3F669A002040E84A281`。开发APK`B18FAE...4035F6`与最终精确树APK摘要不同，所以最终设备测量、Perfetto及完整UI全部重新运行，未沿用开发APK结果作为最终通过证据。

## 命令和运行环境

私有证据根`.runtime/advanced/task15-3-stage/`保留red-r1/r2、全部构建/修复日志、冻结记录、原暂存blob、submit-results七套XML、前后原始采样、trace及逐屏截图。精确导出`C:/fdz-build/.runtime/task15-3-submit`，受控本地模型仅导入用于构建，不推理、不录音。固定Java17、API36.1/x86_64模拟器emulator-5560、1080×2400/420dpi/60Hz，真实Spring18080及原隔离数据库不变。

```powershell
# 精确隔离android-app，只执行指定非ASR类；排除脚本再逐XML测试名核对。
.\gradlew.bat :app:testDebugUnitTest --tests '*RepositoryParsingDispatcherTest' --tests '*CatalogRepositoryTest' --tests '*VoucherRepositoryTest' --tests '*GroupBuyingRepositoryTest' --tests '*ApiClientCancellationTest' --tests '*ApiClientIdentityTest' --tests '*HttpAgentRepositoryTest' --init-script D:/project/-Demo-master/.runtime/advanced/asr-exclusion.init.gradle :app:assembleDebug :app:assembleDebugAndroidTest :app:lintDebug --max-workers=1 '-PdebugApiBaseUrl=http://10.0.2.2:18080/api/'
# 设备只限定普通解析类，不能使用未限定的全量语音设备入口。
adb -s emulator-5560 shell am instrument -w -r -e class com.fandazi.app.feature.store.RepositoryParsingDeviceTest -e expectedBackground true com.fandazi.app.test/androidx.test.runner.AndroidJUnitRunner
python scripts/Run-AdvancedParsingRead.py --apk <最新APK> --fixture <私有现有合成账号> --evidence <私有目录>
```

设备测试内只读本进程合成HTTP服务提供同形状的30/100/500载荷；界面仍用真实Spring数据，不把测量夹具作为产品业务。前置基线从15.2精确提交另导出，仅加入同一设备测试，未修改旧验收快照。两版均两次预热后取5次；记录请求总时延及ART进程分配，包含网络、调度和观察器成本，不能称纯解析耗时。完整中位数及原始证据路径见安全记录；正式arm64、三独立批次及全指标仍未满足，不能用这些数字确认性能目标。

最终Perfetto配置只采应用trace和调度，无音频/响应正文。使用已有AndroidX Benchmark1.3.4内x86_64处理器查询slice→thread_track→thread→process；21个fdz.parse.catalog区间在3个DefaultDispatch线程，线程TID均不同于进程PID，main_slices=0。保留完整trace和查询，未凭方法名或代码位置猜线程。

## 首次失败、复验和界面核对

准备基线首次archive包含不存在的旧脚本路径而退出，去除该路径后导出成功；这是命令错误，不算业务红灯。Perfetto首次配置在/data/local/tmp被拒读取，按实际错误改/data/misc/perfetto-configs，重新采集成功。订单Maestro首轮未显式传非MAESTRO前缀资源ID导致选择器字面量不匹配，修正-e传入现有合成公开身份，订单段复验通过。精确清单首次检查发现套餐源码末尾额外空行，去除后重新固定树并全量执行本Task隔离构建。所有失败保留；未更改产品预期消除失败。

最终截图目录`maestro-submit-r1/catalog/2026-10-04_210904/`、订单`orders/2026-10-04_211128/`已逐屏亲阅。对照确认Figma目录UI01及订单UI10(31:2)、UI11(31:43)、UI12(31:70)结构；当前待支付订单显示待支付100.01元、数量3，详情与券均无付款记录，符合实时后端事实。核销沿现行延期契约显示“核销暂未开放”，没有出示核销码操作；未将基础Figma的演示付款/核销文案或金额当业务事实。无本Task新增重叠、不可点击或串资源。

## 五轴结论

需求符合性：后台解析、节点复用、取消、字段/身份/金额/归属及原错误映射通过。代码质量：改动集中真实仓库，中文说明覆盖线程边界、逐项取消、异常传播和测试目的；无需Application额外装配，默认后台参数兼容既有调用。实际运行：39项非ASR、最终设备测试和两段真实只读UI通过，交易事实不变。源码可构建：最终精确树隔离87任务通过，659lint警告保留。适用性能：主线程迁移有真实trace证据，模拟器分配/时延仅开发参考，正式真机性能受阻。

Task14人工ASR/模型许可和Task15.0正式性能仍待办，按授权立即继续Task15.4。
