"""Workbench RPC: plugin.dealora.<name> over the gateway's /api/ws."""

from __future__ import annotations

from datetime import datetime, time as dtime
from pathlib import Path
from typing import Any

from . import core, hermes_bridge, inbox as inbox_events, scheduler, worklog as worklog_file
from .core import store


def _today_start_iso() -> str:
    now = core.now_utc().astimezone(core.HK)
    return datetime.combine(now.date(), dtime(0, 0), tzinfo=core.HK).isoformat(timespec="seconds")


def _spend_today() -> dict[str, Any] | None:
    """None when this process has no scheduler: the panel skips the figure instead of reading a missing one."""
    engine = core.engine()
    return engine.spend_state() if engine else None


def health(params: dict, **kwargs: Any) -> dict[str, Any]:
    """Is the employee being fed: scheduler heartbeat, bridge self-check, queue, spend."""
    s = store()
    age = scheduler.heartbeat_age(s)
    return {
        "scheduler": {"heartbeat_age_seconds": None if age is None else round(age),
                      "alive": age is not None and age < 3 * scheduler.TICK_SECONDS + 30,
                      "started_at": s.meta_get("scheduler_started_at"),
                      "problems": s.meta_get("scheduler_problems") or None},
        "main_session": s.meta_get("main_session_id") or hermes_bridge.main_session_id(core.hermes_home()),
        "inbox": s.inbox_counts(),
        "in_flight": [{"id": e["id"], "kind": e["kind"], "title": e["title"], "status": e["status"],
                       "attempts": e["attempts"], "delivered_at": e["delivered_at"]} for e in s.inbox_in_flight()],
        "running_turn": s.turn_running(),
        "work_orders_running": len(s.work_orders_running()),
        "spend": _spend_today(),
    }


def overview(params: dict, **kwargs: Any) -> dict[str, Any]:
    s = store()
    age = scheduler.heartbeat_age(s)
    return {
        "now": core.iso(core.now_utc()),
        "prospects": s.stage_counts(),
        "ready_to_email": s.ready_to_email_count(),
        "today": s.day_counts(_today_start_iso()),
        "unhandled_emails": len(s.inbox(unread_only=True)),
        "pending_decisions": len(s.decision_list()),
        "open_boss_questions": len(s.boss_questions_open()),
        "employee": core.profile(),
        "spend_today": _spend_today(),
        "scheduler_heartbeat_age_seconds": None if age is None else round(age),
        "scheduler_problems": s.meta_get("scheduler_problems") or None,
    }


def companies(params: dict, **kwargs: Any) -> dict[str, Any]:
    s = store()
    rows = s.list_companies(stage=params.get("stage"), query=params.get("query"), limit=int(params.get("limit") or 200))
    return {"counts": s.stage_counts(), "companies": rows}


def company(params: dict, **kwargs: Any) -> dict[str, Any]:
    s = store()
    record = s.get_company(params.get("company"))
    if not record:
        raise KeyError(f"no company {params.get('company')!r}")
    notes = None
    if record.get("notes_path"):
        path = Path(record["notes_path"])
        if not path.is_absolute():
            path = core.desk() / path
        try:
            if path.resolve().is_relative_to(core.desk().resolve()) and path.is_file():
                notes = path.read_text(encoding="utf-8")[:60_000]
        except OSError:
            notes = None
    return {"company": record, "history": s.company_events(record["id"], limit=100),
            "emails": s.thread(record["id"]), "notes": notes,
            "agenda": s.agenda_list(company_id=record["id"]),
            "work_orders": s.work_order_list(company_id=record["id"], limit=20),
            "decisions": [d for d in s.decision_list() if d["company_id"] == record["id"]]}


def emails(params: dict, **kwargs: Any) -> dict[str, Any]:
    return {"emails": store().emails(limit=int(params.get("limit") or 200))}


_ORDER_STATUS = {"running": "running", "done": "done", "partial": "done", "failed": "blocked", "lost": "blocked"}


def _company_ref(row: dict[str, Any]) -> dict[str, Any] | None:
    if not row.get("company_id"):
        return None
    return {"id": row["company_id"], "name": row.get("company_name"), "slug": row.get("company_slug")}


