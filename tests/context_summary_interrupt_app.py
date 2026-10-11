"""CC10摘要中断实验入口：在实际worker领取租约后暂停模型边界，供杀进程恢复验收。

只装饰本任务真实Engine的摘要回调；没有替代模型输出、改动租约时钟或推进摘要边界。
控制原句来源精确匹配，重启后控制已解除，仍调用原真实Qwen回调。
"""
import asyncio,json,os
from pathlib import Path


def create_app():
    """控制与标记只允许相同任务忽略目录，未显式配置不启动故障实验。"""
    control=Path(os.environ['CC10_SUMMARY_INTERRUPT_CONTROL']).resolve()
    marker=Path(os.environ['CC10_SUMMARY_INTERRUPT_MARKER']).resolve()
    runtime=Path(os.environ['CC10_EXPERIMENT_RUNTIME']).resolve()
    if control.parent!=runtime or marker.parent!=runtime or not control.name.startswith('cc10-summary-') or not marker.name.startswith('cc10-summary-'):
        raise ValueError('摘要故障控制路径不属于本任务')
    from service.providers import build_engine
    from service.app import create_app as production_app
    engine=build_engine()
    worker=engine.summary_worker
    original=worker.invoke
    async def pause_after_claim(request):
        """只暂停指定真实来源；此时租约已持久化，模型没有返回，故边界必须保持原值。"""
        source=json.loads(request['messages'][-1]['content'])
        instruction=json.loads(control.read_text(encoding='utf-8')) if control.exists() else {}
        if instruction.get('armed') and any(ref.startswith(instruction['source_id']+':') for ref in source['source_refs']):
            instruction['armed']=False;control.write_text(json.dumps(instruction),encoding='utf-8')
            marker.write_text(json.dumps({key:source[key] for key in ('source_hash','from_seq','through_seq','source_refs')},ensure_ascii=False,indent=2),encoding='utf-8')
            # 不伪造响应也不改worker超时；验收操作者在真实进程退出后观察持久租约。
            await asyncio.Event().wait()
        return await original(request)
    worker.invoke=pause_after_claim
    return production_app(engine=engine)
