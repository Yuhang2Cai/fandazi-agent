# AG05-03 分层适配与确定性回放验收报告

日期：2026-10-18

当前结论：**AG05-03.1—AG05-03.5 全部通过。** 本步骤只证明四层诊断适配边界和 240 场景结构回放成立；真实模型、Spring、MySQL 业务执行及联合质量仍由 AG05-04 以后验收。

## 1. 实现范围

- 生产请求投影只携带用户原文、合成用户/会话/task/run/epoch 作用域和来源消息 ID；`scenario_id` 留在评测信封，`gold`、`expected`、`gold_source` 不能进入生产输入。
- 诊断适配器直接复制真实 `IntentDecision` 的意图、置信度、来源链、回退原因、模板/规则版本和耗时，不重新分类；上下文必须同时提供对象、限制、纠正和未完成事项。
- task/run/goal/action/effect/generation 版本均为必填；缺失时拒绝推断。工具事件必须属于调用方冻结的授权集合，业务差异只接受 `spring_readback` 或 `mysql_readback`。
- 结构回放顺序遍历 development 80、calibration 40、heldout 120，共 240 个唯一场景和 401 个用户轮次；heldout 只输出 ID、数量和结构状态，不输出 gold、质量分或失败归因，业务写入计数为 0。

## 2. 首次失败与环境修复

稳定接口占位阶段的 12 项适配/回放测试全部在目标函数抛出 `NotImplementedError`，退出码 1，证明失败落在计划要求的边界，日志为 `.runtime/acceptance/ag05-end-to-end/ag05-03/red.log`。

首次组合运行得到 **103 passed, 3 skipped**；3 项均因未配置 `AG03_TASK_MYSQL_CONFIG` 跳过。随后创建任务专用 `ag05-mysql` 容器、使用本地忽略目录中的新生成凭据加载 9 份业务 Schema，并把私有配置路径传给测试，最终消除全部跳过。

一次复跑在收集前因未设置计划统一要求的 `PYTHONUTF8=1` 而按系统 GBK 解码 `pytest.ini` 失败；该命令错误保存在 `collection-failure-missing-pythonutf8.log`，没有计为产品测试失败。按计划恢复 UTF-8 环境后，同一固定命令成功。

## 3. 实际验收结果

固定定向命令：

```powershell
$env:PYTHONUTF8='1'
$env:AG03_TASK_MYSQL_CONFIG='<任务私有配置路径>'
python -m pytest tests/ag05_evaluation/test_adapters.py tests/ag05_evaluation/test_replay.py tests/test_intent_orchestrator.py tests/test_context_intent_rule_matrix.py tests/test_task_continue_stop.py tests/test_goal_recovery.py -q -ra --basetemp .runtime/acceptance/ag05-end-to-end/ag05-03/pytest
```

实际结果为 **106 passed，0 skipped，耗时 12.66 秒，退出码 0**。适配器最终定向复验另有 12 项全过。`python -m tests.ag05_evaluation.cli replay --manifest ...` 返回 `status=passed`、`total=240`；输出 `replay-structure.json` 记录 80/40/120、401 轮和业务写入 0。生产模块与测试目录的 `compileall` 退出码为 0，AG05 manifest 校验返回 `status=valid`。

精确实现提交为 `af8d66f8660f24800220b85585dbf95aa0d84b6a`（`test: 接入 AG05 分层诊断回放`）。

## 4. 步骤判定

| 步骤 | 状态 | 结论依据 |
|---|---|---|
| AG05-03.1 | 通过，新运行 | 12 项红测命中占位边界；gold 注入、工具扩权和非权威业务来源均有固定失败断言 |
| AG05-03.2 | 通过，新运行 | `IntentDecision` 来源链及四类上下文事实由适配器原样复制；既有意图与上下文定向测试通过 |
| AG05-03.3 | 通过，新运行 | task/run/goal/action/effect/generation 版本缺失即失败；生命周期与目标恢复测试含真实 MySQL 后 0 跳过 |
| AG05-03.4 | 通过，新运行 | 240 个唯一 ID、401 轮、三切分分母准确；heldout 为 `structure_only`，业务写入 0 |
| AG05-03.5 | 通过，新运行 | 固定组合 106 项全过，Python 编译、manifest 和精确差异检查通过 |

## 5. 五维结论

- **需求符合性：通过（AG05-03 范围）。** 评测身份与生产输入分离，适配层不能补 gold、扩权或把模型文案当业务事实。
- **代码质量：通过。** 输入校验、投影、版本保留、来源约束和结构回放职责分开；新增代码与测试使用中文说明。
- **实际运行：通过（确定性与数据库定向）。** 106 项组合测试和 240 场景结构回放实际执行；数据库相关测试没有跳过。
- **源码可构建性：通过（Python）。** 相关生产目录和测试目录完成字节码编译。
- **质量与性能：未形成产品结论。** 本步骤未调用真实模型或业务服务，也未测联合质量和性能。

下一步进入 AG05-04，先以低成本前置检查确认 decision 模型、重模型、专用 MySQL、Spring 和端口，再构建不读取 gold 的真实链路驱动并运行 16 条冒烟。
