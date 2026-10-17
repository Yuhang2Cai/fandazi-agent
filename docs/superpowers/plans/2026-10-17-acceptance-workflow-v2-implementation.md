# 验收流程 v2 可执行门控实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkboxes and must be completed by the same primary Agent unless the user explicitly authorizes a different collaboration mode.

**目标：** 把现行 AV00—AV08 验收治理规则实现为可执行的 V0—V8 门控、证据身份和复用索引，并先为 AG05 建立完整动作映射，从而减少无关全量、重复构建和重复在线调用，同时不减少任何规格必需验收。

**架构：** 版本化 YAML 只声明任务身份、冻结输入和稳定动作 ID；Python 加载器负责 Schema 校验，选择器按 Git 差异保守扩大动作集合，固定动作注册表使用参数数组执行命令，证据层按动作相关输入生成身份并验证复用，CLI 只编排和生成结构化记录。规格和任务计划仍决定必需项，工具不能自动降低门槛、提交或合并。

**技术栈：** Python 3、pytest、PyYAML、jsonschema、dataclasses、argparse、subprocess、hashlib；沿用现有 Git、MySQL、Maven、Gradle、ADB、Maestro 和项目测试驱动，不新增远程 CI 或通用工作流平台。

**规格：** [项目验收流程 v2 技术方案](../specs/2026-10-17-acceptance-workflow-v2-design.md)。**治理基线：** [项目级验收流程 AV00—AV08](../../verification/acceptance-workflow.md)。实施任何任务前必须同时读取两份文档。

---

## 0. 当前检查点与全局约束

2026-10-17：技术方案已由用户确认。Agent 基线为 `eaeb0496fff6c4ae9f409b7812700906afc938b3`，分支 `codex/acceptance-workflow-v2` 已直接从该 `master` 创建；方案提交为 `e85e26d14aa9115b01687b1d4e8d474a9fbdcbcb`。本计划只描述未来实现，所有未勾选步骤均没有运行结果。

- 按 AV2-00 → AV2-09 顺序，由同一个主 Agent 完成开发、自测、按步骤验收、文档和精确提交；不自动派开发或验收子 Agent。
- 新增模块、公开类型、函数、核心分支、数据转换及测试场景使用详细、准确的中文注释。代码标识和外部协议字段可保留英文。
- 每个任务先建立能够命中指定断言的失败测试，再做最小实现；导入错误、路径错误、依赖缺失或命令错误不能作为有效红测。
- `.runtime/acceptance/` 保存脱敏运行证据并由 `.gitignore` 排除。密码、令牌、私有配置正文、真实用户数据及完整敏感请求不得进入源码、YAML、日志或提交。
- 低可用内存只记录观测，不设置固定 2GB 门槛；资源读数缺失或非法、OOM、请求错误以及既定质量/性能门槛失败仍阻塞。
- 基础工具验收只证明门控自身可靠。AG05 的完整 V0—V8、真实模型/工具/服务、Android UI、质量与性能仍须在 AG05 冻结规格和数据后实际执行。
- 每个 AV2 任务闭合时记录源码树、命令、退出码、实际结果和证据路径并精确提交。全部任务完成后先报告结果，再询问当次合入 `master`；此前不得合并。
- 每个 AV2 任务完成、受阻或修复复验后及时回写本计划和项目级共享检查点；冻结期间先写独立验收报告，退出冻结后再勾选计划。进度文档更新本身不触发无关业务全量。

## 1. 文件与职责

以下路径均相对 Agent 仓库根目录；“新增”表示当前基线不存在。

| 操作 | 路径 | 职责 |
|---|---|---|
| 新增 | `config/acceptance/task-manifest.schema.yaml` | 任务清单 JSON Schema；约束仓库、冻结输入、分母、动作和证据目录 |
| 新增 | `config/acceptance/verification-policy.yaml` | V0—V8、变更类别、动作元数据、依赖、资源和身份输入 |
| 新增 | `config/acceptance/tasks/acceptance-v2-selftest.yaml` | 门控自身的本地、无外部副作用验收清单 |
| 新增 | `config/acceptance/tasks/ag05-end-to-end.yaml` | AG05 仓库基线、冻结输入和必需动作入口 |
| 新增 | `tests/acceptance/__init__.py`、`models.py` | 领域类型、Schema/策略加载和跨字段校验 |
| 新增 | `tests/acceptance/actions.py` | 固定动作注册表、安全参数构造、执行与结果验证 |
| 新增 | `tests/acceptance/selection.py` | Git 差异读取、变更分类、依赖闭包和保守扩大 |
| 新增 | `tests/acceptance/fingerprint.py` | 文件、配置、工具、环境和候选的规范化证据身份 |
| 新增 | `tests/acceptance/preflight.py` | 按已选动作依赖裁剪的环境预检 |
| 新增 | `tests/acceptance/evidence.py` | 原子证据索引、复用判断、失败台账和最终闭合 |
| 新增 | `tests/acceptance/cli.py` | `validate/preflight/select/run/finalize` 统一入口和退出码 |
| 新增 | `tests/acceptance/test_*.py` | 上述模块的定向、故障和集成测试 |
| 新增 | `docs/verification/acceptance-workflow.md` | 把已生效的 AV00—AV08 纳入版本库，并补充 V0—V8 命令入口 |
| 新增 | `docs/verification/acceptance-workflow-v2/2026-10-17-implementation-acceptance.md` | 本次门控实现的五维验收报告 |
| 修改 | `AGENTS.md` | 用共享区最新单 Agent 规则替换旧“独立验收 Agent”规则，加入 v2 入口 |
| 修改 | `docs/TODO.md` | 记录验收流程 v2 的实际状态及 AG05 使用边界 |

