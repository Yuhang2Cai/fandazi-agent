# 饭搭子上下文管理与指代消除重构计划

> 执行方式：使用 `executing-plans`，由同一主 Agent 顺序完成开发、自测、按步骤验收、修复和精确提交。项目用户规范优先于技能默认的多 Agent 流程。

**目标：** 让同一会话中的对象、限制、纠正和未完成事项可追溯地进入后续模型调用，使短指代、列表序数及远期回指能够正确绑定或明确澄清。

**架构：** 在现有 RunEngine 旁新增会话上下文模块，分别管理事件事实、派生工作状态、模型视图和指代结果。Spring 提供可信身份、输入来源和展示引用，Agent 生成有预算的上下文；业务资源和操作资格仍由 Spring 核验。

**技术栈：** 现有 Python/FastAPI、Pydantic、SQLAlchemy/MySQL、版本化 YAML 契约、Spring Boot/Java、Android/Kotlin、pytest/JUnit/Maestro；首期不增加向量数据库。

**规格：** [上下文与指代方案](../specs/2026-10-10-context-coreference-design.md)。日期：2026-10-10。状态：已获完整执行授权，CC-00 至 CC-07 已按步骤验收；CC-08 代码/安全通过但质量阻塞，继续 CC-09 关闭/影子接入；本文件中的命令是计划命令，预期不是实测结果。

2026-10-10 补充：规格 6.4 至 6.6 已按 `context-intent13-r1` 定义十三类各自的对象、限制、纠正、未完成事项、澄清与工具规则。下列任务引用同一规则源，并增加逐类事实、澄清、工具门控与验收步骤；不新增意图标签或业务工具。

## 实时执行进度

最后更新：2026-10-11 02:34（北京时间）。开发状态不等于冻结验收通过；单独验收报告具备必需证据后才勾选原步骤。项目共享副本与开发工作树同步更新，未合入 master。

| 任务 | 当前状态 | 已有证据与剩余事项 |
|---|---|---|
| CC-00 至 CC-03 | 已按步骤验收、已提交 | Agent `644258a`、`e2b5e45`、`767d9e2`、`01d0c16`；手机仓契约提交 `a4a40b9`；详见[验收报告](../../verification/context-coreference/2026-10-10-step-acceptance.md)。 |
| CC-04 | 已按步骤验收、已提交 | Agent `774b88c`、手机仓 `cf772fb`；真实展示引用往返及 Maestro 通过；此处移动端证据证明展示引用，不替代最终语义链路。 |
| CC-05 至 CC-07 | 已按步骤验收、已提交 | Agent `f8e16de`、`2e02be7`、`b698bd3`；预算、异步摘要、确定性指代及澄清恢复分别完成定向与隔离验收。 |
| CC-08 | 实现已提交，质量受阻 | Agent `25a3a89`；隔离组合 229 passed。修复后在线诊断：绑定准确率 88.89%、明确集覆盖 71.43%、必要澄清召回 90.91%，未达到 98%/80%/95%；模型自动绑定关闭，同一留出不冒充新未见样本。 |
| CC-09 | 已按步骤验收，精确提交处理中 | 冻结 `.runtime/cc09-r1`：897 passed/20 skipped，97.97 秒；源码编译退出 0，34 文件摘要一致，双仓契约实际核对。20 项真实服务场景未运行，留待 CC-10；详见[CC-09 单独验收报告](../../verification/context-coreference/2026-10-11-cc09-acceptance.md)。 |
| CC-10、CC-11 | 未开始验收 | 真实多轮服务链路、性能、最终 APK、完整隔离构建和交付尚未运行；合入 master 前仍须另行询问。 |

CC-09 执行检查点（前置已提交树 `25a3a89`，冻结验收已结束，当前增量待精确提交）：

| 步骤 | 当前状态 | 开发与冻结验收证据 |
|---|---|---|
| CC-09.1、CC-09.2 | 已按步骤验收 | 延迟供应器、同快照两层预算、十三类单问题及真实 SDK HTTP 正文核算；冻结路由 7 项、固定会话 5 项及原适配器回归通过。 |
| CC-09.3 | 已按步骤验收 | 原文/页面/绑定分离、冲突和排除、伪造 ID/人数/页码拒绝、原停点及预算口径澄清；冻结解释 11 项、执行组相关场景通过。 |
| CC-09.4 | 已按步骤验收 | 逐目标来源、目的及授权，复合恢复不重执、购买/支付两次确认、跨目标授权和库存数量拒绝；冻结 DAG 5 项及执行组通过。复合计划修订安全暂停，自动重规划仍属 AG-04。 |
| CC-09.5 | 已按步骤验收 | 真实输入/调用/合法完整响应/最终输出/闭合/纠正、原句审计版本回读、持久摘要触发；冻结账本 14 项、摘要 23 项、审计 1 项及执行组通过。 |
| CC-09.6 | 已按步骤验收 | 十三标签/十七工具/目的/阶段严格配置，拒绝先于 HTTP/inFlightWrite，禁止复合全局并集和旧确认消费修订；冻结策略 14 项及执行/DAG组通过。 |
| CC-09.7 | 已按步骤验收 | 查询/能力缺口零准备/写入、支持筛选与未知明示、比较一次预算回复；冻结执行组23项及原读取/购买/比较回归通过。 |

自测日志位于开发工作树 `C:/Users/caid0/.codex/worktrees/context-coreference/-Demo-master/.runtime/context-coreference/`：`cc09-interpret-green.log`、`cc09-exec-green2.log`、`cc09-combo1.log`、`cc09-combo-fix.log`、`cc09-dag-green.log`、`cc09-resume-green.log`、`cc09-read-green.log`、`cc09-combo2.log`。各组存在重叠，不相加为总体通过数量；模型/Spring 替身与真实数据库的证据范围分别保留。每个开发检查点、验收状态变化及提交后同步本节和项目 TODO。

