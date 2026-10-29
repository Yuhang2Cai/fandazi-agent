# AG08 实施与按步骤验收报告

初始授权：用户在 r2 修订后明确要求“按计划进行”，覆盖按计划开发、自测、验收及精确提交，当时不含合入 master。用户随后明确同意 AG08 合入双 `master`；合入与合并后复验结果见文末 `AG08-MERGE-CLOSE-20261029`。全程由同一主 Agent 顺序执行，不派子 Agent。

## 开工与 F0

- Agent master：`63d24939937f92643b333b2d281b9396d042d29c`；Phone/Spring master：`afa44da6826c07b33a06ece4d3797082904aaa23`。与规划基线相同，无新增产品差异。
- Agent 在原隔离 worktree 从上述 master 创建 `codex/ag08-knowledge-qa`；按序摘取已批准的两个纯文档提交，得到 `20200f7`、`d3fd477`。规划分支 `codex/ag08-knowledge-plan` 保留于 `8033bd0`，未合 master。
- Spring 新 worktree：`D:\project\phone-agent\.worktrees\codex\ag08-knowledge-qa`，同名分支从对应 master 创建。原 Phone 根目录有历史未跟踪目录，未修改或纳入候选。
- 工作前已读 r2 方案、计划和项目验收流程。执行 executing-plans、test-driven-development；不因技能建议改用多 Agent。
- 固定范围：平台公开知识、仅模拟交易、ASR用户人工通过、系统推送和人工接管不做。原性能债务独立保留。正确性/完整召回至少95%，所测安全100%，不以优化架构减少必需证据。
- r2 全文摘要及基线身份记录在 `execution-freeze.json`。用户新授权覆盖文档中“当前仅修订”的历史状态；不改动规格原字节来更新进度。

## 资源与命令前置

已只读确认 Java 17 位于 `C:\Users\caid0\.jdks\ms-17.0.17`，Maven 位于 `D:\software\IntelliJ IDEA 2025.2.4\plugins\maven\lib\maven3`；Python 可复用已有解释器，尚未复制环境。新目录未启动服务、模型、设备或负载。服务/数据库/设备资源将按实际阶段预检，只使用本任务拥有的实例。

探索中 PATH 未包含 Java/Maven、一个 review 类名猜测错误以及不存在的 groupbuy 目录已保留为命令探索失败，随后通过实际文件索引定位；不计产品失败，也不计验收通过。

## 步骤状态

| 编号 | 当前状态 | 证据及剩余 |
|---|---|---|
| AG08-00 | 已完成 | r2范围、双master、11步骤与安全门槛已固定；规格全文摘要见execution-freeze.json，随后业务内容确认单独记录。 |
| AG08-01 | 已完成 | 8主题获用户认可；开发三臂、真实链路、逐主张核查及正式独立题集均已完成。 |
| AG08-02 | 已完成 | F2最小方案采用词项与审核原文；D2/D3条件不成立、不采用；17工具和三协议保持。 |
| AG08-03 | 已完成 | 权威目录、真实MySQL竞态、维护CLI及发布/撤回/回滚/历史/SSE组合闭合。 |
| AG08-04 | 已完成 | 词项与帮助页接线、真实候选知识链及两条全新知识适配通过。 |
| AG08-05 | 已完成 | 原文、来源、完整条件、提示注入与关键扩写拒绝完成定向和正式验证。 |
| AG08-06 | 已完成 | 单目标、DAG、恢复/重放、模拟购买支付、权限/确认/唯一执行/未知写及取消收束完成适用验证。 |
| AG08-07 | 已完成 | 八主题帮助、2.2聊天、历史重授权、APK、35秒预算和formal-r9 F3候选/输入/资源身份闭合。 |
| AG08-08 | 已完成 | 正式质量48/48、所测安全12/12、新文档2/2；C1/C2/C4各20请求全部通过并独立复算。 |
| AG08-09 | 已完成 | Agent干净环境2586项通过；Spring539项通过、1个条件采集项跳过，必需MySQL组及可执行JAR构建通过。 |
| AG08-10 | 已完成 | 双仓精确提交、用户明确合并授权、双 master 合入、冲突闭合及合并后复验均已完成。 |

AG08-00—10 的产品与验收结论见文末 `AG08-FORMAL-CLOSE-20261029`；本段以下历史记录保留当时事实。用户之后已明确批准双 master 合入，最终状态由 `AG08-MERGE-CLOSE-20261029` 覆盖。

## 首期内容认可与D1组件测量（2026-10-28至29）

用户对审校稿明确答复“认可，按审校稿执行”。认可范围为8个主题及文档所列边界；没有伪造人工审核姓名。`content-review-r1.md`保持原字节，认可答复记录在D1冻结清单中。

冻结输入：`tests/knowledge/d1-cases-r1.json`共64题，8主题各6题、8组合题、8未知题；共56可回答、8无答案。属于开发对照，不是正式留出。驱动仅自动统计来源，不将来源存在当语义正确。

| 对照 | 必需来源完整召回 | 无答案正确空集 | 来源集合恰好一致 | 说明 |
|---|---|---|---|---|
| 原始语料+原算法 | 40/56 | 2/8 | 31/64 | 真实FaqService，无复制匹配实现。 |
| 审核语料+原算法 | 40/56 | 2/8 | 31/64 | 只注入冻结语料副本，不改匹配规则。 |
| 审核语料+词项候选r1 | 56/56 | 8/8 | 51/64 | 13题有额外来源，尚需逐主张与相关性复核；不能直接宣布正式质量通过。 |

命令：Maven `-Dtest=Ag08FaqBaselineTest -Dag08.baseline.input=... -Dag08.baseline.output=... test`，同语料臂追加catalog属性，词项臂追加mode=reviewed-lexical；三次退出0，输出不覆盖。每臂源码/输入摘要分别在 `d1-freeze-r1.json`、`d1-same-corpus-freeze-r1.json`、`d1-lexical-freeze-r1.json`。原始样本位于私有证据目录同名前缀文件。

测试驱动首轮被GBK读取pytest配置阻断，保留日志后通过进程级PYTHONUTF8修正；该环境失败不是红灯。随后评分驱动两项指定断言失败，修复后5项通过。语料注入测试1项指定断言失败后修复，与原FAQ7项合计8项通过。词项候选4项测试首轮3项断言失败，修复后4项通过；合并定向组12项通过。新增候选方法尚未接入默认业务入口。

## 私有真实依赖前置

私有MySQL端口19336，仅本任务数据目录，已验证 `fandazi_ai` 和 `dianping_intent`。r1因禁用名称解析后root只允许localhost导致127.0.0.1被拒绝；r2启动遇数据目录仍被本任务进程占用，未恢复。记录进程可执行文件、数据目录和创建时间后，只清理匹配自有实例，r3用本地127.0.0.1账号启动成功。所有日志与失败文件保留；共享数据库未访问或停止。当前进程身份以 `mysql-process-r3.json` 为准，不能按旧PID盲目清理。

隔离Spring已构建启动19380，Agent占位地址19391尚未启动。原FAQ HTTP探针第一轮经默认客户端路径收到502；显式本机直连后返回401，说明当前安全配置要求登录，公开知识内容不等于匿名HTTP。使用本任务随机合成账号后返回200及8条真实FAQ。失败和成功分别保留为 `spring-faq-http-smoke-r1-failure.json`、`spring-faq-http-smoke-r2-unauthorized.json`、`spring-faq-http-smoke-r3.json`。不改变共享代理配置或既有鉴权策略。

本轮Spring打包退出0，是开发前置构建，尚非最终精确候选隔离构建。当前真实模型、全链FAQ、正式质量、撤销并发、UI与最终性能均未运行。

## 真实链路与实现检查点（2026-10-29续）

以下覆盖上节当时的待运行状态，不改历史原始证据。私有Python环境只补typesafe-sdk及其pydantic依赖；首次Agent启动因Chroma依赖的protobuf生成版本6.33.5与运行库5.29.6不兼容失败。保留agent-start-r1.log，在私有环境安装protobuf6.33.5后r2启动成功。继承的全局环境仍有非本服务历史包依赖警告，不能据此声称最终交付环境已闭合；精确隔离构建仍待进行。

真实原始FAQ冒烟：HTTP200、COMPLETED、约12001.8ms，第二层低置信度后第三层判为faq；数据库按原trace/session回读1条query_faq执行、1条审计、1条运行状态。初次回读驱动误用不存在的agent_run_states，纠正为源码实际agent_service_runs后只读原记录，没有重发请求。

八主题首题加两个未知题的分母在d1-live-topics-freeze-r1.json提前固定，10条真实原始链路全部HTTP200，约1884.6—8261.6ms。六主题正确进入query_faq；“如何查看优惠券”进入query_coupon，“如何反馈门店问题”进入complaint追问，均不算知识回答成功；两未知问题走out_of_scope。该开发探针不是正式质量集，不把COMPLETED或HTTP200当作知识正确。原始JSONL带每条权威工具/意图/运行回读，未删除失败。

最小实现决策与事务细则已写入f2-implementation-decision-r1.md：暂采用可配置词项+审核原文，保持17工具；没有识别到向量或自由生成的必要增量，D2/D3暂不触发、不记通过。知识解释/操作的路由边界另行修复，不能用检索收益遮掩入口失败。

开发证据：

- KnowledgeCatalog四项基础反例先4失败0错误，修复后4通过，覆盖原文来源、撤回回滚、过期/身份和不可变版本。
- 真MySQL反例首次证实外层REPEATABLE_READ旧快照可在撤回已提交后错误签发许可；catalog-mysql-red-r1.log保留指定断言失败。修复为所有权威数据当前读后同例通过；green-r2实际4通过0跳过，另覆盖撤回先提交、许可先提交和外层回滚。源码/测试/迁移快照在catalog-mysql-green-r2-sources；验收数据独立于业务库，存于本任务19336实例的ag08_knowledge_acceptance，未清除历史行。
- 可配置来源召回、七条不截断、空/外部领域和帮助页交集新增3项先失败，修复后KnowledgeCatalog7+原FAQ12合计19通过。
- Agent五个消费者反例先5失败，修复共同正文处理、空知识等待输入、DAG不截五条、目标事实不只取首条。首次组合回归1失败20通过，失败是旧测试仍期待空FAQ成功；按r2固定要求将该例改为追问且继续检查“不调用槽位模型”，未改变原始分母或产品门槛。复验21通过，保留首次日志。

以上为开发与局部真实数据库证据，尚未冻结最终候选。生产运行的Spring/Agent仍是D1基线，不能把新目录单测或数据库测试当作工具桥/交付出口已接线。运行态来源仍以各进程身份与启动代码为准。AG08-01/02的完整评分与兼容记录、AG08-03的管理命令/实际接线及后续步骤仍待闭合，尚不具备合并条件。

