"""The boss's phone (Telegram): what reaches it, what the boss writes from it, and the pause."""

import asyncio
import json
import types

import pytest

from dealora import core, hooks, inbox, notifier, pause, telegram, telegram_bot, tools
from dealora import phone as phone_part

from test_hooks import MAIN, ctx, deliver, end, start  # noqa: F401  (ctx is a fixture)


class FakeTelegram:
    """Stands in for the Bot API: keeps what was sent; down=True fails every call."""

    def __init__(self):
        self.sent, self.down = [], False

    def call(self, token, method, params=None, timeout=telegram.TIMEOUT):
        if self.down:
            raise telegram.TelegramError("connect", "network down")
        self.sent.append((token, method, dict(params or {})))
        return {"message_id": len(self.sent)}

    def texts(self):
        return [params["text"] for _, method, params in self.sent if method == "sendMessage"]


@pytest.fixture
def phone(ctx, monkeypatch):  # noqa: F811
    fake = FakeTelegram()
    monkeypatch.setattr(telegram, "call", fake.call)
    monkeypatch.setattr(notifier, "_menu_set", True)               # the menu has its own test
    monkeypatch.setattr(phone_part, "_last_busy_note", {})
    monkeypatch.setattr(phone_part, "later", lambda fn, *args: fn(*args))     # replies at once, not from a thread
    (core.hermes_home() / ".env").write_text("TELEGRAM_BOT_TOKEN=123:abc\n", encoding="utf-8")
    ctx.config.update(telegram_chat="777", telegram_since="2020-01-01T00:00:00+00:00", language="en")
    core.refresh_settings()
    return fake


def tool(name, **args):
    return json.loads(tools.HANDLERS[name](args))


def ask(title, options=("Yes", "No"), **extra):
    """A complete request for a decision, as she must make one."""
    return tool("decision_ask", title=title, detail=extra.pop("detail", "They asked."), options=json.dumps(list(options)),
                recommendation=extra.pop("recommendation", options[0]), default_action=extra.pop("default_action", options[1]),
                deadline_in_hours=24, **extra)


# ---------- what reaches the phone ----------

def test_notices_and_reports_reach_the_phone_but_completions_stay_in_the_workbench(phone, store):
    tool("report_to_boss", kind="notice", title="Acme wants a call", body="They asked for <Tuesday> & Wednesday.")
    tool("report_to_boss", kind="completion", title="Research done", body="Ten companies.")
    tool("report_to_boss", kind="daily", title="Today: 12 emails", body="All good.")
    assert phone.texts() == ["<b>Acme wants a call</b>\n\nThey asked for &lt;Tuesday&gt; &amp; Wednesday.",
                             "<b>Today: 12 emails</b>\n\nAll good."]
    assert all(token == "123:abc" and params["chat_id"] == "777" for token, _, params in phone.sent)
    delivered = {r["title"]: r["delivered"] for r in store.report_list()}
    assert delivered == {"Acme wants a call": ["workbench", "telegram"], "Research done": ["workbench"],
                         "Today: 12 emails": ["workbench", "telegram"]}


def test_nothing_goes_out_until_the_phone_is_bound(phone, store, ctx):  # noqa: F811
    ctx.config["telegram_chat"] = ""
    core.refresh_settings()
    tool("report_to_boss", kind="notice", title="Acme wants a call", body="Soon.")
    assert "decision_id" in ask("Discount?")
    assert phone.sent == [] and notifier.retry(store) == 0


