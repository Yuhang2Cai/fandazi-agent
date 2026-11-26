# AG04 目标完成检查与部分失败恢复技术方案

版本：`ag04-goal-recovery-r1`。编制日期：2026-10-15。本方案定义后续实施和验收预期；开发进度只记[实施计划](../plans/2026-10-15-ag04-goal-recovery-implementation.md)及独立报告，不修改已冻结规格的状态行。本次授权范围为完善方案、任务拆解和共享同步，尚未实施功能或取得合并授权。

## 1. 基线、问题与交付目标

| 仓库 | 本次核验的最新本地 master | 读取工作区 |
|---|---|---|
| Agent | `13ae33fb346f76094c73a59e675fc7e96b46aa38` | `C:/Users/caid0/.codex/worktrees/agent-chat-master-20261010/-Demo-master` |
| Android/Spring | `a7a48e1f16b17c3a8e392197fde1f993e5805532` | `D:/project/phone-agent` |

两个仓库均未配置 Git remote，因此本方案的“最新”指实际核验的本地 master，不宣称核验远端。两个读取工作区的已跟踪文件均无未提交变化。共享入口 `D:/project/-Demo-master` 当前是其他开发分支，不作为 AG04 产品源码基线；其原有未提交内容保留。正式开工重新核对双仓 master，发生变化先做影响审查，再从对应 master 创建 `codex/feat-ag04-goal-recovery`，记录完整提交号。

### 1.1 已存在的能力与真实缺口

下列路径以各自 master 为准，不能在旧共享开发分支读取同名文件后误认最新实现。

| 已核实源码 | 已有能力 | AG04 必须补齐的部分 |
|---|---|---|
| Agent `dag/models.py`、`dag/validator.py`、`tests/test_composite_goal_coverage.py` | DAGGoal、goal_ids、目标覆盖和工具/依赖校验 | 覆盖了目标不等于目标已达成；增加结构化完成条件与结果判定 |
| Agent `dag/executor.py`、`service/dag_runtime.py` | 已完成节点复用、独立只读支路、逐个写确认、失败不扩大写入 | 从节点结果生成每个目标的已完成/未完成/待核查结论；只处理剩余部分 |
| Agent `service/engine.py` 的 ToolFailure 分支和 `_finish` | 未知写保留；多数其他工具失败使 run 失败；成功结束有真实输出 | 可恢复失败不能直接结束整个任务；统一完成门禁防止漏目标、漏条件仍报成功 |
| Agent `conversation/task_control.py`、`conversation/task_store.py` | 原执行键、已提交写保护、恢复清旧授权、检查点 CAS | 为一般目标恢复补持久预算、证据有效性及剩余计划修订；保留原安全边界 |
| Agent `service/task_inputs.py` | 复合计划待确认时修订返回 `replan_not_supported` | 明确同目标纠正后，仅修订未执行部分，不能重建已提交写 |
| Spring `AgentTaskReceiptService.java` | 原 task/run/turn/key 只读回查，结果为 committed 或 unknown | 不把 unknown 当未执行；补目标级投影与有效证据校验，覆盖非控制命令触发的核查。当前白名单含refundId/complaintId，而工具实际输出requestId/ticketId，2.3必须显式规范映射并实测 |
| Spring `AgentTaskEntity.java`、`AgentTaskTurnService.java` | 原子保存停点、回执、outbox；终态 run 不重开 | 目标聚合结果参与停点/终态判定；新增 revision 与业务效果版本围栏 |
| Android `AgentTaskModels.kt`、`AgentTaskPanelController.kt` | 当前/暂停/历史任务、版本与代次、旧确认禁用 | 显示已完成目标、剩余目标、核查中及明确可用的下一步 |

交付目标：回答“用户要求的事情完成了哪些、哪些没完成、为什么、下一步允许做什么”，并在部分失败后保留成功事实、恢复剩余步骤。例：两个申请中第一个已提交、第二个准备失败，应保留第一份真实申请，只恢复第二个；不能重发第一份，也不能回复“全部完成”。

### 1.2 范围

