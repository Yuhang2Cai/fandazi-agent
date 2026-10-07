# Task16 套餐对比按步骤验收

2026-10-05主Agent完成开发、自测、冻结、修复及正式验收。16-S01–S08全部通过，精确源码已提交，以下提交与回写记录闭合。用户“确认ui”覆盖UI16A–J及UI17A–K，依据见[确认记录](2026-10-05-advanced-ui-confirmation.md)。Task17尚未开始产品实现；ASR按用户要求完全未运行，正式arm64性能仍受阻，不宣称整份计划已完成。

## 冻结版本、范围与证据

手机前置`027c1e94e497d7c5c1e0d093f7916fafc71ec133`，Agent前置`cb23081d578d303bf80f4406167491bdcb2a28e9`。r1手机树`3a364cf852f23102e5aa3db58ccd2ff2a59013f4`，修复后r2树`57d333fcb087f8de7d732ea75ccefa6e3ee789b7`，Agent r2树`acbb828987087565dd3ed498884cb63baf83d4e1`。精确手机54项/Agent6项、全部源码及验收依据摘要、实际输出与截图路径见[安全摘要](task16-implementation-summary.json)。新增四个正式页面、薄选择、只读仓库、后端三可空字段/V19、可信上下文/契约及消费者回复；无收藏、分享、购物车或核销增量。

证据私有目录`D:/project/-Demo-master/.runtime/advanced/task16-stage/`、`C:/fdz-build/.runtime/task16-device/`；全新隔离源码在`task16-submit-r1/r2`、`task16-root-submit-r1/r2`。规格/计划按冻结摘要核对，修复期间不改变通过条件。原手机三项暂存、ApiClient/AgentSheetFragment字节和未来导航节点由专用索引保护，最后另核对。诊断测试不属于54项交付树。

## 按步骤实际结果

|步骤|结果及实际验收|证据|
|---|---|---|
|16-S01|通过；price_amount转换整数分，门店归属来自后端；people_count、contents_json、usage_rules仅可空新增，标题“双人”不推人数|runtime-schema-safe.json、runtime-http-core-final-r1-safe.json、V19/DTO及字段测试|
|16-S02|通过；用户确认10个Frame，0/1项禁用、2/3项对比、未知/失效/加载/全错、草稿及购买返回均映射；未增加排除入口|确认记录、安全摘要visual及30张实际截图|
|16-S03|通过；指定数量/去重/第四项/薄恢复/未知除数/改价/下架/迟到响应红测保留，修复后318项非ASR全量通过|android-red-r1/r2、android-red-input-r1、android-submit-r1各JUnit；进程实际死亡/旋转及92元截图|
|16-S04|通过；192项后端、88项Agent/消费者；真实MySQL V19成功、三可空列/公开归属正确，非法五类400且不建会话或交易|backend-submit-r1、agent-submit-r2、真实HTTP摘要；双仓LF协议61b0fc9f…及manifest|
|16-S05|通过；三项有序公开ID旋转/真实进程死亡恢复，88→92实时重读；失效只读、单项失败不抹成功列，真实缺图/局部刷新|rotation-r4、process-final-r1、restored-r3、inactive-r2、unavailable/local-retry-r2、image-r2|
|16-S06|通过；保留原草稿，人工编辑19字问题后手发，Spring重查选ID；回复未猜人数/无工程字段，无自动确认/跳页/报价/订单；购买仅回选中详情重新报价9200分|question-r5及AI前后事实；purchase-r3、quote-before-cancel-final-r1、取消/订单/支付事实|
|16-S07|通过；19个正式Maestro阶段全部实际执行、30截图逐屏亲核；断网/不可用/图片finally恢复，加载真实DB锁后解锁HTTP200；取消无单，双击提交只1新单、双击模拟支付仅同单回读PAID/1张券，支付返回保留三项/无新写入|主流程maestro/advanced-16-compare.yaml；[加载补充](task16/loading-supplement.yaml)、[支付返回补充](task16/postpay-supplement.yaml)及各safe.json|
|16-S08|通过；五轴/G01–G04符合，提交后G05/回写闭合|下列构建、运行及最终提交记录|

## 适用构建、命令及运行事实

