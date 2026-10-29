"""团购 DAG 桥接：重模型生成计划，可信检查点恢复，Spring 凭证控制每一个写节点。"""

import asyncio
import json
import re
import time
from dataclasses import asdict, replace

from dag.executor import DAGExecutor
from dag.models import DAGGoal, DAGPlan, DAGPlanningRequest, DAGTask, DAGTaskResult, ToolSpec
from dag.tool_adapters import ToolExecutionError
from dag.tool_registry import ToolRegistry
from dag.validator import DAGPlanValidator
from service.models import ToolFailure
from service.knowledge_answer import knowledge_fragments
from goals.recovery import RecoveryDeadline, RecoveryDisposition


# 写动作只能引用各自准备节点的凭证；不能使用模型编造的值或复用另一动作授权。
PREPARATIONS = {"request_refund": ("prepare_refund", "confirmationGrantId"),
                "submit_complaint": ("prepare_complaint", "confirmationGrantId"),
                "create_group_buy_order": ("create_purchase_quote", "confirmationGrantId"),
                "pay_mock_order": ("create_group_buy_order", "paymentConfirmationGrantId")}

# 用户步骤名称与模型工具说明分离：这里只定义展示文案，数量、结果与进度状态仍由真实调用决定。
PROGRESS_LABELS = {
    "search_stores": "查找门店", "get_store_detail": "查询门店详情",
    "list_deal_packages": "整理团购套餐", "get_deal_detail": "查询套餐详情",
    "search_reviews": "查询门店评价", "list_user_orders": "查询本人订单",
    "get_order_detail": "查询订单详情", "list_user_vouchers": "查询本人团购券",
    "create_purchase_quote": "核对购买报价", "prepare_refund": "核对退款资格",
    "prepare_complaint": "核对投诉信息", "create_group_buy_order": "提交团购订单",
    "pay_mock_order": "处理模拟支付", "request_refund": "提交退款申请",
    "query_coupon": "查询本人优惠券", "query_faq": "查询平台帮助", "submit_complaint": "提交投诉",
}

# 只有这些页面字段允许进入重模型规划上下文；其余请求字段可能包含凭证或持久化状态。
PLANNER_CONTEXT_FIELDS = {"cityCode", "selectedStoreId", "selectedDealId", "latitude", "longitude"}

# 会话解析器使用资源类型保存已验证对象，规划器则使用页面字段名；该映射是两者之间的最小桥接合同。
PLANNER_BINDING_FIELDS = {"store": "selectedStoreId", "deal": "selectedDealId"}


def _trusted_binding_context(request_context, bindings):
    """构造复合规划可见的可信对象上下文。

    参数 ``request_context`` 是当前页面随本轮请求提供的上下文，显式页面对象具有最高优先级。
    参数 ``bindings`` 是上下文解析器已经完成身份和作用域核验的对象绑定。历史绑定只有在同一资源
    类型恰好剩一个未排除对象时才会补入，避免多对象场景由运行时静默替用户选择。

    返回值只包含规划白名单字段，不携带来源事件、用户身份、凭证或其他内部状态。
    """
    # 先复制当前页面明确提供的白名单字段，防止历史焦点覆盖用户正在查看的对象。
    context = {
        key: value for key, value in request_context.items()
        if key in PLANNER_CONTEXT_FIELDS
    }

    # 每种资源分别收集有效标识；重复来源指向同一对象时仍视为唯一对象。
    for resource_type, field_name in PLANNER_BINDING_FIELDS.items():
        if context.get(field_name):
            continue
        resource_ids = {
            item.get("resource_id")
            for item in bindings
            if isinstance(item, dict)
            and item.get("resource_type") == resource_type
            and item.get("excluded") is not True
            and isinstance(item.get("resource_id"), str)
            and item.get("resource_id")
        }
        # 只有唯一候选才可成为规划参数；零个或多个候选都交给规划/澄清流程处理。
        if len(resource_ids) == 1:
            context[field_name] = next(iter(resource_ids))
    return context


def _resolved_schema(value, document, path=()):
    """展开本地 JSON Schema 引用，Planner 只看该工具实际结构，不重复复制整份 17 工具文档。"""
    if isinstance(value, list):
        return [_resolved_schema(item, document, path) for item in value]
    if not isinstance(value, dict):
        return value
    if "$ref" in value:
        reference = value["$ref"]
        if not reference.startswith("#/") or reference in path:
            raise ToolFailure("VALIDATION_ERROR", "工具 Schema 引用不受支持")
        target = document
        # 仅解析受控配置的 JSON Pointer，不访问网络地址，也不执行用户输入。
        for key in reference[2:].split("/"):
            target = target[key.replace("~1", "/").replace("~0", "~")]
        return _resolved_schema(target, document, (*path, reference))
    return {key: _resolved_schema(item, document, path) for key, item in value.items()}


