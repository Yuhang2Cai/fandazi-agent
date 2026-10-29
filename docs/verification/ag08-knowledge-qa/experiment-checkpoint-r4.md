## AG08-GOAL-DELIVERY-20261029

目的：在用户已认可首期8主题的前提下，核验知识跨出口交付、目标修订与实际双服务组合。主Agent顺序执行；不混合旧压测指标，不改共享代理/数据库，不合master。

测试内容与控制变量：固定r2规格及认可稿；V1发布/撤回探针仍为同一购买问句和认可正文，仅发布/条目身份换新。新目标部署使用既有AG07合成配置/预算和原质量发布证据，经真实加载器复核；开启私有2.2/2.3，模型为qwen-plus-2025-12-01，快层仍decision-model-preview。新目标开发探针固定退款规则与规则+本人订单，不是正式留出集。真实MySQL19336、Spring19380、Agent19391。

实现变化：内部能力头、原事件/许可关联、公开审计剔除原始faqs、完成缓存重新许可；原业务历史保留当时事实。目标工具保存已校验局部goalIds，取消来源只能按同任务投影识别；同键不可改挂目标。零来源交付有明确数量证明且仍校验纯业务正文。门店位置提示以工具原输入是否缺位置为据，不接受回答自证。17工具及三个工具Schema不变。

数据规模/命令/实际结果：

- publication_probe `--attempt r2`、`--attempt r3` 分别12/12通过、退出0。都包含真实模型/工具/许可、公开审计、HTTP历史、SSE、撤回后拒绝、回滚不复活和恢复原发布。r3基于backend-runtime-r4/agent-runtime-r3，原发布恢复generation14；各轮独立，不相加为24个不同场景。
- 有效目标组件反例goal-knowledge-red-r3为1指定失败；此前r1 JPA缓存前置错误、r2编辑路径错误保留。修复首次green-r1把旧空Map误认有目标元数据导致9项失败；修正后50通过。随后goal-cache-red-r1同键改挂目标反例1失败，修复后50通过。
- location-notice-red-r1为1指定失败1通过，修复后Maven定向52通过。新隔离490文件快照内执行`mvn -Dtest=Knowledge*,AgentHistoryRecoveryTest,AgentLinkedHistoryTest,InternalV1ToolIntegrationTest,AgentGoalFenceTest,AgentTaskInputGatewayTest package`退出0，88通过，4真实MySQL目录测试未在该命令运行，不能计通过。JAR SHA256 `0c02f55c8e5dd17bacc9d8d2dddc8b6f4436b57686627abbb9c9ab997e13120b`。
- Agent goal-scope-red-r2为3指定失败；r1 GBK配置读取失败不计反例。修复后74通过。动作归属变更red-r1为1失败3通过。组合green-r1为78通过1失败19未运行；真实私有MySQL组件green-r2为97通过1失败；分别为旧HTTP成功夹具缺能力头、旧“成功补交”夹具返回空知识。按原测试目的明确新版能力/完整合成正文后，`python -m tests.knowledge.run_goal_components` r3为98通过0跳过，退出0，1依赖弃用警告。组件替身不冒称真实模型。
- `python -m tests.knowledge.live_goal_probe` r1：G1真实2.2规则问答HTTP200/COMPLETED，约10757ms；G2真实2.3复合HTTP200/FAILED，约13919ms，目标版本仍1/1、0工具、0许可。批次已停。G1当时未核上下文审计列，事后发现005迁移缺失导致审计未写，因此只能称回答功能通过，不能称完整可观测验收通过。已在私有库执行源码原005迁移；首次旧事务元数据回读仍为0，独立新连接确认列已存在。历史失败不回填。

证据：本任务`.runtime/acceptance/ag08-knowledge-qa/`下同名冻结、JSONL、summary、日志、源码manifest；源码快照backend-runtime-r4、agent-runtime-r3，目标部署9个公开门控依赖另有goal-deployment-r1/manifest.json。原始失败全部保留，秘密配置及完整私有请求不提交。

结论与方案影响：组件证明目标归属和历史授权可按同库事实约束，但实际复合前置仍失败。原日志仅有DAGPlannerError，不能断言具体非法字段或供应商问题；后续使用透明观察装配记录合成规划响应、保持原解析行为再定位。正式质量、精度/安全评分、C1/2/4各20、完整兼容/UI/最终源码闭合仍未完成，不能宣布AG08完成。
