"""实现第一层精准意图规则使用的安全文本清洗。

本模块只处理可以明确判断为展示噪声的内容，例如全半角差异、连续空白、emoji
和安全 HTML 展示标签。只要输入中可能包含业务参数或无法可靠解析的结构，就通过
``lossy_cleanup`` 阻止第一层继续做整句命中，把判断交给后续模型层。
"""

from dataclasses import dataclass
from html.parser import HTMLParser
import re
import unicodedata
from urllib.parse import urlparse


@dataclass(frozen=True)
class CleaningResult:
    """保存清洗后的文本、可审计事件和是否应该跳过第一层。"""

    normalized_query: str
    cleaning_events: tuple[str, ...]
    lossy_cleanup: bool


_HTML_TAG_RE = re.compile(r"<[^>]*>")
_URL_TOKEN_RE = re.compile(r"(?<!\S)(?:https?://|www\.)\S*", re.IGNORECASE)
_CONTROL_WHITESPACE_RE = re.compile(r"[\r\n\t\f\v]+")
_WHITESPACE_RE = re.compile(r"\s+")
_REPEATED_PUNCTUATION_RE = re.compile(
    r"([，。！？、：；,.!?;:])\1+"
)
_TERMINAL_PUNCTUATION_RE = re.compile(r"[，。！？、：；,.!?;:]+$")
_EDGE_DECORATION_RE = re.compile(r"^[~*]{2,}|[~*]{2,}$")

_SAFE_HTML_TAGS = frozenset({"b", "strong", "i", "em", "u", "span", "br"})
_DANGEROUS_HTML_TAGS = frozenset(
    {
        "a",
        "audio",
        "embed",
        "form",
        "iframe",
        "img",
        "link",
        "meta",
        "object",
        "script",
        "style",
        "video",
    }
)


class _SafeHTMLParser(HTMLParser):
    """提取安全展示标签中的可见文本，并拒绝携带行为或链接的标签。"""

    def __init__(self) -> None:
        # 开启实体转换，使 ``&nbsp;`` 等展示实体先转换为可继续规范化的文本。
        super().__init__(convert_charrefs=True)
        self.visible_parts: list[str] = []
        self.open_tags: list[str] = []
        self.has_html = False
        self.is_unsafe = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """处理开始标签；带属性的标签不作为安全展示标签放行。"""
        self.has_html = True
        normalized_tag = tag.lower()

        # 链接、脚本和媒体等标签可能携带业务信息或执行行为，必须放弃本地命中。
        if normalized_tag in _DANGEROUS_HTML_TAGS:
            self.is_unsafe = True
        elif normalized_tag not in _SAFE_HTML_TAGS or attrs:
            self.is_unsafe = True

        # ``br`` 没有可见文本，用空格保持标签前后的词边界。
        if normalized_tag == "br" and not attrs:
            self.visible_parts.append(" ")
        elif normalized_tag not in _DANGEROUS_HTML_TAGS:
            self.open_tags.append(normalized_tag)

    def handle_startendtag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        """处理自闭合标签，并沿用开始标签的安全判断。"""
        self.handle_starttag(tag, attrs)
        normalized_tag = tag.lower()
        if normalized_tag in self.open_tags:
            self.open_tags.pop()

    def handle_endtag(self, tag: str) -> None:
        """检查结束标签是否与安全开始标签成对出现。"""
        self.has_html = True
        normalized_tag = tag.lower()
        if normalized_tag not in _SAFE_HTML_TAGS:
            self.is_unsafe = True
            return
        if not self.open_tags or self.open_tags[-1] != normalized_tag:
            self.is_unsafe = True
            return
        self.open_tags.pop()

    def handle_data(self, data: str) -> None:
        """保留标签外和安全展示标签内的可见文本。"""
        self.visible_parts.append(data)

    def handle_comment(self, data: str) -> None:
        """忽略 HTML 注释；注释本身不属于用户可见文本。"""
        self.has_html = True


def _strip_safe_html(text: str) -> tuple[str, bool, bool]:
    """移除安全展示标签，并返回文本、是否发现 HTML、是否存在风险。"""
    parser = _SafeHTMLParser()
    try:
        parser.feed(text)
        parser.close()
    except Exception:
        # 解析器异常意味着无法证明清洗结果保持语义，必须走模型层。
        return text, True, True

    # 未闭合或嵌套顺序错误的标签不能被当作安全展示标签处理。
    if parser.open_tags:
        parser.is_unsafe = True
    if _HTML_TAG_RE.search(text) and not parser.has_html:
        parser.is_unsafe = True
    return "".join(parser.visible_parts), parser.has_html, parser.is_unsafe


def _is_emoji(character: str) -> bool:
    """判断常见 emoji、肤色修饰符和组合控制字符。"""
    codepoint = ord(character)
    return (
        0x1F000 <= codepoint <= 0x1FAFF
        or 0x2600 <= codepoint <= 0x27BF
        or 0x2300 <= codepoint <= 0x23FF
        or 0xFE00 <= codepoint <= 0xFE0F
        or 0x1F3FB <= codepoint <= 0x1F3FF
        or codepoint == 0x200D
    )


