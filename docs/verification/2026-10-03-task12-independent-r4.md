# Task12 R4 独立复验报告

日期：2026-10-03。唯一原独立验收者延续 R1/R2/R3；所有主自测仅作为修复背景，不作为独立通过依据。

## 结论

**最终 FAIL；开放阻塞 1 项：T12-IND-04。** T12-IND-01/02/03 已分别独立定向验证关闭，但完整 99 尚无一次从头自然退出 0。本轮未通过任务验收，不允许据此 checkoff 或声称 Task12 已完成。

| 验收轴 | 结论 | 依据 |
| --- | --- | --- |
| 需求符合性 | FAIL | 活动 Figma 134:2、135:2 成功状态主体结构不符；其余未测不冒称通过 |
| 代码质量 | FAIL（限定 UI 状态实现） | 两 Fragment 使用系统 AlertDialog 替代已确认成功结果构图；静态测试/构建与新控制链检查局部通过 |
| 实际运行 | FAIL / 未完成 | 主链真实购买等段已完成，发现 UI 阻塞后受控中止，控制端 exit 1；副链/公开评测未运行 |
| 交付源闭合 | PASS（源码与构建证据范围） | 新 INDEX 全量隔离导出、2,015 文件 ZIP/blob/磁盘核对；产品不变部分复用原独立构建，正式 Maestro 19 引用闭合；不等于运行验收通过 |

## 新阻塞 T12-IND-04

134:2（UI-20C 反馈已提交）与 135:2（UI-19R 评价已发布）的实际最新 APK：原可编辑表单仍在背景，叠加灰幕及原生系统 AlertDialog。Figma 要求成功标识、结果标题/说明和全宽主返回按钮构成的成功结果主体。这是状态结构差异，不是允许的小尺寸/颜色偏差。

真实反馈和评价已写入，返回帮助/订单操作均已成功，**不将本缺陷描述为未提交、假数据、不能返回或错误业务确认**。不要求增加独立路由或更改 Figma；可在既有页面实现已确认结果状态。

- 对照证据：[反馈成功并列图](pairs-support-r4.png)、[评价成功并列图](pairs-review-r4.png)。参考图为本轮只读获取的 `figma/134-2.png`、`figma/135-2.png`。
- 真实截图：`main-r4/2026-10-03_094207/group-buying-99-full-regression/takeScreenshot/complaint-submitted.png`、同目录 `review-submitted.png`。
- 隔离源码：`source/phone/android-app/app/src/main/java/com/fandazi/app/feature/support/ComplaintFragment.kt:222`、`feature/review/ReviewFragment.kt:109`；规范依据为 Agent `docs/ui-design/ui-design-spec.md` 的 UI-19R/UI-20C 与 Phone `active-states.json` 两活动状态。
- 本轮第一次精确对照这两个成功 Frame；纠正 R2 对 UI20C 的局部判断，原 R1/R2/R3 报告、失败和日志全部保留，不回写历史。

## 冻结版本与复用

Agent HEAD `563f3a6a9b03270f204799701d88a2490a9af685`，INDEX `0ef79c33bb592110a786ce73fdc0ff9ecd68fbb3`；Phone HEAD `e3687a6d81436df6fc576397c4d7b4473ebeb15d`，INDEX `91c3f5f8ea430362302d6dd29c13a46398581b89`。结束再次核对 INDEX 与两仓原巨大 dirty 状态未变，未 stage/commit/修改源码配置文档。

新目录 `source/-Demo-master`、`source/phone` 均从当前 INDEX 独立导出，预存目录拒绝覆盖。`source-audit-r2.json` 是 R4 实际批量清单（沿用辅助文件名，不是 R2 运行）：Agent 290、Phone 1,725，失败 0；仅允许 Git Windows 换行属性引起 CRLF→LF 字节规范化，ZIP 与实际文件字节一致。

Agent ZIP SHA256 `26e951ebb566f66e3e2de2b016c12a3e6537eeffc3e7257e4c6dd4104bdfd248`。
Phone ZIP SHA256 `21eb4311355f3b9a5c857f1f4b52bf3f746a4ffe7928eb2b4d688a8dbd744ac2`。

与 R3 比较，Phone 只变 `maestro/group-buying-03-purchase.yaml`、`scripts/Run-FullRegression.py`；Agent 只变开发记录及 R3 历史报告。实际逐 blob 差异见 `reuse-and-fixture-check.json`，Android/后端/Agent 产品、配置及构建依赖未变，故不无理由重跑：

