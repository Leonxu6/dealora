"""The tools as the employee calls them: handler(args) -> JSON string, against a temp store.

No Hermes: the store is put into core directly, there is no plugin context (settings fall back
to their defaults, nothing counts as a sub-agent) and the clock is fixed.
"""

import json
import re
from datetime import datetime, timedelta

import pytest

import dealora
from dealora import core, hooks, inbox, schemas, tools
from dealora.clock import TZ

NOW = datetime(2026, 12, 3, 10, 0, tzinfo=TZ)          # a Thursday morning in Hong Kong

EXPECTED = {
    "company_add", "company_update", "company_get", "company_list",
    "email_send", "email_inbox", "email_thread", "email_mark_handled",
    "agenda_add", "agenda_cancel", "agenda_reschedule", "agenda_list",
    "decision_ask", "decision_resolve", "decision_list", "report_to_boss", "answer_later",
    "work_order_list", "work_order_get", "worklog_get",
}


@pytest.fixture(autouse=True)
def plugin(store, monkeypatch):
    monkeypatch.setattr(core, "_store", store)
    monkeypatch.setattr(core, "_ctx", None)
    monkeypatch.setattr(core, "_settings", {})
    monkeypatch.setattr(core, "now", lambda: NOW)


def call(tool, /, **args):
    return json.loads(tools.HANDLERS[tool](args))


def at(**delta):
    return (NOW + timedelta(**delta)).isoformat(timespec="seconds")


def follow_ups(store, company_id):
    return [a for a in store.agenda_list(company_id=company_id) if a["kind"] == "follow_up"]


def first_email(company="acme-ltd"):
    return call("email_send", company=company, subject="你好", body="我是 Dora", kind="first")


# ---------- the registry ----------

def test_handlers_and_schemas_hold_the_same_20_tools():
    names = [schema["name"] for schema in schemas.ALL]
    assert len(names) == 20 and set(names) == EXPECTED == set(tools.HANDLERS)
    assert schemas.DORA_ONLY == ("agenda_add", "agenda_cancel", "agenda_reschedule", "decision_ask",
                                 "decision_resolve", "answer_later", "report_to_boss")
    for schema in schemas.ALL:
        params = schema["parameters"]
        assert set(params.get("required", [])) <= set(params["properties"]), schema["name"]
        assert re.search(r"[一-鿿]", schema["description"]), schema["name"]
    text = json.dumps(schemas.ALL, ensure_ascii=False).lower()
    assert not any(word in text for word in ("任务卡", "看板", "kanban"))
    stage = schemas.COMPANY_UPDATE["parameters"]["properties"]["stage"]
    assert "parked" in stage["enum"] and "暂缓，先不处理" in stage["description"]


def test_company_add_and_list_still_work(store, company):
    again = call("company_add", name="Acme Ltd")
    assert again["already_exists"] and again["company"]["id"] == company["id"]
    added = call("company_add", name="New Co", website="https://new.example")
    assert added["company"]["stage"] == "new"
    assert added["notes_file"] == str(core.desk() / "companies" / "new-co.md")
    call("company_update", company="new-co", notes_path="/somewhere/else.md")
    assert call("company_get", company="new-co")["notes_file"] == "/somewhere/else.md"
    listed = call("company_list", stage="researched")
    assert [c["slug"] for c in listed["companies"]] == ["acme-ltd"]
    assert listed["counts"]["new"] == 1 and listed["counts"]["parked"] == 0
    assert "error" in call("company_get", company="nobody") and "error" in call("company_add")


# ---------- agenda ----------

