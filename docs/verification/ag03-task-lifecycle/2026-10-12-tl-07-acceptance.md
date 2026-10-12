# TL-07 按步骤验收报告（进行中）

本报告记录冻结后的实际结果，尚未完成 TL-07，不代表允许合入 master。验收标准仍为 r2 计划 TL-07.1–5；冻结期间不改规格、计划及实现，根据实际结果追加本报告，退出冻结后再回写步骤状态。

## 冻结版本与前置

Agent 前置提交 `991bdc39ecca54d0b16d3481c90907ab0386b76b`，候选树 `1cb659fc824e5d7311d926fdc7e216909c30ba85`；Phone 前置提交 `22117e5dc11fd7d40ad5ea3f8ab514154b892140`，候选树 `dfb238a10b13e6a715bfc3577af7247a4c0918c8`。冻结记录 `.runtime/ag03-task-lifecycle/tl07/freeze-r1.json` 包含规格、计划及逐文件摘要。隔离快照分别位于 `C:/fdz-build/ag03-agent-tl07-r1-snapshot` 与 `C:/fdz-build/ag03-phone-tl07-r1-snapshot`，使用替代 Git 索引导出，未修改开发工作区索引。

用户已确认 Figma 文件 `FxsWKGs10z7BL1MhFAOqFN` 的八屏，节点 `237:7/71/140/199/259/323/395/459`；设计和确认依据见设计台账。TL-07.1 已通过。

## 当前实测结果

| 项目 | 实际结果 | 证据 |
| --- | --- | --- |
| Android 隔离组合单测 | 11 个测试类、80 项，失败/错误/跳过均 0 | 快照 `app/build/test-results/testDebugUnitTest/TEST-*.xml` |
| Android lint 与构建 | `lintDebug`、`assembleDebug`、`assembleDebugAndroidTest` 同次命令退出 0；90 个任务，构建成功 | `.runtime/ag03-task-lifecycle/tl07/isolated-android-r1.log` |
| Spring 原生 MySQL 定向测试及隔离构建 | `AgentTaskDirectoryHttpTest,AgentTaskInputGatewayTest` 共 19 项，失败/错误/跳过均 0；`package` 退出 0 | `isolated-spring-r1.log` 与快照 Surefire XML |
| APK 安装 | 应用包及配套测试包在 `emulator-5560` 均返回 `Success`，命令退出 0 | 本轮 ADB 实际输出；最终摘要待记录 |
| Maestro 主流程 | 正在运行，未作通过判定 | `maestro-r1-result.json`（完成后生成）、私有运行日志及截图目录 |
| 补充故障界面、S24、账号切换 | 未运行 | 后续补证，不以主流程代替 |
| 性能 | 本步骤未测性能，TL-10 待执行 | 无达标结论 |

Android 命令使用 `-Pag03TaskLifecycleEnabled=true -PdebugApiBaseUrl=http://10.0.2.2:8086/api/`，仅本轮 debug 产物启用；正式默认开关保持关闭。组合测试除 `*AgentTask*` 外覆盖渲染、历史、ViewModel、购买确认与售后动作。构建依赖的固定 ASR 模型按仓库脚本校验后导入本机，模型资源不纳入提交。

## 首次启动失败与环境修复

第一次 Spring 启动在种子加载阶段失败，错误为“套餐图片引用不存在：deal-001-1”。只读核对发现原组件测试库存在 65 个门店、65 个套餐、411 个测试用户及历史任务，但没有 `seed_alice`；种子装载器见目录非空而跳过基础实体建立，无法解析种子别名。原日志 `spring-stdout-r1.log` 保留，不能计为真实链路通过。

未删除、重置或修改原测试库。建立全新专用库 `fandazi_ag03_tl07_ui_r1`，原生 MySQL 地址仍为本任务拥有的 `127.0.0.1:13326`。使用相同冻结 JAR 重新启动成功，种子及七个随机合成账号清单已生成；日志 `spring-stdout-r1-retry1.log`。Agent 运行同一冻结快照，端口 `8096`；Spring 端口 `8086`。合成账号 scope 登记仅限本轮七个新账号，凭据、JWT、模型配置和原始 Maestro 日志只存放忽略目录，不写入此报告或 Git。

## 尚未闭合的验收项

TL-07.2 功能仍需真实界面及服务端证据核对；TL-07.3 的 XML 实际引用和新增阻塞 lint 审核尚待闭合；TL-07.4 所有必需场景及八屏逐屏对照尚未完成；TL-07.5 的 APK 摘要、替代包清理统计及精确提交尚未执行。现阶段不勾选这些步骤，不开始 TL-08，不合入 master。

## r1 界面首次失败与退出冻结

Maestro 主流程退出 1，耗时 281.36s，在第一条查询之后等待“当前任务”断言失败。截图 `maestro-r1/2026-10-12_074028/step-032-assertCondition-当前任务.png` 和 `current-screen.png` 显示“请先完成任务状态的只读恢复”，并非模型或工具通过。未建立 scope 的会话初次目录404被规范化为空目录，但第二次刷新跳过目录读取、继续查询命令目录，后者404又置 `requiresReload`，造成首条输入被保守拦截。

已在 `freeze-r1.json` 记录退出冻结原因，再补充两项非UI回归：连续初始404不锁输入；已有会话或未知控制请求仍锁定。首次6项测试中前者指定断言失败（退出1），修复后组合测试与lint退出0，日志 `red-new-session.log` / `green-new-session.log`。修复只影响 Android 协调器及其测试，后端、Agent、模型提示词和业务工具未改。r1 APK 不能作为修复后的验收证据。

r1 APK SHA256：应用包 `19E7E418ECD774F6B32835681D6B6B116D3524EF9C448A66EB8A49ABAA3C9B59`，测试包 `18084C0A44E01A58996BF888E1D250992EC91C64AD5B866A22D56C51978A0ADA`。此版本未通过UI验收，后续以r2重建产物复验；新产物通过前不删除最近可用包。

## r2 重新冻结与构建

Agent候选树 `5f921ac2b2909fe25809164ad78f8c1471868ab9`，Phone候选树 `7660af3d82154ee90c789f3c06326192baeff1d2`，冻结记录 `freeze-r2.json`。本报告属于冻结后追加证据，不是冻结验收标准。r1→r2 Git树差异：Agent仅TODO/计划进度/执行记录；Phone仅协调器和对应测试。Agent `service` 子树均为 `f6665182ca1944dfb7d22be27cbb22e270d17145`，后端源码完整目录相同。后端19项测试、JAR及真实服务证据可复用，客户端证据重新生成。

r2隔离组合测试11类82项，失败/错误/跳过均0；lint为0错误、711警告，与r1数量相同；app/androidTest APK构建退出0，90个任务，耗时4m8s。日志 `isolated-android-r2.log`，JUnit及lint在r2隔离快照。r2两包安装均返回Success、退出0。应用包SHA256 `8660BE8F99483E2DEF5B3822ED3E9F01B8662DAB96237A2F0E8B65A794BBA030`，测试包SHA256 `18084C0A44E01A58996BF888E1D250992EC91C64AD5B866A22D56C51978A0ADA`。

真实验收账号基线为1笔既有订单、0退款、0投诉、0会话任务，记录 `ui-audit-baseline.json`。r2 Maestro已开始，尚未判定通过；后续追加实际结果。

## r2 实际失败与r3复验

r2 Maestro退出1，耗时292.91s。首条输入已通过客户端前置，Spring创建合成会话后调用Agent解释接口返回422，未受理业务任务。使用完全相同合成请求实测Java默认HTTP协商返回422 `Field required` / `body`，固定HTTP/1.1返回200，日志 `java-interpret-probe.log`；Uvicorn的明文h2c升级导致正文丢失。已退出r2冻结，两个新内部客户端均固定HTTP/1.1。新增3项真实本机HTTP传输测试，首次2项因实际Upgrade=h2c而断言失败，修复后与目录/网关/控制共41项开发回归通过。

传输正常后的空目录真实模型探测另发现insert自造任务ID、第二continue无合法目标，正式语义校验保守澄清。补充合法空目录示例并单独标记提示词版本`task-ownership-prompt-r3`；原13意图、阈值、Schema及金标未改。示例正式校验红测失败后75项开发回归通过；旧/新各1个直接模型有效样本，新样本合法。TLS首次失败另记，不计有效样本。实验规模、控制变量、命令和限制见实验台账`AG03-TL07-OWNERSHIP-EMPTY-01`，不称TL-09质量通过。

r3重新冻结：Agent候选树`91de7387fed01479b3e8cde6e090a1ec65fcee21`，Phone候选树`a8a5e425e60013973d71ea23d8bd891245b20d17`。原生MySQL定向41项0失败/错误/跳过，隔离`package`退出0，JAR SHA256 `8CA81180F2FE4090050199203095E3315047A36FD56DEC7AEDD2F3F08AC447FB`。Python完整受影响组件组合正在运行，尚未判定通过。

