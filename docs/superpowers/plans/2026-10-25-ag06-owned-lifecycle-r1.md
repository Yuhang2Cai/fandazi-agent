# AG06 E8ML 自有映射生命周期与安装前关联 r1

按用户本轮授权由同一主Agent执行，不派子Agent；起点f536e1f4c9d2a5ba692bc4d4e0fb74e16cc21cfe，沿既有codex/ag06-latency-resources工作树。适用规格沿原r3/r4及E8PI2，原20冻结输入全文、40/49和快照10%失败、持久化1/1/1/双写ON/fsync/组延迟0保持。旧436/434、两vanished PID不得忽略或回填，正式预算420/390/80及历史1710不动。

## 设计与门控

本轮验证已授权自有合成目标的受控操作生命周期，并与真实安装前拒绝规则关联；不是用离散maps快照宣称全局或连续内核覆盖。保留owned_target/preinstall不改，新增tests/ag06_performance/owned_lifecycle.py及tests/test_ag06_owned_lifecycle.py。原生读取器只读当前/proc/self/maps/stat与当前线程集合；maps上限8MiB并读EOF，stat64KiB，解析所有行后才按设备主次号/inode筛选，不以文件名代替身份。解析失败、短读、额外映射、代次变化均拒绝。

独立冻结预期：created/sealed/mapped/extra_mapping/alias_closed/preinstall/released七状态，映射数0/0/1/2/1/1/0，同一PID/starttick和inode。extra_mapping是刻意加入一次RX别名的负例，安装前检查应拒绝它；关闭别名后再复核是预登记的后续步骤，不删除旧事件或用最终单映射掩盖瞬时变化。映射偏移必须0、长度PAGE_SIZE、权限r-xp；原映射地址在mapped/alias_closed/preinstall不变。只核已控制操作，不从PID/starttick伪造内核mm标识。真实安装许可始终由既有严格守卫决定，新的机制凭据无权覆盖。

在新模块中组合调用原validate_preinstall：即使完整离线夹具通过，也仍live_install_allowed=false；历史真实旧审计没有逐PID账本，原guard应拒绝ledger_version，另保留原枚举/已读/vanished事实，不转换成虚构账本。真实安装请求限定自身PID、cpu=-1、inherit=false、offset=0；这只证明请求约束，不证明注册副作用。现有固定源码的perf按mm过滤及注册遍历mapper事实沿E8KS复用，不重下源码/重查BTF。连续内核来源、全mapper/共享mm及实际安装/撤销证据均缺时，必须返回阻塞，不调用perf_event_open或tracefs。不得为了制造真实探针成功而提高容器权限或绕过守卫。

## 硬上限

仅1个新专属容器、1个主助手、无子进程；1个新memfd≤4096字节，最多2个RX映射（主映射和一次负例别名），不执行内容。自有maps读取严格7次、stat7次、线程集合7次，每次maps≤8MiB/stat≤64KiB；另一次读取固定kernel notes≤4096字节，perf_event_paranoid和uprobe PMU type各≤64字节各一次（不可见保留错误，不改权限）。本轮不读取其他PID、全局映射、tracefs或数据库。真实探针安装/触发上限0，因为当前安装前必需证据未通过；不能把用户允许有界验证解释成绕过门控。

固定已存在镜像sha256:2ad8e103c135c4384e236598d3f79e14fd876191f0cc739fa1116dc3364880e6，网络none、用户65534、cap-drop ALL、no-new-privileges、只读root及/case、CPU0.5/128MiB/PID16。不拉取，无宿主proc/tracefs/device/端口挂载，不影响其他任务。镜像inspect/create/start各1次，rm自有CID及inspect不存在各1次，重试0；helper20秒，外层start30秒，其余8秒，输出≤64KiB。源码/驱动与本计划先冻结，离线负例/精确隔离编译通过；运行内核build-id必须188d2a2794aa2492a43e3e31f49f52b480833e34。任何前置失败终止，不重跑。

## 执行步骤

|编号|动作|通过条件及证据|
|---|---|---|
|E8ML-00|范围和上限/门控冻结|本计划、原HEAD/双master、旧审计SHA及原标准核对|
|E8ML-01|解析器/生命周期检查/原守卫组合测试先行|指定缺模块红断言；EOF/设备身份/别名/顺序/代次/地址及原guard失败传播反例通过|
|E8ML-02|精确输入冻结与隔离验证|新测试+原安装前组合及owned后端测试通过，compileall退出0，代码/驱动摘要记录|
|E8ML-03|一次Linux自有生命周期验证|7实际状态完整、别名被拒绝、关闭后无目标映射、身份稳定、fd/mmap关闭与容器清理；不计连续隔离通过|
|E8ML-04|原审计及真实probe门控关联|原audit原样被既有guard拒绝，完整离线协议也不授权，probe调用0；真实作用域仍标受阻|
|E8ML-05|报告/共享/精确提交|先独立报告后回写动态计划，实验M64只追加；共享仅AG06专属，master当次另问|

运行命令为本轮.runtime/.../owned-lifecycle-r1/run_once.py。临时Linux驱动留证据目录；代码不接业务入口。任务的完整目标仍依赖未满足的真实探针作用域/全窗口证据；只完成本轮验证不能勾AG06完成。


## E8ML 自有生命周期关联、上限失败与离线修复（2026-10-25）

起点f536e1f，新owned_lifecycle.py实现完整EOF/设备inode解析、自有七状态与原validate_preinstall直接关联。E8ML-01/02离线完成：新6方法，组合51方法及compileall退出0；缺模块和预算缺函数两条指定红断言保留。精确证据owned-lifecycle-r1，独立报告同名已先更新。

单次Linux自有序列0→0→1→2→1→1→0已取得，第二别名被mapping_not_single拒绝，主地址/身份稳定，释放后零映射/EBADF；原历史审计在安装前被原guard以ledger_version拒绝，没有虚构逐PID账本。旧436/434和两vanished不回填。真实安装/触发0；perf元数据只证明可读，不证明作用域或权限。

E8ML-03整体失败，不勾完成：原后端有1次前置线程枚举，加7状态实际代码路径合计8次，超过冻结7次总上限。首次run_once退出0漏计此项，不能追认通过。已补validate_read_budget和r2执行前守卫，原7状态配置在任何容器动作前抛thread_read_budget；离线验证退出1命中指定原因，未真实重跑。本轮计划原上限不改；六观测单测边界不作为替代运行方案。E8ML-04仅拒绝关联测试完成，真实作用域/连续覆盖仍受阻。

原20冻结输入、40/49/10%失败和持久化1/1/1/双写ON/fsync/组延迟0保持，模型/DB/快照/全局扫描/探针0；420/390/80和历史1710保持。唯一自有容器已清理，没有影响他人资源、自动复采/整轮/付费或合master。下一步先明确下一轮累计预算，再补完整mapper/mm和内核连续源及逐VMA安装/撤销证据；预算修正不自动解锁探针。报告docs/verification/ag06-latency-resources/ag06-08/owned-lifecycle-r1.md。
