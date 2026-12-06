"""What the model says about a step, for the boss: a ``purpose`` line on every tool call, and a
short ``title`` and the ``company`` on every job it hands to a sub-agent.

These are extra arguments the system adds to the tools the model is offered. With each call the
model fills them in; before the call runs they are taken off again, so no tool ever receives
them. Hermes stores a call the way the model wrote it, so the lines stay in the session store,
which is where the workbench reads them for finished work. For a call that is running right now
the workbench asks this module (``recorded``), because the live tool event Hermes sends to the
screen is made after the lines are taken off.

Two middleware callbacks, registered in ``__init__``:

- ``add_fields``   (llm_request): adds the arguments to the tools in the request
- ``strip_fields`` (tool_request): removes them from a call and keeps what was said

The wording is fixed text for each of the boss's languages, written in that language with
examples in it (a model writes in the language of the instructions and examples beside the field
more than in the one a far-away note names). It is added the same way to every request, so the
request prefix the provider caches only changes when the boss changes language.
"""

from __future__ import annotations

from collections import OrderedDict
from datetime import datetime
from typing import Any

from . import core, messages
from .clock import TZ

FIELD = "purpose"
DISPATCH = "delegate_task"

# Calls that never get a purpose line: looking up which tools exist is plumbing, and a report or
# a question to the boss is itself written for the boss.
_WRITTEN_FOR_THE_BOSS = frozenset({"report_to_boss", "decision_ask"})
SKIPPED = frozenset({"tool_search", "tool_describe"}) | _WRITTEN_FOR_THE_BOSS

_GUIDE = {
    "zh-hant": ("必填，写在最前面。用一句话告诉老板这一步是为了什么，不是复述操作。"
                "老板不懂技术：不写工具名、命令、文件路径、内部编号，公司写名字。不超过 30 个字。"
                "用繁體中文書面語。例：「查這家公司近期有沒有招聘銷售」「確認官網上的電郵是否真實」。"),
    "zh": ("必填，写在最前面。用一句话告诉老板这一步是为了什么，不是复述操作。"
           "老板不懂技术：不写工具名、命令、文件路径、内部编号，公司写名字。不超过 30 个字。"
           "用简体中文。例：「查这家公司近期有没有招聘销售」「确认官网上的邮箱是否真实」。"),
    "en": ("Required, and first. One sentence telling the boss what this step is for, not a restatement of "
           "the action. The boss is not technical: no tool names, commands, file paths or internal ids; name "
           "companies by name. At most 15 words, in plain English. E.g. \"Check whether this company is hiring "
           "salespeople\", \"Confirm the email on their website is real\"."),
}
_TITLE = {
    "zh-hant": ("必填。这项工作在老板的工作台上显示的短标题：做什么、对谁，不超过 16 个字，不写编号和技能名。"
                "用繁體中文書面語。例：「調研艾克貿易」「再找五家連鎖烘焙店」「找北辰冷凍的聯絡人」。"),
    "zh": ("必填。这项工作在老板的工作台上显示的短标题：做什么、对谁，不超过 16 个字，不写编号和技能名。"
           "用简体中文。例：「调研艾克贸易」「再找五家连锁烘焙店」「找北辰冷冻的联系人」。"),
    "en": ("Required. The short title this job shows on the boss's workbench: what, and about whom; at most "
           "6 words, no ids or skill names, in plain English. E.g. \"Research Acme Trading\", \"Find five more "
           "bakery chains\", \"Find the buyer at Northstar Frozen\"."),
}
_COMPANY = {
    "zh-hant": "必填。这项工作是关于哪一家公司的：客户库里的 id、代号或完整名称。不针对某一家公司（找新公司、市场研究等）就写「无」。",
    "en": ("Required. Which company this job is about: its id in the customer list, its code or its full "
           "name. If it is not about one company (finding new companies, market research), write \"none\"."),
}
_COMPANY["zh"] = _COMPANY["zh-hant"]

# The purpose argument as offered in each of the boss's languages.
PROPERTY: dict[str, dict[str, Any]] = {
    lang: {"type": "string", "description": _GUIDE[lang]} for lang in messages.LANGUAGES}
# Only on delegate_task: what the job is called on the boss's screen, and which company it is about.
DISPATCH_PROPERTIES: dict[str, dict[str, dict[str, Any]]] = {
    lang: {"title": {"type": "string", "description": _TITLE[lang]},
           "company": {"type": "string", "description": _COMPANY[lang]}} for lang in messages.LANGUAGES}
# Each argument's wording in every language. Found on a tool that was offered once already (the
# runtime can hand over the same tool list again), it is ours, in whichever language it was then.
_OURS: dict[str, list[dict[str, Any]]] = {FIELD: list(PROPERTY.values())}
for _fields in DISPATCH_PROPERTIES.values():
    for _field, _spec in _fields.items():
        _OURS.setdefault(_field, []).append(_spec)
_NO_COMPANY = ("", "无", "無", "没有", "沒有", "不适用", "不適用", "none", "n/a", "-", "—")

_KEEP = 3000
_stated: OrderedDict[str, dict[str, Any]] = OrderedDict()      # tool_call_id → what the model said
_latest: dict[str, dict[str, Any]] = {}                        # session id → its most recent purpose line
_own: set[str] = set()      # tools that define a "purpose" argument of their own: left exactly as they are