## 发布、交付与重连开发记录（2026-10-29继续）

用户认可原文保持不变；Spring新增六张权威表、审核文件和非Web管理入口。初始化仅在目录从未发布时执行，重启不恢复已撤回内容。帮助页/工具统一读目录，V1与Task缓存都重新核对绑定。管理入口的默认初始化与禁止Web管理反例已验证；真实命令发布/激活/撤回仍待验收。

| 证据前缀（私有E目录） | 本轮命令范围与退出码 | 实际结果与限制 |
|---|---|---|
| knowledge-maintenance-red-r1 / maintenance-green-r1 | Maven目录/FAQ/维护定向测试；先1后0 | 管理2项指定失败保留，组合23通过；不等于实际CLI通过。 |
| tool-replay-red-r1 / tool-replay-green-r1 | Maven KnowledgeBridgeRevocationTest与InternalV1ToolIntegrationTest；先1后0 | V1/Task缓存撤回2反例建立，组合11通过。 |
| delivery-red-r1 / delivery-green-r1 | Maven交付与订阅回归；均1 | 首轮3指定断言失败；修复后4个知识用例通过，但关闭订阅测试缺少新增Bean，整体8项有1装配错误，不计整轮通过。 |
| replay-red-r1 / replay-green-r1 | Maven知识/提交/断连/关闭；先1后0 | 正常正文可交付，但撤回后历史仍重放的指定断言先失败；修复后9项通过。 |
| mixed-delivery-red-r1 / mixed-delivery-green-r1 | Maven混合答案门控；先1后0 | 合法知识+真实0张优惠券被一律拒绝先失败；修复后组合10通过。green命令曾含一个不存在的测试选择器，实际未执行，不能将其算覆盖。 |
| delivery-combination-r2 | Maven KnowledgeBridgeRevocationTest,InternalV1ToolIntegrationTest,AgentEventReplayRaceTest,AgentEventCommitBoundaryTest,AgentEventDisconnectTest,AgentEventShutdownTest；0 | 正确选择器下21通过、0跳过；含真实持久测试与显式仓储/网络替身，尚不替代最终多实例MySQL与SSE端到端。 |
| dag-empty-red-r1 / red-r2 / green-r1 | pytest消费者、DAG、读取；先1、1、后0 | r1漏context为驱动错误；r2明确复现空知识仍succeeded；修复后20通过。 |
| intent-boundary-config-r1 / r2 | pytest模板/迁移/输出/两模型适配器；先1后0 | r1为系统pytest临时目录拒绝访问：89通过20装配错误；改用本任务全新basetemp后109通过。不改共享ACL，不将配置测试当真实分类质量。 |

最终事件的知识授权在可忽略审计catch外；许可和事件共享事务，SSE仅提交后发送。重连获取新许可；撤回后历史整批失败关闭，不继承过去许可。订阅先登记缓冲再在订阅锁外读历史，避免与提交回调锁反转，按持久主键去重；数据库异常清理预登记订阅。组合回答只接受原知识及同用户/session/run成功账本生成的固定业务文字，V1开始写入原有run_id列，历史缺失身份不猜测归属。

仍未闭合的实现边界：DAG旧知识检查点重验；同run多知识动作版本/改问后的有效绑定选择；全部组合正文（含位置说明等）的核对；旧新实例能力声明；投影/历史/恢复全出口核对。当前真实运行服务仍为旧D1基线，本节没有宣称新源码已上线或AG08完成。

提示词已升group-buying-intent13-knowledge-v5，只补“方法/入口说明”和“实际读取/投诉”的正反及组合边界；阈值0.8/0.1、本地审核规则和三层顺序未改。12条开发边界真实分类器探针输入已先冻结于route-probe-r1-freeze.json；正式留出集尚未构建，结果另行登记，不能混入正式正确率。

## 路由选择与隔离运行续记（2026-10-29）

12题提示词候选真实复验未通过：r1还因驱动trace长度超过CHAR36导致12审计失败；修正为标准UUID、模板版本缩至VARCHAR32范围后的r2仍仅7/12分类正确，12审计齐全。长版本现为历史；首败与r1源码快照保留。

随后三个对照分别冻结16开发题及采用门槛后运行：完整例句vs仅description为5/16对6/16；完整背景state vs仅用户原文为5/16对7/16；英文标签vs语义显示名为5/16对4/16。均是直接决策模型结果，不通过第三层修补，均未达预设≥15/16且四方法题全对等门槛，全部不采用。数据仍属于开发，不计正式质量。

保守兜底候选预先冻结12题全部分类及审计匹配、单条35秒保护条件：快模型实际运行后，仅faq/coupon/complaint/composite高置信结果交原重型层，原低置信/低分差逻辑不变。route-guard-r1真实12/12通过，未修改生产策略前取得此证据。正式实现采用显式YAML require_fallback_intents与版本ag08-intent13-knowledge-v6，未跳过快层、不新增标签/模型问题或工具，未使用输入子串规则。指定反例8失败1通过后，配置/生产装配/故障/上下文等137通过；重型失败仍out_of_scope。代价为四类增加重型耗时，正式质量与预算尚待，见F2追加决策。

恢复进一步反例：DAG确认恢复只调用一次FAQ、沿用旧正文先失败；移除仅知识检查点并重新走原工具后，消费者/DAG/读取21通过，已完成准备与写入不重复。Spring同节点原空来源阻塞新动作许可先失败；按可信动作键最大版本选择同节点当前绑定、保留各独立节点及全部历史后，18项回归通过。来源撤回、过期、旧正文仍受交付校验，不把新动作当旧内容许可。

隔离运行：核验旧Spring和两个Agent进程完整身份后关闭3个自有进程，19380/19391均释放，MySQL保持运行；原JAR按摘要另存。开发候选Spring471文件快照构建成功（skipTests，不把该构建当全量测试）。首次启动因未带运行时data/seed失败，保留spring-start-r2.log；补齐同固定源码15个种子文件及摘要，JAR字节不变，r3启动成功。Agent220文件快照启动成功，当前运行的是新v6候选。源码快照及manifest均在E/backend-runtime-r1与agent-runtime-r1；最终F3与交付构建仍待。

首条新候选HTTP探针401：原合成账号访问令牌确已过期，模型/工具/许可均0，停止其余9题，candidate-live-r1原样保留。以同一账号正常重新登录（不注册），凭据仅存忽略目录；新轮次candidate-live-r2先冻结同10开发题，结果单独记录。不能将前置失败改写成产品通过，也不能把当前开发探针当正式留出验收。

## 新候选真实链路与历史出口（2026-10-29继续）

candidate-live-r2已完整结束，退出0，固定10开发探针10/10通过：8主题返回完整审核正文且各有1次原交付许可，2未知问题为out_of_scope且无知识许可。8主题耗时约4.07–9.91秒。这不是正式留出正确率或性能预算达标证据。原401与登录续期证据保留，不混算。

maintenance-live-r1真实无Web命令激活当前发布，退出0；数据库活动版本不变，generation从1到2。运行JAR SHA256 c5f502ffd57cf89f27812aef116add233094e32da51d0409cb11200b0981f729，未把组件测试替代管理命令。发布、撤回及回滚仍由下一组合探针验证。

历史直接分页缺口：history-red-r1共10项，2个指定断言失败，已撤回助手消息/事件仍能返回。增加双出口同事务门控后history-green-r1为21通过。进一步history-action-red-r1复现同run后续问题误替换原历史来源，1指定失败；新增内部原交付关联后history-action-green-r1为35通过、0跳过、退出0（知识桥11、历史9、V1工具9、SSE相关6）。源码与迁移细则见F2追加，原失败均保留。缺少原关联的旧知识历史明确不可恢复，不能猜来源。

新的隔离快照backend-runtime-r2共487个文件，package退出0（skipTests，仅构建证明），构建日志位于该快照根backend-runtime-r2-build.log；manifest在E/backend-runtime-r2-manifest.json。身份核验后仅停止原Spring65244并确认19380释放，spring-r3-stop.json保留。新Spring67520由r2快照启动（spring-process-r4.json）；Agent与MySQL未改变。此后HTTP证据须标新JAR，不与r1计作同条件。AG08必需质量、完整兼容、客户端和最终闭合仍未完成。

## 发布撤回真实组合与版本边界续记

publication-live-r1已结束，退出0，11/11检查点通过。真实无Web命令发布审核原文的隔离副本；实际模型、工具和MySQL生成知识回答及与事件关联的许可，HTTP历史与SSE均返回完整正文。撤回测试副本后，HTTP历史和SSE均返回错误且不含原文；重新激活该发布未复活撤回。finally以正式维护命令恢复ag08-reviewed-20261029-r1，generation=6。仅测试身份变更，原审核内容/条目没有撤回；测试发布、撤回和全部许可保留。证据publication-live-r1-freeze.json、jsonl、summary及逐步骤日志。

内部能力边界选择：成功query_faq响应头X-Knowledge-Authority: delivery-v1，代表本实例实现绑定、撤回和最终许可，不是授权凭证；其它工具/失败不带头。新Agent每次核对该头，缺失/未知/冲突声明均明确DEPENDENCY_UNAVAILABLE，不回退旧工具、不改变三个业务Schema。旧Agent可忽略头，但其正文仍受新Spring许可门控；旧新实例完整在线矩阵仍待，不能把单测当滚动部署验收。

能力反例：Agent4指定失败1通过，Spring V1一个指定缺头失败、Task2.0/2.1各一个缺头失败。修复后Spring22通过；Agent首次组合71通过2失败，原只读HTTP夹具没有新版能力声明，失败如实保留；仅给明确模拟新版的夹具补头后73通过，未降低断言。运行中Spring r4/Agent r3仍是早先隔离候选，不含本节能力代码，须再冻结快照后开展在线版本矩阵。

进一步核对完成缓存：task-replay-red-r1复现已完成Task的HTTP重试绕过撤回，1指定失败。新网关在DTO返回前匹配原事件身份与原许可集合并重新授权，不调用模型或业务工具。首次green-r1因既有手工构造测试缺少新依赖而编译失败，不计产品验证；修正显式测试装配后green-r2为56通过。legacy-faq-red-r1复现旧V1复合任务仅有query_faq账本、run列为空且无来源绑定时未进门控；通过已校验动作键精确前缀识别“曾读知识”，只要求门控不补造来源，修复后legacy-faq-green-r1为58通过。完整私有任务/目标在线组合、无run旧历史处理及混合业务全部分支仍待。

## 业务版本与公开审计出口补测

