# AG06 E8KE 专属观察环境准备与验收报告

2026-10-25，同一主Agent，起点`2e6ca28d263f52d875842ade54d8a8d5075cd4c8`。方案为[环境r1](../../../superpowers/plans/2026-10-25-ag06-kernel-environment-r1.md)、[依赖修复r2](../../../superpowers/plans/2026-10-25-ag06-kernel-environment-r2.md)、[用户修复r3](../../../superpowers/plans/2026-10-25-ag06-kernel-environment-r3.md)。各轮先固定范围，再运行，历史输入和失败不追认。

**结论：已明确专属TCG内核方案并完成启动守卫离线验证；标准QEMU环境尚未准备成功，客体未启动。连续来源、全部映射者与真实探针作用域均未闭合，AG06仍受阻。** 本轮未重复E8KO的perf/BPF申请、七状态或旧扫描，未创建任何真实观察源。

## 环境选择与最小权限

选择任务专属的QEMU TCG客体，而不向共享WSL容器增加观察能力。QEMU应在uid65534、cap-drop ALL、NNP、默认seccomp、network none、只读输入的外层容器运行；1vCPU、客体256MiB、外层512MiB、CPU0.5，无KVM/设备/宿主proc/tracefs/Docker socket/磁盘/共享FS透传，无QMP网络端口。

客体拥有独立内核，拟议的观察权限仅授予客体进程；宿主侧不需要CAP_PERFMON/BPF/SYS_ADMIN。软件准备阶段仅为写入自有容器层使用容器内uid0，cap有效/允许/边界全0先实测核对，NNP与默认seccomp保持。准备权限与运行权限分开，不能把容器内root写目录解释为取得宿主观察权限。

该方案隔离内核挂点作用域；资源上限约束CPU/内存争用，不宣称对共享硬件带宽零消耗。实际客体尚未启动，因此**运行期间隔离、客体最小观察能力、连续源完整性仍未验证**，不把离线参数表称作真实通过。

