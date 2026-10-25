# AG06 E8KS 内核观察源与实际安装作用域核查 r1

日期2026-10-25，开发起点fe607164d90f1b28419bfe26f182427a6b8b8ca9；单主Agent，未改产品/诊断模块及旧采集入口。按本轮冻结计划和运行目录硬上限核查，独立报告先写，再动态回写。本轮取得源码层安装范围和运行内核身份/配置的新证据；真实连续观察源、全局初始扫描、部署资格仍未通过。

## 结论先行

**不能把旧collector的PID输出过滤当作探针安装隔离。** 对应公开版本的tracefs注册分支传入NULL consumer filter；内核遍历该inode的合格VMA并安装软件断点，后续新映射也经过该链路。这是明确的设计限制，不是再扫一次PID就能修复的问题。原436/434的两个扫描缺口继续拒绝，不能因此删除扫描要求。

perf分支确有按目标mm过滤的实现，但它不是按单个PID独占：共享mm、fork继承已有断点和注册时对其他mapper取锁仍须纳入作用域。不能直接把实现切成perf后放行，也不声称已经实测其安全性。公开源码结论有精确提交和行号；本机配置、build-id另行取证，尚无该build-id与全部公开源码对应的二进制/构建证明，不能冒称完整本机内核等价。

## 运行身份与能力

唯一非root受限助手读取9项固定路径，退出0；7项可读、2项当前容器视图不存在。助手无网络、cap-drop ALL、只读、no-new-privileges、CPU0.5/128MiB/PID16，无子进程，不挂宿主proc/tracefs。没有注册或启用任何内核事件，精确CID删除退出0且不存在复核通过。

- release：6.6.87.2-microsoft-standard-WSL2；GNU build-id：188d2a2794aa2492a43e3e31f49f52b480833e34；编译器GCC11.2.0；运行版本记录的构建时间为2025-06-05。
- /proc/config.gz：压缩47620字节，解压212682字节，解压SHA256 bf98e8db30bd02405822e0b45e91266747c6fb30875c27fa98006b2ba3f85e59。UPROBES/UPROBE_EVENTS、KPROBES/KPROBE_EVENTS、PERF_EVENTS、BPF/BPF_SYSCALL/BPF_EVENTS/BPF_LSM、DEBUG_INFO_BTF、FTRACE/FTRACE_SYSCALLS、TRACEPOINTS及IKCONFIG相关15键均y。
- 公开固定提交的config SHA256为7593c6793c070f194bd7000b15f6bb81d01ed8ba5742807c246458b4596ecb05。仅把注释行“Linux/x86 6.6.87.1 Kernel Configuration”改为“.2”后全文SHA与运行config完全匹配；因此配置项一致，不能推导内核源码/二进制全部一致。对比只在离线副本中进行，未修改原配置或金标。
- BTF头24字节可读：magic60319(0xeb9f)/version1/header24/type3499500/string2551208；未读取完整类型，不宣称已验证hook签名。在线CPU为0—31；perf_event_paranoid和unprivileged_bpf_disabled均读到2，不以此推导具有实际attach权限。
- 两个available_events路径返回ENOENT；只能说受限容器未暴露tracefs，不能推导宿主不支持事件。未为取得清单挂载tracefs、提权或重复执行助手。

首次离线配置比较假定下载文件注释为“.2”，触发AssertionError；保存config-comparison-first-failure.json。按实际“.1”注释作一次反向转换后hash吻合；没有新增运行读取或覆盖失败。

## 固定源码与逐项证据

