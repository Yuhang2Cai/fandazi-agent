# AG06 Linux 零业务验证、观察源覆盖与部署边界 r1

> 由同一主 Agent 使用 executing-plans 顺序执行；不派子 Agent。本文是有界诊断准备计划，不修改正式验收规格，也不分配业务采样额度。

目标：先证明现有句柄适配器在 Linux 的实际行为，再把内核来源和部署隔离的缺口逐项绑定到可核查证据，禁止用离线协议通过解锁真实采集。

起点 be09595a2a128d59d9176832d038da4ee0d73952，既有 codex/ag06-latency-resources 工作树干净。Agent master 81dbbdd6、Phone master 1dd17b02。依据：AGENTS.md、docs/verification/acceptance-workflow.md、r3 主计划及 r4 恢复例外、E8PW 句柄/全窗计划；冻结规格全文不变。

## 范围与硬边界

本轮只新增本计划、独立报告、两份动态计划的进度段；临时有界验证驱动和证据位于 `.runtime/acceptance/ag06-latency-resources/ag06-08/linux-source-readiness-r1/`。三个既有模块 `proc_handles.py`、`proc_isolation.py`、`isolation_window.py` 不变。只把前者放入受限 Linux 助手；不导入应用、数据库、模型或采样驱动。

原快照10%门槛、40/49失败、持久化1/1/1、双写ON、fsync及组延迟0保持。模型/数据库/快照额度均0；不部署MySQL、uprobes、BPF或全局事件，不重跑旧采集/整轮/付费矩阵，不改他人容器、服务、WSL、电源或网络。历史分配420/实际390/未分配80、保存1710保持；旧未用20和5均不转本轮。Linux机制验证不计正式性能通过。

## E8LP-00 输入及环境前置（AV00/01/03）

- [x] 读取既有报告与冻结摘要；7份源码/测试及冻结计划8/8逐字节核对，旧20份正式规格/阈值/夹具摘要核对。核查旧436枚举/434完成及两个vanished原件，禁止回填。
- [x] 本轮仅2条Docker只读命令，各8秒、无重试：`docker info --format '{{.KernelVersion}}|{{.OSType}}|{{.Architecture}}|{{.NCPU}}|{{.ServerVersion}}'`；`docker image inspect sha256:2ad8e103c135c4384e236598d3f79e14fd876191f0cc739fa1116dc3364880e6 --format '{{.Id}}|{{.Os}}|{{.Architecture}}'`。不拉取、不构建、不查看环境变量。

通过条件：身份及旧冻结一致；已有镜像为linux/amd64。当前内核版本只是来源审查的输入，不能据此声称CONFIG、BTF、hook或根proc可见性通过。证据：preregistered.json、environment-prerequisites.json、evidence-audit.json。前置失败立即停止依赖步骤。

## E8LP-01 首次 Linux 自有进程验证（AV02/03/04）

与全局隔离分开：只读取助手自身和一个自有短命子进程的stat/maps，不调用enumerate_pids/collect_inventory，不枚举宿主PID，不证明全局唯一。使用已存在的上述镜像ID；显式入口python，源码副本只读挂载，容器根只读、network none、cap-drop ALL、no-new-privileges、非root65534、CPU0.5、内存128MiB、PID16、无端口/设备/宿主proc/特权。内存是本助手上限，不是宿主空闲内存门槛；实际OOM记失败，不扩容重试。

一次容器、一次助手、最多一个子进程；助手20秒、外层30秒，重试0。读取上限：每次stat64KiB、maps8MiB；正常maps最多2次，超限负例只读至2字节，整个助手读取预算小于17MiB；输出不含maps路径/命令行，仅设备/inode集合计数、身份相等布尔、errno及清理结果。临时源码/结果总上限2MiB。超时只停止按本轮CID确认的自有容器，不用名称通配，不处理他人进程。

