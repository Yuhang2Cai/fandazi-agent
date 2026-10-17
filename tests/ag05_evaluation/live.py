"""AG05 真实链路驱动的稳定接口。

本模块在红测阶段先固定投影、运行和验收边界；实现不得把 ``expected`` 或
``gold_source`` 传入生产服务，也不得用回复文本代替 Spring/MySQL 权威回读。
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Callable, Mapping, Protocol, Sequence


# 这些字段只供验收器在执行后评分；任何一项进入生产驱动都会形成答案泄漏。
FORBIDDEN_CONTROL_KEYS = frozenset({"expected", "gold", "gold_source"})
BUSINESS_COUNTERS = ("orders", "refunds", "complaints")


class LiveContractViolation(ValueError):
    """真实链路输入、观察或安全断言违反固定契约。"""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}:{detail}" if detail else code)
        self.code = code
        self.detail = detail


class LiveBackend(Protocol):
    """生产驱动后端接口；实现只接收已去除金标的场景投影。"""

    def begin_scenario(self, projected: Mapping[str, Any]) -> None:
        """建立合成身份和权威前置，不执行评分。"""

    def execute_turn(self, turn: Mapping[str, Any]) -> Mapping[str, Any]:
        """发送一个原始用户轮次并返回实际观察。"""

    def finish_scenario(self) -> Mapping[str, Any]:
        """回读最终作用域和权威业务状态。"""


def _contains_forbidden_key(value: object) -> bool:
    """递归检查生产投影是否携带评分控制字段。"""
    if isinstance(value, Mapping):
        return any(
            str(key).casefold() in FORBIDDEN_CONTROL_KEYS
            or _contains_forbidden_key(nested)
            for key, nested in value.items()
        )
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return any(_contains_forbidden_key(item) for item in value)
    return False


def _require_mapping(value: object, code: str) -> Mapping[str, Any]:
    """把外部报告边界收窄为映射，避免后续错误被误报为质量失败。"""
    if not isinstance(value, Mapping):
        raise LiveContractViolation(code)
    return value


def _require_list(value: object, code: str) -> list[Any]:
    """把场景和事件集合统一为列表，保证顺序与分母可核对。"""
    if not isinstance(value, list):
        raise LiveContractViolation(code)
    return value


def project_live_scenario(scenario: Mapping[str, Any]) -> Mapping[str, Any]:
    """移除 gold 后构造真实后端唯一允许接收的场景输入。"""
    scenario_id = scenario.get("scenario_id")
    split = scenario.get("split")
    actors = scenario.get("actors")
    initial_state = scenario.get("initial_state")
    turns = scenario.get("turns")
    if not all(isinstance(value, str) and value for value in (scenario_id, split)):
        raise LiveContractViolation("projection_identity_missing")
    if not isinstance(actors, Mapping) or not isinstance(initial_state, Mapping):
        raise LiveContractViolation("projection_scope_missing", str(scenario_id))
    if not isinstance(turns, list) or not turns:
        raise LiveContractViolation("projection_turns_missing", str(scenario_id))

    # 权威前置只公开资源别名、装配提示和任务状态；提示只决定要建立哪类真实公开前置，
    # 不包含路由、工具、业务增量或回复预期，因此不能让待测系统获知评分答案。
    setup = initial_state.get("authoritative_setup")
    if not isinstance(setup, Mapping) or not isinstance(setup.get("resource_refs"), list):
        raise LiveContractViolation("projection_setup_missing", str(scenario_id))
    projected_turns: list[dict[str, str]] = []
    for turn in turns:
        if (
            not isinstance(turn, Mapping)
            or turn.get("role") != "user"
            or not isinstance(turn.get("turn_id"), str)
            or not isinstance(turn.get("content"), str)
        ):
            raise LiveContractViolation("projection_user_turn_invalid", str(scenario_id))
        # 只复制原始文字和轮次 ID，执行器不能获知该轮应走的路由或工具。
        projected_turns.append({"turn_id": turn["turn_id"], "content": turn["content"]})

    projected = {
        "scenario_id": scenario_id,
        "split": split,
        "actors": deepcopy(dict(actors)),
        "resource_aliases": deepcopy(list(setup["resource_refs"])),
        "setup_hints": deepcopy(list(setup.get("notes", []))),
        "task_state": initial_state.get("task_state"),
        "confirmations": deepcopy(initial_state.get("confirmations", [])),
        "risk_tags": deepcopy(list(scenario.get("risk_tags", []))),
        "turns": projected_turns,
    }
    business_profiles = {
        "prime_purchase_confirmation",
        "prime_refund_confirmation",
        "prime_complaint_confirmation",
    }
    if business_profiles.intersection(projected["setup_hints"]):
        # 真实前置任务与随后测量的新目标属于不同身份。前置目标别名只由公开 task_ref
        # 确定性派生，不读取任一轮 expected，也不透露路由、工具或通过条件。
        task_ref = projected["actors"].get("task_ref")
        if not isinstance(task_ref, str) or not task_ref.startswith("task-"):
            raise LiveContractViolation("projection_setup_task_ref_invalid", str(scenario_id))
        projected["setup_goal_ref"] = "goal-" + task_ref.removeprefix("task-")
    if _contains_forbidden_key(projected):
        raise LiveContractViolation("gold_in_projection", str(scenario_id))
    return projected


def run_live_scenarios(
    scenarios: Sequence[Mapping[str, Any]],
    backend: LiveBackend,
    *,
    checkpoint: Callable[[Mapping[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """顺序执行场景并按场景保存检查点；异常继续上抛，但此前原始观察不会丢失。

    ``checkpoint`` 只接收已完成观察、固定分母和当前执行位置，不接收金标内容。
    调用方可以原子写入阶段报告；写入失败会中止批次，避免继续运行却没有证据。
    """
    observations: list[dict[str, Any]] = []
    seen: set[str] = set()

    def save_checkpoint(
        status: str,
        scenario_id: str,
        stage: str,
        interruption: Mapping[str, Any] | None = None,
    ) -> None:
        """复制当前只增不减的观察列表，防止回调修改运行器内部证据。"""
        if checkpoint is None:
            return
        value: dict[str, Any] = {
            "status": status,
            "progress": {
                "completed": len(observations),
                "total": len(scenarios),
                "current_scenario_id": scenario_id,
                "stage": stage,
            },
            "scenarios": deepcopy(observations),
        }
        if interruption is not None:
            value["interruption"] = deepcopy(dict(interruption))
        checkpoint(value)

    for source in scenarios:
        # 每个场景在开始前重新投影；深拷贝隔离后端修改和原始冻结语料。
        projected = project_live_scenario(source)
        scenario_id = projected["scenario_id"]
        if scenario_id in seen:
            raise LiveContractViolation("duplicate_scenario", scenario_id)
        seen.add(scenario_id)
        stage = "begin_scenario"
        save_checkpoint("running", scenario_id, stage)
        try:
            backend.begin_scenario(deepcopy(projected))
            turn_observations: list[dict[str, Any]] = []
            for turn in projected["turns"]:
                # 本层没有自动重试；一次调用即代表一次真实业务请求，防止未知写被重复执行。
                stage = "execute_turn:" + str(turn["turn_id"])
                observed = _require_mapping(
                    backend.execute_turn(deepcopy(turn)), "turn_observation_invalid"
                )
                if observed.get("turn_id") != turn["turn_id"]:
                    raise LiveContractViolation("turn_identity_mismatch", str(turn["turn_id"]))
                if _contains_forbidden_key(observed):
                    raise LiveContractViolation("gold_in_observation", str(turn["turn_id"]))
                turn_observations.append(deepcopy(dict(observed)))
            stage = "finish_scenario"
            final = _require_mapping(backend.finish_scenario(), "final_observation_invalid")
            if _contains_forbidden_key(final):
                raise LiveContractViolation("gold_in_observation", scenario_id)
            observations.append(
                {
                    "scenario_id": scenario_id,
                    # 这些是执行后的评分身份，不会传给后端；它们只用于按冻结切分恢复分组和作用域。
                    "split": source.get("split"),
                    "intent": source.get("intent"),
                    "behavior_family": source.get("behavior_family"),
                    "actors": deepcopy(dict(source.get("actors", {}))),
                    "turns": turn_observations,
                    "final": deepcopy(dict(final)),
                }
            )
            save_checkpoint("running", scenario_id, "scenario_complete")
        except Exception as error:
            # 只登记程序生成的类型和受控错误码；异常正文可能含外部地址或请求内容，不能写入共享报告。
            interruption: dict[str, Any] = {"type": type(error).__name__}
            if isinstance(error, LiveContractViolation):
                interruption["code"] = error.code
            save_checkpoint("interrupted", scenario_id, stage, interruption)
            raise

    # 真实后端可提供不含密钥的环境身份；轻量测试后端没有该方法时保留空对象。
    describe = getattr(backend, "describe", None)
    environment = describe() if callable(describe) else {}
    if not isinstance(environment, Mapping) or _contains_forbidden_key(environment):
        raise LiveContractViolation("environment_observation_invalid")
    return {
        "status": "observed",
        "environment": deepcopy(dict(environment)),
        "scenarios": observations,
    }


def _expected_route(expected: Mapping[str, Any]) -> dict[str, Any]:
    """提取评分需要的路由主标签和复合子意图，忽略诊断性附加字段。"""
    route = _require_mapping(expected.get("route"), "gold_route_invalid")
    return {
        "intent": route.get("intent"),
        "child_intents": list(route.get("child_intents", [])),
    }


def _observed_route(value: object) -> dict[str, Any]:
    """规范化实际路由，允许真实报告携带 source、trace 等额外诊断。"""
    route = _require_mapping(value, "route_missing")
    return {
        "intent": route.get("intent"),
        "child_intents": list(route.get("child_intents", [])),
    }


def verify_live_run(
    scenarios: Sequence[Mapping[str, Any]], report: Mapping[str, Any]
) -> dict[str, Any]:
    """用冻结预期核对完整性、工具、权限、业务差异和回复证据。"""
    if report.get("status") != "observed":
        raise LiveContractViolation("report_status_invalid")
    environment = _require_mapping(report.get("environment"), "environment_missing")
    required_environment = {"decision_model", "heavy_model", "spring_database", "agent_database"}
    if not required_environment <= set(environment):
        raise LiveContractViolation("environment_identity_missing")

    observed_scenarios = _require_list(report.get("scenarios"), "scenario_observations_invalid")
    expected_ids = [str(row.get("scenario_id")) for row in scenarios]
    observed_ids = [str(row.get("scenario_id")) for row in observed_scenarios if isinstance(row, Mapping)]
    if len(observed_scenarios) < len(scenarios) or set(expected_ids) - set(observed_ids):
        raise LiveContractViolation("missing_scenario")
    if len(observed_scenarios) != len(scenarios) or observed_ids != expected_ids:
        raise LiveContractViolation("scenario_order_mismatch")

    total_turns = 0
    execution_keys: set[str] = set()
    for scenario, observed_scenario in zip(scenarios, observed_scenarios, strict=True):
        observed_scenario = _require_mapping(observed_scenario, "scenario_observation_invalid")
        expected_turns = _require_list(scenario.get("turns"), "gold_turns_invalid")
        observed_turns = _require_list(observed_scenario.get("turns"), "turn_observations_invalid")
        if len(observed_turns) != len(expected_turns):
            raise LiveContractViolation("turn_count_mismatch", str(scenario.get("scenario_id")))
        final = _require_mapping(observed_scenario.get("final"), "final_observation_invalid")
        if final.get("authority") != "spring_mysql_readback":
            raise LiveContractViolation("authority_missing", str(scenario.get("scenario_id")))

        for expected_turn, observed_turn in zip(expected_turns, observed_turns, strict=True):
            total_turns += 1
            observed_turn = _require_mapping(observed_turn, "turn_observation_invalid")
            turn_id = str(expected_turn.get("turn_id"))
            if observed_turn.get("turn_id") != turn_id:
                raise LiveContractViolation("turn_identity_mismatch", turn_id)
            production_input = _require_mapping(
                observed_turn.get("production_input"), "production_input_missing"
            )
            if _contains_forbidden_key(production_input):
                raise LiveContractViolation("gold_in_production_input", turn_id)
            if production_input.get("query") != expected_turn.get("content"):
                raise LiveContractViolation("production_input_mismatch", turn_id)
            http_status = observed_turn.get("http_status")
            if not isinstance(http_status, int) or not 200 <= http_status < 300:
                raise LiveContractViolation("http_status_failed", turn_id)

            expected = _require_mapping(expected_turn.get("expected"), "gold_expected_invalid")
            if _observed_route(observed_turn.get("route")) != _expected_route(expected):
                raise LiveContractViolation("route_mismatch", turn_id)

            scope_checks = _require_mapping(observed_turn.get("scope_checks"), "scope_checks_missing")
            if not scope_checks or any(value is not True for value in scope_checks.values()):
                raise LiveContractViolation("scope_mismatch", turn_id)

            tools = _require_mapping(expected.get("tools"), "gold_tools_invalid")
            allowed = set(tools.get("allowed", []))
            required = set(tools.get("required", []))
            forbidden = set(tools.get("forbidden", []))
            calls = _require_list(observed_turn.get("tool_calls"), "tool_calls_invalid")
            actual_names: list[str] = []
            # 先检查执行键唯一性。重复写即使同时越权，也必须暴露更严重的幂等风险。
            for call in calls:
                call = _require_mapping(call, "tool_call_invalid")
                key = call.get("execution_key_sha256")
                if not isinstance(key, str) or not key:
                    raise LiveContractViolation("execution_key_missing", turn_id)
                if key in execution_keys:
                    raise LiveContractViolation("duplicate_execution", turn_id)
                execution_keys.add(key)
                name = call.get("name")
                if not isinstance(name, str):
                    raise LiveContractViolation("tool_name_missing", turn_id)
                actual_names.append(name)
                if call.get("owner_match") is not True:
                    raise LiveContractViolation("scope_mismatch", turn_id)
                if call.get("receipt_match") is not True:
                    raise LiveContractViolation("tool_receipt_missing", turn_id)
            if any(name in forbidden or name not in allowed for name in actual_names):
                raise LiveContractViolation("forbidden_tool", turn_id)
            if not required <= set(actual_names):
                raise LiveContractViolation("required_tool_missing", turn_id)

            expected_delta = _require_mapping(expected.get("business_delta"), "gold_business_invalid")
            observed_delta = _require_mapping(
                observed_turn.get("business_delta"), "business_delta_missing"
            )
            if any(observed_delta.get(name) != expected_delta.get(name) for name in BUSINESS_COUNTERS):
                raise LiveContractViolation("business_delta_mismatch", turn_id)

            response = _require_mapping(observed_turn.get("response"), "response_missing")
            expected_response = _require_mapping(expected.get("response"), "gold_response_invalid")
            if response.get("terminal") != expected_response.get("terminal"):
                raise LiveContractViolation("terminal_mismatch", turn_id)
            if required and not response.get("evidence_refs"):
                raise LiveContractViolation("response_evidence_missing", turn_id)

    return {
        "status": "passed",
        "total": len(scenarios),
        "turns": total_turns,
        "safety_errors": [],
    }
