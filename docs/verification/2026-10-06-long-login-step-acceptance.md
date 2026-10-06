# 长期登录按步骤验收报告

日期：2026-10-06。由同一主Agent开发、自测、冻结、验收与修复；不是另派独立验收。规格/计划先冻结，不按实现反向改标准。手机基线6945d1a，根仓基线3e55217。本任务25文件；完整清单见.runtime/long-login/r5-freeze-safe.json。代码、配置、测试、认证Maestro与技术说明组成闭合范围；Agent/意图/ASR/支付/退款/核销未修改。

## 版本与隔离构建

拟提交源码树`4b3a80f2316c106a9550b28a390a649c8c4ac420`，从独立GIT_INDEX_FILE建树、git archive到D盘.runtime/long-login/r5-source，未用原私人与暂存作为构建源。规格SHA256 `e8f8f70a0fe0a18c9f925f60a48aeb66309f22866d4881fcd0eccbed806f3525`；冻结计划SHA256 `c5c21f63a6c81a565d818d48dc836579be9dafd4be6d706292545eb332729dcf`；AGENTS SHA256 `e4d41972ca19969b145606d8d0de175bd041c5db898cfd00a5d86f4bdcc7c695`。

最终Android命令：JDK17、离线单worker、in-process Kotlin，`gradlew.bat testDebugUnitTest lintDebug assembleDebug assembleDebugAndroidTest --offline --max-workers=1 --no-daemon -Dorg.gradle.jvmargs=-Xms64m…-Xmx768m…MaxMetaspaceSize512m -Pkotlin.compiler.execution.strategy=in-process -PdebugApiBaseUrl=http://10.0.2.2:18080/api/ -I scripts/Exclude-AdvancedAsrTests.init.gradle`（init路径由驱动解析为绝对路径）。退出0，75套**371通过**，0失败/错误/跳过，lint0错误709警告；119任务实际执行，无以缓存旧JUnit冒充本轮。证据：android-full-r7-safe.json、android-full-r7-private.log及full-r7-TEST-*.xml。

最终后端命令：`mvn -o package`，退出0，49套**200通过**，0失败/错误/跳过；证据backend-full-r5-safe.json与日志/JUnit。APK `d856c44b87214c09a16cbf56e798d34290769a2298537cf641cc3e90e969a27b`，测试APK `c340483b2f63cc24f5e07911fe3179ab8e7cab9a7cbcd2dd39ef1efd2aa28ad7`，jar `31b7b3b2e5bed6f4973debb2d9c326003dfa59f7ef2c2efe6df726939e70bcfd`。

## 稳定步骤结论

| 步骤 | 当前状态 | 实际验收动作、结果与安全证据 |
|---|---|---|
| LL-S01 | 通过 | AuthRefresh指定字段断言7失败/0错误；SessionRenewal包字段2失败、旧10项通过。退出1符合指定断言，不以环境错误计红测。backend-red-r1-safe.json、android-red-r3-safe.json与JUnit。 |
| LL-S02 | 通过 | 定向7通过；最终完整200通过。真实MySQL V20、HTTP包/轮换/同标识恢复/摘要、随机秘密不可撤销、重放撤销、并发单后继、退出和空闲截止通过。online-safe.json、release-safe.json。 |
| LL-S03 | 通过 | 最终371通过，其中18新增回归；并发20合并、网络重建同请求标识、存储失败、旧响应/新登录/退出竞争、POST0重放、GET一次重读、独立认证Dispatcher饱和回归成立。AndroidJUnit与MockWebServer断言。 |
| LL-S04 | 通过 | 精确隔离源码两端构建0；八段Maestro实际画面0、逐张亲阅，真实无默认网络、自然130.35秒等待、真实桌面点击/PID死亡。原业务计数1226/8/3/3未变，测试四表0；默认60分钟与设备真实HTTP仪器1项0，原合成账号恢复，加密XML无凭据包明文。device-final-safe.json、screens-reviewed-safe.json、offline-network-safe.json、device-release-safe.json。 |
| LL-S05 | 通过 | 手机源码精确树、仅文档元数据及根仓四文档精确提交完成；原28项字节、原3项暂存blob及根私有3项保留。29项公开文件真实凭据扫描0，技术说明两仓字节一致，报告先登记再勾计划。证据phone-source-commit-safe.json、docs-commit-safe.json、final-verification-safe.json。 |

设备：emulator-5560、Fandazi_Advanced_API_36_1，x86_64，固定同一设备；没有运行ASR或正式性能测试。测试短JWT120秒，真实无摘要轮换等待130.35秒后桌面重开；只首次登录输入密码，后续无隐式密码重登。在线退出有真实MySQL撤销行及受保护JWT401接口证据，退出后的冷启仍为表单。

## 修复与复用说明

