# 饭搭子进阶功能整体实施计划

> 执行者约束：2026-10-04用户改为单Agent按步骤验收。主Agent在当前会话顺序开发、自测、冻结、验收、修复和精确提交，不另派验收Agent。实施使用executing-plans；UI按已确认Figma到XML、不采用TDD，非UI逻辑建立实际行为测试。每步执行下方验收动作并保存证据后才可勾选。用户已明确授权按本计划编码；ASR本轮验收依后续用户指令暂缓。

**Goal:** 补齐真实餐图、迁移redBook本地ASR、完成九项Android优化，交付套餐对比及公开目录弱网离线浏览。

**Architecture:** Android继续只访问Spring；本地ASR只回填文字。九项优化分别处理传输、解析、缓存、状态恢复、视图复用、导航和请求调度；Spring新增最小聊天恢复契约。公开Room缓存不存私人聊天或交易数据，业务资格与确认仍由在线后端裁决。

**Tech Stack:** Android XML/Fragment/MVVM、Kotlin2.1.20、AGP8.10.1、Gradle8.13、compileSdk35/minSdk26；Glide、RecyclerView、Room、Macrobenchmark/Perfetto；redBook Sherpa-ONNX1.12.39/Paraformer small INT8；Spring Boot/Java17/JPA/Flyway/MySQL；Python/FastAPI、pytest；JUnit、Maestro、Figma。

**Spec:** [进阶功能整体规格](../specs/2026-10-03-fandazi-advanced-features-design.md)。

状态：2026-10-04已收到按计划实施的编码授权。PRE-S01–S05及13-S01–S10已有通过证据，Task13完成；手机提交`614cad8cb68298a3370aa36a1f88abdca70074d9`，本仓契约提交`bd15f0f7b5a6fc201b63e4136d93e5ae961d5edb`，详见[Task13验收报告](../../verification/2026-10-03-task13-step-acceptance.md)。Task14底层和正式聊天输入页已按用户确认的UI-14A–I接入；手机实现提交`35d555a51221629ae17b9da14d16bce48b376d67`、源码树`cf0035ac06ff5983ae680b0b10af702fbcf786bd`，精确隔离快照的应用及测试入口编译退出0。14-S02设计确认通过，ASR单测/推理/设备/UI/音频/性能仍按用户要求未运行，模型再分发许可未闭合，详见[Task14记录](../../verification/2026-10-03-task14-step-acceptance.md)。Task15.0测量设施13项已精确提交`0ab7ca3`，S01–S04有通过证据，正式真机及全指标受阻；Task15.1五步通过，四项手机提交`bb34ad5`，65项非ASR测试及6个设备阶段通过；Task15.2六步通过，手机提交`eb07d9c`，83项非ASR测试及最终APK三个取消场景通过；Task15.3后台解析实现/线程/源码验收通过，手机提交`1531816`，39非ASR及最终APK真实只读流程通过；正式真机性能仍受阻；Task15.4公共缓存/缩略图/图片局部刷新及精确树通过，手机提交`40a2e53`，37非ASR和最终同APK五UI阶段通过，S01–S04已勾、S05正式性能保持未勾，现在Task15.10组合实现及适用运行已闭合、正式性能受阻，依6.12顺序进入Task16；PRE-S06、PRE-S07剩余条件及Task14整体保持未通过，Task15.0整体验收仍受阻，Task15正式性能仍未完成；Task16适用验收及精确提交已闭合，Task17–18继续顺序实施。用户进一步授权补齐演示套餐组成，并明确要求 ASR 实施后即使人工验证待次日进行，也须继续后续任务；未运行的 ASR 验收仍保持未勾选，不据此宣称 Task14 通过。保留此前聊天误实施回滚、基线失败和原dirty。

## 1. 执行边界、顺序和完成定义

- 使用规格1.2的两仓及redBook来源；`C:/fdz-build`只是手机worktree短路径。开工复核版本及原dirty，不把所有未提交改动纳入本任务。
- 新增/修改源码、测试、复杂配置说明均采用详细中文注释；业务数据来自后端，不在Android造测试业务行。密钥、私人正文和真实用户数据不进源码/报告/提交。
- 现有三层意图、0.80/0.10及本地规则审批门槛不变。禁止重启退役外卖或旧Agent入口。
- 已确认UI保留外观，录音、对比及离线新增状态先确认Figma；聊天固定四类ViewType。共享资源只按本任务实际引用纳入。
- 本次O1–O9全部必交付；实现/可靠性与实测收益分列。不沿用旧“只有测出瓶颈才改”的方式跳过九项需求。
- 排除启动加密存储装配调整、R8、资源压缩、Baseline/Startup Profiles；只新增测量设施，不新增profile模块，不借benchmark改变压缩配置。
- 核销、真实支付/退款到账、到期提醒、实时转写、语音播报和自动语音发送继续延期。
- 不写3306、不清库/清卷/重置库存、不改旧Flyway checksum；受控照片字段回填先备份和dry-run。所有数据库结构增量使用新版本迁移。

顺序：开工门槛→Task13→Task14→Task15.0→15.1→15.2→15.3→15.4→15.5→15.6→15.7→15.8→15.9→15.10→Task16→Task17→Task18。保持Task13–18原编号；每个15.x都是可单独通过/失败的交付单元，按步骤分别闭合，15.10仅验证组合及总收益，不重复全量验收未受影响内容。用户本轮特批 Task14 的现场录音、30条音频指标及真机性能留待人工验收，主Agent完成可实施部分、记录未验收项后继续 Task15.0；后续依赖只认已构建的 ASR 实现，不能冒称 Task14 已验收闭合，最终总体验收保留这些待办。

每Task使用以下G01–G05闭合门槛，在本Task报告记录对应证据；这些是重复使用的模板，不作为只执行一次的全局勾选。各Task最后的验收/提交步骤必须核对这五项。

| 门槛 | 动作 | 验收及通过条件 |
|---|---|---|
| G01 范围 | 记录前置提交、dirty来源、写集、依赖、设计和拟提交树 | 对照git状态/差异和实际引用；每项改动有来源，未混入延期功能，范围表与实际拟提交内容一致 |
| G02 自测 | 主Agent运行本任务必要定向测试和适用最新APK流程 | 检查退出码、执行数及断言/界面结果，报告只能称“开发自测通过”，未运行项单列 |
| G03 冻结验收 | 固定源码/配置/验收依据，由同一Agent按本Task全部步骤验收并隔离构建 | 源码/拟提交树、测试报告及APK摘要能对应，实际运行满足每步条件；验收报告可新增，作为依据的规格/计划不得边验边改 |
| G04 修复复验 | 失败保留证据，退出冻结修复后重新固定版本 | 重跑受影响场景及必要回归；每个阻塞有首次失败和通过复验证据，旧报告不能覆盖新修改 |
| G05 提交回写 | 阻塞清零后按精确清单提交并记录状态 | 核对提交文件/摘要、报告和当前版本一致，无额外dirty入提交；完成条件具备才勾选任务 |

### 1.1 每步验收与结果记录

- 本文执行步骤使用稳定编号，如`15.1-S01`；每步后是必须实际执行的验收动作、通过条件和证据要求，报告用同编号关联。验收标准以确认规格为依据，不按实现反推。
- 验收顺序：执行动作→检查退出码及关键结果→登记证据→符合通过条件才勾选。冻结验收期间先在报告登记步骤状态，退出冻结后回写计划勾选，回写不得修改验收标准。未执行、证据缺失、失败、跳过和受阻各自记录；历史仅文档阶段曾全部未勾选；当前已授权实施，按各步实际证据回写。
- “先建立失败测试”的步骤以命中指定业务断言为通过条件；环境、命令或编译错误不算预期失败。后续实现与任务交付须测试通过，不能把复现成功当修复完成。
- 证据总索引登记到`docs/verification/2026-10-03-advanced-development.md`，实际step-acceptance报告路径按各Task节定义；每行含步骤号、冻结HEAD/拟提交树、文件摘要、动作/命令、退出码、实际输出摘要、状态和安全证据路径。报告在实施阶段创建，不存密钥/真实用户正文。
- 通过实现步骤不代表整个Task验收通过。每Task按G01–G05闭合；源码、配置、依赖或环境改变后重新判断证据有效性，仅复用明确未受影响的证据并说明理由。
- 无关全量不逐步重跑。每步定向验证，网络/状态/界面阶段跑组合，Task15.10测组合性能，Task18综合回归；性能目标与功能分别报告。
- UI仍用最新APK/Maestro/Figma；检查XML和单测不能代替屏幕运行。真实照片内容/授权仍逐项核查，ASR现场录音仍不可省略。

### 1.2 验收入口和使用规则

步骤引用A–H时使用下表入口，测试类或流程文件在该步明确给出。切换测试类只替换`--tests`或`-Dtest`参数；runner、基地址、夹具和环境按该Task冻结记录执行。测试执行数必须大于0，跳过不等于通过；既有lint观察单列，不宣称零警告。

| 入口 | 使用范围 | 执行与检查 |
|---|---|---|
| A Android定向测试 | 纯逻辑/仓库/状态 | 隔离android-app运行`gradlew.bat testDebugUnitTest --tests '*AgentStreamBackpressureTest*' --max-workers=1`，检查测试XML执行数/断言，不把零匹配当通过 |
| B Spring定向测试 | 图片/历史/权威字段 | 隔离backend用既有Maven路径运行`-Dtest=AgentHistoryRecoveryTest test`，检查Surefire报告及真实接口/数据库事实 |
| C 构建闭合 | 每Task冻结/提交前 | 隔离树运行`testDebugUnitTest lintDebug assembleDebug`及适用backend test；构建成功并实际使用对应APK，保留既有警告口径 |
| D UI端到端 | 当前步骤涉及的屏幕 | 安装与冻结源码对应APK，运行该步明确的Maestro YAML，逐屏核对Figma及点击后后端事实 |
| E Android设备测试 | Glide/Room/JNI/View复用 | 运行`connectedDebugAndroidTest`并限定本步类，检查设备测试结果；涉及真实库和Framework时不以假对象替代 |
| F 性能测量 | 基线及增量/组合 | 执行`:benchmark:connectedBenchmarkAndroidTest`、Perfetto和本步指标采集，同设备/数据/编译/缓存；固定三批，控制启动每批10次 |
| G 源码/契约/范围核对 | 静态步骤及提交 | 用git差异、实际引用、接口JSON、资源摘要及确认设计交叉核对；逐字段说明结论，不能只写“代码看起来正确” |
| H 图片数据审计 | Task13清单/回填 | 用Task13已列Audit/Apply脚本和对应环境做dry-run、审计及前后事实比对；只有获准的图片字段允许变化 |

A/B展示SSE/历史测试的完整参数示例，其他步骤按已明确的具体类名替换参数，不是当前已存在的产品脚本。本Task拟新增测试未创建时先建立测试，运行后才有证据。需要记录请求计数/后端事实的步骤同时使用真实受控服务或接口，不只检查测试退出码。

## 2. 开工门槛与测量准备

**当前写集：** 本仓规格、计划、AGENTS.md验收规则与`docs/verification/2026-10-03-advanced-development.md`。开工后按各Task精确记录手机仓源码、测试、资源与私有`.runtime/advanced/`；仅在对应任务顺序进入后修改产品模块或构建APK。

- [x] **PRE-S01** 用户确认整体规格与计划并明确要求开始写代码。

  **验收动作：** G：核对本会话用户原文和范围确认记录。 **通过条件：** 有明确编码指令且规格/计划范围确认；仅文档授权时保持未开始。 **证据：** 授权原文位置、确认版本和门槛状态。
- [x] **PRE-S02** 读取两仓最新AGENTS及目标子目录规范；记录HEAD、分支、git/common目录、dirty来源、文件摘要和Figma版本。

  **验收动作：** G：运行两仓git status/rev-parse，沿目标目录读取规范并逐项核对dirty来源及设计。 **通过条件：** HEAD/分支/原改动/写集/共享依赖/Figma版本均有记录；单Agent规则优先级明确。 **证据：** 开工版本、摘要、引用及改动来源表。
- [x] **PRE-S03** 从已提交源码建立隔离基线，必要原dirty依赖逐项追溯，禁止整体拷入。

  **验收动作：** C：按精确清单导出隔离树运行Android基线，核对缺文件和原工作区状态。 **通过条件：** 隔离树可构建，必要依赖已逐项纳入；开发工作区未因导出而改变。 **证据：** 导出清单、构建输出、APK摘要及前后git状态。
- [x] **PRE-S04** 归因188项/2失败及190项/0失败对应版本；AgentSessionExpiryTest两项历史失败不得删除或未经归因标非阻塞。必要前置补正单独自测、按步骤验收和精确提交。

  **验收动作：** A：运行AgentSessionExpiryTest，对比两次历史日志的源码/环境，并复验必要修复。 **通过条件：** 历史失败有明确归因和版本，当前前置阻塞消除；旧失败/命令错误记录保留。 **证据：** JUnit XML、历史到当前版本对应表、修复/复验记录。
- [x] **PRE-S05** 记录真机/模拟器、Android系统/刷新率、SDK/Java、空间、网络、服务及数据库；固定18080集成入口、13307业务库和13308Agent库，不换成8080/3306。

  **验收动作：** G：核对设备/SDK/Java和磁盘，读取集成服务健康/目录及私有配置指向的数据库标识。 **通过条件：** 服务、设备可用，API18080与13307/13308目标正确；无连接3306或泄露凭证。 **证据：** 脱敏环境清单、健康输出、设备系统/刷新率。
- [ ] **PRE-S06** 固定照片来源及托管；ASR来源hash/许可/ABI、录音验收音频和arm64真机；新交互设计确认。真机不可用时性能项受阻，模拟器只能证明适用功能。

  **验收动作：** G：核对照片清单、来源hash/许可/ABI、真机录音条件及用户确认的新增Figma状态。 **通过条件：** 对应Task资源合法可取得且设计已确认；缺真机等条件明确受阻而非通过。 **证据：** 来源/许可/资源摘要、设计确认和设备可用记录。
