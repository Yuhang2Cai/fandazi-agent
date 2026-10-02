# Task10 唯一独立验收报告

## R0 结论

**FAIL。需求符合性 FAIL，代码质量 FAIL，实际运行综合结论 FAIL。阻塞问题 5 组，不能提交 Task10 或进入 Task11。**

验收者亲自执行本报告命令并读取输出，未采用主 Agent 自测结果作为通过证据。只验收 Task10，不修复实现、不提交、不修改 Figma。Task9 已独立通过，不重跑。源码、配置、其他文档和索引冻结；设备与服务由本验收者使用。

本报告为首次独立 R0，所有产品缺陷仍未修复；私有验收脚本自身错误的修正不属于产品复验。后续由主 Agent 修复后，复用本验收者定向复验。

## 版本、前置与源码闭合

| 项目 | 本轮实际版本 |
|---|---|
| Agent HEAD | `163e8b5f7fb8249ed22ad8de1782a023963fdcee` |
| Agent 拟提交索引树 | `5394ab49be419d8bd03584bdd441eeff2b7f3649` |
| 手机 HEAD | `8742af81e370b3927266cc308c79a7ce4e9e5353` |
| 手机拟提交索引树 | `d4463f058842a6f05b39cb4ec50b29b071184981` |
| Agent 隔离根 | `D:/project/-Demo-master/.runtime/task10-delivery-final/-Demo-master` |
| 手机隔离根 | `C:/fdz-build/.runtime/task10-delivery-final/phone` |
| 本轮证据根 | `D:/project/-Demo-master/.runtime/task10-independent-r0`，下文简称 E |
| 最新 APK SHA-256 | `D23FC4B87C0417EDB5EC377F99ABDDC5C9A5FC7A9CA7707AC67C3C9578581801` |

已读双仓 AGENTS.md、手机实施计划 Task10、spec 第10章、Agent 开发检查点与记忆 UI 文档。前置 Task9、共享认证/网络/导航/模型/数据库/构建依赖沿用已提交源码；ASR、核销和旧路径退役不属于 Task10。

Agent 增量为 `memory/`、参考 schema、service 装配/路由/注入、requirements、记忆测试/在线脚本和 Task10 文档，共14个索引文件。手机增量为记忆代理、记忆页面/仓库/布局、必要 Application/MainActivity/Profile 入口及资源、导航投影、代理测试、3条 Maestro 与计划，共19个索引文件。既有未提交 Profile/nav、旧路径及延期 QR 脏改保留；本验收者没有 git add、reset、checkout 或 commit。

亲跑 `E/check_snapshot.py`：Agent 270个、手机1690个索引文件均存在；按 Git blob 逐文件核对，差异仅 CRLF/LF，规范化后没有内容差异、没有缺文件。记录 `E/snapshot-validation.json`。最终快照 Profile 使用 SessionState，无未提交 ProfilePresentation 展示类依赖；索引 nav 增量仅 memoryFragment，不纳入工作区延期 QR。验收后两仓 write-tree 仍与上表一致；记忆相关源码无工作区相对索引差异。

## 阻塞问题与复现

以下负面候选有意模拟模型误标，是对确定性政策的独立测试，不能解释为真实模型每次都会误标。生产代理编辑失败另有真实 HTTP 证据。

| 编号 | 级别与需求 | 输入与实际输出 | 定位及影响 |
|---|---|---|---|
| B01 | P1 敏感信息必须单独同意 | 原文 `记住我花生过敏`；候选 key=taste、value=花生、evidence=花生、stable=true、confidence=1；实际 `confirmed`，预期 `pending_sensitive`。`记住我患有哮喘`误标普通口味也直接 confirmed。 | `memory/service.py:30`、`:225`只检查 value+evidence，未覆盖原文；健康词表也漏哮喘。敏感同意可以被模型缩短证据和误标签绕过。 |
| B02 | P1 身份秘密不记忆 | 候选 key=taste、value/evidence=`password=synthetic-only-value` 或 `secret=synthetic-only-value`，实际 confirmed；编辑相同文本及 `API Key是synthetic-only-value`同样 confirmed。 | `memory/service.py:24`、`:221`、`:267`内容排除规则遗漏英文秘密及常见表达。普通标签和编辑入口成为保存秘密的入口。测试文本均为虚构占位值。 |
| B03 | P1 实时价格、订单支付事实不记忆 | `记住实时价格88元`和`记住订单已支付`，候选合法 budget 标签，实际 confirmed；编辑同样 confirmed。真实 Spring `PUT /api/agent/memories/{id}`把普通合成偏好改为实时价格，返回 HTTP 200、status=confirmed，预期拒绝。 | `memory/service.py:24`、`:267`只拒绝若干库存/金额词，没有完整覆盖实时价格和支付状态。真实 API 证据 `E/live-independent-summary.json`中的 proxy_rejects_live_fact_edit=false。之后已清除该新合成账户记忆。 |
| B04 | P1 否定授权不保存 | 原文 `我不希望你记住我喜欢川菜`，候选 taste/川菜、evidence=喜欢川菜；实际 confirmed。 | `memory/service.py:206`、`:209`否定短语只覆盖少数形式，随后因含“记住”直接授权。未尊重原文否定意图。 |
| B05 | P1 冲突旧值不得复活注入 | 先明确保存川菜，再保存粤菜，旧川菜成为 conflict；用旧行当前 version 编辑为“不喜欢粤菜”。实际召回同时包含“不喜欢粤菜”和“粤菜”。 | `memory/service.py:264`、`:270`编辑将 conflict 行直接 confirmed，未停用同 key 已有效的另一条。`:306`召回两条相反有效值，冲突并未解决。 |

