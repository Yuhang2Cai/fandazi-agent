"""跨仓库契约开发自测：解析受控 YAML，验证状态、字段、工具边界和权威副本。

这里只核查协议声明，不代替 Spring、Agent 或 Android 的运行时适配验收。
依赖 PyYAML 与 pytest；设置 MOBILE_PROJECT_ROOT 后必须实际核对两个仓库。
"""

import hashlib
import os
from pathlib import Path

import pytest
import yaml


# 需求中的工具集合独立于被测配置；同时列出最低必需输入和输出，防止空壳工具过关。
TOOL_FIELDS = {
    # 城市可省略以支持无定位推荐，返回仍必须包含真实门店数组。
    "search_stores": (set(), {"stores"}),
    "get_store_detail": ({"storeId"}, {"store"}),
    "list_deal_packages": ({"storeId"}, {"deals"}),
    "get_deal_detail": ({"dealId"}, {"deal"}),
    "search_reviews": ({"storeId"}, {"reviews"}),
    "list_user_orders": (set(), {"orders"}),
    "get_order_detail": ({"orderId"}, {"order"}),
    "list_user_vouchers": (set(), {"vouchers"}),
    "create_purchase_quote": ({"dealId", "quantity"}, {"quoteId", "dealId", "quantity", "totalCents", "expiresAt", "confirmationGrantId"}),
    "prepare_refund": ({"voucherId"}, {"voucherId", "orderId", "dealTitle", "amountCents", "confirmationGrantId"}),
    "prepare_complaint": (set(), {"orderId", "confirmationGrantId"}),
    "create_group_buy_order": ({"quoteId", "confirmationGrantId"}, {"orderId", "dealId", "totalCents", "status"}),
    "pay_mock_order": ({"orderId", "confirmationGrantId"}, {"orderId", "totalCents", "status"}),
    "request_refund": ({"voucherId", "reason", "confirmationGrantId"}, {"requestId", "voucherId", "status", "reason", "createdAt"}),
    "query_coupon": (set(), {"coupons"}),
    "query_faq": ({"question"}, {"faqs"}),
    "submit_complaint": ({"subject", "description", "confirmationGrantId"}, {"ticketId", "status", "subject", "createdAt"}),
}
# 业务写入必须消费用户明确确认；预览工具只准备凭证，不能被当作无副作用读取。
WRITE_TOOLS = {"create_group_buy_order", "pay_mock_order", "request_refund", "submit_complaint"}
PREPARE_TOOLS = {"create_purchase_quote", "prepare_refund", "prepare_complaint"}
# 事件、错误码和两个受控文件名固定来自规格，不能从 YAML 的当前值派生期望。
EVENT_TYPES = {"run_started", "intent_decided", "progress", "text_delta", "card", "input_required", "confirmation_required", "tool_result", "run_completed", "error"}
ERROR_CODES = {"VALIDATION_ERROR", "NOT_FOUND", "FORBIDDEN", "CONFLICT", "EXPIRED", "RATE_LIMITED", "DEPENDENCY_UNAVAILABLE", "INTERNAL_ERROR"}
CONTRACT_NAMES = ("agent-protocol-v1.yaml", "agent-tools-v1.yaml", "agent-protocol-v2.yaml", "agent-protocol-v2.1.yaml",
                  "agent-protocol-v2.2.yaml", "agent-tools-v2.yaml", "agent-protocol-v2.3.yaml",
                  "agent-tools-v2.1.yaml")


def contract_root() -> Path:
    """按测试文件位置返回受控副本目录，不受调用者工作目录影响。"""
    return Path(__file__).resolve().parents[1] / "config" / "contracts"


def load_yaml(path: Path) -> dict:
    """用安全解析器读取对象根节点；缺文件、非法 YAML 或根类型错误必须失败。"""
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(payload, dict), f"契约根节点必须是对象: {path}"
    return payload


def resolve_schema(document: dict, schema: dict) -> dict:
    """解析文档内结构化引用；禁止悄悄接受跨文件或不存在的输出定义。"""
    if "$ref" not in schema:
        return schema
    reference = schema["$ref"]
    assert reference.startswith("#/"), f"只支持文档内引用: {reference}"
    value = document
    for key in reference[2:].split("/"):
        assert key in value, f"契约引用不存在: {reference}"
        value = value[key]
    assert isinstance(value, dict), f"引用必须指向结构化定义: {reference}"
    return value


