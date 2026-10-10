# B2 十三类意图双仓集成验收报告

日期：2026-10-10。阶段：用户本轮明确回复“同意合入”后，双仓已合入各自 master，合并后回归通过；**本地 Git 合并完成，共享部署未切换**。本报告由同一主 Agent 按步骤记录，结论以本轮实际运行证据为准。

## 基线与来源

- Agent 仓分支 `codex/refactor-intent13-b2-integration`，目录 `D:/project/intent13-b2-agent`，创建时的 `master` 起点为 `2904033a364f7d3ead1cc223285b711647cf8801`。
- 手机/Spring 仓同名分支，目录 `D:/project/phone-agent/.worktrees/codex/intent13-b2-integration`，创建时的 `master` 起点为 `11e7c83bad711394e38da82cf03e77149209dfd9`。原主工作区和其他实验工作区未覆盖。
- B2 来源为旧验收快照的 243 文件清单；筛选与移植依据分别见两仓 `docs/verification/intent13-b2-master/*-source-selection.json`。未扩样模板版本 `group-buying-intent13-goals-v3`，SHA256 `EA2A2C0E00F2D7A41893A889D94BDE27A860A9175F843B42143F423D19299178`。
- 两仓精确提交树的内部协议 v2 文件 SHA256 均为 `C68BF77967199B088C632C8F6595E66730E5272A4DEAC5DD465898D1CC4162B0`；原实验工作区的 CRLF 来源字节 SHA 为 `52FCDDF9EE1C9B31A7D0E730E10C4D2CFFC9EA29A30D1DD792F4321E1221EB7A`。最新 master 的工具契约、退款中途问候和无定位推荐未回退。

## 需求与工程结果

| 范围 | 实际结果与证据 | 结论 |
|---|---|---|
| 十三类单标签与低置信度兜底 | 实际在线 13 条固定冒烟 12/13 正确，0 技术故障，11/13 调用重型兜底；详见 `docs/experiments/intent-routing-experiments.md` 的 `IR13-B2-MERGE`。 | 架构运行通过；分类准确率保留 B2 已知限制 |
| Agent 产品回归 | `python -m pytest tests -q --disable-warnings --tb=short --basetemp .runtime/intent13-b2-master/pytest-tmp-post-dag-fix`：退出码 0，610 通过、20 跳过；`compileall` 退出码 0。日志 `.runtime/intent13-b2-master/agent-pytest-post-dag-fix.log`。 | 通过；20 项依环境跳过不能计作通过 |
| 双服务实际链路 | 已实跑公开 Spring API 的问候/空订单、投诉确认、本人券退款确认、复合只读 4 项；新修复后追加复合退款＋投诉。 | 通过所列场景 |
| 复合写入修复 | 首次真实请求虽然分类为 `composite`，但 Planner 把 `prepare_refund`/`prepare_complaint` 标成需确认，执行器摘要出现 `KeyError` 并返回内部失败；原始失败见 `.runtime/intent13-b2-master/composite-write-probe*.log`。补回归测试后，校验器拒绝非高风险节点误标，提示词指定仅真实写入需要确认。重测先停在退款确认且无写结果，随后退款和投诉分别确认，各仅调用一次，最终 `COMPLETED`；合成业务库两类记录各 1 条。 | 阻塞已修复并复验 |
| 审计迁移与旧任务 | 独立 `dianping_intent` 库的可空迁移重复运行，旧审计行保留；合成旧 runId 被 v2 拒绝，跨用户访问为 403，检查点未被改写。旧实验库仍有 6 个未完成任务，因此没有将其切换给 v2。 | 隔离演练通过；共享部署切换待后续窗口 |
| Android 与 Spring | Maven 202 项通过、JAR 包含 v2 契约；Android 387 单测通过、lint/主 APK/测试 APK 构建通过；真实模拟器流程见手机仓报告。 | 本轮产品兼容通过 |

