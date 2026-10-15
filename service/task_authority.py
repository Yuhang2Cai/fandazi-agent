"""AG03 Spring管理客户端：只读轮次权威、完成补交、原支付重准备及执行事实核查。

这些能力不注册为模型工具；URL与身份只来自服务配置/可信受理，失败不回退旧协议。
"""
import time
from urllib.parse import quote
import httpx
import jwt
from service.contracts import Contracts
from conversation.tasks import TaskConflict,TaskFenced,digest


class TaskAuthorityClient:
    """所有HTTP均在本地数据库短事务之外，网络失败只表示回执未知。"""
    def __init__(self,base_url,secret,transport=None):
        """注入受控地址/短期JWT密钥及明确测试transport，不接受模型URL。"""
        self.base=base_url.rstrip('/');self.secret=secret;self.transport=transport;self.contracts=Contracts()

    async def call(self,method,path,user,*,params=None,body=None):
        """固定短期HS256身份；拒绝非法HTTP/非对象/过大响应，不返回异常正文。"""
        token=jwt.encode(dict(sub=user,exp=int(time.time())+60),self.secret,algorithm='HS256')
        try:
            async with httpx.AsyncClient(base_url=self.base,transport=self.transport,timeout=5,trust_env=False) as client:
                response=await client.request(method,path,params=params,json=body,headers={'Authorization':'Bearer '+token})
            if not response.is_success or len(response.content)>2_000_000:raise TaskConflict('权威状态暂不可用')
            value=response.json()
            if not isinstance(value,dict):raise TaskConflict('权威回执结构无效')
            return value
        except (httpx.RequestError,ValueError) as error:raise TaskConflict('权威回执暂不可用') from error

    async def admission(self,request):
        """回读原turn，不受理新输入；原始摘要/来源由Spring持久记录提供。"""
        fence=request.context['taskAdmission']['fence'];scope=fence['scope']
        value=await self.call('GET','/internal/v2/task-admissions/'+quote(fence['turnId'],safe=''),request.user_id,
            params=dict(userId=request.user_id,sessionId=request.session_id,conversationEpoch=scope['conversationEpoch']))
        required={'schemaVersion','traceId','bodySha256','source','admission','completedResult'}
        if not required.issubset(value) or set(value)-required-{'requestId'} or value['schemaVersion']!='2.2':raise TaskConflict('权威回执字段无效')
        if 'requestId' in value and (not isinstance(value['requestId'],str) or not value['requestId']):raise TaskConflict('权威来源身份无效')
        self.contracts.task_payload('turnAdmission',value['admission'])
        if value['completedResult'] is not None:self.contracts.task_payload('turnCompletionRequest',value['completedResult'])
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
