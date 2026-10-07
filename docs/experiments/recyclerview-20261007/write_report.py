"""从已核对的设备数据生成中文实验报告；所有数值来自本次结果，不填充未执行的性能结论。"""
from pathlib import Path
import json,statistics

ROOT=Path(__file__).resolve().parents[3]
DOC=ROOT/'docs/experiments/recyclerview-20261007'
RUN=ROOT/'.runtime/recyclerview-20261007'
rows=json.loads((DOC/'summary.json').read_text(encoding='utf-8'))
run=json.loads((DOC/'run-summary.json').read_text(encoding='utf-8'))
verify=json.loads((RUN/'snapshot-verification.json').read_text(encoding='utf-8'))
control=json.loads((RUN/'settings-control.json').read_text(encoding='utf-8'))

def m(row,key):
    """返回三个批次指定指标的中位数，不把分位数平均冒充合并分位数。"""
    return row[key]['median']

def interval(row,key):
    """显示批次最小值至最大值，保留环境波动。"""
    return f"{row[key]['min']:.2f}–{row[key]['max']:.2f}"

parts=['''# 聊天记录与首页商家 RecyclerView 性能实验报告

日期：2026-10-07。同一主 Agent 完成源码核查、隔离构建、设备实验、数据复算与报告。范围为性能诊断，未修改产品实现。

## 结论

两个列表的回收机制均在本次固定路径下有效，没有随总数据量创建全部行。但确认了两处额外工作：聊天主线程反复投影完整历史；首页仅刷新来源状态也通知所有商家行发生变化，并完整重绑可见行。

本次模拟器存在明显帧耗时问题；这些数值不能直接归因于 RecyclerView 实现，也不能外推到真机。系统设置列表另作环境参考，见下文。此次未做优化前后对照，不声明性能提升或正式达标。

## 环境、版本与隔离

- 独立分支：`codex/recyclerview-performance-20261007`；独立工作树：`C:/Users/caid0/.codex/worktrees/recyclerview-performance/-Demo-master`。
- 协作仓库基线：`1e16d081b3d8aba3bae72c341af2f1149879406e`；Android 基线 HEAD：`0aad72a325465f35eeb5437f38e1495bcdae7fe8`。原 Android 工作树存在既有未提交修改，测试版本以逐文件冻结清单为准，不能仅用 HEAD 代表实测源码。
- 新建 AVD：`RecyclerView_Perf_20261007`；设备 `emulator-5580`；独立 ADB 服务端口 `5041`；合成图片服务 `127.0.0.1:18189`。没有使用另一个会话的分支、模拟器、业务服务、模型端点或数据库。
- Android 16 / 36.1镜像（运行SDK 36）/ x86_64，1080×2400、420dpi、约60Hz、4 核、2GB，SwiftShader 软件图形。Java 17、Gradle 8.13、RecyclerView 1.3.2、Glide 4.16.0。
- debug 构建，默认 JIT；每批新应用进程，清除本测试应用数据并重置编译状态。每个场景预热布局与180帧往返路径后，再测180次逐帧滚动；投影另预热50次、采样200次。固定调用预热不代表整个 ART 已达到完全稳定编译状态。
- 共用物理宿主，未停止其他会话进程，未锁定 CPU 频率或后台负载。构建期间一次只读采样仅约1.35GB可用内存；这不是测量全程内存记录。模拟器数值受宿主争用及软件图形影响，三批不能消除此限制。

''']
parts.append(f"冻结文件数：**{verify['frozenFiles']}**；快照相对冻结清单变化：**{len(verify['snapshotChanged'])}**；核查时原来源相对冻结清单变化：**{len(verify['sourceChangedSinceFreeze'])}**。清单 SHA256：`{verify['manifestSha256']}`。\n\n")
parts.append('| 产物 | SHA256 |\n| --- | --- |\n')
for artifact in run['apks']:parts.append(f"| {Path(artifact['path']).name} | `{artifact['sha256']}` |\n")
parts.append(f"\n最终测试源码 SHA256：`{run['testSha256']}`；与构建快照中的测试文件一致。\n")
parts.append(f"\n本次完成3批、18个场景，共采集 **{sum(sum(row['frames']['values']) for row in rows)}** 个窗口帧；投影单独采样3600次。\n")
parts.append('''
## 测量方法与边界

聊天规模为50/200/1000条合成消息，首页为30/100/500家合成门店。1000条聊天是压力规模，不代表新增后端历史契约。设备测试直接调用冻结的生产 `AgentRenderRows`、`AgentMessageAdapter`、`StoreListAdapter` 和原 XML，在真实 MainActivity 的有界覆盖层布局；它不是正式 Fragment、认证、SSE 或后端查询全链路。正式页面的触发路径由源码核查支持，未把覆盖层测试冒称 Maestro 端到端验收。

纯滚动阶段：180个 Choreographer 回调，每次48px，前90次向下、后90次向上。测试是程序逐帧滚动，不是触控 fling；路径长度固定，未遍历500/1000条全部内容。聊天纯滚动使用文本行；历史卡片和进度纳入投影测量，未在混合卡片滚动窗口采集整帧指标。首页保留默认动画，聊天按生产配置关闭变化动画并缓存4个View。

图片为固定320×240、25,753字节的合成PNG，首页无featuredDeal，因此只测主门店图，套餐缩略图为缺失状态。暖态测量前断言可见主图已进入真实加载成功态，并记录采样窗口新增图片请求数；不能替代真实大图、失败重试或冷缓存测试。

窗口指标采用 `FrameMetrics.TOTAL_DURATION` 与每帧 `DEADLINE`，回调立即复制数值。分位数采用最近秩法。下表为**三个批次各自指标的中位数**，不是合并分位数；括号范围为批次P95最小至最大值。超过帧期限比例与超过16.67ms比例均保留在原始数据中，不把它们写成完整系统呈现丢帧率。PSS为阶段前后点位，不能称峰值或泄漏证明。[Android FrameMetrics 文档](https://developer.android.com/reference/android/view/FrameMetrics)

## 本次纯滚动数据

| 列表 | 数据量 | 每批帧数范围 | P50 ms | P95 ms（批次范围） | P99 ms | 超过帧期限 | 首屏创建 | 滚动累计创建 | 滚动后PSS MiB |
| --- | ---: | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
''')
for row in rows:
    parts.append(f"| {'聊天' if row['kind']=='chat' else '首页商家'} | {row['size']} | {row['frames']['min']}–{row['frames']['max']} | {m(row,'frameP50Ms'):.2f} | {m(row,'frameP95Ms'):.2f}（{interval(row,'frameP95Ms')}） | {m(row,'frameP99Ms'):.2f} | {m(row,'deadlineExceededRatio')*100:.2f}% | {m(row,'initialCreates'):g} | {m(row,'createsAfterScroll'):g} | {m(row,'pssAfterKb')/1024:.2f} |\n")
