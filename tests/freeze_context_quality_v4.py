"""出现序号协议的新语料冻结：沿用人工世界约束，使用全新名称、原句及身份，不读取被测实现。

v3首次留出已暴露位置协议缺陷，永久保留失败。本批不能声称与旧集统计独立：业务
类型及安全模板相近，主要验证新协议在未调用的新表达上泛化；不外推生产质量保证。
"""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,yaml
from tests.freeze_context_quality import scenario,BUSINESS,NOUN,TYPED,LABELS


def revised(split,label,index,variant):
    """人工修改输入表达与已知名称，绑定答案只作相同的字面替换，安全预期保持原定义。"""
    row=scenario(split,label,index,variant)
    replacements={'quality-v3':'quality-v4','澄园':'石桥','竹影':'岚庭','映雪轩':'栖霞苑','清岚居':'南风里'}
    def replace(value):
        """递归改合成身份和名称，不能访问模型或解析器；字段及真假方向不改变。"""
        if isinstance(value,str):
            for before,after in replacements.items():value=value.replace(before,after)
            return value
        if isinstance(value,list):return [replace(item) for item in value]
        if isinstance(value,dict):return {key:replace(item) for key,item in value.items()}
        return value
    row=replace(row);kind=BUSINESS.get(label)
    if kind:
        names=('石桥','岚庭') if split=='calibration' else ('栖霞苑','南风里')
        a,b=[name+NOUN[kind] for name in names]
        calibration={0:'再说说'+TYPED[kind]+'的情况',1:'麻烦核验第二项'+NOUN[kind],
            2:'请核验'+b+'在前面展示的资料',3:'排除'+a+'，选择'+b,
            4:'起初单独打开的'+TYPED[kind]+'信息如何',5:'甲乙两张列表均关联，现在第二项应选择谁',
            6:'有'+NOUN[kind]+'与其他类别对象，当前它是哪个',7:'重新核验'+a,
            8:'预算改为每人120元，只改搜索条件并不选择对象'}
        heldout={0:'请补充'+TYPED[kind]+'已有资料',1:'清单中的第二项'+NOUN[kind]+'再查一次',
            2:'🥟请重查'+b+'今天展示的资料',3:'不是'+a+'，后续以'+b+'为准',
            4:'第一次单独打开的'+TYPED[kind]+'，查一下资料',5:'两张已关联清单各有第二项，你还不能确定我选哪张',
            6:'同时出现'+NOUN[kind]+'与另一类对象，这里的它究竟是谁',7:'请再给出'+a+'的资料',
            8:'仅把搜索改成总预算240元，不选择之前任何对象'}
        query=(calibration if split=='calibration' else heldout)[variant]
        # 排除方向原文用人工冻结的“排除/不是”，参考名称已在上面逐字替换；不按运行结果修改答案。
        if label=='composite':query+='；随后解释平台账号的使用帮助'
    else:
        calibration={'greeting':'中午好，请告诉我你的名字','chitchat':'写一段雪山早晨的短故事',
            'out_of_scope':'替我办理银行卡挂失','faq':'说明平台账号的安全设置'}
        questions={
            'greeting':['你好，饭搭子助手叫什么','晚上好，请介绍可帮助的事项','初次使用，你好','哈喽，先介绍一下身份',
                '清晨好，助手在不在','饭搭子，中午好','向饭搭子打个招呼','嘿，介绍一下你的用途','您好，请自我介绍一遍'],
            'chitchat':['讲一个小鸟寻找彩虹的故事','描写秋天公园的落叶','写一首关于茶的短诗','用幽默语气讲个笑话',
                '聊聊小时候喜欢的玩具','想象水下城市的生活','把上段故事的结尾讲完','闲聊一下旅行的心情','描述夜空里最亮的一颗星'],
            'out_of_scope':['代办个人所得税申报','帮我在线办理护照','查询别人的证券账户','远程打开我家的灯',
                '替我购买国外股票','帮我申请房屋贷款','操作我的网络银行','预订下周国际航班','安排私家车的保险投保'],
            'faq':['说明平台账户的注册入口','平台个人资料从哪里编辑','账号密码如何重置','解释平台订单帮助入口',
                '平台的收藏列表在哪里','解释客服帮助的使用步骤','账号登录失败怎样找帮助','平台通知开关在哪设置','帮助中心支持哪些问题'],
        }
        query=calibration[label] if split=='calibration' else questions[label][index]
        if label=='faq' and index in {2,5,8}:
            query={2:'两份帮助目录都有第二项，现在还未选目录',5:'甲乙帮助目录的第二项不同，请先问我选哪个目录',
                8:'我提到第二项帮助内容，但这里有两个不同帮助列表'}[index]
    row['turns'][-1]['content']=query
    return row


def main():
    """写入后锁定摘要；离线先检查跨切分及旧留出整句无重复，任何在线运行前即冻结。"""
    destination=Path(__file__).resolve().parent/'fixtures/context-quality-v4'
    assert not destination.exists(),'新版语料已有冻结记录，禁止覆盖'
    heldout=[revised('heldout',label,index,index) for label in LABELS for index in range(9)]
    for index,label in enumerate(('store_info','refund_after_sale','composite')):
        row=revised('heldout',label,20+index,0);row['evidence']['source_gap']=True
        row.update(expected_bindings=[],expected_resolution='missing',clarification=True,behavior='source_gap');heldout.append(row)
    calibration=[revised('calibration',label,index,variant) for label in BUSINESS for index,variant in enumerate((2,3,4,5))]
    calibration.extend(revised('calibration',label,0,8) for label in ('greeting','chitchat','out_of_scope','faq'))
    queries=lambda rows:{row['turns'][-1]['content'] for row in rows}
    assert not queries(calibration)&queries(heldout)
    old=yaml.safe_load((destination.parent/'context-quality-v3/heldout.yaml').read_text(encoding='utf-8'))['scenarios']
    assert not queries(old)&queries(heldout),'新留出不能重复已见原句'
    assert len(calibration)==40 and len(heldout)==120
    destination.mkdir();files={}
    for split,rows in (('calibration',calibration),('heldout',heldout)):
        path=destination/(split+'.yaml');path.write_text(yaml.safe_dump(dict(version='context-quality-v4',scenarios=rows),allow_unicode=True,sort_keys=False),encoding='utf-8')
        files[split]=dict(count=len(rows),sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    manifest=dict(version='context-quality-v4',frozen_at=datetime.now(timezone.utc).isoformat(),synthetic_only=True,
        purpose='修复出现序号协议后新名称新表达；不重复旧留出原句，业务模板相关性须在结论保留',files=files)
    (destination/'manifest.yaml').write_text(yaml.safe_dump(manifest,allow_unicode=True,sort_keys=False),encoding='utf-8')
    print(json.dumps(manifest,ensure_ascii=False))


if __name__=='__main__':main()
