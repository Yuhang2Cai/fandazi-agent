"""Spring 版本化工具唯一 HTTP 边界：白名单、短时身份 JWT、结构校验与安全错误分类。"""

import time

import httpx
import jwt

from service.contracts import Contracts
from service.models import ToolFailure


class SpringToolClient:
    """只访问配置的后端地址和 17 个工具，模型不能指定 URL、用户或幂等键。"""

    def __init__(self, base_url, secret, transport=None):
        """注入服务地址与内部密钥；transport 仅用于显式隔离的 HTTP 回归测试。"""
        self.base_url, self.secret, self.transport = base_url.rstrip("/"), secret, transport
        self.contracts = Contracts()

    async def invoke(self, name, payload, request, task_id, action_version=1):
        """校验输入后调用 Spring；成功必须有合法业务结果，HTTP 200 不等于成功。"""
        self.contracts.tool_input(name, payload)
        body = dict(schemaVersion="1.1", userId=request.user_id, sessionId=request.session_id,
                    traceId=request.trace_id, runId=request.run_id, taskId=task_id,
                    actionVersion=action_version, idempotencyKey=f"{request.run_id}:{task_id}:{action_version}", payload=payload)
        # 新任务只能走完整栅栏传输；任何HTTP/结构失败都不会回退无许可的旧v1端点。
        task_protocol=request.schema_version=='2.2'
        if task_protocol:
            body.update(schemaVersion='2.0',taskFence=request.context['taskAdmission']['fence'])
            self.contracts.tool_request(name,body)
        token = jwt.encode({"sub": request.user_id, "exp": int(time.time()) + 60}, self.secret, algorithm="HS256")
        writing = name in {"create_group_buy_order", "pay_mock_order", "request_refund", "submit_complaint"}
        try:
            async with httpx.AsyncClient(base_url=self.base_url, transport=self.transport, timeout=20, trust_env=False) as client:
                path='/internal/v2/tools/' if task_protocol else '/internal/v1/tools/'
                response = await client.post(path+name, json=body, headers={"Authorization": "Bearer " + token})
        except httpx.RequestError as error:
            # 写响应丢失时不能知道提交结果，禁止自动重复；不公开可能包含地址的底层错误正文。
            raise ToolFailure("DEPENDENCY_UNAVAILABLE", "后端工具连接中断，请先查看业务记录确认结果", not writing, writing) from error
        try:
            result = response.json()
            self.contracts.validate(self.contracts.tools_v2 if task_protocol else self.contracts.tools, {"$ref": "#/commonResult"}, result)
        except (ValueError, TypeError) as error:
            raise ToolFailure("DEPENDENCY_UNAVAILABLE", "后端工具返回不符合约定", not writing, writing) from error
        if not result["ok"]:
            error = result["error"]
            raise ToolFailure(error["code"], error["message"], error["retryable"], writing and response.status_code >= 500)
        if not response.is_success:
            raise ToolFailure("DEPENDENCY_UNAVAILABLE", "后端响应状态不合法", not writing, writing)
        try:
            self.contracts.tool_output(name, result["data"])
        except ValueError as error:
            # 业务可能已写入但响应字段失真，不能当作普通程序错误丢失“不确定”状态或盲目重试。
            raise ToolFailure("DEPENDENCY_UNAVAILABLE", "后端工具结果不符合契约，请先查看业务记录", not writing, writing) from error
        return result["data"]
