# Task12 R6 独立复验报告

日期：2026-10-03。唯一原验收者 Archimedes 延续 R1–R5；未另派 Agent。所有辅助、运行及证据仅写本轮忽略的 `.runtime/task12-independent-r6`，产品/配置/文档/Figma/INDEX 未改，未 stage/commit/checkoff。

## 最终结论

**FAIL；开放阻塞 1 项：T12-IND-06。IND01–05 均关闭。** IND05 已使用最终INDEX独立构建APK亲跑复验；R5完整99一次自然exit0保留，不冒称本轮重新运行完整99。R6正式副链前七阶段exit0，记忆尾段首次断言失败、整体exit1。真实公开评测10条已完成。

| 验收轴 | 结论 | 边界 |
| --- | --- | --- |
| 需求符合性 | FAIL（仍待完整副链/必要尾项） | 认证及昵称修复通过；正式记忆尾链竞态导致普通保存/清空未完成 |
| 代码质量 | FAIL（交付控制链可靠性） | Android180、Java163、lint0error及局部修复通过；Maestro等待/选择器不能可靠证明真实完成 |
| 实际运行 | FAIL，已有通过保留 | R5自然完整99复用；R6认证、七异常阶段、10评测已实跑，不能拼成正式副链整体通过 |
| 拟交付源闭合 | PASS（源码/构建/镜像来源范围） | INDEX逐文件/ZIP核对2027文件、独立Android/Maven/Spring镜像；不替代未完成运行 |

## T12-IND-06

问题位于隔离交付源 `maestro/group-buying-10-memory-confirm-clear.yaml` 第22–25行。敏感弹窗请求中，背景“确认敏感保存”被遮挡，`notVisible`提前成立；下一次无ID的“确认保存”匹配到**仍存在、enabled=false的敏感弹窗按钮**，未点普通候选行。随后普通确认标题断言失败。**这是正式控制流程的时序/选择器问题，不误报为记忆接口故障或错误保存。**

- 19:04:03.767：负面等待已完成；19:04:03.939：日志匹配 `com.fandazi.app:id/memory_dialog_confirm`，`enabled=false`；19:04:23.061：普通确认标题断言失败。
- 原正式失败日志：[尾段日志](C:/fdz-build/.runtime/task12-independent-r6/side-r6-r2/group-buying-10-memory-confirm-clear/maestro.log)。原截图/层级/commands/logcat全部保留在该流程 `2026-10-03_190302` 子目录，不覆盖首次失败。
- 真实API当前状态：敏感项 `confirmed/version2`，普通项 `pending/version1`。敏感取消/实际保存成功；普通保存及清空未执行。不删除已确认项、不重置候选状态。
- 新只读诊断在稳定列表按 `memory_confirm` 点击，可正常打开普通确认并取消，前后API事实相等，exit0：[诊断](C:/fdz-build/.runtime/task12-independent-r6/memory-diagnosis.log)。它只定位问题，**不替代正式副链通过**。
- [截图对照](C:/fdz-build/.runtime/task12-independent-r6/pairs-memory-failure-r6.png) 包括真实敏感确认层、稳定普通确认层和三种异常。候选整屏不因弹窗截图自动计PASS。

主修复应等待真实提交完成、确认层消失和列表可操作后，再以列表控件身份选择普通候选；普通提交后清空也须核对真实完成，不放宽业务断言、不用假响应/任意睡眠掩盖未完成。冻结期间验收者未改该产品控制源。

## IND05 关闭

最终APK实际使用 `fragment_auth_exact.xml`：当前Figma34:43/34:60的表单主体、品牌与模式切换成立，无旧星图/浮卡；登录无nickname，注册nickname可选，未见结构缺失或重叠。[当前Figma/设备对照](C:/fdz-build/.runtime/task12-independent-r6/pairs-auth-r6.png)。本轮重新只读获取两个Figma截图，未修改设计。

正式 `group-buying-12-register.yaml` 使用验收者随机新账号/昵称，等待真实用户名控件后截图；真实注册成功进入My，显示服务端返回昵称。独立API登录、`users/me`与13307真实持久值一致。另一新账号不传nickname成功，返回NULL；V15迁移记录成功。旧三参兼容和旧adapter拒绝静默丢失也随独立测试执行。

