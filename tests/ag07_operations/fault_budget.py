"""AG07有界故障轮门控：一次注入/恢复、30分钟总窗口，首错停新动作。

它只管理预算；真实资源操作仍须目标归属和网络守卫。关闭自有资源不视为新故障轮。
"""
import re
import time


class FaultBudget:
    """单主驱动顺序消费F01—F05；复用有独立身份，不能同时充当新注入成功。"""
    def __init__(self,clock=time.monotonic):
        """使用可注入单调时钟，真实驱动在冻结之后才建立这一个预算实例。"""
        self.clock=clock;self.started=clock();self.deadline=self.started+1800
        self.states={};self.reuse_proofs={};self.failure=None;self.active=None

    def _new_action(self,case):
        """超时、首错、未知身份或已用额度均拒绝，不因方法抛异常返还额度。"""
        if case not in {'F01','F02','F03','F04','F05'}:raise ValueError('unknown_fault_case')
        if self.failure is not None:raise ValueError('fault_round_stopped')
        if self.clock()<self.started:raise ValueError('fault_clock_reversed')
        if self.clock()>=self.deadline:raise TimeoutError('fault_round_deadline')
        if case in self.states or self.active is not None:raise ValueError('fault_already_used_or_active')

    def begin(self,case):
        """调用外部故障动作前先消费该类的一次额度。"""
        self._new_action(case);self.states[case]='injected';self.active=case

    def recover(self,case):
        """仅给已注入类别登记一次恢复；首错后仍可归还自有资源，但不得再判整轮通过。"""
        if self.active!=case or self.states.get(case)!='injected':raise ValueError('invalid_fault_recovery')
        self.states[case]='recovery_started'

    def complete(self,case):
        """真实业务回读后才登记完成，超时或已有失败不能借恢复成功洗掉原失败。"""
        if self.failure is not None or self.clock()>=self.deadline:raise ValueError('fault_round_not_passable')
        if self.active!=case or self.states.get(case)!='recovery_started':raise ValueError('missing_fault_recovery')
        self.states[case]='complete';self.active=None

    def reuse(self,case,evidence):
        """接收已核字节/来源摘要；这里只核登记完整性，调用者必须先验证原证据与相关输入。"""
        self._new_action(case)
        if (not isinstance(evidence,dict) or set(evidence)!={'source_tree','result_sha256','unchanged_inputs'}
                or evidence['unchanged_inputs'] is not True
                or not isinstance(evidence['source_tree'],str) or re.fullmatch('[0-9a-f]{40}',evidence['source_tree']) is None
                or not isinstance(evidence['result_sha256'],str) or re.fullmatch('[0-9a-f]{64}',evidence['result_sha256']) is None):
            raise ValueError('fault_reuse_unproven')
        self.states[case]='reused';self.reuse_proofs[case]=dict(evidence)

    def fail(self,reason):
        """保留首个安全原因码并停止所有新注入，不记录原敏感异常正文。"""
        if not isinstance(reason,str) or re.fullmatch('[a-z_]{1,80}',reason) is None:raise ValueError('invalid_failure_code')
        if self.failure is None:self.failure=reason

    def summary(self):
        """未完成类别明确保留，不从已执行数量推导五类全通过。"""
        return {'completed':sorted(k for k,v in self.states.items() if v=='complete'),
                'reused':sorted(k for k,v in self.states.items() if v=='reused'),
                'pending':sorted(set(['F01','F02','F03','F04','F05'])-set(self.states)),
                'active':self.active,'failure':self.failure,'model_sends_allowed':0,'performance_matrix_runs_allowed':0}
