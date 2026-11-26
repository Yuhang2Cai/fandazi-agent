"""AG03冻结金标与观测驱动，供TL-00夹具检查和后续按步骤验收使用。

依赖标准库与PyYAML，不执行调度或编造服务结果。驱动只接收输入和前置，
金标单独只读；真实适配器须在后续任务登记并提供HTTP或数据库证据。
"""

from dataclasses import dataclass, fields
import hashlib
import json
from pathlib import Path
from types import MappingProxyType
from typing import Callable, Mapping

import yaml


# 验收范围由r2规格固定，不能从被测输出反推预期。
SPEC_VERSION = "ag03-task-lifecycle-r2"
SCENARIO_IDS = tuple(f"TS-S{number:02d}" for number in range(1, 27))
FIXTURE_ROOT = Path(__file__).parent / "fixtures" / "task-lifecycle"


def content_sha256(path: Path) -> str:
    """计算统一换行文本摘要，避免Windows归档CRLF引发假冲突。"""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def readonly(value):
    """递归冻结字典和列表，防止驱动修改嵌套对象后污染金标。"""
    if isinstance(value, dict):
        return MappingProxyType({key: readonly(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(readonly(item) for item in value)
    return value


def assert_task_ownership(observed: Mapping[str, str], expected: Mapping[str, str]) -> None:
    """核验冻结的既有任务角色；身份不符抛AssertionError，不猜新task服务端ID。"""
    # 新任务只能冻结身份差异关系，具体ID由服务端创建回执证明。
    for role, task_id in expected.items():
        assert observed.get(role) == task_id, f"任务金标归属不一致：{role}"


def load_cases(root: Path = FIXTURE_ROOT) -> Mapping:
    """加载26场景，版本/摘要/编号/必需字段不合法时拒绝，而不是部分验收。"""
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("spec_version") != SPEC_VERSION:
        raise ValueError("夹具规格版本不一致")
    # 文件名固定，禁止manifest借相对路径越界读取敏感资料。
    if set(manifest.get("files", {})) != {"scenarios.yaml", "intent13_matrix.yaml"}:
        raise ValueError("夹具文件清单不合法")
    for name, digest in manifest["files"].items():
        if content_sha256(root / name) != digest:
            raise ValueError(f"夹具摘要不一致：{name}")
    document = yaml.safe_load((root / "scenarios.yaml").read_text(encoding="utf-8"))
    cases = document.get("scenarios", [])
    if tuple(case.get("id") for case in cases) != SCENARIO_IDS:
        raise ValueError("场景编号必须完整且唯一")
    required = {"id", "title", "scope", "setup", "inputs", "faults", "expected", "evidence_requirements"}
    expected_fields = {"task_ids", "task_relations", "focus", "phases", "allowed_tools_by_role",
                       "business_delta", "error_codes", "assertions"}
    for case in cases:
        if not required <= case.keys() or not expected_fields <= case["expected"].keys():
            raise ValueError(f"场景金标缺字段：{case.get('id')}")
        if not case["inputs"] or not case["evidence_requirements"] or not case["expected"]["assertions"]:
            raise ValueError(f"场景输入/预期/证据不能为空：{case['id']}")
    return readonly({case["id"]: case for case in cases})


@dataclass(frozen=True)
class CaseObservation:
    """驱动的只读实测结果；仅frozen_expected来自金标，其他字段须实际采集。

    evidence_source区分组件替身与真实服务；不保存grant或prepared私有凭证。
    """

    task_ids: Mapping
    run_ids: Mapping
    turns: Mapping
    focus: str | None
    slots: Mapping
    facts: Mapping
    phases: Mapping
    commands: Mapping
    event_watermarks: Mapping
    tool_receipts: Mapping
    unique_executions: Mapping
    business_delta: Mapping
    error_codes: tuple
    source_refs: Mapping
    evidence_source: str
    evidence: tuple
    frozen_expected: Mapping


class TaskLifecycleHarness:
    """隔离金标与驱动输入；缺适配器时明确拒绝，不默认返回金标。"""

    def __init__(self, root: Path = FIXTURE_ROOT):
        """只加载冻结夹具，不连接服务，也不为live装配隐式替身。"""
        self.cases = load_cases(root)
        self._drivers: dict[str, Callable] = {}

    def register_driver(self, transport: str, driver: Callable) -> None:
        """登记component/live适配器；重复覆盖或非法类型均拒绝。"""
        if transport not in {"component", "live"} or not callable(driver):
            raise ValueError("观测驱动类型不合法")
        if transport in self._drivers:
            raise ValueError("观测驱动已经登记")
        self._drivers[transport] = driver

    def run_case(self, case_id: str, *, transport: str, fault: str | None = None) -> CaseObservation:
        """调用显式驱动；非法故障、缺观测字段或缺真实证据均拒绝。"""
        if transport not in {"component", "live"}:
            raise ValueError("观测传输只允许component/live")
        if transport not in self._drivers:
            raise RuntimeError(f"尚未登记{transport}真实观测适配器，不能执行功能场景")
        case = self.cases[case_id]
        if fault is not None and fault not in case["faults"]:
            raise ValueError("故障点不属于冻结场景")
        # 驱动只能看到输入/前置，不接收验收答案，避免同源生成预期与观测。
        request = readonly({key: value for key, value in case.items()
                            if key not in {"expected", "evidence_requirements"}})
        result = self._drivers[transport](request, fault=fault)
        required = {field.name for field in fields(CaseObservation)} - {"frozen_expected"}
        if not isinstance(result, Mapping) or set(result) != required:
            raise ValueError("驱动观测缺字段或包含金标/未知字段")
        source = "live_service" if transport == "live" else "component_stub"
        if result["evidence_source"] != source:
            raise ValueError("组件替身不能冒充真实服务观测")
        if transport == "live":
            # 文件只证明证据实际落盘；HTTP/数据库内容及版本关联仍须后续TL亲自核对。
            if not result["evidence"]:
                raise ValueError("真实服务观测必须有证据文件")
            for entry in result["evidence"]:
                path = Path(entry["path"])
                if entry["kind"] not in {"http", "database"} or not path.is_file():
                    raise ValueError("真实服务证据类型或路径不合法")
                if hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
                    raise ValueError("真实服务证据摘要不一致")
        values = {name: readonly(result[name]) for name in required}
        return CaseObservation(**values, frozen_expected=case["expected"])


def run_case(case_id: str, *, transport: str, fault: str | None = None) -> CaseObservation:
    """计划约定的默认入口，未装配时安全拒绝；后续运行器显式装配Harness。"""
    return TaskLifecycleHarness().run_case(case_id, transport=transport, fault=fault)
