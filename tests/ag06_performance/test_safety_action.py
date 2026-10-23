"""AG06安全动作门禁反例：pytest退出0仍须有完整、唯一、无跳过的44例证据。

子进程为明确替身，只检验验收驱动拒绝假通过；不生成真实模型或业务通过记录。
"""
from pathlib import Path
from types import SimpleNamespace
import xml.etree.ElementTree as ET
import pytest

from tests.ag06_performance import actions


@pytest.mark.parametrize('mode,expected',[
    ('missing',4),('incomplete',4),('skipped',4),('duplicate',4),('complete',0)])
def test_safety_action_requires_complete_unique_junit(tmp_path,monkeypatch,mode,expected):
    """命令成功不能代替逐例证据；缺报告、缺例、跳过或重复身份都必须阻塞。"""
    monkeypatch.setenv('ACCEPTANCE_EVIDENCE_ROOT',str(tmp_path))
    monkeypatch.delenv('ACCEPTANCE_ACTION_ID',raising=False)
    monkeypatch.setattr(actions,'load_manifest',lambda _: {})
    names=['test_case_'+str(index) for index in range(44)]
    def run(command,**kwargs):
        """固定收集表和JUnit替身；stdout始终自称通过，用来证明驱动不信日志成功词。"""
        if '--collect-only' in command:
            output='\n'.join('tests/test_ag06_safety_live.py::TestFixture::'+name for name in names)
            return SimpleNamespace(returncode=0,stdout=output.encode(),stderr=b'')
        target=next((value.split('=',1)[1] for value in command if value.startswith('--junitxml=')),None)
        if target and mode!='missing':
            suite=ET.Element('testsuite');selected=names[:43] if mode=='incomplete' else list(names)
            if mode=='duplicate':selected[-1]=selected[0]
            for index,name in enumerate(selected):
                case=ET.SubElement(suite,'testcase',classname='tests.test_ag06_safety_live.TestFixture',name=name)
                if mode=='skipped' and index==0:ET.SubElement(case,'skipped')
            ET.ElementTree(suite).write(target,encoding='utf-8')
        return SimpleNamespace(returncode=0,stdout=b'44 passed',stderr=b'')
    monkeypatch.setattr(actions.subprocess,'run',run)
    assert actions.run_action('live.ag06-safety',tmp_path/'unused.yaml')==expected
