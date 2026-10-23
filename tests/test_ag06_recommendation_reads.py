"""AG06简单推荐的真实引擎边界：0/1/3店、先去重再限三、空数据和单店异常的明确部分结果。"""
import asyncio

import pytest

from service.engine import RunEngine
from service.models import ToolFailure
from service.readonly_scheduler import ReadonlyScheduler
from tests.test_agent_service_api import MemoryStore
from tests.test_agent_service_reads import deal_row
from tests.test_spring_tool_client import run_request


async def run_workflow(stores,*,fail=None,empty=False):
    """用真实recommend_deals/RunEngine/卡片契约执行，外部工具固定合成数据，不冒称在线Spring。"""
    from service.recommendation import recommend_deals
    calls=[];events=[]
    class Tools:
        """仅提供两类只读；准备/写一旦进入此边界立即失败。"""
        async def invoke(self,name,payload,request,task_id,version):
            if name=='search_stores':return {'stores':[{'publicId':store} for store in stores]}
            assert name=='list_deal_packages','推荐误调用准备或写'
            store=payload['storeId'];calls.append(store)
            if store==fail:raise ToolFailure('DEPENDENCY_UNAVAILABLE','合成单店连接中断',retryable=False)
            return {'deals':[] if empty else [{**deal_row(),'publicId':'deal-'+store,'storeId':store,'title':'套餐-'+store}]}
    snapshot={'runId':'isolated-run','userId':'isolated-user','sessionId':'isolated-session','intent':'deal_recommendation',
        'status':'running','phase':'initial','slots':{'cityCode':'310100'}}
    async def emit(kind,payload,status='running',**kwargs):events.append((kind,payload,status))
    scheduler=ReadonlyScheduler();engine=RunEngine(None,None,Tools(),MemoryStore(),readonly_scheduler=scheduler)
    escaped=None
    try:
        try:await recommend_deals(engine,snapshot,run_request(),emit)
        except ToolFailure as error:escaped=error
        return snapshot,events,calls,escaped
    finally:await scheduler.aclose()


@pytest.mark.parametrize('stores,expected',[([],[]),(['s0'],['s0']),(['s0','s1','s2'],['s0','s1','s2']),
    (['s0','s0','s1','s2','s3'],['s0','s1','s2'])])
def test_recommendation_deduplicates_before_limit_and_preserves_card_order(stores,expected):
    """重复门店不占第三个位置，不重复发HTTP，卡片顺序始终等于原排序前三个唯一对象。"""
    snapshot,events,calls,escaped=asyncio.run(run_workflow(stores))
    assert escaped is None
    assert calls==expected,'未先去重再取三家或调用顺序改变'
    cards=[payload['card']['data']['storeId'] for kind,payload,status in events if kind=='card']
    assert cards==expected and snapshot['status']=='succeeded'


def test_empty_backend_deals_are_successful_empty_result_without_fake_cards():
    """后端真实返回空列表可结束为无结果，不能编造套餐或把空结果当依赖异常。"""
    snapshot,events,calls,escaped=asyncio.run(run_workflow(['s0'],empty=True))
    assert escaped is None and calls==['s0'] and snapshot['status']=='succeeded'
    assert not any(kind=='card' for kind,payload,status in events)


def test_one_store_failure_keeps_other_cards_and_never_claims_full_success():
    """中间店失败也要处理第三店，保留两店已证实事实，最终明确未全部完成。"""
    snapshot,events,calls,escaped=asyncio.run(run_workflow(['s0','s1','s2'],fail='s1'))
    assert escaped is None,'单店失败中断整个推荐，没有保留剩余独立读取'
    assert calls==['s0','s1','s2']
    cards=[payload['card']['data']['storeId'] for kind,payload,status in events if kind=='card']
    assert cards==['s0','s2'] and snapshot['status']=='failed'
    terminal=[(payload,status) for kind,payload,status in events if kind=='run_completed']
    assert len(terminal)==1 and terminal[0][1]=='failed' and '未完成' in terminal[0][0]['message']