Android产物复用依据：r2和r3的`android-app/app`子树完全相同，均为`78e08e6e403c73f169d14e6ada4df482a4890167`；contracts子树均为`a93946a084f1efb0131e7c54827acd9ec361af60`。Android目录唯一差异是Maestro按公开退款标题定位恢复按钮，消除暂停排序依赖，未改任何APK构建输入。因此复用r2隔离82项/lint/APK及安装摘要，使用r3冻结流程重新做UI验收；不是沿用旧UI通过结论。两个真实服务已从r3快照启动，沿用专用UI库和原七个合成账号，不重新生成夹具或重置业务记录。

r3最终Python组合442项0失败/错误/跳过，耗时179.97s；compileall退出0。日志/命令/退出码 `isolated-python-r3.log` / `isolated-python-r3-result.json` / `isolated-compile-r3-result.json`，JUnit `isolated-python-r3.xml`。仅有既有Starlette/AnyIO弃用警告，不计为跳过。

执行前审查验收驱动发现目录条可能早于业务完成、空草稿发送按钮本来禁用：先退出冻结，补专用`ag03-send.yaml`，填草稿后等发送资格、发送后等正式进度行结束并拒绝错误画面，再固定r4/r5。这些是尚未运行的驱动审查修正，不虚记新的产品失败或通过。最终r5 Agent树`7050811f14de0396c7dcce8e36c6474d54bd3c02`、Phone树`83db084c3449c015889504f5e78aa2065e15b23c`；相对r3仅计划/执行进度与两个Maestro文件变化，所有服务实现、配置、契约、Android构建输入和非UI测试相同，因此复用442/41/82、编译/JAR/APK证据。r5真实Maestro已开始，未作通过判定。


## r5 真实失败与来源完整性定位

r5 Maestro退出1，耗时353.51s。当前任务条出现，但截图A实际答复为“上下文来源或预算暂不可用”，不能算S01通过；第二输入同样停在query，未出现查询完成后的恢复入口。只读核查Agent原始事件：首个业务来源turnSequence=2，控制来源占序号1且协议不携带turnSequence，业务账本按AG02全会话连续序号形成source_gap。两轮均无contextFault，非预算超限。已退出r5冻结，补同task持久受理来源证明与缺证拒绝，保留旧2.0/2.1完整性判断；需重新固定源码并复验。另发现验收库未执行既有审计001/002/003/005迁移，审计失败未阻塞意图路由，准备补正式迁移，不伪称此前审计成功。


来源证明开发红测实际触发“受理回执缺少不可变原文来源证明”；新增008迁移后来源/上下文/API22项通过。r6固定后入口复核发现指代读取仍使用旧全局缺口，尚未运行r6 UI即退出；补原生MySQL指代入口红测，13项中指定1项断言失败，复验将在r7精确快照运行。008与原文用户事件同事务保存来源序号/epoch/历史状态及SHA256；按本任务全部受理清单逐一核验，缺证、额外用户事件或显式故障仍标缺口，历史NULL不猜填。审计trace改为稳定UUID符合既有CHAR(36)，不改变临时run归属身份。正式001/002/003/005/008迁移已在专用dianping_intent/13326执行，摘要见schema-dependencies-r6.json。


r7重新冻结：Agent树`5efaf88afe729281b95b73e446b410f47b3bad9c`，Phone树`50b70dcae559eccbdb1a3f3248504eb2b7fde5a0`。隔离Python455项组合正在运行；真实双服务已切换至r7 Agent/相同后端实现，r7 Maestro重新开始，均尚未判定通过。Phone backend子树`a8e210fbc933d94891f5bbf36a44a631f7671255`、app子树`78e08e6e403c73f169d14e6ada4df482a4890167`、contracts子树`a93946a084f1efb0131e7c54827acd9ec361af60`与r3相同，因此复用原生MySQL/HTTP41与Android82/lint及精确JAR/APK构建证据；JAR SHA仍为`8ca81180f2fe4090050199203095e3315047a36fd56dec7aedd2f3f08ac447fb`。r7前业务基线仍为1订单/0退款/0投诉，旧r5失败会话保留，不篡改其来源或补造成功。


r7隔离Python455项全部通过（0失败/错误/跳过，195.96秒），compileall退出0。r7主Maestro退出1（174.85秒）：首任务实际返回套餐卡片并到awaiting_followup，来源修复有效；第二输入“先查下我的订单”归属调用异常，持久回执reasonCode=semantic_unavailable，保守澄清且原task焦点/版本/停点未改。当前实现没有记录该异常类别，不能据此断言具体TLS/超时根因。相同公开当前目录只读模型探测HTTP200，5.59秒，正式校验insert合法；单样本不称质量通过。另一次探测误选旧失败会话目录，单独保存在ownership-prior-directory-r7-private.json，不用于评价本轮S01。继续按同冻结版本从已失败的只读插问步骤明确新输入续验，非客户端自动重发；此前已成功的首任务证据复用。续验YAML SHA256 `3476d676d38d4f8bd1523fb61611ae77820828e966778b6fb3920a0ecbda430f`，预期仍为原r2全部后续步骤，不能把r7主流程失败改记退出0。


r7续验退出1（117.62秒）。同一冻结实现下只读订单插问成功，服务端查询真实1个团购订单；旧选择任务恢复命令committed、dispatch_count=1。实际截图仍显示paused，原生outbox证明事件16为paused/v5/gen3，事件19为active/v5/gen3；客户端只应用严格更大taskVersion，忽略同版本提交状态。该问题阻塞TL-07，已退出r7冻结补回归：同版本投影不同必须整批拒绝并只读重载，不能改为盲目后到覆盖，也不能重发恢复或业务。原始截图及ui-audit-r7-resume.json保留。


r8重新冻结：Agent树`82a5097f52daaabfb34663b1abf7b1601e8a7eca`，Phone树`6f3bc9da8d91a3b0c754de4e4fa956b3ad3790e3`。Android归并定向红测7项中指定2项断言失败（red-equal-version.log）；已补同版本差异整批只读重载，84项组合/lint/双APK隔离构建正在运行。Agent service/conversation/tests/config/database子树与r7完全相同，Phone backend/contracts亦完全相同，证明文件unchanged-service-r8.json；复用455项Python、compileall及41项MySQL/HTTP/JAR证据，真实服务仍为同实现r7，不重启或重发业务。新Android产物待构建/安装/UI复验，尚未替代或删除r2可用安装包。


r8隔离Android组合11类84项全部通过（0失败/错误/跳过）；lint 0错误、711警告，数量未增，app及androidTest构建退出0（224.27秒、90任务）。应用APK SHA256 `cbbd161b4e482e4ea57253fe45d1f285b0c4031573d92075896df4d3a436cf0e`，测试APK SHA256 `18084c0a44e01a58996bf888e1d250992ec91c64ad5b866a22d56c51978a0ada`。双包安装均Success/退出0，isolated-android-r8-result.json及install-r8.json保存精确命令/源码/固定ASR依赖摘要。当前用r8最新包重跑完整主Maestro；C/D、S24及换账号仍待补验，不勾选完成。


r8真实Maestro退出1，409.27秒，购买确认断言失败。恢复同版本状态已在真实UI显示“已恢复”，但S21只看150元以内被new_goal_invalid拒绝，购买被invalid_semantics澄清；业务仍为1订单/0退款/0投诉，无写入增量。截图step-090-assertCondition-确认.png，回执ui-audit-r8-purchase.json。只读同目录购买模型探测HTTP200/6.60秒，返回continue同时附newRequestSpan，违反正式动作契约；不放宽校验、不改金标。退出r8冻结，继续定位S21抽取原因，补回归及提示词动作字段约束后重新冻结。S21不能以进度行消失计通过。TL-07.2–5未完成，TL-08尚未开始。


## r9重新冻结和隔离结果

Agent候选树`ed128308b9bd8f07fcabdcdf490d40155a4cdcb0`，Phone候选树`619b6cba659ca842be6fb2d27501331e6a3ab3d0`。隔离Python484项0失败/错误/跳过，226.52秒，compileall退出0；日志isolated-python-r9.log/result.json/XML。新增10项原选择范围来源测试、1项活跃示例，以及因ContextSession/解释来源变化重跑的原上下文测试均计入。提示词版本task-ownership-prompt-r4，不改原13类、Schema、0.90/0.15阈值和r2金标。

Phone app子树`e0a791ad85087dc30cd1436e6c72412ecc362094`、backend子树`a8e210fbc933d94891f5bbf36a44a631f7671255`、contracts子树`a93946a084f1efb0131e7c54827acd9ec361af60`与r8逐一相等（unchanged-phone-r9.json）。复用r8 Android84/lint0错误711既有警告与精确APK、同后端MySQL/HTTP41/JAR构建证据。按照phone规范卸载自身旧app/test，重装r8同字节最新两包Success；薄荷音乐卸载提示不存在，随后pm list packages复查无该包。安装摘要install-r9.json。Agent只停止本任务8096监听PID42720，r9从精确快照PID51004启动；原Spring73952不改。

真实Maestro r9运行中，尚未判定通过。S21增加预算口径澄清后明确每份条件，不以进度行消失冒充新筛选成功；原无口径输入保留，不修改r2场景。后续S24继续验收驱动准备完成，尚未运行，也未启动代理或改变服务端口；需先记录脚本SHA及期望后实际执行。


