"""Everything this plugin uses from Hermes that is NOT part of the public plugin API.

Seven touches, all read-only or message-sending, checked against Hermes v0.23.5 (see
docs/design-notes/backend-rework-plan.md §4.16 and §11). Re-check this one file, and re-run the probe
plugin, before every Hermes upgrade. (discard_lost_turns() below is not one of them: it runs
the public ``hermes sessions discard`` command.)

1. Bot Chat delivery (the door cron uses for ``--deliver bot-chat``): feeds a message into the
   employee's main session as its own turn. It creates the Bot Chat when missing, wakes it
   after a restart, refuses to run the same delivery id twice, and keeps a receipt.
2. ``session_admissions`` in the profile's state.db: the main session's queue, read-only.
3. ``session_model_usage`` and ``sessions`` in the profile's state.db: the tokens of every model
   call per model, with the runtime's own cost estimate (what the spend is priced from; ``sessions``
   alone on a runtime without per-model records), a session's estimated cost, and the Bot Chat's id.
4. ``messages`` in the profile's state.db: what a sub-agent did, step by step, read-only
   (the workbench shows it as the process of a job).
5. ``hermes_time.get_timezone_name()``: the profile's ``timezone`` setting, which the plugin's
   clock follows (clock.py).
6. ``gateway.outbound.send.send_message_tool``: what ``hermes send`` calls, for her messages to the
   boss's WhatsApp (the runtime offers plugins no way to send). It hands the text to the WhatsApp
   bridge the gateway runs. After sending it tries to copy the text into the runtime's own
   conversation with that chat, which the boss's chat never has (the plugin takes their messages
   over), and logs a warning for that: the warning is filtered out, for that chat only.
7. ``gateway.whatsapp_identity.expand_whatsapp_aliases()``: the ids WhatsApp knows one person by
   (their number, a "LID"), as the runtime matches them, to know the boss when they write.

(``envfile.py`` also uses ``agent.secret_scope.load_env_file`` when available, with a standard-library
fallback; ``doctor_check`` verifies it alongside items 6 and 7 without stopping the scheduler.)

Hermes modules are imported inside functions, so the plugin package imports without Hermes.
"""

from __future__ import annotations

import json
import logging
import os
import re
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


def hermes_command() -> str:
    """The runtime's command: the one dealora started her with (HERMES, which `dealora start` and the
    service set; on Windows the runtime's own Python launcher is not on PATH), else `hermes` on PATH."""
    return (os.environ.get("HERMES") or shutil.which("hermes")
            or str(Path.home() / ".local" / "bin" / "hermes"))


