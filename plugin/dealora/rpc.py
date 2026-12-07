"""Workbench RPC: plugin.dealora.<name> over the gateway's /api/ws."""

from __future__ import annotations

import re
from datetime import datetime, time as dtime
from pathlib import Path
from typing import Any

from . import (clock, core, daylog, hermes_bridge, inbox as inbox_events, jobview, messages, purpose, scheduler,
               tools, worklog as worklog_file)
from .core import store
from .store import answer_subject


def _today_start_iso() -> str:
    now = core.now_utc().astimezone(core.TZ)
    return datetime.combine(now.date(), dtime(0, 0), tzinfo=core.TZ).isoformat(timespec="seconds")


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
        "main_session": hermes_bridge.current_main_session(core.hermes_home(), s.meta_get("main_session_id")),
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
        "timezone": clock.zone(),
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
    return {"company": _next_step(record), "history": s.company_events(record["id"], limit=100),
            "emails": s.thread(record["id"]), "notes": notes,
            "agenda": [_worded(item) for item in s.agenda_list(company_id=record["id"])],
            "work_orders": s.work_order_list(company_id=record["id"], limit=20),
            "jobs": [jobview.summary(order) for order in _company_jobs(s, record)],
            "decisions": [d for d in s.decision_list() if d["company_id"] == record["id"]]}


def _company_jobs(s: Any, record: dict[str, Any], limit: int = 30) -> list[dict[str, Any]]:
    """The jobs done for a company, newest first. Some older work orders were never linked to
    their company; those are matched by the company's name or id written in the goal."""
    mark = re.compile(rf"\bid\s*[=＝]\s*{record['id']}(?!\d)", re.I)
    out = []
    for order in s.work_order_list(limit=500):
        goal = order.get("goal") or ""
        if order.get("company_id") == record["id"] or (
                order.get("company_id") is None and (record["name"] in goal or mark.search(goal))):
            out.append(order)
    return out[:limit]


def emails(params: dict, **kwargs: Any) -> dict[str, Any]:
    return {"emails": store().emails(limit=int(params.get("limit") or 200))}


_ORDER_STATUS = {"running": "running", "done": "done", "partial": "done", "failed": "blocked", "lost": "blocked"}


def _company_ref(row: dict[str, Any]) -> dict[str, Any] | None:
    if not row.get("company_id"):
        return None
    return {"id": row["company_id"], "name": row.get("company_name"), "slug": row.get("company_slug")}


def _worded(item: dict[str, Any]) -> dict[str, Any]:
    """An agenda item as the boss reads it. The reminders the system adds by itself (the daily
    review, the follow-up after each email) are stored in the words she reads; they are worded
    here in the boss's language."""
    if item.get("created_by") != "system":
        return item
    lang = core.setting("language")
    if item.get("title") == scheduler.REVIEW_TITLE:
        return {**item, "title": messages.text("daily_review.title", lang),
                "note": messages.text("daily_review.note", lang)}
    variant = next((name for name, note in tools.FOLLOW_UP_NOTES.items()
                    if f"（{note}）" in (item.get("title") or "")), None)
    if item.get("kind") == "follow_up" and variant:
        return {**item, "title": messages.text(f"follow_up.{variant}.title", lang, company=item.get("company_name") or ""),
                "note": messages.text(f"follow_up.{variant}.note", lang)}
    return item


def _next_step(company: dict[str, Any]) -> dict[str, Any]:
    """The company's next step as the boss reads it: the one the system sets after an email is worded
    in the boss's language; one she wrote herself is hers."""
    variant = next((name for name, note in tools.FOLLOW_UP_NOTES.items()
                    if company.get("next_action") == f"等回复；{note}"), None)
    if not variant:
        return company
    return {**company, "next_action": messages.text(f"follow_up.{variant}.next", core.setting("language"))}


def tasks(params: dict, **kwargs: Any) -> dict[str, Any]:
    """The workbench's task list, in the shape it had with kanban cards: reminders on the agenda
    are "scheduled", work orders are "running" / "done" / "blocked"."""
    s = store()
    out = []
    for item in map(_worded, s.agenda_list(limit=300)):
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


def email(params: dict, **kwargs: Any) -> dict[str, Any]:
    """One stored email in full, the company it belongs to, and the whole exchange with that company."""
    s = store()
    try:
        record = s.get_email(int(params.get("id")))
    except (TypeError, ValueError):
        record = None
    if not record:
        raise KeyError(f"no email {params.get('id')!r}")
    return {"email": record, "company": s.get_company(record["company_id"]), "thread": s.thread(record["company_id"])}


