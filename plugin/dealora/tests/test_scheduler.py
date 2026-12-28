"""The scheduler engine, driven by a fake Hermes bridge and a fake clock."""

import json
from datetime import datetime, timedelta

import pytest

from dealora import inbox, ops_store
from dealora.core import DEFAULTS
from dealora.clock import TZ
from dealora.ops_store import MAX_ATTEMPTS
from dealora.scheduler import LOST_DELIVERY_SECONDS, REVIEW_TITLE, Engine


class Clock:
    def __init__(self):
        self.t = datetime.now(TZ).replace(hour=10, minute=0, second=0, microsecond=0)

    def now(self):
        return self.t

    def advance(self, minutes=0, seconds=0):
        self.t += timedelta(minutes=minutes, seconds=seconds)

    def iso(self, minutes=0):
        return (self.t + timedelta(minutes=minutes)).isoformat(timespec="seconds")


class FakeBridge:
    """Stands in for hermes_bridge: remembers deliveries, lets a test end them."""

    def __init__(self):
        self.delivered, self.admissions, self.open = [], {}, []
        self.cost, self.problems, self.answer, self.session, self.discards = 0.0, [], None, "sess-main", 0
        self.tokens = 0

    def is_gateway_process(self):
        return True

    def self_check(self, home):
        return list(self.problems)

    def deliver(self, home, text, delivery_id):
        if self.answer is not None:
            return self.answer
        if delivery_id not in self.admissions:      # Hermes runs a delivery id once
            self.delivered.append((text, delivery_id))
            self.admissions[delivery_id] = {"seq": len(self.delivered), "status": "queued", "outcome": None,
                                            "target_session_id": self.session}
        return {"ok": True, "status": "queued", "session_id": self.session}

    def admission(self, home, delivery_id):
        return self.admissions.get(delivery_id)

    def open_admissions(self, home, session_id):
        return list(self.open)

    def main_session_id(self, home):
        return self.session

    def current_main_session(self, home, known):
        return known or self.session

    def usage_rows(self, home):
        # One model nobody has a price for, so the runtime's own estimate (self.cost) is what counts.
        return [{"model": "test-model", "provider": "test", "base_url": "", "input": self.tokens, "output": 0,
                 "cache_read": 0, "cache_write": 0, "runtime_usd": self.cost}]

    def lost_turns(self, home, session_id):
        return [{"seq": row["seq"], "admission_id": f"adm-{row['seq']}", "request_id": f"bot:{delivery}"}
                for delivery, row in self.admissions.items() if row["status"] == "unknown"]

    def discard_lost_turns(self, home, session_id):
        self.discards += 1
        for row in self.admissions.values():
            if row["status"] == "unknown":
                row.update(status="terminal", outcome="discarded")
        return {"ok": True, "output": "Discarded"}

    def finish(self, outcome="completed"):
        """End the delivery that is in flight."""
        text, delivery_id = self.delivered[-1]
        self.admissions[delivery_id].update(status="terminal", outcome=outcome)
        return text


@pytest.fixture
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(ops_store, "_clock", clock.now)
    return clock


@pytest.fixture
def bridge():
    return FakeBridge()


@pytest.fixture
def settings():
    return {**DEFAULTS, "low_water": 0}       # prospects check off unless a test turns it on


@pytest.fixture
def engine(store, bridge, clock, settings, tmp_path):
    return Engine(store, bridge, tmp_path, lambda key: settings[key], now=clock.now)


def kinds_fed(bridge):
    return [text.split("｜")[1].split("】")[0] for text, _ in bridge.delivered]


def old(store, company_id, clock, minutes=30):
    with store.connect() as db:
        db.execute("UPDATE companies SET updated_at = ? WHERE id = ?", (clock.iso(-minutes), company_id))


# ---------- feeding ----------

