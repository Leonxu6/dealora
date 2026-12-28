"""Tool handlers. Each takes (args, **kwargs) and returns a JSON string, errors included.

Messages the employee reads (errors, notes, next-step hints) are in Chinese, like the schemas.
"""

from __future__ import annotations

import json
import logging
import math
import re
from datetime import datetime, timedelta
from typing import Any

from . import clock, core, mailer, notifier, pause, schemas
from .core import json_out, store
from .ops_store import DraftConflict
from .store import DuplicateEmail
from .text import real_line_breaks, same_letter, same_subject

logger = logging.getLogger(__name__)

PAST_GRACE = timedelta(minutes=5)      # a reminder may be set this far in the past, no further
ORDER_STATUSES = ("running", "done", "partial", "failed", "lost")
DECISION_STATUSES = ("pending", "resolved", "cancelled")
_CLOSED_WORDS = {"done": "做完了", "cancelled": "取消了"}

NEXT_DECISION_ASKED = "已送到老板的工作台。对话里不用把内容再说一遍；继续做别的事，不要停下来等。到期没人回答，系统会提醒你按预设做法去办。"
NEXT_REPORTED = "已送到老板的工作台。对话里不用把内容再说一遍。"
NEXT_DECISION_RESOLVED = "已记下老板的决定。现在按这个决定去执行；关联的公司记得留好下一步。"
NEXT_ANSWER_LATER = "已记下。先把手头的事做完，这一轮结束后系统会提醒你回答老板。"


def _guard(fn):
    def wrapper(args: dict, **kwargs: Any) -> str:
        try:
            return fn(args or {}, **kwargs)
        except (KeyError, ValueError, PermissionError) as exc:
            return json_out(error=str(exc).strip("'\""))
        except Exception as exc:  # never crash the agent loop
            logger.exception("dealora tool %s failed", fn.__name__)
            return json_out(error=f"{type(exc).__name__}: {exc}")
    wrapper.__name__ = fn.__name__
    return wrapper


def _text(args: dict, key: str) -> str:
    return real_line_breaks(str(args.get(key) or "")).strip()


def _id(args: dict, key: str = "id") -> int:
    value = args.get(key)
    try:
        if value is None or isinstance(value, bool):
            raise ValueError
        if isinstance(value, float) and value.is_integer():
            return int(value)
        return int(str(value).strip().lstrip("#"))
    except ValueError:
        raise ValueError(f"{key} 要填编号（数字）") from None


def _company(ref: Any) -> dict[str, Any]:
    if ref in (None, ""):
        raise ValueError("company 必填：写公司的 id、代号或完整名称")
    company = store().get_company(ref)
    if not company:
        raise KeyError(f"客户库里没有 {ref!r} 这家公司；新公司先用 company_add 加进去")
    return company


def _optional_company(args: dict) -> dict[str, Any] | None:
    return _company(args["company"]) if args.get("company") not in (None, "") else None


def _brief(c: dict[str, Any]) -> dict[str, Any]:
    keys = ("id", "slug", "name", "website", "industry", "stage", "fit", "need", "contact_email",
            "do_not_contact", "last_intent", "next_action", "next_action_at", "close_reason", "updated_at")
    return {k: c.get(k) for k in keys}


def _notes_file(company: dict[str, Any]) -> str:
    """Where this company's research note lives: the path already on record, else its place on the desk.
    Given as an absolute path, because the session's working directory is not the desk."""
    return company.get("notes_path") or str(core.desk() / "companies" / f"{company['slug']}.md")


def _named(row: dict[str, Any]) -> dict[str, Any]:
    """Rows the store returns without the company join get the company's name and slug here."""
    if row.get("company_id") and "company_name" not in row:
        company = store().get_company(row["company_id"]) or {}
        return {**row, "company_name": company.get("name"), "company_slug": company.get("slug")}
    return row


# ---------------------------------------------------------------- companies

@_guard
def company_add(args: dict, **kwargs: Any) -> str:
    name = _text(args, "name")
    if not name:
        raise ValueError("name 必填：公司名称")
    fields = {k: real_line_breaks(args.get(k)) for k in ("website", "industry", "location", "need", "evidence", "source")
              if args.get(k)}
    record = store().add_company(name, **fields)
    return json_out(company=_brief(record), already_exists=bool(record.get("already_exists")),
                    notes_file=_notes_file(record))


