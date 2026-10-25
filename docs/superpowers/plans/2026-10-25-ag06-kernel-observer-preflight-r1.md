# AG06 E8KO 内核连续来源、全部映射者与探针作用域验证 r1

起点：Agent `2f95f4b8fead352b6bcdde3efec91653d5265594`，master `81dbbdd6bc479cb5b098abc7e24d6b710306563f`；Phone master `1dd17b02cfc35082e93fbfc31b0ef84ddd547e90`。同一主 Agent 延续现有工作树，开始时无未提交改动。用户授权先明确有界零业务方案，再按步骤执行。本轮不再运行 E8MR 七状态、旧扫描或真实快照。

## 要回答的问题与证据顺序

当前已证明的是封印、自有进程限制和离散映射序列；尚未证明连续内核来源、全部映射者集合和实际探针安装范围。这三个结论不可互相替代，也不可通过新增 JSON 布尔字段获得。

|层级|必须取得的证据|不能作为替代的已有材料|
|---|---|---|
|A：观察接口实际可用性|当前受限 Linux 助手实际申请内核接口的返回值、errno、参数、资源释放；权限失败即停止依赖步骤|BTF 类型存在、PMU type、Windows 管理员身份|
|B：连续来源及全部映射者|来源先于新 inode 创建启动；有稳定 task 代次/mm/设备 inode/VMA、创建/共享 mm/复制映射/exec/退出/命名空间与 fd 别名转移覆盖；每 CPU 序号和损失、开始结束屏障；首次集合与持续增量在同一同步协议内闭合|七状态 self maps、Python audit hook、436/434 残缺旧扫描、只记录 fork/exec|
|C：真实安装与撤销作用域|观察源、全 mapper 集合与排他控制共同覆盖安装前后；实际注册、逐 VMA 安装/拒绝、后续 mmap、撤销及故障清理记录；目标代次/mm/inode/偏移绑定；不能读取或修改他人映射|输出 PID 过滤、函数原型存在、perf 的 mm 谓词、仅注册函数返回成功|

B 的覆盖方式沿用 E8PI2 六条缺失原型路径矩阵，不重新做符号查询。每条外围替代必须有实际输入/返回/前后状态与损失证据，不能因外围返回成功就推导内部全覆盖。`install_breakpoint` 等无完整原型不猜地址。多个 CPU 的时间戳本身不是全序；必须由对象代次、源序号和同步屏障建立可核验关联。

来源的部署也有作用域要求：内核全局挂点上“先运行回调、再按 PID 丢弃输出”仍会触及其他任务执行路径，不能宣称只作用自有目标。当前无既有受信持续来源可直接复用；本轮不安装全局 kprobe/fentry/tracefs 事件。若 A 不通过，B/C 标记受阻；若 A 通过，也只获得接口可用性，不自动产生来源或安装许可。需要先证明任务局部来源覆盖所有别名路径，或另行准备与共享工作负载隔离的诊断内核；后者仅验证机制，不替换原性能环境或门槛。

## 本轮真实动作硬上限

本轮仅执行 A 的最小申请核查。两个接口分别对应 perf 和 BPF 候选，均不挂接来源、不采集事件：

1. `perf_event_open` 一次：`PERF_TYPE_SOFTWARE / PERF_COUNT_SW_DUMMY`，当前线程 `pid=0`、`cpu=-1`、`group_fd=-1`、CLOEXEC、disabled=1、inherit=0、排除 kernel/hv。不 enable、不 ioctl、不 mmap/read perf 缓冲区。成功立即 close。
2. `BPF_PROG_LOAD` 一次：TRACEPOINT 类型，固定两条指令“返回 0”，GPL，最多 4096 字节 verifier 日志；只申请不 attach、不 pin、不建 map。成功立即 close。申请失败不会再换程序类型或权限重试。

两次相互独立；首个 EPERM/EACCES 不阻止核查另一个接口，但任意异常格式、环境不符或清理失败立即中止。EPERM 只证明本轮实际环境拒绝，不据此区分 seccomp、能力、LSM 或 sysctl 的具体责任，也不推断内核不支持。EINVAL/E2BIG 等必须按参数/兼容性失败记录，不能包装成权限结论。

累计受监控读取包含前置：`/proc/self/status` 一次（64KiB）、`/sys/kernel/notes` 一次（4096 字节）、`perf_event_paranoid` 一次（64 字节）、`unprivileged_bpf_disabled` 一次（64 字节），共 4 次 open/read；每个最多请求界限+1以识别超限。不读 maps/stat/task，不枚举任何他人 PID。Python/动态链接器必要的冻结程序加载不混计为上述观测读取，也不把此计数描述成内核全局读审计。

仅一个新容器、一个助手、零子进程/目标 inode/RX 映射/探针/事件触发/数据库/模型/快照。镜像固定本地 `sha256:2ad8e103c135c4384e236598d3f79e14fd876191f0cc739fa1116dc3364880e6`；network none、用户65534、cap-drop ALL、no-new-privileges、默认 seccomp、只读 root/case、CPU0.5/内存128MiB/pids16。不得添加能力、使用 privileged/unconfined、挂载宿主 proc/tracefs 或修改 sysctl。核对 UID65534、CapEff/CapPrm/CapBnd=0、NoNewPrivs=1、Seccomp=2、Linux x86_64 和固定 notes 摘要后才申请接口。

