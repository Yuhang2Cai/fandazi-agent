"""AG08正式小矩阵：固定20题、独立账号、C1/C2/C4真实请求与资源证据。

本驱动只在F3冻结后连接本任务19380/19336；不自动重试，不更改服务配置，
也不把事后数据库回读计入用户响应延迟。完整响应和账号只写忽略的私有证据目录。
"""
from concurrent.futures import ThreadPoolExecutor
import json
import threading
import time
import uuid
from pathlib import Path

import httpx
import psutil

from tests.knowledge.formal_runner import load_freeze,prepare_accounts,save
from tests.knowledge.formal_attempts import require_formal_folder
from tests.knowledge.formal_scoring import assess,declared_cases,percentile,validate_ids
from tests.knowledge.live_knowledge_recovery import Environment
from tests.knowledge.private_mysql import ROOT


CONCURRENCY=(1,2,4)


def batches(cases,concurrency):
    """将同一20题按固定并发完整分批；不允许截尾、补齐或运行计划外并发。"""
    if concurrency not in CONCURRENCY or len(cases)!=20 or len(cases)%concurrency:
        raise ValueError('正式性能题数或并发无效')
    return [cases[index:index+concurrency] for index in range(0,len(cases),concurrency)]


def summarize(concurrency,rows,wall_ms=None,resource_errors=None):
    """保留全部已观测耗时并按事前nearest-rank汇总；缺样本本身就是失败。"""
    elapsed=[float(row['elapsed_ms']) for row in rows if 'elapsed_ms' in row]
    value=dict(concurrency=concurrency,requests=len(rows),planned=20,
        machine_pass_count=sum(bool(row.get('score',{}).get('machine_pass')) for row in rows),
        p50_ms=percentile(elapsed,.50) if elapsed else None,
        p95_ms=percentile(elapsed,.95) if elapsed else None,
        p99_ms=percentile(elapsed,.99) if elapsed else None,max_ms=max(elapsed) if elapsed else None,
        wall_ms=wall_ms,throughput_rps=(len(rows)/(wall_ms/1000) if wall_ms else None),
        resource_errors=list(resource_errors or []))
    # p95门槛30秒；单请求35秒预算外只给1秒传输收尾，不能把超时响应计作业务成功。
    value['passed']=(len(rows)==20 and value['machine_pass_count']==20 and not value['resource_errors']
        and value['p95_ms']<=30000 and value['max_ms']<=36000)
    return value


def performance_jobs(freeze,declaration):
    """从F3登记ID选择20道质量题，并为三档建立互不复用的账号与会话身份。"""
    quality={row['id']:row for row in declared_cases(declaration) if row.get('group') in {'core','multi'}}
    ids=freeze.get('performance_case_ids',[])
    if len(ids)!=20 or len(ids)!=len(set(ids)) or any(value not in quality for value in ids):
        raise ValueError('F3性能题身份不完整或不属于质量集')
    return [dict(id=f'C{level}-{case_id}',concurrency=level,case=quality[case_id])
        for level in CONCURRENCY for case_id in ids]


def process_sample(roots):
    """核对固定根进程创建时间并汇总其当前子树；PID复用或进程退出立即作为证据失败。"""
    row=dict(timestamp=time.time(),system_cpu_percent=psutil.cpu_percent(interval=None),
        system_available_bytes=psutil.virtual_memory().available,processes={})
    for name,identity in roots.items():
        root=psutil.Process(int(identity['pid']))
        if abs(root.create_time()-float(identity['create_time']))>.05:raise RuntimeError(name+'进程身份已变化')
        members=[root,*root.children(recursive=True)];rss=0;cpu=0.0;pids=[]
        for process in members:
            try:
                rss+=process.memory_info().rss;times=process.cpu_times();cpu+=times.user+times.system;pids.append(process.pid)
            except psutil.NoSuchProcess:
                # 子进程在采样点退出可忽略；固定根进程在下一次采样仍会再次严格核验。
                continue
        row['processes'][name]=dict(rss_bytes=rss,cpu_seconds=cpu,pids=pids)
    return row


def observe_resources(roots,stop,samples,errors):
    """每200毫秒采集一次只读资源快照；采样异常保留并使该并发档失败。"""
    while not stop.is_set():
        try:samples.append(process_sample(roots))
        except Exception as error:errors.append(type(error).__name__+':'+str(error)[:160]);return
        stop.wait(.2)
    try:samples.append(process_sample(roots))
    except Exception as error:errors.append(type(error).__name__+':'+str(error)[:160])


def resource_summary(samples):
    """从原始采样给出每个固定进程树峰值RSS和CPU秒增量，不反推未采样的瞬时峰值。"""
    names=sorted({name for row in samples for name in row.get('processes',{})})
    return dict(sample_count=len(samples),minimum_system_available_bytes=min(
        (row['system_available_bytes'] for row in samples),default=None),processes={name:dict(
            peak_rss_bytes=max(row['processes'][name]['rss_bytes'] for row in samples if name in row['processes']),
            cpu_seconds_delta=max(row['processes'][name]['cpu_seconds'] for row in samples if name in row['processes'])-
                min(row['processes'][name]['cpu_seconds'] for row in samples if name in row['processes'])) for name in names})


