"""The unified inbox: every trigger becomes an event here, and events are fed to the employee's
main session one at a time (scheduler.py does the feeding).

This module knows what kinds of event exist, how each reads to the employee, and what the
system does once she has handled one. It never talks to Hermes.
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime
from typing import Any

from .clock import TZ
from .store import Store

logger = logging.getLogger(__name__)

# kind → (priority, label shown in the event header). Lower number is fed first.
KINDS: dict[str, tuple[int, str]] = {
    "steer_resume":      (0, "接着做"),
    "boss_message":      (1, "老板的话"),
    "boss_followup":     (1, "回答老板"),
    "reply":             (10, "客户回信"),
    "worker_problem":    (20, "子 agent 出问题"),
    "bounce":            (25, "退信"),
    "mail_uncertain":    (25, "发信结果不确定"),
    "decision_due":      (30, "请示到期"),
    "owner_mail":        (35, "老板亲自写了信"),
    "agenda_due":        (40, "日程到点"),
    "missing_next_step": (45, "公司缺下一步"),
    "prospects_low":     (50, "客户不够"),
    "daily_review":      (60, "每日复盘"),
    "idle":              (90, "空闲"),
}
# Fed as soon as nothing of ours is in flight, even while she is busy (they queue behind her turn).
URGENT = ("steer_resume", "boss_message", "boss_followup", "reply")
ROUTINE = tuple(kind for kind in KINDS if kind not in URGENT)
# The only kinds still fed once the daily spend cap is reached.
AT_CAP = ("steer_resume", "boss_message", "boss_followup", "reply")
# Also fed at the cap, once she is idle: the day's review, one a day, so a day that hit the cap
# still ends with a daily report (it reads the records and plans; it hands out no work).
AT_CAP_WHEN_IDLE = ("daily_review",)

HEADER_NOTE = "系统送达，不是老板的话"
CHANNEL_NAMES = {"telegram": "Telegram", "whatsapp": "WhatsApp"}     # where the boss can write to her from
STEER_MARK = "[OUT-OF-BAND USER MESSAGE"       # how Hermes writes a boss interjection into the turn


def add(store: Store, kind: str, title: str, body: str, **kw: Any) -> dict[str, Any]:
    return store.inbox_add(kind, KINDS[kind][0], title, body, **kw)


def delivery_id(store: Store, event: dict[str, Any], attempt: int) -> str:
    """Stable per attempt: a crash between "delivered" and "recorded" re-sends the same id, which
    Hermes refuses to run twice. A new attempt gets a new id."""
    return hashlib.sha256(f"{store.instance_id()}:{event['id']}:{attempt}".encode()).hexdigest()[:32]


def render(event: dict[str, Any]) -> str:
    """The text the employee reads for this event. The boss's own words read as the boss's."""
    where = CHANNEL_NAMES.get(str((event.get("payload") or {}).get("channel") or ""), "")
    if event["kind"] == "boss_message":
        lines = [f"【老板在 {where} 上说】" if where else "【老板说】"]
    else:
        lines = [f"【事件 #{event['id']}｜{KINDS[event['kind']][1]}】（{HEADER_NOTE}）"]
    if event.get("attempts"):
        lines.append(f"（这条事件上次没处理完：{event.get('note') or '中途中断'}。先查清已经做到哪一步，再接着做，"
                     "做过的动作不要重复。）")
    lines.append(event["body"])
    if event["kind"] == "boss_message" and where:
        # The workbench shows what lies between the header and this line as the boss's words, so
        # a note for her goes into this line, never above it.
        count = int((event.get("payload") or {}).get("count") or 1)
        together = (f"上面是老板连着发的 {count} 条，按先后排；前后说法不一样时以最后一条为准，"
                    "拿不准就先问老板，不要两头都照办。") if count > 1 else ""
        lines.append(f"（你这一轮最后的回复会原样发到老板的 {where}。{together}）")
    return "\n".join(lines)


def _chat(event: dict[str, Any]) -> tuple[Any, str]:
    payload = event.get("payload") or {}
    return payload.get("channel"), str(payload.get("chat"))


def gather(store: Store, event: dict[str, Any]) -> dict[str, Any]:
    """The boss's later messages from the same chat that wait behind this one, folded into it.
    Whoever reads a chat reads what came in a row before acting; fed one by one, she would act on
    the first before seeing the next (a tapped option, then typed words that change it), and the
    boss would get an answer to each. The later events are cancelled; their keys still keep a
    message the phone sends twice out."""
    if event["kind"] != "boss_message":
        return event
    later = [e for e in reversed(store.inbox_list(status="pending", limit=200))
             if e["kind"] == "boss_message" and e["id"] > event["id"] and _chat(e) == _chat(event)]
    if not later:
        return event
    body = "\n\n".join([event["body"], *(e["body"] for e in later)])
    count = sum(int((e.get("payload") or {}).get("count") or 1) for e in [event, *later])
    payload = {**(event.get("payload") or {}), "count": count}
    store.inbox_set_body(event["id"], body, payload)
    for e in later:
        store.inbox_cancel(e["id"], f"和老板前面那条一起送给她了（事件 #{event['id']}）")
    return {**event, "body": body, "payload": payload}


def _when(value: str | None) -> str:
    if not value:
        return ""
    try:
        return datetime.fromisoformat(value).astimezone(TZ).strftime("%m-%d %H:%M")
    except ValueError:
        return value


# ---------- creating events ----------

def boss_message(store: Store, text: str, *, channel: str, chat: str, message_id: Any = None,
                 dedupe_key: str | None = None) -> dict[str, Any]:
    """The boss wrote to her from Telegram or WhatsApp: into her one conversation, in turn. Her answer
    goes back to the same chat when the turn ends (hooks.on_session_end). A shared dedupe_key
    lets one action arriving from different phones keep its first choice and reply destination."""
    text = text.strip()
    return add(store, "boss_message", " ".join(text.split())[:60] or "…", text,
               dedupe_key=dedupe_key or (f"{channel}:{chat}:{message_id}" if message_id not in (None, "") else None),
               payload={"channel": channel, "chat": str(chat), "message_id": message_id})


def reply_arrived(store: Store, email_id: int, auto: bool = False) -> dict[str, Any] | None:
    """A prospect's reply came in: stop chasing them and queue the reply for the employee. An
    automatic reply (out of office) is passed on too, but the chase goes on: nobody answered yet."""
    from .mail.message import new_text
    email = store.get_email(email_id)
    if not email or email["direction"] != "in":
        return None
    company = store.get_company(email["company_id"])
    cancelled = 0
    if not auto:
        cancelled = store.agenda_cancel_company(company["id"], kind="follow_up", reason="对方已回信")
        store.drafts_drop_company(company["id"], "对方已回信，这封跟进不用再发", kind="follow_up")
        if company["stage"] in (None, "emailed", "researched", "needs_contact", "new"):
            store.update_company(company["id"], stage="replied")
    sender = f"{email['from_name']} <{email['from_addr']}>" if email.get("from_name") else email["from_addr"]
    extra = []
    if email.get("reply_to") and email["reply_to"] != email["from_addr"]:
        extra.append(f"回信请寄到：{email['reply_to']}（对方指定的回复地址）")
    if email.get("cc"):
        extra.append(f"抄送：{', '.join(json.loads(email['cc']))}")
    if email.get("attachments"):
        names = [a.get("filename") for a in json.loads(email["attachments"])]
        extra.append(f"附件：{'、'.join(n for n in names if n)}（附件内容你看不到；需要的话请老板看）")
    body_text = new_text(email["body"])[:2000]
    if auto:
        guide = ("这是一封自动回复（比如休假、不在办公室），不算对方回复：跟进照常，不要回这封信。"
                 "里面如果说了别的联系人或回来的日期，记进这家公司的笔记，需要的话调整跟进时间；"
                 "处理完用 email_mark_handled 记意图 auto_reply（这家公司的阶段不变）。")
    else:
        guide = ("按 handle-reply 技能处理：先读完整往来（email_thread），判断对方的意图，决定怎么回。"
                 "处理完用 email_mark_handled 记下意图，并给这家公司留好下一步。")
    body = (f"「{company['name']}」{'发来一封自动回复' if auto else '回信了'}（邮件 #{email_id}，公司代号 {company['slug']}）。\n"
            f"发件人：{sender}\n主题：{email['subject']}\n" + "".join(f"{line}\n" for line in extra)
            + f"正文（引用的旧信已略去）：\n{body_text}\n\n" + guide
            + (f"\n（系统已取消这家公司 {cancelled} 条还没到点的跟进提醒。）" if cancelled else ""))
    return add(store, "reply", f"{company['name']} {'自动回复' if auto else '回信'}", body,
               dedupe_key=f"reply:{email_id}", company_id=company["id"], payload={"email_id": email_id})


def bounced(store: Store, company: dict[str, Any], email: dict[str, Any], address: str, reason: str) -> dict[str, Any]:
    """An email of hers came back undelivered: the address does not work. The company goes back to
    "needs a contact"; she finds another way in."""
    store.agenda_cancel_company(company["id"], kind="follow_up", reason=f"发给 {address} 的信被退回")
    fresh = store.get_company(company["id"])
    updates: dict[str, Any] = {"contact_attempts": int(fresh.get("contact_attempts") or 0) + 1}
    if (fresh.get("contact_email") or "").strip().lower() == address:
        updates["contact_email"] = ""
    if fresh["stage"] in (None, "new", "researched", "emailed"):
        updates["stage"] = "needs_contact"
    updates.update(next_action="找新的联系方式（上一个地址退信了）", next_action_at="")
    store.update_company(company["id"], **updates)
    store.add_event(company["id"], "note", {"bounced": address, "email_id": email["id"], "reason": reason})
    body = (f"发给「{company['name']}」的信被退回了（邮件 #{email['id']}，地址 {address}）。\n"
            f"退信原因：{reason}\n\n"
            "这个地址不能用了，以后不要再往这个地址发；系统已取消这家公司的跟进提醒"
            + ("，把它退回“待补联系方式”" if updates.get("stage") else "") + "。"
            "按 find-contact 技能找另一个联系方式（换一个人，或公司的公用邮箱），找到后再发；"
            "实在找不到就结案。给这家公司留好下一步。")
    return add(store, "bounce", f"{company['name']} 退信", body, dedupe_key=f"bounce:{email['id']}",
               company_id=company["id"], payload={"email_id": email["id"], "address": address})


def sent_confirmed(store: Store, email: dict[str, Any]) -> None:
    """A late confirmation must not restart a chase that a reply or a newer send superseded."""
    from .mail.message import stored_is_automatic
    from .tools import schedule_follow_up
    company = store.get_company(email["company_id"])
    earlier = []
    for item in store.thread(company["id"]):
        if item["kind"] == "bounce" or item["status"] == "failed":
            continue
        if item["id"] > email["id"] and (item["direction"] == "out" or not stored_is_automatic(item)):
            return
        if item["direction"] == "out" and item["id"] < email["id"]:
            earlier.append(item)
    schedule_follow_up(store, company, email, earlier)


def mail_uncertain(store: Store, company: dict[str, Any], email: dict[str, Any]) -> dict[str, Any]:
    """An email cut off mid-send was not found in Sent: keep the duplicate guard, tell her not to
    resend, and notify the owner once to check their Sent folder."""
    from . import core, messages, notifier
    body = (f"发给「{company['name']}」（收件人 {email['to_addr']}，主题「{email['subject']}」）的信"
            f"（邮件 #{email['id']}）在发送途中中断，未在已发送文件夹里找到副本，不确定对方有没有收到。\n\n"
            "不要重发这封信（以免对方收到两封）。系统已经通知老板去邮箱的“已发送”里确认；"
            "等老板告诉你结果后再决定下一步，先给这家公司留好备注或跟进安排。")
    event = add(store, "mail_uncertain", f"{company['name']} 发信结果不确定", body,
                dedupe_key=f"mail_uncertain:{email['id']}", company_id=company["id"],
                payload={"email_id": email["id"]})
    if not event.get("duplicate"):
        lang = str(core.setting("language") or "zh-hant")
        report = store.report_add(
            "notice",
            messages.text("mail_uncertain.title", lang, company=company["name"]),
            messages.text("mail_uncertain.body", lang, company=company["name"],
                          to=email["to_addr"], subject=email["subject"]),
            company_id=company["id"],
        )
        try:
            notifier.send(store, report)
        except Exception:
            logger.warning("dealora: could not notify the boss about uncertain email #%s", email["id"], exc_info=True)
    return event


def owner_mail(store: Store, company: dict[str, Any], email: dict[str, Any]) -> dict[str, Any]:
    """The owner wrote to a prospect from their own mail program. She did not send it, so she must
    know: not answer the same thing again, and keep the company's record and next step right."""
    from .mail.message import new_text
    cancelled = store.agenda_cancel_company(company["id"], kind="follow_up", reason="老板亲自写了信")
    body = (f"老板亲自给「{company['name']}」写了一封信（邮件 #{email['id']}，收件人 {email['to_addr']}）。\n"
            f"主题：{email['subject']}\n正文：\n{new_text(email['body'])[:1500]}\n\n"
            "以老板这封为准：同一件事不要再另写一封。读一遍往来（email_thread），更新这家公司的笔记，"
            "给它留好下一步（还要跟进的话，排一条日程）。"
            + (f"\n（系统已取消 {cancelled} 条还没到点的跟进提醒。）" if cancelled else ""))
    return add(store, "owner_mail", f"老板给 {company['name']} 写了信", body, dedupe_key=f"owner_mail:{email['id']}",
               company_id=company["id"], payload={"email_id": email["id"]})


