"""Spring 版本化工具唯一 HTTP 边界：白名单、短时身份 JWT、结构校验与安全错误分类。"""


# 阶段观测只记录时长及安全计数，不改变请求、返回、权限或异常传播。
from service.telemetry import recorder, emit_tool_observation
import time

import httpx
import jwt

from service.contracts import Contracts
from service.models import ToolFailure


class SpringToolClient:
    """只访问配置的后端地址、17个模型工具及固定内部管理端点；模型不能指定URL或身份。"""

    def __init__(self, base_url, secret, transport=None, *, client=None):
        """注入可信地址/密钥及可借用池；未注入时延迟自建，transport只供显式隔离测试。"""
        from service.runtime_resources import validate_borrowed_client
        validate_borrowed_client(base_url,client)
        self.base_url, self.secret, self.transport = base_url.rstrip("/"), secret, transport
        self.contracts = Contracts()
        self._client=client;self._owns_client=client is None;self._closed=False

    def _http(self):
        """复用本包装器的连接池；用户JWT始终逐请求生成，不保存在默认headers。"""
        if self._closed:raise RuntimeError('工具客户端已关闭')
        if self._client is None:
            from service.runtime_resources import create_http_client
            self._client=create_http_client(self.base_url,'business',transport=self.transport)
        return self._client

    async def aclose(self):
        """仅释放自行创建的池；借用池的关闭责任属于应用owner，不关闭创建者资源。"""
        if self._closed:return
        self._closed=True
        if self._owns_client and self._client is not None:await self._client.aclose()

    async def invoke(self, name, payload, request, task_id, action_version=1):
        """校验输入后调用 Spring；成功必须有合法业务结果，HTTP 200 不等于成功。"""
        # 完整跨度覆盖HTTP、信封解析、业务Schema和目标围栏，不再把解析失败记成成功。
        with recorder.span('tool.http',request.trace_id) as span:
            status,error_code='error',None
            try:
                result=await self._invoke_verified(name,payload,request,task_id,action_version,span)
                # Agent只知道收到合法工具响应；唯一提交由Spring事务后的权威出口记录并回查。
                status='ok'
                return result
            except ToolFailure as error:
                status='unknown' if error.uncertain else 'denied' if error.code in {
                    'FORBIDDEN','UNAUTHORIZED','VALIDATION_ERROR','CONFLICT','EXPIRED','NOT_FOUND'} else 'error'
                error_code=error.code
                raise
            except BaseException:
                # 写调用取消/未知异常也不能证明未提交；只在已越过发送边界时记录unknown。
                if name in {'create_group_buy_order','pay_mock_order','request_refund','submit_complaint'}:
                    status='unknown'
                raise
            finally:
                if span.counters.get('tool_calls'):
                    emit_tool_observation(status,name,request,task_id,action_version,error_code)

    async def _invoke_verified(self, name, payload, request, task_id, action_version, span):
        """原工具协议与异常路径保持；只在通过输入校验后记录一次发送尝试。"""
        self.contracts.tool_input(name, payload)
        body = dict(schemaVersion="1.1", userId=request.user_id, sessionId=request.session_id,
                    traceId=request.trace_id, runId=request.run_id, taskId=task_id,
                    actionVersion=action_version, idempotencyKey=f"{request.run_id}:{task_id}:{action_version}", payload=payload)
        # 新任务只能走完整栅栏传输；任何HTTP/结构失败都不会回退无许可的旧v1端点。
        task_protocol=request.schema_version in {'2.2','2.3'}
        goal_protocol=request.schema_version=='2.3'
        if task_protocol:
            body.update(schemaVersion='2.1' if goal_protocol else '2.0',taskFence=request.context['taskAdmission']['fence'])
            if goal_protocol:
                # 全局上下文用于响应版本连续性；发送围栏只关联本节点的目标，避免取消FAQ后仍被其它目标保留。
                current=request.context['goalContext'];ids=request._tool_goal_ids
                if ids is None and len(current['goalIds'])==1:ids=tuple(current['goalIds'])
                if (not isinstance(ids,tuple) or not ids or any(not isinstance(item,str) for item in ids)
                        or len(ids)!=len(set(ids)) or not set(ids).issubset(current['goalIds'])):
                    raise ToolFailure('VALIDATION_ERROR','工具目标归属不可核验')
                body['goalFence']={**current,'goalIds':list(ids)}
            self.contracts.tool_request(name,body)
        token = jwt.encode({"sub": request.user_id, "exp": int(time.time()) + 60}, self.secret, algorithm="HS256")
        writing = name in {"create_group_buy_order", "pay_mock_order", "request_refund", "submit_complaint"}
        try:
            path='/internal/v2/tools/' if task_protocol else '/internal/v1/tools/'
            span.count("tool_calls")
            emit_tool_observation('attempted',name,request,task_id,action_version)
            # 借用池也显式保留原20秒超时；复用连接不改变每次实际调用与写入未知分类。
            response = await self._http().post(path+name, json=body, headers={"Authorization": "Bearer " + token},timeout=20)
        except httpx.RequestError as error:
            # 写响应丢失时不能知道提交结果，禁止自动重复；不公开可能包含地址的底层错误正文。
            raise ToolFailure("DEPENDENCY_UNAVAILABLE", "后端工具连接中断，请先查看业务记录确认结果", not writing, writing) from error
        try:
            result = response.json()
            document=self.contracts.tools_v21 if goal_protocol else self.contracts.tools_v2 if task_protocol else self.contracts.tools
            self.contracts.validate(document, {"$ref": "#/commonResult"}, result)
        except (ValueError, TypeError) as error:
            raise ToolFailure("DEPENDENCY_UNAVAILABLE", "后端工具返回不符合约定", not writing, writing) from error
        if not result["ok"]:
            error = result["error"]
            raise ToolFailure(error["code"], error["message"], error["retryable"], writing and response.status_code >= 500)
        if not response.is_success:
            raise ToolFailure("DEPENDENCY_UNAVAILABLE", "后端响应状态不合法", not writing, writing)
        # 合法旧FAQ信封并不证明后端具备来源绑定、撤回及最终交付门控。
        # 按本次成功响应核对内部能力声明，不缓存跨实例状态，也不从答案中的“来源”文字推导权限。
        # 未声明或未知版本停止知识链；其它16工具保持原行为，不能降级重发到旧工具入口。
        if name=="query_faq" and response.headers.get("X-Knowledge-Authority")!="delivery-v1":
            raise ToolFailure("DEPENDENCY_UNAVAILABLE", "知识服务版本暂不兼容，请稍后重新查询", True, False)
        try:
            self.contracts.tool_output(name, result["data"])
            if goal_protocol:
                # 2.1成功信封必须带工具事务结束时的权威版本；业务data本身不能承载内部围栏。
                previous = request.context.get("goalContext")
                current = result.get("goalContext")
                fields = {"goalRevision", "planRevision", "effectVersion", "goalIds"}
                if (not isinstance(previous, dict) or not isinstance(current, dict)
                        or set(previous) != fields or set(current) != fields
                        or any(type(current[field]) is not int for field in ("goalRevision", "planRevision", "effectVersion"))
                        or current["goalRevision"] != previous["goalRevision"]
                        or current["planRevision"] != previous["planRevision"]
                        or set(current["goalIds"]) != set(previous["goalIds"])
                        or current["effectVersion"] not in {previous["effectVersion"], previous["effectVersion"] + 1}
                        or (not writing and current["effectVersion"] != previous["effectVersion"])):
                    raise ValueError("目标工具权威版本不连续")
                # 仅在完整信封和业务输出均通过后更新本轮副本；TaskRuntime随后同步认领原请求和私有目标表。
                request.context["goalContext"] = dict(current)
        except ValueError as error:
            # 业务可能已写入但响应字段失真，不能当作普通程序错误丢失“不确定”状态或盲目重试。
            raise ToolFailure("DEPENDENCY_UNAVAILABLE", "后端工具结果不符合契约，请先查看业务记录", not writing, writing) from error
        return result["data"]

    async def commit_goal_revision(self, request, fence, pending, expected, candidate):
        """提交已在Agent私有库落盘的目标候选；网络失败只允许用同requestId查询或幂等补交。"""
        body = {
            "userId": request.user_id, "sessionId": request.session_id,
            "conversationTaskId": fence["conversationTaskId"], "schemaVersion": "2.3",
            "requestId": pending["requestId"], "candidateHash": pending["candidateHash"],
            "expectedGoalRevision": expected["goalRevision"],
            "expectedPlanRevision": expected["planRevision"],
            "expectedEffectVersion": expected["effectVersion"],
            "goalRevision": candidate["goalRevision"], "planRevision": candidate["planRevision"],
            "projection": candidate["projection"],
            "taskFence": {name: fence[name] for name in (
                "conversationTaskId", "taskVersion", "focusVersion", "executionGeneration")},
        }
        return await self._goal_revision_request("POST", "", request.user_id, body=body)

    async def read_goal_revision(self, user_id, session_id, task_id, request_id):
        """只读同一目标修订回执；该操作不创建候选、不推进版本，也不消耗恢复预算。"""
        params = {"userId": user_id, "sessionId": session_id, "conversationTaskId": task_id}
        return await self._goal_revision_request("GET", "/" + request_id, user_id, params=params)

    async def _goal_revision_request(self, method, suffix, user_id, *, body=None, params=None):
        """统一内部JWT、状态和回执结构校验；安全回执允许candidateHash作为两库对账锚点。"""
        token = jwt.encode({"sub": user_id, "exp": int(time.time()) + 60}, self.secret, algorithm="HS256")
        try:
            # 保留该历史内部端点的20秒语义，正式任务管理仍走独立TaskAuthorityClient的5秒池。
            response = await self._http().request(method, "/internal/v2/task-goals/revisions" + suffix,
                json=body, params=params, headers={"Authorization": "Bearer " + token},timeout=20)
        except httpx.RequestError as error:
            # Spring可能已经提交，调用方只能凭同一requestId回查；这里不伪造成功或自动生成新请求。
            raise ToolFailure("DEPENDENCY_UNAVAILABLE", "目标版本连接中断，请查询原请求结果", True, False) from error
        try:
            result = response.json()
        except ValueError as error:
            raise ToolFailure("DEPENDENCY_UNAVAILABLE", "目标版本返回不符合约定", True, False) from error
        if not response.is_success:
            # Spring框架错误页的error可能是字符串；只有受控对象代码可进入分类，不能因错误格式再次抛AttributeError。
            details = result.get("error") if isinstance(result, dict) else None
            code = details.get("code", "DEPENDENCY_UNAVAILABLE") if isinstance(details, dict) else "DEPENDENCY_UNAVAILABLE"
            raise ToolFailure(code, "目标版本请求未提交", code == "DEPENDENCY_UNAVAILABLE", False)
        required = {"schemaVersion", "requestId", "state", "action", "goalIds", "goalRevision",
                    "planRevision", "effectVersion", "allowedActions", "candidateHash"}
        if (not isinstance(result, dict) or set(result) != required or result.get("schemaVersion") != "2.3"
                or result.get("state") != "committed" or not isinstance(result.get("candidateHash"), str)
                or len(result["candidateHash"]) != 64):
            raise ToolFailure("DEPENDENCY_UNAVAILABLE", "目标版本返回不符合约定", True, False)
        # 去掉内部摘要后按公开2.3 DTO再校验，避免管理端点扩展出未登记恢复字段。
        public = dict(result);public.pop("candidateHash")
        self.contracts.goal_payload("goalRecoveryResult", public)
        return result
