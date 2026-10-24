# AG06 快照写入与提交波动诊断 r2

状态：SP-00及SP-01有限取证完成；SP-02系统级归因受阻，SP-03尚未执行。诊断器缺陷已修正并复验，产品性能没有宣告修复。原40/49及快照原10%失败保持，模型0。


## SP-00—SP-04：r4快照波动零模型诊断（新授权）

起点Agent f4f039f、Phone e65a7b8，双工作树干净，既有隔离分支/master81dbbdd/1dd17b0不变。最新正式失败为C5单节点快照b1+32.7356%、b3+68.6446%；恢复严格等价完整。本轮零模型，原快照10%及其他必需验收保留，不自动付费、不合master。

| 步骤 | 动作与通过条件 | 证据与状态 |
|---|---|---|
| SP-00 | 核对既有失败、版本、调用路径及资源归属；全部旧结果保持 | 已核对；snapshot-variance-r2/plan.json和environment.json；无未提交代码 |
| SP-01 | 用冻结候选真实C5单节点10预热/100正式分段，逐条回读；核客户端/服务端提交、日志等待和容器指标，不把诊断算正式分母 | 本轮有限诊断已完成；同次提交/等待、参数ABBA、原始同步写及宿主观测见下；不计正式信用 |
| SP-02 | 根据同次请求及等待证据判原因；能证伪其他解释才归因；若有实际缺陷先建失败断言再最小修复 | 已定位日志同步/组提交等待，尚未确定宿主具体干扰；1ms组提交没有稳定改善并恢复。ETW启动被Windows拒绝访问，等待管理员采集；未改产品或冻结环境 |
| SP-03 | 修复后定向、真实保存/回读/异常回滚/同事务消费者及精确源码隔离；重新固定输入后按原18格/原10%局部复验 | 待实际修复；没有修复依据不重复抽样求通过，付费矩阵不执行 |
| SP-04 | 先独立报告，再退出冻结回写计划/实验/TODO，共享及精确提交，释放自有资源 | 进行中；原40/49，08.2/线上/09保持未完成 |

优先假设：H1日志刷盘/组提交等待，H2容器资源或宿主换页，H3客户端线程/连接池/事件循环。只读确认两个实例均为Docker原生卷，排除直接Windows目录挂载；不以低内存直接归因或设置最低内存门槛。临时诊断文件全部位于本任务.runtime专用目录，公开仅安全汇总。

## 本轮实际结果与修复边界