- [ ] **PRE-S07** 冻结性能场景、数据集、SavedState预算、编译/缓存状态及统计口径；O1–O9映射见第5节，预期目标不得写成实测。

  **验收动作：** G：逐项对照O1–O9和规格6.12，锁定夹具、测量口径/预算及冷暖缓存方式。 **通过条件：** 九项有对应任务，预算/采样/控制变量可重复；无把预期写成实测。 **证据：** 冻结场景表、数据摘要、指标/预算说明。

只读版本及基线命令示例：

```powershell
# 在对应仓运行；若Git只因账户所有权提示safe.directory，用单次-c指定精确仓路径，不改全局配置。
git -C 'D:/project/-Demo-master' status --short
git -C 'C:/fdz-build' status --short
git -C 'C:/fdz-build' rev-parse HEAD
# 在隔离快照android-app目录运行，不使用原工作树测试结果冒充源码闭合。
$env:JAVA_HOME = 'C:/Users/caid0/.jdks/ms-17.0.17'
& .\gradlew.bat testDebugUnitTest '-Dhttp.proxyHost=' '-Dhttps.proxyHost=' '-Dhttp.proxyPort=0' '-Dhttps.proxyPort=0' --max-workers=1 '-PdebugApiBaseUrl=http://10.0.2.2:18080/api/'
```

## 3. Task13：真实图片与完整展示

**修改既有文件（按实际引用）：** 手机 `backend/src/main/java/com/fandazi/feature/catalog/{DealPackageEntity,StoreBrowseService,StoreBrowseResponse}.java`、目录菜品实体及种子装配；Android `core/image/AfterSaleImageLoader.kt`、`feature/store/CatalogImages.kt`、实际图片展示调用点。若沿用已有字段就不修改公共契约。

**新增文件：** 手机 `scripts/Audit-CatalogImages.py`、`scripts/Apply-CatalogImages.py`；资源审核清单 `backend/src/main/resources/fixtures/catalog-images-v1.json`；测试 `backend/src/test/java/com/fandazi/feature/catalog/CatalogImageMappingTest.java`；本仓 `docs/verification/advanced-images/manifest-summary.json`及 `docs/verification/2026-10-03-task13-step-acceptance.md`。

**接口：** 消费现有 `/api/stores`、`/api/stores/{publicId}/deals`、`/dishes`及受控权威数据映射；产生稳定版本化 `imageUrl/imageAlt`和图片资源清单。图片内容完整性由原始图片SHA256标识，回填按实体身份精确进行。

- [x] **13-S01** 重新只读盘点实体与展示记录，建立缺图/失效/错配/未知授权四类清单，记录当前环境与分母，不硬编码38/125/342为永久规模。

  **验收动作：** H：运行Audit脚本并按权威实体ID汇总，与目录API投影交叉核对。 **通过条件：** 唯一实体和展示记录分母区分，四类问题清单完整且每项可定位。 **证据：** 审计JSON、实体/投影数量和环境版本。
- [x] **13-S02** 按用户新授权先在版本化演示审核清单为泛称套餐补齐不与标题/描述矛盾的明确组成，再按来源授权和内容匹配逐项选图；同菜可复用，套餐只拍主菜时明确说明，来源不合法或语义无法核对的条目继续阻塞。现有 `description` 被历史订单/券引用，本步不得修改它或交易数据。

  **验收动作：** G：逐项查看照片主体、版本化演示组成、原套餐标题/描述及来源许可/署名，按公开 UUID 核对实体映射。 **通过条件：** 每条使用合法真实摄影且内容匹配，组成不与已有业务描述矛盾；主菜照片说明准确，无未审条目，历史交易字段未更改。 **证据：** 逐项组成/内容/许可审核、来源URL、实体ID和资源摘要。
- [x] **13-S03** 建立资源托管与原图/缩略图派生，验证媒体类型、解码、尺寸和SHA；缓存键含版本，不接第三方随机图服务。

  **验收动作：** H：请求托管原图/小图，检查HTTP、媒体字节、解码、尺寸和SHA。 **通过条件：** 全部审核资源稳定可达可解码，派生图对应同源且版本键固定。 **证据：** 资源检测输出、尺寸/hash和URL映射。
- [x] **13-S04** 为精确映射写失败测试：同前缀不同菜不互写、ID不存在拒绝、旧值冲突停止、重复应用无变化、事务失败不留下半回填；断言交易字段不受影响。

  **验收动作：** B：运行CatalogImageMappingTest建立指定失败，再修复后复跑。 **通过条件：** 测试能识别错ID/冲突/半回填/越界更新，失败来自业务断言；修复后通过。 **证据：** 首次失败与后续Surefire报告、允许字段断言。
- [x] **13-S05** 实现dry-run、备份、审核清单应用与逆向图片恢复；一次只更新允许字段并返回实际更新数量。

  **验收动作：** H：在隔离库依次dry-run→应用→重复应用→逆向恢复，比较图片及交易字段。 **通过条件：** dry-run零写入、数量与差异一致、重复零变化、恢复前值，交易字段不变。 **证据：** 备份摘要、前后差异、实际行数及恢复结果。
- [x] **13-S06** 在13307隔离环境执行审核回填，复查全部唯一映射与所有页面投影；若新列必要，仅追加新Flyway版本。

  **验收动作：** H：对13307回填后重跑全部图片审计，核对迁移版本和checksum。 **通过条件：** 唯一映射及API投影一致，新迁移可执行、旧迁移未变，合格图片率100%。 **证据：** 回填/审计输出、迁移检查和字段差异。
- [x] **13-S07** 开发安装本Task新APK，运行 `maestro/advanced-13-images.yaml`：首页/筛选、门店套餐与菜品、套餐详情、AI卡片、订单/券/售后、图片失败重试；每个页面家族留真实截图。

  **验收动作：** D：运行maestro/advanced-13-images.yaml，逐页检查图像和失败点击。 **通过条件：** 所有列出页面家族用对应真实餐图，失败可重试且不替换无关图片。 **证据：** 最新APK摘要、Maestro结果和逐页截图索引。
- [x] **13-S08** 对照现有Figma图片槽位；固定区域及裁切与现有结构一致，资源变化不引入假业务信息。

  **验收动作：** G+D：把同版本实际截图逐屏与已确认Figma图片槽位对照。 **通过条件：** 槽位、裁切、加载/失败结构正确，无重叠/不可点或业务内容伪造。 **证据：** 逐屏对照表、差异和判定。
- [x] **13-S09** 开发回归通过后冻结源/数据更新范围，由同一主Agent导出精确树、构建、逐项审核清单并亲跑图片HTTP与Maestro。

  **验收动作：** C+H+D：冻结后从拟提交树构建，核对资源和复用/补跑图片HTTP与Maestro证据。 **通过条件：** G01–G04及13-S01至13-S08通过，隔离产物与图片回填版本一致，无阻塞；提交回写由13-S10完成。 **证据：** task13-step-acceptance报告、隔离构建及对应产物证据。
- [x] **13-S10** 按步骤验收通过后精确提交相应两仓文件、来源说明和安全指标；私有日志及敏感数据留忽略目录，回写报告与提交号。

  **验收动作：** G：提交前查精确清单和敏感字段，提交后核对git show及报告。 **通过条件：** 只提交本Task增量，来源说明齐全，提交号/报告一致且无隐私密钥。 **证据：** 两仓提交清单/提交号、报告链接和遗留。

验证命令与预期：

```powershell
# 从手机仓运行；以下脚本由本Task新增，不是当前已存在的入口。
python scripts/Audit-CatalogImages.py --backend http://127.0.0.1:18080 --manifest backend/src/main/resources/fixtures/catalog-images-v1.json --output .runtime/advanced/images-audit.json
# 数据库连接只由私有环境提供；默认dry-run不写库。
python scripts/Apply-CatalogImages.py --manifest backend/src/main/resources/fixtures/catalog-images-v1.json --dry-run --output .runtime/advanced/images-diff.json
# 切换到隔离快照backend，用项目现有脚本采用的Maven路径运行；当前项目没有Maven包装器。
& 'D:/software/IntelliJ IDEA 2025.2.4/plugins/maven/lib/maven3/bin/mvn.cmd' '-Dtest=CatalogImageMappingTest' test
```

验收退出条件：覆盖清单内正常联网合格率100%，每项来源/内容可审计；图片回填幂等，许可列之外业务事实未变；所有适用页面实际展示与错误恢复通过。

## 4. Task14：迁移redBook离线ASR

**迁移文件：** redBook `app/libs/sherpa-onnx-1.12.39.aar`和完整模型/token路径复制到手机 `android-app/app/libs/`及 `app/src/main/assets/`对应路径；识别类迁移至 `app/src/main/java/com/fandazi/app/core/speech/SherpaOnnxSpeechRecognizer.kt`。

**新增适配文件：** `core/speech/LocalAudioRecorder.kt`处理AAC缓存录音；`feature/agent/AgentVoiceInputViewModel.kt`处理权限外状态、录音/识别/取消与草稿合并；`core/speech/AsrInputPolicy.kt`处理本地文件限制及迟到结果版本校验。职责不并入已较大的 `AgentViewModel`。

**修改文件：** `app/build.gradle.kts`、正式 `AgentChatFragment.kt`、`fragment_agent_chat.xml`、ASR专用中文文案/图标、必要Application装配及Manifest权限说明。保留旧 `AgentSheetFragment`基线，不让其成为默认入口。

**测试/设计：** `core/speech/AsrInputPolicyTest.kt`、`feature/agent/AgentVoiceInputViewModelTest.kt`、`app/src/androidTest/java/com/fandazi/app/core/speech/SherpaOfflineRecognitionTest.kt`；`maestro/advanced-14-asr.yaml`；Figma录音/识别/合并/错误/权限状态；本仓 `docs/verification/2026-10-03-task14-step-acceptance.md`。

**接口：** `LocalAudioRecorder.start()`启动本应用缓存录音，`stop()`返回 `RecordedAudio`句柄，`cancel()`清理；`SherpaOnnxSpeechRecognizer.transcribe(audio)`消费该句柄、返回识别结果且不访问网络；识别成功只修改当前草稿，发送仍使用现有 `sendText`。

迁移的公开接口以如下约定拆分，状态机只使用接口，不依赖系统识别或远程上传。`RecordedAudio`为录音器创建的本应用缓存文件句柄；`VoiceInputState`保存阶段、错误与本轮编号，音频文件不放入SavedStateHandle。

```kotlin
// 仅由录音器构造的本应用缓存音频，取消和识别结束后清理。
data class RecordedAudio(val file: java.io.File)
// 开始、正常结束与取消分别具有明确生命周期；拒权不在此层申请系统弹窗。
interface LocalAudioCapture {
    suspend fun start()
    suspend fun stop(): RecordedAudio
    suspend fun cancel()
}
// 本地识别只消费录音句柄，调用方取消后以本轮编号丢弃迟到结果。
interface OfflineTranscriber {
    suspend fun transcribe(audio: RecordedAudio): Result<String>
    suspend fun close()
}
```

- [ ] **14-S01** 冻结规格5.1的四项来源摘要，补录录音源文件摘要与AAR许可/ABI；发现来源变化先更新迁移清单，不沿用旧摘要。

  **验收动作：** G：用Get-FileHash和AAR ZIP清单核对四项资源及录音源码。 **通过条件：** 摘要与冻结来源一致，许可/ABI和minSdk兼容有据；变化已重新冻结。 **证据：** source→target摘要、许可/ABI清单。
- [x] **14-S02** 在Figma补录音入口、录音结束/取消、识别中取消、草稿追加/替换、失败及权限状态，获用户确认后再写XML。

  **验收动作：** G：读取Figma录音/取消/识别/合并/权限状态及用户确认记录。 **通过条件：** 规定状态全部确认，进入XML前有对应Frame，未恢复排除入口。 **证据：** Frame/版本/确认记录及状态映射。
- [ ] **14-S03** 非UI先建立失败测试：外部/HTTP路径拒绝、取消和账号变化后迟到结果丢弃、旧草稿不丢失、不自动发送、30秒上限及连续操作不并行初始化。

  **验收动作：** A：运行AsrInputPolicyTest和AgentVoiceInputViewModelTest的路径/取消/草稿/上限场景。 **通过条件：** 测试建立时命中指定业务失败，修复后迟到不覆盖、草稿保留、无自动发送。 **证据：** 前后JUnit报告、草稿/请求/本轮版本断言。
- [ ] **14-S04** 复制固定AAR与模型/token，核对字节摘要；声明本地AAR与不压缩资源配置，不引入redBook无关DI或消息依赖。补充真实设备测试所需的AndroidX runner/JUnit依赖，版本与既有AGP、compileSdk35、Kotlin2.1.20兼容并锁定。

  **验收动作：** G+C：对比迁移资产摘要并检查AAR、noCompress、runner及实际打包ABI。 **通过条件：** 源/目标一致，构建设备测试可用，无无关DI/Compose/消息依赖。 **证据：** 资源/依赖差异、构建与APK资源清单。
- [ ] **14-S05** 迁移MediaExtractor/MediaCodec、PCM与重采样及原识别配置，全部职责和关键转换补中文注释；去掉远程下载/上传并规范取消与资源释放。

  **验收动作：** A+E：运行SherpaOfflineRecognitionTest，并对照原解码输入输出和取消释放。 **通过条件：** 真实本地模型接收单声道16kPCM、配置沿用，结束/异常无遗留资源或网络兜底。 **证据：** 真实推理结果、采样格式/释放计数及源码核对。
- [ ] **14-S06** 适配redBook AAC录音器：本应用缓存、44100Hz/AAC/MPEG4，沿来源配置；停止异常清理，最长30秒、离页/后台取消，无隐式继续录音。

  **验收动作：** E+D：现场录音到30秒并测试停止异常、取消、后台/离页。 **通过条件：** AAC格式/44100Hz来源配置正确，最长30秒，结束后资源和临时文件清理。 **证据：** 实际时长/格式、设备状态和清理证据。