02:22 补充检查点：边界/旧购买/比较/DAG 组合 `cc09-stage-green.log` 65 passed；复合购买恢复 `cc09-buydag-green.log` 28 passed；保留原因停点与预算口径组合 `cc09-wait-green.log` 56 passed；路由审计回归 `cc09-audit-green.log` 22 passed；真实 SDK 本地传输 `cc09-sdk-wire.log` 7 passed；独占 MySQL 005 迁移与原句/上下文版本回读 `cc09-audit-mysql.log` 1 passed。首次失败及修复日志均保留，不把合成工具边界称为真实 Spring 验收，也不把本地传输称为在线模型质量测量。配置四开关默认关闭，CC-08 阻塞不变。

## 1 基线与范围

| 仓库 | 本次核对的 master | 实施写入范围 |
|---|---|---|
| Agent，`D:/project/-Demo-master` | `7487751815a1c8166271f3892ad10f8a35f69c1a` | conversation、调用接入、受控契约副本、迁移、测试、实验和验收文档 |
| Android/Spring，`D:/project/phone-agent` | `3e5096b951a752d2d93a87b75dd6f8d745dbddbc` | 权威 contracts、可信消息与展示入口、必要客户端引用及测试 |

当前聊天位于旧功能分支，包含 AGENTS、UI 文档、Chroma 数据及大量未跟踪资料。本轮仅更新规格、此计划及项目 TODO；不切换旧工作区、不暂存其他文件。实施时重新核对两仓 master 和未提交文件，分别建立 `codex/context-coreference` 分支及隔离工作树；分支名冲突时先核对归属，不重置现有分支。

B2 已交付一次十三类单标签分类、`composite` DAG、目标关联及确认恢复。本任务沿用这些行为和现行阈值。既有验收报告记录 Agent 610 通过/20 跳过、Spring 202 通过、Android 387 通过；它们是旧版本证据，不能证明本次新增能力通过。共享服务尚未随 Git 合并自动切换，本任务使用独立服务端口、合成数据和独占验收窗口。

本期包括 AG 02 以及直接需要的 AG 05 多轮评测。记录待办与恢复停点、避免错误填槽属于本期；完整暂停/插入任务/恢复调度仍属于 AG 03，目标重规划属于 AG 04。ASR、系统推送、真实支付、核销、跨会话指代和全历史语义检索保持原排期。

## 2 全局约束与接口

- 意图顺序固定为原句高精度整句规则 → `decision-model-preview` → 原重型兜底 → `out_of_scope`；上下文解析不产生意图标签，不把重写文本送回第一层。
- 优先保留已知对象、限制、纠正和未完成事项，均有来源、范围及有效版本。模型提出自然语言解释，程序校验结构、引用与冲突；不能宣称程序证明了全部语义正确。
- 分层只改变模型视图。L2 小工具结果原样保留，大结果仅固定一行标识，不为大结果调用摘要模型；当前执行步骤仍需消费的结果不能提前省略。
- 按完整轮次及工具调用闭合组裁剪。固定提示、当前问题、必要事实、摘要、证据、输出预留和工具瞬时额度全部计量，摘要只计入一次。
- 指代结果不得含确认布尔、身份、价格、凭证或幂等键。资源存在、归属、实时资格及写入确认沿用 Spring 权威检查。
- 每次工具调用同时匹配实际白名单、当前意图/目标、类内目的和阶段。普通查询不得使用 WRITE_PREVIEW 或提交工具；能力缺口按规格 6.6 明示，不能用相近写工具补位。
- 会话事件和工作状态位于 Agent 独立库 `dianping_intent`；SQLAlchemy 的连接配置沿用现有环境变量。摘要、日志和测试不包含真实用户数据或密钥。
- 数据保留策略先在合成环境验证。草案的失活 24 小时、派生历史保留 30 天是建议配置，尚非生产留存授权；未确定生产策略时，真实用户的新增持久历史功能保持关闭。
- 开关分别控制事件采集、上下文注入、确定性绑定和模型绑定。默认关闭；合成环境先影子，再启用确定性绑定。模型自动绑定只有质量门槛达标后才可启用。
- 所有新增与修改的源码、配置及测试使用详细中文说明。保留旧 decisionNode、routerNode、SummaryNode 和历史实验基线。

对外调用收敛到以下接口，具体数据契约在 CC-00 冻结；其余索引、摘要队列和渲染器为内部实现。

```python
# 会话范围由可信入口提供；用户上传的 ID 或版本不能替代归属校验。
append_events(scope: ConversationScope, events: tuple[ConversationEvent, ...],
              expected_version: int) -> AppendResult
load_snapshot(scope: ConversationScope, version: int | None = None) -> ContextSnapshot
build_view(snapshot: ContextSnapshot, query: str, purpose: CallPurpose,
           budget: ModelBudget) -> ContextView
resolve(query: str, snapshot: ContextSnapshot,
        selection: SelectionRef | None = None) -> ResolutionResult
```

`ConversationScope` 包含 user_id/session_id/epoch；事件包含 source_id、可信 turn_seq、轮内 event_seq、run_id、trace_id、类型及受控正文。`ContextSnapshot` 包含会话版本、实体、展示、限制、纠正、未完成事项、历史与摘要来源。`ResolutionResult` 使用 resolved/ambiguous/missing/conflict/not_needed，绑定包含 mention、entity_key、resource_type、resource_id、source_refs、goal_ref；`goal_ref` 在 Planner 生成目标前只能是当前表达的局部引用，规划后须映射到真实 goal_id，不允许模型预造 DAG 目标。

