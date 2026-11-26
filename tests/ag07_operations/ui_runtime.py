"""AG07-08生产Agent测试启动器：原Provider与私有停止/激活通道，无模拟业务路由。

只在冻结隔离源码启动；默认模型发送关闭，前置完成才由受信父进程激活一次。
运行日志、作用域白名单及共享预算由本任务私有目录保存，不加载开发区.env。
"""
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit


def validate_environment(env):
    """装配前核固定源库/回环Spring及必需开关；返回唯一私有目录和模型主机集合。"""
    expected={'AG07_FIXTURE_MODE':'ag07-08-bounded-ui','DB_URL':'jdbc:mysql://127.0.0.1:13371/dianping_intent',
        'SPRING_BOOT_BASE_URL':'http://127.0.0.1:18073','AG07_OPERATIONS_ENABLED':'true',
        'AG07_ADMISSION_ENABLED':'true','CONVERSATION_SYNTHETIC_ONLY':'1'}
    if any(env.get(key)!=value for key,value in expected.items()):raise ValueError('ui_environment_boundary')
    root=Path(env.get('AG07_CONTROL_ROOT',''))
    endpoint=urlsplit(env.get('QWEN_URL',''))
    if (not root.is_absolute() or not root.is_dir() or root.is_symlink() or endpoint.scheme!='https'
            or not endpoint.hostname or endpoint.port not in (None,443) or endpoint.username or endpoint.password):
        raise ValueError('ui_environment_boundary')
    # 快模型端点来自当前生产分类器；主模型端点仅取受信环境，不读取聊天输入。
    return root,{endpoint.hostname,'ws-9h27jfsn38izuj2y.cn-beijing.maas.aliyuncs.com'}


def control(app,guard,command):
    """只读状态或单向激活；不接受数据库命令、用户文本、工具、路径或重置额度。"""
    if (not isinstance(command,dict) or set(command)!={'id','op'}
            or not isinstance(command['id'],str) or re.fullmatch('[0-9a-f]{32}',command['id']) is None
            or command['op'] not in ('status','enable_models')):
        raise ValueError('invalid_ui_command')
    engine=app.state.engine
    if command['op']=='enable_models':
        # 普通旅程不需要长期记忆；非空索引意味着存在潜在嵌入费用，必须在发送前阻塞。
        if engine is None or engine.memory.index.collection.count()!=0:
            raise ValueError('ui_model_preflight_incomplete')
        state=guard.snapshot()
        if state['enabled']:raise RuntimeError('model_phase_already_enabled')
        if state['closed'] or state['failed']:raise RuntimeError('send_guard_closed')
        require_audit_schema(engine.classifier.engine)
        guard.enable()
    return {'pid':os.getpid(),'ready':engine is not None,'sends':guard.snapshot()}


def require_audit_schema(database):
    """仅一次只读元数据查询，启用模型前核完整审计列和现行可空性；不执行迁移或补写历史。"""
    from sqlalchemy import text
    from persistence.mysql_audit_repository import _INSERT_CONTEXT_AUDIT
    # 列集合来自当前生产仓储固定SQL，不接收用户字段或运行目录外脚本。
    required={column.strip() for column in str(_INSERT_CONTEXT_AUDIT).split('(',1)[1].split(')',1)[0].split(',')}
    with database.connect() as connection:
        rows=connection.execute(text("SELECT COLUMN_NAME, IS_NULLABLE FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_SCHEMA = 'dianping_intent' "
            "AND TABLE_NAME = 'intent_decision_audit'")).all()
    columns=dict(rows)
    if not required<=columns.keys() or any(columns.get(key)!='YES' for key in ('is_composite','complexity_confidence','context_ref_json')):
        raise ValueError('ui_audit_schema_incomplete')


