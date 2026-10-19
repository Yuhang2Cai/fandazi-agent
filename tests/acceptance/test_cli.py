"""验收流程 v2 CLI 编排、阶段边界和恢复测试。

测试主要使用临时清单与注入动作，不访问真实模型、数据库或设备；另以只读 Git 过滤
核对 selftest 冻结文件的新检出字节。重点证明五个子命令、固定退出码、阶段上限、依赖
自动补齐和失败恢复只重跑未通过动作。
"""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import subprocess
import uuid
from pathlib import Path
from types import MappingProxyType

import pytest
import yaml

from tests.acceptance.fingerprint import canonical_sha256, freeze_component
from tests.acceptance.models import CommandResult, EvidenceIdentity


ROOT = Path(__file__).resolve().parents[2]
CLI_PATH = ROOT / "tests" / "acceptance" / "cli.py"
POLICY_PATH = ROOT / "config" / "acceptance" / "verification-policy.yaml"
SCHEMA_PATH = ROOT / "config" / "acceptance" / "task-manifest.schema.yaml"
SELFTEST_MANIFEST_PATH = ROOT / "config" / "acceptance" / "tasks" / "acceptance-v2-selftest.yaml"


def _cli():
    """在调用阶段导入 CLI，使缺入口形成明确红测。"""
    assert CLI_PATH.is_file(), "尚未实现验收 CLI"
    return importlib.import_module("tests.acceptance.cli")


def _sha(path: Path) -> str:
    """计算临时清单所需的真实冻结文件摘要。"""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_cli_loads_non_secret_runtime_identity_config_for_direct_commands(tmp_path: Path) -> None:
    """真实 CLI 没有测试适配器时，也必须能从受信文件取得模型等非密身份。"""
    identity_path = tmp_path / "identity.json"
    identity_path.write_text(
        json.dumps(
            {
                "model": {"decision": "synthetic-decision"},
                "prompt": {"sha256": "a" * 64},
                "thresholds": {"sha256": "b" * 64},
                "database_schema": {"sha256": "c" * 64},
            }
        ),
        encoding="utf-8",
    )

    adapters = _cli()._runtime_adapters_from_environment(
        {"ACCEPTANCE_IDENTITY_CONFIG": str(identity_path)},
        {},
    )

    assert adapters["identity_values"]["model"]["decision"] == "synthetic-decision"
    assert adapters["environment_identity_values"]["identity_config_sha256"] == _sha(identity_path)


def test_cli_rejects_sensitive_key_in_runtime_identity_config(tmp_path: Path) -> None:
    """证据身份文件只能保存非密元数据，嵌套密码或令牌键必须在读取时被拒绝。"""
    identity_path = tmp_path / "identity.json"
    identity_path.write_text(
        json.dumps({"model": {"api_token": "must-not-enter-evidence"}}),
        encoding="utf-8",
    )

    with pytest.raises(Exception, match="敏感字段"):
        _cli()._runtime_adapters_from_environment(
            {"ACCEPTANCE_IDENTITY_CONFIG": str(identity_path)},
            {},
        )


def test_selftest_frozen_hashes_match_fresh_git_checkout_bytes() -> None:
    """selftest 冻结摘要必须匹配 Git 属性过滤后的候选检出字节。"""
    raw = yaml.safe_load(SELFTEST_MANIFEST_PATH.read_text(encoding="utf-8"))
    mismatches: list[str] = []
    for entries in raw["frozen_inputs"].values():
        for item in entries:
            relative = item["path"]
            # 使用索引中的候选内容，兼容最终提交前已经暂存但尚未提交的文档。
            completed = subprocess.run(
                ["git", "cat-file", "--filters", f"--path={relative}", f":{relative}"],
                cwd=ROOT,
                capture_output=True,
                check=True,
                shell=False,
            )
            actual = hashlib.sha256(completed.stdout).hexdigest()
            if actual != item["sha256"]:
                mismatches.append(relative)

    assert mismatches == []


