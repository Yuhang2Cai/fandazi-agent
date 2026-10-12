"""TL-08双进程控制/存储验收启动器：真实产品HTTP路由、MySQL仓储和权威客户端。

该文件仅由测试驱动显式启动，不是生产服务入口。附加接口用于停在可观察的本地事务
边界，不替换持久控制实现、不执行伪业务；完整模型/DAG组合链路另由TL-09验收。
"""
import asyncio
import os
import json
import time
from pathlib import Path
from fastapi import Header,HTTPException
from sqlalchemy import create_engine
from conversation.store import ConversationStore
from conversation.task_store import TaskStore
from conversation.tasks import TaskConflict,TaskFenced
from service.app import create_app
from service.auth import verify
from service.models import RunRequest
from service.state import MySqlRunStore
from service.task_authority import TaskAuthorityClient
from service.engine import RunEngine
from service.spring_client import SpringToolClient
from conversation.task_control import TaskRuntime


class RealModelReturnGate:
    """测试故障闸门：真实生产三层分类已返回后暂缓应用结果，不替换模型响应或调整分类阈值。"""
    def __init__(self,engine,directory):
        """保存真实审计引擎与本进程独占闸门目录；没有目录不启用慢响应验收。"""
        self.engine=engine;self.directory=Path(directory);self.directory.mkdir(parents=True,exist_ok=True)

    def decide(self,query,trace_id,**kwargs):
        """真实分类/审计结束后写安全来源标记并等待释放；等待期间不持MySQL事务。"""
        from service.providers import ProductionClassifier
        from utils.envUtils import QWEN_NAME
        decision=ProductionClassifier(self.engine).decide(query,trace_id,**kwargs)
        marker=self.directory/(trace_id+'.ready.json');release=self.directory/(trace_id+'.release')
        marker.write_text(json.dumps(dict(intent=decision.intent,source=decision.source,latency_ms=decision.latency_ms,
            decision_model='decision-model-preview',heavy_model=QWEN_NAME,template_version=decision.template_version),ensure_ascii=False),encoding='utf-8')
        deadline=time.monotonic()+45
        while not release.exists() and time.monotonic()<deadline:time.sleep(.05)
        if not release.exists():raise TimeoutError('真实模型返回闸门未释放')
        return decision


def create_fault_app():
    """从驱动环境装配真实本库及Spring权威；缺配置即失败，不用内存或SQLite兜底。"""
    from sqlalchemy.engine import URL
    engine=create_engine(URL.create('mysql+pymysql',username=os.environ['DB_USERNAME'],password=os.environ['DB_PASSWORD'],
        host='127.0.0.1',port=13326,database='dianping_intent',query={'charset':'utf8mb4'}),pool_pre_ping=True)
    runs=MySqlRunStore(engine);store=TaskStore(runs,ConversationStore(engine))
    authority=TaskAuthorityClient(os.environ['SPRING_BOOT_BASE_URL'],os.environ['AGENT_INTERNAL_TOKEN'])
    # 已有确认检查点无需再分类；新输入分类使用真实生产分类器并在返回后受闸门控制。
    # 产品RunEngine/TaskRuntime/工具HTTP保持真实，仅省略已知停点用不到的槽位抽取装配。
    runtime=TaskRuntime(store,authority,enabled=True)
    classifier=RealModelReturnGate(engine,os.environ['AG03_MODEL_GATE_DIR'])
    active=RunEngine(classifier,None,SpringToolClient(os.environ['SPRING_BOOT_BASE_URL'],os.environ['AGENT_INTERNAL_TOKEN']),runs,
        conversation_store=store.ledger,task_runtime=runtime)
    active.task_controls=store
    app=create_app(engine=active,internal_secret=os.environ['AGENT_INTERNAL_TOKEN'])

    @app.post('/internal/v2/agent/tl08-storage')
    async def storage(raw:dict,authorization:str|None=Header(default=None)):
        """鉴权后执行一次实际存储操作；claim许可必须从真实Spring回读，不能自造authority。"""
        claims=verify(authorization,os.environ['AGENT_INTERNAL_TOKEN'])
        request=RunRequest.model_validate(raw['request'])
        if claims['sub']!=request.user_id:raise HTTPException(403,'夹具身份不一致')
        op=raw['op'];fence=request.context['taskAdmission']['fence']
        try:
            if op=='prime':
                # 仅建立尚未认领的合成前置，内容来自真实Spring报价/确认；已有运行绝不能由此覆盖。
                authoritative=await authority.admission(request)
                if authoritative['admission']!=request.context['taskAdmission'] or not authoritative['admission']['mayExecuteTools']:
                    raise HTTPException(409,'合成前置许可已失效')
                if await asyncio.to_thread(runs.load,request.run_id) is not None:raise HTTPException(409,'已有检查点不可替换')
                state=raw['state']
                if any(state.get(key)!=value for key,value in {'runId':request.run_id,'userId':request.user_id,'sessionId':request.session_id,
                    'contextProtocolVersion':'2.2','checkpointVersion':0}.items()):raise HTTPException(422,'合成前置归属无效')
                await asyncio.to_thread(runs.save,state);return dict(primed=True)
            if op=='claim':
                authoritative=await authority.admission(request)
                return await asyncio.to_thread(store.claim,request,authoritative)
            if op=='save':
                # 保存操作仍受真实MySQL代次/owner/CAS限制，用于慢响应晚到测试。
                version=await asyncio.to_thread(store.save_checkpoint,fence,raw['owner'],raw['state'])
                return dict(checkpointVersion=version)
            if op=='complete':
                await asyncio.to_thread(store.complete,fence,raw['owner'],raw['completion']);return dict(saved=True)
            if op=='submit':
                completion=raw['completion'];await authority.complete(request,completion)
                await asyncio.to_thread(store.mark_submitted,fence,completion);return dict(submitted=True)
            if op=='load':return await asyncio.to_thread(runs.load,request.run_id)
            raise HTTPException(422,'未知夹具操作')
        except (TaskConflict,TaskFenced) as error:raise HTTPException(409,'持久边界冲突或已失效') from error
    return app