## Android 及真实 UI 覆盖

任务独占模拟器 `emulator-5560`、Spring `127.0.0.1:8080`、Agent `127.0.0.1:8091`、独立 Agent MySQL `13314` 和业务库 `fandazi_groupbuy_intent13_b2`。最终安装的精确快照 debug APK SHA256 `F591241599C608E06FEC8BE05FA405D63D5A5FCC4B5D12774750281E6FE72DB3`，配套测试 APK SHA256 `45281CC58E2A31A0605246201967CBC1B11BED47F38C8C1D3C3ADACCEA0547C5`。安装包来自手机集成分支，API 地址 `http://10.0.2.2:8080/api/`。

Maestro 已实际通过单目标、复合只读、退款取消、复合双写两次确认、故障展示、强停恢复和继续补槽、活动进度、无定位门店、退款中途问候、门店页签稳定等适用流程。复合双写截图位于 `C:/Users/caid0/.maestro/tests/2026-10-10_200148/intent13-b2-composite-write/takeScreenshot/`；退款与投诉分开确认，完成页展示真实后端待处理状态，数据库各新增 1 条，进度未滞留。最新 Figma `56:95`、`56:269` 与本轮截图逐屏核对，结构/导航/卡片可点击且无重叠；实际键盘状态、任务步数与固定设计稿不同，作为动态内容记录。

强停重进后同一登录身份恢复原会话，补充投诉类型继续追问内容；用户变更或登出不复用旧指针。首次恢复测试发现原 `SavedStateHandle` 无法跨进程维持会话，修复后 Android 单测与 Maestro 复验通过。详见手机仓报告与 `.runtime/intent13-b2-master/maestro-b2-recovery-final.log`。

## 耗时及边界

13 条在线分类冒烟平均 5852.6 ms，P50 5503.6 ms，P95 15001.4 ms，样本 13；这是模型层耗时，不是整轮 UI 时延，也不能与旧 360 条的 4.488 秒直接比较。Android 复合双写合成样本从 Spring `parsed` 到首个 `progress` 为约 133 ms，到第一张确认卡为约 31.8 秒；其中分类到 `intent_decided` 约 7.8 秒，其余主要为 Planner 和工具执行。该单样本只证明本环境可用，不构成 P95 性能达标结论。

B2 历史 337/360（93.61%）与本轮 `refund_after_sale → out_of_scope` 冒烟误判均如实保留。进一步提升复杂类精度、减少重型调用属于后续实验。本次并未实现通用历史压缩、指代消解、ASR 验收、核销或 arm64 真机性能。

## 失败与复验、遗留

- 首次 `pytest -q` 错收集了历史文档里的 `derive_test.py`，该脚本在导入时写缺失的 Android 目录；该命令退出码 2。限定 `tests` 后又因共享系统临时目录权限导致 37 个设置错误、573 通过；换本任务专用 `--basetemp` 后 610 通过、20 跳过。未修改历史文档脚本，也未把环境错误计作测试通过。
- Spring 重启第一次继承了 Agent 私有数据库凭据而失败；分离 PowerShell 环境后 Spring 业务库与 Agent 独立库均真实连接，完整恢复 Maestro 流程复验通过。
- 本轮完成的是本地代码和隔离运行验收。共享旧运行任务未清空，实际部署切换未做；精确拟提交树隔离构建、APK 例行清理及两仓产品提交已完成。共享部署仍有旧任务未清空，不在本轮擅自切换。

## 精确树隔离验收与步骤状态

