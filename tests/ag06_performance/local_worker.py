"""局部基准子进程：从指定隔离源码导入真实快照/投影，测量本机MySQL而非模拟延迟。"""
from pathlib import Path
import argparse
import asyncio
import importlib.util
import itertools
import json
import sys
import time
import uuid

def main():
    """运行显式r1/r2的真实局部负载；快照仍10/100，投影r2固定1000次/批。"""
    parser=argparse.ArgumentParser()
    parser.add_argument("--root",type=Path,required=True);parser.add_argument("--config",type=Path,required=True)
    parser.add_argument("--concurrency",type=int,required=True);parser.add_argument("--output",type=Path,required=True)
    # 策略由已校验清单传入；只允许两个版本名，不提供缩小正式样本的自由参数。
    parser.add_argument('--measurement-kind',choices=('single-call-r1','projection-microbatch-r2'),default='single-call-r1')
    args=parser.parse_args()
    source=args.root.resolve();sys.path.insert(0,str(source))
    config=json.loads(args.config.read_text(encoding="utf-8"))
    from sqlalchemy import create_engine,delete
    from sqlalchemy.engine import URL
    from service.engine import RunEngine
    from service.state import MySqlRunStore
    from conversation.models import ConversationScope,ConversationEvent
    from conversation.store import ConversationStore
    import service.engine
    import psutil
    assert Path(service.engine.__file__).resolve().is_relative_to(source)
    # 驱动代码从当前文件加载，业务模块严格来自目标版本；控制版不需要新增AG06包。
    spec=importlib.util.spec_from_file_location("ag06_local_measurement",Path(__file__).with_name("local.py"))
    driver=importlib.util.module_from_spec(spec);spec.loader.exec_module(driver)
    db=config["database"]
    engine=create_engine(URL.create("mysql+pymysql",username=db["user"],password=db["password"],
        host="127.0.0.1",port=db["port"],database="dianping_intent"),pool_pre_ping=True)
    store=MySqlRunStore(engine);runtime=RunEngine(None,None,None,store)
    prefix="ag06-local-"+uuid.uuid4().hex[:20]
    counter=itertools.count();workloads=[]
    try:
        for nodes in (1,4,8):
            prototype={"userId":prefix,"sessionId":prefix,"phase":"running",
                "slots":{"quantity":2},"tasks":{f"n{i}":{"status":"completed","output":{"items":list(range(40))}} for i in range(nodes)}}
            def save():
                """每个工位写独立合成检查点，提交后立即回读验证，失败不能算耗时通过。"""
                state={**prototype,"runId":prefix+":"+str(next(counter))}
                asyncio.run(runtime.save(state,record_pending=False))
                result=store.load(state["runId"])
                if result["slots"]["quantity"]!=2 or len(result["tasks"])!=nodes:
                    raise AssertionError("真实检查点回读不符")
                return True
            result=driver.measure_operation(save,warmup=10,samples=100,concurrency=args.concurrency)
            workloads.append({"name":f"snapshot:{nodes}",**result})
        scope=ConversationScope(user_id=prefix,session_id=prefix,epoch="local")
        for count in (20,100,500):
            events=tuple(ConversationEvent(source_id=f"s{i}",turn_seq=i,event_seq=0,run_id=prefix,
                trace_id="local",kind="user",body={"text":"合成历史记录"}) for i in range(1,count+1))
            def project():
                """投影完整固定事件集，不添加模型、睡眠或业务答案替身。"""
                snapshot=ConversationStore._project(scope,1,events)
                if len(snapshot.events)!=count or snapshot.source_gap:
                    raise AssertionError("投影丢失历史或产生缺口")
                return True
            workloads.append({"name":f"projection:{count}",**driver.measure_projection(project,
                concurrency=args.concurrency,measurement_kind=args.measurement_kind)})
        failed=any(row["errors"] or len(row["samples_ms"])!=100 for row in workloads)
        result={"status":"failed" if failed else "passed","source_root":str(source),
                "workloads":workloads,"model_calls":0,"process_rss_bytes":psutil.Process().memory_info().rss,
                "measurement_kind":args.measurement_kind}
    finally:
        # 只清理本进程专用前缀的局部检查点；不删除业务、任务和历史验收记录。
        with engine.begin() as connection:
            connection.execute(delete(store.runs).where(store.runs.c.run_id.like(prefix+":%")))
        engine.dispose()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open("x",encoding="utf-8") as target:json.dump(result,target,ensure_ascii=False)
    return 0 if result["status"]=="passed" else 4

if __name__=="__main__":
    raise SystemExit(main())
