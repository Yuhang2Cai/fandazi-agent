# Task12 R7 独立综合验收报告

## 结论与边界

**最终 PASS，阻塞0。** 唯一原验收者持续完成R1–R7，无额外Agent。本轮需求符合性、代码质量、实际运行、拟交付源码闭合四轴均PASS；这是已授权交付范围通过，不是模型100%准确、性能SLA达标或128个独立主屏全部通过。

T12-IND-01至06均已有原验收者修复后实测关闭。R7正式记忆尾链自然exit0关闭IND06，必要独特UI、跨用户拒绝、真实删除/清空不再召回及主向量一致性已补齐。所有R1–R6首次失败、已消费订单及库存均保留。

采用用户明确授权的定向复验边界：R5完整99从头单次自然exit0、R6七阶段实际副链与最新APK认证回归保留；R7亲跑正式记忆尾段和补充UI。**不称R7新全99或新完整副链单次exit0。** 主Agent任何自测均未代替独立通过。

安全索引：[最终摘要](final-summary.json)、[128状态矩阵](UI-state-results.json)、[运行边界](run-boundaries.json)、[环境释放](environment-release.json)、[安全封存](report-seal.json)。原始日志、账号文件及模型异常全文仅留私有.runtime，不应整体提交此目录。

## 冻结来源与源码闭合

| 仓库 | 冻结HEAD | 独立导出INDEX | ZIP SHA256 |
|---|---|---|---|
| Agent | 563f3a6a9b03270f204799701d88a2490a9af685 | da02e2e74ed409c904a3c6eb1b079b30b0ea908f | 68ffa5ea6e0d4da8a2c15feb4ebcdee88c430d50cf9d4a51d984ca2dd4cd12c9 |
| Phone | e3687a6d81436df6fc576397c4d7b4473ebeb15d | a8383641b36ad115a88e4254317d6a662b38420b | 8e9694e861553a68d6f78ca4c9524b4c4a3e27601a3dcd35d0c8ceb0691ee67b |

独立执行 `Export-DeliverySnapshot.ps1 -GitRoot <仓> -Destination <本轮source>`，全新路径，Agent末级为`-Demo-master`。2028文件逐条核对Git blob、树、ZIP与导出字节；仅允许Git属性导致的CRLF→LF转换，ZIP与落盘字节必须相同。详见 [source-audit-r2.json](source-audit-r2.json)（文件名沿用辅助器，内容为R7）、[reuse-audit.json](reuse-audit.json)。源码/资源/构建/Docker依赖沿原独立闭合检查复用；本轮重新解析正式主副链26引用，缺失0，不依赖原dirty的私有browse-api或延期导航。

R6→R7精确变化仅Phone正式记忆YAML与V15部署说明、Agent开发记录与R6报告；Android/Java/Agent运行代码、配置、模型、契约、评测器及构建blob全部一致。因此R6独立隔离构建与R1不受影响测试可复用，不无理由重建同产品镜像。镜像内63个Agent源码文件逐摘要与本轮导出一致；Spring沿R6独立V15构建来源，运行镜像ID在服务及释放摘要中固定。

本轮重新卸载`com.fandazi.app`及旧`com.dirror.music`后安装原验收者R6独立构建的最终APK；复制到本轮`artifacts/app-debug.apk`，本地及设备安装文件SHA256均为 `f0353c70c9c82e524068fc70f8551a09f7afe8561ccef95d544809dd2dd50884`。不是主构建。本轮未stage、commit、checkoff、修改产品/配置/docs/Figma；最终INDEX与原巨大dirty一致，.runtime仍被忽略。

## 需求与质量

需求符合性PASS：版本化公开网关/评分器及10场景评测实际运行；单次is_composite+intent与0.80/0.10阈值保持，重型做plan；千级规则真人审批绑定规则SHA及规范化版本，未获真人批准仍shadow。真实目录/卡片/金额来自后端，确认前不执行写业务，权限与停用入口保留。

Android真实付款缺时间不造时间；成功主体依真实publish/ticketId；认证34:43/60新布局、可选昵称服务端保存/返回、无昵称兼容与返回路径由R6最新独立APK实际核对。V15已纳入冻结交付，本轮部署说明已修正。共享tint、namespace、API27主题与字体沿原构建/运行证据复用。最小ERROR dispatcher放行保留真实503，其余私有认证/旧路径deny经实测未扩权。