def agenda_due(store: Store, items: list[dict[str, Any]]) -> dict[str, Any]:
    """Hand a batch of due reminders to the employee. She decides what to do with each."""
    ids = [item["id"] for item in items]
    rows = []
    for n, item in enumerate(items, 1):
        parts = [f"{n}. 日程 #{item['id']}：{item['title']}"]
        if item.get("company_name"):
            parts.append(f"公司 {item['company_name']}（{item['company_slug']}）")
        parts.append(f"原定 {_when(item['due_at'])}")
        if item.get("skill"):
            parts.append(f"建议技能 {item['skill']}")
        rows.append("｜".join(parts) + (f"\n   说明：{item['note']}" if item.get("note") else ""))
    body = (f"下面 {len(items)} 条日程到点了：\n" + "\n".join(rows) + "\n\n"
            "逐条决定：小事自己做；要花工夫的用 delegate_task 派出去（一次派一个）；现在不合适就用 "
            "agenda_reschedule 改期；没有意义了就用 agenda_cancel 取消。你没有改期或取消的，这一轮结束后系统会标记为已处理。")
    event = add(store, "agenda_due", f"{len(items)} 条日程到点", body,
                dedupe_key=f"agenda:{','.join(map(str, ids))}@{items[0]['due_at']}", payload={"agenda_ids": ids},
                company_id=items[0]["company_id"] if len(items) == 1 else None)
    store.agenda_mark_due(ids, event["id"])
    return event


