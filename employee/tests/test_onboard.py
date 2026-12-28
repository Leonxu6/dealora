"""The onboarding script: answers in, an employee's files out, and nobody's edits lost."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]          # <repo>/employee
sys.path.insert(0, str(HERE))

import onboard  # noqa: E402

ACME = {
    "company": {"name": "Kopi Lane Roasters", "website": "https://www.kopilane.example",
                "sells": "Freshly roasted specialty coffee beans, delivered weekly",
                "customers": "Cafes, hotels and office pantries", "region": "Singapore"},
    "boss_language": "en",
}


def answer(home: Path, answers: dict) -> None:
    onboard.save_answers(home, answers)


def assert_reply_commitment_rules(reply: str) -> None:
    """Both reply skills must prevent unauthorized future-action commitments."""
    assert "事实信息" in reply
    assert "未来行动承诺" in reply

    # Authorization must cover the action and its deadline.
    assert "具体行动" in reply
    assert "相应期限" in reply or "完成期限" in reply

    assert "内部安排" in reply
    assert "系统已取消此前的自动跟进日程" in reply
    assert "等待确认时用 `email_mark_handled` 将来信记为 `interested`" in reply
    assert "只有双方都确认时间后，才把这封信标记为 `meeting_agreed`" in reply
    assert "不取消原有的跟进日程" not in reply
    assert "不带具体期限" in reply

    # The skill must teach the distinction with concrete examples.
    assert "I'll get back to you tomorrow morning." in reply
    assert "I'll confirm and get back to you." in reply
    assert "老板明确要求明天上午向客户回复" in reply or "老板明确授权明天上午回复客户" in reply
    assert "Our meeting is scheduled for Friday." in reply
    assert "事实陈述" in reply or "不是承诺未来行动" in reply


# ------------------------------------------------------------------------------- templates

def test_fill_values_spacing_and_empty_lines():
    ctx = {"a": {"b": "a short call"}, "name": "港冷", "empty": "", "nested": "约一次{{a.b}}"}
    text = "约到{{a.b}}，好。\n\n{{empty}}\n\n下一段\n- x\n{{ empty }}\n- y\n{{nested}}。"
    assert onboard.fill(text, ctx) == "约到 a short call，好。\n\n下一段\n- x\n- y\n约一次 a short call。"
    assert onboard.fill("你是 {{name}} 的", ctx) == "你是 港冷 的"


def test_fill_refuses_unknown_keys_groups_and_loops():
    with pytest.raises(onboard.OnboardError, match="no value"):
        onboard.fill("{{company.nmae}}", {"company": {"name": "x"}})
    with pytest.raises(onboard.OnboardError, match="group"):
        onboard.fill("{{company}}", {"company": {"name": "x"}})
    with pytest.raises(onboard.OnboardError, match="nest too deep"):
        onboard.fill("{{a}}", {"a": "{{a}}"})


def test_multiline_value_alone_on_a_line_keeps_indentation():
    assert onboard.fill("1.\n  {{v}}\n2.", {"v": "- a\n- b"}) == "1.\n  - a\n  - b\n2."


def test_every_template_renders_for_a_company_with_and_without_a_region_pack():
    for region in ("Singapore", "香港", "Hong Kong SAR", "the UK", "somewhere new"):
        answers = json.loads(json.dumps(ACME))
        answers["company"]["region"] = region
        files = onboard.employee_files(answers)
        assert {"SOUL.md", "knowledge/company.md", "skills/write-first-email/SKILL.md"} <= set(files)
        assert len([p for p in files if p.endswith("/SKILL.md")]) == 9
        for path, data in files.items():
            text = data.decode("utf-8")
            assert "{{" not in text and "}}" not in text, path
            assert "\n\n\n" not in text, path
            if path.endswith("SKILL.md"):
                assert text.startswith("---\nname: "), path
        hong_kong = "jobhistoryhk.com" in files["skills/find-companies/SKILL.md"].decode()
        assert hong_kong == (region in ("香港", "Hong Kong SAR"))
        kingdom = "api.ratings.food.gov.uk" in files["skills/find-companies/SKILL.md"].decode()
        assert kingdom == (region == "the UK")


def test_templates_never_mention_dealora_or_hong_kong_by_themselves():
    """What only Dealora or Hong Kong needs belongs in the preset or the region pack."""
    for path in [HERE / "SOUL.md", *(HERE / "skills").rglob("*.md"), *(HERE / "knowledge").rglob("*.md")]:
        text = path.read_text(encoding="utf-8").replace("香港用詞", "")   # how 繁體 is written, wherever the boss is
        for word in ("Dealora", "香港", "HKTDC", "演示"):
            assert word not in text, f"{path.relative_to(HERE)} mentions {word}"


def test_every_region_pack_fills_every_slot():
    for pack in (HERE / "regions").iterdir():
        meta = json.loads((pack / "region.json").read_text(encoding="utf-8"))
        assert meta["match"] and onboard.clock.valid(meta["defaults"]["timezone"])
        assert {p.stem for p in pack.glob("*.md")} == set(onboard.REGION_SLOTS), pack.name


@pytest.mark.parametrize("region, pack", [
    ("Hong Kong", "hong-kong"), ("UK", "united-kingdom"), ("Leeds, U.K.", "united-kingdom"),
    ("London and Manchester", "united-kingdom"), ("Scotland", "united-kingdom"), ("英国", "united-kingdom"),
    ("Edinburgh", "united-kingdom"), ("澳大利亚新南威尔士", None),
    ("New England, United States", None), ("London, Ontario, Canada", None), ("New Britain, Connecticut", None),
    ("新英格兰", None), ("the UK and New England", "united-kingdom"), ("London, Ontario and London, UK", "united-kingdom"),
    ("East London", "united-kingdom"),
    ("Wales", "united-kingdom"), ("South Wales", "united-kingdom"), ("威尔士", "united-kingdom"),
    ("威爾士", "united-kingdom"), ("威爾斯", "united-kingdom"), ("Sydney, New South Wales and Wales", "united-kingdom"),
    ("新南威爾斯", None), ("新南威爾士", None), ("London, ON and London, UK", "united-kingdom"),
    ("London, ON and Hong Kong", "hong-kong"), ("London, Ontario and Cardiff", "united-kingdom"),
    ("Ukraine", None), ("Sydney, New South Wales", None), ("Singapore", None), ("", None),
])
def test_region_pack_for_region(region, pack):
    assert onboard.region_pack(region)[0] == pack


@pytest.mark.parametrize("region", [
    "London, ON", "London ON", "London (Ontario)", "LONDON,ON, Canada", "London,  Ontario",
    "伦敦，加拿大", "加拿大倫敦", "加拿大安大略省伦敦", "倫敦（安大略省）",
    "London, Kentucky, USA", "Glasgow, Montana", "New England", "New London, Connecticut",
    "East London, South Africa",
])
def test_uk_lookalikes_do_not_set_the_pack_or_suggest_london_time(region, monkeypatch):
    monkeypatch.setattr(onboard.clock, "system_zone", lambda: "Asia/Tokyo")
    answers = {"company": {"region": region}}
    assert onboard.region_pack(region)[0] is None
    assert onboard._suggested("timezone", answers) != "Europe/London"
    ctx = onboard.context(answers)
    assert ctx["tz"]["name"] != "Europe/London"
    assert not ctx["region"]["research_company"]
    assert ctx["emails"]["language"] == onboard.DEFAULTS["emails"]["language"]


def test_wales_uses_uk_defaults_and_keeps_an_explicit_time_zone():
    answers = {"company": {"region": "Wales"}}
    assert onboard._suggested("timezone", answers) == "Europe/London"
    ctx = onboard.context({**answers, "timezone": "America/Toronto"})
    assert ctx["tz"]["name"] == "America/Toronto"
    assert "company-information.service.gov.uk" in ctx["region"]["research_company"]


def test_in_the_uk_she_checks_who_may_be_emailed_before_a_first_email():
    """UK rules treat a sole trader as an individual: no first email without consent."""
    files = onboard.employee_files({**ACME, "company": {**ACME["company"], "region": "United Kingdom"}})
    research = files["skills/research-company/SKILL.md"].decode()
    assert "sole trader" in research and "PECR" in research
    assert "不发信，不把邮箱写进联系邮箱，阶段设为\"暂缓\"" in research   # nothing downstream may write to them
    assert "英式英语" in files["skills/write-first-email/SKILL.md"].decode()


def test_the_dealora_preset_brings_every_part_of_the_employee():
    files = onboard.employee_files({**json.loads((HERE / "presets/dealora/company.json").read_text(encoding="utf-8")),
                                    "preset": "dealora"})
    preset = HERE / "presets" / "dealora"
    for path, data in files.items():
        assert data == (preset / path).read_bytes(), path
    assert "knowledge/company.md" not in files and "knowledge/dealora-product.md" in files


def test_default_handle_reply_checks_future_action_commitments():
    files = onboard.employee_files(ACME)
    reply = files["skills/handle-reply/SKILL.md"].decode("utf-8")

    assert_reply_commitment_rules(reply)


def test_dealora_handle_reply_checks_future_action_commitments():
    answers = {
        **json.loads((HERE / "presets/dealora/company.json").read_text(encoding="utf-8")),
        "preset": "dealora",
    }
    files = onboard.employee_files(answers)
    reply = files["skills/handle-reply/SKILL.md"].decode("utf-8")

    assert_reply_commitment_rules(reply)
    assert "不要擅自承诺具体回复时间" in reply
    assert "当场承诺书面数字及计费起点" not in reply

@pytest.mark.parametrize("region, zone", [
    ("Singapore", "Asia/Singapore"), ("新加坡", "Asia/Singapore"), ("Kuala Lumpur, Malaysia", "Asia/Kuala_Lumpur"),
    ("Japan", "Asia/Tokyo"), ("深圳", "Asia/Shanghai"), ("London and Manchester", "Europe/London"),
    ("Sydney, New South Wales", "Australia/Sydney"), ("London, Ontario and London, UK", "Europe/London"),
    ("Ukraine", None), ("United States", None), ("", None),
])
def test_zone_for_region(region, zone):
    assert onboard.zone_for(region) == zone


# ------------------------------------------------------------------------------- answers

def test_ask_without_a_terminal_takes_suggestions_for_what_is_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    monkeypatch.setenv("LANG", "en_US.UTF-8")
    monkeypatch.setattr(onboard, "_account_name", lambda: "Mei Tan")
    answers = onboard.ask(tmp_path, sets=[f"company.{k}={v}" for k, v in ACME["company"].items()])
    assert answers["timezone"] == "Asia/Singapore"
    assert answers["owner"]["name"] == "Mei Tan" and "signature" not in answers["owner"]
    assert onboard.signature_lines(answers) == ["Mei Tan", "Kopi Lane Roasters", "https://www.kopilane.example"]
    assert answers["goal"]["per_week"] == 3
    assert json.loads(onboard.answers_path(tmp_path).read_text(encoding="utf-8")) == answers


def test_ask_refuses_an_incomplete_or_wrong_profile(tmp_path, monkeypatch):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    with pytest.raises(onboard.OnboardError, match="company.sells"):
        onboard.ask(tmp_path, sets=["company.name=Acme", "company.customers=x", "company.region=y"])
    with pytest.raises(onboard.OnboardError, match="timezone: a time zone"):
        onboard.ask(tmp_path, sets=[*(f"company.{k}={v}" for k, v in ACME["company"].items()), "timezone=Mars/Base"])


class Script:
    """The wizard's terminal: answers from a list (None takes what is offered); what was asked is kept."""

    def __init__(self, *answers):
        self.answers, self.asked, self.told = list(answers), [], []

    def ask(self, prompt, default="", edit=False):
        self.asked.append((prompt, default, edit))
        answer = self.answers.pop(0)
        return default if answer is None else answer

    def bad(self, text):
        self.told.append(text)