r9主UI未通过S21：无口径输入已澄清，明确每份150元以内后模型仍输出raw=150元/start=2/end=5，漏元字符，原事实校验invalid_span正确拒绝，当前run停purpose。原任务范围已由成对来源证明保留，仍无业务写入增量。退出r9冻结，准备对同任务已知门店范围的完整每份金额以内补确定性字段解析，保留其余模型/原门槛；不修改金标、不自动修补任意模型下标。最终Maestro退出码待进程终结后追加。


r9 Maestro最终退出1，426.86秒；实际首次澄清通过，明确预算仍因invalid_span被拒绝。退出冻结后确定字段解析红测8项中指定1项失败，受影响组合40项通过；补整数/小数边界后范围组件21项通过。确定性分支仅在2.2同task已知原查询范围、当前原文完整匹配每份正数金额以内时启用，不分类业务意图、不兼容拼接或裸金额、不自动修补模型响应；仍交原解释和事实校验器。r10将冻结后重跑隔离组合与真实UI，其他TL未推进。


## r10冻结与真实验收启动

Agent树`76037b9c731eeaf1192e4d4faca74c75e8aef263`，Phone树`619b6cba659ca842be6fb2d27501331e6a3ab3d0`。Phone与r9精确树相同，r8 app/backend/contracts子树继续相同，unchanged-phone-r10.json保存复用证明；最新两包按固定SHA重新卸载/安装成功，install-r10.json。Agent从r10快照PID92752/8096运行，Spring仍73952/8086。Python495项隔离组合运行中；真实Maestro主流程运行中，不能计通过。首条查询的decision-model-preview实报TypeSafeAPITimeoutError，重模型随后成功，单独记录故障降级，不修改路由或门槛。


r10隔离Python最终495项0失败/错误/跳过，210.22秒；compileall退出0。isolated-python-r10.xml及两个result.json为实际证据。真实Maestro主链路仍运行，尚不计UI通过。S24及C/D继续验收驱动仍未启动，当前服务未切端口、未闸请求。


r10主Maestro退出1/481.73秒：S21明确预算跟进已回awaiting_followup，随后购买semantic_unavailable安全澄清（未记异常类别，原因未证实）。同配置/同目录只读直接探测HTTP200/6.51秒合法insert，不计生产成功或总体准确率。核对0交易task/1既有订单后，固定同树续验显式重新输入一次购买；生产回执54236e48-4a46-4d18-b0bd-d6fdc4f38ff5合法insert/group_buy_order/purchase，业务已受理。续验退出1/55.56秒，截图显示首页，原因是发送助手无条件back在键盘已收起时导航退出，agent_chat_input断言失败；不是购买成功或完整UI通过。退出冻结仅改驱动为hideKeyboard；已受理购买不得重发，接下来从现有停点读取后续验S05。Python495/编译结果仍有效，APK实现未变，其他未完成步骤不勾选。


r11续验前只读核对：本会话1ddd77c3-6b0c-4d54-998c-af1588ed1974的购买task fb8d7165-d3ab-45f8-a38c-9452c89a2f49为active/waiting_confirmation，run625a5625-ca03-4940-ba0a-c81bbaae4151同停点；原选择task已暂停、订单查询task终态，未重新发送购买。下一续验只切回助手并明确改成2份，从已有报价继续，不执行旧确认。r11只变Maestro键盘处理及文档，产品实现/配置/APK均无新增改动，将核子树一致后复用495/41/84及编译构建证据。


r11首轮续验退出1/58.81秒，切回助手与等待确认状态断言通过，Maestro pasteText报告No active input connection，尚未tap发送；层级中输入框enabled/focused均true，adb实际输入连接存在，初步为自动化IME切换故障，不能认定产品根因。前置SQL字段误写lifecycle_state已改实际lifecycle，属于驱动命令错误不算红测。保持r11冻结和原流程、任务及APK不变，以单独retry1输出重试一次，从同一已受理购买停点继续，不重发购买。当前仍1订单，UI完整通过数0。


r11 retry1退出1/44.96秒，未进行任何输入，截图证实前次失败后键盘已展开并遮住底部导航；首个agentAssistantTab选择器因此不存在，不是输入连接错误重复。按实况继续驱动retry2：仅把续验导航前置替换为hideKeyboard，保留全部业务动作和断言、同冻结helper/APK；流程SHA 68b1fece34e494ecb9450be4d3e6d3bc37b141a1ea98c8a8a5cf9946ce683041。产品源码无修改，原购买未重发。


r11 retry2退出1/239.62秒：键盘、粘贴、发送及发送后hideKeyboard均通过；归属回执b9c252eb-45a0-48c5-8bc7-e95bcb49c730为semantic_unavailable澄清，没有修订/新确认，最终确认断言失败。单次只读同配置修订探测实际ConnectTimeout/35.84秒（并非生产异常类型的证据）；保持原task active/waiting_confirmation、订单1。退出r11冻结，补解释器脱敏异常类别及公开任务ID日志，保持单次调用/超时/门槛/路由不变，随后重新冻结。日志缺陷不以探测猜测替代生产根因。


r12开发检查点：r11续验实际239.62秒退出1，修订未受理而安全澄清；只读同配置探测ConnectTimeout/35.84秒。补任务归属异常类别和当前公开任务ID日志，不输出原文/异常正文/凭证，不重试模型。指定日志红测1项失败；受影响组合98通过/3个本机数据库门控跳过（不得计通过），重新冻结后用原MySQL配置跑496项无跳过组合。产品其余逻辑与Android APK未变，仍从原已受理购买停点明确修订，不重发购买正文。TL-07.2–5未完成，TL-08–11未执行。


r12已冻结：Agent树8f3500ee3da8907af77b7cec8a6e1d7331a83e1a，Phone精确树84fdbc36d063d69ca3a6fa3a7de287bc0e94e637与r11相同，复用原APK/Android84/后端41证明unchanged-phone-r12.json。Agent从r12隔离快照PID70512/8096运行，Spring73952/8086不变；496项隔离组合运行中。实际续验流程SHA 14f6185e5418e5d15d64ff6642591105dedad86e950f7df9931aaca677c52d96；前置沿用同一purchase task、订单1，显式再输入未受理的改成2份，禁止重发购买。


r12 Python最终496项零失败/错误/跳过，isolated-python-r12.xml，compileall退出0；r12续验退出1/62.91秒，首个hideKeyboard后实际截图是首页，没有发送任何业务输入。证实固定设备Maestro hideKeyboard在键盘已隐藏时也会返回导航。退出冻结仅把tracked发送助手改为实际Gboard keyboard_holder可见才执行hideKeyboard；实际控件ID来自r11 retry1层级，不猜测。下一r13从已知首页切助手续验，业务来源、门槛和断言不变，r12服务与496证据仅在实施子树相同证明后复用。


r13冻结Agent 8f3500ee3da8907af77b7cec8a6e1d7331a83e1a / Phone bfe4312d14e1699a4dc6c4e9aa7b495375a9d1f3；unchanged-implementation-r13.json证明产品/测试/配置子树全部与r12相同，复用496/41/84及APK。操作顺序偏差：r12 UI进程已终结后先修改工作区Maestro助手再写退出冻结标志，未符合先退出后修改顺序；r12隔离快照及正在运行的r12服务未动，r13重新完整冻结该驱动，不把r12 UI失败计通过。r13续验流程SHA 4c87863707b2da0ab139055a75a4e798d4922f4ac02c8d688578e8180ee76352，从实际首页切助手继续原购买task，仍未创建新订单。


r13续验退出1/246.09秒，受理回执d22a92a9-3ddf-42b6-9296-69cee1c07963为revise/revise_transaction_quantity，同原交易task；随后类内contextInterpretationFailure=object_without_evidence，原run为waiting_input/phase confirmation，taskVersion4，无新增订单。固定现有代码仅匹配数量改为N份，与冻结S05改成2份表达不一致；退出冻结，先以相同购买事实测试完整改成N份，再只扩展该严格字段解析，不修补任意模型输出、不放宽ID来源。后续从实际waiting_input/业务confirmation停点明确修订。


r14开发检查点：r13实际修订归属成功，类内复制旧ID拒绝已留档。补2.2完整改成N份字段解析，旧2.1原表达不变；仅同购买确认停点/唯一原数量事实可用。真实恢复转换器会清准备并退initial，新增同代次freshActionGeneration/原等待确认/无旧准备或待核写检查后允许显式份数输入，恢复本身仍无业务执行。红测：原环境门控2错误不算红测，修正后指定不用模型断言1失败；恢复前置3项指定失败。中间测试夹具漏operation及误期望prepared空键/恢复再增版本产生断言失败，按原流程校正为购买operation保留、prepared键删除、恢复版本已推进不重复撤销；未修改r2金标。最终定向34项通过/无跳过，负例覆盖旧协议、无份数、人数、非法数量、复合命令、缺事实、多事实、代次不符、旧准备、写入不明和已建订单。将冻结r14跑524项组合与真实S05续验，TL-07仍未完成。


