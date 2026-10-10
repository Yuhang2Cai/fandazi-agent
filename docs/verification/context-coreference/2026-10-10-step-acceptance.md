# 上下文与指代重构按步骤验收

执行人：本会话主 Agent；开始日 2026-10-10。未合入 master，未切换共享部署。

## 开工检查点

- Agent 基线 `7487751815a1c8166271f3892ad10f8a35f69c1a`，隔离分支 `codex/context-coreference`，目录 `C:/Users/caid0/.codex/worktrees/context-coreference/-Demo-master`。
- Spring/Android 基线 `3e5096b951a752d2d93a87b75dd6f8d745dbddbc`，同名隔离分支，目录 `D:/project/phone-agent/.worktrees/codex/context-coreference`。
- 原 Agent 聊天目录是旧功能分支，保留既有 AGENTS、UI、Chroma 和未跟踪资料。只将本轮规格、计划和 TODO 三份文档复制到新工作树；原 phone master 的未跟踪资料不移动。
- 共享监听 8080/8091 与 ADB 5037 已在运行，均不作为本任务独占服务，不停止。后续本任务服务拟使用空闲 8083/8093，设备待登记，不复用正在实验的模拟器。
- Python `C:/Users/caid0/anaconda3/python.exe`，显式 `PYTHONUTF8=1`；JDK `D:/software/AdroidStudio/jbr`；Maven `D:/software/IntelliJ IDEA 2025.2.4/plugins/maven/lib/maven3/bin/mvn.cmd`。pytest 使用本任务 `.runtime/context-coreference` 内独立 basetemp。

## CC-00 验收记录

源码/预期范围为本轮规格、计划、冻结接口说明、合成数据生成器、三个语料文件和数据契约测试；没有业务实现改动。摘要以 `cc00-freeze.json` 为准。先固定预期，再执行数据契约验收；语义解析实现尚不存在，不将语料结构检查当作模型质量通过。

| 步骤 | 状态 | 动作与实际证据 |
|---|---|---|
| CC-00.1 | 通过 | 两仓核对 master 后建立隔离 worktree 和同名分支；新树无既有业务 dirty。原目录不切换。 |
| CC-00.2 | 通过 | `2026-10-10-frozen-contracts.md` 固定类型、2.1 新字段与 2.0 恢复边界；`conversation_context.yaml` 默认关闭，空预算 profiles 不允许启用。Java 编码修正由 CC-01 实现。 |
| CC-00.3 | 通过 | 合成场景 80/40/120，共 240；每类 18 例及 6 个额外场景，原始字节摘要、候选来源与预期工具完整。 |
| CC-00.4 | 通过 | 质量分母、覆盖/澄清/安全门槛及 1/5/20 性能条件固定；CC-S01 至 CC-S07 映射任务及定向场景。在线模型与性能尚未运行。 |
| CC-00.5 | 通过 | 数据标签与 `INTENT_NAMES` 相等；每类开发和留出均至少 3 例，17 工具名和查询禁写校验通过。未确认限制明确为 candidate，不冒充有效约束。 |

初次 pytest 因系统默认 GBK 读取配置失败，属于环境错误；设置 UTF-8 后，缺少 manifest 触发指定两条断言，2 failed，见 `.runtime/context-coreference/cc00-red.log`。补齐数据后结构自测 2 passed；人工复核修正投诉错标、拒绝全部指代及历史停点不一致，然后重新冻结。最终数据验收命令及退出码见 `cc00-acceptance.log` 和冻结清单。

Agent 基线首次运行 573 passed/20 skipped/37 errors；37 个错误均来自系统 pytest 临时目录拒绝访问，不能记为代码失败或通过。改为本任务 basetemp 后原 610 passed/20 skipped/1 warning，30.50 秒，证据 `.runtime/context-coreference/baseline-agent-r2.log`；跳过项不计通过。数据契约两项独立新增，不混入基线分母。

## 后续步骤

CC-01 至 CC-11 尚未验收，不据以上基线勾选。实时结果在对应任务冻结后追加。生产留存、模型绑定、在线质量和性能均未验证；只有全计划必需步骤通过后才询问合入 master。

CC-00 最终验收：`python -m pytest tests/test_context_fixture_contract.py -q --basetemp .runtime/context-coreference/cc00-final-tmp`，退出码 0，2 passed/1.51 秒。精确隔离快照同测退出码 0，2 passed/1.54 秒；`py_compile` 两个新增 Python 文件退出码 0，证据 `cc00-isolated-build.log`。冻结 9 个输入文件，清单 `cc00-freeze.json`。Spring 基线 `mvn -B test` 退出码 0，202 tests/0 failures/0 errors/0 skipped，43.378 秒，证据 phone 工作树 `.runtime/context-coreference/baseline-spring.log`。本阶段不修改 Android，未构建新 APK。退出冻结后回写 CC-00 五个状态；在线结果不据此通过。
