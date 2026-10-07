# Task9 唯一独立验收报告

**结论：PASS；阻塞项：0。允许主 Agent 精确提交并回写 Task9，然后顺序进入 Task10。**

日期：2026-10-03，Asia/Shanghai。验收者仅负责独立核查和报告，没有修改生产源码、冻结配置、已有报告或计划，没有提交或勾选任务。环境操作权现已释放，所有验收命令结束。

| 维度 | 判定与依据 |
|---|---|
| 需求符合性 | PASS：1120 条固定整句覆盖 11 类，不含 out_of_scope；原 27 条保留。模型 12 类均为 12 正例、6 反例、4 边界例；均衡评测与实际模型测量完成。 |
| 代码质量 | PASS：运行时仍为整句哈希查询；配置异常、未命中及有损输入进入模型；没有运行时生成、子串、前缀或模糊分类。中文注释、版本扩展与新增测试符合本次范围。 |
| 实际运行 | PASS：完整隔离快照 386 passed、20 skipped；影子 91/91；全部规则及拒绝边界亲跑；独立在线 30 条完成，三层和双问题协议均实际覆盖。模型误判如实保留。 |
| 提交源闭合 | PASS：拟提交树、提供快照和独立归档一致；手机契约来自已提交 HEAD；依赖安装检查、生产导入、compileall 成功。实际提交和任务文档闭合由主 Agent 完成。 |

## 版本与源闭合

- Agent 分支 `codex/group-buying-protocol-service`，HEAD `0b9faa23d6663c6493dd8608b657e70c27d12e65`；手机 HEAD `5191bea5baa6fcf7aaaf18ee7e98c3a41e66d66f`，验收结束均未变化。
- Agent index tree `096754831d583caf59eef35b5454ed4691b51561`，验收开始/结束一致。暂存增量 20 文件，核对清单及 `git diff --cached --check` 成功；旧 UI、Chroma 运行库、密钥和私有运行目录未混入本次增量。
- 提供的 `.runtime/task9-index` 与验收者独立 Git archive 快照逐文件字节相同，共 256 文件。两份快照对 index 的非换行差异均为 0；212 份文本受现有 `core.autocrlf=true` 导出为 CRLF，转换回 LF 后 Git blob 精确相等。
- 手机独立 ZIP HEAD 快照 1677 文件全部核对，无非换行差异；跨仓契约从该快照亲跑 34 passed。Agent 全量测试也使用手机 HEAD 归档，无需手机未提交产品文件。
- 23 份既有分类依赖、历史数据、实验脚本与非激活旧规则核对 HEAD，无漂移；包括 decisionNode/routerNode、state、模型构造、规范化器、编排和策略。阈值 0.80/0.10、意图定义及两模型提示指令未变。生成器未执行，生产模块无引用。
- 必要既有依赖由 HEAD 的 requirements、intent、node、service、dag、persistence 和受控契约提供；未来记忆/评测架构、旧 UI 清理、ASR、核销不计本次完成。手机本次待提交增量仅授权/计划/spec 文档，当前手机 index 为空，不将旧 dirty 产品改动纳入 Task9。
- 前置核对 Task8 closure 与 R2 最终报告：PASS、阻塞 0；承接用户接受的库存 71→70 事故例外。不读私有订单行、不回填库存、不修改历史失败。

## 语义与规则检查

完整核对 11 类文案组及全部固定配置集合：两类社交各 10 个新增基础句；九类业务各 30 个对象/维度基础句、4 种固定礼貌变体；与原 27 条去重合并后精确等于 1120 条，额外未审组和遗漏均为 0。

门店/套餐、团购券/优惠券、具体售后/通用规则边界清楚；订单与退款进度不承诺真实到账。投诉句中的“不处理”“拒绝处理”描述投诉原因，不是否定投诉请求。FAQ 多个字段仍围绕一个通用规则目标。未发现复合目标被列为固定整句、取消业务请求被误标、真实用户标识或订单数据；虚构门店名称不表示真实目录存在。部分机械礼貌前缀较生硬，但本组标签明确，不扩展运行时匹配。

