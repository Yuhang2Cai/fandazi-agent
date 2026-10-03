# Task12 唯一独立验收 R1 报告

日期：2026-10-03。结论：**FAIL，阻塞 T12-IND-01 未关闭**。设备与集成服务在报告完成后释放给主 Agent。

本报告只将本轮亲跑结果作为独立证据，没有把主 Agent 的开发自测、历史分段 Maestro 或 EXP-022 当成本轮通过。发现交付源依赖缺失后，按交接要求尽快报告并释放环境，不修改产品以绕过失败。

## 阻塞证据

**T12-IND-01：拟交付主链控制端依赖未交付的历史私有证据文件。**

- 位置：手机 INDEX 源 `scripts/Run-FullRegression.py:40`。
- 控制端无条件读取 `docs/verification/task4-evidence/browse-api.json`，从中取得 `selectedStore.publicId`，然后才开始实时 API 校验。
- 手机 INDEX 树及其全新归档中，该目录只有 `task4-write-set.txt`，没有 `browse-api.json`。
- 本轮从 INDEX 导出的原样源运行规定命令，实际退出 1，抛出 `FileNotFoundError`。证据：`main-controller-r1.log`；`main-r1/` 是运行器创建但尚未进入设备流程的失败目录。
- 错误发生在登录、记忆准备、卸载/安装 APK 和购买之前。Maestro 本身未被调用，没有完整 99 exit0，没有购买或支付成功可宣称。
- 这是源码闭合缺陷：开发工作区中可读取的历史运行文件不是拟交付源的依赖保证。不能由验收者拷贝私有历史文件或修改运行器来获得 PASS。
- 主 Agent 应让控制端从当前目录接口确定具有必要套餐/菜品/评价的资源，或提供明确、受控、无秘密的可交付配置，并实际检查必要资格；不得借此引入端上假数据或延期核销。修复方式由主 Agent 决定。
- 本轮购买夹具仍为 0 订单，未发生重购，库存未恢复。修复后由原验收者重新导出新 INDEX 快照，复验闭合并从头运行完整 99；如果夹具资格发生变化或已消费，另建夹具，保留本轮失败。

## 分项结论

| 分类 | 本轮结论 | 依据与限制 |
|---|---|---|
| 需求符合性 | FAIL | 完整本期主链及当前 UI 独立验收未能启动；最终交付要求未满足 |
| 代码质量 | FAIL | 新控制端依赖未交付运行文件，交付边界不闭合；不能以单元测试代替此问题 |
| 实际运行 | 部分检查通过，整体 FAIL | 单元/构建/默认 Compose 亲跑成功；规定主链失败，其余端到端项未测 |
| 源码闭合 | FAIL | 两份归档与树内容相符且可构建，运行依赖仍缺失 |
| 最终独立验收 | FAIL | T12-IND-01 开放；不得勾选 Task12 或宣称本期完成 |

## 前置与冻结边界

- Task9/10/11 的独立 PASS 和提交为前置背景，不在本轮重做；Task8 原事故订单及库存 71→70 按用户决定保留。
- Agent HEAD：`563f3a6a9b03270f204799701d88a2490a9af685`；INDEX：`b5ac59a367f22e9c4ec2cefe65e8047bde5ced13`。
- 手机 HEAD：`e3687a6d81436df6fc576397c4d7b4473ebeb15d`；INDEX：`adab1ff802ea73392d0a54590c50cc2b0d68bdb6`。
- 隔离根：`C:/fdz-build/.runtime/task12-independent-r1/source`；Agent 最后一级为 `-Demo-master`，手机为 `phone`。该路径位于 junction 指向的真实 worktree 内，Git 忽略已亲查。
- 已读两仓 AGENTS、实施计划 Task12/3.4、同日期 spec、开发检查点、evaluation README/EXP-022、部署说明及活动 UI 清单。
- Agent 本期增量为 evaluation、生产规则审批门槛和必要 provider/router 接入、测试、Docker 与文档；手机增量为部署/控制端/Maestro/必要主题与 tint 修复/ERROR 分发安全依赖/文档。逐项增量、既有引用与工作区差异见 `source-audit-r2.json`。
- 必要既有依赖包括权威 contracts、业务网关、确认守卫、长期记忆、Flyway、布局资源和构建文件。Android 源及资源、Java 契约资源均通过隔离构建；Docker 实际从本轮快照上下文构建。新控制端的遗漏依赖由上述阻塞明确列出。
- 原巨大 dirty、旧实验/旧 Agent、延期 QR、私有运行文件及历史失败均未回滚。没有另起 Agent、改 Figma、stage、commit 或 checkoff。
- 两仓验收前后 `git status --porcelain=v1` 文件摘要一致；结束时 INDEX 仍为上述两树。证据：`agent-status-before/after.txt`、`phone-status-before/after.txt`。

