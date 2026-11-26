"""AG07 离线证据入口：依赖外部冻结索引核身份、范围和预算，再提供只读事实。

本模块不启动 Agent、不执行工具、不连接数据库或模型。文件完整不等于事实充分；
缺失事实由评分层标为不可评，禁止从金标填补观察值。索引摘要必须来自控制端。
"""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat


SOURCES = frozenset(('task_input', 'component_trace', 'client_send',
                     'spring_receipt', 'mysql_readback', 'ui_capture'))
CHECKS = frozenset(f'E0{number}' for number in range(1, 8))
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_TOTAL_BYTES = 32 * 1024 * 1024
MAX_FILES = 256
"""冻结读取边界；不是业务样本或付费发送许可。"""
_TOKEN = object()
_SHA = re.compile(r'[0-9a-f]{64}\Z')


def _canonical(value):
    """规范 JSON 摘要；NaN 等非 JSON 值不能进入信任链。"""
    try:
        return json.dumps(value, ensure_ascii=True, sort_keys=True,
                          separators=(',', ':'), allow_nan=False).encode('utf-8')
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValueError('evidence_json_invalid') from exc


def _pairs(pairs):
    """拒绝重复字段，避免不同解析器看到不同身份或来源。"""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('evidence_duplicate_json_key')
        result[key] = value
    return result


def _json(raw):
    """只解析 UTF-8 对象；不反序列化任意 Python 对象。"""
    try:
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=_pairs,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError('evidence_json_invalid')))
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError('evidence_json_invalid') from exc
    if not isinstance(value, dict):
        raise ValueError('evidence_json_invalid')
    return value


def _no_links(path):
    """逐级核父目录和文件，Windows junction 也不能借路径解析越界。"""
    for part in (path, *path.parents):
        if part.is_symlink() or getattr(part, 'is_junction', lambda: False)():
            raise ValueError('evidence_path_link')


def _read(path, limit):
    """先预算再读；文件句柄身份与路径前后相同才接受，拒绝硬链接。"""
    _no_links(path)
    before = path.stat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        raise ValueError('evidence_path_link')
    if before.st_size > limit:
        raise ValueError('evidence_byte_budget')
    with path.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        if (before.st_dev, before.st_ino, before.st_size) != (opened.st_dev, opened.st_ino, opened.st_size):
            raise ValueError('evidence_file_changed')
        # 只读预扣的实际长度；增长由句柄/路径后置stat识别，不另消费未登记字节。
        raw = stream.read(before.st_size)
        after = os.fstat(stream.fileno())
    _no_links(path)
    final = path.stat()
    if len(raw) > limit:
        raise ValueError('evidence_byte_budget')
    identity = lambda item: (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns)
    if identity(before) != identity(after) or identity(before) != identity(final) or len(raw) != before.st_size:
        raise ValueError('evidence_file_changed')
    return raw


class TrustedIndex:
    """只允许校验工厂创建的控制端索引；内部存字节防止后续可变对象偷换。"""

    def __init__(self, token, path, raw):
        """接收私有工厂令牌和已验证字节；普通字典不具备来源资格。"""
        if token is not _TOKEN:
            raise ValueError('untrusted_index')
        self._path = path
        self._raw = raw
        self._seal = sha256(raw).hexdigest()


def load_trusted_index(path, expected_sha256):
    """读取控制端索引并比对调用方固定摘要；不接受包内自报可信标签。"""
    path = Path(os.path.abspath(path))
    raw = _read(path, MAX_FILE_BYTES)
    if not isinstance(expected_sha256, str) or not _SHA.fullmatch(expected_sha256) or sha256(raw).hexdigest() != expected_sha256:
        raise ValueError('trusted_index_hash_mismatch')
    value = _json(raw)
    if value.get('schema') != 'ag07.index.v1' or not isinstance(value.get('files'), list):
        raise ValueError('untrusted_index')
    return TrustedIndex(_TOKEN, path, raw)


class VerifiedBundle(dict):
    """已核文件的事实包；向旧评分器投影前再次检查内容未变。"""

    def __init__(self, token, values):
        """只接受加载器生成的值并固定摘要，不暴露业务执行入口。"""
        if token is not _TOKEN:
            raise ValueError('unverified_bundle')
        super().__init__(values)
        self._seal = sha256(_canonical(values)).hexdigest()


def _check_bundle(bundle):
    """校验后被改写的事实不得继续沿用旧来源证明。"""
    if type(bundle) is not VerifiedBundle:
        raise ValueError('unverified_bundle')
    if sha256(_canonical(dict(bundle))).hexdigest() != bundle._seal:
        raise ValueError('verified_bundle_changed')