依据：[QEMU TCG与运行参数](https://www.qemu.org/docs/master/system/invocation.html)、[Docker容器seccomp](https://docs.docker.com/engine/security/seccomp/)、[内核最小perf权限](https://docs.kernel.org/admin-guide/perf-security.html)。这些资料支持设计选择，不替代现场证据。

## 真实执行与失败记录

|动作|实际结果|归类及保留事项|
|---|---|---|
|本地工具只读核查|独立QEMU路径未找到；已有Android派生程序首次DLL缺失，子进程PATH补现有Qt目录后版本36.2.12可读，`-machine help`返回unknown option|工具兼容性未满足；未启动AVD，不修改ADB/SDK或系统PATH|
|r1准备|固定镜像无GCC，compiler_missing，退出1；APT尚未启动|不必要的驱动前置，改用busybox-static；原失败保留|
|r2准备|固定镜像Config.User为agent，APT写lists锁文件EACCES，退出100；下载前失败|准备驱动漏写用户，r3显式uid0且cap0；不改判r2|
|r3准备|身份前置通过；`apt-get -o APT::Sandbox::User=root update`在180秒超时，助手退出1|准备受阻；未取得包清单/签名校验结果、未安装QEMU/BusyBox，未创建私有镜像或客体|
|超时证据归档|旧函数没有捕获TimeoutExpired.stdout/stderr，只有外层堆栈|驱动证据缺陷；旧部分输出不可恢复，不据此断言DNS/代理/仓库根因或下载量为0|
|归档候选修复|离线提取run函数、注入替身TimeoutExpired，确认保留partial-out/partial-error、exit=null、下载量未知；编译通过|仅离线通过，无APT重试；不回填旧缺口，不代表下载硬预算已实现|

三次准备均使用独立新目录/输入记录；r1/r2原上限和失败没有被修改。r3是本轮最后一次真实准备，未自动消费剩余客体启动预算。Windows工具失败和每次准备失败均保存在原目录，不能拼接为环境通过。

累计实际：准备容器3、QEMU客体0，Docker命令16（各轮inspect/create/start/rm/不存在确认共15，Config.User只读核查1）。三容器均删除并各一次确认不存在：

- r1：`77fedeb16087c6901f8c7061f7dc1c2b1f609c6a4844c341bb866e32c2aba8e5`
- r2：`4f5576dd7b0e4ce839a58304d1072a03f3ef27e836001a1a0a36605e704cb8b2`
- r3：`39d93153bc60aa93779ae165c4d02816a1a72bf9d8c4478b19a7a59cb6264657`

没有对其他容器/服务执行写操作，没有修改共享WSL的能力/sysctl/seccomp或网络配置。r1/r2没有包下载，r3可能传输了APT索引，**实际传输字节未知，200MiB下载门控未取得通过证据**；不能因准备失败将耗用量记零。没有APK产物，APK清理不适用。

## 步骤状态与证据选择

证据根为`C:/Users/caid0/.codex/worktrees/ag06-latency-resources/-Demo-master/.runtime/acceptance/ag06-latency-resources/ag06-08/`下`kernel-environment-r1/r2/r3`，所有本轮结果与原E8KO分开。

|步骤/场景|选择|版本/输入与实际结果|边界|
|---|---|---|---|
|E8KE-00 环境方案|新运行|原HEAD、20标准摘要；QEMU本地元数据及DLL文件分析；三份固定计划|方案已明确，不等于可用环境|
|E8KE-01及R2/R3准备|新运行/失败|固定镜像sha256:2ad8e103c135c4384e236598d3f79e14fd876191f0cc739fa1116dc3364880e6；各prepare-docker.json/冻结脚本|三次失败均保留，无包/客体成功证据|
|E8KE-02 启动守卫|新运行/离线通过|guest_environment.py及3定向测试；指定缺模块红退出1，修复后及精确隔离3测试/compileall退出0|固定参数、拒绝8类透传/权限/网络注入、镜像和路径绑定；不启动真实环境|
|归档缺陷修复候选|新运行/离线通过|r3/prepare-next-offline.py、offline-timeout-fix.json；替身异常，无网络和容器调用|未接入下一轮实测，不恢复旧超时输出或未知下载量|
|E8KE-03/R3-03 客体运行|未运行|软件准备未通过|不消费1次客体启动额度|
|E8KE-04 连续源/全部mapper/实际作用域|受阻|需要可用客体及真实来源/权限证据|不能用参数测试或新guest计划补旧扫描|
|E8KO与更早原事实|限定复用|2e6ca28中的EPERM与此前固定身份/安装语义/缺原型矩阵；本轮未修改它们|只维持旧结果及设计依赖，不扩张复用范围，不重复实测|
|业务/模型/UI/性能|本轮未运行|产品输入未变，仅环境诊断与启动守卫变化|不计AG06整体完成，原必需验收仍保留|

开发阶段已完成隔离副本的3项定向测试及编译；原拟议`index-verification.json`尚未生成，精确Git索引闭合未完成，不能写成已验证。报告先写，退出冻结后回写动态计划、实验M67和项目共享。

## 下一步及不可跳过的条件

当前先解决**标准QEMU及静态bootstrap依赖的可核验获取**，不再重试相同APT命令。下一次准备前需固定可达来源、包身份和签名、下载总字节的执行前/执行中约束以及超时日志归档；可用经过校验的本地离线包避免容器在线取包，但尚无可用离线包，不能当作前置通过。旧r3传输量未知需单列，不挪用它的额度。

依赖准备完成后，按已开发的固定启动参数验证实际容器配置、guest/host不同boot身份、输入摘要、退出与资源清理。之后才冻结客体来源和探针事件预算，补全过程task代次/mm/inode/VMA与CPU无损屏障、全部映射者闭合、实际逐VMA安装/撤销。专属guest证明也不能直接迁回共享MySQL，原目标环境仍须有对应隔离与完整来源证据。

五维结论：需求部分完成（方案/守卫），代码质量定向验证通过，真实环境准备失败，精确源码隔离编译通过，性能未测。原历史失败、436/434及5504/5510缺口、原40/49/快照10%与持久化1/1/1/双写ON/fsync/组延迟0保持；模型/DB/快照/附着/矩阵0，420/390/80及历史1710保持。未合master，合入仍须当次明确同意。


## 2026-10-25 后续策略变更

用户明确停止深层性能诊断，上文“下一步”保留为当时方案，不再执行；未完成环境/探针工作转入性能债务。原已执行事实、失败、未知下载字节与扫描缺口保持。此前拟提交索引核对尚未完成的文字已纠正，不能把开发隔离副本称为已提交树验证。当前执行入口为可用性收尾r1。
