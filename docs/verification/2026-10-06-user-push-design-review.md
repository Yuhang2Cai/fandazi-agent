# 用户 Push 技术方案核查记录

日期：2026-10-06。范围：用户请求“给用户做 push 推送的技术方案”。同一主 Agent 完成资料调查、设计和核查，没有另派 Agent。

## 前置与范围

根仓前置 `aa8d1ec8683b631b203e511bd38f60ee7fa16e7c`；手机仓核对提交 `0aad72a325465f35eeb5437f38e1495bcdae7fe8`。沿已提交 Manifest、Gradle、Spring Maven、登录、Agent 历史/SSE、团购订单、退款与券服务检查；不采用私人工作区修改作为功能交付依据。

本轮仅拟提交：

- `docs/architecture/2026-10-06-user-push-technical-design.md`
- `docs/verification/2026-10-06-user-push-design-review.md`

既有根仓三个跟踪文件修改（AGENTS、UI 规格、Chroma 数据库）及全部其他工作区资料保持原状；手机仓只有只读查询。本次没有变更 Kotlin/Java/Python 产品源码、依赖、迁移、运行设备、业务数据库或服务。设计核查脚本及安全摘要位于忽略目录 `.runtime/push-design/`，不进入提交。

## 核查动作与状态

| 编号 | 固定核查内容 | 当前结果 |
|---|---|---|
| D-P01 | 对照已提交技术栈、实际模块与既有登录/SSE 能力 | 已核对，方案区分现有能力和拟新增能力；原旧外卖自动化不作为当前团购推送事实 |
| D-P02 | 技术事实引用官方第一方资料 | 已查阅 Android、Firebase、极光与个推官方资料；部分极光页面直接打开超时，相关条件另经官方站点检索结果核对；账号合同/正式权限待实施核实 |
| D-P03 | 人工逐节检查事务、去重、账号隔离、离线退出、点击鉴权和强停边界 | 已检查；明确供应商接受不等于展示、事务写入代价、通用外部文案及地址归属验证要求 |
| D-P04 | 实际核查静态结构、相对链接、官方域名、固定步骤和原改动摘要 | 已运行，通过；10 项静态检查均为 true，15 个去重官方链接；原三个修改的字节摘要及原空暂存保持 |
| D-P05 | 精确拟提交树仅含两份文档，隔离导出与 Git 空白检查 | 已运行，通过；两份指定文档增量、空白检查退出 0；D 盘隔离归档字节与候选 Git blob 相同 |

实际核查命令：`python .runtime/push-design/verify_document.py verify`（退出 0）；`python .runtime/push-design/verify_document.py proposal`（最终退出 0，内部精确树 `git diff --cached --check` 与归档退出 0）。安全证据：`.runtime/push-design/baseline-safe.json`、`verification-safe.json` 及 `proposal-safe.json`；最终拟提交树以该安全结果为准，文档回写后重跑核查，不在正文嵌入自身提交摘要。

首次隔离归档核查退出 1：Windows 默认自动换行使归档输出 CRLF，Git blob 为 LF；逐字节比较失败，规范化换行后内容相同，不是方案正文不同。保留 `proposal-first-failure.tar`；归档命令显式设置 `core.autocrlf=false` 后重新执行，实际归档字节与 Git blob 完全一致。没有修改全局 Git 配置，也没有把首次失败写成通过。

## 五项结论的证据边界

| 维度 | 结论 |
|---|---|
| 需求符合性 | 已形成面向当前项目的技术方案，覆盖选型、触发、数据/API、绑定与注销、发送/回执、Android 权限/点击、运维和六阶段验收 |
| 代码质量 | 本轮无产品代码变更；评估的是架构决策和职责边界，不能声称新代码测试通过 |
| 实际运行 | 已执行只读源码检查与官方资料调查；推送 SDK、API、厂商开通、真实发送及 Maestro 均未运行 |
| 源码可构建性 | 本轮文档增量不改变产品源码，未重新运行 Android/Spring 构建；文档隔离导出另列结果，不当作新增功能可构建证据 |
| 性能与触达 | 全部未测；文中的队列耗时、样本量和 TTL 是拟议目标，正式数值与条件待 P-S01 冻结后实际验收 |

方案不勾选 P-S01–P-S06，不改变 Task18 人工 ASR、许可与正式性能遗留。投产前置包含厂商资质/签名/正式权限、数据处理选择、可证明地址归属、确认 UI、目标真机和供应商回执能力。没有向真实用户发送任何通知。

技术方案见[用户 Push 推送技术方案](../architecture/2026-10-06-user-push-technical-design.md)。