- [x] 运行前把实际助手、模块副本、计划、命令、镜像ID和上限写入freeze-linux.json；不覆盖既有运行目录结果。
- [x] 一次脚本按顺序断言：自身前身份/maps完整EOF/后身份一致；自有子进程活着时同样一致；保留子进程目录fd并让它退出、wait回收后读取必须明确失败；关闭句柄再读须EBADF；maps_limit=1须EFBIG；错误根目录身份须拒绝；结束自有fd数量恢复。任一断言失败停止，不新建第二助手碰运气。
- [x] 保存退出码、全部断言结果、Python/内核版本、模块SHA、超时及自有资源清理结果。源码和此前isolated副本一致才限定复用旧31方法；Linux结果只覆盖上述真实调用，不宣称强制复现PID复用、访问其他权限对象、全局扫描或四类内核事件。

禁止用单进程测试结果把原消失2个PID判为无关。持有目录fd不阻止进程退出，也不保证maps在整个窗口不变。

## E8LP-02 内核观察源覆盖审查（AV00/03）

本轮完成契约和已有证据审查，不安装生产者。现有四通道JSON、来源摘要、用户态连续seq和自报lost=0，只证明格式；全部不能单独证明内核覆盖。真实源选型须以本机精确内核构建和对应源码为依据，不能把最新版文档当成本机构建证明。

| 证据通道 | 必须捕获的事实 | 候选核查位置/机制（未接入、未验证） | 本轮可核查结论及禁止替代 |
|---|---|---|---|
| lifecycle | 创建/退出/成功exec，PID启动身份、TGID/TID、mm关系；clone/fork继承及CLONE_VM | sched_process_fork/exec/exit与fork/exec实际成功路径；需关联共享mm | 旧fork/exit记录不覆盖全部继承/共享mm；只看进程名不成立 |
| mapping | 成功mmap、mremap、munmap、exec映射及继承；目标inode、偏移、区间与mm关联 | mm/mmap.c、mm/mremap.c、kernel/fork.c、fs/exec.c对应构建的完成路径 | sys_enter和返回地址不足；失败调用不能当成功映射；fd会关闭/复用，必须在内核取对象身份 |
| file_integrity | 目标inode的内容变化、既存可写共享映射、替换/别名/删除 | VFS写入/截断、共享映射脏化路径与目标不可写约束的组合 | 前后SHA相同不证明窗口无临时改变；只读bind不覆盖其他可写别名，不仅检查write syscall |
| namespace | 根proc可见域、目标挂载传播与namespace变更、PID视图转换 | namespace/mount实际路径及固定根视图证据 | 两端namespace号相同不覆盖中间变化；私有mount不自动代表全内核隔离 |
| transport | 上述源所有相关CPU及窗口、启停边界、原始丢失统计、解析拒绝、全记录归属 | 对应trace/perf/BPF传输的原生计数与CPU热插拔/缓冲边界 | 用户态自增seq不能发现源头漏报；每CPU丢失/范围未知即拒绝 |

源级合格证据必须包含：精确内核/build/config/BTF适用性、hook成功/失败语义、每条转换的来源覆盖映射、对象身份获取时点、继承和共享mm规则、CPU覆盖与丢失原件、启停时间包围，以及来源本身开销/作用域。本轮缺这些证据，kernel_source_verified继续false。不凭“看起来没事件”判全窗静止。

未来生产者的最小机制验证应另行冻结：仅自有夹具，固定12个语义场景各1次（成功/失败mmap、munmap、mremap、fork继承、CLONE_VM、成功/失败exec、写入、截断、共享映射写、namespace变化）；另4份纯离线坏证据（漏事件、CPU缺口、丢失、启停缺口）必须拒绝。成功syscall回执和实际映射末态作为独立真值，不能把事件源自身输出当金标。当前未完成生产者实现与扰动核查，因此这些场景不是执行许可，不启动它们或新增探针。

## E8LP-03 部署前不影响其他任务门控（AV00/01）

