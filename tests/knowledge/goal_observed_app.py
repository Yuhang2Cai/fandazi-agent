"""AG08规划失败的透明观察装配；使用原生产工厂，仅在解析前保留模型原文，不替换模型或工具。"""
from contextlib import asynccontextmanager
import hashlib
import json
import os
from pathlib import Path
import uuid
from service.app import create_app


def create_observed_app():
    """复用完整生产生命周期，观察目录必须由私有启动器显式传入，原解析返回/异常保持不变。"""
    app=create_app()
    original_lifespan=app.router.lifespan_context
    folder=Path(os.environ['AG08_GOAL_OBSERVATION_DIR']).resolve()
    folder.mkdir(exist_ok=False)

    @asynccontextmanager
    async def lifespan(application):
        """初始化完成后只包裹当前实例规划解析；退出前恢复原方法，避免改变其它应用。"""
        async with original_lifespan(application):
            planner=application.state.engine.planner
            original=planner._parse_response

            def capture(response):
                """保存本次合成模型输出及稳定解析失败，不保存HTTP密钥、模型请求或真实用户历史。"""
                content=response if isinstance(response,str) else getattr(response,'content',None)
                record=dict(content=content,sha256=hashlib.sha256(str(content).encode()).hexdigest())
                try:
                    result=original(response)
                    record['parsed']=True
                    return result
                except Exception as error:
                    record.update(parsed=False,error_type=type(error).__name__,code=getattr(error,'code',None),message=str(error))
                    raise
                finally:
                    with (folder/(uuid.uuid4().hex+'.json')).open('x',encoding='utf-8') as stream:
                        json.dump(record,stream,ensure_ascii=False,default=str)
            planner._parse_response=capture
            try:yield
            finally:planner._parse_response=original
    app.router.lifespan_context=lifespan
    return app
