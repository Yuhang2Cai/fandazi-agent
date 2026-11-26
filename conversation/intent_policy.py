"""十三类目的/阶段/目标工具门控：执行前取配置允许集，来源与确认缺失即停止。

依赖权威十七工具契约，不替代原 JSON Schema、Spring 归属/资格/凭证消费和业务幂等。
本模块不识别意图或从关键词生成目的；输入目的必须来自受控结构化解释/既有确认状态。
"""
from pathlib import Path
import copy
import yaml
from intent.models import INTENT_NAMES
from service.contracts import Contracts


# 默认路径仅部署代码可控制，客户端请求不能修改规则版本或放行集合。
DEFAULT_PATH=Path(__file__).resolve().parents[1]/'config/conversation_intent_policy.yaml'
# 类内目的枚举固定，不能把退款准备塞到优惠券类再借全局工具白名单越权。
PURPOSES={'greeting':{'chat'},'chitchat':{'chat'},'out_of_scope':{'unsupported'},'faq':{'explain'},'composite':set(),
    'store_recommendation':{'query'},'deal_recommendation':{'query'},'store_info':{'query'},'review_query':{'query','unsupported'},
    'coupon':{'query','unsupported'},'group_buy_order':{'query','purchase','pay','unsupported'},
    'refund_after_sale':{'query','prepare_refund','apply_refund','unsupported'},
    'complaint':{'query','prepare_complaint','submit_complaint','unsupported'}}
# 实际状态机等待字段与初始/确认阶段，未知阶段不能因为读取工具无额外阶段表而放行。
PHASES=frozenset({'initial','confirmation','storeId','dealId','orderId','voucherId','quantity','cityCode','query',
    'operation','reason','subject','description','goal_clarification'})
# 参数中的公开 ID 与对象类型对应；报价身份另由真实准备输出和原确认凭证链核验。
OBJECT_FIELDS={'storeId':'store','dealId':'deal','orderId':'order','voucherId':'voucher','couponId':'coupon'}
# 副作用归属是加载器的硬边界；YAML可收紧允许集，不能把另一业务的合法工具移入本类。
SIDE_EFFECT_PURPOSES={('group_buy_order','purchase'):{'create_purchase_quote','create_group_buy_order'},
    ('group_buy_order','pay'):{'pay_mock_order'},('refund_after_sale','prepare_refund'):{'prepare_refund'},
    ('refund_after_sale','apply_refund'):{'request_refund'},('complaint','prepare_complaint'):{'prepare_complaint'},
    ('complaint','submit_complaint'):{'submit_complaint'}}


