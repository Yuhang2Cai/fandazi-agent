"""验收流程 v2 的依赖感知环境预检。

运行器先从已选动作收集前置项，再逐项调用可注入探针。单元测试通过适配器隔离真实
环境；生产路径使用本模块的只读探针。静态工具结果仅在同一候选且环境身份一致时复用，
模型、数据库、端口和设备等动态状态每轮重做。输出只保留安全元数据，不保存凭证正文。
"""

from __future__ import annotations

import hashlib
import os
import platform
import queue
import shutil
import subprocess
import sys
import threading
import uuid
from pathlib import Path
from types import MappingProxyType
from typing import Any, Callable, Mapping
from urllib.parse import urlsplit

from tests.acceptance.fingerprint import canonical_sha256, freeze_component
from tests.acceptance.models import (
    ManifestError,
    PreflightCheck,
    PreflightReport,
    RuntimeContext,
    SelectionResult,
)


_ALLOWED_STATUSES = frozenset({"passed", "disclosed", "failed"})
_DYNAMIC_CHECKS = frozenset(
    {"model_service", "mysql", "ports", "android_device", "agent_service", "spring_service"}
)
_COMMANDS = MappingProxyType(
    {
        "git": ("git", "--version"),
        "java": ("java", "-version"),
        "maven": ("mvn", "--version"),
        "gradle": ("gradle", "--version"),
        "adb": ("adb", "version"),
        "maestro": ("maestro", "--version"),
    }
)
_SENSITIVE_FRAGMENTS = ("password", "secret", "token", "api_key", "apikey", "credential")


def collect_preflight_names(
    selection: SelectionResult,
    context: RuntimeContext,
) -> tuple[str, ...]:
    """按已选动作顺序收集前置并去重，未知动作直接拒绝。

    参数：选择结果和包含受信策略的运行上下文。
    返回：首次出现顺序稳定的探针名称。
    """
    names: list[str] = []
    for action_id in selection.selected_actions:
        action = context.policy.actions.get(action_id)
        if action is None:
            raise ManifestError(f"预检选择包含未知动作: {action_id}")
        for name in action.preflight:
            if name not in names:
                names.append(name)
    return tuple(names)


def _environment_identity(context: RuntimeContext) -> str:
    """计算不含密钥的静态环境身份，用于约束同候选预检复用。"""
    supplied = context.adapters.get("environment_identity_values", {})
    if not isinstance(supplied, Mapping):
        raise ManifestError("environment_identity_values 必须是对象")
    values = {
        "platform": platform.platform(),
        "python_executable": str(Path(sys.executable).resolve()),
        "repository_roots": {
            name: str(path.resolve()) for name, path in sorted(context.repository_roots.items())
        },
        "declared": supplied,
    }
    return canonical_sha256(values)


def _safe_error(exc: BaseException) -> Mapping[str, Any]:
    """只记录异常类型，不把可能含连接串或密钥的异常正文写入证据。"""
    return MappingProxyType({"reason": "probe_exception", "error_type": type(exc).__name__})


def _secret_values(context: RuntimeContext) -> tuple[str, ...]:
    """从敏感变量名识别需脱敏的非空值，输出中不保存变量值。"""
    values: list[str] = []
    for name, value in context.environ.items():
        lowered = name.lower()
        if value and any(fragment in lowered for fragment in _SENSITIVE_FRAGMENTS):
            values.append(str(value))
    return tuple(sorted(set(values), key=len, reverse=True))


def _sanitize_scalar(value: Any, secrets: tuple[str, ...]) -> Any:
    """脱敏字符串中的已知凭证；其他 JSON 标量保持原类型。"""
    if isinstance(value, Path):
        value = str(value)
    if isinstance(value, str):
        sanitized = value
        for secret in secrets:
            sanitized = sanitized.replace(secret, "[REDACTED]")
        return sanitized
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)


