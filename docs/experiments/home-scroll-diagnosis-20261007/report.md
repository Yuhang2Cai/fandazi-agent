# 首页商家列表滚动卡顿原因排查

日期：2026-10-07。实验编号：HD-20261007，最终测量版本 r3。范围：上一轮观察到的首页商家 RecyclerView 暖态滚动长帧；本轮为原因诊断，没有修改产品代码。

## 结论

**首页滚动存在可测的卡顿现象，不能表述为“没有卡顿”。** 本轮六次正常配置采样的帧耗时 P95 为 **27.60–44.12 ms**，超过系统分配 DEADLINE 的帧占比为 **1.12%–2.81%**。这确认了专用模拟器、冻结 Debug 产物、合成门店列表中的长帧，尚不能代表正式首页真机的具体卡顿率。

排查证据指向两条优先路径：

1. **卡片进入视口时的完整重绑及其连带工作值得优先优化验证。** 每次正常滚动窗口发生22次完整绑定，单次绑定壁钟 P95 为 **6.59–10.06 ms**。把整段路径预缓存后，三批均实现0次重绑，Choreographer回调所在 ANIMATION 阶段 P95降至 **1.03–2.32 ms**；其中两批整帧 P95降至 **11.98–12.70 ms**。源码中的重复网络状态读取、图片 clear/请求重建和文本/占位更新是下一步拆分对象。
2. **渲染/呈现链路长尾及环境波动同样不可忽视。** 另一批即使0次重绑、0次GC，整帧 P95仍为 **45.68 ms**；该场景 GPU P95为22.47 ms、SWAP_BUFFERS P95为17.04 ms、UNKNOWN_DELAY P95为9.59 ms。不能把全部卡顿归咎于 Adapter，更不能把软件GPU数据直接当成真机GPU瓶颈。

目前没有证据支持“RecyclerView未回收”“采样时反复下载图片”“嵌套纵向ScrollView导致全部条目展开”是本次原因。阴影和图片绘制探针没有得到稳定、可外推的收益。**已经找到高优先级可疑链路，但尚未锁定唯一根因，也没有完成修复。**

## 环境、版本与隔离

| 项目 | 固定值 |
|---|---|
| 独立分支 | `codex/recyclerview-performance-20261007`；本轮起点 `eb814cfd11fb8ff7d847a709f691c02c3d60dbf6` |
| 独立工作树 | `C:\Users\caid0\.codex\worktrees\recyclerview-performance\-Demo-master` |
| Android 来源 | HEAD `0aad72a325465f35eeb5437f38e1495bcdae7fe8`及当时既有未提交内容；以先前496文件清单为准 |
| 产品源码冻结 | 清单SHA256 `0fe434feb8ce9df81bf4acd4d0ada866ec74c73f97f93d4efcfc30c96442ad06`；本轮复核496文件全部不变 |
| 产品APK SHA256 | `133021fab2e80008c0e26b7df330212cf51e797f3ea0fe954b935feda6a3c19a`，与上一轮一致 |
| 本轮测试APK SHA256 | `3c40364c65b05a31d3d57c7c7a8711f382b4e9ac4d5a39a02145178cef138630` |
| 本轮测试源码 SHA256 | `056c128309e0454b9979f7984e2e9fe77ff7371d3c4dd02163846b7bcf9f039e` |
| 专用设备 | AVD `RecyclerView_Perf_20261007`，ADB 5041，`emulator-5580`；Android 16/API36、x86_64、1080×2400、420dpi、60Hz、4核/2GB |
| 渲染/构建 | `swiftshader_indirect`软件GPU；Debug/JIT，无release/AOT结论；JDK17、Gradle8.13 |
| 网络 | 仅本地合成图片服务127.0.0.1:18189；产品业务URL编译为关闭端口127.0.0.1:9 |

