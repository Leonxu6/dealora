"""A job (one piece of work the employee hands to a sub-agent) as the boss may read it.

Built only from stored records: the work order, and the sub-agent's messages in Hermes's
session store. Nothing here hands out a raw command or raw tool arguments. Each step becomes an
action code (the workbench words it in the boss's language) plus what it touched, reduced to
things that are safe to show: a search query, web addresses, a file name, a company, a subject.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any, Callable

from . import purpose
from .clock import TZ

# tool → action code. The workbench has one line of wording per code; unknown tools read as "other".
ACTIONS: dict[str, str] = {
    "web_search": "search", "web_extract": "read_page", "browser_exec": "browse", "vision_analyze": "look_image",
    "terminal": "computer", "execute_code": "computer",
    "read_file": "read_file", "search_files": "search_files", "write_file": "write_file", "patch": "edit_file",
    "skill_view": "read_playbook", "skill_manage": "edit_playbook",
    "company_get": "customer_read", "company_list": "customer_list", "company_add": "customer_add",
    "company_update": "customer_update",
    "email_send": "email_send", "email_thread": "email_read", "email_inbox": "email_inbox",
    "email_mark_handled": "email_handled",
    "agenda_add": "agenda_add", "agenda_list": "agenda_read", "agenda_reschedule": "agenda_move",
    "agenda_cancel": "agenda_cancel",
    "decision_ask": "ask_boss", "decision_list": "decision_read", "decision_resolve": "decision_close",
    "delegate_task": "start_job", "answer_later": "answer_later", "worklog_get": "worklog_read",
    "todo_list": "plan", "todo_write": "plan",
}
# Looking up which tools exist is plumbing, not work: it never becomes a step.
_SKIPPED = {"tool_describe", "tool_search"}

_URL = re.compile(r"https?://[^\s\"'<>\\)\]}|`]+")
_LOCAL = re.compile(r"^https?://(localhost|127\.|0\.0\.0\.0|\[::1\])", re.I)
_ORDER_MARK = re.compile(r"\[?派工[单單]\s*t_[0-9a-f]+\]?\s*")
_ID_NOTE = re.compile(r"(?:客[户戶][库庫]\s*)?\bid\s*[=＝]\s*\d+\s*[，,、；;]?\s*", re.I)
_EMPTY_PARENS = re.compile(r"[（(]\s*[)）]")
_TITLE_LIMIT = 48
_TEXT_LIMIT = 6000
_URLS_PER_STEP = 12


def plain_title(goal: str | None) -> str:
    """A short name for a job, cut from the goal the employee wrote: the first clause, without
    internal ids. (A real title, written by her, comes with the work order later.)"""
    text = _ORDER_MARK.sub("", (goal or "").strip().splitlines()[0] if (goal or "").strip() else "")
    text = _EMPTY_PARENS.sub("", _ID_NOTE.sub("", text)).strip()
    depth, cut = 0, len(text)
    for index, char in enumerate(text):
        if char in "（(":
            depth += 1
        elif char in "）)":
            depth = max(0, depth - 1)
        elif depth == 0 and index >= 6 and char in "：:，,。；;":
            cut = index
            break
    text = text[:cut].strip()
    return text if len(text) <= _TITLE_LIMIT else text[:_TITLE_LIMIT - 1].rstrip() + "…"


def company_ref(row: dict[str, Any]) -> dict[str, Any] | None:
    if not row.get("company_id"):
        return None
    return {"id": row["company_id"], "name": row.get("company_name"), "slug": row.get("company_slug")}


# Orders closed before a reason code was stored: read it off the note the system wrote then.
_NOTE_REASONS = (("没有派出去", "not_dispatched"), ("网关重启", "restart"), ("不符合固定格式", "bad_format"),
                 ("没有正常结束", "stopped_early"))


def reason_code(order: dict[str, Any]) -> str | None:
    """Why a job did not complete, as a code the workbench words: not_dispatched, stopped_early,
    bad_format, restart; None when it completed, is running, or simply reported less than done."""
    if order.get("status") in ("running", "done"):
        return None
    if order.get("reason"):
        return order["reason"]
    note = order.get("note") or ""
    return next((code for mark, code in _NOTE_REASONS if mark in note), None)


def summary(order: dict[str, Any]) -> dict[str, Any]:
    """One work order as a row or card: codes and facts only, no wording. The title is the one
    the employee gave the job; older orders have none, and get the first clause of their goal."""
    doing = purpose.latest(order.get("child_session")) if order.get("status") == "running" else None
    return {"id": order["id"], "title": order.get("title") or plain_title(order.get("goal")),
            "titled": bool(order.get("title")), "skill": order.get("skill"),
            "status": order["status"], "reason": reason_code(order),
            "doing": {"at": doing["at"], "purpose": doing["purpose"]} if doing else None,
            "company": company_ref(order), "created_at": order["created_at"],
            "finished_at": order.get("finished_at"), "duration_ms": order.get("duration_ms"),
            "note": order.get("note")}


def reads_chinese(text: str) -> bool:
    """True when a passage is mostly Chinese: the only thinking the boss is offered to read."""
    letters = [char for char in text if char.isalpha()]
    if len(letters) < 4:
        return False
    return sum(1 for char in letters if "一" <= char <= "鿿") / len(letters) >= 0.5


def _at(timestamp: Any) -> str | None:
    try:
        return datetime.fromtimestamp(float(timestamp), TZ).isoformat(timespec="seconds")
    except (TypeError, ValueError, OSError, OverflowError):
        return None


def _urls(text: Any) -> list[str]:
    out: list[str] = []
    for url in _URL.findall(str(text or "")):
        url = url.rstrip(".,;:!?'\"")
        if url and not _LOCAL.match(url) and url not in out:
            out.append(url)
    return out[:_URLS_PER_STEP]


def _file_name(path: Any) -> str | None:
    name = str(path or "").rstrip("/").rsplit("/", 1)[-1].strip()
    return name or None


def _calls(raw: Any) -> list[tuple[str, str, dict[str, Any]]]:
    """(call id, tool name, arguments) for each tool call stored on an assistant message."""
    try:
        calls = json.loads(raw) if isinstance(raw, str) else (raw or [])
    except ValueError:
        return []
    out = []
    for call in calls if isinstance(calls, list) else []:
        function = call.get("function") if isinstance(call, dict) else None
        if not isinstance(function, dict) or not function.get("name"):
            continue
        args = function.get("arguments")
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                args = {}
        out.append((str(call.get("id") or call.get("call_id") or ""), str(function["name"]),
                    args if isinstance(args, dict) else {}))
    return out


def _unwrap(name: str, args: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """``tool_call`` runs one other tool by name: the step is that tool."""
    calls = args.get("calls") if name == "tool_call" else None
    if isinstance(calls, str):
        try:
            calls = json.loads(calls)
        except ValueError:
            calls = None
    if isinstance(calls, list) and len(calls) == 1 and isinstance(calls[0], dict) and calls[0].get("name"):
        inner = calls[0].get("arguments")
        return str(calls[0]["name"]), inner if isinstance(inner, dict) else {}
    return name, args


def _succeeded(content: Any) -> bool:
    text = str(content or "").lstrip()
    if not text.startswith("{"):
        return True
    try:
        data = json.loads(text)
    except ValueError:
        return True
    if not isinstance(data, dict):
        return True
    if data.get("error") not in (None, "", False, "None"):
        return False
    if data.get("success") is False or data.get("ok") is False:
        return False
    return data.get("status") not in ("error", "blocked")


def _action(name: str, args: dict[str, Any], resolve_company: Callable[[Any], dict[str, Any] | None] | None,
            ) -> dict[str, Any] | None:
    stated = purpose.of(args)
    name, args = _unwrap(name, args)
    if name in _SKIPPED:
        return None
    step: dict[str, Any] = {"kind": "action", "action": ACTIONS.get(name, "other"), "target": None, "urls": [],
                            "company": None, "skill": None, "purpose": stated or purpose.of(args)}
    if args.get("company") not in (None, "") and resolve_company is not None:
        step["company"] = resolve_company(args["company"])

    if name == "web_search":
        step["target"] = str(args.get("query") or "").strip()[:200] or None
    elif name == "web_extract":
        urls = args.get("urls")
        step["urls"] = _urls(" ".join(str(u) for u in urls) if isinstance(urls, list) else urls)
    elif name == "vision_analyze":
        step["urls"] = _urls(args.get("image_url"))
        if not step["urls"]:
            step["target"] = _file_name(args.get("image_url"))
    elif name in ("terminal", "execute_code", "browser_exec"):
        step["urls"] = _urls(args.get("command") or args.get("code"))
        if step["urls"] and name == "terminal":
            step["action"] = "read_page"        # a page fetched from the command line is still a page read
    elif name in ("read_file", "write_file", "patch", "search_files"):
        step["target"] = _file_name(args.get("path"))
    elif name in ("skill_view", "skill_manage"):
        step["skill"] = str(args.get("name") or "").strip() or None
    elif name == "company_add":
        step["target"] = str(args.get("name") or "").strip()[:120] or None
    elif name == "email_send":
        step["target"] = str(args.get("subject") or "").strip()[:200] or None
    elif name in ("agenda_add", "decision_ask"):
        step["target"] = str(args.get("title") or "").strip()[:200] or None
    elif name == "delegate_task":
        step["target"] = plain_title(args.get("goal")) or None
    return step


def steps(rows: list[dict[str, Any]], *, resolve_company: Callable[[Any], dict[str, Any] | None] | None = None,
          finished: bool = True) -> dict[str, Any]:
    """The sub-agent's stored messages as a list of steps, oldest first, plus the pages it opened.

    Step kinds: ``note`` (what it wrote between actions), ``thought`` (its thinking, only when it
    reads as Chinese) and ``action``. A finished job's closing message is its result, which the
    work order already carries, so it is not repeated as a note.
    """
    outcome: dict[str, bool] = {}
    for row in rows:
        if row.get("role") == "tool" and row.get("tool_call_id"):
            outcome[str(row["tool_call_id"])] = _succeeded(row.get("content"))
    assistants = [row for row in rows if row.get("role") == "assistant"]
    out: list[dict[str, Any]] = []
    pages: list[str] = []
    for index, row in enumerate(assistants):
        at = _at(row.get("timestamp"))
        calls = _calls(row.get("tool_calls"))
        thought = str(row.get("reasoning") or row.get("reasoning_content") or "").strip()
        if thought and reads_chinese(thought):
            out.append({"kind": "thought", "at": at, "text": thought[:_TEXT_LIMIT]})
        text = str(row.get("content") or "").strip()
        closing = finished and not calls and index == len(assistants) - 1
        if text and not closing:
            out.append({"kind": "note", "at": at, "text": text[:_TEXT_LIMIT]})
        for call_id, name, args in calls:
            step = _action(name, args, resolve_company)
            if step is None:
                continue
            step["at"] = at
            step["ok"] = outcome.get(call_id) if call_id else None
            out.append(step)
            pages.extend(url for url in step["urls"] if url not in pages)
    return {"steps": out, "pages": pages[:300]}
