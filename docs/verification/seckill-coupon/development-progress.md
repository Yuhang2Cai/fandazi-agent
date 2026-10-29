# 秒杀确认与开发检查点

2026-10-28用户对仅用户端规格与13屏Figma明确回复“确认”，SK01.4成立。完整冻结输入见[approved-inputs.json](approved-inputs.json)。规格与设计正文（包括原状态行）保持完整字节不变，进度只写报告与计划。

Agent工作树起点74dd3915aa59d0d9ef795e988ae92c5808fa395c，master为63d24939937f92643b333b2d281b9396d042d29c，初始干净。Phone重新核对master为afa44da6826c07b33a06ece4d3797082904aaa23，从该提交创建codex/feat-seckill-user，目录D:/project/phone-agent/.worktrees/codex/seckill-user；.worktrees已验证忽略。原Phone目录历史未跟踪资料不改动。当前App原生工作树工具只管理Agent仓，Phone使用git worktree回退。

同一主Agent按计划执行，后端行为定向测试先行，UI按确认Figma到XML；不派子Agent。商家范围移出，30必需场景和原性能门槛保持。真实设备清单仅只读发现10ACC72YNA000YC与emulator-5580，尚未占用或安装，不新增任何AVD。

Java17使用C:/Users/caid0/.jdks/ms-17.0.17，Maven使用既有IntelliJ随附maven3。基线执行GroupBuyOrderIdempotencyTest、PurchaseConfirmationTest共4项通过，0失败/错误/跳过，退出0；日志已归档至Phone工作树.runtime/acceptance/seckill-coupon/sk02/baseline-maven.log。既有契约未知关键字警告保留，不宣称无警告。

SK02.1尚未完成：Docker Desktop进程存在但管理接口只读查询无响应，只终止本任务查询，未重启共享服务。用户明确选择自行恢复、不重启；用户回复“好了”后复查desktop-linux/default各15秒超时，Windows命名管道连接成功但响应5秒超时，现有Ubuntu的Docker套接字也5秒超时。用户截图显示Engine running和mysql-server运行中；127.0.0.1:3306只读握手确认MySQL 8.0.44可达，尚未认证、建库或写入，不能等同本任务隔离环境已就绪。本任务尚未创建容器，不要求用户重启其他任务容器。独立Windows MySQL下载曾以curl退出56中断，失败日志保留在.runtime/runtime/mysql-download.log。

## 定向开发验证（尚未正式验收）

下列命令均在Phone工作树backend运行，证据根目录为.runtime/acceptance/seckill-coupon/sk02/。候选为afa44da基线加本任务未提交秒杀模块、迁移、测试及SecurityConfiguration增量；尚未冻结或提交，不据此勾选正式步骤。

|范围|命令中的测试选择|首次指定失败|修复后实际结果|证据|
|---|---|---|---|---|
|活动字段/窗口领域|`-Dtest=SeckillActivityDomainTest test`|10项指定断言失败，0错误，退出1|10通过，0失败/错误/跳过，退出0|domain-red/green.log及XML|
|活动迁移|`-Dtest=SeckillActivityMigrationTest test`|活动表不存在断言失败，退出1|与领域组合11通过，退出0|migration-red/green.log|
|预告目录及测试事务|`-Dtest=SeckillActivityDomainTest,SeckillActivityMigrationTest,SeckillCatalogTest test`|目录期望200实际404，3项中1失败，0错误，退出1|14通过，0失败/错误/跳过，退出0|catalog-red/green.log及Surefire XML|

目录实现在H2定向检查中证明未来使用日期的券可预告、读接口不扣库存、非法夹具事务回滚、个人子路径不因公开详情配置而放开认证。H2不能替代真实MySQL迁移、时间、并发或HTTP进程验收。活动模型/目录代码未完成交易、资格、预留和支付闭合；Android、APK、Maestro、真实300秒和性能均未运行。

报价边界测试开发中：第一轮夹具缺少必填email导致12个环境/驱动错误，保留quote-fixture-error.log，不计预期产品失败。修复合成email后，现有报价按券使用日期拒绝活动窗口，初次业务失败保留quote-first-business-failure.log；随后将成功路径也显式包装为断言，保证缺失行为与测试驱动异常可区分。

报价定向结果：`-Dtest=SeckillQuoteTest test`最终红灯为12项指定断言失败、0错误，退出1，证据quote-red.log/XML；统一活动窗口和报价截止、持久活动版本快照后，`-Dtest=SeckillQuoteTest,SeckillActivityMigrationTest,PurchaseConfirmationTest test`为16通过、0失败/错误/跳过，退出0，证据quote-green.log/XML。覆盖三个报价入口在开始前1ms、开始等号、结束前1ms、结束等号的行为，含券次日才可使用及报价不占库存。仅报价子项通过；旧确认创建、累计额度、支付和超时尚未完成，不勾选SK03.1或其他交易步骤。

## 真实环境恢复（2026-10-28 23:53）

没有重启Docker、修改已有容器或新建WSL/AVD。复用已运行Ubuntu24.04，下载并按APT记录SHA256核对8个官方包，仅解压到`/home/caid0/.local/share/codex-seckill-mysql-20261028/root`；数据在同级data，未安装系统包或服务。先用仅套接字实例创建`dianping_intent`及随机凭据，再仅监听127.0.0.1:13381。版本MySQL8.0.46，UTC会话，128MiB缓冲池、120连接；Windows本机可达。秘密只存忽略目录`.runtime/mysql-wsl/private-env.json`，不写报告或命令行。

