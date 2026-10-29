## AG08-LIVE-20261029：真实基线、权威事务与路由反例

目的：落实用户已认可的8主题审校稿，区分检索、入口分类与最终交付问题。单主Agent执行，原业务资源未接管，私有端口MySQL19336/Spring19380/Agent19391。双仓开发分支codex/ag08-knowledge-qa，Agent起点master63d24939937f92643b333b2d281b9396d042d29c、Spring起点afa44da6826c07b33a06ece4d3797082904aaa23；尚未提交/合并。

- 实验AG08-D1-LIVE：`python -m tests.knowledge.live_baseline`对应smoke/topics/readback模式，顺序原始链路1次冒烟+固定10开发题。冒烟COMPLETED约12001.8ms，权威回读query_faq/审计/run各1。10题中六主题进入FAQ，优惠券查看方法误入coupon、反馈方法误入complaint，两未知拒绝；HTTP200不当知识正确。原始样本与控制变量为E/d1-live-smoke-r1.json、d1-live-topics-freeze-r1.json、d1-live-topics-r1.jsonl。回读驱动初误用表名，修正后仅查原对象，未重发。该批不承担正式质量或容量结论。
- 实验AG08-KB-MYSQL：`python -m tests.knowledge.run_catalog_mysql`所登记各轮，实际Maven KnowledgeCatalogMysqlTest。私有真实MySQL新库ag08_knowledge_acceptance；同库多连接验证撤回/许可顺序，原REPEATABLE_READ快照导致撤回后仍许可的指定断言先失败。当前读修复后4项通过0跳过：旧快照、撤回先提交、许可先提交、外层回滚。首败catalog-mysql-red-r1.log保留，green-r2日志及精确源码/测试/迁移快照保存。此项不是整链吞吐测量。
- 实验AG08-ROUTE-DEV-R1/R2：`python -m tests.knowledge.route_probe`，12固定开发题，生产ProductionClassifier.decide_task、真实决策模型/重型兜底与私有审计；阈值0.8/0.1、本地审批状态、模型与样本不变。r1驱动trace过CHAR36使12审计失败；路由7/12，不能计通过。r2改标准UUID并将模板版本缩短至32字符内（语义提示不变），12审计齐全，仍7/12，失败1/2/3/4/10均保留。根因尚未闭合，说明加正反例仍不足。冻结文件、原始JSONL、日志和summary均为E/route-probe-r1或r2前缀；r1源码快照另存。不是正式留出，不挑成功样本。
- 实验AG08-ROUTE-CRITERIA-R1：`python -m tests.knowledge.route_ablation`，16开发题×2臂，顺序交替，真实decision-model-preview直接结果，固定8秒/无SDK重试。只把完整正反/边界例展开改为职责description，其他state/instructions/标签相同，不用第三层修补比较结果。采用门槛请求前冻结：≥15/16、四方法题全对、业务及控制不回退。实际完整臂5/16、精简臂6/16，未达门槛，不采用。E/route-ablation-r1-freeze.json、jsonl、summary、log全部保留。随后另行准备state单变量对照，旧结果不重算或混算。

控制变量与影响：D1三臂组件结果仍是先前40/56→56/56，不能覆盖本条真实入口失败。最终候选尚未冻结；向量/自由生成未采用、不记通过。分类问题继续定位，目录/交付开发回归已推进，完整正式质量、并发、恢复/兼容、UI与精确构建尚未完成。运行中的Spring/Agent仍是原D1基线进程，开发源码测试不等于已上线。

参考核对：阿里云官方接口将state定义为待判断内容、criteria定义为结构化判定依据，见https://help.aliyun.com/en/model-studio/token-plan-decision-model （2026-10-29读取）。这只支持输入职责核查，不证明当前错误根因；下一轮state对照用于验证，不能把文档推断写成实测结论。

E为本Agent分支`.runtime/acceptance/ag08-knowledge-qa`；仅日志与脱敏结果作证据，私有数据库、服务令牌、合成账号原凭据不得提交。
