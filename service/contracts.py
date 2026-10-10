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
        """一次性读取两份 YAML；运行期间不随用户输入动态修改白名单。"""
        self.protocol = self._load("agent-protocol-v2.yaml", "2.0")
        # 两份完整 Schema 分别固定版本，禁止通过拓宽旧 context 获得新来源权限。
        self.protocols = {"2.0": self.protocol, "2.1": self._load("agent-protocol-v2.1.yaml", "2.1")}
        self.tools = self._load("agent-tools-v1.yaml")
        self.by_name = {item["name"]: item for item in self.tools["tools"]}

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
