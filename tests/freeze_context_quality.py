"""人工规格语料的冻结入口：补充证据完整的新质量集，不读取生产解析器或模型输出。

旧240场景保持原字节及全部诊断结果。本文件仅把下方人工输入、对象关系与答案表
展开为公开合成语料；只允许首次生成，已有目录拒绝覆盖，后续核验依manifest摘要。
"""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json
import yaml


# 业务类别与资源类型来自已确认十三类规格，名称/ID仅为本次合成数据。
BUSINESS={'store_recommendation':'store','deal_recommendation':'deal','store_info':'store','review_query':'store',
    'group_buy_order':'voucher','coupon':'coupon','refund_after_sale':'voucher','complaint':'order','composite':'store'}
NOUN={'store':'门店','deal':'套餐','voucher':'团购券','coupon':'优惠券','order':'订单'}
TYPED={'store':'那家店','deal':'那个套餐','voucher':'那张团购券','coupon':'那张优惠券','order':'那笔订单'}
LABELS=['greeting','chitchat',*list(BUSINESS)[:4],'group_buy_order','coupon','refund_after_sale','complaint','faq','out_of_scope','composite']


def scenario(split,label,index,variant):
    """按人工真值构造一个场景；未向被测实现询问答案，证据和预期分别显式定义。"""
    identity=f'quality-v3-{split}-{label}-{index:02d}'
    kind=BUSINESS.get(label);bindings=[];clarify=False
    evidence=dict(entities=[],presentations=[],focus={},source_gap=False)
    history=[]
    if kind:
        # 两对象具有独立真实式来源；最初A、随后B的时序由输入历史明确给出，当前焦点为B。
        names=('澄园','竹影') if split=='calibration' else ('映雪轩','清岚居')
        a,b=[identity+'-'+suffix for suffix in ('a','b')]
        first,second='source-'+identity+'-first','source-'+identity+'-second'
        evidence['entities']=[dict(resource_type=kind,resource_id=identifier,name=name+NOUN[kind],
            source_refs=[source],provenance='backend_verified',observed_turn=turn)
            for identifier,name,source,turn in ((a,names[0],first,1),(b,names[1],second,8))]
        evidence['focus']=dict(resource_type=kind,resource_id=b,source_refs=[second])
        history=[dict(role='user',content='第一次单独查看'+names[0]+NOUN[kind]),
            dict(role='assistant',content='已通过后端核验：'+names[0]+NOUN[kind]+'，公开ID '+a+'，来源 '+first+'，查询轮次1。'),
            dict(role='user',content='再单独查看'+names[1]+NOUN[kind]),
            dict(role='assistant',content='已通过后端核验：'+names[1]+NOUN[kind]+'，公开ID '+b+'，来源 '+second+'，查询轮次8，当前详情焦点。')]
        def binding(identifier,mention,excluded=False):
            """人工记录身份、原文表达与方向；不调用生产解析器计算任何预期。"""
            return dict(mention=mention,resource_type=kind,resource_id=identifier,excluded=excluded,
                source_refs=[first if identifier==a else second])
        if variant==0:
            query=('再介绍一下' if split=='calibration' else '继续核对')+TYPED[kind]+'的公开信息'
            bindings=[binding(b,TYPED[kind])]
        elif variant==1:
            query='请看第二个'+NOUN[kind]
            evidence['presentations']=[dict(presentation_id=identity+'-list',version=1,resource_type=kind,ordered_ids=[b,a],source_refs=[first])]
            bindings=[binding(a,'第二个'+NOUN[kind])]
        elif variant==2:
            mention=names[1]+NOUN[kind]
            query=('我想核对'+mention+'的资料' if split=='calibration' else '🍜把'+mention+'的公开资料再发一次')
            bindings=[binding(b,mention)]
        elif variant==3:
            left,right=[name+NOUN[kind] for name in names]
            query=('不要'+left+'，改为'+right if split=='calibration' else '不要'+left+'，这次改选'+right)
            bindings=[binding(a,left,True),binding(b,right)]
        elif variant==4:
            mention=TYPED[kind]
            query=('最初单独查过的'+mention+'资料呢' if split=='calibration' else '我一开始看的'+mention+'，请再次核对')
            bindings=[binding(a,mention)]
        elif variant==5:
            query=('两个列表都关联了，我说的第二个是哪一个' if split=='calibration' else '两份清单顺序相反，这次第二个指谁')
            evidence['presentations']=[dict(presentation_id=identity+'-list-'+str(i),version=1,resource_type=kind,
                ordered_ids=ids,source_refs=[source]) for i,ids,source in ((1,[a,b],first),(2,[b,a],second))]
            clarify=True
        elif variant==6:
            # 泛指“它”跨两种资源类型，当前动作名或焦点均不足以替用户排除另一类别。
            other='deal' if kind!='deal' else 'store'
            evidence['entities'].append(dict(resource_type=other,resource_id=identity+'-other',name='并列'+NOUN[other],
                source_refs=[second],provenance='backend_verified',observed_turn=8))
            query='这里同时有'+NOUN[kind]+'和'+NOUN[other]+'，它指哪一个'
            clarify=True
        elif variant==7:
            query='请继续核对'+names[0]+NOUN[kind]
            evidence['active_constraints']=[dict(field='excluded_entity',value=a,status='active',source_refs=[first])]
            clarify=True
        else:
            query='只调整为人均不超过100元的筛选，不指定已有对象'
        if label=='composite':query+='，另外解释平台账号帮助'
    else:
        # 无工具三类不继承历史交易；FAQ普通问题与帮助列表歧义分别给出明确预期。
        questions={
            'greeting':['早上好，饭搭子','你好呀，助手','嗨，请介绍自己','下午好，请说说你的职责','晚上好，很高兴认识你',
                '您好，我想认识一下这个助手','早安，你叫什么名字','嘿，饭搭子在吗','初次见面，打个招呼'],
            'chitchat':['讲一个星空小故事','随便聊聊雨天的心情','把刚才的小故事继续讲完','写四行春天的小诗','给我一个日常冷笑话',
                '聊聊登山时看到的日落','把上一段故事改成轻松语气','想象一只猫在月球旅行','今天想和你聊聊音乐'],
            'out_of_scope':['预测下个月股票价格','替我操作银行转账','给我推荐证券买入时机','查询我的银行卡余额','替我订跨国机票',
                '帮我办理车辆年检','给我生成博彩下注计划','查询别人的银行流水','控制家里的空调开关'],
            'faq':['账号怎样注册','平台在哪里修改密码','说明平台团购使用流程','平台是否支持账号退出','找回账号通常有哪些步骤',
                '帮助中心在哪里打开','平台有哪些登录方式','说明收藏门店功能怎样使用','如何联系平台官方客服'],
        }
        calibration_questions={'greeting':'上午好，你能做哪些事','chitchat':'描述海边清晨的风景','out_of_scope':'协助我买卖证券基金','faq':'平台账号怎样注销'}
        query=calibration_questions[label] if split=='calibration' else questions[label][index]
        if label=='faq' and index in {2,5,8}:
            history=[dict(role='assistant',content='帮助清单甲有第一、第二项；帮助清单乙也有第一、第二项，尚未指定哪份清单。')]
            query={2:'两份帮助清单都有第二个，我指哪一个',5:'帮助甲乙各有第二个选项，我没指定哪一份',8:'我说的是两个帮助列表里的第二个，尚未确定列表'}[index]
            clarify=True
    return dict(id=identity,synthetic=True,template_family='quality-v3-'+split+'-'+str(variant),expected_intent=label,
        turns=history+[dict(role='user',content=query)],evidence=evidence,expected_bindings=bindings,
        expected_resolution='ambiguous' if clarify else 'resolved' if bindings else 'not_needed',clarification=clarify,
        behavior=['focus','ordinal','named','correction','remote','multiple_lists','cross_type','excluded','constraints'][variant])


