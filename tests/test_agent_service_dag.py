"""新服务 DAG 回归：恢复使用可信检查点，确认前禁止写入，不能混入历史外卖工具。"""

import asyncio
import copy
from dataclasses import replace

from dag.models import DAGGoal, DAGPlan, DAGTask
from intent.models import ModelDecision
from service.engine import RunEngine
from service.models import RunRequest
from tests.test_agent_service_api import Classifier, Extractor, MemoryStore, Tools


class CompositeClassifier(Classifier):
    """固定复合标签，只检验编排与执行，不冒充在线分类准确率测量。"""

    def decide(self, query, trace_id):
        """固定第十三类唯一标签；恢复时不得重复分类，不再注入独立布尔。"""
        return replace(super().decide(query, trace_id), intent="composite", scores={"composite": 1.0})


class Planner:
    """返回固定安全计划，用实际规划入口捕获当前工具白名单。"""

    def __init__(self, tasks):
        """注入准备节点和等待用户的写节点。"""
        self.tasks, self.calls = tasks, []

    async def plan(self, request, retry_feedback=()):
        """记录模型所见工具，禁止依赖旧外卖注册表。"""
        self.calls.append(request)
        # 合成夹具先按测试中已明确的业务类别建立目标关联；不使用生产 Planner 推导预期。
        labels = tuple(dict.fromkeys(task.intent for task in self.tasks))
        goals = tuple(DAGGoal(f"g{index}", "合成明确目标：" + label, "合成测试原文", "planned") for index, label in enumerate(labels))
        references = {label: goals[index].goal_id for index, label in enumerate(labels)}
        tasks = tuple(replace(task, goal_ids=(references[task.intent],)) for task in self.tasks)
        by_id = {task.task_id: task for task in tasks}
        # 测试中的下游节点会消费直接上游的事实，因此同时关联上游目标；未知依赖仍留给真实 Validator 拒绝。
        # 这里只补直接生产者的目标即可形成安全交集，不把所有目标复制到无关节点，仍能检查支路隔离。
        tasks = tuple(
            replace(
                task,
                goal_ids=tuple(dict.fromkeys((
                    *task.goal_ids,
                    *(goal_id for dependency in task.depends_on if dependency in by_id for goal_id in by_id[dependency].goal_ids),
                ))),
            )
            for task in tasks
        )
        return DAGPlan("fixture-plan", "test-boundary", "2", tasks, goals)


def test_dag_confirmation_resume_does_not_repeat_successful_prepare():
    """检查点恢复应复用已准备凭证，但只有本次明确确认的节点可执行。"""
    tasks = (DAGTask("coupons", "coupon", "query_coupon", {}),
             DAGTask("prepare", "refund_after_sale", "prepare_refund", {"voucherId": "fixture-voucher-1"}),
             DAGTask("refund", "refund_after_sale", "request_refund",
                     {"voucherId": "${prepare.voucherId}", "reason": "行程调整", "confirmationGrantId": "${prepare.confirmationGrantId}"},
                     ("prepare",), True))
    class CompositeTools(Tools):
        """新增独立优惠券只读目标，退款的准备/确认仍属于同一个目标。"""
        async def invoke(self, name, payload, request, task_id, action_version=1):
            """仅为明确的优惠券目标返回合成空列表，其他工具沿原确认夹具。"""
            if name == "query_coupon":
                self.calls.append((name, copy.deepcopy(payload), request.run_id, task_id))
                return {"coupons": []}
            return await super().invoke(name, payload, request, task_id, action_version)
    planner, tools, store = Planner(tasks), CompositeTools(), MemoryStore()
    engine = RunEngine(CompositeClassifier(), Extractor(), tools, store, planner)

    async def roundtrip(query, confirmed=False):
        """模拟可信 Spring 请求，收集真正的运行事件而不是直接检查计划对象。"""
        request = RunRequest(schemaVersion="2.0", userId="42", sessionId="fixture-session", runId="dag-run",
                             traceId=query, query=query, context={"confirmationAccepted": confirmed})
        captured = []

        async def emit(kind, payload, status="running", **kwargs):
            """保留事件内容，验证没有凭证泄漏。"""
            captured.append(dict(eventType=kind, payload=copy.deepcopy(payload), status=status))

        await engine.execute(request, emit)
        return captured

    first = asyncio.run(roundtrip("查优惠券并申请退款"))
    assert first[-1]["eventType"] == "confirmation_required"
    assert "isolated-reference" not in str(first)
    second = asyncio.run(roundtrip("确认退款", True))
    assert second[-1]["status"] == "succeeded"
    assert sorted(item[0] for item in tools.calls) == ["prepare_refund", "query_coupon", "request_refund"]
    assert len(planner.calls) == 1
    assert len(planner.calls[0].allowed_tools) == 17
    assert "top_menu" not in {item.name for item in planner.calls[0].allowed_tools}
    # 输出 Schema 必须自包含且只描述本工具，防止每个节点重复整份文档放大提示词与延迟。
    import json
    assert len(json.dumps([item.output_schema for item in planner.calls[0].allowed_tools])) < 80000
    assert all("tools" not in item.output_schema for item in planner.calls[0].allowed_tools)



