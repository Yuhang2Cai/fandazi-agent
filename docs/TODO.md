# 饭搭子项目待完善任务清单

更新日期：2026-10-27（本次更新AG06/AG07）。共享范围：Agent、Spring 后端、Android 及项目验收。此文件是项目待办入口，各会话接续工作时先核对本清单及对应规格、实际代码和最新验收报告。

当前已有意图路由、业务工具、DAG 执行、运行状态持久化、补槽与确认、聊天 SSE、登录鉴权和部分长期偏好能力。以下任务用于补齐能力和交付证据，不表示这些基础需要重建。优先级是建议顺序，列入清单不等于已授权实施或已确认上线范围。

**历史安排（2026-10-23）：AG01—AG05 及验收流程 v2 已完成；AG05 在取得本次明确授权后已快进合入两个 `master`。AG05 最终 33 项硬动作通过：生产模型/工具/Spring/双 MySQL、十三类最小冒烟、Android 当前 APK Maestro、唯一写入回读、全量回归和隔离构建均有有效证据。统一性能仍未达标：候选直连 C5 首内容 P95 `31,482.607 ms`，未达原冻结 30 秒，C20 未运行；用户已明确决定先达到可用状态，该债务转入 AG06，原失败、阈值和未运行边界全部保留。Agent `master` 已包含 `e0dcf04`，Phone/Spring `master` 已到 `1dd17b0`。** [AG05方案](superpowers/specs/2026-10-18-ag05-end-to-end-evaluation-design.md) · [可用性放行补充决策](superpowers/specs/2026-10-22-ag05-usability-release-addendum.md) · [AG05任务拆解](superpowers/plans/2026-10-18-ag05-end-to-end-implementation.md) · [AG05-11报告](verification/ag05-end-to-end/ag05-11/acceptance.md) · [合入报告](verification/ag05-end-to-end/ag05-11/master-integration.md)。

**当前安排（2026-10-27）：AG06可用性范围已通过并获批合入双master（Agent 8eed532 / Phone e6877e2）；原10%和性能失败/未测继续作为PD01—05延期。AG07已采用r2方案继续开发，00及00-E完成，01开发中。**

## 近期任务

后续开发统一执行 [项目级验收流程](verification/acceptance-workflow.md)（2026-10-15 用户确认生效），对应规则已写入 [AGENTS.md](../AGENTS.md)：每步定向、阶段组合、最终适用全量与隔离构建，按版本及影响范围复用有效证据；必需验收不得省略，步骤结果及时同步，合入 master 前仍须取得当次明确同意。

### AG 01 意图识别实验收尾与接口冻结

- [x] 完成 B2 方案选择、适用验收与双仓 master 合并。
- 优先级与状态：已完成本轮适用范围；2026-10-10 用户确认并核对 master，Agent 为 `7487751`、Android/Spring 为 `3e5096b`。
- 保留事项：B2 已接受的退款状态误分类、有限样本性能结论和共享旧环境切换延期仍有效；Git 合入不等于旧环境已部署新版，不将这些事项改写为已解决。
- 完成标准：在统一实验记录中写明数据规模、控制变量、命令、实测指标和取舍；按项目规范完成适用测试、隔离构建和按步骤验收，记录精确提交与遗留项。合入 master 另须本次明确授权。
- 依据：[统一实验记录](experiments/intent-routing-experiments.md)；B2 双仓合入验收报告位于 `master:docs/verification/intent13-b2-master/2026-10-10-integration-report.md`，旧工作树未切换时使用 `git show master:docs/verification/intent13-b2-master/2026-10-10-integration-report.md` 读取。

### AG 02 会话上下文管理与指代消除

- 最新执行检查点（2026-10-12 01:01）：CC-11及双仓本次master合入闭合，合并后隔离回归通过。


- [x] 实现并验收会话内上下文与对象解析（本轮已确认范围；合入/部署分别另记）。
- 优先级与状态：本轮已按步骤验收并精确提交、获本次明确授权双仓合入master，合并后回归通过；生产留存/部署不自动开启。
- 本轮交付：按 CC-00 至 CC-11 顺序完成可信来源、事件账本、必要事实、展示顺序、上下文预算、分层压缩、异步摘要、指代解析与澄清，完成跨端接入及真实链路验收。旧双问题/1.2 协议假设已在方案中对齐为 B2 单标签及拟议 2.1 扩展。
- 必须保留：已知对象、限制、纠正和未完成事项，均带来源与作用范围；不确定的信息保留原文或澄清，不能写成确定事实。对象解析成功不等于获得业务操作授权。
- 逐类规则：技术方案 6.4 至 6.6 已补齐十三类的四类事实、澄清条件和按目的/阶段允许的工具；CC-09 的严格策略/类内解释/调用门控已实现并按步骤验收，原240中的逐类输入覆盖已审查，新增78项六规则组件冻结验收通过；十三类正常真实服务均通过，R4新留出完整方案39/39，历史失败保留，不将组件通过冒称78次真实服务通过。评价发布、退款进度和投诉结果等工具缺口明确提示，不自动增工具或进入写流程。
- 已确认规则：中层小工具结果原样保留，大工具结果替换为一行标识，按需读取原始证据；不额外生成大结果摘要。阈值在实施验收前冻结，当前活动步骤所需结果不能提前省略。
- 完成标准：按冻结用例验收跨轮指代、列表顺序、否定纠正、超预算、摘要失败、并发版本及会话隔离；记录准确率、澄清率、token 和耗时实测，不能以单轮路由通过替代多轮验收。
- 依据：[上下文与指代方案](superpowers/specs/2026-10-10-context-coreference-design.md)。

### AG 03 多轮任务切换与恢复