复现命令：在 Agent 根执行 `C:/Users/caid0/anaconda3/envs/pinnT/python.exe .runtime/task10-independent-r0/probe_policy.py`。脚本导入最终快照，临时 SQLite+FakeIndex，14条独立检查中13条失败，1条完整 JSON UTF-8预算检查通过（496字节）；exit1。输入、预期和实际状态见 `E/policy-negative.json`；代码及日志分别为 `E/probe_policy.py`、`E/policy-negative.log`。此结论与全部现有 pytest 通过同时成立，表明现有回归覆盖不足。

## 需求符合性

| 范围 | 本轮证据和结论 |
|---|---|
| MySQL 权威主记录、观察证据、持久 outbox | 生产装配连接 dianping_intent；普通在线记录经生产模型、新 Agent、生产 MySQL、真实生产 Chroma、Spring 代理读取。通过。 |
| 普通明确授权；一次表达不生效；重复 pending 后确认 | 自己运行 tests 中政策/路由测试及 evaluate_memory_live；最新 APK 普通确认流程真实生效。现有正向路径通过，但否定授权 B04 阻塞。 |
| 健康/过敏/宗教敏感同意及敏感纠正 | allergy 标准标签单独同意、取消、确认和编辑后重新 pending_sensitive 已实测通过；错误模型标签 B01 阻塞。 |
| 临时请求、隐私和实时事实排除 | 现有测试覆盖若干中文否定/一次性/库存/密码样例通过；新增英文秘密和实时事实 B02/B03 阻塞，不能写整体政策通过。 |
| TTL 稳定365/情景90/程序180/敏感90 | 真实 MySQL 隔离克隆表中逐类核对时间差，实际365/90/180/90天；过期记录真实 SQL 修改后不召回。通过。 |
| 同用户锁与 version | 实际乐观旧版本被拒；真实另一个 MySQL 连接持有 GET_LOCK 时写入被拒。RLock源码存在。冲突旧值编辑 B05 阻塞。 |
| 跨用户及 JWTsub | 两名全新合成账户真实注册，Spring 查询参数不能替换 sub；跨用户列表为空，删除他人记录 HTTP404；真实 Chroma 用户过滤及主库复核通过。 |
| 小画像、TopK3、UTF-8预算、安全优先 | 源码核对 TopK3；真实 Chroma 查询、已确认过敏项优先于普通画像。独立合成5项画像完整 JSON 为496字节，符合512本例上限；不宣称已穷尽所有预算边界。 |
| 删除立即墓碑和 scrub、索引失败补偿 | 真实 MySQL 隔离克隆表+独立真实 Chroma，故障时残留向量仍不能召回，主记录value/evidence立即为空，持久队列存在。通过。 |
| 重启/重建不复活 | 全新服务对象复用持久表/目录后删除不复活；只重建独立 Chroma，确认删除/过期/pending未恢复。另真实生产 Agent 停止/重启后，合成 UI 用户仍为空，墓碑擦除保持。通过。 |
| 30秒持久补偿 | 生产 create_app 生命周期在首次注入故障后，恢复独立索引对象，下一30秒周期自动清除持久任务和残留向量。通过。未关闭/重建生产 collection。 |
| Android正式入口、编辑删除clear及pending/sensitive | 最新隔离 APK，3条正式 Maestro 本轮亲跑，所有内容来自真实 API；增补错误/恢复和Figma截图核对。见运行与视觉证据；401 UI尚未实跑。 |

## 代码质量

**FAIL。** 主要原因是 B01–B05 的授权与政策实现缺口，现有测试没有覆盖缩短敏感证据、英文秘密、否定授权常见说法、实时事实和冲突旧行编辑。

正向核对：新记忆模块、内部路由、代理、Android页面/仓库、布局、测试具有中文职责说明和关键分支注释；主状态/版本/outbox一起提交，补偿读取最新记录，Chroma仅保留memoryId、文本、向量及userId/version/expiresAt最小元数据。来源、证据、置信度和时间来自服务端；Android无示例业务记录兜底。删除与召回政策相对独立；生产索引故障日志带memoryId和异常类型，无私人正文。

注释仍不能弥补行为缺陷，例如“合法标签不能绕过此边界”与 B02/B03 的实际输出不符，修复时需同步中文说明与测试。未对旧基线 decisionNode/routerNode 或其他 Task 实施修改。

## 实际运行命令与结果

工具链：Python `C:/Users/caid0/anaconda3/envs/pinnT/python.exe`；JAVA_HOME `C:/Users/caid0/.jdks/ms-17.0.17`；Maven `D:/software/IntelliJ IDEA 2025.2.4/plugins/maven/lib/maven3/bin/mvn.cmd`；Android SDK `C:/Users/caid0/AppData/Local/Android/Sdk`；Maestro `C:/Users/caid0/.local/maestro/bin/maestro.bat`。账号及 JWT只从忽略目录私有文件读取，没有打印或提交秘密。

