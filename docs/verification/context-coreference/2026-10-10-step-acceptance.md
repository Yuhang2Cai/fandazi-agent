# 上下文与指代重构按步骤验收

执行人：本会话主 Agent；开始日 2026-10-10。未合入 master，未切换共享部署。

## 开工检查点

- Agent 基线 `7487751815a1c8166271f3892ad10f8a35f69c1a`，隔离分支 `codex/context-coreference`，目录 `C:/Users/caid0/.codex/worktrees/context-coreference/-Demo-master`。
- Spring/Android 基线 `3e5096b951a752d2d93a87b75dd6f8d745dbddbc`，同名隔离分支，目录 `D:/project/phone-agent/.worktrees/codex/context-coreference`。
- 原 Agent 聊天目录是旧功能分支，保留既有 AGENTS、UI、Chroma 和未跟踪资料。只将本轮规格、计划和 TODO 三份文档复制到新工作树；原 phone master 的未跟踪资料不移动。
- 共享监听 8080/8091 与 ADB 5037 已在运行，均不作为本任务独占服务，不停止。后续本任务服务拟使用空闲 8083/8093，设备待登记，不复用正在实验的模拟器。
- Python `C:/Users/caid0/anaconda3/python.exe`，显式 `PYTHONUTF8=1`；JDK `D:/software/AdroidStudio/jbr`；Maven `D:/software/IntelliJ IDEA 2025.2.4/plugins/maven/lib/maven3/bin/mvn.cmd`。pytest 使用本任务 `.runtime/context-coreference` 内独立 basetemp。

## CC-00 验收记录

源码/预期范围为本轮规格、计划、冻结接口说明、合成数据生成器、三个语料文件和数据契约测试；没有业务实现改动。摘要以 `cc00-freeze.json` 为准。先固定预期，再执行数据契约验收；语义解析实现尚不存在，不将语料结构检查当作模型质量通过。

| 步骤 | 状态 | 动作与实际证据 |
|---|---|---|
| CC-00.1 | 通过 | 两仓核对 master 后建立隔离 worktree 和同名分支；新树无既有业务 dirty。原目录不切换。 |
| CC-00.2 | 通过 | `2026-10-10-frozen-contracts.md` 固定类型、2.1 新字段与 2.0 恢复边界；`conversation_context.yaml` 默认关闭，空预算 profiles 不允许启用。Java 编码修正由 CC-01 实现。 |
| CC-00.3 | 通过 | 合成场景 80/40/120，共 240；每类 18 例及 6 个额外场景，原始字节摘要、候选来源与预期工具完整。 |
| CC-00.4 | 通过 | 质量分母、覆盖/澄清/安全门槛及 1/5/20 性能条件固定；CC-S01 至 CC-S07 映射任务及定向场景。在线模型与性能尚未运行。 |
| CC-00.5 | 通过 | 数据标签与 `INTENT_NAMES` 相等；每类开发和留出均至少 3 例，17 工具名和查询禁写校验通过。未确认限制明确为 candidate，不冒充有效约束。 |

初次 pytest 因系统默认 GBK 读取配置失败，属于环境错误；设置 UTF-8 后，缺少 manifest 触发指定两条断言，2 failed，见 `.runtime/context-coreference/cc00-red.log`。补齐数据后结构自测 2 passed；人工复核修正投诉错标、拒绝全部指代及历史停点不一致，然后重新冻结。最终数据验收命令及退出码见 `cc00-acceptance.log` 和冻结清单。

Agent 基线首次运行 573 passed/20 skipped/37 errors；37 个错误均来自系统 pytest 临时目录拒绝访问，不能记为代码失败或通过。改为本任务 basetemp 后原 610 passed/20 skipped/1 warning，30.50 秒，证据 `.runtime/context-coreference/baseline-agent-r2.log`；跳过项不计通过。数据契约两项独立新增，不混入基线分母。

## 后续步骤

CC-01 至 CC-11 尚未验收，不据以上基线勾选。实时结果在对应任务冻结后追加。生产留存、模型绑定、在线质量和性能均未验证；只有全计划必需步骤通过后才询问合入 master。

CC-00 最终验收：`python -m pytest tests/test_context_fixture_contract.py -q --basetemp .runtime/context-coreference/cc00-final-tmp`，退出码 0，2 passed/1.51 秒。精确隔离快照同测退出码 0，2 passed/1.54 秒；`py_compile` 两个新增 Python 文件退出码 0，证据 `cc00-isolated-build.log`。冻结 9 个输入文件，清单 `cc00-freeze.json`。Spring 基线 `mvn -B test` 退出码 0，202 tests/0 failures/0 errors/0 skipped，43.378 秒，证据 phone 工作树 `.runtime/context-coreference/baseline-spring.log`。本阶段不修改 Android，未构建新 APK。退出冻结后回写 CC-00 五个状态；在线结果不据此通过。

## CC-01 可信来源与协议验收

冻结清单 `cc01-freeze.json`：Agent 9 个实现/配置/测试文件，手机 16 个文件。隔离快照均为本任务工作树 `.runtime/cc01-r3`。源码和快照逐文件 SHA256 相等；构建完成后再次核对，未变化。来源签发只在显式 2.1 配置后调用，现有共享服务未切换。

