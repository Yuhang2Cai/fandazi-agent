# AG06 E8MR 累计读取预算与有界零业务复验 r2

本轮依用户新授权明确下一轮预算后复验，同一主Agent，从0496e33继续已有工作树；不修改E8ML r1计划/失败记录。适用原AG06 r3/r4、E8PI2/E8OB和E8ML标准；原20冻结输入全文、40/49/10%性能失败、持久化1/1/1/双写ON/fsync/组延迟0和旧436/434/两vanished保持。不能把新轮预算追溯用于旧轮。

## 累计预算及计数单位

本轮硬上限为一次新Linux助手。文件open或目录listdir的尝试是计数单位，不宣称系统read syscall次数。失败尝试也计入；Python导入源码的受信只读文件不属于这些proc/内核观测，冻结输入旧审计单列。每个已知路径严格白名单匹配，其他/proc和/sys读取/枚举拒绝；不遍历他人PID。全轮读取计数必须与预期精确相等，超额在调用前抛错，欠项结束时拒绝。

|资源|后端前置|七状态或辅助|总上限|
|---|---:|---:|---:|
|/proc/self/maps|0|7|7|
|/proc/self/stat|0|7|7|
|/proc/self/task枚举|1|7|8|
|/proc/self/status|1|0|1|
|/sys/kernel/notes|0|1|1|
|perf_event_paranoid|0|1|1|
|uprobe PMU type|0|1|1|
|/case/old-audit.json|0|1|1|
|合计|2|25|27|

保持原单次maps8MiB/stat64KiB/notes4096/perf元数据64字节内容界限；实现可多请求1字节识别超限，但超限内容拒绝。status依原后端读取当前内核生成状态，计一次打开，不改其业务策略。不会把各模块重复读取漏掉。计数器是当前Python助手的审计事件来源，仅验证冻结Python调用路径，不是内核全局审计或反恶意沙箱；不能证明原生绕过、宿主或其他进程行为。

## 实现、测试与真实边界

新增tests/ag06_performance/read_budget.py及tests/test_ag06_read_budget.py。预算对象固定八路径/操作、整数上限；consume(event,args)仅对已知资源逐次递增，已达上限、错误访问模式、未知proc/sys路径或目录/文件操作错配拒绝；错误拒绝后不修改原实耗。finish要求各项达到准确预期。install_self_audit需要显式不可逆同意，只在一次性助手调用sys.addaudithook；不在常驻Agent/业务进程安装。

复用未改的owned_target/owned_lifecycle/preinstall代码，读取流程仍为七状态0/0/1/2/1/1/0，保留第二映射的指定拒绝。新驱动在任何Docker动作前用validate_read_budget核7观测与线程8，并冻结13个原源码测试依赖、新模块/测试和助手。助手所有相关导入先完成，再装审计hook，然后依原流程核kernel身份、元数据、原审计和自有目标。结束时输出逐资源attempt实际计数及finish；异常仍清理自有资源并判失败，不关闭审计hook后重试。

仅1容器/1助手/无子进程，1memfd≤4096字节、最多2RX映射、不执行内容；固定本机镜像sha256:2ad8e103c135c4384e236598d3f79e14fd876191f0cc739fa1116dc3364880e6，网络none、用户65534、cap-dropALL/no-new-privileges、只读root/case、CPU0.5/128MiB/PID16；无拉取/权限扩大/宿主proc或tracefs挂载。image inspect/create/start/rm/确认不存在各1次；重试0，helper20秒/start30秒/其余8秒，输出64KiB。内核build-id必须188d2a2794aa2492a43e3e31f49f52b480833e34。任何前置失败停止不重试。

原审计以原字节传入原guard，保留ledger_version拒绝及旧扫描缺口；新自有inode不能替代旧MySQL审计。真实探针安装/触发上限0：连续内核来源、全部mapper/mm及逐VMA安装范围仍未验证。本轮只增加实际预算执行证据和新轮受控序列，不能因读取预算修正就解锁探针；真实作用域表仍逐项标未运行或复用源码事实。模型/业务/DB/快照/采集矩阵均0，不影响其他任务，不自动重跑旧驱动。

## 按步骤执行

|编号|动作|通过条件及证据|
|---|---|---|
|E8MR-00|新轮预算、作用域冻结|上述27次及后端前置明确；原HEAD/master/20输入/旧失败摘要登记|
|E8MR-01|先写计数守卫反例再实现|缺模块指定断言；第9线程枚举在发生前拒绝、未知路径/错误操作/不完整次数/非法上限拒绝，准确27接受|
|E8MR-02|新驱动前置与精确隔离|旧7线程配置仍拒绝，新8配置满足累计；相关组合测试与隔离compileall通过；在离线进程实际测试audit hook而不读真实proc|
|E8MR-03|一次新Linux有界复验|七状态、别名拒绝、原guard拒绝、实际27计数精确相等、资源关闭和容器删除；失败无重试|
|E8MR-04|报告及作用域缺口|明确Python调用计数不等于内核连续源；真实probe安装未运行，旧缺口/失败不改判|
|E8MR-05|共享/精确提交|先独立报告后动态计划/实验M65/共享，原标准保持，合master当次另问|

新运行证据只写owned-lifecycle-r2，旧owned-lifecycle-r1不可覆盖。下一步真实作用域需要内核完整来源与排他机制，不用循环重复七状态试验制造通过。


## E8MR 新轮累计预算与有界零业务复验（2026-10-25）

起点0496e33，本轮27次预算计入后端前置：maps7/stat7/线程8/status1/notes1/perf元数据各1/旧输入1。新增ReadBudget按当前Python审计open/listdir实际尝试累计，超额在操作前拒绝、欠项结束拒绝；只作用当前一次性助手，不是内核连续源。原后端/lifecycle/preinstall未改。

E8MR-01/02：指定缺模块红断言保留；Windows O_ACCMODE缺失首次错误已修复，定向5及组合56测试/compileall通过；短命Python实际安装audit hook、发送合成事件（文件读取0），第9线程尝试被拒绝，旧7预算仍拒绝，新8预算通过。E8MR-03单次新Linux通过：27实际计数逐项精确匹配，七映射状态0/0/1/2/1/1/0、别名拒绝、原guard拒绝、资源关闭和容器精确删除均确认。无重复运行。

E8MR-04报告作用域矩阵已补齐，但完整mapper/共享mm/连续内核来源和真实逐VMA安装范围仍受阻，probe安装/触发0。下一步应补内核层约束及连续来源，不再重复七状态程序当作这些缺口的证明。旧E8ML线程8>7失败、436/434和两vanished、原40/49/10%及持久化1/1/1/双写ON/fsync/组延迟0均保持；新轮预算不追认旧轮。模型/DB/快照/全局扫描0，420/390/80及历史1710保持。先独立报告再回写共享，未合master。详见docs/verification/ag06-latency-resources/ag06-08/owned-lifecycle-r2.md；合并仍当次另问。
