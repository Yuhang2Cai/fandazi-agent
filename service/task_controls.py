"""AG03内部控制HTTP：短期JWT、严格2.2契约、持久回执；依赖显式任务仓储装配。

控制不是第18个模型工具，不从聊天文字推断取消/暂停，不在数据库事务内等待外部调用。
"""
import asyncio
import os
from fastapi import APIRouter,Header,HTTPException,Request
from conversation.models import ConversationScope
from conversation.tasks import TaskConflict
from service.auth import verify
from service.contracts import Contracts,ContractViolation


def task_control_router(ensure_engine,secret=None):
    """装配只接收Spring命令的固定路由；仓储未装配明确503，不返回内存成功。"""
    router=APIRouter();contracts=Contracts()

    async def repository():
        """依赖初始化在事务外；默认功能开关只限制新业务受理，不阻止已有控制核查。"""
        engine=await ensure_engine();store=getattr(engine,'task_controls',None)
        if store is None:raise HTTPException(503,'任务控制持久仓储未装配')
        return store

    @router.post('/internal/v2/agent/task-controls')
    async def apply(raw:dict,http_request:Request,authorization:str|None=Header(default=None)):
        """鉴权→Schema→范围核验→一次短事务收件；异文409不覆盖原退出墓碑。"""
        claims=verify(authorization,secret if secret is not None else os.getenv('AGENT_INTERNAL_TOKEN',''))
        try:contracts.task_payload('taskControlRequest',raw)
        except ContractViolation as error:raise HTTPException(422,'控制协议无效') from error
        if claims['sub']!=raw['scope']['userId']:raise HTTPException(403,'控制身份不一致')
        store=await repository()
        try:
            if http_request.app.state.admission.enabled:
                from service.admission import admit_http
                # Spring签名scope是控制身份；已有命令/检查点再只读核归属，不靠模型声明。
                await asyncio.to_thread(store.preflight_control,raw)
                admit_http(http_request.app.state.admission,claims['sub'],control=True)
            return await asyncio.to_thread(store.apply_once,raw)
        except TaskConflict as error:raise HTTPException(409,'控制命令冲突或来源不可用') from error

    @router.get('/internal/v2/agent/task-controls/{command_id}')
    async def read(command_id:str,sessionId:str,conversationEpoch:str,http_request:Request,authorization:str|None=Header(default=None)):
        """只读完整scope的已有ACK；无回执404，不补执行或自动创建控制。"""
        claims=verify(authorization,secret if secret is not None else os.getenv('AGENT_INTERNAL_TOKEN',''))
        scope=ConversationScope(user_id=claims['sub'],session_id=sessionId,epoch=conversationEpoch);store=await repository()
        try:
            if http_request.app.state.admission.enabled:
                from service.admission import admit_http
                prior=await asyncio.to_thread(store.lookup,scope,command_id)
                if prior is None:raise HTTPException(404,'命令不存在')
                admit_http(http_request.app.state.admission,claims['sub'],control=True)
            engine=await ensure_engine();runtime=getattr(engine,'task_runtime',None)
            # 有完整协调器时只读核查原写入receipt；未装配的历史控制仍按既有持久回读返回。
            ack=(await runtime.reconcile_control(scope,command_id) if runtime is not None else
                await asyncio.to_thread(store.lookup,scope,command_id))
        except TaskConflict as error:raise HTTPException(404,'命令不可用') from error
        if ack is None:raise HTTPException(404,'命令不存在')
        return ack
    return router