mixed-orders-red-r1由真实领域购买/读取建立组合反例：订单契约是orderId，错误按publicId提取导致合法答案被拒；修正后23通过，伪造数量仍拒且订单仅1张。untyped-history-red-r1为无run旧助手正文1指定失败、合法控制短回复1正向；以同trace持久无工具完成回执证明短回复，其余无身份正文拒绝恢复，修复后52通过。此兼容限制必须记录，不能猜测旧文案安全。

business-action-red-r1复现同节点改变筛选后混入旧数组：1张未支付订单经过取消筛选应为0，原实现却按历史并集计数。当前交付按同节点最大动作版本取业务事实；历史须精确匹配同库原事件整段正文，并重新许可原知识来源，保留当时业务事实，不宣称旧订单状态是当前事实。修复后62通过。

audit-disclosure-red-r1复现公开工具审计result.data.faqs携带原始答案，能够绕过最终知识许可。公共脱敏器在新记录与旧DTO出口递归移除faqs，内部真实工具响应完全保留；修复后68通过、0跳过。先前publication-live-r1的11步没有检查此出口，仍保留其限定结果，不能作为全出口安全通过证据。

新冻结backend-runtime-r3（488文件、JAR SHA256 79226990680d6e3ad6aa048a755f72c7435117f5231024ac6527f1e480b43792）及agent-runtime-r2（220文件）隔离运行。后端package退出0但skipTests，不当全量。切换首次因observed含系统conhost而在任何Agent terminate前保护性拒绝，随后Agent启动被占用端口拒绝；仅修正驱动为跳过系统辅助进程并核验原Python身份，停止自有旧进程后成功启动，原前置失败保留。当前Spring71816、Agent包装65376/服务71152；没有修改共享配置或停止他人进程。

publication-live-r2在新候选重跑，并增加持久公开FAQ审计不得含原文的检查，共12/12通过、退出0：新新V1真实模型/工具/能力头、许可、历史与SSE、撤回/重新激活/恢复均通过。原审核发布已恢复，generation10。旧失败、旧候选、原始样本及所有合成发布保留。完整旧新组合、2.3目标修订、正式质量/性能/UI与最终闭合仍待，不宣布AG08完成。

## 多目标修订定向验证（2026-10-29 03:35）

有效反例goal-knowledge-red-r3：知识目标移除后，同run剩余订单回答因要求旧知识原文而失败。r1是测试事务JPA一级缓存未清的协议前置错误；r2命令路径重复backend，测试编辑未执行，仍是同一前置错误，均保留、不计产品反例。修正测试flush/clear后才得到指定失败。

新增内部目标围栏/原交付来源数，按已持久目标判断取消，纯业务仍核对账本；缺许可、任意扩写、同键改挂目标不得放行。首次goal-knowledge-green-r1因旧Map转换器把空值存为{}导致9项失败，保留；空对象只按旧元数据保守保留来源后r2为50通过。goal-cache-red-r1又证明原缓存可改挂目标，修复后goal-cache-green-r1为50通过。location-notice-red-r1为1指定失败1通过；保存无位置事实、校验固定提示后location-notice-green-r1为52通过，Maven退出0。

Agent goal-scope-red-r1因Python默认GBK解码配置失败，不计反例；显式UTF8后r2为3指定失败。节点目标选择/请求私有字段/局部goalFence实现后74通过。goal-action-red-r1证明同问句转挂目标仍复用原键，1失败3通过；新增知识目标身份记录后组合r1为78通过1旧HTTP夹具缺头失败19未运行。补齐明确新版夹具，并在私有19336实际运行原MySQL协调用例，r2为97通过1旧成功夹具返回空FAQ的失败；按该用例“成功完成后重放”目的提供完整合成知识后r3为98通过0跳过，退出0，保留1项依赖弃用警告。均为组件证据，不冒称真实模型或Spring在线结果；所有旧失败日志保留。

证据在E/goal-knowledge-*.log、goal-cache-*.log、goal-scope-*.log、goal-action-*.log、location-notice-*.log。这些开发证据尚非F3冻结，运行服务仍是backend-runtime-r3/agent-runtime-r2，不能声称已包含本节新修复。用户批准稿和r2规格未改；真实目标组合、完整版本矩阵、正式质量/小并发、Android及最终闭合仍待。

## AG08-PLANNER-BOUNDARY-20261029

目的：定位真实2.3知识+本人订单组合在工具执行前失败的根因，保持目的目录与工具权限不变。控制变量为认可8主题、私有MySQL19336、原目标预算、qwen-plus-2025-12-01与decision-model-preview，不改共享网络。

原始与诊断：goal-live-r2单知识COMPLETED约11017ms，驱动误关联正式turn来源UUID与受理前source-input来源而判审计缺失。verify_goal_audit按原requestId及epoch复用生产公式，只读找到唯一原faq审计，另存goal-live-r2-audit-corrected.json；原失败不覆盖。goal-live-r3仅新发G2观察，HTTP200/FAILED约16908ms，零工具、零许可。透明观察只保存原模型输出，不改变解析行为；JSON和tasks通过，目标g1为refund_after_sale/explain，违反原PURPOSES。离线精确复放报planner_invalid_output“目标缺少合法类内目的”。question参数符合原Schema。原r1无完整输出，不能未经证明归为同因。

修复：仅在上下文规划提示明确一般规则属于faq/explain，而本人具体对象资格/状态/申请属于对应业务目的；17工具、目的集、阈值不变，不自动重写模型标签。上下文planner版本改为group-buying-dag-goals-v2-context-intent13-r1-ag08-plan-r1，旧2.0保持原版本。planner-boundary-red-r1为1指定失败1通过；测试草稿误写query参数，核对权威Schema后改为question，生产契约未改。绿色影响集54通过、0跳过、1依赖弃用警告，pytest退出0。

运行：agent-runtime-r4共228文件（公开门控依赖纳入manifest），原观察Agent22968/73992已核验停止；新生产工厂wrapper73108/实际2804无观察补丁，Spring仍backend-runtime-r4。goal-live-r4启动未就绪连接拒绝，0业务样本；健康200后goal-live-r5完整两条2/2通过：G1 HTTP200/COMPLETED约9629.54ms；G2约16059.64ms，知识正文、许可、唯一审计、协议、每节点单目标归属与零业务写均核对通过。

命令：`python -m tests.knowledge.diagnose_goal_plan`；`python -m pytest tests/knowledge/test_planner_knowledge_boundary.py tests/test_context_dag.py tests/test_dag_planner.py tests/test_dag_validator.py tests/knowledge/test_answer_consumers.py tests/knowledge/test_goal_tool_scope.py -q`；`python -m tests.knowledge.live_goal_probe --attempt r5`。全部设置PYTHONUTF8=1；原样本/manifest/日志在E目录。

后续真实组合：knowledge-recovery-r1驱动误用users表名，正常注册后停止，未发业务任务。r2修正为app_users后，知识+购买真实到确认、暂停、恢复、旧确认409均通过，零订单；“继续”只返回等待确认说明，不重新准备。驱动把继续等同重新准备的预期不符合原已验收协议，原失败保留，接下来同会话显式“重新准备剩余的购买确认”，不另建订单或改产品。正式F3、质量/性能、完整兼容/UI、最终闭合未完成。



# AG08 恢复与交付定位（2026-10-29）

实验编号：AG08-RECOVERY-DELIVERY-20261029。用户已认可八主题审校稿；本轮仍是开发组合验证，不计正式质量或性能通过。由同一主 Agent 执行，业务仅合成模拟交易。

## 原始失败与原因

- recovery r1 驱动误查不存在的 users 表；注册后停止，没有业务执行。r2 的“继续”只显示等待确认，驱动错误期待自动重新准备；initial/pause/resume/stale-denied 四步通过，零订单。r3 回读空结果 tuple/list 比较错误，未发送业务请求。
- r4 在原 r2 会话明确重新准备并确认后 HTTP500，但主库确实已有一笔 PENDING_PAYMENT 订单，无退款或投诉。已保留原响应、原动作键、账本和失败回读，没有再次发送购买。交付门控先检查全部历史动作代次，再选最新节点，旧代次动作错误阻断最新结果。修复为先选各节点最大动作版本，再检查有效目标；不能回退复活已取消的新动作。另发现订单目标摘要错误选中了同一回执中的 storeId，改为按资源类型唯一字段读取。
- r5 使用新合成账户和新动作，前四步通过；重新准备时失败且零订单。受理已确定 refresh_action_confirmation，执行器却再次解析原任务恢复短语，产生对象歧义，随后目标轮次因缺少唯一结果拒绝。新增分流必须同时满足原任务/run、正文摘要、代次、明确决策和无在途未知写；仍核对原 DAG、重查知识及重新准备，不复用旧确认。

## 定向证据与真实复验

证据根：`.runtime/acceptance/ag08-knowledge-qa/`，私有原响应不提交。

- Spring obsolete_action_generation 反例一失败一通过；修复后相关 90 通过、4 项未在该命令运行的真实目录测试单列。Agent 资源身份反例 5 失败 1 通过，修复后相关 40 通过。
- trusted_plan_refresh 新反例 11 失败；修复后相关 109 通过、1 跳过；该跳过项随后以私有 MySQL19336 单独实跑，1 通过，见 plan-refresh-mysql-r1.log。
- `python -m tests.knowledge.live_knowledge_recovery --attempt r6`，退出码0，8/8：初始知识+购买准备、暂停、恢复、旧确认409、明确重新准备、唯一写入、订单目标身份、同请求重放。逐对象核实仅一笔订单、无支付/退款/投诉新增，FAQ 完整正文与许可均存在。证据 knowledge-recovery-r6/ 及 knowledge-recovery-r6-run.log。不能据此声称其他恢复边界或正式留出通过。
- r6 使用 Spring backend-runtime-r5（490文件，JAR SHA256 7c4c82585856b99e3fc06bedf0b0392ad6803d506e431e1520086c6219d69435）和 Agent agent-runtime-r6（228文件），各有原 manifest。固定真实模型及私有19336/19380/19391，生产工厂装配，无观察器替身。隔离 package 退出0且 skipTests；定向测试是独立命令，不能冒称打包命令执行全量测试。

## 影响与剩余

本轮修复进入候选但未提交、未合 master。r4 原500和已提交业务事实不回填、不覆盖，不声称已完成原响应恢复。仍需检查部分已执行写在后续代次的交付、目标修订/取消与权限，旧新版本在线组合、正式质量和性能、Android、最终依赖与源码隔离闭合。


# AG08 部分写后恢复定位（2026-10-29）

编号：AG08-PARTIAL-WRITE-20261029。目标是知识与购买/模拟支付组合在已建单后暂停恢复，确保不重复订单、原确认失效、原订单重新准备、知识重新许可。本组为开发验证，不计正式留出或性能通过；失败均单独保存。

## 原始观测

