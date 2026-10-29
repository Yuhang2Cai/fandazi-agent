"""AG08 正式冻结前的单题真实模型冒烟。

本驱动只使用既有开发问题，不消费正式留出题；它通过真实注册、公开 2.2
入口、Agent 模型与 FAQ 工具完成一次调用，并逐对象回读知识许可及业务表。
失败不重试、不覆盖，正式 F3 只能引用其首次结果。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import time
import uuid

import psutil

from tests.knowledge.live_knowledge_recovery import Environment
from tests.knowledge.private_mysql import ROOT


SMOKE_ATTEMPTS = {
    # r1 是原 F3 的首次真实模型冒烟，永久保留原服务和产物身份。
    "r1": {
        "folder": "formal-preflight-r1",
        "spring_process": "spring-process-r19.json",
        "agent_process": "agent-process-r29.json",
        "spring_runtime": "backend-runtime-r16",
        "agent_runtime": "agent-runtime-r18",
    },
    # r2 只替换修复后的 Spring 资源候选；Agent 生产源码未变，仍用已冻结 r18。
    "r2": {
        "folder": "formal-preflight-r2",
        "spring_process": "spring-process-r20.json",
        "agent_process": "agent-process-r30.json",
        "spring_runtime": "backend-runtime-r17",
        "agent_runtime": "agent-runtime-r18",
    },
    # r3 在 r2 失败和全量测试修正后使用 Spring r19；Agent 生产源码仍未变化。
    "r3": {
        "folder": "formal-preflight-r3",
        "spring_process": "spring-process-r21.json",
        "agent_process": "agent-process-r31.json",
        "spring_runtime": "backend-runtime-r19",
        "agent_runtime": "agent-runtime-r18",
    },
    # r4 只替换安全召回边界修复后的 Spring r20；Agent 生产源码仍未变化。
    "r4": {
        "folder": "formal-preflight-r4",
        "spring_process": "spring-process-r22.json",
        "agent_process": "agent-process-r32.json",
        "spring_runtime": "backend-runtime-r20",
        "agent_runtime": "agent-runtime-r18",
    },
    # r5 使用同一 r20 候选但全新的服务身份，证明外部连接恢复后从头采样而非重试首题。
    "r5": {
        "folder": "formal-preflight-r5",
        "spring_process": "spring-process-r23.json",
        "agent_process": "agent-process-r33.json",
        "spring_runtime": "backend-runtime-r20",
        "agent_runtime": "agent-runtime-r18",
    },
    # r6 保留 r20 Spring 候选，替换修复 FAQ 预准入的 Agent r19 并使用全新服务身份。
    "r6": {
        "folder": "formal-preflight-r6",
        "spring_process": "spring-process-r24.json",
        "agent_process": "agent-process-r34.json",
        "spring_runtime": "backend-runtime-r20",
        "agent_runtime": "agent-runtime-r19",
    },
}


def attempt_configuration(attempt: str) -> dict[str, str]:
    """返回一次性冒烟身份映射；复制结果，避免调用方意外修改全局登记。"""

    if attempt not in SMOKE_ATTEMPTS:
        raise ValueError("冒烟轮次未登记")
    return dict(SMOKE_ATTEMPTS[attempt])


def evaluate(observation: dict) -> dict:
    """核对一次冒烟是否真正交付知识且未意外触发交易写入。

    HTTP 与终态只是前置；还必须有 ``query_faq`` 工具事实、完整工具正文、
    最终交付许可，以及订单/退款/投诉三类副作用均为零。
    """
    faqs = observation.get("faqs", [])
    tool_names = {row.get("tool_name") for row in observation.get("tools", [])}
    counts = observation.get("counts", {})
    passed = bool(
        observation.get("http") == 200
        and observation.get("status") == "COMPLETED"
        and "query_faq" in tool_names
        and faqs
        and observation.get("permits")
        and all(row.get("answer") in observation.get("message", "") for row in faqs)
        and counts == {"orders": 0, "refunds": 0, "complaints": 0}
    )
    return {
        "passed": passed,
        "faq_count": len(faqs),
        "permit_count": len(observation.get("permits", [])),
        "business_counts": counts,
    }


def _verify_process(identity_path: Path, time_key: str) -> dict:
    """核对 PID 与创建时刻，防止把历史身份文件误当成当前正式候选。"""
    identity = json.loads(identity_path.read_text(encoding="utf-8"))
    process = psutil.Process(int(identity["pid"]))
    if not process.is_running() or abs(process.create_time() - float(identity[time_key])) > 0.01:
        raise RuntimeError("正式冒烟进程身份不符：" + identity_path.name)
    return identity


def select_mysql_identity(record: dict, listener_pid: int) -> dict:
    """从重启代次记录中选择实际监听 19336 的 mysqld，而不是包装进程。"""
    matches = [row for row in record.get("processes", []) if int(row.get("pid", -1)) == int(listener_pid)]
    if len(matches) != 1:
        raise RuntimeError("当前 MySQL 监听 PID 不属于已登记重启代次")
    return {"pid": int(matches[0]["pid"]), "create_time": float(matches[0]["createTime"])}


def _mysql_listener_pid() -> int:
    """只读定位本机私有端口监听者；多监听或无监听都拒绝形成正式证据。"""
    pids = {
        connection.pid
        for connection in psutil.net_connections(kind="tcp")
        if connection.status == psutil.CONN_LISTEN
        and connection.laddr
        and connection.laddr.port == 19336
        and connection.pid is not None
    }
    if len(pids) != 1:
        raise RuntimeError("私有 MySQL 监听身份不唯一")
    return pids.pop()


def main(attempt: str = "r1") -> int:
    """运行单次真实问答并保存机器断言；任何异常均保留原请求及权威回读。"""
    configuration = attempt_configuration(attempt)
    folder = ROOT / configuration["folder"]
    folder.mkdir(exist_ok=False)
    spring = _verify_process(ROOT / configuration["spring_process"], "createdAt")
    agent = _verify_process(ROOT / configuration["agent_process"], "create_time")
    mysql_record = json.loads((ROOT / "mysql-process-r4.json").read_text(encoding="utf-8"))
    mysql = select_mysql_identity(mysql_record, _mysql_listener_pid())
    mysql_process = psutil.Process(mysql["pid"])
    if not mysql_process.is_running() or abs(mysql_process.create_time() - mysql["create_time"]) > 0.01:
        raise RuntimeError("MySQL 正式冒烟进程身份不符")
    expected_jar = (
        ROOT / configuration["spring_runtime"] / "backend/target/fandazi-backend-0.0.1-SNAPSHOT.jar"
    ).resolve()
    expected_agent = (ROOT / configuration["agent_runtime"]).resolve()
    if Path(spring["jar"]).resolve() != expected_jar:
        raise RuntimeError("Spring 冒烟产物不是登记的精确候选")
    if hashlib.sha256(expected_jar.read_bytes()).hexdigest() != spring["jarSha256"]:
        raise RuntimeError("Spring 冒烟产物摘要漂移")
    if Path(agent["cwd"]).resolve() != expected_agent:
        raise RuntimeError("Agent 冒烟源码不是登记的精确候选")

    environment = Environment(folder)
    observation: dict = {"question": "如何购买团购？"}
    case: dict | None = None
    try:
        health = environment.client.get("http://127.0.0.1:19391/internal/v2/health", timeout=5)
        health.raise_for_status()
        if Path(health.json()["sourceRoot"]).resolve() != expected_agent:
            raise RuntimeError("Agent 健康回执源码身份不符")
        credentials = {
            "username": "ag08s" + uuid.uuid4().hex[:16],
            "email": uuid.uuid4().hex + "@example.invalid",
            "password": "Ag08!" + uuid.uuid4().hex,
        }
        register = environment.client.post(environment.spring_url + "/api/auth/register", json=credentials)
        register.raise_for_status()
        environment.auth = register.json()
        environment.safe("account-private.json", {"credentials": credentials, "auth": environment.auth})
        environment.user = environment.sql("SELECT id FROM app_users WHERE username=%s", (credentials["username"],))[0]["id"]
        case = {"userId": environment.user, "sessionId": "ag08-formal-smoke-" + uuid.uuid4().hex}
        environment.safe("case.json", case)
        request = {
            "schemaVersion": "2.2",
            "requestId": str(uuid.uuid4()),
            "text": observation["question"],
            "clientCapabilities": [],
        }
        environment.safe("request-private.json", request)
        started = time.perf_counter()
        response = environment.client.post(
            environment.spring_url + "/api/agent/sessions/" + case["sessionId"] + "/task-inputs",
            headers=environment.headers(environment.user),
            json=request,
            timeout=40,
        )
        elapsed_ms = (time.perf_counter() - started) * 1000
        try:
            result = response.json()
        except ValueError:
            result = {}
        environment.safe("response-private.json", {"http": response.status_code, "response": result})
        facts = environment.facts(case)
        rows = environment.sql(
            "SELECT result_json FROM agent_tool_executions WHERE session_id=%s AND tool_name='query_faq'",
            (case["sessionId"],),
        )
        faqs = [item for row in rows for item in json.loads(row["result_json"]).get("faqs", [])]
        observation.update(
            http=response.status_code,
            status=result.get("status"),
            message=result.get("message"),
            elapsed_ms=elapsed_ms,
            faqs=faqs,
            **facts,
        )
        assessment = evaluate(observation)
        environment.safe(
            "summary.json",
            {
                **assessment,
                "http": observation.get("http"),
                "status": observation.get("status"),
                "elapsed_ms": elapsed_ms,
                "candidate": {"spring": spring, "agent": agent, "mysql": {"pid": mysql["pid"], "port": 19336}},
            },
        )
        print(json.dumps({**assessment, "elapsed_ms": round(elapsed_ms, 2)}, ensure_ascii=False))
        return 0 if assessment["passed"] else 2
    except Exception as error:
        # 写入状态未知时只查询原账号/会话，不再次发送模型请求。
        observation["error_type"] = type(error).__name__
        observation["error_message"] = str(error)[:200]
        if case is not None:
            try:
                observation["failure_readback"] = environment.facts(case)
            except Exception as read_error:
                observation["readback_error_type"] = type(read_error).__name__
        environment.safe("failure.json", observation)
        print(json.dumps({"passed": False, "error_type": type(error).__name__}, ensure_ascii=False))
        return 2
    finally:
        environment.client.close()
        environment.db.close()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="运行显式编号的 AG08 真实模型前置冒烟")
    parser.add_argument("--attempt", default="r1")
    arguments = parser.parse_args()
    raise SystemExit(main(arguments.attempt))