## 树、归档与秘密扫描

| 仓 | 全树文件数 | 字节检查 | zip SHA-256 |
|---|---:|---|---|
| Agent | 287 | 0 异常；243 文本文件有 Git 的 CRLF 导出转换 | `d70239cdda061378275a162be2b59bd850d48671556f7dcdbfbeaaa8f3cd132a` |
| 手机 | 1724 | 0 异常；1307 文本文件有 Git 的 CRLF 导出转换 | `194dec4f33327392eaf57bd52e6999a1049cfbb6ab89d747e1cee1aedb8a8775` |

逐文件记录 INDEX blob、导出文件 SHA-256、zip 字节一致性。CRLF 文件按仅 CRLF→LF 转换重算 Git blob；其余要求原字节一致，所有 2011 文件匹配。最初直接比较原字节会把 Git 的换行转换计为不一致，原 `source-audit.json` 保留，方法修正结果另存 `source-audit-r2.json`，不是产品修复。

当前真实数据库、签名及模型秘密对全部 2011 交付文件作精确字节扫描，匹配 0；值未输出。证据：`secret-scan.json`。扫描只证明当前已知私有秘密未出现，不冒称穷尽所有历史秘密。

## 亲跑命令与结果

工具链：Python `C:/Users/caid0/anaconda3/envs/pinnT/python.exe`；Java17 `C:/Users/caid0/.jdks/ms-17.0.17`；Maven `D:/software/IntelliJ IDEA 2025.2.4/plugins/maven/lib/maven3/bin/mvn.cmd`；SDK `C:/Users/caid0/AppData/Local/Android/Sdk`。

| 检查 | 命令与环境 | 实际结果 | 证据 |
|---|---|---|---|
| 导出 INDEX | `Export-DeliverySnapshot.ps1 -GitRoot <原仓> -Destination <新隔离源>`，两仓分别执行 | 两树与交接一致；没有包含 working dirty | `source/*.zip`、`source-audit-r2.json` |
| Agent 全量首轮 | `python -m pytest -q -rs`；MOBILE_PROJECT_ROOT 指向手机隔离源 | exit1；401 passed /20 skipped /20 setup errors，共享系统临时目录 WinError5 | `pytest.log` |
| Agent 全量环境复验 | 同源 `python -m pytest -q -rs --basetemp=<本轮新 pytest-temp-r2>` | exit0；421 passed /20 skipped，32.49s | `pytest-r2.log` |
| 后端全量 | `mvn -B -f backend/pom.xml test` | exit0；160 tests，0 failure/error/skipped | `maven.log`、隔离源 `backend/target/surefire-reports/` |
| Android | `gradlew.bat testDebugUnitTest lintDebug assembleDebug -Dhttp.proxyHost= -Dhttps.proxyHost= -Dhttp.proxyPort=0 -Dhttps.proxyPort=0 --max-workers=1 -PdebugApiBaseUrl=http://10.0.2.2:18080/api/` | exit0；179 tests，0 failure/error/skipped；lint 0 error /637 warnings；55 tasks executed | `gradle.log`、隔离源 `android-app/app/build/reports/` |
| 控制端守卫 | `python -m unittest discover -s scripts -p test_full_regression_guard.py -v` | exit0；1 test；既有订单/公共门店拒绝 | `guard.log` |
| Compose | 本轮私有 `compose.ps1 -Mode default -Label default-r2`：固定 `fandazi-t12`、`config -q`、`up --build -d` | exit0；实际快照构建并启动，五组件运行，MySQL/Spring/Agent healthy | `compose-default-r2.log`、`environment-release-check.json` |
| 私有夹具 | `python scripts/prepare_full_regression.py --secret-file <既有私有清单> --output <本轮新 fixtures.json>` | exit0；新增3合成账号、独占套餐、真实评价资格；未购买 | `fixtures.json`（秘密，禁止公开/提交） |
| 完整99 | `python scripts/Run-FullRegression.py --fixtures <本轮 fixtures.json> --apk <隔离源最新 app-debug.apk> --evidence <新 main-r1>` | exit1；FileNotFoundError，Maestro未执行 | `main-controller-r1.log` |

Agent 数量比交接预期多1通过、少1跳过，是显式设置 MOBILE_PROJECT_ROOT 后权威跨仓副本一致性测试实际执行，不是删除跳过或换统计口径。后端 67 项旧退役测试未纳入 surefire 的有效执行，不计通过。637 lint warnings 明确保留，不写“无警告”。