1. 冻结候选真实C5探针10预热+100正式，保存及逐条回读成功；总操作P95 70.8324ms、复制P95 0.0692ms、提交P95 59.5291ms，同次提交/总操作占比中位数75.72%。原正式快照失败由只读评分器重现，指定失败分支4、PowerShell外层1；这是旧证据回放，不是新正式样本。
2. 独占13336库提交观测首次110条执行成功但等待关联为空；空等待不能解释为没有等待。原驱动跨计时器比较绝对时间，修正为同线程、COMMIT事件区间及STATEMENT父事件绑定。smoke2又暴露未计时socket事件为NULL的处理错误，原COMMIT已执行，未完成回读；finally精确清理并恢复配置。修正为保留NULL、不计入耗时汇总后，单条smoke3及新的10+100条真实保存/回读均成功。只读核验110条绑定正确，100正式中1245条有计时事件、100条NULL保留，旧绝对时间谓词匹配0。此项修复的是临时诊断器，不是业务性能。
3. 新110条观测：客户端COMMIT P95 79.3659ms、服务端78.626001ms，同次服务端占比中位数97.949%。最慢服务端108.665043ms，其日志锁约56.972ms、同步锁21.020ms、binlog同步22.115ms；另一108.310845ms提交有约108.263ms的COND_done组提交等待。等待计时为近似值，不能用小数位数推定精度，也不能把不同请求的P95直接相加。
4. 同窗口容器memory.events全部增量0、CPU限流增量0；Linux换入/换出、主缺页、OOM增量0。该证据不支持本窗口容器限额/换页为主因，但不等于宿主Windows没有分页。临时消费者及仪器开关逐项恢复原值。
5. 单变量有限ABBA：只在13336独占库将组提交窗口0→1000→1000→0微秒，各10预热+100正式、真实保存回读。操作P95依次86.3674/81.4265/76.3842/76.1910ms，提交P95 70.4009/74.1343/61.0823/66.1478ms，未见稳定改善；恢复原0，不推广到正式环境。全程flush_log=1、sync_binlog=1、log_bin=1，不降低持久化。
6. 绕过应用及MySQL，同卷4KiB文件写入固定ABBA，各5预热+50正式。buffered两组P95均4ms；fdatasync两组P95均10ms，其中一组单次最大302ms，原样保留。bash内置time包含dd进程启动/打开/写入/关闭，1ms分辨率，并非纯系统调用耗时。宿主C盘原生同大小文件对照P95分别0.3798/5.0471/4.5187/0.5667ms；不同驱动只支持数量级线索，不作产品A/B。两个临时文件按精确绝对路径删除，原库文件未变。
7. 宿主15秒无本任务业务负载窗口：磁盘占用平均28.39%、峰值100%；写入平均延迟约3.84ms、峰值12.00ms；Pages Input/sec平均2168.70、Pages Output/sec平均614.11。此窗口晚于提交观测，不是同次请求因果证据；进程I/O包含缓存/非磁盘流量，不据此认定具体应用是根因。C/D同一NVMe物理盘，Docker数据VHDX在C盘；不能简单声称换到D盘即完成隔离。
8. 限定ETW采集前确认WPR无人记录；启动返回2147942405（0x80070005，拒绝访问），未启动跟踪、未执行后续快照110条。此为操作系统权限阻塞，不是业务失败、不是自动审批拒绝；未使用提权绕过，未停止其他任务。下一步需要以管理员权限运行已准备的限定采集入口，取得同窗口磁盘事件后再判断可修复原因。

