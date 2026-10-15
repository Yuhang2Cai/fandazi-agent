"""读取新 Agent 受控契约；对入口、事件和工具逐字段执行标准 Draft 7 校验。"""

from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft7Validator, FormatChecker


ROOT = Path(__file__).resolve().parents[1]


class ContractViolation(ValueError):
    """只携带错误字段路径，供定位双服务边界，不携带凭证或完整响应。"""

    def __init__(self, paths):
        """保留最多五个安全 Schema 路径；错误正文不包含实际字段值。"""
        self.paths = tuple(paths[:5])
        super().__init__("协议结构不合法：" + ",".join(self.paths))


class Contracts:
    """只加载本仓受控副本，无法加载时拒绝启动，不使用部分契约或宽松降级。"""

    def __init__(self):
        """一次性读取独立版本；新传输只加栅栏，不能扩展模型的业务能力。"""
        self.protocol = self._load("agent-protocol-v2.yaml", "2.0")
        # 每版完整Schema独立校验；旧客户端不能夹带新任务许可。
        self.protocols = {"2.0": self.protocol, "2.1": self._load("agent-protocol-v2.1.yaml", "2.1"),
                          "2.2": self._load("agent-protocol-v2.2.yaml", "2.2"),
                          "2.3": self._load("agent-protocol-v2.3.yaml", "2.3")}
        self.tools = self._load("agent-tools-v1.yaml")
        self.tools_v2 = self._load("agent-tools-v2.yaml", "2.0")
        self.tools_v21 = self._load("agent-tools-v2.1.yaml", "2.1")
        # 两次传输升级都不得悄悄添加第18个工具或改变已有payload；装配异常直接拒绝启动。
        if (len(self.tools["tools"]) != 17 or self.tools["tools"] != self.tools_v2["tools"]
                or self.tools["tools"] != self.tools_v21["tools"]):
            raise RuntimeError("新版工具必须保持原17个业务契约")
        self.by_name = {item["name"]: item for item in self.tools["tools"]}

    # 只允许可信服务使用固定结构入口，不接受调用者传入任意JSON Schema路径。
    TASK_ENTRIES = frozenset(("taskScope", "taskFence", "turnAdmission", "taskDirectory", "publicTask",
        "taskCommandRequest", "taskCommandView", "taskControlRequest", "controlAck", "taskDecision",
        "turnCompletionRequest", "taskPaymentPreparationRequest", "taskPaymentPreparationResult", "taskEvent"))
    # 目标入口是公开有限DTO；与2.2任务入口分开，避免旧调用方误用新Schema取得执行资格。
    GOAL_ENTRIES = frozenset(("goalContext", "goalOutcome", "goalOutcomePayload", "goalProjection",
                              "goalRecoveryRequest", "goalRecoveryResult"))

    def task_payload(self, entry, value):
        """校验固定任务边界结构；身份一致性、版本及授权仍由注册表核验。"""
        if entry not in self.TASK_ENTRIES:
            raise ContractViolation(["taskEntry"])
        # 完整信封按schemaVersion选择；turnAdmission本身没有信封版本，必须使用其固化的protocolVersion。
        version = value.get("schemaVersion") if isinstance(value, dict) else None
        if version is None and entry == "turnAdmission" and isinstance(value, dict):
            version = value.get("protocolVersion")
        # taskFence/publicTask等嵌套结构在2.3未扩字段，继续按冻结2.2形状校验；目标版本另由goalContext强制核验。
        if version is None:
            version = "2.2"
        if version not in {"2.2", "2.3"}:
            raise ContractViolation(["schemaVersion"])
        self.validate(self.protocols[version], {"$ref": "#/" + entry}, value)

    def goal_payload(self, entry, value):
        """校验2.3公开目标DTO；结构合法仍不代表恢复动作已获权威受理。"""
        if entry not in self.GOAL_ENTRIES:
            raise ContractViolation(["goalEntry"])
        self.validate(self.protocols["2.3"], {"$ref": "#/" + entry}, value)

    def tool_request(self, name, value):
        """先验证版本信封，再复用原payload；2.0工具请求必须携带全部任务栅栏。"""
        version = value.get("schemaVersion") if isinstance(value, dict) else None
        document = {"1.1": self.tools, "2.0": self.tools_v2, "2.1": self.tools_v21}.get(version)
        if document is None:
            raise ContractViolation(["schemaVersion"])
        self.validate(document, {"$ref": "#/commonRequest"}, value)
        self.tool_input(name, value["payload"])

    @staticmethod
    def _load(name, version="1.1"):
        """解析受控普通数据；加载错误向上抛出，供服务启动输出可定位原因。"""
        data = yaml.safe_load((ROOT / "config" / "contracts" / name).read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("schemaVersion") != version:
            raise RuntimeError("服务契约缺失或版本不受支持")
        return data

    @staticmethod
    def validate(document: dict, entry: dict, value: Any):
        """保留引用根并校验实际数据；错误只暴露路径，不输出含凭证的原始载荷。"""
        schema = {**document, **entry}
        errors = list(Draft7Validator(schema, format_checker=FormatChecker()).iter_errors(value))
        if errors:
            paths = sorted({"/".join(map(str, error.absolute_path)) or "root" for error in errors})
            raise ContractViolation(paths)

    def request(self, value):
        """验证可信请求的版本与上下文字段。"""
        self.validate(self._protocol_for(value), {"$ref": "#/agentRunRequest"}, value)

    def event(self, value):
        """每条事件在发送前验证，防止私有准备结果被当作公开载荷输出。"""
        self.validate(self._protocol_for(value), {"$ref": "#/agentEvent"}, value)

    def _protocol_for(self, value):
        """先按信封版本选受控根；未知版本只报告字段路径，不暴露请求内容。"""
        version = value.get("schemaVersion") if isinstance(value, dict) else None
        if not isinstance(version, str) or version not in self.protocols:
            raise ContractViolation(["schemaVersion"])
        return self.protocols[version]

    def tool_input(self, name, value):
        """白名单与具体输入同时校验；未知工具不能进入 HTTP 边界。"""
        if name not in self.by_name:
            raise ValueError("工具未列入白名单")
        self.validate(self.tools, self.by_name[name]["input"], value)

    def tool_output(self, name, value):
        """校验内部业务输出，保留准备凭证，但不允许缺失真实业务字段。"""
        self.validate(self.tools, self.by_name[name]["output"]["schema"], value)