def tasks(params: dict, **kwargs: Any) -> dict[str, Any]:
    """The workbench's task list, in the shape it had with kanban cards: reminders on the agenda
    are "scheduled", work orders are "running" / "done" / "blocked"."""
    s = store()
    out = []
    for item in s.agenda_list(limit=300):
        out.append({"id": f"a_{item['id']}", "title": item["title"], "body": item.get("note") or "",
                    "status": "scheduled", "priority": 0, "created_at": item["created_at"], "started_at": None,
                    "completed_at": None, "result": None, "skills": [item["skill"]] if item.get("skill") else [],
                    "start_at": item["due_at"], "company": _company_ref(item), "kind": item["kind"], "sessions": []})
    for order in s.work_order_list(limit=int(params.get("limit") or 100)):
        out.append({"id": order["id"], "title": order["goal"], "body": order["brief"],
                    "status": _ORDER_STATUS.get(order["status"], order["status"]), "priority": 0,
                    "created_at": order["created_at"], "started_at": order["created_at"],
                    "completed_at": order["finished_at"], "result": order.get("result") or order.get("note"),
                    "skills": [order["skill"]] if order.get("skill") else [], "start_at": None,
                    "company": _company_ref(order), "kind": "work_order", "state": order["status"],
                    "sessions": [order["child_session"]] if order.get("child_session") else []})
    return {"tasks": out}


def reasoning(params: dict, **kwargs: Any) -> dict[str, Any]:
    """A sub-agent's thinking is kept by Hermes in its own session; the workbench opens that
    session directly. Kept so the old polling call gets an empty, well-formed answer."""
    return {"offset": int(params.get("offset") or 0), "deltas": []}


def inbox(params: dict, **kwargs: Any) -> dict[str, Any]:
    s = store()
    return {"counts": s.inbox_counts(),
            "events": s.inbox_list(status=params.get("status") or None, limit=int(params.get("limit") or 100))}


def decisions(params: dict, **kwargs: Any) -> dict[str, Any]:
    s = store()
    return {"decisions": s.decision_list(status=params.get("status", "pending") or None,
                                         limit=int(params.get("limit") or 100)),
            "boss_questions": s.boss_questions_open()}


def worklog(params: dict, **kwargs: Any) -> dict[str, Any]:
    day = str(params.get("day") or core.now().strftime("%Y-%m-%d"))
    return {"day": day, "markdown": worklog_file.render(store(), day, core.number("usd_cny"))}


def _read(path: Path, limit: int = 40_000) -> str | None:
    try:
        return path.read_text(encoding="utf-8")[:limit] if path.is_file() else None
    except OSError:
        return None


def _skill_meta(skill_md: Path) -> dict[str, str]:
    text = _read(skill_md, 4000) or ""
    meta = {"name": skill_md.parent.name, "description": ""}
    if text.startswith("---"):
        for line in text.split("---", 2)[1].splitlines():
            key, _, value = line.partition(":")
            if key.strip() in ("name", "description") and value.strip():
                meta[key.strip()] = value.strip().strip('"')
    return meta


def context(params: dict, **kwargs: Any) -> dict[str, Any]:
    """What the employee knows right now: job description, memory, skills, knowledge files."""
    home = core.hermes_home()
    soul = home / "SOUL.md"
    employee_skills = soul.resolve().parent / "skills" if soul.is_symlink() else None
    skills = []
    for base, source in ((employee_skills, "employee"), (home / "skills", "profile")):
        if base and base.is_dir():
            for md in sorted(base.rglob("SKILL.md")):
                if "/." in str(md.relative_to(base)):
                    continue
                skills.append({**_skill_meta(md), "source": source})
    knowledge_dir = core.desk() / "knowledge"
    knowledge = [{"name": p.name, "size": p.stat().st_size}
                 for p in sorted(knowledge_dir.glob("*")) if p.is_file()] if knowledge_dir.is_dir() else []
    return {
        "soul": _read(soul),
        "memory": _read(home / "memories" / "MEMORY.md"),
        "user": _read(home / "memories" / "USER.md"),
        "skills": skills,
        "knowledge": knowledge,
    }


def buyer_reply(params: dict, **kwargs: Any) -> dict[str, Any]:
    """The boss plays a buyer from the workbench: deliver a reply as if the prospect wrote it."""
    s = store()
    record = s.get_company(params.get("company"))
    if not record:
        raise KeyError(f"no company {params.get('company')!r}")
    outbound = [m for m in s.thread(record["id"]) if m["direction"] == "out"]
    if not outbound:
        raise ValueError(f"Dora has not emailed {record['name']} yet")
    last = outbound[-1]
    body = str(params.get("body") or "").strip()
    if not body:
        raise ValueError("body is required")
    reply = s.receive_email(record["id"], from_addr=last["to_addr"], to_addr=last["from_addr"],
                            subject=str(params.get("subject") or ("Re: " + last["subject"])),
                            body=body, in_reply_to=last["id"])
    event = inbox_events.reply_arrived(s, reply["id"])
    return {"email_id": reply["id"], "event_id": event and event["id"]}


METHODS = {
    "overview": overview,
    "companies": companies,
    "company": company,
    "emails": emails,
    "tasks": tasks,
    "reasoning": reasoning,
    "inbox": inbox,
    "decisions": decisions,
    "worklog": worklog,
    "health": health,
    "buyer_reply": buyer_reply,
    "context": context,
}