@_guard
def company_update(args: dict, **kwargs: Any) -> str:
    company = _company(args.get("company"))
    fields = {k: v if k == "notes_path" else real_line_breaks(v)          # a path is not prose
              for k, v in args.items() if k != "company"}
    if "do_not_contact" in fields:
        # A missing or malformed flag must never turn an opt-out into permission to write.
        if not isinstance(fields["do_not_contact"], bool):
            raise ValueError("do_not_contact 只能填 true 或 false；不改请省略这个字段")
        fields["do_not_contact"] = int(fields["do_not_contact"])
    closing = fields.get("stage") == "closed"
    if fields.get("stage", company["stage"]) == "closed" and not fields.get("close_reason", company["close_reason"]):
        raise ValueError("结案必须写 close_reason：为什么不再跟这家公司")
    if closing and "next_action" not in fields and "next_action_at" not in fields:
        fields.update(next_action=None, next_action_at=None)
    s = store()
    record = s.update_company(company["id"], **fields)
    cancelled = 0
    if closing:
        cancelled = s.agenda_cancel_company(company["id"], reason="公司已结案")
    elif fields.get("do_not_contact"):
        cancelled = s.agenda_cancel_company(company["id"], kind="follow_up", reason="公司已标记为不再联系")
    if cancelled:
        record = s.get_company(company["id"]) or record
    return json_out(company=_brief(record), **({"agenda_cancelled": cancelled} if cancelled else {}))


@_guard
def company_get(args: dict, **kwargs: Any) -> str:
    company = _company(args.get("company"))
    s = store()
    return json_out(
        company=company,
        notes_file=_notes_file(company),
        history=s.company_events(company["id"], limit=20),
        emails=[{k: m[k] for k in ("id", "direction", "kind", "subject", "body", "created_at", "intent", "status")}
                for m in s.thread(company["id"])],
        drafts=[_draft_view(d) for d in s.drafts_waiting(company["id"])],     # letters waiting to go out as written
        agenda=[{k: a.get(k) for k in ("id", "title", "due_at", "kind", "skill", "note")}
                for a in s.agenda_list(company_id=company["id"])],
        work_orders=[{"id": o["id"], "goal": _short(o["goal"]), "status": o["status"], "created_at": o["created_at"]}
                     for o in s.work_order_list(company_id=company["id"], limit=5)],
    )


@_guard
def company_list(args: dict, **kwargs: Any) -> str:
    s = store()
    rows = s.list_companies(stage=args.get("stage"), query=args.get("query"), limit=int(args.get("limit") or 30))
    return json_out(counts=s.stage_counts(), companies=[_brief(r) for r in rows])


# ---------------------------------------------------------------- email (the owner's own mailbox)

_ADDRESS = re.compile(r"[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+")


def _send_window_problem() -> str | None:
    from . import worklog
    now = core.now()
    if worklog.can_send_now(core.setting("send_window"), now):
        return None
    return (f"现在是{clock.label()}周{'一二三四五六日'[now.weekday()]} {now:%H:%M}，不在工作时间（周一到周五 9:00–18:00）。"
            "请用 agenda_add 排一条下一个工作日 9:00 以后的日程，到点再发。")


def _duplicate_problem(s: Any, company: dict[str, Any], kind: str, in_reply_to: int | None) -> str:
    """DuplicateEmail in words the employee can act on, naming the email that already went out."""
    sent = [m for m in s.thread(company["id"]) if m["direction"] == "out" and m["status"] != "failed"]
    if kind == "reply":
        sent = [m for m in sent if m["in_reply_to"] == in_reply_to]
    which = f"（邮件 #{sent[0]['id']}）" if sent else ""
    if kind == "reply":
        by_owner = "，是老板亲自回的" if sent and sent[0].get("sent_by") == "owner" else ""
        return f"这封来信已经回复过了{which}{by_owner}，不要重复回复。确实还要补发一封，用 kind=follow_up。"
    return f"这家公司已经发过首封了{which}。要再联系请用 kind=follow_up，回对方的来信用 kind=reply。"


def workdays_later(start: datetime, days: int) -> datetime:
    """The same time of day, *days* working days (Monday to Friday) later."""
    due, added = start, 0
    while added < days:
        due += timedelta(days=1)
        if due.weekday() < 5:
            added += 1
    return due


_KIND_WORDS = {"first": "第一封信", "follow_up": "跟进信", "reply": "回信"}
_KINDS = tuple(_KIND_WORDS)


def _draft_view(draft: dict[str, Any]) -> dict[str, Any]:
    return {"id": draft["id"], "kind": draft["kind"], "to": draft["to_addr"], "subject": draft["subject"],
            "body": draft["body"], "written_at": draft["created_at"]}


def _in_flight(draft: dict[str, Any]) -> str:
    if draft["email_id"]:
        return f"草稿 #{draft['id']} 的发送结果还没确认。不要重发，请先核对邮箱的已发送记录。"
    return f"草稿 #{draft['id']} 正在由另一项工作发出，这封没有发，也不要再发。过一会儿用 company_get 看它发出没有。"


