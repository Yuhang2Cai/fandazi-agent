# AG04 GR-01 新协议、默认开关和旧版兼容验收报告

日期：2026-10-15。结论：**通过**。GR-01.1—GR-01.4 均有实际证据；可以进入 GR-02，
不代表目标持久化、恢复执行、Android 界面、真实模型或性能已经完成。

## 1. 冻结范围与版本

- Agent 基线：`13ae33fb346f76094c73a59e675fc7e96b46aa38`；冻结候选树：
  `a514dc67140c247cf44b2477633780853324f087`。
- Phone/Spring 基线：`a7a48e1f16b17c3a8e392197fde1f993e5805532`；冻结候选树：
  `1be02a011fe3820c8ec4bf96138ce16d89114507`。
- 冻结后仅回写本报告、实施计划和项目入口，产品源码、契约、配置及测试未再改变。
- Phone 权威与 Agent 副本摘要：`agent-protocol-v2.3.yaml`
  `4dd447954a8bc1137ac277986103db5f5fe4723710837c0617fb1d44ef766a3d`；
  `agent-tools-v2.1.yaml`
  `af100558ddbb14d834c5db5d9cddbb98f48fa8f49f578316cf0d6b7a869e263b`。
- 原 `agent-protocol-v2.2.yaml` 和 `agent-tools-v2.yaml` 在双仓均不在修改清单中；摘要继续为
  `4649d700…dee168` 和 `32bb6c2d…4aba5`。

## 2. 首次失败、修复和复验

| 阶段 | 实际结果 | 判定 |
|---|---|---|
| Agent 红测 | 新 2.3 请求命中 `schemaVersion` 不受支持，`1 failed`；不是导入或环境失败 | GR-01.1 红测有效 |
| Spring 红测 | 4 项中 3 项按预期失败：2.3 Schema 未加载、2.3 `AgentRunRequest` 未接受、默认配置缺失；旧 2.2 反例通过 | GR-01.1 红测有效 |
| 首轮实现复验 | 2.3 YAML 两处事件枚举缩进错误导致解析失败；Spring 默认配置测试被测试资源覆盖 | 功能失败，未记通过 |
| 修复 | 修正权威 YAML 后同步逐字节副本；配置测试改为直接读取 `src/main/resources/application.yml` | 受影响证据重新执行 |
| 命令环境错误 | 一次 Python 以 GBK 读取配置、两次 Maven 命令入口/参数错误，均未进入业务测试 | 不计作红测或通过；固定 UTF-8 和工具绝对路径后重跑 |
| 最终复验 | Agent 64/64；Spring 33/33；隔离快照再次通过 | 通过 |

## 3. 按步骤验收

### GR-01.1 协议失败边界

人工样例覆盖新增字段缺失、未知目标状态、公开结果夹带私有字段、错版本、2.2 请求夹带
`goalContext`、2.0 工具夹带 `goalFence`。红测命中预定协议断言；实现后相同样例转绿。

### GR-01.2 完整 Schema 与默认开关

- Agent `Contracts` 通过显式字典选择 2.0/2.1/2.2/2.3 与工具 1.1/2.0/2.1；未知版本返回协议错误。
- Spring 分别编译完整 2.3 目标入口和 2.1 工具信封；JAR 确认包含两份新契约。
- 双端启动时比较 17 项完整 `tools` 对象；名称、输入、输出、风险、确认和副作用任一漂移都会拒绝装配。
- Agent 和 Spring 目标恢复开关默认均为 `false`。Agent 默认关闭在授权前返回 503，不能降级到 2.2。
- Python 公开 DTO 使用协议字段别名、冻结实例和 `extra=forbid`；执行键、确认凭证与完整工具结果不能进入公开模型。

### GR-01.3 GR-S28/32 与硬编码分支

[版本分支审计](version-branch-audit.md)逐文件列出了本步已接入点、GR-02/04/05/06/07
必须扩展点和继续保持 AG03 专用的 2.2 分支。混合矩阵实际验证：四方能力不齐的新任务保持
2.2；四方能力齐全才选择 2.3；已有 2.3 关闭能力后不降级且禁止目标变更；未知持久版本拒绝。
GR-S32 的私有字段、伪成功和未知状态均被严格 Schema/DTO 拒绝。

### GR-01.4 定向回归与隔离构建

| 动作 | 实际命令范围 | 结果 |
|---|---|---|
| ATEST | `test_goal_protocol.py`、`test_cross_repo_contracts.py`、`test_task_lifecycle_protocol.py`，显式设置 Phone 权威根 | 64 passed，0 failed/error/skip；仅第三方 anyio 弃用警告 |
| ABUILD | `python -m compileall -q service conversation dag goals` | 退出 0 |
| PTEST | 两个新测试类及 `AgentContextProtocolTest`、`AgentContractSchemaTest`、`AgentProtocolBoundaryTest`、`AgentTaskProtocolContractTest` | 33 tests，0 failure/error/skip |
| PBUILD | `mvn -DskipTests package` | 退出 0 |
| Agent 隔离快照 | 从冻结树归档到全新目录，重复 ABUILD 和 ATEST，并指向 Phone 冻结快照 | 64 passed，退出 0 |
| Phone 隔离快照 | 从冻结树归档到全新目录，执行 PBUILD | 退出 0；JAR SHA256 `182edfeb04f9b33885e7548cd0bc58d538021267bf751692163d053288fec531` |
| JAR 清单 | `jar tf` 查新资源 | 含 `BOOT-INF/classes/contracts/agent-protocol-v2.3.yaml` 与 `agent-tools-v2.1.yaml` |

私有证据保存在两仓 `.runtime/ag04-goal-recovery/gr-01/`，未提交。Agent 隔离 JUnit 摘要
SHA256 为 `4735c0c9759f466d1244ac5b0fe9d3739d62ae0ff4e0541d2a0e2615ccfb0a76`。

## 4. 五维结论

- **需求符合性：通过。** 新协议、DTO、默认门禁、混合部署矩阵、旧版拒绝和私有字段边界均符合 r1。
- **代码质量：通过。** 版本选择集中且显式；配置加载失败关闭；新增代码及测试含中文职责和关键决策说明。
- **实际运行：通过（本步范围）。** Python Schema/HTTP 门禁与 Spring Schema/功能门禁均实际运行。恢复业务链路尚未到适用步骤。
- **源码可构建性：通过。** 两个冻结候选树均在新目录构建；Spring JAR 含新契约。
- **适用性能：不适用。** 本步只增加启动期 Schema 与门禁，r1 性能 36 组在 GR-10 实测，不提前宣称达标。

Android 源码和构建配置本步没有变化，按优化验收流程复用 GR-00 已记录的 Phone 基线构建证据；
没有构建 APK，因此旧 APK 清理不适用。无遗留阻塞；GR-02 不得把本报告当成持久化或事务通过证据。
