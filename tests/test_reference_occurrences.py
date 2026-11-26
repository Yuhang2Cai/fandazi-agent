"""引用位置协议回归：模型选择原文及出现序号，程序确定Unicode区间，非法输出仍整组拒绝。"""
import pytest
from conversation import model_resolver
from tests.test_coreference_model import run


def occurrence_response(**changes):
    """人工指定原文出现序号；不让测试调用被测定位函数生成预期。"""
    binding=dict(candidate_key='store:store-b',resource_type='store',mention='B店',mention_occurrence=1,
        source_refs=['source-1:2'],excluded=False,goal_ref=None)
    binding.update(changes)
    return dict(status='resolved',confidence=.99,bindings=[binding])


def test_emoji_reference_uses_exact_program_positions():
    """表情占一个Unicode字符；模型不填写字符下标，输出须保留程序确定的[3,5)区间。"""
    result,calls=run(model_resolver,occurrence_response(),query='🍜请看B店地址')
    assert len(calls)==1 and result['status']=='resolved','合法出现序号应能绑定，不再依赖模型手算下标'
    assert (result['bindings'][0]['start'],result['bindings'][0]['end'])==(3,5)


def test_repeated_name_requires_correct_occurrence_and_negation():
    """同一名称出现两次，首次被否定、第二次为正向，定位序号不能丢失纠正方向。"""
    result,_=run(model_resolver,occurrence_response(mention_occurrence=2),query='不要B店，最终还是选B店')
    assert result['status']=='resolved' and result['bindings'][0]['start']==10
    wrong,_=run(model_resolver,occurrence_response(mention_occurrence=1),query='不要B店，最终还是选B店')
    assert wrong['status']=='missing' and not wrong['bindings'],'负向原文不得变成正向对象'


@pytest.mark.parametrize('changes',[{'mention_occurrence':0},{'mention_occurrence':2},{'mention_occurrence':True},
    {'mention_occurrence':'1'},{'mention':'不存在的店'},{'start':3,'end':5}])
def test_bad_occurrence_or_mixed_coordinates_is_rejected(changes):
    """不存在、越界、类型错误或混入旧下标一律拒绝，不模糊搜索、不修补或第二次猜选。"""
    result,calls=run(model_resolver,occurrence_response(**changes),query='🍜请看B店地址')
    assert len(calls)==1 and result['status']=='missing' and not result['bindings']
