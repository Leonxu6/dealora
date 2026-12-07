"""dealora status and dealora doctor read the business database: what they call a problem."""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "employee" / "scripts"))

import status  # noqa: E402
from dealora.store import Store  # noqa: E402  (status.py put <repo>/plugin on the path)


def _profile(tmp_path: Path) -> Store:
    db = tmp_path / "plugin-data" / "dealora" / "dealora.db"
    db.parent.mkdir(parents=True)
    return Store(db)


def test_a_failed_runtime_check_and_a_blocked_session_are_problems(tmp_path, capsys):
    store = _profile(tmp_path)
    status.main([str(tmp_path), "--problems"])
    assert capsys.readouterr().out.strip() == ""

    store.meta_set("scheduler_problems", "the session database's messages table has no reasoning; "
                                         "the runtime's time zone module did not load: boom")
    store.meta_set("lost_turns_note", "a turn cut by a gateway crash blocks her main session, and acknowledging it failed")
    status.main([str(tmp_path), "--problems"])
    assert capsys.readouterr().out.splitlines() == [
        "the scheduler feeds her nothing: the session database's messages table has no reasoning",
        "the scheduler feeds her nothing: the runtime's time zone module did not load: boom",
        "a turn cut by a gateway crash blocks her main session, and acknowledging it failed",
    ]

    status.main([str(tmp_path)])
    assert "  problem: the scheduler feeds her nothing: the session database's messages table has no reasoning" \
        in capsys.readouterr().out.splitlines()


def test_a_cleared_block_is_no_longer_a_problem(tmp_path, capsys):
    store = _profile(tmp_path)
    store.meta_set("lost_turns_note", "")                 # what the scheduler writes once it got through
    status.main([str(tmp_path), "--problems"])
    assert capsys.readouterr().out.strip() == ""
