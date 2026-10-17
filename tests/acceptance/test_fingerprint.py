"""动作证据身份与复用失效测试。

测试分别改变源码、数据分母、模型、提示词、阈值、APK 和设备字段，要求比较器返回
精确字段路径；普通进度文档不在动作相关输入中，因此不应污染产品证据身份。
"""

from __future__ import annotations

import importlib
import subprocess
from dataclasses import replace
from pathlib import Path
from types import MappingProxyType, SimpleNamespace

import pytest

from tests.acceptance.models import EvidenceIdentity, ManifestError, RuntimeContext, load_policy


ROOT = Path(__file__).resolve().parents[2]
FINGERPRINT_PATH = ROOT / "tests" / "acceptance" / "fingerprint.py"
POLICY_PATH = ROOT / "config" / "acceptance" / "verification-policy.yaml"


def _fingerprint():
    """在调用阶段导入身份实现，使缺模块形成明确红测。"""
    assert FINGERPRINT_PATH.is_file(), "尚未实现证据身份模块"
    return importlib.import_module("tests.acceptance.fingerprint")


def _identity(candidate: str = "candidate-a", **components) -> EvidenceIdentity:
    """构造比较器负例所需的最小身份；摘要值由实现重新规范化并不影响字段比较。"""
    fingerprint = _fingerprint()
    frozen = fingerprint.freeze_component(components)
    return EvidenceIdentity(
        action_id="quality.goal-recovery",
        candidate_id=candidate,
        action_identity_id=fingerprint.canonical_sha256(frozen),
        components=frozen,
    )


def _context(root: Path, *, candidate: str, relevant_paths, identity_values=None) -> RuntimeContext:
    """创建只包含身份计算所需字段的运行上下文。"""
    policy = load_policy(POLICY_PATH)
    frozen_inputs = MappingProxyType(
        {
            "specifications": (
                SimpleNamespace(path="docs/spec.md", sha256="a" * 64, denominator=None),
            ),
            "plans": (
                SimpleNamespace(path="docs/plan.md", sha256="b" * 64, denominator=None),
            ),
            "contracts": (),
            "datasets": (),
        }
    )
    manifest = SimpleNamespace(
        task_id="fingerprint-test",
        source_path=root / "config/acceptance/tasks/test.yaml",
        frozen_inputs=frozen_inputs,
    )
    adapters = {
        "relevant_paths": {"acceptance.driver-guards": tuple(relevant_paths)},
        "identity_values": dict(identity_values or {}),
    }
    return RuntimeContext(
        manifest=manifest,
        policy=policy,
        repository_roots=MappingProxyType({"agent": root}),
        evidence_root=root / ".runtime" / "acceptance" / "fingerprint-test",
        candidate_id=candidate,
        adapters=MappingProxyType(adapters),
    )


def _init_git(root: Path) -> None:
    """建立最小临时 Git 仓库，使 Git blob 断言使用真实命令结果。"""
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "acceptance@example.invalid"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "Acceptance Test"], cwd=root, check=True)


def test_build_identity_changes_with_relevant_source_bytes(tmp_path: Path) -> None:
    """动作相关源码字节变化必须改变 action_identity_id。"""
    fingerprint = _fingerprint()
    _init_git(tmp_path)
    source = tmp_path / "tests" / "acceptance" / "driver.py"
    source.parent.mkdir(parents=True)
    source.write_text("VALUE = 1\n", encoding="utf-8")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "spec.md").write_text("规格\n", encoding="utf-8")
    (tmp_path / "docs" / "plan.md").write_text("计划\n", encoding="utf-8")
    action = load_policy(POLICY_PATH).actions["acceptance.driver-guards"]

    before = fingerprint.build_evidence_identity(
        action, _context(tmp_path, candidate="one", relevant_paths=("tests/acceptance/driver.py",))
    )
    source.write_text("VALUE = 2\n", encoding="utf-8")
    after = fingerprint.build_evidence_identity(
        action, _context(tmp_path, candidate="two", relevant_paths=("tests/acceptance/driver.py",))
    )

    assert before.action_identity_id != after.action_identity_id
    comparison = fingerprint.compare_identity(before, after)
    assert comparison.reusable is False
    assert "sources.tests/acceptance/driver.py.sha256" in comparison.changed_fields


