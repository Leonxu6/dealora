"""The boss's WhatsApp: what reaches it, what the boss writes from it, and numbers as answers."""

import json
import logging
import sys
import types

import pytest

from dealora import core, hermes_bridge, hooks, inbox, notifier, telegram, whatsapp
from dealora import phone as phone_part

from test_hooks import ctx  # noqa: F401  (a fixture)
from test_phone import ask, tool

BOSS = "+85291234567"


class FakeRuntime:
    """Stands in for the runtime's send function and its WhatsApp ids: keeps what was sent;
    down=True fails every send. The boss is also known by a LID, 999@lid."""

    def __init__(self):
        self.sent, self.down = [], False

    def send(self, chat, text):
        if self.down:
            return {"ok": False, "error": "WhatsApp bridge on port 3001 failed authentication"}
        self.sent.append((chat, text))
        return {"ok": True, "message_id": f"m{len(self.sent)}"}

    @staticmethod
    def aliases(identifier):
        bare = whatsapp.bare(identifier)
        return {"85291234567", "999"} if bare in ("85291234567", "999") else {bare}

    def texts(self):
        return [text for _, text in self.sent]


@pytest.fixture
def wa(ctx, store, monkeypatch):  # noqa: F811
    fake = FakeRuntime()
    monkeypatch.setattr(hermes_bridge, "send_whatsapp", fake.send)
    monkeypatch.setattr(hermes_bridge, "whatsapp_aliases", fake.aliases)
    monkeypatch.setattr(phone_part, "_last_busy_note", {})
    monkeypatch.setattr(phone_part, "later", lambda fn, *args: fn(*args))     # replies at once, not from a thread
    ctx.config.update(whatsapp_chat=BOSS, whatsapp_since="2020-01-01T00:00:00+00:00", language="en")
    core.refresh_settings()
    store.meta_set("whatsapp_welcomed", "2020-01-01T00:00:00+00:00")        # the first message has its own test
    return fake


class Event:
    """A message as the runtime's WhatsApp adapter builds it (MessageEvent, SessionSource)."""

    def __init__(self, text, user="85291234567@s.whatsapp.net", chat=None, message_id="w1", reply_to=None,
                 media=(), chat_type="dm"):
        self.text, self.message_id, self.media_urls, self.reply_to_message_id = text, message_id, list(media), reply_to
        self.source = types.SimpleNamespace(platform=types.SimpleNamespace(value="whatsapp"), chat_type=chat_type,
                                            chat_id=chat or user, user_id=user)


def dispatch(*args, **kw):
    return hooks.pre_gateway_dispatch(event=Event(*args, **kw), gateway=object(), session_store=None)


# ---------- what reaches WhatsApp ----------

def test_notices_and_reports_reach_whatsapp_in_its_own_markup(wa, store):
    tool("report_to_boss", kind="notice", title="Acme wants a call", body="They asked for **Tuesday**:\n- 10:00\n- 15:00")
    tool("report_to_boss", kind="completion", title="Research done", body="Ten companies.")
    assert wa.sent == [(BOSS, "*Acme wants a call*\n\nThey asked for *Tuesday*:\n• 10:00\n• 15:00")]
    delivered = {r["title"]: r["delivered"] for r in store.report_list()}
    assert delivered == {"Acme wants a call": ["workbench", "whatsapp"], "Research done": ["workbench"]}


def test_a_decision_arrives_with_its_options_numbered(wa, store):
    asked = ask("Acme asks for 20% off", ("Offer 10%", "Hold the price"), detail="Budget is tight.")
    (chat, text), = wa.sent
    assert chat == BOSS and text.startswith(
        "*Your call: Acme asks for 20% off*\n\nBudget is tight.\n\n1. Offer 10%\n2. Hold the price\n\nDora suggests: Offer 10%")
    assert "if nobody answers, she will: Hold the price" in text
    assert text.endswith("\n\n_Reply with a number to answer, or write to her._")
    assert json.loads(store.meta_get("whatsapp_decisions")) == [asked["decision_id"]]


def test_telegram_and_whatsapp_both_get_it_when_both_are_bound(wa, store, ctx, monkeypatch):  # noqa: F811
    sent = []
    monkeypatch.setattr(telegram, "call", lambda token, method, params=None, timeout=0: sent.append(method) or {})
    (core.hermes_home() / ".env").write_text("TELEGRAM_BOT_TOKEN=123:abc\n", encoding="utf-8")
    ctx.config.update(telegram_chat="777", telegram_since="2020-01-01T00:00:00+00:00")
    core.refresh_settings()
    tool("report_to_boss", kind="notice", title="Acme replied", body="Interested.")
    assert sent == ["sendMessage"] and len(wa.sent) == 1
    assert store.report_list()[0]["delivered"] == ["workbench", "telegram", "whatsapp"]


# ---------- answering a decision with a number ----------