- [ ] **14-S07** 正式聊天页接入权限与本地状态，草稿合并交互显式，识别完成只回填；保留游客、确认、取消和账号隔离边界。

  **验收动作：** D：运行maestro/advanced-14-asr.yaml的权限、草稿、游客和账号场景。 **通过条件：** 识别只回填可编辑文本，追加/替换由用户决定，未发请求/交易，原草稿可保留。 **证据：** 截图、Maestro报告及脱敏请求计数。
- [ ] **14-S08** 对固定至少30条中文音频进行真实模型测量，记录来源、转写、CER与关键槽位、热/冷识别和资源指标；报告值不从源码配置推算。

  **验收动作：** E+F：对冻结至少30条授权音频真实推理，按固定归一化计算CER/槽位/RTF。 **通过条件：** 样本/转写/hash完整，达到开工冻结目标；不达标如实失败，模拟器不代真机指标。 **证据：** 逐样本安全指标、三批汇总、机型/内存/包体。
- [ ] **14-S09** 开发构建、单测、设备推理和Maestro亲跑；卸载旧APK和薄荷音乐后安装本次APK。设备断网仍真实识别，现场录音不能被测试音频直灌替代。

  **验收动作：** C+E+D：安装本版本APK，断网现场录音，验证本地识别和手动发送失败。 **通过条件：** 正式录音链路完成识别/编辑，断网不上传音频，设备流程与单测实际通过。 **证据：** APK摘要、网络状态、现场流程与设备结果。
- [ ] **14-S10** 主Agent从隔离树重新构建并核对资源hash，亲跑正式录音和离线识别、全部负面场景以及Figma逐屏；模拟器流程与arm64性能分别给结论。

  **验收动作：** C+E+D：冻结版本隔离构建并核对模型hash，检查本Task全部负面及Figma证据。 **通过条件：** G01–G04齐全，录音/推理/账号符合；模拟器功能与arm64性能分列。 **证据：** task14-step-acceptance报告、隔离APK/hash及场景索引。
- [ ] **14-S11** 按步骤验收通过后精确提交、写来源和许可说明、记录实测与遗留；仅模拟器可用时真机指标受阻，不能声称整个ASR任务通过。

  **验收动作：** G：核对全部步骤/来源许可/指标与精确提交清单，再提交回写。 **通过条件：** 任务必需项通过、阻塞清零；真机未测不得勾整体ASR完成，提交范围准确。 **证据：** 提交号、报告、来源说明和未测/遗留状态。

测试与构建命令：

```powershell
# 在手机隔离快照android-app中运行；通配测试只限定新增模块。
& .\gradlew.bat testDebugUnitTest '--tests' '*AsrInputPolicyTest' '--tests' '*AgentVoiceInputViewModelTest' --max-workers=1
& .\gradlew.bat connectedDebugAndroidTest '-Pandroid.testInstrumentationRunnerArguments.class=com.fandazi.app.core.speech.SherpaOfflineRecognitionTest' --max-workers=1
& .\gradlew.bat testDebugUnitTest lintDebug assembleDebug '-PdebugApiBaseUrl=http://10.0.2.2:18080/api/' --max-workers=1
```

退出条件：来源闭合且实际断网识别通过，正式录音→回填→编辑→手动发送链路和负面场景通过；规格5.4指标门槛经开工冻结并实测满足，未测项明确列出。

## 5. Task15：九项Android优化的分任务实施

### 5.1 需求映射和依赖

以下手机Android源码路径均相对`android-app/app/src/main/java/com/fandazi/app/`，资源相对`android-app/app/src/main/res/`。本仓证据目录统一为`docs/verification/advanced-performance/`；每个子任务一个`task15-N-step-acceptance.md`，尚未创建。拟新增文件在各节明确列出，不表示当前已存在。

| 子任务 | 规格 | 直接依赖 | 可按步骤验收的交付 |
|---|---|---|---|
| 15.0 | 6.2、6.12 | Task13/14 | 可重建测量设施、固定基线和数据 |
| 15.1 | O3 / 6.3 | 15.0 | SSE饱和、重放、取消和游标可靠 |
| 15.2 | O5 / 6.4 | 15.1 | 普通HTTP取消及受限重试 |
| 15.3 | O6 / 6.5 | 15.2 | 后台解析和原校验一致 |
| 15.4 | O2 / 6.6 | Task13、15.0–15.3 | 公共图片缓存与显式刷新 |
| 15.5 | O7 / 6.7 | 15.1–15.3 | 最小Spring历史契约、薄状态及去重 |
| 15.6 | O1 / 6.8 | 15.4/15.5、Task14 | 四类聊天、复用、锚点和动作正确 |
| 15.7 | O4 / 6.9 | 15.2–15.4/15.6 | 六类业务长列表复用和稳定身份 |
| 15.8 | O8 / 6.10 | 15.5–15.7 | 顶层Tab栈恢复与账号清理 |
| 15.9 | O9 / 6.11 | 15.2/15.3/15.7/15.8 | 详情分阶段首屏及重复查询调度 |
| 15.10 | 6.12 | 15.0–15.9 | 九项组合功能、总性能和源码闭合 |

任务虽存在技术并行机会，当前按上表顺序推进，避免共享AgentViewModel、Fragment、构建配置和设备写集冲突。订单实时资格、401处理、主动重试、公开ID及确认语义每步保留。

### 5.2 Task15.0：测量设施与固定基线

**修改：** `android-app/settings.gradle.kts`、根/应用`build.gradle.kts`的必要测量依赖、benchmark构建类型及profileable配置；不改release的压缩策略。

**拟新增：** `android-app/benchmark/build.gradle.kts`、`benchmark/src/main/AndroidManifest.xml`、`benchmark/src/main/java/com/fandazi/app/benchmark/FandaziJourneyBenchmark.kt`；`scripts/Prepare-AdvancedPerformanceFixtures.py`及`maestro/advanced-15-baseline.yaml`（手机仓）；本仓`advanced-performance/baseline/`。

**接口产出：** 每个场景固定源码/APK SHA、设备、数据/事件回放身份、编译/缓存方式、操作步骤、指标JSON和trace索引。后续任务使用同样口径；环境差异单列。

- [x] **15.0-S01** 建立release派生、非debuggable、可分析且使用18080的benchmark变体；AGP沿用8.10.1，锁定兼容Macrobenchmark版本。明确构建类型名称及对应Gradle任务，实际运行验证。

  **验收动作：** C+F+G：构建benchmark变体并运行测量入口，核对Manifest/依赖/API与release配置差异。 **通过条件：** 非debuggable可分析、API18080、版本兼容；未启R8/shrink或创建Profiles。 **证据：** Gradle输出、APK/Manifest摘要和配置差异。
- [x] **15.0-S02** 后端准备30/100/500条目录及50/200条消息夹具，记录公开ID和版本；只有隔离服务生成数据，不能向Android加假行。

  **验收动作：** G：从隔离后端API/权威夹具检查30/100/500目录及50/200消息的ID/数量。 **通过条件：** 数据规模和内容可重建、无真实用户数据，Android未加本地业务假行。 **证据：** 夹具来源/摘要、API计数和ID校验。
- [x] **15.0-S03** 固定SSE1000事件突发与慢消费输入、详情列表延迟/失败、筛选替换、20轮Tab往返；性能回放与真实业务回归分别标识。

  **验收动作：** A+D：回放1000事件，注入列表延迟/失败并运行筛选和20轮Tab基线。 **通过条件：** 输入/操作时序可重复，慢消费真实饱和；回放与真实业务结果分开。 **证据：** 回放摘要、时序/计数、基线流程和trace。
- [x] **15.0-S04** 冻结Agent SavedState模块字节预算和整Activity Bundle测试口径；记录原完整历史方案的大小，不把平台限制随意写成项目预算。

  **验收动作：** E+G：序列化原Agent及整Activity状态，记录测试内容、预算依据和大小。 **通过条件：** 记录真实字节，预算明确且包含草稿/锚点约束，无伪造平台限额。 **证据：** 状态测量输出、预算与固定样本摘要。
- [ ] **15.0-S05** 三批实测初始版本；每批10次启动作为控制，滚动/聊天/图片/详情固定操作与缓存状态，记录6.12全部适用指标。

  **验收动作：** F：在固定设备/状态连续跑三批，各10次控制启动及固定其他场景。 **通过条件：** 采样完整、环境一致、指标来源真实；缺项/波动标明且未预填收益。 **证据：** benchmark JSON、trace及三批指标摘要。
- [ ] **15.0-S06** 按步骤验收亲跑测量入口、夹具和隔离构建；检查安全指标可读、场景可复现并按第1节精确提交。没有真机时明确受阻，不生成虚假基线。

  **验收动作：** C+F+G：冻结测量设施，在隔离树重建并抽跑场景，核对G01–G05。 **通过条件：** 入口/数据可重建，报告与基线产物对应；真机受阻如实保留不勾测量通过。 **证据：** task15-0-step-acceptance、基线APK/场景和提交号。

后续各任务开工在已闭合版本测局部参考；初始基线不可覆盖。benchmark只测量，不生成Baseline/Startup Profiles。

2026-10-04实际记录：15.0-S01–S04通过，测量设施13项精确提交`0ab7ca31ef287f3f813b2452d494ca0bac869238`，树`a1c1e50ce69e28b360ea986bbf1ddf2079517f36`。最终同APK模拟器三批各10次启动、聊天和固定夹具亲跑；隔离构建167任务全部执行通过。15.0-S05正式真机及全指标受阻，S06只闭合设施/提交而不冒称整体验收通过，二者保持未勾。按规格6.12继续15.1及九项实现。详见[逐步报告](../../verification/advanced-performance/task15-0-step-acceptance.md)及[状态预算](../../verification/advanced-performance/baseline/saved-state-budget.json)；不修改上述通过条件。

### 5.3 Task15.1：O3 SSE可靠交付

**修改：** `feature/agent/AgentRepository.kt`的streamEvents；AgentViewModel只修改必要已应用游标/订阅边界，不提前进行15.5/15.6。

**测试：** 扩充既有`HttpAgentRepositoryTest.kt`、`AgentSessionExpiryTest.kt`；拟新增`AgentStreamBackpressureTest.kt`，使用真实OkHttp/受控SSE而非只测假Flow。MockWebServer依赖只在不存在时最小补入；拟新增`maestro/advanced-15-sse-delivery.yaml`供本Task设备验收，15.10再组合调用。

**接口：** 保持`streamEvents(sessionId, afterEventId): Flow<AgentEvent>`；事件顺序可靠，取消向外传播。连接内游标仅在交付成功后推进，新连接起点取已应用游标。

- [x] **15.1-S01** 先建饱和失败测试：至少1000个事件、缓冲小于事件数、消费者故意停顿，当前忽略trySend结果应暴露数量/终态缺失或游标问题。

  **验收动作：** A：运行AgentStreamBackpressureTest，受控SSE1000事件并暂停消费者至缓冲满。 **通过条件：** 原版在数量/终态/游标指定断言失败；环境错误不算，未复现则继续定位。 **证据：** 首次JUnit失败、生成/消费计数和队列饱和证据。
- [x] **15.1-S02** 使用有界、可等待发送，处理取消和关闭结果；不采用DROP_OLDEST/conflate或无界队列消除失败表象。

  **验收动作：** A：修复后复跑饱和与发送取消场景，并核对队列容量/发送方式。 **通过条件：** 1000事件全交付且有序、终态到达，有界背压，无丢弃策略或无界缓冲。 **证据：** JUnit输出、事件序列/终态及缓冲策略差异。
- [x] **15.1-S03** 保留awaitClose活动Call取消、401/403停连、三次失败预算和脱敏解析；协议eventId/sequence不替代数据库SSE id。

  **验收动作：** A：运行HttpAgentRepositoryTest/AgentSessionExpiryTest及连续失败、游标测试。 **通过条件：** Call关闭；401/403停连、三次预算有效，SSE数据库id未被协议sequence替代。 **证据：** 连接/重试计数、请求游标及JWT断言。
- [x] **15.1-S04** 在队列满时取消、断流重连、HTTP/SSE重复和账号退出后亲验：事件总数/顺序正确，未交付事件不会被重连跳过，旧连接资源释放。

  **验收动作：** A+D：在队列满时关闭、断流续接、双通道重放及账号退出。 **通过条件：** 未交付事件续接可取、应用结果不重复/跳过，旧连接和旧账号回调释放。 **证据：** SSE请求Last-Event-ID、最终序列/连接数、APK场景。
- [x] **15.1-S05** 最新APK验证进度、错误和确认终态；记录第一轮失败和修复后结果，执行第1节按步骤闭合。

  **验收动作：** C+D+G：运行maestro/advanced-15-sse-delivery.yaml进度/错误/确认段，核对G01–G05。 **通过条件：** 最新APK终态/确认语义正确，本Task步骤通过且隔离源码可构建。 **证据：** task15-1-step-acceptance、APK/运行及提交证据。

退出条件：受控饱和不丢关键或文字事件，正确恢复且无额外永久重连；这项可靠性通过不依赖20%速度提升。

2026-10-04实际记录：15.1-S01–S05通过，手机精确提交`bb34ad5a6733c3c7dc3648ab7da1c7083f70c426`、树`9bb4bc9b8faab52a10c5e400ae8fa46c47274b94`。1000事件/16槽/慢消费从17条修复为完整1000条且终态到达；65项最终非ASR测试及真实进度/完成/错误/重试/确认取消/注销6阶段通过，同APK精确树隔离构建通过。首次失败、修复、旧ASR桩误执行及未运行ASR边界详见[逐步报告](../../verification/advanced-performance/task15-1-step-acceptance.md)。继续15.2，不修改上述验收标准。

### 5.4 Task15.2：O5普通HTTP取消

