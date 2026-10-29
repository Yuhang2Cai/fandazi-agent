## AG08-INITIAL-CONVERGED-20261029：初始追问链恢复通过

本轮由同一主 Agent 继续用户批准的 AG08，全部产品增量尚未提交或合入 master。正式质量、性能及 UI 验收未完成。

- `goal-ownership-green-r1.log`：133 项通过，1 项第三方弃用警告；覆盖归属、任务输入、回执、规划边界和有限初始失败，使用私有 MySQL，组件模型替身不能计为在线成绩。
- `initial-stop-live-r5/summary.json`：真实生产工厂、真实模型/工具/双库，3/3 通过。初始不支持目标先追问且无工具/写入；原请求完整 HTTP JSON 重放相等且事实未变；明确取消机票目标后，**同一个** 2.3 任务修订至 goalRevision=2/planRevision=2/effectVersion=0，完整知识回答并完成。真实 FAQ 账本、交付许可、审核原文及零订单/退款/投诉均核对。
- 最后一步端到端约 11884.39ms，仅一次开发组合观测，不推导尾延迟或正式预算通过。此前 r1—r4、诊断重放及组件首次失败全部保留，不拼接为新结果。
- 精确开发快照为 `backend-runtime-r10`（493 文件）及 `agent-runtime-r14`（230 文件）。Spring r14/19380、Agent r20/19391 使用原生产工厂；透明 Planner 观察器未启用。MySQL 19336 原数据目录保留。快照构建成功使用 skipTests，不能替代最终全量。
- 原规格及用户批准审校稿摘要保持不变。下一步是兼容性和真实取消资源收敛；F3、新留出逐主题评分、C1/2/4、Android/Maestro/Figma、干净依赖、最终隔离闭合和精确提交仍待。

证据根：`.runtime/acceptance/ag08-knowledge-qa/`。运行命令：`python -m tests.knowledge.live_initial_stop --attempt r5`，退出 0。完整请求、凭据、模型原文只保存在忽略的私有文件；报告只引用安全结果。
