"""What the employee is doing and what she did, written by code: no model, no cost.

- state_summary(): the few lines attached to every turn of the main session, so she never
  has to remember the time, what is running, or how the pool looks.
- render(): one day's work log as markdown, built from the tables. write() keeps the file
  current; the daily review reads it through the worklog_get tool.
"""

from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from . import clock, inbox
from .clock import TZ
from .store import Store

WEEKDAYS = "一二三四五六日"
STAGE_LABELS = {"new": "待调研", "researched": "已调研", "needs_contact": "待补联系方式", "emailed": "已发信",
                "replied": "已回复", "demo_booked": "约到演示", "parked": "暂缓", "closed": "结案"}
ORDER_STATUS = {"running": "在跑", "done": "完成", "partial": "部分完成", "failed": "失败", "lost": "中断丢失"}
EVENT_STATUS = {"pending": "待处理", "delivered": "已送达", "running": "处理中", "done": "完成", "failed": "失败",
                "cancelled": "取消"}
# send_window values that hold mail to working hours ("hk_business_hours" is the old name).
BUSINESS_HOURS = ("business_hours", "hk_business_hours")
ORIGINS = {"event": "系统事件", "boss": "老板的话", "worker_result": "子 agent 结果", "other": "其他"}


def _clock(value: str | None, with_date: bool = False) -> str:
    if not value:
        return "--:--"
    try:
        stamp = datetime.fromisoformat(value).astimezone(TZ)
    except ValueError:
        return value
    return stamp.strftime("%m-%d %H:%M" if with_date else "%H:%M")