环境首次解压因PowerShell向WSL传递循环变量为空而失败，改为保存shell脚本后执行；首次依赖检查缺libnuma，补最小包后通过；protobuf索引更新版本404，改用同Ubuntu24.04已签名基础仓库版本并校验摘要。这些是环境失败，不计产品红灯。下载及脚本保留在`.runtime/mysql-wsl/`。

命令`python .runtime/mysql-wsl/run_smoke.py`通过私有环境运行`mvn -Dtest=SeckillMysqlSmokeTest test`，退出0，真实测试1通过、0失败/错误/跳过。Spring实际监听59567，测试结束已退出；MySQL仍为本任务独占。实际完成Flyway升级、Hibernate validate、真实HTTP注册/登录/本人读取、预告列表/详情、价格/库存/活动关联回读、非法夹具整体回滚，日志`sk02/mysql-smoke-first.log`。候选为Phone afa44da加当时未提交活动/目录/报价增量（包含迁移01/02）；后续交易迁移03及订单修改使相关迁移/交易证据需重新运行，不能外推为新候选全部通过。SK02.1环境阻塞已绕过，但正式阶段冻结、隔离构建与计划勾选尚未闭合。

订单阶段已建立`SeckillOrderTest`6项指定断言失败、0错误，退出1，证据`sk02/order-red.log/XML`。正在统一旧入口、活动版本、预留账、累计额度和独立支付期限；超时关闭仍未实现/验收。

## 交易开发与真实并发发现（2026-10-29）

上述状态保留历史。订单初步实现后，订单6项+报价12项+迁移1项+普通报价3项+普通订单1项组合23通过，退出0（order-green.log/XML）。超时结算首次3项中2个指定失败、0错误；实现逐订单事务后与订单/迁移组合10通过（expiry-red/green.log）。维护扫描指定断言首次失败，补充每秒最多100候选、逐单事务及本进程停写排空后，8个测试类组合40通过、0失败/错误/跳过，退出0（backend-combination.log）。这些均为H2定向开发证据，不代表真实竞争通过。

真实MySQL `SeckillMysqlConcurrencyTest`首次2项中1失败/1错误，退出1（mysql-concurrency-first.log/XML）：最后1份20用户全部成功，出现超卖；同键旧快照场景触发订单唯一键异常。根因为MySQL可重复读下，已经托管实体的find加锁不自动刷新属性，而随后无锁refresh又可读取旧一致性快照；普通查询也可能看不到另一事务刚提交的原订单。该轮为产品失败，不能用此前40项H2通过覆盖。

第一步修复所有受影响写路径为带写锁refresh，真实MySQL复验2项中最后库存通过（1成功/19明确SOLD_OUT），同键仍指定断言失败、0错误，退出1（mysql-current-read-fix.log/XML）。补充用户/原请求唯一回执，用原子插入或同键无内容更新取得当前行，再锁内读取原订单；回执与订单/预留/额度/库存同事务提交。第二步复验2项全部通过，0失败/错误/跳过，退出0（mysql-receipt-fix.log/XML），包括提前建立可重复读快照的外层事务并发。测试未降低隔离级别或重试挑选成功样本。完整性能矩阵、100轮支付竞争、恢复100笔、真实300秒、Agent及UI仍未运行。

本阶段新增迁移03/04/05（预留/额度/独立支付期限、关闭事实、请求回执），真实MySQL已实际升级和Hibernate validate。锁序实现说明位于Phone `docs/development/seckill-transaction-locks.md`。产品仍在未提交开发候选中，不勾选正式SK03步骤。回执修复后的H2组合首次命令误在仓库根运行导致缺pom，保留receipt-combination-command-error.log，改回backend目录重跑；不计产品失败。

第一次文档补丁因计划状态行包含同一行输入链接、匹配不完整而被拒绝，文件未写；已保留此工具失败并定点修正，不计产品测试失败。


## 权益与跨仓契约开发检查点（2026-10-29）

本段仍为开发自测，不是冻结验收。Phone候选继续为afa44da加本任务未提交改动；Agent候选74dd391加本任务规格进度及最小契约消费者同步，意图链未改。迁移06增加券使用开始日期快照，目前H2已跑，真实MySQL尚待升级复验。

- HTTP错误分派修复后，`SeckillHttpBoundaryTest,SeckillQuoteTest,SeckillOrderTest`组合26通过，退出0，证据Phone的`http-payment-green.log`。首次错误码400/409不一致及修复过程保留`http-red.log/http-amount-green.log/http-payment-red.log`，文件名含green不代表通过。
- 券权益四项指定断言失败后，待支付、关闭及未来使用日期的券不再暴露可用资格，令牌签发和旧核销入口都拦截；订单/关闭/迁移/券/退款组合26通过，退出0，`voucher-red.log/voucher-green.log`。退款不恢复配额和真实300秒尚未正式验收。
- 工具契约3项指定失败后，9项结构检查通过；控制器原因码首次测试泛型编译失败，随后修正字段名，指定NOT_STARTED缺失断言失败，保留`tool-error-red.log/tool-error-business-red.log/tool-error-corrected-red.log`。控制器循环替身重设抛错属于驱动问题，保留`tool-boundary-green.log`；修正后`tool-card-green.log`19通过，退出0。
- Agent侧4项工具字段/原因断言失败，卡片4项状态断言失败均已保留。同步Phone权威8份协议/工具文件到Agent受控副本，增补可选秒杀事实和状态，既有17工具、意图和围栏不变；更新的是产品契约摘要，不改冻结规格或approved-inputs。`agent-card-client-green.log`为94通过，退出0，含跨仓逐字节与真实消费端校验器。首次日志目录缺失、默认GBK读取pytest.ini失败，以及同步过程中摘要/旧状态断言不一致分别记录为驱动或未同步问题，不计产品红灯。
- 新增工具真实控制器/鉴权/业务组合3项中2通过，1项确认期限长于活动的指定断言失败（`tool-journey-red.log`），正在修复期限；本轮H2组合不替代真实MySQL/模型验收。

