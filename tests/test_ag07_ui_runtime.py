"""08生产装配私有入口的离线守卫：不构造真实Provider，不访问数据库或模型。"""
from types import SimpleNamespace
from pathlib import Path
import pytest


def api():
    """先用指定接口断言证明实现缺失，不能把依赖错误视为守卫通过。"""
    assert Path('tests/ag07_operations/ui_runtime.py').exists(), '缺少08生产装配守卫'
    from tests.ag07_operations import ui_runtime
    return ui_runtime


def app(count=0,ready=True):
    """只提供控制逻辑需要的只读状态；真实Provider由后续冻结服务核验。"""
    from contextlib import contextmanager
    class Database:
        """完整审计结构只为控制成功分支；生产数据库存在性必须以后续真实元数据核查证明。"""
        @contextmanager
        def connect(self):
            yield self
        def execute(self,statement):
            fields='trace_id query_text final_intent confidence scores_json source fallback_reason template_version confidence_threshold margin_threshold latency_ms error_message is_composite complexity_confidence rule_version normalized_query cleaning_events_json lossy_cleanup execution_mode context_ref_json'
            return SimpleNamespace(all=lambda:[(key,'YES') for key in fields.split()])
    engine=SimpleNamespace(memory=SimpleNamespace(index=SimpleNamespace(collection=SimpleNamespace(count=lambda:count))),
                           classifier=SimpleNamespace(engine=Database()))
    return SimpleNamespace(state=SimpleNamespace(engine=engine if ready else None))


@pytest.mark.parametrize('ready,count',[(False,0),(True,1)])
def test_activation_requires_real_ready_empty_memory(tmp_path,ready,count):
    """服务未装配或索引非空时禁止激活模型，避免启动期间或嵌入通道额外费用。"""
    runtime=api()
    from tests.ag07_operations.ui_send_guard import SendGuard
    guard=SendGuard(tmp_path/'send.jsonl',{'model.example.invalid'},40,False)
    with pytest.raises(ValueError,match='ui_model_preflight_incomplete'):
        runtime.control(app(count,ready),guard,{'id':'a'*32,'op':'enable_models'})
    assert not guard.snapshot()['enabled'] and guard.snapshot()['reserved']==0


def test_private_activation_is_once_and_no_business_instruction(tmp_path):
    """私有命令不接受业务字段，合法激活一次后不能重置或重开额度。"""
    runtime=api()
    from tests.ag07_operations.ui_send_guard import SendGuard
    guard=SendGuard(tmp_path/'send.jsonl',{'model.example.invalid'},40,False)
    with pytest.raises(ValueError,match='invalid_ui_command'):
        runtime.control(app(),guard,{'id':'a'*32,'op':'enable_models','query':'secret'})
    result=runtime.control(app(),guard,{'id':'a'*32,'op':'enable_models'})
    assert result['sends']['enabled'] and result['sends']['reserved']==0
    with pytest.raises(RuntimeError,match='model_phase_already_enabled'):
        runtime.control(app(),guard,{'id':'b'*32,'op':'enable_models'})


@pytest.mark.parametrize('key,value',[('AG07_FIXTURE_MODE','wrong'),('DB_URL','jdbc:mysql://127.0.0.1:13372/dianping_intent'),('AG07_OPERATIONS_ENABLED','false')])
def test_environment_rejects_wrong_target_before_provider(tmp_path,key,value):
    """装配之前验证固定目标，不允许错误数据库或关闭观测进入真实旅程。"""
    runtime=api()
    env={'AG07_FIXTURE_MODE':'ag07-08-bounded-ui','DB_URL':'jdbc:mysql://127.0.0.1:13371/dianping_intent',
         'SPRING_BOOT_BASE_URL':'http://127.0.0.1:18073','AG07_OPERATIONS_ENABLED':'true','AG07_ADMISSION_ENABLED':'true',
         'CONVERSATION_SYNTHETIC_ONLY':'1','AG07_CONTROL_ROOT':str(tmp_path),'QWEN_URL':'https://model.example.invalid/v1'}
    env[key]=value
    with pytest.raises(ValueError,match='ui_environment_boundary'):runtime.validate_environment(env)


@pytest.mark.parametrize('status',[429,503,500])
def test_business_http_error_stops_next_paid_send_without_rewriting_response(tmp_path,status):
    """真实ASGI错误响应须先关闭后续模型发送，防止确认拒绝后又为退款付费；只跑本机内存传输。"""
    import asyncio
    import httpx
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse
    from tests.ag07_operations.ui_send_guard import SendGuard
    runtime=api()
    assert hasattr(runtime,'BusinessFailureGuard'), '缺少业务HTTP首错停止守卫'
    guard=SendGuard(tmp_path/'send.jsonl',{'model.example.invalid'},40,True)
    app=FastAPI()
    @app.post('/internal/v2/agent/runs')
    async def rejection():
        """仅替代领域逻辑，真实ASGI状态不得被守卫改为成功。"""
        return JSONResponse({'detail':'合成拒绝'},status_code=status,headers={'Retry-After':'3'})
    app.add_middleware(runtime.BusinessFailureGuard,guard=guard)
    async def scenario():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            response=await client.post('/internal/v2/agent/runs')
            assert response.status_code==status and response.headers['Retry-After']=='3'
            assert response.json()=={'detail':'合成拒绝'}
    asyncio.run(scenario())
    assert guard.snapshot()['failed'] and guard.snapshot()['reserved']==0
    with pytest.raises(RuntimeError):guard.reserve(httpx.Request('GET','https://model.example.invalid/a'),'httpx')


def test_business_guard_preserves_disabled_preflight_and_success(tmp_path):
    """未激活的前置拒绝不消费付费阶段；激活后只有明确业务失败才永久封闭。"""
    from tests.ag07_operations.ui_send_guard import SendGuard
    guard=SendGuard(tmp_path/'send.jsonl',{'model.example.invalid'},40,False)
    assert hasattr(guard,'observe_business_http'), '缺少HTTP业务状态边界'
    guard.observe_business_http(503)
    assert not guard.snapshot()['failed']
    guard.enable();guard.observe_business_http(200)
    assert not guard.snapshot()['failed']


def test_activation_rejects_missing_audit_schema_before_any_model(tmp_path):
    """真实装配前置不允许审计表缺失仍进入付费旅程；旧日志缺口保留，不补写历史。"""
    from contextlib import contextmanager
    from tests.ag07_operations.ui_send_guard import SendGuard
    calls=[]
    class Database:
        @contextmanager
        def connect(self):
            """仅模拟元数据读取，不提供execute写入口。"""
            yield self
        def execute(self,statement):
            calls.append(str(statement));return SimpleNamespace(all=lambda:[])
    value=app();value.state.engine.classifier=SimpleNamespace(engine=Database())
    guard=SendGuard(tmp_path/'send.jsonl',{'model.example.invalid'},40,False)
    with pytest.raises(ValueError,match='ui_audit_schema_incomplete'):
        api().control(value,guard,{'id':'a'*32,'op':'enable_models'})
    assert len(calls)==1 and calls[0].lstrip().startswith('SELECT')
    assert guard.snapshot()['reserved']==0 and not guard.snapshot()['enabled']
