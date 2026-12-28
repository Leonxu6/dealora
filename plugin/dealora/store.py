"""Dealora business data: companies, emails, and (schema v2, ops_store.py) the tables that
drive the one-timeline employee: inbox, agenda, work orders, decisions.

One SQLite file per employee, shared by:
- the Hermes plugin (the employee's tools and hooks, the mail sync, the scheduler),
- the workbench (shows prospects and email threads, through the plugin's RPC),
- the scripts and the setup wizard (status, doctor).

Standard library only, so the scripts and tests can import it without Hermes.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from . import clock, ops_store
from .clock import TZ
from .ops_store import OPS_SCHEMA, OpsMixin, ensure_columns

# v1: companies, emails, kanban card links. v2 adds the operational tables and stops writing the
# three kanban tables (company_tasks, scheduled_cards, card_sessions), kept for reference. v3 adds a
# few columns. v4: real mail; emails get their headers, delivery status and who sent them. v5 ensure companies.stage can be NULL
SCHEMA_VERSION = 5

# Outbound email status: sending → sent, or failed (never left: not counted anywhere), or bounced.
OUT_DELIVERED = ("sending", "sent", "bounced")

# Pipeline stages, in order. "closed" ends a company (with close_reason).
STAGES = (
    "new",            # 待调研: found, not researched yet
    "researched",     # 已调研: researched, worth contacting, has a contact
    "needs_contact",  # 待补联系方式: worth contacting, no public contact found yet
    "emailed",        # 已发信: first email sent, waiting for a reply
    "replied",        # 已回复: the prospect replied, conversation ongoing
    "demo_booked",    # 约到演示: a demo time is agreed
    "parked",         # 暂缓: set aside for now (not researched, not counted); move back to "new" to restore
    "closed",         # 结案: not a fit, unsubscribed, no reply after follow-ups...
)

REPLY_INTENTS = (
    "interested", "meeting_agreed", "timing", "price", "wrong_person",
    "has_solution", "not_interested", "unsubscribe", "auto_reply",
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS companies (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    slug            TEXT NOT NULL UNIQUE,
    name            TEXT NOT NULL,
    website         TEXT,
    industry        TEXT,
    location        TEXT,
    stage           TEXT DEFAULT 'new',
    fit             TEXT,              -- yes / no / unsure
    need            TEXT,              -- one-line need, based on evidence
    evidence        TEXT,              -- why we think so, with source URLs
    source          TEXT,              -- how we found it
    contact_name    TEXT,
    contact_role    TEXT,
    contact_email   TEXT,
    contact_source  TEXT,
    contact_attempts INTEGER NOT NULL DEFAULT 0,
    do_not_contact  INTEGER NOT NULL DEFAULT 0,
    last_intent     TEXT,
    close_reason    TEXT,
    next_action     TEXT,
    next_action_at  TEXT,              -- ISO-8601 with offset
    notes_path      TEXT,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS company_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id  INTEGER NOT NULL REFERENCES companies(id),
    ts          TEXT NOT NULL,
    kind        TEXT NOT NULL,         -- added / updated / stage / email_out / email_in / next_step / note
    detail      TEXT                   -- JSON
);
CREATE INDEX IF NOT EXISTS idx_company_events_company ON company_events(company_id, id);

CREATE TABLE IF NOT EXISTS emails (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id   INTEGER NOT NULL REFERENCES companies(id),
    direction    TEXT NOT NULL,        -- out / in
    kind         TEXT NOT NULL,        -- first / follow_up / reply (in: reply, bounce)
    from_addr    TEXT NOT NULL,
    to_addr      TEXT NOT NULL,
    subject      TEXT NOT NULL,
    body         TEXT NOT NULL,
    in_reply_to  INTEGER REFERENCES emails(id),
    status       TEXT NOT NULL,        -- out: sending, sent, failed, bounced / in: unread, handled
    intent       TEXT,                 -- in: the employee's classification
    created_at   TEXT NOT NULL,
    handled_at   TEXT
);
CREATE INDEX IF NOT EXISTS idx_emails_company ON emails(company_id, id);
CREATE INDEX IF NOT EXISTS idx_emails_status ON emails(direction, status);

-- Kanban cards the plugin created for a company, so a reply can cancel a follow-up.
CREATE TABLE IF NOT EXISTS company_tasks (
    card_id     TEXT PRIMARY KEY,
    company_id  INTEGER NOT NULL REFERENCES companies(id),
    kind        TEXT NOT NULL,         -- follow_up / next_step
    due_at      TEXT,
    status      TEXT NOT NULL DEFAULT 'open',   -- open / done / cancelled
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_company_tasks_company ON company_tasks(company_id, status);

-- Cards parked in kanban's 'scheduled' status until due_at; the plugin releases them.
CREATE TABLE IF NOT EXISTS scheduled_cards (
    card_id     TEXT PRIMARY KEY,
    due_at      TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'waiting',   -- waiting / released / cancelled
    note        TEXT,
    created_at  TEXT NOT NULL,
    released_at TEXT
);

-- Which Hermes session ran which card, so the workbench can open a card's full transcript.
CREATE TABLE IF NOT EXISTS card_sessions (
    session_id  TEXT PRIMARY KEY,
    card_id     TEXT NOT NULL,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_card_sessions_card ON card_sessions(card_id);
"""