class BusinessFailureGuard:
    """仅包裹测试启动器的真实ASGI业务入口；健康与读取不参与付费失败判定。"""
    def __init__(self,app,guard):
        """保存下层应用与同进程预算；不创建网络客户端或后台采样线程。"""
        self.app=app
        self.guard=guard

    async def __call__(self,scope,receive,send):
        """响应原样传递；在失败状态对客户端可见之前关闭后续付费通道。"""
        targeted=scope.get('type')=='http' and scope.get('path') in {
            '/internal/v2/agent/runs','/internal/v2/agent/task-inputs/interpret'}
        async def observed_send(message):
            """只读取状态码，不保存请求内容、凭据或重复消费响应流。"""
            if targeted and message['type']=='http.response.start':
                self.guard.observe_business_http(message['status'])
            await send(message)
        try:
            await self.app(scope,receive,observed_send)
        except BaseException:
            # 下层异常若未产生响应仍须封闭费用；不吞原始异常，不自动重发。
            if targeted:
                try:self.guard.observe_business_http(500)
                except OSError:pass
            raise



def model_limit(env):
    """只接受登记的40/24/20/19/18/0上限；0用于限流取消，18用于已建单后两文本，实际启动仍须单轮授权。"""
    value=env.get('AG07_MODEL_SEND_LIMIT','40')
    if value not in ('0','18','19','20','24','40'):raise ValueError('unregistered_model_send_limit')
    return int(value)

def main():
    """只启动一个正式应用；STOP/EOF正常排空，预算与错误记录不会因结束而覆盖。"""
    import sys
    import asyncio
    import threading
    import uvicorn
    from operations.local_files import verify_private,atomic_json
    from tests.ag07_operations.ui_send_guard import install
    root,hosts=validate_environment(os.environ);verify_private(root)
    source=Path(__file__).resolve().parents[2]
    if (source/'.env').exists():raise ValueError('development_dotenv_forbidden')
    guard=install(root/'model-sends.jsonl',hosts,limit=model_limit(os.environ),enabled=False)
    capture=None
    if model_limit(os.environ) in (0,18,19,20,24):
        from tests.ag07_operations.ui_capture import ToolCapture
        capture=ToolCapture(root/'tool-exchanges.jsonl',lambda:json.loads((root/'expected-scope.json').read_text('utf-8')),failure=lambda:guard.observe_business_http(500),forbid_domain_writes=model_limit(os.environ) in (0,18))
        capture.install()
    from service import telemetry
    original_sink=telemetry.recorder.sink
    def observe(record):
        """同次模型异常关闭下一发送；仍把原记录交给原接收器，不篡改响应或业务事实。"""
        guard.observe(record)
        if original_sink is not None:original_sink(record)
    telemetry.recorder.sink=observe
    failures=[]
    try:
        from service.app import create_app
        app=create_app()
        app.add_middleware(BusinessFailureGuard,guard=guard)
        server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=18074,log_level='warning'))
        def commands():
            """有限私有stdin协议，回执独占发布；失败即请求停机，不自动重新启动。"""
            try:
                for _ in range(32):
                    line=sys.stdin.readline(4097)
                    if not line or line.strip()=='STOP':return
                    if len(line)>4096:raise ValueError('ui_control_byte_budget')
                    value=json.loads(line);result=control(app,guard,value)
                    with (root/(value['id']+'.json')).open('x',encoding='utf-8') as output:
                        json.dump({'status':'ok','result':result},output,ensure_ascii=True)
                raise ValueError('ui_control_command_budget')
            except BaseException as error:failures.append(type(error).__name__)
            finally:server.should_exit=True
        threading.Thread(target=commands,name='ag07-ui-control',daemon=True).start()
        asyncio.run(server.serve())
        if not server.started:raise RuntimeError('ui_service_not_started')
        if failures:raise RuntimeError('ui_private_control_failed')
    finally:
        if capture is not None:capture.close()
        guard.close();telemetry.recorder.sink=original_sink
        atomic_json(root/'final-sends.json',guard.snapshot())


if __name__=='__main__':main()