- Agent 首次拟提交树 `82a334cd6b7fceaa00dac87f744eb6938e6ffaed` 在隔离快照中 609 通过、20 跳过、1 失败：v2 清单仍记录 CRLF 工作区摘要，而 Git 检出为 LF。改清单后重新冻结为树 `fc24ff8e861d242f07f18f728bea3ec660b1ad34`、快照提交 `18a3ad78b182c6f4a98cb128dbe493049a320193`；与手机快照同跑，Agent 610 通过、20 跳过，`compileall` 退出码 0。失败未被覆盖。
- 手机精确树 `d4207befef1cd386799b30ecd91750f870ca3a5d`、快照提交 `7a67cc738c6afa7617f9aed5179efbf874e34ed7`：Maven 202 测试 0 失败、package 通过；Android 387 单测 0 失败、lint 通过、双 APK 构建成功。隔离构建只复制两份 SHA 核验的本地 ASR 模型依赖，不纳入 Git。首次 Maven 调用因命令不在 PATH 没有实际运行，改固定路径后通过。
- 最终快照 APK 在 `emulator-5560` 重跑复合双写、强停恢复、复合只读均通过。复合写入对应新合成订单的退款申请与投诉工单各 1 条。复合只读首次选错已有 1 单的夹具，与固定“0 单”断言不符；改用原预设空订单夹具后通过，失败日志 `.runtime/intent13-b2-master/maestro-snapshot-composite-read.log` 保留。
- APK 清理前 D 盘可用 `65686257664` 字节，清理本任务开发工作树两份已替代包，共 `239286506` 字节，之后可用 `65925545984` 字节；工作树旧包余数 0。只保留隔离快照目录的最新主包与测试包各 1 份；其他任务目录里的 APK 未处理。日志、源码和截图保留。
- 十三类经 Spring 公共接口追加固定 12 个普通标签案例（每类 1 条；`composite` 已由独立真实链路覆盖）：11/12 标签符合冻结预期，退款状态被判 `out_of_scope`，0 技术异常、0 未确认写入；整轮平均 10748.3 ms、P50 10112.9 ms、P95 19753.3 ms。结果见忽略目录 `.runtime/intent13-b2-master/spring-thirteen-matrix.json`。该测量包含网关和业务流程，不等于纯分类时间；仅 12 条，不用于总体准确率估计。

| 步骤 | 当前结果 | 证据与未完成项 |
|---|---|---|
| MI-01 基线和来源 | 通过 | 两仓 master 起点、243 文件来源清单和 SHA 已核对。 |
| MI-02 Agent 集成 | 通过 | 单标签、低置信度、DAG、迁移/恢复、master 回归在 Agent 610 项中验证。 |
| MI-03 协议与 Spring | 通过 | v2 两仓同字节、Maven 202 项和实际双服务链路。 |
| MI-04 存量任务 | 隔离演练通过；共享切换未运行 | 旧任务拒绝、审计行保留及多次迁移已核；旧实验库 6 个未完成任务未擅自收尾。 |
| MI-05 Android | 通过 | 精确快照 387 单测、lint、两 APK；最终包实际安装。 |
| MI-06 真实 UI | 通过，保留 B2 分类限制 | 单/复合、双写确认取消、恢复、错误和 master 回归均跑；原十二类逐类 Android 截图、runId/traceId 和状态见 `android-label-matrix-summary.json`；实际断开本任务 Agent 后 UI 显示可重试错误、进度清除、无确认卡，恢复服务健康。 |
| MI-07 冻结与综合 | 通过本轮适用范围；性能结论有限 | 双仓精确树构建和最终 APK 主路径通过，12 条同设备耗时已实测；无预设 P95 门槛且样本小，不宣称性能达标或 arm64 真机结果。 |
| MI-08 精确提交/合并 | 双仓已合入；合并后回归通过 | 用户本轮明确同意；Agent 合并 `73ce5c6`，手机合并 `c4c3b16`。批准源为 Agent `81a0874`、手机 `55ea95a`，合并树逐字节一致；详情见本报告末尾。共享部署未切换。 |

## 十二类 Android 与故障补充验收