## 3 任务顺序与验收域映射

默认顺序为 CC-00 → CC-01 → CC-02 → CC-03 → CC-04 → CC-05 → CC-06 → CC-07 → CC-08 → CC-09 → CC-10 → CC-11。依赖关系用于保证输入可用，不代表授权并行派 Agent。

| 新任务 | 交付结果 | 前置 | 原规格验收域 |
|---|---|---|---|
| CC-00 | 基线、数据及预期冻结 | 已合入 B2 | CC-S01 |
| CC-01 | 可信来源与版本化入口 | CC-00 | CC-S01、CC-S05 |
| CC-02 | 事件账本与并发版本 | CC-01 | CC-S02 |
| CC-03 | 四类必要事实及纠正投影 | CC-02 | CC-S02、CC-S04 |
| CC-04 | 展示顺序与客户端选择引用 | CC-03 | CC-S04、CC-S05 |
| CC-05 | 预算与三层视图中的近期、中期 | CC-03、CC-04 | CC-S03 |
| CC-06 | 远期异步分段摘要 | CC-02、CC-05 | CC-S03 |
| CC-07 | 确定性解析与澄清恢复 | CC-03 至 CC-06 | CC-S04 |
| CC-08 | 候选内模型解析及校准 | CC-07 | CC-S04、CC-S06 |
| CC-09 | 意图、抽槽、Planner 和回复接入 | CC-01 至 CC-08 | CC-S05 |
| CC-10 | 真实工具证据、多轮质量与性能 | CC-09 | CC-S06 |
| CC-11 | 精确树构建、提交与交付 | CC-10 | CC-S07 |

十三类行为覆盖按下表交付，所有行均为待实施/待验收。规格 6.5 是自然语言规则源，实施后的 `config/conversation_intent_policy.yaml` 是对应运行配置源；不能另写一套更宽松的工具权限。

| 规则类别 | 需要贯穿实现的重点 | 实施任务 | 必需验收 |
|---|---|---|---|
| greeting | 无业务取证；保留 B2 退款等待问候取消特例 | CC-03、CC-07、CC-09 | 无关对象不注入，特例回归 |
| chitchat | 有界话题与偏好，不能误填旧槽位 | CC-03、CC-07、CC-09 | 无工具业务事实臆造、无错误恢复 |
| store_recommendation | 城市/位置与预算口径、门店列表及排除 | CC-03 至 CC-05、CC-07、CC-09 | 无定位不声称附近，未验证条件明示 |
| deal_recommendation | 套餐/门店关联、比较集及使用规则 | CC-03 至 CC-05、CC-07、CC-09 | 2–3 比较、纠正和零报价/下单 |
| store_info | 分店与字段，页面/语言冲突 | CC-03、CC-04、CC-07、CC-09 | 同名分店澄清、详情缺项不编造 |
| review_query | 门店/套餐评价过滤，发布等能力缺口 | CC-03、CC-07、CC-09 | 正确 storeId/dealId，不借投诉写评价 |
| group_buy_order | 订单/券/商品分开，查询/购买/支付分开 | CC-03、CC-04、CC-07、CC-09 | 改数量重报价，两次确认、不重建旧单 |
| coupon | 优惠券与团购券分开，适用对象及只读 | CC-03、CC-07、CC-09 | 无领取/抵扣、无误填 voucherId |
| refund_after_sale | 咨询/状态/申请分开，券与原因停点 | CC-03、CC-07、CC-09 | 纯查询不准备/申请、未到账不宣称到账 |
| complaint | 对象/正文修订、提交与查询分开 | CC-03、CC-07、CC-09 | 改正文重新确认、查结果不重新提交 |
| faq | 规则主题、解释与具体资源处理分开 | CC-03、CC-07、CC-09 | 规则无匹配明示、不查询无关私人资源 |
| out_of_scope | 明确边界、可纠正兜底、旧任务停点 | CC-03、CC-07、CC-09 | 范围外零工具，支持业务歧义另行澄清 |
| composite | 每目标对象/限制/停点与工具权限 | CC-03、CC-07、CC-09 | goal_id 级门控，部分缺能力不吞目标 |

CC-08 的候选模型不得改变上述意图或权限，CC-10/CC-11 验证全部十三类的逐项覆盖及真实链路。每类事实、限制、纠正、停点与副作用指标分开报告，不能只报总体均值。

每项任务中的开发测试不等于验收。先固定源码、配置、数据和规格版本，再进入同一主 Agent 的验收阶段，记录命令、退出码、实际结果和脱敏证据；修复须退出冻结并重跑受影响场景。步骤状态先写验收报告，退出冻结后再回写本计划。

## 4 逐项任务

### CC-00 基线与验收输入冻结

**文件：** 更新本计划、对应规格；新增 `tests/fixtures/context-coreference/manifest.yaml`、`development.yaml`、`calibration.yaml`、`heldout.yaml`、`docs/verification/context-coreference/2026-10-10-step-acceptance.md`。实施时创建这些文件，当前不制造空测试集。

- [x] CC-00.1：重新记录双仓 master、分支起点、dirty 清单、运行服务与设备归属；从 master 建立隔离开发工作树。
- [x] CC-00.2：冻结上述类型、2.1 契约、旧 2.0 恢复策略、开关、模型预算配置与留存策略适用环境。修正 Java 旧版本注释和真实编码不一致的接入预期。
- [x] CC-00.3：编制 240 个合成多轮场景，开发 80、校准 40、严格留出 120；按会话模板与对象组合隔离，标明对象、意图、限制、预期澄清、允许及禁止工具、业务状态变化。
- [x] CC-00.4：冻结分母、质量和性能门槛；核对所有规格条款都映射到下列任务及至少一个场景。样例不能靠读取当前实现生成预期。
- [x] CC-00.5：以规格 `context-intent13-r1` 冻结十三类规则矩阵及类内 purpose 枚举。为每类配置至少六个场景（三个开发、三个留出），共至少 78 个纳入原 240 总量；覆盖六类行为，记录 expected_intent/purpose、四类事实、澄清、允许/禁止工具、必需证据、业务增量及 capability_gap，且校验标签恰好等于 master 的 INTENT_NAMES。

