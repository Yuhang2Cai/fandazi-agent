"""CC10 真实 CAS 竞争适配器的入口契约测试。

该测试不伪造数据库冲突结果，只验证验收适配器仍挂在生产引擎实际使用的
``prepare_append`` 读取边界。若生产追加入口调整而适配器没有同步，测试必须失败，
防止后续真实链路因未命中暂停点而被误判为环境超时。
"""
import asyncio
import json
from types import SimpleNamespace

from tests import context_cas_interrupt_app


class _Scope:
    """提供适配器写入竞争标记所需的最小可信 scope 视图。"""

    key = "scope-for-adapter-test"

    def model_dump(self):
        """返回第二进程登记器消费的公开身份字段。"""
        return {"user_id": "user-1", "session_id": "session-1", "epoch": "epoch-1"}


class _Store:
    """记录生产准备入口调用；返回结构与 ConversationStore 保持一致。"""

    def __init__(self):
        self.prepare_calls = 0

    def prepare_append(self, scope, source_id, **kwargs):
        """模拟已完成的真实材料读取，版本值由适配器原样写入竞争标记。"""
        self.prepare_calls += 1
        return {"scope": {"version": 3, "active": True}, "next_seq": 1}

    def load_append_position(self, scope, source_id, **kwargs):
        """保留旧接口以证明测试不会依赖已经退出生产路径的读取入口。"""
        raise AssertionError("CAS 适配器不应再依赖 load_append_position")

    def append_events(self, scope, events, expected_version, **kwargs):
        """提供适配器安装所需接口，本测试不改变或伪造追加结果。"""
        return SimpleNamespace(status="accepted", version=expected_version + 1, reason=None)


class _Engine:
    """用实际批次调用形状触发适配器，避免只检查函数名或源码文本。"""

    def __init__(self):
        self.conversation_store = _Store()

    async def _append_context_batch(self, state, items, *, checkpoint=None):
        """复现生产引擎在同一批次内调用 ``prepare_append`` 的行为。"""
        source = state["conversationSource"]
        return self.conversation_store.prepare_append(_Scope(), source["sourceMessageId"], connection=object())


def test_adapter_pauses_after_current_prepare_append(monkeypatch, tmp_path):
    """生产准备读取完成后必须生成一次真实版本标记，并自动解除 armed 状态。"""
    runtime = tmp_path.resolve()
    paths = {name: runtime / f"cc10-cas-{name}.json" for name in ("control", "marker", "release", "audit")}
    paths["control"].write_text(json.dumps({"armed": True, "scope_key": _Scope.key}), encoding="utf-8")
    # 预置 release 只让单元测试立即越过等待；真实链路仍由第二进程在登记成功后创建该文件。
    paths["release"].write_text("released", encoding="utf-8")
    monkeypatch.setenv("CC10_EXPERIMENT_RUNTIME", str(runtime))
    for name, path in paths.items():
        monkeypatch.setenv(f"CC10_CAS_{name.upper()}", str(path))
    engine = _Engine()
    monkeypatch.setattr("service.providers.build_engine", lambda: engine)
    monkeypatch.setattr("service.app.create_app", lambda *, engine: engine)

    adapted = context_cas_interrupt_app.create_app()
    state = {
        "runId": "run-1",
        "conversationTraceId": "trace-1",
        "conversationSource": {"sourceMessageId": "source-1", "turnSequence": 2},
    }
    result = asyncio.run(adapted._append_context_batch(state, (("user", {"text": "取消"}),), checkpoint={"status": "cancelled"}))

    marker = json.loads(paths["marker"].read_text(encoding="utf-8"))
    control = json.loads(paths["control"].read_text(encoding="utf-8"))
    assert result["scope"]["version"] == 3 and engine.conversation_store.prepare_calls == 1
    assert marker["version"] == 3 and marker["source_id"] == "source-1"
    assert marker["event"]["body"] == {"text": "取消"} and control["armed"] is False
