"""Everything this plugin uses from Hermes that is NOT part of the public plugin API.

Five touches, all read-only or message-sending, checked against Hermes v0.23.5 (see
docs/design-notes/backend-rework-plan.md §4.16 and §11). Re-check this one file, and re-run the probe
plugin, before every Hermes upgrade. (discard_lost_turns() below is not one of them: it runs
the public ``hermes sessions discard`` command.)

1. Bot Chat delivery (the door cron uses for ``--deliver bot-chat``): feeds a message into the
   employee's main session as its own turn. It creates the Bot Chat when missing, wakes it
   after a restart, refuses to run the same delivery id twice, and keeps a receipt.
2. ``session_admissions`` in the profile's state.db: the main session's queue, read-only.
3. ``sessions`` in the profile's state.db: cumulative estimated cost and the Bot Chat's id.
4. ``messages`` in the profile's state.db: what a sub-agent did, step by step, read-only
   (the workbench shows it as the process of a job).
5. ``hermes_time.get_timezone_name()``: the profile's ``timezone`` setting, which the plugin's
   clock follows (clock.py).

Hermes modules are imported inside functions, so the plugin package imports without Hermes.
"""

from __future__ import annotations

import logging
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

BOT_CHAT_TITLE = "Bot Chat"
DELIVERY_PREFIX = "bot:"           # request_id / platform_message_id of a Bot Chat delivery
DELEGATION_PREFIX = '["async_delegation"'
_NOT_READY = ("authority is not ready", "queue_full", "runtime_draining", "runtime_retired", "stale_epoch",
              "stale_generation", "storage_unavailable", "runtime_coordination_required", "session_busy", "not_found")


def is_gateway_process() -> bool:
    """True only for ``hermes gateway run``. Other commands (``gateway status``, ``chat``, ``cron``)
    load the plugin too and must not start the scheduler."""
    argv = sys.argv
    return any(arg == "gateway" and "run" in argv[i + 1:i + 3] for i, arg in enumerate(argv))


# ---------- 1. Bot Chat delivery ----------

def deliver(home: Path, text: str, delivery_id: str) -> dict[str, Any]:
    """Hand *text* to the main session. ``{"ok": True, "status", "session_id"}`` once admitted
    (again for a repeated id, without a second run); ``{"ok": False, "retry": bool, "error"}`` otherwise."""
    try:
        from tools.bot_live_delivery import deliver_to_live_owner, find_canonical_live_owner
        owner = find_canonical_live_owner(home)
        if owner is None:
            return {"ok": False, "retry": True, "error": "profile has no session store yet"}
        answer = deliver_to_live_owner(home, owner, text, delivery_id=delivery_id)
    except Exception as exc:  # the boundary to Hermes: report, never raise into the scheduler
        reason = str(getattr(exc, "reason", "") or exc)
        return {"ok": False, "retry": any(mark in reason for mark in _NOT_READY) or type(exc).__name__ == "PreDialError",
                "error": f"{type(exc).__name__}: {reason}"}
    if answer.get("refused"):
        return {"ok": False, "retry": False, "error": f"refused: {answer.get('reason') or answer.get('error')}"}
    return {"ok": True, "status": answer.get("status"), "session_id": answer.get("session_id") or ""}


def receipt(home: Path, delivery_id: str) -> dict[str, Any] | None:
    try:
        from tools.bot_live_delivery import read_delivery_result
        return read_delivery_result(home, delivery_id)
    except Exception:
        logger.debug("dealora: receipt read failed", exc_info=True)
        return None


# ---------- 2 and 3. read-only views of the profile's state.db ----------

def _state_db(home: Path) -> sqlite3.Connection:
    db = sqlite3.connect(f"file:{Path(home) / 'state.db'}?mode=ro", uri=True, timeout=5)
    db.row_factory = sqlite3.Row
    return db


def admission(home: Path, delivery_id: str) -> dict[str, Any] | None:
    """The queue entry of one delivery: status queued / started / terminal, and its outcome."""
    try:
        with closing(_state_db(home)) as db:
            row = db.execute("SELECT seq, status, outcome, target_session_id FROM session_admissions"
                             " WHERE request_id = ?", (DELIVERY_PREFIX + delivery_id,)).fetchone()
            return dict(row) if row else None
    except sqlite3.Error:
        logger.debug("dealora: admissions read failed", exc_info=True)
        return None


def open_admissions(home: Path, session_id: str) -> list[dict[str, Any]] | None:
    """What is queued or running in the session right now, oldest first. ``kind`` is ``event``
    (ours), ``worker_result``, ``person`` or ``other``. None when the ledger can't be read."""
    try:
        with closing(_state_db(home)) as db:
            rows = db.execute("SELECT seq, status, request_id, principal_id FROM session_admissions"
                              " WHERE target_session_id = ? AND status != 'terminal' ORDER BY seq", (session_id,)).fetchall()
    except sqlite3.Error:
        logger.debug("dealora: admissions read failed", exc_info=True)
        return None
    out = []
    for row in rows:
        request_id, principal = row["request_id"] or "", row["principal_id"] or ""
        kind = ("event" if request_id.startswith(DELIVERY_PREFIX)
                else "worker_result" if request_id.startswith(DELEGATION_PREFIX)
                else "other" if principal.startswith("automation:") else "person")
        out.append({"seq": row["seq"], "status": row["status"], "kind": kind,
                    "delivery_id": request_id[len(DELIVERY_PREFIX):] if kind == "event" else None})
    return out


