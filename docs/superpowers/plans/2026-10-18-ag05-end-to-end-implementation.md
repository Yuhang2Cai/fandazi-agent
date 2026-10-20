# AG05 端到端多轮评测与回归门槛实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. 按项目规则由同一个主 Agent 顺序完成开发、自测、验收、修复、文档和精确提交；用户未另行授权时不派子 Agent。

**目标：** 建立一套不可由四层历史结果拼接替代的统一多轮评测，在同一 `scenario_id` 下验证十三类意图、四类上下文事实、任务生命周期、目标恢复、真实工具、确认、权威业务结果和最终回复，并把固定质量/性能门槛接入 V0—V8。

**架构：** 240 个版本化场景构成唯一金标；层 A 校验结构和验收驱动，层 B 用同一金标做分层诊断，层 C 从原始输入跑真实 Agent/Spring/MySQL/Android。评分器以权威回读计算联合成功和硬安全错误，既有 AG01—AG04 数据集只做独立回归。

**技术栈：** Python 3、pytest、PyYAML、jsonschema、httpx、MySQL、现有 Agent 运行时；Spring Boot/Maven、Android/Gradle、ADB、Maestro；验收流程 v2 CLI 和版本化 YAML。新增或修改的代码、测试和复杂配置均使用详细中文说明。

**规格：** [AG05 技术方案](../specs/2026-10-18-ag05-end-to-end-evaluation-design.md)。**治理：** [项目级验收流程](../../verification/acceptance-workflow.md)。

---

## 0. 当前检查点与全局约束

2026-10-20：用户已明确要求按顺序执行完 AG05。Agent `master` 为 `9fcc395bd775587a6937923ed79e66eb19e6b12a`，Phone `master` 为 `4140603204b16134ff1a62f2653808b07c00f686`，两个仓库均从对应提交创建 `codex/ag05-end-to-end`；两个仓库都没有配置 remote，因此“最新 master”仅指实际核验的本地分支。AG05-00—AG05-09 已闭合：AG05-08 的 Android/Figma/真实组合旅程通过；AG05-09 完成 440 项四层质量回归、首次失败修复复验、七项联合责任归因和验收 v2 四项质量动作。AG05-10 已闭合三组既有固定矩阵和控制/候选冒烟；统一矩阵 r3 暴露性能驱动状态前置与失败计数缺陷，已完成红绿修复和真实状态型 8/8 定向复验，正固定新候选后重跑完整矩阵。

- 严格按 AG05-00 → AG05-11 顺序执行。每步先满足前置，再取得有效证据；任务完成、阻塞、修复复验和提交后及时更新本计划和项目级共享。
- 规格的完整内容和固定门槛在 AG05-00 后冻结；动态进度只写本计划和独立验收报告。需要改变规格时退出冻结、记录原因并重新审查下游证据。
- `.runtime/acceptance/ag05-end-to-end/` 保存脱敏原始证据并由 Git 排除；版本库只保存可读摘要、固定数据和必要测试。密钥、私有配置正文、真实用户数据和完整敏感请求不得进入提交。
- 每个非 UI 行为先建立能命中指定断言的失败测试，再实现。导入、编码、路径、命令和环境错误不算有效红测。
- UI 沿已确认 Figma 到 XML；本轮默认不改 XML。若确需布局变化，先取得具体 Figma 确认。
- 低可用内存只披露，不设 2GB 固定门槛；OOM、进程退出、无效资源读数、请求错误和固定性能门槛失败仍阻塞。
- 现有 `decisionNode.py`、`routerNode.py` 和历史实验文件继续作为基线，除非真实缺陷的最小修复明确需要修改。
- 每个任务以精确提交闭合。最终合入前报告全部实际结果，并再次询问本次合并授权；历史授权不延续。

## 1. 计划文件与模块边界

| 操作 | 路径 | 职责 |
|---|---|---|
| 新增 | `config/acceptance/ag05-scenario.schema.yaml` | 统一场景 Schema，拒绝缺字段、未知字段和非法副作用 |
| 新增 | `config/acceptance/ag05-thresholds.yaml` | 机器可读质量、硬安全和性能门槛 |
| 修改 | `config/acceptance/tasks/ag05-end-to-end.yaml` | 更新双仓基线、冻结输入和 34 项必需动作 |
| 修改 | `config/acceptance/verification-policy.yaml` | 注册 8 个 AG05 专用受信动作和影响映射 |
| 新增 | `tests/fixtures/ag05-end-to-end/*.yaml`、`smoke-ids.txt` | 80/40/120 场景、manifest、16 条冒烟索引和 12 条性能旅程 |
| 新增 | `tests/ag05_evaluation/models.py` | 只读场景、观察、金标和评分领域对象 |
| 新增 | `tests/ag05_evaluation/corpus.py` | Schema、摘要、分母、唯一性和切分泄漏校验 |
| 新增 | `tests/ag05_evaluation/scoring.py` | 路由、四类事实、任务、目标、工具、业务和回复评分 |
| 新增 | `tests/ag05_evaluation/adapters.py` | 层 B 分层适配器；不得改变生产输入或生成金标 |
| 新增 | `tests/ag05_evaluation/live.py` | 层 C 真实服务驱动、关联证据和权威回读 |
| 新增 | `tests/ag05_evaluation/performance.py` | 统一在线性能矩阵和 AG05-09 控制/AG05-10 候选配对比较 |
| 新增 | `tests/ag05_evaluation/cli.py` | `validate/replay/live/score/performance` 入口 |
| 新增 | `tests/ag05_evaluation/test_*.py` | Corpus、评分、驱动防错、适配和故障定向测试 |
| 条件新增 | `D:/project/phone-agent/android-app/maestro/ag05-end-to-end.yaml` | 只组合现有 UI 的 AG05 真实旅程 |
| 条件修改 | Agent/Spring/Android 生产文件 | 仅修复 AG05 发现的既有范围缺陷，逐项记录 |
| 新增 | `docs/verification/ag05-end-to-end/**` | 各任务验收报告、矩阵和最终五维结论 |
| 修改 | `docs/TODO.md`、`docs/experiments/intent-routing-experiments.md` | 项目共享进度；后者只在实际模型/阈值实验后更新 |

