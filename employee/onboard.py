#!/usr/bin/env python3
"""Make a sales employee for one company.

    onboard.py ask    HOME [--preset NAME] [--answers FILE] [--set KEY=VALUE ...]
    onboard.py render HOME [--force]
    onboard.py show   HOME
    onboard.py get    HOME KEY

HOME is the Hermes profile the employee lives in. ``ask`` takes the answers given (a preset's, a
file's, --set) without asking anything, fills in what a person would have accepted, and writes
HOME/employee/company.json; the setup wizard (wizard.py) asks the same questions on a terminal,
through ``interview`` below. ``render`` turns the templates next to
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
from typing import Any, Iterator

import lines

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
    "owner": {"name": "", "title": ""},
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


def _region_packs() -> Iterator[tuple[Path, dict[str, Any]]]:
    folder = HERE / "regions"
    for pack in sorted(folder.iterdir()) if folder.is_dir() else []:
        meta_file = pack / "region.json"
        if meta_file.is_file():
            yield pack, json.loads(meta_file.read_text(encoding="utf-8"))


def _place_text(text: str) -> str:
    # London, ON / London (ON) / London ON; Chinese addresses also omit the separator.
    text = re.sub(r"[\s,，()（）]+", " ", text.lower()).strip()
    return re.sub(r"(?<=[\u3400-\u9fff]) (?=[\u3400-\u9fff])", "", text)


def _place_pattern(name: str) -> str:
    name = _place_text(name)
    return rf"(?<![a-z]){re.escape(name)}(?![a-z])" if name.isascii() else re.escape(name)


def _without_lookalikes(text: str, meta: dict[str, Any]) -> str:
    # Mask only the named place. "London, ON and London, UK" still includes a UK city.
    for elsewhere in meta.get("not", []):
        text = re.sub(_place_pattern(elsewhere), " ", text)
    return text


def region_pack(region: str) -> tuple[str | None, dict[str, Any], dict[str, str]]:
    """The pack whose ``match`` names this region: (name, defaults, region.* slots)."""
    text = _place_text(region)
    for pack, meta in _region_packs():
        named = _without_lookalikes(text, meta)
        for token in meta.get("match", []):
            if re.search(_place_pattern(token), named):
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
    text = _place_text(region)
    # The fallback must not infer London from a place the UK pack just ruled out.
    for _, meta in _region_packs():
        text = _without_lookalikes(text, meta)
    text = text.strip()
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
    owner = ctx.get("owner") if isinstance(ctx.get("owner"), dict) else {}
    name, title = str(owner.get("name") or "").strip(), str(owner.get("title") or "").strip()
    ctx["owner"] = {**owner, "who": f"- 老板：{name}" + (f"，{title}" if title else "") + "。" if name else ""}
    said = str(answers.get("pricing") or "").strip().replace("{{", "{ {")
    if said:
        ctx["pricing"] = {
            "said": said,
            "rule": f"对方问起，照老板给的口径回答：「{said}」。口径以外的数字（折扣、别的方案、正式报价）不说，交给老板定。",
            "reply": "照公司资料里老板给的价格口径回答，口径以外的数字不说；再请对方约{{goal.meeting}}",
        }
    else:
        ctx["pricing"] = {
            "said": "",
            "rule": "对方问起，就说会按对方的需要给方案，先请对方约{{goal.meeting}}；具体数字只有老板能定。",
            "reply": "说明价格会按对方的需要来定，先请对方约{{goal.meeting}}；不报数字",
        }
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

# (key, required, {language: question}). The wizard asks them in groups: the company, then the
# boss (the suggested signature takes the company's name and website), then the price.
QUESTIONS = (
    ("company.name", True, {"en": "Company name", "zh": "公司名称", "zh-hant": "公司名稱"}),
    ("company.website", False, {"en": "Website (optional)", "zh": "官网（可不填）", "zh-hant": "官網（可不填）"}),
    ("company.sells", True, {"en": "What do you sell? One sentence a buyer would understand",
                             "zh": "你们卖什么？用买家听得懂的一句话", "zh-hant": "你們賣甚麼？用買家聽得懂的一句話"}),
    ("company.customers", True, {"en": "Who buys it? The kinds of companies or organisations",
                                 "zh": "谁会买？哪类公司或机构", "zh-hant": "誰會買？哪類公司或機構"}),
    ("company.region", True, {"en": "Where are those customers? A city, country or region",
                              "zh": "客户在哪里？城市、国家或地区", "zh-hant": "客戶在哪裏？城市、國家或地區"}),
    ("timezone", True, {"en": "Time zone she works in", "zh": "她按哪个时区上班", "zh-hant": "她按哪個時區上班"}),
    ("goal.meeting", True, {"en": "The first step a buyer should agree to (a 20-minute call, a tasting, a site visit…)",
                            "zh": "希望买家答应的第一步（20 分钟线上会谈、试用、上门看样……）",
                            "zh-hant": "希望買家答應的第一步（20 分鐘線上會談、試用、上門看樣……）"}),
    ("goal.per_week", True, {"en": "How many of those make a good week", "zh": "每周约到几个算达标",
                             "zh-hant": "每週約到幾個算達標"}),
    ("company.proof", False, {"en": "What may she truthfully claim? Customers she may name, numbers, awards (optional)",
                              "zh": "她可以如实对外说的：能点名的客户、数字、奖项（可不填）",
                              "zh-hant": "她可以如實對外說的：能點名的客戶、數字、獎項（可不填）"}),
    ("owner.name", True, {"en": "Your name: her emails go out from your mailbox, in your name",
                          "zh": "你的名字：她的信从你的邮箱、以你的名义发出",
                          "zh-hant": "你的名字：她的信從你的郵箱、以你的名義發出"}),
    ("owner.title", False, {"en": "Your title, for the signature (optional)", "zh": "你的职位，写进签名（可不填）",
                            "zh-hant": "你的職位，寫進簽名（可不填）"}),
    ("owner.signature", False, {"en": "Signature under each email, lines separated by | (- for none)",
                                "zh": "每封信末尾的签名，几行之间用 | 隔开（不要签名就填 -）",
                                "zh-hant": "每封信末尾的簽名，幾行之間用 | 隔開（不要簽名就填 -）"}),
    ("pricing", False, {"en": "When a buyer asks about price, what may she say? (Enter: no figures; she offers "
                              "the first step to work it out)",
                        "zh": "客户问价格时，她可以怎么说？（直接回车：价格面谈，不报数字）",
                        "zh-hant": "客戶問價格時，她可以怎麼說？（直接按 Enter：價格面談，不報數字）"}),
)
COMPANY_KEYS = ("company.name", "company.website", "company.sells", "company.customers", "company.region",
                "timezone", "goal.meeting", "goal.per_week", "company.proof")
OWNER_KEYS = ("owner.name", "owner.title", "owner.signature")
PRICE_KEYS = ("pricing",)
INTRO = {
    "company": {"en": "Tell her about your company: she looks for customers by what you say here.",
                "zh": "介绍一下你的公司：她按这些去找客户。", "zh-hant": "介紹一下你的公司：她按這些去找客戶。"},
    "owner": {"en": "Her emails go out from your mailbox, in your name: who you are, and how you sign.",
              "zh": "她的信从你的邮箱、以你的名义发出：你是谁，信末怎么署名。",
              "zh-hant": "她的信從你的郵箱、以你的名義發出：你是誰，信末怎麼署名。"},
    "price": {"en": "Her first emails never mention price. When a buyer asks, she answers the way you say here.",
              "zh": "她的开发信不提价格。客户问起时，按你这里说的回答。",
              "zh-hant": "她的開發信不提價格。客戶問起時，按你這裏說的回答。"},
}
NEEDED = {"en": "This one is needed.", "zh": "这一项要填。", "zh-hant": "這一項要填。"}
INVALID = {
    "goal.per_week": {"en": "a whole number above zero", "zh": "填一个大于 0 的整数", "zh-hant": "填一個大於 0 的整數"},
    "timezone": {"en": "a time zone name such as Asia/Singapore or Europe/London",
                 "zh": "时区名，例如 Asia/Singapore、Europe/London", "zh-hant": "時區名，例如 Asia/Hong_Kong、Europe/London"},
    "boss_language": {"en": "en, zh-hant or zh", "zh": "en、zh-hant 或 zh", "zh-hant": "en、zh-hant 或 zh"},
}


def _suggested(key: str, answers: dict[str, Any]) -> Any:
    """What a question offers when the boss just presses Enter."""
    if key == "timezone":
        region = str(get(answers, "company.region") or "")
        _, defaults, _ = region_pack(region)
        return defaults.get("timezone") or zone_for(region) or clock.system_zone()
    if key == "boss_language":
        lang = (os.environ.get("LC_ALL") or os.environ.get("LANG") or locale.getlocale()[0] or "").lower()
        return "zh-hant" if re.match(r"zh[_-](tw|hk|mo)|zh-hant", lang) else "zh" if lang.startswith("zh") else "en"
    if key == "goal.meeting":
        return {"zh": "线上会谈", "zh-hant": "線上會談"}.get(str(answers.get("boss_language") or ""), "a short video call")
    if key == "goal.per_week":
        return 3
    if key == "owner.name":
        return _account_name()
    if key == "owner.signature":
        return " | ".join(suggested_signature(answers))
    return None


def _account_name() -> str:
    """The full name of this computer's user account, when it has one."""
    try:
        if os.name == "nt":
            name = _windows_account_name()
        else:
            import pwd
            name = pwd.getpwuid(os.getuid()).pw_gecos.split(",")[0].strip()
    except Exception:
        return ""
    return "" if name.lower() in ("", "root", "system administrator", "administrator") else name


