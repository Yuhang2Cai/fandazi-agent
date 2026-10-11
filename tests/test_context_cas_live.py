"""实际公开取消与第二进程登记同一输入的CAS竞争验收，不以模拟冲突返回代替数据库竞争。"""
from concurrent.futures import ThreadPoolExecutor
import json,os,subprocess,sys,time,uuid
from pathlib import Path
import pytest
from sqlalchemy import text
from conversation.models import ConversationScope
from conversation.store import ConversationStore
from tests.test_context_e2e_live import environment,account,message,business_counts,save_proof


pytestmark=pytest.mark.skipif(os.getenv('RUN_CONTEXT_CAS_LIVE')!='1',reason='需显式启用实际CAS暂停及第二进程登记')


def test_public_cancel_retries_real_cas_and_keeps_one_original_input(environment,account):
    """真实旧版本失败后有限重试，公开取消/私有停点/用户原句均一致，工具和业务零增量。"""
    client,owner=account;session=str(uuid.uuid4());before=business_counts(environment,owner)
    paths={key:Path(os.environ['CC10_CAS_'+key.upper()]) for key in ('control','marker','release','audit')}
    assert all(not paths[key].exists() for key in ('marker','release','audit')),'首次竞争证据不得覆盖'
    first,_=message(client,session,'购买套餐');assert first['status']=='NEEDS_INPUT'
    with environment['agent'].connect() as connection:
        epoch=connection.execute(text('SELECT epoch FROM conversation_scopes WHERE user_id=:u AND session_id=:s'),dict(u=owner,s=session)).scalar_one()
    scope=ConversationScope(user_id=owner,session_id=session,epoch=epoch)
    paths['control'].write_text(json.dumps(dict(armed=True,scope_key=scope.key)),encoding='utf-8')
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending=pool.submit(message,client,session,'取消')
        started=time.monotonic()
        while not paths['marker'].exists() and time.monotonic()-started<15:time.sleep(.05)
        assert paths['marker'].exists(),'前台未到真实CAS读取暂停点'
        marker=json.loads(paths['marker'].read_text(encoding='utf-8'))
        # 另一个真实进程只重登同一合法输入，增加版本但不发布假工具结果或半份取消停点。
        subprocess.run([sys.executable,str(Path(__file__).with_name('context_cas_writer.py')),
            '--marker',str(paths['marker']),'--release',str(paths['release'])],check=True)
        result,elapsed=pending.result(timeout=45)
    records=[json.loads(line) for line in paths['audit'].read_text(encoding='utf-8').splitlines()]
    snapshot=ConversationStore(environment['agent']).load_snapshot(scope)
    current=[event for event in snapshot.events if event.source_id==marker['source_id']]
    with environment['agent'].connect() as connection:
        state=connection.execute(text("SELECT JSON_UNQUOTE(JSON_EXTRACT(snapshot,'$.status')) FROM agent_service_runs WHERE run_id=:r"),dict(r=marker['event']['run_id'])).scalar_one()
    with environment['spring'].connect() as connection:
        executions=connection.execute(text('SELECT COUNT(*) FROM agent_tool_executions WHERE user_id=:u AND session_id=:s'),dict(u=owner,s=session)).scalar_one()
    save_proof('real-cas-cancel',dict(session=session,status=result['status'],next_action=result.get('nextAction'),elapsed_ms=elapsed,
        before_version=marker['version'],after_version=snapshot.version,actual_cas=records,
        user_events=sum(event.kind=='user' for event in current),closed_turns=sum(event.kind=='turn_closed' for event in current),
        checkpoint_status=state,tool_executions=executions,business_before=before,business_after=business_counts(environment,owner)))
    assert result['status']=='COMPLETED' and result.get('nextAction')=='cancelled'
    assert any(row['status']=='conflict' and row['reason']=='stale_version' for row in records)
    assert records[-1]['status']=='accepted' and snapshot.version==marker['version']+2
    assert sum(event.kind=='user' for event in current)==1 and sum(event.kind=='turn_closed' for event in current)==1
    assert state=='cancelled' and executions==0 and business_counts(environment,owner)==before