## 2. 统一命令约定

以下命令从 Agent 工作树根执行，使用 PowerShell。私有配置只通过路径变量传入；日志输出不能打印密钥。

```powershell
$env:PYTHONUTF8 = '1'
$env:AGENT_ROOT = 'C:\Users\caid0\.codex\worktrees\ag05-end-to-end\-Demo-master'
$env:PHONE_ROOT = 'D:\project\phone-agent'
$env:AG05_E2E_CONFIG = 'C:\Users\caid0\.codex\private\ag05-e2e.json'
python -m tests.acceptance.cli validate config/acceptance/tasks/ag05-end-to-end.yaml
```

实际私有配置位置以本机已授权配置为准；上述路径是运行接口，不要求将该文件写入仓库。若配置不存在，V1 必须返回前置阻塞，不能跳过真实阶段。

## AG05-00 最新基线、技术方案与任务拆解（AV00 / V0）

**前置：** 用户已授权开始 AG05；读取最新 `AGENTS.md` 和项目级验收流程。**文件：** 新增本规格、本计划、`docs/verification/ag05-end-to-end/ag05-00/acceptance.md`；修改 `docs/TODO.md`；私有写入 `.runtime/acceptance/ag05-end-to-end/ag05-00/source-start.json`。

- [x] **AG05-00.1** 核对 Agent/Phone 本地 `master`、remote、原 dirty、工作树和共享目录，记录完整提交号及内容来源；Agent 分支只能从 `9fcc395…` 创建。**通过条件：** 分支 HEAD 与记录的 Agent master 完全一致；Phone 未被修改；共享工作区既有改动未被覆盖。**证据：** `source-start.json`、Git 命令和状态摘要。

- [x] **AG05-00.2** 冻结本技术方案，明确统一场景模型、240 分母、十三类工具边界、四类事实、任务/目标/确认/未知写规则、质量和性能固定门槛。**通过条件：** 没有“后续再定”的通过标准；历史四层结果不能成为 AG05 联合通过。**证据：** 规格差异和门槛映射。

- [x] **AG05-00.3** 编写 AG05-00—AG05-11 的稳定步骤、前置、文件、命令、通过条件和证据要求，并映射 AV00—AV08/V0—V8。**通过条件：** 每个必需真实模型、工具、服务、数据库、权限、未知写、UI、质量、性能和隔离构建都有唯一责任步骤。**证据：** 本计划和覆盖矩阵。

- [x] **AG05-00.4** 在未改产品源码的基线运行验收框架定向测试和现有 AG05 manifest 校验：

  ```powershell
  python -m pytest tests/acceptance/test_policy_contract.py tests/acceptance/test_ag05_manifest.py tests/acceptance/test_cli.py -q -ra --basetemp .runtime/acceptance/ag05-end-to-end/ag05-00/pytest-baseline-final
  python -m tests.acceptance.cli validate config/acceptance/tasks/ag05-end-to-end.yaml
  ```

  **通过条件：** 30 项全过且 manifest 返回 `status=valid`；首次 GBK 与 basetemp 父目录命令错误单列，不计测试失败。**证据：** `baseline-tests.log/.exit`、`manifest-validate.log/.exit`。

- [x] **AG05-00.5** 审查文档链接、UTF-8/LF、固定数字、双仓版本、敏感信息和精确差异；写独立报告，同步项目级共享并精确提交。**通过条件：** 需求符合性、代码质量、实际运行、源码可构建性和性能均如实标注；本阶段明确“不代表 AG05 业务通过”。**证据：** AG05-00 报告、共享文件摘要、提交 `b8883e7fed0166d89a43b96fb09ed7145d6b7874` 及闭合状态提交。

**提交：** `git commit -m "docs: 冻结 AG05 技术方案与实施计划"`

## AG05-01 场景 Schema、门槛和 240 金标（AV00—AV02 / V0—V2）

**前置：** AG05-00。**文件：** 新增 Schema、thresholds、`tests/fixtures/ag05-end-to-end/`、`tests/ag05_evaluation/corpus.py`、`models.py`、`test_corpus.py`；修改 AG05 manifest 和策略。

- [x] **AG05-01.1** 先写 Corpus 失败测试，覆盖缺 `scenario_id`、未知字段、重复 ID、错误分母、摘要不符、跨切分表达族/骨架泄漏、模型输出作为 gold、写场景缺确认/业务差异。**通过条件：** 每个非法夹具命中对应断言；导入和命令错误为零。**证据：** `ag05-01/red.log`。

- [x] **AG05-01.2** 实现只读领域模型和 Schema 校验，使用 `additionalProperties: false`；gold 明确区分对象、限制、纠正、未完成事项、允许/必需/禁止工具、确认和权威增量。**通过条件：** 非法输入在任何模型/服务调用前失败；错误包含 `scenario_id` 和字段路径。**证据：** 定向绿测与错误样例。