def assert_object_fields(document: dict, schema: dict, expected: set) -> dict:
    """检查必需字段真实具有类型，防止仅在 required 中写名字却不能校验数据。"""
    schema = resolve_schema(document, schema)
    assert schema.get("type") == "object", "输入输出必须提供对象 schema"
    assert schema.get("additionalProperties") is False, "协议对象必须拒绝未知字段"
    properties = schema.get("properties", {})
    assert expected <= set(schema.get("required", []))
    assert set(schema.get("required", [])) <= set(properties)
    for name, definition in properties.items():
        resolved = resolve_schema(document, definition)
        assert "type" in resolved or "oneOf" in resolved, f"字段缺少类型: {name}"
        if resolved.get("type") == "array":
            assert "items" in resolved, f"数组缺少元素定义: {name}"
    return schema


def event_branch(protocol: dict, name: str) -> dict:
    """按已解析的事件条件查找约束，不用正则或注释文本代替关键协议判断。"""
    matches = [rule["then"] for rule in protocol["agentEvent"]["allOf"]
               if rule["if"]["properties"]["eventType"]["const"] == name]
    assert len(matches) == 1, f"事件必须有唯一状态与载荷分支: {name}"
    return matches[0]


def test_protocol_request_and_identity_are_authoritative():
    """防止 query 退回 text、模型分配任务标识或补充输入误建新任务。"""
    protocol = load_yaml(contract_root() / CONTRACT_NAMES[0])
    assert protocol["schemaVersion"] == "1.1"
    request = assert_object_fields(protocol, protocol["agentRunRequest"], {"schemaVersion", "userId", "sessionId", "traceId", "runId", "query", "context"})
    assert request["properties"]["schemaVersion"]["const"] == "1.1"
    assert "text" not in request["properties"]
    assert request["properties"]["query"]["minLength"] == 1
    identity = protocol["runIdentity"]
    assert identity["runId"]["allocatedBy"] == "SPRING"
    assert set(identity["runId"]["reusedOn"]) == {"input_resume", "confirmation_resume"}
    assert identity["traceId"]["allocatedBy"] == "SPRING"
    assert identity["traceId"]["newOnEveryInput"] is True


def test_context_confirmation_flag_is_typed_and_does_not_replace_grants():
    """可信 Spring 的本轮确认布尔可以传递，业务写入仍必须提供并校验内部凭证。"""
    protocol = load_yaml(contract_root() / CONTRACT_NAMES[0])
    context = protocol["agentRunRequest"]["properties"]["context"]
    assert "confirmationAccepted" in context["properties"], "缺少可信 Spring 的确认状态字段"
    assert context["properties"]["confirmationAccepted"]["type"] == "boolean"
    assert set(context["properties"]["mode"]["enum"]) == {"this_task_auto", "recommend", "confirm"}
    assert protocol["confirmationSummary"]["properties"]["amountCents"]["type"] == "integer"
    assert protocol["confirmationSummary"]["properties"]["amountCents"]["minimum"] == 0
    assert "confirmationGrantId" in protocol["confirmationGrant"]["required"]


def test_waiting_events_pause_the_round_without_completing_the_run():
    """追问与确认结束当前流但保留任务；防止等待被当失败或发送 completed。"""
    protocol = load_yaml(contract_root() / CONTRACT_NAMES[0])
    assert set(protocol["agentEvent"]["eventTypes"]) == EVENT_TYPES
    assert_object_fields(protocol, protocol["agentEvent"], {"payload", "eventId", "eventType", "traceId", "runId", "sequence", "status"})
    for event, status in (("input_required", "waiting_input"), ("confirmation_required", "waiting_confirmation")):
        semantics = protocol["eventSemantics"][event]
        assert semantics == {"status": status, "endsRound": True, "endsRun": False, "roundDisposition": "paused"}
        branch = event_branch(protocol, event)
        assert branch["properties"]["status"]["const"] == status
        assert protocol["runLifecycle"][status]["terminal"] is False
    completed = event_branch(protocol, "run_completed")
    assert set(completed["properties"]["status"]["enum"]) == {"succeeded", "cancelled"}
    assert event_branch(protocol, "error")["properties"]["status"]["const"] == "failed"
    for status in ("succeeded", "cancelled", "failed"):
        assert protocol["runLifecycle"][status]["terminal"] is True
    assert protocol["eventSemantics"]["error"]["endsRun"] is True
    assert protocol["eventSemantics"]["run_completed"]["endsRun"] is True
    result = assert_object_fields(protocol, protocol["agentRunResult"], {"status", "events", "isComposite"})
    assert set(result["properties"]["status"]["enum"]) == {"waiting_input", "waiting_confirmation", "succeeded", "failed", "cancelled"}


