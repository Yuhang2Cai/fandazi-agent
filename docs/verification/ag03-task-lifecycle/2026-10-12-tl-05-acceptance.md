# AG03 TL-05 按步骤验收报告

主Agent按r2顺序开发、自测、固定源码、隔离验收和提交。前置Agent `8e0ecca382350beddec70395e7811d414f99242c`、Phone `f37e9832f1af9eccace4d43843bcbd96e20ccd1f`；精确候选Agent树 `5fb4c8d3f0a2e843b209915b0f44c64cfb9c327a`、Phone树 `d8380cd50aac7518d420ff7b6c0535638c6fc1b6`。文件清单、哈希、实际命令、退出码和规格哈希见[冻结记录](tl05-freeze.json)。双仓master未改变；共享其他未提交改动不纳入本任务。

| 步骤 | 实际验收动作和结果 | 结论 |
|---|---|---|
| TL-05.1 | 指定断言红测覆盖控制入口404、旧检查点覆盖、2.2误走v1、许可回读404、完成补交不幂等、连续控制不能恢复、建单后支付停点丢失及终态run被重开；修复后定向和最终隔离测试通过 | 通过 |
| TL-05.2 | 严格协议类型、可信task—run不可变绑定、同库控制收件箱/检查点/原来源pending/ACK原子写入；相同命令回读、变更内容拒绝、未知命令只读404；公开账本不带准备凭证 | 通过 |
| TL-05.3 | 模型应用、工具发送、存盘及完成前后检查Spring轮次许可和本地代次；唯一认领/CAS拒绝旧写；恢复先持久更新actionVersion，保留已写节点原键；完成先持久化并补交Spring，再发布稳定事件 | 通过 |
| TL-05.4 | 精确隔离Python193、Spring H2 87、真实MySQL66，全部0失败/错误/跳过；Python compileall和Spring package退出0；Agent新增23例实际使用MySQL，原AG02短事务和上下文回归通过 | 通过 |
| TL-05.5 | 本报告先记录通过证据，再精确提交、回写计划及共享逐文件回读；真实模型识别/组合故障/UI/性能没有冒称完成 | 通过；提交见闭合记录 |

## 持久状态与恢复行为

Agent控制事务按scope→task→turn/command锁定；可信轮次来自Spring持久原文哈希、来源和trace，模型不能构造身份或许可。任务与run绑定不可改写，同task只有一个执行中轮次，租约过期不接管重跑。检查点保存使用持久版本CAS；两线程、两Store真实MySQL认领只有一个owner。控制安全ACK和pending采用原run真实来源共同提交，协议未提供控制轮次序号时不伪造来源；终态run不重新打开。

恢复保留slots、DAG和已完成写节点；未完成分支的读取/准备先推进actionVersion再构造键，业务写不明仍保留原键并阻塞。退款原因停点展示原问题，“继续”不填原因。已建单但尚未进入支付停点的崩溃检查点可按实际建单结果恢复原订单支付重准备；不新建第二单。完整读取结果仍走AG02原引用机制，不在动作账本再存一份大结果。

完成结果、事件ID及序列先落Agent库，Spring接受同一completion后才发送；HTTP响应丢失后重发原完成结果，不重跑模型/工具。ASGI真实JWT/NDJSON测试核对重放eventId、序列和字节一致；仅2.2对JSON键排序，旧协议序列化不变。真实Spring内部许可/完成HTTP经MockMvc安全链和MySQL核验本人/epoch/旧栅栏/幂等投影；控制ACK为明确替身。

## 首次失败、修复与实际边界

证据根 `C:/Users/caid0/.codex/worktrees/ag03-task-lifecycle/-Demo-master/.runtime/ag03-task-lifecycle/tl05`。指定红测日志为red-control-http、red-checkpoint-cas、red-task-transport、red-admission-http、red-completion-idempotency、red-sequential-control、red-payment-checkpoint、red-terminal-control；均为对应行为断言失败，导入/环境错误未算红测通过。selftest-runtime-1保留未接线2.2被误送authorize的兼容性失败，恢复显式503门禁后通过。selftest-context-compatibility保留MySQL JSON键序导致NDJSON字节不一致的一例失败（同轮原AG02上下文40项通过），修复2.2稳定排序后通过。

首次冻结r1在git diff --check发现测试文件EOF多空行，未进入测试，退出冻结并修复格式；完整首次证据保存在freeze-r1-failure，未将环境/格式失败当产品预期红测。第二次冻结r2的isolated-r2-python/compile/h2/mysql/spring-package日志及退出码均通过。未修改r2规格和验收阈值，006迁移在真实MySQL实际执行，既有Spring迁移字节保持原样。

Python193是新28项（其中23例真实Agent MySQL、5例纯函数/HTTP/配置）和旧协议、AG02、跨仓与夹具回归，不等于193次真实模型或完整业务场景。Spring H2 87、MySQL66包含当前17工具和控制/目录/许可；MySQL实际版本8.0.45，两独立连接工具竞争回归通过。Agent组件的Spring/model/tool为显式替身，不能当作在线模型或双服务实际进程链路。

跨库边界仍明确留给TL-08：Agent已终态而Spring尚未接受completion时控制返回uncertain/completion_pending，不能虚报安全暂停；在途写入不明必须按权威回执核查后对账，重复apply不能自行改变原ACK。实际进程重启、双Agent进程与响应切断在TL-08/09执行。新输入任务归属与13类业务门控在TL-06实现。

## 五维结论

- 需求符合性：本步骤控制收件箱、检查点、认领/栅栏、恢复和持久完成补交通过。
- 代码质量：默认关闭、严格协议/身份/CAS、短事务无外部HTTP、中文说明；安全错误不含凭证，旧2.0/2.1行为和原17工具契约保留。
- 实际运行：隔离Python193/H2 87/MySQL66通过，原AG02和当前工具回归通过；在线模型及完整组合场景未运行。
- 源码可构建性：精确隔离compileall/package退出0；JAR SHA256 `1e7bf5c12b7779bd51ef5c18ecc86c36a0fd0ac693340a069d6e26cdf3ab6165`。
- 性能：未测，待TL-10，未宣称达标。

凭证仅任务本地环境，MySQL只使用本任务13326和独立schema。未构建APK，本步无旧APK替换清理项。master未合入，最终合入前另问。

## 精确提交闭合

Phone `6e1e1af480605d24371d78c8cefc64b32e248e7c`；Agent `61fc4f57e04d808fbfa38a34667e1bd2ce2d31ce`。后续仅状态与提交记录回写，验收源码不变。
