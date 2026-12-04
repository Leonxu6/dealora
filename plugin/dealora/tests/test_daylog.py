"""The log tab: one Hong Kong day gathered from the records, and the materials she works from."""

from __future__ import annotations

from datetime import datetime

import pytest

from dealora import core, ops_store, rpc
from dealora.ops_store import HK

NOW = datetime(2026, 12, 4, 10, 0, tzinfo=HK)


class Clock:
    def __init__(self) -> None:
        self.value = NOW

    def set(self, stamp: str) -> None:
        self.value = datetime.fromisoformat(stamp + "+08:00")

    def now(self) -> datetime:
        return self.value


@pytest.fixture
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(ops_store, "_clock", clock.now)
    return clock


@pytest.fixture(autouse=True)
def plugin(store, monkeypatch, tmp_path):
    monkeypatch.setattr(core, "_store", store)
    monkeypatch.setattr(core, "_ctx", None)
    monkeypatch.setattr(core, "_settings", {})
    monkeypatch.setattr(core, "_home", tmp_path / "home")
    monkeypatch.setattr(core, "now", lambda: NOW)


def deliver(store, clock, stamp, kind, **payload):
    clock.set(stamp)
    event = store.inbox_add(kind, 50, "系统写给她的话", "正文", payload=payload or None)
    store.inbox_mark_delivered(event["id"], f"d-{event['id']}")
    return event


def test_a_day_is_its_numbers_its_entries_and_her_summary(store, clock):
    clock.set("2026-12-01T09:00:00")
    acme = store.add_company("Acme Ltd", website="https://acme.example", stage="researched",
                             contact_email="buyer@acme.example")

    clock.set("2026-12-02T23:50:00")
    lost = store.work_order_add("调研 Beta", "brief")
    clock.set("2026-12-03T00:20:00")
    store.work_order_update(lost["id"], status="lost", finished_at=ops_store._now())

    deliver(store, clock, "2026-12-03T01:00:00", "idle")
    deliver(store, clock, "2026-12-03T02:00:00", "prospects_low")
    deliver(store, clock, "2026-12-03T03:00:00", "missing_next_step")

    clock.set("2026-12-03T09:00:00")
    store.turn_start("turn-boss", session_id=None, origin="boss", preview="  請先跟進 Acme  ")
    store.turn_start("turn-event", session_id=None, origin="event", preview="【事件 #9｜空闲】")

    clock.set("2026-12-03T09:10:00")
    job = store.work_order_add("调研 Acme 的采购需求", "brief", company_id=acme["id"], title="調研 Acme")
    clock.set("2026-12-03T09:30:00")
    store.work_order_update(job["id"], status="done", finished_at=ops_store._now())

    clock.set("2026-12-03T10:00:00")
    sent = store.send_email(acme["id"], to_addr="buyer@acme.example", subject="合作提案", body="您好",
                            from_addr="dora@dealora.example")
    clock.set("2026-12-03T11:00:00")
    asked = store.decision_add("要不要給 Acme 降價", company_id=acme["id"], options=["降", "不降"])
    clock.set("2026-12-03T12:00:00")
    store.decision_resolve(asked["id"], "不降")
    clock.set("2026-12-03T13:00:00")
    store.report_add("notice", "Acme 看了提案", "對方打開了郵件。", company_id=acme["id"], work_order_id=job["id"])
    clock.set("2026-12-03T13:20:00")
    reply = store.receive_email(acme["id"], from_addr="buyer@acme.example", to_addr="dora@dealora.example",
                                subject="Re: 合作提案", body="有興趣", in_reply_to=sent["id"])
    deliver(store, clock, "2026-12-03T13:21:00", "reply", email_id=reply["id"])
    deliver(store, clock, "2026-12-03T14:00:00", "agenda_due", agenda_ids=[1, 2])
    deliver(store, clock, "2026-12-03T14:30:00", "worker_problem", work_order_ids=[lost["id"]])
    clock.set("2026-12-03T18:00:00")
    store.report_add("daily", "今日總結：一封回信", "今天 Acme 回信了。")

    clock.set("2026-12-04T09:00:00")                     # the next day is not part of it
    store.turn_start("turn-next", session_id=None, origin="boss", preview="早晨")
    store.report_add("daily", "明天的總結", "不屬於這一天")

    log = rpc.day_log({"day": "2026-12-03"})

    assert (log["day"], log["today"], log["previous"], log["next"]) == ("2026-12-03", False, "2026-12-02", "2026-12-04")
    assert [(e["at"][11:16], e["kind"]) for e in log["entries"]] == [
        ("00:20", "jobDone"), ("01:00", "routine"), ("09:00", "boss"), ("09:10", "job"), ("09:30", "jobDone"),
        ("10:00", "sent"), ("11:00", "question"), ("12:00", "settled"), ("13:00", "report"), ("13:20", "reply"),
        ("14:00", "followUp")]
    entry = {e["kind"] + e["at"][11:16]: e for e in log["entries"]}
    assert (entry["routine01:00"]["count"], entry["routine01:00"]["until"]) == (3, "2026-12-03T03:00:00+08:00")
    assert entry["boss09:00"]["text"] == "請先跟進 Acme"
    assert entry["job09:10"]["job"]["title"] == "調研 Acme"
    assert entry["job09:10"]["job"]["company"]["name"] == "Acme Ltd"
    assert (entry["jobDone00:20"]["job"]["id"], entry["jobDone00:20"]["job"]["status"]) == (lost["id"], "lost")
    assert entry["sent10:00"]["email"] == {"id": sent["id"], "subject": "合作提案", "kind": "first"}
    assert entry["reply13:20"]["company"] == {"id": acme["id"], "name": "Acme Ltd"}
    assert entry["settled12:00"]["decision"] == {"id": asked["id"], "title": "要不要給 Acme 降價", "status": "resolved"}
    assert (entry["report13:00"]["report"]["title"], entry["report13:00"]["job_id"]) == ("Acme 看了提案", job["id"])
    assert entry["followUp14:00"]["count"] == 2

    numbers = log["numbers"]
    assert (numbers["emails_first"], numbers["replies"], numbers["companies_found"]) == (1, 1, 0)
    assert (numbers["jobs_done"], numbers["jobs_stopped"]) == (1, 1)
    assert log["summary"]["title"] == "今日總結：一封回信"
    assert log["review_time"] == str(core.setting("review_time"))


