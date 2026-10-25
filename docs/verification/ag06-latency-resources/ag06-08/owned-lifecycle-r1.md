# AG06 E8ML 自有映射生命周期与安装前关联 r1

## 首次真实运行与上限失败

2026-10-25，从f536e1f继续。七状态读取、额外映射拒绝、原guard拒绝和自有资源清理均取得真实结果，但E8ML-03整体不能判通过：冻结计划把线程集合总读取写为7次，原LinuxOwnerOps.restrict_self启动前实际还有1次，再加7次read_self_snapshot，代码调用链合计8次。没有独立syscall追踪计数，此8次依据已执行冻结路径逐调用核对；不伪称内核计数器实测。

原run_once退出0及bounded_sequence_observed结果原样保存，它只覆盖当时实现的断言，漏了累计上限核对。此为验收驱动/计划计数缺陷，不是产品性能结论。先记录失败，再退出冻结补累计预算前置；不将上限改为8追认、不自动重跑真实助手。超出的是一次本任务自身线程枚举，没有读取他人进程或业务数据。

原10%/40/49、持久化1/1/1/双写ON/fsync/组延迟0及436/434缺口保持，真实probe安装/触发0，模型/数据库/快照0，容器已精确清理。后续定向离线修复和证据见追加记录。

## 实现、范围与作用域关联

新增tests/ag06_performance/owned_lifecycle.py及tests/test_ag06_owned_lifecycle.py；原owned_target.py、preinstall.py和业务入口均未改。读取器只读当前/proc/self/maps/stat及当前线程集合，按设备主次号/inode而非路径解析目标映射；maps 8MiB/stat64KiB上限、完整EOF及每行格式核对，截断/错误/空输入拒绝。解析所有行再筛选，不跳过损坏的非目标行。七状态严格时序、同PID/starttick/线程集合/inode、固定主映射地址、偏移0/r-xp/PAGE_SIZE及清理核对；有意加入的第二别名保留为负例，不由最终单映射掩盖。

associate_preinstall先核七状态，再直接调用原validate_preinstall；原ValueError原样传播，不创建替代账本。原436/434真实审计没有逐PID的新账本格式，实际返回ledger_version；这是格式和证据不足拒绝，不伪称已检查到每个消失PID的末态。原vanished=[5504,5510]及审计SHA 8f8abe8c5c5908d447d66ee8471ee90bf76693c408ac591bd01afa71d882bdcd保持。另有合成完整新账本中maps缺口的定向测试命中process_unproven；两类错误分开记录。

源码作用域依据沿E8KS固定Microsoft427645e3的trace_uprobe.c，__uprobe_perf_filter按event->hw.target->mm比较；原审查的注册mapper遍历仍适用。复用范围仅此源码事实，源文件未改，没有重新抓取或把源码当成运行实证。pid=self/cpu=-1/inherit=false请求仍不能证明全部注册副作用；本轮没有调用perf_event_open、注册或触发探针。真实探针作用域仍受阻，不把安装拒绝测试写成安装成功。

## 一次Linux实际结果

预登记镜像sha256:2ad8e103c135c4384e236598d3f79e14fd876191f0cc739fa1116dc3364880e6，单非root助手，无子进程、网络none/cap-drop ALL/no-new-privileges，只读root和/case，CPU0.5/128MiB/PID16；helper20秒、start30秒、其余Docker8秒、重试0。1个40字节新memfd、2个RX页映射（含负例别名），不执行内容。只读kernel notes确认build-id188d2a2794aa2492a43e3e31f49f52b480833e34；perf_event_paranoid=2、uprobe PMU type=9，仅元数据，不证明安装权限。

当前容器PID1/starttick740056（不是宿主PID或内核mm指针），设备0:1/inode8196，封印回读15，内容SHA710835faa298bcc7b54bb76d2c3d271d0c922e82558c6fcd70c2bd10c0652e09。七个状态记录：

|阶段|该inode当前自身映射数|关键结果|
|---|---|---|
|created|0|新inode已创建，尚未映射|
|sealed|0|内容封印后仍未映射|
|mapped|1|主映射r-xp/偏移0/4096字节|
|extra_mapping|2|一次别名令单映射检查抛mapping_not_single|
|alias_closed|1|主映射地址不变；负例不从日志删除|
|preinstall|1|原guard拒绝ledger_version，未调用探针接口|
|released|0|两个mmap均closed、原fd fstat=EBADF9|

