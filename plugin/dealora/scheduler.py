"""The scheduler: one background thread in the gateway process that keeps the employee fed.

Every tick it starts a read of the owner's mailbox when one is due, turns due reminders into
inbox events, runs the periodic checks (companies without a next step, sub-agents that went
quiet, prospects running low, idle time, spend), reconciles the event in flight against
Hermes's own queue, and feeds the next event.

The Engine holds the logic and is driven by tests with a fake bridge and clock; start()
wraps it in the thread, guarded so that only `hermes gateway run` starts it, once per machine.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

from . import inbox, messages, notifier, pause, spend
from .clock import TZ
from .llm import pricing
from .store import Store, parse_iso

logger = logging.getLogger(__name__)

TICK_SECONDS = 10
SWEEP_SECONDS = 300
RETRY_SECONDS = 300                 # what did not reach the boss's phone is tried again this often
LOST_DELIVERY_SECONDS = 120        # delivered but never seen in Hermes's queue
STUCK_MINUTES = 90                 # in flight this long with no turn running: give the attempt up
PROSPECT_SKILLS = ("find-companies", "research-company", "find-contact", "market-research")
REVIEW_TITLE = "每日复盘"

_thread: threading.Thread | None = None
_lock_handle: Any = None


class Engine:
    def __init__(self, store: Store, bridge: Any, home: Path, setting: Callable[[str], Any],
                 now: Callable[[], datetime] | None = None, worklog: Callable[[], None] | None = None,
                 mail: Callable[[], Any] | None = None):
        self.store, self.bridge, self.home, self.setting = store, bridge, Path(home), setting
        self.now = now or (lambda: datetime.now(TZ))
        self.write_worklog = worklog
        self.read_mail = mail          # starts a read of the owner's mailbox when one is due (mailer.kick)
        self._last: dict[str, float] = {}
        self.problems: list[str] = []
        self._unpriced: list[str] = []  # models in use that nobody has a price for (spend.totals)

    # ---------- helpers ----------

    def _iso(self, delta_minutes: float = 0) -> str:
        return (self.now() + timedelta(minutes=delta_minutes)).isoformat(timespec="seconds")

    def _every(self, name: str, seconds: float) -> bool:
        stamp = self.now().timestamp()
        if stamp - self._last.get(name, 0) < seconds:
            return False
        self._last[name] = stamp
        return True

    def _age_seconds(self, iso_value: str | None) -> float:
        if not iso_value:
            return 0.0
        return (self.now() - datetime.fromisoformat(iso_value)).total_seconds()

    def main_session(self) -> str | None:
        known = self.store.meta_get("main_session_id")
        current = self.bridge.current_main_session(self.home, known)
        if current and current != known:
            self.store.meta_set("main_session_id", current)
        return current

    def main_busy(self) -> bool:
        """Something is queued or running in the main session (a turn of hers, the boss's message,
        a sub-agent's result)."""
        session = self.main_session()
        if session:
            pending = self.bridge.open_admissions(self.home, session)
            if pending is not None:
                return bool(pending)
        return self.store.turn_running() is not None

    # ---------- boot ----------

    def boot(self) -> None:
        """After a (re)start: nothing from the dead process is running any more."""
        self.problems = self.bridge.self_check(self.home)
        self.store.meta_set("scheduler_problems", "; ".join(self.problems))
        self._recover_cut_turn(self.store.turn_running())
        self.store.turns_close_stale()
        self._name_shutdown_interruptions()
        lost = self.store.work_orders_running()
        for order in lost:
            self.store.work_order_update(order["id"], status="lost", finished_at=self._iso(),
                                         note="网关重启时它还在跑，已中断", reason="restart")
        if lost:
            inbox.worker_problem(self.store, lost, "网关重启了，下面这些子 agent 被中断，没有交回结果")
        self.ensure_review()
        self.store.meta_set("scheduler_started_at", self._iso())
        # Every start is kept, so a report can show how fast she picked up after each restart.
        starts = json.loads(self.store.meta_get("scheduler_starts", "[]") or "[]")
        self.store.meta_set("scheduler_starts", json.dumps((starts + [self._iso()])[-50:]))
        logger.info("dealora: scheduler booted (lost work orders: %d, problems: %s)", len(lost), self.problems or "none")

    def _name_shutdown_interruptions(self) -> None:
        """Sub-agents the runtime stopped while the gateway shut down end as "interrupted", the same
        status as a job someone stops by hand, so they would read as stopped early. Those that ended
        in the dead process's last moments (from its last heartbeat on) were the restart."""
        beat = self.store.meta_get("scheduler_heartbeat")
        if not beat:
            return
        since = parse_iso(beat) - timedelta(seconds=30)
        for order in self.store.work_order_list(status="failed", limit=50):
            if (order.get("reason") == "stopped_early" and "（interrupted）" in (order.get("note") or "")
                    and order.get("finished_at") and parse_iso(order["finished_at"]) >= since):
                self.store.work_order_update(order["id"], reason="restart", note="网关重启时它还在跑，已中断")

    def _recover_cut_turn(self, turn: dict[str, Any] | None) -> None:
        """The turn the dead process was in the middle of. An inbox event comes back by itself
        (reconcile requeues it), the boss's words from their phone included; the boss's message in the
        workbench and a sub-agent's results would otherwise be lost."""
        if turn is None:
            return
        if turn["origin"] == "boss" and not turn.get("inbox_id") and (turn.get("preview") or "").strip():
            question = self.store.boss_question_add(
                turn["preview"], source="detected", turn_id=turn["turn_id"],
                context="网关重启打断了这一轮，这句话你可能没答完（这里只记了开头，完整的话在对话记录里）")
            if not question.get("inbox_id"):
                inbox.boss_followup(self.store, question)
        elif turn["origin"] == "worker_result":
            import re
            dispatches = set(re.findall(r"deleg_[0-9A-Za-z]+", turn.get("preview") or ""))
            orders = [o for o in self.store.work_order_list(limit=50)
                      if o["delegation_id"] in dispatches and not o["problem_event"]]
            if orders:
                inbox.worker_problem(self.store, orders, "下面这些子 agent 的结果送到时网关重启了，你当时没来得及处理完")

    def recover_lost_turns(self) -> None:
        """A turn cut by a gateway crash blocks the main session until it is acknowledged."""
        session = self.main_session()
        lost = self.bridge.lost_turns(self.home, session) if session else None
        if not lost or not self._every("discard", 60):
            return
        answer = self.bridge.discard_lost_turns(self.home, session)
        if answer.get("ok"):
            logger.warning("dealora: acknowledged %d turn(s) lost in a gateway crash; the main session runs again", len(lost))
        else:
            logger.error("dealora: could not acknowledge lost turns, the main session stays blocked: %s", answer.get("error"))
        self.store.meta_set("lost_turns_note", "" if answer.get("ok") else
                            f"a turn cut by a gateway crash blocks her main session, and acknowledging it failed: {answer.get('error')}")

    def ensure_review(self) -> None:
        """The daily review is a recurring reminder owned by the system."""
        if any(item["kind"] == "recurring" and item["title"] == REVIEW_TITLE for item in self.store.agenda_list()):
            return
        from .ops_store import next_occurrence
        clock = str(self.setting("review_time") or "18:00")
        due = next_occurrence(f"daily@{clock}", self.now()).isoformat(timespec="seconds")
        self.store.agenda_add(REVIEW_TITLE, due, kind="recurring", recur=f"daily@{clock}", skill="daily-review",
                              created_by="system", note="系统每天定时提醒")

    def move_review(self, clock: str) -> None:
        """The boss changed the daily report time: the system's recurring reminder moves with it."""
        from .ops_store import next_occurrence
        due = next_occurrence(f"daily@{clock}", self.now()).isoformat(timespec="seconds")
        with self.store.connect() as db:
            db.execute("UPDATE agenda SET recur = ?, due_at = ?, updated_at = ? WHERE kind = 'recurring' AND title = ?"
                       " AND status IN ('open', 'due')", (f"daily@{clock}", due, self._iso(), REVIEW_TITLE))
        self.ensure_review()

    # ---------- one tick ----------

    def tick(self) -> None:
        self.store.meta_set("scheduler_heartbeat", self._iso())
        if self.problems:
            return                         # the bridge is broken: feeding would be blind
        spend = self.refresh_spend() if self._every("spend", 60) else self.spend_state()
        self.recover_lost_turns()
        if self.read_mail:
            try:
                self.read_mail()           # in its own thread: a slow mail server never holds up the tick
            except Exception:
                logger.warning("dealora: could not start reading mail", exc_info=True)
        self.reconcile()
        self.promote_agenda()
        self.check_decisions()
        if self._every("sweep", SWEEP_SECONDS):
            self.sweep()
        self.check_idle()
        self.feed(capped=bool(spend.get("capped")))
        if self._every("phone", RETRY_SECONDS):
            try:
                notifier.retry(self.store)
            except Exception:
                logger.warning("dealora: retrying the boss's phone failed", exc_info=True)
        if self.write_worklog and self._every("worklog", 600):
            try:
                self.write_worklog()
            except Exception:
                logger.warning("dealora: worklog write failed", exc_info=True)

    # ---------- spend ----------

    def spend_state(self) -> dict[str, Any]:
        """Today's spend in the boss's currency against the cap (spend.state)."""
        day = self.now().strftime("%Y-%m-%d")
        return spend.state(day, self.store.spend_day(day), self.setting, self._unpriced)

    def refresh_spend(self) -> dict[str, Any]:
        """Price every model call recorded so far and move today's figure on."""
        rows = self.bridge.usage_rows(self.home)
        day = self.now().strftime("%Y-%m-%d")
        if rows is not None:
            totals = spend.totals(rows, override=self.setting("model_price"), catalog=pricing.load_catalog(self.home))
            self.store.spend_update(day, totals["usd"], tokens=totals["tokens"], pricing=totals["pricing"])
            self._unpriced = totals["unpriced"]
        state = self.spend_state()
        if state["unpriced"] and not state["cap_tokens"]:
            try:
                spend.tell_unpriced(self.store, state["unpriced"], self.setting("language"))
            except Exception:
                logger.warning("dealora: could not tell the boss about a model with no price", exc_info=True)
        if state["capped"] and self.store.spend_mark_capped(day):
            logger.warning("dealora: daily spend cap reached (%s)", state["text"])
        return state

    # ---------- agenda → inbox ----------

    def promote_agenda(self) -> None:
        due = self.store.agenda_take_due(self._iso(), limit=20)
        review = [item for item in due if item["kind"] == "recurring" and item["title"] == REVIEW_TITLE]
        if review and not self.store.inbox_has_open("daily_review"):
            inbox.daily_review(self.store, review[0], self.now().strftime("%Y-%m-%d"))
        rest = [item for item in due if item not in review]
        if rest and not self.store.inbox_has_open("agenda_due"):
            inbox.agenda_due(self.store, rest[:5])     # one small batch at a time, never a flood

    def check_decisions(self) -> None:
        """A question to the boss whose deadline has passed unanswered: she is told once, and acts
        on the default she named when she asked."""
        for decision in self.store.decisions_past_deadline(self._iso()):
            event = inbox.decision_due(self.store, decision)
            self.store.decision_mark_expired(decision["id"], event["id"])

    # ---------- periodic checks ----------

    def sweep(self) -> None:
        self.check_next_steps()
        self._sweep_workers()
        self._sweep_prospects()

    def check_next_steps(self, company_ids: list[int] | None = None, grace_minutes: int = 10) -> None:
        """Enforced rule: every company being worked has a next step. The sweep checks all of them;
        the end of a turn checks the ones that turn touched (*company_ids*), without the grace period."""
        missing = self.store.companies_missing_next_step(grace_minutes=grace_minutes, company_ids=company_ids)
        nudges = json.loads(self.store.meta_get("next_step_nudges", "{}") or "{}")
        if company_ids is None:            # a full check: forget companies that are fine again
            nudges = {key: n for key, n in nudges.items() if int(key) in {c["id"] for c in missing}}
        if missing and not self.store.inbox_has_open("missing_next_step"):
            again, escalate = [], []
            for company in missing:
                (escalate if nudges.get(str(company["id"]), 0) >= 2 else again).append(company)
            language = self.setting("language")
            for company in escalate:       # reminded twice already: stop nagging her, ask the boss
                self.store.decision_add(
                    messages.text("no_next_step.title", language, company=company["name"]),
                    messages.text("no_next_step.detail", language), company_id=company["id"], source="system",
                    options=messages.text("no_next_step.options", language))
                nudges.pop(str(company["id"]), None)
            if again:
                batch = again[:8]
                inbox.missing_next_step(self.store, batch)
                for company in batch:
                    nudges[str(company["id"])] = nudges.get(str(company["id"]), 0) + 1
        self.store.meta_set("next_step_nudges", json.dumps(nudges))

    def _sweep_workers(self) -> None:
        overdue_after = float(self.setting("worker_overdue_minutes")) * 60
        overdue = [o for o in self.store.work_orders_running()
                   if not o["problem_event"] and self._age_seconds(o["created_at"]) > overdue_after]
        if overdue:
            inbox.worker_problem(self.store, overdue, f"下面这些子 agent 已经跑了超过 {int(overdue_after // 60)} 分钟还没交回结果")
        unseen = [o for o in self.store.work_order_list(status=("failed", "lost"), limit=20)
                  if not o["acknowledged"] and not o["problem_event"] and self._age_seconds(o["finished_at"]) > 300]
        if unseen:
            inbox.worker_problem(self.store, unseen, "下面这些子 agent 失败了，结果还没有到你手上")

    def _sweep_prospects(self) -> None:
        low_water = int(float(self.setting("low_water")))
        ready = self.store.ready_to_email_count()
        if ready >= low_water or self.store.inbox_has_open("prospects_low"):
            return
        if any(o["skill"] in PROSPECT_SKILLS for o in self.store.work_orders_running()):
            return                         # she is already on it
        last = self.store.inbox_last("prospects_low")
        if last and self._age_seconds(last["created_at"]) < 2 * 3600:
            return
        inbox.prospects_low(self.store, ready, self.store.stage_counts().get("new", 0), low_water)

    def check_idle(self) -> None:
        minutes = float(self.setting("idle_minutes"))
        counts = self.store.inbox_counts()
        if counts.get("pending") or counts.get("delivered") or counts.get("running"):
            return
        if self.store.work_orders_running() or self.store.turn_running():
            return
        last_turn = self.store.turn_last()
        marks = [self.store.meta_get("scheduler_started_at"), last_turn and (last_turn["ended_at"] or last_turn["started_at"]),
                 (self.store.inbox_last("idle") or {}).get("created_at")]
        marks = [mark for mark in marks if mark]
        if not marks:                      # nothing to measure from yet: start counting now
            self.store.meta_set("scheduler_started_at", self._iso())
            return
        quiet = min(self._age_seconds(mark) for mark in marks)
        if quiet >= minutes * 60:
            inbox.idle(self.store, int(minutes))

    # ---------- the event in flight ----------

    def reconcile(self) -> None:
        """Compare our in-flight event with Hermes's queue; the turn-end hook usually got there first."""
        for event in self.store.inbox_in_flight():
            entry = self.bridge.admission(self.home, event["delivery_id"])
            age = self._age_seconds(event["delivered_at"])
            if entry is None:
                if age > LOST_DELIVERY_SECONDS:
                    inbox.fail_attempt(self.store, event["id"], "送进去以后在主会话的队列里找不到")
            elif entry["status"] == "terminal":
                if entry.get("outcome") == "completed":
                    inbox.settle(self.store, event["id"])
                else:
                    inbox.fail_attempt(self.store, event["id"], f"这一轮没有正常结束（{entry.get('outcome') or '原因不明'}）")
            elif age > STUCK_MINUTES * 60 and self.store.turn_running() is None:
                inbox.fail_attempt(self.store, event["id"], f"排进主会话 {STUCK_MINUTES} 分钟仍没有处理完")

    # ---------- feeding ----------

    def _overtaken(self, event: dict[str, Any]) -> bool:
        """A "sub-agent needs you" event is pointless once the results it is about have reached her
        anyway (Hermes delivers a result itself, also after a restart). Drop it instead of feeding it."""
        if event["kind"] != "worker_problem":
            return False
        ids = (event.get("payload") or {}).get("work_order_ids") or []
        orders = [self.store.work_order_get(order_id) for order_id in ids]
        if not ids or not all(order and order.get("acknowledged") for order in orders):
            return False
        self.store.inbox_cancel(event["id"], "这些子 agent 的结果已经到她手上了")
        logger.info("dealora: dropped event #%s (worker_problem): its results reached her already", event["id"])
        return True

    def feed(self, capped: bool = False) -> dict[str, Any] | None:
        """Hand over at most one event. Returns it when one was delivered."""
        if self.store.inbox_in_flight():
            return None
        if pause.since(self.store):        # the boss paused her: only their own words get through
            event = self.store.inbox_next(kinds=pause.FED)
        else:
            event = self.store.inbox_next(kinds=inbox.AT_CAP if capped else inbox.URGENT)
            if event is None and not self.main_busy():
                event = self.store.inbox_next(kinds=inbox.AT_CAP_WHEN_IDLE if capped else inbox.ROUTINE)
        if event is None:
            return None
        if self._overtaken(event):
            return None                    # dropped; the next tick picks the next one
        event = inbox.gather(self.store, event)
        attempt = event["attempts"] + 1
        delivery = inbox.delivery_id(self.store, event, attempt)
        answer = self.bridge.deliver(self.home, inbox.render(event), delivery)
        if answer.get("ok"):
            self.store.inbox_mark_delivered(event["id"], delivery)
            if answer.get("session_id"):
                self.store.meta_set("main_session_id", answer["session_id"])
            logger.info("dealora: fed event #%s (%s, attempt %d)", event["id"], event["kind"], attempt)
            return event
        if answer.get("retry"):
            if self._every("deliver-warning", 120):
                logger.info("dealora: main session not ready for event #%s yet: %s", event["id"], answer.get("error"))
            return None
        self.store.inbox_mark_delivered(event["id"], delivery)       # a refused delivery uses up the attempt
        inbox.fail_attempt(self.store, event["id"], f"主会话拒收：{answer.get('error')}")
        return None


def heartbeat_age(store: Store) -> float | None:
    """Seconds since the scheduler last ticked; None if it never has."""
    stamp = store.meta_get("scheduler_heartbeat")
    if not stamp:
        return None
    return (datetime.now(TZ) - datetime.fromisoformat(stamp)).total_seconds()


def _lock_exclusive(handle: Any) -> None:
    """Hold the scheduler lock for the life of the process, without waiting: OSError when another
    process has it. flock on macOS and Linux; on Windows, which has no fcntl, a lock on the file's
    first byte."""
    if os.name == "nt":
        import msvcrt
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)


def start(engine: Engine, lock_path: Path) -> str:
    """Start the scheduler thread unless this is not the gateway, or another process already runs it."""
    global _thread, _lock_handle
    if _thread is not None and _thread.is_alive():
        return "already running"
    if not engine.bridge.is_gateway_process():
        return "not the gateway process"
    if _lock_handle is None:
        handle = open(lock_path, "a+", encoding="utf-8")
        try:
            _lock_exclusive(handle)
        except OSError:
            handle.close()
            return "another process holds the scheduler lock"
        _lock_handle = handle

    def run() -> None:
        try:
            engine.boot()
        except Exception:
            logger.exception("dealora: scheduler boot failed")
        while True:
            try:
                engine.tick()
            except Exception:
                logger.exception("dealora: scheduler tick failed")
            time.sleep(TICK_SECONDS)

    _thread = threading.Thread(target=run, daemon=True, name="dealora-scheduler")
    _thread.start()
    return "started"


def ensure_alive(engine: Engine, lock_path: Path) -> None:
    """Called at the end of every main-session turn: restart the thread if it died."""
    if _thread is not None and not _thread.is_alive():
        logger.warning("dealora: scheduler thread died, restarting")
        start(engine, lock_path)