def _sanitize_details(name: str, details: Any, context: RuntimeContext) -> Mapping[str, Any]:
    """递归清理探针详情；私有配置采用严格字段白名单。"""
    if not isinstance(details, Mapping):
        raise ManifestError(f"预检 {name} 的 details 必须是对象")
    if name == "private_config":
        allowed = {key: details[key] for key in ("path", "exists", "readable") if key in details}
        return freeze_component(allowed)

    secrets = _secret_values(context)

    def sanitize(value: Any) -> Any:
        """递归保留安全字段和 JSON 类型，同时移除敏感键及已知凭证值。"""
        if isinstance(value, Mapping):
            result: dict[str, Any] = {}
            for key, item in value.items():
                text_key = str(key)
                lowered = text_key.lower()
                if any(fragment in lowered for fragment in _SENSITIVE_FRAGMENTS):
                    result[text_key] = "[REDACTED]"
                else:
                    result[text_key] = sanitize(item)
            return result
        if isinstance(value, (tuple, list)):
            return [sanitize(item) for item in value]
        return _sanitize_scalar(value, secrets)

    return freeze_component(sanitize(details))


def _command_probe(name: str, _context: RuntimeContext) -> Mapping[str, Any]:
    """运行固定版本命令并记录解析后的首行和可执行路径。"""
    argv = _COMMANDS[name]
    executable = shutil.which(argv[0])
    # Maven/Gradle 项目优先使用仓库 wrapper，避免把未安装全局命令误报为环境失败。
    if not executable and name in {"maven", "gradle"}:
        wrapper_name = "mvnw.cmd" if name == "maven" else "gradlew.bat"
        for root in _context.repository_roots.values():
            matches = sorted(Path(root).glob(f"*/{wrapper_name}"))
            if matches:
                executable = str(matches[0].resolve())
                break
    if not executable:
        return {"status": "failed", "blocking": True, "details": {"reason": "not_found"}}
    argv = (executable, *argv[1:])
    completed = subprocess.run(
        argv,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
        check=False,
        shell=False,
    )
    output = (completed.stdout or completed.stderr).strip().splitlines()
    return {
        "status": "passed" if completed.returncode == 0 else "failed",
        "blocking": completed.returncode != 0,
        "details": {
            "executable": executable,
            "version_line": output[0] if output else "",
            "exit_code": completed.returncode,
        },
    }


def _python_probe(context: RuntimeContext) -> Mapping[str, Any]:
    """检查解释器、UTF-8 模式和声明依赖导入，避免编码或缺包在长流程中途暴露。"""
    utf8_enabled = bool(sys.flags.utf8_mode) or context.environ.get("PYTHONUTF8") == "1"
    imports = context.adapters.get("required_imports", ("yaml", "jsonschema"))
    missing: list[str] = []
    for module_name in imports:
        try:
            __import__(str(module_name))
        except (ImportError, ModuleNotFoundError):
            missing.append(str(module_name))
    blocking = not utf8_enabled or bool(missing)
    return {
        "status": "failed" if blocking else "passed",
        "blocking": blocking,
        "details": {
            "executable": str(Path(sys.executable).resolve()),
            "version": platform.python_version(),
            "utf8_mode": utf8_enabled,
            "missing_imports": missing,
        },
    }


def _evidence_directory_probe(context: RuntimeContext) -> Mapping[str, Any]:
    """在证据目录执行一次创建、写入和删除，证明本轮可原子落盘。"""
    path = context.evidence_root.resolve()
    marker = path / f".preflight-{uuid.uuid4().hex}.tmp"
    try:
        path.mkdir(parents=True, exist_ok=True)
        marker.write_text("ok\n", encoding="utf-8")
        marker.unlink()
    except OSError as exc:
        return {"status": "failed", "blocking": True, "details": _safe_error(exc)}
    return {
        "status": "passed",
        "blocking": False,
        "details": {"path": str(path), "writable": True},
    }


def _resource_probe(context: RuntimeContext) -> Mapping[str, Any]:
    """读取 CPU、内存和磁盘；低内存只披露，非法读数或已观察 OOM 才阻塞。"""
    try:
        import psutil

        memory = psutil.virtual_memory()
        disk = shutil.disk_usage(context.evidence_root.parent)
        details = {
            "cpu_count": os.cpu_count(),
            "total_bytes": int(memory.total),
            "available_bytes": int(memory.available),
            "disk_total_bytes": int(disk.total),
            "disk_free_bytes": int(disk.free),
            "oom_observed": bool(context.adapters.get("oom_observed", False)),
        }
    except (ImportError, OSError, ValueError) as exc:
        return {"status": "failed", "blocking": True, "details": _safe_error(exc)}

    valid = (
        isinstance(details["cpu_count"], int)
        and details["cpu_count"] > 0
        and details["total_bytes"] > 0
        and 0 <= details["available_bytes"] <= details["total_bytes"]
        and details["disk_total_bytes"] > 0
        and 0 <= details["disk_free_bytes"] <= details["disk_total_bytes"]
    )
    if not valid:
        return {
            "status": "failed",
            "blocking": True,
            "details": {**details, "reason": "invalid_resource_reading"},
        }
    if details["oom_observed"]:
        return {
            "status": "failed",
            "blocking": True,
            "details": {**details, "reason": "oom_observed"},
        }
    # 十分之一只决定报告使用 disclosed 标签，不构成执行门槛，也不要求固定空闲 GiB。
    low_memory = details["available_bytes"] < details["total_bytes"] // 10
    return {
        "status": "disclosed" if low_memory else "passed",
        "blocking": False,
        "details": {**details, "low_memory_disclosed": low_memory},
    }


