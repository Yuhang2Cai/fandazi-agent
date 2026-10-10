// 首页卡顿诊断：测试APK包装生产Adapter采样绑定和帧阶段，变体只改变一个诊断条件，不修改业务实现。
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
import com.fandazi.app.R
import com.fandazi.app.feature.home.CatalogState
import com.fandazi.app.feature.store.*
import com.fandazi.app.core.cache.CatalogNetworkAccess
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/** 三批由宿主脚本隔离进程；每批首尾基线估计漂移，中间三个变体轮换顺序减少顺序偏差。 */
@RunWith(AndroidJUnit4::class)
class HomeScrollDiagnosisTest {
    /** 采集100条合成门店的暖态滚动；断言只验证测量有效性，结果超预算不会被隐藏或丢弃。 */
    @Test fun diagnose() {
        val instrumentation=InstrumentationRegistry.getInstrumentation()
        val batch=(InstrumentationRegistry.getArguments().getString("batch") ?: "1").toInt()
        val variants=listOf("CACHE_PATH","NO_ELEVATION","NO_IMAGE_DRAW")
        val order=listOf("BASE_START")+List(3){variants[(it+batch-1)%3]}+listOf("BASE_END")
        val samples=JSONArray()
        // 数据与上一轮首页100条一致；无真实用户数据，无业务后台请求。
        val stores=List(100){index->CatalogStore("00000000-0000-0000-0000-${(index+1).toString().padStart(12,'0')}","合成门店$index","perf","测试",5000,"固定合成地址","09:00-21:00",4.5,100,listOf(20,20,20,20,20),500L,"http://10.0.2.2:18189/image.png?id=$index","实验合成图片",null)}
        ActivityScenario.launch(MainActivity::class.java).use { scenario ->
            Thread.sleep(2000)
            for(mode in order) {
                lateinit var list:RecyclerView
                lateinit var overlay:FrameLayout
                lateinit var adapter:TimedAdapter
                val ready=CountDownLatch(1)
                // 只在已成功访问独立图片夹具后恢复测试进程在线标记，保持生产图片加载路径。
                requests()
                scenario.onActivity { activity ->
                    CatalogNetworkAccess.observedHttpSuccess()
                    assertTrue("设备平台网络必须可用",CatalogNetworkAccess.connected(activity))
                    val delegate=StoreListAdapter({_,_->},{})
                    adapter=TimedAdapter(delegate,mode)
                    list=RecyclerView(activity).apply {layoutManager=LinearLayoutManager(activity);if(mode=="CACHE_PATH")setItemViewCacheSize(40)}
                    overlay=FrameLayout(activity)
                    overlay.addView(list,FrameLayout.LayoutParams(-1,-1))
                    activity.addContentView(overlay,ViewGroup.LayoutParams(-1,-1))
                    // 首次提交同步建立行集合后再连接包装Adapter，避免漏转发差量事件。
                    delegate.submitState(CatalogState(stores=stores)){list.adapter=adapter;ready.countDown()}
                }
                assertTrue("数据提交超时",ready.await(10,TimeUnit.SECONDS))
                Thread.sleep(500)
                scroll(scenario,list)
                scenario.onActivity{(list.layoutManager as LinearLayoutManager).scrollToPositionWithOffset(0,0)}
                Thread.sleep(1000)
                var loaded=false
                repeat(100){if(!loaded){scenario.onActivity{loaded=list.getChildAt(0)?.findViewById<View>(R.id.store_image)?.contentDescription=="实验合成图片"};if(!loaded)Thread.sleep(50)}}
                assertTrue("真实主图必须加载成功",loaded)
                val focusBefore=focus()
                assertEquals("采样前不允许系统ANR对话框或其它应用遮挡","com.fandazi.app",focusBefore)
                val imageBefore=requests()
                val frames=java.util.Collections.synchronizedList(mutableListOf<List<Long>>())
                var drops=0
                val thread=HandlerThread("home-diagnosis-frames").apply{start()}
                val handler=Handler(thread.looper)
                val listener=Window.OnFrameMetricsAvailableListener{_,metrics,missed->synchronized(frames){frames.add(METRICS.map{metrics.getMetric(it.second)});drops+=missed}}
                val result=JSONObject().put("mode",mode).put("batch",batch).put("warmImageVerified",loaded).put("focusBefore",focusBefore)
                scenario.onActivity{adapter.bindWall.clear();adapter.bindCpu.clear();adapter.measuredCreates=0;it.window.addOnFrameMetricsAvailableListener(listener,handler)}
                val memoryBefore=Debug.getPss()
                val runtimeBefore=Debug.getRuntimeStats()
                val start=SystemClock.elapsedRealtimeNanos()
                scroll(scenario,list)
                val elapsed=(SystemClock.elapsedRealtimeNanos()-start)/1e6
                scenario.onActivity{it.window.removeOnFrameMetricsAvailableListener(listener)}
                val drain=CountDownLatch(1);handler.post{drain.countDown()};assertTrue(drain.await(5,TimeUnit.SECONDS));thread.quitSafely();thread.join(2000)
                val runtimeAfter=Debug.getRuntimeStats()
                val focusAfter=focus()
                assertEquals("采样后不允许外部焦点遮挡","com.fandazi.app",focusAfter)
                val measured=synchronized(frames){frames.toList()}
                assertTrue("必须取得至少120帧",measured.size>=120)
                result.put("focusAfter",focusAfter).put("frameMetricNames",JSONArray(METRICS.map{it.first})).put("framesNanos",JSONArray(measured.map{JSONArray(it)}))
                    .put("callbackDrops",drops).put("elapsedMs",elapsed).put("measuredImageRequests",requests()-imageBefore)
                    .put("pssBeforeKb",memoryBefore).put("pssAfterKb",Debug.getPss())
                for(key in listOf("art.gc.gc-count","art.gc.bytes-allocated","art.gc.gc-time"))result.put(key,(runtimeAfter[key]?.toLongOrNull() ?: 0)-(runtimeBefore[key]?.toLongOrNull() ?: 0))
                scenario.onActivity{
                    result.put("bindWallNanos",JSONArray(adapter.bindWall)).put("bindCpuNanos",JSONArray(adapter.bindCpu))
                        .put("measuredCreates",adapter.measuredCreates).put("totalCreates",adapter.delegate.metrics.creates.sum()).put("attached",list.childCount)
                    // 大缓存只用于诊断，必须实际消除暖路径重绑才能用于解释结果。
                    if(mode=="CACHE_PATH")assertEquals("缓存探针必须覆盖整段暖路径",0,adapter.bindWall.size)
                    for(index in 0 until list.childCount)adapter.delegate.release(list.getChildViewHolder(list.getChildAt(index)))
                    list.adapter=null;list.recycledViewPool.clear();(overlay.parent as ViewGroup).removeView(overlay)
                }
                samples.put(result)
                // 场景逐个落盘，后续异常时保留先前样本，但只有全部完成才标记整批通过。
                val output=File(instrumentation.targetContext.getExternalFilesDir(null),"performance/home-diagnosis-$batch.json")
                output.parentFile!!.mkdirs();output.writeText(JSONObject().put("completed",samples.length()==5).put("samples",samples).toString(2))
            }
        }
    }