def test_a_decision_arrives_with_a_button_per_option(phone, store):
    asked = ask("Acme asks for 20% off", ("Offer 10%", "Hold the price"), detail="Budget is tight.")
    _, method, params = phone.sent[-1]
    assert method == "sendMessage" and params["parse_mode"] == "HTML"
    assert params["text"].startswith("<b>Your call: Acme asks for 20% off</b>\n\nBudget is tight.\n\nDora suggests: Offer 10%")
    assert "if nobody answers, she will: Hold the price" in params["text"]
    assert params["text"].endswith("<i>Tap an option to answer, or write to her.</i>")
    assert params["reply_markup"]["inline_keyboard"] == [
        [{"text": "Offer 10%", "callback_data": f"dealora:d:{asked['decision_id']}:0"}],
        [{"text": "Hold the price", "callback_data": f"dealora:d:{asked['decision_id']}:1"}]]
    assert ask("Acme asks for 20% off", ("a", "b"), detail="again")["note"]
    assert len(phone.sent) == 1                         # asked twice, pushed once


def test_an_option_too_long_for_its_button_is_listed_in_full_and_the_buttons_numbered(phone, store):
    long = "Ship Monday 12-21 instead, and say it plainly: address in hand means it ships the same day"
    ask("No address by Thursday", (long, "Hold the samples"), detail="They have not sent it.")
    _, _, params = phone.sent[-1]
    assert f"They have not sent it.\n\n1. {long}\n2. Hold the samples\n\nDora suggests: " in params["text"]
    assert [row[0]["text"] for row in params["reply_markup"]["inline_keyboard"]] == [
        "1. Ship Monday 12-21 instead, and say it plainly: address…", "2. Hold the samples"]


def test_what_did_not_go_out_is_sent_again_when_the_network_is_back(phone, store):
    phone.down = True
    tool("report_to_boss", kind="notice", title="Acme replied", body="Interested.")
    ask("Send the price list?")
    assert phone.sent == [] and notifier.retry(store) == 0
    phone.down = False
    assert notifier.retry(store) == 2
    assert [text.split("\n")[0] for text in phone.texts()] == ["<b>Acme replied</b>", "<b>Your call: Send the price list?</b>"]
    assert notifier.retry(store) == 0                    # each once


def test_nothing_from_before_the_binding_is_pushed(phone, store, ctx):  # noqa: F811
    phone.down = True
    tool("report_to_boss", kind="notice", title="Old news", body="From before.")
    ctx.config["telegram_since"] = core.now().replace(year=core.now().year + 1).isoformat()
    core.refresh_settings()
    phone.down = False
    assert notifier.retry(store) == 0 and phone.sent == []


# ---------- what the boss writes from the phone ----------

def test_the_bosss_words_reach_her_as_the_bosss_and_her_answer_goes_back(phone, store, ctx):  # noqa: F811
    event = inbox.boss_message(store, "How many replies today?", channel="telegram", chat="777", message_id=41)
    assert inbox.boss_message(store, "How many replies today?", channel="telegram", chat="777",
                              message_id=41)["duplicate"]                   # the same message twice: once
    text = inbox.render(store.inbox_get(event["id"]))
    assert text.splitlines()[0] == "【老板在 Telegram 上说】" and "系统送达" not in text
    assert "How many replies today?" in text and "原样发到老板的 Telegram" in text

    delivery = inbox.delivery_id(store, event, 1)
    store.inbox_mark_delivered(event["id"], delivery)
    start([{"role": "user", "content": text, "display_kind": "internal_notification",
            "platform_message_id": f"bot:{delivery}"}])
    turn = store.turn_get("turn-1")
    assert turn["origin"] == "boss" and turn["preview"] == "How many replies today?"
    from dealora import hooks
    hooks.post_llm_call(session_id=MAIN, turn_id="turn-1", assistant_response="Three so far: **Acme** and two more.",
                        conversation_history=[])
    end()
    assert store.inbox_get(event["id"])["status"] == "done"
    assert phone.sent[-1][2] == {"chat_id": "777", "text": "Three so far: <b>Acme</b> and two more.",
                                 "parse_mode": "HTML", "disable_web_page_preview": True}