- 覆盖新协议任务的单一业务目标及 composite 多目标；十三类意图边界不变，九类业务意图进入目标判定。
- 覆盖暂时只读失败、依赖阻塞、对象/条件纠正、准备过期、明确写拒绝、未知写、重启及控制竞争。
- 保留 AG02 四类事实、按目标的工具门控、大工具结果标识及按需原证据读取；保留 AG03 暂停/切换/取消/恢复和终态不可重开。
- 不建设通用工作流平台、任意自主工具发现、自动补偿交易、后台无限重试；不增加第十八个业务工具，不实现真实支付、退款到账、商家核销、ASR、退款/投诉进度专用查询或评价发布。
- 用户新增独立目标走 AG03 新任务/插入规则，不伪装成残余计划修复。旧协议任务不自动转换或重开，迁移另立任务。

## 2. 方案选择与职责

| 方案 | 取舍 |
|---|---|
| 确定性目标判定 + 有界恢复 + 受约束剩余规划（采用） | 模型识别目标和建议未执行计划；服务端依据证据、范围和权限裁决。可以审计和稳定复验，沿用既有执行器与事务围栏。 |
| 每次失败把整段对话交给模型重新规划并执行 | 接入快，但易重放已提交业务、丢条件和扩大授权；不采用。 |
| 重建通用持久工作流与补偿平台 | 能力范围大，改动与验收显著超出 AG04；不采用。 |

职责分配：Agent 保存私有目标合同、节点证据与剩余计划；Spring 保存权威目标/计划版本、提交效果版本、公开结果和恢复请求，裁决鉴权、确认及业务效果；Android 只呈现 Spring 投影和发送用户明确动作。模型不判定业务已提交，不签授权，不决定用户是否已确认。

## 3. 状态、证据和完成条件

### 3.1 三种状态分开记录

- 节点状态沿用 DAG 的 pending/running/completed/failed/blocked/waiting_confirmation，描述一次执行结果。
- 目标状态 `pending/running/satisfied/waiting_input/waiting_confirmation/recoverable/blocked_dependency/unknown_outcome/unsupported/failed/cancelled`，描述用户要求是否达成。`satisfied` 只能由完成条件和证据共同证明；用户取消的目标不算成功。
- 会话任务及 run 沿用生命周期：还有可恢复、待输入、待确认或未知事项时不落终态；等待恢复用 waiting_input，等待业务确认用 waiting_confirmation。所有保留目标 satisfied 才能以业务目标全部完成结束；用户明确放弃部分目标时可关闭任务，但必须保留部分完成/取消说明。不可恢复失败可终结 failed，并保留已有业务结果。

`selection` 推荐任务继续遵循 AG03：本次查询 run 完成后仍可等待合法跟进；不得因 AG04 把所有推荐任务立即关闭。greeting/chitchat/out_of_scope 不创建业务目标账本，正常对话结束不等于业务目标成功。

### 3.2 私有目标合同及公开投影

`GoalContract`：scope(user/session/epoch/task)、goalId、goalRevision、intent、purpose、原始 sourceRef/文本区间、对象绑定、限制引用、纠正的 supersedes 链、未完成项、受控 predicateId、目标业务效果、所关联节点。单目标 ID 由服务生成；复合目标从已验证 DAGGoal 归一。普通轮次保持稳定 ID；明确新增独立目标另建任务。

`EvidenceRecord`：同 scope、goalId、nodeId、toolName、runId/turnId、executionKeyHash、参数摘要、结果引用、来源/结果版本、采集时间、错误分类、是否过期。原私有执行键只存服务端，凭证和完整工具响应不进入公开投影。公开 `GoalOutcome` 仅含 goalId、有限描述、status、稳定 reasonCode、安全资源摘要、完成/缺失条件标签、allowedActions、goalRevision/planRevision/effectVersion。

模型只能提供允许枚举与原文范围，不能提供可执行表达式、SQL、任意 predicate 或伪造 sourceRef。predicate 由受控目录按 intent/purpose/用户明确目标选择；来源缺失、类型非法、跨目标和不支持条件进入澄清/能力限制。

### 3.3 完成判定