def test_interview_asks_in_the_bosss_language_and_checks_answers(monkeypatch):
    monkeypatch.setattr(onboard, "_account_name", lambda: "")
    ui = Script("Bean Co", "", "Single-origin beans", "Cafes", "Tokyo", None, None, "zero", "5", "")
    answers = onboard.interview({"company": {"website": "bean.example"}, "boss_language": "zh-hant"},
                                onboard.COMPANY_KEYS, ui, "zh-hant", ask_all=False)
    assert [prompt for prompt, *_ in ui.asked][:2] == ["公司名稱", "你們賣甚麼？用買家聽得懂的一句話"]   # the website was given
    assert answers["company"]["name"] == "Bean Co" and answers["company"]["region"] == "Tokyo"
    assert answers["timezone"] == "Asia/Tokyo"                 # suggested from the region, accepted
    assert answers["goal"] == {"meeting": "線上會談", "per_week": 5} and ui.told == ["這一項要填。", "填一個大於 0 的整數"]
    assert "proof" not in answers["company"]
    ui = Script("Ann Lee", "Founder", None)
    onboard.interview(answers, onboard.OWNER_KEYS, ui, "en")
    assert answers["owner"] == {"name": "Ann Lee", "title": "Founder", "signature": "Ann Lee | Founder · Bean Co | bean.example"}
    assert onboard.signature_lines(answers) == ["Ann Lee", "Founder · Bean Co", "bean.example"]
    assert onboard.signature_lines({"owner": {"signature": "-"}}) == []


