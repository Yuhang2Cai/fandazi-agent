"""验证第一层精准规则 YAML 的结构校验和整句索引构建。"""

from pathlib import Path
from types import MappingProxyType

import pytest
import yaml

from intent.local_exact_template_loader import load_local_exact_template
from intent.models import INTENT_NAMES


# 最小测试白名单用于验证加载器机制；当前项目完整标签由 INTENT_NAMES 提供。
SUPPORTED_INTENTS = ("greeting", "chitchat", "store_recommendation")


def write_template(tmp_path: Path, payload: dict) -> Path:
    """将测试配置写入临时文件，模拟生产 YAML 加载入口。"""
    path = tmp_path / "local_exact_intents.yaml"
    path.write_text(yaml.safe_dump(payload, allow_unicode=True), encoding="utf-8")
    return path


def valid_payload() -> dict:
    """构造包含规范化版本和少量规则的最小合法配置。"""
    return {
        "version": "local-exact-v1",
        "normalization": {
            "version": "local-exact-normalization-v1",
            "unicode": "NFKC",
            "lowercase_ascii": True,
            "trim_whitespace": True,
            "trim_terminal_punctuation": True,
            "collapse_repeated_punctuation": True,
            "remove_line_breaks": True,
            "remove_emoji": True,
            "strip_html_tags": True,
            "remove_invalid_urls": True,
            "remove_redundant_decorations": True,
        },
        "intents": {
            "greeting": ["你好", "您好"],
            "chitchat": ["随便聊聊", "讲个故事吧"],
        },
    }


def test_loader_builds_immutable_normalized_index(tmp_path):
    """合法规则应规范化后进入只读哈希索引，并保留配置版本。"""
    path = write_template(
        tmp_path,
        {
            **valid_payload(),
            "intents": {"greeting": ["  你好！！！  "]},
        },
    )

    template = load_local_exact_template(path, SUPPORTED_INTENTS)

    assert template.version == "local-exact-v1"
    assert template.normalization_version == "local-exact-normalization-v1"
    assert template.index["你好"] == "greeting"
    assert isinstance(template.index, MappingProxyType)

    with pytest.raises(TypeError):
        template.index["新的规则"] = "greeting"  # type: ignore[index]


def test_project_local_exact_config_loads_with_all_intent_names():
    """项目规则文件应覆盖当前可本地终结的 11 类意图，但不配置 out_of_scope。"""
    template = load_local_exact_template(
        Path("config/local_exact_intents.yaml"),
        INTENT_NAMES,
    )

    assert template.version == "group-buying-local-exact-v3"
    # 只统计当前团购配置；旧餐饮基线文件不进入这 1120 条交付规模。
    assert len(template.index) == 1120
    assert "out_of_scope" not in template.index.values()


@pytest.mark.parametrize("version", ["group-buying-local-exact-v1", "group-buying-local-exact-v2", "group-buying-local-exact-v3"])
def test_loader_supports_original_and_short_greeting_extension_versions(tmp_path, version):
    """原版本可供离线复核，新版本可供当前加载；两者必须共用原有规范化与冲突检查。"""
    payload = {**valid_payload(), "version": version}
    template = load_local_exact_template(write_template(tmp_path, payload), SUPPORTED_INTENTS)

    assert template.version == version
    assert template.normalization_version == "local-exact-normalization-v1"
    assert template.index["你好"] == "greeting"


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda data: data["intents"].update({"unknown": ["未知"]}), "未知意图"),
        (lambda data: data["intents"].update({"out_of_scope": ["帮我修电脑"]}), "out_of_scope"),
        (lambda data: data["intents"].update({"greeting": ["   "]}), "空文案"),
        (lambda data: data.update({"unsupported": True}), "非法字段"),
        (lambda data: data.update({"version": "local-exact-v2"}), "版本"),
        (
            lambda data: data["intents"].update(
                {"greeting": ["你好", "  你好！！！  "]}
            ),
            "重复",
        ),
        (
            lambda data: data["intents"].update(
                {"greeting": ["你好"], "chitchat": ["你好"]}
            ),
            "冲突",
        ),
        (
            lambda data: data["intents"].update(
                {"greeting": ["你好 https://example.com"]}
            ),
            "有损",
        ),
    ],
)
def test_loader_rejects_invalid_configuration(tmp_path, change, message):
    """任一规则配置异常都必须整体拒绝，不能留下部分可用索引。"""
    payload = valid_payload()
    change(payload)

    with pytest.raises(ValueError, match=message):
        load_local_exact_template(write_template(tmp_path, payload), SUPPORTED_INTENTS)


def test_loader_rejects_empty_intents(tmp_path):
    """空规则表不能被当作成功加载，避免第一层静默失效。"""
    payload = valid_payload()
    payload["intents"] = {}

    with pytest.raises(ValueError, match="intents"):
        load_local_exact_template(write_template(tmp_path, payload), SUPPORTED_INTENTS)


def test_loader_rejects_unsupported_normalization_settings(tmp_path):
    """规范化配置必须与实现版本一致，防止 YAML 声明和代码行为漂移。"""
    payload = valid_payload()
    payload["normalization"]["unicode"] = "NFD"

    with pytest.raises(ValueError, match="unicode"):
        load_local_exact_template(write_template(tmp_path, payload), SUPPORTED_INTENTS)