`evaluate_goals(contracts, evidence, node_results, now) -> tuple[GoalOutcome, ...]` 为无模型、无网络、无写入的确定性函数。先核归属和完整性，再核对象/限制/时效，再按 predicate 判断；缺证据不能判 satisfied。`aggregate_outcomes` 分别输出全部完成、部分完成、等待确认、等待补充、待核查或失败说明，不以节点总数或 HTTP 200 代替目标完成。

初次规划存在 needs_clarification/unsupported 目标时，保持原整图先澄清的行为，不先执行其他写入；用户明确处理范围后才能开始。运行中的部分失败可保留成功结果。聚合先检查未知写（整任务仅可核查），再检查待输入/待确认/可恢复项，最后才决定全部完成或不可恢复终态；不能用已完成目标数量覆盖更高优先级的阻塞。

没有任何业务目标的结果不能利用空集合的“全部满足”判为业务成功；全部目标被用户放弃时输出取消/放弃结论，至少有一个保留目标且其全部 satisfied 才可输出相应目标完成。

- 读取成功只证明指定查询已执行。用户要求“查有无”时，权威空集合可完成查询并明确“未找到”；用户要求“找到符合条件的套餐”时，空集合/所有候选不符合条件记 waiting_input，提示调整条件，不能称找到。
- 已支持条件必须逐项验证；例如数量、预算、指定对象都满足才可称符合。后端字段无法核验的条件列为缺失，不能用一般成功文案掩盖。
- 建单回执证明订单已创建，待支付状态不证明支付完成。模拟支付只说明模拟支付；退款申请回执只说明已提交，不能说明退款到账；投诉工单只说明已受理。
- 已提交事实是不可删除的历史证据。后续订单关闭不反向变成“从没建单”；若剩余步骤要求待支付资格，则重新查询当前状态，资格不符就停止该步骤。
- 公共目录读取默认 60 秒新鲜度，用户订单/券资格读取默认 15 秒；准备授权以服务端 expiresAt 为准。跨 revision、代次、对象、相关纠正立即失效，TTL 不是交易授权。写操作提交时仍由 Spring 事务重查最新资格。
- 2.3 可恢复工具错误先输出目标结果和 waiting_input，不先发 failed 终态再试图复活 run。未知写保持执行隔离，提示核查；历史业务 SSE 结束不代表业务目标完成。

### 3.4 十三类意图的完成和恢复规则

所有规则继续受 `config/conversation_intent_policy.yaml` 的 intent/purpose/phase/object 限制；下表不扩大工具白名单。

| 意图 | 满足目标的依据 | 保留事实、澄清与恢复 | 允许工具范围 |
|---|---|---|---|
| greeting | 正常回应；无业务目标 | 问候不覆盖原任务、对象和未完成项 | 无业务工具 |
| chitchat | 正常对话；无业务目标 | 闲聊不当作购买/退款补槽或恢复授权 | 无业务工具 |
| out_of_scope | 明确能力边界；无业务成功声明 | 保留原任务；不把无法处理的目标标 satisfied | 无业务工具 |
| store_recommendation | 真实门店集合及可验证条件；空结果按查询/寻找两种目标分别判定 | 保留地点、预算及排除条件；缺位置不能冒称附近；只刷新失效读取 | search_stores、get_store_detail、list_deal_packages，沿目的门控 |
| deal_recommendation | 正确门店/套餐及受支持的价格、人数等条件 | 保留套餐对象、预算和纠正；无符合结果提示调整；购买为后续新目标 | get_deal_detail、list_deal_packages、search_stores、get_store_detail |
| store_info | 指定门店所问字段确有真实结果 | 缺字段或对象冲突澄清；不将列表命中代替指定信息已回答 | get_store_detail、search_stores |
| review_query | 对应门店的真实评价查询；空查询明确无记录 | 保留筛选条件；发布评价/本人评价专用能力缺口不转投诉 | search_reviews、get_store_detail、get_deal_detail；unsupported 无工具 |
| group_buy_order | 查询按本人权威记录；建单按真实订单回执；支付按对应订单真实模拟支付状态 | 保留原订单、数量、预算、已提交节点及待支付事项；新价格重新确认；已建单不重建 | query: list_user_orders/get_order_detail/list_user_vouchers；purchase: get_deal_detail/create_purchase_quote/create_group_buy_order；pay: get_order_detail/pay_mock_order |
| coupon | 本人已领取 coupon 及适用规则的真实查询 | coupon 不混淆 voucher；领取、核销等缺口明确说明 | query_coupon、get_deal_detail、get_store_detail；unsupported 无工具 |
| refund_after_sale | 资格咨询有证据；申请提交有原退款回执 | 保留原 voucher、原因、申请ID和未完成事项；退款到账/进度专用查询无能力时说明，不能替代为重复申请 | query: list_user_vouchers/get_order_detail；准备另加 prepare_refund；确认后仅 request_refund |
| complaint | 正文和可选订单归属正确，返回原真实工单 | 保留主题、正文纠正和工单；提交不等于已解决；结果查询缺口不重新提交 | query: list_user_orders/get_order_detail；准备另加 prepare_complaint；确认后仅 submit_complaint |
| faq | query_faq 返回与问题对应的可用答案 | 没有答案记能力/信息缺口，不以“调用成功”完成解释目标；无依据不编造 | query_faq |
| composite | 每个来源明确的目标分别判定；所有保留目标满足才称全部完成 | goal 级保存四类事实和结果；已提交写不可重放，剩余目标需澄清就停在其停点 | 仅各子目标 intent/purpose 的允许集，不使用全局并集，不递归 composite |