def _windows_account_name() -> str:
    """Windows: the account's display name (a Microsoft or work account's), else the full name of a
    local account; "" when it has none."""
    import ctypes
    from ctypes import wintypes
    size = wintypes.ULONG(256)
    buffer = ctypes.create_unicode_buffer(size.value)
    if ctypes.windll.secur32.GetUserNameExW(3, buffer, ctypes.byref(size)):       # 3: NameDisplay
        if buffer.value.strip():
            return buffer.value.strip()

    class UserInfo10(ctypes.Structure):
        _fields_ = [("name", wintypes.LPWSTR), ("comment", wintypes.LPWSTR),
                    ("usr_comment", wintypes.LPWSTR), ("full_name", wintypes.LPWSTR)]

    info = ctypes.POINTER(UserInfo10)()
    user = os.environ.get("USERNAME") or ""
    if not user or ctypes.windll.netapi32.NetUserGetInfo(None, user, 10, ctypes.byref(info)) != 0:
        return ""
    try:
        return (info.contents.full_name or "").strip()
    finally:
        ctypes.windll.netapi32.NetApiBufferFree(info)


def suggested_signature(answers: dict[str, Any]) -> list[str]:
    """Name; title and company; website."""
    name = str(get(answers, "owner.name") or "").strip()
    title = str(get(answers, "owner.title") or "").strip()
    company = str(get(answers, "company.name") or "").strip()
    website = str(get(answers, "company.website") or "").strip()
    lines = [name, " · ".join(part for part in (title, company) if part), website]
    return [line for line in lines if line]