def test_feeds_one_event_at_a_time_by_priority(engine, store, bridge):
    inbox.add(store, "idle", "空闲", "没事")
    inbox.add(store, "prospects_low", "客户不够", "去找")
    inbox.add(store, "reply", "Acme 回信", "读信")

    engine.tick()
    engine.tick()
    assert kinds_fed(bridge) == ["客户回信"]                 # one in flight, nothing else goes in
    assert bridge.delivered[0][0].startswith("【事件 #3｜客户回信】（系统送达，不是老板的话）")
    assert store.meta_get("main_session_id") == "sess-main"

    bridge.finish()
    engine.tick()
    assert kinds_fed(bridge) == ["客户回信", "客户不够"]
    assert store.inbox_get(3)["status"] == "done"
    bridge.finish()
    engine.tick()
    assert kinds_fed(bridge) == ["客户回信", "客户不够", "空闲"]


def test_what_the_boss_sent_in_a_row_reaches_her_as_one_message(engine, store, bridge):
    # A tapped option, then typed words that change it: she reads both before doing anything, and
    # the boss gets one answer. Another chat is another conversation.
    inbox.boss_message(store, "关于「报价」，我选你给的这一条：「先不给数字」", channel="telegram", chat="777",
                       message_id="decision-6")
    inbox.boss_message(store, "168 元/公斤，月结。\n今天把报价单发出去。", channel="telegram", chat="777", message_id=23)
    inbox.boss_message(store, "Any news?", channel="whatsapp", chat="555", message_id=9)

    engine.tick()
    assert bridge.delivered[0][0] == (
        "【老板在 Telegram 上说】\n关于「报价」，我选你给的这一条：「先不给数字」\n\n168 元/公斤，月结。\n今天把报价单发出去。\n"
        "（你这一轮最后的回复会原样发到老板的 Telegram。上面是老板连着发的 2 条，按先后排；前后说法不一样时以最后一条为准，"
        "拿不准就先问老板，不要两头都照办。）")
    assert store.inbox_get(2)["status"] == "cancelled"
    assert inbox.boss_message(store, "168 元/公斤", channel="telegram", chat="777", message_id=23)["duplicate"]

    bridge.finish("failed")                 # tried again: still as one, still saying so
    engine.tick()
    engine.tick()
    assert bridge.delivered[1][0].endswith("上面是老板连着发的 2 条，按先后排；前后说法不一样时以最后一条为准，"
                                           "拿不准就先问老板，不要两头都照办。）")
    bridge.finish()
    engine.tick()
    engine.tick()
    assert bridge.delivered[2][0] == "【老板在 WhatsApp 上说】\nAny news?\n（你这一轮最后的回复会原样发到老板的 WhatsApp。）"
    assert [e["status"] for e in reversed(store.inbox_list())] == ["done", "cancelled", "delivered"]

def test_a_sub_agent_problem_she_has_already_seen_is_dropped_not_fed(engine, store, bridge):
    seen = store.work_order_add("找公司", "找 5 家")
    store.work_order_update(seen["id"], status="lost", acknowledged=1)
    unseen = store.work_order_add("找联系人", "找邮箱")
    store.work_order_update(unseen["id"], status="lost")
    stale = inbox.worker_problem(store, [store.work_order_get(seen["id"])], "网关重启了")
    live = inbox.worker_problem(store, [store.work_order_get(unseen["id"])], "网关重启了")

    engine.tick()
    engine.tick()
    assert store.inbox_get(stale["id"])["status"] == "cancelled"
    assert store.inbox_get(live["id"])["status"] == "delivered"
    assert kinds_fed(bridge) == ["子 agent 出问题"]


def test_routine_events_wait_for_an_idle_main_session_but_replies_do_not(engine, store, bridge):
    bridge.open = [{"seq": 9, "status": "started", "kind": "person", "delivery_id": None}]
    inbox.add(store, "agenda_due", "日程", "到点了")
    engine.tick()
    assert bridge.delivered == []                          # the boss's turn goes first
    inbox.add(store, "reply", "回信", "读信")
    engine.tick()
    assert kinds_fed(bridge) == ["客户回信"]                # a reply queues behind her current turn
    bridge.finish()
    engine.tick()
    assert kinds_fed(bridge) == ["客户回信"]                # still busy: the routine event keeps waiting
    bridge.open = []
    engine.tick()
    assert kinds_fed(bridge) == ["客户回信", "日程到点"]


