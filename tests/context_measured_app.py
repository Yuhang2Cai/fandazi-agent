"""CC10在线对照入口：真实生产Engine及精确消融视图，外加实验HTTP计量。

只用于独占本地合成数据库；不更改模型、提示词、分类、业务工具和确认策略。
三个对照组使用同一计量器；摘要等后台调用保留独立标志，不硬分摊给任意用户轮。
"""
import atexit
import os
from pathlib import Path
from urllib.parse import urlsplit
from context_model_metrics import ModelMetrics


def create_app():
    """显式实验环境且数据库匹配才允许装饰真实应用；错误直接拒绝启动。"""
    if os.getenv('CC10_MEASURED') != '1': raise ValueError('需要显式开启实验HTTP计量')
    variant=os.environ['CONTEXT_MEASURED_VARIANT']
    if variant not in {'b2','recent','full'}: raise ValueError('未知实验方案')
    from service.providers import build_engine, service_database_url
    from service.app import create_app as production_app
    from utils.envUtils import QWEN_URL
    url=service_database_url(os.environ['DB_URL'],os.environ['DB_USERNAME'],os.environ['DB_PASSWORD'])
    from sqlalchemy.engine import make_url
    parsed=make_url(url)
    if (parsed.host,parsed.port,parsed.database) != ('127.0.0.1',13316,'dianping_intent'):
        raise ValueError('模型计量只允许本任务合成数据库')
    runtime=Path(os.environ['CONTEXT_MEASURED_RUNTIME']).resolve()
    output=Path(os.environ['CONTEXT_MEASURED_OUTPUT']).resolve()
    if output.parent != runtime or output.suffix != '.jsonl': raise ValueError('计量结果必须保存在任务忽略目录')
    # 模型主机只来自实际部署配置及现有TypeSafe服务；不收集Spring工具请求。
    hosts={urlsplit(QWEN_URL).hostname,'ws-9h27jfsn38izuj2y.cn-beijing.maas.aliyuncs.com'}
    recorder=ModelMetrics(output,hosts)
    installed=recorder.install();installed.__enter__()
    atexit.register(lambda:installed.__exit__(None,None,None))
    engine=build_engine()
    if variant=='recent':
        from context_recent_app import recent_view
        load=engine.conversation_store.load_snapshot
        # 与此前固定消融适配器相同，只改变读取投影，持久原始事件和CAS保持完整。
        engine.conversation_store.load_snapshot=lambda *args,**kwargs:recent_view(load(*args,**kwargs))
    execute=engine.execute
    async def measured_execute(request,emit):
        """运行身份来自可信内部请求，异步和同步SDK子调用继承同一上下文。"""
        with recorder.scope(user=request.user_id,session=request.session_id,run=request.run_id,trace=request.trace_id):
            return await execute(request,emit)
    engine.execute=measured_execute
    return production_app(engine=engine)
