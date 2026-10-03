# Task12 唯一独立验收 R3 报告

日期：2026-10-03。**最终 FAIL；开放阻塞 1 项：T12-IND-03。T12-IND-01、T12-IND-02 已关闭。**

本轮为原验收者定向复验。未修改产品、配置、源码文档、Figma、INDEX或计划，未stage/commit/checkoff，未另派Agent；全部新证据仅写忽略的 `C:/fdz-build/.runtime/task12-independent-r3`。R1/R2首次失败及其订单、库存、评价均保留。

## 新阻塞 T12-IND-03

**正式完整99的购买入口定位在当前真实目录超时，完整主链自然退出1。属于验收控制链阻塞，尚未证明产品门店不存在或购买功能错误。**

- 本轮由R3隔离交付源新增3个合成账号和独占套餐夹具；真实目录共34家门店，新购买门店位于默认API排序第24项（零基位置23），城市demo，套餐库存4、目标数量2。
- 浏览子链完成后，`group-buying-03-purchase.yaml`清状态登录，只等待首页搜索按钮可见，随后以15000ms执行 `scrollUntilVisible store-card-${TASK6_STORE_ID}`。该搜索超时，Maestro明确FAILED，父完整99自然退出1，并非验收者主动终止。
- 失败截图仍在真实首页门店列表，未发生购买。通过API读回：新purchase账号0订单，独占库存仍4。
- 为定位根因，本验收仅继续向下滚动、不点击门店或购买；额外1次滚动即在真实系统层级找到相同公开ID门店。证明当前目录有目标，正式脚本的定位预算/入口策略未可靠覆盖该位置。不能据此诊断截图把正式失败改算通过。
- 来源：`source/phone/maestro/group-buying-03-purchase.yaml`第22行附近；默认目录顺序来自后端，`CatalogRenderer`按真实列表绑定卡片。未按主历史截图挑资源、删除旧夹具、调库存或在APK填假目录。
- 证据：`main-r3/result.json`、`main-r3/maestro.log`、`main-controller-r3.log`、`main-failure-diagnosis.json`、`main-failure-hierarchy.xml`、`main-scroll-diagnostic.json`、`main-owned-card-diagnostic.png`及Maestro嵌套失败截图。
- 本轮不能把R2已完成片段、主Agent分段自测或此只读诊断拼成完整99。须由主Agent最小修复真实购买入口定位，解除冻结后再交还原验收者复验。当前R3夹具尚未购买，后续是否复用应先核对0订单/库存4/评价资格；R1购买已消费，绝不可重买。

## 分项结论

| 项目 | 结论 | 实测边界 |
|---|---|---|
| T12-IND-02定向复验 | PASS，关闭 | 独立新APK、正式付款专项exit0、API/SQL事实未回填 |
| 需求符合性 | FAIL，待闭合 | 完整99失败，副链/最终评测/完整UI未完成 |
| 代码质量 | 付款修复局部PASS；控制链FAIL | 付款事实和时间可得性已分离；购买定位仍不稳健 |
| 实际运行 | 局部PASS，整体FAIL | Android及付款/浏览亲跑通过；不能冒称完整端到端通过 |
| 源码闭合 | 构建与来源PASS；最终交付验收FAIL | 新INDEX独立导出及Android构建通过，未变化后端/Agent证据复用有blob依据 |
| 最终独立验收 | FAIL | T12-IND-03开放；不得勾选Task12或宣称本期完成 |

## 冻结源、复用与构建