def test_agenda_add_takes_exactly_one_time_not_in_the_past(store, company):
    added = call("agenda_add", title="给 Acme 找联系人", in_hours=1.5, company="acme-ltd", note="官网没有邮箱",
                 skill="find-contact")
    reminder = added["reminder"]
    assert reminder == {"id": reminder["id"], "title": "给 Acme 找联系人", "due_at": "2026-12-03T11:30:00+08:00",
                        "company": "Acme Ltd", "company_slug": "acme-ltd", "kind": "next_step",
                        "skill": "find-contact", "note": "官网没有邮箱", "status": "open"}
    assert "note" not in added and store.agenda_get(reminder["id"])["created_by"] == "dora"
    saved = store.get_company(company["id"])
    assert saved["next_action"] == "给 Acme 找联系人" and saved["next_action_at"] == reminder["due_at"]

    again = call("agenda_add", title="给 Acme 找联系人", in_hours=2, company=company["id"])
    assert again["reminder"]["id"] == reminder["id"] and again["note"] == "已有一条相同的日程，没有重复添加"
    assert len(store.agenda_list()) == 1

    plain = call("agenda_add", title="看一眼行业新闻", due_at="2026-12-04T09:30")["reminder"]   # no offset: Hong Kong
    assert plain["due_at"] == "2026-12-04T09:30:00+08:00" and plain["kind"] == "reminder" and plain["company"] is None
    assert call("agenda_add", title="UTC 写法", due_at="2026-12-04T01:30:00Z")["reminder"]["due_at"] == plain["due_at"]
    assert "reminder" in call("agenda_add", title="三分钟前也收", in_hours=-0.05)

    for bad in ({}, {"due_at": "2026-12-04T09:30", "in_hours": 2}, {"due_at": "明天早上"}, {"in_hours": "很快"},
                {"due_at": "2026-12-03T09:00"}, {"in_hours": -1}, {"in_hours": 1, "company": "nobody"}):
        assert "error" in call("agenda_add", title="不该排上", **bad), bad
    assert "error" in call("agenda_add", in_hours=1)
    assert len(store.agenda_list()) == 4


def test_agenda_list_groups_by_time(store, company):
    late = store.agenda_add("早该做的", at(hours=-1), company_id=company["id"])
    handed = store.agenda_add("已经交给她的", at(hours=-2))
    event = store.inbox_add("agenda_due", 40, "到点", "body", payload={"agenda_ids": [handed["id"]]})
    store.agenda_mark_due([handed["id"]], event["id"])
    soon = store.agenda_add("今天下午", at(hours=5), skill="follow-up")
    tomorrow = store.agenda_add("明天", at(days=1))
    far = store.agenda_add("下个月", at(days=30), company_id=company["id"])

    out = call("agenda_list")
    assert out["now"] == "2026-12-03T10:00+08:00" and "company" not in out
    assert [r["id"] for r in out["overdue"]] == [handed["id"], late["id"]]
    assert out["overdue"][0]["handed"] is True
    assert out["overdue"][1] == {"id": late["id"], "title": "早该做的", "due_at": "2026-12-03T09:00:00+08:00",
                                 "company": "Acme Ltd", "company_slug": "acme-ltd", "kind": "next_step", "skill": None}
    assert [r["id"] for r in out["today"]] == [soon["id"]] and out["today"][0]["skill"] == "follow-up"
    assert [r["id"] for r in out["later"]] == [tomorrow["id"]] and out["later_not_shown"] == 1
    counts = out["counts"]
    assert (counts["overdue"], counts["handed"], counts["later_today"], counts["open_total"]) == (1, 1, 1, 5)
    assert counts["next"]["title"] == "今天下午"

    wide = call("agenda_list", days=60)
    assert [r["id"] for r in wide["later"]] == [tomorrow["id"], far["id"]] and wide["later_not_shown"] == 0
    mine = call("agenda_list", company="Acme Ltd", days=60)
    assert mine["company"] == "Acme Ltd" and mine["today"] == []
    assert [r["id"] for r in mine["overdue"]] == [late["id"]] and [r["id"] for r in mine["later"]] == [far["id"]]

    store.inbox_mark_done(event["id"])        # its event is over and it is still open: plainly overdue again
    assert "handed" not in call("agenda_list")["overdue"][0]
    assert "error" in call("agenda_list", days=-1) and "error" in call("agenda_list", company="nobody")


