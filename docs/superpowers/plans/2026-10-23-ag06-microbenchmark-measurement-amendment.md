# AG06 微基准测量修订实施补充（r2 草案，未生效）

> 执行者：同一主 Agent 使用 `executing-plans` 顺序实施，不派子 Agent。用户明确确认本修订后才能进入 MR-01；当前“继续”不自动等于批准改变已冻结的验收口径。

**目标：** 对微秒级纯 CPU 投影建立可复核的批次均摊成本测量，同时保留单次尾延迟、完整正式性能矩阵及全部安全、质量和交付门槛。

**架构：** 仅在 AG06 受信验收驱动新增版本化微基准测量器及原始数据校验器。生产投影、模型、业务工具、Phone 和事务均不改。r1 文件、失败结果及原始慢样本保持原样；批准后的 r2 使用新完整规格、计划、清单及冻结身份。

**技术栈：** Python 3.13、pytest、ThreadPoolExecutor、perf_counter_ns、现有真实 MySQL/Spring/Agent 性能驱动。

**规格：** [测量修订草案](../specs/2026-10-23-ag06-microbenchmark-measurement-amendment.md)、[原 r1 规格](../specs/2026-10-23-ag06-latency-resource-design.md)、[原 r1 实施计划](2026-10-23-ag06-latency-resource-implementation.md)。本文件不替代原 49 步，也不将 08.2 勾选为通过。

## 全局限制与文件边界

- 正式投影：每组 10 批预热、100 批正式，每批固定 1000 次真实调用；事件数 20/100/500，并发 1/5/20。正式相对指标为批次墙钟除以 1000 后的 P95，至少两批退化超过 10% 阻塞。
- 全部 100000 次单次正式时长单独保存；绝对单次 P95≤1000ms，最大值另列。保持默认 GC 与 CPU 亲和性，不删慢样本、不缓存结果、不自动减小批量、不用补跑掩盖异常。
- MySQL 快照、只读恢复 HTTP 的 10+100、单次 P95 和原相对门槛不变。在线 18 格、216 预热/648 正式、首内容 30/30/45 秒、终态 90/120/180 秒、两批 15% 门槛和业务/安全/错误零不变。
- 没有可用内存固定门槛；实际异常和资源泄漏仍阻塞。最终全量、精确源码隔离构建、真实模型/工具/服务/权威回读、适用 APK/Maestro/Figma 及合并前询问继续必需。
- AG06-B01 生产首次创建会话的并发死锁仍是单列问题，本修订不声称修复。

| 文件 | 职责及修改边界 |
|---|---|
| `tests/ag06_performance/microbenchmark.py`（新增） | 批次执行、单次原始计时、错误保留、正式配置校验、原始记录重算；不导入生产实现，不操作数据库 |
| `tests/ag06_performance/test_microbenchmark.py`（新增） | 调用数、预热隔离、异常、非法数据、双指标门槛和配置不可缩小的回归 |
| `tests/ag06_performance/local_worker.py` | 投影按清单版本选择新测量器；快照和每次真实完整性断言保持 |
| `tests/ag06_performance/local.py` | 相对与绝对指标分别读数；拒绝缺行、伪分母和只保存汇总的结果；r1 重放不变 |
| `tests/ag06_performance/manifest.py`、`cli.py`、`runner.py` | 明确绑定 r2 清单、测量策略、源码及规格身份；拒绝混合冻结，保留 r1 命令重放能力 |
| `tests/ag06_performance/test_manifest.py`、`test_local.py` | 新旧模式边界、摘要漂移、实际 worker 参数与门槛回归 |
| `tests/fixtures/ag06-latency-resources/manifest-r2.yaml`、`r2-implementation-frozen.md`（新增） | 新版本全文绑定与完整原字节计划，控制提交和观测补丁仍为原值 |
| `config/acceptance/ag06-thresholds-r2.yaml`（新增） | 明确版本化局部统计定义，其余数值与质量/安全门槛逐项不变 |
| `docs/superpowers/specs/2026-10-23-ag06-latency-resource-design-r2.md`、`docs/superpowers/plans/2026-10-23-ag06-latency-resource-implementation-r2.md`（批准后新增） | 完整 r2 规格及 49 个原步骤；只修订 08.1/08.2 的采样、指标身份及其引用，已通过证据逐项写限定复用 |
| `docs/verification/ag06-latency-resources/ag06-08/acceptance.md`、`docs/experiments/intent-routing-experiments.md`、`docs/TODO.md` | 新旧结果、批准位置、过程失败、共享检查点及未完成项；不覆盖其他任务记录 |

## MR-01：授权和版本冻结边界

