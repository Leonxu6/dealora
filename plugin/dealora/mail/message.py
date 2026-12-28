"""Mail as it goes out (one plain-text message in the owner's name) and as it comes in (what a
stored email needs from the raw message: addresses, threading headers, the text, attachments,
and whether it is an automatic reply or a bounce).

Standard library only.
"""

from __future__ import annotations

import email
import email.parser
import email.policy
import re
from dataclasses import dataclass, field
from email.message import EmailMessage, Message
from email.utils import formataddr, formatdate, getaddresses, make_msgid, parseaddr
from html.parser import HTMLParser
from typing import Any

MESSAGE_ID = re.compile(r"<[^<>\s]+>")


# ---------------------------------------------------------------- outgoing

def compose(*, from_addr: str, from_name: str, to: str, subject: str, body: str,
            signature: str = "", in_reply_to: str | None = None, references: list[str] | None = None,
            reply_to: str | None = None, date: str | None = None) -> EmailMessage:
    """One outgoing message, plain text, in the owner's name. Nothing in it says who typed it:
    no mailer header, no marker. The signature is added unless the body already ends with it."""
    msg = EmailMessage(policy=email.policy.SMTP)
    msg["From"] = formataddr((from_name, from_addr)) if from_name else from_addr
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = date or formatdate(localtime=True)
    domain = from_addr.rsplit("@", 1)[-1] if "@" in from_addr else None
    msg["Message-ID"] = make_msgid(domain=domain)
    if reply_to:
        msg["Reply-To"] = reply_to
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        chain = [ref for ref in (references or []) if ref != in_reply_to] + [in_reply_to]
        msg["References"] = " ".join(chain[-20:])
    msg.set_content(with_signature(body, signature), charset="utf-8")
    return msg


def with_signature(body: str, signature: str) -> str:
    body = (body or "").rstrip()
    signature = (signature or "").strip()
    if not signature:
        return body + "\n"
    squashed = lambda text: re.sub(r"\s+", "", text)  # noqa: E731
    if squashed(body).endswith(squashed(signature)):
        return body + "\n"
    return f"{body}\n\n{signature}\n"


# ---------------------------------------------------------------- incoming

@dataclass
class Incoming:
    message_id: str = ""
    in_reply_to: str = ""
    references: list[str] = field(default_factory=list)
    from_addr: str = ""
    from_name: str = ""
    reply_to: str = ""
    to: list[str] = field(default_factory=list)
    to_names: list[str] = field(default_factory=list)
    cc: list[str] = field(default_factory=list)
    subject: str = ""
    date: str = ""
    text: str = ""
    attachments: list[dict[str, Any]] = field(default_factory=list)
    headers: str = ""
    auto_reply: bool = False
    bounce: bool = False
    failed_recipients: list[str] = field(default_factory=list)
    original_message_id: str = ""          # a bounce: the message that could not be delivered

    def thread_ids(self) -> list[str]:
        """Every message id this one says it answers, nearest first."""
        ids = [self.in_reply_to] if self.in_reply_to else []
        ids += [ref for ref in reversed(self.references) if ref not in ids]
        if self.original_message_id and self.original_message_id not in ids:
            ids.append(self.original_message_id)
        return ids


def _ids(value: str | None) -> list[str]:
    return MESSAGE_ID.findall(value or "")


def _addresses(msg: Message, name: str) -> list[tuple[str, str]]:
    return [(real.strip(), addr.strip().lower()) for real, addr in getaddresses(msg.get_all(name, []) or []) if addr]


_AUTO_SUBJECT = re.compile(
    r"^\s*(automatic reply|auto(matic)?[- ]?reply|auto:|out of (the )?office|ooo\b|abwesenheit|réponse automatique|"
    r"自动回复|自動回覆|自動回复|自动答复|休假|不在办公室|不在辦公室)", re.I)
_BOUNCE_FROM = re.compile(r"^(mailer-daemon|postmaster|mail-daemon|mailerdaemon)@", re.I)
_BOUNCE_SUBJECT = re.compile(
    r"(undeliver|delivery status notification|delivery failure|mail delivery failed|returned mail|"
    r"failure notice|undelivered mail|退信|系统退信|系統退信|投递失败|投遞失敗|发送失败|發送失敗)", re.I)


def _automatic(msg: Message, subject: str) -> bool:
    auto = str(msg.get("Auto-Submitted") or "").strip().lower()
    precedence = str(msg.get("Precedence") or "").strip().lower()
    return bool((auto and auto != "no") or msg.get("X-Autoreply") or msg.get("X-Autorespond")
                or precedence in ("auto_reply", "bulk", "junk") or _AUTO_SUBJECT.search(subject))


def stored_is_automatic(email_row: dict[str, Any]) -> bool:
    """Whether a stored inbound email is an automatic reply (out of office), judged again from the
    headers and subject kept with it: the store does not keep the verdict the mail reader reached."""
    if email_row.get("intent") == "auto_reply":
        return True
    headers = email.parser.HeaderParser(policy=email.policy.default).parsestr(email_row.get("headers") or "")
    return _automatic(headers, str(email_row.get("subject") or ""))