def _held_draft(s: Any, company: dict[str, Any], args: dict, kind: str | None) -> dict[str, Any] | None:
    """The held letter this email_send is about: the one named by draft=, else the company's held
    letter of this kind, if any. One that another sender has claimed is not sent twice."""
    if args.get("draft") in (None, ""):
        found = s.drafts_waiting(company["id"], kind, statuses=("waiting", "sending"))
        if found and found[0]["status"] == "sending":
            raise PermissionError(_in_flight(found[0]))
        return found[0] if found else None
    draft = s.draft_get(_id(args, "draft"))
    if not draft or draft["company_id"] != company["id"]:
        raise ValueError(f"{company['name']} 没有草稿 #{args['draft']}；用 company_get 看这家公司存着的草稿")
    if draft["status"] == "sending":
        raise PermissionError(_in_flight(draft))
    if draft["status"] != "waiting":
        how = f"已经发出了（邮件 #{draft['email_id']}）" if draft["status"] == "sent" else f"已作废（{draft.get('note') or ''}）"
        raise ValueError(f"草稿 #{draft['id']} {how}，不要再发。")
    if kind not in (None, "", draft["kind"]):
        raise ValueError(f"草稿 #{draft['id']} 是{_KIND_WORDS[draft['kind']]}，kind 要写 {draft['kind']} 或者不写")
    return draft


def _differs_problem(company: dict[str, Any], draft: dict[str, Any], *, saved: bool = False) -> str:
    when = draft["created_at"][5:16].replace("T", " ")
    lead = (f"{company['name']} 已经存着一封{_KIND_WORDS[draft['kind']]}（草稿 #{draft['id']}，{when} 写好，可能是另一项工作刚存的），"
            "和你这封不一样，你这封没有存。" if saved else
            f"{company['name']} 有一封存好的{_KIND_WORDS[draft['kind']]}（草稿 #{draft['id']}，{when} 写好），"
            "你这次给的主题、正文或收件人和它不一样，这封没有发。")
    return (lead + "存好的信要原样发出，不要重写："
            f"用 email_send 只填 company 和 draft={draft['id']}，subject、body 都不用填。"
            f"确实要改（老板改了口径、对方又来了信、草稿里有错），带上 draft={draft['id']} 和改好的完整 subject、body 再发，"
            "并在结果里说明改了什么、为什么改。\n"
            f"存好的收件人：{draft['to_addr']}\n存好的主题：{draft['subject']}\n存好的正文：\n{draft['body']}")


def _overtaken(company: dict[str, Any], draft: dict[str, Any]) -> str:
    return (f"草稿 #{draft['id']} 写好以后，和 {company['name']} 的往来又有了新的信，这封草稿接不上了，没有发。"
            f"先用 email_thread 读一遍往来，再带上 draft={draft['id']} 和完整的 subject、body 发出"
            "（收件人不填的话，按最新的往来重新定）。")