- [x] 在现有补槽、确认和运行恢复基础上完善任务生命周期。
- 最新检查点（2026-10-15）：60步骤、精确提交和本次双仓master集成已完成；合入后规格状态行摘要缺陷恢复原文，隔离104全过、master原失败1及编译通过；448/1179非文档对象无漂移，原失败及42基线skip保留；[集成报告](verification/ag03-task-lifecycle/2026-10-15-master-integration.md)。
- 优先级与状态：P1，前置AG01/AG02已合入；基于最新双仓master编制，Agent方案分支`codex/ag03-task-lifecycle`，本轮已隔离开发、按步骤验收并获本次明确授权合入双仓master。
- 已明确规则：继续保留task，在途run沿用、推荐结束后跟进新建run；明确插入时原任务暂停、新任务独立；歧义只问一个目标问题；取消只结束未执行流程，不能撤销已提交业务；恢复核对停点/资格并重新准备和确认。最多一个前台、五个暂停任务；只有明确登记返回指令才在查询完成后恢复焦点/展示停点，不自动执行业务。
- 必须保留：各任务的对象、限制、纠正和未完成事项按task/run/goal隔离；只撤销受影响任务的确认，普通有效确认不误撤销；跨用户/epoch拒绝、结果不明写入先核查，不能重复写入。
- 实施顺序：TL-00冻结 → TL-01协议 → TL-02目录 → TL-03控制命令 → TL-04工具/确认栅栏 → TL-05检查点恢复 → TL-06输入归属 → TL-07 Android → TL-08并发故障 → TL-09真实模型/链路 → TL-10性能/UI → TL-11交付。涉及新UI的XML开发前需确认对应Figma。
- 完成标准：26个冻结场景、十三类×六规则组件、真实模型/两库/服务/最新APK、并发崩溃和性能均按稳定步骤亲跑；每步先有报告再勾选，最终精确源码构建和提交、共享回写闭合，合入前另询问本次授权。
- 依据：[AG03技术方案](superpowers/specs/2026-10-12-ag03-task-lifecycle-design.md)、[AG03实施计划](superpowers/plans/2026-10-12-ag03-task-lifecycle-implementation.md)、[r1核查报告](verification/ag03-task-lifecycle/2026-10-12-planning-review.md)、[r2二次复核](verification/ag03-task-lifecycle/2026-10-12-design-review-r2.md)。AG04自动重规划、生产启用/留存、ASR与核销不纳入本轮。

### AG 04 目标完成检查与部分失败恢复

- [x] 增加业务目标层面的完成判断与受控恢复。
- 最新检查点（2026-10-17）：GR-00—GR-11全部闭合，累计完成51/51步。最终树为Agent `f847ecd9…1469`、Phone `ca4b7ea7…7824`；Agent精确树1617通过/159既有门控跳过，Phone/Spring 83类380项、真实MySQL并发、JAR与Schema入包通过，Android 437项、lint及双APK构建通过。用户取消固定空闲内存门槛继续生效；五维复核、敏感扫描、精确提交、资源清理和合并后冒烟全部通过。
- 优先级与状态：P1，已完成并合入双仓 `master`；Agent master 为 `eaeb0496fff6c4ae9f409b7812700906afc938b3`，Phone/Spring master 为 `4140603204b16134ff1a62f2653808b07c00f686`。合并后 Agent 125项、Phone 12项定向冒烟全过，提交树、规格和契约摘要与冻结记录一致。
- 本轮方案：确定性目标完成检查、有界恢复、仅对未完成部分规划；保留四类事实与十三类门控。已提交写不可重放，未知写只查原结果，新写仍需新准备和确认；退款申请提交不等于到账。新2.3运行协议/2.1工具信封默认关闭，保留原十七工具及旧协议。
- 实施顺序：GR-00基线/金标 → GR-01契约 → GR-02持久版本 → GR-03完成判定 → GR-04运行接入 → GR-05恢复/核查 → GR-06剩余规划 → GR-07界面/动作 → GR-08并发故障 → GR-09真实模型 → GR-10性能/UI → GR-11交付及合并检查点。共12任务、51步骤，现已全部完成；性能、当前APK真实UI、业务回读、测量边界、最终全量/构建、五维报告、精确提交、资源清理及双仓合并均已闭合。
- 完成标准：36场景、十三类规则、真实模型/双服务/MySQL、已确认Figma及对应最新APK、质量和性能按[新验收流程](verification/acceptance-workflow.md)验收；每步动作/通过条件/证据已列明，满足条件才复用旧证据，必需验收不得省略。新增六UI状态先确认Figma再开发XML，合入master前仍须当次明确同意。
- 依据：[AG04技术方案](superpowers/specs/2026-10-15-ag04-goal-recovery-design.md)、[AG04实施计划](superpowers/plans/2026-10-15-ag04-goal-recovery-implementation.md)、[r1规划复核](verification/ag04-goal-recovery/2026-10-15-planning-review-r1.md)、[AG04 r1界面确认稿](ui-design/ag04-goal-recovery-r1.md)、[GR-00验收](verification/ag04-goal-recovery/gr-00/acceptance.md)、[GR-01验收](verification/ag04-goal-recovery/gr-01/acceptance.md)、[GR-02验收](verification/ag04-goal-recovery/gr-02/acceptance.md)、[GR-03验收](verification/ag04-goal-recovery/gr-03/acceptance.md)、[GR-04验收](verification/ag04-goal-recovery/gr-04/acceptance.md)、[GR-05验收](verification/ag04-goal-recovery/gr-05/acceptance.md)、[GR-06验收](verification/ag04-goal-recovery/gr-06/acceptance.md)、[GR-07阶段验收](verification/ag04-goal-recovery/gr-07/acceptance.md)、[GR-08阶段验收](verification/ag04-goal-recovery/gr-08/acceptance.md)、[GR-09阶段验收](verification/ag04-goal-recovery/gr-09/acceptance.md)、[GR-10阶段验收](verification/ag04-goal-recovery/gr-10/acceptance.md)。