尚未完成：MySQL完整竞态/故障恢复、真实模型跨服务组合、Android13屏、Maestro、真实300秒、性能、正式冻结、精确源码隔离构建和精确提交。SK02—05不勾选。


2026-10-29后续定向复验：`tool-journey-green.log`40项通过，确认截止已收敛到秒杀报价/活动结束时间。`mysql-settlement-first.log`真实MySQL5项通过（退出0、零失败/错误/跳过），100轮结算竞态48笔PAID、52笔CLOSED_TIMEOUT，每笔预留/额度/库存对账一致；同用户两会话限购和外层提交前回滚也通过。此竞态采用临界数据库时间夹具，不替代真实300秒、进程故障或性能验收。迁移06已实际在MySQL执行。Android开始资源与时钟开发：13屏及缺图稿高保真上下文已读取，23个静态图标下载转换，原商品示例图不进入App；尚未构建新APK或操作设备。

## Android用户端开发检查点（2026-10-29后续）

继续在Phone `afa44da`加本任务未提交增量开发，未冻结、未提交产品。用户Docker截图显示Engine running和mysql-server3306运行；本轮没有修改Docker，继续使用本任务独立MySQL13381。ADB只读发现原真机、emulator-5580及其他任务新增的emulator-5582；没有创建、克隆、启动或删除模拟器，也未安装APK。

- 单调时钟/原因码首轮8项5个指定失败（android-clock-red.log），修复后与网络取消、身份失效组合22通过（android-clock-green.log，退出0）。
- 原请求恢复流程6项指定失败后，时钟/流程组合10通过（android-flow-red.log、android-flow-green.log）。覆盖超时不重发、保存失败不下单、归零后读取、账号隔离、迟到响应和支付截止。
- 追加游客开抢刷新与恢复文件损坏防绕过后，9项中2项指定失败、0错误（android-flow-recovery-red.log）；修复后与时钟、ApiClient、原购买状态组合21通过，0失败/错误/跳过，退出0（android-flow-recovery-green.log）。在途取消保留原键并只读找回的测试也通过。
- 门店入口、U01活动列表、U02—13详情/确认/结果状态、图片占位和静态资源已接入原生XML；无商家页面。第一次UI编译因Android与RecyclerView同名ListAdapter导入冲突失败（android-ui-compile-first.log），明确导入后上述21项运行完成Kotlin及资源编译。尚不能据此判定视觉通过。
- 持久化位于应用私有noBackupFilesDir，文件名为账号摘要，仅保存公开活动/订单及原请求编号；报价授权留内存。后端订单、金额和资格不能由导航数据填充。协议严格解析与XML实际展开冒烟正在执行，首次失败及后续结果分别保留。

本次读取核对approved-inputs中的7份完整摘要均未修改。仍缺：真实300秒/积压恢复与维护写者登记闭合、完整真实模型和业务链路、对应APK的Maestro与13屏对照、固定性能、正式冻结、精确源码隔离构建及提交。SK02—05继续不勾选。

## 设备冒烟与夹具隔离检查点（2026-10-29）

仍为开发自测，产品未冻结、未提交，SK02—05不勾选。Android严格协议/券状态/显式订单恢复组合36项通过（android-consumer-combination.log，退出0）；后端报价权威时钟、支付确认恢复截止及原订单组合42项通过（confirmation-recovery-green.log，退出0），首次指定失败保留confirmation-recovery-red.log。前者包括实际XML展开但不代表视觉验收。

开发JAR及APK构建成功，JAR摘要d097acf109d86973a23a79d36636211f8e6a4cc8dbaf9d6f09501cfbf7024f6f；APK摘要40893faa6b4a14050cb27fb3abc26f27d7692b6772de2f72ceeedbc35b25759d。APK仅安装到原有emulator-5580，没有新增/复制模拟器，未操作5582或真机。测试APK构建成功；私有合成账号通过真实认证和加密会话仓库登录，设备仪器1项通过（sk04/device-login-development.log）。Maestro实际游客跳过登录及启动成功，后续业务旅程尚未完成。

首次首页显示缺少离线缓存。根因已从实际HTTP和消费者定位：早期并发/UI夹具的publicId带sk前缀，而CatalogRowIdentity要求标准UUID，整份目录因此拒绝解析。不是Docker或登录连通性失败。修正UI夹具为独立标准UUID并添加持久身份断言；旧MySQL data目录正常关闭后原样保留，以新data-ui目录复用13381和dianping_intent执行UI专用迁移，避免历史失败夹具影响UI和后台扫描。新实例首次启动缺secure-file-priv路径失败，补本任务既有files目录后启动成功；保留私有环境错误日志，不计产品红灯。数据库历史及运行目录见Phone .runtime/mysql-wsl/active-datadir.json。

原开发Spring PID38600经命令行核对归属后停止；后续UI服务将启用真实超时扫描。真实300秒、13屏视觉、性能、完整模型链路和最终隔离构建仍待运行。现有应用APK是首份开发候选，没有已验证替代包，因此本次尚无应删除的已替代本任务APK。

## 真实购买冒烟与视觉修正（2026-10-29）

