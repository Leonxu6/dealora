"""Work orders: everything the system does around Hermes's delegate_task.

When the employee hands a job to a sub-agent the system (1) refuses what the rules forbid:
several jobs in one call, a fourth sub-agent, any new job once the daily spend cap is reached;
(2) records the job as a work order; (3) adds the fixed result format to the call; (4) hands
the sub-agent its ground rules and the full text of the skill the brief names; (5) records how
it ended and what it handed back.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from .clock import TZ
from .store import Store

logger = logging.getLogger(__name__)

ORDER_RE = re.compile(r"\bt_[0-9a-f]{8}\b")
RESULT_MARK = "[ASYNC DELEGATION BATCH COMPLETE"
_DELEGATION_RE = re.compile(r"\bdeleg_[0-9A-Za-z]+")
_COMPANY_LINE = re.compile(r"^\s*公司\s*[：:]\s*(.+?)\s*$", re.M)
_SKILL_LINE = re.compile(r"^\s*技能\s*[：:]\s*([A-Za-z0-9_-]+)", re.M)
_NONE_WORDS = ("无", "没有", "不适用", "none", "n/a", "-", "—")
_CODE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)+")

# What every sub-agent hands back. Hermes validates the answer against it and asks once for a correction.
OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": ["done", "partial", "failed"],
                   "description": "done = 交代的事做完了；partial = 做了一部分；failed = 没做成"},
        "did": {"type": "string", "description": "做了什么，按步骤简要写"},
        "found": {"type": "string", "description": "发现了什么，包括交代之外的情况；没有就写空字符串"},
        "changed": {"type": "string", "description": "改了什么：更新了客户库哪些字段、发了哪封信（邮件编号）、写了哪份笔记（路径）；没有就写空字符串"},
        "next_step_suggestion": {"type": "string", "description": "建议的下一步，带具体时间；由 Dora 决定要不要采纳"},
        "needs_dora": {"type": "string", "description": "需要 Dora 判断或拍板的事；没有就写空字符串"},
        "details": {"type": "object", "description": "交代里要求的其他结构化内容（清单、数据等）；没有要求就不写"},
    },
    "required": ["status", "did"],
}

PREAMBLE = """【子 agent 守则】（系统自动附上）
你是 Dora 派出来执行一件具体事情的子 agent。Dora 是指挥，你只负责把交代的事做好。
1. 只做交代的这一件事，不扩大范围，不替 Dora 做决定。
2. 不新建、不改、不取消日程，也不向老板提问：这些只有 Dora 能做。该有的下一步写进结果的 next_step_suggestion。
3. 交代之外的发现（公司不合适、联系人不对、信息互相矛盾等）写进结果的 found 或 needs_dora，由 Dora 判断。
4. 业务数据只走业务工具（company_*、email_*）。不要直接读写数据库文件，不要调用 hermes 命令行，不要读密钥文件。
5. 不能再派子 agent。
6. 做完后按要求的固定格式交回：status、did、found、changed、next_step_suggestion、needs_dora。如实写，没做成就写 failed 和原因。"""

_pending: dict[str, str] = {}      # tool_call_id → work order id, between the pre and post hooks of one call
_touched: dict[str, set[int]] = {}  # sub-agent session → the companies its tool calls were about


def _now() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def _block(message: str, why: str) -> dict[str, Any]:
    """A refusal. `why` is the short name it is counted under in the blocked-calls log."""
    return {"action": "block", "message": message, "why": why}


def _tasks(args: dict[str, Any]) -> list[dict[str, Any]]:
    tasks = args.get("tasks")
    if isinstance(tasks, str):
        try:
            tasks = json.loads(tasks)
        except ValueError:
            tasks = None
    if isinstance(tasks, list) and tasks:
        return [t for t in tasks if isinstance(t, dict)]
    if args.get("goal"):
        return [{"goal": args["goal"], "context": args.get("context")}]
    return []


def result_schema(own: Any = None) -> dict[str, Any]:
    """The fixed result format. A format the employee asked for herself goes inside it, as
    ``details``: the system reads the fixed fields, she reads her own."""
    schema = json.loads(json.dumps(OUTPUT_SCHEMA))
    if isinstance(own, dict) and own:
        schema["properties"]["details"] = {**own, "description": own.get("description")
                                           or schema["properties"]["details"]["description"]}
    return schema


def available_skills(skills_dir: Path) -> list[str]:
    try:
        return sorted(p.parent.name for p in Path(skills_dir).glob("*/SKILL.md"))
    except OSError:
        return []


def _the_one_company(store: Store, text: str) -> dict[str, Any] | None:
    """The company a text points at through a company code, when it points at exactly one."""
    found = {}
    for code in dict.fromkeys(_CODE.findall(text.lower())):
        company = store.get_company(code)
        if company:
            found[company["id"]] = company
    return next(iter(found.values())) if len(found) == 1 else None


def parse_brief(store: Store, goal: str, context: str | None, skills: list[str] | None = None) -> dict[str, Any]:
    """Which company and which skill a brief is about.

    The agreed form is two header lines, 公司：<代号> and 技能：<技能名>. She does not always keep to it
    (公司：Acme (HK) Ltd（slug: acme-hk-ltd），做货代…  /  先 skill_view('write-first-email')…), and a work
    order that loses its company or its skill is worse than a loose reading, so this reads loosely.
    """
    text = f"{goal}\n{context or ''}"
    company, skill, said_none = None, None, False
    match = _COMPANY_LINE.search(text)
    if match:
        line = match.group(1).strip().strip("「」\"'`")
        head = re.split(r"[（(，,；;]", line)[0].strip()
        said_none = not head or head.lower() in _NONE_WORDS
        if not said_none:
            # The code or the name; a name may hold brackets of its own ("Acme (HK) Ltd").
            for ref in (head, re.split(r"[（，,；;]", line)[0].strip(), line):
                company = store.get_company(ref)
                if company:
                    break
            company = company or _the_one_company(store, line)
    if company is None and not said_none:
        company = _the_one_company(store, text)      # e.g. in the path of its notes file
    match = _SKILL_LINE.search(text)
    if match and match.group(1).lower() not in _NONE_WORDS:
        skill = match.group(1)
    elif not match and skills:
        # No 技能： line: a skill she names in the goal, or failing that anywhere in the brief, still counts.
        named = ([(goal.find(name), name) for name in skills if name in goal]
                 or [(text.find(name), name) for name in skills if name in text])
        skill = min(named)[1] if named else None
    return {"company": company, "skill": skill}


# ---------- the employee calls delegate_task ----------

def before_dispatch(store: Store, args: dict[str, Any], *, tool_call_id: str, turn_id: str | None,
                    max_workers: int, capped: bool, skills_dir: Path,
                    said: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """pre_tool_call for delegate_task in the main session: block, or record the work order and
    return the call with the result format added. *said* is what she stated on the call itself
    (the job's short title, the company it is about); it wins over what the brief's text suggests."""
    action = (args.get("action") or "spawn").strip().lower()
    if action in ("list", "steer", "stop"):
        return None
    running = store.work_orders_running()
    if capped:
        return _block("今日花费已到上限，今天不能再派子 agent。客户回信你自己处理；其他的事用 agenda_add 记到明天再做。",
                      "派工：今日花费已到上限")
    if len(running) >= max_workers:
        rows = "；".join(f"{o['id']} {o['goal'][:30]}" for o in running)
        return _block(f"已经有 {len(running)} 个子 agent 在跑（上限 {max_workers}）：{rows}。等有结果回来再派；"
                      "这件事怕忘就先用 agenda_add 记一条。", "派工：在跑的子 agent 已到上限")
    if action == "continue":
        return None
    tasks = _tasks(args)
    if not tasks:
        return None                        # let Hermes report the malformed call itself
    if len(tasks) > 1:
        return _block(f"一次调用只能派一个子 agent（这次写了 {len(tasks)} 个）。一次派多个，结果要等最慢的那个做完才一起回来。"
                      "请分成多次调用，每次一个任务。", "派工：一次调用派了多个")
    task = tasks[0]
    goal = str(task.get("goal") or "").strip()
    context = task.get("context")
    brief = parse_brief(store, goal, context if isinstance(context, str) else None, available_skills(skills_dir))
    if brief["skill"] and not (Path(skills_dir) / brief["skill"] / "SKILL.md").is_file():
        return _block(f"没有叫「{brief['skill']}」的技能。可用的技能：{'、'.join(available_skills(skills_dir)) or '（无）'}。"
                      "改成其中一个，或者去掉“技能：”这一行。", "派工：点名的技能不存在")
    said = said or {}
    company = (store.get_company(said["company"]) if said.get("company") else None) or brief["company"]
    order = store.work_order_add(goal, f"{goal}\n\n{context or ''}".strip(), parent_turn=turn_id,
                                 company_id=company["id"] if company else None, skill=brief["skill"],
                                 title=said.get("title") or None)
    _pending[tool_call_id or order["id"]] = order["id"]
    new_task = {**task, "goal": f"[派工单 {order['id']}] {goal}", "output_schema": result_schema(task.get("output_schema"))}
    new_args = {k: v for k, v in args.items() if k not in ("goal", "context", "output_schema")}
    new_args["tasks"] = [new_task]
    return {"action": "modify", "args": new_args}


def after_dispatch(store: Store, args: dict[str, Any], result: Any, *, tool_call_id: str) -> str | None:
    """post_tool_call for delegate_task: note the dispatch id, or close the order if nothing was
    dispatched. Returns the work order id of a successful dispatch."""
    answer = result
    if isinstance(result, str):
        try:
            answer = json.loads(result)
        except ValueError:
            answer = {"error": result[:300]}
    if not isinstance(answer, dict):
        answer = {}
    action = (args.get("action") or "spawn").strip().lower()
    if action == "continue":
        if not answer.get("error") and args.get("subagent_id"):
            order = store.work_order_reopen(str(args["subagent_id"]))
            return order["id"] if order else None
        return None
    order_id = _pending.pop(tool_call_id, None)
    if order_id is None:
        return None
    if answer.get("status") == "dispatched" or answer.get("delegation_id"):
        store.work_order_update(order_id, delegation_id=answer.get("delegation_id"))
        return order_id
    reason = str(answer.get("error") or answer.get("message") or answer)[:300]
    store.work_order_update(order_id, status="failed", acknowledged=1, finished_at=_now(),
                            note=f"没有派出去：{reason}", reason="not_dispatched")
    return None


def results_arrived(store: Store, user_message: str) -> list[int]:
    """A turn opened with sub-agent results: those orders are now in the employee's hands.
    Returns the companies they were about."""
    head = (user_message or "")[:300]
    match = _DELEGATION_RE.search(head) if RESULT_MARK in head else None
    if not match:
        return []
    store.work_orders_acknowledge(match.group(0))
    return store.work_order_companies(match.group(0))


# ---------- the sub-agent's side ----------

def child_started(store: Store, *, child_goal: str = "", child_session_id: str | None = None,
                  child_subagent_id: str | None = None, **_: Any) -> dict[str, Any] | None:
    if not child_session_id:
        return None
    order = store.work_order_by_child(child_session_id)
    if order:                              # a finished child given a follow-up keeps its order
        return order
    match = ORDER_RE.search(child_goal or "")
    if match and store.work_order_get(match.group(0)):
        return store.work_order_update(match.group(0), child_session=child_session_id, child_subagent=child_subagent_id)
    return store.work_order_claim_start(child_goal or "", child_session_id, child_subagent_id)


def child_touched(session_id: str, company_id: int) -> None:
    """A sub-agent's tool call was about this company."""
    if len(_touched) > 200:
        _touched.clear()
    _touched.setdefault(session_id, set()).add(company_id)


def parse_result(summary: Any) -> dict[str, Any] | None:
    """The sub-agent's final answer as the fixed format, if it is that."""
    if isinstance(summary, dict):
        data = summary
    else:
        text = str(summary or "").strip()
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            data = json.loads(text[start:end + 1])
        except ValueError:
            return None
    if not isinstance(data, dict) or data.get("status") not in ("done", "partial", "failed") or "did" not in data:
        return None
    return data


def child_stopped(store: Store, *, child_session_id: str | None = None, child_summary: Any = None,
                  child_status: str | None = None, tool_call_history: Any = None, duration_ms: int | None = None,
                  **_: Any) -> dict[str, Any] | None:
    order = store.work_order_by_child(child_session_id) if child_session_id else None
    if order is None:
        logger.warning("dealora: a sub-agent stopped that has no work order (session %s)", child_session_id)
        return None
    result = parse_result(child_summary)
    raw = child_summary if isinstance(child_summary, str) else json.dumps(child_summary, ensure_ascii=False, default=str)
    if child_status not in ("completed", "success"):
        status, note, reason = "failed", f"子 agent 没有正常结束（{child_status or '原因不明'}）", "stopped_early"
    elif result is None:
        status, note, reason = "failed", "交回的结果不符合固定格式", "bad_format"
    else:
        status, note, reason = result["status"], None, None
    extra: dict[str, Any] = {}
    touched = _touched.pop(child_session_id or "", set())
    if order.get("company_id") is None and len(touched) == 1:
        extra["company_id"] = next(iter(touched))      # the brief named no company, but the work was about one
    tools = [{"tool": call.get("tool_name"), "status": call.get("status"),
              "targets": (call.get("tool_input") or {}).get("targets")}
             for call in (tool_call_history or []) if isinstance(call, dict)]
    return store.work_order_update(order["id"], status=status, result=result, result_raw=(raw or "")[:20000],
                                   tools=tools[-200:], finished_at=_now(), duration_ms=duration_ms, note=note,
                                   reason=reason, **extra)


def skill_text(skills_dir: Path, skill: str) -> str | None:
    try:
        text = (Path(skills_dir) / skill / "SKILL.md").read_text(encoding="utf-8")
    except OSError:
        return None
    if text.startswith("---"):             # drop the front matter
        parts = text.split("---", 2)
        if len(parts) == 3:
            text = parts[2]
    return text.strip()


def child_context(store: Store, session_id: str, user_message: str, skills_dir: Path, desk: Path | None = None,
                  language: str | None = None) -> str:
    """What the system adds to a sub-agent's first message: the ground rules, where files go, and
    the skill its work order names, in full."""
    order = store.work_order_by_child(session_id) if session_id else None
    if order is None:
        match = ORDER_RE.search(user_message or "")
        order = store.work_order_get(match.group(0)) if match else None
    parts = [PREAMBLE]
    if desk:
        parts.append(f"笔记和文件都放在 Dora 的工作目录 {desk} 里（公司笔记在 companies/，市场笔记在 market/）。"
                     "技能里写的 desk/… 或相对路径，都指这个目录；读写文件时用绝对路径。")
    if language:
        from .messages import BOSS_LANGUAGE, language as known
        parts.append(f"老板会在工作台上看到你每一步的目的（purpose）、交回的结果和你写的公司笔记：这些都用"
                     f"{BOSS_LANGUAGE[known(language)]}，公司写名字，不写工具名、命令、文件路径和内部编号。"
                     "给客户的邮件跟对方的语言走。")
    if order:
        parts.append(f"你的派工单编号：{order['id']}")
        if order.get("skill"):
            text = skill_text(skills_dir, order["skill"])
            if text:
                parts.append(f"【技能 {order['skill']} 的执行说明】（系统自动附上，照着做）\n{text}")
    return "\n\n".join(parts)
