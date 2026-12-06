"""What reaches the boss: reports, questions with their four parts, replies without internal ids,
and the settings the boss changes from the workbench."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from dealora import core, delegation, hooks, inbox, messages, notifier, purpose, rpc, scheduler, scrub, tools
from dealora.clock import TZ

NOW = datetime(2026, 12, 4, 10, 0, tzinfo=TZ)       # a Friday morning in Hong Kong


@pytest.fixture(autouse=True)
def plugin(store, monkeypatch):
    monkeypatch.setattr(core, "_store", store)
    monkeypatch.setattr(core, "_ctx", None)
    monkeypatch.setattr(core, "_settings", {})
    monkeypatch.setattr(core, "now", lambda: NOW)


def call(tool, /, **args):
    return json.loads(tools.HANDLERS[tool](args))


FOUR = {"options": ["同意週五下午", "改約下週一"], "recommendation": "同意週五下午：對方主動提出",
        "deadline_in_hours": 4, "default_action": "先回覆對方週五下午可以"}


# ---------- questions to the boss ----------

def test_a_question_to_the_boss_needs_all_four_parts(store, company):
    for missing in ("options", "recommendation", "default_action", "deadline_in_hours"):
        args = {k: v for k, v in FOUR.items() if k != missing}
        out = call("decision_ask", title="Brightway 想改會面時間", detail="對方問能否改到週五下午。", **args)
        assert "error" in out, missing
    assert "至少两个" in call("decision_ask", title="t", detail="d", **{**FOUR, "options": ["只有一個"]})["error"]
    assert "期限要定在将来" in call("decision_ask", title="t", detail="d",
                             **{**FOUR, "deadline_in_hours": None, "deadline_at": "2026-12-01T09:00"})["error"]
    assert store.decision_list() == []

    asked = call("decision_ask", title="Brightway 想改會面時間", detail="對方問能否改到週五下午。", company="acme-ltd", **FOUR)
    row = store.decision_get(asked["decision_id"])
    assert row["deadline"] == core.iso(NOW + timedelta(hours=4))
    assert (row["recommendation"], row["default_action"], row["options"], row["company_name"]) == \
        (FOUR["recommendation"], FOUR["default_action"], FOUR["options"], "Acme Ltd")


def test_past_its_deadline_she_is_told_once_to_act_on_her_default(store, company, tmp_path):
    asked = call("decision_ask", title="Brightway 想改會面時間", detail="背景", company="acme-ltd", **FOUR)
    clock = {"now": NOW}
    engine = scheduler.Engine(store, bridge=None, home=tmp_path, setting=core.setting, now=lambda: clock["now"])

    engine.check_decisions()
    assert store.inbox_list() == []                      # not due yet
    clock["now"] = NOW + timedelta(hours=4, minutes=1)
    engine.check_decisions()
    engine.check_decisions()                             # told once, not every tick
    events = store.inbox_list()
    assert [event["kind"] for event in events] == ["decision_due"]
    body = events[0]["body"]
    assert "Brightway 想改會面時間" in body and FOUR["default_action"] in body and "Acme Ltd" in body
    assert "decision_resolve" in body and "report_to_boss" in body
    assert store.decision_get(asked["decision_id"])["expired_event"] == events[0]["id"]
    assert inbox.KINDS["decision_due"][0] < inbox.KINDS["agenda_due"][0]
    assert "decision_due" in inbox.ROUTINE

    # Answered in time: nothing is raised.
    other = call("decision_ask", title="另一件事", detail="背景", **FOUR)
    store.decision_resolve(other["decision_id"], "同意")
    clock["now"] = NOW + timedelta(days=2)
    engine.check_decisions()
    assert len(store.inbox_list()) == 1


def test_the_system_asks_in_the_boss_language(store, company):
    for language, title in (("zh-hant", "Acme Ltd 沒有下一步"), ("zh", "Acme Ltd 没有下一步"), ("en", "Acme Ltd has no next step")):
        assert messages.text("no_next_step.title", language, company="Acme Ltd") == title
    assert messages.text("no_next_step.options", "fr") == ["繼續跟進", "結案"]      # unknown: Traditional Chinese
    assert set(messages.BOSS_LANGUAGE) == set(messages.LANGUAGES)
    for entry in messages.TEXT.values():
        assert set(entry) == set(messages.LANGUAGES)


# ---------- reports ----------

def test_a_report_is_stored_and_goes_out_on_every_channel(store, company, monkeypatch):
    order = store.work_order_add("调研 Acme", "brief", company_id=company["id"], title="調研 Acme")
    store.turn_start("turn-1", session_id="s", origin="worker_result")
    sent = []
    monkeypatch.setitem(notifier.CHANNELS, "test", lambda report: sent.append(report["title"]) or True)
    monkeypatch.setitem(notifier.CHANNELS, "broken", lambda report: 1 / 0)

    out = call("report_to_boss", kind="completion", title="Acme 調研完成：適合聯絡", body="找到一個公開電郵。\n沒有需要你決定的事。",
               work_order=order["id"])
    assert out == {"report_id": out["report_id"], "next": tools.NEXT_REPORTED}
    report = store.report_get(out["report_id"])
    assert (report["kind"], report["company_name"], report["work_order_id"], report["turn_id"]) == \
        ("completion", "Acme Ltd", order["id"], "turn-1")
    assert report["delivered"] == ["workbench", "test"] and sent == ["Acme 調研完成：適合聯絡"]
    assert [r["id"] for r in store.report_list(kind="completion")] == [out["report_id"]]
    assert store.report_list(kind="daily") == []

    for bad in ({"kind": "memo", "title": "t", "body": "b"}, {"kind": "notice", "title": "", "body": "b"},
                {"kind": "notice", "title": "t", "body": "b", "work_order": "t_missing0"},
                {"kind": "notice", "title": "t", "body": "b", "company": "nobody"}):
        assert "error" in call("report_to_boss", **bad), bad
    assert len(store.report_list()) == 1

    # A weekly report is about the whole week: a job named on it by habit is not attached.
    weekly = call("report_to_boss", kind="weekly", title="本週約到 1 個演示（目標 3 個）", body="數字……",
                  work_order=order["id"])
    assert store.report_get(weekly["report_id"])["work_order_id"] is None


def test_cards_for_reports_and_questions_come_from_what_the_tool_returned():
    assert scrub.card_for("report_to_boss", json.dumps({"report_id": 7})) == '::report{id="7"}'
    assert scrub.card_for("decision_ask", {"decision_id": 3, "next": "…"}) == '::decision{id="3"}'
    assert scrub.card_for("report_to_boss", json.dumps({"error": "kind 只能是"})) is None
    assert scrub.card_for("decision_ask", "not json") is None
    assert scrub.card_for("email_send", {"email_id": 1}) is None


# ---------- replies without internal ids ----------

def test_internal_ids_are_taken_out_of_what_she_says_to_the_boss(store, company):
    titled = store.work_order_add("调研 Acme", "brief", company_id=company["id"], title="調研 Acme")
    plain = store.work_order_add("找联系人：给 Acme 找销售负责人的公开邮箱", "brief")
    text = (f"已派出兩項工作：[派工单 {titled['id']}] 和 {plain['id']}。\n"
            "Acme Ltd（acme-ltd）已回信（郵件 #68，id=12），我明早處理 acme-ltd 的跟進。\n"
            f"::task{{id=\"{titled['id']}\"}}\n"
            "官網 https://acme-ltd.example/about-us 與電郵 sales@acme-ltd.example 不變；`company_get acme-ltd` 也不變。\n"
            "follow-up 這個詞不是公司代號，保持原樣。")
    out = scrub.for_boss(store, text)
    assert "「調研 Acme」" in out and "「找联系人：给 Acme 找销售负责人的公开邮箱」" in out
    assert titled["id"] not in out.replace(f'::task{{id="{titled["id"]}"}}', "") and plain["id"] not in out
    assert f'::task{{id="{titled["id"]}"}}' in out
    assert "Acme Ltd已回信（郵件）" in out and "#68" not in out and "id=12" not in out
    assert "我明早處理 Acme Ltd 的跟進" in out
    assert "https://acme-ltd.example/about-us" in out and "sales@acme-ltd.example" in out
    assert "`company_get acme-ltd`" in out and "follow-up 這個詞" in out
    assert scrub.for_boss(store, "") == "" and scrub.for_boss(store, "今天沒有新回信。") == "今天沒有新回信。"


# ---------- jobs ----------

def test_the_title_and_company_she_states_on_the_call_are_kept_on_the_job(store, company, tmp_path):
    args = {"tasks": [{"goal": "看看这家公司最近的招聘", "context": "已知：官网在招销售"}]}
    verdict = delegation.before_dispatch(store, args, tool_call_id="c1", turn_id=None, max_workers=3, capped=False,
                                         skills_dir=tmp_path, said={"title": "查 Acme 的招聘", "company": "acme-ltd"})
    assert verdict["action"] == "modify"
    by_title = lambda: {order["title"]: order for order in store.work_order_list()}  # noqa: E731
    assert by_title()["查 Acme 的招聘"]["company_id"] == company["id"]
    # A company she names that is not in the customer list yet does not stop the job.
    delegation.before_dispatch(store, {"tasks": [{"goal": "找五家新公司"}]}, tool_call_id="c2", turn_id=None,
                               max_workers=3, capped=False, skills_dir=tmp_path, said={"title": "找五家新公司", "company": "Nobody Ltd"})
    assert by_title()["找五家新公司"]["company_id"] is None


def test_a_job_that_named_no_company_is_linked_to_the_one_it_worked_on(store, company):
    order = store.work_order_add("看看这家的招聘", "brief")
    store.work_order_update(order["id"], child_session="child-1")
    delegation.child_touched("child-1", company["id"])
    done = delegation.child_stopped(store, child_session_id="child-1", child_status="completed",
                                    child_summary=json.dumps({"status": "done", "did": "查了"}))
    assert (done["company_id"], done["status"], done["reason"]) == (company["id"], "done", None)

    for status, summary, reason in (("timeout", "", "stopped_early"), ("completed", "说了一段话，不是固定格式", "bad_format")):
        other = store.work_order_add("另一件事", "brief")
        store.work_order_update(other["id"], child_session=f"child-{reason}")
        stopped = delegation.child_stopped(store, child_session_id=f"child-{reason}", child_status=status, child_summary=summary)
        assert (stopped["status"], stopped["reason"], stopped["company_id"]) == ("failed", reason, None)


# ---------- settings the boss changes ----------

def test_a_setting_changed_from_the_workbench_wins_over_the_config_file(store, monkeypatch):
    monkeypatch.setattr(core, "_settings", {"review_time": "17:30", "idle_minutes": 45})
    assert core.setting("language") == "zh-hant" and core.setting("review_time") == "17:30"
    store.setting_set("language", "en")
    store.setting_set("review_time", "19:00")
    store.setting_set("idle_minutes", "5")              # not one the boss can change: the stored value is ignored
    assert core.setting("language") == "en" and core.setting("review_time") == "19:00"
    assert core.setting("idle_minutes") == 45


def test_the_daily_report_moves_when_the_boss_changes_its_time(store, tmp_path):
    clock = {"now": NOW}
    engine = scheduler.Engine(store, bridge=None, home=tmp_path, setting=core.setting, now=lambda: clock["now"])
    engine.ensure_review()
    review = [a for a in store.agenda_list() if a["kind"] == "recurring"]
    assert review[0]["due_at"].startswith("2026-12-04T18:00")
    store.setting_set("review_time", "20:30")
    engine.move_review("20:30")
    review = [a for a in store.agenda_list() if a["kind"] == "recurring"]
    assert len(review) == 1 and review[0]["due_at"].startswith("2026-12-04T20:30") and review[0]["recur"] == "daily@20:30"


# ---------- what the workbench reads ----------

def test_the_workbench_reads_reports_questions_purposes_and_settings(store, company, tmp_path, monkeypatch):
    asked = call("decision_ask", title="Brightway 想改會面時間", detail="背景", company="acme-ltd", **FOUR)
    made = call("report_to_boss", kind="notice", title="Brightway 同意會面", body="週五 15:00。", company="acme-ltd")
    assert rpc.decision({"id": asked["decision_id"]})["decision"]["default_action"] == FOUR["default_action"]
    assert rpc.report({"id": made["report_id"]})["report"]["company_name"] == "Acme Ltd"
    assert [r["title"] for r in rpc.reports({})["reports"]] == ["Brightway 同意會面"]
    for missing in (rpc.decision, rpc.report):
        with pytest.raises(KeyError):
            missing({"id": 999})

    purpose.strip_fields("web_search", {"purpose": "查 Brightway 的倉庫位置", "query": "q"}, session_id="s", tool_call_id="live-1")
    assert rpc.purposes({"ids": ["live-1", "gone"]})["purposes"] == {"live-1": "查 Brightway 的倉庫位置"}
    assert rpc.purposes({})["purposes"] == {}

    order = store.work_order_add("调研 Acme", "brief", company_id=company["id"], title="調研 Acme")
    card = rpc.job_card({"id": order["id"]})["job"]
    assert (card["title"], card["titled"], card["status"], card["company"]["name"]) == ("調研 Acme", True, "running", "Acme Ltd")
    with pytest.raises(KeyError):
        rpc.job_card({"id": "t_missing0"})

    about = store.inbox_add("reply", 10, "Acme Ltd 回信", "body", company_id=company["id"])
    routine = store.inbox_add("idle", 90, "空闲", "body")
    kinds = rpc.events({"ids": [about["id"], str(routine["id"]), 999, "x"]})["events"]
    assert kinds[str(about["id"])]["kind"] == "reply" and kinds[str(about["id"])]["company"] == \
        {"id": company["id"], "name": "Acme Ltd"}
    assert kinds[str(routine["id"])]["kind"] == "idle" and kinds[str(routine["id"])]["company"] is None
    assert set(kinds) == {str(about["id"]), str(routine["id"])} and rpc.events({})["events"] == {}

    engine = scheduler.Engine(store, bridge=None, home=tmp_path, setting=core.setting, now=lambda: NOW)
    engine.ensure_review()
    monkeypatch.setattr(core, "_engine", engine)
    assert rpc.settings({}) == {"language": "zh-hant", "languages": ["zh-hant", "zh", "en"], "review_time": "18:00",
                                "timezone": "Asia/Hong_Kong"}
    assert rpc.settings_set({"language": "en", "review_time": "09:15"})["review_time"] == "09:15"
    assert core.setting("language") == "en"
    assert [a["recur"] for a in store.agenda_list() if a["kind"] == "recurring"] == ["daily@09:15"]
    for bad in ({"language": "fr"}, {"review_time": "25:00"}, {"review_time": "9am"}):
        with pytest.raises(ValueError):
            rpc.settings_set(bad)


def test_her_reply_gains_the_cards_of_this_turn_and_loses_internal_ids(store, company, monkeypatch):
    monkeypatch.setattr(hooks, "_new_orders", [])
    monkeypatch.setattr(hooks, "_new_cards", [])
    order = store.work_order_add("调研 Acme", "brief", company_id=company["id"], title="調研 Acme")
    hooks._new_orders.append(order["id"])
    made = tools.HANDLERS["report_to_boss"]({"kind": "notice", "title": "Brightway 同意會面", "body": "週五 15:00。"})
    hooks.post_tool_call(tool_name="report_to_boss", args={}, result=made, session_id="main")
    asked = tools.HANDLERS["decision_ask"]({"title": "改期？", "detail": "背景", **FOUR})
    hooks.post_tool_call(tool_name="decision_ask", args={}, result=asked, session_id="main")

    out = hooks.transform_llm_output(response_text=f"已派出 {order['id']}，並向老闆匯報。", session_id="main")
    assert out.startswith("已派出「調研 Acme」，並向老闆匯報。")
    assert out.endswith(f'::task{{id="{order["id"]}"}}\n\n::report{{id="{json.loads(made)["report_id"]}"}}'
                        f'\n\n::decision{{id="{json.loads(asked)["decision_id"]}"}}')
    assert hooks.transform_llm_output(response_text="沒有新的事。", session_id="main") is None     # nothing to add or tidy


def test_the_status_note_names_the_language_she_speaks_to_the_boss(store):
    from dealora import worklog

    note = worklog.state_summary(store, NOW, {}, language="zh-hant")
    assert "对老板用语：繁體中文書面語" in note
    assert "对老板用语：English" in worklog.state_summary(store, NOW, {}, language="en")
    assert "对老板用语" not in worklog.state_summary(store, NOW, {})
    assert "繁體中文書面語" in delegation.child_context(store, "", "", Path("/nonexistent"), language="zh-hant")


def test_her_helpers_are_called_work_she_handed_out(store):
    out = scrub.for_boss(store, "現在有 4 類工作在進行，在跑的子 agent 是 0 個；`子 agent` 這個詞在代碼裡不動。")
    assert out == "現在有 4 類工作在進行，在跑的派出的工作是 0 個；`子 agent` 這個詞在代碼裡不動。"


# ---------- the conversation she works in ----------

def test_an_archived_conversation_stops_being_her_main_one(store, tmp_path, monkeypatch):
    import sqlite3

    from dealora import hermes_bridge

    home = tmp_path / "profile"
    home.mkdir()
    db = sqlite3.connect(home / "state.db")
    db.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, title TEXT, archived INTEGER DEFAULT 0, started_at REAL)")
    db.execute("INSERT INTO sessions VALUES ('old', 'Bot Chat', 0, 1.0)")
    db.commit()

    assert hermes_bridge.current_main_session(home, None) == "old"
    # A delivery reported a later segment of the same conversation: that id is kept.
    db.execute("INSERT INTO sessions VALUES ('old-part-2', NULL, 0, 2.0)")
    db.commit()
    assert hermes_bridge.current_main_session(home, "old-part-2") == "old-part-2"

    # The boss retires the conversation; until a new one exists the old id is all there is.
    db.execute("UPDATE sessions SET title = 'Bot Chat（改版前）', archived = 1 WHERE id = 'old'")
    db.execute("UPDATE sessions SET archived = 1 WHERE id = 'old-part-2'")
    db.commit()
    assert hermes_bridge.current_main_session(home, "old-part-2") == "old-part-2"
    db.execute("INSERT INTO sessions VALUES ('new', 'Bot Chat', 0, 3.0)")
    db.commit()
    assert hermes_bridge.current_main_session(home, "old-part-2") == "new"
    assert hermes_bridge.current_main_session(home, "gone") == "new"
    db.close()

    # The hooks follow it, and remember the new id.
    monkeypatch.setattr(core, "_home", home)
    monkeypatch.setattr(core, "_store", store)
    hooks._main_checked.update(at=0.0, id=None)
    store.meta_set("main_session_id", "old-part-2")
    assert hooks.main_session() == "new" and store.meta_get("main_session_id") == "new"
    assert hooks._is_main("agent:dora:local:dm:new") and not hooks._is_main("old-part-2")
