# 秒杀30场景证据索引（C05）

2026-10-29。此表整理最终证据选择，不替代原始断言和日志。冻结预期沿r1+r3，不含C01/02/04—07商家场景。候选身份见[C05报告](candidate-c05-acceptance.md)：Phone/Spring提交为`d95e8cdba995dc3bc982e148818e7704caa2b895`，精确快照2409个跟踪文件差异0。所有真实服务证据均属于本任务合成数据，私有凭据、原始SQL备份不得提交。

证据根缩写：P=`D:/project/phone-agent/.worktrees/codex/seckill-user/.runtime/acceptance/seckill-coupon/`；A为Agent工作树同名目录；I01—05=`D:/project/phone-agent/.runtime/seckill-c01`至`seckill-c05`。测试XML均须核对tests/failures/errors/skipped，不能以文件存在判通过。新旧运行选择及环境边界见[C03报告](candidate-c03-acceptance.md)、[C04报告](candidate-c04-acceptance.md)和[C05报告](candidate-c05-acceptance.md)。

| 场景 | 已取得证据与实际范围 | 当前证据选择/缺口 |
|---|---|---|
| C03 | I01 SeckillActivityDomainTest 10项：Unicode、金额/数量/时间与规则；迁移及目录原子夹具 | 相关生产输入不变，限定复用；不包含已移出的商家表单。 |
| C08 | I01 SeckillCatalogTest 3项；I03 slow-full-u02、u01-main | 后端限定复用、当前APK新运行。 |
| C09 | I02 SeckillQuoteTest 12行三入口开抢/结束±1ms与等号；订单创建共用requireOpen并重新读取时刻 | 精确时间断言以服务时钟控制测试为准；实际UI不伪称毫秒精度。 |
| C10 | I02 changedActivityInvalidatesPreviouslyConfirmedQuote、quoteRecoveryRejectsDatabaseDeadlineEquality；A gateway-chain-first版本变更 | 限定复用真实确认拒绝；不含商家改价管理能力。 |
| C11 | P/sk02/mysql-current-read-fix、mysql-receipt-fix；20用户最后1份真实MySQL | 原失败完整保留；后端运行条目与当前一致。 |
| C12 | 同上twoSessionsShareOneCumulativeQuota；I02 twoQuotesCannotBypassCumulativeLimit；I03 u09-limit | 真实并发/账本限定复用，当前UI新运行。 |
| C13 | P/sk02/mysql-receipt-fix、receipt-combination；相同键并发/原回执及冲突 | 原快照一致性失败及修复保留，逐键事实复用。 |
| C14 | P/sk04/create-crash-first/summary.json及提交前后全部记录；I03 unknown-pending-ledger | 实际进程提交前回滚、提交后原键查回；当前APK丢响应新运行。 |
| C15 | I02 SeckillQuoteTest逐用例库存/订单不变；I03 close-and-driver-evidence | 当前5次报价关闭无新订单；首轮即时消失断言失败保留。 |
| C16 | I04 SeckillOrderTest；I03 natural-expiry原始创建/截止 | 严格300秒且券截止独立；新测与限定复用结合。 |
| C17 | I04 paymentDeadlineMillisecondBoundary三行，原I02等号断言/Expiry前1ms | C04隔离复验结果以报告为准；不以正常支付覆盖边界。 |
| C18 | I02 SeckillExpiryTest重复/两个关闭事务；真实MySQL竞态/恢复 | 限定复用，库存与额度没有二次归还。 |
| C19 | P/sk02/mysql-settlement-first，100轮真实竞争；P/sk04/http-matrix-direct/final-audit | 保留完整分母，48已付/52关闭原结果，不从子样本推断。 |
| C20 | I04 stoppedActivityKeepsExistingOrderDeadline两行；已有结束后付款断言；I03 ended截图 | C04补齐STOPPED支付/释放，原结束场景复用；当前UI结束新运行。 |
| C21 | P/sk04/process-recovery-first/summary与两次重启；mysql-backlog-immediate-retest | 原5秒剩14笔失败保留；修复后2.244s、健康恢复后1.526s。 |
| C22 | I02订单/券状态、I01 RefundEligibility；I03 ui/refund-real.json | 当前真实退款申请200→REQUESTED，库存8/配额已购1/COMMITTED不变。既有系统只有退款申请，没有自动退款到账执行器；不将申请称已完成退款。 |
| C23 | I01 SeckillToolContractTest四项；I02三入口报价和旧裸授权拒绝；A gateway-chain-first三真实组合 | 真实模型运行限定协议2.0/工具1.1；2.2/2.3结构契约不冒充对应在线模型运行。 |
| C24 | I01普通GroupBuying/Purchase/Refund相关全量，I02修复后的GroupBuyingSchema两项；I04 RefundEligibility组合 | 测试夹具首次NPE保留；生产普通团购回归只按实际断言覆盖范围复用。 |
| C25 | P/sk04/maintenance-backup-first/backup-result及resume-result，51表真实mysqldump | 当前秒杀写者pauseAndDrain/恢复核查；不声称生产适配器已接入。 |
| C26 | P/sk04/clock-device-boundaries；P/sk05-true-device/before-clock-anchor-fix及最终20轮；I05 SeckillClockTest | 真机暴露本地会话等待被误算为网络中点，指定红灯后改为响应时刻锚定服务端时间；最终单元与真机边界复验通过，不提前放行。 |
| C27 | P/sk04/lifecycle-readonly-result、recovery-ui及恢复文件定向；I03账号切换/重进 | 生命周期18只读0写旧证据按锚点/作用域不变复用；新包真实账号切换、退出重进另测。 |
| C28 | I03 slow-full-samples74条、slow-full-ledger、u11-offline及poll-minute；P/sk05-true-device最终20轮 | 慢网/重连/归零同步通过；真机20轮未重试，最大560ms，全部≤1秒。 |
| C29 | P/sk04/expiry-scheduler-fixed与expiry-second-buyer；I03售罄/结束 | 真实最后库存300秒释放、他人再买复用；STOPPED释放不新购由C04断言补齐。 |
| C30 | I03未知响应原键恢复；P/sk04/unknown-process-result、recovery-ui | 当前创建一次+只读查回，旧杀进程恢复按持久记录实现未变限定复用。 |
| C31 | I03已批准13屏新包截图、慢网预告/开抢、实际报价→确认→模拟支付→券详情、final-ledger-corrected | 实际同环境分段旅程，保留错误驱动断言；不得描述为单条无失败长流程。 |
| C32 | P/sk04/expiry-scheduler-fixed与expiry-second-buyer；I03 natural-expiry | 原最后库存→他人购买限定复用；新包2份真实300秒后+0.873277s关闭与U07恢复新运行。 |
| C33 | I03 session-result/login-keyboard-scroll、long-text-fixture/恢复、long-*截图、数量1/2报价 | 新运行；真实401、字段错误、1.3字体完整滚动、48dp触达、账号隔离。 |
| C34 | P/sk04/http-matrix-direct九批900、100积压；P/sk05-true-device边界20轮、120操作/118完整帧、30网络样本 | 后端最大批P95 751.3694ms/P99 778.2033ms；真机边界最大560ms，帧P95 8.51464ms，冻结帧0；固定门槛通过。 |
| C35 | I01/C02后端全量及修复，I05 Android471/精确构建/双APK；A最终94项；C05五维报告 | 2409个Phone跟踪文件与隔离快照一致，Phone已精确提交；功能验收通过。旧APK删除受执行策略阻止，故SK05.4仍待闭合，不影响C35源码与测试结论。 |
| C36 | I01 SeckillActivityMigration/Catalog；P/sk02/mysql-ui-fixture-uuid；I03各fixture及最终账本 | 事务原子准备、真实读回与隔离数据库；不把夹具入口作为生产管理功能。 |

共有30个唯一场景，C03、C08—C36（排除已移出的商家编号）均有通过证据。C22只证明现有退款申请能力不返库存/额度，C23不扩大真实模型协议版本；这张索引不替代完整断言、日志及源码差异审查。交付闭合当前只剩执行策略阻止的旧APK物理删除和其后的本次合并决策。