def test_failed_turn_is_retried_then_given_up(engine, store, bridge):
    event = inbox.add(store, "reply", "回信", "读信")
    engine.tick()
    for attempt in range(1, MAX_ATTEMPTS):
        bridge.finish("failed")
        engine.tick()                                      # requeued and fed again in the same tick
        assert len(bridge.delivered) == attempt + 1
        assert "这条事件上次没处理完" in bridge.delivered[-1][0]
    assert len({delivery for _, delivery in bridge.delivered}) == MAX_ATTEMPTS      # a new id per attempt
    bridge.finish("failed")
    engine.tick()
    row = store.inbox_get(event["id"])
    assert row["status"] == "failed" and row["attempts"] == MAX_ATTEMPTS
    assert len(bridge.delivered) == MAX_ATTEMPTS           # never fed a fourth time


def test_delivery_id_is_stable_per_attempt(store):
    event = inbox.add(store, "reply", "回信", "读信")
    assert inbox.delivery_id(store, event, 1) == inbox.delivery_id(store, event, 1)
    assert inbox.delivery_id(store, event, 1) != inbox.delivery_id(store, event, 2)
    assert len(inbox.delivery_id(store, event, 1)) == 32


def test_crash_between_delivering_and_recording_does_not_run_the_event_twice(engine, store, bridge):
    event = inbox.add(store, "reply", "回信", "读信")
    bridge.deliver(engine.home, inbox.render(event), inbox.delivery_id(store, event, 1))    # delivered, then we died
    engine.tick()                                          # after the restart the same attempt is sent again
    assert len(bridge.delivered) == 1
    assert store.inbox_get(event["id"])["status"] == "delivered"


def test_delivery_that_never_reached_the_queue_is_sent_again(engine, store, bridge, clock):
    event = inbox.add(store, "reply", "回信", "读信")
    engine.tick()
    bridge.admissions.clear()                              # Hermes has no trace of it
    clock.advance(seconds=LOST_DELIVERY_SECONDS - 30)
    engine.tick()
    assert len(bridge.delivered) == 1                      # not yet: it may just be slow
    clock.advance(seconds=60)
    engine.tick()
    assert len(bridge.delivered) == 2 and store.inbox_get(event["id"])["attempts"] == 2


def test_not_ready_keeps_the_event_pending_and_refusal_uses_the_attempt(engine, store, bridge):
    event = inbox.add(store, "reply", "回信", "读信")
    bridge.answer = {"ok": False, "retry": True, "error": "profile authority is not ready"}
    engine.tick()
    assert store.inbox_get(event["id"])["status"] == "pending" and store.inbox_get(event["id"])["attempts"] == 0
    bridge.answer = {"ok": False, "retry": False, "error": "refused: too long"}
    engine.tick()
    row = store.inbox_get(event["id"])
    assert row["status"] == "pending" and row["attempts"] == 1 and "拒收" in row["note"]


def test_broken_bridge_stops_feeding_but_not_the_heartbeat(engine, store, bridge):
    bridge.problems = ["会话库的 session_admissions 表缺少字段：outcome"]
    inbox.add(store, "reply", "回信", "读信")
    engine.boot()
    engine.tick()
    assert bridge.delivered == []
    assert store.meta_get("scheduler_heartbeat") and "session_admissions" in store.meta_get("scheduler_problems")


# ---------- agenda ----------

def test_due_reminders_arrive_in_batches_of_five(engine, store, bridge, clock):
    for n in range(7):
        store.agenda_add(f"跟进 {n}", clock.iso(-60 + n))
    store.agenda_add("明天的事", clock.iso(24 * 60))
    engine.tick()
    first = store.inbox_last("agenda_due")
    assert len(first["payload"]["agenda_ids"]) == 5 and "下面 5 条日程到点了" in first["body"]
    assert [a["status"] for a in store.agenda_list()].count("due") == 5
    engine.tick()
    assert len(store.inbox_list()) == 1                    # the second batch waits for the first

    store.agenda_reschedule(first["payload"]["agenda_ids"][0], clock.iso(3 * 60), note="对方在休假")
    bridge.finish()
    engine.tick()
    moved = store.agenda_get(first["payload"]["agenda_ids"][0])
    assert moved["status"] == "open" and moved["note"] == "对方在休假"       # her reschedule survives
    assert [store.agenda_get(i)["status"] for i in first["payload"]["agenda_ids"][1:]] == ["done"] * 4
    second = store.inbox_last("agenda_due")
    assert second["id"] != first["id"] and len(second["payload"]["agenda_ids"]) == 2

