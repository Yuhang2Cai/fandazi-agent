"""AG06有界阶段派发：确定失败后停止新调用，已发请求全部收束并保留原始结果。

复用AG05生产后端、单样本计时/评分与原前置协议；只改变已失败阶段的退出方式。
成功阶段仍完整执行冻结样本与原并发，不调整模型/正文/金标/阈值，不重试业务。
"""
from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
from tests.ag05_evaluation import performance as base


def execute_sample(planned,scenarios,environment,config_path):
    """执行一个原计划样本，前置与业务使用原驱动，输出原始评分结构。

    前置失败沿原协议记录失败，正式计时仍由原单样本函数负责；不把expected交给
    服务，不增加网络请求，不取消、补发或转换已发送的写操作。
    """
    from tests.ag05_evaluation.live import project_live_scenario
    from tests.ag05_evaluation.live_backend import ProductionLiveBackend
    source=scenarios[planned.scenario_id]
    backend=ProductionLiveBackend(config_path,'shared-worker',shared_environment=environment)
    try:backend.begin_performance_journey(planned.driver,project_live_scenario(source))
    except Exception as error:
        # 原前置失败保留原样本身份和失败类型，不能再次准备相同业务碰运气。
        return base._failed_preparation_sample(planned,error)
    if planned.driver=='live_scenario':
        return base._execute_prepared_sample(planned,source,backend)
    return base._execute_special_prepared_sample(planned,source,backend)


def run_phase(planned_rows,scenarios,environment,config_path,concurrency):
    """最多保持原C个在途样本；任何样本失败就停止派发，收束后按原顺序返回。

    阶段仅返回实际已启动的连续前缀，缺失部分保持未运行，由原矩阵完整性门控拒绝
    通过。已开始的任务既不取消也不丢弃，尤其不能让未知写入被重放或隐去。
    """
    if type(concurrency) is not int or concurrency<=0:raise ValueError('阶段并发必须为正整数')
    planned=list(planned_rows)
    if not planned:return []
    next_index=0;pending={};results={};stopped=False
    with ThreadPoolExecutor(max_workers=concurrency,thread_name_prefix='ag06-sample') as executor:
        while pending or (not stopped and next_index<len(planned)):
            # 只预约当前并发额度，不能把全部36条提前放入执行器队列；失败才来取消
            # 队列会与工位取下一条竞争，可能留下有洞的样本集合或多发业务请求。
            while not stopped and len(pending)<concurrency and next_index<len(planned):
                index=next_index;next_index+=1
                future=executor.submit(execute_sample,planned[index],scenarios,environment,config_path)
                pending[future]=index
            if not pending:break
            completed,_=wait(pending,return_when=FIRST_COMPLETED)
            # 先检查本批全部完成项，再决定是否填补工位；不能先补发新样本才发现失败。
            for future in sorted(completed,key=pending.__getitem__):
                index=pending.pop(future);result=future.result();results[index]=result
                if base._sample_failed(result):stopped=True
            # stopped时仍等待既有pending逐个返回，结果和副作用核查沿原驱动保留。
    return [results[index] for index in range(next_index)]
