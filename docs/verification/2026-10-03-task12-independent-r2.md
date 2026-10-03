# Task12 唯一独立验收 R2 报告

日期：2026-10-03。**最终 FAIL：T12-IND-01 已关闭，新增阻塞 T12-IND-02 未关闭。** 本轮没有修改产品、Figma、INDEX、源码文档或计划，也没有另起 Agent。

## 新阻塞：T12-IND-02

**已支付订单因支付时间未知，被详情页错误显示为“未支付”。**

- 复现场景：本验收 R1 新建的合成 `reviewable` 账号，从真实后端取得带可信付款快照和已核销资格的订单；本轮最新独立 APK 实际进入评价、发布成功并返回订单详情。
- 后端 API 真实返回：`status=PARTIALLY_USED`、`quantity=3`、`totalCents=14400`、`paidTotalCents=14400`、`paidAt=null`；评价后 `canReview=false`。
- MySQL 独立读回：`paid_total_amount=144.00`，`paid_at IS NULL`，与 API 相符。不是前端加载失败、模拟响应或未支付夹具。
- 真实设备在同一页同时显示“已支付；券状态及可操作资格以当前记录为准”“数量3 实付¥144.00”，以及“支付记录 未支付”，后者与权威付款快照矛盾。
- 源位置：`source/phone/android-app/app/src/main/java/com/fandazi/app/feature/voucher/GroupOrderDetailFragment.kt:83`。分支为 `paidAt != null` 则显示模拟支付时间，否则显示“未支付”；上一段已经正确按 `paidTotalCents != null` 显示已支付。
- 支付时间未知不能推导为未付款。已确认 spec 保留历史实付快照且禁止补造支付时间；修复应让付款事实和时间是否已知分别呈现，不能改夹具、回填时间或改 Figma 掩盖错误。
- 证据：`payment-fact-blocker.json`、`payment-fact-check.log`、实际 `main-r2/**/review-eligibility-refreshed.png`，以及已人工检视的 `T12-IND-02-figma-device.png`。UI JSON 记录截图的完整嵌套路径。
- 属于本期最终验收阻塞：业务事实错误，不是允许的小尺寸或颜色偏差。该代码/blob 与 R1 相同，只说明此前未运行此真实 UI 场景；不能以已有 Task 的通过结论忽略本轮发现。

## 分项结论

| 项目 | 结论 | 说明 |
|---|---|---|
| T12-IND-01 定向复验 | PASS，关闭 | 新快照原样运行，不再依赖历史 browse-api 文件；guard3及真实目录选择亲跑通过 |
| 需求符合性 | FAIL | 真实订单付款事实显示错误；完整99、副链及最终UI验收尚未闭合 |
| 代码质量 | FAIL | `paidAt` 空值被错误当成未支付，混淆付款事实与支付时间可得性 |
| 实际运行 | 部分通过，整体 FAIL | 下列真实流程已执行；发现核心阻塞后按授权尽快停止，不把分段变为完整成功 |
| 构建源闭合 | 可复用 R1 构建通过，最终运行验收未完成 | 两树、zip和blob核查通过，产品/配置与R1一致；控制端遗漏依赖已修复 |
| 最终独立验收 | FAIL | T12-IND-02 开放；不得勾选 Task12、精确提交为最终完成或宣称本期整体通过 |

## 冻结源与证据复用

- Agent HEAD 仍为 `563f3a6a9b03270f204799701d88a2490a9af685`；新 INDEX `a9a01cd96a5054432acd2f872eca07f7978574c8`。
- 手机 HEAD 仍为 `e3687a6d81436df6fc576397c4d7b4473ebeb15d`；新 INDEX `e5c2d4f6d4b7640fd72f0309a89ecd445c76f63e`。
- 两仓原样导出全新 `C:/fdz-build/.runtime/task12-independent-r2/source/-Demo-master` 和 `source/phone`，目标先前不存在，未覆盖 R1。
- 逐文件校验：Agent288文件、手机1724文件，共2012文件；INDEX blob 与 zip/快照字节全部匹配。Git导出CRLF只允许CRLF→LF的无损转换，二进制仍按原字节。
- Agent zip SHA-256：`205ec5de1ec41ba97fbbf4fd479957c4d4389dfc1405588b50b61448c548112a`。
- 手机 zip SHA-256：`f09c24a734093e9c2c8f2362f3dd47cd15a13cbe1a9b277cb3e7052b68ffa9d4`。
- 与 R1 树逐blob比较，手机仅 `scripts/Run-FullRegression.py` 和 `scripts/test_full_regression_guard.py` 改变；Agent仅开发检查点与新增R1安全中文报告改变。产品Java/Android/Agent、依赖、资源和配置没有变化。
- 因此保留 R1 独立亲跑的 Agent421通过/20条件跳过、Java160通过、Android179通过、lint0 error/637 warnings、完整隔离APK构建证据；没有无理由重跑这些不受影响检查。
- 新规则、模型、0.80/0.10和背景state没有变更。未创建生产真人审批，1120规则未获业务批准的门槛没有绕过。
- R1 独立构建 APK SHA-256：`7d141537caa498f4031f243d089448d47dfb9d227b16aa41dee8b640cf392c5c`。本轮控制端实际先卸载旧 `com.fandazi.app`，再安装该APK；`com.dirror.music`卸载返回不存在类错误，收尾亲查包确实不存在。
- 收尾从设备 `pm path` 对安装后的 `base.apk` 实际 `sha256sum`，与独立构建 hash 完全一致，见 `installed-apk-hash.json`。没有用主Agent构建或旧安装代替。
- 源清单与复用依据：`source-audit-r2.json`、`reuse-and-fixture-check.json`。两仓前后 status 摘要一致，INDEX仍为上述新树；巨大dirty和历史失败均未回滚。