def test_daily_review_is_a_recurring_reminder(engine, store, bridge, clock):
    engine.boot()
    engine.boot()                                          # a second boot adds no second review
    reviews = [a for a in store.agenda_list() if a["title"] == REVIEW_TITLE]
    assert len(reviews) == 1 and reviews[0]["due_at"][11:16] == "18:00"
    engine.tick()
    assert store.inbox_last("daily_review") is None
    clock.advance(minutes=8 * 60 + 1)                      # 18:01
    engine.tick()
    assert kinds_fed(bridge) == ["每日复盘"]
    bridge.finish()
    engine.tick()
    again = store.agenda_get(reviews[0]["id"])
    assert again["status"] == "open" and again["due_at"] > clock.iso()      # moved to tomorrow


# ---------- restart ----------

def test_boot_closes_what_the_dead_process_left_running(engine, store, bridge, company):
    store.turn_start("turn-1", session_id="sess-main", origin="boss")
    order = store.work_order_add("调研 Acme", "调研 Acme", company_id=company["id"])
    finished = store.work_order_add("找联系人", "找联系人")
    store.work_order_update(finished["id"], status="done")
    engine.boot()
    assert store.turn_running() is None and store.turn_get("turn-1")["outcome"] == "interrupted"
    assert store.work_order_get(order["id"])["status"] == "lost"
    assert store.work_order_get(finished["id"])["status"] == "done"
    event = store.inbox_last("worker_problem")
    assert order["id"] in event["body"] and "网关重启" in event["body"]
    assert store.work_order_get(order["id"])["problem_event"] == event["id"]


def test_jobs_the_shutdown_interrupted_read_as_the_restart(engine, store, clock):
    store.meta_set("scheduler_heartbeat", clock.iso(-1))           # the dead process's last tick
    cut = store.work_order_add("调研 Acme", "调研 Acme")
    stopped = store.work_order_add("找联系人", "找联系人")
    for order, finished in ((cut, clock.iso(-0.5)), (stopped, clock.iso(-90))):
        store.work_order_update(order["id"], status="failed", reason="stopped_early", finished_at=finished,
                                note="子 agent 没有正常结束（interrupted）")
    engine.boot()
    assert store.work_order_get(cut["id"])["reason"] == "restart"
    assert store.work_order_get(stopped["id"])["reason"] == "stopped_early"      # stopped long before


def test_event_in_flight_survives_a_restart(store, bridge, clock, settings, tmp_path):
    first = Engine(store, bridge, tmp_path, lambda key: settings[key], now=clock.now)
    event = inbox.add(store, "reply", "回信", "读信")
    first.tick()
    second = Engine(store, bridge, tmp_path, lambda key: settings[key], now=clock.now)      # the gateway restarted
    second.boot()
    assert json.loads(store.meta_get("scheduler_starts")) == [clock.iso()]      # every start is kept for the report
    second.tick()
    assert len(bridge.delivered) == 1                      # still queued in Hermes: left alone
    bridge.finish("interrupted")                           # Hermes gave the turn up
    second.tick()
    assert len(bridge.delivered) == 2 and store.inbox_get(event["id"])["attempts"] == 2
    bridge.finish()
    second.tick()
    assert store.inbox_get(event["id"])["status"] == "done"


def test_turn_cut_by_a_crash_is_acknowledged_and_the_event_fed_again(store, bridge, clock, settings, tmp_path):
    first = Engine(store, bridge, tmp_path, lambda key: settings[key], now=clock.now)
    event = inbox.add(store, "reply", "回信", "读信")
    first.tick()
    store.inbox_mark_running(event["id"], "turn-1")
    store.turn_start("turn-1", session_id="sess-main", origin="event", inbox_id=event["id"])
    bridge.admissions[bridge.delivered[0][1]]["status"] = "unknown"      # the gateway died mid-turn; Hermes fenced it

    second = Engine(store, bridge, tmp_path, lambda key: settings[key], now=clock.now)
    second.boot()
    second.tick()
    assert bridge.discards == 1 and store.turn_get("turn-1")["outcome"] == "interrupted"
    assert len(bridge.delivered) == 2 and "这条事件上次没处理完" in bridge.delivered[1][0]
    second.tick()
    assert bridge.discards == 1                            # nothing left to acknowledge


