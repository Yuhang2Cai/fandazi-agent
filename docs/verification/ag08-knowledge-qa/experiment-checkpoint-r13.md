## AG08-CLEAN-DEADLINE-20261029：干净依赖、来源恢复与累计截止

同一主 Agent。用户已认可八主题；仍未进入正式 F3，未合 master。所有首败保留于 `.runtime/acceptance/ag08-knowledge-qa/`（下称 E），下列结果不能替代正式留出、性能或 UI 验收。

### 干净依赖与真实来源恢复

独立环境 `E/clean-python-r1` 不继承全局包。原 requirements 的安装 r2、pip check 均退出0，124个实际依赖固定到 `config/requirements-ag08.lock.txt`；后补的 `psutil==5.9.0` 单列在 `tests/knowledge/requirements-acceptance.txt`，仅用于验收进程观察。新增环境第一次按旧安装版本约束失败的 SQLAlchemy 2.0.39/2.0.54 冲突原样保留。验收依赖补齐后的锁与 pip check 另见 `clean-python-r1-check-r2.json`，不覆盖最初锁。

`clean-components-r1.log`125通过；随后纯生产 Agent r24 / agent-runtime-r15 与 Spring r16 / backend-runtime-r10 执行 `live_initial_stop --attempt r6`，4/4通过、退出0。缩小不支持目标后的知识回答约12552.59ms，完整退款/团购券审核原文及交付许可真实存在，零订单/退款/投诉写入。持久计划的 `planSourceMessageId` 与最初目标的 `goalQuerySourceMessageId` 相同，恰好对应原始用户事件，证明修复没有只改善当轮输出而遗留错误恢复锚点。

### 扩大回归及首次失败分类

阶段选择209个组件文件，另19个历史在线模块明确不由该命令启动。`clean-regression-r1`因缺验收依赖psutil收集失败，未运行用例。补齐后原组 `clean-regression-r2`实际 **2396通过、107跳过、4失败、8前置错误**，耗时549.76秒，不能称全量通过。

- 两个资源测试的旧FAQ夹具没有新能力头：更新夹具声明，保留缺头拒绝专项，未放松产品协议。
- 两个私有管道测试把Python子进程冷启动混入请求计时。增加真实就绪标记后，观察到启动1.16—2.63秒；请求本身原0.5秒门槛不变。`clean-repair-r1`仍保留其中一次失败，r2含相关组 **63通过**。
- 八个目标存储前置缺少AG04配置；夹具现在仅允许与AG03已登记凭据及端口一致的本任务19336，原库选择不变。不得借此连接共享13336。
- 106个上下文跳过项缺专用空库配置，另一个跨仓契约项缺Phone路径。新建本任务19336上的随机 `cc_test_` 库，保持服务的 `dianping_intent` 不变。命名、端口、用户名和密码均由隔离守卫核验。新增接口首轮TypeError是测试建立问题，不算指定红灯；补接口能力断言后 `context-port-red-r2`明确失败，再实现。
- `clean-database-r1`所选18文件 **240通过、1失败、无跳过**，失败为新空库未准备审计表。按原001/002/003/005迁移仅替换测试命名空间并保留原/替换后摘要，四步退出0；`context-audit-r2` **11通过**。这几轮分母有重叠，不相加伪造一次全量成绩，最终候选仍需完整复核。

### 同步滴流的真实卡点与修复

新本机TCP反例 `sync-deadline-red-r1` 设置0.2秒总期限，服务器每40ms返回一字节，原重型客户端约2.146秒后仍成功读完。原请求钩子只限制单次读取，持续小块数据可以续期；ASGI取消也不能宣称同步线程已经退出。该产品边界缺陷使正式截止验收暂不能启动。

新增 `service/sync_deadline.py`，只包装服务自有HTTPX/HTTPX2连接池的网络后端，在每次读写、TCP/TLS阶段按当前请求余额收紧，连接复用不携带旧请求期限；不修改全局类、共享代理配置或其它请求的连接池。旧SDK重试、代理和连接限额保持原配置。私有库接口结构不符则启动失败关闭，不静默回退。

修复后重型真实TCP反例通过；后续补充响应头/正文、直连/本机代理、HTTPX/HTTPX2、同池短长并发隔离、SDK实际装配及未知池结构拒绝。`clean-database-r1`已包含最终严格超时类型及并发隔离测试且通过。人工服务器只证明传输控制，不替代公网模型质量；系统DNS解析等未注入故障不扩大声称为全部网络异常已证实有界。

新231文件候选 `agent-runtime-r16` 已启动 Agent r25，包装PID69868（清理仍以身份JSON和创建时间为准），纯生产工厂、干净依赖，端口19391。真实公开V1问答 `compatibility-clean-agent-new-spring-r1`退出0，完整原文/来源/交付许可和零业务写通过，约8767.27ms；这是修复后的真实HTTPS与SDK装配冒烟，期间有Android构建，不能用于性能结论。Spring仍r16/19380/backend-runtime-r10，私有MySQL19336。

### Android与后续

Android源码无本任务改动，固定Phone `afa44da6826c07b33a06ece4d3797082904aaa23`导出到独立目录。r1在导入ASR资产时因旧PowerShell模块路径缺Get-FileHash失败，未生成APK；r2使用当前已验证PowerShell，仍用原脚本验证三项固定ASR摘要，隔离构建退出0。

新包：`C:/ag08-build/android-r2/android-app/app/build/outputs/apk/debug/app-debug.apk`，238490320字节，SHA256 `a7b0dfbc27c677ebe433ed404ad4da3f181b303d04edcb4a57126960640acf70`；私有后端10.0.2.2:19380、原2.2/2.3调试开关开启。目前只证明构建，尚未安装/UI通过，不删除最近可用包。

现有模拟器 `Context_CC04_API36_20261010` 已被复用启动于5582，未创建/克隆/导入AVD，不操作另一任务的5580或真机。启动身份与原配置摘要在 `ui-emulator-r1.json`；当前等待启动及ADB授权状态。机器内存紧张，只安排功能核对，正式性能仍需固定资源条件。

正式预算准备记录在 `f3-preparation-r1.md`，尚未冻结或执行。八主题新表达、新文档适配、全十三类线上回归、安全映射、客户端Maestro/Figma、正式C1/C2/C4及最终全量/精确构建/提交仍未闭合，不能宣布AG08完成。
