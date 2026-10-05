# Task15.7 业务长列表按步骤验收

2026-10-05，同一主Agent开发、自测、代码质量自查、冻结和验收。手机前置`8f4b65487c7576e6bd589e789768e1f6d4c71c9b`、本仓前置`e2452ca377c02f4078010cdc10eeb4d9ab6f8e55`；35项精确拟提交增量，树`283cd24058755fd50e62a0d0b0b475d2c242abf0`。最终APK SHA256=`9ce05d0fb1fa3391350d90b795a7ef355622364d4867191d7a5c6440b8c55535`。计划SHA=`0a9440ad4be54d8f187a74c192f90a1a50e14038eb15ac22183350a13269b685`，规格SHA=`16ecfa455e29b348b1b18a923988acd3b9c6b7d4f3ae11a02eae2299e37b3284`。冻结期间未改预期/标准，报告先登记，精确提交后才回写勾选。

| 步骤 | 结果 | 实际动作/结果及证据 |
|---|---|---|
| 15.7-S01 | 通过 | 六类活动引用/身份见下表；CatalogRowIdentityTest五项覆盖缺ID、重复投影、同名同价不同UUID、倒序保留、错误门店和非法评价时间。菜品/评价仅新增持久publicId，V18先回填历史UUID再收紧约束，名称/价格/库存/顺序与旧迁移不改。真实MySQL重复读取身份一致且无内部数字id。 |
| 15.7-S02 | 通过 | BusinessListStateTest七项覆盖非合作取消的旧成功/旧错误/旧页签、外部可变集合、薄查询/锚点、退出/新token和交易前读取迟到。ListAdapter/DiffUtil比较后端完整公开键及事实；真实Window六类逐项改变首条内容只收到1行change，0插入/0删除/0整表刷新，后端ASC/DESC及分类查询实际核对。 |
| 15.7-S03 | 通过 | 首页/搜索/订单各单个高度受约束RV；门店摘要、页签、评分和套餐/菜单/评价处于同一纵向RV，无ScrollView包wrap_content RV。六类×30/100/500实际附着/首屏/滚动总创建见新设备指标表，不整体创建500行。评分五条固定结构只创建一次。 |
| 15.7-S04 | 通过 | r2 APK真实Spring原UI01–06浏览链路、三规模正式Fragment链路及公开失败/重试通过。原XML骨架、颜色/图标/金额语义保留，点击完整公开UUID；详情返回查询/锚点恢复。真实am kill后门店菜单第20行及搜索关键词advanced-match/门店第20行恢复，旧进程已消失且新PID不同。 |
| 15.7-S05 | 通过 | 本Task新演示账号/订单经实际报价和一次性确认创建；详情可见时真实mock-pay，返回订单显示PAID/待使用，分类正确。实际退款申请后canRefund由true变false，订单返回再进详情无旧退款入口；退出/换原空账号无旧订单。每次onResume强制新读，不合并吞掉交易返回；未新增订单Room/私人持久快照。历史本人订单摘要未变。 |
| 15.7-S06 | 通过 | 冻结树新目录42非ASR/18后端、lint0错误、应用/设备APK实际构建通过；2个指定设备方法（业务18规模场景及真实Glide综合方法）和15个Maestro阶段通过，门店/布局受影响链路对应r2 APK，未变错误/订单链路依相同源码复用r1证据。六类完整重绑/释放/点击无旧目标；本人逐屏核对最终截图/Figma，G01–G05及首次失败闭环见下。帧/PSS仅x86_64单批观察，正式性能收益未确认。 |

## 六类列表合同与精确范围

| 列表 | 生产引用与稳定身份 | 容器/结构 |
|---|---|---|
| 首页 | HomeFragment→CatalogViewModel→CatalogRepository.stores；CatalogStore.publicId | StoreListAdapter，业务/状态两类骨架 |
| 搜索 | SearchFragment→同仓库；独立query与CatalogStore.publicId | 同一共享Adapter，独立薄查询/锚点 |
| 订单 | OrdersFragment→OrdersViewModel→VoucherRepository.listOrders；GroupOrderSummary.orderId | GroupOrderListAdapter，一类卡片、固定四分段在外 |
| 套餐 | StoreBrowseViewModel→GroupBuyingRepository.loadStoreDeals；DealPackage.publicId及storePublicId归属 | StoreDetailListAdapter套餐行 |
| 菜品 | 同门店模型→CatalogRepository.dishes；新增后端DishEntity.publicId | 门店菜单行，稳定UUID精确图片刷新 |
| 评价 | 同门店模型→CatalogRepository.reviews；新增StoreReviewEntity.publicId及storePublicId | 门店评价行，摘要评分统计独立 |