UI专用MySQL迁移及标准UUID夹具测试1项通过（mysql-ui-fixture-uuid.log）。新Spring PID70464/13382启动并开启超时扫描，旧data完整保留。真实新账号设备登录通过（device-login-ui-isolated.log）。首次图片卡加载：HTTP图片200/198847字节，但ImageView为GONE，Glide无法取得测量尺寸；保留u03-image-loading-first.png。改INVISIBLE保留尺寸后重新构建，首次构建缺ANDROID_HOME为环境失败（android-photo-layout-fix-build.log），补已安装SDK路径后成功（同名retry.log），没有安装新工具链。

APK 7789853ff00bd99edf2f7233ee898c50db3c47feaabb285cdefd4bdd440abbec已卸载旧包后安装到5580，设备登录通过；Maestro seckill-purchase-payment.yaml实际21步骤全部通过，覆盖首页→门店→活动列表→详情→报价弹层→明确建单→独立模拟支付→券详情，图片实际恢复，截图位于sk04/photo-fixed。该次只证明当时候选开发流程，不代表已冻结验收。

实际HTTP及MySQL回读订单ac15975f-ed46-4547-82de-1be896610421：PAID、1份、39.90元，paymentExpiresAt-createdAt=300000000微秒，预留COMMITTED、reserved_count=0、committed_count=1、库存100→99。数据库首次核查脚本误用stock/deal_package_id列名而失败，保存purchase-ledger-first.tsv；按实体真实列inventory/deal_id及total_amount修正后退出0，purchase-ledger-corrected.tsv是有效结果，不能将首次命令错误计产品失败。

随后发现已知旧订单跨活动恢复及已支付后再次进入被旧结果遮挡。追加2项指定断言后12测试中2失败/0错误（android-terminal-return-red.log/xml），修复后秒杀时钟/流程/布局/协议共22项通过（android-terminal-return-green.log）。未知请求仍跨活动优先核查；已知其他活动不替换用户目标，已核实终态从持久恢复提示移除，当前结果页保留。

Figma逐屏初步对照发现确认弹层缺原价/优惠明细及金额小数位不一致，已补展示分解、两位小数和白色固定底栏；应付金额仍取后端报价，未改变交易金额。新界面构建与复验进行中，因此前一APK截图不能证明后续改动通过。真实300秒释放、其余边界屏、完整性能与模型链路、冻结隔离构建仍待运行。

## 真实300秒首次失败（2026-10-29）

新APK b7c09a37ef131a52787c3618e789caefbb17bb7f37b76d672654af7c90cddd92构建/布局测试成功，卸载旧包后安装5580。Maestro seckill-expiry-reserve.yaml 13步骤实际通过，建单887a602d-c8b5-4d02-8c7d-8f1ace2c325e，权威创建19:00:03.680676Z、支付截止19:05:03.680676Z，严格300秒。另一账号资格回读库存0/不可抢。全过程未改DB时钟、订单日期或状态。

到期后真实后台没有关闭；持续观察到19:06:35Z仍PENDING_PAYMENT，Maestro关闭页断言失败。App正确显示00:00且禁用支付，没有虚构成功。原始全样本expiry-real-observation.json、u07-stuck-first.png及后台日志保留。此轮SK-C32失败，不能以手动领域调用或此前并发/H2通过覆盖。

根因：仅有的@EnableScheduling配置受agent.task-lifecycle.enabled开关控制，该开关默认关闭，因此秒杀@Scheduled根本未注册。新增真实自动装配测试SeckillSchedulingTest在Agent关闭/秒杀开启时等待3.5秒仍无expire调用，1指定失败/0错误（scheduling-red.log/xml）。正在以本应用拥有的独立调度线程修复，保留既有Agent功能开关；关闭/维护须排空真实领域写者。首轮绿色组合命令因PowerShell未引用逗号参数而解析失败，未执行测试；已修正命令引用，结果待核对。


调度修复开发复验：SeckillSchedulingTest+SeckillExpiryTest共5通过，0失败/错误/跳过（scheduling-green.log）。新增独立SeckillExpiryScheduler，不依赖Agent开关，固定1秒、单任务线程、每轮最多100单，查询异常不永久取消后续补偿；受信维护入口复用worker停写门禁及排空。第一轮JAR重新打包被正在运行的旧JAR文件锁阻塞，保留scheduling-jar-build.log；核对PID70464属于本任务后停止，复打包成功（同名retry.log），改为按摘要复制运行JAR避免覆盖运行文件。

新服务PID67396，JAR 43dd17e11f42d692b416b7c48d5db79f8cff61f69bbd1e4eca5a5b410109c991，13382/同一UI专用MySQL。首轮遗留订单在新进程启动后自动关闭，closedAt=19:15:23.179463Z；这只是补偿证据，首轮300秒仍失败。APK未变；新建另一订单重新实际等待300秒，样本单独保存expiry-scheduler-fixed-observation.json，当前仍在观察，不提前宣布通过。未知跨活动保护增加后Android流程13项通过（android-unknown-cross-activity-green.log）。7份冻结规格/设计完整摘要再次全部一致。


真实300秒修复复验：同一APK b7c09a37、独立调度JAR43dd17e1、MySQL data-ui与5580，Maestro预留15步骤和自动关闭页5步骤全部通过。新订单9c1bb00f-bfb1-4ef7-a688-730d67aa3f26创建19:17:07.667233Z，支付截止19:22:07.667233Z，关闭延迟0.127013秒，实际等待过程中仅原订单/另一用户资格GET，没有加速时间或改订单。expiry-scheduler-fixed-observation.json保留全部样本及前后库存0→1/可抢资格；u07-closed.png为真实关闭页。

