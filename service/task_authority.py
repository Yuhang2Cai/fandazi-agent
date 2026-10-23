"""AG03 Spring管理客户端：只读轮次权威、完成补交、原支付重准备及执行事实核查。

这些能力不注册为模型工具；URL与身份只来自服务配置/可信受理，失败不回退旧协议。
"""

# 阶段观测只记录时长及安全计数，不改变请求、返回、权限或异常传播。
from service.telemetry import observed
import logging
import time
from urllib.parse import quote
import httpx
import jwt
from service.contracts import Contracts
from conversation.tasks import TaskConflict,TaskFenced,digest
from goals.models import GoalRecoveryResult
from service.goal_runtime import GoalRevisionUnknown


_AUTHORITY_LOG = logging.getLogger("task_authority")


class TaskAuthorityClient:
    """所有HTTP均在本地数据库短事务之外，网络失败只表示回执未知。"""
    def __init__(self,base_url,secret,transport=None,*,client=None):
        """注入可信地址/密钥及管理专用池；借用客户端不转移关闭责任，不接受模型URL。"""
        from service.runtime_resources import validate_borrowed_client
        validate_borrowed_client(base_url,client)
        self.base=base_url.rstrip('/');self.secret=secret;self.transport=transport;self.contracts=Contracts()
        self._client=client;self._owns_client=client is None;self._closed=False

    def _http(self):
        """管理核查复用独立8/4池，不共享业务JWT、请求正文或权限结论。"""
        if self._closed:raise RuntimeError('管理客户端已关闭')
        if self._client is None:
            from service.runtime_resources import create_http_client
            self._client=create_http_client(self.base,'authority',transport=self.transport)
        return self._client

    async def aclose(self):
        """幂等关闭自建资源；注入池始终由创建者释放。"""
        if self._closed:return
        self._closed=True
        if self._owns_client and self._client is not None:await self._client.aclose()

    @observed("authority.http")
    async def call(self,method,path,user,*,params=None,body=None):
        """固定短期HS256身份；拒绝非法HTTP/非对象/过大响应，不返回异常正文。"""
        token=jwt.encode(dict(sub=user,exp=int(time.time())+60),self.secret,algorithm='HS256')
        try:
            # 每次重新签发身份且保持5秒网络阶段上限，不因池复用缓存权威许可。
            response=await self._http().request(method,path,params=params,json=body,headers={'Authorization':'Bearer '+token},timeout=5)
            if not response.is_success or len(response.content)>2_000_000:raise TaskConflict('权威状态暂不可用')
            value=response.json()
            if not isinstance(value,dict):raise TaskConflict('权威回执结构无效')
            return value
        except TaskConflict:
            # TaskConflict 继承 ValueError；权威端明确的HTTP/结构冲突必须原样上抛，不能误报成传输故障。
            raise
        except (httpx.RequestError,ValueError) as error:
            # 只记录固定管理路径和异常类型，用于区分连接拒绝、超时与非 JSON 回执；
            # 请求正文、凭证和底层异常文本都不进入日志。
            _AUTHORITY_LOG.warning("权威HTTP回执不可用 method=%s path=%s type=%s",method,path,type(error).__name__)
            raise TaskConflict('权威回执暂不可用') from error

    async def admission(self,request):
        """回读原turn，不受理新输入；原始摘要、任务协议和目标版本均以 Spring 持久值为准。"""
        fence=request.context['taskAdmission']['fence'];scope=fence['scope']
        value=await self.call('GET','/internal/v2/task-admissions/'+quote(fence['turnId'],safe=''),request.user_id,
            params=dict(userId=request.user_id,sessionId=request.session_id,conversationEpoch=scope['conversationEpoch']))
        # 内部 authority 接口沿用 2.2 外层信封；protocolVersion 表示这条任务实际冻结的执行协议，
        # goalContext 只在 2.3 出现。二者必须和本次 Spring 下发请求逐字段一致，不能由 Agent 猜测升级。
        required={'schemaVersion','traceId','bodySha256','source','admission','completedResult'}
        allowed=required|{'requestId','protocolVersion','goalContext'}
        if not required.issubset(value) or set(value)-allowed or value['schemaVersion']!='2.2':
            raise TaskConflict('权威回执字段无效')
        if 'requestId' in value and (not isinstance(value['requestId'],str) or not value['requestId']):raise TaskConflict('权威来源身份无效')
        self.contracts.task_payload('turnAdmission',value['admission'])
        if value['completedResult'] is not None:self.contracts.task_payload('turnCompletionRequest',value['completedResult'])
        expected_protocol=getattr(request,'schema_version','2.2')
        persisted_protocol=value.get('protocolVersion',value['admission'].get('protocolVersion'))
        # 2.3 必须由权威端显式回传完全相同的目标集合和版本；缺失、降级或跨任务目标都立即拒绝。
        if expected_protocol=='2.3':
            expected_goal=request.context.get('goalContext')
            actual_goal=value.get('goalContext');goal_fields={'goalRevision','planRevision','effectVersion','goalIds'}
            if persisted_protocol!='2.3':raise TaskConflict('权威回执与目标任务协议不一致')
            if (not isinstance(actual_goal,dict) or set(actual_goal)!=goal_fields or not isinstance(expected_goal,dict)
                    or set(expected_goal)!=goal_fields):
                raise TaskConflict('权威目标上下文结构不一致')
            if any(type(actual_goal[name]) is not int or actual_goal[name]!=expected_goal[name]
                    for name in ('goalRevision','planRevision','effectVersion')):
                actual_versions=tuple(actual_goal[name] for name in ('goalRevision','planRevision','effectVersion'))
                expected_versions=tuple(expected_goal[name] for name in ('goalRevision','planRevision','effectVersion'))
                # 仅报告非敏感版本整数，便于定位跨服务CAS顺序；目标正文、对象和凭证仍不进日志。
                raise TaskConflict(f'权威目标版本不一致（权威={actual_versions}，请求={expected_versions}）')
            actual_ids=actual_goal['goalIds'];expected_ids=expected_goal['goalIds']
            # goalIds 表达集合而非执行顺序；仍拒绝非字符串、重复、缺失和跨任务替换。
            if (not isinstance(actual_ids,list) or not isinstance(expected_ids,list)
                    or any(not isinstance(item,str) or not item for item in actual_ids+expected_ids)
                    or len(set(actual_ids))!=len(actual_ids) or len(set(expected_ids))!=len(expected_ids)
                    or set(actual_ids)!=set(expected_ids)):
                raise TaskConflict('权威目标身份不一致')
        # 旧任务可兼容尚未增加顶层 protocolVersion 的 2.2 authority，但不得夹带目标上下文。
        elif persisted_protocol!=expected_protocol or value.get('goalContext') is not None:
            raise TaskConflict('权威回执与任务协议不一致')
        return value

    async def complete(self,request,completion):
        """补交已持久化的同一结果；HTTP丢失时可重复补交，不重新执行业务。"""
        self.contracts.task_payload('turnCompletionRequest',completion)
        result=await self.call('POST','/internal/v2/task-admissions/'+quote(completion['turnId'],safe='')+'/completion',request.user_id,body=completion)
        self.contracts.task_payload('turnCompletionRequest',result)
        if result!=completion:raise TaskConflict('完成回执与原结果不同')
        return result

    async def reprepare_payment(self,request,order_id,version):
        """仅确定性恢复处理器调用；绑定原停点/订单、新动作版本，不创建订单或支付。"""
        protocol='2.3' if request.schema_version=='2.3' else '2.2'
        raw=dict(schemaVersion=protocol,requestId=request.context['taskAdmission']['fence']['turnId']+'-payment',fence=request.context['taskAdmission']['fence'],orderId=order_id,actionVersion=version)
        self.contracts.task_payload('taskPaymentPreparationRequest',raw)
        result=await self.call('POST','/internal/v2/task-payments/reprepare',request.user_id,body=raw)
        self.contracts.task_payload('taskPaymentPreparationResult',result);return result

    async def receipt(self,request,execution_key):
        """只读原执行身份；unknown绝不是not_executed，不向工具桥重发业务。"""
        f=request.context['taskAdmission']['fence'];s=f['scope']
        result=await self.call('GET','/internal/v2/task-executions/'+quote(execution_key,safe=''),request.user_id,
            params=dict(userId=request.user_id,sessionId=request.session_id,conversationEpoch=s['conversationEpoch'],conversationTaskId=f['conversationTaskId'],runId=f['runId'],turnId=f['turnId']))
        expected_schema='2.3' if getattr(request,'schema_version','2.2')=='2.3' else '2.2'
        common={'schemaVersion','state','executionKeyHash','conversationTaskId','runId','turnId','resources','summary'}
        expected_fields=common|({'toolName'} if result.get('state')=='committed' else set())
        resource_fields={'orderId','voucherId','quoteId'}|(
            {'refundRequestId','complaintTicketId'} if expected_schema=='2.3' else {'refundId','complaintId'})
        resources=result.get('resources');summary=result.get('summary')
        if (set(result)!=expected_fields or result.get('schemaVersion')!=expected_schema
                or result.get('state') not in {'unknown','committed'}
                or result.get('executionKeyHash')!=digest(execution_key)
                or not isinstance(resources,dict) or not set(resources)<=resource_fields
                or not isinstance(summary,dict) or not set(summary)<={'status','reasonCode'}
                or result.get('conversationTaskId')!=f['conversationTaskId'] or result.get('runId')!=f['runId'] or result.get('turnId')!=f['turnId']):
            raise TaskConflict('执行回查归属不符')
        if (result['state']=='unknown' and (resources or result.get('toolName') is not None or set(summary)-{'reasonCode'})):
            raise TaskConflict('未知执行回查夹带业务结果')
        if result['state']=='committed' and set(summary)-{'status'}:raise TaskConflict('已提交执行回查夹带非业务状态')
        return result

    async def invalidate_preparation(self,request,version,fields):
        """只撤销当前可信task的旧准备，不调用17业务工具；同动作版本和字段集合必须回同一回执。"""
        body=dict(schemaVersion='2.2',fence=request.context['taskAdmission']['fence'],traceId=request.trace_id,
            actionVersion=version,changedFields=sorted(fields))
        result=await self.call('POST','/internal/v2/task-preparations/invalidate',request.user_id,body=body)
        if result!=dict(schemaVersion='2.2',state='invalidated',actionVersion=version):raise TaskConflict('参数修订回执不一致')
        return result

    async def commit_goal_revision(self,request,fence,pending,expected,candidate):
        """提交已在本地持久化的候选；传输未知交给协调器按原请求只读补查。

        请求身份、任务围栏、预期版本和候选摘要都来自可信运行状态。模型只能建议计划，
        不能控制账号、URL、requestId 或 CAS 前置版本。
        """
        # 生产认领围栏还包含scope、runId和turnId；Spring目标接口采用严格白名单，
        # 这里只投影CAS实际使用的四个字段，避免把内部上下文扩散到跨服务协议。
        fence_fields=('conversationTaskId','taskVersion','focusVersion','executionGeneration')
        if not isinstance(fence,dict) or any(name not in fence for name in fence_fields):
            raise TaskConflict('目标修订任务围栏无效')
        task_fence={name:fence[name] for name in fence_fields}
        body=dict(userId=request.user_id,sessionId=request.session_id,
            conversationTaskId=fence['conversationTaskId'],schemaVersion='2.3',requestId=pending['requestId'],
            candidateHash=pending['candidateHash'],expectedGoalRevision=expected['goalRevision'],
            expectedPlanRevision=expected['planRevision'],expectedEffectVersion=expected['effectVersion'],
            goalRevision=candidate['goalRevision'],planRevision=candidate['planRevision'],
            projection=candidate['projection'],taskFence=task_fence)
        value=await self._goal_revision_request('POST','',request.user_id,body=body)
        return self._validate_goal_revision(value,pending)

    async def read_goal_revision(self,user_id,session_id,task_id,request_id):
        """ACK 丢失后查询同一 requestId；GET 不携带候选正文，也不产生新修订。"""
        params=dict(userId=user_id,sessionId=session_id,conversationTaskId=task_id)
        value=await self._goal_revision_request('GET','/'+quote(request_id,safe=''),user_id,params=params)
        # 回查时摘要必须由Spring原回执返回；协调器随后还会与本地候选做最终匹配。
        return self._validate_goal_revision(value,dict(requestId=request_id,candidateHash=value.get('candidateHash')))

    @observed("authority.http")
    async def _goal_revision_request(self,method,suffix,user,*,params=None,body=None):
        """目标版本专用传输：明确4xx与可能已提交的断线/5xx采用不同异常。"""
        token=jwt.encode(dict(sub=user,exp=int(time.time())+60),self.secret,algorithm='HS256')
        try:
            response=await self._http().request(method,'/internal/v2/task-goals/revisions'+suffix,
                params=params,json=body,headers={'Authorization':'Bearer '+token},timeout=5)
        except httpx.RequestError as error:
            # 请求可能已到达并提交，不能当作明确失败后换键重发。
            raise GoalRevisionUnknown('目标修订传输结果未知') from error
        if response.status_code in {400,403,404,409}:
            raise TaskConflict('目标修订被权威服务拒绝')
        if not response.is_success or len(response.content)>2_000_000:
            raise GoalRevisionUnknown('目标修订提交结果待核查')
        try:value=response.json()
        except ValueError as error:raise GoalRevisionUnknown('目标修订回执无法解析') from error
        if not isinstance(value,dict):raise GoalRevisionUnknown('目标修订回执结构未知')
        return value

    @staticmethod
    def _validate_goal_revision(value,pending):
        """验证公开恢复结果和私有候选摘要；不匹配不能激活本地计划。"""
        expected_fields={'schemaVersion','requestId','state','action','goalIds','goalRevision','planRevision',
            'effectVersion','allowedActions','candidateHash'}
        if (set(value)!=expected_fields or value.get('requestId')!=pending.get('requestId')
                or value.get('candidateHash')!=pending.get('candidateHash')):
            raise TaskConflict('目标修订回执与原候选不一致')
        public={key:item for key,item in value.items() if key!='candidateHash'}
        try:GoalRecoveryResult.model_validate(public)
        except ValueError as error:raise TaskConflict('目标修订回执结构无效') from error
        if value['state']!='committed' or value['action']!='replan_remaining':
            raise TaskConflict('目标修订未提交')
        return value