私有只读返回专项实际通过：注册mode→login、startup→guest、protected→navigateUp原My。两新账号真实登录流程exit0。四设备阶段和后端事实：[认证摘要](C:/fdz-build/.runtime/task12-independent-r6/auth-result-safe.json)。登录/注册/真实昵称不是主Agent自测证据。

## 源码与构建

Agent HEAD `563f3a6a9b03270f204799701d88a2490a9af685`，INDEX `54a2d6944c2a33fc614a14c9c70c15f8eca12375`；Phone HEAD `e3687a6d81436df6fc576397c4d7b4473ebeb15d`，INDEX `66f633d2d3f043f248c253040bf804c8fa93f161`。开始/结束核对INDEX和原巨大dirty一致。

用交付 `Export-DeliverySnapshot.ps1 -GitRoot ... -Destination ...` 导出全新 `source/-Demo-master`、`source/phone`与ZIP，预存拒绝覆盖。逐条tree/blob、导出/ZIP字节核对**2027文件，失败0**；仅允许Git归档CRLF→LF无损转换。证据 `source-audit-r2.json` 文件名沿用辅助历史名称，内容为本轮R6。

- Agent ZIP SHA256 `b42f8933b9af8d48a81cda3977db6fac9572f83297dceea9071d385dfe762b23`。
- Phone ZIP SHA256 `d1016954cc63298253644ceb2ff1d6a019c3bf65296343e4cd2ea050ec8e9ccf`。
- 本轮独立APK SHA256 `f0353c70c9c82e524068fc70f8551a09f7afe8561ccef95d544809dd2dd50884`；设备安装文件hash相同。先卸载旧com.fandazi.app/com.dirror.music、确认不存在，再安装本轮APK，非主构建。
- 正式主链递归19、连同副链26引用均闭合，无缺失；Android/XML/资源与后端契约由本轮编译核对，不借dirty、私有browse-api或延期QR导航。

本轮变更blob清单、两仓ZIP/树、实际测试计数：[build-summary.json](C:/fdz-build/.runtime/task12-independent-r6/build-summary.json)。相对R5包括认证/session/Profile、真实后端昵称协议/实体/V15、非UI契约测试、正式register及RunFull随机昵称；Agent仅开发记录/历史报告。

## 命令与实际结果

指定pinnT Python、ms-17.0.17 Java17、用户SDK及固定emulator-5554；构建参数与日志保留本轮私有目录。

| 本轮亲跑 | 结果 |
| --- | --- |
| `audit.py sources/before/final`、`facts_legacy.py` | exit0；2027文件/40表摘要；旧列投影兼容与旧nickname NULL实证 |
| Maven `mvn.cmd test`（隔离backend） | **163/163**，0fail/error/skip；67历史退役测试排除，不算通过 |
| `gradlew.bat testDebugUnitTest lintDebug assembleDebug` | **180/180**，0fail/error/skip；lint **0errors/653warnings**；assemble exit0 |
| Gradle附加参数 | `--max-workers=1 --no-daemon -Dhttp.proxyHost= -Dhttps.proxyHost= -Dhttp.proxyPort=0 -Dhttps.proxyPort=0 -PdebugApiBaseUrl=http://10.0.2.2:18080/api/`，PS数组正确独立引用 |
| `python -m unittest discover -s scripts -p test_full_regression_guard.py -v` | 3/3，exit0 |
| `compose.ps1 -Mode build/default` | 新隔离Phone上下文真实build Spring并up；固定fandazi-t12，exit0，不down-v、不动3306 |
| `auth_verify.py` | 正式register、返回专项、昵称登录、NULL登录均exit0；真实保存/回传一致 |
| 正式 `Run-IntegrationSideChains.py --fixtures ...side-fixtures-private.json --apk ...app-debug.apk --evidence ...side-r6-r2` | 七阶段exit0，敏感确认已执行；记忆普通确认首次FAIL，整体exit1，finally已恢复 |
| `python -m evaluation.runner --backend http://127.0.0.1:18080 --cases evaluation/scenarios.json --output ...evaluation-private-r6.json` | 10条真实公开网关，exit0；`evaluation_recompute.py`独立复算exit0，不等同10条目标全成功 |
| `diagnose_memory.py`、`vector_readonly.py` | 稳定普通确认打开/取消事实不变；当前MySQL/Chroma只读一致，见下方边界 |
| 来源/事实/冻结/环境收尾 | `source_runtime_checks.py`、`check_services.py`、`finalize_r6.py`均exit0 |