代码质量PASS：受影响YAML使用真实弹窗结束和ID+text候选选择器，不用任意sleep或降低断言；取消、提交、清空均等待真实列表状态。既有中文职责/关键决策注释和依赖边界沿此前闭合审查复用。质量不是零警告：最终lint仍0 errors、653 warnings，其中新认证遗留UnusedResources、成功位图IconLocation及成功布局HardcodedText等警告记录于R6 `source-runtime-closure.json`。未在冻结期间修这些非阻塞告警。

## 实际测试与复用

| 适用项/实际命令 | 独立结果 | 来源/复用依据 |
|---|---|---|
| `python -m pytest` 完整适用Agent集 | 421 passed / 20 skipped | R1最终独立运行；本期Agent产品/配置未变，不是预期420/21代替实测 |
| Maven后端全适用测试 | 163 tests，0失败/错误/跳过 | R6独立构建含昵称3例；R1为160；旧退役67不算通过 |
| `testDebugUnitTest lintDebug assembleDebug` | 180 tests，0失败/跳过；lint0错误653警告；assemble0 | R6最终树独立构建，R7逐blob相同 |
| `python -m unittest test_full_regression_guard` | 3/3 | R6独立guard.log；脚本及测试blob一致 |
| `Run-FullRegression.py` 正式99 | 一次从头自然exit0 | R5独立完整主链；R6受影响认证/返回路径另实际回归 |
| `Run-IntegrationSideChains.py` 前七阶段 | 7阶段各exit0 | R6真实断网恢复、503重试、Agent停机/恢复等，不借分段称完整exit0 |
| R7 `run_tail.py` 调正式新记忆YAML | 自然exit0 | 本轮全新合成owned身份，真实3次聊天建pending/pending_sensitive，取消/两种保存/清空，API为空 |
| R7 `run_extra_ui.py` | 5阶段各exit0 | 登录、记忆基本弹窗、真Agent停机错误、恢复原地retry、空聊天/处理中 |
| R7 `run_order_readonly.py` | 自然exit0 | 可评价本人订单UI及付款事实；前后完整API相等，不评价/购买/核销 |
| R7 正式 `group-buying-12-chat-cards.yaml` | 首次1；同输入重试0 | 首次外部双模型连接异常保留；重试真实门店/套餐卡片、不自动跳转、显式进入返回、无错误支付确认 |
| R7 `security_memory.py` / `delete_recall.py` / `vector_final.py` | 全断言通过、exit0 | 真实接口拒绝、实际删除、生产召回函数与MySQL/Chroma检查 |

Gradle独立原命令带清空http/https proxyHost、proxyPort=0、`--max-workers=1`和`-PdebugApiBaseUrl=http://10.0.2.2:18080/api/`；Java17、既定SDK/Python/Maven版本保持。R7设备控制从导出源读取正式YAML，不从主dirty取业务实现。完整命令/实际退出码在各私有controller/maestro.log及result.json；安全摘要见 `tail-result-safe.json`、`extra-ui-r7/result.json`、`order-readonly-safe.json`、`cards-safe-r2.json`。

R1条件跳过单列：service E2E4、service1、Task2 fixtures7/pages2、Task4 browse3、Task8 support3，共20；不是通过。本期真实部署/公开网关/设备链补充运行不冒称这些pytestskip被逐一执行。未做压力/并发容量、全部屏幕尺寸、所有派生排列或新增旋转破坏试验，不声称相应性能/兼容保证。

## 正式失败历史与R7观察

| 编号 | 首次失败 | 独立复验 |
|---|---|---|
| T12-IND-01 | 缺未提交browse-api依赖，隔离源控制端不闭合 | R2真实目录选择+guard通过 |
| T12-IND-02 | 已付缺paidAt显示未支付 | R3新独立APK真实付款专项通过 |
| T12-IND-03 | 正式购买入口滚动找不到独占店 | R4真实搜索入口；R5完整99通过 |
| T12-IND-04 | 评价/投诉成功仍为表单Dialog | R5真提交成功主体/返回/资格及完整99通过 |
| T12-IND-05 | 认证旧结构及可选昵称缺失 | R6隔离Java163/Android180及新APK真实注册/登录/me/My/无昵称通过 |
| T12-IND-06 | 正式尾链弹窗遮挡时负面等待提前完成，点到disabled按钮 | R7新owned正式尾链自然exit0，确认/取消/清空及主向量核查通过 |

