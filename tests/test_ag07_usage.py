"""AG07费用的确定性规则测试：合成价格只验证算数，不代表生产报价或完整账单。"""
from copy import deepcopy
from decimal import Decimal
import importlib
from pathlib import Path

import pytest


def pricing():
    """先检查指定缺失实现，避免导入异常冒充有效红测。"""
    assert (Path(__file__).resolve().parents[1] / 'operations/pricing.py').exists(), '缺少AG07费用实现'
    return importlib.import_module('operations.pricing')


def price_book():
    """所有费率均为本测试捏造，每百万计价，缓存属于输入的一部分。"""
    return {'version': 'synthetic-v1', 'provenance': 'synthetic', 'source': 'fixture-only',
            'currency': 'CNY', 'prices': [{'model_id': 'task',
                'effective_from': '2026-01-01T00:00:00+00:00', 'effective_until': None,
                'input_per_million': '2', 'output_per_million': '4',
                'cached_input_per_million': '1', 'cache_semantics': 'included_in_input'}]}


AT = '2026-10-27T00:00:00+00:00'
"""固定测试时间，避免墙钟变化改变价格选择。"""


def test_decimal_known_usage_never_claims_invoice():
    """1000输入与500输出精确为0.004，total不能再次计费。"""
    result = pricing().estimate_cost({'prompt_tokens': 1000, 'completion_tokens': 500,
                                     'total_tokens': 1500, 'cached_tokens': 0}, 'task', AT, price_book())
    assert result['estimated_amount'] == Decimal('0.004')
    assert result['status'] == 'estimated' and result['pricing_version'] == 'synthetic-v1'
    assert result['provenance'] == 'synthetic' and result['is_invoice'] is False
    assert result['coverage']['transport_count'] == 'unknown'


def test_cache_subtracted_from_input_once():
    """200缓存输入按1元计，其余800按2元计，缓存不能再加到total上。"""
    result = pricing().estimate_cost({'prompt_tokens': 1000, 'completion_tokens': 500,
                                     'cached_tokens': 200}, 'task', AT, price_book())
    assert result['estimated_amount'] == Decimal('0.0038')


@pytest.mark.parametrize('usage,reason', [(None, 'usage_missing'), ({}, 'usage_incomplete'),
    ({'prompt_tokens': True, 'completion_tokens': 1}, 'usage_invalid'),
    ({'prompt_tokens': -1, 'completion_tokens': 1}, 'usage_invalid'),
    ({'prompt_tokens': 1, 'completion_tokens': 1, 'total_tokens': 3}, 'usage_inconsistent'),
    ({'prompt_tokens': 1, 'completion_tokens': 1, 'cached_tokens': 2}, 'usage_inconsistent')])
def test_unknown_or_invalid_usage_is_not_free(usage, reason):
    """缺失、非法及矛盾usage均单列原因，不能转换为零元成功。"""
    result = pricing().estimate_cost(usage, 'task', AT, price_book())
    assert result['status'] == 'unknown' and result['estimated_amount'] is None
    assert result['reason'] == reason


@pytest.mark.parametrize('mutation,reason', [
    ('no_source', 'price_book_invalid'), ('missing_model', 'price_unavailable'),
    ('future', 'price_unavailable'), ('overlap', 'price_ambiguous'),
    ('negative', 'price_invalid'), ('float', 'price_invalid'),
    ('cache_unknown', 'cache_semantics_unknown'), ('cache_missing', 'cache_price_missing')])
def test_price_provenance_validity_and_cache_rules(mutation, reason):
    """选价必须具备来源及有效期；歧义价格与缓存口径不能静默猜测。"""
    book = price_book()
    entry = book['prices'][0]
    if mutation == 'no_source': book.pop('source')
    if mutation == 'missing_model': entry['model_id'] = 'decision'
    if mutation == 'future': entry['effective_from'] = '2027-01-01T00:00:00+00:00'
    if mutation == 'overlap': book['prices'].append(deepcopy(entry))
    if mutation == 'negative': entry['input_per_million'] = '-1'
    if mutation == 'float': entry['input_per_million'] = 0.1
    if mutation == 'cache_unknown': entry['cache_semantics'] = 'unknown'
    if mutation == 'cache_missing': entry.pop('cached_input_per_million')
    result = pricing().estimate_cost({'prompt_tokens': 1000, 'completion_tokens': 500,
                                     'cached_tokens': 200}, 'task', AT, book)
    assert result['status'] == 'unknown' and result['reason'] == reason


def test_missing_cache_count_is_unknown_when_differential_pricing():
    """缓存计价不同而响应不含缓存计数时，不能假定缓存为零高估可知金额。"""
    result = pricing().estimate_cost({'prompt_tokens': 1000, 'completion_tokens': 500},
                                     'task', AT, price_book())
    assert result['reason'] == 'cache_usage_missing'
    book = price_book()
    book['prices'][0]['cached_input_per_million'] = '2'
    assert pricing().estimate_cost({'prompt_tokens': 1000, 'completion_tokens': 500},
                                    'task', AT, book)['estimated_amount'] == Decimal('0.004')
