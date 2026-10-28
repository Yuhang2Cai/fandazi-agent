"""AG07正式只读验收入口：核验控制端冻结证据，不自动重放演练或业务写。

历史真实运行由有界专用驱动产生；这里校验逐场景处置、原始文件和当前源码身份。
索引摘要必须由控制端传入，材料自身的通过标记不能代替实际结果字段核对。
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

from tests.ag07_operations.manifest import GROUPS
from tests.ag07_operations.evaluation_evidence import _read, _json, _no_links


def _relative_file(root, value):
    """限定为证据根中的普通相对路径；读取器另拒绝链接及并发替换。"""
    if not isinstance(value,str) or not value or '\\' in value:
        raise ValueError('action_path_invalid')
    relative=Path(value)
    if relative.is_absolute() or '..' in relative.parts or ':' in value:
        raise ValueError('action_path_escape')
    return root/relative


def verify_action(action_id,index,expected_sha256,source_root):
    """返回指定场景的限定复用回执；缺证据、篡改或失败均抛出安全原因码。

索引最多2MiB、每原始证据16MiB、累计128MiB，当前源码只读取明确列出的文件。
全部14个场景必须唯一登记，但仅核本次动作的原始结果，不执行索引中的内容。
"""
    index=Path(index).absolute();raw=_read(index,2*1024*1024)
    if hashlib.sha256(raw).hexdigest()!=expected_sha256:raise ValueError('action_index_untrusted')
    value=_json(raw)
    if value.get('schema')!='ag07.action-evidence.v1':raise ValueError('action_schema_invalid')
    rows=value.get('cases',[]);ids=[r.get('case_id') for r in rows]
    if len(ids)!=len(GROUPS) or set(ids)!=set(GROUPS):raise ValueError('action_case_set')
    if action_id not in {'ag07.'+x for x in GROUPS}:raise ValueError('action_unknown')
    row=next(r for r in rows if 'ag07.'+r['case_id']==action_id)
    if row.get('status')!='passed' or row.get('mode') not in ('reused_exact','reused_unaffected') or not row.get('reason'):
        raise ValueError('action_not_verified')
    # 当前运行源码同证据采用独立根；避免拿历史源码的自报版本证明当前文件。
    sources=value.get('sources',[])
    if not sources or len(sources)>3000:raise ValueError('action_source_missing')
    total=0;seen=set()
    for item in sources:
        name=item['path']
        if name in seen:raise ValueError('action_duplicate_source')
        seen.add(name);data=_read(_relative_file(Path(source_root),name),16*1024*1024);total+=len(data)
        if total>128*1024*1024:raise ValueError('action_byte_budget')
        if hashlib.sha256(data).hexdigest()!=item['sha256']:raise ValueError('action_source_changed')
    # 原始文件先核摘要，再从实际JSON结果逐字段核退出状态/安全断言。
    files=row.get('evidence',[]);checks=row.get('checks',[]);loaded={}
    if not files or len(files)>256 or not checks or len(checks)>512:raise ValueError('action_evidence_missing')
    for item in files:
        name=item['path']
        if name in loaded:raise ValueError('action_duplicate_evidence')
        data=_read(_relative_file(index.parent,name),16*1024*1024);total+=len(data)
        if total>128*1024*1024:raise ValueError('action_byte_budget')
        if hashlib.sha256(data).hexdigest()!=item['sha256']:raise ValueError('action_evidence_changed')
        loaded[name]=data
    for check in checks:
        if check.get('path') not in loaded or not isinstance(check.get('pointer'),list) or not check['pointer']:
            raise ValueError('action_check_source_missing')
        actual=_json(loaded[check['path']])
        try:
            for part in check['pointer']:actual=actual[part]
        except (KeyError,IndexError,TypeError):raise ValueError('action_check_missing') from None
        if type(actual) is not type(check.get('equals')) or actual!=check['equals']:
            raise ValueError('action_check_failed')
    return {'action_id':action_id,'status':'passed','mode':row['mode'],'reason':row['reason'],
            'index_sha256':expected_sha256,'verified_files':len(files),'verified_checks':len(checks),
            'model_sends':0,'business_writes':0,'live_execution':False}


def publish_registered_result(result):
    """向统一执行器提供必需产物，并保留各动作原始结果，不覆盖已有尝试。

