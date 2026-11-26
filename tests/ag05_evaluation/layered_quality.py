"""AG05 四层既有质量回归的验收 v2 动作驱动。

``execute`` 动作用当前候选运行 intent13、任务生命周期和目标恢复，或严格复用未受影响
的 context 120 原始证据；``verify`` 动作再独立核固定分母和原评分器结论。所有路径来自
验收执行器注入的证据根，私有配置只通过环境变量传入且不写入结果。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
LAYERS = ("intent13", "context", "task-lifecycle", "goal-recovery")
RESULT_NAMES = {
    "intent13": "intent13-current.json",
    "context": "context-reused.json",
    "task-lifecycle": "task-lifecycle-diagnostic.json",
    "goal-recovery": "goal-recovery-diagnostic.json",
}


def validate_layer_result(layer: str, document: dict[str, Any]) -> dict[str, Any]:
    """校验一层固定分母和原评分器通过值，失败时拒绝生成动作通过证据。"""
    if layer == "intent13":
        total = document.get("metrics", {}).get("total")
        passed = document.get("metrics", {}).get("passed") is True
    elif layer == "context":
        total = document.get("metrics", {}).get("scenarios")
        passed = document.get("online") is True and document.get("metrics", {}).get("passed") is True
    elif layer in {"task-lifecycle", "goal-recovery"}:
        total = document.get("total")
        passed = document.get("completed") == total and document.get("metrics", {}).get("passed") is True
    else:
        raise ValueError("未知 AG05 分层质量动作")
    expected = 80 if layer == "goal-recovery" else 120
    if total != expected:
        raise ValueError(f"{layer} 固定分母不完整")
    if not passed:
        raise ValueError(f"{layer} 质量门槛未通过")
    return {"layer": layer, "total": expected, "passed": True}


def _evidence_root() -> Path:
    """读取受信执行器注入的候选证据根，缺失时拒绝猜测当前目录。"""
    raw = os.environ.get("ACCEPTANCE_EVIDENCE_ROOT")
    if not raw:
        raise ValueError("缺少 ACCEPTANCE_EVIDENCE_ROOT")
    return Path(raw).resolve()


def _artifact_dir() -> Path:
    """返回 AG05-09 四层质量原始产物目录并确保存在。"""
    target = _evidence_root() / "artifacts" / "ag05-09"
    target.mkdir(parents=True, exist_ok=True)
    return target


def _required_path(name: str) -> Path:
    """读取必需环境路径；不把文件正文或密钥写入日志。"""
    raw = os.environ.get(name)
    if not raw:
        raise ValueError(f"缺少 {name}")
    path = Path(raw).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"{name} 指向的文件不存在")
    return path


def _run_module(arguments: list[str], *, extra_env: dict[str, str] | None = None) -> None:
    """以参数数组运行已注册 Python 模块；非零退出直接阻止本层动作通过。"""
    environment = os.environ.copy()
    environment.update(extra_env or {})
    completed = subprocess.run(
        [sys.executable, *arguments],
        cwd=ROOT,
        env=environment,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(f"分层质量运行器失败，退出码 {completed.returncode}")


def _preserved_origin(layer: str, target: Path, selection_path: Path) -> str:
    """读取同一结果已有的真实来源，避免 v2 重核时覆盖新运行或限定复用事实。"""
    if not target.is_file() or not selection_path.is_file():
        return "existing_current_candidate_result" if target.is_file() else "new_run"
    try:
        previous = json.loads(selection_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return "existing_current_candidate_result"
    # 只有层、结果文件和通过状态都一致，才允许沿用先前已经固定的来源分类。
    origin = previous.get("origin")
    if (
        previous.get("layer") == layer
        and previous.get("result") == target.name
        and previous.get("passed") is True
        and origin in {"new_run", "reused_unaffected"}
    ):
        return str(origin)
    return "existing_current_candidate_result"


def execute_layer(layer: str) -> dict[str, Any]:
    """运行当前候选或执行严格 context 复用，并返回脱敏选择记录。"""
    artifact_dir = _artifact_dir()
    target = artifact_dir / RESULT_NAMES[layer]
    selection_path = artifact_dir / f"{layer}-execution.json"
    origin = _preserved_origin(layer, target, selection_path)
    if not target.is_file() and layer == "intent13":
        _run_module(
            [
                "-m",
                "tests.intent13_current_quality",
                "--output",
                str(target),
                "--model-env",
                str(_required_path("AG05_MODEL_ENV")),
                "--baseline",
                str(_required_path("AG05_INTENT13_BASELINE")),
            ]
        )
    elif not target.is_file() and layer == "context":
        source = _required_path("AG05_CONTEXT_RESULT")
        document = json.loads(source.read_text(encoding="utf-8"))
        # 只在当前策略字节身份与首次结果完全一致时复用，避免“历史曾通过”替代变更后的实测。
        from tests.run_context_coreference_evaluation import policy_fingerprint
        import yaml

        config = yaml.safe_load((ROOT / "config/context_coreference_evaluation.yaml").read_text(encoding="utf-8"))
        if document.get("policy") != policy_fingerprint(config):
            raise ValueError("context 当前策略身份变化，禁止复用历史 120 结果")
        shutil.copyfile(source, target)
        origin = "reused_unaffected"
    elif not target.is_file() and layer == "task-lifecycle":
        _run_module(
            [
                "-m",
                "tests.run_task_lifecycle_online",
                "--manifest",
                str(ROOT / "tests/fixtures/task-lifecycle-online-r2/manifest.json"),
                "--split",
                "holdout",
                "--holdout-role",
                "diagnostic_replay",
                "--output",
                str(target),
            ],
            extra_env={"AG03_TASK_ONLINE_CONFIG": str(_required_path("AG03_TASK_ONLINE_CONFIG"))},
        )
    elif not target.is_file() and layer == "goal-recovery":
        _run_module(
            [
                "-m",
                "tests.run_goal_recovery_online",
                "--manifest",
                str(ROOT / "tests/fixtures/goal-recovery/manifest.json"),
                "--split",
                "holdout",
                "--holdout-role",
                "diagnostic_replay",
                "--config",
                str(_required_path("AG04_GOAL_ONLINE_CONFIG")),
                "--output",
                str(target),
            ]
        )
    document = json.loads(target.read_text(encoding="utf-8"))
    summary = validate_layer_result(layer, document)
    selection = {**summary, "origin": origin, "result": target.name}
    selection_path.write_text(json.dumps(selection, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return selection


def verify_layer(layer: str) -> dict[str, Any]:
    """独立读取 execute 产物并生成质量动作摘要，不能只相信前一动作退出码。"""
    result_path = _artifact_dir() / RESULT_NAMES[layer]
    if not result_path.is_file():
        raise FileNotFoundError(f"{layer} 缺少 execute 原始结果")
    document = json.loads(result_path.read_text(encoding="utf-8"))
    summary = validate_layer_result(layer, document)
    output = _artifact_dir() / f"{layer}-quality.json"
    output.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


def main() -> int:
    """执行单层单阶段；验收策略分别注册 execute 与 verify，便于证据索引追踪。"""
    parser = argparse.ArgumentParser(description="AG05 四层既有质量动作")
    parser.add_argument("--layer", choices=LAYERS, required=True)
    parser.add_argument("--mode", choices=("execute", "verify"), required=True)
    args = parser.parse_args()
    result = execute_layer(args.layer) if args.mode == "execute" else verify_layer(args.layer)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