**修改：** `core/network/ApiClient.kt`、`feature/agent/AgentRepository.kt`普通executeJson路径。

**拟新增：** `core/network/CoroutineCallExecutor.kt`集中管理Call/响应体/取消；`app/src/test/java/com/fandazi/app/core/network/CoroutineCallExecutorTest.kt`及`ApiClientCancellationTest.kt`。适用既有JWT/仓库测试保留；拟新增`maestro/advanced-15-request-cancellation.yaml`供本Task设备验收。

**接口：** 内部`CoroutineCallExecutor.execute(request: Request): ApiResult<String>`是suspend操作；由同一OkHttpClient发起Call，任务取消挂接Call.cancel。ApiClient公开get/post等签名和错误映射保留，Agent仍用注入dispatcher解析。

- [x] **15.2-S01** 建立失败测试：延迟响应及延迟响应体时取消、启动前已取消、GET第一次失败后取消、旧筛选迟到；断言服务端/客户端实际调用与取消计数。

  **验收动作：** A：运行CoroutineCallExecutorTest/ApiClientCancellationTest的延迟响应、读体及重试取消。 **通过条件：** 当前版本在取消/迟到指定断言失败，受控真实Call计数证明问题。 **证据：** 首次失败、服务端请求和Call状态。
- [x] **15.2-S02** 将阻塞调用封装为可取消等待并确定响应体关闭责任；CancellationException继续传播，不能转为Failure并继续重试。

  **验收动作：** A：复跑取消各阶段和响应体关闭断言，核对异常传播。 **通过条件：** Call.cancel及时触发、响应体关闭，取消仍为CancellationException且不重试。 **证据：** JUnit、取消/关闭计数及异常结果。
- [x] **15.2-S03** GET最多一次网络重试，重试前检查取消；POST/PATCH等写请求仍不自动重试。保留JWT失效回调、请求时凭证身份核对和403区别，覆盖旧401响应迟到不能注销新登录。

  **验收动作：** A：运行ApiClientCancellationTest及AgentSessionExpiryTest，注入GET失败/旧401/写请求失败。 **通过条件：** GET最多2次且取消后不重试；写请求1次，旧401不注销新登录、403不误失效。 **证据：** 请求次数、凭证身份/状态和JWT回归。
- [x] **15.2-S04** ApiClient与Agent普通路径复用执行器，不改变15.1 SSE连接管理或混用其重连逻辑。

  **验收动作：** A+G：运行ApiClient和HttpAgentRepositoryTest普通路径及15.1受影响取消回归。 **通过条件：** 两个普通调用入口使用执行器，SSE取消/重连仍正确，无网络生命周期冲突。 **证据：** 调用引用、定向JUnit及连接生命周期证据。
- [x] **15.2-S05** 快速筛选、详情退出和聊天离页亲验旧请求释放及迟到不更新；取消后提交结果未知仍走原查询/幂等边界，不提示“已回滚交易”。

  **验收动作：** D：快速切筛选并离开详情/聊天，用受控延迟服务核对迟到状态及业务事实。 **通过条件：** 旧请求释放、不覆盖新页面/账号；取消写等待不显示已回滚或重复提交。 **证据：** 请求创建/取消/完成数、屏幕及后端业务状态。
- [x] **15.2-S06** 适用非UI测试、最新APK回归及第1节按步骤闭合。

  **验收动作：** C+D+G：冻结版本运行定向测试及maestro/advanced-15-request-cancellation.yaml，核对G01–G05。 **通过条件：** 非UI/UI及隔离构建符合，本Task无未复验阻塞或额外写请求。 **证据：** task15-2-step-acceptance、APK/测试/提交证据。

2026-10-04实际记录：15.2-S01–S06通过，手机精确提交`eb07d9ccba0c3bf6d7d24d37ed7716f4f74b034d`，树`4409b7cebe17a3d82d081becf27d5f03d1e0930f`。83项非ASR测试及最终APK筛选/详情/聊天取消通过；验收统计空数组误计已建立指定失败、修复并复跑聊天，交易事实前后0订单/0券。保留全部首次失败和原dirty；详见[逐步报告](../../verification/advanced-performance/task15-2-step-acceptance.md)。立即继续15.3，不修改上述标准。

### 5.5 Task15.3：O6后台JSON解析

**修改：** `feature/store/CatalogRepository.kt`、`feature/voucher/VoucherRepository.kt`及它们实际调用的套餐/订单解析器；仓库构造增加默认后台dispatcher及可注入测试dispatcher，Application只做必要参数装配，不改启动存储。

**测试：** 扩充既有`CatalogRepositoryTest.kt`、`VoucherRepositoryTest.kt`；拟新增`RepositoryParsingDispatcherTest.kt`。

**接口：** 现有suspend仓库公开方法仍返回原ApiResult/DTO；解析器增加消费已解析JsonObject的内部入口，字符串入口保留给其他调用。禁止取消字段/UUID/归属校验。

- [x] **15.3-S01** 使用30/100/500条载荷证明解析执行线程和原结果，当前版本应暴露主线程解析；测试缺字段、非法UUID、跨店套餐及金额错误。

  **验收动作：** A：运行RepositoryParsingDispatcherTest/CatalogRepositoryTest/VoucherRepositoryTest的30/100/500载荷。 **通过条件：** 原解析线程问题有断言证据，非法字段/UUID/金额/归属按原错误规则拒绝。 **证据：** 线程断言、首次失败及载荷摘要。
- [x] **15.3-S02** Repository后台解析、验证并构造不可变DTO；数组及嵌套套餐直接复用JSON节点，去掉toString→parse循环。

  **验收动作：** A+G：复跑一致性与后台线程断言，检查JsonObject内部入口及嵌套解析调用。 **通过条件：** 主线程不批量解析，DTO/顺序/业务校验相同，去除重复字符串序列化再解析。 **证据：** JUnit、调用引用/分配对比和DTO字段检查。
- [x] **15.3-S03** 长数组中检查取消，保留原失败类别；不要把Agent原本后台解析路径重复迁移。

  **验收动作：** A：长数组解析中取消并验证错误映射/Agent后台路径。 **通过条件：** 取消终止有效工作、不会当空成功；原非法数据错误类别及Agent后台解析保持。 **证据：** 取消/异常断言、解析线程及结果报告。
- [ ] **15.3-S04** 对照相同载荷的解析时延和分配、Perfetto主线程trace及界面结果；执行第1节按步骤闭合。

  **验收动作：** F+D+C：同载荷采Perfetto/时延/分配并跑maestro/advanced-15-baseline.yaml目录/订单读取段，核对G01–G05。 **通过条件：** 主线程trace无批量解析，界面事实一致、隔离可构建；收益按实测单列。 **证据：** task15-3-step-acceptance、trace/指标、APK及提交。

2026-10-04实际记录：15.3-S01–S03及S04实现/线程/界面/源码部分通过，手机提交`1531816aba3937088edc689b88debde0329b480f`，树`b2aad8249b8ef8b6cc24795d9c7fde8a9fccf484`。最终隔离87任务、39非ASR、设备解析及真实目录20轮/订单/券只读均通过；21个解析区间主线程为0。S04正式arm64/三批全指标及性能目标仍受阻，保持未勾；已通过实现/线程/界面/源码部分不能替代正式性能条件；按规格6.12继续15.4。详见[报告](../../verification/advanced-performance/task15-3-step-acceptance.md)。

### 5.6 Task15.4：O2公共图片缓存

**修改：** `core/image/AfterSaleImageLoader.kt`、`feature/store/CatalogImages.kt`及实际餐图调用；Task13的资源版本字段只作必要兼容。旧通用ImageLoader默认缓存已正常的调用不重复改。

**拟新增：** `core/image/CatalogImageRequestPolicy.kt`区分普通/显式重试和稳定版本键；`CatalogImageRequestPolicyTest.kt`；`app/src/androidTest/java/com/fandazi/app/core/image/CatalogImageCacheTest.kt`；`maestro/advanced-15-images-cache.yaml`。

**接口：** 图片输入是原URL、alt、可空稳定版本及明确request mode；默认正常缓存，显式retry仅作用于该资源；元数据refresh回调仍由页面发起只读请求。

- [x] **15.4-S01** 固定Task13同一资源冷/暖和新旧版本，真实Glide/受控HTTP验证请求计数，不能只断言策略枚举。

  **验收动作：** E：运行CatalogImageCacheTest，真实Glide加载同一Task13资源并统计受控HTTP请求。 **通过条件：** 冷加载成功、暖返回可命中缓存，测试可辨别关闭缓存行为，不只检查策略枚举。 **证据：** 设备测试输出、请求数/字节及图片版本摘要。
- [x] **15.4-S02** 普通公开餐图启用内存/磁盘缓存；稳定URL用资源版本签名，不绑定时间戳。显式失败重试绕过对应旧缓存并保留加载/失败状态。

  **验收动作：** A+E：运行CatalogImageRequestPolicyTest/CatalogImageCacheTest覆盖普通、重试和同URL版本替换。 **通过条件：** 普通两级缓存有效；显式重试访问正确资源，新版本显示新内容且非每次随机缓存键。 **证据：** 策略/真实加载结果、请求序列和版本前后截图。
- [x] **15.4-S03** 保留ImageView实际尺寸及缩略图，测到过大解码才加override；检查受保护图片是否共用加载器，按归属隔离而非全局启缓存。

  **验收动作：** E+G：核对小图/实际解码尺寸及受保护图片调用，账号切换测试缓存归属。 **通过条件：** 按视图/用途解码，override有测量依据；无跨账户私人资源泄漏。 **证据：** 解码尺寸/内存、调用范围和账号测试证据。
- [x] **15.4-S04** 缺图点击局部元数据刷新，版本变化显示新图，跨Holder复用清理旧请求和监听。

  **验收动作：** D+E：点击缺图/失败状态，反复复用不同餐图条目并切换资源版本。 **通过条件：** 只刷新对应元数据/图片，旧图/监听清除，其他文本及交易状态不变。 **证据：** Maestro截图、资源/元数据请求计数与复用结果。
- [ ] **15.4-S05** 真机测冷暖请求数/字节/解码与返回体验；最新APK覆盖失败/恢复/账号场景，执行第1节按步骤闭合。

  **验收动作：** F+D+C：跑maestro/advanced-15-images-cache.yaml、冷暖测量及隔离构建，核对G01–G05。 **通过条件：** 规定版本/重试/归属场景通过，指标与同条件基线可比，无阻塞。 **证据：** task15-4-step-acceptance、缓存指标、APK及提交。

2026-10-05实际记录：15.4-S01–S04通过，25项手机精确提交`40a2e53faab73fa4b7893db40f5e2b0a03daaf79`、树`3924227c0c087af262ab661f601669622fc9f610`；最终精确隔离87任务全部执行、9套37非ASR测试、真实Glide及同APK五页面阶段通过。原5暂存/ApiClient日志保持。正式arm64/三批性能未测，S05及Task整体不勾；依据规格6.12继续15.5。详见[报告](../../verification/advanced-performance/task15-4-step-acceptance.md)及[安全摘要](../../verification/advanced-performance/task15-4-implementation-summary.json)，不修改上述通过条件。

### 5.7 Task15.5：O7长会话状态与最小恢复契约

**修改Android：** `feature/agent/AgentModels.kt`、`AgentViewModel.kt`、`AgentRepository.kt`；现有SavedState读写及HTTP/SSE合并入口。

**拟新增Android：** `feature/agent/AgentStateCheckpoint.kt`（薄恢复索引）、`AgentEventIdentityIndex.kt`（内存去重）、`AgentHistoryRecovery.kt`（分批恢复及游标交接）；测试`AgentStateCheckpointTest.kt`、`AgentHistoryRecoveryTest.kt`、`AgentEventIdentityIndexTest.kt`和`maestro/advanced-15-chat-recovery.yaml`。

**修改Spring：** `backend/src/main/java/com/fandazi/feature/agent/AgentGatewayController.java`、`AgentGatewayService.java`、`AgentMessageEntity.java`、`AgentMessageRepository.java`、`AgentEventRepository.java`和必要Session服务；拟新增同包`AgentHistoryService.java`、`AgentHistoryResponse.java`及`backend/src/test/java/com/fandazi/feature/agent/AgentHistoryRecoveryTest.java`。需要列/索引/内容长度变更时追加实际最大版本后的Flyway迁移。

**接口：** 按规格6.7提供V1历史GET；默认50、limit1–100，限制每页消息与事件合计条数。返回消息公开ID/展示关联、已脱敏事件、快照throughEventId、nextCursor及当前run只读状态。Android`AgentRepository.loadHistory(sessionId, cursor, limit)`返回`ApiResult<AgentHistoryPage>`；发送增加可选clientMessageKey，旧调用兼容。该键仅展示，不是交易幂等键。

- [x] **15.5-S01** 验证现有消息表是否真实写入；当前扫描未找到调用，先为合法输入/助手终态持久化、重复终态和空历史写失败测试，不假设旧历史完整。

  **验收动作：** G+B：查消息写入引用和隔离表事实，运行AgentHistoryRecoveryTest的持久化/重复/空表场景。 **通过条件：** 当前缺口有指定失败；旧表空数据如实记录，未假设已完整保存历史。 **证据：** 引用/脱敏行数、首次Surefire报告。
- [x] **15.5-S02** Spring持久记录合法用户输入及终态助手结果，关联run/trace和展示身份；必要字段可空兼容旧记录，内容不得截断为适配列长度。保证消息记录异常不误报已执行交易失败或引发重复执行，恢复可用性错误单独报告。

  **验收动作：** B：请求合法输入和终态/重复终态，注入消息记录失败后查询业务与恢复事实。 **通过条件：** 用户/助手正文不截断且run/trace/展示关联正确；重复不增消息，记录故障不重执业务。 **证据：** 持久化次数、正文长度/摘要、业务事实和异常结果。