def test_progress_document_outside_relevant_paths_does_not_invalidate(tmp_path: Path) -> None:
    """进度文档不在该动作相关路径时，候选变化只能形成不受影响复用。"""
    fingerprint = _fingerprint()
    _init_git(tmp_path)
    source = tmp_path / "tests" / "acceptance" / "driver.py"
    progress = tmp_path / "docs" / "TODO.md"
    source.parent.mkdir(parents=True)
    progress.parent.mkdir(parents=True)
    source.write_text("VALUE = 1\n", encoding="utf-8")
    progress.write_text("第一版\n", encoding="utf-8")
    (tmp_path / "docs" / "spec.md").write_text("规格\n", encoding="utf-8")
    (tmp_path / "docs" / "plan.md").write_text("计划\n", encoding="utf-8")
    action = load_policy(POLICY_PATH).actions["acceptance.driver-guards"]

    before = fingerprint.build_evidence_identity(
        action, _context(tmp_path, candidate="one", relevant_paths=("tests/acceptance/driver.py",))
    )
    progress.write_text("第二版\n", encoding="utf-8")
    after = fingerprint.build_evidence_identity(
        action, _context(tmp_path, candidate="two", relevant_paths=("tests/acceptance/driver.py",))
    )
    comparison = fingerprint.compare_identity(before, after)
    assert comparison.reusable is True
    assert comparison.status.value == "reused_unaffected"
    assert comparison.changed_fields == ()


def test_quality_identity_reports_dataset_and_denominator_changes() -> None:
    """数据内容或固定分母任一变化都必须拒绝质量证据复用。"""
    fingerprint = _fingerprint()
    previous = _identity(datasets={"ag05": {"sha256": "a" * 64, "denominator": 80}})
    current = _identity(datasets={"ag05": {"sha256": "b" * 64, "denominator": 79}})
    comparison = fingerprint.compare_identity(previous, current)
    assert comparison.reusable is False
    assert comparison.changed_fields == (
        "datasets.ag05.denominator",
        "datasets.ag05.sha256",
    )


def test_frozen_specification_change_invalidates_related_evidence() -> None:
    """冻结规格摘要变化必须失效，防止继续沿用旧验收标准产生的证据。"""
    previous = _identity(specifications={"docs/spec.md": {"sha256": "a" * 64}})
    current = _identity(specifications={"docs/spec.md": {"sha256": "b" * 64}})
    comparison = _fingerprint().compare_identity(previous, current)

    assert comparison.reusable is False
    assert comparison.changed_fields == ("specifications.docs/spec.md.sha256",)


def test_test_driver_change_invalidates_related_evidence() -> None:
    """验收驱动自身变化必须失效，避免用旧驱动结果证明新驱动可信。"""
    previous = _identity(test_drivers={"tests/acceptance/driver.py": {"sha256": "a" * 64}})
    current = _identity(test_drivers={"tests/acceptance/driver.py": {"sha256": "b" * 64}})
    comparison = _fingerprint().compare_identity(previous, current)

    assert comparison.reusable is False
    assert comparison.changed_fields == ("test_drivers.tests/acceptance/driver.py.sha256",)


@pytest.mark.parametrize("field", ["model", "prompt", "thresholds"])
def test_model_quality_fields_each_invalidate(field: str) -> None:
    """模型、提示词和阈值独立进入身份，任何一项变化都不能复用质量结果。"""
    fingerprint = _fingerprint()
    previous = _identity(**{field: "version-a"})
    current = _identity(**{field: "version-b"})
    comparison = fingerprint.compare_identity(previous, current)
    assert comparison.reusable is False
    assert comparison.changed_fields == (field,)


def test_apk_and_device_changes_are_reported_separately() -> None:
    """APK 与设备身份变化须分别可见，不能折叠成模糊的候选变化。"""
    fingerprint = _fingerprint()
    previous = _identity(apk={"sha256": "a" * 64}, device={"serial": "emulator-5554"})
    current = _identity(apk={"sha256": "b" * 64}, device={"serial": "device-01"})
    comparison = fingerprint.compare_identity(previous, current)
    assert comparison.changed_fields == ("apk.sha256", "device.serial")


def test_same_candidate_and_components_are_exact_reuse() -> None:
    """候选与动作身份完全相同时只允许 exact 复用。"""
    fingerprint = _fingerprint()
    identity = _identity(candidate="same", model="fixed")
    comparison = fingerprint.compare_identity(identity, identity)
    assert comparison.reusable is True
    assert comparison.status.value == "reused_exact"


def test_missing_required_runtime_identity_is_rejected(tmp_path: Path) -> None:
    """质量动作缺少模型等动态版本时必须阻塞，不能写入 unavailable 后继续。"""
    fingerprint = _fingerprint()
    _init_git(tmp_path)
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "spec.md").write_text("规格\n", encoding="utf-8")
    (tmp_path / "docs" / "plan.md").write_text("计划\n", encoding="utf-8")
    action = load_policy(POLICY_PATH).actions["quality.goal-recovery"]
    context = _context(tmp_path, candidate="one", relevant_paths=())

    with pytest.raises(ManifestError, match="model"):
        fingerprint.build_evidence_identity(action, context)
