"""CC-03 必要事实测试：人工固定原文、作用域及预期，不从生产投影计算答案。"""
from pathlib import Path
import importlib
import pytest
from tests.test_conversation_store import repository
from conversation.models import ConversationEvent,ConversationScope,ContextSnapshot


@pytest.fixture
def facts():
    """缺模块触发指定红测；其后直接测试公开结果转换和原文候选校验。"""
    assert Path(__file__).resolve().parents[1].joinpath("conversation/facts.py").is_file(), "CC-03 尚未实现必要事实"
    return importlib.import_module("conversation.facts")


def test_only_validated_backend_results_become_known_objects(facts):
    """真实工具 schema 校验通过才登记，用户名称不能升级为已核验资源 ID。"""
    from tests.test_agent_service_api import Tools
    result=facts.public_tool_result("list_user_vouchers",{"vouchers":Tools().vouchers},"source-1:1",1)
    assert [row["resource_id"] for row in result["objects"]]==["fixture-voucher-1","fixture-voucher-2"]
    assert all(row["resource_type"]=="voucher" and row["provenance"]=="backend_verified" for row in result["objects"])
    with pytest.raises(ValueError):facts.public_tool_result("get_store_detail",{"store":{"name":"只给了名字"}},"source-1:2",1)
    mention=facts.user_mention("用户说的同名分店","source-1:0")
    assert mention["provenance"]=="user_mentioned" and mention["resource_id"] is None


def test_preparation_credentials_never_enter_public_tool_facts(facts):
    """准备结果可保留公开报价事实，但确认凭证和私有过期时间不可进入会话投影。"""
    result=facts.public_tool_result("create_purchase_quote",dict(quoteId="quote-synthetic",dealId="deal-synthetic",quantity=2,
        subtotalCents=10000,discountCents=0,totalCents=10000,dealVersion=1,
        expiresAt="2030-01-01T00:00:00Z",confirmationGrantId="synthetic-private-only"),"source-1:1",1)
    assert "synthetic-private-only" not in str(result)
    assert result["objects"][0]["resource_type"]=="quote"
    assert result["objects"][0]["resource_id"]=="quote-synthetic"


def candidate(query,field,value,**overrides):
    """人工指定完整原文 span 和当前目标，金额/人数/份数预期分别登记。"""
    return dict(field=field,value=value,raw=query,start=0,end=len(query),operation="set",scope="current_goal",
                confidence=0.99,**overrides)


@pytest.mark.parametrize("field,value",[("budget_per_person_cents",8000),("budget_total_cents",24000),("party_size",3),("quantity",2)])
def test_typed_constraints_keep_budget_units_and_party_separate(facts,field,value):
    """合法类型保持字段和口径，人数不自动换成购买份数。"""
    query="三个人，人均80元，总预算240元，购买两份"
    result=facts.validate_candidate(query,candidate(query,field,value),"source-1:0",())
    assert result["status"]=="active" and result["field"]==field and result["value"]==value
    assert result["source_refs"]==["source-1:0"] and result["scope"]=="current_goal"


@pytest.mark.parametrize("change",[{"raw":"没有说过的内容"},{"start":1},{"field":"userId"},
                                    {"scope":"all_users"},{"confidence":0.1},{"value":"8000"}])
def test_invalid_uncertain_candidates_preserve_raw_text_without_mutating_constraints(facts,change):
    """无原文证据、错误字段/范围/类型或低置信度不能覆盖现有生效限制。"""
    query="人均80元";raw=candidate(query,"budget_per_person_cents",8000);raw.update(change)
    result=facts.validate_candidate(query,raw,"source-2:0",())
    assert result["status"]=="unresolved" and result["source_text"]==query


def test_missing_goal_and_negative_polarity_are_not_silently_confirmed(facts):
    """跨目标候选必须有合法目标；否定原文不能被正向 set 解释抹掉。"""
    query="不要第二家"
    raw=candidate(query,"excluded_entity","store-b");raw["goal_ref"]="unknown-goal"
    assert facts.validate_candidate(query,raw,"source-2:0",())["status"]=="unresolved"
    assert facts.validate_candidate(query,candidate(query,"category","火锅"),"source-2:0",())["status"]=="unresolved"


@pytest.mark.parametrize("field,value,query",[("budget_per_person_cents",6000,"人均80元"),
    ("budget_per_person_cents",8000,"预算80元"),("quantity",3,"三个人用餐"),("party_size",2,"购买两份")])
def test_correct_raw_span_cannot_justify_invented_number_or_unit(facts,field,value,query):
    """模型即使返回正确原文 span，也不能更换数值或把人数/份数、预算口径互换。"""
    assert facts.validate_candidate(query,candidate(query,field,value),"source:0",())["status"]=="unresolved"


