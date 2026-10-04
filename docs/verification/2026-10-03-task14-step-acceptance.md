# Task14：redBook 离线 ASR 实施与按步骤验收记录

执行依据：[2026-10-03-fandazi-advanced-features-implementation.md](../superpowers/plans/2026-10-03-fandazi-advanced-features-implementation.md) 第4节；预期以对应规格第5节冻结，不以实现修改标准。

## 开工检查点

- 2026-10-04，Task13 已闭合后顺序进入 Task14。手机前置提交 `614cad8cb68298a3370aa36a1f88abdca70074d9`；Agent 仓前置提交 `2807fc76954b10935e476a76f99b3ed0fe469ee4`。
- 主 Agent 同时负责开发、自测、验收与精确提交；不派独立验收 Agent。
- 手机原有暂存5项保持原样：`MainActivity.kt`、`SessionTokenInvalidationTest.kt`、原登录失效报告及两个 Maestro 登录失效流程。两仓其余原 dirty 继续排除，Task14 不采用全仓暂存。
- 本任务范围：独立录音器、输入策略、识别器、语音输入 ViewModel、正式聊天输入栏、必要权限/文案/构建依赖，以及本任务测试和来源清单。共享依赖为已有聊天 ViewModel、会话仓库和正式 Fragment；旧 AgentSheet 与后续 RecyclerView 不提前改造。
- 用户本轮要求 ASR 只实施、不验证。现场录音、模型推理、单测、Maestro、30条音频和真机性能均未运行；实现与可构建性不能替代这些验收结论。后续仍按计划继续 Task15.0。

## 步骤状态

| 步骤 | 状态 | 实际结果与证据 | 未满足项 |
|---|---|---|---|
| 14-S01 | 来源核对完成，许可未闭合 | 2026-10-04 重算5项来源摘要；与规格四项一致，录音源码摘要沿用 `0C79A7C5BF7207EB6021A089405332366630C3630540B0F2EEE16762AD295ABD`。AAR 4个ABI各4个JNI库，Manifest minSdk21兼容应用minSdk26。私有证据 `.runtime/advanced/task14-stage/source-hashes.json`、`aar-jni.json`；PowerShell命令退出0。 | 原模型再分发许可未有直接依据；不勾步骤通过 |
| 14-S02 | 通过（设计确认） | 同一 Figma 文件 `FxsWKGs10z7BL1MhFAOqFN`、AI助手页 `6:8` 新增 UI-14A–I，入口 `207:2`；录音 `207:50`、识别 `207:106`、成功 `207:160`、合并 `207:209`、失败 `207:269`、申请权限 `207:325`、永久拒权 `207:382`、游客 `207:439`。2026-10-04用户对异步问题明确答复“确认，按当前界面继续接入（推荐）”，之后才准备并写入正式XML。游客图移除示例聊天、沿用已有真实登录门槛；草稿/说明截图已检查。 | 无；此结论仅为Figma设计确认，不是ASR设备/UI验收通过 |
| 14-S03 | 测试已建立，未运行 | 新增AsrInputPolicyTest与AgentVoiceInputViewModelTest，覆盖缓存签发/外部路径、取消迟到、账号与凭据切换、草稿保留/追加/替换、编辑和30秒状态上限。测试源码已编译，未执行。 | 用户要求不验证，红/绿业务断言尚无运行证据，不勾通过 |
| 14-S04 | 本机迁移及隔离编译完成 | 固定AAR/model/token已由Import-RedBookAsr.ps1逐项核对source→target后复制，保留双层目录和4个ABI。新增noCompress onnx/txt、本地AAR及runner1.6.2/ext-junit1.2.1；未加Hilt/Compose/消息依赖。私有APK模型/token hash与来源相同且均未压缩，含全部16个JNI库，证据packaging-checks-r3.json。 | 模型许可不闭合；本步骤未作设备验收，不勾整体来源通过 |
| 14-S05 | 识别实现已编译，未推理验证 | SherpaOnnxSpeechRecognizer沿用解码、声道平均、线性重采样、CPU2线程/16k/80维/greedy；串行锁涵盖初始化/推理/关闭，取消检查和finally清理，无网络入口或正文/路径日志。SherpaOfflineRecognitionTest设备入口仅编译。 | 无真实模型推理/格式/释放计数实测，不勾通过 |
| 14-S06 | 录音实现已编译，未设备验证 | LocalAudioRecorder沿用MIC/MPEG4/AAC/44100Hz/96000bps，30秒系统上限；串行设备生命周期、本轮缓存清理。状态机以轮号保护旧清理不能停止新轮。 | 无现场时长/异常/取消/后台证据，不勾通过 |
| 14-S07 | 正式页面已接入并隔离编译，待人工验证 | 用户确认后接入AgentVoiceInputController、Fragment权限launcher、录音/识别状态面板、麦克风、草稿弹窗及中文资源；快捷发送同时核对活动语音状态。独立ViewModel保存当前归属和文字草稿，账号与凭据变化作废旧轮；离页/后台取消，权限迟到不启动旧页面录音。长草稿弹窗限制滚动视口而非截断正文。精确拟提交树应用及测试入口编译退出0。 | 功能/UI/权限/现场识别仍待人工验证，不勾功能通过 |
| 14-S08–S10 | 待人工验收 | 用户明确本轮不验证 ASR，未运行 | 音频/录音/离线/负面场景/真机性能均未通过 |
| 14-S11 | 实现快照已提交，整体验收未通过 | 按用户“ASR只实施、不验证且继续下一任务”的特批，提交`35d555a51221629ae17b9da14d16bce48b376d67`，24项精确源码树`cf0035ac06ff5983ae680b0b10af702fbcf786bd`；模型/token从已授权固定来源导入私有构建，不入公开提交。其他5项原暂存逐blob保留。 | 许可、ASR运行/真机指标仍未闭合，不勾该验收步骤或Task14整体；后续以已构建实现作前置 |

