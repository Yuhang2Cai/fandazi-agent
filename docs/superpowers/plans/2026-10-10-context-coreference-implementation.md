# 饭搭子上下文管理与指代消除重构计划

> 执行方式：使用 `executing-plans`，由同一主 Agent 顺序完成开发、自测、按步骤验收、修复和精确提交。项目用户规范优先于技能默认的多 Agent 流程。

**目标：** 让同一会话中的对象、限制、纠正和未完成事项可追溯地进入后续模型调用，使短指代、列表序数及远期回指能够正确绑定或明确澄清。

**架构：** 在现有 RunEngine 旁新增会话上下文模块，分别管理事件事实、派生工作状态、模型视图和指代结果。Spring 提供可信身份、输入来源和展示引用，Agent 生成有预算的上下文；业务资源和操作资格仍由 Spring 核验。

**技术栈：** 现有 Python/FastAPI、Pydantic、SQLAlchemy/MySQL、版本化 YAML 契约、Spring Boot/Java、Android/Kotlin、pytest/JUnit/Maestro；首期不增加向量数据库。

**规格：** [上下文与指代方案](../specs/2026-10-10-context-coreference-design.md)。日期：2026-10-10。状态：已获完整执行授权，CC-00 至 CC-07 已按步骤验收；CC-08新r6质量修复及CC-09至CC-11均已按步骤验收并精确提交；双仓已获本次明确授权合入master且合并后回归通过；本文件中的命令是计划命令，预期不是实测结果。

2026-10-10 补充：规格 6.4 至 6.6 已按 `context-intent13-r1` 定义十三类各自的对象、限制、纠正、未完成事项、澄清与工具规则。下列任务引用同一规则源，并增加逐类事实、澄清、工具门控与验收步骤；不新增意图标签或业务工具。

## 实时执行进度

最后更新：2026-10-12 01:01（北京时间）。CC-00至CC-11已完成，用户本次明确回复“合入”后，双仓已本地合并并完成合并后隔离回归。Agent `3376fdd`、Phone `9fe8c5b`；生产四开关仍关闭，未部署。项目共享副本同步本进度；后文带时间的失败和等待合并记录保留为历史。

| 任务 | 当前状态 | 已有证据与剩余事项 |
|---|---|---|
| CC-00 至 CC-03 | 已按步骤验收、已提交 | Agent `644258a`、`e2b5e45`、`767d9e2`、`01d0c16`；手机仓契约提交 `a4a40b9`；详见[验收报告](../../verification/context-coreference/2026-10-10-step-acceptance.md)。 |
| CC-04 | 已按步骤验收、已提交 | Agent `774b88c`、手机仓 `cf772fb`；真实展示引用往返及 Maestro 通过；此处移动端证据证明展示引用，不替代最终语义链路。 |
| CC-05 至 CC-07 | 已按步骤验收、已提交 | Agent `f8e16de`、`2e02be7`、`b698bd3`；预算、异步摘要、确定性指代及澄清恢复分别完成定向与隔离验收。 |
| CC-08 | r6合成质量通过，增量已提交 `ea4ab99` | 历史实现`25a3a89`及失败证据保留。v4首次留出准确52/52、覆盖43/45、澄清33/33、unsafe=0；隔离r4定向93通过0跳过。最新r6首次留出54/54、45/45、33/33，54请求全部成功，隔离350通过；见2026-10-11-cc08-r6-acceptance.md。v5传输失败保留，默认绑定关闭。 |
| CC-09 | 已按步骤验收、已提交 `00c2423` | 冻结 `.runtime/cc09-r1`：897 passed/20 skipped，97.97 秒；源码编译退出 0，34 文件摘要一致，双仓契约实际核对。精确 Git 归档另有 83 项定向通过、编译退出 0；20 项真实服务场景未运行，留待 CC-10；详见[CC-09 单独验收报告](../../verification/context-coreference/2026-10-11-cc09-acceptance.md)。 |
| CC-10、CC-11 | CC-10/CC-11已按步骤验收、已精确提交 | R7控制性能通过；r23真实事务2通过；r23隔离1119通过42跳过/编译0，手机230及Android392/lint/双APK构建通过。R3 Full34/39失败保留，组合工具修复后R4首次117例完成/退出0、Full39/39、recent39/39，三方案全部HTTP无错误；最新UI八屏/四工具/六轮及业务零增量通过；已清理7包，最终1120通过42跳过/编译0；Agent `ea4ab99`、Phone `25feaa2`；现已本地合入master并复验，详见2026-10-12合入报告。 |

CC-09 执行检查点（前置已提交树 `25a3a89`，冻结验收已结束，已精确提交 `00c242350127cf7d984931c35aefb098ea0d1506`）：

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


