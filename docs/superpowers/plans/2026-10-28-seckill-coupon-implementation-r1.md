# 秒杀购物券实施与验收分解 r1

日期：2026-10-28。当前阶段：规格及Figma待用户确认，产品开发未开始。

> 执行方式：同一主Agent顺序执行；遵循用户当前单Agent规范，不派开发、探索或验收子Agent。用户确认规格和Figma后，使用executing-plans逐项执行；确认前只允许文档、设计和只读核查。

**目标：** 商家发布秒杀团购券，用户看到可信倒计时，到点手动确认抢购；下单占用库存5分钟，超时可靠释放。

**架构：** 独立秒杀活动绑定专属套餐，复用现有报价、确认、订单与模拟支付。服务端统一时间、权限、库存预留和额度；Android只投影可信状态。

**技术栈：** 现有Spring Boot/JPA/MySQL、Android Kotlin/XML、既有Python Agent和Maestro。首版不引入新缓存或消息队列基础设施。

**规格：** [秒杀技术规格r1](../specs/2026-10-28-seckill-coupon-design-r1.md)与[视觉修订r2及最新Figma清单](../../ui-design/seckill-coupon-r2.md)共同审阅。r1视觉稿保留为历史。流程采用[项目级验收](../../verification/acceptance-workflow.md)。

## 全局约束

- 全部新分支从开工时重新核对的对应master创建；保留原工作区及未提交内容，不复用其他任务设备/服务。
- 用户确认后冻结规格完整SHA256、Figma节点与导出摘要；任何修改先退出冻结，保留原失败和修订原因。
- 代码、测试和配置解释使用中文；业务数据来自后端；无真实凭据、个人数据或APK进入提交。
- UI按确认Figma到XML，不做UI TDD。领域和状态逻辑用指定断言的失败→实现→回归验证，环境错误不算红测。
- 每步先写单独验收报告再回写勾选；未运行/受阻/证据不足不得写通过。文档阶段不冒充产品验收。
- 所有必需场景SK-C01—SK-C35逐项映射，性能门槛按规格8.1；不得以单元测试代替真实MySQL、工具、UI或性能证据。

## 文件责任与接口分工

以下是拟新增/修改范围，进入开发时沿实际引用核对并记录精确清单；迁移编号依据当时master最大号顺延，不覆盖已存在迁移。

|范围|拟新增文件或目录|必要既有消费者|
|---|---|---|
|商家授权与发布|Phone `backend/src/main/java/com/fandazi/feature/merchant/`下Grant实体、仓储、Service、Controller；`feature/seckill/SeckillActivity*`|既有认证主体、SecurityConfiguration、StoreEntity、DealPackageEntity|
|活动时间/资格|`feature/seckill/SeckillTimeSource.java`、`SeckillEligibilityService.java`、DTO/错误码|DealPackageService/Response、PurchaseQuoteService、工具业务上下文|
|预留/支付截止|`feature/seckill/SeckillReservation*`、`SeckillQuota*`、`SeckillSettlementService.java`、`SeckillExpiryWorker.java`|GroupBuyOrderEntity/Service/Repository、VoucherService/TokenService、RefundService、确认凭证及全部订单写入口|
|迁移和契约|`backend/src/main/resources/db/migration/`新增版本、`contracts/`新增秒杀Schema及兼容字段|金额转换、历史订单、维护/排空/备份写者登记|
|Android商家|`android-app/app/src/main/java/com/fandazi/app/feature/merchantadmin/`、对应`res/layout/fragment_seckill_*`|Profile入口、认证会话、导航图、真实API仓库|
|Android用户|`feature/seckill/`的模型/仓库/ViewModel/时间投影；对应布局及字符串|DealDetail/Store列表、GroupBuyingRepository、DealCheckoutBottomSheet、订单及券详情、缓存策略|
|测试与驱动|后端`feature/seckill/*Test.java`；Android`feature/seckill/*Test.kt`及设备测试；Phone `maestro/seckill/`|已有团购/确认/权限/支付回归、Agent真实工具驱动|
|共享记录|本计划、独立验收报告、设计清单、项目TODO、适用性能实验台账|不改其他任务完成事实或冻结规格|

