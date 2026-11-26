"""首页诊断离线统计：逐场景计算最近秩分位数，再逐批比较首尾基线，保留所有原始场景。"""
from pathlib import Path
import json,math,statistics

ROOT=Path(__file__).resolve().parents[3]
RUN=ROOT/'.runtime/home-scroll-diagnosis-20261007'

def percentile(values,p):
    """缺失指标返回空值，绝不将API未提供的-1当作快速帧；有效指标使用最近秩。"""
    values=sorted(v for v in values if v>=0)
    return values[max(0,math.ceil(len(values)*p)-1)] if values else None

def summarize(sample):
    """帧阶段与完整绑定分开统计，不把两个不同总体的分位数相减或相加。"""
    names=sample['frameMetricNames']
    frames=sample['framesNanos']
    metrics={name:{'p50':percentile([r[i]/1e6 for r in frames],.5),'p95':percentile([r[i]/1e6 for r in frames],.95),'p99':percentile([r[i]/1e6 for r in frames],.99)} for i,name in enumerate(names)}
    total=names.index('TOTAL');deadline=names.index('DEADLINE')
    valid=[r for r in frames if r[deadline]>0]
    result={k:sample[k] for k in ['batch','mode','measuredImageRequests','callbackDrops','measuredCreates','totalCreates','attached','pssBeforeKb','pssAfterKb','elapsedMs','art.gc.gc-count','art.gc.bytes-allocated','art.gc.gc-time']}
    result.update({'frames':len(frames),'metricsMs':metrics,'deadlineExceededPercent':100*sum(r[total]>r[deadline] for r in valid)/len(valid),
                   'over16_67Percent':100*sum(r[total]>16_666_667 for r in frames)/len(frames),'bindCount':len(sample['bindWallNanos']),
                   'bindWallP95Ms':percentile([v/1e6 for v in sample['bindWallNanos']],.95),'bindCpuP95Ms':percentile([v/1e6 for v in sample['bindCpuNanos']],.95),
                   'bindWallTotalMs':sum(sample['bindWallNanos'])/1e6})
    return result

def main():
    """先校验每批完整性再汇总，不删除慢样本；变体相对该批首尾P95平均值仅为描述性比较。"""
    samples=[]
    for batch in range(1,4):
        raw=json.loads((RUN/f'batch-{batch}.json').read_text(encoding='utf-8'))
        assert raw['completed'] and len(raw['samples'])==5
        for sample in raw['samples']:
            assert sample['warmImageVerified'] and sample['focusBefore']==sample['focusAfter']=='com.fandazi.app'
            assert len(sample['framesNanos'])>=120
            samples.append(summarize(sample))
    comparisons=[]
    for batch in range(1,4):
        group={s['mode']:s for s in samples if s['batch']==batch}
        start=group['BASE_START']['metricsMs']['TOTAL']['p95'];end=group['BASE_END']['metricsMs']['TOTAL']['p95']
        reference=(start+end)/2
        comparisons.append({'batch':batch,'baseStartP95Ms':start,'baseEndP95Ms':end,'referenceP95Ms':reference,
                            'relativeP95Percent':{name:100*(group[name]['metricsMs']['TOTAL']['p95']/reference-1) for name in ['CACHE_PATH','NO_ELEVATION','NO_IMAGE_DRAW']}})
    output={'samples':samples,'comparisons':comparisons,'totalFrames':sum(s['frames'] for s in samples)}
    (RUN/'summary.json').write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf-8')
    for s in samples:
        print(s['batch'],s['mode'],'frames',s['frames'],'P95',round(s['metricsMs']['TOTAL']['p95'],2),'deadline%',round(s['deadlineExceededPercent'],2),'binds',s['bindCount'], 'bindP95',s['bindWallP95Ms'],'GPU95',s['metricsMs']['GPU']['p95'],'layout95',s['metricsMs']['LAYOUT_MEASURE']['p95'])
    print(json.dumps(comparisons,indent=2))

if __name__=='__main__':main()