- [ ] **MR-01.1 核对本次明确批准。** 动作：记录用户对本草案的答复和允许范围；核对 Agent `73fb655a5bd30a355f6179a3ff96913778fdf197`、Phone `c20b94adab647305c63014001851d0453d80abc3`、原 master 和原未提交文件。通过：授权明确仅涉及统计修订，未包含合入 master。证据：报告中的原话及源码检查点。未批准不修改正式测量代码或 r1 标准。
- [ ] **MR-01.2 创建 r2 全文与版本清单。** 动作：从原 r1 规格/冻结计划创建上表 r2 文件，对照全部 49 条只变更测量定义及引用；记录 `inner_iterations: 1000`、`warmup_batches: 10`、`sample_batches: 100` 和双指标名称。通过：r1 全文摘要不变，r2 与本补充一致，全部其他门槛逐项相同。证据：完整 diff、SHA256 和规格覆盖表。
- [ ] **MR-01.3 建立清单失败及通过证据。** 动作：先测 r2 未识别、摘要漂移和混合冻结的指定断言，再实现严格版本绑定。通过：r1 原清单仍可加载；r2 仅接受完整批准文件，999 次/99 批/未知策略/旧冻结混用均在模型请求前拒绝。证据：红/绿命令、退出码和 JUnit。

清单修改采用两个显式 schema，不将 r1 允许键悄悄放宽。`load_manifest(path, *, root=None) -> dict` 保持入口签名；r2 返回明确的 `local_measurement` 策略。`freeze_sources(...)` 将策略与文件摘要保存到新冻结；运行时与清单逐项比较。正式命令不增加可缩小正式分母的参数。

## MR-02：真实批次执行和原始数据

接口：`measure_micro_operation(operation, *, warmup: int, samples: int, concurrency: int, iterations: int) -> dict`。只接受正整数和可调用对象。返回 `warmup_batches`、`sample_batches`、`errors`；每批有 `batch_index`、`wall_ms`、`operation_ms`、`completed_iterations`，每次确实调用传入函数。异常保留已完成记录、异常类型和所在批/调用序号，不写敏感异常载荷，不补跑。每批作为一个工作单元交给固定工位池，批内串行执行；工位等待不进入批次墙钟。

- [ ] **MR-02.1 写调用计数和预热隔离红测。** 动作：添加下例和异常中断测试并运行。通过：失败原因来自缺少测量器或指定行为，不将 import/环境错误当作有效红测。证据：pytest 原输出。

```python
def test_批次保持全部调用且预热不进入正式分母():
    # 小参数只用于测量器单元测试；正式策略仍固定每批1000次。
    calls = []
    result = measure_micro_operation(
        lambda: calls.append(True), warmup=1, samples=2, concurrency=1, iterations=3
    )
    assert len(calls) == 9
    assert len(result["warmup_batches"]) == 1
    assert len(result["sample_batches"]) == 2
    assert sum(len(row["operation_ms"]) for row in result["sample_batches"]) == 6
    assert result["errors"] == []
```

- [ ] **MR-02.2 实现批次测量器。** 动作：使用 `perf_counter_ns()` 同时记录批总墙钟和每次调用墙钟，全部数据转换为 ms；保持生产完整性断言和默认 GC。通过：固定调用数、工位数、每批长度正确；异常时保留部分批而非成功记录；C1/C5/C20 的工位池行为有测试。证据：完整测量器测试、退出码、中文注释检查。
- [ ] **MR-02.3 校验原始记录并重算双指标。** 动作：实现 `validate_micro_result(result: dict, *, warmup: int, samples: int, iterations: int) -> dict`；逐批核对唯一序号、调用数、有限非负计时，重算均摊 P95、单次 P95/最大值，不信任传入汇总。通过：缺批、缺一次、重复序号、NaN、负值和伪造摘要均失败；完整全部原始慢值保持。证据：定向红/绿及数据完整性反例。

关键公式：`batch_amortized_ms = wall_ms / iterations`；相对判定用 100 个该值的原 quantile 定义；绝对判定将 100 批 `operation_ms` 完整展平成 100000 个值后求 P95，不能用批均值替代。

## MR-03：worker 与门槛集成

