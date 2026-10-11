"""真实公开网关评测入口；保留NDJSON解析回归，评分插件不改变Agent执行。"""
import argparse
import asyncio
import json
import os
import time
import uuid
from pathlib import Path
import httpx
import jwt
from evaluation.models import ScenarioCase, EvaluationResult
from evaluation.scorers import load_scorer, summarize


async def measure(case, client, url, user_id, secret):
    """逐行消费真实事件，观测分类/图/工具/卡片/终态；未知维度保持未测。"""
    identity = str(uuid.uuid4())
    request = dict(schemaVersion="1.1", userId=user_id, sessionId=identity, traceId=identity,
                   runId=identity, query=case.query, context=case.context)
    token = jwt.encode({"sub": user_id, "exp": time.time()+110}, secret, algorithm="HS256")
    observed, started, first, content_first, error = {}, time.perf_counter(), None, None, None
    tools, cards = [], []
    try:
        async with client.stream("POST", url+"/internal/v1/agent/runs", json=request,
                                 headers={"Authorization": "Bearer "+token}) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line.strip():
                    continue
                # 只投影指标字段，原文、grant及私人资源不进入结果文件。
                if first is None:
                    first = (time.perf_counter()-started)*1000
                event = json.loads(line)
                kind, payload = event["eventType"], event["payload"]
                # 内部字节流与公开SSE共享有效内容标准；首进度仍单列，不推算不存在的有效内容。
                from evaluation.gateway import is_effective_content
                if content_first is None and is_effective_content(event):content_first=(time.perf_counter()-started)*1000
                # 当前协议通过planId标记真实图执行，不存在虚构的plan_generated事件。
                if event.get("planId"):
                    observed["dag"] = True
                if kind == "intent_decided":
                    observed.update(intent=payload["intent"], composite=payload["isComposite"])
                elif kind == "tool_result":
                    tools.append(payload["toolName"])
                elif kind == "card":
                    cards.append(payload["card"]["cardType"])
                elif kind == "confirmation_required":
                    observed.update(confirmation=True, task_success=True, status="waiting_confirmation")
                elif kind == "input_required":
                    observed.update(task_success=True, status="waiting_input")
                elif kind == "run_completed":
                    observed.update(task_success=event["status"] == "succeeded", status=event["status"])
                elif kind == "error":
                    observed.update(task_success=False, status="failed")
        # 流正常结束后无工具/卡片也是明确观测；没有plan事件不能推测执行过DAG。
        observed.update(tools=sorted(set(tools)), cards=sorted(set(cards)))
        observed.setdefault("dag", False)
        observed.setdefault("confirmation", False)
        if "memory" in case.expected:
            # 明确保存后再读本人权威管理API，不根据成功话术推测已经写入记忆。
            memory = await client.get(url+"/internal/v1/agent/memories", headers={"Authorization": "Bearer "+token})
            memory.raise_for_status()
            observed["memory"] = any(item.get("status") == "confirmed" and item.get("key") == "cuisine"
                                      and item.get("value") == "川菜" for item in memory.json()["items"])
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        error = type(exc).__name__
        observed["task_success"] = False
    return EvaluationResult(case_id=case.case_id, observed=observed,
        elapsed_ms=(time.perf_counter()-started)*1000, first_event_ms=first,first_content_ms=content_first,error_type=error)


async def run(args):
    """控制端必须给出私有合成账号文件；公开登录和可信会话由Spring创建。"""
    cases = [ScenarioCase.model_validate(case) for case in json.loads(args.cases.read_text(encoding="utf-8-sig"))]
    if len({case.case_id for case in cases}) != len(cases):
        raise ValueError("场景编号重复")
    scorer = load_scorer(args.scorer)
    async with httpx.AsyncClient(timeout=120, trust_env=False) as client:
        from evaluation.gateway import measure_gateway
        # 公共网关必须真实创建会话与活动run；直接随机内部请求只能测分类，不能测工具授权链。
        account = json.loads(Path(os.environ["EVALUATION_LOGIN_FILE"]).read_text(encoding="utf-8-sig"))
        login = await client.post(args.backend.rstrip("/")+"/api/auth/login", json={k: account[k] for k in ("username", "password")})
        login.raise_for_status()
        auth = login.json()
        results = [await measure_gateway(case, client, args.backend.rstrip("/"), auth["token"], str(auth["user"]["id"])) for case in cases]
    scores = [scorer.score(case, result) for case, result in zip(cases, results)]
    # 指标版本与结构版本分开；旧版仅统计流程终态，不能与新目标成功率混比。
    report = dict(metric_version="gateway-content-v3", scorer=args.scorer, cases=[r.model_dump() for r in results], summary=summarize(results, scores))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False))


def main():
    """解析独立实验参数；评分插件来自受信CLI，不读取聊天输入。"""
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=Path, default=Path("evaluation/scenarios.json"))
    parser.add_argument("--output", type=Path, default=Path("tests/results/task12-evaluation.json"))
    parser.add_argument("--backend", default="http://127.0.0.1:8080")
    parser.add_argument("--scorer", default="evaluation.scorers:StrictScorer")
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()