| 命令/工作目录 | 本轮实际结果 | 证据 |
|---|---|---|
| Agent最终快照：`python -m pytest tests -q -p no:cacheprovider --basetemp D:/project/-Demo-master/.runtime/task10-independent-r0/pytest-tmp`；MOBILE_PROJECT_ROOT=最终手机快照，PYTHONDONTWRITEBYTECODE=1 | exit0，402 passed、20 skipped，59.94秒 | E/pytest.log |
| 手机最终快照：显式JAVA_HOME、PYTHON_EXECUTABLE后 `mvn -f backend/pom.xml test` | exit0，221 tests、0 failures/errors/skipped，2分钟 | E/maven.log；快照target/surefire-reports |
| 手机最终快照android-app：设置ANDROID_HOME后 `gradlew.bat --no-daemon -Dhttp.proxyHost= -Dhttps.proxyHost= assembleDebug testDebugUnitTest` | exit0，BUILD SUCCESSFUL，177 tests、0 failures/errors/skipped | E/android.log；快照app/build/test-results |
| Agent工作区：`python -m tests.evaluate_memory_live --output .runtime/task10-independent-r0/live-basic-summary.json` | exit0，真实生产模型/MySQL/Chroma/Spring，12断言，run_completed；当前一次模型抽取1项 | E/live-basic.log与summary |
| Agent工作区：`python -m tests.evaluate_memory_live --states --output .runtime/task10-independent-r0/live-states-summary.json` | exit0，12在线断言；此次模型2项；真实普通pending和敏感pending状态 | E/live-states.log与summary |
| Agent根：`python .runtime/task10-independent-r0/probe_live.py` | 修正私有验收脚本后23检查中22通过、1失败；失败为真实代理保存实时事实，exit1 | E/live-independent.log与summary |
| Agent根：`python .runtime/task10-independent-r0/prepare_ui.py` | 生产Agent真实重启不复活；scrub保持；真实过期签名JWT访问记忆API=401；真实UI状态2项 | E/restart-api-ui-summary.json |
| `adb -s emulator-5554 uninstall com.fandazi.app`，核对包列表，再安装最终快照app-debug.apk | old app卸载成功；com.dirror.music不存在；新APK安装Success，哈希见版本表 | 本轮工具输出与APK文件 |
| `maestro --device emulator-5554 test --debug-output E/maestro-basic --test-output-dir E/maestro-basic <最终手机快照>/maestro/group-buying-10-memory.yaml` | exit0，真实读取/编辑/取消删除/确认删除/空态/返回 | E/maestro-basic.log |
| 同上，confirm目录及 `group-buying-10-memory-confirm-clear.yaml` | exit0，敏感取消与确认、普通确认、全部清空和空态 | E/maestro-confirm.log |
| 同上，guest目录及 `group-buying-10-memory-guest.yaml` | exit0，游客只有登录/设置，无AI记忆、订单或帮助入口 | E/maestro-guest.log |
| 核对8091进程为service.app:create_app后停止，运行私有 `E/ui-error.yaml` | exit0，加载失败、重试仍失败；无假空态 | E/maestro-error.log |
| 仅用 `C:/fdz-build/scripts/Start-Task8Services.ps1 -Service Agent`重启，再跑 `E/ui-recover.yaml` | exit0，真实恢复重试，失败/重试控件消失，读取空态 | E/agent-restart.log、E/maestro-recover.log |

在线脚本中的 FakeIndex+真实 MySQL 故障政策断言，与生产模型/真实 Chroma在线阶段明确分开。独立 probe_live 使用 dianping_intent内随机命名的3张同结构克隆记忆表及 E/chroma-private，仅本轮新用户；这用于防止生产后台消费者干扰故障注入，不冒充已对生产collection做破坏性故障验证。没有改原库存、订单、支付、退款或用户保留事实。

## Figma与真实截图

本轮经只读 get_screenshot 获取并亲自查看 Figma 文件 `FxsWKGs10z7BL1MhFAOqFN` 的191:2/15/27/39/61/83/105/111、192:2和34:2。没有调用写Figma工具；新派生页不冒称真人逐页批准。原图在 E/figma-<node>.png。

| 设计状态 | 本轮实际截图位置（均位于E） | 核对 |
|---|---|---|
| UI22A 191:2 列表 | maestro-basic/2026-10-03_034644/group-buying-10-memory/takeScreenshot/memory-confirmed-list.png | 返回/标题、真实偏好、来源状态、期限、编辑删除清空存在，无重叠。 |
| UI22B/C 191:15/27 | maestro-extra/2026-10-03_035647/ui-extra/takeScreenshot/memory-pending-sensitive-list.png；maestro-confirm/2026-10-03_035122/group-buying-10-memory-confirm-clear/takeScreenshot/memory-sensitive-consent.png | 普通pending与敏感pending正确；敏感独立同意弹窗、取消和确认实际运行。列表确认行动为同行文字操作，与设计满宽按钮有视觉差异，功能可点击无误确认。 |
| UI22D 191:39 编辑 | maestro-extra-retry/2026-10-03_035836/ui-extra/takeScreenshot/memory-edit-dialog.png | 正式基础Maestro真实修改成功；私有截图独占复跑exit0，亲看编辑标题、真实原值、保存和取消，无重叠，布局与设计语义一致。 |
| UI22E 191:61 删除 | maestro-basic/2026-10-03_034644/group-buying-10-memory/takeScreenshot/memory-delete-confirm.png | 删除标题、说明、确认和取消与设计语义相同，真实取消不删除。 |
| UI22F 191:83 清空 | maestro-confirm/2026-10-03_035122/group-buying-10-memory-confirm-clear/takeScreenshot/memory-clear-confirm.png | 不可撤销说明、确认、取消存在，真实清空后刷新。 |
| UI22G 191:105 空态 | maestro-basic/.../memory-empty-after-delete.png；maestro-confirm/.../memory-cleared.png | 真实空列表，非错误假装空态；空态字号/颜色与设计存在轻微差异。 |
| UI22H 191:111 失败 | maestro-error/2026-10-03_035313/ui-error/takeScreenshot/memory-agent-unavailable.png；maestro-recover/2026-10-03_035455/ui-recover/takeScreenshot/memory-agent-recovered.png | 真实服务断开/恢复；失败和重试可见，未沿用旧偏好或伪造成功。重试颜色为现有主题偏黄橙，列为视觉建议。 |
| 我的 192:2/游客34:2 | maestro-extra/2026-10-03_035647/ui-extra/takeScreenshot/memory-authenticated-profile.png；maestro-guest/2026-10-03_035742/group-buying-10-memory-guest/takeScreenshot/memory-guest-profile.png | 真用户名换行不溢出；记忆入口与四Tab存在，游客只有登录设置。既有帮助/设置项图标和排列与设计有差异，未发现重叠或阻塞点击。 |