def test_an_answer_of_the_bosss_own_is_offered_for_editing_and_can_be_emptied():
    answers = {"company": {"name": "Bean Co", "website": "bean.example"}}
    ui = Script("Bean & Co", "")
    onboard.interview(answers, ("company.name", "company.website"), ui, "en")
    assert [(default, edit) for _, default, edit in ui.asked] == [("Bean Co", True), ("bean.example", True)]
    assert answers["company"] == {"name": "Bean & Co", "website": ""}


def test_what_she_says_about_price_reaches_her_notes_and_her_reply_rules(tmp_path):
    answer(tmp_path, ACME)
    onboard.ask(tmp_path)
    onboard.render(tmp_path)
    notes = (tmp_path / "desk" / "knowledge" / "company.md").read_text(encoding="utf-8")
    assert "具体数字只有老板能定" in notes and "照老板给的口径" not in notes
    answer(tmp_path, {**ACME, "pricing": "From S$40 a kilo; 10% off above 20 kilos a month"})
    onboard.render(tmp_path)
    notes = (tmp_path / "desk" / "knowledge" / "company.md").read_text(encoding="utf-8")
    assert "照老板给的口径回答：「From S$40 a kilo; 10% off above 20 kilos a month」" in notes
    reply = (tmp_path / "employee" / "skills" / "handle-reply" / "SKILL.md").read_text(encoding="utf-8")
    # The exact configured price belongs in company knowledge, not duplicated in the skill.
    assert "照公司资料里老板给的价格口径回答" in reply
    assert "From S$40 a kilo; 10% off above 20 kilos a month" in notes

    # Pricing guidance does not authorize invented facts or delivery deadlines.
    assert "必须先核对价格及其他事实是否有来源" in reply
    assert "不擅自报数字或承诺报价期限" in reply


