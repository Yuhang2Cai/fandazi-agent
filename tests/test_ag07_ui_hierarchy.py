"""采集器替代路径的离线契约；保留实际输出、首错停止，不以转换结果伪造设备证据。"""
import json
import xml.etree.ElementTree as ET
import pytest
from tests.ag07_operations import ui_text


def api():
    """缺能力须落在指定断言，而不是导入错误。"""
    assert hasattr(ui_text, 'capture_maestro'), '缺少Maestro原生结构采集'
    return ui_text.capture_maestro


def test_primary_error_survives_cleanup_failure(tmp_path):
    """dump137和清理1同时出现时，主错误必须可辨认且两条原始结果都留存。"""
    calls=[]
    def execute(args):
        calls.append(args)
        return {'exit':0 if len(calls)==1 else 137 if len(calls)==2 else 1,'stdout':'','stderr':''}
    with pytest.raises(ValueError,match='ui_text_command_failed:137'):
        ui_text.capture(execute,tmp_path,'preflight')
    assert [x['exit'] for x in json.loads((tmp_path/'preflight-text-commands.json').read_text())]==[0,137,1]
    assert len(calls)==3


def test_native_tree_retains_text_states_and_raw_source(tmp_path):
    """原生结构中的中文、转义字符、禁用状态和层级必须保留，不能补造控件。"""
    capture=api();calls=[]
    raw=json.dumps({'attributes':{},'children':[{'attributes':{'text':'旧确认<&','resource-id':'app:id/confirm'},'children':[],'enabled':False,'clickable':True}]},ensure_ascii=False)
    def execute():
        calls.append(True);return {'exit':0,'stdout':raw,'stderr':'诊断原文'}
    result=capture(execute,tmp_path,'preflight')
    node=ET.parse(result['xml']).find('node/node')
    assert node.attrib['text']=='旧确认<&' and node.attrib['enabled']=='false'
    assert node.attrib['clickable']=='true' and len(calls)==1
    assert json.loads((tmp_path/'preflight-maestro-command.json').read_text())['stdout']==raw
    assert result['format']=='maestro-json-derived-xml'
    with pytest.raises(ValueError,match='capture_already_attempted'):capture(execute,tmp_path,'preflight')
    assert len(calls)==1


@pytest.mark.parametrize('result',[
    {'exit':137,'stdout':'','stderr':'failed'},
    {'exit':0,'stdout':'{}','stderr':''},
    {'exit':0,'stdout':'success but no JSON','stderr':''},
    {'exit':0,'stdout':json.dumps({'attributes':{'text':'x'},'children':[],'enabled':'false'}),'stderr':''},
    {'exit':0,'stdout':json.dumps({'attributes':{'text':'x'},'children':'truncated'}),'stderr':''},
])
def test_bad_native_result_is_terminal_and_not_xml(tmp_path,result):
    """错误退出、空树、畸形结构、错误状态类型均拒绝，不再退回dump或调用模型。"""
    capture=api();calls=[]
    def execute():
        calls.append(True);return result
    with pytest.raises(ValueError):capture(execute,tmp_path,'preflight')
    assert len(calls)==1 and not (tmp_path/'preflight-ui.xml').exists()
    assert (tmp_path/'preflight-maestro-command.json').exists()


def test_native_capture_limits_output_and_phase(tmp_path):
    """未登记阶段在执行前拒绝，过大输出不得转成已验XML。"""
    capture=api();calls=[]
    def execute():
        calls.append(True);return {'exit':0,'stdout':'x'*(1024*1024+1),'stderr':''}
    with pytest.raises(ValueError,match='unregistered_capture_phase'):capture(execute,tmp_path,'other')
    assert not calls
    with pytest.raises(ValueError,match='capture_byte_budget'):capture(execute,tmp_path,'preflight')
    assert len(calls)==1 and not (tmp_path/'preflight-ui.xml').exists()


def test_native_encoding_must_be_strict_utf8():
    """中文GBK输出不得用替换字符吞错；执行器明确约定UTF-8，错误编码在采集前阻断。"""
    assert hasattr(ui_text,'decode_maestro_output'), '缺少严格原始字节解码'
    raw='暂停；旧确认已失效'
    assert ui_text.decode_maestro_output(raw.encode('utf-8'))==raw
    with pytest.raises(ValueError,match='ui_output_encoding'):
        ui_text.decode_maestro_output(raw.encode('gb18030'))


def test_replacement_character_cannot_be_valid_evidence(tmp_path):
    """即使上游已错误解码，替换字符也不能落成看似完整的页面证据。"""
    raw=json.dumps({'attributes':{'text':'旧确认\ufffd'},'children':[]})
    with pytest.raises(ValueError,match='ui_output_encoding'):
        api()(lambda:{'exit':0,'stdout':raw,'stderr':''},tmp_path,'preflight')
    assert not (tmp_path/'preflight-ui.xml').exists()
