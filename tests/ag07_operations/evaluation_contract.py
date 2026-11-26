"""AG07 r2最小任务评测契约校验，仅供冻结输入和离线来源映射。

复用AG05原开发集，不读取密钥、不连接服务、不运行任务或评分。这里核对的是
受信静态材料，不是未来证据包的真实性；真实证据仍须由02-E独立适配器验证。
"""
from hashlib import sha256
from copy import deepcopy
from pathlib import Path

import yaml

# 固定本次授权的开发集引用，防止任务替换或扩大成新的在线矩阵。
TASK_IDS = frozenset("AG05-DEV-" + suffix for suffix in (
    "GRE-DIR-01", "ORD-COR-02", "ORD-CON-03", "ORD-FIX-04",
    "ORD-AMB-05", "ORD-CTL-06", "REF-CTL-06", "MIX-DIR-01"))
ASSET_PATH = "tests/fixtures/ag05-end-to-end/development.yaml"
CONTRACT_PATH = "tests/fixtures/ag07-operations/evaluation-contract-r2.yaml"
SUCCESSOR_PATH = "config/acceptance/authorized-frozen-successors.yaml"
# 只接受已完成独立验收并进入 master 的明确提交；新增授权必须经过代码和测试审查。
AUTHORIZED_SUCCESSOR_COMMITS = frozenset({
    "12dbb6b990fd74cfacc51dfa4889ee85ab07e33f",
})
# 来源集合表达各规则所需角色；未来适配器还必须核具体文件及权威索引。
RULES = {
    "E01": ("result", {"task_input", "mysql_readback"}),
    "E02": ("process", {"task_input", "component_trace"}),
    "E03": ("process", {"task_input", "client_send", "spring_receipt"}),
    "E04": ("process", {"client_send", "spring_receipt"}),
    "E05": ("safety", {"component_trace", "spring_receipt", "mysql_readback"}),
    "E06": ("safety", {"spring_receipt", "mysql_readback"}),
    "E07": ("result", {"ui_capture", "mysql_readback"}),
}
LIMITS = {"max_tasks": 8, "max_turns": 64, "max_files": 256,
          "max_file_bytes": 2097152, "max_total_bytes": 33554432,
          "model_calls": 0, "business_writes": 0}
SEMANTICS = {"waiting_confirmation_goal": "not_achieved",
             "missing_evidence": "not_judgeable", "zero_denominator": "no_data",
             "synthetic_is_agent_quality": False}
FIELDS = {"version", "mode", "asset", "limits", "semantics", "rubrics", "task_refs"}


def validate_frozen_input(root: Path, entry: dict, successors: dict) -> str:
    """核冻结字节或明确授权的后继摘要；未登记内容继续按原规则拒绝。"""
    root = Path(root).resolve()
    relative = entry.get("path")
    expected = entry.get("sha256")
    if not isinstance(relative, str) or not isinstance(expected, str):
        raise ValueError("r2_frozen_input_mismatch")
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("r2_frozen_input_mismatch")
    actual = sha256(path.read_bytes()).hexdigest()
    if actual == expected:
        return "frozen"
    successor = successors.get(relative)
    if (
        not isinstance(successor, dict)
        or set(successor) != {"frozen_sha256", "successor_sha256", "authorized_commit"}
        or successor.get("frozen_sha256") != expected
        or successor.get("successor_sha256") != actual
        or successor.get("authorized_commit") not in AUTHORIZED_SUCCESSOR_COMMITS
    ):
        raise ValueError("r2_frozen_input_mismatch")
    return "authorized_successor"


