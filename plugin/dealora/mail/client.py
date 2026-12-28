"""Talking to the owner's mailbox: SMTP to send, IMAP to read. Every failure comes back as a
MailError whose kind says what the owner (or the code) can do about it.

Standard library only.
"""

from __future__ import annotations

import imaplib
import re
import smtplib
import socket
import ssl
import time
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Callable, Iterator

TIMEOUT = 30
FETCH_LIMIT = 50                      # messages read per folder per pass; the rest come next pass

imaplib.Commands.setdefault("ID", ("NONAUTH", "AUTH", "SELECTED"))


@dataclass(frozen=True)
class Account:
    address: str
    password: str
    imap_host: str
    imap_port: int = 993
    smtp_host: str = ""
    smtp_port: int = 465
    smtp_security: str = "ssl"        # ssl / starttls
    imap_id: bool = False
    login: str = ""                   # the user name, when it is not the address

    @property
    def username(self) -> str:
        return self.login or self.address


class MailError(Exception):
    """kind: auth (the password is refused), connect (the server cannot be reached), tls,
    rejected (the server refused this message or recipient), timeout, server (anything else)."""

    def __init__(self, kind: str, detail: str, where: str = ""):
        super().__init__(f"{where}: {kind}: {detail}" if where else f"{kind}: {detail}")
        self.kind, self.detail, self.where = kind, detail, where
        self.delivery_uncertain = False


def _context() -> ssl.SSLContext:
    context = ssl.create_default_context()
    try:                               # a Python without the system's certificates (some standalone builds)
        if not context.get_ca_certs():
            import certifi  # type: ignore
            context.load_verify_locations(certifi.where())
    except Exception:
        pass
    return context


def _decode(value: object) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _wrap(where: str, exc: BaseException) -> MailError:
    if isinstance(exc, MailError):
        return exc
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return MailError("auth", f"{exc.smtp_code} {_decode(exc.smtp_error)}", where)
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        refused = "; ".join(f"{addr}: {code} {_decode(text)}" for addr, (code, text) in exc.recipients.items())
        return MailError("rejected", refused, where)
    if isinstance(exc, (smtplib.SMTPSenderRefused, smtplib.SMTPDataError)):
        return MailError("rejected", f"{exc.smtp_code} {_decode(exc.smtp_error)}", where)
    if isinstance(exc, smtplib.SMTPResponseException):
        return MailError("server", f"{exc.smtp_code} {_decode(exc.smtp_error)}", where)
    if isinstance(exc, ssl.SSLError):
        return MailError("tls", str(exc), where)
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return MailError("timeout", str(exc) or "timed out", where)
    if isinstance(exc, (ConnectionError, socket.gaierror, OSError, smtplib.SMTPServerDisconnected)):
        return MailError("connect", str(exc) or type(exc).__name__, where)
    if isinstance(exc, imaplib.IMAP4.error):
        text = str(exc)
        if re.search(r"auth|login|password|credential|invalid|密码|授权|unsafe", text, re.I):
            return MailError("auth", text, where)
        return MailError("server", text, where)
    return MailError("server", f"{type(exc).__name__}: {exc}", where)


# ---------------------------------------------------------------- SMTP

def _smtp(account: Account) -> smtplib.SMTP:
    if account.smtp_security == "ssl":
        conn: smtplib.SMTP = smtplib.SMTP_SSL(account.smtp_host, account.smtp_port, timeout=TIMEOUT, context=_context())
    else:
        conn = smtplib.SMTP(account.smtp_host, account.smtp_port, timeout=TIMEOUT)
        conn.ehlo()
        conn.starttls(context=_context())
        conn.ehlo()
    conn.login(account.username, account.password)
    return conn


def smtp_check(account: Account) -> None:
    """Sign in to the outgoing server and leave."""
    try:
        conn = _smtp(account)
    except Exception as exc:
        raise _wrap("smtp", exc) from None
    try:
        conn.quit()
    except Exception:
        pass


def send(account: Account, msg: EmailMessage, recipients: list[str]) -> None:
    try:
        conn = _smtp(account)
    except Exception as exc:
        raise _wrap("smtp", exc) from None
    try:
        conn.send_message(msg, from_addr=account.address, to_addrs=recipients)
    except Exception as exc:
        # A lost connection here can mean the server accepted DATA but its final reply was
        # lost. Connecting or logging in above, and an explicit SMTP refusal, are safe to retry.
        error = _wrap("smtp", exc)
        error.delivery_uncertain = error.kind in ("connect", "timeout", "tls")
        raise error from None
    finally:
        try:
            conn.quit()
        except Exception:
            pass


