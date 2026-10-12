# TL-08 按步骤验收报告

依据ag03-task-lifecycle-r2规格及实施计划TL-08.1–5，故障预期见同目录2026-10-12-tl-08-fault-matrix.md中F-01–13。开发首次失败、修复和复验见2026-10-12-tl-08-progress.md，原日志不覆盖。当前仅建立报告，正式冻结和隔离结果待运行，所有步骤待验收。

前置Agent 77213839456d0807b2178f94a487cdbd81719784、Phone 8898bbba3d2e4cb55f9ac0a6f9cbb7728839b512；同一主Agent开发、自测和按步骤验收，不称独立验收。两仓master保持原基线，未授权本次合入。Phone本步仅三份测试源码新增，Android及生产后端未变；Agent四份最小产品修复和六份故障/核查测试，另含本任务文档。

正式验收期间不改变设备/服务配置、源码和规格；每例仅操作本任务8105–8109进程及新合成scope，13326 MySQL保持持久设置，TL-07旧未知命令和其他服务不重放/不停止。Android复用须核对完整android-app子树相同及最新保留APK SHA；本轮真实服务端事件/410仍重跑。性能、完整生产provider及TL-09留出不包含于本报告。

## 正式冻结 r1

已用独立Git索引固定Agent树`b2c5dbee3d6ea7288a0fb6a86077bb49356c18eb`、Phone树`6c0da18eb5a2fe7b76c90faea0be13eb7be44eb0`，开发区及真实暂存区不变。隔离归档分别位于`C:/fdz-build/ag03-agent-tl08-r1-snapshot`、`C:/fdz-build/ag03-phone-tl08-r1-snapshot`；freeze-r1.json记录全部增量文件归一化SHA、r2规格/计划/矩阵及私有配置/模型环境指纹，不保存凭证内容。后续验收只更新本报告；如需改源码先退出冻结，原结果保留。

TL-08.1故障矩阵F-01–13已冻结，进程驱动校验本任务PID、创建时间、命令行和端口。正在顺序执行`python -X utf8 .runtime/ag03-task-lifecycle/tl08/verify_candidate.py agent`、同驱动`phone`、同驱动`live`；未执行完以前TL-08.2–5仍待验收。独立报告不作为验收标准或产品源码，允许在冻结期间追加实际结果。

## 隔离组件及构建实测

`verify_candidate.py agent`实际退出0，551项0失败/错误/跳过，pytest141.72秒、驱动144.101秒；`compileall`实际退出0/0.178秒。范围为原539项组合及新增12项原执行核查回归，包含真实MySQL事务及明确标注的权威组件输入，不能冒充551项真实模型请求。JUnit/log/result保存在`.runtime/ag03-task-lifecycle/tl08/acceptance-agent-r1*`及`acceptance-compile-r1*`；一条既有第三方弃用警告保留，不影响退出码。

`verify_candidate.py phone`实际退出0/37.758秒；原生MySQL46项0失败/错误/跳过，包括5项本轮并发测试及既有41项HTTP/输入网关/控制回归。Maven实际执行`package dependency:build-classpath`，生产JAR构建通过，并亲查ZIP内容不含`TaskFaultFixtureApplication`或`AgentTaskLiveFixtureBridge`。Java与Python组件测试只涉及不同表/独立合成scope，曾同时运行；全部结束后才启动真实故障进程，故障期间无组件测试改变服务/数据。与前文“顺序”相比，这是执行组织记录，不改变任何验收条件。日志/结果见`acceptance-phone-r1*`。

真实故障驱动`verify_candidate.py live`现已启动，15项结果待核对；未提前标通过。


## 正式真实故障及步骤结论

`verify_candidate.py live`实际退出0/151.489秒，15项0失败/错误/跳过；全部来自冻结隔离源码，JUnit及逐场景安全JSON位于`.runtime/ag03-task-lifecycle/tl08/acceptance-live-r1/`，公开关联键/业务计数/版本见`tl08-final-evidence.json`。亲核实际持久结果与断言后，F-01–13对应结论如下，不以开发通过数代替正式运行。