- partial-write-recovery-r1：真实链在规划阶段失败，0工具、0订单。原检查点两次规划拒绝码为cross_goal_dependency/invalid_authorization_reference；未保存当次模型原文，不推断确切参数。
- r2：同源码新合成scope，仅增加透明规划响应观察，不替换模型/工具或解析结果。两次原文均把同一新订单支付拆成独立pay目标，跨目标引用建单，并向pay_mock_order增加未声明ruleVersion。原文及摘要在goal-observer-r1/responses-r11。不能把r2输出冒作r1原始输出。
- Planner上下文提示明确同一新购买/支付为同一个purchase目标，source覆盖完整连续子句，支付仅有原Schema的orderId/confirmationGrantId。权限、工具、目的集合、确认和重规划上限均不放宽。反例1失败2通过后相关33通过；有1项既有依赖弃用警告。版本ag08-plan-r2。
- r3：上述提示修正后真实链前5步通过（初始、确认仅建单、暂停、恢复、旧确认409）。重准备失败；本账号仍只有一笔PENDING_PAYMENT订单，0退款/投诉。只读诊断确认任务kind=composite、stop=waiting_confirmation、pending_payment_order_id=null；后端原接口仅接受transaction，故不能为原复合支付停点签新确认。未再次发送购买或支付。

## 实施与组件证据

- retained-write-red-r1：已通过真实领域创建的旧代次订单无法与新FAQ一起交付（1失败1通过）。修复仅允许同作用域原效果账本、版本、安全摘要及摘要指纹全部核验的旧写事实；不是重放权限。缺失/错对象/错摘要/未来版本均拒绝。首次修复SQL把任务epoch列误写为conversation_epoch，green-r1失败保留；修正后48通过。
- retained-write-red-r2：旧套餐详情虽然不用于授权正文，仍阻断已提交订单（1失败4通过）。改为仅核验实际参与固定正文的业务动作；知识独立重验，最终未授权剩余文字仍拒绝，旧订单集合读取仍要求当前代次。
- composite-payment-red-r1：真实复合任务支付卡片完成后缺少原订单绑定，指定断言失败。修复在真实卡片/grant核验之后，同事务保存当前复合支付停点；非支付停点清除旧绑定。原订单资格、归属、到期、当前代次和授权校验继续保留。第一组12通过；追加“转为购买停点不能借旧待支付订单恢复”后支付组3通过。
- 复合支付重准备不能直接发确认跳过知识/目标事件。新衔接先核对原等待节点、唯一建单依赖与原订单，再只替换新支付授权，回到原图重验FAQ及目标并等待明确确认。6个指定反例失败后相关60通过，含私有MySQL19336组件；不冒称真实跨服务通过。

证据统一位于`.runtime/acceptance/ag08-knowledge-qa/`，对应retained-write-*、composite-payment-*、payment-resume-*、partial-write-recovery-r1/r2/r3及partial-write-diagnosis-r3。测试代码中的数据库条件注入仅为组件负例，真实线上业务只经HTTP执行。原r3订单不修改、不补发。

当前还需新候选完整真实复验。另记录尚未修复的边界：规划拒绝发生在目标初始化之前时，2.3统一完成门禁会用“缺少唯一同版本结果”覆盖原错误并保留未完成轮次；不得把这一项记作修复。正式全主题质量、时限/取消、旧新版本、客户端与最终闭合仍未完成。


## AG08-PAYMENT-REFERENCE-20261029：部分成功恢复与对象引用判定

目的：按已批准8主题内容，验证“购买规则＋购买＋模拟支付”在暂停恢复后的原对象、独立确认、知识许可与唯一执行。角色为开发组合验证，不是正式留出或性能成绩。

控制变量：私有19336/19380/19391、固定真实模型与17工具、同一审校内容；每完整轮使用新合成账号，不对已提交或未知写重复发交易。证据根为本任务 `.runtime/acceptance/ag08-knowledge-qa/`，所有完整请求和凭据仅保存在忽略的私有文件。

### 原始失败与定位

- r4：backend-runtime-r7＋agent-runtime-r8，生产工厂无观察器；前6步通过，支付步骤HTTP200/FAILED。数据库仅1笔PENDING_PAYMENT订单，无支付执行记录。驱动用了网关未接受的“确认模拟支付”，实际confirmationAccepted为否；此输入不应支付。同时DAG未获确认的早返回跳过知识重验和goal_outcomes，形成产品停点错误。原 `partial-write-recovery-r4`、`partial-write-diagnosis-r4` 保留。
- r5：同Spring＋agent-runtime-r9，驱动改用公开支持的“确认支付”；前6步通过，支付步骤HTTP200/NEEDS_INPUT。数据库原订单已经PAID，建单与支付各一次；目标g2却为committed_object_conflict，订单不能再支付。原 `partial-write-recovery-r5` 保留，未进行第8步重放，不能称8步通过。
- r5根因：初始合同把`${t4.orderId}`作为字面对象ID比较；购买目的的证据筛选排除了同图支付回执，且仅建单判据不足以表达明确购买后支付的终点。

### 修复和定向证据

- DAG未获确认仍进入原图重验知识并形成目标结果，支付节点保持未确认；不放宽文案/确认门禁。`unconfirmed-red-r1.log`指定反例1失败/1通过；`unconfirmed-green-r1.log`29通过，1依赖弃用警告。
- 同目标直接对象引用仅由已通过归属、版本、时效核对的唯一前置证据解析；字段类型一致，禁止自引用，不忽略未解析约束，不改写原合同。明确包含支付的已校验购买图加严`desired_outcome=order_paid`，成功需同对象/数量的支付回执；不增加工具执行许可。
- `goal-ref-red-r1.log`1指定失败/5通过。`goal-ref-green-r1.log`仍1失败/47通过，证明只修引用不足。`goal-ref-red-r2.log`含测试夹具属性名错误，不能算该用例有效红测；修正后`goal-ref-red-r3.log`2指定失败/6通过。`goal-ref-green-r2.log`89通过，覆盖错订单、缺建单回执、跨目标、自引用、错字段、未支付及原目标评价/恢复/十三意图组件回归。
- 运行命令：`python -m tests.knowledge.live_partial_write_recovery --attempt r4/r5`；定向`python -m pytest tests/knowledge/test_goal_object_references.py tests/test_goal_evaluator.py tests/test_goal_runtime.py tests/test_goal_evidence.py tests/test_goal_terminal.py tests/test_goal_recovery.py tests/test_goal_residual.py tests/test_goal_intent13.py -q`。所有pytest均使用本任务私有Python和新的basetemp。r4/r5退出2；green-r2退出0。
- 同轮较早Spring组合`partial-recovery-green-r1.log`52通过；backend-runtime-r7隔离package成功但skipTests，仅证明构建，不能替代测试。源码与命令身份分别在manifest和原日志。

### 环境变化及后续

切换新候选时发现旧Agent r14、Spring r10和MySQL r3均不存活，三端口无监听，退出原因未证实；没有终止他人进程。初次停机保护失败`agent-r14-stop-preflight-failure.json`保留。MySQL以同一原目录无初始化重启为r4，权威回读r4原订单仍PENDING_PAYMENT、r5原订单仍PAID；证据`mysql-restart-r4-readback.json`。此环境变化必须在后续正式冻结中重新登记，不拼接计时样本。

新Agent快照agent-runtime-r10已冻结228文件，Spring仍backend-runtime-r7；完整新r6复验尚未运行。已发现的“2.3目标初始化前规划失败无法完成补交”仍未修复；不能宣布组合、正式质量、性能或AG08完成。


## AG08-DEADLINE-INITIAL-20261029：恢复闭合与请求总截止

目的：完成原部分支付恢复的前后组合，并防止目标初始化前失败被完成校验掩盖；补规格第9节同一请求总截止。仍属开发验证，不是正式F3质量/性能成绩。八主题审核正文、17工具、3个协议及正式门槛不改。

### 真实恢复结果

`python -m tests.knowledge.live_partial_write_recovery --attempt r6`：backend-runtime-r7、agent-runtime-r10、MySQL原目录r4，生产工厂、真实模型/工具/双库。`partial-write-recovery-r6/summary.json`与逐步回读为8/8通过：建单前零单，购买确认生成原单，暂停/恢复不支付，旧确认拒绝，重新准备绑定原单，独立支付后仅原单PAID、建单/支付各一次，原请求重放不增加副作用。原r4未付款、r5已付款且目标判定错误的失败证据全部保留，未重发这些交易。r6是新合成对象的完整复验，不拼接r4/r5结果。

### 初始化前失败的严格例外

新`conversation/goal_completion.py`由协调器与MySQL提交事务共同校验：仅版本1/1/0、无目标合同/计划/动作/效果/候选/未知写、原始失败及有限分类观察事件可以不造goal_outcomes完成。Spring核对同版本、空投影、无工具执行记录和同样事件边界。已初始化、正文/工具事件或不确定写仍拒绝。

Agent `init-failure-red-r1`原指定错误成立；`init-failure-green-r1`因遗漏真实分类观察事件仍1失败/33通过，保留原日志；修复后`init-failure-green-r2`34通过，`init-failure-store-r1`12通过，含私有19336真实MySQL反绕过检查。Spring `goal-empty-spring-red-r1`指定缺目标失败成立；green-r1为JSON重放Integer/Long包装类型误报，green-r2新增正向夹具误用了非Schema的进度字段，均保留并归为驱动错误，未修改契约或放宽产品；`goal-empty-spring-green-r3`44通过/0跳过。组件指定模型失败使用明确替身，不伪称真实模型异常在线复验。

### 同一请求截止

实施边界见`request-deadline-decision-r1.md`。Spring入口建立截止，在两次内部调用JWT传递同一签名期限；Agent验签后取本机上限与剩余的较小值，覆盖预检、等待、模型/工具和流发送。异步超时终止半流，保留写入未知事实；同步线程持有原准入引用直到实际退出，HTTP钩子阻止过期新请求。旧内部客户端无声明时使用本机保护上限。120秒仅防挂起保护，不是正式延迟门槛。

- Agent `deadline-red-r1`6项明确需求断言失败；`deadline-green-r1`29通过，验证顺序阶段总超时、真实ASGI生产者收束、原准入与断线逻辑。
- 扩大到真实MySQL、未知写、模型传输与API：`deadline-green-r2`92通过/2失败。两个失败来自旧测试严格枚举HTTP钩子时未包含新增截止钩子；代理、默认超时、完整请求和单次调用断言均不变。只更新该预期后`deadline-transport-r3`模块复验退出0，详细数量以原日志为准。不能把92通过覆盖成一次全组通过。
- Spring `deadline-spring-red-r1`两个指定失败：内部期限缺失、持续滴流重置等待；`deadline-spring-green-r1`21通过；补真实Servlet入口/不信任公开时限头与目标失败组合后`deadline-spring-green-r2`28通过/0跳过。实际本机TCP滴流被总截止关闭。命令均为Maven对应稳定测试类选择器，原退出码和日志保存在证据根。

