"""Shared state for the Dealora plugin: the store, the profile home, settings, small helpers."""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .clock import TZ
from .store import Store, now_iso, parse_iso

logger = logging.getLogger(__name__)

_ctx: Any = None
_store: Store | None = None
_home: Path | None = None
_engine: Any = None
_settings: dict[str, Any] = {}

# Tunables under plugins.entries.dealora.settings, with the phase-1 defaults.
DEFAULTS: dict[str, Any] = {
    "sender": "Dora <dora@dealora.example>",
    "follow_up_hours": 72,
    "send_window": "always",
    "idle_minutes": 60,            # feed an "idle" event after this long with nothing to do
    "daily_cap_cny": 10,           # daily spend cap; at the cap only buyer replies, the boss and the daily review get through
    "usd_cny": 7.2,                # Hermes estimates cost in USD
    "low_water": 5,                # fewer ready-to-email companies than this raises a "prospects low" event
    "max_workers": 3,              # sub-agents running at once
    "worker_overdue_minutes": 45,  # a sub-agent running longer than this is reported to the employee
    "review_time": "18:00",        # daily review, the employee's local time
    "purpose_field": True,         # ask the model for a one-line purpose with every tool call
    "scheduler": True,             # a lab profile used only to try wording turns the engine off
    "language": "zh-hant",         # what she speaks to the boss in: zh-hant / zh / en
}
# Settings the boss changes from the workbench: kept in the database, they win over the config file.
STORED = ("language", "review_time")


def init(ctx: Any) -> None:
    global _ctx, _store, _home
    _ctx = ctx
    directory = data_dir()
    _home = directory.parent.parent          # <profile home>/plugin-data/dealora
    _store = Store(directory / "dealora.db")
    refresh_settings()
    set_clock()


def set_clock() -> str:
    """Put the clock on the profile's time zone (Hermes's own ``timezone`` setting, which setup
    writes from the company profile), or the computer's when it is unset or unknown."""
    from . import hermes_bridge
    wanted = hermes_bridge.configured_timezone()
    try:
        zone = _store.set_zone(wanted)
    except ValueError:
        logger.warning("dealora: unknown time zone %r; using the computer's", wanted)
        zone = _store.set_zone(None)
    return zone


def ctx() -> Any:
    return _ctx


def set_engine(engine: Any) -> None:
    global _engine
    _engine = engine


def engine() -> Any:
    """The scheduler engine of this process (its thread only runs in the gateway)."""
    return _engine


def store() -> Store:
    if _store is None:  # tools called before register() finished: shouldn't happen
        raise RuntimeError("dealora plugin not initialised")
    return _store


def data_dir() -> Path:
    try:
        from plugins.plugin_storage import plugin_data_dir
        return Path(plugin_data_dir("dealora"))
    except Exception:  # outside Hermes (tests)
        home = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
        path = home / "plugin-data" / "dealora"
        path.mkdir(parents=True, exist_ok=True)
        return path


def hermes_home() -> Path:
    """The employee profile's home, fixed when the plugin loaded. The plugin's own threads must
    not ask Hermes for "the current home": in the shared gateway that is the launch profile's."""
    if _home is not None:
        return _home
    return Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes")).expanduser()


def desk() -> Path:
    """The employee's persistent working directory."""
    path = hermes_home() / "desk"
    path.mkdir(parents=True, exist_ok=True)
    return path


def worklog_dir() -> Path:
    """The daily work logs, on the desk so the employee can also open them as files."""
    return desk() / "worklog"


def skills_dir() -> Path:
    """Where the employee's skills live: <profile home>/employee/skills, which setup renders from
    the templates and the company profile (employee/onboard.py)."""
    override = setting("skills_dir", "")
    return Path(override).expanduser() if override else hermes_home() / "employee" / "skills"


def profile() -> str:
    name = getattr(_ctx, "profile_name", None)
    return name or os.environ.get("HERMES_PROFILE") or hermes_home().name or "default"


def refresh_settings() -> None:
    """Read this plugin's settings (plugins.entries.dealora.settings.*) from the profile's config.
    Call it only where Hermes knows which profile is current: register() and hooks. The plugin's
    own threads see the launch profile's config in the shared gateway, so they use this copy."""
    global _settings
    fresh: dict[str, Any] = {}
    for key in (*DEFAULTS, "skills_dir"):
        try:
            value = _ctx.get_config(key, default=None)
        except Exception:
            value = None
        if value is not None:
            fresh[key] = value
    _settings = fresh


def setting(key: str, default: Any = None) -> Any:
    if default is None:
        default = DEFAULTS.get(key)
    if key in STORED and _store is not None:
        try:
            stored = _store.setting_get(key)
        except Exception:
            stored = None
        if stored not in (None, ""):
            return stored
    value = _settings.get(key)
    return default if value is None else value


def number(key: str) -> float:
    try:
        return float(setting(key))
    except (TypeError, ValueError):
        return float(DEFAULTS[key])


def sender() -> str:
    return str(setting("sender"))


def follow_up_hours() -> float:
    return number("follow_up_hours")


def in_child() -> bool:
    """True when the calling tool or hook runs for a sub-agent (a delegate_task child)."""
    try:
        return bool(_ctx.in_delegated_child())
    except Exception:
        return False


def now() -> datetime:
    return datetime.now(TZ)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def parse_when(value: str | None) -> datetime | None:
    if not value:
        return None
    return parse_iso(value)


def iso(dt: datetime) -> str:
    return dt.astimezone(TZ).isoformat(timespec="minutes")


def json_out(**data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, default=str)


def now_label() -> str:
    return now_iso()