### AG 05 端到端多轮评测与回归门槛

- [ ] 把路由、上下文、执行和回复纳入同一套可重复评测。
- 优先级与状态：P1，AG05-00—AG05-11 的可用性范围已闭合并合入双仓 `master`；Phone/Spring 合入提交为 `1dd17b0`，Agent 合入提交为 `e0dcf04`（产品代码截至 `8c9e919`）。development、calibration、严格 heldout 修复后组合、权限/故障、Android 当前 APK 组合旅程、四层质量回归、最终全量和隔离构建均已闭合。用户于 2026-10-22 接受 C5 未达 30 秒和 C20 未运行的已知性能债务；该决定不等于性能通过，AG06 继续优化和补测。
- AG05-00 已冻结推荐方案：统一场景图 + 分层诊断 + 真实端到端复验。数据固定为 development 80、calibration 40、heldout 120；每个场景用唯一 ID 串起十三类意图、对象/限制/纠正/未完成事项、任务/目标状态、工具、确认、权威业务差异和回复。固定质量门槛、硬安全零错误门槛及性能矩阵均已写入方案；AG01—AG04 历史结果只能分层回归，不能拼接成 AG05 联合通过。
- 实施顺序：AG05-00 基线/方案/计划 → AG05-01 Schema/240 金标 → AG05-02 联合评分与防假通过 → AG05-03 分层回放 → AG05-04 真实链路驱动 → AG05-05 开发/校准/冻结 → AG05-06 严格留出 → AG05-07 权限/并发/崩溃/未知写 → AG05-08 Android/UI → AG05-09 四层回归 → AG05-10 性能 → AG05-11 V0—V8 最终闭合与合并检查点，共 12 个任务、61 个稳定步骤。
- 完成标准：保存可复现命令、源码/配置/数据/环境身份、首次失败与复验、真实模型/工具/服务/数据库业务回读、对应 APK 的 Maestro 与 Figma 对照、质量/性能实测和双仓精确源码隔离闭合；除 2026-10-22 用户明确接受的 AG05 统一性能债务外，其余必需项须有有效证据且无开放阻塞。性能债务必须保留实际失败并转入 AG06，不能写成达标。模型及提示词实验仍统一登记到实验记录。
- 入口与依据：[AG05技术方案](superpowers/specs/2026-10-18-ag05-end-to-end-evaluation-design.md)、[AG05实施计划](superpowers/plans/2026-10-18-ag05-end-to-end-implementation.md)、[验收流程 v2 技术方案](superpowers/specs/2026-10-17-acceptance-workflow-v2-design.md)、[项目级验收流程](verification/acceptance-workflow.md)；机器清单 `config/acceptance/tasks/ag05-end-to-end.yaml` 已冻结 34 项必需动作与八份分层/统一数据。

## 工程与运行保障

### AG 06 Agent 延迟和资源占用优化

- **当前状态（2026-10-27）**：B01/B02正确性修复、必要真实组合/UI、适用回归和隔离构建已闭合；本次授权合入已完成。见[合入报告](verification/ag06-latency-resources/2026-10-27-master-integration.md)。以下保留较早检查点及原性能标准作为历史，不代表当前仍需重跑诊断或等待AG06合并授权。

- **2026-10-25历史交付决策**：性能失败/未测经用户授权延期，原规格/10%/历史证据保留；停止深层诊断。转入[可用性收尾r1](superpowers/plans/2026-10-25-ag06-usability-close-r1.md)。AG06-B01首次创建死锁为硬阻塞，现已完成最小修复和33项定向（含6项真实MySQL）通过，最终组合/UI/隔离闭合尚未完成，不能宣告可用性通过。合入master须另获当次同意。


- 实施检查点：40/49；E8HC固定440保存回读、模型0，窗口未检测他人容器启动，候选逐波COMMIT差−2.6257/+0.2969ms，未形成稳定版本惩罚；宿主末块覆盖65.9077%未通过，采集尾段修复2项测试及被动验证通过但不回填。持久化/观测已恢复，无产品补丁，原10%与失败保持；本夜1320预算耗尽，后续只做零业务分析/准备，不自动整轮或付费，合master另问。见[宿主窗口报告](verification/ag06-latency-resources/ag06-08/snapshot-host-common-window-r1.md)。 后续[静态准备](verification/ag06-latency-resources/ag06-08/night-readiness-r1.md)已核20份冻结及23动作依赖，最终验收未提前执行。
- AG06-B01 既有基线隐患（待单独修复/验收）：AgentSessionService.startTaskSession/start在MySQL RR下对不存在会话加间隙锁，并发首次创建可能死锁。AG06只串行合成前置，没有修改生产事务/隔离或声称已修复；后续需原子创建、多实例、同/异用户归属和失败回滚验收。见08报告现场锁证据。

