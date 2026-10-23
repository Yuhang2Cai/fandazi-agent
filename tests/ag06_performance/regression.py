"""AG06完整质量回归：使用已消费的120条金标，独立输出，不改AG05消费封条。"""
from pathlib import Path
import os
from tests.ag06_performance.manifest import load_manifest,repository_root
from tests.ag06_performance.runner import reserve_output,_configuration
from tests.ag05_evaluation.live_backend import ProductionLiveBackend,load_selected_scenarios
from tests.ag05_evaluation.live import run_live_scenarios
from tests.ag05_evaluation.artifacts import score_live_file
from tests.ag05_evaluation.performance import _atomic_json

ROOT=Path(__file__).resolve().parents[2]

def validate_regression_identity(rows):
    """与原120条身份及顺序逐项比较，拒绝子集、重复、乱序与伪造的新盲测身份。"""
    original,_=load_selected_scenarios(ROOT/"tests/fixtures/ag05-end-to-end/manifest.yaml","heldout")
    if len(rows)!=120 or [r["scenario_id"] for r in rows]!=[r["scenario_id"] for r in original]:
        raise ValueError("AG06回归必须包含原完整120条固定身份")
    return len(rows)

def run_regression(manifest_path,output):
    """亲跑全部固定金标并沿原评分器评分；异常留检查点，不生成新的留出消费封条。"""
    manifest=load_manifest(manifest_path);root=repository_root(manifest_path)
    rows,corpus=load_selected_scenarios(root/manifest["files"]["ag05_manifest"]["path"],"heldout")
    validate_regression_identity(rows);output=reserve_output(output)
    owner=ProductionLiveBackend(_configuration(),output.stem+"-regression")
    metadata={"manifest":manifest["files"]["ag05_manifest"]["path"],"version":corpus["version"],
              "split":"heldout","mode":"regression"}
    latest={"status":"running","corpus":metadata,"evaluation_mode":"regression","scenarios":[]}
    def checkpoint(value):
        """每完成一条原子落盘，并保存原分母，异常不能删除已消费的样本。"""
        nonlocal latest
        latest={**value,"corpus":metadata,"evaluation_mode":"regression"}
        _atomic_json(output,latest)
    try:
        owner.start()
        report=run_live_scenarios(rows,owner,checkpoint=checkpoint)
        latest={**report,"corpus":metadata,"evaluation_mode":"regression"}
        _atomic_json(output,latest)
        latest["score"]=score_live_file(output,root/manifest["files"]["thresholds"]["path"])
        latest["status"]=latest["score"]["status"]
    except Exception as error:
        latest["status"]="interrupted";latest["interruption"]={"type":type(error).__name__,"code":getattr(error,"code",None)}
    finally:
        owner.close();_atomic_json(output,latest)
    return latest