## T12-IND-01 修复亲跑

新 `select_browse_store` 从当前快餐小吃公开目录选资源，要求至少两种不同套餐、菜品和评价均非空；不存在合格资源就明确失败，没有读取历史文件或端上样例兜底。

本验收从 R2 快照运行 `python -m unittest discover -s scripts -p test_full_regression_guard.py -v`：exit0，3 tests，0失败。新两用例及原事实保护用例均实际运行，日志 `guard.log`。主Agent提供的RED/GREEN仅作为交接历史，本报告不把它当成本验收亲跑。

本验收再用真实API调用正式选择函数，当前合格门店有4种套餐；同时核对R1购买夹具0订单、库存4、数量2，评价资格true，证据 `reuse-and-fixture-check.json`。首次完整99实际越过原遗漏文件位置并完成浏览/购买，T12-IND-01独立关闭。

## 本轮真实运行

完整99命令在R2手机隔离源运行：

```text
python scripts/Run-FullRegression.py
  --fixtures C:/fdz-build/.runtime/task12-independent-r1/fixtures.json
  --apk C:/fdz-build/.runtime/task12-independent-r1/source/phone/android-app/app/build/outputs/apk/debug/app-debug.apk
  --evidence C:/fdz-build/.runtime/task12-independent-r2/main-r2
```

控制端在本轮私有日志中注入合成账号，未打印或提交密码。证据：`main-controller-r2.log`、`main-r2/maestro.log`、安装日志及真实截图。

已经亲自运行并产生实际输出/截图的路径包括：

- 目录分类/排序/拒绝定位、搜索空态/恢复、真实门店三Tab和两种套餐切换/返回。
- 独占套餐数量2确认、返回修改、真正创建订单和模拟支付，生成两券，明确查看券与详情；核销入口保持延期。
- 第一券真实退款申请、取消确认后重新确认、待处理进度、原地刷新、返回重入及App重启重读。
- 第二券真实聊天选券/补原因/确认摘要、取消不写入，再重新准备并明确确认提交；没有自动退款、凭据泄漏或假到账。
- FAQ真实分类与搜索交集、空结果恢复；投诉目录六类型点击、必填校验、本人关联订单选择、返回修改再确认及真实反馈提交。
- 本人订单及退款FAQ聊天、复合请求缺城市补输入与恢复；保持聊天页面，显示真实结果和已完成步骤。
- 一至五星控件、必填校验、实际文字评价发布、返回后资格刷新；在这一返回页发现T12-IND-02。
- 无订单空态/回首页、无可退券结果、合成无订单账号的投诉确认/提交；游客AI登录拦截也已生成实际截图。

这些是完整99本次连续运行的已完成部分，**不是完整99通过**。本验收发现并核实核心阻塞后，精确停止只属于本轮的 Python/Maestro进程树；父控制会话最终exit1。停止前未观察到CLI断言失败，不将主动停止冒称验证器发现付款文案，也不把后续未执行项补算成功。记录：`main-stop-on-blocker.log`、`main-stop-summary.json`。

没有重新购买本轮夹具。R1失败与本轮已消费订单、退款申请、投诉和评价全部保留；修复后若要完整99再次从头执行，必须新增独占购买夹具，不能删除订单、恢复库存或绕过guard。

## 额外实际核查与 UI

本验收亲跑 `readonly_checks.py`，exit0：匿名订单/记忆/直接error为401；有效用户JWT访问旧地址、cart/carts、orders、automation和旧internal tools均403；跨用户订单读取拒绝。真实购买订单数量2、实付17600分、两券分摊合计17600分，库存2。仅当前合成账户操作，详见 `readonly-http-facts.json`。

