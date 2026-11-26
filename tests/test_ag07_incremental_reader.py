"""有限增量消费测试：真实临时文件轮换/截断/重启，不连接数据库或模型。"""
from copy import deepcopy
import importlib
import json
from pathlib import Path

import pytest
from operations.events import make_event


START = '2026-10-27T00:00:00+00:00'
"""固定可统计窗口下界，过期事件不重新加入分母。"""


def reader():
    """缺模块指定断言，避免用导入失败冒充有意义红测。"""
    assert (Path(__file__).resolve().parents[1] / 'operations/reader.py').exists(), '缺少AG07增量消费实现'
    return importlib.import_module('operations.reader')


def write(path, rows, mode='w'):
    """写入真实UTF8事件行，用于模拟独占sink文件行为。"""
    with path.open(mode, encoding='utf-8') as output:
        for row in rows: output.write(json.dumps(row) + '\n')


def row():
    """创建合法但无业务正文的固定时间事件。"""
    return make_event('request', {'utcTime': START, 'status': 'ok'})


def test_append_restart_rotation_and_replay_have_one_identity(tmp_path):
    """重启用序列化游标，轮换同inode不重读；新文件重放同事件也不重复计算。"""
    api=reader();path=tmp_path/'events.jsonl';first=row();second=row();third=row()
    write(path,[first]);a=api.read_incremental(tmp_path,None,START)
    assert [x['eventId'] for x in a['records']]==[first['eventId']]
    state=json.loads(json.dumps(a['state']))
    write(path,[second],'a');b=api.read_incremental(tmp_path,state,START)
    assert [x['eventId'] for x in b['records']]==[second['eventId']]
    path.rename(tmp_path/'events.1.jsonl');write(path,[first,third])
    c=api.read_incremental(tmp_path,b['state'],START)
    assert [x['eventId'] for x in c['records']]==[third['eventId']]
    assert c['duplicate_events']==1 and c['bytes_read']<=2*1024*1024
    assert api.read_incremental(tmp_path,c['state'],START)['records']==[]


def test_same_file_rewrite_larger_than_previous_offset_detected(tmp_path):
    """同inode截断后快速长回原大小，旧尾部锚点变化仍须发现，不能只比较size。"""
    api=reader();path=tmp_path/'events.jsonl';write(path,[row()]);a=api.read_incremental(tmp_path,None,START)
    new=[row(),row()];write(path,new);b=api.read_incremental(tmp_path,a['state'],START)
    assert len(b['records'])==2 and b['resets']==1


def test_partial_line_waits_and_budget_reports_lag(tmp_path):
    """未写完的行保留游标，满预算显式lag，不能截尾后宣称全部观测。"""
    api=reader();path=tmp_path/'events.jsonl';one=row();encoded=json.dumps(one)+'\n'
    path.write_text(encoded[:30],encoding='utf-8');a=api.read_incremental(tmp_path,None,START)
    assert a['records']==[] and a['lag'] is True
    path.write_text(encoded,encoding='utf-8');b=api.read_incremental(tmp_path,a['state'],START)
    assert len(b['records'])==1
    write(path,[row() for _ in range(8)],'a')
    c=api.read_incremental(tmp_path,b['state'],START,max_bytes=2048)
    assert c['bytes_read']<=2048 and c['lag'] is True


def test_corrupt_line_and_conflicting_id_refuse_statistics(tmp_path):
    """非法JSON或同ID不同事实不能静默跳过形成好看的成功率。"""
    api=reader();path=tmp_path/'events.jsonl';path.write_text('{broken}\n',encoding='utf-8')
    with pytest.raises(ValueError,match='invalid_event_json'):api.read_incremental(tmp_path,None,START)
    one=row();write(path,[one]);a=api.read_incremental(tmp_path,None,START)
    changed=deepcopy(one);changed['status']='error';write(path,[changed],'a')
    with pytest.raises(ValueError,match='event_identity_conflict'):api.read_incremental(tmp_path,a['state'],START)


def test_oversize_line_and_state_rejected(tmp_path):
    """单行与状态都有硬上限，不能无限读入或恢复任意游标。"""
    api=reader();(tmp_path/'events.jsonl').write_bytes(b'x'*8193)
    with pytest.raises(ValueError,match='event_line_too_large'):api.read_incremental(tmp_path,None,START)
    with pytest.raises(ValueError,match='invalid_reader_state'):api.read_incremental(tmp_path,{'version':'foreign'},START)


def test_parent_reparse_guard_cannot_be_skipped(tmp_path,monkeypatch):
    """模拟平台junction属性，父路径重解析也拒绝，不只检查末级文件。"""
    api=reader();root=tmp_path/'owned';root.mkdir();write(root/'events.jsonl',[row()])
    original=Path.is_junction
    monkeypatch.setattr(Path,'is_junction',lambda path:path==tmp_path or original(path))
    with pytest.raises(ValueError,match='reader_path_link'):api.read_incremental(root,None,START)