本轮只做设计审查。真实目标已清理，旧PID/inode/根映射证据均不能复用成新实例身份。不创建替代MySQL以凑前置通过。

| 顺序 | 必需证明 | 失败/缺证处理 |
|---|---|---|
| D1 资源归属 | 所有准备改变的容器/卷/文件/挂载/事件/缓冲精确清单，已有资源只读，删除只限本轮创建且身份一致的对象 | 不改共享trace控制/current_tracer/事件过滤/缓冲，不卸他人挂载 |
| D2 事前作用域 | 明确探针注册和断点安装的真正作用域，不能把输出PID过滤等价为不命中其他进程；观察器也须证明不会加载全局高开销回调 | 对固定inode的所有mapper影响未证就禁止注册；不能用“发现后停”代替事前隔离 |
| D3 对象及初始扫描 | 新目标精确身份/二进制/专属文件和可见域；严格逐PID完整账本，无vanished/权限/扫描缺口 | 一次失败即阻塞，不能改名单、补扫拼接、重试到通过；现有436/434仍失败 |
| D4 持续覆盖与身份保持 | 通过E8LP-02真实源证明，从扫描前覆盖到探针完全停用后；未覆盖继承/映射/内容/namespace任一条均失败 | 不将只读挂载、前后哈希或双枚举当替代证明 |
| D5 扰动及退出 | 有界CPU/内存/缓冲/时长和准确的自有清理路径，失联也能停止本任务；观察和被测链路开销分开 | 未完成扰动验证不推导版本性能差；不调整持久化或门槛 |

方案选择：继续保留严格扫描与全窗门控，不直接给旧tracefs入口增加过滤后上线。若研究按任务/mm绑定的观测方式，必须先证明内核实际安装范围、线程/子进程继承和撤销语义；目前没有该证明，不能假定它安全，更不能因此删除原扫描要求。若共享内核无法满足D2，保持不部署；改变运行环境或验收依据须单独具体方案，禁止重启/改配现有WSL。

## E8LP-04 报告与同步（AV07）

先独立报告 `docs/verification/ag06-latency-resources/ag06-08/linux-source-readiness-r1.md`，再回写本文及r3主实施、local-path-diagnosis动态计划。记录本轮新运行、旧31方法有限复用、真实源/部署未运行三类，核查冻结20项和精确文档差异。共享仅复制4份AG06专属文档，不提交共享仓他人改动。若执行Linux机制实验，在实验总台账仅追加新编号，分别保留双仓既有正文。

本轮完成条件：有界计划、前置身份、既有证据适用范围核查、Linux一次机制实测的实际结果和来源/部署缺口明确；不要求通过尚未实现的连续源。AG06整体不能勾完成，不触发采样许可，也不合master。

## 技术依据

Linux官方[proc说明](https://docs.kernel.org/filesystems/proc.html)规定打开旧PID的fd不会转向复用的新进程，但不阻止PID复用；据此设计退出负例。官方[uprobe接口](https://docs.kernel.org/trace/uprobetracer.html)以PATH/OFFSET定义探针；它不能单独提供本任务需要的部署无旁路影响证明。官方[ring buffer说明](https://docs.kernel.org/trace/ring-buffer-design.html)区分覆盖旧事件与丢弃新事件；两者均需原生丢失证据。本机精确实现覆盖仍须独立核查，文档不是运行结果。

## 退出冻结后的进度

E8LP-00通过：2条只读环境查询退出0，原8/8与20/20输入保持。E8LP-01首次Linux自有进程验证7/7通过，助手已清理；清理文本大小写误判原件保留，并用原始精确CID回执离线确认，没有重跑。E8LP-02/03覆盖清单及部署审查完成，真实源和部署资格仍未通过；E8LP-04独立报告先行，共享及精确提交记录见检查点。未勾选生产者/全窗/业务验收完成。原冻结版在linux-source-readiness-r1/frozen-plan.md。