def test_agenda_reschedule_moves_the_time_and_keeps_the_context(store, company):
    reminder = call("agenda_add", title="给 Acme 打电话", in_hours=2, company="acme-ltd", note="对方说周四有空")["reminder"]
    other = call("agenda_add", title="给 Acme 寄资料", in_hours=30, company="acme-ltd")["reminder"]

    moved = call("agenda_reschedule", id=reminder["id"], due_at="2026-12-05T15:00", note="对方改到周六")
    assert moved["rescheduled"] and moved["reminder"]["due_at"] == "2026-12-05T15:00:00+08:00"
    assert moved["reminder"]["title"] == "给 Acme 打电话" and moved["reminder"]["company"] == "Acme Ltd"
    assert moved["reminder"]["note"] == "对方说周四有空\n改期：对方改到周六"
    # The company's recorded next step is the other reminder, so its time stays.
    assert store.get_company(company["id"])["next_action_at"] == other["due_at"]

    later = call("agenda_reschedule", id=other["id"], in_hours=48)["reminder"]
    assert later["due_at"] == "2026-12-05T10:00:00+08:00" and later["note"] is None
    assert store.get_company(company["id"])["next_action_at"] == later["due_at"]

    event = store.inbox_add("agenda_due", 40, "到点", "body")      # one already handed to her goes back to waiting
    store.agenda_mark_due([reminder["id"]], event["id"])
    assert call("agenda_reschedule", id=reminder["id"], in_hours=3)["reminder"]["status"] == "open"
    assert store.agenda_settle_event(event["id"]) == 0

    for bad in ({"id": reminder["id"]}, {"id": reminder["id"], "in_hours": 1, "due_at": "2026-12-05T15:00"},
                {"id": reminder["id"], "due_at": "2026-12-01T09:00"}, {"id": 999, "in_hours": 1}, {"in_hours": 1}):
        assert "error" in call("agenda_reschedule", **bad), bad
    store.agenda_done(reminder["id"])
    assert "error" in call("agenda_reschedule", id=reminder["id"], in_hours=1)


def test_line_breaks_the_model_escaped_twice_become_real_ones(store, company):
    # Some models send a line break as the two characters backslash and n.
    reminder = call("agenda_add", title="跟进 Acme", in_hours=2, company="acme-ltd", note="角度：价格\\n\\n钩子：交期")["reminder"]
    assert reminder["note"] == "角度：价格\n\n钩子：交期"
    moved = call("agenda_reschedule", id=reminder["id"], in_hours=4, note="对方出差\\r\\n下周再说")["reminder"]
    assert moved["note"] == "角度：价格\n\n钩子：交期\n改期：对方出差\n下周再说"
    call("company_update", company="acme-ltd", last_intent="想要报价\\n先看样品")
    assert store.get_company(company["id"])["last_intent"] == "想要报价\n先看样品"


def test_agenda_cancel_needs_a_reason(store, company):
    reminder = call("agenda_add", title="跟进 Acme 的报价", in_hours=24, company="acme-ltd")["reminder"]
    assert "error" in call("agenda_cancel", id=reminder["id"])
    assert "error" in call("agenda_cancel", id=reminder["id"], reason="  ")
    assert store.agenda_get(reminder["id"])["status"] == "open"

    done = call("agenda_cancel", id=reminder["id"], reason="对方已经约了演示")
    assert done["cancelled"] and done["reminder"]["status"] == "cancelled"
    assert "对方已经约了演示" in done["reminder"]["note"] and store.agenda_list() == []
    assert store.company_events(company["id"])[0]["detail"]["agenda_cancelled"] == reminder["id"]

    again = call("agenda_cancel", id=reminder["id"], reason="再取消一次")
    assert again["cancelled"] is False and "note" in again
    assert "error" in call("agenda_cancel", id=404, reason="没有这条")

    daily = store.agenda_add("每日复盘", at(hours=8), kind="recurring", recur="daily@18:00", created_by="system")
    assert "error" in call("agenda_cancel", id=daily["id"], reason="今天不想做")
    assert store.agenda_get(daily["id"])["status"] == "open"


def test_closing_a_reminder_clears_or_updates_the_companys_next_action(store, company):
    # Cancelling the only reminder clears next_action and next_action_at.
    only = call("agenda_add", title="给 Acme 找联系人", in_hours=2, company="acme-ltd")["reminder"]
    call("agenda_cancel", id=only["id"], reason="已经找到了")
    saved = store.get_company(company["id"])
    assert saved["next_action"] is None and saved["next_action_at"] is None

    # With a follow-up and another reminder, cancelling the recorded one falls back to the remaining follow-up.
    first_email()
    follow = store.agenda_list(company_id=company["id"])[0]
    prep = call("agenda_add", title="查 Acme 新门店", in_hours=4, company="acme-ltd")["reminder"]
    assert store.get_company(company["id"])["next_action"] == "查 Acme 新门店"
    call("agenda_cancel", id=prep["id"], reason="门店还没开")
    saved = store.get_company(company["id"])
    assert saved["next_action"] == "等回复；到期没回就跟进" and saved["next_action_at"] == follow["due_at"]

    # When the last reminder is handed over and settled as done, next_action is cleared.
    event = inbox.agenda_due(store, [store.agenda_get(follow["id"])])
    assert store.get_company(company["id"])["next_action"] == "等回复；到期没回就跟进"
    inbox.settle(store, event["id"])
    saved = store.get_company(company["id"])
    assert saved["next_action"] is None and saved["next_action_at"] is None

    # Non-timed notes (like a bounce or manual note) stay until overwritten, unless the company is closed.
    call("company_update", company="acme-ltd", next_action="等周五电话确认", next_action_at="")
    extra = call("agenda_add", title="发样品清单", in_hours=3, company="acme-ltd")["reminder"]
    store.agenda_done(extra["id"])
    assert store.get_company(company["id"])["next_action"] is None
    call("company_update", company="acme-ltd", next_action="等周五电话确认")
    closed = call("company_update", company="acme-ltd", stage="closed", close_reason="项目取消")
    assert closed["company"]["next_action"] is None and closed["company"]["next_action_at"] is None


