"""合成绑定网络边界：只允许任务本地数据库和明确列入白名单的合成会话。"""
from pathlib import Path
import json
import pytest
from sqlalchemy.engine import URL
from conversation.models import ConversationScope


def test_guard_exists_before_network_wiring():
    """白名单边界先实现并验证，再装配外部模型请求，不能只靠注释声明合成环境。"""
    assert Path(__file__).resolve().parents[1].joinpath('conversation/synthetic_guard.py').is_file(),'缺少合成会话硬校验'


@pytest.mark.parametrize('case',['allowed','other_scope','other_database','not_synthetic','missing_marker'])
def test_only_explicit_synthetic_scope_and_local_database_are_allowed(tmp_path,monkeypatch,case):
    """真实用户或其他环境不能因开启开关进入候选模型历史发送；白名单不输出用户正文。"""
    path=Path(__file__).resolve().parents[1]/'conversation/synthetic_guard.py'
    if not path.exists():pytest.skip('红测阶段尚未实现合成边界')
    from conversation.synthetic_guard import SyntheticBindingGuard
    scope=ConversationScope(user_id='synthetic',session_id='cc10-test',epoch='synthetic-epoch')
    record={'purpose':'cc10_synthetic_only','database':{'host':'127.0.0.1','port':13316,'name':'dianping_intent'},'scope_keys':[scope.key]}
    source=tmp_path/'synthetic.json';source.write_text(json.dumps(record),encoding='utf-8')
    monkeypatch.setenv('CONVERSATION_SYNTHETIC_ONLY','1')
    settings={'environment':'synthetic','retention':{'synthetic_only':True}}
    url=URL.create('mysql+pymysql',host='127.0.0.1',port=13316,database='dianping_intent')
    if case=='other_scope':scope=scope.model_copy(update={'user_id':'other'})
    elif case=='other_database':url=url.set(database='real_users')
    elif case=='not_synthetic':settings['environment']='production'
    elif case=='missing_marker':monkeypatch.delenv('CONVERSATION_SYNTHETIC_ONLY')
    if case=='allowed':SyntheticBindingGuard(settings,url,source).verify(scope)
    else:
        with pytest.raises(ValueError):SyntheticBindingGuard(settings,url,source).verify(scope)
