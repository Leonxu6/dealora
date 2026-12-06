"""The workbench reads the plugin's RPC answers as typed data (workbench/src/app/product/api.ts).
What one answer looks like is pinned in a fixture that both sides test against: this test checks
that the plugin still answers in the fixture's shape, and the workbench renders the very same
fixture in its own tests (contract.test.tsx). A change on one side that the other has not followed
fails one of the two suites, instead of a panel quietly showing nothing.

After a deliberate change of shape, rewrite the fixture, then update api.ts and the workbench tests:

    DEALORA_UPDATE_CONTRACT=1 python -m pytest dealora/tests/test_contract.py
"""

import json
import os
from datetime import datetime
from pathlib import Path

import pytest

from dealora import core, ops_store, purpose, rpc
from dealora.clock import TZ

FIXTURE = Path(__file__).resolve().parents[3] / "workbench" / "src" / "app" / "product" / "contract" / "board.json"
NOW = datetime(2026, 12, 4, 10, 0, tzinfo=TZ)


class _Frozen(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW if tz is None else NOW.astimezone(tz)


def shape(value):
    """The type of every field, not its value: what the two sides have to agree on."""
    if isinstance(value, dict):
        return {key: shape(item) for key, item in value.items()}
    if isinstance(value, list):
        return [shape(value[0])] if value else []
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    return "null" if value is None else "string"


@pytest.fixture
def board(store, monkeypatch, tmp_path):
    monkeypatch.setattr(core, "_store", store)
    monkeypatch.setattr(core, "_ctx", None)
    monkeypatch.setattr(core, "_settings", {})
    monkeypatch.setattr(core, "_home", tmp_path)
    monkeypatch.setattr(core, "_engine", None)
    monkeypatch.setenv("HERMES_PROFILE", "dora")
    monkeypatch.setattr(core, "now_utc", lambda: NOW)
    monkeypatch.setattr(ops_store, "_clock", lambda: NOW)
    monkeypatch.setattr(purpose, "datetime", _Frozen)

    company = store.add_company("Acme Trading Ltd", website="https://acme-trading.example", stage="researched",
                                contact_email="buyer@acme-trading.example")
    running = store.work_order_add("Research Acme Trading", "brief", company_id=company["id"],
                                   skill="research-company", title="Research Acme Trading")
    store.work_order_update(running["id"], child_session="s_live")
    purpose.strip_fields("web_search", {"purpose": "Check whether Acme is hiring salespeople", "query": "q"},
                         session_id="s_live", tool_call_id="c-live")
    done = store.work_order_add("Find 8 more coffee roasters", "brief", skill="find-companies",
                                title="Find 8 more coffee roasters")
    store.work_order_update(done["id"], status="done", finished_at="2026-12-04T09:40:00+08:00", duration_ms=1_500_000,
                            note="8 companies added")
    store.agenda_add("Follow up with Acme Trading", "2026-12-08T09:30:00+08:00", company_id=company["id"],
                     kind="follow_up", skill="follow-up", note="No reply to the first email yet")
    store.decision_add("Offer Acme a trial month?", "They asked about price before a call.", company_id=company["id"],
                       options=["Offer a trial month", "Quote the list price"], recommendation="A trial month",
                       deadline="2026-12-05T12:00:00+08:00", default_action="Answer without a number")
    store.boss_question_add("How many first emails went out this week?")
    store.turn_start("turn-1", session_id="main", origin="boss", preview="Any replies today?")
    return rpc.board({})


def test_the_board_answers_in_the_shape_the_workbench_reads(board):
    if os.environ.get("DEALORA_UPDATE_CONTRACT"):
        FIXTURE.parent.mkdir(parents=True, exist_ok=True)
        FIXTURE.write_text(json.dumps(board, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    assert FIXTURE.exists(), "no contract fixture: run with DEALORA_UPDATE_CONTRACT=1 once"
    assert shape(board) == shape(json.loads(FIXTURE.read_text(encoding="utf-8")))
    # what the panels read off it
    assert board["running"][0]["doing"]["purpose"] == "Check whether Acme is hiring salespeople"
    assert board["doing"]["origin"] == "boss" and board["timezone"] == "Asia/Hong_Kong"


def test_the_daily_review_reads_in_the_bosss_language(store, monkeypatch, tmp_path):
    """The system keeps the daily review on her agenda under a fixed title; the boss reads it in
    their own language. An item she wrote herself stays as she wrote it."""
    from dealora import scheduler
    monkeypatch.setattr(core, "_store", store)
    monkeypatch.setattr(core, "_ctx", None)
    monkeypatch.setattr(core, "_settings", {"language": "en"})
    monkeypatch.setattr(core, "_home", tmp_path)
    monkeypatch.setattr(core, "_engine", None)
    store.agenda_add(scheduler.REVIEW_TITLE, "2026-12-08T18:00:00+08:00", kind="recurring", recur="daily@18:00",
                     skill="daily-review", created_by="system", note="系统每天定时提醒")
    store.agenda_add("复盘 Acme 的回信", "2026-12-08T19:00:00+08:00", note="her own")
    assert [item["title"] for item in rpc.board({})["upcoming"]] == ["Daily review", "复盘 Acme 的回信"]
    scheduled = [task for task in rpc.tasks({})["tasks"] if task["status"] == "scheduled"]
    assert [(task["title"], task["body"]) for task in scheduled] == [
        ("Daily review", "A reminder the system sets every day"), ("复盘 Acme 的回信", "her own")]


def test_the_follow_up_after_an_email_reads_in_the_bosss_language(store, company, monkeypatch, tmp_path):
    """After each email the system puts a follow-up on her agenda and a next step on the company, in
    the words she reads; the boss's screens word both in the boss's language."""
    import json
    from dealora import tools
    monkeypatch.setattr(core, "_store", store)
    monkeypatch.setattr(core, "_ctx", None)
    monkeypatch.setattr(core, "_settings", {"language": "en"})
    monkeypatch.setattr(core, "_home", tmp_path)
    monkeypatch.setattr(core, "_engine", None)
    sent = json.loads(tools.HANDLERS["email_send"]({"company": company["slug"], "subject": "Hello", "body": "Dora here",
                                                     "kind": "first"}))
    assert sent["follow_up"]["title"].startswith("跟进 Acme Ltd")          # she reads her own words
    upcoming = [item for item in rpc.board({})["upcoming"] if item["kind"] == "follow_up"]
    assert [(item["title"], item["note"]) for item in upcoming] == [
        ("Follow up with Acme Ltd if no reply", "If they have not replied by then, she follows up.")]
    detail = rpc.company({"company": company["slug"]})
    assert detail["company"]["next_action"] == "Waiting for a reply; follow up if none"
    assert [item["title"] for item in detail["agenda"]] == ["Follow up with Acme Ltd if no reply"]
    assert store.get_company(company["id"])["next_action"].startswith("等回复；")   # stored as she reads it
