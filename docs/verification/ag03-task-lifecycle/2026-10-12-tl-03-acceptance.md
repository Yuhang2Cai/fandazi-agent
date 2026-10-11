# AG03 TL-03 按步骤验收报告

规格/标准保持r2；同一主Agent开发、自测、冻结、修复和验收。前置Agent `c01a7ad87313b9c6694ed86919a514a1966c31b1`、Phone `4a01301d41b54cdd5d1df7323563628afd8b82ad`。双仓master未修改；共享其他dirty排除。第二候选Phone树 `3154f6db9edc44a6778fbc5469369de3422157da`、Agent树 `6b716d8eed3c336aac27f4d908a5997530260507`；源码文件/命令/退出码/规格与金标哈希见[冻结记录](tl03-freeze.json)。

| 步骤 | 实际动作与核对 | 结论 |
|---|---|---|
| TL-03.1 | 原暂停HTTP入口指定404→200断言失败；追加代次复核/尾部缺口/普通确认受理指定红测。S01/S06/S07/S10/S22/S25组件断言固定，未按实现改标准 | 通过 |
| TL-03.2 | 短事务预检→prepared→持久ACK→commit；aborting→安全墓碑→aborted。来源/指纹/范围/CAS、有限对账及普通单执行租约，控制与普通确认分开；完成结果/摘要/停点/outbox原子提交 | 通过组件范围 |
| TL-03.3 | 控制19＋真实Spring到明确HTTP替身2＝21项。重复/异文/伪造scope/旧代次/六次或60秒/不明写/退出迟到ACK、普通完成补交、事件缺口和投递重试通过；八独立事务受理1成功7冲突，仅一个持久租约；租约到期不重执 | 通过 |
| TL-03.4 | 第二精确隔离快照Python91、H2 51（21新增＋目录18＋旧来源协议12）、真实MySQL39（21＋18）均0失败/错误/skip；compileall和package退出0。控制测试逐例核对报价/确认grant/执行/订单/退款/投诉增量0 | 通过 |
| TL-03.5 | 报告先写，精确提交本Task增量，再回写步骤与项目共享；真实Agent收件箱/跨库控制仍待TL-05/08 | 通过；提交号见闭合记录 |

## 关键行为证据

预备保留原active生命周期和waiting_input等原停点，只推进受影响taskVersion/executionGeneration及必要focusVersion，旧turn马上fenced；ACK持久后另一事务才提交paused/恢复焦点。重复prepare/commit/ACK不再推进版本或重复事件，同键异文409。取消后台不改前台task、focus、trace或待确认归属。满五暂停时新增暂停/插问拒绝且目录不变，净零交换可提交；新插问只在安全commit后创建新task，不留预备幽灵任务。终态run不可重开。

HTTP故障测试实际返回503，但明确Agent边界替身已保存同commandId回执；公开recheck只GET回读，Spring完成提交，捕获POST仅1次。测试没有调用真实Agent停点存储、模型或工具，不将替身证据称为跨库通过。HTTP调用在控制短事务返回后进行；outbox消费者明确断言事务外运行，失败只重投同taskEventId。

普通确认受理不做控制预备、不撤销本任务待确认摘要、不换代次；同输入回读同turn，另一输入争用同持久租约。过期只允许对账，不释放后重跑。无任务短回复不创建假的task/run/TaskFence，只保存来源/回复事件；完整业务完成补交回读首次回执，原推荐run成功后task等待合法跟进，补交不新增run或事件。

六次或首次派发60秒停止自动派发并needs_attention；只读核查有独立租约和5秒退避，不增加派发数。退出必须取得安全墓碑且无不明写，不能因超时解除栅栏；迟到正常ACK不能反转aborting，剩余预算内继续传播同命令abort。预算耗尽/服务不可用且缺停稳证据时保持待核查，不承诺自动恢复、不生成新业务输入。

## 失败、修复与复验

`red-http.log`为暂停入口业务断言；`red-control-2.log`两项指定失败为提交未复核代次、事件尾缺口漏报，均已修复。初次测试使用Java17不支持的List.getFirst编译失败不算红测，改为get(0)，原日志保留。`red-turn.log`业务拒绝初版未包断言，另行`red-turn-2.log`以两个assertDoesNotThrow指定断言建立红测，未计环境错误为成功。

首次开发复验发现SQL NULL经既有JSON转换器恢复为空Map，修复无许可/无结果语义；JSON整数字面量的Integer/Long比较改为稳定传输摘要，保留实际协议值/断言目标。首次60秒边界发现数据库时间舍入推迟截止，首次派发时间向下截断毫秒，实测边界拒绝。投递测试统一事件ID数值类型并隔离其他case的待投递行，未修改生产容量或水位要求。

第一精确候选91/49/37及构建通过后，自审发现成功结果夹带等待输入/确认事件也会写摘要。退出冻结，`red-completion-consistency.log`两个指定断言实际失败；修复结果/事件停点一致性与唯一等待事件，加入对应正常等待正例。第二候选重新执行91/51/39及编译/package，第一候选相关完成证据不作最终交付依据，旧日志/`acceptance-r1.json`保留。没有修改r2规格或验收阈值。

## 五维结论及边界

- 需求符合性：本Task持久控制/普通轮次/完成补交/outbox组件通过；实际2.2工具门禁、按task撤销真实grant由TL-04实现，当前仅验证摘要隔离；不得提前生产启用。
- 代码质量：固定session→task排序→run/turn→command锁序、完整scope、不可变来源/栅栏、数据库唯一租约、有限对账与中文注释；HTTP/消费者不在持锁事务内。
- 实际运行：第二候选隔离Python91/H2 51/MySQL39通过，明确HTTP替身回执丢失对账通过。26完整业务场景尚未运行，真实模型/跨Agent两库/UI尚未验收。
- 源码可构建性：精确隔离候选compileall/package退出0；JAR SHA256 `c1fdee8be840f4dbdf9ea6c5f9fb73f0b0c98271b33c2723cae340d7eec9f87e`。主Agent亲跑，不借开发区旧产物。
- 性能：未测，TL-10按固定条件运行；本报告不称性能达标。

私有证据根`C:/Users/caid0/.codex/worktrees/ag03-task-lifecycle/-Demo-master/.runtime/ag03-task-lifecycle/tl03`；第二候选`isolated-r2-python.log`、`isolated-r2-h2.log`、`isolated-r2-mysql.log`、`isolated-r2-compile.log`、`isolated-r2-spring-package.log`。真实MySQL仅本任务13326/schema fandazi_ag03_r2，凭证未入Git/命令行/报告；共享8080/8091及其他数据库不改。未构建APK，无本轮APK清理项。下一步TL-04，合入master前另问。

## 精确提交闭合

Phone `e43ba41437d01e49fc9551e972b2dbc9228ab033`；Agent `e4721630e9c6db41fec9e40676450ecfbfd71347`。后续只回写验收状态/提交号，构建源码不变。
