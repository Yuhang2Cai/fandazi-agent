# 可插拔场景评测

`ScenarioCase`、`EvaluationResult`结构版本为1；`Scorer.score(case,result)`返回逐维`True/False/None`，分别表示正确、错误、未测。通过`--scorer module:class`替换策略，不改意图、DAG、业务工具或服务。插件路径由受信命令行提供，不读取用户聊天输入。

默认场景为10条合成请求，不是均衡分类集；分类/复杂度的大样本基线保留EXP020。公共网关账号来自忽略目录`EVALUATION_LOGIN_FILE`，密码和JWT不保存到结果。先登录Spring，再提交公开消息并观察SSE首事件，真实会话/run/trace保证工具授权完整。直接随机内部请求只能做协议/分类探测，不能替代完整业务执行。

```powershell
python -m evaluation.runner --backend http://127.0.0.1:18080 --output tests/results/task12-evaluation.json
python -m evaluation.runner --scorer evaluation.scorers:StrictScorer --cases evaluation/scenarios.json
```

`gateway-goal-v2`分开记录`workflow_completed`与`task_success`：前者只代表合法终态，后者还要求场景声明的全部目标观测匹配。缺工具、错分类、缺卡或未观测不能当目标成功。`NEEDS_INPUT`本身不是全部请求成功；只有场景明确期待该暂停/缺参结果时才适合把它作为成功目标。

公开卡片使用兼容字段`type`，内部协议为`cardType`；确认卡可以由真实`candidateCart.action`摘要呈现。DAG从当前账号/会话限定的Agent快照只读投影plan存在布尔值，不因`composite=true`就默认图执行成功。可选连接`EVALUATION_AGENT_DB_URL`来自控制端私有环境，任何完整快照/数据库凭据都不进入结果。

结果仅投影分类、复杂度、工具名集合、卡片类型、确认、记忆、状态和耗时；不保留消息原文、资源详情、令牌或确认grant。各维分母独立，未测单列；耗时错误请求也计入，分位数为线性插值。简单/复合/首事件需要按分组解读；有限样本不足以承诺生产SLA。

使用目录城市`demo`的卡片样例前，应通过实时`/api/stores/cities`核对目录存在；其他环境必须新建版本化场景，保留旧数据和控制变量说明。例子不是端上业务兜底。

生产规则默认影子，只有管理员提供有效人工审批文件才允许第一层终结；评测不签发生产批准。私有部署及设备参数由手机仓`docs/integration-deployment.md`说明；本仓实际结果、首次失败及结论统一写入`docs/experiments/intent-routing-experiments.md`。
