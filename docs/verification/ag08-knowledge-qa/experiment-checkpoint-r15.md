## AG08-UI-RECHECK-20261029：客户端与35秒预算装配

同一主Agent；仍未进入F3正式质量/性能，不合master。E为本任务忽略的验收目录。

问候修复的隔离快照`backend-runtime-r11`493文件，`package-r1.log`实际执行四类共48项，全部通过，无跳过：AgentTaskInputGatewayTest 30、AgentRequestBudgetTest 4、AgentHistoryRecoveryTest 9、AgentLinkedHistoryTest 5。命令还列了不存在的AgentKnowledgeDeliveryTest，Surefire没有运行它，不能给该名字记通过；知识目录/桥接证据仍按真实类及既有版本单列。

停止前核对旧Spring r16、Agent r25的PID、创建时间、命令和目录，仅关闭本任务实例。新Spring r18 PID87304来自backend-runtime-r11；新Agent r26包装PID43436来自agent-runtime-r16、干净环境、纯生产工厂。进程环境已实际核对Spring `AGENT_REQUEST_BUDGET_MILLIS=35000`、Agent `AG08_REQUEST_BUDGET_SECONDS=35`；健康检查成功。`ui-budget-preflight-r1.json`证明装配输入，不替代全部截止/取消故障覆盖。

`ui-chat-r2`真实Maestro退出0：原错误消息保留，第二次“你好”显示“你好，我是饭搭子助手。”；随后“请说明团购券的退款申请条件，并说明是否代表真实资金到账。”完整显示退款原文及团购券背景原文、标题、版本与帮助位置。已人工核对截图与既有Figma聊天布局`56:404`：正文可读，无消息重叠或关键条件截断；同义背景额外段落保留为相关背景，不冒称只命中唯一来源。

`ui-chat-readback-r1`三步通过：真实问候修复、完整获批知识、历史重新许可。数据库确认本会话协议2.2、任务completed，唯一query_faq执行，effect_version=0，无订单/退款/投诉；所有返回正文逐字包含审核目录原文。历史请求增加交付许可但没有增加工具执行或业务写入。`ui-history-r1`再次冷启同一APK并从真实历史恢复完整回答，Maestro退出0，没有重发问题。

本轮客户端相关验证已取得有效证据；完整AG08仍未完成。帮助页八主题使用Spring旧候选r16运行，之后Spring变化只在无业务问候回复及其测试，知识目录、帮助控制器、DTO、Android与审核包字节未变；最终证据索引须核对该差异后登记限定复用，不能写成新后端八主题重新运行。

APK清理：新包验证成功后按摘要和占用检查删除E/ui-preexisting-rollback.apk一份，238650327字节；C盘空闲从12750434304到12989087744字节。唯一保留本用途新APK为C:/ag08-build/android-r2/android-app/app/build/outputs/apk/debug/app-debug.apk，SHA256仍为a7b0dfbc27c677ebe433ed404ad4da3f181b303d04edcb4a57126960640acf70。本任务构建/证据目录复查未发现其它APK副本。系统临时目录扫描发现57份Maestro相关APK、93个不可读目录；并行会话也使用Maestro，缺少逐文件创建归属，暂不删除不明归属文件，不能声称系统临时目录已全面清理。记录在temporary-apk-inventory-r2.json，后续有明确归属再清理；原失败和截图均保留。

已核配置摘要未变，关闭本任务启动的既有AG06模拟器5582，没有删除AVD、清空数据或影响5580/真机。剩余主要工作为：新候选取消资源覆盖、完整安全/新文档与正式输入、F3冻结、真实质量及C1/C2/C4矩阵、最终全量/质量/证据闭合和精确提交。
