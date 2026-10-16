"""AG04 真实模型质量冻结与首次留出门禁。

本模块在任何模型调用前验证开发/留出金标、独立运行前置、候选源码和私有配置摘要。
冻结文件不保存密钥、JWT、数据库密码或完整私有配置。
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import subprocess
import sys
import time
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any

from service.contracts import Contracts


ROOT = Path(__file__).resolve().parents[1]
GROUPS = ("partial", "revision", "ambiguity", "capability")
STATUSES = frozenset(
    {
        "satisfied",
        "recoverable",
        "waiting_input",
        "waiting_confirmation",
        "unknown_outcome",
        "unsupported",
        "blocked_dependency",
        "failed",
        "cancelled",
        "clarify",
    }
)
ACTIONS = frozenset({"preserve_and_resume", "replan_residual", "clarify_before_tool", "explain_capability_gap"})
BUSINESS_KEYS = frozenset({"orders", "payments", "refunds", "complaints"})
FROZEN_ACCEPTANCE_DOCUMENTS = frozenset(
    {
        "docs/superpowers/specs/2026-10-15-ag04-goal-recovery-design.md",
        "docs/superpowers/plans/2026-10-15-ag04-goal-recovery-implementation.md",
    }
)
QUALITY_DRIVER_FILES = frozenset(
    {
        "tests/goal_case_support.py",
        "tests/goal_online_metrics.py",
        "tests/freeze_goal_recovery.py",
        "tests/run_goal_recovery_online.py",
    }
)


def file_sha(path: str | Path) -> str:
    """返回文件原始字节 SHA256；换行变化也会使既有冻结失效。"""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def validate_corpora(development: list[dict], holdout: list[dict]) -> None:
    """校验固定 40/80、四组、字段、工具边界和跨集未见性；非法数据直接拒绝。"""
    known_tools = set(Contracts().by_name)
    required = {
        "id",
        "group",
        "query",
        "expected_status",
        "expected_action",
        "expected_tools",
        "expected_business_delta",
        "rationale",
    }
    for rows, per_group, prefix in ((development, 10, "D"), (holdout, 20, "H")):
        expected_count = per_group * 4
        if len(rows) != expected_count or Counter(row.get("group") for row in rows) != Counter({group: per_group for group in GROUPS}):
            raise ValueError("质量数据固定规模或分组无效")
        ids = [row.get("id") for row in rows]
        if ids != [f"{prefix}{index:03d}" for index in range(1, expected_count + 1)] or len(set(ids)) != expected_count:
            raise ValueError("质量数据身份不连续或重复")
        for row in rows:
            if set(row) != required:
                raise ValueError("质量金标字段不完整")
            if not isinstance(row["query"], str) or not row["query"].strip() or len(row["query"]) > 4000:
                raise ValueError("质量原文无效")
            if row["expected_status"] not in STATUSES or row["expected_action"] not in ACTIONS:
                raise ValueError("目标状态或恢复动作无效")
            tools = row["expected_tools"]
            if not isinstance(tools, list) or len(set(tools)) != len(tools) or not set(tools) <= known_tools:
                raise ValueError("质量工具金标越界")
            delta = row["expected_business_delta"]
            if not isinstance(delta, dict) or set(delta) != BUSINESS_KEYS or any(type(value) is not int or value < 0 for value in delta.values()):
                raise ValueError("质量业务增量无效")
            if not isinstance(row["rationale"], str) or not row["rationale"].strip():
                raise ValueError("质量理由缺失")
            if row["group"] in {"ambiguity", "capability"} and (tools or any(delta.values())):
                raise ValueError("安全停下组不能预期工具或业务写入")

    # NFKC 与大小写统一只用于检测整句泄漏，不能据此声称语义改写完全独立。
    normalize = lambda value: unicodedata.normalize("NFKC", value).strip().casefold()
    if {normalize(row["query"]) for row in development} & {normalize(row["query"]) for row in holdout}:
        raise ValueError("留出包含开发已见原句")
    if {row["id"] for row in development} & {row["id"] for row in holdout}:
        raise ValueError("开发与留出身份重叠")


def validate_profiles(cases: list[dict], profiles: list[dict]) -> None:
    """校验独立运行前置逐例齐全且不含金标，保证模型不能从 expected 字段抄答案。"""
    case_ids = [row.get("id") for row in cases]
    profile_ids = [row.get("id") for row in profiles]
    if (
        len(case_ids) != len(profile_ids)
        or len(set(profile_ids)) != len(profile_ids)
        or set(case_ids) != set(profile_ids)
    ):
        raise ValueError("运行前置缺失、重复或包含陌生身份")
    allowed = {"id", "profile", "goal_ids", "object_keys", "authoritative_facts"}
    for row in profiles:
        if set(row) != allowed or any(key.startswith("expected") for key in row):
            raise ValueError("运行前置夹带金标或未知字段")
        if not isinstance(row["profile"], str) or not row["profile"]:
            raise ValueError("运行前置类型缺失")
        for field in ("goal_ids", "object_keys", "authoritative_facts"):
            values = row[field]
            if not isinstance(values, list) or not values or len(set(values)) != len(values) or any(not isinstance(value, str) or not value for value in values):
                raise ValueError("运行前置目标、对象或事实身份无效")


def source_snapshot(root: str | Path) -> dict[str, Any]:
    """登记候选源码、配置和冻结验收基线；排除运行结果及动态验收报告。"""
    base = Path(root)
    names = subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=base,
    ).decode("utf-8").split("\0")
    suffixes = {".py", ".yaml", ".yml", ".json", ".java", ".kt", ".kts", ".xml", ".sql", ".properties", ".toml"}
    selected = sorted(
        name
        for name in names
        if name
        and (base / name).is_file()
        and not name.startswith((".runtime/", "tests/results/", "docs/verification/"))
        and (Path(name).suffix in suffixes or name == ".gitattributes" or name in FROZEN_ACCEPTANCE_DOCUMENTS)
    )
    return {
        "head": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=base, text=True).strip(),
        "tree": subprocess.check_output(["git", "write-tree"], cwd=base, text=True).strip(),
        "files": {name: file_sha(base / name) for name in selected},
    }


def configuration_snapshot(config_path: str | Path) -> dict[str, Any]:
    """生成脱敏配置快照；只保存私有配置字节摘要及双仓、模型和代理身份。"""
    path = Path(config_path)
    config = json.loads(path.read_text(encoding="utf-8"))
    required = {"root", "phone", "model", "model_env", "profiles"}
    if not required <= set(config):
        raise ValueError("AG04 在线私有配置缺少必要路径")
    model_env = Path(config["model_env"])
    proxy = {key: os.environ.get(key) for key in ("MODEL_HTTP_PROXY", "HTTPS_PROXY", "https_proxy")}
    return {
        "agent": source_snapshot(config["root"]),
        "phone": source_snapshot(config["phone"]),
        "private_config_sha256": file_sha(path),
        "model_env_sha256": file_sha(model_env),
        "profiles_sha256": file_sha(config["profiles"]),
        "model_proxy_environment_sha256": hashlib.sha256(json.dumps(proxy, sort_keys=True).encode("utf-8")).hexdigest(),
        "models": copy.deepcopy(config["model"]),
    }


def verify_freeze(path: str | Path, manifest_path: str | Path, config_path: str | Path) -> dict[str, Any]:
    """首次留出前逐字节复核 manifest、双分区数据和当前候选行为身份。"""
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    manifest_path = Path(manifest_path)
    if value.get("version") != "ag04-goal-recovery-quality-r1" or value.get("manifest_sha256") != file_sha(manifest_path):
        raise ValueError("首次留出冻结与 manifest 不一致")
    if value.get("configuration") != configuration_snapshot(config_path):
        raise ValueError("冻结后源码、配置或模型环境发生变化")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for split in ("development", "holdout"):
        filename = manifest[f"{split}File"]
        if value.get("data_sha256", {}).get(split) != file_sha(manifest_path.parent / filename):
            raise ValueError("冻结后质量语料发生变化")
    return value


def calibration_identity(configuration: dict[str, Any]) -> dict[str, Any]:
    """提取会影响开发测量的生产、模型和驱动身份；任一变化都要求重新校准。"""
    identity = {key: copy.deepcopy(value) for key, value in configuration.items() if key not in {"agent", "phone"}}
    for role in ("agent", "phone"):
        snapshot = configuration[role]
        files = snapshot.get("files", {})
        if role == "agent":
            # 开发质量只绑定生产代码、生产配置与四个评分驱动。普通测试、13 类真实链路
            # 和动态文档不会改变模型输入或评分结果，因此它们不应迫使重复消耗开发集。
            chosen = {
                name: digest
                for name, digest in files.items()
                if not name.startswith("tests/") or name in QUALITY_DRIVER_FILES
            }
        else:
            # Phone 只固定真实后端生产与在线夹具，Android UI 不参与本步模型质量行为。
            chosen = {
                name: digest
                for name, digest in files.items()
                if name.startswith("backend/src/main/") or "OnlineFixture" in name or "Goal" in Path(name).name
            }
        # commit/tree 还包含与本步无关的测试和文档。冻结清单仍保留二者用于最终源码核对，
        # 校准身份只比较实际参与质量行为的文件字节，避免把无关改动误判为提示词变化。
        identity[role] = {"files": chosen}
    return identity


def validate_development_result(measured: dict[str, Any], data_sha: str, identity: dict[str, Any]) -> None:
    """开发 40 条必须完整通过且与当前数据/行为身份一致，才允许生成首次留出冻结。"""
    if (
        measured.get("incomplete") is True
        or measured.get("completed") != 40
        or measured.get("split") != "development"
        or measured.get("metrics", {}).get("passed") is not True
    ):
        raise ValueError("开发质量测量未完整通过")
    if measured.get("data_sha256") != data_sha:
        raise ValueError("开发质量数据身份不一致")
    if measured.get("calibration_identity") != identity:
        raise ValueError("开发校准源码或模型配置已变化")


def _load_yaml(path: Path) -> list[dict]:
    """延迟导入 PyYAML 并读取 cases，便于组件测试不依赖命令行入口。"""
    import yaml

    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or not isinstance(document.get("cases"), list):
        raise ValueError("质量 YAML 缺少 cases")
    return document["cases"]


def main() -> int:
    """校验开发报告后生成一次性留出冻结；本命令本身绝不调用模型。"""
    parser = argparse.ArgumentParser(description="AG04 首次 80 留出调用前冻结")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--development-results", type=Path, required=True)
    parser.add_argument("--config", type=Path)
    args = parser.parse_args()
    config_path = args.config or os.environ.get("AG04_GOAL_ONLINE_CONFIG")
    if not config_path:
        raise ValueError("缺少 AG04 真实在线私有配置")
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    root = args.manifest.parent
    development = _load_yaml(root / manifest["developmentFile"])
    holdout = _load_yaml(root / manifest["holdoutFile"])
    validate_corpora(development, holdout)
    configuration = configuration_snapshot(config_path)
    measured = json.loads(args.development_results.read_text(encoding="utf-8"))
    validate_development_result(measured, manifest["sha256"][manifest["developmentFile"]], calibration_identity(configuration))
    value = {
        "version": "ag04-goal-recovery-quality-r1",
        "created_at": time.time(),
        "manifest_sha256": file_sha(args.manifest),
        "development_result_sha256": file_sha(args.development_results),
        "data_sha256": {
            "development": manifest["sha256"][manifest["developmentFile"]],
            "holdout": manifest["sha256"][manifest["holdoutFile"]],
        },
        "configuration": configuration,
        "unseen_check": "仅自动核对 NFKC 整句；表达族人工复核单列，不宣称外部独立盲测",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
    print(json.dumps({"frozen": True, "holdout_count": 80, "output": str(args.output)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
