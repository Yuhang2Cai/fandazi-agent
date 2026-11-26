"""上下文数据库验收的隔离守卫；只检查连接构造，不访问真实数据库。"""
import pytest
from sqlalchemy import make_url


def test_explicit_private_database_survives_production_url_normalization():
    """生产连接固定审计库，验收必须再次显式选择新建库并保持地址和认证。"""
    from tests.context_mysql_isolation import isolated_context_url
    database = "cc_test_" + "a" * 32
    url = isolated_context_url("mysql+pymysql://fixture:synthetic@127.0.0.1:13326/dianping_intent?charset=utf8mb4", database)
    actual = make_url(url)
    assert actual.database == database
    assert (actual.host, actual.port, actual.username, actual.password) == ("127.0.0.1", 13326, "fixture", "synthetic")
    assert actual.query == {"charset": "utf8mb4"}


@pytest.mark.parametrize("database", [None, "", "dianping_intent", "business", "cc_test_../other", "cc_test_" + "A" * 32])
def test_missing_or_non_private_database_is_rejected(database):
    """缺隔离库标识或越界名称必须在连接前失败，不能退回历史库。"""
    from tests.context_mysql_isolation import isolated_context_url
    with pytest.raises(ValueError, match="隔离数据库"):
        isolated_context_url("mysql+pymysql://fixture:synthetic@127.0.0.1:13326/dianping_intent", database)


@pytest.mark.parametrize("address", ["other-host:13326", "127.0.0.1:3306"])
def test_external_address_is_rejected(address):
    """独占库名不能绕过既定回环测试端口限制。"""
    from tests.context_mysql_isolation import isolated_context_url
    with pytest.raises(ValueError, match="测试端口"):
        isolated_context_url("mysql+pymysql://fixture:synthetic@" + address + "/dianping_intent", "cc_test_" + "a" * 32)


def test_new_task_port_requires_matching_explicit_private_identity():
    """新任务允许19336，但端口、账号和凭据必须匹配显式私有登记；不能只扩大固定端口集合。"""
    from tests.context_mysql_isolation import isolated_context_url
    import inspect
    assert {'private_config','expected_port'} <= set(inspect.signature(isolated_context_url).parameters), '缺少显式任务身份接口'
    source='mysql+pymysql://fixture:synthetic@127.0.0.1:19336/dianping_intent'
    identity=dict(user='fixture',password='synthetic',port=19336)
    with pytest.raises(ValueError):
        isolated_context_url(source,'cc_test_'+'a'*32)
    actual=make_url(isolated_context_url(source,'cc_test_'+'a'*32,private_config=identity,expected_port=19336))
    assert actual.port==19336 and actual.database=='cc_test_'+'a'*32
    for changed in ({**identity,'port':3306},{**identity,'user':'other'},{**identity,'password':'other'}):
        with pytest.raises(ValueError):
            isolated_context_url(source,'cc_test_'+'a'*32,private_config=changed,expected_port=19336)