def _private_config_probe(context: RuntimeContext) -> Mapping[str, Any]:
    """只检查私有配置文件存在和可读，不打开文件也不返回正文。"""
    root = next(iter(context.repository_roots.values()))
    path = Path(context.environ.get("ACCEPTANCE_PRIVATE_CONFIG", root / ".env")).resolve()
    exists = path.is_file()
    readable = exists and os.access(path, os.R_OK)
    return {
        "status": "passed" if readable else "failed",
        "blocking": not readable,
        "details": {"path": str(path), "exists": exists, "readable": readable},
    }


def _model_probe(context: RuntimeContext) -> Mapping[str, Any]:
    """向正式决策模型发送一个最小 choice 合成探针，不记录提示词或返回正文。"""
    try:
        from node.base_node import decisionNode

        model = str(context.environ.get("DECISION_MODEL", "decision-model-preview"))
        response = decisionNode.client.system_one(
            model=model,
            state="acceptance-preflight",
            questions={
                "health": {
                    "type": "choice",
                    "instructions": "选择 ok。",
                    "criteria": {"ok": "服务可用"},
                }
            },
        )
        choice = str(response.choices["health"].choice)
        if choice != "ok":
            return {
                "status": "failed",
                "blocking": True,
                "details": {"reason": "unexpected_choice", "model": model},
            }
        receipt = getattr(response, "id", None) or hashlib.sha256(
            f"{model}:{choice}".encode("utf-8")
        ).hexdigest()[:16]
        return {
            "status": "passed",
            "blocking": False,
            "details": {"model": model, "synthesis_id": str(receipt)},
        }
    except Exception as exc:  # 外部 SDK 异常收敛成安全结构，但不吞掉进程级中断。
        return {"status": "failed", "blocking": True, "details": _safe_error(exc)}


def _mysql_probe(context: RuntimeContext) -> Mapping[str, Any]:
    """执行 MySQL 只读版本和 Schema 查询，连接凭证不进入返回结构。"""
    try:
        import pymysql

        raw_url = context.environ.get("DB_URL", "")
        normalized = raw_url.removeprefix("jdbc:")
        parsed = urlsplit(normalized)
        database = parsed.path.lstrip("/")
        username = context.environ.get("DB_USERNAME", "")
        password = context.environ.get("DB_PASSWORD", "")
        if parsed.scheme != "mysql" or not parsed.hostname or not database or not username:
            raise ValueError("数据库连接配置不完整")
        connection = pymysql.connect(
            host=parsed.hostname,
            port=parsed.port or 3306,
            user=username,
            password=password,
            database=database,
            connect_timeout=8,
            read_timeout=8,
            write_timeout=8,
            autocommit=True,
        )
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT VERSION(), DATABASE()")
                version, actual_database = cursor.fetchone()
                cursor.execute(
                    "SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE "
                    "FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=%s "
                    "ORDER BY TABLE_NAME, ORDINAL_POSITION",
                    (database,),
                )
                schema_rows = cursor.fetchall()
        finally:
            connection.close()
        schema_sha256 = canonical_sha256(schema_rows)
        return {
            "status": "passed",
            "blocking": False,
            "details": {
                "database": str(actual_database),
                "version": str(version),
                "schema_sha256": schema_sha256,
                "read_only_query": True,
            },
        }
    except Exception as exc:  # 驱动和网络错误只公开类型，避免连接信息泄漏。
        return {"status": "failed", "blocking": True, "details": _safe_error(exc)}