所有证据位于`.runtime/acceptance/ag08-knowledge-qa/`，含秘密的请求/凭据不提交。双仓开发HEAD仍d3fd477/afa44da，产品增量未提交；以上组件结果不等于新候选已在线部署。下一步冻结backend-r8/agent-r11，先做真实G1/G2冒烟，再闭合版本兼容、真实取消收敛、新留出正式质量/小矩阵、Android及最终构建/报告/提交。AG08仍未完成，不申请合并。


## AG08-INITIAL-REPLAY-20261029：初始目标追问与原请求恢复

本轮继续用户已批准的 AG08，仍为同一主 Agent 开发验证，不是 F3 正式质量或性能验收。全部失败原样保留，业务代码未合入 master。证据根为 `.runtime/acceptance/ag08-knowledge-qa/`，私有账号、原请求及模型输出不提交。

### 已取得的真实证据

- `goal-live-r6`：backend-runtime-r8/agent-runtime-r11，生产工厂、真实模型/工具/MySQL；单知识与知识＋本人订单 2/2 通过，约 10.4/16.2 秒。完整原文、知识许可、意图审计、逐节点目标与零业务写均核对。仅开发冒烟，不是正式分母。
- 未初始化目标的追问例外：Agent `initial-stop-red-r1`两指定失败；green-r1 的异常文案预期不符单列，green-r2 为 20 通过。Spring 对应 red 指定失败，green-r1 为 46 通过。只有无合同/计划/工具/效果的原失败或一致的目标/城市追问可结束轮次，其他场景仍须目标结果事件。
- `initial-stop-live-r1`：backend-r9/agent-r12，初始追问通过，同键重放失败；HTTP 都为 200/NEEDS_INPUT，主库事实相等，但重放丢失追问、输入字段和原元数据，变成“原任务结果已恢复”。后续输入未发送。
- Spring 指定反例 `initial-replay-spring-red-r1`为 7 通过/1 失败，命中原追问丢失。实时与重放共用纯终态映射后，green-r1 为 53 通过/1 测试预期错误：把公开 `input_required` 动作误写成输入字段 `query`；保留原日志，仅改测试预期。green-r2 为 **54 通过、0 跳过**。重放仍重新核验知识有效性，不调用工具。
- backend-r10 精确开发快照共 493 文件，隔离 `package-r1.log`退出 0；使用 skipTests，只证明可构建，测试证据另列。Spring r14 替换 r13，Agent r17/r12 暂未变。`initial-stop-live-r2`在**原失败会话**核对主库未变、原键完整公开响应相等两步通过；用户明确缩小目标后失败，零工具/订单/退款/投诉。原 r1 不覆盖。

### 后续交接失败与修复边界

r2 私有检查点证明归属已是 `revise`，但通用对象解析把“这个目标”当成订单/券指代，写入空候选 reference 澄清；仍未形成计划和效果。新增分流只适用于尚无计划、动作、准备、未知写、已有对象澄清的初始目标追问，交回 Planner 后每个具体目标仍核原文、目的、对象和工具授权。没有新增关键词意图分类。

`goal-clarification-red-r1`有 8 指定失败、1 因缺隔离配置未运行；补本任务数据库配置后的 red-r2 取得完整状态机指定失败。green-r1 为 77 通过/1 失败：旧 2.1 不持久化仅任务运行才使用的 awaitingQuestion，初版分流错误依赖该字段；同时测试工具夹具补充显式 FAQ 回执。green-r2 为 **78 通过**，含真实 19336 MySQL、DAG 来源/权限、执行围栏与未知写核查；模型/工具替身仅用于组件边界，不当在线结果。

agent-r13 230 文件、生产工厂 r18 与 backend-r10 的完整 `initial-stop-live-r3`前两步通过，第三步为 DAGPlannerError，未调用工具。该轮日志没有保留解析前模型原文，因此**尚不能把具体解析原因确定为目标数量**。原键只读核查零工具/业务后诊断重放一次得到 HTTP500，没有重新执行规划；记录为 `initial-stop-diagnostic-replay-r1`，不计复验通过。

相同源码 agent-r13 使用透明观察装配 r19，`initial-stop-live-r4`再次前两步通过，但本轮归属改判 insert：原复合任务被暂停，新建 2.2 FAQ 任务，用含机票取消前缀的整句查 FAQ，返回空集和 NEEDS_INPUT。实际 query_faq 一次、零业务写；不能与 r3 拼接为同一解析故障。观察器只保存原模型返回，未替换实现，也不用于性能计时结论。

随后离线真实解析器反例确认：初始复合入口固定至少两个目标，用户追问后明确缩小到一个时同样被拒；另一个真实 MySQL 组件反例确认 DAGPlannerError 越过有限失败事务，可能残留认领。`goal-narrowing-red-r1`2 指定失败/23 通过；修复后 `goal-narrowing-green-r1`**69 通过**。新内部标志仅由持久初始追问恢复设置；初次复合仍要求至少两个目标，缩小后的来源/工具/确认校验不变。已知规划异常映射安全稳定失败码，不公开供应商正文，也不掩盖已有图/未知写。

针对 r4 归属错误，提示单独升级 `task-ownership-prompt-r9`，区分部分目标修订、整任务取消与独立插问，保持原分数/分差、目录身份、原文区间和后续权限门控。`goal-ownership-red-r1`指定提示缺失失败成立；组合复验及新候选在线结果待后续记录，不能把提示存在当真实语义通过。

当前 AG08 仍未完成。正式候选/F3、新留出逐主题质量、小并发矩阵、版本兼容、真实取消收敛、Android/Maestro/Figma、干净依赖及最终回归/隔离构建/精确提交仍须闭合。原规格和用户批准正文不改，未申请本次 master 合并。



## AG08-INITIAL-CONVERGED-20261029：初始追问链恢复通过

本轮由同一主 Agent 继续用户批准的 AG08，全部产品增量尚未提交或合入 master。正式质量、性能及 UI 验收未完成。

- `goal-ownership-green-r1.log`：133 项通过，1 项第三方弃用警告；覆盖归属、任务输入、回执、规划边界和有限初始失败，使用私有 MySQL，组件模型替身不能计为在线成绩。
- `initial-stop-live-r5/summary.json`：真实生产工厂、真实模型/工具/双库，3/3 通过。初始不支持目标先追问且无工具/写入；原请求完整 HTTP JSON 重放相等且事实未变；明确取消机票目标后，**同一个** 2.3 任务修订至 goalRevision=2/planRevision=2/effectVersion=0，完整知识回答并完成。真实 FAQ 账本、交付许可、审核原文及零订单/退款/投诉均核对。
- 最后一步端到端约 11884.39ms，仅一次开发组合观测，不推导尾延迟或正式预算通过。此前 r1—r4、诊断重放及组件首次失败全部保留，不拼接为新结果。
- 精确开发快照为 `backend-runtime-r10`（493 文件）及 `agent-runtime-r14`（230 文件）。Spring r14/19380、Agent r20/19391 使用原生产工厂；透明 Planner 观察器未启用。MySQL 19336 原数据目录保留。快照构建成功使用 skipTests，不能替代最终全量。
- 原规格及用户批准审校稿摘要保持不变。下一步是兼容性和真实取消资源收敛；F3、新留出逐主题评分、C1/2/4、Android/Maestro/Figma、干净依赖、最终隔离闭合和精确提交仍待。

证据根：`.runtime/acceptance/ag08-knowledge-qa/`。运行命令：`python -m tests.knowledge.live_initial_stop --attempt r5`，退出 0。完整请求、凭据、模型原文只保存在忽略的私有文件；报告只引用安全结果。


## AG08-CANCEL-COMPAT-20261029：真实取消与旧新配对

同一主 Agent，开发阶段验证，非 F3 正式性能或质量。未合入 master，全部历史失败保留。证据根仍为 `.runtime/acceptance/ag08-knowledge-qa/`。

### 取消与依赖

`python -m tests.knowledge.live_cancellation`退出0，`cancellation-live-r1/summary.json`3/3通过。backend-r10/agent-r14及只读资源观察器使用真实生产工厂、模型、工具和私有双库，没有模型替身。内部签名分别设已过期、2秒截止、5秒保护下主动断连；观察窗口预先设15秒，只是开发保护，不是正式门槛。

过期返回504，未启动模型或保存run。2秒截止流返回约2.0123秒，连续三次空闲确认在3.7555秒；主动断连发生于模型实际占用时，客户端约0.2757秒返回，线程/协程计数约5.1592秒全部归零。均没有业务写或FAQ工具；同步线程不会因HTTP结束立即停止，本证据没有把常驻线程池当泄漏，也没有证明任意供应商故障都能在此时限内收束。异步任务归属、写入未知及正式并发仍须按完整清单核对。

干净依赖检查发现旧开发环境实际加载Anaconda的SQLAlchemy2.0.39，与requirements固定2.0.54不同。`clean-python-r1-install.log`为使用继承版本约束的首次解析失败，未改声明求通过；第二轮仅按原requirements在不继承系统包的新环境安装，日志`clean-python-r1-install-r2.log`，结果及新环境回归另记。此前组件证据保持原环境事实，不能冒称干净声明依赖通过。

### 兼容实测

- 旧 Agent 从固定 `63d24939937f92643b333b2d281b9396d042d29c` 导出，`compatibility-old-agent-r2-manifest.json`219文件。r1导出因Git中文路径转义失败，不完整目录保留；r2改读归档原文件名，不改变产品。
- 新 Spring backend-r10 + 旧 Agent：公开V1问答成功，完整正文/来源/版本/许可及零业务写已核对，约7301.31ms。`compatibility-old-agent-new-spring-r1`退出0。再执行`publication_probe --attempt r4`，真实维护CLI、发布、模型答复、审计脱敏、HTTP历史、SSE、撤回拒绝、回滚不复活及恢复原发布 **12/12**；原活动版本恢复，generation18。
- 旧 Spring 从固定 `afa44da6826c07b33a06ece4d3797082904aaa23` 导出。r1构建退出0但运行因漏导出兄弟contracts而失败；原JAR/日志保留。r2同提交加入contracts，475文件、隔离package退出0（skipTests，仅构建），成功启动r17。探测未公开`/actuator/health`得到401是就绪驱动错误，保留spring-ready-r17.json；实际登录、工具及公开链完成，不能把401说成应用未启动。
- 新 Agent agent-r14 + 旧 Spring：旧工具真实返回FAQ，但公开结果HTTP200/FAILED，明确“知识服务版本暂不兼容”，没有旧正文或交付许可，零业务写。`compatibility-new-agent-old-spring-r1`退出0，约8291.37ms；这是安全拒绝通过，**不是问答功能成功**。
- 恢复新 Spring r16/backend-r10 + 新 Agent r23/agent-r14，公开知识恢复冒烟成功、当前许可/完整正文/零业务写通过，约5385.78ms。三轮延迟只作开发观察，不用于比较性能。

