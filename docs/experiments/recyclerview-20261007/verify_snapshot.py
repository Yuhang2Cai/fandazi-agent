"""核对实验冻结文件及当前来源差异；只读原工作树，不将其他会话的新修改同步进正在测量的快照。"""
from pathlib import Path
import hashlib,json

ROOT=Path(__file__).resolve().parents[3]
RUN=ROOT/'.runtime/recyclerview-20261007'
SOURCE=Path('D:/project/phone-agent/.worktrees/fandazi-ai/android-app')

def digest(path):
    """流式读取文件摘要，缺失文件用明确空值报告而非忽略。"""
    if not path.is_file():return None
    result=hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):result.update(block)
    return result.hexdigest()

manifest=json.loads((RUN/'source-manifest.json').read_text(encoding='utf-8'))
snapshot_changed=[]
source_changed=[]
for item in manifest:
    if digest(RUN/'android-app'/item['path'])!=item['sha256']:snapshot_changed.append(item['path'])
    if digest(SOURCE/item['path'])!=item['sha256']:source_changed.append(item['path'])
result={'frozenFiles':len(manifest),'manifestSha256':digest(RUN/'source-manifest.json'),
        'snapshotChanged':snapshot_changed,'sourceChangedSinceFreeze':source_changed,
        'testSourceSha256':digest(ROOT/'docs/experiments/recyclerview-20261007/RecyclerPerformanceExperiment.kt'),
        'builtTestSourceSha256':digest(RUN/'android-app/app/src/androidTest/java/com/fandazi/app/experiment/RecyclerPerformanceExperiment.kt')}
(RUN/'snapshot-verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(result,ensure_ascii=False))
assert not snapshot_changed,'冻结快照发生变化，不能沿用测量结果'
assert result['testSourceSha256']==result['builtTestSourceSha256'],'报告附带测试与构建测试不一致'
