"""CC10 Spring真实数据库诊断：沿原20次串行负载，读取Hibernate实际会话统计。

只装饰实验驱动的prepare以记录采样前日志游标，不修改业务输出或SQL；与Agent连接/
SQL计量同时运行。两方案启用相同统计开关，结果仅用于归因，不能替代正式三档性能。
"""
from pathlib import Path
from datetime import datetime,timezone
import argparse,hashlib,json,re
from tests import run_context_control_profile as original


def parse_statistics(content):
    """提取实际会话的JDBC条数/耗时及连接获取时间，不输出任何原始日志、SQL或参数。"""
    rows=[]
    for match in re.finditer(r'Session Metrics \{(.*?)\}',content,re.S):
        # 没有执行语句统计的段不伪造零；原日志和观测游标仍保留，便于定位版本格式差异。
        statement=re.search(r'(\d+) nanoseconds spent executing (\d+) JDBC statements',match[1])
        connection=re.search(r'(\d+) nanoseconds spent acquiring (\d+) JDBC connections',match[1])
        if statement is None:continue
        rows.append(dict(statements=int(statement[2]),jdbc_ms=int(statement[1])/1e6,
            connection_ms=int(connection[1])/1e6 if connection else None,
            connections=int(connection[2]) if connection else None))
    return rows


def run(version,lifecycle):
    """真实前缀准备后记录文件字节游标；采样与服务管理仍调用原驱动，不构造替身响应。"""
    cursors={};saved=original.prepare;runtime=original.RUNTIME
    output=runtime/('cc10-spring-profile-'+version+'.json');assert not output.exists()
    def prepare(name,*args,**kwargs):
        """原prepare的返回值完全透传，只有真实准备完成后读取本任务服务日志位置。"""
        result=saved(name,*args,**kwargs)
        metadata=json.loads((runtime/('cc10-lifecycle-'+name+'.json')).read_text(encoding='utf-8'))
        path=Path(metadata['spring']['stdout']).resolve()
        assert path.parent==runtime.resolve() and path.is_file()
        cursors[name]=dict(path=str(path),offset=path.stat().st_size)
        return result
    original.prepare=prepare
    try:original.run(version=version,lifecycle_script=lifecycle)
    finally:original.prepare=saved
    reports={}
    for name,cursor in cursors.items():
        path=Path(cursor['path'])
        with path.open('rb') as source:source.seek(cursor['offset']);data=source.read()
        rows=parse_statistics(data.decode('utf-8',errors='replace'));histogram={}
        for row in rows:histogram[str(row['statements'])]=histogram.get(str(row['statements']),0)+1
        reports[name]=dict(cursor=cursor,observed_sessions=len(rows),statement_count_histogram=histogram,
            statements=sum(row['statements'] for row in rows),jdbc_ms=sum(row['jdbc_ms'] for row in rows),
            rows=rows,source_tail_sha256=hashlib.sha256(data).hexdigest())
    record=dict(at=datetime.now(timezone.utc).isoformat(),product='Agent r16 / Spring r6',
        method='原真实串行20样本；采样游标后所有Spring会话含SSE/POST，按JDBC条数分布归因',reports=reports)
    output.write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({name:{key:value for key,value in row.items() if key not in ('rows','cursor')} for name,row in reports.items()},ensure_ascii=False),flush=True)
    assert set(reports)=={'b2','full'} and all(row['observed_sessions']>0 for row in reports.values()),'Hibernate统计未观测，不能推断零SQL'


if __name__=='__main__':
    parser=argparse.ArgumentParser(description='真实Spring JDBC开销诊断，不修改业务行为')
    parser.add_argument('--version',required=True);parser.add_argument('--lifecycle-script',required=True)
    arguments=parser.parse_args();run(arguments.version,arguments.lifecycle_script)