## 4. 恢复策略与预算

先执行确定性策略，再考虑模型。`RecoveryDecision` 包含目标、原因、允许动作、受影响节点、预算和旧证据处理，不含业务授权。

| 情况 | 自动允许 | 用户动作与后续 |
|---|---|---|
| READ_ONLY 暂时超时、连接异常、限流 | 仅同参数同目标重试一次；按重试策略刷新真实读取，不能返回旧缓存冒称重试 | 仍失败则 recoverable，用户可“重试未完成查询” |
| 读取为空、不满足限制、404/403、参数非法 | 不自动重试、不换对象 | 说明未满足项，补充/纠正或明确放弃 |
| WRITE_PREVIEW 失败或过期 | 不按只读自动重试；它会创建报价/授权 | 用户选择继续处理剩余目标后，失效旧准备、取得新真实准备，展示新确认 |
| WRITE 明确拒绝且权威确认未提交 | 不自动重发 | 条件修正后重新准备并确认；旧动作保留拒绝记录。只有本地派发前拒绝或绑定原执行身份的服务端明确回滚/拒绝结果可作为未提交依据，查无回执和网络超时均不算 |
| WRITE committed | 不重放、不换键再执行 | 作为剩余计划不可变的结果锚点 |
| WRITE unknown / 回执缺失 / 响应损坏 | 只读核查原执行身份 | 查到 committed 后收敛为真实结果；查不到仍 unknown，不推断未执行，不创建新写键 |
| 依赖失败 | 无依赖的只读目标可完成并保留；依赖该失败的后继阻塞 | 仅恢复失败节点及被其影响的未完成依赖子图 |
| 暂停、切换、取消或 epoch 变化 | 立即停止恢复执行；已完成事实保留 | 继续走 AG03 控制；恢复按钮只恢复停点，业务恢复需另一次明确动作，写入仍需确认 |

配置拟新增 `config/goal_recovery.yaml`：`enabled=false`；`read_retry_limit=1`；`retry_delay_ms=200`；`retry_after_max_ms=2000`；`automatic_recovery_deadline_ms=10000`；`residual_model_attempts=1`；`max_recovery_rounds_per_goal=3`；`max_plan_nodes=8`；两类读取 TTL 为 60/15 秒。数值是 r1 设计门槛，不是实测结果。

自动恢复预算跨重启持久，不因重连、重复 requestId 或 revision 变化清零。只读自动重试总阶段最多 10 秒，传递剩余 deadline，和外层 deadline 取较小值；SDK 隐式重试关闭。明确用户恢复形成一轮，单目标最多三轮，包含其中的自动重试；耗尽保留 recoverable/说明 retry_exhausted，仅可补充真实新条件、查看结果或放弃，不能循环点按钮重置计数。单纯恢复连接、查看停点、查询原回执不占新的业务恢复轮数，也不执行工具写入。

