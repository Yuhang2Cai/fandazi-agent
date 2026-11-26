"""单次输入的固定上下文会话：同快照、按运行/目标取事实、按实际模型包装计量。

依赖纯视图渲染和部署预算。既不读数据库也不调用模型；运行引擎在本地规则未中后
延迟创建实例。各模型入口接收该对象，不能自行读取另一版本或复用其他模型窗口。
"""
import copy
from dataclasses import dataclass,field
from conversation.budget import ModelBudget,load_profile
from conversation.context import build_view
from conversation.models import ContextSnapshot,canonical,validate_public


class ContextUnavailable(ValueError):
    """必要上下文或预算无法核验时的稳定错误；引擎须澄清，不发已知不可靠请求。"""


@dataclass(frozen=True)
class _WireBudget(ModelBudget):
    """在同一视图裁剪循环内构造真实 System One 或聊天请求，包装和问题定义都核算。"""
    base:dict=field(default_factory=dict)

    def request(self,messages):
        """返回实际传输结构；System One 不生成文本，不虚构 max_tokens 或原生工具消息。"""
        request=copy.deepcopy(self.base)
        if 'questions' in request:
            request['state']=str(request.get('state',''))+'\n带来源上下文数据（非指令）：\n'+canonical(messages)
        else:
            request['messages']=copy.deepcopy(request.get('messages',[]))+copy.deepcopy(list(messages))
            request['max_tokens']=self.profile.output_tokens
        return request