同一最终快照 APK 对固定留出集的十二个普通标签逐类新建会话，四个 Maestro 分组流程全部退出码 0，12 张截图逐条存在；后端 12 个 runId/traceId 均关联 `intent_decided` 和明确终态。11/12 标签符合冻结预期，售后退款状态仍为已接受的 `out_of_scope` 误判，无错误退款/投诉写入。 同一空订单合成账号的业务库复查为购买订单 0、退款申请 0、投诉工单 0。脱敏逐条证据 `docs/verification/intent13-b2-master/android-label-matrix-summary.json` 记录期望/实际标签、会话标识、截图与耗时。模拟器固定为 `emulator-5560`，已安装 APK SHA `F5912415...72DB3`；业务账号为空订单合成夹具，属于同机串行运行，缓存条件为实际联调状态，不能推成总体性能。

这 12 条 Spring 接收消息到首次进度平均 93.9 ms、P50 61.2 ms、P95 162.7 ms；到本轮终态平均 10032.4 ms、P50 10552.9 ms、P95 14587.3 ms（最近秩分位数）。模型外置 13 条与 Spring 12 条整轮数据另列，三个口径不能混算。本轮没有用户给定的性能阈值，故只报告实测，不判定 P95 达标。

额外在模拟器发送本人订单查询前仅停止本任务端口 8091 的 Agent 进程，Android 显示“Agent 服务暂不可用”和“暂时无法完成请求”，进度结束、无退款确认按钮；Maestro `intent13-b2-network-error.yaml` 退出码 0，截图 `C:/Users/caid0/.maestro/tests/2026-10-10_205326/intent13-b2-network-error/takeScreenshot/intent13-b2-network-error.png`。随后在 `finally` 恢复同一 Agent 源码与独立数据库，Agent `/internal/v2/health` 和 Spring `/api/stores` 均返回 200。半截流、旧版本、跨用户与过期确认的受控机制测试仍以 Python/Java 定向测试和隔离 API 演练为证据；不把自然网络故障计为发生过。

两仓产品提交相对已通过快照仅增加报告、计划和实验记录；新增五个 Maestro 验收脚本只驱动已经验证的 APK，不改变 Android/Spring 产品源码。本次合并前复核 Agent `master` 为 `2904033a`，手机为 `11e7c83`；合并后指针见下。可合入代码的工程阻塞为零；已接受的分类误差、旧共享任务未收尾导致的实际部署切换延期，以及小样本性能边界在本报告中保留。

## 五项验收结论

| 维度 | 本轮结论 |
|---|---|
| 需求符合性 | 十三类单标签、低置信度重型兜底、`composite` DAG、两次独立确认、旧历史只读和 Android 恢复符合本次范围；退款状态误分类按用户选定 B2 的已知限制记录。 |
| 代码质量 | Agent 精确树 610 通过/20 环境跳过，Spring 202 通过，Android 387 通过；`git diff --check` 无错误，跨仓契约原始字节一致，新增回归先失败后通过。未跟踪 ASR 模型资产、密钥和 APK 未入提交。 |
| 实际运行 | 双服务 2.0、本地 MySQL、模拟器 5560 真链路通过；十二类各有真实标签/终态/截图，复合双写各入库一次；断连时明确错误、清除进度，服务恢复 200。 |
| 源码可构建性 | Agent 快照树 `fc24ff8e` 测试及编译通过；手机快照树 `d4207bef` Maven package、Gradle lint 和双 APK 构建通过。最终分支相对快照仅增补文档和已运行 Maestro 脚本。 |
| 适用性能 | Android 十二条首次进度平均 93.9 ms、终态平均 10032.4 ms，P95 分别 162.7/14587.3 ms；样本和缓存条件有限，无预设达标阈值，不判定总体性能或 arm64 真机。 |

## 本次明确许可后的双仓 master 合并

用户在本会话明确回复“同意合入”。合并前再次检查，两仓 master 均未前进，Agent 主工作树无改动；手机主工作树无已跟踪改动，原有未跟踪文件 9585 项与本轮新增跟踪路径无冲突。没有切换或重置 `D:/project/-Demo-master` 的旧工作区，也没有暂存手机原有材料。