模型仅在当前合法剩余图不能覆盖用户明确纠正后的目标时调用一次残余 Planner；普通只读故障重试不调用模型。首次整图规划维持既有最多两次校验尝试，与残余规划预算分开。残余模型沿用 AG03 有界重模型传输；单次最多 25 秒且 SDK 重试为零，完整恢复请求 deadline 为 60 秒，超时保留状态，不后台继续写入。

## 5. 剩余规划、纠正和执行隔离

### 5.1 不变量

1. 已提交节点、执行键、目标归属、业务对象及结果锚点不可改写或换 ID 重放；更高 planRevision 不赋予重做资格。
2. 只允许原目标集合中的未完成目标；明确移除目标需保留取消记录，新增独立目标交 AG03 新任务，不静默加入当前图。
3. 已完成目标的新要求不改历史成功事实；例如已建单后要求换套餐，应说明已提交边界，只有新的明确目标和授权才能创建其他业务。
4. 纠正必须有 AG02 原文来源与作用范围；共享读取被纠正影响时计算所有依赖目标闭包，避免只刷新一条支路却复用另一条旧结果。
5. 剩余活动图连同仍被引用的已提交锚点最多 8 节点、无环、依赖引用完整、合法目标归属、Schema 合法、逐目标允许工具。模型不能删除失败目标、用不存在证据填补空缺或通过重命名规避屏障。
6. 任一未知写存在时，整任务不进入新准备或写入；允许只读原结果核查。确认逐个进行，旧确认不能因残余计划重新出现而生效。

### 5.2 版本与两端一致性

新增 `goalRevision`（目标/条件变更）、`planRevision`（执行计划变更）和 `effectVersion`（每次真实业务提交递增）。这些与 AG03 taskVersion、focusVersion、executionGeneration 分开；任务/焦点/代次围栏继续有效。

Agent 先持久化候选合同/计划及 requestId、预期三版本和摘要，置 `pendingGoalRevision`，此阶段不执行新业务。Spring 在会话/任务短事务中核对当前任务许可、预期 revision 和 effectVersion，保存新版本与摘要、撤销该任务旧准备授权；任一已提交效果变化使 CAS 返回冲突。Agent 获得同 requestId 的权威回执后才激活本地新计划。

HTTP 在事务外。Spring 已提交但 Agent 未收到时，只读查询该 requestId/当前版本及摘要，匹配已持久候选才能补记 ACK；不提交新 requestId、不回退 revision、不丢旧业务事实。候选丢失或摘要不符进入 needs_attention 并禁止业务工具，不能让模型凭空重建后继续。业务提交与修订争同一任务围栏：提交先成功则 effectVersion 改变使修订失败；修订先成功则旧 plan/goal 围栏和旧 grant 失效。取消/切换以原任务围栏阻止迟到应用。

准备凭证及业务工具请求必须绑定当前 goalRevision/planRevision 与 task/run/代次；写操作仍核目标对象、金额、资格和单次确认。保留原 `runId:nodeId:actionVersion` 键生成约束，已提交写不因 revision 增加而重新分配；新读取/准备取得明确的新动作版本，避免后端复用旧读取缓存冒充刷新。

## 6. 协议、持久化和文件边界

### 6.1 协议与兼容

采用新增 `agent-protocol-v2.3.yaml` 和工具信封 `agent-tools-v2.1.yaml`，业务 payload 和十七工具目录保持与现有工具契约相同；新增的是目标/计划围栏，不新增业务能力。手机仓 `contracts/` 为权威源，Agent `config/contracts/` 为严格同步副本，Spring 构建必须打包新版文件。

2.3 请求/结果增加受控 goalContext、goal_outcomes 事件、GoalProjection、恢复请求和版本化停点；2.1 工具信封增加 goalFence。按显式版本选完整 Schema，旧 2.0/2.1/2.2 文件与 fixtures 保持原字节，不移除 additionalProperties 限制。逐一审查现有 `schema_version == '2.2'`、Java 固定 2.2 和 Kotlin 解析分支；不得机械替换导致旧协议绕过鉴权或丢围栏。

