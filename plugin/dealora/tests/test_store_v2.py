import shutil
import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from dealora import store as store_mod
from dealora.clock import TZ
from dealora.ops_store import MAX_ATTEMPTS, next_occurrence
from dealora.store import DuplicateEmail, Store

BACKUP = Path.home() / ".hermes/backups/dealora-2026-12-03/dora/dealora.db"


def iso(delta_minutes=0):
    return (datetime.now(TZ) + timedelta(minutes=delta_minutes)).isoformat(timespec="seconds")


def old_updated_at(store, company_id, minutes=30):
    with store.connect() as db:
        db.execute("UPDATE companies SET updated_at = ? WHERE id = ?", (iso(-minutes), company_id))


# ---------- migration ----------

def test_v1_database_upgrades_without_losing_rows(tmp_path):
    path = tmp_path / "v1.db"
    db = sqlite3.connect(path)
    db.executescript(store_mod._SCHEMA)
    db.execute("INSERT INTO meta VALUES ('schema_version', '1')")
    db.execute("INSERT INTO companies (slug, name, stage, created_at, updated_at) VALUES ('a', 'A', 'new', 'x', 'x')")
    db.execute("INSERT INTO scheduled_cards (card_id, due_at, created_at) VALUES ('t_1', 'x', 'x')")
    db.commit()
    db.close()

    s = Store(path)
    assert s.meta_get("schema_version") == str(store_mod.SCHEMA_VERSION)
    assert s.get_company("a")["name"] == "A"
    with s.connect() as db:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert db.execute("SELECT COUNT(*) FROM scheduled_cards").fetchone()[0] == 1
    assert {"inbox", "agenda", "work_orders", "decisions", "boss_questions", "turns", "spend_days"} <= tables
    Store(path)  # opening again changes nothing
    assert s.meta_get("schema_version") == str(store_mod.SCHEMA_VERSION)


@pytest.mark.skipif(not BACKUP.exists(), reason="no backup of the real database on this machine")
def test_real_backup_upgrades(tmp_path):
    path = tmp_path / "dealora.db"
    shutil.copy(BACKUP, path)
    before = sqlite3.connect(BACKUP)
    counts = {t: before.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("companies", "emails", "company_events", "scheduled_cards", "company_tasks")}
    before.close()
    s = Store(path)
    with s.connect() as db:
        for table, n in counts.items():
            assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == n, table
    assert s.meta_get("schema_version") == str(store_mod.SCHEMA_VERSION)


# ---------- inbox ----------

def test_inbox_dedupes_and_orders_by_priority(store):
    first = store.inbox_add("reply", 10, "回信", "body", dedupe_key="reply:57")
    again = store.inbox_add("reply", 10, "回信", "body", dedupe_key="reply:57")
    assert again["duplicate"] and again["id"] == first["id"]
    idle = store.inbox_add("idle", 90, "空闲", "body")
    due = store.inbox_add("agenda_due", 40, "到点", "body", payload={"agenda_ids": [1, 2]})
    assert [store.inbox_next()["id"]] == [first["id"]]
    assert store.inbox_next(kinds=["idle", "agenda_due"])["id"] == due["id"]
    assert store.inbox_next(kinds=[]) is None
    assert store.inbox_get(due["id"])["payload"] == {"agenda_ids": [1, 2]}
    assert idle["status"] == "pending"


def test_inbox_lifecycle_and_failure_cap(store):
    event = store.inbox_add("reply", 10, "回信", "body")
    for attempt in range(1, MAX_ATTEMPTS + 1):
        store.inbox_mark_delivered(event["id"], f"d{attempt}")
        assert store.inbox_by_delivery(f"d{attempt}")["id"] == event["id"]
        assert [e["id"] for e in store.inbox_in_flight()] == [event["id"]]
        store.inbox_mark_running(event["id"], f"turn{attempt}")
        status = store.inbox_requeue(event["id"], "turn failed")
        assert status == ("failed" if attempt == MAX_ATTEMPTS else "pending")
    assert store.inbox_next() is None and store.inbox_in_flight() == []
    assert store.inbox_requeue(event["id"], "again") == "failed"

    ok = store.inbox_add("idle", 90, "空闲", "body")
    store.inbox_mark_delivered(ok["id"], "dx")
    assert store.inbox_mark_done(ok["id"]) is True
    assert store.inbox_mark_done(ok["id"]) is False       # done once
    assert store.inbox_counts() == {"failed": 1, "done": 1}


