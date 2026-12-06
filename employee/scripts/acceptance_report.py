#!/usr/bin/env python3
"""The acceptance numbers for a run of the employee: the six criteria of the rework plan (section 7).

Reads the employee's business database and Hermes's session database; writes nothing.

    python3 employee/scripts/acceptance_report.py --since 2026-12-04T09:00
    python3 employee/scripts/acceptance_report.py --since 2026-12-04T09:00 --until 2026-12-04T21:00

Times are the employee's local time. Without --until the window ends now; without --since it is the last 12 hours.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "plugin"))

from dealora.core import DEFAULTS  # noqa: E402
from dealora.clock import TZ, label as zone_label  # noqa: E402
from dealora.store import Store, profile_home  # noqa: E402

REPLY_MINUTES = 10          # a prospect's reply is answered, or put to the boss, within this
RESTART_MINUTES = 5         # after a restart, waiting events are being fed again within this
IDLE_SLACK_MINUTES = 5      # the idle event is queued after the idle time, then has to be fed
USABLE_SHARE = 0.9          # sub-agents that hand back a usable result
RESEARCHED_TARGET = 10
KIND_NAMES = {"reply": "客户回信", "worker_problem": "子 agent 出问题", "agenda_due": "日程到点",
              "missing_next_step": "公司缺下一步", "prospects_low": "客户不够", "daily_review": "每日复盘",
              "idle": "空闲", "onboarding": "接手盘点", "steer_resume": "被老板打断后接着做",
              "boss_followup": "老板问题的跟进"}


def when(text: str | None) -> datetime | None:
    if not text:
        return None
    value = datetime.fromisoformat(text)
    return value if value.tzinfo else value.replace(tzinfo=TZ)


def clock(value: datetime | None) -> str:
    return value.astimezone(TZ).strftime("%m-%d %H:%M") if value else "—"


def span(seconds: float | None) -> str:
    if seconds is None:
        return "—"
    seconds = int(seconds)
    if seconds < 90:
        return f"{seconds} 秒"
    if seconds < 5400:
        return f"{seconds // 60} 分 {seconds % 60:02d} 秒"
    return f"{seconds // 3600} 小时 {seconds % 3600 // 60:02d} 分"


def read_only(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
    db.row_factory = sqlite3.Row
    return db


class Report:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self.verdicts: list[tuple[str, bool]] = []

    def head(self, number: int, title: str, passed: bool) -> None:
        self.verdicts.append((f"{number}. {title}", passed))
        self.lines += ["", f"{number}. {title}：{'通过' if passed else '未通过'}"]

    def add(self, text: str) -> None:
        self.lines.append("   " + text)


def rows(db: sqlite3.Connection, sql: str, *args) -> list[dict]:
    return [dict(r) for r in db.execute(sql, args)]


def always_working(out: Report, db: sqlite3.Connection, since: datetime, until: datetime, idle_minutes: float) -> None:
    turns = rows(db, "SELECT * FROM turns WHERE started_at >= ? AND started_at < ? ORDER BY started_at, id",
                 since.isoformat(timespec="seconds"), until.isoformat(timespec="seconds"))
    sessions = sorted({t["session_id"] for t in turns if t["session_id"]})
    gaps, edge = [], since
    for turn in turns:
        gaps.append(((when(turn["started_at"]) - edge).total_seconds(), edge, when(turn["started_at"])))
        edge = max(edge, when(turn["ended_at"]) or when(turn["started_at"]))
    gaps.append(((until - edge).total_seconds(), edge, until))
    longest_gap = max(gaps, key=lambda g: g[0])
    limit = (idle_minutes + IDLE_SLACK_MINUTES) * 60
    out.head(1, "一直在干活，始终是同一个主会话", bool(turns) and len(sessions) == 1 and longest_gap[0] <= limit)
    by_origin = {}
    for turn in turns:
        by_origin[turn["origin"]] = by_origin.get(turn["origin"], 0) + 1
    names = {"event": "系统事件", "boss": "老板的话", "worker_result": "子 agent 结果", "other": "其他"}
    out.add(f"对话 {len(turns)} 轮（" + "｜".join(f"{names.get(k, k)} {v}" for k, v in sorted(by_origin.items())) + "）"
            if turns else "这段时间里一轮对话都没有")
    ended = [t for t in turns if t["outcome"]]
    out.add("结果：" + "，".join(f"{label} {sum(1 for t in ended if t['outcome'] == key)}" for key, label in
                              (("completed", "完成"), ("failed", "失败"), ("interrupted", "被打断")))
            + (f"，还在进行 {len(turns) - len(ended)}" if len(turns) != len(ended) else ""))
    out.add(f"主会话 {len(sessions)} 个" + (f"（{sessions[0][:14]}…）" if len(sessions) == 1 else ""))
    out.add(f"最长的空档 {span(longest_gap[0])}（{clock(longest_gap[1])} → {clock(longest_gap[2])}）；"
            f"标准是不超过 {int(idle_minutes + IDLE_SLACK_MINUTES)} 分钟（空闲满 {int(idle_minutes)} 分钟才会喂空闲事件）")
    timed = [(when(t["ended_at"]) - when(t["started_at"]), t) for t in turns if t["ended_at"]]
    if timed:
        longest = max(timed, key=lambda item: item[0])
        over = sum(1 for length, _ in timed if length.total_seconds() > 300)
        out.add(f"最长的一轮 {span(longest[0].total_seconds())}（{clock(when(longest[1]['started_at']))} 开始，"
                f"{longest[1]['preview'] or longest[1]['origin']}）；超过 5 分钟的有 {over} 轮")


def replies(out: Report, db: sqlite3.Connection, since: datetime, until: datetime) -> None:
    arrived = rows(db, "SELECT e.*, c.name FROM emails e JOIN companies c ON c.id = e.company_id"
                       " WHERE e.direction = 'in' AND e.created_at >= ? AND e.created_at < ? ORDER BY e.created_at",
                   since.isoformat(timespec="seconds"), until.isoformat(timespec="seconds"))
    late, waiting, times = [], [], []
    for email in arrived:
        at = when(email["created_at"])
        answer = db.execute("SELECT MIN(created_at) FROM emails WHERE direction = 'out' AND in_reply_to = ?",
                            (email["id"],)).fetchone()[0]
        decision = db.execute("SELECT MIN(created_at) FROM decisions WHERE company_id = ? AND created_at >= ?",
                              (email["company_id"], email["created_at"])).fetchone()[0]
        marks = [m for m in (when(answer), when(decision), when(email["handled_at"])) if m]
        if not marks:
            (waiting if (until - at).total_seconds() <= REPLY_MINUTES * 60 else late).append((email, None))
            continue
        took = (min(marks) - at).total_seconds()
        times.append((took, email))
        if took > REPLY_MINUTES * 60:
            late.append((email, took))
    out.head(2, f"每封客户回信 {REPLY_MINUTES} 分钟内处理", not late)
    out.add(f"收到回信 {len(arrived)} 封；按时处理 {len(times) - sum(1 for _, took in late if took)}，"
            f"超时或没处理 {len(late)}" + (f"，刚到还在处理 {len(waiting)}" if waiting else ""))
    if times:
        slowest = max(times, key=lambda item: item[0])
        ordered = sorted(t for t, _ in times)
        out.add(f"等得最久的一封 {span(slowest[0])}（{slowest[1]['name']}，{clock(when(slowest[1]['created_at']))} 到）；"
                f"中位数 {span(ordered[len(ordered) // 2])}")
    for email, took in late:
        out.add(f"✗ #{email['id']} {email['name']}，{clock(when(email['created_at']))} 到，"
                + (f"{span(took)} 后才处理" if took else "到现在没处理"))
    events = rows(db, "SELECT created_at, started_at, finished_at FROM inbox WHERE kind = 'reply' AND status = 'done'"
                      " AND created_at >= ? AND created_at < ?",
                  since.isoformat(timespec="seconds"), until.isoformat(timespec="seconds"))
    queued = [(when(e["started_at"]) - when(e["created_at"])).total_seconds() for e in events if e["started_at"]]
    worked = [(when(e["finished_at"]) - when(e["started_at"])).total_seconds() for e in events
              if e["started_at"] and e["finished_at"]]
    if queued and worked:
        out.add(f"其中排队等她空下来最久 {span(max(queued))}，她处理一封最久 {span(max(worked))}")


def prospecting(out: Report, db: sqlite3.Connection, since: datetime, until: datetime) -> None:
    lo, hi = since.isoformat(timespec="seconds"), until.isoformat(timespec="seconds")
    added = db.execute("SELECT COUNT(DISTINCT company_id) FROM company_events WHERE kind = 'added' AND ts >= ? AND ts < ?",
                       (lo, hi)).fetchone()[0]
    researched: dict[int, str] = {}
    for event in rows(db, "SELECT company_id, ts, detail FROM company_events WHERE kind = 'stage' AND ts >= ? AND ts < ?"
                          " ORDER BY id", lo, hi):
        if json.loads(event["detail"] or "{}").get("to") == "researched":
            researched.setdefault(event["company_id"], event["ts"])
    unsent, in_hand = [], []
    for company_id, ts in researched.items():
        company = dict(db.execute("SELECT * FROM companies WHERE id = ?", (company_id,)).fetchone())
        sent = db.execute("SELECT COUNT(*) FROM emails WHERE company_id = ? AND direction = 'out'", (company_id,)).fetchone()[0]
        if sent or not (company["contact_email"] or "").strip() or company["do_not_contact"] or company["fit"] == "no" \
                or company["stage"] != "researched":
            continue
        (in_hand if (until - when(ts)).total_seconds() < 3600 else unsent).append((company, ts))
    first_emails = db.execute("SELECT COUNT(*) FROM emails WHERE direction = 'out' AND kind = 'first' AND created_at >= ?"
                              " AND created_at < ?", (lo, hi)).fetchone()[0]
    low = rows(db, "SELECT status, COUNT(*) n FROM inbox WHERE kind = 'prospects_low' AND created_at >= ? AND created_at < ?"
                   " GROUP BY status", lo, hi)
    orders = rows(db, "SELECT COALESCE(skill, '（没写技能）') skill, COUNT(*) n FROM work_orders WHERE created_at >= ?"
                      " AND created_at < ? GROUP BY 1 ORDER BY 2 DESC", lo, hi)
    out.head(3, "客户不够时自己去找和调研", len(researched) >= RESEARCHED_TARGET and not unsent)
    out.add(f"新入库 {added} 家；新调研完 {len(researched)} 家（标准至少 {RESEARCHED_TARGET} 家）；发出首封 {first_emails} 封")
    out.add("“客户不够”事件 " + (str(sum(r["n"] for r in low)) + " 条（" + "，".join(f"{r['status']} {r['n']}" for r in low) + "）"
                             if low else "0 条"))
    out.add("派出去的活：" + ("，".join(f"{o['skill']} {o['n']}" for o in orders) if orders else "没有"))
    for company, ts in unsent:
        out.add(f"✗ {company['name']}：{clock(when(ts))} 调研完，有联系邮箱，还没发首封")
    if in_hand:
        out.add(f"最后一小时内刚调研完、还没轮到发信的 {len(in_hand)} 家（不算未通过）")
    ready = db.execute("SELECT COUNT(*) FROM companies c WHERE c.stage = 'researched' AND c.do_not_contact = 0"
                       " AND COALESCE(c.contact_email, '') != '' AND NOT EXISTS (SELECT 1 FROM emails e"
                       " WHERE e.company_id = c.id AND e.direction = 'out')").fetchone()[0]
    pool = db.execute("SELECT COUNT(*) FROM companies WHERE stage = 'new'").fetchone()[0]
    out.add(f"结束时：可发首封 {ready} 家，待调研 {pool} 家")


def next_steps(out: Report, db: sqlite3.Connection, store: Store, since: datetime, until: datetime) -> None:
    lo, hi = since.isoformat(timespec="seconds"), until.isoformat(timespec="seconds")
    missing = store.companies_missing_next_step(grace_minutes=0)
    events = rows(db, "SELECT status, COUNT(*) n FROM inbox WHERE kind = 'missing_next_step' AND created_at >= ?"
                      " AND created_at < ? GROUP BY status", lo, hi)
    escalated = db.execute("SELECT COUNT(*) FROM decisions WHERE source = 'system' AND created_at >= ? AND created_at < ?",
                           (lo, hi)).fetchone()[0]
    active = db.execute("SELECT COUNT(*) FROM companies WHERE stage IN ('researched', 'needs_contact', 'emailed',"
                        " 'replied', 'demo_booked') AND do_not_contact = 0").fetchone()[0]
    out.head(4, "每家活跃公司都有下一步", not missing)
    out.add(f"现在活跃的公司 {active} 家，没有下一步的 {len(missing)} 家")
    for company in missing[:12]:
        out.add(f"✗ {company['name']}（{company['stage']}，最后一次变动 {clock(when(company['updated_at']))}）")
    out.add("过程中“公司缺下一步”事件 " + (str(sum(r["n"] for r in events)) + " 条（"
                                   + "，".join(f"{r['status']} {r['n']}" for r in events) + "）" if events else "0 条")
            + f"；提醒两次没解决、转成等老板决定的 {escalated} 条")


def sub_agents(out: Report, db: sqlite3.Connection, since: datetime, until: datetime) -> None:
    lo, hi = since.isoformat(timespec="seconds"), until.isoformat(timespec="seconds")
    orders = rows(db, "SELECT * FROM work_orders WHERE created_at >= ? AND created_at < ? ORDER BY created_at", lo, hi)
    count = {status: sum(1 for o in orders if o["status"] == status) for status in ("done", "partial", "failed", "lost", "running")}
    finished = len(orders) - count["running"]
    usable = count["done"] + count["partial"]
    share = usable / finished if finished else 1.0
    unattended = []
    for order in (o for o in orders if o["status"] in ("failed", "lost")):
        if order["company_id"]:
            again = db.execute("SELECT COUNT(*) FROM work_orders WHERE company_id = ? AND created_at > ?",
                               (order["company_id"], order["created_at"])).fetchone()[0]
            asked = db.execute("SELECT COUNT(*) FROM decisions WHERE company_id = ? AND created_at > ?",
                               (order["company_id"], order["created_at"])).fetchone()[0]
        else:
            again = db.execute("SELECT COUNT(*) FROM work_orders WHERE COALESCE(skill, '') = COALESCE(?, '') AND created_at > ?",
                               (order["skill"], order["created_at"])).fetchone()[0]
            asked = 0
        told = order["acknowledged"] or (order["problem_event"] and db.execute(
            "SELECT status FROM inbox WHERE id = ?", (order["problem_event"],)).fetchone()["status"] == "done")
        order["after"] = "重派了" if again else "记成等老板决定" if asked else "她知道，没有重派" if told else "她还不知道"
        if not told:
            unattended.append(order)
    out.head(5, "子 agent 至少 90% 交回可用的结果，失败的她都知道", share >= USABLE_SHARE and not unattended)
    out.add(f"派出 {len(orders)} 个：完成 {count['done']}，部分完成 {count['partial']}，失败 {count['failed']}，"
            f"重启中断 {count['lost']}，还在跑 {count['running']}；可用 {usable}/{finished}"
            + (f"（{share:.0%}）" if finished else ""))
    took = [o["duration_ms"] / 1000 for o in orders if o["duration_ms"]]
    if took:
        out.add(f"用时：最长 {span(max(took))}，中位数 {span(sorted(took)[len(took) // 2])}")
    for order in (o for o in orders if o["status"] in ("failed", "lost")):
        mark = "✗" if order in unattended else "·"
        out.add(f"{mark} {order['id']} {order['skill'] or ''} {order['goal'][:40]}：{order['status']}，{order['after']}")


def events_and_restarts(out: Report, db: sqlite3.Connection, since: datetime, until: datetime) -> None:
    lo, hi = since.isoformat(timespec="seconds"), until.isoformat(timespec="seconds")
    events = rows(db, "SELECT * FROM inbox WHERE created_at >= ? AND created_at < ? ORDER BY id", lo, hi)
    by_status: dict[str, int] = {}
    for event in events:
        by_status[event["status"]] = by_status.get(event["status"], 0) + 1
    failed = [e for e in events if e["status"] == "failed"]
    stuck = [e for e in events if e["status"] in ("pending", "delivered", "running")
             and (until - when(e["created_at"])).total_seconds() > 1800 and e["kind"] in ("reply", "boss_followup", "steer_resume")]
    retried = [e for e in events if e["attempts"] > 1]
    twice_first = rows(db, "SELECT c.name, COUNT(*) n FROM emails e JOIN companies c ON c.id = e.company_id"
                           " WHERE e.direction = 'out' AND e.kind = 'first' GROUP BY e.company_id HAVING n > 1")
    twice_reply = rows(db, "SELECT in_reply_to, COUNT(*) n FROM emails WHERE direction = 'out' AND in_reply_to IS NOT NULL"
                           " GROUP BY in_reply_to HAVING n > 1")
    starts = [when(s) for s in json.loads((db.execute("SELECT value FROM meta WHERE key = 'scheduler_starts'").fetchone()
                                           or ["[]"])[0] or "[]")]
    starts = [s for s in starts if since < s < until]
    slow = []
    restart_lines = []
    for start in starts:
        iso = start.isoformat(timespec="seconds")
        waiting = db.execute("SELECT COUNT(*) FROM inbox WHERE created_at <= ? AND status != 'cancelled'"
                             " AND (finished_at IS NULL OR finished_at > ?)", (iso, iso)).fetchone()[0]
        turn = db.execute("SELECT MIN(started_at) FROM turns WHERE started_at >= ?", (iso,)).fetchone()[0]
        took = (when(turn) - start).total_seconds() if turn else None
        if waiting and (took is None or took > RESTART_MINUTES * 60):
            slow.append(start)
        restart_lines.append(f"{clock(start)} 启动：当时有 {waiting} 条事件没处理完，"
                             + (f"{span(took)} 后开始下一轮" if took is not None else "之后没有新的一轮"))
    passed = not (failed or stuck or twice_first or twice_reply or slow)
    out.head(6, "事件不丢不重，重启后自己接上，老板插话正常", passed)
    out.add(f"事件 {len(events)} 条：" + "，".join(f"{k} {v}" for k, v in sorted(by_status.items()))
            + f"；重喂过的 {len(retried)} 条")
    kinds: dict[str, int] = {}
    for event in events:
        kinds[event["kind"]] = kinds.get(event["kind"], 0) + 1
    out.add("类型：" + "，".join(f"{KIND_NAMES.get(k, k)} {v}" for k, v in sorted(kinds.items(), key=lambda kv: -kv[1])))
    for event in failed:
        out.add(f"✗ 事件 #{event['id']} {event['title']} 失败：{event['note'] or ''}")
    for event in stuck:
        out.add(f"✗ 事件 #{event['id']} {event['title']} 从 {clock(when(event['created_at']))} 起一直没处理完（{event['status']}）")
    out.add(f"重复的首封 {len(twice_first)} 家；同一封来信回了两次的 {len(twice_reply)} 封")
    for row in twice_first:
        out.add(f"✗ {row['name']} 收到 {row['n']} 封首封")
    out.add(f"这段时间里后台启动 {len(starts)} 次" + ("" if starts else "（没有重启）"))
    for line in restart_lines:
        out.add(("✗ " if any(clock(s) in line for s in slow) else "· ") + line)
    boss_turns = rows(db, "SELECT * FROM turns WHERE origin = 'boss' AND started_at >= ? AND started_at < ? ORDER BY id", lo, hi)
    steered = db.execute("SELECT COUNT(*) FROM turns WHERE steered = 1 AND started_at >= ? AND started_at < ?",
                         (lo, hi)).fetchone()[0]
    questions = rows(db, "SELECT * FROM boss_questions WHERE created_at >= ? AND created_at < ? ORDER BY id", lo, hi)
    out.add(f"老板的话：单独成轮的 {len(boss_turns)} 条，她忙时插进去的 {steered} 轮；"
            f"说了“稍等”的问题 {len(questions)} 个，其中还没答的 {sum(1 for q in questions if q['status'] != 'answered')} 个")
    for turn in boss_turns:
        length = (when(turn["ended_at"]) - when(turn["started_at"])).total_seconds() if turn["ended_at"] else None
        out.add(f"· {clock(when(turn['started_at']))} “{(turn['preview'] or '')[:40]}” → {span(length)}，{turn['outcome'] or '进行中'}")
    for question in questions:
        out.add(f"· 稍后回答：“{question['question'][:40]}” → {question['status']}"
                + (f"（{clock(when(question['answered_at']))} 答）" if question["answered_at"] else ""))


def extras(out: Report, db: sqlite3.Connection, state: Path, data_dir: Path, since: datetime, until: datetime,
           usd_cny: float) -> None:
    out.lines += ["", "另外记录（不算通过条件）"]
    days = rows(db, "SELECT * FROM spend_days WHERE day >= ? AND day <= ? ORDER BY day",
                since.astimezone(TZ).date().isoformat(), until.astimezone(TZ).date().isoformat())
    for day in days:
        out.add(f"花费 {day['day']}：¥{(day['latest_usd'] - day['baseline_usd']) * usd_cny:.2f}"
                + (f"（{clock(when(day['capped_at']))} 到上限）" if day["capped_at"] else "")
                + "（按天算，不按报告的起止时间切）")
    main = (db.execute("SELECT value FROM meta WHERE key = 'main_session_id'").fetchone() or [None])[0]
    if state.exists():
        with read_only(state) as hermes:
            lo, hi = since.timestamp(), until.timestamp()
            compactions = hermes.execute("SELECT COUNT(*) FROM messages WHERE session_id = ? AND _compressed_summary = 1"
                                         " AND timestamp >= ? AND timestamp < ?", (main, lo, hi)).fetchone()[0]
            timeouts = hermes.execute("SELECT COUNT(*) FROM messages WHERE role = 'tool' AND timestamp >= ? AND timestamp < ?"
                                      " AND content LIKE '%timed out without user response%'", (lo, hi)).fetchone()[0]
            usage = hermes.execute("SELECT COUNT(*) n, COALESCE(SUM(estimated_cost_usd), 0) cost FROM sessions"
                                   " WHERE started_at >= ? AND started_at < ? AND parent_session_id IS NOT NULL",
                                   (lo, hi)).fetchone()
            size = hermes.execute("SELECT COUNT(*) FROM messages WHERE session_id = ? AND active = 1", (main,)).fetchone()[0]
        out.add(f"主会话压缩了约 {compactions} 次（按这段时间里写下的压缩摘要数），现在有 {size} 条生效消息")
        out.add(f"等人批准超时被拒的调用 {timeouts} 次")
        out.add(f"子 agent 会话 {usage['n']} 个，合计约 ¥{usage['cost'] * usd_cny:.2f}")
    else:
        out.add(f"没找到会话库 {state}，压缩次数和审批超时没法统计")
    blocked_file = data_dir / "blocked.jsonl"
    blocked = []
    if blocked_file.exists():
        for line in blocked_file.read_text(encoding="utf-8").splitlines():
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if since <= when(entry.get("at")) < until:
                blocked.append(entry)
    out.add(f"被系统拦下的调用 {len(blocked)} 次（碰数据库、密钥、Hermes 命令行的；被拒的派工；子 agent 用了 Dora 才能用的工具）")
    reasons: dict[str, int] = {}
    for entry in blocked:
        key = f"{'子 agent' if entry.get('child') else 'Dora'}｜{entry.get('tool')}｜{entry.get('reason')}"
        reasons[key] = reasons.get(key, 0) + 1
    for key, n in sorted(reasons.items(), key=lambda kv: -kv[1])[:15]:
        out.add(f"· {n} 次 {key}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--profile", default="dora")
    parser.add_argument("--since", help="start of the window, the employee's local time, e.g. 2026-12-04T09:00")
    parser.add_argument("--until", help="end of the window (default: now)")
    parser.add_argument("--business", type=Path, help="the employee's business database (default: the profile's)")
    parser.add_argument("--state", type=Path, help="Hermes's session database (default: the profile's state.db)")
    parser.add_argument("--idle-minutes", type=float, default=float(DEFAULTS["idle_minutes"]))
    parser.add_argument("--usd-cny", type=float, default=float(DEFAULTS["usd_cny"]))
    args = parser.parse_args()
    home = profile_home(args.profile)
    business = args.business or home / "plugin-data" / "dealora" / "dealora.db"
    state = args.state or home / "state.db"
    if not business.exists():
        print(f"not found: {business}", file=sys.stderr)
        return 1
    Store(business).use_recorded_zone()
    until = when(args.until) or datetime.now(TZ)
    since = when(args.since) or until - timedelta(hours=12)

    with read_only(business) as db:
        version = db.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
        if not version or int(version[0]) < 2:
            print("this database is still on the task-card layout: there is nothing to report on yet", file=sys.stderr)
            return 1
        out = Report()
        always_working(out, db, since, until, args.idle_minutes)
        replies(out, db, since, until)
        prospecting(out, db, since, until)
        next_steps(out, db, Store(business), since, until)
        sub_agents(out, db, since, until)
        events_and_restarts(out, db, since, until)
        extras(out, db, state, business.parent, since, until, args.usd_cny)

    hours = (until - since).total_seconds() / 3600
    passed = sum(1 for _, ok in out.verdicts if ok)
    print(f"Dora 验收报告：{clock(since)} → {clock(until)}（{zone_label()}，{hours:.1f} 小时）")
    print(f"六条标准通过 {passed} 条" + ("" if passed == 6 else "，未通过：" + "；".join(t for t, ok in out.verdicts if not ok)))
    print("\n".join(out.lines))
    return 0 if passed == 6 else 2


if __name__ == "__main__":
    raise SystemExit(main())