def test_dag_rejects_confirmation_on_preparation_before_tools():
    """退款准备节点被模型误标确认时，重规划仍无效应安全报错且不得执行任何工具。"""
    tasks = (
        DAGTask("coupons", "coupon", "query_coupon", {}),
        DAGTask("prepare", "refund_after_sale", "prepare_refund",
                {"voucherId": "fixture-voucher-1"}, requires_confirmation=True),
        DAGTask("refund", "refund_after_sale", "request_refund",
                {"voucherId": "${prepare.voucherId}", "reason": "行程调整",
                 "confirmationGrantId": "${prepare.confirmationGrantId}"},
                ("prepare",), True),
    )
    planner, tools, store = Planner(tasks), Tools(), MemoryStore()
    engine = RunEngine(CompositeClassifier(), Extractor(), tools, store, planner)
    request = RunRequest(schemaVersion="2.0", userId="42", sessionId="fixture-session",
                         runId="invalid-prepare-confirmation", traceId="prepare-confirmation",
                         query="查优惠券并申请退款", context={})
    captured = []

    async def emit(kind, payload, status="running", **kwargs):
        """记录公开终态，验证非法计划不会退化成内部异常或局部执行。"""
        captured.append((kind, copy.deepcopy(payload), status))

    asyncio.run(engine.execute(request, emit))
    # 两次规划都误标时，服务返回稳定校验错误且没有准备或业务写入。
    assert len(planner.calls) == 2
    assert captured[-1][0] == "error"
    assert captured[-1][1]["code"] == "VALIDATION_ERROR"
    assert not tools.calls
    # 私有失败检查点保留两轮稳定拒绝码，不记录模型原响应、用户凭证或完整请求。
    rejected=store.load(request.run_id).get('planningRejections',[])
    assert len(rejected)==2 and all(row['codes'] for row in rejected),'缺少复合规划拒绝原因'



def test_dag_rejects_model_literal_confirmation_grant():
    """模型不能自行编造授权值，即使字符串满足工具 Schema 也必须整体拒绝。"""
    planner = Planner((DAGTask("refund", "refund_after_sale", "request_refund",
                              {"voucherId": "fixture-voucher-1", "reason": "调整", "confirmationGrantId": "invented"}, (), True),))
    tools, store = Tools(), MemoryStore()
    engine = RunEngine(CompositeClassifier(), Extractor(), tools, store, planner)
    request = RunRequest(schemaVersion="2.0", userId="42", sessionId="fixture-session", traceId="reject",
                         runId="invalid-plan", query="退款并查券", context={})
    captured = []

    async def emit(kind, payload, status="running", **kwargs):
        """保存整体拒绝结果，确保没有先执行一部分写操作。"""
        captured.append((kind, payload))

    asyncio.run(engine.execute(request, emit))
    assert captured[-1][0] == "error"
    assert not tools.calls


def test_composite_store_search_without_location_uses_real_catalog():
    """复合请求在缺城市和坐标时仍查询真实门店目录与优惠券，不追问内部城市代码或声称附近。"""
    tasks = (DAGTask("stores", "store_recommendation", "search_stores", {"sort": "RECOMMENDED"}),
             DAGTask("coupons", "coupon", "query_coupon", {}))
    planner = Planner(tasks)

    class ReadTools(Tools):
        """只返回测试合成的后端读取结果；记录真实工具调用顺序与参数。"""
        async def invoke(self, name, payload, request, task_id, action_version=1):
            """拒绝未声明工具，防止测试通过静态回答掩盖工具未调用。"""
            self.calls.append((name, copy.deepcopy(payload), request.run_id, task_id))
            if name == "search_stores":
                return {"stores": []}
            if name == "query_coupon":
                return {"coupons": []}
            raise AssertionError(f"未声明工具：{name}")

    tools, store = ReadTools(), MemoryStore()
    engine = RunEngine(CompositeClassifier(), Extractor(), tools, store, planner)
    request = RunRequest(schemaVersion="2.0", userId="42", sessionId="fixture-session", traceId="no-location",
                         runId="no-location-run", query="推荐餐厅并查询我的优惠券", context={})
    captured = []

    async def emit(kind, payload, status="running", **kwargs):
        """保留事件，以实际终态与答复检查无定位复合链路。"""
        captured.append((kind, copy.deepcopy(payload), status))

    asyncio.run(engine.execute(request, emit))
    assert captured[-1][0] == "run_completed"
    assert sorted(item[0] for item in tools.calls) == ["query_coupon", "search_stores"]
    assert next(item[1] for item in tools.calls if item[0] == "search_stores") == {"sort": "RECOMMENDED"}
    assert "未获取定位" in captured[-1][1]["message"]


def test_composite_model_guessed_city_requires_trusted_input():
    """模型给出无来源城市时先追问可信输入，不执行优惠券支路或错误城市门店查询。"""
    planner = Planner((DAGTask("stores", "store_recommendation", "search_stores", {"cityCode": "110100"}),
                       DAGTask("coupons", "coupon", "query_coupon", {})))
    tools, store = Tools(), MemoryStore()
    engine = RunEngine(CompositeClassifier(), Extractor(), tools, store, planner)
    request = RunRequest(schemaVersion="2.0", userId="42", sessionId="fixture-session", traceId="invented-city",
                         runId="invented-city-run", query="推荐餐厅并查询我的优惠券", context={})
    captured = []

    async def emit(kind, payload, status="running", **kwargs):
        """只收集路由结果，不进行任何真实后端请求。"""
        captured.append((kind, copy.deepcopy(payload), status))

    asyncio.run(engine.execute(request, emit))
    assert captured[-1][0] == "input_required"
    assert captured[-1][1]["inputKey"] == "cityCode"
    assert len(planner.calls) == 1
    assert not tools.calls
