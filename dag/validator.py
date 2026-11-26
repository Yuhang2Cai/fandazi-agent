"""在 DAG 执行前校验计划结构、工具边界、参数和安全约束。

本模块位于 Planner 与 Executor 之间，是所有模型生成计划的安全闸门。校验器只读取
计划和工具注册表，不调用后端工具、不修改输入计划；只要发现一个错误，就返回完整的
诊断列表，让上层可以整体拒绝计划并要求 Planner 重试。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import re
from typing import Any

from dag.models import DAGPlan, DAGTask, ToolSpec
from dag.tool_registry import ToolRegistry
from intent.models import BUSINESS_TASK_INTENTS


@dataclass(frozen=True)
class PlanValidationError:
    """描述一个可审计、可供 Planner 重试提示使用的计划错误。"""

    code: str
    message: str
    task_id: str | None = None


@dataclass(frozen=True)
class PlanValidationResult:
    """保存计划校验结果；错误存在时不提供任何部分可执行计划。"""

    valid: bool
    errors: tuple[PlanValidationError, ...]


class DAGPlanValidator:
    """按照固定顺序对模型生成的 DAG 计划执行全量校验。"""

    # 限制单次计划的节点数，避免模型异常输出造成过量并发和资源占用。
    MAX_TASKS = 8

    # 这些模式用于阻断工具参数中的外部地址、查询语句、命令和可执行代码。
    # 它们不是业务意图分类规则，只服务于 DAG 工具调用边界的安全检查。
    _URL_PATTERN = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
    _SQL_PATTERN = re.compile(
        r"\b(?:select|insert|update|delete|drop|alter|create)\b\s+",
        re.IGNORECASE,
    )
    _SHELL_PATTERN = re.compile(
        r"(?:^|[\s;&|])(?:bash|sh|powershell|cmd|rm|curl|wget)\b|[;&|]\s*",
        re.IGNORECASE,
    )
    _CODE_PATTERN = re.compile(
        r"(?:__import__|eval\s*\(|exec\s*\(|<script\b|javascript:|```)",
        re.IGNORECASE,
    )
    _DANGEROUS_FIELD_NAMES = {
        "url",
        "uri",
        "sql",
        "shell",
        "command",
        "script",
        "code",
    }

    def validate(
        self,
        plan: DAGPlan,
        registry: ToolRegistry,
    ) -> PlanValidationResult:
        """校验计划并返回全部错误。

        参数：
            plan: Planner 生成的不可变 DAG 计划。
            registry: 当前允许使用的工具注册表。

        返回：
            ``valid`` 为真且错误为空时，计划才允许交给 Executor；否则返回完整
            错误元组。校验过程不会调用工具，也不会修改 ``plan``。
        """
        errors: list[PlanValidationError] = []
        tasks = plan.tasks
        # 目标覆盖先于执行：缺关联、未知目标及未解决目标对应的任务均使全图无效。
        goals = getattr(plan, "goals", ())
        ids = [goal.goal_id for goal in goals]
        if not goals or len(ids) != len(set(ids)):
            errors.append(PlanValidationError("invalid_goals", "计划目标缺失或编号重复"))
        goal_map = {goal.goal_id: goal for goal in goals}
        covered = set()
        for task in tasks:
            references = getattr(task, "goal_ids", ())
            if not references:
                errors.append(PlanValidationError("missing_goal_reference", "节点缺少目标关联", task.task_id))
            for reference in references:
                if reference not in goal_map or goal_map[reference].disposition != "planned":
                    errors.append(PlanValidationError("invalid_goal_reference", "节点引用未知或不可执行目标", task.task_id))
                covered.add(reference)
        for goal in goals:
            if goal.disposition == "planned" and goal.goal_id not in covered:
                errors.append(PlanValidationError("uncovered_goal", "已规划目标没有任务覆盖"))


        # 第一步先限制整体规模，防止异常大计划在后续校验或执行阶段放大成本。
        if len(tasks) > self.MAX_TASKS:
            errors.append(
                PlanValidationError(
                    "task_limit_exceeded",
                    f"计划节点数 {len(tasks)} 超过上限 {self.MAX_TASKS}",
                )
            )

        # 第二步建立编号索引；重复编号会让依赖关系无法唯一解析，因此全部记录。
        task_ids = [task.task_id for task in tasks]
        seen_ids: set[str] = set()
        duplicate_ids: set[str] = set()
        for task_id in task_ids:
            if task_id in seen_ids:
                duplicate_ids.add(task_id)
            seen_ids.add(task_id)
        for task_id in sorted(duplicate_ids):
            errors.append(
                PlanValidationError(
                    "duplicate_task_id",
                    f"任务编号重复：{task_id}",
                    task_id,
                )
            )

        # 第三步只允许注册表白名单中的工具；未知工具不进入参数和风险校验。
        specs: dict[str, ToolSpec] = {}
        for task in tasks:
            # 独立检查团购标签，防止直接构造对象或恢复旧状态绕过 Planner 的 JSON 校验。
            # 发现旧标签时记录稳定错误码，最终整体拒绝计划，不把菜品任务机械转换为套餐。
            if task.intent not in BUSINESS_TASK_INTENTS:
                errors.append(
                    PlanValidationError("unknown_intent", f"未知任务意图：{task.intent}", task.task_id)
                )
            try:
                specs[task.task_id] = registry.require(task.tool)
            except KeyError:
                errors.append(
                    PlanValidationError(
                        "unknown_tool",
                        f"工具未在白名单中注册：{task.tool}",
                        task.task_id,
                    )
                )

        # 第四步按注册表 Schema 校验参数，阻止缺失、类型错误和多余字段继续传播。
        for task in tasks:
            spec = specs.get(task.task_id)
            if spec is not None:
                errors.extend(self._validate_arguments(task, spec))

        # 第五步验证每条依赖都指向已声明任务，并单独标记自依赖便于定位模型错误。
        known_ids = set(task_ids)
        by_id = {task.task_id: task for task in tasks}
        for task in tasks:
            for dependency in task.depends_on:
                if dependency not in known_ids:
                    errors.append(
                        PlanValidationError(
                            "unknown_dependency",
                            f"依赖任务不存在：{dependency}",
                            task.task_id,
                        )
                    )
                elif dependency == task.task_id:
                    errors.append(
                        PlanValidationError(
                            "self_dependency",
                            "任务不能依赖自身",
                            task.task_id,
                        )
                    )
                elif not (set(task.goal_ids) & set(by_id[dependency].goal_ids)):
                    # 共享读取可以服务多个目标，但完全不相交的目标不能借另一支路的对象、资格或凭证。
                    errors.append(
                        PlanValidationError(
                            "cross_goal_dependency",
                            "任务不能依赖完全不同目标的节点",
                            task.task_id,
                        )
                    )

        # 第六步用深度优先搜索检测有向环，只有无环图才具有可确定的执行顺序。
        errors.extend(self._find_cycle_errors(tasks, known_ids))

        # 第七步扫描参数中的危险字段和值，防止计划把任意外部内容当作工具指令。
        for task in tasks:
            errors.extend(self._find_dangerous_content(task))

        # 第八步确认标记只属于真实高风险写工具；准备与读取节点误标确认会使摘要构造失效。
        for task in tasks:
            spec = specs.get(task.task_id)
            if spec is None:
                continue
            if spec.risk_level == "high_risk" and not task.requires_confirmation:
                # 缺确认的写入必须整图拒绝，不能让执行器直接调用退款或投诉接口。
                errors.append(
                    PlanValidationError(
                        "high_risk_confirmation_required",
                        f"高风险工具需要用户确认：{task.tool}",
                        task.task_id,
                    )
                )
            elif spec.risk_level != "high_risk" and task.requires_confirmation:
                # 预览、准备和查询不能等待用户确认；要求 Planner 纠正计划后才执行。
                errors.append(
                    PlanValidationError(
                        "unexpected_confirmation",
                        f"非高风险工具不能请求用户确认：{task.tool}",
                        task.task_id,
                    )
                )

        # 只返回是否有效和诊断信息，不返回部分任务，确保执行器无法误用残缺计划。
        return PlanValidationResult(valid=not errors, errors=tuple(errors))

    @staticmethod
    def _validate_arguments(
        task: DAGTask,
        spec: ToolSpec,
    ) -> list[PlanValidationError]:
        """根据当前注册表支持的 JSON Schema 子集校验单个任务参数。"""
        errors: list[PlanValidationError] = []
        schema = spec.input_schema
        arguments = task.arguments

        # 所有工具参数必须是对象，便于与 Schema 的 properties 逐项对应。
        if not isinstance(arguments, Mapping):
            return [
                PlanValidationError(
                    "argument_type_error",
                    "工具参数必须是对象",
                    task.task_id,
                )
            ]

        properties = schema.get("properties", {})
        for name in schema.get("required", []):
            if name not in arguments:
                errors.append(
                    PlanValidationError(
                        "missing_required_argument",
                        f"缺少必填参数：{name}",
                        task.task_id,
                    )
                )

        # Schema 明确禁止额外字段时，拒绝模型自行扩展工具输入。
        if schema.get("additionalProperties") is False:
            for name in sorted(set(arguments) - set(properties)):
                errors.append(
                    PlanValidationError(
                        "unexpected_argument",
                        f"未声明参数：{name}",
                        task.task_id,
                    )
                )

        # 当前注册表使用基础类型约束；统一转换成稳定错误码，避免依赖执行器异常文本。
        for name, value in arguments.items():
            definition = properties.get(name)
            if definition is None:
                continue
            expected_type = definition.get("type")
            # 完整依赖引用的真实类型只有前置节点执行后才可知；执行边界再做全量 Schema 校验。
            if isinstance(value, str) and re.fullmatch(r"\$\{[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*\}", value):
                continue
            if not DAGPlanValidator._matches_type(value, expected_type):
                errors.append(
                    PlanValidationError(
                        "argument_type_error",
                        f"参数 {name} 类型错误，应为 {expected_type}",
                        task.task_id,
                    )
                )
                continue
            if expected_type == "string" and len(value) < definition.get("minLength", 0):
                errors.append(
                    PlanValidationError(
                        "argument_value_error",
                        f"参数 {name} 不能为空",
                        task.task_id,
                    )
                )
        return errors

    @staticmethod
    def _matches_type(value: Any, expected_type: str | list[str] | None) -> bool:
        """判断值是否满足 Schema 基础类型，避免 Python 中 bool 被当成整数。"""
        if isinstance(expected_type, list):
            return any(DAGPlanValidator._matches_type(value, item) for item in expected_type)
        type_checks = {
            "null": lambda item: item is None,
            "object": lambda item: isinstance(item, Mapping),
            "string": lambda item: isinstance(item, str),
            "array": lambda item: isinstance(item, list),
            "number": lambda item: isinstance(item, (int, float))
            and not isinstance(item, bool),
            "integer": lambda item: isinstance(item, int) and not isinstance(item, bool),
            "boolean": lambda item: isinstance(item, bool),
        }
        checker = type_checks.get(expected_type)
        return checker(value) if checker is not None else True

    @staticmethod
    def _find_cycle_errors(
        tasks: tuple[DAGTask, ...],
        known_ids: set[str],
    ) -> list[PlanValidationError]:
        """用 DFS 标记依赖图中的回边，并为涉及回路的节点返回错误。"""
        graph = {
            task.task_id: {dependency for dependency in task.depends_on if dependency in known_ids}
            for task in tasks
        }
        states: dict[str, int] = {}
        cycle_nodes: set[str] = set()

        def visit(node: str, path: tuple[str, ...]) -> None:
            """递归访问依赖节点，遇到当前路径中的节点即发现有向环。"""
            state = states.get(node, 0)
            if state == 1:
                if node in path:
                    cycle_nodes.update(path[path.index(node) :])
                return
            if state == 2:
                return
            states[node] = 1
            for dependency in graph[node]:
                visit(dependency, path + (node,))
            states[node] = 2

        for task_id in graph:
            visit(task_id, ())
        return [
            PlanValidationError(
                "dependency_cycle",
                "依赖关系存在循环",
                task_id,
            )
            for task_id in sorted(cycle_nodes)
        ]

    def _find_dangerous_content(self, task: DAGTask) -> list[PlanValidationError]:
        """递归扫描参数键和值，并按危险内容类别返回诊断。"""
        errors: list[PlanValidationError] = []

        def visit(value: Any, field_name: str | None = None) -> None:
            """遍历嵌套参数，保证列表和对象内部值不会绕过安全检查。"""
            if isinstance(value, Mapping):
                for key, item in value.items():
                    key_text = str(key).lower()
                    if key_text in self._DANGEROUS_FIELD_NAMES:
                        errors.append(
                            PlanValidationError(
                                "dangerous_code",
                                f"参数字段不允许直接承载执行内容：{key}",
                                task.task_id,
                            )
                        )
                    visit(item, key_text)
            elif isinstance(value, (list, tuple)):
                for item in value:
                    visit(item, field_name)
            elif isinstance(value, str):
                patterns = (
                    ("dangerous_url", self._URL_PATTERN),
                    ("dangerous_sql", self._SQL_PATTERN),
                    ("dangerous_shell", self._SHELL_PATTERN),
                    ("dangerous_code", self._CODE_PATTERN),
                )
                for code, pattern in patterns:
                    if pattern.search(value):
                        errors.append(
                            PlanValidationError(
                                code,
                                f"参数包含禁止内容：{field_name or 'value'}",
                                task.task_id,
                            )
                        )

        visit(task.arguments)
        return errors