def daily_review(store: Store, item: dict[str, Any], day: str) -> dict[str, Any]:
    body = (f"现在做 {day} 的每日复盘，按 daily-review 技能来：先用 worklog_get 读系统记下的今日工作日志，"
            "统计数字、总结经验、排好明天最重要的 3–5 件事（写成日程），把复盘写进笔记，最后给老板一段简短日报。")
    event = add(store, "daily_review", f"{day} 每日复盘", body, dedupe_key=f"review:{day}",
                payload={"agenda_ids": [item["id"]]})
    store.agenda_mark_due([item["id"]], event["id"])
    return event


def decision_due(store: Store, decision: dict[str, Any]) -> dict[str, Any]:
    """The deadline of a question to the boss passed without an answer."""
    about = f"（关于 {decision['company_name']}）" if decision.get("company_name") else ""
    default = (decision.get("default_action") or "").strip()
    body = (f"你在 {_when(decision['created_at'])} 向老板请示过「{decision['title']}」{about}，"
            f"期限 {_when(decision['deadline'])} 到了，老板还没有回答（请示编号 {decision['id']}）。\n"
            + (f"你当时写的到期做法是：「{default}」。现在就按它去办。\n" if default
               else "你当时没有写到期怎么办：现在自己判断最稳妥的做法去办。\n")
            + "办完以后：用 decision_resolve 把这条请示关掉，answer 写明“到期未答覆，已按预设做法处理”和你做了什么；"
              "再用 report_to_boss 发一条即时通报，让老板知道你替他定了什么、他想改还能怎么改。")
    return add(store, "decision_due", f"请示到期：{decision['title']}", body, dedupe_key=f"decision:{decision['id']}",
               company_id=decision.get("company_id"), payload={"decision_id": decision["id"]})


