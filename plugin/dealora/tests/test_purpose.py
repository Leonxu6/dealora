"""The purpose line: added to every tool the model is offered, removed before a call runs."""

from __future__ import annotations

import copy

from dealora import jobview, purpose


def chat_tool(name, properties=None, required=None):
    parameters = {"type": "object", "properties": properties or {}}
    if required is not None:
        parameters["required"] = required
    return {"type": "function", "function": {"name": name, "description": "d", "parameters": parameters}}


def test_every_tool_gains_a_required_first_field():
    request = {"model": "m", "messages": [], "tools": [
        chat_tool("web_search", {"query": {"type": "string"}}, ["query"]),
        chat_tool("company_list"),
        {"type": "function", "function": {"name": "no_parameters", "description": "d"}},
    ]}
    result = purpose.add_fields(copy.deepcopy(request))
    tools = result["request"]["tools"]
    search = tools[0]["function"]["parameters"]
    assert list(search["properties"]) == ["purpose", "query"]
    assert search["required"] == ["purpose", "query"]
    assert tools[1]["function"]["parameters"]["required"] == ["purpose"]
    assert tools[2]["function"]["parameters"] == {
        "type": "object", "properties": {"purpose": purpose.PROPERTY["zh-hant"]}, "required": ["purpose"]}
    assert result["request"]["model"] == "m"


def test_the_other_request_shapes_are_handled():
    request = {"tools": [
        {"name": "read_file", "description": "d", "input_schema": {"type": "object", "properties": {"path": {}}}},
        {"type": "function", "name": "terminal", "parameters": {"type": "object", "properties": {"command": {}}}},
        {"type": "web_search_preview"},
    ]}
    tools = purpose.add_fields(request)["request"]["tools"]
    assert list(tools[0]["input_schema"]["properties"]) == ["purpose", "path"]
    assert list(tools[1]["parameters"]["properties"]) == ["purpose", "command"]
    assert tools[2] == {"type": "web_search_preview"}


def test_the_same_request_always_comes_out_the_same():
    request = {"tools": [chat_tool("web_search", {"query": {"type": "string"}}, ["query"])]}
    first = purpose.add_fields(copy.deepcopy(request))["request"]
    assert purpose.add_fields(copy.deepcopy(request))["request"] == first
    assert purpose.add_fields(copy.deepcopy(first)) is None        # already there: nothing to change


def test_the_wording_follows_the_bosss_language(monkeypatch, store):
    from dealora import core
    monkeypatch.setattr(core, "_store", store)
    request = {"tools": [chat_tool("web_search", {"query": {"type": "string"}}, ["query"]),
                         chat_tool("delegate_task", {"goal": {"type": "string"}}, ["goal"])]}
    first = purpose.add_fields(request)["request"]
    assert first["tools"][0]["function"]["parameters"]["properties"]["purpose"] == purpose.PROPERTY["zh-hant"]

    # The boss switches to English; the runtime hands over the same tool list, already offered once.
    store.setting_set("language", "en")
    again = purpose.add_fields(first)["request"]
    search, dispatch = (tool["function"]["parameters"] for tool in again["tools"])
    assert search["properties"]["purpose"] == purpose.PROPERTY["en"]
    assert search["properties"]["purpose"]["description"].startswith("Required, and first.")
    assert list(search["properties"]) == ["purpose", "query"] and search["required"] == ["purpose", "query"]
    assert dispatch["properties"]["title"] == purpose.DISPATCH_PROPERTIES["en"]["title"]
    assert list(dispatch["properties"]) == ["purpose", "title", "company", "goal"]
    assert dispatch["required"] == ["purpose", "title", "company", "goal"]
    assert not purpose._own & {"web_search", "delegate_task"}       # still ours: still taken off
    assert purpose.add_fields(again) is None
    assert purpose.strip_fields("web_search", {"purpose": "Check the opening hours", "query": "q"})["args"] == {"query": "q"}


def test_plumbing_and_requests_without_tools_are_left_alone():
    assert purpose.add_fields({"messages": []}) is None
    assert purpose.add_fields({"tools": []}) is None
    assert purpose.add_fields({"tools": [chat_tool("tool_search", {"query": {}})]}) is None


def test_a_tool_with_its_own_purpose_argument_keeps_it():
    request = {"tools": [chat_tool("own_purpose", {"purpose": {"type": "string", "description": "its own"}})]}
    assert purpose.add_fields(request) is None
    assert purpose.strip_fields("own_purpose", {"purpose": "keep me"}) is None
    purpose._own.discard("own_purpose")


