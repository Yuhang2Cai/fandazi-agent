# 秒杀购物券 C05 最终验收报告

日期：2026-10-29。范围：用户确认的 r1 交易规格、r3 仅用户端范围、13 个用户画板及必要交易后端；不含商家 App/Web、商家发布管理、真实支付渠道、自动退款到账和核销后台。本报告由同一主 Agent 按[项目级验收流程](../acceptance-workflow.md)完成开发、自测、冻结、修复、复验和证据选择。

## 结论

需求、代码、真实运行、精确源码构建和适用性能均达到冻结标准，30 个必需场景已有对应证据。最终 Phone/Spring 候选已精确提交为 `d95e8cdba995dc3bc982e148818e7704caa2b895`，Agent 契约与验收主体提交为 `12dbb6b990fd74cfacc51dfa4889ee85ab07e33f`。尚未合入任一 `master`、未推送、未部署。

例行旧 APK 清理已在用户明确要求后通过文件资源管理器完成：6 个被替代文件均移入回收站，原路径复查为不存在；恢复校验临时目录也已移入回收站。最终 C05 双 APK 的路径、大小和 SHA256 随后重新核对一致，因此 SK05.4 已闭合。当前只剩 SK05.5 的本次合并决策；尚未合入 `master`、未推送、未部署。

## 候选身份与冻结边界

- Phone/Spring 分支：`codex/feat-seckill-user`，基线 `afa44da6826c07b33a06ece4d3797082904aaa23`，候选提交 `d95e8cdba995dc3bc982e148818e7704caa2b895`。
- Agent 分支：`codex/seckill-spec-design`，基线 `74dd3915aa59d0d9ef795e988ae92c5808fa395c`，契约与验收主体提交 `12dbb6b990fd74cfacc51dfa4889ee85ab07e33f`；本次后续提交仅回写该身份，不改变产品、契约或验收标准。
- 隔离 Phone 快照：`D:/project/phone-agent/.runtime/seckill-c05/phone`。使用 `git -c core.quotepath=false ls-files` 对 2409 个跟踪文件逐一做 SHA256 比较，缺失 0、差异 0。
- C04 后端产品代码之后仅改变 Android 时钟、图片生命周期、设备性能测试和相应单元测试；后端运行类与资源未变。C04 的后端隔离构建、516 项适用测试和真实 MySQL 证据可按差异限定复用。
- 规格、计划、Figma 用户端入口和批准摘要保持原冻结预期；商家六屏及商家接口没有重新纳入。

## 本轮新增失败、诊断与修复

### 权威时钟锚点

首次真机 20 轮边界测量有 5 轮超过 1 秒，原始延迟为 `255, 114, 878, 1135, 232, 144, 270, 784, 1170, 1178, 198, 674, 1034, 936, 253, 859, 1026, 285, 96, 156 ms`，最大 1178 ms。证据保存在 `sk05-true-device/before-clock-anchor-fix/`，未删慢样本。

代理记录显示真实后端响应为 9—78 ms，问题来自 Android 把仓库请求前的本地会话续期等待也当成对称网络往返时间，并把一半等待加入服务器时间，造成约 600 ms 的虚假提前。先增加 `localPreRequestWaitCannotAdvanceServerTime` 指定红灯，再把锚点改为“响应接收时刻对应服务端 `serverTime`”；仍保留 20 秒异常请求跨度校验。该策略可能保守地稍晚显示开抢，但不会提前放行。

### 图片清理生命周期

首次帧测量在 Activity 销毁后调用 `Glide.with(image)`，触发生命周期异常。失败帧、操作及 instrumentation 输出均保存在真机证据根。新增 `SeckillImagesLifecycleTest` 在既有模拟器 5580 重现指定崩溃后，改为用 `applicationContext` 清理已经持有的目标；复验 1/1 通过，最终真机帧运行无崩溃。

### 验收驱动前置失败

两次未产生业务性能样本的驱动失败保留在 `setup-failure-before-clock-fix-suite/`：一次 APK 未显式注入本轮 13382 API 地址，一次 Activity 启动时序不满足驱动前置。修正后重新安装精确包并从测试状态触发启动，不把这两次前置失败计入 20 轮业务分母。