| 原独立证据 | 本轮复用数 | 边界 |
| --- | --- | --- |
| R1 Agent `pytest-r2.log` | 421 passed / 20 skipped，exit 0 | 跨仓适用测试开启；service E2E 4、service 1、Task2 fixtures 7、Task2 pages 2、Task4 browse 3、Task8 support 3 条条件跳过另列，跳过不是通过 |
| R1 `maven.log` | 160 passed | 67 个退役测试排除，不算通过，无跳过/错误 |
| R3 `gradle.log` 及构建产物 | Android 179；lint 0 error / 637 warnings；assemble exit 0 | 637 警告仍记录；使用原独立构建 APK，不使用主构建 |
| R2 guard 3 项 | 可复用，但本轮另亲跑 3/3 | 新 runner 影响控制链，实际重跑 exit 0 |
| R1 隔离 Compose 真实 build/up | 产品镜像复用 | 本轮 63 个 Agent 镜像代码文件与交付源匹配；原 readonly init、固定项目、默认配置未变 |

本轮安装/设备 APK SHA256 均为 `bd4c88c142fe3cb0656c99d19c6d3a997fa47c2fe2ee6458db19687d2f7b7a5d`；正式 runner 卸载 `com.fandazi.app`、`com.dirror.music` 后安装该 R3 独立产物，结束旧音乐包不存在。必要代码资源/build/docker 静态闭合沿 R1 原独立清单复用，新增控制链 19 个递归 Maestro 文件引用本轮解析缺失 0，不依赖未提交 browse-api 或延期 QR 导航。

## 本轮亲跑

下列均从 R4 隔离源或私有核查辅助实际执行，主日志不计入结果；Python 为 pinnT。

| 命令/检查 | 实际结果与证据 |
| --- | --- |
| `Export-DeliverySnapshot.ps1 -GitRoot ... -Destination ...` 两仓 | 新 INDEX 导出成功；`source/phone.zip`、`source/-Demo-master.zip`、隔离目录及批量清单 |
| `audit.py sources`、`audit.py before` | exit 0；2,015 文件核对，40 表 / 8,068 行本轮基线 |
| `preflight.py` | exit 0；R3 夹具购买前 0 订单、库存 4、qty 2、评价资格 true；真实浏览门店 4 套餐 |
| `Run-FullRegression.py --fixtures ...r4/fixtures.json --apk ...r3/.../app-debug.apk --evidence ...r4/main-r4` | 已真实运行正式完整 99；发现 IND04 后停止精确本轮进程树，exit 1，非自然成功；`main-controller-r4.log`、`main-r4/maestro.log`、`main-stop-on-ui-blocker.log` |
| `python -m unittest discover -s scripts -p test_full_regression_guard.py -v` | 3/3，exit 0；`guard-r4.log` |
| `readonly_checks.py` | exit 0；401、旧入口 403、跨用户订单 400 且拒绝、qty/实付/券金额分配；`readonly-http-facts.json` |
| `check_services.py` | exit 0；健康、来源、默认安全、审计/影子日志、镜像代码、图片 HTTP/JPEG/404；`services-audit.json` |
| `audit.py after`、`finalize_failure.py` 最终成功运行 | exit 0；事实保护、19 引用、设备 hash、128 映射、冻结/默认/联网核对；`finalize-r3.log` |
| 只读 Figma 查询/截图、图片并列人工检视 | 8 页 128 Frames 清单与活动 ID 集合相等；购买、浏览、售后、评价、AI 卡片/聊天、空态逐屏图片已检视 |

正式主链已完成段：真实首页搜索及 publicId 点击、qty2 订单/支付/两券、退券确认取消再提交及重启读回、Agent 第二券退款多轮取消再确认、FAQ 分类与搜索交集/空态恢复、六种投诉类别与必填/本人选单/返回修改/真实提交、本人订单 FAQ、复合补城市与真实结果、评分 1–5/正文必填/真实评价与返回付款负面断言、空订单返首页、无券/Agent 投诉、访客 AI 登录门槛/hello、真实门店套餐卡片显式点击并返回原聊天历史。**这些只是局部通过，不拼接成完整 99。** 新搜索购买入口 T12-IND-03 已关闭。

