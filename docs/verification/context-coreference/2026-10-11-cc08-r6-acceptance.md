# CC-08 修复后策略r6按步骤验收

本报告只证明合成质量门槛和冻结源码可运行；不代表生产98%保证，不开启生产新增留存。

## 冻结输入与预期

- Agent前置提交00c242350127cf7d984931c35aefb098ea0d1506；母分支master7487751815a1c8166271f3892ad10f8a35f69c1a未合入。
- 策略摘要22c5c5c84a9e6a9733962f6820c8cf6c34fa6d44fd5b8609517a854bccddae1c；解析器deterministic-context-r6、候选candidate-context-r4、提示candidate-reference-zh-r3。
- v6于2026-10-11 15:41:05 CST冻结40校准/120留出。校准SHA40587bf03b8709cfad7a870ee9bae329f3d471d57d092490ff7fd738a6c94ff7，留出SHA6908cdc2cc88d5fa23727abe1f4947cde971f862972a8e18af34b0a76637a175。
- 15:44:26 CST先冻结cc08-policy-r6.json，再首次运行留出。固定qwen-plus-2025-12-01、阈值.98、并发1、单次真实HTTP；98%准确/80%覆盖/95%必要澄清/unsafe0及预算观测完整门槛不变。
- v5首轮有1次RemoteProtocolError，53/54真实请求成功，点估计虽达标，在线观测不完整，未发布；完整原结果保留。v6新原句/新身份在任何本轮模型调用前固定；同模板相关性仍存在。

## 实际结果

|维度|校准|首次留出|
|---|---:|---:|
|场景|40|120|
|真实模型请求/成功|27/27|54/54|
|绑定准确|35/35|54/54|
|明确对象覆盖|26/27|45/45|
|必要澄清|9/9|33/33|
|unsafe绑定|0|0|
|prompt/completion token|35806/3765|75362/5956|
|在线完整/预算观测|通过|通过|

真实运行入口：`python tests/run_context_coreference_evaluation.py --split calibration/heldout --mode active --online --config config/context_coreference_evaluation.yaml --dataset-root tests/fixtures/context-quality-v6 --concurrency 1`；留出另传`--freeze docs/verification/context-coreference/cc08-policy-r6.json`，输出分别为tests/results/cc08-quality-v6-calibration-r1.json与cc08-quality-v6-heldout-r1.json，两命令退出0。模型配置文件路径来自任务授权环境，密钥不进入结果或本报告。

留出准确率Wilson95%区间下界93.36%、覆盖92.13%、必要澄清89.57%。相近模板和改写相关，点估计达标不能推出生产准确率达到98%，生产启用需另行验证。

## 源码、质量与实际运行

- 最早详情绑定只使用实际成对tool_call/tool_result、已核验对象和同scope来源，source_gap、排除、选择冲突保持拒绝；6项新增场景指定红断言后，组合51通过。
- 数量候选裸数字无单位仍拒绝；明确要求完整原文单位后20定向通过。规划字段混写只补生成约束，不修补非法计划；27定向通过。
- 发布门槛重新计算金标/分母、策略及7文件原始SHA、实际成功请求、budget观测，严格校验cc08-release-r6.json通过。四开关默认false，合成启用仍要求本地独立库和逐scope白名单。
- 隔离候选`.runtime/cc10-candidate-r8`树SHA0b06851950f0198847f80ac5b4d02a8c032eba2595fd7f4f4fa847ae6b0cf755；在隔离目录运行上下文/指代/账本/摘要/事实及DAG规划定向集合350通过、0跳过、64.60秒、退出0；compileall conversation/service/dag/evaluation退出0。
- 证据`.runtime/context-coreference/cc10-r8-isolated.log`、cc10-candidate-r8-freeze.json；冻结源码实际启动8093/8095，health的sourceRoot核对为r8。实际远期/纠正/复合链路及性能留在CC-10另验收，本报告不冒充已完成。

结论：CC-08合成质量阻塞在r6解除；历史失败和观测缺失保持原事实。模型绑定生产开关未开启，CC-10/CC-11未完成，未合入master。


后续闭合记录：CC-10真实链路/控制性能/R4新留出及最新UI、CC-11精确构建与提交已完成，详见CC-11验收报告。原v6合成质量指标、有限样本限制及默认生产关闭结论不变；质量修复纳入Agent源提交`ea4ab99e8de6a5b437518b63e528b076ae2bcd20`。