- [ ] 基于实测定位并完成必要优化。
- 优先级与状态：P1，AG06 r1 技术方案与任务拆解已基于最新双仓本地 master 编制并复核（2026-10-23）：Agent `81dbbdd6bc479cb5b098abc7e24d6b710306563f`、Phone/Spring `1dd17b02cfc35082e93fbfc31b0ef84ddd547e90`。方案分支 `codex/ag06-latency-resources`；已获实施授权，AG06-00—07验收闭合，Agent `76e7ddd`、Phone `c20b94a`；Python342个唯一用例、Spring18、48真实旅程及精确隔离构建通过。02资源提交`d7145f0`，207检查及真实组合/故障、精确隔离启动通过。03提交`a67c476`，188检查/真实存储/精确隔离启动通过，复制3→1但单批存储P95未改善。04提交`b941e7b`，206检查/真实三店与指代/DAG/精确隔离通过，网络重叠1→3，端到端性能仍待测；模型TLS原失败与显式代理完整复验保留。05提交`8e5068b`，156检查/真实断线三点/650本机资源调用及精确隔离生产冒烟通过；06真实完整44项通过（8441abe），07四层质量按原阈值及当前APK/Maestro/Figma/唯一订单核查闭合（68898a4）；08驱动已修规范导出、CPU区间和合成前置，73fb655为当前源码。正式性能、最终09及合入未完成，质量未宣称560条全对，AG05性能债务继续保留。
- 当前基线：候选 C1 首内容 P95 `20.412—21.828s`；候选直连 C5 首内容/终态 P95 `31.483/50.219s`，业务错误 0；原 C5 首内容目标为 `30s`，C20 尚未形成正式结论。控制、代理和所有失败样本保留在 AG05-10 报告。
- 实施顺序：AG06-00 基线/范围 → 01 测量与诊断 → 02 资源生命周期 → 03 快照/存储 → 04 有界只读 → 05 背压/取消 → 06 真实组合 → 07 质量/UI → 08 正式性能 → 09 最终交付，共 10 项任务、49 个执行步骤。已有模型连接复用、可信分类结果复用及 Spring 来源/历史优化保留，避免重复开发。
- 完成标准：候选首内容 P95 C1/C5/C20 ≤30/30/45s，终态 ≤90/120/180s，正式业务与硬安全错误为 0；18 格、每格 12 预热+36 正式、三批成对对照，沿用在线 15% 退化门槛。控制版本超时保留为基线缺口，不阻断候选测量；不降低候选门槛，不拼接条件不同的样本。资源、取消与过载须有直接证据，无固定空闲内存门槛。
- 验收安排：每步定向、阶段真实组合、稳定候选质量/对应 APK Maestro/Figma、最终正式性能与精确源码隔离构建；全部必需项保留。开发和合入分别授权，合入 master 前仍需当次明确同意。
- 依据：[AG06 技术方案 r1](superpowers/specs/2026-10-23-ag06-latency-resource-design.md)、[AG06 实施计划 r1](superpowers/plans/2026-10-23-ag06-latency-resource-implementation.md)、[规划复核](verification/ag06-latency-resources/2026-10-23-planning-review.md)。2026-10-04 AU 旧稿仅在项目共享目录，未进入最新 master；本轮按最新代码和 AG05 冻结口径重新规划，不把旧稿当已实施事实。

### AG 07 生产可观测性与运维闭环

- [ ] 补齐与目标部署规模匹配的监控和运行验证。
- 优先级与状态：P1，2026-10-27已核最新双master的42个源文件，完成[技术方案r1](superpowers/specs/2026-10-27-ag07-operations-design-r1.md)和[00—09任务拆解](superpowers/plans/2026-10-27-ag07-operations-implementation-r1.md)，尚未执行产品开发与演练。复用既有观测/资源池/工具账本，增量补闭环。
- 待完善：贯穿请求与工具调用的追踪、模型和工具错误率、耗时及成本指标、告警、限流与容量边界、发布回滚及备份恢复。结合实际部署确定范围。
- 完成标准：在目标环境进行过载、依赖故障、进程重启、回滚和数据恢复演练；能定位故障并恢复服务，审计故障不阻塞意图路由，日志不泄漏密钥和用户隐私。

### AG 08 知识问答能力核查与按需增强

- [ ] 明确 FAQ 能力边界，并决定是否接入更完整的知识检索。
- 优先级与状态：P2，现有 FAQ 与历史 RAG 代码基础；新业务主链路的完整知识检索能力待核查。
- 待完善：先验证现有 FAQ 对真实问题的覆盖率；确有需求时再补知识入库、版本更新、检索、来源引用及无答案处理。历史 RAG 代码存在不能直接视为已接入。
- 完成标准：形成业务认可的问题集与范围；若实施增强，验证来源正确、过期内容可更新、无依据问题会澄清或拒绝编造，并验证权限边界。

## 待验收与延期产品能力

### APP 01 ASR 功能验收与模型交付条件

- [ ] 补齐录音识别、模型分发条件及适用设备验收。
- 优先级与状态：待排期，已有实现；既有验收报告中的 ASR 实测仍未完成。
- 待完善：麦克风权限、录音和推理、取消与异常、约定音频集、设备耗时与资源占用，以及模型再分发许可确认。
- 完成标准：按对应规格完成实际录音和识别验证，记录识别质量、延迟、内存及许可依据；未执行前保持“待验收”。
- 依据：[Task14 验收记录](verification/2026-10-03-task14-step-acceptance.md)、[Task18 验收记录](verification/2026-10-03-task18-step-acceptance.md)。

### APP 02 正式设备性能与综合验收收尾

- [ ] 完成剩余正式 arm64 设备性能测量及受影响组合场景验收。
- 优先级与状态：待排期，已有自动化和组合链路证据；既有 Task18 整体完成状态仍受必需遗留项约束。
- 待完善：按规格固定设备、数据、缓存和编译条件，复用版本一致且未受影响的通过证据；单列 ASR、许可及正式性能遗留项。
- 完成标准：给出实测性能和逐项结论；全部必需项通过才关闭对应任务。APK 构建与验证后按项目规定清理已替代包并记录结果。
- 依据：[Task18 验收记录](verification/2026-10-03-task18-step-acceptance.md)。

### APP 03 系统推送

- [ ] 在确定产品范围和测试条件后实施推送链路。
- 优先级与状态：P2，已有技术设计，尚未确认完整交付；SSE 不等于系统推送。
- 待完善：设备绑定、通知权限、服务端事件与发送、回执、去重、退订和点击跳转，验证退出登录及账号切换后的隔离。
- 完成标准：指定真机验证前后台及离线场景；通知来自已持久化业务事实，锁屏与外部通道不暴露敏感正文，拒绝权限不影响主业务。
- 依据：[用户推送技术设计](architecture/2026-10-06-user-push-technical-design.md)。