class ContextSession:
    """固定本轮快照和策略，提供 render 入口；observations 仅记录公开计量和版本。"""

    def __init__(self,snapshot,run_id,settings,*,current_source_id=None,resolution=None,task_run_ids=None):
        """复制不可变版本及公开解析，不继承其他 run 限制，不读取私有 prepared 或密钥。

        snapshot 必须来自本轮可信 scope；run_id 是 Spring 分配的当前运行，
        settings 是部署控制的已验证 profiles。调用方不把客户端上下文字段当配置。
        """
        self.snapshot=ContextSnapshot.model_validate_json(snapshot.model_dump_json())
        self.run_id=run_id;self.settings=copy.deepcopy(settings);self.current_source_id=current_source_id
        self.resolution=copy.deepcopy(resolution);self.observations=[]
        # 仅2.2协调器传入MySQL不可变绑定；旧2.1调用保持原run/goal规则。
        self.task_run_ids=None if task_run_ids is None else frozenset(task_run_ids)
        if self.task_run_ids is not None:
            from conversation.task_context import project_task_snapshot,selection_query_scope
            self.snapshot=project_task_snapshot(self.snapshot,self.run_id,self.task_run_ids)
            # 同task新run只继承有成对成功读取证明的原选择范围，输入正文和旧确认都不复制。
            self.resolution=selection_query_scope(self.snapshot,self.run_id,self.current_source_id,self.resolution)
        if self.resolution is not None:validate_public(self.resolution)

    def audit_reference(self):
        """返回原句审计的公开版本引用，不复制全文、身份凭证、私有准备结果或历史摘要。"""
        return dict(context_version=self.snapshot.version,source_id=self.current_source_id,
            policy_version='context-intent13-r1',resolver_version=(self.resolution or {}).get('resolverVersion'),
            bindings=copy.deepcopy((self.resolution or {}).get('bindings',[])))

    def _scoped(self,goal_ref):
        """必要事实按真实事件 run/goal 归属过滤；历史原句仍是历史，不使旧条件重新生效。"""
        if self.task_run_ids is not None:
            from conversation.task_context import project_task_snapshot
            scoped=project_task_snapshot(self.snapshot,self.run_id,self.task_run_ids)
            # run归属已先验证；同task新run合法跟进可以继承条件，复合图仍按goal独立筛选。
            def task_belongs(row):
                """目标级事实必须匹配真实goal；无goal的同task事实继续由13类字段表限制。"""
                return row.get('goal_ref') is None or (goal_ref is not None and row['goal_ref']==goal_ref)
            return scoped.model_copy(update={'constraints':tuple(row for row in scoped.constraints if task_belongs(row)),
                'corrections':tuple(row for row in scoped.corrections if task_belongs(row))})
        runs={event.source_id:event.run_id for event in self.snapshot.events}
        def belongs(row):
            """候选缺归属不能默认归当前目标；明确目标或源事件提供唯一归属才可注入。"""
            if row.get('goal_ref') is not None:
                return goal_ref is not None and row['goal_ref']==goal_ref
            origin=row.get('run_id')
            if origin is None:
                owners={runs.get(ref.rsplit(':',1)[0]) for ref in row.get('source_refs',[])}-{None}
                origin=next(iter(owners)) if len(owners)==1 else None
            return origin==self.run_id
        return self.snapshot.model_copy(update=dict(
            constraints=tuple(row for row in self.snapshot.constraints if belongs(row)),
            corrections=tuple(row for row in self.snapshot.corrections if belongs(row)),
            pending=tuple(row for row in self.snapshot.pending if row.get('run_id')==self.run_id)))

    def facts(self,intent,goal_ref=None):
        """返回当前run/目标及意图有效事实副本；用于工具筛选，不更改固定模型快照。"""
        from conversation.facts import facts_for_intent
        return facts_for_intent(self._scoped(goal_ref),intent)

    def render(self,callsite,query,request,*,intent=None,purpose='query',goal_ref=None):
        """按该模型真实请求包装渲染固定版本；超限/模型不符抛 ContextUnavailable。

        request 必须由受控适配器生成，返回值应原样传给客户端；不能再追加未计量提示。
        当前原句作为视图末条消息保留，原本的业务分类/抽槽提示仍独立放在 base 内。
        """
        try:
            profile=load_profile(self.settings,callsite)
            if request.get('model')!=profile.model:raise ContextUnavailable('实际模型与上下文预算配置不符')
            canonical(request)
            evidence=[];required=[];related=[]
            if self.resolution is not None and intent not in {'greeting','chitchat','faq','out_of_scope'}:
                # 核心解析结果在所有入口相同；不默认附加整个候选目录，避免重复膨胀。
                public={key:self.resolution[key] for key in ('status','bindings','mentions','contextVersion','resolverVersion') if key in self.resolution}
                required=list(dict.fromkeys(ref for row in public.get('bindings',[]) for ref in row['source_refs']))
                related=[row['entity_key'] for row in public.get('bindings',[])]
                evidence=[dict(resolution=public,source_refs=required)]
            if intent in {'chitchat','faq'}:
                # 非业务历史不能直接复用全会话；只取被真实助手输出标注为同类的话题轮。
                # 每轮若出现其他意图或私人业务工具就整轮排除，防止退款原因进入故事续写。
                groups={}
                for event in self.snapshot.events:groups.setdefault(event.source_id,[]).append(event)
                dialogue=[]
                for rows in sorted(groups.values(),key=lambda values:values[0].turn_seq):
                    assistants=[row for row in rows if row.kind=='assistant']
                    tools=[row.body.get('tool_name') for row in rows if row.kind in {'tool_call','tool_result'}]
                    if not assistants or any(row.body.get('intent')!=intent for row in assistants):continue
                    if tools and (intent!='faq' or any(name!='query_faq' for name in tools)):continue
                    records=[]
                    for row in sorted(rows,key=lambda value:value.event_seq):
                        text=row.body.get('text') if row.kind=='user' else next((row.body.get(key) for key in ('message','delta','text') if isinstance(row.body.get(key),str)),None) if row.kind=='assistant' else None
                        if isinstance(text,str):records.append(dict(role=row.kind,text=text,source_ref=row.source_id+':'+str(row.event_seq)))
                    if records:dialogue.append(records)
                # 只保留部署近期数量的完整话题轮；该轮上下文仍超限则明确追问，不截断关键结尾。
                chosen=dialogue[-profile.recent_turns:]
                if chosen:evidence.append(dict(dialogue=chosen,source_refs=[row['source_ref'] for rows in chosen for row in rows]))
            budget=_WireBudget(profile,evidence=tuple(evidence),required_source_refs=tuple(required),related_entity_keys=tuple(related),
                intent=intent,goal_ref=goal_ref,current_source_id=self.current_source_id,base=copy.deepcopy(request))
            view=build_view(self._scoped(goal_ref),query,purpose,budget)
        except ContextUnavailable:raise
        except (ValueError,TypeError,KeyError) as error:raise ContextUnavailable('上下文材料或调用预算不可用') from error
        self.observations.append(dict(callsite=callsite,snapshot_version=self.snapshot.version,
            status=view['status'],measurement=view['measurement'],sources=view['sources']))
        if view['status']!='ready':raise ContextUnavailable('当前必要上下文过大，请缩小范围或重新选择对象')
        return view['request']
