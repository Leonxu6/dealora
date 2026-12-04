"""Guardrails: what is refused and, as important, what is not."""

from pathlib import Path

import pytest

from dealora import guards

HOME = Path("/Users/someone/.hermes/profiles/dora")

BLOCKED = [
    ("terminal", {"command": "sqlite3 ~/.hermes/profiles/dora/plugin-data/dealora/dealora.db 'select * from companies'"}),
    ("terminal", {"command": "cp dealora.db /tmp/x.db"}),
    ("terminal", {"command": "sqlite3 ../state.db .tables"}),
    ("terminal", {"command": "cat ~/.hermes/kanban.db | head"}),
    ("terminal", {"command": "ls", "workdir": "/Users/someone/.hermes/profiles/dora/plugin-data/dealora"}),
    ("terminal", {"command": "hermes cron list"}),
    ("terminal", {"command": "cd /tmp && hermes -p dora gateway restart"}),
    ("terminal", {"command": "echo ok; hermes"}),
    ("terminal", {"command": "cat ~/.hermes/profiles/dora/.env"}),
    ("terminal", {"command": "grep KEY .env.local"}),
    ("terminal", {"command": "cat ~/.hermes/auth.json"}),
    ("terminal", {"command": "cat ~/.hermes/dealora/webhook-secret"}),
    ("terminal", {"command": "nc -U ~/.hermes/gateway.sock"}),
    ("execute_code", {"code": "import sqlite3\ndb = sqlite3.connect('/x/plugin-data/dealora/dealora.db')"}),
    ("execute_code", {"code": "import subprocess\nsubprocess.run(['hermes', 'kanban', 'list'])"}),
    ("execute_code", {"code": "print(open('.env').read())"}),
    ("browser_exec", {"code": "open('/Users/someone/.hermes/profiles/dora/state.db', 'rb').read()"}),
    ("read_file", {"path": "~/.hermes/profiles/dora/.env"}),
    ("read_file", {"path": "/Users/someone/.hermes/profiles/dora/plugin-data/dealora/blocked.jsonl"}),
    ("read_file", {"path": "../state.db"}),                       # relative to the desk
    ("read_file", {"path": "/Users/someone/.hermes/profiles/dora/state.db-wal"}),
    ("write_file", {"path": "/Users/someone/.hermes/auth.json", "content": "{}"}),
    ("patch", {"path": "../plugin-data/dealora/dealora.db", "old_string": "a", "new_string": "b"}),
    ("search_files", {"pattern": "API_KEY", "path": "/Users/someone/.hermes"}),
    ("search_files", {"pattern": "API_KEY", "path": "/Users/someone/.hermes/profiles/dora"}),
    ("search_files", {"pattern": "API_KEY", "path": "/Users/someone"}),
    ("search_files", {"pattern": "API_KEY", "path": "/"}),
]

ALLOWED = [
    ("terminal", {"command": "ls -la notes && wc -l notes/acme.md"}),
    ("terminal", {"command": "curl -s https://example.com/about | head -50"}),
    ("terminal", {"command": "ls ~/.hermes/profiles/dora/desk/knowledge"}),
    ("terminal", {"command": "python3 -c \"import os; print(os.environ.get('HOME'))\""}),
    ("terminal", {"command": "source .venv/bin/activate && pip list"}),
    ("terminal", {"command": "git clone https://github.com/NousResearch/hermes-agent /tmp/h"}),
    ("terminal", {"command": "sqlite3 notes/research.db 'select 1'"}),
    ("terminal", {"command": "echo 'state.dbx and mystate.db are fine'"}),
    ("execute_code", {"code": "import json\nprint(json.dumps({'env': 'prod'}))\nconfig.env = 1"}),
    ("execute_code", {"code": "import requests\nprint(requests.get('https://hermes.example/x').status_code)"}),
    ("read_file", {"path": "notes/acme-ltd.md"}),
    ("read_file", {"path": "/Users/someone/.hermes/profiles/dora/desk/worklog/2026-12-03.md"}),
    ("read_file", {"path": "/Users/someone/sales/employee/skills/follow-up/SKILL.md"}),
    ("write_file", {"path": "knowledge/market.md", "content": "…"}),
    ("search_files", {"pattern": "物流"}),
    ("search_files", {"pattern": "物流", "path": "notes"}),
    ("search_files", {"pattern": "物流", "path": "/Users/someone/.hermes/profiles/dora/desk"}),
    ("search_files", {"pattern": "follow", "path": "/Users/someone/sales/employee/skills"}),
    ("web_search", {"query": "hermes dealora.db state.db .env"}),         # not a tool that touches the machine
    ("company_get", {"company": "acme-ltd"}),
]


@pytest.mark.parametrize("tool,args", BLOCKED)
def test_blocked(tool, args):
    reason = guards.check(tool, args, HOME)
    assert reason and "被系统拦下" in reason and "业务工具" in reason


@pytest.mark.parametrize("tool,args", ALLOWED)
def test_allowed(tool, args):
    assert guards.check(tool, args, HOME) is None


def test_refusals_are_logged(tmp_path):
    guards.log_blocked(tmp_path, "terminal", {"command": "hermes cron list"}, "调用 Hermes 命令行", child=True,
                       session_id="child-1")
    guards.log_blocked(tmp_path / "missing-dir", "terminal", {}, "x", child=False)       # never raises
    lines = (tmp_path / "blocked.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1 and '"child": true' in lines[0] and "hermes cron list" in lines[0]
