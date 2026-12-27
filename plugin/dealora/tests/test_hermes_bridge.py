"""Checks of the private Hermes runtime interfaces the plugin and setup rely on."""

from __future__ import annotations

import json
import sqlite3
import sys
import types
from pathlib import Path

from dealora import hermes_bridge


def _install_runtime_modules(monkeypatch, *, whatsapp: bool = True, secret_scope: bool = True) -> None:
    tools_pkg = types.ModuleType("tools")
    delivery = types.ModuleType("tools.bot_live_delivery")
    delivery.deliver_to_live_owner = lambda *a, **k: {}
    delivery.find_canonical_live_owner = lambda *a, **k: "main"
    delivery.read_delivery_result = lambda *a, **k: None
    tools_pkg.bot_live_delivery = delivery

    time_mod = types.ModuleType("hermes_time")
    time_mod.get_timezone_name = lambda: "UTC"

    monkeypatch.setitem(sys.modules, "tools", tools_pkg)
    monkeypatch.setitem(sys.modules, "tools.bot_live_delivery", delivery)
    monkeypatch.setitem(sys.modules, "hermes_time", time_mod)

    if whatsapp:
        gw = types.ModuleType("gateway")
        outbound = types.ModuleType("gateway.outbound")
        send = types.ModuleType("gateway.outbound.send")
        send.send_message_tool = lambda *a, **k: "{}"
        identity = types.ModuleType("gateway.whatsapp_identity")
        identity.expand_whatsapp_aliases = lambda x: {x}
        outbound.send = send
        gw.outbound = outbound
        gw.whatsapp_identity = identity
        monkeypatch.setitem(sys.modules, "gateway", gw)
        monkeypatch.setitem(sys.modules, "gateway.outbound", outbound)
        monkeypatch.setitem(sys.modules, "gateway.outbound.send", send)
        monkeypatch.setitem(sys.modules, "gateway.whatsapp_identity", identity)
    else:
        for name in ("gateway", "gateway.outbound", "gateway.outbound.send", "gateway.whatsapp_identity"):
            monkeypatch.setitem(sys.modules, name, None)

    if secret_scope:
        agent_pkg = types.ModuleType("agent")
        scope = types.ModuleType("agent.secret_scope")
        scope.load_env_file = lambda path: {}
        agent_pkg.secret_scope = scope
        monkeypatch.setitem(sys.modules, "agent", agent_pkg)
        monkeypatch.setitem(sys.modules, "agent.secret_scope", scope)
    else:
        monkeypatch.setitem(sys.modules, "agent", None)
        monkeypatch.setitem(sys.modules, "agent.secret_scope", None)


def _create_state_db(home: Path, *, include_usage: bool = True, usage_cols: str | None = None,
                     sessions_archived: bool = True) -> None:
    archived_col = ", archived INTEGER DEFAULT 0" if sessions_archived else ""
    default_usage = ("model TEXT, billing_provider TEXT, billing_base_url TEXT, input_tokens INTEGER,"
                     " output_tokens INTEGER, cache_read_tokens INTEGER, cache_write_tokens INTEGER,"
                     " estimated_cost_usd REAL")
    db = sqlite3.connect(home / "state.db")
    try:
        db.executescript(f"""
            CREATE TABLE session_admissions (
                seq INTEGER PRIMARY KEY, request_id TEXT, status TEXT, outcome TEXT,
                target_session_id TEXT, principal_id TEXT, admission_id TEXT
            );
            CREATE TABLE sessions (
                id TEXT PRIMARY KEY, title TEXT{archived_col}, estimated_cost_usd REAL, started_at REAL
            );
            CREATE TABLE messages (
                id INTEGER PRIMARY KEY, session_id TEXT, role TEXT, content TEXT, tool_calls TEXT,
                tool_call_id TEXT, tool_name TEXT, reasoning TEXT, reasoning_content TEXT, timestamp REAL
            );
        """)
        if include_usage:
            db.execute(f"CREATE TABLE session_model_usage ({usage_cols or default_usage})")
        db.commit()
    finally:
        db.close()


def test_self_check_verifies_session_model_usage_and_ignores_whatsapp_only_hooks(tmp_path, monkeypatch):
    _install_runtime_modules(monkeypatch, whatsapp=False, secret_scope=False)
    _create_state_db(tmp_path)

    # Broken WhatsApp / secret_scope hooks do not stop the scheduler.
    assert hermes_bridge.self_check(tmp_path) == []

    # Missing session_model_usage columns are caught so spend tracking never silently stalls.
    bad_cols = tmp_path / "bad_cols"
    bad_cols.mkdir()
    _create_state_db(bad_cols, usage_cols="model TEXT, input_tokens INTEGER, output_tokens INTEGER")
    problems = hermes_bridge.self_check(bad_cols)
    assert len(problems) == 1 and "session_model_usage table has no" in problems[0]
    assert "billing_provider" in problems[0] and "estimated_cost_usd" in problems[0]

    # Missing session_model_usage table or sessions.archived column is caught too.
    missing_table = tmp_path / "no_usage"
    missing_table.mkdir()
    _create_state_db(missing_table, include_usage=False, sessions_archived=False)
    problems = hermes_bridge.self_check(missing_table)
    assert "the session database's sessions table has no archived" in problems
    assert "the session database has no session_model_usage table" in problems


def test_doctor_check_reports_whatsapp_and_secret_scope_breaks(tmp_path, monkeypatch, capsys):
    _install_runtime_modules(monkeypatch, whatsapp=False, secret_scope=False)
    _create_state_db(tmp_path)

    found = hermes_bridge.doctor_check(tmp_path)
    assert any("outbound sender" in item for item in found)
    assert any("WhatsApp identity" in item for item in found)
    assert any("secret_scope" in item for item in found)
    assert hermes_bridge._main(["--doctor", str(tmp_path)]) == 1
    assert "secret_scope" in capsys.readouterr().out

    _install_runtime_modules(monkeypatch, whatsapp=True, secret_scope=True)
    monkeypatch.setenv("DEALORA_RUNTIME_PATH", json.dumps([str(tmp_path)]))
    assert hermes_bridge.doctor_check(tmp_path) == []
    assert hermes_bridge._main(["--doctor", str(tmp_path)]) == 0
    assert capsys.readouterr().out == ""