门店Adapter共七个结构池（摘要/页签/评分/套餐/菜品/评价/状态）；聊天仍是此前已闭合四类，未混入本任务。实际业务条目保持后端顺序、完整公开ID和不可变快照，菜单/评价UUID生成仅在后端实体创建/前向迁移一次执行，无名称hash或位置ID。后端新增DTO字段兼容旧字段，不改变Agent工具投影，因此没有修改共享Agent manifest。生产评价仍读最近20条；500评价是明确合成HTTP边界夹具，不宣称已交付服务端分页或500评价契约。

35项文件与摘要在安全实现清单；新增模型/Adapter/布局、3份Android单测、1份设备测试、公开身份迁移/后端测试、Maestro及可复现HTTP夹具脚本均有实际引用。仅必要既有data种子依赖从HEAD导出，未复制未来功能。原Search/Store两行API26中文注释保持；MainActivity、nav_graph、ApiClient诊断、原5项暂存及其他dirty不入本Task。对比/Room、详情分阶段/顶层导航、核销、R8/Profiles/启动调整均未宣称完成。

## 构建与实际运行

证据根`.runtime/advanced/task15-7-stage/`。`freeze.json`固定树/源码/依据及原暂存摘要；`build.py submit-r2`从全新导出目录运行九个明确类过滤、`testDebugUnitTest lintDebug assembleDebug assembleDebugAndroidTest --offline --max-workers=1 --no-daemon -PdebugApiBaseUrl=http://10.0.2.2:18080/api/ -I .../asr-exclusion.init.gradle -Dhttp.proxyHost= -Dhttps.proxyHost=`。42项、0失败/错误/跳过，全新快照Gradle任务实际执行，退出0。后端`mvn -Dtest=StoreDealApiTest,CatalogImageMappingTest,ReviewEligibilityTest,PublicBrowseIdentityMigrationTest test`，四套18项全通过、退出0。旧已退役MerchantCatalogControllerTest不属活动浏览接口，其404历史失败保留，未当成本轮通过。

`run-business-device.py submit-r2`核对实际安装APK摘要，明确运行BusinessListRecyclingTest及CatalogImageCacheTest，各1个方法、均OK；业务方法包含六类×三种规模及30条的六类单行变化/释放重绑断言。原XML/生产Adapter在真实Window覆盖层回收，不能把覆盖层当正式Fragment端到端；后者由15个Maestro阶段另验。`run-business-ui.py`分别real/scales/restore-submit-r2及negative/transaction-submit-r1（未变场景复用）：1个真实浏览、3个规模、5个错误重试、2个真实进程恢复、4个实际付款/售后/账号阶段，全退出0，原历史账号订单摘要前后不变。测试模式通过Android系统HTTP代理/本地HTTP夹具注入，未改生产ApiClient或基地址；finally清控制模式、恢复原代理。只读链路不自动写入，资格实验写请求仅由运行器对本Task新演示订单明确触发，无真实支付或到账。

Java17/Gradle8.13/RecyclerView1.3.2/Glide4.16.0；专用emulator-5560/API36.1/Android16/x86_64、1080×2400/420dpi/60Hz、四核心/2GB、SwiftShader。Spring18080沿用r1精确后端部署，r1→r2仅四个Android门店/测试文件变化，后端部署源码与r2一致，实际公开目录HTTP200及V18 UUID重复读取通过；业务13307/Agent13308及Agent18091不变，无3306操作。复用15.5私有重建工具只是本Task部署动作，没有重做历史Task或提取运行容器令牌。认证及内部密钥只在已授权忽略目录，原日志/Maestro metadata留私有证据，公开清单无凭证/私人正文。

Import-RedBookAsr仅复制固定AAR/模型作兼容编译；没有运行ASR单测、麦克风、推理、语音UI或音频性能。按用户要求人工待办仍保留；模型再分发许可未闭合，无Release/推送。

## 定向指标与判定

下表为每个规模六类列表各自指标的范围，P95范围不是合并P95。TOTAL_DURATION由真实Window FrameMetrics采样，程序定位末/中/首及锚点恢复；各场景帧样本少、无连续完整手势基线。PSS为滚动末端采样而非全程峰值，包含底层Activity/Fragment及覆盖层；修改前局部运行基线未采集；无同条件arm64三批，不能把规模/冷暖差异算作收益。

