"""AG07 r2评测契约守卫测试，防止省略规则、伪造来源或放宽离线边界。

只读既有开发集，不执行任务；本组通过仅证明契约校验，不证明Agent质量。
"""
from copy import deepcopy
from hashlib import sha256
import importlib
from pathlib import Path
import socket

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def material():
    """明确缺失模块的红测原因，再读取受信配置，避免导入错误冒充有效红测。"""
    assert (ROOT / "tests/ag07_operations/evaluation_contract.py").is_file(), "尚未实现r2评测契约守卫"
    module = importlib.import_module("tests.ag07_operations.evaluation_contract")
    contract = yaml.safe_load((ROOT / "tests/fixtures/ag07-operations/evaluation-contract-r2.yaml").read_text("utf-8"))
    return module, contract


def test_frozen_refs_are_complete_and_no_network_is_used(monkeypatch):
    """引用8任务并保留全部7规则；阻断socket，避免只读映射意外启动在线评测。"""
    module, contract = material()
    def forbidden(*args, **kwargs):
        """任何网络发送都使当前离线验收失败。"""
        raise AssertionError("离线契约禁止网络")
    monkeypatch.setattr(socket, "socket", forbidden)
    result = module.validate_contract(ROOT, contract)
    assert result == {"tasks": 8, "turns": 10, "rubrics": 7, "model_calls": 0,
                      "business_writes": 0, "quality_status": "not_evaluated"}
    assert module.load_contract(ROOT) == contract


@pytest.mark.parametrize("fault,code", [
    ("missing_rule", "rubric_set_mismatch"),
    ("duplicate_case", "task_set_mismatch"),
    ("unknown_case", "task_set_mismatch"),
    ("changed_hash", "asset_hash_mismatch"),
    ("relaxed_budget", "budget_mismatch"),
    ("missing_source", "evidence_mapping_mismatch"),
    ("fake_business_source", "evidence_mapping_mismatch"),
    ("goal_equals_handling", "outcome_semantics_mismatch"),
    ("live_mode", "mode_mismatch"),
    ("extra_command", "contract_fields_mismatch"),
])
def test_mutated_contract_cannot_weaken_frozen_checks(fault, code):
    """逐项篡改必须被明确拒绝，防止改金标、漏安全或将等待确认当业务完成。"""
    module, contract = material()
    changed = deepcopy(contract)
    if fault == "missing_rule":
        changed["rubrics"].pop()
    elif fault == "duplicate_case":
        changed["task_refs"].append(deepcopy(changed["task_refs"][0]))
    elif fault == "unknown_case":
        changed["task_refs"][0]["scenario_id"] = "AG05-DEV-NOT-EXIST"
    elif fault == "changed_hash":
        changed["asset"]["sha256"] = "0" * 64
    elif fault == "relaxed_budget":
        changed["limits"]["max_tasks"] = 9
    elif fault == "missing_source":
        changed["rubrics"][0]["sources"] = []
    elif fault == "fake_business_source":
        changed["rubrics"][0]["sources"] = ["response_claim"]
    elif fault == "goal_equals_handling":
        changed["semantics"]["waiting_confirmation_goal"] = "achieved"
    elif fault == "live_mode":
        changed["mode"] = "live"
    else:
        changed["command"] = "run-anything"
    with pytest.raises(ValueError, match=code):
        module.validate_contract(ROOT, changed)


def test_asset_drift_is_rejected_even_if_filename_is_unchanged(tmp_path):
    """同名文件内容变化必须拒绝；版本接近不构成合法复用。"""
    module, contract = material()
    destination = tmp_path / contract["asset"]["path"]
    destination.parent.mkdir(parents=True)
    destination.write_text("scenarios: []", encoding="utf-8")
    with pytest.raises(ValueError, match="asset_hash_mismatch"):
        module.validate_contract(tmp_path, contract)


def test_r2_action_guard_requires_new_contract_and_original_obligations():
    """r2必须选择新增守卫且保留全部旧义务，不能用r1清单悄悄闭合r2。"""
    module, _ = material()
    assert hasattr(module, "validate_r2_inputs"), "尚缺r2执行清单与冻结校验"
    assert module.validate_r2_inputs(ROOT)["mandatory_actions"] == 15


def test_authorized_frozen_successor_still_rejects_unregistered_bytes(tmp_path):
    """后续已批准契约可登记为后继，但任何未登记字节仍必须触发冻结失败。"""
    module, _ = material()
    target = tmp_path / "config/contracts/manifest.yaml"
    target.parent.mkdir(parents=True)
    target.write_text("schemaVersion: '1.1'\n", encoding="utf-8")
    frozen_hash = "1" * 64
    entry = {"path": "config/contracts/manifest.yaml", "sha256": frozen_hash}
    successors = {
        entry["path"]: {
            "frozen_sha256": frozen_hash,
            "successor_sha256": sha256(target.read_bytes()).hexdigest(),
            "authorized_commit": "12dbb6b990fd74cfacc51dfa4889ee85ab07e33f",
        }
    }
    assert module.validate_frozen_input(tmp_path, entry, successors) == "authorized_successor"
    target.write_text("schemaVersion: tampered\n", encoding="utf-8")
    with pytest.raises(ValueError, match="r2_frozen_input_mismatch"):
        module.validate_frozen_input(tmp_path, entry, successors)