def lost_turns(home: Path, session_id: str) -> list[dict[str, Any]] | None:
    """Turns that were running when the gateway died. Hermes fences each as ``unknown`` and holds
    the whole session behind it until it is acknowledged. None when the ledger can't be read."""
    try:
        with closing(_state_db(home)) as db:
            rows = db.execute("SELECT seq, admission_id, request_id FROM session_admissions"
                              " WHERE target_session_id = ? AND status = 'unknown' ORDER BY seq", (session_id,)).fetchall()
            return [dict(row) for row in rows]
    except sqlite3.Error:
        logger.debug("dealora: admissions read failed", exc_info=True)
        return None


def discard_lost_turns(home: Path, session_id: str, timeout: float = 60) -> dict[str, Any]:
    """Acknowledge the lost turns so the session runs again, with Hermes's own command
    (``hermes -p <profile> sessions discard <session> --yes``). The lost input is not replayed
    by Hermes; what was ours to redo comes back through the inbox."""
    home = Path(home)
    exe = shutil.which("hermes") or str(Path.home() / ".local" / "bin" / "hermes")
    command = [exe, *(["-p", home.name] if home.parent.name == "profiles" else []),
               "sessions", "discard", session_id, "--yes"]
    try:
        done = subprocess.run(command, cwd=tempfile.gettempdir(), capture_output=True, text=True, timeout=timeout,
                              stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    output = (done.stdout + done.stderr).strip()[-500:]
    return {"ok": done.returncode == 0, "output": output} if done.returncode == 0 else {"ok": False, "error": output}


def main_session_id(home: Path) -> str | None:
    try:
        with closing(_state_db(home)) as db:
            row = db.execute("SELECT id FROM sessions WHERE title = ? ORDER BY started_at DESC LIMIT 1",
                             (BOT_CHAT_TITLE,)).fetchone()
            return row["id"] if row else None
    except sqlite3.Error:
        return None


def current_main_session(home: Path, known: str | None) -> str | None:
    """The employee's conversation right now. ``known`` is the id we were last told (a delivery
    reports the session it landed in, which can be a later segment of the same conversation).
    It stays the answer unless that conversation was archived or is gone while another one holds
    the Bot Chat title: then the boss retired the old conversation and she works in the new one."""
    live = main_session_id(home)
    if not known:
        return live
    if not live or live == known:
        return known
    try:
        with closing(_state_db(home)) as db:
            row = db.execute("SELECT archived FROM sessions WHERE id = ?", (known,)).fetchone()
    except sqlite3.Error:
        return known
    return live if row is None or row["archived"] else known


def total_cost_usd(home: Path) -> float | None:
    """Estimated cost of every session of the profile so far: the main session and each sub-agent."""
    try:
        with closing(_state_db(home)) as db:
            return float(db.execute("SELECT COALESCE(SUM(estimated_cost_usd), 0) FROM sessions").fetchone()[0])
    except sqlite3.Error:
        logger.debug("dealora: cost read failed", exc_info=True)
        return None


def session_cost_usd(home: Path, session_id: str) -> float | None:
    try:
        with closing(_state_db(home)) as db:
            row = db.execute("SELECT estimated_cost_usd FROM sessions WHERE id = ?", (session_id,)).fetchone()
            return float(row[0] or 0) if row else None
    except sqlite3.Error:
        return None


def session_messages(home: Path, session_id: str, limit: int = 2000) -> list[dict[str, Any]] | None:
    """The stored messages of one session, oldest first: role, text, tool calls, tool result,
    reasoning, time (epoch seconds). None when the session store can't be read."""
    try:
        with closing(_state_db(home)) as db:
            rows = db.execute("SELECT role, content, tool_calls, tool_call_id, tool_name, reasoning, reasoning_content,"
                              " timestamp FROM messages WHERE session_id = ? ORDER BY id LIMIT ?",
                              (session_id, limit)).fetchall()
            return [dict(row) for row in rows]
    except sqlite3.Error:
        logger.debug("dealora: session messages read failed", exc_info=True)
        return None


def configured_timezone() -> str:
    """The profile's ``timezone`` setting as Hermes resolves it (HERMES_TIMEZONE, then config.yaml);
    "" when it is unset or Hermes is not there. Ask where Hermes knows the current profile: register()."""
    try:
        import hermes_time
        return str(hermes_time.get_timezone_name() or "")
    except Exception:
        return ""


def self_check(home: Path) -> list[str]:
    """Problems that would stop the scheduler from working, as plain sentences. Empty = fine."""
    problems: list[str] = []
    try:
        from tools import bot_live_delivery
        for name in ("deliver_to_live_owner", "find_canonical_live_owner", "read_delivery_result"):
            if not callable(getattr(bot_live_delivery, name, None)):
                problems.append(f"the runtime's Bot Chat delivery has no {name}")
    except Exception as exc:
        problems.append(f"the runtime's Bot Chat delivery module did not load: {exc}")
    try:
        import hermes_time
        if not callable(getattr(hermes_time, "get_timezone_name", None)):
            problems.append("the runtime's time zone module has no get_timezone_name")
    except Exception as exc:
        problems.append(f"the runtime's time zone module did not load: {exc}")
    state = Path(home) / "state.db"
    if state.exists():
        try:
            with closing(_state_db(home)) as db:
                for table, needed in (("session_admissions", {"request_id", "status", "outcome", "target_session_id",
                                                              "principal_id", "seq", "admission_id"}),
                                      ("sessions", {"id", "title", "estimated_cost_usd", "started_at"}),
                                      ("messages", {"session_id", "role", "content", "tool_calls", "tool_call_id",
                                                    "tool_name", "reasoning", "reasoning_content", "timestamp"})):
                    columns = {r["name"] for r in db.execute(f"PRAGMA table_info({table})")}
                    if needed - columns:
                        problems.append(f"the session database's {table} table has no {', '.join(sorted(needed - columns))}")
        except sqlite3.Error as exc:
            problems.append(f"the session database cannot be read: {exc}")
    return problems