| 条数 | 首屏Holder创建 | 滚动总创建 | 附着行 | 各列表帧P95范围ms | 采样PSS范围KB |
|---|---|---|---|---|---|
| 30 | 5–10 | 13–33 | 5–11 | 29.244–72.777 | 138011–163517 |
| 100 | 5–10 | 12–36 | 5–11 | 25.471–44.935 | 144811–155200 |
| 500 | 5–10 | 12–36 | 5–11 | 19.501–36.214 | 147873–169337 |

原始安全指标`device-submit-r2/business-lists-device.json`包含18条创建/绑定、窗口帧样本、耗时、PSS及锚点成功。实际有界回收成立；正式≥20%目标/其他≤5%退化未测，结论为“实现符合，性能收益无法确认”，不勾Task15整体或正式性能项。共享图片回归：冷/内存/磁盘合计1请求/28117字节；版本变化2请求、显式失败重试2请求、私有账号2请求，迟到图片/元数据被拒绝，旧元数据取消、缩略图额外请求0，实际解码100×75/30000字节。不是新增私人订单图片缓存。

## 首次失败、修复和复验

身份初始`android-red.log`四个指定断言失败：无UUID菜单/评价、重复门店和旧查询/可变快照；`backend-id-red-r2.log`缺publicId指定失败。订单返回`orders-return-red-r2.log`实际1个指定失败，修复强制新读及代次；非法评价时间`identity-extra-red.log`、错门店详情`detail-identity-red.log`各指定1失败，修复解析边界拒绝与局部图片同实体校验；最终42/18项通过。

设备候选r1复现Activity退出后Glide.clear(view)取已销毁FragmentActivity的真实崩溃；Robolectric最初普通Activity用例没有触发，不算红测，改为实际FragmentActivity后`image-release-red-r2.log`命中指定异常。仅释放路径改用applicationContext的RequestManager清当前View，正常加载仍沿用视图生命周期；[Glide4.16.0生命周期检查](https://github.com/bumptech/glide/blob/v4.16.0/library/src/main/java/com/bumptech/glide/manager/RequestManagerRetriever.java)与[clear委托实现](https://github.com/bumptech/glide/blob/v4.16.0/library/src/main/java/com/bumptech/glide/RequestManager.java)和最终真实设备复验共同支持该修复。

缺data种子、初次V10迁移编号冲突、Gradle测试参数顺序/编译语法、HTTP/1.0短连接截断、评价首业务行索引忽略评分行、恢复运行器将pidof退出1误判失败均保留原日志，不算指定红测通过；分别最小补HEAD依赖、改追加V18、修正命令/编译、夹具HTTP/1.1、测试独立预期索引3、正确识别进程确实不存在。候选旧APK证据仅用于首次失败/定位；r1截图复核发现门店滚动内容进入状态栏，已退出冻结，修复根容器安全边距及摘要高度并补系统边界设备断言；r2重新固定树和依据，重新构建42/18项及设备方法，重跑真实浏览、三规模和进程恢复。负面五阶段与交易四阶段源码/依赖未变，依据reuse-proof.json复用r1结果，明确保留原APK摘要；未沿用有视觉问题的门店截图。

## G01–G05及五轴结论

G01：明确前置/原dirty/35项范围、必要data/图片/取消/解析/薄恢复依赖，未来功能排除。G02：主Agent实际定向自测，失败及修复保存。G03：r2树/依据冻结，全新目录独立构建、最新APK设备及受影响UI/Figma验证；未变错误/交易阶段按完整树差异证明复用。G04：首轮问题逐项修复复验，旧版本不替代最终通过。G05：精确清单、默认暂存与私有配置保护核对后提交；报告先登记六步，随后退出冻结回写。手机精确提交`87ec869f156597b1002c1ca8cbb58e3c9fb0342f`、树`283cd24058755fd50e62a0d0b0b475d2c242abf0`，35项；原5暂存与ApiClient诊断保持。立即继续Task15.8。

需求符合性通过：六类稳定身份、后端顺序/差量/回收/返回/资格/账号/进程恢复符合规格。代码质量通过：新增/修改模型、公开方法、关键分支及测试用中文解释，局部绑定与生命周期/代次边界实际核对；lint0错误/657警告（既有广泛资源/布局观察，未宣称零警告）。实际运行通过：42Android、18后端、2设备方法/18业务规模场景、15Maestro阶段及逐屏本人核对。源码可构建性通过：全新精确树、最小HEAD依赖、实际APK/部署对应。性能：有界回收和冷暖图片计数实际成立，正式真机/三批收益未运行，无法确认；ASR依用户豁免未验收。立即顺序继续Task15.8，不宣称整份计划完成。
