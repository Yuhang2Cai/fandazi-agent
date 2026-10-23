"""AG06纯CPU批次测量与证据校验；由受信验收驱动调用，不修改任何生产实现。

批次总墙钟包含循环和逐次计时开销，工位等待不进入；全部单次耗时保留。
相对指标只描述均摊成本，绝对尾延迟始终从独立的单次原始记录重算。
"""
from concurrent.futures import ThreadPoolExecutor
import math
import time


def _parameters(*,warmup,samples,iterations,concurrency=1):
    """在目标执行前拒绝布尔值、非整数及空正式分母；单元测试可使用小批量。"""
    if (any(type(value) is not int or value<=0 for value in (samples,iterations,concurrency))
            or type(warmup) is not int or warmup<0):
        raise ValueError('微基准参数必须为正整数，预热只能为非负整数')


def measure_micro_operation(operation,*,warmup:int,samples:int,concurrency:int,iterations:int)->dict:
    """真实执行批次并返回所有原始值；错误仅记录类型/位置，不泄露载荷或重试。

    输入为无参目标及预热/正式批数、工位数、批内调用数；返回两组原始批次和错误。
    目标异常中断当前批，已派发其他批仍完整收束；所有异常使后续正式评分失败。
    """
    _parameters(warmup=warmup,samples=samples,concurrency=concurrency,iterations=iterations)
    if not callable(operation):raise ValueError('微基准目标必须可调用')

    def one(index):
        """每个工位逐次调用目标；批内串行以保持原事件集和完整性断言的实际开销。"""
        raw=[];error=None;start=time.perf_counter_ns()
        for iteration in range(iterations):
            begin=time.perf_counter_ns()
            try:
                operation()
            except Exception as caught:
                # 失败调用的耗时单列，不能加入成功分母，也不能丢失失败发生的位置。
                error={'type':type(caught).__name__,'iteration':iteration,
                       'failed_call_ms':(time.perf_counter_ns()-begin)/1_000_000}
                break
            raw.append((time.perf_counter_ns()-begin)/1_000_000)
        row={'batch_index':index,'wall_ms':(time.perf_counter_ns()-start)/1_000_000,
             'operation_ms':raw,'completed_iterations':len(raw)}
        if error is not None:row['error']=error
        return row

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        # 预热与正式各自等待完整结束；预热失败时正式组为空，不能写成零耗时通过。
        pre=list(pool.map(one,range(warmup)))
        rows=[] if any('error' in row for row in pre) else list(pool.map(one,range(samples)))
    errors=[{'phase':phase,'batch_index':row['batch_index'],**row['error']}
            for phase,group in (('warmup',pre),('sample',rows)) for row in group if 'error' in row]
    return {'measurement_kind':'projection-microbatch-r2','inner_iterations':iterations,
            'warmup_batches':pre,'sample_batches':rows,'errors':errors}


def _duration(value)->bool:
    """只接受有限非负数值，避免布尔值、NaN或负值绕过性能门槛。"""
    return type(value) in (int,float) and math.isfinite(value) and value>=0


def _quantile(values,fraction):
    """沿既有最近秩定义计算，保留全部慢值，不做裁剪或插值。"""
    ordered=sorted(values)
    return ordered[max(0,math.ceil(len(ordered)*fraction)-1)]


def validate_micro_result(result:dict,*,warmup:int,samples:int,iterations:int)->dict:
    """严格核对原始分母并重算双指标；证据不完整或已有汇总不符时抛ValueError。

    单次P95由全部正式目标调用产生，批次均摊P95由全部批总墙钟/次数产生。
    返回独立汇总，不修改传入原始记录；异常不能通过已有status或摘要覆盖。
    """
    _parameters(warmup=warmup,samples=samples,iterations=iterations)
    if (not isinstance(result,dict) or result.get('measurement_kind')!='projection-microbatch-r2'
            or result.get('inner_iterations')!=iterations or result.get('errors')!=[]):
        raise ValueError('微基准身份、批量或错误记录无效')
    amortized=[];individual=[]
    for key,count in (('warmup_batches',warmup),('sample_batches',samples)):
        group=result.get(key)
        if not isinstance(group,list) or len(group)!=count:raise ValueError('微基准缺批次')
        for index,row in enumerate(group):
            # 每组序号必须完整有序；重复ID不能充当更多正式样本。
            if (not isinstance(row,dict) or type(row.get('batch_index')) is not int
                    or row['batch_index']!=index or 'error' in row
                    or type(row.get('completed_iterations')) is not int
                    or row['completed_iterations']!=iterations):
                raise ValueError('微基准批次序号、错误或完成调用数无效')
            raw=row.get('operation_ms');wall=row.get('wall_ms')
            if (not isinstance(raw,list) or len(raw)!=iterations or not all(map(_duration,raw))
                    or not _duration(wall)):
                raise ValueError('微基准缺单次值或存在非法耗时')
            # 总计时应包含全部单次计时；只容忍浮点求和舍入，不容忍删除耗时。
            total=math.fsum(raw)
            if wall<total and not math.isclose(wall,total,rel_tol=1e-12,abs_tol=1e-12):
                raise ValueError('微基准批总墙钟小于单次耗时之和')
            if key=='sample_batches':
                amortized.append(wall/iterations);individual.extend(raw)
    summary={'batch_amortized_p95_ms':_quantile(amortized,0.95),
             'batch_amortized_p50_ms':_quantile(amortized,0.5),
             'individual_p95_ms':_quantile(individual,0.95),
             'individual_maximum_ms':max(individual),'individual_count':len(individual),
             'samples_ms':amortized,'warmup':warmup}
    for key,value in summary.items():
        if key in result and result[key]!=value:raise ValueError('微基准汇总与原始记录不符：'+key)
    return summary
