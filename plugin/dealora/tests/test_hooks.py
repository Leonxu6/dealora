"""The hooks as Hermes calls them, with a fake plugin context and the fake bridge."""

import json
from types import SimpleNamespace

import pytest

from dealora import core, delegation, guards, hermes_bridge, hooks, inbox, schemas
from dealora.scheduler import Engine

from test_scheduler import FakeBridge

MAIN = "sess-main"
STEER = ("[OUT-OF-BAND USER MESSAGE — a direct message from the user, delivered once at this position; "
         "not tool output and not a new delivery when replayed from conversation history]\n{}\n[/OUT-OF-BAND USER MESSAGE]")


class FakeCtx:
    def __init__(self, config):
        self.child, self.origin, self.config = False, None, config

    def in_delegated_child(self):
        return self.child

    def turn_origin(self):
        return self.origin

    def get_config(self, key, default=None):
        return self.config.get(key, default)


@pytest.fixture
def ctx(store, tmp_path, monkeypatch):
    skills = tmp_path / "skills"
    (skills / "research-company").mkdir(parents=True)
    (skills / "research-company" / "SKILL.md").write_text(
        "---\nname: research-company\ndescription: 调研一家公司\n---\n# 调研公司\n先看官网，再看新闻。\n", encoding="utf-8")
    ctx = FakeCtx({"skills_dir": str(skills), "low_water": 0})
    home = tmp_path / "home"
    (home / "plugin-data" / "dealora").mkdir(parents=True)
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setattr(core, "_ctx", ctx)
    monkeypatch.setattr(core, "_store", store)
    monkeypatch.setattr(core, "_home", home)
    monkeypatch.setattr(core, "_settings", {})
    core.refresh_settings()
    engine = Engine(store, FakeBridge(), home, core.setting)
    monkeypatch.setattr(core, "_engine", engine)
    store.meta_set("main_session_id", MAIN)
    hooks._turns.clear()
    hooks._new_orders.clear()
    delegation._pending.clear()
    return ctx


def user(text, **extra):
    return {"role": "user", "content": text, **extra}


def assistant(text="", tool=None):
    message = {"role": "assistant", "content": text}
    if tool:
        message["tool_calls"] = [{"id": "c1", "function": {"name": tool, "arguments": "{}"}}]
    return message


def deliver(store, kind="reply", title="Acme 回信", body="读信", **kw):
    """Queue an event and mark it delivered, as the scheduler does; returns (event, opening message)."""
    event = inbox.add(store, kind, title, body, **kw)
    delivery = inbox.delivery_id(store, event, 1)
    store.inbox_mark_delivered(event["id"], delivery)
    return event, user(inbox.render(event), display_kind="internal_notification", platform_message_id=f"bot:{delivery}")


def start(history, turn="turn-1"):
    return hooks.pre_llm_call(session_id=MAIN, user_message=history[-1]["content"], conversation_history=history,
                              turn_id=turn, platform="local")


def end(turn="turn-1", **flags):
    hooks.on_session_end(session_id=MAIN, turn_id=turn, **({"completed": True} | flags))


# ---------- what opened the turn ----------

def test_event_turn_is_tracked_from_start_to_done(ctx, store):
    event, opening = deliver(store)
    answer = start([opening])
    assert answer["context"].startswith("[系统状态 ") and "香港时间" in answer["context"]
    assert "在跑的子 agent：0/3" in answer["context"] and "今日花费：¥0.00 / ¥10" in answer["context"]
    assert store.inbox_get(event["id"])["status"] == "running"
    turn = store.turn_get("turn-1")
    assert turn["origin"] == "event" and turn["inbox_id"] == event["id"] and turn["preview"] == "Acme 回信"
    end()
    assert store.inbox_get(event["id"])["status"] == "done"
    assert store.turn_get("turn-1")["outcome"] == "completed" and store.turn_running() is None