切换第二合成账号经真实设备登录，Maestro再抢15步骤及独立支付5步骤成功，订单90ce102e-7eeb-4ab7-be0c-cf7e5cabeada为PAID。MySQL逐账校验退出0（expiry-two-buyers-ledger.tsv）：两订单用户不同，前单CLOSED_TIMEOUT/RELEASED/paid_total_amount为空/个人占用0，后单PAID/COMMITTED/个人已购1；库存最终0、预留0，所有订单截止均为创建+300000000微秒。首轮失败订单及晚补偿记录仍原样保留，未合并为本轮通过样本。

本项是本轮新运行开发组合证据，尚未冻结候选；仍缺全部13屏/异常交互、维护备份完整组合、100积压恢复、正式性能/真机/模型工具链路、最终隔离构建和精确提交，SK02—05不勾选。新增调度维护/恢复异常用例正在定向运行。


## 异常场景与确认弹层检查点（2026-10-29）

继续开发自测，未冻结，SK02—05仍不勾选。调度暂停/排空、恢复及查询异常后继续扫描组合5项通过（Phone sk02/scheduling-maintenance-resume-green.log）；不等于维护备份完整组合已闭合。

为验证响应丢失，独占Spring同一43dd17e1运行JAR移到13384（PID70808），13382使用仅本机故障代理；签名和UI MySQL不变，没有操作Docker。代理日志不保存认证头、凭据或请求正文。U02预告禁用、U11断网、U12归零校时→手动可抢均有实际Maestro与截图（sk04/boundaries）。预告测试夹具在未建单时把start改到19:33:58.389810Z/version2；这是开抢边界数据准备，未改任何支付期限，不算20轮性能测量。

U13实际丢弃一次已提交创建响应：只有一个POST /group-orders，后端200；20秒后只读原请求GET返回200，恢复原订单05e4fefe-20e1-47ad-9fec-f68f818f8c8d，没有第二个创建或支付。原订单随后自然关闭：创建19:34:56.359597Z，截止19:39:56.359597Z，关闭19:39:56.614375Z。unknown-response-recovery.json保留公开订单及代理事件，u13-unknown.png与unknown-recovered-closed.png已实看。最后关闭页Maestro4步骤通过；上一次未知结果组合工具输出被截断，不能仅据截图宣称整个驱动退出成功。

边界驱动先错误预期已购且库存为零显示限购，实际后端reasonCode=SOLD_OUT，记录该失败；后续真实U08已抢光禁用、无图品牌占位通过前置，截图保留。报价读取两次出现unexpected end of stream，UI撤销操作但有底层英文错误展示；暂未证实根因。直连13384/代理13382单次只读报价均返回完整731字节，代理新增字节/写出结果诊断后再次明确点击显示确认弹层。没有把重试成功当环境长期可靠或覆盖首次失败。

确认弹层实际布局发现底部空隙露出背景抢购按钮，根因是仅修改layoutParams.height而未触发重新测量。正在改updateLayoutParams并补顶部圆角，固定确认按钮显示后端报价金额；缩略占位隐藏会被小容器截断的两行主图说明。旧截图sheet-missing-image-repro/quote-diagnostic-second/u04-scrolled-before-fix保留，修复包尚待设备复验。首次修复构建用错Gradle属性名，虽然编译成功但BuildConfig指向8080，未安装；已按debugApiBaseUrl重构建，不能将首包算本任务环境验证通过。

APK例行扫描：sk04/apk-cleanup-development.json记录22个包，2个本任务当前包、20个归属其他任务不动，首次0删除/0字节；TEMP部分目录拒绝访问已记录。为验证本轮替代包，暂保留previous-verified-app.apk（b7c09a37…）直到新包验证通过，届时删除。未增加模拟器，仍只使用原5580。


弹层修复新包1597e99d59e5b3b50e7b4dc06ddf2a69163a8e218ad2bfa8cca1784d6ae6ae86，后端端口正确13382。23项秒杀时钟/流程/布局/协议测试通过，设备标准登录1通过。安装驱动第一次误将com.fandazi.app.test子串算为旧主包，主包已卸载而新包尚未安装；改精确包名核对后安装成功，详情sheet-fixed-install.json。Maestro本轮14步弹层/滚动、16步创建支付→重新进入限购、5步结束状态全通过；u04-fixed实看已贴底、圆角和固定金额，长内容仍需滚动，非全部视觉验收声明。

无图活动第二账号唯一订单26ccf99a-75d3-4705-a4cc-5a15c9665c02实际PAID，创建19:54:12.652195Z/支付截止19:59:12.652195Z；missing-image-purchase-public.json保留HTTP事实。之后只把该隔离活动结束时间改为19:55:50.207755/version2，以真实到点验证U10禁用；不改订单、券或支付截止，ended-boundary-fixture.json记录前后。后台仍使用43dd17e1，不影响此前真实300秒领域逻辑。

新包适用验证后，核对路径与摘要，删除本任务暂存previous-verified-app.apk 1份/239828016字节；D盘可用90155249664→90395078656字节，C盘15038963712不变，apk-cleanup-sheet-fixed.json记录。其他任务TEMP包仍未动。为100笔积压定向验证，先确认本任务待支付秒杀数为0，再停止自有UI服务PID70808与设备应用；本轮测试进程独占扫描，代理仍在但后端暂不可用。正在运行SeckillMysqlBacklogTest，未预告通过。


100笔真实MySQL积压首轮失败：SeckillMysqlBacklogTest 1指定失败/0错误，恢复5秒内仍14笔未关闭，退出1，mysql-backlog-first.log及first-assertion.txt保留。随后排空结束时全部100笔关闭，MySQL闭合时刻范围19:59:13.231114→19:59:17.569442，连续扫描跨度4.338328秒（first-timing.json）；最终关完不能覆盖5秒门槛失败。暂停期间3.1秒账本不变已通过前置，但完整维护备份仍未验收。

