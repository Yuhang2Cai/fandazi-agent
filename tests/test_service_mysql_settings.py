"""验证新服务实际 MySQL 驱动参数，防止 JDBC 参数直接传给 PyMySQL 导致启动失败。"""

from sqlalchemy import make_url


def test_service_mysql_filters_jdbc_driver_only_parameters():
    """业务脚本使用 JDBC URL，但 Agent 驱动只应收到合法字符集和固定独立库。"""
    from service.providers import service_database_url
    url = make_url(service_database_url("jdbc:mysql://localhost:3306/business?serverTimezone=Asia/Shanghai&useUnicode=true&characterEncoding=utf8", "fixture", "not-a-secret"))
    assert url.database == "dianping_intent"
    assert dict(url.query) == {"charset": "utf8mb4"}