def _migrate_stage_nullable(db: sqlite3.Connection) -> None:
    """v4 → v5: allow companies.stage to be NULL."""
    columns = db.execute("PRAGMA table_info(companies)").fetchall()
    stage = next((col for col in columns if col["name"] == "stage"), None)

    # Already allows NULL: nothing to rebuild.
    if stage is None or stage["notnull"] == 0:
        return

    # SQLite cannot directly remove a NOT NULL constraint.
    # Disable foreign keys before starting the transaction.
    db.execute("PRAGMA foreign_keys = OFF")
    db.execute("BEGIN IMMEDIATE")

    try:
        db.execute("""
            CREATE TABLE companies_new (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                slug             TEXT NOT NULL UNIQUE,
                name             TEXT NOT NULL,
                website          TEXT,
                industry         TEXT,
                location         TEXT,
                stage            TEXT DEFAULT 'new',
                fit              TEXT,
                need             TEXT,
                evidence         TEXT,
                source           TEXT,
                contact_name     TEXT,
                contact_role     TEXT,
                contact_email    TEXT,
                contact_source   TEXT,
                contact_attempts INTEGER NOT NULL DEFAULT 0,
                do_not_contact   INTEGER NOT NULL DEFAULT 0,
                last_intent      TEXT,
                close_reason     TEXT,
                next_action      TEXT,
                next_action_at  TEXT,
                notes_path       TEXT,
                created_at       TEXT NOT NULL,
                updated_at       TEXT NOT NULL
            )
        """)

        db.execute("""
            INSERT INTO companies_new
            SELECT * FROM companies
        """)

        db.execute("DROP TABLE companies")
        db.execute("ALTER TABLE companies_new RENAME TO companies")

        db.execute("COMMIT")

    except BaseException:
        db.execute("ROLLBACK")
        raise

    finally:
        db.execute("PRAGMA foreign_keys = ON")

def now_iso() -> str:
    """All Dealora timestamps are in the employee's time zone (clock.py), so they also compare correctly as text."""
    return ops_store._now()


def answer_subject(subject: str) -> str:
    """The subject of an answer to this email: one "Re:", as a mail client writes it."""
    subject = (subject or "").strip()
    return subject if subject.lower().startswith("re:") else f"Re: {subject}"


def parse_iso(value: str) -> datetime:
    """Parse ISO-8601; a value without an offset is read as the employee's local time."""
    dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TZ)
    return dt


_STAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?[+-]\d{2}:\d{2}")