### BIZ 01 真实交易与履约闭环

- [ ] 按产品范围分别决定真实支付、核销和退款处理的实施计划。
- 优先级与状态：延期能力，不因本清单自动启动；现有模拟支付、券展示和退款申请不能代表真实交易闭环。
- 待完善：拆分支付渠道与回调对账、核销权限与状态迁移、退款审核处理与到账状态；如需要优惠券领取或抵扣，另定规则。
- 完成标准：每项先形成独立规格；实施后以权威交易状态验证成功、失败、重复回调、超时、撤销及对账，模型不能自行决定资金或履约状态。

### BIZ 02 人工接管与服务转交

- [ ] 确认是否需要人工服务及其接入方式。
- 优先级与状态：P2，待产品决策；投诉提交不等于人工实时接管。
- 待完善：触发条件、上下文转交范围、处理责任、用户可见进度及 Agent 恢复条件。
- 完成标准：若纳入范围，验证转交成功与失败、等待期间提示、隐私边界及人工结论回传，避免人工与 Agent 重复操作。

## 推进与维护约定

建议顺序：AG 01 已收尾 → AG 02（含直接需要的 AG 05 评测）→ AG 03 → AG 04。AG 02 先定义未完成事项及切换门控，完整任务调度仍归 AG 03。AG 06、AG 07 根据实测问题和上线时间排期；设备验收及延期产品能力单独安排。

- 每项开工前先核对最新交付，细化带稳定步骤编号的规格与计划，冻结验收动作、通过条件及证据要求；本清单不替代实施计划。
- 状态使用“待设计、待实施、进行中、待验收、受阻、延期、已完成”；只有适用必需步骤都有通过证据才勾选。
- 完成时记录精确提交、验收报告、实际结果及遗留项；实验结论写入统一实验记录，此处保留链接。
- 新分支从对应仓库 master 创建并记录起点；同一主 Agent 完成开发和按步骤验收；每次合入 master 单独取得明确同意。
- 此文件保存在当前项目工作区。其他独立 Git worktree 需同步文件或引用此绝对路径，不能假定未提交文件会自动出现在另一工作树；本次未提交、推送或向其他会话发送消息。


AG03 TL-06已按步骤验收并提交：Python441/H2 107/MySQL80及隔离构建通过，进入TL-07设计确认；真实模型/跨库故障/UI/性能仍待后续。

AG03 TL-07：八屏Figma设计完成待用户确认，设计确认稿见`docs/ui-design/ag03-task-lifecycle-r2.md`；XML/Android测试/APK/Maestro尚未执行，不计完成。

AG03 TL-07：用户已确认八屏设计，TL-07.1通过，TL-07.2开发中；其余测试/构建/设备验收未运行。

AG03 TL-07历史开发检查点（r1）：八屏已确认、XML及客户端接线完成；r1隔离Android80/MySQL19、lint/APK/JAR通过且已安装，真实Maestro首次发现新会话404误锁首条输入，退出冻结后红测复现并修复，组合复验通过，准备r2重冻/重构建。实施计划及[验收报告](verification/ag03-task-lifecycle/2026-10-12-tl-07-acceptance.md)已同步共享，TL-07未完成，TL-08尚未开始，未合入master。


AG03 TL-07最终闭合：Agent `cdfbdbfd5ffd92261b302fc90d5258293ec6ce54`、Phone `8898bbba3d2e4cb55f9ac0a6f9cbb7728839b512`，TL-07.1–5证据齐全并已勾选；修复空会话轮询假交接，新APK换号持续轮询通过，清理43份APK/6209234545字节，保留最新双包。完整主流程失败与组合续验分别记录，不代表TL-09质量或TL-10性能达标；继续TL-08并发/故障，未合入master。详见[报告](verification/ag03-task-lifecycle/2026-10-12-tl-07-acceptance.md)。


AG03 TL-08最终闭合：Agent `03be9473041358b98b78b1b27ac85eb565904f9b`、Phone `616e82b44791ebbd4ce8b0fd2cd7dd1fde5a62a6`，固定15项真实故障、551项Agent/46项原生后端及隔离构建通过；未知写保留原键核查并保存原完成节点，TL-08.1–5已勾选。继续TL-09真实链路/新留出，质量/性能/最终交付未完成，未合入master。[报告](verification/ag03-task-lifecycle/2026-10-12-tl-08-acceptance.md)。


AG06可用性收尾（2026-10-26）：B01与B02正确性修复均已实际复验；B02精确268项+490编译、真实旧网关5项通过。当前UI主旅程/插问与唯一业务回读已通过；安全44及质量560限定复用边界已核，历史103实时身份仍待适用性/证据范围收束，不自动重跑。性能原失败延期、不计通过，最终提交/合master尚未进行。见[收尾报告](verification/ag06-latency-resources/usability-close/acceptance.md)。


AG06-M70最终可用性收尾（2026-10-26）：可用性范围通过、性能债务经本次授权延期。历史103身份已核清（77限定复用、15旧夹具未运行不计通过、11必要边界实际补验通过）；B01/B02修复及实际组合/UI、隔离构建闭合。代码Agent250eed3/Phonee6877e2已精确提交，原10%与性能历史失败/未测保持；master合并等待当次授权。见[收尾报告](verification/ag06-latency-resources/usability-close/acceptance.md)。


AG06于2026-10-27获本次明确同意后已合入双master（Agent e786960、Phone e6877e2），树与验收候选一致；性能债务仍延期、非性能证据范围不变。进入AG07方案/任务拆解准备，尚未实施AG07。[合入核查](verification/ag06-latency-resources/2026-10-27-master-integration.md)。


