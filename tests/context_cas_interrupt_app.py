"""CC10真实CAS竞争入口：读取追加位置后暂停一次，让另一进程登记同一真实输入。

只对已鉴权的合成取消轮次触发；不伪造新用户、工具返回、确认或业务事实。
恢复后仍由原ConversationStore实际行锁/CAS和Engine有限重试处理冲突。
"""
import asyncio,json,os,time
from contextvars import ContextVar
from pathlib import Path


_current=ContextVar('cc10_cas_input',default=None)


def create_app():
    """所有控制文件限定任务忽略目录；未显式提供路径则不能启动竞争入口。"""
    runtime=Path(os.environ['CC10_EXPERIMENT_RUNTIME']).resolve()
    paths={name:Path(os.environ['CC10_CAS_'+name.upper()]).resolve() for name in ('control','marker','release','audit')}
    if any(path.parent!=runtime or not path.name.startswith('cc10-cas-') for path in paths.values()):raise ValueError('CAS控制路径不属于本任务')
    from service.providers import build_engine
    from service.app import create_app as production_app
    engine=build_engine();store=engine.conversation_store
    original_batch=engine._append_context_batch;original_prepare=store.prepare_append;original_append=store.append_events
    async def batch(state,items,*,checkpoint=None):
        """仅无写入在途的原子取消批次暴露真实来源；其他业务路径完全透传。"""
        body=next((body for kind,body in items if kind=='user'),None)
        token=_current.set(dict(source=state.get('conversationSource'),run=state['runId'],trace=state.get('conversationTraceId'),body=body)
            if checkpoint is not None and body=={'text':'取消'} else None)
        try:return await original_batch(state,items,checkpoint=checkpoint)
        finally:_current.reset(token)
    def prepare(scope,source_id,**kwargs):
        """实际合并读取完成后仅暂停一次；返回原准备材料，不伪造版本、正文或冲突结果。"""
        # 生产入口在活动事务中一次读取版本、来源序号和历史材料；适配器原样传递连接，
        # 并在条件CAS前制造另一进程的真实提交，确保重试覆盖当前代码路径。
        result=original_prepare(scope,source_id,**kwargs);current=_current.get()
        instruction=json.loads(paths['control'].read_text(encoding='utf-8')) if paths['control'].exists() else {}
        if current and instruction.get('armed') and instruction.get('scope_key')==scope.key:
            instruction['armed']=False;paths['control'].write_text(json.dumps(instruction),encoding='utf-8')
            source=current['source']
            scope_state=result.get('scope')
            version=0 if scope_state is None else scope_state['version']
            marker=dict(scope=scope.model_dump(),version=version,source_id=source_id,
                event=dict(source_id=source_id,turn_seq=source['turnSequence'],event_seq=0,run_id=current['run'],trace_id=current['trace'],kind='user',body=current['body']))
            paths['marker'].write_text(json.dumps(marker,ensure_ascii=False,indent=2),encoding='utf-8')
            started=time.monotonic()
            while not paths['release'].exists() and time.monotonic()-started<30:time.sleep(.05)
            if not paths['release'].exists():raise RuntimeError('合成并发写入未完成')
        return result
    def append(scope,events,expected_version,**kwargs):
        """记录底层真实CAS结果，不拦截或重写返回值；事务原子性仍由原存储保证。"""
        result=original_append(scope,events,expected_version,**kwargs)
        instruction=json.loads(paths['control'].read_text(encoding='utf-8')) if paths['control'].exists() else {}
        if instruction.get('scope_key')==scope.key:
            with paths['audit'].open('a',encoding='utf-8') as output:
                output.write(json.dumps(dict(expected_version=expected_version,status=result.status,version=result.version,reason=result.reason))+'\n')
        return result
    engine._append_context_batch=batch;store.prepare_append=prepare;store.append_events=append
    return production_app(engine=engine)
