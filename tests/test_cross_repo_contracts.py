"""验证手机项目权威契约与 Agent 受控副本之间的版本和摘要一致性。"""

import hashlib
import os
from pathlib import Path

import yaml


EXPECTED_TOOLS = {
    "search_stores",
    "get_store_detail",
    "list_deal_packages",
    "get_deal_detail",
    "search_reviews",
    "list_user_orders",
    "get_order_detail",
    "list_user_vouchers",
    "create_purchase_quote",
    "create_group_buy_order",
    "pay_mock_order",
    "request_refund",
    "query_coupon",
    "query_faq",
    "submit_complaint",
}


def agent_root() -> Path:
    """返回当前 Agent 仓库根目录，避免测试依赖启动命令的工作目录。"""
    return Path(__file__).resolve().parents[1]


def mobile_root_from_environment() -> Path | None:
    """读取可选的手机项目根目录，用于本地双仓库一致性校验。"""
    configured = os.environ.get("MOBILE_PROJECT_ROOT")
    if not configured:
        return None
    root = Path(configured).expanduser().resolve()
    return root if root.is_dir() else None


def load_yaml(path: Path) -> dict:
    """加载契约 YAML，并把空文件或非对象根节点转换为明确失败。"""
    with path.open("r", encoding="utf-8") as stream:
        payload = yaml.safe_load(stream)
    assert isinstance(payload, dict), f"契约根节点必须是对象: {path}"
    return payload


def test_local_tool_contract_has_expected_schema_and_tools():
    """本地工具副本必须包含固定版本、统一错误码和完整 15 个白名单工具。"""
    path = agent_root() / "config" / "contracts" / "agent-tools-v1.yaml"
    payload = load_yaml(path)

    assert payload["schemaVersion"] == "1.0"
    assert set(payload["commonRequest"]["required"]) == {
        "schemaVersion",
        "userId",
        "sessionId",
        "traceId",
        "runId",
        "taskId",
        "idempotencyKey",
        "payload",
    }
    assert set(payload["errorCodes"]) == {
        "VALIDATION_ERROR",
        "NOT_FOUND",
        "FORBIDDEN",
        "CONFLICT",
        "EXPIRED",
        "RATE_LIMITED",
        "DEPENDENCY_UNAVAILABLE",
        "INTERNAL_ERROR",
    }

    tools = payload["tools"]
    assert {tool["name"] for tool in tools} == EXPECTED_TOOLS
    assert all("risk" in tool for tool in tools)
    assert all("confirmationRequired" in tool for tool in tools)
    assert all("errors" in tool for tool in tools)


def test_protocol_copy_has_required_runtime_messages():
    """运行协议副本必须能表达请求、事件、结果、卡片和一次性确认凭证。"""
    path = agent_root() / "config" / "contracts" / "agent-protocol-v1.yaml"
    payload = load_yaml(path)

    assert payload["schemaVersion"] == "1.0"
    assert set(payload) >= {
        "agentRunRequest",
        "agentEvent",
        "agentRunResult",
        "agentCard",
        "confirmationGrant",
    }
    assert "isComposite" in payload["agentRunResult"]["required"]
    assert "confirmation_required" in payload["agentEvent"]["eventTypes"]


def test_contract_copy_matches_declared_sha256():
    """受控工具副本必须匹配提交时记录的摘要，防止只改副本不更新权威契约。"""
    root = agent_root()
    contract = root / "config" / "contracts" / "agent-tools-v1.yaml"
    expected = (root / "config" / "contracts" / "source.sha256").read_text(encoding="utf-8").strip()
    actual = hashlib.sha256(contract.read_bytes()).hexdigest()

    assert actual == expected


def test_local_copies_match_mobile_authority_when_configured():
    """配置手机项目路径时，两份仓库的契约字节必须完全一致；未配置时保留本地 CI 可运行性。"""
    mobile_root = mobile_root_from_environment()
    if mobile_root is None:
        return

    agent_contract_root = agent_root() / "config" / "contracts"
    mobile_contract_root = mobile_root / "contracts"

    for name in ("agent-protocol-v1.yaml", "agent-tools-v1.yaml"):
        assert (agent_contract_root / name).read_bytes() == (mobile_contract_root / name).read_bytes()