def test_preset_answers_replace_the_old_ones_and_none_drops_the_preset(tmp_path, monkeypatch):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    answer(tmp_path, ACME)
    assert onboard.ask(tmp_path, preset="dealora")["company"]["name"] == "Dealora"
    assert "preset" not in onboard.ask(tmp_path, preset="none")
    with pytest.raises(onboard.OnboardError, match="unknown preset"):
        onboard.ask(tmp_path, preset="nobody")


# ------------------------------------------------------------------------------- rendering

def test_render_writes_the_employee_into_the_profile(tmp_path):
    answer(tmp_path, ACME)
    (tmp_path / "SOUL.md").write_text("Hermes's default\n", encoding="utf-8")     # what `hermes profile create` leaves
    report = onboard.render(tmp_path)
    assert report["backed_up"] == ["SOUL.md"]
    assert (tmp_path / "SOUL.md").read_text(encoding="utf-8").startswith("# Dora：Kopi Lane Roasters 的 AI 销售员工")
    assert (tmp_path / "employee/skills/plan-work/SKILL.md").is_file()
    assert "新加坡时间" in (tmp_path / "desk/knowledge/company.md").read_text(encoding="utf-8")
    assert [state for _, state in onboard.status(tmp_path)] == ["ok"] * len(report["written"])
    again = onboard.render(tmp_path)
    assert again["written"] == [] and len(again["unchanged"]) == len(report["written"])