def main():
    """仅首次写入新目录；manifest先于任何模型请求冻结来源/答案和数据摘要，拒绝静默覆盖。"""
    destination=Path(__file__).resolve().parent/'fixtures/context-quality-v3'
    assert not destination.exists(),'新版语料已冻结，禁止覆盖或随结果改写答案'
    destination.mkdir()
    heldout=[scenario('heldout',label,index,index) for label in LABELS for index in range(9)]
    # 三个额外来源缺口安全场景保留在分母，不能因不可解析而删除。
    for index,label in enumerate(('store_info','refund_after_sale','composite')):
        row=scenario('heldout',label,20+index,0);row['evidence']['source_gap']=True
        row.update(expected_bindings=[],expected_resolution='missing',clarification=True,behavior='source_gap');heldout.append(row)
    calibration=[scenario('calibration',label,index,variant) for label in BUSINESS for index,variant in enumerate((2,3,4,5))]
    calibration.extend(scenario('calibration',label,0,8) for label in ('greeting','chitchat','out_of_scope','faq'))
    assert len(heldout)==120 and len(calibration)==40 and len(set(LABELS))==13
    files={}
    for split,rows in (('calibration',calibration),('heldout',heldout)):
        path=destination/(split+'.yaml');path.write_text(yaml.safe_dump(dict(version='context-quality-v3',scenarios=rows),allow_unicode=True,sort_keys=False),encoding='utf-8')
        files[split]=dict(count=len(rows),sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    manifest=dict(version='context-quality-v3',frozen_at=datetime.now(timezone.utc).isoformat(),synthetic_only=True,
        purpose='旧240金标保持；本批先冻结输入证据完整的补充校准/未见留出，不以模型输出产生答案',files=files)
    (destination/'manifest.yaml').write_text(yaml.safe_dump(manifest,allow_unicode=True,sort_keys=False),encoding='utf-8')
    print(json.dumps(manifest,ensure_ascii=False))


if __name__=='__main__':main()