1120 条逐条验证原句正确命中、追加目标拒绝、前置否定拒绝、附 URL 有损拒绝，共 4480 次判定，无失败；规范化冲突为 0。91 条独立影子结果：44 命中、91/91 正确，复合误终结 0、有损误终结 0；本次查询 P50/P95 为 0.012/0.0283 ms。

**真人审核门槛尚未完成。** 本次是 AI 生成候选、主 Agent 逐组复核、唯一独立 Agent 再审；不能称为真人审批。生产启用第一层审核语料前，应由业务审核人员确认文案、标签及规范化版本并留存审批记录。本次 PASS 对应开发与测量交付，不代表获得生产真人签字。

## 指标独立重算

亲自解析冻结的 168 条 JSON，并独立实现统计；全部预期字段与 YAML 逐条一致，local_hit 标记一致，全部统计键差异为 0。意图各 10 条、复杂度 24 简单/24 复合，规范化重复样本 0；审计内存计数 168，串行测量完成。

| 指标 | 独立重算结果 |
|---|---:|
| 意图 | 116/120，96.67% |
| 排除本地命中 | 105/109，96.33% |
| 复杂度独立子集 | 46/48，95.83% |
| 本地尝试 / 快模型调用 / 重型调用 | 168 / 157 / 139 |
| 各层调用率 | 100% / 93.45% / 82.74% |
| 最终本地 / 快模型 / 重型来源 | 11 / 18 / 139 |
| 正确 / 错误平均置信度 | 0.9780172413793108 / 0.8775 |
| 完整路由 P50 / P95 | 2662.43 / 4928.977 ms |

套餐、优惠券、退款、FAQ 各 9/10，其他八类各 10/10；4 条意图错误和 2 条复杂度错误与 EXP-020 明细相同。未重跑全部 168 条，不把主 Agent 测量称为验收者亲跑。

提示词原句重叠 12 条，其中 11 条已列为本地命中；109 条本地未命中子集仍包含提示词正例“帮我修电脑”。因此 109 条只能称为排除规则命中的子集；严格同时排除规则和提示词原句后为 **104/108，96.30%**，无跨子集重复。语义近似仍存在，不能据此保证真实分布泛化。

配置原始字节哈希、state 哈希与在线记录一致。数据 YAML 的记录哈希 `216a2fbefefd9e4fe95a201b488c974e341fe95374e74a7d4b80f9aadc87b35a` 对应 LF；Windows 归档 CRLF 哈希为 `ff89c956c89d93700992853742155680af956e0a264ec4eabff10ab5b004d0f8`，仅换行转换，逐条文本/标签完全相同。全部摘要和复算见独立证据。

EXP-020 数量、正确率、各层率、置信度、耗时和错误说明与原结果一致。该文末“结果含哈希/state/置信度”的表述应理解为在线 JSON；原影子 JSON 本身没有这些字段，验收补存其独立 SHA256，不冒称原影子已记录。

## 独立在线抽样

编号 T9-IND-ONLINE-01；目的：核验实际三层与双问题协议及重点边界；规模 30 条独立合成输入，串行执行。控制变量：同一拟提交源、生产构造器、当前模型设置、state 与 0.80/0.10；只加透明观测包装，不注入答案或调整策略。使用 `_build_orchestrator(CountingAudit())`，守卫禁止创建 MySQL 连接，无业务工具调用。

实测时间 2026-10-03 02:15:22–02:16:29 上海时间；30/30 完成，内存审计 30。本地 2、快模型 7、重型 21；实际快模型调用 28、重型 21。28 次快模型均一次请求同时提供 `intent` 与 `is_composite`，模型均为 `decision-model-preview`。覆盖十二类及礼貌业务开场、券类型、售后/FAQ、否定、有损、单目标多步骤、多目标、核销/到账/配送/优惠券写操作范围外边界。