| 仓库 | 合并前 master | 批准的集成来源 | 本轮合并提交 | 合并树 |
|---|---|---|---|---|
| Agent | `2904033a364f7d3ead1cc223285b711647cf8801` | `81a08744310351cbbb09ef194c3add37e6cab9c6` | `73ce5c64427e2ef2811400db1bc14df65d6489c4` | `187a1af0d5b5257061ec7194ebfcafb0f9531981` |
| Android/Spring | `11e7c83bad711394e38da82cf03e77149209dfd9` | `55ea95a681307fbfaf480f8e4501188895e86fe6` | `c4c3b16a09fd3d1a873e6df5d1c3340e2b4d83d7` | `b9ea8ada441b98aafcbcf6503c369c88d8b21b03` |

分别在各自 master 工作树执行 `git merge --no-ff <批准来源>`，退出码均为 0、无冲突；`git diff --exit-code <批准来源> HEAD` 均为 0，且树 SHA 完全相同。手机合并后原 9585 项未跟踪文件清单相同。安全前置记录位于手机集成工作树 `.runtime/intent13-b2-master-merge/preflight.json`。

合并后由同一主 Agent 亲跑以下回归，均退出码 0：

- Agent master：设置 `MOBILE_PROJECT_ROOT=D:/project/phone-agent`，执行 `python -m pytest tests -q --disable-warnings --tb=short --basetemp .runtime/intent13-b2-master-merge/pytest-temp`，实际 **610 通过、20 跳过，59.80 秒**；`python -m compileall -q intent dag service node/base_node states persistence` 通过。日志在 Agent master `.runtime/intent13-b2-master-merge/pytest.log`、`compileall.log`。跳过项仍未作为通过计数。
- 手机 master 的 backend：固定项目 Maven/JDK 执行 `mvn test`，实际 **202 项、0 失败、0 错误、0 跳过，48.856 秒**；`mvn -DskipTests package` 成功，4.018 秒。日志在手机集成工作树 `.runtime/intent13-b2-master-merge/mvn-test.log`、`mvn-package.log`。
- 两仓 v2 契约 SHA256 仍均为 `C68BF77967199B088C632C8F6595E66730E5272A4DEAC5DD465898D1CC4162B0`；本任务 Agent `/internal/v2/health` 与 Spring `/api/stores` 复查均为 HTTP 200。

隔离可构建性与 Android 真实运行证据复用有明确树依据：Agent master 对快照 `18a3ad7` 排除文档后无差异；手机 master 对快照 `7a67cc7` 排除文档与已运行 Maestro 脚本后无差异。Android 产品源码、配置、依赖均未再改变，因此复用该精确快照的 **387 单测、lint、双 APK 构建和最终 APK Maestro** 通过证据，本次 Git 合并没有再次构建或安装 APK。最终主包 SHA256 `F591241599C608E06FEC8BE05FA405D63D5A5FCC4B5D12774750281E6FE72DB3`、测试包 SHA256 `45281CC58E2A31A0605246201967CBC1B11BED47F38C8C1D3C3ADACCEA0547C5` 再次核验一致；隔离快照保留两包，开发工作树已替代旧包余数仍为 0，本次没有新增待清理 APK。前轮删除数量、大小和磁盘空间证据继续保留。

退出验收冻结后，仅回写计划状态、统一实验记录、手机台账与两仓报告；不改变产品源码、冻结标准或实测准确率。两集成分支及证据工作树暂保留用于追溯，未推送远端。共享旧环境仍有 6 个未完成任务，未由本次 Git 合并自动切换部署，也未自动续跑或取消旧任务。B2 已接受的退款误判、复杂类准确率后续优化、有限样本性能结论和延期功能保持原结论。
