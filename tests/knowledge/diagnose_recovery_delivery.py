"""仅回读原失败会话的动作代次及公开对象身份；不重发已成功的模拟订单。"""
import json
from tests.knowledge.live_knowledge_recovery import Environment
from tests.knowledge.private_mysql import ROOT


def main():
    """把HTTP500后的真实写入与交付校验输入对齐，凭证字段只记录键名不记录值。"""
    folder=ROOT/'recovery-delivery-diagnosis-r1';folder.mkdir(exist_ok=False);e=Environment(folder)
    case=json.loads((ROOT/'knowledge-recovery-r2/case.json').read_text('utf-8'))
    try:
        actions=e.sql('SELECT e.tool_name,e.execution_key,e.execution_generation,t.execution_generation AS current_generation,e.result_json '
            'FROM agent_tool_executions e JOIN agent_conversation_tasks t ON t.conversation_task_id=e.conversation_task_id '
            'WHERE e.user_id=%s AND e.session_id=%s ORDER BY e.created_at,e.execution_key',(case['userId'],case['sessionId']))
        for action in actions:
            result=json.loads(action.pop('result_json'));action['result_keys']=sorted(result)
            action['public_objects']={key:result[key] for key in ['orderId','publicId','status'] if key in result}
        e.safe('actions.json',actions);e.safe('facts.json',e.facts(case))
        print(json.dumps(actions,ensure_ascii=False,default=str))
    finally:e.client.close();e.db.close()


if __name__=='__main__':main()