# ---------------------------------------------------------------- IMAP

def imap_connect(account: Account) -> imaplib.IMAP4_SSL:
    try:
        conn = imaplib.IMAP4_SSL(account.imap_host, account.imap_port, ssl_context=_context(), timeout=TIMEOUT)
        conn.login(account.username, account.password)
        if account.imap_id:
            # NetEase answers "Unsafe Login" to a mail program that does not say who it is.
            conn._simple_command("ID", '("name" "Dealora" "version" "0.2" "vendor" "Dealora")')
        return conn
    except Exception as exc:
        raise _wrap("imap", exc) from None


def imap_close(conn: imaplib.IMAP4) -> None:
    try:
        conn.logout()
    except Exception:
        pass


def decode_folder(name: str) -> str:
    """IMAP's modified UTF-7 (RFC 3501): "&XfJT0ZAB-" is 已发送."""
    out, i = [], 0
    while i < len(name):
        if name[i] == "&":
            end = name.index("-", i)
            chunk = name[i + 1:end]
            if chunk:
                b64 = chunk.replace(",", "/")
                b64 += "=" * (-len(b64) % 4)
                import base64
                out.append(base64.b64decode(b64).decode("utf-16-be"))
            else:
                out.append("&")
            i = end + 1
        else:
            out.append(name[i])
            i += 1
    return "".join(out)


_LIST_LINE = re.compile(rb'^\((?P<flags>[^)]*)\)\s+(?P<delim>"[^"]*"|NIL)\s+(?P<name>.+)$')
SENT_NAMES = ("sent", "sent messages", "sent items", "sent mail", "[gmail]/sent mail", "[google mail]/sent mail",
              "inbox.sent", "已发送", "已發送", "已发送邮件", "已寄出", "寄件備份", "已傳送郵件", "gesendet", "envoyés")


def folders(conn: imaplib.IMAP4) -> list[tuple[str, str, set[str]]]:
    """(name as the server spells it, readable name, flags) for every folder."""
    typ, data = conn.list()
    found = []
    for line in data or []:
        if isinstance(line, tuple):
            line = line[0] + b" " + line[1]
        match = _LIST_LINE.match(line or b"")
        if not match:
            continue
        raw = match.group("name").strip()
        name = raw[1:-1].replace(b'\\"', b'"').decode("utf-8", "replace") if raw.startswith(b'"') else raw.decode()
        flags = {flag.lower() for flag in match.group("flags").decode().split()}
        found.append((name, decode_folder(name), flags))
    return found


def sent_folder(conn: imaplib.IMAP4) -> str | None:
    listed = folders(conn)
    for name, _, flags in listed:
        if "\\sent" in flags:
            return name
    for name, readable, _ in listed:
        if readable.strip().lower() in SENT_NAMES:
            return name
    return None


def _quote(name: str) -> str:
    return '"' + name.replace("\\", "\\\\").replace('"', '\\"') + '"'


def folder_state(conn: imaplib.IMAP4, folder: str) -> tuple[int, int]:
    """(UIDVALIDITY, UIDNEXT) of a folder."""
    typ, data = conn.status(_quote(folder), "(UIDVALIDITY UIDNEXT)")
    if typ != "OK":
        raise MailError("server", f"STATUS {folder}: {_decode(data)}", "imap")
    text = _decode(data[0])
    validity = re.search(r"UIDVALIDITY (\d+)", text)
    nxt = re.search(r"UIDNEXT (\d+)", text)
    return int(validity.group(1)) if validity else 0, int(nxt.group(1)) if nxt else 0