### CC-10 当前执行检查点

- 前置：Agent `00c242350127cf7d984931c35aefb098ea0d1506`、手机/Spring `cf772fba9f5d597c41f098d330a7ee922f4d42bc`。原未提交内容仅本任务提交后进度回写；手机仓未跟踪ASR模型资源保持原状，不纳入本任务提交。
- 范围：真实上下文链路与工具/业务证据、三档性能与模型对照、CC-08质量根因修复及新未见留出、Spring证据测试、移动端Maestro、实验/验收文档。保留旧240金标和全部历史结果；不调整冻结验收门槛。
- 真实环境：本任务MySQL `127.0.0.1:13316`；Spring `8083` 使用独立合成库 `fandazi_context_cc10`，Agent `8093` 使用 `dianping_intent`，真实入口 `service.app:create_app`。四开关默认关闭，已通过发布门槛的绑定仅在本任务合成scope白名单显式开启；未改共享8080/8091服务。
- 首次真实启动：Spring成功；Agent因全局Protobuf运行时5.29.6与生成代码6.33.5不兼容失败。仅在任务依赖目录安装6.33.5后重新启动成功；首次/复验日志 `cc10-agent-stderr.log`、`cc10-agent-r2-stderr.log`。这是环境前置修复，不算业务场景通过。
- CC-08校准诊断R7：40场景、15次真实模型调用，准确8/8、明确覆盖2/4、必要澄清6/6、unsafe=0；prompt/completion 21418/1389，仍不达覆盖门槛。12次结构拒绝的原始合成响应保留；发现旧数据部分预期缺对应类型的焦点/列表证据，旧集只作诊断，不能通过猜对象修复。新证据完整留出将在调用模型前另行冻结。
- 真实十三类首轮：12通过、1失败，13项意图均识别正确；套餐查询未执行必需的list_deal_packages，进入NEEDS_INPUT。全部场景订单/退款/投诉增量为0，未发生四类写工具调用。保留首次环境错误与实际失败；已定位套餐解析输出非法候选字段/下标并补充schema及提示词约束，等待新候选复验，不能提前计通过。
- CC-08修复：确定性远期回指不再错误沿用当前焦点；候选只合并同对象真实展示/焦点来源；严格核对排除方向；FAQ不再因标签被评测器跳过。旧数据不改。新v2因离线发现跨切分重复，在任何在线调用前废弃；v3于北京时间10:30冻结40校准/120留出，来源和切分契约检查通过。
- v3校准真实27次模型请求，准确32/32、覆盖23/27、必要澄清9/9、unsafe=0，达到冻结门槛；prompt/completion 32861/3926。10:37冻结策略r3后启动首次未见留出，结果待核对，模型自动绑定仍关闭。Spring新增动作版本/执行键摘要审计的回归测试红→绿，10通过；新Spring源码尚未构建部署。
- 最新复验：v3首次留出准确43/43、覆盖35/45=77.78%、歧义33/33、unsafe=0，覆盖仍失败，保留原始结果不改门槛。已改出现序号协议由程序定位Unicode区间，71项定向测试通过；修复后原校准36/36、27/27、9/9、unsafe=0。v4新名称/原句40校准120留出在10:47冻结，在线留出尚未运行，明确保留模板相关性的限制。
- Spring隔离源码r2构建成功，10测试通过；只重启本任务双服务。Agent候选r2真实十三类复验13通过，148.25秒，原套餐缺工具已修复；每次发送均与Spring唯一执行、actionVersion及SHA256执行键摘要匹配。全组业务增量0。解释/执行真实数据库补跑35通过，无跳过。
- 最新质量实测：v4校准准确35/35、覆盖26/27、澄清9/9、unsafe=0；10:49:55冻结策略r4后首次未见留出准确52/52、覆盖43/45=95.56%、澄清33/33、unsafe=0，54次真实请求全部200，prompt/completion 70201/5771。仅证明合成集点估计达标，模板相关且置信区间下界未证明生产98%；不能当生产质量结论。
- 新发布门槛、显式合成白名单、模型接线与真实数据库回归50通过；首次隔离候选r3的118项中116通过、2失败，Agent拒绝启动。已定位归档将budget.py由LF变为CRLF，原始策略内容无变化，正在固定字节规则并重新冻结，未跳过摘要校验。新增绑定仍默认关闭，受控验收只能访问本任务合成scope及本地dianping_intent。
- 最新隔离复验：r4树SHA6a80c9465ffd90c3f3eb84457b84c0601c6083b4565ddb0aaccab059eac3e730，定向93通过0跳过27.16秒退出0，发布校验及真实启动通过；CC-08质量修复报告已先行写入，现解除合成质量阻塞。四开关默认关闭，8093合成候选显式开启绑定且逐scope白名单。真实十三类r4首轮7通过1失败（优惠券模型连接异常、无工具/业务增量），已仅在任务进程移除代理并复验，不把失败改为通过。B2双仓master隔离后端构建成功，8084/8094与近期8085/8095独占对照服务已启动。
- 2026-10-11 14:28：直连r4十三类13通过，多轮第二项/报价/取消实际业务增量0，末尾取消DTO断言错误已按既有契约补齐待复验。三档性能r1仅完成7组700采样9错误，提前SSE断连暴露通知清理/ASYNC异常，完整串行P95退化，已停止驱动并保留部分结果，不算通过。Spring修复18测试通过；Agent终态原子追加修复46测试通过。新Agent r5/Spring r3已冻结，隔离验收中，尚未部署重测。
- 2026-10-11 14:39：终态发送前原子闭合、摘要入队及澄清最终版本冻结已修复；首次组合74通过2失败来自在线摘要worker抢领测试任务，停止本任务worker后76通过0跳过。r5隔离111通过，Spring r3隔离18通过且package成功；Agent r6树23af8007e53d1ee6af4252a71a0c4b62bcea4858ecfe6bd7023830c09e96c062隔离复验中。新APK隔离构建成功（Android树ed22919c371000c8bddf31a7b6e75eebff452c9949a3d4a1977d9cf0964cc219），尚未安装/Maestro，不计移动端验收通过。
- 2026-10-11 14:49：r6隔离315通过0跳过69.97秒，compileall退出0；已部署完整/近期r6及Spring r3，统一Hikari4、JVM128m/512m。多轮第二项报价取消和双列表无引用澄清两项真实通过；远期场景第二轮新明确UUID被历史候选模型降为追问，尚未到达回指，不计通过。性能r2串行三批已完成900采样0错误，完整P95为212.22/200.51/197.59ms，B2为151.22/137.10/135.77ms，三批均退化超过10%，性能阻塞成立；5/20并发仍在测。
- 2026-10-11 14:56：性能r2保留18组1800采样、180预热、已完成组0错误；并发20前置连接池耗尽已停止，非完整通过。明确UUID/取消事务修复的49项组合通过0跳过42.37秒。首次取消红测夹具缺intentSchemaVersion导致409，不计建立成功；补齐固定前置后在未修改的r6隔离源码重跑，指定断言实际3次COMMIT而非1次失败；修复后同事务成功和故障回滚均通过。持久性仍flush=1/sync_binlog=1，摘要队列13已成功，无待运行任务。下一轮统一三部署Hikari32/minIdle4和本任务MySQL160连接，不调整采样/质量门槛。
- 2026-10-11 15:20：r7隔离320通过0跳过82.85秒，完整/近期部署统一Hikari32/minIdle4、MySQL160且持久性不变。真实远期回指仍被候选模型的非法来源拒绝，安全无误绑，但场景尚未通过；已增加最早详情调用与结果成对核验，红3失败3通过→定向51通过。此修复改变策略摘要，v4只证明旧r7质量；新v5在15:14:44冻结40校准/120留出，校准真实运行中，尚未运行留出。移动端r3真实列表工具唯一执行1次、业务增量0，Maestro因列表标题在屏幕外超时退出1；正在修复可见性等待，不能计通过。
- 2026-10-11 15:38：移动端r4 Maestro全部通过，3m34s，4次工具发送均有唯一Spring执行及动作摘要，闭合6轮，业务订单/退款/投诉均0；列表顺序3/1/2/4、第二项为套餐1、冷重启恢复、键盘发送、越界澄清和报价取消截图实际核对。v5校准36/36、27/27、9/9；15:21:39冻结策略r5后首次留出54/54、45/45、33/33、unsafe0，但1次RemoteProtocolError使53/54请求成功、预算观测不完整，不能发布，保留原始不完整结果。新增数量纠正和复合购买真实测试2失败181.23s、业务0；前者裸数字限制证据缺单位，提示补齐且20定向通过，后者DAGPlannerError正在诊断。
- 2026-10-11 15:50：v6于15:41:05调用前冻结40校准/120留出；校准35/35、26/27、9/9，27请求全成功，prompt/completion 35806/3765；15:44:26策略r6冻结后首次留出54/54、45/45、33/33、unsafe0，54请求全200，prompt/completion 75362/5956，预算观测有效。发布清单r6严格校验通过；冻结候选r8树0b06851950f0198847f80ac5b4d02a8c032eba2595fd7f4f4fa847ae6b0cf755，隔离测试进行中。规划真实诊断输出把工具名作为intent，补充标签/阶段/工具边界后27定向通过；不是放宽结构校验。APK已实际删除9个确认重复包1217230636字节；未知系统Temp用途未确认保留，报告cc10-apk-cleanup-r1.json；本任务5580已关闭。
- 2026-10-11 16:15：r8隔离350通过0跳过64.60秒，编译与真实启动通过。性能r3仅完成25组2500采样/250预热，已完成组0错误、2500首内容均实测；最后两组未完成，不能计通过。完整串行P95为138.75/141.95/160.75ms，B2为121.00/132.56/132.49ms，第一及第三批超过10%门槛，仍有性能阻塞。15:58:32 MySQL日志记录Windows OS1450、InnoDB fsync断言；当时可用物理内存约251MB。只停止本任务六个服务后恢复约1.35GB，16:03正常重启原数据库、原数据可读，未初始化/清库/降低持久性。来源历史与关联单事务红测命中缺少边界，绿测新测试1项、来源7项、运行身份3项通过；追加位置轻量读取红测命中缺少接口，修复组合复验中。真实数量纠正、复合双确认和最终UI仍待新版本复验。
- 2026-10-11 16:29：Agent r9隔离352通过0跳过74.10秒；Spring r4首次隔离漏拷既有contracts导致22环境错误，保留失败，r5补齐相同版本协议后31通过0跳过且package退出0，树5195093c188cda962da5f2408ca9e5f0ddb6a0298f8d6a741d483a077e0a4df5。r9真实复验3失败143.78秒：初次购买把未核验ID当限制、确认下单漏列控制词、工具结果链接旧审计标识使最早详情无法配对；业务增量均0。已按指定红测分别修复：首次明确ID仍未生效、只继续后端核验；补真实网关控制文案但仍依赖有效确认；真实调用事件引用取代虚构来源。新组合复验中，未计真实通过。
- 2026-10-11 16:42：r10隔离69通过；真实复验1通过2失败137.67秒，最早门店远期回指已通过。数量纠正失败因初始合法quantity槽位未进入限制事实、模型误用runId作为supersedes；补齐明确数量原句与事实ID，红测0条事实命中→46组合通过。复合双确认在Agent真实重启后已实际支付成功，但终态建单/支付各返回同一券造成重复卡片，Spring展示登记返回400，业务事实PAID，不能计完整链路通过。DAG汇总现按依赖顺序去重同对象保留新事实，并补优惠券公开结果；红测重复资源命中→35定向通过。候选r12树b4477ea05fc0159f54bd9d694f57653079ad3790099d9f778555529470077387，隔离53通过0跳过26.36秒；r11中间候选70通过，未部署。新真实复验待运行。
- 2026-10-11 16:54：r12真实复验2失败80.01秒：数量纠正仍被结构校验拒绝，复合规划两次校验后安全拒绝，均无新增业务写入。未保留规划拒绝码，不能推断具体原因。补充仅在购买确认、唯一一致旧数量事实下识别整句“数量改为N份”的确定性纠正，保留对象并重新报价；11项反例防止人数、超范围、新目标或无旧事实误处理。规划保留原两次上限，仅记录稳定拒绝码。候选r13树8c1d0e83befcda69f2638b05d6be76fb284111ff762c11094e9ea3a6b25e4d53，隔离374通过0跳过76.86秒，compileall退出0；已部署真实双确认复验，尚未计通过。
- 2026-10-11 17:00：r13实际复合双确认通过，真实Agent重启后第二次确认才支付，终态仅一张有效券并返回优惠券结果，订单增量1且PAID。数量首轮失败在验收器：同task版本1/2按前缀关联误计2条；不是接口或业务失败。改为run/trace/task审计唯一版本+精确执行键SHA256，指定红测缺接口命中，5反例/正例通过。数量单项复验1通过22.01秒，报价1→2、动作版本递增、取消后订单/退款/投诉增量0。验收器变更不影响r13生产源码；真实传输故障运行中。
- 2026-10-11 17:05：r13真实故障两项通过51.95秒：只读转发前503无Spring执行及业务写入；真实建单提交后响应截断，Agent保留uncertain/inFlightWrite，重复确认仅原订单1个、无额外建单和支付。故障代理8073仅限定本例合成scope，之后停本任务双服务；性能R4开始采用三方案统一每组冷启动+10预热，其他样本数、并发及阈值不变，不能与R3常驻六进程绝对耗时直接等同。
- 2026-10-11 17:27：R4完整27组2700采样270预热，0错误且2700首内容实际观测。完整/B2 P95退化：并发1为7.95%/16.96%/-0.16%，未触发2/3阻塞；并发5为4.12%/44.90%/57.32%，并发20为35.91%/20.82%/29.65%，仍性能阻塞，不能因脚本退出0勾选通过。独占真实SQL/COMMIT诊断运行中。新在线39条每类3条在17:12:52调用前冻结，SHA ae786331e69a14c70cd5f3a9a6522e10a2e5c18aee45673e3fca667aa9db84be；同真实前缀、固定并发3、逐批交替三方案，尚未调用。HTTP用量计量及验收关联器14项通过，首轮系统Temp权限错误保留，改任务basetemp后通过。
- 2026-10-11 17:31：真实摘要进程中断恢复1通过95.79秒：公开四轮输入后worker持久领取，暂停模型边界再终止实际Agent；边界仍0、原事件保留，真实60秒租约到期后新Agent以第二次尝试调用原Qwen并提交第一轮，哈希/引用一致、业务增量0。取消诊断20轮/方案：B2 HTTP均121.94ms/Engine13.22ms/总提交220；完整154.08ms/25.14ms/总提交243，Agent均20提交，完整额外SQL可见。仅诊断，不当最终性能。展示+确认+终态短事务新红测运行中，尚未改生产实现。
- 2026-10-11 17:42：出口单事务指定红测3失败命中缺边界；实现后首次组合22项21通过1测试错误（旧监听器恢复不可变列表），修正两测试恢复可变集合后34项组合全通过。Agent空索引红测命中无效DELETE，70项真实MySQL组合通过。冻结Agent r14树45a214813c1ea4246e50879f16023b181a0e2a61b24166773559d6e99ff6a8f1，隔离390通过0跳过83.61秒且编译退出0；Spring r6树c80590a52eafb6791f32b884e4130ccde5b87181815aa196b7542921cd3ee1db，隔离34通过0跳过并package退出0。新诊断R2运行中，性能R5和在线对照尚未运行。
- 2026-10-11 17:48：r14/Spring r6实际CAS竞争1通过15.32秒，第二进程登记同一真实取消原句使3→4，前台实际返回stale_version后重读并提交4→5，原句/闭合各1、私有cancelled、工具执行0和业务增量0。诊断R2每20次B2总提交220/完整223，Agent同20次，完整DELETE从40降0；HTTP均104.46/125.72ms，仅诊断仍不能判性能达标。正常无装饰服务R5全三档2700采样开始，在线39条仍未调用，最终UI尚待复验。
- 2026-10-11 17:56：R5串行三批三方案900样本及90预热完成，零错误/900条首有效内容实测；完整/B2的P95为141.96/156.50、178.16/136.33、129.81/138.27ms，仅一批退化超10%，串行未触发原阻塞标准。并发5/20继续测量；39条新在线留出保持冻结未调用。代码自审发现在线验收器还应单独检查工具实际对象参数，已补回归断言，待性能结束后执行红绿验证再冻结驱动，不修改留出答案。
- 2026-10-11 18:07：R5全27组2700采样/270预热完成，0错误/2700首内容实测；串行1批、并发5两批、并发20三批退化超10%，性能仍阻塞。已启动连接/SQL/提交分开计时的真实并发诊断。在线验收器错工具对象红测命中，15项绿测通过；39条留出仍未调用。
- 2026-10-11 18:20：并发连接归因两轮各200样本通过测量，池32使两方案绝对耗时下降，但完整相对B2仍慢50.53%，不判性能通过。r15修复鉴权快照复用、已知scope空写、主循环事件构造和多余连接借用；指定红测命中，35/77项组合绿测通过。r15树cec7bcf513496027a6e5331c65404bcf278eead5c3c27cdc6ed5f571c1c5ed1e已固定，隔离完整上下文回归/编译运行中；Spring继续同r6。CAS与性能需对新源重新实测，39条在线留出未调用。
- 2026-10-11 18:24：r15隔离397通过0跳过83.35秒，compileall退出0；同源真实CAS R2通过15.13秒，持有位置读取事务时第二进程仍使3→4，原CAS真实冲突后新事务接受4→5，原句/闭合各1、工具0、业务0。原默认连接池的r15并发归因R3测量中，正式性能/在线对照/UI仍待验收。
- 2026-10-11 18:29：r15原池并发诊断R3完成，B2/完整P95 1028.91/739.64ms，200采样0错误、业务0增量；单轮诊断不能判通过。正式R6按原三档三批2700样本条件运行中，R5阻塞保留。39条在线留出和最新UI仍未运行。
- 2026-10-11 19:12：正式R6全2700采样/270预热完成，0错误/2700首内容实测；并发5/20不触发阻塞，串行两批+11.26%/+14.87%仍阻塞。r15真实普通/事务/传输故障/摘要恢复复验运行中；39条在线对照和最新UI未运行。
- 2026-10-11 19:24：r15最新真实业务18通过384.25秒，传输故障2通过61.08秒，摘要中断恢复1通过98.70秒；加此前真实CAS R2，功能链路复验暂无新阻塞。R6串行性能仍阻塞，正在做真实串行SQL/连接/提交诊断；验收器缺失purpose未观测修复16绿测，39条在线仍未调用，最新UI/综合回归待验收。
- 2026-10-11 19:29：r15串行诊断确认20次取消Agent SELECT 100/B2 40；r16同事务合并事件/摘要读取且保留来源哈希重算，2项指定红测命中，50项组合绿测57.22秒。r16精确树c25218f583ddb61670591b476f182252bc3fce43a5d6bb2774f409f7ca5c6851已固定，完整隔离回归/编译运行中；R6串行阻塞保留，r16真实及性能需复验，39条在线和最新UI尚未运行。
- 2026-10-11 19:32：r16隔离400通过0跳过111.16秒，compileall退出0；Spring r6未变。新源实际串行诊断R4运行中，R6串行阻塞保留；受影响真实链路/在线对照/最新UI/综合回归待验收。
- 2026-10-11 19:57：r16 Agent400项/编译通过；真实Spring统计确认20次取消JDBC 560/B2 320，首次统计缺失及预检条件失败保留。来源事务重复会话读取/提前刷新/新UUID存在性查询2项JPA红测命中，修复后36组合通过。Spring r7树a2534f79149532aa4074f322a92ceefd16d1d6ab07752b9c4deb023964657622已固定，隔离测试/package运行中；正式串行性能仍阻塞，真实/在线/UI/综合回归待验收。
- 2026-10-11 20:05：Spring r7精确隔离36项通过、零失败/错误/跳过，package退出0；Agent r16/Spring r7真实双进程CAS R3通过16.19秒，旧版本冲突后新事务接受4→5，原句/闭合各一份，工具及业务增量0。原条件正式R7性能复测运行中，R6串行阻塞尚未解除；39条在线、受影响真实链路、最新版UI及综合回归待验收。
- 2026-10-11 20:51：R7正式性能27组2700采样/270预热完成，0错误、2700首内容有效观测、业务增量0；并发1/5/20各仅1批P95退化超过10%，均未触发原两批阻塞条件。保留并发5首批+92.18%的波动，不宣称全面提速；39条首次在线对照现已启动，最新真实业务/UI及CC-11仍待验收。
- 2026-10-11 21:03：首次在线对照进行中；完整方案首两批至少3例过度澄清，上海候选原文上海/value=demo被严格拒绝，另两例待诊断。评测business错误包含查询工具次数，结束后红测修正并保留原始结果。真实三业务表暂无增量；CC-10仍不能判通过，R7控制性能结论保持。
- 2026-10-11 21:15：R1全部117场景完成，修正工具计数后近期39/39、完整36/39，真实三业务表无增量；3例失败保留，CC-10仍阻塞。协议/原因码修复71项绿测30.30秒；新39条R2已先冻结但未调用，r17隔离/真实/UI及CC-11待验收。
- 2026-10-11 21:22：r17隔离415通过128.66秒、编译退出0；发现active城市/品类未进筛选及固定门店绕过限制，8红测准确触发，修复后57组合通过42.72秒。R2仍未调用，将固定r18重新隔离；CC-10/CC-11仍未完成。
- 2026-10-11 21:27：r18精确树2ba6edba…隔离423通过109.42秒、compileall退出0；Spring固定r7。新39条R2三方案首次对照运行中，尚未判通过；真实业务/UI与CC-11仍待验收，未合入master。
- 2026-10-11 21:32：Git字节预检发现8/9冻结证据会因换行转换失签，仅改属性保留原字节后真实blob 9/9一致；未改开发索引/数据。R2在线进行中；发现验收器限制字段投影缺口，2红测已复现，原报告限制为空不作有效观测，结束后修正复核。
- 2026-10-11 21:42：R2前87/117已测，完整前26例23通过仍阻塞；进度查询缺口与目的冲突、逐目标规划权限提示缺失已复现3红测，修复后45组合通过。r18测量树未改，最新开发树待冻结复验；限制投影2红测待测量结束修复，CC-10/CC-11未完成。
- 2026-10-11 21:54：R2全部117场景结束退出1，完整23/39，保留功能失败及后段模型400/403；21:50用户充值后重模型200/决策SDK成功。r19全量1030通过43跳过/编译0；r20仅规划阶段提示变更，隔离17通过/编译0。最新真实业务、事务、故障、摘要复验进行中；新39条R3与驱动先冻结未调用，UI/最终提交待验收。
- 2026-10-11 22:02：r20实际正常/事务17通过1失败382.06秒；订单只读查询因capability_gap被错误澄清，原失败保留。纠正只读目的/能力标记混用及补齐真实能力目录，6个指定红测，88组合绿测。r21改用独立Git索引精确归档树055539e…，签名7项/R3字节一致，开发索引和master未改；全量回归运行中，后续真实/R3/UI待验收。
- 2026-10-11 22:08：r21精确Git归档全量1036通过43跳过177.28秒、编译0；显式两仓精确归档契约34通过。最新十三类正常实际查询已通过，多轮/事务/故障/摘要继续复验。手机同Git树长路径首次解包失败保留，短路径成功，仅补3项既有固定SHA构建依赖；后端全量/Android构建、R3在线和最终UI待验收。
- 2026-10-11 22:22：r21/Spring7真实正常多轮/事务18通过399.10秒，传输故障2通过，摘要中断恢复1通过100.51秒，3阶段全部退出0。逐类6规则组件冻结验收78通过3.32秒，单列证据不冒充真实服务；R3三方案39条首次对照已启动，源码/驱动/金标摘要一致。UI及最终构建/提交待验收。
- 22:22历史检查点，CC-10.1—CC-10.6当时未整体结案：R7控制性能已通过，最新真实异常/逐类对照和最新版UI证据尚待补齐。先记录验收报告，满足条件后才勾选。

