"""CC10取消性能归因：串行真实20轮，分开统计Agent SQL/提交及双服务总提交次数。"""
import argparse,json,os,subprocess,sys,time,uuid
from pathlib import Path
import httpx
from sqlalchemy import text
from tests.run_context_control_performance import databases,prepare,VARIANTS,counts


ROOT=Path(__file__).resolve().parents[1]
RUNTIME=ROOT/'.runtime/context-coreference'


def commit_count(engine):
    """原生实例只供本任务使用；全局提交计数不读取SQL参数或真实用户记录。"""
    with engine.connect() as connection:return int(connection.execute(text("SHOW GLOBAL STATUS LIKE 'Com_commit'")).one()[1])


def run(version='r1',lifecycle_script=None):
    """原对照服务已停止后逐组运行；诊断本身不替代2700样本固定性能验收。"""
    assert version.startswith('r') and version[1:].isdigit(),'诊断版本必须为r加整数'
    agent,business=databases();report={}
    for name in ('b2','full'):
        path=RUNTIME/('cc10-control-profile-'+name+'-'+version+'.jsonl');assert not path.exists()
        env={**os.environ,'CC10_PROFILE':'1','CC10_PROFILE_OUTPUT':str(path)}
        script=Path(lifecycle_script).resolve() if lifecycle_script else RUNTIME/'cc10_profile_lifecycle.py'
        subprocess.run([sys.executable,str(script),'start',name],env=env,check=True)
        try:
            data=prepare(name,20,agent,business);before=counts(business,data['owner']);commits=commit_count(agent);elapsed=[]
            with httpx.Client(trust_env=False,timeout=60) as client:
                for fixture in data['fixtures']:
                    started=time.perf_counter()
                    response=client.post('http://127.0.0.1:'+str(VARIANTS[name][0])+'/api/agent/sessions/'+fixture['session']+'/messages',
                        headers={'Authorization':'Bearer '+data['token']},json=dict(text='取消',mode='CONFIRM',clientMessageKey=uuid.uuid4().hex))
                    elapsed.append((time.perf_counter()-started)*1000)
                    assert response.status_code==200 and response.json().get('nextAction')=='cancelled'
            records=[json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
            report[name]=dict(samples=len(records),http_mean_ms=sum(elapsed)/len(elapsed),
                engine_mean_ms=sum(row['engine_ms'] for row in records)/len(records),
                total_commits=commit_count(agent)-commits,
                agent_commits=sum(op['kind']=='COMMIT' for row in records for op in row['operations']),
                agent_commit_ms=sum(op['elapsed_ms'] for row in records for op in row['operations'] if op['kind']=='COMMIT'),
                # 新诊断单列CONNECT，不能把连接获取等待混入真实游标SQL执行耗时。
                agent_sql_ms=sum(op['elapsed_ms'] for row in records for op in row['operations'] if op['kind'] in {'SELECT','INSERT','UPDATE','DELETE'}),
                sql_operations={kind:sum(op['kind']==kind for row in records for op in row['operations']) for kind in ('SELECT','INSERT','UPDATE','DELETE')},
                business_unchanged=before==counts(business,data['owner']))
            (RUNTIME/('cc10-control-profile-'+version+'.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            print(json.dumps({name:report[name]},ensure_ascii=False),flush=True)
        finally:subprocess.run([sys.executable,str(script),'stop',name],check=True)
    agent.dispose();business.dispose()


if __name__=='__main__':
    # 每次修复使用新结果文件及冻结生命周期脚本，不覆盖首次诊断。
    parser=argparse.ArgumentParser();parser.add_argument('--version',default='r1');parser.add_argument('--lifecycle-script')
    args=parser.parse_args();run(args.version,args.lifecycle_script)
