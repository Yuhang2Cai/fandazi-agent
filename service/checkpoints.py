"""AG06检查点所有权：事件循环固定独立状态，线程内只消费，不重复复制完整业务快照。

不决定业务合法性、裁剪事实或合并保存时机。源状态深拷贝后归本对象独占；存储消费
只发生一次，调试payload返回另一个副本，不向调用者泄露正在提交的可变引用。
"""
import threading
from service.telemetry import trace_copy


class OwnedCheckpoint:
    """内部单次所有权凭证；由freeze_checkpoint创建，保存身份和原检查点版本供CAS核对。"""
    def __init__(self,payload):
        """接管已经独立的私有字典；调用方应通过工厂冻结，不能再持有或修改传入字典。"""
        self._payload=payload;self._lock=threading.Lock()
        self._identity=tuple(payload.get(key) for key in ('runId','userId','sessionId'))
        self._source_checkpoint_version=payload.get('checkpointVersion',0)

    @property
    def identity(self):
        """只读的冻结归属锚点；补元数据或调试检查都不能改绑到其他run/user/session。"""
        return self._identity

    @property
    def source_checkpoint_version(self):
        """只读的原检查点版本；存储加版本后仍保持原值，不能把旧状态伪装成新快照。"""
        return self._source_checkpoint_version

    @property
    def payload(self):
        """返回供检查的防御性副本，存储热路径不调用此属性；消费后不再暴露状态。"""
        with self._lock:
            if self._payload is None:raise ValueError('快照已消费')
            return trace_copy(self._payload)

    def stamp_task_checkpoint(self,task_id,generation,version):
        """仅在真实guard/CAS通过后补三个持久元数据，不修改业务事实或原版本锚点。"""
        with self._lock:
            if self._payload is None:raise ValueError('快照已消费')
            self._payload.update(conversationTaskId=task_id,executionGeneration=generation,checkpointVersion=version)

    def take_for_storage(self):
        """将私有字典一次转交同步存储，随后本对象不再持有引用；重复消费明确失败。"""
        with self._lock:
            if self._payload is None:raise ValueError('快照已消费')
            payload=self._payload;self._payload=None
            return payload


def freeze_checkpoint(state):
    """在调用线程、任何存储await之前深拷贝完整状态；输入须是原检查点字典，不删任何字段。"""
    if not isinstance(state,dict):raise TypeError('检查点必须是字典')
    return OwnedCheckpoint(trace_copy(state))