按预设标签：意图 **24/27**，复杂度 **27/30**；三条多目标不强制主标签。`deal-find`、`deal-chain`、`coupon-chain` 意图不符；后两条及 `review-chain` 复杂度不符。`deal-find` 未明写“套餐”，有语义歧义，保留原预期和结果，不事后改标签。其他链路误判是明确的后续改进证据。本任务没有要求模型 100% 正确；这些已披露误判不构成本次测量交付阻塞。

## 亲跑命令与首次失败

Python 固定为 `C:/Users/caid0/anaconda3/envs/pinnT/python.exe`。工作目录为 `.runtime/task9-independent-20261003/-Demo-master`，`PYTHONPATH` 清空；全量时 `MOBILE_PROJECT_ROOT` 指向手机 HEAD 归档，使用新的私有 basetemp 和 `-p no:cacheprovider`。

```powershell
python -X utf8 -m pytest tests -q -ra --tb=short -p no:cacheprovider --basetemp=../pytest-complete
python -m pip install --dry-run --no-index -r requirements.txt
python -X utf8 -m compileall -q .
python -X utf8 -m pytest tests/test_cross_repo_contracts.py -q -ra --tb=short -p no:cacheprovider --basetemp=../pytest-mobile-zip
python -X utf8 tests/evaluate_local_exact_shadow.py --cases D:/project/-Demo-master/.runtime/task9-independent-20261003/-Demo-master/tests/data/group_buying_local_exact_shadow_v3.yaml --output D:/project/-Demo-master/.runtime/task9-independent-20261003/shadow-v3.json
python -X utf8 ../audit_task9.py
python -X utf8 ../live_sample.py
```

- 首轮在提供的 `task9-index` 路径亲跑：385 passed、20 skipped、1 failed，失败为 `test_health_identifies_new_source_and_protocol` 对目录名 `-Demo-master` 的既有断言；保留 `pytest.txt`。未修改源码，改用同树、符合目录约定的独立归档。
- 原生 tar 解包还出现两份 Agent 中文文件名异常及一份手机历史截图文件名乱码；改用 Git ZIP + Expand-Archive 完整解包。中间一次 386 passed 仅作过程记录；以完整 ZIP 文件核对后的全量 **386 passed、20 skipped（26.74 s）** 和手机 ZIP 契约 **34 passed（1.66 s）** 为最终证据。
- requirements dry-run 全部满足，未安装或修改共享环境；12 个相关生产模块从隔离快照成功导入，未初始化业务连接；全源码 compileall 退出 0，缓存写入私有目录。`git diff --cached --check` 退出 0。

## 证据、未测与交接

- [独立源码/配置/全指标校核](task9-independent-evidence/offline-audit.json)，SHA256 `bd86683d7e704cc3a528af6a28bd86ff2b5ea4b1cbd8dc83101bc5402063774d`。
- [独立在线逐条结果](task9-independent-evidence/independent-online.json)，SHA256 `b354714590f1886ff2c2ebebde09babcffd88f01c35585a3c40a12ac0490968e`。
- [独立影子结果](task9-independent-evidence/shadow-v3.json)，SHA256 `d34a79f74e3f9d5468de6160267372005364a7f1274687856f7fbac16ca4d0b0`。命令日志、辅助工具和首次失败保留于 `.runtime/task9-independent-20261003/`，无凭证输出。
- 20 项既有在线 opt-in 跳过不计通过：Agent live/E2E 5、Task2 夹具 7、Task2 页面 2、Task4 3、Task8 3。真实业务工具/MySQL/Android/Maestro、网络故障注入、全新环境安装及真实流量命中率/并发性能未测，不声称通过；本次没有后端/UI 改动，无须重装 APK 或重做 Task1–8。
- 主 Agent 提交时纳入本报告及三份新增合成证据，回写 EXP-020 的独立抽样/样本重叠/换行口径和任务提交号；未经本报告验证的产品或配置变更需要原验收者定向复验。当前 PASS 不能替代实际提交与计划闭合。

**验收结束：PASS，阻塞 0；环境已释放。没有遗留验收进程或独占设备/服务操作。**