def test_the_workbenchs_cards_stay_off_the_phone(phone, store):
    # What the runtime hands back at the end of a turn carries a card for each job sent out, report
    # made and question asked (hooks.transform_llm_output): the workbench draws them, a phone cannot.
    event = inbox.boss_message(store, "Anything for me?", channel="telegram", chat="777", message_id=7)
    assert notifier.answer(store, event, 'Two things.\n\n::task{id="t_0123abcd"}\n\n::decision{id="4"}\n\n'
                                         'And a report ::report{id="9"} for you.')
    assert phone.texts()[-1] == "Two things.\n\nAnd a report for you."
    assert notifier.answer(store, event, '::task{id="t_0123abcd"}')
    assert phone.texts()[-1] == "(Done; she left no words this time.)"


def test_an_answer_that_could_not_go_out_waits_and_goes_in_order(phone, store):
    event = inbox.boss_message(store, "status?", channel="telegram", chat="777", message_id=1)
    phone.down = True
    assert not notifier.answer(store, event, "First answer")
    assert not notifier.answer(store, event, "Second answer")
    assert not notifier.answer(store, event, "")
    phone.down = False
    assert notifier.retry(store) == 3
    assert phone.texts() == ["First answer", "Second answer", "(Done; she left no words this time.)"]
    assert notifier.retry(store) == 0


def test_a_phone_turn_cut_by_a_crash_comes_back_once(phone, store, ctx):  # noqa: F811
    event = inbox.boss_message(store, "Call Acme back?", channel="telegram", chat="777", message_id=5)
    store.inbox_mark_delivered(event["id"], inbox.delivery_id(store, event, 1))
    store.inbox_mark_running(event["id"], "turn-x")
    store.turn_start("turn-x", session_id=MAIN, origin="boss", inbox_id=event["id"], preview="Call Acme back?")
    core.engine().boot()
    assert store.boss_questions_open() == [] and store.inbox_last("boss_followup") is None


# ---------- the pause ----------

def test_while_paused_she_only_answers_the_boss(phone, store, company):
    assert pause.pause(store, "2026-12-03T10:00:00+08:00") and not pause.pause(store, "2026-12-03T11:00:00+08:00")
    engine = core.engine()
    inbox.add(store, "reply", "Acme replied", "read it")
    words = inbox.boss_message(store, "What is new?", channel="telegram", chat="777", message_id=9)
    engine.feed()
    assert store.inbox_get(words["id"])["status"] == "delivered"
    assert store.inbox_last("reply")["status"] == "pending"

    sent = tool("email_send", company="acme-ltd", subject="Hi", body="Hello", kind="first")
    assert "暂停" in sent["error"]
    from dealora import hooks
    blocked = hooks.pre_tool_call(tool_name="delegate_task", args={"goal": "research Acme"}, session_id=MAIN,
                                  tool_call_id="c1")
    assert blocked["action"] == "block" and "暂停" in blocked["message"]
    assert hooks.pre_tool_call(tool_name="delegate_task", args={"action": "list"}, session_id=MAIN) is None

    assert pause.resume(store) and not pause.resume(store) and pause.note(store) is None


# ---------- what the boss writes, as the runtime hands it over ----------

class Event:
    """A message as the runtime's Telegram adapter builds it (MessageEvent, SessionSource)."""

    def __init__(self, text, chat="777", user=None, message_id=1, media=(), platform="telegram"):
        self.text, self.message_id, self.media_urls = text, message_id, list(media)
        self.source = types.SimpleNamespace(platform=types.SimpleNamespace(value=platform), chat_id=chat,
                                            user_id=chat if user is None else user)


def dispatch(*args, **kw):
    return hooks.pre_gateway_dispatch(event=Event(*args, **kw), gateway=object(), session_store=None)


def test_the_bosss_words_are_taken_from_the_runtime_and_queued_for_her(phone, store):
    assert dispatch("Any replies yet?", message_id=5)["action"] == "skip"
    event = store.inbox_last("boss_message")
    assert event["body"] == "Any replies yet?" and event["payload"] == {"channel": "telegram", "chat": "777", "message_id": 5}
    assert phone.sent == []                                      # she is free: no "after this" note

    store.turn_start("turn-busy", session_id=MAIN, origin="event", preview="Acme replied")
    dispatch("And Brightway?", message_id=6)
    dispatch("Also, lunch?", message_id=7)
    assert phone.texts() == ["Got it. She reads this as soon as she finishes what she is doing."]   # once
    assert [e["body"] for e in reversed(store.inbox_list()) if e["kind"] == "boss_message"] == [
        "Any replies yet?", "And Brightway?", "Also, lunch?"]


