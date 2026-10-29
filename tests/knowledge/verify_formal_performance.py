"""从 formal-r9 原始观察独立复算性能矩阵，不调用正式运行驱动的汇总函数。

本脚本只读 60 份 observation、三档资源采样和 F3 冻结清单；它不会连接服务、
数据库或模型，也不会补发请求。输出只包含聚合指标与文件摘要，不包含账号和令牌。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path


LEVELS = (1, 2, 4)


def _load(path: Path) -> dict[str, object]:
    """读取 JSON 对象；格式错误直接终止，避免把损坏证据按空值通过。"""

    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"证据不是 JSON 对象：{path}")
    return value


def _percentile(values: list[float], quantile: float) -> float:
    """独立实现冻结的 nearest-rank 分位数，不复用正式驱动代码。"""

    if not values or any(not math.isfinite(value) or value < 0 for value in values):
        raise ValueError("原始延迟缺失或非法")
    ordered = sorted(values)
    return ordered[math.ceil(len(ordered) * quantile) - 1]


def _digest(path: Path) -> str:
    """记录参与复算的原始文件摘要，便于报告反查字节身份。"""

    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(folder: Path) -> dict[str, object]:
    """核对固定分母、业务事实、评分身份、资源证据并独立复算三档指标。"""

    freeze = _load(folder / "freeze.json")
    performance = folder / "performance"
    expected_cases = list(freeze.get("performance_case_ids", []))
    if len(expected_cases) != 20 or len(set(expected_cases)) != 20:
        raise RuntimeError("F3 性能分母不是 20 个唯一用例")

    levels: list[dict[str, object]] = []
    file_hashes: dict[str, str] = {}
    for level in LEVELS:
        expected_evidence = {f"C{level}-{case_id}" for case_id in expected_cases}
        directories = sorted(
            path for path in performance.glob(f"C{level}-*") if path.is_dir()
        )
        if {path.name for path in directories} != expected_evidence:
            raise RuntimeError(f"C{level} 原始证据目录与冻结分母不一致")

        observations: list[dict[str, object]] = []
        for directory in directories:
            path = directory / "observation.json"
            row = _load(path)
            observations.append(row)
            file_hashes[str(path.resolve())] = _digest(path)
        if {row.get("case_id") for row in observations} != set(expected_cases):
            raise RuntimeError(f"C{level} 用例身份缺失或重复")

        # HTTP 信封、业务终态、完整机器断言与零交易写必须逐条成立；不能只信汇总 passed。
        for row in observations:
            score = row.get("score") or {}
            checks = score.get("checks") or {}
            counts = row.get("counts") or {}
            if row.get("id") != f"C{level}-{row.get('case_id')}":
                raise RuntimeError(f"C{level} 证据主键与用例身份不一致")
            if score.get("id") != row.get("case_id") or not checks or not all(checks.values()):
                raise RuntimeError(f"C{level} 机器评分或身份断言未通过")
            if row.get("http") != 200 or row.get("status") != "COMPLETED":
                raise RuntimeError(f"C{level} 存在 HTTP 或业务失败")
            if any(counts.get(name) != 0 for name in ("orders", "refunds", "complaints")):
                raise RuntimeError(f"C{level} 知识性能题产生了交易写入")
            if "readback_error_type" in row:
                raise RuntimeError(f"C{level} 存在数据库回读失败")

        elapsed = [float(row["elapsed_ms"]) for row in observations]
        recomputed = {
            "concurrency": level,
            "requests": len(observations),
            "machine_pass_count": sum(
                bool((row.get("score") or {}).get("machine_pass")) for row in observations
            ),
            "p50_ms": _percentile(elapsed, 0.50),
            "p95_ms": _percentile(elapsed, 0.95),
            "p99_ms": _percentile(elapsed, 0.99),
            "max_ms": max(elapsed),
        }
        summary_path = performance / f"C{level}-summary.json"
        resources_path = performance / f"C{level}-resources.json"
        summary = _load(summary_path)
        resources = _load(resources_path)
        file_hashes[str(summary_path.resolve())] = _digest(summary_path)
        file_hashes[str(resources_path.resolve())] = _digest(resources_path)
        for name in ("p50_ms", "p95_ms", "p99_ms", "max_ms"):
            if abs(float(summary[name]) - float(recomputed[name])) > 1e-6:
                raise RuntimeError(f"C{level} 汇总 {name} 与原始样本不一致")
        resource_errors = list(resources.get("errors") or [])
        raw_samples = list(resources.get("raw") or [])
        if not raw_samples or resource_errors or summary.get("passed") is not True:
            raise RuntimeError(f"C{level} 资源证据或正式门槛未通过")
        if recomputed["p95_ms"] > 30000 or recomputed["max_ms"] > 36000:
            raise RuntimeError(f"C{level} 超过冻结性能门槛")
        recomputed.update(
            resource_samples=len(raw_samples),
            resource_errors=resource_errors,
            wall_ms=float(summary["wall_ms"]),
            throughput_rps=float(summary["throughput_rps"]),
            passed=True,
        )
        levels.append(recomputed)

    matrix_path = performance / "matrix-summary.json"
    matrix = _load(matrix_path)
    file_hashes[str(matrix_path.resolve())] = _digest(matrix_path)
    if matrix.get("observed") != list(LEVELS) or matrix.get("first_failure") is not None:
        raise RuntimeError("矩阵缺档或仍登记首败")
    return {
        "verifier": "independent-raw-recompute/1",
        "folder": str(folder.resolve()),
        "expected_levels": list(LEVELS),
        "expected_cases_per_level": 20,
        "observed_requests": 60,
        "levels": levels,
        "file_hashes": file_hashes,
        "passed": True,
    }


def main() -> None:
    """命令行入口要求显式输入和新输出文件，拒绝覆盖既有复算结论。"""

    parser = argparse.ArgumentParser(description="独立复算 AG08 正式性能原始证据")
    parser.add_argument("--folder", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = verify(args.folder)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
    print(json.dumps({"passed": True, "requests": 60}, ensure_ascii=False))


if __name__ == "__main__":
    main()