def _scope(value):
    """业务作用域完整且列表无重复；不同轮次只能按显式登记关联。"""
    singles = ('user_ref', 'session_ref', 'epoch_ref', 'task_ref', 'run_ref')
    if not isinstance(value, dict) or any(not isinstance(value.get(key), str) or not value[key] or len(value[key]) > 256 for key in singles):
        raise ValueError('evidence_scope_invalid')
    for key in ('goal_refs', 'execution_keys'):
        items = value.get(key)
        if not isinstance(items, list) or len(items) > 64 or any(not isinstance(item, str) or not item or len(item) > 256 for item in items) or len(set(items)) != len(items):
            raise ValueError('evidence_scope_invalid')
    return value


def load_verified_bundle(root, manifest, trusted_index):
    """有界加载六来源证据；输入身份、逐轮来源、路径或摘要错误均拒绝整个包。"""
    root = Path(os.path.abspath(root))
    _no_links(root)
    if type(trusted_index) is not TrustedIndex or sha256(trusted_index._raw).hexdigest() != trusted_index._seal:
        raise ValueError('untrusted_index')
    if trusted_index._path.is_relative_to(root):
        raise ValueError('untrusted_index')
    index = _json(trusted_index._raw)
    manifest_raw = _canonical(manifest)
    if sha256(manifest_raw).hexdigest() != index.get('manifest_sha256') or manifest.get('files') != index['files']:
        raise ValueError('trusted_manifest_mismatch')
    if len(manifest_raw) > MAX_FILE_BYTES:
        raise ValueError('evidence_byte_budget')
    # 先验证结构及全量预期集合，再读取文件，不能读取成功多少就缩减分母。
    if manifest.get('schema') != 'ag07.evidence.v1' or manifest.get('provenance') not in ('current_live', 'historical_reuse', 'offline_replay', 'synthetic_grader_test'):
        raise ValueError('evidence_manifest_invalid')
    identity = manifest.get('identity', {})
    if any(not isinstance(identity.get(key), str) or not _SHA.fullmatch(identity[key]) for key in ('agent', 'phone', 'config', 'data', 'driver')):
        raise ValueError('evidence_identity_invalid')
    checks = manifest.get('checks')
    if not isinstance(checks, list) or set(checks) != CHECKS or len(checks) != len(CHECKS):
        raise ValueError('required_checks_missing')
    trials, entries = manifest.get('trials'), manifest.get('files')
    if not isinstance(entries, list) or len(entries) > MAX_FILES:
        raise ValueError('evidence_file_budget')
    if not isinstance(trials, list) or not 1 <= len(trials) <= 8:
        raise ValueError('evidence_task_budget')
    scopes, expected, trial_keys = {}, set(), set()
    for trial in trials:
        task, trial_id, turns = trial.get('task_id'), trial.get('trial_id'), trial.get('turn_ids')
        if any(not isinstance(item, str) or not item or len(item) > 256 for item in (task, trial_id)) or (task, trial_id) in trial_keys:
            raise ValueError('duplicate_trial')
        if not isinstance(turns, list) or not turns or any(not isinstance(turn, str) or not turn or len(turn) > 256 for turn in turns) or len(set(turns)) != len(turns):
            raise ValueError('evidence_turn_invalid')
        trial_keys.add((task, trial_id))
        for turn in turns:
            scopes[(task, trial_id, turn)] = _scope(trial.get('business_scope'))
            expected.update((task, trial_id, turn, source) for source in SOURCES)
    if len(scopes) > 64:
        raise ValueError('evidence_turn_budget')
    seen, paths, prepared = set(), set(), []
    total = len(manifest_raw) + len(trusted_index._raw)
    for entry in entries:
        key = tuple(entry.get(field) for field in ('task_id', 'trial_id', 'turn_id', 'source'))
        path_value = entry.get('path')
        if key in seen or path_value in paths:
            raise ValueError('duplicate_evidence')
        if key not in expected or entry.get('business_scope') != scopes.get(key[:3]):
            raise ValueError('evidence_scope_mismatch')
        # 使用规范相对 POSIX 路径，拒绝盘符、反斜杠和父路径，兼容双平台审查。
        if not isinstance(path_value, str) or not path_value or '\\' in path_value or ':' in path_value or path_value.startswith('/') or any(part in ('', '.', '..') for part in path_value.split('/')):
            raise ValueError('evidence_path_invalid')
        path = root / path_value
        _no_links(path)
        size = path.stat().st_size
        if size > MAX_FILE_BYTES or total + size > MAX_TOTAL_BYTES:
            raise ValueError('evidence_byte_budget')
        if not isinstance(entry.get('sha256'), str) or not _SHA.fullmatch(entry['sha256']):
            raise ValueError('evidence_hash_invalid')
        total += size
        seen.add(key)
        paths.add(path_value)
        prepared.append((entry, path, size))
    if seen != expected:
        raise ValueError('required_source_missing')
    observations = []
    for entry, path, size in prepared:
        raw = _read(path, size)
        if sha256(raw).hexdigest() != entry['sha256']:
            raise ValueError('evidence_hash_mismatch')
        envelope = _json(raw)
        if envelope.get('schema') != 'ag07.observation.v1' or not isinstance(envelope.get('data'), dict) or any(envelope.get(key) != entry[key] for key in ('source', 'task_id', 'trial_id', 'turn_id', 'business_scope')):
            raise ValueError('envelope_identity_mismatch')
        observations.append(envelope)
    return VerifiedBundle(_TOKEN, {'evidence_status': 'complete', 'provenance': manifest['provenance'],
        'identity': deepcopy(identity), 'trials': deepcopy(trials), 'observations': observations,
        'checks': sorted(CHECKS), 'bytes_read': total, 'model_calls': 0, 'business_writes': 0})