AG07方案准备（2026-10-27）：基于合并后的Agent master `8eed532` / Phone master `e6877e2`，已完成42个源文件能力盘点、[技术方案r1](superpowers/specs/2026-10-27-ag07-operations-design-r1.md)与[00—09实施计划](superpowers/plans/2026-10-27-ag07-operations-implementation-r1.md)。采用有界观测/告警/准入与配对回退、双库索引恢复；[公开评测实践映射](verification/ag07-operations/evaluation-practice-mapping.md)已纳入范围选择及业务断言。当前仅文档、未实施AG07；性能债务继续延期，后续合并需当次同意。

## AG07 r2执行检查点（2026-10-27）

AG07已获r2修订与持续执行授权，00原范围和00-E已完成（新增23定向/隔离23），01继续开发；[r2技术方案](superpowers/specs/2026-10-27-ag07-operations-design-r2.md)、[实施计划](superpowers/plans/2026-10-27-ag07-operations-implementation-r2.md)、[00-E报告](verification/ag07-operations/ag07-00-e.md)。AG06性能债务继续延期；必需验收保留，双master合并待当次明确授权。

AG07-01已按步骤验收并提交：Agent89a5697/Phone d1f82b7，隔离66/60，转02/02-E；[01报告](verification/ag07-operations/ag07-01.md)。尚未真实模型/UI/故障演练，非AG07整体完成。

AG07-02/02-E、03/03-E、04已按步骤验收；04真实零模型8动作/3在途、拒绝无新业务写与原键核查通过，Agent123隔离+2锁范围限定复用、Spring88及构建通过。继续05—09；AG07整体未完成、性能债务延期，双master仍待当次合并同意。见[04报告](verification/ag07-operations/ag07-04.md)。


AG07（2026-10-28）非延期运维/评测范围已完成：14唯一场景、Agent1554有效通过、Spring459通过、真实UI/业务/恢复和精确构建闭合。原失败及质量不可评项保留，性能债务延期；待当次双master合并同意。见[最终报告](verification/ag07-operations/acceptance.md)。


AG07最终统一入口复核完成：15注册动作/14场景，run与finalize退出0；Agent1557唯一测试有效通过、Spring459通过。见最终报告的“统一执行器最终复核”，等待当次合并同意。


AG07（2026-10-28）已获本次明确授权并合入双master，完整树/验收证据核查通过；合入后44项定向及validate通过。见[合入报告](verification/ag07-operations/2026-10-28-master-integration.md)。未推送/部署，性能债务延期。

## MP：Matrix性能监控规划（2026-10-28）

已按用户选型编写[技术方案r1](superpowers/specs/2026-10-28-matrix-performance-design-r1.md)、[15阶段实施计划](superpowers/plans/2026-10-28-matrix-performance-implementation-r1.md)及[73场景族验收矩阵](verification/matrix-performance/acceptance-matrix-r1.md)，覆盖ANR、卡顿、冷启动、Java/Native内存、可靠上报及独立Web。Agent文档从master `4e1b753`创建隔离分支，Phone只读基线`afa44da`；[本轮规划核查](verification/matrix-performance/planning-review-r1.md)单独记录。所有实施步骤未执行，兼容/性能未测量，方案待审阅；不改变AG06性能债务。未推送/部署/合master。

MP单真机修订（2026-10-28）：用户仅有一台真机，技术方案/计划/矩阵已修订为r1.1，原路径保留。使用一台现有真机和串行模拟器镜像；正式启动300次、平稳9轮、诊断10轮，单设备重复次数与原性能阈值保留。不同档次真机对比后续扩展，结论限定实测设备；15阶段/60步骤/73场景族仍未运行。见[修订记录](verification/matrix-performance/single-device-amendment.md)。未合master。

## SK：秒杀购物券（2026-10-28）

用户已同意商家发布、到点手动抢购及5分钟支付超时释放库存，要求先确认规格/Figma再开发。[技术规格r1](superpowers/specs/2026-10-28-seckill-coupon-design-r1.md)、[22步骤实施验收计划](superpowers/plans/2026-10-28-seckill-coupon-implementation-r1.md)、[19屏Figma确认清单](ui-design/seckill-coupon-r1.md)已完成；[本轮规划检查](verification/seckill-coupon/planning-review-r1.md)记录15项需求/35场景/三组截图及实际图层核对。SK01.1—3完成，SK01.4等待用户确认；业务代码、设备、API、APK和性能均未运行，不计产品通过。Agent文档分支codex/seckill-spec-design从master 63d2493建立，Phone只读基线afa44da；未合入、推送或部署。

SK视觉整改r2（2026-10-28）：用户否定r1纯文本视觉后，19屏已重做为商品图、突出优惠价格、分段倒计时、三步商家表单及图形状态页。[最新设计与配图修订](ui-design/seckill-coupon-r2.md)、[r2检查报告](verification/seckill-coupon/planning-review-r2.md)提供新截图及实际图层证据；r1原规格全文不改，新增5项配图/视觉验收要求。最新审阅输入为规格r1+r2视觉修订，SK01.4仍待确认，产品开发未开始；未合master。

SK最新范围r3（2026-10-28）：用户明确“不用管商家端的事情”。商家App/Web、入口、发布管理、授权及管理API/选图全部移出；Figma商家六屏隐藏为历史，仅保留13用户页。[范围修订](superpowers/specs/2026-10-28-seckill-coupon-design-r3.md)、[当前19步骤计划](superpowers/plans/2026-10-28-seckill-coupon-implementation-r3.md)、[用户设计入口](ui-design/seckill-coupon-r3.md)、[检查报告](verification/seckill-coupon/scope-review-r3.md)取代旧稿的商家范围。保留30必需业务场景及原性能门槛，隔离后端夹具准备活动，App不造假数据。最终规格/用户设计待确认，未开发产品、未用模拟器或构建APK，未合master。