- [x] **15.5-S03** 实现受账户/会话所有权限制的只读历史GET和稳定分页快照；游标不能跨账户/会话使用，非法limit/游标显式拒绝。消息和事件分别冻结读取上界并绑定同一快照游标；每页总条数受limit限制，后续新事件/消息不混入旧分页。

  **验收动作：** B+G：访问历史GET并遍历分页，注入其他账号/会话/非法limit/游标及快照后新内容。 **通过条件：** 每页合计不超过limit，稳定恢复旧快照全部内容；越权/非法输入拒绝，新内容不混页。 **证据：** 请求/响应脱敏字段、分页ID序列和权限断言。
- [x] **15.5-S04** 复用公开payload脱敏出口，历史不返回确认凭证或自动执行授权；恢复当前待确认仅取重新校验结果，历史卡永远只读。

  **验收动作：** B+A：扫描历史响应及AgentHistoryRecoveryTest中的凭证/历史确认场景。 **通过条件：** 公开DTO无确认凭证/自动授权；历史卡只读，当前确认依服务器重校验，不复活旧动作。 **证据：** 响应字段检查、负面点击及后端无写入。
- [x] **15.5-S05** 先恢复消息与事件、沿用稳定展示键，再以已完整应用的throughEventId接SSE；恢复期间有新事件、取消/重试、HTTP迟到均不重复或跳过。旧表空缺明确返回，不补造用户话语。

  **验收动作：** A+B：运行AgentHistoryRecoveryTest，分页中生成新事件并测试取消/HTTP迟到/空历史。 **通过条件：** 完整应用快照后才续接throughEventId，消息键稳定、无重复/跳过、不反造旧输入。 **证据：** 历史/续接序列、Last-Event-ID和消息身份。
- [x] **15.5-S06** SavedState改为账户/会话、已应用游标、草稿和滚动锚点等薄索引；移除每状态完整messages/events复制。不保存大卡片/凭证，不落公开Room或新私人磁盘缓存。

  **验收动作：** A+E：运行AgentStateCheckpointTest，序列化50/200消息状态并模拟进程重建。 **通过条件：** SavedState仅薄索引/草稿/锚点且满足冻结预算；无大正文/凭证/私人Room或静默丢草稿。 **证据：** Bundle字节、保存字段、恢复草稿和存储范围。
- [x] **15.5-S07** 引入与内存状态一致的事件身份索引，保持run/trace/eventId/sequence原语义和顺序；账户改变清除索引及待恢复任务。优化批量fold重复扫描。

  **验收动作：** A：运行AgentEventIdentityIndexTest，将2000重放事件和相同资源不同轮合并。 **通过条件：** 按原身份去重、顺序/归属不变；账号切换清索引，数据库id仍为SSE游标。 **证据：** 唯一计数/顺序/索引断言与分配对比。
- [x] **15.5-S08** 覆盖50/200消息长文本、同文案不同轮、2000重复/重放事件、未完成请求、失效确认、空旧历史、无网、账号切换和进程重建。比较SavedState字节/分配/恢复时间，超预算不能静默截断。

  **验收动作：** D+E+F：运行maestro/advanced-15-chat-recovery.yaml的长历史/无网/账号/未完成轮，测字节与恢复。 **通过条件：** 50/200已持久消息完整恢复，离线提示真实不重发，旧确认失效，指标无虚构。 **证据：** APK恢复截图、后台事实、字节/分配/时延。
- [x] **15.5-S09** 最新APK恢复与显式动作回归；Spring安全接口、Android测试及隔离拟提交构建验收通过后按第1节闭合。只改Android↔Spring契约时不动Agent模型协议；共享协议实际变化才同步`config/contracts/manifest.yaml`和消费者测试。

  **验收动作：** C+B+D+G：冻结验收历史契约及全部步骤，检查共享协议是否实际变化并核对G01–G05。 **通过条件：** 双端可构建/兼容且权限/恢复通过；只有共享变更才更新manifest与消费者测试。 **证据：** task15-5-step-acceptance、契约/构建/消费者证据、提交号。

退出条件：完整已持久历史可分批恢复，正文不驻留SavedState，账号/快照/游标可靠，旧确认不恢复可执行。离线仅保留草稿并提示联网，不宣称私人离线聊天已完成。

2026-10-05实际记录：15.5-S01–S09按步骤验收通过，32项手机精确提交`c1ce35cf2b747f1d9924b631e624e033b4dfc7e9`、树`2e7f9ffa2606ecad5ad0bfa93b5511f48a67cad7`；r3独立87任务、58非ASR及33Spring测试、2设备测试、同APK九UI阶段/四次真实进程死亡通过。历史无事件迟到trace及当前进度串轮均保留指定红测、退出冻结修复并复验；Agent/Activity保存状态4704/15488字节，本人订单不变。正式arm64/三批性能与ASR人工/许可仍待办，不宣称全计划通过。详见[报告](../../verification/advanced-performance/task15-5-step-acceptance.md)和[安全摘要](../../verification/advanced-performance/task15-5-implementation-summary.json)，验收标准未改，立即继续15.6。

### 5.8 Task15.6：O1四类聊天RecyclerView

**修改：** `AgentChatFragment.kt`、`AgentModels.kt`、`AgentViewModel.kt`、`AgentCardRenderer.kt`、`layout/fragment_agent_chat.xml`及实际共用样式；`app/build.gradle.kts`仅补必要兼容RecyclerView依赖。

**拟新增同包文件：** `AgentRenderRows.kt`（不可变行/身份/动作快照）、`AgentMessageAdapter.kt`（ListAdapter/DiffUtil/payload）；`AgentCardViewHolder.kt`、`AgentMessageViewHolder.kt`、`AgentGuideViewHolder.kt`、`AgentProgressViewHolder.kt`。

**拟新增布局：** `item_agent_reusable_card.xml`、`item_agent_reusable_message.xml`、`item_agent_reusable_guide.xml`；进度复用既有`item_agent_progress.xml`。主要控件创建一次，不按绑定整树inflate，也不预堆所有业务布局。

**测试/流程：** `AgentRenderRowsTest.kt`、`AgentMessageIdentityTest.kt`、设备测试`app/src/androidTest/java/com/fandazi/app/feature/agent/AgentChatRecyclingTest.kt`；`maestro/advanced-15-chat-recyclerview.yaml`和`advanced-15-chat-history.yaml`。

**接口：** AgentRenderRows消费AgentUiState、认证状态和主线程计算的动作有效性，输出稳定key/四类viewType/内容快照；后台DiffUtil纯比较数据。Adapter回调原公开ID/确认摘要，Fragment/ViewModel处理导航/校验；继承15.5消息展示身份和恢复锚点。

- [x] **15.6-S01** 沿实际UI-15A–J、XML和渲染器引用冻结四类映射：卡片包括门店/套餐/订单/券/选券/确认/售后/未知；消息包括文字/错误/上下文；引导包括空态/登录；进度包括步骤。业务状态只作为数据分支。

  **验收动作：** G：逐项对照UI-15A–J、现有卡片分支和四类映射，检查回收类型定义。 **通过条件：** 全部现有内容有归属、恰好四类回收类型，业务状态未扩成额外ViewType。 **证据：** 布局/内容/ViewType映射表及引用范围。
- [x] **15.6-S02** 验证首次消息创建、copy、text_delta、HTTP最终回答替换及15.5恢复不改变展示键；子行包含所属消息和资源/事件身份，不用位置、正文hash或每render随机键。

  **验收动作：** A：运行AgentMessageIdentityTest，覆盖copy/delta/HTTP替换/15.5恢复及重复资源。 **通过条件：** 同消息键始终一致、跨消息可区分，子行唯一且不依赖位置/文字hash/每render随机值。 **证据：** 身份断言、消息/子行键安全摘要。
- [x] **15.6-S03** 实现不可变投影及当前动作有效性；覆盖用户→助手→所属卡片/进度顺序、相同资源不同轮和重放。旧确认失效及时产生差量。

  **验收动作：** A：运行AgentRenderRowsTest，输入同资源多轮、重放和确认版本失效快照。 **通过条件：** 行顺序/归属准确，纯数据快照无可变共享，失效产生差量且重放不重复。 **证据：** 行投影/Diff断言及动作快照结果。
- [x] **15.6-S04** 三份共用XML及四组Holder绑定原样式，图片/信息/价格/操作区域按需复用；进度步骤只在槽位不足时增建。保留其他页面仍调用的AgentCardRenderer兼容入口。

  **验收动作：** G+E：运行AgentChatRecyclingTest并记录Holder/子区创建，核对旧renderer调用编译。 **通过条件：** 共用骨架只创建必要控件、绑定不整树inflate；既有调用兼容、样式对应Figma。 **证据：** 创建计数、布局对照和设备绑定结果。
- [x] **15.6-S05** 消息区替换为RecyclerView＋LinearLayoutManager，头部/输入/底栏留在外部；兼容Task14录音草稿。移除全量清空和逐tokennotifyDataSetChanged，纯文字payload局部更新，完整绑定可作离屏兜底。

  **验收动作：** E+D：跑maestro/advanced-15-chat-recyclerview.yaml流式段，核对Adapter绑定计数与输入布局。 **通过条件：** 仅消息区滚动，四类复用/文字payload有效，无每增量全量重建，录音草稿可用。 **证据：** 最新APK布局/绑定计数、流式截图和请求。
- [x] **15.6-S06** 完整绑定/回收重置头像、正文、标题、样式、背景、对齐、宽度、可见性、图片、步骤动画、按钮和监听；只用原ID/摘要，点击时ViewModel再次校验。

  **验收动作：** E+A：AgentChatRecyclingTest交替绑定卡片/消息/引导/进度，触发原ID点击及旧确认。 **通过条件：** 图/金额/样式/按钮/监听全重置，点击只作用原资源，ViewModel拒绝过期确认。 **证据：** 跨内容设备断言、点击参数和后端无错误写入。
- [x] **15.6-S07** 只合并帧内展示，业务事件仍逐条可靠处理；终态、错误、账号失效、确认状态立即展示。repeatOnLifecycle限定可见收集，销毁取消帧任务并解除Adapter、图片/动画引用；SSE生命周期沿用既有关闭规则。

  **验收动作：** A+E+D：后台/离页/401期间持续发送事件，检查最后一帧和资源生命周期。 **通过条件：** 业务事件不丢，终态/授权变化立即生效；不可见不渲染、销毁无旧帧/引用/多SSE。 **证据：** 事件/帧/连接计数、生命周期和账号断言。
- [x] **15.6-S08** 更新前底部跟随判断，上翻保存首行key/偏移；主动发送定位本轮。用户在异步diff期间拖动后旧回调放弃定位；键盘、详情返回、旋转/进程恢复首批行到达后再恢复，账号切换清旧行。

  **验收动作：** D：在异步diff时拖动，上翻收流、发送、开关键盘、详情返回、旋转/重建及换账号。 **通过条件：** 上翻锚点保持，主动发送定位本轮，旧diff不抢滚动；恢复和清旧账号符合规格。 **证据：** 行key/偏移、Maestro截图/录屏及恢复序列。
- [x] **15.6-S09** 亲验同Holder门店→套餐→确认→只读券/未知，错误→文字→上下文、用户→助手、登录→空态、运行→终态；图片/金额/按钮/监听均不能残留，历史确认不恢复资格。

  **验收动作：** E+D：按既定跨内容序列反复离屏复用，检查每种状态的图/文字/动作。 **通过条件：** 所有指定切换无残留/错点，未知/只读卡安全，历史确认不能执行。 **证据：** AgentChatRecyclingTest、截图、动作及后端事实。
- [x] **15.6-S10** 最新APK运行至少50条历史、长流式、交错卡片/进度、离屏复用、上翻收流、键盘/返回/恢复、重放/迟到、错误重试和账号场景；逐屏对照Figma，执行第1节按步骤闭合。

  **验收动作：** C+D+F：运行两份聊天Maestro的50条历史/全部恢复场景，核对G01–G05。 **通过条件：** 四类及原Figma、身份/动作/滚动全部通过，隔离APK一致；性能结论单列。 **证据：** task15-6-step-acceptance、创建绑定/帧/PSS、APK和提交。

报告Holder/必要子区创建绑定数、帧耗时、PSS和真实端到端；不凭“四类”数量声称性能更好。此任务不新增上拉历史交互、私人Room缓存或意图行为。

2026-10-05实际记录：15.6-S01–S10在用户授权范围按步骤验收通过，手机26项精确提交`8f4b65487c7576e6bd589e789768e1f6d4c71c9b`、树`66a824f700835d11a04c29ecfcae1fafdc1bce78`；20套110非ASR、4设备、同APK真实门店/套餐详情往返和九恢复阶段/四进程死亡通过。完整200历史仅创建少量可见Holder，300固定增量完整2100字、正文payload/拖动/重建/草稿已实际核对；数据及性能口径见[报告](../../verification/advanced-performance/task15-6-step-acceptance.md)与[安全摘要](../../verification/advanced-performance/task15-6-implementation-summary.json)。录音识别按用户要求未验收，正式arm64/三批性能仍未测；不勾Task15整体、不宣称全计划完成，立即继续15.7。

### 5.9 Task15.7：O4业务长列表RecyclerView

**修改：** `feature/store/CatalogRenderer.kt`、`feature/home/HomeFragment.kt`、`CatalogViewModel.kt`、`feature/search/SearchFragment.kt`、`feature/store/StoreFragment.kt`、`feature/order/OrdersFragment.kt`；`layout/fragment_home.xml`、`fragment_search.xml`、`fragment_store.xml`、`fragment_orders.xml`及实际item布局。

**拟新增：** `feature/store/StoreListAdapter.kt`（首页/搜索共享）、`StoreDetailListAdapter.kt`（门店摘要/页签/套餐/菜单/评价单滚动容器）、`CatalogRowIdentity.kt`；`feature/order/GroupOrderListAdapter.kt`。状态在现有ViewModel复用；Fragment直接请求的门店/订单若无可保留状态容器，新增`StoreBrowseViewModel.kt`/`OrdersViewModel.kt`，不生成私人持久缓存。