def test_a_bare_number_answers_the_decision_she_asked_last(wa, store):
    asked = ask("Offer Acme 10% off?", ("Yes, 10%", "No discount"))
    assert dispatch("2", message_id="w5")["action"] == "skip"
    event = store.inbox_last("boss_message")
    assert event["body"] == 'About "Offer Acme 10% off?", I pick the option you gave: "No discount"'
    assert event["payload"]["channel"] == "whatsapp" and inbox.render(event).splitlines()[0] == "【老板在 WhatsApp 上说】"
    assert wa.texts()[-1] == "✓ You chose: No discount. Passed to Dora."
    dispatch(" ２。", message_id="w6")                       # again, full-width: once is enough
    assert wa.texts()[-1] == 'Already decided: About "Offer Acme 10% off?", I pick the option you gave: "No discount"'
    assert [e["id"] for e in store.inbox_list() if e["kind"] == "boss_message"] == [event["id"]]
    assert tool("decision_resolve", id=asked["decision_id"], answer="No discount")["resolved"]
    dispatch("1", message_id="w7")
    assert wa.texts()[-1] == "Already decided: No discount"


def test_after_anything_else_of_hers_a_number_is_just_words(wa, store):
    ask("Call Acme today?")
    first = inbox.boss_message(store, "Which three should I look at?", channel="whatsapp", chat=BOSS, message_id="w1")
    assert notifier.answer(store, first, "Here are three: **A**, B and C.")
    assert wa.texts()[-1] == "Here are three: *A*, B and C."
    dispatch("2", message_id="w2")
    assert store.inbox_last("boss_message")["body"] == "2"


def test_a_reply_to_a_decisions_own_message_answers_that_one(wa, store):
    first = ask("Send Acme the price list?", ("Yes", "Not yet"))
    ask("Try Brightway again?", ("Yes", "Drop them"))
    assert [message_id for message_id, _ in json.loads(store.meta_get(whatsapp.ASKED))] == ["m1", "m2"]
    dispatch("2", reply_to="m1", message_id="w3")
    assert store.inbox_last("boss_message")["body"] == 'About "Send Acme the price list?", I pick the option you gave: "Not yet"'
    dispatch("Wait until Monday", reply_to="m2", message_id="w4")
    assert store.inbox_last("boss_message")["body"] == 'About "Try Brightway again?": Wait until Monday'
    dispatch("7", message_id="w5")                           # no such option: words for her
    assert store.inbox_last("boss_message")["body"] == "7"
    assert store.decision_get(first["decision_id"])["status"] == "pending"     # she settles it, as from the workbench


def test_commands_answer_at_once_and_leave_the_open_decision_open(wa, store, company):
    ask("Send Acme the price list?", ("Yes", "Not yet"))
    for text in ("/status", "/help", "/new"):
        assert dispatch(text)["action"] == "skip"
    status_text, help_text, refused = wa.texts()[-3:]
    assert "Waiting for you: 1 (/decisions)" in status_text.splitlines()
    assert help_text.startswith("Write to talk to Dora.") and refused.startswith("That command does not work here.")
    dispatch("1", message_id="w9")                           # the commands' answers did not end the decision
    assert store.inbox_last("boss_message")["body"].endswith('I pick the option you gave: "Yes"')


def test_decisions_shown_again_are_answered_by_number_too(wa, store):
    ask("Send Acme the price list?", ("Yes", "Not yet"))
    inbox.boss_message(store, "hi", channel="whatsapp", chat=BOSS, message_id="w1")
    notifier.answer(store, store.inbox_last("boss_message"), "Hello.")
    dispatch("/decisions")
    assert wa.texts()[-1].startswith("*Your call: Send Acme the price list?*")
    dispatch("2", message_id="w2")
    assert store.inbox_last("boss_message")["body"].endswith('I pick the option you gave: "Not yet"')


# ---------- who may write ----------

def test_only_the_bosss_own_number_in_its_own_chat_gets_through(wa, store, ctx):  # noqa: F811
    assert dispatch("hi", user="85299999999@s.whatsapp.net")["action"] == "skip"
    assert dispatch("hi", chat="1203630@g.us")["action"] == "skip"                  # the boss, but in a group
    assert dispatch("hi", chat_type="group")["action"] == "skip"
    assert store.inbox_last("boss_message") is None and wa.sent == []
    assert dispatch("hi from a LID", user="999@lid", message_id="w8")["action"] == "skip"
    assert store.inbox_last("boss_message")["body"] == "hi from a LID"
    ctx.config["whatsapp_chat"] = 85291234567           # as the runtime's config keeps it
    core.refresh_settings()
    assert whatsapp.boss() == "+85291234567" and dispatch("still me", message_id="w9")["action"] == "skip"
    assert store.inbox_last("boss_message")["body"] == "still me"
    ctx.config["whatsapp_chat"] = ""
    core.refresh_settings()
    assert dispatch("hi") is None                       # WhatsApp not linked through Dealora: the runtime's


