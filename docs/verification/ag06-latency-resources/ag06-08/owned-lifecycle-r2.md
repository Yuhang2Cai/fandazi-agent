# AG06 E8MR 累计读取预算及有界零业务复验 r2

2026-10-25，同一主Agent，从0496e33ecff826ff853c1990338f3bb8eedac3f8继续codex/ag06-latency-resources。Agent master81dbbdd6bc479cb5b098abc7e24d6b710306563f、Phone master1dd17b02cfc35082e93fbfc31b0ef84ddd547e90保持。开工工作树干净；仅新增诊断计数模块/测试及AG06文档，没有产品改动或新增第三方依赖。

## 结论

本轮累计预算和自有受控生命周期复验通过：一次新Linux助手实际记录27次Python层open/listdir尝试，逐项等于冻结预算；七阶段映射数0/0/1/2/1/1/0、额外别名拒绝、原守卫拒绝与自有资源清理均满足预期。离线56方法、精确副本编译及独立短命进程audit接线测试通过。

完整映射隔离、连续内核来源和真实探针作用域仍未补齐，AG06未完成；probe安装/触发均0，live_install_allowed和continuous_kernel_coverage仍false。本轮通过不能转成安装许可或性能通过。

E8ML r1的线程8>7失败原样保留，新的8次上限仅适用于用户新授权的本轮，不用于追认旧轮。原436/434、vanished5504/5510及旧审计SHA8f8abe8c5c5908d447d66ee8471ee90bf76693c408ac591bd01afa71d882bdcd不改。原40/49及快照10%失败、20正式冻结输入全文和持久化1/1/1/双写ON/fsync/组延迟0保持。模型/DB/快照/全局扫描0，许可420/实际390/未分配80及历史1710保持。

## 新轮累计预算与执行计数

新增read_budget.ReadBudget保存八项固定分母，匹配路径和open/listdir操作，错误路径、写模式、超额或欠项均拒绝。consume在审计事件对应的OS操作之前执行，超额不交给OS；counts返回副本，finish要求逐项精确相等。install_self_audit必须显式不可逆同意，只在本任务短命Python助手安装，不触及常驻Agent或业务进程。

|资源|前置|观测/辅助|上限|实际Python审计计数|
|---|---:|---:|---:|---:|
|maps|0|7|7|7|
|stat|0|7|7|7|
|线程集合|1|7|8|8|
|status|1|0|1|1|
|kernel notes|0|1|1|1|
|perf_event_paranoid|0|1|1|1|
|uprobe type|0|1|1|1|
|旧审计输入|0|1|1|1|
|合计|2|25|27|27|

这里的计数单位是当前Python进程的文件打开/目录枚举尝试，不是read系统调用或内核追踪计数。真实Linux验证同时核对read_attempts与退出时计数一致，14个命名断言通过；重复同名条件在JSON只保留最后状态，不将14当作调用次数。动态库或原生调用绕过Python审计、其他进程、宿主特权及内核活动不在其覆盖内。没有把此计数器称为安全沙箱或内核连续来源。

## 离线开发与验证

缺模块测试首先命中指定断言“必须提供实际读取累计守卫”，退出1，red.json保留。首次实现使用os.O_ACCMODE，在Windows离线测试出现2个AttributeError；保留first-platform-failure.json，修为O_WRONLY|O_RDWR及相应创建/截断/追加标志后定向5方法通过。该失败发生在任何Linux运行之前，不计有效红断言。

新测试覆盖准确27、线程第9次拒绝且已用量不变、返回副本不可篡改、欠项与非法上限、未知proc/sys或路径变体、错误操作/写模式、不可逆安装显式选择。精确case副本新增5+原51=56方法通过，compileall退出0。原51作为实际组合依赖本轮亲跑，没有重跑业务/UI/APK。

另在一个短命Windows Python进程实际安装hook，使用sys.audit发送27个合成事件（实际文件读取0），第9个线程事件被指定read_budget_exhausted:threads拒绝，finish仍精确27。旧validate_read_budget的7线程配置仍抛thread_read_budget，新8线程配置通过；这是实际hook接线和离线预算验证，不是Linux观测。offline-hook.json记录命令结果，新的Linux驱动必须先核该结果及源文件冻结。

## 一次Linux受控序列

固定本机镜像sha256:2ad8e103c135c4384e236598d3f79e14fd876191f0cc739fa1116dc3364880e6，无拉取；网络none、用户65534、cap-drop ALL/no-new-privileges、只读root和/case、CPU0.5/128MiB/PID16，无宿主proc/tracefs/device/端口挂载。1助手、无子进程，1个40字节memfd、最多2个RX页映射，不执行内容；helper20秒、start30秒、其他Docker8秒，输出64KiB，重试0。五次Docker命令分别为image inspect/create/start/rm/确认不存在。