def _named_schema(tool: Any) -> tuple[str, dict[str, Any] | None, str]:
    """(tool name, the dict holding its parameters, the key they sit under) for the request
    shapes providers use: chat completions, responses, and Anthropic messages."""
    if not isinstance(tool, dict):
        return "", None, ""
    function = tool.get("function")
    if isinstance(function, dict):
        return str(function.get("name") or ""), function, "parameters"
    if "input_schema" in tool:
        return str(tool.get("name") or ""), tool, "input_schema"
    if tool.get("type") in (None, "function") and tool.get("name"):
        return str(tool["name"]), tool, "parameters"
    return "", None, ""


def _language() -> str:
    return messages.language(core.setting("language"))


def _fields_for(name: str, lang: str | None = None) -> dict[str, dict[str, Any]]:
    lang = messages.language(lang)
    fields = {FIELD: PROPERTY[lang]}
    if name == DISPATCH:
        fields.update(DISPATCH_PROPERTIES[lang])
    return fields


def add_fields(request: dict[str, Any], **_: Any) -> dict[str, Any] | None:
    tools = request.get("tools") if isinstance(request, dict) else None
    if not isinstance(tools, list):
        return None
    lang = _language()
    changed = False
    for tool in tools:
        name, holder, key = _named_schema(tool)
        if not name or holder is None or name in SKIPPED:
            continue
        schema = holder.get(key)
        if not isinstance(schema, dict):
            schema = {"type": "object", "properties": {}}
        properties = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        if FIELD in properties and properties[FIELD] not in _OURS[FIELD]:
            _own.add(name)
            continue
        wanted = _fields_for(name, lang)
        # The tool's own arguments, without ours from an earlier offer (perhaps in another language).
        theirs = {field: spec for field, spec in properties.items()
                  if not (field in wanted and spec in _OURS.get(field, ()))}
        fields = {field: spec for field, spec in wanted.items() if field not in theirs}
        required = schema.get("required") if isinstance(schema.get("required"), list) else []
        offered = {**schema, "type": schema.get("type") or "object",
                   "properties": {**fields, **theirs},
                   "required": [*fields, *(item for item in required if item not in fields)]}
        if offered != holder.get(key):
            holder[key] = offered
            changed = True
    return {"request": request, "source": "dealora", "reason": "purpose"} if changed else None


def _line(value: Any, limit: int) -> str | None:
    return value.strip()[:limit] if isinstance(value, str) and value.strip() else None


def strip_fields(tool_name: str, args: dict[str, Any], session_id: str = "", tool_call_id: str = "",
                 **_: Any) -> dict[str, Any] | None:
    if not isinstance(args, dict) or tool_name in _own:
        return None
    if tool_name in SKIPPED:
        # Not asked for here, but a model that fills it in everywhere else sometimes adds it anyway.
        # Only our own two tools are tidied: we know their arguments; Hermes's lookups are left alone.
        if FIELD not in args or tool_name not in _WRITTEN_FOR_THE_BOSS:
            return None
        return {"args": {key: value for key, value in args.items() if key != FIELD},
                "source": "dealora", "reason": "purpose"}
    # delegate_task's own schema may be read without our fields (a sub-agent's follow-up, an older
    # session): only what we added is taken off, and only when the purpose line shows we added it.
    fields = [field for field in _fields_for(tool_name) if field in args]
    if FIELD not in fields:
        return None
    said = {"tool": tool_name, "session_id": session_id or "", "at": datetime.now(TZ).isoformat(timespec="seconds"),
            "purpose": _line(args.get(FIELD), 300)}
    if tool_name == DISPATCH:
        said["title"] = _line(args.get("title"), 60)
        company = _line(args.get("company"), 200)
        said["company"] = None if (company or "").lower() in _NO_COMPANY else company
    if tool_call_id:
        _stated[tool_call_id] = said
        while len(_stated) > _KEEP:
            _stated.popitem(last=False)
    if session_id and said["purpose"]:
        if len(_latest) > 500:
            _latest.clear()
        _latest[session_id] = {"purpose": said["purpose"], "at": said["at"]}
    return {"args": {key: value for key, value in args.items() if key not in fields},
            "source": "dealora", "reason": "purpose"}


def stated(tool_call_id: str) -> dict[str, Any]:
    """What the model said with this call (purpose, and for a job its title and company)."""
    return dict(_stated.get(tool_call_id) or {})


def recorded(tool_call_ids: list[str]) -> dict[str, str]:
    """Purpose lines of calls made since this process started, for the calls asked about."""
    out = {}
    for call_id in tool_call_ids:
        said = _stated.get(call_id)
        if said and said.get("purpose"):
            out[call_id] = said["purpose"]
    return out


def latest(session_id: str | None) -> dict[str, Any] | None:
    """The purpose of the step a session took most recently: what a running job is doing now."""
    return dict(_latest[session_id]) if session_id and session_id in _latest else None


def of(args: Any) -> str | None:
    """The purpose line carried by a stored call's arguments, if it has one."""
    return _line(args.get(FIELD), 300) if isinstance(args, dict) else None