def test_voice_and_pictures_get_a_note_and_words_with_them_go_on(wa, store):
    dispatch("", media=["/tmp/voice.ogg"])
    assert wa.texts() == ["For now she reads text messages only."] and store.inbox_last("boss_message") is None
    dispatch("Their price list", media=["/tmp/list.pdf"], message_id="w2")
    assert store.inbox_last("boss_message")["body"].startswith("Their price list\n（老板还发了图片或文件")


def test_a_message_that_cannot_be_taken_in_never_reaches_the_runtime(wa, monkeypatch):
    monkeypatch.setattr(whatsapp, "is_boss", lambda source: 1 / 0)
    assert dispatch("hi")["action"] == "skip"


# ---------- what did not go out ----------

def test_her_answers_wait_for_the_bridge_and_the_first_message_goes_first(wa, store):
    store.meta_set("whatsapp_welcomed", "")
    event = inbox.boss_message(store, "status?", channel="whatsapp", chat=BOSS, message_id="w1")
    wa.down = True
    assert not notifier.answer(store, event, "First answer")
    tool("report_to_boss", kind="notice", title="Acme replied", body="Interested.")
    assert notifier.retry(store) == 0 and wa.sent == []
    wa.down = False
    assert notifier.retry(store) == 2
    assert wa.texts()[0].startswith("Hello, this is Dora.") and wa.texts()[1:] == ["First answer", "*Acme replied*\n\nInterested."]
    assert notifier.retry(store) == 0                    # each once, the first message too


# ---------- the parts ----------

def test_markdown_becomes_whatsapp_markup():
    assert whatsapp.from_markdown("## Plan\n**Bold**, *slanted*, ~~gone~~ and `a*b*c`\n* one\n- two\n"
                                  "[the site](https://acme.example/x)\n```\n**as is**\n```\n2*3*4") == (
        "*Plan*\n*Bold*, _slanted_, ~gone~ and `a*b*c`\n• one\n• two\nthe site (https://acme.example/x)\n"
        "```\n**as is**\n```\n2*3*4")


def test_only_a_number_is_a_number():
    assert [whatsapp.number(t) for t in ("2", " ２ ", "2.", "#2", "2）", "2。")] == [2] * 6
    assert [whatsapp.number(t) for t in ("2 please", "123", "", "two")] == [None] * 4


def test_the_runtime_sends_and_its_warning_about_the_bosss_chat_is_left_out(monkeypatch, caplog):
    sent = []
    module = types.ModuleType("gateway.outbound.send")

    def send_message_tool(args):
        sent.append(args)
        logging.getLogger("gateway.mirror").warning("Mirror: no session found for %s:%s thread=%s user=%s",
                                                    "whatsapp", BOSS, None, None)
        logging.getLogger("gateway.mirror").warning("Mirror: no session found for %s:%s thread=%s user=%s",
                                                    "whatsapp", "+85200000000", None, None)
        return json.dumps({"success": True, "message_id": "3EB0X"})
    module.send_message_tool = send_message_tool
    for name in ("gateway", "gateway.outbound"):
        monkeypatch.setitem(sys.modules, name, sys.modules.get(name) or types.ModuleType(name))
    monkeypatch.setitem(sys.modules, "gateway.outbound.send", module)
    with caplog.at_level(logging.WARNING, logger="gateway.mirror"):
        assert hermes_bridge.send_whatsapp(BOSS, "hi") == {"ok": True, "message_id": "3EB0X"}
    assert sent == [{"action": "send", "target": f"whatsapp:{BOSS}", "message": "hi"}]
    assert [r.args[1] for r in caplog.records] == ["+85200000000"]
    module.send_message_tool = lambda args: json.dumps({"error": "No live adapter for platform 'whatsapp'"})
    assert hermes_bridge.send_whatsapp(BOSS, "hi") == {"ok": False, "error": "No live adapter for platform 'whatsapp'"}


def test_a_reply_that_cannot_go_out_is_one_line_in_the_log(caplog, monkeypatch):
    monkeypatch.setattr(phone_part, "threading", types.SimpleNamespace(Thread=lambda target, **kw: types.SimpleNamespace(start=target)))

    def bridge_down():
        raise whatsapp.WhatsAppError("No WhatsApp bridge token at …; start the gateway once")

    def a_bug():
        raise ValueError("a bug")

    with caplog.at_level(logging.WARNING, logger=phone_part.logger.name):
        phone_part.later(bridge_down)
        phone_part.later(a_bug)
    expected, bug = caplog.records[-2:]
    assert expected.getMessage().endswith("did not go out: No WhatsApp bridge token at …; start the gateway once")
    assert expected.exc_info is None and bug.exc_info is not None


def test_markdown_tables_become_readable_lines():
    md = (
        "| Buyer | Stage | Next |\n"
        "| --- | --- | --- |\n"
        "| **Team Maple** | replied | call on Friday |\n"
        "| Acme | contacted | |\n"
    )
    assert whatsapp.from_markdown(md) == (
        "*Team Maple* · stage: replied · next: call on Friday\n"
        "Acme · stage: contacted\n"
    )