r14冻结Agent cf099b94179b198e37142930d98df4bf4bfa2d58 / Phone bfe4312d14e1699a4dc6c4e9aa7b495375a9d1f3（与r13相同，unchanged-phone-r14.json）。524项组合运行中；Agent隔离快照PID32476/8096，Spring73952/8086，安装r8同字节APK。续验实际停点为上次类内拒绝后active/waiting_input（Agent业务phase confirmation），流程前置读取现有聊天页进行中，不伪称仍待确认；后续S05动作/新确认/写入增量金标不变。流程SHA 9baec5081316ee743e41302413c43ee4262567da9d694dc15d9f847882312b85，同购买taskfb8d7165，仅明确修订，无重复购买。


r14隔离Python524项0失败/错误/跳过，196.55秒，compileall退出0。真实首轮修订归属调用日志已证实ConnectError/current_task=fb8d7165，未执行修订业务，等待新确认断言失败；保留首轮截图/结果。无凭据到同官方模型地址的只读连接探测：direct与当前环境127.0.0.1:7897本机代理各3次均401（预期无认证），耗时direct2.12/2.33/1.41秒，proxy1.88/1.59/1.93秒；仅表明当时TLS/HTTP通，不证明生产异常具体原因或改变路由更优。保持同冻结源码、API配置和原直连条件，retry1只显式重新发送未受理的改成2份，实际前置active/waiting_input、订单1；不重发购买，所有断言不变。


r14主续验退出1/247.63秒，retry1退出1/239.58秒，均实际归属ConnectError后澄清，没有进入数量修订。额外无凭据HTTPS诊断直连因SSLEOFError/UNEXPECTED_EOF_WHILE_READING失败一次，同版本httpx0.28.1/certifi重试401；单次诊断不能等同生产异常底层原因，但证实环境TLS不稳定。当前进程原有HTTP_PROXY/HTTPS_PROXY为本机127.0.0.1:7897，启动驱动主动移除，新增归属/消歧入口固定trust_env=False。退出冻结补MODEL_HTTP_PROXY显式可选配置：仅模型HTTP使用，默认None/单次请求/35秒不变，Spring内部入口不继承。验收仅指定用户现有本机代理，不改系统网络配置或官方端点。


r15开发检查点：新增可选MODEL_HTTP_PROXY只给归属/指代HTTP模型入口使用，默认直连且忽略通用代理；原官方端点/35秒/一次调用/完整预算请求不变，Spring工具与三层分类接口不修改。专用代理两项指定入口红测失败；最初接线组合因系统pytest临时目录权限错误及未配数据库产生1错误/2跳过，未计通过，改任务私有basetemp/正式MySQL配置后7项通过。最终隔离组合将为531项。本轮服务仅显式采用当前用户已有127.0.0.1:7897代理，不改全局网络或伪造模型结果；在线连接与S05仍待验收，TL-07.2–5未勾选。


r15冻结Agent bdc4cde3774a907ee8cd1039f0c0ceea097b3dc5 / Phone bfe4312d14e1699a4dc6c4e9aa7b495375a9d1f3，Phone实现完全相同的复用证明unchanged-phone-r15.json。531项组合运行中；模型单次HTTP显式使用现有本机代理，其他服务配置不变。续验SHA 4cc167b30600503fa277640a84ff77cafb1314c49020f11e4edeaf4188cddfba，同一任务actual active/waiting_input、订单1，仅重新显式份数修订；没有重发购买。


r15隔离Python531项0失败/错误/跳过及compileall退出0。真实续验退出1/266.06秒，公开输入回执1a7ea15a-4dca-438f-91b1-414ecc6397b9为invalid_semantics，未受理修订，不是连接错误；原始非法结构未保存，不能猜具体非法字段。同代理配置首次只读探测ConnectError/6.34秒；另一次同当前公开目录只读探测HTTP200/5.81秒，正式校验为revise/目标fb8d7165/taskVersion4/newRequestSpan null合法，不计生产或准确率通过。说明代理并不保证网络稳定，不宣称已根治TLS。保持r15冻结，retry1明确重输未受理的改成2份，订单仍1。


### r15第二次真实续验：新确认被判失效，退出冻结修复

同冻结树续验退出1，241.66秒。服务端原购买任务数量由1改为2，原事实superseded，新事实active，生成17600分新准备摘要；订单仍为1、未确认创建。设备截图`tl07/live-r15-fresh.png`在有效期内显示新数量2卡片却标为历史、按钮禁用。`maestro-r15-continuation-retry1-result.json`保留实际结果；公开目录为taskVersion5/generation1/focus5，同run最新待确认事件围栏为taskVersion4/generation1/focus5。未把模型归属成功视为端到端通过。已退出r15冻结调查，TL-07仍未完成。另发现completedReplay转换缺原事件身份，待补正式回归。诊断过程中一次同requestId完成回读返回400，未重新受理或写业务，不计通过。


### r16修复前置与组件证据

红测`canonicalSummaryAfterIdenticalSseRefreshesConfirmationEligibility`退出1，触发“规范摘要补齐必须重新发射UI状态”指定断言；正式ViewModel已认为当前卡有效，模拟正式StateFlow收集的展示仍禁用，确定私有规范摘要不参与状态相等性导致漏通知。新增只驻留内存的规范摘要身份后，ViewModel/展示投影/历史恢复组合自测退出0。Java完成回读同requestId组件红测退出1，触发“完成回读丢失原事件身份”，复制已验证顶层公开身份并递归脱敏后，整个AgentTaskInputGatewayTest退出0。两次红测均为业务断言失败，非环境错误。另按已确认C/D屏区分本进程首次POST等待与冷恢复未知结果，两者均禁止业务/重复控制；新增协调器组件覆盖提交中、失败、冷恢复，待r16隔离验证与真实UI。

端口诊断迁移：同r7冻结JAR无重置移至8087，PID41012；原本任务8086/PID73952已核对所有权后停止，8086由本任务原字节转发代理PID72056持有，SSE逐块转发。r15 Agent PID72148不变，现有r15配置未覆盖。代理仅记录公开资格字段、不记请求/凭据/工具结果；同份数重准备诊断返回COMPLETED/task_state短回复，未生成新确认，Maestro退出1/127.75秒，不计功能通过。


### r16隔离验证与新APK主链路前置

冻结Agent树fac26d8c779b53c8fbb16c9f171ead33257f406e、Phone树cdb268bad64fab875400cbedaa5bf6fb3a52ed95。Agent service/conversation/intent/dag/config/tests/database各Git子树与r15逐一相同，复用531项0失败/错误/跳过和compileall0，证明`unchanged-agent-r16.json`。Phone本轮重新运行原生MySQL/HTTP41项全部通过、package0；Android隔离86项全部通过，lint及app/test构建0/233.72秒。新app SHA256 3be0e22ad5019317e3ecd936b96ba39708668533f8861aca17d86406a01d6a89，测试包18084c0a44e01a58996bf888e1d250992ec91c64ad5b866a22d56c51978a0ada。替代双包尚未清理，待真实UI完成确认可用。Spring最新r16 JAR PID90432/8087，Agent复用r15相同实现PID72148/8096，8086原字节代理PID72056。依据Phone安装规范卸载旧app/test、核对音乐应用不存在后安装新包，从完整主流程建立新session；原已受理购买的旧session保留，不继续或确认其过期卡。


r16安装记录`install-r16.json`：旧app/test卸载Success、音乐包不存在；新双APK安装Success。主流程与补充故障/账号流程运行前固定SHA于`r16-ui-flow-manifest.json`。补充S24保持本人真实控制和过期outbox生成410，不伪造响应；C/D只截住原控制响应并停止登记Agent，最多唯一暂停POST，冷恢复和显式核查只读；账号切换仅正式登录/退出、原scope及业务计数保持。以上均为冻结预期，结果尚待运行，不提前勾选。


### r16完整UI首轮HTTP500与进程网络配置

主Maestro217.00秒退出1，尚未进入确认卡。新session5bf61b31-0242-45f8-9595-d975f7be349f无task turn；归属最终保存no_task/nonbusiness_or_unsupported。原13意图审计显示第二层6.56秒低置信度后进入原重型SDK，OpenAIConnectionError，分类总221673ms；Spring解释HTTP超时上限110秒因此先返回500。启动器移除主机代理导致旧SDK走直连，新增task-model HTTP显式代理不能覆盖旧SDK。本轮退出冻结，恢复本任务Agent进程已有主机代理127.0.0.1:7897，NO_PROXY限定本机；工具/权威客户端已核对trust_env=False，内部调用不走代理。只读SDK探测同模型/端点，单次25秒预算、max_retries0，返回合法ready JSON/3.957秒；不视为分类质量或稳定性达标。即将重新固定r17环境继续，源/模型/阈值不改。


### r17环境固定与同源完整复验启动

Agent树6179c2c6fb31c8eb2a8302dd7b63170107ee13c1、Phone树cdb268bad64fab875400cbedaa5bf6fb3a52ed95；service/conversation/intent/dag/config/tests/database及Phone android-app/backend/contracts子树均与r16相同，证明`unchanged-implementation-r17.json`，复用531/41/86及编译/lint/JAR/APK结果。仅本任务Agent进程恢复原主机模型SDK代理、NO_PROXY本机；未修改全局代理或其他任务。Spring PID90432/8087、原字节代理72056/8086、Agent新PID90324/8096。同一r16最新APK卸载旧app/test后重新安装，完整r17流程按原r2执行；此前旧scope不重发购买、不确认。真实结果待回写。