项目级共享 `D:\project\-Demo-master` 不作为功能分支提交来源。AV2-09 只对其 `AGENTS.md`、`docs/TODO.md`、本方案、本计划和验收流程做目标化同步，保留共享工作区其他改动。

## 2. 固定公开接口与退出码

实现期间保持以下接口稳定，后续任务只通过这些接口组合，不直接读取其他模块内部字段：

```python
# tests/acceptance/models.py
load_policy(path: Path) -> VerificationPolicy
load_task_manifest(path: Path, schema_path: Path, policy: VerificationPolicy) -> TaskManifest
resolve_repository_roots(manifest: TaskManifest, environ: Mapping[str, str]) -> dict[str, Path]

# tests/acceptance/selection.py
read_git_changes(root: Path, base: str, candidate: str) -> tuple[ChangedPath, ...]
select_actions(manifest: TaskManifest, policy: VerificationPolicy,
               changes: Sequence[ChangedPath]) -> SelectionResult

# tests/acceptance/fingerprint.py
build_evidence_identity(action: ActionPolicy, context: RuntimeContext) -> EvidenceIdentity
compare_identity(previous: EvidenceIdentity,
                 current: EvidenceIdentity) -> IdentityComparison

# tests/acceptance/preflight.py
run_preflight(selection: SelectionResult, context: RuntimeContext) -> PreflightReport

# tests/acceptance/actions.py
run_registered_action(action: ActionPolicy, context: RuntimeContext) -> CommandResult

# tests/acceptance/evidence.py
decide_reuse(previous: EvidenceRecord, current: EvidenceIdentity,
             candidate_id: str) -> ReuseDecision
finalize_evidence(manifest: TaskManifest, selection: SelectionResult,
                  evidence: EvidenceIndex, failures: FailureLedger) -> FinalSummary
```

CLI 退出码固定为：`0` 成功，`2` 清单/策略/参数错误，`3` 前置阻塞，`4` 已执行动作失败，`5` 必需证据不完整。未捕获异常仍由 Python 返回非零并保存失败记录，不能映射成通过。

## AV2-00 版本化治理文档、Schema 与策略契约（V0）

**前置：** 已确认方案及当前分支检查点。**文件：** 新增 `docs/verification/acceptance-workflow.md`、`config/acceptance/task-manifest.schema.yaml`、`config/acceptance/verification-policy.yaml`、`tests/acceptance/__init__.py`、`tests/acceptance/test_policy_contract.py`。

- [x] **AV2-00.1** 将项目级共享的 AV00—AV08 原文纳入分支，追加“AV 与 V 的映射、命令入口、结构化产物、退出码和 2GB 门槛取消”章节；不得删减真实链路、UI、性能、隔离构建或合并授权要求。**通过条件：** 原有九个 AV 编号及不可省项可逐条对应；新章节不改历史事实。**证据：** 文档差异和条款映射表。

- [x] **AV2-00.2** 先写 Schema/策略失败测试，覆盖缺 `task_id`、数据集缺 `denominator`、未知动作、动作依赖环、未登记阶段和任务清单内出现 `command`。测试核心如下：

  ```python
  """故意构造非法清单，证明 V0 会在任何外部动作前失败。"""
  def test_manifest_rejects_dataset_without_denominator(schema: dict) -> None:
      manifest = valid_manifest()
      del manifest["frozen_inputs"]["datasets"][0]["denominator"]
      with pytest.raises(jsonschema.ValidationError):
          jsonschema.validate(manifest, schema)

  def test_task_manifest_cannot_define_a_command(schema: dict) -> None:
      manifest = valid_manifest()
      manifest["command"] = "python -m pytest"
      with pytest.raises(jsonschema.ValidationError):
          jsonschema.validate(manifest, schema)
  ```

- [x] **AV2-00.3** 运行 `python -m pytest tests/acceptance/test_policy_contract.py -q` 并保存首次失败。**通过条件：** 失败明确指向 Schema/策略文件缺失或指定约束未实现；收集/导入错误为零。**证据：** `.runtime/acceptance/av2-00/red.log`。

- [x] **AV2-00.4** 编写两个 YAML。Schema 对对象使用 `additionalProperties: false`；冻结文档要求 `path/sha256`，数据集额外要求正整数 `denominator`；动作 ID 只允许策略中已注册值。策略明确 `V0`—`V8` 顺序、七种证据状态、动作依赖、资源、前置依赖和身份输入。任务 YAML 不提供 shell、工作目录或环境变量值。

- [x] **AV2-00.5** 运行同一测试并执行 `python -c "import yaml,jsonschema;print('acceptance-dependencies-ok')"`。**通过条件：** 测试全过、依赖可导入、策略 DAG 无环、所有类别引用已登记动作。**证据：** `green.log` 与解析后的动作/类别计数。

- [x] **AV2-00.6** 复核中文注释和文档映射，精确提交。**提交：** `git commit -m "docs: 版本化验收流程 v2 契约"`。**完成条件：** 仅本任务文件进入提交，提交树可重读。

AV2-00 检查点（2026-10-17）：有效红测为 10 项指定失败，均指向 Schema/策略尚未实现；首轮绿测发现数据集 `allOf` 误拒绝 `denominator`，改为显式对象后 10 项全过，PyYAML/jsonschema 导入通过。基线全量另有 1 项已知旧失败和 pytest 默认临时目录权限错误，均与本任务增量分列，后续使用任务专用 `--basetemp`。

