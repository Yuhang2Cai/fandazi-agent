"""AG07配对发布只读验证：精确产物、双仓/契约/配置/迁移及自有单实例身份。

不运行shell、不启动服务、不读取秘密值。返回不可变计划仅供受信部署器再次核验后使用。
"""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import stat
from operations.reader import _safe_path


AG06_COMMITS = {'agent':'8eed53203441a4c72a0ff624a094bad8d871a529',
                'spring':'e6877e2fe838ac20c7f2ac2eeaae0f09883b2a34'}
"""仅已修复B01/B02的双仓master作为本次回退基线，旧实验分支不能替代。"""
FIELDS = frozenset(('schema_version','release_id','previous_release','owner','sources','artifacts',
                    'contracts_sha256','config_sha256','flags','migrations','runtime','secret_names','targets'))
"""发布清单不接受命令、秘密正文或隐式默认目标，新增字段必须先变更契约。"""


def digest(value):
    """对公开结构做确定摘要；非有限数拒绝，不能把不同配置混作同一次发布。"""
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def _hex(value, length):
    """仅接受完整小写十六进制身份，不接受短SHA或模糊前缀。"""
    return isinstance(value,str) and re.fullmatch('[0-9a-f]{'+str(length)+'}',value) is not None


@dataclass(frozen=True)
class CheckedRelease:
    """不可变规范JSON保存本次检查输入；部署前仍须重新读取目标与文件身份。"""
    encoded: bytes
    observed_sha256: str

    def manifest(self):
        """返回独立副本，调用者改副本不会改变已检查计划。"""
        return json.loads(self.encoded)


def _artifact(root, item, extension):
    """同一只读句柄计算完整产物SHA，拒绝越界、链接、空文件和读取期间变化。"""
    if not isinstance(item,dict) or set(item)!={'file','sha256','size'}:
        raise ValueError('invalid_artifact_fields')
    name=item['file']
    if (not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9_.-]+\.'+extension,name)
            or '..' in name or not _hex(item['sha256'],64)
            or type(item['size']) is not int or not 0<item['size']<=2*1024**3):
        raise ValueError('invalid_artifact_identity')
    path=root/name;_safe_path(path)
    if path.resolve().parent!=root:raise ValueError('artifact_path_escape')
    before=path.stat()
    identity=lambda row:(row.st_dev,row.st_ino,row.st_size,row.st_mtime_ns)
    if not stat.S_ISREG(before.st_mode) or before.st_nlink!=1 or before.st_size!=item['size']:
        raise ValueError('artifact_size_or_link')
    hasher=hashlib.sha256()
    with path.open('rb') as stream:
        if identity(os.fstat(stream.fileno()))!=identity(before):raise ValueError('artifact_changed')
        for block in iter(lambda:stream.read(1024*1024),b''):hasher.update(block)
        if identity(os.fstat(stream.fileno()))!=identity(before):raise ValueError('artifact_changed')
    if identity(path.stat())!=identity(before) or hasher.hexdigest()!=item['sha256']:
        raise ValueError('artifact_digest_mismatch')


