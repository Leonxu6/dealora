"""The workbench's log tab: one day of the employee's calendar, gathered from the records.

Everything here is codes, times and stored names; the workbench words them in the boss's language.
Nothing is written by the model for the log. Her own end-of-day summary is the daily (or weekly)
report she filed that day.

What the log leaves out, and why: a customer's reply is shown from the email itself, not from the
event that told her about it; the daily-review event is shown as the summary it produced; a job
that ran into trouble is shown by the job's own line, not by the event that told her about it;
the events that only start her routine rounds (idle, too few prospects, a company without a next
step, taking stock) are folded into one line per stretch, so a quiet night is one line, not twenty.
"""

from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta
from typing import Any

from . import jobview
from .clock import TZ

_FOLLOW_UP = {"agenda_due", "decision_due"}
_ROUTINE = {"idle", "missing_next_step", "prospects_low", "onboarding"}
_TEXT_LIMIT = 200


def parse_day(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


def bounds(day: date) -> tuple[str, str]:
    """The day's first moment and the next day's, as stored timestamps write them."""
    start = datetime.combine(day, time(0, 0), tzinfo=TZ)
    return start.isoformat(timespec="seconds"), (start + timedelta(days=1)).isoformat(timespec="seconds")


def _rows(store: Any, sql: str, *args: Any) -> list[dict[str, Any]]:
    with store.connect() as db:
        return [dict(r) for r in db.execute(sql, args).fetchall()]


def _company(row: dict[str, Any]) -> dict[str, Any] | None:
    return {"id": row["company_id"], "name": row.get("company_name")} if row.get("company_id") else None


def _payload(row: dict[str, Any]) -> dict[str, Any]:
    try:
        value = json.loads(row.get("payload") or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def entries(store: Any, lo: str, hi: str) -> list[dict[str, Any]]:
    """What happened that day, oldest first."""
    out: list[dict[str, Any]] = []
    within = lambda at: bool(at) and lo <= at < hi  # noqa: E731

    for turn in _rows(store, "SELECT preview, started_at FROM turns WHERE origin = 'boss'"
                             " AND started_at >= ? AND started_at < ?", lo, hi):
        words = str(turn["preview"] or "").strip()[:_TEXT_LIMIT]
        if words:
            out.append({"at": turn["started_at"], "kind": "boss", "text": words})

    for email in _rows(store, "SELECT e.id, e.direction, e.kind, e.subject, e.created_at, e.company_id,"
                              " c.name AS company_name FROM emails e LEFT JOIN companies c ON c.id = e.company_id"
                              " WHERE e.created_at >= ? AND e.created_at < ?", lo, hi):
        out.append({"at": email["created_at"], "kind": "reply" if email["direction"] == "in" else "sent",
                    "email": {"id": email["id"], "subject": email["subject"], "kind": email["kind"]},
                    "company": _company(email)})

    for order in _rows(store, "SELECT id FROM work_orders WHERE (created_at >= ? AND created_at < ?)"
                              " OR (finished_at >= ? AND finished_at < ?)", lo, hi, lo, hi):
        record = store.work_order_get(order["id"])
        if not record:
            continue
        job = jobview.summary(record)
        if within(record["created_at"]):
            out.append({"at": record["created_at"], "kind": "job", "job": job})
        if record["status"] != "running" and within(record.get("finished_at")):
            out.append({"at": record["finished_at"], "kind": "jobDone", "job": job})

    for decision in _rows(store, "SELECT d.id, d.title, d.status, d.created_at, d.resolved_at, d.company_id,"
                                 " c.name AS company_name FROM decisions d LEFT JOIN companies c ON c.id = d.company_id"
                                 " WHERE (d.created_at >= ? AND d.created_at < ?)"
                                 " OR (d.resolved_at >= ? AND d.resolved_at < ?)", lo, hi, lo, hi):
        ref = {"id": decision["id"], "title": decision["title"], "status": decision["status"]}
        if within(decision["created_at"]):
            out.append({"at": decision["created_at"], "kind": "question", "decision": ref,
                        "company": _company(decision)})
        if decision["status"] != "pending" and within(decision.get("resolved_at")):
            out.append({"at": decision["resolved_at"], "kind": "settled", "decision": ref,
                        "company": _company(decision)})

    for report in _rows(store, "SELECT r.id, r.kind, r.title, r.created_at, r.work_order_id, r.company_id,"
                               " c.name AS company_name FROM reports r LEFT JOIN companies c ON c.id = r.company_id"
                               " WHERE r.kind IN ('notice', 'completion') AND r.created_at >= ? AND r.created_at < ?",
                        lo, hi):
        out.append({"at": report["created_at"], "kind": "report",
                    "report": {"id": report["id"], "kind": report["kind"], "title": report["title"]},
                    "company": _company(report), "job_id": report.get("work_order_id")})

    for event in _rows(store, "SELECT i.kind, i.payload, i.company_id, i.delivered_at, c.name AS company_name"
                              " FROM inbox i LEFT JOIN companies c ON c.id = i.company_id"
                              " WHERE i.delivered_at >= ? AND i.delivered_at < ?", lo, hi):
        if event["kind"] in _FOLLOW_UP:
            items = _payload(event).get("agenda_ids")
            out.append({"at": event["delivered_at"], "kind": "followUp",
                        "count": len(items) if isinstance(items, list) and items else 1,
                        "company": _company(event)})
        elif event["kind"] in _ROUTINE:
            out.append({"at": event["delivered_at"], "kind": "routine", "count": 1})

    out.sort(key=lambda entry: entry["at"])
    return _fold_routine(out)


def _fold_routine(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Back-to-back routine rounds become one line that says how many and until when."""
    out: list[dict[str, Any]] = []
    for entry in items:
        last = out[-1] if out else None
        if entry["kind"] == "routine" and last and last["kind"] == "routine":
            last["count"] += 1
            last["until"] = entry["at"]
            continue
        out.append(dict(entry))
    return out


def summary(store: Any, lo: str, hi: str) -> dict[str, Any] | None:
    """The end-of-day report she filed that day (on a Friday it is the weekly one)."""
    rows = _rows(store, "SELECT id, kind, title, body, created_at FROM reports WHERE kind IN ('daily', 'weekly')"
                        " AND created_at >= ? AND created_at < ? ORDER BY created_at DESC LIMIT 1", lo, hi)
    return rows[0] if rows else None


def first_day(store: Any) -> date | None:
    """The day the records begin: the log goes back no further."""
    rows = _rows(store, "SELECT MIN(created_at) AS first FROM companies")
    first = rows[0]["first"] if rows else None
    try:
        return datetime.fromisoformat(first).astimezone(TZ).date() if first else None
    except ValueError:
        return None


def build(store: Any, day: date, today: date, review_time: str) -> dict[str, Any]:
    lo, hi = bounds(day)
    begins = first_day(store)
    jobs = _rows(store, "SELECT status, COUNT(*) AS n FROM work_orders WHERE finished_at >= ? AND finished_at < ?"
                        " AND status != 'running' GROUP BY status", lo, hi)
    numbers = store.day_counts(lo, hi)
    numbers["jobs_done"] = sum(row["n"] for row in jobs if row["status"] == "done")
    numbers["jobs_stopped"] = sum(row["n"] for row in jobs if row["status"] != "done")
    return {
        "day": day.isoformat(),
        "today": day == today,
        "previous": (day - timedelta(days=1)).isoformat() if begins and day > begins else None,
        "next": (day + timedelta(days=1)).isoformat() if day < today else None,
        "numbers": numbers,
        "entries": entries(store, lo, hi),
        "summary": summary(store, lo, hi),
        "review_time": review_time,
    }
