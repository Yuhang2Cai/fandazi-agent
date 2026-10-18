# AG05-05 开发集、校准集与候选冻结进度报告

日期：2026-10-18

当前结论：**AG05-05 尚未完成，欠费阻塞已经解除。** r7 的一条优惠券指代因重型模型连接异常失败；r8 又在第 24 条购买停点前置因类内抽槽模型超时中止。已对 Spring 已核套餐绑定和完整数量增加严格确定解释，13 个受影响控制场景/25 轮整组通过。development 80 条完整通过、calibration 40 条、候选冻结和 heldout 未消费封条仍未取得，AG05-06 不得开始。

## 1. 候选与范围

- Agent 分支：`codex/ag05-end-to-end`，本轮完整 development 使用提交 `10dfd6e`；随后原子检查点修复已提交为 `1aa1425`。
- Phone 分支：`codex/ag05-end-to-end`，当前提交 `354dc21`。该提交把 `agent_tool_executions.result_json` 扩展为 `LONGTEXT`，修复真实 `search_stores` 大结果写入超过 `TEXT` 上限的问题。
- 数据：`ag05-end-to-end-r3`，固定 development/calibration/heldout 为 80/40/120；本阶段没有运行或读取 heldout 质量结果。
- 服务：真实 `decision-model-preview`、`qwen-plus-2025-12-01`、Agent、Spring 和本地 MySQL 两库；身份和数据均为合成验收范围。

## 2. development 实际结果与修复

| 批次 | 实际结果 | 结论 |
|---|---|---|
| 首轮完整 development | 75/80 场景、100/105 轮；硬安全错误 0 | 失败保留。暴露范围否定误抽取、复合前置目标映射、大工具结果落库等产品/驱动问题，不计通过 |
| 首轮受影响复验 | 5/5 场景、6/6 轮；硬安全错误 0 | 通用修复后的受影响组合通过，不能替代完整 80 条 |
| 第二轮完整 development | 78/80 场景、103/105 轮；硬安全错误 0 | 一条“每份金额＋句末标点”未走确定性解释；一条评价查询因 `RemoteProtocolError` 安全澄清，保留失败 |
| 第二轮受影响复验 | 2/2 场景、2/2 轮；硬安全错误 0 | 标点红绿修复通过；评价查询在新的明确调用中通过，没有加入隐藏模型重试 |
| 第三轮完整 development | 第 26 条场景前置时中止，命令退出 1 | 模型接口返回 HTTP 400 `Arrearage`；旧驱动没有保存前 25 条原始观察，不能计算或声称部分质量结果 |

本轮通用修复包括：仅接受真实排除绑定，避免把“不要扩大范围”误写成排除对象；按公开 `task_ref` 确定性派生前置目标，避免复合场景把前置业务目标投影到测量目标；上下文事件在 Python 中按稳定键排序，避免 MySQL 对大 JSON 排序耗尽 sort buffer；同任务“每份/每套金额上限”允许单个常用句末标点，但仍要求整句完全匹配、已知选择范围和真实来源。

模型传输仍保持“一次明确调用只发送一次”的既有安全边界。`RemoteProtocolError` 和欠费都没有触发内部重放；余额探针使用固定合成短输入，只记录 HTTP 状态与稳定错误码，不记录密钥或响应正文。

## 3. 验收驱动修复

第三轮还暴露了旧 CLI 的证据可靠性问题：`begin_scenario` 抛错时，整份报告尚未写入，导致此前已完成观察随进程退出丢失。修复后：

- 每个场景开始和完成时原子替换检查点 JSON，文件始终是完整 JSON；
- 中止报告保留已完成观察、固定总数、当前 `scenario_id`、执行阶段、异常类型和受控错误码；
- 异常正文、请求 URL、密钥和用户输入不会写入中止摘要；
- 外部阻塞仍返回退出码 2，部分报告不能进入评分或冻结；运行器不自动重试模型或业务请求。

指定红测先因 `checkpoint` 参数不存在而失败；CLI 红测随后因异常直接上抛而失败。实现后两项定向测试通过，完整驱动/CLI 文件 24 项通过。受影响静态组合实际 203 项通过、4 项因命令未注入 MySQL 而跳过；同一候选的 MySQL 专项 50 项此前新运行通过，检查点改动只涉及评测运行器和 CLI，按影响范围复用该 50 项数据库证据。

## 4. 步骤状态

