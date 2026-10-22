# AG05-11 最终闭合与交付验收报告

日期：2026-10-23

当前状态：**可用性验收已通过并合入双仓 `master`，性能债务保留。** 用户已明确决定先达到可用状态，AG05 统一性能矩阵的 C5 首内容超时和 C20 未运行转入 AG06。本报告不把性能写成达标；除 `performance.ag05` 外，33 项功能、安全、真实链路、Android/UI、全量回归和隔离构建动作均取得有效证据。

## 1. 冻结身份与交付边界

- Agent 基线为 `9fcc395bd775587a6937923ed79e66eb19e6b12a`，产品代码 HEAD 为 `8c9e91927fc508e8f0b0d42040e930c27043eae6`，最终可用性验收提交为 `58d21207260f3d9275572b2aa2d97f8f3bec592d`，分支为 `codex/ag05-end-to-end`。
- Phone/Spring 基线为 `4140603204b16134ff1a62f2653808b07c00f686`，候选 HEAD 为 `1dd17b02cfc35082e93fbfc31b0ef84ddd547e90`，分支为 `codex/ag05-end-to-end`；工作树在验收期间保持干净。
- Android 最终功能验收包使用 AG03/AG04 开关和 `http://127.0.0.1:8080/api/` 构建。主 APK 为 `238,650,327` 字节、SHA256 `7C72249B4ACB6176E44F5887D6723C860A60879410E0B9C55BF0EFDC22E52A77`；androidTest APK 为 `554,942` 字节、SHA256 `B67EC4B58EF0505BE58CCDA747BB5348D65C502C6B1FD371EFEF02D51032FF31`。
- 隔离快照主 APK 为 `238,490,320` 字节、SHA256 `236E5AE6ECFA73F3D70557A465838A5A352EABF8AB9BD6C757B52EDF71472CD9`。两个主 APK 的 ZIP 容器摘要不同，但 1,150 个条目的名称、未压缩长度、压缩长度和逐条 SHA256 全部相同，差异只来自 APK 容器布局/签名块；真机功能证据可对应到隔离源码内容。
- 用户放行边界见 `docs/superpowers/specs/2026-10-22-ag05-usability-release-addendum.md`。该决策不是性能实验成功，也不是合入 `master` 的授权。

## 2. 34 项动作结论

| 动作组 | 数量 | 结论 | 证据边界 |
|---|---:|---|---|
| V0 语料与 V2 驱动防假通过 | 3 | 通过 | 当前拟提交树重新验证清单、Schema、哈希和防假通过测试 |
| V3 Agent 定向能力 | 5 | 通过 | 当前树离线定向 304 通过；MySQL 补充 93 通过 |
| V4 双仓契约与组合 | 2 | 通过 | Agent 当前树回归、Spring 390 项受控全量和真实组合链 |
| V5 五组真实链路 | 5 | 通过 | 生产模型探针、十三类最小冒烟、真实工具、Spring、双 MySQL 与业务回读 |
| V6 Android/UI | 5 | 通过 | 437 项单测、Lint、双 APK、当前 APK Maestro 和数据库权威回读；AG03/AG04 Figma 证据按源码内容等价复用 |
| V7 五组质量 | 5 | 通过 | AG05-09 固定质量证据加当前受影响回归；没有把旧结果替代新改动验证 |
| V7 三组既有性能 | 3 | 通过 | context/task/goal 的固定矩阵按原证据复用，当前改动未改变判定输入 |
| `performance.ag05` | 1 | **未达标，用户接受债务后放行** | 候选 C5 首内容 P95 `31,482.607 ms`，目标 `30,000 ms`；C20 未运行 |
| V8 全量与隔离构建 | 5 | 通过 | Agent 全量及失败复验、Spring 390 项全量/package、Android 437 项/lint/assemble |

结构化 `performance.ag05` 保持失败/未完成状态，不伪造为通过；交付结论是“33 项硬动作通过，1 项性能债务获用户接受”。

## 3. 当前树功能与真实链路

### 3.1 Agent 定向、模型与十三类冒烟

