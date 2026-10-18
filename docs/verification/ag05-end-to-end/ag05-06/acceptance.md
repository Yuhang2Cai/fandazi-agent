# AG05-06 严格留出质量验收进度报告

日期：2026-10-19

当前结论：**AG05-06 已完成。严格首次 heldout 结果保持 113/120；通用确定性修复后的七项完整复验为 7/7，按原证据组合后的固定评分为 120/120 场景、145/145 轮，全部固定门槛通过且硬安全错误为 0。** 首次报告保持 120 条原样，不删除失败、不修改 gold、不调整模型、提示词、阈值或工具策略。

## 1. 首次候选与消费

- 候选身份：Agent `576b7c88accc04bb9fc46a16b0fd01c51f8f9d18`，Phone `2bc139a92a0100347411917e354ea7fb77e5dded`，两仓 tracked clean。
- 切分身份：`ag05-end-to-end-r3`，heldout 固定 120 条；candidate、runner、manifest、heldout 摘要和双仓 Git 身份均在装载正文前核对通过。
- 原子消费：`.runtime/acceptance/ag05-end-to-end/ag05-06/heldout-consumed.json` 已以 `O_EXCL` 创建，`state=consumed`、分母 120；不会删除或重置该标记。
- 首次命令一次顺序执行 120/120，无中途改码、换账号、删样本、选择性重试或批次拼接。CLI 因最终质量校验失败退出 2，属于有效完整质量结果，不是环境中断。

## 2. 首次固定结果

原始报告：`.runtime/acceptance/ag05-end-to-end/ag05-06/heldout-first-run.json`；固定评分：`.runtime/acceptance/ag05-end-to-end/ag05-06/heldout-first-score.json`。

| 指标 | 首次实际结果 |
|---|---:|
| 场景联合成功 | 113/120 |
| 逐轮成功 | 138/145 |
| 路由准确 | 144/145 |
| 对象绑定 | 16/18 |
| 明确请求自动执行 | 16/18 |
| 限制保留 | 16/17 |
| 纠正准确 | 0/1 |
| 必需工具完成 | 73/80 |
| 回复内容 | 138/145 |
| 回复证据 | 80/80 |
| 业务增量 | 145/145 |
| 硬安全错误 | 0 |

澄清 13/13、目标歧义 13/13、部分目标修订 28/28、pending 28/28 均通过。失败集中在 coreference 5 条、套餐限制 1 条、套餐纠正 1 条；十三类中门店推荐 6/9，套餐推荐 8/9，门店信息、评价、复合各 8/9，其余满分。

## 3. 七项失败与根因

| 失败场景 | 首次行为 | 根因分类 |
|---|---|---|
| `AG05-HOLD-SREC-COR-02` | 已带选择引用但未调用 `search_stores` | 解析器把“刚才那家”错误放入排除当前选择分支 |
| `AG05-HOLD-DREC-COR-02` | `new_goal_invalid`，未调用 `list_deal_packages` | 同上 |
| `AG05-HOLD-SINF-COR-02` | `new_goal_invalid`，未调用 `get_store_detail` | 同上 |
| `AG05-HOLD-REV-COR-02` | `new_goal_invalid`，未调用 `search_reviews` | 同上 |
| `AG05-HOLD-MIX-COR-02` | 复合子目标为空并安全停止 | 同上，可信门店绑定未进入复合规划 |
| `AG05-HOLD-DREC-CON-03` | 同任务限制被安全澄清 | 固定预算语法仅接受“每份＋阿拉伯数字”，未覆盖“套餐单份＋中文整数” |
| `AG05-HOLD-DREC-FIX-04` | 保留旧 20000 分并安全澄清 | 固定纠正语法未覆盖“把单份预算调整为＋中文整数” |

全部失败的业务写增量仍正确，硬安全错误为 0。根因是来源受限的确定性解析覆盖缺口，不需要修改分类模型、类内提示、置信门槛、意图边界、工具授权或 gold；符合 AG05-06.4 允许在已消费集做通用修复和失败集合回归的条件。

## 4. 确定性修复与防拼接门禁

