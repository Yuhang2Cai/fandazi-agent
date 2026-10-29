"""AG08 兼容基线导出：从实施前固定提交逐文件读取，不切分支、不读取当前未提交内容。"""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile

from tests.knowledge.private_mysql import ROOT

BASE = '63d24939937f92643b333b2d281b9396d042d29c'
"""AG08 已登记的旧 Agent 版本；后续 master 移动不改变此次滚动兼容对照。"""


def main(kind):
    """导出运行闭包及不可变文件摘要；旧版本无 AG08 开关/正文补丁，不拿当前实现假扮旧版。"""
    source=Path(__file__).resolve().parents[2] if kind=='agent' else Path('D:/project/phone-agent/.worktrees/codex/ag08-knowledge-qa')
    commit=BASE if kind=='agent' else 'afa44da6826c07b33a06ece4d3797082904aaa23'
    label='compatibility-old-agent-r2' if kind=='agent' else 'compatibility-old-spring-r2'
    target=ROOT/label;target.mkdir(exist_ok=False)
    # r1逐行解析ls-tree遇中文路径转义而中止，原不完整目录保留。归档直接使用原文件名，不经shell解释。
    # Spring编译从兄弟contracts目录复制权威协议；r1漏导出导致启动明确失败，保留原产物并新建r2。
    command=['git','archive',commit]+([] if kind=='agent' else ['backend','data/seed','contracts'])
    archive=subprocess.check_output(command,cwd=source)
    files={}
    with tarfile.open(fileobj=io.BytesIO(archive)) as bundle:
        for member in bundle:
            if not member.isfile():continue
            name=member.name;relative=Path(name)
            if kind=='agent' and (relative.parts[0] in {'tests','docs'} or any(part.startswith('.') for part in relative.parts)):continue
            destination=(target/relative).resolve()
            if not destination.is_relative_to(target.resolve()):raise ValueError('归档路径越界')
            body=bundle.extractfile(member).read()
            destination.parent.mkdir(parents=True,exist_ok=True);destination.write_bytes(body)
            files[name]=hashlib.sha256(body).hexdigest()
    (ROOT/(label+'-manifest.json')).write_text(json.dumps(dict(commit=commit,destination=str(target),files=files),indent=2),'utf-8')
    print(json.dumps(dict(commit=commit,files=len(files))))


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='固定旧提交导出，不覆写历史失败目录')
    parser.add_argument('kind',choices=['agent','spring'])
    main(parser.parse_args().kind)