def missing_next_step(store: Store, companies: list[dict[str, Any]]) -> dict[str, Any]:
    from .worklog import STAGE_LABELS
    rows = [f"{n}. {c['name']}（{c['slug']}）｜{STAGE_LABELS.get(c['stage'], c['stage'])}｜上次动它 {_when(c['updated_at'])}"
            for n, c in enumerate(companies, 1)]
    body = ("下面这些在跟的公司现在没有任何下一步（没有日程、没有在跑的子 agent、没有等老板决定的事）：\n"
            + "\n".join(rows) + "\n\n逐家处理：用 agenda_add 留一条带时间的下一步，或者派子 agent 去做，"
            "或者确实不跟了就 company_update 结案并写明原因。")
    return add(store, "missing_next_step", f"{len(companies)} 家公司缺下一步", body,
               payload={"company_ids": [c["id"] for c in companies]})


def prospects_low(store: Store, ready: int, pool: int, low_water: int) -> dict[str, Any]:
    body = (f"可以发首封的公司只剩 {ready} 家，低于 {low_water} 家。待调研的还有 {pool} 家。\n"
            + ("先从待调研的里面挑几家派子 agent 去调研（research-company）和找联系人（find-contact）。"
               if pool else "待调研的也没有了：先派子 agent 去找新公司（find-companies），再调研。")
            + "一次派一个，最多 3 个同时跑。")
    return add(store, "prospects_low", "可发首封的公司不够了", body)


