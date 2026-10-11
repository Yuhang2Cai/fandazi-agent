"""已验证文本限制的执行回归：账本事实不能只被保留而没有进入真实工具参数。

使用真实MySQL账本与生产状态机，只替代业务HTTP；后端筛选正确性另由实际服务验收。
"""
import pytest
from tests.test_conversation_store import repository
from tests.test_context_execution import engine_case, run, ReadTools
from tests.test_context_interpretation import output
from tests.test_agent_service_reads import STORE_ID, store_row


def candidate(query, field, text):
    """构造具有逐字区间的当前轮限制，不让测试通过改写原句伪造合法证据。"""
    start=query.index(text)
    return dict(field=field,value=text,raw=text,start=start,end=start+len(text),operation='set',
                scope='current_run',confidence=0.99,goal_ref=None,supersedes=None)


@pytest.mark.parametrize('intent',['store_recommendation','deal_recommendation'])
@pytest.mark.parametrize('field,text',[('city_code','上海'),('category','火锅')])
def test_grounded_text_filter_applies_when_slot_is_omitted(repository,intent,field,text):
    """城市/品类候选已通过原文验证时，即使模型漏填同名槽位，也不能丢掉工具筛选条件。"""
    query='查询 上海' if field=='city_code' else '查询 demo 火锅'
    slots={} if field=='city_code' else {'cityCode':'demo'}
    case=engine_case(repository,intent,output(slots=slots,candidates=[candidate(query,field,text)]))
    case[0].tools=ReadTools();run(case,query)
    searches=[row[1] for row in case[0].tools.calls if row[0]=='search_stores']
    assert searches and searches[0].get('cityCode' if field=='city_code' else 'category')==text


@pytest.mark.parametrize('intent',['store_recommendation','deal_recommendation'])
def test_current_city_filter_overrides_page_region(repository,intent):
    """本轮明确城市优先于旧页面地区；页面代码仍可被校验，但不能覆盖已验证的当前限制。"""
    query='查询 上海'
    case=engine_case(repository,intent,output(slots={'cityCode':'demo'},
        candidates=[candidate(query,'city_code','上海')]))
    case[0].tools=ReadTools();run(case,query,cityCode='demo')
    assert case[0].tools.calls[0][1]['cityCode']=='上海'


def test_grounded_city_is_not_treated_as_locationless_recommendation(repository):
    """已明确城市的真实结果保持完整顺序，不能因模型省略槽位而被截为一条并声称没有范围。"""
    class TwoStores(ReadTools):
        """只提供两条合成目录结果，验证状态机的展示分支，不冒充实际后端筛选。"""
        async def invoke(self,name,payload,request,task_id,action_version=1):
            """继续原只读调用记录，再给城市查询提供两个不同公开对象。"""
            value=await super().invoke(name,payload,request,task_id,action_version)
            if name=='search_stores':
                value['stores']=[{**store_row(),'cityCode':'上海'},
                    {**store_row(),'publicId':'22222222-2222-4222-8222-222222222222','cityCode':'上海'}]
            return value
    query='查询 上海'
    case=engine_case(repository,'store_recommendation',output(candidates=[candidate(query,'city_code','上海')]))
    case[0].tools=TwoStores();events=run(case,query)
    assert len([event for event in events if event['kind']=='card'])==2
    assert '未获取定位' not in events[-1]['payload']['message']


def test_known_store_cannot_bypass_current_city_filter(repository):
    """明确门店ID也不能绕过当前城市限制；后端筛选不包含该ID时不得继续展示它的套餐。"""
    class NoMatchingStore(ReadTools):
        """后端城市筛选返回空集合，测试只验证随后不得绕过筛选继续读取固定门店。"""
        async def invoke(self,name,payload,request,task_id,action_version=1):
            """保留真实状态机调用参数；只替代本例搜索结果，不伪造套餐成功。"""
            value=await super().invoke(name,payload,request,task_id,action_version)
            if name=='search_stores':value['stores']=[]
            return value
    query='查询 '+STORE_ID+' 上海'
    case=engine_case(repository,'deal_recommendation',output(slots={'storeId':STORE_ID},
        candidates=[candidate(query,'city_code','上海')]))
    case[0].tools=NoMatchingStore();events=run(case,query)
    assert [row[0] for row in case[0].tools.calls]==['search_stores']
    assert events[-1]['kind']=='run_completed' and '没有找到' in events[-1]['payload']['message']
