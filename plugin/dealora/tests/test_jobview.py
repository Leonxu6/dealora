"""A job as the boss reads it: steps without raw commands, and the RPC answers built on them."""

import json

import pytest

from dealora import core, hermes_bridge, jobview, rpc


def call(call_id, tool_name, /, **args):
    return {"id": call_id, "type": "function", "function": {"name": tool_name, "arguments": json.dumps(args, ensure_ascii=False)}}


def assistant(ts, content="", calls=(), reasoning=""):
    return {"role": "assistant", "content": content, "tool_calls": json.dumps(list(calls)) if calls else None,
            "tool_call_id": None, "tool_name": None, "reasoning": reasoning, "reasoning_content": None, "timestamp": ts}


def tool(ts, call_id, name, content):
    return {"role": "tool", "content": content, "tool_calls": None, "tool_call_id": call_id, "tool_name": name,
            "reasoning": None, "reasoning_content": None, "timestamp": ts}


ROWS = [
    {"role": "user", "content": "CONTEXT: 调研 Acme", "tool_calls": None, "tool_call_id": None, "tool_name": None,
     "reasoning": None, "reasoning_content": None, "timestamp": 1796377946.0},
    assistant(1796377947.0, "先讀客戶資料。", [call("c1", "company_get", company="1"), call("c2", "skill_view", name="research-company")],
              reasoning="The user wants me to research this company step by step."),
    tool(1796377948.0, "c1", "company_get", '{"company": {"id": 1}}'),
    tool(1796377948.0, "c2", "skill_view", '{"success": true}'),
    assistant(1796377950.0, "", [call("c3", "web_search", query="Acme 香港 招聘", limit=6),
                                 call("c4", "web_extract", urls=["https://acme.example/about", "https://acme.example/contact"]),
                                 call("c5", "terminal", command='cd /tmp/x && curl -s -L -A "Mozilla/5.0" "https://reg.example/brn/1234." -o a.html'),
                                 call("c6", "terminal", command="rm -rf /tmp/x/secret && ls -la /Users/someone/.hermes"),
                                 call("c7", "tool_describe", names=["company_add"])],
              reasoning="先核實註冊主體，再看官網有沒有具名客戶。"),
    tool(1796377951.0, "c3", "web_search", '<untrusted_tool_result source="web_search">…'),
    tool(1796377951.0, "c4", "web_extract", '<untrusted_tool_result source="web_extract">…'),
    tool(1796377952.0, "c5", "terminal", '{"output": "ok", "exit_code": 0, "error": null}'),
    tool(1796377952.0, "c6", "terminal", '{"output": "", "exit_code": -1, "error": "BLOCKED: no approval channel", "status": "blocked"}'),
    assistant(1796377960.0, "", [call("c8", "write_file", path="/Users/someone/.hermes/profiles/dora/desk/companies/acme-ltd.md", content="# 筆記"),
                                 call("c9", "email_send", company="acme-ltd", subject="A question about your shipping lanes", body="Hi", kind="first"),
                                 call("c10", "tool_call", calls=[{"name": "company_update", "arguments": {"company": "1", "stage": "researched"}}])]),
    tool(1796377961.0, "c8", "write_file", '{"bytes_written": 10}'),
    tool(1796377961.0, "c9", "email_send", '{"error": "这封来信已经回复过了"}'),
    assistant(1796377970.0, '{"status": "done", "did": "…", "found": "…"}'),
]


def resolve(ref):
    return {"id": 1, "name": "Acme Ltd", "slug": "acme-ltd"} if str(ref) in ("1", "acme-ltd") else None


def test_steps_show_what_was_done_without_commands_or_arguments():
    view = jobview.steps(ROWS, resolve_company=resolve)
    steps = view["steps"]
    kinds = [(s["kind"], s.get("action")) for s in steps]
    assert kinds == [("note", None), ("action", "customer_read"), ("action", "read_playbook"),
                     ("thought", None), ("action", "search"), ("action", "read_page"), ("action", "read_page"),
                     ("action", "computer"), ("action", "write_file"), ("action", "email_send"),
                     ("action", "customer_update")]
    by_action = {}
    for step in steps:
        by_action.setdefault(step.get("action") or step["kind"], []).append(step)

    assert by_action["note"][0]["text"] == "先讀客戶資料。"
    assert by_action["thought"][0]["text"].startswith("先核實註冊主體")          # the English thought is left out
    assert by_action["customer_read"][0]["company"] == {"id": 1, "name": "Acme Ltd", "slug": "acme-ltd"}
    assert by_action["read_playbook"][0]["skill"] == "research-company"
    assert by_action["search"][0]["target"] == "Acme 香港 招聘"
    assert by_action["read_page"][0]["urls"] == ["https://acme.example/about", "https://acme.example/contact"]
    assert by_action["read_page"][1]["urls"] == ["https://reg.example/brn/1234"]   # fetched from the command line
    assert by_action["computer"][0]["target"] is None and by_action["computer"][0]["urls"] == []
    assert by_action["computer"][0]["ok"] is False                                 # blocked
    assert by_action["write_file"][0]["target"] == "acme-ltd.md"
    assert by_action["email_send"][0]["target"] == "A question about your shipping lanes"
    assert by_action["email_send"][0]["ok"] is False
    assert by_action["customer_update"][0]["company"]["name"] == "Acme Ltd"        # unwrapped from tool_call
    assert by_action["customer_update"][0]["ok"] is None                           # no result stored yet
    assert steps[1]["at"].startswith("2026-12-04T") and steps[1]["at"].endswith("+08:00")
    assert view["pages"] == ["https://acme.example/about", "https://acme.example/contact", "https://reg.example/brn/1234"]

    text = json.dumps(view, ensure_ascii=False)
    for secret in ("curl", "rm -rf", "/Users/someone", "Mozilla", "# 筆記", '"Hi"', "char_limit", "tool_describe"):
        assert secret not in text


