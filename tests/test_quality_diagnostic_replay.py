"""既有留出集诊断复验角色测试。

这些测试保证首次留出仍要求冻结和消费锁，同时允许后续稳定候选明确标记为
``diagnostic_replay`` 后重新执行；诊断结果不能冒充首次盲测。
"""

from __future__ import annotations

import pytest

from tests.run_goal_recovery_online import holdout_execution_role as goal_holdout_execution_role
from tests.run_task_lifecycle_online import holdout_execution_role as task_holdout_execution_role


@pytest.mark.parametrize(
    "resolver",
    (task_holdout_execution_role, goal_holdout_execution_role),
)
def test_first_use_holdout_requires_freeze_and_consumption_lock(resolver) -> None:
    """首次留出必须建立消费锁，缺冻结文件时不能开始任何在线请求。"""
    assert resolver(split="holdout", role="first_use", has_freeze=True) is True
    with pytest.raises(ValueError, match="首次留出"):
        resolver(split="holdout", role="first_use", has_freeze=False)


@pytest.mark.parametrize(
    "resolver",
    (task_holdout_execution_role, goal_holdout_execution_role),
)
def test_diagnostic_replay_is_explicit_and_never_consumes_first_use_lock(resolver) -> None:
    """已消费留出只能作为诊断复验，结果须保留角色且不得再次创建首次消费锁。"""
    assert resolver(split="holdout", role="diagnostic_replay", has_freeze=False) is False
    with pytest.raises(ValueError, match="开发分区"):
        resolver(split="development", role="diagnostic_replay", has_freeze=False)