诊断发现恢复沿用旧1秒节拍，启动也先空等1秒，消耗积压预算。新增SeckillSchedulerRecoveryTest实际线程入口2项指定失败/0错误（scheduler-immediate-red.log）。正在改为启动/恢复即时安排首轮，后续维持1秒，仍唯一线程、每订单事务和既有排空门禁；未改5秒阈值，也未扩大扫描并发。修复定向组合及同样100笔新活动复验待核对，尚不声明性能通过。


积压修复复验：scheduler-immediate-green.log共7项通过；mysql-backlog-immediate-retest.log真实MySQL1项通过，100笔新活动恢复→全部持久关闭2243.840毫秒，逐单CLOSED_TIMEOUT/RELEASED/个人预留0/已购0/未实付且300秒差值成立，库存恢复100；再次暂停恢复没有重复释放。首次5秒剩14笔仍保留，不将环境波动或两次时差全部归因于一个改动。当前只是开发组合，尚非完整固定性能矩阵或进程崩溃/备份验收。

新JAR打包成功ff9125b17bc34d3b97bfcd4756e5fd4a680cea2e3dee0cd52d80a8adc549b65e，恢复自有Spring PID64688/13384、同一MySQL13381及13382代理，鉴权冒烟200。Android仍1597e99d，后台启动/恢复即时扫描实现变化后，正式证据选择须明确影响范围，不自动沿用旧调度结论。原有真机仍见另一个性能体系任务处于active；本轮不改其应用或设备。


传输代理诊断继续：1597e99d新包U03实图仍失败，Android Glide明确报FixedLengthSource unexpected end of stream，代理记录198847字节已写出。将故障驱动正常响应从强制Connection:close改为HTTP/1.1保持连接，点击原图重试5步通过，随后连续三次报价/关闭12步全通过；u03-image-keepalive/u04-photo-keepalive实看有正确实图。原失败u03-current等保留；该改动仅私有测试驱动，不改变产品网络重试或交易语义，也不据一次成功推断环境长期可靠。当前代理PID72552，故障开关清空。

为贴合U05使用日期分区，增加独立待支付三行事实区，不用支付倒计时替代券使用日期；固定金额/摘要结构保持后端事实。新APK f5496e4b7115c37e9ed04d278e082f133913176f665f74ec966e5fabfe1c70db构建及23定向单元通过，主包卸载/精确包名核对后安装5580，登录1通过；Maestro16步真实购买/日期/支付和8步预告通过，截图u05-date-fixed/u06-date-fixed/u02-clock-baseline。上一1597e99d备用APK验证后已删除，清理记录apk-cleanup-payment-facts.json。

真实手机时钟边界在5580执行：预告活动独立设为20:32:47.703776Z/version3、无待支付订单；clock-upcoming-fixture.json记录数据准备，未改任何订单截止。将系统时间实际±24小时、时区分别Pacific/Honolulu/Asia/Tokyo，剩余秒数773→769→766，仅随实际约7秒递减，按钮一直禁用、业务开抢文案不变。恢复auto_time=1、auto_time_zone=1、GMT，clock-device-boundaries.json保留观察。首次uiautomator dump驱动无有效输出/退出失败，未进入时间偏移步骤；其finally先恢复设置，删除不存在文件导致末尾报错，改用Maestro层级读取后完成本轮，不计首次为产品红灯。

发布/备份手册追加seckill-expiry写者登记、暂停/排空及账本核查要求，明确进程内API不等于生产适配器已接入。完整备份/崩溃恢复、正式模型/性能/真机、最终冻结隔离构建仍缺，SK02—05不勾选。

## 轮询、生命周期与账号隔离（2026-10-29）

当前APK f5496e4b、JAR ff9125b1、5580及隔离MySQL不变。本轮60秒无交互观测12次资格GET、全部200且无写入，满足单页面请求数上限；poll-minute-result.json保留12条时间和响应记录，范围限定模拟器开发检查，不代替正式真机性能。旋转、退后台再进入、大字体1.3及滚动的Maestro组合分别7步/6步通过；lifecycle-readonly-result.json核对18次只读、0写入。已恢复font_scale=1.0、accelerometer_rotation=1、user_rotation=0。大字体截图的使用说明还需完整滚动复查，驱动找到部分可见元素不等于完整文字可读，不先标C33通过。

真实HTTP对象隔离检查http-account-isolation.json通过：本人原请求200/FOUND且有订单，其他账号相同键200/RESULT_UNKNOWN且无订单，未登录401；另一账号读取他人订单400且无订单事实。只是HTTP身份边界，不冒充切账号期间旧异步响应的完整UI验收。

后端固定矩阵准备保持规格1/20/50各3批、每批100独立用户与50库存/限购1、20次只读预热；私有驱动run_http_matrix.py冻结后端源文件摘要和运行JAR身份，逐用户核查订单/预留/额度/回执/300秒截止。首次注册冒烟因驱动继承主机外网代理返回空502停止，0次抢购请求；直连同一路径200，已记录http-matrix-first/failure.json，不算产品性能样本。驱动禁用环境代理后在新目录http-matrix-direct重新整批执行，不覆盖首次证据；未运行批次不预告通过。当前固定后端候选测量不等于全任务最终冻结，主机有其他活动任务，不声称主机独占。