# ---------- agenda ----------

def test_agenda_near_duplicates_and_due_flow(store, company):
    a = store.agenda_add("跟进 Acme", iso(-5), company_id=company["id"], kind="follow_up", created_by="system")
    same = store.agenda_add("跟进 Acme", iso(20), company_id=company["id"], kind="follow_up")
    assert same["already_exists"] and same["id"] == a["id"]
    later = store.agenda_add("跟进 Acme", iso(600), company_id=company["id"], kind="follow_up")
    assert later["id"] != a["id"]

    due = store.agenda_take_due(iso())
    assert [d["id"] for d in due] == [a["id"]] and due[0]["company_name"] == "Acme Ltd"
    event = store.inbox_add("agenda_due", 40, "到点", "body", payload={"agenda_ids": [a["id"]]})
    store.agenda_mark_due([a["id"]], event["id"])
    assert store.agenda_take_due(iso()) == []
    assert store.agenda_get(a["id"])["status"] == "due"
    assert store.agenda_settle_event(event["id"]) == 1
    assert store.agenda_get(a["id"])["status"] == "done"


def test_agenda_reschedule_survives_settle_and_recurring_advances(store):
    item = store.agenda_add("提醒", iso(-1))
    daily = store.agenda_add("每日复盘", iso(-1), kind="recurring", recur="daily@18:00", created_by="system")
    event = store.inbox_add("agenda_due", 40, "到点", "body")
    store.agenda_mark_due([item["id"], daily["id"]], event["id"])
    store.agenda_reschedule(item["id"], iso(120), note="改到两小时后")
    store.agenda_settle_event(event["id"])
    moved = store.agenda_get(item["id"])
    assert moved["status"] == "open" and moved["inbox_id"] is None
    again = store.agenda_get(daily["id"])
    assert again["status"] == "open" and again["due_at"] > iso() and again["due_at"][11:16] == "18:00"


def test_next_occurrence_is_strictly_later():
    at = datetime(2026, 12, 3, 18, 0, tzinfo=TZ)
    assert next_occurrence("daily@18:00", at) == at + timedelta(days=1)
    assert next_occurrence("daily@18:00", at - timedelta(minutes=1)) == at


def test_agenda_cancel_company_and_source_card(store, company):
    store.agenda_add("跟进", iso(60), company_id=company["id"], kind="follow_up")
    store.agenda_add("下一步", iso(90), company_id=company["id"])
    assert store.agenda_cancel_company(company["id"], kind="follow_up", reason="对方回信了") == 1
    assert [a["kind"] for a in store.agenda_list(company_id=company["id"])] == ["next_step"]
    m1 = store.agenda_add("旧卡", iso(10), created_by="migration", source_card="t_abc")
    m2 = store.agenda_add("旧卡改名也一样", iso(999), created_by="migration", source_card="t_abc")
    assert m2["already_exists"] and m2["id"] == m1["id"]


# ---------- emails ----------

