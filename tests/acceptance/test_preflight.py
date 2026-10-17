"""依赖感知环境预检测试。

测试使用可注入探针，证明选择器只检查后续动作实际依赖的环境，并固定低内存披露、
非法资源阻塞、动态依赖重检和敏感配置不回显等边界；测试不会访问真实模型或数据库。
"""

from __future__ import annotations

import importlib
import json
import time
from dataclasses import replace
from pathlib import Path
from types import MappingProxyType, SimpleNamespace

import pytest

from tests.acceptance.models import RuntimeContext, SelectionResult, load_policy


ROOT = Path(__file__).resolve().parents[2]
POLICY_PATH = ROOT / "config" / "acceptance" / "verification-policy.yaml"
PREFLIGHT_PATH = ROOT / "tests" / "acceptance" / "preflight.py"


def _preflight():
    """在测试调用阶段导入实现，使缺模块形成可诊断红测。"""
    assert PREFLIGHT_PATH.is_file(), "尚未实现环境预检模块"
    return importlib.import_module("tests.acceptance.preflight")


def _selection(*action_ids: str) -> SelectionResult:
    """构造只包含指定动作的选择结果，避免单元测试隐式扩大依赖。"""
    return SelectionResult(
        changes=(),
        categories=(),
        selected_actions=tuple(action_ids),
        expansion_reasons=MappingProxyType({action_id: "test" for action_id in action_ids}),
    )


class ProbeSet:
    """记录实际调用的测试探针，并允许按名称覆盖结构化返回。"""

    def __init__(self, overrides=None) -> None:
        """保存按探针名提供的测试返回，并初始化调用顺序记录。"""
        self.calls: list[str] = []
        self.overrides = dict(overrides or {})

    def probe(self, name, _context):
        """返回不含真实环境信息的确定结果。"""
        self.calls.append(name)
        return self.overrides.get(
            name,
            {"status": "passed", "blocking": False, "details": {"version": f"{name}-1"}},
        )


def _context(tmp_path: Path, probes: ProbeSet, *, identity="host-a") -> RuntimeContext:
    """创建带统一探针适配器和静态环境身份的运行上下文。"""
    policy = load_policy(POLICY_PATH)
    manifest = SimpleNamespace(task_id="preflight-test")
    return RuntimeContext(
        manifest=manifest,
        policy=policy,
        repository_roots=MappingProxyType({"agent": ROOT, "phone": ROOT}),
        evidence_root=tmp_path / "evidence",
        candidate_id="candidate-a",
        environ=MappingProxyType({"PYTHONUTF8": "1"}),
        adapters=MappingProxyType(
            {
                "preflight_probe": probes.probe,
                "environment_identity_values": {"host": identity},
            }
        ),
    )


def test_preflight_checks_only_selected_dependencies(tmp_path: Path) -> None:
    """纯 Python 动作不得因本机没有模拟器、模型或数据库而阻塞。"""
    probes = ProbeSet()
    report = _preflight().run_preflight(
        _selection("acceptance.driver-guards"), _context(tmp_path, probes)
    )

    assert report.blocking_failures == ()
    assert tuple(probes.calls) == ("python", "git", "evidence_directory", "resources")
    assert "android_device" not in {check.name for check in report.checks}
    assert "model_service" not in {check.name for check in report.checks}


def test_ui_action_requires_adb_maestro_and_android_device(tmp_path: Path) -> None:
    """选择 UI 动作时必须实际纳入 ADB、Maestro 和 Android 设备探针。"""
    probes = ProbeSet()
    report = _preflight().run_preflight(
        _selection("ui.maestro.goal-recovery"), _context(tmp_path, probes)
    )

    names = {check.name for check in report.checks}
    assert {"adb", "maestro", "android_device"} <= names


def test_online_action_runs_minimal_model_synthesis_probe(tmp_path: Path) -> None:
    """在线模型动作必须调用合成探针并保留安全回执标识。"""
    probes = ProbeSet(
        {
            "model_service": {
                "status": "passed",
                "blocking": False,
                "details": {"model": "decision-model-preview", "synthesis_id": "probe-01"},
            }
        }
    )
    report = _preflight().run_preflight(
        _selection("live.intent13"), _context(tmp_path, probes)
    )

    model = next(check for check in report.checks if check.name == "model_service")
    assert model.details["synthesis_id"] == "probe-01"
    assert probes.calls.count("model_service") == 1


def test_mysql_action_records_database_and_schema_identity(tmp_path: Path) -> None:
    """依赖 MySQL 的动作必须核对数据库名、版本和 Schema 摘要。"""
    probes = ProbeSet(
        {
            "mysql": {
                "status": "passed",
                "blocking": False,
                "details": {
                    "database": "dianping_intent",
                    "version": "8.0-test",
                    "schema_sha256": "a" * 64,
                    "read_only_query": True,
                },
            }
        }
    )
    report = _preflight().run_preflight(
        _selection("live.context"), _context(tmp_path, probes)
    )

    mysql = next(check for check in report.checks if check.name == "mysql")
    assert mysql.status == "passed"
    assert mysql.details["database"] == "dianping_intent"
    assert mysql.details["read_only_query"] is True


