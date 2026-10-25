# AG06-08 E8PI2 创建至安装前隔离协议与失败守卫验收

2026-10-25，同一主Agent；开发起点95cd14cf2ff223fb6c5975f2e35958bfc5482b92，起始工作树干净。沿用codex/ag06-latency-resources，不创建新分支；Agent master81dbbdd6bc479cb5b098abc7e24d6b710306563f、Phone master1dd17b02cfc35082e93fbfc31b0ef84ddd547e90不变。任务边界为已授权的隔离机制完善、离线失败守卫及缺原型路径覆盖准备，不部署真实来源或采样。

## 交付与结论

新增tests/ag06_performance/preinstall.py与tests/test_ag06_preinstall.py，按独立冻结绑定验证创建前观察→新inode→内容封印→目标绑定→全线程静止→严格扫描→安装前复核。校验build-id/BTF/ELF/账本摘要、原逐PID账本、稳定目标代次/mm、全部自有线程停止集合、排他控制在创建前取得且未释放未过期，以及每CPU三种原生丢失计数和四类来源时段。额外事件、瞬时共享后恢复、源缺项与扫描缺口都拒绝。

本模块是纯离线协议守卫，不是已实现的操作系统排他后端。没有创建memfd、停止进程、改变权限或注册任何探针。正常返回只有offline_contract_complete=True，live_install_allowed、kernel_source_verified、exclusion_backend_verified固定False；真实模式直接拒绝。没有接入旧真实采集入口，因此新模块不会改变历史冻结脚本或自动解锁采集。

机制明确为先控制文件句柄导出/继承、访问路径和mapper/mm生命周期，再填充与封印新可执行inode；普通卷只读不足，sealed memfd只作为后续Linux后端候选。要求WRITE/SHRINK/GROW/SEAL全量成功并回读；FUTURE_WRITE单独不足。创建前控制不是锁文件或自报布尔值，尚需证明其内核执行效果；禁止通过改变其他任务或安装全局影响的观察源获得本任务隔离。

## 六条缺原型路径

详细矩阵位于[本轮计划](../../../superpowers/plans/2026-10-25-ag06-preinstall-contract-r1.md)。对已下载且与运行内核全文一致的BTF做一次新增名称查询，12候选中11有FUNC；do_execveat_common无FUNC并明确排除。证据fallback-btf.json记录实际类型ID/原型。本轮没有重新读取运行内核、下载源码或重跑旧类型审查。

|缺失路径|明确的候选覆盖方式|保留的阻塞|
|---|---|---|
|install_breakpoint|注册/逐VMA/未来映射外围路径与inode/mm/VMA、安装和撤销结果对应|总体返回不能证明每个VMA及无旁及，安装前排他仍必要|
|copy_mm|copy_process clone flags、父子代次、父子mm、成功/ERR_PTR分支|共享mm与新mm必须实测区分，失败不产生成功子进程|
|dup_mm|父子mm/映射及uprobe_dup_mmap继承结果|继承回调不是所有复制路径，不能按不同PID判断隔离|
|exec_mmap|begin_new_exec前后bprm/mm、bprm_execve结果及成功exec事件|失败也可能改变状态，需覆盖不可返回点、退出和多次exec|
|memfd_add_seals|memfd_fcntl的文件/命令/参数/返回＋独立F_GET_SEALS回读|防写不等于独占映射；既有可写映射、失败封印及句柄泄漏待验证|
|commit_nsset|setns结果和前后nsproxy/mnt等；unshare、copy_namespaces另纳入|不能遗漏clone/unshare/mount家族和pidfd多命名空间路径|

这里只建立待验证覆盖路线，没有声称这些外围挂点已能安装或已完整覆盖；BTF类型存在不等于挂点可用。完整构建清单/DWARF仍未取得，不能根据缺FUNC自行猜地址。旧436/434两消失PID缺口保持，不能回填、忽略或补扫到通过。

## 按步骤验收记录

证据根：C:/Users/caid0/.codex/worktrees/ag06-latency-resources/-Demo-master/.runtime/acceptance/ag06-latency-resources/ag06-08/preinstall-contract-r1。

|步骤|新运行/复用|实际结果及证据|
|---|---|---|
|E8PI2-00|新核查，复用原BTF二进制|原20项正式输入保持；新范围固定在frozen-plan.md；fallback-btf.json新增查询12名称，11存在|
|E8PI2-01|新运行|缺模块时测试触发中文指定断言“必须提供创建至安装前守卫”，unittest退出1，red.json；首次结果收集因Windows输出解码失败，记red-driver-first-failure.json且不计指定失败，改显式UTF-8后才取得有效红证据|
|E8PI2-02|新运行|9方法定向通过。补同时间戳排他控制边界：首次ValueError not raised，lease-order-red.json；把先后关系收紧为严格早于，green-r2.json复验退出0。最终50组拒绝反例，非50个测试方法|
|E8PI2-03|新运行|frozen-inputs.json固定9个源码/测试文件及计划；精确isolated副本运行新9方法＋原账本14＋句柄9＋窗口8=40方法，退出0；compileall退出0；verification.json保存命令/目录/输出|
|E8PI2-04|本轮文档闭合|先本报告，退出冻结再回写动态计划/实验M62/共享；精确提交和双master检查见检查点|

隔离命令：C:/Users/caid0/anaconda3/python.exe -X utf8 -m unittest tests.test_ag06_preinstall tests.test_ag06_proc_isolation tests.test_ag06_proc_handles tests.test_ag06_isolation_window -v；编译命令同Python -m compileall -q tests，cwd为本轮证据下isolated。仅纯Python/合成POSIX输入，无业务模块导入、网络、数据库和真实proc扫描。原7文件摘要未变，但作为新守卫实际依赖/组合链路本轮一起验证；没有重复无关全量/UI/APK。

第一次口头反例统计45不准确，最终按各subTest加原账本缺口核对50组：时序6、内容7、身份/线程6、排他控制6、来源11、瞬时变化8、模式/绑定5、原缺口1。正常协议另有输入不被修改和三项真实许可均False断言。

## 质量、限制与下一步

需求：本轮离线协议、失败守卫和候选覆盖矩阵完成；真实隔离未获证。质量：中文注释、无I/O守卫、独立预期、真实函数反例、首次失败及修复复验保留；没有新增依赖或改变原守卫。实际运行：40方法与编译通过，真实Linux后端/内核来源/安装均未运行。源码可构建：拟提交诊断代码的精确隔离副本通过；产品无变化，不据此声称整个AG06最终全量通过。性能：未测，原快照10%失败及40/49失败保持，无产品性能补丁。

下一步先实现或选择仅作用于自有合成目标的排他后端，固定可执行文件/句柄/线程范围，明确创建、封印、句柄泄漏、共享mm和退出恢复的坏路径；每条内核来源需证明实际挂点、成功状态、各CPU覆盖与对其他任务的作用域。必须先验证后端，再安排有界Linux零业务验证，不能从本轮JSON声明直接生成许可。真实快照/模型采集仍不启动，原未使用额度不自动转换为下一轮。

本轮容器/模型/DB/快照/全局扫描/探针/trace写入均0；预算420分配/390实际/80未分配、历史保存1710不变。持久化1/1/1、双写ON、fsync、组延迟0保持，不改他人任务/服务，夜间heartbeat保持暂停，合master仍须当次明确同意。
