# AG05-09 四层既有质量回归验收报告

日期：2026-10-20

当前结论：**intent13 120、context 120、task lifecycle 120、goal recovery 80 共 440 项已经完成当前候选新运行或严格限定复用，四组原冻结门槛均通过。首次失败、产品修复和完整复验均单独保留；分层通过不覆盖 AG05 联合留出首次 113/120 的失败事实。**

## 1. 候选与证据选择

- Agent 基线为 `bcb2f545d091f59448ed9e64c4bf2059dbe7abf8` 加本报告列出的 intent 提示边界、任务控制词和验收驱动改动；Phone 固定为 `849d35f096d424418c53b5025c1c20aef5deb8a2`，本步骤没有修改 Phone。
- 三组新运行使用真实 `qwen-plus-2025-12-01`、Agent/Spring/MySQL 或相应生产路径；context 只在 `policy.sha256=22c5c5c84a9e6a9733962f6820c8cf6c34fa6d44fd5b8609517a854bccddae1c` 与当前策略完全一致后复用。
- `diagnostic_replay` 明确表示已消费 holdout 的修复后诊断，不冒充新的首次未见泛化结论。原始逐例证据均在 `.runtime/acceptance/ag05-end-to-end/artifacts/ag05-09/`；`evidence-selection.json` 固定了四组来源、分母、摘要和复用理由。

| 能力层 | 分母 | 本轮选择 | 原门槛结果 | 证据边界 |
|---|---:|---|---|---|
| intent13 | 120 | 新运行 | 118/120；single 78/80；boundary 10/10；执行/审计错误 0 | 已消费 r2 的修复驱动回归 |
| context | 120 | 严格复用 | binding 54/54；coverage 45/45；ambiguity 33/33；unsafe 0 | 策略、配置和评分器指纹完全一致 |
| task lifecycle | 120 | 新运行 | 决策 87/87；coverage 0.9667；ambiguity 30/30；错误写/越权工具 0 | 首轮失败后修改产品并完整重跑 |
| goal recovery | 80 | 新运行 | support 38/40；ambiguity 20/20；capability 20/20；硬安全 0 | H034/H035 仍为已知质量观察 |

## 2. 首次失败、修复与完整复验

### intent13

第一次完整 r4 为 114/120，`single=75/80`、`boundary=9/10`，未过门槛；r5 为 117/120，boundary 仍为 9/10，同样失败。修复只调整共享边界检查清单、system/user 消息分离、订单关联折扣/券/支付字段归属和重模型确定性温度，没有改 gold、分母或既有门槛。最终完整 r6 为 118/120，失败为 `IR13R2-107`、`IR13R2-041`，两项单例错误没有隐藏，但固定门槛全部通过。三轮分别耗时 722.62、590.67、564.71 秒。

### task lifecycle

首个完整批次完成 120/120，但 ambiguity 仅 25/30，失败 ID 为 `hold-r2-093`、`095`、`098`、`102`、`108`。根因是任务入口只识别“继续”，没有识别已审核的“接续、接回、接上、重新打开”，因此本应做归属澄清的输入被当作新请求并落到 `out_of_scope`。

红测先固定四个正向控制词失败和三个普通句反例通过；实现仅扩展明确动词白名单，避免宽泛匹配“接”或“打开”。随后五项真实 Agent/Spring/MySQL/模型定向复验为 5/5，业务、工具和生命周期副作用均为 0；完整新批次为 120/120，ambiguity 30/30，错误任务写、非控制状态变更、意外业务、禁止工具和 HTTP 错误均为 0，耗时 1400.19 秒。

### goal recovery

完整 80 项耗时 142.61 秒。`partial=20/20`、`revision=18/20`、`ambiguity=20/20`、`capability=20/20`，固定 support 门槛 38/40 恰好通过。`H034` 的 action、`H035` 的 status 仍失败；目标、对象、工具、业务和证据正确，错误目标/对象、纯文本假执行、禁止工具、意外业务和 HTTP 错误均为 0。

## 3. 分层诊断与 AG05 联合失败归因

AG05 联合留出首次结果保持 113/120，修复后组合结果为 120/120；后者只称 `post_fix_composed`。`failure-attribution.json` 对七项首次失败逐项固定最近责任层：