商家服务消费认证用户与服务端门店授权，输出活动ID/版本/请求结果；领域服务消费活动、用户、报价、确认及幂等键，输出权威订单事实；Android仅消费DTO，不自己判定付款或释放成功。所有公共方法输入、输出、副作用和错误在实现时写中文文档。

## SK01 规格和设计确认（AV00）

- [x] **SK01.1** 基线和现状核查：核对双master、原工作区、实际目录/购买/券/权限调用；通过条件为明确可复用能力和缺口，证据为规划报告中的版本及源文件清单。
- [x] **SK01.2** 规格自审：核对R01—R15、SK-C01—35、时间/金额/库存/幂等/权限边界一致；通过条件无未决业务占位和自相矛盾，证据为问题修订记录和完整摘要。
- [x] **SK01.3** Figma构建与核查：19个393×852状态画板、组件化、字体及截图核对；通过条件无覆盖截图冒充图层、明显遮挡或溢出，证据为节点清单、结构JSON、截图。
- [ ] **SK01.4** 用户确认：用户明确确认规格r1、视觉修订r2及其Figma稿后登记确认消息与两个文档完整摘要；在此之前保持产品开发未开始。

本轮报告先登记实际文档/设计结果，再回写SK01.1—3。SK01.4必须等用户回复，不能由总体方案授权替代。

2026-10-28：SK01.1—3依据[本轮规划检查报告](../../verification/seckill-coupon/planning-review-r1.md)及图层/图片证据完成；SK01.4与所有产品步骤保持未勾选。

2026-10-28视觉整改：用户否定r1纯文本视觉后重做19屏，依据[r2检查报告](../../verification/seckill-coupon/planning-review-r2.md)补充SK01.2—3证据。原结构检查不是视觉认可；后续按r2验收，不复用r1截图。r2补充SK-V01—05分别映射SK02.2—4、SK03.5、SK04.1—4、SK05.3，涉及可选配图的授权候选读取、来源核验、失效回退及最新APK对照。原35场景、22步骤和性能门槛保持；SK01.4仍未完成。

## SK02 授权、活动和发布（AV01—AV04）

- [ ] **SK02.1** 独立环境与最小真实冒烟：重新核对master建Phone任务分支、登记已有改动；冻结端口/数据库/设备归属，验证真实登录、目录和MySQL。通过条件：所有必要依赖可用，合成数据隔离；证据：环境清单、命令/退出码、探针结果。
- [ ] **SK02.2** 权限与发布领域：先测普通用户/跨店/撤权、字段边界、原子发布和幂等断言，再实现授权/活动/专属套餐及迁移。通过条件：SK-C01—05定向及真实回读通过；失败发布无半成品。
- [ ] **SK02.3** 修改、终止及并发版本：建立到点编辑失败和重复终止测试，接入请求指纹与结果查询。通过条件：SK-C06—07通过，旧版本不覆盖；证据：HTTP及数据库前后差异。
- [ ] **SK02.4** 商家组合验收：发布→查询→修改→开抢后拒绝修改→终止；本人/他人分开回读。通过条件：R01—02闭合，未提交产品树隔离编译通过；证据：SK02单独报告。

拟执行：Phone/backend工作目录下`mvn -Dtest=SeckillMerchantServiceTest,SeckillMerchantControllerTest,SeckillActivityMigrationTest test`。这些测试文件为本任务计划新增，命令本轮未运行。真实数据库组使用任务隔离配置，不将H2结果当MySQL验收。

## SK03 抢购、支付与释放（AV02—AV05）

- [ ] **SK03.1** 时间/目录/报价：实现统一时钟、状态DTO及普通团购兼容；通过条件SK-C08—10、15通过，预告可见但不能提前占库存；证据含真实边界请求与报价快照。
- [ ] **SK03.2** 原子预留、配额及幂等：先建立最后库存/跨会话超限/重复写负例，再接入事务内预留和请求回执。通过条件SK-C11—14通过，每个订单/用户/活动对账；证据为完整请求集和账本行。
- [ ] **SK03.3** 支付期限和券边界：拆分paymentExpiresAt和券截止，所有支付入口统一检查；通过条件SK-C16—17、20、22通过，未付券不能使用，终止不吞掉已建订单支付期限。
- [ ] **SK03.4** 超时释放与恢复：实现有界扫描、幂等关闭、后台写者登记；通过条件SK-C18—21、25通过，100轮支付/关闭竞态及恢复积压测量完整保留。
- [ ] **SK03.5** 全入口契约与组合：页面/旧API/Agent真实报价→确认→建单→支付→券回读；通过条件SK-C23—24通过，不改意图分类；证据包含实际工具和原请求唯一执行核查。

