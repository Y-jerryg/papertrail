"""What a person sees on a page without opening anything (build step 12B, acceptance 2). Test code only.

:func:`first_screen` walks the element tree of a Streamlit ``AppTest`` run and returns every visible text:
headings, paragraphs, captions, alerts, widget labels and their options, button and link labels, metric
values, table headers and cells, code blocks, the text of HTML blocks, tab labels (every tab counts: a tab is
one click away and is not "Details") and the labels of collapsed expanders, status boxes and popovers. What
is inside a collapsed expander, a collapsed status box or a popover is left out: that is "Details". Tooltips
(``help=``) are left out too.
"""

from __future__ import annotations

import html
import re
from typing import Any

from streamlit.testing.v1 import AppTest
from streamlit.testing.v1.element_tree import Block

TEXT_TYPES = {
    "markdown",
    "caption",
    "title",
    "header",
    "subheader",
    "text",
    "code",
    "info",
    "warning",
    "error",
    "success",
    "toast",
    "json",
    "latex",
}
OPTION_TYPES = {"selectbox", "radio", "select_slider", "multiselect", "button_group"}
VALUE_TYPES = {"text_input", "text_area"}
TAG_RE = re.compile(r"<[^>]*>")


def html_text(body: str) -> str:
    """The text of an HTML block (tags and their attributes removed, entities decoded)."""
    return html.unescape(TAG_RE.sub(" ", body))


def _expanded(node: Block) -> bool:
    return bool(getattr(node.proto, "expanded", False))


def _popover_label(node: Block) -> str:
    popover = getattr(node.proto, "popover", None)
    return str(getattr(popover, "label", "")) if popover is not None else ""


def _element_texts(node: Any) -> list[str]:
    kind = getattr(node, "type", "")
    out: list[str] = []
    label = getattr(node, "label", None)
    if isinstance(label, str) and label:
        out.append(label)
    if kind in TEXT_TYPES:
        out.append(str(node.value))
    elif kind == "html":
        out.append(html_text(str(node.value)))
    elif kind == "metric":
        out.append(str(node.value))
    elif kind in ("dataframe", "table", "arrow_data_frame", "arrow_table"):
        frame = node.value
        out.extend(str(column) for column in frame.columns)
        out.extend(str(cell) for row in frame.itertuples(index=False) for cell in row)
    elif kind in OPTION_TYPES:
        out.extend(str(option) for option in getattr(node, "options", []))
    elif kind in VALUE_TYPES:
        out.append(str(node.value or ""))
        out.append(str(getattr(node.proto, "placeholder", "") or ""))
    elif kind in ("arrow_vega_lite_chart", "vega_lite_chart"):
        out.append(str(getattr(node.proto, "spec", "")))
    return [text for text in out if text]


def _walk(node: Any, out: list[str]) -> None:
    if not isinstance(node, Block):
        out.extend(_element_texts(node))
        return
    if node.type in ("expander", "status"):
        out.append(str(getattr(node, "label", "")))
        if not _expanded(node):
            return
    elif node.type == "popover":
        out.append(_popover_label(node))
        return
    elif node.type == "tab":
        out.append(str(getattr(node, "label", "")))
    for child in node.children.values():
        _walk(child, out)


def first_screen(at: AppTest, *, sidebar: bool = True) -> list[str]:
    """Every text visible on the page as drawn (main area, and the sidebar unless ``sidebar`` is False)."""
    out: list[str] = []
    _walk(at.main, out)
    if sidebar:
        _walk(at.sidebar, out)
    return [text for text in out if text.strip()]


def first_screen_text(at: AppTest, *, sidebar: bool = True) -> str:
    return "\n".join(first_screen(at, sidebar=sidebar))


#: What must not be on a first screen (STEP_12B acceptance 2): the developer's words, and raw version ids.
FORBIDDEN_WORDS = ("--auto", "breakpoint", "scan_text@", "class_probabilities", "report.json")
#: "chain" as a word of the interface ("chain O", "revision chain"); "blockchain" and "on-chain" in a paper's
#: own text are not that word.
CHAIN_RE = re.compile(r"(?<![\w-])chains?\b", re.IGNORECASE)
#: Raw version ids: v0, O-v1, H-v2, human-v3, R5-v1 (not "v0.21", a software version in a paper's text).
VERSION_ID_RE = re.compile(r"(?<![\w-])(?:v0|[A-Za-z][A-Za-z0-9]*-v[1-9]\d*)(?![\w-]|\.\d)")


def forbidden_on(texts: list[str]) -> list[str]:
    """Every forbidden word or raw version id found in ``texts``, with the text around it."""
    found: list[str] = []
    for text in texts:
        for word in FORBIDDEN_WORDS:
            index = text.find(word)
            if index >= 0:
                found.append(f"{word!r} in: ...{text[max(0, index - 60) : index + 60]}...")
        for pattern in (CHAIN_RE, VERSION_ID_RE):
            for match in pattern.finditer(text):
                start = max(0, match.start() - 60)
                found.append(f"{match.group(0)!r} in: ...{text[start : match.end() + 60]}...")
    return found
