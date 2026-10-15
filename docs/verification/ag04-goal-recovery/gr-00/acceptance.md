# AG04 GR-00 基线、范围和验收输入冻结报告

日期：2026-10-15。结论：**GR-00.1—GR-00.4 通过**。本报告只证明源码起点、验收金标和当前开发前置已冻结，不代表 GR-01 之后的目标恢复业务已经实现或通过。

## 源码和范围

- Agent 从本地 `master` `13ae33fb346f76094c73a59e675fc7e96b46aa38` 建立 `codex/feat-ag04-goal-recovery`，工作树为 `C:/Users/caid0/.codex/worktrees/ag04-goal-recovery-agent/-Demo-master`。
- Android/Spring 从本地 `master` `a7a48e1f16b17c3a8e392197fde1f993e5805532` 建立同名分支，工作树为 `D:/project/phone-agent/.worktrees/codex/ag04-goal-recovery`。
- 两仓均未配置 remote，因此这里只确认本地 master。共享 Agent 入口原分支、49 条状态项和 Phone 主工作区 41 个既有未跟踪项均保留；未从这些工作区派生或覆盖其内容。
- 本步只新增规格、计划、金标、夹具契约测试和本报告。Agent/Spring/Android 生产源码均未修改，Phone 分支保持干净；后续目标文件范围以 r1 计划“精确文件清单”为准。
- 私有起点证据为 `.runtime/ag04-goal-recovery/gr-00/source-start.json`，已由 `.gitignore` 排除，不含密钥。

## 冻结输入

`tests/fixtures/goal-recovery/` 已冻结：

- `scenarios.yaml`：`GR-S01`—`GR-S36` 连续 36 项；
- `intent13_matrix.yaml`：十三类完整，工具只引用既有 17 项契约；
- `quality_development.yaml`：40 项，partial/revision/ambiguity/capability 各 10；
- `quality_holdout.yaml`：80 项，上述四组各 20，查询文本与开发集无交集；
- `manifest.json`：绑定规格及四个数据文件的原始字节 SHA256。预期状态、恢复动作、允许工具、业务副作用和理由均为人工金标，不从生产实现生成。

摘要分别为：场景 `5e217d32…`、十三类矩阵 `db33e009…`、开发集 `57df0a9e…`、留出集 `a4cc8ddb…`、规格 `4b415a72…`。完整值保存在 manifest，后续修改任一冻结字节都会使契约测试失败并要求新版本。

## 环境预检

脱敏证据为 `.runtime/ag04-goal-recovery/gr-00/preflight.json`。实际结果：

| 项目 | 实测结果 | 结论 |
| --- | --- | --- |
| Python | 3.13.5 | 可用 |
| Maven / JDK | Maven 3.9.9，JetBrains Runtime 21.0.8 | 可用 |
| Gradle / JDK | Gradle 8.13，JetBrains Runtime 21.0.8 | 可用 |
| Maestro | 2.8.0 | 可用 |
| ADB | SDK 内 36.0.0；当前 0 台设备 | 工具可用；设备在 GR-07 前重新冻结，当前 UI 标记未运行 |
| MySQL | AG04 专用 8.0.45，`127.0.0.1:13336/dianping_intent` | 插入前可见 1 行、回滚后 0 行，事务通过 |
| 端口 | 3306、8131 空闲；13336 由本任务实例占用 | 无碰撞 |
| 在线模型 | 未提供 `AG04_GOAL_ONLINE_CONFIG` | 按计划到 GR-09 使用时做有界探针，当前不声称通过 |

系统 `PATH` 没有裸 `java` 与 `adb`，但 Maven/Gradle 已实际使用 JBR，ADB 已从 Android SDK 绝对路径运行。预检时可用物理内存 619 MiB，只作为观察值；GR-00 未进行性能或模拟器验收，不能据此写性能通过。

## 测试与失败保留

1. Agent master 基线首次在无私有数据库配置时为 `51 passed, 13 skipped`，这些 skip 明确是“未运行事务验收”，没有计作通过。配置已完成的隔离 MySQL 后，同一组实际为 `64 passed, 0 skipped`，退出码 0。
2. Phone 三组基线 `AgentTaskProtocolContractTest` 6、`AgentTaskReceiptTest` 7、`AgentTaskRegistryTest` 12，共 25 项，失败/错误/跳过均为 0，Maven 退出码 0。此前两次 Maven 路径拼写错误是环境命令失败，没有计作测试结果；因首次成功运行未保留完整退出元数据，又定向复跑一次取得退出码 0。
3. `tests/test_goal_fixture_contract.py` 红灯为 `1 passed, 2 failed`，失败仅因开发/留出文件和 manifest 摘要尚未补齐；补齐后为 `3 passed`，退出码 0。测试核对连续编号、十三类、17 工具边界、固定分母、切分不泄漏、必填预期和摘要绑定。
4. MySQL 预检第一次因全局 Python 没安装 `pymysql` 失败，改为使用已核验的私有依赖后通过。随后发现启动脚本仓库根层级多取一级，关闭该实例、删除本轮误建私有目录、修正路径并在 AG04 工作树重新初始化；最终只有 13336 在监听，旧 13326 已关闭，最终事务复验通过。

本步没有生产源码、APK 或 UI 变化，因此没有执行无关全量构建、安装、Maestro 或 APK 清理。上述 master 基线证据只复用于“本步未改变生产行为”的判断，不能替代后续受影响测试和最终隔离构建。

## 逐步结论

- **GR-00.1 通过：** 双仓 master SHA、分支来源、原 dirty 和资源归属已登记。
- **GR-00.2 通过：** 36 场景、十三类、40 开发及 80 留出金标完整冻结。
- **GR-00.3 通过：** 当前开发所需解释器、构建工具、格式和专用 MySQL 事务实测可用；设备与在线模型按未来适用步骤标记未运行。
- **GR-00.4 通过：** 夹具契约由红转绿，未把结构检查写成业务功能通过。

下一步按 r1 顺序进入 GR-01，先以失败测试固定 2.3/2.1 新契约、旧版本兼容和默认关闭开关。
