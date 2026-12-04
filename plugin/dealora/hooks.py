"""Hooks: where the system watches and steers the employee, outside the model.

Main session, every turn:
- pre_llm_call   works out what opened the turn (one of our inbox events, the boss, a sub-agent's
                 result), records it, and attaches the current state summary to the message.
- post_llm_call  notices a boss interjection and whether she kept working after answering it.
- on_session_end (fires per turn) settles or requeues the inbox event, raises the follow-ups the
                 rules require, and checks the scheduler thread is alive.

Every tool call, main session and sub-agents: pre_tool_call applies the guardrails and the
delegation rules; post_tool_call records dispatches and which companies a turn touched.

Sub-agents: subagent_start / subagent_stop keep the work order; a sub-agent's first message
gets the ground rules and its skill.

pre_gateway_dispatch turns the simulator's reply webhook into an inbox event.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from . import core, delegation, guards, hermes_bridge, inbox, scheduler, schemas, worklog
from .core import store

logger = logging.getLogger(__name__)

REPLY_MARKER = "DEALORA_EMAIL_REPLY"
_EVENT_HEADER = re.compile(r"^【事件 #(\d+)｜")
_STEER_CLOSE = "[/OUT-OF-BAND USER MESSAGE]"
# She put the boss off instead of answering: "稍等", "做完回你"...
_DEFER = re.compile(r"稍等|稍后|等一下|等一会|等会儿?|回头再?|晚点|一会儿?(再|就)?(回|答|告诉|说)"
                    r"|(做|忙|处理|弄|搞|查)完.{0,12}(回|答|告诉|说|汇报)")

# Per running main-session turn: {"orders": [...], "answer_later": bool, "steers": [...]}.
_turns: dict[str, dict[str, Any]] = {}
_new_orders: list[str] = []        # work orders dispatched since the last reply shown to the boss


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(part.get("text") or "") for part in content if isinstance(part, dict))
    return str(content or "")


def _is_child(session_id: str = "", platform: str = "", parent_session_id: Any = None) -> bool:
    if platform == "subagent" or parent_session_id or core.in_child():
        return True
    return bool(session_id) and store().work_order_by_child(session_id) is not None


def main_session() -> str | None:
    s = store()
    known = s.meta_get("main_session_id")
    if not known:
        known = hermes_bridge.main_session_id(core.hermes_home())
        if known:
            s.meta_set("main_session_id", known)
    return known


def _is_main(session_id: str) -> bool:
    main = main_session()
    return bool(main and session_id and (session_id == main or session_id.endswith(":" + main)))


def _spend() -> dict[str, Any]:
    engine = core.engine()
    try:
        return engine.spend_state() if engine else {}
    except Exception:
        logger.debug("dealora: spend state unavailable", exc_info=True)
        return {}


# ---------------------------------------------------------------- turn start

def _classify(history: list[Any], text: str) -> tuple[str, dict[str, Any] | None]:
    """What opened this turn: ("event", row) for one of our inbox events, else "worker_result",
    "boss", or "other" (some other system notification)."""
    last = next((m for m in reversed(history) if isinstance(m, dict) and m.get("role") == "user"), {})
    message_id = last.get("platform_message_id")
    message_id = message_id if isinstance(message_id, str) else ""
    internal = last.get("display_kind") == "internal_notification" or message_id.startswith('["plugin"')
    event = None
    if message_id.startswith(hermes_bridge.DELIVERY_PREFIX):
        event = store().inbox_by_delivery(message_id[len(hermes_bridge.DELIVERY_PREFIX):])
    if event is None and internal:
        header = _EVENT_HEADER.match(text.lstrip())
        if header:
            event = store().inbox_get(int(header.group(1)))
    if event is not None:
        return "event", event
    try:
        origin = core.ctx().turn_origin()
    except Exception:
        origin = None
    if origin == "delegation_result" or text.lstrip().startswith(delegation.RESULT_MARK):
        return "worker_result", None
    return ("other" if internal else "boss"), None


def pre_llm_call(session_id: str = "", user_message: Any = "", conversation_history: list | None = None,
                 is_first_turn: bool = False, platform: str = "", parent_session_id: Any = None,
                 turn_id: str = "", **kwargs: Any) -> dict[str, Any] | None:
    try:
        text = _text(user_message)
        if _is_child(session_id, platform, parent_session_id):
            if not is_first_turn:
                return None
            return {"context": delegation.child_context(store(), session_id, text, core.skills_dir(), core.desk())}
        s = store()
        core.refresh_settings()            # a settings change takes effect from the next turn
        if turn_id and _is_main(session_id):
            origin, event = _classify(conversation_history or [], text)
            if event is not None:
                s.inbox_mark_running(event["id"], turn_id)
            arrived = delegation.results_arrived(s, text) if origin == "worker_result" else []
            s.turn_start(turn_id, session_id=session_id, origin=origin, inbox_id=event["id"] if event else None,
                         preview=event["title"] if event else text)
            for company_id in arrived:     # a sub-agent worked on these: she must leave each a next step this turn
                s.turn_touch_company(turn_id, company_id)
            if len(_turns) > 50:
                _turns.clear()
            _turns[turn_id] = {"orders": [], "answer_later": False, "steers": []}
        return {"context": worklog.state_summary(
            s, core.now(), _spend(), max_workers=int(core.number("max_workers")),
            low_water=int(core.number("low_water")), problems=s.meta_get("scheduler_problems") or None,
            desk=core.desk(), send_window=str(core.setting("send_window", "always")))}
    except Exception:
        logger.exception("dealora: pre_llm_call failed")
        return None


# ---------------------------------------------------------------- boss interjections

def _is_steer(message: Any) -> bool:
    return (isinstance(message, dict) and message.get("role") == "user"
            and (message.get("display_kind") == "steer" or _text(message.get("content")).lstrip().startswith(inbox.STEER_MARK)))


def find_steers(history: list[Any], final_response: str = "") -> list[dict[str, Any]]:
    """The boss's interjections in the turn that just ran: what was said, what she answered right
    after, and whether she went on working (made another tool call) afterwards."""
    start = 0
    for index in range(len(history) - 1, -1, -1):
        message = history[index]
        if isinstance(message, dict) and message.get("role") == "user" and not _is_steer(message):
            start = index
            break
    steers = []
    for index in range(start + 1, len(history)):
        if not _is_steer(history[index]):
            continue
        body = _text(history[index].get("content")).strip()
        body = body.split("\n", 1)[1] if "\n" in body else ""
        after = [m for m in history[index + 1:] if isinstance(m, dict) and m.get("role") == "assistant"]
        reply = next((_text(m.get("content")) for m in after if _text(m.get("content")).strip()), "") or final_response
        steers.append({"text": body.replace(_STEER_CLOSE, "").strip(), "reply": reply,
                       "continued": any(m.get("tool_calls") for m in after)})
    return steers


def post_llm_call(assistant_response: Any = "", conversation_history: list | None = None, turn_id: str = "",
                  **kwargs: Any) -> None:
    state = _turns.get(turn_id)
    if state is None:
        return
    try:
        steers = find_steers(conversation_history or [], _text(assistant_response))
        if steers:
            state["steers"] = steers
            store().turn_mark_steered(turn_id)
    except Exception:
        logger.exception("dealora: post_llm_call failed")


# ---------------------------------------------------------------- turn end

def on_session_end(session_id: str = "", completed: bool = False, failed: bool = False, interrupted: bool = False,
                   turn_exit_reason: Any = None, turn_id: str = "", **kwargs: Any) -> None:
    try:
        s = store()
        turn = s.turn_get(turn_id) if turn_id else None
        if turn is None or turn["ended_at"]:
            return                         # not a turn of the main session
        outcome = "interrupted" if interrupted else "completed" if completed and not failed else "failed"
        turn = s.turn_end(turn_id, outcome=outcome, exit_reason=str(turn_exit_reason or "")[:200])
        state = _turns.pop(turn_id, {})
        event = s.inbox_get(turn["inbox_id"]) if turn["inbox_id"] else None
        if event is not None:
            if outcome == "completed":
                inbox.settle(s, event["id"])
            else:
                inbox.fail_attempt(s, event["id"], "上次被老板叫停了" if outcome == "interrupted" else "上次这一轮出错中断了")

        steers = state.get("steers") or []
        if steers and outcome == "completed":
            # She answered the boss and the turn ended there: what she was doing may be unfinished.
            if not steers[-1]["continued"] and turn["origin"] in ("event", "worker_result"):
                inbox.steer_resume(s, turn, event["title"] if event else "子 agent 交回的结果")
            # She put the boss off without recording it: record it for her.
            if not state.get("answer_later"):
                for steer in steers:
                    if steer["text"] and _DEFER.search(steer["reply"] or ""):
                        s.boss_question_add(steer["text"], source="detected", turn_id=turn_id,
                                            context=event["title"] if event else turn.get("preview"))
        for question in s.boss_questions_open():
            if not question["inbox_id"]:
                inbox.boss_followup(s, question)

        engine = core.engine()
        if engine is not None:
            if turn.get("companies"):
                engine.check_next_steps(company_ids=list(turn["companies"]), grace_minutes=0)
            scheduler.ensure_alive(engine, core.data_dir() / "scheduler.lock")
    except Exception:
        logger.exception("dealora: on_session_end failed")


# ---------------------------------------------------------------- tool calls

def pre_tool_call(tool_name: str = "", args: dict | None = None, session_id: str = "", turn_id: str = "",
                  tool_call_id: str = "", **kwargs: Any) -> dict[str, Any] | None:
    try:
        args = args or {}
        child = _is_child(session_id)
        if child and (tool_name in schemas.DORA_ONLY or tool_name == "delegate_task"):
            guards.log_blocked(core.data_dir(), tool_name, args, "子 agent 用了只有 Dora 能用的工具", child=True,
                               session_id=session_id)
            return {"action": "block", "message": (
                "这个工具只有 Dora 能用：子 agent 不能改日程、不能向老板提问、不能再派子 agent。"
                "把你的建议写进结果的 next_step_suggestion 或 needs_dora，由 Dora 决定。")}
        reason = guards.check(tool_name, args, core.hermes_home())
        if reason:
            guards.log_blocked(core.data_dir(), tool_name, args, reason, child=child, session_id=session_id)
            return {"action": "block", "message": reason}
        if tool_name == "delegate_task":
            verdict = delegation.before_dispatch(
                store(), args, tool_call_id=tool_call_id, turn_id=turn_id or None,
                max_workers=int(core.number("max_workers")), capped=bool(_spend().get("capped")),
                skills_dir=core.skills_dir())
            why = verdict.pop("why", None) if verdict else None
            if why:                 # a refused dispatch is counted with the other refusals
                guards.log_blocked(core.data_dir(), tool_name, args, why, child=child, session_id=session_id)
            return verdict
    except Exception:
        logger.exception("dealora: pre_tool_call failed open for %s", tool_name)
    return None


def _touched_company(tool_name: str, args: dict[str, Any]) -> int | None:
    s = store()
    if args.get("company") not in (None, ""):
        company = s.get_company(args["company"])
        return company["id"] if company else None
    if tool_name.startswith("email_") and args.get("email_id") not in (None, ""):
        try:
            email = s.get_email(int(args["email_id"]))
        except (TypeError, ValueError):
            return None
        return email["company_id"] if email else None
    return None


def post_tool_call(tool_name: str = "", args: dict | None = None, result: Any = "", session_id: str = "",
                   turn_id: str = "", tool_call_id: str = "", **kwargs: Any) -> None:
    try:
        args = args or {}
        state = _turns.get(turn_id)
        if tool_name == "delegate_task" and not _is_child(session_id):
            order_id = delegation.after_dispatch(store(), args, result, tool_call_id=tool_call_id)
            if order_id:
                _new_orders.append(order_id)
                if state is not None:
                    state["orders"].append(order_id)
        elif tool_name == "answer_later" and state is not None:
            state["answer_later"] = True
        if state is not None and tool_name.startswith(("company_", "email_")):
            company_id = _touched_company(tool_name, args)
            if company_id is not None:
                store().turn_touch_company(turn_id, company_id)
    except Exception:
        logger.exception("dealora: post_tool_call failed for %s", tool_name)


def transform_llm_output(response_text: str = "", session_id: str = "", **kwargs: Any) -> str | None:
    """Show each sub-agent dispatched this turn as a live card in the conversation
    (::task{id="…"} is the workbench's sub-agent card), without relying on the model to write it."""
    if not _new_orders or _is_child(session_id):
        return None
    orders = list(dict.fromkeys(_new_orders))
    _new_orders.clear()
    missing = [order for order in orders if f'::task{{id="{order}"}}' not in (response_text or "")]
    if not missing:
        return None
    # One paragraph per directive: the renderer only claims a directive in a text-only paragraph.
    lines = "\n\n".join(f'::task{{id="{order}"}}' for order in missing)
    return f"{(response_text or '').rstrip()}\n\n{lines}"


# ---------------------------------------------------------------- sub-agents

def subagent_start(**kwargs: Any) -> None:
    try:
        delegation.child_started(store(), **kwargs)
    except Exception:
        logger.exception("dealora: subagent_start failed")


def subagent_stop(**kwargs: Any) -> None:
    try:
        delegation.child_stopped(store(), **kwargs)
    except Exception:
        logger.exception("dealora: subagent_stop failed")


# ---------------------------------------------------------------- prospect replies (webhook)

def pre_gateway_dispatch(event: Any = None, **kwargs: Any) -> dict[str, Any] | None:
    text = getattr(event, "text", "") or ""
    if REPLY_MARKER not in text[:200]:
        return None
    match = re.search(r"email_id=(\d+)", text)
    if not match:
        return {"action": "skip", "reason": "dealora: reply webhook without email_id"}
    try:
        queued = inbox.reply_arrived(store(), int(match.group(1)))
        logger.info("dealora: reply email #%s -> inbox event #%s%s", match.group(1), queued and queued["id"],
                    " (already queued)" if queued and queued.get("duplicate") else "")
    except Exception:
        logger.exception("dealora: could not queue reply email #%s", match.group(1))
    return {"action": "skip", "reason": "dealora: reply queued in the inbox"}


HOOKS = {
    "pre_llm_call": pre_llm_call,
    "post_llm_call": post_llm_call,
    "on_session_end": on_session_end,
    "pre_tool_call": pre_tool_call,
    "post_tool_call": post_tool_call,
    "transform_llm_output": transform_llm_output,
    "subagent_start": subagent_start,
    "subagent_stop": subagent_stop,
    "pre_gateway_dispatch": pre_gateway_dispatch,
}
