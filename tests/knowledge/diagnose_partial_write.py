"""只读部分写恢复首败：提取原运行错误和阶段，不输出完整准备、确认或模型私有请求。"""
import json
from tests.knowledge.private_mysql import ROOT
from tests.knowledge.live_knowledge_recovery import Environment


def main(attempt='r1'):
    """按原账号/session唯一回读检查点；不调用模型、不重发业务、不修改数据库。"""
    if attempt not in {'r1','r3','r4'}:raise ValueError('未登记诊断轮次')
    folder=ROOT/('partial-write-diagnosis-'+attempt);folder.mkdir(exist_ok=False);e=Environment(folder)
    case=json.loads((ROOT/('partial-write-recovery-'+attempt)/'case.json').read_text('utf-8'))
    try:
        rows=e.sql('SELECT run_id,snapshot FROM agent_service_runs WHERE user_id=%s AND session_id=%s',(case['userId'],case['sessionId']),agent=True)
        safe=[]
        for row in rows:
            state=json.loads(row['snapshot'])
            # 原检查点单独保存忽略的私有文件，安全摘要只取代码定义状态和错误，不展开授权及输入。
            e.safe(row['run_id']+'-private.json',state)
            safe.append(dict(run_id=row['run_id'],keys=sorted(state),state={key:state.get(key) for key in
                ['status','phase','intent','failure','error','errorCode','lastError','plannerError','plannerFeedback']},
                has_plan=bool(state.get('plan')),completed_nodes=sorted(state.get('completedTasks',{}))))
        e.safe('checkpoint-summary.json',safe)
        stops=e.sql('SELECT conversation_task_id,task_kind,stop_kind,pending_payment_order_id,execution_generation FROM agent_conversation_tasks WHERE user_id=%s AND session_id=%s',(case['userId'],case['sessionId']))
        e.safe('payment-stop.json',stops)
        print(json.dumps(dict(checkpoints=safe,stops=stops),ensure_ascii=False))
    finally:e.client.close();e.db.close()


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='只读原失败范围，不重发业务')
    parser.add_argument('--attempt',default='r1')
    main(parser.parse_args().attempt)