@pytest.mark.parametrize("source", ["bounce", "manual"])
def test_closing_unrelated_reminders_preserves_untimed_notes(store, company, source):
    first = call("agenda_add", company="acme-ltd", title="Review", in_hours=2)["reminder"]
    last = call("agenda_add", company="acme-ltd", title="Research", in_hours=4)["reminder"]
    if source == "bounce":
        inbox.bounced(store, company, {"id": 1}, company["contact_email"], "Mailbox unavailable")
    else:
        store.update_company(company["id"], next_action="Call the owner", next_action_at=None)
    before = store.get_company(company["id"])
    assert before["next_action"] and not before["next_action_at"]

    call("agenda_cancel", id=first["id"], reason="No longer relevant")
    assert store.get_company(company["id"])["next_action"] == before["next_action"]
    store.agenda_done(last["id"])
    after = store.get_company(company["id"])
    assert after["next_action"] == before["next_action"]
    assert after["next_action_at"] == before["next_action_at"]


# ---------- email ----------

def test_first_email_leaves_one_follow_up_and_cannot_be_sent_twice(store, company):
    sent = first_email()
    assert sent["sent"] and sent["to"] == "buyer@acme.example"
    [reminder] = store.agenda_list(company_id=company["id"])
    assert (reminder["kind"], reminder["created_by"], reminder["skill"]) == ("follow_up", "system", "follow-up")
    assert reminder["due_at"] == "2026-12-08T10:00:00+08:00"   # 3 working days after Thursday 10:00
    assert reminder["title"] == "跟进 Acme Ltd（到期没回就跟进）" and f"邮件 #{sent['email_id']}" in reminder["note"]
    assert sent["follow_up"] == {"id": reminder["id"], "title": reminder["title"], "due_at": reminder["due_at"]}
    saved = store.get_company(company["id"])
    assert saved["stage"] == "emailed" and saved["next_action"] == "等回复；到期没回就跟进"
    assert saved["next_action_at"] == reminder["due_at"]

    again = call("email_send", company="acme-ltd", subject="你好", body="再发一遍", kind="first")
    assert again == {"error": f"这家公司已经发过首封了（邮件 #{sent['email_id']}）。"
                              "要再联系请用 kind=follow_up，回对方的来信用 kind=reply。"}
    assert store.outbound_count(company["id"]) == 1
    assert [a["id"] for a in store.agenda_list(company_id=company["id"])] == [reminder["id"]]


def test_each_follow_up_restarts_the_clock_and_the_third_email_points_to_closing(store, company):
    first_email()
    [first] = follow_ups(store, company["id"])
    call("email_send", company="acme-ltd", subject="再问一次", body="换个角度", kind="follow_up")
    [second] = follow_ups(store, company["id"])
    assert second["id"] != first["id"] and store.agenda_get(first["id"])["status"] == "cancelled"
    assert second["title"] == "跟进 Acme Ltd（到期没回就跟进）"

    call("email_send", company="acme-ltd", subject="最后一次", body="不合适回我一句就行", kind="follow_up")
    [third] = follow_ups(store, company["id"])
    assert third["title"] == "跟进 Acme Ltd（已经跟进过两次：到期仍没回就结案）" and "已发 3 封" in third["note"]
    assert store.get_company(company["id"])["next_action"] == "等回复；已经跟进过两次：到期仍没回就结案"