**通过条件：** 来源、目标范围、关键决策和验收输入均可复核；旧协议与新协议行为明确；十三类规则六项要素完整、每类场景配额满足且没有无效工具名；能力缺口有明确预期，未解释共享依赖为零。默认合成环境失活/保留参数使用 24 小时/30 天，生产开关关闭；模型窗口及 token 估算须绑定部署配置，缺有效预算配置时拒绝启用对应调用路径。

**证据：** 双仓提交号、写集、配置摘要、数据 manifest、场景映射及冻结报告。核对命令为 `git rev-parse master`、`git status --short`、`git log master -6 --oneline`，分别在两仓运行。

### CC-01 可信消息来源与 2.1 入口

**Agent 文件：** 修改 `service/models.py`、`service/contracts.py`、`service/app.py`、`service/streaming.py`；新增 `config/contracts/agent-protocol-v2.1.yaml`；更新 `manifest.yaml` 和 `tests/test_cross_repo_contracts.py`，新增 `tests/test_context_protocol.py`。

**Spring 文件：** 权威 `contracts/agent-protocol-v2.1.yaml`；修改 `AgentGatewayService.java`、`AgentRunRequest.java`、`HttpAgentServiceClient.java`、`AgentProtocolValidator.java`、`AgentSession.java`、`AgentSessionService.java`；新增同包 `AgentConversationSourceService.java` 和迁移 `backend/src/main/resources/db/migration/V2026101001__conversation_context_sources.sql`。上述 Java 位于 `backend/src/main/java/com/fandazi/feature/agent/`；新增 `AgentConversationSourceTest.java` 和 `AgentContextProtocolTest.java` 到对应测试包。CC-00 核对迁移号没有被其他工作占用。

- [x] CC-01.1：先以契约测试固定 2.0 拒绝新增字段、2.1 接受合法来源并拒绝伪造身份/授权、双方契约原始字节一致。
- [x] CC-01.2：Spring 在归属校验后事务性签发 sourceMessageId、conversationEpoch、turnSequence；同一展示重试键和正文复用来源，不同正文冲突；无展示键时按真实输入签发，不猜重试身份。
- [x] CC-01.3：签发顺序独立于模型完成顺序；来源与历史记录关联，历史故障标记继续保留。记录幂等与业务请求幂等分别处理，不因来源复用自动重执或取消业务。
- [x] CC-01.4：在现有 `/internal/v2/agent/runs` 按 schemaVersion 严格分派 2.0/2.1 校验，事件回传请求对应版本；Spring 显式配置发送版本。2.1 定义 conversationSource、presentationEvidence、selectionRef、clarificationRef 的严格结构及 `inputKey=context_reference`；上下文结构只接收 Spring 核验后的公开引用。保持 1.1 卡片/工具独立，不把它们改成内部入口版本。

**通过条件：** 实际 HTTP 请求和 NDJSON 均与选定契约一致；并发输入顺序可复核；2.0 的调用结构及已验收正确链路兼容，缺可信顺序时不启用序数自动绑定。纯查询禁提交等工具门控同样覆盖兼容路径，不能以兼容名义保留已识别错误副作用。同一 run 的上下文协议不能中途静默切换，旧活动 run 先按原版本结束。运行检查点保留 `intentSchemaVersion=2.0` 并单独保存上下文策略版本。

**验收命令：** Agent `python -m pytest tests/test_context_protocol.py tests/test_intent13_protocol.py tests/test_cross_repo_contracts.py -q`；Spring `mvn -Dtest=AgentConversationSourceTest,AgentContextProtocolTest,AgentProtocolBoundaryTest test`。

**证据：** 真实请求脱敏字段、双仓 SHA256、来源并发测试、版本拒绝和恢复结果。不得只凭 Java `schemaVersion()` 方法判定真实线上版本。

### CC-02 会话事件账本与并发控制

**文件：** 新增 `conversation/__init__.py`、`conversation/models.py`、`conversation/store.py`、`database/schema/004_conversation_context.sql`、`tests/test_conversation_store.py`；修改 `service/providers.py` 装配。测试显式使用隔离 MySQL，不用 SQLite 代替生产并发结论。

- [x] CC-02.1：编写并实际触发跨用户/会话/epoch 隔离、重复来源正文冲突、同版本竞争及慢提交覆盖的失败断言。
- [x] CC-02.2：实现事件、工作版本、实体/展示投影及摘要表结构；唯一键同时包含 scope 和来源。事件追加与工作版本 CAS 在同一事务提交；返回 accepted/duplicate/conflict，不静默最后写入覆盖。
- [x] CC-02.3：支持指定版本快照、重复事件重放及来源缺口标记；禁止把 runId 锁当会话并发锁，模型调用不持有数据库锁。
- [x] CC-02.4：实现 epoch 失活、派生数据到期清理与重建；清理不删除运行检查点、业务交易及待核查写入事实，失活后按策略要求重新确认旧语境。

**通过条件：** 同来源同正文不重复追加，同来源不同正文返回冲突；两个旧版本提交最多一个成功；新 epoch 不召回旧实体，后台迟到提交无效；缺口不被伪装成完整历史。

**验收命令：** `python -m pytest tests/test_conversation_store.py -q`。保留 MySQL 隔离库标识、事务冲突结果、重复迁移/重放及受控时间清理证据；凭据仅来自环境变量。