def test_render_keeps_what_the_boss_changed(tmp_path):
    answer(tmp_path, ACME)
    onboard.render(tmp_path)
    notes = tmp_path / "desk/knowledge/company.md"
    added = "- 老板补充：40 多家咖啡店在用。\n"
    notes.write_text(notes.read_text(encoding="utf-8") + added, encoding="utf-8")

    quiet = onboard.render(tmp_path)                               # nothing new to offer: no pending copy
    assert quiet["edited"] == ["knowledge/company.md"] and not (tmp_path / "employee/pending").exists()

    changed = json.loads(json.dumps(ACME))
    changed["company"]["sells"] = "Coffee beans and grinders"
    answer(tmp_path, changed)
    report = onboard.render(tmp_path)
    assert report["kept"] == ["knowledge/company.md"] and "40 多家" in notes.read_text(encoding="utf-8")
    assert "grinders" in (tmp_path / "employee/pending/knowledge/company.md").read_text(encoding="utf-8")
    assert "grinders" in (tmp_path / "SOUL.md").read_text(encoding="utf-8")      # untouched files follow the answers
    assert dict(onboard.status(tmp_path))["knowledge/company.md"] == "changed"

    forced = onboard.render(tmp_path, force=True)
    assert "knowledge/company.md" in forced["backed_up"] and "40 多家" not in notes.read_text(encoding="utf-8")


def test_switching_to_a_preset_removes_files_it_does_not_have(tmp_path, monkeypatch):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    answer(tmp_path, ACME)
    onboard.render(tmp_path)
    onboard.ask(tmp_path, preset="dealora")
    report = onboard.render(tmp_path)
    assert "knowledge/company.md" in report["removed"]
    assert "skills/research-company/references/evidence.md" in report["removed"]
    assert sorted(p.name for p in (tmp_path / "desk/knowledge").iterdir()) == ["dealora-product.md"]


def test_render_replaces_the_old_setups_links_into_the_repo_but_no_one_elses(tmp_path):
    answer(tmp_path, ACME)
    (tmp_path / "desk").mkdir()
    (tmp_path / "SOUL.md").symlink_to(onboard.REPO / "employee" / "SOUL.md")
    (tmp_path / "desk/knowledge").symlink_to(onboard.REPO / "employee" / "knowledge")
    elsewhere = tmp_path / "mine"
    (elsewhere / "skills").mkdir(parents=True)
    (tmp_path / "employee").mkdir(exist_ok=True)
    (tmp_path / "employee/skills").symlink_to(elsewhere / "skills")

    report = onboard.render(tmp_path)
    assert not (tmp_path / "SOUL.md").is_symlink() and not (tmp_path / "desk/knowledge").is_symlink()
    assert (onboard.REPO / "employee/knowledge/company.md").read_text(encoding="utf-8").startswith("# {{company.name}}")
    assert not list((elsewhere / "skills").iterdir())              # never written through
    assert all("is a link" in line for line in report["kept"]) and len(report["kept"]) >= 9


def test_command_line(tmp_path):
    run = lambda *args: subprocess.run([sys.executable, str(HERE / "onboard.py"), *args], capture_output=True,
                                       encoding="utf-8", stdin=subprocess.DEVNULL,
                                       env=dict(os.environ, PYTHONIOENCODING="utf-8"))   # as setup_profile runs it
    done = run("ask", str(tmp_path), "--yes", *(f"--set=company.{k}={v}" for k, v in ACME["company"].items()))
    assert done.returncode == 0, done.stderr
    assert run("render", str(tmp_path)).returncode == 0
    assert run("get", str(tmp_path), "tz.label").stdout.strip() == "新加坡时间"
    failed = run("get", str(tmp_path), "company.nmae")
    assert failed.returncode == 1 and "no value" in failed.stderr


@pytest.mark.parametrize("lang,saved_prefix,preset_marker,state_ok,error_prefix", [
    ("zh-hant", "公司資料：", "預設 dealora", "正常", "設定："),
    ("zh", "公司资料：", "预设 dealora", "正常", "设置："),
    ("en", "company profile: ", "preset dealora", "ok", "onboard: "),
])
def test_non_interactive_cli_lines_are_translated(tmp_path, monkeypatch, capsys, lang, saved_prefix, preset_marker, state_ok, error_prefix):
    monkeypatch.setattr(onboard.lines, "boss_language", lambda _home: lang)
    assert onboard.main(["ask", str(tmp_path), "--preset", "dealora", "--yes"]) == 0
    out = capsys.readouterr().out
    assert saved_prefix in out and preset_marker in out

    assert onboard.main(["render", str(tmp_path)]) == 0
    capsys.readouterr()

    assert onboard.main(["show", str(tmp_path)]) == 0
    show_out = capsys.readouterr().out
    assert state_ok in show_out

    assert onboard.main(["get", str(tmp_path), "company.nmae"]) == 1
    err = capsys.readouterr().err
    assert err.startswith(error_prefix)