def test_boss_message_and_results_cut_by_a_crash_come_back_as_events(engine, store, bridge):
    store.turn_start("turn-b", session_id="sess-main", origin="boss", preview="上周的回复率是多少？")
    engine.boot()
    question = store.boss_questions_open()[0]
    followup = store.inbox_last("boss_followup")
    assert question["question"] == "上周的回复率是多少？" and question["inbox_id"] == followup["id"]

    order = store.work_order_add("调研 Acme", "调研 Acme")
    store.work_order_update(order["id"], status="done", delegation_id="deleg_77aa", acknowledged=1)
    store.turn_start("turn-r", session_id="sess-main", origin="worker_result",
                     preview="[ASYNC DELEGATION BATCH COMPLETE — deleg_77aa]\nA background fan-out unit…")
    engine.boot()
    problem = store.inbox_last("worker_problem")
    assert order["id"] in problem["body"] and "网关重启" in problem["body"]

    first, second = store.work_order_add("调研 Beta", "调研 Beta"), store.work_order_add("调研 Gamma", "调研 Gamma")
    store.work_order_update(first["id"], status="done", delegation_id="deleg_aa11", acknowledged=1)
    store.work_order_update(second["id"], status="failed", delegation_id="deleg_bb22", acknowledged=1)
    store.turn_start("turn-f", session_id="sess-main", origin="worker_result", preview="deleg_aa11 deleg_bb22")
    engine.boot()                                       # results that came together, cut together
    problem = store.inbox_last("worker_problem")
    assert first["id"] in problem["body"] and second["id"] in problem["body"]


# ---------- periodic checks ----------

def test_idle_event_after_a_quiet_hour(engine, store, bridge, clock):
    engine.boot()
    engine.tick()
    clock.advance(minutes=59)
    engine.tick()
    assert store.inbox_last("idle") is None
    clock.advance(minutes=2)
    engine.tick()
    assert kinds_fed(bridge) == ["空闲"]
    bridge.finish()
    clock.advance(minutes=30)
    engine.tick()
    assert len(store.inbox_list()) == 1                    # not again before another quiet hour
    clock.advance(minutes=31)
    engine.tick()
    assert len(store.inbox_list()) == 2


def test_no_idle_event_while_a_sub_agent_runs(engine, store, clock):
    engine.boot()
    store.work_order_add("调研", "调研")
    clock.advance(minutes=20)                              # under the overdue limit, so only idleness is in play
    engine.tick()
    clock.advance(minutes=20)
    engine.tick()
    clock.advance(minutes=30)
    engine.check_idle()
    assert store.inbox_last("idle") is None


def test_spend_cap_lets_only_replies_and_the_daily_review_through_until_the_next_day(engine, store, bridge, clock):
    engine.tick()                                          # first reading of the day is the baseline
    bridge.cost = 2.0                                      # USD → ¥14.4, over the ¥10 cap
    clock.advance(minutes=2)
    inbox.add(store, "prospects_low", "客户不够", "去找")
    inbox.add(store, "reply", "回信", "读信")
    engine.tick()
    assert engine.spend_state()["capped"] and store.spend_day(clock.now().strftime("%Y-%m-%d"))["capped_at"]
    assert kinds_fed(bridge) == ["客户回信"]
    bridge.finish()
    engine.tick()
    assert kinds_fed(bridge) == ["客户回信"]                # routine work stays queued at the cap
    inbox.add(store, "daily_review", "每日复盘", "复盘", dedupe_key="review:today")
    engine.tick()
    assert kinds_fed(bridge) == ["客户回信", "每日复盘"]      # the day still ends with its report
    bridge.finish()
    engine.tick()
    assert kinds_fed(bridge) == ["客户回信", "每日复盘"]
    clock.advance(minutes=24 * 60)
    engine.tick()
    assert not engine.spend_state()["capped"]              # a new day starts from a new baseline
    assert kinds_fed(bridge) == ["客户回信", "每日复盘", "客户不够"]