## AV2-01 领域模型与清单加载器（V0）

**前置：** AV2-00。**文件：** 新增 `tests/acceptance/models.py`、`tests/acceptance/test_models.py`。

- [x] **AV2-01.1** 为枚举、不可变数据类、UTF-8 YAML 加载、环境根目录解析和跨字段校验建立失败测试。覆盖重复动作、未知仓库、空 SHA、数据集分母零、根环境变量缺失和证据目录逃出 `.runtime/acceptance/`。

  ```python
  """根路径只从命名环境变量解析，清单不能携带机器绝对路径。"""
  def test_repository_root_requires_named_environment(tmp_path: Path) -> None:
      manifest = manifest_with_repository("agent", "AGENT_REPO_ROOT")
      with pytest.raises(ManifestError, match="AGENT_REPO_ROOT"):
          resolve_repository_roots(manifest, {})
      roots = resolve_repository_roots(
          manifest, {"AGENT_REPO_ROOT": str(tmp_path.resolve())}
      )
      assert roots == {"agent": tmp_path.resolve()}
  ```

- [x] **AV2-01.2** 运行 `python -m pytest tests/acceptance/test_models.py -q`，确认失败命中 `tests.acceptance.models` 缺失或指定校验，不把 YAML 语法错误当作业务断言。保存红测。

- [x] **AV2-01.3** 实现 `Stage`、`EvidenceStatus`、`RepositorySpec`、`FrozenInput`、`ActionPolicy`、`TaskManifest`、`VerificationPolicy`、`ChangedPath`、`SelectionResult`、`RuntimeContext`、`CommandResult`、`EvidenceIdentity`、`IdentityComparison`、`PreflightCheck`、`PreflightReport`、`EvidenceRecord`、`EvidenceIndex`、`FailureRecord`、`FailureLedger`、`ReuseDecision` 和 `FinalSummary` 不可变类型，以及 `ManifestError`、`ExecutionError`、`FinalizationError` 三类边界异常；所有集合在加载后规范化为 tuple/frozenset，路径使用 `Path.resolve()` 并检查边界。

- [x] **AV2-01.4** 实现 `load_policy/load_task_manifest/resolve_repository_roots`。先由 jsonschema 校验原始对象，再校验动作引用、依赖 DAG、仓库引用、SHA256 格式和冻结路径存在性；异常统一为含字段路径的 `ManifestError`，不包含配置正文。

- [x] **AV2-01.5** 运行 `python -m pytest tests/acceptance/test_models.py tests/acceptance/test_policy_contract.py -q`。**通过条件：** 所有正反例通过；异常只显示字段名、路径和原因。**证据：** JUnit 与 `green.log`。

- [x] **AV2-01.6** 精确提交。**提交：** `git commit -m "feat: 建立验收任务模型与清单校验"`。

AV2-01 检查点（2026-10-17）：6 项有效红测均命中领域模型缺失；实现不可变模型、策略 DAG/阶段校验、Schema 包装、冻结文件真实摘要和环境根解析。首轮绿测发现测试构造同时触发跨阶段逆向依赖，调整为同阶段自环后 16 项全过；没有访问外部服务或私有配置。

## AV2-02 固定动作注册表与安全执行器（V1—V8 公共能力）

**前置：** AV2-01。**文件：** 新增 `tests/acceptance/actions.py`、`tests/acceptance/test_actions.py`；按需要修改 `models.py` 和策略动作元数据。

- [x] **AV2-02.1** 建立失败测试，证明任务清单不能注入命令，动作参数中的 `;`、`|`、反引号和 `$()` 只作为单个普通参数传递，未登记 handler 拒绝，超时被分类，环境中的密码值在命令记录和日志中被替换为 `[REDACTED]`。

  ```python
  """执行器必须使用参数数组；恶意文本不能变成第二条命令。"""
  def test_runner_never_uses_shell(fake_subprocess: FakeSubprocess) -> None:
      action = registered_echo_action("文本; Remove-Item C:\\unsafe")
      result = run_registered_action(action, runtime_context(fake_subprocess))
      assert fake_subprocess.calls[0].shell is False
      assert fake_subprocess.calls[0].argv[-1] == "文本; Remove-Item C:\\unsafe"
      assert result.exit_code == 0
  ```

- [x] **AV2-02.2** 运行 `python -m pytest tests/acceptance/test_actions.py -q` 并保存指定失败；测试双不允许真正启动外部服务或写业务数据库。

- [x] **AV2-02.3** 实现受信 handler：`python_module`、`pytest_files`、`maven_tests`、`maven_package`、`gradle_tasks`、`maestro_flow` 和 `internal_check`。每个 builder 只接收策略允许的结构化参数，返回 `tuple[str, ...]`；生产执行统一使用 `subprocess.run(argv, shell=False, cwd=..., timeout=..., check=False)`。

- [x] **AV2-02.4** 实现资源互斥、超时、开始/结束时间、退出码、脱敏 argv、日志文件和所需产物验证。日志脱敏使用本轮声明的 secret 环境变量值集合；结构化命令记录只保存 secret 名称及是否存在。

- [x] **AV2-02.5** 运行 `python -m pytest tests/acceptance/test_actions.py tests/acceptance/test_models.py -q`。**通过条件：** 注入、未登记动作、超时、非零退出和缺产物均有确定分类；成功结果包含脱敏命令和证据路径。**证据：** JUnit、临时命令记录。

