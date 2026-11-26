"""受信等价探针：从指定隔离源真实导入投影，记录实际代码/运行时与合成输入结果。

仅执行20/100/500用户事件的纯投影，不创建数据库引擎，不调用模型或业务工具。
本文件独立启动，不能依赖父进程已导入的产品模块或工作树源码回退。
"""
import argparse
import gc
import hashlib
import json
import os
from pathlib import Path
import sys


def digest(path):
    """计算实际加载文件的完整原字节，不以版本字符串替代运行时身份。"""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    """执行固定三档投影并排他保存探针记录；来源不符或不完整时直接失败。"""
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();source=args.source.resolve();sys.path.insert(0,str(source))
    from conversation.models import ConversationScope,ConversationEvent
    from conversation.store import ConversationStore
    import conversation.store
    assert Path(conversation.store.__file__).resolve().is_relative_to(source)
    scope=ConversationScope(user_id='ag06-equivalence',session_id='ag06-equivalence',epoch='local')
    results={}
    for count in (20,100,500):
        # 输入形状与正式worker一致；探针使用相同固定scope，只做来源/结果校验，不计性能。
        events=tuple(ConversationEvent(source_id=f's{i}',turn_seq=i,event_seq=0,run_id='ag06-equivalence',
            trace_id='local',kind='user',body={'text':'合成历史记录'}) for i in range(1,count+1))
        snapshot=ConversationStore._project(scope,1,events)
        assert len(snapshot.events)==count and not snapshot.source_gap
        encoded=json.dumps({'events':[event.model_dump(mode='json') for event in events],
            'result':snapshot.model_dump(mode='json')},ensure_ascii=False,sort_keys=True,separators=(',',':'))
        results[str(count)]=hashlib.sha256(encoded.encode('utf-8')).hexdigest()
    project={};runtime={}
    # 检查实际导入来源，包括第三方Python模块与本地扩展；命名空间和内建模块无文件则不伪造摘要。
    for module in list(sys.modules.values()):
        name=getattr(module,'__file__',None)
        if not name:continue
        path=Path(name).resolve()
        if not path.is_file():continue
        if path.is_relative_to(source):project[path.relative_to(source).as_posix()]=digest(path)
        else:runtime[os.path.normcase(str(path))]=digest(path)
    # Windows解释器本体还依赖相邻Python DLL；一并保留字节身份而非只核对启动器exe。
    for path in Path(sys.executable).resolve().parent.glob('python*.dll'):
        runtime[os.path.normcase(str(path.resolve()))]=digest(path)
    result={'status':'observed','source':str(source),'project_files':project,'runtime_files':runtime,
        'python':{'path':str(Path(sys.executable).resolve()),'sha256':digest(sys.executable),'version':sys.version},
        'input_results':results,'gc_enabled':gc.isenabled(),'hash_seed_policy':os.getenv('PYTHONHASHSEED'),
        'model_calls':0,'business_writes':0}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open('x',encoding='utf-8') as target:json.dump(result,target,ensure_ascii=False,indent=2)
    return 0


if __name__=='__main__':raise SystemExit(main())