def restamp(value: str) -> str:
    """One stored timestamp, written again in the zone the clock is on (same instant, same precision)."""
    moment = datetime.fromisoformat(value).astimezone(TZ)
    seconds = value[16:17] == ":"
    return moment.isoformat(timespec=("auto" if "." in value[19:20] else "seconds") if seconds else "minutes")


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not slug:  # names in Chinese only: a stable hash, the same in every process
        slug = "co-" + hashlib.sha1(name.strip().encode("utf-8")).hexdigest()[:10]
    return slug[:60]


def profile_home(profile: str | None = None) -> Path:
    """The employee's Hermes profile folder. Inside Hermes, $HERMES_HOME already is it. Elsewhere
    $HERMES_HOME (default ~/.hermes) is the installation's root and the profile is under profiles/."""
    env = os.environ.get("HERMES_HOME")
    root = Path(env).expanduser() if env else Path.home() / ".hermes"
    if profile is None:
        if env:
            return root
        profile = os.environ.get("HERMES_PROFILE") or "dora"
    if root.parent.name == "profiles" and root.name == profile:
        return root
    return root / "profiles" / profile


def default_db_path(profile: str | None = None) -> Path:
    """$DEALORA_DB, else the plugin data dir of the running profile ($HERMES_HOME),
    else the named profile's (default "dora")."""
    env = os.environ.get("DEALORA_DB")
    if env:
        return Path(env).expanduser()
    return profile_home(profile) / "plugin-data" / "dealora" / "dealora.db"


