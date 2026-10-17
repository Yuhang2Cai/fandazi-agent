"""验收流程 v2 领域模型和清单加载器测试。

测试使用临时仓库与合成冻结文件，验证加载、摘要、边界和异常信息；
不会读取私有配置，也不会调用 Git、数据库、模型或设备。
"""

from __future__ import annotations

import hashlib
import importlib
from pathlib import Path
from types import MappingProxyType

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[2]
MODELS_PATH = ROOT / "tests" / "acceptance" / "models.py"
SCHEMA_PATH = ROOT / "config" / "acceptance" / "task-manifest.schema.yaml"
POLICY_PATH = ROOT / "config" / "acceptance" / "verification-policy.yaml"


def _models():
    """在测试调用阶段导入实现，让缺少模块表现为明确的有效红测。"""
    assert MODELS_PATH.is_file(), "尚未实现验收领域模型"
    return importlib.import_module("tests.acceptance.models")


def _sha256(path: Path) -> str:
    """计算临时冻结文件摘要，确保成功样例使用真实字节身份。"""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_manifest(tmp_path: Path, *, action: str = "acceptance.driver-guards") -> Path:
    """创建结构完整的临时仓库和任务清单，供加载器正反例复用。"""
    spec = tmp_path / "docs" / "spec.md"
    plan = tmp_path / "docs" / "plan.md"
    dataset = tmp_path / "tests" / "fixtures" / "cases.yaml"
    for path, content in (
        (spec, "冻结规格\n"),
        (plan, "实施计划\n"),
        (dataset, "cases:\n  - id: A-001\n"),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    manifest = {
        "schema_version": "acceptance-v2",
        "task_id": "acceptance-loader-test",
        "repositories": {
            "agent": {"root_env": "AGENT_REPO_ROOT", "base_commit": "a" * 40}
        },
        "frozen_inputs": {
            "specifications": [{"path": "docs/spec.md", "sha256": _sha256(spec)}],
            "plans": [{"path": "docs/plan.md", "sha256": _sha256(plan)}],
            "contracts": [],
            "datasets": [
                {
                    "path": "tests/fixtures/cases.yaml",
                    "sha256": _sha256(dataset),
                    "denominator": 1,
                }
            ],
        },
        "change_categories": [],
        "mandatory_actions": [action],
        "requested_actions": [],
        "evidence_root": ".runtime/acceptance/acceptance-loader-test",
    }
    target = tmp_path / "config" / "acceptance" / "tasks" / "loader.yaml"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return target


def test_loads_manifest_into_immutable_typed_values(tmp_path: Path) -> None:
    """合法清单应转为枚举和只读映射，调用方不能在执行中篡改冻结输入。"""
    models = _models()
    manifest_path = _write_manifest(tmp_path)
    schema_copy = tmp_path / "config" / "acceptance" / "task-manifest.schema.yaml"
    schema_copy.write_bytes(SCHEMA_PATH.read_bytes())

    policy = models.load_policy(POLICY_PATH)
    manifest = models.load_task_manifest(manifest_path, schema_copy, policy)

    assert manifest.task_id == "acceptance-loader-test"
    assert isinstance(manifest.repositories, MappingProxyType)
    assert manifest.mandatory_actions == ("acceptance.driver-guards",)
    assert manifest.frozen_inputs["datasets"][0].denominator == 1
    assert policy.actions["acceptance.driver-guards"].stage is models.Stage.V2
    with pytest.raises(TypeError):
        manifest.repositories["phone"] = manifest.repositories["agent"]


def test_rejects_frozen_file_digest_mismatch(tmp_path: Path) -> None:
    """清单摘要与实际冻结文件不一致时必须关闭，不能自动重签摘要。"""
    models = _models()
    manifest_path = _write_manifest(tmp_path)
    schema_copy = tmp_path / "config" / "acceptance" / "task-manifest.schema.yaml"
    schema_copy.write_bytes(SCHEMA_PATH.read_bytes())
    payload = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    payload["frozen_inputs"]["specifications"][0]["sha256"] = "f" * 64
    manifest_path.write_text(yaml.safe_dump(payload, allow_unicode=True), encoding="utf-8")

    with pytest.raises(models.ManifestError, match="sha256"):
        models.load_task_manifest(manifest_path, schema_copy, models.load_policy(POLICY_PATH))


def test_rejects_missing_frozen_file_with_field_path(tmp_path: Path) -> None:
    """冻结文件缺失必须报告清单字段路径，不输出其他文件正文。"""
    models = _models()
    manifest_path = _write_manifest(tmp_path)
    schema_copy = tmp_path / "config" / "acceptance" / "task-manifest.schema.yaml"
    schema_copy.write_bytes(SCHEMA_PATH.read_bytes())
    (tmp_path / "docs" / "spec.md").unlink()

    with pytest.raises(models.ManifestError, match=r"frozen_inputs\.specifications\[0\]"):
        models.load_task_manifest(manifest_path, schema_copy, models.load_policy(POLICY_PATH))


def test_repository_root_requires_named_environment(tmp_path: Path) -> None:
    """仓库根只从命名环境变量解析，缺失变量不得猜测当前目录。"""
    models = _models()
    manifest_path = _write_manifest(tmp_path)
    schema_copy = tmp_path / "config" / "acceptance" / "task-manifest.schema.yaml"
    schema_copy.write_bytes(SCHEMA_PATH.read_bytes())
    manifest = models.load_task_manifest(
        manifest_path, schema_copy, models.load_policy(POLICY_PATH)
    )

    with pytest.raises(models.ManifestError, match="AGENT_REPO_ROOT"):
        models.resolve_repository_roots(manifest, {})
    roots = models.resolve_repository_roots(
        manifest, {"AGENT_REPO_ROOT": str(tmp_path.resolve())}
    )
    assert roots == {"agent": tmp_path.resolve()}


def test_rejects_unknown_handler_and_dependency_cycle(tmp_path: Path) -> None:
    """策略加载器必须拒绝未注册 handler 与依赖环，避免执行器后期才失败。"""
    models = _models()
    raw = yaml.safe_load(POLICY_PATH.read_text(encoding="utf-8"))
    raw["actions"]["docs.audit"]["handler"] = "shell"
    bad_handler = tmp_path / "bad-handler.yaml"
    bad_handler.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    with pytest.raises(models.ManifestError, match="handler"):
        models.load_policy(bad_handler)

    raw = yaml.safe_load(POLICY_PATH.read_text(encoding="utf-8"))
    # 同阶段自依赖只违反无环约束，不会先被跨阶段逆向检查拦截。
    raw["actions"]["docs.audit"]["depends_on"] = ["docs.audit"]
    cycle = tmp_path / "cycle.yaml"
    cycle.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    with pytest.raises(models.ManifestError, match="依赖环"):
        models.load_policy(cycle)


def test_schema_error_is_wrapped_without_document_body(tmp_path: Path) -> None:
    """非法字段以稳定 ManifestError 返回，错误中不回显整个清单正文。"""
    models = _models()
    manifest_path = _write_manifest(tmp_path, action="unknown.action")
    schema_copy = tmp_path / "config" / "acceptance" / "task-manifest.schema.yaml"
    schema_copy.write_bytes(SCHEMA_PATH.read_bytes())

    with pytest.raises(models.ManifestError) as caught:
        models.load_task_manifest(manifest_path, schema_copy, models.load_policy(POLICY_PATH))
    message = str(caught.value)
    assert "mandatory_actions.0" in message
    assert "frozen_inputs" not in message
