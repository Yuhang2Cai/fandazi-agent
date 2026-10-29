"""AG05 端到端验收清单和风险覆盖映射测试。

本文件只验证 V0 入口、统一金标、分层冻结输入和动作依赖，不执行 AG05 的模型、
数据库、Android 或性能动作，也不把动作映射建立解释为 AG05 业务验收通过。
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

from tests.acceptance.models import (
    Stage,
    load_policy,
    load_task_manifest,
    resolve_authorized_frozen_digest,
    resolve_repository_roots,
)


ROOT = Path(__file__).resolve().parents[2]


def _phone_root() -> Path:
    """从环境或 Git 公共目录解析 phone 仓库，避免固化本机绝对路径。"""
    configured = os.environ.get("PHONE_ROOT")
    if configured:
        return Path(configured).resolve()
    common = subprocess.run(
        ["git", "rev-parse", "--git-common-dir"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        shell=False,
    ).stdout.strip()
    return (Path(common).resolve().parent.parent / "phone-agent").resolve()


PHONE_ROOT = _phone_root()
POLICY_PATH = ROOT / "config" / "acceptance" / "verification-policy.yaml"
SCHEMA_PATH = ROOT / "config" / "acceptance" / "task-manifest.schema.yaml"
MANIFEST_PATH = ROOT / "config" / "acceptance" / "tasks" / "ag05-end-to-end.yaml"


def _load_ag05():
    """加载真实策略与 AG05 清单，使缺文件或摘要漂移形成 V0 失败。"""
    assert MANIFEST_PATH.is_file(), "尚未建立 AG05 验收清单"
    policy = load_policy(POLICY_PATH)
    manifest = load_task_manifest(MANIFEST_PATH, SCHEMA_PATH, policy)
    return manifest, policy


def test_ag05_repositories_pin_current_master_and_environment_roots() -> None:
    """两个仓库必须固定当前 master，并通过环境变量解析而非机器路径写入清单。"""
    manifest, _ = _load_ag05()

    assert manifest.repositories["agent"].base_commit == "9fcc395bd775587a6937923ed79e66eb19e6b12a"
    assert manifest.repositories["phone"].base_commit == "4140603204b16134ff1a62f2653808b07c00f686"
    assert manifest.repositories["agent"].root_env == "AGENT_ROOT"
    assert manifest.repositories["phone"].root_env == "PHONE_ROOT"
    roots = resolve_repository_roots(
        manifest, {"AGENT_ROOT": str(ROOT), "PHONE_ROOT": str(PHONE_ROOT)}
    )
    assert roots == {"agent": ROOT.resolve(), "phone": PHONE_ROOT.resolve()}


def test_ag05_frozen_hashes_match_fresh_git_checkout_bytes() -> None:
    """冻结摘要必须匹配 Git 属性过滤后的检出字节，防止新 worktree 因行尾漂移失败。"""
    raw = yaml.safe_load(MANIFEST_PATH.read_text(encoding="utf-8"))
    mismatches: list[str] = []
    for entries in raw["frozen_inputs"].values():
        for item in entries:
            relative = item["path"]
            # cat-file --filters 按当前 .gitattributes 模拟全新检出，比既有工作树字节更可靠。
            completed = subprocess.run(
                ["git", "cat-file", "--filters", f"--path={relative}", f":{relative}"],
                cwd=ROOT,
                capture_output=True,
                check=True,
                shell=False,
            )
            actual = hashlib.sha256(completed.stdout).hexdigest()
            try:
                resolve_authorized_frozen_digest(ROOT, relative, item["sha256"], actual)
            except ValueError:
                mismatches.append(relative)

    assert mismatches == []


def test_ag05_manifest_has_required_risk_coverage() -> None:
    """AG05 必须覆盖所有既有能力层，不能只登记最终全量测试。"""
    manifest, policy = _load_ag05()
    covered = {
        risk
        for action_id in manifest.mandatory_actions
        for risk in policy.actions[action_id].risk_tags
    }

    assert covered == {
        "intent13",
        "context_coreference",
        "task_lifecycle",
        "goal_recovery",
        "real_tools",
        "authorization",
        "unknown_write",
        "android_ui",
        "quality",
        "performance",
        "isolated_build",
        "full_regression",
    }


def test_ag05_required_actions_land_in_their_frozen_stages() -> None:
    """十三类、上下文、任务生命周期、目标恢复和 V5—V8 动作必须位于正确阶段。"""
    manifest, policy = _load_ag05()
    expected = {
        "acceptance.ag05-corpus": Stage.V0,
        "acceptance.driver-guards": Stage.V2,
        "acceptance.ag05-driver-guards": Stage.V2,
        "agent.ag05-directed": Stage.V3,
        "agent.intent13-directed": Stage.V3,
        "agent.context-directed": Stage.V3,
        "agent.task-lifecycle-directed": Stage.V3,
        "agent.goal-recovery-directed": Stage.V3,
        "crossrepo.contract-combination": Stage.V4,
        "crossrepo.ag05-combination": Stage.V4,
        "live.intent13": Stage.V5,
        "live.context": Stage.V5,
        "live.task-lifecycle": Stage.V5,
        "live.goal-recovery": Stage.V5,
        "live.ag05": Stage.V5,
        "android.assemble": Stage.V6,
        "ui.maestro.task-lifecycle": Stage.V6,
        "ui.maestro.goal-recovery": Stage.V6,
        "ui.maestro.goal-recovery-states": Stage.V6,
        "ui.maestro.ag05": Stage.V6,
        "quality.intent13": Stage.V7,
        "quality.context": Stage.V7,
        "quality.task-lifecycle": Stage.V7,
        "quality.goal-recovery": Stage.V7,
        "quality.ag05": Stage.V7,
        "performance.context": Stage.V7,
        "performance.task-lifecycle": Stage.V7,
        "performance.goal-recovery": Stage.V7,
        "performance.ag05": Stage.V7,
        "agent.full-regression": Stage.V8,
        "agent.isolated-build": Stage.V8,
        "spring.full-regression": Stage.V8,
        "spring.isolated-build": Stage.V8,
        "android.full-regression": Stage.V8,
    }

    assert set(manifest.mandatory_actions) == set(expected)
    assert {action_id: policy.actions[action_id].stage for action_id in expected} == expected


def test_ag05_expensive_actions_have_required_predecessors() -> None:
    """真实链路、UI、质量、性能和最终构建必须显式依赖前序动作。"""
    _, policy = _load_ag05()

    assert "acceptance.ag05-corpus" in policy.actions["acceptance.ag05-driver-guards"].depends_on
    assert "acceptance.ag05-driver-guards" in policy.actions["agent.ag05-directed"].depends_on
    assert "agent.ag05-directed" in policy.actions["crossrepo.ag05-combination"].depends_on
    assert "crossrepo.ag05-combination" in policy.actions["live.ag05"].depends_on
    assert {"android.assemble", "live.ag05"} <= set(policy.actions["ui.maestro.ag05"].depends_on)
    assert "live.ag05" in policy.actions["quality.ag05"].depends_on
    assert "live.ag05" in policy.actions["performance.ag05"].depends_on
    assert "agent.intent13-directed" in policy.actions["live.intent13"].depends_on
    assert "agent.context-directed" in policy.actions["live.context"].depends_on
    assert "crossrepo.contract-combination" in policy.actions["live.task-lifecycle"].depends_on
    assert "crossrepo.contract-combination" in policy.actions["live.goal-recovery"].depends_on
    assert {"android.assemble", "live.task-lifecycle"} <= set(
        policy.actions["ui.maestro.task-lifecycle"].depends_on
    )
    assert {"android.assemble", "live.goal-recovery"} <= set(
        policy.actions["ui.maestro.goal-recovery"].depends_on
    )
    assert {"android.assemble", "live.goal-recovery"} <= set(
        policy.actions["ui.maestro.goal-recovery-states"].depends_on
    )
    for action_id in (
        "quality.intent13",
        "quality.context",
        "quality.task-lifecycle",
        "quality.goal-recovery",
        "performance.context",
        "performance.task-lifecycle",
        "performance.goal-recovery",
    ):
        assert any(dependency.startswith("live.") for dependency in policy.actions[action_id].depends_on)


def test_ag05_registered_modules_tests_builds_and_maestro_flows_exist() -> None:
    """策略中的模块、测试、构建目录和 Maestro 流必须沿实际代码引用存在。"""
    manifest, policy = _load_ag05()
    roots = {"agent": ROOT, "phone": PHONE_ROOT}

    for action_id in manifest.mandatory_actions:
        action = policy.actions[action_id]
        root = roots[action.repository]
        if action.handler == "python_module":
            module = action.parameters["module"].replace(".", "/") + ".py"
            if action.parameters["module"] == "compileall":
                # 隔离构建使用 Python 标准库模块，它不位于项目仓库中。
                import importlib.util

                assert importlib.util.find_spec("compileall") is not None
            else:
                assert (root / module).is_file(), f"{action_id}: {module}"
        elif action.handler == "pytest_files":
            for path in action.parameters["test_paths"]:
                assert (root / path).exists(), f"{action_id}: {path}"
        elif action.handler in {"maven_tests", "maven_package", "gradle_tasks", "maestro_flow"}:
            workdir = root / action.parameters["workdir"]
            assert workdir.is_dir(), f"{action_id}: {workdir}"
            if action.handler == "maestro_flow":
                assert (workdir / action.parameters["flow"]).is_file(), action_id


@pytest.mark.parametrize(
    ("relative", "denominator", "container"),
    [
        ("tests/fixtures/intent13-r2-heldout.yaml", 120, "intent"),
        ("tests/fixtures/context-quality-v6/heldout.yaml", 120, "scenarios"),
        ("tests/fixtures/task-lifecycle-online-r2/holdout.json", 120, "cases"),
        ("tests/fixtures/goal-recovery/quality_holdout.yaml", 80, "cases"),
        ("tests/fixtures/ag05-end-to-end/development.yaml", 80, "scenarios"),
        ("tests/fixtures/ag05-end-to-end/calibration.yaml", 40, "scenarios"),
        ("tests/fixtures/ag05-end-to-end/heldout.yaml", 120, "scenarios"),
        # 性能夹具 r4 把纯场景 ID 升级为带 journey_type/driver 的旅程记录；分母仍固定为十二条。
        ("tests/fixtures/ag05-end-to-end/performance.yaml", 12, "journeys"),
    ],
)
def test_ag05_existing_layered_datasets_have_real_denominators(relative, denominator, container) -> None:
    """四组既有回归数据使用真实分母；不存在的 AG05 统一金标不得伪造。"""
    manifest, _ = _load_ag05()
    frozen = {item.path: item for item in manifest.frozen_inputs["datasets"]}
    assert frozen[relative].denominator == denominator

    path = ROOT / relative
    if path.suffix == ".json":
        payload = json.loads(path.read_text("utf-8"))
    else:
        payload = yaml.safe_load(path.read_text("utf-8"))
    if container == "intent":
        actual = sum(len(rows) for rows in payload["classes"].values())
        actual += len(payload["composite"]) + len(payload["near_miss"]) + len(payload["boundaries"])
    else:
        actual = len(payload[container])
    assert actual == denominator
    # AG05 新增四份统一输入，旧四层数据仍保留，防止联合验收替代既有分层门槛。
    assert len(manifest.frozen_inputs["datasets"]) == 8