def discard_lost_turns(home: Path, session_id: str, timeout: float = 60) -> dict[str, Any]:
    """Acknowledge the lost turns so the session runs again, with Hermes's own command
    (``hermes -p <profile> sessions discard <session> --yes``). The lost input is not replayed
    by Hermes; what was ours to redo comes back through the inbox."""
    home = Path(home)
    command = [hermes_command(), *(["-p", home.name] if home.parent.name == "profiles" else []),
               "sessions", "discard", session_id, "--yes"]
    try:
        done = subprocess.run(command, cwd=tempfile.gettempdir(), capture_output=True, text=True, timeout=timeout,
                              stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace")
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


_USAGE_COLUMNS = ("SELECT model, billing_provider, billing_base_url, SUM(input_tokens), SUM(output_tokens),"
                  " SUM(cache_read_tokens), SUM(cache_write_tokens), SUM(estimated_cost_usd) FROM {table}"
                  " GROUP BY model, billing_provider, billing_base_url")


def usage_rows(home: Path) -> list[dict[str, Any]] | None:
    """Every model call of the profile so far, totalled by model and provider: her own turns, each
    sub-agent, and the runtime's background calls (compressing the conversation, titles, reviews),
    which it records per model beside the sessions. The runtime's own cost estimate comes along
    (runtime_usd) for models the plugin has no price for. None when the store can't be read."""
    try:
        with closing(_state_db(home)) as db:
            try:
                found = db.execute(_USAGE_COLUMNS.format(table="session_model_usage")).fetchall()
            except sqlite3.OperationalError:      # a runtime without per-model records: sessions only
                found = db.execute(_USAGE_COLUMNS.format(table="sessions")).fetchall()
    except sqlite3.Error:
        logger.debug("dealora: usage read failed", exc_info=True)
        return None
    return [{"model": row[0] or "", "provider": row[1] or "", "base_url": row[2] or "", "input": int(row[3] or 0),
             "output": int(row[4] or 0), "cache_read": int(row[5] or 0), "cache_write": int(row[6] or 0),
             "runtime_usd": float(row[7] or 0.0)} for row in found]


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



# ---------- 6. her messages to the boss's WhatsApp ----------

class _NoMirrorWarning(logging.Filter):
    """Drops the runtime's "Mirror: no session found" warning for the chats the plugin sends to:
    the boss's chat has no conversation of the runtime's own, by design."""

    def __init__(self) -> None:
        super().__init__()
        self.chats: set[str] = set()

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args if isinstance(record.args, tuple) else ()
        return not (str(record.msg).startswith("Mirror: no session found") and len(args) >= 2
                    and args[0] == "whatsapp" and str(args[1]) in self.chats)


_no_mirror_warning = _NoMirrorWarning()


def send_whatsapp(chat: str, text: str) -> dict[str, Any]:
    """Send *text* to a WhatsApp chat (a number with its +): ``{"ok": True, "message_id"}``, or
    ``{"ok": False, "error"}``. It waits for the bridge: call it from a thread, never from the
    gateway's event loop."""
    try:
        from gateway.outbound.send import send_message_tool
        mirror = logging.getLogger("gateway.mirror")
        if _no_mirror_warning not in mirror.filters:
            mirror.addFilter(_no_mirror_warning)
        _no_mirror_warning.chats.add(chat)
        answer = json.loads(send_message_tool({"action": "send", "target": f"whatsapp:{chat}", "message": text}))
    except Exception as exc:  # the boundary to Hermes: report, never raise
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    if isinstance(answer, dict) and answer.get("success"):
        return {"ok": True, "message_id": str(answer.get("message_id") or "")}
    error = answer.get("error") if isinstance(answer, dict) else None
    return {"ok": False, "error": str(error or answer)[:300]}


# ---------- 7. who is who on WhatsApp ----------

def whatsapp_aliases(identifier: str) -> set[str]:
    """The bare ids (a number, a LID) one person has on WhatsApp, as the runtime matches them;
    just the bare id itself where the runtime cannot be asked."""
    try:
        from gateway.whatsapp_identity import expand_whatsapp_aliases
        return set(expand_whatsapp_aliases(identifier))
    except Exception:
        bare = re.sub(r"[:@].*$", "", identifier.strip()).lstrip("+")
        return {bare} if bare else set()

_STATE_TABLES: tuple[tuple[str, set[str]], ...] = (
    ("session_admissions", {"request_id", "status", "outcome", "target_session_id",
                            "principal_id", "seq", "admission_id"}),
    ("sessions", {"id", "title", "archived", "estimated_cost_usd", "started_at"}),
    ("session_model_usage", {"model", "billing_provider", "billing_base_url", "input_tokens", "output_tokens",
                             "cache_read_tokens", "cache_write_tokens", "estimated_cost_usd"}),
    ("messages", {"session_id", "role", "content", "tool_calls", "tool_call_id",
                  "tool_name", "reasoning", "reasoning_content", "timestamp"}),
)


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
                for table, needed in _STATE_TABLES:
                    columns = {r["name"] for r in db.execute(f"PRAGMA table_info({table})")}
                    if not columns:
                        problems.append(f"the session database has no {table} table")
                    elif needed - columns:
                        problems.append(f"the session database's {table} table has no {', '.join(sorted(needed - columns))}")
        except sqlite3.Error as exc:
            problems.append(f"the session database cannot be read: {exc}")
    return problems


def whatsapp_check() -> list[str]:
    """Runtime hooks used only for WhatsApp: broken, they belong in `dealora doctor` rather than
    stopping the scheduler."""
    problems: list[str] = []
    try:
        from gateway.outbound import send
        if not callable(getattr(send, "send_message_tool", None)):
            problems.append("the runtime's outbound sender has no send_message_tool")
    except Exception as exc:
        problems.append(f"the runtime's outbound sender module did not load: {exc}")
    try:
        from gateway import whatsapp_identity
        if not callable(getattr(whatsapp_identity, "expand_whatsapp_aliases", None)):
            problems.append("the runtime's WhatsApp identity module has no expand_whatsapp_aliases")
    except Exception as exc:
        problems.append(f"the runtime's WhatsApp identity module did not load: {exc}")
    return problems


def secret_scope_check() -> list[str]:
    """Runtime .env reader used by envfile.py (which has a standard-library fallback)."""
    try:
        from agent import secret_scope
        if not callable(getattr(secret_scope, "load_env_file", None)):
            return ["the runtime's secret_scope module has no load_env_file"]
    except Exception as exc:
        return [f"the runtime's secret_scope module did not load: {exc}"]
    return []


def doctor_check(home: Path | None = None) -> list[str]:
    """Every private runtime touch the plugin and setup rely on, for `dealora doctor`."""
    problems = self_check(Path(home)) if home is not None else []
    return problems + whatsapp_check() + secret_scope_check()


def _not_here(entry: str, here: Path) -> bool:
    try:
        return Path(entry or ".").resolve() != here
    except OSError:
        return True


def _main(argv: list[str] | None = None) -> int:
    import argparse
    here = Path(__file__).resolve().parent
    # Running this file as a script puts plugin/dealora on sys.path, where tools.py would shadow Hermes's tools/.
    sys.path[:] = [entry for entry in sys.path if _not_here(entry, here)]
    for folder in reversed(json.loads(os.environ.get("DEALORA_RUNTIME_PATH") or "[]")):
        if folder and folder not in sys.path:
            sys.path.insert(0, folder)
    parser = argparse.ArgumentParser(description="Check the runtime internals Dealora relies on.")
    parser.add_argument("--doctor", action="store_true", help="run all runtime checks for dealora doctor")
    parser.add_argument("home", nargs="?", help="profile home (checks state.db if present)")
    args = parser.parse_args(argv)
    home = Path(args.home).expanduser() if args.home else None
    found = doctor_check(home) if args.doctor else (self_check(home) if home else doctor_check(None))
    for item in found:
        print(item)
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(_main())
