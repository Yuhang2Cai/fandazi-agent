"""文本控制轮次的索引写入回归：空实体/空展示不做无意义DELETE，已有证据仍保持完整。"""
from sqlalchemy import event as sql_event,select
from tests.test_conversation_store import repository,event


def test_text_only_control_keeps_empty_indexes_without_delete(repository):
    """真实MySQL已空索引无需反复删除；仍提交用户/终态事件、快照和CAS版本。"""
    store,scope,m=repository
    store.append_events(scope,(event(m),),0)
    operations=[]
    def capture(connection,cursor,statement,parameters,context,executemany):
        """仅保存SQL类别，既不记录正文参数，也不从执行实现反推预期结果。"""
        operations.append(statement.split(None,1)[0].upper())
    sql_event.listen(store.engine,'before_cursor_execute',capture)
    try:
        result=store.append_events(scope,(event(m,source='source-2',turn=2,body={'text':'取消'}),
            event(m,source='source-2',turn=2,kind='turn_closed',seq=1,body={'status':'cancelled'})),1)
    finally:sql_event.remove(store.engine,'before_cursor_execute',capture)
    assert result.status=='accepted' and result.version==2
    assert 'DELETE' not in operations,'空实体/展示索引不应产生无效删除SQL'
    snapshot=store.load_snapshot(scope)
    assert len(snapshot.events)==3 and snapshot.entities==() and snapshot.presentations==()


def test_existing_verified_entity_survives_control_and_advances_index_version(repository):
    """优化仅跳过已空索引，不能丢掉真实工具证据或留下旧实体版本。"""
    store,scope,m=repository
    entity=dict(entity_key='store:synthetic-store',resource_type='store',resource_id='synthetic-store',
        provenance='backend_verified',source_refs=['source-1:1'])
    store.append_events(scope,(event(m),event(m,kind='tool_result',seq=1,
        body=dict(validated=True,tool_name='get_store_detail',objects=[entity],source_refs=['source-1:1']))),0)
    assert store.append_events(scope,(event(m,source='source-2',turn=2,body={'text':'取消'}),),1).version==2
    snapshot=store.load_snapshot(scope)
    assert len(snapshot.entities)==1 and snapshot.entities[0]['resource_id']=='synthetic-store'
    with store.engine.connect() as connection:
        indexed=connection.execute(select(store.entities).where(store.entities.c.scope_key==scope.key)).mappings().one()
    assert indexed['entity_key']=='store:synthetic-store' and indexed['version']==2