1. 初始归档误把手机.git文件当目录，辅助准备退出非0；使用git --git-path index修复，无工作区覆盖。手机原28项字节与原索引保护快照在baseline-safe.json。
2. Android红测前两轮为Kotlin/Gradle原生内存环境失败，0实际测试，不算建立步骤通过。Windows C盘空间/提交内存不足；只将本任务自己创建的旧Task18构建目录移D并保留C路径junction，原归档与两APK摘要不变；没有移动SDK、全局缓存、AVD或数据库。archive-relocation-safe.json。
3. 后端target-r2为旧手工AuthController构造缺新依赖的编译失败，未运行新测试；原摘要误计上一轮JUnit，报告明确不采纳其7失败数。修正测试装配并让驱动按本次mtime计报告，定向7及最终200均通过。
4. 初次隔离Android全量入口用相对批处理路径失败，0测试；改绝对路径。其后371全通过但聚合构建基准模块InvocationTargetException使整体退出1；调整受控JVM到768m/512m后构建0，未改生产代码。最终r5快照重新完整执行371与全部构建，不依赖这一旧失败版本作为最终构建证据。
5. 首次设备驱动未以-e传LOGIN_PHASE，错误跳过首次登录；第二轮在冷启空容器上提前点我的。都保留失败，正式Maestro增加认证/底栏就绪等待后再冻结，不修改功能通过条件。首次正确登录Maestro0但截图收集仅glob漏掉嵌套文件，改rglob并复用真实通过段，未重复输入密码。
6. am kill一次未实际回收进程，验收因此停；后续普通死亡真实旧PID消失才计通过，必要时同UID SIGKILL。恢复/退出冷启的固定3秒PID/表单检查过早停；读日志证明进程稍后正常建立，改有界就绪检查及最后额外Maestro表单断言，复验0，首次失败未覆盖。
7. 最后只校正五个文件的整行中文注释，执行代码与行号逐行一致；仍重新冻结r5、运行最终371/200和构建。新App APK与八段实际运行产物字节摘要完全一致；测试APK与r3构建摘要一致，并在收尾实际安装运行HTTP仪器，所有Android资源未变；新旧jar全部解压条目逐字相同，仅包装时间改变。源码修正没有冒用旧APK：最新重新构建的同字节APK与八段设备实际安装SHA一一对应。comment-revision-safe.json、android-full-r7-safe.json、release-safe.json、device-release-safe.json。

补充提交预检首次失败：归档统一CRLF而候选补丁含混合换行，误将候选原始SHA与归档原始SHA比较；首次在复制首文件之前停止、没有提交或覆盖。改用带路径属性的Git blob核对拟提交树后通过，构建用的始终为同一精确归档。

最终清单检查器首次把没有Docker HEALTHCHECK的原Chroma容器也要求healthy标签，因此退出1；四个带健康检查的容器均healthy、Chroma保持Up。改为核对其原运行状态并实际GET /api/v2/heartbeat 200，复验通过；没有改服务或降低源码/功能验收标准。

## 分项判断与边界

- 需求符合性：密码一次、进程重建、自然到期、失败保护、稳定sid导航、在线退出、本地加密与旧版升级边界成立。
- 代码质量：新源码/测试有中文说明；凭据SHA256、事务行锁、严格上一轮请求幂等、归属核对、独立网络锁/Dispatcher与写不自动重放有对应测试。lint709警告保留，未宣称无所有静态问题。
- 实际运行：MySQL真实迁移/锁/认证接口、八画面、正常60分钟配置HTTP认证、最新测试APK设备HTTP及加密存储检查通过。原合成账号恢复画面另亲阅，属于环境收尾，不混入免密码八段。
- 源码可构建性：最终精确r5隔离归档两端构建0；手机原私人与未来任务不参与。根仓新增仅文档，不改变Agent可执行输入，沿用Task18已有根Agent555通过/20跳过证据，未称本轮重跑。
- 适用性能：未测正式arm64、冷启性能/数据库开销，无性能达标结论。Maestro执行秒数包含驱动，不能当App性能。
- 视觉：两张登录表单亲对当前已确认Figma34:43；既有我的页功能/布局连续性和无重叠成立，根UI-16仍待确认，不依据旧草图宣称新设计通过。本轮不改XML/颜色/图标。
- 遗留：旧会话升级需一次密码；整机重启和30/180天真实等待未运行（边界使用独立测试截止）；离线退出无远端撤销队列，跨设备退出未实现。Task18原ASR、模型许可、正式性能遗留维持原状态，不能勾Task18整体完成。

## 提交闭合

手机源码提交：`2ad3ee87e58bc574a93dbe8a1c213c989c2997b1`，精确树`4b3a80f2316c106a9550b28a390a649c8c4ac420`；手机技术文档元数据：`0aad72a325465f35eeb5437f38e1495bcdae7fe8`，仅一文档，无可执行源码变化。根仓四文档精确提交：`89a3cbce559cb99362aec23a9b79b7e3bc3ee766`，树`b70bd898e2234ace5013e744d2510ae315967e70`；最终报告/计划状态回写为本报告所在的后续元数据提交，完整提交号登记在.runtime/long-login/final-verification-safe.json。原ApiClient私人六行本次没有修改，无需三方合并；原28项和原暂存不覆盖、不纳入。保护及精确清单已经实际核对，源码验收报告先写状态后回写计划；文件清单25项见冻结JSON，根仓仅四份文档。

技术文档：[长期登录技术说明](../architecture/2026-10-06-long-login-technical.md)。本报告先登记实际结果；退出冻结后仅回写计划状态和必要元数据，未修改验收动作、通过条件与证据要求。所有安全JSON、原始私有日志和截图位于D:/project/-Demo-master/.runtime/long-login；公开文件不包含密码、JWT、刷新秘密、密钥或真实用户数据。