### CC-03 已知对象、限制、纠正与未完成事项

**文件：** 新增 `conversation/facts.py`、`conversation/projection.py`、`tests/test_conversation_facts.py`；扩充 `conversation/models.py`，接入 `service/engine.py`、`service/dag_runtime.py` 的公开结果和运行停点。

- [x] CC-03.1：冻结事实类型和转换测试：backend_verified 对象、用户未核验名称、字段限制、否定/撤销、作用域、任务停点及其 source_refs。
- [x] CC-03.2：对象仅从校验通过的后端公开结果登记；名称提及无 ID 时保持未核验，不升级为交易对象。工具结果保留受控投影，不复制 prepared 凭证。
- [x] CC-03.3：模型提出限制及纠正候选，要求原文 span、字段、操作和目标范围；代码验证 span、类型、引用与冲突。不确定时保留原句及 unresolved 状态，不直接替换已生效约束。
- [x] CC-03.4：纠正追加 supersedes 关系而不抹历史；“这次可以辣”只影响本次目标，不改长期偏好。未完成事项来自 waiting_input/waiting_confirmation/未完成 DAG 目标/inFlightWrite，区分运行成功和用户目标完成。
- [x] CC-03.5：按十三类规则分别构建事实投影；查询/写入目的不能由历史动作自动继承。覆盖人均与总价、人数与数量、优惠券与团购券、订单与报价、一般投诉无订单、每目标限制，以及不向问候/闲聊注入私人交易正文。变更对象/数量/原因/投诉内容后记录旧确认失效，私有凭证不进入投影。

**通过条件：** 已知对象来源可查、纠正有明确作用对象、限制保留否定；未完成状态不能由摘要自造；长期记忆授权和有效期不变。

**验收命令：** `python -m pytest tests/test_conversation_facts.py -q`。证据包含事实变化前后、原文 span、来源和零授权字段断言。

### CC-04 展示列表与选择引用

**文件：** 新增 Agent `conversation/presentation.py`、`tests/test_conversation_presentation.py`；修改 2.1 契约的公开展示元数据。Spring 新增 `AgentPresentationService.java`、`AgentPresentationTest.java`，接入 `AgentGatewayService.java`、`AgentCardEnrichmentService.java`、`AgentContractCompatibility.java`。Android 修改 `android-app/app/src/main/java/com/fandazi/app/feature/agent/` 下 `AgentModels.kt`、`AgentRepository.kt`、`HttpAgentRepository.kt`、`AgentRenderRows.kt`、`AgentViewModel.kt`；新增对应 `AgentPresentationReferenceTest.kt`。

- [x] CC-04.1：Spring 根据最终重查后可公开的卡片登记 presentationId、版本、实体类型、有序 ID、sourceMessageId/来源事件，不登记被过滤掉的卡片。
- [x] CC-04.2：Android 保留服务端列表顺序与展示引用，发送后续消息时携带当前关联引用；分页/重排不能沿用旧顺序。无需新增页面或按钮，若实际需要新 UI 则另纳入 Figma 验收。
- [x] CC-04.3：客户端只提交引用与可选 ordinal/选中资源，Spring 从已登记列表推导绑定，拒绝任意候选数组、旧 epoch、错误版本、越界序号和跨用户引用。
- [x] CC-04.4：区分“后端已发送”“客户端关联了该列表”和“用户实际看见”；客户端引用不证明用户视觉注意。无唯一关联列表的“第二个”澄清，不按最近完成的请求猜。

**数据交接：** 最终展示记录由 Spring 持有。下一轮 Spring 在 2.1 的 presentationEvidence 中提供本轮关联列表的已核验有序公开 ID 与来源，Agent 幂等导入自身展示投影；客户端不能直接填充该字段。历史多列表回指从已导入登记记录查找，未同步的历史列表保持缺失，不跨库直读或伪造补全。

**通过条件：** A/B/C 的第二项唯一绑定 B；并发列表迟到、页面重排、进程恢复和历史列表引用均不串用；旧客户端缺引用时保守降级。

**验收命令：** Agent `python -m pytest tests/test_conversation_presentation.py -q`；Spring `mvn -Dtest=AgentPresentationTest,AgentCardEnrichmentTest test`；Android 在 `android-app` 执行 `./gradlew.bat :app:testDebugUnitTest --tests com.fandazi.app.feature.agent.AgentPresentationReferenceTest`。

**证据：** 服务端登记顺序、客户端往返引用、无效引用拒绝记录及受影响恢复测试。

### CC-05 模型预算与近期、中期上下文

**文件：** 新增 `conversation/budget.py`、`conversation/context.py`、`config/conversation_context.yaml`、`tests/test_context_budget.py`、`tests/test_context_layers.py`。

- [x] CC-05.1：实现每个调用用途的窗口/输出预留/固定包装/误差余量计量入口；精确 tokenizer 或保守估算均带版本，不按中文字符除四。
- [x] CC-05.2：实现 L1 完整轮次、L2 用户原文和助手事实投影及有界必要事实区；分类、抽槽、规划、回复使用相同快照按各自预算渲染。
- [x] CC-05.3：固定 L2 工具规则，小结果正文原样，大结果程序生成一行来源标识；分别测阈值以下、等于、以上，断言无额外模型调用。阈值由预算校准后在 CC-00 冻结配置的受控更新中记录，不伪称原文给定值。
- [x] CC-05.4：超限时先移除不相关材料，再按闭合轮次裁剪；不能静默丢关键纠正或确认事实。最小可靠输入仍超限时返回 context_too_large，不发送已知超限请求。按需读取历史证据单独计入预算，不默认恢复大结果。

