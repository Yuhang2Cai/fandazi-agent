"""CC10第二进程真实登记器：重复登记当前真实输入，制造可重试CAS版本竞争。"""
import argparse,json,os
from pathlib import Path
from dotenv import dotenv_values
from sqlalchemy import create_engine
from service.providers import service_database_url
from conversation.models import ConversationScope,ConversationEvent
from conversation.store import ConversationStore


def run(marker,release):
    """只读取任务标记中的已冻结真实原句；追加成功后释放前台，不创建新来源或工具事实。"""
    runtime=Path(os.environ['CC10_EXPERIMENT_RUNTIME']).resolve();marker=Path(marker).resolve();release=Path(release).resolve()
    if marker.parent!=runtime or release.parent!=runtime:raise ValueError('竞争登记路径不属于本任务')
    native=dotenv_values(os.environ['CONTEXT_TEST_MYSQL_ENV'])
    engine=create_engine(service_database_url(native['DB_URL'],native['DB_USERNAME'],native['DB_PASSWORD']))
    assert (engine.url.host,engine.url.port,engine.url.database)==('127.0.0.1',13316,'dianping_intent')
    data=json.loads(marker.read_text(encoding='utf-8'));scope=ConversationScope.model_validate(data['scope']);event=ConversationEvent.model_validate(data['event'])
    assert event.kind=='user' and event.body=={'text':'取消'} and event.source_id==data['source_id']
    try:
        result=ConversationStore(engine).append_events(scope,(event,),data['version'])
        assert result.status=='accepted' and result.version==data['version']+1
        release.write_text(json.dumps(dict(status=result.status,version=result.version,fingerprint=event.fingerprint)),encoding='utf-8')
        print('实际并发原句登记成功',result.version,flush=True)
    finally:engine.dispose()


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--marker',required=True);parser.add_argument('--release',required=True)
    args=parser.parse_args();run(args.marker,args.release)