### r17主流程与连接复用诊断

主流程458.23秒退出1。首推荐/插问订单/恢复/无口径预算澄清实际通过；session e95207ad-804e-41ac-bcb5-efd4faa78743明确每份预算归属ConnectError，decision e227bf62-fee0-4ecf-8808-2e4f418a4df1安全clarify，当前选择任务waiting_input/context_reference，未受理购买、无业务写增量。重型SDK本轮分类12.571/6.466/7.488秒均成功，恢复主机代理已对该通道实际生效。连接对照仅同模型ready JSON各3次：新建HTTP客户端3/3成功1.530/1.589/1.495秒、复用客户端3/3成功1.537/0.963/0.760秒；trace证明3次新建TCP对1次共享TCP，失败未复现，不能宣称已证明连接错误由新建客户端引起或网络稳定。退出冻结，将任务模型客户端按服务生命周期复用，避免每次重新TLS握手；不改原请求/端点/预算、不增加自动重试，异常继续安全澄清，增加关闭和并发边界回归。真实UI仍待复验。


### r18服务生命周期连接池开发自测

红测5项中2项指定断言失败：缺任务模型唯一连接池、应用退出未关闭连接；证据`red-model-pool-r18.xml`，退出1。新增TaskModelTransport由新模型通道共用，首次异步调用创建唯一客户端、120秒空闲复用，应用退出幂等关闭；原请求/端点/凭据/35秒预算及每次一次网络调用保持，失败不重放，下一明确调用可以重新请求。加入并发首次调用、传输失败后显式下一次调用、重复关闭/关闭后拒绝与实际FastAPI生命周期测试。开发定向17项0失败/错误/跳过，`green-model-pool-r18.xml`/14.03秒。此优化减少重复TCP/TLS建立，不宣称已消除所有网络故障。准备固定r18并重跑全部受影响Agent组合及完整新包UI；Phone实现不变复用r16证据。


### r18隔离组合回归通过

冻结Agent树7b62a96cf656ddc453acb450872747764e55b38b；Phone树cdb268bad64fab875400cbedaa5bf6fb3a52ed95。隔离535项全部通过，0失败/错误/跳过，208.37秒，compileall退出0。证据isolated-python-r18.xml、isolated-python-r18-result.json及isolated-compile-r18-result.json；Phone源码与r16完全一致，复用41项原生后端、86项Android与lint/JAR/双APK构建，证明unchanged-phone-r18.json。下一步仅替换本任务8096 Agent为r18，保留Spring和合成数据库；重新安装同SHA最新双APK并从新会话跑原r2完整UI。TL-07仍未完成，真实UI及清理尚待验收。


r18逐屏检查A：实际截图maestro-r18/2026-10-12_121420/ag03-task-lifecycle/takeScreenshot/ag03-a-current-task.png已打开检查。真实选择套餐任务waiting_followup，当前任务条/停点/暂停、取消、列表入口均可见，消息区在其下滚动，输入和四项导航保留，无重叠或不可见核心操作。与Figma A的任务条层级、圆角、三操作结构相符；业务内容为真实套餐结果，非设计退款样例。A仅代表本屏观察，不代表余下七屏或整链路通过。


### r18真实主链路首轮失败与导航定位

Maestro463.13秒退出1，S01插问/恢复、S21澄清及每份预算跟进、S05首报价及改2份有效确认已实际通过。session b82e371d-ffe6-4e1e-9e66-4a907c39d27a购买task48d5ff18-2e92-4881-a2db-326d8be22219暂停已committed，v5/gen2；原选择task也已paused，因此UI按既定多候选规则自动显示任务列表，历史确认不在当前页面，原驱动直接断言历史卡造成失败。截图live-r18-pause-failure.png、ui-r18-pause-failure.json；订单1/退款0/投诉0，建单工具未调用。未证明旧确认仍可执行。已退出冻结：仅补驱动返回聊天查看失效卡，再从任务列表按具名购买task显式恢复，不取消原候选、不猜最近任务、不改历史禁用/恢复无业务金标。产品源码、模型/阈值及APK保持，将按当前已受理停点续验，禁止重发购买正文。


### r19导航续验冻结

r19仅主Maestro补返回聊天和按团购订单标题恢复；实现与r18同字节，证明unchanged-implementation-r19.json，复用535/41/86及编译、lint、JAR和r16双APK，服务仍为r18 Agent PID28220/8096、原Spring90432/8087及代理72056/8086。未重装/清理/重置服务。r19-ui-flow-manifest.json固定原scope购买已paused v5/gen2，续验从该停点返回聊天查看历史禁用，再显式具名恢复；不重发已受理购买、既有前半段证据仍有效。新导航不修改r2金标或原失效/新确认/业务增量断言。


r19续验首次4.45秒退出1：CLI装载阶段Invalid File Path，未操作设备或业务；忽略目录续验引用相对flows/ag03-send.yaml不存在。保留原日志/退出码，仅把续验runFlow改为同冻结快照helper绝对路径；r19-continuation-retry1-manifest.json记录两版本SHA，无金标或源码改动。该环境错误不计功能红测或通过。


r19续验retry1实际66.86秒退出1：Maestro launchApp重新启动至首页，未进入助手，截图step-004-assertCondition-请选择要继续的任务.png已打开核对。未发送任何业务或控制。retry2只补等待底部导航并显式点AI助手，再执行同一停点/历史确认/具名恢复断言；首次失败保留，不算功能通过。


r19续验阶段证据：E/F实际截图已打开检查，历史卡明确仅供查看/旧确认已失效，新卡2份176元且当前确认启用；E在两个暂停任务返回聊天场景中不显示单暂停任务条，历史卡仍可读且禁用，不能冒称与单任务示例逐像素一致。问候后、取消后台选择task后前台确认仍启用，显式点击一次后出现确认模拟支付且未点击支付。真实DB订单从1增至2，唯一新订单quantity2/total_amount176.00/status PENDING_PAYMENT，create_group_buy_order执行记录恰1；退款0/投诉0。证据ui-r19-after-purchase.json、ui-r19-new-order.json及maestro-r19-continuation-retry2截图/步骤。首次只读金额核对误读旧迁移total_cents空列导致断言失败，沿实际实体GroupBuyOrderEntity确认total_amount及金额转换后重查通过；非产品金额错误，不隐去首次检查。剩余退款停点/歧义/返回/冷恢复及补充故障尚待验收。


### r19续验retry2未知控制结果安全阻塞

实际309.02秒退出1。历史禁用、恢复后新确认、问候/后台取消保留前台确认、唯一建单已通过；退款停点/暂停/歧义澄清及G截图已发生。具名退款恢复点击后本机薄requestId3c720c8a-8453-4022-a9d2-d013332017be持续by-request404，服务器无新恢复命令，当前焦点null/退款paused v4/gen2。代理时间线未记录该POST完成，proxy-stderr最后写入11:44:51，不能把旧ConnectError当成本次根因；无法从现有日志证明具体传输异常。端侧保持未知结果只读核查，未换ID重发或清除指针。订单仍2/退款0/投诉0，建单执行恰1。证据ui-r19-resume-refund-failure.json、live-r19-resume-refund-failure.png及原CLI日志。保留该scope状态，接下来按冻结r19主流程新建合成会话完整复验；原失败不删、不计通过。新会话测试有自己的显式建单确认及计数基线，不重发本scope正文或绕过原未知请求。


### r19完整新会话超时与模型边界修复检查点

主Maestro322.74秒退出1，新scope27e33402-c10b-40d0-810f-bbabef82c186；推荐/插问/恢复通过，裸预算输入HTTP500。第三层分类12:45:25完成/15.876秒，Spring12:46:53受理前解释110秒超时，Agent尚无归属回执/业务轮次，数据库无长查询。代码定位后续ModelExtractor.interpret直接用SDKainvoke，默认装配未指定总时限或重试参数，不能将其与任务专用单次35秒HTTP入口混称。代理错误日志最后仍11:44:51，本次未新增代理异常。已退出r19冻结，准备只将2.2类内解释装配为任务有界单次传输，原2.0/2.1和三层分类不改，并给任务传输补完整调用35秒总时限；实际网络错误原因尚未证实，不宣称此修复保证在线稳定。先写指定红测后实现，重新冻结和组合/UI验收。


### r20模型边界红绿与配置证据

构造与生产相同SDK参数但使用合成无网络客户端，实测request_timeout=None/sdk_timeout=None，SDK默认max_retries2；证据sdk-default-boundary-r20.json，最初直接读取None.read的探测错误保留，不计功能测试。新增4项指定红测均失败（2.2仍走SDK、超时回退、缺装配不拒绝、完整调用缺35秒总时限），red-boundary-r20.xml/退出1/3.17秒。修复后模型传输及类内解释定向24项通过/8.04秒；随后补旧协议已挂新传输仍保持SDK的负例，将由隔离组合复验。2.2类内解释完整render请求原样发一次，缺正式装配拒绝；35秒总时限覆盖连接/等待/读体，无自动重试。原2.0/2.1、三层分类和金标不变。下一固定r20跑539项并重新UI，不称网络或TL-07已通过。