## 新运行证据

### 真机边界、帧与网络

证据根：`D:/project/phone-agent/.worktrees/codex/seckill-user/.runtime/acceptance/seckill-coupon/sk05-true-device/`。

- 开抢边界 20/20 通过，业务样本未重试、未删除。延迟为 `560, 282, 423, 381, 329, 251, 300, 184, 269, 135, 153, 336, 258, 220, 282, 202, 232, 343, 204, 197 ms`，最大 560 ms，低于 1000 ms 门槛。
- 帧操作 120 次，其中详情 60、门店列表 60；Android 最近帧缓冲取得 118 个完整帧，P95 8.51464 ms，最大 10.411534 ms，冻结帧（>700 ms）0。
- 真机侧独立连接网络健康样本 30 次全部不超过 200 ms；总耗时最大 51.781 ms、连接最大 2.583 ms。
- 汇总文件为 `true-device-performance-summary.json`，原始边界文件为 `seckill-boundary-01.json` 至 `20.json`，帧原始数据为 `seckill-true-device-framestats.txt`，输入分母为 `host-boundary-inputs.jsonl`。

### 精确 Android 源码回归

隔离快照在与提交树 2409/2409 文件一致后执行：

```text
gradlew :app:testDebugUnitTest :app:lintDebug :app:assembleDebug :app:assembleDebugAndroidTest \
  -PdebugApiBaseUrl=http://127.0.0.1:13382/api/ --no-daemon
```

首次命令在依赖解析前因隔离目录没有 `local.properties` 失败；设置本机 `ANDROID_HOME=C:/Users/caid0/AppData/Local/Android/Sdk` 后原命令退出 0。90 份测试 XML 共 471 项，失败 0、错误 0、跳过 0；lint 错误 0、警告 775；debug 应用包和测试包均构建成功。

- 应用 APK：`D:/project/phone-agent/.runtime/seckill-c05/phone/android-app/app/build/outputs/apk/debug/app-debug.apk`，238797451 字节，SHA256 `187A2B5954D12EA5865F2A213CA129082FEA4FF371BEA73C7145B5E8FBEA1BF9`。
- 测试 APK：`D:/project/phone-agent/.runtime/seckill-c05/phone/android-app/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk`，574747 字节，SHA256 `3D5CC3FE39E8A200AD16FE93611B17049CDFCB17849036E3118BE6300E07EFD5`。
- 构建配置核对为 `http://127.0.0.1:13382/api/`；未用旧 APK 证明最终源码。

### Agent 契约回归

首次运行在 pytest 收集前因 Windows GBK 读取 `pytest.ini` 失败，不计测试失败。设置 `PYTHONUTF8=1` 后执行秒杀工具契约、跨仓契约和 Spring 工具客户端 3 个文件，共 94 项通过，耗时 21.58 秒。运行时只提供 Phone 项目根，不写入凭据。

## 有限复用证据

- C04 后端边界 4 类 42 项新运行通过；适用后端集合 516 项通过、15 项条件跳过，不描述为单次全量。
- 固定 1/20/50 并发各 3 批，共 900 个不同用户/900 请求；每批 50 成功、50 库存拒绝、技术错误 0，最大批 P95 751.3694 ms、P99 778.2033 ms。
- 100 笔积压首次 5 秒剩 14 笔的失败保留；修复后 2.244 秒全部关闭，进程健康恢复后 1.526 秒关闭，逐账一致。
- 真实 300 秒支付超时、最后库存释放、另一用户再抢、支付/关闭竞态、提交前后进程崩溃、51 表备份排空及恢复均来自 C01—C04 已冻结证据；相关后端运行类与资源在 C05 未改变。
- 13 个用户状态页、1.3 倍字体滚动、慢网/离线/归零、真实会话 401、账号隔离和未知创建结果原键恢复使用 C03 对应 APK 的新运行证据；C05 只改时钟锚点和图片清理，真机边界与帧已对受影响部分重新运行。

## 真机恢复与释放

