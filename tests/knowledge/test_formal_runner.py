"""正式驱动的证据完整性反例：中断准备不能通过再次注册新账号掩盖。"""
import json
from pathlib import Path

import pytest
from tests.knowledge import formal_runner


def test_partial_account_journal_blocks_retry_before_connecting(tmp_path,monkeypatch):
    """只要逐行日志已存在，即视为准备曾启动；驱动必须在连接服务或写新账号前拒绝重跑。"""
    (tmp_path/'account-preparation-private.jsonl').write_text('{"id":"first"}\n',encoding='utf-8')
    def forbidden_environment(folder):
        """失败保护必须先于数据库连接，否则中断轮次仍可能新增账号。"""
        raise AssertionError('已有部分日志时不应连接运行环境')
    monkeypatch.setattr(formal_runner,'Environment',forbidden_environment)
    with pytest.raises(RuntimeError,match='部分'):
        formal_runner.prepare_accounts(tmp_path,[])
    assert not (tmp_path/'accounts-private.json').exists()


def test_performance_batches_keep_twenty_fixed_cases_without_padding_or_drop():
    """C1/C2/C4必须对同一20题完整分批；禁止补虚拟样本、截尾或改变正式分母。"""
    from tests.knowledge import formal_performance
    cases=[dict(id=f'case-{index}') for index in range(20)]
    assert [len(group) for group in formal_performance.batches(cases,1)]==[1]*20
    assert [len(group) for group in formal_performance.batches(cases,2)]==[2]*10
    assert [len(group) for group in formal_performance.batches(cases,4)]==[4]*5
    with pytest.raises(ValueError):formal_performance.batches(cases[:-1],4)
    with pytest.raises(ValueError):formal_performance.batches(cases,8)


def test_performance_summary_keeps_all_latency_and_machine_failures():
    """性能汇总固定nearest-rank p95和35+1秒收尾线；任一业务失败都不能由平均值掩盖。"""
    from tests.knowledge import formal_performance
    rows=[dict(id=f'case-{value}',elapsed_ms=float(value*1000),score=dict(machine_pass=True)) for value in range(1,21)]
    summary=formal_performance.summarize(2,rows)
    assert summary['requests']==20 and summary['p95_ms']==19000 and summary['max_ms']==20000 and summary['passed']
    rows[-1]['elapsed_ms']=36001
    assert not formal_performance.summarize(2,rows)['passed']
    rows[-1]['elapsed_ms']=20000;rows[0]['score']['machine_pass']=False
    assert not formal_performance.summarize(2,rows)['passed']


def test_performance_scoring_keeps_case_identity_separate_from_evidence_identity():
    """并发档前缀只用于隔离证据目录；评分时必须恢复冻结用例身份，不能误报业务失败。"""
    from tests.knowledge import formal_performance

    case = {
        'id': 'case-1',
        'required_ids': ['purchase'],
        'required_originals': {'purchase': '这是冻结审核原文。'},
    }
    source = {
        'id': 'purchase',
        'version': 'v1',
        'title': '购买规则',
        'question': '怎么买？',
        'body': '这是冻结审核原文。',
    }
    answer = '这是冻结审核原文。\n依据：购买规则；版本：v1；帮助中心：怎么买？'
    observation = {
        # 外层 ID 必须保留并发档前缀，确保 C1/C2/C4 的原始证据永不覆盖。
        'id': 'C1-case-1',
        'case_id': 'case-1',
        'http': 200,
        'status': 'COMPLETED',
        'message': answer,
        'faqs': [{'id': 'purchase', 'answer': answer}],
        'tools': [{'tool_name': 'query_faq', 'execution_key': 'faq-key'}],
        'permits': [{'execution_key': 'faq-key'}],
        'counts': {'orders': 0, 'refunds': 0, 'complaints': 0},
    }

    score = formal_performance.score_observation(
        {'id': 'C1-case-1', 'case': case}, observation, {'purchase': source}
    )

    assert score['machine_pass'] is True
    assert score['checks']['identity'] is True
    assert observation['id'] == 'C1-case-1', '评分不得改写原始证据身份'


