# AG06 E8OB 自有目标约束后端与有界 Linux 零业务验证 r1

起点f8bd950，同一主Agent，沿既有工作树。用户已授权完善自有目标后端并按步骤验证。本轮把内容封印、描述符继承限制和单进程约束实现为可执行后端；不是整个隔离问题已解决。原20冻结输入、10%门槛和两PID扫描缺口保持。

## 后端作用域

仅支持一次性Linux x86_64单线程助手，显式允许不可逆自身限制才可调用。拒绝操作任意传入PID。先核当前自身线程、无能力权限与身份，再PR_SET_DUMPABLE=0、NO_NEW_PRIVS=1，给自身安装seccomp过滤；禁止fork/vfork/clone/clone3、execve/execveat、sendmsg/sendmmsg、io_uring创建/调用、ptrace/process_vm以及再次prctl，拒绝非x86_64与x32 ABI。这是作用于本任务进程的syscall过滤，不是内核探针或全局观察源；不得改他人进程、宿主策略或Docker默认配置。

随后创建新memfd（CLOEXEC/ALLOW_SEALING/EXEC），填充≤4096字节合成内容，WRITE/SHRINK/GROW/SEAL封印并GET_SEALS回读，核设备/inode/大小/摘要，建立自有只读可执行映射。映射内容不调用执行。上下文退出关闭映射与fd，异常也清理；句柄不公开给业务调用者。单进程约束不可回滚，只能由该一次性进程退出结束，不能在常驻Agent/MySQL中调用。

本轮边界：封印防写、无后续派生与既有子进程无继承、非dumpable限制无能力同UID进程proc访问。宿主CAP_SYS_PTRACE/root、其他文件/映射途径的完整隔离、CPU观察源全覆盖仍未验证；不能称完整沙箱或全局唯一。旧436/434账本仍失败，真实安装许可始终false。未接入旧采集入口，也不改变数据库数据路径/持久化。

## 硬上限及冻结前置

1个容器，固定本机已验证镜像sha256:2ad8e103c135c4384e236598d3f79e14fd876191f0cc739fa1116dc3364880e6；无拉取/网络、用户65534、cap-drop ALL、no-new-privileges、只读root及输入挂载、CPU0.5/内存128MiB/PID16。禁止宿主proc/tracefs/device/端口挂载。镜像只读inspect1次，create/start各1次，重试0；结束rm精确自有CID并inspect不存在。

正常助手1＋在memfd创建之前启动的自有校验子进程1；负例fork若过滤失效，最多意外多1个自有子进程，立即exit并回收且整轮失败。禁止循环派生。助手alarm20秒、外层start30秒、其他Docker命令8秒；子进程10秒截止，输出≤64KiB。

最多2个memfd，每个≤4096字节；1个RX合成映射、1个RW负例映射，不调用其中代码。最多1次同UID子进程打开父fd路径（拒绝才通过），1次fork、1次无效参数clone3、1次无效execve、1次无效sendmsg；过滤应优先返回EPERM，不做成功业务调用。封印后的写/缩短/共享可写映射各1次须拒绝；另一个负例memfd带既有可写共享映射，F_ADD_SEALS须EBUSY，不解除后重试。所有操作仅自有fd/进程；总业务/模型/DB/快照/全局扫描/uprobes/kprobes/tracefs写入0。

运行前：精确源码与本计划冻结、离线负例和隔离编译通过、镜像存在、helper Linux x86_64/单线程/CapEff=0/内核build-id188d2a2794aa2492a43e3e31f49f52b480833e34；任一不满足终止并保留结果，不增加权限或改环境重跑。本计划的Linux机制验证是用户本轮授权范围，不能转成真实MySQL采集许可。

## 步骤

|编号|动作|通过条件/证据|
|---|---|---|
|E8OB-00|范围、源码与前置设计|本计划、原HEAD/master/冻结输入记录，操作上限明确|
|E8OB-01|测试先行实现后端|缺后端指定红断言；策略解释器验证拒绝/允许及ABI，资源所有权/短写/异常清理等定向通过|
|E8OB-02|精确副本冻结与编译|后端测试及既有安装前协议组合通过，compileall退出0；只冻结本轮所需文件|
|E8OB-03|一次受限Linux零业务运行|所有真实断言通过，记录失败errno/核标识/封印/身份与清理；失败不重试，不计完整隔离通过|
|E8OB-04|报告与共享/精确提交|先独立报告后回写进度，原20标准保持；共享仅专属文档，总实验只追加；合master另问|

新增tests/ag06_performance/owned_target.py、tests/test_ag06_owned_target.py，Linux驱动留忽略证据目录。既有preinstall/isolation_window不修改。来源：Linux官方seccomp_filter文档及固定Microsoft427645e3 syscall_64.tbl、memfd.c；只读自身syscall过滤不是对其他进程安装BPF观察程序。真实安装和连续源仍有缺口，不省必需验收。


## E8OB 自有目标后端与有界Linux机制验证（2026-10-25）

本轮起点f8bd950，新增owned_target.py及测试；先独立报告owned-backend-r1.md，再回写本状态。E8OB-00—03完成：冻结明确1容器/正常2进程/最多2个≤4KiB memfd/20秒助手/0重试；限制先于新目标创建，不接MySQL或旧真实采集入口。当前仅自有合成目标的限制机制通过，不等于完整排他或安装许可。

精确case副本45方法（新5+原40）及compileall退出0；指定缺模块红断言保留。一次受限Linux21命名检查全通过：同UID子进程读取父目标fd路径EACCES13，封印后写/缩短/共享RW映射和fork/clone3/execve/sendmsg各EPERM1，既有RW映射阻止封印EBUSY16，关闭后fd均EBADF9。内核build-id与冻结一致，自有容器已精确删除并确认不存在。详见docs/verification/ag06-latency-resources/ag06-08/owned-backend-r1.md及同名.runtime证据；E8OB-04文档同步与精确提交核对记录在检查点。

原20冻结标准、436/434扫描缺口、40/49及10%正式失败、持久化1/1/1/双写ON/fsync/组延迟0保持。模型/DB/快照/探针/全局扫描0，420/390/80及历史1710不变。后端live_install_allowed恒false；宿主特权、全部mapper/mm生命周期、内核观察源和真实安装范围仍缺实证。下一步关联后端实际控制与代次/mm、安装前守卫及来源覆盖，不能将单次机制通过包装成完整隔离或自动解锁复采。未影响他人服务，未重跑整轮/付费，未合master，合并仍当次另问。