def test_reply_cancels_only_the_follow_up_and_goes_out_once(store, company):
    first_email()
    own = call("agenda_add", title="准备 Acme 的演示材料", in_hours=5, company="acme-ltd")["reminder"]
    inbound = store.receive_email(company["id"], "buyer@acme.example", "dora@dealora.example", "Re: 你好", "多少钱？")
    [old] = follow_ups(store, company["id"])

    replied = call("email_send", company="acme-ltd", subject="Re: 你好", body="价格是这样的", kind="reply")
    assert replied["sent"] and store.get_email(replied["email_id"])["in_reply_to"] == inbound["id"]
    assert store.agenda_get(old["id"])["status"] == "cancelled" and store.agenda_get(own["id"])["status"] == "open"
    [new] = follow_ups(store, company["id"])
    assert new["id"] == replied["follow_up"]["id"] != old["id"]
    assert new["title"] == "跟进 Acme Ltd（对方回过信，到期没再回就跟进一次）"

    again = call("email_send", company="acme-ltd", subject="Re: 你好", body="再回一遍", kind="reply")
    assert again == {"error": f"这封来信已经回复过了（邮件 #{replied['email_id']}），不要重复回复。确实还要补发一封，用 kind=follow_up。"}
    assert store.outbound_count(company["id"]) == 2
    assert [a["id"] for a in store.agenda_list(company_id=company["id"])] == [own["id"], new["id"]]


def test_email_send_keeps_its_rules(store, company):
    store.update_company(company["id"], stage="demo_booked")
    sent = call("email_send", company="acme-ltd", subject="确认时间", body="周五见", kind="first")
    assert sent["sent"] and sent["follow_up"] is None and store.agenda_list() == []
    assert store.get_company(company["id"])["stage"] == "demo_booked"

    store.add_company("No Contact Co")
    assert "contact_email" in call("email_send", company="No Contact Co", subject="s", body="b", kind="first")["error"]
    assert "error" in call("email_send", company="acme-ltd", subject="", body="b", kind="follow_up")
    assert "error" in call("email_send", company="acme-ltd", subject="s", body="b", kind="newsletter")
    store.update_company(company["id"], do_not_contact=1)
    assert "error" in call("email_send", company="acme-ltd", subject="s", body="b", kind="follow_up")
    assert store.outbound_count(company["id"]) == 1


def test_email_send_respects_the_send_window(store, company, monkeypatch):
    monkeypatch.setattr(core, "setting", lambda key, default=None:
                        "hk_business_hours" if key == "send_window" else core.DEFAULTS.get(key, default))
    monkeypatch.setattr(core, "now", lambda: NOW + timedelta(days=2))        # Saturday
    refused = first_email()
    assert "周六" in refused["error"] and "agenda_add" in refused["error"]
    assert store.outbound_count(company["id"]) == 0 and store.agenda_list() == []
    monkeypatch.setattr(core, "now", lambda: NOW)
    assert first_email()["sent"]


def test_unsubscribe_closes_the_company_and_cancels_its_reminders(store, company):
    first_email()
    call("agenda_add", title="给 Acme 准备案例", in_hours=5, company="acme-ltd")
    other = store.add_company("Other Co")
    keep = store.agenda_add("别家的事", at(hours=3), company_id=other["id"])
    inbound = store.receive_email(company["id"], "buyer@acme.example", "dora@dealora.example", "Re: 你好", "别再发了")

    out = call("email_mark_handled", email_id=inbound["id"], intent="unsubscribe")
    assert out["handled"] == inbound["id"] and out["agenda_cancelled"] == 2
    closed = out["company"]
    assert (closed["stage"], closed["do_not_contact"], closed["last_intent"]) == ("closed", 1, "unsubscribe")
    assert closed["close_reason"] == "对方要求不要再联系"
    assert store.agenda_list(company_id=company["id"]) == []
    assert [a["id"] for a in store.agenda_list()] == [keep["id"]]
    assert store.get_email(inbound["id"])["status"] == "handled"
    assert "error" in call("agenda_add", title="再试一次", in_hours=1, company="acme-ltd")
    assert "error" in call("email_send", company="acme-ltd", subject="s", body="b", kind="follow_up")


def test_a_proposed_meeting_waits_for_confirmation(store, company):
    first_email()
    assert follow_ups(store, company["id"])
    inbound = store.receive_email(company["id"], "buyer@acme.example", "dora@dealora.example", "Re: 你好", "周五三点")
    inbox.reply_arrived(store, inbound["id"])
    assert not follow_ups(store, company["id"])
    pending = call("email_mark_handled", email_id=inbound["id"], intent="interested")
    assert pending["company"]["stage"] == "replied"
    confirmed = call("email_mark_handled", email_id=inbound["id"], intent="meeting_agreed")
    assert confirmed["company"]["stage"] == "demo_booked"
    assert store.get_email(inbound["id"])["intent"] == "meeting_agreed"


