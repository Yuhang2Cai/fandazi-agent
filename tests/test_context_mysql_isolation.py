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