拟执行：`mvn -Dtest=SeckillEligibilityTest,SeckillReservationTest,SeckillPaymentExpiryTest,SeckillConcurrencyMySqlTest test`。锁序检查覆盖确认服务的既有锁，不只检查新类。失败版本、指定断言与复验分代保存。

## SK04 Android发布与倒计时（AV02—AV04）

- [ ] **SK04.1** 商家界面：按M01—M06实现发布步骤、校验、退出保护、只读核查及入口权限；通过条件SK-C01—07、33对应UI通过，所有业务内容为后端数据。
- [ ] **SK04.2** 列表、详情与时间投影：按U01—03、U08—12接入生命周期、单调时钟、合并轮询和当前对象隔离；通过条件SK-C26—29通过，离线归零不放行。
- [ ] **SK04.3** 下单、支付和未知结果：按U04—07、U13接入确认弹层、支付期限、重复点击保护和原结果查询；通过条件SK-C30及账号/导航恢复通过，不自动重写交易。
- [ ] **SK04.4** 新APK真实UI：构建当前候选，按设备归属安装最新包，执行商家→用户购买完整旅程及真实300秒超时旅程；通过条件SK-C31—33通过，截图逐屏对照已确认Figma；证据为APK身份、Maestro输出、页面截图、数据库回读。

拟执行：Phone/android-app下`./gradlew.bat :app:testDebugUnitTest :app:lintDebug :app:assembleDebug :app:assembleDebugAndroidTest`；Maestro采用`maestro test maestro/seckill/merchant-publish.yaml`、`purchase-payment.yaml`、`expiry-release.yaml`、`time-network-boundaries.yaml`。设备与端口在SK02.1登记后传入，不使用其他任务默认模拟器。构建失败/驱动失败单列，不能当产品断言通过。

## SK05 最终闭合（AV03—AV08）

- [ ] **SK05.1** 冻结精确候选和证据选择：记录双仓树、规格完整摘要、Figma稿、配置/数据/工具链；通过条件每个必需场景明确新运行或有依据复用，修复退出冻结；证据为manifest/selection。
- [ ] **SK05.2** 固定条件质量/性能：按规格8.1完成并发三档各三批、倒计时20轮、UI帧样本、释放恢复；通过条件SK-C34全部达到原门槛，全部分母/失败保留；证据为原始请求、统计和逐账回读。
- [ ] **SK05.3** 全量及精确源码隔离构建：Phone后端适用全量、Android适用全量/全套Maestro回归，必要Agent消费者回归；在不改开发目录的精确快照构建JAR/APK并核对运行身份。通过条件SK-C35及所有必需场景通过；证据为命令、退出码、产物摘要和隔离输入清单。
- [ ] **SK05.4** 报告、精确提交与清理：五维结论、首次失败/复验、剩余项，精确提交并回写TODO；清理被新验证包替代的本任务APK，记录数量、字节和磁盘空间。通过条件提交树与冻结一致，无敏感/无关内容。
- [ ] **SK05.5** 本次合并决策：向用户报告并询问是否合入master，仅本次明确同意后合入并核树。未获授权维持已验收待合并，不推送或部署。

## 场景覆盖与证据目录

|步骤组|场景|
|---|---|
|SK02|SK-C01—07|
|SK03|SK-C08—25|
|SK04|SK-C26—33，同时重验受影响的商家/订单组合|
|SK05|SK-C34—35及最终全部35场景闭合核查|

运行证据保存各工作树`.runtime/acceptance/seckill-coupon/`，敏感配置仅引用变量名称。报告位于`docs/verification/seckill-coupon/`，需记录原证据版本/输入摘要、环境、命令、退出码、结果和复用理由。本轮只有规划与设计证据，无业务、APK或性能通过结论。
