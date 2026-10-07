# Agent 团购分支合入 master：按步骤验收报告

日期：2026-10-07。执行者：同一个主 Agent。用户明确授权将 `codex/group-buying-protocol-service` 合入 `master`。

## 合并结果

- 原 master：`878c109e90e7b0490198d0f84c569b7cd1a30368`。
- 固定来源：`1e16d081b3d8aba3bae72c341af2f1149879406e`。
- 合并提交：`f453abbb0b3627c6b39afb4b2b20d90e2e3391e9`，双亲依次为上述目标和来源。
- 合并树：`cd6a2f6f95f2fbaded670ae53dcc4fb975f4cda3`，与来源树完全一致，无冲突、无业务源码修订。
- 后续文档提交只保存本计划与报告，不改变已验收源码树。最终提交号由本机 `closeout.json` 记录。
- 原开发目录仍在 `codex/group-buying-protocol-service`，原分支保留；没有远端推送，没有操作手机仓库的分支、服务或设备。

隔离验收工作区：`C:\Users\caid0\.codex\worktrees\agent-master-integration\-Demo-master`，由 Codex 托管 worktree 工具从 master 创建，随后在该工作区检出 master 准备合并。原工作区 `D:\project\-Demo-master` 未切换分支。

## 步骤结果

| 步骤 | 实际结果 | 证据 |
|---|---|---|
| M01 | 固定目标、来源和来源树；原状态已保存，三项已跟踪修改计算 SHA256 | preflight.json、original-status.txt、original-dirty-hashes.json |
| M02 | `git merge --no-ff --no-commit` 成功；候选树等于来源树 | candidate.json |
| M03 | 555 测试通过、20 在线条件跳过、0 失败/错误；153 个 Python 文件编译成功，应用工厂构造成功 | pytest-r1.txt、pytest-r1.xml、build.txt、build-r2.txt |
| M04 | 合并提交成功，双亲/树核对通过；原目录状态及三项修改内容摘要完全不变 | merge.json、preservation.json |
| M05 | 本报告与计划按精确清单保存；文档提交后的分支/树/原工作区复核另存收尾记录 | closeout.json |

## 实际命令与运行范围

Python：`C:\Users\caid0\anaconda3\envs\pinnT\python.exe`，3.10.19；pytest 8.4.2，typesafe-sdk 0.7.2。复用已配置环境，未安装或升级依赖。

候选源码工作区内执行完整 `tests` 集合：

```powershell
$env:MOBILE_PROJECT_ROOT='D:\project\phone-agent'
$env:RUN_AGENT_LIVE='0'
$env:RUN_TASK2_LIVE='0'
$env:RUN_TASK4_LIVE='0'
$env:RUN_TASK8_LIVE='0'
$env:PYTHONUTF8='1'
& 'C:\Users\caid0\anaconda3\envs\pinnT\python.exe' -m pytest tests -q -rs -p no:cacheprovider --basetemp '<证据目录>\pytest-temp-r1' --junitxml '<证据目录>\pytest-r1.xml'
```

实际命令使用下面所列绝对证据目录展开两个路径。退出码 0：`555 passed, 20 skipped in 39.37s`。显式配置手机主目录，因此两仓契约副本校验实际运行；不存在把缺少 MOBILE_PROJECT_ROOT 导致跳过算作成功。

20 项跳过按模块为：Agent 服务 E2E 4、Agent 在线服务 1、Task2 夹具 7、Task2 页面 2、Task4 浏览 3、Task8 支持 3。它们需要显式在线开关与真实服务/开发夹具，本次未开启；完整逐项名称和原因保留于 JUnit XML 和日志。跳过不等于在线业务验收通过。

构建验证：通过 `git ls-files -z '*.py'` 枚举精确候选的 153 个已跟踪 Python 文件，逐个 `py_compile.compile(..., doraise=True)`；实际导入 `service.app.create_app`，注入测试依赖构造应用，并断言 `/internal/v1/health` 与 `/internal/v1/agent/runs` 已注册。复验退出码 0。该操作不启动 lifespan、模型、数据库或 HTTP 监听，不冒充生产依赖连通性验证。

首次编译退出码 1：统一 PYTHONPYCACHEPREFIX 将目录映射后，历史深层路径的缓存文件过长，抛出 FileNotFoundError。只把编译产物改成证据目录中的短数字文件名，再执行全部文件与工厂验证，退出码 0。源码及验收标准未改；首次日志 `build.txt` 与复验 `build-r2.txt` 均保留。

合并前检查未暂存源码差异为空、暂存树仍等于固定来源树；提交后 `git diff --exit-code HEAD 1e16d08...` 退出码 0。合并后与候选逐字同树，因此复用该候选完整测试及编译证据，不在文档提交后重复相同业务测试。

## 分项结论与遗留项

| 维度 | 结论 |
|---|---|
| 需求符合性 | 已将指定分支固定已提交历史合入本地 master，保留合并边界及来源分支 |
| 代码质量 | 本次无业务修改；适用完整回归 555 通过，跨仓契约校验通过 |
| 实际运行 | 本地单元/组件及 HTTP 测试客户端链路通过；20 项在线测试未运行 |
| 源码可构建性 | 153 个 Python 文件编译、服务工厂导入和构造通过；没有重新构建产品容器 |
| 性能 | 本次不测性能，不新增模拟器、模型准确率或真机性能结论 |

来源中的 ASR 人工验证、真机性能及既有延期项保持历史状态，不因 Git 合并成为已完成。十三类重构仍是未实施方案；其未提交本地文档没有混入本次合并。后续十三类分支可以直接从新的 Agent master 建立，不再需要方案中“先纳入固定团购依赖”的临时步骤；该方案的全面修订属于后续实施准备。

## 本地安全证据

绝对证据目录：

```text
C:\Users\caid0\.codex\visualizations\2026\10\07\01a11696-99e6-75e3-9c6c-28708de72610\agent-master-integration
```

包含 preflight、candidate、pytest 日志/JUnit、两次编译日志、merge、preservation 与收尾 JSON。原目录的三项已跟踪修改（AGENTS、UI 规格、Chroma 数据）SHA256 和全部未提交路径状态已复核；没有向提交加入原私有配置、模型权重、APK、日志正文或测试凭证。