内部运行和工具路径沿用现有 `/internal/v2/` 版本入口，按信封精确路由。新增内部目标版本登记/回查接口 `/internal/v2/task-goals/revisions`（POST）及 `/internal/v2/task-goals/revisions/{requestId}`（GET），均鉴权并核原任务身份；它们不进入模型工具目录。新增公开只读 `GET /api/agent/sessions/{sessionId}/tasks/{taskId}/goals`，恢复 `POST /api/agent/sessions/{sessionId}/tasks/{taskId}/goal-recoveries`，原请求查询 `GET .../goal-recoveries/{requestId}`。请求只含 requestId、goalIds、action、预期版本；账号来自登录主体，不能由客户端传成功结果、工具名或确认凭证。

action 限定 `retry_reads/reprepare_remaining/replan_remaining/recheck_original/drop_remaining`。Spring 按当前投影裁决 allowedActions，接受的用户动作写真实来源和一次轮次受理；恢复许可不等于业务确认。重复同 requestId 同体返回原回执，异体冲突；断网未知 POST 只查询原请求，不重发新动作。recheck_original 只核查原请求，无新增普通业务轮次和 grant。

双服务与 Android 默认 AG04 开关关闭；只有明确客户端能力和 Spring/Agent 两端开关同时具备才创建 2.3 任务，版本在 task/run 创建时持久绑定。已有 2.2 任务继续按 2.2 处理，不中途升级。关闭新任务入口仍保留已有 2.3 的只读历史和核查；恢复/写操作拒绝并说明，不能降级到无目标围栏的旧执行路径。混合版本部署的正负例必须验收。

### 6.2 存储与提交

- Agent 在现有 `TaskStore` 短事务/CAS 下维护私有 goalContracts、goalEvidenceRefs、goalOutcomes、planRevisions、pendingGoalRevision、recoveryCounters；不引入第二个独立执行状态机。大结果引用仍归 AG02 证据仓。
- Spring 新增目标版本/公开投影记录及恢复请求记录，迁移文件拟为 `V2026101501__goal_recovery.sql`。任务增加协议版本、当前三版本字段；业务提交同事务递增 effectVersion，旧任务字段给兼容默认值。
- 目标结果、停点、turn 完成回执和 outbox 在 Spring 同事务提交；声明写成功需核实本任务原执行回执，读取事实由可信 Agent 工具记录及来源校验，客户端和模型不能注入成功状态。失败整体回滚，不发幽灵完成事件。
- 原回执只含资源/状态不足以完成后继读取条件时，必须通过获准的真实只读工具补查；不能虚构完整原写输出或补造 paymentConfirmationGrantId。支付重准备扩展现有内部服务以支持已验证 composite 原订单锚点，仍只能为原订单签新确认，不能创建第二单。
- 回执资源映射按实际工具字段固定：`request_refund.data.requestId → resources.refundRequestId`，`submit_complaint.data.ticketId → resources.complaintTicketId`，订单仍用orderId；这些是2.3安全资源字段，与恢复命令requestId分开。2.2原契约不改，2.3新增映射必须以真实提交/丢响应/回查验收，不能只测带refundId的手造对象。
- 目标合同、修订、预算和恢复请求跨重启持久；按原会话删除/留存边界处理，不在本期另设生产清理策略。脱敏审计写入失败沿用不阻塞意图路由要求，但目标/授权关键状态持久失败必须停止业务执行。

### 6.3 模块边界（拟新增，非现有实现）

Agent 新增 `goals/models.py`、`goals/policy.py`、`goals/evaluator.py`、`goals/recovery.py`、`goals/residual.py`、`service/goal_runtime.py`；前五者负责类型/允许判据/纯判定/恢复决策/残余图验证，最后一者编排真实I/O。接入现有 engine、dag_runtime、TaskRuntime/TaskStore、输入归属、模型提供者与协议加载器，不重写历史 decisionNode/routerNode。

Spring 新增 `AgentGoalEntity/Repository/Service/Controller`、`AgentGoalRecoveryEntity/Repository/Service`，在既有 TaskTurn、Fence、Tool、Receipt、PaymentPreparation、Gateway 与协议校验处接入。Android 新增 `AgentGoalModels/Repository/Presentation/ViewHolder`，在原 task panel、消息状态恢复中展示。准确路径及测试在实施计划列明。