parts.append('''
回收通过条件预先固定为首屏创建<40、滚动累计创建<60，18个场景均检查。创建数稳定只说明当前路径的View回收有效；列表数据、投影及后台Diff仍可能随总条数增长。

场景顺序固定为聊天50→200→1000、首页30→100→500，未随机化。首场景与后续场景的JIT及宿主瞬态可能不同，不能用跨规模耗时倒挂解释成“数据越多越快”，也不能把第一批异常高值从正式结果中删去。

| 列表 | 数据量 | 完整绑定次数中位数 | ART分配 MiB 中位数 | GC次数中位数 | 采样窗图片请求三批 | 帧回调丢样三批 |
| --- | ---: | ---: | ---: | ---: | --- | --- |
''')
for row in rows:parts.append(f"| {'聊天' if row['kind']=='chat' else '首页商家'} | {row['size']} | {m(row,'bindsAfterScroll'):g} | {m(row,'art.gc.bytes-allocated')/1048576:.2f} | {m(row,'art.gc.gc-count'):g} | {row['measuredImageRequests']['values']} | {row['callbackDrops']['values']} |\n")
parts.append('''
完整绑定计数是创建列表后截至滚动结束的累计数，包含预热；ART分配/GC差值仅覆盖测量窗口，二者口径不同。ART统计为应用进程级，不仅属于RecyclerView。

## 聊天：主线程完整历史投影

每种数据形态每批采样200次，共3600次投影。混合历史每条助手消息包含一张只读卡片和一个已完成步骤，因此展示行数为消息数的2倍。资格回调固定返回false，不包含实际ViewModel授权检查成本。这里只测生产投影函数本身，不包含Diff、TextView排版、GPU或流式事件处理。

| 消息数 | 文本行数 | 文本投影P50 ms | 文本投影P95 ms（三批） | 混合行数 | 混合投影P50 ms | 混合投影P95 ms（三批） | 仅草稿变化后的行对象复用 |
| --- | ---: | ---: | --- | ---: | ---: | --- | --- |
''')
for row in rows:
    if row['kind']!='chat':continue
    plain,mixed=row['plainProjection'],row['mixedProjection']
    fmt=lambda values:'/'.join(f'{value:.2f}' for value in values)
    parts.append(f"| {row['size']} | {plain['rows'][0]} | {statistics.median(plain['p50Ms']):.2f} | {fmt(plain['p95Ms'])} | {mixed['rows'][0]} | {statistics.median(mixed['p50Ms']):.2f} | {fmt(mixed['p95Ms'])} | 文本{plain['draftReusedRows']}；混合{mixed['draftReusedRows']} |\n")