**最小后端增量：** 仅菜品/评价缺稳定公开身份时修改其实体/DTO/读取投影并追加必要迁移，冻结准确字段名与消费者兼容；不因视图复用改价格、库存或排序。

**测试：** `CatalogRowIdentityTest.kt`、`BusinessListStateTest.kt`及适用查询/权限测试；`maestro/advanced-15-business-lists.yaml`。

- [x] **15.7-S01** 盘点首页、搜索、订单、套餐、菜品、评价六类活动列表及实际引用；稳定后端ID缺口用公开身份最小补齐，不以位置或名称hash替代。

  **验收动作：** G+A：核对六类活动列表ID字段并运行CatalogRowIdentityTest，包含重名/重复投影。 **通过条件：** 每类稳定身份和实际调用明确，缺ID只补公开契约，无位置/名称hash冒充。 **证据：** 列表/ID合同、引用及身份断言。
- [x] **15.7-S02** Adapter提交后端顺序的不可变快照，用DiffUtil局部更新；取消旧查询并在回调核对查询/账号身份，保留现有筛选排序和错误语义。

  **验收动作：** A+E：运行BusinessListStateTest并更改某条数据、排序/筛选/账号，观察差量及迟到回调。 **通过条件：** 后端顺序/公开ID不变，仅相关行更新；旧查询不覆盖新条件/账号。 **证据：** 差量/排序/请求代次和账号断言。
- [x] **15.7-S03** 替换无限ScrollView/LinearLayout；门店用单纵向滚动容器承载摘要/页签/列表，避免wrap_content RecyclerView嵌套无限滚动使所有行仍被测量。

  **验收动作：** G+E：检查布局和实际滚动，加载500条并统计测量/Holder创建。 **通过条件：** 单纵向滚动容器可回收；没有无限ScrollView包wrap_content列表导致全部测量。 **证据：** 布局树、创建/测量计数和滚动trace。
- [x] **15.7-S04** 保持已确认XML外观、点击公开ID、查询及滚动恢复；加载/错误只更新相应区域，不把旧数据伪装为新查询成功。

  **验收动作：** D：首页/搜索筛选后进详情返回，检查锚点；注入加载失败并点击重试。 **通过条件：** 原外观、查询/滚动/点击ID正确，错误局部显示且不伪装旧结果为成功。 **证据：** 实际截图/Figma对照、查询和导航参数。
- [x] **15.7-S05** 订单分类与实时返回刷新保留，账号退出先清私有列表；不新增订单Room缓存，也不为减少请求删除购买/售后返回后的资格刷新。

  **验收动作：** D+A：订单分类、购买/售后返回后更改后端资格，随后退出/换账号。 **通过条件：** 规定实时刷新保留、分类正确且旧订单清除；无私人Room缓存或旧资格执行。 **证据：** 读取请求、后端资格、账号截图和存储范围。
- [x] **15.7-S06** 30/100/500条夹具亲验滚动、变化、空态、失败重试、筛选/排序、详情返回、账号/恢复和Holder残留；记录创建/绑定与帧/PSS，执行第1节按步骤闭合。

  **验收动作：** C+D+F：跑maestro/advanced-15-business-lists.yaml三种数据规模/负面场景，核对G01–G05。 **通过条件：** 六类列表、500条回收和恢复通过，拟提交可构建，帧/PSS收益按实测分列。 **证据：** task15-7-step-acceptance、Holder/帧/PSS及提交。

首版不新增目录分页；如测量必要另记录契约决策，不能把本地截断作为完成分页或列表优化的证据。

2026-10-05实际记录：15.7-S01–S06按步骤验收通过，35项手机精确提交`87ec869f156597b1002c1ca8cbb58e3c9fb0342f`、树`283cd24058755fd50e62a0d0b0b475d2c242abf0`。42非ASR/18Spring、2设备方法（六类×三规模与真实Glide）及15个Maestro阶段（受影响链路r2重跑，未变错误/交易按相同源码复用r1）通过；实际MySQL稳定公开菜单/评价UUID、差量1行、500条有界回收、真实进程死亡、付款/售后资格返回与换账号通过。本人逐屏核对已确认Figma，首次失败/修复/复验及指标见[报告](../../verification/advanced-performance/task15-7-step-acceptance.md)和[安全摘要](../../verification/advanced-performance/task15-7-implementation-summary.json)。正式arm64三批收益未测，ASR未验证，不勾Task15整体，顺序继续15.8。

### 5.10 Task15.8：O8顶层Tab状态

**修改：** `MainActivity.kt`、`navigation/nav_graph.xml`及`menu/bottom_navigation_menu.xml`的必要映射；只触及相关会话路由状态，不改EncryptedSessionStorage初始化。

**测试/流程：** 拟新增`TopLevelNavigationStateTest.kt`和`maestro/advanced-15-tab-navigation.yaml`；现有游客/登录/失效/购买返回测试复用。

**接口：** 顶层首页/订单/我的使用singleTop、saveState/restoreState和必要popUpTo；AI菜单agentAssistantTab显式映射正式聊天受保护入口，不机械按菜单ID导航。

- [x] **15.8-S01** 固定当前菜单映射、主页/订单/我的返回栈及AI特殊入口；先确定重复点击、A→B→A、详情返回、系统返回的期望。

  **验收动作：** G：对照menu/nav_graph/MainActivity及原设计，逐个走重复Tab、详情/系统返回。 **通过条件：** 首页/订单/我的与AI特殊入口期望明确，不把agentAssistantTab当目标FragmentID。 **证据：** 菜单映射/返回期望及基线截图。
- [x] **15.8-S02** 用NavigationUI或等价NavOptions保存/恢复顶层状态，避免每次往返追加同页实例；保留登录后原目标及主页退出语义。

  **验收动作：** A+D：运行TopLevelNavigationStateTest与Tab往返，记录实例/栈深和查询/滚动。 **通过条件：** singleTop/save/restore正确，再选当前页不追加，A→B→A恢复，登录后回原目标。 **证据：** 导航断言、栈/实例/状态记录。
- [x] **15.8-S03** 登录失效/退出/账号切换清旧用户ViewModel和保存栈，复用15.5/15.6清理恢复任务；已清栈不能恢复旧聊天或订单。

  **验收动作：** A+D：注入401、退出和A→B账号改变后回Tab/详情，检查保存栈与恢复任务。 **通过条件：** 旧用户ViewModel/保存栈/任务清除，无法恢复旧聊天/订单或迟到定位。 **证据：** 账号/栈断言、屏幕和请求身份。
- [x] **15.8-S04** 订单等页面保留必要实时刷新，不以Tab复用冻结资格；首页查询、滚动及对比未来接入状态可恢复。

  **验收动作：** D：保留首页筛选/滚动后换Tab；订单后端资格变化再返回。 **通过条件：** 公开浏览位置恢复，订单按规定重新读取资格，未来对比接入边界未假称已完成。 **证据：** 查询/锚点/资格请求及状态截图。
- [x] **15.8-S05** 最新APK连续20轮切换测栈深/实例/请求/PSS，亲跑游客登录、401、详情返回和账号隔离；执行第1节按步骤闭合。

  **验收动作：** C+D+F：跑maestro/advanced-15-tab-navigation.yaml连续20轮及负面入口，核对G01–G05。 **通过条件：** 实例/栈无每轮重复增长，返回及账号正确；PSS/请求与同条件基线可比。 **证据：** task15-8-step-acceptance、20轮统计/APK及提交。

2026-10-05实际记录：15.8-S01–S05实现及适用导航验收通过，手机13项精确提交`9fd242b9a6a32ff4033feb9b123422138cf3787d`、树`8e2b3d0b73334bc2cad409de5ab09b72375bfd06`；48非ASR、最新APK设备20轮及真实Maestro20轮/公开查询锚点/401/换账号/实际模拟支付返回通过。源树新目录构建，订单每次返回重新读取；同条件合成认证设备基线栈81→最新1、首页条目21→1、公开仓库调用21→1，订单必要调用20→20；PSS仅x86_64点样本，不是正式真机三批收益。首次有效红测、订单401竞态修复和脚本失误保留，详见[五步报告](../../verification/advanced-performance/task15-8-step-acceptance.md)及[安全摘要](../../verification/advanced-performance/task15-8-implementation-summary.json)。依规格6.12继续15.9，不勾Task15整体/正式性能或ASR。

### 5.11 Task15.9：O9详情首屏与查询调度

**修改：** `feature/deal/DealDetailFragment.kt`、`feature/store/StoreFragment.kt`及实际Repository读取调用；必要loading/失败文案与既有Figma区域。业务归属验证不可删除。

**拟新增：** `feature/deal/DealDetailLoadState.kt`表达详情校验、选项加载和购买资格三个状态；如现有页面没有保留状态容器，新增`DealDetailViewModel.kt`，统一查询代次、取消和迟到校验。

**测试/流程：** `DealDetailLoadStateTest.kt`、`StoreQuerySchedulingTest.kt`；`maestro/advanced-15-detail-loading.yaml`。

**接口：** 详情合法后先展示只读内容，loadStoreDeals用详情的真实storePublicId继续查询；购买只有列表归属及现有资格检查通过才可用。保持原两个读取接口，不新增聚合接口。

- [x] **15.9-S01** 注入详情100ms/列表3秒及列表失败场景，当前实现应暴露首屏被列表阻塞；同时覆盖请求门店与实际门店冲突。

  **验收动作：** A：运行DealDetailLoadStateTest，详情100ms/列表3秒或失败及门店冲突。 **通过条件：** 当前阻塞首屏/错误归属能被指定断言发现，输入时序可复现。 **证据：** 首次失败、请求时序和可信详情时间。
- [x] **15.9-S02** 详情经UUID/字段/归属校验后显示只读区域；选项加载独立，资格未通过时禁购。失败局部重试，不选第一项代替原套餐。

  **验收动作：** A+D：先返合法详情后延迟/失败列表，在屏幕检查内容与购买入口。 **通过条件：** 只读详情先显，资格未通过禁购；失败局部可重试，不借首项或默认价。 **证据：** 分阶段状态、截图/点击和后端无误写。
- [x] **15.9-S03** 切换套餐、门店或退出时取消旧请求并校验代次；过期响应不能改当前价、标题或购买资格。

  **验收动作：** A+D：列表迟到前切套餐/门店或退出，再交付旧响应。 **通过条件：** 旧请求取消或无效，标题/价格/购买资格仍属于当前已校验实体。 **证据：** 请求代次/取消、当前ID及迟到断言。
- [x] **15.9-S04** 门店摘要与当前页签保持并行；摘要晚到只更新摘要，不重新发同一评价查询。相同页签/条件在途请求合并，显式重试及业务返回刷新不被吞掉。

  **验收动作：** A：运行StoreQuerySchedulingTest，摘要晚到、重复页签、显式重试和业务返回刷新。 **通过条件：** 同条件在途查询不重复；摘要不重查评价，明确重试/必要刷新未被合并吞掉。 **证据：** 精确请求次数、query身份及结果。
- [x] **15.9-S05** 最新APK测首个可信内容时间、完整可操作时间及请求数；验证详情仍可看、失败可恢复、资格/归属和购买正常，执行第1节按步骤闭合。

  **验收动作：** C+D+F：跑maestro/advanced-15-detail-loading.yaml并测首屏/可操作时间，核对G01–G05。 **通过条件：** 归属/资格/失败恢复/购买入口通过，详情早于3秒列表到达可看，收益据实。 **证据：** task15-9-step-acceptance、时序/请求/APK及提交。

2026-10-05实际记录：15.9-S01–S05通过，手机15项精确提交`7fa7478c41472c863b4faf9ddcdaae5f5723bc10`、树`ebf2a13a7ee203ba98e8be2a2f09926dc7baa8f1`；精确树新目录11套58非ASR/lint0错误/657警告/最新APK构建退出0，实际HTTP设备两方法及12个Maestro状态阶段、实际模拟购买回归通过，15张截图主Agent逐屏核对。固定100ms详情/3000ms选项时首个可信内容171ms、完整可操作3243ms；局部重试详情请求数未增加、只读UI无POST，原九例七个指定失败、旧夹具补齐修复保留。见[五步报告](../../verification/advanced-performance/task15-9-step-acceptance.md)及[安全摘要](../../verification/advanced-performance/task15-9-implementation-summary.json)。仅模拟器单次局部时序，正式真机性能与ASR未运行，依规格6.12继续15.10，不勾Task15整体。

### 5.12 Task15.10：九项组合验收与性能结论

**范围：** 15.0–15.9精确提交版本、必要测量脚本调整；`maestro/advanced-15-performance-regression.yaml`作为组合入口；本仓`advanced-performance/final/`、各逐步验收报告、实验记录及两份文档。

- [x] **15.10-S01** O1–O9逐项核对提交、报告和需求映射，未完成项不能因总指标变好而跳过。

  **验收动作：** G：逐项对照O1–O9、15.0–15.9提交和步骤报告。 **通过条件：** 九项各有本版本通过证据与闭合，无以总收益掩盖未交付项。 **证据：** 需求→步骤→报告→提交映射和遗留。
- [ ] **15.10-S02** 相同设备/数据/编译/缓存三批测修改版，分别与15.0初始基线和各子任务局部基线比较；首次失败、trace和噪声分析保留。

  **验收动作：** F：相同冻结条件三批测修改版，比较15.0及局部参考、分析异常值。 **通过条件：** 样本/缓存/编译可比、统计完整且不只取最好一次；噪声/失败原样保留。 **证据：** 原始安全指标、对比汇总和trace。
- [x] **15.10-S03** 组合回归：突发SSE→长聊天上翻/恢复→Tab往返→筛选取消→图文列表→详情局部失败；核对确认、账号、排序及动作保持原语义。

  **验收动作：** D+A：运行maestro/advanced-15-performance-regression.yaml完整组合及受影响关键断言。 **通过条件：** 突发/恢复/Tab/取消/图文/失败组合正常，确认/账号/顺序/动作无新回归。 **证据：** 组合Maestro、事件/请求及后端状态。