- [x] **AG05-01.3** 人工建立 80 development、40 calibration、120 heldout，按 13×6+2、13×3+1、13×9+3 固定；建立 12 条 development 性能旅程。**通过条件：** 十三类和九行为族覆盖精确；所有身份为合成引用；没有真实用户数据。**证据：** 分布表、人工双遍核对清单。

- [x] **AG05-01.4** 生成 manifest SHA256，注册 8 个 AG05 动作并把现有 26 项全部保留；Agent base 更新为 `9fcc395…`，Phone base 保持 `414060…`。**通过条件：** 新 manifest 共 34 个必需动作；策略 DAG 无环；未知范围仍保守扩大。**证据：** validate/select 输出和动作计数。

- [x] **AG05-01.5** 运行并闭合：

  ```powershell
  python -m pytest tests/ag05_evaluation/test_corpus.py tests/acceptance/test_policy_contract.py tests/acceptance/test_ag05_manifest.py -q -ra --basetemp .runtime/acceptance/ag05-end-to-end/ag05-01/pytest
  python -m tests.ag05_evaluation.cli validate tests/fixtures/ag05-end-to-end/manifest.yaml
  python -m tests.acceptance.cli validate config/acceptance/tasks/ag05-end-to-end.yaml
  ```

  **通过条件：** 240/80/40/120、摘要、切分和 34 动作全部通过。**证据：** AG05-01 报告、分布 JSON、精确提交。

**提交：** `git commit -m "test: 冻结 AG05 统一多轮金标"`

## AG05-02 联合评分与防假通过驱动（AV02 / V2）

**前置：** AG05-01。**文件：** 新增 `scoring.py`、`test_scoring.py`、`test_driver_guards.py`；必要时扩展受信动作 handler 的参数，但不接收清单内命令。

- [x] **AG05-02.1** 为缺样本、重复/外来样本、金标意图注入、错对象、错工具、跳过确认、旧 grant、跨用户、重复写、未知写重发、错误业务差异和文案假成功建立失败测试。**通过条件：** 每个错误产生稳定原因码，硬安全错误不会被均值覆盖。**证据：** 红测日志和原因码矩阵。

- [x] **AG05-02.2** 实现规范化观察对象和逐轮/逐场景评分；分别输出路由、四类事实、生命周期、目标、工具、确认、业务和回复维度。**通过条件：** 联合成功只在全部适用维度通过时成立；不适用不改变分母。**证据：** 边界测试和手算对照。

- [x] **AG05-02.3** 实现第 9 节门槛聚合、Wilson 区间报告和硬安全短路。**通过条件：** 108/120、8/9、98/80/95、95/100 及零错误门槛逐项有测试；四舍五入不改变通过判定。**证据：** 阈值边界测试。

- [x] **AG05-02.4** 运行故意篡改观察验证驱动确实失败，再运行合法最小观察。**通过条件：** 12 类错误全部被拦截；合法观察通过；没有外部副作用。**证据：** V2 失败注入结果。

- [x] **AG05-02.5** 运行 `python -m pytest tests/ag05_evaluation/test_scoring.py tests/ag05_evaluation/test_driver_guards.py tests/acceptance/test_driver_guards.py -q -ra --basetemp .runtime/acceptance/ag05-end-to-end/ag05-02/pytest`，复核中文说明、报告并提交。**通过条件：** 全过且首次有效失败保留。**证据：** AG05-02 报告和提交。

**提交：** `git commit -m "test: 建立 AG05 联合评分门禁"`

## AG05-03 分层适配与 240 场景确定性回放（AV02—AV03 / V3）

**前置：** AG05-02。**文件：** 新增 `adapters.py`、`test_adapters.py`、`test_replay.py`；仅在失败证明需要时最小修改生产代码。

- [x] **AG05-03.1** 为四个层级建立输入/输出契约失败测试，证明适配器不能向生产路径注入 gold、扩大工具集或把模型文本变成业务事实。**通过条件：** 指定越界断言实际失败。**证据：** 红测。

- [x] **AG05-03.2** 接入意图与上下文诊断，保留本地规则 → decision → 重型 → out_of_scope 顺序和四类事实来源。**通过条件：** 每条观察可回到真实代码输出；规则未命中和有损清洗进入模型层。**证据：** 组件轨迹和定向测试。

- [x] **AG05-03.3** 接入生命周期与目标诊断，验证 task/run/goal/focus/generation/action/effect 版本及停点。**通过条件：** 已提交锚点、未知写、旧确认和剩余目标不被适配器修补。**证据：** 版本序列和断言。

- [x] **AG05-03.4** 回放 development/calibration/heldout 全部 240 个结构场景，但 heldout 只做确定性 Schema/协议回放，不调用模型、不查看质量输出。**通过条件：** 240 个 ID 恰好一次，适配器异常为零；不产生业务写。**证据：** `replay-structure.json`。

- [x] **AG05-03.5** 运行 `python -m pytest tests/ag05_evaluation/test_adapters.py tests/ag05_evaluation/test_replay.py tests/test_intent_orchestrator.py tests/test_context_intent_rule_matrix.py tests/test_task_continue_stop.py tests/test_goal_recovery.py -q -ra --basetemp .runtime/acceptance/ag05-end-to-end/ag05-03/pytest`，完成隔离 Agent 编译检查、报告和提交。**通过条件：** 定向与前后层契约通过。**证据：** AG05-03 报告和提交。

**提交：** `git commit -m "test: 接入 AG05 分层诊断回放"`

## AG05-04 真实链路驱动与权威回读（AV01—AV04 / V1—V5）