    /** 包装器只增加一致的计时；图片隐藏保留尺寸、请求与绑定，阴影变体只影响卡片elevation。 */
    private class TimedAdapter(val delegate:StoreListAdapter,val mode:String):RecyclerView.Adapter<RecyclerView.ViewHolder>() {
        val bindWall=mutableListOf<Long>()
        val bindCpu=mutableListOf<Long>()
        var measuredCreates=0
        override fun getItemCount()=delegate.itemCount
        override fun getItemViewType(position:Int)=delegate.getItemViewType(position)
        /** 创建仍调用生产XML；只在指定探针撤去阴影，其他结构完全一致。 */
        override fun onCreateViewHolder(parent:ViewGroup,viewType:Int):RecyclerView.ViewHolder {
            measuredCreates++
            return delegate.onCreateViewHolder(parent,viewType).also{if(mode=="NO_ELEVATION")it.itemView.elevation=0f}
        }
        /** 壁钟与线程CPU同时记录，区分完整绑定执行和等待/调度；变体操作计入同一窗口。 */
        override fun onBindViewHolder(holder:RecyclerView.ViewHolder,position:Int) {
            val wall=SystemClock.elapsedRealtimeNanos();val cpu=Debug.threadCpuTimeNanos()
            delegate.onBindViewHolder(holder,position)
            if(mode=="NO_IMAGE_DRAW"){
                holder.itemView.findViewById<View>(R.id.store_image).visibility=View.INVISIBLE
                holder.itemView.findViewById<View>(R.id.deal_image).visibility=View.INVISIBLE
            }
            bindCpu+=Debug.threadCpuTimeNanos()-cpu;bindWall+=SystemClock.elapsedRealtimeNanos()-wall
        }
        /** 保留生产释放语义，不将旧资源或监听泄漏至后续场景。 */
        override fun onViewRecycled(holder:RecyclerView.ViewHolder){delegate.onViewRecycled(holder);super.onViewRecycled(holder)}
    }

