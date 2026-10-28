# MP：本轮技术方案与实施计划核查 r1

日期：2026-10-28。本轮范围仅为文档规划，产品实施未开始。本报告不代替MP-00—MP-14验收。关联[技术方案](../../superpowers/specs/2026-10-28-matrix-performance-design-r1.md)、[实施计划](../../superpowers/plans/2026-10-28-matrix-performance-implementation-r1.md)、[验收矩阵](acceptance-matrix-r1.md)。

## 前置、版本和改动范围

- 用户明确选择Matrix、接受包体积开销，要求ANR/卡顿/冷启动/内存泄漏及独立Web；本轮授权制定详细方案和计划。
- 已读取项目级验收流程及适用技能；使用brainstorming、writing-plans、using-git-worktrees和verification-before-completion。同一主Agent执行，无委派。
- Agent基线master：`4e1b753f4502f7458e47f6b7144bb3be929bf983`。Phone基线master：`afa44da6826c07b33a06ece4d3797082904aaa23`，本轮只读Phone。
- 原共享Agent目录`D:/project/-Demo-master`位于`codex/group-buying-protocol-service`，HEAD `4f34b41e01ddcb989f1efb10f293c12be2a0caa5`；已有规则/实验/设计/数据库改动及未跟踪文档，不作为分支起点，不混入提交。
- 经应用原生工具从Agent master创建并附加`C:/Users/caid0/.codex/worktrees/matrix-performance-plan/-Demo-master`，分支`codex/docs-matrix-performance-20261028`。创建前后master SHA已核对。
- 本轮精确提交范围：技术方案、实施计划、验收矩阵、本报告以及`docs/TODO.md`的本任务追加入口，共5个Markdown文件；另在`.gitattributes`增加四份新文档的LF规则，共6个文件。共享原目录仅追加本任务指针，保留原内容；没有修改Android、后端、意图业务和任何既有验收结论。

## 源码与资料核查

| 核查对象 | 读取路径/依据 | 对方案的影响 |
|---|---|---|
| Android工具链 | Phone `android-app/build.gradle.kts`、`gradle/wrapper/gradle-wrapper.properties`、`app/build.gradle.kts` | AGP8.10.1/Gradle8.13/Kotlin2.1.20/KSP2.1.20-2.0.1/JVM17，API26/35；不能默认旧插件兼容 |
| 装配和导航 | `app/src/main/java/com/fandazi/app/FandaziApplication.kt`、`MainActivity.kt` | 新监控独立库/主进程装配，Fragment场景归属 |
| 首页有效链路 | `feature/home/HomeFragment.kt`、`CatalogViewModel.kt`及CatalogState实际使用 | 当前请求代次、列表提交和真实绘制作为就绪依据，不使用旧HomePresentationState |
| 网络边界 | `core/network/OfflineWriteInterceptor.kt`及业务装配 | 独立上传队列/连接资源，不改变业务禁止离线写重放语义 |
| 性能驱动 | `android-app/benchmark/src/main/java/com/fandazi/app/benchmark/FandaziJourneyBenchmark.kt` | 原驱动逐轮清数据；新增区分日常冷/首次/温启动及None/Partial |
| 原生依赖 | Android构建脚本中的sherpa-onnx AAR与本地模型校验 | 兼容需检查整个APK及原ABI，不能删ASR依赖让16KiB检查通过 |
| 后端与身份 | `backend/pom.xml`、`backend/src/main/java/com/fandazi/core/security/SecurityConfiguration.java` | 独立Spring性能服务/专库/管理员会话，不复用业务JWT |
| 统一验收 | Agent `docs/verification/acceptance-workflow.md`及现有V0—V8入口说明 | 未来先发现实际CLI/schema，登记稳定动作与证据，不另起绕过finalize的流程 |
| Matrix/Android官方资料 | 方案第11节全部链接；官方release、ActivityRefWatcher、AGP API、16KiB、系统启动/退出信息 | 默认Activity范围与Fragment扩展分开；旧Transform兼容门槛；系统证据补充不取代Matrix |