def test_public_cards_and_pause_payloads_have_typed_actions_without_grants():
    """候选券和确认摘要必须可渲染、可操作；确认凭证不进入公开展示字段。"""
    protocol = load_yaml(contract_root() / CONTRACT_NAMES[0])
    card = assert_object_fields(protocol, protocol["agentCard"], {"schemaVersion", "cardType", "resourceId", "data", "actions"})
    assert set(card["cardTypes"]) == {"store", "deal", "order", "voucher", "coupon", "review", "confirmation", "error"}
    action = assert_object_fields(protocol, protocol["cardAction"], {"actionId", "actionType", "label", "resourceId", "enabled"})
    assert {"select_voucher", "request_refund", "submit_complaint", "cancel", "retry"} <= set(action["properties"]["actionType"]["enum"])
    assert_object_fields(protocol, protocol["inputRequiredPayload"], {"question", "inputKey", "candidates"})
    assert_object_fields(protocol, protocol["confirmationRequiredPayload"], {"summary", "actions"})
    assert_object_fields(protocol, protocol["confirmationSummary"], {"action", "resourceId", "title", "amountCents", "ruleVersion"})
    for name in ("agentCard", "cardAction", "confirmationSummary", "confirmationRequiredPayload"):
        assert "confirmationGrantId" not in protocol[name]["properties"]
    grant = assert_object_fields(protocol, protocol["confirmationGrant"], {"confirmationGrantId", "userId", "sessionId", "action", "resourceId", "amountCents", "ruleVersion", "expiresAt", "consumed"})
    assert "grantId" not in grant["properties"]
    assert grant["properties"]["expiresAt"]["format"] == "date-time"
    assert protocol["cardPayload"]["properties"]["card"] == {"$ref": "#/agentCard"}


def test_tool_envelopes_and_white_list_are_complete():
    """固定白名单、错误边界和鉴权链路，防止工具只有名字但缺少执行约束。"""
    document = load_yaml(contract_root() / CONTRACT_NAMES[1])
    assert document["schemaVersion"] == "1.1"
    assert_object_fields(document, document["commonRequest"], {"schemaVersion", "userId", "sessionId", "traceId", "runId", "taskId", "idempotencyKey", "payload"})
    assert_object_fields(document, document["commonResult"], {"schemaVersion", "ok", "data", "error"})
    assert set(document["errorCodes"]) == ERROR_CODES
    names = [tool["name"] for tool in document["tools"]]
    assert len(names) == len(set(names)) == 17
    assert set(names) == set(TOOL_FIELDS)
    assert document["endpoint"] == "POST /internal/v1/tools/{toolName}"
    assert document["idempotency"]["generatedBy"] == "EXECUTOR"
    assert document["idempotency"]["components"] == ["runId", "taskId", "actionVersion"]
    assert document["idempotency"]["verifyRequestFingerprint"] is True
    assert document["idempotency"]["onUncertainWrite"] == "QUERY_FACTS_BEFORE_RETRY"


@pytest.mark.parametrize("name", sorted(TOOL_FIELDS))
def test_every_tool_has_checkable_key_inputs_outputs_and_side_effects(name):
    """逐工具验证真实字段、类型和确认要求，防止遗漏普通只读工具的数据包装层。"""
    document = load_yaml(contract_root() / CONTRACT_NAMES[1])
    tools = {tool["name"]: tool for tool in document["tools"]}
    assert name in tools, f"白名单工具缺失: {name}"
    tool = tools[name]
    inputs, outputs = TOOL_FIELDS[name]
    request = assert_object_fields(document, tool["input"], inputs)
    assert "schema" in tool["output"], f"工具输出必须提供结构化 schema: {name}"
    response = assert_object_fields(document, tool["output"]["schema"], outputs)
    assert set(tool["errors"]) <= ERROR_CODES
    assert tool["confirmationRequired"] is (name in WRITE_TOOLS)
    assert tool["businessCommitted"] is (name in WRITE_TOOLS)
    assert "confirmationGrant" not in request["properties"]
    assert "confirmationGrant" not in response["properties"]
    if name in PREPARE_TOOLS:
        # 准备会签发凭证，所以必须鉴权、限流、审计；不能用 READ_ONLY 掩盖副作用。
        assert tool["risk"] == "WRITE_PREVIEW"
        assert "issue_confirmation_grant" in tool["sideEffects"]
        assert tool["guards"] == {"authenticated": True, "resourceOwnership": True, "rateLimited": True, "audited": True}
    elif name in WRITE_TOOLS:
        assert tool["risk"] == "WRITE"
        assert "consume_confirmation_grant" in tool["sideEffects"]
    else:
        assert tool["risk"] == "READ_ONLY"
        assert tool["sideEffects"] == []