def test_meeting_agreed_books_the_demo_and_other_intents_mark_replied(store, company):
    first_email()
    own = call("agenda_add", title="准备 Acme 的演示", in_hours=5, company="acme-ltd")["reminder"]
    inbound = store.receive_email(company["id"], "buyer@acme.example", "dora@dealora.example", "Re: 你好", "周五三点")
    out = call("email_mark_handled", email_id=inbound["id"], intent="meeting_agreed")
    assert out["company"]["stage"] == "demo_booked" and out["agenda_cancelled"] == 1
    assert [a["id"] for a in store.agenda_list(company_id=company["id"])] == [own["id"]]

    other = store.add_company("Other Co", contact_email="boss@other.example")
    sent = first_email("Other Co")
    question = store.receive_email(other["id"], "boss@other.example", "dora@dealora.example", "Re: 你好", "多少钱？")
    out = call("email_mark_handled", email_id=question["id"], intent="price")
    assert out["company"]["stage"] == "replied" and "agenda_cancelled" not in out
    assert len(follow_ups(store, other["id"])) == 1
    assert "error" in call("email_mark_handled", email_id=sent["email_id"], intent="price")     # not a received email
    assert "error" in call("email_mark_handled", email_id=question["id"], intent="confused")
    assert "error" in call("email_mark_handled", intent="price")


# ---------- companies ----------

def test_company_update_can_clear_nullable_text_field(store, company):
    call("company_update", company="acme-ltd", website=None, contact_email=None)

    saved = store.get_company(company["id"])
    assert saved["website"] is None and saved["contact_email"] is None
    assert saved["stage"] == "researched"


def test_company_update_can_clear_fit(store, company):
    assert call("company_update", company="acme-ltd", fit="yes")["company"]["fit"] == "yes"
    call("company_update", company="acme-ltd", fit=None)

    saved = store.get_company(company["id"])
    assert saved["fit"] is None


@pytest.mark.parametrize("bad_flag", [None, "", 0, "false"])
def test_invalid_contact_flag_cannot_undo_an_unsubscribe(store, company, mailbox, bad_flag):
    stop = store.receive_email(company["id"], "buyer@acme.example", "owner@shop.example", "Stop", "Unsubscribe")
    call("email_mark_handled", email_id=stop["id"], intent="unsubscribe")
    update = call("company_update", company="acme-ltd", website=None, do_not_contact=bad_flag)
    assert "error" in update
    saved = store.get_company(company["id"])
    assert saved["do_not_contact"] == 1 and saved["website"] == company["website"]
    assert "error" in first_email() and not mailbox.sent


def test_a_cleared_stage_tracks_the_next_email_and_reply(store, company):
    assert call("company_update", company="acme-ltd", stage=None)["company"]["stage"] is None
    assert "null" not in call("company_list")["counts"]
    assert first_email()["sent"]
    assert store.get_company(company["id"])["stage"] == "emailed"
    reply = store.receive_email(company["id"], "buyer@acme.example", "owner@shop.example", "Re: Hi", "Prices?")
    call("company_update", company="acme-ltd", stage=None)
    inbox.reply_arrived(store, reply["id"])
    assert store.get_company(company["id"])["stage"] == "replied"
    call("company_update", company="acme-ltd", stage=None)
    call("email_mark_handled", email_id=reply["id"], intent="price")
    assert store.stage_counts()["replied"] == 1


def test_closing_a_company_cancels_its_reminders(store, company):
    call("agenda_add", title="给 Acme 找联系人", in_hours=3, company="acme-ltd")
    store.agenda_add("跟进 Acme", at(hours=72), company_id=company["id"], kind="follow_up", created_by="system")
    assert "error" in call("company_update", company="acme-ltd", stage="closed")          # no close_reason
    assert len(store.agenda_list(company_id=company["id"])) == 2

    flagged = call("company_update", company="acme-ltd", do_not_contact=True)           # stops the chasing only
    assert flagged["agenda_cancelled"] == 1
    assert [a["kind"] for a in store.agenda_list(company_id=company["id"])] == ["next_step"]

    out = call("company_update", company="acme-ltd", stage="closed", close_reason="不是目标客户")
    assert out["company"]["stage"] == "closed" and out["agenda_cancelled"] == 1
    assert "error" in call("company_update", company="acme-ltd", close_reason=None)
    assert store.agenda_list(company_id=company["id"]) == []
    cancelled = store.agenda_list(status="cancelled", company_id=company["id"])
    assert len(cancelled) == 2 and "公司已结案" in cancelled[0]["note"]

    parked = call("company_update", company="acme-ltd", stage="parked")
    assert parked["company"]["stage"] == "parked" and "agenda_cancelled" not in parked


