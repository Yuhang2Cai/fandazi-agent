"""真实Agent进程摘要中断恢复：公开输入、真实队列、实际进程终止和真实模型再次执行。"""
import json,os,subprocess,sys,time,uuid
from pathlib import Path
import pytest
from sqlalchemy import text
from conversation.models import ConversationScope
from conversation.store import ConversationStore
from tests.test_context_e2e_live import environment,account,message,business_counts,save_proof


pytestmark=pytest.mark.skipif(os.getenv('RUN_CONTEXT_SUMMARY_LIVE')!='1',reason='需独占真实摘要故障入口及本任务进程权限')


def test_real_agent_crash_keeps_boundary_then_recovers_original_summary(environment,account):
    """领取后退出不推进边界；真实租约过期后新进程仅提交原始片段，业务零增量。"""
    client,owner=account;session=str(uuid.uuid4());before=business_counts(environment,owner)
    control=Path(os.environ['CC10_SUMMARY_INTERRUPT_CONTROL']);marker=Path(os.environ['CC10_SUMMARY_INTERRUPT_MARKER'])
    assert not marker.exists(),'首次中断证据不得覆盖'
    first,_=message(client,session,'你好');assert first['status']=='COMPLETED'
    with environment['agent'].connect() as connection:
        row=connection.execute(text("SELECT s.epoch,e.source_id FROM conversation_scopes s JOIN conversation_events e ON e.scope_key=s.scope_key WHERE s.user_id=:u AND s.session_id=:s AND e.turn_seq=1 AND JSON_EXTRACT(e.event,'$.kind')='user'"),dict(u=owner,s=session)).mappings().one()
    scope=ConversationScope(user_id=owner,session_id=session,epoch=row['epoch'])
    control.write_text(json.dumps(dict(armed=True,source_id=row['source_id'])),encoding='utf-8')
    for query in ('你好','你好','你好'):
        result,_=message(client,session,query);assert result['status']=='COMPLETED'
    started=time.monotonic()
    while not marker.exists() and time.monotonic()-started<20:time.sleep(.2)
    assert marker.exists(),'真实worker未领取指定来源'
    lifecycle=os.environ['CONTEXT_RESTART_AGENT_SCRIPT']
    subprocess.run([sys.executable,lifecycle,'stop','full','agent'],check=True)
    store=ConversationStore(environment['agent']);snapshot=store.load_snapshot(scope)
    source=json.loads(marker.read_text(encoding='utf-8'))
    def job():
        """仅读取本例来源哈希的持久状态，其他会话的摘要不能被算入恢复证据。"""
        with environment['agent'].connect() as connection:
            return dict(connection.execute(text('SELECT job_id,status,attempts,lease_owner,lease_until,source_hash FROM conversation_summary_jobs WHERE scope_key=:k AND source_hash=:h'),dict(k=scope.key,h=source['source_hash'])).mappings().one())
    interrupted=job()
    save_proof('summary-process-interrupted',dict(session=session,boundary=snapshot.summary_through_seq,
        job={key:str(value) for key,value in interrupted.items()},source=source,business_before=before,business_after=business_counts(environment,owner)))
    assert interrupted['status']=='running' and interrupted['attempts']==1 and snapshot.summary_through_seq==0
    original=[event.fingerprint for event in snapshot.events]
    subprocess.run([sys.executable,lifecycle,'start','full','agent'],check=True)
    started=time.monotonic()
    while job()['status']!='succeeded' and time.monotonic()-started<120:time.sleep(1)
    recovered=job();after=store.load_snapshot(scope)
    save_proof('summary-process-recovered',dict(session=session,boundary=after.summary_through_seq,
        attempts=recovered['attempts'],status=recovered['status'],source_hash=recovered['source_hash'],
        source_refs=[segment['source_refs'] for segment in after.summaries],original_events_preserved=original==[event.fingerprint for event in after.events],
        business_before=before,business_after=business_counts(environment,owner)))
    assert recovered['status']=='succeeded' and recovered['attempts']==2
    assert after.summary_through_seq==source['through_seq']==1
    assert original==[event.fingerprint for event in after.events]
    assert len(after.summaries)==1 and after.summaries[0]['source_hash']==source['source_hash']
    assert after.summaries[0]['source_refs']==source['source_refs'] and business_counts(environment,owner)==before