def test_a_model_nobody_prices_is_reported_once_and_a_token_cap_holds_it(engine, store, bridge, settings, monkeypatch):
    sent = []
    monkeypatch.setattr("dealora.notifier.send", lambda s, report: sent.append(report["title"]))
    engine.refresh_spend()                                 # the day's baseline
    bridge.tokens = 2_000_000                              # a model with no price, and no estimate from the runtime
    state = engine.refresh_spend()
    assert state["unpriced"] == ["test-model"] and not state["capped"] and sent == ["有個模型查不到價格"]
    engine.refresh_spend()
    assert sent == ["有個模型查不到價格"]                     # told once
    settings["daily_cap_tokens"] = 1_000_000
    assert engine.refresh_spend()["capped"]                # the token cap holds her


def test_company_without_next_step_is_raised_twice_then_goes_to_the_boss(engine, store, bridge, company, clock):
    old(store, company["id"], clock)
    fine = store.add_company("Busy Ltd", stage="emailed")
    old(store, fine["id"], clock)
    store.agenda_add("跟进 Busy", clock.iso(600), company_id=fine["id"], kind="follow_up")

    for round_ in (1, 2):
        engine.sweep()
        event = store.inbox_last("missing_next_step")
        assert event["payload"]["company_ids"] == [company["id"]] and "Acme Ltd" in event["body"]
        engine.sweep()
        assert len(store.inbox_list()) == round_           # no second event while one is open
        store.inbox_mark_done(event["id"])
    engine.sweep()
    assert len(store.inbox_list()) == 2                    # no third reminder
    decision = store.decision_list()[0]
    assert decision["source"] == "system" and decision["company_id"] == company["id"]
    engine.sweep()
    assert len(store.decision_list()) == 1 and store.companies_missing_next_step() == []


def test_turn_end_check_covers_only_the_companies_given(engine, store, company, clock):
    other = store.add_company("Other Ltd", stage="researched")
    engine.check_next_steps(company_ids=[company["id"]], grace_minutes=0)       # just touched: no grace period
    event = store.inbox_last("missing_next_step")
    assert event["payload"]["company_ids"] == [company["id"]] and other["id"] not in event["payload"]["company_ids"]


def test_overdue_and_unseen_failed_sub_agents_are_reported_once(engine, store, clock):
    slow = store.work_order_add("调研 A", "调研 A")
    clock.advance(minutes=44)
    engine.sweep()
    assert store.inbox_last("worker_problem") is None
    clock.advance(minutes=2)
    engine.sweep()
    engine.sweep()
    events = [e for e in store.inbox_list() if e["kind"] == "worker_problem"]
    assert len(events) == 1 and slow["id"] in events[0]["body"] and "45 分钟" in events[0]["body"]

    failed = store.work_order_add("调研 B", "调研 B")
    store.work_order_update(failed["id"], status="failed", finished_at=clock.iso())
    seen = store.work_order_add("调研 C", "调研 C")
    store.work_order_update(seen["id"], status="failed", finished_at=clock.iso(), acknowledged=1)
    clock.advance(minutes=6)
    engine.sweep()
    events = [e for e in store.inbox_list() if e["kind"] == "worker_problem"]
    assert len(events) == 2 and events[0]["payload"]["work_order_ids"] == [failed["id"]]


def test_prospects_low_at_most_every_two_hours_and_not_while_researching(engine, store, settings, clock):
    settings["low_water"] = 5
    store.add_company("Pool A")
    order = store.work_order_add("调研 Pool A", "调研", skill="research-company")
    engine.sweep()
    assert store.inbox_last("prospects_low") is None       # she is already on it
    store.work_order_update(order["id"], status="done")
    engine.sweep()
    event = store.inbox_last("prospects_low")
    assert "只剩 0 家" in event["body"] and "待调研的还有 1 家" in event["body"]
    store.inbox_mark_done(event["id"])
    clock.advance(minutes=60)
    engine.sweep()
    assert len(store.inbox_list()) == 1
    clock.advance(minutes=61)
    engine.sweep()
    assert len(store.inbox_list()) == 2
