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
