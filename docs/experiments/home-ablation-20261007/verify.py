"""主Agent按步骤验收消融证据：旧快照/主分支引用不变，测量版本冻结，模式计数真实命中。"""
from pathlib import Path
import hashlib,json,subprocess,ast

ROOT=Path(__file__).resolve().parents[3]
DOCS=Path(__file__).resolve().parent
RUN=ROOT/'.runtime/home-ablation-20261007'
APP=RUN/'android-app'
OLD=ROOT/'.runtime/recyclerview-20261007/android-app'

def digest(path):
    """流式核对源码和大APK；缺失文件明确失败，不把缺失当作空文件通过。"""
    if not path.is_file():return None
    value=hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):value.update(block)
    return value.hexdigest()

def main():
    """通过条件来自冻结计划；原始JSON、实际命中与Git引用都检查后才生成验收记录。"""
    baseline=json.loads((ROOT/'docs/experiments/recyclerview-20261007/source-manifest.json').read_text(encoding='utf-8'))
    manifest=json.loads((RUN/'source-manifest.json').read_text(encoding='utf-8'))
    frozen=json.loads((RUN/'freeze.json').read_text(encoding='utf-8'))
    runs=json.loads((RUN/'run-summary.json').read_text(encoding='utf-8'))
    summary=json.loads((RUN/'summary.json').read_text(encoding='utf-8'))
    build=json.loads((RUN/'build-result.json').read_text(encoding='utf-8-sig'))
    old_changes=[r['path'] for r in baseline if digest(OLD/r['path'])!=r['sha256']]
    new_changes=[r['path'] for r in manifest if digest(APP/r['path'])!=r['sha256']]
    assert not old_changes and not new_changes
    assert digest(RUN/'source-manifest.json')==runs['sourceManifestSha256']==frozen['manifestSha256']
    for name,key in [('plan.md','planSha256'),('HomeAblationProbe.kt','probeSha256'),('HomeAblationTest.kt','testSha256')]:assert digest(DOCS/name)==frozen[key]
    assert build['exit']==0 and len(runs['batches'])==5 and all(row['passed'] for row in runs['batches'])
    assert all(digest(ROOT/row['path'])==row['sha256'] for row in runs['apks'])
    rows=summary['samples']
    assert len(rows)==35
    for row in rows:
        mode=row['mode'];binds=row['bindWall']['count']
        assert row['frames']>=120 and row['scroll']['count']==180 and row['measuredCreates']==0
        assert row['imageCalls']==binds*2
        assert row['imageReplays']==(binds*2 if mode in ['IMAGE','NET_IMAGE'] else 0)
        assert row['textGroups']==(0 if mode=='TEXT' else binds)
        if mode in ['NET','NET_IMAGE']:assert row['networkCalls']==0 and row['networkCacheHits']>0
        else:assert row['networkCalls']>0 and row['networkCacheHits']==0
        if mode=='MEASURE':assert row['measureBypasses']>0
        else:assert row['measureBypasses']==0
    refs=subprocess.check_output(['git','for-each-ref','--format=%(refname) %(objectname)','refs/heads/main','refs/heads/master'],cwd=ROOT,text=True).strip()
    branch=subprocess.check_output(['git','branch','--show-current'],cwd=ROOT,text=True).strip()
    assert refs==frozen['mainRefs'] and branch==frozen['branch']
    for script in DOCS.glob('*.py'):ast.parse(script.read_text(encoding='utf-8'))
    result={'oldFrozenFiles':len(baseline),'oldSnapshotChanged':old_changes,'newFrozenFiles':len(manifest),'newSnapshotChanged':new_changes,
            'branch':branch,'mainRefsUnchanged':refs,'batches':5,'scenarios':len(rows),'frames':summary['totalFrames'],
            'callbackDrops':sum(r['callbackDrops'] for r in rows),'imageRequests':sum(r['measuredImageRequests'] for r in rows),
            'buildExit':build['exit'],'modeCountersValid':True,'sourceAndApkHashesValid':True}
    (RUN/'verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