def _minutes(start: str | None, end: str | None) -> int | None:
    if not start or not end:
        return None
    try:
        return max(0, round((datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds() / 60))
    except ValueError:
        return None


def _short(text: Any, limit: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


# ---------- the per-turn state summary ----------

def can_send_now(send_window: str, now: datetime) -> bool:
    """Whether mail may go out at this moment: always, or only on working days, 9:00–18:00 local time."""
    if send_window not in BUSINESS_HOURS:
        return True
    now = now.astimezone(TZ)
    return now.weekday() < 5 and 9 <= now.hour < 18


def state_summary(store: Store, now: datetime, spend: dict[str, Any], *, max_workers: int = 3,
                  low_water: int = 5, problems: str | None = None, desk: Path | None = None,
                  send_window: str = "always", language: str | None = None) -> str:
    now = now.astimezone(TZ)
    now_iso = now.isoformat(timespec="seconds")
    day_end = now.replace(hour=23, minute=59, second=59).isoformat(timespec="seconds")
    lines = [f"[系统状态 {now:%Y-%m-%d} 周{WEEKDAYS[now.weekday()]} {now:%H:%M} {clock.label()}]"]

    running = store.work_orders_running()
    workers = f"在跑的子 agent：{len(running)}/{max_workers}"
    if running:
        marks = "①②③④⑤⑥⑦⑧⑨"
        workers += " " + "".join(
            f"{marks[n] if n < len(marks) else '·'}{order['id']} {_short(order.get('title') or order['goal'], 18)}"
            f"（{_minutes(order['created_at'], now_iso) or 0} 分钟）" for n, order in enumerate(running))
    lines.append(workers)

    waiting = store.inbox_list(status="pending", limit=50)
    if waiting:
        replies = sum(1 for e in waiting if e["kind"] == "reply")
        lines.append(f"收件箱：后面还有 {len(waiting)} 条在等" + (f"（其中客户回信 {replies} 封）" if replies else "")
                     + "，这一轮只做手头这一件，做完就收尾")

    agenda = store.agenda_counts(now_iso, day_end)
    row = f"日程：已到点 {agenda['overdue'] + agenda['handed']}｜今天还有 {agenda['later_today']}"
    nxt = agenda["next"]
    if nxt:
        same_day = nxt["due_at"][:10] == now_iso[:10]
        row += (f"｜下一条 {_clock(nxt['due_at'], with_date=not same_day)} {_short(nxt['title'], 16)}"
                + (f"（{_short(nxt['company_name'], 12)}）" if nxt.get("company_name") else ""))
    lines.append(row)

    stages = store.stage_counts()
    ready = store.ready_to_email_count()
    lines.append(f"客户：可发首封 {ready}" + (f"（低于 {low_water}，要补）" if ready < low_water else "")
                 + f"｜待调研 {stages.get('new', 0)}｜等回复 {stages.get('emailed', 0)}"
                 + f"｜回信待处理 {len(store.inbox(unread_only=True))}")
    if send_window not in BUSINESS_HOURS:
        lines.append("发信窗口：随时可发")
    else:
        lines.append(f"发信窗口：{clock.label()}周一到周五 9:00–18:00，" + (
            "现在可发" if can_send_now(send_window, now) else "现在不能发（信可以先写好，排到窗口开了再发）"))
    lines.append(f"等老板决定：{len(store.decision_list())}｜还没答复老板的问题：{len(store.boss_questions_open())}")

    spent = f"今日花费：¥{spend.get('spent_cny', 0):.2f} / ¥{spend.get('cap_cny', 0):g}"
    if spend.get("capped"):
        spent += "（今日已到上限：只处理客户回信、老板的话和每日复盘，不能再派子 agent，明天 0 点恢复）"
    lines.append(spent)
    if desk:
        # The session's working directory is not the desk, so relative paths would land elsewhere.
        lines.append(f"工作目录：{desk}（文件都写在这里面，用完整路径）")
    if language:
        from .messages import BOSS_LANGUAGE, language as known
        lines.append(f"对老板用语：{BOSS_LANGUAGE[known(language)]}（对老板说的话、每一步的目的、工作标题、汇报、请示和"
                     "公司笔记都用它；给客户的邮件跟对方的语言走）")

    cutoff = (now - timedelta(hours=24)).isoformat(timespec="seconds")
    failed = [e for e in store.inbox_list(status="failed", limit=5) if (e.get("finished_at") or "") >= cutoff]
    if failed:
        lines.append("处理失败、系统不再重送的事件：" + "；".join(
            f"#{e['id']} {_short(e['title'], 16)}（{_short(e.get('note'), 20)}）" for e in failed[:3]))
    if problems:
        lines.append(f"系统故障：{_short(problems, 80)}")
    return "\n".join(lines)


# ---------- the day's work log ----------

def _rows(store: Store, sql: str, *args: Any) -> list[dict[str, Any]]:
    with store.connect() as db:
        return [dict(r) for r in db.execute(sql, args).fetchall()]


def _result_line(order: dict[str, Any]) -> str:
    result = order.get("result")
    if isinstance(result, str):
        try:
            result = json.loads(result)
        except ValueError:
            return _short(result, 120)
    if isinstance(result, dict):
        parts = [_short(result.get("did"), 100)]
        if result.get("next_step_suggestion"):
            parts.append("建议下一步：" + _short(result["next_step_suggestion"], 60))
        if result.get("needs_dora"):
            parts.append("需要她判断：" + _short(result["needs_dora"], 60))
        return "；".join(p for p in parts if p)
    return _short(order.get("note") or order.get("result_raw"), 120)


def render(store: Store, day: str | None = None, usd_cny: float = 7.2) -> str:
    """The work log of one day of the employee's calendar (default: today) as markdown."""
    day = day or datetime.now(TZ).strftime("%Y-%m-%d")
    start = datetime.combine(date.fromisoformat(day), time(0, 0), tzinfo=TZ)
    lo, hi = start.isoformat(timespec="seconds"), (start + timedelta(days=1)).isoformat(timespec="seconds")
    on_day = lambda column: f"{column} >= ? AND {column} < ?"  # noqa: E731

    events = _rows(store, f"SELECT * FROM inbox WHERE ({on_day('created_at')}) OR ({on_day('finished_at')})"
                          " ORDER BY id", lo, hi, lo, hi)
    turns = _rows(store, f"SELECT * FROM turns WHERE {on_day('started_at')} ORDER BY id", lo, hi)
    orders = _rows(store, "SELECT w.*, c.name AS company_name FROM work_orders w LEFT JOIN companies c"
                          f" ON c.id = w.company_id WHERE {on_day('w.created_at')} ORDER BY w.created_at", lo, hi)
    emails = _rows(store, "SELECT e.*, c.name AS company_name FROM emails e JOIN companies c ON c.id = e.company_id"
                          f" WHERE {on_day('e.created_at')} ORDER BY e.id", lo, hi)
    stages = _rows(store, "SELECT ev.ts, ev.detail, c.name FROM company_events ev JOIN companies c"
                          f" ON c.id = ev.company_id WHERE ev.kind = 'stage' AND {on_day('ev.ts')} ORDER BY ev.id", lo, hi)
    added = _rows(store, f"SELECT name, source, created_at FROM companies WHERE {on_day('created_at')} ORDER BY id", lo, hi)
    agenda = _rows(store, "SELECT a.*, c.name AS company_name FROM agenda a LEFT JOIN companies c ON c.id = a.company_id"
                          f" WHERE ({on_day('a.created_at')}) OR ({on_day('a.done_at')}) ORDER BY a.id", lo, hi, lo, hi)
    decisions = _rows(store, "SELECT d.*, c.name AS company_name FROM decisions d LEFT JOIN companies c"
                             f" ON c.id = d.company_id WHERE ({on_day('d.created_at')}) OR ({on_day('d.resolved_at')})"
                             " ORDER BY d.id", lo, hi, lo, hi)
    questions = _rows(store, f"SELECT * FROM boss_questions WHERE {on_day('created_at')} ORDER BY id", lo, hi)
    spend = store.spend_day(day)

    out = [f"# 工作日志 {day}", "",
           f"由系统根据记录自动生成，更新于 {datetime.now(TZ):%H:%M}（{clock.label()}）。", ""]

    sent = [e for e in emails if e["direction"] == "out"]
    got = [e for e in emails if e["direction"] == "in"]
    finished = [o for o in orders if o["status"] != "running"]
    out += ["## 概况", "",
            f"- 主会话 {len(turns)} 轮：" + "，".join(
                f"{ORIGINS.get(origin, origin)} {sum(1 for t in turns if t['origin'] == origin)}"
                for origin in ORIGINS if any(t["origin"] == origin for t in turns)) if turns else "- 主会话 0 轮",
            f"- 处理事件 {sum(1 for e in events if e['status'] == 'done')} 条，"
            f"还在队列里 {sum(1 for e in events if e['status'] in ('pending', 'delivered', 'running'))} 条，"
            f"失败 {sum(1 for e in events if e['status'] == 'failed')} 条",
            f"- 派出子 agent {len(orders)} 个：" + ("，".join(
                f"{label} {sum(1 for o in orders if o['status'] == status)}"
                for status, label in ORDER_STATUS.items() if any(o["status"] == status for o in orders)) or "无"),
            f"- 邮件：发出 {len(sent)} 封（首封 {sum(1 for e in sent if e['kind'] == 'first')}，"
            f"跟进 {sum(1 for e in sent if e['kind'] == 'follow_up')}，回复 {sum(1 for e in sent if e['kind'] == 'reply')}），"
            f"收到 {len(got)} 封",
            f"- 新增公司 {len(added)} 家，阶段变化 {len(stages)} 次",
            f"- 花费：¥{(spend['spent_usd'] * usd_cny if spend else 0):.2f}（估算）"
            + ("，当天到过上限" if spend and spend.get("capped_at") else ""), ""]

    out += ["## 处理的事件", ""]
    for e in events:
        took = _minutes(e.get("started_at"), e.get("finished_at"))
        out.append(f"- {_clock(e['created_at'])} #{e['id']} {inbox.KINDS.get(e['kind'], (0, e['kind']))[1]}"
                   f"「{_short(e['title'], 40)}」→ {EVENT_STATUS.get(e['status'], e['status'])}"
                   + (f"，用时 {took} 分钟" if took is not None and e["status"] == "done" else "")
                   + (f"，第 {e['attempts']} 次才成" if e["attempts"] > 1 and e["status"] == "done" else "")
                   + (f"（{_short(e['note'], 60)}）" if e.get("note") and e["status"] != "done" else ""))
    out += ([] if events else ["- 无"]) + [""]

    out += ["## 派给子 agent 的活", ""]
    for o in orders:
        took = round(o["duration_ms"] / 60000) if o.get("duration_ms") else _minutes(o["created_at"], o.get("finished_at"))
        out.append(f"- {_clock(o['created_at'])} {o['id']}"
                   + (f"｜{o['company_name']}" if o.get("company_name") else "")
                   + (f"｜{o['skill']}" if o.get("skill") else "")
                   + f"｜{_short(o['goal'], 60)} → {ORDER_STATUS.get(o['status'], o['status'])}"
                   + (f"，用时 {took} 分钟" if took is not None and o["status"] != "running" else ""))
        detail = _result_line(o) if o["status"] != "running" else ""
        if detail:
            out.append(f"  - {detail}")
    out += ([] if orders else ["- 无"]) + [""]

    out += ["## 邮件", ""]
    kinds = {"first": "首封", "follow_up": "跟进", "reply": "回复"}
    for e in emails:
        if e["direction"] == "out":
            out.append(f"- {_clock(e['created_at'])} 发出 #{e['id']}（{kinds.get(e['kind'], e['kind'])}）→ "
                       f"{e['company_name']}：{_short(e['subject'], 60)}")
        else:
            out.append(f"- {_clock(e['created_at'])} 收到 #{e['id']} ← {e['company_name']}：{_short(e['subject'], 60)}"
                       + (f"（意图 {e['intent']}，已处理）" if e["status"] == "handled" else "（还没处理）"))
    out += ([] if emails else ["- 无"]) + [""]

    out += ["## 客户库变化", ""]
    for c in added:
        out.append(f"- {_clock(c['created_at'])} 新增 {c['name']}" + (f"（来源：{_short(c['source'], 40)}）" if c.get("source") else ""))
    for s in stages:
        detail = json.loads(s["detail"]) if s["detail"] else {}
        out.append(f"- {_clock(s['ts'])} {s['name']}：{STAGE_LABELS.get(detail.get('from'), detail.get('from'))}"
                   f" → {STAGE_LABELS.get(detail.get('to'), detail.get('to'))}")
    out += ([] if added or stages else ["- 无"]) + [""]

    out += ["## 日程变动", ""]
    makers = {"dora": "她", "system": "系统", "migration": "迁移"}
    for a in agenda:
        who = a["company_name"] or "不关联公司"
        if lo <= a["created_at"] < hi:
            out.append(f"- {_clock(a['created_at'])} {makers.get(a['created_by'], a['created_by'])}新建 #{a['id']}"
                       f"「{_short(a['title'], 40)}」｜{who}｜定在 {_clock(a['due_at'], with_date=True)}")
        if a.get("done_at") and lo <= a["done_at"] < hi:
            out.append(f"- {_clock(a['done_at'])} #{a['id']}「{_short(a['title'], 40)}」｜{who} → "
                       + ("已处理" if a["status"] == "done" else "已取消"))
    out += ([] if agenda else ["- 无"]) + [""]

    out += ["## 等老板决定", ""]
    for d in decisions:
        state = {"pending": "还在等", "resolved": f"老板答复：{_short(d.get('answer'), 60)}", "cancelled": "已撤回"}
        out.append(f"- #{d['id']}「{_short(d['title'], 50)}」" + (f"｜{d['company_name']}" if d.get("company_name") else "")
                   + ("｜系统提出" if d["source"] == "system" else "") + f" → {state.get(d['status'], d['status'])}")
    out += ([] if decisions else ["- 无"]) + [""]

    if questions:
        out += ["## 老板问过、她说稍后再答的事", ""]
        for q in questions:
            out.append(f"- {_clock(q['created_at'])}「{_short(q['question'], 80)}」→ "
                       + ("已答复" if q["status"] == "answered" else "还没答复"))
        out.append("")

    problems = [f"- 事件 #{e['id']}「{_short(e['title'], 40)}」失败：{_short(e.get('note'), 80)}"
                for e in events if e["status"] == "failed"]
    problems += [f"- 事件 #{e['id']}「{_short(e['title'], 40)}」重试过 {e['attempts'] - 1} 次：{_short(e.get('note'), 60)}"
                 for e in events if e["status"] != "failed" and e["attempts"] > 1]
    problems += [f"- 子 agent {o['id']}（{_short(o['goal'], 40)}）{ORDER_STATUS[o['status']]}：{_short(o.get('note'), 80)}"
                 for o in finished if o["status"] in ("failed", "lost")]
    problems += [f"- {_clock(t['started_at'])} 开始的一轮没有正常结束（{t['outcome']}，{_short(t.get('exit_reason'), 40)}）"
                 for t in turns if t.get("outcome") in ("failed", "interrupted")]
    out += ["## 出过的问题", ""] + (problems or ["- 无"]) + [""]
    return "\n".join(out)


def write(store: Store, directory: Path, day: str | None = None, usd_cny: float = 7.2) -> Path:
    day = day or datetime.now(TZ).strftime("%Y-%m-%d")
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{day}.md"
    tmp = path.with_suffix(".md.tmp")
    tmp.write_text(render(store, day, usd_cny), encoding="utf-8")
    tmp.replace(path)
    return path
