"""调用独立重模型生成尚未执行的 DAG 任务计划。

Planner 位于“复合意图判断”和“计划校验器”之间：它读取上游确认的主意图、用户请求
和工具白名单，要求重模型只返回严格 JSON 任务列表，再转换为 ``DAGPlan``。Planner
不会调用工具，也不负责检查依赖循环、工具是否存在或危险参数，这些职责由后续 T09
Validator 统一完成。
"""

import inspect
import json
import uuid
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from dag.models import DAGPlan, DAGPlanningRequest, DAGTask
from intent.models import INTENT_NAMES


class DAGPlannerError(ValueError):
    """表示 Planner 模型调用或结构化计划解析失败。"""

    def __init__(self, code: str, message: str, cause: Exception | None = None) -> None:
        """保存稳定错误码和原始原因，供上层决定重试或最终兜底。"""
        self.code = code
        self.cause = cause
        super().__init__(f"DAG Planner 失败（{code}）：{message}")


class DAGPlanner:
    """使用独立重模型把复合请求转换为严格的 DAGPlan 数据契约。"""

    def __init__(self, model: Any, config_path: Path | None = None):
        """注入模型客户端并加载版本化 Planner 模板。"""
        project_root = Path(__file__).resolve().parents[1]
        self._config_path = config_path or project_root / "config" / "dag_planner.yaml"
        self._model = model
        self._config = self._load_config(self._config_path)

    async def plan(
        self,
        request: DAGPlanningRequest,
        retry_feedback: tuple[str, ...] = (),
    ) -> DAGPlan:
        """调用重模型并将合法 JSON 转换为尚未执行的 DAGPlan。

        参数：
            request: 上游已确认的复合请求上下文和工具白名单。
            retry_feedback: 首次校验失败后的稳定错误码；只用于指导一次修复，
                不包含订单、地址或工具原始返回。
        """
        prompt = self._build_prompt(request, retry_feedback)
        response = await self._invoke_model(prompt)
        payload = self._parse_response(response)
        tasks = self._parse_tasks(payload["tasks"])

        # 计划 ID、Planner 版本和模型名由服务端生成或配置，不能信任模型自行注入。
        return DAGPlan(
            plan_id=str(uuid.uuid4()),
            planner_model=self._config["model"],
            planner_version=self._config["version"],
            tasks=tasks,
        )

    @staticmethod
    def _load_config(path: Path) -> dict[str, Any]:
        """读取并校验 Planner 模板的版本、模型和节点上限。"""
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as exc:
            raise DAGPlannerError("planner_config_error", f"无法读取 Planner 配置：{path}", exc) from exc

        if not isinstance(raw, dict):
            raise DAGPlannerError("planner_config_error", "Planner 配置必须是对象")
        for field in ("version", "model", "max_tasks", "system_prompt"):
            if not raw.get(field):
                raise DAGPlannerError("planner_config_error", f"Planner 配置缺少 {field}")
        if not isinstance(raw["max_tasks"], int) or raw["max_tasks"] != 8:
            raise DAGPlannerError("planner_config_error", "Planner max_tasks 必须固定为 8")
        return raw

    async def _invoke_model(self, prompt: str) -> Any:
        """兼容异步、同步和可调用模型入口，并统一模型异常错误码。"""
        try:
            async_method = getattr(self._model, "ainvoke", None)
            if callable(async_method):
                response = async_method(prompt)
            else:
                sync_method = getattr(self._model, "invoke", None)
                callable_method = sync_method if callable(sync_method) else self._model
                if not callable(callable_method):
                    raise TypeError("Planner 模型没有可调用入口")
                response = callable_method(prompt)
            if inspect.isawaitable(response):
                response = await response
            return response
        except Exception as exc:
            # 模型网络、认证和 SDK 异常都由上层按同一稳定码处理。
            raise DAGPlannerError("planner_model_error", str(exc), exc) from exc

    def _build_prompt(
        self,
        request: DAGPlanningRequest,
        retry_feedback: tuple[str, ...] = (),
    ) -> str:
        """将模板、用户请求、工具 Schema 和可选校验反馈拼成模型输入。"""
        # 输入校验：主意图必须是上游确定的团购标签；旧标签不应成为重型规划上下文。
        if request.primary_intent not in INTENT_NAMES:
            raise DAGPlannerError("planner_input_invalid", f"未知主意图：{request.primary_intent}")

        # 数据规范化：工具内容只从调用方白名单读取，本侧不添加或执行任何业务工具。
        tools = [
            {
                "name": spec.name,
                "description": spec.description,
                "input_schema": spec.input_schema,
                "output_schema": spec.output_schema,
                "risk_level": spec.risk_level,
            }
            for spec in request.allowed_tools
        ]
        request_context = {
            "primary_intent": request.primary_intent,
            # 把同一份 12 类白名单提供给模型，解析器与 Validator 仍会独立再次检查。
            "allowed_intents": INTENT_NAMES,
            "trace_id": request.trace_id,
            "query": request.query,
            "allowed_tools": tools,
        }
        feedback_context = (
            "\n\n上一次计划校验失败，请仅根据以下稳定错误码修复 JSON："
            f"{json.dumps(retry_feedback, ensure_ascii=False)}"
            if retry_feedback
            else ""
        )
        return (
            f"{self._config['system_prompt']}\n\n"
            "输出格式：{\"tasks\":[{\"task_id\":\"...\",\"intent\":\"...\","
            "\"tool\":\"...\",\"arguments\":{},\"depends_on\":[],"
            "\"requires_confirmation\":false}]}\n\n"
            f"本次请求上下文：\n{json.dumps(request_context, ensure_ascii=False)}"
            f"{feedback_context}"
        )

    def _parse_response(self, response: Any) -> dict[str, Any]:
        """拒绝 Markdown、非法 JSON 和额外顶层字段，只保留严格任务对象。"""
        content = getattr(response, "content", response)
        if not isinstance(content, str) or not content.strip():
            raise DAGPlannerError("planner_invalid_output", "模型响应缺少文本内容")
        stripped = content.strip()
        if "```" in stripped:
            raise DAGPlannerError("planner_invalid_output", "模型响应不能包含 Markdown 代码块")
        try:
            payload = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise DAGPlannerError("planner_invalid_output", "模型响应不是合法 JSON", exc) from exc
        if not isinstance(payload, dict):
            raise DAGPlannerError("planner_invalid_output", "模型响应必须是 JSON 对象")
        if set(payload) != {"tasks"}:
            raise DAGPlannerError("planner_invalid_output", "模型响应存在未声明字段")
        return payload

    def _parse_tasks(self, raw_tasks: Any) -> tuple[DAGTask, ...]:
        """严格转换任务字段；依赖图和工具存在性留给 T09 Validator。"""
        if not isinstance(raw_tasks, list) or not raw_tasks:
            raise DAGPlannerError("planner_invalid_output", "tasks 不能为空")
        if len(raw_tasks) > self._config["max_tasks"]:
            raise DAGPlannerError("planner_invalid_output", "tasks 不能超过 8 个")

        allowed_fields = {
            "task_id",
            "intent",
            "tool",
            "arguments",
            "depends_on",
            "requires_confirmation",
        }
        parsed: list[DAGTask] = []
        for raw_task in raw_tasks:
            if not isinstance(raw_task, dict):
                raise DAGPlannerError("planner_invalid_output", "任务必须是对象")
            if set(raw_task) - allowed_fields:
                raise DAGPlannerError("planner_invalid_output", "任务存在未声明字段")

            required = {"task_id", "intent", "tool", "arguments"}
            if not required.issubset(raw_task):
                raise DAGPlannerError("planner_invalid_output", "任务缺少必填字段")
            task_id = raw_task["task_id"]
            intent = raw_task["intent"]
            tool = raw_task["tool"]
            arguments = raw_task["arguments"]
            depends_on = raw_task.get("depends_on", [])
            requires_confirmation = raw_task.get("requires_confirmation", False)

            if not isinstance(task_id, str) or not task_id.strip():
                raise DAGPlannerError("planner_invalid_output", "task_id 必须是非空字符串")
            if intent not in INTENT_NAMES:
                raise DAGPlannerError("planner_invalid_output", f"未知任务意图：{intent}")
            if not isinstance(tool, str) or not tool.strip():
                raise DAGPlannerError("planner_invalid_output", "tool 必须是非空字符串")
            if not isinstance(arguments, Mapping):
                raise DAGPlannerError("planner_invalid_output", "arguments 必须是对象")
            if not isinstance(depends_on, list) or not all(
                isinstance(item, str) and item.strip() for item in depends_on
            ):
                raise DAGPlannerError("planner_invalid_output", "depends_on 必须是字符串数组")
            if not isinstance(requires_confirmation, bool):
                raise DAGPlannerError("planner_invalid_output", "requires_confirmation 必须是布尔值")
            try:
                json.dumps(arguments, ensure_ascii=False, allow_nan=False)
            except (TypeError, ValueError) as exc:
                raise DAGPlannerError("planner_invalid_output", "arguments 不是 JSON 数据", exc) from exc

            parsed.append(
                DAGTask(
                    task_id=task_id,
                    intent=intent,
                    tool=tool,
                    arguments=dict(arguments),
                    depends_on=tuple(depends_on),
                    requires_confirmation=requires_confirmation,
                )
            )
        return tuple(parsed)