主Agent实际运行`build-submit.py android r1`：66套318项非ASR，0失败/错误/跳过，lint0错误/708警告，退出0；`build-submit.py backend r1`：47套192项，0失败/错误/跳过，退出0。全新APK SHA256 `0dad5555586a83a6dae9de4d46a21900ac852174da321052cf0e3c8dd0e5b06d`已安装到emulator-5560/API36.1，正式Maestro均用此APK，没有沿用不同hash的开发APK。

r2只修改Maestro旧断言及Agent LF清单/健康测试；Android及后端子树、构建配置、固定依赖和环境逐项相同，明确复用r1构建及未受影响r1正式设备证据，不把复用伪称新执行。`build-root-submit.py r2`在全新归档执行8个目标文件，88项、0失败/错误/跳过，退出0，1条既有Starlette弃用警告。独立索引构造精确树，不混原dirty或暂存。

Maestro驱动`run-maestro.py <phase>`实际使用`maestro --device emulator-5560 test --debug-output … --test-output-dir … --format junit --output … <冻结主流程/补充流程>`，每阶段退出0且截图数>0；阶段名、耗时、APK及证据见安全摘要。凭据仅子进程环境、不输出；原始commands/log仅私有保存。`run-negative.py whole r4 / unavailable r2`、`run-image-negative.py r2`和`run-loading.py r1`均退出0，服务/ID/图片/锁均finally恢复。购买前原合成身份已有开发阶段1单；正式提问7→8会话，报价3/订单1不变；取消报价时订单仍1；显式双击提交仅1→2，最新单数量1/9200分/PENDING_PAYMENT；双击模拟支付仍2单，最新同单PAID/对应1券；返回后报价5/订单2/总券2不变。券记录在确认时已存在，不能把总数冒称支付阶段新建数。仅本Task独占夹具受影响，未消费旧验收夹具。

`check-runtime-final.py`退出0：实际运行Agent四运行文件SHA与r2冻结一致，Spring全部276执行类/资源条目与新隔离jar无差异（文本仅允许换行），类摘要06e3684d…；Spring/Agent真实HTTP200。生产3306未操作，旧Agent/退役服务未启动；设备恢复竖屏、代理:0，业务/Agent/MySQL/Chroma隔离服务保留可用，锁、临时ID和图片均恢复。

## 首次失败、修复、复验

原非UI失败见下面历史原文。新增UI编译首次存在ListAdapter歧义/字符串换行错误，修复后318项通过；原流程全部跳过却退出0不认通过，驱动增加执行截图校验。价格格式及夹具元字段误配、聊天Tab返回、编辑中hideKeyboard触发返回/光标中段删除、方向枚举、阶段名拆分和购买确认整数格式的首轮失败均保留，按实际控件与后端权威事实修复后新版本正式阶段通过。

消费者提示曾把可信JSON直接传模型导致peopleCount等工程字段回复；指定红测1失败/7通过，改为中文字段与元金额、保留原问题/未知，88项及真实question-r5通过。仍经原三层意图路由，不改规则/阈值或历史基线。

正式r1：error-start-r3失败于交付YAML误同步旧“按钮可见禁用”断言，截图产品符合UI16H隐藏动作；退出冻结、同步已确认断言，r2 error-start/retry-r4通过。Agent首轮新归档86通过/2失败：CRLF工作字节摘要与Git约定LF不符、健康测试绑定检出目录名称；退出冻结，双仓协议规范LF、更新manifest，健康断言改为真实当前交付根及入口（不是降低身份标准），新归档88通过。r1日志/XML完整保留。

开发时曾一次购买页单列读取失败，页面正确关闭该项购买；宿主60和设备45次真实读取均成功，根因未重现，不能宣称已经定位修复。诊断安装导致页面栈重建的流程失败不算产品失败或通过；重新建真实场景后正式purchase-r3及全部负面/恢复通过。诊断测试只在私有候选、不进入交付树。

## 五轴及公共门槛

需求符合性通过：原16-S01–S07所有权威数据、选择恢复、明确操作及负面状态亲验。代码质量通过：中文说明、不可变有序快照/身份代次、生命周期取消、薄公开ID、Spring可信白名单、只读AI与重新报价边界核对；708 lint警告保留，不称警告清零。实际运行通过：真实隔离迁移/接口/AI、新APK30逐屏、显式1单模拟付款/返回和finally恢复均有证。源码可构建性通过：两仓精确树在不含原WIP的全新归档实际构建/测试、运行源码摘要一致。性能未新增正式测量或收益结论，Task15正式arm64门槛保持未通过；ASR完全未运行，留用户人工。

