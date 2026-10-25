# AG06 E8OB 自有目标后端与 Linux 零业务验证 r1

2026-10-25，同一主Agent。起点f8bd9502fc9c4faaee339726da502c6c7fc6ecdd，分支codex/ag06-latency-resources；Agent master81dbbdd6bc479cb5b098abc7e24d6b710306563f，Phone master1dd17b02cfc35082e93fbfc31b0ef84ddd547e90。开工前工作树干净。本轮仅新增诊断后端/测试及AG06文档，无产品代码、业务配置和依赖变更。

## 结论与边界

自有合成目标的创建前自身限制、封印、回读、映射和清理已实现并取得一次真实Linux证据。21个命名检查全部通过，45个离线组合测试及精确副本编译退出0。真实MySQL隔离、内核观察源完整性和探针安装范围未因此通过；后端凭据中的live_install_allowed恒false，既有preinstall协议及真实采集入口未接入或改动。

旧436枚举/434扫描、PID5504和5510消失的缺口原样保留；本轮不补扫、不回填。原40/49和快照10%正式失败保持；未运行性能复验，不宣称性能改善。持久化1/1/1、双写ON、fsync、组延迟0不改，无空闲内存门槛。模型、数据库、快照、业务导入、全局扫描、内核探针安装均0；预算420许可/390实际/80未分配及历史1710保持。未重跑整轮或付费矩阵，未合master。

## 实现和适用范围

新增tests/ag06_performance/owned_target.py。LinuxOwnerOps要求显式允许不可逆自身限制，只接受当前Linux x86_64单线程、CapEff=0助手，不能传入他人PID或既有文件。先关闭自身dumpable并设no_new_privs，回读确认后施加自身seccomp；禁止派生/exec、sendmsg/sendmmsg、io_uring、ptrace/process_vm、再次prctl及替代ABI，再创建新的CLOEXEC/ALLOW_SEALING/EXEC memfd。它不是全局BPF观察程序。

OwnedTarget先验证1至4096字节不可变bytes输入，再限制、创建、补齐短写、施加WRITE/SHRINK/GROW/SEAL，回读封印和设备/inode/大小/内容，最后建立自有RX映射。不会执行映射内容，不公开fd供业务使用。正常退出及构造失败清理自有资源，跨进程对象调用拒绝；系统限制不可回滚，因此只能在本任务短命助手中使用。

本次Linux助手预先派生一个自有校验子进程后才创建目标，确保子进程不继承目标fd；管道只传数字。正常2进程、2个memfd、目标内容42字节和负例1字节；1个RX及1个RW负例映射。没有向MySQL附着或把旧普通卷当成封印文件。宿主特权读取、其他获得别名的路径、全部mapper/mm生命周期和观察源连续性仍未证明，不称完整沙箱或全局排他。

