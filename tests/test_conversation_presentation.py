"""展示引用验收：预期顺序人工固定，可信证据来自 Spring，客户端不上传候选数组。"""
from pathlib import Path
import importlib
import pytest
from tests.test_conversation_store import repository


@pytest.fixture
def presentation():
    """缺模块使用指定断言建立红测，避免导入错误掩盖业务预期。"""
    assert Path(__file__).resolve().parents[1].joinpath("conversation/presentation.py").is_file(),"CC-04 尚未实现展示引用"
    return importlib.import_module("conversation.presentation")


def evidence(**overrides):
    """人工固定 A/B/C 顺序，第二项必须为 B，不根据生产解析器生成答案。"""
    return dict(presentationId="list-abc",version=1,resourceType="store",orderedIds=["store-a","store-b","store-c"],sourceMessageId="source-old",**overrides)


def test_reference_binds_exact_ordinal_and_never_claims_visual_attention(presentation):
    """关联引用只证明客户端选择了该列表，不证明用户看见或实际关注了第二张卡。"""
    row=presentation.import_evidence(evidence(),"source-new")
    selected=presentation.select(row,{"presentationId":"list-abc","version":1,"ordinal":2})
    assert selected=={"resource_type":"store","resource_id":"store-b","source_refs":["source-old"],"presentation_id":"list-abc","version":1,"ordinal":2}
    assert row["visibility"]=="client_associated" and "user_seen" not in row


@pytest.mark.parametrize("change",[{"version":2},{"ordinal":0},{"ordinal":4},{"presentationId":"other"},{"orderedIds":["forged"]}])
def test_invalid_or_forged_selection_fails_without_fallback_to_first(presentation,change):
    """旧版本、越界和任意候选数组都明确拒绝，不能把失败引用退化成选第一张。"""
    ref={"presentationId":"list-abc","version":1,"ordinal":2};ref.update(change)
    with pytest.raises(ValueError):presentation.select(presentation.import_evidence(evidence(),"source-new"),ref)


def test_duplicate_ordered_ids_and_same_version_conflict_are_rejected(presentation):
    """重试内容必须相同；同版重排不覆盖原顺序，真正重排须新版本并使旧引用失效。"""
    raw=evidence();raw["orderedIds"]=["store-a","store-a"]
    with pytest.raises(ValueError):presentation.import_evidence(raw,"source-new")
    first=presentation.import_evidence(evidence(),"source-new")
    changed=evidence();changed["orderedIds"]=["store-c","store-b","store-a"]
    with pytest.raises(ValueError):presentation.merge((first,),presentation.import_evidence(changed,"source-new"))
    changed["version"]=2
    rows=presentation.merge((first,),presentation.import_evidence(changed,"source-new"))
    assert len(rows)==1 and rows[0]["version"]==2
    with pytest.raises(ValueError):presentation.select(rows[0],{"presentationId":"list-abc","version":1,"ordinal":2})


def test_late_unassociated_list_does_not_replace_explicit_current_association(presentation):
    """迟到的不同列表仍单独保留；没有引用时不自动按完成时间选择一份列表。"""
    first=presentation.import_evidence(evidence(),"source-new")
    second=evidence();second.update(presentationId="late-list",sourceMessageId="source-late",orderedIds=["store-x"])
    rows=presentation.merge((first,),presentation.import_evidence(second,None))
    assert len(rows)==2
    assert presentation.associated(rows,"source-new")==[first]
    assert presentation.associated(rows,"source-unknown")==[]


def test_projection_and_mysql_restore_keep_association_and_exact_order(repository,presentation):
    """实际 MySQL 投影及重建保持 B 为第二项，空关联不被最近列表猜测替换。"""
    from conversation.models import ConversationEvent
    from sqlalchemy import select
    store,scope,_=repository
    event=ConversationEvent(source_id="source-new",turn_seq=1,event_seq=1,run_id="run",trace_id="trace",kind="presentation",
        body={"evidence":evidence(),"association_source_id":"source-new"})
    assert store.append_events(scope,(event,),0).status=="accepted"
    snapshot=store.load_snapshot(scope)
    assert snapshot.presentations==store.rebuild_snapshot(scope).presentations
    assert presentation.select(snapshot.presentations[0],{"presentationId":"list-abc","version":1,"ordinal":2})["resource_id"]=="store-b"
    with store.engine.connect() as connection:
        rows=connection.execute(select(store.presentations.c.fact).where(store.presentations.c.scope_key==scope.key)).scalars().all()
    assert rows==list(snapshot.presentations)


def test_public_card_metadata_has_shared_strict_contract(presentation):
    """Spring/Android 元数据与运行引用共用 2.1 规则源，不允许夹带候选数组或布尔版本。"""
    from service.contracts import Contracts
    contracts=Contracts();document=contracts.protocols["2.1"]
    metadata={"presentationId":"list-abc","version":1,"ordinal":2,"resourceType":"store","sourceMessageId":"source-old"}
    contracts.validate(document,{"$ref":"#/publicCardPresentation"},metadata)
    for change in ({"version":True},{"orderedIds":["forged"]},{"ordinal":0}):
        with pytest.raises(ValueError):contracts.validate(document,{"$ref":"#/publicCardPresentation"},{**metadata,**change})
