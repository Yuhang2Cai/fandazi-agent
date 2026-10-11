"""会话数据契约：隔离范围、不可变事件及快照，依赖 Pydantic 严格校验。

这些类型仅表达公开上下文；价格资格必须由业务工具实时复核，确认凭证仅留在
原私有运行检查点。来源及输入顺序必须来自已验证的 Spring 信封。
"""
from typing import Any, Literal
import hashlib
import json
from pydantic import BaseModel, ConfigDict, Field, field_validator


# 公开事实拒绝内部授权字段；普通用户原文字符串不做有损替换或删除。
PRIVATE_KEYS=frozenset({"confirmationGrantId","confirmationGrant","grantId","token","password",
                        "authorization","idempotencyKey","jwt","apiKey","secret","confirmationAccepted",
                        "paymentConfirmationGrantId","paymentConfirmationExpiresAt","confirmationExpiresAt"})


def validate_public(value):
    """递归检查结构键，不将用户原文中的普通词语当密钥删除；非法公开材料抛 ValueError。"""
    if isinstance(value,dict):
        if PRIVATE_KEYS.intersection(value):
            raise ValueError("公开上下文包含私有授权字段")
        for item in value.values():
            validate_public(item)
    elif isinstance(value,(tuple,list)):
        for item in value:
            validate_public(item)
    return value


def canonical(value):
    """用稳定 UTF-8 JSON 表示计算事实摘要，拒绝 NaN/无穷值，保留中文及原始空白。"""
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)


class ConversationScope(BaseModel):
    """可信用户、会话和 epoch 的最小隔离键；任何一项变化都不召回旧对象。"""
    model_config=ConfigDict(extra="forbid",frozen=True,strict=True)
    user_id: str=Field(min_length=1,max_length=100)
    session_id: str=Field(min_length=1,max_length=100)
    epoch: str=Field(min_length=1,max_length=100)

    @property
    def key(self):
        """长度前缀由 JSON 数组编码提供，摘要仅作数据库索引，不作为身份授权。"""
        return hashlib.sha256(canonical([self.user_id,self.session_id,self.epoch]).encode()).hexdigest()


class ConversationEvent(BaseModel):
    """公开事件的可信顺序与来源；event_seq 是输入轮内稳定序号，不能用完成时间排序。"""
    model_config=ConfigDict(extra="forbid",frozen=True,strict=True)
    source_id: str=Field(min_length=1,max_length=100)
    turn_seq: int=Field(ge=1)
    event_seq: int=Field(ge=0)
    run_id: str=Field(min_length=1,max_length=100)
    trace_id: str=Field(min_length=1,max_length=100)
    kind: Literal["user","assistant","tool_call","tool_result","presentation","constraint","correction","pending","turn_closed","source_gap"]
    body: dict[str,Any]

    @field_validator("body")
    @classmethod
    def public_body(cls,value):
        """阻止公开账本落入交易凭证；正文须能稳定序列化，否则拒绝追加。"""
        validate_public(value)
        canonical(value)
        return value

    @property
    def fingerprint(self):
        """重试可改变 trace/run，事实身份以来源、轮次、序号、类型及精确正文判定。"""
        return hashlib.sha256(canonical(dict(source_id=self.source_id,turn_seq=self.turn_seq,event_seq=self.event_seq,
                                             kind=self.kind,body=self.body)).encode()).hexdigest()


class AppendResult(BaseModel):
    """追加结果明确区分接受、完全重复及冲突；冲突不允许调用方宣称状态已更新。"""
    model_config=ConfigDict(extra="forbid",frozen=True)
    status: Literal["accepted","duplicate","conflict"]
    version: int=Field(ge=0)
    reason: str=""


class ContextSnapshot(BaseModel):
    """按工作版本固定的只读输入；派生事实不能替代原始事件和独立私有检查点。"""
    model_config=ConfigDict(extra="forbid",frozen=True)
    scope: ConversationScope
    version: int=0
    active: bool=True
    events: tuple[ConversationEvent,...]=()
    entities: tuple[dict,...]=()
    # 焦点仅由真实详情结果产生；按输入轮保存同轮多目标，不能用最后完成时间覆盖。
    focus: tuple[dict,...]=()
    presentations: tuple[dict,...]=()
    constraints: tuple[dict,...]=()
    corrections: tuple[dict,...]=()
    pending: tuple[dict,...]=()
    summaries: tuple[dict,...]=()
    summary_through_seq: int=0
    recent_from_seq: int=1
    source_gap: bool=False
