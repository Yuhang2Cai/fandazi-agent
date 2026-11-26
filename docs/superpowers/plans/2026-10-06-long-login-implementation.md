# 长期登录与自动续期实施计划

> 主 Agent 使用 executing-plans 顺序执行；用户授权单Agent，不派开发/验收子Agent。

**目标：** 补齐常用App的长期免密码登录、自动续期和技术文档。
**架构：** 60分钟JWT与可撤销轮换刷新会话；Spring事务行锁、Android加密落盘与并发合并。
**技术栈：** Spring Boot/JPA/Flyway/MySQL、Kotlin协程/OkHttp/EncryptedSharedPreferences。
**规格：** [长期登录设计](../specs/2026-10-06-long-login-design.md)。

## 前置与范围

手机基线6945d1a、根仓3e55217；手机已为链接工作树，另从精确HEAD归档到忽略目录.runtime/long-login/candidate，原工作区和索引不作为构建源。原ApiClient六行私人日志增量保护保留；实际本任务未修改该文件，无需三方合并，其余既有修改不覆盖、不提交。初次准备误将.git当目录，仅辅助归档脚本失败，无工作区修改；改为git --git-path index定位真实索引。

范围：后端auth/security新刷新会话、V20迁移与测试；Androidauth/network/application/导航身份与测试；新增Maestro认证流程、部署/技术文档、冻结和验收报告。不改Agent意图/模型、不跑ASR、业务写不自动重发。

## 稳定步骤与验收

- [x] **LL-S01** 固定规格、计划和原工作区检查点，建立指定失败回归。
  验收动作：运行新增AuthRefresh与SessionRenewal核心断言；通过条件：指定功能断言失败，编译/环境错误不算红测通过；证据：版本、命令、退出码、JUnit和失败原因。
- [x] **LL-S02** 实现服务端刷新/轮换/幂等/撤销和JWT会话绑定。
  文件：feature/auth/AuthSession*、AuthDtos/AuthService/AuthController、core/security/JwtService/JwtAuthenticationFilter、application.yml、db/migration/V20、AuthRefreshIntegrationTest。
  验收动作：定向后端测试及完整Spring回归；通过条件：规定状态/字段、事务轮换、幂等和撤销成立；证据：JUnit/SQL摘要，不能打印凭据。
- [x] **LL-S03** 实现加密凭据包、单次并发续期、统一HTTP/SSE接入和稳定导航身份。
  文件：auth/AuthModels/SessionRepository/AuthGatewayImpl、network/SessionRenewalInterceptor、FandaziApplication/MainActivity；补SessionRenewal/Interceptor测试。
  验收动作：定向Android回归再全量非ASR；通过条件：自然到期免密码、网络不清身份、旧响应不覆盖新登录、写0重放，续期不清导航；证据：JUnit/MockWebServer计数与输出。
- [x] **LL-S04** 自测后冻结精确树、从隔离归档构建并运行实际认证接口与最新APK。
  验收动作：mvn package；gradlew testDebugUnitTest lintDebug assembleDebug assembleDebugAndroidTest -I Exclude-AdvancedAsrTests；MySQL迁移、HTTP认证组合、Maestro桌面冷启/普通死亡/到期/离线/退出；逐屏亲阅。
  通过条件：所有本任务适用场景通过且业务写入无增加，服务和网络恢复；证据：树/APK、命令/退出码、真实HTTP/数据库计数、截图hash和亲阅登记。
- [x] **LL-S05** 技术文档、独立验收报告、精确提交与原改动保护核对。
  验收动作：核对冻结清单/原暂存/三方合并/提交树及公开凭据；通过条件：代码文档证据一致、无混入私人与延期功能、原改动保留，先报告后勾选；证据：验收报告、技术文档、提交号及最终检查。

## 运行入口

后端定向：mvn -o -Dtest=AuthRefreshIntegrationTest test；完整：mvn -o package。
Android定向：gradlew testDebugUnitTest --tests '*SessionRenewal*' --tests '*SessionRepositoryTest'；全量与构建使用本仓scripts/Exclude-AdvancedAsrTests.init.gradle，API 10.0.2.2:18080/api/。
所有输出位于根仓忽略目录.runtime/long-login；安全摘要不含账号密码、JWT、刷新凭据与请求正文。每次修复另编号，原失败不覆盖。

## 完成检查点

LL-S01–S05均已按报告通过后回写；手机源码2ad3ee87e58bc574a93dbe8a1c213c989c2997b1、手机文档0aad72a325465f35eeb5437f38e1495bcdae7fe8、根仓文档89a3cbce559cb99362aec23a9b79b7e3bc3ee766。最终Android371、Spring200、八段Maestro、真实MySQL、默认60分钟接口及设备HTTP1项通过；技术文档在docs/architecture/2026-10-06-long-login-technical.md。详细首败/修复/复用/保护见验收报告。Task18整体状态不改变，ASR/许可/正式性能仍延期。
