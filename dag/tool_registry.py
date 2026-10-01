"""维护 DAG 工具白名单、参数 Schema 和风险分类。

注册表是 Planner 与 Executor 的唯一工具入口。Planner 只能看到注册表中的工具定义，
Executor 只能通过 ``invoke`` 调用已绑定适配器；没有真实后端实现的高风险工具只保留
Schema，不会被伪造为成功调用。
"""

from collections.abc import Mapping
from typing import Any

from dag.models import ToolSpec
from dag.tool_adapters import LangChainToolAdapter, ToolExecutionError


_DEFAULT_SPECS: tuple[ToolSpec, ...] = (
    ToolSpec(
        name="top_menu",
        description="查询热门菜品列表。",
        input_schema={"type": "object", "properties": {}, "additionalProperties": False},
        output_schema={"type": "array"},
        risk_level="read",
    ),
    ToolSpec(
        name="search_menu_by_taste",
        description="按口味或标签查询菜品。",
        input_schema={
            "type": "object",
            "properties": {"tag": {"type": "string", "minLength": 1}},
            "required": ["tag"],
            "additionalProperties": False,
        },
        output_schema={"type": "array"},
        risk_level="read",
    ),
    ToolSpec(
        name="search_orders",
        description="按订单号查询订单详情。",
        input_schema={
            "type": "object",
            "properties": {"order_id": {"type": "string", "minLength": 1}},
            "required": ["order_id"],
            "additionalProperties": False,
        },
        output_schema={"type": "object"},
        risk_level="read",
    ),
    ToolSpec(
        name="rag_search",
        description="检索平台规则和使用帮助。",
        input_schema={
            "type": "object",
            "properties": {"query": {"type": "string", "minLength": 1}},
            "required": ["query"],
            "additionalProperties": False,
        },
        output_schema={"type": "string"},
        risk_level="read",
    ),
    ToolSpec(
        name="submit_refund_request",
        description="提交退款或售后申请，真实接口接入前禁止执行。",
        input_schema={
            "type": "object",
            "properties": {
                "order_id": {"type": "string", "minLength": 1},
                "reason": {"type": "string", "minLength": 1},
            },
            "required": ["order_id"],
            "additionalProperties": False,
        },
        output_schema={"type": "object"},
        risk_level="high_risk",
    ),
    ToolSpec(
        name="submit_complaint",
        description="提交平台或商家投诉，真实接口接入前禁止执行。",
        input_schema={
            "type": "object",
            "properties": {"description": {"type": "string", "minLength": 1}},
            "required": ["description"],
            "additionalProperties": False,
        },
        output_schema={"type": "object"},
        risk_level="high_risk",
    ),
)


