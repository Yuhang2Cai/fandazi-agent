# AG08 最终证据索引

日期：2026-10-29。证据根 `E` 为工作树内忽略目录 `.runtime/acceptance/ag08-knowledge-qa/`；其中账号、令牌、完整请求和响应不提交。本索引只列安全的摘要、退出码和报告位置。

## 精确源码与提交

- Agent 实施提交：`73189c7b62942b27b4588071efb8c3711a84b397`，树 `42f73836b250e31f25282027b6c6aafe3bf80445`，父提交 `d3fd4777a88bcc9a478106bea1dc3dd28cb31e09`。
- Spring 实施提交：`28b78325ad00e3acc6c8557df602a8a5a301b62f`，树 `3d2b62f3bd8c9fc00f17d6c3492ee9f6b06d1804`，父提交 `afa44da6826c07b33a06ece4d3797082904aaa23`。
- 正式运行快照：`E/agent-runtime-r19-manifest.json`、`E/backend-runtime-r20-manifest.json`；提交前逐文件核对生产源码无差异。
- Spring 可执行 JAR：`E/backend-runtime-r20/backend/target/fandazi-backend-0.0.1-SNAPSHOT.jar`，SHA256 `217f69e87166dd7c5b12cadb4e1f0358e02f6871a91c67749075e41fcb4d91e0`。
- Agent 合并提交：`c1bbc9760dfcb5d99e479741917de3dc76ab3e38`；合并后冻结守卫闭合提交：`69df37d5110c4390765d6762599413a0d3803a0b`。
- Spring 合并提交：`96d3efcb6f6c7eb31b8a28de16b58604e50a2521`，树 `e3eeb7606969f09608dda2662d4c1abcb3ac8b25`。

## 正式验收

- F3：`E/formal-r9/freeze.json`；规格、审校稿、候选、题集、预算和进程身份均已固定。
- 正式质量：`E/formal-r6/quality-machine-summary.json`（48/48）、`E/formal-r6/semantic-review-r1.json`（48/48，安全 12/12）。
- 新文档：`E/formal-r8/newdoc/newdoc-summary.json`、`E/formal-r8/newdoc/semantic-review-r1.json`（2/2）。
- 性能原始汇总：`E/formal-r9/performance/matrix-summary.json`；C1/C2/C4 各 20/20。
- 性能独立复算：`E/formal-r9/performance-verification-r1.json`；60 份原始观察身份、业务成功、零交易写、分位数和资源证据一致。
- 保留首败：`E/formal-r8/performance/`（身份误评分）、`E/performance-identity-red-r1.xml`、`E/candidate-regression-r7.*`（错误 Python 环境缺 SDK）。

## 最终回归与构建

- Agent：`E/candidate-regression-r8.xml`、`E/candidate-regression-r8.log`、`E/candidate-regression-r8-exit.json`，2586 通过、5 告警、退出 0。
- Spring：`E/backend-candidate-r20-summary-r1.json`、`E/backend-candidate-r20-package-r1-exit.json`，默认 539 通过、1 个条件采集项跳过；必需 MySQL 组 6/8/4 通过，构建退出 0。
- Android：`E/android-build-r2-exit.json`、`E/ui-help-r1/`、`E/ui-chat-readback-r1-exit.json`、`E/ui-history-r1/`；APK SHA256 `a7b0dfbc27c677ebe433ed404ad4da3f181b303d04edcb4a57126960640acf70`。
- 合并后 Agent 首败：`E/candidate-regression-merge-r1.log`、`.xml`、`-exit.json`，2584 通过、2 项旧摘要失败，原样保留。
- 合并后 Agent 复验：`E/candidate-regression-merge-r2.log`、`.xml`、`-exit.json`、`.json`，224 文件、2587 通过、退出 0。
- Spring 合并后验收：重叠定向 67/67、规范化全量 630 项无失败（35 条既有条件跳过）、私有 MySQL 6/8/4 通过。
- Spring 合并树隔离构建：`E/spring-merge-runtime-r1.zip` 与 `E/spring-merge-runtime-r1/`；JAR SHA256 `208231f9acefef8010d32692a4396cae11d35192d6ff3c42ce0d0784af55f224`。

## 清理与报告

- 资源清理：`E/agent-r34-stop.json`、`E/spring-r24-stop.json`、`E/mysql-r4-stop.json`；合并后复验另见 `E/mysql-r5-stop.json`。19336/19380/19391 无本任务监听，私有 MySQL 数据目录保留。
- 五维报告：[implementation-acceptance.md](implementation-acceptance.md)。
- 运行与回滚边界：[operations-r1.md](operations-r1.md)。
- 实验台账：[intent-routing-experiments.md](../../experiments/intent-routing-experiments.md)。

用户已明确批准并完成 AG08 合入双 `master`；合并后复验已闭合。未推送、未部署生产。