def parse(raw: bytes) -> Incoming:
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    out = Incoming()
    out.message_id = (_ids(msg.get("Message-ID")) or [""])[0]
    out.in_reply_to = (_ids(msg.get("In-Reply-To")) or [""])[0]
    out.references = _ids(msg.get("References"))
    sender = _addresses(msg, "From")
    if sender:
        out.from_name, out.from_addr = sender[0]
    reply_to = _addresses(msg, "Reply-To")
    out.reply_to = reply_to[0][1] if reply_to else ""
    to = _addresses(msg, "To")
    out.to = [addr for _, addr in to]
    out.to_names = [name for name, _ in to]
    out.cc = [addr for _, addr in _addresses(msg, "Cc")]
    out.subject = str(msg.get("Subject") or "").strip()
    out.date = str(msg.get("Date") or "")
    out.headers = "".join(f"{k}: {v}\n" for k, v in msg.raw_items())[:20000]
    out.text = _text(msg)
    out.attachments = _attachments(msg)

    out.auto_reply = _automatic(msg, out.subject)
    report = msg.get_content_type() == "multipart/report" and "delivery-status" in str(msg.get("Content-Type", "")).lower()
    out.bounce = report or bool(_BOUNCE_FROM.match(out.from_addr) and _BOUNCE_SUBJECT.search(out.subject))
    if out.bounce:
        out.auto_reply = False
        out.failed_recipients, out.original_message_id = _bounce_details(msg)
    return out


class _Stripper(HTMLParser):
    """HTML mail as plain text: block elements become line breaks, scripts and styles disappear."""
    BLOCKS = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "table", "hr"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in ("script", "style", "head"):
            self._skip += 1
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "head"):
            self._skip = max(0, self._skip - 1)
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    stripper = _Stripper()
    stripper.feed(html)
    text = "".join(stripper.parts).replace("\xa0", " ")
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _text(msg: Message) -> str:
    try:
        part = msg.get_body(preferencelist=("plain", "html"))
    except Exception:
        part = None
    if part is None:
        return ""
    charset = part.get_content_charset()
    if not charset:
        content = (part.get_payload(decode=True) or b"").decode("utf-8", errors="replace")
    else:
        try:
            content = part.get_content()
        except Exception:
            payload = part.get_payload(decode=True) or b""
            try:
                content = payload.decode(charset, errors="replace")
            except LookupError:
                content = payload.decode("utf-8", errors="replace")
    if part.get_content_type() == "text/html":
        content = html_to_text(content)
    return content.replace("\r\n", "\n").strip()


def _attachments(msg: Message) -> list[dict[str, Any]]:
    found = []
    for part in msg.walk():
        if part.is_multipart():
            continue
        filename = part.get_filename()
        if not filename and part.get_content_disposition() != "attachment":
            continue
        payload = part.get_payload(decode=True) or b""
        found.append({"filename": filename or "(未命名)", "content_type": part.get_content_type(), "size": len(payload)})
    return found[:50]


def _bounce_details(msg: Message) -> tuple[list[str], str]:
    failed: list[str] = []
    original = ""
    header = msg.get("X-Failed-Recipients")
    if header:
        failed += [addr.lower() for _, addr in getaddresses([str(header)]) if addr]
    for part in msg.walk():
        kind = part.get_content_type()
        if kind == "message/delivery-status":
            # The parser gives one header block per recipient (the first is about the whole message).
            blocks = part.get_payload()
            if not isinstance(blocks, list):
                text = _raw_text(part)
                blocks = [email.message_from_string(block) for block in re.split(r"\n\s*\n", text) if block.strip()]
            for block in blocks:
                if not isinstance(block, Message):
                    continue
                action = str(block.get("Action") or "").strip().lower()
                named = str(block.get("Final-Recipient") or block.get("Original-Recipient") or "")
                recipient = re.search(r"<?([^<>\s;]+@[^<>\s;]+?)>?\s*$", named)
                if recipient and (not action or action.startswith("fail")):
                    failed.append(recipient.group(1).lower())
        elif kind == "message/rfc822" and not original:
            inner = part.get_payload(0) if part.is_multipart() else None
            original = (_ids(str(inner.get("Message-ID") or "")) or [""])[0] if isinstance(inner, Message) else ""
        elif kind == "text/rfc822-headers" and not original:
            found = re.search(r"^Message-ID:\s*(.+)$", _raw_text(part), re.I | re.M)
            original = (_ids(found.group(1)) or [""])[0] if found else ""
    if not failed:   # a bounce written for people only: take the addresses it names
        failed = [addr.lower() for addr in re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", _text(msg))
                  if not re.match(r"(mailer-daemon|postmaster|mail-daemon)$", addr.split("@")[0], re.I)][:5]
    return list(dict.fromkeys(failed)), original


def _raw_text(part: Message) -> str:
    if part.is_multipart():
        return "\n".join(_raw_text(sub) if isinstance(sub, Message) else str(sub) for sub in part.get_payload())
    payload = part.get_payload(decode=True)
    if payload is None:
        payload = part.get_payload()
        return payload if isinstance(payload, str) else ""
    return payload.decode("utf-8", errors="replace")


# ---------------------------------------------------------------- reading a reply

_QUOTE_START = re.compile(
    r"^(On .{4,200} wrote:\s*$|在 .{4,200}(写道|寫道)[:：]\s*$|.{4,80}于.{4,80}写道[:：]\s*$|"
    r"-{2,}\s*(Original Message|原始邮件|原始郵件|Forwarded message)\s*-{2,}|"
    r"(From|发件人|寄件者|發件人)\s*[:：].+$)", re.I | re.M)


def new_text(text: str) -> str:
    """What the sender wrote this time, without the quoted earlier mail below it."""
    match = _QUOTE_START.search(text or "")
    head = text[:match.start()] if match and match.start() > 0 else text or ""
    lines = [line for line in head.splitlines() if not line.lstrip().startswith(">")]
    return "\n".join(lines).strip() or (text or "").strip()


def address_of(value: str) -> str:
    return parseaddr(value or "")[1].strip().lower()
