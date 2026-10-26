"""四栏Agent评测报告与离线CLI验收，不能把评分器自测当Agent质量结论。"""
from copy import deepcopy
from hashlib import sha256
import importlib
import json
from pathlib import Path

import pytest

from tests.test_ag07_evaluation_scoring import sample,make_bundle
from tests.ag07_operations.evaluation_report import evaluate_tasks
from tests.test_ag07_evaluation_evidence import no_network


def renderer():
    """缺报告入口是明确红测。"""
    module=importlib.import_module('tests.ag07_operations.evaluation_report')
    assert hasattr(module,'render_report'), '缺少AG07四栏报告'
    return module.render_report


def test_four_columns_do_not_merge_trial_success_or_hide_safety(tmp_path):
    """同任务多个trial各自保留，安全失败不可被平均完成率覆盖。"""
    gold=sample();score=evaluate_tasks([gold],make_bundle(tmp_path/'bundle',gold))
    failed=deepcopy(score['trials'][0]);failed.update(trial_id='other-trial',safety='failed',handling='failed',hard_errors=['duplicate_write'])
    score['trials'].append(failed)
    report=renderer()(score)
    assert set(report['trials'][0]['columns'])=={'result','process','efficiency','safety'}
    assert report['summary']['trials']==2 and report['summary']['hard_failed']==1
    assert report['trials'][0]['columns']['efficiency']['status']=='no_data'
    assert report['trials'][1]['columns']['safety']['hard_errors']==['duplicate_write']
    assert report['agent_quality_claim'] is False and 'overall_score' not in report
    assert report['cases'][0]['attribution']=='unknown' and report['cases'][0]['regression']['status']=='unrun'


def test_unknown_zero_denominator_and_history_are_visible(tmp_path):
    """缺事实的零分母保持null；来源标签不可冒称当前新测。"""
    gold=sample();score=evaluate_tasks([gold],make_bundle(tmp_path/'bundle',gold,lambda data:data['component_trace'].pop('context')))
    score['provenance']='historical_reuse'
    for trial in score['trials']:trial['provenance']='historical_reuse'
    report=renderer()(score)
    assert report['summary']['judged']==0 and report['summary']['rate'] is None
    assert report['summary']['reused']==1 and report['summary']['unknown']==1
    assert report['cases'][0]['missing']


def test_cli_requires_external_index_and_tasks_digest_without_execution(tmp_path,monkeypatch,capsys):
    """真实本地CLI读取冻结正例，无execute/live命令，不从expected补事实。"""
    assert Path('tests/ag07_operations/evaluation_cli.py').exists(), '缺少AG07离线评分CLI'
    cli=importlib.import_module('tests.ag07_operations.evaluation_cli')
    monkeypatch.setattr(cli,'verify_private',lambda path:None)
    gold=sample();bundle=make_bundle(tmp_path/'bundle',gold)
    # 测试构建器不落manifest；控制索引已经登记相同清单，本次还原原规范manifest。
    index=json.loads((tmp_path/'controller-index.json').read_bytes())
    manifest={'schema':'ag07.evidence.v1','provenance':bundle['provenance'],'identity':bundle['identity'],
        'trials':bundle['trials'],'checks':bundle['checks'],'files':index['files']}
    (tmp_path/'bundle/manifest.json').write_text(json.dumps(manifest),'utf-8')
    tasks=tmp_path/'tasks.json';tasks.write_text(json.dumps({'tasks':[gold]}),'utf-8')
    output=tmp_path/'report.json'
    args=['score','--bundle',str(tmp_path/'bundle'),'--trusted-index',str(tmp_path/'controller-index.json'),
        '--index-sha256',sha256((tmp_path/'controller-index.json').read_bytes()).hexdigest(),
        '--tasks',str(tasks),'--tasks-sha256',sha256(tasks.read_bytes()).hexdigest(),'--output',str(output)]
    assert cli.main(args)==0
    report=json.loads(output.read_bytes());assert report['summary']['trials']==1
    assert report['model_calls']==report['business_writes']==0
    args[args.index('--index-sha256')+1]='0'*64
    args[args.index('--output')+1]=str(tmp_path/'rejected.json')
    assert cli.main(args)==2
    error=capsys.readouterr().err
    assert 'trusted_index_hash_mismatch' in error and str(tmp_path) not in error
