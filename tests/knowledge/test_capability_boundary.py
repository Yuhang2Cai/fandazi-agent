"""AG08滚动升级边界：旧后端即使返回合法FAQ信封，也不能被新Agent当作具备撤回交付能力。"""

import asyncio
import httpx
import pytest
from service.models import ToolFailure
from tests.test_spring_tool_client import build_client,run_request


@pytest.mark.parametrize("declaration",[None,"legacy","delivery-v0","delivery-v1,legacy"])
def test_faq_from_backend_without_exact_capability_is_unavailable(declaration):
    """响应体形状不证明来源权威，缺失、旧版或多个冲突声明均须明确停止知识交付。"""
    def response(request):
        """模拟旧版本HTTP边界；正文结构故意合法，使失败必须来自能力校验。"""
        headers={} if declaration is None else {"X-Knowledge-Authority":declaration}
        return httpx.Response(200,headers=headers,json=dict(schemaVersion="1.1",ok=True,error=None,data={"faqs":[]}))
    client,_,calls=build_client(response)
    with pytest.raises(ToolFailure) as failure:
        asyncio.run(client.invoke("query_faq",{"question":"平台规则"},run_request(),"faq"))
    assert failure.value.code=="DEPENDENCY_UNAVAILABLE"
    assert not failure.value.uncertain
    assert len(calls)==1


def test_capable_faq_backend_preserves_existing_business_contract():
    """明确具备能力且信封合法时保留原三个FAQ字段，不增加模型工具元数据。"""
    expected={"faqs":[{"id":"fixture","question":"合成规则","answer":"仅模拟交易。"}]}
    client,_,_=build_client(lambda request:httpx.Response(200,headers={"X-Knowledge-Authority":"delivery-v1"},json=dict(schemaVersion="1.1",ok=True,error=None,data=expected)))
    assert asyncio.run(client.invoke("query_faq",{"question":"平台规则"},run_request(),"faq"))==expected
