from collections.abc import Mapping
from urllib.parse import parse_qsl, quote_plus, urlencode, urlsplit

from sqlalchemy import create_engine


def build_mysql_url(db_url: str, username: str, password: str) -> str:
    """将手机 Agent 的 JDBC 配置转换为指向独立审计库的 SQLAlchemy URL。"""
    if not isinstance(db_url, str) or not db_url.strip():
        raise ValueError("DB_URL 不能为空")

    normalized_url = db_url.strip()
    if normalized_url.startswith("jdbc:"):
        normalized_url = normalized_url[len("jdbc:") :]
    parsed = urlsplit(normalized_url)
    if parsed.scheme not in {"mysql", "mysql+pymysql"}:
        raise ValueError("DB_URL 必须是 MySQL URL")
    if not parsed.hostname:
        raise ValueError("DB_URL 缺少 MySQL 主机")

    # 审计数据必须与手机 Agent 业务数据隔离，忽略外部 URL 中的数据库路径。
    query: Mapping[str, str] = dict(parse_qsl(parsed.query, keep_blank_values=True))

    # 先对用户名和密码进行表单式编码，避免密码中的空格、@等字符破坏连接串结构。
    credentials = f"{quote_plus(username)}:{quote_plus(password)}"
    host = parsed.hostname
    if ":" in host:
        host = f"[{host}]"
    url = f"mysql+pymysql://{credentials}@{host}:{parsed.port or 3306}/dianping_intent"

    # 保留连接参数（例如时区），但不保留原业务数据库路径，确保审计库独立。
    if query:
        url = f"{url}?{urlencode(query)}"
    # 连接引擎需要拿到真实密码；调用方不得把该返回值直接写入日志或错误信息。
    return url


def create_mysql_engine(db_url: str, username: str, password: str):
    """创建带断线探测和连接回收策略的 SQLAlchemy 引擎。"""
    # pool_pre_ping 应对 MySQL 空闲连接失效，pool_recycle 避免长期连接超过服务端限制。
    return create_engine(
        build_mysql_url(db_url, username, password),
        pool_pre_ping=True,
        pool_recycle=1800,
        # 审计库不可用时应尽快降级，不能让数据库连接无限期阻塞主流程。
        connect_args={"connect_timeout": 3},
    )
