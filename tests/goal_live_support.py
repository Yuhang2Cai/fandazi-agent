"""GR-08真实目标故障验收装配：复用双服务生命周期并补目标、四写回执与重启观察。

该模块只编排真实 Agent/Spring HTTP 和两库查询。它不直接写订单、支付、退款、
投诉、目标成功或恢复成功；私有工具请求只保留在测试内存，不写入安全证据。
"""
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote
import copy
import httpx

from tests.task_live_fault_support import LiveFaultEnvironment
from tests.task_process_driver import SPRING_READINESS_PATH


class GoalLiveEnvironment(LiveFaultEnvironment):
    """在冻结 GR-08 端口和独立 Spring 库上提供目标专用的最小真实操作。"""

    def goal_request(self, case, request_id):
        """按权威投影版本构造公开恢复正文，不允许测试上传工具、成功状态或确认凭证。"""
        projection=self.bridge('goalProjection',case,taskId=case['taskId'])
        return dict(schemaVersion='2.3',requestId=request_id,goalIds=['goal-read'],action='retry_reads',
            expectedGoalRevision=projection['goalRevision'],expectedPlanRevision=projection['planRevision'],
            expectedEffectVersion=projection['effectVersion'])

    def agent_recovery(self, case, request, agent=0):
        """经指定真实 Agent 进程转发到 Spring，调用方负责决定是否并发或注入回包故障。"""
        body=dict(userId=case['userId'],sessionId=case['sessionId'],taskId=case['taskId'],request=request)
        return self.client.post(self.agent_urls[agent]+'/internal/v2/agent/gr08-goal-recovery',json=body,
            headers=self.headers(case['userId']))

    def concurrent_recovery(self, case, request):
        """同时释放两个 Agent 调用；两个调用共享同一任务和正文，不能用不同 scope 冒充竞争。"""
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(self.agent_recovery,case,copy.deepcopy(request),index) for index in range(2)]
            return [future.result(timeout=40) for future in futures]

    def tool_call(self, case, through_proxy=True):
        """发送一次真实内部工具 HTTP；响应丢失时调用方只能查原执行键，不能在此自动重试。"""
        base=self.spring_proxy.url if through_proxy else self.spring_url
        return self.client.post(base+'/internal/v2/tools/'+case['toolName'],json=case['request'],
            headers=self.headers(case['userId']))

    def receipt(self, case):
        """按原 user/session/epoch/task/run/turn/key 查询权威最小回执，不查询当前焦点替代原范围。"""
        request=case['request'];fence=request['taskFence'];params=dict(userId=case['userId'],sessionId=case['sessionId'],
            conversationEpoch=case['conversationEpoch'],conversationTaskId=case['taskId'],runId=request['runId'],turnId=fence['turnId'])
        response=self.client.get(self.spring_url+'/internal/v2/task-executions/'+quote(case['executionKey'],safe=''),
            params=params,headers=self.headers(case['userId']))
        response.raise_for_status();return response.json()

    def scoped_snapshot(self, case):
        """读取当前 scope 的版本、剩余目标、outbox 和逐类副作用；结果可安全写入脱敏证据。"""
        projection=self.bridge('goalProjection',case,taskId=case['taskId']) if 'goal-read' in str(case.get('projection','')) else None
        rows=self.sql('SELECT goal_revision,plan_revision,effect_version,lifecycle,execution_generation FROM agent_conversation_tasks '
            'WHERE conversation_task_id=%s',(case['taskId'],))
        outbox=self.sql('SELECT COUNT(*) AS n FROM agent_task_event_outbox WHERE session_id=%s',(case['sessionId'],))[0]['n']
        return dict(task=rows[0],projection=projection,outbox=outbox,business=self.counts(case))

    def prime_private_goal_budget(self, case):
        """通过真实受理和 Agent 认领建立私有目标状态，再以一个MySQL事务消费共享读取预算。"""
        directory=self.bridge('directory',case);task=directory['currentTask']
        accepted=self.bridge('admit',case,input=dict(requestId='gr08-budget-'+case['sessionId'],body='恢复合成共享读取',
            taskId=task['conversationTaskId'],taskVersion=task['taskVersion'],focusVersion=directory['focusVersion'],executable=True))
        request=self.request(case,accepted,query='恢复合成共享读取')
        claim_response=self.storage(case,'claim',request,agent=0)
        # 先区分 HTTP 边界拒绝与合法 claim 结果；缺少 owner 时报告实际 disposition，避免
        # KeyError 抹掉“已有执行者”或“许可失效”等可定位状态。
        detail=claim_response.json().get('detail') if claim_response.status_code!=200 else None
        assert claim_response.status_code==200, f"目标预算认领失败：http={claim_response.status_code}，detail={detail}"
        claimed=claim_response.json();owner=claimed.get('owner')
        assert claimed.get('disposition')=='claimed' and owner, f"目标预算未取得唯一 owner：{claimed.get('disposition')}"
        initial=self.storage(case,'goal_state',request,agent=0).json()
        consumed=self.storage(case,'recovery_budget',request,agent=0,owner=owner,
            keys=['goal-read:shared-read:fixed-digest'],limit=2).json()
        return dict(request=request,owner=owner,initial=initial,consumed=consumed)

    def private_goal_state(self, case, request, agent=0):
        """重启后从共享 Agent MySQL 读取原任务目标版本和恢复计数，不依赖旧进程内对象。"""
        response=self.storage(case,'goal_state',request,agent=agent);response.raise_for_status();return response.json()

    def restart_all(self):
        """保留两库原数据，实际停止并重建 Spring 与两个 Agent 进程；故障代理端口保持不变。"""
        before=[process.starts[-1] for process in self.processes]
        for process in reversed(self.processes):process.stop()
        self.spring.start(SPRING_READINESS_PATH)
        for process in self.processes[1:]:process.start('/internal/v2/health')
        after=[process.starts[-1] for process in self.processes]
        self.write_safe('restart-processes.json',dict(before=before,after=after,database_reset=False))
        return before,after
