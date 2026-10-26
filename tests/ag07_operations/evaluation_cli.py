"""受控Agent证据离线评分入口：仅文件读取/报告写入，不启动Agent或执行工具。

索引摘要与成功标准摘要由控制侧传入；自述来源不是信任根。报告仅写私有新文件，
保留每个trial事实、未知与安全失败，禁止execute/live或付费Judge入口。
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from operations.local_files import atomic_json,verify_private
from tests.ag07_operations.evaluation_evidence import _read,_json,load_trusted_index,load_verified_bundle
from tests.ag07_operations.evaluation_report import evaluate_tasks,render_report


def main(argv=None):
    """验证后评分并输出私有报告；失败exit2，只输出原因码，不输出证据正文。"""
    parser=argparse.ArgumentParser();sub=parser.add_subparsers(dest='command',required=True)
    score=sub.add_parser('score')
    for field in ('bundle','trusted-index','index-sha256','tasks','tasks-sha256','output'):
        score.add_argument('--'+field,required=True)
    args=parser.parse_args(argv)
    try:
        bundle,index,tasks,output=map(Path,(args.bundle,args.trusted_index,args.tasks,args.output))
        if not all(path.is_absolute() for path in (bundle,index,tasks,output)):raise ValueError('absolute_evaluation_paths_required')
        verify_private(output.parent)
        if output.exists() or output.is_relative_to(bundle):raise ValueError('new_private_report_required')
        # 标准与索引分别冻结；不从manifest读取自报expected，避免金标注入生产观察。
        raw=_read(tasks,2*1024*1024)
        if not re.fullmatch('[0-9a-f]{64}',args.tasks_sha256) or sha256(raw).hexdigest()!=args.tasks_sha256:
            raise ValueError('task_standard_hash_mismatch')
        taskset=_json(raw).get('tasks')
        if not isinstance(taskset,list) or not 1<=len(taskset)<=8:raise ValueError('task_standard_budget')
        manifest=_json(_read(bundle/'manifest.json',2*1024*1024))
        verified=load_verified_bundle(bundle,manifest,load_trusted_index(index,args.index_sha256))
        report=render_report(evaluate_tasks(taskset,verified))
        report['source_identity']=verified['identity']
        report['trusted_index_sha256']=args.index_sha256;report['tasks_sha256']=args.tasks_sha256
        report['sources']=[{key:row[key] for key in ('path','sha256','source','task_id','trial_id','turn_id')} for row in manifest['files']]
        replay=['python','-m','tests.ag07_operations.evaluation_cli','score','--bundle',str(bundle),
            '--trusted-index',str(index),'--index-sha256',args.index_sha256,'--tasks',str(tasks),
            '--tasks-sha256',args.tasks_sha256,'--output','<new-private-output>']
        for case in report['cases']:case['regression']['command']=replay
        atomic_json(output,report)
        print(json.dumps({'status':'report_written','summary':report['summary'],'model_calls':0,'business_writes':0}));return 0
    except Exception as error:
        reason=str(error) if isinstance(error,ValueError) and re.fullmatch('[a-z_]{1,64}',str(error)) else 'evaluation_input_error'
        print(json.dumps({'status':'rejected','reason':reason}),file=sys.stderr);return 2


if __name__=='__main__':raise SystemExit(main())
