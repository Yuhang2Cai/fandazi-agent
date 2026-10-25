# AG06 E8KO 内核观察接口与连续隔离验收报告

日期：2026-10-25。主 Agent 按步骤验收。起点 `2f95f4b8fead352b6bcdde3efec91653d5265594`，对应[有界方案](../../../superpowers/plans/2026-10-25-ag06-kernel-observer-preflight-r1.md)。本轮只增加诊断前置模块/测试和文档，不改业务、已有排他后端或安装守卫。

**结论：离线驱动和一次有界前置核查执行完成；实际观察接口均被拒绝，连续内核来源、全部映射者与真实探针作用域仍受阻，AG06 未完成。** 驱动退出0仅表示两项申请及其记录完成，不表示观察权限或隔离验收通过。

## 步骤与实际结果

|步骤|状态|实际证据|
|---|---|---|
|E8KO-00|完成|双master与起点记录，20份原冻结输入摘要保持，旧失败4项摘要登记；A接口/B连续来源与mapper/C实际安装三层门控及上限先冻结|
|E8KO-01|完成|缺模块指定中文断言命中，首次红退出1；实现后4项定向测试退出0；精确隔离副本4项测试及compileall退出0，测试用替身调用，不访问内核|
|E8KO-02 执行|完成|唯一Linux助手4次读取、2次申请；返回与errno完整，自有容器删除并确认不存在；5条Docker命令、重试0|
|E8KO-02 接口可用性|受阻|perf_event_open与BPF_PROG_LOAD均返回-1/errno1，即EPERM；没有得到任何内核fd|
|E8KO-03|受阻、未运行|没有可用连续来源，更没有无损同步的全mapper账本；不以self maps/旧扫描/BTF替代|
|E8KO-04|未运行|前置未通过，本轮安装/触发上限0；不能声称真实安装仅触及自有VMA|
|E8KO-05|文档与提交闭合|本报告先写，退出冻结再回写动态计划及实验M66；精确索引检查与提交信息见本轮证据/后续检查点|

真实命令：`C:/Users/caid0/anaconda3/python.exe -X utf8 .runtime/acceptance/ag06-latency-resources/ag06-08/kernel-observer-preflight-r1/run_once.py`，退出0。唯一容器CID：`d4d8614b5dae9da8b8b263d75722463ec45f00ce8ad0838184a7c6791f45d7cc`。`docker rm -f <CID>`退出0，随后唯一一次inspect退出1并报告no such object。未启动常驻服务。

|接口|固定请求|返回|能得出的结论|
|---|---|---|---|
|perf|SOFTWARE/DUMMY、disabled、当前线程、cpu=-1、inherit=0、排除kernel/hv、CLOEXEC|fd=-1，errno=1|当前环境拒绝该申请；不是“支持且可以采集”|
|BPF|TRACEPOINT类型，两指令返回0、GPL，只加载不附着、不pin、不建map|fd=-1，errno=1，verifier日志为空|当前环境拒绝该加载；不能认定verifier已执行或原型/挂点可用|

环境实际为 Linux x86_64、uid65534、CapEff/CapPrm/CapBnd全0、NoNewPrivs=1、Seccomp=2；perf_event_paranoid=2、unprivileged_bpf_disabled=2。notes SHA256仍为`d6d44cecd0bf437bb482e17bb67fffc7c1cd7b3d41daad805fd1b6fc82be2179`，绑定既有build-id `188d2a2794aa2492a43e3e31f49f52b480833e34`。仅凭EPERM不能区分seccomp、能力、LSM或sysctl中的具体拒绝点；不通过增加权限反复尝试归因。

预算实际：status/notes/perf策略/BPF策略各打开一次=4，系统接口申请各一次=2，关闭fd0（均未获得），探针附着0、事件触发0、memfd/RX映射0、全局PID扫描0。没有调用原七状态程序。助手只读取当前状态和策略元数据，无业务导入、模型、数据库或快照。

## 证据选择与适用边界

本轮证据根目录：`C:/Users/caid0/.codex/worktrees/ag06-latency-resources/-Demo-master/.runtime/acceptance/ag06-latency-resources/ag06-08/kernel-observer-preflight-r1`。