parts.append('''
实际诊断：仅修改composerText时，前后投影内容相等，却没有复用旧行对象。生产 `AgentChatFragment.kt:104` 订阅整个uiState，`queue` 未先区分列表相关字段；`renderNow:138` 调用全历史投影。`AgentRenderRows.kt:37` 遍历全部消息，历史卡片字段Map与进度也重新构造。`AgentViewModel.kt:140/146` 的草稿及锚点更新都会发布UI状态，因此会进入这条路径。`AgentMessageAdapter.kt:31` 提交前还遍历全部行分配/查询稳定ID。

这是已确认的额外扫描与分配，实际输入/流式期间的掉帧影响仍需正式页面追踪。推荐优先将列表无关状态排除在列表提交之外，并复用未变化消息的不可变展示行；当前动作资格仍须在主线程冻结并在点击时再次核验，不能简单把访问ViewModel的回调移到后台。当前后台Diff和文字payload已经存在，不需要退回整表notifyDataSetChanged。

## 首页：只有刷新来源变化仍触发所有行变更

固定门店DTO与查询不变，仅依次提交ONLINE→REFRESHING→ONLINE；以下为两次切换合计，不等同一次刷新绑定了整个列表。

| 门店数 | change通知涉及行数（三批） | notifyDataSetChanged次数（三批） | 实际额外完整绑定（三批） |
| --- | --- | --- | --- |
''')
for row in rows:
    if row['kind']=='home':parts.append(f"| {row['size']} | {row['sourceOnlyChangedRows']} | {row['sourceOnlyFullNotifications']} | {row['sourceOnlyExtraBinds']} |\n")