r20隔离组合201.72秒：532通过、7失败、0错误/跳过，退出1，compileall因前置失败未运行。失败均为既有test_task_selection_scope非完整预算七个负例，夹具只构造ModelExtractor(fakeModel)而没有2.2必需传输，触发指定缺装配拒绝。退出冻结，只给该合成测试显式注入一次模型传输替身，仍走原render/原校验且保留模型调用恰1及原业务预期；不放宽生产缺装配拒绝，不把失败算通过。将固定r21重新组合539及编译。


### r21冻结前检查点

r20的7项失败已保留；仅修正既有2.2合成测试的传输注入，业务预期与生产缺装配拒绝不变。r21定向45项通过、0失败/错误/跳过，11.32秒，退出0，证据green-boundary-r21.xml/log。接下来固定拟提交树，重新运行539项隔离组合与compileall，并继续真实UI；本轮主机可用内存约200MB，耗时不作为性能达标依据。TL-07.2–5不勾选，TL-08未开始。


### r21隔离验收结果

Agent拟提交树`f4733d9e33fb9394229402b59ae3bca61c5175e1`；Phone树`fae0c928fc29d7b6f76388bcf968ce4ac475eaa0`。命令`python -X utf8 .runtime/ag03-task-lifecycle/tl07/verify_r21.py agent`实际退出0，539通过/0失败/0错误/0跳过，JUnit 202.05秒；compileall退出0。证据isolated-python-r21.xml/log/result.json及isolated-compile-r21-result.json。Phone与r16仅Maestro导航有差异（unchanged-phone-r21.json），复用41项原生后端、86项Android及lint/JAR/双APK构建；同SHA已安装APK仍需真实UI复验。当前组件结论不代表TL-07完成或性能达标。

已实际查看r19续验B/G截图并对照已确认总览：恢复/取消按钮和终态不可恢复可见，多任务列表按实际数量滚动，无重叠；B实际含当前与历史条目，G通用选择列表未展示设计示例中的两行对话，需在最终视觉核对中明确记录，不能称像素一致。旧失败scope的未知requestId仍保留，未重发。


### r21真实主UI失败：自动列表遮挡返回停点

Maestro实际834.53秒退出1，S01/S21/S05/S22/S07及唯一建单已发生；在S26等待agent_task_status退款原因失败，H及冷启动末段未通过。只读目录证实退款task12b71486-78d3-4f0c-b73f-68fec99493fc已active/v7/gen5、waiting_input/reason，营业时间工具get_store_detail恰1；本scopecreate_group_buy_order恰1，总订单从2增至3，退款/投诉仍0。实际截图live-r21-return.png显示任务列表仍打开，当前退款已恢复却只显示在列表中。源码AgentTaskPanelController.render只在无焦点/多个暂停项时设listOpen=true，焦点恢复后没有关闭自动打开列表的分支；这是H展示缺失，不能用返回键绕过金标。退出冻结后修复自动/手动列表来源，焦点恢复关闭自动列表、手动目录不被后台状态更新强关；不重发已建单/支付/退款，不改r2标准。539/compileall证据保留，Android新增修改将重新隔离构建及真实UI复验。


### r22展示修复开发检查点

AgentTaskPanelController区分自动歧义列表和手动目录；权威当前任务恢复后关闭自动列表，手动查看不被后台更新强关，停用/返回清来源标志。Maestro新增手动目录中问候后仍显示列表的断言，H原返回停点金标不变。依据项目UI不采用TDD约束，开发编译compileDebugKotlin实际退出0/42秒（dev-compile-panel-r22.log），随后冻结并隔离运行原86项策略/历史/确认单测、lint和新双APK构建，真实主流程及补充场景重新验收。Agent/后端实现未变，将沿Git子树核对后复用r21的539/compileall及r16的41/package；不复用旧APK的受影响UI结论。TL-07未完成。


### r22隔离构建与安装结果

Phone拟提交树`9e8afff84fc82720006422e84df8d0a257bb75fb`，Android86项全部通过，0失败/错误/跳过；lintDebug、assembleDebug和assembleDebugAndroidTest实际退出0，190.04秒/90任务。命令及资产摘要见isolated-android-r22-result.json，原日志isolated-android-r22.log。新应用SHA256 `786a481355b98296a910c6dc4e0afc0b90e392c194900e74a104589f2031379b`，测试包`18084c0a44e01a58996bf888e1d250992ec91c64ad5b866a22d56c51978a0ada`。install-r22.json证实旧app/test卸载、音乐应用不存在、新双包安装成功。Agent树`a0e27b949deba1ddea5cba238ebc9eb0b59c0677`与r21仅文档差异，后端子树与r16完全一致，unchanged-services-r22.json核对复用539/compileall及41/package，并继续使用本任务Agent58540/8096、Spring90432/8087。真实主UI已启动，新会话基线订单3/退款0/投诉0；全部UI及APK清理未完成，不能勾选TL-07。


### r22首轮在线慢分类失败，展示修复尚未实证

Maestro196.61秒退出1，首个查询显示暂时无法完成请求，step-033-assertCondition截图已查看；scope f69ae7fa-b970-4f4a-8928-ce362185c774无task/command/tool，订单仍3/退款0/投诉0。代理真实task-inputs返回500。原三层日志：13:38:13开始分类、13:38:17进入重型、13:40:55返回合法deal_recommendation、总162381ms，超过Spring受理前解释110秒等待；不能把失败算H修复通过。保持冻结实现、模板/阈值及重试策略不变，另建新合成会话同版本retry1完整UI，保留本次失败日志/截图/scope；不向该未受理scope重发控制或业务写入。r21服务端只读审计已另行核实预算15000/数量2纠正来源完整、订单8e5a38e4-74ad-4402-aeb5-571a22e647d0为2份176.00/PENDING_PAYMENT，main-service-audit-r21-result.json明确ui_passed=false。审计首版误在Agent执行子句账本查完整返回原文，断言失败已保留；沿Gateway/MessageWriter核对后改查Spring权威历史，原完整原句恰1，未修改产品或金标。


### r22 retry1等待竞态及r23续验前置

retry1实际242.44秒退出1，S01查询/插问/具名恢复已完成；S21裸预算即时assertVisible早于模型预检响应，失败截图仍是上一轮订单卡。服务端scope6bd1d555-1e5b-4651-8540-66e653487bee/epocheb7549a8-080e-4bd0-8bab-68b2f260209b，选择taskdc176639-102b-4312-95e2-587d9678f193已waiting_input/context_reference，无业务增量。后续实际截图live-r22-retry1-budget-after.png已显示原金标“部分限制的口径、范围或纠正对象不明确，请补充；预算请说明人均、总价或每份。”，不是改变预期文案。业务进度卡在归属预检期间尚未出现，因此等待它不存在不能证明HTTP完成。退出冻结仅把S21同文案即时断言改为180秒有界等待，S26增加新门店详情卡实际呈现的等待，防止旧退款状态冒充返回。Agent/后端/Android产品实现不变，r23核对复用539/41/86及r22 APK，真实UI从当前已受理澄清停点续验每份150元以内及后续S05/S22/S07/S26/S16，不重发此前查询/裸预算或已建订单。S24继续验收直接连接已经历真实410的聊天进程，不用launchApp冷启清掉旧游标；金标保持真实410后核查及只读重载。TL-07仍未完成。

### r23 同一产品续验与真实 410 结果

固定 Agent 树 `7f14b188267f7eeb485c2ac130819fb9bc506815`、Phone 树 `6b5574c10b9359eb58525fec156d1bec3b7ea6bf`。相对 r22 只改验收等待，Android 产品仍为 r22 已安装 SHA；unchanged-android-r23.json、unchanged-services-r23.json 核对复用 539/41/86 与隔离构建。命令 `python -X utf8 .runtime/ag03-task-lifecycle/tl07/run_r23_continuation.py` 实际退出 0/494.38 秒：从已受理的裸预算澄清停点续验，每份预算、数量纠正、历史禁用、新确认、手动目录不被问候关闭、多任务澄清、具名恢复、营业时间插问返回及冷启动通过。前段 S01 使用同一 r22 APK 的 retry1 真实证据；这是组合证据，不把原完整主流程退出 1 改称退出 0。

`audit_main_r23.py` 实际退出 0，main-audit-r23-result.json：当前退款 reason 停点、预算 15000 分、数量 2 纠正及来源完整；完整插问原文在 Spring 权威历史恰一次；本 scope 建单工具恰一次，唯一订单 2 份/176.00/PENDING_PAYMENT，无支付、退款或投诉执行。

命令 `python -X utf8 .runtime/ag03-task-lifecycle/tl07/run_s24_r22.py 6bd1d555-1e5b-4651-8540-66e653487bee` 实际退出 0/35.43 秒。只裁剪本合成 scope 已备份的过期 outbox，真实 Spring 返回 410；Android 保持核查和禁用业务控制，权威目录只读重载后恢复退款原因停点。业务及工具计数未变，证据 s24-r22-result.json、原代理公开时间线、maestro-s24-r22 两张截图。实际已打开检查 gap-blocked 和 H 返回截图，状态、按钮及聊天区域无重叠；H 恢复原退款原因且保留真实门店查询结果。

