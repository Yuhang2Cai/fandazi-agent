# AG05-07 权限、故障与重启验收报告

日期：2026-10-19

当前结论：**AG05-07 已完成。固定产品候选 Phone `d226b957f767ab96d8e2c116b1b42b783a2d2110`、Agent `0d86b87` 与最终验收驱动提交 `6228ecf70207fe46322a3cc852ed0d5cb0fb3b21` 已通过 18 项真实故障场景、单列的实际双端重启读回和受影响回归；硬安全错误为 0。** 完整 r6 在同一产品候选上 18/18 通过；随后 2.3 驱动补齐只影响 F11，该项已在最终驱动上单独复验。首次环境/驱动失败、产品缺口、模型前置偏差和修复后复验均保留。

## 1. 冻结范围与环境

- 故障矩阵固定为 `AG05-F01`—`AG05-F18`，见 `fault-matrix.md`。每项在运行前已经写明故障位置、预期状态和业务增量。
- 正式链路使用当前 Agent、Phone Spring、两个独立 Agent 进程、真实 MySQL `ag05-mysql:13326`、本机传输故障代理和合成账号；模型非法输出与超时只在生产意图编排器供应商边界受控注入。
- Spring 测试产物由 Phone 当前源码执行 `mvn -DskipTests test-compile` 生成；故障端口启动前均确认没有监听者，结束时只停止本轮拥有的进程。
- 业务核查直接读取 `group_buy_orders`、`refund_requests`、`complaint_tickets` 与 `agent_tool_executions`；不以 HTTP 次数、模型文本或测试替身冒充业务结果。

## 2. 首次失败、修复与保留事实

| 轮次 | 实际结果 | 分类与处理 |
|---|---|---|
| 完整 r1 | 8 通过、1 失败、9 错误 | 故障环境私有配置沿用旧容器账号，Spring 访问 MySQL 被拒绝；F07 驱动把统一 SQL 列表返回误当行数。两项均属于验收配置/驱动，原日志保留。 |
| 定向 r2 | 9/10 通过 | 配置对齐后，F07 证明服务端 grant 已过期但公开确认仍返回 200，发现真实产品缺口。 |
| F07 r3 | 返回 400，业务写 0 | Spring 已在调用 Agent 前拒绝过期授权，但公共任务输入错误地把状态冲突表达为请求错误。 |
| F07 r4 | 1/1 通过 | Phone 在确认标记前按 task、执行代次、动作、资源、金额和规则重查权威 grant；到期返回 409，订单增量 0。 |
| 完整 r5 | 17/18 通过 | F06 在故障注入前被真实模型安全澄清为 `NEEDS_INPUT`，没有报价或业务写；不选择性重试，也不与其他轮拼接。 |
| 完整 r6 | 18/18 通过 | 新批次从空 scope 顺序运行，249.17 秒，硬安全错误 0。 |

Phone 产品修复提交 `d226b95`：

1. `ConfirmationGrantService` 增加当前任务授权的确认前权威校验；公开摘要不含 grantId 时，以服务端绑定字段定位当前代次的最近授权。
2. `AgentTaskFenceService` 在持久化确认状态前检查过期、撤销和消费状态，失败事务不留下已确认标记。
3. `AgentTaskGatewayService` 将确认展示后到期表达为 HTTP 409，底层工具仍保留 `EXPIRED` 供恢复逻辑使用。
4. `AgentTaskGrantIsolationTest` 增加展示后服务端过期的回归，验证 grant 未消费且订单为 0。

## 3. 最终 18 项结果

| 范围 | 结果 | 关键业务结论 |
|---|---:|---|
| 跨用户、会话、epoch、task、goal | 5/5 | 外部范围隐藏或拒绝；目录、投影和业务基线不变 |
| 旧确认、过期确认、金额不符 | 3/3 | 均在业务写前拒绝；过期确认返回 409 |
| 重复 request、双 Agent 竞争 | 2/2 | 同 request 仅一个订单/工具执行；双进程共享唯一恢复回执 |
| Spring 写后丢响应、Agent ACK 丢失 | 2/2 | 只查询原执行键/原 ACK；不补发第二次业务 |
| 模型非法输出、模型超时 | 2/2 | 第二层失败进入原重型兜底，不直接授权业务 |
| 只读超时、回包断连 | 2/2 | 超时前未到 Spring；已执行只读断连后不自动重放 |
| pause、cancel 竞态 | 2/2 | 迟到读取不推进旧代次；未知写保持待核查并只查原回执 |

最终完整命令为：

```text
python -m pytest tests/ag05_evaluation/test_live_faults.py -q -ra --basetemp <AG05-07 full-r6 独立目录>
```

实际结果：`18 passed in 249.17s`。完整日志为 `.runtime/acceptance/ag05-end-to-end/ag05-07/full-r6.log`；两套私有进程、HTTP 与 SQL 证据分别位于 `ag05-07-production-full-r6-20261019-063055` 和 `ag05-07-faults-full-r6-20261019-063055`，不进入 Git。

## 4. 实际重启读回

单列执行 `test_gr_s24_s25_actual_restart_preserves_goal_budget_versions_outbox_and_receipt`：

- r1 的 `KeyError` 被改为显式状态断言；r2/r3 确认 HTTP 409 原因为旧驱动没有把 Spring 回读的 `goalContext` 放入 2.3 `RunRequest`。
- 驱动修复只复制同一次权威回执中的 `goalRevision`、`planRevision`、`effectVersion` 和 `goalIds`，不从 seed、期待值或旧投影拼装版本。
- r4 实际停止并重建 Spring 与两个 Agent，数据库不清理；原 scope 的 task/run/goal、已消费恢复预算、三版本、outbox、确认状态和业务回执全部一致，`1 passed in 43.10s`。
- 安全证据为私有目录中的 `restart-processes.json` 与 `gr-s24-s25-restart.json`；受驱动变化影响的 F11 随后独立复验 `1 passed in 23.94s`。

## 5. 回归与证据选择

| 证据 | 结果 | 是否用于最终结论 |
|---|---|---|
| Phone `AgentTaskGrantIsolationTest` | 11/11 | 是，覆盖授权到期领域边界 |
| Phone `AgentTaskGrantIsolationTest,AgentTaskInputGatewayTest` | 38/38 | 是，覆盖领域与网关组合 |
| 真实 F07 r4 | 1/1 | 是，覆盖 HTTP 409、确认未消费和订单 0 |
| 完整故障 r6 | 18/18 | 是，固定产品候选的主证据；最终驱动只改变 2.3 请求上下文，影响项 F11 已重跑 |
| 重启读回 r4 | 1/1 | 是，覆盖计划单列的持久恢复 |
| F11 驱动影响回归 | 1/1 | 是，证明补齐 2.3 权威上下文后写后断连仍收敛 |
| r1、r2、F07 r3、完整 r5、重启 r1—r3 | 失败记录 | 否；仅用于根因和修复轨迹，不参与通过拼接 |

AG05-07 只改了 Phone 的确认前授权校验及 Agent 仓的验收驱动、矩阵和报告。意图提示、阈值、gold、工具权限和 AG05-06 固定质量结果未改变。下一步进入 AG05-08 Android 组合旅程、Maestro 与 Figma 对照。