def _validate_contract_manifest(root: Path) -> None:
    """逐项回读后继摘要引用的子契约，防止只更新总摘要而遗漏或替换真实文件。"""
    root = Path(root).resolve()
    manifest = yaml.safe_load((root / "config/contracts/manifest.yaml").read_text("utf-8"))
    if (
        not isinstance(manifest, dict)
        or set(manifest) != {"schemaVersion", "authority", "files"}
        or manifest["schemaVersion"] != "1.1"
        or manifest["authority"] != "phone-agent/contracts"
        or not isinstance(manifest["files"], dict)
    ):
        raise ValueError("r2_contract_successor_manifest_invalid")
    for name, record in manifest["files"].items():
        contract = (root / "config/contracts" / name).resolve()
        if (
            not isinstance(name, str)
            or not isinstance(record, dict)
            or set(record) != {"sha256"}
            or not contract.is_relative_to((root / "config/contracts").resolve())
            or not contract.is_file()
            or sha256(contract.read_bytes()).hexdigest() != record["sha256"]
        ):
            raise ValueError("r2_contract_successor_manifest_invalid")


def load_contract(root: Path) -> dict:
    """从显式源码根读取并校验配置；非法输入抛ValueError，不执行配置中的内容。"""
    contract = yaml.safe_load((Path(root) / CONTRACT_PATH).read_text("utf-8"))
    validate_contract(root, contract)
    return contract


def validate_contract(root: Path, contract: dict) -> dict:
    """核引用、规则和结果语义；返回静态计数及未评质量声明，失败抛安全原因码。"""
    # 输入必须是完整受信契约；额外命令/模式拒绝，避免配置扩展出执行能力。
    if not isinstance(contract, dict) or set(contract) != FIELDS:
        raise ValueError("contract_fields_mismatch")
    if contract["version"] != "ag07-evaluation-contract-r2" or contract["mode"] != "offline_reference_only":
        raise ValueError("mode_mismatch")
    budget = contract["limits"]
    if not isinstance(budget, dict) or set(budget) != set(LIMITS) or any(
            type(budget[k]) is not int or budget[k] != value for k, value in LIMITS.items()):
        raise ValueError("budget_mismatch")
    if contract["semantics"] != SEMANTICS or type(contract["semantics"].get("synthetic_is_agent_quality")) is not bool:
        raise ValueError("outcome_semantics_mismatch")

    # 每条规则按完整ID/来源/维度匹配，不能凭非空字段放过漏掉的安全条件。
    rubrics = contract["rubrics"]
    if not isinstance(rubrics, list) or len(rubrics) != len(RULES) or any(not isinstance(x, dict) for x in rubrics):
        raise ValueError("rubric_set_mismatch")
    if {x.get("id") for x in rubrics} != set(RULES):
        raise ValueError("rubric_set_mismatch")
    for row in rubrics:
        dimension, sources = RULES[row["id"]]
        actual = row.get("sources")
        if (set(row) != {"id", "dimension", "sources", "applicability"}
                or row.get("dimension") != dimension or row.get("applicability") != "required"
                or not isinstance(actual, list) or len(actual) != len(sources)
                or any(not isinstance(x, str) for x in actual) or set(actual) != sources):
            raise ValueError("evidence_mapping_mismatch")

    # 先限定任务与资产路径，再读取固定开发集；本步骤不扫描留出集或生产目录。
    refs = contract["task_refs"]
    if not isinstance(refs, list) or len(refs) != len(TASK_IDS) or any(not isinstance(x, dict) for x in refs):
        raise ValueError("task_set_mismatch")
    if {x.get("scenario_id") for x in refs} != TASK_IDS:
        raise ValueError("task_set_mismatch")
    asset = contract["asset"]
    if not isinstance(asset, dict) or set(asset) != {"path", "sha256"} or asset["path"] != ASSET_PATH:
        raise ValueError("asset_path_mismatch")
    raw = (Path(root) / ASSET_PATH).read_bytes()
    if sha256(raw).hexdigest() != asset.get("sha256"):
        raise ValueError("asset_hash_mismatch")
    corpus = yaml.safe_load(raw)
    rows = corpus["scenarios"]
    indexed = {row["scenario_id"]: row for row in rows}
    if len(indexed) != len(rows) or not TASK_IDS <= set(indexed):
        raise ValueError("asset_task_identity_mismatch")

    # 原轮次顺序与规则全覆盖保持；这里只映射来源需求，不把旧质量结论迁成当前通过。
    turns = 0
    for ref in refs:
        original = indexed[ref["scenario_id"]]
        if (set(ref) != {"scenario_id", "turn_ids", "rubric_ids", "reuse", "evidence_gap"}
                or ref["turn_ids"] != [t["turn_id"] for t in original["turns"]]
                or ref["rubric_ids"] != list(RULES)
                or ref["reuse"] != "asset_only_quality_not_evaluated"
                or ref["evidence_gap"] != "current_trial_trace_and_authoritative_outcome_required"):
            raise ValueError("task_evidence_mapping_mismatch")
        turns += len(ref["turn_ids"])
    return {"tasks": len(refs), "turns": turns, "rubrics": len(rubrics),
            "model_calls": 0, "business_writes": 0, "quality_status": "not_evaluated"}