R7-OBS-01（已恢复、非产品阻塞）：补充正式卡片首次90秒断言失败，设备明确“暂时无法处理这个请求”，审计`out_of_scope/source=fallback/router_fallback_error`；真实服务日志为第二层`TypeSafeAPIConnectionError`、第三层`OpenAIConnectionError`。完全相同账号、输入、城市、正式流程的第二次自然exit0，无源码/模型修改。首次`official-cards-r7/result.json`及失败截图永久保留，重试为`official-cards-r7-r2`；安全兜底未自动写单或错误确认。不删除首次失败来宣称首次卡片通过，也不将该观察混入R6固定10场景指标。

## UI与Figma逐屏边界

只读Figma `FxsWKGs10z7BL1MhFAOqFN`；本轮新读取125:3、191:39/83/111、56:2/46截图，其他未变已确认页沿独立引用复用。已人工检视本轮并排图：[记忆](pairs-memory-r7.png)、[错误与聊天](pairs-error-chat-r7.png)、[可评价订单](pairs-order-r7.png)、[真实卡片](pairs-cards-r7.png)。认证最新独立对照来自R6；成功主体134/135来自R5实际提交；其他主页/目录/订单/退款/投诉/评价/FAQ家族来自R5完整99。

矩阵128 ID：**41 PASS、82 PARTIAL、4 DEFERRED、1 SUPERSEDED、0 FAIL、0 NOT_RUN**。PARTIAL不计独立Frame通过：82含评分×输入、投诉类型×选单、退款原因、FAQ分类等同源纯视觉排列，以及准确列示的状态构图差异。每项给真实截图/证据/来源/coveredComponents/notCoveredVariants；不是以Frame存在通过。

125:3可评价独特资格已实际跑，但夹具为“部分使用”，未造全核销状态；136:2真实已评价资格关闭已R5执行，同样不造全核销徽标。56:46真实单目标处理中已亲截图，56:269已有复合工具完成，具体多工具进行中构图仍PARTIAL；56:404退款等真实多轮已跑，但套餐内容回指文案例未单独跑。实际聊天处理中截图不冒称完整回复。上述仅未覆盖的视觉/样例变体，不遗漏核心业务确认、资格或执行权限。

191:39本轮编辑弹窗取消不写，保存复用R5真写；191:15/27候选列表、191:83清空明示取消/保存、191:111真停机失败重试均本轮实际跑。候选行内确认按钮与Figma全宽按钮存在既有视觉差异，Task10原独立报告已披露并接受功能边界，本轮确认可点击、无重叠或错误确认，不把同一既有差异改称新阻塞。允许小尺寸字体颜色差异，不放行缺功能、假数据或错误确认。

29:2为历史重复SUPERSEDED；31:96/314核销QR及90:7/41退款完成/拒绝预留DEFERRED，不假显示到账；ASR继续延期。没有通过操作旧核销改变事实来凑图。

## 公开10场景评测

复用**同一原验收者R6实际在线** `python -m evaluation.runner --backend http://127.0.0.1:18080 --cases evaluation/scenarios.json --output <私有结果>`，仅合成账号；私有登录及13308 DB密码仅进程环境。R7评测源/契约/评分器/模型/配置/Spring/Agent镜像产品blob均相同，当前恢复default来源一致。R6已复算版本`gateway-goal-v2`，本轮安全指标原样复制并明确来源：[evaluation-safe-metrics.json](evaluation-safe-metrics.json)。不是主R3结果，也不是旧gateway-r1仅工作流完成或R2 card解析失败结果。

