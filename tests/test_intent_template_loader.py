from pathlib import Path

import pytest

from intent.template_loader import load_intent_template


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_project_template_contains_all_intents():
    template = load_intent_template(PROJECT_ROOT / "config" / "intent_templates.yaml")

    assert template.version == "intent-v1"
    assert len(template.intents) == 12
    assert template.thresholds.confidence == 0.80
    assert template.thresholds.margin == 0.10
    assert template.models["decision"].instructions
    assert template.models["fallback"].system_prompt
    assert all(len(item.positive_examples) >= 6 for item in template.intents)
    assert all(len(item.negative_examples) >= 3 for item in template.intents)
    assert all(len(item.boundary_examples) >= 2 for item in template.intents)


def test_loader_rejects_missing_intent(tmp_path):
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

    with pytest.raises(ValueError, match="12"):
        load_intent_template(path)


def test_loader_rejects_duplicate_intent(tmp_path):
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