def _remove_emoji(text: str) -> tuple[str, bool]:
    """移除 emoji 图形及其组合控制符，不改变中英文和数字。"""
    cleaned = "".join(character for character in text if not _is_emoji(character))
    return cleaned, cleaned != text


def _is_valid_url(token: str) -> bool:
    """判断 URL 片段是否足以被可靠解析为真实链接。"""
    candidate = token.rstrip(".,!?;:)]}>")
    parsed = urlparse(candidate)
    if parsed.scheme.lower() in {"http", "https"} and bool(parsed.netloc):
        return True
    return candidate.lower().startswith("www.") and "." in candidate[4:]


def _handle_url_noise(text: str) -> tuple[str, bool, bool, str | None]:
    """处理 URL 片段，并区分可确认的链接与可确认的无效复制噪声。"""
    matched = list(_URL_TOKEN_RE.finditer(text))
    if not matched:
        return text, False, False, None

    # 合法链接可能携带店铺、订单或筛选参数，保留原文但禁止第一层终结。
    if any(_is_valid_url(match.group(0)) for match in matched):
        return text, True, True, "detected_valid_url"

    # 独立的 ``http://``、``www.`` 等明显无效片段可以移除，但仍然标记有损，
    # 因为系统无法证明用户是否有意输入该内容。
    cleaned = _URL_TOKEN_RE.sub(" ", text)
    return cleaned, True, True, "removed_invalid_url_noise"


def _handle_decorations(text: str) -> tuple[str, bool, bool]:
    """移除边界装饰符号，并拒绝正文内部可能有语义的波浪线和星号。"""
    cleaned = _EDGE_DECORATION_RE.sub("", text)
    changed = cleaned != text

    # 边界之外仍存在符号时，不能猜测其是否表示金额、订单号或 Markdown 语义。
    has_ambiguous_symbol = bool(re.search(r"[~*]", cleaned))
    return cleaned, changed, has_ambiguous_symbol


def normalize_for_exact_match(query: str) -> CleaningResult:
    """按固定顺序清洗输入，并在语义可能丢失时返回有损标记。

    参数:
        query: 用户原始输入，必须是字符串。

    返回:
        ``CleaningResult``，其中有损结果不能交给第一层整句哈希查询。
    """
    events: list[str] = []
    lossy_cleanup = False

    # 输入类型或空白内容无法形成可审核的整句，直接阻止本地分类。
    if not isinstance(query, str) or not query.strip():
        return CleaningResult("", ("invalid_input",), True)

    text = unicodedata.normalize("NFKC", query)
    if text != query:
        events.append("normalized_nfkc")

    # 先将换行和控制空白转为空格，避免日志、哈希键和模型输入被隐式截断。
    text, changed = _CONTROL_WHITESPACE_RE.subn(" ", text)
    if changed:
        events.append("removed_control_whitespace")

    # 结构化解析 HTML；危险标签和未闭合标签只产生有损标记，不继续本地命中。
    text, had_html, unsafe_html = _strip_safe_html(text)
    if had_html:
        events.append("stripped_safe_html")
    if unsafe_html:
        events.append("unsafe_html")
        lossy_cleanup = True

    # URL 在 HTML 之后检查，避免把 href 属性中的链接当作普通文本处理。
    text, had_url, url_lossy, url_event = _handle_url_noise(text)
    if had_url and url_event:
        events.append(url_event)
    lossy_cleanup = lossy_cleanup or url_lossy

    text, emoji_removed = _remove_emoji(text)
    if emoji_removed:
        events.append("removed_emoji")

    collapsed = _REPEATED_PUNCTUATION_RE.sub(r"\1", text)
    if collapsed != text:
        events.append("collapsed_punctuation")
    text = collapsed

    text, decorations_removed, ambiguous_decorations = _handle_decorations(text)
    if decorations_removed:
        events.append("removed_edge_decorations")
    if ambiguous_decorations:
        events.append("ambiguous_decorations")
        lossy_cleanup = True

    lowercased = text.lower()
    if lowercased != text:
        events.append("lowercased_ascii")
    text = lowercased

    stripped_text = text.strip()
    edge_whitespace_changed = stripped_text != text
    text, whitespace_changed = _WHITESPACE_RE.subn(" ", stripped_text)
    if whitespace_changed or edge_whitespace_changed:
        events.append("collapsed_whitespace")

    trimmed = _TERMINAL_PUNCTUATION_RE.sub("", text).strip()
    if trimmed != text:
        events.append("trimmed_terminal_punctuation")
    text = trimmed

    # 清洗后没有可供精确匹配的正文时，不能将空文本映射到任何意图。
    if not text:
        events.append("empty_after_cleanup")
        lossy_cleanup = True

    # 清洗事件按首次发生顺序去重，保证审计结果稳定且便于统计。
    unique_events = tuple(dict.fromkeys(events))
    return CleaningResult(text, unique_events, lossy_cleanup)