def _manifest(tmp_path: Path, *, mandatory, requested=()) -> tuple[Path, str]:
    """创建指向当前仓库的合法清单，并返回路径与唯一任务 ID。"""
    task_id = f"cli-{uuid.uuid4().hex[:10]}"
    base = subprocess.run(
        ["git", "rev-parse", "master"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()
    spec = ROOT / "docs/superpowers/specs/2026-10-17-acceptance-workflow-v2-design.md"
    workflow = ROOT / "docs/verification/acceptance-workflow.md"
    payload = {
        "schema_version": "acceptance-v2",
        "task_id": task_id,
        "repositories": {"agent": {"root_env": "AGENT_ROOT", "base_commit": base}},
        "frozen_inputs": {
            "specifications": [{"path": spec.relative_to(ROOT).as_posix(), "sha256": _sha(spec)}],
            "plans": [{"path": workflow.relative_to(ROOT).as_posix(), "sha256": _sha(workflow)}],
            "contracts": [],
            "datasets": [],
        },
        "change_categories": [],
        "mandatory_actions": list(mandatory),
        "requested_actions": list(requested),
        "evidence_root": f".runtime/acceptance/{task_id}",
    }
    path = tmp_path / f"{task_id}.yaml"
    path.write_text(yaml.safe_dump(payload, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return path, task_id


class FakeRuntime:
    """提供确定的预检、身份和动作执行，并记录是否越过阶段边界。"""

    def __init__(self, *, fail_once=None) -> None:
        """配置最多一次动作失败，并为每次探针和动作调用建立记录。"""
        self.probes: list[str] = []
        self.actions: list[str] = []
        self.fail_once = fail_once
        self.failed = False

    def preflight(self, name, _context):
        """所有已请求探针返回通过，但调用名称会被记录。"""
        self.probes.append(name)
        return {"status": "passed", "blocking": False, "details": {"probe": name}}

    def identity(self, action, context):
        """按动作 ID 构造稳定身份，使第二次运行可判断精确复用。"""
        components = freeze_component({"action": action.action_id})
        digest = canonical_sha256({"action_id": action.action_id, "components": components})
        return EvidenceIdentity(action.action_id, context.candidate_id, digest, components)

    def run(self, action, context):
        """按配置让一个动作首次失败，其余动作返回已验证成功。"""
        self.actions.append(action.action_id)
        should_fail = action.action_id == self.fail_once and not self.failed
        if should_fail:
            self.failed = True
        code = 1 if should_fail else 0
        return CommandResult(
            action_id=action.action_id,
            argv=("fake", action.action_id),
            cwd=str(ROOT),
            started_at="2026-10-17T00:00:00+00:00",
            finished_at="2026-10-17T00:00:01+00:00",
            exit_code=code,
            stdout_path=str(context.evidence_root / "logs" / f"{action.action_id}.log"),
            timed_out=False,
            verified=code == 0,
            failure_code=None if code == 0 else "nonzero_exit",
        )

    def adapters(self):
        """返回 CLI 支持的测试适配器集合。"""
        return {
            "preflight_probe": self.preflight,
            "identity_builder": self.identity,
            "action_runner": self.run,
            "git_changes": lambda *_args, **_kwargs: (),
            "environment_identity_values": {"test": "cli"},
        }


def _invoke(arguments, manifest: Path, runtime: FakeRuntime):
    """统一传入策略、Schema、仓库根和测试适配器。"""
    return _cli().invoke(
        [*arguments, str(manifest), "--policy", str(POLICY_PATH), "--schema", str(SCHEMA_PATH)],
        environ={**os.environ, "AGENT_ROOT": str(ROOT), "PYTHONUTF8": "1"},
        adapters=runtime.adapters(),
    )


def test_validate_does_not_start_preflight_or_action(tmp_path: Path) -> None:
    """validate 只校验清单、摘要和仓库根，不能启动探针或动作。"""
    manifest, _ = _manifest(tmp_path, mandatory=("acceptance.driver-guards",))
    runtime = FakeRuntime()

    result = _invoke(["validate"], manifest, runtime)

    assert result.exit_code == 0
    assert runtime.probes == []
    assert runtime.actions == []


def test_select_does_not_access_services(tmp_path: Path) -> None:
    """select 只读取差异和策略，不能预先访问模型、数据库或设备。"""
    manifest, _ = _manifest(tmp_path, mandatory=("acceptance.driver-guards",))
    runtime = FakeRuntime()

    result = _invoke(["select", "--candidate", "HEAD"], manifest, runtime)

    assert result.exit_code == 0
    assert result.summary["selected_actions"] == ["acceptance.driver-guards"]
    assert runtime.probes == []
    assert runtime.actions == []


def test_run_through_v4_never_executes_v5(tmp_path: Path) -> None:
    """阶段上限必须在预检和身份计算前排除 V5 动作。"""
    manifest, _ = _manifest(
        tmp_path,
        mandatory=("acceptance.combination",),
        requested=("live.intent13",),
    )
    runtime = FakeRuntime()

    result = _invoke(["run", "--through", "V4"], manifest, runtime)

    assert result.exit_code == 0
    assert "live.intent13" not in runtime.actions
    assert "model_service" not in runtime.probes
    assert result.summary["executed_stages"] == ["V2", "V3", "V4"]


def test_run_actions_adds_dependencies_and_rejects_unselected(tmp_path: Path) -> None:
    """动作子集自动补依赖，但未知或未选动作必须作为参数错误拒绝。"""
    manifest, _ = _manifest(tmp_path, mandatory=("acceptance.combination",))
    runtime = FakeRuntime()

    result = _invoke(["run", "--actions", "acceptance.combination"], manifest, runtime)

    assert result.exit_code == 0
    assert runtime.actions == [
        "acceptance.driver-guards",
        "acceptance.directed",
        "acceptance.combination",
    ]
    rejected = _invoke(["run", "--actions", "live.goal-recovery"], manifest, FakeRuntime())
    assert rejected.exit_code == 2


def test_failed_run_resumes_only_unpassed_action_with_same_identity(tmp_path: Path) -> None:
    """同候选恢复时复用已通过动作，只重跑失败动作并闭合首次失败。"""
    manifest, _ = _manifest(tmp_path, mandatory=("acceptance.directed",))
    first_runtime = FakeRuntime(fail_once="acceptance.directed")
    first = _invoke(["run", "--through", "V4"], manifest, first_runtime)
    assert first.exit_code == 4
    assert first_runtime.actions == ["acceptance.driver-guards", "acceptance.directed"]

    second_runtime = FakeRuntime()
    second = _invoke(["run", "--through", "V4"], manifest, second_runtime)

    assert second.exit_code == 0
    assert second_runtime.actions == ["acceptance.directed"]
    assert second.summary["reused_actions"] == ["acceptance.driver-guards"]
    evidence_root = Path(second.summary["evidence_root"])
    current_index = json.loads((evidence_root / "evidence-index.json").read_text("utf-8"))
    reused = current_index["records"]["acceptance.driver-guards"]
    assert (evidence_root / "records" / f"{reused['source_evidence_id']}.json").is_file()


def test_missing_persisted_source_forces_rerun_instead_of_broken_reuse(tmp_path: Path) -> None:
    """旧版或损坏证据没有持久来源时必须重跑，不能继续生成断链复用。"""
    manifest, _ = _manifest(tmp_path, mandatory=("acceptance.driver-guards",))
    first_runtime = FakeRuntime()
    first = _invoke(["run", "--through", "V4"], manifest, first_runtime)
    assert first.exit_code == 0
    evidence_root = Path(first.summary["evidence_root"])
    index = json.loads((evidence_root / "evidence-index.json").read_text("utf-8"))
    evidence_id = index["records"]["acceptance.driver-guards"]["evidence_id"]
    (evidence_root / "records" / f"{evidence_id}.json").unlink()

    second_runtime = FakeRuntime()
    second = _invoke(["run", "--through", "V4"], manifest, second_runtime)

    assert second.exit_code == 0
    assert second_runtime.actions == ["acceptance.driver-guards"]
    assert second.summary["reused_actions"] == []


def test_finalize_incomplete_returns_fixed_exit_code_five(tmp_path: Path) -> None:
    """没有完整证据时 finalize 必须返回 5，不能生成通过摘要。"""
    manifest, _ = _manifest(tmp_path, mandatory=("acceptance.driver-guards",))

    result = _invoke(["finalize"], manifest, FakeRuntime())

    assert result.exit_code == 5
    assert result.summary["status"] == "incomplete"


def test_finalize_rejects_index_from_old_candidate(tmp_path: Path) -> None:
    """即使记录内部一致，旧候选索引也不能证明当前 HEAD 通过。"""
    manifest, _ = _manifest(tmp_path, mandatory=("acceptance.driver-guards",))
    runtime = FakeRuntime()
    run_result = _invoke(["run", "--through", "V4"], manifest, runtime)
    assert run_result.exit_code == 0
    path = Path(run_result.summary["evidence_root"]) / "evidence-index.json"
    payload = json.loads(path.read_text("utf-8"))
    payload["candidate_id"] = "0" * 40
    payload["records"]["acceptance.driver-guards"]["candidate_id"] = "0" * 40
    path.write_text(json.dumps(payload), encoding="utf-8")

    result = _invoke(["finalize"], manifest, FakeRuntime())

    assert result.exit_code == 5
    assert result.summary["status"] == "incomplete"


def test_manifest_error_returns_two(tmp_path: Path) -> None:
    """清单或参数错误统一返回 2，并只输出安全错误类型。"""
    manifest, _ = _manifest(tmp_path, mandatory=("acceptance.driver-guards",))
    raw = yaml.safe_load(manifest.read_text("utf-8"))
    raw["mandatory_actions"] = ["unknown.command"]
    manifest.write_text(yaml.safe_dump(raw, allow_unicode=True, sort_keys=False), encoding="utf-8")

    result = _invoke(["validate"], manifest, FakeRuntime())

    assert result.exit_code == 2
    assert result.summary["status"] == "invalid"