def _company_lookup(s: Any) -> Any:
    def resolve(ref: Any) -> dict[str, Any] | None:
        record = s.get_company(ref if isinstance(ref, int) else str(ref))
        return {"id": record["id"], "name": record["name"], "slug": record["slug"]} if record else None
    return resolve


def job(params: dict, **kwargs: Any) -> dict[str, Any]:
    """One job in full: what was asked, every step the sub-agent took, the result.
    The steps come from its stored session; they carry no raw command or arguments (see jobview)."""
    s = store()
    order = s.work_order_get(str(params.get("id") or ""))
    if not order:
        raise KeyError(f"no job {params.get('id')!r}")
    rows = (hermes_bridge.session_messages(core.hermes_home(), order["child_session"])
            if order.get("child_session") else None)
    view = jobview.steps(rows or [], resolve_company=_company_lookup(s), finished=order["status"] != "running")
    result = order.get("result")
    return {"job": jobview.summary(order), "goal": order["goal"], "brief": order["brief"],
            "result": result if isinstance(result, dict) else None,
            "result_text": None if isinstance(result, dict) else (order.get("result_raw") or None),
            "steps": view["steps"], "pages": view["pages"], "has_record": rows is not None}


def job_card(params: dict, **kwargs: Any) -> dict[str, Any]:
    """One job as the card in the conversation shows it: its name, its state, what it is doing now."""
    order = store().work_order_get(str(params.get("id") or ""))
    if not order:
        raise KeyError(f"no job {params.get('id')!r}")
    return {"job": jobview.summary(order)}


def board(params: dict, **kwargs: Any) -> dict[str, Any]:
    """What the product workbench shows beside the conversation, in one call: what the employee
    is doing right now, today's numbers, what waits for the boss, jobs and the agenda.
    Codes and stored text only: the workbench words everything in the boss's language."""
    s = store()
    age = scheduler.heartbeat_age(s)
    turn = s.turn_running()
    doing = None
    if turn:
        event = s.inbox_get(turn["inbox_id"]) if turn.get("inbox_id") else None
        doing = {"origin": turn["origin"], "event_kind": event["kind"] if event else None,
                 "since": turn["started_at"]}
    spend = _spend_today()
    finished = s.work_order_list(status=("done", "partial", "failed", "lost"), limit=int(params.get("recent") or 40))
    return {
        "now": core.iso(core.now_utc()),
        "timezone": clock.zone(),
        "employee": core.profile(),
        "alive": age is not None and age < 3 * scheduler.TICK_SECONDS + 30,
        "doing": doing,
        "capped": bool(spend and spend.get("capped")),
        "today": s.day_counts(_today_start_iso()),
        "unhandled_emails": len(s.inbox(unread_only=True)),
        "decisions": s.decision_list(limit=100),
        "boss_questions": s.boss_questions_open(),
        "running": [jobview.summary(order) for order in s.work_orders_running()],
        "upcoming": [{"id": item["id"], "title": item["title"], "note": item.get("note"), "kind": item["kind"],
                      "due_at": item["due_at"], "status": item["status"], "recur": item.get("recur"),
                      "skill": item.get("skill"), "company": jobview.company_ref(item)}
                     for item in map(_worded, s.agenda_list(limit=200))],
        "recent": [jobview.summary(order) for order in finished],
    }


def inbox(params: dict, **kwargs: Any) -> dict[str, Any]:
    s = store()
    return {"counts": s.inbox_counts(),
            "events": s.inbox_list(status=params.get("status") or None, limit=int(params.get("limit") or 100))}


def events(params: dict, **kwargs: Any) -> dict[str, Any]:
    """What kind of thing each of these system events was and which customer it was about, for
    the one-line label the conversation shows in place of the text the employee read."""
    s = store()
    ids = params.get("ids")
    out: dict[str, Any] = {}
    for raw in (ids if isinstance(ids, list) else [])[:200]:
        try:
            event = s.inbox_get(int(raw))
        except (TypeError, ValueError):
            continue
        if not event:
            continue
        company = s.get_company(event["company_id"]) if event.get("company_id") else None
        out[str(event["id"])] = {
            "kind": event["kind"], "created_at": event["created_at"],
            "company": {"id": company["id"], "name": company["name"]} if company else None}
    return {"events": out}


def decisions(params: dict, **kwargs: Any) -> dict[str, Any]:
    s = store()
    return {"decisions": s.decision_list(status=params.get("status", "pending") or None,
                                         limit=int(params.get("limit") or 100)),
            "boss_questions": s.boss_questions_open()}


