"""验收流程 v2 的固定动作构造与安全执行。

动作只能来自已加载策略，参数按 handler 的固定结构转换为 argv 数组。执行器始终
使用 ``shell=False``，对共享资源串行加锁，并在写入日志和命令结果前替换密钥值。
退出码为零后仍要检查策略声明的必需产物，不能仅凭进程成功生成通过证据。
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from tests.acceptance.models import ActionPolicy, CommandResult, ExecutionError, RuntimeContext


_MODULE_PATTERN = re.compile(r"^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*$")
_RESOURCE_LOCKS: dict[str, threading.Lock] = {}
_RESOURCE_GUARD = threading.Lock()


def _utc_now() -> str:
    """返回带时区的 UTC 时间，确保跨机器证据可以排序。"""
    return datetime.now(timezone.utc).isoformat()


def _require_mapping(parameters: Mapping[str, Any], required: set[str], allowed: set[str], label: str) -> None:
    """校验 handler 参数字段，拒绝拼写错误或未经审核的扩展字段。"""
    missing = required - set(parameters)
    extra = set(parameters) - allowed
    if missing:
        raise ExecutionError(f"{label} 缺少参数: {','.join(sorted(missing))}")
    if extra:
        raise ExecutionError(f"{label} 包含未知参数: {','.join(sorted(extra))}")


def _string_sequence(value: Any, field_name: str) -> tuple[str, ...]:
    """把受信 YAML 序列规范化为字符串 tuple，禁止嵌套对象进入 argv。"""
    if not isinstance(value, (tuple, list)):
        raise ExecutionError(f"{field_name} 必须是字符串数组")
    if any(not isinstance(item, str) or not item for item in value):
        raise ExecutionError(f"{field_name} 只能包含非空字符串")
    return tuple(value)


def _repository_root(action: ActionPolicy, context: RuntimeContext) -> Path:
    """取得动作所属仓库根；缺失仓库映射时拒绝猜测当前工作目录。"""
    root = context.repository_roots.get(action.repository)
    if root is None:
        raise ExecutionError(f"动作仓库未解析: {action.repository}")
    return Path(root).resolve()


def _safe_workdir(root: Path, raw: str | None) -> Path:
    """解析策略工作目录，并确保它没有逃出对应仓库根。"""
    if raw is None:
        return root
    if not isinstance(raw, str) or not raw:
        raise ExecutionError("workdir 必须是非空相对路径")
    candidate = (root / raw.replace("\\", "/")).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise ExecutionError("workdir 逃出仓库根目录") from exc
    if not candidate.is_dir():
        raise ExecutionError(f"workdir 不存在: {raw}")
    return candidate


def _build_python_module(action: ActionPolicy, root: Path) -> tuple[tuple[str, ...], Path]:
    """构造 ``python -m`` 参数；模块名只允许点分标识符。"""
    parameters = action.parameters
    _require_mapping(parameters, {"module", "arguments"}, {"module", "arguments"}, action.action_id)
    module = parameters["module"]
    if not isinstance(module, str) or not _MODULE_PATTERN.fullmatch(module):
        raise ExecutionError(f"{action.action_id}.module 非法")
    arguments = _string_sequence(parameters["arguments"], f"{action.action_id}.arguments")
    return (sys.executable, "-m", module, *arguments), root


def _build_pytest(action: ActionPolicy, root: Path, context: RuntimeContext) -> tuple[tuple[str, ...], Path]:
    """构造 pytest 动作，并把临时目录及 JUnit 固定到当前证据目录。"""
    parameters = action.parameters
    _require_mapping(parameters, {"test_paths"}, {"test_paths"}, action.action_id)
    test_paths = _string_sequence(parameters["test_paths"], f"{action.action_id}.test_paths")
    basetemp = context.evidence_root / "artifacts" / action.action_id / "pytest-temp"
    junit = context.evidence_root / "artifacts" / action.action_id / "junit.xml"
    basetemp.parent.mkdir(parents=True, exist_ok=True)
    return (
        sys.executable,
        "-m",
        "pytest",
        *test_paths,
        "-q",
        "-ra",
        f"--basetemp={basetemp}",
        f"--junitxml={junit}",
    ), root


def _build_maven(action: ActionPolicy, root: Path, *, package: bool) -> tuple[tuple[str, ...], Path]:
    """构造 Maven 测试或打包动作，优先使用仓库内 wrapper。"""
    parameters = action.parameters
    if package:
        _require_mapping(parameters, {"workdir", "skip_tests"}, {"workdir", "skip_tests"}, action.action_id)
    else:
        _require_mapping(parameters, {"workdir", "tests"}, {"workdir", "tests"}, action.action_id)
    cwd = _safe_workdir(root, parameters["workdir"])
    wrapper = cwd / "mvnw.cmd"
    executable = str(wrapper) if wrapper.is_file() else "mvn"
    if package:
        if not isinstance(parameters["skip_tests"], bool):
            raise ExecutionError(f"{action.action_id}.skip_tests 必须是布尔值")
        argv = [executable]
        if parameters["skip_tests"]:
            argv.append("-DskipTests")
        argv.append("package")
    else:
        tests = _string_sequence(parameters["tests"], f"{action.action_id}.tests")
        argv = [executable]
        if tests:
            argv.append(f"-Dtest={','.join(tests)}")
        argv.append("test")
    return tuple(argv), cwd


def _build_gradle(action: ActionPolicy, root: Path) -> tuple[tuple[str, ...], Path]:
    """构造 Gradle 参数，任务名作为独立参数传递。"""
    parameters = action.parameters
    _require_mapping(parameters, {"workdir", "tasks"}, {"workdir", "tasks"}, action.action_id)
    cwd = _safe_workdir(root, parameters["workdir"])
    tasks = _string_sequence(parameters["tasks"], f"{action.action_id}.tasks")
    wrapper = cwd / "gradlew.bat"
    executable = str(wrapper) if wrapper.is_file() else "gradle"
    return (executable, *tasks), cwd


def _build_maestro(action: ActionPolicy, root: Path) -> tuple[tuple[str, ...], Path]:
    """构造 Maestro 流程命令；流程路径必须位于声明工作目录内。"""
    parameters = action.parameters
    _require_mapping(parameters, {"workdir", "flow"}, {"workdir", "flow"}, action.action_id)
    cwd = _safe_workdir(root, parameters["workdir"])
    flow = parameters["flow"]
    if not isinstance(flow, str) or not flow:
        raise ExecutionError(f"{action.action_id}.flow 必须是非空相对路径")
    flow_path = (cwd / flow.replace("\\", "/")).resolve()
    try:
        relative_flow = flow_path.relative_to(cwd)
    except ValueError as exc:
        raise ExecutionError(f"{action.action_id}.flow 逃出工作目录") from exc
    return ("maestro", "test", relative_flow.as_posix()), cwd


def _build_internal(action: ActionPolicy, root: Path) -> tuple[tuple[str, ...], Path]:
    """把有限内部检查映射为固定 Git 参数，不接受任务提供的命令。"""
    parameters = action.parameters
    _require_mapping(parameters, {"check"}, {"check"}, action.action_id)
    if parameters["check"] != "documentation_diff":
        raise ExecutionError(f"{action.action_id}.check 未注册")
    return ("git", "diff", "--check"), root


def build_argv(action: ActionPolicy, context: RuntimeContext) -> tuple[tuple[str, ...], Path]:
    """按已注册 handler 构造 argv 和工作目录，不执行任何进程。"""
    root = _repository_root(action, context)
    if action.handler == "python_module":
        return _build_python_module(action, root)
    if action.handler == "pytest_files":
        return _build_pytest(action, root, context)
    if action.handler == "maven_tests":
        return _build_maven(action, root, package=False)
    if action.handler == "maven_package":
        return _build_maven(action, root, package=True)
    if action.handler == "gradle_tasks":
        return _build_gradle(action, root)
    if action.handler == "maestro_flow":
        return _build_maestro(action, root)
    if action.handler == "internal_check":
        return _build_internal(action, root)
    raise ExecutionError(f"未注册 handler: {action.handler}")


def _is_secret_name(name: str) -> bool:
    """只按环境变量名识别密钥，不读取或记录未声明环境变量清单。"""
    upper = name.upper()
    return any(marker in upper for marker in ("PASSWORD", "SECRET", "TOKEN", "API_KEY", "JWT"))


def _secret_values(environ: Mapping[str, str]) -> tuple[str, ...]:
    """收集当前上下文中需要替换的非空密钥值，按长度降序避免部分覆盖。"""
    values = {
        value
        for name, value in environ.items()
        if _is_secret_name(name) and isinstance(value, str) and value
    }
    return tuple(sorted(values, key=len, reverse=True))


def redact_text(text: str, secret_values: Sequence[str]) -> str:
    """将所有已知密钥值替换为固定标记；空值不会参与替换。"""
    redacted = text
    for value in secret_values:
        redacted = redacted.replace(value, "[REDACTED]")
    return redacted


def _resource_lock(name: str) -> threading.Lock:
    """按资源名复用进程内互斥锁，避免模拟器、端口或构建目录相互干扰。"""
    with _RESOURCE_GUARD:
        return _RESOURCE_LOCKS.setdefault(name, threading.Lock())


def _validate_artifacts(action: ActionPolicy, evidence_root: Path) -> bool:
    """确认所有必需产物存在且位于本任务证据根内。"""
    root = evidence_root.resolve()
    for relative in action.required_artifacts:
        target = (root / relative.replace("\\", "/")).resolve()
        try:
            target.relative_to(root)
        except ValueError as exc:
            raise ExecutionError(f"{action.action_id}.required_artifacts 逃出证据目录") from exc
        if not target.is_file():
            return False
    return True


def run_registered_action(action: ActionPolicy, context: RuntimeContext) -> CommandResult:
    """执行一个与策略完全一致的动作并返回脱敏结构化结果。

    副作用仅限于启动注册命令、写当前证据目录和创建 pytest 临时目录。
    超时及非零退出被返回为失败结果；配置或注册表不一致抛出 `ExecutionError`。
    """
    registered = context.policy.actions.get(action.action_id)
    if registered is None or registered != action:
        raise ExecutionError(f"动作与受信注册表不一致: {action.action_id}")
    argv, cwd = build_argv(action, context)
    context.evidence_root.mkdir(parents=True, exist_ok=True)
    log_dir = context.evidence_root / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"{action.action_id}.log"

    # 只把显式运行上下文覆盖到当前进程环境；密钥值只用于脱敏，不写入记录。
    environment = os.environ.copy()
    environment.update(context.environ)
    environment["PYTHONUTF8"] = "1"
    # 业务驱动只能把产物写入当前候选的证据目录；由执行器覆盖这些字段，避免调用方
    # 借外部环境把结果登记到其他动作或其他候选，后续验收驱动可据此构造稳定路径。
    environment["ACCEPTANCE_EVIDENCE_ROOT"] = str(context.evidence_root.resolve())
    environment["ACCEPTANCE_ACTION_ID"] = action.action_id
    environment["ACCEPTANCE_CANDIDATE_ID"] = context.candidate_id
    secrets = _secret_values(context.environ)
    started_at = _utc_now()
    timed_out = False
    failure_code: str | None = None
    output = ""
    exit_code = 1

    runner: Callable[..., Any] = context.adapters.get("subprocess_run", subprocess.run)
    try:
        # 按排序后的资源名加锁，固定顺序可避免两个动作交叉获取资源时死锁。
        with ExitStack() as stack:
            for resource in sorted(set(action.resources)):
                stack.enter_context(_resource_lock(resource))
            completed = runner(
                argv,
                cwd=str(cwd),
                env=environment,
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                timeout=action.timeout_seconds,
                shell=False,
                check=False,
            )
        exit_code = int(completed.returncode)
        stdout = completed.stdout or ""
        stderr = completed.stderr or ""
        output = stdout + ("\n" if stdout and not stdout.endswith("\n") else "") + stderr
        if output and not output.endswith("\n"):
            output += "\n"
        if exit_code != 0:
            failure_code = "command_failed"
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        exit_code = 124
        failure_code = "timeout"
        stdout = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        output = stdout + stderr

    log_path.write_text(redact_text(output, secrets), encoding="utf-8")
    verified = exit_code == 0 and not timed_out
    if verified and not _validate_artifacts(action, context.evidence_root):
        verified = False
        failure_code = "required_artifact_missing"

    redacted_argv = tuple(redact_text(value, secrets) for value in argv)
    return CommandResult(
        action_id=action.action_id,
        argv=redacted_argv,
        cwd=str(cwd),
        started_at=started_at,
        finished_at=_utc_now(),
        exit_code=exit_code,
        stdout_path=str(log_path),
        timed_out=timed_out,
        verified=verified,
        failure_code=failure_code,
    )
