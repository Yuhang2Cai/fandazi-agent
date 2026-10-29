"""AG08运行候选源码快照：使用Git可见文件清单，隔离服务导入，不依赖开发目录后续改动。"""

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from tests.knowledge.private_mysql import ROOT


def main(attempt="r1"):
    """复制生产源文件及配置/迁移，排除测试、文档与私有环境；记录实际运行输入摘要。"""
    if attempt not in {"r1","r2","r3","r4","r5","r6","r7","r8","r9","r10","r11","r12","r13","r14","r15","r16","r17","r18","r19"}:raise ValueError("候选轮次未登记")
    source=Path(__file__).resolve().parents[2];destination=ROOT/("agent-runtime-"+attempt)
    if destination.exists():raise RuntimeError("运行源码快照已存在，禁止覆盖")
    listing=subprocess.check_output(["git","ls-files","-c","-o","--exclude-standard","-z"],cwd=source).decode("utf-8").split("\0")
    files={}
    for name in sorted(set(filter(None,listing))):
        relative=Path(name)
        # 文件按仓库清单而非手写模块白名单选取，避免漏掉goals等间接依赖；隐藏及文档测试目录不参与运行。
        if relative.parts[0] in {"tests","docs"} or any(part.startswith(".") for part in relative.parts):continue
        original=source/relative
        if not original.is_file():continue
        target=destination/relative;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(original,target)
        files[name]=hashlib.sha256(original.read_bytes()).hexdigest()
    if attempt in {'r4','r5','r6','r7','r8','r9','r10','r11','r12','r13','r14','r15','r16','r17','r18','r19'}:
        # 目标部署依赖的公开门控资料也属于运行闭包；逐文件复核旧清单，不复制任何私有环境文件。
        proof=json.loads((ROOT/'goal-deployment-r1/manifest.json').read_text('utf-8'))
        for name,digest in proof['supplemented'].items():
            original=source/name;target=destination/name
            if hashlib.sha256(original.read_bytes()).hexdigest()!=digest:raise ValueError('原门控资料变更，不能复用')
            target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(original,target);files[name]=digest
    (ROOT/("agent-runtime-"+attempt+"-manifest.json")).write_text(json.dumps(dict(source=str(source),destination=str(destination),
        head=subprocess.check_output(["git","rev-parse","HEAD"],cwd=source,text=True).strip(),files=files),ensure_ascii=False,indent=2),"utf-8")
    print(json.dumps(dict(directory=str(destination),files=len(files))))


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description="创建不覆盖旧证据的Agent源码快照")
    parser.add_argument("--attempt",default="r1")
    main(parser.parse_args().attempt)
