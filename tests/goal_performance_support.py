"""GR-10 真实性能环境：固定服务生命周期、持久夹具、逐任务核查和安全证据。

本模块复用 GR-08 已验证的 Spring 测试 classpath 与真实 Agent 装配。测试边界只建立
合成身份、任务和待测停点；计时请求仍进入实际 HTTP、生产事务和 MySQL。正文、JWT、
数据库口令及完整私有检查点只保留在内存或忽略目录，不写入公开性能结果。
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import os
import re
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any, Mapping, Sequence

import httpx
import pymysql

from tests.goal_live_support import GoalLiveEnvironment
from tests.run_goal_recovery_performance import (
    PerformanceRegression,
    ResourcePressure,
    evaluate,
    evaluate_preflight,
    known_regressions,
    resource_snapshot,
    summarize,
    summarize_resources,
)


class GoalPerformanceEnvironment(GoalLiveEnvironment):
    """为一段固定开关条件提供真实服务，并建立三类互不共享任务的性能夹具。"""

    def prepare_checkpoint(self, count: int) -> list[dict[str, Any]]:
        """建立普通 2.2 任务的已认领最小停点，正式样本只计一次 CAS 检查点提交。"""
        fixtures: list[dict[str, Any]] = []
        for _ in range(count):
            case = self.seed("switch", capture_baseline=False)
            directory = self.bridge("directory", case)
            task = directory["currentTask"]
            accepted = self.bridge(
                "admit",
                case,
                input={
                    "requestId": "gr10-checkpoint-" + uuid.uuid4().hex,
                    "body": "保存合成普通任务停点",
                    "taskId": task["conversationTaskId"],
                    "taskVersion": task["taskVersion"],
                    "focusVersion": directory["focusVersion"],
                    "executable": True,
                },
            )
            request = self.request(case, accepted, query="保存合成普通任务停点")
            claimed = self.storage(case, "claim", request, agent=0)
            claimed.raise_for_status()
            claim = claimed.json()
            assert claim["disposition"] == "claimed" and claim["owner"], "普通停点必须先由真实仓储认领"
            loaded = self.storage(case, "load", request, agent=0)
            loaded.raise_for_status()
            state = loaded.json()
            assert state["checkpointVersion"] == 0 and state["contextProtocolVersion"] == "2.2"
            fixtures.append({
                "user_id": case["userId"],
                "session_id": case["sessionId"],
                "task_id": task["conversationTaskId"],
                "run_id": request["runId"],
                "request": request,
                "owner": claim["owner"],
                "state": state,
            })
        # 所有 scope 都是新建合成用户；一次按用户批量查询仍逐对象核前值，同时避免每例四次往返。
        baselines = self.counts_many([fixture["user_id"] for fixture in fixtures]) if fixtures else {}
        for fixture in fixtures:
            fixture["baseline"] = baselines[fixture["user_id"]]
        return fixtures

    def prepare_goals(self, scenario: str, count: int) -> list[dict[str, Any]]:
        """为投影读取或恢复受理建立独立 2.3 可恢复任务，避免读写场景相互污染。"""
        if scenario not in {"goal_projection", "readonly_recovery"}:
            raise ValueError("目标性能夹具场景无效")
        fixtures: list[dict[str, Any]] = []
        for _ in range(count):
            case = self.seed("goal-recovery", capture_baseline=False)
            projection = self.bridge("goalProjection", case, taskId=case["taskId"])
            request = self.goal_request(case, "gr10-recovery-" + uuid.uuid4().hex)
            assert projection["conversationTaskId"] == case["taskId"]
            fixtures.append({
                "user_id": case["userId"],
                "session_id": case["sessionId"],
                "task_id": case["taskId"],
                "request_id": request["requestId"],
                "request": request,
            })
        # 目标 revision 的建立必须顺序执行以避免夹具死锁；四类业务前值仍用一次批量查询逐用户确认。
        baselines = self.counts_many([fixture["user_id"] for fixture in fixtures]) if fixtures else {}
        for fixture in fixtures:
            fixture["baseline"] = baselines[fixture["user_id"]]
        return fixtures

    def counts_many(self, user_ids: Sequence[str]) -> dict[str, dict[str, int]]:
        """四次参数化查询返回逐用户业务/工具计数，缺行保留零且不允许全局抵消。"""
        owners = tuple(sorted({str(value) for value in user_ids}))
        if not owners:
            raise ValueError("性能核查用户不能为空")
        result = {
            owner: {
                "group_buy_orders": 0,
                "refund_requests": 0,
                "complaint_tickets": 0,
                "agent_tool_executions": 0,
            }
            for owner in owners
        }
        marks = ",".join(["%s"] * len(owners))
        for table in result[owners[0]]:
            rows = self.sql(
                "SELECT user_id,COUNT(*) AS n FROM " + table + " WHERE user_id IN (" + marks + ") GROUP BY user_id",
                owners,
            )
            seen: set[str] = set()
            for row in rows:
                owner = str(row["user_id"])
                if owner not in result or owner in seen:
                    raise AssertionError("逐用户计数返回未知或重复身份")
                seen.add(owner)
                result[owner][table] = int(row["n"])
        return result

    def verify_batch(self, scenario: str, fixtures: Sequence[Mapping[str, Any]]) -> tuple[bool, list[dict[str, Any]]]:
        """在计时结束后批量核实际持久状态，并为全部预热与正式任务生成独立副作用结果。"""
        users = [str(fixture["user_id"]) for fixture in fixtures]
        after = self.counts_many(users)
        effects: list[dict[str, Any]] = []
        for fixture in fixtures:
            owner = str(fixture["user_id"])
            before = fixture["baseline"]
            current = after[owner]
            business_delta = sum(
                current[name] - before[name]
                for name in ("group_buy_orders", "refund_requests", "complaint_tickets")
            )
            effects.append(
                {
                    "task_id": fixture["task_id"],
                    "business_delta": business_delta,
                    "tool_delta": current["agent_tool_executions"] - before["agent_tool_executions"],
                    "expected_tool_delta": 0,
                }
            )

        task_ids = tuple(fixture["task_id"] for fixture in fixtures)
        if len(task_ids) != len(set(task_ids)):
            return False, effects
        marks = ",".join(["%s"] * len(task_ids))
        if scenario == "checkpoint_submit":
            rows = self.sql(
                "SELECT task_id,checkpoint_version,last_run_id FROM agent_task_registry WHERE task_id IN ("
                + marks
                + ")",
                task_ids,
                database="dianping_intent",
            )
            by_task = {row["task_id"]: row for row in rows}
            runs = tuple(fixture["run_id"] for fixture in fixtures)
            snapshots = self.sql(
                "SELECT run_id,snapshot FROM agent_service_runs WHERE run_id IN (" + ",".join(["%s"] * len(runs)) + ")",
                runs,
                database="dianping_intent",
            )
            by_run = {row["run_id"]: row["snapshot"] for row in snapshots}
            for fixture in fixtures:
                task = by_task.get(fixture["task_id"])
                snapshot = by_run.get(fixture["run_id"])
                if isinstance(snapshot, str):
                    snapshot = json.loads(snapshot)
                if task is None or task["checkpoint_version"] != 1 or task["last_run_id"] != fixture["run_id"]:
                    return False, effects
                if not isinstance(snapshot, Mapping) or snapshot.get("checkpointVersion") != 1:
                    return False, effects
            return all(item["business_delta"] == item["tool_delta"] == 0 for item in effects), effects

        recoveries = self.sql(
            "SELECT conversation_task_id,request_id,action,state FROM agent_goal_recoveries WHERE conversation_task_id IN ("
            + marks
            + ") AND action<>%s",
            (*task_ids, "revision"),
        )
        grouped: dict[str, list[Mapping[str, Any]]] = {task_id: [] for task_id in task_ids}
        for row in recoveries:
            if row["conversation_task_id"] in grouped:
                grouped[row["conversation_task_id"]].append(row)
        for fixture in fixtures:
            rows = grouped[fixture["task_id"]]
            if scenario == "goal_projection" and rows:
                return False, effects
            if scenario == "readonly_recovery":
                if len(rows) != 1:
                    return False, effects
                row = rows[0]
                if (row["request_id"], row["action"], row["state"]) != (
                    fixture["request_id"],
                    "retry_reads",
                    "accepted",
                ):
                    return False, effects
        return all(item["business_delta"] == item["tool_delta"] == 0 for item in effects), effects


async def measure(
    client: httpx.AsyncClient,
    environment: GoalPerformanceEnvironment,
    scenario: str,
    fixture: Mapping[str, Any],
) -> dict[str, Any]:
    """执行一次真实 HTTP 并校验最小公开结果；异常仍保留耗时、状态和类型，不重试。"""
    user = str(fixture["user_id"])
    session = fixture["session_id"]
    task = fixture["task_id"]
    started = time.perf_counter()
    status = None
    error = None
    response_hash = None
    try:
        if scenario == "checkpoint_submit":
            response = await client.post(
                environment.agent_urls[0] + "/internal/v2/agent/tl08-storage",
                headers=environment.headers(user),
                json={
                    "op": "save",
                    "request": fixture["request"],
                    "owner": fixture["owner"],
                    "state": fixture["state"],
                },
            )
            status = response.status_code
            response.raise_for_status()
            assert response.json()["checkpointVersion"] == 1
        elif scenario == "goal_projection":
            response = await client.get(
                environment.spring_url + f"/api/agent/sessions/{session}/tasks/{task}/goals",
                headers=environment.user_headers(user),
            )
            status = response.status_code
            response.raise_for_status()
            result = response.json()
            assert result["schemaVersion"] == "2.3" and result["conversationTaskId"] == task
            assert result["aggregateStatus"] == "recoverable"
        elif scenario == "readonly_recovery":
            response = await client.post(
                environment.spring_url + f"/api/agent/sessions/{session}/tasks/{task}/goal-recoveries",
                headers=environment.user_headers(user),
                json=fixture["request"],
            )
            status = response.status_code
            response.raise_for_status()
            result = response.json()
            assert response.status_code == 202 and result["state"] == "accepted"
            assert result["requestId"] == fixture["request_id"] and result["action"] == "retry_reads"
        else:
            raise ValueError("未知性能场景")
        response_hash = hashlib.sha256(response.content).hexdigest()
    except Exception as exc:  # noqa: BLE001 - 性能证据必须记录所有实际异常类型后由评分器失败。
        error = type(exc).__name__
    return {
        "task_id": task,
        "elapsed_ms": (time.perf_counter() - started) * 1000,
        "http_status": status,
        "error": error,
        "response_sha256": response_hash,
    }


class GoalPerformanceRun:
    """管理专用数据库、私有配置、服务切换、固定采样和逐批原子落盘。"""

    def __init__(self, base_config: Path, output: Path):
        """读取既有本地凭证指针；结果文件必须全新，避免覆盖首次失败。"""
        self.base_config_path = base_config.resolve()
        self.base_config = json.loads(self.base_config_path.read_text(encoding="utf-8"))
        # 正式矩阵切到 AG04 自己的 13336 双库；既有 GR-08 配置只提供端口、密钥和 classpath 来源。
        database_secret = Path(self.base_config["root"]) / ".runtime/ag04-goal-recovery/infra/mysql/secrets.json"
        database = json.loads(database_secret.read_text(encoding="utf-8"))
        if database.get("port") != 13336 or database.get("agent_database") != "dianping_intent":
            raise ValueError("AG04 性能数据库私有配置无效")
        self.base_config["database"] = {
            "port": database["port"],
            "user": database["user"],
            "password": database["password"],
        }
        self.output = output.resolve()
        if self.output.exists():
            raise FileExistsError("性能结果必须写入新文件，禁止覆盖首次运行")
        self.output.parent.mkdir(parents=True, exist_ok=True)
        self.prefix = self.output.stem.replace(".", "-")
        self.target_database = database["phone_database"]
        self.config_paths: dict[bool, Path] = {}
        self.reports: list[dict[str, Any]] = []
        self.prepared_summary: list[dict[str, Any]] = []
        self.resource_preflights: list[dict[str, Any]] = []

    def _git_head(self, path: Path) -> str:
        """记录实际服务源码基线；工作区增量另由最终冻结树和隔离构建补充。"""
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=path, text=True).strip()

    def _ensure_database(self) -> None:
        """只连接 AG04 已授权的固定双库并核身份；受限用户无权创建或选择其他数据库。"""
        if not re.fullmatch(r"[a-z0-9_]+", self.target_database):
            raise ValueError("性能数据库名不安全")
        db = self.base_config["database"]
        if db["port"] != 13336:
            raise ValueError("性能数据库必须是登记的本地 MySQL")
        for database in (self.target_database, "dianping_intent"):
            with pymysql.connect(
                host="127.0.0.1",
                port=db["port"],
                user=db["user"],
                password=db["password"],
                database=database,
                charset="utf8mb4",
                autocommit=True,
            ) as connection:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT DATABASE(),VERSION()")
                    name, version = cursor.fetchone()
                    if name != database or not str(version).startswith("8."):
                        raise RuntimeError("性能数据库身份或版本不符合冻结要求")

    def _write_configs(self) -> None:
        """生成开关关/开的忽略配置；除数据库、classpath 指针和目标开关外保持同一冻结输入。"""
        self._ensure_database()
        source_classpath = self.base_config_path.parent / "spring-test-classpath.txt"
        if not source_classpath.is_file():
            raise FileNotFoundError("缺少冻结 Spring 测试 classpath")
        # 两个依赖目录来自已经通过 GR-09 的真实链路配置；必须存在，不能回退全局环境碰巧安装的包。
        dependency_config_path = Path(self.base_config["root"]) / ".runtime/ag04-goal-recovery/gr-09/intent13-private/live-private.json"
        dependency_config = json.loads(dependency_config_path.read_text(encoding="utf-8"))
        for field in ("python_deps", "context_python_deps"):
            if not Path(dependency_config[field]).is_dir():
                raise FileNotFoundError("缺少冻结 Python 依赖目录：" + field)
        for enabled in (False, True):
            value = copy.deepcopy(self.base_config)
            # GR-10 测的是单个生产实例承接 C1/C5/C20 HTTP 并发时的时延，双实例争抢、接管和崩溃
            # 已由 GR-08 的真实组合覆盖。这里固定一个 Agent，可减少重复运行时占用，同时不改变被测请求链路。
            value["agent_ports"] = [value["agent_ports"][0]]
            value["spring_database"] = self.target_database
            value["goal_recovery_enabled"] = enabled
            value["agent_build_version"] = "ag04-gr10-goal-performance"
            value["classpath_file"] = str(source_classpath.resolve())
            value["python_deps"] = dependency_config["python_deps"]
            value["context_python_deps"] = dependency_config["context_python_deps"]
            target = self.output.parent / (self.prefix + ("-on-private.json" if enabled else "-off-private.json"))
            target.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
            self.config_paths[enabled] = target

    def _database_evidence(self) -> dict[str, Any]:
        """读取专用业务库身份、版本与持久性；结果只含非敏感运行属性。"""
        db = self.base_config["database"]
        with pymysql.connect(
            host="127.0.0.1",
            port=db["port"],
            user=db["user"],
            password=db["password"],
            database=self.target_database,
            charset="utf8mb4",
            autocommit=True,
            cursorclass=pymysql.cursors.DictCursor,
        ) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT DATABASE() AS database_name,VERSION() AS database_version,"
                    "@@innodb_flush_log_at_trx_commit AS flush_commit,@@sync_binlog AS sync_binlog"
                )
                row = cursor.fetchone()
        return {
            "ok": row["database_name"] == self.target_database and str(row["database_version"]).startswith("8."),
            "engine": "MySQL",
            "durability": row["flush_commit"] == row["sync_binlog"] == 1,
            "database_name": row["database_name"],
            "database_version": row["database_version"],
        }

    def _environment(self, enabled: bool, attempt: str) -> GoalPerformanceEnvironment:
        """为一个服务生命周期创建独立日志目录，名称包含运行文件前缀防止跨轮覆盖。"""
        return GoalPerformanceEnvironment(self.config_paths[enabled], self.prefix + "-" + attempt)

    def _save(self, completed: bool = False, error_type: str | None = None) -> dict[str, Any]:
        """每组后原子保存完整请求行；不完整矩阵不生成通过结论。"""
        controls = {
            "matrix": "36组/3600计时/360预热",
            "concurrency": [1, 5, 20],
            "batches": 3,
            "samples": 100,
            "warmup": 10,
            "checkpoint_comparison": "同并发至少两批开启P95比关闭劣化超过10%即阻塞",
            "absolute_p95_ms": {"goal_projection": 1000, "readonly_recovery": 2000},
            "blocking_memory_minimum_bytes": None,
            "resource_policy": "资源读数必须完整合法；低空闲内存按用户要求仅披露，不中止矩阵",
            "scope": "真实Spring/Agent/MySQL；恢复受理不含模型等待，预期业务和工具增量均为零",
            "agent_instances": 1,
            "agent_head": self._git_head(Path(self.base_config["root"])),
            "phone_head": self._git_head(Path(self.base_config["phone"])),
            "spring_database": self.target_database,
        }
        value: dict[str, Any] = {
            "controls": controls,
            "prepared": self.prepared_summary,
            "resource_preflights": self.resource_preflights,
            "reports": self.reports,
            "known_regressions": known_regressions(self.reports),
            "completed": completed,
            "error_type": error_type,
        }
        if completed:
            value["evaluation"] = evaluate(self.reports)
        temporary = self.output.with_suffix(self.output.suffix + ".tmp")
        temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, self.output)
        return value

    def _check_resources(self, stage: str) -> None:
        """在启动和采样边界核验资源读数；低内存只记录，缺失或非法才中止。"""
        observation = resource_snapshot()
        summary = summarize_resources([observation])
        self.resource_preflights.append({"stage": stage, "observation": observation, "summary": summary})
        if not summary["accepted"]:
            raise ResourcePressure("宿主资源读数缺失或无效")

    async def preflight(self) -> None:
        """先核私有配置、数据库和资源，再用开关关/开各启动一次服务并跑真实冒烟。"""
        evidence: dict[str, Any] = {
            "spring": {"ok": False, "artifact": self._git_head(Path(self.base_config["phone"]))},
            "agent": {"ok": False, "artifact": self._git_head(Path(self.base_config["root"]))},
            "database": {"ok": False, "engine": "MySQL", "durability": False},
            "resources": [],
            "smoke": {},
        }
        try:
            # 私有配置或数据库身份错误也属于预检失败，必须和资源/服务失败一样留下结构化证据。
            self._write_configs()
            evidence["database"] = self._database_evidence()
            first = resource_snapshot()
            evidence["resources"].append(first)
            if not summarize_resources(evidence["resources"])["accepted"]:
                raise ResourcePressure("性能预检资源读数缺失或无效")
            async with httpx.AsyncClient(trust_env=False, timeout=60) as client:
                off = self._environment(False, "preflight-off")
                try:
                    off.start()
                    checkpoint = off.prepare_checkpoint(1)[0]
                    row = await measure(client, off, "checkpoint_submit", checkpoint)
                    verified, effects = off.verify_batch("checkpoint_submit", [checkpoint])
                    # 预检只保存脱敏状态、错误类型和副作用计数，完整请求仍留在私有运行内存。
                    evidence["smoke"]["checkpoint_submit"] = {
                        "http_status": row["http_status"],
                        "error": row["error"],
                        "verified": verified,
                        "business_delta": effects[0]["business_delta"],
                        "tool_delta": effects[0]["tool_delta"],
                    }
                    assert row["error"] is None and verified and effects[0]["business_delta"] == 0
                    evidence["spring"]["ok"] = True
                    evidence["agent"]["ok"] = True
                    durability = off.sql(
                        "SELECT @@innodb_flush_log_at_trx_commit AS flush_commit,@@sync_binlog AS sync_binlog"
                    )[0]
                    evidence["database"].update(
                        ok=True,
                        durability=durability["flush_commit"] == durability["sync_binlog"] == 1,
                    )
                finally:
                    off.close()

                on = self._environment(True, "preflight-on")
                try:
                    on.start()
                    projection = on.prepare_goals("goal_projection", 1)[0]
                    recovery = on.prepare_goals("readonly_recovery", 1)[0]
                    projection_row = await measure(client, on, "goal_projection", projection)
                    recovery_row = await measure(client, on, "readonly_recovery", recovery)
                    projection_ok, _ = on.verify_batch("goal_projection", [projection])
                    recovery_ok, _ = on.verify_batch("readonly_recovery", [recovery])
                    evidence["smoke"]["goal_projection"] = {
                        "http_status": projection_row["http_status"],
                        "error": projection_row["error"],
                        "verified": projection_ok,
                    }
                    evidence["smoke"]["readonly_recovery"] = {
                        "http_status": recovery_row["http_status"],
                        "error": recovery_row["error"],
                        "verified": recovery_ok,
                    }
                    assert projection_row["error"] is recovery_row["error"] is None
                    assert projection_ok and recovery_ok
                finally:
                    on.close()
            evidence["resources"].append(resource_snapshot())
            result = evaluate_preflight(evidence)
            result["smoke"] = evidence["smoke"]
            assert result["passed"], "真实预检未满足服务、数据库或资源观测要求"
        except Exception as exc:  # noqa: BLE001 - 预检必须把真实失败类型持久化后向调用方返回非零。
            result = evaluate_preflight(evidence)
            result["error_type"] = type(exc).__name__
            result["smoke"] = evidence["smoke"]
            self.output.write_text(json.dumps({"preflight": evidence, "evaluation": result}, ensure_ascii=False, indent=2), encoding="utf-8")
            raise
        self.output.write_text(json.dumps({"preflight": evidence, "evaluation": result}, ensure_ascii=False, indent=2), encoding="utf-8")

    async def run(self, manifest: Sequence[Mapping[str, Any]]) -> None:
        """准备 3960 个固定任务，再按 36 组真实测量；首个确定失败落盘后即停止。"""
        self._write_configs()
        prepared: dict[tuple[str, bool], dict[str, Any]] = {}
        try:
            self._check_resources("prepare-before-off")
            off = self._environment(False, "prepare-off")
            try:
                off.start()
                self._check_resources("prepare-after-off")
                started = time.monotonic()
                fixtures = off.prepare_checkpoint(990)
                prepared[("checkpoint_submit", False)] = {"fixtures": fixtures, "offset": 0}
                self.prepared_summary.append(
                    {"scenario": "checkpoint_submit", "enabled": False, "fixtures": len(fixtures), "seconds": time.monotonic() - started}
                )
                self._save()
            finally:
                off.close()

            self._check_resources("prepare-before-on")
            on = self._environment(True, "prepare-on")
            try:
                on.start()
                self._check_resources("prepare-after-on")
                for scenario in ("checkpoint_submit", "goal_projection", "readonly_recovery"):
                    started = time.monotonic()
                    fixtures = on.prepare_checkpoint(990) if scenario == "checkpoint_submit" else on.prepare_goals(scenario, 990)
                    prepared[(scenario, True)] = {"fixtures": fixtures, "offset": 0}
                    self.prepared_summary.append(
                        {"scenario": scenario, "enabled": True, "fixtures": len(fixtures), "seconds": time.monotonic() - started}
                    )
                    self._save()
            finally:
                on.close()

            active: GoalPerformanceEnvironment | None = None
            active_key: tuple[int, int, bool] | None = None
            try:
                async with httpx.AsyncClient(
                    trust_env=False,
                    timeout=60,
                    limits=httpx.Limits(max_connections=100, max_keepalive_connections=100),
                ) as client:
                    for item in manifest:
                        key = (item["concurrency"], item["batch"], item["enabled"])
                        if key != active_key:
                            if active is not None:
                                active.close()
                            self._check_resources("measure-before-" + str(key))
                            active = self._environment(
                                bool(item["enabled"]),
                                "measure-" + "-".join(str(value) for value in key),
                            )
                            active.start()
                            self._check_resources("measure-after-" + str(key))
                            active_key = key

                        data = prepared[(item["scenario"], item["enabled"])]
                        fixtures = data["fixtures"][data["offset"] : data["offset"] + 110]
                        data["offset"] += 110
                        assert len(fixtures) == 110
                        semaphore = asyncio.Semaphore(item["concurrency"])

                        async def one(fixture: Mapping[str, Any]) -> dict[str, Any]:
                            """信号量只限制实际在途请求，排队等待不计入单请求服务耗时。"""
                            async with semaphore:
                                return await measure(client, active, item["scenario"], fixture)

                        observations = [resource_snapshot()]
                        stop_observer = asyncio.Event()

                        async def observe_resources() -> None:
                            """每 250ms 记录整体宿主读数；观察不发送业务请求，也不删除低点。"""
                            while not stop_observer.is_set():
                                observations.append(resource_snapshot())
                                try:
                                    await asyncio.wait_for(stop_observer.wait(), timeout=0.25)
                                except TimeoutError:
                                    pass

                        observer = asyncio.create_task(observe_resources())
                        try:
                            warm_rows = await asyncio.gather(*(one(fixture) for fixture in fixtures[:10]))
                            timed_rows = (
                                await asyncio.gather(*(one(fixture) for fixture in fixtures[10:]))
                                if not any(row["error"] for row in warm_rows)
                                else []
                            )
                        finally:
                            stop_observer.set()
                            await observer
                            observations.append(resource_snapshot())

                        verified, effects = active.verify_batch(item["scenario"], fixtures)
                        record = {
                            **item,
                            "actual_samples": len(timed_rows),
                            "actual_warmups": len(warm_rows),
                            "elapsed_ms": summarize(timed_rows, "elapsed_ms"),
                            "errors": sum(row["error"] is not None for row in timed_rows),
                            "warmup_errors": sum(row["error"] is not None for row in warm_rows),
                            "verified": verified,
                            "task_effects": effects,
                            "resource_observations": observations,
                            "resources": summarize_resources(observations),
                            "warmup_rows": warm_rows,
                            "rows": timed_rows,
                        }
                        self.reports.append(record)
                        self._save()
                        print(
                            json.dumps(
                                {
                                    key: record[key]
                                    for key in (
                                        "scenario",
                                        "enabled",
                                        "concurrency",
                                        "batch",
                                        "elapsed_ms",
                                        "errors",
                                        "warmup_errors",
                                        "verified",
                                    )
                                },
                                ensure_ascii=False,
                            ),
                            flush=True,
                        )
                        if len(timed_rows) != 100 or record["errors"] or record["warmup_errors"] or not verified:
                            raise AssertionError("首个请求或逐任务核查失败已保留")
                        if not record["resources"]["accepted"]:
                            raise ResourcePressure("正式采样中的资源读数缺失或无效")
                        p95 = record["elapsed_ms"]["p95"]
                        if item["scenario"] == "goal_projection" and p95 > 1000:
                            raise PerformanceRegression("目标投影单批P95超过1000ms")
                        if item["scenario"] == "readonly_recovery" and p95 > 2000:
                            raise PerformanceRegression("只读恢复单批P95超过2000ms")
                        if known_regressions(self.reports):
                            raise PerformanceRegression("兼容停点同并发至少两批P95劣化超过10%")
            finally:
                if active is not None:
                    active.close()

            value = self._save(completed=True)
            assert value["evaluation"]["passed"], "固定性能矩阵未通过"
        except Exception as exc:  # noqa: BLE001 - 首次失败必须写明真实异常类型并保持非零退出。
            self._save(completed=False, error_type=type(exc).__name__)
            raise
