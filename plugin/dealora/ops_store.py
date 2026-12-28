"""Operational tables (schema v2): how the one-timeline employee is driven.

- inbox:          events waiting to be fed into the main session, one at a time
- agenda:         timed reminders, which only the employee edits (replaces kanban cards)
- work_orders:    every job handed to a sub-agent: brief, status, result
- decisions:      things waiting for the boss, which never block the employee
- boss_questions: questions the boss asked that she promised to answer later
- turns:          one row per turn of the main session
- email_drafts:   letters that could not go out yet, kept word for word until they do
- spend_days:     per-day spend baseline for the daily cap

Mixed into Store. Standard library only, like store.py.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta
from typing import Any, Iterable

from .clock import TZ
from .text import same_letter, same_subject

OPS_SCHEMA = """
CREATE TABLE IF NOT EXISTS inbox (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    kind          TEXT NOT NULL,
    priority      INTEGER NOT NULL,
    dedupe_key    TEXT UNIQUE,          -- e.g. reply:57; NULL is never deduplicated
    company_id    INTEGER REFERENCES companies(id),
    title         TEXT NOT NULL,
    body          TEXT NOT NULL,        -- what the employee reads (the header is added on delivery)
    payload       TEXT,                 -- JSON: ids the settle step needs (email_id, agenda_ids...)
    status        TEXT NOT NULL DEFAULT 'pending',  -- pending / delivered / running / done / failed / cancelled
    attempts      INTEGER NOT NULL DEFAULT 0,
    delivery_id   TEXT,                 -- Bot Chat delivery id of the current attempt
    turn_id       TEXT,
    note          TEXT,                 -- why it was requeued, failed or cancelled
    created_at    TEXT NOT NULL,
    delivered_at  TEXT,
    started_at    TEXT,
    finished_at   TEXT
);
CREATE INDEX IF NOT EXISTS idx_inbox_status ON inbox(status, priority, id);
CREATE INDEX IF NOT EXISTS idx_inbox_delivery ON inbox(delivery_id);