def test_company_get_shows_agenda_and_recent_work_orders(store, company):
    reminder = call("agenda_add", title="给 Acme 找联系人", in_hours=3, company="acme-ltd", note="先看领英",
                    skill="find-contact")["reminder"]
    gone = store.agenda_add("已经取消的", at(hours=4), company_id=company["id"])
    store.agenda_cancel(gone["id"], "不做了")
    for n in range(7):
        order = store.work_order_add(f"调研 Acme 第 {n} 次", "brief", company_id=company["id"])
        with store.connect() as db:
            db.execute("UPDATE work_orders SET created_at = ? WHERE id = ?", (at(minutes=n - 60), order["id"]))
    store.work_order_add("别家的活", "brief")

    out = call("company_get", company=company["id"])
    assert out["company"]["slug"] == "acme-ltd" and "open_tasks" not in out
    assert out["agenda"] == [{"id": reminder["id"], "title": "给 Acme 找联系人", "due_at": reminder["due_at"],
                              "kind": "next_step", "skill": "find-contact", "note": "先看领英"}]
    assert [o["goal"] for o in out["work_orders"]] == [f"调研 Acme 第 {n} 次" for n in (6, 5, 4, 3, 2)]
    assert set(out["work_orders"][0]) == {"id", "goal", "status", "created_at"}


# ---------- waiting for the boss ----------

def test_decisions_are_asked_listed_and_resolved(store, company):
    four = {"recommendation": "維持原價：對方還沒看過演示", "deadline_in_hours": 24, "default_action": "先維持原價回覆"}
    asked = call("decision_ask", title="Acme 要求打八折", detail="对方说预算有限。", company="acme-ltd",
                 options=["同意八折", "维持原价"], **four)
    assert asked == {"decision_id": asked["decision_id"], "next": tools.NEXT_DECISION_ASKED}
    again = call("decision_ask", title="Acme 要求打八折", detail="再问一次", company="acme-ltd",
                 options=["同意八折", "维持原价"], **four)
    assert again["decision_id"] == asked["decision_id"] and "note" in again
    assert "error" in call("decision_ask", title="没有说明")
    general = call("decision_ask", title="要不要做电商行业", detail="最近回信率低", options='["做", "不做"]',
                   recommendation="做", deadline_at=at(days=2), default_action="先不做")

    pending = call("decision_list")["decisions"]
    assert [d["id"] for d in pending] == [general["decision_id"], asked["decision_id"]]
    assert pending[0]["options"] == ["做", "不做"] and pending[0]["company"] is None
    assert pending[1]["company"] == "Acme Ltd" and pending[1]["options"] == ["同意八折", "维持原价"]
    assert pending[1]["status"] == "pending" and pending[1]["detail"].startswith("对方说预算有限")
    assert pending[1]["recommendation"].startswith("維持原價") and pending[1]["default_action"] == "先維持原價回覆"
    assert pending[1]["deadline"] == core.iso(NOW + timedelta(hours=24))
    assert pending[0]["deadline"] == core.iso(NOW + timedelta(days=2))

    done = call("decision_resolve", id=asked["decision_id"], answer="维持原价")
    assert done["resolved"] and "next" in done
    assert (done["decision"]["status"], done["decision"]["answer"], done["decision"]["company"]) == \
        ("resolved", "维持原价", "Acme Ltd")
    assert [d["id"] for d in call("decision_list")["decisions"]] == [general["decision_id"]]
    assert [d["id"] for d in call("decision_list", status="resolved")["decisions"]] == [asked["decision_id"]]
    assert len(call("decision_list", status="all")["decisions"]) == 2

    late = call("decision_resolve", id=asked["decision_id"], answer="还是打八折吧")
    assert late["resolved"] is False and late["decision"]["answer"] == "维持原价"
    for bad in ({"id": general["decision_id"]}, {"answer": "好"}, {"id": 99, "answer": "好"}):
        assert "error" in call("decision_resolve", **bad), bad
    assert "error" in call("decision_list", status="maybe")


