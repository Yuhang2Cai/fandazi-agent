// 回收列表隔离实验：只在设备测试APK中构造合成数据，调用冻结生产投影、Adapter和XML，不访问业务服务。
package com.fandazi.app.experiment

import android.os.*
import android.view.*
import android.widget.FrameLayout
import androidx.recyclerview.widget.RecyclerView
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.fandazi.app.MainActivity
import com.fandazi.app.feature.agent.*
import com.fandazi.app.feature.home.CatalogState
import com.fandazi.app.feature.store.*
import com.fandazi.app.core.cache.*
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/** 实验固定180次逐帧滚动和三种规模；窗口帧数据包含覆盖层宿主，不等同正式页面端到端或真机指标。 */
@RunWith(AndroidJUnit4::class)
class RecyclerPerformanceExperiment {
    /** 单批独立应用进程，按固定顺序测量两类生产列表；不改业务源码和数据库。 */
    @Test fun measureFrozenProductionLists() {
        val instrumentation=InstrumentationRegistry.getInstrumentation()
        val batch=InstrumentationRegistry.getArguments().getString("batch") ?: "0"
        val results=JSONArray()
        ActivityScenario.launch(MainActivity::class.java).use { scenario ->
            // 宿主初始化仅访问本实验编译指定的关闭端口；等启动动画结束后开始测量。
            Thread.sleep(1800)
            for(kind in listOf("chat","home")) for(size in if(kind=="chat") listOf(50,200,1000) else listOf(30,100,500)) {
                val result=JSONObject().put("kind",kind).put("size",size).put("batch",batch)
                lateinit var list:RecyclerView
                lateinit var overlay:FrameLayout
                lateinit var adapter:RecyclerView.Adapter<*>
                val messages=List(size){ index->ChatMessage("合成历史${index}："+"固定长度消息用于列表测量。".repeat(4),index%2==0,displayKey="synthetic-$index") }
                val state=AgentUiState(messages=messages)
                // 合成资源同样遵守生产边界的标准UUID校验，不能用短字符串绕过真实身份规范。
                val stores=List(size){ index->CatalogStore("00000000-0000-0000-0000-${(index+1).toString().padStart(12,'0')}","合成门店$index","perf","测试",5000,"固定合成地址","09:00-21:00",4.5,100,listOf(20,20,20,20,20),500L,"http://10.0.2.2:18189/image.png?id=$index","实验合成图片",null) }
                val ready=CountDownLatch(1)
                // 宿主的关闭业务端口会把全局公开读取状态置离线；本场景先实际读取独立图片服务，再仅在测试进程恢复夹具的在线状态。
                // 该操作不修改产品网络门禁，也不把真实业务服务失败包装成成功；随后逐图验证生产加载器确实拿到合成图片。
                JSONObject(java.net.URL("http://10.0.2.2:18189/metrics").readText())
                scenario.onActivity { activity ->
                    CatalogNetworkAccess.observedHttpSuccess()
                    assertTrue("专用设备必须有平台网络连接",CatalogNetworkAccess.connected(activity))
                    // 高度约束与正式页面相同方向，排除ScrollView无限测量；保留首页默认动画及聊天关闭变化动画的生产配置。
                    overlay=FrameLayout(activity)
                    list=RecyclerView(activity).apply{layoutManager=LinearLayoutManager(activity)}
                    overlay.addView(list,FrameLayout.LayoutParams(-1,-1))
                    activity.addContentView(overlay,ViewGroup.LayoutParams(-1,-1))
                    if(kind=="chat") {
                        list.itemAnimator=null;list.setItemViewCacheSize(4)
                        val chat=AgentMessageAdapter({_,_->},{},{},{},{})
                        adapter=chat;list.adapter=chat
                        chat.submitRows(AgentRenderRows.project(state,true){false}){ready.countDown()}
                    } else {
                        val home=StoreListAdapter({_,_->},{})
                        adapter=home;list.adapter=home
                        home.submitState(CatalogState(stores=stores)){ready.countDown()}
                    }
                }
                assertTrue("初始差量必须提交",ready.await(10,TimeUnit.SECONDS));settle(scenario,list)
                scenario.onActivity {
                    result.put("initialCreates",creates(adapter)).put("initialAttached",list.childCount)
                    assertTrue("不得按总条数创建全部Holder",creates(adapter)<40)
                }
                // 先遍历测量路径让布局、字体和图片进入暖态，避免把首张图片下载归入稳定滚动统计。
                scroll(scenario,list,180)
                scenario.onActivity{(list.layoutManager as LinearLayoutManager).scrollToPositionWithOffset(0,0)}
                settle(scenario,list);Thread.sleep(1000)
                if(kind=="home") {
                    var loaded=false
                    repeat(100) {
                        if(!loaded){scenario.onActivity {
                            val image=list.getChildAt(0)?.findViewById<android.widget.ImageView>(com.fandazi.app.R.id.store_image)
                            loaded=image?.contentDescription=="实验合成图片"
                        };if(!loaded)Thread.sleep(50)}
                    }
                    assertTrue("暖态滚动前必须看到生产加载器真实图片成功态，不能测缺图占位",loaded)
                    result.put("warmImageVerified",true)
                }
                // 对暖态作实证计数：只读本实验服务，采样窗口内新增图片请求单独记录，不假设缓存必然命中。
                val imageBefore=JSONObject(java.net.URL("http://10.0.2.2:18189/metrics").readText()).getLong("requests")
                val frames=java.util.Collections.synchronizedList(mutableListOf<Pair<Long,Long>>())
                var dropped=0
                val thread=HandlerThread("recycler-perf-frames").apply{start()}
                val listener=Window.OnFrameMetricsAvailableListener { _,metrics,missed ->
                    synchronized(frames){frames.add(metrics.getMetric(FrameMetrics.TOTAL_DURATION) to metrics.getMetric(FrameMetrics.DEADLINE));dropped+=missed}
                }
                val memoryBefore=Debug.getPss()
                val runtimeBefore=Debug.getRuntimeStats()
                scenario.onActivity{it.window.addOnFrameMetricsAvailableListener(listener,Handler(thread.looper))}
                val start=SystemClock.elapsedRealtimeNanos()
                scroll(scenario,list,180)
                val elapsed=(SystemClock.elapsedRealtimeNanos()-start)/1e6
                scenario.onActivity{it.window.removeOnFrameMetricsAvailableListener(listener)}
                result.put("measuredImageRequests",JSONObject(java.net.URL("http://10.0.2.2:18189/metrics").readText()).getLong("requests")-imageBefore)
                val drain=CountDownLatch(1);Handler(thread.looper).post{drain.countDown()};assertTrue(drain.await(5,TimeUnit.SECONDS))
                thread.quitSafely();thread.join(2000)
                val runtimeAfter=Debug.getRuntimeStats()
                val measured=synchronized(frames){frames.toList()}
                assertTrue("必须采集真实窗口帧",measured.size>=120)
                val sorted=measured.map{it.first/1e6}.sorted()
                result.put("frames",measured.size).put("frameP50Ms",percentile(sorted,.5)).put("frameP95Ms",percentile(sorted,.95)).put("frameP99Ms",percentile(sorted,.99))
                    .put("over16_67Ratio",measured.count{it.first>16_666_667}.toDouble()/measured.size)
                    .put("deadlineExceededRatio",measured.count{it.second>0 && it.first>it.second}.toDouble()/measured.size)
                    .put("validDeadlines",measured.count{it.second>0}).put("callbackDrops",dropped)
                    .put("elapsedMs",elapsed).put("pssBeforeKb",memoryBefore).put("pssAfterKb",Debug.getPss())
                    .put("frameDurationsNanos",JSONArray(measured.map{it.first})).put("frameDeadlinesNanos",JSONArray(measured.map{it.second}))
                for(key in listOf("art.gc.gc-count","art.gc.bytes-allocated","art.gc.gc-time")) {
                    result.put(key,(runtimeAfter[key]?.toLongOrNull() ?: 0)-(runtimeBefore[key]?.toLongOrNull() ?: 0))
                }
                scenario.onActivity{result.put("createsAfterScroll",creates(adapter)).put("bindsAfterScroll",binds(adapter)).put("attachedAfterScroll",list.childCount);assertTrue(creates(adapter)<60)}
                if(kind=="chat")measureProjection(scenario,state,result)
                else measureHomeRefresh(scenario,list,adapter as StoreListAdapter,stores,result)
                scenario.onActivity {
                    // 附着Holder及回收池按生产退出路径释放，不将上个场景的View继续带入下一场景。
                    for(index in 0 until list.childCount){val holder=list.getChildViewHolder(list.getChildAt(index));when(val a=adapter){is AgentMessageAdapter->a.release(holder);is StoreListAdapter->a.release(holder)}}
                    list.adapter=null;list.recycledViewPool.clear();(overlay.parent as ViewGroup).removeView(overlay)
                }
                results.put(result)
                // 每个规模完成即保存，后续失败仍保留已实测原始结果，不把部分运行写成整批通过。
                val output=File(instrumentation.targetContext.getExternalFilesDir(null),"performance/recycler-experiment-$batch.json")
                output.parentFile!!.mkdirs();output.writeText(JSONObject().put("samples",results).put("completed",results.length()==6).toString(2))
            }
        }
    }

