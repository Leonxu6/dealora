#!/usr/bin/env python3
"""Set most of the not-yet-researched companies aside for a validation run, and bring them back after.

The validation checks that the employee goes looking for prospects when she runs short. With a
deep pool of companies waiting to be researched she never runs short, so all but a few are parked:
their stage becomes "parked" and their open reminders are cancelled. What was done is written to
a record file next to the database, and --restore undoes exactly that.

    python3 employee/scripts/park_prospects.py --dry-run     # show what would be parked
    python3 employee/scripts/park_prospects.py --keep 4      # park all but 4
    python3 employee/scripts/park_prospects.py --restore     # after the run: bring them back

Run it while the gateway is not serving the profile.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "plugin"))

from dealora.ops_store import HK  # noqa: E402
from dealora.store import Store  # noqa: E402

REASON = "公司暂缓（验证期间先放一放）"


def park(store: Store, record: Path, keep: int, dry_run: bool) -> int:
    if record.exists():
        print(f"already parked (record: {record}); run --restore first", file=sys.stderr)
        return 1
    pool = store.list_companies(stage="new", limit=1000)
    reminders = {c["id"]: store.agenda_list(company_id=c["id"]) for c in pool}
    # Keep the ones whose reminder comes up soonest: those are what she would have done next anyway.
    soonest = lambda c: min((r["due_at"] for r in reminders[c["id"]]), default="9999")  # noqa: E731
    pool.sort(key=lambda c: (soonest(c), c["id"]))
    kept, parked = pool[:keep], pool[keep:]
    print(f"waiting to be researched: {len(pool)}; keeping {len(kept)}, parking {len(parked)}")
    for c in kept:
        print(f"  keep  #{c['id']} {c['name']}")
    for c in parked:
        print(f"  park  #{c['id']} {c['name']} ({len(reminders[c['id']])} reminder(s))")
    if dry_run:
        print("dry run: nothing written")
        return 0
    done = {"at": datetime.now(HK).isoformat(timespec="seconds"), "companies": [], "reminders": []}
    for c in parked:
        for r in reminders[c["id"]]:
            store.agenda_cancel(r["id"], REASON)
            done["reminders"].append({k: r.get(k) for k in ("id", "title", "note", "company_id", "kind", "skill",
                                                           "due_at", "created_by", "source_card")})
        store.update_company(c["id"], stage="parked")
        done["companies"].append(c["id"])
    record.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"parked {len(done['companies'])} companies, cancelled {len(done['reminders'])} reminders; record: {record}")
    return 0


def restore(store: Store, record: Path, dry_run: bool) -> int:
    if not record.exists():
        print(f"nothing to restore (no record at {record})", file=sys.stderr)
        return 1
    done = json.loads(record.read_text(encoding="utf-8"))
    back = [cid for cid in done["companies"] if (store.get_company(cid) or {}).get("stage") == "parked"]
    print(f"parked on {done['at']}: {len(done['companies'])} companies, {len(done['reminders'])} reminders;"
          f" still parked: {len(back)}")
    if dry_run:
        print("dry run: nothing written")
        return 0
    for cid in back:
        store.update_company(cid, stage="new")
    start, added = datetime.now(HK) + timedelta(minutes=30), 0
    for r in done["reminders"]:
        if r["company_id"] not in back:
            continue                       # she picked this company up herself in the meantime
        due = start + timedelta(minutes=10 * added)      # spread out, not all at once
        store.agenda_add(r["title"], due.isoformat(timespec="seconds"), note=r["note"], company_id=r["company_id"],
                         kind=r["kind"], skill=r["skill"], created_by=r["created_by"] or "system")
        added += 1
    record.rename(record.with_suffix(".restored.json"))
    print(f"restored {len(back)} companies to 'new' and re-added {added} reminders")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--profile", default="dora")
    parser.add_argument("--business", type=Path, help="the employee's business database (default: the profile's)")
    parser.add_argument("--keep", type=int, default=4, help="how many not-yet-researched companies stay (default 4)")
    parser.add_argument("--restore", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    business = args.business or (Path.home() / ".hermes" / "profiles" / args.profile / "plugin-data" / "dealora"
                                 / "dealora.db")
    if not business.exists():
        print(f"not found: {business}", file=sys.stderr)
        return 1
    store = Store(business)
    record = business.with_name("parked-for-validation.json")
    return restore(store, record, args.dry_run) if args.restore else park(store, record, args.keep, args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