Docker image inspect/create/start/rm/确认不存在各最多一次，共5命令；助手10秒/start20秒/其余8秒；结果输出64KiB；一次尝试标记，重试0。最多2个临时内核 fd，逐次关闭，清理精确自有CID。读取权限或镜像前置失败也不换环境自动重试。

## 步骤、验收和停止条件

|编号|动作|通过条件与证据|
|---|---|---|
|E8KO-00|冻结方案和现有事实|原20冻结输入及旧失败摘要、双master、源码HEAD登记；A/B/C关系和硬上限完整|
|E8KO-01|定向离线驱动验证|先指定缺模块断言，再验证ABI固定参数、前置不符零调用、独立接口失败分类、成功关闭及关闭失败中止；不重跑七状态|
|E8KO-02|一次受限Linux接口核查|四次读取不超限，最多两次申请，实际结果/errno与关闭记录可追溯，唯一自有容器清理；“核查执行完”与“接口可用”分开|
|E8KO-03|连续来源与全部mapper|只有真实连续来源、无损屏障和全部别名/代次闭合才通过；A失败或作用域未证明即受阻，不继续构造假账本|
|E8KO-04|真实逐VMA安装/撤销|03通过且安装前守卫绑定实际来源后才可另行冻结具体挂点、事件和清理预算；本轮部署上限0，明确未运行|
|E8KO-05|报告、共享、精确提交|独立报告先写，退出冻结再回写动态计划及实验M66；精确源码隔离编译/定向测试；不合master|

证据目录 `.runtime/acceptance/ag06-latency-resources/ag06-08/kernel-observer-preflight-r1`。复用 E8KS 的安装语义、E8BT 固定 build-id/BTF、E8PI2 六路径矩阵及 E8MR 自有序列，仅限原范围，不声称本轮复跑。源码未改变故原有效事实不受本轮接口申请影响。

ABI 依据固定公开源码 [perf_event.h](https://github.com/microsoft/WSL2-Linux-Kernel/blob/427645e3db3a8896714f22a3d3fe0c3f7b317ad4/include/uapi/linux/perf_event.h) 与 [bpf.h](https://github.com/microsoft/WSL2-Linux-Kernel/blob/427645e3db3a8896714f22a3d3fe0c3f7b317ad4/include/uapi/linux/bpf.h)，只支持参数定义，不新增源码机器码等价结论。

历史 E8ML 8>7、原436/434及5504/5510扫描缺口保持；原40/49与快照10%失败、持久化1/1/1、双写ON、fsync、组延迟0保持。无业务源码修复、无矩阵或付费运行；420分配/390实际/80未分配及历史1710保持。完整AG06仍未完成，合入master当次另问。


## E8KO 内核观察接口前置：两接口拒绝，连续隔离仍受阻（2026-10-25）

起点2f95f4b；本轮先固定三层证据顺序：接口实际可用性→连续来源及全部mapper→真实逐VMA安装/撤销。新方案2026-10-25-ag06-kernel-observer-preflight-r1.md，独立报告kernel-observer-preflight-r1.md已先写。本轮不再运行七状态或旧扫描。

E8KO-00/01完成：20原标准与旧失败摘要保持，新增固定参数观察接口前置及4定向测试；指定缺模块红后，精确隔离副本4测试与compileall通过。E8KO-02一次受限Linux执行完成，但接口可用性受阻：当前线程disabled perf DUMMY与不附着TRACEPOINT BPF加载均返回-1/EPERM1；不是内核不支持的结论，也未分离seccomp/能力/LSM/sysctl责任。前置读取4次、系统申请2次，内核notes一致，cap全0/NNP1/seccomp2/perf策略2/BPF策略2。唯一自有容器已删除并确认不存在，5Docker命令，重试0；没有得到fd、安装探针、触发事件或创建目标映射。

E8KO-03连续来源/全部mapper仍受阻，04真实安装未运行。不能用申请测试、self maps或输出PID过滤填补缺失证据。下一实质前置是能提供作用域证明的可用内核观察环境/受信来源；共享环境不自动增加权限或安装全局回调。专属诊断内核仅为待准备的机制验证路径，未创建或分配预算，不能替代原性能环境或免除迁回真实目标的隔离证明。无新条件不重复本轮测试。

模型/DB/快照/全局扫描/探针附着0；原E8ML8>7、436/434两PID缺口、40/49和快照10%失败保持，持久化1/1/1/双写ON/fsync/组延迟0不变，420/390/80及历史1710不变。未自动复采、整轮或付费矩阵，不影响他人服务，未合master。报告docs/verification/ag06-latency-resources/ag06-08/kernel-observer-preflight-r1.md；整体AG06仍未完成，合master当次另问。
