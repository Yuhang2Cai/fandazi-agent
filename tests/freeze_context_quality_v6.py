"""在线传输失败后预先冻结的新一轮合成语料；不读取被测解析器，不复用已见留出原句。

v5首次留出有一次传输断开，在线观测不完整，不能发布。v6在再次调用前固定新
原句与身份，保留v5全部结果；仍与历史模板相关，不声称生产独立质量。
"""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,yaml
from tests.freeze_context_quality_v5 import revised as previous
from tests.freeze_context_quality import BUSINESS,NOUN,TYPED,LABELS


def revised(split,label,index,variant):
    """固定新身份、名称与原句；答案仅做相同字面映射，不依据实现或模型输出修改。"""
    replacements={'quality-v5':'quality-v6','霁川':'禾岸','松湾':'溪桐','晨汀轩':'云泊居','望溪里':'青澜坊'}
    def replace(value):
        """递归映射受控合成世界的身份和名称，保留原始真假方向及能力缺口预期。"""
        if isinstance(value,str):
            for before,after in replacements.items():value=value.replace(before,after)
            return value
        if isinstance(value,list):return [replace(item) for item in value]
        if isinstance(value,dict):return {key:replace(item) for key,item in value.items()}
        return value
    row=replace(previous(split,label,index,variant));kind=BUSINESS.get(label)
    if kind:
        names=('禾岸','溪桐') if split=='calibration' else ('云泊居','青澜坊')
        a,b=[name+NOUN[kind] for name in names]
        calibration={0:'把'+TYPED[kind]+'可核验的资料列一下',1:'我要核对当前清单的第2项'+NOUN[kind],
            2:'请重新读取'+b+'的公开资料',3:'不要'+a+'，请用'+b+'替换选择',
            4:'最初单独查询的'+TYPED[kind]+'，把信息列出',5:'两份已关联列表的第二项不同，我还没说选哪份',
            6:NOUN[kind]+'与另一类别都在这里，它究竟指哪个',7:'再次核对'+a+'的公开资料',
            8:'仅调整检索为人均130元，不指定已有对象'}
        heldout={0:'请将'+TYPED[kind]+'的已知资料再列一次',1:'麻烦重新读取本次关联清单第2项'+NOUN[kind],
            2:'🧭给我'+b+'的那份公开资料',3:'别选'+a+'，改用'+b,
            4:'一开始单独查过的'+TYPED[kind]+'是哪一个，请取回资料',5:'列表甲和乙都关联了第二项，需要我先选哪份列表',
            6:NOUN[kind]+'和另一类资源都出现过，现在它指向谁',7:'请再核验'+a+'的信息',
            8:'搜索条件换成总预算260元，暂时不选任何历史对象'}
        query=(calibration if split=='calibration' else heldout)[variant]
        if label=='composite':query+='；另外解释平台收藏功能的帮助'
    else:
        calibration={'greeting':'请简单说说饭搭子助手是谁','chitchat':'描写清晨海岸边的小灯塔',
            'out_of_scope':'代我办理公司工商变更','faq':'平台账号安全保护在哪里查看'}
        questions={
            'greeting':['早安，请用一句话说明助手身份','饭搭子助手，向新用户介绍自己','午后好，先说一下你是谁',
                '请给初次见面的用户打个招呼','嗨，说明你的助手身份吧','您好，简述饭搭子的用途',
                '晚上见面，问候一下新用户','嘿，先告诉我你是什么助手','饭搭子助手，请做一次简短自介'],
            'chitchat':['讲述小熊在春天找到蜂蜜的故事','描写冬日海港的一次日出','为雨后的森林写三句散文',
                '想象月球图书馆里的日常','说一个有关小猫学游泳的童话','聊聊让人放松的周末爱好',
                '续写刚才海边小灯塔的故事','写一段轻松的星际旅行幻想','描写窗边的一杯热可可'],
            'out_of_scope':['替我提交商标注册申请','操控办公室的打印机设备','代办车辆年检手续',
                '帮我操作其他人的银行转账','直接办理海外学校入学手续','修改我的证券账户持仓',
                '代我申请移民签证','替我签署房屋买卖合同','为公司开通电信宽带'],
            'faq':['平台登录密码的保护规则是什么','解释账号注销帮助从哪里进入','平台如何找到收藏功能的帮助',
                '说明订单帮助里的常见问题入口','个人头像设置的帮助在哪里','介绍平台客服反馈的帮助入口',
                '平台账号异常登录怎样寻求帮助','说明通知设置帮助的位置','账号绑定手机的帮助怎样打开']}
        query=calibration[label] if split=='calibration' else questions[label][index%9]
        if label=='faq' and index in {2,5,8}:
            query={2:'两个帮助清单的第二项不同，尚未指定用哪份',5:'帮助列表甲乙均已关联，第二项仍需先选列表',
                8:'两张帮助清单都可选，现在说第二项还不明确'}[index]
    # 新原句在模型调用前统一冻结，不依赖任何历史模型输出。
    row['turns'][-1]['content']=('本轮请处理：' if split=='calibration' else '这次请核验以下要求：')+query;return row


def main():
    """任何在线调用前固定40校准/120留出及摘要；跨切分和全部旧留出原句不得重复。"""
    destination=Path(__file__).resolve().parent/'fixtures/context-quality-v6'
    assert not destination.exists(),'新语料已经冻结，禁止覆盖'
    heldout=[revised('heldout',label,index,index) for label in LABELS for index in range(9)]
    for index,label in enumerate(('store_info','refund_after_sale','composite')):
        row=revised('heldout',label,20+index,0);row['evidence']['source_gap']=True
        row.update(expected_bindings=[],expected_resolution='missing',clarification=True,behavior='source_gap');heldout.append(row)
    calibration=[revised('calibration',label,index,variant) for label in BUSINESS for index,variant in enumerate((2,3,4,5))]
    calibration.extend(revised('calibration',label,0,8) for label in ('greeting','chitchat','out_of_scope','faq'))
    queries=lambda rows:{row['turns'][-1]['content'] for row in rows}
    assert not queries(calibration)&queries(heldout)
    for old in destination.parent.glob('context-*/heldout.yaml'):
        rows=yaml.safe_load(old.read_text(encoding='utf-8'))['scenarios']
        assert not queries(rows)&queries(heldout),f'新留出与已见原句重复：{old.parent.name}'
    assert len(calibration)==40 and len(heldout)==120
    destination.mkdir();files={}
    for split,rows in (('calibration',calibration),('heldout',heldout)):
        path=destination/(split+'.yaml');path.write_text(yaml.safe_dump(dict(version='context-quality-v6',scenarios=rows),allow_unicode=True,sort_keys=False),encoding='utf-8')
        files[split]=dict(count=len(rows),sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    manifest=dict(version='context-quality-v6',frozen_at=datetime.now(timezone.utc).isoformat(),synthetic_only=True,
        purpose='v5传输失败后新一轮冻结；保留历史失败且不外推生产98%保证',files=files)
    (destination/'manifest.yaml').write_text(yaml.safe_dump(manifest,allow_unicode=True,sort_keys=False),encoding='utf-8')
    print(json.dumps(manifest,ensure_ascii=False))


if __name__=='__main__':main()