def idle(store: Store, minutes: int) -> dict[str, Any]:
    body = (f"已经 {minutes} 分钟没有待处理的事了。看一眼目标和客户池（company_list、agenda_list），"
            "判断现在有没有值得主动做的事：有就去做或派出去；没有就回复一句“无事”。")
    return add(store, "idle", "空闲", body)





def refreshed(store: Store, event: dict[str, Any], now_iso: str) -> dict[str, Any]:
    """The event as it should read when handed over. The take-stock event describes the current
    situation, and it can sit in the queue for days before the employee is switched on."""
    if event["kind"] != "onboarding":
        return event
    body = _onboarding_body(store, now_iso)
    store.inbox_set_body(event["id"], body)
    return {**event, "body": body}


def _onboarding_body(store: Store, now_iso: str) -> str:
    stages = store.stage_counts()
    with store.connect() as db:
        one = lambda sql, *a: db.execute(sql, a).fetchone()[0]  # noqa: E731
        migrated = one("SELECT COUNT(*) FROM agenda WHERE created_by = 'migration' AND status IN ('open', 'due')")
        overdue = one("SELECT COUNT(*) FROM agenda WHERE status IN ('open', 'due') AND due_at <= ?", now_iso)
        total = one("SELECT COUNT(*) FROM agenda WHERE status IN ('open', 'due')")
    pool = "、".join(f"{label} {stages[stage]}" for stage, label in (
        ("new", "待调研"), ("researched", "已调研"), ("needs_contact", "待补联系方式"), ("emailed", "已发信"),
        ("replied", "已回复"), ("demo_booked", "约到演示"), ("parked", "暂缓")) if stages.get(stage))
    return (
        "你的工作方式从现在起变了，先整体盘点一遍，再开始干活。\n\n"
        "变了什么：\n"
        "- 不再有任务卡和任务板。你只有这一条对话，系统把要处理的事一条一条送进来（带【事件】头的消息）。\n"
        "- 具体的活用 delegate_task 派给子 agent，一次派一个，最多 3 个同时在跑；结果会作为消息回来，由你定下一步。\n"
        "- 以后要做的事排进日程（agenda_add / agenda_reschedule / agenda_cancel / agenda_list），日程只有你能改。\n"
        "- 要老板拍板的事用 decision_ask 记下来，告诉老板一次，然后继续做别的。\n\n"
        "现在的情况：\n"
        f"- 客户库：{pool or '还是空的'}。\n"
        f"- 日程：{total} 条待办，其中 {overdue} 条已经过了时间"
        + (f"；有 {migrated} 条是从旧任务卡原样搬过来的。\n" if migrated else "。\n")
        + f"- 还没处理的客户回信：{len(store.inbox(unread_only=True))} 封。\n"
        f"- 等老板决定的事：{len(store.decision_list())} 条。\n\n"
        "要你做的：\n"
        "1. 用 agenda_list 把日程整体过一遍。已经没有意义的取消并写明原因；重复的只留一条；"
        "现在就能做的（调研、找联系方式、发信窗口开着时的写信）不用留在日程里往后排，盘点完就派出去，把 3 个空位用上；"
        "必须等到某个时间的才留在日程里，错开时间。过期的那些不会自己涌进来，等你盘点完才开始一条条提醒。\n"
        "2. 有没处理的回信，先处理回信。\n"
        "3. 看一眼等老板决定的事，还作数的在对话里再提醒老板一次，不作数的用 decision_resolve 关掉。\n"
        "4. 最后用三五句话告诉老板：现在手上有什么，接下来先做哪几件。"
    )


