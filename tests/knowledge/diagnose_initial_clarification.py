"""原目标补充请求的有限诊断重放：先查零业务/零工具，再沿同一已受理键观察规划错误。

只用于定位r3解析失败，不替代完整验收；透明观察器不得改模型返回或工具行为。
"""
import json
from tests.knowledge.live_knowledge_recovery import Environment
from tests.knowledge.private_mysql import ROOT


def main():
    """保留原请求与失败身份；仅重放一次原键，不创建新目标、不发任何交易确认。"""
    original=ROOT/'initial-stop-live-r3';folder=ROOT/'initial-stop-diagnostic-replay-r1';folder.mkdir(exist_ok=False)
    env=Environment(folder);case=json.loads((original/'case.json').read_text('utf-8'));env.user=case['userId']
    try:
        private=json.loads((original/'account-private.json').read_text('utf-8'))
        login=env.client.post(env.spring_url+'/api/auth/login',json={k:private['credentials'][k] for k in ('username','password')})
        login.raise_for_status();env.auth=login.json();env.safe('login-private.json',env.auth)
        facts=env.facts(case);env.safe('before.json',facts)
        if facts['tools'] or any(facts['counts'].values()):raise RuntimeError('原范围已有工具或写入，停止诊断重放')
        previous=json.loads((original/'clarified-private.json').read_text('utf-8'))['request']
        _,response=env.message(case,previous['text'],'original-clarified',request_id=previous['requestId'])
        env.safe('after.json',env.facts(case))
        print(json.dumps(dict(http=response.status_code,status=response.json().get('status'),role='原键诊断，非完整复验'),ensure_ascii=False))
    finally:env.client.close();env.db.close()


if __name__=='__main__':main()
