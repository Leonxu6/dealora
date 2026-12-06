#!/usr/bin/env python3
"""Make a sales employee for one company.

    onboard.py ask    HOME [--preset NAME] [--answers FILE] [--set KEY=VALUE ...] [--yes]
    onboard.py render HOME [--force]
    onboard.py show   HOME
    onboard.py get    HOME KEY

HOME is the Hermes profile the employee lives in. ``ask`` interviews the boss (or takes a
preset's answers) and writes HOME/employee/company.json. ``render`` turns the templates next to
this file into the employee's job description (HOME/SOUL.md), skills (HOME/employee/skills) and
company notes (HOME/desk/knowledge), filled in with those answers.

How a template is filled. ``{{dotted.key}}`` takes its value from, strongest first: the
company's answers; the region pack whose ``match`` names the company's region
(regions/<name>/region.json, whose Markdown files become ``region.<file name>``); and DEFAULTS
below. A value may itself hold placeholders. A key nobody defines is an error, so a typo never
reaches the employee's prompt. A placeholder alone on its line that comes out empty takes the
line with it.

Presets. presets/<name>/ holds one company's answers (company.json) and may bring its own copy
of any part of the employee: SOUL.md, a skill folder (skills/<name>/), the knowledge folder. A
part the preset brings replaces the rendered one whole and is copied byte for byte, so a preset
reproduces its employee exactly.

What the boss or the employee changed is kept. Every file written is recorded with its hash in
HOME/employee/rendered.json. On the next render, a file that no longer matches its record is
left alone and the new version goes to HOME/employee/pending/ instead (--force replaces it, after
a backup). Whatever was in the way the first time moves to HOME/employee/backup/.

Standard library only: it runs before anything else is installed.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import locale
import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent          # <repo>/employee
REPO = HERE.parent


def _load_clock():
    # The plugin's clock, without importing the plugin (which needs Hermes).
    spec = importlib.util.spec_from_file_location("dealora_clock", REPO / "plugin" / "dealora" / "clock.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


clock = _load_clock()

# Answers nobody gave. The region pack and the company's own answers go on top.
DEFAULTS: dict[str, Any] = {
    "company": {
        "name": "", "website": "（老板没有填写）", "sells": "", "customers": "", "region": "",
        "proof": "没有。老板还没有给出可以对外说的案例、客户名字或数字",
    },
    "goal": {"meeting": "线上会谈", "per_week": 3},
    "first_ask": "约一次{{goal.meeting}}",
    "emails": {"language": "用对方网站的语言写；拿不准就用英文。"},
    "sender": "Dora <dora@example.com>",
    "timezone": "",
    "boss_language": "zh",
    "preset": None,
}
REQUIRED = ("company.name", "company.sells", "company.customers", "company.region")
REGION_SLOTS = ("find_companies", "market_research", "research_company")
LANGUAGES = ("en", "zh-hant", "zh")

PLACEHOLDER = re.compile(r"\{\{\s*([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*\}\}")
# Han, kana and hangul: where a Latin word right next to them reads better with a space between.
_IDEOGRAPH = re.compile("[\u3400-\u4dbf\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")


class OnboardError(Exception):
    pass


# ---------------------------------------------------------------------------------------------
# Answers


def employee_dir(home: Path) -> Path:
    return home / "employee"


def answers_path(home: Path) -> Path:
    return employee_dir(home) / "company.json"


def load_answers(home: Path) -> dict[str, Any]:
    path = answers_path(home)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise OnboardError(f"{path} is not valid JSON: {exc}") from None
    if not isinstance(data, dict):
        raise OnboardError(f"{path} should hold a JSON object")
    return data


def save_answers(home: Path, answers: dict[str, Any]) -> Path:
    path = answers_path(home)
    _write_atomic(path, (json.dumps(answers, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return path


def preset_dir(name: str) -> Path:
    path = HERE / "presets" / name
    if not (path / "company.json").is_file():
        known = sorted(p.name for p in (HERE / "presets").iterdir() if (p / "company.json").is_file())
        raise OnboardError(f"unknown preset {name!r}; presets: {', '.join(known) or 'none'}")
    return path


def get(data: dict[str, Any], key: str) -> Any:
    node: Any = data
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def put(data: dict[str, Any], key: str, value: Any) -> None:
    *parents, last = key.split(".")
    node = data
    for part in parents:
        node = node.setdefault(part, {})
        if not isinstance(node, dict):
            raise OnboardError(f"{key}: {part} is not a group of answers")
    node[last] = value


def merged(*layers: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for layer in layers:
        for key, value in layer.items():
            if isinstance(value, dict) and isinstance(out.get(key), dict):
                out[key] = merged(out[key], value)
            else:
                out[key] = value
    return out


def missing(answers: dict[str, Any]) -> list[str]:
    return [key for key in REQUIRED if not str(get(answers, key) or "").strip()]


def check(answers: dict[str, Any]) -> None:
    gaps = missing(answers)
    if gaps:
        raise OnboardError("the company profile is missing " + ", ".join(gaps))
    zone = answers.get("timezone")
    if zone and not clock.valid(zone):
        raise OnboardError(f"unknown time zone {zone!r} (use a name like Asia/Singapore)")
    language = answers.get("boss_language")
    if language and language not in LANGUAGES:
        raise OnboardError(f"boss_language must be one of {', '.join(LANGUAGES)}")
    per_week = get(answers, "goal.per_week")
    if per_week is not None and not (isinstance(per_week, int) and per_week > 0):
        raise OnboardError("goal.per_week must be a whole number above zero")


# ---------------------------------------------------------------------------------------------
# Region packs


def region_pack(region: str) -> tuple[str | None, dict[str, Any], dict[str, str]]:
    """The pack whose ``match`` names this region: (name, defaults, region.* slots)."""
    text = region.strip().lower()
    folder = HERE / "regions"
    for pack in sorted(folder.iterdir()) if folder.is_dir() else []:
        meta_file = pack / "region.json"
        if not meta_file.is_file():
            continue
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        for token in meta.get("match", []):
            token = token.lower()
            hit = (re.search(rf"(?<![a-z]){re.escape(token)}(?![a-z])", text) if token.isascii()
                   else token in text)
            if hit:
                slots = {p.stem: p.read_text(encoding="utf-8").rstrip("\n") for p in sorted(pack.glob("*.md"))}
                return pack.name, meta.get("defaults", {}), slots
    return None, {}, {}


# Countries whose name is not in their zone's name, with one zone for the whole country.
COUNTRY_ZONES = {
    "japan": "Asia/Tokyo", "日本": "Asia/Tokyo", "malaysia": "Asia/Kuala_Lumpur", "马来西亚": "Asia/Kuala_Lumpur",
    "china": "Asia/Shanghai", "mainland": "Asia/Shanghai", "中国": "Asia/Shanghai", "内地": "Asia/Shanghai",
    "大陆": "Asia/Shanghai", "深圳": "Asia/Shanghai", "广州": "Asia/Shanghai", "上海": "Asia/Shanghai",
    "北京": "Asia/Shanghai", "taiwan": "Asia/Taipei", "台湾": "Asia/Taipei", "臺灣": "Asia/Taipei",
    "macau": "Asia/Macau", "macao": "Asia/Macau", "澳门": "Asia/Macau", "澳門": "Asia/Macau",
    "korea": "Asia/Seoul", "韩国": "Asia/Seoul", "thailand": "Asia/Bangkok", "泰国": "Asia/Bangkok",
    "vietnam": "Asia/Ho_Chi_Minh", "越南": "Asia/Ho_Chi_Minh", "philippines": "Asia/Manila", "菲律宾": "Asia/Manila",
    "indonesia": "Asia/Jakarta", "印尼": "Asia/Jakarta", "india": "Asia/Kolkata", "印度": "Asia/Kolkata",
    "uae": "Asia/Dubai", "emirates": "Asia/Dubai", "阿联酋": "Asia/Dubai", "uk": "Europe/London",
    "united kingdom": "Europe/London", "england": "Europe/London", "britain": "Europe/London", "英国": "Europe/London",
    "germany": "Europe/Berlin", "德国": "Europe/Berlin", "france": "Europe/Paris", "法国": "Europe/Paris",
    "netherlands": "Europe/Amsterdam", "荷兰": "Europe/Amsterdam", "new zealand": "Pacific/Auckland",
    "新西兰": "Pacific/Auckland",
}


def zone_for(region: str) -> str | None:
    """The time zone a region names, if it names one: a city in its zone name (Singapore, New
    York, Kuala Lumpur), the Chinese name the clock labels it with (新加坡), or a country with one
    zone (Japan, 德国). Countries with several zones (the US, Australia) are left to the boss."""
    text = region.strip().lower()
    if not text:
        return None
    for name, zone in COUNTRY_ZONES.items():
        if (re.search(rf"(?<![a-z]){re.escape(name)}(?![a-z])", text) if name.isascii() else name in text):
            return zone
    for zone, label in clock.LABELS.items():
        place = label.removesuffix("时间").strip()
        if place and not place.isascii() and place in text:
            return zone
    from zoneinfo import available_timezones
    best = None
    for zone in available_timezones():
        if "/" not in zone or zone.startswith(("Etc/", "SystemV/", "US/", "Canada/", "Brazil/", "Mexico/", "Chile/")):
            continue                                   # old aliases: Japan, US/Pacific, Etc/GMT+8
        place = zone.rsplit("/", 1)[-1].replace("_", " ").lower()
        if len(place) > 3 and re.search(rf"(?<![a-z]){re.escape(place)}(?![a-z])", text):
            if best is None or len(place) > len(best[1]):
                best = (zone, place)
    return best[0] if best else None


def context(answers: dict[str, Any]) -> dict[str, Any]:
    """Everything a template may name."""
    _, region_defaults, slots = region_pack(str(get(answers, "company.region") or ""))
    ctx = merged(DEFAULTS, region_defaults, answers)
    zone = ctx.get("timezone") or zone_for(str(get(answers, "company.region") or "")) or clock.system_zone()
    ctx["tz"] = {"name": zone, "label": clock.label(zone)}
    ctx["region"] = {**{slot: "" for slot in REGION_SLOTS}, **slots}
    return ctx


# ---------------------------------------------------------------------------------------------
# Templates


def _value(ctx: dict[str, Any], key: str, where: str) -> str:
    node: Any = ctx
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            raise OnboardError(f"{where}: no value for {{{{{key}}}}}")
        node = node[part]
    if isinstance(node, (dict, list)):
        raise OnboardError(f"{where}: {{{{{key}}}}} is a group, not a value")
    return "" if node is None else str(node)


def fill(text: str, ctx: dict[str, Any], where: str = "template", depth: int = 0) -> str:
    """Fill every placeholder in ``text``. See the module docstring for the rules."""
    if depth > 8:
        raise OnboardError(f"{where}: placeholders nest too deep (does a value name itself?)")
    if "{{" not in text:
        return text

    def resolved(key: str) -> str:
        return fill(_value(ctx, key, where), ctx, where, depth + 1)

    lines = text.split("\n")
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        alone = PLACEHOLDER.fullmatch(line.strip())
        if alone:
            value = resolved(alone.group(1))
            if not value.strip():
                # Gone with its line; and when it stood between two blank lines, one of them too.
                if out and not out[-1].strip() and i + 1 < len(lines) and not lines[i + 1].strip():
                    i += 1
                i += 1
                continue
            indent = line[:len(line) - len(line.lstrip())]
            out.extend(indent + part if part else part for part in value.split("\n"))
        else:
            out.append(PLACEHOLDER.sub(lambda m, line=line: _spaced(line, m, resolved(m.group(1))), line))
        i += 1
    return "\n".join(out)


def _spaced(line: str, match: re.Match, value: str) -> str:
    """A Latin word put next to Chinese gets a space on that side: 约到 a video call."""
    if not value:
        return value
    before = line[match.start() - 1] if match.start() else ""
    after = line[match.end()] if match.end() < len(line) else ""
    if before and _IDEOGRAPH.match(before) and value[0].isascii() and value[0].isalnum():
        value = " " + value
    if after and _IDEOGRAPH.match(after) and value[-1].isascii() and value[-1].isalnum():
        value = value + " "
    return value


def _part(path: str) -> str:
    """The unit a preset replaces whole: SOUL.md, one skill folder, or the knowledge folder."""
    top, _, rest = path.partition("/")
    if top == "skills":
        return "skills/" + rest.split("/", 1)[0]
    return top


def _files(base: Path) -> dict[str, Path]:
    found: dict[str, Path] = {}
    if (base / "SOUL.md").is_file():
        found["SOUL.md"] = base / "SOUL.md"
    for top in ("skills", "knowledge"):
        root = base / top
        for path in sorted(root.rglob("*")) if root.is_dir() else []:
            rel = path.relative_to(base)
            if path.is_file() and not any(p.startswith(".") or p == "__pycache__" for p in rel.parts):
                found[rel.as_posix()] = path
    return found


def employee_files(answers: dict[str, Any]) -> dict[str, bytes]:
    """The employee's files for these answers: {path in the employee: content}."""
    ctx = context(answers)
    preset = answers.get("preset")
    own = _files(preset_dir(preset)) if preset else {}
    replaced = {_part(path) for path in own}
    out: dict[str, bytes] = {}
    for path, source in _files(HERE).items():
        if _part(path) in replaced:
            continue
        data = source.read_bytes()
        if source.suffix == ".md":
            data = fill(data.decode("utf-8"), ctx, path).encode("utf-8")
        out[path] = data
    for path, source in own.items():
        out[path] = source.read_bytes()
    return out


