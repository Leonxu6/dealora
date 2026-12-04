#!/usr/bin/env python3
"""One-off: carry the employee's open task cards over to the agenda.

The task board is no longer how the employee works. Every card still waiting on the board
becomes an agenda reminder (title, body, company, due time, skill, and the old card id), and
every card that was stuck waiting for the boss becomes a "waiting for your decision" entry.
It then queues the one-off "take stock" event, the first thing the employee is fed in the new
way of working. Nothing on the board is changed: it is opened read-only. Run it again and it
adds nothing twice.

    python3 employee/scripts/migrate_cards_to_agenda.py --dry-run     # show what would be written
    python3 employee/scripts/migrate_cards_to_agenda.py               # write it

Run it while the gateway is not serving the profile.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "plugin"))

from dealora import inbox  # noqa: E402
from dealora.ops_store import HK  # noqa: E402
from dealora.store import Store  # noqa: E402

NOTE_LIMIT = 4000


def _read_only(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def _first_skill(raw: str | None) -> str | None:
    try:
        skills = json.loads(raw) if raw else []
    except ValueError:
        return None
    return skills[0] if isinstance(skills, list) and skills and isinstance(skills[0], str) else None


def collect(board: Path, business: Path, profile: str, now: datetime) -> tuple[list[dict], list[dict]]:
    """(reminders, decisions) to write, read from the board and the old card tables."""
    with _read_only(board) as db:
        cards = [dict(r) for r in db.execute(
            "SELECT id, title, body, status, skills, block_kind FROM tasks"
            " WHERE assignee = ? AND status IN ('scheduled', 'blocked') ORDER BY created_at, id", (profile,))]
    with _read_only(business) as db:
        due = {r["card_id"]: r["due_at"] for r in db.execute(
            "SELECT card_id, due_at FROM scheduled_cards WHERE status = 'waiting'")}
        links = {r["card_id"]: dict(r) for r in db.execute(
            "SELECT card_id, company_id, kind, due_at FROM company_tasks ORDER BY created_at")}

    reminders, decisions = [], []
    for card in cards:
        link = links.get(card["id"]) or {}
        body = (card["body"] or "").strip()
        if card["status"] == "blocked":
            decisions.append({"card": card["id"], "title": card["title"].strip(), "company_id": link.get("company_id"),
                              "detail": (body + "\n\n（从旧任务卡迁来：这张卡当时卡在等老板答复。）").strip()[:NOTE_LIMIT]})
            continue
        when = due.get(card["id"]) or link.get("due_at")
        when = datetime.fromisoformat(when) if when else now
        if when.tzinfo is None:
            when = when.replace(tzinfo=HK)
        company_id = link.get("company_id")
        kind = "follow_up" if link.get("kind") == "follow_up" else ("next_step" if company_id else "reminder")
        reminders.append({"card": card["id"], "title": card["title"].strip(), "note": body[:NOTE_LIMIT] or None,
                          "company_id": company_id, "kind": kind, "skill": _first_skill(card["skills"]),
                          "due_at": when.astimezone(HK).isoformat(timespec="seconds"), "overdue": when <= now})
    return reminders, decisions


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--profile", default="dora")
    parser.add_argument("--board", type=Path, default=Path.home() / ".hermes" / "kanban.db")
    parser.add_argument("--business", type=Path, help="the employee's business database (default: the profile's)")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-onboarding", action="store_true",
                        help="do not queue the 'take stock' event that opens the new way of working")
    args = parser.parse_args()
    business = args.business or (Path.home() / ".hermes" / "profiles" / args.profile / "plugin-data" / "dealora"
                                 / "dealora.db")
    for path in (args.board, business):
        if not path.exists():
            print(f"not found: {path}", file=sys.stderr)
            return 1

    now = datetime.now(HK)
    reminders, decisions = collect(args.board, business, args.profile, now)
    overdue = sum(1 for r in reminders if r["overdue"])
    print(f"cards on the board for {args.profile}: {len(reminders)} waiting ({overdue} already due),"
          f" {len(decisions)} stuck waiting for the boss")
    if args.dry_run:
        for r in reminders:
            print(f"  reminder  {r['due_at']}  {r['kind']:<9} {r['skill'] or '-':<18} {r['card']}  {r['title'][:50]}")
        for d in decisions:
            print(f"  decision  {d['card']}  {d['title'][:60]}")
        print("dry run: nothing written")
        return 0

    store = Store(business)        # brings the database up to the current version first
    added = existed = 0
    for r in reminders:
        row = store.agenda_add(r["title"], r["due_at"], note=r["note"], company_id=r["company_id"], kind=r["kind"],
                               skill=r["skill"], created_by="migration", source_card=r["card"])
        existed += bool(row.get("already_exists"))
        added += not row.get("already_exists")
    asked = 0
    for d in decisions:
        row = store.decision_add(d["title"], d["detail"], company_id=d["company_id"], source="migration")
        asked += not row.get("already_exists")
    with store.connect() as db:
        total = db.execute("SELECT COUNT(*) FROM agenda WHERE created_by = 'migration'").fetchone()[0]
    print(f"reminders added: {added} (already there: {existed}); decisions added: {asked}")
    print(f"agenda entries from the migration now: {total} (expected {len(reminders)})")
    if not args.no_onboarding:
        event = inbox.onboarding(store, now.isoformat(timespec="seconds"))
        print(f"'take stock' event: #{event['id']} ({'already queued' if event.get('duplicate') else 'queued'},"
              f" status {event['status']})")
    return 0 if total == len(reminders) else 2


if __name__ == "__main__":
    raise SystemExit(main())