@pytest.mark.parametrize("definition,required", [
    ("store", {"publicId", "name", "address", "averageSpendCents", "open"}),
    ("deal", {"publicId", "storeId", "title", "priceCents", "inventory", "validFrom", "validTo"}),
    ("order", {"orderId", "dealId", "quantity", "totalCents", "status", "vouchers"}),
    ("voucher", {"publicId", "orderId", "dealTitle", "storeName", "status", "canRefund", "expiresAt"}),
    ("review", {"storeId", "reviewerName", "rating", "content", "createdAt"}),
    ("coupon", {"couponId", "claimId", "status", "thresholdCents", "discountCents", "validTo"}),
    ("faq", {"id", "question", "answer"}),
])
def test_read_tool_items_define_public_resource_fields(definition, required):
    """递进检查列表元素，不接受只有 stores/orders 等集合名的空输出定义。"""
    document = load_yaml(contract_root() / CONTRACT_NAMES[1])
    assert "definitions" in document, "工具契约缺少公开资源定义"
    schema = assert_object_fields(document, document["definitions"][definition], required)
    for field in required:
        expected_type = "integer" if field.endswith("Cents") or field in {"quantity", "inventory"} else None
        if expected_type:
            assert schema["properties"][field]["type"] == expected_type
            assert schema["properties"][field]["minimum"] >= 0


def test_resource_wrappers_reference_the_correct_typed_items():
    """集合与详情必须引用对应业务资源；孤立定义存在并不能保护实际工具输出。"""
    document = load_yaml(contract_root() / CONTRACT_NAMES[1])
    for wrapper, field, item in (
        ("store_list", "stores", "store"), ("deal_list", "deals", "deal"),
        ("review_list", "reviews", "review"), ("order_list", "orders", "order"),
        ("voucher_list", "vouchers", "voucher"), ("coupon_list", "coupons", "coupon"),
        ("faq_answer", "faqs", "faq"),
    ):
        definition = document["definitions"][wrapper]["properties"][field]
        assert definition["type"] == "array"
        assert definition["items"] == {"$ref": f"#/definitions/{item}"}
    for wrapper, field in (("store_detail", "store"), ("deal_detail", "deal"), ("order_detail", "order")):
        assert document["definitions"][wrapper]["properties"][field] == {"$ref": f"#/definitions/{field}"}


def test_status_enums_and_field_constraints_match_business_boundaries():
    """防止退款申请被误写 PENDING、订单被误写 COMPLETED，以及字符串金额或无边界数量。"""
    document = load_yaml(contract_root() / CONTRACT_NAMES[1])
    definitions = document["definitions"]
    # 已确认秒杀规格新增超时关闭；保留普通团购所有原状态及未知状态拒绝。
    assert set(definitions["order"]["properties"]["status"]["enum"]) == {"PENDING_PAYMENT", "PAID", "PARTIALLY_USED", "USED", "REFUNDED", "EXPIRED", "CANCELLED", "CLOSED_TIMEOUT"}
    assert set(definitions["refund_result"]["properties"]["status"]["enum"]) == {"REQUESTED", "APPROVED", "REJECTED", "COMPLETED"}
    for name in ("purchase_quote", "refund_preparation", "complaint_preparation"):
        assert definitions[name]["properties"]["confirmationGrantId"]["type"] == "string"
        assert definitions[name]["properties"]["confirmationGrantId"]["minLength"] == 1
    tools = {tool["name"]: tool for tool in document["tools"]}
    assert tools["create_purchase_quote"]["input"]["properties"]["quantity"] == {"type": "integer", "minimum": 1}
    assert tools["request_refund"]["input"]["properties"]["reason"]["maxLength"] == 500
    assert tools["submit_complaint"]["input"]["properties"]["subject"]["maxLength"] == 255
    assert tools["submit_complaint"]["input"]["properties"]["description"]["maxLength"] == 2000
    assert document["confirmationPolicy"]["field"] == "confirmationGrantId"
    assert set(document["confirmationPolicy"]["boundTo"]) == {"userId", "sessionId", "action", "resourceId", "amountCents", "ruleVersion", "expiresAt"}
    assert document["confirmationPolicy"]["singleUse"] is True
    assert document["confirmationPolicy"]["explicitConfirmationBeforeBusinessWrite"] is True