def _ports_probe(context: RuntimeContext) -> Mapping[str, Any]:
    """检查声明端口并报告监听进程；不结束任何进程。"""
    raw_ports = context.environ.get("ACCEPTANCE_PORTS", "")
    try:
        ports = tuple(sorted({int(item.strip()) for item in raw_ports.split(",") if item.strip()}))
        if any(port < 1 or port > 65535 for port in ports):
            raise ValueError("端口越界")
    except ValueError as exc:
        return {"status": "failed", "blocking": True, "details": _safe_error(exc)}
    if not ports:
        return {
            "status": "failed",
            "blocking": True,
            "details": {"reason": "ports_not_declared"},
        }

    conflicts: list[dict[str, Any]] = []
    try:
        import psutil

        for connection in psutil.net_connections(kind="tcp"):
            if connection.status != "LISTEN" or not connection.laddr:
                continue
            port = int(connection.laddr.port)
            if port not in ports:
                continue
            name = "unknown"
            if connection.pid:
                try:
                    name = psutil.Process(connection.pid).name()
                except (psutil.Error, OSError):
                    pass
            conflicts.append({"port": port, "pid": connection.pid, "name": name})
    except (ImportError, OSError, ValueError) as exc:
        return {"status": "failed", "blocking": True, "details": _safe_error(exc)}
    return {
        "status": "failed" if conflicts else "passed",
        "blocking": bool(conflicts),
        "details": {"checked_ports": ports, "conflicts": conflicts},
    }


