"""已消费留出的回归身份：不能少样、重样或重新声称首次盲测。"""
import importlib
import importlib.util
from pathlib import Path
import pytest
from tests.ag05_evaluation.live_backend import load_selected_scenarios
ROOT=Path(__file__).resolve().parents[2]

def test_regression_requires_the_complete_original_120_ids():
    """质量回归必须完整使用原顺序；曾失败样本集合不能冒充全量。"""
    name="tests.ag06_performance.regression"
    assert importlib.util.find_spec(name) is not None,"缺少已消费留出的完整回归入口"
    api=importlib.import_module(name)
    rows,_=load_selected_scenarios(ROOT/"tests/fixtures/ag05-end-to-end/manifest.yaml","heldout")
    assert api.validate_regression_identity(rows)==120
    with pytest.raises(ValueError):api.validate_regression_identity(rows[:-1])
    with pytest.raises(ValueError):api.validate_regression_identity([*rows[:-1],rows[0]])