def test_each_card_type_selects_checkable_public_data():
    """卡片类型必须选择具体数据结构；售后确认摘要还须包含用户要确认的正文。"""
    protocol = load_yaml(contract_root() / CONTRACT_NAMES[0])
    expected = {
        "store": ("storeCardData", {"storeId", "name", "address", "averageSpendCents"}),
        "deal": ("dealCardData", {"dealId", "storeId", "title", "priceCents", "inventory"}),
        "order": ("orderCardData", {"orderId", "totalCents", "status", "canReview"}),
        "voucher": ("voucherCardData", {"voucherId", "orderId", "status", "canRefund", "expiresAt"}),
        "coupon": ("couponCardData", {"couponId", "discountCents", "status"}),
        "review": ("reviewCardData", {"storeId", "rating", "content", "createdAt"}),
        "confirmation": ("confirmationSummary", {"action", "resourceId", "amountCents", "ruleVersion"}),
        "error": ("errorPayload", {"code", "message", "retryable"}),
    }
    rules = {rule["if"]["properties"]["cardType"]["const"]: rule["then"]
             for rule in protocol["agentCard"]["allOf"]}
    assert set(rules) == set(expected)
    for card_type, (definition, fields) in expected.items():
        assert rules[card_type]["properties"]["data"] == {"$ref": f"#/{definition}"}
        assert_object_fields(protocol, protocol[definition], fields)
    # 退款必须确认原因，投诉必须确认主题与正文，否则动作摘要还不完整。
    assert "allOf" in protocol["confirmationSummary"], "确认摘要缺少按动作划分的内容约束"
    summaries = {rule["if"]["properties"]["action"]["const"]: rule["then"]["required"]
                 for rule in protocol["confirmationSummary"]["allOf"]}
    assert "reason" in summaries["request_refund"]
    assert {"subject", "description"} <= set(summaries["submit_complaint"])
    assert protocol["confirmationSummary"]["properties"]["expiresAt"]["format"] == "date-time"
    assert "expiresAt" not in protocol["confirmationSummary"]["required"]
    assert set(protocol["toolResultPayload"]["properties"]["data"]["propertyNames"]["not"]["enum"]) == {"confirmationGrantId", "confirmationGrant", "grantId", "token"}


def test_both_copies_have_separate_sha256_and_legacy_digest_is_preserved():
    """分别验证新旧协议和工具摘要，同时保留原 source.sha256 作为工具摘要入口。"""
    root = contract_root()
    assert (root / "manifest.yaml").is_file(), "缺少双契约摘要清单"
    manifest = load_yaml(root / "manifest.yaml")
    assert manifest["schemaVersion"] == "1.1"
    assert set(manifest["files"]) == set(CONTRACT_NAMES)
    for name in CONTRACT_NAMES:
        assert manifest["files"][name]["sha256"] == hashlib.sha256((root / name).read_bytes()).hexdigest()
    assert (root / "source.sha256").read_text(encoding="utf-8").strip() == manifest["files"][CONTRACT_NAMES[1]]["sha256"]


def test_local_copies_match_mobile_authority_when_configured():
    """真实双仓新旧协议与工具的字节核对；未配置显式跳过，配置错误必须失败。"""
    configured = os.environ.get("MOBILE_PROJECT_ROOT")
    if not configured:
        pytest.skip("未配置 MOBILE_PROJECT_ROOT，仅执行本地结构与摘要自测")
    mobile_root = Path(configured).expanduser().resolve()
    assert mobile_root.is_dir(), f"MOBILE_PROJECT_ROOT 不存在: {mobile_root}"
    for name in CONTRACT_NAMES:
        source = mobile_root / "contracts" / name
        assert source.is_file(), f"手机权威契约缺失: {source}"
        assert (contract_root() / name).read_bytes() == source.read_bytes(), f"受控副本与权威字节不一致: {name}"
