"""将现有后端工具适配为 DAG 统一异步调用接口。

本模块位于 DAG Executor 与 LangChain 工具之间，负责隐藏具体工具的同步或异步调用
差异，并把后端异常、工具不可用和不可序列化结果转换为稳定的内部错误契约。它不负责
决定工具是否允许调用，工具白名单和参数 Schema 由 ``dag.tool_registry`` 负责。
"""

import inspect
import json
from collections.abc import Callable, Mapping
from typing import Any


class ToolExecutionError(RuntimeError):
    """表示工具调用失败，并携带可供 DAG 节点统计的稳定错误信息。"""

    def __init__(
        self,
        tool_name: str,
        code: str,
        message: str,
        cause: Exception | None = None,
    ) -> None:
        """保存工具名、稳定错误码和排障原因，不改变上层路由状态。"""
        self.tool_name = tool_name
        self.code = code
        self.cause = cause
        super().__init__(f"工具 {tool_name} 执行失败（{code}）：{message}")


class LangChainToolAdapter:
    """把 LangChain StructuredTool 或兼容工具转换成统一异步适配器。"""

    def __init__(
        self,
        tool: Any,
        tool_name: str,
        argument_mapper: Callable[[Mapping[str, Any]], Mapping[str, Any]] | None = None,
    ) -> None:
        """注入底层工具和可选参数转换器，以兼容历史工具参数名。"""
        self._tool = tool
        self._tool_name = tool_name
        self._argument_mapper = argument_mapper or (lambda arguments: arguments)

    async def invoke(self, arguments: Mapping[str, Any]) -> Any:
        """调用底层工具并验证结果可以安全序列化为 JSON。"""
        mapped_arguments = self._argument_mapper(arguments)
        try:
            # 优先使用 LangChain 的异步入口；同步工具则退回 invoke 或直接可调用对象。
            async_method = getattr(self._tool, "ainvoke", None)
            if callable(async_method):
                result = async_method(dict(mapped_arguments))
            else:
                sync_method = getattr(self._tool, "invoke", None)
                callable_method = sync_method if callable(sync_method) else self._tool
                if not callable(callable_method):
                    raise ToolExecutionError(
                        self._tool_name,
                        "tool_unavailable",
                        "底层工具没有可调用入口",
                    )
                result = callable_method(dict(mapped_arguments))

            # 兼容同步返回值和协程返回值，统一在这里等待异步结果。
            if inspect.isawaitable(result):
                result = await result

            # Executor 需要把结果写入 DAG 状态，因此提前拒绝不可序列化对象。
            json.dumps(result, ensure_ascii=False, allow_nan=False)
            return result
        except ToolExecutionError:
            raise
        except (TypeError, ValueError) as exc:
            raise ToolExecutionError(
                self._tool_name,
                "invalid_tool_result",
                "工具返回值不能序列化为 JSON",
                exc,
            ) from exc
        except Exception as exc:
            # 不向 DAG 泄露底层 SDK 异常类型作为控制信号，只保留稳定错误码和原始原因。
            raise ToolExecutionError(
                self._tool_name,
                "tool_execution_failed",
                str(exc),
                exc,
            ) from exc
