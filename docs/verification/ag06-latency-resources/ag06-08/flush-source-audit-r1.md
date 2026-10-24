# AG06：刷新前段源码与观测边界核查 E8SF

2026-10-25，起点8662e812b912746dbc12ec19b56c07d0deb7a682。只读官方MySQL 8.0.44源码、既有E8SC证据及专属13336实例元数据；新增快照、业务、模型均0。原40/49、08.2阻塞及快照10%门槛不变，没有产品补丁。

## 新增结论及依据

E8SC已把候选两个慢请求的14.2751/19.7185ms空档定位在刷新队列锁事件之后、首binlog写之前。本次不重算旧统计，沿该区间进一步核对：

1. [handler.cc](https://raw.githubusercontent.com/mysql/mysql-server/mysql-8.0.44/sql/handler.cc)的ha_flush_logs遍历存储引擎刷新回调。[ha_innodb.cc](https://raw.githubusercontent.com/mysql/mysql-server/mysql-8.0.44/storage/innobase/handler/ha_innodb.cc)的innobase_flush_logs在本任务flush_log=1下要求redo同步；binlog_group_flush=true不走该函数中非组提交的GTID持久化等待分支。
2. [log0buf.cc](https://raw.githubusercontent.com/mysql/mysql-server/mysql-8.0.44/storage/innobase/log/log0buf.cc)读取目标LSN并进入log_write_up_to。[log0write.cc](https://raw.githubusercontent.com/mysql/mysql-server/mysql-8.0.44/storage/innobase/log/log0write.cc)区分后台日志线程暂停时的自行刷新与后台线程工作时的等待；后者可以唤醒writer/flusher，等待flushed_to_disk_lsn到达目标。log_flusher经log_flush_low执行日志文件fsync并更新进度、发出通知。源码存在这条路径，不等于旧请求已经被逐次证明走了此分支。
3. [os0event.cc](https://raw.githubusercontent.com/mysql/mysql-server/mysql-8.0.44/storage/innobase/os/os0event.cc)在Linux使用直接pthread_cond_wait/pthread_cond_timedwait，没有在该调用处包MySQL PSI条件变量计时接口。故不能期望增加现有SQL层条件变量仪器就自动得到这段完整等待。它仍可能体现为线程调度/内核等待，必须另取该层证据。
4. 旧run_same_commit_r4.py只按五条业务连接的THREAD_ID读取历史及累计计数。完整性守卫证明的是该选定范围的完整性，**没有采集后台日志线程；直接等待计时完整不等于整个COMMIT已全量分解**。后台I/O可能服务多个提交，不能把某个后台fsync直接一对一分配给某条COMMIT。

这解释了现有仪器为什么仍有未归因空档，并提供下一步观测范围；不能据此把全部空档判为redo fsync、CPU调度或产品版本退化。此前E8IO证明的binlog同步内核等待是另一阶段/另一轮，不能填补本轮redo阶段。

## 限定能力读取及缺口

预先固定最多两条元数据SELECT，脚本read_capability.py只连本机13336，不修改仪器/服务/数据。实际退出0：当前版本8.0.44、innodb_log_writer_threads=1；flush_log/sync_binlog/log_bin=1/1/1、doublewrite=ON、fsync、组延迟0。

第二条按猜测的四个无_thread后缀线程名称查询返回空。随后源码注册表显示名称键为log_writer_thread、log_flusher_thread、log_write_notifier_thread、log_flush_notifier_thread；原查询范围有误，**空结果不能证明后台线程不存在**。本轮保留原结果，不重复查询或把当前状态冒充旧窗口状态；实际后台THREAD_ID/OS_ID映射仍待后续正确范围的前置核查。下载srv0srv.cc未提供注册位置，实际注册依据来自ha_innodb.cc，未重复采样。

## 后续必要条件与停止边界

下一次若获准/登记新的有限真实采集，应先以正确注册名核对专属实例日志线程身份，证明目标函数/线程等待可观测，再考虑同时覆盖业务线程、后台writer/flusher/notifier和redo文件同步。必须在同一时钟域分解运行、可运行排队和阻塞；若要逐事务归因，需要目标LSN/刷新进度或等价因果证据，只有时间重叠不足。缺符号、线程映射、窗口覆盖或完整计数时不启动业务。不得以关闭后台线程、降低持久化或改共享宿主配置代替定位。

本次只完成源码/范围核查，不分配剩余115次，不再次执行已有run_same_commit脚本，不重跑原整轮或付费矩阵。没有足够证据安全修复产品，保持原失败和未完成状态；合master仍须当次明确同意。

## 证据与交付范围

| 动作 | 新运行/复用 | 实际结果及边界 |
|---|---|---|
| 官方源码核查 | 新读取6份固定tag文件 | 源URL及SHA256在摘要中；只作机制依据，未验证运行二进制逐字同源 |
| 原驱动范围核查 | 新只读已有r4文件 | 业务五线程范围明确；旧计数/计时结论按原范围保留 |
| 专属实例能力 | 新两条SELECT，退出0 | 参数有效；线程名称过滤错误导致空结果，映射待核，不判能力通过 |
| 产品测试/构建/UI/性能 | 本轮未新运行 | 产品输入未变，仅报告；不新增这些范围通过信用 |

安全原始目录为.runtime/acceptance/ag06-latency-resources/ag06-08/flush-source-audit-r1，命令为官方原文件下载、rg源码定位以及通过上级run_python.py运行read_capability.py。未打印秘密，未改数据库设置，无需恢复；无新APK或采集进程。独立报告先写，随后回写动态计划及M50，核对原20份冻结全文后精确提交/共享。五维结论：范围遵守、观测边界细化、实际只读执行、无新增产品构建结论、性能仍受阻。


## 后续一次正确名称补核（E8SF-02）

起点ba96922。预登记单独一次SELECT、零快照/模型，排他started文件阻止失败后重复执行；run_python.py运行read_thread_capability.py退出0。四个正确名称全部存在，TYPE=BACKGROUND、INSTRUMENTED/HISTORY均YES；当前MySQL线程/OS线程为flush_notifier 16/96、flusher 17/97、write_notifier 18/98、writer 19/99。身份缺失/重复断言均未触发。未修改任何仪器或持久化。

原两条查询中的错误过滤及空结果保留，新增一次查询只补当前能力，不能回填E8SC旧窗口。该结果证明未来采集可以枚举正确后台线程，**没有证明内核PID映射、函数入口/返回探针、LSN对应、跨层时钟或慢请求因果已就绪**。此轮不再轮询线程或收集后台历史，剩余115不分配；只有新增具体观测方案能覆盖上述缺口时才继续能力准备。原40/49、正式失败、10%和持久化不变，无产品修复。