def test_the_log_starts_on_the_first_day_of_records_and_ends_today(store, clock):
    clock.set("2026-12-04T08:00:00")
    store.add_company("Acme Ltd")

    today = rpc.day_log({})
    assert (today["day"], today["today"], today["previous"], today["next"]) == ("2026-12-04", True, None, None)
    assert today["summary"] is None and today["numbers"]["companies_found"] == 1

    for bad in ("2026-12-05", "4 Dec", "2026-13-01"):
        with pytest.raises(ValueError):
            rpc.day_log({"day": bad})


def test_counts_can_stop_at_the_end_of_a_day(store, clock):
    clock.set("2026-12-03T10:00:00")
    store.add_company("Acme Ltd")
    clock.set("2026-12-04T10:00:00")
    store.add_company("Beta Ltd")

    assert store.day_counts("2026-12-03T00:00:00+08:00")["companies_found"] == 2
    assert store.day_counts("2026-12-03T00:00:00+08:00", "2026-12-04T00:00:00+08:00")["companies_found"] == 1


def test_materials_are_the_text_files_she_works_from(tmp_path):
    folder = core.desk() / "knowledge"
    folder.mkdir(parents=True)
    (folder / "product.md").write_text("前言\n# Dealora 產品資料\n\n內容", encoding="utf-8")
    (folder / "prices.txt").write_text("價錢表", encoding="utf-8")
    (folder / ".draft.md").write_text("# 草稿", encoding="utf-8")
    (folder / "logo.png").write_bytes(b"\x89PNG")

    files = rpc.materials({})["files"]

    assert [(f["name"], f["title"]) for f in files] == [("prices.txt", "prices"), ("product.md", "Dealora 產品資料")]
    assert files[1]["text"].endswith("內容") and files[1]["updated_at"].endswith("+08:00")
