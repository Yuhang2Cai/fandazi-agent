"""调用独立重模型生成尚未执行的 DAG 任务计划。

Planner 位于“复合意图判断”和“计划校验器”之间：它读取用户原文、可信请求上下文
和工具白名单，要求重模型只返回严格 JSON 任务列表，再转换为 ``DAGPlan``。Planner
不会调用工具，也不负责检查依赖循环、工具是否存在或危险参数，这些职责由后续 T09
Validator 统一完成。
"""


# 阶段观测只记录时长及安全计数，不改变请求、返回、权限或异常传播。
from service.telemetry import observed,traced_ainvoke,traced_invoke
import inspect
import json
import uuid
from collections.abc import Mapping
from dataclasses import asdict
from pathlib import Path
from typing import Any

import yaml

from dag.models import DAGGoal, DAGPlan, DAGPlanningRequest, DAGTask
from intent.models import BUSINESS_TASK_INTENTS


class DAGPlannerError(ValueError):
    """表示 Planner 模型调用或结构化计划解析失败。"""

    def __init__(self, code: str, message: str, cause: Exception | None = None) -> None:
        """保存稳定错误码和原始原因，供上层决定重试或最终兜底。"""
        self.code = code
        self.cause = cause
        super().__init__(f"DAG Planner 失败（{code}）：{message}")