| 稳定步骤 | 实际验收及结果 | 证据 |
|---|---|---|
| TL-08.1 | F-01–13及精确树/标准/配置已冻结；进程PID/创建时间/命令/端口精确归属 | freeze-r1.json、processes.json、final-processes.json |
| TL-08.2 | 原生MySQL并发5项及双实际Agent竞争通过，同命令唯一/异文409/来源不重复/仅一owner；无双焦点或死锁 | 46项JUnit、two-agent-control、two-agent-ordinary-storage、completion-drop-restart |
| TL-08.3 | 四持久边界真实硬中断重启；真实模型/只读晚响应被旧代次围栏；退出墓碑/迟到ACK/六次上限/60秒先到边界及真实410全部通过 | after_prepared/after_agent_ack_commit/after_focus_commit/before_event_delivery、late-real-*、abort-lost-ack/retry-limit/sixty-second-budget/directory-event-race |
| TL-08.4 | 真实订单先提交后截断回包，原任务不误终止，cancel保持待核查，switch/resume409且目录不变；读取原receipt后保存原完成节点并完成同命令，不换键重发 | write-lost-response、原生MySQL订单数量2/金额2468分；完成补交另有唯一订单1/grant消费1 |
| TL-08.5 | 551/46/15均0失败/错误/跳过，compileall/package退出0；生产包无测试入口，源码/配置/标准指纹未变，敏感值扫描0；先写本报告再退出冻结，精确提交待下一段登记 | acceptance-*-r1-result.json、源码树/安全汇总 |

正式模型闸门实际来源`router_fallback`、模型`qwen-plus`、模板`group-buying-intent13-goals-v3`，分类链7856ms；等待期间暂停0.339秒，释放后旧结果未应用、工具及业务增量0。功能等待无DB长锁由控制实际完成证明；不把单次耗时或模型闸门当性能/留出质量。60秒用明确首次派发时间前移61秒注入，六次派发独立验证，不冒称真实等候61秒。

S24服务端后台取消水位、连续事件和真实410均本轮实际运行；重复/逆序归并及409缺口处理限定复用TL-07相同完整Android子树的策略测试和真实410界面证据，Android87项/lint/双APK SHA重新核对，非本轮重跑Maestro。TL-08未生成APK，故没有新的已替代包需删除；TL-07实际43包/6209234545字节清理和其他任务包未归属原因仍有效。

同一主Agent沿产品引擎错误分支→本地不明写停点→原ACK核查→事务外receipt→原task/run/turn/键/工具身份→检查点CAS→原命令ACK/墓碑审阅，新增重装仓储、坏回执、并发CAS和迟到apply测试已通过；锁在scope短事务内串行，网络不持事务。既有十三类配置、原17工具、旧2.0/2.1失败行为、历史基线文件及生产开关不变。所有四个受影响产品文件已在冻结快照测试/编译，无本Task待修复质量阻塞。

五维：需求符合性—TL-08固定故障金标通过；代码质量—两项真实红测最小修复并复验、0泄密/0未解决阻塞；实际运行—15项真实服务/两库/双Agent及实际业务/模型故障通过；源码可构建性—551/46及compileall/package/生产JAR核查通过；适用性能—只记录功能耗时，TL-10未运行，不宣称性能达标。完整生产provider/AG02上下文/120留出仍归TL-09；TL-09–11未完成，不合入master。

验收结束时8105–8109全部无监听，本轮服务已精确停止；既有MySQL及TL-07登记服务PID仍存活，旧未知命令未重放。所有冻结增量/规格/计划/矩阵/私有配置/模型环境指纹复核一致。现退出冻结，仅允许精确提交和文档进度回写。


## 精确提交与实施闭合

Agent `03be9473041358b98b78b1b27ac85eb565904f9b`（tree `60d80c0a4323ac9b6c27385b79a666a944aab524`），Phone `616e82b44791ebbd4ce8b0fd2cd7dd1fde5a62a6`（tree `6c0da18eb5a2fe7b76c90faea0be13eb7be44eb0`）。Phone树与冻结完全一致；Agent相对冻结仅追加本验收报告与安全汇总，产品/配置/标准未变。提交后两仓工作区均干净，master保持原登记基线，未合入。TL-08.1–5所需实测和提交闭合完成，现回写勾选；TL-09–11仍待执行。
