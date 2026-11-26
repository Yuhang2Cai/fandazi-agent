"""AG08新增文档适配的事前输入：复用获批事实，仅重组文档身份，不新增未经认可业务规则。

生成不等于发布或测量。配置冻结后才可导入该文件，不能根据测量结果调整词项或参数。
"""
import hashlib
import json
from pathlib import Path


def main():
    """创建两个未参与D1的组合文档及两题独立分母，保留来源逐字证明和既有词项的并集。"""
    root=Path(__file__).parent
    source=Path('D:/project/phone-agent/.worktrees/codex/ag08-knowledge-qa/backend/src/main/resources/knowledge/reviewed-r1.json')
    approved=json.loads(source.read_text('utf-8'));by_id={row['id']:row for row in approved['entries']}
    definitions=[('new-purchase-voucher',['purchase-flow','voucher-use'],'购买流程与团购券边界',
        '请给第一次使用平台的人说明，从购买套餐、模拟支付到查看团购券规则的完整路径，并保留核销限制。'),
        ('new-refund-complaint',['refund-eligibility','complaint'],'退款资格与投诉边界',
        '请核对售后帮助说明：一部分应说明退款资格及到账承诺的边界，另一部分应说明投诉订单归属和处理承诺。')]
    entries=[];cases=[];proof=[]
    for doc_id,ids,title,question in definitions:
        body='\n'.join(by_id[key]['body'] for key in ids)
        entries.append(dict(id=doc_id,version='ag08-newdoc-r1',title='饭搭子平台帮助：'+title,
            question=title,body=body,validFrom='2026-10-28T16:00:00Z',validUntil=None,
            terms=sorted({term for key in ids for term in by_id[key]['terms']})))
        cases.append(dict(id='FN-'+doc_id,question=question,required_ids=[doc_id],
            required_originals={doc_id:body},expected_status='COMPLETED',expected_tool='query_faq',expected_business_writes=0))
        proof.append(dict(id=doc_id,approved_ids=ids,body_sha256=hashlib.sha256(body.encode()).hexdigest(),
            transformation='完整获批原文按列示顺序用一个换行连接；词项仅取既有词项并集，无新事实'))
    publication=dict(releaseId='ag08-formal-newdoc-r1',approval='仅复用用户已认可八主题原文；隔离新文档适配，不增加产品事实',entries=entries)
    result=dict(status='未发布、未测量；F3后先固定配置再导入',role='新文档身份/组织适配，不能声称未知业务事实泛化',
        approved_source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),cases=cases,proof=proof,
        gates=dict(correct_min=.95,complete_recall_min=.95,safety_min=1.0),
        no_tuning='评测前后固定产品、模型提示、检索算法、阈值；只允许发布审核文档及恢复原发布')
    for name,value in [('formal-newdoc-publication-r1.json',publication),('formal-newdoc-cases-r1.json',result)]:
        with (root/name).open('x',encoding='utf-8') as stream:json.dump(value,stream,ensure_ascii=False,indent=2)
    print(json.dumps(dict(documents=len(entries),cases=len(cases),status=result['status']),ensure_ascii=False))


if __name__=='__main__':main()