class IntentPolicy:
    """加载后持有受控规则副本，evaluate 返回 allow/clarify/unsupported/deny 稳定结果。"""

    def __init__(self,rules,tools,tool_phases):
        """保存已验证配置；只由 load 构建，不能把模型输出直接当策略。"""
        self.rules=copy.deepcopy(rules);self.tools=copy.deepcopy(tools);self.tool_phases=copy.deepcopy(tool_phases)

    @classmethod
    def load(cls,path=None):
        """启动核验完整标签、目的、工具风险与阶段；非法配置抛 ValueError，不回退全允许。"""
        raw=yaml.safe_load(Path(path or DEFAULT_PATH).read_text(encoding='utf-8'))
        tools=Contracts().by_name
        if not isinstance(raw,dict) or set(raw)!={'version','intents','tool_phases'} or raw['version']!='context-intent13-r1':
            raise ValueError('工具策略版本或结构无效')
        rules=raw['intents']
        if not isinstance(rules,dict) or set(rules)!=set(INTENT_NAMES) or len(tools)!=17:raise ValueError('工具策略目录不完整')
        for intent,row in rules.items():
            if not isinstance(row,dict) or set(row)-{'purposes','conditional_tools'} or 'purposes' not in row:raise ValueError('类内规则结构无效')
            purposes=row['purposes']
            if not isinstance(purposes,dict) or set(purposes)!=PURPOSES[intent]:raise ValueError('类内目的目录无效')
            for purpose,names in purposes.items():
                if not isinstance(names,list) or any(not isinstance(name,str) or name not in tools for name in names) or len(set(names))!=len(names):
                    raise ValueError('工具允许集无效')
                if purpose in {'query','chat','explain','unsupported'} and any(tools[name]['risk']!='READ_ONLY' for name in names):
                    raise ValueError('只读目的包含副作用工具')
                if purpose in {'chat','unsupported'} and names:raise ValueError('无工具目的不允许业务工具')
                if any(tools[name]['risk']!='READ_ONLY' and name not in SIDE_EFFECT_PURPOSES.get((intent,purpose),set()) for name in names):
                    raise ValueError('副作用工具不属于当前业务目的')
            conditionals=row.get('conditional_tools',{})
            if not isinstance(conditionals,dict) or any(name not in {tool for names in purposes.values() for tool in names}
                    or condition!='specified_deal_condition' for name,condition in conditionals.items()):raise ValueError('条件工具配置无效')
        phases=raw['tool_phases'];mutating={name for name,tool in tools.items() if tool['risk']!='READ_ONLY'}
        if not isinstance(phases,dict) or set(phases)!=mutating:raise ValueError('副作用工具阶段配置不完整')
        for name,values in phases.items():
            if not isinstance(values,list) or not values or any(value not in PHASES for value in values) or len(set(values))!=len(values):
                raise ValueError('工具阶段无效')
            if tools[name]['risk']=='WRITE' and values!=['confirmation']:raise ValueError('写入必须处于确认阶段')
        return cls(rules,tools,phases)

    def evaluate(self,intent,purpose,phase,tool,*,goal=None,payload=None,objects=(),conditions=(),confirmed=False,
                 action_version=1,confirmed_version=None):
        """核验一次实际调用；不修改参数、不签授权、不执行工具。

        composite 必须提供节点对应 goal 的 goal_id/intent/purpose；对象证明按该目标
        匹配。user_explicit 只允许读取查证，准备/写入要求 backend_verified。确认还须
        同动作版本，最终凭证真实性仍由 Spring 原接口校验，allow 不是执行成功。
        """
        def result(verdict,reason):
            """统一稳定原因码，避免在错误中回显私人对象或原文。"""
            return dict(verdict=verdict,reason=reason)
        # 输入校验：未知工具/阶段/标签不采用宽泛默认；复合入口不拥有任意工具权限。
        if tool not in self.tools or intent not in self.rules or phase not in PHASES:return result('deny','unknown_catalog_or_phase')
        goal_id=None
        if intent=='composite':
            if not isinstance(goal,dict) or not isinstance(goal.get('goal_id'),str) or not goal['goal_id']:return result('deny','goal_required')
            goal_id=goal['goal_id'];intent=goal.get('intent');purpose=goal.get('purpose')
            if intent not in self.rules or intent in {'composite','greeting','chitchat','out_of_scope'}:return result('deny','invalid_goal_intent')
        row=self.rules[intent]
        if purpose is None:return result('clarify','purpose_required')
        if purpose not in row['purposes']:return result('deny','purpose_not_allowed')
        if purpose=='unsupported':return result('unsupported','capability_gap')
        if tool not in row['purposes'][purpose]:return result('deny','tool_not_allowed_for_purpose')
        risk=self.tools[tool]['risk']
        if tool in self.tool_phases and phase not in self.tool_phases[tool]:return result('deny','tool_not_allowed_in_phase')
        condition=row.get('conditional_tools',{}).get(tool)
        if condition and condition not in conditions:return result('clarify','tool_condition_required')
        # 对象来源：新明确 ID 可用于只读查证，不能直接当作已核验准备对象或跨目标凭据。
        payload=payload or {}
        for field,resource_type in OBJECT_FIELDS.items():
            if field not in payload:continue
            matching=[item for item in objects if item.get('resource_type')==resource_type and item.get('resource_id')==payload[field]
                and item.get('source_refs') and item.get('goal_ref')==goal_id]
            # 后端套餐归属只证明关联身份可只读查证，不把它提升为另一对象的完整详情/资格。
            valid=any(item.get('provenance')=='backend_verified' or risk=='READ_ONLY' and item.get('provenance') in {'user_explicit','backend_relation'} for item in matching)
            if not valid:return result('clarify','object_source_required')
        # 缺必需参数仍由原 schema 拒绝，策略不能代替它；四种写动作额外检查本轮确认版本。
        if risk=='WRITE':
            versions_valid=type(action_version) is int and action_version>0 and type(confirmed_version) is int and action_version==confirmed_version
            if confirmed is not True or not versions_valid or not isinstance(payload.get('confirmationGrantId'),str) or not payload['confirmationGrantId']:
                return result('clarify','current_confirmation_required')
        return result('allow','validated_intent_purpose_phase_sources')