源码来自Microsoft发布对应的[固定提交427645e](https://github.com/microsoft/WSL2-Linux-Kernel/commit/427645e3db3a8896714f22a3d3fe0c3f7b317ad4)，共15文件、1210829字节，均取得并保存独立SHA256，无重试。先13份，另2份针对共享页写和setns缺口在剩余预算内预登记；原下载清单及扩展清单都保留。源文件没有运行或进入Git提交。

| 编号 | 已核查事实 | 固定源码依据 | 仍不能证明什么 |
|---|---|---|---|
| S01 | tracefs启用将NULL传入consumer.filter；无filter时判允许；按inode的VMA列表安装 | [trace_uprobe.c:1485](https://github.com/microsoft/WSL2-Linux-Kernel/blob/427645e3db3a8896714f22a3d3fe0c3f7b317ad4/kernel/trace/trace_uprobe.c#L1485)，1090—1101；[uprobes.c:882](https://github.com/microsoft/WSL2-Linux-Kernel/blob/427645e3db3a8896714f22a3d3fe0c3f7b317ad4/kernel/events/uprobes.c#L882)，975—1084 | 写common_pid过滤不约束此安装链；实例目录也不是进程隔离边界 |
| S02 | valid_vma用VM_MAYEXEC等条件；install_breakpoint调用set_swbp；uprobe_mmap处理未来映射 | uprobes.c:120—127、906—928、1373—1405 | 不能只查当前r-x映射，更不能仅凭输出无他人事件推断其未受断点影响 |
| S03 | perf以event->hw.target->mm匹配；继承可保留已安装断点；注册对枚举mapper先mmap_write_lock后filter | trace_uprobe.c:1233—1246、1277—1295；uprobes.c:1051—1088、1582—1588 | 按mm不是PID；无新断点不等于注册不触及其他mapper，开销与撤销未实测 |
| S04 | 标准fork事件持有父子task指针但格式只输出comm/pid；CLONE_VM共享mm，否则dup_mm；fork成功后发事件，exec成功末段发事件 | [sched.h:372](https://github.com/microsoft/WSL2-Linux-Kernel/blob/427645e3db3a8896714f22a3d3fe0c3f7b317ad4/include/trace/events/sched.h#L372)、400；fork.c:1732—1746、2913—2923；exec.c:1838—1842 | 普通打印记录缺启动代次、mm身份、完整映射与继承类别；有事件名不等于证据足够 |
| S05 | mmap完成路径含perf_event_mmap/uprobe_mmap；mremap有独立成功/失败分支；fork复制不依赖mmap syscall | [mmap.c:2857](https://github.com/microsoft/WSL2-Linux-Kernel/blob/427645e3db3a8896714f22a3d3fe0c3f7b317ad4/mm/mmap.c#L2857)；mremap.c:915—944；fork.c:661—667 | 只采sys_enter或sys_exit_mmap不足；需绑定内核file/inode、mm、范围与结果，错误返回不能作成功变更 |
| S06 | vfs_write仅一条文件写路径；共享页写走page_mkwrite/dirty fault路径 | [read_write.c:564](https://github.com/microsoft/WSL2-Linux-Kernel/blob/427645e3db3a8896714f22a3d3fe0c3f7b317ad4/fs/read_write.c#L564)；[memory.c:2972](https://github.com/microsoft/WSL2-Linux-Kernel/blob/427645e3db3a8896714f22a3d3fe0c3f7b317ad4/mm/memory.c#L2972)、3292、4672 | 捕获write或一次page_mkwrite不能证明整个窗口没有后续可写页内存修改；还缺截断/替换/既存写映射等闭合 |
| S07 | setns在校验成功后commit_nsset并发perf namespace通知；mount复制和多类mount操作分别存在 | [nsproxy.c:546](https://github.com/microsoft/WSL2-Linux-Kernel/blob/427645e3db3a8896714f22a3d3fe0c3f7b317ad4/kernel/nsproxy.c#L546)；namespace.c:3763—3795、3880、3948、4077、4185、4653 | 仅观察setns不覆盖clone/unshare及mount/新mount API，不证明根proc视图连续有效 |
| S08 | ring buffer保存overrun、commit_overrun、dropped_events三种每CPU计数 | [ring_buffer.c:510](https://github.com/microsoft/WSL2-Linux-Kernel/blob/427645e3db3a8896714f22a3d3fe0c3f7b317ad4/kernel/trace/ring_buffer.c#L510)，2761—2793、4256—4319 | 全局打印lost0/用户态seq不能替代逐CPU计数及覆盖边界，buffer无损也不能证明hook语义无遗漏 |

本任务旧collector文件SHA与原冻结保持一致。其141—153行仅启用fsync/fdatasync/close及调度，163—167行给MySQL函数探针设common_pid输出filter后enable；没有连续生命周期/映射/内容/namespace生产者。因此不能把现有COMMIT日志重新解释为新全窗隔离证据。精确源片段、文件SHA及URL已保存source-findings.json，8条结论均标runtime_probe_validated=false。

## 验收证据选择

| 步骤/内容 | 本轮新运行/复用/未运行 | 版本与结果 | 边界 |
|---|---|---|---|
| E8KS-00 | 新核查；旧436/434失败原件限定引用 | 原20规格/阈值/夹具和collector摘要一致；旧两个vanished5504/5510保留 | 不补扫、不裁剪、不重判 |
| E8KS-01 | 新源码核查 | 固定提交15/15下载、8条引用完整，源文件≤1MiB/总≤6MiB，最大15请求耗尽 | 对应公开源码，不宣称运行内核二进制已等价 |
| E8KS-02 | 新Linux零业务核查 | freeze/runtime结果完整命令；docker start退出0；9路径7可读2当前视图不可用；清理通过 | 身份及能力证据，未attach，两个缺项不写通过 |
| E8KS-03 | 新覆盖与作用域审查 | 原tracefs的PID安装隔离假设被源码否定；四通道/传输仍无全覆盖实证 | source层完成，真实producer和部署资格受阻 |
| Linux句柄7项/旧离线31项 | 本轮未重跑 | 原结果仅作为历史能力背景，非本轮新增分母 | 本轮没有适配器改动，不重复无关测试 |
| 正式业务/性能/安全/UI | 未运行 | 新模型/DB/快照/全局扫描/trace写入0 | 不是通过或不适用，仍按原必需计划闭合 |

证据根 `.runtime/acceptance/ag06-latency-resources/ag06-08/kernel-scope-audit-r1/`：preregistered.json、source-freeze.json、source-extension-preregistered.json、source-manifest-complete.json、source-findings.json、runtime-freeze.json、runtime-facts.json、runtime-result.json、config-comparison*.json、evidence-audit.json和frozen-plan.md。实际命令为固定镜像上的`python -I -S -B /case/read_kernel.py`；不将该脚本接入采集入口。

## 决策及下一步

本轮没有足以证明安全部署的证据，部署保持关闭。保留两条明确门控：第一，任何新目标仍须严格完整初始账本，原缺口不能由本次配置/源码核查补回；第二，安装作用域与连续来源必须分别闭合。不要把修订窗口JSON、更多PID扫描、切换perf或扩大采样当作已经解决。

后续最小信息增量为：基于已获得build-id核对对应构建/调试元数据，并读取完整BTF以核对候选hook的实际类型和对象字段；同时离线确定能在安装前保证私有inode无外部mapper/共享mm的机制，含生命周期和文件不可变保证。只读type/构建核对可以先行，私有机制或新attach验证须先形成具备停止条件的具体实现，不直接部署全局回调，不改现有WSL。不声称这两步完成即可取消严格扫描或原性能门槛。

五维结论：本轮有界核查需求完成，源引用/摘要可审阅；无产品补丁；实际一次助手完成及清理，部分能力视图仍缺；文档变更不触发项目构建，既有同源构建未重新宣称；性能未测，原快照10%及40/49失败保持。420分配/390实际/80未分配、历史1710不变；不自动采集/整轮/付费，夜间heartbeat不恢复，未合master，合并仍须当次明确同意。