    /** 生产投影直接在主线程运行，记录200次完整历史扫描；纯文本和含历史卡片/进度分别测量。 */
    private fun measureProjection(scenario:ActivityScenario<MainActivity>,state:AgentUiState,result:JSONObject) {
        val mixed=state.copy(messages=state.messages.mapIndexed { index,message ->
            if(message.fromUser)message else message.copy(cards=listOf(AgentCardPayload("store",storePublicId="perf-$index",fields=mapOf("name" to "合成门店","description" to "固定说明"),historicalReadOnly=true)),
                events=listOf(AgentEvent(index.toLong(),"progress","合成步骤",payload=mapOf("stepId" to "s1","stepStatus" to "completed"))))
        })
        for((name,input) in listOf("plain" to state,"mixed" to mixed)) {
            val times=mutableListOf<Double>();var rows=0;var reused=0
            scenario.onActivity {
                repeat(50){AgentRenderRows.project(input,true){false}}
                val previous=AgentRenderRows.project(input,true){false}
                repeat(200){val started=SystemClock.elapsedRealtimeNanos();val projected=AgentRenderRows.project(input,true){false};times+=(SystemClock.elapsedRealtimeNanos()-started)/1e6;rows=projected.size}
                val draft=AgentRenderRows.project(input.copy(composerText="仅输入草稿"),true){false}
                assertEquals("草稿不会改变展示内容",previous,draft)
                reused=previous.indices.count{previous[it]===draft[it]}
            }
            result.put("${name}Projection",JSONObject().put("samples",times.size).put("rows",rows).put("p50Ms",percentile(times.sorted(),.5)).put("p95Ms",percentile(times.sorted(),.95)).put("p99Ms",percentile(times.sorted(),.99)).put("draftReusedRows",reused).put("timesMs",JSONArray(times)))
        }
    }

