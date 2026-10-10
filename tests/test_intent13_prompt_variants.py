"""验证实验装配拒绝混入非批准变量，避免消融结论来自偷偷改阈值或业务边界。

真实执行源码选择入口；临时快照模拟人为串版，不替代待测业务分类模型。
"""
import copy
import hashlib
import json
from pathlib import Path

import pytest
import yaml

from tests import run_intent13_r2 as experiment


def snapshots(tmp_path, monkeypatch, mutation):
    """建立内容摘要合法却控制变量不合法的两组快照，检查装配是否发现问题。"""
    base = yaml.safe_load((Path(__file__).resolve().parents[1] / "config/intent_templates.yaml").read_text(encoding="utf8"))
    configs = {"B0": copy.deepcopy(base), "B1": copy.deepcopy(base), "B2": copy.deepcopy(base)}
    configs["B0"]["models"]["fallback"].pop("output_instructions", None)
    mutation(configs)
    for arm, raw in configs.items():
        path = tmp_path / arm / "config/intent_templates.yaml"
        path.parent.mkdir(parents=True)
        path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf8")
        manifest = {"config/intent_templates.yaml": hashlib.sha256(path.read_bytes()).hexdigest()}
        (tmp_path / f"{arm}-source-manifest.json").write_text(json.dumps(manifest), encoding="utf8")
    monkeypatch.setattr(experiment, "RUN", tmp_path)


def test_b1_business_change_cannot_be_called_format_only(tmp_path, monkeypatch):
    """即使摘要已经重建，B1 改业务定义也应失败，不能伪装成只修格式。"""
    snapshots(tmp_path, monkeypatch, lambda configs: configs["B1"]["intents"][0].update(description="改成另一种业务边界"))
    with pytest.raises(RuntimeError, match="B1.*业务"):
        experiment.source_for("B1")


def test_b2_output_change_cannot_be_called_semantic_only(tmp_path, monkeypatch):
    """B2 偷改格式说明时拒绝测量，避免把格式收益归到业务提示词。"""
    snapshots(tmp_path, monkeypatch, lambda configs: configs["B2"]["models"]["fallback"].update(output_instructions="不同的输出说明"))
    with pytest.raises(RuntimeError, match="B2.*输出"):
        experiment.source_for("B2")


def test_threshold_change_cannot_contaminate_ablation(tmp_path, monkeypatch):
    """B2 放宽门槛即使有新摘要也失败，保持分类增益归因有效。"""
    snapshots(tmp_path, monkeypatch, lambda configs: configs["B2"]["thresholds"].update(confidence=.5))
    with pytest.raises(RuntimeError, match="阈值"):
        experiment.source_for("B2")


def test_overlong_version_is_rejected_before_online_audit(tmp_path, monkeypatch):
    """审计模板版本字段容量32字符，超长配置必须在实验装配时拒绝而非连续丢审计。"""
    snapshots(tmp_path, monkeypatch, lambda configs: configs["B1"].update(version="x" * 33))
    with pytest.raises(RuntimeError, match="版本"):
        experiment.source_for("B1")
