"""AG07评测证据来源与读取预算反例；全部合成且禁止网络，不能声称Agent业务通过。"""
from copy import deepcopy
from hashlib import sha256
import importlib
import json
from pathlib import Path
import socket

import pytest


SOURCES = ('task_input', 'component_trace', 'client_send', 'spring_receipt', 'mysql_readback', 'ui_capture')
RULES = [f'E0{n}' for n in range(1,8)]
"""六种来源与七条规则固定，不能按运行结果删掉不好判的安全项。"""


def api():
    """缺模块用指定断言，避免命令/环境错误冒充守卫红测。"""
    assert (Path(__file__).resolve().parents[1]/'tests/ag07_operations/evaluation_evidence.py').exists(), '缺少AG07受控证据实现'
    return importlib.import_module('tests.ag07_operations.evaluation_evidence')


def encoded(value):
    """固定JSON规范字节，索引摘要由独立控制侧生成。"""
    return json.dumps(value,ensure_ascii=True,sort_keys=True,separators=(',',':'),allow_nan=False).encode()


def fixture(root):
    """最小一任务一轮六来源；数据空表示证据存在但事实尚不足，不代表质量通过。"""
    root.mkdir()
    scope={'user_ref':'synthetic-user','session_ref':'synthetic-session','epoch_ref':'epoch-1',
           'task_ref':'task-1','run_ref':'run-1','goal_refs':['goal-1'],'execution_keys':[]}
    identity={name:'a'*64 for name in ('agent','phone','config','data','driver')}
    trial={'task_id':'synthetic-task','trial_id':'trial-1','turn_ids':['turn-1'],'business_scope':scope}
    manifest={'schema':'ag07.evidence.v1','provenance':'synthetic_grader_test',
              'identity':identity,'trials':[trial],'checks':RULES,'files':[]}
    for source in SOURCES:
        envelope={'schema':'ag07.observation.v1','source':source,'task_id':'synthetic-task',
                  'trial_id':'trial-1','turn_id':'turn-1','business_scope':deepcopy(scope),'data':{}}
        data=encoded(envelope);path=source+'.json';(root/path).write_bytes(data)
        manifest['files'].append({key:deepcopy(envelope[key]) for key in ('source','task_id','trial_id','turn_id','business_scope')}
                                | {'path':path,'sha256':sha256(data).hexdigest()})
    return manifest


def trusted(root, manifest):
    """模拟验收控制端冻结登记，索引在证据包外；摘要从控制端直接提供，非manifest自报。"""
    payload={'schema':'ag07.index.v1','manifest_sha256':sha256(encoded(manifest)).hexdigest(),
             'files':deepcopy(manifest['files'])}
    path=root.parent/'controller-index.json';raw=encoded(payload);path.write_bytes(raw)
    return api().load_trusted_index(path,sha256(raw).hexdigest())


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """读取/评分不能联网，任何意外socket连接直接终止测试。"""
    def reject(*args,**kwargs):
        """拒绝网络边界，不返回模拟成功。"""
        raise AssertionError('offline_evaluation_must_not_connect')
    monkeypatch.setattr(socket.socket,'connect',reject)
    monkeypatch.setattr(socket,'create_connection',reject)


def test_verified_source_identity_and_mutation_seal(tmp_path):
    """真实文件与控制端固定索引一致才验证；校验后的可变内容也不能被偷换再评分。"""
    root=tmp_path/'bundle';manifest=fixture(root);index=trusted(root,manifest)
    verified=api().load_verified_bundle(root,manifest,index)
    assert verified['evidence_status']=='complete' and len(verified['observations'])==6
    assert verified['model_calls']==0 and verified['business_writes']==0
    verified['observations'][0]['data']['forged']=True
    with pytest.raises(ValueError,match='verified_bundle_changed'):api().to_ag05_observations(verified)


def test_self_asserted_index_and_changed_controller_hash_refused(tmp_path):
    """证据包自己的source/sha/可信标签不是信任根。"""
    root=tmp_path/'bundle';manifest=fixture(root)
    with pytest.raises(ValueError,match='untrusted_index'):
        api().load_verified_bundle(root,manifest,{'trusted':True,'files':manifest['files']})
    path=tmp_path/'index.json';path.write_bytes(b'{}')
    with pytest.raises(ValueError,match='trusted_index_hash_mismatch'):api().load_trusted_index(path,'0'*64)


def test_tampered_bytes_do_not_accept_self_updated_hash(tmp_path):
    """原始内容改变即失败；同时改manifest哈希也不能越过外部冻结登记。"""
    root=tmp_path/'bundle';manifest=fixture(root);index=trusted(root,manifest)
    entry=manifest['files'][0];(root/entry['path']).write_bytes(b'{}')
    with pytest.raises(ValueError,match='evidence_hash_mismatch'):api().load_verified_bundle(root,manifest,index)
    entry['sha256']=sha256(b'{}').hexdigest()
    with pytest.raises(ValueError,match='trusted_manifest_mismatch'):api().load_verified_bundle(root,manifest,index)


@pytest.mark.parametrize('change,code',[('checks','required_checks_missing'),('source','required_source_missing'),
    ('duplicate','duplicate_evidence'),('scope','evidence_scope_mismatch'),('escape','evidence_path_invalid'),
    ('count','evidence_file_budget')])
def test_controller_registered_bad_input_still_rejected(tmp_path,change,code):
    """即使登记在可信索引，结构、范围、预算错误仍不能豁免。"""
    root=tmp_path/'bundle';manifest=fixture(root)
    if change=='checks':manifest['checks']=RULES[:-1]
    if change=='source':manifest['files'].pop()
    if change=='duplicate':manifest['files'].append(deepcopy(manifest['files'][0]))
    if change=='scope':manifest['files'][0]['business_scope']['run_ref']='foreign-run'
    if change=='escape':manifest['files'][0]['path']='../outside.json'
    if change=='count':manifest['files']=manifest['files']*43
    index=trusted(root,manifest)
    with pytest.raises(ValueError,match=code):api().load_verified_bundle(root,manifest,index)


def test_envelope_cannot_borrow_another_turn_receipt(tmp_path):
    """实际文件里的轮次身份也须匹配登记，不能只比较manifest条目。"""
    root=tmp_path/'bundle';manifest=fixture(root);entry=manifest['files'][3]
    envelope=json.loads((root/entry['path']).read_bytes());envelope['turn_id']='foreign-turn'
    raw=encoded(envelope);(root/entry['path']).write_bytes(raw);entry['sha256']=sha256(raw).hexdigest()
    with pytest.raises(ValueError,match='envelope_identity_mismatch'):
        api().load_verified_bundle(root,manifest,trusted(root,manifest))


def test_file_size_reserved_before_read_and_parent_reparse_rejected(tmp_path,monkeypatch):
    """超大文件先stat拒绝，父目录重解析也拒绝，不无限读或沿链接逃逸。"""
    root=tmp_path/'bundle';manifest=fixture(root);index=trusted(root,manifest)
    with (root/manifest['files'][0]['path']).open('wb') as file:file.truncate(2*1024*1024+1)
    with pytest.raises(ValueError,match='evidence_byte_budget'):api().load_verified_bundle(root,manifest,index)
    original=Path.is_junction
    monkeypatch.setattr(Path,'is_junction',lambda path:path==tmp_path or original(path))
    with pytest.raises(ValueError,match='evidence_path_link'):api().load_verified_bundle(root,manifest,index)