def signature_lines(answers: dict[str, Any]) -> list[str]:
    """The lines under each email: the boss's own signature, else the suggested one ([] for none)."""
    given = get(answers, "owner.signature")
    if given is None or given == "":
        return suggested_signature(answers)
    if isinstance(given, list):
        return [str(line).strip() for line in given if str(line).strip()]
    text = str(given).strip()
    return [] if text == "-" else [line.strip() for line in text.split("|") if line.strip()]


def _parse(key: str, text: str, lang: str = "en") -> Any:
    text = text.strip()
    if key == "goal.per_week" and (not text.isdigit() or int(text) < 1):
        raise ValueError(INVALID[key].get(lang, INVALID[key]["en"]))
    if key == "goal.per_week":
        return int(text)
    if key == "timezone" and not clock.valid(text):
        raise ValueError(INVALID[key].get(lang, INVALID[key]["en"]))
    if key == "boss_language" and text not in LANGUAGES:
        raise ValueError(INVALID[key]["en"])
    return text


def interview(answers: dict[str, Any], keys: tuple[str, ...], ui: Any, lang: str,
              ask_all: bool = True) -> dict[str, Any]:
    """Ask these questions on the wizard's terminal (*ui*: ask, bad), in the boss's language.
    An answer already given is offered for keeping (or, unless *ask_all*, not asked again)."""
    for key, required, question in QUESTIONS:
        if key not in keys:
            continue
        current = get(answers, key)
        if current not in (None, "") and not ask_all:
            continue
        mine = current not in (None, "")
        offered = current if mine else _suggested(key, answers)
        while True:
            text = ui.ask(question.get(lang) or question["en"], "" if offered is None else str(offered), edit=mine)
            if not str(text).strip():
                if not required:
                    if mine:                               # emptied on purpose: the answer goes
                        put(answers, key, "")
                    break
                ui.bad(NEEDED.get(lang, NEEDED["en"]))
                continue
            try:
                put(answers, key, _parse(key, str(text), lang))
                break
            except ValueError as exc:
                ui.bad(str(exc))
    return answers


