"""AG06部分读取的跨协议回归：真实RunEngine/事件/工具客户端，网络使用明确替身。

验证2.0工作流产生的部分失败终态也满足2.2完成消费者的错误载荷；这只是定向开发验证，
不能替代真实Spring三店故障与卡片核查。
"""
import asyncio
import copy
import json
import uuid

import httpx
from fastapi.testclient import TestClient

from service.app import create_app
from service.engine import RunEngine
from service.readonly_scheduler import ReadonlyScheduler
from service.spring_client import SpringToolClient
from tests.test_agent_service_api import Classifier,MemoryStore,events,send
from tests.test_agent_service_reads import SlotExtractor,store_row,deal_row


def test_partial_recommendation_error_is_valid_for_task_completion():
    """真实两店卡片保留，但整轮失败必须有code/message/retryable，防止2.2网关丢失全部结果。"""
    stores=[];deals=[]
    for _ in range(3):
        store=store_row();store['publicId']=str(uuid.uuid4());stores.append(store)
        deal=deal_row();deal.update(publicId=str(uuid.uuid4()),storeId=store['publicId']);deals.append(deal)
    calls=[]
    def respond(request):
        """中间门店明确依赖失败，其余门店返回完整合成契约；不假装真实业务验收。"""
        name=request.url.path.rsplit('/',1)[-1];body=json.loads(request.content);calls.append(name)
        if name=='search_stores':data={'stores':stores}
        else:
            assert name=='list_deal_packages'
            if body['payload']['storeId']==stores[1]['publicId']:
                return httpx.Response(503,json=dict(schemaVersion='1.1',ok=False,data=None,
                    error=dict(code='DEPENDENCY_UNAVAILABLE',message='合成单店不可用',retryable=True)))
            data={'deals':[copy.deepcopy(row) for row in deals if row['storeId']==body['payload']['storeId']]}
        return httpx.Response(200,json=dict(schemaVersion='1.1',ok=True,data=data,error=None))
    secret=uuid.uuid4().hex*2;store=MemoryStore();scheduler=ReadonlyScheduler()
    tools=SpringToolClient('https://ag06-protocol.invalid',secret,httpx.MockTransport(respond))
    engine=RunEngine(Classifier('deal_recommendation'),SlotExtractor({'cityCode':'310100'}),tools,store,readonly_scheduler=scheduler)
    try:
        with TestClient(create_app(engine=engine,internal_secret=secret)) as client:
            output=events(send(client,secret,'查询城市代码310100的团购套餐'))
        cards=[row['payload']['card']['resourceId'] for row in output if row['eventType']=='card']
        assert cards==[deals[0]['publicId'],deals[2]['publicId']]
        assert calls.count('search_stores')==1 and calls.count('list_deal_packages')==3
        assert output[-1]['status']=='failed' and store.load('fixture-run')['status']=='failed'
        assert output[-1]['eventType']=='error','部分失败须交付可供任务完成消费者核验的错误载荷，不能只发run_completed.message'
        engine.contracts.validate(engine.contracts.protocols['2.2'],{'$ref':'#/errorPayload'},output[-1]['payload'])
        # 通用INTERNAL_ERROR会遮掉已成功部分及依赖失败原因，不能用“未完成”三个字当符合性。
        assert output[-1]['payload']['code']=='DEPENDENCY_UNAVAILABLE','真实单店失败被错误转换为通用内部异常'
        assert output[-1]['payload']['retryable'] is True
        assert '已核实并展示 2 个套餐' in output[-1]['payload']['message'] and '1 家门店的结果未完成' in output[-1]['payload']['message']
    finally:
        asyncio.run(tools.aclose());asyncio.run(scheduler.aclose())
