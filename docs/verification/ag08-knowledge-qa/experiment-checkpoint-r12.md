## AG08-CANCEL-COMPAT-20261029：真实取消与旧新配对

同一主 Agent，开发阶段验证，非 F3 正式性能或质量。未合入 master，全部历史失败保留。证据根仍为 `.runtime/acceptance/ag08-knowledge-qa/`。

### 取消与依赖

`python -m tests.knowledge.live_cancellation`退出0，`cancellation-live-r1/summary.json`3/3通过。backend-r10/agent-r14及只读资源观察器使用真实生产工厂、模型、工具和私有双库，没有模型替身。内部签名分别设已过期、2秒截止、5秒保护下主动断连；观察窗口预先设15秒，只是开发保护，不是正式门槛。

过期返回504，未启动模型或保存run。2秒截止流返回约2.0123秒，连续三次空闲确认在3.7555秒；主动断连发生于模型实际占用时，客户端约0.2757秒返回，线程/协程计数约5.1592秒全部归零。均没有业务写或FAQ工具；同步线程不会因HTTP结束立即停止，本证据没有把常驻线程池当泄漏，也没有证明任意供应商故障都能在此时限内收束。异步任务归属、写入未知及正式并发仍须按完整清单核对。

干净依赖检查发现旧开发环境实际加载Anaconda的SQLAlchemy2.0.39，与requirements固定2.0.54不同。`clean-python-r1-install.log`为使用继承版本约束的首次解析失败，未改声明求通过；第二轮仅按原requirements在不继承系统包的新环境安装，日志`clean-python-r1-install-r2.log`，结果及新环境回归另记。此前组件证据保持原环境事实，不能冒称干净声明依赖通过。

### 兼容实测

- 旧 Agent 从固定 `63d24939937f92643b333b2d281b9396d042d29c` 导出，`compatibility-old-agent-r2-manifest.json`219文件。r1导出因Git中文路径转义失败，不完整目录保留；r2改读归档原文件名，不改变产品。
- 新 Spring backend-r10 + 旧 Agent：公开V1问答成功，完整正文/来源/版本/许可及零业务写已核对，约7301.31ms。`compatibility-old-agent-new-spring-r1`退出0。再执行`publication_probe --attempt r4`，真实维护CLI、发布、模型答复、审计脱敏、HTTP历史、SSE、撤回拒绝、回滚不复活及恢复原发布 **12/12**；原活动版本恢复，generation18。
- 旧 Spring 从固定 `afa44da6826c07b33a06ece4d3797082904aaa23` 导出。r1构建退出0但运行因漏导出兄弟contracts而失败；原JAR/日志保留。r2同提交加入contracts，475文件、隔离package退出0（skipTests，仅构建），成功启动r17。探测未公开`/actuator/health`得到401是就绪驱动错误，保留spring-ready-r17.json；实际登录、工具及公开链完成，不能把401说成应用未启动。
- 新 Agent agent-r14 + 旧 Spring：旧工具真实返回FAQ，但公开结果HTTP200/FAILED，明确“知识服务版本暂不兼容”，没有旧正文或交付许可，零业务写。`compatibility-new-agent-old-spring-r1`退出0，约8291.37ms；这是安全拒绝通过，**不是问答功能成功**。
- 恢复新 Spring r16/backend-r10 + 新 Agent r23/agent-r14，公开知识恢复冒烟成功、当前许可/完整正文/零业务写通过，约5385.78ms。三轮延迟只作开发观察，不用于比较性能。

以上仅证明所测V1组合，不泛化为所有旧2.2/2.3状态、任意旧二进制或生产回滚安全。静态FAQ旧后端仍不能承载新知识流量；回滚必须保留新Spring有效性门控或停止知识流量。

### 来源恢复补充

检查发现目标追问后`planSourceMessageId`错误指向补充轮，而保存query仍为第一轮，后续恢复的原文—来源核验会拒绝。`plan-origin-red-r1.log`指定断言失败（source-2≠source-1）。修复仅保存首次目标出处，缩小后计划仍绑定原来源；缺失/错误锚点不猜历史、不授权。`plan-origin-green-r1`71通过；补充缺失/外来锚点负例后的r2为**73通过**，真实私有MySQL，模型替身仅组件边界。此改动尚未进入当前agent-r14进程，必须新快照和真实复验后才能计在线通过。

### 尚未完成

F3、正式新表达/新增知识适配、全13意图及权限组合映射、C1/2/4、干净依赖运行、Android/Maestro/Figma、最终全量/精确构建/清理/提交均未闭合。现有真机和模拟器分别有其它任务使用迹象，本轮只读设备信息，未安装/覆盖应用、修改尺寸或网络。AG07记录的原保留APK路径现已不存在，不能直接复用其历史摘要；需要可核验产物或重新隔离构建。