    /** 同一批门店从在线到刷新再回在线，验证仅来源变化是否通知所有行及重绑已有图片。 */
    private fun measureHomeRefresh(scenario:ActivityScenario<MainActivity>,list:RecyclerView,adapter:StoreListAdapter,stores:List<CatalogStore>,result:JSONObject) {
        var changes=0;var full=0
        val observer=object:RecyclerView.AdapterDataObserver(){override fun onChanged(){full++};override fun onItemRangeChanged(start:Int,count:Int,payload:Any?){changes+=count}}
        val startBinds=adapter.metrics.binds.sum()
        scenario.onActivity{adapter.registerAdapterDataObserver(observer)}
        for(status in listOf(CatalogReadStatus.REFRESHING,CatalogReadStatus.ONLINE)) {
            val latch=CountDownLatch(1)
            scenario.onActivity{adapter.submitState(CatalogState(stores=stores,metadata=CatalogReadMetadata(status=status))){latch.countDown()}}
            assertTrue(latch.await(10,TimeUnit.SECONDS));settle(scenario,list)
        }
        scenario.onActivity{adapter.unregisterAdapterDataObserver(observer)}
        result.put("sourceOnlyChangedRows",changes).put("sourceOnlyFullNotifications",full).put("sourceOnlyExtraBinds",adapter.metrics.binds.sum()-startBinds)
    }

    /** 每个显示帧滚动固定像素，半程反向；CountDownLatch只在测试线程等待，不堵塞UI线程。 */
    private fun scroll(scenario:ActivityScenario<MainActivity>,list:RecyclerView,count:Int) {
        val done=CountDownLatch(1)
        scenario.onActivity {
            var remaining=count
            val callback=object:Choreographer.FrameCallback {
                override fun doFrame(time:Long){list.scrollBy(0,if(remaining>count/2)48 else -48);remaining--;if(remaining>0)Choreographer.getInstance().postFrameCallback(this) else done.countDown()}
            }
            Choreographer.getInstance().postFrameCallback(callback)
        }
        assertTrue("滚动必须在30秒内完成",done.await(30,TimeUnit.SECONDS))
    }
    /** 等真实布局完成再读取附着行，不用仅主线程空闲替代下一次布局。 */
    private fun settle(scenario:ActivityScenario<MainActivity>,list:RecyclerView) {
        repeat(100){var ready=false;scenario.onActivity{ready=list.childCount>0 && !list.isLayoutRequested && !list.isComputingLayout};if(ready){Thread.sleep(150);return};Thread.sleep(30)}
        error("列表布局未完成")
    }
    /** 同一计数口径读取生产Adapter诊断字段，不按类型数推导性能。 */
    private fun creates(adapter:RecyclerView.Adapter<*>):Long=when(adapter){is AgentMessageAdapter->adapter.metrics.creates.sum();is StoreListAdapter->adapter.metrics.creates.sum();else->error("不支持的列表")}
    /** 读取实际完整绑定；聊天正文payload另由既有生产计数器记录。 */
    private fun binds(adapter:RecyclerView.Adapter<*>):Long=when(adapter){is AgentMessageAdapter->adapter.metrics.binds.sum();is StoreListAdapter->adapter.metrics.binds.sum();else->error("不支持的列表")}
    /** 使用最近秩分位数；空集不得返回伪造零耗时。 */
    private fun percentile(sorted:List<Double>,p:Double):Double {require(sorted.isNotEmpty());return sorted[(kotlin.math.ceil(sorted.size*p).toInt()-1).coerceAtLeast(0)]}
}
