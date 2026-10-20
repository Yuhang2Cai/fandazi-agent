"""AG05 统一验收命令行入口。

当前阶段先提供不接触模型、服务和数据库的 V0 语料校验。后续任务会在同一受版本
控制入口中增加回放、真实链路、评分和性能子命令，避免任务清单携带任意命令文本。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Mapping, Sequence

from tests.ag05_evaluation.corpus import load_corpus_bundle, validate_bundle
from tests.ag05_evaluation.adapters import structural_replay
from tests.ag05_evaluation.artifacts import (
    build_candidate_freeze,
    compose_heldout_regression,
    consume_heldout_freeze,
    score_live_file,
    validate_heldout_regression,
)
from tests.ag05_evaluation.live import LiveContractViolation, run_live_scenarios, verify_live_run


def _write_json(path: Path, value: dict[str, object]) -> None:
    """原子写入机器证据；进程中断时保留上一份完整 JSON，不留下半截报告。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    temporary.replace(path)


def _build_parser() -> argparse.ArgumentParser:
    """构造固定子命令和参数；未知参数由 argparse 直接拒绝。"""
    parser = argparse.ArgumentParser(description="AG05 端到端验收工具")
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate", help="校验冻结语料和文件摘要")
    validate.add_argument("manifest", type=Path, help="统一语料 manifest 路径")
    replay = commands.add_parser("replay", help="执行不触发业务写的结构回放")
    replay.add_argument("--manifest", required=True, type=Path, help="统一语料 manifest 路径")
    replay.add_argument("--output", required=True, type=Path, help="结构回放 JSON 输出路径")
    live = commands.add_parser("live", help="运行真实 Agent/Spring/MySQL 场景")
    live.add_argument("--manifest", required=True, type=Path, help="统一语料 manifest 路径")
    live.add_argument("--split", required=True, choices=("development", "calibration", "heldout"), help="冻结切分")
    live.add_argument("--ids-file", type=Path, help="可选的冻结场景 ID 列表")
    live.add_argument("--freeze", type=Path, help="严格留出使用的候选冻结文件")
    live.add_argument("--output", required=True, type=Path, help="真实观察 JSON 输出路径")
    regression = commands.add_parser("regress-heldout", help="复验已消费留出的全部首次失败项")
    regression.add_argument("--manifest", required=True, type=Path, help="统一语料 manifest 路径")
    regression.add_argument("--ids-file", required=True, type=Path, help="按首次顺序冻结的失败场景 ID")
    regression.add_argument("--first-run", required=True, type=Path, help="不可修改的首次留出报告")
    regression.add_argument("--first-score", required=True, type=Path, help="首次固定评分报告")
    regression.add_argument("--thresholds", required=True, type=Path, help="冻结质量门槛")
    regression.add_argument("--consumed", required=True, type=Path, help="首次消费原子标记")
    regression.add_argument("--output", required=True, type=Path, help="失败集合复验观察 JSON")
    combine = commands.add_parser("combine-heldout", help="组合首次成功项与确定性修复复验")
    combine.add_argument("--manifest", required=True, type=Path, help="统一语料 manifest 路径")
    combine.add_argument("--first-run", required=True, type=Path, help="不可修改的首次留出报告")
    combine.add_argument("--first-score", required=True, type=Path, help="首次固定评分报告")
    combine.add_argument("--thresholds", required=True, type=Path, help="冻结质量门槛")
    combine.add_argument("--consumed", required=True, type=Path, help="首次消费原子标记")
    combine.add_argument("--regression", required=True, type=Path, help="完整失败集合复验报告")
    combine.add_argument("--output", required=True, type=Path, help="修复后组合观察 JSON")
    score = commands.add_parser("score", help="按报告绑定的冻结切分计算联合分数")
    score.add_argument("--input", required=True, type=Path, help="真实观察 JSON")
    score.add_argument("--thresholds", required=True, type=Path, help="冻结质量门槛")
    score.add_argument("--output", required=True, type=Path, help="评分 JSON 输出路径")
    freeze = commands.add_parser("freeze", help="冻结双仓候选并生成留出未消费封条")
    freeze.add_argument("--manifest", required=True, type=Path, help="统一语料 manifest")
    freeze.add_argument("--agent-root", required=True, type=Path, help="Agent 仓库根目录")
    freeze.add_argument("--phone-root", required=True, type=Path, help="Phone 仓库根目录")
    freeze.add_argument("--development", required=True, type=Path, help="development 原始报告")
    freeze.add_argument("--calibration", required=True, type=Path, help="calibration 原始报告")
    freeze.add_argument("--output", required=True, type=Path, help="候选冻结 JSON")
    freeze.add_argument("--heldout-seal", required=True, type=Path, help="留出未消费封条 JSON")
    performance = commands.add_parser("performance", help="运行 master/candidate 固定在线性能矩阵")
    performance.add_argument("--manifest", required=True, type=Path, help="统一语料 manifest 路径")
    performance.add_argument("--control-ref", required=True, help="Agent 与 Phone 仓库中的控制 ref")
    performance.add_argument("--candidate-ref", required=True, help="Agent 与 Phone 仓库中的候选 ref")
    performance.add_argument("--output", required=True, type=Path, help="不可覆盖的原始性能 JSON")
    return parser


