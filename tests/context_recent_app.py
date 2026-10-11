"""CC-10实验专用近期窗口适配器：仅改变模型/解析读取视图，持久事实保持完整。

不作为产品开关，不提供独立身份或工具；实际依赖与API仍由冻结service.app装配。
部署者必须显式设置CONTEXT_ABLATION_RECENT=1，仅在独占合成验收端口启动。
"""
import os
from conversation.projection import project_facts


def recent_view(snapshot):
    """只保留最近三个输入轮并重建派生事实，保留真实scope/CAS版本，不偷带旧摘要或对象。"""
    turns=sorted({row.turn_seq for row in snapshot.events})[-3:]
    # 清空全部派生旧事实再投影，避免仅裁剪events却仍把远期objects注入模型。
    view=snapshot.model_copy(update=dict(events=tuple(row for row in snapshot.events if row.turn_seq in turns),
        entities=(),focus=(),constraints=(),corrections=(),pending=(),presentations=(),summaries=(),summary_through_seq=0,
        recent_from_seq=min(turns,default=1)))
    return project_facts(view)


def create_app():
    """装配真实候选，仅代理load_snapshot；追加与业务确认仍调用原持久模块，异常直接暴露。"""
    if os.getenv('CONTEXT_ABLATION_RECENT')!='1' or os.getenv('CONVERSATION_SYNTHETIC_ONLY')!='1':
        raise ValueError('消融入口只允许显式合成实验')
    from service.app import create_app as production_app
    from service.providers import build_engine
    engine=build_engine();store=engine.conversation_store;load=store.load_snapshot
    # 底层append_events在真实事务中使用完整表与CAS；读适配不改任何已经保存的快照。
    store.load_snapshot=lambda *args,**kwargs:recent_view(load(*args,**kwargs))
    return production_app(engine=engine)
