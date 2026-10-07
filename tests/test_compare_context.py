"""对比上下文消费者回归：真实协议/引擎执行，分类和生成边界使用明确离线替身，不代表在线模型验收。"""
import asyncio
import copy
import pytest
from service.contracts import Contracts, ContractViolation
from service.engine import RunEngine
from service.models import RunRequest
from tests.test_agent_service_api import Classifier, MemoryStore


def facts():
    """合成两店公开资料，只提供权威整数分，不包含凭据或任何真实用户资料。"""
    return [dict(publicId=f"00000000-0000-4000-8000-00000000020{i}",
                 storePublicId=f"00000000-0000-4000-8000-00000000010{i}",
                 storeName=f"合成门店{i}", title=f"合成套餐{i}", description="合成说明",
                 priceCents=8800+i, originalPriceCents=10000, inventory=5, active=True,
                 purchaseLimit=2, validFrom="2026-10-01", validTo="2030-01-01",
                 peopleCount=None, contents=None, usageRules=None) for i in (1, 2)]


def request(rows=None):
    """构造可信Spring的新增兼容上下文，用户原问题保持原文。"""
    return RunRequest(schemaVersion="1.1",userId="fixture-owner",sessionId="fixture-session",
                      traceId="fixture-trace",runId="fixture-compare",query="帮我比较这两个套餐",
                      context={"comparisonDeals":facts() if rows is None else rows,"confirmationAccepted":False})


def test_contract_accepts_nullable_authoritative_compare_facts():
    """合法2项可空资料必须通过标准协议，首次失败明确断言到当前不支持的新字段。"""
    error=None
    try:
        Contracts().request(request().model_dump(by_alias=True))
    except ContractViolation as invalid:
        error=invalid
    assert error is None, "合法的Spring权威对比上下文被协议拒绝"


class Generator:
    """只记录模型实际输入；不访问外部模型或通过替身隐式构造工具事实。"""
    def __init__(self):
        """每例独立提示词记录。"""
        self.prompts=[]
    async def extract(self,query,context):
        """旧推荐流程可使用空槽位；比较不需要额外推断资源。"""
        return {}
    async def chat(self,query):
        """返回明确的生成边界替身文字，由测试检查真实引擎输出及输入事实。"""
        self.prompts.append(query)
        return "已按两个权威套餐比较；人数未提供，不能计算人均。"


class CompareOnlyGenerator(Generator):
    """显式比较已提供资源事实，不允许再次从问题中推断交易槽位。"""
    async def extract(self, query, context):
        """无论分类标签为何，调用额外槽位提取都表明只读入口边界发生回归。"""
        raise AssertionError("比较不得提取交易槽位")


class NoMemoryMutation:
    """比较入口不保存偏好；通过异常证明实际执行没有进入有写入副作用的准备流程。"""
    async def prepare(self, request):
        """真实记忆准备可能保存用户偏好，本场景必须直接越过该流程。"""
        raise AssertionError("比较不得保存记忆")


@pytest.mark.parametrize("intent", ["recommend_deal", "refund_after_sale", "chitchat"])
def test_explicit_compare_skips_slot_inference_and_memory_mutation(intent):
    """保留分类审计，即使分类为退款也只做比较，不多调槽位模型或保存长期记忆。"""
    classifier = Classifier(intent)
    generator = CompareOnlyGenerator()
    engine = RunEngine(classifier, generator, NoWrites(), MemoryStore(), memory=NoMemoryMutation())
    output = []

    async def emit(kind, payload, status="running"):
        """收集真实引擎终态，不能把被捕获的异常误认为没有发生写入。"""
        output.append((kind, copy.deepcopy(payload), status))

    asyncio.run(engine.execute(request(), emit))
    assert classifier.calls == ["帮我比较这两个套餐"]
    assert len(generator.prompts) == 1, "比较必须跳过记忆写入及额外槽位模型"
    assert output[-1][2] == "succeeded"
    assert not any(kind == "confirmation_required" for kind, _, _ in output)


class NoWrites:
    """比较只读，任何交易工具调用直接作为真实引擎的回归失败。"""
    async def invoke(self,*args,**kwargs):
        """当前事实已由Spring重查，比较不应准备凭证或执行写入。"""
        raise AssertionError("对比不得调用交易工具")


def test_engine_preserves_classifier_and_uses_selected_facts_without_writes():
    """分类入口仍被调用，生成使用两项可信数据，不要求城市或自动发起购买。"""
    classifier=Classifier("recommend_deal");generator=Generator();engine=RunEngine(classifier,generator,NoWrites(),MemoryStore());output=[]
    async def emit(kind,payload,status="running"):
        """收集实际事件，不以生成替身成功单独判断流程。"""
        output.append((kind,copy.deepcopy(payload),status))
    asyncio.run(engine.execute(request(),emit))
    assert classifier.calls==["帮我比较这两个套餐"]
    assert len(generator.prompts)==1, "对比必须将用户所选权威事实传入只读回答"
    # 资源ID由真实协议/执行边界验证；生成资料只需保留所选事实，不让模型将ID作为消费者文案。
    assert all(row["title"] in generator.prompts[0] and row["storeName"] in generator.prompts[0] for row in facts())
    assert output[-1][2]=="succeeded"
    assert not any(kind=="confirmation_required" for kind,_,_ in output)


def test_generator_receives_consumer_facts_without_internal_field_names():
    """真实在线回复曾复述peopleCount为null；输入投影须保留权威价格/未知事实并移除协议标识。"""
    generator = Generator()
    engine = RunEngine(Classifier("recommend_deal"), generator, NoWrites(), MemoryStore())

    async def emit(kind, payload, status="running"):
        """此例只检查生成输入，不凭替身正文推断在线风格或性能。"""
        return None

    asyncio.run(engine.execute(request(), emit))
    prompt = generator.prompts[0]
    assert "peopleCount" not in prompt, "协议字段不应出现在面向消费者的生成资料"
    assert "publicId" not in prompt and all(row["publicId"] not in prompt for row in facts())
    assert "88.01" in prompt and "88.02" in prompt and "未提供" in prompt
    assert "帮我比较这两个套餐" in prompt and all(row["title"] in prompt for row in facts())


@pytest.mark.parametrize("raw, expected", [
    ("第二套餐已下架（active=false），总价99元，人数未提供（peopleCount=null）。",
     "第二套餐已下架，总价99元，人数未提供。"),
    ("Active Café 门店价格99元（含税），已下架。", "Active Café 门店价格99元（含税），已下架。"),
])
def test_compare_reply_removes_only_engineering_annotations(raw, expected):
    """真实模型可能忽略文风约束；终态只能清除精确工程括注，不能改业务事实、门店名或普通说明。"""
    class AnnotatedGenerator(Generator):
        """明确提供含工程注释的模型边界输出，让断言检查真实引擎最终公开回答。"""
        async def chat(self, query):
            """不运行外部模型；这个边界模拟已在线观察到的具体输出问题。"""
            return raw

    output = []

    async def emit(kind, payload, status="running"):
        """记录实际公开终态，避免仅测试独立字符串助手却未接入执行路径。"""
        output.append((kind, copy.deepcopy(payload), status))

    engine = RunEngine(Classifier("recommend_deal"), AnnotatedGenerator(), NoWrites(), MemoryStore())
    asyncio.run(engine.execute(request(), emit))
    assert output[-1][0] == "run_completed"
    assert output[-1][1]["message"] == expected
    assert output[-1][2] == "succeeded"