MySQL事件计时和NULL语义依据[官方8.0计时文档](https://dev.mysql.com/doc/refman/8.0/en/performance-schema-timing.html)；组提交延迟仅作机制实验，定义及可能增加延迟的限制依据[官方8.0配置文档](https://dev.mysql.com/doc/refman/8.0/en/replication-options-binary-log.html#sysvar_binlog_group_commit_sync_delay)。所有结论以本轮实测为准，不从文档推导本机已修复。

## 命令、版本与证据选择

工作目录为Agent工作树；以下均用`C:/Users/caid0/anaconda3/python.exe .runtime/acceptance/ag06-latency-resources/run_python.py`调用，脚本相对`ag06-08/`目录。源码使用原隔离候选`C:/ag06-build/performance/18e16d5f1ad7f538/candidate-agent`（476935d产品）或本工作树f4f039f，其产品输入未变；Phone e65a7b8未改。

| 动作 | 新运行/结果 | 证据 |
|---|---|---|
| snapshot_stage_probe.py，显式--source/--config/--output | 新运行，0；110保存回读 | snapshot-variance-r2/current-stage.json |
| snapshot_feedback_r2.py | 新运行只读，指定原快照评分失败；外层1/分支4 | feedback-red.json |
| commit_wait_probe_r2.py，初版/修复 | 初版0但细分无效；smoke2外层1；smoke3与新110条均0 | commit-waits-owned.json、保留的初版/smoke2源码、commit-waits-owned-smoke3.json、commit-waits-owned-r2.json |
| group_commit_probe_r2.py | 新运行，四子进程各0；原配置恢复 | group-delay-plan.json、group-delay-result.json |
| raw_sync_probe_r2.py、host_sync_probe_r2.py | 新运行，均0；各200正式+20预热文件操作，非业务/性能正式分母 | raw-sync-result.json、host-sync-result.json |
| host_pressure_probe_r2.py | 新运行，0；15个有效采样 | host-pressure.json |
| disk_trace_probe_r2.py | 新运行，启动拒绝访问，Python分支3/外层1；业务样本0 | disk-trace-command.json；私有start.log |
| audit_snapshot_variance_r2.py | 新运行，0；关联/NULL/样本/恢复配置/临时清理/驱动语法均核对 | [公开安全摘要](snapshot-variance-r2-summary.json) |
| 产品全量/精确隔离/UI/正式矩阵 | 本轮未运行；仅文档和忽略目录诊断器改动，不重复无关业务检查 | 原229隔离及r4失败事实保持；本轮不新增完成信用 |

原始证据根为`.runtime/acceptance/ag06-latency-resources/ag06-08/snapshot-variance-r2/`；公开摘要保存所用文件及驱动SHA256，不含私有配置、SQL参数或ETW文件路径。AG06-M31记录本轮，不与M30正式矩阵拼接。

## 五维结论与后续

- 需求符合性：零模型、原10%和合并授权边界均保持；性能修复及原门槛复验尚未完成。
- 代码质量：仅临时诊断器修正事件关联和NULL处理并真实复验；没有编造产品补丁。
- 实际运行：真实MySQL有限诊断及回读有证据；ETW采集权限受阻，不能把空跟踪记通过。
- 源码可构建性：本轮产品/依赖/配置不变，未重做业务构建；只编译检查诊断脚本。原精确隔离229通过的事实保留，不称本轮新跑。
- 性能：原快照两批10%失败未解除；新实测确认主要耗时落在持久提交/同步写，不能据此豁免快照、放宽门槛或认定宿主唯一根因。

下一步仅完成管理员有限磁盘取证，先检查丢事件和采样覆盖，再对齐快照窗口识别是否存在可单独修复的存储/调度因素；如果修复会改变正式环境，先记录精确配置、持久化和双方一致性，再按冻结规则处理。得到实际修复后才进入SP-03重新冻结、定向正确性和原完整18格/原10%复验；不自动重跑付费矩阵。AG06仍40/49、08.2及线上/09未完成，不合master。

管理员采集入口：[capture-snapshot-disktrace-admin.ps1](C:/Users/caid0/.codex/worktrees/ag06-latency-resources/-Demo-master/.runtime/acceptance/ag06-latency-resources/ag06-08/capture-snapshot-disktrace-admin.ps1)。只运行一次：WPR已有记录则拒绝，启动成功后仅110条合成快照、零模型、保存本轮ETL并自动停止；原拒绝访问证据不会覆盖。需要管理员权限来自Windows内核采集权限，并非重新请求产品开发或修改门槛授权。

提交前新运行`verify_snapshot_checkpoint_r2.py`退出0：7份冻结完整文件摘要未变、4份专用文档共享一致、M31仅追加一次、真实MySQL观测开关与组提交0逐项恢复、Phone干净及双master不变。WPR再次确认无人记录；没有新APK、没有本任务遗留采集进程。该结果仅闭合文档检查点，不计性能通过。


## 2026-10-24 管理员采集结果与r3仪器修复

用户第一次粘贴路径丢分隔符，脚本未启动；新短入口最初UTF-8无BOM，在Windows PowerShell5.1发生解析失败，未启动业务。已实际用5.1重现，补BOM后同版本ValidateOnly通过。原管理员入口本来有BOM；两项失败均为入口/编码问题，不是产品失败。

用户随后实际运行成功启动WPR：110条真实快照（10预热+100诊断正式）保存及回读全部通过，100条P95 110.0891ms、操作窗口3516.6447ms、模型0。该耗时处在重采集负载下，不与无采集结果直接比较或计正式信用。原驱动在wpr -stop保存时60秒超时，并且异常发生在最终命令记录落盘之前，导致停止退出码和精确外层请求时间缺失。不得补造0退出码。

本轮恢复核查：WPR已不在记录，wpr/xperf进程均不存在，无需用户再次停止。disk.etl存在847249408字节；严格xperf解析退出1，报告1044498条丢事件、0丢缓冲。仅使用-tle读取头部以保存坏证据的身份/时段，不据其归因或判验收通过；未重复业务。原ETL在私有目录保留待替代有效证据后评估清理，不进入Git。

采集器修复r3：自定义SystemCollector只保留ProcessThread、DiskIO、DiskIOInit、Filename、HardFaults，256KiB×128缓冲目标32MiB，去掉全量FileIO、栈及额外运行时提供者；本机wpr -profiledetails实际解析退出0。原内置DiskIO配置单系统采集器为1024KiB×777，并有额外提供者；这些变化针对仪器开销，不能直接断言旧百万丢事件的唯一成因。配置语义依据[微软自定义配置说明](https://devblogs.microsoft.com/performance-diagnostics/authoring-custom-profiles-part-1/)。

保存改用Popen和直接文件日志，在停止前持久保存快照结果、窗口、PID及启动时间；60秒等待超时记stop_in_progress，不kill/terminate保存进程。重复入口读取旧检查点，不重跑快照；如果保存已结束但原退出码无法恢复，保留unknown并独立核文件完整性。只有解码0、事件/缓冲零丢失、快照100样本及110回读完整才记ready_for_analysis，仍不是产品性能通过。

本轮新运行test_disk_trace_driver_r3.py：6个离线测试全部通过，覆盖保存超时、不杀进程、成功/失败退出、百万事件或缓冲丢失拒绝、缺样本/解码错误拒绝、完整零丢失可分析和重复入口不重放。run_python.py调用disk_trace_probe_admin_r3.py --validate-only退出0，实际WPR仅解析配置、不启动记录。短入口及其下游脚本继续保留UTF-8 BOM并在Windows PowerShell5.1检查。

当前短命令已更新到r3，但新真实采集尚未执行：`& 'D:/project/-Demo-master/.runtime/ag06-disktrace.ps1'`。后续仍需管理员执行一次轻量复验；正在保存时再运行只检查进度，不追加业务。原r2失败、ETL及源码保留。安全摘要见[snapshot-etw-recovery-r3-summary.json](snapshot-etw-recovery-r3-summary.json)。AG06仍40/49，原快照10%未通过，SP-02继续等待可靠的同窗口证据，SP-03未运行；新增模型0，无付费/正式矩阵、产品改动或合master。


## 2026-10-24 轻量r3启动失败与专用实例r4

用户实际运行r3，start_exit=3310891009（0xc5583001），原start.log明确为“The profiles are already running.”；snapshot_executed=false，快照文件不存在，本次快照/模型均0。原r3检查点和日志保留，不改为通过。

已证实启动被WPR默认实例状态冲突拒绝；尚未证实该状态由旧保存超时遗留还是其他上下文造成。本工具上下文分别调用System32/ADK的wpr -status、logman query -ets、xperf -loggers均显示未记录或无活动日志，但不能据此否定管理员启动时的冲突。此前报告“无人记录/无遗留”应限定为当时工具上下文观察，不能当全局保证。两份WPR版本分别10.0.26100.9711/10.0.26100.6901，不据版本差异直接归因。

r4修复：固定C:/Windows/System32/wpr.exe，状态/启动/停止全部附相同末尾参数-instancename AG06SnapshotDiskR4_20261024；使用新证据目录，不改旧失败。管理员运行时另只读保存默认实例详情及logman列表。不会全局cancel或停止归属不明的会话。该错误与默认WprApp复用及实例参数约束有[微软原始说明](https://devblogs.microsoft.com/performance-diagnostics/controlling-the-event-session-name-with-the-instance-name/)，现场遗留来源仍需管理员同上下文证据，不能从文档推断。

本轮run_python.py调用test_disk_trace_driver_r4.py：10测试通过，覆盖原6项超时/完整性/防重放以及新增同实例固定二进制、禁止全局取消、已占用前置拒绝、实际错误码模拟后零业务。调用disk_trace_probe_admin_r4.py --validate-only退出0，专用实例只读状态显示未记录。以上均非真实采集，不能声称启动已复验成功。7份冻结文件完整摘要未变。

同一短入口已更新到r4，UTF-8 BOM保留；需管理员一次真实复验。启动成功才会执行至多110条零模型快照，失败立即保留状态，不重试；重复入口只读取本次检查点。源QA及安全汇总见[snapshot-etw-instance-r4-summary.json](snapshot-etw-instance-r4-summary.json)。AG06仍40/49、原快照10%阻塞及线上/09未完成；新增模型0，未改产品、未重跑付费或正式矩阵、未合master。