|场景|新运行/复用/待运行|身份和输入|证据及理由|
|---|---|---|---|
|ABI参数、失败分类、资源关闭、环境前置|新运行|start.json与runtime-freeze.json固定源码；离线不依赖业务/服务|red.json、green.json、isolated.json；4测试覆盖当前新增模块，不重复原56项|
|受限Linux接口申请|新运行|同固定本地镜像、notes摘要、只读/无网络/无能力/默认seccomp|live-result.json、docker-records.json、attempt.json；实耗4/2，无重试|
|源码安装语义|限定复用|E8KS源文件与source-findings.json，原固定公开commit427645e3；本轮未改该材料|仅支持tracefs/perf安装涉及inode/VMA而非输出过滤即可隔离的判断；不能替代实际安装|
|build-id/BTF绑定与缺原型路径|限定复用|E8BT/E8PI2原文件，E8MR同notes身份；本轮未修改|只作内核身份和方案依赖，未重解析BTF、未重做符号/七状态|
|全部mapper与连续来源|待运行/受阻|目前无受信实时源和全覆盖同步协议|不能把新前置结果升级为此前缺失证据|
|真实逐VMA安装/撤销|未运行|需先完成上述隔离与来源条件|真实探针上限0，本轮无安装或事件证据|
|业务/UI/原性能矩阵|本轮不适用执行|产品源码、配置及原标准未变；本轮只改诊断前置|未运行，不计AG06整体通过，不替代原必需项|

计划引用的固定公开 [perf_event.h](https://github.com/microsoft/WSL2-Linux-Kernel/blob/427645e3db3a8896714f22a3d3fe0c3f7b317ad4/include/uapi/linux/perf_event.h) 与 [bpf.h](https://github.com/microsoft/WSL2-Linux-Kernel/blob/427645e3db3a8896714f22a3d3fe0c3f7b317ad4/include/uapi/linux/bpf.h) 用来核对ABI；未据此声明公开源码与实际机器码完整等价。

## 后续推进的具体前置

当前问题不是再增加几个self maps样本，也不是再写一个恒false的JSON守卫。继续B/C需要一个**既可取得所需内核观察接口、又能证明不触及其他任务**的执行环境或已有受信来源。Windows UAC已经批准不等于容器获得Linux perf/BPF能力。

不能直接在共享Docker/WSL内核上改privileged、seccomp、sysctl或安装全局挂点。PID过滤只限制输出也不能满足安装前的作用域要求。若保留现有共享环境，必须先提供任务局部来源对所有映射/别名路径的覆盖证明；当前无此证据，重复本轮申请没有信息增量。

可推进的替代是专属诊断内核/虚拟机：先核实资源独占和启动/清理范围，再在该内核控制全部任务、建立连续来源及全部mapper集合，最后用自有合成目标验证逐VMA安装和撤销。该环境尚未创建、未分配预算，不在本轮自动启动；只用于机制验证，不替换原快照性能环境、原10%门槛或旧失败。机制证据迁回实际MySQL前仍须对目标环境重新证明作用域与来源，不能直接拿隔离虚拟机通过结果放行共享目标。

## 五维结论与保留事项

- 需求符合性：按先方案、后离线、后一次有界核查执行；核心连续来源/全mapper/真实作用域尚未完成。
- 代码质量：新增模块与4测试有中文说明，固定调用参数、无导入副作用；清理错误传播，成功申请也不输出真实许可。
- 实际运行：本轮真实两接口均EPERM；无探针或业务副作用，自有容器已清理。
- 源码可构建性：隔离副本定向测试与compileall通过；精确拟提交索引验证记录于index-verification.json，不依赖业务工作区产物。
- 性能：本轮未做性能测量，不得判性能通过；原40/49与快照10%正式失败保留。

历史E8ML线程8>7、旧436/434及5504/5510缺口不回填；持久化1/1/1、双写ON、fsync、组延迟0不变。420分配/390实际/80未分配、历史1710保持。模型0、数据库0、快照0、整轮/付费矩阵0；未影响他人服务、未合master，合并仍须当次明确同意。
