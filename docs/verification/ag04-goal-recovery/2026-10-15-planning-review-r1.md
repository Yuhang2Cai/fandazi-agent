# AG04 r1 规划复核记录

2026-10-15，同一个主 Agent。用户本次要求先基于最新 master 完善技术方案、任务拆解和每步验收要求，并同步项目级共享。本记录只证明规划核查，不能作为产品开发、模型质量、性能或UI通过证据。

## 基线与写入范围

- Agent最新本地master：`13ae33fb346f76094c73a59e675fc7e96b46aa38`；Android/Spring：`a7a48e1f16b17c3a8e392197fde1f993e5805532`。两个master读取目录跟踪文件干净，两个仓库均无remote，未宣称检查远端。
- 源码从master工作区实际读取，不从共享旧功能分支推断最新实现。Phone未跟踪文件和共享目录原有改动保留；未运行服务、设备、在线模型或业务写入。
- 本次新增共享区[技术方案](../../superpowers/specs/2026-10-15-ag04-goal-recovery-design.md)、[实施计划](../../superpowers/plans/2026-10-15-ag04-goal-recovery-implementation.md)、本记录；仅定向更新[项目待办](../../TODO.md)的AG04状态与入口。未修改AG03冻结规格、既有代码、AGENTS规则或验收结果。
- 本次是文档规划，没有创建产品开发分支、提交/合入master、部署或开启生产开关。正式实施从届时最新master建立隔离分支，并重新登记来源与现有差异。

## 源码核查与设计决定

| 核查点 | 依据 | r1处理 |
|---|---|---|
| 目标覆盖并非目标成功 | Agent DAGGoal/goal_ids、DAGPlanValidator及 `test_composite_goal_coverage.py` | 独立确定性完成判据，不能只看节点成功数 |
| 部分失败可能终结整个run | `service/dag_runtime.py` 失败抛ToolFailure；`service/engine.py` 非未知写分支设置failed | 2.3可恢复失败先归并目标结果并保存等待停点；旧协议保持原行为 |
| 已提交写已有防重放基础 | `conversation/task_control.py` 的refresh_checkpoint/action_version、TaskStore原键核查 | 复用已有提交屏障，目标revision不能生成第二个业务写 |
| 原回执资源字段不足 | `AgentTaskReceiptService`白名单为refundId/complaintId，而 `agent-tools-v2.yaml`/跨仓契约测试实际为requestId/ticketId | 2.3固定规范到refundRequestId/complaintTicketId，真实四写丢响应核查必须覆盖，不能用手造旧字段证明完成 |
| AG03明确拒绝复合图修订 | `service/task_inputs.py` 的replan_not_supported和engine确认分支 | 新路径仅修改未完成目标闭包，已提交对象不能变；原2.2边界保留 |
| 支付重准备原本绑定transaction | `AgentTaskPaymentPreparationService` 与原订单资格、原grant校验 | 受控扩展到已验证composite原订单锚点；不重建订单、不复用旧grant |
| 终态/投影事务已有入口 | `AgentTaskEntity.recordStop`、`AgentTaskTurnService.complete` | 目标结果与停点/turn/outbox同事务；保留selection跟进规则 |
| 2.2判断分散在多端 | Agent service/conversation、Spring网关/协议/消息/授权、Android卡片与任务解析 | GR-01建立逐文件版本消费清单，新增2.3/工具2.1，旧契约字节不变 |
| 新验收流程已在共享区生效 | `AGENTS.md`、`docs/verification/acceptance-workflow.md` | 每步定向、阶段组合、最终适用全量/隔离构建、条件化证据复用；单主Agent；合入前另问 |

只读源码核查发现的问题在本轮转为规格和验收要求，没有把静态风险写成已经实际复现并修复的产品缺陷。

## 规划自查范围

- r1方案覆盖基线、范围、三种状态、十三类规则、完成证据、恢复预算、剩余计划、不重放、版本/并发、协议/开关、迁移、UI、质量和性能门槛。
- 12项任务GR-00—GR-11，51个稳定步骤；每步含验收动作、通过条件和证据要求；所有开发步骤保持未勾选。
- 36个规格场景GR-S01—GR-S36均映射到主验收任务；组件、真实服务、数据库、模型和UI证据分开，不能互相冒充。
- 新增六UI状态必须有具体Figma确认后才开始XML；本次未制作或确认新Figma，不把AG03八屏确认当作AG04新增界面授权。
- 质量为开发40/新留出80，四类各20；性能矩阵36组、3600采样、360预热。数值为拟执行门槛，尚无本轮实测结论。
- 额外检查了空目标集合不能判全部成功、首次未解决目标先澄清、明确写拒绝与查无回执不同、开发评测先于最终冻结，以及退款/投诉真实字段映射。

## 文档验证方式和交付限制

使用本地结构核对检查：两份文档中的基线完整SHA；51步骤唯一连续且每项有通过条件/证据；36场景唯一完整并映射；十三类枚举与master `intent/models.py`一致；相对链接均有目标；质量/性能分母可计算；既有AG03冻结规格SHA256仍为 `a9e4d98c65dcd87de6051003e7f3ea65264eae96e6107a567543bea5c86771e7`。这是共享文件原始字节SHA，不替代AG03报告的规范化摘要。

首轮结构检查退出1：覆盖表遗漏GR-S23；规格已有该场景，GR-08也已有对应控制竞争验收。已补覆盖表的S23映射，保持原场景和验收标准不变；原失败不称为预期红测或业务失败，属于文档映射缺漏。

第二次检查的意图枚举匹配把中文表头“意图”计入集合而退出1，属于核对脚本问题；定点读取确认十三类正文与源码一致后，仅将匹配范围限定为协议英文枚举。最终完整文档核对退出0：双仓master来源、12任务51步骤、36场景覆盖、十三类、链接、固定分母、共享状态及AG03原规格摘要全部通过。未为文档修复重复业务全量、模型请求或APK构建。

本轮只做上述文档和来源核对，适用范围不包含产品构建、pytest/Maven业务回归、在线模型、Maestro或性能实测；这些仍按计划待执行。文档校验通过不表示AG04实现通过。执行前还须获得实施指令；完成后合入master仍需当次明确同意。
