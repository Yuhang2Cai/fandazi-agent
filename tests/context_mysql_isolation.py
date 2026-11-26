"""上下文真实验收的专用库边界；仅供测试夹具使用，不改变生产审计库选择。

调用方先创建独占空库，再传入名称；本模块只构造地址，不创建、删除或连接数据库。
依赖 SQLAlchemy URL 解析，保留原认证及字符集，拒绝缺失名称和非测试地址。
"""
import re
from sqlalchemy import make_url


def isolated_context_url(normalized_url, database, *, private_config=None, expected_port=None):
    """返回保留地址与认证的专用库 URL；非法库名或地址抛 ValueError，无网络副作用。"""
    # 生产转换会固定 dianping_intent，故只在测试层显式覆盖；不接受历史库或任意SQL名称。
    if not isinstance(database, str) or re.fullmatch(r"cc_test_[0-9a-f]{32}", database) is None:
        raise ValueError("必须显式指定本轮新建的隔离数据库 cc_test_<32位小写十六进制>")
    url = make_url(normalized_url)
    # 保留既有回环测试边界；不能利用独占名称把清理用例送到生产或其他任务服务。
    allowed_ports = {13315,13316,13326}
    # 新任务以完整私有身份登记额外端口，不能把共享MySQL或不同账号纳入清理性测试。
    if private_config is not None:
        if (type(expected_port) is not int or not 1<=expected_port<=65535
                or private_config.get('port')!=expected_port or url.port!=expected_port
                or private_config.get('user')!=url.username or private_config.get('password')!=url.password):
            raise ValueError('私有测试身份与实际连接不符')
        allowed_ports.add(expected_port)
    if url.drivername != "mysql+pymysql" or url.host != "127.0.0.1" or url.port not in allowed_ports:
        raise ValueError("只允许既定回环 MySQL 测试端口")
    return url.set(database=database).render_as_string(hide_password=False)
