"""验证 DAG 工具白名单、参数 Schema 和统一适配器行为。"""

import asyncio

import pytest

from dag.models import ToolSpec
from dag.tool_adapters import ToolExecutionError
from dag.tool_registry import ToolRegistry


class FakeAsyncTool:
    """提供可控异步调用结果，验证注册表不会直接依赖真实后端。"""

    def __init__(self, result=None, error: Exception | None = None):
        self.result = result
        self.error = error
        self.calls: list[dict] = []

    async def ainvoke(self, arguments):
        """记录参数并返回预设结果或抛出预设异常。"""
        self.calls.append(arguments)
        if self.error:
            raise self.error
        return self.result


def test_default_registry_contains_read_and_high_risk_specs():
    """默认注册表必须固定只读工具，并显式登记高风险写操作边界。"""
    registry = ToolRegistry()

    specs = {spec.name: spec for spec in registry.specs()}

    assert {"top_menu", "search_menu_by_taste", "search_orders", "rag_search"}.issubset(specs)
    assert specs["top_menu"].risk_level == "read"
    assert specs["search_orders"].risk_level == "read"
    assert specs["submit_refund_request"].risk_level == "high_risk"
    assert specs["submit_complaint"].risk_level == "high_risk"


def test_registry_rejects_duplicate_tool_names():
    """重复工具名必须在注册阶段失败，防止 Planner 得到不确定的工具定义。"""
    registry = ToolRegistry()
    duplicate = ToolSpec(
        name="top_menu",
        description="重复定义",
        input_schema={"type": "object"},
        output_schema={"type": "array"},
    )

    with pytest.raises(ValueError, match="工具名称重复"):
        registry.register(duplicate)


def test_registry_rejects_unknown_tool():
    """未知工具不能被 Planner 或 Executor 绕过白名单直接调用。"""
    registry = ToolRegistry()

    with pytest.raises(KeyError, match="未知工具"):
        registry.require("not_registered")


def test_registry_validates_arguments_and_invokes_async_adapter():
    """合法参数应通过 Schema 校验并调用异步适配器，返回 JSON 可序列化结果。"""
    tool = FakeAsyncTool(result={"items": ["宫保鸡丁"]})
    registry = ToolRegistry(
        bindings={"search_menu_by_taste": tool},
    )

    result = asyncio.run(registry.invoke("search_menu_by_taste", {"tag": "麻辣"}))

    assert result == {"items": ["宫保鸡丁"]}
    assert tool.calls == [{"tag": "麻辣"}]


def test_registry_rejects_missing_or_extra_arguments():
    """缺少必填字段或传入未声明字段时，必须在调用后端前拒绝请求。"""
    registry = ToolRegistry(bindings={"search_orders": FakeAsyncTool(result={})})

    with pytest.raises(ToolExecutionError, match="缺少必填参数"):
        asyncio.run(registry.invoke("search_orders", {}))
    with pytest.raises(ToolExecutionError, match="未声明参数"):
        asyncio.run(
            registry.invoke("search_orders", {"order_id": "A-001", "extra": True})
        )


def test_write_only_tool_is_blocked_without_real_adapter():
    """高风险写工具只有 Schema 时必须返回稳定错误，不能假装执行成功。"""
    registry = ToolRegistry()

    with pytest.raises(ToolExecutionError) as error:
        asyncio.run(registry.invoke("submit_refund_request", {"order_id": "A-001"}))

    assert error.value.code == "tool_unavailable"
    assert error.value.tool_name == "submit_refund_request"


def test_adapter_converts_backend_exception_to_stable_error():
    """后端异常必须转换为包含工具名和稳定错误码的统一异常。"""
    registry = ToolRegistry(
        bindings={"top_menu": FakeAsyncTool(error=RuntimeError("backend down"))},
    )

    with pytest.raises(ToolExecutionError) as error:
        asyncio.run(registry.invoke("top_menu", {}))

    assert error.value.code == "tool_execution_failed"
    assert error.value.tool_name == "top_menu"
