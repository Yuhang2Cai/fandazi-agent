"""本机告警状态机：消费受信观测快照，不执行工具、重试交易或解除业务围栏。

触发、人工确认、恢复相互独立；未知写必须收到同键权威核查闭合事实才恢复。
状态由CLI与读取游标一起原子保存；规则沿用AG07冻结阈值，不宣称性能通过。
"""
from copy import deepcopy
from hashlib import sha256
import json
import math
import re


SEVERITIES = {'informational':0,'warning':1,'monitor_degraded':2,'critical':3}
REASONS = frozenset(('investigating','mitigated','false_positive_reviewed','owner_assigned'))
MAX_ALERTS = 256
"""只允许固定确认原因与有界告警；任意文本不能进入常规运维输出。"""


def _number(snapshot, name):
    """缺指标保留未知，负值/非有限值拒绝，布尔值不冒充计数。"""
    value=snapshot.get(name)
    if value is None:return None
    if type(value) not in (int,float) or not math.isfinite(value) or value<0:
        raise ValueError('invalid_alert_metric')
    return value


class AlertEngine:
    """具有恢复与冷却记忆的单实例状态机；调用者负责进程间排他。"""

    def __init__(self, state=None):
        """复制持久状态，不建立线程；损坏状态拒绝而不静默重置告警。"""
        self.state=deepcopy(state) if state is not None else {
            'version':'ag07.alerts.v1','last_time':0,'alerts':{},'outbox_streak':0,'counters':{}}
        try:
            if (self.state['version']!='ag07.alerts.v1' or len(self.state['alerts'])>MAX_ALERTS
                    or len(json.dumps(self.state))>1024*1024):raise ValueError()
            for key,row in self.state['alerts'].items():
                if (not re.fullmatch('[0-9a-f]{24}',key) or row['id']!=key
                        or row['status'] not in ('open','acknowledged','resolved')
                        or row['severity'] not in SEVERITIES):raise ValueError()
        except (KeyError,TypeError,ValueError):raise ValueError('invalid_alert_state') from None

    def ack(self, alert_id, reason_code):
        """仅确认现有告警；不运行业务恢复，已恢复条目保持resolved。"""
        if reason_code not in REASONS:raise ValueError('invalid_ack_reason')
        if alert_id not in self.state['alerts']:raise ValueError('alert_not_found')
        row=self.state['alerts'][alert_id]
        if row['status']!='resolved':row['status']='acknowledged'
        row['ack_reason']=reason_code
        return deepcopy(row)

    def evaluate(self, snapshot, now):
        """按观测时间评估一次，返回需要本机通知的变更；无来源不能推断恢复。

snapshot只含汇总数与安全摘要。window_id表示独立统计窗口；A02恢复必须跨两窗口。
本函数不改变业务权限，critical是运维处置要求，不是假装已经自动停止写入。
"""
        if type(now) not in (int,float) or not math.isfinite(now) or now<self.state['last_time']:
            raise ValueError('invalid_alert_clock')
        release=snapshot.get('release','unknown')
        if not re.fullmatch('[0-9a-f]{7,64}|unknown',release):raise ValueError('invalid_alert_release')
        self.state['last_time']=now
        notices=[];conditions={}

        def condition(rule,reason,active,severity='warning',scope='global'):
            """三态条件区分触发、明确恢复与来源未知；指纹隔离发布及对象。"""
            key=sha256(f'{rule}:{release}:{reason}:{scope}'.encode()).hexdigest()[:24]
            conditions[key]=(rule,reason,active,severity,scope)

        def above(name,threshold,inclusive=False):
            """阈值两侧沿冻结规格，缺值返回None。"""
            value=_number(snapshot,name)
            return None if value is None else value>=threshold if inclusive else value>threshold

        # 未知写与状态冲突按对象锁存；从窗口消失不构成恢复证明。
        for name,reason in [('unknown_writes','unknown_write'),('conflicts','state_conflict')]:
            values=snapshot.get(name,[])
            if not isinstance(values,list) or len(values)>MAX_ALERTS:raise ValueError('invalid_alert_scope')
            for scope in values:
                if not isinstance(scope,str) or not re.fullmatch('[0-9a-f]{24}',scope):raise ValueError('invalid_alert_scope')
                condition('A01',reason,True,'critical',scope)
        for row in self.state['alerts'].values():
            if row['rule']=='A01' and row['release']==release and row['scope'] in snapshot.get('cleared_writes',[]):
                condition('A01',row['reason'],False,'critical',row['scope'])

        complete,errors=_number(snapshot,'completed'),_number(snapshot,'errors')
        dependence=_number(snapshot,'dependency_errors')
        failed=(dependence is not None and dependence>=3) or (complete is not None and errors is not None and complete>=5 and errors/complete>=0.2)
        condition('A02','dependency_or_business',True if failed else False if None not in (complete,errors,dependence) else None)
        condition('A03','control_pending',above('control_age',60))
        enabled=snapshot.get('outbox_enabled');age=_number(snapshot,'outbox_age')
        # 只对启用消费者连续两轮积压报警；未启用时以信息项披露，不声称投递失败。
        backlog=enabled is True and age is not None and age>60
        self.state['outbox_streak']=min(2,self.state['outbox_streak']+1) if backlog else 0
        condition('A03','outbox_backlog',self.state['outbox_streak']>=2 if enabled is not None and age is not None else None)
        condition('A03','outbox_consumer_disabled',enabled is False and age is not None and age>60,'informational')
        condition('A04','admission_rejected',above('rejected',3,True))
        condition('A04','ended_resource_leak',above('ended_resource_age',30,True),'critical')
        heartbeat,last_flush=_number(snapshot,'heartbeat'),_number(snapshot,'last_flush')
        degraded=heartbeat is None or last_flush is None or now-heartbeat>30 or now-last_flush>30 or snapshot.get('lag') is True
        for name in ('dropped','sink_error'):
            count=_number(snapshot,name)
            if count is None:degraded=True
            else:
                old=self.state['counters'].get(name,0)
                # 计数下降说明实例变化；不能用旧大值遮住新实例的观测失败。
                if count>old or (count<old and count>0):degraded=True
                self.state['counters'][name]=count
        condition('A05','monitor_unavailable',degraded,'monitor_degraded')
        ratio=_number(snapshot,'budget_ratio')
        condition('A06','budget_unknown',ratio is None,'informational')
        condition('A06','budget_threshold',None if ratio is None else ratio>=0.8,'critical' if ratio is not None and ratio>=1 else 'warning')
        condition('A06','usage_unknown',above('unknown_usage',0),'informational')
        condition('A06','slow_request',above('slow_requests',0))

        # 更新告警与通知分开；ack也必须继续观测，严重度升级立即通知。
        for key,(rule,reason,active,severity,scope) in conditions.items():
            row=self.state['alerts'].get(key)
            if active is None:continue
            if active:
                is_new=row is None or row['status']=='resolved'
                if row is None:
                    if len(self.state['alerts'])>=MAX_ALERTS:
                        done=sorted((x for x in self.state['alerts'].values() if x['status']=='resolved'),key=lambda x:x['last_seen'])
                        if not done:raise ValueError('alert_capacity_exceeded')
                        del self.state['alerts'][done[0]['id']]
                    row={'id':key,'rule':rule,'reason':reason,'release':release,'scope':scope,'severity':severity,
                         'status':'open','first_seen':now,'last_seen':now,'last_notified':now,'count':0,'ack_reason':None}
                    self.state['alerts'][key]=row
                escalate=SEVERITIES[severity]>SEVERITIES[row['severity']]
                row.update(last_seen=now,count=row['count']+1,severity=severity,recovery_windows=[])
                if is_new:row.update(status='open',ack_reason=None,first_seen=now)
                if is_new or escalate or now-row['last_notified']>=300:
                    row['last_notified']=now;notices.append(deepcopy(row))
            elif row is not None and row['status']!='resolved':
                if rule=='A02':
                    window=snapshot.get('window_id')
                    if type(window) is not int:continue
                    windows=row.setdefault('recovery_windows',[])
                    if window not in windows:windows.append(window)
                    if len(windows)<2:continue
                row.update(status='resolved',last_seen=now,last_notified=now)
                notices.append(deepcopy(row))
        return notices
