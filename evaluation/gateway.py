"""公开网关评测：由Spring创建可信会话/run/trace，工具不会因伪造任务被越权放行。"""
import asyncio
import json
import os
import time
import uuid
import httpx
from sqlalchemy import create_engine, text
from evaluation.models import EvaluationResult


def is_effective_content(event):
    """按公开事件判断用户可消费内容；进度、工具审计和空完成不算有效回答。"""
    kind=event.get('type',event.get('eventType'));payload=event.get('payload',{})
    if not isinstance(payload,dict):return False
    if kind in {'text_delta','run_completed'}:
        value=payload.get('delta' if kind=='text_delta' else 'message')
        return isinstance(value,str) and bool(value.strip())
    if kind=='card':return isinstance(payload.get('card'),dict) and bool(payload['card'])
    if kind=='input_required':return isinstance(payload.get('question'),str) and bool(payload['question'].strip())
    if kind=='confirmation_required':return isinstance(payload.get('summary'),dict) and bool(payload['summary'])
    return False


async def measure_gateway(case, client, backend, token, user_id):
    """实测公开消息、SSE首事件与有效内容；DAG只从受限快照核对，不从标签推定。"""
    session = str(uuid.uuid4())
    headers = {"Authorization": "Bearer "+token}
    started = time.perf_counter()
    first = content_first = None
    completed_ms = None
    async def first_event():
        """创建前短轮询；订阅成功后跳过进度等待有效内容，不以最终HTTP响应伪造首内容。"""
        nonlocal first,content_first
        for _ in range(20):
            await asyncio.sleep(.05)
            async with client.stream("GET", backend+f"/api/agent/sessions/{session}/events", headers=headers, timeout=120) as response:
                if response.status_code != 200:
                    continue
                async for line in response.aiter_lines():
                    if line.startswith("data:"):
                        elapsed=(time.perf_counter()-started)*1000
                        if first is None:first=elapsed
                        try:event=json.loads(line[5:])
                        except ValueError:continue
                        if is_effective_content(event):content_first=elapsed;return
    observer = asyncio.create_task(first_event())
    observed, error = {}, None
    try:
        response = await client.post(backend+f"/api/agent/sessions/{session}/messages",
                                     headers=headers, json={"text": case.query, "mode": "CONFIRM"})
        response.raise_for_status()
        result = response.json()
        # HTTP完整响应在此停止计时；SSE消费、核验和清理另行进行，不能污染完整耗时。
        completed_ms = (time.perf_counter()-started)*1000
        tools = []
        for event in result.get("events", []):
            payload = event.get("payload", {})
            if event["type"] == "intent_decided":
                # 2.x只提供唯一十三类标签；历史协议布尔只用于读取旧实验，不能要求新服务提供它。
                observed.update(intent=payload["intent"], composite=payload.get("isComposite",payload["intent"]=='composite'))
            elif event["type"] == "tool_result":
                name=event.get('toolName',payload.get('toolName'))
                if name:tools.append(name)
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
        completed_ms = completed_ms if completed_ms is not None else (time.perf_counter()-started)*1000
        error = type(exc).__name__
        observed["task_success"] = False
    finally:
        if not observer.done():
            # HTTP完成与SSE消费可能相邻调度；给已发出的公开内容有限读取机会，超时仍保持未测。
            try:await asyncio.wait_for(asyncio.shield(observer),timeout=.5)
            except (asyncio.TimeoutError,httpx.HTTPError):observer.cancel()
        await asyncio.gather(observer, return_exceptions=True)
    return EvaluationResult(case_id=case.case_id, observed=observed, elapsed_ms=completed_ms,
                            first_event_ms=first,first_content_ms=content_first, error_type=error)