def worker_problem(store: Store, orders: list[dict[str, Any]], reason: str) -> dict[str, Any]:
    rows = [f"{n}. 派工单 {o['id']}：{o['goal'][:80]}" + (f"｜公司 {o['company_name']}" if o.get("company_name") else "")
            + f"｜派出于 {_when(o['created_at'])}" for n, o in enumerate(orders, 1)]
    body = (f"{reason}：\n" + "\n".join(rows) + "\n\n逐个决定：用 work_order_get 看它做到哪了；还需要就重新派，"
            "不需要了就说明原因；跑太久的可以用 delegate_task 的 list / stop 查看或停掉。")
    event = add(store, "worker_problem", f"{len(orders)} 个子 agent 需要你处理", body,
                payload={"work_order_ids": [o["id"] for o in orders]})
    for order in orders:
        store.work_order_update(order["id"], problem_event=event["id"])
    return event


def steer_resume(store: Store, turn: dict[str, Any], what: str) -> dict[str, Any]:
    body = (f"你刚才在处理「{what}」时，老板插了一句话，你回答之后这一轮就结束了。\n"
            "如果那件事还没做完，现在接着做完，做过的动作不要重复；如果已经做完了，回复一句“已做完”就行。")
    return add(store, "steer_resume", "被插话打断的事接着做", body, dedupe_key=f"resume:{turn['turn_id']}",
               payload={"turn_id": turn["turn_id"], "inbox_id": turn.get("inbox_id")})


def boss_followup(store: Store, question: dict[str, Any]) -> dict[str, Any]:
    body = (f"老板在 {_when(question['created_at'])} 问过你一件事，你当时说做完手头的事再回：\n"
            f"「{question['question']}」\n现在回答老板，需要查的先查清楚再答。"
            "如果刚才那一轮里已经完整答过了，回复一句“已答复”就行，不要重复一遍。")
    event = add(store, "boss_followup", "回答老板之前的问题", body, dedupe_key=f"boss:{question['id']}",
                payload={"question_id": question["id"]})
    store.boss_question_link(question["id"], event["id"])
    return event


# ---------- after the employee handled one ----------

def settle(store: Store, event_id: int, note: str | None = None) -> bool:
    """Mark the event handled and do what follows from that. Safe to call twice (the turn-end
    hook and the scheduler's reconciliation both may): only the first call acts."""
    event = store.inbox_get(event_id)
    if event is None or not store.inbox_mark_done(event_id, note):
        return False
    payload = event.get("payload") or {}
    if event["kind"] in ("agenda_due", "daily_review"):
        store.agenda_settle_event(event_id)
    elif event["kind"] == "boss_followup" and payload.get("question_id"):
        store.boss_question_answered(payload["question_id"])
    return True


def fail_attempt(store: Store, event_id: int, note: str) -> str:
    """This attempt did not finish: back to the queue, or failed for good after the last attempt.
    Reminders carried by an event that failed for good stay marked as handed over, which the
    next-step check no longer counts, so their companies resurface there."""
    status = store.inbox_requeue(event_id, note)
    if status == "failed":
        logger.warning("dealora: inbox event #%s failed for good: %s", event_id, note)
    return status
