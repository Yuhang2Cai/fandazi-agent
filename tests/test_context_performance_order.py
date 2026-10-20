"""上下文固定性能矩阵的方案顺序契约测试。

三种方案各有一次首位、中位和末位，避免服务逐组冷启动时把时间漂移固定计入某个方案。
该契约只约束执行顺序，不修改并发、预热、正式样本或性能通过门槛。
"""
from tests import run_context_control_performance as runner


class _ScalarResult:
    """模拟 SQLAlchemy 标量结果，只为驱动控制条件契约提供确定值。"""

    def __init__(self, value):
        self.value = value

    def scalar_one(self):
        """返回一条冻结的数据库变量值。"""
        return self.value


class _Connection:
    """按查询变量返回合成真实值，并记录驱动确实读取了数据库。"""

    values = {
        "@@GLOBAL.max_connections": 160,
        "@@GLOBAL.innodb_flush_log_at_trx_commit": 1,
        "@@GLOBAL.sync_binlog": 1,
    }

    def execute(self, statement):
        """从 SQL 文本识别三项必需控制条件，遗漏或硬编码都会使测试失败。"""
        sql = str(statement)
        for variable, value in self.values.items():
            if variable in sql:
                return _ScalarResult(value)
        raise AssertionError(f"未读取的数据库控制条件：{sql}")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class _Engine:
    """提供最小连接边界，避免测试依赖本机 MySQL 状态。"""

    def connect(self):
        return _Connection()


def test_three_batches_balance_every_variant_across_positions():
    """三批必须构成三阶轮换，且不能用两次正序加一次倒序形成位置偏差。"""
    variants = ["b2", "recent", "full"]
    orders = [runner.balanced_variant_order(variants, batch) for batch in range(3)]
    assert orders == [
        ["b2", "recent", "full"],
        ["recent", "full", "b2"],
        ["full", "b2", "recent"],
    ]
    for position in range(3):
        assert {order[position] for order in orders} == set(variants)


def test_order_returns_a_copy_and_rejects_duplicate_variants():
    """调用方不能借返回列表修改原配置，重复方案也不能制造虚假的位置平衡。"""
    variants = ["b2", "recent", "full"]
    order = runner.balanced_variant_order(variants, 1)
    order.append("unexpected")
    assert variants == ["b2", "recent", "full"]

    try:
        runner.balanced_variant_order(["b2", "b2", "full"], 0)
    except ValueError as error:
        assert "重复" in str(error)
    else:
        raise AssertionError("重复方案必须拒绝，不能生成伪平衡矩阵")


def test_mysql_controls_are_read_from_runtime_instead_of_hard_coded():
    """报告必须记录数据库实际全局变量，不能把预期 160 伪装成实测控制条件。"""
    assert runner.mysql_runtime_controls(_Engine()) == {
        "mysql_max_connections": 160,
        "mysql_durability": {"innodb_flush_log_at_trx_commit": 1, "sync_binlog": 1},
    }