def test_text_constraint_value_must_be_explicit_in_original_span(facts):
    """理由正文不能只靠 span 合法就被模型换成另一段话。"""
    query="原因是行程变化"
    assert facts.validate_candidate(query,candidate(query,"reason","门店无法接待"),"source:0",())["status"]=="unresolved"
    assert facts.validate_candidate(query,candidate(query,"reason","行程变化"),"source:0",())["status"]=="active"


def test_correction_preserves_original_fact_and_requires_existing_target(facts):
    """修订追加 supersedes 关系而不删除旧限制；找不到目标的纠正保持未解析。"""
    projection=importlib.import_module("conversation.projection")
    scope=ConversationScope(user_id="synthetic",session_id="facts",epoch="epoch-1")
    initial="人均80元";changed="人均改成60元"
    original=facts.validate_candidate(initial,candidate(initial,"budget_per_person_cents",8000),"source-1:0",())
    correction=candidate(changed,"budget_per_person_cents",6000)
    correction.update(operation="replace",supersedes=original["fact_id"])
    events=[ConversationEvent(source_id="source-1",turn_seq=1,event_seq=0,run_id="run",trace_id="trace",kind="user",body={"text":initial}),
            ConversationEvent(source_id="source-1",turn_seq=1,event_seq=1,run_id="run",trace_id="trace",kind="constraint",body={"candidate":candidate(initial,"budget_per_person_cents",8000)}),
            ConversationEvent(source_id="source-2",turn_seq=2,event_seq=0,run_id="run",trace_id="trace",kind="user",body={"text":changed}),
            ConversationEvent(source_id="source-2",turn_seq=2,event_seq=1,run_id="run",trace_id="trace",kind="correction",body={"candidate":correction})]
    result=projection.project_facts(ContextSnapshot(scope=scope,version=2,events=tuple(events)))
    assert len(result.constraints)==2
    assert result.constraints[0]["value"]==8000 and result.constraints[0]["status"]=="superseded"
    assert result.constraints[1]["value"]==6000 and result.constraints[1]["status"]=="active"
    assert result.corrections[0]["supersedes"]==original["fact_id"]
    correction["supersedes"]="missing-fact"
    assert facts.validate_candidate(changed,correction,"source-2:0",())["status"]=="unresolved"


def test_pending_only_comes_from_real_checkpoint_not_assistant_summary(facts):
    """运行终态与用户目标未完成分别记录，私有凭证不随停点复制。"""
    state=dict(runId="synthetic-run",intent="refund_after_sale",status="waiting_confirmation",phase="confirmation",
               slots={"voucherId":"synthetic-voucher","reason":"行程变化"},prepared={"confirmationGrantId":"private-only"},
               inFlightWrite="refund-task",actionVersion=2)
    pending=facts.public_pending(state,"source-1:2")
    assert pending["phase"]=="waiting_confirmation" and pending["business_phase"]=="confirmation"
    assert pending["inFlightWrite"]=="refund-task"
    assert "private-only" not in str(pending) and "prepared" not in pending
    state.update(status="succeeded",plan={"goals":[{"goal_id":"goal-a","disposition":"planned"}],
                                         "tasks":[{"task_id":"task-a","goal_ids":["goal-a"]}]},completedTasks={})
    pending=facts.public_pending(state,"source-2:1")
    assert pending["run_complete"] is True and pending["goal_complete"] is False


@pytest.mark.parametrize("intent",["greeting","chitchat","faq","out_of_scope"])
def test_nontransactional_intents_do_not_receive_private_trade_facts(facts,intent):
    """十三类规则中的无交易用途不能注入旧订单正文，保留在账本不等于每次全量注入。"""
    snapshot=ContextSnapshot(scope=ConversationScope(user_id="synthetic",session_id="scope",epoch="epoch"),
        entities=({"resource_type":"order","resource_id":"private-order","provenance":"backend_verified"},),
        pending=({"intent":"refund_after_sale","phase":"waiting_confirmation","description":"旧交易正文"},))
    selected=facts.facts_for_intent(snapshot,intent)
    assert not selected["entities"] and not selected["pending"]


def test_object_types_and_thirteen_class_fact_filters_are_not_interchangeable(facts):
    """优惠券 ID 不能填退款券；规则矩阵标签必须与当前十三类完全相等。"""
    from intent.models import INTENT_NAMES
    assert set(facts.INTENT_RESOURCE_TYPES)==set(facts.INTENT_FIELDS)==set(INTENT_NAMES)
    query="退这张券"
    raw=candidate(query,"voucher_id","coupon-a")
    entity={"resource_type":"coupon","resource_id":"coupon-a","provenance":"backend_verified"}
    assert facts.validate_candidate(query,raw,"source:0",(),entities=(entity,))["status"]=="unresolved"


