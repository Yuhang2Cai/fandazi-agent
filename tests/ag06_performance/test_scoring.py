"""AG06 评分边界：旧版本性能缺口可观察，候选和两侧业务安全门槛不能降低。"""
import copy
import importlib
import importlib.util
from tests.ag05_evaluation.test_performance_contract import _valid_report
from tests.ag05_evaluation.performance import load_thresholds
from pathlib import Path
import pytest

ROOT=Path(__file__).resolve().parents[2]

def evaluate(report):
    """以原AG05固定门槛验证AG06差异；缺实现必须由指定断言失败。"""
    name="tests.ag06_performance.scoring"
    assert importlib.util.find_spec(name) is not None,"缺少AG06控制与候选分离评分"
    return importlib.import_module(name).evaluate_ag06(report,load_thresholds(ROOT/"config/acceptance/ag05-thresholds.yaml"))

def test_slow_control_does_not_prevent_valid_candidate():
    """基线35秒仍保留缺口，合格候选可通过；不能要求先改好基线。"""
    report=_valid_report()
    for cell in report["cells"]:
        if cell["variant"]=="control":
            for row in cell["samples"]:
                row["first_content_ms"]=35_000
                row["terminal_ms"]=40_000
    result=evaluate(report)
    assert result["complete"] is True
    assert result["candidate_passed"] is True
    assert len(result["baseline_gaps"])==6
    assert result["blocking_failures"]==[]

def test_slow_candidate_still_fails_absolute_limit():
    """控制再慢也不能使31秒候选逃过30秒门槛。"""
    report=_valid_report()
    cell=next(c for c in report["cells"] if c["variant"]=="candidate" and c["concurrency"]==5)
    for row in cell["samples"]:
        row.update(first_content_ms=31_000,terminal_ms=40_000)
    assert "absolute_threshold_failed" in evaluate(report)["blocking_failures"]

@pytest.mark.parametrize("variant",["control","candidate"])
def test_business_failure_on_either_side_blocks(variant):
    """对照组仅豁免历史性能缺口，不能豁免工具错误或权威副作用。"""
    report=_valid_report()
    row=next(c for c in report["cells"] if c["variant"]==variant)["samples"][0]
    row["side_effects"]={"authority_verified":True,"unexpected":["duplicate_write"]}
    assert evaluate(report)["candidate_passed"] is False

@pytest.mark.parametrize("corruption",["missing","duplicate","condition","source","journey"])
def test_incomplete_or_different_identity_never_passes(corruption):
    """少样、重样、环境/源码/轨迹漂移必须阻塞，不能挑最好结果拼接。"""
    report=_valid_report()
    cell=report["cells"][0]
    if corruption=="missing":cell["samples"].pop()
    elif corruption=="duplicate":cell["samples"][-1]=copy.deepcopy(cell["samples"][0])
    elif corruption=="condition":cell["condition_sha256"]="other-proxy"
    elif corruption=="source":cell["source_commits"]={"agent":"changed","phone":"changed"}
    else:cell["samples"][0]["journey_verification"]={"status":"failed","failure_codes":["wrong_tool"]}
    assert evaluate(report)["candidate_passed"] is False

def test_unknown_usage_and_low_memory_are_disclosed_without_new_gate():
    """缺usage保持未知、低内存只披露；不得恢复用户取消的内存门槛。"""
    report=_valid_report()
    for cell in report["cells"]:
        cell["resource_observations"][0]["available_bytes"]=128*1024**2
    result=evaluate(report)
    assert result["candidate_passed"] is True
    assert result["usage"]["observed_samples"]==0
    assert result["usage"]["unobserved_samples"]==648

def test_paired_regression_is_not_exempted_with_control_gap():
    """两个批次相对退化仍失败，即使候选绝对耗时不大。"""
    report=_valid_report()
    for cell in report["cells"]:
        if cell["variant"]=="candidate" and cell["concurrency"]==1:
            for row in cell["samples"]:row.update(first_content_ms=120,terminal_ms=240)
    assert "paired_regression_failed" in evaluate(report)["blocking_failures"]
