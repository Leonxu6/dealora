"""What the boss writes to her from their phone: Telegram, WhatsApp, or both.

The agent runtime receives: its Telegram adapter long-polls the bot whose token is in her
profile's .env, its WhatsApp adapter runs the bridge to the number `dealora whatsapp` linked, and
each lets through only the boss (TELEGRAM_ALLOWED_USERS, WHATSAPP_ALLOWED_USERS). Each message then
passes the plugin's pre_gateway_dispatch hook (on_message) before anything else of the runtime
sees it, and the plugin takes every one over:

- the boss's words go into her inbox as a "boss_message" event and reach her one conversation in
  turn; her answer at the end of that turn goes back to the same app (notifier.answer);
- /status, /today, /decisions, /pause, /resume and /help are answered here, from the database;
- any other command (the runtime's /new, /model, /stop…) is refused: the boss has one Dora with
  one conversation, and no runtime switches;
- a decision is answered with a button on Telegram (telegram_bot.py) and with its number on
  WhatsApp (whatsapp.py); either becomes the boss's words "About X, I pick the option you gave:
  "Y"", as the workbench's decision card sends;
- a message from anyone else, or from another chat, is dropped.

The hook runs on the gateway's event loop: it reads and writes the database only, and whatever
goes back to the phone is sent from a thread.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable

from . import core, inbox, messages, notifier, pause, telegram, whatsapp

logger = logging.getLogger(__name__)

BUSY_NOTE_SECONDS = 120            # "she reads it after what she is doing", at most this often
DECISIONS_SHOWN = 5
_last_busy_note: dict[str, float] = {}


def say(key: str, **values: Any) -> str:
    return messages.text(f"phone.{key}", str(core.setting("language")), **values)


def later(fn: Callable[..., Any], *args: Any) -> None:
    """Off the gateway's event loop: network calls must never hold it up."""
    def run() -> None:
        try:
            fn(*args)
        except (telegram.TelegramError, whatsapp.WhatsAppError) as exc:     # the app or its bridge is not there
            logger.warning("dealora: a reply to the boss's phone did not go out: %s", exc)
        except Exception:
            logger.warning("dealora: a reply to the boss's phone did not go out", exc_info=True)
    threading.Thread(target=run, name="dealora-phone", daemon=True).start()


def reply(channel: str, text: str) -> None:
    """An instant answer, as plain text, on the app the boss wrote from."""
    notifier.PHONES[channel].plain(text)


def _skip(reason: str) -> dict[str, str]:
    return {"action": "skip", "reason": f"dealora: {reason}"}


def platform_of(source: Any) -> str:
    platform = getattr(source, "platform", None)
    return str(getattr(platform, "value", platform) or "")


# ---------------------------------------------------------------- messages

def on_message(event: Any) -> dict[str, str] | None:
    """pre_gateway_dispatch. None leaves the message to the runtime: anything but Telegram and
    WhatsApp, and either of them when it is not connected through Dealora."""
    source = getattr(event, "source", None)
    platform = platform_of(source)
    if platform == "telegram":
        chat = notifier.PHONES["telegram"].chat()
        if not chat:
            return None
        if str(getattr(source, "chat_id", "") or "") != chat or str(getattr(source, "user_id", "") or "") != chat:
            return _skip("only the boss, in their own chat with the bot, writes to her")
        return take("telegram", chat, event)
    if platform == "whatsapp":
        chat = whatsapp.boss()
        if not chat:
            return None
        if not whatsapp.is_boss(source):
            return _skip("only the boss, from their own number, writes to her")
        return _from_whatsapp(chat, event)
    return None


def _from_whatsapp(chat: str, event: Any) -> dict[str, str]:
    """A number answers a decision; words written in reply to a decision's message say which."""
    text = str(getattr(event, "text", "") or "").strip()
    decision_id, quoted = whatsapp.asked_in(event)
    if decision_id is not None:
        decision = core.store().decision_get(decision_id)
        picked = whatsapp.number(text)
        options = (decision or {}).get("options") or []
        if picked is not None and (decision is None or 1 <= picked <= len(options)):
            shown, option = choose("whatsapp", decision_id, picked - 1)
            later(reply, "whatsapp", messages.text("whatsapp.picked", str(core.setting("language")), option=option)
                  if option is not None else shown)
            return _skip("the boss's decision")
        if quoted and decision is not None and text and not text.startswith("/"):
            text = say("about", title=decision["title"], text=text)
    return take("whatsapp", chat, event, text)