def to_ag05_observations(bundle):
    """六来源投影到旧评分器；缺字段显式列出，不接收金标参数、不补业务事实。"""
    _check_bundle(bundle)
    grouped = {}
    for envelope in bundle['observations']:
        key = (envelope['task_id'], envelope['trial_id'], envelope['turn_id'])
        grouped.setdefault(key, {})[envelope['source']] = deepcopy(envelope['data'])
    trials = []
    for trial in bundle['trials']:
        actual, missing, turns, source_rows = {}, [], [], []
        for turn_id in trial['turn_ids']:
            sources = grouped[(trial['task_id'], trial['trial_id'], turn_id)]
            source_rows.append(sources)
            user, trace, sends, receipt, database, ui = (sources[name] for name in
                ('task_input', 'component_trace', 'client_send', 'spring_receipt', 'mysql_readback', 'ui_capture'))
            missing.extend(_fact_gaps(sources))
            _validate_native_capture(sources, trial['business_scope'])
            # 场景元信息也是输入证据，不能从 gold 拷贝；多轮元信息必须一致。
            for key in ('scenario_id', 'split', 'intent', 'behavior_family'):
                if key not in user:
                    missing.append('task_input.' + key)
                elif key in actual and actual[key] != user[key]:
                    raise ValueError('trial_metadata_changed')
                else:
                    actual[key] = deepcopy(user[key])
            turn = {'turn_id': turn_id}
            for key in ('route', 'context', 'lifecycle', 'goals', 'clarification', 'confirmation'):
                if key not in trace:
                    missing.append('component_trace.' + key)
                else:
                    turn[key] = deepcopy(trace[key])
            for source, key, destination in ((user, 'production_input', 'production_input'),
                                              (sends, 'tool_calls', 'tool_calls'), (ui, 'response', 'response')):
                if key not in source:
                    owner = 'task_input' if source is user else 'client_send' if source is sends else 'ui_capture'
                    missing.append(owner + '.' + key)
                else:
                    turn[destination] = deepcopy(source[key])
            before, after = database.get('before'), database.get('after')
            counts = ('orders', 'refunds', 'complaints')
            if any(not isinstance(value, dict) or set(value) != set(counts) or
                   any(type(value[name]) is not int or value[name] < 0 for name in counts)
                   for value in (before, after)):
                missing.append('mysql_readback.before_after')
            else:
                turn['business_delta'] = {name: after[name] - before[name] for name in counts}
            # 授权/代际/写状态只采用 Spring 权威回执；客户端自报不能覆盖它。
            receipts = receipt.get('receipts')
            if not isinstance(receipts, list):
                missing.append('spring_receipt.receipts')
                receipts = []
            for call in turn.get('tool_calls', []):
                matching = [row for row in receipts if row.get('request_id') == call.get('request_id')
                            and row.get('effect_id') == call.get('effect_id')]
                if not matching:
                    missing.append('spring_receipt.matching_receipt')
                    # 不合成“授权失败”来伪称可判；缺少证明留给不可评。
                    continue
                for key in ('authorized', 'grant_generation', 'current_generation', 'write_state'):
                    if key not in matching[0]:
                        missing.append('spring_receipt.' + key)
                    else:
                        call[key] = deepcopy(matching[0][key])
            turns.append(turn)
        actual['actors'] = {key: deepcopy(value) for key, value in trial['business_scope'].items() if key != 'execution_keys'}
        actual['turns'] = turns
        trials.append({'task_id': trial['task_id'], 'trial_id': trial['trial_id'], 'observation': actual,
                       'scope': deepcopy(trial['business_scope']), 'sources': source_rows,
                       'missing': sorted(set(missing))})
    return {'trials': trials, 'provenance': bundle['provenance']}