| 步骤 | 状态 | 实际结果 |
|---|---|---|
| CC-01.1 | 通过 | 2.1 合法来源正例通过；2.0 新字段、来源授权、布尔序号、空来源、非法选择均拒绝；权威副本原始字节一致。 |
| CC-01.2 | 通过 | Spring/JPA 事务内核对归属、来源查重及顺序递增；8 个相同重试仅一来源，8 个不同输入顺序 2 至 9；同键改正文冲突，整个任务/来源事务回滚。 |
| CC-01.3 | 通过 | 来源先于 HTTP；历史 ID 成功关联后才 historyRecorded=true，失败为 false；同来源不同 trace 不冒用业务幂等；跨用户及跨会话关联拒绝。 |
| CC-01.4 | 通过 | 实际 FastAPI NDJSON 返回请求版本；实际 Java HTTP 捕获 2.1 使用 v2 路由。旧等待任务保持 2.0，完成后的新任务才切 2.1；Agent 交叉版本恢复 409。卡片/工具仍 1.1。 |

首次红测：Agent 4 failed/6 passed；新协议及 HTTP 正例触发预期失败，旧检查点用例当时先被 Pydantic 版本拒绝，不能单独当作恢复断言红测。Spring 新协议正例指定断言失败，2 tests/1 failure，证据 `cc01-spring-red.log`。负例只有结合合法正例通过后才具有验证意义。

首次实现复验失败：Maven 资源白名单漏新契约，启动时报缺权威协议。定位后仅补 pom.xml 的 2.1 include，第二次中断未得完整结果，不计通过；第三次 37 tests 全通过，新增实际 HTTP 与冲突回滚场景后第四次 39 tests 全通过。日志保留 `cc01-spring-green*.log`。这是 H2 的 Spring/JPA 行为测试，不声称证明生产 MySQL 的锁和迁移；真实 MySQL 专项在 CC-02/10。

冻结后的实际命令与结果：Agent `python -m pytest tests/test_context_protocol.py tests/test_intent13_protocol.py tests/test_cross_repo_contracts.py tests/test_agent_service_api.py tests/test_agent_service_dag.py tests/test_refund_greeting.py -q --basetemp ...`，退出码 0，64 passed/1 warning/11.21 秒；`python -m compileall -q service intent` 退出码 0。Spring `mvn -B -Dtest=AgentConversationSourceTest,AgentContextProtocolTest,AgentProtocolBoundaryTest,AgentHistoryRecoveryTest,AgentGatewayV1ContractTest,AgentCompareContextTest test package`，退出码 0，39 tests/0 failures/0 errors/0 skipped，构建 22.495 秒。证据均在各工作树 `.runtime/context-coreference/cc01-isolated-*.log`。

JAR 内 `BOOT-INF/classes/contracts/agent-protocol-v2.1.yaml` SHA256 与权威文件一致，为 `b5729dda29d2c79a81bbd476f718a705815bd98d1e1bcd20d2d484f90948bb88`。首次快照遇 Windows 长路径限制，改用规范分隔符和长路径逐文件解包后成功；首次部分快照仅作故障记录，不是验收版本。

此阶段没有 Android 源码/API 变更和新 APK；真实模型质量、业务工具执行关联及性能仍未验收。退出冻结后回写 CC-01 状态，进入 CC-02。

## CC-02 事件账本与真实 MySQL 验收

本任务独占 `fandazi-context-20261010-mysql`，MySQL 8、127.0.0.1:13315、独立库 `dianping_intent`。随机账户凭据仅存忽略目录，连接测试不读取生产 .env。初次前置检查缺 PyMySQL；依据原 requirements 声明，仅在 `.runtime/context-coreference/python-deps` 安装 PyMySQL 1.2.3，未改共享 Python 环境。驱动安装日志不含密码。

| 步骤 | 状态 | 实际证据 |
|---|---|---|
| CC-02.1 | 通过 | 首次 9 例均在夹具指定断言“尚未实现事件账本”处报错，属于缺实现红测，非连接错误；之后在实际 MySQL 上运行隔离/冲突/CAS/迟到场景。 |
| CC-02.2 | 通过 | 事件、范围版本、精确快照、实体/展示和摘要表创建；事件追加与版本推进同事务，两个版本 0 竞争恰好一个 accepted，一个 conflict；混合重复与新事件只进一版。 |
| CC-02.3 | 通过 | 版本 1 不含版本 2 事件；迟到第一轮按 turn_seq 重放在第二轮之前；重复初始化及重建一致，缺口保持显式标记。 |
| CC-02.4 | 通过 | 受控 25 小时使旧 epoch 失活，迟到提交拒绝，新 epoch 空白；31 天清理保留待确认/写入不明事实，实际原 MySqlRunStore 检查点仍完整。终态解除停点后可清理派生事件，墓碑仍阻止旧 epoch 复活。非合成清理拒绝。 |

迁移 `004_conversation_context.sql` 在真实 MySQL 使用随机测试表前缀实际建 7 表并连续执行两次，核对事件列和索引后只删除本例表；没有用既有 create_all 表掩盖建表错误。事件账本不保存准备/支付凭证及 confirmationAccepted。装配默认不创建上下文表；启用采集须同时有明确合成环境和部署标记，生产新增留存继续关闭。