固定后端矩阵实测完成：run_http_matrix.py http-matrix-direct退出0，9批/900不同用户/900原请求全部保留，每批50成功+50明确SOLD_OUT，技术5xx/超时0；各批最大P95=751.3694ms、最大P99=778.2033ms，均满足2000/5000ms门槛。每批逐用户订单/预留/配额/回执/严格300秒截止核查通过，最后final-audit.json跨9批再次逐对象核对库存守恒、无重复/额度超限，退出0；运行前后后端输入摘要未变。各批P95依次79.8087、104.3349、84.3752、502.86、305.2976、449.2569、751.3694、564.8067、656.0142ms；所有样本包含业务拒绝，未删最大1347.4382ms样本。范围限定当前Windows/WSL MySQL8与固定ff9125b1服务；尚不表示真机20轮开抢/帧耗时或C34整体通过。

## 后台进程中断与恢复（2026-10-29）

私有驱动run_process_recovery.py process-recovery-first退出0，使用同一ff9125b1 JAR。100个新合成用户通过真实注册/报价/创建建立100单；等前一矩阵450笔待支付自然闭合后才中断服务，未改其截止。仅对本轮独立套餐建立事务内20秒阻塞触发器，数据库命名锁证明后台已进入归还事务后，核PID/完整运行JAR路径再强制结束自有Java。并未停止Docker、MySQL或其他任务。

被中断事务返回后，逐订单/预留/额度/库存与中断前完整相等；触发器已移除。首次重启健康接口在16878.5083ms恢复，之后1526.1648ms内100笔全部关闭；持久关闭时刻20:43:19.703261Z—20:43:22.557290Z。启动耗时与5秒健康恢复预算分开，未把17秒启动描述为1.53秒。库存100、全部RELEASED/个人预留0/已购0/未实付，订单创建与截止仍差300秒。再结束并重启相同产物，健康恢复15683.3907ms，跨后续扫描周期完整终态账本不变，没有重复释放。完整样本及两次启动日志在process-recovery-first，当前服务PID74776/13384，故障代理13382保持。

这是C21实际进程/事务恢复的开发证据；本轮为准备到期积压而移动了该100单的创建/截止，不能代替先前完整300秒UI等待。尚未完成C25维护备份、真实模型组合、真机性能和最终冻结隔离闭合，计划不勾选全部任务。

## 维护备份与真实 Agent 组合（2026-10-29）

新增中文说明的 SeckillMysqlBackupTest，以真实 MySQL13381、实际调度器 pauseAndDrain 和 mysqldump 验证维护窗口。mysql-backup-first.log：1项通过、0失败/错误/跳过，Maven退出0。maintenance-backup-first/backup-result.json记录全部51表规范化摘要，暂停跨3.1秒与完整备份期间数据不变；写者seckill-expiry的accepting=false、activeScans=0、backgroundWriters=0。实际备份1623675字节，SHA256为0d01559a31b3671deba787974875bef4a542ac40e22ad24f1c3f118d157363bf；恢复后原订单CLOSED_TIMEOUT、库存1、额度0。备份包含合成账户认证资料，仅存私有.runtime，不提交。范围是秒杀写者暂停与Spring完整库备份，不宣称已有生产可信适配器或AG07双库/Chroma发布恢复全部完成。

真实Agent组合新增同一官方MySQL二进制的独立data-agent/13385，schema仍为dianping_intent，凭据仅私有环境；未安装系统服务、操作Docker或创建AVD。主机Python的protobuf5.29.6与既有依赖生成代码6.33.5不兼容、typesafe_sdk缺失，两次前置失败保留。只在任务私有python-deps安装protobuf6.33.5/typesafe-sdk0.7.5，不改全局环境。直接调用engine驱动未登记Spring run，按预期被FORBIDDEN拒绝；驱动将空tuple与空list比较误判，实际没有订单，不计产品失败或通过。改为完整生产HTTP入口后另建证据目录，原失败不覆盖。

run_gateway_chain.py gateway-chain-first退出0，真实service.app:create_app（13386）、Spring13384、双MySQL和真实模型完成3组组合：正常购买在首次确认前无订单，确认下单只建一笔待支付单，再次确认模拟支付才变PAID；未开抢NOT_STARTED拒绝且无订单；报价后版本变化ACTIVITY_CHANGED拒绝且无订单。唯一支付订单d0ed5faa-63a5-4412-8530-48202bdb305e，金额39.90、严格300秒、COMMITTED/个人预留0/已购1，工具执行各一次。模型审计三次均group_buy_order/router_fallback/0.98，单次路由耗时5733/3949/4033ms；这些是组合诊断值，不是性能矩阵或意图准确率。使用协议2.0/工具1.1，不冒充2.2/2.3真实运行验收。详细在线记录同步实验台账。

2026-10-29 06:16复查：之前登记的Windows Spring、代理、Agent已停止，旧PID不再存在；运行记录不能代替当前可用性。Windows端口清单未列出WSL数据库，随后直接连接与WSL ss证明13381/13385原MySQL一直存在，业务库759单；不将Windows清单误当数据库停机证据。start-ui.sh首次因Windows文本管道CRLF被shell拒绝，二次使用字节管道后按端口保护拒绝重复启动，未启动第二个MySQL或改变数据。Spring同一ff9125b1恢复PID78660/13384、真实登录200，代理PID38648/13382恢复。原数据、证据及APK保留，不操作其他任务。5580复用原Medium_Phone_API_36.1启动，无新建或克隆；真机接用问题尚无明确回答。最终13屏、真机性能、冻结和精确隔离构建仍未闭合。

## Android恢复边界与慢网复验（2026-10-29）

复用原5580后，用户手动批准USB调试；没有新建或克隆AVD。原设备包f591241599c608e06fec8be05fa405d63d5a5fcc4b5d12774750281e6fe72db3已只读备份至Phone sk04/original-device-app.apk，用于设备交还，不能当本任务旧包清理。新包采用install -r保留应用数据，未操作真实手机。