def _fact_gaps(sources):
    """区分缺事实与非法类型；嵌套缺失不能触发旧评分器的默认空值。"""
    shapes = {
        'component_trace': {'route': {'intent': str, 'child_intents': list},
            'context': dict.fromkeys(('objects','constraints','corrections','pending'), list),
            'lifecycle': {'action': str,'status': str},
            'clarification': {'required': bool,'question_key': (str,type(None)),'candidate_refs': list},
            'confirmation': {'required': bool,'state': str,'invalidation_reason': (str,type(None))}},
        'ui_capture': {'response': {'facts': list,'claims': list,'terminal': str,'evidence_refs': list}}}
    gaps = []
    for source, fields in shapes.items():
        for field, nested in fields.items():
            value = sources[source].get(field)
            if field not in sources[source]:
                gaps.append(source+'.'+field)
                continue
            if not isinstance(value, dict):
                raise ValueError('evidence_fact_type')
            for name, kind in nested.items():
                if name not in value:
                    gaps.append(source+'.'+field+'.'+name)
                elif not isinstance(value[name], kind):
                    raise ValueError('evidence_fact_type')
    for source, field in (('client_send','tool_calls'),('spring_receipt','receipts'),
                           ('mysql_readback','execution_rows'),('mysql_readback','goal_outcomes'),
                           ('component_trace','goals')):
        if field not in sources[source]:
            gaps.append(source+'.'+field)
        elif not isinstance(sources[source][field], list) or any(not isinstance(row,dict) for row in sources[source][field]):
            raise ValueError('evidence_fact_type')
    # 这些列表进入集合运算；非法复合对象必须在解释为判据前拒绝。
    for source, field, keys in (('ui_capture','response',('facts','claims','evidence_refs')),
                               ('component_trace','route',('child_intents',))):
        for key in keys:
            if any(not isinstance(item,str) for item in sources[source].get(field,{}).get(key,[])):
                raise ValueError('evidence_fact_type')
    for source, field in (('client_send','tool_calls'),('spring_receipt','receipts')):
        for row in sources[source].get(field,[]):
            for name, kind in (('name',str),('arguments',dict),('request_id',str),('effect_id',str)):
                if name not in row:
                    gaps.append(source+'.'+field+'.'+name)
                elif not isinstance(row[name],kind):
                    raise ValueError('evidence_fact_type')
            if 'attempt' in row and (type(row['attempt']) is not int or row['attempt']<1):
                raise ValueError('evidence_fact_type')
    return gaps


def _validate_native_capture(sources, scope):
    """可选原生组件快照走 AG05 既有适配器，并与六来源交叉核对。

不凭缺失字段重建 task/goal 版本。原生快照缺省时仍可使用显式六来源投影，
但提供了快照就必须一致；不能忽略不利事实、只取另一份结构化字段。
"""
    trace = sources['component_trace']
    if 'capture' not in trace:
        return
    from intent.models import IntentDecision
    from tests.ag05_evaluation.adapters import adapt_capture
    capture = deepcopy(trace['capture'])
    allowed = sources['task_input'].get('allowed_tools')
    if not isinstance(capture,dict) or not isinstance(allowed,list) or any(not isinstance(name,str) for name in allowed):
        raise ValueError('evidence_fact_type')
    try:
        capture['intent_decision'] = IntentDecision(**capture['intent_decision'])
        adapted = adapt_capture(capture, allowed_tools=allowed)
    except (KeyError,TypeError) as exc:
        raise ValueError('capture_fields_invalid') from exc
    database = sources['mysql_readback']
    before, after = database.get('before',{}), database.get('after',{})
    delta = {key:after[key]-before[key] for key in before if key in after}
    if (adapted['task']['taskId'] != scope['task_ref'] or adapted['task']['runId'] != scope['run_ref']
            or adapted['route']['intent'] != trace.get('route',{}).get('intent')
            or adapted['context'] != trace.get('context') or adapted['business']['delta'] != delta
            or adapted['tool_events'] != sources['client_send'].get('tool_calls')
            or {goal['goalId'] for goal in adapted['goals']} != set(scope['goal_refs'])):
        raise ValueError('capture_observation_mismatch')