只使用执行器给定的绝对证据根、动作及候选身份；汇总文件原子更新，单动作文件独立保存。
此处没有业务执行或重试权限，重复调用同一动作必须由上层复用证据或新建验收轮。
"""
    root=Path(os.environ['ACCEPTANCE_EVIDENCE_ROOT'])
    action=os.environ.get('ACCEPTANCE_ACTION_ID');candidate=os.environ.get('ACCEPTANCE_CANDIDATE_ID','')
    if not root.is_absolute() or action!=result['action_id'] or not re.fullmatch(r'[0-9a-f]{40,64}',candidate):
        raise ValueError('action_executor_identity')
    _no_links(root)
    summary_path=root/'result.json';_no_links(summary_path)
    summary={'schema':'ag07.action-summary.v1','candidate_id':candidate,'status':'partial','actions':{}}
    if summary_path.exists():
        summary=_json(_read(summary_path,2*1024*1024))
        if summary.get('schema')!='ag07.action-summary.v1' or summary.get('candidate_id')!=candidate or not isinstance(summary.get('actions'),dict):
            raise ValueError('action_summary_identity')
    directory=root/'artifacts'/action;_no_links(directory);directory.mkdir(parents=True,exist_ok=True)
    target=directory/'result.json';_no_links(target)
    if target.exists() or action in summary['actions']:raise ValueError('action_attempt_already_recorded')
    raw=json.dumps(result,ensure_ascii=False,indent=2).encode('utf-8')
    # 独立回执先落盘；汇总写失败仍保留它，不能无痕覆盖并重试冒称首次成功。
    with target.open('xb') as stream:stream.write(raw)
    summary['actions'][action]={'path':target.relative_to(root).as_posix(),'sha256':hashlib.sha256(raw).hexdigest(),'status':result['status']}
    expected={'ag07.'+group for group in GROUPS}
    if set(summary['actions'])==expected and all(row['status']=='passed' for row in summary['actions'].values()):summary['status']='passed'
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=root,prefix='.ag07-summary-',delete=False) as stream:
        json.dump(summary,stream,ensure_ascii=False,indent=2);temporary=Path(stream.name)
    try:os.replace(temporary,summary_path)
    finally:
        if temporary.exists():temporary.unlink()


def main(argv=None):
    """固定动作由策略调用；无控制端索引时保持阻塞，有效时只发布核验回执。"""
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['action'])
    parser.add_argument('--id', required=True, choices=sorted('ag07.' + group for group in GROUPS))
    parser.add_argument('--index', default=os.environ.get('AG07_EVIDENCE_INDEX'))
    parser.add_argument('--sha256', default=os.environ.get('AG07_EVIDENCE_SHA256'))
    parser.add_argument('--source-root', default=os.environ.get('AG07_SOURCE_ROOT',str(Path(__file__).resolve().parents[2])))
    parser.add_argument('--output')
    args = parser.parse_args(argv)
    if not args.index or not args.sha256:
        result={'action_id':args.id,'status':'blocked','reason':'verified_evidence_required','model_sends':0}
    else:
        try:result=verify_action(args.id,args.index,args.sha256,args.source_root)
        except (ValueError,OSError,KeyError,TypeError) as error:
            # 不打印文件内容、私有路径或业务身份；详细原始材料仍只存在原私有目录。
            result={'action_id':args.id,'status':'blocked','reason':str(error) if isinstance(error,ValueError) else 'evidence_unavailable','model_sends':0}
    if args.output:
        with Path(args.output).open('x',encoding='utf-8') as stream:json.dump(result,stream,ensure_ascii=False,indent=2)
    elif os.environ.get('ACCEPTANCE_EVIDENCE_ROOT'):
        try:publish_registered_result(result)
        except (ValueError,OSError,KeyError,TypeError) as error:
            result={'action_id':args.id,'status':'blocked','reason':str(error) if isinstance(error,ValueError) else 'artifact_unavailable','model_sends':0}
    print(json.dumps(result,ensure_ascii=False))
    return 0 if result['status']=='passed' else 3


if __name__ == '__main__':
    raise SystemExit(main())