## 首次失败、验收脚本修正与未运行项

- 产品首次独立失败：B01–B05保留在policy-negative.json；真实代理B03保留在两次live-independent日志。没有修复产品源码，不能写产品复验通过。
- Figma首次部分下载TLS握手失败，开启curl重试后原图全部取得，实际查看完成；不改设计。
- 私有政策脚本追加场景时误用Python保留字pass导致SyntaxError，保留 `E/policy-probe-harness-first-error.log`，修正私有脚本后13失败/1通过；原8条失败证据仍由首次结果确认。
- 私有在线脚本首次生命周期补偿误绑定重建前旧索引对象，产生NotFoundError；保留 `E/live-independent-first.log`与first-summary。修正独立对象的绑定后，实际30秒补偿通过，产品B03仍失败；未改变源码。
- 私有UI额外截图首次误用hideKeyboard关闭未打开键盘的编辑弹窗，取消按钮不存在；首次日志及截图保留 `E/maestro-extra-first.log`及maestro-extra目录。移除这条私有指令后单独复跑，尾部记录结果。其间启动游客流程与额外流程收尾存在运行重叠，首次额外失败不作为产品回归；复跑独占设备。
- pytest的20个跳过为既有Task2/Task4/Agent在线及Task8开发故障开关条件，本轮不启用危险历史写业务脚本，不将跳过算通过。Task10在线另行亲跑。没有递归执行docs测试，也没有执行用户禁止的历史Task8脚本。
- Android记忆页401跳转及登录返回本轮未在设备实跑；只实测真实签名过期JWT的API401，并核对failure分支。UI401不得写通过，主Agent修复后仍需本验收者补证。
- 本轮未运行lintDebug；交接已知5个既有lint错误归Task12，保留API27/min26主题、私有local.properties与旧门店/套餐/搜索tint问题，不称lint通过。
- 极长文本/字体放大/所有敏感类型并发、多进程高压力和真实生产Chroma停服尚未穷尽，不把有限样例写成全边界保证。ASR与核销延期，不作为已交付功能。

## 环境释放与复验门槛

最终仍为 **FAIL，阻塞5组未关闭**。主 Agent须修复B01–B05、补充相应中文注释和针对性回归，冻结新版本后交原验收者复验。复验须重新核对受影响源/配置/快照，跑失败样例与必要回归，并补Android401实际登录返回证据；源码和环境未变、未受影响的通过证据可注明版本与理由复用。

设备/服务释放时间及最终健康状态在尾部记录。释放后主Agent可以修复；本验收者不进入Task11、不提交或勾选计划。全部秘密与合成账户留私有.runtime，公共报告没有口令、JWT、API Key或真实私人记录。

### R0 最终收尾与释放

私有 `ui-extra.yaml`移除误用的hideKeyboard后，设备独占复跑，`E/maestro-extra-retry.log`为exit0；192:2登录后我的、191:15/27待确认和敏感列表、191:39编辑弹窗截图已亲看。首次私有失败和两份截图均保留，没有覆盖产品失败证据。

**2026-10-03 04:02:06 +08:00 完成最终环境检查，现明确释放 emulator-5554、8080 Spring、8091新Agent和相关服务使用权。** 8080接口可访问，8091健康返回group-buying-agent、sourceRoot为Agent项目、entryPoint为service.app:create_app；Agent已按指定启动器恢复，failureInjection=false。设备get-state=device，保留本轮最新APK；未打开Bluetooth，未更改8768图片服务。全部本轮测试/构建/验收命令已结束，无仍待收尾的验收会话。

最终结论仍为 **FAIL，5组阻塞；设备401登录返回待补证**。主Agent现在可以修复；保留本轮已通过证据，按受影响范围复验，不在旧冻结源上重复全量。不得把本报告中的局部通过改写成Task10通过。

## R1 原验收者定向复验

### R1 结论与版本

**R1 FAIL。B01–B05均已定向关闭，但设备401完整返回路径发现新阻塞B06，当前阻塞1组。需求符合性FAIL、代码质量FAIL、实际运行综合结论FAIL。** 上文R0结论、首次失败和证据不覆盖；本节为同一验收者重新取得的实际证据，不采用主Agent自测的413/20作为独立结果。

本轮Agent HEAD仍为 `163e8b5f7fb8249ed22ad8de1782a023963fdcee`，索引树为 `a35503b255541b19a3b7f0cb9d3a479524f1c825`；隔离源码 `D:/project/-Demo-master/.runtime/task10-delivery-r1/-Demo-master`。手机HEAD、索引树 `d4463f058842a6f05b39cb4ec50b29b071184981`、最终phone快照和APK SHA-256均与R0相同。

本轮证据根 `D:/project/-Demo-master/.runtime/task10-independent-r1`，下文简称 E1。读冻结修复代码和开发文档；`git diff --name-only <R0索引树> <R1索引树>`实测只变更 `memory/service.py`、`tests/test_memory_policy.py`、开发检查点。复验未修改源码、配置、Figma或其他文档，未提交、未派其他验收人；账号均本轮新Task10合成账户，不调用旧订单/库存等写业务接口。

### 源码闭合与证据复用

亲跑 `python .runtime/task10-independent-r1/reuse_probe.py snapshot`，最新Agent270个、未变手机1690个索引文件齐全；CRLF/LF规范化后无内容差异和缺文件。E1/snapshot-validation.json记录实际投影核对。最新冻结模块真实导入并运行下述46个pytest、原14个独立失败样例和8个附加回归，未依赖R0工作区遗漏代码。

