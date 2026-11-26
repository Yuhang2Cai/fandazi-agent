"""服务输入模型：协议字段与可信上下文由权威 YAML 校验，不允许额外身份或授权字段。"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field,PrivateAttr


class RunRequest(BaseModel):
    """一轮内部请求，runId 由 Spring 分配；恢复轮次只更新 traceId。"""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    # 上下文协议与 intentSchemaVersion 分离，新增版本仍使用 B2 十三类单标签。
    schema_version: Literal["2.0", "2.1", "2.2", "2.3"] = Field(alias="schemaVersion")
    user_id: str = Field(alias="userId", min_length=1)
    session_id: str = Field(alias="sessionId", min_length=1)
    trace_id: str = Field(alias="traceId", min_length=1)
    run_id: str = Field(alias="runId", min_length=1)
    query: str = Field(min_length=1, max_length=4000)
    context: dict[str, Any]
    # 仅保存本次入口已完成的持久认领引用；不进入JSON、模型、公开事件或客户端可设置字段。
    _task_claim:Any=PrivateAttr(default=None)
    # 只读准入核查保留同次权威返回；不进入协议或持久状态，认领时一次性消费。
    _admission_authority:Any=PrivateAttr(default=None)
    # 仅执行准备阶段从已激活目标合同取得，按工具节点缩小归属；不进入JSON或接受外部字段赋值。
    _tool_goal_ids:tuple[str,...]|None=PrivateAttr(default=None)


class ToolFailure(RuntimeError):
    """工具的稳定公开错误；不携带内部响应正文、密钥或数据库堆栈。"""

    def __init__(self, code: str, message: str, retryable: bool = False, uncertain: bool = False):
        """记录错误类别；写入结果不确定时，调用方必须先查询事实而不能盲目重发。"""
        super().__init__(message)
        self.code, self.retryable, self.uncertain = code, retryable, uncertain


class Slots(BaseModel):
    """模型只能补业务查询槽位，不能输出用户身份、价格、凭证或幂等键。"""

    model_config = ConfigDict(extra="forbid")
    keyword: str | None = Field(default=None, max_length=100)
    # 查询与购买共享 group_buy_order 标签，槽位只细分处理动作，不重新决定一级意图。
    operation: Literal["query", "purchase"] | None = None
    # 只细分已有 group_buy_order 的读取资源；不新增意图、工具或身份，旧检查点缺值默认查订单。
    queryTarget: Literal["orders", "vouchers"] | None = None
    category: str | None = Field(default=None, max_length=100)
    cityCode: str | None = Field(default=None, max_length=20)
    storeId: str | None = Field(default=None, max_length=100)
    dealId: str | None = Field(default=None, max_length=100)
    orderId: str | None = Field(default=None, max_length=100)
    voucherId: str | None = Field(default=None, max_length=100)
    quantity: int | None = Field(default=None, ge=1, le=100)
    reason: str | None = Field(default=None, min_length=1, max_length=500)
    subject: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, min_length=1, max_length=2000)
    # 只对应已有读取工具字段，不能把未支持的日期/设施条件包装成工具筛选。
    rating: float | None = Field(default=None,ge=1,le=5)
    page: int | None = Field(default=None,ge=0)
    sort: Literal['RECOMMENDED','PRICE_ASC','PRICE_DESC','DISTANCE'] | None = None
    status: Literal['PENDING_PAYMENT','PAID','PARTIALLY_USED','USED','REFUNDED','EXPIRED','CANCELLED','UNUSED','REDEEMED'] | None = None
