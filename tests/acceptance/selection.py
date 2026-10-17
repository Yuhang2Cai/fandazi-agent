"""验收流程 v2 的 Git 差异分类与动作选择。

选择器只读取机器可解析的 Git 差异和版本化策略。人工类别、请求动作与自动分类
一律做并集，随后展开依赖；任何未知路径、路径异常或删除共享源码都会追加保守范围。
输出按阶段和策略登记顺序稳定排序，便于证据比较和重复运行。
"""

from __future__ import annotations

import fnmatch
import subprocess
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Iterable, Sequence

from tests.acceptance.models import (
    ChangedPath,
    ManifestError,
    SelectionResult,
    TaskManifest,
    VerificationPolicy,
)


def _normalize_git_path(raw: str) -> str:
    """将 Git 路径规范化为仓库相对 POSIX 形式；异常路径交由未知范围处理。"""
    normalized = raw.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized


def read_git_changes(
    root: Path,
    base: str,
    candidate: str,
    *,
    repository: str = "agent",
) -> tuple[ChangedPath, ...]:
    """读取两个 Git 候选之间的新增、修改、删除、复制和重命名。

    使用 NUL 分隔避免空格、中文或特殊字符破坏解析。Git 失败时抛出 `ManifestError`，
    不把空结果当作“没有变更”。
    """
    completed = subprocess.run(
        ["git", "diff", "--name-status", "--find-renames", "-z", base, candidate, "--"],
        cwd=root,
        check=False,
        capture_output=True,
    )
    if completed.returncode != 0:
        message = completed.stderr.decode("utf-8", errors="replace").strip()
        raise ManifestError(f"无法读取 Git 差异: {message or 'git_diff_failed'}")

    tokens = completed.stdout.split(b"\0")
    if tokens and tokens[-1] == b"":
        tokens.pop()
    changes: list[ChangedPath] = []
    index = 0
    while index < len(tokens):
        status_token = tokens[index].decode("ascii", errors="replace")
        index += 1
        status = status_token[:1]
        if status in {"R", "C"}:
            if index + 1 >= len(tokens):
                raise ManifestError("Git 重命名差异缺少新旧路径")
            old_path = tokens[index].decode("utf-8", errors="surrogateescape")
            new_path = tokens[index + 1].decode("utf-8", errors="surrogateescape")
            index += 2
            changes.append(
                ChangedPath(
                    status=status,
                    old_path=_normalize_git_path(old_path),
                    path=_normalize_git_path(new_path),
                    repository=repository,
                )
            )
        else:
            if index >= len(tokens):
                raise ManifestError("Git 差异缺少路径")
            path = tokens[index].decode("utf-8", errors="surrogateescape")
            index += 1
            changes.append(
                ChangedPath(
                    status=status,
                    path=_normalize_git_path(path),
                    repository=repository,
                )
            )
    return tuple(changes)


def _path_is_suspicious(path: str) -> bool:
    """绝对路径、盘符或父目录都无法安全映射，必须归入未知范围。"""
    pure = PurePosixPath(path)
    return pure.is_absolute() or ".." in pure.parts or (len(path) >= 2 and path[1] == ":")


def _matching_categories(path: str, policy: VerificationPolicy) -> tuple[str, ...]:
    """返回一个路径命中的全部类别；同一路径可以触发多个风险域。"""
    if _path_is_suspicious(path):
        return ()
    return tuple(
        name
        for name, category in policy.categories.items()
        if any(fnmatch.fnmatchcase(path, pattern) for pattern in category.patterns)
    )


def classify_changes(
    changes: Sequence[ChangedPath],
    policy: VerificationPolicy,
) -> tuple[str, ...]:
    """按策略分类差异，并对未知路径或共享源码删除追加 `unknown_scope`。"""
    categories: set[str] = set()
    unknown = False
    for change in changes:
        paths = (change.path,) if change.old_path is None else (change.old_path, change.path)
        matched: set[str] = set()
        for raw_path in paths:
            path = _normalize_git_path(raw_path)
            matched.update(_matching_categories(path, policy))
        if not matched:
            unknown = True
        categories.update(matched)

        # 删除非普通进度文档可能移除共享入口，保守扩大可避免遗漏间接消费者。
        if change.status.upper().startswith("D") and matched - {"documentation_progress"}:
            unknown = True

    ordered = [name for name in policy.categories if name in categories]
    if unknown:
        ordered.append("unknown_scope")
    return tuple(ordered)


def _add_action(
    selected: set[str],
    reasons: dict[str, str],
    action_id: str,
    reason: str,
    policy: VerificationPolicy,
) -> None:
    """添加一个已登记动作，保留第一次即最高优先级的扩大原因。"""
    if action_id not in policy.actions:
        raise ManifestError(f"选择器引用未知动作: {action_id}")
    selected.add(action_id)
    reasons.setdefault(action_id, reason)


def _expand_dependencies(
    selected: set[str],
    reasons: dict[str, str],
    policy: VerificationPolicy,
) -> None:
    """递归加入所有前置动作；策略加载阶段已经证明图无环。"""
    pending = list(selected)
    while pending:
        action_id = pending.pop()
        for dependency in policy.actions[action_id].depends_on:
            if dependency not in selected:
                selected.add(dependency)
                reasons[dependency] = f"dependency:{action_id}"
                pending.append(dependency)


def select_actions(
    manifest: TaskManifest,
    policy: VerificationPolicy,
    changes: Sequence[ChangedPath],
) -> SelectionResult:
    """生成必需、请求、自动类别和依赖闭包的保守动作并集。

    自动逻辑没有删除接口，因此不能缩小 `mandatory_actions`。人工类别未知时按未知范围
    处理，不能因配置版本差异而静默跳过。
    """
    automatic_categories = list(classify_changes(changes, policy))
    for category in manifest.change_categories:
        if category in policy.categories:
            if category not in automatic_categories:
                automatic_categories.append(category)
        elif category == "unknown_scope":
            if category not in automatic_categories:
                automatic_categories.append(category)
        else:
            if "unknown_scope" not in automatic_categories:
                automatic_categories.append("unknown_scope")

    selected: set[str] = set()
    reasons: dict[str, str] = {}
    for action_id in manifest.mandatory_actions:
        _add_action(selected, reasons, action_id, "mandatory", policy)
    for action_id in manifest.requested_actions:
        _add_action(selected, reasons, action_id, "requested", policy)
    for category in automatic_categories:
        if category == "unknown_scope":
            action_ids: Iterable[str] = policy.unknown_scope_actions
            reason = "unknown_scope"
        else:
            action_ids = policy.categories[category].actions
            reason = f"category:{category}"
        for action_id in action_ids:
            _add_action(selected, reasons, action_id, reason, policy)
    _expand_dependencies(selected, reasons, policy)

    stage_order = {stage: index for index, stage in enumerate(policy.stages)}
    action_order = {action_id: index for index, action_id in enumerate(policy.actions)}
    ordered_actions = tuple(
        sorted(
            selected,
            key=lambda action_id: (
                stage_order[policy.actions[action_id].stage],
                action_order[action_id],
            ),
        )
    )
    return SelectionResult(
        changes=tuple(changes),
        categories=tuple(automatic_categories),
        selected_actions=ordered_actions,
        expansion_reasons=MappingProxyType(dict(reasons)),
        reused_actions=(),
    )
