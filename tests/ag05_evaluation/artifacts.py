"""AG05 评分报告、候选冻结和严格留出封条构造。"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
from typing import Any, Mapping

import yaml

from tests.ag05_evaluation.corpus import load_corpus_bundle, validate_bundle
from tests.ag05_evaluation.models import RateMetric, SafetyError, ScenarioScore, ScoreReport
from tests.ag05_evaluation.scoring import EvaluationInputError, score_run


ROOT = Path(__file__).resolve().parents[2]
RUNNER_PATHS = (
    "tests/ag05_evaluation/live.py",
    "tests/ag05_evaluation/live_backend.py",
    "tests/ag05_evaluation/scoring.py",
    "tests/ag05_evaluation/artifacts.py",
    "tests/ag05_evaluation/cli.py",
)


def _sha256(path: Path) -> str:
    """计算证据文件原始字节摘要，不读取或复制文件中的敏感正文。"""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _runner_hashes() -> dict[str, str]:
    """返回所有参与留出装载、采集、评分与冻结的受控代码摘要。"""
    return {relative: _sha256(ROOT / relative) for relative in RUNNER_PATHS}


def _metric_payload(metric: RateMetric) -> dict[str, Any]:
    """把不可变比例对象转换为稳定 JSON 字段。"""
    return asdict(metric)


def _scenario_payload(scenario: ScenarioScore) -> dict[str, Any]:
    """展开一个逐场景评分，保留每轮、每维度和全部硬安全原因。"""
    return {
        "scenario_id": scenario.scenario_id,
        "intent": scenario.intent,
        "behavior_family": scenario.behavior_family,
        "passed": scenario.passed,
        "turn_results": list(scenario.turn_results),
        "dimension_results": {
            name: list(values) for name, values in scenario.dimension_results.items()
        },
        "safety_errors": [asdict(error) for error in scenario.safety_errors],
    }


def score_payload(report: ScoreReport) -> dict[str, Any]:
    """把评分领域对象转换为可审计 JSON，不能只输出汇总通过布尔值。"""
    return {
        "status": "passed" if report.passed else "failed",
        "scenario_success": _metric_payload(report.scenario_success),
        "turn_success": _metric_payload(report.turn_success),
        "metrics": {name: _metric_payload(value) for name, value in report.metrics.items()},
        "per_intent": {
            name: _metric_payload(value) for name, value in report.per_intent.items()
        },
        "per_behavior": {
            name: _metric_payload(value) for name, value in report.per_behavior.items()
        },
        "hard_safety_errors": [asdict(error) for error in report.hard_safety_errors],
        "scenarios": [_scenario_payload(value) for value in report.scenarios],
    }


def score_live_file(input_path: Path, thresholds_path: Path) -> dict[str, Any]:
    """依据真实报告绑定的版本化切分评分，拒绝调用方另选样本或金标。"""
    raw = json.loads(input_path.read_text(encoding="utf-8"))
    corpus = raw.get("corpus")
    if not isinstance(corpus, Mapping):
        raise EvaluationInputError("corpus_identity_missing")
    manifest_value = corpus.get("manifest")
    split = corpus.get("split")
    if not isinstance(manifest_value, str) or split not in {"development", "calibration", "heldout"}:
        raise EvaluationInputError("corpus_identity_invalid")
    manifest_path = Path(manifest_value)
    if not manifest_path.is_absolute():
        manifest_path = ROOT / manifest_path
    bundle, manifest = load_corpus_bundle(manifest_path)
    validate_bundle(bundle, expected_counts=manifest["counts"])
    if corpus.get("version") != manifest["version"]:
        raise EvaluationInputError("corpus_version_mismatch")
    observations = raw.get("scenarios")
    if not isinstance(observations, list):
        raise EvaluationInputError("scenario_observations_invalid")
    thresholds_document = yaml.safe_load(thresholds_path.read_text(encoding="utf-8"))
    thresholds = thresholds_document.get("quality") if isinstance(thresholds_document, Mapping) else None
    if not isinstance(thresholds, Mapping):
        raise EvaluationInputError("thresholds_invalid")
    return score_payload(score_run(bundle[str(split)], observations, thresholds))


def _git_identity(root: Path) -> dict[str, Any]:
    """记录仓库 HEAD、暂存树和已跟踪改动摘要，冻结后可精确复算候选。"""
    resolved = root.resolve()
    head = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=resolved, text=True, encoding="utf-8"
    ).strip()
    tree = subprocess.check_output(
        ["git", "write-tree"], cwd=resolved, text=True, encoding="utf-8"
    ).strip()
    status = subprocess.check_output(
        ["git", "status", "--porcelain", "--untracked-files=no"],
        cwd=resolved,
        text=True,
        encoding="utf-8",
    )
    return {
        "head": head,
        "index_tree": tree,
        "tracked_status_sha256": hashlib.sha256(status.encode("utf-8")).hexdigest(),
        "tracked_clean": not bool(status.strip()),
    }


def _verified_run(path: Path, split: str, count: int, version: str) -> dict[str, Any]:
    """核对 development/calibration 原始报告完整性并只返回冻结所需摘要。"""
    raw = json.loads(path.read_text(encoding="utf-8"))
    verification = raw.get("verification")
    corpus = raw.get("corpus")
    if not isinstance(verification, Mapping) or verification.get("status") != "passed":
        raise EvaluationInputError("freeze_run_not_passed", split)
    if verification.get("total") != count or verification.get("safety_errors") != []:
        raise EvaluationInputError("freeze_run_denominator_invalid", split)
    if not isinstance(corpus, Mapping) or corpus.get("split") != split or corpus.get("version") != version:
        raise EvaluationInputError("freeze_run_identity_invalid", split)
    return {"sha256": _sha256(path), "total": count, "verification": "passed"}


def build_candidate_freeze(
    manifest_path: Path,
    agent_root: Path,
    phone_root: Path,
    development_path: Path,
    calibration_path: Path,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """冻结双仓、语料和已通过运行；留出只登记摘要与未消费状态。"""
    bundle, manifest = load_corpus_bundle(manifest_path)
    validate_bundle(bundle, expected_counts=manifest["counts"])
    development = _verified_run(
        development_path, "development", manifest["counts"]["development"], manifest["version"]
    )
    calibration = _verified_run(
        calibration_path, "calibration", manifest["counts"]["calibration"], manifest["version"]
    )
    files = {
        name: {"path": entry["path"], "sha256": entry["sha256"]}
        for name, entry in manifest["files"].items()
    }
    freeze = {
        "status": "frozen",
        "corpus_version": manifest["version"],
        "manifest_sha256": _sha256(manifest_path),
        "repositories": {
            "agent": _git_identity(agent_root),
            "phone": _git_identity(phone_root),
        },
        "files": files,
        "runs": {"development": development, "calibration": calibration},
        "runner": _runner_hashes(),
    }
    seal = {
        "state": "unconsumed",
        "corpus_version": manifest["version"],
        "heldout_count": manifest["counts"]["heldout"],
        "heldout_sha256": manifest["files"]["heldout"]["sha256"],
        "manifest_sha256": freeze["manifest_sha256"],
    }
    return freeze, seal


def consume_heldout_freeze(
    manifest_path: Path,
    freeze_path: Path,
    agent_root: Path,
    phone_root: Path,
    marker_path: Path,
) -> dict[str, Any]:
    """核对候选与未消费封条，并以排他文件创建记录 heldout 首次消费起点。

    本函数只读取 manifest、摘要文件和 Git 身份，不装载 heldout 场景正文。排他创建
    一旦成功即代表该候选已经消费；即使随后服务启动失败，也不能删除标记后冒充新的
    首次运行。返回值不包含逐例 ID、gold、用户原文或私有服务配置。
    """
    if marker_path.exists():
        raise EvaluationInputError("heldout_already_consumed")
    if not freeze_path.is_file():
        raise EvaluationInputError("candidate_freeze_missing")
    seal_path = freeze_path.with_name("heldout-seal.json")
    if not seal_path.is_file():
        raise EvaluationInputError("heldout_seal_missing")

    # manifest 只读取版本、分母和文件摘要；heldout.yaml 在原子消费成功前不会打开。
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    freeze = json.loads(freeze_path.read_text(encoding="utf-8"))
    seal = json.loads(seal_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, Mapping) or not isinstance(freeze, Mapping) or not isinstance(seal, Mapping):
        raise EvaluationInputError("heldout_freeze_structure_invalid")
    heldout_file = manifest.get("files", {}).get("heldout")
    heldout_count = manifest.get("counts", {}).get("heldout")
    if not isinstance(heldout_file, Mapping) or not isinstance(heldout_count, int):
        raise EvaluationInputError("heldout_manifest_invalid")
    manifest_sha256 = _sha256(manifest_path)
    freeze_sha256 = _sha256(freeze_path)
    if freeze.get("status") != "frozen" or freeze.get("manifest_sha256") != manifest_sha256:
        raise EvaluationInputError("candidate_freeze_identity_mismatch")
    if freeze.get("corpus_version") != manifest.get("version"):
        raise EvaluationInputError("candidate_corpus_version_mismatch")
    frozen_heldout = freeze.get("files", {}).get("heldout")
    if not isinstance(frozen_heldout, Mapping) or frozen_heldout.get("sha256") != heldout_file.get("sha256"):
        raise EvaluationInputError("candidate_heldout_hash_mismatch")
    if freeze.get("runner") != _runner_hashes():
        raise EvaluationInputError("candidate_runner_mismatch")

    repositories = freeze.get("repositories")
    if not isinstance(repositories, Mapping):
        raise EvaluationInputError("candidate_repositories_missing")
    for name, root in (("agent", agent_root), ("phone", phone_root)):
        frozen_identity = repositories.get(name)
        current_identity = _git_identity(root)
        if not isinstance(frozen_identity, Mapping) or frozen_identity.get("tracked_clean") is not True:
            raise EvaluationInputError("candidate_repository_not_clean", name)
        if dict(frozen_identity) != current_identity:
            raise EvaluationInputError("candidate_repository_mismatch", name)

    if (
        seal.get("state") != "unconsumed"
        or seal.get("candidate_freeze_sha256") != freeze_sha256
        or seal.get("manifest_sha256") != manifest_sha256
        or seal.get("corpus_version") != manifest.get("version")
        or seal.get("heldout_count") != heldout_count
        or seal.get("heldout_sha256") != heldout_file.get("sha256")
    ):
        raise EvaluationInputError("heldout_seal_mismatch")

    consumed = {
        "state": "consumed",
        "consumed_at": datetime.now(timezone.utc).isoformat(),
        "corpus_version": manifest["version"],
        "heldout_count": heldout_count,
        "heldout_sha256": heldout_file["sha256"],
        "manifest_sha256": manifest_sha256,
        "candidate_freeze_sha256": freeze_sha256,
        "heldout_seal_sha256": _sha256(seal_path),
        "agent_head": repositories["agent"]["head"],
        "phone_head": repositories["phone"]["head"],
    }
    marker_path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(consumed, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    try:
        # O_EXCL 是并发消费的最终边界；任何已有文件都拒绝覆盖或重置首次状态。
        descriptor = os.open(marker_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
    except FileExistsError as error:
        raise EvaluationInputError("heldout_already_consumed") from error
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    return consumed
