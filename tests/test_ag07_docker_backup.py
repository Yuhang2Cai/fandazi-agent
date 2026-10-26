"""Docker备份适配的连接前范围守卫，不启动Docker或连接数据库。"""
import importlib
from pathlib import Path
import pytest


def api():
    """实现缺失形成指定失败，外部服务未启动不能算守卫通过。"""
    assert Path('tests/ag07_operations/docker_backup.py').exists(),'缺少自有Docker备份适配'
    return importlib.import_module('tests.ag07_operations.docker_backup')


def records():
    """合成登记来自测试，不代表实际资源；源/新目标的ID和卷必须两两独立。"""
    source={};fresh={}
    for i,role in enumerate(('agent','spring','chroma')):
        source[role]=dict(id=str(i+1)*64,name='ag07-'+role,image='sha256:'+'a'*64,owner='ag07-20261027',
            port=(13371,13372,18071)[i],container_port='8000/tcp' if role=='chroma' else '3306/tcp',
            volume='ag07-'+role+'-data',database=('dianping_intent','fandazi_ag07','index')[i])
        fresh[role]={**source[role],'id':str(i+4)*64,'name':'ag07-restore-'+role,
            'volume':'ag07-restore-'+role+'-data','port':(13373,13374,18072)[i],'database':'ag07_restore_'+role}
    return source,fresh


@pytest.mark.parametrize('fault',['id','volume','port','database'])
def test_bad_source_or_restore_scope_rejected_without_commands(tmp_path,fault):
    """重用源容器/卷或错端口/旧库名在constructor就失败，不能先创建或导入后核范围。"""
    source,fresh=records()
    if fault=='id':fresh['agent']['id']=source['agent']['id']
    if fault=='volume':fresh['agent']['volume']=source['agent']['volume']
    if fault=='port':fresh['agent']['port']=13371
    if fault=='database':fresh['agent']['database']='dianping_intent'
    with pytest.raises(ValueError):
        api().validate_records(source,fresh)


def test_complete_unique_records_do_not_require_live_service():
    """静态登记允许准备，不冒称现场inspect通过。"""
    source,fresh=records()
    assert api().validate_records(source,fresh) is None