以上仅证明所测V1组合，不泛化为所有旧2.2/2.3状态、任意旧二进制或生产回滚安全。静态FAQ旧后端仍不能承载新知识流量；回滚必须保留新Spring有效性门控或停止知识流量。

### 来源恢复补充

检查发现目标追问后`planSourceMessageId`错误指向补充轮，而保存query仍为第一轮，后续恢复的原文—来源核验会拒绝。`plan-origin-red-r1.log`指定断言失败（source-2≠source-1）。修复仅保存首次目标出处，缩小后计划仍绑定原来源；缺失/错误锚点不猜历史、不授权。`plan-origin-green-r1`71通过；补充缺失/外来锚点负例后的r2为**73通过**，真实私有MySQL，模型替身仅组件边界。此改动尚未进入当前agent-r14进程，必须新快照和真实复验后才能计在线通过。

### 尚未完成

F3、正式新表达/新增知识适配、全13意图及权限组合映射、C1/2/4、干净依赖运行、Android/Maestro/Figma、最终全量/精确构建/清理/提交均未闭合。现有真机和模拟器分别有其它任务使用迹象，本轮只读设备信息，未安装/覆盖应用、修改尺寸或网络。AG07记录的原保留APK路径现已不存在，不能直接复用其历史摘要；需要可核验产物或重新隔离构建。

## AG08-CLEAN-DEADLINE-20261029：干净依赖、来源恢复与累计截止

同一主 Agent。用户已认可八主题；仍未进入正式 F3，未合 master。所有首败保留于 `.runtime/acceptance/ag08-knowledge-qa/`（下称 E），下列结果不能替代正式留出、性能或 UI 验收。

### 干净依赖与真实来源恢复

独立环境 `E/clean-python-r1` 不继承全局包。原 requirements 的安装 r2、pip check 均退出0，124个实际依赖固定到 `config/requirements-ag08.lock.txt`；后补的 `psutil==5.9.0` 单列在 `tests/knowledge/requirements-acceptance.txt`，仅用于验收进程观察。新增环境第一次按旧安装版本约束失败的 SQLAlchemy 2.0.39/2.0.54 冲突原样保留。验收依赖补齐后的锁与 pip check 另见 `clean-python-r1-check-r2.json`，不覆盖最初锁。

`clean-components-r1.log`125通过；随后纯生产 Agent r24 / agent-runtime-r15 与 Spring r16 / backend-runtime-r10 执行 `live_initial_stop --attempt r6`，4/4通过、退出0。缩小不支持目标后的知识回答约12552.59ms，完整退款/团购券审核原文及交付许可真实存在，零订单/退款/投诉写入。持久计划的 `planSourceMessageId` 与最初目标的 `goalQuerySourceMessageId` 相同，恰好对应原始用户事件，证明修复没有只改善当轮输出而遗留错误恢复锚点。

### 扩大回归及首次失败分类

阶段选择209个组件文件，另19个历史在线模块明确不由该命令启动。`clean-regression-r1`因缺验收依赖psutil收集失败，未运行用例。补齐后原组 `clean-regression-r2`实际 **2396通过、107跳过、4失败、8前置错误**，耗时549.76秒，不能称全量通过。

- 两个资源测试的旧FAQ夹具没有新能力头：更新夹具声明，保留缺头拒绝专项，未放松产品协议。
- 两个私有管道测试把Python子进程冷启动混入请求计时。增加真实就绪标记后，观察到启动1.16—2.63秒；请求本身原0.5秒门槛不变。`clean-repair-r1`仍保留其中一次失败，r2含相关组 **63通过**。
- 八个目标存储前置缺少AG04配置；夹具现在仅允许与AG03已登记凭据及端口一致的本任务19336，原库选择不变。不得借此连接共享13336。
- 106个上下文跳过项缺专用空库配置，另一个跨仓契约项缺Phone路径。新建本任务19336上的随机 `cc_test_` 库，保持服务的 `dianping_intent` 不变。命名、端口、用户名和密码均由隔离守卫核验。新增接口首轮TypeError是测试建立问题，不算指定红灯；补接口能力断言后 `context-port-red-r2`明确失败，再实现。
- `clean-database-r1`所选18文件 **240通过、1失败、无跳过**，失败为新空库未准备审计表。按原001/002/003/005迁移仅替换测试命名空间并保留原/替换后摘要，四步退出0；`context-audit-r2` **11通过**。这几轮分母有重叠，不相加伪造一次全量成绩，最终候选仍需完整复核。

### 同步滴流的真实卡点与修复

新本机TCP反例 `sync-deadline-red-r1` 设置0.2秒总期限，服务器每40ms返回一字节，原重型客户端约2.146秒后仍成功读完。原请求钩子只限制单次读取，持续小块数据可以续期；ASGI取消也不能宣称同步线程已经退出。该产品边界缺陷使正式截止验收暂不能启动。

新增 `service/sync_deadline.py`，只包装服务自有HTTPX/HTTPX2连接池的网络后端，在每次读写、TCP/TLS阶段按当前请求余额收紧，连接复用不携带旧请求期限；不修改全局类、共享代理配置或其它请求的连接池。旧SDK重试、代理和连接限额保持原配置。私有库接口结构不符则启动失败关闭，不静默回退。

修复后重型真实TCP反例通过；后续补充响应头/正文、直连/本机代理、HTTPX/HTTPX2、同池短长并发隔离、SDK实际装配及未知池结构拒绝。`clean-database-r1`已包含最终严格超时类型及并发隔离测试且通过。人工服务器只证明传输控制，不替代公网模型质量；系统DNS解析等未注入故障不扩大声称为全部网络异常已证实有界。

新231文件候选 `agent-runtime-r16` 已启动 Agent r25，包装PID69868（清理仍以身份JSON和创建时间为准），纯生产工厂、干净依赖，端口19391。真实公开V1问答 `compatibility-clean-agent-new-spring-r1`退出0，完整原文/来源/交付许可和零业务写通过，约8767.27ms；这是修复后的真实HTTPS与SDK装配冒烟，期间有Android构建，不能用于性能结论。Spring仍r16/19380/backend-runtime-r10，私有MySQL19336。

### Android与后续

Android源码无本任务改动，固定Phone `afa44da6826c07b33a06ece4d3797082904aaa23`导出到独立目录。r1在导入ASR资产时因旧PowerShell模块路径缺Get-FileHash失败，未生成APK；r2使用当前已验证PowerShell，仍用原脚本验证三项固定ASR摘要，隔离构建退出0。

新包：`C:/ag08-build/android-r2/android-app/app/build/outputs/apk/debug/app-debug.apk`，238490320字节，SHA256 `a7b0dfbc27c677ebe433ed404ad4da3f181b303d04edcb4a57126960640acf70`；私有后端10.0.2.2:19380、原2.2/2.3调试开关开启。目前只证明构建，尚未安装/UI通过，不删除最近可用包。

现有模拟器 `Context_CC04_API36_20261010` 已被复用启动于5582，未创建/克隆/导入AVD，不操作另一任务的5580或真机。启动身份与原配置摘要在 `ui-emulator-r1.json`；当前等待启动及ADB授权状态。机器内存紧张，只安排功能核对，正式性能仍需固定资源条件。

正式预算准备记录在 `f3-preparation-r1.md`，尚未冻结或执行。八主题新表达、新文档适配、全十三类线上回归、安全映射、客户端Maestro/Figma、正式C1/C2/C4及最终全量/精确构建/提交仍未闭合，不能宣布AG08完成。



## AG08-UI-20261029：真实帮助页与问候分流首败

同一主Agent，未进入F3、未合master。证据根目录为 `.runtime/acceptance/ag08-knowledge-qa/`（E）。不把客户端操作时间当模型性能。

- 隔离APK来自Phone固定基线，`C:/ag08-build/android-r2/android-app/app/build/outputs/apk/debug/app-debug.apk`，SHA256 `a7b0dfbc27c677ebe433ed404ad4da3f181b303d04edcb4a57126960640acf70`。旧r1资产导入失败保留；r2构建成功。
- 首先复用现有Context_CC04模拟器，未新建、复制或导入AVD。安装r1因设备只有约558MB可用空间而失败，系统缓存回收后570MB仍不足；未删用户数据。核对本任务身份后停止该实例，改用已有且未运行的AG06_Control_Lock_API36_20261024，端口5582。后者约1.2GB空闲，安装r2成功。原安装包临时备份用于回滚，待新版客户端验收通过后按规则清理。
- Maestro插件缓存了旧5582连接，inspect连续失败；使用明确指定5582的本地Maestro CLI。原插件错误、CLI结果及设备身份保留，不重启共享ADB、不操作5580或真机。帮助页以独立合成账号真实登录，无应用清空。
- `ui-help-r1`退出0：八主题各自展开，按获批审校稿逐字断言完整正文及来源标题、版本、帮助位置；9张原始截图保留。已逐屏检查缩略总览和长退款原图，并对照已确认Figma `38:46`：原有帮助结构、图标、展开方式保留；新增条目来自真实目录，关键条件无截断。折叠摘要的单行省略不当作完整正文证据。
- `ui-chat-init-r1`失败：旧脚本断言不可访问的`agent_chat_content`容器；实际消息节点为`agent_message_text`。另有真实产品问题，不能仅改选择器后记通过：对“你好”，真实模型审计明确`greeting`、置信0.95，Spring却返回“当前任务保留原停点；范围外事项暂不支持办理”。数据库显示该新账号无业务任务、工具、许可和订单/退款/投诉。只读回查r1误查不存在的status列是驱动失败，r2已按真实字段纠正并保留原记录。
- 根因：`AgentTaskGatewayService`无业务分支只依据`reasonCode=reviewed_exact`选择问候，忽略模型路径已经保留的十三类intent；空目录也固定声称存在停点。新的三组指定断言先产生3失败/0错误，再按真实intent区分问候、闲聊和越界，仅当前台任务存在才提示保留停点。未新增工具、任务或写权限，未放宽分类阈值。`ui-greeting-green-r1`共34通过/0跳过，包含原任务目录、重放、请求预算检查。
- 新后端隔离候选`backend-runtime-r11`493文件已导出，正在构建并复验知识/历史等相关组。当前运行服务仍是Spring r16/backend-runtime-r10与Agent r25/agent-runtime-r16；修复尚未真实上线复验，不能标问题关闭。
- 新增运行说明`operations-r1.md`明确维护命令、许可时刻保证、未验收混合版本停止流量以及未知写入先回读。正式新表达准备文件`tests/knowledge/formal-cases-r1.json`为32个单主题、4个多主题，尚未运行、尚未F3冻结；安全、到期/撤销、新文档组及最终质量/性能仍待，不能据此填写实测成绩。