门店/套餐卡片产生后仍在聊天页，只有点击才导航；返回历史无“确认支付/确认退款”误弹。退款成功文字仅为申请 REQUESTED，未显示到账，不调用延期核销。评价订单实付 14,400 分且 paidAt 仍 NULL，显示已支付/时间暂未记录，没有补造时间。

## 事实与默认安全

原 R1 基线 7,837 行在两库 40 表均无修改、无删除；Task8 保留订单与库存事实未动。R4 基线 8,068→8,323 行，唯一既有行变更是本轮 R3 独占套餐真实购买库存 4→2。合成用户新增订单/券/退款/反馈/评价/审计为允许写入；没有删除失败、清库、恢复库存或触碰 3306。

R3 purchase 现已有 1 订单，qty2、实付 17,600 分、两券合计 17,600 分，退款申请 2；reviewable 已评价 1 次。**这份购买夹具已消费，下次完整 99 必须用新的独占夹具，禁止重买 R1 或 R3、删事实或恢复库存。**

匿名公开订单/记忆与 `/error` 均 401；已登录旧地址/cart/carts/orders/automation 与 internal tools 403；跨用户订单请求 400 且无资源返回。Agent 私有健康无 JWT 401。默认生产门保持 shadow，无真人审批文件/自动审批；审计新写入已检查，本地规则未终结，置信度/差值保持 0.80/0.10。未降低延迟门槛或改标签/提示词/模型。

## UI 映射与未测

`UI-state-results.json` 逐 ID 给 screenshot/evidence/result/reason，并补充共享控件和未覆盖排列：22 PASS、78 PARTIAL、2 FAIL、21 NOT_RUN、4 DEFERRED、1 SUPERSEDED。PASS 仅是对应局部页面/流程，PARTIAL 不计整个 Frame 通过。128 是设计状态数，不是 128 个独立主屏；未因 Frame 存在、健康或源码静态推断通过。

评分派生：1–5 真点击、空正文校验及 5 星发布，其他分数×正文排列仅共享组件覆盖。投诉派生：六类真选择及支付类必填/选单/修改/确认，其他排列不逐项等同。退款派生：行程变更说明及取消/确认/读回，其他原因排列未点击。FAQ 其他分类和每项展开未逐项对照。复合截图是完成态，处理中态仅 PARTIAL；多轮退款不等同套餐记忆回指。136:2 真实订单为部分使用，不造全核销样例；评价后资格与付款事实有证据，徽标构图只 PARTIAL。

记忆列表断言“口味偏好/川菜”已到达，但中止时 `memory-confirmed-list.png` 未完成，文件损坏；保留原文件并记为 NOT_RUN，不替换截图。新辅助 `finalize.log`、`finalize-r2.log` 分别保留 junction 路径规范化与损坏图片检查失败；修正的只是私有证据辅助，不是产品修复。

未执行项：完整 99 后续记忆及注册/访客尾链；完整 `Run-IntegrationSideChains.py` 的断网 dumpsys-none/恢复、开发真实 503/retry、停 Agent 普通业务/AI 错误原地重试、pending/敏感记忆取消保存清空；记忆跨用户读写及 MySQL/Chroma 一致性；AI 独特处理/错误及相关重试状态；公开 `evaluation.runner` 10 场景与实测逐维/P50/P95。存在准备脚本不表示执行过。

本轮公开评测实测 0/10，所有维度实际分母 0、成功率和 P50/P95 未定义，详见 `evaluation-not-run.json`。不以主 R3 小样本 8/10 goal 等结果代替本轮结果；不宣称压力测试或性能达标，不为通过修改语义边界。

延期明确为 UI13/14 核销 `31:96/31:314`、退款完成/拒绝预留 `90:7/90:41`；ASR 继续延期；`29:2` 历史重复由 `64:225` 主设计替代。原始账号/token/正文日志始终私有，仅报告与安全矩阵可供解除冻结后主 Agent 精确回写。

## 环境释放

`environment-release.json` 已实际核对设备仍联网；固定 `fandazi-t12` 五容器运行、配置健康；Spring `default`、fault `false`、seed `false`；Agent/Chroma/目录健康；已停止本轮测试进程树，没有启动副链故障或留下外部故障 env。设备 APK hash 与原独立最新版本一致。未 down-v、未运行 8090、未触 3306。两仓 INDEX/原 dirty 状态未变，`.runtime` 均忽略。

**设备与服务独占已释放给主 Agent修复 T12-IND-04；修复后仍由原独立验收者复验。** 所有阻塞与未测项在必要亲跑完成前保持未验收状态。