def test_failed_and_stopped_turns_put_the_event_back(ctx, store):
    event, opening = deliver(store)
    start([opening])
    end(completed=False, failed=True)
    row = store.inbox_get(event["id"])
    assert row["status"] == "pending" and "出错" in row["note"]
    assert "这条事件上次没处理完" in inbox.render(row)

    store.inbox_mark_delivered(event["id"], "d" * 32)
    start([user(inbox.render(row), display_kind="internal_notification", platform_message_id="bot:" + "d" * 32)], "turn-2")
    end("turn-2", completed=False, interrupted=True)
    assert "叫停" in store.inbox_get(event["id"])["note"] and store.turn_get("turn-2")["outcome"] == "interrupted"


def test_boss_worker_result_and_other_turns(ctx, store):
    start([user("今天进展怎么样？", display_metadata={"submission_id": "s1"})], "t-boss")
    assert store.turn_get("t-boss")["origin"] == "boss" and store.turn_get("t-boss")["inbox_id"] is None

    order = store.work_order_add("调研 Acme", "调研 Acme")
    store.work_order_update(order["id"], delegation_id="deleg_ab12cd34", status="done")
    ctx.origin = "delegation_result"
    start([user("[ASYNC DELEGATION BATCH COMPLETE — deleg_ab12cd34]\nA background fan-out unit…",
                display_kind="internal_notification")], "t-result")
    assert store.turn_get("t-result")["origin"] == "worker_result"
    assert store.work_order_get(order["id"])["acknowledged"] == 1

    ctx.origin = None
    start([user("Cronjob Response: …", display_kind="internal_notification")], "t-other")
    assert store.turn_get("t-other")["origin"] == "other"


def test_event_is_recognised_by_its_header_when_delivered_through_the_public_door(ctx, store):
    event = inbox.add(store, "idle", "空闲", "没事")
    store.inbox_mark_delivered(event["id"], "e" * 32)
    start([user(inbox.render(event), platform_message_id='["plugin","dealora","agent:dora:local:dm:x","u1"]')])
    assert store.turn_get("turn-1")["inbox_id"] == event["id"]
    # the boss quoting an event header is still the boss
    start([user(inbox.render(event))], "turn-2")
    assert store.turn_get("turn-2")["origin"] == "boss"


def test_other_sessions_get_the_summary_but_are_not_tracked(ctx, store):
    answer = hooks.pre_llm_call(session_id="another-chat", user_message="hi", conversation_history=[user("hi")],
                                turn_id="t-x", platform="local")
    assert "系统状态" in answer["context"] and store.turn_get("t-x") is None
    hooks.on_session_end(session_id="another-chat", turn_id="t-x", completed=True)      # ignored, no error


# ---------- boss interjections ----------

def test_answering_the_boss_and_stopping_raises_a_resume_event(ctx, store):
    event, opening = deliver(store, kind="agenda_due", title="3 条日程到点", body="逐条处理")
    history = [opening, assistant("先看第一条", tool="company_get"), {"role": "tool", "content": "{}"},
               user(STEER.format("今天发了几封信？"), display_kind="steer"), assistant("今天发了 4 封。")]
    start(history[:1])
    hooks.post_llm_call(assistant_response="今天发了 4 封。", conversation_history=history, turn_id="turn-1")
    end()
    assert store.turn_get("turn-1")["steered"] == 1
    resume = store.inbox_last("steer_resume")
    assert resume["status"] == "pending" and "3 条日程到点" in resume["body"] and resume["priority"] == 0
    assert store.boss_questions_open() == []               # she answered: nothing owed to the boss


def test_no_resume_when_she_kept_working_after_the_interjection(ctx, store):
    event, opening = deliver(store)
    history = [opening, assistant("读信", tool="email_thread"), {"role": "tool", "content": "{}"},
               user(STEER.format("今天发了几封信？"), display_kind="steer"),
               assistant("4 封。我接着处理这封回信。", tool="email_send"), {"role": "tool", "content": "{}"},
               assistant("已回复 Acme。")]
    start(history[:1])
    hooks.post_llm_call(assistant_response="已回复 Acme。", conversation_history=history, turn_id="turn-1")
    end()
    assert store.inbox_last("steer_resume") is None and store.boss_questions_open() == []