初版开发测试 9 passed，扩展迁移/批次/终态清理/配置后 28 passed。首次冻结验收 35 passed；代码引用复核发现支付使用独立 paymentConfirmationGrantId，退出冻结补齐该字段及授权布尔拒绝用例，再重新冻结。最终清单 `cc02-r2-freeze.json`，首次清单保留为版本变化证据，不沿用受影响的旧通过结论。

最终精确隔离快照 `.runtime/cc02-r2` 执行 `python -m pytest tests/test_conversation_store.py tests/test_conversation_settings.py tests/test_context_protocol.py tests/test_service_mysql_settings.py tests/test_agent_service_api.py -q --basetemp ...`，退出码 0，37 passed/1 warning/8.21 秒；真实 MySQL 用例没有 skip。`python -m compileall -q conversation service` 退出码 0。源码和快照全部摘要相等。证据 `.runtime/context-coreference/cc02-isolated-agent-r2.log`，首次测试和环境错误均保留。

CC-02 尚未注入模型或自动绑定；四类事实内容、展示和摘要 worker 由后续任务实现，不将空投影表称为功能完成。本阶段不构建 Android。退出冻结后回写四个步骤并精确提交，进入 CC-03。

提交闭合补记：首次 `git diff --cached --check` 因 SQLAlchemy 生成 DDL 的尾部空白退出 2，已只移除尾部空白。首次重建快照辅助脚本仅采集未暂存差异，漏已暂存新文件，测试退出 4（文件缺失），该快照无效、不计通过。脚本改为相对 HEAD 采集完整暂存及未暂存增量后重新冻结 `cc02-r4-freeze.json`，精确快照 `.runtime/cc02-r4` 同 37 项测试再次全通过，退出码 0、9.07 秒，compileall 退出码 0，所有源码/快照摘要相等，证据 `cc02-isolated-agent-r4.log`。最终提交以 r4 清单为准，r2 功能证据保留，r3 仅记录环境失败。

CC-01 手机仓提交： `a4a40b9403e368e7732fa1eadfdf2b292ecbaa84`.

## CC-03 四类事实按步骤验收

前置 Agent 已提交 `767d9e2`，手机仓 `a4a40b9`；本步骤仅改 Agent 六个源码/测试文件，无既有未提交业务改动。共享依赖为工具输出契约、运行检查点和 CC-02 会话表；DAG 通过既有统一 `_call` 和 `save` 接口采集，不重复插入第二套 DAG 记录。冻结清单 `cc03-freeze.json`，精确隔离快照 `.runtime/cc03`。最终构建后六文件源码/快照 SHA256 均相等。

| 步骤 | 状态 | 实际结果 |
|---|---|---|
| CC-03.1 | 通过 | 首次 19 个场景在缺事实模块的指定断言失败；随后补充原文数值、预算单位、否定/撤销、对象类别、作用域及真实停点场景。 |
| CC-03.2 | 通过 | 实际工具 Schema 校验后才登记 backend_verified；名称提及保持未核验；准备凭证不进入公开账本。真实 MySQL 实体索引与同版本快照一致，source_refs 可反查实际账本事件。 |
| CC-03.3 | 通过 | 候选模型接口要求显式预算保护，原文 span、字段、数值/单位、类型、目标和冲突由代码校验；非法或不确定候选保留 unresolved，不覆盖旧值。该接口在采集模式不自动调用，运行装配属于 CC-09。 |
| CC-03.4 | 通过 | supersedes 保留旧限制；显式撤销不再应用旧预算；只支持当前运行/目标范围，拒绝长期偏好范围。真实检查点区分等待、写入不明、run 终态及未完成 DAG 目标，不从助手文本生成待办。 |
| CC-03.5 | 通过 | 十三类事实字段与对象过滤齐备；人均/总价、人数/份数及优惠券/团购券分别校验。一般投诉不造订单，跨目标修订拒绝；数量变更只使对应运行旧确认失效，重新准备的新 action_version 解除旧失效标记。问候等无交易用途不注入旧私有交易停点。目的级工具门控由 CC-09 集成，历史停点不会在本步骤生成新意图或调用权限。 |

开发组合测试 `cc03-green-r3.log` 60 passed；新增异常中文数字与撤销测试首次 3 failed/2 passed（指定业务断言，见 `cc03-additional-red.log`），定位为中文数字非法后缀被缺省值接受、撤销错误地要求新数值。修复后 `cc03-green-r4.log` 81 passed；再补实际来源反查、实体索引和目标隔离后冻结。

首次隔离验收 77 passed/5 errors，错误为快照未创建 pytest basetemp 的父目录，不能算通过。仅创建忽略的 `.runtime` 目录，冻结源码未变，完整复验 `python -m pytest tests/test_conversation_facts.py tests/test_conversation_store.py tests/test_conversation_settings.py tests/test_context_protocol.py tests/test_agent_service_api.py tests/test_agent_service_dag.py tests/test_refund_greeting.py -q --basetemp .runtime/cc03-acceptance-r2-tmp`，退出码 0，82 passed/1 warning/13.10 秒；接续 `python -m compileall -q conversation service` 退出码 0。证据 `.runtime/context-coreference/cc03-isolated-agent-r2.log`，首次环境错误日志保留。