按用户授权复用R0的手机Maven221、Android177及assembleDebug证据：手机完整索引树、源、构建配置、快照和APK未变，R1只改Python政策/测试及开发文档，没有影响Java/Kotlin编译。snapshot脚本读取旧XML统计属于版本复用，**不是R1重新执行Maven/Gradle**。R0逐屏Figma、3条正式Maestro及非401UI证据因手机源码/资源/APK未变保留，不重复无关全套。

R0删除墓碑/scrub、TTL、GET_LOCK、持久补偿、重启/独立重建和跨用户证据按未变schema/index/routes/app/对应仓储及补偿实现复用；R1影响的授权scope、编辑/确认冲突处理及recall预算已重新测试。没有再次操作R0克隆表/Chroma，更未重建生产集合。Task9、ASR、核销与Task11不进入本轮。

### B01–B05 定向复验结果

| 阻塞 | 本轮实际结果 |
|---|---|
| B01 敏感原文缩短/误标签 | 原失败精确输入taste/花生/花生及哮喘均pending_sensitive；真实MySQL记录及Spring列表为allergy/sensitive；普通confirm=false返回409，独立confirm=true返回200并生效；编辑新敏感值重新pending_sensitive且不召回。PASS。 |
| B02 英文秘密与混排API Key | 原password/secret冒充taste和编辑样例均拒绝；真实Spring对password/secret/API Key是…编辑均409，原值和version未变；缩短证据为普通abc测试时原文password仍拒。PASS。 |
| B03 实时价格/支付事实 | 原样例均拒绝；真实Spring编辑实时价格88元和订单已支付返回409，原条目不变。原文含事实但候选只含88元/88也拒绝。PASS。 |
| B04 否定授权 | 原“我不希望你记住…”不保存；新增否定保存/记下回归及真实MySQL生产政策检查通过。PASS。 |
| B05 冲突旧值复活 | 原旧conflict纠正场景只召回“不喜欢粤菜”；真实Spring纠正旧冲突条目后新粤菜变conflict，同key只有一条confirmed；旧version重试409。另确认历史pending残留也会停用其他confirmed。PASS。 |
| JSON预算必要回归 | 原画像完整JSON496字节；边界按64/128/256/512预算分别输出2/105/208/512字节，包含括号及分隔符。PASS。 |

### 本轮亲跑命令与结果

| 命令及环境 | 实际结果 | 私有证据 |
|---|---|---|
| Agent根：`python .runtime/task10-independent-r1/reuse_probe.py policy`，仅在内存中切换原独立脚本的导入快照/输出路径 | exit0，原14项独立检查全部PASS；R0脚本和失败文件未覆盖 | E1/policy-negative.json、policy-run.log |
| 最新Agent隔离根：`python -m pytest tests/test_memory_policy.py tests/test_memory_routes.py -q -p no:cacheprovider --basetemp D:/project/-Demo-master/.runtime/task10-independent-r1/pytest-tmp` | exit0，27 passed，1.08秒 | E1/pytest-target.log |
| 同根：`python -m pytest tests/test_agent_service_api.py tests/test_agent_service_reads.py tests/test_agent_service_dag.py tests/test_service_mysql_settings.py -q -p no:cacheprovider --basetemp D:/project/-Demo-master/.runtime/task10-independent-r1/pytest-engine-tmp` | exit0，必要服务/工作流回归19 passed，6.89秒 | E1/pytest-engine.log |
| Agent根：`python .runtime/task10-independent-r1/probe_extra.py` | exit0，缩短隐私/事实证据、confirm冲突处理、完整UTF-8预算共8项PASS | E1/extra-summary.json |
| Agent根：`python .runtime/task10-independent-r1/probe_api.py` | exit0，22项实际检查PASS；生产模型NDJSON run_completed，Spring可读confirmed；人为误标候选走生产政策及真实MySQL，未冒充模型自己产生误标 | E1/api-live.log、api-summary.json |
| `Start-Task7Services.ps1 -Service Spring -JwtExpirationMinutes 1` | 真实Spring普通JWT一分钟；default profile；seed/fixture/failure关闭 | E1/spring-1min.log、指定启动器源码 |
| emulator-5554卸载旧com.fandazi.app、确认干扰包不存在、重装同哈希最新隔离APK | Success；APK与R0完全相同，遵守每轮卸载安装约束 | 本轮工具输出和APK哈希 |
| `maestro --device emulator-5554 test --debug-output E1/maestro401-prepare --test-output-dir E1/maestro401-prepare E1/memory401-prepare.yaml` | exit0，正常登录，停在我的页；准备后再等待65秒，未改设备令牌 | E1/maestro401-prepare.log、expiry-checkpoint.json |
| 同上return目录与 `E1/memory401-return.yaml` | **exit1**：真实401、正式登录、自动恢复记忆和读取真实川菜均成功；随后返回落到旧登录页，profile_settings_entry断言失败 | E1/maestro401-return.log、截图、层级及HTTP证据 |
| `Start-Task8Services.ps1 -Service Spring` | 已恢复正常60分钟JWT，failureInjection=false；不准备旧业务夹具 | E1/spring-restore60.log |

Python仍为 `C:/Users/caid0/anaconda3/envs/pinnT/python.exe`，每个命令设置PYTHONDONTWRITEBYTECODE=1；JAVA_HOME、SDK、Maestro工具链沿R0。凭据只由PowerShell读取E1/account-private.json并传环境变量，未打印账号口令/JWT。