- [ ] **15.10-S04** 按步骤验收亲跑隔离拟提交构建、受影响测试、最新APK/Figma与真实参考设备测量；版本一致的未受影响证据可说明理由复用。

  **验收动作：** C+E+D+F：冻结最终树亲跑组合产物与测量，审核复用证据的版本/影响范围。 **通过条件：** 隔离构建闭合，实际APK及真机指标对应源码；复用理由成立，无未经验证变更。 **证据：** task15-10-step-acceptance、树/APK摘要和复用清单。
- [ ] **15.10-S05** 按规格6.12分别报告实现、可靠性和性能。未达20%目标、超过5%退化或测量噪声大时明确未达/无法确认；真机受阻单列，不预填PASS。

  **验收动作：** G+F：按规格6.12计算提升/退化并分别核对实现、可靠性和性能。 **通过条件：** 目标≥20%且其他≤5%退化成立才通过相应性能项；未达/噪声/真机受阻如实分列。 **证据：** 指标计算、各轴结论和未达/受阻项。
- [ ] **15.10-S06** 主Agent复验阻塞修复，环境释放后精确提交/回写；所有子任务逐步闭合且性能项通过才勾选Task15整体。

  **验收动作：** G：复验剩余阻塞并检查G01–G05、本阶段精确提交及Task15状态。 **通过条件：** 全部子任务及必需性能项通过才勾整体，修复后证据最新且无后续项目混入。 **证据：** 提交/报告/复验索引及Task15完成判定。

可运行命令入口（测量模块和新增测试在上述对应任务创建）：

```powershell
# Android隔离快照；每任务先定向测试再必要回归，不用全量重复掩盖缺场景。
& .\gradlew.bat testDebugUnitTest '--tests' '*AgentStreamBackpressureTest' '--tests' '*ApiClientCancellationTest' '--tests' '*RepositoryParsingDispatcherTest' --max-workers=1
& .\gradlew.bat testDebugUnitTest '--tests' '*AgentHistoryRecoveryTest' '--tests' '*AgentMessageIdentityTest' '--tests' '*CatalogRowIdentityTest' '--tests' '*DealDetailLoadStateTest' --max-workers=1
& .\gradlew.bat testDebugUnitTest lintDebug assembleDebug --max-workers=1 '-PdebugApiBaseUrl=http://10.0.2.2:18080/api/'
& .\gradlew.bat :benchmark:connectedBenchmarkAndroidTest --max-workers=1
# 后端隔离快照backend：只读历史契约及权限/分页/持久化回归。
& 'D:/software/IntelliJ IDEA 2025.2.4/plugins/maven/lib/maven3/bin/mvn.cmd' '-Dtest=AgentHistoryRecoveryTest' test
# 最新APK已安装并已确认服务/账户/夹具后，从手机仓运行组合流程。
maestro test maestro/advanced-15-performance-regression.yaml
```

15.4的真实Glide缓存/15.6复用绑定设备测试还须运行适用connectedDebugAndroidTest；其类名和runner按本节已列拟新增文件建立，不能只运行上面命令就声称所有场景覆盖。没有Baseline Profiles生成命令。

2026-10-05实际记录：15.10-S01/S03通过；S02/S04参考测量/构建/视觉通过但正式真机及全指标受阻，S05性能无法确认、S06整体条件未闭合，均保持未勾。手机六项精确提交`027c1e94e497d7c5c1e0d093f7916fafc71ec133`、树`fc30129e7c19e9b164ed9d7a374780493622faed`；62套296非ASR、lint0错误/657警告、新目录全部产物构建退出0，六段组合及11张亲阅截图、三批五场宏测量共15方法和三批局部27方法通过。r1 Perfetto误转13469次的首次失败、退出冻结/专用入口修复/pilot/完整r2复验保留；debug及设备测试APK逐字不变，未影响组合/视觉按版本理由复用。初始除启动仅单批、模拟器噪声/全指标不足，不能确认≥20%/≤5%目标，不勾Task15整体。见[六步报告](../../verification/advanced-performance/task15-10-step-acceptance.md)、[摘要](../../verification/advanced-performance/task15-10-implementation-summary.json)和[三批参考](../../verification/advanced-performance/final/emulator-reference-summary.json)。依规格6.12继续Task16，ASR仍未验证。

## 6. Task16：套餐对比

**新增Android：** `feature/compare/DealCompareFragment.kt`、`DealCompareViewModel.kt`、`DealCompareRepository.kt`、`CompareSelection.kt`，`fragment_deal_compare.xml`与对比列布局；使用现有主题、图标和导航体系。

**修改：** 套餐列表/详情入口与 `res/navigation/nav_graph.xml`的最小增量；后端 `DealPackageEntity/Response`及相应服务；结构缺失时新增版本后的Flyway迁移；Spring可信上下文/双仓契约必要兼容字段。

**测试：** `CompareSelectionTest.kt`、`DealCompareViewModelTest.kt`；拟新增后端`backend/src/test/java/com/fandazi/feature/catalog/CatalogCompareFactsTest.java`和`backend/src/test/java/com/fandazi/feature/agent/AgentCompareContextTest.java`验证字段/可信上下文；`maestro/advanced-16-compare.yaml`及Figma对比相关状态；本仓`docs/verification/2026-10-03-task16-step-acceptance.md`。

**接口：** 对比集合为有序且去重的2–3个公开套餐ID；仓库逐项获取后端详情。缺人数/规则返回null及“未提供”，不解析标题猜测。问AI传所选ID，由Spring构造可信上下文。

2026-10-05开发检查点：Task16非UI候选的65套315项非ASR Android、47套192项后端、86项Agent/消费者回归通过；V19真实隔离MySQL迁移、五类非法选择、实时改价/下架和在线只读比较已亲跑。正式UI、新APK/Maestro、最终冻结快照及精确提交尚未完成，16-S01–S08保持未勾；不修改下列验收标准。UI-16A–J（Figma224:38）与Task17设计准备UI-17A–K（229:6）已完成主Agent视觉复核，等待用户确认后写XML。详见[Task16开发检查点与验收记录](../../verification/2026-10-03-task16-step-acceptance.md)；手机/Agent前置提交及原三项暂存保持，未修改Task17产品代码。ASR仍未运行。

2026-10-05继续记录：用户查看本会话截图后明确“确认ui”，同时确认UI-16A–J（224:38）及UI-17A–K（229:6），[确认依据](../../verification/2026-10-05-advanced-ui-confirmation.md)。主Agent继续Task16正式XML/交互、新APK与逐步验收，随后Task17→Task18；此次仅记录实际确认，不修改下列验收标准或预先勾选通过。ASR仍只实现/编译，不运行验证。

- [x] **16-S01** 盘点实际字段及套餐内容结构，判断是否需要可空人数/规则/内容的新模型字段；只加对比必需字段。

  **验收动作：** G：逐字段对照实际套餐实体/API、人数/内容/规则与缺字段行为。 **通过条件：** 权威字段及可空增量明确，仅对比必需字段，未用标题推人数或伪造人均。 **证据：** 字段来源/响应摘要、迁移增量范围。
- [x] **16-S02** 完成Figma选择、对比、缺字段、失效、错误与返回状态确认，不恢复此前排除的收藏/分享/购物车入口。

  **验收动作：** G：核对Figma选择、对比及全部缺字段/失效/返回状态和确认记录。 **通过条件：** 2–3项选择/错误状态有确认设计，无收藏/分享/购物车额外入口。 **证据：** Frame/确认记录及状态映射。
- [x] **16-S03** 测试先覆盖2–3数量、去重、第四项拒绝、公开ID状态恢复、人均除数缺失、价格变化及下架购买关闭。

  **验收动作：** A：运行CompareSelectionTest/DealCompareViewModelTest建立数量、去重、恢复及实时变化断言。 **通过条件：** 指定行为有失败证据；修复后第四项拒绝、未知人数不除算，下架禁购且ID状态可恢复。 **证据：** 前后JUnit、选择ID序列和价格/状态断言。
- [x] **16-S04** 实现可空字段的后端权威数据和接口投影；跨仓契约需要变化时同步manifest摘要并跑消费者测试。

  **验收动作：** B+G：运行CatalogCompareFactsTest/AgentCompareContextTest及适用消费者契约测试，核对API投影。 **通过条件：** 新增可空权威字段/归属正确、旧客户端兼容，共享变化同步manifest和摘要。 **证据：** Surefire、字段响应、迁移/契约摘要。
- [x] **16-S05** 实现状态恢复与最新事实加载；渲染对比页，截图中字段只来自真实接口，缺字段保持明确未知。

  **验收动作：** A+D：重建/返回对比页并让后端改价/下架/缺字段，核对屏幕和选择。 **通过条件：** 选择公开ID及顺序恢复，最新事实更新，未知明确显示，旧价不作为交易事实。 **证据：** Maestro截图、接口/选择状态及Figma对照。
- [x] **16-S06** 接通问AI与购买：可信ID由Spring校验，购买回详情重新报价；证明缓存价格不能执行交易、AI不会自动跳页。

  **验收动作：** B+D：点问AI及购买，检查Spring可信上下文，再改价后返回详情报价。 **通过条件：** 只传用户选ID且Spring校验；AI不自动跳页，购买重新报价/确认，缓存不直接下单。 **证据：** 可信上下文摘要、导航参数/报价和后端写入事实。
- [x] **16-S07** 新APK亲跑普通和负面Maestro，进行图像/返回/选择恢复检查；必要回归真实普通购买但不消费旧验收夹具。

  **验收动作：** D：运行maestro/advanced-16-compare.yaml正负/恢复及本Task夹具购买回归。 **通过条件：** 数量/恢复/失效/问AI/购买链路正确，未消费历史夹具或出现错误确认。 **证据：** 最新APK、流程/Figma、Task-owned订单事实。
- [x] **16-S08** 主Agent亲跑后端、状态单测、最新APK/Figma及拟提交源构建；通过后精确提交和回写。

  **验收动作：** C+B+A+D+G：冻结对比版本，核对所有步骤和G01–G05，隔离构建后精确提交。 **通过条件：** 双端/状态/UI全部符合，拟提交闭合且无阻塞，提交范围仅本Task必要增量。 **证据：** task16-step-acceptance、隔离产物/报告/提交。

定向验证：

```powershell
& .\gradlew.bat testDebugUnitTest '--tests' '*CompareSelectionTest' '--tests' '*DealCompareViewModelTest' --max-workers=1
# 比较场景只读；购买回归另建本Task-owned夹具，避免改变历史测试订单。
```

退出条件：权威字段和缺字段都正确，2–3项选择/恢复/失效/问AI链路通过，交易仍重新报价与确认，源码闭合验收通过。

2026-10-05正式闭合：16-S01–S08全部按步骤验收通过。手机54项`17d9ce7ee0f24edcc2a7ecbcb8bb7c86764ffda1`、Agent6项`cfefe2d8f68d298e7a1612fc4cb78ff4bed7a007`；318非ASR/192后端/88Agent、19正式Maestro阶段与30亲阅截图、真实改价/下架/只读AI及显式1新单模拟付款/返回通过。首次失败/退出冻结/修复/r2新归档及证据复用理由见[报告](../../verification/2026-10-03-task16-step-acceptance.md)和[安全摘要](../../verification/task16-implementation-summary.json)。原三项暂存/两项dirty及未来导航保持；UI17已确认，立即继续Task17→Task18；ASR与正式真机性能未验证/受阻不改事实。

## 7. Task17：公开目录弱网离线浏览

**新增Android：** `core/cache/CatalogDatabase.kt`、`CatalogCacheDao.kt`、`CatalogCacheEntities.kt`、`CatalogCachePolicy.kt`；`feature/store/CachedCatalogRepository.kt`；原仓库接口的必要状态扩展和Application装配。

**修改UI：** 首页/搜索/门店/套餐显示缓存来源、更新时间、离线及过期状态；网络恢复不重置已有浏览状态。Figma对应状态确认后写XML。

**测试：** `CatalogCachePolicyTest.kt`、`CachedCatalogRepositoryTest.kt`；拟新增设备测试`app/src/androidTest/java/com/fandazi/app/core/cache/CatalogCacheDatabaseTest.kt`验证Room事务/迁移；`maestro/advanced-17-offline.yaml`；本仓`docs/verification/2026-10-03-task17-step-acceptance.md`和安全请求摘要。

**接口：** Repository结果包含数据、`source`、`fetchedAt`和`stale`；查询缓存返回原后端ID序列。缓存键不持久保存精确定位，私人业务不经过该缓存装饰器。

- [x] **17-S01** 冻结Room公开缓存schema、查询键和15分钟/24小时策略，列出每个允许字段；订单/券/聊天/记忆/凭证没有对应缓存实体。

  **验收动作：** G：逐表逐字段核对Room schema及查询键，检查15分钟/24小时边界定义。 **通过条件：** 只含允许公开字段/ID/时效，无私人数据/凭证/精确坐标，查询结果保留实际顺序。 **证据：** schema/字段允许清单、查询键与时效合同。
- [x] **17-S02** Figma确认缓存先显、刷新、离线可浏览、无缓存、过期、恢复和图片不可用状态。

  **验收动作：** G：核对离线/缓存/过期/恢复/图片状态设计及确认记录。 **通过条件：** 所有规定状态有确认Frame，用户能识别快照来源和不可交易状态。 **证据：** Figma状态映射/确认。
- [x] **17-S03** 建立失败测试：跨条件不借用缓存、时间边界、失效schema、迟到刷新、账号切换、恢复不重放交易，以及没有位置时距离排序不可用。

  **验收动作：** A：运行CatalogCachePolicyTest/CachedCatalogRepositoryTest的时间边界、条件隔离及恢复场景。 **通过条件：** 先命中指定失败，修复后15分钟/24小时边界正确；无跨条件填充、自动交易重放。 **证据：** 前后JUnit、查询/时间/请求断言。