需求符合性：以上五步通过。代码质量：有中文来源/范围/失败分支说明，修改限定六个文件。实际运行：真实引擎与 MySQL 跑四轮退款采集，工具为合成替身，只证明采集，不冒充 Spring 实际业务执行。源码可构建性：精确隔离快照编译通过。性能与真实模型质量：本步骤未测、不宣称达标，留待 CC-08/10；生产采集/自动绑定默认仍关闭。本阶段无 Android 改动和新 APK。退出冻结后回写五步并继续 CC-04。

## CC-04 展示与引用按步骤验收

前置提交 Agent `01d0c16`、手机仓 `a4a40b9`；没有其他未提交业务文件混入。双仓 `cc04-freeze.json` 分别固定 10 和 17 个源码、配置、测试及规格文件，隔离快照均为 `.runtime/cc04`。构建与设备验收后再次核对双仓所有摘要一致。手机快照所需既有 ASR AAR、模型和词表另列固定摘要依赖，仅补本地缺失资源，不将它们作为本任务功能或提交文件。

| 步骤 | 状态 | 实际结果 |
|---|---|---|
| CC-04.1 | 通过 | 最终卡片重查后登记真实顺序；已过滤项不登记。相同来源重试保持版本，成员变化/重排递增，整类过滤使旧引用失效；不同输入迟到不会覆盖另一展示。真实 MySQL Flyway/JPA 与目录 HTTP 跑通。 |
| CC-04.2 | 通过 | Android 传输、历史恢复和渲染保留服务端顺序；分页/多列表/缺字段返回无唯一关联。发送重试冻结原引用，不随晚到响应改变。Maestro 实际停启进程后列表仍是 A/B/C，消息携带对应引用。 |
| CC-04.3 | 通过 | 客户端只传 id/version/可选 ordinal；Spring 从登记记录生成 evidence。跨用户/会话/epoch、旧版本、非法整数和越界均拒绝；同重试键改引用也冲突。实际 HTTP 第四项返回 400，未签发新输入。人工固定第二项 B 的选择测试通过。 |
| CC-04.4 | 通过 | Agent 记录 backend_sent 与 client_associated，不声称用户看见；只有当前输入关联才可选择。没有序号的引用只关联列表，不默选第一项。无唯一列表返回 missing，历史迟到不猜最近完成列表。自然语言指代绑定留待 CC-07。 |

首次 Agent 红测缺展示模块，8 个指定断言失败；Spring 缺服务文件的指定断言失败。实现初期 Java 17 不支持测试使用的 getFirst，改为 get(0)；另有 PowerShell 参数/日志相对目录错误，均不算有效功能验收。Android 首次隔离构建缺既有 ASR 模型，仅从固定本地来源补足并核对摘要，再完整重跑。首次 Maestro 失败保留，独占新模拟器出现系统蓝牙崩溃弹窗，定位为 com.google.android.bluetooth；仅在该设备禁用该系统包，冻结产品源码不变，第二次完整验收通过。数据库核查脚本最初将实际小写消息 role 误写为大写断言，修正核查脚本后重新核对，未修改产品以迎合断言。

冻结快照实际验证：Agent `python -m pytest tests/test_conversation_presentation.py tests/test_conversation_facts.py tests/test_conversation_store.py tests/test_context_protocol.py tests/test_cross_repo_contracts.py tests/test_agent_service_api.py tests/test_agent_service_dag.py -q --basetemp ...`，退出 0，113 passed/1 warning/22.20 秒；compileall 退出 0。证据 `cc04-isolated-agent.log`。Spring `mvn -B -Dtest=AgentPresentationTest,AgentCardEnrichmentTest,AgentConversationSourceTest,AgentContextProtocolTest,AgentGatewayTest,AgentHistoryRecoveryTest,AgentCompareContextTest test package`，退出 0，38 tests/0 failures/0 errors，54.889 秒，手机运行证据 `cc04-isolated-spring-r2.log`。Android `gradlew.bat --offline --no-daemon -PdebugApiBaseUrl=http://10.0.2.2:8083/api/ :app:testDebugUnitTest --tests com.fandazi.app.feature.agent.* :app:assembleDebug`，退出 0，121 tests/0 failures/0 errors，构建 3 分 36 秒，证据 `cc04-isolated-android.log`。

最新 APK 位于手机 `.runtime/cc04/android-app/app/build/outputs/apk/debug/app-debug.apk`，SHA256 `579BD621F94F394B87BE2DDD157A06601B99F104023890701227C87DEA6542C5`。本轮独占 emulator-5580，安装前确认本应用和 com.dirror.music 均不存在。Maestro 冻结流程 `context-presentation-reference.yaml` 第二次退出 0，JUnit 1 test/0 failure/74.536 秒，证据 `cc04-maestro-r2-report.xml`。亲自检查 cc04-registered-list、cc04-reference-returned 两张截图，并对照既有 Figma 56:134、56:404：卡片、导航和输入框结构延续现有界面，没有重叠；真实商家数据与设计示例内容不同属预期，没有新增页面。

