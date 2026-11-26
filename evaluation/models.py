"""定义场景和实测结果契约；结构版本及非法耗时由Pydantic统一拒绝。"""
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field


class ScenarioCase(BaseModel):
    """一条合成场景；expected仅是评测标准，context只接受真实测试资源。"""
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["1"] = "1"
    case_id: str = Field(min_length=1)
    query: str = Field(min_length=1)
    expected: dict[str, Any]
    context: dict[str, Any] = Field(default_factory=dict)


class EvaluationResult(BaseModel):
    """保存公开观测及耗时，不保存令牌、凭证、原始事件或用户业务正文。"""
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["1"] = "1"
    case_id: str
    observed: dict[str, Any]
    elapsed_ms: float = Field(ge=0, allow_inf_nan=False)
    first_event_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    # 有效文字/卡片/追问与进度首事件分别计量；缺观测保持None，不使用完整耗时推定。
    first_content_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    error_type: str | None = None
