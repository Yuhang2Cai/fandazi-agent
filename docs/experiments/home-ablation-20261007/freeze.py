"""冻结消融源码及方案；验证旧快照不变，将新探针/测试一起加入精确测量清单。"""
from pathlib import Path
import json,hashlib,subprocess

ROOT=Path(__file__).resolve().parents[3]
DOCS=Path(__file__).resolve().parent
RUN=ROOT/'.runtime/home-ablation-20261007'
APP=RUN/'android-app'
OLD=ROOT/'.runtime/recyclerview-20261007/android-app'

def digest(path):
    """摘要覆盖实际字节；缺失文件返回空值，由调用方拒绝不完整冻结。"""
    if not path.is_file():return None
    value=hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):value.update(block)
    return value.hexdigest()

def main():
    """仅首次冻结写入，不允许测量后默默更新依据；复核使用verify.py。"""
    target=RUN/'source-manifest.json'
    assert not target.exists(),'已有冻结清单，必须保留旧版本后显式重新冻结'
    baseline=json.loads((ROOT/'docs/experiments/recyclerview-20261007/source-manifest.json').read_text(encoding='utf-8'))
    changes=json.loads((DOCS/'snapshot-changes.json').read_text(encoding='utf-8'))
    expected={r['path']:r['after'] for r in changes}
    for row in baseline:
        assert digest(OLD/row['path'])==row['sha256'],'旧快照变化'
        assert digest(APP/row['path'])==expected.get(row['path'],row['sha256']),'新快照有未申明修改'
    paths={row['path'] for row in baseline}
    paths.add('app/src/main/java/com/fandazi/app/core/perf/HomeAblationProbe.kt')
    paths.update(p.relative_to(APP).as_posix() for p in (APP/'app/src/androidTest').rglob('*.kt'))
    frozen=[{'path':name,'sha256':digest(APP/name)} for name in sorted(paths)]
    assert all(row['sha256'] for row in frozen)
    target.write_text(json.dumps(frozen,ensure_ascii=False,indent=2),encoding='utf-8')
    record={'baseCommit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
            'branch':subprocess.check_output(['git','branch','--show-current'],cwd=ROOT,text=True).strip(),
            'mainRefs':subprocess.check_output(['git','for-each-ref','--format=%(refname) %(objectname)','refs/heads/main','refs/heads/master'],cwd=ROOT,text=True).strip(),
            'frozenFiles':len(frozen),'manifestSha256':digest(target),'planSha256':digest(DOCS/'plan.md'),
            'probeSha256':digest(DOCS/'HomeAblationProbe.kt'),'testSha256':digest(DOCS/'HomeAblationTest.kt')}
    (RUN/'freeze.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(record,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
