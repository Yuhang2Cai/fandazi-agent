"""AG08客户端验收辅助：真实注册合成账号，限定5582设备并保存脱敏Maestro结果。

仅使用本任务19380服务；敏感输入及Maestro原始产物留在忽略目录，不输出凭据。
本模块不创建模拟器、不清除应用状态，也不修改共享网络或业务表。
"""
import json
import os
from pathlib import Path
import subprocess
import uuid

from tests.knowledge.live_knowledge_recovery import Environment
from tests.knowledge.private_mysql import ROOT


def prepare():
    """通过公开注册接口创建独立UI账号；注册失败保留响应，禁止覆盖或重复开户。"""
    folder = ROOT / 'ui-account-r1'
    folder.mkdir(exist_ok=False)
    environment = Environment(folder)
    try:
        suffix = uuid.uuid4().hex[:16]
        credentials = dict(username='ag08ui' + suffix,
                           email='ag08ui' + suffix + '@example.invalid',
                           password='Ag08!' + uuid.uuid4().hex)
        # 请求和原响应只写私有文件；身份必须由真实注册后数据库唯一用户名确认。
        response = environment.client.post(environment.spring_url + '/api/auth/register', json=credentials)
        environment.safe('account-private.json', dict(credentials=credentials, http=response.status_code,
                                                     response=response.json()))
        response.raise_for_status()
        user = environment.sql('SELECT id FROM app_users WHERE username=%s', (credentials['username'],))[0]['id']
        environment.safe('identity.json', dict(user_id=user, purpose='AG08客户端真实问答验收', http=response.status_code))
        print(json.dumps(dict(user_id=user, http=response.status_code)))
    finally:
        environment.client.close()
        environment.db.close()


def run(template, attempt):
    """运行一个已检查选择器的本地流程；凭据通过私有YAML注入，安全日志替换其原值。"""
    if not attempt.replace('-', '').isalnum():
        raise ValueError('验收轮次必须是字母数字和连字符')
    folder = ROOT / ('ui-' + attempt)
    folder.mkdir(exist_ok=False)
    credentials = json.loads((ROOT / 'ui-account-r1/account-private.json').read_text('utf-8'))['credentials']
    source = Path(template).read_text('utf-8-sig')
    # 模板不能自行注入其它设备或清除数据；本次只追加两个登录变量，不更改操作序列。
    if 'clearState: true' in source or not source.startswith('appId: com.fandazi.app\n'):
        raise ValueError('流程必须针对已有应用且不清空数据')
    source = source.replace('---', 'env:\n  UI_USER: ' + json.dumps(credentials['username']) +
                            '\n  UI_PASSWORD: ' + json.dumps(credentials['password']) + '\n---', 1)
    flow = folder / 'flow-private.yaml'
    flow.write_text(source, 'utf-8')
    environment = dict(os.environ, JAVA_HOME='C:/Users/caid0/.jdks/ms-17.0.17')
    command = ['C:/Users/caid0/.local/maestro/bin/maestro.bat', '--device', 'emulator-5582',
               'test', '--test-output-dir', str(folder / 'artifacts-private'), str(flow)]
    # 原始产物可能记录输入文本，因此整个目录标为私有；公开摘要仅保留步骤状态。
    with (folder / 'run-private.log').open('xb') as output:
        # 八主题完整展开包含真实滚动和截图，给驱动有限的十五分钟；不把驱动耗时算作模型延迟。
        result = subprocess.run(command, env=environment, stdout=output, stderr=subprocess.STDOUT, timeout=900)
    raw = (folder / 'run-private.log').read_bytes()
    # Windows旧Java控制台可能使用系统中文编码；原始字节不变，禁止替换解码丢失中文断言。
    try:
        text = raw.decode('utf-8')
    except UnicodeDecodeError:
        text = raw.decode('gb18030')
    for value in credentials.values():
        text = text.replace(value, '[合成账号输入已脱敏]')
    (folder / 'run.log').write_text(text, 'utf-8')
    (folder / 'exit.json').write_text(json.dumps(dict(exit_code=result.returncode, device='emulator-5582')), 'utf-8')
    print(text[-2500:])
    return result.returncode


def readback():
    """逐对象核对实际UI会话、FAQ原文、交付许可和历史重新交付；不发起新的模型或交易请求。"""
    folder = ROOT / 'ui-chat-readback-r1'
    folder.mkdir(exist_ok=False)
    environment = Environment(folder)
    try:
        account = json.loads((ROOT / 'ui-account-r1/account-private.json').read_text('utf-8'))
        case = json.loads((ROOT / 'ui-account-r1/case.json').read_text('utf-8'))
        environment.auth = account['response']; environment.user = case['userId']
        before = environment.facts(case)
        messages = environment.sql('SELECT role,content,run_id FROM agent_messages WHERE user_id=%s AND session_id=%s ORDER BY id',
                                   (case['userId'], case['sessionId']))
        rows = environment.sql("SELECT result_json FROM agent_tool_executions WHERE user_id=%s AND session_id=%s AND tool_name='query_faq'",
                               (case['userId'], case['sessionId']))
        faqs = [item for row in rows for item in json.loads(row['result_json']).get('faqs', [])]
        # 金标仍来自获批目录，不能把工具返回作为唯一自证；旧错误问候保留在历史中。
        approved = {row['id']: row['answer'] for row in json.loads(Path(__file__).with_name('audited-catalog-r1.json').read_text('utf-8'))['rows']}
        assistants = [row['content'] for row in messages if row['role'] == 'assistant']
        environment.safe('messages.json', messages)
        environment.save('greeting-fixed', any(text == '你好，我是饭搭子助手。' for text in assistants))
        environment.save('knowledge-complete', bool(faqs) and 'refund-eligibility' in {row['id'] for row in faqs}
                         and all(approved[row['id']] in row['answer'] and '版本：20261029-r1' in row['answer']
                                 and any(row['answer'] in text for text in assistants) for row in faqs)
                         and bool(before['permits']) and not any(before['counts'].values()), facts=before)
        history = environment.client.get(environment.spring_url + '/api/agent/sessions/' + case['sessionId'] + '/history',
                                         headers=environment.headers(environment.user))
        environment.safe('history-private.json', dict(http=history.status_code, response=history.json()))
        def strings(value):
            """只递归读取真实JSON字符串，避免转义换行造成错误的正文不匹配。"""
            if isinstance(value, str): return [value]
            if isinstance(value, dict): return [text for item in value.values() for text in strings(item)]
            if isinstance(value, list): return [text for item in value for text in strings(item)]
            return []
        after = environment.facts(case)
        environment.save('history-reauthorized', history.status_code == 200
                         and all(any(row['answer'] in text for text in strings(history.json())) for row in faqs)
                         and len(after['permits']) > len(before['permits'])
                         and before['tools'] == after['tools'] and before['counts'] == after['counts'], facts=after)
        environment.safe('summary.json', dict(passed=len(environment.rows), steps=environment.rows))
    finally:
        environment.client.close(); environment.db.close()


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='AG08私有UI验收辅助，不创建或清空设备')
    parser.add_argument('action', choices=['prepare', 'run', 'readback'])
    parser.add_argument('--template')
    parser.add_argument('--attempt')
    args = parser.parse_args()
    if args.action == 'prepare':
        prepare()
    elif args.action == 'readback':
        readback()
    else:
        raise SystemExit(run(args.template, args.attempt))
