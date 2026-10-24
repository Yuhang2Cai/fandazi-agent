"""AG06共同正确性对照门控：只认可本次直接批准的单文件修复和完整冻结输入。

该模块属于验收驱动，不修改产品。依赖本地Git对象、批准原文及完整规格/计划快照；
所有校验均在模型或业务请求前执行，原r1/r2/r3对照不继承本次新授权。
"""
from pathlib import Path
import hashlib
import json
import subprocess

ORIGINAL='81dbbdd6bc479cb5b098abc7e24d6b710306563f'
CORRECTED='068c5e26422528e7af3812f01da21e0626bd8cf7'
CORRECTED_TREE='df3d80b355fbfc0e730fb306f7e12e75f1861545'
PHONE_ORIGINAL='1dd17b02cfc35082e93fbfc31b0ef84ddd547e90'
SPEC_PATH='docs/superpowers/specs/2026-10-24-ag06-control-correctness-baseline.md'
SPEC_SHA='c6e1f34bcaadfbc952ddb9e2b4787afddf455c5125f1e9026533427ca3afb619'
PLAN_PATH='tests/fixtures/ag06-latency-resources/control-correctness-implementation-frozen.md'
PLAN_SHA='2a9d1a0b83f9b27faca24e0912d7487a11ea96984a2e6924e1f82b6ffb8c6627'
PATCH_PATH='docs/verification/ag06-latency-resources/ag06-08/control-correctness-proposal-r1.patch'
PATCH_SHA='69568f2887f7062df7919c00c1da5692095564ff9a92bcdac682ae91d1e76c59'
AUTH_PATH='.runtime/acceptance/ag06-latency-resources/ag06-08/control-correctness-authorized-r1/authorization.json'
"""以上是本次明确批准的精确身份；不是可配置白名单，不能用于任意后续对照。"""


def _sha(raw):
    """按完整字节计算身份；不以规范化文本掩盖规格或授权变化。"""
    return hashlib.sha256(raw).hexdigest()


def _git(root,*args):
    """只读明确仓库Git对象，错误只给稳定类型，不输出命令正文或私有信息。"""
    process=subprocess.run(['git','-C',str(root),*args],capture_output=True)
    if process.returncode:raise ValueError('共同正确性对照Git证据不可读取')
    return process.stdout


def make_control_correction_binding(root,manifest):
    """从固定批准记录建立冻结绑定；缺失/未批准/越界授权或全文漂移立即拒绝。

    输入为当前Agent仓根与已加载清单，输出只含摘要和固定Git身份的公开绑定。
    没有网络、副作用或补签摘要；只允许这次已经批准的单文件正确性修复。
    """
    root=Path(root).resolve()
    try:
        raw=(root/AUTH_PATH).read_bytes();authorization=json.loads(raw)
        expected={'control_correction_specification':{'path':SPEC_PATH,'sha256':SPEC_SHA},
            'control_correction_plan':{'path':PLAN_PATH,'sha256':PLAN_SHA}}
        # 同时核原规范文件和批准时的完整快照，动态计划的状态回写不改变验收输入。
        for key,entry in expected.items():
            if manifest['files'].get(key)!=entry or _sha((root/entry['path']).read_bytes())!=entry['sha256']:
                raise ValueError('共同正确性补充全文绑定漂移')
        parent=(root/AUTH_PATH).parent
        if (_sha((parent/'approved-specification.md').read_bytes())!=SPEC_SHA
                or _sha((parent/'approved-plan.md').read_bytes())!=PLAN_SHA):
            raise ValueError('共同正确性批准快照漂移')
        if not isinstance(authorization,dict):raise ValueError('共同正确性授权必须是对象')
        if (manifest.get('control')!={'agent':CORRECTED,'phone':PHONE_ORIGINAL}
                or authorization.get('phone_control')!=PHONE_ORIGINAL
                or authorization.get('status')!='approved'
                or authorization.get('answer')!='批准仅修复共同对照并继续必需验收（推荐）'
                or authorization.get('original_agent_control')!=ORIGINAL
                or authorization.get('corrected_agent_control')!=CORRECTED
                or authorization.get('approved_specification_sha256')!=SPEC_SHA
                or authorization.get('approved_plan_sha256')!=PLAN_SHA
                or any(authorization.get(key) is not False for key in ('criteria_changed','local_gate_waived','merge_authorized'))):
            raise ValueError('共同正确性授权缺失或范围不符')
    except (OSError,KeyError,TypeError,json.JSONDecodeError) as error:
        raise ValueError('共同正确性批准证据缺失或非法') from error
    return {'authorization_path':AUTH_PATH,'authorization_sha256':_sha(raw),'original_agent_control':ORIGINAL,
        'corrected_agent_control':CORRECTED,'corrected_tree':CORRECTED_TREE,'patch_sha256':PATCH_SHA,
        'specification_sha256':SPEC_SHA,'approved_plan_sha256':PLAN_SHA}


def validate_control_correction(frozen,manifest):
    """核对新对照是原master直接子提交、全树仅一文件变化且与候选补丁完全一致。

    旧对照不接受夹带新授权；新对照必须逐项真实读取Git对象和原批准证据。
    检出CRLF不参与补丁计算，按Git blob规范字节校验，不重签原补丁摘要。
    """
    proof=frozen.get('control_correction_authorization')
    if manifest['control']['agent']!=CORRECTED:
        if proof is not None:raise ValueError('共同正确性授权不能移用于其他对照')
        return
    try:root=Path(frozen['repository_roots']['agent']).resolve()
    except (KeyError,TypeError) as error:raise ValueError('共同正确性源码仓库缺失') from error
    if proof!=make_control_correction_binding(root,manifest):raise ValueError('共同正确性冻结证据漂移')
    if (_git(root,'rev-list','--parents','-n','1',CORRECTED).decode().split()!=[CORRECTED,ORIGINAL]
            or _git(root,'rev-parse',CORRECTED+'^{tree}').decode().strip()!=CORRECTED_TREE
            or _git(root,'diff','--name-only',ORIGINAL,CORRECTED).decode().splitlines()!=['conversation/task_store.py']):
        raise ValueError('共同正确性对照父提交或完整树不符')
    candidate=frozen['sources']['candidate']['agent']
    patch=_git(root,'show',candidate+':'+PATCH_PATH)
    if _sha(patch)!=PATCH_SHA:raise ValueError('共同正确性规范补丁漂移')
    # 原patch来自候选修复，Git索引头/行号可因此前快照优化不同；实际删增代码必须
    # 原样施加于master且仅出现一次，不能从相近注释或方法名猜测等价修复。
    removed=b''.join(line[1:] for line in patch.splitlines(keepends=True) if line.startswith(b'-') and not line.startswith(b'---'))
    added=b''.join(line[1:] for line in patch.splitlines(keepends=True) if line.startswith(b'+') and not line.startswith(b'+++'))
    original=_git(root,'show',ORIGINAL+':conversation/task_store.py')
    corrected=_git(root,'show',CORRECTED+':conversation/task_store.py')
    current=_git(root,'show',candidate+':conversation/task_store.py')
    if (not removed or not added or original.count(removed)!=1
            or original.replace(removed,added)!=corrected or current.count(added)!=1):
        raise ValueError('共同正确性对照或候选没有同一精确修复')