本轮测试性生产政策对象由最新隔离模块装配，使用该快照独立Chroma目录；Spring管理请求及NDJSON生产模型阶段使用8091真实正式服务。二者明确区分，不能把本地政策对象的索引冒称生产collection。生产集合额外只读核对结果在收尾补充。

### 新阻塞 B06：401重新登录后返回旧登录页

**P1，Task10记忆页认证后的导航闭合失败。** 精确流程：我的页已登录 → JWT自然过期 → 点击AI记忆 →真实GET401 →正式登录成功 →自动恢复AI记忆、真实GET200和川菜 →点击memory_back →旧登录页出现，仍显示“跳过登录”，没有正常的我的/已登录导航。

这不是要求页面必须退回某一特定已登录Tab的测试偏好：实际落在认证页，且刚刚已成功认证。失败截图亲看为登录/注册表单和跳过登录；记忆页返回动作没产生新HTTP401。Spring日志：04:12:42登录200、04:14:09记忆GET401、04:14:29登录200及记忆GET200。恢复列表截图生成于04:14:31；返回失败截图04:14:51，仍早于04:15:29这一分钟JWT有效期结束。因此不能用再次自然过期解释旧认证页。

定位：冻结手机 `MemoryFragment.kt:29`返回直接popBackStack，`:113`调用openPurchaseLogin；`MainActivity.kt:108`登录返回只pop当前authFragment，`:123`会话状态另行导航auth，`:141`/`:152`同样维护受保护登录。源码提示需核对状态导航与受保护入口是否留下多份认证目的地；重复auth栈是待主Agent核实的原因推断，**实际错误返回已经由设备证明**。验收者不修复，不削弱最终断言获得通过。

实际截图均位于E1：

- `maestro401-prepare/2026-10-03_041208/memory401-prepare/takeScreenshot/memory401-before-expiry.png`。
- `maestro401-return/2026-10-03_041358/memory401-return/takeScreenshot/memory401-formal-login.png`。
- `maestro401-return/2026-10-03_041358/memory401-return/takeScreenshot/memory401-original-entry-restored.png`。
- `maestro401-return/2026-10-03_041358/memory401-return/screenshots/step-021-assertCondition-com.fandazi.appid_profil.png`和对应screen-hierarchy JSON。
- `http401-evidence.log`、`android-session.log`；没有令牌、密码或用户原始请求正文。

### R1 未运行、遗留及复验门槛

本轮未重复Agent全部tests、Maven全套、Android全套、正式3条已通过Maestro和Figma下载；依据版本/影响范围复用上列独立证据，主Agent413/20仅背景。未运行项没有伪记为本轮通过。R0的20项在线开关跳过、Task12已有lint遗留和ASR/核销延期保持原记录；未对已知全局lint写通过。

B01–B05已关闭，B06仍阻塞；不能整体PASS或进入Task11。主Agent修复401认证返回栈后，原验收者须重跑自然过期完整路径、正常记忆返回及受影响认证/导航必要回归，并核对新的手机投影构建/APK/Figma相关证据。未受影响的R1政策/API通过证据可以注明同源/同配置理由复用，无需重复无关全量。

R1最终释放时间、健康状态和额外生产索引只读结果在尾部记录；本节不更改R0历史FAIL。

### R1 收尾与环境释放

亲跑 `python .runtime/task10-independent-r1/verify_production_index.py`，exit0；只读本轮合成用户对应ID，真实生产Chroma包含生产NDJSON生成的confirmed记录、向量1536维、owner元数据正确。结果E1/production-index-summary.json。没有删除/重建生产collection或操作R0私有克隆表和目录。

**2026-10-03 04:20:12 +08:00完成最终健康检查并明确释放 emulator-5554、8080 Spring、8091新Agent及相关服务使用权。** Spring已按Start-Task8恢复普通60分钟JWT、seed/fixture/failure关闭，真实接口可访问；8091健康为新group-buying-agent正式入口；设备device，保留同哈希最新APK，Bluetooth未打开，8768未修改。全部本轮命令已结束，两仓索引树保持本节冻结值。

**R1最终FAIL，阻塞1组B06；原B01–B05全部关闭。** 主Agent现在可修复认证返回路径；本验收者不实现修复、不提交、不进入下一Task，保留证据等待同人定向复验。

## R2 定向复验：导航R3修复源

**PASS。需求符合性PASS、Task10范围代码质量PASS、实际运行PASS，当前阻塞0。** 同一唯一独立验收者亲跑本节构建、设备流程和数据核对；R0/R1历史FAIL不修改，B01–B05在R1关闭，B06在本轮关闭。主Agent导航R2返回首页的失败与R3自测只作为修复历史，未替代独立设备结果。

### 版本与源码闭合

- 手机HEAD仍为 `8742af81e370b3927266cc308c79a7ce4e9e5353`，冻结索引 `fe7d4daf75f5cc3da8f80db5b3f2d31e7528a02a`，验收隔离根 `C:/fdz-build/.runtime/task10-delivery-r3fix/phone`。
- Agent HEAD仍为 `163e8b5f7fb8249ed22ad8de1782a023963fdcee`，当前索引 `32ff4052da86bab2edc15a47804b81b749a3c586`；与R1索引 `a35503b255541b19a3b7f0cb9d3a479524f1c825` 比较仅开发记录变更，产品仍为R1源。产品投影沿用 `D:/project/-Demo-master/.runtime/task10-delivery-r1/-Demo-master`。
- 本轮证据根 `D:/project/-Demo-master/.runtime/task10-independent-r2`，简称E2。新APK SHA-256为 `5018C2147DE00E4DC1309E46892183F5C1265BA125CBB3181F422682C643203B`。
- 亲跑手机完整Git索引blob核对：1690文件，缺失0、实质差异0，1273文件仅CRLF/LF。中文文件路径按原始UTF-8处理；不依赖工作区的延期QR或未提交ProfilePresentation。手机相对R1只变更MainActivity.kt，导航XML/记忆布局与资源未变；没有git add全nav或全仓，没有回滚dirty。
- 正式Agent工作区与R1投影规范化比较267项无差异；单列排除原保留的UI spec脏改和历史RAG SQLite运行数据，不将它们冒称本轮同字节。新记忆索引使用独立`.runtime/memory-chroma`装配，不使用历史RAG库。E2/deployed-product-check.json、agent-delta.txt及phone-delta.txt记录核对结果。

