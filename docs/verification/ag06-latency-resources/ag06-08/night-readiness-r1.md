# AG06夜间总计划准备：E8NR

2026-10-25，起点bd1d13fc88078535965b177035587070f689d0d6 / Phone e65a7b8。此次仅静态校验与原证据核查，模型0、数据库业务0、快照0。AG06保持40/49，08.2快照原10%阻塞，未执行或勾选09。

## 新核查结果

1. r4任务清单20份冻结引用的实际文件原字节SHA256全部匹配，包括规格、冻结计划、阈值、动作策略、恢复输入和四份数据集；没有只核七份核心文件而漏掉其余依据。性能manifest-r4加载成功。
2. 显式r4策略下V0静态校验成功。使用原CLI加载/校验函数，把输出单独写入night-readiness-r1/v0-r4，未覆盖正式证据目录的manifest。19个必需动作加递归前置共23个动作；未执行任何run/preflight/finalize。
3. 默认verification-policy.yaml与r4策略有9个动作参数不同。只指定r4任务清单不会自动选择r4动作策略；后续任何正式验收入口必须同时传--policy config/acceptance/verification-policy-ag06-r4.yaml。旧默认策略保留历史用途，不修改冻结依据。
4. 当前service/conversation/intent/dag/goals与锁修复隔离提交941e26f完全相同；当前service/conversation/intent/dag/goals/config/tests七个Git子树均等于已验证精确树182ed689499e7a53254dff2b2d9da72423f1feb0。原registered-isolated.xml实际229个唯一测试、失败/错误/跳过0，SHA重新核验。此次是复核旧证据，未再次跑229项。
5. 不能笼统称“相对07产品未改”：相对07基线8441abe，conversation/task_store.py确实增加唯一活动键锁定位；Phone相对c20b94a增加完成事务观测及测试。锁修复后的44安全闭合、5屏UI及Spring定向证据才是受影响路径的复用来源。Android当前子树与e65a7b8 UI版本一致。

## 后续证据选择表

|范围|已有依据与限制|接下来动作|
|---|---|---|
|局部18格|最新LR2只完成12格，C5快照8两批+22.6388%/+39.9305%，C20六格未运行|保持失败；有限诊断不替代正式门槛，本夜不再采集|
|在线18格|历史失败及缺格保留；单次有上限诊断不是矩阵|不自动付费，不拼接旧格；条件与授权满足后另按完整冻结矩阵执行|
|原07质量|路由、提示词、十三意图和质量输入未受锁修复影响；后续已有报告限定复用|最终按具体输入/消费者核查，不能把质量分数替代事务安全|
|锁修复安全/UI|measurement-r3-execution记载44唯一安全（43原运行+1资源复验），5屏新UI及权威回读；未知态UI因blocked分支/Android未变限定复用|使用修复后证据；旧07同产品树概括不能覆盖该修复|
|229项驱动/精确隔离|原树182ed689七子树一致，JUnit229唯一、零失败/跳过|可作为该范围复用依据；它未覆盖整个tests及全部最终动作|
|最终Agent全量|agent.full-regression指向tests；crossrepo包含真实网关测试，RUN_AGENT_LIVE未开会skip；MySQL夹具AG03_TASK_MYSQL_CONFIG未设会skip且固定13326|逐项核真实环境归属和费用；不能盲开变量使用其他任务服务，也不能把skip当必需通过|
|最终驱动|regression.ag06-final运行tests/ag06_performance及tests/acceptance，依赖performance.ag06-online|待前置通过；旧229不包括整个acceptance范围，不提前勾选|
|隔离构建|build.ag06-isolated依赖regression.ag06-final；当前产品/测试子树可证明与旧隔离相同|09时按精确拟提交树/依赖归档核查，有效证据可限定复用；不为文档重复构建|
|交付/清理/合并|原任务未完成，无本轮新APK|必需项全闭合后再报告并请求当次master合并|

## 固定后续入口

```powershell
python -m tests.acceptance.cli validate config/acceptance/tasks/ag06-latency-resources-r4.yaml --policy config/acceptance/verification-policy-ag06-r4.yaml
```

这里只列安全静态校验入口；后续run须保留相同任务及显式策略，并先核动作依赖/环境。validate成功只代表清单有效，不代表已运行任何性能、模型、UI、服务或最终测试。本轮用独立证据根调用同一校验函数，详细身份见安全摘要。

实际命令：run_python.py audit_night_readiness.py及verify_night_readiness.py均退出0；前者只读YAML/文件，后者只读Git/JUnit/清单，未发业务或模型请求。当前与476935d以来产品/配置/测试无差异；双master不变。报告先于动态计划与共享更新。

下一步继续现有等待证据离线汇总，检视是否存在尚未测量的具体产品差异；若没有证实缺陷，不制造补丁或反复采样。可以验证诊断工具及准备未来执行步骤，但原必需门槛和费用边界保持。本夜1320真实保存回读额度已耗尽。

安全摘要：[night-readiness-r1-summary.json](night-readiness-r1-summary.json)。
