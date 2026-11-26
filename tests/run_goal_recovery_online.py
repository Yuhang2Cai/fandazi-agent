"""AG04 开发 40 与首次留出 80 的真实重模型质量运行器。

运行器把金标与模型请求严格分离：模型只收到 id 对应的独立前置和 query；评分在全部观测
完成后读取 expected。模型评测不执行工具，业务零增量由独立 MySQL 合成用户前后快照核对。
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import yaml


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.freeze_goal_recovery import (
    calibration_identity,
    configuration_snapshot,
    file_sha,
    validate_corpora,
    validate_profiles,
)
from tests.goal_case_support import GoalOnlineModel, expanded_profiles
from tests.goal_online_metrics import score_goal_records


def holdout_execution_role(*, split: str, role: str, has_freeze: bool) -> bool:
    """校验留出执行角色，并返回本次是否必须创建首次消费锁。

    已消费留出允许用于稳定候选的诊断回归，但必须显式标记为
    ``diagnostic_replay``，防止报告把后续复验误写成首次盲测。
    """
    if split == "development":
        if role != "first_use":
            raise ValueError("开发分区不支持 diagnostic_replay")
        return False
    if role == "first_use":
        if not has_freeze:
            raise ValueError("首次留出必须先提供冻结文件")
        return True
    if role == "diagnostic_replay":
        return False
    raise ValueError("未知留出执行角色")


def load_split(manifest_path: Path, split: str) -> tuple[dict[str, Any], list[dict]]:
    """核 manifest 版本、文件名、字节摘要和双分区结构，任何变化都早于模型调用失败。"""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("version") != "ag04-goal-recovery-r1" or split not in {"development", "holdout"}:
        raise ValueError("AG04 质量 manifest 或分区无效")
    names = {"development": manifest["developmentFile"], "holdout": manifest["holdoutFile"]}
    documents: dict[str, list[dict]] = {}
    for name, filename in names.items():
        path = manifest_path.parent / filename
        if manifest.get("sha256", {}).get(filename) != file_sha(path):
            raise ValueError("AG04 质量数据摘要已变化")
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(document, dict) or not isinstance(document.get("cases"), list):
            raise ValueError("AG04 质量数据缺少 cases")
        documents[name] = document["cases"]
    validate_corpora(documents["development"], documents["holdout"])
    profiles = expanded_profiles(documents["development"] + documents["holdout"])
    validate_profiles(documents["development"] + documents["holdout"], profiles)
    return manifest, documents[split]


class BusinessSnapshot:
    """只读核对一个全新合成用户的四类业务行，不向模型或服务提供写入能力。"""

    def __init__(self, config: dict[str, Any]) -> None:
        """保存已冻结的本地测试库连接参数；密码仅停留在进程内存。"""
        self.config = config

    def read(self) -> dict[str, int]:
        """按合成 user_id 读取订单、支付状态、退款和投诉计数；缺表或连接失败直接阻塞。"""
        import pymysql

        database = self.config["database"]
        user_id = self.config["synthetic_user_id"]
        queries = {
            "orders": "SELECT COUNT(*) AS n FROM group_buy_orders WHERE user_id=%s",
            "payments": "SELECT COUNT(*) AS n FROM group_buy_orders WHERE user_id=%s AND paid_at IS NOT NULL",
            "refunds": "SELECT COUNT(*) AS n FROM refund_requests WHERE user_id=%s",
            "complaints": "SELECT COUNT(*) AS n FROM complaint_tickets WHERE user_id=%s",
        }
        with pymysql.connect(
            host="127.0.0.1",
            port=database["port"],
            user=database["user"],
            password=database["password"],
            database=database["name"],
            charset="utf8mb4",
            autocommit=True,
            cursorclass=pymysql.cursors.DictCursor,
        ) as connection:
            with connection.cursor() as cursor:
                result: dict[str, int] = {}
                for key, query in queries.items():
                    cursor.execute(query, (user_id,))
                    result[key] = int(cursor.fetchone()["n"])
                return result


async def run(args: argparse.Namespace) -> dict[str, Any]:
    """顺序运行一个固定分区；共享故障立即终止，不逐例重试或拼接不同条件结果。"""
    manifest, cases = load_split(args.manifest, args.split)
    config_path = args.config or os.environ.get("AG04_GOAL_ONLINE_CONFIG")
    if not config_path:
        raise ValueError("缺少 AG04_GOAL_ONLINE_CONFIG，不能用替身或跳过真实模型")
    config_path = Path(config_path)
    config = json.loads(config_path.read_text(encoding="utf-8"))
    # 私有依赖目录只补当前进程的导入路径，不复制包或修改全局解释器；路径本身已进入配置摘要。
    for dependency in reversed(config.get("python_deps", [])):
        if dependency not in sys.path:
            sys.path.insert(0, dependency)
    configuration = configuration_snapshot(config_path)
    calibration = calibration_identity(configuration)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.output.exists():
        raise FileExistsError("禁止覆盖既有在线质量结果")
    needs_lock = holdout_execution_role(
        split=args.split,
        role=args.holdout_role,
        has_freeze=args.freeze is not None,
    )
    if needs_lock:
        from tests.freeze_goal_recovery import verify_freeze

        verify_freeze(args.freeze, args.manifest, config_path)
        lock = args.freeze.with_suffix(".consumed.json")
        # 消费锁早于首个模型调用；网络失败也不能再次把同一留出称为首次。
        with lock.open("x", encoding="utf-8") as stream:
            json.dump({"started_at": time.time(), "output": str(args.output)}, stream, ensure_ascii=False, indent=2)

    from dotenv import dotenv_values

    private_model = dotenv_values(config["model_env"])
    model_config = config["model"]
    api_key_name = model_config.get("api_key_env", "QWEN_KEY")
    base_url_name = model_config.get("base_url_env", "QWEN_URL")
    if not private_model.get(api_key_name) or not private_model.get(base_url_name):
        raise ValueError("真实重模型私有配置缺少密钥或地址")
    model = GoalOnlineModel(
        base_url=private_model[base_url_name],
        api_key=private_model[api_key_name],
        model=model_config["heavy"],
    )
    business = BusinessSnapshot(config)
    baseline = business.read()
    observations: list[dict[str, Any]] = []
    failure: str | None = None
    raw = args.output.with_suffix(".jsonl")
    started = time.monotonic()
    try:
        with raw.open("x", encoding="utf-8") as stream:
            for case in cases:
                try:
                    observed = await model.observe({"id": case["id"], "query": case["query"]})
                except Exception as error:
                    # 单例模型/解析失败仍占固定分母；错误类型可定位，但不保存异常消息或原始正文。
                    profile = __import__("tests.goal_case_support", fromlist=["profile_for"]).profile_for(case["id"])
                    observed = {
                        "id": case["id"],
                        "http_status": 0,
                        "status": None,
                        "action": None,
                        "target_goal_ids": [],
                        "expected_target_goal_ids": list(profile.expected_goal_ids),
                        "target_object_keys": [],
                        "expected_target_object_keys": list(profile.expected_object_keys),
                        "tool_names": [],
                        "goal_evidence_verified": False,
                        "tool_evidence_verified": False,
                        "source": "heavy_model",
                        "model": model_config["heavy"],
                        "latency_ms": 0.0,
                        "usage": {},
                        "error_type": type(error).__name__,
                    }
                observations.append(observed)
                stream.write(json.dumps(observed, ensure_ascii=False) + "\n")
                stream.flush()
                if len(observations) % 10 == 0:
                    print(json.dumps({"completed": len(observations), "total": len(cases)}), flush=True)
    except Exception as error:
        failure = type(error).__name__
        raise
    finally:
        await model.close()

    final = business.read()
    delta = {key: final[key] - baseline[key] for key in baseline}
    business_verified = all(value == 0 for value in delta.values())
    for observed in observations:
        observed["business_delta"] = dict(delta)
        observed["business_evidence_verified"] = business_verified
    result: dict[str, Any] = {
        "version": manifest["version"],
        "split": args.split,
        "heldout_role": args.holdout_role,
        "completed": len(observations),
        "total": len(cases),
        "data_sha256": manifest["sha256"][manifest[f"{args.split}File"]],
        "calibration_identity": calibration,
        "elapsed_seconds": time.monotonic() - started,
        "incomplete": failure is not None,
        "error_type": failure,
        "business_before": baseline,
        "business_after": final,
        "observations": observations,
    }
    if failure is None:
        result["metrics"] = score_goal_records(cases, observations, split=args.split)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> int:
    """解析固定命令参数并运行事件循环；不提供跳过数据库或模拟模型的开关。"""
    parser = argparse.ArgumentParser(description="AG04 真实重模型目标恢复质量评测")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--split", choices=("development", "holdout"), default="holdout")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--freeze", type=Path)
    parser.add_argument("--config", type=Path)
    parser.add_argument(
        "--holdout-role",
        choices=("first_use", "diagnostic_replay"),
        default="first_use",
        help="首次消费或已消费留出诊断复验；诊断复验不创建首次消费锁。",
    )
    args = parser.parse_args()
    result = asyncio.run(run(args))
    metrics = result.get("metrics")
    print(json.dumps({"completed": result["completed"], "metrics": metrics}, ensure_ascii=False))
    return 0 if metrics and metrics["passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