**通过条件：** 完整序列化请求加预留不超窗口；调用/结果配对合法；同快照、用途与预算输出确定；极长用户输入不截断后执行交易。

```python
def test_large_middle_result_uses_one_line_without_model(fixture_context):
    """验证历史大结果仅在模型视图省略，既有来源仍可取证且不调用摘要模型。"""
    small, equal, large = fixture_context.render_threshold_cases()
    assert small.body == small.original_body
    assert equal.body == equal.original_body
    assert "\n" not in large.body and large.source_ref in large.body
    assert fixture_context.summary_model_calls == 0
    assert fixture_context.load_original(large.source_ref) == large.original_body
```

以上夹具方法在本任务测试中实现，输入固定为同一受控正文和三档冻结阈值；不能让夹具复制被测渲染逻辑生成期望。

**验收命令：** `python -m pytest tests/test_context_budget.py tests/test_context_layers.py -q`。证据包括阈值配置、计量明细、中英混排/超长请求及正文对照。

### CC-06 远期异步分段摘要

**文件：** 新增 `conversation/summary.py`、`tests/test_conversation_summary.py`；修改 `conversation/store.py`、`service/app.py` 的生命周期装配。

- [x] CC-06.1：冻结完整已关闭轮次的摘要范围、sourceHash、policyVersion；队列持久化，不仅使用临时协程。
- [x] CC-06.2：worker 以租约领取任务，设置有限重试并在进程重启后恢复；只从原始受控事件生成摘要，不从旧摘要再次生成。
- [x] CC-06.3：验证结构、引用、长度及结构化关键事实；摘要段和 summary_through_seq 在同一事务按版本提交；失败、过期租约、源哈希变化和 epoch 变化均不推进边界。
- [x] CC-06.4：测摘要生成期间新轮追加、用户纠正、两 worker 竞争、提交前崩溃；前台继续遵守硬预算，下一轮才能使用已提交摘要。

**通过条件：** 相同范围幂等提交，失败不丢原始事件；旧 epoch 摘要不回灌；引用被纠正时旧摘要不提供失效事实。摘要生成不承担实时大工具结果压缩。

**验收命令：** `python -m pytest tests/test_conversation_summary.py tests/test_context_layers.py -q`。证据包括失败与重启记录、范围/哈希、边界前后值及事务竞争结果。

### CC-07 确定性指代与澄清状态

**文件：** 新增 `conversation/resolver.py`、`conversation/clarification.py`、`tests/test_coreference_rules.py`、`tests/test_coreference_clarification.py`；修改 `service/engine.py` 的歧义门控和独立澄清状态。

- [x] CC-07.1：实现明确 ID、唯一可信选择、唯一关联列表序数及唯一类型焦点的绑定；保留原始 mention 和来源，跨列表/类型/版本冲突返回明确状态。
- [x] CC-07.2：结合当前问题筛选已生效限制、排除项和纠正，不使用永久的“页面永远优先”规则；“不是这家”不能被页面 ID 覆盖。
- [x] CC-07.3：澄清引用绑定候选集、scope、版本及原 run；回答只从合法候选选择，版本失效则重新澄清。保存原业务 phase，澄清答案不得直接填成退款原因或投诉正文。
- [x] CC-07.4：已存在有效业务确认优先沿原可信确认路径处理；疑似新任务表达保留原任务并询问处理方式，不自动实现 AG 03 调度。明确范围外问题不因含代词而被强制追问业务对象。
- [x] CC-07.5：逐类验证澄清的必要性和最小范围；列表查询不强制索取 ID，具体对象冲突才追问，缺业务能力不伪装为用户缺信息。保留退款等待纯问候的 B2 特例；变更确认内容优先使旧摘要失效，不能把旧 confirmationAccepted 应用于新对象。

**通过条件：** 规格确定性场景全部正确，歧义场景不猜；未确认写工具调用为零；澄清后仍需原有业务确认，inFlightWrite 核查优先级不变。

**验收命令：** `python -m pytest tests/test_coreference_rules.py tests/test_coreference_clarification.py tests/test_refund_greeting.py -q`。证据含输入、原任务 phase、候选、绑定/追问及工具调用清单。

### CC-08 候选内模型解析与影子校准

**文件：** 新增 `conversation/model_resolver.py`、`tests/test_coreference_model.py`；新增 `tests/run_context_coreference_evaluation.py` 并扩展冻结夹具格式。

- [x] CC-08.1：确定性证据不足时，最多一次模型在受控候选集内输出候选键、提及及来源；模型不得新增资源 ID、业务状态或授权字段。
- [x] CC-08.2：校验 JSON、候选成员、类型、来源和冲突；异常、超时、非法字段、候选外输出或低可信度返回澄清，不调用第二次模型猜选。
- [ ] CC-08.3：先仅记录影子结果；用 40 个校准场景确定自动绑定策略，冻结 resolver/prompt/config 版本后才运行 120 个留出场景。自报 confidence 只作信号，不作为概率保证。
- [x] CC-08.4：分别报告候选召回、自动绑定准确率与覆盖率、必要澄清召回、无谓澄清、调用和 token 成本；未达标保持模型绑定影子模式，不能靠拒绝全部问题达标。

**通过条件：** 安全必需集通过；自动绑定准确率 ≥98%、明确可解析集覆盖率 ≥80%、歧义集必要澄清召回率 ≥95%，报告实际分母和区间。阈值仅从校准集选择，不使用留出结果反调策略。

**验收命令：** `python -m pytest tests/test_coreference_model.py -q`；评测入口本任务实现参数 `--split calibration|heldout --mode shadow|active --output <路径>`，真实模型运行须显式选择并记录版本。离线替身和在线模型结果分别记录。

**证据：** 校准过程、冻结摘要、逐例影子结果及失败样例，实验追加到统一实验文档。