- Agent HEAD：`563f3a6a9b03270f204799701d88a2490a9af685`；INDEX：`1e6c8496936b8ef10686e716a92555a3d5f0d575`。
- Phone HEAD：`e3687a6d81436df6fc576397c4d7b4473ebeb15d`；INDEX：`2ddbaa1ac806b0d2374f3742f1316c5984aef13e`。
- 从上述INDEX原样导出全新 `source/-Demo-master`、`source/phone`；目录预存即拒绝，无覆盖R1/R2。逐文件核对289个Agent文件、1725个Phone文件，共2014文件；树/blob/zip/落盘匹配，失败0。Git换行属性仅允许CRLF到LF无损比较，二进制不做宽松转换。
- Agent zip SHA256：`65aa336f40a73728bf789e61e4500896d84cca687d0906128fa8fe323bc29630`；Phone zip SHA256：`5df9fe41fd71123531c8ec581c5d38dbb1ebb927eaf8a8b1bb3fde39753f39cb`。
- 对R2逐blob比较，Phone仅订单详情付款显示、评价返回负面断言、新付款专项3文件变化；Agent仅开发记录/R2安全历史报告变化。对R1比较，额外Phone变化仅两控制端脚本；详细路径/blob/dirty差异在 `source-audit-r2.json`、`reuse-evidence.json`。
- **复用本验收R1亲跑Agent421 passed/20 skipped、后端160 passed，及R2 guard3 passed**。产品Python、Java、依赖、配置与这些通过证据相同，未拿主日志替代。后端67个旧退役测试是排除项，不算通过。
- Android受影响，本轮新快照亲跑 `testDebugUnitTest lintDebug assembleDebug`：exit0，55任务全部执行，**179 tests、0 failures/errors/skipped；lint 0 error、637 warnings**。非零警告如实记录，未声称零警告。
- 命令在 `source/phone/android-app` 使用Java17/指定SDK，包含 `-Dhttp.proxyHost= -Dhttps.proxyHost= -Dhttp.proxyPort=0 -Dhttps.proxyPort=0 --max-workers=1 -PdebugApiBaseUrl=http://10.0.2.2:18080/api/`，详见 `gradle.log`、构建内XML报告和 `android-independent-summary.json`。
- **本轮独立APK SHA256：`bd4c88c142fe3cb0656c99d19c6d3a997fa47c2fe2ee6458db19687d2f7b7a5d`**。付款专项和完整99均先卸载旧App及旧音乐包，再安装此APK。收尾从设备安装的base.apk亲读hash完全一致，旧音乐包不存在，见 `installed-apk-hash.json`。主构建未复用。
- 资源/build/docker依赖沿R1已经独立构建的闭合源复用；新增Maestro引用在新快照真实执行。完整99已不依赖未提交browse-api，但新的定位失败没有被隐藏。巨大dirty、延期导航及历史失败均未恢复或混入INDEX。

## T12-IND-02 实测闭合

本验收运行私有 `run_payment.py`，调用新快照正式 `maestro/group-buying-12-payment-record.yaml`，exit0。身份仅为本验收R1合成reviewable既有订单，流程只读，没有复购、重新发布评价或调用核销。

本轮截图 `payment-r3/**/UI-11RR-paid-time-unknown.png`清楚显示“已支付 · 支付时间暂未记录”，没有“支付记录 未支付”。已人工检视并与只读Figma136:2上下文对照，见 `pairs-payment-r3.png`。

独立API/SQL再次读回：`paidTotalCents=14400`、`paidAt=null`、状态PARTIALLY_USED、评价数量仍1、`canReview=false`。付款时间没有回填，原评价事实没有改写。该修复按付款快照判断事实，按时间字段判断时间是否可得，未知时间不再被推断为未付款。证据 `payment-fact-retest.json`。新整链的评价返回负面断言本輪尚未运行，不拿主自测补算；专项关闭并不等于全部Frame通过。

## 完整99与 UI

实际命令来自R3隔离源：

```text
python scripts/prepare_full_regression.py --secret-file <既有忽略私有文件> --output <R3>/fixtures.json
python scripts/Run-FullRegression.py --fixtures <R3>/fixtures.json
  --apk <R3>/source/phone/android-app/app/build/outputs/apk/debug/app-debug.apk
  --evidence <R3>/main-r3
```

夹具准备exit0；正式完整99自然exit1。仅本次从头实际运行完成：真实目录分类/排序、拒绝定位、搜索空态/恢复、门店三Tab、两套餐切换/返回。购买子链定位失败后的购买/支付/退款/投诉/评价/聊天卡/记忆/注册均未在本轮完成。

Figma只读查询本轮重新检查售后状态页和136:2文字；未改设计。其余参考图复用原验收者R2只读取得的43张主要状态图，登记来源，未作为设备证据。新浏览6屏与付款专项截图均人工检视；真实门店名称、评分、金额和未知距离遵从API，不要求改成Figma样例。图片缺失有明确占位；图片服务健康不等于全部端上图片渲染都已验收。

`UI-state-results.json`逐ID包含screenshot/evidence/result/reason及coveredComponents/notCoveredVariants，共128项：**6局部PASS、94 PARTIAL、23 NOT_RUN、4 DEFERRED、1 SUPERSEDED**。没有按Frame存在自动PASS。

