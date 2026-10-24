# AG06：23动作证据定位与最终打包缺口

2026-10-25，起点c145727。新增测试/数据库业务/模型/快照均0，只读Git、原JUnit和资格收据，命令audit_action_evidence.py退出0。该表是准备材料，不是验收v2的evidence-index或有效new_run记录。原40/49和全部未通过门槛保持。

## 本轮实际核查

已读取r4的19个必需动作及其递归前置，共23动作。原registered-isolated.xml为229个唯一场景、零失败/错误/跳过，来源精确树182ed689；锁修复checkout-r2/isolated.xml为353唯一场景、零失败/错误/跳过，来源精确树e54cc130。逐动作匹配登记测试模块，并核相应文件/子树Git身份。两套集合重叠，不能相加说582个独立场景。

本轮没有collect当前完整参数化用例，没有重新运行测试，也没有仅凭测试文件相同就签发复用。尤其锁修复353中的tests/acceptance 118项虽然该测试子树仍相同，但此后版本化清单、驱动和相关配置增加，完整运行依赖尚须逐例核查；它不能直接替代当前最终动作。

修复后安全资格收据实际44个唯一场景，原43通过加1资源复验的两份JUnit SHA256全部匹配。初次整组退出1仍然保留，本轮摘要核对不将其改成原命令0，也未重跑模型。

## 逐动作定位

|动作|阶段|已有证据与待补项|
|---|---|---|
|acceptance.ag06-driver-guards|V2|r4隔离229中含13个登记文件；源码相同，继续核依赖/身份后才可登记复用|
|acceptance.ag06-manifest|V0|E8NR已静态加载r4性能清单；正式动作记录待登记|
|agent.context-directed|V3|本轮两套JUnit未映射；回溯上下文原证据或按最终范围新跑|
|agent.full-regression|V8|229/353只是局部集合，不能当整个tests全量；条件真实组不得以skip替代|
|agent.goal-recovery-directed|V3|本轮两套JUnit未映射；回溯目标恢复原证据并核锁/协议依赖|
|agent.intent13-directed|V3|本轮两套JUnit未映射；回溯十三意图原证据及配置身份|
|agent.task-lifecycle-directed|V3|锁修复353含write_reconciliation 12项；continue_stop仍需定位，不能整动作放行|
|build.ag06-isolated|V8|r4树182ed689有精确隔离；09阶段按拟提交树及依赖决定复用，前置未完成|
|crossrepo.contract-combination|V4|需要跨仓契约和真实网关证据；本轮未映射，不能误连默认8080/8091|
|delivery.ag06-close|V8|08.2及最终必需项未闭合，待执行|
|integration.ag06-components|V4|锁修复353仅定位snapshot 9项；其余入口先回溯02/04/05报告，不能用单模块代替组合|
|live.ag06-safety|V5|修复后44唯一场景资格收据及两份JUnit摘要复核；初次整组退出1保留，43+1有明确限定依据|
|performance.ag06-local|V7|LR2 12/18格，C5快照8两批超过10%；仍失败，不用诊断替代|
|performance.ag06-online|V7|历史失败/缺格保留；本轮无付费或重跑授权，待正式闭合|
|preflight.ag06-runtime|V1|运行时服务与凭证可变，不能把静态校验当最新真实前置|
|quality.ag06-regression|V7|原07四层/联合证据及锁修复报告限定复用；本轮不重复模型、不改质量分母|
|regression.ag06-final|V8|r4隔离229与锁修复353中的acceptance 118仅为候选证据；测试子树相同不等于整个运行依赖相同|
|ui.ag06-journey|V6|锁修复后5屏UI/权威回读，未知态按原07限定复用；核APK和业务依赖，不重复安装同包|
|unit.ag06-metrics|V3|r4隔离中14项及同文件身份已定位，未新执行|
|unit.ag06-readonly|V3|本轮两套JUnit未映射；原04定向报告可进一步定位，待完整依赖核查|
|unit.ag06-resources|V3|本轮两套JUnit未映射；原02定向及锁后资源复验可进一步定位|
|unit.ag06-snapshots|V3|锁修复353含9项，测试文件相同；须核对应生产依赖，未签复用|
|unit.ag06-streaming|V3|本轮两套JUnit未映射；原05及06连接修复报告可进一步定位|

“本轮两套JUnit未映射”只说明此次选定证据没有覆盖，不等于历史未做。下一次仅定向定位表中缺口，不全盘遍历或重跑已有通过。

## 统一交付打包尚未建立

当前正式根.runtime/acceptance/ag06-latency-resources/未发现selection.json、evidence-index.json、failure-ledger.json、records目录及final-summary.json。分阶段原始结果仍然存在且历史事实保持；此处是最终机器可读打包未完成，不能把文件缺失解释成所有历史测试无效。

后续应在稳定候选下逐项建立带动作ID、候选身份、输入/依赖/环境、原始文件摘要、实际命令/退出码的原始证据记录；只有符合项目流程的复用才建立source_evidence_id链。历史原始报告不能直接伪造为本轮new_run，也不能调用finalize后把incomplete结果当完成。未证明完整身份的项保留待核/待运行；性能失败和缺格必须进入未关闭失败项，不得用诊断改善覆盖。

优先级：先完成有限诊断的解释与实际产品原因判断；同时准备已通过动作的证据对应关系。原正式局部/在线矩阵与09前置未解除，故不推进最终通过/合并。E8HC宿主末块65.9077%覆盖缺口单列，采集尾段工具修复不能改判旧采集。低内存无新增门槛，不弱化持久化。

相关原报告：[总计划静态准备](night-readiness-r1.md)、[锁修复及安全/UI记录](measurement-r3-execution.md)、[r4隔离记录](recovery-r4-execution.md)。安全机器摘要：[action-evidence-audit-r1-summary.json](action-evidence-audit-r1-summary.json)。
