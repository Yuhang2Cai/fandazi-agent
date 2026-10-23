"""独立服务 HTTP 入口：短期内部 JWT、严格版本分派 NDJSON 与可核对的运行来源。"""

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import ValidationError

from service.auth import verify
from service.contracts import Contracts, ContractViolation, ROOT
from service.models import RunRequest
from service.streaming import EventStream
from conversation.tasks import TaskConflict


log = logging.getLogger(__name__)


def create_app(engine=None, internal_secret=None):
    """生产启动核验 MySQL/模型，测试必须显式注入；缺配置绝不回退旧 Agent。"""
    from dotenv import load_dotenv
    # 本地模型配置来自忽略的 .env；共享服务身份与 DB 环境优先，不能被文件覆盖。
    load_dotenv(ROOT / ".env", override=False)
    contracts = Contracts()
    # 配置在监听前严格加载；聊天正文、模型输出或HTTP字段都不能开启2.3新任务。
    from goals.settings import load_goal_settings
    goal_settings = load_goal_settings()["goal_recovery"]
    initialization = asyncio.Lock()

    async def ensure_engine():
        """初始化互斥，避免并发请求建立多个状态机和互不共享的任务锁。"""
        async with initialization:
            if app.state.engine is None:
                from service.providers import build_engine
                try:
                    app.state.engine = await asyncio.to_thread(build_engine)
                except Exception as error:
                    log.error("新 Agent 初始化失败 type=%s", type(error).__name__)
                    raise HTTPException(503, "Agent 依赖初始化失败") from error
        return app.state.engine

    @asynccontextmanager
    async def lifespan(application):
        """生产监听前验证依赖，不用只返回 200 的探针掩盖初始化失败。"""
        if engine is None:
            secret = internal_secret if internal_secret is not None else os.getenv("AGENT_INTERNAL_TOKEN", "")
            if len(secret.encode("utf-8")) < 32:
                raise RuntimeError("内部密钥未配置或长度不足")
            await ensure_engine()
        async def compensate():
            """重启后及周期性处理持久索引补偿；失败留队列，不阻塞业务事件流。"""
            while True:
                manager = getattr(application.state.engine, "memory", None)
                if manager is not None:
                    try:
                        await asyncio.to_thread(manager.sync)
                    except Exception as error:
                        # 数据库暂断不能让补偿协程永久退出；下个周期继续处理持久队列。
                        log.warning("记忆补偿周期受阻 type=%s", type(error).__name__)
                await asyncio.sleep(30)
        retry = asyncio.create_task(compensate())
        # 摘要 worker 仅在可信装配显式提供时运行；默认采集不偷偷增加模型调用。
        summary_worker=getattr(application.state.engine,'summary_worker',None)
        summary_task=asyncio.create_task(summary_worker.run()) if summary_worker is not None else None
        try:
            yield
        finally:
            retry.cancel()
            tasks=[retry]
            if summary_task is not None:
                # 租约保留在数据库；取消不会推进覆盖边界，下一进程到期后接续。
                summary_task.cancel();tasks.append(summary_task)
            await asyncio.gather(*tasks, return_exceptions=True)
            # 两类模型连接池都随服务关闭，避免多次启动或测试生命周期泄漏旧代理连接；
            # 关闭仅释放 HTTP 资源，不发送模型、工具或业务补偿请求。
            owner=getattr(application.state.engine,'resources',None)
            if owner is not None:
                # 正式装配的唯一创建者关闭全部连接/分类资源，不能再按兼容属性重复关闭。
                await owner.aclose()
            else:
                # 显式注入的旧引擎没有owner，只关闭它自行创建且公开aclose的资源。
                # 保留旧模型顺序；工具包装器会自行区分借用池与自有池。
                seen=set();errors=[]
                for attribute in ('task_model_transport','shared_model_transport','classifier','tools'):
                    transport=getattr(application.state.engine,attribute,None)
                    if transport is None or id(transport) in seen or not hasattr(transport,'aclose'):continue
                    seen.add(id(transport))
                    try:await transport.aclose()
                    except Exception as error:errors.append(error)
                if errors:raise errors[0]

    app = FastAPI(title="饭搭子团购 Agent", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.engine = engine
    from memory.routes import memory_router
    app.include_router(memory_router(ensure_engine, internal_secret))
    # 控制与普通执行分离；即使停止新建任务，已有控制回执仍可持久回读。
    from service.task_controls import task_control_router
    app.include_router(task_control_router(ensure_engine,internal_secret))
    # 输入归属先于业务轮次受理；该内部入口不构造虚假TaskFence、不调用领域工具。
    from service.task_inputs import task_input_router
    app.include_router(task_input_router(ensure_engine,internal_secret))

    @app.get("/internal/v2/health")
    async def health():
        """公开运行来源与协议，不输出连接密码、模型密钥或用户数据。"""
        return dict(status="ok", schemaVersion="2.0", service="group-buying-agent",
                    sourceRoot=str(ROOT), entryPoint="service.app:create_app", buildVersion=os.getenv("AGENT_BUILD_VERSION", "local"))

    @app.post("/internal/v2/agent/runs")
    async def runs(raw: dict, authorization: str | None = Header(default=None)):
        """先鉴权、再结构与归属校验；流中只发送验证过的公开事件。"""
        secret = internal_secret if internal_secret is not None else os.getenv("AGENT_INTERNAL_TOKEN", "")
        claims = verify(authorization, secret)
        try:
            contracts.request(raw)
            request = RunRequest.model_validate(raw)
        except (ValueError, ValidationError) as error:
            raise HTTPException(422, "请求结构不符合所选版本契约") from error
        if claims["sub"] != request.user_id:
            raise HTTPException(403, "内部身份与请求不一致")
        # 2.2由RunEngine权威回读及持久认领，未装配/默认关闭仍明确503，不能降级旧工作流。
        active_engine = await ensure_engine()
        # 2.3必须同时有Agent开关和目标运行时；关闭时拒绝新执行，不按2.2继续。
        if request.schema_version == "2.3" and (
                not goal_settings["enabled"] or getattr(active_engine, "goal_runtime", None) is None):
            raise HTTPException(503, "目标恢复执行链路尚未启用")
        if request.schema_version in {'2.2','2.3'} and getattr(active_engine,'task_runtime',None) is None:
            raise HTTPException(503,'任务生命周期执行链路尚未启用')
        await active_engine.authorize(request)
        queue = asyncio.Queue()
        stream = EventStream(request, contracts, queue)

        async def produce():
            """后台执行实际工作流，公开错误不包含异常正文和内部业务响应。"""
            try:
                await active_engine.execute(request, stream.emit)
            except Exception as error:
                # 契约路径和 TaskConflict 均是代码定义的安全诊断；其他异常不打印可能含用户输入或密钥的正文。
                reason=str(error) if isinstance(error,TaskConflict) else None
                log.error("任务执行异常 runId=%s traceId=%s type=%s paths=%s reason=%s", request.run_id, request.trace_id,
                          type(error).__name__, error.paths if isinstance(error, ContractViolation) else (), reason)
                await stream.emit("error", dict(code="INTERNAL_ERROR", message="本次处理未完成，请稍后重试", retryable=False), "failed")
            finally:
                await queue.put(None)

        async def content():
            """工具运行与网络消费同时进行，进度不等到所有工具完成后一次性伪流式返回。"""
            producer = asyncio.create_task(produce())
            try:
                while True:
                    item = await queue.get()
                    if item is None:
                        break
                    yield item
                await producer
            finally:
                # 客户端断线停止尚未开始的工作；已提交写入由后端幂等事实判断，不能宣称回滚。
                if not producer.done():
                    producer.cancel()
                await asyncio.gather(producer, return_exceptions=True)

        return StreamingResponse(content(), media_type="application/x-ndjson")

    return app