def send_one(folder,job,account,barrier):
    """在屏障后只发送一次公开请求；网络错误也保存原请求身份，不在工作线程做数据库回读。"""
    target=folder/job['id'];target.mkdir(exist_ok=False)
    request=dict(schemaVersion='2.2',requestId=str(uuid.uuid4()),text=job['case']['question'],clientCapabilities=[])
    save(target/'request-private.json',request)
    observation=dict(id=job['id'],case_id=job['case']['id'],question=job['case']['question'],
        user_id=account['userId'],session_id=account['sessionId'])
    with httpx.Client(trust_env=False,timeout=40) as client:
        barrier.wait(timeout=10);started=time.perf_counter()
        try:
            response=client.post('http://127.0.0.1:19380/api/agent/sessions/'+account['sessionId']+'/task-inputs',
                headers={'Authorization':'Bearer '+account['auth']['token']},json=request)
            observation['elapsed_ms']=(time.perf_counter()-started)*1000;observation['http']=response.status_code
            try:result=response.json()
            except ValueError:result={}
            save(target/'response-private.json',dict(http=response.status_code,response=result))
            observation.update(status=result.get('status'),message=result.get('message'))
        except Exception as error:
            observation.update(elapsed_ms=(time.perf_counter()-started)*1000,error_type=type(error).__name__)
    return observation


def score_observation(job, observation, sources):
    """用冻结用例身份评分，同时保留带并发前缀的原始证据身份。

    ``observation.id`` 是 C1/C2/C4 间防覆盖的证据主键，并不是质量题本身的
    身份。评分器的 identity 断言必须比较 ``job.case.id``，因此这里只构造临时
    评分视图；原始观察对象不改写，便于事后同时核对证据目录和冻结分母。
    """

    scoring_observation = dict(observation)
    scoring_observation['id'] = job['case']['id']
    return assess(job['case'], scoring_observation, sources)


def readback(folder,job,account,observation,sources):
    """整档网络计时结束后逐对象读取工具、许可和业务表；失败不重发原请求。"""
    target=folder/job['id'];env=Environment(target);env.auth=account['auth'];env.user=account['userId']
    try:
        started=time.perf_counter();facts=env.facts(account)
        rows=env.sql("SELECT result_json FROM agent_tool_executions WHERE session_id=%s AND tool_name='query_faq'",(account['sessionId'],))
        observation.update(**facts,faqs=[item for row in rows for item in json.loads(row['result_json']).get('faqs',[])],
            database_check_ms=(time.perf_counter()-started)*1000)
    except Exception as error:observation['readback_error_type']=type(error).__name__
    finally:env.db.close();env.client.close()
    observation['score']=score_observation(job,observation,sources)
    save(target/'observation.json',observation)
    return observation


def run_level(folder,level,jobs,accounts,sources,roots):
    """一档内按固定批次发送20题；HTTP/终态失败只停止后续批次，不删除已运行样本。"""
    rows=[];samples=[];errors=[];stop=threading.Event()
    watcher=threading.Thread(target=observe_resources,args=(roots,stop,samples,errors),daemon=True)
    started=time.perf_counter();watcher.start()
    try:
        with ThreadPoolExecutor(max_workers=level) as workers:
            for group in batches(jobs,level):
                barrier=threading.Barrier(len(group))
                futures=[workers.submit(send_one,folder,job,accounts[job['id']],barrier) for job in group]
                observed=[future.result() for future in futures];rows.extend(zip(group,observed))
                # 明确网络或终态失败后不继续制造模型请求；该档分母仍保持20并记录未运行。
                if any(row.get('http')!=200 or row.get('status')!='COMPLETED' for row in observed):break
    finally:
        stop.set();watcher.join(timeout=5)
        if watcher.is_alive():errors.append('ResourceObserverTimeout:资源采样线程未结束')
    wall_ms=(time.perf_counter()-started)*1000
    final=[readback(folder,job,accounts[job['id']],row,sources) for job,row in rows]
    save(folder/f'C{level}-resources.json',dict(raw=samples,summary=resource_summary(samples),errors=errors))
    summary=summarize(level,final,wall_ms,errors);summary['unrun']=[job['id'] for job in jobs[len(final):]]
    save(folder/f'C{level}-summary.json',summary);return summary


def main(folder_name,action):
    """F3后先准备60个独立账号，再顺序执行C1/C2/C4；前档失败则后档明确未运行。"""
    folder=ROOT/require_formal_folder(folder_name);freeze=load_freeze(folder)
    declaration=json.loads(Path(freeze['cases']).read_text('utf-8'));jobs=performance_jobs(freeze,declaration)
    performance=folder/'performance'
    if action=='prepare':
        performance.mkdir(exist_ok=False);prepare_accounts(performance,jobs);return 0
    accounts={row['id']:row for row in json.loads((performance/'accounts-private.json').read_text('utf-8'))}
    validate_ids([row['id'] for row in jobs],list(accounts.values()))
    publication=json.loads(Path(freeze['publication']).read_text('utf-8'))
    sources={row['id']:row for row in publication['entries']};roots=freeze.get('process_roots',{})
    if set(roots)!={'spring','agent','mysql'}:raise ValueError('F3未登记三项固定进程身份')
    summaries=[];failure=None
    for level in CONCURRENCY:
        selected=[row for row in jobs if row['concurrency']==level]
        summary=run_level(performance,level,selected,accounts,sources,roots);summaries.append(summary)
        print(json.dumps(summary,ensure_ascii=False),flush=True)
        if not summary['passed']:failure='C'+str(level);break
    save(performance/'matrix-summary.json',dict(expected=list(CONCURRENCY),observed=[row['concurrency'] for row in summaries],
        first_failure=failure,unrun=['C'+str(level) for level in CONCURRENCY[len(summaries):]],levels=summaries))
    return 2 if failure else 0


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='F3正式知识小矩阵，独立准备账号或运行固定并发')
    parser.add_argument('--folder',default='formal-r1');parser.add_argument('action',choices=['prepare','run'])
    args=parser.parse_args();raise SystemExit(main(args.folder,args.action))
