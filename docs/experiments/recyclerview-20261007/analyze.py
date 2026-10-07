"""复核三批设备原始结果并生成可读统计；逐批分位数取中位数，禁止把分位数直接求平均或冒充合并样本。"""
from pathlib import Path
import json,statistics,shutil,hashlib,math

ROOT=Path(__file__).resolve().parents[3]
RUN=ROOT/'.runtime/recyclerview-20261007'
DOC=ROOT/'docs/experiments/recyclerview-20261007'

def main():
    """严格核对18个场景、样本数及原始纳秒数组，再导出安全指标和表格。"""
    samples=[]
    for batch in range(1,4):
        path=RUN/f'batch-{batch}.json'
        data=json.loads(path.read_text(encoding='utf-8'))
        assert data['completed'] and len(data['samples'])==6
        for sample in data['samples']:
            assert sample['batch']==str(batch)
            assert sample['frames']==len(sample['frameDurationsNanos'])==len(sample['frameDeadlinesNanos'])
            assert sample['frames']>=120 and sample['validDeadlines']==sample['frames']
            assert sample['initialCreates']<40 and sample['createsAfterScroll']<60
            if sample['kind']=='home':assert sample['warmImageVerified'] is True
            # 使用原始纳秒数组独立重算最近秩分位数及期限比例，防止导出摘要与原始帧不一致。
            frames=sorted(sample['frameDurationsNanos'])
            for label,fraction in [('frameP50Ms',.5),('frameP95Ms',.95),('frameP99Ms',.99)]:
                assert abs(sample[label]-frames[math.ceil(len(frames)*fraction)-1]/1e6)<1e-8
            missed=sum(duration>deadline for duration,deadline in zip(sample['frameDurationsNanos'],sample['frameDeadlinesNanos']))
            assert abs(sample['deadlineExceededRatio']-missed/len(frames))<1e-8
        samples.extend(data['samples'])
        shutil.copy2(path,DOC/path.name)
    summary=[]
    for kind,sizes in [('chat',[50,200,1000]),('home',[30,100,500])]:
        for size in sizes:
            group=[s for s in samples if s['kind']==kind and s['size']==size]
            assert len(group)==3
            row={'kind':kind,'size':size}
            for key in ['frames','frameP50Ms','frameP95Ms','frameP99Ms','deadlineExceededRatio','over16_67Ratio','callbackDrops','initialCreates','createsAfterScroll','bindsAfterScroll','attachedAfterScroll','pssBeforeKb','pssAfterKb','art.gc.gc-count','art.gc.bytes-allocated','art.gc.gc-time','measuredImageRequests']:
                values=[s[key] for s in group]
                row[key]={'median':statistics.median(values),'min':min(values),'max':max(values),'values':values}
            if kind=='chat':
                for shape in ['plainProjection','mixedProjection']:
                    row[shape]={key:[s[shape][key] for s in group] for key in ['samples','rows','p50Ms','p95Ms','p99Ms','draftReusedRows']}
            else:
                for key in ['sourceOnlyChangedRows','sourceOnlyFullNotifications','sourceOnlyExtraBinds']:row[key]=[s[key] for s in group]
            summary.append(row)
    (DOC/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    # 清单仅含相对路径和摘要；不公开原始环境配置、凭证或真实用户数据。
    shutil.copy2(RUN/'source-manifest.json',DOC/'source-manifest.json')
    run=json.loads((RUN/'run-summary.json').read_text(encoding='utf-8'))
    assert len(run['batches'])==3 and all(b['passed'] and b['exit']==0 for b in run['batches'])
    safe={key:value for key,value in run.items() if key!='display'}
    safe['testSha256']=hashlib.sha256((DOC/'RecyclerPerformanceExperiment.kt').read_bytes()).hexdigest()
    (DOC/'run-summary.json').write_text(json.dumps(safe,ensure_ascii=False,indent=2),encoding='utf-8')
    for row in summary:
        print(json.dumps(row,ensure_ascii=False))

if __name__=='__main__':main()