技术依据：[Linux seccomp文档](https://docs.kernel.org/userspace-api/seccomp_filter.html)明确自身系统调用过滤的能力边界；固定Microsoft427645e3的syscall_64.tbl核编号，已有memfd.c核封印语义。来源核查不代替本次真实errno和清理证据。

## 有界条件与实际结果

仅1个既有固定镜像容器sha256:2ad8e103c135c4384e236598d3f79e14fd876191f0cc739fa1116dc3364880e6，网络none，用户65534，cap-drop ALL/no-new-privileges，只读root和/case输入，CPU0.5、128MiB、PID16；未拉取或安装依赖，未挂载宿主proc/tracefs/device/端口。helper20秒alarm，子进程10秒，docker start30秒，其余命令8秒，输出64KiB上限。镜像inspect/create/start各1次、重试0；rm精确自有CID并inspect不存在，共5次Docker命令。

前置核对Linux x86_64、单线程、CapEff0；一次读取424字节kernel notes，GNU build-id188d2a2794aa2492a43e3e31f49f52b480833e34与冻结身份一致，notes SHA d6d44cecd0bf437bb482e17bb67fffc7c1cd7b3d41daad805fd1b6fc82be2179。未再次读完整BTF或进行符号分析。

|真实动作（每项一次）|实际结果|
|---|---|
|同UID自有子进程打开父目标fd路径|EACCES=13，子进程退出0；只证明本条件下该路径被拒绝|
|封印后pwrite、缩短、共享可写mmap|各EPERM=1|
|fork、无效参数clone3/execve/sendmsg|各EPERM=1，没有意外额外子进程或exec|
|第二memfd已有共享RW映射时加WRITE封印|EBUSY=16；未解除后重试|
|目标与负例的映射关闭、fd关闭|映射closed，fstat各EBADF=9|
|容器清理|62f6e3aba6e534c84c338cb8415911cafb650085460400a1a6a25ce90354a230删除退出0；inspect返回no such object|

封印回读15；目标设备1/inode19456/大小42，SHA5e52cfe4db21ce066398d9cd6e2153beed6ac3bb25a337b8efb3a00ba125e70a。单次机制结果不外推为生产长期稳定或性能达标。

## 按步骤证据

证据根C:/Users/caid0/.codex/worktrees/ag06-latency-resources/-Demo-master/.runtime/acceptance/ag06-latency-resources/ag06-08/owned-backend-r1。

|步骤|本轮动作与结果|证据|
|---|---|---|
|E8OB-00|上限/作用域/失败门控冻结，20正式输入保持，双master记录|frozen-plan.md、preflight.json|
|E8OB-01|缺后端指定中文断言退出1；实现后5新测试通过，包括短写、7类失败清理、非法输入、所有权、真实策略解释|red.json、tests/test_ag06_owned_target.py、isolated.json|
|E8OB-02|精确副本11源码测试文件；新5与原40组合=45方法通过，compileall退出0；helper/driver离线语法解析通过|source-freeze.json、isolated.json、runtime-freeze.json|
|E8OB-03|单次Linux21命名检查全通过、2文件、退出0、精确容器清理；不计完整隔离通过|attempt.json、live-result.json、docker-records.json|
|E8OB-04|先本独立报告，退出冻结后回写动态计划和实验M63；共享专属文档及精确提交另核|同步/提交检查点|

隔离测试cwd为证据根/case；命令C:/Users/caid0/anaconda3/python.exe -X utf8 -m unittest tests.test_ag06_owned_target tests.test_ag06_preinstall tests.test_ag06_isolation_window tests.test_ag06_proc_isolation tests.test_ag06_proc_handles -v，编译同Python -m compileall -q tests。Windows仅运行OS替身/策略解释器，未给常驻进程施加seccomp。真实驱动同Python -X utf8 <证据根>/run_once.py；容器python -I -S -B /case/helper.py。完整argv/输出/退出码留档，不重复已完成运行。

后端SHA ceb82ba126ea79b2225740237e87907563c7966402f9d791a9bbfe6938eca537，测试SHA c7e930f85c5cfd12c6e125a69acfedabac3520961c4fa7d8a7617f34e1d542f1；runtime-freeze.json SHA f747084bbd8c8ddb8d80005c972e9a6008d32c61b598cc4aa018d9f701106d81。既有9个源码/测试文件未改，作为安装前组合防回归本轮亲跑，未重复业务全量/UI/APK。

## 质量与下一步

需求符合性：本轮自有目标约束后端、前置门控及有界零业务验证完成，真实探针隔离未完成。代码质量：详细中文注释、明确不可逆作用域、失败关闭、自有资源生命周期、输入/ABI拒绝；没有运行时第三方依赖。实际运行：45方法/21真实命名检查通过。源码可构建：精确副本compileall通过，真实运行所导入后端字节与冻结源码一致。适用性能：本轮未测、原性能阻塞不变。

下一步需要把这些机制证据与目标代次/mm、完整mapper生命周期和实际安装前控制关联，再验证观察源作用域与全窗口丢失计数。现后端不是内核连续观察源，不产生内核可信的排他租约或真实安装票据；不能将receipt包装成preinstall的真实通过。六条缺原型路径仍按E8PI2矩阵逐项验证，不能凭本轮封印成功声称fork/exec/namespace/逐VMA覆盖。未满足这些前置时不启MySQL探针或复采；合入master仍须当次明确同意。

提交前另从Git索引导出11文件到index-case，实际11文件均与已验收工作副本字节完全一致，AST核对相等；精确索引副本compileall退出0（index-verification.json）。Git虽提示潜在换行转换，本次导出没有字节差异。45方法按相同源码与输入复用，不再重跑；真实Linux导入的后端与索引字节完全相同。