- [ ] **MR-03.1 接入投影版本分支。** 动作：`local_worker.py` 从已核验策略接入 MR-02，每次 `_project` 后仍核对事件数和 source_gap；快照代码继续原 `measure_operation`。通过：两边相同驱动，20/100/500 各 10/100 批×1000，原快照 10/100 单次不变；输出模式、统计名称和源码根身份明确。证据：worker 定向测试和控制/候选同源驱动收据。
- [ ] **MR-03.2 分离评分器输入。** 动作：`local.py` 将 `projection:*:batch_amortized_p95_ms` 用于 10% 相对比较，`projection:*:individual_p95_ms` 用于≤1000ms；快照/恢复沿原值。通过：伪造“均摊很快、单次 P95 超时”的完整原始数据仍失败；相对两批超限仍失败；边界值按原严格大于规则。证据：测试中的明确门槛反例和完整 QA 消费者组。
- [ ] **MR-03.3 精确源隔离验证及提交。** 动作：保存红/绿首失败，规范 Git blob 导出拟提交树，只从隔离根和固定第三方依赖 compile/import、运行 QA；核对产品目录/Phone 未变及默认 Backend 工厂分支不变。通过：目标组无失败/错误/跳过、精确源可构建、敏感扫描和 diff 检查通过。证据：候选树、命令、退出码、收据、精确提交和共享同步。

## MR-04：新实现重复性验证

- [ ] **MR-04.1 固定 A/A 诊断计划后运行。** 动作：使用正式 r2 测量器，两份源各 C1/C5/C20、三批 AB/BA/AB，每个 worker 实测三个投影事件数，同一对两标签使用同源/配置；共 36 个 worker，不执行昂贵在线矩阵。通过：全部原始调用和统计完整、无错误；对每源/并发/事件数，既不能有两批 B/A>1.10，也不能有两批 B/A<0.90；每对值均披露。证据：运行前计划、完整输出、原始数据及资源条件。任一指标不满足则测量仍受阻，停止依赖它的正式矩阵，不抽选更多轮改变结论。
- [ ] **MR-04.2 核对可解释性与开销。** 动作：报告批次与单次时长、仪器/循环开销、工位、默认 GC/亲和性、数据和源身份；明确均摊成本不是用户尾延迟。通过：没有把诊断变成正式样本、没有用关闭 GC 或隐藏慢值换稳定。证据：单独 A/A 报告；100事件/C1 的旧诊断原型只作设计依据，不替代本步。

## MR-05：继续原 AG06-08 和 09

- [ ] **MR-05.1 全新冻结和局部完整 18 格。** 动作：冻结已提交精确候选、r2 全文及清单、固定工具/数据/网络/缓存/编译和 CPU 仪器；重新执行完整局部矩阵。通过：18 格全部功能/资源/相对/绝对门槛通过，原 r1 成功格不拼接；失败保留并按新冻结复验。证据：新 freeze、18 格原始行、资源/时长、退出码和 08.2 报告。
- [ ] **MR-05.2 新外部冒烟后在线完整 18 格。** 动作：重新检查当前模型可达性/双边少量真实优惠券与业务零回读，然后按原三并发×三批 AB/BA/AB 执行。通过：216 预热/648 正式及全部原门槛；不挪用局部或预检样本，不继承 AG05 性能豁免。证据：在线原始行、实际模型/工具/服务与双库核查、完整评分及 08.3 报告。
- [ ] **MR-05.3 原 08.4—09 闭合。** 动作：完成归因、阶段 C、最终适用全量、精确源码隔离构建、证据复用复核及五维报告；回写进度、实验、APK/自有资源清理。通过：每个原必需步骤均有有效通过证据，旧失败和 AG06-B01 如实保留；性能未过不勾完成。证据：最终源码、全部报告、共享摘要、清理收据。完成后再向用户询问该次双 master 合并，批准前不合入。

批准后的受信命令形态（在相应环境变量和私有配置已核验后运行）：

```powershell
python run_python.py -m tests.ag06_performance.cli validate --manifest tests/fixtures/ag06-latency-resources/manifest-r2.yaml
python run_python.py -m tests.ag06_performance.cli benchmark-local --manifest tests/fixtures/ag06-latency-resources/manifest-r2.yaml --freeze candidate-freeze-r2.json --output local-r2-formal/result.json
python run_python.py -m tests.ag06_performance.cli matrix --manifest tests/fixtures/ag06-latency-resources/manifest-r2.yaml --freeze candidate-freeze-r2.json --output online-r2-formal/result.json
```

这里的 `run_python.py` 是任务私有启动包装器，实际绝对路径和独占输出目录在运行前写入冻结收据，不从聊天或源码读取密钥。正式全文和原始证据冻结后，进度只写报告，退出冻结再回写活动计划。

## 草案自审结论

已将修订规格第 1—6 节映射到 MR-01—05；数据保留、双指标、防缩样、版本边界、重复性、原完整局部/在线矩阵及最终交付均有明确通过条件。所有步骤当前未执行、未勾选；没有将此次草案提交当作验收口径批准。