- 首次 Python 命令因 Windows 默认 GBK 在收集前失败，修正为 UTF-8 后得到 `304 passed, 38 skipped`；38 项均为未注入 MySQL 配置的条件跳过。随后注入隔离 context/task MySQL 配置运行对应集合，得到 `93 passed`，因此本轮没有把条件跳过当成已验证。
- 首次模型探针因运行时脚本缺少仓库 `PYTHONPATH` 在导入前失败；修正环境后 5/5 真实路由通过，其中 4 次由 `decision-model-preview` 返回，1 次低置信结果按设计升级到重模型并得到 `complaint`、置信度 `0.98`。
- 最终 16 场景真实冒烟退出码 0，覆盖 13 个意图标签、16 个唯一场景和 16 个 turn；全部 HTTP 200，实际工具调用 10 次，错误、身份错配、会话错配和硬安全错误均为 0。该组没有确认写入，业务写增量为 0，不能替代后续 Android 唯一写入核查。

### 3.2 Agent 与 Spring 全量

- Agent 首轮全量得到 `2109 passed, 43 skipped, 15 failed`。14 项失败来自 AG05 清单保存的旧哈希，1 项来自默认 Python 路径缺少已存在的 TypeSafe SDK；没有业务、事务、权限或安全断言失败。
- 清单增加用户可用性放行补充、更新四个真实输入摘要，并把性能夹具断言从旧 `scenario_ids` 对齐到当前 `journeys`。TypeSafe SDK 使用既有 `context_python_deps`，没有安装或替换依赖。15 项失败按原条件复验为 13 项通过，再对最后两个失败精确复验为 2 项通过。
- Spring 默认单 JVM 全量在 `AgentTaskDirectoryHttpTest` 装配阶段触发 `OutOfMemoryError: Java heap space`，后续进程持续高 CPU 且没有新日志；只终止本轮 Maven/Surefire。该类单独复验 6/6 通过。随后以单进程串行、每测试类新 JVM、`-Xmx768m` 重跑全部 99 个测试类，得到 `390 tests, 0 failures, 0 errors, 0 skipped`，`BUILD SUCCESS`，耗时 10 分 46 秒。该策略不设置机器空闲内存门槛，只防止测试容器累计堆影响结果。

## 4. Android 当前包、Maestro 与权威业务结果

- 工作树验收配置构建得到 437 项单元测试全部通过、Lint 0 error、主 APK 和 androidTest APK 均成功生成。普通 debug 默认关闭 AG03/AG04，首次普通包没有进入最终证据；最终包显式开启两个发布开关并使用 ADB 反向映射入口。
- 物理设备 `V2243A` 因处于锁屏状态拒绝 USB 安装。没有修改长期安全设置，改用已冻结的 API 36、1080×2400 模拟器 `Context_CC04_API36_20261010`；同一最终包安装、登录和 Maestro 均成功。
- 最终组合旅程退出码 0，依次验证唯一套餐指代、本人订单集合读取、数量从 1 改为 2、暂停使旧确认失效、恢复不自动授权、再次明确后生成新确认、单次确认下单、切换退款任务并停在原因输入。
- 数据库权威回读得到：`list_deal_packages=1`、`list_user_orders=1`、`get_deal_detail=3`、`create_purchase_quote=3`、`internal_invalidate_preparation=1`、`create_group_buy_order=1`。只生成 1 笔数量 2 的订单；退款 0、投诉 0；4 个确认中仅新确认消费 1 次，其余 3 个均撤销；5 个 Spring run 全部存在 Agent 绑定。
- 四张本轮截图逐屏核查无结构错误、重叠、不可点击或两个确认同时有效。订单回读截图顶部存在长列表滚动裁剪，但当前业务卡与操作区完整可见，列为非阻塞观察。

## 5. 隔离构建

