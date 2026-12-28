"""Telegram, the boss's channel: the Bot API calls the plugin makes, and what it sends.

The plugin only sends (sendMessage, answerCallbackQuery, getMe). Receiving is the agent runtime's:
its Telegram adapter long-polls the bot and hands each message to the plugin's hooks. Nothing
here polls, so the two never compete for the bot's updates. (The setup wizard polls once, before
the bot is switched on in the runtime, to learn who the boss is: see employee/telegrambind.py.)

The bot token is TELEGRAM_BOT_TOKEN in the profile's .env; the boss's chat is the plugin setting
telegram_chat. Where Telegram is blocked, TELEGRAM_PROXY (an http:// or https:// proxy, in the same
.env, which the runtime's adapter reads too) carries these calls; otherwise the environment's
HTTPS_PROXY applies. Standard library only.
"""

from __future__ import annotations

import html
import json
import logging
import re
import socket
import ssl
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

logger = logging.getLogger(__name__)

API = "https://api.telegram.org"
TOKEN_ENV = "TELEGRAM_BOT_TOKEN"
LIMIT = 4096                       # Telegram's limit for one message
BUTTON = 60                        # what one button shows; a longer text is cut (label)
TIMEOUT = 20
DECISION_PREFIX = "dealora:d:"     # callback data of a decision's button: dealora:d:<decision id>:<option>
PROXY_ENV = "TELEGRAM_PROXY"
PROXY = ""                         # set from the profile's .env when the plugin loads (use_proxy)


class TelegramError(Exception):
    """kind: auth (the token is refused), blocked (the boss blocked the bot or never wrote to it),
    conflict (another program polls this bot), rate (too many messages just now), connect,
    timeout, other."""

    def __init__(self, kind: str, detail: str, retry_after: Optional[int] = None):
        super().__init__(f"{kind}: {detail}")
        self.kind, self.detail, self.retry_after = kind, detail, retry_after


def call(token: str, method: str, params: Optional[Dict[str, Any]] = None, timeout: float = TIMEOUT) -> Any:
    """One Bot API call; its result, or TelegramError. The environment's proxy settings apply."""
    if not token:
        raise TelegramError("auth", "no bot token")
    request = urllib.request.Request(f"{API}/bot{token}/{method}", data=json.dumps(params or {}).encode(),
                                     headers={"Content-Type": "application/json"})
    try:
        with _opener().open(request, timeout=timeout) as answer:
            body = json.loads(answer.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read().decode() or "{}")
        except ValueError:
            body = {"description": f"HTTP {exc.code}"}
        raise _error(exc.code, body) from None
    except (socket.timeout, TimeoutError):
        raise TelegramError("timeout", f"no answer from api.telegram.org within {timeout:g} seconds") from None
    except urllib.error.URLError as exc:
        reason = exc.reason
        if isinstance(reason, (socket.timeout, TimeoutError)):
            raise TelegramError("timeout", f"no answer from api.telegram.org within {timeout:g} seconds") from None
        raise TelegramError("connect", str(reason)) from None
    except (OSError, ValueError) as exc:
        raise TelegramError("connect", str(exc)) from None
    if not body.get("ok"):
        raise _error(int(body.get("error_code") or 0), body)
    return body.get("result")


def use_proxy(value: Optional[str]) -> None:
    """Telegram's own proxy (TELEGRAM_PROXY), or none to use the environment's."""
    global PROXY
    PROXY = (value or "").strip()


def _opener() -> urllib.request.OpenerDirector:
    handlers: List[Any] = [urllib.request.HTTPSHandler(context=ssl.create_default_context())]
    if PROXY:
        if PROXY.split("://", 1)[0].lower() in ("http", "https"):
            handlers.append(urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}))
        else:
            logger.warning("dealora: %s=%s is not an http(s) proxy; using the environment's", PROXY_ENV, PROXY)
    return urllib.request.build_opener(*handlers)