- [x] **AV2-02.6** 精确提交。**提交：** `git commit -m "feat: 增加安全验收动作注册表"`。

AV2-02 检查点（2026-10-17）：6 项红测命中执行器缺失；实现七类固定 handler、参数字段白名单、仓库/工作目录边界、`shell=False` 参数数组、资源锁、超时/非零分类、密钥脱敏和必需产物校验。定向组合 12 项全过，危险文本只作为单个参数进入测试双，未启动真实外部服务。

## AV2-03 Git 差异分类与动作选择（V0）

**前置：** AV2-02。**文件：** 新增 `tests/acceptance/selection.py`、`tests/acceptance/test_selection.py`；修改 `verification-policy.yaml`。

- [x] **AV2-03.1** 为纯文档、冻结规格、共享夹具、Agent 逻辑、协议/Schema、Android 资源、性能路径、删除和未知文件建立表驱动失败测试。必须断言：自动选择只扩大；`mandatory_actions` 始终保留；未知或冲突路径触发相关仓最终全量及跨仓组合。

  ```python
  """未知源码无法证明无影响，因此必须落入保守动作集合。"""
  def test_unknown_source_expands_instead_of_skipping() -> None:
      result = select_actions(
          ag05_manifest(), policy(), (ChangedPath("A", "service/new_boundary.py"),)
      )
      assert "crossrepo.contract-combination" in result.selected_actions
      assert "agent.full-regression" in result.selected_actions
      assert result.expansion_reasons["agent.full-regression"] == "unknown_scope"
  ```

- [x] **AV2-03.2** 运行 `python -m pytest tests/acceptance/test_selection.py -q` 并保存首次失败；每个参数化用例必须报告路径、预期类别和缺失动作。

- [x] **AV2-03.3** 实现 `read_git_changes`，使用 `git diff --name-status -z` 读取新增、修改、删除和重命名；不解析人类可读日志。实现规范化 POSIX 路径和多类别并集。

- [x] **AV2-03.4** 实现 `select_actions`：`mandatory ∪ requested ∪ category actions ∪ dependency closure`；按 V 阶段、策略声明顺序稳定排序。文档进度只选择文档审计；冻结规格和验收标准归入规则变更，不走普通文档捷径。

- [x] **AV2-03.5** 运行定向测试，并用真实分支执行 `python -m tests.acceptance.cli` 尚不可用前的 Python 小脚本调用 `read_git_changes`，核对方案提交只被识别为冻结规格/计划文档。**通过条件：** 结果确定、无漏文件、无缩小必需项。**证据：** `selection-unit.json`。

- [x] **AV2-03.6** 精确提交。**提交：** `git commit -m "feat: 按变更保守选择验收动作"`。

AV2-03 检查点（2026-10-17）：14 项红测命中选择器缺失；实现 NUL 分隔 Git 差异、重命名旧/新路径、多类别并集、删除/未知保守扩大、必需/请求/人工类别并集和稳定依赖闭包。14 项全过；真实分支从基线到候选读取 11 个变更，确定识别 `documentation_progress/frozen_governance/acceptance_driver`，选择四个门控自身动作。

## AV2-04 证据身份与失效判断（V0—V8 公共能力）

**前置：** AV2-03。**文件：** 新增 `tests/acceptance/fingerprint.py`、`tests/acceptance/test_fingerprint.py`；修改 `models.py` 和策略身份字段。

- [x] **AV2-04.1** 建立失败测试，覆盖同身份、不同候选但相关输入不变、源码变化、规格变化、数据/分母变化、模型/提示词/阈值变化、驱动变化、APK/设备变化和仅进度文档变化。比较结果必须列出具体失效字段。

  ```python
  """数据内容或固定分母任一变化都必须拒绝质量证据复用。"""
  def test_quality_identity_reports_dataset_and_denominator_changes() -> None:
      previous = identity(dataset_sha="a" * 64, denominator=80)
      current = identity(dataset_sha="b" * 64, denominator=79)
      comparison = compare_identity(previous, current)
      assert comparison.reusable is False
      assert comparison.changed_fields == (
          "datasets.ag05.sha256", "datasets.ag05.denominator"
      )
  ```

- [x] **AV2-04.2** 运行 `python -m pytest tests/acceptance/test_fingerprint.py -q`，保存红测和参数化失败标识。

- [x] **AV2-04.3** 实现文件原始字节 SHA256、工作树 Git blob、规范化 JSON 摘要、工具版本摘要和动作相关字段选择。身份对象同时保存 `candidate_id` 与 `action_identity_id`，前者区分候选，后者用于证明未受影响复用。

- [x] **AV2-04.4** 实现 `compare_identity`：同候选且动作身份相同为 `reused_exact`；候选不同但动作身份相同为 `reused_unaffected`；任一相关字段变化拒绝并返回排序稳定的字段名。动态在线状态不纳入长期身份，而由本轮 preflight 单独验证。

- [x] **AV2-04.5** 运行 `python -m pytest tests/acceptance/test_fingerprint.py tests/acceptance/test_selection.py -q`。**通过条件：** 所有失效矩阵通过；普通进度文档不使产品动作身份变化，冻结规格变化会使相关身份变化。**证据：** JUnit 与比较样例 JSON。

- [x] **AV2-04.6** 精确提交。**提交：** `git commit -m "feat: 建立验收证据身份与失效规则"`。

