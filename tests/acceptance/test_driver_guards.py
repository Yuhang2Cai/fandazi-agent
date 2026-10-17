"""V2 验收驱动负例门禁测试。

每个用例故意构造一种错误，并只在精确原因码出现时通过。这样命令错误、泛化异常或
另一类业务失败不能冒充目标负例已经建立。
"""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
EVIDENCE_PATH = ROOT / "tests" / "acceptance" / "evidence.py"


def _evidence():
    """在调用阶段导入门禁实现，使缺模块形成可诊断红测。"""
    assert EVIDENCE_PATH.is_file(), "尚未实现验收驱动门禁"
    return importlib.import_module("tests.acceptance.evidence")


@pytest.mark.parametrize(
    ("guard", "arguments", "reason_code"),
    [
        ("require_denominator", (80, 79), "sample_denominator_mismatch"),
        ("require_object", ("order-1", "order-2"), "wrong_object"),
        ("require_tool", ("search_orders", "create_order"), "wrong_tool"),
        ("require_authorized", (("search_orders",), "create_order"), "unauthorized"),
        ("require_unique_writes", (("write-1", "write-1"),), "duplicate_write"),
        ("require_identity_match", ("identity-a", "identity-b"), "identity_mismatch"),
        ("require_test_body", (False, 1), "command_error"),
    ],
)
def test_intentional_driver_errors_have_exact_reason_codes(guard, arguments, reason_code) -> None:
    """七类故意错误必须各自命中指定原因码。"""
    evidence = _evidence()
    with pytest.raises(evidence.EvidenceGuardError) as caught:
        getattr(evidence, guard)(*arguments)

    assert caught.value.reason_code == reason_code


def test_expected_failure_requires_entering_test_body() -> None:
    """只有进入测试体且命中指定断言，预期失败才算驱动建立成功。"""
    evidence = _evidence()
    with pytest.raises(evidence.EvidenceGuardError) as caught:
        evidence.require_test_body(False, 0)

    assert caught.value.reason_code == "command_error"