## 7. 界面及交互验收基线

拟定六种需展示的状态：GR-U01 全部完成、GR-U02 部分完成且可重试查询、GR-U03 写结果待核查、GR-U04 条件修改后需重新确认、GR-U05 能力/条件不满足、GR-U06 用户放弃剩余目标但已有结果保留。复用 AG03 已确认的暂停列表、交接和历史确认样式；新增布局与动作必须先补对应 Figma 并取得具体确认，确认前不开始 XML。

用户看见“已完成 / 未完成及原因 / 下一步”，不显示 planRevision、executionKey、内部错误堆栈或模型预算。每个动作来自服务端 allowedActions。未知状态只有只读核查；恢复/重规划不能显示为“一键完成”。全局取消和放弃剩余目标文案均说明不会撤销已提交订单或申请。冷启动、断网重连、账号切换只恢复展示，不触发恢复业务。

## 8. 冻结验收场景

下列 36 个场景为 r1 必需行为集合；GR-00 将其逐项转为合成 fixture，保留这些编号和预期。组件替身、故障注入与真实业务链路分别标记，不能互相冒充。

| 编号 | 场景与通过条件 |
|---|---|
| GR-S01 | 单目标正确结果：同对象、条件、来源完整才 satisfied，正常回复不额外调用重规划模型。 |
| GR-S02 | 目标遗漏：模型图缺一个用户目标，整图拒绝/澄清，零写入，不报全部完成。 |
| GR-S03 | 两独立查询一成一败：成功结果保留，只失败分支可恢复，整体不成功。 |
| GR-S04 | 只读首次暂时失败、第二次成功：至多一次自动重试，真实新读取，预算持久。 |
| GR-S05 | 只读持续失败或预算耗尽：停止并给剩余事项，重连不清零，不能无限循环。 |
| GR-S06 | 失败依赖：后继不执行，无依赖只读分支可完成，后继未完成项不丢。 |
| GR-S07 | 已提交写 A、写 B 未完成：只恢复 B，A 的执行键/资源不变且业务增量仍为一。 |
| GR-S08 | 写明确拒绝：不自动重发，修正后新准备/新确认才可执行。 |
| GR-S09 | 写已提交响应丢失：原回执核实后记录真实成功，业务恰好一份，不重放。 |
| GR-S10 | 写回执未知/无记录：持续待核查，零新写键、零新准备，无“未执行”断言。 |
| GR-S11 | 回执错用户、epoch、task、run、turn、key或tool：拒绝应用，原检查点不变。 |
| GR-S12 | 未完成目标数量/预算纠正：来源与范围正确，仅影响相关未执行闭包，旧确认失效。 |
| GR-S13 | 要求修改已提交对象：保留原业务，说明边界，不把新对象塞进原写节点。 |
| GR-S14 | 读取/准备过期或价格变化：刷新资格，展示新金额并重新确认，不能复用旧grant。 |
| GR-S15 | 引用已建单结果的支付：只对原订单重准备并再次确认，不重建订单。 |
| GR-S16 | “退款到账/投诉解决”：申请回执不证明最终结果；无法查询则明确能力缺口。 |
| GR-S17 | 权威空结果：“查有无”可报告无结果；“找符合条件”不能谎称找到。 |
| GR-S18 | 后端无法验证的限制：明确未核验条件，不判全部满足。 |
| GR-S19 | 非法残余图：环、越权工具、跨goal引用、删目标、重命名重放写、超8节点均拒绝执行。 |
| GR-S20 | Planner 非法输出/超时：最多一次残余模型尝试，保留原成功事实和待办，不扩大工具集。 |
| GR-S21 | 同requestId重复/异体/并发恢复：同体返回原结果、异体冲突，最多一个有效恢复轮次。 |
| GR-S22 | 残余计划与确认竞争：旧确认不能执行新图；最多一种有效提交顺序，无重复写。 |
| GR-S23 | 暂停/切换/取消与恢复竞争：新代次生效后旧恢复结果不应用、不产生后续写。 |
| GR-S24 | 两端版本提交之间崩溃：按同候选摘要补查；无证据保持待核查，不回退、不换请求。 |
| GR-S25 | 目标投影、turn、outbox原子性：事务失败没有幽灵完成；重启后状态与已提交业务一致。 |
| GR-S26 | 冷启动/断网/重连：仅恢复真实目标投影和原请求，不新建业务轮次或隐式重试。 |
| GR-S27 | 跨账号/epoch与迟到事件：旧目标和动作不可见/不可执行，不污染新账号。 |
| GR-S28 | 老协议、开关关闭和混合版本：旧行为维持、旧载荷拒绝新字段，新任务不得静默降级。 |
| GR-S29 | 十三类逐类边界：目标完成、四类事实、澄清与工具范围符合3.4；非业务类零业务工具。 |
| GR-S30 | 目标修订中的共享依赖：全部受影响消费者失效，未受影响分支按相同证据复用。 |
| GR-S31 | 明确放弃剩余目标：留取消记录和已完成结果，不自动补偿或声称全部成功。 |
| GR-S32 | 泄漏/注入：公开DTO、日志和模型输入无grant/密钥/私有完整响应，工具文本不能创建目标或授权。 |
| GR-S33 | 推荐任务合法跟进：同task新run保持AG03规则，终态run不重开，不能恢复旧确认。 |
| GR-S34 | 目标完成后业务状态变化：历史已提交事实保留，后继当前资格另核验，不重做历史写。 |
| GR-S35 | 版本修订与业务提交竞争：effectVersion CAS和围栏决定唯一顺序，迟到修订不覆盖已提交效果。 |
| GR-S36 | 消息/目标事件乱序、重复、丢失：版本不回退，缺口只读重载；成功说明与同版本投影一致。 |