def _validate(manifest_path: Path) -> dict[str, object]:
    """验证原始摘要、Schema、分母和切分隔离并返回稳定摘要。"""
    bundle, manifest = load_corpus_bundle(manifest_path)
    summary = validate_bundle(bundle, expected_counts=manifest["counts"])
    return {
        "version": manifest["version"],
        "total": summary.total,
        "split_counts": dict(summary.split_counts),
        "status": "passed",
    }


def main(argv: Sequence[str] | None = None) -> int:
    """执行指定子命令并将机器可读 JSON 写到标准输出。"""
    arguments = _build_parser().parse_args(argv)
    if arguments.command == "validate":
        # ensure_ascii=False 保留中文错误上下文，sort_keys 固定证据文本顺序。
        print(json.dumps(_validate(arguments.manifest), ensure_ascii=False, sort_keys=True))
        return 0
    if arguments.command == "replay":
        bundle, manifest = load_corpus_bundle(arguments.manifest)
        validate_bundle(bundle, expected_counts=manifest["counts"])
        report = structural_replay(bundle)
        arguments.output.parent.mkdir(parents=True, exist_ok=True)
        arguments.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        print(json.dumps({"status": "passed", "total": report["total"]}, ensure_ascii=False))
        return 0
    if arguments.command == "combine-heldout":
        report = compose_heldout_regression(
            arguments.manifest,
            arguments.first_run,
            arguments.first_score,
            arguments.thresholds,
            arguments.consumed,
            arguments.regression,
        )
        _write_json(arguments.output, report)
        print(json.dumps({"status": "composed", "total": len(report["scenarios"])}, ensure_ascii=False))
        return 0
    if arguments.command in {"live", "regress-heldout"}:
        regression_plan: Mapping[str, object] | None = None
        split = "heldout" if arguments.command == "regress-heldout" else arguments.split
        # 严格留出必须完整顺序消费；先拒绝选样或缺冻结，再读取私有配置和 heldout 正文。
        if arguments.command == "regress-heldout":
            if arguments.output.exists():
                raise SystemExit("heldout 失败集合复验输出已存在，禁止覆盖")
            identifiers = [
                value.strip()
                for value in arguments.ids_file.read_text(encoding="utf-8").splitlines()
                if value.strip()
            ]
            regression_plan = validate_heldout_regression(
                arguments.manifest,
                arguments.first_run,
                arguments.first_score,
                arguments.thresholds,
                arguments.consumed,
                identifiers,
            )
        elif split == "heldout":
            if arguments.ids_file is not None:
                raise SystemExit("heldout 禁止 ids-file 子集选择")
            if arguments.freeze is None:
                raise SystemExit("heldout 必须提供 candidate freeze")
            if arguments.output.exists():
                raise SystemExit("heldout 首次运行输出已存在，禁止覆盖")
        elif arguments.freeze is not None:
            raise SystemExit("candidate freeze 只允许用于 heldout")
        # 私有配置只通过环境变量提供路径，命令行和结果文件均不保存口令。
        import os
        from tests.ag05_evaluation.live_backend import ProductionLiveBackend, load_selected_scenarios

        config_value = os.getenv("AG05_E2E_CONFIG")
        if not config_value:
            raise SystemExit("缺少 AG05_E2E_CONFIG 私有配置路径")
        attempt = f"ag05-live-{split}-{int(__import__('time').time())}"
        backend = ProductionLiveBackend(Path(config_value), attempt)
        consumption: Mapping[str, object] | None = None
        if arguments.command == "live" and split == "heldout":
            # 候选、双仓和 seal 全部核对后先排他写消费起点，成功后才允许装载正文。
            marker_path = arguments.output.parent / "heldout-consumed.json"
            consumption = consume_heldout_freeze(
                arguments.manifest,
                arguments.freeze,
                backend.environment.root,
                backend.environment.phone,
                marker_path,
            )
        if arguments.command == "live":
            identifiers = None
        if arguments.command == "live" and arguments.ids_file:
            identifiers = [
                value.strip()
                for value in arguments.ids_file.read_text(encoding="utf-8").splitlines()
                if value.strip()
            ]
        scenarios, corpus_manifest = load_selected_scenarios(arguments.manifest, split, identifiers)
        # 语料身份在运行前固定；检查点和最终报告使用同一绑定，不能在异常后另选切分。
        try:
            manifest_value = arguments.manifest.resolve().relative_to(Path.cwd().resolve()).as_posix()
        except ValueError:
            manifest_value = arguments.manifest.resolve().as_posix()
        corpus = {
            "manifest": manifest_value,
            "version": corpus_manifest["version"],
            "split": split,
        }
        if regression_plan is not None:
            # 复验报告明确绑定不可修改的首次证据；它不能被误称为新的首次留出运行。
            corpus.update({key: regression_plan[key] for key in (
                "mode", "first_run_sha256", "first_score_sha256", "consumed_sha256"
            )})
        if consumption is not None:
            # 报告只绑定消费摘要，不复制 seal 或 heldout 正文。
            corpus["consumption"] = {
                "state": consumption["state"],
                "candidate_freeze_sha256": consumption["candidate_freeze_sha256"],
                "heldout_seal_sha256": consumption["heldout_seal_sha256"],
            }
        latest_checkpoint: dict[str, object] | None = None

        def persist_checkpoint(value: Mapping[str, object]) -> None:
            """每个场景边界原子保存原始观察；只附加环境身份和冻结语料版本。"""
            nonlocal latest_checkpoint
            checkpoint = dict(value)
            checkpoint["environment"] = dict(backend.describe())
            checkpoint["corpus"] = dict(corpus)
            latest_checkpoint = checkpoint
            _write_json(arguments.output, checkpoint)

        try:
            backend.start()
            report = run_live_scenarios(scenarios, backend, checkpoint=persist_checkpoint)
        except Exception as error:
            # 外部服务或驱动异常不能吞掉已完成观察，也不能把异常正文、URL 或请求内容写入报告。
            report = dict(latest_checkpoint or {
                "status": "interrupted",
                "environment": {},
                "corpus": dict(corpus),
                "progress": {
                    "completed": 0,
                    "total": len(scenarios),
                    "current_scenario_id": None,
                    "stage": "backend_start",
                },
                "scenarios": [],
            })
            report["status"] = "interrupted"
            interruption = dict(report.get("interruption", {}))
            interruption.setdefault("type", type(error).__name__)
            if isinstance(error, LiveContractViolation):
                interruption.setdefault("code", error.code)
            report["interruption"] = interruption
            progress = report.get("progress", {})
            position = progress.get("current_scenario_id") if isinstance(progress, dict) else None
            stage = progress.get("stage") if isinstance(progress, dict) else None
            reason = interruption.get("code") or interruption["type"]
            report["verification"] = {
                "status": "failed",
                "code": "execution_interrupted",
                "detail": f"{position or 'unknown'}:{stage or 'unknown'}:{reason}",
            }
            exit_code = 2
        else:
            report["corpus"] = dict(corpus)
            try:
                report["verification"] = verify_live_run(scenarios, report)
                exit_code = 0
            except LiveContractViolation as error:
                # 原始观察必须先落盘；验收失败不能删除样本或只输出成功子集。
                report["verification"] = {
                    "status": "failed",
                    "code": error.code,
                    "detail": error.detail,
                }
                exit_code = 2
        finally:
            backend.close()
        _write_json(arguments.output, report)
        print(json.dumps(report["verification"], ensure_ascii=False, sort_keys=True))
        return exit_code
    if arguments.command == "score":
        report = score_live_file(arguments.input, arguments.thresholds)
        arguments.output.parent.mkdir(parents=True, exist_ok=True)
        arguments.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        print(json.dumps({"status": report["status"], "total": report["scenario_success"]["denominator"]}, ensure_ascii=False))
        return 0 if report["status"] == "passed" else 2
    if arguments.command == "freeze":
        freeze, seal = build_candidate_freeze(
            arguments.manifest,
            arguments.agent_root,
            arguments.phone_root,
            arguments.development,
            arguments.calibration,
        )
        arguments.output.parent.mkdir(parents=True, exist_ok=True)
        arguments.heldout_seal.parent.mkdir(parents=True, exist_ok=True)
        arguments.output.write_text(
            json.dumps(freeze, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        # 候选文件摘要在写入后计算，封条不包含任何 heldout 正文或逐例标签。
        import hashlib

        seal["candidate_freeze_sha256"] = hashlib.sha256(arguments.output.read_bytes()).hexdigest()
        arguments.heldout_seal.write_text(
            json.dumps(seal, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        print(json.dumps({"status": "frozen", "heldout_state": "unconsumed"}, ensure_ascii=False))
        return 0
    if arguments.command == "performance":
        # 性能模块延迟导入；普通语料校验不会加载 psutil、构建隔离源码或读取私有配置。
        from tests.ag05_evaluation.performance import run_online_performance

        report = run_online_performance(
            arguments.manifest,
            arguments.control_ref,
            arguments.candidate_ref,
            arguments.output,
        )
        score = report["score"]
        print(
            json.dumps(
                {
                    "status": score["status"],
                    "complete": score["complete"],
                    "failure_codes": score["failure_codes"],
                },
                ensure_ascii=False,
                sort_keys=True,
            )
        )
        return 0 if score["passed"] else 2
    raise AssertionError(f"未处理的 AG05 子命令：{arguments.command}")


if __name__ == "__main__":
    raise SystemExit(main())