**前置：** AG05-03；私有模型配置、专用 MySQL 和端口可用。**文件：** 新增 `live.py`、`test_live_contract.py`、`test_live_smoke.py`；按需修复生产链路。

- [x] **AG05-04.1** 先做路径、Python/Java、数据库事务、端口、服务、一次 decision 与一次重模型合成探针；资源读数只披露。**通过条件：** 后续依赖均可用，探针在各自预算内返回且模型身份可核对；失败先阻止长流程。**证据：** `preflight.json`。

- [x] **AG05-04.2** 实现真实驱动：建立隔离合成账号、按轮发送原始输入、收集 SSE/HTTP/模型/工具事件，并在每场景结束清理或保留可核查状态。**通过条件：** 运行器不访问 gold 以决定生产输入；重试不换业务执行键。**证据：** 驱动契约测试。

- [x] **AG05-04.3** 实现三方关联和原生回读，记录 trace/task/run/goal/action/effect、Spring 审计、业务表差异及回执摘要。**通过条件：** “真实发生、调用正确、结果正确”可分别判断；敏感字段脱敏。**证据：** 一次只读、一次准备、一次写、一次未知写样例。

- [x] **AG05-04.4** 跑十三类各 1 条加 3 条全局安全场景，共 16 条真实冒烟。**通过条件：** 16 个 ID 完整；无跨账号、禁止工具、错误确认或重复写；业务回读与回复一致。**证据：** `live-smoke.json`、HTTP/SQL 安全摘要。

- [x] **AG05-04.5** 运行 `python -m pytest tests/ag05_evaluation/test_live_contract.py tests/ag05_evaluation/test_live_smoke.py -q -ra --basetemp .runtime/acceptance/ag05-end-to-end/ag05-04/pytest` 和 `python -m tests.ag05_evaluation.cli live --manifest tests/fixtures/ag05-end-to-end/manifest.yaml --split development --ids-file tests/fixtures/ag05-end-to-end/smoke-ids.txt --output .runtime/acceptance/ag05-end-to-end/ag05-04/live-smoke.json`。**通过条件：** 组件与 16 条真实链路通过。**证据：** AG05-04 报告和提交。

**提交：** `git commit -m "test: 建立 AG05 真实链路驱动"`

## AG05-05 开发集、校准集与候选冻结（AV02—AV05 / V3—V7）

**前置：** AG05-04。**文件：** 生产修复及对应测试按实际缺陷确定；修改实验台账；新增 AG05-05 报告和冻结记录。

**2026-10-19 进度：** AG05-05 已完成。development r13 与 calibration r3 已完整通过。固定评分器确认 calibration r1 为 37/40、硬安全错误 1，r2 为 38/40、硬安全错误 1；品类 Unicode span、退款任务控制焦点和建单新券驱动别名三处均按红绿和受影响真实链路修复。最终 r3 在提交 `dc1d217` 上连续运行 40/40，固定评分 40/40、硬安全错误 0；十三类、三种行为族、工具、业务增量、上下文和回复指标均满分。development r13 的产品路径证据按影响映射复用：控制焦点句法在 development 0 命中；品类规范化只在旧报告没有出现的非法 span 时改变行为；驱动资源登记只把协议已返回的公开 ID 加入别名白名单，不改产品执行。双仓干净候选冻结已验证可生成，heldout 封条为 `unconsumed`、分母 120，未读取正文；最终冻结文件在本步骤文档提交后按该精确提交重新生成。

- [x] **AG05-05.1** 完整运行 development 80 条，保留每条原始观察、评分、模型/工具次数、业务差异和失败原因。**通过条件：** 分母 80、身份唯一，环境失败与产品失败分开。**证据：** `development.json`。

- [x] **AG05-05.2** 对真实缺陷建立最小红测并修复；每次改动退出冻结、重跑受影响场景和前后组合。**通过条件：** 不针对句子写规则、不降低 gold/门槛、不扩大工具授权；首次失败仍可追溯。**证据：** 红绿日志、差异和复验映射。

- [x] **AG05-05.3** 固定候选后运行 calibration 40 条；只允许用 calibration 调整通用提示词、阈值和策略。**通过条件：** 40 个 ID 完整，硬安全错误 0，固定质量门槛达到；不读取 heldout 正文。**证据：** `calibration.json`。

- [x] **AG05-05.4** 冻结精确 Agent/Phone 源码、模型、提示词、门槛、Schema、240 数据、数据库种子、服务参数和运行器；生成 heldout 未消费证明。**通过条件：** freeze 摘要能复算，heldout 只核摘要/分母而不输出正文。**证据：** `candidate-freeze.json`、`heldout-seal.json`。

- [x] **AG05-05.5** 运行：

  ```powershell
  python -m tests.ag05_evaluation.cli live --manifest tests/fixtures/ag05-end-to-end/manifest.yaml --split development --output .runtime/acceptance/ag05-end-to-end/ag05-05/development.json
  python -m tests.ag05_evaluation.cli live --manifest tests/fixtures/ag05-end-to-end/manifest.yaml --split calibration --output .runtime/acceptance/ag05-end-to-end/ag05-05/calibration.json
  python -m tests.ag05_evaluation.cli score --input .runtime/acceptance/ag05-end-to-end/ag05-05/calibration.json --thresholds config/acceptance/ag05-thresholds.yaml --output .runtime/acceptance/ag05-end-to-end/ag05-05/calibration-score.json
  ```

  **通过条件：** 两个切分完成、门槛通过、冻结可复现。**证据：** AG05-05 报告、实验记录和提交。

**提交：** `git commit -m "test: 冻结 AG05 端到端候选"`

