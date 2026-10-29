"""AG08开发候选隔离快照：只复制明确编译输入与契约，不复制target、凭据或工作树管理文件。"""

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from tests.knowledge.private_mysql import ROOT


def main(attempt="r1"):
    """创建明确登记的独立源码目录并记录逐文件摘要；最终冻结仍需另行核对完整候选。"""
    # r17/r18 保留两次首败，r19 固定发布版本闭合，r20 固定安全召回边界修复；旧证据保持不可变。
    if attempt not in {"r1","r2","r3","r4","r5","r6","r7","r8","r9","r10","r11","r12","r13","r14","r15","r16","r17","r18","r19","r20"}:raise ValueError("候选轮次未登记")
    source=Path("D:/project/phone-agent/.worktrees/codex/ag08-knowledge-qa")
    destination=ROOT/("backend-runtime-"+attempt)
    if destination.exists():raise RuntimeError("隔离源码目录已存在，不覆盖")
    (destination/"backend").mkdir(parents=True)
    # 默认种子由运行时相对路径读取，必须与JAR一起闭合，不能靠开发工作区补文件。
    for relative in ("backend/src","contracts","data/seed"):
        shutil.copytree(source/relative,destination/relative)
    shutil.copyfile(source/"backend/pom.xml",destination/"backend/pom.xml")
    # 默认Maven集合包含目录图片脚本回归；精确快照必须携带它及唯一被导入模块，不能借开发区补文件。
    (destination/"scripts").mkdir()
    for name in ("Test-CatalogImages.py","Apply-CatalogImages.py"):
        shutil.copyfile(source/"scripts"/name,destination/"scripts"/name)
    files={str(path.relative_to(destination)).replace("\\","/"):hashlib.sha256(path.read_bytes()).hexdigest()
           for path in sorted(destination.rglob("*")) if path.is_file()}
    record=dict(role="开发真实链路隔离候选，非最终F3",source=str(source),destination=str(destination),
                head=subprocess.check_output(["git","rev-parse","HEAD"],cwd=source,text=True).strip(),files=files)
    (ROOT/("backend-runtime-"+attempt+"-manifest.json")).write_text(json.dumps(record,ensure_ascii=False,indent=2),"utf-8")
    print(json.dumps(dict(directory=str(destination),files=len(files))))


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description="创建不覆盖旧证据的后端源码快照")
    parser.add_argument("--attempt",default="r1")
    main(parser.parse_args().attempt)