AV2-04 检查点（2026-10-17）：9 项红测均以“尚未实现证据身份模块”进入测试调用阶段；实现原始字节 SHA256、工作树 Git blob、规范化 JSON、动作相关路径选择、冻结输入与运行身份强校验，以及字段级稳定差异。补齐规格和测试驱动显式失效用例后，指纹与选择器组合 25 项全过；JUnit 和比较样例位于 `.runtime/acceptance/av2-04/`，模型、数据分母、APK、设备等变化均不可复用，仅候选变化且动作相关输入不变时允许 `reused_unaffected`。

## AV2-05 依赖感知环境预检（V1）

**前置：** AV2-04。**文件：** 新增 `tests/acceptance/preflight.py`、`tests/acceptance/test_preflight.py`；修改 `models.py`、`verification-policy.yaml`。

- [x] **AV2-05.1** 建立失败测试，覆盖：仅 Python 动作不要求模拟器；UI 动作要求 ADB/Maestro/设备；在线动作要求模型合成探针；MySQL 动作要求数据库与 Schema；端口冲突返回所有者；私有配置只报告存在性；可用内存低但合法时为披露，非法读数和 OOM 记录为阻塞。

  ```python
  """未选择 UI 动作时不得因本机没有模拟器而阻塞纯 Python 验收。"""
  def test_preflight_checks_only_selected_dependencies() -> None:
      report = run_preflight(
          selection_for("acceptance.driver-guards"), fake_runtime(with_android=False)
      )
      assert report.blocking_failures == ()
      assert "android_device" not in {check.name for check in report.checks}
  ```

- [x] **AV2-05.2** 运行 `python -m pytest tests/acceptance/test_preflight.py -q`，确认失败来自缺少预检实现而非真实本机环境。

- [x] **AV2-05.3** 实现命令版本、Python UTF-8/导入、私有路径可读、证据目录可写、端口、MySQL 只读、模型最小合成探针、Android 设备/APK 和 CPU/内存/磁盘检查。所有探针通过可注入适配器测试，生产适配器才访问本机或网络。

- [x] **AV2-05.4** 实现依赖裁剪与复用：从已选动作的 `preflight` 集合取并集；同一候选且环境身份相同时复用静态版本检查，模型、服务、数据库和设备在线性检查在相应实际阶段前重做。任何探针都设置策略超时。

- [x] **AV2-05.5** 运行定向测试，再用 selftest 清单实测本机 Python、Git、依赖、目录和资源读数；该清单不得触发 MySQL、模型或 Android。**通过条件：** 结构化结果完整、低内存不因固定阈值失败、无密钥值。**证据：** `.runtime/acceptance/acceptance-v2-selftest/preflight.json`。

- [x] **AV2-05.6** 精确提交。**提交：** `git commit -m "feat: 增加依赖感知验收预检"`。

AV2-05 检查点（2026-10-17）：10 项红测均在调用阶段命中预检模块缺失；实现按动作裁剪的固定命令、UTF-8/依赖、私有路径、证据目录、模型合成、MySQL 只读 Schema、端口所有者、Android 设备/APK 和资源探针，以及同候选同环境静态复用、动态状态重检和统一超时/脱敏。门控相关组合 57 项全过；本机 selftest 仅运行 Python、Git、证据目录和资源四项，未调用模型、数据库或 Android，阻塞项为空。资源探针不设固定空闲内存门槛，低内存只记录 `disclosed`，非法读数和 OOM 仍阻塞。

## AV2-06 证据索引、失败台账与最终闭合（V2、V8）

**前置：** AV2-05。**文件：** 新增 `tests/acceptance/evidence.py`、`tests/acceptance/test_evidence.py`、`tests/acceptance/test_driver_guards.py`；修改 `models.py`。

- [x] **AV2-06.1** 为原子写入、七种状态、复用引用、失败分类、修复复验和最终闭合建立失败测试。`pending/blocked/failed`、候选不一致、缺命令退出码、失败未闭合或必需动作缺失时，`finalize_evidence` 必须拒绝通过。

  ```python
  """任何必需动作证据不足都不能生成通过结论。"""
  @pytest.mark.parametrize("status", ["pending", "blocked", "failed"])
  def test_finalize_rejects_incomplete_mandatory_action(status: str) -> None:
      index = evidence_index(status_for_required=status)
      with pytest.raises(FinalizationError, match="agent.goal-recovery"):
          finalize_evidence(manifest(), selection(), index, empty_failure_ledger())
  ```

- [x] **AV2-06.2** 建立 V2 驱动自测，故意构造漏样本、错对象、错工具、越权、重复写入、错误证据复用和命令错误；每个用例只在指定原因码出现时通过，不能仅断言“抛了异常”。

- [x] **AV2-06.3** 运行 `python -m pytest tests/acceptance/test_evidence.py tests/acceptance/test_driver_guards.py -q` 并保存首次指定失败。

- [x] **AV2-06.4** 实现 UTF-8 临时文件 + `os.replace` 原子保存、`manifest.json/preflight.json/selection.json/evidence-index.json/failure-ledger.json/final-summary.json` 固定结构、复用来源链和失败 supersedes 关系。通过状态只接受 `new_run/reused_exact/reused_unaffected` 且需结果验证成功。

- [x] **AV2-06.5** 实现 `finalize_evidence` 五维汇总：需求符合性、代码质量、实际运行、源码可构建性、适用性能。它只读取结构化字段和动作验证结果，不搜索日志中的 `passed` 字符串，也不执行 Git 提交、合并、推送或部署。

