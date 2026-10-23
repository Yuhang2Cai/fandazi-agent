# AG06-00 范围、基线与前置验收

日期：2026-10-23。执行者：同一主 Agent。用户已授权按 r1 顺序实施，合入 master 前另问。本报告只判定开工前置，不代表模型质量或性能通过。

## 输入身份与范围

- Agent：分支 `codex/ag06-latency-resources`，开工 HEAD `5b6daf5cfa63a5fa1c2a983573ad40037db75e36`，树 `3291aa16b15cd0a2b2b1dc4884e78f9409de2c59`；master `81dbbdd6bc479cb5b098abc7e24d6b710306563f`。已是隔离工作树，无原未提交改动。
- Phone：master/HEAD 均 `1dd17b02cfc35082e93fbfc31b0ef84ddd547e90`，tracked 干净；当前不改仓库。复用 AG05 工作树同提交的已编译后端测试桥，沿源提交核对，不宣称新构建。
- 两仓未配置 remote。共享目录仍在原分支，已有 AGENTS、实验文档、UI 规范、Chroma 库及未跟踪资料保留。
- 完整规格 SHA256：`797ea5ce5a022cf93731f9d6db856add9f040831d0fc3eb7733252a06f7813b0`。规格保持规划提交原文；本轮只改进度、报告和共享待办。
- 独占服务端口 8116/8117；数据库为 Docker ag05-mysql 的 127.0.0.1:13326：Agent dianping_intent、Spring fandazi_ag03_tl09_r1。旧测试记录不删，仅用本轮新合成账号和独占白名单。未操作共享 8080/8091 或其他旧重启容器。

## 步骤与证据

| 步骤 | 结果 | 本轮证据与通过依据 |
|---|---|---|
| AG06-00.1 | 通过，新运行 | 核对授权、两仓 HEAD/master/tree/dirty、隔离目录和无 remote；基线与 r1 一致，无需改规格 |
| AG06-00.2 | 通过，新运行及限定复用 | Python 3.13.5、11 项模块、JDK21/Maven/ADB/Maestro 可用；两库 MySQL8.0.44 实连，表数20/47；实际启动 Spring 和当前源码 Agent，权威数据库与 Agent sourceRoot/entryPoint 核对成功，自有服务随后停止 |
| AG06-00.3 | 通过，新核查 | r1 R1—R9、S01—S12、12旅程、18格、三批、质量分母与49步逐项对应；机器动作由01实现，尚未运行 finalize；AG05 accepted_debt 不作为 AG06 自动豁免 |
| AG06-00.4 | 通过，新运行 | checkout-index 隔离三份文档，文本一致、规格完整 SHA 不变；diff --check退出0，精确提交后继续01；不运行无关产品全量或APK |

命令 `python .runtime/acceptance/ag06-latency-resources/ag06-00/preflight.py` 退出 0，证据 `preflight.json`。命令 `python .runtime/acceptance/ag06-latency-resources/ag06-00/service_preflight.py` 退出 0，证据 `services.json` 及私有进程目录。凭据只存在 Git 忽略配置，不输出值。

实测开工可用内存约 3.96GB；仅作为读数，不设开工门槛。物理设备 V2243A 已连接；APK SHA256 与 AG05 已验证包 `7c72249b4acb6176e44f5887d6723c860a60879410e0b9c55bf0efdc22e52a77` 一致。此处只核对存在性与身份，Maestro/解锁安装/新后端 UI 仍待07，不以连接成功算 UI 验收。

## 验收选择与五维结论

| 维度 | 本任务结论 |
|---|---|
| 需求符合性 | 基线、隔离、范围、前置和映射通过；开发按01继续 |
| 代码质量 | 无产品源码修改；新运行脚本仅在忽略证据目录 |
| 实际运行 | 真实双库与 Spring/Agent 启动/健康/来源核对通过；模型请求0，不声称模型连通或业务通过 |
| 源码可构建性 | 本任务为进度/报告改动，适用文档隔离核查；已有后端产物按同源限定复用，后续修改使受影响证据失效 |
| 性能 | 本任务不适用；未启动正式矩阵，历史 C5/C20 债务保留 |

静态工具存在性复用环境，但在线状态本轮重新读取。后续01先跑12条真实小冒烟，再诊断，稳定候选在08完成正式矩阵。当前没有新的阻塞；所有必需功能、安全、质量、UI和性能验收均保留到对应任务。
