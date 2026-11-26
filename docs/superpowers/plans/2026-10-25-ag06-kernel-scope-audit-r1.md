# AG06 E8KS 内核来源与探针作用域有界核查 r1

单主Agent，从fe607164继续，工作树起始干净。沿E8LP来源/部署缺口，不重做Linux句柄实验或扫描。按AGENTS.md及项目级验收流程执行；原10%门槛、40/49失败及持久化1/1/1、双写ON、fsync/组延迟0不变。

## 硬上限与通过含义

源码核查固定Microsoft公开提交427645e3db3a8896714f22a3d3fe0c3f7b317ad4（linux-msft-wsl-6.6.87.2），预登记13文件、最多15请求、单请求10秒/重试0、单文件1MiB/总6MiB。不运行下载源码。运行侧仅1个一次性非root受限助手、无子进程，读取9个固定内核身份/能力文件，输出/读取总2MiB内；助手20秒/外层30秒/重试0。网络none、只读root与脚本挂载、cap-drop ALL、no-new-privileges、CPU0.5/128MiB/PID16；不挂宿主proc/tracefs，不以提权重试来掩盖不可见。

固定读取：/proc/version、/sys/kernel/notes、/proc/config.gz、/sys/kernel/btf/vmlinux（仅24字节头）、/sys/devices/system/cpu/online、/sys/kernel/tracing/available_events、/sys/kernel/debug/tracing/available_events、/proc/sys/kernel/perf_event_paranoid、/proc/sys/kernel/unprivileged_bpf_disabled。每项读取失败保存errno，只能说明当前视图不可读，不能判定宿主无能力。config压缩输入≤256KiB、解压≤1MiB；notes≤256KiB；其余小文件/事件清单各≤64KiB；BTF只读头不宣称完整类型验证。

本轮业务/数据库/模型/快照/全局PID扫描/探针注册/tracefs写入均0。不新建MySQL、不安装BPF或探针、不改他人资源。读取身份不是完整运行来源证明；来源结论必须分为对应公开源码、当前内核能力、实际部署验证三层。

| 步骤 | 动作 | 通过条件与证据 |
|---|---|---|
| E8KS-00 | 原失败/冻结/旧collector引用审查，冻结本轮范围 | 原规格/输入不改；旧436/434及vanished保留；preregistered、source-freeze及本计划 |
| E8KS-01 | 固定公开提交源码链核查 | 源码摘要/URL/行号可回溯；明确tracefs安装和输出过滤差别；不声称与本机构建二进制已等价 |
| E8KS-02 | 一次只读内核身份能力助手 | 保存版本、GNU build-id、可读config及相关键、BTF头/可见范围、能力读失败；自有容器清理。结果缺项记缺证，不增权重跑 |
| E8KS-03 | 观察源覆盖/作用域结论与阻塞 | lifecycle、成功映射/继承/共享mm、内容、namespace、每CPU传输分别绑定源码证据与缺口；不以seq/lost自报或过滤代替真实来源 |
| E8KS-04 | 独立报告后回写计划/实验/共享/精确提交 | 只提交AG06文档；冻结20项保持；共享总实验仅追加；无master合并 |

对本次源码审查，不启动动态probe验证。若源代码已证明当前tracefs方式无法提供目标进程独占安装，则将其作为明确的方案阻塞，而不是继续用更多扫描尝试获得通过。替代机制仍须证明继承、所有mapper/共享mm以及安装时对他人影响，不能借此删除严格扫描要求。部署前缺证即保持关闭。

动态状态：00范围已固定；01—04待核查记录。实际结果以独立报告kernel-scope-audit-r1.md为准。

## 退出冻结后实际状态

00/01完成：原20输入/旧失败保持；固定源码15文件1210829字节、8条引用核查完成。02一次非root零业务助手完成：取得build-id、config15键、BTF头、CPU及权限配置，两个tracefs清单路径当前视图不可用；自有资源已清理。config首次方向假设错误保留，离线单注释变换后全文摘要吻合，无重复运行。03源码范围审查完成，实际内核来源/探针部署仍受阻：tracefs输出PID过滤不能限制安装，perf按mm且注册仍触及mapper锁。04独立报告先行，实施/共享同步与精确提交见检查点。未启动观察源、没有真实采样。
