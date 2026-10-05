# 饭搭子进阶实施与验收索引

日期：2026-10-04。执行者：主 Agent。状态：Task13按步骤验收、隔离构建及精确源码提交完成；已顺序进入原2026-10-03进阶计划第4节Task14，用户确认UI-14A–I后已接入正式聊天输入页，24项实现提交35d555a，精确隔离应用/测试入口编译通过；ASR验收按用户要求未运行，Task15.0测量设施13项精确提交0ab7ca3、隔离源码构建和S01–S04通过，正式真机/全指标受阻；Task15.1五步已通过并精确提交bb34ad5，Task15.2六步通过，83项非ASR测试、最终APK三场景和精确提交eb07d9c已闭合；Task15.3实现/线程/源码与真实只读验收通过，手机提交1531816，39非ASR及最终APK通过；Task15.4公开缓存/缩略图/局部图片刷新实现和源码验收通过，手机提交40a2e53，37非ASR、真实Glide及最终同APK五UI阶段通过，S01–S04通过而S05正式性能仍受阻；现顺序进入Task15.5；Task14和Task15.0整体验收仍未通过，后续尚无完成结论。

## 用户指令与执行边界

- 用户先要求按整体实施计划逐项执行；2026-10-04 又明确要求 ASR 本轮只实施、不验证，次日由用户人工验证。
- ASR 的录音、识别、模拟器、真机、指标、Maestro 与 Figma 对照均不得凭代码阅读判为通过。相关步骤在人工实测前保持“待人工验收”，任务整体不得勾选完成。原验收标准不变。
- 用户本轮更新的 AGENTS.md 要求单 Agent 按步骤验收；手机仓旧版 AGENTS.md 仍写独立验收 Agent，以用户最新直接指令为准。不另派验收 Agent。
- 用户再次明确授权补齐演示套餐组成，并要求 ASR 实施后即使人工验收未完成也继续下一任务。已在正式规格/计划中记录范围：组成只作按公开 UUID 的演示照片审核依据，不修改会影响既有订单/券展示的套餐 `description`；ASR 未验收的步骤继续保持未通过，后续任务不冒称 Task14 闭合。
- 图片、性能、对比、离线等任务继续遵守计划内各自的逐步验收；原有两仓未提交改动不自动纳入本轮。

## 开工快照

| 项目 | 当前事实 | 结论 |
|---|---|---|
| 新 Agent 仓 | `D:/project/-Demo-master`；规格、计划、AGENTS.md 有既有未提交改动，另有测试临时文件及本地数据库改动 | 须按精确清单区分任务增量；未完成拟提交树闭合 |
| 手机仓 | `C:/Users/caid0/Documents/ChatGPT/手机agent/.worktrees/fandazi-ai`，短路径 `C:/fdz-build`；HEAD `87fabd12af7e02a6ea905430312541aa7711417a`，分支 `feature/fandazi-ai`；约131项已跟踪文件有原工作树改动 | 不覆盖、不全仓暂存；来源清单尚待逐项核对 |
| ASR 来源 | `D:/project/redBook` 有 `SherpaOnnxSpeechRecognizer.kt`、录音流程、Sherpa AAR及Paraformer INT8模型 | 仅确认文件存在；hash、许可、ABI及迁移正确性尚未验收 |
| 设备与服务 | 尚未作本轮固定 | PRE-S05 待执行；ASR 设备验证按用户指令延期 |

## 步骤状态

