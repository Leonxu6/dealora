#!/usr/bin/env python3
"""How the employee is doing, for `dealora status`: today's work, spend, pipeline, heartbeat.

    status.py <profile home> [--profile NAME] [--json] [--problems] [--lang zh-hant|zh|en]
    status.py <profile home> --pause | --resume        the boss's pause, as /pause and /resume on her phone

Reads the business database, and with --profile her settings (the currency and the daily cap)
through the runtime's command in HERMES; works whether or not the gateway is running. It speaks
the boss's language (employee/lines.py), unless --lang says otherwise (dealora doctor: English).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, time
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "plugin"))
sys.path.insert(0, str(REPO / "employee"))

import lines  # noqa: E402
from bindkit import NEUTRAL, Config, runtime_path  # noqa: E402
from dealora import pause, scheduler, spend  # noqa: E402
from dealora.clock import TZ  # noqa: E402
from dealora.core import DEFAULTS  # noqa: E402
from dealora.store import Store  # noqa: E402

STAGES = ("new", "researched", "needs_contact", "emailed", "replied", "demo_booked", "parked", "closed")


def settings_of(profile: str | None) -> dict[str, Any]:
    """Her plugin settings, read with the runtime's own command; {} (the defaults) without it."""
    hermes = os.environ.get("HERMES") or ""
    if not (hermes and profile):
        return {}
    try:
        return Config(hermes, profile).settings()
    except Exception:
        return {}


def gather(home: Path, settings: dict[str, Any] | None = None, lang: str = "en") -> dict | None:
    db = home / "plugin-data" / "dealora" / "dealora.db"
    if not db.is_file():
        return None
    store = Store(db)
    zone = store.use_recorded_zone()
    now = datetime.now(TZ)
    day = now.date().isoformat()
    start = datetime.combine(now.date(), time(0, 0), tzinfo=TZ).isoformat(timespec="seconds")
    settings = settings or {}

    def setting(key: str) -> Any:          # as the plugin reads them: the workbench's language first
        stored = store.setting_get(key) if key == "language" else None
        value = stored or settings.get(key)
        return DEFAULTS.get(key) if value is None else value

    row = store.spend_day(day) or {}
    today = spend.state(day, row, setting)
    age = scheduler.heartbeat_age(store)
    return {
        "time": now.isoformat(timespec="minutes"), "zone": zone,
        "today": store.day_counts(start),
        "pipeline": {stage: count for stage, count in store.stage_counts().items() if count},
        "spend": {key: today[key] for key in ("text", "currency", "spent", "cap", "tokens", "cap_tokens")},
        "capped": bool(row.get("capped_at")) or today["capped"],
        "unread_replies": len(store.inbox(unread_only=True)),
        "open_decisions": len(store.decision_list()),
        "heartbeat_seconds_ago": None if age is None else round(age),
        "mail_checked_at": store.meta_get("mail_checked_at") or None,
        "paused_at": pause.since(store),
        "problems": problems(store, lang),
    }


def problems(store: Store, lang: str = "en") -> list[str]:
    """What stops her: the scheduler's start-up check of the runtime it relies on (it feeds nothing
    while one fails), a crashed turn it could not clear, and a mailbox that stopped working."""
    found = [lines.line("problem_scheduler", lang, problem=p)
             for p in (store.meta_get("scheduler_problems") or "").split("; ") if p]
    blocked = store.meta_get("lost_turns_note")
    return found + ([blocked] if blocked else []) + mail_problems(store, lang)


def mail_problems(store: Store, lang: str = "en") -> list[str]:
    try:
        problem = json.loads(store.meta_get("mail_problem") or "null")
    except ValueError:
        problem = None
    if not problem:
        return []
    since = str(problem.get("since") or "")[:16].replace("T", " ")
    if problem.get("kind") == "auth":
        return [lines.line("problem_mail_password", lang, since=since)]
    return [lines.line("problem_mail_down", lang, since=since, detail=str(problem.get("detail", ""))[:120])]


