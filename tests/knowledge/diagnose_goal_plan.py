"""离线复放合成规划原文；逐层保存解析/契约结果，不重新调用模型或改动原证据。"""
import hashlib
import json
from dag.planner import DAGPlanner
from service.contracts import Contracts
from tests.knowledge.private_mysql import ROOT


def main():
    """核验原始目标目的及参数字段，保留所有失败层；不修正输入来伪造成功。"""
    original=ROOT/'goal-observer-r1/responses/52238903eb5646949f494834e7821ba7.json'
    record=json.loads(original.read_text('utf-8'))
    planner=DAGPlanner(None)
    payload=planner._parse_response(record['content'])
    results={}
    for name,action in [('tasks',lambda:planner._parse_tasks(payload['tasks'])),
                        ('goals',lambda:planner._parse_goals(payload['goals'],context_enabled=True))]:
        try:
            action();results[name]={'passed':True}
        except Exception as error:
            results[name]=dict(passed=False,type=type(error).__name__,code=getattr(error,'code',None),message=str(error))
    # 工具参数名属于已有权威Schema；只记录已声明字段与实际差集，不把错误参数改名后继续执行。
    faq=Contracts().by_name['query_faq']
    results['faq_contract']=faq
    output=dict(original_sha256=hashlib.sha256(original.read_bytes()).hexdigest(),results=results,
                model_requests=0,business_requests=0)
    with (ROOT/'goal-live-r3-offline-diagnosis.json').open('x',encoding='utf-8') as stream:
        json.dump(output,stream,ensure_ascii=False,indent=2)
    print(json.dumps(output,ensure_ascii=False))


if __name__=='__main__':main()