class Store(OpsMixin):
    def __init__(self, path: str | os.PathLike[str] | None = None):
        self.path = Path(path).expanduser() if path else default_db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript(_SCHEMA)
            # v1 → v2 is additive: new tables only, nothing existing is altered or dropped.
            db.executescript(OPS_SCHEMA)
            # v2 → v3 → v4 are additive too: a few columns on existing tables, one new table.
            ensure_columns(db)
            db.execute("CREATE INDEX IF NOT EXISTS idx_emails_message_id ON emails(message_id)")
            row = db.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
            version = int(row["value"]) if row else 1

            if version < 5:
                _migrate_stage_nullable(db)
            db.execute(
                "INSERT INTO meta(key, value) VALUES ('schema_version', ?)"
                " ON CONFLICT(key) DO UPDATE SET value = excluded.value WHERE CAST(meta.value AS INTEGER) < ?",
                (str(SCHEMA_VERSION), SCHEMA_VERSION),
            )

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=15000")
        try:
            yield db
        finally:
            db.close()

    # ---------- time zone ----------

    def set_zone(self, name: str | None) -> str:
        """Put this process's clock on the employee's time zone (empty: the computer's) and record it
        for the scripts. Records written in another zone are re-stamped into this
        one first, the same instants in the new zone's offset, so comparing them as text stays true.
        Returns the zone in use; an unknown name raises ValueError and changes nothing."""
        key = clock.use(name)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = db.execute("SELECT value FROM meta WHERE key = 'timezone'").fetchone()
                if row is None or row["value"] != key:
                    self._restamp_all(db)
                    db.execute("INSERT INTO meta(key, value) VALUES ('timezone', ?)"
                               " ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key,))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        return key

    def use_recorded_zone(self) -> str:
        """Put this process's clock on the zone the plugin recorded (the computer's if none yet)."""
        try:
            return clock.use(self.meta_get("timezone"))
        except ValueError:
            return clock.use(None)

    @staticmethod
    def _restamp_all(db: sqlite3.Connection) -> int:
        changed = 0
        tables = [r["name"] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'"
                                                " AND name NOT LIKE 'sqlite_%'")]
        for table in tables:
            columns = [r["name"] for r in db.execute(f'PRAGMA table_info("{table}")') if r["type"].upper() == "TEXT"]
            for column in columns:
                rows = db.execute(f'SELECT rowid AS rid, "{column}" AS v FROM "{table}" WHERE "{column}" LIKE \'____-__-__T%\'')
                for row in rows.fetchall():
                    if _STAMP.fullmatch(row["v"]):
                        again = restamp(row["v"])
                        if again != row["v"]:
                            db.execute(f'UPDATE "{table}" SET "{column}" = ? WHERE rowid = ?', (again, row["rid"]))
                            changed += 1
        return changed

    # ---------- companies ----------

    def add_company(self, name: str, **fields: Any) -> dict[str, Any]:
        """Add a company, or return the existing one with the same slug or website."""
        name = name.strip()
        if not name:
            raise ValueError("name is required")
        slug = fields.pop("slug", None) or slugify(name)
        website = (fields.get("website") or "").strip() or None
        with self.connect() as db:
            row = db.execute(
                "SELECT * FROM companies WHERE slug = ? OR (website IS NOT NULL AND website = ?)",
                (slug, website),
            ).fetchone()
            if row:
                return {**dict(row), "already_exists": True}
            ts = now_iso()
            cols = {k: v for k, v in fields.items() if k in _COMPANY_FIELDS}
            cols.update(name=name, slug=slug, created_at=ts, updated_at=ts)
            cols.setdefault("stage", "new")
            _check_stage(cols["stage"])
            keys = ", ".join(cols)
            marks = ", ".join("?" for _ in cols)
            cur = db.execute(f"INSERT INTO companies ({keys}) VALUES ({marks})", tuple(cols.values()))
            company_id = cur.lastrowid
            self._event(db, company_id, "added", {k: v for k, v in cols.items() if k not in ("created_at", "updated_at")})
            return dict(db.execute("SELECT * FROM companies WHERE id = ?", (company_id,)).fetchone())

    def update_company(self, ref: int | str, **fields: Any) -> dict[str, Any]:
        cols = {k: v for k, v in fields.items() if k in _COMPANY_FIELDS}
        for key in ("slug", "name", "contact_attempts", "do_not_contact"):
            if key in cols and cols[key] is None:
                raise ValueError(f"{key} cannot be cleared")
        if "stage" in cols:
            _check_stage(cols["stage"])
        with self.connect() as db:
            row = self._get(db, ref)
            if not row:
                raise KeyError(f"no company {ref!r}")
            if not cols:
                return dict(row)
            cols["updated_at"] = now_iso()
            assignments = ", ".join(f"{k} = ?" for k in cols)
            db.execute(f"UPDATE companies SET {assignments} WHERE id = ?", (*cols.values(), row["id"]))
            changed = {k: v for k, v in cols.items() if k != "updated_at" and row[k] != v}
            if "stage" in changed:
                self._event(db, row["id"], "stage", {"from": row["stage"], "to": changed["stage"]})
            # Letters held for a company that is closed or must not be contacted never go out, however it got there.
            if changed.get("stage") == "closed":
                ops_store.drop_drafts(db, row["id"], "公司已结案")
            elif changed.get("do_not_contact"):
                ops_store.drop_drafts(db, row["id"], "公司已标记为不再联系")
            if changed:
                self._event(db, row["id"], "updated", changed)
            return dict(self._get(db, row["id"]))

    def get_company(self, ref: int | str) -> dict[str, Any] | None:
        with self.connect() as db:
            row = self._get(db, ref)
            return dict(row) if row else None

    def list_companies(self, stage: str | None = None, query: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        sql = "SELECT * FROM companies"
        where: list[str] = []
        args: list[Any] = []
        if stage:
            where.append("stage = ?")
            args.append(stage)
        if query:
            where.append("(name LIKE ? OR industry LIKE ? OR need LIKE ? OR website LIKE ?)")
            args.extend([f"%{query}%"] * 4)
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY updated_at DESC LIMIT ?"
        args.append(limit)
        with self.connect() as db:
            return [dict(r) for r in db.execute(sql, args).fetchall()]

    def stage_counts(self) -> dict[str, int]:
        with self.connect() as db:
            rows = db.execute("SELECT stage, COUNT(*) AS n FROM companies WHERE stage IS NOT NULL GROUP BY stage").fetchall()
        counts = {s: 0 for s in STAGES}
        counts.update({r["stage"]: r["n"] for r in rows})
        return counts

    def company_events(self, ref: int | str, limit: int = 100) -> list[dict[str, Any]]:
        with self.connect() as db:
            row = self._get(db, ref)
            if not row:
                return []
            rows = db.execute(
                "SELECT * FROM company_events WHERE company_id = ? ORDER BY id DESC LIMIT ?",
                (row["id"], limit),
            ).fetchall()
        return [{**dict(r), "detail": json.loads(r["detail"]) if r["detail"] else None} for r in rows]

    def add_event(self, ref: int | str, kind: str, detail: dict[str, Any] | None = None) -> None:
        with self.connect() as db:
            row = self._get(db, ref)
            if row:
                self._event(db, row["id"], kind, detail)

    # ---------- emails ----------

    def send_email(self, company_ref: int | str, to_addr: str, subject: str, body: str,
                   from_addr: str, kind: str = "first", in_reply_to: int | None = None, *,
                   status: str = "sent", message_id: str | None = None, refs: list[str] | None = None,
                   from_name: str | None = None, to_name: str | None = None, sent_by: str = "dora",
                   check_duplicates: bool = True, draft_id: int | None = None) -> dict[str, Any]:
        """Record an outbound email. The duplicate checks and the insert share one write
        transaction, so two senders racing (two sub-agents, a re-fed event) produce one email:
        a company gets one first email, and an inbound email gets one reply. An email that
        failed to go out does not count: it may be sent again."""
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                company = self._get(db, company_ref)
                if not company:
                    raise KeyError(f"no company {company_ref!r}")
                if company["do_not_contact"] and sent_by != "owner":
                    raise PermissionError(f"{company['name']} asked not to be contacted")
                if check_duplicates and kind == "first":
                    sent = db.execute("SELECT id, created_at FROM emails WHERE company_id = ? AND direction = 'out'"
                                      " AND status NOT IN ('failed', 'bounced') ORDER BY id LIMIT 1",
                                      (company["id"],)).fetchone()
                    if sent:
                        raise DuplicateEmail(f"{company['name']} already got a first email (#{sent['id']},"
                                             f" {sent['created_at']}); use kind=follow_up or reply")
                if check_duplicates and kind == "reply" and in_reply_to is not None:
                    sent = db.execute("SELECT id, created_at FROM emails WHERE direction = 'out' AND in_reply_to = ?"
                                      " AND status != 'failed' ORDER BY id LIMIT 1", (in_reply_to,)).fetchone()
                    if sent:
                        raise DuplicateEmail(f"email #{in_reply_to} was already answered (#{sent['id']},"
                                             f" {sent['created_at']})")
                ts = now_iso()
                cur = db.execute(
                    "INSERT INTO emails (company_id, direction, kind, from_addr, to_addr, subject, body,"
                    " in_reply_to, status, created_at, message_id, refs, from_name, to_name, sent_by)"
                    " VALUES (?, 'out', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (company["id"], kind, from_addr, to_addr, subject, body, in_reply_to, status, ts,
                     message_id, json.dumps(refs) if refs else None, from_name, to_name, sent_by),
                )
                email_id = cur.lastrowid
                if draft_id is not None:
                    # Link the claim before SMTP so even an early Sent copy can settle it.
                    linked = db.execute(
                        "UPDATE email_drafts SET email_id = ? WHERE id = ? AND company_id = ? AND kind = ?"
                        " AND status = 'sending' AND email_id IS NULL"
                        " AND (uses_contact = 0 OR to_addr = ?)",
                        (email_id, draft_id, company["id"], kind, (company["contact_email"] or "").strip()))
                    if not linked.rowcount:
                        raise PermissionError("草稿或联系人已改变，请核对收件地址后再发。")
                self._event(db, company["id"], "email_out", {"email_id": email_id, "kind": kind, "subject": subject,
                                                             **({"by": "owner"} if sent_by == "owner" else {})})
                row = dict(db.execute("SELECT * FROM emails WHERE id = ?", (email_id,)).fetchone())
                db.execute("COMMIT")
                return row
            except Exception:
                db.execute("ROLLBACK")
                raise

    def receive_email(self, company_ref: int | str, from_addr: str, to_addr: str, subject: str,
                      body: str, in_reply_to: int | None = None, *, kind: str = "reply", status: str = "unread",
                      message_id: str | None = None, refs: list[str] | None = None, cc: list[str] | None = None,
                      from_name: str | None = None, reply_to: str | None = None, headers: str | None = None,
                      attachments: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        with self.connect() as db:
            company = self._get(db, company_ref)
            if not company:
                raise KeyError(f"no company {company_ref!r}")
            ts = now_iso()
            cur = db.execute(
                "INSERT INTO emails (company_id, direction, kind, from_addr, to_addr, subject, body, in_reply_to,"
                " status, created_at, handled_at, message_id, refs, cc, from_name, reply_to, headers, attachments)"
                " VALUES (?, 'in', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (company["id"], kind, from_addr, to_addr, subject, body, in_reply_to, status, ts,
                 ts if status == "handled" else None, message_id, json.dumps(refs) if refs else None,
                 json.dumps(cc) if cc else None, from_name, reply_to, headers,
                 json.dumps(attachments, ensure_ascii=False) if attachments else None),
            )
            email_id = cur.lastrowid
            self._event(db, company["id"], "email_in" if kind != "bounce" else "bounce",
                        {"email_id": email_id, "subject": subject})
            return dict(db.execute("SELECT * FROM emails WHERE id = ?", (email_id,)).fetchone())

    def email_set_status(self, email_id: int, status: str, error: str | None = None) -> bool:
        with self.connect() as db:
            # A Sent copy or bounce can arrive while SMTP is still waiting for its final reply.
            pending = " AND status = 'sending'" if status in ("sending", "sent", "failed") else ""
            changed = db.execute("UPDATE emails SET status = ?, error = ? WHERE id = ?" + pending,
                                 (status, error, email_id)).rowcount
            if status == "bounced":
                # A bounce also proves the message left the mailbox.
                db.execute("UPDATE email_drafts SET status = 'sent', updated_at = ?"
                           " WHERE email_id = ? AND status = 'sending'", (now_iso(), email_id))
            return bool(changed)

    def confirm_sent_copy(self, email_id: int, *, force: bool = False) -> bool:
        """True if SMTP had already given up (or *force* is set for a stale row) and mail sync
        must now schedule the follow-up."""
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT error FROM emails WHERE id = ? AND status = 'sending'", (email_id,)).fetchone()
            db.execute("UPDATE emails SET status = 'sent', error = NULL WHERE id = ? AND status = 'sending'",
                       (email_id,))
            db.execute("UPDATE email_drafts SET status = 'sent', updated_at = ?"
                       " WHERE email_id = ? AND status = 'sending'", (now_iso(), email_id))
            db.execute("COMMIT")
            return bool(row and (force or row["error"]))

    def stale_sending_emails(self, before_iso: str) -> list[dict[str, Any]]:
        """Outbound emails stuck in 'sending' since *before_iso*, oldest first."""
        with self.connect() as db:
            rows = db.execute(
                "SELECT * FROM emails WHERE direction = 'out' AND status = 'sending' AND created_at <= ?"
                " ORDER BY id",
                (before_iso,),
            ).fetchall()
            return [dict(r) for r in rows]

    def email_by_message_id(self, message_id: str) -> dict[str, Any] | None:
        if not message_id:
            return None
        with self.connect() as db:
            row = db.execute("SELECT * FROM emails WHERE message_id = ? ORDER BY id LIMIT 1", (message_id,)).fetchone()
            return dict(row) if row else None

    def last_email(self, company_id: int, direction: str | None = None, delivered: bool = True) -> dict[str, Any] | None:
        sql, args = "SELECT * FROM emails WHERE company_id = ?", [company_id]
        if direction:
            sql += " AND direction = ?"
            args.append(direction)
        if delivered:
            sql += " AND status != 'failed' AND kind != 'bounce'"
        with self.connect() as db:
            row = db.execute(sql + " ORDER BY id DESC LIMIT 1", args).fetchone()
            return dict(row) if row else None

    def company_by_address(self, address: str) -> dict[str, Any] | None:
        """The company this address belongs to: its contact, or someone she has written to there.
        Only companies she has emailed count: other mail in the owner's box is none of her business."""
        address = (address or "").strip().lower()
        if not address:
            return None
        with self.connect() as db:
            row = db.execute(
                "SELECT c.* FROM companies c JOIN emails e ON e.company_id = c.id AND e.direction = 'out'"
                " AND e.status != 'failed' WHERE lower(c.contact_email) = ? OR lower(e.to_addr) = ?"
                " ORDER BY e.id DESC LIMIT 1", (address, address)).fetchone()
            return dict(row) if row else None

    def company_by_domain(self, domain: str) -> dict[str, Any] | None:
        """The company whose own mail domain this is (a colleague of the contact writing back)."""
        domain = (domain or "").strip().lower()
        if not domain:
            return None
        with self.connect() as db:
            row = db.execute(
                "SELECT c.* FROM companies c JOIN emails e ON e.company_id = c.id AND e.direction = 'out'"
                " AND e.status != 'failed' WHERE lower(c.contact_email) LIKE ? OR lower(e.to_addr) LIKE ?"
                " OR lower(c.website) LIKE ? OR lower(c.website) LIKE ? ORDER BY e.id DESC LIMIT 1",
                (f"%@{domain}", f"%@{domain}", f"%://{domain}%", f"%.{domain}%")).fetchone()
            return dict(row) if row else None

    def first_emails_since(self, since_iso: str) -> int:
        with self.connect() as db:
            return db.execute(
                "SELECT COUNT(*) FROM emails WHERE direction = 'out' AND kind = 'first' AND sent_by != 'owner'"
                f" AND status IN {OUT_DELIVERED} AND created_at >= ?", (since_iso,)).fetchone()[0]

    def address_bounced(self, address: str) -> bool:
        with self.connect() as db:
            return db.execute("SELECT 1 FROM emails WHERE direction = 'out' AND status = 'bounced'"
                              " AND lower(to_addr) = ? LIMIT 1", ((address or "").strip().lower(),)).fetchone() is not None

    def mark_email_handled(self, email_id: int, intent: str | None = None) -> None:
        if intent and intent not in REPLY_INTENTS:
            raise ValueError(f"intent must be one of {', '.join(REPLY_INTENTS)}")
        with self.connect() as db:
            db.execute(
                "UPDATE emails SET status = 'handled', intent = COALESCE(?, intent), handled_at = ?"
                " WHERE id = ? AND direction = 'in'",
                (intent, now_iso(), email_id),
            )

    def inbox(self, unread_only: bool = True, limit: int = 50) -> list[dict[str, Any]]:
        sql = ("SELECT e.*, c.name AS company_name, c.slug AS company_slug FROM emails e"
               " JOIN companies c ON c.id = e.company_id WHERE e.direction = 'in'")
        if unread_only:
            sql += " AND e.status = 'unread'"
        sql += " ORDER BY e.id DESC LIMIT ?"
        with self.connect() as db:
            return [dict(r) for r in db.execute(sql, (limit,)).fetchall()]

    def thread(self, company_ref: int | str) -> list[dict[str, Any]]:
        with self.connect() as db:
            company = self._get(db, company_ref)
            if not company:
                return []
            rows = db.execute("SELECT * FROM emails WHERE company_id = ? ORDER BY id", (company["id"],)).fetchall()
        return [dict(r) for r in rows]

    def get_email(self, email_id: int) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM emails WHERE id = ?", (email_id,)).fetchone()
            return dict(row) if row else None

    def outbound_count(self, company_ref: int | str) -> int:
        with self.connect() as db:
            company = self._get(db, company_ref)
            if not company:
                return 0
            return db.execute(
                "SELECT COUNT(*) FROM emails WHERE company_id = ? AND direction = 'out' AND status != 'failed'",
                (company["id"],)
            ).fetchone()[0]





    # ---------- card sessions ----------


    def emails(self, limit: int = 100) -> list[dict[str, Any]]:
        with self.connect() as db:
            return [dict(r) for r in db.execute(
                "SELECT e.*, c.name AS company_name, c.slug AS company_slug FROM emails e"
                " JOIN companies c ON c.id = e.company_id ORDER BY e.id DESC LIMIT ?", (limit,)).fetchall()]

    def day_counts(self, since_iso: str, until_iso: str | None = None) -> dict[str, int]:
        """Activity counters from a timestamp up to another, or up to now (the workbench's "today")."""
        until_iso = until_iso or "9999"  # every stored timestamp sorts before it
        with self.connect() as db:
            q = lambda sql: db.execute(sql, (since_iso, until_iso)).fetchone()[0]  # noqa: E731
            return {
                "companies_found": q("SELECT COUNT(*) FROM companies WHERE created_at >= ? AND created_at < ?"),
                "researched": q("SELECT COUNT(DISTINCT company_id) FROM company_events WHERE ts >= ? AND ts < ?"
                                " AND kind = 'stage' AND json_extract(detail, '$.from') = 'new'"),
                "emails_first": q("SELECT COUNT(*) FROM emails WHERE created_at >= ? AND created_at < ?"
                                  " AND direction = 'out' AND kind = 'first' AND status != 'failed'"),
                "emails_follow_up": q("SELECT COUNT(*) FROM emails WHERE created_at >= ? AND created_at < ?"
                                      " AND direction = 'out' AND kind = 'follow_up' AND status != 'failed'"),
                "replies": q("SELECT COUNT(*) FROM emails WHERE created_at >= ? AND created_at < ? AND direction = 'in'"
                             " AND kind = 'reply'"),
                "demos": q("SELECT COUNT(DISTINCT company_id) FROM company_events WHERE ts >= ? AND ts < ?"
                           " AND kind = 'stage' AND json_extract(detail, '$.to') = 'demo_booked'"),
            }

    # ---------- internals ----------

    @staticmethod
    def _get(db: sqlite3.Connection, ref: int | str) -> sqlite3.Row | None:
        if isinstance(ref, int) or (isinstance(ref, str) and ref.isdigit()):
            return db.execute("SELECT * FROM companies WHERE id = ?", (int(ref),)).fetchone()
        ref = str(ref).strip()
        return db.execute(
            "SELECT * FROM companies WHERE slug = ? OR lower(name) = lower(?)", (slugify(ref), ref)
        ).fetchone()

    @staticmethod
    def _event(db: sqlite3.Connection, company_id: int, kind: str, detail: dict[str, Any] | None) -> None:
        db.execute(
            "INSERT INTO company_events (company_id, ts, kind, detail) VALUES (?, ?, ?, ?)",
            (company_id, now_iso(), kind, json.dumps(detail, ensure_ascii=False) if detail else None),
        )


_COMPANY_FIELDS = {
    "slug", "name", "website", "industry", "location", "stage", "fit", "need", "evidence",
    "source", "contact_name", "contact_role", "contact_email", "contact_source",
    "contact_attempts", "do_not_contact", "last_intent", "close_reason", "next_action",
    "next_action_at", "notes_path",
}


class DuplicateEmail(PermissionError):
    """This email was already sent: a second first email to a company, or a second reply to one inbound email."""


def _check_stage(stage: str | None) -> None:
    if stage is not None and stage not in STAGES:
        raise ValueError(f"stage must be one of {', '.join(STAGES)}")