    /** 固定每个Choreographer回调48px、90次向下再90次向上，测试线程等待不阻塞主线程。 */
    private fun scroll(scenario:ActivityScenario<MainActivity>,list:RecyclerView) {
        val done=CountDownLatch(1)
        scenario.onActivity{
            var remaining=180
            val callback=object:Choreographer.FrameCallback{override fun doFrame(time:Long){list.scrollBy(0,if(remaining>90)48 else -48);remaining--;if(remaining>0)Choreographer.getInstance().postFrameCallback(this)else done.countDown()}}
            Choreographer.getInstance().postFrameCallback(callback)
        }
        assertTrue("滚动超时",done.await(30,TimeUnit.SECONDS))
    }
    /** 仅查询无敏感内容的夹具计数，计数差用于验证采样期没有远程图片下载。 */
    private fun requests():Long=JSONObject(java.net.URL("http://10.0.2.2:18189/metrics").readText()).getLong("requests")
    /** 无障碍树可能尚未建立；直接读取系统窗口焦点包名，仍要求目标应用，不能把未知当作通过。 */
    private fun focus():String {
        val descriptor=InstrumentationRegistry.getInstrumentation().uiAutomation.executeShellCommand("dumpsys window")
        val dump=android.os.ParcelFileDescriptor.AutoCloseInputStream(descriptor).bufferedReader().use{it.readText()}
        val line=dump.lineSequence().firstOrNull{it.contains("mCurrentFocus=")} ?: return "unknown"
        return if(line.contains("com.fandazi.app/")) "com.fandazi.app" else "other"
    }
    companion object {
        /** Android各帧阶段原始纳秒；不同阶段可能跨线程，分位数不能简单累加成TOTAL。 */
        private val METRICS=listOf("TOTAL" to FrameMetrics.TOTAL_DURATION,"DEADLINE" to FrameMetrics.DEADLINE,
            "UNKNOWN_DELAY" to FrameMetrics.UNKNOWN_DELAY_DURATION,"INPUT" to FrameMetrics.INPUT_HANDLING_DURATION,
            "ANIMATION" to FrameMetrics.ANIMATION_DURATION,"LAYOUT_MEASURE" to FrameMetrics.LAYOUT_MEASURE_DURATION,
            "DRAW" to FrameMetrics.DRAW_DURATION,"SYNC" to FrameMetrics.SYNC_DURATION,
            "COMMAND_ISSUE" to FrameMetrics.COMMAND_ISSUE_DURATION,"SWAP_BUFFERS" to FrameMetrics.SWAP_BUFFERS_DURATION,"GPU" to FrameMetrics.GPU_DURATION)
    }
}