SK开发检查点（2026-10-29）：用户已确认r1+r3及13用户屏；仅用户端和必要交易后端开发中。独立MySQL13381已可用，历史并发失败数据完整保留，UI另用任务私有data-ui。真实MySQL并发修复后5项通过（含100轮支付/关闭竞态）；开发APK真实Maestro购买/模拟支付旅程21步骤通过，账本回读一致。后续修正旧订单恢复和Figma确认明细，新候选仍待复验。真实300秒、完整13屏、性能、模型链路、冻结与精确隔离构建未完成，SK02—05不勾选；未合master/推送/部署。详见[开发记录](verification/seckill-coupon/development-progress.md)。

SK阻塞更新（2026-10-29）：首次真实300秒测试失败，订单到期后仍待支付/未释放，原始样本已保留；根因是秒杀调度误依赖默认关闭的Agent生命周期调度开关。独立调度修复及定向自动装配测试已推进，必须重新构建后端并重跑真实300秒，不以手工结算或旧通过证据替代。详见秒杀开发记录。

SK修复复验更新（2026-10-29）：独立后台调度修复后，真实300秒UI超时链路通过，到期0.127013秒关闭并归还最后库存；另一账号随后实际抢购并模拟支付成功，逐订单/预留/额度/库存回读一致。首轮调度未启动失败完整保留。仍在开发验收阶段，完整边界屏、性能/模型组合和精确隔离构建未完成，未勾选全部任务、未合master。


2026-10-29 秒杀用户端后续检查点：真实300秒释放及另一用户再抢已通过开发组合（首轮调度失败仍保留），U13丢创建响应实际只有一笔订单、只读原键恢复；U02/U11/U12及售罄/缺图已有设备证据。确认弹层发现底部留空，正在修复测量/金额固定展示及网络错误中文提示；报价读取出现过unexpected end of stream，保留诊断，未以重试成功覆盖。服务仅本任务MySQL13381、Spring13384、故障代理13382和既有模拟器5580，未操作Docker/其他设备，未新增AVD。尚未正式冻结、性能/全链路/隔离构建未闭合，SK02—05不勾选、无提交合并。详情见秒杀工作树docs/verification/seckill-coupon/development-progress.md。

2026-10-29 秒杀检查点：100笔真实MySQL积压首次5秒剩14笔失败已保留；启动/恢复即时触发后，同分母复验2.244秒全部关闭、逐账一致，定向7项通过。新开发JAR ff9125b1，APK1597e99d弹层/支付/限购/结束Maestro通过。真实模型、完整性能、进程崩溃/备份、最终冻结隔离构建仍未完成，SK02—05继续不勾选。


2026-10-29 秒杀性能检查点：固定JAR ff9125b1在独立MySQL13381完成1/20/50并发各3批，共900不同用户/900请求；每批50成功50库存拒绝，技术错误0，最大批P95 751.3694ms/P99 778.2033ms，逐对象库存/配额/回执及300秒截止核查通过。环境代理导致首轮注册冒烟502保留，直连驱动另轮测量；未删慢样本。当前APK f5496e4b的一分钟轮询12次，账号HTTP隔离通过；真机20轮开抢/帧、完整模型组合/崩溃备份/最终冻结隔离构建尚未完成，SK02—05仍不勾选、未合master。

2026-10-29 秒杀组合检查点：真实进程中断前事务回滚、100笔积压健康恢复后1.526秒关闭及二次重启不重复释放通过；实际pauseAndDrain跨51表mysqldump备份无暗写、恢复关闭通过。真实Agent HTTP生产入口3组合通过（分别下单/模拟支付确认、未开抢拒绝、版本变化确认拒绝），协议2.0/工具1.1，前置依赖/驱动失败保留。当前开发JAR ff9125b1、APK f5496e4b；13屏完整对照、真机20轮/帧、最终冻结隔离构建仍未闭合，SK02—05不勾选、未合master。详情见秒杀工作树development-progress.md。
2026-10-29 秒杀Android检查点：恢复记录跨账号/历史订单/迟到回写4项边界已修复，41定向测试通过；a895新包真实支付、丢响应杀进程原键恢复、切账号隔离通过，第二笔订单真实300秒到期后0.658秒释放。慢网5秒读取发现ticker被await阻塞，U12首次失败保留，正在修复及新包复验；真机性能、完整13屏、最终冻结隔离构建仍未闭合，不勾选完成、不合master。
2026-10-29 秒杀C01验收检查点：真实建单进程提交前/后崩溃及原键唯一恢复通过；a10新包13状态页和自然300秒关闭已实测，截止后0.730秒释放；5eaf修复故障页中文提示，Agent隔离94项通过。后端全量先因内存中断/共享JVM OOM，保留失败后改逐类独立JVM运行。规格审查发现小图标触达不足48dp，已退出C01冻结修复并准备C02，未判任务完成。真机仍与性能体系任务共享，未获交接确认；无新增AVD、无合master。详情：C:/Users/caid0/.codex/worktrees/seckill-spec-design/-Demo-master/docs/verification/seckill-coupon/candidate-c01-acceptance.md。

2026-10-29 秒杀C03检查点：精确隔离Android470项通过、lint 0错误/775警告，APK c2f898b1已安装核摘要；最新13屏逐屏对照、长文1.3倍字体/滚动、慢网U02→U12→U03、真实会话401及账号恢复均已实测。新2份订单严格300秒后0.873秒自然释放；隔离库最终758笔关闭/8笔支付，预留、配额、库存逐账差异0。后端C02隔离40项新通过+472项限定复用、15条件跳过；Agent隔离94项复用。已删除61份旧/重复APK共273370382字节，保留当前包及原设备交接包。真机20轮/帧数据待用户确认手机交接，最终30场景索引/精确提交仍未闭合，不勾选整体任务、未合master。详情：C:/Users/caid0/.codex/worktrees/seckill-spec-design/-Demo-master/docs/verification/seckill-coupon/candidate-c03-acceptance.md。

