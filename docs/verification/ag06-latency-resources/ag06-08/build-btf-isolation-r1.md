# AG06-08 E8BT 构建、完整 BTF 与安装前隔离核查 r1

2026-10-25，由同一主Agent在codex/ag06-latency-resources执行，起点556c050f14e932b4a4af05b8eecda8a00626c7b3；起始无已跟踪改动。Agent master为81dbbdd6bc479cb5b098abc7e24d6b710306563f，Phone master为1dd17b02cfc35082e93fbfc31b0ef84ddd547e90。本轮仅提交5份AG06文档，运行分析器留在忽略目录；产品、既有驱动和冻结标准未修改。

## 实际结论

本机已安装内核能够和运行内核建立二进制资料绑定：从C:/Program Files/WSL/tools/kernel的gzip偏移17100离线解出62006104字节ELF，GNU build-id为188d2a2794aa2492a43e3e31f49f52b480833e34，与运行内核完全一致；424字节notes和6050732字节完整BTF也分别逐字节相同。安装文件SHA256为7fe3edb5b5dd2435545f611607b1c80e0cbc0e92b83e0cc0a25c07dc7d5ecddd；ELF为363b355389a02803e27884023670c4a0f0d2f584f946b48ba87c3633a6cf025a；BTF为7a56bbf53f875fcf5c09d907b178bf15e6ee77748289532a85435e74222fa00a。第一压缩候选已成功，未尝试第二候选，未执行解出的二进制。

完整BTF解析135846条类型，校验类型/字符串边界、全部类型引用及FUNC到FUNC_PROTO引用；24个候选名称中18个具备原型。uprobe_register是(inode*, loff_t, uprobe_consumer*)，register_for_each_vma是(uprobe*, uprobe_consumer*)，uprobe_mmap是(vm_area_struct*)，copy_process包含kernel_clone_args*。实际原型/类型ID与位偏移在isolated/btf-analysis.json，不把源码参数猜测当作运行类型。

6个候选名称没有FUNC条目：install_breakpoint、copy_mm、dup_mm、exec_mmap、memfd_add_seals、commit_nsset。只能判定不能通过这些名称直接取得本次BTF函数原型；不能从缺条目推断路径不存在，也不能未经验证自行猜测内联、地址或替代挂点。本ELF没有.symtab和.debug_*节，尚无该build-id的完整DWARF/构建清单，也未证明公开源码与机器代码逐条等价。

首轮对象查询只查直接成员，误把匿名嵌套中的mm/VMA字段列为缺失；另把trace_buffer字段写为buffer。首轮结果btf-analysis-first-direct-fields.json保留。r2递归匿名结构/联合并保留累积位偏移和类型路径，且按实际名字buffers核查。11类对象的所选字段均找到，包括task/mm/VMA/inode/consumer、clone flags、namespace和ring_buffer_per_cpu的overrun/commit_overrun/dropped_events。它们只证明字段布局存在，未证明事件完整性或每CPU计数已经读取。

## 构建资料范围

固定公开Microsoft源码提交427645e3db3a8896714f22a3d3fe0c3f7b317ad4。新6次小文本HTTP读取均成功：btf.h、memfd.c、README符号链接文本与其README.md目标、内核release元数据、WSL2.5.9 release元数据；没有下载发行安装包、模块盘或重建内核。内核release资产列表为空；WSL2.5.9列出3个安装包，没有单列带build-id的调试产物。官方README提供通用构建步骤，不能代替本机构建清单。本轮已用实际安装ELF补齐身份和BTF绑定，未把“未找到公开调试包”表述为不存在。