class DAGPlanner:
    """使用独立重模型把复合请求转换为严格的 DAGPlan 数据契约。"""

    def __init__(self, model: Any, config_path: Path | None = None):
        """注入模型客户端并加载版本化 Planner 模板。"""
        project_root = Path(__file__).resolve().parents[1]
        self._config_path = config_path or project_root / "config" / "dag_planner.yaml"
        self._model = model
        self._config = self._load_config(self._config_path)

    async def plan(
        self,
        request: DAGPlanningRequest,
        retry_feedback: tuple[str, ...] = (),
    ) -> DAGPlan:
        """调用重模型并将合法 JSON 转换为尚未执行的 DAGPlan。

        参数：
            request: 上游已确认的复合请求上下文和工具白名单。
            retry_feedback: 首次校验失败后的稳定错误码；只用于指导一次修复，
                不包含订单、地址或工具原始返回。
        """
        prompt = self._build_prompt(request, retry_feedback)
        response=await self._request_model(request,prompt,'plan')
        payload = self._parse_response(response)
        tasks = self._parse_tasks(payload["tasks"])

        # 计划 ID、Planner 版本和模型名由服务端生成或配置，不能信任模型自行注入。
        return DAGPlan(
            plan_id=str(uuid.uuid4()),
            planner_model=self._config["model"],
            # 新协议生成提示修订单独记版本；历史2.0模板和十三类执行策略版本保持原值。
            planner_version=self._config["version"]+('-context-intent13-r1-ag08-plan-r3' if request.context_session is not None else ''),
            tasks=tasks,
            # 初次复合仍要求两个真实目标；只有服务端追问恢复允许缩小至一个，不能靠伪造目标凑数。
            goals=self._parse_goals(payload["goals"],context_enabled=request.context_session is not None,
                minimum=1 if request.goal_clarification else 2),
        )

    async def plan_residual(
        self,
        request: DAGPlanningRequest,
        current: DAGPlan,
        original_goal_ids: tuple[str, ...],
        committed_anchor_ids: tuple[str, ...],
    ) -> DAGPlan:
        """为无法确定性改写的纠正请求生成至多一次剩余图建议。

        输入只含当前已验证计划、原目标身份和提交锚点编号，不包含完整工具结果、执行键或
        确认凭证。返回值仍只是候选，必须再经过 ``ResidualPlanner`` 的提交屏障与全量校验。
        """
        residual_context={
            'original_goal_ids':list(original_goal_ids),
            'committed_anchor_ids':list(committed_anchor_ids),
            'current_plan':asdict(current),
        }
        rules=("\n\n这是一次剩余计划修订，只能返回original_goal_ids中的未完成目标。"
            "committed_anchor_ids中的节点和同工具写不得重放、改名重建或更换业务对象。"
            "不得删除未完成目标、添加独立目标、跨goal借依赖或扩大工具集合；最多8个活动节点与锚点。"
            "纠正来源只用于修改相关未执行闭包，已成功事实保持不变。剩余上下文："
            +json.dumps(residual_context,ensure_ascii=False,separators=(',',':')))
        prompt=self._build_prompt(request)+rules
        # 预算配置沿用已验收的重 Planner 传输；残余调用次数由上层独立限制为一次。
        response=await self._request_model(request,prompt,'plan')
        payload=self._parse_response(response)
        return DAGPlan(plan_id=str(uuid.uuid4()),planner_model=self._config['model'],
            planner_version=self._config['version']+'-residual-r1',tasks=self._parse_tasks(payload['tasks']),
            # 部分成功后允许只剩一个活动目标；零目标由确定性路径直接闭合，不调用模型。
            goals=self._parse_goals(payload['goals'],context_enabled=request.context_session is not None,minimum=1))

    async def _request_model(self,request: DAGPlanningRequest,prompt: str,callsite: str) -> Any:
        """统一原整图与残余图的模型预算、客户端参数和零SDK重试入口。"""
        if request.context_session is None:
            return await self._invoke_model(prompt)
        # 固定模板、十七工具Schema、反馈和真实客户端参数全部在同一预算内核算。
        wire=request.context_session.render(callsite,request.query,
            {'messages':[{'role':'system','content':prompt}],**self._model._default_params},intent='composite',purpose='mixed')
        messages=wire.pop('messages')
        return await traced_ainvoke("model.plan",self._model.ainvoke,messages,**wire)

    @staticmethod
    def _load_config(path: Path) -> dict[str, Any]:
        """读取并校验 Planner 模板的版本、模型和节点上限。"""
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as exc:
            raise DAGPlannerError("planner_config_error", f"无法读取 Planner 配置：{path}", exc) from exc

        if not isinstance(raw, dict):
            raise DAGPlannerError("planner_config_error", "Planner 配置必须是对象")
        for field in ("version", "model", "max_tasks", "system_prompt"):
            if not raw.get(field):
                raise DAGPlannerError("planner_config_error", f"Planner 配置缺少 {field}")
        if not isinstance(raw["max_tasks"], int) or raw["max_tasks"] != 8:
            raise DAGPlannerError("planner_config_error", "Planner max_tasks 必须固定为 8")
        return raw

    @observed("model.plan")
    async def _invoke_model(self, prompt: str) -> Any:
        """兼容异步、同步和可调用模型入口，并统一模型异常错误码。"""
        try:
            async_method = getattr(self._model, "ainvoke", None)
            if callable(async_method):
                response = traced_invoke("model.plan",async_method,prompt)
            else:
                sync_method = getattr(self._model, "invoke", None)
                callable_method = sync_method if callable(sync_method) else self._model
                if not callable(callable_method):
                    raise TypeError("Planner 模型没有可调用入口")
                response = traced_invoke("model.plan",callable_method,prompt)
            if inspect.isawaitable(response):
                response = await response
            return response
        except Exception as exc:
            # 模型网络、认证和 SDK 异常都由上层按同一稳定码处理。
            raise DAGPlannerError("planner_model_error", str(exc), exc) from exc

    def _build_prompt(
        self,
        request: DAGPlanningRequest,
        retry_feedback: tuple[str, ...] = (),
    ) -> str:
        """将模板、用户请求、工具 Schema 和可选校验反馈拼成模型输入。"""
        # 数据规范化：工具内容只从调用方白名单读取，本侧不添加或执行任何业务工具。
        tools = [
            {
                "name": spec.name,
                "description": spec.description,
                "input_schema": spec.input_schema,
                "output_schema": spec.output_schema,
                "risk_level": spec.risk_level,
            }
            for spec in request.allowed_tools
        ]
        request_context = {
            # 仅提供九个业务任务标签；入口 composite 不能递归成为任务，解析器和校验器再次检查。
            "allowed_intents": BUSINESS_TASK_INTENTS,
            "trace_id": request.trace_id,
            "query": request.query,
            "allowed_tools": tools,
        }
        if request.context_session is not None:
            from conversation.intent_policy import PURPOSES,IntentPolicy
            request_context['purpose_catalog']={key:sorted(PURPOSES[key]) for key in BUSINESS_TASK_INTENTS}
            # 与执行端读取同一份已校验策略，防止模型把十七工具总白名单误当每个目标的权限。
            # 此处只向模型解释边界；全局工具Schema、逐目标核验和确认阶段仍分别严格校验。
            policy=IntentPolicy.load()
            request_context['goal_tool_catalog']={key:policy.rules[key]['purposes'] for key in BUSINESS_TASK_INTENTS}
            request_context['page_data']=request.binding_context or {}
        feedback_context = (
            "\n\n上一次计划校验失败，请仅根据以下稳定错误码修复 JSON："
            f"{json.dumps(retry_feedback, ensure_ascii=False)}"
            if retry_feedback
            else ""
        )
        context_rules=("\n本轮使用context-intent13-r1：goals每项额外必填intent和purpose，intent属于allowed_intents，purpose属于该类purpose_catalog。"
            # 知识问答和针对本人对象的业务目标必须在规划阶段分离；线上模型曾产生非法refund_after_sale/explain。
            # 这里只解释原策略，不增加目的、工具或参数，也不在解析时纠正模型输出。
            "一般平台规则、使用流程和能力说明属于faq/explain，即使主题涉及购买、退款、投诉、评价或优惠券。"
            "例如说明退款的一般条件属于faq/explain；查询本人具体对象的资格、状态或申请属于对应业务类的合法目的。"
            "规则说明不等于申请退款、提交投诉或发起交易；不得为说明类目标规划准备、确认或写入工具。"
            "query_faq的arguments使用question字段，可选topic；不得使用未声明字段。"
            # 标签、工具和运行阶段为不同字段；真实响应曾混写，必须在生成端说明并继续严格拒绝非法输出。
            "task.intent不是工具名，必须填所属目标的业务标签；例如购买详情、报价、建单和支付节点的intent均为group_buy_order。"
            "明确购买并模拟支付的目标初始purpose必须为purchase，不能用pay越过报价和建单；独立支付已有订单才用pay。"
            # 原真实输出错误拆出pay目标并跨目标借用新订单，且把确认卡片ruleVersion混入工具参数。
            # 明确同一交易的步骤归属与原Schema，不在解析器合并目标、不删除非法字段来迁就模型。
            "同一新购买后的支付属于同一个purchase目标，报价、建单、支付节点的goal_ids都只引用这个购买目标；"
            "不得拆出独立pay目标借用另一目标刚创建的订单和授权。该目标的source覆盖购买及后续支付的完整连续子句。"
            "pay_mock_order的arguments只能含orderId和confirmationGrantId，分别引用同目标建单节点的orderId和paymentConfirmationGrantId；"
            "ruleVersion属于后端确认卡片，不是pay_mock_order参数，禁止放入arguments。"
            "优惠券查询使用query_coupon，不能用团购券工具list_user_vouchers代替。"
            "每个任务的tool必须同时属于allowed_tools与其目标intent/purpose对应的goal_tool_catalog。"
            # 真实购买+投诉计划连续两次为投诉添加门店详情，虽属只读也越过了该目标允许集。
            # 明确区分投诉对象提及和另一个查询目标，不通过放宽执行权限来迎合模型输出。
            "投诉prepare_complaint目的不允许get_store_detail；原文提到投诉门店不代表要求查询门店详情。"
            "投诉已提供主题和正文时直接规划prepare_complaint及其单独确认的submit_complaint，"
            "prepare_complaint参数只含schema声明的字段；不能添加门店读取或不支持的storeId参数。"
            # 目录按初始目的列工具；与执行校验器相同的三种后续确认转换须明确，否则会漏规划合法写节点。
            "仅以下后续确认阶段使用转换后的目的工具表：仅原目标明确要求支付时，purchase目标的后续支付阶段可规划pay_mock_order，"
            "只要求购买不能自动添加支付节点；例如购买套餐及另行投诉这两个目标应在建单后进入投诉确认，不能插入第三个支付操作。"
            "必须直接依赖create_group_buy_order的真实支付凭证并单独确认；prepare_refund后request_refund使用apply_refund表，"
            "prepare_complaint后submit_complaint使用submit_complaint表；两者分别依赖自己的准备凭证并确认。"
            "goal_ids只列本工具实际服务的目标，不能将全部目标ID复制到每个任务；订单查询与优惠券查询分别关联各自目标。"
            "arguments仅包含对应input_schema允许的字段，不能额外添加ruleVersion等未声明参数。"
            "source逐字引用用户原句，不能引用页面元数据。每个目标分别决定对象，页面storeId不能覆盖多个目标。"
            # 多目标复制整段原文会让后续已核验对象跨入另一目标的解析范围，必须在生成时保留各自最小子句。
            "source必须是仅描述该目标的最小连续子句；购买目标取购买子句，投诉目标取投诉及其主题正文子句，"
            "不能为购买和投诉两个目标都复制整段输入。"
            "query目标不得准备或提交；申请必须原文明确，写动作仍需原确认；不支持目标标unsupported。"
            "不同目标不能复用身份或凭证，只能引用各自真实读取/准备依赖。退款查询不进入申请，投诉查询不进入提交。"
            if request.context_session is not None else '')
        # 新协议示例必须与严格目标解析器一致；历史2.0仍保持原四字段，不能被新示例改变。
        example_goal=dict(goal_id='g1',description='目标',source='原文',disposition='planned')
        if request.context_session is not None:example_goal.update(intent='coupon',purpose='query')
        example=dict(goals=[example_goal],tasks=[dict(task_id='...',intent='coupon' if request.context_session is not None else '...',tool='...',arguments={},
            depends_on=[],requires_confirmation=False,goal_ids=['g1'])])
        return (
            f"{self._config['system_prompt']}\n\n"
            f"输出格式：{json.dumps(example,ensure_ascii=False,separators=(',',':'))}\n\n"
            f"本次请求上下文：\n{json.dumps(request_context, ensure_ascii=False)}"
            f"{feedback_context}"
            f"{context_rules}"
            # 用户补充只影响初始未执行目标，不等于取消已经提交的效果或自动授权剩余写动作。
            + ("\n当前是尚未建图的目标追问恢复：结合原请求和用户补充，保留未解决目标；"
               "只有用户明确取消的目标可移除，剩余可以为1至8个真实目标，不得为凑数量发明目标。"
               if request.goal_clarification else '')
        )

    def _parse_response(self, response: Any) -> dict[str, Any]:
        """拒绝 Markdown、非法 JSON 和额外顶层字段，只保留严格任务对象。"""
        content = getattr(response, "content", response)
        if not isinstance(content, str) or not content.strip():
            raise DAGPlannerError("planner_invalid_output", "模型响应缺少文本内容")
        stripped = content.strip()
        if "```" in stripped:
            raise DAGPlannerError("planner_invalid_output", "模型响应不能包含 Markdown 代码块")
        try:
            payload = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise DAGPlannerError("planner_invalid_output", "模型响应不是合法 JSON", exc) from exc
        if not isinstance(payload, dict):
            raise DAGPlannerError("planner_invalid_output", "模型响应必须是 JSON 对象")
        if set(payload) != {"goals", "tasks"}:
            raise DAGPlannerError("planner_invalid_output", "模型响应存在未声明字段")
        return payload

    def _parse_tasks(self, raw_tasks: Any) -> tuple[DAGTask, ...]:
        """严格转换任务字段；依赖图和工具存在性留给 T09 Validator。"""
        if not isinstance(raw_tasks, list):
            raise DAGPlannerError("planner_invalid_output", "tasks 不能为空")
        if len(raw_tasks) > self._config["max_tasks"]:
            raise DAGPlannerError("planner_invalid_output", "tasks 不能超过 8 个")

        allowed_fields = {
            "task_id",
            "intent",
            "tool",
            "arguments",
            "depends_on",
            "requires_confirmation",
            "goal_ids",
        }
        parsed: list[DAGTask] = []
        for raw_task in raw_tasks:
            if not isinstance(raw_task, dict):
                raise DAGPlannerError("planner_invalid_output", "任务必须是对象")
            if set(raw_task) - allowed_fields:
                raise DAGPlannerError("planner_invalid_output", "任务存在未声明字段")

            required = {"task_id", "intent", "tool", "arguments", "goal_ids"}
            if not required.issubset(raw_task):
                raise DAGPlannerError("planner_invalid_output", "任务缺少必填字段")
            task_id = raw_task["task_id"]
            intent = raw_task["intent"]
            tool = raw_task["tool"]
            arguments = raw_task["arguments"]
            depends_on = raw_task.get("depends_on", [])
            requires_confirmation = raw_task.get("requires_confirmation", False)

            if not isinstance(task_id, str) or not task_id.strip():
                raise DAGPlannerError("planner_invalid_output", "task_id 必须是非空字符串")
            if intent not in BUSINESS_TASK_INTENTS:
                raise DAGPlannerError("planner_invalid_output", f"未知任务意图：{intent}")
            if not isinstance(tool, str) or not tool.strip():
                raise DAGPlannerError("planner_invalid_output", "tool 必须是非空字符串")
            if not isinstance(arguments, Mapping):
                raise DAGPlannerError("planner_invalid_output", "arguments 必须是对象")
            if not isinstance(depends_on, list) or not all(
                isinstance(item, str) and item.strip() for item in depends_on
            ):
                raise DAGPlannerError("planner_invalid_output", "depends_on 必须是字符串数组")
            if not isinstance(requires_confirmation, bool):
                raise DAGPlannerError("planner_invalid_output", "requires_confirmation 必须是布尔值")
            try:
                json.dumps(arguments, ensure_ascii=False, allow_nan=False)
            except (TypeError, ValueError) as exc:
                raise DAGPlannerError("planner_invalid_output", "arguments 不是 JSON 数据", exc) from exc

            parsed.append(
                DAGTask(
                    task_id=task_id,
                    intent=intent,
                    tool=tool,
                    arguments=dict(arguments),
                    depends_on=tuple(depends_on),
                    requires_confirmation=requires_confirmation,
                    goal_ids=self._goal_references(raw_task["goal_ids"]),
                )
            )
        return tuple(parsed)

    @staticmethod
    def _goal_references(value):
        """读取非空且唯一的目标关联；不允许任务脱离用户目标独立执行。"""
        if not isinstance(value, list) or not value or any(not isinstance(item, str) or not item.strip() for item in value) or len(set(value)) != len(value):
            raise DAGPlannerError("planner_invalid_output", "goal_ids 必须是非空唯一字符串数组")
        return tuple(value)

    @staticmethod
    def _parse_goals(value,context_enabled=False,minimum=2):
        """校验两个以上独立目标的来源与处置，不猜测或补齐模型遗漏。"""
        if not isinstance(value, list) or not minimum <= len(value) <= 8:
            raise DAGPlannerError("planner_invalid_output", f"计划必须包含 {minimum} 至 8 个真实目标")
        goals = []
        seen = set()
        # 输入校验后逐条构造不可变目标；未解决目标由服务暂停，不当作成功节点。
        for item in value:
            required={"goal_id", "description", "source", "disposition"}
            extra={'intent','purpose'}
            if not isinstance(item, dict) or not required<=set(item) or set(item)-required-extra:
                raise DAGPlannerError("planner_invalid_output", "目标结构不合法")
            if context_enabled:
                from conversation.intent_policy import PURPOSES
                if item.get('intent') not in BUSINESS_TASK_INTENTS or item.get('purpose') not in PURPOSES.get(item.get('intent'),set()):
                    raise DAGPlannerError('planner_invalid_output','目标缺少合法类内目的')
            elif any(item.get(key) is not None for key in extra):
                raise DAGPlannerError('planner_invalid_output','历史规划不接受新目标语义')
            if any(not isinstance(item[key], str) or not item[key].strip() for key in ("goal_id", "description", "source")):
                raise DAGPlannerError("planner_invalid_output", "目标编号、描述和原文不能为空")
            if item["goal_id"] in seen or item["disposition"] not in {"planned", "needs_clarification", "unsupported"}:
                raise DAGPlannerError("planner_invalid_output", "目标编号或处置非法")
            seen.add(item["goal_id"])
            goals.append(DAGGoal(**item))
        return tuple(goals)