class SpringDagRegistry(ToolRegistry):
    """按唯一 YAML 白名单绑定真实 Spring 客户端，成功后立即保存节点输出。"""

    def __init__(self, engine, state, request, emit):
        """不加载历史默认工具；生产可用集合严格等于当前 17 个团购工具。"""
        self.engine, self.state, self.request, self.emit = engine, state, request, emit
        # 原生RunEngine支持准备/网络/应用分离；旧显式组件替身缺能力时保持其原接口。
        self.read_batches_enabled=callable(getattr(engine,'read_many',None))
        # 仅2.3在计划与活动合同版本核对后注入；规划阶段和旧协议不能提前登记目标证据。
        self.goal_runtime = None
        specs = tuple(ToolSpec(name=item["name"], description=item["description"], input_schema=item["input"],
                               output_schema=_resolved_schema(item["output"]["schema"], engine.contracts.tools),
                               risk_level="high_risk" if item["confirmationRequired"] else
                               "write" if item["risk"] == "WRITE_PREVIEW" else "read")
                      for item in engine.contracts.by_name.values())
        super().__init__(specs=specs)

    async def invoke_task(self, task_id, name, arguments,*,_first_outcome=None,_started_ns=None,_deadline=None):
        """调用节点并落库；批次的首结果只消费一次，原只读恢复/未知写核查仍按原预算执行。"""
        started_ms=(time.monotonic_ns() if _started_ns is None else _started_ns)//1_000_000
        first_outcome=_first_outcome

        async def capture_failure(error):
            """把一次实际失败覆盖到当前节点证据，并在任何后续恢复动作之前持久化。"""
            self.state["uncertain"] = self.state.get("uncertain", False) or error.uncertain
            if self.goal_runtime is not None:
                action=self.state.get('taskActions',{}).get(task_id,{})
                self.goal_runtime.capture_failure(task_id,name,arguments,error_code=error.code,retryable=error.retryable,
                    uncertain=error.uncertain,action_version=action.get('version',self.state.get('actionVersion',1)))
                self.state['goalEvidenceRefs']=self.goal_runtime.evidence_refs()
                await self.engine.save(self.state)

        async def call_backend():
            """执行同一节点和参数；动作版本由 TaskRuntime 的持久记录决定。"""
            nonlocal first_outcome
            if first_outcome is not None:
                # 这是当前批次已经真实调用并串行应用的首结果，不是跨轮缓存或模型伪造。
                # 消费后清空，原恢复策略若批准第二次读取，必须重新执行真实_call。
                value=first_outcome;first_outcome=None
                if value.error is not None:raise value.error
                return value.result
            return await self.engine._call(self.state, self.request, self.emit, name, arguments,
                                           PROGRESS_LABELS.get(name, "处理请求"), task_id=task_id)

        try:
            # 保留白名单校验；未补显示名的新工具也不把内部协议文档泄露到聊天进度中。
            self.require(name)
            result = await call_backend()
        except ToolFailure as error:
            # 失败同样是完成判定所需证据；必须在DAG聚合和公开停点之前落入原检查点。
            await capture_failure(error)
            if self.goal_runtime is None:
                raise ToolExecutionError(name, error.code, "后端工具未完成") from error
            configured_task_runtime=getattr(self.engine,"task_runtime",None)
            task_runtime=configured_task_runtime if configured_task_runtime is not None and configured_task_runtime.active() else None
            if task_runtime is None:
                raise ToolExecutionError(name, error.code, "后端工具未完成") from error

            # 先读持久次数和期限，再由纯策略裁决；重连不会把 attempts_used 恢复为零。
            provisional=self.goal_runtime.recover(task_id,name,arguments,error_code=error.code,retryable=error.retryable,
                uncertain=error.uncertain,elapsed_ms=max(0,(time.monotonic_ns()//1_000_000)-started_ms))
            if provisional.disposition==RecoveryDisposition.RETRY_READ:
                attempts,elapsed_ms,remaining_ms=await task_runtime.read_retry_status(self.state,task_id,provisional)
                decision=self.goal_runtime.recover(task_id,name,arguments,error_code=error.code,retryable=error.retryable,
                    uncertain=error.uncertain,attempts_used=attempts,elapsed_ms=elapsed_ms)
            else:
                decision=provisional;remaining_ms=0

            if _deadline is not None:
                # 读取恢复沿用原DAG剩余预算，不能因首结果已预取或串行应用而多获得一次完整期限。
                remaining_ms=min(remaining_ms,max(0,int((_deadline-time.monotonic())*1000)))
            if decision.disposition==RecoveryDisposition.RETRY_READ and remaining_ms>0:
                # 单调时钟约束退避和第二次读取；第二次动作版本在真实HTTP之前持久化。
                deadline=RecoveryDeadline(total_ms=remaining_ms,now_ms=lambda:time.monotonic_ns()//1_000_000)
                if await deadline.wait(decision.delay_ms):
                    try:
                        await task_runtime.prepare_read_retry(self.state,task_id,name,arguments,decision)
                        # 退避、围栏复核和新动作版本持久化共用同一单调窗口，不能在准备后重置十秒预算。
                        remaining_after_prepare=deadline.remaining_ms()
                        if remaining_after_prepare<=0:
                            raise asyncio.TimeoutError
                        timeout_seconds=remaining_after_prepare/1000
                        result=await asyncio.wait_for(call_backend(),timeout=timeout_seconds)
                    except asyncio.TimeoutError:
                        repeated=ToolFailure('DEPENDENCY_UNAVAILABLE','自动恢复读取超过总期限',retryable=True)
                        await capture_failure(repeated)
                        raise ToolExecutionError(name,repeated.code,'后端工具未完成') from repeated
                    except ToolFailure as repeated:
                        await capture_failure(repeated)
                        raise ToolExecutionError(name,repeated.code,'后端工具未完成') from repeated
                else:
                    raise ToolExecutionError(name,error.code,'后端工具未完成') from error
            elif decision.disposition==RecoveryDisposition.RECHECK_ORIGINAL:
                # 写入响应丢失只GET原 run/node/version；unknown保持原状态，绝不分配新键或新准备。
                recovered=await task_runtime.reconcile_goal_write(self.state,task_id,name)
                if recovered is None:raise ToolExecutionError(name,error.code,'后端工具结果待核查') from error
                result=recovered
                await self.emit('progress',dict(stepId=task_id,label=PROGRESS_LABELS.get(name,'处理请求'),stepStatus='succeeded'))
                await self.emit('tool_result',dict(toolName=name,ok=True,data={'completed':True},error=None))
            else:
                raise ToolExecutionError(name, error.code, "后端工具未完成") from error
        if self.goal_runtime is not None:
            action=self.state.get('taskActions',{}).get(task_id,{})
            self.goal_runtime.capture_success(task_id,name,arguments,result,
                action_version=action.get('version',self.state.get('actionVersion',1)))
            self.state['goalEvidenceRefs']=self.goal_runtime.evidence_refs()
        self.state.setdefault("completedTasks", {})[task_id] = result
        await self.engine.save(self.state)
        return result

    async def invoke_read_batch(self,entries,*,timeout_seconds):
        """DAG同层只并发网络；每项结果后立即串行保存成功节点或失败证据，保持原超时/恢复。"""
        results={}
        calls=[dict(name=name,payload=arguments,label=PROGRESS_LABELS.get(name,'处理请求'),task_id=task_id)
            for task_id,name,arguments in entries]
        async def consume(call,outcome):
            """串行消费本节点首结果，后续重试也走原策略；不占读网络许可等待DB或事件。"""
            task_id=call['task_id'];name=call['name']
            try:
                # 网络已在原期限内完成才产生成功首结果；已证明成功必须真实保存，不能因另一
                # 节点更慢而丢节点。新网络/恢复仍受同一绝对deadline约束，不重置30秒预算。
                output=await self.invoke_task(task_id,name,call['payload'],_first_outcome=outcome,
                    _started_ns=outcome.started_ns,_deadline=outcome.started_ns/1_000_000_000+timeout_seconds)
                json.dumps(output,ensure_ascii=False,allow_nan=False)
                result=DAGTaskResult(task_id,'completed',output=output)
            except asyncio.TimeoutError:result=DAGTaskResult(task_id,'failed',error_code='tool_timeout')
            except ToolExecutionError as error:result=DAGTaskResult(task_id,'failed',error_code=error.code)
            except (TypeError,ValueError):result=DAGTaskResult(task_id,'failed',error_code='invalid_tool_result')
            except Exception:result=DAGTaskResult(task_id,'failed',error_code='tool_execution_failed')
            results[task_id]=result
        await self.engine.read_many(self.state,self.request,self.emit,calls,on_result=consume,timeout_seconds=timeout_seconds)
        return results


def _validate_authorizations(plan, registry):
    """验证授权引用链与结构；任何一个违规节点都阻止整张图执行。"""
    validation = DAGPlanValidator().validate(plan, registry)
    errors = [item.code for item in validation.errors]
    by_id = {task.task_id: task for task in plan.tasks}
    for task in plan.tasks:
        if task.tool not in PREPARATIONS:
            continue
        preparation, field = PREPARATIONS[task.tool]
        value = task.arguments.get("confirmationGrantId", "")
        match = re.fullmatch(r"\$\{([A-Za-z0-9_-]+)\." + field + r"\}", value) if isinstance(value, str) else None
        source = by_id.get(match[1]) if match else None
        # 凭证必须由直接依赖准备节点提供；最终资源、金额、版本还由 Spring 消费时重查。
        if not source or source.tool != preparation or source.task_id not in task.depends_on:
            errors.append("invalid_authorization_reference")
    return errors


def _restore_plan(snapshot):
    """只恢复服务器保存的计划，不从本轮用户 context 读取节点或检查点。"""
    return DAGPlan(snapshot["plan_id"], snapshot["planner_model"], snapshot["planner_version"],
                   tuple(DAGTask(**{**item, "depends_on": tuple(item["depends_on"]), "goal_ids": tuple(item["goal_ids"])}) for item in snapshot["tasks"]),
                   tuple(DAGGoal(**item) for item in snapshot["goals"]))


def _summary(task, state, plan):
    """从真实准备输出构造本次确认摘要，不公开任何 confirmationGrantId。"""
    arguments = DAGExecutor._resolve_references(task.arguments, {
        key: DAGTaskResult(key, "completed", output=value) for key, value in state["completedTasks"].items()})
    preparation_name, _ = PREPARATIONS[task.tool]
    source = next(item for item in plan.tasks if item.task_id in task.depends_on and item.tool == preparation_name)
    prepared = state["completedTasks"][source.task_id]
    summary = dict(action=task.tool, title="请确认本次操作", amountCents=0, ruleVersion="complaint-v1")
    if task.tool == "request_refund":
        summary.update(resourceId=prepared["voucherId"], amountCents=prepared["amountCents"],
                       dealTitle=prepared["dealTitle"], reason=arguments["reason"], ruleVersion="refund-v1")
    elif task.tool == "submit_complaint":
        summary.update(resourceId=arguments.get("orderId") or "general", subject=arguments["subject"], description=arguments["description"])
    elif task.tool == "create_group_buy_order":
        # 报价没有名称，必须额外查询实际套餐；执行函数在进入摘要构造前准备此事实。
        summary.update(resourceId=prepared["quoteId"], amountCents=prepared["totalCents"],
                       dealTitle=state["confirmationDealTitle"], quantity=prepared["quantity"],
                       ruleVersion=prepared.get("confirmationRuleVersion", "deal-v" + str(prepared["dealVersion"])))
    else:
        summary.update(resourceId=prepared["orderId"], amountCents=prepared["totalCents"], ruleVersion="pay-v1")
    expires = prepared.get("paymentConfirmationExpiresAt") if task.tool == "pay_mock_order" else (
        prepared.get("confirmationExpiresAt") or prepared.get("expiresAt") if task.tool == "create_group_buy_order" else prepared.get("confirmationExpiresAt"))
    if expires:
        summary["expiresAt"] = expires
    return summary


def context_plan_evidence(plan,session,policy,query,*,origin_source_id=None):
    """整图执行前逐目标核验来源和允许工具；不执行、不签授权、不复用全局页面ID。

    占位引用仍由原DAG依赖/Schema验证器检查，真实解析后的对象及确认在_call再次
    核验。这里的通过仅表示计划结构可进入执行，绝不声称任何工具已经成功。
    """
    from conversation.resolver import resolve
    from conversation.intent_policy import OBJECT_FIELDS,PURPOSES
    from conversation.facts import INTENT_RESOURCE_TYPES
    objects=[];errors=[];by_goal={goal.goal_id:goal for goal in plan.goals}
    source_id=origin_source_id or session.current_source_id
    if origin_source_id is not None:
        # 计划目标来自最初受理原文，确认轮只有“确认”不能被当成原对象的新来源。
        # 必须在当前同task完整账本中找到原user事件；丢失/跨run/文本改写均拒绝，不以当前来源补造。
        allowed=session.task_run_ids or frozenset({session.run_id})
        originals=[row for row in session.snapshot.events if row.kind=='user' and row.source_id==origin_source_id
            and row.run_id in allowed and isinstance(row.body.get('text'),str) and query in row.body['text']]
        if len(originals)!=1:return dict(errors=['goal_source_not_grounded'],objects=[])
    # 目标原文只从本次复合输入取，历史模型摘要或页面字段不能伪造目标来源。
    for goal in plan.goals:
        if not goal.source or goal.source not in query:errors.append('goal_source_not_grounded');continue
        if goal.intent not in PURPOSES or goal.intent=='composite' or goal.purpose not in PURPOSES[goal.intent]:
            errors.append('goal_purpose_required');continue
        resolution=resolve(goal.source,session.snapshot,source_id=source_id,
            expected_types=INTENT_RESOURCE_TYPES.get(goal.intent,()),goal_ref=goal.goal_id)
        if resolution['status'] in {'ambiguous','missing','conflict'}:errors.append('goal_reference_unresolved')
        objects.extend({**row,'goal_ref':goal.goal_id,'provenance':'backend_verified'} for row in resolution['bindings'] if not row.get('excluded'))
    # 当前请求携带的 selectionRef 已由 Spring 和会话解析器共同核验。模型把公开名称写成
    # 内部 ID 时，逐目标子句可能不再含“这家”等代词；此时只允许把一种资源绑定给唯一需要
    # 该资源类型的目标。若同类目标超过一个则不分配，继续由对象不匹配门禁拒绝并要求澄清。
    current_resolution = session.resolution if isinstance(session.resolution, dict) else {}
    if current_resolution.get('status') == 'resolved':
        for binding in current_resolution.get('bindings', []):
            resource_type = binding.get('resource_type') if isinstance(binding, dict) else None
            resource_id = binding.get('resource_id') if isinstance(binding, dict) else None
            if (binding.get('excluded') is True or not isinstance(resource_type, str)
                    or not isinstance(resource_id, str) or not resource_id):
                continue
            # 绑定只能证明实际把同一 ID 作为参数使用的目标；某意图“可能使用门店”不足以
            # 获得页面对象。例如无参优惠券查询与门店详情同图时，门店只属于详情目标。
            parameter_fields = {field for field, kind in OBJECT_FIELDS.items() if kind == resource_type}
            consuming_goal_ids = {goal_id for task in plan.tasks
                if any(task.arguments.get(field) == resource_id for field in parameter_fields)
                for goal_id in task.goal_ids}
            compatible = [goal for goal in plan.goals if goal.goal_id in consuming_goal_ids
                and resource_type in INTENT_RESOURCE_TYPES.get(goal.intent, ())]
            if len(compatible) != 1:
                continue
            goal_id = compatible[0].goal_id
            if any(row['resource_type'] == resource_type and row['goal_ref'] == goal_id for row in objects):
                continue
            objects.append(dict(resource_type=resource_type,resource_id=resource_id,goal_ref=goal_id,
                provenance='backend_verified',source_refs=list(binding.get('source_refs', []))))
    for task in plan.tasks:
        if task.tool in PREPARATIONS:
            # 工具链正确仍不足以证明用户目标相同；写节点不能借另一个目标的合法准备凭证。
            field=PREPARATIONS[task.tool][1];value=task.arguments.get('confirmationGrantId')
            match=re.fullmatch(r'\$\{([A-Za-z0-9_-]+)\.'+field+r'\}',value) if isinstance(value,str) else None
            preparation=next((row for row in plan.tasks if match and row.task_id==match[1]),None)
            if preparation is None or set(preparation.goal_ids)!=set(task.goal_ids):errors.append('goal_authorization_mismatch')
        for goal_id in task.goal_ids:
            goal=by_goal.get(goal_id)
            if goal is None or goal.intent!=task.intent:errors.append('goal_task_intent_mismatch');continue
            allowed=policy.rules.get(goal.intent,{}).get('purposes',{}).get(goal.purpose,[])
            # 写节点需要原准备链及用户确认；仅目标原目的允许准备时才可在确认阶段升级目的。
            if task.tool=='request_refund' and goal.purpose=='prepare_refund' and task.requires_confirmation:
                allowed=policy.rules[goal.intent]['purposes'].get('apply_refund',[]) if goal.intent=='refund_after_sale' else []
            if task.tool=='submit_complaint' and goal.purpose=='prepare_complaint' and task.requires_confirmation:
                allowed=policy.rules[goal.intent]['purposes'].get('submit_complaint',[]) if goal.intent=='complaint' else []
            if task.tool=='pay_mock_order' and goal.intent=='group_buy_order' and goal.purpose=='purchase' and task.requires_confirmation:
                # 2.2只要求购买不能自动追加支付停点；目标原文至少须明确提及支付，后续仍须原凭证及新确认。
                # 这是整图最小动作证据门禁，不从关键词分类意图，也不把“支付”二字当成执行授权。
                if session.task_run_ids is not None and '支付' not in goal.source:errors.append('goal_payment_not_requested')
                # 这里只允许图结构进入等待，支付授权仍必须直接来自真实建单节点且再次确认。
                allowed=policy.rules[goal.intent]['purposes']['pay']
            if task.tool not in allowed:
                errors.append('goal_tool_not_allowed')
                # 总拒绝码保留兼容；细分码只拼接已验证目录枚举，帮助原有一次重规划定位冲突。
                # 未知工具/目的可能带任意模型文本，不能回显到提示词或私有检查点。
                if task.tool in policy.tools and goal.purpose in PURPOSES.get(goal.intent,()):
                    errors.append('goal_tool_not_allowed:'+goal.intent+':'+goal.purpose+':'+task.tool)
            # 写入正文逐字来自所属目标，模型不能补原因、投诉正文或借另一目标的文本。
            if any(task.arguments.get(field) and (not isinstance(task.arguments[field],str) or task.arguments[field] not in goal.source)
                    for field in ('reason','subject','description')):
                errors.append('goal_text_not_grounded')
            if task.arguments.get('quantity') is not None:
                from conversation.facts import _explicit_number
                # 用餐人数或工具库存都不是用户购买份数，不能借占位引用绕过原文校验。
                quantity=task.arguments['quantity']
                if type(quantity) is not int or not _explicit_number(goal.source,'quantity',quantity):errors.append('goal_quantity_not_grounded')
            for field,resource_type in OBJECT_FIELDS.items():
                value=task.arguments.get(field)
                if not isinstance(value,str) or value.startswith('${'):continue
                matching=any(row['resource_type']==resource_type and row['resource_id']==value and row['goal_ref']==goal_id for row in objects)
                if not matching and value in goal.source:
                    objects.append(dict(resource_type=resource_type,resource_id=value,goal_ref=goal_id,
                        provenance='user_explicit',source_refs=[str(source_id or 'current')+':0']))
                elif not matching:errors.append('goal_object_mismatch')
    return dict(errors=sorted(set(errors)),objects=objects)


def _revision_constraints(query):
    """在已被归属层判定为 revise 后提取少量确定性数值纠正。

    本函数不识别意图、不选择任务，也不从模糊关键词触发业务动作；它只把完整纠正原文中的
    明确数量或人民币上限映射为合同字段。其他自由文本没有可验证的结构化约束，因此必须
    澄清，不能把原文占位字段写入合同后再让 Planner 自行解释其含义。
    """
    quantity=re.fullmatch(r'\s*(?:数量)?(?:改为|改成|调整为)\s*([1-9][0-9]?|100)\s*份\s*',query)
    if quantity:return {'quantity':int(quantity.group(1))}
    budget=re.fullmatch(r'\s*(?:预算|每份预算)?(?:改为|改成|调整为|不超过|控制在)\s*([1-9][0-9]{0,5})\s*元\s*',query)
    if budget:return {'budget_max_cents':int(budget.group(1))*100}
    raise ToolFailure('VALIDATION_ERROR','请明确修改数量或人民币预算；其他条件需重新说明字段和范围')


def _revision_goal_ids(state,plan):
    """从实际等待节点或唯一未完成目标确定纠正范围；多目标歧义明确停下。"""
    waiting=state.get('waitingTaskId')
    if waiting:
        task=next((item for item in plan.tasks if item.task_id==waiting),None)
        if task is not None:return tuple(task.goal_ids)
    statuses={item.get('goalId'):item.get('status') for item in state.get('goalOutcomes',{}).get('outcomes',[])}
    unfinished=tuple(goal.goal_id for goal in plan.goals if statuses.get(goal.goal_id) not in {'satisfied','cancelled'})
    if len(unfinished)==1:return unfinished
    if not statuses and len(plan.goals)==1:return (plan.goals[0].goal_id,)
    raise ToolFailure('VALIDATION_ERROR','当前有多个未完成目标，请明确要修改哪一个目标')


def _contract_wire(contract):
    """把强类型私有合同转换为 TaskStore 固定字段；不序列化 scope、凭证或完整证据。"""
    return dict(goalId=contract.goal_id,intent=contract.intent,purpose=contract.purpose,description=contract.description,
        sourceRef=dict(sourceMessageId=contract.source_ref.source_message_id,conversationEpoch=contract.source_ref.conversation_epoch,
            start=contract.source_ref.start,end=contract.source_ref.end),objectBindings=dict(contract.object_bindings),
        constraints=dict(contract.constraints),supersedes=list(contract.supersedes),incompleteItems=list(contract.incomplete_items),
        predicateId=contract.predicate_id,expectedEffect=contract.expected_effect,nodeIds=list(contract.node_ids),cancelled=contract.cancelled)


def _revision_projection(goal_state,contracts,fence,target_ids,next_goal,next_plan):
    """保留已完成公开事实，为受影响目标生成同新版本的 pending 结果。"""
    previous={item.get('goalId'):item for item in goal_state.get('goalOutcomes',[]) if isinstance(item,dict)}
    outcomes=[];targets=set(target_ids)
    for contract in contracts:
        old=previous.get(contract.goal_id,{})
        changed=contract.goal_id in targets
        status='cancelled' if contract.cancelled else 'pending' if changed else old.get('status','pending')
        outcome=dict(goalId=contract.goal_id,description=contract.description,status=status,
            reasonCode='user_dropped_remaining' if contract.cancelled else 'awaiting_execution' if changed else old.get('reasonCode','awaiting_execution'),
            resourceSummary=old.get('resourceSummary'),
            completedConditionLabels=list(old.get('completedConditionLabels',[])),
            missingConditionLabels=[] if contract.cancelled else list(contract.incomplete_items),
            allowedActions=[],goalRevision=next_goal,planRevision=next_plan,effectVersion=goal_state['effectVersion'])
        outcomes.append(outcome)
    statuses={item['status'] for item in outcomes}
    aggregate=('all_satisfied' if statuses=={'satisfied'} else 'cancelled' if statuses=={'cancelled'} else
        'unknown_outcome' if 'unknown_outcome' in statuses else 'partial')
    return dict(schemaVersion='2.3',conversationTaskId=fence['conversationTaskId'],taskVersion=fence['taskVersion'],
        goalRevision=next_goal,planRevision=next_plan,effectVersion=goal_state['effectVersion'],aggregateStatus=aggregate,
        outcomes=outcomes,availableActions=[])


async def _revise_composite(engine,state,request,registry,context_session,plan):
    """完成2.3复合目标纠正；Spring ACK 前不更换计划或执行任何候选节点。"""
    if engine.task_runtime is None or not engine.task_runtime.active():
        raise ToolFailure('DEPENDENCY_UNAVAILABLE','目标修订缺少可信任务协调器')
    old_runtime=await engine.task_runtime.prepare_goal_runtime(state,request,plan)
    contracts=old_runtime.contracts;evidence=old_runtime.evidence_records();targets=_revision_goal_ids(state,plan)
    source=request.context.get('conversationSource') or {};source_id=source.get('sourceMessageId');epoch=source.get('conversationEpoch')
    if not isinstance(source_id,str) or not source_id or not isinstance(epoch,str) or not epoch:
        raise ToolFailure('VALIDATION_ERROR','目标纠正缺少可信原文来源')
    from goals.models import SourceRef
    from goals.residual import GoalCorrection,ResidualPlanError,ResidualPlanner
    correction=GoalCorrection(SourceRef(source_id,epoch,0,len(request.query)),targets,_revision_constraints(request.query))
    planner=ResidualPlanner(registry,engine.intent_policy)
    anchor_ids=tuple(record.node_id for record in evidence if record.tool_name in {
        'create_group_buy_order','pay_mock_order','request_refund','submit_complaint'} and record.facts.get('receipt_committed') is True)
    planning_request=DAGPlanningRequest(
        request.query,
        request.trace_id,
        registry.specs(),
        context_session=context_session,
        binding_context=_trusted_binding_context(request.context, state.get('contextBindings', [])),
    )
    try:
        residual=await planner.replan(plan,contracts,evidence,correction,
            lambda:engine.planner.plan_residual(planning_request,plan,tuple(item.goal_id for item in contracts),anchor_ids))
    except ResidualPlanError as error:
        # 稳定错误码只存私有拒绝记录；公开文案不回显模型输出、对象或内部节点。
        state.setdefault('planningRejections',[]).append(dict(attempt=len(state.get('planningRejections',[]))+1,codes=[error.code]))
        await engine.save(state)
        raise ToolFailure('VALIDATION_ERROR','修改后的剩余计划不安全，请明确目标或重新发起独立任务') from error
    active=engine.task_runtime.active();fence=active['fence']
    goal_state=await asyncio.to_thread(engine.task_runtime.store.goal_state,fence)
    next_goal=goal_state['goalRevision']+1;next_plan=goal_state['planRevision']+1
    revised_contracts=tuple(replace(item,goal_revision=next_goal,plan_revision=next_plan,effect_version=goal_state['effectVersion']) for item in residual.contracts)
    revised_goals=tuple(replace(item,source=request.query) if item.goal_id in set(targets) else item for item in residual.plan.goals)
    # planId由原turn和候选内容稳定派生；重试同一请求得到同一候选摘要，不创建第二份修订。
    from conversation.tasks import digest
    revised_plan=replace(residual.plan,plan_id='residual-'+digest([fence['turnId'],asdict(residual.plan)])[:32],goals=revised_goals)
    projection=_revision_projection(goal_state,revised_contracts,fence,targets,next_goal,next_plan)
    candidate=dict(goalRevision=next_goal,planRevision=next_plan,effectVersion=goal_state['effectVersion'],
        goalContracts=[_contract_wire(item) for item in revised_contracts],plan=asdict(revised_plan),projection=projection)
    request_id=fence['turnId']+'-goal-revision'
    await engine.task_runtime.apply_goal_revision(state,request,candidate,request_id=request_id,
        invalidated_node_ids=residual.invalidated_node_ids)
    state['goalOutcomes']=dict(aggregateStatus=projection['aggregateStatus'],outcomes=projection['outcomes'])
    return revised_plan


async def execute_composite(engine, state, request, emit,context_session=None):
    """一次重型规划后按拓扑执行；每轮最多确认一个写节点，失败后禁止扩大写入。"""
    registry = SpringDagRegistry(engine, state, request, emit)
    if not state.get("plan"):
        # 恢复缺城市的复合目标：本轮只补用户明确输入，不把城市回答当作新的分类/规划目标。
        # 无效补充保持同一等待状态；未经校验的模型计划从不写入可执行检查点。
        if state.get("phase") == "cityCode":
            city = request.query.strip()
            if not city or len(city) > 20:
                await engine._pause(state, emit, "cityCode", "请填写 1 至 20 字的城市代码；未取得位置，不能猜测附近门店")
                return
            state["slots"]["cityCode"] = city
            state["phase"] = "initial"

        # 上下文只补受控资源和位置；不把密钥、凭证或持久化状态交给 Planner。
        context = _trusted_binding_context(request.context, state.get("contextBindings", []))
        # 后端页面上下文优先，其次才是本任务经过追问保存的用户城市；没有值时不设置默认城市。
        if not context.get("cityCode") and state["slots"].get("cityCode"):
            context["cityCode"] = state["slots"]["cityCode"]
        # 目标澄清只补充原复合请求；不把补充文本重新分类，也不让未解决目标静默消失。
        if state.get("phase") == "goal_clarification":
            state["goalClarification"] = request.query
            state["phase"] = "initial"
        query = state["query"] if context_session is not None else state["query"] + "\n可信页面资源：" + json.dumps(context, ensure_ascii=False)
        if state.get("goalClarification"):
            query += "\n用户补充目标说明：" + state["goalClarification"]
        # 追问只补充原目标，不能把第一轮目标正文绑定到补充轮ID。原锚点在首次追问时持久保存，
        # 后续规划/确认继续核同任务账本。旧检查点缺锚点时明确拒绝，不能猜一个历史来源补造授权。
        original_goal_source = state.get('goalQuerySourceMessageId') if state.get('goalClarification') else None
        if context_session is not None and state.get('goalClarification') and not original_goal_source:
            raise ToolFailure('VALIDATION_ERROR','原目标来源无法核验，请重新明确完整目标')
        feedback = ()
        for _ in range(2):
            plan = await engine.planner.plan(DAGPlanningRequest(query, request.trace_id, registry.specs(),context_session=context_session,
                binding_context=context,goal_clarification=bool(state.get('goalClarification'))), feedback)
            # 与单意图保持一致：城市是可选筛选，无定位时允许查询真实目录，但不能伪称附近或让模型编造城市。
            # 模型在无可信城市时猜出城市就追问用户；已有城市被改写或无坐标要求距离排序时重规划，仍违规便整体拒绝。
            errors = _validate_authorizations(plan, registry)
            if context_session is not None:
                evidence=context_plan_evidence(plan,context_session,engine.intent_policy,state['query'],
                    origin_source_id=original_goal_source)
                errors.extend(evidence['errors'])
            for task in plan.tasks:
                if task.tool != "search_stores":
                    continue
                if task.arguments.get("cityCode") and task.arguments["cityCode"] != context.get("cityCode"):
                    # 没有可信城市而模型自行填值时先追问；已给城市却被模型改写则重规划，绝不执行猜测。
                    if not context.get("cityCode"):
                        await engine._pause(state, emit, "cityCode", "请提供所在城市代码；未取得位置，不能判断附近门店")
                        return
                    errors.append("untrusted_city_code")
                if task.arguments.get("sort") == "DISTANCE" and not (context.get("latitude") is not None and context.get("longitude") is not None):
                    errors.append("distance_without_location")
            if not errors:
                break
            # 原有两次规划上限不变；只在私有检查点记录稳定拒绝码，真实失败可定位且不泄露模型原文。
            rejected=state.setdefault('planningRejections',[])
            rejected.append(dict(attempt=len(rejected)+1,codes=sorted(set(errors))))
            feedback = tuple(errors)
        else:
            raise ToolFailure("VALIDATION_ERROR", "暂时无法生成安全执行计划，请将目标拆开说明")
        unresolved = [goal for goal in plan.goals if goal.disposition != "planned"]
        if unresolved:
            # 整张图先暂停，保证需要澄清或不支持的目标不会被其他读取/写入结果掩盖。
            message = "以下目标尚未解决，请补充或明确取消：" + "；".join(
                goal.description + ("（暂不支持）" if goal.disposition == "unsupported" else "（需要澄清）") for goal in unresolved)
            await engine._pause(state, emit, "query", message)
            state["phase"] = "goal_clarification"
            if context_session is not None:
                # 多次追问保持第一次已核验的目标出处；补充消息不改写原query，也不取得新的写入资格。
                state.setdefault('goalQuerySourceMessageId',context_session.current_source_id)
            await engine.save(state)
            return
        state.update(plan=asdict(plan), completedTasks={}, confirmedTasks=[])
        if context_session is not None:
            state['contextObjects']=evidence['objects']
            # 来源ID由实际受理会话保存，不接收Planner额外字段；恢复/确认复用原目标出处。
            state['planSourceMessageId']=original_goal_source or context_session.current_source_id
        await engine.save(state)
    else:
        plan = _restore_plan(state["plan"])
        # 只有2.3且归属层明确判定 revise 才能进入残余计划；2.2继续沿原安全拒绝。
        if request.schema_version=='2.3' and state.get('taskInputDecision',{}).get('action')=='revise':
            revision_id=request.context['taskAdmission']['fence']['turnId']+'-goal-revision'
            if state.get('goalRevisionApplied')==revision_id:
                # 本地检查点已确认应用时只恢复新图，不再调用模型或提交第二个requestId。
                active=engine.task_runtime.active();current=await asyncio.to_thread(engine.task_runtime.store.goal_state,active['fence'])
                request.context['goalContext']=dict(goalRevision=current['goalRevision'],planRevision=current['planRevision'],
                    effectVersion=current['effectVersion'],goalIds=[item['goalId'] for item in current['goalContracts'] if not item.get('cancelled',False)])
                plan=_restore_plan(state['plan'])
            else:
                plan=await _revise_composite(engine,state,request,registry,context_session,plan)
        if _validate_authorizations(plan, registry):
            raise ToolFailure("VALIDATION_ERROR", "保存的执行计划不再符合当前工具约束")
        if context_session is not None:
            evidence=context_plan_evidence(plan,context_session,engine.intent_policy,state['query'],
                origin_source_id=state.get('planSourceMessageId'))
            if evidence['errors']:raise ToolFailure('VALIDATION_ERROR','原计划目标或对象来源已失效，请重新明确目标')
            state['contextObjects']=evidence['objects']

    confirmed = set(state.get("confirmedTasks", []))
    original_emit = emit

    async def emit(kind, payload, status="running"):
        """图的后续事件统一带服务保存的 planId，不让模型或前端更换关联标识。"""
        await original_emit(kind, payload, status, plan_id=plan.plan_id)

    registry.emit = emit
    goal_runtime=None
    if request.schema_version=='2.3':
        if engine.task_runtime is None or not engine.task_runtime.active():
            raise ToolFailure('DEPENDENCY_UNAVAILABLE','目标任务缺少可信执行协调器')
        goal_runtime=await engine.task_runtime.prepare_goal_runtime(state,request,plan)
        registry.goal_runtime=goal_runtime
    if state.get("phase") == "confirmation":
        # 未获可信确认只保留等待，仍进入原图重验知识并生成本轮目标结果。
        # 不能直接重显旧摘要：那会跳过撤回校验，也使2.3缺少必需目标事件。
        # 只有后端确认与有效期限同时成立才放行当前写节点；其它节点确认集合不扩大。
        if engine._confirmation_ready(state, request):
            confirmed.add(state["waitingTaskId"])
            state["confirmedTasks"] = sorted(confirmed)
    # 业务准备与已提交写入继续按原检查点复用；知识的有效性可在等待确认期间变化。
    # 只移除FAQ正文检查点，重新调用原工具键，让Spring权威回放核验撤回、发布和有效期。
    # 先持久化移除结果，重验失败时失败分支也不能把旧正文投影回客户端。
    refreshed_knowledge = False
    for task in plan.tasks:
        if task.tool == "query_faq" and task.task_id in state["completedTasks"]:
            state["completedTasks"].pop(task.task_id)
            refreshed_knowledge = True
    if refreshed_knowledge:
        await engine.save(state)
    checkpoints = {key: DAGTaskResult(key, "completed", output=value) for key, value in state["completedTasks"].items()}
    result = await DAGExecutor().execute(plan, registry, frozenset(confirmed), checkpoints)
    # 失败优先于等待；不能在前一步写结果不确定时仍让用户确认另一写操作。
    if any(item.status == "failed" for item in result.task_results.values()):
        # 拓扑执行已经允许独立只读支路继续；即使整体失败，也不能丢掉它们的真实成功事实。
        # 仅发布已完成读取输出，不发布准备凭证或任何未确认写入的成功承诺。
        answers = await _publish_read_results(engine, state, plan, emit)
        if answers:
            await emit("text_delta", {"delta": "\n".join(answers) + "\n"})
        if goal_runtime is not None:
            if state.get('uncertain'):
                # 未知写只能保存私有目标判定并回到原执行键核查；不能发布可恢复输入停点或提交完成。
                terminal=goal_runtime.evaluate(result.task_results);payload=terminal.payload.public_dump()
                state['goalEvidenceRefs']=goal_runtime.evidence_refs();state['goalOutcomes']=payload
                await engine.save(state)
            else:
                handled=await _apply_goal_terminal(engine,state,emit,goal_runtime,result.task_results)
                if handled:return
        raise ToolFailure("DEPENDENCY_UNAVAILABLE", "部分步骤未完成，请先查看已有操作状态，不要重复提交", uncertain=state.get("uncertain", False))
    # 空业务列表仍是查询事实；知识节点却必须有完整审核来源，不能由另一成功目标掩盖。
    # 保留已完成业务检查点，追问不会重新执行成功写节点，也不生成缺少证据的成功摘要。
    missing_knowledge = any(task.tool == "query_faq" and task.task_id in state["completedTasks"]
                            and not knowledge_fragments(state["completedTasks"][task.task_id]) for task in plan.tasks)
    if missing_knowledge:
        await _publish_read_results(engine, state, plan, emit)
        if goal_runtime is not None:
            handled = await _apply_goal_terminal(engine, state, emit, goal_runtime, result.task_results)
            if handled:
                return
        await engine._pause(state, emit, "query", "没有找到可核对的完整规则，请补充需要了解的平台问题。")
        return
    waiting = next((task for task in plan.tasks if result.task_results[task.task_id].status == "waiting_confirmation"), None)
    if waiting:
        # 用户逐个确认写节点，切换到新节点时冻结新动作版本，不能复用上一节点确认。
        if state.get('waitingTaskId') and state['waitingTaskId']!=waiting.task_id:
            state['actionVersion']=state.get('actionVersion',1)+1
            state.pop('contextConfirmedVersion',None)
        if waiting.tool == "create_group_buy_order":
            source = next(task for task in plan.tasks if task.task_id in waiting.depends_on and task.tool == "create_purchase_quote")
            deal_id=state['completedTasks'][source.task_id]['dealId']
            # 名称优先来自本图已成功的对应详情节点，不重执已完成节点；报价负责现价/资格。
            detail=next((value for value in state['completedTasks'].values() if isinstance(value,dict)
                and isinstance(value.get('deal'),dict) and value['deal'].get('publicId')==deal_id),None)
            if detail is None:
                # 辅助读取仍关联真实待确认节点的目标，不给全局composite伪造权限。
                detail = await engine._call(state, request, emit, "get_deal_detail",
                    {"dealId":deal_id}, "正在核对套餐名称", "confirmation-detail",context_task_id=waiting.task_id)
            state["confirmationDealTitle"] = detail["deal"]["title"]
        summary = _summary(waiting, state, plan)
        state["waitingTaskId"] = waiting.task_id
        # 用公开截止时间检查过期，但凭证始终保存在已完成准备节点的内部输出。
        state["prepared"] = {"confirmationExpiresAt": summary.get("expiresAt")}
        if goal_runtime is not None:
            handled=await _apply_goal_terminal(engine,state,emit,goal_runtime,result.task_results)
            if handled:return
        await engine._confirm(state, emit, waiting.tool, summary)
        return
    messages = await _publish_read_results(engine, state, plan, emit)
    # 无定位的复合查询只说明后端真实目录结果；不能把全局推荐写成“附近”门店。
    if any(task.tool == "search_stores" for task in plan.tasks) and not (request.context.get("cityCode") or state["slots"].get("cityCode")) and not (request.context.get("latitude") is not None and request.context.get("longitude") is not None):
        messages.insert(0, "未获取定位，门店结果不按距离排序。")
    for task in plan.tasks:
        # 仅成功完成的写节点才能报告实际提交；等待、跳过和失败节点不生成成功文案。
        if task.task_id not in state["completedTasks"]:
            continue
        action_messages = {"request_refund": "退款申请已提交，正在等待处理。", "submit_complaint": "投诉已提交，等待客服处理。",
                           "create_group_buy_order": "订单已创建，请确认是否进行模拟支付。", "pay_mock_order": "模拟支付已完成。"}
        if task.tool in action_messages:
            messages.append(action_messages[task.tool])
    if goal_runtime is not None:
        handled=await _apply_goal_terminal(engine,state,emit,goal_runtime,result.task_results)
        if handled:return
    await engine._finish(state, emit, "\n".join(messages) or "没有查到符合条件的结果。")


async def _apply_goal_terminal(engine,state,emit,runtime,node_results):
    """在任何最终停点前发布并持久化唯一目标结果；返回真表示本方法已经结束本轮。"""
    terminal=runtime.evaluate(node_results)
    # 公开序列化统一清理资源摘要内部空字段，同时保留“无摘要”的显式null语义。
    payload=terminal.payload.public_dump()
    state['goalEvidenceRefs']=runtime.evidence_refs();state['goalOutcomes']=payload
    # 检查点先于公开事件，断线重连只能补交同一结果，不能重新调用工具生成另一份结论。
    await engine.save(state)
    await emit('goal_outcomes',payload,terminal.run_status)
    if terminal.run_status=='waiting_input':
        await engine._pause(state,emit,terminal.stop_field or 'query',terminal.question or '请补充未完成目标所需信息')
        return True
    if terminal.run_status=='failed':
        raise ToolFailure('VALIDATION_ERROR','目标完成条件未满足且当前无法安全恢复')
    if terminal.run_status=='cancelled':
        await engine._finish(state,emit,'已保留现有结果并取消剩余目标。','cancelled')
        return True
    # waiting_confirmation由调用方继续生成真实确认摘要；succeeded由调用方发布同版本成功说明。
    return False


async def _publish_read_results(engine, state, plan, emit):
    """成功检查点投影为去重公开事实；依赖后的同对象覆盖旧事实，不泄露准备凭证。

    建单及支付可能均返回同一券，最终只展示一个资源；不能让重复对象使Spring登记失败，
    也不能按模型数组顺序让旧建单事实覆盖新支付事实。业务节点和原审计仍全部保留。
    """
    messages=[];cards={};counts={};ordered=[];visited=set();by_id={task.task_id:task for task in plan.tasks}
    def visit(task):
        """按已验证依赖递归排序，独立支路保持原顺序；先标记避免异常旧图造成无限递归。"""
        if task.task_id in visited:return
        visited.add(task.task_id)
        for dependency in task.depends_on:visit(by_id[dependency])
        ordered.append(task)
    for task in plan.tasks:visit(task)
    for task in ordered:
        output = state["completedTasks"].get(task.task_id, {})
        # 同类型、同资源只保留最后一个因果后继事实；优惠券查询不能因遗漏字段而丢失公开结果。
        for key, kind, action in (("stores", "store", "open_store"), ("deals", "deal", "open_deal"),
                                  ("orders", "order", "open_order"), ("vouchers", "voucher", "open_voucher"),
                                  ("coupons", "coupon", None)):
            for row in output.get(key, []):
                card=engine._card(kind,row,action);cards[(kind,card['resourceId'])]=card
            if key in output:counts[kind]=0
        # 文字同样来自实际工具事实；不能只报“执行成功”却遗漏用户要求的规则或查询答案。
        # 审核知识不得沿用评价预览的五条截断，完整条件和否定全部进入最终交付校验。
        messages.extend(knowledge_fragments(output))
        messages.extend(item["content"] for item in output.get("reviews", [])[:5])
    # 卡片去重先完成再发布，避免先发旧卡、随后再发新卡造成公开DTO重复；计数按最终唯一资源。
    for (kind,_),card in cards.items():
        counts[kind]+=1
        await emit('card',{'card':card})
    messages=[f'查询到 {count} 条'+{'store':'门店','deal':'套餐','order':'订单','voucher':'团购券','coupon':'优惠券'}[kind]+'记录'
        for kind,count in counts.items()]+messages
    return messages