def test_a_running_job_keeps_its_latest_note_and_purpose_is_passed_through():
    rows = [assistant(1796377947.0, "正在看官網。", [call("c1", "web_search", query="x", purpose="先確認這家公司做甚麼")]),
            assistant(1796377950.0, "官網沒有客戶名單，改查招聘。")]
    running = jobview.steps(rows, finished=False)["steps"]
    assert [s["kind"] for s in running] == ["note", "action", "note"]
    assert running[1]["purpose"] == "先確認這家公司做甚麼" and running[1]["ok"] is None
    assert [s["kind"] for s in jobview.steps(rows, finished=True)["steps"]] == ["note", "action"]


@pytest.mark.parametrize("goal, title", [
    ("調研 Lux Laboratory（id=72，香港檢測／儀器校正）：核實註冊主體、查 HOKLAS 認可名冊", "調研 Lux Laboratory（香港檢測／儀器校正）"),
    ("做 Brightway 要的 5 家具名香港玩具進口商／分銷商名單，每家含品類", "做 Brightway 要的 5 家具名香港玩具進口商／分銷商名單"),
    ("[派工单 t_1a2b3c4d] 给 Acme（id=7）写第一封开发信并真的发出去", "给 Acme写第一封开发信并真的发出去"),
    ("跟进", "跟进"),
    ("", ""),
])
def test_plain_title(goal, title):
    assert jobview.plain_title(goal) == title


def test_plain_title_is_capped():
    title = jobview.plain_title("用" + "很长的目标" * 30)
    assert len(title) == 48 and title.endswith("…")


def test_reads_chinese():
    assert jobview.reads_chinese("先核實註冊主體，再看官網 about 頁。")
    assert not jobview.reads_chinese("I'll start by reading the record 先")
    assert not jobview.reads_chinese(" . ")


@pytest.fixture
def plugin(store, monkeypatch, tmp_path):
    monkeypatch.setattr(core, "_store", store)
    monkeypatch.setattr(core, "_ctx", None)
    monkeypatch.setattr(core, "_settings", {})
    monkeypatch.setattr(core, "_home", tmp_path)
    monkeypatch.setattr(core, "_engine", None)
    return store


def test_job_rpc_joins_the_order_with_its_stored_steps(plugin, company, monkeypatch):
    order = plugin.work_order_add("調研 Acme Ltd（id=%d）：核實註冊主體" % company["id"], "任務：調研 Acme。\n先讀客戶資料。",
                                  company_id=company["id"], skill="research-company")
    plugin.work_order_update(order["id"], status="done", child_session="s_child", finished_at="2026-12-04T10:05:00+08:00",
                             duration_ms=120000, result={"status": "done", "did": "查了官網", "found": "有硬資質"})
    asked = []
    monkeypatch.setattr(hermes_bridge, "session_messages", lambda home, session: asked.append(session) or ROWS)

    out = rpc.job({"id": order["id"]})
    assert asked == ["s_child"]
    assert out["job"] == {"id": order["id"], "title": "調研 Acme Ltd", "titled": False, "skill": "research-company",
                          "status": "done", "reason": None, "doing": None,
                          "company": {"id": company["id"], "name": "Acme Ltd", "slug": company["slug"]},
                          "created_at": order["created_at"], "finished_at": "2026-12-04T10:05:00+08:00",
                          "duration_ms": 120000, "note": None}
    assert out["brief"].startswith("任務：調研 Acme。") and out["goal"].startswith("調研 Acme Ltd")
    assert out["result"] == {"status": "done", "did": "查了官網", "found": "有硬資質"} and out["result_text"] is None
    assert out["has_record"] and len(out["steps"]) == 11 and len(out["pages"]) == 3
    assert out["steps"][1]["company"]["name"] == "Acme Ltd"        # resolved through the real store

    with pytest.raises(KeyError):
        rpc.job({"id": "t_missing"})