kernel build-id188d2a2794aa2492a43e3e31f49f52b480833e34与冻结相同；perf_event_paranoid2/uprobe type9只作元数据，不能推定权限。容器自身PID1/starttick849117，file[0,1,20480]（主号/次号/inode），封印15，内容SHA710835faa298bcc7b54bb76d2c3d271d0c922e82558c6fcd70c2bd10c0652e09。此PID不是宿主PID，也未取得内核mm指针。

七状态created/sealed/mapped/extra_mapping/alias_closed/preinstall/released映射数0/0/1/2/1/1/0；主映射地址、代次、权限r-xp、偏移0和页大小4096保持；第二别名触发mapping_not_single，记录保留，不用结束单映射掩盖中间状态。原guard在目标仍存活的preinstall阶段收到旧审计原字节，返回ledger_version；它说明旧汇总不具备新逐PID账本，不能伪造账本或声称已核清两个消失PID。另在离线测试中完整新账本的缺口仍命中process_unproven。

释放后目标映射0、两个mmap均closed、fd检查EBADF9。CID47a4ad14e90316ecc26398cca31ac5c7264e187f02ed7b831e7aed17bf553906删除退出0，inspect返回no such object。新轮运行退出0，无重复、无采集或付费矩阵；旧轮失败文件没有覆盖。

## 真实探针作用域证据矩阵

|要求|已有证据|判定|
|---|---|---|
|新自有inode封印和受控创建至释放操作|本轮七阶段、计数、身份及清理；E8OB原机制证据只按其范围复用|受控操作通过，不是全局连续隔离|
|所有mapper与共享mm在安装窗内排他|自身快照只能覆盖当前助手的离散时刻，无全部mapper/内核mm连续来源|未完成|
|fork/exec/namespace及未来映射全路径|原E8PI2缺原型矩阵仍存在，不能拿自身禁止派生替代全部路径观察|未完成|
|perf/uprobe真实注册范围|沿E8KS固定源码事实：按mm过滤且注册涉及mapper遍历；本轮没有安装接口调用|源码事实限定复用，运行范围未验证|
|逐VMA安装/触发/撤销及无旁及|没有实际探针动作，不能由pid=self/inherit=false准备参数推导|未运行，受前置阻塞|
|原扫描缺口|436/434及两vanished和原guard拒绝保留|仍受阻，不回填|

新的计数守卫解决了预算执行问题，没有产生内核可信排他租约或真实安装票据。下一步必须补内核层的映射约束/连续来源及真实安装作用域，不能继续重复本七状态程序来声称这些缺口已经闭合，也不能为了让perf成功扩大权限或改变他人环境。

## 按步骤证据与五维结论

证据根C:/Users/caid0/.codex/worktrees/ag06-latency-resources/-Demo-master/.runtime/acceptance/ag06-latency-resources/ag06-08/owned-lifecycle-r2。

|步骤|实际结果|证据|
|---|---|---|
|E8MR-00|新轮27次预算、原失败/标准身份冻结|frozen-plan.md、limits.json、start.json、preflight.json|
|E8MR-01|指定红→跨平台失败保留→修复定向5通过|red.json、first-platform-failure.json、green.json|
|E8MR-02|56组合/compileall及实际审计hook接线通过|isolated.json、source-freeze.json、offline-hook.json、runtime-freeze.json|
|E8MR-03|一次Linux受控序列及精确27计数通过，自有资源清理|live-result.json、docker-records.json、attempt.json|
|E8MR-04|报告证据已分类，真实probe作用域仍受阻|本报告作用域矩阵，安装/触发0|
|E8MR-05|先报告再动态计划/M65/共享与精确提交|共享/提交检查点|

测试命令C:/Users/caid0/anaconda3/python.exe -X utf8 -m unittest tests.test_ag06_read_budget tests.test_ag06_owned_lifecycle tests.test_ag06_owned_target tests.test_ag06_preinstall tests.test_ag06_isolation_window tests.test_ag06_proc_isolation tests.test_ag06_proc_handles -v，cwd为case；compileall -q tests同目录。接线测试同Python -I -S -B <case>/offline_hook.py；真实驱动同Python -X utf8 <证据根>/run_once.py，容器python -I -S -B /case/helper.py。完整参数/输出/退出码均留档。

需求符合性：本轮累计预算与受控复验完成；用户要求的完整映射隔离和真实作用域尚未全部完成。代码质量：中文说明、不可逆作用域明确、固定分母、超额前拒绝、欠项失败；新计数模块不改原守卫/产品。实际运行：56离线、一次Linux预算序列通过，真实probe未运行。源码可构建：精确副本编译通过，提交前核精确索引。适用性能：未测，原10%及40/49阻塞保持。未合master，合并仍须当次明确同意。

提交前精确Git索引导出15个相关源码/测试文件，规范化字节和AST均与验收副本一致；换行差异文件为tests/test_ag06_owned_lifecycle.py, tests/test_ag06_read_budget.py。索引副本compileall退出0；56方法按相同输入限定复用，不额外重跑，实际Linux使用的read_budget模块与索引字节相同（index-verification.json）。旧失败/旧审计摘要、20正式标准及双master保持。
