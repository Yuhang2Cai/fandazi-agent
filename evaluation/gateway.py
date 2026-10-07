"""公开网关评测：由Spring创建可信会话/run/trace，工具不会因伪造任务被越权放行。"""
import asyncio
import json
import os
import time
import uuid
from sqlalchemy import create_engine, text
from evaluation.models import EvaluationResult


async def measure_gateway(case, client, backend, token, user_id):
    """实测公开消息与SSE首事件；DAG仅从受限只读快照核对，不从composite猜测。"""
    session = str(uuid.uuid4())
    headers = {"Authorization": "Bearer "+token}
    started = time.perf_counter()
    first = None
    async def first_event():
        """会话创建前可能返回400；短轮询只等待首次公开事件，不计算最终响应为首事件。"""
        nonlocal first
        for _ in range(20):
            await asyncio.sleep(.05)
            async with client.stream("GET", backend+f"/api/agent/sessions/{session}/events", headers=headers, timeout=5) as response:
                if response.status_code != 200:
                    continue
                async for line in response.aiter_lines():
                    if line.startswith("data:"):
                        first = (time.perf_counter()-started)*1000
                        return
    observer = asyncio.create_task(first_event())
    observed, error = {}, None
    try:
        response = await client.post(backend+f"/api/agent/sessions/{session}/messages",
                                     headers=headers, json={"text": case.query, "mode": "CONFIRM"})
        response.raise_for_status()
        result = response.json()
        tools = []
        for event in result.get("events", []):
            payload = event.get("payload", {})
            if event["type"] == "intent_decided":
                observed.update(intent=payload["intent"], composite=payload["isComposite"])
            elif event["type"] == "tool_result":
                tools.append(payload["toolName"])
        # 公开兼容出口使用type；内部cardType只作为版本兼容，不猜测资源事实。
        card_types = {c.get("cardType", c.get("type")) for c in result.get("cards", [])}
        if result["status"] == "AWAITING_CONFIRMATION" and result.get("candidateCart", {}).get("action"):
            card_types.add("confirmation")
        observed.update(tools=sorted(set(tools)), cards=sorted(c for c in card_types if c),
            confirmation=result["status"] == "AWAITING_CONFIRMATION", status=result["status"],
            workflow_completed=result["status"] in {"COMPLETED", "AWAITING_CONFIRMATION", "NEEDS_INPUT"})
        if "memory" in case.expected:
            memory = await client.get(backend+"/api/agent/memories", headers=headers)
            memory.raise_for_status()
            observed["memory"] = any(m.get("status") == "confirmed" and m.get("key") == "cuisine" and m.get("value") == "川菜"
                                     for m in memory.json()["items"])
        if "dag" in case.expected and os.getenv("EVALUATION_AGENT_DB_URL"):
            # 控制端只读SQL仅投影JSON布尔值，任何内部凭证或原文都不进入Python/结果文件。
            engine = create_engine(os.environ["EVALUATION_AGENT_DB_URL"])
            try:
                with engine.connect() as connection:
                    row = connection.execute(text("SELECT JSON_CONTAINS_PATH(snapshot,'one','$.plan') FROM agent_service_runs WHERE session_id=:session AND user_id=:owner"),
                                             {"session": session, "owner": user_id}).scalar_one_or_none()
                    if row is not None:
                        observed["dag"] = bool(row)
            finally:
                engine.dispose()
        # 目标成功同时要求合法终态和全部声明的真实目标达成；缺失观测也不能默认成功。
        # workflow_completed单列保留，便于区分协议完成、模型错分和业务执行失败。
        observed["task_success"] = observed["workflow_completed"] and all(
            key in observed and observed[key] == value
            for key, value in case.expected.items() if key != "task_success")
    except Exception as exc:
        # 实验受阻不打印含账户或连接串的异常正文；缺维度仍保持未测。
        error = type(exc).__name__
        observed["task_success"] = False
    finally:
        if not observer.done():
            observer.cancel()
        await asyncio.gather(observer, return_exceptions=True)
    return EvaluationResult(case_id=case.case_id, observed=observed, elapsed_ms=(time.perf_counter()-started)*1000,
                            first_event_ms=first, error_type=error)