- 六个PASS仅本轮首页、搜索、门店/菜品/评价Tab和套餐浏览主屏，不代表完整99。
- PARTIAL中的订单详情3状态仅付款专项已修；实际订单部分使用，不能伪造为Figma示例的全部已核销。已知支付时间和新评价返回整链尚未运行。
- 退款派生：R2原因选择/说明输入/取消确认/重入证据覆盖共享控件，不覆盖各原因×空/填完整组合。
- 星级派生：R2一至五星点击和文案、空正文必填、5星填写及发布覆盖共用评分/正文控件，不等于每星级×填写/必填Frame都实测。
- 投诉派生：R2六类型选择、支付类型空/填、本人选单及确认返回覆盖共享单选/描述/选单控件，不等于其他类型全部弹层组合已逐项通过。
- FAQ派生：R2首项展开、购买分类/关键词交集及恢复证据不覆盖其余分类内容。其他历史家族统一明确本轮尚未运行的特有事实，不能拼接成整链通过。
- UI13/14核销和退款已完成/拒绝预留按延期单列；29:2历史重复以64:225替代。已确认spec仅文字评价，照片评价/ASR/真实支付及退款到账等既定延期不宣称完成。

## 服务、默认安全与保护

没有重建相同产品镜像。R1独立Compose真实build/up证据保留；R3镜像内明确COPY的63个Agent文件逐字节与R3快照匹配，后端产品/构建/Compose blob未变。固定项目 `fandazi-t12` 五容器全部running；双MySQL、Spring及Agent健康，Chroma实际heartbeat200；没有启动旧8090或接触3306。

真实健康来源为 `/app/-Demo-master`、`service.app:create_app`、契约1.1及R1独立构建标识。MySQL001/002为readonly初始化挂载。Agent内部无JWT请求401；Spring保持default、故障关闭、seed关闭。未挂人工审批文件，生产规则未自动批准；门槛日志检得16次 `human_approval_required`，本轮新增实际审计1行，local_rule终结0，阈值仍0.80/0.10，单次分类和模型配置未变。证据 `services-audit.json`。

只读图片服务实际JPEG200、41914字节、SHA256 `cf24343486e74671e021a08d0f5d53ab68a032ddbee9ea4aa16882fd017b78ba`，未知路径404；正在执行的脚本与拟交付源码仅Git换行属性差异，代码相同。第一次辅助核对按原字节误报已保留在 `services-check.log`；只允许CRLF/LF无损复核后exit0，未改产品。

两库40表：本轮开始8048行，收尾8068行。**8048既有行修改0/删除0；原R1开始7837行修改0/删除0**。新夹具及真正授权的前置记忆增加行合法；R1已消费购买库存2、旧订单/评价等均未动，原Task8库存71→70及保留订单没有修改/恢复/复购。证据 `facts-before.json`、`facts-after.json`、`facts-diff-after.json`、`facts-protection.json`。

拟交付2014文件精确秘密扫描：当前模型/DB/JWT/内部秘密及验收合成密码匹配0，不输出任何秘密。只声称当前值扫描，不声称穷尽所有历史秘密。原Maestro日志含私有输入，仅留忽略目录，不提供公开副本。

## 跳过、未测与失败保留

- 复用R1的20条件跳过：服务E2E4、服务1、Task2夹具7、Task2页面2、Task4浏览3、Task8售后3。显式启用跨仓测试后实际421/20，而非预期420/21。67旧退役Java测试排除，不计通过。
- **完整副链未运行**：未开启development、未注入503、未断网、未停Agent；不能称断网/恢复、真实503、Agent停机/原地retry、pending/pending_sensitive确认取消保存清空独立通过。`run_side.py`准备不是实测。
- **公开evaluation.runner十场景未运行**，无R3逐维分母/未测/P50/P95/goal-v2独立结果。`evaluate.ps1`准备不是实测；主R3历史8/10、旧workflow9/9和card解析失败均不能替代。模型语义误差未被改标签/提示词掩盖，未测压力不称性能达标。
- 401/跨用户订单/旧入口证据只能复用R2已实测的未变安全模块；记忆读写跨用户权限、MySQL/Chroma记忆索引一致性、全部聊天卡不自动跳转和剩余UI家族仍待亲跑，不能用容器健康替代。
- 本轮Maestro自然失败完整保留。两次私有辅助失败（图片换行原字节核对、`pm path`旧包不存在返回1）及辅助修正复核均保留；不是产品修复，也未拿其失败冒称业务缺陷。

## 环境释放

收尾亲查安装APKhash匹配、旧音乐包不存在；实际默认网络连通，五服务保持健康、Spring default/故障false。未发生故障副链，不需要清库或重置数据。两仓前后status完全一致，INDEX仍为冻结树，`.runtime`忽略有效，巨大dirty未变。见 `environment-release.json`、`network-at-release.txt`、`installed-apk-hash.json`、`final-summary.json`。

**R3最终FAIL，开放T12-IND-03；emulator-5554及固定fandazi-t12服务操作权已释放给主Agent。** 后续只由主Agent修复，再交回原验收者定向复验及尚未完成的完整99、副链、在线评测和UI。不会另派Agent，也不会因R3局部付款通过核销Task12。