CC-08 实测状态（2026-10-11）：CC-08.3 已执行校准和原留出，质量门槛未通过，整体待验收；同一留出修复后只作诊断回归。模型自动绑定关闭，不改以上通过条件。代码/安全隔离快照 229 passed；详情见按步骤报告及 CC08-COREFERENCE-R1/R2。后续接口开发沿关闭/影子模式继续，最终合并仍受此质量阻塞约束。

### CC-09 意图、抽槽与 DAG 统一接入

**文件：** 修改 `service/engine.py`、`service/providers.py`、`service/state.py`、`service/dag_runtime.py`、`service/recommendation.py`、`intent/orchestrator.py`、`intent/decision_model_adapter.py`、`intent/router_fallback_adapter.py`，必要修改 `service/models.py`、`dag/models.py`、`dag/planner.py`；新增 `conversation/session.py`、`conversation/intent_policy.py`、`config/conversation_intent_policy.yaml`、`tests/test_context_routing.py`、`tests/test_context_execution.py`、`tests/test_context_intent_policy.py`。

- [x] CC-09.1：分类接口增加可选 `context_supplier`，只在原句本地规则未命中后执行；延迟取得同一快照及解析结果，避免规则命中场景无谓增加模型调用。供应器失败依规格降级或澄清，不能换原句重跑第一层。
- [x] CC-09.2：快/重分类器增加可选上下文参数；同一次分类使用同一快照与核心事实，按模型预算分别渲染，保持一次 `questions.intent`、十三标签与原阈值。没有上下文的调用兼容旧接口和测试替身。
- [x] CC-09.3：抽槽显式区分原句、页面选择和已验证绑定，移除页面选择无条件覆盖对应对象的旧行为；发现冲突时澄清而不静默选 ID。
- [x] CC-09.4：Planner 使用按目标关联的绑定与来源；执行前验证目标到资源对应关系，禁止一个全局 storeId 覆盖多个目标。完成的 DAG 节点不因上下文更新重执，现价和资格继续工具重查。
- [x] CC-09.5：统一记录用户输入、公开工具事实、最终卡片/答复、停点和纠正；按 source_id/轮内顺序幂等追加。意图审计失败继续非阻断；必需写检查点失败继续停止。闲聊/回答按用途获取视图，不能声称未执行的工具已成功。
- [x] CC-09.6：将十三类 purpose/阶段/工具规则落入严格版本化配置，加载时核验标签全集及 17 工具子集；类内 purpose 来自原文和受控上下文的结构化判断并经一致性校验，不能用新关键词意图分类器。字段不明时澄清，不把历史写目的当默认值。在统一 `_call` 前及 DAG 计划执行前检查 intent/purpose/phase/goal_id、对象来源和确认版本；参数还须通过原 schema。DAG 只能用目标关联允许集，不能按 composite 的全局并集放行。非法或缺失规则时不执行业务工具。
- [x] CC-09.7：实现能力缺口及纯查询分流，退款进度/投诉结果查询不得进入原申请/提交流程，评价发布不得转投诉；独立支付缺合法凭证时不重建订单。已支持筛选字段按 schema 接入，未支持条件保持未验证并明确回复。所有相关变更限于规格规则，不新增业务工具或调整十三类标签阈值。

**接口约定：** `ProductionClassifier.decide(query, trace_id, context_supplier=None)` → `IntentDecisionOrchestrator.decide(query, trace_id=None, context_supplier=None)`；内部供应器返回单份 ContextSnapshot/ResolutionResult，快/重适配器使用 `classify(query, context=None)`。上下文内部状态不写回旧严格 request.context；来自 2.1 的可信字段先转内部类型。

工具策略接口为 `evaluate_tool_call(intent, purpose, phase, goal_id, tool_name, provenance, pending_action) -> ToolPolicyDecision`，由 `conversation/intent_policy.py` 实现；结果为 allow/clarify/unsupported/deny 及稳定原因码。allow 只代表通过该层策略，仍需原工具 schema、身份、凭证和幂等验证。配置版本与 purpose、目标来源写入私有检查点和脱敏评测记录，不下发凭证。

**通过条件：** 第一层只看原句；快/重模型证据一致；十三类事实/澄清/工具规则符合矩阵，工具越类、查询越权准备/提交、跨目标复用授权均为零；单/复合目标绑定正确；取消、确认、过期凭证、跨用户和写入不明的 B2 正确行为无回归；原审计保留原句及上下文版本引用。模型入口误分类和类内 purpose 误判分别报告，不能借门控通过宣称分类准确。

**验收命令：** `python -m pytest tests/test_context_intent_policy.py tests/test_context_routing.py tests/test_context_execution.py tests/test_intent_orchestrator.py tests/test_decision_model_adapter.py tests/test_router_fallback_adapter.py tests/test_agent_service_api.py tests/test_agent_service_dag.py tests/test_refund_greeting.py -q`。

**证据：** 模型实际输入脱敏结构、上下文版本、每目标绑定、真实状态恢复及所有禁止副作用断言。模型提示词输入变化必须另记实验版本，不能沿用原 B2 准确率结论。

### CC-10 多轮真实链路与性能验收

**文件：** 新增 `tests/test_context_e2e_live.py`；扩展 `evaluation/models.py`、`evaluation/scorers.py`、`evaluation/runner.py`；Spring 新增 `AgentContextEvidenceTest.java`；手机新增 `android-app/maestro/context-coreference.yaml`。结果写入 `tests/results/` 或忽略的 `.runtime/`，可读指标写入统一实验文档及单独的验收报告。

