"""由已完成的五批实测生成消融报告表格；文字解释与原始统计分开，不能把缺失批次当成完成。"""
from pathlib import Path
import json,statistics

ROOT=Path(__file__).resolve().parents[3]
DOCS=Path(__file__).resolve().parent
RUN=ROOT/'.runtime/home-ablation-20261007'
LABELS={'NET':'移除平台网络查询','IMAGE':'替代图片加载入口','TEXT':'冻结文字更新','MEASURE':'复用卡片测量','NET_IMAGE':'网络＋图片组合'}

def table(headers,rows):
    """生成等列数Markdown表；数值来自汇总JSON，避免手工抄录或遗漏慢批次。"""
    return '\n'.join(['| '+' | '.join(headers)+' |','| '+' | '.join(['---']*len(headers))+' |']+['| '+' | '.join(map(str,row))+' |' for row in rows])

def main():
    """数据、构建和验收齐全才输出报告；附上逐批指标而非只展示改善的中位数。"""
    data=json.loads((RUN/'summary.json').read_text(encoding='utf-8'))
    freeze=json.loads((RUN/'freeze.json').read_text(encoding='utf-8'))
    runs=json.loads((RUN/'run-summary.json').read_text(encoding='utf-8'))
    verification=json.loads((RUN/'verification.json').read_text(encoding='utf-8'))
    rows=data['samples'];base=[r for r in rows if r['mode'].startswith('BASE')]
    assert len(rows)==35 and len(base)==10
    med=lambda xs:statistics.median(xs)
    field=lambda r,k:r[k]['p95Ms']
    stage=lambda r,k:r['stages'][k]['p95Ms']
    baserange=lambda fn:f'{min(fn(r) for r in base):.2f}–{max(fn(r) for r in base):.2f}'
    def matrix(read):
        """按批次展示首尾及五个变体，列顺序固定而实际执行顺序轮换。"""
        result=[]
        for batch in range(1,6):
            group={r['mode']:r for r in rows if r['batch']==batch}
            result.append([batch]+[f'{read(group[m]):.2f}' for m in ['BASE_START',*LABELS,'BASE_END']])
        return table(['批次','首基线','NET','IMAGE','TEXT','MEASURE','NET_IMAGE','尾基线'],result)
    effects=[]
    for mode,label in LABELS.items():
        a=data['aggregate'][mode]
        effects.append([mode,label,*[f"{a[k]['medianDeltaPercent']:+.2f}%（{a[k]['improvedBatches']}/5批下降）" for k in ['bindP95','scrollP95','frameP95']]])
    stage_rows=[]
    for name in ['UNKNOWN_DELAY','ANIMATION','LAYOUT_MEASURE','DRAW','SYNC','COMMAND_ISSUE','SWAP_BUFFERS','GPU']:
        stage_rows.append([name,f'{med(stage(r,name) for r in base):.3f}',baserange(lambda r:stage(r,name))])
    direct=[]
    for mode in ['BASE',*LABELS]:
        group=base if mode=='BASE' else [r for r in rows if r['mode']==mode]
        direct.append([mode,f"{med(field(r,'bindWall') for r in group):.3f}",f"{med(field(r,'bindCpu') for r in group):.3f}",
                       f"{med(r['network']['totalMs'] for r in group):.2f}",f"{med(r['measure']['totalMs'] for r in group):.2f}",
                       f"{med(r['layout']['totalMs'] for r in group):.2f}",f"{med(r['deadlineExceededPercent'] for r in group):.2f}%"])
    shares=[100*r['network']['totalMs']/r['bindWall']['totalMs'] for r in base]
    conditional=data['netImageVersusNet']
    report=f'''# 首页滚动卡顿消融实验报告

实验编号：HA-20261007。日期：2026-10-07。主Agent按步骤开发、测量、验收；本次交付诊断结论、实测数据和复现实验代码，不交付产品修复。

## 结论

**重复平台网络查询是本轮最明确的主线程绑定热点，图片加载入口也是需要进一步优化验证的路径。** 当前不能把全部长帧归于这两项，也不能把诊断旁路直接当成业务修复。

- 十个正常配置基线中，每个窗口22次完整绑定、66次平台网络查询。平台查询累计壁钟占完整绑定累计壁钟的中位数为 **{med(shares):.1f}%**（逐场景{min(shares):.1f}%–{max(shares):.1f}%）。这是同一窗口内嵌套调用总量比例，不是整帧耗时占比。
- NET消融的绑定P95相对同批首尾基线均值变化中位数为 **{data['aggregate']['NET']['bindP95']['medianDeltaPercent']:+.2f}%**，{data['aggregate']['NET']['bindP95']['improvedBatches']}/5批下降。NET_IMAGE组合为 **{data['aggregate']['NET_IMAGE']['bindP95']['medianDeltaPercent']:+.2f}%**，{data['aggregate']['NET_IMAGE']['bindP95']['improvedBatches']}/5批下降。独立图片消融、文字消融和测量消融的全部结果见表，不省略变差场景。
- 单独IMAGE的整帧P95变化中位数 **+20.96%（只有2/5批下降）**，不能说独立图片消融已证实改善；NET_IMAGE相对NET的绑定P95在5/5批进一步下降，中位数 **{med(r['bindP95DeltaPercent'] for r in conditional):+.2f}%**，提示图片路径有条件性附加成本，但仍受同批时间漂移影响。
- 基线整帧P95仍为 **{baserange(lambda r:stage(r,'TOTAL'))} ms**，超DEADLINE占比 **{baserange(lambda r:r['deadlineExceededPercent'])}%**。主线程耗时下降不保证每一批整帧同步下降；软件GPU、交换缓冲和宿主调度仍限制整帧归因。
- 卡片测量通过根布局onMeasure直接计时，基线25次测量累计耗时中位数 **{med(r['measure']['totalMs'] for r in base):.2f} ms/窗口**，比重复网络查询的 **{med(r['network']['totalMs'] for r in base):.2f} ms/窗口**小。本轮不支持优先大改XML层级。

## 隔离与版本

沿用独立分支 `{freeze['branch']}`，起点 `{freeze['baseCommit']}`。新快照位于 `.runtime/home-ablation-20261007/android-app`；上一轮 `.runtime/recyclerview-20261007/android-app` 的496个冻结文件全部不变。仅向 `docs/experiments/home-ablation-20261007` 提交报告、脚本、补丁和合成数据。

主分支引用前后相同：`{verification['mainRefsUnchanged']}`。没有合并、切换或向主分支提交，没有修改原Android工作区或意图识别实验。

| 对象 | SHA256 |
|---|---|
| 新快照{freeze['frozenFiles']}文件清单 | `{freeze['manifestSha256']}` |
| 冻结计划 | `{freeze['planSha256']}` |
| 探针源码 | `{freeze['probeSha256']}` |
| 仪器测试源码 | `{freeze['testSha256']}` |
| 实验应用APK | `{runs['apks'][0]['sha256']}` |
| 实验测试APK | `{runs['apks'][1]['sha256']}` |

五个改动文件仅存在于新快照：CatalogNetworkAccess、CatalogRenderer、AfterSaleImageLoader、CatalogImages、卡片XML；新增HomeAblationProbe/AblationCardLayout及HomeAblationTest。精确差异见 `ablation.patch`、`snapshot-changes.json`。没有把插桩APK冒充上一轮未改动产品APK；只做本轮同一APK内部的消融对比。

## 方法与消融含义

设备仍为专用AVD `RecyclerView_Perf_20261007`、ADB5041、emulator-5580；Android16/API36、1080×2400、420dpi、60Hz、4核/2GB、swiftshader_indirect软件GPU。Debug/JIT，每批清数据、重置编译。仅连接18189本地合成图片服务，业务API编译为关闭端口127.0.0.1:9。专用AVD测量前停止已知Digital Wellbeing干扰，每个场景前后系统焦点均为目标应用。

100条合成门店，320×240同内容不同URL主图，套餐为空；生产Adapter及原卡片结构放在MainActivity有界全屏覆盖层，非正式HomeFragment端到端。每模式先关闭消融预热180回调，随后开启对应模式测180回调；每次scrollBy 48px，前90次向下后90次返回。Holder缓存不扩大，阴影与图片可见性不改变。

五批各七场景，共 **35场景、{data['totalFrames']}帧、6300次scrollBy回调**。顺序为首基线→五消融→尾基线，五消融逐批循环移位，覆盖全部五个位置。每场景记录帧阶段、scrollBy/完整绑定/平台查询/卡片测量/布局的耗时、GC、内存和消融命中次数。

| 模式 | 实际移除或替代的工作 | 保留项与限制 |
|---|---|---|
| NET | connected使用事先验证的在线值，跳过ConnectivityManager平台查询 | publicReadUnavailable判断、图片和文字仍执行；冻结网络事实只适合实验，不能上线永久返回true |
| IMAGE | 加载器入口用暖态真实图片/占位复制，替代clear、状态重置、Glide请求构造及发起 | 网络检查、元数据令牌、生产回收release仍执行，尺寸和可见性保留；不是只消除某个clear调用 |
| TEXT | 冻结文字和文字样式覆盖 | 距离仍计算并查网络，图片/身份/导航继续更新；会显示旧文字，只能诊断 |
| MEASURE | 相同MeasureSpec下复用卡片上次测量尺寸，跳过子树测量 | 仍调用原LinearLayout布局、保留绑定和绘制；会忽略文字变化后的重新测量，不可直接交付 |
| NET_IMAGE | 同时启用NET与IMAGE | 用于检查共同成本和交互，不能把组合收益说成某个单项的收益 |

基线也有相同探针包装和卡片子类，正常走super；计时开销统一存在。滚动时同步触发的测量由onMeasure实测，不再只依赖FrameMetrics.LAYOUT_MEASURE。图片快照复制发生在采样前，各模式都执行；所有采样前后主图成功状态及宽高校验通过。

## 数据结果

以下单位均为ms；P95为单个场景最近秩分位数。

### 完整绑定P95（壁钟）

{matrix(lambda r:field(r,'bindWall'))}

### scrollBy同步工作P95

{matrix(lambda r:field(r,'scroll'))}

### 整帧TOTAL_DURATION P95

{matrix(lambda r:stage(r,'TOTAL'))}

### 相对同批首尾基线均值的变化

负数表示更短；先每批计算变化，再取五批中位数。“下降批数”只描述方向，不表示统计显著。首尾均值无法消除非线性负载、JIT和队列漂移。

{table(['模式','消融对象','绑定P95变化','scrollBy P95变化','整帧P95变化'],effects)}

### 直接计时与期限超时

表中为模式内场景中位数；BASE有10场景，其余各5。网络/测量/布局为每个采样窗口的累计壁钟，其它列为场景P95或比例。

{table(['模式','绑定壁钟P95','绑定线程CPU P95','网络累计ms','测量累计ms','布局累计ms','超DEADLINE'],direct)}

基线网络耗时已包含在绑定耗时中；绑定和测量又可能包含在scrollBy中，**这些数值不能相加计算总成本**。绑定也可能由预取触发，并非全部落在scrollBy内；绑定P95来自22次调用，scrollBy P95来自180次调用，两者不能相减解释剩余成本。NET测得0次平台读取，不为不存在的查询伪造单次0ms分位数。

## 消融有效性核验

35场景均有至少120个真实窗口帧，回调丢样合计{verification['callbackDrops']}，测量期图片HTTP请求合计{verification['imageRequests']}。每场景22次完整绑定、暖路径新建Holder为0，正常累计创建10个。所有IMAGE/NET_IMAGE场景实际替代44次图片入口；NET/NET_IMAGE平台查询0次、冻结值命中66次；其它场景保留66次平台查询。TEXT文字组计数0，其它模式22；MEASURE实际旁路25次，其它模式0。具体数值可在原始JSON复核。

这些检查确认消融真的移除了目标工作，同时没有扩大缓存、减少滚动回调或隐藏图片来换取更短耗时。它们不代表被消融后的业务语义正确。

## 原因分析与下一步

### 优先级1：把平台网络读取移出逐卡片完整绑定

`CatalogRenderer.bindStore`的距离判断查一次网络，两个`CatalogImageMetadataRefresh.render`各再查一次。同一22次绑定窗口实测66次查询；直接计时和NET消融共同支持它是显著成本。计时包含getSystemService、activeNetwork、networkCapabilities这一整段平台读取，尚未通过Binder trace拆出具体系统调用或等待对象。

下一步可验证页面/绑定批次内复用已获取的网络状态，或用网络回调维护短期状态；必须同时保留目录HTTP失败、离线缓存、恢复在线与交易门禁语义。不能把本实验恒true开关当成修复。

### 优先级2：减少无效图片状态/请求重建

生产图片入口每次clear旧请求、重置占位与监听，再构造load；图片HTTP请求为0仍会有这些主线程工作。IMAGE和NET_IMAGE用于观察这部分附加成本。**IMAGE还替代了状态与Drawable设置路径；没有单独证明Glide.clear就是主因。** 即使组合消融整帧改善，也不能从组合中算出clear、解码或纹理上传各自贡献。

独立IMAGE仅2/5批降低整帧P95，另外三批变慢；NET_IMAGE相对NET在五批均降低绑定P95，变化依次为{', '.join(f"{r['bindP95DeltaPercent']:+.2f}%" for r in conditional)}。这是在已消融网络查询条件下的附加变化，不能解释成普适图片优化收益，也不能据此认定两种优化百分比可以相加。

后续应在正确图片身份、URL、签名、模式相同的前提下避免无效重建，并验证回收串图、失效缓存、局部重试和页面销毁。真实门店两张不同图片、冷缓存和快速fling尚未覆盖。

### 文字与布局：有成本，但先按量级排序

TEXT减少文字设置及由此触发的测量；MEASURE则直接跳过子树测量。两者不是等价探针。即便某批整帧变快，也要结合累计测量毫秒数、绑定/scrollBy下降与首尾漂移判断，不能根据XML存在多层weight就认定它是首要根因。

MEASURE的整帧P95五批都下降，值得保留为第二阶段线索；但其绑定P95也下降，而该探针没有删除绑定代码，说明调度、排队或基线漂移会影响分位数。不能把整帧-23.52%全部解释为直接省掉onMeasure的CPU时间。

### 整帧残余：继续区分渲染与环境

十个基线的阶段P95中位数及范围如下，单位ms。不同线程阶段会重叠，不能把阶段分位数相加；SWAP_BUFFERS较长也不能直接等同应用CPU执行。

{table(['阶段','P95中位数','P95范围'],stage_rows)}

主线程成本降低只是一个必要方向；共享宿主调度、软件GPU、JIT、RenderThread/缓冲队列仍可能造成长帧。需要固定真机、release/profileable及Perfetto FrameTimeline/Binder/RenderThread证据才能将剩余卡顿进一步定位。本轮不宣称真机性能达标或卡顿已修复。

上一轮发现的source变化造成整行重绑、异步提交后恢复旧锚点，属于正式HomeFragment状态刷新风险。本轮固定状态纯滚动，不把它们混入当前消融因果结论。

## 构建、运行和证据

运行目录为独立工作树。新快照只来自旧冻结快照；先复制，再运行prepare.py生成五文件补丁、derive_test.py生成同源测试，freeze.py记录500文件、计划和主分支引用。首次构建2分39秒退出0，五批运行均 `OK (1 test)`。命令由脚本固定ADB端口和设备，不依赖默认目标。

```powershell
# 在.runtime/home-ablation-20261007/android-app中构建
./gradlew.bat :app:assembleDebug :app:assembleDebugAndroidTest --offline --no-daemon --max-workers=1 --console=plain -PdebugApiBaseUrl=http://127.0.0.1:9/api/
# 以下在独立工作树根目录运行；freeze只用于首次冻结
& 'D:\\project\\-Demo-master\\.venv\\Scripts\\python.exe' -X utf8 docs/experiments/home-ablation-20261007/run_ablation.py
& 'D:\\project\\-Demo-master\\.venv\\Scripts\\python.exe' -X utf8 docs/experiments/home-ablation-20261007/analyze.py
& 'D:\\project\\-Demo-master\\.venv\\Scripts\\python.exe' -X utf8 docs/experiments/home-ablation-20261007/verify.py
```

原始帧/计时：`batch-1.json`至`batch-5.json`；可读汇总：`summary.json`；模式源码：`HomeAblationProbe.kt`、`HomeAblationTest.kt`；补丁：`ablation.patch`；版本：`source-manifest.json`、`freeze.json`、`run-summary.json`；按步骤验收：`acceptance.md`、`verification.json`。原日志保存在独立.runtime目录，归档txt只清理行尾空白。

FrameMetrics口径参考[Android官方定义](https://developer.android.com/reference/android/view/FrameMetrics)：按每帧TOTAL与对应DEADLINE比较，超16.67ms比例另保留在JSON，不能写成最终呈现丢帧率。平台查询函数参考[ConnectivityManager](https://developer.android.com/reference/android/net/ConnectivityManager)。旧诊断见[上一轮报告](../home-scroll-diagnosis-20261007/report.md)。

范围局限：没有真实后端、正式首页完整状态链、Maestro业务/Figma视觉、release真机、长期内存验收；本轮测试APK中的文字/网络/测量旁路不满足产品语义，严禁直接作为修复合入。所有修改和提交留在实验分支，主分支引用复核未变。
'''
    (DOCS/'report.md').write_text(report,encoding='utf-8')
    print('已按35场景实测生成报告')

if __name__=='__main__':main()