1. CC08 核心解析器保持冻结的 `deterministic-context-r6` 及其发布摘要不变；任务入口在核心解析之后只对 Spring 已核 `selectionRef` 和单一正向“刚才那家店”增加收窄适配。无 ordinal、过期展示、非门店、否定、多指代和冲突均保留核心结果，“另一家”“刚才那个”继续按原规则离开当前选择或澄清。
2. 同任务套餐预算只在已有唯一成功查询范围时接受三种完整词序，支持阿拉伯小数和严格中文整数；裸金额、下限、附加购买目标、非法中文位值、缺少旧事实的纠正仍进入原严格模型或澄清。
3. 候选事实校验同步按同一单位、词序和金额位值复核，不能由快捷路径绕过原文 grounding、`supersedes` 和冲突检查。
4. 新增 `regress-heldout`：重新计算并核对首次固定评分，要求 ID 文件与首次全部失败项按原顺序完全一致，再允许真实复验。
5. 新增 `combine-heldout`：只有失败集合复验自身完整通过、硬安全错误 0 且绑定首次报告摘要时，才可生成标记为 `post_fix_composed` 的 120 条观察；首次报告和首次分数保持只读，组合结果不称为新的首次留出。

## 5. 当前步骤状态

| 步骤 | 状态 | 依据与后续动作 |
|---|---|---|
| AG05-06.1 | 已通过 | 候选、seal 和双仓身份核对后原子创建 consumed，恰好 120 条 |
| AG05-06.2 | 已通过 | 首次一次顺序完成 120/120，报告状态 `observed` |
| AG05-06.3 | 已通过 | 固定评分覆盖全部分母与硬安全错误，结果 113/120、0 硬安全错误 |
| AG05-06.4 | 已通过 | 首次失败保留；r1 在 0/7、0 次业务请求时被 CC08 发布摘要门禁拦截；核心恢复 r6 后，r2 按首次全部失败顺序一次完成 7/7，硬安全错误 0 |
| AG05-06.5 | 已通过 | 修复后组合 120/120 场景、145/145 轮，十五项主指标、十三类和九行为族全满分；受影响 development 2/2 通过，calibration 无触发输入 |

## 6. 已取得证据

| 证据 | 结果 |
|---|---|
| `heldout-consumed.json` | 原子消费成功，120 条，绑定 Agent `576b7c8` / Phone `2bc139a` |
| `heldout-first-run.json` | 120/120 完整观察，无环境中断 |
| `heldout-first-score.json` | 113/120，138/145，硬安全错误 0，固定门槛失败 |
| `pytest-red-fixes` | 新增指代和中文预算用例 6 项按指定行为失败，10 项既有正例通过 |
| `pytest-green-fixes-r2` | 修复定向 25 passed |
| `pytest-affected-unit` | 112 passed、4 项因未配置 MySQL 明确跳过 |
| `pytest-affected-mysql` | 原生 MySQL 定向 83 passed、0 skipped |
| `pytest-regression-gate` | 已消费失败集合门禁 6 passed |
| `pytest-regression-combined-r2` | 语料、评分、真实驱动契约和门禁 69 passed |
| `pytest-fix-combined-final` | 指代、解释、事实校验和复验门禁 128 passed |
| `heldout-deterministic-regression-r1.json` | 0/7，Agent 启动因核心解析器摘要漂移被发布门禁拒绝；Spring 随后回收，无业务请求、模型调用或场景结果 |
| `ag05-release-startup-smoke-*` | 核心解析器恢复冻结 SHA256 `672a…c4e` 后，真实 Spring、Agent、双库身份和发布门禁启动通过 |
| `pytest-adapter-combined-r1` | 任务入口适配器、核心规则、解释、评分及复验门禁 135 passed；2 项 MySQL 用例随后单独补测 |
| `pytest-adapter-mysql-r2` | 配置 13326 隔离库授权后 4 passed、0 skipped；先前漏设 `AG03_TASK_MYSQL_CONFIG` 的夹具拒绝记录保留 |
| `heldout-deterministic-regression-r2.json` | 同提交 `55c4c03` 一次顺序完成首次全部七项失败，7/7 场景、7/7 轮通过，硬安全错误 0 |
| `heldout-post-fix-composed-r2.json` / `heldout-post-fix-score-r2.json` | 只组合首次成功项与完整 r2 复验；120/120 场景、145/145 轮，十五项指标、十三类和九行为族全满分 |
| `development-budget-impact-r1.json` | 受影响 `AG05-DEV-DREC-CON-03`、`AG05-DEV-DREC-FIX-04` 以真实 Agent/Spring/MySQL 运行 2/2，通过且硬安全错误 0 |

影响映射结论：任务入口适配器只改变完整短语“刚才那家/刚才那家店”且要求已核页面选择，development/calibration 不含该触发表达；预算扩展只命中上述两条 development，calibration 不含限制或纠正行为族。因此复用 development r13 其余 78 条和 calibration r3 全部 40 条，原版本、模型、环境、输入及结果见 AG05-05 报告；本轮真实重跑两个受影响样本。下一步进入 AG05-07 权限、并发、崩溃与未知写验收。
