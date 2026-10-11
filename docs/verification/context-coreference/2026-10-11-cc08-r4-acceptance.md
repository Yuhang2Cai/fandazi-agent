# CC-08 质量阻塞修复按步骤验收

本报告由同一个主Agent开发、自测、冻结和验收。基准已提交`00c242350127cf7d984931c35aefb098ea0d1506`；本轮增量尚未提交，不代表已合入master。

## 冻结与步骤

- 原240金标和所有失败结果保持不变。v3首次留出覆盖35/45=77.78%失败，只能用于诊断；v2在在线调用前因重复废弃。
- 新v4语料2026-10-11 10:47冻结，40校准/120留出，manifest及文件SHA见`tests/fixtures/context-quality-v4/manifest.yaml`。出现序号协议在调用前固定，模型只能输出精确原文与一基序号，由程序定位Unicode区间，原有候选、类型、来源、方向、冲突和阈值校验继续执行。
- CC-08.3-A校准：27真实请求全200，准确35/35=100%，覆盖26/27=96.30%，澄清9/9=100%，unsafe=0；prompt/completion33811/3747。达到冻结98%/80%/95%门槛。
- CC-08.3-B冻结：10:49:55写入`cc08-policy-r4.json`，策略SHA`62ea590c7942381f5dc0ba91a2ca536000cbc5c64c958d6a563238148d86ee46`；固定模型qwen-plus-2025-12-01、阈值0.98、并发1、预算和四个源码文件摘要。此后首次留出期间未修改策略或答案。
- CC-08.3-C首次留出：54真实请求全200，准确52/52=100%，覆盖43/45=95.56%，必要澄清33/33=100%，unsafe=0；候选召回54/54，无谓澄清2/87，prompt/completion70201/5771，预算及在线观测完整。结果`tests/results/cc08-quality-v4-heldout-r1.json`；调用命令见统一实验记录。
- CC-08.3-D隔离复验：r3首次116通过/2失败，预算模块归档变为CRLF导致SHA漂移，Agent正确拒绝启动。修复`.gitattributes`及归档属性、显式覆盖全部策略文件，策略原始字节仍与在线冻结一致。r4隔离树SHA`6a80c9465ffd90c3f3eb84457b84c0601c6083b4565ddb0aaccab059eac3e730`，定向93通过、0跳过、退出0，27.16秒；证据`.runtime/context-coreference/cc08-r4-isolated-accept2.log`，首次失败保留`cc08-r4-isolated-accept.log`。实际服务从r4启动成功，未绕过发布门槛。

验收命令：在`.runtime/cc10-candidate-r4`设置任务PYTHONPATH与CONTEXT_TEST_MYSQL_ENV后运行`python -m pytest tests/test_context_quality_gate.py tests/test_context_model_wiring.py tests/test_synthetic_binding_guard.py tests/test_reference_occurrences.py tests/test_coreference_model.py tests/test_context_quality_repairs.py tests/test_context_execution.py tests/test_context_interpretation.py tests/test_context_latency_metrics.py -q --basetemp=<本任务唯一目录>`。原工作树接线/保护/真实DB组合50通过证据可复用：对应生产策略字节一致，隔离93项再次包含相关测试。测试使用明确的合成边界，不当作真实Spring端到端。

## 五项结论与边界

需求符合性：候选内绑定、必要澄清、精确出现位置及公开来源满足本轮冻结门槛；CC-08质量阻塞解除。代码质量：安全/拒绝门槛定向通过，发布清单需核对金标、报告、策略与配置，不能仅凭passed布尔启用。实际运行：在线模型首次留出已实测，真实业务链路继续由CC-10验收。源码可构建性：r4隔离编译与上述测试通过；最终拟提交树还须CC-11复核。适用性能：已记录模型调用和token成本，三档业务性能尚未测，不宣称达标。

准确率Wilson区间约[93.12%,100%]，覆盖率约[85.17%,98.77%]，澄清约[89.57%,100%]。同一合成场景家族有相关性，仅满足计划的点估计门槛，不能推导真实用户生产98%准确率保证。默认四开关仍全关闭；合成验收启动时仅本地dianping_intent及明确登记的完整user/session/epoch可调用绑定模型，生产留存与真实用户历史发送不在本次交付授权内。CC-10、CC-11及合入master均未完成，合并前仍需本次明确同意。