真实链路使用任务独占 Spring 8083、展示探针 8093、MySQL fandazi_context，未改共享部署。探针实际调用 Spring search_stores，后续仅验证引用传输，不运行意图/指代模型或写入工具，不能冒充完整语义质量验收。`cc04-db-proof.json` 实际核对 HTTP 和 Android 两个会话：各两条可信输入、四条历史消息，登记列表顺序等于往返信封；各有一次 search_stores 成功事件，订单、退款、投诉、团购券与确认凭证表该合成账户计数全为零。selectionRef 无 ordinal，visual_attention_proven=false。性能及真实模型质量未测，继续由 CC-08/10 验收。

APK 清理实际复查本任务工作树及系统临时目录，先核对绝对路径、aapt 包名、SHA256 与独占文件打开；保留最新验证包，删除其临时副本以及同应用/测试包同摘要重复项 120 份、11,901,546,121 字节。C 盘可用空间 36,558,573,568 → 48,456,630,272 字节，D 盘 58,579,001,344 → 58,578,919,424 字节；同时有其他任务写盘，空间差额不等同文件总量。逐路径原因和剩余清单在手机 `cc04-apk-cleanup.json`；其他任务不同摘要且用途未确认的临时包保留，待所属任务确认用途后清理，不终止未知进程。以上验收后退出冻结阶段，仅回写步骤状态和报告，进入 CC-05。

清理补记：最后一份本轮临时应用最初被占用，确认本任务 Maestro 已退出后复试删除成功；未停止其他 Maestro 进程。清理最终总数以上文 120 份为准。

CC-04 手机仓精确提交 `cf772fb`，19 文件，不含 ASR 外部资源。CC-05 前置为本轮 Agent 精确提交及手机该提交；仅新增 Agent 预算/视图与定向测试，依赖既有快照类型和公开事实，本阶段不改变 Android 或共享服务。

## CC-05 预算与近期、中期视图

前置 Agent `774b88c`、手机 `cf772fb`，仅七个 Agent 文件增量。开发后冻结 `cc05-freeze.json`，精确快照 `.runtime/cc05`；验收后七文件源码与快照 SHA256 全部一致。没有 Android 改动或新 APK，复用 CC-04 仍在验收用途的最新包。

| 步骤 | 状态 | 实际结果 |
|---|---|---|
| CC-05.1 | 通过 | 每个 callsite 单独核实配置；缺窗口证据/非法数值/未知估算器/最小请求不可容纳均拒绝。完整 JSON 的模型、消息、工具定义和 max_tokens 全计量，另扣包装、输出、工具瞬时与安全预留。UTF-8 字节上界版本明确，不按字符除四。 |
| CC-05.2 | 通过 | L1 保留近期及未闭合原文，L2 用户原文及助手明确事实；关键限制/纠正/停点独立有界，当前原句单独保留。十一用途同快照确定性渲染，各模型配置独立；问候等不通过历史正文重新注入旧交易。 |
| CC-05.3 | 通过 | 阈值 40 与冻结合成阈值 256 的以下/相等/以上六例实际通过。小结果原样，大结果仅工具/来源/已有状态/明确计数的一行；不附详情，不调用模型，不修改原账本。当前步骤与近期大结果仍保持原文。 |
| CC-05.4 | 通过 | 先删旧摘要/可选取证/无关对象，再删可裁剪闭合轮；保护指定来源、对象限制和真实停点。必要事实或极长原句仍超限返回 context_too_large、request=None。按需证据实际进入计量，未闭合工具组不拆分。 |

首次红测 23 个缺模块指定断言失败。初版 23 passed；补测发现类内投影误丢 unresolved 纠正和旧摘要仍引用被替换来源，两条指定业务断言失败，修复类内未解析事实保留及旧来源失效检查后通过。再补按需证据来源清单与启动预算校验，两条红测失败，修复后通过。扩展开发组合 91 passed/2 skipped，跳过是未设置 MySQL 环境，未计作数据库通过；随后在冻结快照显式配置独占 MySQL 全部复验。

冻结隔离验收实际命令：`python -m pytest tests/test_context_budget.py tests/test_context_layers.py tests/test_conversation_settings.py tests/test_conversation_facts.py tests/test_conversation_presentation.py tests/test_conversation_store.py tests/test_service_mysql_settings.py tests/test_agent_service_api.py tests/test_agent_service_dag.py tests/test_refund_greeting.py tests/test_context_protocol.py -q --basetemp .runtime/cc05-acceptance-tmp`，退出 0，136 passed/1 warning/15.53 秒、无 skip；随后 `python -m compileall -q conversation service` 退出 0。证据 `.runtime/context-coreference/cc05-isolated-agent.log`。实际 MySQL 仍为本任务 13315；未升级共享服务。

冻结合成窗口 20,000 额度的边界探针实际输出：正文 255/256/257 字节对应完整请求加预留 2643/2644/2505 额度；前两项原样、第三项一行省略、模型调用均 0，见 `cc05-budget-probe.json`。这只校准合成字节上界和规则边界；目标模型真实 tokenizer、线上窗口和最优阈值未完成在线测量，profiles 保持空，相关调用路径不能借合成配置启用。真实模型预算装配及质量继续在 CC-08/09/10 验证。