- 2026-10-11 23:58：r23精确Git归档1119通过42跳过/编译0，手机r2 Maven230及Android392单测、lint零错误/710警告、双APK构建通过；真实事务2通过63.38秒。R3 Full34/39原失败保留，组合工具修复后R4首次117例完成/退出0、Full39/39、recent39/39，三方案全部HTTP无错误；最新UI八屏/四工具/六轮及业务零增量通过；已清理7包966765683字节；最终1120通过42跳过/编译0，源提交Agent ea4ab99 / Phone 25feaa2；CC-10/CC-11结案，待本次合入授权。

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
- [x] CC-08.3：先仅记录影子结果；用 40 个校准场景确定自动绑定策略，冻结 resolver/prompt/config 版本后才运行 120 个留出场景。自报 confidence 只作信号，不作为概率保证。
- [x] CC-08.4：分别报告候选召回、自动绑定准确率与覆盖率、必要澄清召回、无谓澄清、调用和 token 成本；未达标保持模型绑定影子模式，不能靠拒绝全部问题达标。

**通过条件：** 安全必需集通过；自动绑定准确率 ≥98%、明确可解析集覆盖率 ≥80%、歧义集必要澄清召回率 ≥95%，报告实际分母和区间。阈值仅从校准集选择，不使用留出结果反调策略。