def _last_human_mail(delivered: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Use the same human message for the reply address, threading and draft freshness."""
    from .mail.message import stored_is_automatic
    return next((m for m in reversed(delivered) if m["direction"] == "in" and not stored_is_automatic(m)), None)


@_guard
def email_send(args: dict, **kwargs: Any) -> str:
    from . import mail
    company = _company(args.get("company"))
    s = store()
    named = args.get("draft") not in (None, "")
    kind = args.get("kind") or None
    subject, body, to = _text(args, "subject"), _text(args, "body"), _text(args, "to")
    if not named:
        # Nothing is filled in from a held letter unless she names it: a bare call sends nothing.
        if not (kind and subject and body):
            raise ValueError("要发一封新信，kind、subject、body 都要填；要发存好的草稿，填 draft（编号见 company_get 的 drafts）")
        if kind not in _KINDS:
            raise ValueError("kind 只能是 first、follow_up 或 reply")
    held = _held_draft(s, company, args, kind)
    kind = held["kind"] if named else kind
    problem = pause.note(s)
    if problem:
        raise ValueError(problem)
    if company.get("do_not_contact"):
        raise PermissionError(f"{company['name']} 要求过不要再联系，不能给它发信")
    thread = s.thread(company["id"])
    seen_id = thread[-1]["id"] if thread else None
    delivered = [m for m in thread
                 if m["kind"] != "bounce" and not (m["direction"] == "out" and m["status"] == "failed")]
    latest = _last_human_mail(delivered) if held or kind == "reply" else None
    outbound = [m for m in delivered if m["direction"] == "out"]
    if outbound and outbound[-1]["status"] == "sending" and outbound[-1].get("error") and kind != "reply":
        raise PermissionError("上一封信的发送结果还没确认。不要重发或跟进，请先核对邮箱的已发送记录。")
    answering = None
    if kind == "reply":
        if not latest:
            raise ValueError(f"{company['name']} 还没有可回复的来信，自动回复不用回。")
        answering = latest
    elif kind == "follow_up":
        if not outbound:
            raise ValueError(f"还没给 {company['name']} 发过信；第一封用 kind=first")
        answering = outbound[-1]                  # the chase goes in the same thread as her last email
    parent = answering["id"] if answering else None
    contact = (company.get("contact_email") or "").strip()
    default_to = (answering.get("reply_to") or answering["from_addr"]).strip() if kind == "reply" else contact
    revised = False
    if held:
        if kind != "reply" and held["uses_contact"] and contact != held["to_addr"] and not (named and to):
            raise ValueError(f"草稿 #{held['id']} 的收件地址和现在的联系人不一致，这封没有发。"
                             f"请核实地址，再带上 draft={held['id']} 和确认过的 to。")
        # A whole new submission uses today's default, even when its text matches a saved letter.
        requested_to = to or (held["to_addr"] if named else default_to)
        # A letter written earlier goes out as it was written; only naming the draft lets her change it.
        same = (same_subject(held["subject"], subject or held["subject"]) and same_letter(body or held["body"], held["body"])
                and requested_to == held["to_addr"])
        overtaken = held["answering_id"] != parent or (latest is not None and latest["id"] > (held["seen_id"] or 0))
        if not named and not same:
            raise ValueError(_differs_problem(company, held))
        if overtaken and not (named and subject and body):
            raise ValueError(_overtaken(company, held))
        if same and not overtaken:
            subject, body, to = held["subject"], held["body"], held["to_addr"]
        else:
            revised = True
            subject, body = subject or held["subject"], body or held["body"]
            # The stored recipient holds only while the thread is where it was: after newer mail, a reply
            # goes to whoever wrote last (their Reply-To, else the sender), unless she names someone.
            to = to or ("" if overtaken else held["to_addr"])
    to = to or default_to
    uses_contact = kind != "reply" and to == contact
    if not to:
        raise ValueError(f"{company['name']} 还没有 contact_email，先找到联系方式（find-contact 技能）再发")
    if not _ADDRESS.fullmatch(to):
        raise ValueError(f"{to!r} 不是一个邮箱地址；to 只填一个地址")
    if s.address_bounced(to):
        raise PermissionError(f"{to} 之前退过信，这个地址不能用；换一个联系方式（find-contact 技能）")
    allowlist = core.setting("mail_allowlist")
    if not mail.allowed(to, allowlist):
        raise PermissionError(f"现在是测试设置：只能发给名单里的地址（{allowlist}），{to} 不在名单里，这封没有发。"
                              "把这家公司留好下一步，继续做别的。")
    if not subject or not body:
        raise ValueError("subject 和 body 都必填")
    if "\r" in subject or "\n" in subject:
        raise ValueError("邮件主题只能写一行，请去掉换行再发。")
    not_yet = _send_window_problem()
    if not not_yet and kind == "first":
        cap = int(core.number("daily_first_emails"))
        midnight = core.now().replace(hour=0, minute=0, second=0, microsecond=0).isoformat(timespec="seconds")
        if cap > 0 and s.first_emails_since(midnight) >= cap:
            not_yet = (f"今天的首封已经发了 {cap} 封，到上限了（跟进和回信不算在内）。"
                       "用 agenda_add 把这家排到下一个工作日 9:00 以后再发，先做别的事。")
    if not_yet:
        # Keep the letter word for word, so the one that goes out later is this one, not a rewrite.
        try:
            draft = s.draft_hold(company["id"], kind, to, subject, body, parent, seen_id,
                                 uses_contact=uses_contact,
                                 replace=(held["id"], held["version"]) if held and named else None)
        except DraftConflict as conflict:
            if conflict.draft and conflict.draft["status"] == "sending":
                raise PermissionError(_in_flight(conflict.draft)) from None
            if conflict.draft:
                raise ValueError(_differs_problem(company, conflict.draft, saved=True)) from None
            raise ValueError("要改的草稿已经不在了（发出了或作废了），这封没有存；用 company_get 看现在的情况") from None
        return json_out(sent=False, draft=_draft_view(draft), error=(
            f"{not_yet}\n这封信已经原样存好（草稿 #{draft['id']}），不用再写进笔记，到时也不要重写。"
            f"排日程时在说明里写上「草稿 #{draft['id']}，原样发出」；到点用 email_send 只填 company 和 draft={draft['id']} 发出。"))
    if held:
        # Claim the letter before anything goes out: of two senders at once, only the one whose claim
        # took sends it. The text claimed (a change included) stays with it if the send fails.
        if not s.draft_claim(held["id"], held["version"], to, subject, body, parent, seen_id,
                             uses_contact=uses_contact):
            raise PermissionError(f"草稿 #{held['id']} 刚刚被另一项工作发出或改过，这封没有发。"
                                  "用 company_get 看它现在的样子，不要重复发。")
    try:
        # The store refuses a second first email, or a second reply to one inbound email, inside the
        # same transaction as the insert: two sub-agents or a re-fed event still send only one.
        email = mailer.send(company, kind=kind, to=to, subject=subject, body=body, answering=answering,
                            draft_id=held["id"] if held else None)
    except DuplicateEmail:
        if held:
            s.draft_close(held["id"], "dropped", note="同类的信已经发过")
        raise PermissionError(_duplicate_problem(s, company, kind, answering["id"] if kind == "reply" else None)) from None
    except PermissionError:
        if held:
            s.draft_release(held["id"])   # nothing went out: it waits again, with the text she meant to send
        raise
    if email["status"] == "sending":
        return json_out(email_id=email["id"], status="sending",
                        error="发送时连接中断，无法确认邮件是否已发出。不要重发，请先核对邮箱的已发送记录。")
    if email["status"] == "bounced":
        return json_out(email_id=email["id"], status="bounced", error="这封信已退回，请核对收件地址。")
    if held:
        s.draft_close(held["id"], "sent", email_id=email["id"], note="发出前改过" if revised else None)
    reminder = schedule_follow_up(s, company, email, outbound)
    return json_out(sent=True, email_id=email["id"], to=to, follow_up=reminder)


def schedule_follow_up(s: Any, company: dict, email: dict, outbound: list[dict]) -> dict | None:
    """Schedule once delivery is confirmed, either by SMTP or later by a matching Sent copy."""
    kind = email["kind"]
    s.agenda_cancel_company(company["id"], kind="follow_up", reason=f"又发出了邮件 #{email['id']}，跟进重新计时")
    if company["do_not_contact"] or company["stage"] in ("demo_booked", "closed"):
        # A booked demo needs no chasing (the meeting's own reminders carry the next step); nor does a closed company.
        return None
    sent_count = len(outbound) + 1
    follow_ups_sent = sum(1 for m in outbound if m["kind"] == "follow_up") + (kind == "follow_up")
    if kind != "reply" and follow_ups_sent >= 2:
        note = FOLLOW_UP_NOTES["last"]
    else:
        note = FOLLOW_UP_NOTES["first"] if kind != "reply" else FOLLOW_UP_NOTES["after_reply"]
    now = core.now()
    days = core.follow_up_workdays()
    reminder = s.agenda_add(
        f"跟进 {company['name']}（{note}）", core.iso(workdays_later(now, days)),
        note=(f"{now:%m-%d %H:%M} 给 {company['name']} 发了信（邮件 #{email['id']}，已发 {sent_count} 封）。"
              f"{days} 个工作日后先看对方有没有回；没回就按 follow-up 技能处理。"),
        company_id=company["id"], kind="follow_up", skill="follow-up", created_by="system",
    )
    updates: dict[str, Any] = {"next_action": f"等回复；{note}", "next_action_at": reminder["due_at"]}
    if kind == "first" and company["stage"] in (None, "new", "researched", "needs_contact"):
        updates["stage"] = "emailed"
    s.update_company(company["id"], **updates)
    return {k: reminder[k] for k in ("id", "title", "due_at")}


# What the follow-up the system schedules after each email is for, as she reads it. The title is
# "跟进 <company>（<note>）" and the company's next step "等回复；<note>"; the workbench words both
# in the boss's language (rpc.py).
FOLLOW_UP_NOTES = {
    "first": "到期没回就跟进",
    "after_reply": "对方回过信，到期没再回就跟进一次",
    "last": "已经跟进过两次：到期仍没回就结案",
}


@_guard
def email_inbox(args: dict, **kwargs: Any) -> str:
    rows = store().inbox(unread_only=not args.get("include_handled"))
    return json_out(emails=[{k: m[k] for k in ("id", "company_name", "company_slug", "from_addr", "subject",
                                              "body", "created_at", "status", "intent")} for m in rows])


@_guard
def email_thread(args: dict, **kwargs: Any) -> str:
    company = _company(args.get("company"))
    keys = ("id", "direction", "kind", "from_addr", "from_name", "to_addr", "cc", "subject", "body", "in_reply_to",
            "status", "error", "intent", "sent_by", "attachments", "created_at")
    emails = [{k: m.get(k) for k in keys if m.get(k) not in (None, "")} for m in store().thread(company["id"])]
    for email in emails:
        if email.get("direction") != "out":
            email.pop("sent_by", None)       # only mail that went out was written by her or by the owner
    return json_out(company=company["name"], emails=emails)


@_guard
def email_mark_handled(args: dict, **kwargs: Any) -> str:
    s = store()
    email_id = _id(args, "email_id")
    email = s.get_email(email_id)
    if not email or email["direction"] != "in":
        raise KeyError(f"没有编号 #{email_id} 的来信")
    intent = args.get("intent")
    s.mark_email_handled(email["id"], intent)
    company = s.get_company(email["company_id"])
    updates: dict[str, Any] = {"last_intent": intent}
    if intent == "unsubscribe":
        updates.update(do_not_contact=1, stage="closed", close_reason="对方要求不要再联系")
    elif intent == "meeting_agreed":
        updates["stage"] = "demo_booked"
    elif intent == "auto_reply":
        pass                    # nobody answered yet: the company stays where it was, the follow-up stands
    elif company["stage"] in (None, "emailed", "new", "researched", "needs_contact"):
        updates["stage"] = "replied"
    record = s.update_company(company["id"], **updates)
    cancelled = 0
    if intent == "unsubscribe":
        cancelled = s.agenda_cancel_company(company["id"], reason="对方要求不要再联系，公司已结案")
    elif intent == "meeting_agreed":
        cancelled = s.agenda_cancel_company(company["id"], kind="follow_up", reason="对方已同意见面")
    if cancelled:
        record = s.get_company(company["id"]) or record
    return json_out(handled=email["id"], company=_brief(record), **({"agenda_cancelled": cancelled} if cancelled else {}))


# ---------------------------------------------------------------- agenda (timed reminders)

def _when(args: dict) -> datetime:
    """The time a reminder is due: exactly one of due_at (ISO-8601) or in_hours, and not in the past."""
    at, hours = args.get("due_at"), args.get("in_hours")
    has_at, has_hours = at not in (None, ""), hours not in (None, "")
    if has_at == has_hours:
        raise ValueError("due_at 和 in_hours 必须给一个，且只能给一个")
    now = core.now()
    if has_hours:
        try:
            if isinstance(hours, bool):
                raise ValueError
            delta = float(hours)
            if not math.isfinite(delta):
                raise ValueError
        except (TypeError, ValueError):
            raise ValueError("in_hours 要填数字（小时，可以是小数，例如 0.5、48）") from None
        due = now + timedelta(hours=delta)
    else:
        try:
            due = core.parse_when(str(at))
        except ValueError:
            raise ValueError(f"due_at 不是有效的 ISO-8601 时间：{at!r}（例：2026-12-04T09:30）") from None
    if due < now - PAST_GRACE:
        raise ValueError(f"这个时间（{core.iso(due)}）已经过去了，现在是{clock.label()} {now:%Y-%m-%d %H:%M}。日程要排在将来。")
    return due


def _agenda_row(item: dict[str, Any]) -> dict[str, Any]:
    return {"id": item["id"], "title": item["title"], "due_at": item["due_at"], "company": item.get("company_name"),
            "company_slug": item.get("company_slug"), "kind": item["kind"], "skill": item.get("skill")}


def _reminder(item: dict[str, Any]) -> dict[str, Any]:
    return {**_agenda_row(_named(item)), "note": item.get("note"), "status": item["status"]}


def _live_reminder(agenda_id: int) -> dict[str, Any]:
    item = store().agenda_get(agenda_id)
    if not item:
        raise KeyError(f"没有日程 #{agenda_id}；用 agenda_list 看现有的日程")
    return item


def _handed(s: Any, item: dict[str, Any]) -> bool:
    """Already carried to her by an inbox event that is still queued or being handled."""
    if item["status"] != "due" or not item.get("inbox_id"):
        return False
    event = s.inbox_get(item["inbox_id"])
    return bool(event and event["status"] in ("pending", "delivered", "running"))


@_guard
def agenda_add(args: dict, **kwargs: Any) -> str:
    title = _text(args, "title")
    if not title:
        raise ValueError("title 必填：写清楚到点要做什么")
    company = _optional_company(args)
    if company and company.get("do_not_contact") and company.get("stage") == "closed":
        raise PermissionError(f"{company['name']} 已结案并且要求过不再联系，不能再给它排日程")
    due = _when(args)
    s = store()
    item = s.agenda_add(title, core.iso(due), note=_text(args, "note") or None,
                        company_id=company["id"] if company else None, kind="next_step" if company else "reminder",
                        skill=_text(args, "skill") or None, created_by="dora")
    if company:
        s.update_company(company["id"], next_action=item["title"], next_action_at=item["due_at"])
    out: dict[str, Any] = {"reminder": _reminder(item)}
    if item.get("already_exists"):
        out["note"] = "已有一条相同的日程，没有重复添加"
    return json_out(**out)


@_guard
def agenda_cancel(args: dict, **kwargs: Any) -> str:
    agenda_id = _id(args)
    reason = _text(args, "reason")
    if not reason:
        raise ValueError("reason 必填：写明这条日程为什么不需要了")
    item = _live_reminder(agenda_id)
    if item["status"] not in ("open", "due"):
        return json_out(cancelled=False, reminder=_reminder(item),
                        note=f"这条日程已经{_CLOSED_WORDS.get(item['status'], item['status'])}，不用再取消")
    if item["kind"] == "recurring":
        # The scheduler only re-creates the daily review at boot: cancelled, it would stop coming.
        raise PermissionError("这是系统的周期日程，不能取消；这一次不做就用 agenda_reschedule 改期")
    s = store()
    item = s.agenda_cancel(agenda_id, reason)
    if item["company_id"]:
        s.add_event(item["company_id"], "note", {"agenda_cancelled": agenda_id, "title": item["title"], "reason": reason})
    return json_out(cancelled=True, reminder=_reminder(item))


@_guard
def agenda_reschedule(args: dict, **kwargs: Any) -> str:
    agenda_id = _id(args)
    item = _live_reminder(agenda_id)
    if item["status"] not in ("open", "due"):
        raise PermissionError(f"日程 #{agenda_id} 已经{_CLOSED_WORDS.get(item['status'], item['status'])}，"
                              "不能改期；还要做就用 agenda_add 新排一条")
    due = _when(args)
    why = _text(args, "note")
    # The store replaces the note with the one given; keep what the reminder already says and add to it.
    note = "\n".join(part for part in (item.get("note"), f"改期：{why}") if part) if why else None
    s = store()
    moved = s.agenda_reschedule(agenda_id, core.iso(due), note=note)
    if item["company_id"]:
        company = s.get_company(item["company_id"])
        if company and company.get("next_action_at") == item["due_at"]:   # this reminder is its recorded next step
            s.update_company(company["id"], next_action_at=moved["due_at"])
    return json_out(rescheduled=True, reminder=_reminder(moved))


@_guard
def agenda_list(args: dict, **kwargs: Any) -> str:
    company = _optional_company(args)
    try:
        days = 7 if args.get("days") in (None, "") else int(float(args["days"]))
    except (TypeError, ValueError):
        raise ValueError("days 要填数字（later 看未来几天）") from None
    if days < 0:
        raise ValueError("days 不能是负数")
    s = store()
    now = core.now()
    day_end = now.replace(hour=23, minute=59, second=59, microsecond=0)
    horizon = day_end + timedelta(days=days)
    overdue, today, later, not_shown = [], [], [], 0
    for item in s.agenda_list(company_id=company["id"] if company else None, limit=500):
        due = core.parse_when(item["due_at"])
        row = _agenda_row(item)
        if due <= now:
            if _handed(s, item):
                row["handed"] = True
            overdue.append(row)
        elif due <= day_end:
            today.append(row)
        elif due <= horizon:
            later.append(row)
        else:
            not_shown += 1
    out: dict[str, Any] = {"now": core.iso(now)}
    if company:
        out["company"] = company["name"]
    return json_out(**out, overdue=overdue, today=today, later=later, later_not_shown=not_shown,
                    counts=s.agenda_counts(now.isoformat(timespec="seconds"), day_end.isoformat(timespec="seconds")))


# ---------------------------------------------------------------- waiting for the boss

def _options(value: Any) -> list[str] | None:
    if isinstance(value, str):      # some models send the list as a JSON string, or a single option as text
        try:
            parsed = json.loads(value)
        except ValueError:
            parsed = None
        value = parsed if isinstance(parsed, list) else [value]
    if not isinstance(value, (list, tuple)):
        return None
    options = [str(option).strip() for option in value if str(option).strip()]
    return options or None


def _decision(row: dict[str, Any]) -> dict[str, Any]:
    row = _named(row)
    return {"id": row["id"], "title": row["title"], "detail": row.get("detail"), "company": row.get("company_name"),
            "company_slug": row.get("company_slug"), "options": row.get("options"),
            "recommendation": row.get("recommendation"), "deadline": row.get("deadline"),
            "default_action": row.get("default_action"), "status": row["status"],
            "answer": row.get("answer"), "created_at": row["created_at"], "resolved_at": row.get("resolved_at")}


@_guard
def decision_ask(args: dict, **kwargs: Any) -> str:
    title, detail = _text(args, "title"), _text(args, "detail")
    if not title or not detail:
        raise ValueError("title 和 detail 都必填：要老板决定什么，以及背景")
    options = _options(args.get("options")) or []
    recommendation, default_action = _text(args, "recommendation"), _text(args, "default_action")
    missing = [name for name, ok in (("options（至少两个可选的方案）", len(options) >= 2),
                                     ("recommendation（你的建议）", bool(recommendation)),
                                     ("default_action（到期没人回答时你会怎么做）", bool(default_action))) if not ok]
    if missing:
        raise ValueError("每条请示都要带齐四样，这次缺：" + "、".join(missing))
    try:
        deadline = _when({"due_at": args.get("deadline_at"), "in_hours": args.get("deadline_in_hours")})
    except ValueError as exc:
        raise ValueError(str(exc).replace("due_at", "deadline_at").replace("in_hours", "deadline_in_hours")
                         .replace("日程要排在将来", "期限要定在将来")) from None
    company = _optional_company(args)
    row = store().decision_add(title, detail, company_id=company["id"] if company else None, options=options,
                               source="dora", recommendation=recommendation, deadline=core.iso(deadline),
                               default_action=default_action)
    out: dict[str, Any] = {"decision_id": row["id"], "next": NEXT_DECISION_ASKED}
    if row.get("already_exists"):
        out["note"] = "这件事已经请示过了，老板还没回答，没有重复记录"
    else:
        notifier.decision_asked(store(), row)
    return json_out(**out)


@_guard
def report_to_boss(args: dict, **kwargs: Any) -> str:
    kind, title, body = _text(args, "kind"), _text(args, "title"), _text(args, "body")
    if kind not in schemas.REPORT_KINDS:
        raise ValueError("kind 只能是 notice（即时通报）、completion（完成汇报）、daily（每日汇报）、weekly（每周汇报）")
    if not title or not body:
        raise ValueError("title 和 body 都必填：结论一句话，以及正文")
    s = store()
    company = _optional_company(args)
    # A daily or weekly report covers many jobs: only a notice or a completion report is about one.
    order_id = (_text(args, "work_order") or None) if kind in ("notice", "completion") else None
    order = s.work_order_get(order_id) if order_id else None
    if order_id and not order:
        raise KeyError(f"没有编号 {order_id} 的工作；不是针对某一项工作的汇报就不要写 work_order")
    if order and company is None and order.get("company_id"):
        company = s.get_company(order["company_id"])
    turn = s.turn_running()
    report = s.report_add(kind, title, body, company_id=company["id"] if company else None,
                          work_order_id=order_id, turn_id=turn["turn_id"] if turn else None)
    notifier.send(s, report)
    return json_out(report_id=report["id"], next=NEXT_REPORTED)


@_guard
def decision_resolve(args: dict, **kwargs: Any) -> str:
    decision_id = _id(args)
    answer = _text(args, "answer")
    if not answer:
        raise ValueError("answer 必填：老板的决定是什么")
    row = store().decision_resolve(decision_id, answer)
    if row is None:
        raise KeyError(f"没有编号 #{decision_id} 的等老板决定；用 decision_list 看现有的")
    if row["status"] != "resolved" or row["answer"] != answer:
        # The store only resolves a pending one; anything else comes back as it was.
        return json_out(resolved=False, decision=_decision(row), note="这件事之前已经有结论了，没有改动")
    return json_out(resolved=True, decision=_decision(row), next=NEXT_DECISION_RESOLVED)


@_guard
def decision_list(args: dict, **kwargs: Any) -> str:
    status = _text(args, "status") or "pending"
    if status != "all" and status not in DECISION_STATUSES:
        raise ValueError(f"status 只能是 {'、'.join(DECISION_STATUSES)} 或 all")
    rows = store().decision_list(status=None if status == "all" else status)
    return json_out(status=status, decisions=[_decision(r) for r in rows])


@_guard
def answer_later(args: dict, **kwargs: Any) -> str:
    question = _text(args, "question")
    if not question:
        raise ValueError("question 必填：老板问了什么")
    s = store()
    turn = s.turn_running()
    row = s.boss_question_add(question, context=_text(args, "doing") or None, source="tool",
                              turn_id=turn["turn_id"] if turn else None)
    return json_out(question_id=row["id"], next=NEXT_ANSWER_LATER)


# ---------------------------------------------------------------- work orders (jobs handed to sub-agents)

def _short(text: str | None, limit: int = 80) -> str:
    text = text or ""
    return text if len(text) <= limit else text[:limit - 1] + "…"


@_guard
def work_order_list(args: dict, **kwargs: Any) -> str:
    status = _text(args, "status") or None
    if status and status not in ORDER_STATUSES:
        raise ValueError(f"status 只能是 {'、'.join(ORDER_STATUSES)}")
    company = _optional_company(args)
    rows = store().work_order_list(status=status, company_id=company["id"] if company else None)
    return json_out(work_orders=[
        {"id": o["id"], "goal": _short(o["goal"]), "company": o.get("company_name"), "skill": o.get("skill"),
         "status": o["status"], "created_at": o["created_at"], "finished_at": o.get("finished_at")} for o in rows])


@_guard
def work_order_get(args: dict, **kwargs: Any) -> str:
    order_id = _text(args, "id")
    order = store().work_order_get(order_id) if order_id else None
    if not order:
        raise KeyError(f"没有派工单 {order_id or '（id 没填）'}；用 work_order_list 看现有的")
    out = {k: order.get(k) for k in ("id", "goal", "skill", "status", "brief", "created_at", "finished_at",
                                     "duration_ms", "child_session", "tools", "note")}
    out["company"], out["company_slug"] = order.get("company_name"), order.get("company_slug")
    if order.get("result") not in (None, ""):
        out["result"] = order["result"]            # parsed by the store when it is valid JSON
    elif order.get("result_raw"):
        out["result_raw"] = order["result_raw"]    # what the sub-agent said, when it did not fit the format
    return json_out(work_order=out)


# ---------------------------------------------------------------- work log

@_guard
def worklog_get(args: dict, **kwargs: Any) -> str:
    from . import worklog
    day = _text(args, "date")
    try:
        day = datetime.strptime(day, "%Y-%m-%d").strftime("%Y-%m-%d") if day else core.now().strftime("%Y-%m-%d")
    except ValueError:
        raise ValueError("date 要写成 YYYY-MM-DD，例如 2026-12-03") from None
    return json_out(date=day, worklog=worklog.render(core.store(), day, core.currency()))


HANDLERS = {
    "company_add": company_add,
    "company_update": company_update,
    "company_get": company_get,
    "company_list": company_list,
    "email_send": email_send,
    "email_inbox": email_inbox,
    "email_thread": email_thread,
    "email_mark_handled": email_mark_handled,
    "agenda_add": agenda_add,
    "agenda_cancel": agenda_cancel,
    "agenda_reschedule": agenda_reschedule,
    "agenda_list": agenda_list,
    "decision_ask": decision_ask,
    "decision_resolve": decision_resolve,
    "decision_list": decision_list,
    "report_to_boss": report_to_boss,
    "answer_later": answer_later,
    "work_order_list": work_order_list,
    "work_order_get": work_order_get,
    "worklog_get": worklog_get,
}