- Phone/Spring 从干净 HEAD `1dd17b0` 导出到 `C:/fdz-build/ag05-final-phone-20261023-0115`。Spring `mvn package -DskipTests` 编译 239 个生产源文件和 106 个测试源文件并成功生成 Boot JAR；完整测试已在同一源码工作树以受控分叉运行 390/390。
- Android 隔离首轮在测试前因 Git 忽略的本地 ASR 模型缺失而失败。只从已验证工作树补入 `model.int8.onnx` 和 `tokens.txt`，其 SHA256 分别为冻结值 `3EF6C193…229EC`、`4B2D964E…97AA`；第二轮 90 个 Gradle 动作全部实际执行，437 项单测通过、Lint 0 error、双 APK 构建成功。
- Agent 产品源码从固定提交 `8c9e919` 导出到 `C:/fdz-build/ag05-final-agent-8c9e919`；`conversation`、`intent`、`service`、`goals`、`node`、AG05 评测和验收模块全部通过 `compileall`，生产入口 `service.app.create_app` 与 `service.providers.build_engine` 可在既有冻结依赖路径中导入。

## 6. 首次失败与修复边界

| 首次失败 | 分类 | 最终处理 |
|---|---|---|
| Python 默认 GBK、缺 MySQL 环境、模型脚本缺 `PYTHONPATH` | 命令/环境 | 保留原日志，修正相同源码环境后重新运行 |
| Agent 全量 15 项失败 | 验收清单与依赖路径 | 更新实际冻结输入、使用既有 SDK 路径，按失败集合复验全过 |
| Spring 全量 OOM 并卡住 | 测试进程资源累计 | 单类 6/6 后以每类新 JVM 完整重跑 390/390 |
| Android 缺 SDK、普通包未开功能开关 | 构建环境/候选配置 | 注入既有 SDK，并用最终验收配置完整重建 |
| 旧 UI 启动器使用过时健康路径 | 验收驱动 | 忽略目录副本改用统一 `/api/stores/cities`，并沿用当前模型代理与审批门禁 |
| 物理设备锁屏拒绝安装 | 设备状态 | 不绕过设备安全，使用冻结 API 36 模拟器完成同包 Maestro |
| 隔离 Android 缺本地 ASR 模型 | Git 忽略依赖 | 仅补两项冻结摘要依赖后完整重跑 |

没有通过删除慢样本、修改金标、降低阈值、重复选择成功样本或拼接不同条件结果取得通过。

## 7. APK 与运行资源清理

- 删除隔离构建 APK 2 个和本轮 Maestro 临时 APK 5 个，共 7 个、`502,937,042` 字节，删除失败 0。
- C 盘可用空间从 `45,486,981,120` 增至 `45,750,882,304` 字节；D 盘从 `10,111,143,936` 增至 `10,350,194,688` 字节。
- 保留本轮 Maestro 验证通过的工作树主 APK 和 androidTest APK 各一份；源码、日志、截图、权威回读和报告均未删除。
- 本轮自有 Spring/Agent 进程、API 36 模拟器和临时 `ag05-goal-mysql-13336` 容器已停止或删除；AG05 主 MySQL 容器保留运行，以保存后续合入核查需要的数据库状态。

## 8. 五维结论与遗留

- **需求符合性：通过。** 十三类意图、四类上下文事实、任务切换/暂停/恢复、目标恢复、确认失效和唯一写入在统一真实链路内可用。
- **代码质量：通过。** 当前受影响回归和清单门禁通过；没有新增密钥或真实用户数据，新增测试/配置注释使用中文。
- **实际运行：通过。** 生产模型、Agent、Spring、双 MySQL、真实工具、Android 和业务结果形成同一链路证据。
- **源码可构建性：通过。** Spring 和 Android 精确 Phone 快照构建通过，Agent 固定产品源码隔离编译和生产入口导入通过。
- **质量/性能：质量通过；统一性能未达标。** C5 仍超过 30 秒，C20 未运行，转入 AG06；本轮按用户要求没有再次运行性能矩阵。

AG05-11.1—AG05-11.6 已完成。用户已对本次双仓合入明确授权；Agent `master` 快进到 `e0dcf04`，Phone/Spring `master` 快进到 `1dd17b0`，合入后精确树、清单契约和定向功能冒烟均通过。完整过程见 `master-integration.md`。