def _error(code: int, body: Dict[str, Any]) -> TelegramError:
    detail = str(body.get("description") or f"HTTP {code}")[:300]
    if code in (401, 404):                         # 404: the token's form is wrong
        return TelegramError("auth", detail)
    if code == 403:
        return TelegramError("blocked", detail)
    if code == 409:
        return TelegramError("conflict", detail)
    if code == 429:
        return TelegramError("rate", detail, retry_after=int((body.get("parameters") or {}).get("retry_after") or 5))
    return TelegramError("other", detail)


def token_of(home: Path) -> str:
    from .envfile import read_env_file
    return read_env_file(home / ".env").get(TOKEN_ENV, "").strip()


def proxy_of(home: Path) -> str:
    from .envfile import read_env_file
    return read_env_file(home / ".env").get(PROXY_ENV, "").strip()


def set_menu(token: str, chat: str, commands: Sequence[tuple], timeout: float = TIMEOUT) -> None:
    """The commands Telegram lists for the boss's chat. Scoped to that chat, so it wins over
    whatever list the runtime sets for every chat."""
    call(token, "setMyCommands", {"commands": [{"command": name, "description": text[:256]} for name, text in commands],
                                  "scope": {"type": "chat", "chat_id": chat}}, timeout=timeout)


# ---------------------------------------------------------------- what is sent

def _fit(text: str, room: int) -> str:
    """*text* escaped for Telegram's HTML, cut (with …) to at most *room* characters."""
    escaped = html.escape(text, quote=False)
    if len(escaped) <= room:
        return escaped
    cut = min(len(text), room)
    while cut > 0 and len(html.escape(text[:cut], quote=False)) > room - 1:
        cut = int(cut * 0.9)
    return html.escape(text[:cut].rstrip(), quote=False) + "…"


def text_of(title: str, body: str = "", footer: str = "") -> str:
    """A message in Telegram's HTML: the title in bold, then the body, cut to fit one message."""
    parts = [f"<b>{_fit(title.strip(), 300)}</b>"] if title.strip() else []
    tail = f"<i>{_fit(footer.strip(), 300)}</i>" if footer.strip() else ""
    room = LIMIT - sum(len(part) + 2 for part in parts) - (len(tail) + 2 if tail else 0)
    if body.strip():
        parts.append(_fit(body.strip(), room))
    if tail:
        parts.append(tail)
    return "\n\n".join(parts)


def keyboard(rows: Sequence[Sequence[Dict[str, str]]]) -> Dict[str, Any]:
    return {"inline_keyboard": [list(row) for row in rows]}


