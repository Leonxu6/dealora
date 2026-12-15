"""The boss's WhatsApp, through the agent runtime.

`dealora whatsapp` links a spare WhatsApp number to the runtime as one more device (by QR), and the
runtime runs a bridge to it while she works. She writes to the boss from that number, through the
runtime's send function (hermes_bridge); the boss writes to it from their own WhatsApp, and only
their number is let through (WHATSAPP_ALLOWED_USERS). What the boss writes arrives like Telegram's
(phone.py). A spare number, never the boss's own: the bridge is not WhatsApp's official interface,
and WhatsApp may ban a number that uses it.

A message from a number like this has no buttons: a decision lists its options numbered, and the
boss answers with the number. A bare number answers the decision she asked last, as long as she
has sent nothing else of hers since; a reply to a decision's own message answers that one.
"""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Any, Sequence

from . import core, hermes_bridge

LAST = "whatsapp_last"          # meta: {"decision": id} when her last message asked one, else None
ASKED = "whatsapp_asked"        # meta: [message id, decision id] of the decisions she sent
KEEP = 100


class WhatsAppError(Exception):
    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


def boss() -> str:
    """The boss's own number, + and digits, when WhatsApp is bound, else "". (The runtime's config
    keeps it as a bare number.)"""
    digits = bare(core.setting("whatsapp_chat"))
    return f"+{digits}" if digits else ""


def bare(value: Any) -> str:
    """A number or an id without its +, device or @domain: 85291234567."""
    return re.sub(r"[:@].*$", "", str(value or "").strip()).lstrip("+")


def is_boss(source: Any) -> bool:
    """A message from the boss's own number, in its chat with hers (not in a group)."""
    number = bare(boss())
    chat = str(getattr(source, "chat_id", "") or "")
    if not number or str(getattr(source, "chat_type", "") or "dm") != "dm" or chat.endswith("@g.us"):
        return False
    return number in hermes_bridge.whatsapp_aliases(str(getattr(source, "user_id", "") or ""))


# ---------------------------------------------------------------- sending

def send(text: str, *, decision: int | None = None, reply: bool = False) -> str:
    """*text* to the boss; returns the message's id. *decision*: the message asks that decision.
    *reply*: an instant answer to what the boss just did (a command, a chosen option), which leaves
    alone what a bare number answers; any other message (one of hers) ends it."""
    chat = boss()
    if not chat:
        raise WhatsAppError("WhatsApp is not bound")
    sent = hermes_bridge.send_whatsapp(chat, text)
    if not sent.get("ok"):
        raise WhatsAppError(str(sent.get("error") or "not sent"))
    message_id = str(sent.get("message_id") or "")
    if decision is not None or not reply:
        store = core.store()
        store.meta_set(LAST, json.dumps({"decision": decision}))
        if decision is not None and message_id:
            asked = json.loads(store.meta_get(ASKED) or "[]")
            store.meta_set(ASKED, json.dumps((asked + [[message_id, decision]])[-KEEP:]))
    return message_id


def asked_in(event: Any) -> tuple[int | None, bool]:
    """The decision a message from the boss answers, if any: (its id, whether the boss replied to
    the decision's own message)."""
    store = core.store()
    quoted = str(getattr(event, "reply_to_message_id", "") or "")
    if quoted:
        for message_id, decision_id in json.loads(store.meta_get(ASKED) or "[]"):
            if message_id == quoted:
                return int(decision_id), True
        return None, False
    last = json.loads(store.meta_get(LAST) or "{}").get("decision")
    return (int(last) if last is not None else None), False


_NUMBER = re.compile(r"^\s*#?\s*(\d{1,2})\s*[.)。）]?\s*$")


def number(text: str) -> int | None:
    """A message that is only a number ("2", "２", "2."): the number, else None."""
    match = _NUMBER.match(unicodedata.normalize("NFKC", text or ""))
    return int(match.group(1)) if match else None


# ---------------------------------------------------------------- what is sent

_LINK = re.compile(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)")
_CODE = re.compile(r"`[^`\n]+`")
_ITALIC = re.compile(r"(?<![*\w])\*(?=[^\s*])([^*\n]*?[^\s*])\*(?![*\w])")
_BOLD = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*|__(?=\S)(.+?)(?<=\S)__")
_STRIKE = re.compile(r"~~(?=\S)(.+?)(?<=\S)~~")
_HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$")
_BULLET = re.compile(r"^(\s*)[-*+]\s+")


def from_markdown(text: str) -> str:
    """Her answer (written as Markdown for the workbench) in WhatsApp's own markup: *bold*,
    _italic_, ~strike~, headings as bold lines, bullets as •, links as "text (address)" and
    tables as one line per row. Code stays as it is: WhatsApp shows ``` blocks and `code` itself."""
    from .markdown_tables import tables_to_lines

    out, fenced = [], False
    for line in tables_to_lines(text).split("\n"):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        if fenced or line.lstrip().startswith("```"):
            out.append(line)
            continue
        heading = _HEADING.match(line)
        if heading:
            line = f"**{heading.group(1)}**"
        line = _BULLET.sub(lambda m: f"{m.group(1)}• ", line)
        line = _LINK.sub(lambda m: f"{m.group(1)} ({m.group(2)})", line)
        out.append(_inline(line))
    return "\n".join(out)


def _inline(line: str) -> str:
    codes: list[str] = []

    def keep(match: "re.Match[str]") -> str:
        codes.append(match.group(0))
        return f"\x00{len(codes) - 1}\x00"
    line = _CODE.sub(keep, line)
    line = _ITALIC.sub(lambda m: f"_{m.group(1)}_", line)          # before bold: **x** is not italic
    line = _BOLD.sub(lambda m: f"*{m.group(1) or m.group(2)}*", line)
    line = _STRIKE.sub(lambda m: f"~{m.group(1)}~", line)
    return re.sub("\x00(\\d+)\x00", lambda m: codes[int(m.group(1))], line)


def text_of(title: str, body: str = "", footer: str = "") -> str:
    """A message: the title in bold, the body (Markdown, as she writes it), the footer in italics."""
    parts = [f"*{' '.join(title.replace('*', '').split())}*"] if title.strip() else []
    if body.strip():
        parts.append(from_markdown(body.strip()))
    if footer.strip():
        parts.append(f"_{footer.strip()}_")
    return "\n\n".join(parts)


def decision_text(title: str, detail: str, options: Sequence[str], notes: str, footer: str) -> str:
    """A decision: its options numbered after the detail, then her suggestion and the deadline."""
    numbered = "\n".join(f"{n}. {' '.join(str(option).split())}" for n, option in enumerate(options, 1))
    return text_of(title, "\n\n".join(part for part in (detail.strip(), numbered, notes.strip()) if part), footer)