def test_answer_later_records_the_question_against_the_running_turn(store):
    store.turn_start("turn-7", session_id="s", origin="event", inbox_id=3)
    out = call("answer_later", question="这周发了多少封首信？", doing="在处理 Acme 的回信")
    [question] = store.boss_questions_open()
    assert out == {"question_id": question["id"], "next": "已记下。先把手头的事做完，这一轮结束后系统会提醒你回答老板。"}
    assert (question["question"], question["context"], question["source"], question["turn_id"]) == \
        ("这周发了多少封首信？", "在处理 Acme 的回信", "tool", "turn-7")

    second = call("answer_later", question="另外，Acme 回了吗？")
    assert second["question_id"] != question["id"] and "note" not in second
    hooks.on_session_end(session_id="s", turn_id="turn-7", completed=True)
    first, other = store.boss_questions_open()
    assert first["turn_id"] == other["turn_id"] == "turn-7"
    assert other["id"] == second["question_id"] and other["question"] == "另外，Acme 回了吗？"
    assert first["inbox_id"] != other["inbox_id"]
    assert inbox.settle(store, first["inbox_id"])
    assert store.boss_questions_open() == [other]
    assert inbox.settle(store, other["inbox_id"]) and not store.boss_questions_open()

    third = call("answer_later", question="没有在跑的一轮也能记")
    assert third["question_id"] != question["id"] and "note" not in third
    assert store.boss_questions_open()[-1]["turn_id"] is None
    assert "error" in call("answer_later", doing="没有问题")


# ---------- work orders and the work log ----------

def test_work_orders_can_be_listed_and_read(store, company):
    goal = "调研 Acme Ltd 的业务、规模和缺客户的迹象，" * 6
    done = store.work_order_add(goal, "公司：acme-ltd\n要你做：调研", company_id=company["id"], skill="research-company")
    store.work_order_update(done["id"], status="done", result={"status": "done", "did": "读了官网"}, result_raw="原文",
                            tools=[{"tool": "web_search"}], child_session="child-1", duration_ms=90000,
                            finished_at=at(minutes=5))
    failed = store.work_order_add("找联系人", "brief b")
    store.work_order_update(failed["id"], status="failed", result_raw="我没按格式回答", finished_at=at(minutes=6))
    running = store.work_order_add("找新公司", "brief c", skill="find-companies")

    listed = call("work_order_list")["work_orders"]
    assert {o["id"] for o in listed} == {done["id"], failed["id"], running["id"]}
    row = next(o for o in listed if o["id"] == done["id"])
    assert set(row) == {"id", "goal", "company", "skill", "status", "created_at", "finished_at"}
    assert len(row["goal"]) == 80 and row["goal"].endswith("…") and row["company"] == "Acme Ltd"
    assert (row["skill"], row["status"], row["finished_at"]) == ("research-company", "done", at(minutes=5))
    assert [o["id"] for o in call("work_order_list", status="running")["work_orders"]] == [running["id"]]
    assert [o["id"] for o in call("work_order_list", company="acme-ltd")["work_orders"]] == [done["id"]]
    assert "error" in call("work_order_list", status="sleeping")

    full = call("work_order_get", id=done["id"])["work_order"]
    assert full["goal"] == goal and full["brief"] == "公司：acme-ltd\n要你做：调研" and full["status"] == "done"
    assert full["result"] == {"status": "done", "did": "读了官网"} and "result_raw" not in full
    assert (full["tools"], full["child_session"], full["duration_ms"]) == ([{"tool": "web_search"}], "child-1", 90000)
    assert full["company"] == "Acme Ltd"
    broken = call("work_order_get", id=failed["id"])["work_order"]
    assert broken["result_raw"] == "我没按格式回答" and "result" not in broken and broken["status"] == "failed"
    assert "error" in call("work_order_get", id="t_missing") and "error" in call("work_order_get")


def test_worklog_get_renders_the_day(store, company):
    today = call("worklog_get")
    assert today["date"] == "2026-12-03" and today["worklog"].startswith("# 工作日志 2026-12-03")
    assert "## 处理的事件" in today["worklog"] and "## 派给子 agent 的活" in today["worklog"]
    assert call("worklog_get", date="2026-12-01")["worklog"].startswith("# 工作日志 2026-12-01")
    assert "error" in call("worklog_get", date="昨天")
