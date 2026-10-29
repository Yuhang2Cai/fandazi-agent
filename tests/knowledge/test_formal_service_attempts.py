"""正式候选服务轮次的生命周期反例：新证据编号必须被启动、就绪和停止驱动共同识别。"""

from pathlib import Path
import importlib

import pytest


def test_agent_r29_is_recognized_by_full_lifecycle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Agent r29 不能只允许启动而无法就绪或安全停止，否则正式轮次会遗留进程。"""
    from tests.knowledge import ready_private_agent, start_private_agent, stop_owned_agent

    for module in (start_private_agent, ready_private_agent, stop_owned_agent):
        monkeypatch.setattr(module, "ROOT", tmp_path)
    (tmp_path / "agent-process-r29.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="已有Agent身份记录"):
        start_private_agent.start("r29")
    (tmp_path / "agent-process-r29.json").unlink()
    with pytest.raises(FileNotFoundError):
        ready_private_agent.main("r29")
    (tmp_path / "agent-r29-stop.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="已有停机证据"):
        stop_owned_agent.main("r29")


def test_spring_r19_is_recognized_by_full_lifecycle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Spring r19 必须在同一轮次完成启动、就绪和按身份停止，禁止复用旧证据文件。"""
    from tests.knowledge import ready_private_spring, start_private_spring, stop_owned_spring

    for module in (start_private_spring, ready_private_spring, stop_owned_spring):
        monkeypatch.setattr(module, "ROOT", tmp_path)
    (tmp_path / "spring-process-r19.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="已有本任务Spring身份记录"):
        start_private_spring.start("r19")
    (tmp_path / "spring-process-r19.json").unlink()
    with pytest.raises(FileNotFoundError):
        ready_private_spring.main("r19")
    (tmp_path / "spring-r19-stop.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="已有停机记录"):
        stop_owned_spring.main("r19")


def test_repaired_candidate_uses_new_snapshot_and_service_evidence_numbers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """正式首败修复后必须使用 r17/r20/r30 新证据，禁止覆盖原 F3 的 r16/r19/r29。"""
    from tests.knowledge import (
        ready_private_agent,
        ready_private_spring,
        snapshot_backend,
        start_private_agent,
        start_private_spring,
        stop_owned_agent,
        stop_owned_spring,
    )

    monkeypatch.setattr(snapshot_backend, "ROOT", tmp_path)
    (tmp_path / "backend-runtime-r17").mkdir()
    with pytest.raises(RuntimeError, match="隔离源码目录已存在"):
        snapshot_backend.main("r17")

    for module in (start_private_agent, ready_private_agent, stop_owned_agent):
        monkeypatch.setattr(module, "ROOT", tmp_path)
    (tmp_path / "agent-process-r30.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="已有Agent身份记录"):
        start_private_agent.start("r30")
    (tmp_path / "agent-process-r30.json").unlink()
    with pytest.raises(FileNotFoundError):
        ready_private_agent.main("r30")
    (tmp_path / "agent-r30-stop.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="已有停机证据"):
        stop_owned_agent.main("r30")

    for module in (start_private_spring, ready_private_spring, stop_owned_spring):
        monkeypatch.setattr(module, "ROOT", tmp_path)
    (tmp_path / "spring-process-r20.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="已有本任务Spring身份记录"):
        start_private_spring.start("r20")
    (tmp_path / "spring-process-r20.json").unlink()
    with pytest.raises(FileNotFoundError):
        ready_private_spring.main("r20")
    (tmp_path / "spring-r20-stop.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="已有停机记录"):
        stop_owned_spring.main("r20")


def test_versioned_publication_candidate_uses_r19_r21_r31(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """全量首败修正后必须换到 r19/r21/r31，不能覆盖 r18 失败快照或 formal-r2。"""
    from tests.knowledge import (
        ready_private_agent,
        ready_private_spring,
        snapshot_backend,
        start_private_agent,
        start_private_spring,
        stop_owned_agent,
        stop_owned_spring,
    )

    monkeypatch.setattr(snapshot_backend, "ROOT", tmp_path)
    (tmp_path / "backend-runtime-r19").mkdir()
    with pytest.raises(RuntimeError, match="隔离源码目录已存在"):
        snapshot_backend.main("r19")

    for module in (start_private_agent, ready_private_agent, stop_owned_agent):
        monkeypatch.setattr(module, "ROOT", tmp_path)
    (tmp_path / "agent-process-r31.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="已有Agent身份记录"):
        start_private_agent.start("r31")
    (tmp_path / "agent-process-r31.json").unlink()
    with pytest.raises(FileNotFoundError):
        ready_private_agent.main("r31")
    (tmp_path / "agent-r31-stop.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="已有停机证据"):
        stop_owned_agent.main("r31")

    for module in (start_private_spring, ready_private_spring, stop_owned_spring):
        monkeypatch.setattr(module, "ROOT", tmp_path)
    (tmp_path / "spring-process-r21.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="已有本任务Spring身份记录"):
        start_private_spring.start("r21")
    (tmp_path / "spring-process-r21.json").unlink()
    with pytest.raises(FileNotFoundError):
        ready_private_spring.main("r21")
    (tmp_path / "spring-r21-stop.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="已有停机记录"):
        stop_owned_spring.main("r21")


def test_injection_boundary_candidate_uses_r20_r22_r32(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """安全召回首败修复必须换到 r20/r22/r32，不能覆盖 formal-r3 的进程和快照。"""
    from tests.knowledge import (
        ready_private_agent,
        ready_private_spring,
        snapshot_backend,
        start_private_agent,
        start_private_spring,
        stop_owned_agent,
        stop_owned_spring,
    )

    monkeypatch.setattr(snapshot_backend, "ROOT", tmp_path)
    (tmp_path / "backend-runtime-r20").mkdir()
    with pytest.raises(RuntimeError, match="隔离源码目录已存在"):
        snapshot_backend.main("r20")

    for module in (start_private_agent, ready_private_agent, stop_owned_agent):
        monkeypatch.setattr(module, "ROOT", tmp_path)
    (tmp_path / "agent-process-r32.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="已有Agent身份记录"):
        start_private_agent.start("r32")
    (tmp_path / "agent-process-r32.json").unlink()
    with pytest.raises(FileNotFoundError):
        ready_private_agent.main("r32")
    (tmp_path / "agent-r32-stop.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="已有停机证据"):
        stop_owned_agent.main("r32")

    for module in (start_private_spring, ready_private_spring, stop_owned_spring):
        monkeypatch.setattr(module, "ROOT", tmp_path)
    (tmp_path / "spring-process-r22.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="已有本任务Spring身份记录"):
        start_private_spring.start("r22")
    (tmp_path / "spring-process-r22.json").unlink()
    with pytest.raises(FileNotFoundError):
        ready_private_spring.main("r22")
    (tmp_path / "spring-r22-stop.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="已有停机记录"):
        stop_owned_spring.main("r22")


def test_external_recovery_attempt_uses_r23_r33(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """外部模型连接首败后的完整重跑必须使用新服务身份，不能覆盖 r22/r32。"""
    from tests.knowledge import (
        ready_private_agent,
        ready_private_spring,
        start_private_agent,
        start_private_spring,
        stop_owned_agent,
        stop_owned_spring,
    )

    for module in (start_private_agent, ready_private_agent, stop_owned_agent):
        monkeypatch.setattr(module, "ROOT", tmp_path)
    (tmp_path / "agent-process-r33.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="已有Agent身份记录"):
        start_private_agent.start("r33")
    (tmp_path / "agent-process-r33.json").unlink()
    with pytest.raises(FileNotFoundError):
        ready_private_agent.main("r33")
    (tmp_path / "agent-r33-stop.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="已有停机证据"):
        stop_owned_agent.main("r33")

    for module in (start_private_spring, ready_private_spring, stop_owned_spring):
        monkeypatch.setattr(module, "ROOT", tmp_path)
    (tmp_path / "spring-process-r23.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="已有本任务Spring身份记录"):
        start_private_spring.start("r23")
    (tmp_path / "spring-process-r23.json").unlink()
    with pytest.raises(FileNotFoundError):
        ready_private_spring.main("r23")
    (tmp_path / "spring-r23-stop.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="已有停机记录"):
        stop_owned_spring.main("r23")


def test_faq_admission_fix_uses_agent_snapshot_r19_and_regression_r5(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Agent 产品源变更后必须建新快照并开新完整回归，不得复用 r18/r4 通过。"""
    from tests.knowledge import run_candidate_regression, snapshot_agent

    monkeypatch.setattr(snapshot_agent, "ROOT", tmp_path)
    (tmp_path / "agent-runtime-r19").mkdir()
    with pytest.raises(RuntimeError, match="运行源码快照已存在"):
        snapshot_agent.main("r19")

    monkeypatch.setattr(run_candidate_regression, "ROOT", tmp_path)
    # 缺少旧集合清单时应进入 r5 运行准备后失败，而不是被轮次白名单拒绝。
    with pytest.raises(FileNotFoundError):
        run_candidate_regression.main("r5")
    # r5 已保留一次驱动预期冲突失败；修正后的全量运行必须另开 r6。
    with pytest.raises(FileNotFoundError):
        run_candidate_regression.main("r6")
    # 正式评测驱动又增加了 r9 冻结与独立复算；最终精确测试树必须使用新 r7 证据。
    with pytest.raises(FileNotFoundError):
        run_candidate_regression.main("r7")
    # r7 由错误的外层 Python 启动并缺 SDK；干净锁定环境复验必须另开 r8，保留原失败。
    with pytest.raises(FileNotFoundError):
        run_candidate_regression.main("r8")


def test_faq_admission_fix_uses_new_r24_r34_service_lifecycle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """formal-r6 的 Spring r24 与 Agent r34 必须同时可启动、就绪和按身份停机。"""
    from tests.knowledge import (
        ready_private_agent,
        ready_private_spring,
        start_private_agent,
        start_private_spring,
        stop_owned_agent,
        stop_owned_spring,
    )

    for module in (start_private_agent, ready_private_agent, stop_owned_agent):
        monkeypatch.setattr(module, "ROOT", tmp_path)
    (tmp_path / "agent-process-r34.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="已有Agent身份记录"):
        start_private_agent.start("r34")
    (tmp_path / "agent-process-r34.json").unlink()
    with pytest.raises(FileNotFoundError):
        ready_private_agent.main("r34")
    (tmp_path / "agent-r34-stop.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="已有停机证据"):
        stop_owned_agent.main("r34")

    for module in (start_private_spring, ready_private_spring, stop_owned_spring):
        monkeypatch.setattr(module, "ROOT", tmp_path)
    (tmp_path / "spring-process-r24.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="已有本任务Spring身份记录"):
        start_private_spring.start("r24")
    (tmp_path / "spring-process-r24.json").unlink()
    with pytest.raises(FileNotFoundError):
        ready_private_spring.main("r24")
    (tmp_path / "spring-r24-stop.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="已有停机记录"):
        stop_owned_spring.main("r24")


@pytest.mark.parametrize(
    "module_name",
    (
        "tests.knowledge.formal_runner",
        "tests.knowledge.formal_performance",
        "tests.knowledge.formal_newdoc",
    ),
)
def test_repaired_formal_folder_is_registered_by_every_driver(module_name: str) -> None:
    """修复后正式轮次必须写 formal-r2；三类驱动都要拒绝未登记目录和原目录覆盖。"""

    module = importlib.import_module(module_name)
    assert module.require_formal_folder("formal-r2") == "formal-r2"
    assert module.require_formal_folder("formal-r3") == "formal-r3"
    assert module.require_formal_folder("formal-r4") == "formal-r4"
    assert module.require_formal_folder("formal-r5") == "formal-r5"
    assert module.require_formal_folder("formal-r6") == "formal-r6"
    assert module.require_formal_folder("formal-r7") == "formal-r7"
    assert module.require_formal_folder("formal-r8") == "formal-r8"
    assert module.require_formal_folder("formal-r9") == "formal-r9"
    with pytest.raises(ValueError, match="未登记正式轮次"):
        module.require_formal_folder("formal-r10")