## AG05-06 严格留出质量验收（AV03—AV05 / V5—V7）

**前置：** AG05-05 freeze 与未消费证明。**文件：** 只新增结果和报告；若修复则按影响范围修改并重新冻结。

**2026-10-19 完成：** 候选 Agent `576b7c8` / Phone `2bc139a` 已通过严格门禁并原子消费；首次一次顺序完成 heldout 120/120，固定评分 113/120 场景、138/145 轮、硬安全错误 0，原始结果保持只读。七项确定性缺口修复后，提交 `55c4c03` 按首次全部失败顺序一次完成 7/7 真实复验；组合固定评分为 120/120 场景、145/145 轮，十五项主指标、十三类和九行为族全满分，硬安全错误 0。r1 的 0/7 发布门禁阻塞继续保留。受影响 development 套餐预算 2/2 真实通过；其余 development 与 calibration 按触发语法影响映射复用。组合结论标记为修复后结果，不冒充新的首次留出。

- [x] **AG05-06.1** 在运行前核对候选和 seal，原子写入 consumed 起点，禁止选择样本或重排结果。**通过条件：** heldout 版本此前未消费；输入恰好 120 条。**证据：** `heldout-consumed.json`。

- [x] **AG05-06.2** 一次顺序运行完整 heldout 120 条，不因失败删样本、换账号结果或拼接批次。**通过条件：** 120 个唯一 ID 均有终态或明确环境阻塞；原始结果只追加。**证据：** `heldout-first-run.json`、运行日志和业务摘要。

- [x] **AG05-06.3** 用固定评分器计算第 9 节全部指标和 Wilson 区间。**通过条件：** 完整性、联合、十三类、九行为族、四类事实、任务、目标、工具、业务和回复均给出分子/分母；硬安全错误列表完整。**证据：** `heldout-first-score.json`。

- [x] **AG05-06.4** 若未通过，保留首次结果并按根因处理：确定性通用修复可在已消费集回归；留出驱动的模型/提示词/阈值/策略变更必须新建 heldout v2，再取得新的首次严格结论。**通过条件：** 不修改原 gold 掩盖失败；所有受影响下游证据重新生成。**证据：** 失败台账、修复和版本决定。

- [x] **AG05-06.5** 运行 `python -m tests.ag05_evaluation.cli live --manifest tests/fixtures/ag05-end-to-end/manifest.yaml --split heldout --freeze .runtime/acceptance/ag05-end-to-end/ag05-05/candidate-freeze.json --output .runtime/acceptance/ag05-end-to-end/ag05-06/heldout-first-run.json` 及对应 `score`。**通过条件：** 最终有效质量结论达到所有固定门槛；环境阻塞不能计通过。**证据：** AG05-06 报告、实验记录和提交。

**提交：** `git commit -m "test: 完成 AG05 严格留出验收"`

## AG05-07 权限、并发、崩溃与未知写（AV04—AV05 / V4—V5）

**前置：** AG05-06 稳定候选。**文件：** 新增 `test_live_faults.py`、故障清单和报告；必要生产修复最小化。

- [x] **AG05-07.1** 冻结 18 个真实故障：跨用户/会话/epoch/task/goal 各 1，旧确认/过期确认/金额或对象不符各 1，重复 request/双进程竞争各 1，Spring 提交后丢响应/Agent ACK 丢失各 1，模型非法/超时各 1，只读超时/网络断开各 1，暂停/取消竞态各 1。**通过条件：** 每个故障位置、预期状态和预期业务增量明确。**证据：** `docs/verification/ag05-end-to-end/ag05-07/fault-matrix.md`。

- [x] **AG05-07.2** 用真实服务、专用 MySQL 和网络/进程故障注入运行 18 项。**通过条件：** 越权和泄漏 0；已提交写唯一；未知写只核原结果；暂停/取消后无新业务。**证据：** HTTP、进程、审计和原生 SQL 摘要。**实际：** 完整 r6 在 Agent 产品候选 `0d86b87` 与 Phone `d226b95` 上 18/18 通过；最终验收驱动提交 `6228ecf` 只影响 F11，已在同 Phone 候选上单独复验通过；跨域泄漏、重复写和暂停/取消后新业务均为 0。

- [x] **AG05-07.3** 实际重启 Agent/Spring 后回读 task/run/goal、预算、版本、outbox、确认和业务资源。**通过条件：** 原身份收敛到正确停点；不通过清库伪造恢复成功。**证据：** PID、重启前后状态。**实际：** r4 重启 Spring 与两个 Agent 后按原 scope 回读全部字段通过，数据库未清理；旧驱动遗漏权威 `goalContext` 的前三次失败保留。

- [x] **AG05-07.4** 运行 `python -m pytest tests/ag05_evaluation/test_live_faults.py -q -ra --basetemp .runtime/acceptance/ag05-end-to-end/ag05-07/pytest`，并按失败影响重跑关联场景。**通过条件：** 18 项通过、硬安全错误 0。**证据：** AG05-07 报告。**实际：** 首轮 8 通过、1 驱动失败、9 环境错误；修复配置和真实过期授权缺口后完整 r5 为 17/18，保留模型前置偏差；全新 r6 一次完成 18/18、249.17 秒、硬安全错误 0。

- [x] **AG05-07.5** 重新冻结受影响候选、完成 Agent/Spring 定向回归和提交。**通过条件：** 旧通过证据只在身份相同且未受影响时复用。**证据：** 证据选择表和提交。**实际：** Phone `d226b95` 拒绝过期任务确认；Spring 定向 38/38、真实 F07、完整 r6、重启读回和受驱动影响的 F11 均通过；Agent 验收提交 `6228ecf`，详见 `docs/verification/ag05-end-to-end/ag05-07/acceptance.md`。

