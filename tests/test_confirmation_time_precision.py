"""确认有效期回归：Java Instant 可含纳秒，Python 3.10 必须正确处理协议合法时间。"""

from service.engine import RunEngine
from service.models import RunRequest


def test_java_nanosecond_timestamp_is_valid_confirmation_deadline():
    """后端九位小数时间不能让合法用户确认变成内部错误；授权仍由 Spring 消费时重查。"""
    request = RunRequest(schemaVersion="2.0", userId="fixture-user", sessionId="fixture-session",
                         runId="fixture-run", traceId="fixture-trace", query="确认投诉", context={"confirmationAccepted": True})
    state = {"prepared": {"confirmationExpiresAt": "2030-01-01T00:00:00.123456789Z"}}
    assert RunEngine._confirmation_ready(state, request)