官方依据：[固定源码BTF定义](https://github.com/microsoft/WSL2-Linux-Kernel/blob/427645e3db3a8896714f22a3d3fe0c3f7b317ad4/include/uapi/linux/btf.h)、[固定源码构建说明](https://github.com/microsoft/WSL2-Linux-Kernel/blob/427645e3db3a8896714f22a3d3fe0c3f7b317ad4/README.md)、[WSL2.5.9发行说明](https://github.com/microsoft/WSL/releases/tag/2.5.9)。源字节/摘要/URL保存在sources.json与source-sixth-request.json。

## 安装前隔离审查

| 条件 | 现有证据 | 本轮判断 |
|---|---|---|
| 新inode与固定二进制 | 旧setup_private.py复制到新卷、核SHA、目标只读挂载 | 证明旧轮指定文件来源；旧目标已清理，不能绑定新目标，也不能证明所有别名和未来mapper |
| 内容不可变 | 旧目标挂载readonly；复制时chmod755 | 挂载级只读/权限不是inode全局不可变保证；未证明其他挂载/写句柄/既有可写共享映射被阻断 |
| 所有mapper及共享mm | 旧436枚举/434扫描、两PID消失；新BTF具备mm/clone字段 | 严格账本仍缺2个PID，不能回填或补扫至通过；类型不能代替瞬生瞬灭/CLONE_VM/继承/exec全窗口证据 |
| 安装作用域 | 复用E8KS S01—S03：tracefs按inode匹配VMA，输出PID过滤不约束安装；perf按mm且遍历/锁在过滤前 | 禁止用过滤或改perf直接解锁；需要安装之前的排他保证和准确生命周期 |
| 文件封印候选 | memfd.c157—231明确封印作用于底层inode；F_SEAL_WRITE先mapping_deny_writable并等待pin，封印不可减 | 只支持匿名tmpfs/hugetlbfs等对应文件，不能给现有普通卷直接套用；封印防写不阻止他人只读/执行映射，不等于mm隔离 |

[memfd固定源码](https://github.com/microsoft/WSL2-Linux-Kernel/blob/427645e3db3a8896714f22a3d3fe0c3f7b317ad4/mm/memfd.c)给出了可用于后续隔离设计的文件内容保证，但本轮没有创建memfd、变更mysqld启动方式或部署探针。原setup_private/capture_root_mount/collector只作静态读取，未执行。旧挂载标志、inode与PID均保持历史属性，不能拿来证明下一轮当前状态。

下一步应先针对“新目标从创建到安装的inode访问控制、写封印或等效不可变条件、mapper/mm生命周期”建立可执行的零业务构造与失败守卫；同时明确18个已知原型中实际采用哪些挂点、六个缺原型路径怎样覆盖，按成功路径/返回状态/所有CPU传输闭合。若只能提供事后过滤或不完整扫描，继续拒绝安装。不得因资料准备完成自动创建MySQL、部署探针或重启采集；未更改严格扫描规则或批准替代证明。

## 运行与验收证据

证据根：C:/Users/caid0/.codex/worktrees/ag06-latency-resources/-Demo-master/.runtime/acceptance/ag06-latency-resources/ag06-08/build-btf-isolation-r1。

|步骤|选择|实际证据/结果|
|---|---|---|
|E8BT-00|本轮新核对|preregistered、frozen-plan、runtime-freeze、analysis-freeze；20项正式输入和7项既有源码/测试摘要保持，双master未变|
|E8BT-01|本轮新离线分析与资料读取|installed-artifact.json及ELF/notes/BTF；6请求；二进制身份绑定完成，完整构建清单/DWARF缺失单列|
|E8BT-02|本轮1次Linux助手＋离线验证|run_once.py：create/start退出0；非root、无网络、只读、cap-dropALL、CPU0.5/128MiB/PID16；读取完整BTF一次和前后notes，输出8068354字节；rm退出0，inspect精确CID不存在，cleanup_verified=true|
|E8BT-02解析|本轮精确隔离副本|python -I -B isolated/analyze_btf_r2.py退出0；1正常夹具、4指定坏证据拒绝、2匿名偏移断言；全部真实BTF结构解析。第一次字段查询误差保留，未重跑Linux助手|
|E8BT-03|源码及既有驱动范围审查|旧源码8条引用仅复用已固定字节；新memfd源码与实际BTF字段补充。安装前排他/全窗口连续来源仍受阻，不登记为隔离通过|
|E8BT-04|本轮文档闭合|先本独立报告，再动态计划与实验M61；共享专属文档同步，总实验仅追加；精确提交见检查点|

原E8KS版本556c050的源码引用、E8PW版本be09595的31方法证据仅按原范围复用，7文件摘要不变；本轮没有修改它们，不重复旧单测或扩大为真实来源通过。产品代码没有增量，本次文档范围不触发业务构建、APK/UI或模型全量；完整AG06必需验收仍保留。

五维结论：本次核查需求按范围完成，但真实隔离/完整构建资料存在上述缺证；分析质量保留首轮误差并有拒绝坏输入验证；实际运行仅1次零业务助手且清理成功；分析器精确隔离运行退出0，产品无变化；性能未复测、原10%失败保持，无产品性能补丁。历史40/49失败和原两PID扫描缺口不改判。模型/数据库/快照/全局扫描/探针注册/tracefs写入均0；分配420、实际390、未分配80及历史保存1710不变；持久化保证不降，不改他人服务，不自动整轮或付费矩阵，heartbeat保持暂停，未合master。