最终视觉核对发现 F 新确认仍沿用纵向文字按钮，G 歧义候选仍出现取消操作，与已确认 Figma 结构不符；作为阻塞保留，待 C/D 故障及换号场景完成后退出冻结修复，不计 TL-07 完成。

### r23 C/D 与环境中断记录

`run_pending_r22.py 6bd1d555-1e5b-4651-8540-66e653487bee` 实际退出 0/82.66 秒。停止前同时核对本任务 Agent PID/8096 所有者，仅停止该服务；真实暂停 POST 响应闸住后 C 显示交接中/处理中禁用，应用重启按原 requestId 查询，D 显示需要核查/重新核查。新命令恰 1，prepared/needs_attention，自动派发次数有界，业务及工具计数不变；显式重查只查同命令。证据 pending-r22-result.json、maestro-pending-r22 实际截图/步骤，已逐张打开 C/D 检查。故障期间聊天历史联网恢复提示与状态栏同时可见，未遮挡按钮。

Agent 同版本启动器退出 0，但不把进程已启动当作命令已提交。后续 `check_pending_settled_r23.py` 只读核查仍 prepared/reconcile_limit，计数未变；Agent 权威原命令查 404。测试刻意在 Agent 不可用时创建该命令，因此没有已执行事实，仍保持未知/只读，不换 ID 或补发 apply。此状态作为故障场景保留。

继续时发现任务 MySQL/双服务/代理/模拟器均已停止，记录为环境中断，未把既有记录修改为失败或重放业务。`resume_environment_r23.py` 复用原 MySQL 数据目录、r16 JAR/r21 Agent 配置、原模拟器数据，历史日志先复制，种子/夹具关闭；只启动空闲端口，不停止其他任务。恢复证据 environment-resume-20261012-150831.json；随后实际确认数据库仍有原会话、服务启动完成及 emulator-5560 boot_completed=1。原未知命令及所有业务计数保留；将继续真实退出/换号验收。

### r23 换号首轮失败及复验