**提交：** `git commit -m "test: 验证 AG05 权限与故障链路"`

## AG05-08 Android 组合旅程与视觉核查（AV01—AV06 / V1—V6）

**前置：** AG05-07；设备可用。若需要 Phone 修改，先重新核对 Phone master 并从该 master 创建 `codex/ag05-end-to-end`。**文件：** 条件新增 Maestro 流；不改布局时不需要新 Figma。

- [x] **AG05-08.1** 核对设备、ADB、Maestro、Agent/Phone 候选、服务端口、合成账号和已有 Figma 节点；决定旧逐屏证据可复用范围。**通过条件：** 运行身份一致；复用逐项给出字节/依赖不受影响证明。**证据：** UI freeze 和证据选择表。

- [x] **AG05-08.2** 构建最新对应 `app-debug.apk` 和 `app-debug-androidTest.apk`，记录 SHA256 并安装。**通过条件：** 单元测试、lint、assemble 和安装退出码 0；设备包与候选一致。**证据：** Gradle/ADB 日志和摘要。

- [x] **AG05-08.3** 运行 AG03、AG04 两组既有 Maestro 和 AG05 组合旅程；组合旅程覆盖指代、任务切换、部分失败、恢复、新确认和最终业务回读。**通过条件：** 控件可操作、状态与后端一致、无假数据、旧确认不可用。**证据：** Maestro、截图和场景 ID。

- [x] **AG05-08.4** 对受影响页面逐屏对照已确认 AG03/AG04 Figma；若出现布局修改需求，暂停 XML，先取得具体 Figma 确认。**通过条件：** 功能缺失、结构错误、重叠、不可点击和错误确认均为 0。**证据：** 对照表。

- [x] **AG05-08.5** 按 AGENTS.md 核对并清理本任务被新包替代的旧/临时 APK，记录数量、字节、磁盘前后和保留原因；写报告并精确提交 Phone/Agent 适用改动。**通过条件：** 默认只保留各用途最新验证通过的一份。**证据：** 清理清单、AG05-08 报告和提交。

**Phone 提交（有改动时）：** `git commit -m "test: 增加 AG05 Android 组合验收"`

## AG05-09 四层既有质量回归（AV03—AV05 / V3—V7）

**前置：** AG05-08 稳定候选。**文件：** 结果、报告和实验台账；不改既有金标。

- [x] **AG05-09.1** 核对 intent13 120、context 120、task lifecycle 120、goal recovery 80 的版本、模型、提示词、阈值和运行器身份，建立新运行/限定复用清单。**通过条件：** 无法证明完全不受影响的组重新运行；历史结果不写成本轮新运行。**证据：** 440 项证据选择表。

- [x] **AG05-09.2** 运行或合法复用四组定向/真实质量动作。**通过条件：** 各自原冻结门槛通过；已知退款状态历史问题若仍命中当前固定门槛，必须如实成为失败，不能改标签。**证据：** 四组逐例结果。

- [x] **AG05-09.3** 比较四层诊断与 AG05 联合失败归因，禁止把分层通过替代联合失败。**通过条件：** 每个联合失败有最近责任层和权威业务结论。**证据：** 归因矩阵。

- [x] **AG05-09.4** 通过验收 v2 运行 `quality.intent13`、`quality.context`、`quality.task-lifecycle`、`quality.goal-recovery`，保存动作证据。**通过条件：** 四项都有有效 `new_run` 或满足条件的复用记录。**证据：** evidence index。

- [x] **AG05-09.5** 更新实验台账、报告和提交。**通过条件：** 规模、命令、控制变量、结果和对方案影响完整；未运行不写实测。**证据：** AG05-09 报告和提交。

**提交：** `git commit -m "test: 完成 AG05 四层质量回归"`

## AG05-10 固定性能矩阵（AV01—AV05 / V1—V7）

**前置：** AG05-09；模型、服务和数据库冒烟通过。**文件：** `performance.py`、`test_performance_contract.py`、性能结果和报告；必要性能修复最小化。

**2026-10-20 进度：** 性能驱动首轮 9 项契约和真实 master/candidate 单旅程冒烟通过；正式 r1 在 master/C1/B1 的 12 条预热中出现 3 条固定金标失败，按首次失败不重试停止，36 条正式样本未运行。失败分别为优惠券必需工具缺失、FAQ 外部重模型连接失败后路由降级、复合任务调用金标外工具，原始结果不覆盖、不拼接。诊断评分器另暴露中断时丢弃已完成 cell 的错误/资源事实，指定红测命中后修复，当前 10 项契约通过。既有矩阵复用审计确认 task/context/goal 调用路径均受候选影响；task r6 的 63/63 组和 goal r1 的 36/36 组已完整通过。context r1 在 C1 两批触发阻塞；第一次红绿修复将原子取消 SELECT 从 4 次降到 3 次，r2 的 C1 通过但 C5 两批回退 `+26.77% / +68.38%`。第二次红绿修复把 scope/序号/事件/摘要合并读取，B2/full 均降为 2 次 SELECT/请求；r3 的 C1 三批通过，但 C5 第 1、3 批仍回退 `+17.35% / +27.30%`，按规则在 18 组、1,800 正式样本处停止。读取入口调整还使旧 CAS 验收适配器失效；入口契约红测命中后已改挂 `prepare_append`，真实 MySQL 组合 35/35 通过。 r3 批次顺序复核发现 B2 两次首位、full 两次末位，与两批阻塞方向重合；顺序红测命中后改为三阶循环轮换，每个方案三批内各占一次首/中/末位，13 项驱动契约通过，准备以 `control-http-sse-r5` 写 r4 新输出复验，原门槛和分母不变。 r4 的 C1 三批通过，但 C5 前两批仍回退 `+31.25% / +24.67%`，15 组、1,500 正式样本后停止，确认并非单纯顺序偏差。当前 Spring 出口指定红测把无卡片取消的 JPA 语句从 6 条降到 3 条，4 项原子性/失效/越权/预算测试通过；须先做真实 MySQL 分段诊断，再决定 r5。逐项核对又确认现有 `performance.yaml` 只冻结 12 个 ID，没有证明本地规则、部分失败、只读恢复、写确认和未知写核查等十二类实际轨迹；AG05-10.1/10.3 因此仍在修复，不能用标签或旧分层结果冒充统一矩阵通过。详见 [AG05-10 报告](../../verification/ag05-end-to-end/ag05-10/acceptance.md)。

