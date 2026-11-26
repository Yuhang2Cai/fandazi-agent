"""AG04 剩余计划计算与验证。

本模块只处理已经存在的目标集合：先固定真实业务提交形成的锚点，再根据有来源的纠正
计算失效依赖闭包，最后对整张候选图执行结构、目标归属和工具目的校验。它不调用工具、
不保存版本，也不把模型建议当成可执行事实；网络提交由 ``GoalRevisionCoordinator`` 负责。
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, replace
import inspect
from typing import Any

from conversation.intent_policy import IntentPolicy
from dag.models import DAGGoal, DAGPlan, DAGTask
from dag.tool_registry import ToolRegistry
from dag.validator import DAGPlanValidator
from goals.models import EvidenceRecord, GoalContract, SourceRef
from goals.recovery import argument_fingerprint


# 只有四个真实业务写能形成不可重放的提交锚点；准备工具仍可在新版本重新核验资格。
WRITE_TOOLS = frozenset({"create_group_buy_order", "pay_mock_order", "request_refund", "submit_complaint"})

# 合同采用业务字段名，工具 Schema 采用传输字段名；这里只支持已审核的确定性映射。
CONSTRAINT_ARGUMENTS = {
    "budget_max_cents": "maxPriceCents",
    "city": "cityCode",
    "city_code": "cityCode",
    "store_id": "storeId",
    "deal_id": "dealId",
    "order_id": "orderId",
    "voucher_id": "voucherId",
    "quantity": "quantity",
    "rating": "rating",
    "status": "status",
}


@dataclass(frozen=True)
class GoalCorrection:
    """一次用户纠正的可信来源和作用范围。

    ``source_ref`` 必须来自当前会话 epoch 的原始用户消息；``goal_ids`` 只允许引用原合同。
    ``drop_goal_ids`` 表示用户明确放弃未完成目标，仍由上层把取消合同留在历史中。
    """

    source_ref: SourceRef | None
    goal_ids: tuple[str, ...]
    changed_constraints: Mapping[str, Any]
    drop_goal_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class ResidualPlanResult:
    """返回通过全量校验的活动图及证据复用边界。"""

    plan: DAGPlan
    contracts: tuple[GoalContract, ...]
    committed_anchor_ids: tuple[str, ...]
    invalidated_node_ids: tuple[str, ...]
    reused_node_ids: tuple[str, ...]
    cancelled_goal_ids: tuple[str, ...]
    model_attempts: int = 0


class ResidualPlanError(ValueError):
    """稳定拒绝剩余图，并携带必须保留的提交锚点和原证据。"""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        committed_anchor_ids: Sequence[str] = (),
        preserved_evidence: Sequence[EvidenceRecord] = (),
    ) -> None:
        """保存稳定错误码；错误文本不包含业务对象、凭证或完整模型输出。"""
        self.code = code
        self.committed_anchor_ids = tuple(committed_anchor_ids)
        self.preserved_evidence = tuple(preserved_evidence)
        super().__init__(f"剩余计划无效（{code}）：{message}")


class ResidualPlanner:
    """以确定性规则计算剩余图；仅在确定性改写不足时允许上层提供一次模型候选。"""

    def __init__(self, registry: ToolRegistry, policy: IntentPolicy | None = None) -> None:
        """注入本轮真实工具目录；目的规则读取与正常 DAG 执行相同的审核配置。"""
        self.registry = registry
        self.policy = policy or IntentPolicy.load()

    def build(
        self,
        current: DAGPlan,
        contracts: Sequence[GoalContract],
        evidence: Sequence[EvidenceRecord],
        *,
        correction: GoalCorrection | None = None,
        candidate: DAGPlan | None = None,
        model_attempts: int = 0,
    ) -> ResidualPlanResult:
        """固定提交事实、计算失效闭包并验证整张候选图。

        参数：
            current: 当前已经激活并执行过的计划。
            contracts: 当前目标合同，包含已完成与未完成目标。
            evidence: 已持久化的安全证据；完整工具响应不会进入本方法。
            correction: 可选的本轮原文纠正及作用范围。
            candidate: 可选模型建议；缺省时只做确定性裁剪和字段替换。
            model_attempts: 上层实际调用残余模型的次数，只能为零或一。

        返回：
            通过全部校验的活动图、更新合同、失效节点和可复用证据节点。

        异常：
            ``ResidualPlanError`` 表示整图拒绝；调用方必须保留其携带的原证据。
        """
        original_contracts = tuple(contracts)
        records = tuple(evidence)
        if not original_contracts or len({item.goal_id for item in original_contracts}) != len(original_contracts):
            raise ResidualPlanError("invalid_original_goals", "原目标合同缺失或重复", preserved_evidence=records)
        if model_attempts not in {0, 1}:
            raise ResidualPlanError("residual_model_limit", "残余模型最多调用一次", preserved_evidence=records)

        by_goal = {item.goal_id: item for item in original_contracts}
        anchors = self._committed_anchors(current, by_goal, records)
        anchor_ids = tuple(task.task_id for task in current.tasks if task.task_id in anchors)
        cancelled: set[str] = set()
        updated_contracts = original_contracts
        invalidated: set[str] = set()

        if correction is not None:
            self._validate_correction(correction, by_goal, anchors, anchor_ids, records)
            cancelled = set(correction.drop_goal_ids)
            invalidated = self._affected_closure(current, correction)
            updated_contracts = self._apply_contract_correction(original_contracts, correction)

        # 先构造确定性候选：移除提交锚点和明确取消目标，并只替换已有审核字段。
        deterministic, represented = self._deterministic_plan(current, anchors, correction, cancelled)
        if candidate is None:
            candidate = deterministic
            if correction is not None and set(correction.changed_constraints) - represented:
                raise ResidualPlanError(
                    "residual_model_required",
                    "纠正字段无法由现有图确定性映射",
                    committed_anchor_ids=anchor_ids,
                    preserved_evidence=records,
                )

        self._validate_candidate(current, candidate, updated_contracts, anchors, cancelled, records, anchor_ids)
        # 模型候选可以为未执行读取换节点ID；合同必须随最终合法图更新，否则后续评价器会继续等待
        # 已不存在的旧节点。真实已提交锚点仍按原ID保留，确保历史效果不会因重规划消失。
        active_nodes_by_goal: dict[str, list[str]] = {}
        for task in candidate.tasks:
            for goal_id in task.goal_ids:
                active_nodes_by_goal.setdefault(goal_id, []).append(task.task_id)
        normalized_contracts = tuple(
            replace(
                item,
                node_ids=tuple(
                    dict.fromkeys(
                        (
                            *(node_id for node_id in item.node_ids if node_id in anchors),
                            *active_nodes_by_goal.get(item.goal_id, ()),
                        )
                    )
                ),
            )
            for item in updated_contracts
        )
        # 节点上限包含仍被剩余目标引用的提交锚点，不能只数模型返回的活动节点。
        referenced_anchors = {
            node
            for item in normalized_contracts
            if not item.cancelled and item.goal_id not in cancelled
            for node in item.node_ids
            if node in anchors
        }
        if len(candidate.tasks) + len(referenced_anchors) > DAGPlanValidator.MAX_TASKS:
            raise ResidualPlanError(
                "residual_node_limit_exceeded",
                "活动节点与提交锚点合计超过八个",
                committed_anchor_ids=anchor_ids,
                preserved_evidence=records,
            )

        candidate_nodes = {task.task_id for task in candidate.tasks}
        evidence_nodes = {item.node_id for item in records}
        reused = tuple(
            task.task_id
            for task in current.tasks
            if task.task_id in candidate_nodes and task.task_id in evidence_nodes and task.task_id not in invalidated and task.task_id not in anchors
        )
        return ResidualPlanResult(
            plan=candidate,
            contracts=normalized_contracts,
            committed_anchor_ids=anchor_ids,
            invalidated_node_ids=tuple(task.task_id for task in current.tasks if task.task_id in invalidated),
            reused_node_ids=reused,
            cancelled_goal_ids=tuple(item.goal_id for item in original_contracts if item.goal_id in cancelled),
            model_attempts=model_attempts,
        )

    async def replan(
        self,
        current: DAGPlan,
        contracts: Sequence[GoalContract],
        evidence: Sequence[EvidenceRecord],
        correction: GoalCorrection,
        propose: Callable[[], DAGPlan | Awaitable[DAGPlan]],
    ) -> ResidualPlanResult:
        """先尝试确定性改写，仅在字段无法映射时调用一次受约束 Planner。

        Planner 异常、超时或非法结果统一拒绝；异常对象继续携带原证据和提交锚点，调用方
        不得据此清空检查点、改写成功事实或换一个请求继续执行。
        """
        try:
            return self.build(current, contracts, evidence, correction=correction)
        except ResidualPlanError as deterministic:
            if deterministic.code != "residual_model_required":
                raise
        try:
            proposed = propose()
            if inspect.isawaitable(proposed):
                proposed = await proposed
            if not isinstance(proposed, DAGPlan):
                raise TypeError("Planner 未返回 DAGPlan")
            return self.build(current, contracts, evidence, correction=correction, candidate=proposed, model_attempts=1)
        except ResidualPlanError:
            raise
        except Exception as error:
            anchors = self._committed_anchors(current, {item.goal_id: item for item in contracts}, tuple(evidence))
            raise ResidualPlanError(
                "residual_model_failed",
                "残余模型调用失败或超时",
                committed_anchor_ids=tuple(task.task_id for task in current.tasks if task.task_id in anchors),
                preserved_evidence=tuple(evidence),
            ) from error

    @staticmethod
    def _committed_anchors(
        current: DAGPlan,
        contracts: Mapping[str, GoalContract],
        records: Sequence[EvidenceRecord],
    ) -> dict[str, tuple[EvidenceRecord, ...]]:
        """只把同作用域、同目标、真实写工具且已提交的证据认作不可变锚点。"""
        by_task = {task.task_id: task for task in current.tasks}
        grouped: dict[str, list[EvidenceRecord]] = {}
        for record in records:
            contract = contracts.get(record.goal_id)
            task = by_task.get(record.node_id)
            if (
                contract is None
                or record.scope != contract.scope
                or task is None
                or task.tool != record.tool_name
                or task.tool not in WRITE_TOOLS
                or record.facts.get("receipt_committed") is not True
            ):
                continue
            grouped.setdefault(record.node_id, []).append(record)
        return {key: tuple(value) for key, value in grouped.items()}

    @staticmethod
    def _validate_correction(
        correction: GoalCorrection,
        contracts: Mapping[str, GoalContract],
        anchors: Mapping[str, tuple[EvidenceRecord, ...]],
        anchor_ids: tuple[str, ...],
        records: Sequence[EvidenceRecord],
    ) -> None:
        """核对纠正来源、目标范围和已提交边界；空改动不能伪造 revision。"""
        if not isinstance(correction.source_ref, SourceRef):
            raise ResidualPlanError("correction_source_missing", "纠正缺少可信原文来源", committed_anchor_ids=anchor_ids, preserved_evidence=records)
        targets = tuple(dict.fromkeys(correction.goal_ids))
        dropped = tuple(dict.fromkeys(correction.drop_goal_ids))
        if not targets or len(targets) != len(correction.goal_ids) or len(dropped) != len(correction.drop_goal_ids):
            raise ResidualPlanError("invalid_correction_scope", "纠正目标范围为空或重复", committed_anchor_ids=anchor_ids, preserved_evidence=records)
        if any(goal_id not in contracts for goal_id in targets + dropped):
            raise ResidualPlanError("cross_goal_correction", "纠正引用原合同之外的目标", committed_anchor_ids=anchor_ids, preserved_evidence=records)
        epochs = {contracts[goal_id].scope.epoch for goal_id in targets + dropped}
        if epochs != {correction.source_ref.conversation_epoch}:
            raise ResidualPlanError("correction_source_scope_mismatch", "纠正来源不属于目标 epoch", committed_anchor_ids=anchor_ids, preserved_evidence=records)
        if not isinstance(correction.changed_constraints, Mapping) or (not correction.changed_constraints and not dropped):
            raise ResidualPlanError("empty_correction", "纠正没有条件变化或明确取消", committed_anchor_ids=anchor_ids, preserved_evidence=records)
        committed_goals = {record.goal_id for values in anchors.values() for record in values}
        if set(targets) & committed_goals and correction.changed_constraints:
            raise ResidualPlanError(
                "committed_goal_immutable",
                "已提交目标只能保留历史事实，不能在原写节点内改对象或条件",
                committed_anchor_ids=anchor_ids,
                preserved_evidence=records,
            )

    @staticmethod
    def _affected_closure(current: DAGPlan, correction: GoalCorrection) -> set[str]:
        """从实际承载纠正字段的节点开始向后遍历，覆盖共享读取的所有消费者。"""
        targets = set(correction.goal_ids)
        fields = {CONSTRAINT_ARGUMENTS.get(name, name) for name in correction.changed_constraints}
        seeds = {
            task.task_id
            for task in current.tasks
            if set(task.goal_ids) & targets and fields & set(task.arguments)
        }
        # 找不到确定字段时先标记目标全部节点；随后 ``build`` 会要求一次模型建议，旧证据仍全部失效。
        if not seeds and correction.changed_constraints:
            seeds = {task.task_id for task in current.tasks if set(task.goal_ids) & targets}
        affected = set(seeds)
        changed = True
        while changed:
            changed = False
            for task in current.tasks:
                if task.task_id not in affected and set(task.depends_on) & affected:
                    affected.add(task.task_id)
                    changed = True
        return affected

    @staticmethod
    def _apply_contract_correction(
        contracts: tuple[GoalContract, ...],
        correction: GoalCorrection,
    ) -> tuple[GoalContract, ...]:
        """更新目标合同条件与来源；未受影响目标逐对象原样复用。"""
        targets = set(correction.goal_ids)
        dropped = set(correction.drop_goal_ids)
        result: list[GoalContract] = []
        for item in contracts:
            if item.goal_id in targets:
                constraints = dict(item.constraints)
                constraints.update(correction.changed_constraints)
                result.append(
                    replace(
                        item,
                        constraints=constraints,
                        source_ref=correction.source_ref,
                        supersedes=tuple(dict.fromkeys((*item.supersedes, item.source_ref.source_message_id))),
                        cancelled=item.goal_id in dropped,
                    )
                )
            elif item.goal_id in dropped:
                result.append(replace(item, source_ref=correction.source_ref, cancelled=True))
            else:
                result.append(item)
        return tuple(result)

    @staticmethod
    def _deterministic_plan(
        current: DAGPlan,
        anchors: Mapping[str, tuple[EvidenceRecord, ...]],
        correction: GoalCorrection | None,
        cancelled: set[str],
    ) -> tuple[DAGPlan, set[str]]:
        """裁去提交锚点并替换现有参数；不推导新节点、工具或独立目标。"""
        targets = set(correction.goal_ids) if correction is not None else set()
        replacements = {
            CONSTRAINT_ARGUMENTS.get(name, name): value
            for name, value in (correction.changed_constraints.items() if correction is not None else ())
        }
        represented: set[str] = set()
        tasks: list[DAGTask] = []
        for task in current.tasks:
            if task.task_id in anchors:
                continue
            remaining_goals = tuple(goal_id for goal_id in task.goal_ids if goal_id not in cancelled)
            if not remaining_goals:
                continue
            arguments = dict(task.arguments)
            if targets & set(remaining_goals):
                for source_name, value in (correction.changed_constraints.items() if correction is not None else ()):
                    field = CONSTRAINT_ARGUMENTS.get(source_name, source_name)
                    if field in arguments:
                        arguments[field] = value
                        represented.add(source_name)
            dependencies = tuple(item for item in task.depends_on if item not in anchors)
            tasks.append(replace(task, arguments=arguments, depends_on=dependencies, goal_ids=remaining_goals))
        active_goal_ids = {goal_id for task in tasks for goal_id in task.goal_ids}
        goals = tuple(item for item in current.goals if item.goal_id in active_goal_ids and item.goal_id not in cancelled)
        return replace(current, tasks=tuple(tasks), goals=goals), represented

    def _validate_candidate(
        self,
        current: DAGPlan,
        candidate: DAGPlan,
        contracts: Sequence[GoalContract],
        anchors: Mapping[str, tuple[EvidenceRecord, ...]],
        cancelled: set[str],
        records: Sequence[EvidenceRecord],
        anchor_ids: tuple[str, ...],
    ) -> None:
        """按目标集合、提交重放、依赖归属、工具目的和原 Validator 的顺序整体拒绝非法图。"""
        by_contract = {item.goal_id: item for item in contracts}
        original_ids = set(by_contract)
        candidate_ids = {item.goal_id for item in candidate.goals}
        if candidate_ids - original_ids:
            raise ResidualPlanError("new_goal_not_allowed", "剩余图包含原合同之外的新目标", committed_anchor_ids=anchor_ids, preserved_evidence=records)
        if candidate_ids & cancelled:
            raise ResidualPlanError("cancelled_goal_reappeared", "已明确取消目标重新出现在活动图", committed_anchor_ids=anchor_ids, preserved_evidence=records)

        # 仍有非锚点节点的目标必须保留；这一步先于写重放检查，明确指出模型删目标而非其他派生错误。
        remaining_by_goal = {
            item.goal_id: {node for node in item.node_ids if node not in anchors}
            for item in contracts
            if not item.cancelled and item.goal_id not in cancelled
        }
        required = {goal_id for goal_id, nodes in remaining_by_goal.items() if nodes}
        if required - candidate_ids:
            raise ResidualPlanError("goal_deleted", "候选图删除了未完成目标", committed_anchor_ids=anchor_ids, preserved_evidence=records)

        for item in candidate.goals:
            contract = by_contract[item.goal_id]
            if item.intent != contract.intent or item.purpose != contract.purpose:
                raise ResidualPlanError("goal_semantics_changed", "候选图改变了原目标意图或目的", committed_anchor_ids=anchor_ids, preserved_evidence=records)

        committed_signatures = {
            (record.goal_id, record.tool_name, record.argument_digest)
            for values in anchors.values()
            for record in values
        }
        by_task = {task.task_id: task for task in candidate.tasks}
        for task in candidate.tasks:
            if task.task_id in anchors or any(
                (goal_id, task.tool, argument_fingerprint(task.arguments)) in committed_signatures
                for goal_id in task.goal_ids
            ):
                raise ResidualPlanError("committed_write_replay", "候选图重放已提交写", committed_anchor_ids=anchor_ids, preserved_evidence=records)
            if any(goal_id not in candidate_ids for goal_id in task.goal_ids):
                raise ResidualPlanError("cross_goal_reference", "节点引用非活动目标", committed_anchor_ids=anchor_ids, preserved_evidence=records)
            contract_rows = [by_contract[goal_id] for goal_id in task.goal_ids]
            if any(task.intent != contract.intent for contract in contract_rows):
                raise ResidualPlanError("goal_task_intent_mismatch", "节点意图与目标合同不一致", committed_anchor_ids=anchor_ids, preserved_evidence=records)
            if not all(self._tool_allowed(contract, task) for contract in contract_rows):
                raise ResidualPlanError("goal_tool_not_allowed", "节点工具不属于目标目的允许集", committed_anchor_ids=anchor_ids, preserved_evidence=records)
            for dependency_id in task.depends_on:
                dependency = by_task.get(dependency_id)
                # 不存在依赖由通用 Validator 给出稳定结构错误；这里只判断存在节点之间的目标越界。
                if dependency is not None and not (set(dependency.goal_ids) & set(task.goal_ids)):
                    raise ResidualPlanError("cross_goal_dependency", "节点依赖了完全不同目标的结果", committed_anchor_ids=anchor_ids, preserved_evidence=records)

        validation = DAGPlanValidator().validate(candidate, self.registry)
        if not validation.valid:
            code = validation.errors[0].code
            raise ResidualPlanError(code, "候选图未通过完整 DAG 校验", committed_anchor_ids=anchor_ids, preserved_evidence=records)

    def _tool_allowed(self, contract: GoalContract, task: DAGTask) -> bool:
        """沿用十三类目的目录，并只开放三条已有准备到确认的受控转换。"""
        purposes = self.policy.rules.get(contract.intent, {}).get("purposes", {})
        allowed = set(purposes.get(contract.purpose, ()))
        if task.requires_confirmation and contract.intent == "refund_after_sale" and contract.purpose == "prepare_refund" and task.tool == "request_refund":
            allowed = set(purposes.get("apply_refund", ()))
        elif task.requires_confirmation and contract.intent == "complaint" and contract.purpose == "prepare_complaint" and task.tool == "submit_complaint":
            allowed = set(purposes.get("submit_complaint", ()))
        elif task.requires_confirmation and contract.intent == "group_buy_order" and contract.purpose == "purchase" and task.tool == "pay_mock_order":
            allowed = set(purposes.get("pay", ()))
        return task.tool in allowed
