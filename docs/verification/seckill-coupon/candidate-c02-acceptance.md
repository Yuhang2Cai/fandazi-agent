# 秒杀候选 C02 按步骤验收报告

2026-10-29。状态：后端隔离复验通过；Android布局测量失败，退出本候选修复，尚不能勾选全部完成。承接[C01报告](candidate-c01-acceptance.md)，由同一主Agent完成。七项批准规格/设计摘要保持不变，不含商家端。

## 身份与变化

快照`D:/project/phone-agent/.runtime/seckill-c02/manifest.json`记录Phone2407项、Agent1376项完整输入。Phone摘要`8dfa2e0d49a669e8a7f405e0963af315b4ef40d3114b9cd75776c71a218fda76`；Agent摘要`6a7cd9022ccf7ea700fac2af97b05ed3a2f3d3e6c138b42ae1193b9eaa93a77a`。构建依赖、工具及参数另存`validation-config.json`。当前HEAD仍为Phone`afa44da6826c07b33a06ece4d3797082904aaa23`、Agent`74dd3915aa59d0d9ef795e988ae92c5808fa395c`，未提交。

C01之后修改：Android导航、关闭、数量和栏目触达至少48dp、数量禁用文字色、实际布局测量测试；后端GroupBuyingSchemaTest补齐合法套餐和券起日断言，五个秒杀测试文件仅补中文注释；报告文档。后端生产源码与配置未变。

## 证据选择

| 步骤/场景 | 新运行/复用/待运行 | 输入、环境、实际结果与证据 | 适用边界 |
|---|---|---|---|
| SK05.3后端全量 | C01新运行后限定复用 | `seckill-c01/backend-isolated-fresh-forks.log`退出1，116类527项，5失败/1错误/15跳过；每类独立JVM768MiB、单并发，全部XML更新时间在本轮开始后。`backend-fresh-summary.json`保留逐类结果。 | 5例Python占位入口失败及1例空套餐夹具失败，不能写原全量通过。 |
| SK05.3受影响复验 | C02新运行 | `mvn -B -DargLine="-Xmx768m -Dspring.test.context.cache.maxSize=2" -DforkCount=1 -DreuseForks=false -DcatalogPython=C:/Users/caid0/anaconda3/python.exe -Dtest=GroupBuyingSchemaTest,CatalogImageMappingTest,SeckillExpiryTest,SeckillHttpBoundaryTest,SeckillOrderTest,SeckillQuoteTest package`退出0；40通过，0失败/错误/跳过。日志`backend-isolated-targeted.log`。 | 首次6个失败全部在这40项内复验通过；其余源码和测试未变，复用472项原通过证据，形成512项通过、15项单列跳过的证据集合，不冒称一次全量零失败。 |
| SK05.3精确后端构建 | C02新运行 | 同次package成功；JAR `e34a8748d47ae3e1225382b7c47dcb5b14ff42f19820197108f8246a1b37dce8`。`backend-targeted-summary.json`逐一比对既有ff9125b1的485个运行类/资源/依赖条目，差异0。 | 字节一致性支持限定复用之前真实接口、MySQL、模型、900请求和进程故障证据；新JAR运行冒烟待完成。 |
| 真实MySQL条件测试 | 限定复用/单列 | 全量跳过AgentSessionCreationMysqlTest6项、秒杀积压1/备份1/并发5/冒烟1/夹具1，共15项。秒杀真实库的原实测见C01及开发记录。 | 不将跳过当通过；Agent旧会话MySQL项非本次秒杀修改入口，保留未运行事实。 |
| SK03.5 Agent94 | 限定复用 | C01隔离Agent94通过；C02Agent仅报告内容变化，业务/契约/测试依赖未改变。 | 正式复用清单仍需逐文件核对；不代替未运行的其他协议组合。 |
| SK04触达、C33与C35 Android | 待验证 | C02隔离目录已启动SeckillLayoutTest，之后依次执行适用全量、lint、APK/测试包和现有模拟器Maestro。 | 旧APK不证明新的布局触达通过。 |
| SK05.2 C34真机 | 待资源交接 | 真机仍由另一任务使用，未接管或安装；模拟器只承担功能验收。 | 20轮开抢及至少100帧门槛未测，不声明通过。 |

## 当前结论

后端精确隔离构建和40项复验通过，未变生产条目与既有运行产物完全一致。Android的SeckillLayoutTest实际运行2项，1通过、1失败，`android-layout.log`退出1；失败定位`sk_tab_deals`宽度不足48dp，已有minHeight但缺minWidth，不能靠文案度量保证触达。开发树补齐minWidth=48dp并保留中文原因，正在复验；C02源码与失败证据不覆盖，后续成功候选另建。Android新版验收、C28完整采样、C33余项、真机性能、最终证据映射及清理尚未闭合。未提交、合入master、推送或部署。

修复后开发树定向复验：`sk04/android-touch-width-retest.log`退出0，SeckillLayoutTest两项通过；10个小控件宽高均至少48dp且全部位于父容器内。该结果证明布局测量通过，仍须新APK实际触达及Figma对照；后续以C03快照执行完整隔离Android验证。