def _android_device_probe(context: RuntimeContext) -> Mapping[str, Any]:
    """读取已授权 Android 设备、目标包和 APK 摘要，不安装或修改应用。"""
    executable = shutil.which("adb")
    if not executable:
        return {"status": "failed", "blocking": True, "details": {"reason": "adb_not_found"}}
    package = context.environ.get("ACCEPTANCE_ANDROID_PACKAGE", "")
    apk_path = Path(context.environ.get("ACCEPTANCE_APK", ""))
    if not package or not apk_path.is_file():
        return {
            "status": "failed",
            "blocking": True,
            "details": {"reason": "android_inputs_missing", "package_declared": bool(package)},
        }
    try:
        devices = subprocess.run(
            [executable, "devices"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            check=False,
            shell=False,
        )
        rows = [line.split("\t", 1) for line in devices.stdout.splitlines()[1:] if "\t" in line]
        ready = [serial for serial, state in rows if state == "device"]
        if devices.returncode != 0 or not ready:
            return {
                "status": "failed",
                "blocking": True,
                "details": {"reason": "no_authorized_device", "device_count": len(ready)},
            }
        serial = ready[0]
        size = subprocess.run(
            [executable, "-s", serial, "shell", "wm", "size"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            check=False,
            shell=False,
        )
        package_info = subprocess.run(
            [executable, "-s", serial, "shell", "dumpsys", "package", package],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            check=False,
            shell=False,
        )
        installed = package_info.returncode == 0 and f"Package [{package}]" in package_info.stdout
        passed = size.returncode == 0 and installed
        return {
            "status": "passed" if passed else "failed",
            "blocking": not passed,
            "details": {
                "serial": serial,
                "authorized": True,
                "display": size.stdout.strip(),
                "package": package,
                "package_installed": installed,
                "apk_sha256": hashlib.sha256(apk_path.read_bytes()).hexdigest(),
            },
        }
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"status": "failed", "blocking": True, "details": _safe_error(exc)}


def _service_probe(name: str, context: RuntimeContext) -> Mapping[str, Any]:
    """对声明的本地服务执行 HTTP 健康检查，只保留状态码和目标名称。"""
    import httpx

    env_name = f"ACCEPTANCE_{name.upper()}_HEALTH_URL"
    url = context.environ.get(env_name, "")
    if not url:
        return {"status": "failed", "blocking": True, "details": {"reason": "url_missing"}}
    try:
        # 显式关闭代理继承，确保本地健康检查不会被系统代理改写目标。
        with httpx.Client(timeout=8, trust_env=False) as client:
            response = client.get(url)
        passed = 200 <= response.status_code < 300
        return {
            "status": "passed" if passed else "failed",
            "blocking": not passed,
            "details": {"service": name, "status_code": response.status_code},
        }
    except httpx.HTTPError as exc:
        return {"status": "failed", "blocking": True, "details": _safe_error(exc)}


def _default_probe(name: str, context: RuntimeContext) -> Mapping[str, Any]:
    """分派生产只读探针；未知名称不能静默当作通过。"""
    if name in _COMMANDS:
        return _command_probe(name, context)
    if name == "python":
        return _python_probe(context)
    if name == "evidence_directory":
        return _evidence_directory_probe(context)
    if name == "resources":
        return _resource_probe(context)
    if name == "private_config":
        return _private_config_probe(context)
    if name == "model_service":
        return _model_probe(context)
    if name == "mysql":
        return _mysql_probe(context)
    if name == "ports":
        return _ports_probe(context)
    if name == "android_device":
        return _android_device_probe(context)
    if name in {"agent_service", "spring_service"}:
        return _service_probe(name, context)
    return {
        "status": "failed",
        "blocking": True,
        "details": {"reason": "unknown_preflight_probe"},
    }


def _invoke_probe(
    probe: Callable[[str, RuntimeContext], Mapping[str, Any]],
    name: str,
    context: RuntimeContext,
) -> PreflightCheck:
    """在策略超时内调用探针，并验证、脱敏其结构化返回。"""
    timeout = float(context.adapters.get("preflight_timeout_seconds", 30))
    outcome: queue.Queue[tuple[str, Any]] = queue.Queue(maxsize=1)

    def call_probe() -> None:
        """在守护线程中调用探针，把返回或异常传回主线程。"""
        try:
            outcome.put(("result", probe(name, context)))
        except BaseException as exc:
            outcome.put(("error", exc))

    # Python 不能安全终止任意线程；守护线程可保证超时探针不阻止 CLI 退出。
    worker = threading.Thread(target=call_probe, name=f"preflight-{name}", daemon=True)
    worker.start()
    worker.join(timeout)
    if worker.is_alive():
        raw = {"status": "failed", "blocking": True, "details": {"reason": "probe_timeout"}}
    else:
        kind, value = outcome.get_nowait()
        raw = (
            value
            if kind == "result"
            else {"status": "failed", "blocking": True, "details": _safe_error(value)}
        )

    if not isinstance(raw, Mapping):
        raise ManifestError(f"预检 {name} 返回值必须是对象")
    status = str(raw.get("status", ""))
    blocking = raw.get("blocking")
    if status not in _ALLOWED_STATUSES or type(blocking) is not bool:
        raise ManifestError(f"预检 {name} 返回非法 status/blocking")
    if status == "failed" and not blocking:
        raise ManifestError(f"预检 {name} 失败时必须阻塞")
    if status != "failed" and blocking:
        raise ManifestError(f"预检 {name} 非失败状态不能阻塞")
    details = _sanitize_details(name, raw.get("details", {}), context)
    return PreflightCheck(name=name, status=status, blocking=blocking, details=details)


def _reused_check(check: PreflightCheck) -> PreflightCheck:
    """复制安全的静态检查并显式标记来源为同环境复用。"""
    details = dict(check.details)
    details["reused"] = True
    return PreflightCheck(
        name=check.name,
        status=check.status,
        blocking=check.blocking,
        details=freeze_component(details),
    )


def run_preflight(
    selection: SelectionResult,
    context: RuntimeContext,
    *,
    previous: PreflightReport | None = None,
) -> PreflightReport:
    """运行已选动作所需预检并返回结构化报告。

    同候选、同静态环境身份且旧检查非阻塞时可复用静态项。动态项每次执行；低内存
    ``disclosed`` 不进入 ``blocking_failures``，非法读数、OOM 和探针失败进入阻塞集合。
    """
    names = collect_preflight_names(selection, context)
    environment_identity = _environment_identity(context)
    previous_checks = {check.name: check for check in previous.checks} if previous else {}
    reusable_static = bool(
        previous
        and previous.candidate_id == context.candidate_id
        and previous.environment_identity == environment_identity
    )
    injected = context.adapters.get("preflight_probe")
    probe = injected if callable(injected) else _default_probe

    checks: list[PreflightCheck] = []
    for name in names:
        old = previous_checks.get(name)
        if reusable_static and name not in _DYNAMIC_CHECKS and old and not old.blocking:
            checks.append(_reused_check(old))
            continue
        checks.append(_invoke_probe(probe, name, context))

    blocking = tuple(check.name for check in checks if check.blocking)
    return PreflightReport(
        candidate_id=context.candidate_id,
        checks=tuple(checks),
        blocking_failures=blocking,
        environment_identity=environment_identity,
    )