G01需求/版本/依据冻结、G02定向/真实链路、G03源码引用/图标布局导航与跨仓契约、G04隔离树构建/最新APK及运行相符均通过；G05精确提交/原改动保护/回写在下方追加实际提交后闭合。没有把未来核销、离线或私人Room当本Task已交付。

## 历史非UI开发检查点（原文保留，以下状态仅对应当时版本）

# Task16 按步骤验收记录（开发检查点）

当前状态：2026-10-05用户查看截图后明确“确认ui”，UI-16A–J及UI-17A–K均已确认，见[确认记录](2026-10-05-advanced-ui-confirmation.md)。已继续套餐对比XML和正式入口实现，处于开发自测阶段，尚未进入最终冻结验收；不勾选Task16、不宣称整份计划完成。Task17仍只有设计准备，没有产品代码；ASR没有运行或验证。下文非UI检查点按其原版本保留，不能替代新增UI的验收。

## 前置与范围

手机前置提交 `027c1e94e497d7c5c1e0d093f7916fafc71ec133`；Agent前置提交 `cb23081d578d303bf80f4406167491bdcb2a28e9`。复用既有隔离工作树；手机实现仅在 `C:/fdz-build/.runtime/task16-candidate`，Agent运行候选仅HEAD与本Task四项运行源。原三项暂存和ApiClient/AgentSheetFragment原dirty字节保持；没有覆盖旧实验、现有索引或未来业务。

本Task范围：后端三项可空字段、V19、DTO及只读可信上下文；Android选择/状态/仓库和助手公开ID发送；Agent兼容契约与只读比较。两个必要旧测试修正只涉及已确认图片规格与H2兼容环境，不修改生产SQL、旧迁移校验和或业务资格。精确文件及SHA256见 [检查点](task16-development-checkpoint.json)。XML、对比Fragment、正式选择入口、导航及最终APK尚未接入。

## 步骤状态

| 步骤 | 当前事实 | 尚未闭合条件 |
|---|---|---|
|16-S01|实际实体/API和MySQL字段盘点已做；people_count/contents_json/usage_rules仅新增可空列，旧数据未知|最终冻结版字段摘要复核|
|16-S02|UI-16A–J设计、主Agent实际截图复核、2026-10-05用户确认完成|最终冻结版状态映射复核|
|16-S03|数量、去重、第四项、薄恢复、未知/零除数、改价、下架、局部重试、迟到响应测试已红绿验证|最终冻结版复验/证据复用判断|
|16-S04|V19真实MySQL成功；双仓契约逐字相同，manifest同步；DTO/上下文/消费者已实际测试|最终冻结版源码构建与复核|
|16-S05|薄选择恢复与最新事实状态单测通过|正式UI/XML、新APK、旋转/进程/返回Maestro与截图未运行|
|16-S06|实际HTTP只发公开ID和原问题；Spring重查事实；在线只读比较完成且0报价/订单|正式问AI入口、导航回详情重新报价/确认尚待UI验收|
|16-S07|未运行|必须使用本Task最新APK亲跑普通/负面Maestro及独占夹具交易回归|
|16-S08|未运行|完整源码冻结、隔离快照构建、五轴报告、精确提交和计划回写|

## 开发自测与真实运行

- Android：65套315项非ASR测试，0失败/错误/跳过；lint 0错误、657条警告。没有声称警告清零。新增19项含实际MockWebServer HTTP、真实SavedState/ViewModel和Robolectric；不是正式Android UI验收。
- 后端：最终非UI候选47套192项全量适用测试，0失败/错误/跳过；构造依赖清理后另跑10项字段/网关及完整192项。该清理只去掉未使用的ObjectMapper，最后服务启动与真实HTTP均复验通过。
- Agent：86项分类入口、比较、协议、普通API/读取/DAG/记忆回归通过，1条既有Starlette弃用警告。只读比较仍经过原三层分类，不修改意图规则和基线；跳过交易槽位推断与记忆保存。
- 真实隔离13307 MySQL执行V19成功，三项列均允许NULL；Spring/Agent健康HTTP200。结构化内容、NULL未知及权威门店归属实际经HTTP核验。
- 真实消息HTTP：一项、重复、第四项、短写UUID、不存在资源五类均400，未创建会话/报价/订单；本Task套餐改为99元并下架后公开详情200、真实报价400。
- 在线Spring→Agent→分类→生成比较已实跑。人数未提供时不从“双人”标题猜测，识别改价/下架，0卡片/确认/自动导航；本Task独占身份报价及订单均为0。模型偶尔产生工程括注的首次结果保留；只在比较出口精确移除已知工程括注，红测1失败/6通过，修复后86项通过，普通门店名与括号说明保持。