def target(home: Path, path: str) -> Path:
    if path == "SOUL.md":
        return home / "SOUL.md"
    top, _, rest = path.partition("/")
    if top == "skills":
        return employee_dir(home) / "skills" / rest
    if top == "knowledge":
        return home / "desk" / "knowledge" / rest
    raise OnboardError(f"no place for {path}")


# ---------------------------------------------------------------------------------------------
# Writing into the profile


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _ours(link: Path) -> bool:
    """A link the old setup made: it points into this repository."""
    try:
        return Path(os.path.realpath(link)).is_relative_to(REPO) or os.readlink(link).startswith(str(REPO))
    except OSError:
        return False


def _clear_way(home: Path, dest: Path, force: bool = False) -> str | None:
    """Make every folder from HOME down to ``dest`` a real folder. Links the old setup left
    (SOUL.md and desk/knowledge pointed into the repo) are removed; anyone else's are not
    written through unless forced. Returns why ``dest`` must be left alone, or None."""
    node = home
    for part in dest.relative_to(home).parts:
        node = node / part
        if node.is_symlink():
            if not (_ours(node) or force):
                return f"{node} is a link to {os.readlink(node)}"
            node.unlink()
        if node != dest and node.exists() and not node.is_dir():
            return f"{node} is in the way"
    return None


