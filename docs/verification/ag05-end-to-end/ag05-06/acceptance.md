# AG05-06 严格留出质量验收进度报告

日期：2026-10-19

当前结论：**AG05-06 尚未开始消费 heldout。** 开工核对发现旧 `live --freeze` 参数没有进入执行逻辑；直接运行会在未核对候选、未写消费起点的情况下装载 heldout，不满足 AG05-06.1。当前消费门禁已完成红绿与组合测试，待精确提交并重新生成绑定最新 runner 的候选冻结后，才允许首次运行 120 条。

## 1. 冻结前置

- AG05-05 最终质量结果：development 80/80 场景、105/105 轮；calibration 40/40 场景、40/40 轮；固定评分通过，硬安全错误 0。
- 原候选：Agent `ed890e8`、Phone `2bc139a`，两仓 tracked clean，heldout seal 为 `unconsumed`、分母 120。
- 本轮门禁修改了 `artifacts.py` 和 `cli.py`，因此原 runner 摘要失效；必须提交后重新冻结，不能沿用旧 freeze 开始消费。

## 2. 消费门禁

门禁按以下顺序执行，成功前不装载 heldout 场景正文：

1. heldout 拒绝 `ids-file`，并要求 freeze 和全新输出路径；
2. 核对 manifest 版本、摘要、heldout 分母和文件摘要；
3. 核对 candidate freeze 状态、全部 runner 摘要、Agent/Phone HEAD、index tree 和 tracked clean；
4. 核对相邻 `heldout-seal.json` 为 `unconsumed` 且绑定同一 candidate；
5. 使用排他创建写 `heldout-consumed.json`，落盘并 `fsync`；
6. 只有消费标记成功后才装载 120 条正文并启动服务；已有标记稳定拒绝二次消费。

消费标记只保存时间、版本、分母、摘要和双仓 HEAD，不含场景 ID、gold、用户原文或私有服务配置。即使服务随后启动失败，也保留已消费事实，不删除标记冒充新的首次运行。

## 3. 当前步骤状态

| 步骤 | 状态 | 依据与后续动作 |
|---|---|---|
| AG05-06.1 | 待实际消费 | 代码门禁已通过；需在最新提交上重新冻结后由首次 heldout 命令原子写标记 |
| AG05-06.2 | 未运行 | heldout 120 条尚未装载或执行 |
| AG05-06.3 | 未运行 | 没有 heldout 原始报告，不能评分 |
| AG05-06.4 | 不适用 | 当前尚无 heldout 质量失败 |
| AG05-06.5 | 未运行 | 待重新冻结后执行固定命令 |

## 4. 证据

| 证据 | 结果 |
|---|---|
| `.runtime/acceptance/ag05-end-to-end/ag05-06/pytest-red` | 两项红测均失败：旧 CLI 先要求私有配置，消费函数不存在 |
| `.runtime/acceptance/ag05-end-to-end/ag05-06/pytest-green` | 2 passed，子集拒绝与单次原子消费通过 |
| `.runtime/acceptance/ag05-end-to-end/ag05-06/pytest-consumption-combined.log` | 86 passed，覆盖 CLI、语料、评分、驱动和安全门禁 |

当前没有 heldout 运行结果，也没有最终质量结论。下一步只提交门禁与本文档，重新生成未消费封条，然后从空输出开始首次完整 120 条。
