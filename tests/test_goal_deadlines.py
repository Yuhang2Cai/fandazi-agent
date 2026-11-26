"""GR-05 恢复截止测试：所有等待都受同一单调时钟期限约束。"""

from __future__ import annotations

import asyncio
import pytest

from goals.recovery import RecoveryDeadline


def test_retry_delay_uses_monotonic_deadline_and_never_exceeds_total_budget() -> None:
    """一次200毫秒退避可执行；接近10秒总期限时不再睡眠或启动第二次读取。"""
    clock = [1_000]
    slept: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        """记录受控等待并推进同一单调时钟，避免测试依赖真实墙钟。"""
        slept.append(seconds)
        clock[0] += int(seconds * 1000)

    deadline = RecoveryDeadline(total_ms=10_000, now_ms=lambda: clock[0])
    assert asyncio.run(deadline.wait(200, sleep=fake_sleep)) is True
    assert deadline.remaining_ms() == 9_800
    clock[0] = 10_850
    assert asyncio.run(deadline.wait(200, sleep=fake_sleep)) is False
    assert deadline.remaining_ms() == 150
    assert slept == [0.2]


def test_retry_http_budget_includes_checkpoint_preparation_time() -> None:
    """退避后写入新动作检查点的耗时也扣减，防止第二次 HTTP 获得一段重置后的期限。"""
    clock = [2_000]
    deadline = RecoveryDeadline(total_ms=10_000, now_ms=lambda: clock[0])
    clock[0] += 200
    clock[0] += 9_799
    assert deadline.remaining_ms() == 1
    clock[0] += 1
    assert deadline.remaining_ms() == 0
    assert deadline.elapsed_or_expired() is True


def test_deadline_rejects_invalid_or_wall_clock_values() -> None:
    """总期限和单调时钟必须是有限非负整数，防止配置错误放宽恢复窗口。"""
    with pytest.raises(ValueError):
        RecoveryDeadline(total_ms=0, now_ms=lambda: 0)
    with pytest.raises(ValueError):
        RecoveryDeadline(total_ms=10_000, now_ms=lambda: -1)
