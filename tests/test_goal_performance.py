"""GR-10 目标恢复性能证据契约：固定分母、分组门槛和真实副作用核查。

这些测试只校验性能运行器的评分逻辑，不用合成延迟冒充服务实测。正式 36 组必须
另由运行器连接真实 Spring、Agent 和 MySQL 执行，并保留每个请求和资源观测。
"""

import copy
import asyncio
import json

import pytest

from tests import run_goal_recovery_performance as runner


def _reports():
    """构造完整且达标的 36 组证据形状，供破坏性评分测试逐项修改。"""
    gib = 1024**3
    reports = []
    for item in runner.build_manifest([1, 5, 20], 3, 100, 10):
        p95 = 8.0 if item["scenario"] == "checkpoint_submit" else 12.0
        reports.append(
            {
                **item,
                "actual_samples": 100,
                "actual_warmups": 10,
                "elapsed_ms": {"p50": p95 / 2, "p95": p95, "p99": p95 * 2, "measured": 100},
                "errors": 0,
                "warmup_errors": 0,
                "verified": True,
                "task_effects": [
                    {
                        "task_id": f"task-{index}",
                        "business_delta": 0,
                        "tool_delta": 0,
                        "expected_tool_delta": 0,
                    }
                    for index in range(110)
                ],
                "resource_observations": [
                    {"total_bytes": 16 * gib, "available_bytes": 4 * gib, "system_cpu_percent": 20.0}
                ],
            }
        )
    return reports


def test_manifest_has_exact_36_groups_and_frozen_denominator():
    """矩阵身份和分母必须显式固定，不能靠循环偶然得到相同请求总数。"""
    manifest = runner.build_manifest([1, 5, 20], 3, 100, 10)
    assert len(manifest) == 36
    assert sum(row["samples"] for row in manifest) == 3600
    assert sum(row["warmup"] for row in manifest) == 360
    assert {(row["scenario"], row["enabled"]) for row in manifest} == {
        ("checkpoint_submit", False),
        ("checkpoint_submit", True),
        ("goal_projection", True),
        ("readonly_recovery", True),
    }
    with pytest.raises(ValueError, match="正式性能固定"):
        runner.build_manifest([1, 10], 3, 100, 10)


def test_quantile_keeps_slowest_samples_and_empty_is_unmeasured():
    """最近秩分位保留最慢请求；空输入保持未测，不能补零伪装达标。"""
    assert runner.quantile([], 0.95) is None
    values = list(range(1, 100)) + [9999]
    assert runner.quantile(values, 0.95) == 95
    assert runner.quantile(values, 0.99) == 99
    assert runner.quantile(values, 1.0) == 9999


def test_complete_score_rejects_missing_duplicate_or_short_groups():
    """缺组、重复身份和删样本均必须失败，不能只给成功请求重新计算分母。"""
    base = _reports()
    assert runner.evaluate(base)["passed"] is True
    assert runner.evaluate(base[:-1])["passed"] is False
    assert runner.evaluate(base + [copy.deepcopy(base[0])])["passed"] is False
    shortened = copy.deepcopy(base)
    shortened[0]["actual_samples"] = 99
    shortened[0]["elapsed_ms"]["measured"] = 99
    assert runner.evaluate(shortened)["passed"] is False


def test_any_error_or_unverified_business_result_blocks():
    """预热/正式错误和未核业务结果都属于失败，不允许只看 P95 数字。"""
    base = _reports()
    for field in ("errors", "warmup_errors"):
        broken = copy.deepcopy(base)
        broken[0][field] = 1
        assert runner.evaluate(broken)["passed"] is False
    broken = copy.deepcopy(base)
    broken[0]["verified"] = False
    assert runner.evaluate(broken)["passed"] is False


