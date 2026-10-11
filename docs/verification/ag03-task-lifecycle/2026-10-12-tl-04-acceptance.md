# AG03 TL-04 按步骤验收报告

主Agent按r2规格顺序开发、测试及冻结验收，未改验收阈值。前置Agent `401238feb1204cecece61429768542bab5ea2c9d`、Phone `e43ba41437d01e49fc9551e972b2dbc9228ab033`。精确候选Phone树 `6269a5e16fdcf046c1098b3e93b371b7bddb151f`、Agent树 `f8d335355290fe03048e139aa278089ee03567d0`；文件哈希、实际命令/退出码及规格哈希见[冻结记录](tl04-freeze.json)。双仓master不变，共享其他dirty排除。

| 步骤 | 实际验收动作及结果 | 结论 |
|---|---|---|
| TL-04.1 | 指定红测：旧v1在2.2会话仍成功，新v2门禁缺失返回401，receipt/支付重准备缺路由404；分别按目标断言失败。其后旧task/focus/generation、旧grant入口、购买确认串支付、正常确认恰一次、恢复新准备、原支付重准备测试通过 | 通过 |
| TL-04.2 | 业务栅栏/本轮确认/按task代次grant、领域写、执行记录同事务；暂停控制撤销相关grant，后台取消不影响前台，短回复不延长授权。唯一17工具dispatch复用，旧协议9项回归通过 | 通过 |
| TL-04.3 | 实际内部HTTP JWT/epoch/原task-run-turn-key核验；已提交只返回固定资源ID及状态，unknown不重执。原支付停点重复同请求读同grant，拒换订单/过期/已支付；30次共享准备限流且回读不占配额 | 通过 |
| TL-04.4 | 精确隔离Python91、H2 84、真实MySQL63，均0失败/错误/skip；compileall/package退出0。MySQL两个独立连接竞争控制先提交/业务先提交，分别旧写拒绝或恰一订单一执行，无死锁；旧页面先锁订单的授权入口反转防护通过 | 通过 |
| TL-04.5 | 本报告先写后精确提交、计划勾选及共享回读；工具HTTP接收和唯一业务执行分开核对，未把重复请求当重复订单 | 通过；提交号见闭合记录 |

## 行为、锁与执行证据

新内部工具2.0传输必须提供完整TaskFence，本人会话/epoch/task/run/turn/trace及taskVersion/focusVersion/executionGeneration全部与持久许可一致。旧栅栏先拒绝再看缓存，旧执行事实另走只读receipt。新task grant绑定task及代次，无可信上下文的旧领域入口也拒绝；金额/动作/资源/版本/期限继续由唯一领域路径复核。新模型工具仍17项，支付重准备及receipt均为内部管理端点。

控制先提交竞争：父事务持有session锁并保存prepared，另一连接工具等待；提交后旧栅栏拒绝，订单与原执行键计数0。业务先提交竞争：真实创建订单与执行记录提交后控制取得同session锁预备，订单与原执行键各1；旧请求再发拒绝，receipt仍能读取原订单。两组均由测试执行SELECT CONNECTION_ID核对不同真实MySQL连接，不以mock锁或H2代替此结论。控制HTTP不在这些锁事务中调用。

正常购买显式确认只生成一个订单，重复同键返回同结果；支付需新的本轮确认，不能直接用购买确认继续支付。暂停后恢复quote actionVersion先换新，旧准备键拒绝；只撤销相关task未消费grant。内部支付重准备锁原订单核验PENDING_PAYMENT和业务期限，只签新grant，建单/支付数量不增加。已支付/过期/换目标和限流均拒绝且不签grant。

HTTP审计允许重复接收，唯一执行事实以agent_tool_executions原键及真实订单计数为准；回查原事实不消费授权、不新增执行记录。实际Spring HTTP测试使用MockMvc真实安全链/数据库；控制安全ACK为明确本地替身，真实Agent收件箱/跨库故障仍待TL-05/08，不称本Task完成真实模型或UI链路。

## 首次失败与修复记录

`red-fence-http.log`两个指定断言失败为旧v1成功及新v2返回401；`red-receipt-http.log`、`red-payment-reprepare.log`为指定404断言，随后分别修复实现。`selftest-h2-1.log`保留一次测试驱动错误：捕获内层拒绝后外层事务rollback-only仍尝试提交，改为在根事务外断言拒绝；未修改产品拒绝行为。

该首次广泛尝试另含历史AgentToolAuthorizationTest15/AgentToolFieldBoundaryTest3因未启用的旧外卖automation/AgentToolService组件缺失报错。当前基线FandaziApplication本来排除这些组件，未擅自恢复旧8工具路径；18项记录为基线不适用/未通过，不冒称通过。最终覆盖当前17工具的InternalV1ToolIntegrationTest9实际通过；最终全量TL-11仍须显式处理基线测试适用范围，不以本Task定向通过代替全量。

真实MySQL初次定向17项均通过，但驱动匹配中文stdout因Windows编码失败，保留`selftest-mysql-driver-failure.json`；按JUnit用例名与Database version 8.0.45重新核验，未把驱动失败算成产品失败或删记录。随后增加边界测试并在最终精确快照重跑MySQL63项，包括新24＋控制21＋目录18。H2另加原来源/上下文12及当前旧工具9，总84。初次驱动继承TL-03占位business_delta=0不适用购买测试，原JSON保留，冻结记录已删除该非测量字段并改按例计数说明，不声称所有测试总业务增量0。

V2026101201/02已应用，不修改字节；本Task追加V2026101203，实际H2/MySQL迁移并ddl validate通过。源码变化仅28个明确Phone文件与计划检查点，无实验分类/原17工具payload变更。

## 五维结论与限制

- 需求符合性：工具栅栏/确认撤销/只读receipt及原订单支付重准备在本Task范围通过。
- 代码质量：完整持久身份与同库原子事务，旧页面先于领域锁识别task grant防锁序反转；领域与审计隔离，中文注释及安全错误；私有grant未入公开receipt/审计。
- 实际运行：Python91/H2 84/MySQL63均通过；双连接竞争实际通过；本TaskHTTP接收与唯一业务数量分别断言。
- 源码可构建性：不修改开发区的精确隔离compileall/package退出0，JAR SHA256 `dd69d65b4ce131d837c9ac61a915694e20be0fbf49945b67280c1d04a9097fd6`。
- 性能：未测，TL-10再按固定条件测量，不称达标。

证据根 `C:/Users/caid0/.codex/worktrees/ag03-task-lifecycle/-Demo-master/.runtime/ag03-task-lifecycle/tl04`，isolated-r2-python/h2/mysql/compile/spring-package.log和冻结记录。真实MySQL仅本任务13326/schema fandazi_ag03_r2，凭证只传环境未入命令/提交。未构建APK，无本轮APK清理项。下一步TL-05，2.2生产默认关闭，合入master前另问。

## 精确提交闭合

Phone `f37e9832f1af9eccace4d43843bcbd96e20ccd1f`；Agent `f520b30d3251ede17c940692015d003a531e5487`。后续只回写状态及提交号，构建源码不变。