def test_only_one_first_email_under_concurrency(store, company):
    results, barrier = [], threading.Barrier(8)

    def send():
        barrier.wait()
        try:
            store.send_email(company["id"], "buyer@acme.example", "hi", "body", "dora@dealora.example", kind="first")
            results.append("sent")
        except DuplicateEmail:
            results.append("duplicate")

    threads = [threading.Thread(target=send) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == ["duplicate"] * 7 + ["sent"]
    assert store.outbound_count(company["id"]) == 1
    store.send_email(company["id"], "buyer@acme.example", "re", "body", "dora@dealora.example", kind="follow_up")
    assert store.outbound_count(company["id"]) == 2


def test_one_reply_per_inbound_email(store, company):
    inbound = store.receive_email(company["id"], "buyer@acme.example", "dora@dealora.example", "re", "body")
    store.send_email(company["id"], "buyer@acme.example", "re", "a", "dora@dealora.example", kind="reply",
                     in_reply_to=inbound["id"])
    with pytest.raises(DuplicateEmail):
        store.send_email(company["id"], "buyer@acme.example", "re", "b", "dora@dealora.example", kind="reply",
                         in_reply_to=inbound["id"])


# ---------- enforced rule ----------

def test_missing_next_step(store, company):
    pool = store.add_company("Pool Co")                     # stage new: the pool needs no next step
    assert store.companies_missing_next_step() == []        # just touched: inside the grace window
    old_updated_at(store, company["id"])
    old_updated_at(store, pool["id"])
    assert [c["id"] for c in store.companies_missing_next_step()] == [company["id"]]
    assert store.companies_missing_next_step(company_ids=[pool["id"]]) == []

    item = store.agenda_add("下一步", iso(60), company_id=company["id"])
    assert store.companies_missing_next_step() == []
    store.agenda_cancel(item["id"], "不做了")

    order = store.work_order_add("找联系人", "brief", company_id=company["id"])
    assert store.companies_missing_next_step() == []
    store.work_order_update(order["id"], status="done")

    event = store.inbox_add("reply", 10, "回信", "body", company_id=company["id"])
    assert store.companies_missing_next_step() == []
    store.inbox_mark_done(event["id"])

    decision = store.decision_add("报价能不能打折", company_id=company["id"])
    assert store.companies_missing_next_step() == []
    store.decision_resolve(decision["id"], "不打折")
    assert [c["id"] for c in store.companies_missing_next_step()] == [company["id"]]

    # A reminder handed to an event that then failed for good no longer counts.
    stuck = store.agenda_add("卡住的", iso(-1), company_id=company["id"])
    failed = store.inbox_add("agenda_due", 40, "到点", "body")
    store.agenda_mark_due([stuck["id"]], failed["id"])
    assert store.companies_missing_next_step() == []
    for _ in range(MAX_ATTEMPTS):
        store.inbox_mark_delivered(failed["id"], "d")
        store.inbox_requeue(failed["id"], "failed")
    assert [c["id"] for c in store.companies_missing_next_step()] == [company["id"]]


def test_ready_to_email_count(store, company):
    assert store.ready_to_email_count() == 1
    store.add_company("No Contact", stage="researched")
    store.send_email(company["id"], "buyer@acme.example", "hi", "body", "dora@dealora.example")
    assert store.ready_to_email_count() == 0


# ---------- work orders, decisions, questions, turns, spend ----------

def test_work_order_links_child_by_goal(store, company):
    a = store.work_order_add("调研 Acme", "brief a", company_id=company["id"], skill="research-company")
    b = store.work_order_add("找联系人", "brief b")
    assert a["id"].startswith("t_") and len(store.work_orders_running()) == 2
    linked = store.work_order_claim_start("找联系人", "child-b", "sa-0-1")
    assert linked["id"] == b["id"]
    fallback = store.work_order_claim_start("被改写过的目标", "child-a", "sa-0-2")
    assert fallback["id"] == a["id"]
    assert store.work_order_claim_start("没有了", "child-c", None) is None
    done = store.work_order_update(a["id"], status="done", result={"status": "done", "did": "x"}, duration_ms=1200)
    assert done["result"]["did"] == "x" and store.work_order_by_child("child-a")["status"] == "done"
    assert [w["id"] for w in store.work_orders_running()] == [b["id"]]
    assert store.work_order_get(a["id"])["company_name"] == "Acme Ltd"


def test_decisions_and_boss_questions(store):
    d = store.decision_add("要不要降价", "对方嫌贵", options=["降", "不降"])
    assert store.decision_add("要不要降价")["already_exists"]
    assert store.decision_list()[0]["options"] == ["降", "不降"]
    assert store.decision_resolve(d["id"], "不降")["status"] == "resolved" and store.decision_list() == []

    q1 = store.boss_question_add(
        "今天发了几封信？",
        context="在处理事件 #3",
        turn_id="t1"
    )
    q2 = store.boss_question_add(
        "有多少家公司回复了？",
        turn_id="t1"
    )

    assert q1["id"] != q2["id"]

    store.boss_question_link(q1["id"], 9)

    questions = store.boss_questions_open()
    assert len(questions) == 2
    assert next(q for q in questions if q["id"] == q1["id"])["inbox_id"] == 9

    store.boss_question_answered(q1["id"])

    questions = store.boss_questions_open()
    assert len(questions) == 1
    assert questions[0]["id"] == q2["id"]


def test_turns(store):
    store.turn_start("t1", session_id="s", origin="event", inbox_id=3, preview="【事件 #3】")
    store.turn_start("t1", session_id="s", origin="event")          # same turn seen twice
    store.turn_touch_company("t1", 7)
    store.turn_touch_company("t1", 7)
    store.turn_mark_steered("t1")
    assert store.turn_running()["turn_id"] == "t1"
    ended = store.turn_end("t1", outcome="completed", exit_reason="text_response")
    assert ended["companies"] == [7] and ended["steered"] == 1 and ended["inbox_id"] == 3
    assert store.turn_running() is None and store.turn_last()["outcome"] == "completed"
    store.turn_start("t2", session_id="s", origin="boss")
    assert store.turns_close_stale() == 1 and store.turn_get("t2")["outcome"] == "interrupted"


def test_spend_baseline_per_day(store):
    assert store.spend_update("2026-12-03", 1.00)["spent_usd"] == 0
    assert store.spend_update("2026-12-03", 1.25)["spent_usd"] == pytest.approx(0.25)
    # New day: yesterday's last reading is the baseline, so spend between readings is not lost.
    assert store.spend_update("2026-12-04", 1.40)["spent_usd"] == pytest.approx(0.15)
    # Sessions were pruned and the cumulative total dropped: today's spend must not go negative or vanish.
    assert store.spend_update("2026-12-04", 0.90)["spent_usd"] == pytest.approx(0.15)
    assert store.spend_mark_capped("2026-12-04") is True and store.spend_mark_capped("2026-12-04") is False
    assert store.spend_day("2026-12-05") is None


def test_v2_database_gains_the_new_columns_and_keeps_its_rows(tmp_path):
    """v2 → v4: columns on work_orders, decisions and emails, and the reports table."""
    path = tmp_path / "v2.db"
    s = Store(path)
    with s.connect() as db:      # take the new columns away again: this is what a v2 file looks like
        db.execute("DROP INDEX idx_emails_message_id")
        for table, columns in store_mod.ensure_columns.__globals__["ADDED_COLUMNS"].items():
            for column in columns:
                db.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
        db.execute("DROP TABLE reports")
        db.execute("INSERT INTO decisions (title, created_at) VALUES ('旧的一条', 'x')")
        db.execute("UPDATE meta SET value = '2' WHERE key = 'schema_version'")
    s = Store(path)
    assert s.meta_get("schema_version") == str(store_mod.SCHEMA_VERSION)
    old = s.decision_list()[0]
    assert old["title"] == "旧的一条" and old["deadline"] is None and old["recommendation"] is None
    order = s.work_order_add("调研 A", "调研 A", title="調研 A")
    assert order["title"] == "調研 A" and order["reason"] is None
    report = s.report_add("notice", "有客戶同意會面", "Brightway 同意週五 15:00 會面。")
    assert s.report_list()[0]["id"] == report["id"]
