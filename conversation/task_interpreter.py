"""AG03输入归属解释入口：独立于13类业务意图，不执行工具或更改任务状态。"""
from dataclasses import dataclass
from pathlib import Path
import copy
import logging
import math
from decimal import Decimal
import yaml
from service.contracts import Contracts


@dataclass(frozen=True)
class Ownership:
    """服务端解释结果；新请求始终是原文切片，澄清结果没有执行权限。"""
    action:str
    target_task_id:str|None=None
    target_task_version:int|None=None
    new_request:str|None=None
    reason:str='ambiguous'
    question:str|None=None
    new_request_end:int|None=None


class TaskInterpreter:
    """只解释一次输入归属，真正的生命周期变更仍由Spring持久控制/CAS完成。"""

    def __init__(self,semantic=None,settings=None):
        """semantic是预算保护的异步模型适配器；缺失时只能走确定规则或澄清。"""
        self.semantic=semantic
        self.contracts=Contracts()
        if settings is None:
            settings=yaml.safe_load((Path(__file__).resolve().parents[1]/'config/task_lifecycle.yaml').read_text(encoding='utf-8'))['input_ownership']
        self.settings=copy.deepcopy(settings)
        # 配置异常不能退为宽泛规则；阈值是冻结业务约束，任何调优需要更新方案与实验版本。
        if settings.get('version')!='task-ownership-r2' or settings.get('threshold')!=0.90 or settings.get('margin')!=0.15 or not isinstance(settings.get('exact'),dict):
            raise ValueError('任务归属配置不完整')
        allowed={'no_task','clarify_purchase','continue_or_unique_resume','continue','pause','cancel'}
        if any(not isinstance(key,str) or not key.strip() or value not in allowed for key,value in settings['exact'].items()):
            raise ValueError('审核整句配置无效')

    def _clarify(self,rows,reason='ambiguous',question=None):
        """一个问题附本人公开标签；不展示slots/正文/凭证，也不默认选择最近任务。"""
        if question is None:
            # 同类任务标题可相同，附公开ID提示区别；编号不是隐式默认选择，实际控制仍须完整ID及版本。
            labels='；'.join(row['title']+'（'+row['conversationTaskId'][:8]+'）' for row in rows[:5])
            question='请说明继续当前任务，还是切换到哪个任务？'+('可选：'+labels+'；保持当前任务。' if labels else '')
        return Ownership('clarify',reason=reason,question=question)

    @staticmethod
    def _span(query,evidence):
        """只接受Python Unicode码点半开区间；不截断修复错位，不接受模型改写新句。"""
        if not isinstance(evidence,dict) or evidence.get('kind')!='text_span':raise ValueError('缺少原文证据')
        start,end=evidence['start'],evidence['end']
        if type(start) is not int or type(end) is not int or not 0<=start<end<=len(query) or not query[start:end].strip():
            raise ValueError('原文位置无效')
        return query[start:end]

    @staticmethod
    def _unique_paused_reference(query,paused,target,action,verified_button):
        """核多个暂停目标的唯一公开引用；只返回是否允许该目标，不分类意图或执行控制。

        模型抄出目录ID只能证明目标存在，不能证明用户选中了它。只有本人已核按钮、
        完整公开ID、澄清界面已展示的八位ID前缀或唯一完整标题提供目标来源。多个命中
        或命中另一项均拒绝；不猜最近、列表首项，也不信任模型的reasonCode。
        """
        # 已核按钮具有明确的目标/版本/动作；语义候选不能借同一按钮改选另一个任务。
        if verified_button is not None:
            candidate='resume' if action=='switch' else action
            selected='resume' if verified_button['action']=='switch' else verified_button['action']
            row=next((row for row in paused if row['conversationTaskId']==target),None)
            return bool(row and verified_button['taskId']==target and candidate==selected
                and verified_button['taskVersion']==row['taskVersion'])
        # 原文匹配的是服务器当前公开目录中的引用，不是用关键词分类控制动作或业务意图。
        # 保留所有命中才能发现重复标题、前缀冲突以及同时提到两项的正文，不能用首个命中消歧。
        named=set()
        for row in paused:
            identity=row['conversationTaskId'];title=row['title']
            identifiers=[identity]+([identity[:8]] if len(identity)>8 else [])
            if any(value in query for value in identifiers) or title and title in query:
                named.add(identity)
        return named=={target}

    def validate_semantic(self,query,directory,raw,verified_button=None):
        """Schema→两个互异候选→完整来源/目标→有限分数/阈值→服务端原句切片。

        两个候选都必须合法；缺第二候选不能当0分，低分/异常一律澄清，方法无状态副作用。
        """
        rows=[row for row in [directory['currentTask'],*directory['pausedTasks']] if row]
        try:
            self.contracts.task_payload('taskDecision',raw)
            candidates=raw['candidates'];identities=[];index={row['conversationTaskId']:row for row in rows}
            for candidate in candidates:
                action,task,version=candidate['controlAction'],candidate['targetTaskId'],candidate['targetTaskVersion']
                # switch与resume在同一暂停目标上是同一效果，不能伪装成互异候选制造分差。
                identities.append(('resume' if action=='switch' else action,task,version))
                score=candidate['score']
                if type(score) not in {int,float} or not math.isfinite(score) or not 0<=score<=1:raise ValueError('非法分数')
                if action in {'continue','revise','pause','cancel','resume','switch'}:
                    row=index.get(task)
                    if row is None or row['taskVersion']!=version:raise ValueError('目标版本无效')
                    if action in {'continue','revise','pause'} and row is not directory['currentTask']:raise ValueError('目标不是前台')
                    if action in {'resume','switch'} and row['lifecycle']!='paused':raise ValueError('目标不是暂停任务')
                    permission='resume' if action=='switch' else action
                    if action in {'pause','cancel','resume','switch'} and permission not in row['availableActions']:raise ValueError('当前任务不支持此动作')
                elif task is not None or version is not None:raise ValueError('新目标或澄清不能自造任务ID')
                evidence=candidate['evidence']
                if evidence.get('kind')=='task_button':
                    if verified_button is None or evidence['taskId']!=verified_button['taskId'] or evidence['taskVersion']!=verified_button['taskVersion']:
                        raise ValueError('按钮未核验')
                else:self._span(query,evidence)
            if len(set(identities))!=2:raise ValueError('候选必须互异')
            first,second=candidates
            # 十进制配置边界不能被二进制浮点误差挤成0.149999；非法/非有限数已先拒绝。
            leading,runner=Decimal(str(first['score'])),Decimal(str(second['score']))
            if leading<runner or leading<Decimal(str(self.settings['threshold'])) or leading-runner<Decimal(str(self.settings['margin'])):
                return self._clarify(rows,'low_confidence')
            # 分数只用于候选排序，不能把泛指变成唯一目标。多个暂停任务的恢复/切换/取消
            # 必须另有原文公开引用或已核按钮，原S07的零焦点误切不受统计澄清容差豁免。
            paused=directory['pausedTasks'];chosen=first['targetTaskId'];action=first['controlAction']
            if (len(paused)>1 and action in {'resume','switch','cancel'}
                    and any(row['conversationTaskId']==chosen for row in paused)
                    and not self._unique_paused_reference(query,paused,chosen,action,verified_button)):
                return self._clarify(rows,'ambiguous_paused_reference')
            new_request=self._span(query,raw['newRequestSpan']) if raw['newRequestSpan'] is not None else None
            if first['controlAction']=='insert' and new_request is None:raise ValueError('新请求缺原文区间')
            if first['controlAction'] not in {'insert','revise'} and new_request is not None:raise ValueError('控制动作不能附带隐藏新请求')
            if first['controlAction']=='clarify':return self._clarify(rows,raw['reasonCode'])
            return Ownership(first['controlAction'],first['targetTaskId'],first['targetTaskVersion'],new_request,raw['reasonCode'],
                new_request_end=raw['newRequestSpan']['end'] if raw['newRequestSpan'] is not None else None)
        except (ValueError,TypeError,KeyError):return self._clarify(rows,'invalid_semantics')

    async def interpret(self,query,directory,*,verified_button=None,verified_confirmation=False,waiting_field=None):
        """按钮/确认→审核整句→严格类型字段→语义归属→一问澄清；不改变任务或业务字段。

        verified_*只能由Spring核验后的内部入口传入。退款原因和投诉正文均为自由文本，
        一律走归属解释；非终态run是否继续及新run是否可跟进仍由后续业务分类与CAS校验。
        """
        self.contracts.task_payload('taskDirectory',directory)
        if not isinstance(query,str) or not query.strip() or len(query)>20000:raise ValueError('输入原句无效')
        rows=[row for row in [directory['currentTask'],*directory['pausedTasks']] if row]
        current=directory['currentTask'];index={row['conversationTaskId']:row for row in rows}
        if len(index)!=len(rows) or (current and current['lifecycle']!='active') or any(row['lifecycle']!='paused' for row in directory['pausedTasks']):
            raise ValueError('任务目录状态不一致')
        # 输入带按钮时先验证完整引用，再决定是否快捷执行；不能因文字不在快捷集而绕过无效按钮。
        # 外部/过期引用必须在本地规则和模型之前停止，否则“暂停”可能被重新绑定到本人另一任务。
        if verified_button is not None:
            task=index.get(verified_button.get('taskId'));action=verified_button.get('action')
            permission='resume' if action=='switch' else action
            if not task or task['taskVersion']!=verified_button.get('taskVersion') or permission not in task['availableActions']:
                return self._clarify(rows,'stale_button')
            # 合法按钮的附加正文仍需语义解释；只有已有审核的完整界面文案才按按钮直接返回。
            if query in {'继续','暂停当前任务','取消当前任务','恢复任务','切换任务'}:
                return Ownership(action,task['conversationTaskId'],task['taskVersion'],reason='verified_button')
        if verified_confirmation and query in {'确认','确认购买','确认支付','确认退款','确认投诉'} and current:
            return Ownership('continue',current['conversationTaskId'],current['taskVersion'],reason='verified_confirmation')
        exact=self.settings['exact'].get(query)
        if exact=='no_task':return Ownership('no_task',reason='reviewed_exact')
        if exact=='clarify_purchase':return self._clarify(rows,question='暂时保留还是取消当前购买任务？')
        if exact=='continue_or_unique_resume' and current is None:
            if len(directory['pausedTasks'])==1:
                task=directory['pausedTasks'][0]
                return Ownership('resume',task['conversationTaskId'],task['taskVersion'],reason='unique_paused')
            return self._clarify(rows)
        if exact in {'continue_or_unique_resume','continue','pause','cancel'}:
            if current is None:return self._clarify(rows)
            action='continue' if exact=='continue_or_unique_resume' else exact
            if action!='continue' and action not in current['availableActions']:return self._clarify(rows,'action_unavailable')
            return Ownership(action,current['conversationTaskId'],current['taskVersion'],reason='reviewed_exact')
        # 类型快捷路径只接受完整数量整数；自由文本、ID、金额口径或附加指令不走此分支。
        if current and waiting_field=='quantity' and query.isascii() and query.isdecimal() and 1<=int(query)<=99:
            return Ownership('continue',current['conversationTaskId'],current['taskVersion'],reason='strict_quantity')
        # 目录中没有当前任务和暂停任务时不存在“这句话属于哪个任务”的歧义。此处只跳过
        # 任务归属模型，并把未经改写的完整原文交给后续十三类意图分类；不会提前决定业务
        # 意图、调用工具或写入状态。审核控制整句已经在上方处理，因此“继续/暂停/取消”等
        # 无目标请求仍会澄清，不能借空目录快捷路径创建伪业务任务。
        if current is None and not directory['pausedTasks']:
            return Ownership('insert',new_request=query,reason='empty_directory',new_request_end=len(query))
        if self.semantic is None:return self._clarify(rows,'semantic_unavailable')
        try:raw=await self.semantic(query,copy.deepcopy(directory))
        except Exception as error:
            # 模型连接、响应解析等异常仍只澄清；公开任务ID帮助关联目录，禁止输出异常正文、原文或凭证。
            logging.getLogger(__name__).warning('任务归属模型不可用 type=%s current_task=%s',
                type(error).__name__,current['conversationTaskId'] if current else None)
            return self._clarify(rows,'semantic_unavailable')
        return self.validate_semantic(query,directory,raw,verified_button)