def test_port_conflict_reports_owner_without_hiding_failure(tmp_path: Path) -> None:
    """端口冲突必须阻塞并报告监听者身份，便于只处理本任务拥有的进程。"""
    probes = ProbeSet(
        {
            "ports": {
                "status": "failed",
                "blocking": True,
                "details": {"conflicts": [{"port": 8116, "pid": 4321, "name": "python"}]},
            }
        }
    )
    report = _preflight().run_preflight(
        _selection("live.goal-recovery"), _context(tmp_path, probes)
    )

    ports = next(check for check in report.checks if check.name == "ports")
    assert "ports" in report.blocking_failures
    assert ports.details["conflicts"][0]["pid"] == 4321


def test_private_config_probe_never_serializes_secret_content(tmp_path: Path) -> None:
    """私有配置预检只允许记录路径、存在性和可读性，不得返回文件正文。"""
    secret = "do-not-leak-private-value"
    probes = ProbeSet(
        {
            "private_config": {
                "status": "passed",
                "blocking": False,
                "details": {"path": "<private-config>/.env", "exists": True, "readable": True},
            }
        }
    )
    policy = load_policy(POLICY_PATH)
    action = policy.actions["live.intent13"]
    # 单元测试用副本补入私有配置探针，验证通用运行器的脱敏边界。
    policy_actions = dict(policy.actions)
    policy_actions[action.action_id] = replace(
        action, preflight=action.preflight + ("private_config",)
    )
    context = _context(tmp_path, probes)
    context = RuntimeContext(
        manifest=context.manifest,
        policy=replace(policy, actions=MappingProxyType(policy_actions)),
        repository_roots=context.repository_roots,
        evidence_root=context.evidence_root,
        candidate_id=context.candidate_id,
        environ=context.environ,
        adapters=context.adapters,
    )
    report = _preflight().run_preflight(_selection("live.intent13"), context)

    serialized = json.dumps(
        [{"name": check.name, "details": dict(check.details)} for check in report.checks]
    )
    assert secret not in serialized
    assert "content" not in next(
        check.details for check in report.checks if check.name == "private_config"
    )


@pytest.mark.parametrize(
    ("resource_result", "expected_blocking"),
    [
        (
            {
                "status": "disclosed",
                "blocking": False,
                "details": {"total_bytes": 8 * 1024**3, "available_bytes": 256 * 1024**2},
            },
            (),
        ),
        (
            {
                "status": "failed",
                "blocking": True,
                "details": {"reason": "available_memory_invalid"},
            },
            ("resources",),
        ),
    ],
)
def test_low_memory_is_disclosed_but_invalid_resource_reading_blocks(
    tmp_path: Path, resource_result, expected_blocking
) -> None:
    """低可用内存不设置固定门槛；缺失或非法读数仍必须阻塞。"""
    probes = ProbeSet({"resources": resource_result})
    report = _preflight().run_preflight(
        _selection("acceptance.driver-guards"), _context(tmp_path, probes)
    )

    assert report.blocking_failures == expected_blocking
    resources = next(check for check in report.checks if check.name == "resources")
    assert resources.status == resource_result["status"]


def test_same_candidate_reuses_static_checks_but_repeats_dynamic_probe(tmp_path: Path) -> None:
    """同候选和环境身份只能复用静态版本检查，模型在线性必须再次确认。"""
    probes = ProbeSet()
    context = _context(tmp_path, probes)
    selection = _selection("live.intent13")
    previous = _preflight().run_preflight(selection, context)
    first_calls = tuple(probes.calls)
    probes.calls.clear()

    current = _preflight().run_preflight(selection, context, previous=previous)

    assert "model_service" in probes.calls
    assert "python" not in probes.calls
    assert "model_service" in first_calls
    python_check = next(check for check in current.checks if check.name == "python")
    assert python_check.details["reused"] is True


def test_changed_environment_identity_disables_static_reuse(tmp_path: Path) -> None:
    """环境身份变化后静态工具版本也必须重跑，不能跨主机或工具链复用。"""
    first_probes = ProbeSet()
    previous = _preflight().run_preflight(
        _selection("acceptance.driver-guards"),
        _context(tmp_path, first_probes, identity="host-a"),
    )
    second_probes = ProbeSet()
    _preflight().run_preflight(
        _selection("acceptance.driver-guards"),
        _context(tmp_path, second_probes, identity="host-b"),
        previous=previous,
    )

    assert "python" in second_probes.calls


def test_probe_timeout_returns_blocking_without_waiting_for_slow_adapter(tmp_path: Path) -> None:
    """探针超过策略超时后主流程必须及时返回阻塞，慢线程不能拖住命令退出。"""
    probes = ProbeSet()
    context = _context(tmp_path, probes)

    def slow_probe(_name, _context):
        """模拟无法及时返回的外部探针。"""
        time.sleep(0.5)
        return {"status": "passed", "blocking": False, "details": {}}

    context = replace(
        context,
        adapters=MappingProxyType(
            {
                **dict(context.adapters),
                "preflight_probe": slow_probe,
                "preflight_timeout_seconds": 0.01,
            }
        ),
    )
    started = time.perf_counter()
    report = _preflight().run_preflight(_selection("acceptance.driver-guards"), context)
    elapsed = time.perf_counter() - started

    assert elapsed < 0.2
    assert report.blocking_failures == ("python", "git", "evidence_directory", "resources")
    assert all(check.details["reason"] == "probe_timeout" for check in report.checks)