- [x] **AV2-06.6** 运行两个测试文件及 `test_fingerprint.py`。**通过条件：** 故意错误全部被正确原因码阻塞；修复证据只替代其声明的失败；最终汇总不泄漏输入正文。**证据：** JUnit、负例证据目录。

- [x] **AV2-06.7** 精确提交。**提交：** `git commit -m "feat: 建立验收证据索引与闭合门禁"`。

AV2-06 检查点（2026-10-17）：28 项红测均在调用阶段命中证据模块缺失；实现 UTF-8 临时文件与 `os.replace` 原子写入、七状态序列化、动作唯一登记、复用身份和来源链、失败追加与精确 supersedes、五维结构化闭合以及六个固定顶层证据文件。漏样本、错对象、错工具、越权、重复写、错误身份和命令错误分别命中指定原因码；证据/门禁/身份组合 39 项通过，门控全套 85 项通过，负例样例位于 `.runtime/acceptance/av2-06/negative-evidence/`。

## AV2-07 CLI 编排与恢复（V0—V8）

**前置：** AV2-06。**文件：** 新增 `tests/acceptance/cli.py`、`tests/acceptance/test_cli.py`、`config/acceptance/tasks/acceptance-v2-selftest.yaml`；修改策略动作注册。

- [x] **AV2-07.1** 为五个子命令和固定退出码建立失败测试。覆盖：`validate` 不启动动作；`select` 不访问服务；`run --through V4` 不执行 V5；`run --actions` 自动补依赖但拒绝未选/未知动作；失败后再次运行只恢复未通过且身份仍匹配的动作；`finalize` 不完整返回 5。

  ```python
  """阶段上限必须阻止昂贵阶段越界执行。"""
  def test_run_through_v4_never_executes_v5(cli_runner: CliRunner) -> None:
      result = cli_runner.invoke(["run", SELFTEST_MANIFEST, "--through", "V4"])
      assert result.exit_code == 0
      assert result.executed_stages == ("V2", "V3", "V4")
      assert "V5" not in result.executed_stages
  ```

- [x] **AV2-07.2** 运行 `python -m pytest tests/acceptance/test_cli.py -q`，保存红测；测试使用临时仓库和假动作，不调用真实模型、数据库或设备。

- [x] **AV2-07.3** 使用 argparse 实现 `validate/preflight/select/run/finalize`，公共参数为实际清单路径和可选 `--policy`。输出只打印 JSON 摘要及安全证据路径；详细日志写证据目录。

- [x] **AV2-07.4** 实现运行顺序：加载/校验 → 解析仓库 → 选择 → 本轮前置 → 身份/复用 → 顺序执行 → 验证产物 → 原子登记。相同资源默认串行；只在策略明确 `parallel_safe: true` 且资源集合不相交时允许并行，首版 CLI 默认不开并行开关。

- [x] **AV2-07.5** 创建 selftest 清单，只登记门控自身的 V2 驱动负例、V3 定向测试和 V4 模块组合，不声明外部服务。依次实测：

  ```text
  python -m tests.acceptance.cli validate config/acceptance/tasks/acceptance-v2-selftest.yaml
  python -m tests.acceptance.cli preflight config/acceptance/tasks/acceptance-v2-selftest.yaml
  python -m tests.acceptance.cli select config/acceptance/tasks/acceptance-v2-selftest.yaml --base eaeb0496fff6c4ae9f409b7812700906afc938b3 --candidate HEAD
  python -m tests.acceptance.cli run config/acceptance/tasks/acceptance-v2-selftest.yaml --through V4
  python -m tests.acceptance.cli finalize config/acceptance/tasks/acceptance-v2-selftest.yaml
  ```

  **通过条件：** 五条命令退出 0；证据目录结构完整；同身份第二次运行记录有效复用而不重复执行动作。

- [x] **AV2-07.6** 运行 `python -m pytest tests/acceptance -q`，再精确提交。**提交：** `git commit -m "feat: 提供验收流程 v2 命令入口"`。

AV2-07 检查点（2026-10-17）：7 项 CLI 红测均命中入口缺失；实现五个 argparse 子命令和退出码 0/2/3/4/5，阶段/动作裁剪在预检前完成，动作子集自动补依赖，逐动作保存命令、身份、证据索引和失败台账，同身份恢复只重跑未通过动作。门控全套 92 项通过；selftest 五条真实命令全部退出 0，实际选择 `docs.audit` 及 V2—V4 三个门控动作且未请求外部服务，首次运行四项，第二次运行四项全部按身份复用、零动作重复执行，最终五维适用项通过。证据位于 `.runtime/acceptance/acceptance-v2-selftest/`。

## AV2-08 AG05 动作清单与覆盖映射（V0）

**前置：** AV2-07；只建立 AG05 入口，不宣称 AG05 业务验收通过。**文件：** 新增 `config/acceptance/tasks/ag05-end-to-end.yaml`、`tests/acceptance/test_ag05_manifest.py`；修改 `verification-policy.yaml`。

- [x] **AV2-08.1** 核对 Agent `master` 与 Android/Spring `master` 的实际 SHA、根环境变量和已有 AG01—AG04 测试/运行器/马斯特罗流。若 master 已变化，先记录新 SHA 和差异，不沿用本计划中的旧值。**通过条件：** 每个仓库基线可解析且工作树来源清楚。**证据：** `source-start.json`。