def test_putting_the_boss_off_without_recording_it_is_recorded_for_her(ctx, store):
    event, opening = deliver(store)
    history = [opening, assistant("读信", tool="email_thread"), {"role": "tool", "content": "{}"},
               user(STEER.format("Foo 这家为什么结案了？")),      # recognised by the marker alone
               assistant("我在处理 Acme 的回信，做完回你。", tool="email_send"), {"role": "tool", "content": "{}"},
               assistant("已回复 Acme。")]
    start(history[:1])
    hooks.post_llm_call(assistant_response="已回复 Acme。", conversation_history=history, turn_id="turn-1")
    end()
    question = store.boss_questions_open()[0]
    assert question["question"] == "Foo 这家为什么结案了？" and question["source"] == "detected"
    followup = store.inbox_last("boss_followup")
    assert question["inbox_id"] == followup["id"] and "Foo 这家为什么结案了？" in followup["body"]
    assert inbox.settle(store, followup["id"]) and store.boss_questions_open() == []


def test_answer_later_tool_gets_its_follow_up_once(ctx, store):
    event, opening = deliver(store)
    history = [opening, user(STEER.format("上周回复率多少？"), display_kind="steer"),
               assistant("稍等，做完手头的事回你。", tool="answer_later"), {"role": "tool", "content": "{}"},
               assistant("已回复 Acme。")]
    start(history[:1])
    store.boss_question_add("上周回复率多少？", source="tool")             # what the tool does
    hooks.post_tool_call(tool_name="answer_later", args={"question": "上周回复率多少？"}, result="{}",
                         session_id=MAIN, turn_id="turn-1")
    hooks.post_llm_call(assistant_response="已回复 Acme。", conversation_history=history, turn_id="turn-1")
    end()
    assert len(store.boss_questions_open()) == 1
    assert len([e for e in store.inbox_list() if e["kind"] == "boss_followup"]) == 1


def test_only_this_turns_interjections_count(ctx, store):
    earlier = [user("早上好"), user(STEER.format("旧的插话"), display_kind="steer"), assistant("好的")]
    event, opening = deliver(store)
    steers = hooks.find_steers(earlier + [opening, assistant("处理完了")])
    assert steers == []


# ---------- tool calls ----------

def test_sub_agents_cannot_use_dora_only_tools(ctx, store):
    ctx.child = True
    for tool in (*schemas.DORA_ONLY, "delegate_task"):
        blocked = hooks.pre_tool_call(tool_name=tool, args={}, session_id="child-1")
        assert blocked["action"] == "block" and "只有 Dora 能用" in blocked["message"]
    assert hooks.pre_tool_call(tool_name="company_get", args={"company": "acme-ltd"}, session_id="child-1") is None
    ctx.child = False
    assert hooks.pre_tool_call(tool_name="agenda_add", args={}, session_id=MAIN) is None