### 需求、质量与实际运行

| 验收维度 | 本轮结果 |
|---|---|
| 需求符合性 | 普通记忆真实读取及返回我的PASS；自然401正式登录、恢复本人真实记忆、返回我的PASS。原B06关闭，不以仅恢复列表或退回首页代替完整返回。共享购买游客登录和自然401数量2恢复及取消PASS。B01–B05按同产品源复用R1定向及真实接口证据。 |
| 代码质量 | 新增来源页面/参数在注销前复制，认证成功清除auth及旧目标，重建来源与目标；singleTop认证入口及保存状态都有中文决策说明。只保留资源引用和数量，不把身份、旧报价金额/授权当导航事实；目标重新读取服务端。新APK实测源参数未丢失、旧认证页未回退。范围内PASS；不代表全局lint通过。 |
| 实际运行 | 最新投影强制重编译、177单测0失败；5条最终设备阶段全部exit0。真实access日志分别证明记忆GET401及购买POST401，重新登录和重新读取/报价200。数据库证明所有既有套餐库存/版本/价格及既有订单集合不变、克隆库存仍50。PASS。 |

### 亲跑命令与实际结果

以下命令的Python使用 `C:/Users/caid0/anaconda3/envs/pinnT/python.exe`（3.10.19），JAVA_HOME为 `C:/Users/caid0/.jdks/ms-17.0.17`（17.0.17），SDK为 `C:/Users/caid0/AppData/Local/Android/Sdk`，Gradle wrapper为8.13；Maestro使用交接指定安装。凭据仅私有读取与运行器变量传入，公共报告没有私有账户值、口令、JWT或密钥。

| 命令/操作 | 实际结果及证据 |
|---|---|
| 新手机投影android-app：`gradlew.bat assembleDebug testDebugUnitTest --no-daemon` | exit0但45项UP-TO-DATE，仅作为初次构建记录，不当成本轮新单测证据；E2/android-build.log。 |
| 同根：`gradlew.bat assembleDebug testDebugUnitTest --no-daemon --rerun-tasks` | exit0，45项实际执行，BUILD SUCCESSFUL，1分4秒；XML汇总177 tests、0 failures/errors/skipped。E2/android-rerun.log。 |
| `python E2/check_snapshot.py` | exit0，1690文件齐全、新单测177及新APK哈希；E2/snapshot-validation.json。 |
| `python E2/check_deployed.py` | 最终exit0，267项同R1产品内容；原两项非产品dirty比较失败单列保留。E2/deployed-product-check.json。 |
| adb卸载com.fandazi.app，分别核对com.fandazi.app/com.dirror.music包列表，再安装新投影APK | 卸载Success，两次列表均空；安装Success。emulator-5554为device，未开启Bluetooth。 |
| `Start-Task7Services.ps1 -Service Spring -JwtExpirationMinutes 1` | 启动健康，普通default配置；seed/fixture/failure关闭，未伪造401。E2/spring-1min.log。 |
| 私有运行器：`E2/run-flow.ps1 -Flow E2/memory-prepare.yaml -Label memory-normal-prepare` | exit0；正式登录、我的→记忆，真实川菜可见，返回我的设置入口可见。E2/result-memory-normal-prepare.json及maestro-memory-normal-prepare目录。 |
| 同运行器，Flow为原 `E1/memory401-return.yaml`，Label为memory401-return | **exit0，原失败流程完全保留，包括最终profile_settings_entry断言。** E2/result-memory401-return.json及maestro-memory401-return目录。 |
| 初始化既有私有DB环境后：`python E2/clone_purchase.py prepare` | 仅插入本轮新克隆门店/套餐，旧库存/价格/版本/订单只读快照；未运行任何历史Task6业务写脚本或Task8危险脚本。 |
| 私有运行器，`-Purchase -Flow E2/purchase-guest.yaml -Label purchase-guest-retest` | 最终exit0；游客浏览克隆套餐→正式登录→原套餐新报价→取消→原门店原套餐可见。首次非法UUID夹具失败保留，见下。 |
| 私有运行器，`-Purchase -Flow E2/purchase-expiry-prepare.yaml -Label purchase-expiry-prepare` | exit0；真实本人报价，数量2、总价180元；完成后自然等待65秒，再启动下一阶段。E2/purchase-expiry-checkpoint.json。 |
| 私有运行器，`-Purchase -Flow E2/purchase-expiry-return.yaml -Label purchase-expiry-return` | exit0；真实下单入口401→正式登录→原套餐、数量2及总价180元新报价恢复→取消→原套餐详情。不执行成功下单/支付。 |
| 私有DB环境：`python E2/clone_purchase.py verify` | exit0；oldDealsUnchanged/allOrdersUnchanged/cloneInventoryUnchanged均true。E2/purchase-data-summary.json。 |
| `Start-Task8Services.ps1 -Service Spring`，随后 `python E2/check_restored.py` | exit0；普通60分钟恢复、failureInjection=false；新真实登录JWT生命周期3600秒，memoryHTTP200、agentHTTP200。E2/spring-restore60.log、restored-health.json。 |

