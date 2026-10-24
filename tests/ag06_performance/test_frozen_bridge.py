"""受信桥必须读取冻结Git字节，防工作区换行或未提交内容污染双方归档。"""
from pathlib import Path
import subprocess
import pytest
from tests.ag06_performance import runner


def test_worktree_crlf_or_modified_bridge_cannot_replace_frozen_git_blob(tmp_path):
    """Git中LF、工作区CRLF且内容另改时，归档桥仍必须是指定提交的原文件。"""
    assert hasattr(runner,'frozen_bridge_bytes'),'准备器缺少冻结测试桥读取'
    subprocess.run(['git','init','-q',str(tmp_path)],check=True)
    target=tmp_path/'Bridge.java';target.write_bytes(b'original\n')
    subprocess.run(['git','-C',str(tmp_path),'-c','core.autocrlf=false','add','Bridge.java'],check=True)
    subprocess.run(['git','-C',str(tmp_path),'-c','user.name=AG06','-c','user.email=ag06@example.invalid','commit','-qm','fixture'],check=True)
    revision=subprocess.check_output(['git','-C',str(tmp_path),'rev-parse','HEAD'],text=True).strip()
    target.write_bytes(b'changed-worktree\r\n')
    assert runner.frozen_bridge_bytes(tmp_path,revision,'Bridge.java')==b'original\n'