## 结论

Task14计划内产品实现及正式入口已迁移、精确提交和隔离编译；设计确认有用户答复。源码可构建性通过，需求符合性/代码质量仅有源码核对，实际运行与性能均未验收，Task14整体仍未通过。按用户特批继续Task15.0，不以ASR待人工验收停止整份计划。

## 隔离构建记录

- 快照：从手机前置提交`614cad8cb68298a3370aa36a1f88abdca70074d9`导出，再仅叠加`core-file-list.txt`列出的14项本任务文件及用户固定资产；没有带入其他原dirty。私有目录`.runtime/advanced/task14-stage/candidate-core/`。
- 命令：`gradlew.bat assembleDebug compileDebugUnitTestKotlin assembleDebugAndroidTest -PdebugApiBaseUrl=http://10.0.2.2:18080/api/ --max-workers=1`。仅编译，不执行单测、instrumentation或Maestro，不作ASR功能验证。
- 首次r1退出1：`LocalAudioRecorder.cancel`表达式返回被推断为Result，不符合接口Unit。修复为显式Unit后r2退出0；增加账号凭据与录音轮号防护后r3退出0。首次失败与修复输出保留于`build-core-r1.log`、`build-core-r2.log`、`build-core-r3.log`。
- r3工作树与隔离快照的14项SHA逐一相同，证据`core-version-r3.json`。首次摘要审计命令误将另一属性名当字符串比较，退出1且误报14项差异；改为逐对象两属性比较后退出0、实际差异0，原摘要保留`core-artifact-r3-initial.json`，不是源码变更也不替代构建。
- r3私有APK为237,926,473字节、SHA256=`58674269FB6B73C20575BB869F87DCA898183DD2641625B1A5CF498CE2DB3E3F`；资源清单`core-apk-resources-r3.json`含模型/token及4个ABI共16个JNI库。APK未安装，缺少正式语音入口，不作为最终交付APK；大小只来自实际构建文件，不是性能达标或模型许可结论。
- 原5项手机暂存清单保持原样，Task14未提交；模型/token未纳入Git发布。

以上core阶段是历史检查点，正式页面提交以本节最终记录为准：

- 完整工作快照`candidate-full`首次编译退出0；添加资源摘要门槛后`build-full-r2.log`退出1，原因是Gradle的java扩展遮蔽java包名；显式导入MessageDigest后r3退出0，首次错误保留。
- 精确24项拟提交树归档到`candidate-submit`，再执行版本化`Import-RedBookAsr.ps1 -IncludeLocalModel`导入两个固定许可待核实资产；AAR重复复制摘要相同，没有替换已冻结源码。门槛检查资源存在及SHA，缺模型时明确失败，禁止静默交付只有按钮的APK。
- 对该树再次执行上述编译命令，`build-submit-r1.log`退出0、72个任务完成。没有执行ASR单测、推理、Maestro或现场录音，没有安装该APK。最终APK摘要/大小与精确提交见[安全实现摘要](advanced-asr/task14-implementation-summary.json)，路径清单见[24项提交清单](advanced-asr/task14-submit-file-list.txt)。
- 本次提交仅为用户特批的实现快照，不是14-S08–S11验收通过。模型许可和人工录音/ASR/性能遗留继续保留。
