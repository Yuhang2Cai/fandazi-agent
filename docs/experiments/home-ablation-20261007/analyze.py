"""汇总五批单因素与组合消融；保留全部场景、首尾漂移和变差结果，不把百分位混加为因果贡献。"""
from pathlib import Path
import json,math,statistics

ROOT=Path(__file__).resolve().parents[3]
RUN=ROOT/'.runtime/home-ablation-20261007'
MODES=['NET','IMAGE','TEXT','MEASURE','NET_IMAGE']

def pct(values,p=.95):
    """有效样本的最近秩分位数；没有执行的代码使用空值，不伪造0ms调用。"""
    valid=sorted(v for v in values if v>=0)
    return valid[max(0,math.ceil(len(valid)*p)-1)] if valid else None

def timing(values):
    """同一调用总体分别记录次数、总量与分位数，避免少数调用被整帧总体稀释。"""
    ms=[v/1e6 for v in values]
    return {'count':len(ms),'totalMs':sum(ms),'p50Ms':pct(ms,.5),'p95Ms':pct(ms),'p99Ms':pct(ms,.99)}

def summarize(s):
    """提取窗口帧与主线程探针；网络包含在绑定里，绑定/测量又可能包含在scrollBy里，不能重复求和。"""
    result={k:s[k] for k in ['batch','mode','measuredImageRequests','callbackDrops','measuredCreates','totalCreates','attached','elapsedMs','pssBeforeKb','pssAfterKb',
                              'networkCalls','networkCacheHits','imageCalls','imageReplays','textGroups','measureCalls','measureBypasses','art.gc.gc-count','art.gc.bytes-allocated','art.gc.gc-time']}
    frames=s['framesNanos'];names=s['frameMetricNames']
    result['frames']=len(frames)
    result['stages']={name:timing([row[i] for row in frames]) for i,name in enumerate(names)}
    total=names.index('TOTAL');deadline=names.index('DEADLINE')
    valid=[row for row in frames if row[deadline]>0]
    result['deadlineExceededPercent']=100*sum(row[total]>row[deadline] for row in valid)/len(valid)
    result['over16_67Percent']=100*sum(row[total]>16_666_667 for row in frames)/len(frames)
    for key in ['bindWall','bindCpu','network','measure','layout','scroll']:result[key]=timing(s[key+'Nanos'])
    assert s['warmImageVerified'] and s['postImageVerified'] and s['focusBefore']==s['focusAfter']=='com.fandazi.app'
    assert len(frames)>=120 and len(s['scrollNanos'])==180 and s['measuredCreates']==0
    assert s['imageCalls']==2*len(s['bindWallNanos'])
    return result

def main():
    """所有五批完整后才形成正式汇总；同批首尾均值只是描述性参照，不假定消除了宿主非线性漂移。"""
    samples=[]
    for batch in range(1,6):
        raw=json.loads((RUN/f'batch-{batch}.json').read_text(encoding='utf-8'))
        assert raw['completed'] and len(raw['samples'])==7
        samples.extend(summarize(s) for s in raw['samples'])
    comparisons=[]
    for batch in range(1,6):
        group={s['mode']:s for s in samples if s['batch']==batch}
        extract={'frameP95':lambda s:s['stages']['TOTAL']['p95Ms'],'bindP95':lambda s:s['bindWall']['p95Ms'],'scrollP95':lambda s:s['scroll']['p95Ms'],'bindCpuP95':lambda s:s['bindCpu']['p95Ms']}
        row={'batch':batch,'metrics':{}}
        for name,read in extract.items():
            start=read(group['BASE_START']);end=read(group['BASE_END']);ref=(start+end)/2
            row['metrics'][name]={'baseStart':start,'baseEnd':end,'reference':ref,'driftPercent':100*(end-start)/ref,
                                   'deltasPercent':{mode:100*(read(group[mode])/ref-1) for mode in MODES}}
        comparisons.append(row)
    aggregate={}
    for mode in MODES:
        aggregate[mode]={name:{'medianDeltaPercent':statistics.median(r['metrics'][name]['deltasPercent'][mode] for r in comparisons),
                              'improvedBatches':sum(r['metrics'][name]['deltasPercent'][mode]<0 for r in comparisons),
                              'allDeltasPercent':[r['metrics'][name]['deltasPercent'][mode] for r in comparisons]} for name in comparisons[0]['metrics']}
    # 组合相对NET的比较观察条件性附加收益，不能与独立IMAGE效果混为一谈。
    conditional=[]
    for batch in range(1,6):
        group={s['mode']:s for s in samples if s['batch']==batch}
        conditional.append({'batch':batch,'bindP95DeltaPercent':100*(group['NET_IMAGE']['bindWall']['p95Ms']/group['NET']['bindWall']['p95Ms']-1),
                            'frameP95DeltaPercent':100*(group['NET_IMAGE']['stages']['TOTAL']['p95Ms']/group['NET']['stages']['TOTAL']['p95Ms']-1)})
    result={'samples':samples,'comparisons':comparisons,'aggregate':aggregate,'netImageVersusNet':conditional,'totalFrames':sum(s['frames'] for s in samples)}
    (RUN/'summary.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    for row in samples:print(row['batch'],row['mode'],'frame95',round(row['stages']['TOTAL']['p95Ms'],2),'bind95',round(row['bindWall']['p95Ms'],2),'scroll95',round(row['scroll']['p95Ms'],2),'netCalls',row['networkCalls'],'imageReplays',row['imageReplays'],'measureSkips',row['measureBypasses'])
    print(json.dumps(aggregate,indent=2))

if __name__=='__main__':main()
