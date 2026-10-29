"""汇总 Spring 隔离候选的复用边界与测试证据。

本模块只读取源码清单、Surefire XML 和已构建 JAR，输出验收用 JSON。
它不会连接服务、数据库或修改候选源码。核心约束是：只有生产输入逐文件
完全相同，才允许把旧候选的默认全量结果与新候选的定向复验组合使用。
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET


# 这些路径共同决定 Spring 生产产物；任一增删改都必须重新运行默认全量，
# 不能借“只改测试”这一口头判断复用旧结果。
PRODUCTION_PREFIXES = (
    "backend/pom.xml",
    "backend/src/main/",
    "contracts/",
    "data/seed/",
)


def _is_production(path: str) -> bool:
    """判断清单路径是否属于会影响生产构建或运行的数据输入。"""
    return any(path == prefix or path.startswith(prefix) for prefix in PRODUCTION_PREFIXES)


def compare_manifests(old_path: Path, new_path: Path) -> dict:
    """比较两个逐文件摘要；生产输入发生任何变化时立即拒绝复用。

    返回值分别列出新增、删除和摘要变化路径，便于报告说明新候选只修正了
    哪些测试或隔离快照闭合文件。清单格式错误或生产输入变化均抛出异常。
    """
    old_files = json.loads(old_path.read_text(encoding="utf-8"))["files"]
    new_files = json.loads(new_path.read_text(encoding="utf-8"))["files"]
    old_names = set(old_files)
    new_names = set(new_files)
    added = sorted(new_names - old_names)
    removed = sorted(old_names - new_names)
    changed = sorted(name for name in old_names & new_names if old_files[name] != new_files[name])
    production_changes = sorted(name for name in added + removed + changed if _is_production(name))
    if production_changes:
        raise RuntimeError("生产输入发生变化，禁止复用旧全量结果：" + "、".join(production_changes))
    return {
        "old_files": len(old_files),
        "new_files": len(new_files),
        "added": added,
        "removed": removed,
        "changed": changed,
        "production_changes": [],
    }


def summarize_junit(folder: Path, class_names: set[str] | None = None) -> dict:
    """从 Surefire XML 汇总真实分母、失败、错误、跳过和耗时。

    ``class_names`` 用于定向复验，只接纳精确测试类名，避免目录中后来运行的
    退役测试报告污染通过分母。未找到任何匹配报告会直接失败。
    """
    reports = []
    for path in sorted(folder.glob("TEST-*.xml")):
        class_name = path.stem.removeprefix("TEST-")
        if class_names is None or class_name in class_names:
            reports.append(path)
    if not reports:
        raise RuntimeError(f"未找到匹配的 Surefire 报告：{folder}")
    result = {
        "report_files": len(reports),
        "tests": 0,
        "failures": 0,
        "errors": 0,
        "skipped": 0,
        "time_seconds": 0.0,
    }
    for path in reports:
        root = ET.parse(path).getroot()
        # Surefire 每文件根节点通常为 testsuite；仍兼容 testsuites 包装，
        # 但只累计叶子 testsuite，避免包装节点和子节点重复计数。
        suites = [root] if root.tag == "testsuite" else list(root.findall("./testsuite"))
        for suite in suites:
            for key in ("tests", "failures", "errors", "skipped"):
                result[key] += int(suite.attrib.get(key, "0"))
            result["time_seconds"] += float(suite.attrib.get("time", "0"))
    result["time_seconds"] = round(result["time_seconds"], 3)
    return result


def sha256(path: Path) -> str:
    """计算验收产物摘要，确保报告引用的 JAR 与后续启动产物一致。"""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    """生成不含凭据的候选复用证据；输出文件必须位于私有验收目录。"""
    parser = argparse.ArgumentParser(description="汇总 Spring 候选复用与定向复验证据")
    parser.add_argument("--old-manifest", type=Path, required=True)
    parser.add_argument("--new-manifest", type=Path, required=True)
    parser.add_argument("--old-reports", type=Path, required=True)
    parser.add_argument("--new-reports", type=Path, required=True)
    parser.add_argument("--targeted-class", action="append", required=True)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    comparison = compare_manifests(args.old_manifest, args.new_manifest)
    old_summary = summarize_junit(args.old_reports)
    new_summary = summarize_junit(args.new_reports, set(args.targeted_class))
    record = {
        "role": "Spring 精确候选默认全量复用与定向复验边界",
        "old_manifest": str(args.old_manifest.resolve()),
        "new_manifest": str(args.new_manifest.resolve()),
        "manifest_comparison": comparison,
        "old_default_suite": old_summary,
        "new_targeted_suite": new_summary,
        "targeted_classes": sorted(args.targeted_class),
        "jar": str(args.jar.resolve()),
        "jar_sha256": sha256(args.jar),
        "decision": "production-identical-default-suite-reused-with-targeted-closure",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(args.output), "decision": record["decision"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