Android恢复审查发现4个边界：旧异步清理污染新账号/活动、旧拒绝结果污染新状态、打开历史订单删除另一条待支付恢复记录、旧订单回写覆盖更新的未知请求。已通过generation复核、按原requestId条件清理/回写及跨实例AtomicFile锁修复。三轮有效红灯分别2/1/1项指定断言失败，日志android-late-cleanup-red、android-recovery-owner-red、android-recovery-save-red保留；最终android-recovery-save-green退出0，41项通过、0失败/错误/跳过（流程17、恢复文件2、时钟4、载荷5、布局1、券8、网络4）。修复包a89570c7cbe6739ad7ceed45bdd507b66584461eec761644ca979bdbed3a589e及测试包ddbe1e21742ef606b087a5facd84e9e3b79371eb325b2b317625ae0f64ec5a12构建、安装与真实登录通过，完整Android输入摘要在android-recovery-candidate.json；尚非最终冻结。

该包真实Maestro重新完成报价/确认/支付/券详情：订单2bd4a71b-20b2-43e1-b6ea-df23e5f13fe8金额39.90、严格300秒、PAID/COMMITTED、1张券；成功页改为确认稿标题及服务端订单金额/发券数量，摘要原价仅在活动事实中显示。另一次真实创建故意丢响应，服务端提交后杀应用进程，再启动通过原请求键恢复唯一订单92e5d962-85a9-4aae-8915-472b3c91fb6d，没有第二次创建或自动付款。账号D看不到C待支付事实，切回C恢复原订单；实际截止2026-10-28T22:52:23.392098Z，后台在截止后0.658174秒CLOSED_TIMEOUT/RELEASED，个人预留0、已购1、库存97，未实付。恢复、切账号、支付大字体和关闭后返回的分段Maestro通过，证据在Phone sk04/recovery-ui与unknown-*记录；本次不是最后库存场景，不替代此前C32他人再抢证据。

驱动失败单列：目录目标在折叠范围外、弹层断言使用错误控件ID、更新预告数据时发现历史订单而保护性退出、新夹具脚本缺sys.argv参数，都保留原记录，未视为产品断言失败。大字体详情首次截图仍截断须知，不能仅以assertVisible认定完整可读。

真实5秒资格读取延迟发现产品问题：250ms计时器直接await网络读取，慢网中暂停tick，Maestro没有观察到“正在同步开抢状态”。无自动订单、无提前放行，但不满足U12；slow-boundary-first-failure.json保存a895源码摘要、5秒日志和0订单事实。已将读取改为可见生命周期内的子协程，busy防并行，计时器独立推进；同时修复禁用文字对比度、标签正文间距及购买按钮后端价格。正在构建新包并复验，未先声明修复通过。

a895通过适用开发验证后，已清理被替代的f549备用APK一份239828664字节，D盘可用87288803328→87528632320，apk-cleanup-recovery-fix.json记录；原设备包作为交还用途保留。后续新包仍须验证后再清理当前备份。最终13屏、真机20轮/帧、精确冻结隔离构建和提交尚未闭合，SK02—05继续不勾选。

## C05真机性能与最终冻结（2026-10-29）

真机初次20轮边界有5轮超过1秒，最大1178ms；代理实测后端仅9—78ms。根因是Android时钟把请求前本地会话续期等待当成对称网络往返时间，导致约600ms虚假提前。新增指定红灯后改为响应接收时刻锚定服务器时间；最终20轮不重试全部通过，最大560ms。图片帧测量同时发现Activity销毁后Glide清理崩溃，生命周期测试先红后绿，最终120次操作、118完整帧P95 8.51464ms、冻结帧0。

Phone精确隔离快照与提交树2409个跟踪文件缺失0、差异0；Android471项全过、lint 0错误/775警告、debug与androidTest APK构建通过，最终应用SHA256为187A2B5954D12EA5865F2A213CA129082FEA4FF371BEA73C7145B5E8FBEA1BF9。Agent契约94项新运行通过；后端运行代码未变，按C04差异限定复用516通过/15条件跳过、900请求、100积压、300秒、崩溃和备份证据。

Phone/Spring精确提交为d95e8cdba995dc3bc982e148818e7704caa2b895，Agent契约与验收主体提交为12dbb6b990fd74cfacc51dfa4889ee85ab07e33f。真机已恢复原APK和6个数据文件，测试包及本任务reverse已清除，并立即通知评测体系会话可接管。例行APK清理盘点出6个被替代文件共1193396193字节，但本机执行策略拒绝删除；因此功能、质量、运行、构建和性能验收通过，SK05.4仍不勾选，合master不申请。完整结果见candidate-c05-acceptance.md。

验收结束后核对命令行并仅停止本任务故障代理PID85284和Spring PID57956；13381、13382、13384均不再监听。没有停止其他任务进程或操作Docker。

用户随后明确要求由 Agent 手动清理。通过文件资源管理器将盘点确认的6个被替代APK共1193396193字节移入回收站，并将`C:/Users/caid0/AppData/Local/Temp/seckill-restore-verify-20261029`恢复校验目录一并移入回收站；未清空可能包含无关文件的回收站。命令复查6个APK原路径存在数0、临时目录不存在；最终C05应用包238797451字节/SHA256 187A2B5954D12EA5865F2A213CA129082FEA4FF371BEA73C7145B5E8FBEA1BF9，测试包574747字节/SHA256 3D5CC3FE39E8A200AD16FE93611B17049CDFCB17849036E3118BE6300E07EFD5，均保持不变。审计时D盘可用75666980864字节；由于采用可恢复删除且其他会话并发使用磁盘，不据此推断释放量。SK05.4据此闭合，仅SK05.5等待本次合并决定。
