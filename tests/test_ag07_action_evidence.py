"""正式AG07入口的离线证据守卫；合成材料仅验证入口，不代表真实业务通过。"""
import hashlib
import json
from pathlib import Path

import pytest
from tests.ag07_operations import driver


def material(tmp_path):
    """构造控制端索引与原始结果，所有路径相对私有证据根，不包含命令或业务输入。"""
    (tmp_path/'source.py').write_text('# 合成源码身份\n', encoding='utf-8')
    (tmp_path/'receipt.json').write_text('{"status":"passed","exit":0}', encoding='utf-8')
    digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    manifest = {'schema':'ag07.action-evidence.v1', 'sources':[
        {'path':'source.py','sha256':digest(tmp_path/'source.py')}], 'cases':[
        {'case_id':case, 'status':'passed', 'mode':'reused_unaffected',
         'reason':'合成守卫测试，非业务证据', 'evidence':[
            {'path':'receipt.json','sha256':digest(tmp_path/'receipt.json')}],
         'checks':[{'path':'receipt.json','pointer':['status'],'equals':'passed'}]}
        for case in sorted(driver.GROUPS)]}
    return manifest


def invoke(tmp_path, manifest, *, seal=None):
    """独立固定索引摘要后调用只读核验，不执行材料提供的任何命令。"""
    index=tmp_path/'index.json';index.write_text(json.dumps(manifest),encoding='utf-8')
    assert hasattr(driver,'verify_action'), '正式动作入口尚缺可核验的证据来源'
    return driver.verify_action('ag07.O01', index, seal or hashlib.sha256(index.read_bytes()).hexdigest(), tmp_path)


def test_actual_hash_bound_evidence_can_be_reused(tmp_path):
    """完整身份、场景分母和退出状态全部满足才返回限定复用，不伪称新运行。"""
    result=invoke(tmp_path,material(tmp_path))
    assert result['status']=='passed' and result['mode']=='reused_unaffected'
    assert result['model_sends']==0 and result['business_writes']==0


@pytest.mark.parametrize('fault', ['duplicate','missing','failed','unreviewed','wrong_hash','escape','source_changed','wrong_status','untrusted'])
def test_bad_evidence_fails_closed(tmp_path,fault):
    """缺项、篡改、错误来源或未复核状态均拒绝，不靠人工passed字段放行。"""
    m=material(tmp_path);row=next(r for r in m['cases'] if r['case_id']=='O01')
    if fault=='duplicate':m['cases'].append(row)
    elif fault=='missing':m['cases'].pop()
    elif fault=='failed':row['status']='failed'
    elif fault=='unreviewed':row['checks']=[]
    elif fault=='wrong_hash':row['evidence'][0]['sha256']='0'*64
    elif fault=='escape':row['evidence'][0]['path']='../receipt.json'
    elif fault=='source_changed':(tmp_path/'source.py').write_text('changed',encoding='utf-8')
    elif fault=='wrong_status':row['checks'][0]['equals']='failed'
    with pytest.raises(ValueError):invoke(tmp_path,m,seal='0'*64 if fault=='untrusted' else None)


def test_missing_control_manifest_stays_blocked(monkeypatch,capsys):
    """普通策略入口未指定控制端索引时仍失败封闭，不启动历史演练。"""
    for key in ('AG07_EVIDENCE_INDEX','AG07_EVIDENCE_SHA256','AG07_SOURCE_ROOT'):
        monkeypatch.delenv(key,raising=False)
    assert driver.main(['action','--id','ag07.O01'])==3
    assert json.loads(capsys.readouterr().out)['status']=='blocked'