- [x] **17-S04** 实现实体和查询集合事务缓存，保存成功在线数据；本地磁盘失败不把在线请求改成业务失败，不偷偷缓存受保护响应。

  **验收动作：** E+A：运行CatalogCacheDatabaseTest事务/迁移及仓库磁盘失败场景，核对实际数据库表。 **通过条件：** 成功在线数据原子保存，失败无半写；磁盘失败不改在线成功，无受保护响应污染。 **证据：** Room设备测试、实际schema/事务及仓库输出。
- [x] **17-S05** 实现来源状态与恢复刷新，保留排序/筛选/滚动/对比选择/草稿；只读查询防抖，所有写请求仍由显式操作触发。

  **验收动作：** A+D：离线与恢复时保留筛选/锚点/选择/草稿，监控只读及写请求。 **通过条件：** 来源/更新时间明确，恢复查询防抖且状态保持，写请求只由显式动作触发。 **证据：** 页面状态、恢复时序和精确读/写计数。
- [x] **17-S06** 将图片版本缓存与离线页面接通，明确未缓存图；离线快照购买入口提示联网，恢复后重新读事实和报价。

  **验收动作：** D+E：预热部分图片后断网，再恢复并改价/下架后尝试购买。 **通过条件：** 已缓存图可看、未缓存图真实不可用；断网无交易、恢复重新读事实/报价。 **证据：** Glide/Room状态、截图和后端报价/写入。
- [x] **17-S07** 开发用真实预热后断网，执行冷缓存/暖缓存/过期/恢复/服务端变化/账号/进程场景；受控断网后在finally恢复网络并核对实际连通性。

  **验收动作：** D：运行maestro/advanced-17-offline.yaml全部冷/暖/过期/账号/进程场景并恢复网络。 **通过条件：** 场景实际通过，未伪装联网/缓存；finally后设备网络真正恢复，后台无自动写入。 **证据：** APK/流程、网络事实、请求与后端状态。
- [x] **17-S08** 主Agent亲跑Room、网络/后端事实、最新APK Maestro及Figma，证明恢复无自动提交和私人字段污染；通过后精确提交。

  **验收动作：** C+E+D+G：冻结缓存版本核对G01–G05及全部步骤，隔离构建后精确提交。 **通过条件：** Room/事实/UI及源码闭合通过，无私人字段污染和自动提交，证据版本一致。 **证据：** task17-step-acceptance、Room/网络/产物报告、提交。

定向验证：

```powershell
& .\gradlew.bat testDebugUnitTest '--tests' '*CatalogCachePolicyTest' '--tests' '*CachedCatalogRepositoryTest' --max-workers=1
& .\gradlew.bat connectedDebugAndroidTest '-Pandroid.testInstrumentationRunnerArguments.class=com.fandazi.app.core.cache.CatalogCacheDatabaseTest' --max-workers=1
```

退出条件：规格8节全部实际覆盖，快照语义明确，断网不写交易、恢复不自动重放，缓存不含私人业务，隔离构建与按步骤验收通过。

2026-10-05 Task17正式闭合：63项手机源码 `b589aed71d7d996063d6ae2e70b4d2441b200e40`，352项非ASR/72套、lint0错误/709警告；12个正式控制阶段（含6组同生产APK/同流程的有效复用）、全部实际截图亲阅、真实Room/价格/下架/当前报价/进程/时效/账号/图片与非空载荷白名单通过。恢复不自动写入，网络/表锁finally实际恢复；首次失败、r1–r5修复和同产物证据复用说明见[报告](../../verification/2026-10-03-task17-step-acceptance.md)与[摘要](../../verification/task17-implementation-summary.json)。原暂存/私人dirty/延期导航保持；立即执行Task18，ASR人工与正式真机性能不冒称通过。

## 8. Task18：综合验收与交付闭合

**文件：** 本仓`docs/verification/2026-10-03-task18-step-acceptance.md`、来源/安全指标索引、实验记录及两份文档；手机集成部署说明和`maestro/advanced-18-full.yaml`。均为实施阶段产出。

- [ ] **18-S01** 核对Task13/14、15.0–15.10、16/17全部提交与逐步验收结论，列两仓精确交付清单；真实照片/AAR/模型来源可重建，最小历史契约兼容。

  **验收动作：** G：对照各Task提交和步骤证据索引，核查照片/模型来源及历史契约。 **通过条件：** Task13–17含全部15.x逐步闭合，可重建资源与兼容契约齐全，无漏任务。 **证据：** 双仓交付清单、来源及步骤→报告→提交映射。
- [x] **18-S02** 适用Agent/后端/Android全量测试亲跑，当前数字据实际输出填写，不能沿用旧421/163/180规模。

  **验收动作：** A+B+C：按本节命令亲跑适用Agent/后端/Android全量并检查报告。 **通过条件：** 实际执行数/失败/跳过/警告据输出填写，无必需阻塞，不能沿用历史数字。 **证据：** pytest/JUnit/Surefire/lint/构建输出和版本。
- [ ] **18-S03** 最新APK组合：在线看图→对比→语音回填编辑→问AI→图文卡片/长历史恢复→Tab返回；预热→离线浏览/对比快照→恢复→重新报价/显式确认。

  **验收动作：** D：运行maestro/advanced-18-full.yaml的在线与离线两条组合主链，核对后台事实。 **通过条件：** 照片/ASR/对比/历史/Tab/离线组合正确，恢复只在显式确认后执行交易。 **证据：** 最新APK/Figma、完整流程截图及报价/确认/写入证据。
- [ ] **18-S04** 网络/Agent故障时普通目录、公开缓存及本地ASR适用功能正常；聊天离线恢复提示真实，不自动重发；旧Agent/退役服务不启动。

  **验收动作：** D+G：按控制程序停止Agent或断网并复验目录/缓存/ASR/聊天，再恢复服务。 **通过条件：** 适用功能独立可用，错误/恢复真实、无自动重发，旧服务未启动，环境已恢复。 **证据：** 服务/网络状态、实际流程与请求计数。
- [ ] **18-S05** 主Agent独占设备/服务，隔离拟提交源码亲跑测试、正式新旧Maestro/Figma、实际照片/录音和性能抽验；需求、质量、实际运行、源码闭合分列。

  **验收动作：** C+E+D+F：冻结最终拟提交树并从隔离产物亲跑所需综合/抽验，核对G01–G04。 **通过条件：** 需求/质量/运行/源码各轴有证，照片/现场录音和真机测量实际执行；未测单列。 **证据：** task18-step-acceptance、树/APK/hash和各轴证据。
- [x] **18-S06** 保留首轮失败/修复/复验，版本不变未受影响的旧证据说明理由复用；未测/跳过/受阻单列。

  **验收动作：** G：逐条审核首次失败→修复→复验与被复用证据的版本/影响范围。 **通过条件：** 阻塞都有当前复验通过，复用均有理由，未运行/跳过/受阻未冒称通过。 **证据：** 失败闭环、复用清单和未测项。
- [ ] **18-S07** 阻塞清零及环境释放后精确提交、记录报告/提交号并回写；后续项目不能混入已完成范围。

  **验收动作：** G：检查G05和最终精确提交、报告/任务状态，核对延期清单。 **通过条件：** 所有必需步骤及性能项通过才完成；提交/报告一致，无启动/R8/Profiles等延期增量。 **证据：** 最终提交清单/提交号、报告及遗留状态。

```powershell
# Agent仓；在线/设备条件导致跳过需单列。
python -m pytest tests -q
# 手机隔离快照backend。
& 'D:/software/IntelliJ IDEA 2025.2.4/plugins/maven/lib/maven3/bin/mvn.cmd' test
# 手机隔离快照android-app。
& .\gradlew.bat testDebugUnitTest lintDebug assembleDebug --max-workers=1 '-PdebugApiBaseUrl=http://10.0.2.2:18080/api/'
```

通过条件：图片、ASR、九项优化、对比、离线的需求/质量/实际运行及源码闭合明确通过，无未解决阻塞。真机指标不足不得宣称性能通过，历史遗留事实保持原记录。

## 9. 验收矩阵与报告要求

| 范围 | 正向必跑 | 负向/恢复必跑 | 证据 |
|---|---|---|---|
| Task13图片 | 唯一映射和所有展示角色 | 缺图/失效/错配/回填冲突/重试 | 来源授权、HTTP/解码、逐项审核、最新APK |
| Task14 ASR | 现场录音/断网推理/编辑手发 | 拒权/静音/取消/草稿/后台/旋转/账号 | 来源hash、真实推理、音频指标、Maestro/Figma |
| O3 SSE | 1000事件顺序/终态 | 队列满/取消/重连/双通道重复 | 真实受控SSE计数、游标、连接关闭 |
| O5取消 | 普通读取/消息响应 | 读体取消/重试前取消/旧查询迟到 | Call/服务器计数、关闭与页面状态 |
| O6解析 | 30/100/500载荷DTO一致 | 缺字段/非法ID/错误归属/取消 | dispatcher断言、主线程trace、分配 |
| O2缓存 | 冷/暖/版本更新 | 显式重试/缺图/账号/淘汰 | Glide真实请求数/字节/解码、APK |
| O7恢复 | 50/200消息/分批/草稿 | 空历史/无网/新事件/越权/旧确认 | Spring契约、SavedState字节、最新APK |
| O1聊天 | 四类/所有样式/局部更新 | 跨内容复用/上翻diff/键盘/重放/账号 | 稳定身份、Holder计数、Maestro/Figma、帧/PSS |
| O4列表 | 六类列表/排序/筛选/返回 | 500条/空态/错误/迟到/账号 | 后端ID、创建绑定、滚动、交易返回刷新 |
| O8导航 | 20轮Tab/系统返回/详情返回 | 重复点/401/登录继续/换账号 | 栈深、实例、请求、PSS、Maestro |
| O9详情 | 详情先显/选项后到 | 列表失败/换套餐/错归属/重复页签 | 首屏/可操作时间、请求数、禁购状态 |
| Task16对比 | 2–3项/权威字段/问AI | 去重/第四项/缺字段/改价/下架/恢复 | 后端事实、最新APK/Figma、重新报价 |
| Task17离线 | 预热/断网/恢复 | 无缓存/过期/不同条件/图片/账号 | Room、网络及后端无自动写入 |

每份报告记录冻结HEAD/拟提交树、精确范围、命令/退出码/实际输出、安全证据索引、需求/质量/运行/源码闭合结论、首次失败/修复/复验、未运行/受阻/跳过及环境释放。性能报告增加基线与修改版同条件证明、样本/统计、原始安全指标及未达目标；不预填结果。

## 10. 本次文档修订检查点

- 2026-10-04用户改为单Agent逐步验收，已同步AGENTS.md/规格；每个执行步骤附稳定编号、验收动作、通过条件及证据，公共G01–G05门槛按Task实例记录。
- 采用结构性重写，保留Task13–18和原有图片/ASR/对比/离线约定；Task15分为11个可单独验收子任务，O1–O9全部有规格、写集、依赖、场景和退出条件。
- 删除原Task15里的启动/R8/资源压缩/Profiles实施项，只在规格第10节列后续；benchmark是测量设施，两者不能混淆。
- 聊天仍四类ViewType及原Figma外观；新增长会话最小Spring恢复契约，避免删SavedState正文后失去历史。不新增私人聊天Room或上拉分页UI。
- 本轮仅修改AGENTS.md及两份规格/计划Markdown，不修改Android/Spring/Agent代码、构建配置、数据、设备或旧验收报告；不stage/commit。
- 历史188项/2失败、190项/0失败和首次命令错误保持，不能算新实现通过；此前提前聊天修改的逐项回滚事实保持。
- 当前所有实施/验收勾选保持空白，等待明确编码授权；本轮文档自检只检查覆盖、引用及范围一致性，不称产品验收通过。


## 2026-10-06 Task18 最终适用执行检查点

按本计划顺序继续完成全部当前可执行工作，原验收动作/通过条件不变。手机源码提交 `6945d1a1f6cbef6e351b15a3adbe52032cf642b6`（十二项，树 `beaa37a79602da7145b15d1bb3020484006a3f2e`），Agent源码提交 `4e87ced0f3aedf2de055a6511e605abeed129d4a`（五项，树 `7bfa97cc1035b210c902cc5a00c1468aac62b9a6`）。最终报告见[Task18按步骤验收](../../verification/2026-10-03-task18-step-acceptance.md)，[交付摘要](../../verification/task18-implementation-summary.json)及[319/9项来源索引](../../verification/task18-delivery-source-index.json)。

最终Agent575项：555通过/20历史在线跳过/0失败错误；Spring193项在完全相同backend输入上通过并核对实际运行字节；Android r10精确树353项非ASR/lint0错误、709警告；最终r14仅变化Maestro故障恢复流程，构建输入完全相同并有效复用。最新APK十二阶段分段续验、r16连续故障恢复与r19实际188历史补验、旧缓存流程、Room四项/非空公开白名单、当前30张图片HTTP/解码/实体映射通过，全部正式截图由主Agent实际亲阅。首次失败、指定红测、修复、当前复验与有效复用均保留；仅18-S02、18-S06满足原完整条件，已在报告之后勾选。

其余步骤的适用自动部分均已执行并记录，原条件中的人工ASR/模型再分发许可/固定arm64真机三批正式性能仍未满足，Task18整体保持未完成。用户要求ASR只实现不验证，本轮无录音/推理/语音流程。实现来源完整不等于人工或性能验收通过；不把x86_64功能场景当正式20%提升/5%退化门槛。临时访问日志撤销，网络/代理/当前五项服务和实际设备HTTP恢复；未启动旧端口服务、未支付/退款/核销、未改原3306或卷。原手机三项暂存、私人修改、未来导航和根仓既有dirty均保留。