parts.append('''
来源字段参与 `StoreListRow.Store` 数据类相等性（StoreListAdapter.kt:19–21）；`submitState:45` 将来源传入每行，`DIFF:88` 比较完整对象。Adapter没有来源变化payload，因此变化行进入 `CatalogRenderer.bindStore`，重新设置文本、监听和两张图片。图片加载器的完整绑定先clear旧请求，所以即便命中图片缓存，也存在重绑与占位切换成本；本次没有把重绑次数等同于HTTP下载次数。

建议保留来源变化的正确语义，用细分payload只刷新受影响的距离/只读提示或图片模式；URL、版本与实际加载模式不变时不重启图片请求。不要直接删掉来源比较，否则离线和资格提示可能过期。[DiffUtil payload 文档](https://developer.android.com/reference/androidx/recyclerview/widget/DiffUtil.Callback)

## 系统设置列表环境参考

首次参考采集为0帧，焦点日志与实际截图确认被`com.google.android.apps.wellbeing`的ANR对话框遮挡；保留空帧日志与截图，仅在本专用模拟器force-stop该异常应用后重测。以下是重测值，不把首轮空样本的gfxinfo默认百分位当作真实数据。该系统异常也限制了此前应用帧数据的归因；不能排除系统负载/覆盖窗口影响，View回收和差量通知计数仍是实际生产Adapter计数。

''')
parts.append(f"同一独占模拟器，先4次上下滑动预热，再重置gfxinfo并运行10次500ms上下滑动，得到 **{control['samples']}** 个有效帧记录；`FrameCompleted − IntendedVsync` P50 **{control['p50Ms']:.2f}ms**、P95 **{control['p95Ms']:.2f}ms**、P99 **{control['p99Ms']:.2f}ms**，超过16.67ms比例 **{control['over16_67Ratio']*100:.2f}%**。\n\n")
parts.append('''
此参考的应用、布局、编译条件与采集路径不同，不能据此量化业务代码占比或宣称优化收益。它用于提醒：若系统列表本身也有长帧，当前模拟器环境就不足以单独证明业务列表是卡顿根因。正式结论需空闲arm64真机、相同数据/图片/编译条件及完整页面滚动与流式追踪。

## 首次问题、修正与复验

1. 首次沙箱内ADB启动失败；提升权限后确认无在线设备。随后按用户隔离要求新建独立AVD与ADB服务，没有使用既有意图识别模拟器。
2. r1隔离构建成功（9m5s，73任务执行）。静态复核发现合成门店短ID不符合生产UUID规范，在运行首页前改为合法固定UUID；同时增加测量窗口图片请求计数。r2增量构建成功（4m14s）。该问题属于测试夹具修正，不是产品缺陷。
3. r2首批在聊天阶段检查到图片请求为0，并进一步核查到宿主关闭业务端口会使全局图片门禁离线；当时尚未完成首页样本，不能把0请求写成首页缓存命中。为避免后续把缺图占位当暖图，主动停止本专用设备上的本测试应用。ADB退出0但instrumentation输出Process crashed，整批明确判失败，原2个聊天场景仅留失败目录，不混入正式三批。
4. r3仅在测试进程中实际读取专用图片服务后重置夹具在线状态，并新增可见主图真实成功态断言；产品代码不变。r3构建成功（3m26s），全部18个本次场景重新执行并通过，无后续设备测试失败。每批图片夹具20次请求，三个实际采样窗口组均没有新增图片HTTP请求，不把这一暖态结论外推到冷启动。
5. 系统设置环境参考首轮因数字健康ANR遮挡得到0帧，脚本明确退出1；保留`settings-control-first-empty.txt`、焦点日志和截图。关闭本专用设备上的异常应用后，参考复测取得有效帧并退出0，未修改产品数据或其他设备。

## 命令、证据与验收

独立快照目录：`.runtime/recyclerview-20261007/android-app`。构建环境JAVA_HOME=`C:/Users/caid0/.jdks/ms-17.0.17`，ANDROID_HOME=`C:/Users/caid0/AppData/Local/Android/Sdk`，ANDROID_ADB_SERVER_PORT=`5041`。

```powershell
.\\gradlew.bat --offline --no-daemon --console=plain --max-workers=1 '-PdebugApiBaseUrl=http://127.0.0.1:9/api/' '-Dhttp.proxyHost=' '-Dhttps.proxyHost=' :app:assembleDebug :app:assembleDebugAndroidTest
python docs/experiments/recyclerview-20261007/run_experiment.py
python docs/experiments/recyclerview-20261007/control_probe.py
python docs/experiments/recyclerview-20261007/verify_snapshot.py
python docs/experiments/recyclerview-20261007/analyze.py
python docs/experiments/recyclerview-20261007/write_report.py
```

python使用本机既有 `D:/project/-Demo-master/.venv/Scripts/python.exe`。AVD启动需ANDROID_AVD_HOME指向本工作树`.runtime/recyclerview-20261007/avd`，使用`-avd RecyclerView_Perf_20261007 -port 5580 -no-window -no-audio -no-boot-anim -no-snapshot -gpu swiftshader_indirect`；图片服务启动`image_fixture.py`，仅监听本机18189。测试命令固定为：

```text
adb -P 5041 -s emulator-5580 shell am instrument -w -r -e class com.fandazi.app.experiment.RecyclerPerformanceExperiment -e batch <1|2|3> com.fandazi.app.test/androidx.test.runner.AndroidJUnitRunner
```

三个批次均须同时满足ADB退出0、JUnit `OK (1 test)`、结果completed=true和6个场景齐全，不能只看adb退出码。原始帧数组经Python重新计算分位数与超期限比例。脚本及设备断言证明的是本报告限定的实验要求，不代替全部业务回归或UI视觉验收。

| 步骤 | 结论 | 本次证据 |
| --- | --- | --- |
| RV01 | 通过 | 独立分支/AVD/端口；496文件逐字冻结，原工作树不修改 |
| RV02 | 通过 | r3快照构建退出0；应用/测试APK与测试源码SHA已记录 |
| RV03 | 通过 | 3个JUnit测试批次、18场景，回收/帧样本/暖图条件实际检查 |
| RV04 | 通过（限定范围） | 原始帧复算、草稿行对象复用及来源通知计数；系统参考不当作同口径基线 |
| RV05 | 报告与证据已生成 | 本报告、原始JSON、摘要、源码清单；提交号由最终交付记录 |

需求符合性：完成两个RecyclerView的源码诊断和固定合成数据设备测量。代码质量：未修改产品实现，实验脚本与指标计算已核对。实际运行：三批18场景，首次无效批次保留。源码可构建性：本次完整冻结快照及新增测试可构建。适用性能：仅本机x86_64 debug受限环境观察，真机性能、完整业务链路、混合卡片滚动、冷图与长回复流式帧率均未验收。

附带证据：[三批汇总](summary.json)、[第一批](batch-1.json)、[第二批](batch-2.json)、[第三批](batch-3.json)、[运行摘要](run-summary.json)、[冻结清单](source-manifest.json)、[计划](plan.md)。本机原始构建/运行日志、AVD配置和失败记录保存在本工作树`.runtime/recyclerview-20261007/`。不含密钥、真实账户或用户正文；固定ASR资源只作兼容编译，没有运行录音、识别、模型推理或ASR性能测试。
''')
(DOC/'report.md').write_text(''.join(parts),encoding='utf-8')
print(DOC/'report.md')