def test_candidate_model_is_proposal_only_and_uses_explicit_budget_boundary(facts):
    """模型输出不直接写库；非法输出保留未解析，缺预算保护不触发模型。"""
    import asyncio
    from types import SimpleNamespace
    from service.providers import ModelExtractor
    snapshot=ContextSnapshot(scope=ConversationScope(user_id="synthetic",session_id="candidates",epoch="epoch"))
    extractor=ModelExtractor(None);calls=[]
    async def invoke(prompt):
        """仅为候选结构测试的模型替身，不作为真实在线质量证据。"""
        calls.append(prompt)
        return SimpleNamespace(content='{"field":"userId"}')
    assert asyncio.run(extractor.context_candidates("人均80元",snapshot,invoke))==[{}]
    assert len(calls)==1 and "人均80元" in calls[0]
    with pytest.raises(ValueError,match="预算"):
        asyncio.run(extractor.context_candidates("人均80元",snapshot,None))
    assert len(calls)==1


def test_run_engine_records_real_checkpoints_and_validated_public_facts(repository):
    """真实引擎和 MySQL 跑四轮，业务工具为合成替身；只验证采集，不冒称实际 Spring 交易。"""
    import asyncio
    from service.engine import RunEngine
    from service.models import RunRequest
    from service.state import MySqlRunStore
    from tests.test_agent_service_api import Tools,Classifier,Extractor
    store,scope,_=repository
    tools=Tools();runs=MySqlRunStore(store.engine)
    engine=RunEngine(Classifier(),Extractor(),tools,runs,conversation_store=store)
    run="synthetic-facts-"+scope.session_id
    output=[]
    async def emit(kind,payload,status="running",**kwargs):
        """只收集实际引擎公开事件，不产生额外业务结果。"""
        output.append((kind,payload,status))
    for sequence,query in enumerate(("申请退款","选择团购券 fixture-voucher-2","行程调整","确认退款"),1):
        request=RunRequest(schemaVersion="2.1",userId=scope.user_id,sessionId=scope.session_id,runId=run,
            traceId="facts-trace-"+str(sequence),query=query,context={"confirmationAccepted":sequence==4,
                "conversationSource":{"sourceMessageId":"source-"+str(sequence),"conversationEpoch":scope.epoch,
                                      "turnSequence":sequence,"historyRecorded":True}})
        asyncio.run(engine.execute(request,emit))
        snapshot=store.load_snapshot(scope)
        assert len([event for event in snapshot.events if event.kind=="user"])==sequence
        assert "isolated-reference" not in str(snapshot.model_dump())
        if sequence==1:
            assert snapshot.pending[0]["phase"]=="waiting_input"
            assert {row["resource_id"] for row in snapshot.entities}=={"fixture-voucher-1","fixture-voucher-2"}
        if sequence==3:
            assert snapshot.pending[0]["phase"]=="waiting_confirmation"
    assert snapshot.pending[0]["run_complete"] is True
    assert any(row["resource_type"]=="refund_request" and row["facts"]["status"]=="REQUESTED" for row in snapshot.entities)
    # 来源必须反查到本会话实际账本事件，不能只留下不可解析的工具或检查点占位字符串。
    refs={event.source_id+":"+str(event.event_seq) for event in snapshot.events}
    assert all(set(row["source_refs"])<=refs for row in (*snapshot.entities,*snapshot.pending))
    from sqlalchemy import select
    with store.engine.connect() as connection:
        indexed=connection.execute(select(store.entities.c.fact).where(store.entities.c.scope_key==scope.key)).scalars().all()
    assert {row["entity_key"] for row in indexed}=={row["entity_key"] for row in snapshot.entities}
    assert runs.load(run)["prepared"]["confirmationGrantId"]=="isolated-reference"
    assert output[-1][0]=="run_completed"


def test_user_mention_and_assistant_summary_cannot_manufacture_pending_or_objects(facts):
    """只含自然语言的事件不因提到交易成功而变成资源或停点，防止摘要自证。"""
    projection=importlib.import_module("conversation.projection")
    scope=ConversationScope(user_id="synthetic",session_id="natural",epoch="epoch")
    events=tuple(ConversationEvent(source_id="source",turn_seq=1,event_seq=index,run_id="run",trace_id="trace",
        kind=kind,body={"text":text}) for index,(kind,text) in enumerate((("user","那家同名店"),("assistant","已经退款成功，继续付款吧"))))
    snapshot=projection.project_facts(ContextSnapshot(scope=scope,events=events))
    assert not snapshot.entities and not snapshot.pending


