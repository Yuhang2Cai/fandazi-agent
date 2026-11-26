"""运行器负例：已确定失败及时停止，控制绝对慢须继续候选，不得覆盖原证据。"""
from tests.ag06_performance import runner
from tests.ag05_evaluation.test_performance_contract import _valid_report
from tests.ag05_evaluation.performance import load_thresholds
from pathlib import Path
import pytest

ROOT=Path(__file__).resolve().parents[2]

def test_checkpoint_continues_after_control_absolute_gap():
    """旧C5慢不会阻止新候选，避免反复重测旧版本却测不到优化版。"""
    assert hasattr(runner,"should_stop"),"缺少AG06矩阵停止策略"
    report=_valid_report()
    for cell in report["cells"]:
        if cell["variant"]=="control":
            for row in cell["samples"]:row.update(first_content_ms=60_000,terminal_ms=80_000)
    assert runner.should_stop(report,load_thresholds(ROOT/"config/acceptance/ag05-thresholds.yaml")) is False

def test_checkpoint_stops_on_candidate_absolute_failure():
    """候选绝对门槛已失败后不继续消耗后续批次，未运行项保留。"""
    assert hasattr(runner,"should_stop"),"缺少AG06矩阵停止策略"
    report=_valid_report()
    for row in report["cells"][1]["samples"]:row.update(first_content_ms=40_000,terminal_ms=80_000)
    assert runner.should_stop(report,load_thresholds(ROOT/"config/acceptance/ag05-thresholds.yaml")) is True

def test_formal_freeze_refuses_pending_or_different_inputs(tmp_path):
    """未提交草稿或漂移清单不能启动正式矩阵，更不能把当前工作区当已归档候选。"""
    assert hasattr(runner,"validate_freeze"),"缺少正式运行冻结边界"
    path=tmp_path/"freeze.json"
    path.write_text('{"status":"draft"}',encoding="utf-8")
    with pytest.raises(ValueError):runner.validate_freeze(path,ROOT/"tests/fixtures/ag06-latency-resources/manifest.yaml")

def test_cli_has_frozen_formal_modes_instead_of_shell_aliases():
    """正式模式必须要求冻结和新输出，不能以别名绕过身份核查。"""
    from tests.ag06_performance.cli import parser
    for mode in ["matrix","benchmark-local"]:
        with pytest.raises(SystemExit):parser().parse_args([mode])
        args=parser().parse_args([mode,"--manifest","manifest.yaml","--freeze","frozen.json","--output","result.json"])
        assert args.command==mode

def test_encoded_overlay_applies_real_code_without_whitespace_exemption(tmp_path):
    """补丁容器保存编码，解码后仍由Git真实应用；不屏蔽源码空白检查。"""
    import base64
    import subprocess
    import runpy
    assert hasattr(runner,"apply_overlay"),"缺少可验签的观测补丁容器"
    root=tmp_path/"source";root.mkdir()
    subprocess.run(["git","init","-q",str(root)],check=True)
    # 正式补丁输入是Git blob的LF字节；不能由Windows write_text隐式改成CRLF。
    (root/"sample.py").write_bytes(b"value = 1\n\n")
    patch="diff --git a/sample.py b/sample.py\n--- a/sample.py\n+++ b/sample.py\n@@ -1,2 +1,2 @@\n-value = 1\n+value = 2\n \n"
    encoded=tmp_path/"overlay.patch.b64"
    encoded.write_bytes(base64.b64encode(patch.encode("utf-8"))+b"\n")
    runner.apply_overlay(root,encoded)
    assert runpy.run_path(str(root/"sample.py"))["value"]==2
    encoded.write_bytes(b"not-base64")
    with pytest.raises(ValueError):runner.apply_overlay(root,encoded)


def test_overlay_inside_other_checkout_cannot_silently_skip_paths(tmp_path):
    """短路径可能是其他工作树的junction；归档无.git时仍必须修改归档文件，不能被父仓库吞掉。"""
    import base64
    import subprocess
    parent=tmp_path/"other-repository";parent.mkdir()
    subprocess.run(["git","init","-q",str(parent)],check=True)
    root=parent/"archive";root.mkdir()
    # 父仓库隔离与字节转换分开验证，归档文件本身必须为规范LF。
    (root/"sample.py").write_bytes(b"value = 1\n")
    patch="diff --git a/sample.py b/sample.py\n--- a/sample.py\n+++ b/sample.py\n@@ -1 +1 @@\n-value = 1\n+value = 2\n"
    encoded=tmp_path/"nested-overlay.b64";encoded.write_bytes(base64.b64encode(patch.encode()))
    runner.apply_overlay(root,encoded)
    assert (root/"sample.py").read_text(encoding="utf-8")=="value = 2\n","观测补丁被父仓库静默跳过"
    assert not (parent/"sample.py").exists(),"补丁不得写入其他任务的父仓库"