def label(text: str, room: int = BUTTON) -> str:
    """*text* on one line for a button: whole when it fits, else cut (with …) at the last word
    that fits; text without spaces, such as Chinese, is cut where the room ends."""
    text = " ".join(str(text).split())
    if len(text) <= room:
        return text
    cut = text[:room - 1]
    if text[room - 1] != " " and " " in cut[room // 2:]:
        cut = cut[:cut.rindex(" ")]
    return cut.rstrip(" ,;:—–-") + "…"


def _too_long(options: Sequence[str]) -> bool:
    return any(len(" ".join(str(option).split())) > BUTTON for option in options)


def options_in_full(options: Sequence[str]) -> str:
    """The options numbered, for a decision's message, when one is too long for its button
    (decision_buttons numbers the buttons then); "" when every option fits."""
    if not _too_long(options):
        return ""
    return "\n".join(f"{n}. {' '.join(str(option).split())}" for n, option in enumerate(options, 1))


def decision_buttons(decision_id: int, options: Sequence[str]) -> Dict[str, Any]:
    """One button per option, one per row (long options stay readable). When an option is too long
    for its button, the buttons are numbered, to match the options listed in the message."""
    numbered = _too_long(options)
    return keyboard([[{"text": label(f"{index + 1}. {option}" if numbered else option),
                       "callback_data": f"{DECISION_PREFIX}{decision_id}:{index}"}]
                     for index, option in enumerate(options)])


def parse_decision_button(data: str) -> Optional[tuple]:
    """(decision id, option index) from a decision button's callback data, else None."""
    if not data.startswith(DECISION_PREFIX):
        return None
    try:
        decision_id, index = data[len(DECISION_PREFIX):].split(":")
        return int(decision_id), int(index)
    except ValueError:
        return None


def send(token: str, chat: str, text: str, buttons: Optional[Dict[str, Any]] = None,
         timeout: float = TIMEOUT) -> Dict[str, Any]:
    params: Dict[str, Any] = {"chat_id": chat, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}
    if buttons:
        params["reply_markup"] = buttons
    return call(token, "sendMessage", params, timeout=timeout)


_LINK = re.compile(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)")
_BOLD = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*|__(?=\S)(.+?)(?<=\S)__")
_CODE = re.compile(r"`([^`\n]+)`")
_HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$")
_BULLET = re.compile(r"^(\s*)[-*+]\s+")


def from_markdown(text: str) -> str:
    """Her answer (written as Markdown for the workbench) in Telegram's HTML: bold, code, links,
    headings as bold lines, bullets as • and tables as one line per row. Fenced code stays as
    it is, escaped."""
    from .markdown_tables import tables_to_lines

    out, fenced = [], False
    for line in tables_to_lines(text).split("\n"):
        if line.lstrip().startswith("```"):
            fenced = not fenced
            continue
        if fenced:
            out.append(html.escape(line, quote=False))
            continue
        heading = _HEADING.match(line)
        if heading:
            line = f"**{heading.group(1)}**"
        line = _BULLET.sub(lambda m: f"{m.group(1)}• ", line)
        pieces, last = [], 0
        for match in _LINK.finditer(line):            # links first: their text is escaped, the address quoted
            pieces.append(_inline(line[last:match.start()]))
            pieces.append(f'<a href="{html.escape(match.group(2), quote=True)}">{_inline(match.group(1))}</a>')
            last = match.end()
        pieces.append(_inline(line[last:]))
        out.append("".join(pieces))
    return "\n".join(out)


def _inline(text: str) -> str:
    codes: List[str] = []

    def keep(match: "re.Match[str]") -> str:
        codes.append(f"<code>{html.escape(match.group(1), quote=False)}</code>")
        return f"\x00{len(codes) - 1}\x00"
    text = html.escape(_CODE.sub(keep, text), quote=False)
    text = _BOLD.sub(lambda m: f"<b>{m.group(1) or m.group(2)}</b>", text)
    return re.sub("\x00(\\d+)\x00", lambda m: codes[int(m.group(1))], text)


def send_answer(token: str, chat: str, text: str, timeout: float = TIMEOUT) -> List[Dict[str, Any]]:
    """Her answer: formatted from its Markdown, in as many messages as it needs; a piece Telegram
    will not take formatted goes as plain text."""
    sent = []
    for piece in _pieces(text.strip() or "…", LIMIT - 600):          # room for the tags
        formatted = from_markdown(piece)
        try:
            if len(formatted) > LIMIT:
                raise TelegramError("other", "too long once formatted")
            sent.append(call(token, "sendMessage", {"chat_id": chat, "text": formatted, "parse_mode": "HTML",
                                                    "disable_web_page_preview": True}, timeout=timeout))
        except TelegramError as exc:
            if exc.kind != "other":
                raise
            sent.extend(send_plain(token, chat, piece, timeout=timeout))
    return sent


def _pieces(text: str, size: int) -> List[str]:
    pieces = []
    while text:
        piece, text = text[:size], text[size:]
        if text and "\n" in piece[size // 2:]:
            cut = piece.rindex("\n")
            piece, text = piece[:cut], piece[cut + 1:] + text
        pieces.append(piece)
    return pieces


def send_plain(token: str, chat: str, text: str, timeout: float = TIMEOUT) -> List[Dict[str, Any]]:
    """Text as written (her answers): no markup, split into as many messages as it needs."""
    return [call(token, "sendMessage", {"chat_id": chat, "text": piece, "disable_web_page_preview": True}, timeout=timeout)
            for piece in _pieces(text.strip() or "…", LIMIT)]


def answer_button(token: str, callback_id: str, text: str = "") -> None:
    """Stop the button's spinner (and show *text* briefly). Failures do not matter."""
    try:
        call(token, "answerCallbackQuery", {"callback_query_id": callback_id, "text": text[:200]}, timeout=10)
    except TelegramError:
        logger.debug("dealora: answerCallbackQuery failed", exc_info=True)