class ToolRegistry:
    """提供工具定义查询、重复检测、参数校验和统一异步调用。"""

    def __init__(self, bindings: Mapping[str, Any] | None = None, specs: tuple[ToolSpec, ...] | None = None) -> None:
        """使用显式白名单或历史默认定义；新服务必须传入团购契约，不能混入旧外卖工具。"""
        self._specs: dict[str, ToolSpec] = {}
        self._adapters: dict[str, Any] = {}

        # 固定注册表内容，保证每个 Planner 实例看到完全一致的工具边界。
        for spec in (_DEFAULT_SPECS if specs is None else specs):
            self.register(spec)

        # 只绑定调用方明确传入的工具；未绑定工具仍可被查看但不能执行。
        for name, tool in (bindings or {}).items():
            if name not in self._specs:
                raise KeyError(f"未知工具：{name}")
            self._adapters[name] = self._coerce_adapter(name, tool)

    def specs(self) -> tuple[ToolSpec, ...]:
        """返回稳定顺序的不可变工具定义，供 Planner 构造提示词。"""
        return tuple(self._specs.values())

    def register(self, spec: ToolSpec, adapter: Any | None = None) -> None:
        """注册工具定义，并拒绝重复名称或不支持的风险级别。"""
        if not spec.name.strip():
            raise ValueError("工具名称不能为空")
        if spec.name in self._specs:
            raise ValueError(f"工具名称重复：{spec.name}")
        if spec.risk_level not in {"read", "write", "high_risk"}:
            raise ValueError(f"工具风险等级非法：{spec.risk_level}")
        self._specs[spec.name] = spec
        if adapter is not None:
            self._adapters[spec.name] = self._coerce_adapter(spec.name, adapter)

    def require(self, name: str) -> ToolSpec:
        """读取工具定义；未知名称立即失败，防止绕过白名单。"""
        try:
            return self._specs[name]
        except KeyError as exc:
            raise KeyError(f"未知工具：{name}") from exc

    async def invoke(self, name: str, arguments: Mapping[str, Any]) -> Any:
        """校验参数后调用已绑定工具，并返回 JSON 可序列化结果。"""
        spec = self.require(name)
        self._validate_arguments(spec, arguments)

        # Schema-only 工具没有真实适配器时必须阻止执行，尤其是退款和投诉等高风险操作。
        adapter = self._adapters.get(name)
        if adapter is None:
            raise ToolExecutionError(name, "tool_unavailable", "工具尚未绑定真实后端适配器")
        return await adapter.invoke(arguments)

    async def invoke_task(self, task_id: str, name: str, arguments: Mapping[str, Any]) -> Any:
        """兼容历史适配器；生产服务重写此方法，把真实节点编号用于幂等键和步骤事件。"""
        return await self.invoke(name, arguments)

    @staticmethod
    def _coerce_adapter(name: str, tool: Any) -> Any:
        """把 LangChain 工具或统一适配器转换成可异步调用对象。"""
        if callable(getattr(tool, "invoke", None)) and not callable(
            getattr(tool, "ainvoke", None)
        ):
            return tool
        return LangChainToolAdapter(tool, name)

    @staticmethod
    def _validate_arguments(spec: ToolSpec, arguments: Mapping[str, Any]) -> None:
        """执行注册表首版支持的对象、必填字段、字段类型和多余字段校验。"""
        if not isinstance(arguments, Mapping):
            raise ToolExecutionError(spec.name, "invalid_arguments", "参数必须是对象")

        schema = spec.input_schema
        required = schema.get("required", [])
        properties = schema.get("properties", {})
        missing = [name for name in required if name not in arguments]
        if missing:
            raise ToolExecutionError(
                spec.name,
                "invalid_arguments",
                f"缺少必填参数：{','.join(missing)}",
            )

        if schema.get("additionalProperties") is False:
            extra = sorted(set(arguments) - set(properties))
            if extra:
                raise ToolExecutionError(
                    spec.name,
                    "invalid_arguments",
                    f"未声明参数：{','.join(extra)}",
                )

        # 按 Schema 逐项校验基础类型，避免 Planner 传入隐式可执行的错误参数。
        for name, value in arguments.items():
            definition = properties.get(name, {})
            expected_type = definition.get("type")
            if expected_type == "string" and (
                not isinstance(value, str)
                or (definition.get("minLength", 0) > 0 and not value.strip())
            ):
                raise ToolExecutionError(
                    spec.name,
                    "invalid_arguments",
                    f"参数 {name} 必须是非空字符串",
                )


def build_project_tool_bindings() -> dict[str, Any]:
    """延迟加载项目现有 LangChain 工具，避免导入 DAG 契约时初始化 RAG 资源。"""
    from node.agent.tools.api_menu_tools import search_menu_by_taste, top_menu
    from node.agent.tools.api_order_tools import search_orders
    from node.agent.tools.rag_tools import rag_tool

    # RAG 历史函数参数名为 mutl_query，注册表对外统一使用更清晰的 query。
    rag_adapter = LangChainToolAdapter(
        rag_tool,
        "rag_search",
        argument_mapper=lambda arguments: {"mutl_query": arguments["query"]},
    )
    return {
        "top_menu": LangChainToolAdapter(top_menu, "top_menu"),
        "search_menu_by_taste": LangChainToolAdapter(
            search_menu_by_taste,
            "search_menu_by_taste",
        ),
        "search_orders": LangChainToolAdapter(search_orders, "search_orders"),
        "rag_search": rag_adapter,
    }
