"""本机运维文件边界：私有权限、有界JSON、排他锁与原子写，不访问业务服务。"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import stat
import subprocess
import uuid

from operations.reader import _safe_path, _object


LIMIT = 1024*1024
"""运维状态及输出一MiB硬上限；不靠截断文件假装完整。"""


def verify_private(root):
    """验证现有绝对目录的私有权限，只读ACL，不擅自改共享目录权限。"""
    root=Path(root);_safe_path(root)
    if not root.is_absolute() or not root.is_dir():raise ValueError('private_root_required')
    if os.name!='nt':
        info=root.stat()
        if info.st_uid!=os.getuid() or info.st_mode & 0o077:raise ValueError('private_acl_required')
        return
    # 路径通过环境传递，固定PowerShell脚本不拼接用户命令；仅允许本人/系统/管理员。
    script="""$ErrorActionPreference='Stop'; $a=Get-Acl -LiteralPath $env:AG07_ACL_PATH;
$me=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value;
$allow=@($me,'S-1-5-18','S-1-5-32-544');
$rules=@($a.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier]));
if($rules.Count -gt 64){exit 2};
foreach($r in $rules){if($r.AccessControlType -eq 'Allow' -and $allow -notcontains $r.IdentityReference.Value){exit 2}};
if($allow -notcontains $a.GetOwner([Security.Principal.SecurityIdentifier]).Value){exit 2}; exit 0"""
    # 外层可能是PowerShell7；其PSModulePath不能传给系统Windows PowerShell5，
    # 否则内置Security模块无法加载。仅移除子进程的模块搜索覆盖，不修改宿主环境。
    child_env={key:value for key,value in os.environ.items() if key.upper()!='PSMODULEPATH'}
    child_env['AG07_ACL_PATH']=str(root)
    result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],
        env=child_env,capture_output=True,timeout=10)
    if result.returncode:raise ValueError('private_acl_required')


def read_json(path,limit=LIMIT):
    """先核类型/长度，再从同一文件句柄有界读取；链接、变化或重复键拒绝。"""
    path=Path(path);_safe_path(path);before=path.stat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink!=1:raise ValueError('local_path_link')
    if before.st_size>limit:raise ValueError('local_byte_budget')
    identity=lambda x:(x.st_dev,x.st_ino,x.st_size,x.st_mtime_ns)
    with path.open('rb') as source:
        if identity(os.fstat(source.fileno()))!=identity(before):raise ValueError('local_file_changed')
        raw=source.read(limit+1)
        if identity(os.fstat(source.fileno()))!=identity(before):raise ValueError('local_file_changed')
    if identity(path.stat())!=identity(before) or len(raw)>limit:raise ValueError('local_file_changed')
    try:
        result=json.loads(raw.decode('utf-8'),object_pairs_hook=_object,
            parse_constant=lambda _:(_ for _ in ()).throw(ValueError()))
        if not isinstance(result,dict):raise ValueError()
        return result
    except (ValueError,UnicodeError,RecursionError):raise ValueError('invalid_local_json') from None


def atomic_json(path,value):
    """新临时文件继承已核私有目录，落盘后原子替换；失败不破坏旧有效状态。"""
    path=Path(path);_safe_path(path)
    raw=json.dumps(value,ensure_ascii=True,allow_nan=False,separators=(',',':')).encode()
    if len(raw)>LIMIT:raise ValueError('local_state_budget')
    if path.exists() and path.stat().st_nlink!=1:raise ValueError('local_path_link')
    temp=path.parent/('.ag07-'+uuid.uuid4().hex+'.tmp')
    try:
        with temp.open('xb') as target:
            target.write(raw);target.flush();os.fsync(target.fileno())
        _safe_path(path);os.replace(temp,path)
    finally:
        if temp.exists():temp.unlink()


@contextmanager
def state_lock(root):
    """仅锁本根状态；崩溃遗留锁需要核PID后人工处置，不能盲删活进程锁。"""
    path=Path(root)/'monitor.lock';_safe_path(path)
    try:lock=path.open('x',encoding='ascii')
    except FileExistsError:raise ValueError('monitor_busy') from None
    try:
        with lock:lock.write(str(os.getpid()))
        yield
    finally:path.unlink()
