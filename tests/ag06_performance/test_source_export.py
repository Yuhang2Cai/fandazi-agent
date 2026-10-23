"""正式矩阵源码导出反例：Windows换行配置及未提交文件不能污染精确候选。"""
from pathlib import Path
import subprocess
import pytest
from tests.ag06_performance import runner


def test_source_export_matches_git_blob_even_when_repository_requests_crlf(tmp_path):
    """真实临时Git库开启autocrlf，归档仍须保留Git blob LF，并拒绝混入未提交源码。"""
    assert hasattr(runner,'export_source'),'缺少逐Git blob核对的规范源码导出'
    repo=tmp_path/'repo';repo.mkdir()
    subprocess.run(['git','init','-q',str(repo)],check=True)
    subprocess.run(['git','-C',str(repo),'config','core.autocrlf','true'],check=True)
    (repo/'main.py').write_bytes(b'value = 1\r\n')
    subprocess.run(['git','-C',str(repo),'add','main.py'],check=True)
    tree=subprocess.check_output(['git','-C',str(repo),'write-tree'],text=True).strip()
    (repo/'main.py').write_bytes(b'value = 99\r\n');(repo/'hidden.py').write_bytes(b'not_committed = True\r\n')
    destination=runner.export_source(repo,tree,tmp_path/'source',tmp_path/'source.json')
    assert (destination/'main.py').read_bytes()==b'value = 1\n'
    assert not (destination/'hidden.py').exists()
    # 已有隔离目录不得被后续归档覆盖，包括失败证据目录。
    with pytest.raises(FileExistsError):runner.export_source(repo,tree,destination,tmp_path/'again.json')


def test_canonical_observation_patch_ignores_checkout_crlf_configuration(tmp_path):
    """归档无.git但父库开启CRLF时，固定LF补丁也须精确应用，不能漂移观测代码字节。"""
    import base64
    repo=tmp_path/'parent';repo.mkdir();subprocess.run(['git','init','-q',str(repo)],check=True)
    subprocess.run(['git','-C',str(repo),'config','core.autocrlf','true'],check=True)
    source=repo/'export';source.mkdir();(source/'sample.py').write_bytes(b'value = 1\n')
    patch=b'diff --git a/sample.py b/sample.py\n--- a/sample.py\n+++ b/sample.py\n@@ -1 +1 @@\n-value = 1\n+value = 2\n'
    encoded=tmp_path/'overlay.b64';encoded.write_bytes(base64.b64encode(patch))
    runner.apply_overlay(source,encoded)
    assert (source/'sample.py').read_bytes()==b'value = 2\n'
