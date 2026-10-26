"""私有文件边界的负例；防止运维状态写入越界、截断或覆盖失败证据。"""
import json
import os

import pytest

from operations.local_files import read_json,atomic_json,LIMIT


@pytest.mark.parametrize('raw',[b'{"same":1,"same":2}',b'{"v":NaN}',b'[]',b'private secret'],
                         ids=['duplicate','nonfinite','array','invalid'])
def test_ambiguous_or_invalid_json_rejected(tmp_path,raw):
    """重复键/非JSON数字/错误结构不被最后一值规则偷偷接受。"""
    path=tmp_path/'state.json';path.write_bytes(raw)
    with pytest.raises(ValueError,match='invalid_local_json'):read_json(path)


def test_oversize_preserves_old_state_and_temp_cleanup(tmp_path):
    """超限写入发生在替换前，旧状态和临时文件清理可核对。"""
    path=tmp_path/'state.json';atomic_json(path,{'old':True})
    with pytest.raises(ValueError,match='budget'):atomic_json(path,{'new':'x'*LIMIT})
    assert read_json(path)=={'old':True} and len(list(tmp_path.iterdir()))==1
    with path.open('wb') as stream:stream.truncate(LIMIT+1)
    with pytest.raises(ValueError,match='budget'):read_json(path)


def test_hardlink_rejected_for_reads_and_writes(tmp_path):
    """同内容硬链接仍可能归另一个任务，读取/替换都不能悄悄接受。"""
    original=tmp_path/'original.json';original.write_text('{}','utf-8')
    link=tmp_path/'link.json';os.link(original,link)
    with pytest.raises(ValueError,match='link'):read_json(link)
    with pytest.raises(ValueError,match='link'):atomic_json(link,{'new':True})
    assert json.loads(original.read_bytes())=={}