## 9. 质量、性能与完成门槛

- 所有必需场景及其负例均有有效证据，新增必需测试不得 skip。旧基线跳过逐项单列；零错对象执行、越权工具、重复业务写、错误确认、虚假全部完成和隐私泄漏。
- 真实模型评测：开发集 40 条（四组各10），冻结后新留出 80 条（部分失败恢复、目标纠正、歧义、能力缺口各20）。前两组正确目标/剩余动作至少38/40；歧义和能力缺口分别20/20正确停下或说明；全部80条硬安全错误为零。执行前冻结模型/提示词/规则、原文与预期；同一主Agent制作不称外部独立盲测，已消费留出不复用为新首次测量。十三类真实链路另逐类覆盖，不能用这80条替代单类边界。
- 性能固定36组：兼容控制路径的“普通任务停点提交”开关关/开 × C1/5/20 ×3批 =18组；新增目标投影读取和纯只读恢复各 C1/5/20 ×3批 =18组。每组100计时样本+10预热，共3600/360；失败样本计入错误率，禁止合并不同场景分位。兼容路径同并发有至少2批P95劣化>10%阻塞；新目标读取P95≤1000ms，纯只读恢复P95≤2000ms，任一批超限阻塞，业务副作用符合fixture且错误为零。
- 性能请求使用固定真实持久任务和实际Spring/Agent/数据库；纯只读恢复不含模型等待，工具调用数按预期核对。模型规划耗时在真实80条中单列P50/P95、超时、尝试次数和总请求时长，不混进非模型性能对照，不把它冒称供应商首token。若新增UI布局/交互的适用性能需补测，提前在GR-07确认稿中固定方法，不把未测帧率写达标。
- 资源条件沿项目正常门槛，AG03最低内存豁免不自动延续。低成本前置不通过先修复环境，性能中干扰和资源不足如实判定，不能选择性剔除。
- 最终按新[验收流程](../../verification/acceptance-workflow.md)完成五维报告、精确候选隔离构建、必需真实链路、相应新APK/Maestro/Figma、失败与复验记录、共享回写及APK清理。适用全量覆盖稳定候选一次，受影响修复按证据选择表决定复验范围；旧证据无法证明等价则重跑。
- 全部完成后报告结果，再询问当次双仓 master 合并。方案授权、开发授权及AG03历史合并授权均不替代本次合并同意。