def validate_release(manifest, observed):
    """验证整对应用而非单边成功；observed必须由受信本机观察器取得，错误抛ValueError。"""
    if not isinstance(manifest,dict) or set(manifest)!=FIELDS or type(manifest['schema_version']) is not int or manifest['schema_version']!=1:
        raise ValueError('invalid_release_fields')
    expected_observed={'artifact_root','sources','targets','contracts_sha256','config_sha256',
                       'migrations','runtime','flags','secret_presence','previous_release'}
    if not isinstance(observed,dict) or set(observed)!=expected_observed:
        raise ValueError('incomplete_observed_identity')
    for field in ('release_id','previous_release'):
        if not isinstance(manifest[field],str) or not re.fullmatch('[a-z0-9][a-z0-9-]{0,63}',manifest[field]):
            raise ValueError('invalid_release_id')
    if manifest['owner']!='ag07-20261027' or manifest['previous_release']!=observed['previous_release']:
        raise ValueError('unowned_or_unknown_previous')
    roles={'agent','spring'}
    for field in ('sources','artifacts','flags','migrations','targets'):
        if not isinstance(manifest[field],dict) or set(manifest[field])!=roles:
            raise ValueError('incomplete_pair')
    for role, source in manifest['sources'].items():
        if not isinstance(source,dict) or set(source)!={'commit','tree'} or not all(_hex(v,40) for v in source.values()):
            raise ValueError('invalid_source_identity')
        if manifest['release_id']=='ag06-stable' and source['commit']!=AG06_COMMITS[role]:
            raise ValueError('unsafe_rollback_baseline')
    for field in ('sources','targets','contracts_sha256','config_sha256','migrations','runtime','flags'):
        if manifest[field]!=observed[field]:raise ValueError('observed_'+field+'_mismatch')
    if not all(_hex(manifest[k],64) for k in ('contracts_sha256','config_sha256')):
        raise ValueError('invalid_contract_or_config')
    # 协议能力与目标恢复成对开启；准入单实例限制不能被副本或另一侧配置绕过。
    flags=manifest['flags']
    for role in roles:
        values=flags[role]
        if (not isinstance(values,dict) or set(values)!={'task_lifecycle','goal_recovery','admission'}
                or any(type(v) is not bool for v in values.values())
                or values['goal_recovery'] and not values['task_lifecycle']):
            raise ValueError('invalid_protocol_flags')
    if flags['agent']!=flags['spring']:raise ValueError('unpaired_protocol_flags')
    if manifest['release_id']!='ag06-stable' and not flags['agent']['admission']:
        raise ValueError('candidate_admission_required')
    for role,target in manifest['targets'].items():
        if (not isinstance(target,dict) or set(target)!={'owner','name','host','port','replicas','identity'}
                or target['owner']!=manifest['owner'] or target['name']!='ag07-'+role
                or target['host']!='127.0.0.1' or target['port']!=(18074 if role=='agent' else 18073)
                or type(target['replicas']) is not int or target['replicas']!=1
                or not isinstance(target['identity'],str) or not 1<=len(target['identity'])<=150):
            raise ValueError('invalid_owned_target')
    # 迁移仅接受已观察的完整路径/摘要清单；本版不能偷偷加入新业务schema。
    for rows in manifest['migrations'].values():
        if not isinstance(rows,list) or len(rows)>256:raise ValueError('invalid_migrations')
        seen=set()
        for row in rows:
            if (not isinstance(row,dict) or set(row)!={'path','sha256'} or not isinstance(row['path'],str)
                    or not re.fullmatch('[A-Za-z0-9_./-]+',row['path']) or '..' in row['path']
                    or row['path'].startswith('/') or row['path'] in seen or not _hex(row['sha256'],64)):
                raise ValueError('invalid_migration_identity')
            seen.add(row['path'])
    runtime=manifest['runtime']
    if not isinstance(runtime,dict) or set(runtime)!={'python','jdk','images'}:
        raise ValueError('invalid_runtime')
    if not all(isinstance(runtime[k],str) and re.fullmatch('[0-9.]+',runtime[k]) for k in ('python','jdk')):
        raise ValueError('invalid_toolchain')
    if not isinstance(runtime['images'],dict) or not runtime['images'] or any(
            not isinstance(v,str) or not v.startswith('sha256:') or not _hex(v[7:],64) for v in runtime['images'].values()):
        raise ValueError('unpinned_image')
    names=manifest['secret_names']
    if (not isinstance(names,list) or not names or len(names)>32
            or any(not isinstance(n,str) or not re.fullmatch('[A-Z][A-Z0-9_]{0,63}',n) for n in names)
            or len(names)!=len(set(names))
            or observed['secret_presence']!={n:True for n in names}
            or any(type(v) is not bool for v in observed['secret_presence'].values())):
        raise ValueError('secret_missing_or_value_exposed')
    if not isinstance(observed['artifact_root'],str):raise ValueError('artifact_root_required')
    root=Path(observed['artifact_root']);_safe_path(root)
    if not root.is_absolute() or not root.is_dir():raise ValueError('artifact_root_required')
    root=root.resolve()
    for role,extension in [('agent','zip'),('spring','jar')]:_artifact(root,manifest['artifacts'][role],extension)
    encoded=json.dumps(manifest,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
    return CheckedRelease(encoded,digest(observed))