| 维度 | 实测通过/分母 | 不适用（汇总unmeasured） | 缺观测 |
|---|---:|---:|---:|
| intent | 7/8 | 2 | 0 |
| composite | 10/10 | 0 | 0 |
| DAG | 1/1 | 9 | 0 |
| tools | 3/5 | 5 | 0 |
| confirmation | 1/1 | 9 | 0 |
| memory | 1/1 | 9 | 0 |
| cards | 2/2 | 8 | 0 |
| goal/task_success | 8/10 | 0 | 0 |

工作流完成10/10不等于goal8/10。FAQ通用退款误判refund_after_sale；复合coupon用list_user_vouchers而非query_coupon，两条goal失败诚实保留。全10条总耗时P50 **9126.954ms**、P95 **11659.727ms**；首事件10条P50 **94.079ms**、P95 **1892.310ms**；simple9条P95 **11081.952ms**，composite1条 **11885.122ms**。性能只是spec观察目标，未达观察目标且无压力测试，不宣称SLA或模型全准；按最新用户授权不据此新增模型调优/修改阈值、提示词或标签。

## 安全、记忆与事实保护

本轮匿名orders/memory/error均401；旧addresses/cart/carts/orders/automation及internaltools JWT仍403；内部无JWT/错误受众JWT401；默认带合法JWT的故障注入入口404；跨用户旧订单400拒绝。真实跨用户memory edit/confirm/delete404；userId覆盖不改变本人授权范围，跨用户清空不能清空受害者，受害者完整API前后相等。详见 [security-memory-vector.json](security-memory-vector.json)。

正式清空API为空后，本人新偏好允许正常新建，不把旧敏感已确认记忆重置。另本人实际创建一条确认记忆、生产`MemoryService.recall`真MySQL+Chroma+embedding召回，再公开DELETE；删除后生产召回0、墓碑不在向量。正式清空旧偏好排除而本人后来新授权偏好可召回；不凭LLM一句回答推断删除，也不伪造公开recall接口。[delete-clear-recall-safe.json](delete-clear-recall-safe.json)仅布尔/count，真实生产函数只读核查不是额外evaluation评分。

最终全局MySQL21记忆行、8活跃confirmed、8向量，ID/用户/版本一致，pending/pending_sensitive/deleted无索引，outbox0；检查范围含历史记忆与本轮3账号，[vector-final-safe.json](vector-final-safe.json)。owned7条状态为confirmed2/deleted3/pending1/pending_sensitive1；仅本轮owned允许变更，历史状态不清理。

40表全量PK散列比较：R7基线8870、R1原始7837、R5基线8336、R6终态8836均修改0/删除0，终态9039行仅合法新增；V15对app_users只用旧列投影作历史比较，并独立证明原204/213用户nickname仍NULL；另外228既有nickname逐PK散列未变，不能借投影漏掉新列。[facts-protection.json](facts-protection.json)、[legacy-facts-protection.json](legacy-facts-protection.json)。

R1/R3/R5已消费购买库存均2、各1订单，未恢复/复购；R6/R7购买仍库存4/0订单，R7reviewable评价写入0。Task8库存71→70及保留订单由原始7837行hash保护，未修改或恢复。未访问3306写事实，不删旧账号/失败订单，不down-v。

## 默认部署与释放

本轮沿原独立真实Docker build/up镜像复核，未无理由重复构建相同产品，固定project仍fandazi-t12。Agent源根/入口/schema1.1核对，001/002只读init挂载，原始五组件隔离保持。生产真人批准文件未提供，shadow门槛日志60次；本轮新增审计13行，local_rule终止0，阈值恒0.8/0.1。真实JPEG41914 bytes/sourcehash一致，未知图片404。详见 [services-audit.json](services-audit.json)。

最终四Docker健康检查均healthy，Chroma无Docker healthcheck但真实heartbeat200，五容器running；Spring `default`、`TASK8_FAILURES_ENABLED=false`、`SEED_ENABLED=false`，故障控制404，网络dumpsys实际默认网络正常，Agent已start恢复，设备留最新独立APK。必要执行会话全部结束，设备/集成服务独占权释放给主Agent。

解冻后由主Agent精确提交与回写计划/公开安全报告；本验收者未改文档。实施计划末尾旧“只至Task8”需按最新9→12授权更新，历史截止语句保留历史注明；ASR/核销不核销。最终PASS授权的是本期验收闭合，不代替主Agent精确Git提交与后续文档操作。
