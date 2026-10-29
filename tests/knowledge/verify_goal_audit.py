"""修正AG08开发驱动的审计关联：只读原r2请求，不重发模型、工具或业务，也不改写原失败文件。"""
import hashlib
import json
import uuid
import pymysql
from conversation.models import ConversationScope
from conversation.tasks import digest
from tests.knowledge.private_mysql import ROOT


def main():
    """用原task turn的请求号和真实session epoch重建受理前trace，再严格回读唯一审计。"""
    evidence=ROOT/'goal-live-r2.jsonl';rows=[json.loads(line) for line in evidence.read_text('utf-8').splitlines()]
    result=next(row for row in rows if row['id']=='G1')
    private=json.loads((ROOT/'mysql-private.json').read_text('utf-8'))
    connection=pymysql.connect(host='127.0.0.1',port=19336,user=private['username'],password=private['password'],
        database='fandazi_ai',autocommit=True,charset='utf8mb4',cursorclass=pymysql.cursors.DictCursor)
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT t.request_id,t.gateway_query,s.user_id,s.conversation_epoch FROM agent_task_turns t JOIN agent_sessions s ON t.session_id=s.session_id AND t.user_id=s.user_id WHERE t.session_id=%s AND t.gateway_query=%s',
                (result['session'],'退款申请需要满足哪些条件？'))
            turns=cursor.fetchall()
            if len(turns)!=1:raise RuntimeError('原请求身份不唯一')
            turn=turns[0];scope=ConversationScope(user_id=str(turn['user_id']),session_id=result['session'],epoch=turn['conversation_epoch'])
            ephemeral='input-'+digest([scope.key,turn['request_id']])[:40];trace=str(uuid.uuid5(uuid.NAMESPACE_URL,ephemeral))
            cursor.execute("SELECT trace_id,final_intent,source,template_version,context_ref_json FROM dianping_intent.intent_decision_audit WHERE trace_id=%s AND query_text=%s AND JSON_UNQUOTE(JSON_EXTRACT(context_ref_json,'$.source_id'))=%s",
                (trace,turn['gateway_query'],'source-'+ephemeral))
            audits=cursor.fetchall()
        passed=len(audits)==1 and audits[0]['final_intent']=='faq'
        record=dict(passed=passed,original_evidence_sha256=hashlib.sha256(evidence.read_bytes()).hexdigest(),
            request_id=turn['request_id'],session=result['session'],audits=audits,business_requests=0,model_requests=0,
            diagnosis='驱动错误把受理前source-input摘要与正式turn的UUID来源直接相等连接；原审计实际存在')
        with (ROOT/'goal-live-r2-audit-corrected.json').open('x',encoding='utf-8') as stream:json.dump(record,stream,ensure_ascii=False,indent=2)
        print(json.dumps(dict(passed=passed,audit_rows=len(audits),business_requests=0,model_requests=0)))
        return 0 if passed else 2
    finally:connection.close()


if __name__=='__main__':
    raise SystemExit(main())