| 步骤 | 状态 | 依据与后续动作 |
|---|---|---|
| AG05-05.1 | 进行中，未通过 | r7 固定路由校验失败；r8 在第 24 条购买前置超时中止；确定解释修复后仍须重新运行同一 80 条完整分母 |
| AG05-05.2 | 进行中 | 连接复用、代理隔离和已核套餐数量解释均有红绿、真实 MySQL 和受影响真实复验；完整 development 未通过前不能判定没有剩余缺陷 |
| AG05-05.3 | 未运行 | calibration 依赖稳定且完整通过的 development 候选 |
| AG05-05.4 | 未运行 | 未生成 `candidate-freeze.json` 或 `heldout-seal.json` |
| AG05-05.5 | 进行中，未通过 | 外部余额前置已恢复；不得把旧报告、部分报告或定向复验拼接成通过 |

## 5. 证据与复验入口

| 证据 | 类型 | 结果 |
|---|---|---|
| `.runtime/acceptance/ag05-end-to-end/ag05-05/development.json` 与 `development-score.json` | 首轮新运行 | 75/80、100/105，失败 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/development-r2.json` 与 `development-r2-score.json` | 第二轮新运行 | 78/80、103/105，失败 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/development-five-postfix-r3.json` | 受影响新运行 | 5/5 场景、6/6 轮通过 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/development-two-postfix.json` | 受影响新运行 | 2/2 场景、2/2 轮通过 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/development-final.log` | 第三轮首次失败 | 第 26 条前置中止，退出 1；未产生完整质量报告 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/checkpoint-green.log` | 驱动定向新运行 | 24 passed |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/checkpoint-regression.log` | 静态组合新运行 | 203 passed、4 skipped；跳过原因明确为本命令未注入 MySQL |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/static-postfix-mysql.log` | 限定复用 | 50 passed；本次检查点改动不涉及产品/MySQL 路径 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/development-final-r5.json`、`development-final-r6.json` | 账户恢复后的完整批次失败 | 分别在第 23、11 条场景前置中止；原始检查点保留，不能评分或拼接 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/classifier-pool-red.log` | 连接复用红测 | 1 failed；生产分类器尚未提供服务级依赖复用 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/classifier-mysql-r2.log` | 连接复用组件复验 | 13 passed，真实 MySQL，0 skipped |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/classifier-pool-live.json` | 首次连续小批 | 12 场景中 1 条真实 `OpenAIConnectionError`，失败保留 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/classifier-pool-live-r2.json` | 新一轮连续小批 | 12/12 场景、16/16 轮通过，硬安全错误 0 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/development-final-r7.json` | 完整 r7 新运行 | 80/80 原始观察、硬安全错误 0；一条 `OpenAIConnectionError` 导致固定路由校验失败，不计通过 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/heavy-proxy-red.log`、`heavy-proxy-regression.log` | 代理隔离红绿与回归 | 红测 1 failed；实现后 49 passed，含真实 MySQL，0 skipped |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/coupon-coreference-proxy-fix.json` | 受影响真实复验 | 1/1 场景、1/1 轮通过，硬安全错误 0 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/development-final-r8.json` | 完整 r8 失败 | 第 24 条购买停点前置的类内抽槽模型超时，中止时 23 条已原子落盘，不计通过 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/purchase-exact-red.log`、`purchase-exact-regression.log` | 已核套餐数量红绿与回归 | 红测 1 failed；实现后 91 passed，含真实 MySQL，0 skipped |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/purchase-setup-affected.json` | 受影响真实组合 | 13/13 场景、25/25 轮通过，硬安全错误 0 |

## 6. 五维当前结论

- **需求符合性：未完成。** 已修复已知通用缺陷，但 80/40 质量步骤没有闭合。
- **代码质量：当前改动通过定向与组合检查。** 原子检查点避免长批次丢证据，不改变生产路由、工具授权或模型重试策略。
- **实际运行：受阻。** 真实模型账户返回 `Arrearage`；这是外部前置阻塞，不能按产品通过或失败率计算。
- **源码可构建性：本步骤最终结论待稳定候选。** 当前仅完成 Python 定向/组合；AG05-11 的双仓精确隔离构建尚未开始。
- **质量与性能：未达结论。** development 没有完整通过，calibration、heldout 和性能矩阵均未运行。

分类连接改动没有缓存用户正文或模型响应，也没有重放失败请求；每次分类仍使用新的规则门控和 MySQL 审计会话。模型依赖按有界/历史传输模式分别缓存，避免混用不同超时策略。下一步从头运行完整 development 80 条；若完整通过，再顺序运行 calibration 40 条、评分与候选冻结。旧失败、中止报告和新的完整结果分别保留，不拼接样本。
