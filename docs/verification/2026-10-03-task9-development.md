# Task9 开发检查点

## 前置与范围

- 前置：Task8 手机 `5476e4a` / Agent `d3cabc3` 产品提交，文档 HEAD `5191bea` / `0b9faa2`；独立 R2 PASS、阻塞 0，保留用户接受的库存事故例外。
- 本次仅改团购配置、规则版本支持、对应测试与新评测。背景 state、模型、0.80 置信度和 0.10 分差不变。历史 decisionNode/routerNode、历史数据与实验脚本不改。
- 原未提交 UI spec、图片、Chroma 运行库和手机旧外卖/profile/nav 改动均非 Task9，本次不纳入产品提交。
- 原授权止于 Task8 已被 2026-10-03 用户连续执行 Task9–12 覆盖，两仓 AGENTS 与计划/spec 同步；ASR 与核销继续延期。

## 语料审查

- 激活候选版本 `group-buying-local-exact-v3`，1,120 条固定整句：greeting 15、chitchat 12、store_recommendation 122、deal_recommendation 122、store_info 121、review_query 122、group_buy_order 120、coupon 121、refund_after_sale 121、complaint 122、faq 122。out_of_scope 不配置。
- 主 Agent 逐组核对全部对象/维度组合：推荐门店与推荐固定套餐分开；订单/团购券与抵扣优惠券分开；退款只查申请/进度，不承诺到账；投诉是明确投诉目标；FAQ 不操作本人具体资源。
- 文案由离线生成器展开，前缀仅产生固定配置条目，运行时没有生成、去前缀、子串、模糊或关键词分类。全部文本为合成数据，门店名称并不表示真实目录存在。
- 原 27 条保留；新增不含否定、多个目标、用户标识、订单号或真实个人信息；同意图去重，跨类规范化冲突拒绝生成。生成不是人工审核签字：目前是主 Agent 逐组语义复核，待独立验收再次审查；如生产发布要求真人签字仍需人工审核，不冒称已完成真人审批。
- 模型模板升为 `group-buying-intent-v2`，每类 12 正例/6 反例/4 边界例；扩充提示词是本实验变量，不将旧结果直接横比。

## 开发自测

- 首次命令误用了不存在的 logging 测试文件，未运行测试；第二次临时目录父级不存在导致 19 setup error，另有 3 个旧“未收录问候”预期失败；证据未当通过。
- 新增 `.runtime/` 忽略并创建父目录；新增您好/你好呀已收录测试，原未收录测试改为追加正文，仍验证整句边界。
- 修复后定向：171 passed；全量 Agent：386 passed、20 skipped（在线 opt-in 用例未运行，不能计通过）。
- 生产规则遍历 1,120 条，每条验证正确命中、追加目标拒绝、否定拒绝、有损 URL 拒绝。
- 旧 v2 影子集 46/47，唯一变化为“你好呀”已收录；保留旧集及结果。新增 v3 影子集 91/91，本地命中 44/91，误终结复合 0、有损终结 0、规范化冲突 0。
- v3 影子命令：`python tests/evaluate_local_exact_shadow.py --cases D:/project/-Demo-master/tests/data/group_buying_local_exact_shadow_v3.yaml --output D:/project/-Demo-master/tests/results/task9-shadow-v3.json`。旧工具接受绝对路径，首次相对路径报错已保留，不修改历史脚本。
- 在线 `python tests/evaluate_group_buying_intents.py`：168/168 实际完成；意图 116/120（96.67%），未命中规则留出 105/109（96.33%），独立复杂度 46/48（95.83%）。模型实际调用，审计仅内存计数，不触碰 Spring 业务数据；公开合成逐条结果见 `docs/experiments/results/task9-group-buying-online.json`。

## 精确清单与验收

- 产品：两份 config、local_exact_template_loader；测试：5 个版本/规模断言更新、test_local_exact_corpus、test_group_buying_evaluation、新评测器、离线候选生成器及 3 份新合成数据。
- 文档：AGENTS/忽略私有运行目录、本检查点、实验结果与独立验收报告；手机仅 AGENTS、实施计划/spec 状态同步。
- 必要既有依赖由 HEAD 提供，不把无关 UI、运行库、密码、原始私有证据混入提交。
- 当前：Bacon 独立开发/测量 PASS，阻塞0；完整隔离全量386通过/20跳过、影子91/91、全部指标复算与独立在线30条完成。生产真人审核仍是上线门槛，不能冒称真人签字。已知模型错误如实保留；拟提交源码闭合通过，实际提交后回写计划。
