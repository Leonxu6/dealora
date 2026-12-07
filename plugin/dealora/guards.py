"""Guardrails checked before a tool runs, for the main session and every sub-agent.

Three things are refused outright, whoever asks and whether or not anyone is watching:
touching the business database or Hermes's own databases directly, running the Hermes
command line, and reading secret files. Business data has tools for every read and write.

The check is on the text of the call, so it errs towards refusing. Every refusal is logged
to blocked.jsonl in the plugin's data directory, to tune the rules from what really happened.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from .clock import TZ

logger = logging.getLogger(__name__)

HINT = "业务数据请用业务工具：company_*、email_*、agenda_*、decision_*、work_order_*、worklog_get。"
# When the check itself breaks, the call is refused: these tools reach files, code and the shell.
UNCHECKED = "这次调用没有执行：系统的安全检查出错了，没能确认它安全。换一种做法；一直这样就告诉老板。"

# (pattern, what it is) checked against shell commands and code.
_TEXT_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"dealora(-host)?\.db(?!\w)|plugin-data/dealora"), "直接读写业务数据库"),
    (re.compile(r"(?<![\w-])(state|kanban)\.db(?!\w)"), "直接读写 Hermes 的数据库"),
    (re.compile(r"(?<![\w./-])hermes(?![\w./-])"), "调用 Hermes 命令行"),
    (re.compile(r"(?<![\w-])\.env(?![\w-])|auth\.json|webhook[-_]secret|gateway\.sock"), "读取密钥或凭证文件"),
)
_PROTECTED_NAMES = re.compile(r"^(dealora(-host)?\.db|state\.db|kanban\.db|\.env|auth\.json|gateway\.sock|webhook[-_]secret)")
_TEXT_ARGS = {"terminal": ("command", "workdir"), "execute_code": ("code",), "browser_exec": ("code",),
              "process_manage": ("data",)}
_PATH_TOOLS = ("read_file", "write_file", "patch", "search_files")


def _expand(path: str, base: Path) -> Path:
    candidate = Path(path).expanduser()
    if not candidate.is_absolute():
        candidate = base / candidate
    try:
        return candidate.resolve()
    except OSError:
        return candidate


def _path_problem(tool_name: str, path: str, home: Path) -> str | None:
    home = home.resolve()
    target = _expand(path, home / "desk")
    for part in target.parts:
        if _PROTECTED_NAMES.match(part):
            return "读写数据库或密钥文件"
    if target == home / "plugin-data" or (home / "plugin-data") in target.parents:
        return "直接读写业务数据目录"
    if tool_name == "search_files":
        # A search rooted at or above the profile home would sweep the secrets and databases in.
        root = home.parent.parent if home.parent.name == "profiles" else home      # ~/.hermes
        if target == root or target in root.parents or target == home or target == home.parent:
            return "在包含密钥和数据库的目录里搜索"
    return None


def check(tool_name: str, args: dict[str, Any] | None, home: Path) -> str | None:
    """The reason this call is refused, or None to let it through."""
    args = args or {}
    reason = None
    if tool_name in _TEXT_ARGS:
        text = "\n".join(str(args.get(key) or "") for key in _TEXT_ARGS[tool_name])
        reason = next((what for pattern, what in _TEXT_RULES if pattern.search(text)), None)
    elif tool_name in _PATH_TOOLS:
        path = args.get("path")
        if isinstance(path, str) and path.strip():
            reason = _path_problem(tool_name, path.strip(), Path(home))
        elif tool_name == "search_files":
            reason = None                  # no path: Hermes searches the working directory (the desk)
    if reason is None:
        return None
    return f"这次调用被系统拦下了：不允许{reason}。{HINT}"


def log_blocked(directory: Path, tool_name: str, args: dict[str, Any] | None, reason: str, *, child: bool,
                session_id: str | None = None) -> None:
    try:
        line = json.dumps({"at": datetime.now(TZ).isoformat(timespec="seconds"), "tool": tool_name, "child": child,
                           "session": session_id, "reason": reason,
                           "args": {k: str(v)[:500] for k, v in (args or {}).items()}}, ensure_ascii=False)
        with open(Path(directory) / "blocked.jsonl", "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except OSError:
        logger.debug("dealora: could not log a blocked call", exc_info=True)
