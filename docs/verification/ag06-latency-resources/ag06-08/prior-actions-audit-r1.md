# AG06：共享前置历史证据及单项跨仓文件复验

2026-10-25，起点0fe1b8c。定位意图、上下文、任务继续及跨仓的历史原始证据，并新运行一次纯文件双仓核对，1项通过、0跳过。模型/业务/快照均0，未运行旧真实网关组。AG06仍40/49，本报告不是正式动作放行。

## 原始证据事实

AG05工作树原agent-full-r2-junit.xml实际2167唯一场景：2109通过、15失败、43跳过、0错误。另一个无r2后缀的XML只有1个收集错误，不能误拿它或只看文件名断言全量通过。旧15失败后来按原报告修复复验，但本次保留原XML状态，不把整文件改成passed。

下表只列当前关心的模块。最后一列是相对AG05报告产品HEAD8c9e919的静态本地导入差异数，不是原JUnit精确运行身份证明，也不等于实际所有用例都受影响。

|模块|旧通过|旧跳过|静态导入变化文件数|
|---|---:|---:|---:|
|test_context_intent_rule_matrix.py|78|0|0|
|test_coreference_rules.py|30|0|0|
|test_intent_orchestrator.py|12|0|2|
|test_intent13_output_contract.py|16|0|0|
|test_task_continue_stop.py|3|0|21|
|test_task_write_reconciliation.py|12|0|5|
|test_cross_repo_contracts.py|33|1|0|
|test_agent_service_e2e_live.py|0|4|0|

上下文78/30及输出契约16的静态本地导入未见变化，相关intent_templates、conversation_intent_policy、local_exact_intents三份配置Git身份也相同。第三方依赖、自动夹具、原精确运行树和环境仍未完整核定，不能仅凭此自动登记复用。

意图编排相对AG05新增阶段观测，故不能直接沿用旧12项。已定位后续AG06-02/consumers-r1.xml中的12项，整份107唯一场景原始证据有效；静态导入23文件相对02阶段收尾与当前相同，缩小后续身份核查范围。仍须区分阶段收尾提交与实际执行冻结。

任务继续的静态依赖有21处变化，未知写回查有5处；后者已有锁修复353中的12项候选证据，前者不能以原AG05三项直接放行。应沿实际生产调用与后续安全组合确定需补的场景，不靠用例名称相同省略复验。

## 新运行：双仓受控契约字节核对

旧跨仓模块33通过/1跳过，跳过项为未设置MOBILE_PROJECT_ROOT的权威副本比较。该测试只读取本地文件，没有模型、服务或数据库依赖，故本轮预登记只补这1项、45秒上限、不重试；显式当前Phone工作树，PYTEST_DISABLE_PLUGIN_AUTOLOAD=1。共享production_chain不是自动夹具，本轮没有请求它。

执行tests/test_cross_repo_contracts.py::test_local_copies_match_mobile_authority_when_configured，pytest退出0，JUnit恰好1个指定场景，0失败/错误/跳过。运行前记录Agent/Phone HEAD及测试/conftest摘要，运行后再次核对8份Agent副本与Phone权威文件原字节相同，Phone HEAD/工作树及两边契约未漂移。8对SHA单列为事后核验，不改称事前冻结。

该结果只补纯文件身份缺口。旧4项test_agent_service_e2e_live由于RUN_AGENT_LIVE未开启全部跳过，仍未在本轮运行；同名跨仓动作还包含这些运行时场景，故不能把1项通过称为整个跨仓组合通过。现有其他真实安全/UI链路按各自场景范围复用，不能无场景映射就替代这4项。

## 后续与边界

历史证据定位已覆盖原表剩余的共享模块；待办从“找报告”收敛为精确执行身份、配置/环境、具体修改影响及真实组合缺口。不要继续泛扫或重跑全部旧测试。

正式索引尚未建立的事实保持；新增单项原始XML/日志可作为候选证据，不能伪造整个action的new_run。原局部10%两批失败、在线缺格/失败、宿主尾覆盖缺口均保留。本夜真实快照1320额度已耗尽，不自动矩阵/付费、不合master。

命令audit_prior_actions.py退出0（其中唯一pytest子进程0），其它工作为只读解析/Git/摘要；未修改产品源码、配置、构建或APK。报告先于计划回写，原始AG05工作树未修改。相关：[动作映射](action-evidence-audit-r1.md)、[组件身份边界](component-evidence-audit-r2.md)、[AG05原报告](../../ag05-end-to-end/ag05-11/acceptance.md)。[安全摘要](prior-actions-audit-r1-summary.json)。