运行命令记录在忽略目录 `.runtime/advanced/task16-stage/` 的版本化脚本：`run-tests.py android green-input-boundary-r2`、`run-android-full.py`、`run-backend-full.py core-final-r1`、`run-tests.py backend green-dependency-r2`；pytest覆盖compare_context/cross_repo_contracts/agent_service_api/agent_service_reads/agent_service_dag/memory_routes/memory_policy，显式禁用缓存写入；`inspect-runtime.py`、`verify-runtime.py core-final-r1`。所有测试/运行出口核对实际退出码，不把编译失败当预期红测。最后在线回复亲核88元/改价99元、未知及下架均正确，工程字段注释已移除。

## 首次失败、修复与证据边界

数量/恢复/资格/HTTP字段缺失的指定红测保留JUnit。记忆和槽位误入分别3项及2项指定断言失败，修复后回归通过。新增Android测试字段误写isUser导致编译失败，改为已有fromUser后19项通过。清理后端未用依赖时私有脚本把四处调用误计为五处，产生测试构造器编译失败；完整修正后10项通过。

后端全量首次192项中2失败/1错误：旧OSS占位断言、旧无候选必缺图断言、H2默认语法不支持V16 MySQL MODIFY。前置HEAD隔离复现三个完全相同失败；首次HEAD快照缺data仅补最小已提交公开测试依赖再复现。两项旧测试按已确认图片规格修正为来源审核/许可/版本与实际图片解码校验，迁移测试启用既有MySQL兼容模式；不修改V16。新图片断言误把来源原图SHA当成规范化JPEG字节SHA的首次失败保留，按既有来源清单纠正后192项通过。

证据缺口：复验辅助入口曾误用同名文件覆盖首次全量原始日志，首次工具实测统计（192、2失败、1错误）及完整前置HEAD复现日志/XML保留。不能声称首次全量原始日志完整保留。入口已改为唯一phase、存在即拒绝覆盖；第二次首次修正失败和后续复验完整日志分开存储。真实在线终态最初错误要求数据库NULL，既有转换器实际存空对象{}；领域无确认要求不变，修正为严格空对象与确认false后复验通过，旧回包保留。

## 待确认界面与恢复入口

- [套餐对比 UI-16A–J](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=224-38)：1/3项选择、2/3列对比、未知、失效、加载、错误、带入AI保留草稿、购买返回。
- [弱网离线 UI-17A–K](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=229-6)：缓存先显、刷新、离线、过期/无缓存/不完整、恢复、缺图、只读详情/对比。仅设计准备。

原计划16-S02要求“完成Figma…状态确认”，Task17明确“Figma对应状态确认后写XML”。用户确认后继续16-S05–S08正式UI接入与验收，再依顺序执行Task17、Task18；不能将等待确认写为通过，也不能把ASR未验证或正式真机性能未测改成达标。

## 五轴当前结论

需求符合性：非UI行为有开发证据，整体待UI；代码质量：中文注释/白名单/薄状态/只读边界已检查，后续正式复核；实际运行：真实隔离迁移与在线比较已通过，UI/交易返回未运行；源码可构建性：开发候选单测/lint及服务镜像构建通过，精确拟提交完整快照尚待最终冻结；性能：本Task暂无正式性能结论，不沿用模拟器结果声称真机达标。

## 最终提交与退出冻结

手机54项精确源码提交`17d9ce7ee0f24edcc2a7ecbcb8bb7c86764ffda1`、树`57d333fcb087f8de7d732ea75ccefa6e3ee789b7`；Agent6项提交`cfefe2d8f68d298e7a1612fc4cb78ff4bed7a007`、树`acbb828987087565dd3ed498884cb63baf83d4e1`，与已验收拟提交树完全相同。三项原暂存blob、两项private dirty摘要及未来QR/核销导航节点实际再次核对保持，未吸收延期业务。G05闭合，16-S08通过；先写此报告，再退出冻结回写原2026-10-03计划8个勾选，验收条件正文不变，立即继续Task17→Task18。ASR人工/许可与正式arm64性能仍单列待办。