首轮 `run_account_switch_r22.py` 退出 1/89.96 秒，真实登录 400；驱动把凭据放在没有 MAESTRO_ 前缀的进程变量，Maestro 未取得合成账号。只读界面探测 account-binding-r23.json 证明登录页字段与夹具不相等（不保存/输出字段值）。[Maestro 官方参数文档](https://docs.maestro.dev/maestro-flows/flow-control-and-logic/parameters-and-constants)说明 CLI 只自动导入 MAESTRO_ 前缀。没有把凭据写入命令行或 YAML。修正忽略目录驱动的变量前缀，从失败后的真实登录页先恢复原合成账号，再完整退出、另一账号登录、冷启动、退出、原账号重新登录；不 clearState，不改产品或原断言。

`run_account_switch_r23_retry1.py 6bd1d555-1e5b-4651-8540-66e653487bee` 实际退出 0/129.90 秒；两账号新认证范围均无旧任务、可执行旧确认或恢复按钮，聊天输入正常。原服务器 scope 的目录、命令和业务/工具计数前后完全相等，包括原 prepared 未知命令；没有为换号伪造提交或补发 apply。证据 account-switch-r23-retry1-result.json、maestro-account-switch-r23-retry1 三张实际截图。r23 本轮功能与故障续验通过，但 F/G 结构差异仍阻塞；退出冻结进行展示修复，修复后的 APK 及受影响 UI 必须重新验收。

### r24 冻结与构建前置

Agent拟提交树 `c0c9f3c7923fa82f01fcc10a9e527099e72f4c06`，Phone树 `c19c2c6af4920a08f2d30e6ccabf01274cc6f8b5`。展示修复开发编译首次因缺ANDROID_HOME退出1/19秒，未编译源码；补固定SDK后退出0/43秒/19任务，首次失败与复验日志分别dev-compile-visual-r24.log、dev-compile-visual-r24-retry1.log。r24源码/配置/规格/计划已固定，正从精确隔离快照验证Android86/lint/双APK。

Agent与r21仅文档差异，后端与r16子树完全相同，限定复用539/compileall及41/package，证据unchanged-services-r24.json。环境恢复启动器沿用历史Spring PID，第一次复用清单含旧90432；保留unchanged-services-r24-first-stale-pid.json，随后只读核对端口8096/8087所有者并修正清单元数据为Agent46788/Spring47428，没有重启或改服务。实际服务仍r21 Agent/r16 JAR/原合成库，原未知命令保留。进度、实验和验收报告已同步项目共享，TL-07仍未完成。

### r24 隔离Android通过与实际安装

`python -X utf8 .runtime/ag03-task-lifecycle/tl07/verify_android_r24.py` 实际退出0/196.77秒，90项Gradle任务，定向组合86测试/0失败/0错误/0跳过；lintDebug、assembleDebug、assembleDebugAndroidTest通过。固定ASR依赖从r2已验证快照复制并核SHA，未复制旧class/APK，不纳入源码提交。证据isolated-android-r24-result.json/log。新app SHA256 `c7662489fb234e8d17a2dc0a7357569e6d50d735a38151a99b3383aaa011aed8`，238454559字节；测试包SHA `18084c0a44e01a58996bf888e1d250992ec91c64ad5b866a22d56c51978a0ada`，554067字节。install-r24.json核对旧app/test卸载、音乐应用不存在，新双包真实安装成功。

最新APK完整主Maestro已启动，命令 `python -X utf8 .runtime/ag03-task-lifecycle/tl07/run_maestro_r24.py r24`，从全新合成认证范围实际执行原S01/S05/S07/S16/S21/S22/S26及新增G无取消断言，不拼接旧APK通过截图；新scope8d6ad835-f240-4af3-9e73-6a9ee738bc28，起点订单4/退款0/投诉0。完整UI与清理尚未完成，不将构建通过当TL-07完成。

### r24 首轮真实UI网络失败，未到达F/G

主流程实际退出1/248.43秒，首条查询的归属模型ConnectError；最新截图live-r24-current.png和CLI指定失败step-036-assertCondition-当前任务.png显示安全澄清，没有当前任务条。原scope8d6ad835-f240-4af3-9e73-6a9ee738bc28目录空、命令0、工具0，订单仍4/退款0/投诉0；未到达F/G，不算展示修复通过。首次失败保留。

只读连接诊断 `probe_connection_r24.py` 对官方端点、同模型、相同ready JSON、temperature0/max_tokens16，现有本机代理与直连各一次，分别HTTP200/合法JSON/2.111秒、HTTP200/合法JSON/2.994秒；connection-probe-r24.json保留脱敏连接事件。两次不能证明稳定性或原异常根因，不据此切换部署路径，不自动重试生产模型。冻结代码/模型/配置/APK均保持；另建新合成scope运行完整retry1，不重发原scope请求、不改原UI金标，继续保留所有首次失败。


### r24 retry1：恢复后归属校验拒绝及固定停点续验

完整主流程实际退出1/527.15秒。S01/S21、首次改为2份、暂停/旧确认禁用及具名恢复已完成；恢复后再次明确“改成2份”的归属回执为invalid_semantics，安全澄清，未形成新确认，不计F通过。失败scope为f31eca65-f187-479d-8c49-8eba0a4ccbce，购买task1f6612c5-8f66-4f12-8401-3d67bd5b22d4，active/v6/gen3/waiting_confirmation；总订单4、退款0、投诉0，本scope无建单。证据maestro-r24-retry1-result.json、diagnosis-r24-retry1.json、live-r24-retry1-confirmation.png；实际E截图已逐屏查看，历史按钮不可执行。

同版本/目录/模型/代理单次只读探测probe_revise_r24.py实际HTTP200/6.20秒，返回合法revise及完整Unicode区间[0,4)，不调用受理/控制/业务。该探测不能证明原非法响应的具体字段，也不能计作生产成功、稳定性或质量通过；不据此放宽校验、自动重试或更改提示词。原失败保留。

续验从现有历史确认停点再次通过UI明确输入份数，仅截取冻结主流程相同后缀；不重发购买、不点击旧确认。驱动/来源/停点固定于continuation-r24-manifest.json，命令python -X utf8 .runtime/ag03-task-lifecycle/tl07/run_r24_continuation.py。结果待实际执行；即使成功也只能与前段构成组合证据，完整主流程527.15秒退出1仍保留，模型质量须TL-09新留出另验。


### r24最新APK组合UI与真实410复验

固定停点续验实际退出0/222.20秒，原完整流程退出1/527.15秒仍保留。范围为F新确认、S22问候/后台取消不撤前台确认、唯一显式确认建单、G具名歧义选择、S26插问返回、S16进程冷启动。只读核对命令audit_main_r24_continuation.py退出0：本scopecreate_group_buy_order恰1，订单1d3d1feb-5cbb-4439-83d9-0102e6b651e6为2份/176.00/PENDING_PAYMENT，总订单由4增至5；pay_mock_order/request_refund/投诉执行0。套餐读取2/订单读取1/门店读取1，退款任务2a772f19-f518-41c6-9ba2-0e91e3d4e5ed返回active/v7/gen5/waiting_input/reason。预算15000分、数量2及纠正/来源完整性断言通过，完整插问及返回原句在Spring历史恰1条。

同一主Agent实际查看r24截图并与已确认Figma总览逐屏核对：A固定停点及普通套餐卡无结构回归；B显示暂停、当前与终态，终态无恢复；E原确认摘要可读且按钮禁用；F新摘要下独立48dp横向主次按钮，实际金额2份176元；G只列两项暂停候选，展示实际“继续那个”，具名恢复且取消不可见；H显示退款原因停点与实际门店卡，原插问完整可见。业务内容使用服务返回的合成对象，未以设计示例兜底。长历史通过滚动展示，截图不要求全部历史同时可见。

真实410：run_s24_r24.py f31eca65-f187-479d-8c49-8eba0a4ccbce退出0/17.91秒，最新APK持有的旧游标由真实Spring返回410；D先仅允许重新核查，释放权威目录GET后回退款原因停点，业务/工具计数完全不变。事件备份s24-expired-outbox-backup-r24.json没有覆盖历史备份，故障闸门finally释放。两张实际截图位于maestro-s24-r24/2026-10-12_154204/ag03-s24-r24/takeScreenshot，gap-blocked已查看核对；恢复断言由真实流程核对。交接中断与换号补充验收仍在执行，TL-07不勾选完成。


### r24交接、未知请求冷恢复和账号边界

run_pending_r24.py f31eca65-f187-479d-8c49-8eba0a4ccbce实际退出0/47.85秒；停止前核对Agent端口8096与本任务PID，Spring47428/8087保持。唯一暂停POST、原requestId冷查询、needs_attention只读重查与无第二POST断言通过，工具/业务计数相同；C/D实际截图已逐屏核对，处理中禁用、待核查仅重查。原命令prepared/needs_attention仍保留，不伪造提交、不换ID重放。最后同版本Agent恢复退出0，PID37220；refresh_after_pending_r24.py核对实际端口并更新启动元数据，历史证据不覆盖。

run_account_switch_r24.py同scope实际退出0/87.96秒。真实退出→另一合成账号→进程冷启动→退出→原账号重新登录，未清应用数据，凭据仅用MAESTRO_环境。另一账号和原账号新认证均无旧任务/有效确认，原scope完整目录/命令/工具/业务快照before==after。证据account-switch-r24-result.json及maestro-account-switch-r24截图；三屏实际查看记录按图片核对。此结果只证明认证隔离，原未知控制仍按服务端原事实保存。

r24八屏及所列功能/故障组合已核对；主流程527.15秒失败保留，续验222.20秒成功构成组合证据，未称完整主流程一次成功。未测帧率/最终固定条件性能，TL-09留出质量及TL-10性能另验。退出冻结后仅修正Android薄指针类说明遗漏控制请求ID的问题，不改变行为；r25须精确隔离构建并核对产物后才可提交和勾选TL-07。


### r25新增阻塞：空会话轮询误显示任务交接

逐屏查看r24换号截图发现other-account-empty在新账号欢迎页短暂出现“任务交接中”，目录无旧任务/确认，原隔离断言通过但该展示不能接受。根因是AgentTaskSession.refresh对!established每次先loading=true，即使上次404已核实为空；面板又把独立loading当成交接显示。r24已退出冻结，r25未冻结，故在开发阶段最小修复，未改验收标准。

新增非UI协调器测试knownEmptyScopePollKeepsReadyWhileDirectoryReadIsInFlight，暂停第二次目录读取并检查在途状态。首次实际8测试/1指定断言失败、退出1/33秒，错误“已核实空会话的后台读取不能伪装任务交接”，不是命令或环境错误；red-empty-poll-r25.log。修复后定向16测试0失败/错误/跳过、退出0/27秒（green-empty-poll-r25.log/result.json）。只有初次恢复/证据失效才设loading；真实未知指针、已建立会话404仍锁定。面板仅实际当前/暂停任务、状态提示、未知或在途控制可见，普通首次只读加载不造任务卡。

r25须重新隔离运行87项Android组合/lint/双APK构建，安装新包后重跑账号切换并持续检查空页轮询期间无任务面板。A–H已有r24证据只可按不受影响分支限定复用，不能把r24空会话截图写成修复后通过。Agent/后端产品未改，539/41及编译证据按Git子树核验；TL-07仍不勾选完成。


### TL-07最终按步骤验收：r25候选

源码：Agent `d4c8dcf95b004c92e159bd44d02485f23c52d264`，Phone `2317f62a41210be8ab2e230f275aaa63785bf697`；规格/计划及全部冻结文件SHA逐项复核未变化。r25隔离Android实际87项0失败/错误/跳过，lint错误0、双APK构建退出0/121.45秒。首次驱动在freeze-r25.json生成前执行，退出1/FileNotFoundError，未进入Gradle，保存verify-android-r25-first-freeze-not-ready.log；等待冻结完成后同命令重跑通过，不当红测。Agent实现与r21相同，539/compileall退出0按Git差异仅docs复用；Spring子树与r16相同，原生MySQL/HTTP41/package退出0限定复用。

新APK应用SHA `576d4807c81204a08a16177e7a51bc5350a236fcdbf63f16f7e537a37d79b1d0`，测试包SHA `18084c0a44e01a58996bf888e1d250992ec91c64ad5b866a22d56c51978a0ada`；安装命令为install_r25.py，按r2计划TL-07.4保留数据更新，用于真实认证边界续验。run_account_switch_r25.py实际退出0/174.50秒，另号/原号各8次连续键盘交互及后台轮询期间无任务面板或有效确认；真实代理时间线检测到2个新空scope、各至少26次404目录回包，未发送业务输入，原scope before==after。三张新APK截图均亲自查看，无旧任务、旧确认或假交接。定向修复保持未知指针、真实任务、提交及needs_attention围栏；r24 A–H、410、C/D有效分支所依赖的确认Holder/XML/策略及已存在目录条件未改，复用理由与四文件差异保存在安全汇总。

单主Agent代码审阅覆盖本任务双仓增量及实际引用：Android构建开关→应用装配→认证HTTP→任务会话/水位归并→ViewModel资格→渲染/XML/资源；Spring本人epoch私有查询/按requestId回读/完整历史关联及HTTP/1.1正文；Agent持久来源清单/同task投影/确定字段修订/预算和有界单次模型传输。未调用验收Agent。发现并修正薄指针说明遗漏requestId及空会话假交接，后者真实红测/16项定向/87项隔离/新APK复验均通过。旧13类配置、decisionNode.py/routerNode.py及17工具集合未改；恢复/读取/澄清不生成授权，旧确认/未知写入不自动重放；真实服务/数据库证据与组件替身明确分开。未发现本Task仍需修复的阻塞项，后续并发/留出/性能不能由此审阅替代。

APK实际清理：cleanup_apks_r25.ps1删除42份，结束复查又定位1份安装期间生成的最新APK全字节重复临时副本，cleanup_apks_r25_tail.ps1再删除1份；合计43份/6209234545字节。删除前核对绝对解析路径、包名、用途、SHA256及独占打开；C:/fdz-build目录联接最终实体为D:/project/phone-agent/.worktrees/fandazi-ai，最初只读清单检查因未纳入已知联接实体而拒绝，未删除；修正范围核对后才清理。保留最新应用/测试包各1份，日志/截图/源码未删，跳过候选0。最终全范围复查174份，其中本任务构建APK仅2份、其余172份临时包归属/替代关系未能确认；系统临时目录93处权限扫描错误保留原因，未声称全机旧包清空。磁盘前后值、全部删除摘要及安全范围见汇总JSON和私有完整记录，实际文件逐一确认不存在。

五维结论：需求符合性—TL-07.1–4规定界面/私有恢复/有效及历史确认已按步骤核对；代码质量—本Task阻塞项修复并复验，未改金标；实际运行—r24组合续验/真实410/C-D/换号及r25受影响持续空页/换号均退出0，原527.15秒完整主流程失败保留；源码可构建性—精确隔离87/lint/双APK通过，未变化Agent539/后端41及编译/package限定复用；适用性能—功能耗时只记录，不宣称TL-10或帧率达标。instrumentation仅编译未执行。TL-07.5尚需本报告后的精确提交与勾选回写，TL-08–11未完成，未合入master。


Phone精确提交：`8898bbba3d2e4cb55f9ac0a6f9cbb7728839b512`，提交tree与r25冻结Phone树完全相等；未合入master。Agent拟提交源码树与r25相同，另追加本验收报告及安全汇总，提交号将在提交后回写。


### TL-07.5 精确提交与闭合回写

Agent精确提交 `cdfbdbfd5ffd92261b302fc90d5258293ec6ce54`（tree `95fe9f963bf02957624d1fd3098a0f51334abc1c`）；Phone精确提交 `8898bbba3d2e4cb55f9ac0a6f9cbb7728839b512`（tree `2317f62a41210be8ab2e230f275aaa63785bf697`）。Phone树与r25冻结完全一致，Agent相对冻结只追加验收报告和安全汇总，产品源码/配置未变；隔离构建和真实运行证据按上述范围有效。两仓提交后工作区干净，master仍为原登记基线，未合入。TL-07.1–5所需证据已齐全，现退出验收并回写计划；TL-08–11及最终在线质量/性能仍待执行。