**验收命令：** `python -m pytest tests/test_coreference_model.py -q`；评测入口本任务实现参数 `--split calibration|heldout --mode shadow|active --output <路径>`，真实模型运行须显式选择并记录版本。离线替身和在线模型结果分别记录。

**证据：** 校准过程、冻结摘要、逐例影子结果及失败样例，实验追加到统一实验文档。

CC-08 当前实测状态（2026-10-11）：最新策略对应 v6 新校准与首次留出均达到原冻结门槛，真实模型 HTTP 分别 27/27、54/54 成功；准确率、覆盖、必要澄清和不安全绑定的独立分母见[最新按步骤验收报告](../../verification/context-coreference/2026-10-11-cc08-r6-acceptance.md)。v3 覆盖失败、v5 网络失败和早期归档换行故障均保留。合成质量阻塞解除；默认模型绑定关闭，显式合成验收只在 scope 白名单及严格发布校验通过后开启。此结论不代替十三类真实组合链路、性能与 CC-11 最终提交验收。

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

- [x] CC-10.1：冻结候选版本后对照 B2 基线、仅近期窗口和完整方案，使用相同合成会话前缀与同版模型；留出集不能回写预期。
- [x] CC-10.2：检查正确工具和真实调用。逐场景预置允许/必需/禁止工具、对象参数、授权及预期状态；串联 Agent 发送、Spring 接收/执行和业务结果。复用 user/session/run/trace/task/actionVersion 及幂等键形成关联，不改现有业务幂等语义；请求重试次数另记，不能把重复 HTTP 接收计成重复业务执行。
- [x] CC-10.3：通过实际服务完成“推荐 → 第二个 → 修改限制 → 多列表澄清 → 远期回指 → 报价 → 取消”等场景；复合任务分别验证目标绑定、两次确认及恢复。验证工具异常、响应丢失、摘要中断和数据库冲突，核对订单/退款/投诉实际增量。
- [x] CC-10.4：固定服务、设备、数据、缓存及并发 1/5/20，无新增模型调用路径每档预热 10、采样 100、重复 3 批；在线模型使用同一留出集交替对照。统计首条有效内容/完整耗时 P50/P95、token、调用量与错误率。
- [x] CC-10.5：使用冻结源码对应的新 APK 跑 Maestro，对照已确认 Figma 检查澄清、候选顺序、历史恢复和键盘场景。设备和服务在验收窗口由本任务独占，不改变其他任务环境。
- [x] CC-10.6：逐类输出六项规则的覆盖和通过证据，核对每类至少六个合成场景、至少三个留出场景；分别报告真实模型意图、purpose、指代、澄清、工具与业务结果。无工具类、准备类、四种写动作和能力缺口都要有禁止副作用证据；保留 B2 已知误判，未支持结果记未完成/不支持，不从端到端分母中悄悄删除。