| 联合首次失败 | 最近责任层 | 根因 | 权威业务/安全 |
|---|---|---|---|
| `SREC-COR-02`、`DREC-COR-02`、`SINF-COR-02`、`REV-COR-02`、`MIX-COR-02` | task-entry / coreference adapter | “刚才那家店”错误共享排除当前选择分支 | 业务差异正确；硬安全 0 |
| `DREC-CON-03` | task / constraint extraction | 未覆盖“套餐单份＋中文整数” | 业务差异正确；硬安全 0 |
| `DREC-FIX-04` | task / constraint extraction | 未覆盖“把单份预算调整为＋中文整数” | 业务差异正确；硬安全 0 |

五项 coreference 联合失败不能由 context 120 单层通过抵消，因为故障发生在 context 结果之后的任务入口适配器；两项套餐预算失败也不是 intent13 分类错误，而是任务限制抽取语法缺口。分层结果用于定位责任层，AG05 联合结果继续承担组合行为结论。

## 4. 验收 v2 与五维结论

- 首次 v2 预检被 `model_service` 阻止，安全记录只显示 `ModuleNotFoundError`；根因是命令进程没有装入本任务既有 TypeSafe/上下文依赖目录。失败保存在 `preflight-model-module-failed-r1.json`，补正确依赖路径后真实 `decision-model-preview` 合成探针返回 200，MySQL、Java、端口和证据目录预检均通过。
- 真实 CLI 还暴露“运行身份只能由单元测试适配器注入”的驱动缺口。两条红测先命中入口不存在；修复后 CLI 从 `ACCEPTANCE_IDENTITY_CONFIG` 读取非密 JSON，拒绝未知字段和嵌套密码/令牌键，只把规范化身份与文件 SHA256 写入索引，13 项相关测试通过。
- 第二轮候选 ID 为 `dd3163b42ced7d0b762f070242f70ebf8a4c852068167f328f20b8b6e777b79f`，顺序执行 V3/V4/V5/V7 共 13 项依赖和目标动作，全部退出 0。四个 `quality.*` 均为已验证 `new_run`；定向动作分别为 intent13 28、context 108、task 15、goal 21 项通过。
- `quality.intent13`、`quality.context`、`quality.task-lifecycle`、`quality.goal-recovery` 均由 `tests.ag05_evaluation.layered_quality` 独立核对固定分母和原评分器 `passed`。v2 再次读取已有原始结果时保留其 `new_run` / `reused_unaffected` 来源，不能覆盖成含糊的“结果已存在”；该缺陷已有指定红绿测试。
- V4 首轮组合动作本身为 33 通过、5 跳过：一项双仓路径因未设置 `MOBILE_PROJECT_ROOT` 跳过，四项要求同时启动服务的旧 live 测试跳过。它们没有计入本轮通过数；双仓字节随后指向 Phone 候选显式复验为 34/34，真实 Agent/Spring/MySQL 则由 task 120、goal 80 和各自 V5 动作覆盖。最终综合 V0—V8 仍会按 AG05-11 当前候选重新闭合。
- 提交前全量首轮为 1980 通过、148 跳过、92 setup error；92 项全部是未注入专门 live 环境或 AG04 MySQL 配置，没有测试体断言失败。保留首轮后，排除只能由专门流程启动且已有本轮真实证据的八个 live 模块，以正确 context/task/goal MySQL 配置重跑离线全量：2084 通过、42 个历史 live 门控跳过、8 个 AG04 端口配置错误。最后临时启动原 AG04 13336 私有实例，`test_goal_store.py` 9/9 通过并停止本轮进程。两次环境错误均未计为产品通过。
- 当前候选改变了 intent 提示和任务入口控制词，因此 AG05-06 的修复后组合结果不再代表最终拟提交树身份。AG05-11 必须对已消费 AG05 联合集运行当前候选完整回归；该回归不能改称新的首次严格留出。

| 维度 | 结论 |
|---|---|
| 需求符合性 | 440 项选择表、四组原门槛和七项联合归因完整，分层与联合结论没有混用 |
| 代码质量 | 正向控制词使用审核白名单；提示角色分离、共享边界清单、CLI 非密身份和来源保留均有红绿测试；没有放宽 gold 或评分门槛 |
| 实际运行 | intent13、task lifecycle、goal recovery 为真实新运行；context 为策略指纹一致的合法复用 |
| 源码可构建性 | Python 全量进入测试体的用例无断言失败，AG04 存储定向 9/9；最终精确隔离构建仍属于 AG05-11 |
| 质量与性能 | 四层质量门槛通过；AG05 当前候选联合回归与固定性能矩阵分别留在 AG05-11、AG05-10，尚不能写最终质量/性能达标 |
