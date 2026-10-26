"""AG07-04真实HTTP/MySQL组合装配：仅替换模型为固定问候，保留产品路由、准入与持久回执。

闩锁仅在第一次已获准入的输入上制造确定占用，最多20秒，不模拟HTTP拒绝或数据库结果。
不提供领域工具，不加载生产模型凭据；本模块只能由已冻结的本机驱动调用。
"""
import asyncio
import threading
from types import SimpleNamespace
from service.app import create_app
from service.state import MySqlRunStore
from conversation.store import ConversationStore
from conversation.task_store import TaskStore
from service.task_inputs import TaskInputCoordinator
from service.admission import retain_sync_work


def create_admission_app(secret, database):
    """输入自有MySQL引擎，返回真实产品应用及本轮屏障；调用器负责关闭数据库连接池。"""
    state = dict(entered=threading.Event(), released=asyncio.Event(), calls=0, classified=0)
    store = TaskStore(MySqlRunStore(database), ConversationStore(database))

    def classify(query, trace, **kwargs):
        """明确模型替身只接受两次冻结问候；不得生成新业务意图或外部发送。"""
        with retain_sync_work():
            if query != '你好' or state['classified'] >= 2:
                raise ValueError('unregistered_classifier_input')
            state['classified'] += 1
            return SimpleNamespace(intent='greeting')

    async def no_semantic(*args):
        """审核整句应由原规则处理；意外进入语义模型即失败，不返回虚构结果。"""
        raise AssertionError('unexpected_semantic_model')

    class HeldCoordinator(TaskInputCoordinator):
        """保留父类所有身份/Schema/事务行为，只添加一次可证明的测试占用窗口。"""
        async def interpret(self, payload):
            """首输入在真实准入后挂起，后续输入不重置闩锁或自动补额。"""
            state['calls'] += 1
            if state['calls'] > 2:
                raise AssertionError('input_budget_exceeded')
            if state['calls'] == 1:
                state['entered'].set()
                await asyncio.wait_for(state['released'].wait(), timeout=20)
            return await super().interpret(payload)

    engine = SimpleNamespace(classifier=SimpleNamespace(decide=classify),
                             context_settings={}, context_resolver=None)
    engine.task_inputs = HeldCoordinator(engine, store, no_semantic)
    app = create_app(engine, secret)
    if not app.state.admission.enabled:
        raise ValueError('admission_not_enabled')
    app.state.journey = state
    return app