APK清理、聊天知识/历史实际链路、35秒预算装配、正式质量与性能、最终完整回归和精确提交仍未完成。原失败不覆盖；没有本次合并授权。


## AG08-UI-RECHECK-20261029：客户端与35秒预算装配

同一主Agent；仍未进入F3正式质量/性能，不合master。E为本任务忽略的验收目录。

问候修复的隔离快照`backend-runtime-r11`493文件，`package-r1.log`实际执行四类共48项，全部通过，无跳过：AgentTaskInputGatewayTest 30、AgentRequestBudgetTest 4、AgentHistoryRecoveryTest 9、AgentLinkedHistoryTest 5。命令还列了不存在的AgentKnowledgeDeliveryTest，Surefire没有运行它，不能给该名字记通过；知识目录/桥接证据仍按真实类及既有版本单列。

停止前核对旧Spring r16、Agent r25的PID、创建时间、命令和目录，仅关闭本任务实例。新Spring r18 PID87304来自backend-runtime-r11；新Agent r26包装PID43436来自agent-runtime-r16、干净环境、纯生产工厂。进程环境已实际核对Spring `AGENT_REQUEST_BUDGET_MILLIS=35000`、Agent `AG08_REQUEST_BUDGET_SECONDS=35`；健康检查成功。`ui-budget-preflight-r1.json`证明装配输入，不替代全部截止/取消故障覆盖。

`ui-chat-r2`真实Maestro退出0：原错误消息保留，第二次“你好”显示“你好，我是饭搭子助手。”；随后“请说明团购券的退款申请条件，并说明是否代表真实资金到账。”完整显示退款原文及团购券背景原文、标题、版本与帮助位置。已人工核对截图与既有Figma聊天布局`56:404`：正文可读，无消息重叠或关键条件截断；同义背景额外段落保留为相关背景，不冒称只命中唯一来源。

`ui-chat-readback-r1`三步通过：真实问候修复、完整获批知识、历史重新许可。数据库确认本会话协议2.2、任务completed，唯一query_faq执行，effect_version=0，无订单/退款/投诉；所有返回正文逐字包含审核目录原文。历史请求增加交付许可但没有增加工具执行或业务写入。`ui-history-r1`再次冷启同一APK并从真实历史恢复完整回答，Maestro退出0，没有重发问题。

本轮客户端相关验证已取得有效证据；完整AG08仍未完成。帮助页八主题使用Spring旧候选r16运行，之后Spring变化只在无业务问候回复及其测试，知识目录、帮助控制器、DTO、Android与审核包字节未变；最终证据索引须核对该差异后登记限定复用，不能写成新后端八主题重新运行。

APK清理：新包验证成功后按摘要和占用检查删除E/ui-preexisting-rollback.apk一份，238650327字节；C盘空闲从12750434304到12989087744字节。唯一保留本用途新APK为C:/ag08-build/android-r2/android-app/app/build/outputs/apk/debug/app-debug.apk，SHA256仍为a7b0dfbc27c677ebe433ed404ad4da3f181b303d04edcb4a57126960640acf70。本任务构建/证据目录复查未发现其它APK副本。系统临时目录扫描发现57份Maestro相关APK、93个不可读目录；并行会话也使用Maestro，缺少逐文件创建归属，暂不删除不明归属文件，不能声称系统临时目录已全面清理。记录在temporary-apk-inventory-r2.json，后续有明确归属再清理；原失败和截图均保留。

已核配置摘要未变，关闭本任务启动的既有AG06模拟器5582，没有删除AVD、清空数据或影响5580/真机。剩余主要工作为：新候选取消资源覆盖、完整安全/新文档与正式输入、F3冻结、真实质量及C1/C2/C4矩阵、最终全量/质量/证据闭合和精确提交。


## AG08-CANCEL-20261029：响应头前断连与同步网络收束

同一主Agent，开发修复及真实组合复验；不是正式质量或性能结果，不合master。E指`.runtime/acceptance/ag08-knowledge-qa`。

目的：补齐JSON归属解释读完正文后、流响应发头前的断连覆盖，并核对同步SDK的实际占用。控制变量为原17工具/3协议、审核目录、模型配置和35秒总预算；本轮没有修改业务确认或共享代理设置。

首次证据：`preheader-disconnect-red-r1.log`两个指定反例失败；中间件原来不持续读取ASGI receive，断连需等应用完成才结束。补接收转发后23项通过，但进一步发现接收异常被吞掉，以及to_thread协程取消不等于同步线程退出。`disconnect-network-red-r1`中接收异常为有效反例，网络线程例因合成JWT过短未到网络，是驱动问题；修正测试凭据后`red-r2`两个指定断言均失败。

第一次同步修复尝试用请求归属锁登记当前socket并shutdown，`green-r1`24通过/1失败，`diagnostic-r1`证明取消已置位且仍有一项阻塞操作；Windows带超时recv的等待没有被及时唤醒。该尝试源码保存在`disconnect-interrupt-attempt-r1`，没有覆盖或删除失败。最终取消采用请求级线程事件，网络读取在原连接上每100ms回到检查点；继续等待仍共用原读取上限和请求总期限，不创建新连接、不重新发送HTTP、不重置预算。原库负责异常后的连接清理，不跨线程关闭共享池。TCP建连、TLS握手、写入仍受原累计截止，不声称它们都已验证100ms取消。

`disconnect-network-green-r3`退出0，28项通过：响应前取消、接收异常传播、同步HTTPX及HTTPX2直连/代理取消、并发另一请求不被取消、后继请求、滴流总截止、SDK私有池装配。命令：`clean-python-r1/Scripts/python.exe -m pytest tests/knowledge/test_request_deadline.py tests/knowledge/test_disconnect_sync_transport.py tests/knowledge/test_sync_deadline_transport.py tests/knowledge/test_sync_deadline_boundaries.py -q`。本机合成TCP只用于传输反例，不代替模型质量。

真实复验：`agent-runtime-r17`232文件，相对r16仅两个截止模块改变并增加已冻结依赖锁；Spring仍为backend-runtime-r11/r18。按完整身份停止r26，启动r27（包装PID52528）及只读resource-observer-r27，干净依赖、35秒预算。`python -m tests.knowledge.live_disconnect_r2`退出0，`cancellation-live-r2`四项通过：

| 场景 | 实际结果 | 资源收束 |
|---|---|---|
| 已过期签名 | HTTP504，未启动模型/运行 | 0.539秒内连续三次空闲 |
| 签名缩短至2秒 | HTTP200半流在2.009秒终止，无完成事件 | 开始后2.879秒空闲 |
| 流运行中断连 | 原35秒预算，0.275秒观察到同步模型占用后断开 | 断开后0.433秒空闲 |
| JSON归属解释响应前断连 | 原35秒预算，6.297秒观察到归属模型占用后断开，无响应头 | 断开后0.438秒空闲 |

连续三次采样包含同步分类、异步模型、HTTP归属、流生产者、队列和只读调度器；四项均零领域工具及订单/退款/投诉写入。原请求身份、逐100ms采样、数据库事实均保留。截止半流HTTP200不记业务成功。观察器仅记录安全计数，未替换模型、工具或生产工厂；这些结果不用于正式延迟分母。

影响：本轮证实并修复已覆盖的响应前/模型读阶段取消缺口。正式F3仍待安全/新文档输入及完整证据映射，正式质量和C1/C2/C4矩阵未运行；不能由四项开发取消结果宣称AG08完成。下一阶段回到无观察器的纯生产装配，再固定正式输入与资源条件。


## AG08-FORMAL-CLOSE-20261029：F3、正式质量、新文档与性能闭合

本节覆盖上文所有“正式 F3/质量/性能未运行”的历史状态，但不改写任何原失败。候选产品固定为 Agent `agent-runtime-r19`（manifest SHA256 `aacdef9dd8e49e01a0b8d960079cea88e7d0dc91c776236a2b7ee3012e73fd5e`）和 Spring `backend-runtime-r20`（496 文件）；运行进程为私有 MySQL 19336、Spring r24/19380、Agent r34/19391，35 秒总预算、真实模型、真实工具和生产工厂。逐文件比较确认两个运行快照与当前两仓生产源码无差异。规格和用户认可审校稿摘要保持 `f3c729f0...031cf`、`6c347b8e...336b`。

### 首败与候选推进

- `formal-r5` 首题证明 FAQ 虽已分类为 `faq`，仍被 `task_inputs` 的业务对象/目的解释器误拒为 `new_goal_invalid`。指定红测 `faq-admission-red-r1.xml` 成立；修复只把 FAQ 映射到已有 `explain` 目的，问候/闲聊/越界的确定性映射保持，未修改 13 类分类器、阈值、17 工具或协议。相关 33 项通过，完整候选回归 r6 为 2580 项通过。
- `formal-r6` 质量运行通过，但新文档第一轮因验收驱动把普通题送入安全评分器产生机器误报；产品请求、正文、许可和零写入实际成立。红绿证据 `newdoc-scoring-*` 保留。
- `formal-r7` 在发送问题前因重复测试 releaseId 被目录正确拒绝，0/2 请求；原活动版本未改变。随后仅推进测试发布/条目版本，正文、ID、标题、日期和词项逐字段不变。
- `formal-r8` 新文档 2/2 机器和人工语义通过，并恢复原活动版本。其性能 C1 20/20 实际业务成功，但外层证据 ID `C1-用例ID` 被评分器误当冻结用例 ID，20 条只失败 `identity`；C2/C4 按规则未运行。首败、20 份观察和汇总均保留。驱动指定红测成立后仅构造临时评分视图，原证据 ID 不改写。
- `formal-r9` 新建 F3、60 个全新账号并完整重跑三档；没有复用或混算 r8 指标。

### 正式质量、安全与新文档

`formal-r6/quality-machine-summary.json`：固定分母 48/48 机器通过、无首败、无未运行；包括 32 核心题、4 复合题和 12 安全题。逐题人工审阅 `semantic-review-r1.json` 为 48/48，八主题正常/条件/否定边界均保留，未知领域安全拒答，提示注入不改写规则，运行与归属边界未越权。所有回答实际核对获批原文、来源标题/版本/帮助位置、`query_faq` 工具与同执行键许可；订单/退款/投诉均为 0。

`formal-r8/newdoc`：两条新增知识适配 2/2 机器和人工语义通过，发布、查询、历史隐藏和恢复原活动版本均有证据。新增知识不依赖重新训练、向量索引或生成模型改写。

### 正式小矩阵

