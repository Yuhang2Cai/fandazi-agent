"""从已验收诊断测试生成本轮消融测试；保留相同数据/滚动路径，精确替换采样和变体控制。"""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]
DOCS=Path(__file__).resolve().parent
source=(ROOT/'docs/experiments/home-scroll-diagnosis-20261007/HomeScrollDiagnosisTest.kt').read_text(encoding='utf-8')

def change(old,new):
    """唯一片段替换保护既有实验语义，来源漂移时直接失败而非生成不完整测试。"""
    global source
    assert source.count(old)==1,old
    source=source.replace(old,new)

# 名称与批次范围有意变化，数据和滚动步长保持原样。
source=source.replace('HomeScrollDiagnosisTest','HomeAblationTest').replace('home-diagnosis','home-ablation')
change('import com.fandazi.app.R','import com.fandazi.app.R\nimport com.fandazi.app.core.perf.HomeAblationProbe')
change('class HomeAblationTest {','class HomeAblationTest {\n    /** 每个scrollBy同步调用的壁钟时间，包括其内部绑定及测量。 */\n    private val scrollNanos=mutableListOf<Long>()')
change('val variants=listOf("CACHE_PATH","NO_ELEVATION","NO_IMAGE_DRAW")','val variants=listOf("NET","IMAGE","TEXT","MEASURE","NET_IMAGE")')
change('List(3){variants[(it+batch-1)%3]}','List(5){variants[(it+batch-1)%5]}')
change('layoutManager=LinearLayoutManager(activity);if(mode=="CACHE_PATH")setItemViewCacheSize(40)','layoutManager=LinearLayoutManager(activity)')
change('                scenario.onActivity{adapter.bindWall.clear();adapter.bindCpu.clear();adapter.measuredCreates=0;it.window.addOnFrameMetricsAvailableListener(listener,handler)}', '''                scenario.onActivity{
                    // 消融只在暖态窗口生效；提前复制真实图片，尺寸/可见性保持不变。
                    val card=list.getChildAt(0)
                    HomeAblationProbe.capture(card.findViewById(R.id.store_image),card.findViewById(R.id.deal_image))
                    result.put("imageWidthBefore",card.findViewById<View>(R.id.store_image).width)
                        .put("imageHeightBefore",card.findViewById<View>(R.id.store_image).height)
                    adapter.bindWall.clear();adapter.bindCpu.clear();adapter.measuredCreates=0;scrollNanos.clear()
                    HomeAblationProbe.begin(mode)
                    it.window.addOnFrameMetricsAvailableListener(listener,handler)
                }''')
change('scenario.onActivity{it.window.removeOnFrameMetricsAvailableListener(listener)}','scenario.onActivity{it.window.removeOnFrameMetricsAvailableListener(listener);HomeAblationProbe.end()}')
change('                    // 大缓存只用于诊断，必须实际消除暖路径重绑才能用于解释结果。\n                    if(mode=="CACHE_PATH")assertEquals("缓存探针必须覆盖整段暖路径",0,adapter.bindWall.size)', '''                    // 先核对被移除的工作确实命中；断言保持五批统一，不能为迎合结果改标准。
                    val probe=HomeAblationProbe
                    assertTrue("暖路径必须仍发生完整绑定",adapter.bindWall.isNotEmpty())
                    assertEquals("暖路径不应新建Holder",0,adapter.measuredCreates)
                    assertEquals("每张卡仍进入两个图片加载入口",adapter.bindWall.size*2,probe.imageCalls)
                    if(mode=="NET" || mode=="NET_IMAGE"){
                        assertEquals("网络查询必须实际消融",0,probe.networkCalls)
                        assertTrue("网络缓存分支必须命中",probe.networkCacheHits>0)
                    }else assertTrue("非网络消融必须保留平台读取",probe.networkCalls>0)
                    assertEquals("图片消融次数符合模式",if(mode=="IMAGE" || mode=="NET_IMAGE")probe.imageCalls else 0,probe.imageReplays)
                    assertEquals("文字消融次数符合模式",if(mode=="TEXT")0 else adapter.bindWall.size,probe.textGroups)
                    if(mode=="MEASURE")assertTrue("测量旁路必须实际命中",probe.measureBypasses>0)
                    else assertEquals("其他模式不跳过测量",0,probe.measureBypasses)
                    val main=list.getChildAt(0).findViewById<View>(R.id.store_image)
                    assertEquals("消融后仍显示已加载主图","实验合成图片",main.contentDescription)
                    assertEquals("图片宽度不变",result.getInt("imageWidthBefore"),main.width)
                    assertEquals("图片高度不变",result.getInt("imageHeightBefore"),main.height)
                    result.put("networkCalls",probe.networkCalls).put("networkCacheHits",probe.networkCacheHits)
                        .put("imageCalls",probe.imageCalls).put("imageReplays",probe.imageReplays).put("textGroups",probe.textGroups)
                        .put("measureCalls",probe.measureCalls).put("measureBypasses",probe.measureBypasses)
                        .put("networkNanos",JSONArray(probe.networkNanos)).put("measureNanos",JSONArray(probe.measureNanos))
                        .put("layoutNanos",JSONArray(probe.layoutNanos)).put("scrollNanos",JSONArray(scrollNanos)).put("postImageVerified",true)''')
change('samples.length()==5','samples.length()==7')
change('            return delegate.onCreateViewHolder(parent,viewType).also{if(mode=="NO_ELEVATION")it.itemView.elevation=0f}','            return delegate.onCreateViewHolder(parent,viewType)')
change('''            if(mode=="NO_IMAGE_DRAW"){
                holder.itemView.findViewById<View>(R.id.store_image).visibility=View.INVISIBLE
                holder.itemView.findViewById<View>(R.id.deal_image).visibility=View.INVISIBLE
            }
''','')
change('list.scrollBy(0,if(remaining>90)48 else -48);remaining--','val started=SystemClock.elapsedRealtimeNanos();list.scrollBy(0,if(remaining>90)48 else -48);scrollNanos+=SystemClock.elapsedRealtimeNanos()-started;remaining--')
change('bindCpu+=Debug.threadCpuTimeNanos()-cpu;bindWall+=SystemClock.elapsedRealtimeNanos()-wall','if(HomeAblationProbe.active){bindCpu+=Debug.threadCpuTimeNanos()-cpu;bindWall+=SystemClock.elapsedRealtimeNanos()-wall}')
# 同步更新继承说明，避免测试代码仍描述上一轮三个变体。
source=source.replace('三批由宿主脚本隔离进程；每批首尾基线估计漂移，中间三个变体轮换顺序减少顺序偏差。','五批由宿主脚本隔离进程；每批首尾基线估计漂移，中间五个消融完整轮换顺序。')
source=source.replace('包装器只增加一致的计时；图片隐藏保留尺寸、请求与绑定，阴影变体只影响卡片elevation。','包装器只增加一致计时；消融由新快照中的探针控制，不改变Holder池和滚动配置。')
source=source.replace('创建仍调用生产XML；只在指定探针撤去阴影，其他结构完全一致。','创建调用相同卡片XML；实验根类在基线完整执行LinearLayout，仅测量消融绕过子树。')
(DOCS/'HomeAblationTest.kt').write_text(source,encoding='utf-8')
target=ROOT/'.runtime/home-ablation-20261007/android-app/app/src/androidTest/java/com/fandazi/app/experiment/HomeAblationTest.kt'
target.write_text(source,encoding='utf-8')
print('已生成同源消融测试')
