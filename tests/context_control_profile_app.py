"""CC10取消路径诊断入口：真实SQL执行和真实PyMySQL提交计时，不改变事务或请求结果。

仅用于本地独占合成服务；不记录SQL正文、参数、用户原文或连接串。计量装饰对两个
方案完全相同，诊断结果不能作为未装饰服务的最终性能验收值。
"""
import json,os,threading,time
from contextvars import ContextVar
from pathlib import Path
from sqlalchemy import event
import pymysql


_current=ContextVar('cc10_control_profile',default=None)


def create_app():
    """显式诊断开关才允许装饰真实服务；原始调用和异常原样传递。"""
    if os.getenv('CC10_PROFILE')!='1':raise ValueError('未开启取消诊断')
    import service.providers as providers
    from service.app import create_app as production_app
    output=Path(os.environ['CC10_PROFILE_OUTPUT']);output.parent.mkdir(parents=True,exist_ok=True)
    # 受控消融只改变连接池资源上限，两方案使用完全相同参数；不修改事务、SQL或路由。
    pool_size=os.getenv('CC10_PROFILE_POOL_SIZE')
    if pool_size:
        size=int(pool_size)
        if not 1<=size<=32:raise ValueError('诊断连接池大小超出本任务数据库预算')
        original_create=providers.create_engine
        providers.create_engine=lambda *args,**kwargs:original_create(*args,**{**kwargs,'pool_size':size,'max_overflow':0})
    engine=providers.build_engine();lock=threading.Lock()
    connect=engine.store.engine.connect
    def measured_connect():
        """实际获取连接的等待单列，包含池排队/建连/预检查，不与游标执行耗时混算。"""
        started=time.perf_counter()
        try:return connect()
        finally:
            record=_current.get()
            if record is not None:record['operations'].append(dict(kind='CONNECT',elapsed_ms=(time.perf_counter()-started)*1000))
    engine.store.engine.connect=measured_connect
    @event.listens_for(engine.store.engine,'before_cursor_execute')
    def before(connection,cursor,statement,parameters,context,executemany):
        """只计SQL类别和耗时；上下文标记不携带参数，也不改变实际游标执行。"""
        context.cc10_started=time.perf_counter()
    @event.listens_for(engine.store.engine,'after_cursor_execute')
    def after(connection,cursor,statement,parameters,context,executemany):
        """真实语句返回后追加类别及耗时，排除当前请求之外的后台工作。"""
        record=_current.get()
        if record is not None:
            record['operations'].append(dict(kind=statement.split(None,1)[0].upper(),elapsed_ms=(time.perf_counter()-context.cc10_started)*1000))
    commit=pymysql.connections.Connection.commit
    def measured_commit(connection):
        """围绕DBAPI实际提交计时，包含磁盘持久化等待；不改flush或同步参数。"""
        started=time.perf_counter()
        try:return commit(connection)
        finally:
            record=_current.get()
            if record is not None:record['operations'].append(dict(kind='COMMIT',elapsed_ms=(time.perf_counter()-started)*1000))
    pymysql.connections.Connection.commit=measured_commit
    execute=engine.execute
    async def profiled_execute(request,emit):
        """只记录完整取消轮次，预置模型调用不进入诊断分母。"""
        if request.query.strip()!='取消':return await execute(request,emit)
        record=dict(run=request.run_id,trace=request.trace_id,operations=[],pool_before=engine.store.engine.pool.status())
        token=_current.set(record);started=time.perf_counter()
        try:return await execute(request,emit)
        finally:
            record['engine_ms']=(time.perf_counter()-started)*1000
            record['pool_after']=engine.store.engine.pool.status()
            _current.reset(token)
            with lock:
                with output.open('a',encoding='utf-8') as target:target.write(json.dumps(record)+'\n')
    engine.execute=profiled_execute
    return production_app(engine=engine)
