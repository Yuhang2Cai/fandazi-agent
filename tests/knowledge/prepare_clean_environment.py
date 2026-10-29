"""AG08 干净依赖前置：记录已运行环境版本作为约束，新建不继承系统包的私有虚拟环境。

约束文件不会请求安装所有历史包；实际安装入口仍是候选 requirements.txt。安装失败保留，
不能用已有 Anaconda 包补洞后宣称声明依赖完整。
"""
import hashlib
import importlib.metadata
import json
from pathlib import Path
import subprocess
import sys
from tests.knowledge.private_mysql import ROOT


def main():
    """创建全新任务环境并保存解释器、候选声明与版本约束；不修改全局 pip 或共享环境。"""
    target=ROOT/'clean-python-r1'
    if target.exists():raise RuntimeError('已有环境证据，不能覆盖')
    rows={dist.metadata['Name'].lower():dist.version for dist in importlib.metadata.distributions() if dist.metadata.get('Name')}
    constraints=ROOT/'clean-python-r1-constraints.txt'
    with constraints.open('x',encoding='utf-8') as stream:
        stream.write('# 本机已运行版本约束；不代表所有条目都属于服务依赖。\n')
        stream.write(''.join(name+'=='+version+'\n' for name,version in sorted(rows.items())))
    requirements=ROOT/'agent-runtime-r14/requirements.txt'
    result=subprocess.run([sys.executable,'-m','venv',str(target)],capture_output=True,timeout=90)
    (ROOT/'clean-python-r1-create.log').write_bytes(result.stdout+result.stderr)
    with (ROOT/'clean-python-r1-freeze.json').open('x',encoding='utf-8') as stream:
        json.dump(dict(python=sys.version,system_site_packages=False,create_exit_code=result.returncode,
            requirements_sha256=hashlib.sha256(requirements.read_bytes()).hexdigest(),
            constraints_sha256=hashlib.sha256(constraints.read_bytes()).hexdigest(),
            role='先验证当前候选声明依赖；最终源码冻结后仍需核对适用性'),stream,ensure_ascii=False,indent=2)
    result.check_returncode();print(json.dumps(dict(created=str(target),system_site_packages=False)))


if __name__=='__main__':
    main()