653 warnings明确非零，比R5 640增加13；含新增认证布局问题及原成功bitmap/layout问题，完整稳定问题ID/消息/位置差异保留 `source-runtime-closure.json`，不冒称零警告。

## 证据复用与首次失败

Agent产品/配置/测试、评测/契约blob未变，沿R1独立 **421passed/20条件skip**及真实Agent镜像build复用。20跳过：service E2E4、service1、Task2 fixtures7、Task2 pages2、Task4 browse3、Task8 support3，仍不算通过。后端有增量，本轮已重跑163，不仅引用R1的160。

R5 **完整99一次自然exit0**与浏览/购买qty2/付款两券/退款/反馈/评价/非认证聊天及UI证据保留。相关业务代码/XML/模型/阈值/配置blob不变；新认证/session/Profile及后端昵称已本轮实际验证。**R6未重新运行完整99，也未再购买R5库存2套餐。** 原R1–R5首次失败/修复/定向复验报告与交易永久保留。

本轮辅助与环境首次失败也保留，不误报成产品缺陷：

- 首次安装辅助把卸载后 `pm path` 无包的正常exit1当异常，未进入产品流程；改私有辅助为检查stdout，原 `auth-controller.log`/install.log留存，第二次四认证阶段自然exit0。
- 首次副链使用零订单新purchase，不满足正式恢复断言需要订单的前置；在后续阶段前停止唯一副链子进程并finally恢复。保留 `side-wrapper.log`/`side-precondition-stop.log`。第二次以R5已消费订单做**只读**异常检查，R6新no_orders负责记忆，前置API证明订单1/库存2，未重购。
- 本地Chroma SDK首次被继承HTTP代理返回502，未完成只读核对；保留 `vector-readonly.log`。仅给辅助进程 `NO_PROXY=127.0.0.1,localhost` 后只读重跑exit0，不改服务/产品代理配置。
- 第二次正式副链IND06断言失败，绝不删除失败目录、改原日志或用诊断exit0覆盖整体exit1。

## 公开评测

全部为验收者新合成reviewable身份；`EVALUATION_LOGIN_FILE`私有账号文件、`EVALUATION_AGENT_DB_URL`仅13308进程环境。plan只读布尔投影，未输出token、资源/grant或聊天正文。合法版本 **gateway-goal-v2**，完成终态与目标匹配分开，未使用旧gateway-r1/R2结果冒称通过。

| 维度 | 正确/实际分母 | 未声明、不适用 | 缺失观测 |
| --- | --- | --- | --- |
| intent | 7/8 | 2 | 0 |
| composite | 10/10 | 0 | 0 |
| dag | 1/1 | 9 | 0 |
| tools | 3/5 | 5 | 0 |
| confirmation | 1/1 | 9 | 0 |
| memory | 1/1 | 9 | 0 |
| cards | 2/2 | 8 | 0 |
| task_success | 8/10 | 0 | 0 |

终态workflow_completed **10/10**不等于goal **8/10**。通用退款FAQ误路由refund_after_sale；复合优惠券工具误list_user_vouchers而非query_coupon，保留这两个语义差距，不改标签/prompt/state/阈值/model让其通过。用户已明确此有限样本偏差及观察耗时不是新的强制调优阻塞。

全样本P50 **9126.954ms**、P95 **11659.727ms**；首事件10样本P50 **94.079ms**、P95 **1892.310ms**；简单9样本P95 **11081.952ms**；复合仅1样本约 **11885.122ms**。简单P95超过8s、首事件P95超过1s观察目标，不能宣称性能达标。**未运行压力/并发/生产SLA、本地规则生产终结耗时**。[逐案例及分母复算](C:/fdz-build/.runtime/task12-independent-r6/evaluation-safe-metrics.json)。