**通过条件：** 质量满足 CC-08 门槛，确定性和授权必需集全部通过；跨用户泄漏、候选外 ID、跳过确认、错误目标写入均为零。工具调用记录只有发送证据时不能判执行成功；写入结果不明时必须保留 uncertain 状态且不得自动重发。无需新增模型的路径若三批中至少两批 P95 退化 >10%，归因修复后复验；模型路径单列新增成本与收益。

**验收命令：** `python -m pytest tests/test_context_e2e_live.py -q`，按该文件显式配置隔离在线环境；评测入口 `python tests/run_context_coreference_evaluation.py --split heldout --mode active --output tests/results/context-coreference-heldout.json`；Spring `mvn -Dtest=AgentContextEvidenceTest test`；Android `maestro test android-app/maestro/context-coreference.yaml`。在线前置不足即记受阻，不将 skip 计通过。

**证据：** 逐例预期与实际、服务端调用与执行关联、业务状态前后、原始失败和修复复验、截图及性能固定条件。真实业务状态核查与模型回答评分分开。

### CC-11 隔离构建、精确提交与交付

**文件：** 更新本计划、对应规格、`docs/TODO.md`、统一实验记录和单独的验收报告；必要更新双仓部署文档与配置说明。

- [x] CC-11.1：冻结两仓精确拟提交树，在不修改开发工作区的隔离快照验证可构建；记录缺依赖的首次失败，只补最小依赖并重新冻结复验。
- [x] CC-11.2：Agent 运行 `python -m pytest tests -q --disable-warnings --tb=short` 与 `python -m compileall -q conversation intent dag service evaluation`；Spring 运行 `mvn test`、`mvn -DskipTests package`；Android 运行 `./gradlew.bat :app:testDebugUnitTest :app:lintDebug :app:assembleDebug :app:assembleDebugAndroidTest`。工具使用 CC-00 记录的实际解释器/JDK/Maven，不假设 PATH 配置。
- [x] CC-11.3：安装最新验收 APK，复验受影响链路；按 AGENTS 清理已替代与临时 APK，记录保留包 SHA、删除数量/大小、磁盘前后值和未清理原因。未构建或未通过时保留最近可用包。
- [x] CC-11.4：分别报告需求符合性、代码质量、实际运行、源码可构建性和适用性能；列明模型绑定是否仍影子、生产留存及部署开关、未运行环境和 B2 原有误差。
- [x] CC-11.5：精确提交已验收增量，记录双仓提交号和依赖顺序；退出冻结后回写计划。无阻塞问题时再询问本次是否合入 master，收到明确同意才合并；合入后部署另按实际授权处理。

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


CC-11最终闭合：产品源提交Agent `ea4ab99e8de6a5b437518b63e528b076ae2bcd20`、Phone `25feaa2f54d1e0958b27e9312abfc07d2d78292e`；仅文档回写追加提交不改变已验收产品。最终结果及全部原失败/复验见[CC-11验收报告](../../verification/context-coreference/2026-10-11-cc11-acceptance.md)。所有必需步骤均已实际执行，未运行项目和生产启用边界保留；master未改变。


## 双仓合入完成（2026-10-12 01:01）

用户本次明确回复“合入”。Agent合并`3376fdd65d3cc8b97a07bbef926888d7f3202a07`、Phone合并`9fe8c5be5e238c8de1f72710a5b175daed1c25c1`，均与获批来源树一致。合并后精确归档Agent1120通过/42显式跳过及编译0，Spring230全通过/package0；Android输入一致复用392/lint/最新八屏UI。MI-00至MI-03证据及保留事项见[合入验收报告](../../verification/context-coreference/2026-10-12-master-integration.md)。本节只回写进度，原验收标准及失败记录未改。