- 原应用 APK 已恢复，设备侧 SHA256 与备份一致：`47EB4D5482A5D9F56EF9F6744B93056B8CCF95A2E4948FA0AFED7331AF694737`。
- 原应用数据归档 SHA256 为 `D6E6B0B8CD5B15302E5A5CE3F8A38BDAD463E85D54F25B9DDBECC805B7BA4DDD`；6 个数据文件逐一核对，差异 0。
- 测试包 `com.fandazi.app.test` 已卸载；仅移除本任务 `adb reverse tcp:13382`，保留其他任务的 `gnirehtet31416`、`tcp:18130`、`tcp:18132`，未触碰 `com.fandazi.app.performance`。
- 活动夹具恢复原开始/结束/状态并保存 `restored-activity.json`。真机释放后已立即通知评测体系会话 `01a18110-4285-71d2-8147-b190da5bee1c` 可接管使用。
- 验收结束后只停止经命令行核对属于本任务的故障代理 PID 85284 和 Spring PID 57956；13381、13382、13384 均不再监听。未停止其他任务进程，未操作 Docker。

## APK 清理记录

C03 已实际删除 61 份旧/重复 APK，共 273370382 字节。本轮盘点时 D 盘可用空间为 77130174464 字节，早先构建与清理尝试后读取为 77131386880 字节。用户随后明确要求由 Agent 手动清理，以下 6 个已被最终 C05 包替代的 APK 共 1193396193 字节，均通过文件资源管理器移入回收站：

1. `D:/project/phone-agent/.runtime/seckill-c03/phone/android-app/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk`
2. `D:/project/phone-agent/.runtime/seckill-c03/phone/android-app/app/build/outputs/apk/debug/app-debug.apk`
3. `D:/project/phone-agent/.runtime/seckill-c04/phone/android-app/app/build/outputs/apk/debug/app-debug.apk`
4. `D:/project/phone-agent/.worktrees/codex/seckill-user/.runtime/acceptance/seckill-coupon/sk04/original-device-app.apk`
5. `D:/project/phone-agent/.worktrees/codex/seckill-user/.runtime/acceptance/seckill-coupon/sk05-true-device/candidate-device-app.apk`
6. `D:/project/phone-agent/.worktrees/codex/seckill-user/.runtime/acceptance/seckill-coupon/sk05-true-device/original-phone-app.apk`

清理后逐项执行 `Test-Path`，上述 6 个原路径存在数为 0；系统临时目录 `C:/Users/caid0/AppData/Local/Temp/seckill-restore-verify-20261029` 也已移入回收站并复查不存在。最终仅保留上文 C05 应用包和测试包，复核大小分别为 238797451 和 574747 字节，SHA256 与候选身份一致。清理后审计时 D 盘可用空间为 75666980864 字节；由于回收站未清空且主机有其他会话并发使用磁盘，不把该值与早先读数的变化归因于本次清理。为避免永久删除回收站中的无关用户文件，本轮没有清空回收站；本次 6 个 APK 和临时目录仍可恢复。

## 五维结论与遗留项

1. 需求符合性：仅用户端秒杀、到点按钮自动变为“立即抢购”、点击购买、5 分钟支付超时释放、库存与个人额度回滚均符合；没有商家端实现。
2. 代码质量：并发、幂等、截止、恢复、时钟和生命周期问题均有指定失败与修复复验；`git diff --check` 通过。现有 lint 775 个警告未增加阻塞错误。
3. 实际运行：真实 MySQL、真实 300 秒、进程故障、备份、900 请求、真实模型/工具、模拟器界面和真机性能均已覆盖；所有首次失败保留。
4. 源码可构建性：Phone 提交树与隔离快照 2409 个文件一致，Android 全量/lint/双 APK 构建退出 0；后端运行源码沿 C04 精确隔离构建限定复用；Agent 94 项新运行通过。
5. 性能：后端矩阵、100 积压、真机 20 轮边界和 120 次帧操作全部达到冻结门槛，结论只适用于本次固定设备、数据、缓存与编译条件。

保留限制：真实模型组合只证明协议 2.0/工具 1.1，不冒充 2.2/2.3 在线运行；退款只到 `REQUESTED`，不声称自动到账；没有真实支付渠道或核销后台；15 项条件跳过与 lint 警告保留。SK05.4 已闭合，SK05.5 仍等待用户对本次合并的明确决定。