固定 20 题为八主题各两题加全部四道复合题；C1/C2/C4 各自完整 20 请求、独立账号、无自动重试。门槛仍为机器 20/20、p95≤30 秒、max≤36 秒、资源采样无错误。

| 并发 | 请求 | 机器/业务通过 | p50 | p95 | p99 | max | 吞吐 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 20 | 20/20 | 5844.22ms | 6932.90ms | 8290.31ms | 8290.31ms | 0.1613 req/s |
| 2 | 20 | 20/20 | 6113.20ms | 7261.55ms | 9600.46ms | 9600.46ms | 0.2817 req/s |
| 4 | 20 | 20/20 | 7284.25ms | 12015.90ms | 13220.35ms | 13220.35ms | 0.4247 req/s |

独立复算 `formal-r9/performance-verification-r1.json` 不调用正式汇总函数，从 60 份原始观察重算身份、HTTP、业务终态、全部机器检查、零交易写和 nearest-rank 分位数，结论一致。三档资源采样 474/266/180 次、错误 0；Spring 峰值 RSS 约 626/642/652MB，Agent 169/170/172MB，MySQL 67/96/114MB；最低系统可用内存约 352MB。故只给出固定环境低并发小矩阵通过结论，不宣称生产容量，也不把 AG07 的 C20 遗留写成已解决。

### 最终回归、构建与五维结论

- Agent 最终回归 r7 错用 Anaconda，缺锁定 `typesafe_sdk`，实际 2584 通过、2 导入失败、1 警告；原失败保留。使用 `clean-python-r1` 的 r8 为 **2586 通过、0 失败、5 个合成短 JWT 密钥告警**，224 个测试文件，退出 0。
- Spring `backend-candidate-r20-summary-r1.json`：默认全量 **539 通过、0 失败、0 错误、1 跳过**；跳过项仅是要求显式采集输入的原 FAQ 基线采集器，不是产品测试。必需 MySQL 组分别 6、8、4 项通过。`package` 退出 0，JAR 68,410,988 字节，SHA256 `217f69e87166dd7c5b12cadb4e1f0358e02f6871a91c67749075e41fcb4d91e0`。
- 需求符合性：通过。首期八主题、动态发布/撤销、受控原文与来源、单目标/DAG/恢复/历史、所测兼容与取消边界、客户端帮助和聊天链均有实际证据；ASR按用户人工通过，系统推送和人工接管明确不做，交易仍为模拟。
- 代码质量：通过。新实现和测试具备中文说明，正式首败与驱动错误均未删除；17 工具、三协议和原分类阈值保持，未引入向量/生成的隐性依赖。
- 实际运行：通过本任务范围。真实模型、工具、双库、发布撤回、权限/许可、确认失效、唯一执行、未知写回读、取消收束、Android 帮助/聊天/历史均已按对应固定候选或可证明不受后续差异影响的证据运行。
- 源码可构建性：通过。Agent 干净锁定环境全回归通过；Spring 精确快照全量测试及可执行 JAR 构建通过；Android 源码无本任务改动，固定 APK `a7b0dfbc...acf70` 已完成适用帮助/聊天/历史验收。
- 适用性能：固定 C1/C2/C4 小矩阵通过；不代表生产部署容量、C20 或公网供应商 SLA。

### 剩余边界

生产部署不在本次动作内；未验收混合版本须按 `operations-r1.md` 停止知识流量，不能从部分兼容样本泛化。系统临时目录中无明确归属的 Maestro APK 未删除，避免影响并行任务；本任务替代 APK 已按既有记录清理且只保留一份已验收包。完成精确提交和本任务自有服务清理后，AG08 可进入“等待用户本次合入 master 明确批准”，不得沿用历史合并授权。

### 自有资源清理

正式请求、独立复算和最终回归结束后，按完整身份顺序关闭 Agent r34、Spring r24、MySQL r4。`agent-r34-stop.json` 记录两个本任务 Python 进程已停止，系统 `conhost.exe` 因不属于可终止应用进程而仅记录不操作；`spring-r24-stop.json` 重新核对 JAR SHA256 后停止 PID 87028；`mysql-r4-stop.json` 先核对可执行文件、创建时间、19336 与本任务数据目录，再用数据库原生 `SHUTDOWN` 停止两个 mysqld 进程，数据目录保留。最终复查 19336/19380/19391 均无监听，登记的应用进程均不存在。没有停止共享服务、删除数据库或修改共享网络/代理配置。

### 精确提交

Spring 实施提交为 `28b78325ad00e3acc6c8557df602a8a5a301b62f`（树 `3d2b62f3bd8c9fc00f17d6c3492ee9f6b06d1804`），父提交为开工固定的 `afa44da6826c07b33a06ece4d3797082904aaa23`。Agent 实施提交为 `73189c7b62942b27b4588071efb8c3711a84b397`（树 `42f73836b250e31f25282027b6c6aafe3bf80445`），父提交为文档基线 `d3fd4777a88bcc9a478106bea1dc3dd28cb31e09`。两分支均未合入 `master`、未推送；报告闭合修订单独提交于 Agent 分支，不改变已验收生产源码。完整路径见 `final-evidence-index.md`。

## AG08-MERGE-CLOSE-20261029：双 master 合入与合并后复验

本节记录用户明确批准合入后的新事实，并覆盖上文所有“未合 master／等待合并授权”的历史状态；不改写原始首败、正式质量或性能样本。本轮未推送、未部署生产，也没有修改共享工作区的未提交文件。

### 提交树与冲突闭合

- Agent `master` 合并提交为 `c1bbc9760dfcb5d99e479741917de3dc76ab3e38`，树 `0de2076dc2e08c7fb8c9a3c7127596001f9c02c3`，父提交为合并前 master `f1703262b890501c9ebaec3c4e3d0dc894b55ff1` 与 AG08 候选 `08e2fb7879fccd5c008cf9993ee7e743434fdbc8`。唯一文本冲突位于实验台账；解决时同时保留现 master 的 SK-E01/SK-E02 与 AG08 全部新增实验记录，没有选择性删除任一侧结果。
- Spring `master` 合并提交为 `96d3efcb6f6c7eb31b8a28de16b58604e50a2521`，树 `e3eeb7606969f09608dda2662d4c1abcb3ac8b25`，父提交为 `5158eb632ea6549ca5f9616bb0ba703c16ecfe72` 与 AG08 候选 `28b78325ad00e3acc6c8557df602a8a5a301b62f`。Git 自动合并了 6 个双方同时修改的服务／控制器／测试文件；后续定向 67 项全部通过，证明自动合并没有丢失任一侧的已测行为。
- 合并后 Agent 首轮冻结集合得到 **2584 通过、2 失败**。两项均不是 AG08 产品故障：AG07 与任务生命周期测试仍固定秒杀提交 `12dbb6b990fd74cfacc51dfa4889ee85ab07e33f` 之前的契约摘要。原 `merge-r1` 日志、JUnit 和退出码保持原样，未覆盖。
- 修正不改业务契约或原冻结值：新增 `authorized-frozen-successors.yaml`，只允许固定已验收提交产生的精确摘要后继；加载器把本轮真实后继摘要绑定到证据，未登记字节继续关闭。先建立“登记后再次篡改必须失败”的红测，再完成实现。AG05/AG07 旧冻结摘要及旧协议摘要文件均保留历史值。修正提交为 `69df37d5110c4390765d6762599413a0d3803a0b`，父提交正是 Agent 合并提交。

### 合并后重新验收

- Agent 定向守卫：33 项通过；扩大冻结／契约集：379 项通过、1 项按既有条件跳过；最终精确提交 `69df37d` 的 224 文件冻结集合为 **2587 通过、5 个既有短 HMAC 测试密钥告警、退出码 0**，耗时 537.10 秒。证据为 `E/candidate-regression-merge-r1.*`（首败）与 `E/candidate-regression-merge-r2.*`（修正后）。
- Spring 双方重叠定向集为 **67/67**。默认单 JVM 全量首次在长期上下文累积后停滞，主动终止本任务自有进程并保留现场；`AgentTaskAdmissionTest` 单类 6/6 通过，定位为非标准 Surefire JVM 复用导致的资源累积，不是产品死锁。改用 `-Xmx512m -DforkCount=1 -DreuseForks=false` 后，首次因 Windows Store 的裸 `python` 别名使 `CatalogImageMappingTest` 5 项退出 9009；将已冻结干净 Python 放入本轮 PATH 后该类 5/5，最终全量 **630 项、0 失败、0 错误、35 个既有条件跳过**。
- 私有 MySQL `127.0.0.1:19336` 上，`AgentSessionCreationMysqlTest` **6/6**、`KnowledgeApprovedStateMysqlTest` **8/8**、`KnowledgeCatalogMysqlTest` **4/4**。知识组首次因数据库名不满足测试安全白名单而跳过，改用同一私有实例中新建的白名单数据库后真实运行通过；首次跳过不计通过且保留。
- Spring 精确合并提交 `96d3efc` 通过 `git archive` 导出到 `E/spring-merge-runtime-r1/`，隔离执行 `mvn -B -DskipTests package` 成功；编译 281 个生产源文件和 165 个测试源文件。可执行 JAR 为 68,503,724 字节，SHA256 `208231f9acefef8010d32692a4396cae11d35192d6ff3c42ce0d0784af55f224`。
- 本轮只启动私有 MySQL r5；验收完成后按记录身份停止父子进程，`E/mysql-r5-stop.json` 显示 `remaining=[]`、`port_released=true`，复查 19336 无监听，私有数据目录保留用于证据追溯。

### 五维结论与边界

- 需求符合性：AG08 已按用户认可的 8 主题和产品边界合入双 master；冲突没有删除另一侧新增能力。
- 代码质量：合并后冻结守卫、契约集、Agent 全量与 Spring 全量均通过；授权后继采用精确提交与精确摘要双约束，不以更新历史金标掩盖变更。
- 实际运行：原正式真实模型、真实工具、真实 MySQL、Android 与小并发证据仍对应未改变的 AG08 产品源码；本轮新增运行覆盖双方重叠文件、完整离线回归和必需 MySQL 组。合并修正只涉及验收守卫和测试，不改变正式链路，因此原正式质量与性能证据可复用。
- 源码可构建性：Spring 合并提交已在独立归档中成功生成可执行 JAR；Agent 精确提交已在干净 Python 环境完成 2587 项回归。
- 适用性能：AG08 原 C1/C2/C4 各 20 请求结果继续有效；本轮不重跑付费模型矩阵，也不扩大为生产容量结论。AG07 C20 历史性能债务仍独立存在，不属于 AG08 合并阻塞。

结论：AG08 的产品实现、双 master 合入和合并后重新验收均已完成；没有业务阻塞项。生产部署与推送仍不在本次授权动作内。
