"""按步骤验收：首页原因诊断只归档测试和文档，核对产品冻结清单、测试来源和实测完整性。"""
from pathlib import Path
import hashlib,json

ROOT=Path(__file__).resolve().parents[3]
DOCS=Path(__file__).resolve().parent
RUN=ROOT/'.runtime/home-scroll-diagnosis-20261007'
SNAPSHOT=ROOT/'.runtime/recyclerview-20261007/android-app'

def digest(path):
    """流式核验大APK和源码摘要，缺失文件返回空值并由调用方断言失败。"""
    if not path.is_file():return None
    result=hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):result.update(block)
    return result.hexdigest()

def main():
    """实测证据核验不修改判定标准；缺失或失败直接退出，不能勾选未完成步骤。"""
    manifest=json.loads((ROOT/'docs/experiments/recyclerview-20261007/source-manifest.json').read_text(encoding='utf-8'))
    changed=[r['path'] for r in manifest if digest(SNAPSHOT/r['path'])!=r['sha256']]
    run=json.loads((RUN/'run-summary.json').read_text(encoding='utf-8'))
    summary=json.loads((RUN/'summary.json').read_text(encoding='utf-8'))
    build=json.loads((RUN/'build-result.json').read_text(encoding='utf-8-sig'))
    test=DOCS/'HomeScrollDiagnosisTest.kt'
    test_snapshot=SNAPSHOT/'app/src/androidTest/java/com/fandazi/app/experiment/HomeScrollDiagnosisTest.kt'
    result={'productFrozenFiles':len(manifest),'productSnapshotChanged':changed,'testSha256':digest(test),'builtTestSourceSha256':digest(test_snapshot),
            'planSha256':digest(DOCS/'plan.md'),'buildExit':build['exit'],'batches':len(run['batches']),'scenarios':len(summary['samples']),
            'frames':summary['totalFrames'],'callbackDrops':sum(s['callbackDrops'] for s in summary['samples']),
            'artifactApkUnchangedSinceMeasurement':all(digest(ROOT/p['path'])==p['sha256'] for p in run['apks'])}
    assert not changed
    assert result['testSha256']==result['builtTestSourceSha256']==run['testSha256']
    assert build['exit']==0 and result['artifactApkUnchangedSinceMeasurement']
    assert len(run['batches'])==3 and all(b['passed'] for b in run['batches'])
    assert result['scenarios']==15 and all(s['frames']>=120 for s in summary['samples'])
    assert all(s['bindCount']==0 for s in summary['samples'] if s['mode']=='CACHE_PATH')
    (RUN/'verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
