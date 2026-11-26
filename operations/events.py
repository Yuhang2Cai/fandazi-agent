"""构造版本化安全运维事件；供Agent观测边界与本地文件接收器使用。

这里只接收内部事实，不处理用户正文。随机身份可摘要关联，摘要不是授权凭证。
字段和取值均受限制，非法值抛ValueError，由观测适配层计丢弃并隔离业务异常。
"""
from datetime import datetime, timezone
import hashlib
import math
import re
import uuid

# 目录与当前工具2.1契约一致，拒绝将任意工具文本作为标签。
TOOLS = frozenset(('search_stores', 'get_store_detail', 'list_deal_packages', 'get_deal_detail',
                   'search_reviews', 'list_user_orders', 'get_order_detail', 'list_user_vouchers',
                   'create_purchase_quote', 'prepare_refund', 'prepare_complaint',
                   'create_group_buy_order', 'pay_mock_order', 'request_refund', 'query_coupon',
                   'query_faq', 'submit_complaint'))
STAGES = frozenset(('input.total', 'run.total', 'route.local', 'model.decision', 'model.fallback',
                    'model.task', 'model.extract', 'model.plan', 'model.reply', 'tool.http',
                    'authority.http', 'snapshot.copy', 'snapshot.project', 'snapshot.serialize',
                    'snapshot.db', 'context.append', 'read.queue', 'stream.enqueue',
                    'spring.task_source', 'spring.task_interpret', 'spring.source_history',
                    'spring.agent_run', 'spring.history', 'spring.presentation', 'spring.complete'))
# 模型仅输出部署角色别名，不接受地址或带密钥的供应商URL。
MODELS = frozenset(('decision', 'fallback', 'task', 'extract', 'plan', 'reply', 'embedding'))
TYPES = frozenset(('stage', 'model', 'tool', 'request', 'bridge', 'admission', 'resource', 'heartbeat'))
STATUSES = frozenset(('ok', 'error', 'cancelled', 'attempted', 'committed', 'denied', 'unknown',
                      'absent', 'accepted', 'rejected', 'pending', 'closed'))
ERRORS = frozenset(('DEPENDENCY_UNAVAILABLE', 'VALIDATION_ERROR', 'NOT_FOUND', 'FORBIDDEN',
                    'UNAUTHORIZED', 'CONFLICT', 'EXPIRED', 'RATE_LIMITED', 'INTERNAL_ERROR',
                    'TIMEOUT', 'CANCELLED', 'UNKNOWN_WRITE', 'STATE_CONFLICT', 'SINK_ERROR'))
FIELDS = ('service', 'instanceId', 'releaseId', 'protocolVersion', 'stage', 'status', 'errorCode',
          'durationMs', 'traceKey', 'parentSpanId', 'spanId', 'requestKey', 'runKey', 'taskKey',
          'executionKeyHash', 'toolName', 'modelId', 'usage')
KEYS = frozenset(('traceKey', 'requestKey', 'runKey', 'taskKey', 'executionKeyHash'))
USAGE_FIELDS = frozenset(('prompt_tokens', 'completion_tokens', 'total_tokens', 'cached_tokens'))


def identity_key(random_identity: str | None) -> str | None:
    """摘要内部随机身份为24位十六进制；调用方禁止传入手机号、正文等低熵敏感值。"""
    if random_identity is None:
        return None
    if not isinstance(random_identity, str) or not random_identity or len(random_identity) > 256:
        raise ValueError('invalid_internal_identity')
    return hashlib.sha256(random_identity.encode('utf-8')).hexdigest()[:24]


def make_event(event_type: str, fields: dict) -> dict:
    """构造安全独立字典，未知字段忽略、非法白名单值拒绝；缺失信息显式为None。

    utcTime仅为墙钟记录，不用于跨进程相减。已有eventId允许重新校验入队事件，
    不因此生成第二次业务动作；是否提交由外层权威回执确认。
    """
    if event_type not in TYPES or not isinstance(fields, dict):
        raise ValueError('invalid_event_type')
    event_id = fields.get('eventId') or uuid.uuid4().hex
    try:
        uuid.UUID(event_id)
    except (ValueError, TypeError, AttributeError) as error:
        raise ValueError('invalid_event_id') from error
    utc = fields.get('utcTime') or datetime.now(timezone.utc).isoformat()
    try:
        stamp = datetime.fromisoformat(utc.replace('Z', '+00:00'))
        if stamp.utcoffset() is None or stamp.utcoffset().total_seconds() != 0:
            raise ValueError('not_utc')
    except (ValueError, TypeError, AttributeError) as error:
        raise ValueError('invalid_utc') from error
    result = {'schemaVersion': 'ag07.ops.v1', 'eventId': event_id, 'eventType': event_type,
              'utcTime': utc}
    enums = {'service': {'agent', 'spring'}, 'protocolVersion': {'2.0', '2.1', '2.2', '2.3'},
             'stage': STAGES, 'status': STATUSES, 'errorCode': ERRORS, 'toolName': TOOLS, 'modelId': MODELS}
    # 按类型逐项重建，不把调用方任意字典或可变嵌套对象直接排入队列。
    for key in FIELDS:
        value = fields.get(key)
        # 每类事件再收紧事实字段；仅阶段兼容原Recorder的模型/工具观测输出。
        if key in {'usage', 'modelId'} and event_type not in {'stage', 'model'}:
            value = None
        if key == 'toolName' and event_type not in {'stage', 'tool'}:
            value = None
        if key == 'stage' and event_type not in {'stage', 'model', 'tool', 'request'}:
            value = None
        if value is not None:
            if key in enums and (not isinstance(value, str) or value not in enums[key]):
                raise ValueError('invalid_enum:' + key)
            if key in KEYS and (not isinstance(value, str) or not re.fullmatch('[0-9a-f]{24}', value)):
                raise ValueError('invalid_identity_key')
            if key in {'instanceId', 'spanId', 'parentSpanId'}:
                try:
                    uuid.UUID(value)
                except (ValueError, TypeError, AttributeError) as error:
                    raise ValueError('invalid_span_identity') from error
            if key == 'releaseId' and (not isinstance(value, str) or not re.fullmatch('[0-9a-f]{7,64}|unknown', value)):
                raise ValueError('invalid_release')
            if key == 'durationMs' and (type(value) not in (int, float) or not math.isfinite(value) or value < 0):
                raise ValueError('invalid_duration')
            if key == 'usage':
                if not isinstance(value, dict):
                    raise ValueError('invalid_usage')
                value = {name: count for name, count in value.items() if name in USAGE_FIELDS}
                if any(type(count) is not int or count < 0 for count in value.values()):
                    raise ValueError('invalid_usage_count')
                value = value or None
        result[key] = value
    # 覆盖只反映有没有观测到字段，不把缺usage、无关联或未知结果默认为成功。
    result['coverage'] = {'missing': [key for key in FIELDS if result[key] is None]}
    return result
