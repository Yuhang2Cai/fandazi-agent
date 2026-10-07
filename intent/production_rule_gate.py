"""生产规则审批门槛：按真实文件摘要绑定人工记录，默认影子匹配不会终结请求。"""
import hashlib
import json
from datetime import date
from pathlib import Path
from utils.logger_handler import logger


class ProductionRuleGate:
    """包装现有整句规则；审批来自部署者受控文件，不接受聊天或布尔环境变量批准。"""
    def __init__(self, classifier, rule_path: Path, approval_path: Path | None = None):
        """一次加载审批并核对规则摘要/规范化版本；任何异常保持影子模式。"""
        self.classifier = classifier
        self.approved = False
        self.shadow_intent = None
        self.last_failure_reason = "human_approval_required"
        if approval_path is None:
            return
        try:
            approval = json.loads(approval_path.read_text(encoding="utf-8-sig"))
            # 摘要包含规范化配置与全部文案；任何规则修改必须重新人工批准。
            self.approved = (approval.get("schemaVersion") == "1"
                and approval.get("decision") == "approved"
                and isinstance(approval.get("reviewedBy"), str) and bool(approval["reviewedBy"].strip())
                and date.fromisoformat(approval["reviewedAt"]) <= date.today()
                and approval.get("normalizationVersion") == "local-exact-normalization-v1"
                and approval.get("ruleSha256") == hashlib.sha256(rule_path.read_bytes()).hexdigest())
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            logger.warning("生产本地规则审批无效，保持影子模式")

    def classify(self, query):
        """保留影子意图统计但不返回候选；审批有效时才允许原规则确定性终结。"""
        result = self.classifier.classify(query)
        self.shadow_intent = result.intent if result else None
        self.last_failure_reason = self.classifier.last_failure_reason if self.approved else "human_approval_required"
        if not self.approved:
            # 仅记录意图，不输出原输入、审批者身份或模型敏感字段。
            logger.info("第一层生产影子匹配 intent=%s reason=human_approval_required", self.shadow_intent)
        return result if self.approved else None
