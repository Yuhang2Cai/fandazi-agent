"""模型调用预算入口：对完整序列化请求计量，并扣除输出、瞬时占用和模板余量。

本模块只做本地核算，依赖已核实的部署配置，不访问模型或猜测第三方窗口。
当前计量器按 UTF-8 字节给出保守额度；部署须核实此上界与服务端额外模板余量。
"""
from dataclasses import dataclass,field
import copy
from typing import Any
from pydantic import BaseModel,ConfigDict,Field,model_validator
from conversation.models import canonical,validate_public


# 唯一支持的计量版本；未知版本拒绝，以免误把字符数当实际 token 上界。
ESTIMATOR_VERSION='utf8-bytes-upper-bound-r1'


def count_text(value):
    """计量公开正文：字符串保持原文，结构按稳定 JSON 编码；非法 Unicode/NaN 拒绝。"""
    text=value if isinstance(value,str) else canonical(value)
    return len(text.encode('utf-8'))


def serialize_request(request):
    """生成与核算一致的完整 JSON 请求，包括工具定义和输出参数，不省略协议包装。"""
    return canonical(request)


class BudgetProfile(BaseModel):
    """一个部署调用入口的验证配置；所有数值为额度单位，不能继承未经核实的默认窗口。"""
    model_config=ConfigDict(extra='forbid',strict=True,frozen=True)
    model: str=Field(min_length=1)
    window_tokens: int=Field(gt=0)
    output_tokens: int=Field(gt=0)
    wrapper_tokens: int=Field(ge=0)
    transient_tokens: int=Field(ge=0)
    safety_tokens: int=Field(ge=0)
    estimator_version: str
    window_verified: bool
    verification_ref: str=Field(min_length=1)
    recent_turns: int=Field(gt=0)
    middle_tool_result_max_tokens: int=Field(ge=0)
    facts_max_tokens: int=Field(gt=0)

    @model_validator(mode='after')
    def valid_deployment(self):
        """核对部署证据及最小请求；缺证据或预留已吃满窗口时启动即拒绝。"""
        if not self.window_verified or not self.verification_ref.strip() or not self.model.strip():
            raise ValueError('模型窗口尚未核实')
        if self.estimator_version!=ESTIMATOR_VERSION:raise ValueError('不支持的计量器版本')
        minimum=dict(model=self.model,messages=[dict(role='user',content='')],max_tokens=self.output_tokens)
        reserved=self.output_tokens+self.wrapper_tokens+self.transient_tokens+self.safety_tokens
        if count_text(minimum)+reserved>self.window_tokens:raise ValueError('部署窗口无法容纳最小请求')
        return self


def load_profile(settings,callsite):
    """按明确调用入口读取配置；缺入口或配置非法抛 ValueError，不借用其他模型的窗口。"""
    profiles=settings.get('budget',{}).get('profiles',{})
    if not isinstance(profiles,dict) or callsite not in profiles:raise ValueError('调用入口缺少已核实预算：'+str(callsite))
    return BudgetProfile.model_validate(profiles[callsite])


@dataclass(frozen=True)
class ModelBudget:
    """单次只读渲染参数；事实/取证范围由可信调用方指定，不从用户文本猜身份或授权。

    fixed_messages 与 tool_definitions 是该调用实际固定提示/工具结构；evidence 必保留，
    optional_evidence 可先裁剪。required_source_refs 保护必须完整保留的历史轮次。
    intent/goal_ref 只缩小既有事实范围，related_entity_keys 指定本次必需对象。
    """
    profile: BudgetProfile
    fixed_messages: tuple[dict,...]=()
    tool_definitions: tuple[dict,...]=()
    evidence: tuple[dict,...]=()
    optional_evidence: tuple[dict,...]=()
    required_source_refs: tuple[str,...]=()
    related_entity_keys: tuple[str,...]=()
    intent: str|None=None
    goal_ref: str|None=None
    current_source_id: str|None=None

    def __post_init__(self):
        """只校验公开取证，固定协议工具定义不作为会话事实；配置不合法在模型调用前失败。"""
        if not isinstance(self.profile,BudgetProfile):raise ValueError('预算必须使用已校验配置')
        validate_public(self.evidence);validate_public(self.optional_evidence)
        canonical([self.fixed_messages,self.tool_definitions,self.evidence,self.optional_evidence])

    def request(self,messages):
        """构造精确核算的普通消息请求；历史工具记录是数据，绝不伪造原生工具调用。"""
        payload=dict(model=self.profile.model,messages=copy.deepcopy(list(self.fixed_messages)+list(messages)),max_tokens=self.profile.output_tokens)
        if self.tool_definitions:payload['tools']=copy.deepcopy(list(self.tool_definitions))
        return payload

    def measure(self,request):
        """返回完整占用与硬上限结果；调用方只能发送 fits=true 的同一序列化请求。"""
        profile=self.profile
        measured=count_text(serialize_request(request))+profile.wrapper_tokens
        total=measured+profile.output_tokens+profile.transient_tokens+profile.safety_tokens
        return dict(estimator_version=profile.estimator_version,input_tokens=measured,
            output_tokens=profile.output_tokens,transient_tokens=profile.transient_tokens,
            safety_tokens=profile.safety_tokens,wrapper_tokens=profile.wrapper_tokens,
            total_tokens=total,window_tokens=profile.window_tokens,fits=total<=profile.window_tokens)
