# 秒杀分支整合活动 master 更新验收

日期：2026-10-29。范围：把活动中心已经进入本地 `master` 的更新整合到两个秒杀功能分支，解决真实冲突并复验共享导航、网络、安全规则、迁移和 Android 构建。本轮不把秒杀分支反向合入 `master`，不推送、不部署；SK05.5 仍须用户对该次合并另行明确同意。

## 候选身份

- Agent：整合前 `3d188567e4d9759ec454f22b82f6a77b8369ef6f`，本地 `master` 为 `1846d021191ce1520847abdfd3b5fca9137c21be`；整合提交为 `5345de9ea78612cf6927a3f6dcd3c8bc176003f5`，`master` 是该提交祖先，工作区干净。
- Phone/Spring：整合前 `d95e8cdba995dc3bc982e148818e7704caa2b895`，本地 `master` 为 `1b8f533a9c0f60ce5dfff05eb19c1d01436a3863`；整合提交为 `5158eb632ea6549ca5f9616bb0ba703c16ecfe72`，`master` 是该提交祖先，工作区干净。
- Agent 冲突仅在 `.gitattributes` 和 `docs/TODO.md`：分别并列保留秒杀/活动冻结换行规则及两套历史进度，不修改冻结规格正文。
- Phone/Spring 冲突在 `SecurityConfiguration.java`：并列保留匿名秒杀详情单层路径和匿名活动任务定义列表；秒杀资格、活动实例、金币和写入继续要求认证。

## 首次失败、根因与修复

| 阶段 | 首次结果 | 根因 | 修复与复验 |
|---|---|---|---|
| Agent 契约命令 | Windows Store 占位 `python.exe` 未进入测试 | 非登录终端的命令解析顺序早于真实 Anaconda | 显式使用 `C:/Users/caid0/anaconda3/python.exe` 并设置 UTF-8；精确 Phone 候选下 94 项通过。 |
| Spring 定向 19 项 | 13 项通过、6 项上下文错误 | 活动和秒杀独立分支都占用 Flyway `V2026102801` | 保留已进入 master 的活动 `2801`，将尚未合 master 的 6 个秒杀迁移等序顺延至 `2802—2807`；空库连续应用 38 个迁移，原 19 项全部通过。 |
| Android 首轮配置 | 未进入编译 | 工作树无 `local.properties` 且命令未显式提供 SDK | 仅在命令中设置 `ANDROID_HOME/ANDROID_SDK_ROOT`，不提交机器路径。 |
| Android 全量首次 | 483 项中 481 通过、2 失败 | 活动测试仍按合并前两字段 `ApiError.Http` 全等，未接受秒杀新增的稳定 `reasonCode` | 保持生产网络行为不变，只更新两条测试预期；定向网络测试及 483 项全量复验通过。 |

## 本轮新运行证据

| 范围 | 命令/动作 | 实际结果 |
|---|---|---|
| Agent 跨仓契约 | `pytest test_seckill_tool_contract + test_cross_repo_contracts + test_spring_tool_client`，权威根指向 Phone `5158eb6` 的精确工作树 | 94 通过，0 失败/错误/跳过。 |
| RN 活动模块 | `npm ci`、`npm run typecheck`、`npm test -- --runInBand` | 锁文件安装 662 个依赖；类型检查通过；2 套 10 项测试通过。 |
| Spring 迁移/安全/活动/秒杀 | `mvn clean -Dtest=SecurityErrorDispatchTest,SeckillCatalogTest,SeckillHttpBoundaryTest,ActivityAdmissionTest,ActivityRulesTest test`，随后新增精确安全规则断言复验 | 空 H2 连续应用 38 个唯一迁移；业务定向 13 项与安全切片 8 项均通过。匿名两条精确目录路径放行，两个私有子路径返回 401。 |
| Spring 打包 | `mvn -DskipTests package` | 退出 0；JAR 68444747 字节，SHA256 `1165AFD1BD5805C219AB103D3B6B4942439FEA7A2CB7441CB1EBD641B3AFD0D2`，包内含活动 `2801` 及秒杀 `2802—2807` 七个迁移。 |
| Android 全量与构建 | `:app:testDebugUnitTest :app:lintDebug :app:assembleDebug :app:assembleDebugAndroidTest` | 483 项通过；lint 0 错误、783 警告；应用和测试 APK 均构建成功。 |
| 共享设备导航 | 既有 `emulator-5580` 安装精确双包，运行 `TopLevelNavigationDeviceTest`、`ActivityLifecycleDeviceTest`、`SeckillImagesLifecycleTest` | 3 项分别通过；五 Tab 20 轮返回栈有界，活动宿主重建/异常重试成功，秒杀图片销毁清理无崩溃。证据为 Phone `.runtime/acceptance/seckill-master-update-integration/tab-navigation.json`。 |

## APK 与资源清理

- 当前应用 APK：`D:/project/phone-agent/.worktrees/codex/seckill-user/android-app/app/build/outputs/apk/debug/app-debug.apk`，372159191 字节，SHA256 `1C9E1CE59FF2401772E64D4968138C2FEBA85A96078C0782C928A3B2F2760393`。
- 当前测试 APK：`D:/project/phone-agent/.worktrees/codex/seckill-user/android-app/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk`，582273 字节，SHA256 `D7881AC1CF038FA7383FA5D485A3191DBA2B14553D479A8E9245152C17E3A2DF`。
- 上一 C05 应用/测试包在哈希核对后移入回收站，共 2 份、239372198 字节；D 盘可用空间前后均为 71993925632 字节，因为未清空回收站，不宣称已经回收物理空间。
- 模拟器测试包 `com.fandazi.app.test` 已卸载，当前业务包保留；真机未操作，没有新增或克隆 AVD。

## 结论

活动 master 与秒杀分支已完成双仓整合；共享导航、网络、安全配置和迁移冲突均已修复并取得新运行证据，Android 合并候选可构建且设备定向通过。原秒杀功能、质量和性能结论的业务输入未因本轮整合重写；本轮只对实际受影响的共享节点重新验收。当前唯一未执行项仍是 SK05.5：是否把这两个已整合分支合入各自 `master`。