def prepare(home: Path, preset: str | None = None, answers_file: Path | None = None,
            sets: list[str] = ()) -> dict[str, Any]:
    """The answers so far, with a preset's, a file's and --set ones laid over them."""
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
    return answers


def finish(home: Path, answers: dict[str, Any]) -> dict[str, Any]:
    """Fill in what a person would have accepted, check, and save."""
    for key in ("boss_language", *(key for key, *_ in QUESTIONS)):
        # (The signature stays unset: it is made from the other answers whenever it is read.)
        if get(answers, key) in (None, "") and key not in REQUIRED and key not in ("owner.signature", "pricing"):
            offered = _suggested(key, answers)
            if offered not in (None, ""):
                put(answers, key, offered)
    check(answers)
    save_answers(home, answers)
    return answers


def ask(home: Path, preset: str | None = None, answers_file: Path | None = None,
        sets: list[str] = ()) -> dict[str, Any]:
    """The company profile from the answers given, without asking (scripts, CI, Docker --yes)."""
    return finish(home, prepare(home, preset, answers_file, sets))


# ---------------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p_ask = sub.add_parser("ask", help="save the company profile from the answers given (asks nothing)")
    p_ask.add_argument("home", type=Path)
    p_ask.add_argument("--preset", help="use a preset's answers and files (none: stop using one)")
    p_ask.add_argument("--answers", type=Path, help="a JSON file of answers")
    p_ask.add_argument("--set", action="append", default=[], metavar="KEY=VALUE", help="one answer, e.g. company.name=Acme")
    p_ask.add_argument("--yes", action="store_true", help="(accepted for older scripts; it never asks)")
    p_ask.add_argument("--again", action="store_true", help="(the wizard's; nothing to ask again here)")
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
            answers = ask(home, args.preset, args.answers, args.set)
            lang = lines.boss_language(home)
            if answers.get("preset"):
                print(lines.line("onboard_saved_preset", lang, path=answers_path(home), preset=answers["preset"]))
            else:
                print(lines.line("onboard_saved", lang, path=answers_path(home)))
        elif args.command == "render":
            report = render(home, force=args.force)
            lang = lines.boss_language(home)          # only what needs the boss's eye is said
            for path in report["backed_up"]:
                print(lines.line("render_backed_up", lang, path=path, folder=employee_dir(home) / "backup"))
            for path in report["kept"]:
                print(lines.line("render_kept", lang, path=path, folder=employee_dir(home) / "pending"))
        elif args.command == "show":
            answers = load_answers(home)
            lang = lines.boss_language(home)
            print(json.dumps(answers, ensure_ascii=False, indent=2))
            for path, state in status(home):
                label = lines.line(f"file_state_{state}", lang) if f"file_state_{state}" in lines.TEXT else state
                print(f"  {label:8} {path}")
        elif args.command == "get":
            if args.key == "signature":                  # a list, as JSON, for the plugin's settings
                print(json.dumps(signature_lines(load_answers(home)), ensure_ascii=False))
            else:
                print(_value(context(load_answers(home)), args.key, "get"))
    except OnboardError as exc:
        print(lines.line("onboard_error", lines.boss_language(home), error=exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