需求符合性：四步通过。代码质量：公开接口和核心条件有中文说明；历史工具作为带来源数据封装，避免伪造原生工具调用或孤立 tool 消息。实际运行：本地完整请求核算、真实 MySQL 与既有状态机回归通过。源码可构建性：精确快照 compileall 通过。性能：没有用单次 pytest 时间冒充 P95，CC-10 仍待测。验收结束退出冻结，仅回写步骤/实验记录，继续 CC-06。

## CC-06 原始分段摘要与租约

前置 Agent `f8e16de`、手机 `cf772fb`；写集五文件，依赖 CC-02 原有任务/段表及 CC-05 预算，无新增业务表或 Android 变更。冻结清单 `cc06-freeze.json`，精确快照 `.runtime/cc06`，验收后五文件源码/快照摘要一致。

| 步骤 | 状态 | 实际结果 |
|---|---|---|
| CC-06.1 | 通过 | 连续闭合原始范围才可入队；来源 hash 含 scope/范围/策略/精确事件指纹。四路并发入队唯一任务，跨仓库实例恢复，不从旧摘要生成新摘要。 |
| CC-06.2 | 通过 | 持久任务按租约领取；双 worker 只一胜者，每次领取随机令牌防旧回调。进程重建和过期租约累计最多三次，错误只存稳定码；原始输入超预算不调用模型。FastAPI 显式 worker 启停及取消实际通过。 |
| CC-06.3 | 通过 | 模型只可返回 text/source_refs，拒绝候选外来源、授权/额外 facts、空文和超长文本。实体/否定/未完成状态由代码投影；段、覆盖边界、实体索引工作版本和快照同事务提交，注入段写入后异常实际全回滚。 |
| CC-06.4 | 通过 | 新输入使旧版本拒绝；迟到旧范围事件使 hash 拒绝，已发布段在新快照失效，旧版本仍可核查。用户纠正保留不可变旧段，但前台屏蔽旧数量，保留当前事实和硬预算。失活 epoch 不能提交。 |

首次红测 13 个缺模块指定断言失败。初版数据库测试遇环境等待，中止两个本任务 pytest 进程，退出 -1，不能算通过。只读诊断显示独占 Docker MySQL 的 handler commit 等待、pending fsync=1，Docker stats 返回 500，WSL 连接超时；没有发现 InnoDB 行锁等待。主机同时有内存压力，不能据此断言唯一根因。仅关闭已完成验收的本任务模拟器 76472、Spring 78428、展示探针 77720，其他进程和共享部署未停止，也未重启全局 Docker/WSL。

为继续真实数据库验收，按 MySQL 官方 ZIP 方式在忽略运行目录准备任务专用 Windows MySQL 8.0.45，127.0.0.1:13316、独立 dianping_intent、随机凭据、仅本机监听，不注册系统服务。官方归档 `https://cdn.mysql.com/archives/mysql-8.0/mysql-8.0.45-winx64.zip` SHA256 `3de8effe49cd427942ade672d5f8b3517751e1df52a915b038790a9e093cb150`，mysqld.exe SHA256 `4a96393527bf101563548aa741b3b59b219776fe9a0997859516ea668f512a00`；启动父 PID 60832/实际服务子 PID 71208，记录 `mysql-native/server-proof.json`。此后测试显式切换私有 env，不迁移或修改原 Docker 数据。夹具仅允许本机 13315/13316，不能误连其他数据库。

纯来源重放补测触发指定断言失败：已发布摘要未重新核对迟到事件 hash。修复后通过；原生 MySQL 首轮 18 passed。扩展 21 项时实体索引工作版本未随摘要提交推进触发指定断言失败；另一条是测试 helper 重复 operation 参数的夹具错误，不当功能红测。修复后组合 84 passed。模型为明确替身；不宣称任意自然语言摘要无幻觉或在线摘要质量已通过。

最终冻结快照实际命令：`python -m pytest tests/test_conversation_summary.py tests/test_context_budget.py tests/test_context_layers.py tests/test_conversation_store.py tests/test_conversation_settings.py tests/test_conversation_facts.py tests/test_conversation_presentation.py tests/test_agent_service_api.py tests/test_agent_service_dag.py tests/test_refund_greeting.py tests/test_context_protocol.py tests/test_service_mysql_settings.py -q --basetemp .runtime/cc06-acceptance-tmp`，退出 0，157 passed/1 warning/20.52 秒，无 skip；compileall conversation/service 退出 0。日志 `.runtime/context-coreference/cc06-isolated-agent.log`。真实 MySQL 迁移、事务及竞争在新实例实际复验，不用替身替代锁结论。

需求符合性：四步通过。代码质量：中文说明覆盖租约、重试、来源与事务分支，模型调用不持锁。实际运行：真实 MySQL、原始来源 worker 与 FastAPI 生命周期已测；默认没有装配线上摘要模型，自动入队/真实模型回调随 CC-09 统一接入，不偷偷增加采集模式的模型调用。源码可构建性：精确快照编译通过。性能与在线质量：未测，仍待 CC-08/10。无新 APK，CC-04 包继续保留作后续集成基线。退出冻结回写步骤，进入 CC-07。