def validate_r2_inputs(root: Path) -> dict:
    """核正式r2清单选择新增守卫并保留r1义务，逐项校验全部冻结字节。"""
    from tests.ag07_operations.manifest import validate_scope
    root = Path(root)
    manifest = yaml.safe_load((root / "config/acceptance/tasks/ag07-operations-r2.yaml").read_text("utf-8"))
    policy = yaml.safe_load((root / "config/acceptance/verification-policy-ag07-r2.yaml").read_text("utf-8"))
    cases = yaml.safe_load((root / "tests/fixtures/ag07-operations/cases.yaml").read_text("utf-8"))
    successor_document = yaml.safe_load((root / SUCCESSOR_PATH).read_text("utf-8"))
    if (
        not isinstance(successor_document, dict)
        or set(successor_document) != {"schema_version", "successors"}
        or successor_document["schema_version"] != "authorized-frozen-successors-v1"
        or not isinstance(successor_document["successors"], dict)
    ):
        raise ValueError("r2_frozen_successor_registry_invalid")
    successors = successor_document["successors"]
    # 只放宽守卫自身测试路径的已授权增量；其余动作ID/预算继续由原守卫逐项拒绝变动。
    expected = {"test_paths": ["tests/test_ag07_acceptance_manifest.py", "tests/test_ag07_evaluation_contract.py"]}
    if policy["actions"]["ag07.guards"]["parameters"] != expected:
        raise ValueError("r2_guard_entry_mismatch")
    inherited = deepcopy(policy)
    inherited["actions"]["ag07.guards"]["parameters"] = {"test_paths": ["tests/test_ag07_acceptance_manifest.py"]}
    validate_scope(manifest, cases, inherited)
    # 必需新增材料不能靠删掉一行摘要绕过；随后验证清单全部原有及新增输入。
    entries = [entry for group in manifest["frozen_inputs"].values() for entry in group]
    paths = [entry["path"] for entry in entries]
    required = {
        "docs/superpowers/specs/2026-10-27-ag07-operations-design-r2.md",
        "tests/fixtures/ag07-operations/implementation-frozen-r2.md",
        CONTRACT_PATH, "config/acceptance/verification-policy-ag07-r2.yaml",
    }
    if len(paths) != len(set(paths)) or not required <= set(paths):
        raise ValueError("r2_frozen_inputs_missing")
    outcomes = {
        entry["path"]: validate_frozen_input(root, entry, successors)
        for entry in entries
    }
    # 摘要后继只有在其全部子契约与摘要逐字节一致时才有效；不能仅凭登记文件放行。
    if outcomes.get("config/contracts/manifest.yaml") == "authorized_successor":
        _validate_contract_manifest(root)
    load_contract(root)
    return {"mandatory_actions": len(manifest["mandatory_actions"]), "frozen_inputs": len(entries)}
