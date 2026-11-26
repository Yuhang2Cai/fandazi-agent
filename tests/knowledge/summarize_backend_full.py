"""汇总 AG08 修复后 Spring 全量测试、真实 MySQL 分母和精确候选差异。

该脚本只读取冻结清单、Surefire XML 与最终 JAR。它不会连接服务或数据库；
输出用于证明 r17 是重新完整构建，而不是把生产资源变化后的旧结果错误复用。
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

from tests.knowledge.summarize_backend_candidate import summarize_junit


REQUIRED_MYSQL_CLASSES = (
    "com.fandazi.feature.agent.AgentSessionCreationMysqlTest",
    "com.fandazi.feature.support.KnowledgeApprovedStateMysqlTest",
    "com.fandazi.feature.support.KnowledgeCatalogMysqlTest",
)


def _manifest_diff(old_path: Path, new_path: Path) -> dict[str, object]:
    """列出旧候选到修复候选的逐文件差异，不把生产资源变化隐藏为可复用。"""

    old_files = json.loads(old_path.read_text(encoding="utf-8"))["files"]
    new_files = json.loads(new_path.read_text(encoding="utf-8"))["files"]
    old_names, new_names = set(old_files), set(new_files)
    added = sorted(new_names - old_names)
    removed = sorted(old_names - new_names)
    changed = sorted(name for name in old_names & new_names if old_files[name] != new_files[name])
    production_changes = sorted(
        name
        for name in added + removed + changed
        if name == "backend/pom.xml" or name.startswith("backend/src/main/")
    )
    return {
        "old_files": len(old_files),
        "new_files": len(new_files),
        "added": added,
        "removed": removed,
        "changed": changed,
        "production_changes": production_changes,
    }


def _skipped_cases(folder: Path) -> list[dict[str, str]]:
    """逐测试列出跳过原因，防止只报告总数而掩盖必需用例被禁用。"""

    cases: list[dict[str, str]] = []
    for report in sorted(folder.glob("TEST-*.xml")):
        root = ET.parse(report).getroot()
        suites = [root] if root.tag == "testsuite" else list(root.findall("./testsuite"))
        for suite in suites:
            for case in suite.findall("./testcase"):
                skipped = case.find("skipped")
                if skipped is None:
                    continue
                cases.append(
                    {
                        "class": case.attrib.get("classname", suite.attrib.get("name", "")),
                        "name": case.attrib.get("name", ""),
                        "message": skipped.attrib.get("message", ""),
                    }
                )
    return cases


def main() -> None:
    """生成不含凭据的 r17 全量证据，必需 MySQL 类有跳过或失败时拒绝通过。"""

    parser = argparse.ArgumentParser(description="汇总 Spring r17 全量候选证据")
    parser.add_argument("--old-manifest", type=Path, required=True)
    parser.add_argument("--new-manifest", type=Path, required=True)
    parser.add_argument("--reports", type=Path, required=True)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    default_suite = summarize_junit(args.reports)
    mysql_suites = {
        class_name: summarize_junit(args.reports, {class_name})
        for class_name in REQUIRED_MYSQL_CLASSES
    }
    # 三组真实 MySQL 测试必须有非零分母且无失败、错误或跳过；否则构建退出 0 也不能计为验收通过。
    for class_name, summary in mysql_suites.items():
        if summary["tests"] <= 0 or any(summary[key] for key in ("failures", "errors", "skipped")):
            raise RuntimeError(f"必需真实 MySQL 测试未完整通过：{class_name} {summary}")
    if any(default_suite[key] for key in ("failures", "errors")):
        raise RuntimeError(f"默认全量存在失败：{default_suite}")

    record = {
        "role": "Spring r17 修复后精确候选全量测试与构建摘要",
        "decision": "fresh-full-suite-required-and-passed",
        "manifest_diff": _manifest_diff(args.old_manifest, args.new_manifest),
        "default_suite": default_suite,
        "required_mysql_suites": mysql_suites,
        "skipped_cases": _skipped_cases(args.reports),
        "jar": {
            "path": str(args.jar.resolve()),
            "bytes": args.jar.stat().st_size,
            "sha256": hashlib.sha256(args.jar.read_bytes()).hexdigest(),
        },
    }
    args.output.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(args.output), "suite": default_suite}, ensure_ascii=False))


if __name__ == "__main__":
    main()