@pytest.mark.parametrize("query,value",[("十十个人",10),("一二十个人",3),("二十十个人",20)])
def test_malformed_chinese_numbers_cannot_become_active_constraints(facts,query,value):
    """异常中文数字不能被容错为有效人数，防止错误缺省掩盖模型的非法数值解释。"""
    assert facts.validate_candidate(query,candidate(query,"party_size",value),"source:0",())["status"]=="unresolved"


def test_explicit_removal_keeps_correction_but_stops_applying_original_budget(facts):
    """撤销没有新数值，必须引用原限制并保留撤销证据，不能继续作为预算筛选条件。"""
    from conversation.projection import project_facts
    scope=ConversationScope(user_id="synthetic",session_id="removal",epoch="epoch")
    query="人均80元";removed="取消人均预算"
    original=facts.validate_candidate(query,candidate(query,"budget_per_person_cents",8000),"first:0",())
    change=candidate(removed,"budget_per_person_cents",8000)
    change.update(operation="remove",supersedes=original["fact_id"])
    events=[]
    for seq,(source,text,kind,raw) in enumerate((("first",query,"constraint",candidate(query,"budget_per_person_cents",8000)),
                                               ("second",removed,"correction",change)),1):
        events.extend((ConversationEvent(source_id=source,turn_seq=seq,event_seq=0,run_id="run",trace_id="trace",kind="user",body={"text":text}),
                       ConversationEvent(source_id=source,turn_seq=seq,event_seq=1,run_id="run",trace_id="trace",kind=kind,body={"candidate":raw})))
    snapshot=project_facts(ContextSnapshot(scope=scope,events=tuple(events)))
    assert [row["status"] for row in snapshot.constraints]==["superseded","removed"]
    assert snapshot.corrections[0]["operation"]=="remove"
    assert not facts.facts_for_intent(snapshot,"store_recommendation")["constraints"]


def test_change_invalidates_only_same_run_confirmation_until_new_action_version(facts):
    """更改数量使对应运行的旧确认失效；其他运行和重新生成的动作版本不被误伤。"""
    from conversation.projection import project_facts
    scope=ConversationScope(user_id="synthetic",session_id="confirmation",epoch="epoch")
    events=[]
    for index,run in enumerate(("run-a","run-b")):
        events.append(ConversationEvent(source_id="first",turn_seq=1,event_seq=index,run_id=run,trace_id="trace",kind="pending",
            body={"run_id":run,"phase":"waiting_confirmation","action_version":1}))
    query="购买两份"
    events.extend((ConversationEvent(source_id="second",turn_seq=2,event_seq=0,run_id="run-a",trace_id="trace",kind="user",body={"text":query}),
        ConversationEvent(source_id="second",turn_seq=2,event_seq=1,run_id="run-a",trace_id="trace",kind="constraint",body={"candidate":candidate(query,"quantity",2)})))
    snapshot=project_facts(ContextSnapshot(scope=scope,events=tuple(events)))
    pending={row["run_id"]:row for row in snapshot.pending}
    assert pending["run-a"]["confirmation_invalidated_by"]=="second:1"
    assert "confirmation_invalidated_by" not in pending["run-b"]
    for version in (1,2):
        events.append(ConversationEvent(source_id="second",turn_seq=2,event_seq=version+1,run_id="run-a",trace_id="trace",kind="pending",
            body={"run_id":"run-a","phase":"waiting_confirmation","action_version":version}))
        snapshot=project_facts(ContextSnapshot(scope=scope,events=tuple(events)))
        actual=next(row for row in snapshot.pending if row["run_id"]=="run-a")
        assert ("confirmation_invalidated_by" in actual)==(version==1)


def test_general_complaint_and_per_goal_constraints_do_not_invent_order_or_other_goal(facts):
    """一般投诉允许没有订单；目标级修订只能覆盖相同 goal_ref，不自动升级长期偏好。"""
    pending=facts.public_pending(dict(runId="general",intent="complaint",status="waiting_input",slots={}),"source:1")
    assert pending["objects"]=={} and pending["phase"]=="waiting_input"
    query="人均80元";raw=candidate(query,"budget_per_person_cents",8000);raw["goal_ref"]="goal-a"
    previous=facts.validate_candidate(query,raw,"first:0",(),("goal-a","goal-b"))
    changed="人均改成60元";correction=candidate(changed,"budget_per_person_cents",6000)
    correction.update(operation="replace",supersedes=previous["fact_id"],goal_ref="goal-b")
    actual=facts.validate_candidate(changed,correction,"second:0",(previous,),("goal-a","goal-b"))
    assert actual["status"]=="unresolved" and previous["value"]==8000
    raw["scope"]="long_term"
    assert facts.validate_candidate(query,raw,"third:0",(),("goal-a",))["status"]=="unresolved"
