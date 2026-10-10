"""验证团购目录、样例和阈值完整性，损坏配置应在模型请求前被拒绝。"""

from pathlib import Path

import pytest

from intent.template_loader import load_intent_template


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_project_template_contains_all_intents():
    """当前团购模板保留完整十三类与既有阈值，防止迁移时丢失边界样例。"""
    template = load_intent_template(PROJECT_ROOT / "config" / "intent_templates.yaml")

    assert template.version == "group-buying-intent13-goals-v3"
    assert len(template.intents) == 13
    assert template.thresholds.confidence == 0.80
    assert template.thresholds.margin == 0.10
    assert template.models["decision"].instructions
    assert template.models["fallback"].system_prompt
    assert all(len(item.positive_examples) >= 6 for item in template.intents)
    assert all(len(item.negative_examples) >= 3 for item in template.intents)
    assert all(len(item.boundary_examples) >= 2 for item in template.intents)


def test_loader_rejects_missing_intent(tmp_path):
    """空目录必须失败，不能让快模型或重型使用不完整的标签集合。"""
    path = tmp_path / "invalid.yaml"
    path.write_text(
        "version: intent-v1\n"
        "thresholds:\n"
        "  confidence: 0.70\n"
        "  margin: 0.10\n"
        "intents: []\n"
        "models: {}\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="十三"):
        load_intent_template(path)


def test_loader_rejects_duplicate_intent(tmp_path):
    """重复标签会造成不同定义互相覆盖，加载器必须整体拒绝。"""
    path = tmp_path / "duplicate.yaml"
    path.write_text(
        "version: intent-v1\n"
        "thresholds:\n"
        "  confidence: 0.70\n"
        "  margin: 0.10\n"
        "intents:\n"
        "  - name: greeting\n"
        "    description: greeting\n"
        "    positive_examples: [你好]\n"
        "    negative_examples: [查订单]\n"
        "  - name: greeting\n"
        "    description: duplicate\n"
        "    positive_examples: [您好]\n"
        "    negative_examples: [查订单]\n"
        "models:\n"
        "  decision:\n"
        "    instructions: classify\n"
        "  fallback:\n"
        "    system_prompt: classify\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="重复"):
        load_intent_template(path)


def test_loader_rejects_threshold_out_of_range(tmp_path):
    """非法概率阈值必须阻止配置使用，避免分类回退策略失效。"""
    path = tmp_path / "invalid-threshold.yaml"
    path.write_text(
        "version: intent-v1\n"
        "thresholds:\n"
        "  confidence: 1.20\n"
        "  margin: 0.10\n"
        "intents: []\n"
        "models: {}\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="threshold"):
        load_intent_template(path)
