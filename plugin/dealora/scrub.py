"""What the boss should not have to read in the employee's replies: internal ids, and the
system's own word for the helpers she hands work to.

Her job description tells her not to write them; this is the safety net behind it. It is applied
to the final reply of a turn in the main session, and only to plain text: code, links and the
workbench's card directives are left as they are. Tool calls and tool results are never touched.
"""

from __future__ import annotations

import json
import re
from typing import Any

from . import jobview

_KEEP = re.compile(r"(```[\s\S]*?```|`[^`\n]*`|::[a-z]+\{[^}\n]*\}|https?://[^\s）)」】]+|[\w.+-]+@[\w-]+\.[\w.-]+)")
_ORDER = re.compile(r"[\[【]?\s*(?:派工[单單]\s*(?:编号|編號)?\s*[:：]?\s*)?\b(t_[0-9a-f]{8})\b\s*[\]】]?")
_ID_NOTE = re.compile(r"(?:客[户戶][库庫]\s*)?\bid\s*[=＝:：]\s*\d+\s*[，,、；;]?\s*", re.I)
_NUMBER = re.compile(r"(?<![\w&/])#\d+\b[ \t]?")
_SLUG_NOTE = re.compile(r"[（(]\s*(?:公司)?(?:代[号號]|slug)?\s*[:：]?\s*([a-z0-9]+(?:-[a-z0-9]+)+)\s*[)）]")
_SLUG = re.compile(r"(?<![\w./@:%-])([a-z0-9]+(?:-[a-z0-9]+)+)(?![\w/@-]|\.\w)")
# How the system names her helpers to her. To the boss they are work she has handed out.
_HELPER = re.compile(r"子\s*(?:agent|Agent|AGENT|代理)(?:\s*[们們])?[ \t]*")
_EMPTY = re.compile(r"[（(]\s*[，,、；;]?\s*[)）]|[【\[]\s*[】\]]")
_OPENING = re.compile(r"([（(])\s*[，,、；;]\s*")
_CLOSING = re.compile(r"\s*[，,、；;]\s*([)）])")


def _plain(store: Any, text: str) -> str:
    def order(match: re.Match[str]) -> str:
        row = store.work_order_get(match.group(1))
        name = (row.get("title") or jobview.plain_title(row.get("goal"))) if row else ""
        return f"「{name}」" if name else ""

    def slug_note(match: re.Match[str]) -> str:
        return "" if store.get_company(match.group(1)) else match.group(0)

    def slug(match: re.Match[str]) -> str:
        company = store.get_company(match.group(1))
        return company["name"] if company and company.get("slug") == match.group(1) else match.group(0)

    text = _ORDER.sub(order, text)
    text = _ID_NOTE.sub("", text)
    text = _SLUG_NOTE.sub(slug_note, text)
    text = _SLUG.sub(slug, text)
    text = _NUMBER.sub("", text)
    text = _HELPER.sub("派出的工作", text)
    text = _OPENING.sub(r"\1", _CLOSING.sub(r"\1", text))
    return _EMPTY.sub("", text)


def for_boss(store: Any, text: str) -> str:
    """The reply with internal ids taken out: a job's id becomes its title, a company's code its
    name, and record numbers (#68, id=77) are dropped."""
    if not text:
        return text
    parts = _KEEP.split(text)
    return "".join(part if index % 2 else _plain(store, part) for index, part in enumerate(parts))


def card_for(tool_name: str, result: Any) -> str | None:
    """The card directive for a report made or a question asked, from what the tool returned."""
    try:
        data = json.loads(result) if isinstance(result, str) else result
    except ValueError:
        return None
    if not isinstance(data, dict) or data.get("error"):
        return None
    if tool_name == "report_to_boss" and data.get("report_id"):
        return f'::report{{id="{data["report_id"]}"}}'
    if tool_name == "decision_ask" and data.get("decision_id"):
        return f'::decision{{id="{data["decision_id"]}"}}'
    return None
