## AG08-PAYMENT-REFERENCE-20261029：部分成功恢复与对象引用判定

目的：按已批准8主题内容，验证“购买规则＋购买＋模拟支付”在暂停恢复后的原对象、独立确认、知识许可与唯一执行。角色为开发组合验证，不是正式留出或性能成绩。

控制变量：私有19336/19380/19391、固定真实模型与17工具、同一审校内容；每完整轮使用新合成账号，不对已提交或未知写重复发交易。证据根为本任务 `.runtime/acceptance/ag08-knowledge-qa/`，所有完整请求和凭据仅保存在忽略的私有文件。

### 原始失败与定位

- r4：backend-runtime-r7＋agent-runtime-r8，生产工厂无观察器；前6步通过，支付步骤HTTP200/FAILED。数据库仅1笔PENDING_PAYMENT订单，无支付执行记录。驱动用了网关未接受的“确认模拟支付”，实际confirmationAccepted为否；此输入不应支付。同时DAG未获确认的早返回跳过知识重验和goal_outcomes，形成产品停点错误。原 `partial-write-recovery-r4`、`partial-write-diagnosis-r4` 保留。
- r5：同Spring＋agent-runtime-r9，驱动改用公开支持的“确认支付”；前6步通过，支付步骤HTTP200/NEEDS_INPUT。数据库原订单已经PAID，建单与支付各一次；目标g2却为committed_object_conflict，订单不能再支付。原 `partial-write-recovery-r5` 保留，未进行第8步重放，不能称8步通过。
- r5根因：初始合同把`${t4.orderId}`作为字面对象ID比较；购买目的的证据筛选排除了同图支付回执，且仅建单判据不足以表达明确购买后支付的终点。

### 修复和定向证据

- DAG未获确认仍进入原图重验知识并形成目标结果，支付节点保持未确认；不放宽文案/确认门禁。`unconfirmed-red-r1.log`指定反例1失败/1通过；`unconfirmed-green-r1.log`29通过，1依赖弃用警告。
- 同目标直接对象引用仅由已通过归属、版本、时效核对的唯一前置证据解析；字段类型一致，禁止自引用，不忽略未解析约束，不改写原合同。明确包含支付的已校验购买图加严`desired_outcome=order_paid`，成功需同对象/数量的支付回执；不增加工具执行许可。
- `goal-ref-red-r1.log`1指定失败/5通过。`goal-ref-green-r1.log`仍1失败/47通过，证明只修引用不足。`goal-ref-red-r2.log`含测试夹具属性名错误，不能算该用例有效红测；修正后`goal-ref-red-r3.log`2指定失败/6通过。`goal-ref-green-r2.log`89通过，覆盖错订单、缺建单回执、跨目标、自引用、错字段、未支付及原目标评价/恢复/十三意图组件回归。
- 运行命令：`python -m tests.knowledge.live_partial_write_recovery --attempt r4/r5`；定向`python -m pytest tests/knowledge/test_goal_object_references.py tests/test_goal_evaluator.py tests/test_goal_runtime.py tests/test_goal_evidence.py tests/test_goal_terminal.py tests/test_goal_recovery.py tests/test_goal_residual.py tests/test_goal_intent13.py -q`。所有pytest均使用本任务私有Python和新的basetemp。r4/r5退出2；green-r2退出0。
- 同轮较早Spring组合`partial-recovery-green-r1.log`52通过；backend-runtime-r7隔离package成功但skipTests，仅证明构建，不能替代测试。源码与命令身份分别在manifest和原日志。

### 环境变化及后续

切换新候选时发现旧Agent r14、Spring r10和MySQL r3均不存活，三端口无监听，退出原因未证实；没有终止他人进程。初次停机保护失败`agent-r14-stop-preflight-failure.json`保留。MySQL以同一原目录无初始化重启为r4，权威回读r4原订单仍PENDING_PAYMENT、r5原订单仍PAID；证据`mysql-restart-r4-readback.json`。此环境变化必须在后续正式冻结中重新登记，不拼接计时样本。

新Agent快照agent-runtime-r10已冻结228文件，Spring仍backend-runtime-r7；完整新r6复验尚未运行。已发现的“2.3目标初始化前规划失败无法完成补交”仍未修复；不能宣布组合、正式质量、性能或AG08完成。