- [x] **AV2-08.2** 建立清单覆盖失败测试，要求十三类、上下文/指代、切换暂停取消恢复、目标部分失败、真实工具与权限、未知写入、Android、质量、性能、双仓构建和最终回归都有稳定动作 ID；动作必须落在正确 V 阶段并有前置依赖。

  ```python
  """AG05 清单必须覆盖所有既有能力层，不能只跑最终 pytest 全量。"""
  def test_ag05_manifest_has_required_risk_coverage() -> None:
      manifest, policy = load_ag05()
      covered = {risk for action_id in manifest.mandatory_actions
                 for risk in policy.actions[action_id].risk_tags}
      assert covered == {
          "intent13", "context_coreference", "task_lifecycle", "goal_recovery",
          "real_tools", "authorization", "unknown_write", "android_ui",
          "quality", "performance", "isolated_build", "full_regression",
      }
  ```

- [x] **AV2-08.3** 在策略中登记 AG05 使用的实际动作：V2 驱动保护；V3 的 `agent.intent13/context/task-lifecycle/goal-recovery`；V4 的跨模块及跨仓契约；V5 的四组现有在线运行器和真实工具/权限/未知写核查；V6 的 Android 构建、AG03/AG04 Maestro；V7 的现有质量与性能驱动；V8 的 Agent 全量、Spring 全量/打包、Android 单测/lint/构建和隔离源码闭合。动作参数只放受信策略，不放任务清单。

- [x] **AV2-08.4** 创建可通过 V0 校验的 AG05 清单，固定 AG01—AG04 已有方案、计划、契约和数据集的真实 SHA256/分母、两个仓库基线、必需动作及 `.runtime/acceptance/ag05-end-to-end`。清单元数据明确这些是“既有分层回归输入”；尚未形成的 AG05 统一多轮金标不得伪造摘要或分母，须在 AG05 规格任务中作为新增冻结输入后才允许完整运行。

- [x] **AV2-08.5** 运行 `python -m pytest tests/acceptance/test_ag05_manifest.py tests/acceptance/test_policy_contract.py -q`，再运行 `validate` 和 `select`。**通过条件：** 清单与动作映射校验通过，选择结果覆盖所有风险且不启动外部动作；另以结构化 `future_required_inputs` 报告 AG05 统一多轮金标、固定门槛和新场景编号尚待其规格冻结。该缺口不影响门控工具交付，也不能计作 AG05 业务通过。**证据：** 覆盖矩阵、选择结果和未来输入清单。

- [x] **AV2-08.6** 精确提交。**提交：** `git commit -m "config: 建立 AG05 验收动作映射"`。

AV2-08 检查点（2026-10-17）：确认 Agent master 为 `eaeb0496fff6c4ae9f409b7812700906afc938b3`，phone Android/Spring master 为 `4140603204b16134ff1a62f2653808b07c00f686`；phone 仅存在任务外未跟踪内容，本任务只读核对。9 项清单红测命中 AG05 清单缺失；首次绿测又发现策略引用了不存在的 AG04 Maestro 文件，已按 phone master 的实际“执行操作”和“六状态”两条流程拆成两个必需动作并纳入 Android 最终回归依赖。最终清单固定 8 份 AG01—AG04 规格/计划、3 份契约、4 份既有分层数据（120/120/120/80）和 26 个必需动作；定向 19 项、门控全套 101 项通过，`validate/select` 均退出 0 且未启动外部动作。覆盖矩阵、来源和未来输入缺口位于 `.runtime/acceptance/ag05-end-to-end/`；AG05 统一多轮金标、固定门槛和新场景编号仍待 AG05 规格冻结，未计作业务通过。

## AV2-09 综合验收、文档同步与合并检查点（V0—V8 工具自身）

**前置：** AV2-00—AV2-08。**文件：** 新增 `docs/verification/acceptance-workflow-v2/2026-10-17-implementation-acceptance.md`；修改 `AGENTS.md`、`docs/TODO.md`、验收流程文档和本计划状态。共享区只做目标化同步。

- [x] **AV2-09.1** 在提交前完成低成本审查：检查所有新增 Python/YAML/测试的中文说明；扫描密钥、绝对私有配置和未注册命令；核对规格第 16 节每条验收标准都有测试或明确归入未来 AG05 完整运行。**通过条件：** 无未解释缺口；动态进度未写入冻结规格。

- [x] **AV2-09.2** 对稳定候选运行 `python -m pytest tests/acceptance -q -ra --junitxml=.runtime/acceptance/final/junit.xml`，随后按 AV2-07.5 完整运行 selftest 清单两次。**通过条件：** 定向与组合全过；第二轮只复用身份完全相同的动作；故意错误仍全部阻塞。

- [x] **AV2-09.3** 在不修改开发工作区的临时 Git worktree/归档快照中，对精确候选运行依赖导入、`python -m compileall -q tests/acceptance`、全部 acceptance 测试和 selftest CLI。**通过条件：** 仅拟提交文件即可构建和运行；不依赖开发目录未跟踪文件。**证据：** 候选 SHA、命令、退出码和隔离路径。

- [x] **AV2-09.4** 生成五维报告，分别写需求符合性、代码质量、实际运行、源码可构建性和适用性能。门控工具本身不做业务性能结论；记录 CLI 自身耗时和重复动作节省数，明确 AG05 完整 V0—V8 尚待其冻结规格后执行。

- [x] **AV2-09.5** 将分支 `AGENTS.md` 更新为用户 2026-10-17 提供的现行规范，移除旧“独立验收 Agent”要求，保留单主 Agent、必需项、APK 清理和合并授权；`docs/TODO.md` 记录流程 v2 已实现/实际状态与 AG05 缺口。文档变化只做差异、链接和证据映射检查，不重跑无关业务全量。