CREATE TABLE IF NOT EXISTS agenda (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    title        TEXT NOT NULL,
    note         TEXT,
    company_id   INTEGER REFERENCES companies(id),
    kind         TEXT NOT NULL DEFAULT 'next_step',  -- follow_up / next_step / reminder / recurring
    due_at       TEXT NOT NULL,
    recur        TEXT,                  -- 'daily@18:00' (the employee's local time)
    skill        TEXT,                  -- suggested skill for whoever does it
    status       TEXT NOT NULL DEFAULT 'open',       -- open / due (handed to the inbox) / done / cancelled
    created_by   TEXT NOT NULL,         -- dora / system / migration
    source_card  TEXT,                  -- old kanban card id, for migrated rows
    inbox_id     INTEGER,               -- the inbox event that carried it once due
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    done_at      TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_agenda_source_card ON agenda(source_card) WHERE source_card IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_agenda_due ON agenda(status, due_at);
CREATE INDEX IF NOT EXISTS idx_agenda_company ON agenda(company_id, status);

CREATE TABLE IF NOT EXISTS work_orders (
    id             TEXT PRIMARY KEY,    -- t_xxxxxxxx, also the workbench's task card id
    company_id     INTEGER REFERENCES companies(id),
    skill          TEXT,
    goal           TEXT NOT NULL,
    title          TEXT,                -- a short name for the boss, written by the employee
    brief          TEXT NOT NULL,       -- goal and context exactly as the employee wrote them
    status         TEXT NOT NULL DEFAULT 'running',  -- running / done / partial / failed / lost
    delegation_id  TEXT,
    child_session  TEXT,
    child_subagent TEXT,
    parent_turn    TEXT,
    result         TEXT,                -- JSON per the output contract, when it validated
    result_raw     TEXT,
    tools          TEXT,                -- JSON: the child's tool call history
    acknowledged   INTEGER NOT NULL DEFAULT 0,       -- the result reached the main session
    problem_event  INTEGER,             -- inbox event raised about it, if any
    note           TEXT,
    reason         TEXT,                -- why it did not complete: not_dispatched / stopped_early / bad_format / restart
    created_at     TEXT NOT NULL,
    finished_at    TEXT,
    duration_ms    INTEGER
);
CREATE INDEX IF NOT EXISTS idx_work_orders_status ON work_orders(status, created_at);
CREATE INDEX IF NOT EXISTS idx_work_orders_child ON work_orders(child_session);
CREATE INDEX IF NOT EXISTS idx_work_orders_company ON work_orders(company_id, status);

CREATE TABLE IF NOT EXISTS decisions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    title        TEXT NOT NULL,
    detail       TEXT,
    company_id   INTEGER REFERENCES companies(id),
    options      TEXT,                  -- JSON list
    status       TEXT NOT NULL DEFAULT 'pending',    -- pending / resolved / cancelled
    answer       TEXT,
    source       TEXT NOT NULL DEFAULT 'dora',       -- dora / system
    created_at   TEXT NOT NULL,
    resolved_at  TEXT,
    recommendation TEXT,                -- which option she would take, and why
    deadline       TEXT,                -- when she needs the answer by
    default_action TEXT,                -- what she does if nobody answers by then
    expired_event  INTEGER              -- the inbox event that told her the deadline passed
);
CREATE INDEX IF NOT EXISTS idx_decisions_status ON decisions(status, id);

CREATE TABLE IF NOT EXISTS reports (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    kind          TEXT NOT NULL,        -- notice / completion / daily / weekly
    title         TEXT NOT NULL,        -- the conclusion, in one line
    body          TEXT NOT NULL,
    company_id    INTEGER REFERENCES companies(id),
    work_order_id TEXT,
    turn_id       TEXT,
    delivered     TEXT,                 -- JSON: which channels it went out on
    created_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_reports_created ON reports(created_at);

CREATE TABLE IF NOT EXISTS boss_questions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    question     TEXT NOT NULL,
    context      TEXT,                  -- what she was doing when asked
    status       TEXT NOT NULL DEFAULT 'open',       -- open / answered
    source       TEXT NOT NULL,         -- tool (answer_later) / detected
    inbox_id     INTEGER,               -- the follow-up event
    turn_id      TEXT,
    created_at   TEXT NOT NULL,
    answered_at  TEXT
);

CREATE TABLE IF NOT EXISTS turns (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    turn_id      TEXT NOT NULL UNIQUE,
    session_id   TEXT,
    origin       TEXT NOT NULL,         -- event / boss / worker_result / other
    inbox_id     INTEGER,
    preview      TEXT,
    started_at   TEXT NOT NULL,
    ended_at     TEXT,
    outcome      TEXT,                  -- completed / failed / interrupted
    exit_reason  TEXT,
    steered      INTEGER NOT NULL DEFAULT 0,         -- the boss interjected during this turn
    companies    TEXT                   -- JSON list of company ids touched
);
CREATE INDEX IF NOT EXISTS idx_turns_started ON turns(started_at);

-- Letters she wrote that could not go out yet (outside working hours, or the day's first emails used
-- up), kept word for word: the letter that goes out later is the one she wrote, not a new version of it.
CREATE TABLE IF NOT EXISTS email_drafts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id   INTEGER NOT NULL REFERENCES companies(id),
    kind         TEXT NOT NULL,         -- first / follow_up / reply
    to_addr      TEXT NOT NULL,
    uses_contact INTEGER NOT NULL DEFAULT 1,   -- recheck a first email or follow-up against the company's contact
    subject      TEXT NOT NULL,
    body         TEXT NOT NULL,
    answering_id INTEGER,               -- the email it continues (reply, follow_up) when it was written
    seen_id      INTEGER,               -- the newest email of the company's thread when it was written
    version      INTEGER NOT NULL DEFAULT 1,        -- goes up each time its text is changed or it is claimed
    status       TEXT NOT NULL DEFAULT 'waiting',   -- waiting / sending (claimed by one sender) / sent / dropped
    email_id     INTEGER,               -- the email it went out as
    note         TEXT,                  -- why it was dropped, or that it was changed before it went out
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_email_drafts_company ON email_drafts(company_id, kind, status);

CREATE TABLE IF NOT EXISTS spend_days (
    day             TEXT PRIMARY KEY,   -- the employee's local date
    baseline_usd    REAL NOT NULL,      -- cumulative cost when the day began
    latest_usd      REAL NOT NULL,
    capped_at       TEXT,
    updated_at      TEXT NOT NULL,
    baseline_tokens INTEGER NOT NULL DEFAULT 0,   -- the same for tokens, for a cap on tokens
    latest_tokens   INTEGER NOT NULL DEFAULT 0,
    pricing         TEXT                -- fingerprint of the prices the total was worked out with
);
"""

# Columns added after a table first shipped: created on a fresh database by the schema above,
# added to an existing one by ensure_columns().
ADDED_COLUMNS: dict[str, dict[str, str]] = {
    "email_drafts": {"uses_contact": "INTEGER NOT NULL DEFAULT 1"},
    "work_orders": {"title": "TEXT", "reason": "TEXT"},
    "decisions": {"recommendation": "TEXT", "deadline": "TEXT", "default_action": "TEXT",
                  "expired_event": "INTEGER"},
    # v4, real mail: the headers that thread a conversation, who else was on it, what came attached,
    # and whether an outbound email really went out (status sending/sent/failed/bounced, error).
    "emails": {"message_id": "TEXT", "refs": "TEXT", "cc": "TEXT", "from_name": "TEXT", "to_name": "TEXT",
               "reply_to": "TEXT", "headers": "TEXT", "attachments": "TEXT", "error": "TEXT",
               "sent_by": "TEXT NOT NULL DEFAULT 'dora'"},
    # v0.2, any model: the plugin prices tokens itself, and a model with no price is capped by tokens.
    "spend_days": {"baseline_tokens": "INTEGER NOT NULL DEFAULT 0", "latest_tokens": "INTEGER NOT NULL DEFAULT 0",
                   "pricing": "TEXT"},
}


def _spent(row: Any) -> dict[str, Any]:
    """A spend_days row with what the day has spent: dollars, and tokens for a cap on tokens."""
    found = dict(row)
    return {**found, "spent_usd": max(0.0, found["latest_usd"] - found["baseline_usd"]),
            "spent_tokens": max(0, int(found.get("latest_tokens") or 0) - int(found.get("baseline_tokens") or 0))}


def ensure_columns(db: sqlite3.Connection) -> None:
    for table, columns in ADDED_COLUMNS.items():
        have = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
        for name, kind in columns.items():
            if name not in have:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")


class DraftConflict(Exception):
    """Another letter of the same kind is already held for the company (or the one named has changed)."""

    def __init__(self, draft: dict[str, Any] | None):
        super().__init__("draft conflict")
        self.draft = draft


def _same_draft(row: Any, to_addr: str, subject: str, body: str, answering_id: int | None) -> bool:
    return (row["to_addr"] == to_addr and row["answering_id"] == answering_id
            and same_subject(row["subject"], subject) and same_letter(row["body"], body))


def drop_drafts(db: sqlite3.Connection, company_id: int, note: str, kind: str | None = None) -> int:
    """Letters held for a company that must not go out any more. One being sent right now is left to finish."""
    sql, args = "UPDATE email_drafts SET status = 'dropped', note = ?, updated_at = ? WHERE company_id = ? AND status = 'waiting'", \
        [note, _now(), company_id]
    if kind:
        sql += " AND kind = ?"
        args.append(kind)
    return db.execute(sql, args).rowcount


# A company in one of these stages is being worked and must always have a next step.
ACTIVE_STAGES = ("researched", "needs_contact", "emailed", "replied", "demo_booked")
MAX_ATTEMPTS = 3
_FOLLOW_UP_NOTES = (
    "到期没回就跟进",
    "对方回过信，到期没再回就跟进一次",
    "已经跟进过两次：到期仍没回就结案",
)


def _reminder_action(row: sqlite3.Row | dict[str, Any]) -> str:
    title = row["title"] or ""
    if row["kind"] == "follow_up":
        note = next((n for n in _FOLLOW_UP_NOTES if title.endswith(f"（{n}）")), None)
        if note:
            return f"等回复；{note}"
    return title


def _sync_company_next_action(db: sqlite3.Connection, company_id: int | None) -> None:
    """Keep companies.next_action / next_action_at aligned with open reminders after one closes."""
    if not company_id:
        return
    company = db.execute("SELECT stage, next_action, next_action_at FROM companies WHERE id = ?",
                         (company_id,)).fetchone()
    if company is None:
        return
    if company["stage"] == "closed":
        if company["next_action"] is not None or company["next_action_at"] is not None:
            db.execute("UPDATE companies SET next_action = NULL, next_action_at = NULL WHERE id = ?", (company_id,))
        return
    # Untimed bounce and owner notes do not belong to any reminder.
    if company["next_action"] and not company["next_action_at"]:
        return
    active = db.execute(
        """
        SELECT title, due_at, kind FROM agenda a
        WHERE a.company_id = ? AND (a.status = 'open' OR
              (a.status = 'due' AND (a.inbox_id IS NULL OR EXISTS (
                  SELECT 1 FROM inbox i WHERE i.id = a.inbox_id
                    AND i.status IN ('pending', 'delivered', 'running')))))
        ORDER BY a.due_at, a.id
        """,
        (company_id,),
    ).fetchall()
    if active:
        if any(r["due_at"] == company["next_action_at"] and _reminder_action(r) == company["next_action"]
               for r in active):
            return
        chosen = active[0]
        db.execute("UPDATE companies SET next_action = ?, next_action_at = ? WHERE id = ?",
                   (_reminder_action(chosen), chosen["due_at"], company_id))
    elif company["next_action_at"]:
        db.execute("UPDATE companies SET next_action = NULL, next_action_at = NULL WHERE id = ?", (company_id,))


def _clock() -> datetime:
    """The one place these tables read the time (tests replace it)."""
    return datetime.now(TZ)


def _now() -> str:
    return _clock().isoformat(timespec="seconds")


def _json(value: Any) -> str | None:
    return None if value is None else json.dumps(value, ensure_ascii=False)


def _row(row: sqlite3.Row | None, *json_fields: str) -> dict[str, Any] | None:
    if row is None:
        return None
    out = dict(row)
    for field in json_fields:
        if out.get(field):
            try:
                out[field] = json.loads(out[field])
            except ValueError:
                pass
    return out


def next_occurrence(recur: str, after: datetime) -> datetime:
    """'daily@HH:MM' → the first such local time strictly after *after*."""
    kind, _, clock = recur.partition("@")
    if kind != "daily":
        raise ValueError(f"unknown recurrence {recur!r}")
    hour, minute = (int(part) for part in clock.split(":"))
    local = after.astimezone(TZ)
    candidate = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return candidate if candidate > local else candidate + timedelta(days=1)


class OpsMixin:
    """Methods over the operational tables. Expects ``self.connect()`` from Store."""

    # ---------- meta ----------

    def meta_get(self, key: str, default: str | None = None) -> str | None:
        with self.connect() as db:
            row = db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def meta_set(self, key: str, value: Any) -> None:
        with self.connect() as db:
            db.execute("INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                       (key, str(value)))

    def setting_get(self, key: str) -> str | None:
        """A setting changed from the workbench (language, daily report time); None when untouched."""
        return self.meta_get(f"setting.{key}")

    def setting_set(self, key: str, value: Any) -> None:
        self.meta_set(f"setting.{key}", value)

    def instance_id(self) -> str:
        """A random id for this database, so delivery ids never repeat across a restored copy."""
        value = self.meta_get("instance_id")
        if not value:
            with self.connect() as db:
                db.execute("INSERT OR IGNORE INTO meta(key, value) VALUES ('instance_id', ?)", (uuid.uuid4().hex,))
            value = self.meta_get("instance_id")
        return value

    # ---------- inbox ----------

    def inbox_add(self, kind: str, priority: int, title: str, body: str, *, dedupe_key: str | None = None,
                  company_id: int | None = None, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Queue an event. With a dedupe_key already used, returns that row with ``duplicate: True``."""
        with self.connect() as db:
            cur = db.execute(
                "INSERT OR IGNORE INTO inbox (kind, priority, dedupe_key, company_id, title, body, payload, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (kind, priority, dedupe_key, company_id, title, body, _json(payload), _now()),
            )
            if cur.rowcount:
                return _row(db.execute("SELECT * FROM inbox WHERE id = ?", (cur.lastrowid,)).fetchone(), "payload")
            row = db.execute("SELECT * FROM inbox WHERE dedupe_key = ?", (dedupe_key,)).fetchone()
            return {**_row(row, "payload"), "duplicate": True}

    def inbox_by_dedupe_key(self, dedupe_key: str) -> dict[str, Any] | None:
        with self.connect() as db:
            return _row(db.execute("SELECT * FROM inbox WHERE dedupe_key = ?", (dedupe_key,)).fetchone(), "payload")

    def inbox_set_body(self, event_id: int, body: str, payload: dict[str, Any] | None = None) -> None:
        with self.connect() as db:
            if payload is None:
                db.execute("UPDATE inbox SET body = ? WHERE id = ?", (body, event_id))
            else:
                db.execute("UPDATE inbox SET body = ?, payload = ? WHERE id = ?", (body, _json(payload), event_id))

    def inbox_get(self, event_id: int) -> dict[str, Any] | None:
        with self.connect() as db:
            return _row(db.execute("SELECT * FROM inbox WHERE id = ?", (event_id,)).fetchone(), "payload")

    def inbox_by_delivery(self, delivery_id: str) -> dict[str, Any] | None:
        with self.connect() as db:
            return _row(db.execute("SELECT * FROM inbox WHERE delivery_id = ?", (delivery_id,)).fetchone(), "payload")

    def inbox_next(self, kinds: Iterable[str] | None = None) -> dict[str, Any] | None:
        """The pending event to feed next: lowest priority number first, then oldest."""
        sql, args = "SELECT * FROM inbox WHERE status = 'pending'", []
        if kinds is not None:
            kinds = list(kinds)
            if not kinds:
                return None
            sql += f" AND kind IN ({', '.join('?' for _ in kinds)})"
            args.extend(kinds)
        with self.connect() as db:
            return _row(db.execute(sql + " ORDER BY priority, id LIMIT 1", args).fetchone(), "payload")

    def inbox_in_flight(self) -> list[dict[str, Any]]:
        with self.connect() as db:
            rows = db.execute("SELECT * FROM inbox WHERE status IN ('delivered', 'running') ORDER BY id").fetchall()
        return [_row(r, "payload") for r in rows]

    def inbox_list(self, status: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        sql, args = "SELECT * FROM inbox", []
        if status:
            sql += " WHERE status = ?"
            args.append(status)
        with self.connect() as db:
            rows = db.execute(sql + " ORDER BY id DESC LIMIT ?", (*args, limit)).fetchall()
        return [_row(r, "payload") for r in rows]

    def inbox_counts(self) -> dict[str, int]:
        with self.connect() as db:
            rows = db.execute("SELECT status, COUNT(*) AS n FROM inbox GROUP BY status").fetchall()
        return {r["status"]: r["n"] for r in rows}

    def inbox_has_open(self, kind: str) -> bool:
        with self.connect() as db:
            return db.execute("SELECT 1 FROM inbox WHERE kind = ? AND status IN ('pending', 'delivered', 'running')"
                              " LIMIT 1", (kind,)).fetchone() is not None

    def inbox_last(self, kind: str) -> dict[str, Any] | None:
        with self.connect() as db:
            return _row(db.execute("SELECT * FROM inbox WHERE kind = ? ORDER BY id DESC LIMIT 1", (kind,)).fetchone(),
                        "payload")

    def inbox_mark_delivered(self, event_id: int, delivery_id: str) -> None:
        with self.connect() as db:
            db.execute("UPDATE inbox SET status = 'delivered', attempts = attempts + 1, delivery_id = ?,"
                       " delivered_at = ?, started_at = NULL, turn_id = NULL WHERE id = ?",
                       (delivery_id, _now(), event_id))

    def inbox_mark_running(self, event_id: int, turn_id: str | None) -> None:
        with self.connect() as db:
            db.execute("UPDATE inbox SET status = 'running', turn_id = ?, started_at = ?"
                       " WHERE id = ? AND status IN ('delivered', 'running')", (turn_id, _now(), event_id))

    def inbox_mark_done(self, event_id: int, note: str | None = None) -> bool:
        with self.connect() as db:
            cur = db.execute("UPDATE inbox SET status = 'done', finished_at = ?, note = COALESCE(?, note)"
                             " WHERE id = ? AND status IN ('delivered', 'running', 'pending')", (_now(), note, event_id))
            return bool(cur.rowcount)

    def inbox_requeue(self, event_id: int, note: str) -> str:
        """Put an event back after a failed attempt; after MAX_ATTEMPTS it is marked failed instead.
        Returns the new status."""
        with self.connect() as db:
            row = db.execute("SELECT attempts, status FROM inbox WHERE id = ?", (event_id,)).fetchone()
            if not row or row["status"] in ("done", "cancelled", "failed"):
                return row["status"] if row else "missing"
            status = "failed" if row["attempts"] >= MAX_ATTEMPTS else "pending"
            db.execute("UPDATE inbox SET status = ?, note = ?, finished_at = ? WHERE id = ?",
                       (status, note, _now() if status == "failed" else None, event_id))
            if status == "failed":
                companies = [r["company_id"] for r in db.execute(
                    "SELECT DISTINCT company_id FROM agenda WHERE inbox_id = ? AND company_id IS NOT NULL",
                    (event_id,)).fetchall()]
                for company_id in companies:
                    _sync_company_next_action(db, company_id)
            return status

    def inbox_cancel(self, event_id: int, note: str) -> None:
        with self.connect() as db:
            db.execute("UPDATE inbox SET status = 'cancelled', note = ?, finished_at = ?"
                       " WHERE id = ? AND status = 'pending'", (note, _now(), event_id))

    # ---------- agenda ----------

    def agenda_add(self, title: str, due_at: str, *, note: str | None = None, company_id: int | None = None,
                   kind: str = "next_step", recur: str | None = None, skill: str | None = None,
                   created_by: str = "dora", source_card: str | None = None,
                   near_minutes: int = 60) -> dict[str, Any]:
        """Add a reminder. An open one for the same company with the same title, due within
        *near_minutes*, is returned instead (``already_exists``): a re-fed event must not double it."""
        title = title.strip()
        if not title:
            raise ValueError("title is required")
        due = datetime.fromisoformat(due_at)
        ts = _now()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                if source_card:
                    row = db.execute("SELECT * FROM agenda WHERE source_card = ?", (source_card,)).fetchone()
                    if row:
                        db.execute("COMMIT")
                        return {**dict(row), "already_exists": True}
                lo = (due - timedelta(minutes=near_minutes)).isoformat(timespec="seconds")
                hi = (due + timedelta(minutes=near_minutes)).isoformat(timespec="seconds")
                row = db.execute(
                    "SELECT * FROM agenda WHERE status IN ('open', 'due') AND title = ? AND company_id IS ?"
                    " AND due_at BETWEEN ? AND ?", (title, company_id, lo, hi)).fetchone()
                if row:
                    db.execute("COMMIT")
                    return {**dict(row), "already_exists": True}
                cur = db.execute(
                    "INSERT INTO agenda (title, note, company_id, kind, due_at, recur, skill, created_by, source_card,"
                    " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (title, note, company_id, kind, due.isoformat(timespec="seconds"), recur, skill, created_by,
                     source_card, ts, ts))
                row = db.execute("SELECT * FROM agenda WHERE id = ?", (cur.lastrowid,)).fetchone()
                db.execute("COMMIT")
                return dict(row)
            except Exception:
                db.execute("ROLLBACK")
                raise

    def agenda_get(self, agenda_id: int) -> dict[str, Any] | None:
        with self.connect() as db:
            return _row(db.execute("SELECT * FROM agenda WHERE id = ?", (agenda_id,)).fetchone())

    def agenda_list(self, status: str | Iterable[str] | None = ("open", "due"), company_id: int | None = None,
                    due_before: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        sql = ("SELECT a.*, c.name AS company_name, c.slug AS company_slug FROM agenda a"
               " LEFT JOIN companies c ON c.id = a.company_id")
        where, args = [], []
        if status:
            statuses = [status] if isinstance(status, str) else list(status)
            where.append(f"a.status IN ({', '.join('?' for _ in statuses)})")
            args.extend(statuses)
        if company_id is not None:
            where.append("a.company_id = ?")
            args.append(company_id)
        if due_before:
            where.append("a.due_at <= ?")
            args.append(due_before)
        if where:
            sql += " WHERE " + " AND ".join(where)
        with self.connect() as db:
            return [dict(r) for r in db.execute(sql + " ORDER BY a.due_at, a.id LIMIT ?", (*args, limit)).fetchall()]

    def agenda_cancel(self, agenda_id: int, reason: str | None = None) -> dict[str, Any] | None:
        ts = _now()
        with self.connect() as db:
            changed = db.execute("UPDATE agenda SET status = 'cancelled', note = CASE WHEN ? IS NULL THEN note ELSE"
                                 " COALESCE(note || char(10), '') || '取消原因：' || ? END, updated_at = ?, done_at = ?"
                                 " WHERE id = ? AND status IN ('open', 'due')",
                                 (reason, reason, ts, ts, agenda_id)).rowcount
            row = _row(db.execute("SELECT * FROM agenda WHERE id = ?", (agenda_id,)).fetchone())
            if changed and row and row.get("company_id"):
                _sync_company_next_action(db, row["company_id"])
            return row

    def agenda_cancel_company(self, company_id: int, kind: str | None = None, reason: str | None = None) -> int:
        sql, args = "UPDATE agenda SET status = 'cancelled', updated_at = ?, done_at = ?", [_now(), _now()]
        if reason:
            sql += ", note = COALESCE(note || char(10), '') || '取消原因：' || ?"
            args.append(reason)
        sql += " WHERE company_id = ? AND status IN ('open', 'due')"
        args.append(company_id)
        if kind:
            sql += " AND kind = ?"
            args.append(kind)
        with self.connect() as db:
            changed = db.execute(sql, args).rowcount
            if changed:
                _sync_company_next_action(db, company_id)
            return changed

    def agenda_reschedule(self, agenda_id: int, due_at: str, note: str | None = None) -> dict[str, Any] | None:
        due = datetime.fromisoformat(due_at).isoformat(timespec="seconds")
        with self.connect() as db:
            db.execute("UPDATE agenda SET due_at = ?, status = 'open', inbox_id = NULL, note = COALESCE(?, note),"
                       " updated_at = ? WHERE id = ? AND status IN ('open', 'due')", (due, note, _now(), agenda_id))
            return _row(db.execute("SELECT * FROM agenda WHERE id = ?", (agenda_id,)).fetchone())

    def agenda_done(self, agenda_id: int) -> None:
        """Close one reminder; a recurring one moves to its next occurrence instead."""
        with self.connect() as db:
            row = db.execute("SELECT * FROM agenda WHERE id = ?", (agenda_id,)).fetchone()
            if not row or row["status"] not in ("open", "due"):
                return
            ts = _now()
            if row["recur"]:
                nxt = next_occurrence(row["recur"], _clock()).isoformat(timespec="seconds")
                db.execute("UPDATE agenda SET due_at = ?, status = 'open', inbox_id = NULL, updated_at = ? WHERE id = ?",
                           (nxt, ts, agenda_id))
            else:
                db.execute("UPDATE agenda SET status = 'done', done_at = ?, updated_at = ? WHERE id = ?",
                           (ts, ts, agenda_id))
                if row["company_id"]:
                    _sync_company_next_action(db, row["company_id"])

    def agenda_take_due(self, now_iso: str, limit: int = 5) -> list[dict[str, Any]]:
        """Open reminders whose time has come, oldest first (they are not changed here)."""
        return self.agenda_list(status="open", due_before=now_iso, limit=limit)

    def agenda_mark_due(self, agenda_ids: Iterable[int], inbox_id: int) -> None:
        ts = _now()
        with self.connect() as db:
            for agenda_id in agenda_ids:
                db.execute("UPDATE agenda SET status = 'due', inbox_id = ?, updated_at = ? WHERE id = ? AND status = 'open'",
                           (inbox_id, ts, agenda_id))

    def agenda_settle_event(self, inbox_id: int) -> int:
        """The event that carried these reminders was handled: close the ones she didn't reschedule."""
        with self.connect() as db:
            ids = [r["id"] for r in db.execute("SELECT id FROM agenda WHERE inbox_id = ? AND status = 'due'",
                                               (inbox_id,)).fetchall()]
        for agenda_id in ids:
            self.agenda_done(agenda_id)
        return len(ids)

    def agenda_counts(self, now_iso: str, day_end_iso: str) -> dict[str, Any]:
        with self.connect() as db:
            one = lambda sql, *a: db.execute(sql, a).fetchone()[0]  # noqa: E731
            nxt = db.execute(
                "SELECT a.title, a.due_at, c.name AS company_name FROM agenda a LEFT JOIN companies c"
                " ON c.id = a.company_id WHERE a.status = 'open' AND a.due_at > ? ORDER BY a.due_at LIMIT 1",
                (now_iso,)).fetchone()
            return {
                "overdue": one("SELECT COUNT(*) FROM agenda WHERE status = 'open' AND due_at <= ?", now_iso),
                "handed": one("SELECT COUNT(*) FROM agenda WHERE status = 'due'"),
                "later_today": one("SELECT COUNT(*) FROM agenda WHERE status = 'open' AND due_at > ? AND due_at <= ?",
                                   now_iso, day_end_iso),
                "open_total": one("SELECT COUNT(*) FROM agenda WHERE status IN ('open', 'due')"),
                "next": dict(nxt) if nxt else None,
            }

    # ---------- held letters ----------

    def draft_hold(self, company_id: int, kind: str, to_addr: str, subject: str, body: str,
                   answering_id: int | None, seen_id: int | None, *,
                   replace: tuple[int, int] | None = None, uses_contact: bool = True) -> dict[str, Any]:
        """Keep a letter that cannot go out yet. A company has at most one held letter of each kind.
        Without *replace*, the same letter again returns the one held, and a different one raises
        DraftConflict. With *replace* (draft id, version read before), the held letter's text is changed,
        only if it is still that draft at that version. Checked inside the write: two senders at once
        cannot both think they saved their own letter."""
        ts = _now()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = db.execute("SELECT * FROM email_drafts WHERE company_id = ? AND kind = ?"
                                 " AND status IN ('waiting', 'sending') ORDER BY id DESC LIMIT 1",
                                 (company_id, kind)).fetchone()
                same = row is not None and row["status"] == "waiting" and _same_draft(
                    row, to_addr, subject, body, answering_id)
                if replace is None and row is None:
                    draft_id = db.execute(
                        "INSERT INTO email_drafts (company_id, kind, to_addr, subject, body, answering_id, seen_id,"
                        " uses_contact, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (company_id, kind, to_addr, subject, body, answering_id, seen_id, uses_contact, ts, ts)).lastrowid
                elif same:
                    draft_id = row["id"]
                elif (replace is not None and row is not None and row["status"] == "waiting"
                      and (row["id"], row["version"]) == tuple(replace)):
                    draft_id = row["id"]
                    db.execute("UPDATE email_drafts SET to_addr = ?, subject = ?, body = ?, answering_id = ?, seen_id = ?,"
                               " uses_contact = ?, version = version + 1, updated_at = ? WHERE id = ?",
                               (to_addr, subject, body, answering_id, seen_id, uses_contact, ts, draft_id))
                else:
                    db.execute("COMMIT")
                    raise DraftConflict(dict(row) if row else None)
                found = db.execute("SELECT * FROM email_drafts WHERE id = ?", (draft_id,)).fetchone()
                db.execute("COMMIT")
                return dict(found)
            except DraftConflict:
                raise
            except Exception:
                db.execute("ROLLBACK")
                raise

    def draft_claim(self, draft_id: int, version: int, to_addr: str, subject: str, body: str,
                    answering_id: int | None, seen_id: int | None, *, uses_contact: bool = True) -> dict[str, Any] | None:
        """Take a waiting letter to send it, with the text about to go out (a change made now is kept,
        so a retry after a failed send sends the changed letter). Only one sender gets it: the one whose
        update found it still waiting at *version*. None for everyone else."""
        with self.connect() as db:
            claimed = db.execute(
                "UPDATE email_drafts SET status = 'sending', to_addr = ?, subject = ?, body = ?, answering_id = ?,"
                " seen_id = ?, uses_contact = ?, version = version + 1, updated_at = ?"
                " WHERE id = ? AND status = 'waiting' AND version = ?",
                (to_addr, subject, body, answering_id, seen_id, uses_contact, _now(), draft_id, version)).rowcount
            return _row(db.execute("SELECT * FROM email_drafts WHERE id = ?", (draft_id,)).fetchone()) if claimed else None

    def draft_release(self, draft_id: int) -> None:
        """The send of a claimed letter failed and nothing went out: it waits again, as it was claimed."""
        with self.connect() as db:
            db.execute("UPDATE email_drafts SET status = 'waiting', email_id = NULL, updated_at = ?"
                       " WHERE id = ? AND status = 'sending'",
                       (_now(), draft_id))

    def draft_get(self, draft_id: int) -> dict[str, Any] | None:
        with self.connect() as db:
            return _row(db.execute("SELECT * FROM email_drafts WHERE id = ?", (draft_id,)).fetchone())

    def drafts_waiting(self, company_id: int, kind: str | None = None,
                       statuses: tuple[str, ...] = ("waiting",)) -> list[dict[str, Any]]:
        marks = ", ".join("?" for _ in statuses)
        sql, args = f"SELECT * FROM email_drafts WHERE company_id = ? AND status IN ({marks})", [company_id, *statuses]
        if kind:
            sql += " AND kind = ?"
            args.append(kind)
        with self.connect() as db:
            return [dict(r) for r in db.execute(sql + " ORDER BY id DESC", args).fetchall()]

    def draft_close(self, draft_id: int, status: str, *, email_id: int | None = None, note: str | None = None) -> None:
        """A held letter went out (sent, as *email_id*) or will not (dropped, with *note*)."""
        with self.connect() as db:
            db.execute("UPDATE email_drafts SET status = ?, email_id = COALESCE(?, email_id), note = COALESCE(?, note),"
                       " updated_at = ? WHERE id = ? AND status IN ('waiting', 'sending')",
                       (status, email_id, note, _now(), draft_id))

    def drafts_drop_company(self, company_id: int, note: str, kind: str | None = None) -> int:
        with self.connect() as db:
            return drop_drafts(db, company_id, note, kind)

    # ---------- work orders ----------

    def work_order_add(self, goal: str, brief: str, *, company_id: int | None = None, skill: str | None = None,
                       parent_turn: str | None = None, title: str | None = None) -> dict[str, Any]:
        order_id = "t_" + uuid.uuid4().hex[:8]
        with self.connect() as db:
            db.execute("INSERT INTO work_orders (id, company_id, skill, goal, title, brief, parent_turn, created_at)"
                       " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       (order_id, company_id, skill, goal, title, brief, parent_turn, _now()))
            return _row(db.execute("SELECT * FROM work_orders WHERE id = ?", (order_id,)).fetchone())

    def work_order_update(self, order_id: str, **fields: Any) -> dict[str, Any] | None:
        allowed = {"status", "delegation_id", "child_session", "child_subagent", "result", "result_raw", "tools",
                   "acknowledged", "problem_event", "note", "finished_at", "duration_ms", "company_id",
                   "title", "reason"}
        cols = {k: (_json(v) if k in ("result", "tools") and not isinstance(v, (str, type(None))) else v)
                for k, v in fields.items() if k in allowed}
        with self.connect() as db:
            if cols:
                db.execute(f"UPDATE work_orders SET {', '.join(f'{k} = ?' for k in cols)} WHERE id = ?",
                           (*cols.values(), order_id))
            return _row(db.execute("SELECT * FROM work_orders WHERE id = ?", (order_id,)).fetchone(), "result", "tools")

    def work_order_get(self, order_id: str) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT w.*, c.name AS company_name, c.slug AS company_slug FROM work_orders w"
                " LEFT JOIN companies c ON c.id = w.company_id WHERE w.id = ?", (order_id,)).fetchone()
        return _row(row, "result", "tools")

    def work_order_by_child(self, child_session: str) -> dict[str, Any] | None:
        with self.connect() as db:
            return _row(db.execute("SELECT * FROM work_orders WHERE child_session = ?", (child_session,)).fetchone(),
                        "result", "tools")

    def work_order_claim_start(self, goal: str, child_session: str, child_subagent: str | None) -> dict[str, Any] | None:
        """Link a just-started child to the newest running order with that goal and no child yet."""
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = db.execute("SELECT id FROM work_orders WHERE status = 'running' AND child_session IS NULL"
                                 " AND goal = ? ORDER BY created_at DESC LIMIT 1", (goal,)).fetchone()
                if row is None:  # the goal was reworded on the way: fall back to the newest unlinked one
                    row = db.execute("SELECT id FROM work_orders WHERE status = 'running' AND child_session IS NULL"
                                     " ORDER BY created_at DESC LIMIT 1").fetchone()
                if row is not None:
                    db.execute("UPDATE work_orders SET child_session = ?, child_subagent = ? WHERE id = ?",
                               (child_session, child_subagent, row["id"]))
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK")
                raise
        return self.work_order_get(row["id"]) if row is not None else None

    def work_order_list(self, status: str | Iterable[str] | None = None, company_id: int | None = None,
                        since: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        sql = ("SELECT w.*, c.name AS company_name, c.slug AS company_slug FROM work_orders w"
               " LEFT JOIN companies c ON c.id = w.company_id")
        where, args = [], []
        if status:
            statuses = [status] if isinstance(status, str) else list(status)
            where.append(f"w.status IN ({', '.join('?' for _ in statuses)})")
            args.extend(statuses)
        if company_id is not None:
            where.append("w.company_id = ?")
            args.append(company_id)
        if since:
            where.append("w.created_at >= ?")
            args.append(since)
        if where:
            sql += " WHERE " + " AND ".join(where)
        with self.connect() as db:
            rows = db.execute(sql + " ORDER BY w.created_at DESC LIMIT ?", (*args, limit)).fetchall()
        return [_row(r, "result", "tools") for r in rows]

    def work_orders_running(self) -> list[dict[str, Any]]:
        return self.work_order_list(status="running", limit=20)

    def work_orders_acknowledge(self, delegation_id: str) -> int:
        """The results of this dispatch reached the main session."""
        with self.connect() as db:
            return db.execute("UPDATE work_orders SET acknowledged = 1 WHERE delegation_id = ?",
                              (delegation_id,)).rowcount

    def work_order_companies(self, delegation_id: str) -> list[int]:
        """The companies the work orders of this dispatch were about."""
        with self.connect() as db:
            return [row[0] for row in db.execute(
                "SELECT DISTINCT company_id FROM work_orders WHERE delegation_id = ? AND company_id IS NOT NULL",
                (delegation_id,))]

    def work_order_reopen(self, child_subagent: str) -> dict[str, Any] | None:
        """A finished sub-agent was given a follow-up: its order runs again."""
        with self.connect() as db:
            row = db.execute("SELECT id FROM work_orders WHERE child_subagent = ? ORDER BY created_at DESC LIMIT 1",
                             (child_subagent,)).fetchone()
            if row is None:
                return None
            db.execute("UPDATE work_orders SET status = 'running', finished_at = NULL, acknowledged = 0,"
                       " problem_event = NULL, reason = NULL WHERE id = ?", (row["id"],))
        return self.work_order_get(row["id"])

    # ---------- decisions ----------

    def decision_add(self, title: str, detail: str | None = None, *, company_id: int | None = None,
                     options: list[str] | None = None, source: str = "dora", recommendation: str | None = None,
                     deadline: str | None = None, default_action: str | None = None) -> dict[str, Any]:
        with self.connect() as db:
            row = db.execute("SELECT * FROM decisions WHERE status = 'pending' AND title = ? AND company_id IS ?",
                             (title.strip(), company_id)).fetchone()
            if row:
                return {**_row(row, "options"), "already_exists": True}
            cur = db.execute("INSERT INTO decisions (title, detail, company_id, options, source, created_at,"
                             " recommendation, deadline, default_action) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                             (title.strip(), detail, company_id, _json(options), source, _now(),
                              recommendation, deadline, default_action))
            return _row(db.execute("SELECT * FROM decisions WHERE id = ?", (cur.lastrowid,)).fetchone(), "options")

    def decision_get(self, decision_id: int) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT d.*, c.name AS company_name, c.slug AS company_slug FROM decisions d"
                " LEFT JOIN companies c ON c.id = d.company_id WHERE d.id = ?", (decision_id,)).fetchone()
        return _row(row, "options")

    def decisions_past_deadline(self, now_iso: str) -> list[dict[str, Any]]:
        """Pending decisions whose deadline has passed and that she has not been told about yet."""
        with self.connect() as db:
            rows = db.execute(
                "SELECT d.*, c.name AS company_name, c.slug AS company_slug FROM decisions d"
                " LEFT JOIN companies c ON c.id = d.company_id WHERE d.status = 'pending'"
                " AND d.deadline IS NOT NULL AND d.deadline <= ? AND d.expired_event IS NULL ORDER BY d.deadline",
                (now_iso,)).fetchall()
        return [_row(r, "options") for r in rows]

    def decision_mark_expired(self, decision_id: int, inbox_id: int) -> None:
        with self.connect() as db:
            db.execute("UPDATE decisions SET expired_event = ? WHERE id = ?", (inbox_id, decision_id))

    def decision_resolve(self, decision_id: int, answer: str, status: str = "resolved") -> dict[str, Any] | None:
        with self.connect() as db:
            db.execute("UPDATE decisions SET status = ?, answer = ?, resolved_at = ? WHERE id = ? AND status = 'pending'",
                       (status, answer, _now(), decision_id))
            return _row(db.execute("SELECT * FROM decisions WHERE id = ?", (decision_id,)).fetchone(), "options")

    def decision_list(self, status: str | None = "pending", limit: int = 50) -> list[dict[str, Any]]:
        sql = ("SELECT d.*, c.name AS company_name, c.slug AS company_slug FROM decisions d"
               " LEFT JOIN companies c ON c.id = d.company_id")
        args: list[Any] = []
        if status:
            sql += " WHERE d.status = ?"
            args.append(status)
        with self.connect() as db:
            rows = db.execute(sql + " ORDER BY d.id DESC LIMIT ?", (*args, limit)).fetchall()
        return [_row(r, "options") for r in rows]

    # ---------- reports to the boss ----------

    def report_add(self, kind: str, title: str, body: str, *, company_id: int | None = None,
                   work_order_id: str | None = None, turn_id: str | None = None) -> dict[str, Any]:
        with self.connect() as db:
            cur = db.execute("INSERT INTO reports (kind, title, body, company_id, work_order_id, turn_id, created_at)"
                             " VALUES (?, ?, ?, ?, ?, ?, ?)",
                             (kind, title.strip(), body.strip(), company_id, work_order_id, turn_id, _now()))
            report_id = cur.lastrowid
        return self.report_get(report_id)

    def report_get(self, report_id: int) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT r.*, c.name AS company_name, c.slug AS company_slug FROM reports r"
                " LEFT JOIN companies c ON c.id = r.company_id WHERE r.id = ?", (report_id,)).fetchone()
        return _row(row, "delivered")

    def report_delivered(self, report_id: int, channels: list[str]) -> None:
        with self.connect() as db:
            db.execute("UPDATE reports SET delivered = ? WHERE id = ?", (_json(channels), report_id))

    def report_list(self, kind: str | None = None, since: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        sql = ("SELECT r.*, c.name AS company_name, c.slug AS company_slug FROM reports r"
               " LEFT JOIN companies c ON c.id = r.company_id")
        where, args = [], []
        if kind:
            where.append("r.kind = ?")
            args.append(kind)
        if since:
            where.append("r.created_at >= ?")
            args.append(since)
        if where:
            sql += " WHERE " + " AND ".join(where)
        with self.connect() as db:
            rows = db.execute(sql + " ORDER BY r.id DESC LIMIT ?", (*args, limit)).fetchall()
        return [_row(r, "delivered") for r in rows]

    # ---------- boss questions ----------

    def boss_question_add(self, question: str, *, context: str | None = None, source: str = "tool",
                          turn_id: str | None = None) -> dict[str, Any]:
        with self.connect() as db:
            cur = db.execute("INSERT INTO boss_questions (question, context, source, turn_id, created_at)"
                             " VALUES (?, ?, ?, ?, ?)", (question.strip(), context, source, turn_id, _now()))
            return dict(db.execute("SELECT * FROM boss_questions WHERE id = ?", (cur.lastrowid,)).fetchone())

    def boss_question_link(self, question_id: int, inbox_id: int) -> None:
        with self.connect() as db:
            db.execute("UPDATE boss_questions SET inbox_id = ? WHERE id = ?", (inbox_id, question_id))

    def boss_question_answered(self, question_id: int) -> None:
        with self.connect() as db:
            db.execute("UPDATE boss_questions SET status = 'answered', answered_at = ? WHERE id = ? AND status = 'open'",
                       (_now(), question_id))

    def boss_questions_open(self) -> list[dict[str, Any]]:
        with self.connect() as db:
            return [dict(r) for r in db.execute("SELECT * FROM boss_questions WHERE status = 'open' ORDER BY id")]

    # ---------- turns ----------

    def turn_start(self, turn_id: str, *, session_id: str | None, origin: str, inbox_id: int | None = None,
                   preview: str | None = None) -> None:
        with self.connect() as db:
            db.execute("INSERT OR IGNORE INTO turns (turn_id, session_id, origin, inbox_id, preview, started_at)"
                       " VALUES (?, ?, ?, ?, ?, ?)", (turn_id, session_id, origin, inbox_id, (preview or "")[:200], _now()))

    def turn_end(self, turn_id: str, *, outcome: str, exit_reason: str | None = None) -> dict[str, Any] | None:
        with self.connect() as db:
            db.execute("UPDATE turns SET ended_at = ?, outcome = ?, exit_reason = ? WHERE turn_id = ? AND ended_at IS NULL",
                       (_now(), outcome, exit_reason, turn_id))
            return _row(db.execute("SELECT * FROM turns WHERE turn_id = ?", (turn_id,)).fetchone(), "companies")

    def turn_get(self, turn_id: str) -> dict[str, Any] | None:
        with self.connect() as db:
            return _row(db.execute("SELECT * FROM turns WHERE turn_id = ?", (turn_id,)).fetchone(), "companies")

    def turn_mark_steered(self, turn_id: str) -> None:
        with self.connect() as db:
            db.execute("UPDATE turns SET steered = 1 WHERE turn_id = ?", (turn_id,))

    def turn_touch_company(self, turn_id: str, company_id: int) -> None:
        with self.connect() as db:
            row = db.execute("SELECT companies FROM turns WHERE turn_id = ?", (turn_id,)).fetchone()
            if row is None:
                return
            ids = json.loads(row["companies"]) if row["companies"] else []
            if company_id not in ids:
                ids.append(company_id)
                db.execute("UPDATE turns SET companies = ? WHERE turn_id = ?", (json.dumps(ids), turn_id))

    def turn_running(self) -> dict[str, Any] | None:
        with self.connect() as db:
            return _row(db.execute("SELECT * FROM turns WHERE ended_at IS NULL ORDER BY id DESC LIMIT 1").fetchone(),
                        "companies")

    def turn_last(self) -> dict[str, Any] | None:
        with self.connect() as db:
            return _row(db.execute("SELECT * FROM turns ORDER BY id DESC LIMIT 1").fetchone(), "companies")

    def turns_close_stale(self, note: str = "gateway restarted") -> int:
        """At boot: turns still open belong to a process that died."""
        with self.connect() as db:
            return db.execute("UPDATE turns SET ended_at = ?, outcome = 'interrupted', exit_reason = ?"
                              " WHERE ended_at IS NULL", (_now(), note)).rowcount

    # ---------- spend ----------

    def spend_update(self, day: str, total_usd: float, tokens: int = 0, pricing: str | None = None) -> dict[str, Any]:
        """Record the cumulative cost and tokens; the first reading of a day becomes that day's
        baseline. A total that went down (sessions pruned) lowers the baseline with it, never the
        day's spend. *pricing* fingerprints the prices the total was worked out with: when they
        change, what the day has spent so far stays as it was and only new calls count at the new
        prices (a price change is not spending)."""
        ts = _now()
        with self.connect() as db:
            row = db.execute("SELECT * FROM spend_days WHERE day = ?", (day,)).fetchone()
            if row is None:
                previous = db.execute("SELECT latest_usd, latest_tokens, pricing FROM spend_days"
                                      " ORDER BY day DESC LIMIT 1").fetchone()
                if previous and (pricing is None or previous["pricing"] in (None, pricing)):
                    baseline = min(previous["latest_usd"], total_usd)
                    base_tokens = min(previous["latest_tokens"] or 0, tokens)
                else:                        # the first reading ever, or the prices changed overnight
                    baseline, base_tokens = total_usd, tokens
                db.execute("INSERT INTO spend_days (day, baseline_usd, latest_usd, baseline_tokens, latest_tokens,"
                           " pricing, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                           (day, baseline, total_usd, base_tokens, tokens, pricing, ts))
            else:
                baseline, base_tokens = row["baseline_usd"], row["baseline_tokens"] or 0
                if pricing is not None and row["pricing"] != pricing:
                    baseline = total_usd - max(0.0, row["latest_usd"] - row["baseline_usd"])
                elif total_usd < row["latest_usd"]:
                    baseline = max(0.0, baseline - (row["latest_usd"] - total_usd))
                if tokens < (row["latest_tokens"] or 0):
                    base_tokens = max(0, base_tokens - ((row["latest_tokens"] or 0) - tokens))
                db.execute("UPDATE spend_days SET baseline_usd = ?, latest_usd = ?, baseline_tokens = ?,"
                           " latest_tokens = ?, pricing = COALESCE(?, pricing), updated_at = ? WHERE day = ?",
                           (baseline, total_usd, base_tokens, tokens, pricing, ts, day))
            row = db.execute("SELECT * FROM spend_days WHERE day = ?", (day,)).fetchone()
        return _spent(row)

    def spend_day(self, day: str) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM spend_days WHERE day = ?", (day,)).fetchone()
        return _spent(row) if row else None

    def spend_mark_capped(self, day: str) -> bool:
        with self.connect() as db:
            return bool(db.execute("UPDATE spend_days SET capped_at = ? WHERE day = ? AND capped_at IS NULL",
                                   (_now(), day)).rowcount)

    # ---------- enforced rule: every active company has a next step ----------

    def companies_missing_next_step(self, grace_minutes: int = 10,
                                    company_ids: Iterable[int] | None = None) -> list[dict[str, Any]]:
        """Active companies with nothing that will bring them back: no open reminder, no running
        work order, no queued event, no pending decision. A company touched within the grace
        window is skipped, since the turn working on it may still be about to leave one."""
        cutoff = (_clock() - timedelta(minutes=grace_minutes)).isoformat(timespec="seconds")
        marks = ", ".join("?" for _ in ACTIVE_STAGES)
        sql = f"""
            SELECT c.* FROM companies c
            WHERE c.stage IN ({marks}) AND c.do_not_contact = 0 AND c.updated_at <= ?
              AND NOT EXISTS (SELECT 1 FROM agenda a WHERE a.company_id = c.id AND (a.status = 'open' OR
                    (a.status = 'due' AND EXISTS (SELECT 1 FROM inbox i WHERE i.id = a.inbox_id
                                                  AND i.status IN ('pending', 'delivered', 'running')))))
              AND NOT EXISTS (SELECT 1 FROM work_orders w WHERE w.company_id = c.id AND w.status = 'running')
              AND NOT EXISTS (SELECT 1 FROM inbox i WHERE i.company_id = c.id
                              AND i.status IN ('pending', 'delivered', 'running'))
              AND NOT EXISTS (SELECT 1 FROM decisions d WHERE d.company_id = c.id AND d.status = 'pending')
        """
        args: list[Any] = [*ACTIVE_STAGES, cutoff]
        if company_ids is not None:
            ids = list(company_ids)
            if not ids:
                return []
            sql += f" AND c.id IN ({', '.join('?' for _ in ids)})"
            args.extend(ids)
        with self.connect() as db:
            return [dict(r) for r in db.execute(sql + " ORDER BY c.updated_at", args).fetchall()]

    def ready_to_email_count(self) -> int:
        """Companies researched, with a contact, that have not been emailed yet."""
        with self.connect() as db:
            return db.execute(
                "SELECT COUNT(*) FROM companies c WHERE c.stage = 'researched' AND c.do_not_contact = 0"
                " AND COALESCE(c.contact_email, '') != ''"
                " AND NOT EXISTS (SELECT 1 FROM emails e WHERE e.company_id = c.id AND e.direction = 'out')"
            ).fetchone()[0]