def runtime_problems(home: Path, hermes: str = "") -> list[str]:
    """Check the runtime internals the plugin and setup rely on, in the runtime's own Python."""
    hermes = hermes or os.environ.get("HERMES") or ""
    if not hermes:
        return []
    try:
        printed = subprocess.run([hermes, "--print-runtime-command", "--module", "site"], cwd=NEUTRAL,
                                 capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        command = json.loads(printed.stdout)
        python = str(command[0])
    except (OSError, ValueError, TypeError, IndexError, subprocess.SubprocessError) as exc:
        return [f"could not inspect the runtime's Python: {exc}"]
    folders = runtime_path(hermes)
    if not folders:
        return ["could not read the runtime's import path"]
    env = dict(os.environ, DEALORA_RUNTIME_PATH=json.dumps(folders), PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    env.pop("PYTHONHOME", None)
    env.pop("PYTHONPATH", None)
    try:
        done = subprocess.run([python, str(REPO / "plugin" / "dealora" / "hermes_bridge.py"), "--doctor", str(home)],
                              cwd=NEUTRAL, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=60, env=env)
    except (OSError, subprocess.SubprocessError) as exc:
        return [f"could not check the runtime's interfaces: {exc}"]
    if done.returncode not in (0, 1):
        lines_out = (done.stderr or done.stdout or f"exit {done.returncode}").strip().splitlines()
        return [f"could not check the runtime's interfaces: {lines_out[-1] if lines_out else done.returncode}"]
    found = [line.strip() for line in (done.stdout or "").splitlines() if line.strip()]
    db = home / "plugin-data" / "dealora" / "dealora.db"
    recorded: set[str] = set()
    if db.is_file():
        recorded = {p for p in (Store(db).meta_get("scheduler_problems") or "").split("; ") if p}
    return [p for p in found if p not in recorded]


def toggle(home: Path, on: bool, lang: str) -> int:
    """The boss's pause from the terminal. The scheduler reads it from the database every tick."""
    db = home / "plugin-data" / "dealora" / "dealora.db"
    if not db.is_file():
        print(lines.line("pause_nothing", lang))
        return 1
    store = Store(db)
    store.use_recorded_zone()
    if on:
        done = pause.pause(store, datetime.now(TZ).isoformat(timespec="seconds"))
        print(lines.line("paused" if done else "already_paused", lang))
    else:
        done = pause.resume(store)
        print(lines.line("resumed" if done else "not_paused", lang))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("home", type=Path)
    parser.add_argument("--profile", help="her profile, to read the currency and the cap from her settings")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--problems", action="store_true", help="print only what is broken, one per line")
    parser.add_argument("--check-runtime", action="store_true",
                        help="check the runtime internals Dealora relies on (for dealora doctor)")
    parser.add_argument("--pause", action="store_true", help="pause her: she answers the boss, sends nothing")
    parser.add_argument("--resume", action="store_true", help="let her carry on after a pause")
    parser.add_argument("--lang", choices=lines.LANGUAGES, help="this language, not the boss's")
    args = parser.parse_args(argv)
    home = args.home.expanduser()
    lang = args.lang or lines.boss_language(home)
    if args.check_runtime:
        found = runtime_problems(home)
        if found:
            print("\n".join(found))
        return 1 if found else 0
    if args.pause or args.resume:
        return toggle(home, args.pause, lang)
    data = gather(home, {} if args.problems else settings_of(args.profile), lang)
    if args.problems:
        print("\n".join((data or {}).get("problems") or []))
        return 0
    if args.json:
        print(json.dumps(data, ensure_ascii=False))
        return 0
    if data is None:
        print(lines.line("st_no_work", lang))
        return 0
    t, money = data["today"], data["spend"]
    spent = lines.line("st_spent", lang, money=money["text"])
    if money["cap_tokens"]:
        spent += lines.line("st_tokens", lang, used=money["tokens"] / 1e6, cap=money["cap_tokens"] / 1e6)
    beat = data["heartbeat_seconds_ago"]
    print(lines.line("st_clock", lang, time=data["time"][11:16], zone=data["zone"]))
    print(lines.line("st_today", lang, found=t["companies_found"], researched=t["researched"], first=t["emails_first"],
                     follow=t["emails_follow_up"], replies=t["replies"], meetings=t["demos"]))
    print(spent + (lines.line("st_capped", lang) if data["capped"] else ""))
    pipeline = ("、" if lang.startswith("zh") else ", ").join(
        f"{lines.stage(stage, lang)} {data['pipeline'][stage]}" for stage in STAGES if stage in data["pipeline"])
    print(lines.line("st_pipeline", lang, stages=pipeline or lines.line("st_pipeline_empty", lang)))
    print(lines.line("st_waiting", lang, replies=data["unread_replies"], decisions=data["open_decisions"]))
    if beat is None:
        print(lines.line("st_scheduler_never", lang))
    elif beat < 600:
        print(lines.line("st_scheduler_ok", lang, seconds=beat))
    else:
        print(lines.line("st_scheduler_silent", lang, minutes=beat // 60))
    checked = data["mail_checked_at"]
    print(lines.line("st_mailbox_read", lang, time=checked[11:16]) if checked else lines.line("st_mailbox_unread", lang))
    if data["paused_at"]:
        print(lines.line("st_paused", lang, since=pause.label(data["paused_at"])))
    for problem in data["problems"]:
        print(lines.line("st_problem", lang, problem=problem))
    return 0


if __name__ == "__main__":
    sys.exit(main())