def test_strangers_and_other_chats_are_dropped_and_other_platforms_left_alone(phone, store, ctx):  # noqa: F811
    assert dispatch("hi", chat="999")["action"] == "skip"
    assert dispatch("hi", chat="-100", user="777")["action"] == "skip"           # the boss, but in a group
    assert store.inbox_last("boss_message") is None and phone.sent == []
    assert dispatch("hi", platform="discord") is None
    ctx.config["telegram_chat"] = ""
    core.refresh_settings()
    assert dispatch("hi") is None                       # Telegram not connected through Dealora: the runtime's


def test_pictures_without_words_are_answered_and_with_words_passed_on(phone, store):
    dispatch("", media=["/tmp/photo.jpg"])
    assert phone.texts() == ["For now she reads text messages only."] and store.inbox_last("boss_message") is None
    dispatch("This is their price list", media=["/tmp/list.pdf"], message_id=2)
    assert store.inbox_last("boss_message")["body"].startswith("This is their price list\n（老板还发了图片或文件")


def test_commands_are_answered_at_once_and_the_runtimes_own_refused(phone, store, company):
    for text in ("/help", "/today@dora_bot", "/status", "/new", "/model gpt"):
        assert dispatch(text)["action"] == "skip"
    help_text, today_text, status_text, refused, refused_too = phone.texts()
    assert help_text.startswith("Write to talk to Dora.") and "/pause pause her" in help_text
    assert today_text == ("Today so far: companies found 1, researched 0; first emails 0, follow-ups 0; replies 0; "
                          "meetings booked 0.")
    assert status_text.startswith("Idle, waiting for the next thing.") and "Spent today (estimated)" in status_text
    assert refused == refused_too == "That command does not work here. Write to talk to Dora; /help lists what does."
    assert store.inbox_last("boss_message") is None

    dispatch("/pause")
    dispatch("/pause")
    assert pause.since(store) and "Paused since" in phone_part.status(store)
    dispatch("/resume")
    dispatch("/resume")
    assert phone.texts()[-4:] == [
        "Paused: she stops after what she is doing now, sends no email and starts no new work. She still answers you. "
        "/resume lets her carry on.", "She is already paused. /resume lets her carry on.", "She is back at work.",
        "She was not paused."]

    dispatch("/decisions")
    assert phone.texts()[-1] == "Nothing waits for your decision."
    ask("Send Acme the price list?")
    phone.sent.clear()
    dispatch("/decisions")
    assert phone.sent[0][2]["text"].startswith("<b>Your call: Send Acme the price list?</b>") and phone.sent[0][2]["reply_markup"]


def test_the_status_names_her_work_in_the_bosss_words(phone, store):
    store.turn_start("t-results", session_id="sess-main", origin="worker_result", preview="deleg_aa11 deleg_bb22")
    status = phone_part.status(store)
    assert "Doing: reading what her sub-agents brought back" in status and "deleg_" not in status
    store.turn_end("t-results", outcome="completed")
    store.turn_start("t-event", session_id="sess-main", origin="event", preview="Acme replied")
    assert "Doing: Acme replied" in phone_part.status(store)


