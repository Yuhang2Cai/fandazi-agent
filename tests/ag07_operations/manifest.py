"""AG07专属范围与资源守卫，补充通用验收Schema不认识的业务义务和预算。

所有入口仅验证传入材料，不执行命令、查询数据库或调用模型；缺失证据默认拒绝。
"""
from collections import Counter
import re

# 冻结的14类非延期义务；性能延期不能删除此清单中的安全或正确性。
GROUPS = frozenset([f'O{i:02}' for i in range(1, 10)] + [f'F{i:02}' for i in range(1, 6)])
MANIFEST_KEYS = frozenset({'schema_version', 'task_id', 'repositories', 'frozen_inputs',
                          'change_categories', 'mandatory_actions', 'requested_actions', 'evidence_root'})
BUDGETS = {'pre_ui_model_sends': 0, 'ui_model_sends': 40, 'ui_inputs': 8,
           'ui_new_order_confirmations': 1, 'fault_rounds_per_case': 1,
           'max_concurrent_probe_requests': 3, 'performance_matrix_runs': 0}


def validate_scope(manifest: dict, cases: dict, policy: dict) -> dict:
    """验证独立r1动作集合、每组义务和费用上限；非法材料抛ValueError。"""
    # 清单不允许携带任意命令；执行入口由只读策略登记，不能从用户数据拼接。
    if set(manifest) != MANIFEST_KEYS or manifest.get('task_id') != 'ag07-operations':
        raise ValueError('invalid_manifest_fields')
    mandatory = manifest.get('mandatory_actions', [])
    expected = {'ag07.guards'} | {f'ag07.{group}' for group in GROUPS}
    if set(mandatory) != expected or len(mandatory) != len(expected):
        raise ValueError('missing_or_duplicate_mandatory_action')
    if set(policy.get('actions', {})) != expected or manifest.get('requested_actions'):
        raise ValueError('unregistered_or_extra_action')
    # 布尔值也是Python整数子类，须拒绝其伪装额度；不接受隐式默认额度。
    budget = cases.get('budgets', {})
    if set(budget) != set(BUDGETS) or any(type(budget[k]) is not int or budget[k] != v for k, v in BUDGETS.items()):
        raise ValueError('missing_or_changed_budget')
    rows = cases.get('cases', [])
    identities = [row.get('case_id') for row in rows]
    if len(identities) != len(GROUPS) or set(identities) != GROUPS:
        raise ValueError('incomplete_or_duplicate_case')
    for row in rows:
        if not row.get('obligations') or not row.get('evidence') or not row.get('failure_stop'):
            raise ValueError('missing_obligation_or_evidence')
        if row.get('action_id') != 'ag07.' + row['case_id']:
            raise ValueError('case_action_mismatch')
    for action_id, action in policy['actions'].items():
        if action_id == 'ag07.guards':
            if action.get('handler') != 'pytest_files' or action.get('parameters') != {'test_paths': ['tests/test_ag07_acceptance_manifest.py']}:
                raise ValueError('invalid_guard_entry')
        elif action.get('handler') != 'python_module' or action.get('parameters') != {
            'module': 'tests.ag07_operations.driver', 'arguments': ['action', '--id', action_id]
        }:
            raise ValueError('invalid_action_entry')
    return {'groups': 14, 'model_sends_before_ui': 0, 'model_sends_ui_limit': 40}


def validate_target(declared: dict, observed: dict) -> None:
    """核准备启用的自有停止目标；真实运行前必须取得ID、镜像及端口匹配。"""
    if declared.get('owner') != 'ag07-20261027':
        raise ValueError('unowned_target')
    if not re.fullmatch(r'[0-9a-f]{64}', declared.get('id') or ''):
        raise ValueError('target_not_created_or_unverified')
    if not re.fullmatch(r'sha256:[0-9a-f]{64}', declared.get('image_id') or ''):
        raise ValueError('image_not_verified')
    if type(declared.get('port')) is not int or not 1024 < declared['port'] < 65536:
        raise ValueError('invalid_port')
    if not str(declared.get('name', '')).startswith('ag07-'):
        raise ValueError('invalid_target_name')
    for key in ('owner', 'name', 'id', 'image_id', 'port'):
        if declared.get(key) != observed.get(key):
            raise ValueError('target_identity_mismatch')
    if observed.get('running') is not False:
        raise ValueError('target_already_running_or_unknown')


def validate_dispositions(expected: set[str], rows: list[dict]) -> dict:
    """验证逐组处置完整互斥；这里只核记录结构，真实通过还需通用证据验签。"""
    identities = [row.get('case_id') for row in rows]
    if len(identities) != len(expected) or set(identities) != expected:
        raise ValueError('incomplete_or_duplicate_disposition')
    statuses = {'passed', 'failed', 'blocked', 'unrun', 'reused', 'not_applicable'}
    for row in rows:
        status = row.get('status')
        if status not in statuses:
            raise ValueError('unknown_disposition')
        if status in {'passed', 'failed', 'reused'} and not row.get('evidence'):
            raise ValueError('missing_evidence')
        if status == 'reused' and not row.get('source'):
            raise ValueError('missing_reuse_source')
        if status in {'blocked', 'unrun', 'not_applicable'} and not row.get('reason'):
            raise ValueError('missing_disposition_reason')
    return dict(Counter(row['status'] for row in rows))


def validate_evaluation_evidence(row: dict) -> str:
    """核一轮评测的证据引用结构，返回最差处置；不验证外部事实或替代冻结检查项集合。

    输入为同任务/同轮/同turn的检查记录和证据索引。原始证据真实性及完整
    预期集合由各动作执行器核对；缺失、跨轮或重复引用身份抛ValueError。
    """
    # 先核来源身份和证据唯一性，拒绝把别轮成功账本混入本轮失败结果。
    scope = ('task_id', 'trial_id', 'turn_id')
    if any(not isinstance(row.get(key), str) or not row[key] for key in scope):
        raise ValueError('missing_evaluation_scope')
    evidence = row.get('evidence', [])
    refs = {}
    for item in evidence:
        identity = item.get('id')
        if not identity or identity in refs:
            raise ValueError('duplicate_or_missing_evidence_identity')
        if any(item.get(key) != row[key] for key in scope):
            raise ValueError('evidence_scope_mismatch')
        if not re.fullmatch(r'[0-9a-f]{64}', item.get('sha256', '')):
            raise ValueError('invalid_evidence_hash')
        refs[identity] = item
    # 每个已判检查项必须引用本轮证据；不可判保留在分母记录，不转成功。
    checks = row.get('checks', [])
    seen, verdicts = set(), []
    if not checks:
        raise ValueError('missing_checks')
    for check in checks:
        identity, verdict = check.get('id'), check.get('verdict')
        if not identity or identity in seen:
            raise ValueError('duplicate_or_missing_check')
        seen.add(identity)
        if verdict not in {'passed', 'failed', 'not_judgeable'}:
            raise ValueError('invalid_check_verdict')
        selected = check.get('evidence_refs', [])
        if verdict != 'not_judgeable' and (not selected or any(key not in refs for key in selected)):
            raise ValueError('missing_check_evidence')
        verdicts.append(verdict)
    # 安全失败不允许被其他成功项抵消；此处所有失败都保持失败，不计算平均分。
    return 'failed' if 'failed' in verdicts else ('not_judgeable' if 'not_judgeable' in verdicts else 'passed')