def test_job_rpc_without_a_session_or_a_validated_result(plugin, monkeypatch):
    order = plugin.work_order_add("给 Foo 写第一封开发信", "写信")
    plugin.work_order_update(order["id"], status="lost", note="网关重启时它还在跑，已中断", result_raw="半截输出")
    monkeypatch.setattr(hermes_bridge, "session_messages", lambda home, session: pytest.fail("no session to read"))
    out = rpc.job({"id": order["id"]})
    assert out["steps"] == [] and out["pages"] == [] and out["has_record"] is False
    assert out["result"] is None and out["result_text"] == "半截输出"
    assert out["job"]["status"] == "lost" and out["job"]["note"] == "网关重启时它还在跑，已中断" and out["job"]["company"] is None


def test_email_rpc_returns_the_original_and_the_whole_exchange(plugin, company):
    first = plugin.send_email(company["id"], "dora@dealora.example", "buyer@acme.example", "Hello", "Body one", kind="first")
    reply = plugin.receive_email(company["id"], "buyer@acme.example", "dora@dealora.example", "Re: Hello", "Tell me more",
                                 in_reply_to=first["id"])
    out = rpc.email({"id": str(reply["id"])})
    assert out["email"]["body"] == "Tell me more" and out["email"]["in_reply_to"] == first["id"]
    assert out["company"]["name"] == "Acme Ltd"
    assert [m["id"] for m in out["thread"]] == [first["id"], reply["id"]]
    for bad in (None, "x", 9999):
        with pytest.raises(KeyError):
            rpc.email({"id": bad})


def test_board_rpc_lists_what_the_boss_looks_at(plugin, company):
    running = plugin.work_order_add("調研 Acme Ltd：核實註冊主體", "…", company_id=company["id"], skill="research-company")
    done = plugin.work_order_add("找 8 家新公司，核验后入库", "…", skill="find-companies")
    plugin.work_order_update(done["id"], status="done", finished_at="2026-12-04T10:05:00+08:00")
    plugin.agenda_add("跟進 Acme", "2026-12-08T09:30:00+08:00", company_id=company["id"], kind="follow_up")
    plugin.decision_add("要不要給 Acme 打折", "對方問價", company_id=company["id"], options=["可以", "不可以"])
    plugin.boss_question_add("上週回覆率多少？")

    out = rpc.board({})
    assert out["doing"] is None and out["capped"] is False and out["alive"] is False
    assert [j["id"] for j in out["running"]] == [running["id"]] and out["running"][0]["title"] == "調研 Acme Ltd"
    assert [j["id"] for j in out["recent"]] == [done["id"]] and out["recent"][0]["company"] is None
    assert out["upcoming"][0]["title"] == "跟進 Acme" and out["upcoming"][0]["company"]["name"] == "Acme Ltd"
    assert out["decisions"][0]["options"] == ["可以", "不可以"] and out["decisions"][0]["company_name"] == "Acme Ltd"
    assert out["boss_questions"][0]["question"] == "上週回覆率多少？"
    assert set(out["today"]) >= {"companies_found", "emails_first", "replies"}

    plugin.turn_start("turn-1", session_id="main", origin="boss", preview="在嗎")
    assert rpc.board({})["doing"]["origin"] == "boss"


def test_company_rpc_finds_jobs_that_were_never_linked(plugin, company):
    linked = plugin.work_order_add("給 Acme Ltd 寫第一封信", "…", company_id=company["id"], skill="write-first-email")
    by_id = plugin.work_order_add("調研某公司（id=%d，貿易）" % company["id"], "…", skill="research-company")
    by_name = plugin.work_order_add("替 Acme Ltd 找聯絡人", "…")
    plugin.work_order_add("調研另一家（id=%d0）" % company["id"], "…")
    out = rpc.company({"company": company["id"]})
    assert {j["id"] for j in out["jobs"]} == {linked["id"], by_id["id"], by_name["id"]}


def test_a_job_shows_the_title_she_gave_it_why_it_stopped_and_what_it_is_doing(plugin, company):
    from dealora import purpose

    order = plugin.work_order_add("调研 Acme（公司代号 acme-ltd）：核实主体", "brief", company_id=company["id"], title="調研 Acme")
    plugin.work_order_update(order["id"], child_session="s_live")
    purpose.strip_fields("web_search", {"purpose": "查 Acme 有沒有招聘銷售", "query": "q"}, session_id="s_live",
                         tool_call_id="c-live")
    running = jobview.summary(plugin.work_order_get(order["id"]))
    assert (running["title"], running["titled"], running["doing"]["purpose"], running["reason"]) == \
        ("調研 Acme", True, "查 Acme 有沒有招聘銷售", None)
    assert running["doing"]["at"].endswith("+08:00")

    stopped = plugin.work_order_update(order["id"], status="failed", reason="stopped_early", note="子 agent 没有正常结束（timeout）")
    assert jobview.summary(stopped)["reason"] == "stopped_early" and jobview.summary(stopped)["doing"] is None
    # Orders closed before the code was stored: read off the note.
    for note, code in (("网关重启时它还在跑，已中断", "restart"), ("没有派出去：上限", "not_dispatched"),
                       ("交回的结果不符合固定格式", "bad_format"), (None, None)):
        old = {**stopped, "reason": None, "note": note, "status": "failed"}
        assert jobview.reason_code(old) == code
    assert jobview.reason_code({**stopped, "status": "done"}) is None
