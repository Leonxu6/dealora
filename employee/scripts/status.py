#!/usr/bin/env python3
"""How the employee is doing, for `dealora status`: today's work, spend, pipeline, heartbeat.

    status.py <profile home> [--cap-cny N] [--usd-cny R] [--json]

Reads the business database only; works whether or not the gateway is running.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "plugin"))

from dealora import scheduler  # noqa: E402
from dealora.clock import TZ  # noqa: E402
from dealora.store import Store  # noqa: E402

STAGES = ("new", "researched", "needs_contact", "emailed", "replied", "demo_booked", "parked", "closed")


def gather(home: Path, usd_cny: float) -> dict | None:
    db = home / "plugin-data" / "dealora" / "dealora.db"
    if not db.is_file():
        return None
    store = Store(db)
    zone = store.use_recorded_zone()
    now = datetime.now(TZ)
    start = datetime.combine(now.date(), time(0, 0), tzinfo=TZ).isoformat(timespec="seconds")
    spend = store.spend_day(now.date().isoformat()) or {}
    age = scheduler.heartbeat_age(store)
    return {
        "time": now.isoformat(timespec="minutes"), "zone": zone,
        "today": store.day_counts(start),
        "pipeline": {stage: count for stage, count in store.stage_counts().items() if count},
        "spent_cny": round(float(spend.get("spent_usd", 0.0)) * usd_cny, 2),
        "capped": bool(spend.get("capped_at")),
        "unread_replies": len(store.inbox(unread_only=True)),
        "open_decisions": len(store.decision_list()),
        "heartbeat_seconds_ago": None if age is None else round(age),
        "problems": problems(store),
    }


def problems(store: Store) -> list[str]:
    """What stops her from being fed: the scheduler's start-up check of the runtime it relies on
    (it feeds nothing while one fails), and a crashed turn it could not clear."""
    found = [f"the scheduler feeds her nothing: {p}" for p in (store.meta_get("scheduler_problems") or "").split("; ") if p]
    blocked = store.meta_get("lost_turns_note")
    return found + ([blocked] if blocked else [])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("home", type=Path)
    parser.add_argument("--cap-cny", type=float)
    parser.add_argument("--usd-cny", type=float, default=7.2)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--problems", action="store_true", help="print only what is broken, one per line")
    args = parser.parse_args(argv)
    data = gather(args.home.expanduser(), args.usd_cny)
    if args.problems:
        print("\n".join((data or {}).get("problems") or []))
        return 0
    if args.json:
        print(json.dumps(data, ensure_ascii=False))
        return 0
    if data is None:
        print("  no work recorded yet: the database appears the first time she runs")
        return 0
    t = data["today"]
    cap = f" of ¥{args.cap_cny:g}" if args.cap_cny else ""
    beat = data["heartbeat_seconds_ago"]
    print(f"  {data['time'][11:16]} on her clock ({data['zone']})")
    print(f"  today: {t['companies_found']} companies found, {t['researched']} researched, "
          f"{t['emails_first']} first emails, {t['emails_follow_up']} follow-ups, {t['replies']} replies, "
          f"{t['demos']} meetings booked")
    print(f"  spent today: ¥{data['spent_cny']:.2f}{cap}" + (" (cap reached: replies, the boss and the daily review only)"
                                                         if data["capped"] else ""))
    pipeline = ", ".join(f"{stage} {data['pipeline'][stage]}" for stage in STAGES if stage in data["pipeline"])
    print(f"  pipeline: {pipeline or 'empty'}")
    print(f"  waiting: {data['unread_replies']} unread replies, {data['open_decisions']} decisions for you")
    print("  scheduler: " + ("never ran" if beat is None else f"last tick {beat}s ago" if beat < 600
                             else f"silent for {beat // 60} min (is the gateway running?)"))
    for problem in data["problems"]:
        print(f"  problem: {problem}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