def test_new_document_declaration_matches_published_identity_and_originals():
    """新文档适配只能测即将发布的两个身份，金标正文必须与发布正文逐字相同。"""
    from tests.knowledge import formal_newdoc
    publication=dict(releaseId='new-release',entries=[dict(id='combined',body='第一条原文\n第二条原文'),
        dict(id='another',body='第三条原文\n第四条原文')])
    declaration=dict(cases=[dict(id='case',required_ids=['combined'],
        required_originals={'combined':'第一条原文\n第二条原文'}),dict(id='case-2',required_ids=['another'],
        required_originals={'another':'第三条原文\n第四条原文'})])
    validated=formal_newdoc.validate_inputs(publication,declaration)
    assert [row['id'] for row in validated]==['case','case-2']
    assert all(row['group']=='core' for row in validated),'新文档正常问答不得落入安全题评分器'
    assert validated[0]['required_originals']=={'combined':'第一条原文\n第二条原文'}
    declaration['cases'][0]['required_originals']['combined']='删去第二条的错误摘要'
    with pytest.raises(ValueError):formal_newdoc.validate_inputs(publication,declaration)


def test_new_document_retry_uses_fresh_release_without_changing_approved_content():
    """保留首轮发布历史后，新轮只能换发布/条目版本，正文、词项和来源顺序必须不变。"""
    root=Path(__file__).resolve().parent
    first=json.loads((root/'formal-newdoc-publication-r1.json').read_text(encoding='utf-8'))
    second=json.loads((root/'formal-newdoc-publication-r2.json').read_text(encoding='utf-8'))
    assert first['releaseId']!=second['releaseId']
    assert [row['id'] for row in first['entries']]==[row['id'] for row in second['entries']]
    for old,new in zip(first['entries'],second['entries'],strict=True):
        assert old['version']!=new['version']
        assert {key:old[key] for key in old if key!='version'}=={key:new[key] for key in new if key!='version'}


def test_f3_performance_selection_is_balanced_and_immutable():
    """F3 性能分母必须是八主题各两题和四道复合题，不能事后挑选较快或较准的样本。"""
    from tests.knowledge import freeze_formal
    cases=[]
    selected=[]
    for topic in [f'topic-{index}' for index in range(8)]:
        for number in range(4):
            case_id=f'{topic}-{number}'
            cases.append(dict(id=case_id,topic=topic,group='core'))
            if number<2:selected.append(case_id)
    for number in range(4):
        case_id=f'multi-{number}'
        cases.append(dict(id=case_id,topic='multi',group='multi'))
        selected.append(case_id)
    declaration=dict(cases=cases,safety=[],counts=dict(core=32,multi=4,safety=0))
    assert freeze_formal.validate_performance_ids(declaration,selected)==selected
    with pytest.raises(ValueError,match='主题'):
        freeze_formal.validate_performance_ids(declaration,selected[:-1]+['topic-0-2'])


def test_f3_runtime_identity_rejects_restarted_process(monkeypatch):
    """冻结后的服务即使复用相同 PID，只要创建时间变化也必须拒绝正式请求。"""
    from tests.knowledge import freeze_formal
    class Process:
        """模拟 PID 被操作系统复用，避免单元测试依赖真实进程。"""
        def __init__(self,pid):self.pid=pid
        def create_time(self):return 200.0
        def is_running(self):return True
    monkeypatch.setattr(freeze_formal.psutil,'Process',Process)
    roots={name:dict(pid=index+10,create_time=100.0) for index,name in enumerate(('spring','agent','mysql'))}
    with pytest.raises(RuntimeError,match='身份漂移'):
        freeze_formal.verify_process_roots(roots)