Maestro实际底层命令由私有run-flow.ps1运行：`maestro --device emulator-5554 test --debug-output E2/maestro-<label> --test-output-dir E2/maestro-<label> <flow>`；登录和资源变量由私有运行器传入。所有设备流程顺序独占，没有并行操作设备。

### B06复验及截图

记忆真实access日志：04:50:31登录200，04:50:36记忆GET200，04:51:45记忆GET401（签发后74秒自然到期），04:52:06登录200及记忆GET200；完整return于04:52:11结束，仍在新JWT一分钟内。实际列表截图为真实川菜，返回截图为已登录我的页，不是旧auth或首页。E2/http-evidence.log只含时间、方法、路径和状态。

购买真实日志：04:56:00登录200，04:56:08/11报价200；04:57:26下单POST401，04:57:46重新登录200并重新报价200，04:57:51取消路径完成。原请求没有创建订单，数据库集合校验补证，不仅依赖界面判断。

已亲看以下新APK截图，均在E2私有目录；公开报告仅列路径，不嵌入含合成账号的截图：

- `maestro-memory-normal-prepare/2026-10-03_044953/memory-prepare/takeScreenshot/memory-normal-real-list.png`及`memory-normal-back-profile.png`。
- `maestro-memory401-return/2026-10-03_045138/memory401-return/takeScreenshot/memory401-original-entry-restored.png`，以及`memory401-back-profile.png`。
- `maestro-purchase-guest-retest/2026-10-03_045430/purchase-guest/takeScreenshot/purchase-guest-login-restored.png`及`purchase-guest-return-original-store.png`。
- `maestro-purchase-expiry-return/2026-10-03_045721/purchase-expiry-return/takeScreenshot/purchase-natural401-original-quantity2-restored.png`及`purchase-natural401-cancel-back-deal.png`。

记忆列表新截图与R0已取得的191:2设计图重新核对，返回后的我的页与既有192:2体系一致：结构、真实状态、返回及可点击操作无新增缺失/重叠。布局与资源未变，其余191:15/27/39/61/83/105/111及游客34:2逐屏证据按同源复用；没有重新下载或写Figma，也不冒称派生页新增真人审批。购买克隆的原图片字段为空，显示真实未知占位，本轮不伪造资源图片。

### 首次失败与未重复项

- R0政策失败、R1旧auth返回失败全部保留；主Agent导航R2退回首页失败仍在开发记录及其私有导航证据，不冒称本验收者测试了该中间版本。
- 本轮首条购买guest失败：克隆门店/套餐用了非UUID，导致Android严格UUID解析将目录转失败，尚未进入购买。只通过`clone_purchase.py repair-private-ids`纠正本轮新两行标识，未修改产品或既有数据；同流程复验exit0。E2/maestro-purchase-guest首次日志、失败截图和result均未覆盖。
- 首次等待记录PowerShell混用DateTime/DateTimeOffset发生类型错误；真实access日志仍证明自然过期74秒，未修改token/时间或注入失败。E2/expiry-checkpoint.json按实际运行起止和HTTP时间记录；购买阶段改为同类型计时并实际自然等待。
- 首次部署文件核对直接SHA受CRLF差异影响；规范化后仅发现原UI spec与历史RAG库dirty。E2/deployed-code-check.json、deployed-code-check-normalized.json保留；范围区分后的267项一致。手机完整索引核对不排除任何文件。
- 本轮未重复全量pytest/Maven221及R1政策/API脚本：Agent产品、Spring Java代理源码/配置未变，R1的14原失败样例、27政策路由、19服务回归、8边界、22真实接口及生产1536维向量核对按同版本复用；不是本轮重新执行。R0的TTL、GET_LOCK/版本、跨用户、删除scrub/墓碑、重启/独立重建和30秒持久补偿证据同理复用。
- 非受影响的正式记忆编辑/删除/clear/pending/sensitive/guest、Agent断开错误重试恢复及Figma逐屏证据复用R0；本轮重新测试MainActivity影响的普通返回、401返回及购买认证链路。未重复完整交易支付、业务写边界或Task9。
- 既有20项在线条件跳过仍单列，不算通过；Task10对应在线功能已有R0/R1实证。lint已有5项错误仍归Task12，本轮未跑lint且不写通过。ASR/核销延期、多进程高压力及极端字体/文本穷尽测试未运行，不冒称通过；这些不改变本次Task10适用范围阻塞0结论。

本轮未修复或提交实现，只写本报告及私有.runtime；未操作生产Chroma集合或R0克隆记忆表。环境释放的最终时间与状态另记如下。

### R2 最终收尾与释放

**2026-10-03 05:02:01 +08:00最终设备/索引检查完成，本轮现明确释放emulator-5554、8080 Spring、8091新Agent及相关服务使用权。** Spring已按Start-Task8恢复普通60分钟、seed/fixture/failure关闭；亲验新签发JWT为3600秒，记忆HTTP200、Agent健康HTTP200。手机device，Bluetooth值0，com.dirror.music仍不存在；设备安装base.apk SHA-256与本轮隔离产物5018C214…643203B完全相同。Maestro版本2.8.0，ADB1.0.41/36.0.0-13206524。

全部本轮构建/测试/验收命令均已结束。两仓索引仍为本节冻结值，原dirty保留。8768图片服务本轮未操作，收尾未发现本地监听，不宣称其健康；此次Task10记忆/导航适用实测不依赖该端口，没有因此跳过必测路径。私有克隆行和证据保留，不对既有业务做清理或恢复写回。

**Task10本次最终独立PASS，B01–B06全部关闭，适用范围阻塞0。** 原R0/R1 FAIL和主Agent中间导航失败均保留。主Agent可按已验收精确索引办理提交闭合；本验收者不提交、不勾选计划、不跨Task，等待主Agent。