def new_messages(conn: imaplib.IMAP4, folder: str, after_uid: int,
                 limit: int = FETCH_LIMIT) -> Iterator[tuple[int, bytes | None]]:
    """Messages in *folder* with a UID above *after_uid*, oldest first, read without marking them
    read (BODY.PEEK). One the server would not hand over comes as None; one deleted meanwhile is
    left out."""
    typ, _ = conn.select(_quote(folder), readonly=True)
    if typ != "OK":
        raise MailError("server", f"cannot open folder {folder}", "imap")
    typ, data = conn.uid("SEARCH", None, f"UID {after_uid + 1}:*")
    if typ != "OK":
        raise MailError("server", f"SEARCH {folder}: {_decode(data)}", "imap")
    uids = sorted(int(u) for u in _decode(data[0] or b"").split() if u.isdigit() and int(u) > after_uid)
    for uid in uids[:limit]:
        typ, parts = conn.uid("FETCH", str(uid), "(BODY.PEEK[])")
        if typ != "OK":
            yield uid, None
            continue
        raw = b"".join(part[1] for part in parts if isinstance(part, tuple) and len(part) > 1)
        if raw:
            yield uid, raw


def fetch_by_message_id(conn: imaplib.IMAP4, folder: str, message_id: str, recent: int = 30) -> list[bytes]:
    """Raw messages in *folder* carrying *message_id*, read without marking them read. Falls back
    to scanning the newest *recent* messages' Message-ID headers when the server cannot search."""
    typ, _ = conn.select(_quote(folder), readonly=True)
    if typ != "OK":
        return []
    uids: list[str] = []
    searched = False
    try:
        typ, data = conn.uid("SEARCH", None, "HEADER", "Message-ID", _quote(message_id))
        if typ == "OK":
            uids = [u for u in _decode(data[0] or b"").split() if u.isdigit()]
            searched = True
    except imaplib.IMAP4.error:
        pass
    if not searched:
        typ, data = conn.uid("SEARCH", None, "ALL")
        recent_uids = [u for u in _decode(data[0] or b"").split() if u.isdigit()][-recent:] if typ == "OK" else []
        wanted = message_id.strip().lower()
        for uid in recent_uids:
            typ, parts = conn.uid("FETCH", uid, "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])")
            if typ == "OK" and any(wanted in _decode(part[1]).lower() for part in parts
                                   if isinstance(part, tuple) and len(part) > 1):
                uids.append(uid)
    found: list[bytes] = []
    for uid in uids:
        typ, parts = conn.uid("FETCH", uid, "(BODY.PEEK[])")
        if typ != "OK":
            continue
        raw = b"".join(part[1] for part in parts if isinstance(part, tuple) and len(part) > 1)
        if raw:
            found.append(raw)
    return found


def find_message_id(conn: imaplib.IMAP4, folder: str, message_id: str, recent: int = 30) -> bool:
    """Whether a message with this Message-ID is in *folder*. A server that cannot search by
    header gets its newest messages' Message-IDs read instead."""
    typ, _ = conn.select(_quote(folder), readonly=True)
    if typ != "OK":
        return False
    try:
        typ, data = conn.uid("SEARCH", None, "HEADER", "Message-ID", _quote(message_id))
        if typ == "OK":
            return bool(_decode(data[0] or b"").split())
    except imaplib.IMAP4.error:
        pass
    typ, data = conn.uid("SEARCH", None, "ALL")
    uids = _decode(data[0] or b"").split()[-recent:] if typ == "OK" else []
    if not uids:
        return False
    typ, parts = conn.uid("FETCH", ",".join(uids), "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])")
    wanted = message_id.strip().lower()
    return typ == "OK" and any(wanted in _decode(part[1]).lower() for part in parts
                               if isinstance(part, tuple) and len(part) > 1)


def append(conn: imaplib.IMAP4, folder: str, msg: EmailMessage) -> None:
    typ, data = conn.append(_quote(folder), r"(\Seen)", imaplib.Time2Internaldate(time.time()), msg.as_bytes())
    if typ != "OK":
        raise MailError("server", f"APPEND {folder}: {_decode(data)}", "imap")


def keep_in_sent(account: Account, msg: EmailMessage, folder: str | None, wait: float = 3.0,
                 sleep: Callable[[float], None] = time.sleep) -> str:
    """A message that went out through SMTP lands in the Sent folder by itself with some services
    (Gmail) and not with others. Look for it; put a copy there if it is not. Returns what was done."""
    conn = imap_connect(account)
    try:
        folder = folder or sent_folder(conn)
        if not folder:
            return "no sent folder"
        sleep(wait)
        if find_message_id(conn, folder, str(msg["Message-ID"])):
            return "already there"
        append(conn, folder, msg)
        return "copied"
    except MailError:
        raise
    except Exception as exc:
        raise _wrap("imap", exc) from None
    finally:
        imap_close(conn)
