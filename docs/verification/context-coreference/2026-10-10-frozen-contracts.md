# CC-00 接口与验收边界冻结

规则版本 `context-intent13-r1`，2026-10-10。本文件规定预期；实际执行结果另见步骤验收报告。

会话范围固定为可信 `user_id/session_id/epoch`。事件键为该范围与 `source_id/event_seq`，事件携带 `turn_seq/run_id/trace_id/kind/body`。同键同正文为 duplicate，不同正文为 conflict；CAS 错误不追加任何事件。工作状态版本独立于输入顺序，不能由客户端替代。

`append_events(scope, events, expected_version)` 返回 accepted/duplicate/conflict 和当前版本。`load_snapshot(scope, version=None)` 返回指定版本的事件、实体、展示、限制、纠正、停点、摘要及缺口标记。读不到证据保持缺口，不通过摘要补造。

`build_view(snapshot, query, purpose, budget)` 返回消息、来源、完整计量、超限原因。用户本轮原文不可截断。大工具结果只固定一行工具名/来源/明确数量/状态，不调用摘要模型。摘要任务只取闭合原始轮次；提交须同时核对 epoch、范围摘要和工作版本。

`resolve(query, snapshot, selection=None)` 返回 resolved/ambiguous/missing/conflict/not_needed。绑定仅含 mention/entity_key/resource_type/resource_id/source_refs/goal_ref，无确认、凭证、身份、价格和幂等键。模型只能选择既有候选；非法或低置信度结果澄清。

2.1 请求仍走 `/internal/v2/agent/runs`，沿用 2.0 身份和严格 context，新增 context 字段逐字段校验。`conversationSource` 必含 sourceMessageId/conversationEpoch/turnSequence/historyRecorded，由 Spring 事务性签发。`presentationEvidence` 为同范围已登记公开列表，含 presentationId/version/resourceType/orderedIds/sourceMessageId。`selectionRef` 只含 presentationId/version/ordinal；序数从 1 开始。`clarificationRef` 只含 clarificationId/version/presentationId/ordinal。澄清使用 `inputKey=context_reference`。

CC-04 受控补充：`selectionRef.ordinal` 省略时仅关联列表，不能默认为首项；明确选择才携带一基序号。原 CC-01 草案将序号列为必填，现按计划 CC-04.2/.3 的“可选 ordinal”修正并补严格正反例，旧 2.0 不变。新增 `publicCardPresentation` 固定 Spring 最终卡片到 Android 的公开元数据五字段：presentationId/version/ordinal/resourceType/sourceMessageId；它不修改 Agent 的 1.1 卡片/工具信封，也不证明用户视觉注意。对应权威/受控副本 SHA256 为 `243ffd92ad59601935da3d35ada5d22fd7698c3a1c30a18ab1e1d38de13165bd`。

2.0 仍拒绝新增 context 字段，缺可信来源不自动序数绑定；新旧版本均执行查询禁写策略。事件版本与请求一致，卡片及工具仍为 1.1。旧活动 run 按原版本完成，不升级检查点。Java 历史 `schemaVersion()` 并非 HTTP 配置来源，须以真实编码和路由测试验收。

purpose 枚举：chat/query/explain/purchase/pay/prepare_refund/apply_refund/prepare_complaint/submit_complaint/mixed/unsupported。当前明确用途优先，历史停点不能将查询变写入；mixed 必须分目标门控。范围及引用缺失的候选不能自动成为生效约束。

语料开发 80、校准 40、留出 120，句式及资源组合隔离，预期不读取生产实现。`candidate_requires_validation` 表示保留原句的未确认候选，不冒充已通过语义抽取的答案。240 例不代替定向数据库、故障和协议测试。CC-S01 至 CC-S07 分别映射计划 CC-00/01、CC-02/03、CC-05/06、CC-04/07/08、CC-01/09、CC-08/10、CC-11。

绑定准确率至少 98%，可解析覆盖至少 80%，歧义澄清召回至少 95%，越用户/候选外/越确认错误为零，实际分子分母及区间分开报告。无需新模型的路径并发 1/5/20，每档预热 10、采样 100、重复 3 批；至少两批 P95 退化超过 10% 阻塞。

配置源 `config/conversation_context.yaml`。部署窗口未核实，profiles 保持空；缺合法窗口/输出预留/计量器时拒绝启用。合成环境失活 24 小时、派生历史 30 天；生产采集关闭，业务检查点不清理。大结果阈值 256 为合成开发参数，未经在线校准。
