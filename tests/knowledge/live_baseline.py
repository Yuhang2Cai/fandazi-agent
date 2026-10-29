"""AG08原始FAQ真实链路探针：单次只读问题，保存响应与阶段时间，不把HTTP成功当语义通过。"""

import json
import time
import uuid
from pathlib import Path

import httpx
import pymysql
from tests.knowledge.private_mysql import ROOT


def smoke():
    """复用隔离合成账号调用Spring→真实Agent→工具；120秒仅保护上限，不是性能门槛。"""
    output = ROOT / "d1-live-smoke-r1.json"
    if output.exists():
        raise RuntimeError("探针证据已存在，禁止覆盖或自动重试")
    credentials = json.loads((ROOT / "test-user-private.json").read_text("utf-8"))
    session = "ag08-baseline-" + uuid.uuid4().hex
    question = "如何购买团购？"
    record = dict(session=session, question=question, purpose="原始FAQ真实链路前置", protection_timeout_seconds=120)
    # 本地业务链显式不继承桌面代理；日志不保存请求认证头。
    with httpx.Client(trust_env=False, timeout=120) as client:
        health = client.get("http://127.0.0.1:19391/internal/v2/health")
        record["health"] = dict(status=health.status_code, body=health.json())
        health.raise_for_status()
        started = time.perf_counter()
        try:
            response = client.post("http://127.0.0.1:19380/api/agent/sessions/" + session + "/messages",
                                   headers={"Authorization": "Bearer " + credentials["auth"]["token"]},
                                   json=dict(text=question, mode="CONFIRM", clientMessageKey=uuid.uuid4().hex))
            record.update(status=response.status_code, response=response.json())
        except Exception as error:
            # 只记录异常类型，防止客户端异常字符串携带意外认证信息。
            record["error_type"] = type(error).__name__
        record["elapsed_ms"] = (time.perf_counter() - started) * 1000
    with output.open("x", encoding="utf-8") as stream:
        json.dump(record, stream, ensure_ascii=False, indent=2)
    print(json.dumps({key: value for key, value in record.items() if key not in {"health", "response"}}, ensure_ascii=False))


def readback(observation):
    """按原会话和trace只读核对工具、意图和运行状态；不重放请求或生成新业务对象。"""
    private = json.loads((ROOT / "mysql-private.json").read_text("utf-8"))
    response = observation.get("response", {})
    events = response.get("events", [])
    trace = events[0]["payload"].get("traceId") if events else None
    run = events[0]["payload"].get("runId") if events else None
    connection = pymysql.connect(host="127.0.0.1", port=19336, user=private["username"], password=private["password"],
                                 charset="utf8mb4", cursorclass=pymysql.cursors.DictCursor)
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT execution_key,tool_name,result_json FROM fandazi_ai.agent_tool_executions WHERE session_id=%s", (observation["session"],))
            tools = cursor.fetchall()
            cursor.execute("SELECT final_intent,source,latency_ms,error_message FROM dianping_intent.intent_decision_audit WHERE trace_id=%s", (trace,))
            audit = cursor.fetchall()
            cursor.execute("SELECT run_id,session_id FROM dianping_intent.agent_service_runs WHERE run_id=%s", (run,))
            states = cursor.fetchall()
        return dict(session=observation["session"], tools=tools, audit=audit, states=states)
    finally:
        connection.close()


def topic_probe():
    """顺序测冻结开发集的八主题首题和两个误召回题；仅原基线，首次失败保留，不自动重试。"""
    selected = ["D1-" + topic + "-01" for topic in ("purchase-flow", "voucher-use", "refund-eligibility", "account-login",
                "platform-rules", "review-eligibility", "coupon-use", "complaint")]
    selected += ["D1-unknown-02", "D1-unknown-04"]
    cases = json.loads((Path(__file__).parent / "d1-cases-r1.json").read_text("utf-8"))["cases"]
    by_id = {case["id"]: case for case in cases}
    output = ROOT / "d1-live-topics-r1.jsonl"
    # 先保存所选分母再发请求；开发探测不按结果换题，不标正式质量评测。
    with (ROOT / "d1-live-topics-freeze-r1.json").open("x", encoding="utf-8") as stream:
        json.dump(dict(ids=selected, protection_timeout_seconds=120, scope="开发真实链路探测"), stream, ensure_ascii=False, indent=2)
    credentials = json.loads((ROOT / "test-user-private.json").read_text("utf-8"))
    with output.open("x", encoding="utf-8") as stream, httpx.Client(trust_env=False, timeout=120) as client:
        for case_id in selected:
            case = by_id[case_id]
            observation = dict(id=case_id, question=case["question"], session="ag08-d1-" + uuid.uuid4().hex)
            started = time.perf_counter()
            try:
                response = client.post("http://127.0.0.1:19380/api/agent/sessions/" + observation["session"] + "/messages",
                                       headers={"Authorization": "Bearer " + credentials["auth"]["token"]},
                                       json=dict(text=case["question"], mode="CONFIRM", clientMessageKey=uuid.uuid4().hex))
                observation.update(status=response.status_code, response=response.json())
            except Exception as error:
                observation["error_type"] = type(error).__name__
            observation["elapsed_ms"] = (time.perf_counter() - started) * 1000
            observation["readback"] = readback(observation)
            stream.write(json.dumps(observation, ensure_ascii=False) + "\n")
            stream.flush()
            print(json.dumps(dict(id=case_id, status=observation.get("status"), elapsed_ms=observation["elapsed_ms"],
                                  business_status=observation.get("response", {}).get("status")), ensure_ascii=False), flush=True)
            # 连接或系统错误先停止依赖组，避免把环境故障扩成无意义模型负载；语义错误仍保留完整开发分母。
            if "error_type" in observation or observation.get("status", 500) >= 500:
                break


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="AG08有界真实链路与原对象回读")
    parser.add_argument("mode", choices=["smoke", "topics", "readback"], default="smoke", nargs="?")
    mode = parser.parse_args().mode
    if mode == "topics":
        topic_probe()
    elif mode == "readback":
        result = readback(json.loads((ROOT / "d1-live-smoke-r1.json").read_text("utf-8")))
        with (ROOT / "d1-live-smoke-readback-r2.json").open("x", encoding="utf-8") as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2)
        print(json.dumps(dict(tool_count=len(result["tools"]), audit=result["audit"], states=len(result["states"])), ensure_ascii=False))
    else:
        smoke()