def test_the_line_is_taken_off_before_the_call_runs():
    result = purpose.strip_fields("web_search", {"purpose": "查這家公司有沒有招聘", "query": "Acme 招聘"})
    assert result["args"] == {"query": "Acme 招聘"}
    assert purpose.strip_fields("web_search", {"query": "Acme 招聘"}) is None
    assert purpose.strip_fields("tool_search", {"purpose": "x", "query": "y"}) is None


def test_a_stored_call_shows_its_purpose_also_when_it_wraps_another_tool():
    import json

    def call(call_id, tool_name, /, **args):
        return {"id": call_id, "function": {"name": tool_name, "arguments": json.dumps(args, ensure_ascii=False)}}

    rows = [{"role": "assistant", "content": "", "timestamp": 1.0, "tool_calls": json.dumps([
        call("c1", "web_search", purpose="查這家公司有沒有招聘", query="Acme 招聘"),
        call("c2", "tool_call", purpose="看客戶名單", calls=[{"name": "company_list", "arguments": {}}]),
        call("c3", "web_search", query="no line"),
    ], ensure_ascii=False)}]
    steps = jobview.steps(rows, finished=False)["steps"]
    assert [step["purpose"] for step in steps] == ["查這家公司有沒有招聘", "看客戶名單", None]
    assert steps[1]["action"] == "customer_list"


def test_a_job_handed_to_a_sub_agent_also_states_its_title_and_company():
    request = {"tools": [chat_tool("delegate_task", {"goal": {"type": "string"}, "context": {"type": "string"}}, ["goal"])]}
    parameters = purpose.add_fields(request)["request"]["tools"][0]["function"]["parameters"]
    assert list(parameters["properties"]) == ["purpose", "title", "company", "goal", "context"]
    assert parameters["required"] == ["purpose", "title", "company", "goal"]

    result = purpose.strip_fields("delegate_task", {"purpose": "了解這家公司是否缺客戶", "title": "調研艾克貿易",
                                                    "company": "acme-trading", "goal": "调研 Acme"},
                                  session_id="main", tool_call_id="call-1")
    assert result["args"] == {"goal": "调研 Acme"}
    said = purpose.stated("call-1")
    assert (said["title"], said["company"], said["purpose"]) == ("調研艾克貿易", "acme-trading", "了解這家公司是否缺客戶")

    purpose.strip_fields("delegate_task", {"purpose": "找新客戶", "title": "找五家新公司", "company": "無", "goal": "g"},
                         session_id="main", tool_call_id="call-2")
    assert purpose.stated("call-2")["company"] is None
    assert purpose.stated("never-made") == {}
    # A title on some other tool is that tool's own argument: it stays.
    assert purpose.strip_fields("agenda_add", {"purpose": "p", "title": "到點要做的事"})["args"] == {"title": "到點要做的事"}


def test_what_was_said_can_be_asked_for_while_the_call_runs():
    purpose.strip_fields("web_search", {"purpose": "查這家公司有沒有招聘", "query": "q"}, session_id="child-9",
                         tool_call_id="call-a")
    purpose.strip_fields("web_extract", {"purpose": "讀官網的客戶案例", "urls": []}, session_id="child-9",
                         tool_call_id="call-b")
    assert purpose.recorded(["call-a", "call-b", "unknown"]) == {"call-a": "查這家公司有沒有招聘", "call-b": "讀官網的客戶案例"}
    assert purpose.latest("child-9")["purpose"] == "讀官網的客戶案例"
    assert purpose.latest("someone-else") is None and purpose.latest(None) is None


def test_reports_and_questions_to_the_boss_carry_no_purpose_line():
    request = {"tools": [chat_tool("report_to_boss", {"title": {}}), chat_tool("decision_ask", {"title": {}})]}
    assert purpose.add_fields(request) is None


def test_a_purpose_added_where_none_was_asked_for_is_dropped_and_not_recorded():
    out = purpose.strip_fields("report_to_boss", {"kind": "daily", "title": "t", "body": "b", "purpose": "發每日匯報"},
                               session_id="s-skip", tool_call_id="call-skip")
    assert out["args"] == {"kind": "daily", "title": "t", "body": "b"}
    assert purpose.stated("call-skip") == {} and purpose.latest("s-skip") is None
    assert purpose.strip_fields("report_to_boss", {"kind": "daily", "title": "t", "body": "b"}) is None