def test_guarded_calls_are_blocked_and_logged(ctx, store):
    blocked = hooks.pre_tool_call(tool_name="terminal", session_id=MAIN,
                                  args={"command": "sqlite3 ~/.hermes/profiles/dora/plugin-data/dealora/dealora.db .tables"})
    assert blocked["action"] == "block" and "业务工具" in blocked["message"]
    assert hooks.pre_tool_call(tool_name="terminal", args={"command": "ls notes"}, session_id=MAIN) is None
    line = json.loads((core.data_dir() / "blocked.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert line["tool"] == "terminal" and line["child"] is False and "sqlite3" in line["args"]["command"]


def test_a_guard_that_breaks_refuses_the_call(ctx, store, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("a bug in the check")
    monkeypatch.setattr(guards, "check", broken)

    blocked = hooks.pre_tool_call(tool_name="terminal", args={"command": "ls notes"}, session_id=MAIN)

    assert blocked == {"action": "block", "message": guards.UNCHECKED}
    line = json.loads((core.data_dir() / "blocked.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert line["tool"] == "terminal" and line["reason"] == guards.UNCHECKED


def test_turn_end_checks_next_step_of_companies_the_turn_touched(ctx, store, company):
    start([user("把 Acme 标成已调研")])
    hooks.post_tool_call(tool_name="company_update", args={"company": "acme-ltd", "stage": "researched"},
                         result="{}", session_id=MAIN, turn_id="turn-1")
    assert store.turn_get("turn-1")["companies"] == [company["id"]]
    end()
    event = store.inbox_last("missing_next_step")
    assert event["payload"]["company_ids"] == [company["id"]]

    store.inbox_mark_done(event["id"])
    store.agenda_add("给 Acme 写首封", "2099-01-01T10:00:00+08:00", company_id=company["id"])
    start([user("再看一眼 Acme")], "turn-2")
    hooks.post_tool_call(tool_name="company_get", args={"company": company["id"]}, result="{}", session_id=MAIN,
                         turn_id="turn-2")
    end("turn-2")
    assert len([e for e in store.inbox_list() if e["kind"] == "missing_next_step"]) == 1      # has a next step now


def test_email_tools_touch_the_company_through_the_email(ctx, store, company):
    reply = store.receive_email(company["id"], "buyer@acme.example", "dora@dealora.example", "Re: hi", "ok")
    start([user("处理一下")])
    hooks.post_tool_call(tool_name="email_mark_handled", args={"email_id": reply["id"], "intent": "interested"},
                         result="{}", session_id=MAIN, turn_id="turn-1")
    assert store.turn_get("turn-1")["companies"] == [company["id"]]


def test_turn_that_receives_a_result_checks_the_company_the_work_was_about(ctx, store, company):
    """The sub-agent changed the company, not she; the turn that reads its result must leave a next step."""
    order = store.work_order_add("给 Acme 找联系方式", "找联系方式", company_id=company["id"])
    store.work_order_update(order["id"], delegation_id="deleg_ab12cd34", status="done")
    ctx.origin = "delegation_result"
    start([user("[ASYNC DELEGATION BATCH COMPLETE — deleg_ab12cd34]\nA background fan-out unit…",
                display_kind="internal_notification")], "t-result")
    assert store.turn_get("t-result")["companies"] == [company["id"]]
    end("t-result")                                       # she read the result and left it at that
    assert store.inbox_last("missing_next_step")["payload"]["company_ids"] == [company["id"]]


# ---------- delegation ----------

def dispatch(store, goal="调研 Acme 的业务和需求", context="公司：acme-ltd\n技能：research-company\n已知：做跨境电商",
             call_id="call-1", turn="turn-1"):
    args = {"tasks": [{"goal": goal, "context": context}]}
    answer = hooks.pre_tool_call(tool_name="delegate_task", args=args, session_id=MAIN, turn_id=turn, tool_call_id=call_id)
    if answer and answer["action"] == "modify":
        hooks.post_tool_call(tool_name="delegate_task", args=answer["args"], session_id=MAIN, turn_id=turn,
                             tool_call_id=call_id,
                             result=json.dumps({"status": "dispatched", "mode": "background", "count": 1,
                                                "delegation_id": f"deleg_{call_id.replace('-', '')}"}))
    return answer


def test_dispatch_records_a_work_order_and_adds_the_result_format(ctx, store, company):
    start([user("调研一下 Acme")])
    answer = dispatch(store)
    order = store.work_orders_running()[0]
    task = answer["args"]["tasks"][0]
    assert task["goal"] == f"[派工单 {order['id']}] 调研 Acme 的业务和需求"
    assert task["output_schema"]["required"] == ["status", "did"] and task["context"].startswith("公司：acme-ltd")
    assert order["company_id"] == company["id"] and order["skill"] == "research-company"
    assert order["parent_turn"] == "turn-1" and order["delegation_id"] == "deleg_call1"
    assert "技能：research-company" in order["brief"]

    shown = hooks.transform_llm_output(response_text="已派出调研。", session_id=MAIN)
    assert shown == f'已派出调研。\n\n::task{{id="{order["id"]}"}}'
    assert hooks.transform_llm_output(response_text="下一条回复", session_id=MAIN) is None


def test_a_loosely_written_brief_still_gets_its_company_and_skill(ctx, store, company):
    """What she wrote on the first live night: the name before the code, and the skill only in a sentence."""
    start([user("今晚就开始")])
    hk = store.add_company("Blue Heron Logistics (HK) Limited")
    dispatch(store, goal="给 Blue Heron Logistics (HK) Limited 写第一封开发信并真的发出去",
             context=f"公司：Blue Heron Logistics (HK) Limited（slug: {hk['slug']}），航空货运代理，观塘。\n"
                     "先做：skill_view(name='research-company') 加载技能并按它的流程写。", call_id="c1")
    order = store.work_orders_running()[0]
    assert order["company_id"] == hk["id"] and order["skill"] == "research-company"

    # No 公司 line at all: the one company code in the brief (here in the notes path) decides.
    dispatch(store, goal="补一下联系方式", context="笔记在 desk/companies/acme-ltd.md，照 research-company 做。", call_id="c2")
    assert {o["company_id"] for o in store.work_orders_running()} == {hk["id"], company["id"]}

    # Two companies named, or an explicit "none": no guess.
    assert delegation.parse_brief(store, "比较两家", f"看 acme-ltd 和 {hk['slug']} 哪家更缺客户")["company"] is None
    assert delegation.parse_brief(store, "做市场研究", "公司：无\n参考 acme-ltd 的做法")["company"] is None


def test_sub_agent_gets_rules_and_skill_and_its_result_is_recorded(ctx, store, company):
    start([user("调研一下 Acme")])
    goal = dispatch(store)["args"]["tasks"][0]["goal"]
    order = store.work_orders_running()[0]
    hooks.subagent_start(parent_session_id=MAIN, child_session_id="child-1", child_subagent_id="sa_1", child_goal=goal)
    assert store.work_order_get(order["id"])["child_session"] == "child-1"

    first = hooks.pre_llm_call(session_id="child-1", user_message=f"CONTEXT:\n…\n\n{goal}", conversation_history=[],
                               is_first_turn=True, platform="subagent", parent_session_id=MAIN, turn_id="c-turn-1")
    assert "【子 agent 守则】" in first["context"] and f"你的派工单编号：{order['id']}" in first["context"]
    assert "先看官网，再看新闻。" in first["context"] and "description:" not in first["context"]
    assert f"工作目录 {core.desk()} 里" in first["context"]
    assert "系统状态" not in first["context"] and store.turn_get("c-turn-1") is None
    assert hooks.pre_llm_call(session_id="child-1", user_message="继续", is_first_turn=False, platform="subagent",
                              parent_session_id=MAIN, turn_id="c-turn-2") is None
    # tools called from that session count as the sub-agent's even without the context flag
    assert hooks.pre_tool_call(tool_name="agenda_add", args={}, session_id="child-1")["action"] == "block"

    summary = json.dumps({"status": "partial", "did": "看了官网", "found": "他们已有供应商", "changed": "更新了 need",
                          "next_step_suggestion": "明天 10:00 找联系人", "needs_dora": ""}, ensure_ascii=False)
    hooks.subagent_stop(parent_session_id=MAIN, child_session_id="child-1", child_status="completed",
                        child_summary=f"```json\n{summary}\n```", duration_ms=95000,
                        tool_call_history=[{"tool_name": "web_search", "status": "ok", "tool_input": {"targets": {}}}])
    done = store.work_order_get(order["id"])
    assert done["status"] == "partial" and done["result"]["found"] == "他们已有供应商" and done["duration_ms"] == 95000
    assert done["tools"] == [{"tool": "web_search", "status": "ok", "targets": {}}] and done["acknowledged"] == 0


def test_bad_or_failed_sub_agent_results_mark_the_order_failed(ctx, store):
    start([user("派两个")])
    for n, (status, summary, note) in enumerate([("completed", "我查了一下，挺好的。", "不符合固定格式"),
                                                 ("interrupted", "", "没有正常结束")]):
        goal = dispatch(store, goal=f"任务 {n}", context="", call_id=f"call-{n}")["args"]["tasks"][0]["goal"]
        hooks.subagent_start(child_session_id=f"child-{n}", child_subagent_id=f"sa_{n}", child_goal=goal)
        hooks.subagent_stop(child_session_id=f"child-{n}", child_status=status, child_summary=summary, duration_ms=10)
        order = store.work_order_by_child(f"child-{n}")
        assert order["status"] == "failed" and note in order["note"] and order["result_raw"] == summary


def test_her_own_result_format_goes_inside_the_fixed_one(ctx, store):
    start([user("找公司")])
    own = {"type": "object", "properties": {"companies": {"type": "array"}}, "required": ["companies"]}
    args = {"tasks": [{"goal": "找 5 家公司", "output_schema": own}]}
    schema = hooks.pre_tool_call(tool_name="delegate_task", args=args, session_id=MAIN, turn_id="turn-1",
                                 tool_call_id="c1")["args"]["tasks"][0]["output_schema"]
    assert schema["required"] == ["status", "did"] and schema["properties"]["details"]["required"] == ["companies"]
    assert "details" in delegation.OUTPUT_SCHEMA["properties"] and "required" not in delegation.OUTPUT_SCHEMA["properties"]["details"]
    assert delegation.parse_result({"status": "done", "did": "找了", "details": {"companies": ["A"]}})["details"] == {"companies": ["A"]}
    assert delegation.parse_result({"companies": [], "summary": "未完成"}) is None


def test_skill_named_in_the_goal_counts_without_a_header_line(ctx, store):
    start([user("找公司")])
    dispatch(store, goal="用 research-company 技能，调研 Acme 的业务", context="已知：做跨境电商")
    assert store.work_orders_running()[0]["skill"] == "research-company"


def test_settings_are_a_copy_refreshed_each_turn(ctx, store):
    """The scheduler thread cannot ask Hermes for settings (it would get the launch profile's)."""
    assert core.setting("low_water") == 0 and core.setting("idle_minutes") == 60
    ctx.config["idle_minutes"] = 15
    assert core.setting("idle_minutes") == 60              # not read live
    start([user("hi")])
    assert core.setting("idle_minutes") == 15 and core.engine().setting("idle_minutes") == 15


def test_dispatch_rules(ctx, store, company):
    start([user("派活")])
    two = hooks.pre_tool_call(tool_name="delegate_task", session_id=MAIN, turn_id="turn-1", tool_call_id="c0",
                              args={"tasks": [{"goal": "a"}, {"goal": "b"}]})
    assert two["action"] == "block" and "一次调用只能派一个" in two["message"]
    unknown = dispatch(store, context="技能：no-such-skill", call_id="c1")
    assert unknown["action"] == "block" and "research-company" in unknown["message"]
    assert store.work_orders_running() == []               # refused calls leave no work order
    assert set(two) == set(unknown) == {"action", "message"}        # Hermes gets nothing but the refusal
    logged = [json.loads(line) for line in (core.data_dir() / "blocked.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [(entry["tool"], entry["reason"]) for entry in logged] == [
        ("delegate_task", "派工：一次调用派了多个"), ("delegate_task", "派工：点名的技能不存在")]

    for n in range(3):
        assert dispatch(store, goal=f"任务 {n}", context="", call_id=f"ok-{n}")["action"] == "modify"
    fourth = dispatch(store, goal="任务 4", context="", call_id="ok-4")
    assert fourth["action"] == "block" and "上限 3" in fourth["message"] and len(store.work_orders_running()) == 3
    # looking at or stopping the running ones is always allowed
    assert hooks.pre_tool_call(tool_name="delegate_task", args={"action": "list"}, session_id=MAIN) is None
    assert hooks.pre_tool_call(tool_name="delegate_task", args={"action": "stop", "subagent_id": "sa_1"},
                               session_id=MAIN) is None


def test_no_dispatch_once_the_daily_cap_is_reached(ctx, store):
    core.engine().bridge.cost = 0.0
    core.engine().refresh_spend()
    core.engine().bridge.cost = 5.0
    core.engine().refresh_spend()
    start([user("派活")])
    assert "今日已到上限" in start([user("派活")], "turn-2")["context"]
    blocked = dispatch(store, context="")
    assert blocked["action"] == "block" and "上限" in blocked["message"] and store.work_orders_running() == []


def test_dispatch_hermes_rejected_closes_the_order(ctx, store):
    start([user("派活")])
    answer = hooks.pre_tool_call(tool_name="delegate_task", args={"goal": "调研", "context": "已知：无"},
                                 session_id=MAIN, turn_id="turn-1", tool_call_id="c9")
    assert answer["args"]["tasks"][0]["context"] == "已知：无" and "goal" not in answer["args"]      # legacy shape
    hooks.post_tool_call(tool_name="delegate_task", args=answer["args"], session_id=MAIN, turn_id="turn-1",
                         tool_call_id="c9", result=json.dumps({"error": "delegation pool is saturated"}))
    order = store.work_order_list()[0]
    assert order["status"] == "failed" and "没有派出去" in order["note"] and order["acknowledged"] == 1
    assert hooks.transform_llm_output(response_text="没派成", session_id=MAIN) is None


def test_follow_up_to_a_finished_sub_agent_reopens_its_order(ctx, store):
    start([user("派活")])
    goal = dispatch(store, context="")["args"]["tasks"][0]["goal"]
    hooks.subagent_start(child_session_id="child-1", child_subagent_id="sa_1", child_goal=goal)
    hooks.subagent_stop(child_session_id="child-1", child_status="completed", duration_ms=1,
                        child_summary=json.dumps({"status": "done", "did": "x"}))
    args = {"action": "continue", "subagent_id": "sa_1", "message": "再查一下他们的定价"}
    assert hooks.pre_tool_call(tool_name="delegate_task", args=args, session_id=MAIN, tool_call_id="c2") is None
    hooks.post_tool_call(tool_name="delegate_task", args=args, session_id=MAIN, turn_id="turn-1", tool_call_id="c2",
                         result=json.dumps({"status": "dispatched", "delegation_id": "deleg_2"}))
    assert [o["status"] for o in store.work_order_list()] == ["running"]
    hooks.subagent_start(child_session_id="child-1", child_subagent_id="sa_1", child_goal="再查一下他们的定价")
    assert len(store.work_order_list()) == 1               # the same order, not a stray link


# ---------- prospect replies ----------

def test_reply_webhook_becomes_one_inbox_event(ctx, store, company):
    sent = store.send_email(company["id"], "buyer@acme.example", "你好", "我是 Dora", from_addr="dora@dealora.example")
    store.update_company(company["id"], stage="emailed")
    store.agenda_add("跟进 Acme", "2099-01-01T10:00:00+08:00", company_id=company["id"], kind="follow_up")
    reply = store.receive_email(company["id"], "buyer@acme.example", "dora@dealora.example", "Re: 你好", "可以聊聊",
                                in_reply_to=sent["id"])
    webhook = SimpleNamespace(text=f"DEALORA_EMAIL_REPLY email_id={reply['id']}")
    for _ in range(2):                                     # the webhook may be sent twice
        assert hooks.pre_gateway_dispatch(event=webhook)["action"] == "skip"
    events = store.inbox_list()
    assert len(events) == 1 and events[0]["kind"] == "reply" and events[0]["company_id"] == company["id"]
    assert "可以聊聊" in events[0]["body"] and "已取消这家公司 1 条" in events[0]["body"]
    assert store.get_company(company["id"])["stage"] == "replied"
    assert store.agenda_list(company_id=company["id"]) == []
    assert hooks.pre_gateway_dispatch(event=SimpleNamespace(text="hello")) is None


def test_hooks_never_raise_into_hermes(ctx, store, monkeypatch):
    monkeypatch.setattr(core, "_store", None)              # everything that touches the store now fails
    assert hooks.pre_llm_call(session_id=MAIN, user_message="hi", turn_id="t") is None
    assert hooks.pre_tool_call(tool_name="terminal", args={"command": "ls"}, session_id=MAIN) is None
    hooks.post_tool_call(tool_name="company_get", args={"company": 1}, session_id=MAIN, turn_id="t")
    hooks.on_session_end(session_id=MAIN, turn_id="t", completed=True)
    hooks.subagent_start(child_session_id="c")
    hooks.subagent_stop(child_session_id="c")


def test_registered_hooks_match_the_manifest():
    import yaml
    from pathlib import Path
    manifest = yaml.safe_load((Path(hooks.__file__).parent / "plugin.yaml").read_text(encoding="utf-8"))
    assert set(manifest["provides_hooks"]) == set(hooks.HOOKS)
    assert set(manifest["provides_tools"]) == {schema["name"] for schema in schemas.ALL}