def test_per_task_effects_cannot_be_replaced_by_global_zero_sum():
    """两个任务的一增一减不能相抵；每个任务都要有预期工具次数和零意外业务写。"""
    broken = _reports()
    broken[0]["task_effects"][0]["business_delta"] = 1
    broken[0]["task_effects"][1]["business_delta"] = -1
    broken[0]["business_delta"] = 0
    assert runner.evaluate(broken)["passed"] is False

    broken = _reports()
    broken[0]["task_effects"][0]["tool_delta"] = 1
    assert runner.evaluate(broken)["passed"] is False

    broken = _reports()
    broken[0]["task_effects"].pop()
    assert runner.evaluate(broken)["passed"] is False


def test_checkpoint_regression_gate_is_same_concurrency_two_batches():
    """兼容路径只比较同并发同批开关；同档至少两批超过 10% 才形成阻塞。"""
    reports = _reports()
    enabled = [
        row
        for row in reports
        if row["scenario"] == "checkpoint_submit" and row["enabled"] and row["concurrency"] == 5
    ]
    enabled[0]["elapsed_ms"]["p95"] = 8.9
    assert runner.evaluate(reports)["passed"] is True
    enabled[1]["elapsed_ms"]["p95"] = 8.9
    result = runner.evaluate(reports)
    assert result["passed"] is False
    assert result["regressions"] == [
        {"scenario": "checkpoint_submit", "concurrency": 5, "failed_batches": [1, 2]}
    ]


@pytest.mark.parametrize(
    ("scenario", "p95"),
    [("goal_projection", 1000.001), ("readonly_recovery", 2000.001)],
)
def test_absolute_goal_threshold_applies_to_every_batch(scenario, p95):
    """新增读取或恢复任一批超冻结门槛即失败，不能由其他批次均值稀释。"""
    reports = _reports()
    target = next(row for row in reports if row["scenario"] == scenario)
    target["elapsed_ms"]["p95"] = p95
    result = runner.evaluate(reports)
    assert result["passed"] is False
    assert result["threshold_failures"] == [
        {
            "scenario": scenario,
            "concurrency": target["concurrency"],
            "batch": target["batch"],
            "p95_ms": p95,
            "limit_ms": 1000 if scenario == "goal_projection" else 2000,
        }
    ]


def test_resource_observation_rejects_missing_or_invalid_but_records_low_memory():
    """取消空闲内存门槛后低内存只进入报告；缺测或非法读数仍不能伪造资源证据。"""
    gib = 1024**3
    healthy = {"total_bytes": 16 * gib, "available_bytes": 4 * gib, "system_cpu_percent": 10.0}
    low = {"total_bytes": 16 * gib, "available_bytes": gib, "system_cpu_percent": 30.0}
    assert runner.summarize_resources([healthy])["accepted"] is True
    constrained = runner.summarize_resources([healthy, low, healthy])
    assert constrained["accepted"] is True
    assert constrained["minimum_available_bytes"] == gib
    assert constrained["blocking_minimum_available_bytes"] is None
    for observations in ([], [{}], [{"total_bytes": 16 * gib, "available_bytes": 17 * gib}]):
        assert runner.summarize_resources(observations)["accepted"] is False


def test_preflight_requires_both_services_database_and_valid_resource_observation():
    """长矩阵仍要求两服务、原生库和合法资源观测，但低空闲内存不再否决结果。"""
    gib = 1024**3
    valid = {
        "spring": {"ok": True, "artifact": "phone-tree"},
        "agent": {"ok": True, "artifact": "agent-tree"},
        "database": {"ok": True, "engine": "MySQL", "durability": True},
        "resources": [{"total_bytes": 16 * gib, "available_bytes": 4 * gib, "system_cpu_percent": 8.0}],
    }
    assert runner.evaluate_preflight(valid)["passed"] is True
    constrained = copy.deepcopy(valid)
    constrained["resources"][0]["available_bytes"] = 128 * 1024**2
    assert runner.evaluate_preflight(constrained)["passed"] is True
    for field in ("spring", "agent", "database"):
        broken = copy.deepcopy(valid)
        broken[field]["ok"] = False
        assert runner.evaluate_preflight(broken)["passed"] is False
    broken = copy.deepcopy(valid)
    broken["resources"] = []
    assert runner.evaluate_preflight(broken)["passed"] is False


