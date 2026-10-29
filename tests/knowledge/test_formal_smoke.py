"""正式前真实模型冒烟的机器断言：返回成功不能替代工具、许可与副作用回读。"""

import pytest

def test_smoke_requires_completed_faq_permit_and_zero_business_writes() -> None:
    """缺少许可或产生模拟交易写入时，即使 HTTP 200 与正文正确也必须失败。"""
    from tests.knowledge import formal_smoke

    base = {
        "http": 200,
        "status": "COMPLETED",
        "message": "完整审核答案",
        "faqs": [{"id": "purchase-flow", "answer": "完整审核答案"}],
        "tools": [{"tool_name": "query_faq"}],
        "permits": [{"permit_id": "permit-1"}],
        "counts": {"orders": 0, "refunds": 0, "complaints": 0},
    }
    assert formal_smoke.evaluate(base)["passed"] is True

    missing_permit = dict(base, permits=[])
    assert formal_smoke.evaluate(missing_permit)["passed"] is False
    unexpected_write = dict(base, counts={"orders": 1, "refunds": 0, "complaints": 0})
    assert formal_smoke.evaluate(unexpected_write)["passed"] is False


def test_mysql_identity_selects_the_registered_listener_generation() -> None:
    """MySQL 重启记录含包装与服务两个 PID，必须以真实监听 PID 选择创建时刻。"""
    from tests.knowledge import formal_smoke

    record = {
        "processes": [
            {"pid": 10, "createTime": 100.0},
            {"pid": 20, "createTime": 200.0},
        ]
    }
    assert formal_smoke.select_mysql_identity(record, 20) == {"pid": 20, "create_time": 200.0}


def test_repaired_smoke_uses_new_folder_services_and_spring_artifact() -> None:
    """首败修复后的真实模型冒烟必须使用 r2/r20/r30/r17，不能覆盖 r1 或复用旧 JAR。"""
    from tests.knowledge import formal_smoke

    configuration = formal_smoke.attempt_configuration("r2")
    assert configuration == {
        "folder": "formal-preflight-r2",
        "spring_process": "spring-process-r20.json",
        "agent_process": "agent-process-r30.json",
        "spring_runtime": "backend-runtime-r17",
        "agent_runtime": "agent-runtime-r18",
    }


def test_versioned_publication_smoke_uses_r3_r21_r31_r19() -> None:
    """发布身份与测试闭合后的冒烟必须使用第三轮目录和 r19 Spring，继续复用未变 Agent r18。"""
    from tests.knowledge import formal_smoke

    configuration = formal_smoke.attempt_configuration("r3")
    assert configuration == {
        "folder": "formal-preflight-r3",
        "spring_process": "spring-process-r21.json",
        "agent_process": "agent-process-r31.json",
        "spring_runtime": "backend-runtime-r19",
        "agent_runtime": "agent-runtime-r18",
    }


def test_injection_boundary_smoke_uses_r4_r22_r32_r20() -> None:
    """安全召回修复后的冒烟必须使用第四轮目录和全量通过的 r20 Spring。"""
    from tests.knowledge import formal_smoke

    configuration = formal_smoke.attempt_configuration("r4")
    assert configuration == {
        "folder": "formal-preflight-r4",
        "spring_process": "spring-process-r22.json",
        "agent_process": "agent-process-r32.json",
        "spring_runtime": "backend-runtime-r20",
        "agent_runtime": "agent-runtime-r18",
    }


def test_external_recovery_smoke_uses_r5_r23_r33_r20() -> None:
    """外部连接首败后必须用全新冒烟目录和服务身份，候选仍是已全量通过的 r20。"""
    from tests.knowledge import formal_smoke

    configuration = formal_smoke.attempt_configuration("r5")
    assert configuration == {
        "folder": "formal-preflight-r5",
        "spring_process": "spring-process-r23.json",
        "agent_process": "agent-process-r33.json",
        "spring_runtime": "backend-runtime-r20",
        "agent_runtime": "agent-runtime-r18",
    }


def test_faq_admission_fix_smoke_uses_r6_r24_r34_r20_and_agent_r19() -> None:
    """FAQ 受理修复后必须换新 Agent 快照和双服务身份，不得覆盖 formal-r5。"""
    from tests.knowledge import formal_smoke

    configuration = formal_smoke.attempt_configuration("r6")
    assert configuration == {
        "folder": "formal-preflight-r6",
        "spring_process": "spring-process-r24.json",
        "agent_process": "agent-process-r34.json",
        "spring_runtime": "backend-runtime-r20",
        "agent_runtime": "agent-runtime-r19",
    }
    with pytest.raises(ValueError, match="冒烟轮次未登记"):
        formal_smoke.attempt_configuration("r7")

