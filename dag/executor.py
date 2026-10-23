"""按依赖关系执行已经通过校验的 DAG 计划。

本模块位于 DAG 流程最后一段：它先复用计划校验器，随后按拓扑层执行工具。无依赖
任务在同一层并发运行；后继任务只有在所有依赖成功后才会获得调度资格。执行结果只
暴露稳定状态和错误码，不把后端堆栈或敏感参数直接交给用户响应。
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
import json
import re
from typing import Any

from dag.models import DAGExecutionResult, DAGPlan, DAGTask, DAGTaskResult
from dag.tool_adapters import ToolExecutionError
from dag.tool_registry import ToolRegistry
from dag.validator import DAGPlanValidator


class _ReferenceError(ValueError):
    """表示任务参数引用无法从已完成节点结果中解析。"""

    def __init__(self, code: str, message: str) -> None:
        """保存内部稳定错误码，供 Executor 生成任务失败结果。"""
        self.code = code
        super().__init__(message)


class DAGExecutor:
    """执行通过 Validator 的 DAG 计划，并维护每个节点的最终状态。"""

    _REFERENCE_PATTERN = re.compile(r"\$\{([A-Za-z0-9_-]+)((?:\.[A-Za-z0-9_-]+)*)\}")

    def __init__(self, timeout_seconds: float = 30.0) -> None:
        """创建执行器。

        参数：
            timeout_seconds: 单个工具调用的最长等待时间，防止后端卡住整个 DAG。
        """
        if timeout_seconds <= 0:
            raise ValueError("工具调用超时时间必须大于 0")
        self._timeout_seconds = timeout_seconds
        self._validator = DAGPlanValidator()

    async def execute(
        self,
        plan: DAGPlan,
        registry: ToolRegistry,
        confirmed_task_ids: frozenset[str] = frozenset(),
        completed_results: Mapping[str, DAGTaskResult] | None = None,
    ) -> DAGExecutionResult:
        """校验并执行计划，返回完整的 DAG 结果。

        参数：
            plan: Planner 生成的计划；Executor 不接受未通过 Validator 的计划。
            registry: 工具白名单和统一异步调用入口。
            confirmed_task_ids: 用户已经明确确认、允许执行的高风险任务编号。
            completed_results: 服务从可信持久化状态恢复的成功节点，不接受端上自报结果。

        返回：
            计划完成、失败或等待确认时的稳定结果。非法计划不会调用任何工具。
        """
        validation = self._validator.validate(plan, registry)
        if not validation.valid:
            # 计划是整体执行单元；不能只执行其中看似合法的任务，避免模型错误被部分放大。
            invalid_results = {
                task.task_id: DAGTaskResult(
                    task_id=task.task_id,
                    status="failed",
                    error_code="plan_invalid",
                )
                for task in plan.tasks
            }
            return DAGExecutionResult(plan.plan_id, "failed", invalid_results)

        task_results = {
            task.task_id: DAGTaskResult(task.task_id, "pending") for task in plan.tasks
        }
        # 恢复只接受计划内已经成功的节点；暂停和阻塞节点本轮重新调度，成功写操作绝不重放。
        for task_id, result in (completed_results or {}).items():
            if task_id in task_results and result.status == "completed":
                task_results[task_id] = result
        task_by_id = {task.task_id: task for task in plan.tasks}
        pending = {key for key, result in task_results.items() if result.status != "completed"}

        # 每一轮先处理依赖失败的节点，再找出所有依赖已完成的同层节点。
        while pending:
            progress = False
            for task_id in tuple(pending):
                task = task_by_id[task_id]
                dependency_results = [task_results[dependency] for dependency in task.depends_on]
                if any(
                    result.status in {"failed", "blocked", "waiting_confirmation"}
                    for result in dependency_results
                ):
                    task_results[task_id] = DAGTaskResult(
                        task_id,
                        "blocked",
                        error_code="dependency_failed",
                    )
                    pending.remove(task_id)
                    progress = True

            # pending集合只负责存在性；调用与结果顺序必须来自已验证计划，不能由哈希遍历决定展示。
            ready = [task for task in plan.tasks if task.task_id in pending
                and all(task_results[dependency].status == "completed" for dependency in task.depends_on)]

            # 先把等待用户确认的高风险节点标记出来；它们不会出现在并发调用集合中。
            executable: list[DAGTask] = []
            for task in ready:
                if task.requires_confirmation and task.task_id not in confirmed_task_ids:
                    task_results[task.task_id] = DAGTaskResult(
                        task.task_id,
                        "waiting_confirmation",
                        error_code="confirmation_required",
                    )
                    pending.remove(task.task_id)
                    progress = True
                else:
                    executable.append(task)

            if executable:
                # 同一拓扑层的节点互不依赖，可以并发执行；统一等待后才释放下一层。
                # 只读节点仍按拓扑层并发；写节点依次执行，任一写失败后阻断后续写，避免扩大不确定结果。
                reads = [task for task in executable if registry.require(task.tool).risk_level == "read"]
                writes = [task for task in executable if registry.require(task.tool).risk_level != "read"]
                batch=getattr(registry,'invoke_read_batch',None)
                if reads and callable(batch) and getattr(registry,'read_batches_enabled',False):
                    layer_results=await self._execute_read_batch(reads,registry,task_results)
                else:
                    # 通用历史Registry不持RunEngine共享状态，保留其原接口；Spring原生批次不走这里。
                    layer_results = list(await asyncio.gather(*(self._execute_task(task, registry, task_results) for task in reads)))
                write_failed = any(result.status == "failed" and registry.require(task_by_id[key].tool).risk_level != "read" for key, result in task_results.items())
                for task in sorted(writes, key=lambda item: item.task_id):
                    if write_failed:
                        result = (task.task_id, DAGTaskResult(task.task_id, "blocked", error_code="previous_write_failed"))
                    else:
                        result = await self._execute_task(task, registry, task_results)
                        write_failed = result[1].status != "completed"
                    layer_results.append(result)
                for task_id, task_result in layer_results:
                    task_results[task_id] = task_result
                    pending.remove(task_id)
                progress = True

            if not progress:
                # 正常情况下 Validator 已经排除了环；此分支只作为执行器的防御性兜底。
                for task_id in pending:
                    task_results[task_id] = DAGTaskResult(
                        task_id,
                        "failed",
                        error_code="execution_deadlock",
                    )
                pending.clear()

        status = self._summarize_status(task_results.values())
        return DAGExecutionResult(plan.plan_id, status, task_results)

    async def _execute_read_batch(self,tasks,registry,task_results):
        """逐节点解析原依赖引用，再交生产Registry分离网络/应用；结果缺失/错绑不能冒充完成。"""
        entries=[];resolved={}
        for task in tasks:
            try:entries.append((task.task_id,task.tool,self._resolve_references(task.arguments,task_results)))
            except _ReferenceError as error:resolved[task.task_id]=DAGTaskResult(task.task_id,'failed',error_code=error.code)
        if entries:
            try:
                batch=await registry.invoke_read_batch(entries,timeout_seconds=self._timeout_seconds)
                if not isinstance(batch,Mapping) or set(batch)!={key for key,_,_ in entries}:raise ValueError('读取批次结果身份不完整')
                for key,_,_ in entries:
                    result=batch[key]
                    if not isinstance(result,DAGTaskResult) or result.task_id!=key or result.status not in {'completed','failed'}:
                        raise ValueError('读取批次结果身份无效')
                    if result.status=='completed':json.dumps(result.output,ensure_ascii=False,allow_nan=False)
                    resolved[key]=result
            except Exception:
                # 不转发底层正文；已提交的成功节点仍在真实私有检查点，取消/围栏由上层最终guard核查。
                for key,_,_ in entries:resolved[key]=DAGTaskResult(key,'failed',error_code='tool_execution_failed')
        return [(task.task_id,resolved[task.task_id]) for task in tasks]

    async def _execute_task(
        self,
        task: DAGTask,
        registry: ToolRegistry,
        task_results: Mapping[str, DAGTaskResult],
    ) -> tuple[str, DAGTaskResult]:
        """解析单个任务参数、调用工具并把异常转换成稳定结果。"""
        try:
            # 引用解析发生在调用前，确保工具只能读取已完成依赖的输出。
            arguments = self._resolve_references(task.arguments, task_results)
        except _ReferenceError as exc:
            return task.task_id, DAGTaskResult(task.task_id, "failed", error_code=exc.code)

        try:
            output = await asyncio.wait_for(
                registry.invoke_task(task.task_id, task.tool, arguments),
                timeout=self._timeout_seconds,
            )
            # 即使自定义注册表适配器没有提前检查，也在写入状态前阻止不可序列化结果。
            json.dumps(output, ensure_ascii=False, allow_nan=False)
            return task.task_id, DAGTaskResult(task.task_id, "completed", output=output)
        except asyncio.TimeoutError:
            return task.task_id, DAGTaskResult(task.task_id, "failed", error_code="tool_timeout")
        except ToolExecutionError as exc:
            # 仅保留稳定错误码，避免把底层异常文本、调用参数或密钥传播到用户侧。
            return task.task_id, DAGTaskResult(task.task_id, "failed", error_code=exc.code)
        except (TypeError, ValueError):
            return task.task_id, DAGTaskResult(
                task.task_id,
                "failed",
                error_code="invalid_tool_result",
            )
        except Exception:
            return task.task_id, DAGTaskResult(
                task.task_id,
                "failed",
                error_code="tool_execution_failed",
            )

    @classmethod
    def _resolve_references(
        cls,
        value: Any,
        task_results: Mapping[str, DAGTaskResult],
    ) -> Any:
        """递归解析 ``${task_id.field}``，并保持完整引用的原始值类型。"""
        if isinstance(value, Mapping):
            return {
                key: cls._resolve_references(item, task_results)
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [cls._resolve_references(item, task_results) for item in value]
        if isinstance(value, tuple):
            return tuple(cls._resolve_references(item, task_results) for item in value)
        if not isinstance(value, str):
            return value

        full_match = cls._REFERENCE_PATTERN.fullmatch(value)
        if full_match:
            return cls._lookup_reference(full_match, task_results)

        def replace_match(match: re.Match[str]) -> str:
            resolved = cls._lookup_reference(match, task_results)
            if not isinstance(resolved, (str, int, float, bool)):
                raise _ReferenceError("reference_type_error", "嵌入式引用必须是基础类型")
            return str(resolved)

        return cls._REFERENCE_PATTERN.sub(replace_match, value)

    @staticmethod
    def _lookup_reference(
        match: re.Match[str],
        task_results: Mapping[str, DAGTaskResult],
    ) -> Any:
        """从已完成任务结果沿字段路径取值，缺失时返回稳定引用错误。"""
        task_id = match.group(1)
        result = task_results.get(task_id)
        if result is None or result.status != "completed":
            raise _ReferenceError("reference_not_available", f"引用任务未完成：{task_id}")

        current: Any = result.output
        path = match.group(2).lstrip(".").split(".") if match.group(2) else []
        for field in path:
            if isinstance(current, Mapping) and field in current:
                current = current[field]
            elif isinstance(current, list) and field.isdigit() and int(field) < len(current):
                current = current[int(field)]
            else:
                raise _ReferenceError("reference_not_found", f"引用字段不存在：{task_id}.{field}")
        return current

    @staticmethod
    def _summarize_status(results) -> str:
        """按等待确认、失败、完成的优先级汇总整个计划状态。"""
        statuses = {result.status for result in results}
        if "waiting_confirmation" in statuses:
            return "waiting_confirmation"
        if statuses & {"failed", "blocked"}:
            return "failed"
        return "completed"