def test_private_configs_keep_one_real_agent_for_the_performance_matrix(tmp_path):
    """GR-10 只启动一个真实 Agent；开关两组须共用端口和依赖，不能因减载改变其他输入。"""
    from tests.goal_performance_support import GoalPerformanceRun

    root = tmp_path / "agent"
    dependency_root = root / ".runtime/ag04-goal-recovery/gr-09/intent13-private"
    python_deps = tmp_path / "python-deps"
    context_deps = tmp_path / "context-deps"
    for directory in (dependency_root, python_deps, context_deps):
        directory.mkdir(parents=True, exist_ok=True)
    (dependency_root / "live-private.json").write_text(
        json.dumps({"python_deps": str(python_deps), "context_python_deps": str(context_deps)}),
        encoding="utf-8",
    )
    base_path = tmp_path / "base-private.json"
    base_path.write_text("{}", encoding="utf-8")
    (tmp_path / "spring-test-classpath.txt").write_text("spring-classpath", encoding="utf-8")

    # 绕过构造器中的真实凭证读取，只验证配置派生；数据库身份另由真实预检负责。
    run = GoalPerformanceRun.__new__(GoalPerformanceRun)
    run.base_config_path = base_path
    run.base_config = {
        "root": str(root),
        "agent_ports": [8133, 8134],
        "spring_port": 8132,
    }
    run.output = tmp_path / "performance.json"
    run.prefix = "performance"
    run.target_database = "fandazi_ag04"
    run.config_paths = {}
    run._ensure_database = lambda: None

    run._write_configs()

    off = json.loads(run.config_paths[False].read_text(encoding="utf-8"))
    on = json.loads(run.config_paths[True].read_text(encoding="utf-8"))
    assert off["agent_ports"] == on["agent_ports"] == [8133]
    assert off["goal_recovery_enabled"] is False
    assert on["goal_recovery_enabled"] is True
    assert off["spring_port"] == on["spring_port"] == 8132
    assert off["python_deps"] == on["python_deps"] == str(python_deps)


def test_fault_agent_uses_registered_task_database_port(monkeypatch):
    """故障驱动缺省保持历史 13326，但 AG04 必须采用显式登记的 13336，其他端口拒绝。"""
    from tests.task_fault_agent import _configured_database_port

    monkeypatch.delenv("AGENT_TEST_DB_PORT", raising=False)
    assert _configured_database_port() == 13326
    monkeypatch.setenv("AGENT_TEST_DB_PORT", "13336")
    assert _configured_database_port() == 13336
    monkeypatch.setenv("AGENT_TEST_DB_PORT", "3306")
    with pytest.raises(RuntimeError, match="测试数据库端口"):
        _configured_database_port()


def test_measure_keeps_http_status_when_real_request_fails():
    """真实 HTTP 非成功响应必须同时保留状态码和异常类型，不能只留下无法定位的通用失败。"""
    import httpx

    from tests.goal_performance_support import measure

    class FailedClient:
        """返回带原请求的 503，使 `raise_for_status` 复现真实 HTTP 错误。"""

        async def post(self, url, **_kwargs):
            """返回绑定原请求的 503 响应，供被测测量函数提取真实状态码。"""
            return httpx.Response(503, request=httpx.Request("POST", url))

    class Environment:
        """只提供停点测量所需的公开地址和鉴权头，不接触数据库。"""

        agent_urls = ["http://127.0.0.1:8133"]

        @staticmethod
        def headers(_user):
            """返回仅用于本地合成请求的固定鉴权头，不生成真实令牌。"""
            return {"Authorization": "Bearer synthetic"}

    fixture = {
        "user_id": "synthetic-user",
        "session_id": "synthetic-session",
        "task_id": "synthetic-task",
        "request": {},
        "owner": "synthetic-owner",
        "state": {},
    }
    row = asyncio.run(measure(FailedClient(), Environment(), "checkpoint_submit", fixture))
    assert row["http_status"] == 503
    assert row["error"] == "HTTPStatusError"


