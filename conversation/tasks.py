"""AG03内部任务类型：可信执行许可与控制回执，不向模型暴露授权或检查点。

此模块属于Spring受理到Agent持久执行之间的边界，依赖冻结2.2契约和Pydantic。
结构校验不能替代Spring权威状态复核，所有身份必须来自内部JWT及持久受理记录。
"""
import copy
import hashlib
from functools import lru_cache
from typing import Any
from pydantic import BaseModel,ConfigDict
from conversation.models import ConversationScope,canonical
from service.contracts import Contracts


@lru_cache(maxsize=1)
def task_contracts():
    """进程内只加载一次冻结契约；避免每次短事务校验重复解析大YAML，不缓存业务许可。"""
    return Contracts()


def digest(value):
    """稳定JSON摘要仅用于身份/正文冲突核验，不作为授权、密码或可执行资源。"""
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()


def task_key(scope,task_id):
    """统一完整scope和任务身份编码；只作索引，不代替任何身份/版本或执行许可校验。"""
    return digest([scope.key,task_id])


class TaskValue(BaseModel):
    """冻结内部原始载荷；返回深复制避免调用方修改已验证身份。"""
    model_config=ConfigDict(extra='forbid',frozen=True)
    value: dict[str,Any]

    @classmethod
    def parse(cls,value):
        """使用单一受控Schema入口，非法字段/类型直接拒绝，不宽松修复。"""
        task_contracts().task_payload(cls.entry,value)
        return cls(value=copy.deepcopy(value))

    def wire(self):
        """返回独立传输对象，私有结构不能被模型作为普通context写入。"""
        return copy.deepcopy(self.value)


# 各入口共享完整Schema，代码只给可信调用方明确的领域名称。
from typing import ClassVar
class TaskFence(TaskValue):
    """task/run/turn及三类版本绑定；运行期间不能以新值覆盖原许可。"""
    entry:ClassVar[str]='taskFence'

    @property
    def scope(self):
        """转换成AG02同库账本范围，不丢失epoch隔离。"""
        s=self.value['scope'];return ConversationScope(user_id=s['userId'],session_id=s['sessionId'],epoch=s['conversationEpoch'])

    @property
    def task_key(self):
        """全范围task索引；相同task字符串在不同账号中不能互相命中。"""
        return task_key(self.scope,self.value['conversationTaskId'])


class TurnAdmission(TaskValue):
    """普通轮次受理，不等于生命周期命令，commandId允许为空。"""
    entry:ClassVar[str]='turnAdmission'


class TaskDecision(TaskValue):
    """输入归属解释候选；仍须确定性目标/原文/分数校验，不签发工具授权。"""
    entry:ClassVar[str]='taskDecision'


class ControlAck(TaskValue):
    """持久安全停点或不确定回执；uncertain不能当作未执行业务。"""
    entry:ClassVar[str]='controlAck'


class CommittedControl(BaseModel):
    """内部可信提交引用，仅用于将Spring提交与原Agent收件回执关联。"""
    model_config=ConfigDict(extra='forbid',frozen=True,strict=True)
    command_id:str
    scope:ConversationScope
    action:str
    focus_version:int


class TaskConflict(ValueError):
    """稳定内部冲突，不携带SQL、原文或私有业务结果。"""


class TaskFenced(TaskConflict):
    """旧许可/晚响应已被隔离；调用方必须停止后续模型、工具和完成发布。"""