def render(home: Path, force: bool = False) -> dict[str, list[str]]:
    answers = load_answers(home)
    if not answers:
        raise OnboardError(f"no company profile at {answers_path(home)}; run `onboard.py ask` first")
    check(answers)
    files = employee_files(answers)

    record_file = employee_dir(home) / "rendered.json"
    record = json.loads(record_file.read_text(encoding="utf-8")) if record_file.is_file() else {}
    known: dict[str, str] = record.get("files", {})
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_root = employee_dir(home) / "backup" / stamp
    pending_root = employee_dir(home) / "pending"
    shutil.rmtree(pending_root, ignore_errors=True)

    report: dict[str, list[str]] = {"written": [], "unchanged": [], "edited": [], "kept": [], "removed": [],
                                    "backed_up": []}
    now_known: dict[str, str] = {}

    def backup(path: str, dest: Path) -> None:
        saved = backup_root / path
        saved.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(dest, saved)
        report["backed_up"].append(path)

    for path, data in sorted(files.items()):
        dest = target(home, path)
        blocked = _clear_way(home, dest, force)
        if blocked:
            _write_atomic(pending_root / path, data)
            report["kept"].append(f"{path} ({blocked})")
            continue
        new = _sha(data)
        if not dest.exists():
            _write_atomic(dest, data)
            now_known[path] = new
            report["written"].append(path)
            continue
        current = _sha(dest.read_bytes())
        if current == new:
            now_known[path] = new
            report["unchanged"].append(path)
        elif path in known and current == known[path]:
            _write_atomic(dest, data)                  # ours and untouched since: bring it up to date
            now_known[path] = new
            report["written"].append(path)
        elif path in known and not force:
            now_known[path] = known[path]              # changed by the boss or the employee: theirs stays
            if new != known[path]:
                _write_atomic(pending_root / path, data)
                report["kept"].append(path)
            else:
                report["edited"].append(path)          # and we have nothing new for it
        else:
            backup(path, dest)                         # in the way the first time, or --force
            _write_atomic(dest, data)
            now_known[path] = new
            report["written"].append(path)

    for path, sha in known.items():
        if path in files:
            continue
        dest = target(home, path)
        if dest.is_file() and not dest.is_symlink():
            changed = _sha(dest.read_bytes()) != sha
            if changed and not force:
                report["kept"].append(f"{path} (no longer part of the employee, but changed)")
                continue
            if changed:
                backup(path, dest)
            dest.unlink()
            report["removed"].append(path)
            _prune(dest.parent, home)

    region, _, _ = region_pack(str(get(answers, "company.region") or ""))
    _write_atomic(record_file, (json.dumps({
        "rendered_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "preset": answers.get("preset"), "region_pack": region, "files": now_known,
    }, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return report


def _prune(folder: Path, home: Path) -> None:
    stops = {home, home / "desk", employee_dir(home), employee_dir(home) / "skills", home / "desk" / "knowledge"}
    while folder not in stops and folder.is_dir() and not any(folder.iterdir()):
        folder.rmdir()
        folder = folder.parent


def status(home: Path) -> list[tuple[str, str]]:
    """Each file of the employee: ok, changed (by the boss or the employee) or missing."""
    record_file = employee_dir(home) / "rendered.json"
    known = json.loads(record_file.read_text(encoding="utf-8")).get("files", {}) if record_file.is_file() else {}
    rows = []
    for path, sha in sorted(known.items()):
        dest = target(home, path)
        if not dest.is_file():
            rows.append((path, "missing"))
        else:
            rows.append((path, "ok" if _sha(dest.read_bytes()) == sha else "changed"))
    return rows


# ---------------------------------------------------------------------------------------------
# The interview

_ZH = (os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG")
       or (locale.getlocale()[0] or "")).lower().startswith("zh")

# (key, required, English, 中文)
QUESTIONS = (
    ("company.name", True, "Company name", "公司名称"),
    ("company.website", False, "Website (optional)", "官网（可不填）"),
    ("company.sells", True, "What do you sell? One sentence a buyer would understand",
     "你们卖什么？用买家听得懂的一句话"),
    ("company.customers", True, "Who buys it? The kinds of companies or organisations",
     "谁会买？哪类公司或机构"),
    ("company.region", True, "Where are those customers? A city, country or region", "客户在哪里？城市、国家或地区"),
    ("timezone", True, "Time zone Dora works in", "Dora 按哪个时区上班"),
    ("boss_language", True, "Language Dora uses with you: en, zh-hant (繁體) or zh (简体)",
     "Dora 和你说话用的语言：en、zh-hant（繁體）或 zh（简体）"),
    ("goal.meeting", True, "The first step a buyer should agree to (a 20-minute call, a tasting, a site visit…)",
     "希望买家答应的第一步（20 分钟线上会谈、试用、上门看样……）"),
    ("goal.per_week", True, "How many of those make a good week", "每周约到几个算达标"),
    ("company.proof", False, "What may Dora truthfully claim? Customers she may name, numbers, awards (optional)",
     "Dora 可以如实对外说的：能点名的客户、数字、奖项（可不填）"),
    ("sender", True, "Sender on Dora's emails (this version only simulates sending)",
     "Dora 发信时显示的发件人（这一版只模拟发信）"),
)


def _suggested(key: str, answers: dict[str, Any]) -> Any:
    """What a question offers when the boss just presses Enter."""
    if key == "timezone":
        region = str(get(answers, "company.region") or "")
        _, defaults, _ = region_pack(region)
        return defaults.get("timezone") or zone_for(region) or clock.system_zone()
    if key == "boss_language":
        lang = (os.environ.get("LC_ALL") or os.environ.get("LANG") or "").lower()
        return "zh-hant" if re.match(r"zh_(tw|hk|mo)|zh-hant", lang) else "zh" if lang.startswith("zh") else "en"
    if key == "goal.meeting":
        return "线上会谈" if _ZH else "a short video call"
    if key == "goal.per_week":
        return 3
    if key == "sender":
        host = urlparse(str(get(answers, "company.website") or "")).hostname or ""
        if not host and get(answers, "company.website"):
            host = urlparse("https://" + str(get(answers, "company.website"))).hostname or ""
        host = host.removeprefix("www.") or "example.com"
        return f"Dora <dora@{host}>"
    return None


def _parse(key: str, text: str) -> Any:
    text = text.strip()
    if key == "goal.per_week":
        if not text.isdigit() or int(text) < 1:
            raise ValueError("a whole number above zero" if not _ZH else "填一个大于 0 的整数")
        return int(text)
    if key == "timezone" and not clock.valid(text):
        raise ValueError("a time zone name such as Asia/Singapore or Europe/London"
                         if not _ZH else "时区名，例如 Asia/Singapore、Europe/London")
    if key == "boss_language" and text not in LANGUAGES:
        raise ValueError("en, zh-hant or zh")
    return text


def interview(answers: dict[str, Any], ask_all: bool) -> dict[str, Any]:
    """Ask in the terminal. Questions already answered are offered with that answer."""
    print("\n" + ("先介绍一下你的公司，Dora 会按这些去找客户。直接回车就用括号里的答案。"
                  if _ZH else "Tell Dora about your company. Press Enter to keep the answer in brackets.") + "\n")
    for key, required, english, chinese in QUESTIONS:
        current = get(answers, key)
        if current not in (None, "") and not ask_all:
            continue
        offered = current if current not in (None, "") else _suggested(key, answers)
        while True:
            prompt = chinese if _ZH else english
            shown = f" [{offered}]" if offered not in (None, "") else ""
            try:
                text = input(f"  {prompt}{shown}: ")
            except EOFError:
                raise OnboardError("the interview needs a terminal; pass the answers with --answers or --set") from None
            if not text.strip():
                if offered not in (None, ""):
                    put(answers, key, offered)
                    break
                if not required:
                    break
                print("    " + ("这一项要填。" if _ZH else "This one is needed."))
                continue
            try:
                put(answers, key, _parse(key, text))
                break
            except ValueError as exc:
                print(f"    {exc}")
    return answers


def ask(home: Path, preset: str | None = None, answers_file: Path | None = None,
        sets: list[str] = (), assume_yes: bool = False, again: bool = False) -> dict[str, Any]:
    answers = load_answers(home)
    if preset == "none":
        answers.pop("preset", None)
    elif preset:
        answers = {**json.loads((preset_dir(preset) / "company.json").read_text(encoding="utf-8")), "preset": preset}
    if answers_file:
        answers = merged(answers, json.loads(Path(answers_file).read_text(encoding="utf-8")))
    for item in sets:
        key, sep, value = item.partition("=")
        if not sep:
            raise OnboardError(f"--set needs KEY=VALUE, got {item!r}")
        key = key.strip()
        try:
            put(answers, key, _parse(key, value) if key in ("goal.per_week", "timezone", "boss_language") else value)
        except ValueError as exc:
            raise OnboardError(f"{key}: {exc}") from None

    interactive = sys.stdin.isatty() and not assume_yes and not answers.get("preset")
    if interactive and (again or missing(answers)):
        answers = interview(answers, ask_all=again)
    else:
        for key, *_ in QUESTIONS:                     # fill what a person would have accepted
            if get(answers, key) in (None, "") and key not in REQUIRED:
                offered = _suggested(key, answers)
                if offered not in (None, ""):
                    put(answers, key, offered)
    check(answers)
    save_answers(home, answers)
    return answers


# ---------------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p_ask = sub.add_parser("ask", help="interview the boss and save the company profile")
    p_ask.add_argument("home", type=Path)
    p_ask.add_argument("--preset", help="use a preset's answers and files (none: stop using one)")
    p_ask.add_argument("--answers", type=Path, help="a JSON file of answers")
    p_ask.add_argument("--set", action="append", default=[], metavar="KEY=VALUE", help="one answer, e.g. company.name=Acme")
    p_ask.add_argument("--yes", action="store_true", help="never ask; take the suggested answers")
    p_ask.add_argument("--again", action="store_true", help="go through every question again")
    p_render = sub.add_parser("render", help="write the employee's files into the profile")
    p_render.add_argument("home", type=Path)
    p_render.add_argument("--force", action="store_true", help="replace files the boss or the employee changed")
    p_show = sub.add_parser("show", help="the company profile and the state of each file")
    p_show.add_argument("home", type=Path)
    p_get = sub.add_parser("get", help="print one answer, as the employee will see it")
    p_get.add_argument("home", type=Path)
    p_get.add_argument("key")
    args = parser.parse_args(argv)
    home = args.home.expanduser().resolve()

    try:
        if args.command == "ask":
            answers = ask(home, args.preset, args.answers, args.set, args.yes, args.again)
            print(f"company profile: {answers_path(home)}"
                  + (f" (preset {answers['preset']})" if answers.get("preset") else ""))
        elif args.command == "render":
            report = render(home, force=args.force)
            changed = len(report["written"]) + len(report["removed"])
            yours = len(report["edited"]) + len(report["kept"])
            print(f"employee files: {changed} updated, {len(report['unchanged'])} unchanged"
                  + (f", {yours} changed by you and kept" if yours else ""))
            for path in report["backed_up"]:
                print(f"  the {path} that was there before is saved in {employee_dir(home) / 'backup'}")
            for path in report["kept"]:
                print(f"  kept {path}: the new version is in {employee_dir(home) / 'pending'} (--force to replace)")
        elif args.command == "show":
            answers = load_answers(home)
            print(json.dumps(answers, ensure_ascii=False, indent=2))
            for path, state in status(home):
                print(f"  {state:8} {path}")
        elif args.command == "get":
            ctx = context(load_answers(home))
            print(_value(ctx, args.key, "get"))
    except OnboardError as exc:
        print(f"onboard: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