- [x] **AV2-09.6** 把已确认方案、实施计划、验收流程和状态增量同步到 `D:\project\-Demo-master`。同步前后分别核对共享文件差异，只修改本任务段落；不覆盖其他会话未提交内容。**通过条件：** 项目级共享可从 AGENTS/TODO 进入同一版本文档。

- [x] **AV2-09.7** 精确提交最终文档和报告，核对 `git diff master...HEAD --stat`、提交列表、敏感扫描和工作区状态。**提交：** `git commit -m "docs: 闭合验收流程 v2 实施与验收"`。

- [x] **AV2-09.8** 向用户报告全部实际结果、失败修复、复用项、AG05 尚未执行项和精确提交号，并询问是否将 `codex/acceptance-workflow-v2` 合入 `master`。**通过条件：** 只有收到对本次合并的明确同意才执行合并；历史授权不沿用。

- [x] **AV2-09.9** 收到用户明确授权后，在专用干净工作树将功能分支快进合入 `master`，运行合入后冒烟并处理真实阻塞。若既有工作树与全新检出结论不同，保留首次失败，退出冻结修复后重新固定 `master` 候选，重跑受影响测试、门控全量和精确源码隔离闭合。**通过条件：** `master` 精确候选在既有及全新工作树均通过；正文修改仍能使冻结校验失败；报告和项目级共享记录实际合入版本、失败、修复及复验。**证据：** `.runtime/acceptance/post-merge/`。

AV2-09 隔离及合入检查点（2026-10-17）：合入前两个临时快照分别暴露 AG05 旧计划、selftest 规格/流程在全新 Windows worktree 中被 `core.autocrlf` 改写，导致原始字节摘要失效；9 项测试失败和 `validate` 退出码 2 均作为驱动失败保留，未计通过。补齐三份冻结文件的 `eol=lf` 属性并新增 AG05/selftest 新检出摘要测试后，提交差异审查又发现 5 个测试文件末尾多空行，清理后重新固定候选。合入前最终候选 `450eb36718bd9c7eb2ff44c56258d54bde353267` 在独立 worktree 中完成依赖导入、`compileall`、109 项测试和两轮 selftest：首轮 4 项新运行，次轮 4 项全部复用，所有命令退出 0。通过证据位于 `.runtime/acceptance/final/isolation/passing-450eb36/`。

用户明确确认后，`master` 快进到 `a5b32aefecbc2050ff8b347b33adce0ad44fffe6`。合入后原 30 项冒烟首次有 9 项因既有工作树残留 CRLF 而失败；索引和 Git 过滤后的候选字节均为冻结 LF，且 Git 判定工作树干净，证明 `.gitattributes` 与功能提交同时进入时不会重写旧检出文件。修复提交 `ab13d46ebcb78954fbf0b4dce0957427563aa1b9` 对 Git 干净文件核对索引经当前属性过滤后的候选检出字节，对实质正文修改和未跟踪文件仍核对工作区原始字节；新增旧行尾通过和正文修改拒绝两个回归场景。修复后原冒烟 30 项、门控全量 111 项通过；精确 `ab13d46` 在全新隔离工作树完成依赖导入、`compileall`、111 项测试及两轮 selftest，首轮执行 4 项、次轮复用 4/4。隔离依赖导入命令曾误列不存在的模块并在测试前退出 1，修正后通过；全部合入后证据位于 `.runtime/acceptance/post-merge/`。

## 3. 规格验收标准到任务的映射

| 规格标准 | 实现任务 | 最终证据 |
|---|---|---|
| 清单缺字段、摘要、分母或动作时失败 | AV2-00、AV2-01 | Schema/模型负例与退出码 2 |
| 漏样本、错工具、错对象、越权、重复写和命令错误被分类 | AV2-02、AV2-06 | V2 驱动保护原因码 |
| 已知路径确定选择，未知路径保守扩大 | AV2-03 | 选择矩阵与 `selection.json` |
| 相同身份可复用，相关字段变化拒绝 | AV2-04、AV2-06 | 身份差异和复用来源链 |
| 环境问题在昂贵动作前发现且不泄密 | AV2-05 | 裁剪预检与脱敏 `preflight.json` |
| 进度文档不触发业务全量，规格/契约/驱动会失效 | AV2-03、AV2-04 | 文档/规格对照用例 |
| 证据不完整不能生成通过结论 | AV2-06、AV2-07 | finalize 负例与退出码 5 |
| AG05 完成一次完整 V0—V8 并实测节省 | AV2-08 建入口；AG05 实施阶段执行 | AG05 独立完整验收报告，不能在本任务提前勾选 |

## 4. 实施完成定义

只有以下条件全部满足，验收流程 v2 实现才可报告完成：

1. AV2-00—AV2-09 每一步都有本轮真实证据并已回写；所有门控自身测试、CLI 组合和隔离候选验证通过。
2. 任何复用都能追到原证据、原身份、当前身份和不受影响理由；任何失败都保留首次记录和闭合关系。
3. 版本库与项目级共享的 AGENTS、验收流程、方案、计划和 TODO 入口一致，且没有覆盖其他任务改动。
4. AG05 清单明确区分“动作映射已建立”和“统一金标/完整 V0—V8 尚未执行”，不把结构校验写成业务通过。
5. 用户已明确授权本次合并；`master` 已包含实现、合入后兼容修复和最终文档闭合，精确隔离复验无阻塞遗留。