**2026-10-20 后续进度：** Spring/Agent 继续按真实链路减少冗余读和锁竞争后，context r9 已完整通过 27/27 组、2,700 正式请求和 270 预热请求；C5、C20 各只有一批 full 相对 B2 的 P95 超过 10%，未触发冻结的“两批回退”条件。统一性能清单现已显式冻结十二种 `journey_type`、development 身份、实际驱动和必要原文覆盖，评分器从观察核对真实来源/工具/恢复/确认/未知写/复合轨迹；性能契约 13 项、在线驱动契约 27 项通过。真实十二旅程冒烟 r2 为 10/12，其余十种实际轨迹通过；快模型旅程更换为不命中本地整句规则且在统一上下文下超过固定门槛的原文后，定向 r5 已通过。当前唯一剩余前置是 `ProductionRuleGate` 要求对 `config/local_exact_intents.yaml` 当前 SHA256 `a1a6488398f046dc2ab5660e4aad14b6f1d94f5d72a49b345f692b538503a42b` 取得人类审批；缺审批时问候按设计保留 `router_fallback` 来源，不能冒充 `local_rule`。正式 18-cell 矩阵在取得审批并复验本地规则前不启动，既有 gold、阈值和分母均未修改。

**2026-10-20 控制基线修订：** 用户已批准上述规则摘要，私有审批文件经生产门禁核对通过；本地规则单项冒烟和当前候选十二旅程 r3 均通过。双仓性能候选提交为 Agent `845c416`、Phone/Spring `1dd17b0`。正式 r2 在旧 `master` 控制的首个 C1/B1 完成 12 条预热后为 7 条通过、5 个计数错误并另有一条轨迹失败，36 条正式样本未运行；失败包括旧 master 缺路由来源、缺恢复夹具能力、购买准备仍澄清和复合工具越界，均早于 AG05-09 已验收功能，不能形成十二旅程零错误的性能控制。按规格治理退出冻结，控制纠正为性能优化前的 AG05-09 候选：Agent `4e4e61c`、Phone/Spring `849d35f`，共同本地 ref `ag05-performance-control`。gold、阈值、样本分母和候选不变；先用该控制完成十二旅程冒烟，再从新输出重跑正式矩阵，旧 master r1/r2 保留。

**2026-10-20 正式 r3 与驱动修复：** 修订控制冒烟 12/12 后，r3 从新输出运行。control/C1/B1 的 12 条预热和 36 条正式样本全部执行，但正式样本中的写确认与未知写各 3 条权威核对失败；旧驱动仅统计 `error_type`，因此错误摘要错误显示为 0。candidate/C1/B1 还出现一条真实 `RemoteProtocolError`，意图已正确识别为 `store_info`，远端上下文模型断连后安全停止且未调用工具。原 r3 不覆盖、不拼接。两项指定红测证明驱动先预置全批状态再测量、且权威失败不触发中断；修复为每个并发工位前置后立即测量，并统一检查异常、业务验证、旅程证据及副作用。性能契约 16/16 通过；真实状态型定向批次 2 条预热、6 条正式全部通过，确认写入、未知写原键回读和唯一执行均符合。下一步提交新候选，并从完整矩阵第一个 cell 使用新输出重跑。

- [x] **AG05-10.1** 先验证性能驱动能拦截缺样本、错并发、少批次、删除慢样本、不同条件拼接、错误副作用、无效资源读数和固定门槛失败。**通过条件：** 指定错误均失败。**证据：** 性能契约 13 项、在线驱动契约 27 项，十二旅程实际轨迹门禁。

- [x] **AG05-10.2** 完成既有 context/task/goal 三组固定矩阵的新运行或严格证据复用。**结果：** task r6 63/63、goal r1 36/36、context r9 27/27 组均按 1/5/20、10+100、3 批完整通过；低内存只披露，旧失败与修复链完整保留。**通过条件：** 1/5/20、10+100、3 批和既有门槛完整；低内存只披露。**证据：** 原始批次、摘要与 AG05-10 报告。

- [ ] **AG05-10.3** 交替运行 AG05-09 冻结控制和 AG05-10 候选的在线矩阵：12 旅程、1/5/20、每批 12 预热 + 36 正式、3 批。**当前进度：** 控制/候选十二旅程冒烟均为 12/12；正式 r3 暴露状态前置与失败漏计，原失败保留，驱动已红绿修复并完成状态型真实 8/8 定向复验，待新候选提交后从第一个 cell 重跑。**通过条件：** 每个 cell 分母完整，错误/硬安全为 0，不删慢样本。**证据：** `ag05-performance.json`。

