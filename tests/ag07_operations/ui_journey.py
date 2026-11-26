"""获批AG07单次UI复验顺序与额度守卫；不发送业务，父驱动在每段调用前后核验。"""
import json,os,time
from pathlib import Path

PHASES=('prepare','correct','fresh','confirm','refund','saturation')
"""同一次旅程的固定阶段；确认单列，另外五段各一条文本。"""

class Journey:
    """阶段日志独占创建；不支持断点自动重试或重置预算。"""
    def __init__(self,path,*,profile="full"):
        """初始化零额度，开始15分钟付费时钟；重复路径拒绝覆盖旧运行。"""
        if profile not in ('full','remaining','paused_remaining','post_order','control_only'):raise ValueError('unregistered_journey_profile')
        # 续验固定省去已消费的购买输入，不能由调用方传任意步骤或扩大额度。
        # 已完成纠正并暂停的原任务只能进入fresh，不能重发correct或再次暂停来凑完整旅程。
        self.phases={'full':PHASES,'remaining':PHASES[1:],'paused_remaining':PHASES[2:],'post_order':PHASES[4:],'control_only':PHASES[5:]}[profile]
        # 已有唯一订单后只剩退款补充与限流取消；阶段集合没有confirm，不能重放任何购买动作。
        self.limit={'full':24,'remaining':20,'paused_remaining':19,'post_order':18,'control_only':0}[profile]
        self.path=Path(path);self.index=0;self.pending=None;self.failed=False;self.inputs=0;self.confirmations=0;self.sends=0
        self.started=time.monotonic()
        with self.path.open('x'):pass
    def _write(self,value):
        """先持久化阶段意图，文件失败也封闭旅程，不能漏记已尝试的输入。"""
        try:
            with self.path.open('a',encoding='utf-8') as f:f.write(json.dumps(value)+'\n');f.flush();os.fsync(f.fileno())
        except BaseException:self.failed=True;raise
    def begin(self,phase):
        """顺序、单在途与总时限检查在UI发送之前进行；未知阶段不消费合法额度。"""
        if self.failed or self.pending or self.index>=len(self.phases) or phase!=self.phases[self.index]:raise ValueError('journey_order_or_failed')
        if time.monotonic()-self.started>900:self.failed=True;raise ValueError('journey_deadline')
        self._write({'phase':phase,'status':'started'})
        self.pending=phase
        if phase=='confirm':self.confirmations+=1
        else:self.inputs+=1
    def end(self,phase,sends,*,evidence_complete):
        """完整来源及实际发送计数满足才进入下一段；预期失败UI由外层核零模型和无副作用。"""
        valid=(phase==self.pending and evidence_complete is True and sends.get('failed') is False
            and type(sends.get('reserved')) is int and self.sends<=sends['reserved']<=self.limit)
        if not valid:
            self.failed=True;self._write({'phase':phase,'status':'failed'});raise ValueError('journey_evidence_or_budget')
        self.sends=sends['reserved'];self._write({'phase':phase,'status':'passed','model_sends':self.sends})
        self.pending=None;self.index+=1
