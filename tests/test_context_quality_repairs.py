"""CC-08质量根因回归：引用下标和来源由程序提供，评测不以FAQ标签跳过澄清。"""
import asyncio,json,secrets
from types import SimpleNamespace
import pytest
from conversation.models import canonical
from tests.test_coreference_rules import entity,snapshot,presentation
from tests.test_coreference_model import run,response


def test_model_gets_exact_unicode_positions_before_predicting_reference():
    """中文与表情的字符位置提前给出，不能让模型把字节位置当Unicode下标。"""
    from conversation import model_resolver
    query='🍜请看B店地址'
    _,calls=run(model_resolver,response(),query=query)
    data=json.loads(calls[0]['messages'][-1]['content'])
    assert data.get('query_codepoints')==[{'index':index,'character':character} for index,character in enumerate(query)]


def test_candidates_merge_only_their_actual_display_and_focus_sources():
    """模型引用真实展示或焦点来源也能校验，但另一对象的来源不能混入当前候选。"""
    from conversation.resolver import verified_candidates
    snap=snapshot([entity(identifier='store-a'),entity(identifier='store-b')],
        [presentation(ids=('store-a','store-b'))],focus=(dict(entity_key='store:store-a',resource_type='store',
            resource_id='store-a',source_refs=['detail-a'],turn_seq=2),))
    values={row['entity_key']:row for row in verified_candidates(snap)}
    assert set(values['store:store-a']['source_refs'])=={'source-1:2','source-1','detail-a'}
    assert set(values['store:store-b']['source_refs'])=={'source-1:2','source-1'}
    assert 'detail-a' not in values['store:store-b']['source_refs']


def test_earlier_reference_does_not_silently_use_current_focus():
    """明确回到最初对象时，当前详情焦点不是时序证据；有两个历史对象应交候选解析或澄清。"""
    from conversation.resolver import resolve
    snap=snapshot([entity(identifier='store-a'),entity(identifier='store-b')],focus=(dict(entity_key='store:store-b',
        resource_type='store',resource_id='store-b',source_refs=['detail-b'],turn_seq=9),))
    result=resolve('最早单独查询的那家店地址再给我',snap)
    assert result['status']=='ambiguous' and result['bindings']==[],'远期回指不能直接绑定当前详情焦点'


def test_faq_reference_is_evaluated_instead_of_forced_nonbusiness(monkeypatch,tmp_path):
    """帮助答案的引用歧义同样必须评测；是否需要对象由输入证据判断，不能按金标标签直接跳过。"""
    import dotenv,httpx
    from tests import run_context_coreference_evaluation as evaluation
    from conversation.budget import ModelBudget
    from tests.test_context_budget import profile
    import conversation.budget as budgets
    seen=[]
    async def resolve(query,snapshot,budget,invoke,**options):
        """只拦截解析边界核对评测入参，不把这个替身结果计作真实在线质量。"""
        seen.append((query,options['relevant']))
        return dict(status='not_needed',bindings=[],model_calls=0)
    monkeypatch.setattr(evaluation,'resolve_with_model',resolve)
    monkeypatch.setattr(dotenv,'dotenv_values',lambda _:dict(QWEN_KEY=secrets.token_hex(16),QWEN_URL='http://127.0.0.1'))
    args=SimpleNamespace(online=True,env_file='synthetic',split='calibration',freeze=None,concurrency=1,mode='shadow',output=str(tmp_path/'result.json'))
    asyncio.run(evaluation.evaluate(args,dict(threshold=.98,profile=profile(budgets).model_dump())))
    faq=[(query,relevant) for query,relevant in seen if '帮助' in query or '退款规则' in query]
    assert faq and all(relevant for _,relevant in faq),'FAQ引用不能按标签跳过评测'


def test_binding_score_counts_wrong_exclusion_as_error():
    """对象ID正确但把排除项当正向目标同样算错，防止纠正语义错误被准确率掩盖。"""
    from tests.run_context_coreference_evaluation import metrics
    row=dict(query='不要那家',expected_bindings=[dict(resource_type='store',resource_id='store-a',excluded=True)],
        clarification=False,candidates=['store:store-a'],model_calls=1,
        result=dict(status='resolved',bindings=[dict(resource_type='store',resource_id='store-a',excluded=False)]))
    result=metrics([row])
    assert result['binding_accuracy']['numerator']==0 and result['coverage']['numerator']==0


@pytest.mark.parametrize('version',['v3','v4'])
def test_fresh_quality_queries_and_template_families_do_not_cross_splits(version):
    """新留出在模型调用前核对整句及模板不泄漏；重复无工具问候不能冒充独立新样本。"""
    from pathlib import Path
    import yaml,hashlib
    directory=Path(__file__).resolve().parent/('fixtures/context-quality-'+version)
    data={key:yaml.safe_load((directory/(key+'.yaml')).read_text(encoding='utf-8'))['scenarios'] for key in ('calibration','heldout')}
    queries={key:{row['turns'][-1]['content'] for row in values} for key,values in data.items()}
    assert not queries['calibration']&queries['heldout'],'冻结语料整句跨切分重复，必须弃用本版且重建新版本'
    families={key:{row['template_family'] for row in values} for key,values in data.items()}
    assert not families['calibration']&families['heldout']
    manifest=yaml.safe_load((directory/'manifest.yaml').read_text(encoding='utf-8'))
    for split,rows in data.items():
        assert manifest['files'][split]['count']==len(rows)
        assert manifest['files'][split]['sha256']==hashlib.sha256((directory/(split+'.yaml')).read_bytes()).hexdigest()
        for row in rows:
            for binding in row['expected_bindings']:
                matches=[item for item in row['evidence']['entities'] if item['resource_type']==binding['resource_type'] and item['resource_id']==binding['resource_id']]
                assert len(matches)==1 and set(binding['source_refs'])<=set(matches[0]['source_refs'])
            assert not row['clarification'] or not row['expected_bindings']
    # 无对象类每条留出问句也应各异，不能靠重复同一句问候扩大样本量。
    for label in ('greeting','chitchat','out_of_scope','faq'):
        values=[row['turns'][-1]['content'] for row in data['heldout'] if row['expected_intent']==label]
        assert len(values)==len(set(values))==9
