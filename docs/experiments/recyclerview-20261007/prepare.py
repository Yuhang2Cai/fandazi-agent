"""冻结安卓当前源码到实验专用目录；保留逐文件摘要，不更改原工作树或其他实验服务。"""
from pathlib import Path
import hashlib,json,shutil

SOURCE=Path('D:/project/phone-agent/.worktrees/fandazi-ai/android-app')
WORK=Path(__file__).resolve().parents[3]
TARGET=WORK/'.runtime/recyclerview-20261007/android-app'

def digest(path):
    """逐块计算文件摘要，避免模型资源全部载入内存。"""
    h=hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

# 只复制构建所需文件及固定本地资源，不复制缓存、旧产物、私有环境或其他实验运行目录。
if TARGET.exists():
    raise FileExistsError('冻结目录已经存在；请在新的独立实验工作树复现，不能覆盖既有证据。')
manifest=[]
for path in SOURCE.rglob('*'):
    relative=path.relative_to(SOURCE)
    if any(part in {'.git','.gradle','.idea','.kotlin','build'} for part in relative.parts):continue
    if not path.is_file():continue
    destination=TARGET/relative
    destination.parent.mkdir(parents=True,exist_ok=True)
    before=digest(path)
    shutil.copy2(path,destination)
    after=digest(path)
    assert before==after==digest(destination),f'复制期间源码变化：{relative}'
    manifest.append({'path':relative.as_posix(),'sha256':before,'bytes':path.stat().st_size})

# 编译使用独立项目缓存与独立输出；共享只读依赖下载缓存，不执行依赖更新或清理。
(TARGET.parent/'source-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
test=Path(__file__).with_name('RecyclerPerformanceExperiment.kt')
dest=TARGET/'app/src/androidTest/java/com/fandazi/app/experiment/RecyclerPerformanceExperiment.kt'
dest.parent.mkdir(parents=True,exist_ok=True)
shutil.copy2(test,dest)
print(json.dumps({'snapshot':str(TARGET),'files':len(manifest),'bytes':sum(x['bytes'] for x in manifest)},ensure_ascii=False))