## UI矩阵与未测

[128状态映射](C:/fdz-build/.runtime/task12-independent-r6/UI-state-results.json)：**35 PASS、83 PARTIAL、5 NOT_RUN、4 DEFERRED、1 SUPERSEDED**，不自动PASS活动Frame，不把PARTIAL/NOT_RUN累加到通过。认证/My/游客及三类错误使用R6最终APK截图；其余不受影响R5截图标明来源与blob复用边界。

PARTIAL保留共用评分/原因/分类控件的已跑操作，以及特有组合未独立截图边界；普通候选只诊断打开/取消、敏感候选有实际确认层/保存事实，不冒称整屏全通过。真正独特尾项仍待实际补测。

5项NOT_RUN：125:3可评价订单全屏；191:83清空；191:111记忆错误/恢复；56:2空AI；56:46处理中。额外脚本/YAML虽已准备，但IND06后未执行，不算证据。191:39编辑此前实际保存、但完整弹窗补图仍PARTIAL；56:404套餐上下文回指示例等具体边界保留原reason。

延期31:96/31:314二维码/核销，90:7/90:41退款完成/拒绝预留；29:2历史重复由64:225主设计替代。ASR未部署，不把麦克风或文本当语音验收。

## 安全与事实

R6开始40表 **8633行**，收尾 **8836行**；按旧列投影逐主键核对开始全部行以及R1原始7837/R5历史8336，**修改0、删除0**。旧app_users的新nickname独立证明NULL，不因迁移改变序列化就放弃其它列检查。首次未投影摘要保留 `facts-before-unprojected.json`，正确投影基线独立重新保存。[事实摘要](C:/fdz-build/.runtime/task12-independent-r6/facts-protection.json)。

R6新购买夹具仍 **0订单/库存4**，reviewable未评价；R5库存4→2及原Task8库存71→70/保留订单全部保留。新增203行来自允许的合成夹具、独立认证、聊天/审计等本轮事实，不触原3306、不删老夹具。

当前MySQL记忆12行，有效confirmed6/Chroma6，owner/version一致，outbox0，无pending/deleted/orphan活跃向量。本轮 owned confirmed2/pending1。该只读核对**不等于本轮已实际执行删除/清空及跨用户写入拒绝**；这些尾项尚未完成。原R5 401/跨用户订单/退役入口拒绝证据按未变Security/JWT/业务blob保留，本轮内部无JWT401又亲查；不借此推断未跑记忆写隔离。

Agent镜像63文件与新隔离源匹配；Spring是本轮从隔离源独立新build。真实图片JPEG/source核对通过。生产RuleGate默认shadow，无人工审批路径或自动批准；日志human_approval_required28次，本轮意图审计新增14条，local_rule终结0，阈值0.80/0.10不变。1120规则未经真人批准，不为了低延迟自动启用。

## 文档回写与环境释放

用户只读指出的非阻塞文档后续项单列：integration-deployment.md的业务Flyway说明需从V1–V14补为含V15；计划末尾旧“本轮只至Task8”需按最新9–12授权更正，历史截止记录留历史注记。冻结期间未修文档、不提前勾选验收。

**已恢复并释放emulator-5554及集成服务独占。** Spring default、faultfalse、seedfalse；固定五容器running，四个Docker健康检查healthy、Chroma真实heartbeat200；目录/Agent真实200；默认开发故障端点JWT请求404；网络有实际默认连接；设备保留最新R6独立APK。两仓INDEX/dirty/忽略目录状态一致。[释放核对](C:/fdz-build/.runtime/task12-independent-r6/environment-release.json)。

主修复IND06后仍由同一验收者定向复验。R6零订单购买夹具若前置资格不变可保留；本轮记忆身份已经真实确认，不回滚或删项，敏感候选完整复验应使用新owned身份。已有通过、评测和全部失败留存；最终必要尾项未完成前不得宣称Task12整体PASS。