13个命名检查为真；同名重复检查在JSON中只有最后记录，不将其数目当作实际syscall计数。七次maps和stat为代码路径与完整七记录相符；线程总读取8次的上限失败另列，不能被命名检查通过掩盖。自有CID5db92961d1ed983d407919219b47c3853351431349364ee64ff9de7a2d585ead删除退出0，inspect返回no such object，共5次Docker命令，无再次真实运行。

只证明此单线程助手的受控映射操作序列；离散/proc/self/maps观测不等于所有进程、共享mm、观察空窗和内核连续事件完备。新的inode不是旧MySQL目标，不能补旧审计；高权限宿主访问与所有别名路径不在本轮实证内。continuous_kernel_coverage/live_install_allowed始终false。

## 离线修复与按步骤验收

预算错误先写本独立报告和budget-failure.json，再退出r1冻结。新增validate_read_budget将原后端前置1次线程读取与观测逐项合计；7观测/7线程上限必须抛thread_read_budget，不修改冻结上限、不删除七状态。六次观测边界只用于单元测试，不能拿它替代真实计划。run_once_r2.py在任何Docker命令、attempt写入和真实资源创建前调用该函数；实际离线执行退出1且命中指定原因，Docker调用0。该驱动仍不能执行当前计划，这是正确的前置拒绝，不是r2真实复验已通过。

|步骤|状态|证据与适用范围|
|---|---|---|
|E8ML-00|范围已冻结；发现预算计数缺陷|frozen-plan.md不改，start.json记录HEAD/master/旧审计|
|E8ML-01|离线实现与修复通过|缺模块指定中文红断言red.json；预算缺函数红断言budget-red.json；最终新6方法|
|E8ML-02|精确隔离验证通过|r1共50方法、r2共51方法，均compileall退出0；source-freeze和isolated各r1/r2分别保存|
|E8ML-03|失败，不勾完成|七状态已取得且自有资源清理，但线程预算8>7；live-result/docker-records/预算失败记录保留|
|E8ML-04|拒绝关联验证通过，真实作用域受阻|原guard实际拒绝；saved-evidence-r2只离线核r1证据；安装/触发0|
|E8ML-05|文档与精确提交闭合|先独立报告再动态计划/M64/共享；提交和双master检查见检查点|

证据根C:/Users/caid0/.codex/worktrees/ag06-latency-resources/-Demo-master/.runtime/acceptance/ag06-latency-resources/ag06-08/owned-lifecycle-r1。隔离命令C:/Users/caid0/anaconda3/python.exe -X utf8 -m unittest tests.test_ag06_owned_lifecycle tests.test_ag06_owned_target tests.test_ag06_preinstall tests.test_ag06_isolation_window tests.test_ag06_proc_isolation tests.test_ag06_proc_handles -v；同Python -m compileall -q tests，cwd为case或case-r2。原依赖45方法在新组合内验证，不重跑无关业务全量/UI/APK。

真实命令同Python -X utf8 <证据根>/run_once.py；完整参数见docker-records.json。预算修复核查Python -I -S -B <证据根>/run_once_r2.py，指定拒绝退出1；未发Docker命令。r1真实性只适用于r1冻结源码；r2仅加预算前置，保留原解析/关联语义，使用保存的r1数据离线回放也明确标非真实复验。未覆盖原记录或另签旧金标。

## 五维结论与下一步

需求符合性：受控自有序列和原安装前守卫的关联已落地；完整映射隔离与真实探针作用域未完成，本轮上限项失败。代码质量：中文注释、严格边界、失败传播、额外映射和原缺口拒绝、累计预算保护；无新第三方依赖。实际运行：一次Linux有明确机制结果及明确预算失败；离线r2 51方法通过，预算前置正确拒绝。源码可构建：精确副本compileall通过，提交前再核索引字节。性能：未测、不达标声明，原阻塞保持。

下一步先审定下一轮累计读取预算和前置计数（本轮7次上限失败仍保留），再补所有mapper/共享mm与连续内核来源，最后验证安装/撤销实际范围。不能只增加计数预算就放行探针；旧账本及作用域证据仍是独立阻塞。没有自动重跑真实助手/采集/矩阵或付费；未合master，合并仍须当次明确同意。

提交前从Git索引导出13个相关源码/测试文件，规范化换行及AST逐项一致；其中仅tests/test_ag06_owned_lifecycle.py发生CRLF到LF转换，其余字节完全一致。index-case精确副本compileall退出0，51方法按相同源码语义/输入复用（index-verification.json）。20正式输入、旧audit摘要及双master未变。首次只读提交审计路径表达式TypeError发生在暂存前，随后严格字节比较遇换行转换；均为审计驱动问题，修正为记录换行差异并核AST后通过，没有重跑Linux或探针。
