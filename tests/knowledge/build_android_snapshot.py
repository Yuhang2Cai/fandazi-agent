"""AG08 既有客户端的精确隔离构建：从固定 Phone 提交导出 Android，不修改开发工作树或设备。

模型资源只通过仓库已有校验脚本从已授权本机来源导入。新 APK 使用本任务后端；
构建不安装、不新增模拟器，所有摘要、命令、退出码和磁盘信息保存在本任务证据目录。
"""
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile

from tests.knowledge.private_mysql import ROOT


def main(attempt='r1'):
    """核对客户端未变后导出固定提交；任一步失败即保存结果，不拿旧 APK 冒充新产物。"""
    source = Path('D:/project/phone-agent/.worktrees/codex/ag08-knowledge-qa')
    revision = 'afa44da6826c07b33a06ece4d3797082904aaa23'
    if attempt not in {'r1','r2'}:
        raise ValueError('未登记隔离构建轮次')
    target = Path('C:/ag08-build/android-'+attempt)
    evidence = ROOT / ('android-build-'+attempt)
    if target.exists() or evidence.exists():
        raise RuntimeError('隔离候选或证据已存在，禁止覆盖')
    # Android 没有本任务产品改动才允许使用原提交；未跟踪源码也不能悄悄漏掉。
    changed = subprocess.check_output(['git', 'status', '--porcelain', '--', 'android-app', 'scripts/Import-RedBookAsr.ps1'], cwd=source)
    if changed.strip():
        raise RuntimeError('客户端源码存在未提交变化，须重新冻结')
    archive = subprocess.check_output(['git', 'archive', revision, 'android-app', 'scripts/Import-RedBookAsr.ps1'], cwd=source)
    evidence.mkdir(); target.mkdir(parents=True)
    facts = dict(source=str(source), revision=revision, destination=str(target), files={}, disk_free_before=shutil.disk_usage('C:/').free)
    with tarfile.open(fileobj=io.BytesIO(archive)) as package:
        for member in package.getmembers():
            if not member.isfile():
                continue
            destination = (target / member.name).resolve()
            if not destination.is_relative_to(target.resolve()):
                raise RuntimeError('归档路径越出隔离目录')
            content = package.extractfile(member).read()
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(content)
            facts['files'][member.name] = hashlib.sha256(content).hexdigest()
    (evidence / 'source-manifest.json').write_text(json.dumps(facts, ensure_ascii=False, indent=2), 'utf-8')
    environment = dict(os.environ, JAVA_HOME='C:/Users/caid0/.jdks/ms-17.0.17', ANDROID_HOME='C:/Users/caid0/AppData/Local/Android/Sdk')
    environment['PATH'] = environment['JAVA_HOME'] + '/bin;' + environment['PATH']
    # 沿用已验证带Get-FileHash的当前PowerShell，避免旧powershell继承不兼容模块路径。
    powershell = shutil.which('pwsh')
    if not powershell:
        raise RuntimeError('当前PowerShell运行时不可用')
    commands = [
        [powershell, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(target / 'scripts/Import-RedBookAsr.ps1'), '-IncludeLocalModel'],
        [str(target / 'android-app/gradlew.bat'), '--no-daemon', '--max-workers=1', ':app:assembleDebug',
         '-PdebugApiBaseUrl=http://10.0.2.2:19380/api/', '-Pag03TaskLifecycleEnabled=true', '-Pag04GoalRecoveryEnabled=true'],
    ]
    results = []
    # 单进程顺序运行导入与构建，日志不覆盖；首次失败不会启动后续步骤。
    for index, command in enumerate(commands):
        with (evidence / ('step-' + str(index) + '.log')).open('xb') as log:
            outcome = subprocess.run(command, cwd=target / 'android-app', env=environment, stdout=log, stderr=subprocess.STDOUT,
                                     creationflags=subprocess.CREATE_NO_WINDOW)
        results.append(dict(command=command, exit_code=outcome.returncode))
        (evidence / 'steps.json').write_text(json.dumps(results, ensure_ascii=False, indent=2), 'utf-8')
        if outcome.returncode:
            return outcome.returncode
    apk = target / 'android-app/app/build/outputs/apk/debug/app-debug.apk'
    result = dict(exit_code=0, apk=str(apk), apk_sha256=hashlib.sha256(apk.read_bytes()).hexdigest(),
                  bytes=apk.stat().st_size, disk_free_after=shutil.disk_usage('C:/').free,
                  validation='仅构建通过，尚未安装/UI验收，不得清理最近可用包')
    (evidence / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), 'utf-8')
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    import argparse
    parser=argparse.ArgumentParser(description='新目录构建原客户端，失败证据不覆盖')
    parser.add_argument('--attempt',default='r1')
    raise SystemExit(main(parser.parse_args().attempt))
