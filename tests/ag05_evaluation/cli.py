"""AG05 统一验收命令行入口。

当前阶段先提供不接触模型、服务和数据库的 V0 语料校验。后续任务会在同一受版本
控制入口中增加回放、真实链路、评分和性能子命令，避免任务清单携带任意命令文本。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

from tests.ag05_evaluation.corpus import load_corpus_bundle, validate_bundle
from tests.ag05_evaluation.adapters import structural_replay
from tests.ag05_evaluation.live import LiveContractViolation, run_live_scenarios, verify_live_run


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
    if arguments.command == "live":
        # 私有配置只通过环境变量提供路径，命令行和结果文件均不保存口令。
        import os
        from tests.ag05_evaluation.live_backend import ProductionLiveBackend, load_selected_scenarios

        config_value = os.getenv("AG05_E2E_CONFIG")
        if not config_value:
            raise SystemExit("缺少 AG05_E2E_CONFIG 私有配置路径")
        identifiers = None
        if arguments.ids_file:
            identifiers = [
                value.strip()
                for value in arguments.ids_file.read_text(encoding="utf-8").splitlines()
                if value.strip()
            ]
        scenarios, _ = load_selected_scenarios(arguments.manifest, arguments.split, identifiers)
        attempt = f"ag05-live-{arguments.split}-{int(__import__('time').time())}"
        backend = ProductionLiveBackend(Path(config_value), attempt)
        try:
            backend.start()
            report = run_live_scenarios(scenarios, backend)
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
        arguments.output.parent.mkdir(parents=True, exist_ok=True)
        arguments.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        print(json.dumps(report["verification"], ensure_ascii=False, sort_keys=True))
        return exit_code
    raise AssertionError(f"未处理的 AG05 子命令：{arguments.command}")


if __name__ == "__main__":
    raise SystemExit(main())
