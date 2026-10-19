"""固定动作注册表与安全执行器测试。

测试通过注入的假 subprocess 观察参数数组、shell 标志、超时和输出脱敏，
不启动真实服务，也不执行测试样例中携带的危险文本。
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass, replace
from pathlib import Path
from types import MappingProxyType, SimpleNamespace

import pytest

from tests.acceptance.models import ExecutionError, RuntimeContext, load_policy


ROOT = Path(__file__).resolve().parents[2]
ACTIONS_PATH = ROOT / "tests" / "acceptance" / "actions.py"
POLICY_PATH = ROOT / "config" / "acceptance" / "verification-policy.yaml"


def _actions():
    """在调用阶段导入执行器，使缺模块形成清晰红测而非收集错误。"""
    assert ACTIONS_PATH.is_file(), "尚未实现安全动作执行器"
    return importlib.import_module("tests.acceptance.actions")


@dataclass
class _Completed:
    """模拟 subprocess.CompletedProcess 的最小结果。"""

    returncode: int = 0
    stdout: str = "ok"
    stderr: str = ""


class _FakeSubprocess:
    """记录执行参数并返回预设结果；任何调用都不会进入系统 shell。"""

    def __init__(self, result: _Completed | BaseException | None = None) -> None:
        """保存预设子进程结果，并初始化本测试实例的调用记录。"""
        self.result = result or _Completed()
        self.calls: list[SimpleNamespace] = []

    def __call__(self, argv, **kwargs):
        """记录参数数组和运行选项，再返回结果或抛出预设异常。"""
        self.calls.append(SimpleNamespace(argv=tuple(argv), **kwargs))
        if isinstance(self.result, BaseException):
            raise self.result
        return self.result


def _context(tmp_path: Path, action, fake: _FakeSubprocess, *, environ=None) -> RuntimeContext:
    """把一个替换后的测试动作装回只读策略，保证执行器仍核对注册来源。"""
    policy = load_policy(POLICY_PATH)
    action_map = dict(policy.actions)
    action_map[action.action_id] = action
    policy = replace(policy, actions=MappingProxyType(action_map))
    return RuntimeContext(
        manifest=SimpleNamespace(task_id="action-test"),
        policy=policy,
        repository_roots=MappingProxyType({"agent": tmp_path, "phone": tmp_path}),
        evidence_root=tmp_path / ".runtime" / "acceptance" / "action-test",
        candidate_id="candidate-a",
        environ=MappingProxyType(dict(environ or {})),
        adapters=MappingProxyType({"subprocess_run": fake}),
    )


def test_runner_never_uses_shell_and_keeps_metacharacters_literal(tmp_path: Path) -> None:
    """分号、管道和命令替换文本必须保持一个普通参数，不能形成第二条命令。"""
    actions = _actions()
    policy = load_policy(POLICY_PATH)
    text = "文本; Remove-Item C:\\unsafe | `whoami` $(hostname)"
    action = replace(
        policy.actions["live.intent13"],
        parameters=MappingProxyType({"module": "tests.safe_echo", "arguments": (text,)}),
        # 本测试只验证 argv 与 shell 边界，业务产物由分层动作自己的测试覆盖。
        required_artifacts=(),
    )
    fake = _FakeSubprocess()

    result = actions.run_registered_action(action, _context(tmp_path, action, fake))

    assert fake.calls[0].shell is False
    assert fake.calls[0].argv[-1] == text
    assert result.exit_code == 0 and result.verified is True


def test_invalid_module_and_workdir_are_rejected_before_execution(tmp_path: Path) -> None:
    """模块名和工作目录属于结构化参数，非法值不得到达 subprocess。"""
    actions = _actions()
    policy = load_policy(POLICY_PATH)
    fake = _FakeSubprocess()
    bad_module = replace(
        policy.actions["live.intent13"],
        parameters=MappingProxyType({"module": "tests.ok;whoami", "arguments": ()}),
    )
    with pytest.raises(ExecutionError, match="module"):
        actions.run_registered_action(bad_module, _context(tmp_path, bad_module, fake))

    bad_workdir = replace(
        policy.actions["android.assemble"],
        parameters=MappingProxyType({"workdir": "../outside", "tasks": (":app:test",)}),
    )
    with pytest.raises(ExecutionError, match="workdir"):
        actions.run_registered_action(bad_workdir, _context(tmp_path, bad_workdir, fake))
    assert fake.calls == []


def test_timeout_and_nonzero_exit_have_distinct_failure_codes(tmp_path: Path) -> None:
    """超时与命令非零必须区分，二者都不能产生 verified 通过证据。"""
    actions = _actions()
    policy = load_policy(POLICY_PATH)
    action = policy.actions["docs.audit"]

    import subprocess

    timeout = _FakeSubprocess(subprocess.TimeoutExpired(["git"], timeout=1))
    timeout_result = actions.run_registered_action(
        action, _context(tmp_path, action, timeout)
    )
    assert timeout_result.timed_out is True
    assert timeout_result.exit_code == 124
    assert timeout_result.failure_code == "timeout"

    failed = _FakeSubprocess(_Completed(returncode=7, stdout="", stderr="boom"))
    failed_result = actions.run_registered_action(action, _context(tmp_path, action, failed))
    assert failed_result.timed_out is False
    assert failed_result.exit_code == 7
    assert failed_result.failure_code == "command_failed"


def test_secret_values_are_redacted_from_argv_and_log(tmp_path: Path) -> None:
    """密钥值即使被外部命令回显，也只能以统一占位符进入证据。"""
    actions = _actions()
    policy = load_policy(POLICY_PATH)
    secret = "private-password-value"
    action = replace(
        policy.actions["live.intent13"],
        parameters=MappingProxyType({"module": "tests.safe_echo", "arguments": (secret,)}),
    )
    fake = _FakeSubprocess(_Completed(stdout=f"token={secret}"))
    context = _context(tmp_path, action, fake, environ={"DB_PASSWORD": secret})

    result = actions.run_registered_action(action, context)

    assert secret not in " ".join(result.argv)
    log = Path(result.stdout_path).read_text(encoding="utf-8")
    assert secret not in log
    assert log == "token=[REDACTED]\n"


def test_runner_injects_current_action_evidence_context(tmp_path: Path) -> None:
    """业务驱动必须收到本动作的证据根、动作编号和候选编号，才能生成可追溯产物。"""
    actions = _actions()
    policy = load_policy(POLICY_PATH)
    action = policy.actions["quality.context"]
    fake = _FakeSubprocess()
    context = _context(tmp_path, action, fake)

    actions.run_registered_action(action, context)

    # 这些值由受信执行器生成，任务清单和外部环境不能伪造另一个动作的证据归属。
    environment = fake.calls[0].env
    assert environment["ACCEPTANCE_EVIDENCE_ROOT"] == str(context.evidence_root.resolve())
    assert environment["ACCEPTANCE_ACTION_ID"] == "quality.context"
    assert environment["ACCEPTANCE_CANDIDATE_ID"] == "candidate-a"


def test_missing_required_artifact_turns_zero_exit_into_failure(tmp_path: Path) -> None:
    """退出码为零但必需产物缺失时仍必须失败，不能只相信命令成功。"""
    actions = _actions()
    policy = load_policy(POLICY_PATH)
    action = replace(
        policy.actions["docs.audit"],
        required_artifacts=("artifacts/report.json",),
    )
    fake = _FakeSubprocess()

    result = actions.run_registered_action(action, _context(tmp_path, action, fake))

    assert result.exit_code == 0
    assert result.verified is False
    assert result.failure_code == "required_artifact_missing"


def test_unregistered_action_object_is_rejected(tmp_path: Path) -> None:
    """调用方不能在加载策略后替换动作内容绕过受信注册表。"""
    actions = _actions()
    policy = load_policy(POLICY_PATH)
    registered = policy.actions["docs.audit"]
    injected = replace(registered, timeout_seconds=1)
    fake = _FakeSubprocess()
    context = RuntimeContext(
        manifest=SimpleNamespace(task_id="action-test"),
        policy=policy,
        repository_roots=MappingProxyType({"agent": tmp_path}),
        evidence_root=tmp_path / ".runtime" / "acceptance" / "action-test",
        candidate_id="candidate-a",
        adapters=MappingProxyType({"subprocess_run": fake}),
    )

    with pytest.raises(ExecutionError, match="注册表"):
        actions.run_registered_action(injected, context)
    assert fake.calls == []