没有操作意图识别实验分支、数据库、服务或模拟器。生产快照没有同步来源工作区的新改动。测量前只在专用AVD停止上一轮发生ANR的 `com.google.android.apps.wellbeing`，每个场景前后系统焦点均确认是目标应用。共享宿主的CPU、内存和其它进程负载未锁定。

## 实验方法及口径

每批新应用进程，清数据并重置编译。固定100条合成门店、320×240主图、套餐为空；复用生产 `StoreListAdapter`、绑定器、图片加载器和卡片XML。在MainActivity全屏覆盖层放置有界RecyclerView，**没有调用正式HomeFragment的整条列表状态与滚动监听链路**。

先按180个Choreographer回调预热，再按相同路径采样180次：每次48px，90次向下再90次向上。每个场景采到178或179个窗口帧，场景合计2672帧；回调丢样总计0。暖态真实主图成功校验通过，15个采样窗口新增图片HTTP请求均为0。

| 模式 | 相对基线唯一配置变化 | 验证目的及限制 |
|---|---|---|
| BASE_START / BASE_END | 正常配置，位于每批首尾 | 观察基线漂移，两次基线不能消除整批非线性波动 |
| CACHE_PATH | `setItemViewCacheSize(40)` | 暖路径保留已绑定Holder；同时减少回收、绑定、部分重测量和失效工作，不能独立归因某个函数 |
| NO_ELEVATION | 卡片elevation从2dp改为0 | 检查阴影渲染的影响 |
| NO_IMAGE_DRAW | 两个ImageView设为INVISIBLE | 尺寸、生产图片绑定仍保留；检查绘制影响，不等于禁用整个图片链路 |

三批中间变体轮换顺序：缓存→阴影→图片；阴影→图片→缓存；图片→缓存→阴影。所有变体仅存在于测试APK。**缓存40只是诊断探针，不是上线建议**：实际Holder从10增加到20，持有资源和内存行为也变化；这里没有做长期内存验证。

