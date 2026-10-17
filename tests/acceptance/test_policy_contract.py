"""验收流程 v2 的静态契约测试。

本模块只验证任务清单 Schema 与动作策略的结构，不启动任何服务或外部命令。
负例用于证明 V0 会在昂贵验收开始前拒绝缺字段、未知动作和策略依赖环。
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import jsonschema
import pytest
import yaml


ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "config" / "acceptance" / "task-manifest.schema.yaml"
POLICY_PATH = ROOT / "config" / "acceptance" / "verification-policy.yaml"


def _load_schema() -> dict:
    """在测试调用阶段确认 Schema 存在，避免把缺失实现误记为 setup 错误。"""
    assert SCHEMA_PATH.is_file(), "尚未实现任务清单 Schema"
    return yaml.safe_load(SCHEMA_PATH.read_text(encoding="utf-8"))


def _load_policy() -> dict:
    """在测试调用阶段确认策略存在，YAML 错误继续作为契约失败暴露。"""
    assert POLICY_PATH.is_file(), "尚未实现动作策略"
    return yaml.safe_load(POLICY_PATH.read_text(encoding="utf-8"))


def _valid_manifest() -> dict:
    """返回最小合法清单，所有摘要和分母均为人工固定测试值。"""
    return {
        "schema_version": "acceptance-v2",
        "task_id": "acceptance-v2-selftest",
        "repositories": {
            "agent": {
                "root_env": "AGENT_REPO_ROOT",
                "base_commit": "a" * 40,
            }
        },
        "frozen_inputs": {
            "specifications": [
                {"path": "docs/spec.md", "sha256": "b" * 64}
            ],
            "plans": [{"path": "docs/plan.md", "sha256": "c" * 64}],
            "contracts": [],
            "datasets": [
                {
                    "path": "tests/fixtures/cases.yaml",
                    "sha256": "d" * 64,
                    "denominator": 1,
                }
            ],
        },
        "change_categories": [],
        "mandatory_actions": ["acceptance.driver-guards"],
        "requested_actions": [],
        "evidence_root": ".runtime/acceptance/acceptance-v2-selftest",
    }


def test_minimal_manifest_matches_schema() -> None:
    """完整的最小清单必须通过，防止 Schema 只会拒绝而无法表达合法任务。"""
    jsonschema.validate(_valid_manifest(), _load_schema())


@pytest.mark.parametrize("field", ["task_id", "repositories", "frozen_inputs", "mandatory_actions"])
def test_manifest_rejects_missing_required_field(field: str) -> None:
    """任何身份、仓库、冻结输入或必需动作缺失都必须在 V0 失败。"""
    manifest = _valid_manifest()
    del manifest[field]
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(manifest, _load_schema())


def test_manifest_rejects_dataset_without_denominator() -> None:
    """质量数据集没有固定分母时不能进入后续执行。"""
    manifest = _valid_manifest()
    del manifest["frozen_inputs"]["datasets"][0]["denominator"]
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(manifest, _load_schema())


def test_task_manifest_cannot_define_a_command() -> None:
    """任务清单不得携带任意命令，避免把数据文件变成脚本入口。"""
    manifest = _valid_manifest()
    manifest["command"] = "python -m pytest"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(manifest, _load_schema())


def test_manifest_rejects_unknown_action() -> None:
    """动作 ID 必须来自受版本控制的白名单，拼写错误不能静默跳过。"""
    manifest = _valid_manifest()
    manifest["mandatory_actions"] = ["unknown.action"]
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(manifest, _load_schema())


def test_policy_has_fixed_stages_statuses_and_acyclic_dependencies() -> None:
    """策略必须固定阶段、证据状态，并保证动作依赖图无环且引用有效。"""
    policy = _load_policy()
    assert policy["stages"] == [f"V{index}" for index in range(9)]
    assert policy["evidence_statuses"] == [
        "new_run",
        "reused_exact",
        "reused_unaffected",
        "pending",
        "blocked",
        "failed",
        "not_applicable",
    ]

    actions = policy["actions"]
    assert actions
    for action_id, action in actions.items():
        assert action["stage"] in policy["stages"], action_id
        assert set(action["depends_on"]) <= set(actions), action_id

    # 逐节点深度优先搜索；访问当前路径中的节点表示依赖环，会让执行顺序不确定。
    visited: set[str] = set()
    active: set[str] = set()

    def visit(action_id: str) -> None:
        """遍历完整策略依赖图，防止任一动作形成递归环。"""
        if action_id in active:
            raise AssertionError(f"动作依赖存在环: {action_id}")
        if action_id in visited:
            return
        active.add(action_id)
        for dependency in actions[action_id]["depends_on"]:
            visit(dependency)
        active.remove(action_id)
        visited.add(action_id)

    for action_id in actions:
        visit(action_id)

    for category, rule in policy["categories"].items():
        assert rule["patterns"], category
        assert set(rule["actions"]) <= set(actions), category


def test_policy_cycle_fixture_would_be_rejected() -> None:
    """故意形成依赖环，证明契约测试能发现策略配置错误。"""
    broken = deepcopy(_load_policy())
    broken["actions"]["acceptance.driver-guards"]["depends_on"] = [
        "acceptance.combination"
    ]
    broken["actions"]["acceptance.combination"]["depends_on"] = [
        "acceptance.driver-guards"
    ]

    actions = broken["actions"]
    active: set[str] = set()
    visited: set[str] = set()

    def visit(action_id: str) -> None:
        """模拟运行期依赖展开，并在共享依赖形成环时中止。"""
        if action_id in active:
            raise ValueError("dependency_cycle")
        if action_id in visited:
            return
        active.add(action_id)
        for dependency in actions[action_id]["depends_on"]:
            visit(dependency)
        active.remove(action_id)
        visited.add(action_id)

    with pytest.raises(ValueError, match="dependency_cycle"):
        visit("acceptance.driver-guards")
