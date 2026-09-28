from tests.compare_compound_intent_requests import (
    COMPOSITE_CASES,
    EVALUATION_CASES,
    SIMPLE_CASES,
    calculate_metrics,
)


def test_compound_dataset_has_balanced_simple_and_composite_cases():
    """复合实验数据应包含 60 条简单和 60 条复杂请求。"""
    assert len(SIMPLE_CASES) == 60
    assert len(COMPOSITE_CASES) == 60
    assert len(EVALUATION_CASES) == 120


def test_metrics_count_joint_accuracy_and_latency():
    """指标函数应正确统计联合准确率、调用次数和失败率。"""
    rows = [
        {
            "expected_mode": "simple",
            "expected_intent": "order",
            "mode": "simple",
            "intent": "order",
            "latency_ms": 10,
            "api_calls": 1,
            "input_tokens": 100,
            "output_tokens": 10,
            "error": None,
        },
        {
            "expected_mode": "composite",
            "expected_intent": "coupon",
            "mode": "composite",
            "intent": "order",
            "latency_ms": 30,
            "api_calls": 2,
            "input_tokens": 200,
            "output_tokens": 20,
            "error": None,
        },
        {
            "expected_mode": "composite",
            "expected_intent": "refund_after_sale",
            "mode": None,
            "intent": None,
            "latency_ms": 40,
            "api_calls": 2,
            "input_tokens": 0,
            "output_tokens": 0,
            "error": "TimeoutError: timeout",
        },
    ]

    metrics = calculate_metrics(rows)

    assert metrics["mode_accuracy"] == 1.0
    assert metrics["intent_accuracy"] == 0.5
    assert metrics["joint_accuracy"] == 0.5
    assert metrics["avg_api_calls"] == 5 / 3
    assert metrics["request_failure_rate"] == 1 / 3