独立新构建 APK SHA-256：`7d141537caa498f4031f243d089448d47dfb9d227b16aa41dee8b640cf392c5c`。未拿主构建替代；因主链前置失败，本轮没有安装或运行该 APK，不能宣称设备已核对同 hash。

运行辅助首次失败也保留：私有 PowerShell helper 最初以 Windows PowerShell 5 执行，出现无 BOM 中文解析问题，随后把正常 Docker stderr 当成停止异常；后者 Docker 已实际完成启动。本轮仅修正私有辅助编码并用当前 PowerShell 7 执行，在新日志 `compose-default-r2.log` 得到 exit0，没有改产品 Compose。`compose-default-r1.log` 留作辅助首次记录。

## 跳过、未测与历史证据

- Agent 20 条条件跳过：服务 E2E 4、服务在线1、Task2 夹具7、Task2 页面2、Task4 浏览3、Task8 售后3。完整逐项原因/行号见 `pytest-r2.log`。不把条件跳过算在线通过。
- 本轮没有启动服务在线测试的历史开发数据写入方式；本期真实端到端本应由新合成夹具及完整主副链覆盖，当前受 T12-IND-01 阻断，仍为未测。
- 完整副链未运行：断网/恢复、真实一次503、Agent停机目录200/AI FAILED/设备错误及原地恢复重试、pending/pending_sensitive确认取消保存清空均未给独立通过。没有启用 development 或停 Agent，默认配置无须从故障态恢复。
- 公开 evaluation.runner 10场景未运行；逐维分母、未测、P50/P95、目标成功口径复算尚未完成。EXP-022 主R3及旧R1/R2仅是已读历史，不借用为独立实测。
- 审计真实写入与影子门槛在线日志、MySQL/Chroma记忆读写/跨用户权限、401之外的停用入口负面检查、卡片不自动跳转、图片加载实际设备核查均未完成。生产审批文件未创建，1120规则不自动批准。
- 未运行压力/并发/线上测量；性能观察目标不宣称达标。
- ASR、UI13/14核销、退款完成与拒绝预留按既定范围延期，不要求用假事实完成。没有改答案、模型、阈值或背景 state。
- 主 Agent 既有主链R1/R2/尾链、503及副链验证器失败继续以开发记录保留；本轮不把分段补齐变成首次完整成功。

## Figma 与 UI 清单

已加载 figma-use，并只读查询当前 Figma 文件 `FxsWKGs10z7BL1MhFAOqFN` 的页面、Frame/文字结构，另取得63:2元数据与截图服务返回。没有更改任何节点。页面6:9的全量文字返回被工具截断，不能声称已读完整128Frame结构。`figma-readonly-frames.json` 保留查询原结果。

未进入设备执行，因此没有本轮实际设备截图，也没有完成 Figma逐屏视觉对照。`UI-state-results.json` 对源清单全部128个id分别记录 screenshot/evidence/result/reason：123 active为BLOCKED，4 deferred为DEFERRED，29:2为SUPERSEDED。没有任何id按“Frame存在”自动PASS；评分/原因/分类派生状态也没有冒称已覆盖。不复用主日志或旧截图解除当前验收。

## 事实保护与环境释放

- 两个集成库 40 表，开始时7837行、收尾7846行。按主键比较所有原行的规范序列化摘要，**既有行修改0、删除0**；新增9行来自本轮受控夹具。证据：`facts-before.json`、`facts-after.json`、`facts-diff-after.json`，仅散列无业务正文。
- 固定13307/13308库与既有卷保留；没有 down -v、清库、修改3306、恢复库存或操作 Task8 保留订单。
- 收尾亲查 Agent health200、真实城市目录200、Chroma heartbeat200；未认证本人订单401；默认已登录开发故障入口404；本轮购买账号订单数0。
- Spring实际配置 default、TASK8_FAILURES_ENABLED=false、SEED_ENABLED=false；Agent源码版本标识 task12-independent-b5ac59a-adab1ff。agent-db两审计初始化挂载来自本轮快照且readonly，详见环境JSON。
- 设备 emulator-5554网络仍连通，wifi_on=1、mobile_data=1、Active default network=105。本轮未卸载/安装或切网，原设备状态保留。
- 五组件留在默认正常运行状态；所有本轮测试/构建/Compose子进程已结束，没有仍运行的验收会话。设备和服务操作权释放给主 Agent，解除本轮冻结以修复T12-IND-01。
- 主 Agent修复后由本验收者定向复验。没有变更且不受影响的单元/构建证据可按blob一致性保留；完整99、完整副链、真实评测与UI对照仍必须亲跑，不能用本轮部分通过补齐最终PASS。