## CC-07 确定性引用与独立澄清

前置 Agent `2e02be7`、手机 `cf772fb`；七文件写集为解析器、澄清模块、两份测试，以及 models/projection/engine。原工作区、基线分类节点和其他会话改动未纳入；共享依赖为 CC-02 账本、CC-03 事实及 CC-04 可信列表。冻结 `cc07-freeze.json`，隔离快照 `.runtime/cc07`，源码/快照七文件 SHA256 全部一致。

| 步骤 | 状态 | 实际结果 |
|---|---|---|
| CC-07.1 | 通过 | 明确 ID、当前可信选择、唯一关联列表序数和详情焦点均保留原文 span/类型/来源；旧版本、越界、多列表、来源缺口及跨范围不猜。同字符串 ID 的不同类别保持歧义；焦点按输入轮重放，同轮多目标不按完成时间抢占。 |
| CC-07.2 | 通过 | 当前排除项过滤、明确语言与页面冲突追问、否定绑定不作正向目标；澄清候选不再包含本轮已排除对象。限制及纠正的原始依据沿用 CC-03，不新增关键词意图分类。 |
| CC-07.3 | 通过 | 候选冻结到 scope/epoch/run/上下文版本/原业务 phase，布尔值不能冒充整数版本。答案只从冻结候选选择；答案追加期间另一来源更新也重新澄清。三轮实际状态机与真实 MySQL 验证：歧义→选第二张→另填原因，第二个不能充当退款原因。 |
| CC-07.4 | 通过 | 未修订对象的可信确认沿原凭证路径提交一次；不同业务表达只提示继续或取消当前任务，不调度新任务。范围外/闲聊/FAQ 不因普通代词被追问业务对象，inFlightWrite 核查优先于问候和解析。 |
| CC-07.5 | 通过 | 门店/套餐/订单/团购券/优惠券分别测试，列表查询不强制 ID，错误类别不继续旧对象操作。启用解析后的 B2 问候仍取消退款。修改已确认对象只重新 prepare_refund、提升 actionVersion，旧私有准备保留核查且不调用 request_refund。 |

首次缺模块指定断言红测 30 项，后续分别发现详情焦点、同 ID 跨类别、True 版本、澄清键未删除、旧确认错误复用、错误类别选择继续旧券退款；修复并扩展后定向 100 passed。并发更新与排除项补测首次为指定断言 2 failed/16 passed（`cc07-race-red.log`），修复后组合 104 passed/15.55 秒（`cc07-engine-r4.log`）。保留首次失败，不把环境/夹具错误视作功能红测。

冻结后由同一主 Agent 在精确快照运行 `python -m pytest tests/test_coreference_rules.py tests/test_coreference_clarification.py tests/test_refund_greeting.py tests/test_conversation_summary.py tests/test_conversation_store.py tests/test_conversation_settings.py tests/test_conversation_presentation.py tests/test_conversation_facts.py tests/test_context_protocol.py tests/test_context_layers.py tests/test_context_fixture_contract.py tests/test_context_budget.py tests/test_agent_service_api.py tests/test_agent_service_dag.py -q --basetemp <任务运行目录>/cc07-accept-tmp`：退出 0，200 passed/1 warning/28.66 秒，无 skip。`python -m compileall -q conversation service` 退出 0；日志 `.runtime/context-coreference/cc07-accept.log`。数据库为独占原生 MySQL 8.0.45/13316；业务模型/工具为明确替身，不能冒充真实 Spring 执行或线上语义质量。

需求符合性：五步通过。代码质量：中文说明覆盖输入、来源、焦点、排除、版本和确认失效分支，解析无模型/业务工具副作用。实际运行：真实账本及状态机组合通过，生产自动装配仍由 CC-09 开关控制。源码可构建性：隔离精确树编译通过。性能/线上质量：未测，不宣称达标，继续 CC-08/10。无 Android 源码变更和新 APK；退出冻结后回写五步并继续 CC-08。

## CC-08 候选内模型与质量阻塞（2026-10-11）

前置 Agent `b698bd3`、手机 `cf772fb`；新增模型解析、评测入口/统计测试、固定评测预算及核查文档，修复规则序数类型与多列表焦点两个安全缺陷。未改十三类标签、分类阈值、语料预期或 17 工具。首版冻结 `cc08-r1-freeze.json` 保留失败源码；修复后冻结 `cc08-r2-freeze.json`，十一文件源码/隔离快照 SHA256 全一致。测试结果目录虽默认忽略，四份合成在线逐例结果精确纳入本提交，不含凭据。

