"""离线费用估算：仅使用已收到的usage和受信价格表，不发网络请求或模拟账单。

调用方负责价格表的私有配置来源；本模块校验来源标签、版本和有效期，金额用Decimal。
单个响应的估算不能证明SDK隐藏重试、未返回响应或整段旅程的真实费用已全部覆盖。
"""
from datetime import datetime
from decimal import Decimal, InvalidOperation, localcontext
import re


def utc_stamp(value):
    """解析带UTC时区的ISO时间；拒绝朴素时间，避免价格有效期依赖宿主时区。"""
    if not isinstance(value, str):
        raise ValueError('invalid_utc')
    stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if stamp.utcoffset() is None or stamp.utcoffset().total_seconds() != 0:
        raise ValueError('invalid_utc')
    return stamp


def usage_problem(usage):
    """返回usage缺失/矛盾原因或None；仅用于判可知性，不改写供应商业务响应。"""
    if usage is None:
        return 'usage_missing'
    if not isinstance(usage, dict):
        return 'usage_invalid'
    names = ('prompt_tokens', 'completion_tokens', 'total_tokens', 'cached_tokens')
    if any(type(usage[key]) is not int or not 0 <= usage[key] <= 10**18 for key in names if key in usage):
        return 'usage_invalid'
    if not {'prompt_tokens', 'completion_tokens'} <= usage.keys():
        return 'usage_incomplete'
    # total仅作一致性核查，不能与input/output相加计费。
    if ('total_tokens' in usage and usage['total_tokens'] != usage['prompt_tokens'] + usage['completion_tokens']
            or usage.get('cached_tokens', 0) > usage['prompt_tokens']):
        return 'usage_inconsistent'
    return None


def _rate(value):
    """价格只接受有限非负十进制字符串，不把二进制float误差带入估算。"""
    if not isinstance(value, str) or len(value) > 64:
        raise ValueError('price_invalid')
    try:
        rate = Decimal(value)
        if not rate.is_finite() or rate < 0 or rate > Decimal('1e18') or rate.as_tuple().exponent < -18:
            raise ValueError('price_invalid')
        return rate
    except InvalidOperation as error:
        raise ValueError('price_invalid') from error


def estimate_cost(usage, model_id, at, price_book):
    """估算单响应金额，缺价格/usage返回unknown；无副作用、不重试、不查询供应商。

price_book包含version/provenance/source/currency/prices，各条价格有效期左闭右开。
缓存须明确属于输入且有计价口径；返回Decimal或None，永不把未知转为零。
"""
    result = {'status': 'unknown', 'estimated_amount': None, 'reason': None,
              'currency': None, 'pricing_version': None, 'provenance': None,
              'is_invoice': False, 'coverage': {'usage': 'unknown', 'transport_count': 'unknown'}}

    def unknown(reason):
        """统一构造未知结果，保留已经核实的覆盖信息。"""
        result['reason'] = reason
        return result

    # 先校验usage，再查选定时刻的价格；不能因有价格就假造未返回的响应计数。
    issue = usage_problem(usage)
    if issue:
        return unknown(issue)
    result['coverage']['usage'] = 'known'
    if (not isinstance(price_book, dict)
            or any(not isinstance(price_book.get(key), str) or not price_book[key] for key in ('version', 'source'))
            or price_book.get('provenance') not in {'synthetic', 'verified'}
            or not re.fullmatch('[A-Z]{3}', str(price_book.get('currency', '')))
            or not isinstance(price_book.get('prices'), list) or len(price_book['prices']) > 256):
        return unknown('price_book_invalid')
    result.update(currency=price_book['currency'], pricing_version=price_book['version'],
                  provenance=price_book['provenance'])
    try:
        stamp = utc_stamp(at)
        candidates = []
        for entry in price_book['prices']:
            if not isinstance(entry, dict):
                return unknown('price_book_invalid')
            if entry.get('model_id') != model_id:
                continue
            start = utc_stamp(entry.get('effective_from'))
            end = utc_stamp(entry['effective_until']) if entry.get('effective_until') is not None else None
            if end is not None and end <= start:
                return unknown('price_book_invalid')
            if start <= stamp and (end is None or stamp < end):
                candidates.append(entry)
    except (ValueError, TypeError):
        return unknown('price_book_invalid')
    if not candidates:
        return unknown('price_unavailable')
    if len(candidates) != 1:
        return unknown('price_ambiguous')
    entry = candidates[0]
    try:
        input_rate = _rate(entry.get('input_per_million'))
        output_rate = _rate(entry.get('output_per_million'))
        cached = usage.get('cached_tokens')
        # 缓存缺失且价格没有声明统一费率时保持未知，不按普通输入价猜一个总数。
        semantics = entry.get('cache_semantics')
        if semantics == 'uniform_input':
            cached_rate = input_rate
        elif semantics == 'included_in_input':
            if entry.get('cached_input_per_million') is None:
                return unknown('cache_price_missing')
            cached_rate = _rate(entry['cached_input_per_million'])
        else:
            return unknown('cache_semantics_unknown')
        if cached is None and cached_rate != input_rate:
            return unknown('cache_usage_missing')
        cached = cached or 0
        # 单位明确为百万token；增加Decimal上下文精度以覆盖合法计数上限。
        with localcontext() as context:
            context.prec = 80
            amount = ((usage['prompt_tokens'] - cached) * input_rate + cached * cached_rate
                      + usage['completion_tokens'] * output_rate) / Decimal(1_000_000)
    except ValueError as error:
        return unknown(str(error))
    result.update(status='estimated', estimated_amount=amount)
    return result
