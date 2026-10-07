"""创建可审计的消融补丁：只改新实验快照，逐段精确匹配，保留原始快照不动。"""
from pathlib import Path
import json,hashlib,difflib

ROOT=Path(__file__).resolve().parents[3]
DOCS=Path(__file__).resolve().parent
OLD=ROOT/'.runtime/recyclerview-20261007/android-app'
APP=ROOT/'.runtime/home-ablation-20261007/android-app'
PACKAGE='com.fandazi.app.core.perf.HomeAblationProbe'
J='app/src/main/java/com/fandazi/app/'
changes=[]

def replace(path,old,new):
    """每处只允许唯一匹配；来源不符立即停止，避免静默把消融打到不同版本。"""
    source=path.read_text(encoding='utf-8')
    assert source.count(old)==1,(path,old)
    path.write_text(source.replace(old,new),encoding='utf-8')

def main():
    """先验证旧清单和新副本，再生成五文件补丁与新增类；不能重复运行到已改快照。"""
    manifest=json.loads((ROOT/'docs/experiments/recyclerview-20261007/source-manifest.json').read_text(encoding='utf-8'))
    for item in manifest:
        for base in [OLD,APP]:assert hashlib.sha256((base/item['path']).read_bytes()).hexdigest()==item['sha256'],str(base/item['path'])
    # 网络消融保留available的目录失败门禁，只包装平台连接查询。
    path=APP/J/'core/cache/CatalogNetworkAccess.kt'
    replace(path,'fun connected(context:Context):Boolean {','fun connected(context:Context):Boolean = '+PACKAGE+'.connected {')
    replace(path,'val network=manager.activeNetwork ?: return false;return manager.getNetworkCapabilities(network)?.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)==true}',
            'val network=manager.activeNetwork;network!=null && manager.getNetworkCapabilities(network)?.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)==true}')
    # 加载器入口消融发生在元数据render读取网络状态之后；确保NET和IMAGE可以分别观察。
    for relative,signature,thumbnail in [
        ('core/image/AfterSaleImageLoader.kt','fun load(image:ImageView,url:String?,alt:String?,options:CatalogImageRequestOptions,refreshMetadata:()->Unit) {','false'),
        ('feature/store/CatalogImages.kt','fun thumbnail(image:ImageView,url:String?,alt:String?,options:CatalogImageRequestOptions,refresh:()->Unit) {','true')]:
        replace(APP/J/relative,signature,signature+'\n        // 仅隔离消融APK：用暖态真实显示快照替代本次加载入口，返回后不执行请求重建。\n        if('+PACKAGE+'.replay(image,'+thumbnail+'))return')
    # 文本分支不消除距离的网络查询，避免TEXT间接同时消融NET。
    path=APP/J/'feature/store/CatalogRenderer.kt'
    replace(path,'            card.findViewById<TextView>(R.id.store_name).text = store.name',
            '            // 消融保持距离网络读取次数，文字冻结只用于合成场景成本定位。\n            val renderedDistance=if(!com.fandazi.app.core.cache.CatalogNetworkAccess.available(card.context))"距离未知"else distance(store.distanceMeters)\n            if(!'+PACKAGE+'.skipText) {\n            if('+PACKAGE+'.active)'+PACKAGE+'.textGroups++\n            card.findViewById<TextView>(R.id.store_name).text = store.name')
    replace(path,'            card.findViewById<TextView>(R.id.store_distance).text = if(!com.fandazi.app.core.cache.CatalogNetworkAccess.available(card.context))"距离未知"else distance(store.distanceMeters)',
            '            card.findViewById<TextView>(R.id.store_distance).text = renderedDistance\n            }')
    replace(path,'            val deal = store.featuredDeal','            val deal = store.featuredDeal\n            // 套餐文字与门店文字共同冻结，图片绑定及身份更新继续执行。\n            if(!'+PACKAGE+'.skipText) {')
    replace(path,'            // 套餐不存在时没有可刷新对象','            }\n            // 套餐不存在时没有可刷新对象')
    # XML只替换根类，全部尺寸、嵌套结构、阴影和图片可见性保持相同。
    path=APP/'app/src/main/res/layout/item_group_buy_store_card.xml'
    source=path.read_text(encoding='utf-8')
    source=source.replace('<LinearLayout xmlns:','<com.fandazi.app.core.perf.AblationCardLayout xmlns:',1)
    tail=source.rfind('</LinearLayout>')
    assert tail>0
    source=source[:tail]+'</com.fandazi.app.core.perf.AblationCardLayout>'+source[tail+len('</LinearLayout>'):]
    path.write_text(source,encoding='utf-8')
    target=APP/J/'core/perf/HomeAblationProbe.kt'
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_bytes((DOCS/'HomeAblationProbe.kt').read_bytes())
    # 归档实际差异及摘要；新类单独保存，生产副本补丁可在冻结版本上复现。
    patch=[]
    for item in manifest:
        path=APP/item['path'];sha=hashlib.sha256(path.read_bytes()).hexdigest()
        if sha!=item['sha256']:
            changes.append({'path':item['path'],'before':item['sha256'],'after':sha})
            patch.extend(difflib.unified_diff((OLD/item['path']).read_text(encoding='utf-8').splitlines(True),path.read_text(encoding='utf-8').splitlines(True),fromfile='a/'+item['path'],tofile='b/'+item['path']))
    assert len(changes)==5,changes
    (DOCS/'ablation.patch').write_text(''.join(patch),encoding='utf-8')
    (DOCS/'snapshot-changes.json').write_text(json.dumps(changes,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(changes,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