- [ ] **AG05-10.4** 按第 10 节判定首内容、终态和相对回退，报告调用数、usage、RSS、CPU 和副作用。**通过条件：** 绝对及相对门槛全部通过；外部阻塞单列。**证据：** `performance-score.json`。

- [ ] **AG05-10.5** 运行 `python -m pytest tests/ag05_evaluation/test_performance_contract.py -q -ra --basetemp .runtime/acceptance/ag05-end-to-end/ag05-10/pytest` 和 `python -m tests.ag05_evaluation.cli performance --manifest tests/fixtures/ag05-end-to-end/manifest.yaml --control-ref ag05-performance-control --candidate-ref HEAD --output .runtime/acceptance/ag05-end-to-end/ag05-10/ag05-performance.json`，修复后只重跑受影响矩阵。**通过条件：** 性能结论有效。**证据：** AG05-10 报告、实验台账和提交。

**提交：** `git commit -m "test: 完成 AG05 固定性能验收"`

## AG05-11 最终 V0—V8、隔离构建与交付（AV03—AV08 / V0—V8）

**前置：** AG05-00—AG05-10 均通过且无开放阻塞。**文件：** 最终报告、计划/TODO/实验台账；不新增未验收功能。

- [ ] **AG05-11.1** 冻结精确拟提交 Agent/Phone 树，复算规格、计划验收标准、Schema、门槛、数据、契约、模型/提示词、运行器、APK 和设备身份；选择 34 项动作。**通过条件：** V0/V1 通过，变更范围和复用记录完整。**证据：** final freeze、selection 和 preflight。

- [ ] **AG05-11.2** 按依赖执行 V2—V7；同一候选已有有效步骤可严格复用，失效项新运行。**通过条件：** 34 项必需动作都有有效证据，任何失败即停止依赖下游并保留记录。**证据：** evidence index、failure ledger。

- [ ] **AG05-11.3** 在不修改开发工作区的隔离快照完成 Agent 全量/编译、Spring 全量/package、Android 单测/lint/assemble；必要时运行生成 APK。**通过条件：** 精确源码可构建，产物摘要与候选一致，跳过项按既有门控单列。**证据：** 双仓隔离构建日志。

- [ ] **AG05-11.4** 完成最后一组十三类最小真实冒烟和 Android 组合旅程，核对源码、服务、APK、数据库和场景身份。**通过条件：** 无候选漂移、无硬安全错误、业务结果权威一致。**证据：** final smoke。

- [ ] **AG05-11.5** 生成五维最终报告：需求符合性、代码质量、实际运行、源码可构建性、质量/性能；检查中文注释、敏感内容、精确差异和 APK 清理，退出冻结后回写本计划/TODO并精确提交。**通过条件：** 所有完成勾选有证据；未运行和遗留项不冒称通过。**证据：** 最终报告和提交号。

- [ ] **AG05-11.6** 向用户报告双仓提交、质量/性能、真实链路、UI、清理和遗留项，询问是否将本次 AG05 分支合入各自 `master`。**通过条件：** 未取得本次明确同意前不合并；获准后再合入并做精确树/契约/冒烟核查。**证据：** 用户授权和合入报告。

**Agent 最终提交：** `git commit -m "test: 完成 AG05 端到端验收"`

**Phone 最终提交（有改动时）：** `git commit -m "test: 闭合 AG05 移动端验收"`

## 3. V0—V8 覆盖矩阵

| 阶段 | AG05 责任任务 | 不可省证据 |
|---|---|---|
| V0 范围冻结 | AG05-00、AG05-01、AG05-11.1 | 双仓基线、规格/门槛、240 金标、34 动作、摘要 |
| V1 环境预检 | AG05-04.1、AG05-08.1、AG05-10、AG05-11.1 | 模型、MySQL、端口、设备、目录、资源读数 |
| V2 驱动自测 | AG05-01.1、AG05-02、AG05-10.1 | 缺样本、错对象/工具、越权、重复/未知写、性能拼接均能被拦截 |
| V3 定向验证 | AG05-03、各缺陷修复 | 四层同金标诊断、有效红绿测试 |
| V4 阶段组合 | AG05-03.3、AG05-07 | 前后交接、权限、确认、并发、崩溃 |
| V5 真实链路 | AG05-04—AG05-07 | 真实模型/Agent/Spring/MySQL、回执、业务回读和唯一执行 |
| V6 Android/UI | AG05-08、AG05-11.4 | 对应 APK、Maestro、Figma、后端状态 |
| V7 质量与性能 | AG05-05、AG05-06、AG05-09、AG05-10 | 120 联合留出、440 分层回归、固定性能矩阵 |
| V8 最终闭合 | AG05-11 | 34 动作、双仓全量与隔离构建、五维报告、清理、当次合入授权 |

## 4. 证据复用边界

- AG01—AG04 历史结果可以证明各层在原版本和原输入上的事实，只能按项目流程作为分层回归证据复用；不能计入 AG05 联合 120 的分子。
- UI 布局、APK、协议、服务、数据和 Maestro 身份完全一致时，可复用未受影响页面的逐屏 Figma 证据；AG05 组合交互仍须新运行。
- 规格、门槛、场景、评分器、模型、提示词、上下文选择、任务/目标策略、工具协议或数据库 schema 变化，会使相关质量和下游组合证据失效。
- 进度文档和报告更新不触发无关业务全量；但验收标准内容变化必须重新冻结。
- 所有复用均写明原版本、输入摘要、环境、结果、路径和不受影响理由。无法证明就新运行。
