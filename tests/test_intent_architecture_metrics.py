from tests.evaluate_intent_architecture import calculate_metrics


def test_metrics_count_high_confidence_errors():
    """错误样本达到高置信度阈值时，应被单独统计。"""
    rows = [
        {"expected": "order", "predicted": "order", "confidence": 0.91, "latency_ms": 10, "source": "decision_model", "template_version": "intent-v1"},
        {"expected": "order", "predicted": "coupon", "confidence": 0.92, "latency_ms": 20, "source": "decision_model", "template_version": "intent-v1"},
    ]

    metrics = calculate_metrics(rows, high_confidence=0.85)

    assert metrics["accuracy"] == 0.5
    assert metrics["high_confidence_errors"] == 1


def test_metrics_keep_core_confusion_matrix_and_layer_rates():
    """指标应同时保留混淆矩阵和三层调用统计。"""
    rows = [
        {"expected": "greeting", "predicted": "greeting", "confidence": 1.0, "latency_ms": 1, "source": "local_rule", "template_version": "intent-v1"},
        {"expected": "order", "predicted": "order", "confidence": 0.80, "latency_ms": 30, "source": "decision_model", "template_version": "intent-v1"},
        {"expected": "coupon", "predicted": "order", "confidence": 0.90, "latency_ms": 80, "source": "router_fallback", "template_version": "intent-v1"},
    ]

    metrics = calculate_metrics(rows)

    assert metrics["confusion_matrix"]["coupon"]["order"] == 1
    assert metrics["local_rule_hit_rate"] == 1 / 3
    assert metrics["decision_model_acceptance_rate"] == 1 / 2
    assert metrics["fallback_call_rate"] == 1 / 3