| 步骤 | 状态 | 实际动作与证据 | 未满足条件 |
|---|---|---|---|
| PRE-S01 | 通过 | G：核对本会话“按计划文档挨个执行”和“记住按这个计划文档进行完毕”两次明确编码指令；规格SHA256=`025C9231564D14F766EB1CC93E188A5FEC11528FF32762018AE69E7A69DA825A`，执行前计划SHA256=`2C5816D614C21A6117BC267B82BBC924D8285ECAEDDFEBFB0DA225BD30A58799`。只读核对，无命令退出码；结果为明确授权本计划实施。 | 无；本步只确认编码授权，不代表后续资源/设计门槛通过 |
| PRE-S02 | 通过（旧dirty来源待逐文件追溯） | G：`git rev-parse`、两仓 `git status --porcelain=v1 --untracked-files=all` 退出码均为0；两仓根 `AGENTS.md` 已读，目标子目录未发现额外AGENTS。新Agent仓HEAD=`bedfdb7309aec9e2fb32622c745426b9be0a9661`，分支=`codex/group-buying-protocol-service`，git目录=`.git`；手机仓HEAD=`87fabd12af7e02a6ea905430312541aa7711417a`，分支=`feature/fandazi-ai`，git目录=`.../.git/worktrees/fandazi-ai`。私有状态快照`.runtime/advanced/preflight/agent-status.txt` SHA256=`98F6A47900434BB030DF504551662DD76111165099723E4B98BE08862494AA21`、`phone-status.txt` SHA256=`D34045EB4F1DDB0E07FEA51EFFDC6606A63D3DC246A2024B13B6C198409FCF29`；分别90和1207行（手机9项暂存、122项未暂存、1076项未跟踪）。Figma文件`FxsWKGs10z7BL1MhFAOqFN`的`UI-15A`节点`56:2`已从连接器读到；已确认128状态索引`active-states.json`查询日期`2026-10-03`、SHA256=`6D16C5103DD943AF343A26863007975C03FE10222872317D4E3E45BD73BD9032`，作为本轮现有UI视觉版本。 | 手机目录实体与`ImageLoader.kt`等目标文件已有前轮dirty，不能视为本Task增量；原作者/逐文件历史未全可追，只能据开工快照归为“本轮前已有”，后续每Task需按目标文件逐项比较并排除无关改动。Figma连接器未返回独立revision号，新增状态仍待确认。 |
| PRE-S03 | 通过 | C：从手机仓提交`87fabd12af7e02a6ea905430312541aa7711417a`执行`git archive`导出仅`android-app`至私有`phone-head-android.zip`（SHA256=`1848542810777FD5AA640B68F9EDADA47B9D5201DF6ADAB6061E6AA496AA7E37`），在隔离目录运行`gradlew.bat testDebugUnitTest`与`assembleDebug`，最终退出码均为0；35套件、180测试、0失败/错误/跳过，APK 12,787,322字节、SHA256=`F0353C70C9C82E524068FC70F8551A09F7AFE8561CCEF95D544809DD2DD50884`。手机工作树状态前后SHA256均为`D34045EB4F1DDB0E07FEA51EFFDC6606A63D3DC246A2024B13B6C198409FCF29`。首次命令因沙箱阻止Gradle下载退出1，第二次因隔离目录缺SDK位置退出1；分别设置已有`GRADLE_USER_HOME`与`ANDROID_HOME`后成功，两次环境错误未算测试失败。 | HEAD基线无需拷入原dirty；后续任务若引用未提交依赖须逐项追溯。既有编译警告单列，不宣称零警告。 |
| PRE-S04 | 通过 | A+C+G：历史`.runtime/asr-baseline.log`因PowerShell参数被Gradle误读为任务`.proxyHost=`而未执行测试；`.runtime/asr-baseline-r2.log`在旧dirty版188测试中有`AgentSessionExpiryTest`两项401断言失败；后续`.runtime/chat-rv-baseline-r2.log`显示另一dirty版构建成功，但不能替代当前证据。本轮从旧提交HEAD+仅新增该测试的隔离快照运行`gradlew.bat :app:testDebugUnitTest --tests '*AgentSessionExpiryTest'`，退出1，4例中仅`message401InvalidatesApplicationSession`和`stream401InvalidatesApplicationSession`按预期失败。再将旧暂存的`FandaziApplication.kt`、`AgentRepository.kt`、`SessionRepository.kt`三文件精确加入另一隔离快照，4例全部通过、退出0；完整`testDebugUnitTest assembleDebug`退出0，36套件/184测试/0失败/0错误/0跳过，APK SHA256=`090262379A995780D7C2EC109FB552359899999D140E0B39AF5EF08097610767`。四文件在工作树、暂存区与隔离树Git blob完全一致，`git diff --cached --check`退出0；仅这四文件提交`99025248fa9247b74b643db26ad47932681835c4`，其他旧暂存仍保留。 | 两项历史业务失败已归因并由本轮隔离复现/修复复验；首次命令错误保留为环境错误，不计业务失败。 |
| PRE-S05 | 通过 | G：只读 `adb devices -l`、`getprop`、`dumpsys display`、`df -h /data`、SDK目录、Java版本、磁盘、Docker端口/数据库名及无代理 HTTP 健康检查。设备只有 `emulator-5554`（Android 16 / API 36、1080×2400、60 Hz）；模拟器 `/data` 尚余 753 MiB，C/D 盘分别约 55.6/19.0 GB；Java 17.0.17，已安装 Android 30/31/34/35/36。现有容器 `fandazi-t12-spring-1` 在 127.0.0.1:18080、业务库在 13307 且数据库名 `fandazi_groupbuy_integration`；Agent 在 18091、Agent 库在 13308 且数据库名 `dianping_intent`。`GET /api/stores/cities` 与 Agent 健康入口均为 HTTP 200。上述最终检查退出码均 0，未访问独立 3306 或打印凭证。 | 只有 x86_64 模拟器，arm64 真机与真实设备性能条件仍待补；模拟器剩余空间可能影响后续大模型 APK 安装。第一次 Java/SDK 组合命令因当前 PATH 不含 Java 且 SDK 读取被沙箱拦截退出 1，改为明确 Java 路径并获准只读 SDK 后复查成功，未将命令错误计为功能失败。 |
| PRE-S06 | 受阻，已完成来源初查 | G：确认 Unsplash 与 Commons 官方许可规则并建立[逐图候选审查](advanced-images/candidate-review.md)；重算 redBook AAR、模型、tokens、识别源码四项 SHA，与规格5.1一致，录音源码 `ChatDetailViewModel.kt` SHA256=`0C79A7C5BF7207EB6021A089405332366630C3630540B0F2EEE16762AD295ABD`；AAR 内含 arm64-v8a、armeabi-v7a、x86、x86_64 各四个 JNI `.so`。只有 x86_64 模拟器，未检测到 arm64 真机。追加只读查询原模型 [ModelScope 官方元数据](https://www.modelscope.cn/models/crazyant/speech_paraformer_asr_nat-zh-cn-16k-common-vocab8358-onnx/summary)：`License`、`LicenseName`、`LicenseLink` 均为空；[Sherpa 模型卡](https://huggingface.co/csukuangfj/sherpa-onnx-paraformer-zh-small-2024-03-09)也未声明模型许可，不能以相似模型的 Apache 许可代替。 | 图片尚非全实体审定与项目托管；AAR 的 Sherpa-ONNX v1.12.39 源仓 Apache-2.0 许可已查，但模型再分发许可没有直接证据；30条授权录音集、arm64 真机及新增 Figma 录音/对比/离线状态确认均缺。用户已收到异步澄清问题；本步不勾选。 |
| PRE-S07 | 进行中，未通过 | G：只读核对 Android 构建参数、当前 39 家权威门店/38 家公开门店及 `agent_messages` 0 行，整理[性能场景控制草稿](advanced-performance/preflight-controls.md)；该草稿锁定应采集的输入、指标和版本比较口径，未作性能实测。相关只读命令退出码 0。 | arm64 真机、50/200 条合成聊天、100/500 条目录夹具、SavedState 实际字节和预算尚无；采样变量未完全冻结，不勾选。 |
| 13-S01 | 通过 | H：手机仓新增只读 `scripts/Audit-CatalogImages.py`，在 13307 与 18080 运行退出0；数据库/公开投影差异0。完整数值、文件 SHA 与首次环境错误见[Task13按步骤报告](2026-10-03-task13-step-acceptance.md)及[安全摘要](advanced-images/manifest-summary.json)。 | 内容错配候选尚须逐图确认；不代表13-S02或Task13通过 |
| 13-S02–S10 | 通过 | 120菜品、129活动套餐及15张授权真图逐实体审核；30派生图HTTP/解码/SHA通过；249图片字段隔离应用、幂等、恢复且交易字段不变。拟提交树`020ec2c1b1c718fcb7d9bb41b24c46b7dcf1fdb8`隔离Android187单测、lint无错误、后端10定向测试及映射5场景通过；对应APK完整Maestro退出0。手机提交`614cad8cb68298a3370aa36a1f88abdca70074d9`、本仓契约提交`bd15f0f7b5a6fc201b63e4136d93e5ae961d5edb`；详见[Task13报告](2026-10-03-task13-step-acceptance.md)。 | 聊天既有紧凑缩略图与15E整体布局差异留Task15；本Task不宣称性能收益。ASR未实施，不影响本Task餐图通过 |
| 14-S01–S11 | 实现已提交；14-S02设计确认通过，运行验收待人工 | 用户2026-10-04确认UI-14A–I后接入正式Fragment/XML；实现提交`35d555a51221629ae17b9da14d16bce48b376d67`，24项源码树`cf0035ac06ff5983ae680b0b10af702fbcf786bd`精确隔离编译退出0。未运行ASR单测/推理/设备流程。详见[Task14记录](2026-10-03-task14-step-acceptance.md)及[安全实现摘要](advanced-asr/task14-implementation-summary.json)。 | 来源许可与人工验证仍未闭合，不勾选Task14整体；按用户特批继续Task15.0 |

| 15.0-S01–S06 | S01–S04通过；设施已提交，正式性能受阻 | 13项手机提交`0ab7ca31ef287f3f813b2452d494ca0bac869238`、树`a1c1e50ce69e28b360ea986bbf1ddf2079517f36`；精确隔离167构建任务通过，定向JUnit1项、夹具3项和Maestro通过。真实50/200消息状态及最终同APK三批各10次启动已测；详见[逐步报告](advanced-performance/task15-0-step-acceptance.md)。 | 无arm64真机，部分场景/指标缺，S05/S06正式整体验收保持未勾；按规格6.12继续15.1，不把17/1000事件交付称可靠性通过 |

| 15.1-S01–S05 | 通过 | 手机提交`bb34ad5a6733c3c7dc3648ab7da1c7083f70c426`、树`9bb4bc9b8faab52a10c5e400ae8fa46c47274b94`；真实有界饱和1000条完整有序，65非ASR测试、6设备阶段、同APK精确树隔离构建通过；详见[报告](advanced-performance/task15-1-step-acceptance.md)。 | 可靠性不宣称性能收益；ASR人工/许可及正式真机测量待办继续保持，进入15.2 |

| 15.2-S01–S06 | 通过 | 手机提交`eb07d9ccba0c3bf6d7d24d37ed7716f4f74b034d`、树`4409b7cebe17a3d82d081becf27d5f03d1e0930f`；隔离构建退出0，83非ASR测试及筛选/详情/聊天实际Call取消通过，修正统计后前后0订单/0券，原五暂存与日志保留；详见[报告](advanced-performance/task15-2-step-acceptance.md)及[源码/命令结果摘要](advanced-performance/task15-2-implementation-summary.json)，私有证据`.runtime/advanced/task15-2-stage/`。 | 可靠性通过不代表真机性能达标，ASR人工及许可仍未验收；立即进入15.3 |

| 15.3-S01–S04 | 实现/可靠性与源码通过，正式真机性能受阻 | 提交`1531816aba3937088edc689b88debde0329b480f`、树`b2aad8249b8ef8b6cc24795d9c7fde8a9fccf484`；隔离87任务退出0，39非ASR、最终APK两段只读UI及21解析区间非主线程通过，前后1订单/3券不变。动作/退出码/源码摘要与私有证据`.runtime/advanced/task15-3-stage/`详见[报告](advanced-performance/task15-3-step-acceptance.md)和[安全摘要](advanced-performance/task15-3-implementation-summary.json)。 | 模拟器单批数据只参考，不冒称正式三批/arm64或20%性能目标；继续15.4 |

| 15.4-S01–S05 | S01–S04通过；实现/源码已提交，正式真机性能受阻 | 25项提交`40a2e53faab73fa4b7893db40f5e2b0a03daaf79`，树`3924227c0c087af262ab661f601669622fc9f610`；精确87任务、37非ASR、真实Glide与最新APK五UI阶段通过，目录及本人订单前后不变；详见[报告](advanced-performance/task15-4-step-acceptance.md)和[安全摘要](advanced-performance/task15-4-implementation-summary.json)，私有证据`.runtime/advanced/task15-4-stage/`。 | 正式arm64/三批未测，S05保持未勾，按规格6.12继续15.5；ASR仍未运行 |

本索引只记录当前实际结果，不代替各 Task 的逐步验收报告。后续证据记录须包含冻结版本、命令/动作、退出码、实际结果与脱敏路径。

## 当前必须澄清的外部事实

1. **演示套餐组成：** 用户已授权补齐。13-S02 将按[新增规格](../superpowers/specs/2026-10-03-fandazi-advanced-features-design.md)建立版本化、逐公开 UUID 的审核组成，并据此选真实照片；历史订单/券实时读取当前套餐 `description`，故原字段仍不改。原[缺口清单](advanced-images/candidate-review.md)保留为授权前事实，不再作为停工理由。
2. **新增 UI 设计：** 既有聊天 UI 有确认版，录音UI-14A–I已获用户明确确认并接入；套餐对比和弱网离线新增状态仍待对应Figma确认。产品 XML 和逐屏验收需对应确认设计，不能从计划文字虚构已批准的视觉细节。
3. **真机与录音：** 当前只有 x86_64 模拟器；至少一台 arm64 真机、30 条经授权的固定中文音频和用户次日人工录音验证尚未到位。用户已明确本轮 ASR 只实施、不验证，相关验收步骤不得提前勾选。
4. **ASR 模型许可：** 原模型官方元数据的三个许可字段为空。现有本地模型可做受控迁移准备，但当前没有可审计的再分发许可结论；不能以 Sherpa AAR 或相似 Paraformer 模型的 Apache 许可替代原模型许可。

以上各项不改变规格或计划原通过条件。未通过门槛及步骤保持未勾选；用户补充事实后继续沿 Task13→Task14→Task15 的顺序执行。

## 顺序偏差与纠正

2026-10-04 在 PRE 和 Task13 尚未完成时，主 Agent 错误地提前着手 Task14：只向手机工作区新增了 `core/speech/AsrInputPolicy.kt`，并在本仓私有 `.runtime/advanced/asr-stage/` 生成八份临时草稿。未修改正式聊天页、构建配置、模型或数据库，也未运行 ASR 验收。用户指出顺序偏差后，已先核对该手机文件与本轮草稿的 SHA256 完全一致，再仅删除该文件、其空目录及八份本轮临时草稿；其他原有未提交改动保持原样。Task14 回到“未开始实施、待顺序进入”状态；下一步从 PRE 未完成步骤继续，Task13 完成后才进入 Task14。ASR 次日人工验收的用户安排不变。

| 15.5-S01–S09 | 通过 | 32项手机提交`c1ce35cf2b747f1d9924b631e624e033b4dfc7e9`、树`2e7f9ffa2606ecad5ad0bfa93b5511f48a67cad7`；58非ASR/33Spring、2设备及最新APK九UI阶段/四次真实进程死亡，完整50/200历史、薄Bundle、权限/旧确认/迟到trace/进度归属通过；详见[报告](advanced-performance/task15-5-step-acceptance.md)与[安全摘要](advanced-performance/task15-5-implementation-summary.json)，安全证据`.runtime/advanced/task15-5-stage/`。 | 正式arm64三批与ASR人工/许可未测；不宣称全计划通过，立即进入15.6 |

| 15.6-S01–S10 | 通过（ASR人工豁免单列） | 手机`8f4b65487c7576e6bd589e789768e1f6d4c71c9b`、树`66a824f700835d11a04c29ecfcae1fafdc1bce78`；20套110非ASR、4设备、真实卡片详情及九恢复阶段同APK通过，逐屏已确认Figma、按四类复用/完整文字payload/滚动和账号核对；详见[报告](advanced-performance/task15-6-step-acceptance.md)与[安全摘要](advanced-performance/task15-6-implementation-summary.json)，证据`.runtime/advanced/task15-6-stage/`。 | 正式arm64三批、ASR人工/许可仍待办，立即进入15.7 |

## Task15.7 业务长列表闭合

手机`87ec869f156597b1002c1ca8cbb58e3c9fb0342f`、树`283cd24058755fd50e62a0d0b0b475d2c242abf0`，35项。六步、42非ASR、18后端、六类18规模/真实Glide和15 UI阶段通过；实际进程恢复及新演示付款/售后/账号资格已核对。详见[按步骤报告](advanced-performance/task15-7-step-acceptance.md)与[安全摘要](advanced-performance/task15-7-implementation-summary.json)。正式真机收益及ASR人工待办保持，立即15.8。

## Task15.8 顶层导航适用实现闭合

手机`9fd242b9a6a32ff4033feb9b123422138cf3787d`、树`8e2b3d0b73334bc2cad409de5ab09b72375bfd06`，13项。48非ASR、最新设备20轮及真实Maestro20轮、查询/锚点/实时资格/401/账号/模拟支付返回通过。详见[按步骤报告](advanced-performance/task15-8-step-acceptance.md)和[安全摘要](advanced-performance/task15-8-implementation-summary.json)。原两项认证依赖明确吸收，其他三项原暂存及ApiClient保持。正式真机收益未运行，ASR未验证，立即15.9。

## Task15.9 详情分阶段与门店调度闭合

手机`7fa7478c41472c863b4faf9ddcdaae5f5723bc10`、树`ebf2a13a7ee203ba98e8be2a2f09926dc7baa8f1`，精确15项。58非ASR、最新设备2方法、Maestro12状态阶段及实际报价/取消/模拟购买恰1单通过，15实际截图亲核。可信首屏171ms/完整入口3243ms为固定HTTP延迟单次模拟器观察，正式真机未测；ASR未验证。原三项暂存/诊断保持。见[按步骤报告](advanced-performance/task15-9-step-acceptance.md)与[安全摘要](advanced-performance/task15-9-implementation-summary.json)，立即15.10。

## Task15.10 九项组合和正式性能分列

手机`027c1e94e497d7c5c1e0d093f7916fafc71ec133`、树`fc30129e7c19e9b164ed9d7a374780493622faed`，六项精确增量。296非ASR、六段组合/11截图、三批宏15方法、局部27方法及精确构建通过。正式arm64及完整指标受阻，初始样本不足/噪声明确，不勾Task15整体或未闭合步骤；ASR未运行。见[六步报告](advanced-performance/task15-10-step-acceptance.md)与[安全摘要](advanced-performance/task15-10-implementation-summary.json)，顺序继续Task16。

## Task16 开发检查点：界面待确认

手机仍以前置027c1e9、Agent仍以cb23081为基线，原三项暂存/两项dirty字节保持。非UI候选315项Android（非ASR）、192项后端、86项Agent回归通过，真实V19/可信ID/改价下架/在线只读比较通过，0报价/订单副作用。UI-16A–J及UI-17A–K设计已完成主Agent实际截图复核，用户确认尚未收到；没有新增XML、Task16完整APK或Task17产品代码。各步骤未勾、最终冻结与精确提交未执行。见[Task16阶段记录](2026-10-03-task16-step-acceptance.md)及[精确开发检查点](task16-development-checkpoint.json)。ASR及正式真机性能保持未验证/受阻。

## Task16 正式按步骤闭合

2026-10-05正式闭合：16-S01–S08全部按步骤验收通过。手机54项`17d9ce7ee0f24edcc2a7ecbcb8bb7c86764ffda1`、Agent6项`cfefe2d8f68d298e7a1612fc4cb78ff4bed7a007`；318非ASR/192后端/88Agent、19正式Maestro阶段与30亲阅截图、真实改价/下架/只读AI及显式1新单模拟付款/返回通过。首次失败/退出冻结/修复/r2新归档及证据复用理由见[报告](2026-10-03-task16-step-acceptance.md)和[安全摘要](task16-implementation-summary.json)。原三项暂存/两项dirty及未来导航保持；UI17已确认，立即继续Task17→Task18；ASR与正式真机性能未验证/受阻不改事实。