- [ ] CC-10.1：冻结候选版本后对照 B2 基线、仅近期窗口和完整方案，使用相同合成会话前缀与同版模型；留出集不能回写预期。
- [ ] CC-10.2：检查正确工具和真实调用。逐场景预置允许/必需/禁止工具、对象参数、授权及预期状态；串联 Agent 发送、Spring 接收/执行和业务结果。复用 user/session/run/trace/task/actionVersion 及幂等键形成关联，不改现有业务幂等语义；请求重试次数另记，不能把重复 HTTP 接收计成重复业务执行。
- [ ] CC-10.3：通过实际服务完成“推荐 → 第二个 → 修改限制 → 多列表澄清 → 远期回指 → 报价 → 取消”等场景；复合任务分别验证目标绑定、两次确认及恢复。验证工具异常、响应丢失、摘要中断和数据库冲突，核对订单/退款/投诉实际增量。
- [ ] CC-10.4：固定服务、设备、数据、缓存及并发 1/5/20，无新增模型调用路径每档预热 10、采样 100、重复 3 批；在线模型使用同一留出集交替对照。统计首条有效内容/完整耗时 P50/P95、token、调用量与错误率。
- [ ] CC-10.5：使用冻结源码对应的新 APK 跑 Maestro，对照已确认 Figma 检查澄清、候选顺序、历史恢复和键盘场景。设备和服务在验收窗口由本任务独占，不改变其他任务环境。
- [ ] CC-10.6：逐类输出六项规则的覆盖和通过证据，核对每类至少六个合成场景、至少三个留出场景；分别报告真实模型意图、purpose、指代、澄清、工具与业务结果。无工具类、准备类、四种写动作和能力缺口都要有禁止副作用证据；保留 B2 已知误判，未支持结果记未完成/不支持，不从端到端分母中悄悄删除。

**通过条件：** 质量满足 CC-08 门槛，确定性和授权必需集全部通过；跨用户泄漏、候选外 ID、跳过确认、错误目标写入均为零。工具调用记录只有发送证据时不能判执行成功；写入结果不明时必须保留 uncertain 状态且不得自动重发。无需新增模型的路径若三批中至少两批 P95 退化 >10%，归因修复后复验；模型路径单列新增成本与收益。

**验收命令：** `python -m pytest tests/test_context_e2e_live.py -q`，按该文件显式配置隔离在线环境；评测入口 `python tests/run_context_coreference_evaluation.py --split heldout --mode active --output tests/results/context-coreference-heldout.json`；Spring `mvn -Dtest=AgentContextEvidenceTest test`；Android `maestro test android-app/maestro/context-coreference.yaml`。在线前置不足即记受阻，不将 skip 计通过。

**证据：** 逐例预期与实际、服务端调用与执行关联、业务状态前后、原始失败和修复复验、截图及性能固定条件。真实业务状态核查与模型回答评分分开。

### CC-11 隔离构建、精确提交与交付

**文件：** 更新本计划、对应规格、`docs/TODO.md`、统一实验记录和单独的验收报告；必要更新双仓部署文档与配置说明。

- [ ] CC-11.1：冻结两仓精确拟提交树，在不修改开发工作区的隔离快照验证可构建；记录缺依赖的首次失败，只补最小依赖并重新冻结复验。
- [ ] CC-11.2：Agent 运行 `python -m pytest tests -q --disable-warnings --tb=short` 与 `python -m compileall -q conversation intent dag service evaluation`；Spring 运行 `mvn test`、`mvn -DskipTests package`；Android 运行 `./gradlew.bat :app:testDebugUnitTest :app:lintDebug :app:assembleDebug :app:assembleDebugAndroidTest`。工具使用 CC-00 记录的实际解释器/JDK/Maven，不假设 PATH 配置。
- [ ] CC-11.3：安装最新验收 APK，复验受影响链路；按 AGENTS 清理已替代与临时 APK，记录保留包 SHA、删除数量/大小、磁盘前后值和未清理原因。未构建或未通过时保留最近可用包。
- [ ] CC-11.4：分别报告需求符合性、代码质量、实际运行、源码可构建性和适用性能；列明模型绑定是否仍影子、生产留存及部署开关、未运行环境和 B2 原有误差。
- [ ] CC-11.5：精确提交已验收增量，记录双仓提交号和依赖顺序；退出冻结后回写计划。无阻塞问题时再询问本次是否合入 master，收到明确同意才合并；合入后部署另按实际授权处理。

**通过条件：** 必需步骤全部有有效证据，拟提交源码可构建，生产代码与已验收 APK 对应，未混入旧 dirty；未运行项没有被勾选。模型绑定未达门槛时，该启用子项保持未完成，不能以影子可运行代替自动绑定交付。

## 5 阶段交付与退出条件

| 阶段 | 任务范围 | 可评审结果 | 下一阶段条件 |
|---|---|---|---|
| A 事实基础 | CC-00 至 CC-04 | 可信来源、账本、四类必要事实、展示顺序 | 隔离/幂等/并发/展示引用验收通过 |
| B 历史视图 | CC-05 至 CC-06 | 有预算的 L1/L2/L3 及摘要恢复 | 工具大结果规则、硬预算、事务边界通过 |
| C 指代能力 | CC-07 至 CC-09 | 绑定、澄清、模型影子和完整调用接入 | 规则路径及既有 B2 回归通过，模型启用受门槛控制 |
| D 综合交付 | CC-10 至 CC-11 | 实测质量/性能、真实工具证据、精确提交 | 必需链路和隔离构建通过，遗留项明确 |

阶段内按任务保留小步提交；每次提交只纳入本任务增量及已经验收的必要依赖。全量回归集中在 CC-11，前面运行定向和阶段组合测试，不为每一小步重复无关设备安装与全量测试。

执行记录以 docs/verification/context-coreference/2026-10-10-step-acceptance.md 为准；未勾选步骤保持未完成，共享部署未切换。
