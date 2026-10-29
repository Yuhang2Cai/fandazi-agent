## AG08-DEADLINE-INITIAL-20261029：恢复闭合与请求总截止

目的：完成原部分支付恢复的前后组合，并防止目标初始化前失败被完成校验掩盖；补规格第9节同一请求总截止。仍属开发验证，不是正式F3质量/性能成绩。八主题审核正文、17工具、3个协议及正式门槛不改。

### 真实恢复结果

`python -m tests.knowledge.live_partial_write_recovery --attempt r6`：backend-runtime-r7、agent-runtime-r10、MySQL原目录r4，生产工厂、真实模型/工具/双库。`partial-write-recovery-r6/summary.json`与逐步回读为8/8通过：建单前零单，购买确认生成原单，暂停/恢复不支付，旧确认拒绝，重新准备绑定原单，独立支付后仅原单PAID、建单/支付各一次，原请求重放不增加副作用。原r4未付款、r5已付款且目标判定错误的失败证据全部保留，未重发这些交易。r6是新合成对象的完整复验，不拼接r4/r5结果。

### 初始化前失败的严格例外

新`conversation/goal_completion.py`由协调器与MySQL提交事务共同校验：仅版本1/1/0、无目标合同/计划/动作/效果/候选/未知写、原始失败及有限分类观察事件可以不造goal_outcomes完成。Spring核对同版本、空投影、无工具执行记录和同样事件边界。已初始化、正文/工具事件或不确定写仍拒绝。

Agent `init-failure-red-r1`原指定错误成立；`init-failure-green-r1`因遗漏真实分类观察事件仍1失败/33通过，保留原日志；修复后`init-failure-green-r2`34通过，`init-failure-store-r1`12通过，含私有19336真实MySQL反绕过检查。Spring `goal-empty-spring-red-r1`指定缺目标失败成立；green-r1为JSON重放Integer/Long包装类型误报，green-r2新增正向夹具误用了非Schema的进度字段，均保留并归为驱动错误，未修改契约或放宽产品；`goal-empty-spring-green-r3`44通过/0跳过。组件指定模型失败使用明确替身，不伪称真实模型异常在线复验。

### 同一请求截止

实施边界见`request-deadline-decision-r1.md`。Spring入口建立截止，在两次内部调用JWT传递同一签名期限；Agent验签后取本机上限与剩余的较小值，覆盖预检、等待、模型/工具和流发送。异步超时终止半流，保留写入未知事实；同步线程持有原准入引用直到实际退出，HTTP钩子阻止过期新请求。旧内部客户端无声明时使用本机保护上限。120秒仅防挂起保护，不是正式延迟门槛。

- Agent `deadline-red-r1`6项明确需求断言失败；`deadline-green-r1`29通过，验证顺序阶段总超时、真实ASGI生产者收束、原准入与断线逻辑。
- 扩大到真实MySQL、未知写、模型传输与API：`deadline-green-r2`92通过/2失败。两个失败来自旧测试严格枚举HTTP钩子时未包含新增截止钩子；代理、默认超时、完整请求和单次调用断言均不变。只更新该预期后`deadline-transport-r3`模块复验退出0，详细数量以原日志为准。不能把92通过覆盖成一次全组通过。
- Spring `deadline-spring-red-r1`两个指定失败：内部期限缺失、持续滴流重置等待；`deadline-spring-green-r1`21通过；补真实Servlet入口/不信任公开时限头与目标失败组合后`deadline-spring-green-r2`28通过/0跳过。实际本机TCP滴流被总截止关闭。命令均为Maven对应稳定测试类选择器，原退出码和日志保存在证据根。

所有证据位于`.runtime/acceptance/ag08-knowledge-qa/`，含秘密的请求/凭据不提交。双仓开发HEAD仍d3fd477/afa44da，产品增量未提交；以上组件结果不等于新候选已在线部署。下一步冻结backend-r8/agent-r11，先做真实G1/G2冒烟，再闭合版本兼容、真实取消收敛、新留出正式质量/小矩阵、Android及最终构建/报告/提交。AG08仍未完成，不申请合并。