| 步骤 | 状态 | 实际结果 |
|---|---|---|
| CC-08.1 | 开发/安全通过 | 规则先行，仅一次异步模型回调，完整请求先计量；模型只引用既有候选键/类型/原文 span/来源/目标，不输出资源 ID 或授权。自由省略句可进入候选模型，默认影子不应用建议，成功及异常均隔离。 |
| CC-08.2 | 开发/安全通过 | JSON、额外字段、候选成员、类型、来源、span/重叠、否定方向、目标、confidence/NaN/布尔均严格校验；异常/超时/超预算/列表来源冲突不二次猜选。有效排除项不能重新入选。 |
| CC-08.3 | 已执行，质量待验收 | 40 校准后冻结 r1，再跑 120 原留出；保留原失败。修复两处安全缺陷后重新跑校准并冻结 r2，同一留出只标 diagnostic_replay，不能当新未见样本。没有用留出选择 confidence 阈值，仍 0.98，自动绑定始终不允许。 |
| CC-08.4 | 报告通过，启用门槛失败 | 准确率/覆盖/候选召回/必要澄清/无谓澄清/实际调用及 tokens 分开，含 Wilson 95% 区间及十三类明细；拒绝全部测试证明覆盖为 0 不能过门槛。最终质量不达标，模型保持影子，任务不标整体通过。 |

首次指定缺模块红测 21 项及评测入口 2 项；预算最小值夹具错误不算功能红测。补测实际触发“排除项被选回”“影子异常改变真实规则路径”两处断言，修复后通过。首次在线缺私有环境路径；随后评测闭包名称错误与网络 TLS 故障都只算测量失败，未用零 tokens 宣称在线完成。补充完整传输替身测试，必须实际进入 HTTP 边界且 usage/成功数相符，防通用降级吞掉入口错误。

真实固定模型 `qwen-plus-2025-12-01`，官方窗口与完整 HTTP 包装核查见 `2026-10-11-model-budget-evidence.md`。校准 r5（并发 3）16/16 请求成功，8/8 绑定正确，明确集覆盖 2/4，必要澄清 6/6，危险绑定 0，prompt/completion=22,916/1,419。r1 策略冻结 SHA256 `ef912cec725f068873f647c644a2234ed5407375f2e6f1450ea44942f72a108f`；原 120 留出 53 次尝试仅 5 成功、45 ConnectError、3 超时，16/20 正确、10/14 覆盖、9/11 必要澄清、1 危险绑定，不完整在线测量，不作模型质量已验证结论。失败包含规则把“第二款套餐”截断并选门店，以及多列表“那家”沿用旧详情焦点。

两项安全断言首次 2 failed/24 passed（`cc08-safety-red.log`）；修复规则 r2 后 53 passed。重新校准 r6（并发 1）15/15 请求成功，8/8 正确、2/4 覆盖、6/6 必要澄清，prompt/completion=21,418/1,394，所有实际 prompt_tokens 小于完整请求字节上界加模板预留。r2 冻结 SHA256 `0cef7d569be9cdb60fa183da1f9aac7e317639b40165895af5704c3bfcdf266b`。120 例诊断回归 48/48 请求成功；16/18 正确（88.89%，区间 67.20%–96.90%），10/14 覆盖（71.43%，45.35%–88.28%），10/11 必要澄清（90.91%，62.26%–98.38%），候选召回 14/14，无谓澄清 40/109，危险绑定 0，prompt/completion=67,722/4,470。两个未被原始隐式绑定标注、且原句未含完整 ID 的输出按保守统计记非正确，不反向修改金标。FAQ 的多帮助段歧义未由业务实体解析层覆盖，缺相应列表类型的套餐序数继续安全澄清。诊断结果不能替代新未见评测或解释成普遍准确率。

命令均使用同一主 Agent：`python tests/run_context_coreference_evaluation.py --split calibration --mode shadow --online --concurrency 1 --env-file <原工作区私有 .env> --config config/context_coreference_evaluation.yaml --output tests/results/cc08-calibration-r6.json`；冻结后执行同入口 `--split heldout --heldout-role diagnostic_replay --freeze docs/verification/context-coreference/cc08-policy-r2.json --output tests/results/cc08-heldout-r2-diagnostic.json`。原始逐例文件为 r5、r6、heldout-r1、heldout-r2-diagnostic；无业务工具/数据库写入。使用本客户端直连并保持 TLS 证书校验，未修改系统代理；DNS/链路波动未断言唯一原因。

隔离快照 `.runtime/cc08-r2` 按 CC-07 的十四项组合再加 `tests/test_coreference_model.py tests/test_context_evaluation_metrics.py`：退出 0，229 passed/1 warning/24.55 秒，无 skip；compileall conversation/service/评测入口退出 0。日志 `.runtime/context-coreference/cc08-accept.log`，数据库仍独占原生 MySQL/13316。命令退出 0 只说明评测执行完成，JSON quality passed=false 保留。

需求符合性：候选解析、影子隔离、安全及统计实现通过；质量门槛未通过，CC-08 整体仍待验收，禁止启用模型自动绑定。代码质量：中文公开接口与核心分支说明，未改基线节点或夹具金标。实际运行：真实固定模型校准/诊断已完成，首次留出网络失败和安全失败保留。源码可构建性：精确隔离树通过。性能：本轮仅记录各例评测耗时及 tokens，未作 P95 性能结论。无新 APK。退出源码冻结保存已验收增量；继续 CC-09 可用接口的关闭/影子接入，CC-10/最终交付仍必须正面报告质量阻塞，不能据此询问无阻塞合并。
