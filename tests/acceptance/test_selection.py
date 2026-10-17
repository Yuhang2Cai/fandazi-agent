"""Git 差异分类与验收动作选择测试。

纯函数用例覆盖已知类别、交叉类别、删除与未知路径；真实临时 Git 仓库用例验证
机器可读 ``--name-status -z`` 的新增、删除和重命名解析，不依赖人类日志文本。
"""

from __future__ import annotations

import importlib
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.acceptance.models import ChangedPath, load_policy


ROOT = Path(__file__).resolve().parents[2]
SELECTION_PATH = ROOT / "tests" / "acceptance" / "selection.py"
POLICY_PATH = ROOT / "config" / "acceptance" / "verification-policy.yaml"


def _selection():
    """在调用阶段导入选择器，使缺实现形成明确红测。"""
    assert SELECTION_PATH.is_file(), "尚未实现验收动作选择器"
    return importlib.import_module("tests.acceptance.selection")


def _manifest(*, mandatory=(), requested=(), categories=()):
    """创建选择器需要的最小只读清单视图。"""
    return SimpleNamespace(
        mandatory_actions=tuple(mandatory),
        requested_actions=tuple(requested),
        change_categories=tuple(categories),
    )


@pytest.mark.parametrize(
    ("path", "expected_category", "expected_action"),
    [
        ("docs/TODO.md", "documentation_progress", "docs.audit"),
        (".gitattributes", "frozen_governance", "acceptance.combination"),
        ("docs/superpowers/specs/new.md", "frozen_governance", "acceptance.combination"),
        ("intent/orchestrator.py", "intent_routing", "agent.intent13-directed"),
        ("conversation/session.py", "context_coreference", "agent.context-directed"),
        ("config/task_lifecycle.yaml", "task_lifecycle", "agent.task-lifecycle-directed"),
        ("goals/recovery.py", "goal_recovery", "agent.goal-recovery-directed"),
        ("config/contracts/agent-protocol-v2.3.yaml", "protocol_database", "crossrepo.contract-combination"),
        ("android-app/app/src/main/res/layout/panel.xml", "android_resources", "ui.maestro.goal-recovery"),
        ("tests/run_goal_recovery_performance.py", "performance_path", "performance.goal-recovery"),
    ],
)
def test_known_paths_have_deterministic_categories_and_actions(
    path: str, expected_category: str, expected_action: str
) -> None:
    """已知路径必须得到稳定类别，并包含该类别声明的关键动作。"""
    selection = _selection()
    result = selection.select_actions(
        _manifest(), load_policy(POLICY_PATH), (ChangedPath("M", path),)
    )
    assert expected_category in result.categories
    assert expected_action in result.selected_actions


def test_unknown_source_expands_instead_of_skipping() -> None:
    """未知源码无法证明无影响，因此必须执行跨仓组合和相关仓最终全量。"""
    selection = _selection()
    result = selection.select_actions(
        _manifest(),
        load_policy(POLICY_PATH),
        (ChangedPath("A", "experimental/new_boundary.py"),),
    )
    assert "unknown_scope" in result.categories
    assert "crossrepo.contract-combination" in result.selected_actions
    assert "agent.full-regression" in result.selected_actions
    assert "spring.full-regression" in result.selected_actions
    assert result.expansion_reasons["agent.full-regression"] == "unknown_scope"


def test_deleting_public_runtime_is_conservatively_unknown() -> None:
    """删除共享运行时代码即使路径有映射，也要追加未知范围兜底。"""
    selection = _selection()
    result = selection.select_actions(
        _manifest(), load_policy(POLICY_PATH), (ChangedPath("D", "service/engine.py"),)
    )
    assert "public_runtime" in result.categories
    assert "unknown_scope" in result.categories
    assert "spring.full-regression" in result.selected_actions


def test_mandatory_and_manual_categories_only_expand_selection() -> None:
    """必需动作不可被请求子集移除，人工类别也只能增加动作。"""
    selection = _selection()
    policy = load_policy(POLICY_PATH)
    result = selection.select_actions(
        _manifest(
            mandatory=("agent.goal-recovery-directed",),
            requested=("docs.audit",),
            categories=("intent_routing",),
        ),
        policy,
        (ChangedPath("M", "docs/TODO.md"),),
    )
    assert "agent.goal-recovery-directed" in result.selected_actions
    assert "agent.task-lifecycle-directed" in result.selected_actions
    assert "agent.intent13-directed" in result.selected_actions
    assert result.expansion_reasons["agent.goal-recovery-directed"] == "mandatory"


def test_overlapping_governance_document_takes_union() -> None:
    """同一路径匹配进度与冻结治理时取并集，不能走普通文档捷径。"""
    selection = _selection()
    result = selection.select_actions(
        _manifest(),
        load_policy(POLICY_PATH),
        (ChangedPath("M", "docs/verification/acceptance-workflow.md"),),
    )
    assert {"documentation_progress", "frozen_governance"} <= set(result.categories)
    assert "docs.audit" in result.selected_actions
    assert "acceptance.combination" in result.selected_actions


def _git(root: Path, *args: str) -> str:
    """在临时仓库运行 Git 并返回 UTF-8 输出；失败即使测试失败。"""
    completed = subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True, text=True, encoding="utf-8"
    )
    return completed.stdout.strip()


def test_read_git_changes_parses_add_delete_and_rename(tmp_path: Path) -> None:
    """真实 Git NUL 输出必须正确区分新增、删除和重命名的新旧路径。"""
    selection = _selection()
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "acceptance@example.invalid")
    _git(tmp_path, "config", "user.name", "Acceptance Test")
    (tmp_path / "renamed-before.txt").write_text("rename\n", encoding="utf-8")
    (tmp_path / "deleted.txt").write_text("delete\n", encoding="utf-8")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "base")
    base = _git(tmp_path, "rev-parse", "HEAD")

    _git(tmp_path, "mv", "renamed-before.txt", "renamed-after.txt")
    (tmp_path / "deleted.txt").unlink()
    (tmp_path / "added.txt").write_text("add\n", encoding="utf-8")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "candidate")

    changes = selection.read_git_changes(tmp_path, base, "HEAD")
    by_status = {change.status: change for change in changes}
    assert by_status["A"].path == "added.txt"
    assert by_status["D"].path == "deleted.txt"
    assert by_status["R"].old_path == "renamed-before.txt"
    assert by_status["R"].path == "renamed-after.txt"