Figma只读清单本轮完整读取到128个393×852 Frame，未截断清单；下载42个指定主要状态参考截图及136:2阻塞对照，未修改Figma。实际对照图包括 `pairs-browse.png`、`pairs-purchase.png`、`pairs-refund.png`、`pairs-agent-refund.png`、`pairs-support.png`、`pairs-agent-orders.png`、`pairs-review.png`、`pairs-composite.png`、`T12-IND-02-figma-device.png`。

`pairs-purchase.png`中将名为“券列表”的设备图放在31:2旁边属于辅助初步配对，实图实际是订单详情。本验收明确没有把该图当作订单列表通过；最终UI JSON的31:2仍未运行。部分辅助图用主家族参考对照派生状态，不等于该Frame逐项通过。

最终 `UI-state-results.json`逐id列 screenshot/evidence/result/reason，共128项：**16局部PASS、81 PARTIAL、23 NOT_RUN、3 FAIL、4 DEFERRED、1 SUPERSEDED**。三个FAIL是同一付款显示缺陷影响UI11/11R/11RR，不是三个独立阻塞。派生评分、原因、分类、填写/必填/选单组合只记已有家族部分证据，没有按Frame存在或脚本文件名自动PASS。

已确认spec首段明确本期为文字评价，照片评价不在范围；因此实际评价页缺少照片上传区按范围排除，而非默许当前功能缺失。UI13/14、ASR、真实支付、退款审核/到账、照片评价等既定延期不宣称完成；部分使用/已评价状态以真实后端字段为准，不为了匹配设计样例改数据。

UI路径记录初版错误地以为截图在证据根，随后发现Maestro实际存于嵌套目录。旧错误映射保留为 `UI-state-results-initial-path-error.json`，通过实际文件查找另生成最终映射；没有修改截图或事实。

## 未运行项

- 完整99剩余尾链未完成：登录后问候、门店/套餐卡点击返回、本轮记忆管理、游客我的及注册最终流程；截图/日志未覆盖的项保持未测。
- 完整副链未运行：没有启用development、注入503、切网或停Agent；真实断网/恢复、503→重试、Agent停机降级及恢复、pending/pending_sensitive确认取消保存清空均不能称独立通过。
- `run_side.py`和R2私有Compose控制只是准备，没有实际执行；不把准备脚本当实测。
- 公开 `evaluation.runner`10场景未运行，`evaluate.ps1`未执行；无本轮逐维分母或P50/P95可引用。EXP-022、主Agent R3 8/10及旧R1/R2都是历史，不冒称本轮结果。
- 记忆API跨用户写入/删除权限、MySQL/Chroma记忆索引事实、在线审计与影子门槛日志完整核对、图片服务运行源单独核对尚未完成。实际搜索截图有真实图片，缺图路径有明确占位，但这不替代所有图片服务源核查。
- R1的20个条件在线跳过及67个后端退役测试继续单列，不计通过；没有压力/并发实测，不宣称性能目标达标。

## 事实保护、秘密与释放

- 本轮开始两库40表7846行；收尾8048行。R2开始时既有行只有1行预期变化：R1独占购买夹具套餐库存4→2，符合一次真实数量2购买。
- 与R1建夹具前原始基线比较，**原7837行修改0、删除0**。保留Task8用户接受的原订单和库存71→70，不作恢复。证据：`facts-before.json`、`facts-after.json`、`facts-diff-after.json`、`facts-original-protection.json`。
- 没有修改3306、清库、down-v或停止旧项目。固定fandazi-t12五组件仍正常运行；Agent/Spring/MySQL healthy，城市目录200，Chroma heartbeat200。
- Spring实际仍default、TASK8_FAILURES_ENABLED=false、SEED_ENABLED=false；本轮未进入故障模式。镜像及审计readonly初始化源继续为R1独立快照，产品blob一致已经核查，按本轮授权未重建相同镜像。
- 模拟器仍连通，Active default network=105，未切断网络；安装的APKhash与独立构建一致，音乐包不存在。
- 本轮2012拟交付文件对当前真实数据库/签名/模型秘密精确字节扫描匹配0；不输出秘密，不冒称扫描穷尽全部历史秘密。私有fixtures、Maestro凭据日志及任何账号材料不得进入提交。
- 两仓status与INDEX保持冻结内容；所有本轮测试与控制进程已结束。**报告完成后释放emulator-5554及集成服务操作权，解除本轮冻结供主Agent修复T12-IND-02。**
- 主Agent修复后由原本验收者复验，不另派Agent。受影响Android产品须独立构建新APK，复核已支付但paidAt为空及未支付两种事实；不能回填历史时间。新夹具完整99、完整副链、真实评测和剩余UI核查仍须亲跑，未变更的Agent/Java证据按blob一致性可复用。