上述Phone相对路径除特别注明均相对于`android-app/app/src/main/java/com/fandazi/app/`或表中完整仓内路径；未来新增模块/接口只是设计，不声称现存。先前探索中的个别不存在路径和上游404已改查真实路径，不计产品失败，也不作为“不兼容”依据。PATH中未找到部分工具不等于机器没有安装；本轮未做完整产品环境预检。

## 文档核查范围与结果

本轮检查：60个稳定实施步骤均未勾选、73个场景族全覆盖且无重复、R01—R08覆盖、交叉链接可解析、只修改指定文档与其换行属性、无空白错误、精确暂存树中的内容与工作稿一致。检查脚本与输出保存在私有`.runtime/acceptance/matrix-performance/planning/`，不进入源码提交。

首次快照校验退出1，失败在新规格归档字节不一致。诊断确认Git blob为34761字节/LF，归档为35019字节/258处CRLF，仅换行规范化后完全相同；属于文档验收环境差异，不是产品兼容失败。参考本仓既有冻结文档规则，仅给四份新文档固定LF后重验，保留首次归档；不改历史冻结材料。TODO和属性文件不属于产品冻结规格，快照按Git换行规范化核对，四份新文档按原始字节核对。

运行结果：本轮新运行文档校验通过，退出0；15阶段/60个未勾选步骤、73个未运行场景族、17处相对链接、6个精确文件全部核对。`git diff --cached --check`退出0；由精确暂存树导出文档快照，四份新文档原始字节一致，其余两份按Git规范化内容一致。当前没有Android/Spring/Web构建、设备或数据库测试结果；文档检查不代表兼容通过。

| 命令/动作 | 退出码与实际结果 | 证据 |
|---|---|---|
| 双仓`git rev-parse HEAD/master`、分支/状态检查及定向`rg` | 0；基线与工具链、真实源路径核对一致；原工作区改动已记录 | 本轮工具记录及本报告前置表 |
| 首次`python .../verify_documents.py` | 1；归档CRLF差异，未记通过 | 首次`documents-*.zip`与本报告故障记录 |
| 修正LF后`python -X utf8 .runtime/acceptance/matrix-performance/planning/verify_documents.py` | 0；6文件、60步骤、73场景族、17链接，产品测试标记false | `verification-fd2a7e97c6c4.json`及同树归档 |
| `git diff --cached --check`及精确树`git archive` | 0；在校验器中实际执行，范围严格匹配 | 上述JSON的`sourceTree/sha256/isolatedDocumentSnapshot` |

该次通过候选树为`fd2a7e97c6c4871a5a87e550d50dcae11a95f805`；本段记录更新后会再校验最终候选，最终树及结果保存于同目录按树命名的JSON，不将报告自摘要写回自身造成循环。该记录不是产品验收证据复用；实施仍需重新冻结当时的完整规格和真实候选。

## 五维结论和后续门槛

| 维度 | 本轮适用范围 | 状态 |
|---|---|---|
| 需求符合性 | 用户要求已分解为方案、任务、兼容和验收条件 | 文档范围核查通过；方案待用户审阅 |
| 代码质量 | 无产品代码修改；检查文档一致性/链接/身份和精确范围 | 文档与换行规则核查通过 |
| 实际运行 | 只运行Git/文件读取与文档校验，未启服务/调用模型/运行App | 产品未运行 |
| 源码可构建性 | 文档变更不影响构建输入；精确暂存快照核对文档，产品编译本轮不适用 | 产品可构建性未新增验证 |
| 性能 | 预算、样本和判定方式已拟定，未进行性能实验 | 未测量，不声称达标 |

实施风险优先级：①Matrix原插件与AGP8兼容及必要受控适配；②Native Hook/16KiB/既有so全链；③Fragment/View/ViewModel取堆解析；④系统与应用启动定义、普通快启动全量摘要；⑤采集开销与真实设备资源。任何必需项缺证据时保留阻塞，不在运行后改门槛。

本轮未生成或验证APK，例行旧APK清理不适用；不删除其他任务现存包。尚未实现、部署或开启监控，未推送、未合入master。文档提交身份由Git和共享检查点记录；产品实施分支须从届时各仓master重新创建。
