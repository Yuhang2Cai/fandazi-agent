"""AG06清单、冻结与CLI输入边界，验证缺样、漂移和输出覆盖不能伪通过。"""
import importlib
import importlib.util
import json
from pathlib import Path
import shutil
import pytest

ROOT=Path(__file__).resolve().parents[2]
MANIFEST=ROOT/"tests/fixtures/ag06-latency-resources/manifest.yaml"

def api(name):
    """把缺实现表示为指定断言，禁止导入错误代替有效失败测试。"""
    assert importlib.util.find_spec(name) is not None,"缺少AG06清单或运行身份边界"
    return importlib.import_module(name)

def test_manifest_binds_original_journeys_and_all_safety_families():
    """12轨迹、12安全族、固定矩阵必须全在，不能用重复ID充数。"""
    value=api("tests.ag06_performance.manifest").load_manifest(MANIFEST)
    assert len(value["journeys"])==12
    assert len(set(value["journeys"]))==12
    assert value["safety_families"]==[f"S{i:02d}" for i in range(1,13)]
    assert value["quality_mode"]=="regression"
    assert value["matrix"]=={"concurrency":[1,5,20],"batches":3,"warmup_per_cell":12,"samples_per_cell":36}

@pytest.mark.parametrize("change",["digest","escape","duplicate","matrix","unknown"])
def test_manifest_corruption_is_rejected(tmp_path,change):
    """摘要失配、路径逃逸、重复身份、缩小分母和未知字段都必须拒绝。"""
    module=api("tests.ag06_performance.manifest")
    import yaml
    raw=yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))
    for entry in raw["files"].values():
        target=tmp_path/entry["path"];target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(ROOT/entry["path"],target)
    if change=="digest":raw["files"]["performance"]["sha256"]="0"*64
    elif change=="escape":raw["files"]["performance"]["path"]="../outside.yaml"
    elif change=="duplicate":raw["journeys"][-1]=raw["journeys"][0]
    elif change=="matrix":raw["matrix"]["samples_per_cell"]=35
    else:raw["shell"]="echo bypass"
    path=tmp_path/"manifest.yaml";path.write_text(yaml.safe_dump(raw),encoding="utf-8")
    with pytest.raises(ValueError):
        module.load_manifest(path,root=tmp_path)

def test_output_is_exclusive_and_cannot_overwrite_first_failure(tmp_path):
    """首次失败产物不得由后续成功覆盖，原字节应保持。"""
    runner=api("tests.ag06_performance.runner")
    path=tmp_path/"original.json";path.write_text("first-failure",encoding="utf-8")
    with pytest.raises(FileExistsError):runner.reserve_output(path)
    assert path.read_text(encoding="utf-8")=="first-failure"

def test_freeze_records_two_independent_repository_identities(tmp_path):
    """两个仓库可以有不同SHA，不以同名功能分支猜测Phone提交。"""
    runner=api("tests.ag06_performance.runner")
    result=runner.freeze_sources(MANIFEST,ROOT,Path("D:/project/phone-agent"),tmp_path/"freeze.json")
    assert result["sources"]["control"]["agent"]=="81dbbdd6bc479cb5b098abc7e24d6b710306563f"
    assert result["sources"]["control"]["phone"]=="1dd17b02cfc35082e93fbfc31b0ef84ddd547e90"
    assert result["sources"]["candidate"]["agent"]!=result["sources"]["candidate"]["phone"]
    assert result["quality_mode"]=="regression"

def test_cli_validation_is_real_and_no_unknown_command_is_executed(tmp_path):
    """CLI校验必须加载冻结输入；未知动作退出非零，不接受任意shell命令。"""
    cli=api("tests.ag06_performance.cli")
    assert cli.main(["validate","--manifest",str(MANIFEST)])==0
    with pytest.raises(SystemExit):cli.main(["execute-shell","echo fake"])