def test_public_goal_measure_uses_user_authentication_channel():
    """公开目标 API 必须使用用户 JWT 通道，不能把只供内部接口使用的令牌发到公开安全链。"""
    import httpx

    from tests.goal_performance_support import measure

    class SuccessfulClient:
        """记录公开 GET 的认证头并返回最小合法目标投影。"""

        def __init__(self):
            self.authorization = None

        async def get(self, url, **kwargs):
            """记录公开接口收到的鉴权头，并返回最小合法目标投影。"""
            self.authorization = kwargs["headers"]["Authorization"]
            return httpx.Response(
                200,
                json={"schemaVersion": "2.3", "conversationTaskId": "task", "aggregateStatus": "recoverable"},
                request=httpx.Request("GET", url),
            )

    class Environment:
        """内部令牌方法一旦被误用就立即失败，用户通道返回可观察标记。"""

        spring_url = "http://127.0.0.1:8132"

        @staticmethod
        def headers(_user):
            """若公开接口错误使用内部鉴权通道，则立即使测试失败。"""
            raise AssertionError("公开目标接口误用了内部认证通道")

        @staticmethod
        def user_headers(_user):
            """返回可观察的合成用户鉴权头，用于区分内部令牌通道。"""
            return {"Authorization": "Bearer user-channel"}

    client = SuccessfulClient()
    fixture = {"user_id": "user", "session_id": "session", "task_id": "task"}
    row = asyncio.run(measure(client, Environment(), "goal_projection", fixture))
    assert row["error"] is None and row["http_status"] == 200
    assert client.authorization == "Bearer user-channel"


def test_projection_verification_excludes_the_seed_revision_record():
    """建立目标投影必然写入 revision 审计行；只读投影核查只能拒绝额外恢复动作，不能拒绝前置本身。"""
    from tests.goal_performance_support import GoalPerformanceEnvironment

    environment = GoalPerformanceEnvironment.__new__(GoalPerformanceEnvironment)
    zero = {
        "group_buy_orders": 0,
        "refund_requests": 0,
        "complaint_tickets": 0,
        "agent_tool_executions": 0,
    }
    environment.counts_many = lambda _users: {"user": zero.copy()}

    def sql(query, _args=(), database=None):
        """要求产品查询在数据库侧排除 revision；返回空表示没有用户恢复动作。"""
        assert database is None
        assert "action<>%s" in query.replace(" ", "")
        assert _args == ("task", "revision")
        return []

    environment.sql = sql
    fixture = {"user_id": "user", "task_id": "task", "baseline": zero.copy()}
    verified, effects = environment.verify_batch("goal_projection", [fixture])
    assert verified is True
    assert effects[0]["business_delta"] == effects[0]["tool_delta"] == 0


def test_seed_can_defer_baseline_to_one_batch_query():
    """性能准备可跳过每个 scope 的四次计数，稍后按全部新用户批量核零；其他验收仍保持缺省计数。"""
    from tests.task_live_fault_support import LiveFaultEnvironment

    environment = LiveFaultEnvironment.__new__(LiveFaultEnvironment)
    environment.records = []
    environment.bridge = lambda *_args, **_kwargs: {
        "userId": "user",
        "sessionId": "session",
        "conversationEpoch": "epoch",
    }
    environment.counts = lambda _case: (_ for _ in ()).throw(AssertionError("不应逐个查询前值"))
    case = environment.seed("goal-recovery", capture_baseline=False)
    assert "baseline" not in case
    assert environment.records == [
        {"userId": "user", "sessionId": "session", "conversationEpoch": "epoch", "kind": "goal-recovery"}
    ]
