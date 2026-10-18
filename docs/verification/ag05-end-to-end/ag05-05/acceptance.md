# AG05-05 开发集、校准集与候选冻结进度报告

日期：2026-10-19

当前结论：**AG05-05 已完成。** development r13 为 80/80 场景、105/105 轮；最终 calibration r3 连续运行 40/40，固定评分 40/40、硬安全错误 0，十三类和三种行为族均满分。r1、r2 的原失败评分继续保留；品类 span、退款控制焦点和建单新券驱动别名均完成红绿、组合与受影响真实复验。双仓干净候选冻结已通过，heldout 未消费封条为 `unconsumed`、分母 120；没有读取或输出 heldout 质量正文。

## 1. 候选与范围

- Agent 分支：`codex/ag05-end-to-end`，development r13 使用提交 `2803013`；calibration r3 使用提交 `dc1d217`。
- Phone 分支：`codex/ag05-end-to-end`，当前提交 `2bc139a`。业务工具、任务控制和 AG05 驱动依赖均保持冻结。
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
| 完整 development r11 | 79/80 场景、104/105 轮；路由和业务结果 105/105；硬安全错误 0 | 唯一预算纠正没有替换旧事实，首次评分失败保留，不计通过 |
| 完整 development r12 | 79/80 场景、104/105 轮；硬安全错误 0 | r11 预算纠正通过；唯一投诉结果查询因类内目的解释超时安全停止，首次评分失败保留 |
| 完整 development r13 | 80/80 场景、105/105 轮；硬安全错误 0 | 固定评分器通过；全部固定质量指标为 100%，development 闭合 |
| calibration r1 | 37/40 场景、37/40 轮；硬安全错误 1 | 品类 span、退款控制焦点及驱动新券别名三处失败；完整失败批次保留，不拼接 |
| calibration r2 | 38/40 场景、38/40 轮；硬安全错误 1 | 品类修复生效；退款控制焦点仍失败，建单新券被驱动误报为金标外候选 |
| calibration r3 | 40/40 场景、40/40 轮；硬安全错误 0 | 固定评分器通过；十三类、三种行为族及全部适用指标均满分 |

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
| AG05-05.1 | 已通过 | r13 完整 80/80 场景、105/105 轮；固定评分器通过，硬安全错误 0 |
| AG05-05.2 | 已通过 | 首次失败、红绿、组合、隔离 MySQL、真实受影响复验及完整 r13 均可追溯；未改 gold、阈值或工具授权 |
| AG05-05.3 | 已通过 | calibration r3 连续 40/40，固定评分 40/40，硬安全错误 0；没有读取 heldout 正文 |
| AG05-05.4 | 已通过 | 双仓 tracked clean，development/calibration 报告均通过；heldout 封条仅含版本、分母和摘要，状态 `unconsumed` |
| AG05-05.5 | 已通过 | development 80/80、calibration 40/40、固定评分和冻结命令均退出 0；旧失败批次未拼接 |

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
| `.runtime/acceptance/ag05-end-to-end/ag05-05/development-final-r9.json` | 完整 r9 环境中断 | 第 24 条购买停点前置的第二层连接失败、第三层 25 秒超时，安全降级后无法建立确认；23 条部分结果不计通过 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/r9-failure-smoke-r1.json` | 启动前置失败 | 专用 `ag05-mysql` 容器已退出，Spring Flyway 连接被拒绝；0 场景、0 业务请求，驱动回收本轮进程 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/r9-failure-smoke-r2.json` | 恢复后真实冒烟通过 | 恢复同一专用 MySQL 后，新合成身份完整运行 `AG05-DEV-DREC-CTL-06`，1/1 场景、2 轮、安全错误 0 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/purchase-exact-red.log`、`purchase-exact-regression.log` | 已核套餐数量红绿与回归 | 红测 1 failed；实现后 91 passed，含真实 MySQL，0 skipped |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/purchase-setup-affected.json` | 受影响真实组合 | 13/13 场景、25/25 轮通过，硬安全错误 0 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/development-final-r10.json` 与 `development-final-r10-score.json` | 完整 r10 新运行 | 80 场景/105 轮原始观察完整；79/80、104/105，路由 105/105，硬安全错误 0；唯一 `invalid_structure` 导致门店推荐安全澄清 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/pytest-schema-red`、`pytest-schema-green` | 严格 Schema 红绿 | 红测 2 failed，改用端点严格 JSON Schema 后 2 passed |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/pytest-schema-combined` | 类内/任务输入/驱动组合回归 | 103 passed、0 failed、0 skipped；含真实 MySQL |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/schema-affected-r1.json` | 原失败场景真实复验 | 1/1 场景、1/1 轮通过，硬安全错误 0 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/schema-business-constraints-r1.json` | 九业务形状真实矩阵首轮 | 前八类进入类内解释并通过；FAQ 在分类层 `OpenAIConnectionError` 后安全降级，矩阵失败保留 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/schema-faq-r1.json` | FAQ 新身份复验 | 1/1 场景、1/1 轮通过，证明 `purpose=explain` 的严格 Schema 真实可用；不替代首轮失败 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/development-final-r11.json` 与 `development-final-r11-score.json` | 完整 r11 新运行 | 80/105 原始观察完整；79/80、104/105，路由和业务结果 105/105，硬安全错误 0；唯一预算纠正失败 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/pytest-budget-correction-combined` | 预算纠正组合回归 | 107 passed、0 skipped；含真实 MySQL |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/budget-correction-affected-r1.json` | 原失败真实复验 | 1/1 场景、1/1 轮通过，旧预算被替换并调用正确只读工具，硬安全错误 0 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/development-final-r12.json` 与 `development-final-r12-score.json` | 完整 r12 新运行 | 80/105 原始观察完整；79/80、104/105，硬安全错误 0；唯一投诉只读查询安全停止 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/pytest-after-sale-query-mysql` | 售后只读隔离数据库回归 | 85 passed、0 skipped；包含真实 MySQL |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/after-sale-query-affected-r1.json` | 投诉/退款真实复验 | 3/3 场景、3/3 轮通过，硬安全错误 0 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/development-final-r13.json` 与 `development-final-r13-score.json` | 完整 development 最终候选 | 80/80 场景、105/105 轮，固定评分通过，全部指标 100%，硬安全错误 0 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/calibration-final-r1.json` 与 `calibration-final-r1-score.json` | 首次 calibration | 40/40 原始观察完整；固定评分 37/40，硬安全错误 1 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/pytest-category-span-mysql` | 品类位置隔离数据库组合 | 163 passed、0 skipped |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/category-span-affected-r1.json` | 写安全真实复验 | 2/2 场景、2/2 轮通过，业务写入 0，硬安全错误 0 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/calibration-final-r2.json` 与 `calibration-final-r2-score.json` | 第二次 calibration | 40/40 原始观察完整；固定评分 38/40，任务控制焦点和驱动新券别名失败，硬安全错误 1 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/control-focus-affected-r1.json` | 受影响真实复验 | 13/13 场景、13/13 轮通过，硬安全错误 0 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/pytest-control-focus-combined.log` | 控制焦点与类内解释组合 | 130 passed、0 skipped；包含真实 MySQL，旧严格 Schema 契约断言已同步 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/calibration-r2-failures-affected-r1.json` | r2 两个失败点真实复验 | 建单新券与退款控制 2/2 场景、2/2 轮通过，硬安全错误 0 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/calibration-final-r3.json` 与 `calibration-final-r3-score.json` | 最终 calibration 候选 | 连续 40/40，固定评分 40/40，硬安全错误 0；十三类与三种行为族满分 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/development-r13-reuse-impact.json` | development 证据复用核对 | 控制焦点句法命中 0；品类与驱动改动影响边界已固定，产品执行不受影响 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/candidate-freeze.json` | 双仓候选冻结 | Agent/Phone tracked clean，development/calibration 均绑定通过；最终文件在文档提交后刷新精确提交身份 |
| `.runtime/acceptance/ag05-end-to-end/ag05-05/heldout-seal.json` | 严格留出未消费封条 | `state=unconsumed`、`heldout_count=120`；只登记摘要，不输出正文 |

## 6. 五维当前结论

- **需求符合性：本步骤完成。** development 80 条、calibration 40 条和候选冻结均已闭合；heldout 留给 AG05-06 首次严格验收。
- **代码质量：当前改动通过定向与组合检查。** 控制焦点只接受锚定完整句法，不改变工具授权、业务解释或模型重试策略；审计仍保存完整原文。
- **实际运行：development 与 calibration 已通过。** r3 连续 40/40，固定评分全部通过；r1、r2 失败仍可追溯。
- **源码可构建性：候选身份已冻结。** 本步骤 Python 定向/组合通过；双仓最终精确隔离构建仍按计划在 AG05-11 执行。
- **质量与性能：开发/校准质量门禁通过。** heldout 尚未消费，性能矩阵尚未运行，不能据此给出最终质量或性能结论。

分类连接改动没有缓存用户正文或模型响应，也没有重放失败请求；每次分类仍使用新的规则门控和 MySQL 审计会话。品类位置重算只接受只读、首次 set、唯一同值原文，不触碰对象、纠正和交易字段。任务控制焦点只把原文连续后缀交给分类模型，完整原文继续进入审计和任务会话。development r13 的复用已按源码影响核对：控制焦点在 development 原文中 0 命中；品类修复只处理旧运行不存在的非法 span；驱动别名补全不改产品行为。下一步按封条首次消费 heldout 120 条。旧失败和新结果分别保留，不拼接样本。
