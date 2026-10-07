// 首页消融专用探针：仅复制进隔离实验APK，冻结网络/图片/文字/测量以拆分成本，禁止合入业务源码。
package com.fandazi.app.core.perf

import android.content.Context
import android.content.res.ColorStateList
import android.graphics.drawable.Drawable
import android.graphics.drawable.BitmapDrawable
import android.os.SystemClock
import android.util.AttributeSet
import android.widget.ImageView
import android.widget.LinearLayout

/** 全部开关默认关闭，预热执行生产路径；由仪器测试在采样窗口主线程配置并复位。 */
object HomeAblationProbe {
    /** 采样开关只影响诊断计数；其余模式标志必须在采样结束后恢复。 */
    var active=false
    var networkCached=false
    var imageReplay=false
    var skipText=false
    var reuseMeasure=false
    /** 主线程诊断计数：区分目标代码真正被移除和只设置了未命中的开关。 */
    var networkCalls=0
    var networkCacheHits=0
    var imageCalls=0
    var imageReplays=0
    var textGroups=0
    var measureCalls=0
    var measureBypasses=0
    val networkNanos=mutableListOf<Long>()
    val measureNanos=mutableListOf<Long>()
    val layoutNanos=mutableListOf<Long>()
    private var mainImage:ImageState?=null
    private var dealImage:ImageState?=null

    /** 从已真实加载的图片复制显示内容，避免保留Glide可能回收的Bitmap；操作发生在采样前。 */
    private class ImageState(image:ImageView) {
        val drawable:Drawable=when(val source=image.drawable){
            is BitmapDrawable->BitmapDrawable(image.resources,source.bitmap.copy(android.graphics.Bitmap.Config.ARGB_8888,false))
            else->requireNotNull(source.constantState).newDrawable(image.resources).mutate()
        }
        val background=image.background?.constantState
        val tint:ColorStateList?=image.imageTintList
        val scale=image.scaleType
        val description=image.contentDescription
    }

    /** 保存两个暖态显示快照；仅合成数据同内容场景有效，不保证真实门店图片身份语义。 */
    fun capture(main:ImageView,deal:ImageView){mainImage=ImageState(main);dealImage=ImageState(deal)}

    /** 从固定模式开启单个或组合消融，清空预热计数；输入来自测试定义，不接受业务参数。 */
    fun begin(mode:String) {
        networkCached=mode=="NET" || mode=="NET_IMAGE"
        imageReplay=mode=="IMAGE" || mode=="NET_IMAGE"
        skipText=mode=="TEXT";reuseMeasure=mode=="MEASURE"
        networkCalls=0;networkCacheHits=0;imageCalls=0;imageReplays=0;textGroups=0;measureCalls=0;measureBypasses=0
        networkNanos.clear();measureNanos.clear();layoutNanos.clear();active=true
    }
    /** 退出消融状态；不把实验的在线假设或冻结内容带到宿主生命周期。 */
    fun end(){active=false;networkCached=false;imageReplay=false;skipText=false;reuseMeasure=false}

    /** 保留原网络判断闭包；NET只返回事先验证的在线值，平台调用计时覆盖真正执行的代码。 */
    fun connected(read:()->Boolean):Boolean {
        if(!active)return read()
        if(networkCached){networkCacheHits++;return true}
        networkCalls++
        val start=SystemClock.elapsedRealtimeNanos()
        return try{read()}finally{networkNanos+=SystemClock.elapsedRealtimeNanos()-start}
    }

    /** 返回true代表已由暖态图片替代完整加载入口；保留图片可见和尺寸，但不提供可上线的重试语义。 */
    fun replay(image:ImageView,thumbnail:Boolean):Boolean {
        if(!active)return false
        imageCalls++
        if(!imageReplay)return false
        val saved=requireNotNull(if(thumbnail)dealImage else mainImage)
        imageReplays++
        image.setImageDrawable(requireNotNull(saved.drawable.constantState).newDrawable(image.resources))
        image.background=saved.background?.newDrawable(image.resources)
        image.imageTintList=saved.tint;image.scaleType=saved.scale;image.contentDescription=saved.description
        // 点击与图片元数据不参与此测试；清理监听避免旧请求被误触发，不能用于业务交互验收。
        image.setOnClickListener(null);image.isClickable=false
        return true
    }
}

/** 原LinearLayout的实验子类：基线完整调用super，仅MEASURE在相同约束下故意复用子树尺寸。 */
class AblationCardLayout @JvmOverloads constructor(context:Context,attrs:AttributeSet?=null):LinearLayout(context,attrs) {
    private var previousWidthSpec=Int.MIN_VALUE
    private var previousHeightSpec=Int.MIN_VALUE
    private var savedWidth=0
    private var savedHeight=0

    /** 直接测量scrollBy触发的卡片工作；绕过只在有有效缓存且约束完全一致时生效。 */
    override fun onMeasure(widthSpec:Int,heightSpec:Int) {
        val probe=HomeAblationProbe
        val start=SystemClock.elapsedRealtimeNanos()
        if(probe.active)probe.measureCalls++
        if(probe.reuseMeasure && previousWidthSpec==widthSpec && previousHeightSpec==heightSpec && savedWidth>0 && savedHeight>0){
            probe.measureBypasses++
            setMeasuredDimension(savedWidth,savedHeight)
        } else {
            super.onMeasure(widthSpec,heightSpec)
            previousWidthSpec=widthSpec;previousHeightSpec=heightSpec;savedWidth=measuredWidth;savedHeight=measuredHeight
        }
        if(probe.active)probe.measureNanos+=SystemClock.elapsedRealtimeNanos()-start
    }
    /** 布局仍执行生产LinearLayout算法，单独记录以防将剩余布局成本归入绑定。 */
    override fun onLayout(changed:Boolean,left:Int,top:Int,right:Int,bottom:Int) {
        val start=SystemClock.elapsedRealtimeNanos()
        super.onLayout(changed,left,top,right,bottom)
        if(HomeAblationProbe.active)HomeAblationProbe.layoutNanos+=SystemClock.elapsedRealtimeNanos()-start
    }
}