def take(channel: str, chat: str, event: Any, text: str | None = None) -> dict[str, str]:
    """The boss's message, from their own chat: a command is answered at once, words go to her."""
    text = str(getattr(event, "text", "") or "").strip() if text is None else text
    if text.startswith("/"):
        name, _, rest = text[1:].partition(" ")
        later(command, channel, name.split("@", 1)[0].lower(), rest.strip())
        return _skip("a command for the plugin")
    if getattr(event, "media_urls", None):
        if not text:
            later(reply, channel, say("text_only"))
            return _skip("not text")
        text += "\n（老板还发了图片或文件，你看不到；需要的话请老板用文字说。）"
    if not text:
        later(reply, channel, say("text_only"))
        return _skip("not text")
    store = core.store()
    busy = bool(store.inbox_in_flight()) or store.turn_running() is not None
    inbox.boss_message(store, text, channel=channel, chat=chat, message_id=getattr(event, "message_id", None))
    if busy:
        _busy_note(channel)
    return _skip("the boss's words go to her inbox")


def _busy_note(channel: str) -> None:
    if time.monotonic() - _last_busy_note.get(channel, -BUSY_NOTE_SECONDS) >= BUSY_NOTE_SECONDS:
        _last_busy_note[channel] = time.monotonic()
        later(reply, channel, say("busy"))


# ---------------------------------------------------------------- commands

def command(channel: str, name: str, rest: str = "") -> None:
    """A command from the boss, answered at once (in a thread: it sends)."""
    store = core.store()
    if name in ("start", "help"):
        reply(channel, say("help"))
    elif name == "status":
        reply(channel, status(store))
    elif name == "today":
        reply(channel, today(store))
    elif name == "decisions":
        pending = store.decision_list()
        if not pending:
            reply(channel, say("no_decisions"))
        for decision in pending[:DECISIONS_SHOWN]:
            notifier.decision_asked(store, decision, channels=(channel,))
        if len(pending) > DECISIONS_SHOWN:
            reply(channel, say("more_decisions", n=len(pending) - DECISIONS_SHOWN))
    elif name == "pause":
        reply(channel, say("paused" if pause.pause(store, core.now().isoformat(timespec="seconds")) else "already_paused"))
    elif name == "resume":
        reply(channel, say("resumed" if pause.resume(store) else "not_paused"))
    else:
        reply(channel, say("not_here"))


def status(store: Any) -> str:
    from . import mailer
    lines = []
    paused = pause.since(store)
    if paused:
        lines.append(say("status.paused", since=pause.label(paused)))
    turn = store.turn_running()
    if turn is None:
        lines.append(say("status.idle"))
    elif turn.get("origin") == "worker_result":      # its opening text is the runtime's, not for the boss
        lines.append(say("status.doing", what=say("status.results")))
    else:
        lines.append(say("status.doing", what=" ".join(str(turn.get("preview") or "…").split())[:80]))
    workers = len(store.work_orders_running())
    if workers:
        lines.append(say("status.workers", n=workers))
    queued = store.inbox_counts().get("pending", 0)
    if queued:
        lines.append(say("status.queue", n=queued))
    decisions = len(store.decision_list())
    if decisions:
        lines.append(say("status.decisions", n=decisions))
    engine = core.engine()
    spend = engine.spend_state() if engine else {}
    if spend.get("text"):
        lines.append(say("status.spend", text=spend["text"]))
    if mailer.account() is None:
        lines.append(say("status.no_mail"))
    return "\n".join(lines)


def today(store: Any) -> str:
    start = core.now().replace(hour=0, minute=0, second=0, microsecond=0).isoformat(timespec="seconds")
    t = store.day_counts(start)
    return say("today", found=t["companies_found"], researched=t["researched"], first=t["emails_first"],
               follow=t["emails_follow_up"], replies=t["replies"], demos=t["demos"])


# ---------------------------------------------------------------- decisions

def choose(channel: str, decision_id: int, index: int) -> tuple[str, str | None]:
    """The boss chose option *index* of a decision: it goes to her as their words, once per decision.
    Returns (what to tell the boss when nothing was taken, else "", the option chosen or None)."""
    store = core.store()
    decision = store.decision_get(decision_id)
    options = (decision or {}).get("options") or []
    if decision is None or not 0 <= index < len(options):
        return say("gone"), None
    if decision["status"] != "pending":
        return say("settled", answer=decision.get("answer") or decision["status"]), None
    option = options[index]
    event = inbox.boss_message(store, say("chosen", title=decision["title"], option=option), channel=channel,
                               chat=notifier.PHONES[channel].chat(), message_id=f"decision-{decision['id']}",
                               dedupe_key=f"boss-decision:{decision['id']}")
    if event.get("duplicate"):
        return say("settled", answer=event["body"]), None
    return "", option