2026-10-29 秒杀C04收尾检查点：C03退出冻结后仅补支付±1毫秒/STOPPED边界测试，隔离4类42项通过；按类选择后端516项通过、15条件跳过（不是单次全量），运行类/资源413项与C02差异0。Android和产品源码不变，复用C03最新APK、470项和13屏实测。真实退款申请为REQUESTED，库存/额度不返；30场景证据索引已整理。真机20轮/帧仍等待用户确认交接，最终闭合与精确提交未完成，不勾选整体任务、不合master。报告：C:/Users/caid0/.codex/worktrees/seckill-spec-design/-Demo-master/docs/verification/seckill-coupon/candidate-c04-acceptance.md。

2026-10-29 秒杀C05最终验收检查点：真机20轮开抢边界修复后全过、最大560ms；120次详情/门店操作取得118完整帧，P95 8.51464ms、冻结帧0，30次真机网络样本全≤200ms。精确Phone快照2409文件与提交树差异0，Android471项、lint 0错误/775警告、双APK构建通过；Agent94项通过。Phone/Spring已提交d95e8cd，Agent契约与验收主体已提交12dbb6b；真机原APK/6个数据文件恢复一致、测试包和本任务reverse清除，并已通知评测体系可用。6个被替代APK共1193396193字节因本机执行策略拒绝删除，故SK05.4和合并决策仍待闭合；未合master、未推送、未部署。报告：C:/Users/caid0/.codex/worktrees/seckill-spec-design/-Demo-master/docs/verification/seckill-coupon/candidate-c05-acceptance.md。

2026-10-29 秒杀清理闭合：用户明确要求Agent手动清理后，6个被替代APK共1193396193字节和恢复校验临时目录已通过文件资源管理器移入回收站，原路径复查均不存在；最终C05应用/测试APK的大小及SHA256保持一致。回收站未清空，避免永久删除其中无关用户文件；本次项目文件仍可恢复。SK05.4已勾选，当前只剩SK05.5本次合入master决策；未合master、未推送、未部署。

2026-10-29 秒杀整合活动master检查点：Agent `5345de9` 已包含master `1846d02`，Phone/Spring `5158eb6` 已包含master `1b8f533`。冲突并列保留双方意图；首次发现Flyway同号和网络测试旧预期，分别通过秒杀迁移顺延到2802—2807及测试契约更新修复。新运行Agent94、RN10、Spring受影响21、Android483、lint 0错误/783警告、双APK/JAR及模拟器3项共享导航/生命周期测试通过。上一C05双APK共239372198字节已移入回收站，当前仅SK05.5等待本次合入master明确同意；未推送/部署。见[整合报告](verification/seckill-coupon/2026-10-29-activity-master-update-integration.md)。

2026-10-29 秒杀本地 master 合入闭合：用户明确回复“合入master”，Agent 与 Phone/Spring 均以 `--ff-only` 合入；Phone master 为 `5158eb6`，Agent master 已包含 `458e87e` 及最终报告回写。合后新运行 Agent 94、Spring 定向安全/活动/秒杀、RN 类型检查与 10 项、Android 483 项、lint 0 错误/783 警告及双 APK 构建均通过；36 个 Flyway 版本无重复。Android 首次因主工作区缺少锁定依赖未进入编译，`npm ci` 恢复 662 个依赖后原命令通过。功能 worktree 中被替代的 2 个 APK 共 372741464 字节已移入回收站，仅保留 master 新包。SK05.1—SK05.5 全部闭合；未推送、未部署。见[最终合入报告](verification/seckill-coupon/2026-10-29-master-integration.md)。

## ACT 活动任务与金币中心

**2026-10-29 最新：** RN彩色活动页及原生五Tab开发与本期适用验收通过。领取→模拟支付→手动领奖→明细、真实MySQL唯一账本/冲正/恢复、对应APK的Maestro/Figma、隔离构建及固定性能均有证据；用户授权后真实429已补齐（121次，无业务写入）。Phone精确提交`bd3498c911d936fe067fc02d422bec1a969496ea`，树与验收候选一致；26/26原计划步骤完成；用户本次明确授权后Phone合并ba9740e、文档合并42dffc5均已进入各自master。累计清理101份APK约3.51GB，服务/设备设置已收口；占用和归属不明包保留原因已记录。见[最终报告](verification/activity-rn/2026-10-29-final-acceptance.md)及[实施计划](superpowers/plans/2026-10-28-activity-rn-implementation.md)。见[本次合入报告](verification/activity-rn/2026-10-29-master-integration.md)。已本地合master，未推送/部署，iOS延期。以下保留设计阶段历史记录。

2026-10-28：用户已确认原生宿主内嵌RN、Android首期/iOS后续的技术方向，授权先文档和Figma、UI确认后再编码。[技术方案](superpowers/specs/2026-10-28-activity-rn-design.md)、[任务拆解](superpowers/plans/2026-10-28-activity-rn-implementation.md)和[设计索引](ui-design/activity-rn-r1.md)已落盘。新增活动状态页与五Tab设计，底栏顺序为首页、AI助手、订单、活动、我的。设计自检完成，ACT-01.5待用户确认，ACT-02—06未运行，无产品代码/APK/业务写入。分支codex/activity-rn-design；[本轮报告](verification/activity-rn/2026-10-28-design-review.md)。未合master。

2026-10-28 ACT r2：按用户“彩色游乐园”意见，活动首页加入乐园插画、彩色任务票券和三日路线，16张关联画板同步；21屏结构复验越界/失效目标0。见[r2设计](ui-design/activity-rn-r2.md)与[报告](verification/activity-rn/2026-10-28-design-r2-review.md)。ACT-01.R2.1—R2.3自检完成；ACT-01.5待确认r2，仍不写产品代码、不合master。
