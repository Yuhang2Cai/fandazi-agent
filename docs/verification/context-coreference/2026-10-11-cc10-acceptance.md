# CC-10 真实链路与性能验收记录

状态：开发与环境前置核查中，尚未冻结最终候选，CC-10.1—CC-10.6均待验收。由同一主Agent执行，不以替身测试、健康检查或skip冒充真实链路完成。

前置提交：Agent `00c242350127cf7d984931c35aefb098ea0d1506`；手机/Spring `cf772fba9f5d597c41f098d330a7ee922f4d42bc`。规格及原计划的通过条件保持不变。

## 环境与首次失败

- MySQL 8.0.45任务独占实例端口13316，Agent库`dianping_intent`，Spring合成业务库`fandazi_context_cc10`；随机凭据仅保存忽略目录。Spring8083、Agent8093，未改共享8080/8091。
- Agent候选为`00c2423`的Git归档`.runtime/cc10-candidate-r1`；Spring复用同手机源码提交的CC-04冻结构建包，本轮若改Spring则旧包证据失效，须重新构建。
- Spring真实启动成功。Agent首次因Protobuf生成代码6.33.5与全局运行时5.29.6不兼容失败；命令`python -m pip install --target .runtime/context-coreference/python-deps --no-deps protobuf==6.33.5`退出0。仅补任务目录，未改全局；重新启动真实`service.app:create_app`成功。日志位于Agent工作树`.runtime/context-coreference/cc10-agent-stderr.log`、`cc10-protobuf-install.log`、`cc10-agent-r2-stderr.log`。
- 快模型窗口依据[阿里云官方模型页](https://help.aliyun.com/zh/model-studio/decision-model-preview/)；本地取65535保守上限，SystemOne不发送不支持的max_tokens。重型所有对照固定`qwen-plus-2025-12-01`，不得与历史其他别名结果冒充同版本比较。

## 步骤状态

| 步骤 | 状态 | 必需证据 |
|---|---|---|
| CC-10.1 | 准备中 | B2/近期/完整方案同模型同前缀、冻结版本与预期摘要 |
| CC-10.2 | 待验收 | Agent发送、Spring接收/执行、业务实际增量及动作身份关联 |
| CC-10.3 | 待验收 | 多轮指代/限制/澄清/远期/报价取消、复合确认恢复、故障与增量 |
| CC-10.4 | 未运行 | 并发1/5/20，每档预热10、采样100、三批；有效内容与完整耗时、token、调用和错误率 |
| CC-10.5 | 未运行 | 新冻结APK、Maestro及已确认Figma逐屏核对 |
| CC-10.6 | 未运行 | 十三类六项规则、至少六合成/三留出；模型/目的/绑定/澄清/工具/业务分别统计 |

## CC-08质量修复检查点

R7仅使用旧开发校准集40场景，实际15次模型请求，成功15，准确8/8、覆盖2/4、必要澄清6/6、unsafe=0，仍未达标；prompt/completion 21418/1389。命令`python .runtime/context-coreference/diagnose_cc08_validation.py`退出0。结果`tests/results/cc08-calibration-r7-diagnostic.json`，原始合成校验拒绝`.runtime/context-coreference/cc08-validation-diagnostic.json`。

已发现：模型Unicode下标/来源引用错误、无对象请求乱绑定；另有旧场景预期需要store/voucher却仅给deal/order焦点，或序数要求deal却只给store列表；FAQ被评测端一律视为无指代。旧240金标不改，旧留出不再声称未见，不能以安全猜测迁就错误证据。修复后新证据完整留出必须在模型调用前冻结，并保留旧集原始失败和诊断回归。

## 当前分项结论

### 10:48 更新（北京时间）

- v3首次未见留出：120场景54次真实模型请求，准确43/43=100%，覆盖35/45=77.78%，歧义33/33=100%，unsafe=0，prompt/completion 68407/5622；请求及预算观测完整，退出0但质量判定失败。`tests/results/cc08-quality-v3-heldout-r1.json`永久保留，不能重复作首次未见。
- 修复方式改为模型输出精确原文及一基出现序号，程序确定Unicode区间，仍严格核对候选/类型/来源/方向/冲突；混入旧坐标、非法出现序号均拒绝。红测2个指定断言失败，绿色71通过，证据`cc10-occurrence-red.log`、`cc10-occurrence-green3.log`。中间一次命令文件名错误、一次默认Temp权限错误均保留，不计预期失败成功。
- 修复后原v3校准准确36/36、覆盖27/27、歧义9/9、unsafe=0，27次请求，prompt/completion 33293/3751。新v4语料于10:47冻结40/120，离线7项切分/来源检查通过，名称、ID、原句均改变；业务安全模板相近，统计相关性必须保留说明，不外推生产独立请求保证。
- Agent解释/执行组补跑真实数据库35通过、21.64秒退出0，已替代此前未配置DB的跳过证据。Spring隔离候选r2在22.460秒内package成功、10测试0失败0跳过，源码树摘要`257edc5479babf6721e766a698cd7da1a7461e87435c14e440a2293c3e59f7ef`。
- Agent运行候选r2树摘要`063bc1e6ac0028718342cb31b64b000b3812ddd10d3b8bc7c4fd656da1acbc4e`；同真实命令复验十三类13通过，148.25秒退出0，日志`cc10-live-r2.log/xml`。成功发送均有唯一Spring持久执行、动作版本及执行键摘要匹配；13类意图均正确且查询业务增量0。该候选尚未包含随后出现序号协议及模型自动绑定装配，最终证据仍须按受影响范围更新。


### 10:37 开发自测与修复进展（北京时间）

- 真实十三类调用：`RUN_CONTEXT_LIVE=1 python -m pytest tests/test_context_e2e_live.py -q`，153.18秒，退出1，12通过1失败；证据`.runtime/context-coreference/cc10-live-development2.log`及同名XML。13项实际意图正确；套餐查询进入NEEDS_INPUT，没有执行必需的list_deal_packages，故仍判失败。13项实际用户订单、退款、投诉增量均0；首次Spring库名误用导致的13个setup错误另保留，不计功能成功。
- 套餐失败复现：真实模型输出camelCase候选field及错误字符下标，触发现有强校验。已在schema列举合法约束字段并提示ID仅放slots、无额外限制时candidates为空、提供Unicode索引；待冻结新候选后真实复验。
- Spring动作证据测试：新增actionVersion与executionKeyHash，禁止原始幂等键/授权令牌进入公共审计。`mvn -Dtest=AgentContextEvidenceTest,InternalV1ToolIntegrationTest test`，首次1条断言失败，修复后10通过0跳过，19.4秒退出0。证据为手机工作树`.runtime/context-coreference/cc10-evidence-red.log`、`cc10-evidence-green.log`；运行服务仍旧jar，不能算新版真实审计通过。
- 指代修复定向真实数据库测试71通过；评分方向回归9通过；新语料切分与来源契约12通过。解释器测试45通过24跳过，原因是该命令未设置真实DB环境，须补跑24项，不能计跳过为通过。
- 新独立语料v3在10:30冻结，40校准/120留出；v2仅离线契约发现跨切分重复，在线调用为0，保留ABANDONED说明。v3校准27次实际请求全部200：准确32/32、覆盖23/27、歧义9/9、unsafe=0，prompt/completion 32861/3926。结果`tests/results/cc08-quality-v3-calibration-r1.json`；10:37先冻结`cc08-policy-r3.json`，再启动首次留出，期间策略、配置、评测器和语料不变。


需求符合性、代码质量、真实业务运行、最终源码构建及性能结论均待本阶段最终冻结验收；当前启动成功只证明环境可用。CC-08质量阻塞未解除，模型自动绑定未启用，尚不具备申请合入master的条件。

### 11:12 开发检查点（北京时间，非最终验收）

v4校准35/35准确、26/27覆盖、9/9澄清；策略10:49:55冻结后首次留出52/52准确、43/45覆盖、33/33澄清、unsafe=0，54次请求全部200，tokens 70201/5771。冻结门槛点估计达标，尚不证明生产质量或置信区间下界达98%。接线/白名单/发布校验50项通过，无跳过。隔离r3：116通过、2失败，拒绝启动；根因预算模块归档换行为CRLF使原始SHA漂移，正在修复归档流程，未修改已测解析策略。证据：`.runtime/context-coreference/cc08-r4-isolated-accept.log`、`cc10-agent-r3-stderr.log`、`cc10-wiring-green2.log`、`tests/results/cc08-quality-v4-heldout-r1.json`。CC-10各步骤仍待最终验收。

### 2026-10-11 14:28 更新（北京时间，退出冻结修复）

- r4隔离93通过0跳过27.16秒，树SHA`6a80c9465ffd90c3f3eb84457b84c0601c6083b4565ddb0aaccab059eac3e730`，解决归档字节漂移；CC-08质量修复详见单独r4报告。
- 真实r4首轮7通过1失败，优惠券实际模型连接异常且未调用工具；任务子进程移除代理后十三类13通过。多轮第二项/真实报价/取消的4个执行均唯一匹配且业务增量0，但该用例末尾把公开取消DTO误断言为CANCELLED而失败；既有`AgentResult.Status.publicValue`及`Task3StreamInterruptionAcceptanceTest`已明确公开COMPLETED、nextAction=cancelled、内部cancelled。已补齐三项断言，等待复验，不把失败报告直接改通过。
- 性能r1记录7组、700采样、9错误，未完成三档三批。串行首批B2完整P95 133.41ms、近期219.55ms、完整234.53ms；完整第二批214.37ms、对应B2第二批150.69ms。首内容均单列实际SSE观测。观察器首内容后提前断开暴露Spring发送/completeWithError二次异常和ASYNC安全拒绝日志，干扰正常负载；保留全部逐例结果`tests/results/cc10-control-performance-r1.json`，不计性能通过。已停止唯一登记性能驱动，未停止其他任务服务。
- Spring断连红测3条指定断言失败（8测试），修复后18通过0跳过22.155秒；证据手机工作树`cc10-sse-disconnect-red.log/green.log`。断连只移除当前订阅，容器已清理异常不传播到业务事务；仅容器ASYNC二次分发放行，普通未登录私有/SSE请求仍401。
- Agent终态红测2条指定断言失败：终态三个事实分四个版本、发送时账本尚未闭合。修复后46项通过0跳过46.81秒；证据`cc10-terminal-batch-red.log/green.log`。私有终态先保存，公开pending/assistant/turn_closed一次CAS，再发送终态；不改变解析策略。近期窗口不足时跳过必为空的摘要入队检查。
- 已冻结Agent r5树`89892761a0871282f10c63ad84fedcfe7c88336327432b2e23e66d9d8cc951f6`、Spring r3树`9febc968fe2147e2850410bb6be52abc755d5482ee2bdc9e22c0a3637200bacf`，隔离测试/构建中；尚未部署或重测性能。CC-10步骤仍待验收，默认四开关关闭。


### 2026-10-11 14:39 终态时序与隔离构建复验

2026-10-11 14:39：终态发送前原子闭合、摘要入队及澄清最终版本冻结已修复；首次组合74通过2失败来自在线摘要worker抢领测试任务，停止本任务worker后76通过0跳过。r5隔离111通过，Spring r3隔离18通过且package成功；Agent r6树23af8007e53d1ee6af4252a71a0c4b62bcea4858ecfe6bd7023830c09e96c062隔离复验中。新APK隔离构建成功（Android树ed22919c371000c8bddf31a7b6e75eebff452c9949a3d4a1977d9cf0964cc219），尚未安装/Maestro，不计移动端验收通过。

- 环境干扰原失败保留于`.runtime/context-coreference/cc10-clarification-close-green.log`；仅停止本任务8093/8095摘要worker后，同源组合复验命令pytest六个上下文模块，退出0，76通过，证据`cc10-terminal-queues-green.log`。两个失败均为已入队任务被在线worker领取导致claim=None，不当作指定红测或生产源码缺陷。
- Spring r3构建日志`cc10-spring-r3-isolated.log`：18通过0失败0跳过、package退出0。Android隔离路径`C:/fdz-build/.runtime/cc10-ui-r1`，命令assembleDebug/assembleDebugAndroidTest退出0，73任务，1分47秒；构建通过不代表设备验收。


### 2026-10-11 14:49 r6真实链路与性能检查点

2026-10-11 14:49：r6隔离315通过0跳过69.97秒，compileall退出0；已部署完整/近期r6及Spring r3，统一Hikari4、JVM128m/512m。多轮第二项报价取消和双列表无引用澄清两项真实通过；远期场景第二轮新明确UUID被历史候选模型降为追问，尚未到达回指，不计通过。性能r2串行三批已完成900采样0错误，完整P95为212.22/200.51/197.59ms，B2为151.22/137.10/135.77ms，三批均退化超过10%，性能阻塞成立；5/20并发仍在测。

- 真实三链路命令pytest tests/test_context_e2e_live.py -k "live_list or live_multiple or live_remote"，退出1：2通过1失败，137.22秒。证据cc10-live-r6.log和cc10-live-r6安全JSON；第二项get_deal_detail、create_purchase_quote与实际Spring执行/audit匹配，取消内部cancelled/公开COMPLETED+cancelled相符，四轮均闭合、业务增量0。
- 远期失败原因为查询另一门店明确UUID时，规则not_needed仍调用候选模型，候选外新ID被安全拒绝；不能更改前缀预期来掩盖。修复方向只跳过无代词且含明确UUID的多余模型网络调用，仍由原解释/真实工具核验资源及归属。
- 性能修复方向：仅明确取消且无inFlightWrite的持久任务，将本轮原文、公开停点/终态和私有检查点在同一MySQL事务提交；失败整体回滚并返回错误，不能靠异步丢记录或降低持久性换耗时。新红测已写，尚未执行；性能期间不运行其他数据库测试。


### 2026-10-11 14:56 取消事务修复与容量前置

2026-10-11 14:56：性能r2保留18组1800采样、180预热、已完成组0错误；并发20前置连接池耗尽已停止，非完整通过。明确UUID/取消事务修复的49项组合通过0跳过42.37秒。首次取消红测夹具缺intentSchemaVersion导致409，不计建立成功；补齐固定前置后在未修改的r6隔离源码重跑，指定断言实际3次COMMIT而非1次失败；修复后同事务成功和故障回滚均通过。持久性仍flush=1/sync_binlog=1，摘要队列13已成功，无待运行任务。下一轮统一三部署Hikari32/minIdle4和本任务MySQL160连接，不调整采样/质量门槛。

- 证据：cc10-control-red.log、cc10-control-green.log保留首次夹具版本前置错误；cc10-control-established-red.log在冻结r6源码上命中3!=1指定断言，退出1；cc10-control-green-r2.log实际49通过退出0。明确UUID两条红测命中多余模型调用/缺门控，复验通过；事务内私有保存异常回滚公开取消事实、错误出口保留原文，无模型/业务工具调用。
- r2首内容1800/1800均实测；订单/退款/投诉及工具执行计数在已完成组不变。B2并发20 Hikari4 active4/waiting40，30秒超时日志位于b2-spring-stdout.log，不算性能通过或目标红测；本任务已停止驱动与对应服务，未变更共享服务。

### 15:20 检查点：远期与移动端真实失败保留

- 2026-10-11 15:20：r7隔离320通过0跳过82.85秒，完整/近期部署统一Hikari32/minIdle4、MySQL160且持久性不变。真实远期回指仍被候选模型的非法来源拒绝，安全无误绑，但场景尚未通过；已增加最早详情调用与结果成对核验，红3失败3通过→定向51通过。此修复改变策略摘要，v4只证明旧r7质量；新v5在15:14:44冻结40校准/120留出，校准真实运行中，尚未运行留出。移动端r3真实列表工具唯一执行1次、业务增量0，Maestro因列表标题在屏幕外超时退出1；正在修复可见性等待，不能计通过。

证据：`.runtime/context-coreference/cc10-earliest-red.log`、`cc10-earliest-green.log`；手机任务目录 `cc10-ui-r3-results/report.xml`、`business-proof.json`。移动端等待条件修复不修改功能预期和工具/业务断言；新策略必须重新质量验收。

### 15:38 实测检查点

- 2026-10-11 15:38：移动端r4 Maestro全部通过，3m34s，4次工具发送均有唯一Spring执行及动作摘要，闭合6轮，业务订单/退款/投诉均0；列表顺序3/1/2/4、第二项为套餐1、冷重启恢复、键盘发送、越界澄清和报价取消截图实际核对。v5校准36/36、27/27、9/9；15:21:39冻结策略r5后首次留出54/54、45/45、33/33、unsafe0，但1次RemoteProtocolError使53/54请求成功、预算观测不完整，不能发布，保留原始不完整结果。新增数量纠正和复合购买真实测试2失败181.23s、业务0；前者裸数字限制证据缺单位，提示补齐且20定向通过，后者DAGPlannerError正在诊断。

v5：40校准27真实请求，prompt/completion 34240/3764；120首次留出54请求中53成功，prompt/completion 68668/5907。质量点估计不等于完整在线测量，发布门槛保持关闭。原始证据 `tests/results/cc08-quality-v5-calibration-r1.json`、`cc08-quality-v5-heldout-r1.json`，策略 `cc08-policy-r5.json`。数量提示修复20通过，证据`cc10-quantity-span-red.log`、`cc10-quantity-span-green.log`；未放宽单位/下标/纠正对象验证。

### 15:50 v6质量与r8候选检查点

- 2026-10-11 15:50：v6于15:41:05调用前冻结40校准/120留出；校准35/35、26/27、9/9，27请求全成功，prompt/completion 35806/3765；15:44:26策略r6冻结后首次留出54/54、45/45、33/33、unsafe0，54请求全200，prompt/completion 75362/5956，预算观测有效。发布清单r6严格校验通过；冻结候选r8树0b06851950f0198847f80ac5b4d02a8c032eba2595fd7f4f4fa847ae6b0cf755，隔离测试进行中。规划真实诊断输出把工具名作为intent，补充标签/阶段/工具边界后27定向通过；不是放宽结构校验。APK已实际删除9个确认重复包1217230636字节；未知系统Temp用途未确认保留，报告cc10-apk-cleanup-r1.json；本任务5580已关闭。

运行命令：`python tests/run_context_coreference_evaluation.py --split heldout --mode active --online --config config/context_coreference_evaluation.yaml --dataset-root tests/fixtures/context-quality-v6 --freeze docs/verification/context-coreference/cc08-policy-r6.json --env-file D:/project/-Demo-master/.env --concurrency 1 --output tests/results/cc08-quality-v6-heldout-r1.json`，退出0。固定qwen-plus-2025-12-01、阈值.98、串行单次HTTP，无隐式重试；质量准确率Wilson95%下界93.36%、覆盖下界92.13%、澄清下界89.57%，不证明生产98%保证。v5不完整首轮未覆盖、未改预期。


### 16:15 性能中断与数据库恢复

2026-10-11 16:15：r8隔离350通过0跳过64.60秒，编译与真实启动通过。性能r3仅完成25组2500采样/250预热，已完成组0错误、2500首内容均实测；最后两组未完成，不能计通过。完整串行P95为138.75/141.95/160.75ms，B2为121.00/132.56/132.49ms，第一及第三批超过10%门槛，仍有性能阻塞。15:58:32 MySQL日志记录Windows OS1450、InnoDB fsync断言；当时可用物理内存约251MB。只停止本任务六个服务后恢复约1.35GB，16:03正常重启原数据库、原数据可读，未初始化/清库/降低持久性。来源历史与关联单事务红测命中缺少边界，绿测新测试1项、来源7项、运行身份3项通过；追加位置轻量读取红测命中缺少接口，修复组合复验中。真实数量纠正、复合双确认和最终UI仍待新版本复验。

证据：tests/results/cc10-control-performance-r3.json（completed=false）、cc10-control-performance-r3.log、mysql-native/mysql-error.log、mysql-native-recovery-pid.json；来源单事务cc10-linked-history-red.log/green.log。仅已完成组错误为0，失败预热未落盘是驱动缺陷，下一版必须保存失败行后再停止；不能把缺测组记为0错误。


### 16:29 新候选真实失败与来源修复

2026-10-11 16:29：Agent r9隔离352通过0跳过74.10秒；Spring r4首次隔离漏拷既有contracts导致22环境错误，保留失败，r5补齐相同版本协议后31通过0跳过且package退出0，树5195093c188cda962da5f2408ca9e5f0ddb6a0298f8d6a741d483a077e0a4df5。r9真实复验3失败143.78秒：初次购买把未核验ID当限制、确认下单漏列控制词、工具结果链接旧审计标识使最早详情无法配对；业务增量均0。已按指定红测分别修复：首次明确ID仍未生效、只继续后端核验；补真实网关控制文案但仍依赖有效确认；真实调用事件引用取代虚构来源。新组合复验中，未计真实通过。

证据：cc10-r9-isolated.log、cc10-spring-r4-isolated.log/cc10-spring-r5-isolated.log、cc10-live-r9.log及安全JSON；红测首次夹具NameError/替身工具不支持不算建立通过，补齐后cc10-first-id-red-r2.log和cc10-paired-call-red-r2.log命中指定断言；确认下单红测直接命中input_required而非confirmation_required。不得在复验前勾选CC-10.3。


### 16:42 远期通过与数量/复合终态修复

2026-10-11 16:42：r10隔离69通过；真实复验1通过2失败137.67秒，最早门店远期回指已通过。数量纠正失败因初始合法quantity槽位未进入限制事实、模型误用runId作为supersedes；补齐明确数量原句与事实ID，红测0条事实命中→46组合通过。复合双确认在Agent真实重启后已实际支付成功，但终态建单/支付各返回同一券造成重复卡片，Spring展示登记返回400，业务事实PAID，不能计完整链路通过。DAG汇总现按依赖顺序去重同对象保留新事实，并补优惠券公开结果；红测重复资源命中→35定向通过。候选r12树b4477ea05fc0159f54bd9d694f57653079ad3790099d9f778555529470077387，隔离53通过0跳过26.36秒；r11中间候选70通过，未部署。新真实复验待运行。

原始证据：cc10-live-r10.log及JSON、cc10-quantity-retain-red.log/green.log、cc10-dag-resource-red.log/green-r2.log、cc10-r12-isolated.log。初次DAG绿测命令引用不存在的测试文件，退出4且无测试，不算验收；更正后实际35通过。支付写入确有单独第三次用户确认，未跳过确认；400不是未写入证明，报告保留实际PAID及Spring会话running状态。不得重写原始失败。


### 16:54 r13隔离通过，真实事务待复验

r12真实2失败80.01秒，数量纠正结构拒绝、复合规划安全拒绝，未产生新业务写入。保留cc10-live-r12结果，旧版本没有规划拒绝码，具体原因不能推断。r13仅在购买确认阶段、唯一且与当前槽位一致的旧数量事实下，处理完整原句“数量改为N份”；对象和授权边界仍按原流程检查。11项反例覆盖人数、非法范围、附加目标、阶段和缺失/冲突事实。规划两次尝试上限不变，新增私有稳定拒绝码。

冻结树8c1d0e83befcda69f2638b05d6be76fb284111ff762c11094e9ea3a6b25e4d53。隔离运行32个模块374通过、0跳过、76.86秒，日志cc10-r13-isolated.log；主工作树compileall conversation service evaluation tests退出0。实际数量纠正和复合双确认正在部署复验，未计业务通过，CC-10.3不勾选。


### 17:00 r13真实事务与验收关联器复验

r13双场景首轮1通过1失败53.10秒。复合双确认实际通过：初次报价零订单，确认下单创建一个待支付订单，测试实际重启Agent，再确认支付才完成，最终订单一个且PAID，退款/投诉零增量，五个工具调用均有唯一执行及审计，三轮闭合。证据cc10-live-r13/composite-buy-two-confirmations.json，源码仍为r13树，Spring为r5树。

数量首轮失败位于测试execution_proof，并非HTTP失败：同run/task的两次合法报价版本1、2被旧前缀匹配同时选中。已按真实run/trace/task的唯一正整数动作版本、执行键和SHA256摘要关联；重复接收单独计数，缺失、摘要错误、同轮版本冲突、重复执行仍拒绝。首次缺接口ImportError不算红测建立，cc10-execution-evidence-red-r2.log指定断言命中，green五项通过0.96秒。修正仅影响验收脚本，不改变候选生产源码及验收门槛。

真实数量复验命令pytest tests/test_context_e2e_transactions_live.py -k quantity -q，退出0，1通过1未选择22.01秒。证据cc10-live-r13-quantity-r2/quantity-correction.json：初次1份→纠正2份，两次真实报价，版本1→2，每次执行一条，最终取消，业务订单/退款/投诉均0增量。未选择的复合场景复用同r13源码、同r5后端的上述通过证据。


### 17:05 r13真实传输故障两项通过

命令：RUN_CONTEXT_FAULT_LIVE=1，Agent真实工具出口指向本任务8073一次性代理，pytest tests/test_context_faults_live.py -q；退出0，2通过51.95秒。只读转发前503：一次传输、未转发、零Spring执行，业务增量0。写入响应丢失：真实Spring创建订单并返回成功后代理截断响应，Agent失败且私有uncertain/inFlightWrite保留；重复确认无第二次写调用，只有一个实际订单，没有支付、退款或投诉增量。代理审计记录owner/session/run/trace/task/actionVersion/执行键摘要，不含请求正文或凭证。证据cc10-fault-live-r1-tests.log、cc10-fault-live-r1/*.json、cc10-fault-audit-r1.jsonl。源码仍r13/Spring r5。

故障后停止本任务双服务，再以正常直连启动性能R4；R4三方案统一每组冷启动+10预热，1/5/20并发每档100采样、重复三批，失败预热先落盘。旧R3常驻六进程与本轮启动/缓存条件不同，不能直接横比绝对耗时；本轮三个方案互相比对，原10%门槛不变。当前R4未完成，不计性能通过。


### CC10-PERF-R4完整实测，性能仍阻塞

27组、2700采样、270预热全部完成，已完成采样0错误，2700首有效内容均实测；命令退出0只代表测量完成，不能当门槛通过。三个方案统一每组冷启动+10预热，其他模型、数据库持久性、并发及采样门槛保持原值。结果tests/results/cc10-control-performance-r4.json，日志cc10-control-performance-r4.log。

| 并发 | 批次 | B2完整P95 ms | 完整方案P95 ms | 退化 |
| --- | --- | --- | --- | --- |
| 1 | 1 | 167.55 | 180.87 | 7.95% |
| 1 | 2 | 131.52 | 153.83 | 16.96% |
| 1 | 3 | 123.22 | 123.02 | -0.16% |
| 5 | 1 | 126.49 | 131.70 | 4.12% |
| 5 | 2 | 100.96 | 146.29 | 44.90% |
| 5 | 3 | 113.71 | 178.89 | 57.32% |
| 20 | 1 | 714.61 | 971.20 | 35.91% |
| 20 | 2 | 765.64 | 925.06 | 20.82% |
| 20 | 3 | 781.07 | 1012.65 | 29.65% |

并发1仅一批超过10%，未触发2/3阻塞；并发5两批、并发20三批超过10%，性能不达标。业务及工具执行计数全部保持不变。结论：继续实际SQL/提交计时归因及修复，不改阈值，不把R3常驻六进程的绝对耗时与本轮当同条件对比。


### CC10-SUMMARY-R1：实际进程中断及租约恢复通过

命令RUN_CONTEXT_SUMMARY_LIVE=1，pytest tests/test_context_summary_restart_live.py -q，退出0，1通过95.79秒。真实公开四轮输入后，实际SummaryWorker在领取持久租约后暂停原模型回调（不伪造输出、不改变超时/租约/数据库时间），停止本任务实际Agent进程。中断时status=running、attempts=1、summary_through_seq=0。重启同r13源码、同Spring r5环境，原60秒租约到期后新worker第二次尝试调用原真实Qwen，status=succeeded、边界1；原事件指纹全部保留、源哈希和完整来源引用一致，业务0增量。证据cc10-summary-live-r1-tests.log及cc10-summary-live-r1/summary-process-{interrupted,recovered}.json；适配器与生命周期摘要见cc10-experiment-adapters-r1-freeze.json。实验暂停仅注入中断时机，没有用本地模型替身证明线上摘要成功。

### CC10-PROFILE-R1：真实取消路径提交和SQL归因

每方案20次真实取消、串行且无其他任务服务写入；context_control_profile_app.py装饰实际SQLAlchemy游标及PyMySQL.commit，只记录操作类别和耗时。B2 HTTP均值121.94ms、Engine13.22ms、全实例提交220、Agent提交20，SQL SELECT40/INSERT20；完整HTTP154.08ms、Engine25.14ms、提交243、Agent提交20，SQL SELECT120/INSERT80/UPDATE20/DELETE40。两方案业务及工具计数均不变。实际Agent提交耗时累计129.90/136.67ms，SQL累计35.27/153.52ms；前台同样一次Agent提交，新增Spring短事务和额外账本查询是后续优化对象。全实例计数包含后台提交，243不能精确解释为每次固定12.15提交。诊断装饰与最终无装饰性能条件不同，不能把这20条当最终P95。命令python tests/run_context_control_profile.py退出0，证据cc10-control-profile-r1.json、两份逐操作JSONL及日志。正在建立展示登记+确认摘要+任务状态共同提交/回滚的指定红测，未改性能门槛。


### 17:42 r14/Spring r6性能修复及隔离验收

Spring新增AgentConversationCompletionService：在外部模型/业务HTTP和卡片资源重查之后，展示登记、待确认摘要和任务停点共用一个短事务。空卡仍执行归属/来源校验并失效旧列表，旧run确认失败整体回滚；B2保持旧路径。指定红测cc10-completion-red.log三项均命中“缺少展示登记与任务终态的单事务边界”，无编译或环境错误。首次绿测22项21通过1错误，定位测试事务监听器恢复成不可变集合导致后续addListener失败；两个测试恢复可变集合后34组合全通过。失败保留，不能把它当业务回归或擦掉。

Agent空索引修复：只有原历史与新快照均无实体/展示时跳过无意义DELETE，仍同事务提交原事件、版本快照和CAS；已有实体/展示仍按原路径维护，包含修订为空的展示。红测命中空索引DELETE，绿测70项真实MySQL组合通过35.07秒，无跳过；原对象索引版本推进及文本事件保留通过。

冻结Agent r14树45a214813c1ea4246e50879f16023b181a0e2a61b24166773559d6e99ff6a8f1，隔离390通过83.61秒、compileall退出0；Spring r6树c80590a52eafb6791f32b884e4130ccde5b87181815aa196b7542921cd3ee1db，隔离34测试0失败0错误0跳过、package退出0。日志cc10-r14-isolated.log、cc10-spring-r6-isolated.log。前次规格/计划预期不变，新增源码受影响的真实链路及性能待复验，CC-10仍不勾选。CC08绑定四文件未改，隔离质量发布校验通过，合成质量证据可按原边界复用，不代替本轮端到端/性能结论。


### CC10-CAS-R1：真实服务与第二进程竞争通过

命令RUN_CONTEXT_CAS_LIVE=1，pytest tests/test_context_cas_live.py -q，退出0，1通过15.32秒。真实公开购买待补对象→取消；本任务适配器在实际SELECT后暂停一次，另一真实进程仅重复登记该次已鉴权原句（相同source/turn/run/trace及指纹，没有伪造工具结果、确认或新来源）。第二进程实际提交版本3→4，前台原存储返回conflict/stale_version，再由原Engine有限重试接受4→5。最终当前来源用户事件1、闭合1、私有cancelled、实际工具执行0、订单/退款/投诉0增量。实际取消耗时1973.67ms包含故意暂停及启动第二进程，不纳入性能分母。证据cc10-cas-live-r1-tests.log、cc10-cas-live-r1/real-cas-cancel.json、cc10-cas-audit-r1.jsonl及cc10-cas-r1-harness-freeze.json。

### CC10-PROFILE-R2：出口合并与空索引优化后的实测诊断

Agent r14/Spring r6，同20次串行取消诊断、同装饰方法。B2 HTTP均104.46ms/Engine12.08ms/总提交220；完整125.72ms/20.77ms/总提交223。Agent各20提交，完整DELETE40→0，SELECT120/INSERT80/UPDATE20保持原事实维护路径。两方案业务/工具计数不变，诊断源码及命令python tests/run_context_control_profile.py --version r2 --lifecycle-script .runtime/context-coreference/cc10_profile_lifecycle_r14.py退出0。R1驱动原字节保留run_context_control_profile-r1-source.py；R2仅增加输出版本/生命周期参数，不改变计量边界。全实例总提交包含后台，不能把223当固定每请求提交次数。结论：实际省下一次Spring出口提交和空索引删除，但均值仍有增加，须运行无装饰三档三批P95，不能把诊断改善写成性能通过。R5已启动，结果tests/results/cc10-control-performance-r5.json，未完成本轮在线测量。

### CC10-PERF-R5：完整测量完成，性能仍阻塞

目的：复验出口单事务及空索引优化后，无新增模型取消路径是否满足原P95门槛。控制变量：Agent r14/Spring r6，B2原master；qwen-plus-2025-12-01、同真实停点前缀；同单服务对冷启动、每档10预热/100样本/3批、并发1/5/20；JVM128/512MB、Hikari32/4、MySQL最大160连接及flush=1/sync_binlog=1不变。与R4使用同control-http-sse-r4方法；本轮产品源码变化已单独冻结，不将跨轮绝对耗时直接归因。

命令：python tests/run_context_control_performance.py --lifecycle-script .runtime/context-coreference/cc10_pair_lifecycle_r14.py --output tests/results/cc10-control-performance-r5.json，退出0表示测量完整。27组、2700采样、270预热，错误0、2700条首有效内容全部实测，所有组业务和工具计数不变。结果与日志原样保留，退出0不等于达到性能标准。

|并发|批次|B2 P95(ms)|完整 P95(ms)|相对退化|
|---|---|---|---|---|
|1|1|156.50|141.96|-9.29%|
|1|2|136.33|178.16|+30.68%|
|1|3|138.27|129.81|-6.12%|
|5|1|223.73|161.01|-28.03%|
|5|2|157.59|174.64|+10.82%|
|5|3|165.93|196.80|+18.61%|
|20|1|679.80|1076.79|+58.40%|
|20|2|803.04|1284.96|+60.01%|
|20|3|676.17|1139.64|+68.54%|

结论：串行只有1批退化超过10%，未触发阻塞；并发5有2批、并发20有3批超过10%，按原规格仍阻塞。CC-10.4不得勾选。R5没有推翻CC08合成质量结论，但不允许因此跳过本轮性能修复。下一步使用相同真实HTTP/SSE的并发诊断，分别测量连接获取等待、SQL执行和提交耗时，再决定修复位置。现场只读观测物理可用内存约380MiB，尚未证明它是瓶颈，不据此降低门槛或终止其他任务进程。

验收器自审修复：实际绑定正确但工具参数指向错误店的指定红测1失败/2通过；增加唯一执行关联后的对象参数核验，复验15通过0跳过0.86秒。红绿日志cc10-online-target-{red,green}-r1.log。39条在线留出尚未调用，冻结答案未改；新增target单独报告，B2缺证据记未观测。


### CC10-CONCURRENT-PROFILE-R1/R2：连接资源归因与未通过结论

目的：分离R5并发20时的连接获取、游标SQL和提交等待。测试内容：原真实HTTP/SSE，每方案重新冷启动后10预热/100样本，实际记录100个Engine请求及SQL类别，业务/工具计数不变。控制变量：Agent r14/Spring r6、原数据库提交设置、同公共停点；两个方案使用同一个诊断装饰。R1原Agent池5+10溢出，R2只改成固定32/无溢出，分别在各轮内保持B2/完整一致，不与无装饰最终验收值混比。

命令：python tests/run_context_concurrent_profile.py --version r1 --lifecycle-script .runtime/context-coreference/cc10_connect_profile_lifecycle_r14.py；R2增加--version r2 --pool-size 32。两轮均退出0，无错误、首内容全部观测，各200样本，冻结适配器见cc10-connect-profile-r1-freeze.json。

|条件|方案|HTTP P95|Engine P95|连接获取P95|连接获取累计|
|---|---|---|---|---|---|
|原连接池|B2|761.77ms|565.99ms|511.17ms|6891.99ms|
|原连接池|完整|994.38ms|653.08ms|496.77ms|12168.94ms|
|固定池32|B2|256.90ms|52.47ms|5.61ms|275.33ms|
|固定池32|完整|386.71ms|128.27ms|13.56ms|697.55ms|

结论：连接复用明显影响绝对耗时，但R2完整相对基线仍慢50.53%，不能把换池参数当作性能通过。正式部署池配置尚未修改；不以环境调参替代完整方案本身的开销修复。连接获取计时包含池排队/新建/预检查，不能把全部时间都说成池排队。证据cc10-concurrent-profile-r{1,2}.json及相应逐轮JSONL/日志。新诊断增加CONNECT类别，原串行驱动同步仅将SELECT/INSERT/UPDATE/DELETE计入SQL，不覆盖旧R1/R2结果。

### CC10-PERF-FIX-R15：明确减少重复读取与连接借用

前置：R5仍有性能阻塞，主Agent继续开发，未派验收Agent。冻结标准与质量保护四文件不变。四项指定红测全部命中：鉴权后第二次读取可使用另一份身份、已有scope空写、缺失非零scope被重建、主事件循环构造递归事件。修复后35项组合回归通过41.08秒。随后真实连接借用红测明确3次而非2次；位置读取与CAS共用同库活动事务后77项受影响事务/执行/DAG回归通过54.51秒。源日志cc10-append-efficiency-{red,green}-r1.log、cc10-shared-position-{red,green}-r1.log，均保留。

行为：任务锁内复用已鉴权的精确检查点；已知非零scope仍行锁/CAS但不空INSERT；每批在同一个受限工作线程构造/校验事件；位置SELECT与追加/可选私有检查点共用连接。每次CAS重试新建事务视图，避免复用旧REPEATABLE READ；没有跳过原文、快照、终态、epoch或授权校验，没有新增模型调用。新增共用连接的归属/事务/回滚测试纳入隔离候选。

Agent r15树cec7bcf513496027a6e5331c65404bcf278eead5c3c27cdc6ed5f571c1c5ed1e，96个明确增量；Spring源码未改，沿用r6已隔离验证的同字节产物。当前r15隔离上下文回归与compileall运行中；真实双进程CAS、并发复验及最新版链路/UI仍待验收。CC-10/11保持未勾选。


### CC10-R15-ISOLATED / CAS-R2：隔离及真实竞争复验通过

同主Agent对冻结r15树cec7bcf513496027a6e5331c65404bcf278eead5c3c27cdc6ed5f571c1c5ed1e执行完整上下文/指代/事实/摘要/规则/执行及DAG组合：397通过、0跳过、83.35秒；compileall conversation intent dag service evaluation退出0。共用位置连接的外来/未开始事务拒绝和异常回滚新增场景包含在397中。证据cc10-r15-isolated.log。前一组鉴权检查点变动使用受控读取注入验证检查-使用风险，不能把它描述为已发生的真实越权事件；跨进程版本竞争另由下述实际链路证明。

实际命令RUN_CONTEXT_CAS_LIVE=1，pytest tests/test_context_cas_live.py -q，退出0、1通过15.13秒，Agent r15/Spring r6。本次位置SELECT已在后续追加共用事务中；第二进程仍实际登记同一真实原句，版本3→4，前台原CAS返回conflict/stale_version，结束旧事务后新事务读取4并接受4→5。当前来源原句1、闭合1、私有cancelled、工具0、订单/退款/投诉0增量。没有修改隔离级别或用模拟返回替代冲突。证据cc10-cas-live-r2-tests.log、cc10-cas-live-r2/real-cas-cancel.json、cc10-cas-audit-r2.jsonl；r14首次证据完整保留。

结论：共用连接仍满足原CAS、原文和终态原子性要求。并发归因R3正用r15、原默认连接池及相同HTTP/SSE测量；正式三档性能、39条在线对照和最新UI未完成，不以这些通过项代替CC-10.4/10.5。


### CC10-CONCURRENT-PROFILE-R3：r15原连接池诊断及正式R6启动

目的：检验鉴权快照复用、空scope写入移除、事件构造移出主循环和共用追加连接在实际并发中的影响。控制变量沿用并发诊断R1：Agent r15/Spring r6，原池5+overflow10、一次一个方案、各10预热/100采样、并发20；Qwen、MySQL持久化及JVM配置不变。命令python tests/run_context_concurrent_profile.py --version r3 --lifecycle-script .runtime/context-coreference/cc10_connect_profile_lifecycle_r15.py，退出0。

实测B2/完整HTTP P95为1028.91/739.64ms，完整相对变化-28.11%；Engine P95为783.97/363.90ms，连接借用P95为704.87/336.07ms。两组200采样、20预热，0错误、全部首有效内容可观测、订单/退款/投诉/工具执行增量0。连接计时包含等池、建连及pre-ping，不能全部解释为纯排队。

结论：本轮完整方案未出现相对退化，但冷启动/资源调度波动明显，单批带计时装饰器结果不是正式性能通过证据。已用未装饰真实入口启动R6正式复测：python tests/run_context_control_performance.py --lifecycle-script .runtime/context-coreference/cc10_pair_lifecycle_r15.py --output tests/results/cc10-control-performance-r6.json。仍是control-http-sse-r4、三方案、1/5/20、每组10预热100采样、三批，原P95退化门槛不变。R6尚未完成；正式R5并发5/20阻塞结论保留。证据cc10-concurrent-profile-r3.log/json及各方案JSONL。


### CC10-CONTROL-PERFORMANCE-R6：完整测量结束，串行仍阻塞

目的：验证r15减少数据库空写/连接及线程构造后的正式性能。控制变量保持control-http-sse-r4、Agent r15/Spring r6、原池5+10、每组冷启动、三档1/5/20、每组10预热/100采样、三批、Qwen和MySQL持久化/JVM不变。命令python tests/run_context_control_performance.py --lifecycle-script .runtime/context-coreference/cc10_pair_lifecycle_r15.py --output tests/results/cc10-control-performance-r6.json，退出0。27组2700采样、270预热、0错误、2700首有效内容实测，订单/退款/投诉/工具执行0增量。

|并发|批次|B2 P95 ms|完整P95 ms|变化|
|---|---|---|---|---|
|1|1|149.93|152.76|+1.88%|
|1|2|117.61|130.85|+11.26%|
|1|3|150.23|172.56|+14.87%|
|5|1|296.72|250.76|-15.49%|
|5|2|176.77|220.85|+24.94%|
|5|3|185.82|197.33|+6.20%|
|20|1|1074.81|1171.39|+8.99%|
|20|2|1210.10|1228.00|+1.48%|
|20|3|1163.86|1420.89|+22.08%|

结论：并发5、20各一批超过10%，不触发原三批至少两批阻塞条件；串行两批分别+11.26%、+14.87%，仍阻塞CC-10.4。脚本退出0只代表测量完成，不能标性能通过。R3单轮诊断未在正式三批全部复现，继续归因串行额外数据库开销，不调整门槛、不只挑通过批次。已启动r15普通真实链路、两类传输故障和原租约摘要恢复复验；39条在线对照和最新UI仍未运行。证据tests/results/cc10-control-performance-r6.json及cc10-control-performance-r6.log。


### CC10-R15-LIVE-RECHECK：最新真实业务、传输故障和摘要恢复通过

同一主Agent按顺序运行冻结Agent r15/Spring r6，命令python .runtime/context-coreference/run_cc10_r15_live_recheck.py，退出0；每阶段先记录退出码再推进，生命周期仅操作已登记PID/cwd/create_time，未改其他任务服务或设备。

- 普通及事务：pytest tests/test_context_e2e_live.py tests/test_context_e2e_transactions_live.py -q，18通过384.25秒。覆盖十三类普通请求、第二项选择/报价/取消、多列表澄清、远期最早已验证门店、数量1→2重新报价、复合购买两次确认及真实Agent重启。证据cc10-live-r15-tests.log及cc10-live-r15/逐例JSON。
- 传输故障：pytest tests/test_context_faults_live.py -q，2通过61.08秒。真实读取503发生在转发前且无业务写；真实建单提交后断开响应，只产生一笔未支付订单，Agent保留不确定状态，重复确认不额外建单或支付。新代理审计cc10-fault-audit-r2.jsonl，旧r1审计保留；证据cc10-fault-live-r2-tests.log及cc10-fault-live-r2/。
- 摘要中断：pytest tests/test_context_summary_restart_live.py -q，1通过98.70秒。实际来源领取后终止Agent，边界仍0；原60秒租约自然过期后新进程实际Qwen提交原片段，attempts=2、边界1，原始事件指纹及来源引用一致，业务0增量。证据cc10-summary-live-r2-tests.log及cc10-summary-live-r2/。

结合此前r15 CAS-R2通过，真实链路功能回归暂无新增阻塞。正式R6串行性能仍阻塞，39条在线对照、最新UI和综合回归仍待完成，不能勾选整项。

在线留出首次调用前的自审发现旧B2没有purpose字段时逐例检查写False、复合目标仅有清单即算目的可观测。新增指定红测1失败3通过1.63秒；修复为缺失目的记None、只对完整观测目的评分，观测与正确分母独立。组合验收器/真实执行键/传输usage测试16通过1.19秒。证据cc10-purpose-observation-red-r1.log、cc10-purpose-observation-green-r1.log。39条金标、预期与冻结SHA均未修改，在线尚未调用；需在实际首调用前重新固定验收器元数据。


### CC10-SERIAL-PROFILE-R3 / R16-COMBINED-READ：定位串行开销并减少一次读取

目的：R6串行仍阻塞，按真实HTTP、Engine、连接、SQL和提交边界归因。Agent r15/Spring r6、各20次串行真实取消、原连接池、无模型调用；命令python tests/run_context_control_profile.py --version r3 --lifecycle-script .runtime/context-coreference/cc10_connect_profile_lifecycle_r15.py，退出0。B2/完整HTTP平均114.30/139.46ms，Engine平均12.81/20.69ms；Agent提交均20次，SELECT 40/100、INSERT 20/60、UPDATE 0/20，DELETE均0，业务不变。总提交220/223含启动/其他短事务，不能当每轮固定次数；带计时装饰器且只有20次，属于诊断而非正式门槛证据。证据cc10-control-profile-r3.log/json及方案JSONL。

退出r15产品验收冻结后，以真实MySQL新增两个指定红测：取消最多四次SELECT、行锁后事件及摘要段最多两次SELECT并保留已提交摘要及重建；旧实现分别仍为五次/三次，2失败6未选2.91秒。修复在同一事务中UNION ALL读取事件与全部不可变摘要段；不复制旧快照摘要，不删原始事件、不削弱行锁/CAS，仍按追加后的原始来源重算摘要哈希，迟到事实仍使旧段失效。原独立重建和摘要提交继续原查询入口。组合存储/摘要/原子取消/连接50通过57.22秒；证据cc10-combined-read-red-r1.log、cc10-combined-read-green-r1.log。

r16精确树c25218f583ddb61670591b476f182252bc3fce43a5d6bb2774f409f7ca5c6851及五套独占生命周期已固定，Spring源码与r6一致。完整隔离上下文回归/compileall运行中，真实CAS、摘要恢复和性能须对r16复验。39条在线首调用前验收器也已重新固定；原金标SHA不变，在线未调用。正式R6串行阻塞仍保留，不能以减少查询数或50项绿测判性能通过。


### CC10-R16-ISOLATED：完整隔离上下文回归及编译通过

同主Agent对冻结树c25218f583ddb61670591b476f182252bc3fce43a5d6bb2774f409f7ca5c6851运行test_context/coreference/conversation/summary/fact/reference/synthetic系列（排除需真实服务的*_live.py），加test_dag_planner及test_agent_service_dag：400通过、0跳过、111.16秒。随后python -m compileall -q conversation intent dag service evaluation退出0。真实MySQL使用本任务13316，临时目录cc10-r16-isolated-tmp，不使用开发工作区构建；证据cc10-r16-isolated.log及cc10-candidate-r16-freeze.json。唯一提示是既有AnyIO接口弃用警告，不是测试失败。

R16实际串行连接/SQL/提交诊断R4已启动，用相同外部适配器与原池比较B2/完整，尚无最终结论；R6正式串行阻塞仍保留。CC-08保护源码和发布7项字节证据未变，原v6合成模型质量证据可按相同版本复用，不代表真实十三类Agent端到端质量或性能已通过。最新实际链路/在线对照/UI及CC-11仍须完成。


### CC10-SPRING-PROFILE / SOURCE-EFFICIENCY：定位冗余读取及来源插入

R16串行诊断R4退出0，各20次真实取消，Agent SELECT由r15的100降至80（B2仍40），Agent提交均20；本轮B2/完整HTTP均120.21/159.07ms，Engine均12.99/22.74ms，不能据查询下降宣称延迟达标。证据cc10-control-profile-r4.log/json。继续只针对本任务Spring增加相同Hibernate统计开关，未修改产品或正式门槛。

首轮SPRING-PROFILE-R5两方案统计段均未观测，断言退出1；不能将它解释成零SQL，首次日志/结果保留。显式JVM参数开启统计后，预检Agent未传CC10_PROFILE诊断标志而退出；任务进程已按PID/cwd/create_time回收，Spring本身已实际输出206统计段，记录cc10-spring-stats-r2-preflight.log和cc10-spring-stats-r2-recovered.json。原驱动正确传入诊断标志后SPRING-PROFILE-R6退出0：同20次取消，B2/完整各200个JPA会话，实际JDBC语句320/560、JDBC耗时657.73/781.78ms。分布B2为2条×60、3条×40、1条×80、0条×20；完整为2条×40、8条×20、6条×40、1条×80、0条×20。无定时JPA任务，统计包含同负载SSE/POST的数据库会话；带统计日志的HTTP耗时不是正式性能证据。证据cc10-spring-profile-r6.json/log，生命周期及配置摘要分别固定保留。

沿代码定位来源beginInput：SessionService.start已锁定并校验会话，随后issue重复读取同一会话，JPQL还提前刷新trace更新；手工分配的新UUID来源被默认JpaRepository.merge先查主键再插入。新增真实JPA/H2计数红测2失败、0错误、0跳过，分别8>5及6>5，命中指定断言，证据手机cc10-source-efficiency-red-r1.log及Surefire报告。修复仅让本类私有issueLocked复用同事务已校验持锁实体；公开issue保留原输入、归属和epoch校验。来源实现Persistable，创建直接persist，PostPersist/PostLoad标记已有记录，公开四项来源DTO不变，无新数据库列。

开发组合36通过0失败0错误0跳过，包括输入去重/正文冲突/并发顺序、来源归属/epoch、历史关联、旧协议、终态事务和断连。H2计数仅证明JPA路径，不冒称MySQL性能。Spring r7树a2534f79149532aa4074f322a92ceefd16d1d6ab07752b9c4deb023964657622（15个明确backend增量）已冻结，隔离36项与package运行中；Agent仍同r16树c25218f583ddb61670591b476f182252bc3fce43a5d6bb2774f409f7ca5c6851。真实链路和原三档性能必须复验，R6正式串行阻塞未解除。39条在线和最新UI未运行，未合入master。


### CC10-R16-S7 / CAS-R3：最新精确源码复验

- 2026-10-11 20:05：Spring r7精确隔离36项通过、零失败/错误/跳过，package退出0；Agent r16/Spring r7真实双进程CAS R3通过16.19秒，旧版本冲突后新事务接受4→5，原句/闭合各一份，工具及业务增量0。原条件正式R7性能复测运行中，R6串行阻塞尚未解除；39条在线、受影响真实链路、最新版UI及综合回归待验收。

证据：手机仓 `.runtime/context-coreference/cc10-spring-r7-freeze.json` 固定树 `a2534f79149532aa4074f322a92ceefd16d1d6ab07752b9c4deb023964657622`，`cc10-spring-r7-isolated.log` 及对应Surefire XML记录36项零失败/错误/跳过与package退出0；Agent `cc10-cas-live-r3-tests.log` 记录1通过、16.19秒、退出0，`cc10-cas-live-r3/real-cas-cancel.json`、`cc10-cas-audit-r3.jsonl`保留实际两进程证据。测试未调用业务工具，故不替代业务链路复验。R7正式性能使用原27组/2700采样/270预热条件，不修改10%门槛；运行完成后另记结果。


### CC10-CONTROL-PERFORMANCE-R7：原条件完整复测

时间：2026-10-11 20:51（北京时间）。目的：复验R6串行退化修复；控制变量、27组/2700采样/270预热、三方案交替顺序、模型与连接池保持原冻结条件。候选为Agent r16树`c25218f583ddb61670591b476f182252bc3fce43a5d6bb2774f409f7ca5c6851`、Spring r7树`a2534f79149532aa4074f322a92ceefd16d1d6ab07752b9c4deb023964657622`。

命令：`python tests/run_context_control_performance.py --lifecycle-script .runtime/context-coreference/cc10_pair_lifecycle_r16_s7.py --output tests/results/cc10-control-performance-r7.json`。原调用会话号因工具输出截断不可恢复，未虚构进程退出码；结果`completed=true`、27组完成且测量进程已退出，已逐组核对100采样/10预热、错误0、首内容100及业务前后一致。

|并发|批次|B2 P95(ms)|完整 P95(ms)|变化|
|---|---|---|---|---|
|1|1|160.43|162.84|+1.50%|
|1|2|144.76|165.29|+14.19%|
|1|3|126.43|130.86|+3.51%|
|5|1|163.85|314.89|+92.18%|
|5|2|430.28|210.41|-51.10%|
|5|3|191.52|177.04|-7.56%|
|20|1|1051.50|1127.04|+7.18%|
|20|2|887.12|999.23|+12.64%|
|20|3|814.90|876.96|+7.62%|

结论：并发1/5/20各仅一批退化>10%，原规则“同档三批至少两批>10%”未触发，R7解除该无模型控制路径性能阻塞。存在单批波动，尤其并发5首批+92.18%，不据此宣称普遍提速或模型路径性能达标。保留R1—R6失败/未完成证据。完整结果：`tests/results/cc10-control-performance-r7.json`；日志：`.runtime/context-coreference/cc10-control-performance-r7.log`。后续：39条在线首次对照已启动，不计为已通过；最新业务/UI与CC-11仍须实际执行。


### CC10-ONLINE-R1：首次对照中发现真实失败及评测计数问题

时间：2026-10-11 21:03（北京时间），测量仍在运行，未写通过。首批基线13类意图13/13，真实订单/退款/投诉均无增量；近期窗口首批意图/目的/工具规则13/13。完整方案首两批发现至少3个真实过度澄清场景，必须保留在端到端分母。上海推荐的原始候选为city_code，原文片段上海、value为demo，被既有text_value_not_in_span校验正确拒绝；不能降低原文约束或把此澄清改成成功。套餐/评价两例目的解释被拒绝，原始响应未保留，尚不能断言具体原因，需要补充不含私密正文的拒绝原因诊断。

评测问题：当前before/after采用控制路径counts函数，其中含agent_tool_executions；查询工具执行也因此使business=false。原始计数全部保留，结束后先建立红测，再将工具执行计数与三种业务写入分别评分，另出派生报告，绝不覆盖首次结果或改金标。decision-model-preview部分响应只有输入token没有输出token，保持usage_unobserved；汇总token只表示已观测部分，不能把缺失输出当零成本。


### CC10-ONLINE-R1-FINAL / INTERPRETATION-R17：首次失败保留与协议修复

时间：2026-10-11 21:15（北京时间）。R1真实三方案、三批、固定并发3全部117场景结束，原命令退出1（必需行为断言失败），不是测量未完成。原始`tests/results/cc10-online-matrix-r1.json`不覆盖；计数修复后的派生`cc10-online-matrix-r1-rescored.json`记录父结果及评分器SHA，只改business检查和其派生通过数，其他检查、时间、模型与工具证据不变。日志`cc10-online-matrix-r1.log`。

|方案|意图|目的正确/观测|绑定|工具规则|端到端|P95(ms)|模型HTTP|已观测输入/输出token|usage缺失|
|---|---|---|---|---|---|---|---|---|---|
|b2|38/39|0/0|0/9|27/39|0/39|16550.63|102|296057/6855|40|
|recent|39/39|39/39|9/9|39/39|39/39|20372.21|130|575270/10683|39|
|full|39/39|37/37|7/9|36/39|36/39|21764.82|129|562078/10380|39|

三方案订单/退款/投诉各39/39无增量。B2目的和绑定证据缺失，端到端0/39不能解释成意图0%；其意图实际38/39。完整方案三例仍失败：store_recommendation-1错误城市候选导致澄清，deal_recommendation-2与review_query-2解释被拒绝。原响应未保存，不能推断后两例为哪一种字段错误；HTTP输出未达到2048上限，也不能冒称输出被截断。近期窗口39/39优于本轮完整36/39，保留该反例。单轮、短前缀、不完整usage及轻量离线回归期间的在线耗时只作描述，不宣称模型路径性能达标或完整方案质量更高。

根因与修复：业务计数红测1失败4通过、指定断言正确触发；排除agent_tool_executions但保留业务键集合核对后，在线/计量/执行证据21项通过1.57秒。类内解释请求缺完整响应信封和turn_role枚举，新增8红测/1通过；补完整既有结构、JSON模式、城市来源及安全原因码后22项通过1.30秒。真实MySQL检查点缺拒绝原因的红测正确触发（1失败39未选）；保存程序原因码后相关71项通过30.30秒。源码改动限类内解释、提供器、诊断及验收器，不改原意图三层顺序、绑定四个受保护策略文件、置信度阈值、对象/原文校验或确认授权。运行中的r16冻结源码保持不变，新修复另建r17候选。

第二版39条在任何在线调用前于21:14:15冻结，每类3条，SHA `5b0fd9dc236797016c449a1449412bab3b1b40d03c537fe1facd0b6a4e735409`，与R1主问题无逐字重复，仍包括13类及能力缺口。R1现在只用于历史和开发诊断，不能把重跑R1称首次留出。新版本仍待隔离/真实/在线/UI验收，CC-10不得勾选。


### CC10-GROUNDED-FILTERS：已验证限制必须进入工具筛选

时间：2026-10-11 21:22（北京时间）。r17隔离树`95b56a44d58718213954f6ed83d74865caa9aa021e0bcbf0da917ed89039f264`已完成415项通过128.66秒、compileall退出0，证据`cc10-r17-isolated.log`。该候选尚未调用第二版在线语料。静态核对发现active城市/品类事实未进入后端筛选、页面地区覆盖当前限制，以及固定门店套餐绕过新限制。8项真实MySQL/生产状态机红测均触发指定功能断言，无环境失败，证据`cc10-grounded-filters-red-r1.log`。

修复：固定city_code→cityCode与category映射进入contextFilters；门店与套餐发现消费相同的已校验字段，明确城市也决定结果展示分支；固定门店带当前城市/品类限制时，先用真实search_stores复用后端筛选及品类展开，再按公开ID求交，不在Agent臆造城市/品类映射，不符合则如实返回无匹配，不继续列套餐。无上下文的原2.0行为保持原路径。组合回归命令：`python -m pytest tests/test_context_grounded_filters.py tests/test_context_execution.py tests/test_agent_service_reads.py -q`，57通过42.72秒、退出0，日志`cc10-grounded-filters-green-r1.log`。该组HTTP为明确替身，只证明生产状态机参数/分支和真实账本，不冒充实际后端筛选或在线模型质量。

r17第一用冻结记录保留为未调用；新修复另建r18精确候选，必须重新隔离并用同一未调用R2语料验收，不能沿用r17作为最新源码通过证据。无模型取消路径未改，R7历史测量保留其精确版本与范围，不将其表述为r18全路径测量。


### CC10-R18-ISOLATED / ONLINE-R2-START：最新修复精确验证

时间：2026-10-11 21:27（北京时间）。Agent r18树`2ba6edba150129b8e21a827feace5f77db55ccdfb2d87efe7604c7783fc1e0a6`，105项覆盖文件，隔离上下文/指代/账本/摘要/事实/引用/合成守卫及DAG组合423项通过109.42秒，compileall退出0，日志`cc10-r18-isolated.log`，原生MySQL配置显式提供，无跳过；唯一第三方弃用警告不影响结果。Spring仍固定r7树`a2534f79149532aa4074f322a92ceefd16d1d6ab07752b9c4deb023964657622`及既有36项/构建证据。

R2首次对照已启动，命令：`python tests/run_context_online_matrix.py --lifecycle-script .runtime/context-coreference/cc10_measured_lifecycle_r18_s7.py --dataset tests/fixtures/context-online-r2/heldout.yaml --measurement-id cc10-online-r2 --output tests/results/cc10-online-matrix-r2.json`。首用冻结`cc10-online-r2-harness-r18-s7-freeze.json`先核对全部文件SHA，取代未调用的r17候选；任何结果仍待完成后核对，不提前写通过。

旧证据适用范围核对：r16与r18的RunEngine.execute等控制处理方法AST一致，store/session/state及绑定四个受保护文件逐字节一致；改动仅类内解释、读取/套餐筛选路径。R7只说明其原冻结无模型取消路径，不转述为全路径r18实测；CC08 v6只说明未改变绑定组件质量，不能代替当前在线目的/筛选质量。旧r15真实业务和r4 UI不用于声称最新版通过，仍需复验。


### CC10-COMMIT-BYTE-PREFLIGHT：冻结证据的Git字节闭包

时间：2026-10-11 21:32（北京时间）。提前核对最终提交闭包，尚未进入或勾选CC-11完成。独立GIT_INDEX_FILE临时索引read-tree HEAD后，只添加.gitattributes、CC08当前发布7项引用和R2语料/清单2项，并对真实git cat-file blob的SHA256与首次冻结摘要逐项比较；未修改开发索引、分支或冻结证据。首次8/9不一致（退出1），原因为Windows实际生成CRLF而text eol=lf在git add时规范成LF，证据`cc11-byte-preflight-red-r1.json`。

修复仅.gitattributes：对已冻结合成语料、清单、测量结果及策略/发布JSON使用-text，禁止Git换行转换；已按LF冻结的4份策略源码及评测配置继续原LF规则。再次使用新临时索引实际读取提交blob，9/9摘要一致、退出0，证据`cc11-byte-preflight-green-r1.json`。原始数据/结果字节及其摘要均未修改，没有测量后重签策略或重写留出；不能把此小范围预检替代最终两仓精确树隔离构建。

验收观测缺口：在线state_projection误读contextConditions，实际生产字段为contextConstraints，并将不存在字段伪装空列表。2项离线红测均准确失败（`cc10-online-projection-red-r1.log`）；正在运行的R2驱动暂不改动，测量结束后修正规范字段及纠正链投影，并在保留原文件的前提下从真实冻结检查点复核。原报告conditions空列表不代表账本未保留限制；该缺口不改变既有工具/业务/意图检查，但必须修复后再交付。


### CC10-CAPABILITY-PLANNER-R19：进度查询与逐目标权限修复

时间：2026-10-11 21:42（北京时间）。R2尚在运行，完整方案前26例23例通过，仍阻塞CC-10；保留首批投诉进度查询capability_purpose_conflict及复合查询两次goal_tool_not_allowed，不重写首次结果或金标。类内目的/能力缺口规则冲突：规格要求投诉、退款进度保留query并说明缺专用读取工具，旧校验却要求所有缺口都用unsupported。仅对这两个query组合保留capability_gap，其他缺口仍须unsupported，准备/提交/支付不放行。状态保存缺口布尔供诊断，不以它授权工具。

生成端补充与执行端同源的goal_tool_catalog，明确每个task.goal_ids仅关联该工具实际服务的目标，不能将所有目标复制到每节点；全局白名单、逐目标门控、阶段与确认校验均保持。实际被拒计划正文未保留，不能断言该两次拒绝的具体错误关联，此修改解决已确认的提示契约缺口，仍须实际模型复验。

回归建立：进度查询2例及规划权限目录1例准确触发3个功能红测，另5例通过（退出1，2.18秒，cc10-capability-planner-red-r1.log）。修复后解释协议、原解释、上下文DAG及原DAG规划45项通过3.80秒、退出0（cc10-capability-planner-green-r1.log）。仅修改开发树，正在测量的r18冻结产品和驱动保持不变。最新源码尚未冻结/隔离/真实验收，不能借45项局部通过勾选CC-10。


### CC10-ONLINE-R2-FINAL / MODEL-RESTORED：首次结果与账户故障保留

时间：2026-10-11 21:54（北京时间）。目的：在类内解释/筛选修复后首次测量新39条、三方案三批，同一真实前缀、模型版本、并发3及既定批序，合计117例。完整命令见CC10-R18-ISOLATED段；结果`tests/results/cc10-online-matrix-r2.json` completed=true，命令退出1，必需行为断言失败，绝不标通过。数据集及首用SHA不变。

|方案|意图/39|目的正确/观测|指代/9|工具/39|端到端/39|完整P95(ms)|首内容观测/39|模型HTTP/错误|usage缺失|
|---|---|---|---|---|---|---|---|---|---|
|b2|36|0/0|0|25|0|16577.16|39|101/0|39|
|recent|28|26/36|5|26|24|25394.09|36|119/14|49|
|full|27|24/35|6|28|23|28249.03|38|118/26|52|

三方案订单/退款/投诉均39/39无增量。所有失败均保留原分母；B2目的无观测不冒称分类为0%。前两批存在真实功能失败：完整投诉进度能力/目的冲突、复合查询goal_tool_not_allowed及优惠券unsupported_conditions不来自原句；近期另有无证据ID及将优惠券可使用状态误解成操作。第三批两个模型连续400/403，前缀也失败，不能将所有失败归因代码或从分母删除。前景错误14/26不含前缀与后台请求；usage缺失保持未观测，token只表示已观测部分。原报告保留首次观察，R2耗时受账户故障影响，不作模型路径性能达标结论。

外部诊断：21:45最小重模型请求返回400/code=Arrearage（欠费）；21:46按生产问题契约的决策SDK返回TypeSafePermissionDeniedError/403，未取得其进一步原因，不擅称与重模型同一原因。证据cc10-model-availability-r1.json及cc10-decision-availability-r1.json均只存状态和白名单原因。用户明确表示已充值后，21:50复查重模型200、决策SDK成功（cc10-model-availability-after-topup-r1.json），外部可用性阻塞解除；不将两次探针算质量测试，不替换模型或密钥。

限制观测修复：保留2项红测，规范contextConstraints/operation/scope/goal_ref/supersedes投影修复后11项通过1.37秒。按计量中的同用户同会话，核对实际run完全相同后补充派生报告，不改首次原结果/评分/耗时。R1与R2各117/117 run匹配；限制字段分别46/31例有观测、1/0条事实，其余明确未观测（包括B2无该字段），不能据此宣称所有限制保留或丢失。派生文件cc10-online-matrix-r{1,2}-constraints-recovered.json带父SHA及投影器SHA。

最新离线源码：r19树d151823aa52eb5b8e806b685174570d09701636d09b4620822dbdd5e5d3179e9，全量命令python -m pytest tests -q --disable-warnings --tb=short，1030通过、43跳过、1警告、155.54秒，compileall退出0；跳过不计真实验收通过，日志cc10-r19-full-isolated.log。规划权限表须同时解释既有购买→支付、退款准备→申请、投诉准备→提交三种确认阶段；指定遗漏提示红测1失败，修复后17项通过1.33秒。新增r20仅改变dag/planner.py及其回归测试，树49c9efb7738798a596dd5b09b1f6773fbf54b9c80340568e9d64964ee461781f，精确隔离17项及compileall退出0（cc10-r20-dag-isolated.log），其余r19未变证据可复用，但最终拟提交树仍需CC-11全面验收。

R20/Spring7最新普通/事务/故障/摘要实际链路已启动，未提前判通过。第三版39条在21:53:08先冻结，SHA62d42a71c7861ca408b37b5350553d27e5aa17e28d57264194c4d1e2f68e5b20，与前两版主问题无逐字重复；同模板的合成数据不代表独立生产分布。R3首用驱动r20-s7冻结，尚未在线调用；真实链路结束后再按相同条件测量。CC-10及CC-11仍未完成，未合入master。


### CC10-GAP-READ-R21：能力标记与只读目的彻底分离

时间：2026-10-11 22:02（北京时间）。r20/Spring7真实正常/事务18例实际结束：17通过、1失败、382.06秒、退出1（cc10-live-r20-tests.log及cc10-r20-s7-live-recheck-stages.json）。唯一失败为“查询我的团购订单”：意图正确，NEEDS_INPUT、工具0、业务0，真实同用户同会话检查点原因capability_purpose_conflict。其余通过保留，但最新修复改变解释提示，受影响模型链路必须重跑，不据17例标全任务通过；驱动停止后续故障/摘要阶段，未运行不作通过。

根因：前一次只对投诉/退款允许query+gap，仍将模型能力布尔误当其他只读目的的执行条件。对照原规格6.4逐类只读目的与工具门控，能力缺口是对所需信息的观测，不能把合法查询升级成申请，也不能仅因布尔标记伪造目的歧义。初次新增store_info+gap必须拒绝的负例来自实现者推断而非冻结规格，本轮公开纠正该推断；不修改已有留出金标、安全确认门槛或允许工具。八类业务query均可保留gap观测；准备、提交和支付遇gap仍停止，查询仍只执行本目的既有只读允许集。

同时给解释模型补齐执行端同源目的工具目录，避免提示未列订单工具、模型据历史没有出现而错误判断无能力。首次目录红测因IndexError而非指定断言失败，不算建立通过；补明确缺目录断言后，在未修改r20提供器上精确重放，指定断言失败（cc10-gap-catalog-red-r2.log）。八类query中六个新增准确红测失败、6通过，目录/解释/状态机/意图策略组合88通过43.59秒、退出0（cc10-gap-read-green-r2.log）。准备与写目的、确认版本、对象来源和逐目标权限均保持严格校验。

精确拟提交源码：本次使用独立GIT_INDEX_FILE添加明确108项增量，只有当前发布两个忽略结果定向force-add；生成Git树055539e5986e77877d64e2368c0a4713616b7756后实际git archive为r21，源码树摘要0eaf02bc45386bf0341ffd52d949669eaa9396ec7189b66c37d27fe0a026d17c。签名7项与R3数据摘要逐字节通过；开发索引、HEAD与master均未修改。该树包含截至此时源码与规格/计划，后续只回写实际报告/状态，不回改验收门槛。正在对真实Git归档执行全量回归及编译；尚未取得结果，不提前判通过。R3金标未调用，r20首用驱动保留为未使用，另冻结r21-s7首用驱动，数据SHA不变。


### CC10-R21-GIT-ISOLATED：精确拟提交源码回归通过

时间：2026-10-11 22:08（北京时间）。在独立Git索引树055539e5986e77877d64e2368c0a4713616b7756的实际归档r21中，命令python -m pytest tests -q -ra --disable-warnings --tb=short --junitxml <本任务安全路径>，1036通过、43跳过、1警告，177.28秒，退出0；python -m compileall -q conversation intent dag service evaluation退出0。日志cc10-r21-full-isolated.log及XML保存实际各例结果。43跳过不计通过，包括须显式启动的当前真实链路和历史任务服务、未配置的旧库及双仓检查；随后对双仓项显式配置MOBILE_PROJECT_ROOT=C:/fdz-build/.runtime/cc11-phone-r1，精确两仓归档实际契约对照34项通过1.78秒、退出0（cc10-r21-cross-repo.log）。真实服务另行运行，不用单测skip代替通过。

手机仓库亦用独立索引冻结16项明确增量（15后端文件及Maestro流程），Git树d362ec91296c5890b63c4ecb85d2880438f6b602，归档摘要1a5186aed1caab377b151471aec418f676bfffbd3837efe1dcb3251480e0a4aa。首次长目录解包遇Windows FileNotFoundError，未开始构建；保留首次失败，完全相同Git树改为C:/fdz-build/.runtime/cc11-phone-r1后解包通过。后端源码/配置/契约与已验r7只存在换行差异，无非换行变化。Android按照既有Gradle固定SHA仅补齐3个必要二进制依赖，138373896字节；它们不纳入本任务Git增量，不增加ASR源码或声称ASR已验收。记录cc11-phone-proposed-r1-freeze.json及cc11-android-dependencies-r1.json；该精确归档尚待后端全量与Android构建，不能写构建通过。

最新r21/Spring7十三类正常实际查询现均通过；多轮、事务、故障及摘要阶段继续实际复验，尚未提前勾选。生产四开关仍关闭，未合入master。


### CC10-R21-LIVE / RULE-MATRIX-R2：真实链路和逐类组件结果

时间：2026-10-11 22:22（北京时间）。同一主Agent、r21精确Git源码/Spring7、独占合成数据库、未替代模型网络的实际验收已结束：普通/多轮/数量纠正/复合购买及重启18项通过399.10秒；真实读取503和建单提交后丢响应2项通过（准确时长见cc10-fault-live-r3-tests.log）；摘要实际worker中断/租约到期/再次真实模型生成1项通过100.51秒。三个命令退出0，cc10-r21-s7-live-recheck-stages.json completed=true，证明分别在cc10-live-r21、cc10-fault-live-r3、cc10-summary-live-r3。读取错误实际无执行/业务增量；写结果丢失保持uncertain及inFlightWrite，重复确认不重建/支付；摘要恢复边界1及原来源摘要不变，业务0。完整正式CAS保留r16/S7 R3真实双进程证据，其控制路径未改，适用复用理由另列，不把它写成r21新跑。

逐类规则补充：新增组件验收器按规格6.4人工选关键正反例，不读取生产允许表生成期望。开发自测78通过2.44秒；完善数值事实类型及合法外类意图后，先冻结独立验收器SHA/规格SHA/产品Git树，再在未修改r21精确产品归档上执行，78项通过3.32秒、退出0（cc10-rule-component-matrix-r2.xml/log及冻结JSON）。每类分别验证已知对象视图、有效限制、有效纠正、真实停点视图、歧义停止及目的工具门控；原文抽取、纠正引用合法性和真实来源另由专门测试/在线链路核验。该78项不是78次真实服务或真实模型请求，也不把原240输入契约覆盖冒称服务通过。

逐类证据矩阵docs/verification/context-coreference/cc10-rule-evidence-matrix-r1.json分别记录原输入数量、六项组件具体pytest ID、十三类真实正常场景和R3待测状态。第三轮39条留出三方案首次对照已启动（117例），首用前再次核对所有源码/驱动/语料SHA以及输出不存在；不提前判通过。命令python tests/run_context_online_matrix.py --lifecycle-script .runtime/context-coreference/cc10_measured_lifecycle_r21_s7.py --dataset tests/fixtures/context-online-r3/heldout.yaml --measurement-id cc10-online-r3 --output tests/results/cc10-online-matrix-r3.json。最新版UI及最终两仓构建/精确提交尚待验收，CC-10/CC-11未整体结案，未合入master。

### CC10-R3-IN-PROGRESS：恢复额度后的功能失败仍保留

R3第二批Full已出现三条功能失败：review_query-1为object_without_evidence；store_recommendation-2在目的query及城市槽位已保留后进入reference澄清；composite-2两次规划均被goal_tool_not_allowed拒绝。对应前台模型HTTP错误均为0，业务增量均为0，不能继续归因于先前欠费，也不能用十八条正常场景通过替代本轮失败。完整首次对照继续使用未修改的r21冻结源码，结果不覆盖、不删除失败、不改金标；随后再做定位修复。

性能/CAS复用范围补证：cc10-r16-r21-reuse-scope-r1.json逐定义AST比较表明，service/engine.py仅_interpret_context和_read改变，providers仅interpret改变，DAG Planner仅_build_prompt改变；store/session/state以及三项绑定/预算模块定义均未变。R7测量的是无模型取消控制路径，真实CAS测量是同一持久化/CAS路径，均不经过上述变更定义，允许复用既有证据并保留原测量版本。该比较不表示r21所有模型/查询路径性能通过，不把历史实测日期或源码版本改成r21。

### CC10-R3-FINAL / VOCABULARY-R22：首次对照失败、金标冲突和修复边界

R3全部117例完成，命令退出1，质量断言失败，原文件及金标保留。Full端到端34/39、意图38/39、目的35/36已观测、必要绑定及真实参数8/9、工具34/39、业务无增量39/39；Recent35/39、意图38/39、工具35/39；B2目的未观测，不能将passed=0解释为零准确率，实际意图30/39、工具21/39。完整耗时P95分别Full30035.0668、Recent29440.1217、B245664.9820毫秒；首有效内容分别测得37/39、39/39、38/39。前台HTTP错误Full5/136、Recent5/134、B245/127；usage未观测44/44/78，实际输入输出token仅部分计量，不冒称完整成本。原始摘要保存于cc10-online-matrix-r3.json。

修正前节进行中观测：最终计量回填后，review_query-1和store_recommendation-2均含ConnectError，不能再说它们全部HTTP错误为零；没有再见到账户欠费的证据。store_recommendation-2目的及城市正确但引用模型连接失败后安全澄清；review_query-1是object_without_evidence，后续只读诊断首先复现引用建议invalid_model_output及槽位复制同scope已知storeId，但未形成有效绑定，仍应拒绝；第二次诊断绑定合法且解释通过，不能把诊断通过改写成首次通过。

composite-2、composite-3各两次均以goal_tool_not_allowed拒绝；只读模型诊断确认均把coupon/query目标分配给list_user_vouchers。权威契约两工具描述含糊地使用“本人券”，现两仓同步明确团购券voucher与抵扣优惠券coupon，保持工具名/Schema/权限/确认/两次规划上限不变。同时修正新规划输出示例漏intent/purpose，增加仅由受控目录枚举构成的细分拒绝码；未知工具文本不进入反馈。三个指定断言真实失败、一个安全反例通过（cc10-vocabulary-red-r1.log，退出1），修复后的组合74项通过10.16秒、退出0。只读真实模型开发诊断的两个组合均首轮选择query_coupon与list_user_orders且计划核验通过，尚不计真实工具执行验收。

refund_after_sale-3原句为“请读取我已购团购券的退款规则”，三个方案均输出FAQ。既有config/intent_templates.yaml明确“团购券的退款规则是什么”为退款意图反例，原冻结金标与原规格存在冲突；不修改分类器迎合该金标，也不覆盖R3或追认其通过。另冻R4三十九条未使用句子，冻结时核对既有意图定义摘要ea2a2c0e00f2d7a41893a889d94bde27a860a9175f843b42143f423d19299178，退款仅测本人券实际可退资格；保留三个需模型语义回指的表达及其余确定性表达，不删原失败。R4数据SHA89cae075cce1c8fecae9d550c4641bed70569191ef4bb5a3306c933cd49d27ef，尚未调用，不能提前判质量通过。

手机精确Git树d362ec91296c5890b63c4ecb85d2880438f6b602的隔离Maven实际230测试、57套件、0失败/错误/跳过，test和package均退出0。新的契约描述增量会重新冻结手机拟提交树并验证，原r1证据保留。Android构建及最新UI仍未运行，CC-10/CC-11未结案，未合并master。


### CC10-R23 / PHONE-R2：精确隔离构建与受影响事务复验

时间：2026-10-11 23:11（北京时间）。Agent精确Git树7e91632d2b1dad9d2cd68d08f72cbf53d27020b9，源码摘要a27fe963b387eeb314b38185fc45e53306e5df39ad34f61212c4041b434fd1dc；手机精确树50322f9b8a866e445e079272dca99c10cac28ed2，归档摘要97a7ad6dee689dc27c2df6a6748dd6cff248e86f31226aa7d3b5ac41858fda0b。R22首次全量因契约摘要未更新和跨仓指向旧r1快照失败2项，1117通过/42跳过，退出1，原证据保留；补齐manifest.yaml/source.sha256并指向对应手机r2后，r23实际1119通过/42跳过/1警告，154.11秒、退出0，compileall退出0。42项均为须显式启用的真实服务/历史任务条件，不当通过；双仓实际字节核验本轮通过。

手机r2实际Maven230测试、57套件、0失败/错误/跳过，test及package退出0。Android初次命令因PowerShell拆分带点Gradle参数未启动构建任务，退出1；正确引用参数后同一树四项任务全通过，4分55秒、90任务实际执行、392单测/78套件全通过。lint为0 Error/0 Fatal、710 Warning，不能写零问题；本任务Android业务源码未修改。构建使用既有JDK、固定三项SHA二进制依赖、offline、workers1、Gradle堆1024m及Kotlin进程内编译，API固定8083。本轮应用238397684字节，SHA650fe418c67bad87816f95cc954058f20bc1ea0af44a4c8849c5f5502b6c4954；测试包553835字节，SHA405345bf092841a2171ca10361d2e7201dbfb7305a200b876b5c1c728ba601f1。尚未跑最新版UI，旧可用APK暂不删除。

实际r23/Spring8事务首次驱动在隔离目录触发合成白名单父目录保护，2项均在业务验收前失败，2.37秒，退出1；未改保护断言。恢复测试驱动主目录，核对测试与Git归档仅换行差异，实际产品仍从冻结r23及手机r2运行；2项通过63.38秒、退出0，包括数量1→2重新报价、组合购买与优惠券读取、实际Agent重启后另次确认支付。证据cc10-r23-s8-transaction-recheck-r2.json/log与cc10-live-r23-transactions-r2。r21其它正常/故障/摘要/CAS证据按未影响路径复用；旧2.0规划提示实际字符串逐字一致，新旧契约语义仅两个description字段变化，记录cc10-r21-r23-contract-and-legacy-equivalence-r1.json。无模型控制路径不经过DAG规划或工具说明，R7证据继续注明原版本。

R4首次39×3对照已开始：数据及20项驱动/适配器文件首用核验一致，实际产品r23、Spring8源码范围7aa39f7991b7d8954730f188f36baca802b09e561bfa60c8b05246a92b6957c3。新计量器仅补异常类型链和数值errno/winerror，不保存异常正文、不改变模型/请求/重试；旧适配器不覆盖。其首次测试误用中文HTTP头导致UnicodeEncodeError，不算指定红测通过；修正合成ASCII头后对未改r23计量器实际触发指定原因码断言，再对新实现10项通过1.17秒。合成10055只验证记录安全性，不代表本机实际出现该错误。适配器新冻cc10-online-r4-harness-r23-s8-freeze-r2.json，R4未完成、未提前判通过；期间不运行构建或AVD。

逐类证据矩阵另存cc10-rule-evidence-matrix-r2.json，保留R1历史状态；R2显示R3完整原始分母和FAQ金标冲突、r23全量中78组件再通过，以及R4运行中。CC-10/CC-11和最终UI、APK清理、精确提交仍未整体结案，未合入master。


#### R4进行中检查点（2026-10-11 23:24 北京时间）

已完成90/117；完整26/26、近期26/26，B2已完成38条但purpose未观测，不能用全部必需项计分冒充分类错误率。当前主问句HTTP错误0；最后一批仍在运行，尚未作最终质量结论。设备保持关闭、未运行额外模型诊断或构建，测量源码/驱动/金标不变。


### CC10-ONLINE-R4 首次留出实测（2026-10-11 23:30 北京时间）

- 目的：复验R3原始工具混用及解释协议修复。控制变量：R23 Agent、Phone R2/Spring8、同前缀、同模型、固定并发3、逐批交替；原冻结标准不变。
- 数据：13类×3条新主问句×3方案=117次场景；样例及答案在调用前冻结，SHA `89cae075cce1c8fecae9d550c4641bed70569191ef4bb5a3306c933cd49d27ef`。未覆盖额外限制/纠正/停点的在线抽取，不能以本轮取代对应专项。
- 命令：`python tests/run_context_online_matrix.py --lifecycle-script .runtime/context-coreference/cc10_measured_lifecycle_r23_s8.py --dataset tests/fixtures/context-online-r4/heldout.yaml --measurement-id cc10-online-r4 --output tests/results/cc10-online-matrix-r4.json`。

| 方案 | 场景全部必需项 | 意图 | purpose正确/观测 | 指代正确/必需 | 工具 | 业务 | 完整P95 ms | 首内容P95 ms/观测 |
|---|---|---|---|---|---|---|---|---|
| b2 | 0/39 | 39/39 | 0/0 | 0/9 | 27/39 | 39/39 | 15293.36 | 15252.47/39 |
| recent | 39/39 | 39/39 | 39/39 | 9/9 | 39/39 | 39/39 | 21800.65 | 21748.06/39 |
| full | 39/39 | 39/39 | 39/39 | 9/9 | 39/39 | 39/39 | 22143.84 | 22118.57/39 |

- B2缺少purpose及绑定目标观测，`passed=0`不代表所有意图或工具均错误；逐项分母见矩阵r3。
- 模型成本为供应商实际返回usage的观测值；未观测调用保留缺失，不能补零或用本地预算估算当实际token。
- b2：主问句HTTP 105次/错误0；已观测input/output 317470/7515，usage未观测39次；前缀观测164307/1500；包含前缀全部HTTP 183次/错误0。
- recent：主问句HTTP 129次/错误0；已观测input/output 575202/10402，usage未观测39次；前缀观测391560/11685；包含前缀全部HTTP 246次/错误0。
- full：主问句HTTP 129次/错误0；已观测input/output 574891/10387，usage未观测39次；前缀观测391560/11699；包含前缀全部HTTP 246次/错误0。
- 实际结论：完整方案39/39；保留原R1/R2/R3全部失败。本轮是模板相关的合成有限样本，不是生产质量保证，也不自动授权生产留存/上线。
- 证据：原始结果SHA `9e20eeea7b5b5cb6d7d157ba95913dd03a71be70337bbdecaf069bb9d28fd88a`；逐类六规则、原240输入覆盖、真实13类专项和R3/R4各项分母见 `cc10-rule-evidence-matrix-r3.json`。最新APK/UI及最终提交另记，尚不能据此勾选整项交付。


### CC10-UI-R5及阶段结案（2026-10-11 23:41 北京时间）

- 冻结产品：Agent R23 Git树`7e91632d2b1dad9d2cd68d08f72cbf53d27020b9`，Phone R2 Git树`50322f9b8a866e445e079272dca99c10cac28ed2`/Spring8；安装包SHA `650fe418c67bad87816f95cc954058f20bc1ea0af44a4c8849c5f5502b6c4954`，设备实际base.apk摘要相同。
- 在专用`Context_CC04_API36_20261010`/`emulator-5580`冷启动，1080×2400、420dpi、2GiB/4核；旧com.fandazi.app已卸载，com.dirror.music不存在，安装最新包并反向8083。未修改其他设备/8080/8091共享服务。
- 实际命令：`python .runtime/context-coreference/run_cc10_ui_r5.py`驱动冻结Maestro流程；Maestro JUnit 1流程成功、0失败，195.904秒，驱动退出0。八张实际截图均由同一主Agent查看，对照Figma56-134/56-404的聊天/卡片结构、色彩及导航；不声称报价与无报价参考稿逐像素一致。
- 实际列表顺序套餐3/1/2/4，第二项为套餐1；键盘发送、冷重启历史恢复、第99项澄清、数量1/82元报价及取消后旧确认失效通过。输入区既有键盘留白记录为观察，不阻挡发送；既有麦克风入口不算ASR验收。
- 双MySQL证据：list_deal_packages一次、get_deal_detail两次、create_purchase_quote一次，4次发送各关联唯一执行及action_version；闭合6轮，订单/退款/投诉均0→0。四写工具均未调用。
- 证据：手机`.runtime/context-coreference/cc10-ui-r5-results/report.xml`、`business-proof.json`、debug目录；仓内`cc10-ui-r5-verification.json`含八屏SHA及逐屏观察。整理器首次把整数执行计数当数组取len发生TypeError，未改变原始Maestro结果；修正后原计数4及闭合6核对通过。

| 步骤 | 实际结论与证据 |
|---|---|
| CC-10.1 | R4首次117完成/退出0，Full39/39、recent39/39；B2意图39/39、工具27/39、指代0/9，purpose未观测。保留R1/R2/R3全部失败及退款金标边界冲突。 |
| CC-10.2 | 最新R23事务2通过63.38秒及UI4次唯一执行；未受影响的R21真实13类/多轮/故障/摘要和R16/S7 CAS证据复用，具体范围及版本见前文。 |
| CC-10.3 | 正常/多轮18、故障2、摘要恢复1及CAS1实际通过；R23受影响的数量纠正、重启后两次确认和唯一PAID订单复验2通过。未改变原确认/资格门控。 |
| CC-10.4 | 控制性能R7完整27组2700样本/270预热，三档各仅1批退化>10%，未触发原2/3阻塞；R4全部含前缀HTTP零错误。在线完整P95 22.14s，较B2额外成本单列，不宣称全部提速；usage缺失未补零。 |
| CC-10.5 | 最新APK Maestro及八屏实际查看通过；准确安装摘要、六轮、四次唯一执行、业务零增量。 |
| CC-10.6 | 每类六规则组件6/6共78通过，原240只算输入契约覆盖；每类R4新留出3/3真实通过。分别给出意图/purpose/对象/工具/业务分母；本轮空限制/纠正/停点不能冒充抽取实测，另由组件和多轮专项证明。矩阵r3保留所有层级。 |

CC-10必需步骤证据齐全，本阶段冻结验收退出；回写计划不修改任何验收标准。CC-11仍待APK清理、包含最新计量测试增量的精确归档全量回归及双仓精确提交。模型绑定仅在合成本地数据库及scope白名单启用，生产四开关保持关闭；生产留存/上线、ASR及核销均没有被本次结案自动启用。
