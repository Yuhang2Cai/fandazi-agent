# AG08-ROUTE-HISTORY-20261029：边界选择与真实交付验证

目的：解决方法提问误入业务动作，验证审核正文在真实工具、发布维护、历史及SSE交付中的完整性和撤回约束。全部为开发试验，不是正式留出或容量测量。由同一主Agent运行，不派验收Agent。

版本与控制：Agent实施分支基线d3fd477、Spring基线afa44da；本轮未提交源码按E目录各freeze/manifests固定。E为本工作树`.runtime/acceptance/ag08-knowledge-qa`。原审核稿字节未变，17工具和三套业务Schema未扩展。标签、置信阈值0.8/分差0.1和本地→决策模型→原重型→out_of_scope顺序保持。不同候选不混算。

| 实验/命令 | 规模和控制变量 | 实际结果、结论及影响 |
|---|---|---|
| `python -m tests.knowledge.route_ablation`及该脚本登记的state/alias轮次 | 每轮16开发题×2臂，直接调用真实快模型，交替顺序；预设≥15/16且方法题全对等保护门槛 | 说明消融完整5/16、仅description6/16；state消融完整5/16、仅问题7/16；标签显示名完整5/16、语义名4/16。均不采用，不能用重型兜底修饰快模型成绩。精确参数与输入见各freeze。 |
| `python -m tests.knowledge.route_guard_probe` | 冻结12开发题、逐题审计及35秒保护上限；四类快层结果保守进入原重型 | 12/12分类与审计匹配，约4–7秒；采用显式require_fallback_intents四标签，不绕过快层、不按输入子串分类。正式全13类质量和性能尚未测，不把保护上限当SLO。 |
| pytest路由策略/配置/生产装配定向 | 版本ag08-intent13-knowledge-v6；先建立8指定失败 | 修复后137通过。额外重型成本必须进入后续正式矩阵，不能宣称性能无回退。 |
| `python -m tests.knowledge.live_candidate` | 相同10开发题、8主题+2未知；实际Spring/MySQL/模型/工具，逐session读审计/绑定/许可 | r1仅首条401，旧token过期且业务调用0，未跑9题，失败保留。正常登录同账号后的r2 10/10通过；8主题完整原文且各有许可，2未知无许可。8主题约4.07–9.91秒，不是正式正确率。 |
| `python -m tests.knowledge.maintenance_probe` | 当前原发布激活，无Web独立Spring进程，真实私有MySQL | 退出0，活动发布不变、代次1→2；命令实际可运行。 |
| Maven历史/桥/订阅回归 | 原历史分页漏门控的2指定失败；同run后续动作误替换历史来源的1指定失败 | 第一修复21通过，原交付关联修复35通过0跳过。新内部事件列及索引，许可和事件同事务；重放重新许可原集合，不能继承旧有效性。旧无关联知识历史失败关闭。 |
| `python -m tests.knowledge.publication_probe` | Spring隔离r2快照487文件、Agent隔离r1；正文逐字复制认可稿，仅替换测试条目身份；私有19336/19380/19391 | 11/11步骤通过、退出0：真实模型完整回答/原交付许可、历史、SSE；撤回后两个出口均拒绝正文，重新激活不复活撤回，最后恢复原发布，代次6。全部合成发布/撤回/许可/消息保留。不是多实例全量与正式质量完成。 |

原始证据：route-probe-r1/r2、route-ablation各轮JSONL及freeze、route-guard-r1、candidate-live-r1/r2、maintenance-live-r1、history-red/green-r1、history-action-red/green-r1、publication-live-r1各步日志与JSONL。驱动trace长度错误、系统临时目录错误、缺seed启动、认证过期等与产品错误分列，均不覆盖。凭据文件不进入Git或共享文档。

当前影响：最小架构仍为词项召回、审核原文、真实MySQL权威来源和交付许可，未加入向量或非关键生成。已修复的开发安全反例不替代旧新版本完整兼容、真实任务/目标组合、正式质量/C1/2/4、Android核对和最终精确构建。AG08尚未完成，不具备合并条件。