def decision(params: dict, **kwargs: Any) -> dict[str, Any]:
    """One question to the boss, as the card in the conversation shows it."""
    row = store().decision_get(int(params.get("id") or 0))
    if not row:
        raise KeyError("no such decision")
    return {"decision": row}


def reports(params: dict, **kwargs: Any) -> dict[str, Any]:
    """Reports the employee made to the boss, newest first."""
    return {"reports": store().report_list(kind=params.get("kind") or None, since=params.get("since") or None,
                                           limit=int(params.get("limit") or 50))}


def report(params: dict, **kwargs: Any) -> dict[str, Any]:
    s = store()
    row = s.report_get(int(params.get("id") or 0))
    if not row:
        raise KeyError("no such report")
    order = s.work_order_get(row["work_order_id"]) if row.get("work_order_id") else None
    return {"report": row, "job": jobview.summary(order) if order else None}


def purposes(params: dict, **kwargs: Any) -> dict[str, Any]:
    """Why each of these tool calls was made, for calls still on screen from the live stream
    (a call read back from history carries its purpose in its own arguments)."""
    ids = params.get("ids")
    return {"purposes": purpose.recorded([str(i) for i in ids][:200] if isinstance(ids, list) else [])}


_CLOCK = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def settings(params: dict, **kwargs: Any) -> dict[str, Any]:
    """What the boss can change from the workbench."""
    return {"language": messages.language(core.setting("language")), "languages": list(messages.LANGUAGES),
            "review_time": str(core.setting("review_time")), "timezone": clock.zone()}


def settings_set(params: dict, **kwargs: Any) -> dict[str, Any]:
    s = store()
    if params.get("language") is not None:
        if params["language"] not in messages.LANGUAGES:
            raise ValueError("unknown language")
        s.setting_set("language", params["language"])
    if params.get("review_time") is not None:
        clock = str(params["review_time"]).strip()
        if not _CLOCK.match(clock):
            raise ValueError("review_time must be HH:MM")
        s.setting_set("review_time", clock)
        engine = core.engine()
        if engine is not None:
            engine.move_review(clock)
    return settings({})


def worklog(params: dict, **kwargs: Any) -> dict[str, Any]:
    day = str(params.get("day") or core.now().strftime("%Y-%m-%d"))
    return {"day": day, "markdown": worklog_file.render(store(), day, core.number("usd_cny"))}


def day_log(params: dict, **kwargs: Any) -> dict[str, Any]:
    """The log tab: one local day as numbers, timed entries and her end-of-day summary."""
    today = core.now().date()
    day = daylog.parse_day(params.get("day")) if params.get("day") else today
    if day is None:
        raise ValueError("day must be YYYY-MM-DD")
    if day > today:
        raise ValueError("that day has not come yet")
    return daylog.build(store(), day, today, str(core.setting("review_time")))


def materials(params: dict, **kwargs: Any) -> dict[str, Any]:
    """The company and product materials the employee works from, as stored (read-only here)."""
    folder = core.desk() / "knowledge"
    files = []
    for path in sorted(folder.glob("*")) if folder.is_dir() else []:
        if path.suffix.lower() not in (".md", ".txt") or path.name.startswith("."):
            continue
        text = _read(path, 200_000)
        if text is None:
            continue
        heading = next((line[2:].strip() for line in text.splitlines() if line.startswith("# ")), "")
        files.append({"name": path.name, "title": heading or path.stem, "text": text,
                      "updated_at": datetime.fromtimestamp(path.stat().st_mtime, core.TZ).isoformat(timespec="seconds")})
    return {"files": files}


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
    skills = []
    for base, source in ((core.skills_dir(), "employee"), (home / "skills", "profile")):
        if base.is_dir():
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
                            subject=str(params.get("subject") or answer_subject(last["subject"])),
                            body=body, in_reply_to=last["id"])
    s.supersede_simulated_reply(last["id"])
    event = inbox_events.reply_arrived(s, reply["id"])
    return {"email_id": reply["id"], "event_id": event and event["id"]}


METHODS = {
    "overview": overview,
    "companies": companies,
    "company": company,
    "emails": emails,
    "email": email,
    "job": job,
    "job_card": job_card,
    "board": board,
    "tasks": tasks,
    "inbox": inbox,
    "events": events,
    "decisions": decisions,
    "decision": decision,
    "reports": reports,
    "report": report,
    "purposes": purposes,
    "settings": settings,
    "settings_set": settings_set,
    "worklog": worklog,
    "day_log": day_log,
    "materials": materials,
    "health": health,
    "buyer_reply": buyer_reply,
    "context": context,
}