使用最近秩P50/P95/P99。下表的P95逐场景计算，不把所有帧混成一个收益数字。`TOTAL_DURATION`与`DEADLINE`按每帧比较；原始JSON另保留超过16.67ms比例，但它不等同系统最终呈现丢帧率。各阶段会并行，不能相加分位数解释整帧。[Android FrameMetrics官方定义](https://developer.android.com/reference/android/view/FrameMetrics)

## 实测数据

### 三批对照：整帧P95，单位ms

| 批次 | 首基线 | 预缓存路径 | 去阴影 | 隐藏图片绘制 | 尾基线 |
|---|---:|---:|---:|---:|---:|
| 1 | 44.12 | 12.70 | 23.24 | 29.18 | 27.85 |
| 2 | 29.17 | 45.68 | 27.50 | 29.75 | 41.35 |
| 3 | 27.60 | 11.98 | 27.39 | 30.43 | 27.64 |

相对该批首尾P95算术均值，预缓存变化为-64.69%、+29.53%、-56.63%；去阴影为-35.42%、-22.00%、-0.81%；隐藏图片为-18.91%、-15.62%、+10.18%。这些只是描述性对比，**不是优化收益承诺或统计显著性结论**。第3批首尾基线接近，其去阴影基本没有变化，隐藏图片反而更慢。

### 绑定、期限超时与回收

| 批次/场景 | 帧数 | 超DEADLINE | 完整绑定次数 | 绑定壁钟P95 ms | 绑定线程CPU P95 ms |
|---|---:|---:|---:|---:|---:|
| 1 首基线 | 178 | 2.81% | 22 | 8.47 | 4.08 |
| 1 尾基线 | 178 | 1.12% | 22 | 10.06 | 3.64 |
| 2 首基线 | 178 | 1.69% | 22 | 8.34 | 4.93 |
| 2 尾基线 | 178 | 2.25% | 22 | 10.03 | 5.52 |
| 3 首基线 | 178 | 1.12% | 22 | 7.45 | 3.76 |
| 3 尾基线 | 178 | 1.12% | 22 | 6.59 | 3.66 |
| 1 预缓存 | 179 | 0.56% | 0 | 无样本 | 无样本 |
| 2 预缓存 | 178 | 2.25% | 0 | 无样本 | 无样本 |
| 3 预缓存 | 179 | 0.56% | 0 | 无样本 | 无样本 |

15个暖态窗口新建Holder均为0；正常配置含预热累计创建10个、附着7个，不随100条数据全部创建。三个缓存场景均0次GC，第二批仍有长帧，因此GC不能解释所有长帧。六个基线仅第1批首基线出现1次GC，其余5个无GC。CPU与壁钟的差距提示等待/调度参与，但两者P95不能相减当作精确等待时长。

### 帧阶段分布

六个正常配置场景，各自阶段P95再取中位数；括号为六场景范围，单位ms。

| 阶段 | P95中位数（范围） | 解释 |
|---|---:|---|
| TOTAL | 28.510（27.601–44.117） | 整帧长尾 |
| UNKNOWN_DELAY | 3.271（2.741–9.172） | UI线程开始处理帧前的等待，不能单凭此项定位某个进程 |
| ANIMATION | 7.325（6.750–9.356） | 包含本测试Choreographer内scrollBy及其同步工作，不只是视觉动画 |
| LAYOUT_MEASURE | 0.276（0.229–0.486） | 常规遍历阶段的布局测量 |
| DRAW | 0.417（0.337–0.532） | UI绘制阶段 |
| SYNC | 0.422（0.350–0.639） | 显示列表与渲染线程同步 |
| COMMAND_ISSUE | 2.141（1.879–2.395） | 渲染命令提交 |
| SWAP_BUFFERS | 16.586（16.213–16.624） | 交换缓冲阶段；包含等待可能，不能等同应用CPU执行 |
| GPU | 22.174（16.164–22.864） | 本机软件GPU环境的GPU完成阶段统计 |

**不能据LAYOUT_MEASURE较低就排除卡片布局成本。** 测试在Choreographer回调内调用scrollBy，进入视口时的部分测量/布局会同步发生在该回调，计入ANIMATION阶段。缓存探针同时减少这部分工作，尚未把绑定、测量和图片失效完全拆开。

## 可能原因、源码依据与判断

| 优先级 | 可能原因 | 证据强度与下一步 |
|---|---|---|
| 高 | 进入视口时完整绑定、图片请求重建及连带布局失效 | 已实测绑定6.59–10.06ms P95；缓存探针两批显著改善、三批回调阶段下降。支持“重绑相关路径有成本”，未证明某个子调用占比 |
| 高 | 渲染/交换缓冲长尾，软件GPU及共享宿主调度放大 | 0绑定/0GC仍45.68ms，GPU/交换缓冲/等待阶段同时偏高；需真机release和Perfetto分离。未证明具体宿主进程或物理GPU瓶颈 |
| 中 | 状态刷新触发整批内容变更、附着行重复绑定 | 上一轮100门店ONLINE→REFRESHING→ONLINE，200行changed通知、28次额外完整绑定；发生在纯滚动采样之后，不能解释本次稳态窗口 |
| 中 | 刷新提交后恢复旧锚点，可能造成滚动回跳 | HomeFragment提交前捕获anchor，异步差量完成后无滚动状态判断即restore；仅静态风险，未复现，须并发刷新+手势测试 |
| 待拆分 | 多层带权重LinearLayout及文本重新设置 | 源码存在嵌套权重；目前没有单独布局变体和调用栈，不能宣称“层级深就是主因” |
| 低于以上 | 2dp阴影、主图/占位绘制本身 | 去阴影收益不稳定，稳定首尾基线批次仅-0.81%；隐藏图片第三批+10.18%。不足以支持优先牺牲视觉 |

### 完整绑定链路

生产路径：`StoreListAdapter.onBindViewHolder → CatalogRenderer.bindStore → CatalogImageMetadataRefresh.bind → AfterSaleImageLoader.load / CatalogImages.thumbnail`。

- `CatalogRenderer.bindStore` 每次覆盖文本、距离、两个图片、监听；距离判断调用一次 `CatalogNetworkAccess.available`，两个图片render各再调用一次。同卡片正常完整绑定路径合计3次网络可用性检查，每次读取activeNetwork及networkCapabilities。它们位于主线程，有跨系统服务访问的可能；**尚未单独测出其耗时，不能说绑定的几毫秒全部由它导致**。
- 两个图片加载器每次进入都先 `Glide.clear`，重置占位、状态与监听；主图随后重新构造load请求。缓存命中避免HTTP，并不消除全部主线程管理工作。
- 回收时还会释放两个图片目标。扩大Holder缓存会同时跳过部分release、重新绑定和失效工作，因此本探针无法单独证明“Glide有问题”。

源码定位（均指冻结快照）：

- [StoreListAdapter.kt:70](C:/Users/caid0/.codex/worktrees/recyclerview-performance/-Demo-master/.runtime/recyclerview-20261007/android-app/app/src/main/java/com/fandazi/app/feature/store/StoreListAdapter.kt:70)
- [CatalogRenderer.kt:22](C:/Users/caid0/.codex/worktrees/recyclerview-performance/-Demo-master/.runtime/recyclerview-20261007/android-app/app/src/main/java/com/fandazi/app/feature/store/CatalogRenderer.kt:22)
- [CatalogNetworkAccess.kt:10](C:/Users/caid0/.codex/worktrees/recyclerview-performance/-Demo-master/.runtime/recyclerview-20261007/android-app/app/src/main/java/com/fandazi/app/core/cache/CatalogNetworkAccess.kt:10)
- [CatalogImageMetadataRefresh.kt:24](C:/Users/caid0/.codex/worktrees/recyclerview-performance/-Demo-master/.runtime/recyclerview-20261007/android-app/app/src/main/java/com/fandazi/app/core/image/CatalogImageMetadataRefresh.kt:24)
- [AfterSaleImageLoader.kt:33](C:/Users/caid0/.codex/worktrees/recyclerview-performance/-Demo-master/.runtime/recyclerview-20261007/android-app/app/src/main/java/com/fandazi/app/core/image/AfterSaleImageLoader.kt:33)
- [卡片XML](C:/Users/caid0/.codex/worktrees/recyclerview-performance/-Demo-master/.runtime/recyclerview-20261007/android-app/app/src/main/res/layout/item_group_buy_store_card.xml)

### 正式首页特有的状态更新风险

[HomeFragment.kt:75](C:/Users/caid0/.codex/worktrees/recyclerview-performance/-Demo-master/.runtime/recyclerview-20261007/android-app/app/src/main/java/com/fandazi/app/feature/home/HomeFragment.kt:75)每次收集状态会更新来源提示、递归检查可见图片、重设分类样式并submitState。行内容比较包含source，且Adapter未提供局部payload，来源变化就可能完整重绑。建议优先验证只更新实际受影响的距离/图片模式，保留离线与权限语义。

同文件87行捕获的anchor在异步提交完成后恢复。[ListAnchor.kt:20](C:/Users/caid0/.codex/worktrees/recyclerview-performance/-Demo-master/.runtime/recyclerview-20261007/android-app/app/src/main/java/com/fandazi/app/feature/store/ListAnchor.kt:20)执行 `scrollToPositionWithOffset`。若用户在差量期间继续拖动，旧位置可能覆盖新位置；这是“顿一下/回跳”的候选机制，需要正式页面手势与刷新并发复现。

滚动监听自身会保存首可见行键和偏移，但 `rememberAnchor` 只写两个SavedStateHandle字段，不会主动发出新的目录state。`currentList.any` 在本数据的第一条门店即命中，不是每帧扫描全部100/500条；本轮没有依据把它描述为全量扫描瓶颈。

## 建议验证顺序及对当前方案的影响

1. 固定真机与release/profileable构建，在正式HomeFragment用同一数据、图片缓存和手势复测；采Perfetto FrameTimeline、主线程/RenderThread及Binder切片。把长帧与bind、网络状态读取、图片clear、测量事件关联起来。保留本次模拟器结果作为诊断线索，不用它直接作上线性能门槛。
2. 将一次卡片绑定中的网络状态读取合并、只在图片身份/URL/模式变化时重置请求，分别做单变量原型；同时验证回收串图、离线缓存、点击重试及生命周期安全。依据主线程耗时及帧变化决定是否采用，不直接跳过生产释放规则。
3. 单独测ONLINE/REFRESHING/OFFLINE刷新与用户拖动并发，验证内容payload和锚点恢复条件。上一轮额外28次重绑是此场景的明确起点。
4. 只有trace证实measure/layout或GPU绘制占主导，再评估布局简化、图片尺寸、阴影策略。不要仅凭静态XML层级重写整个卡片。

本轮不改缓存大小、不删除阴影、不隐藏图片、不更改路由或业务数据。文档给出排查优先级，不宣称已解决卡顿。

## 运行、失败及验收记录

实际工作目录为独立工作树；构建在其 `.runtime/recyclerview-20261007/android-app` 中执行。环境变量JAVA_HOME指向 `C:\Users\caid0\.jdks\ms-17.0.17`，ANDROID_HOME指向本机SDK。

```powershell
./gradlew.bat :app:assembleDebug :app:assembleDebugAndroidTest --offline --no-daemon --max-workers=1 --console=plain -PdebugApiBaseUrl=http://127.0.0.1:9/api/
& 'D:\project\-Demo-master\.venv\Scripts\python.exe' -X utf8 docs/experiments/home-scroll-diagnosis-20261007/run_diagnosis.py
& 'D:\project\-Demo-master\.venv\Scripts\python.exe' -X utf8 docs/experiments/home-scroll-diagnosis-20261007/analyze.py
& 'D:\project\-Demo-master\.venv\Scripts\python.exe' -X utf8 docs/experiments/home-scroll-diagnosis-20261007/verify.py
```

设备执行器明确使用 `adb -P 5041 -s emulator-5580`，instrumentation类 `com.fandazi.app.experiment.HomeScrollDiagnosisTest`，batch参数1/2/3。最终构建退出0（31秒）；三批各 `OK (1 test)`，执行器退出0，分别47.55/47.65/47.57秒；统计与冻结核验均退出0。

首次r1构建成功，但首场景在采样前因无障碍树包名返回unknown而失败，未生成有效帧样本；虽然ADB instrumentation外层退出0，JUnit为失败，执行器正确退出1。证据见 `failed-r1/`。r2改用系统焦点读取并编译成功，静态设备探查发现 `dumpsys window windows` 不含焦点字段，未作为测量版本；r3改成实际可用的 `dumpsys window` 后重新冻结、构建及三批重跑。焦点通过标准始终是目标应用，没有降低标准或删除慢样本。

完整原始数据为同目录 `batch-1.json`、`batch-2.json`、`batch-3.json`，汇总为 `summary.json`，运行与摘要为 `run-summary.json`，冻结核对为 `verification.json`。报告按步骤验收见 `acceptance.md`。上一轮证据见 [RecyclerView实验报告](../recyclerview-20261007/report.md)。

局限：Debug/JIT、共享宿主、软件GPU、短暖路径、单一合成图片、小样本批次；前后焦点通过不证明采样中每一刻绝无系统干扰。未做正式业务后端、真实套餐双图、快速fling、刷新并发、release真机、Figma逐屏或Maestro端到端验收。它们是后续定位/修复的验证范围，本次不写成已通过。