def test_a_tapped_option_is_the_bosss_decision_for_her_once(phone, store):
    asked = ask("Offer Acme 10% off?", ("Yes, 10%", "No discount"))
    data = f"dealora:d:{asked['decision_id']}:1"
    assert telegram_bot.choose(data) == ("Passed to Dora", "No discount")
    event = store.inbox_last("boss_message")
    assert event["body"] == 'About "Offer Acme 10% off?", I pick the option you gave: "No discount"'
    assert inbox.render(event).splitlines()[0] == "【老板在 Telegram 上说】"
    assert telegram_bot.choose(f"dealora:d:{asked['decision_id']}:0") == (
        'Already decided: About "Offer Acme 10% off?", I pick the option you gave: "No discount"', None)    # a second tap
    assert tool("decision_resolve", id=asked["decision_id"], answer="No discount")["resolved"]
    assert telegram_bot.choose(data)[0] == "Already decided: No discount"
    assert telegram_bot.choose("dealora:d:999:0") == ("This decision is no longer there", None)
    assert telegram_bot.choose("dealora:picked") == ("This decision is no longer there", None)


@pytest.mark.parametrize("channels", [("telegram", "whatsapp"), ("whatsapp", "telegram")])
def test_a_decision_is_queued_once_across_phones(phone, store, monkeypatch, channels):
    monkeypatch.setattr(notifier.PHONES["whatsapp"], "chat", staticmethod(lambda: "15550001234"))
    monkeypatch.setattr(notifier.PHONES["whatsapp"], "decision", staticmethod(lambda decision: None))
    asked = ask("Offer Acme 10% off?", ("Yes, 10%", "No discount"))
    first, second = channels
    assert phone_part.choose(first, asked["decision_id"], 1) == ("", "No discount")
    event = store.inbox_last("boss_message")
    reply, option = phone_part.choose(second, asked["decision_id"], 0)
    assert option is None
    assert reply == f"Already decided: {event['body']}"
    events = [e for e in store.inbox_list() if e["kind"] == "boss_message"]
    assert len(events) == 1
    assert events[0]["payload"]["channel"] == first
    assert events[0]["payload"]["chat"] == notifier.PHONES[first].chat()
    assert store.decision_get(asked["decision_id"])["status"] == "pending"
    other = ask("Call Acme today?")
    assert phone_part.choose(second, other["decision_id"], 0) == ("", "Yes")


def test_regular_phone_messages_keep_their_channel_specific_identity(phone, store):
    first = inbox.boss_message(store, "Hello", channel="telegram", chat="777", message_id=1)
    second = inbox.boss_message(store, "Hello", channel="whatsapp", chat="777", message_id=1)
    assert first["id"] != second["id"]
    assert inbox.boss_message(store, "Hello", channel="telegram", chat="777", message_id=1)["duplicate"]


def test_a_tap_stops_the_spinner_and_marks_the_choice_and_strangers_get_nothing(phone, store):
    asked = ask("Call Acme today?")

    def tap(user, data):
        query = types.SimpleNamespace(id="q1", data=data, from_user=types.SimpleNamespace(id=user),
                                      message=types.SimpleNamespace(message_id=88))
        asyncio.run(telegram_bot.on_button(types.SimpleNamespace(callback_query=query)))

    phone.sent.clear()
    tap(999, f"dealora:d:{asked['decision_id']}:0")
    assert [(m, p.get("text")) for _, m, p in phone.sent] == [("answerCallbackQuery", "")]
    assert store.inbox_last("boss_message") is None
    phone.sent.clear()
    tap(777, f"dealora:d:{asked['decision_id']}:0")
    (_, answered, toast), (_, edited, markup) = phone.sent
    assert answered == "answerCallbackQuery" and toast["text"] == "Passed to Dora"
    assert edited == "editMessageReplyMarkup" and markup["message_id"] == 88
    assert markup["reply_markup"]["inline_keyboard"][0][0]["text"] == "✓ You chose: Yes"


def test_the_command_menu_is_set_once_for_the_bosss_chat(phone, store, monkeypatch):
    monkeypatch.setattr(notifier, "_menu_set", False)
    notifier.retry(store)
    notifier.retry(store)
    menus = [params for _, method, params in phone.sent if method == "setMyCommands"]
    assert len(menus) == 1 and menus[0]["scope"] == {"type": "chat", "chat_id": "777"}
    assert [c["command"] for c in menus[0]["commands"]] == ["status", "today", "decisions", "pause", "resume", "help"]
