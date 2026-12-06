"""The onboarding script: answers in, an employee's files out, and nobody's edits lost."""

from __future__ import annotations

import json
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
    for region in ("Singapore", "香港", "Hong Kong SAR", "somewhere new"):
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


def test_the_dealora_preset_brings_every_part_of_the_employee():
    files = onboard.employee_files({**json.loads((HERE / "presets/dealora/company.json").read_text()),
                                    "preset": "dealora"})
    preset = HERE / "presets" / "dealora"
    for path, data in files.items():
        assert data == (preset / path).read_bytes(), path
    assert "knowledge/company.md" not in files and "knowledge/dealora-product.md" in files


@pytest.mark.parametrize("region, zone", [
    ("Singapore", "Asia/Singapore"), ("新加坡", "Asia/Singapore"), ("Kuala Lumpur, Malaysia", "Asia/Kuala_Lumpur"),
    ("Japan", "Asia/Tokyo"), ("深圳", "Asia/Shanghai"), ("London and Manchester", "Europe/London"),
    ("Ukraine", None), ("United States", None), ("", None),
])
def test_zone_for_region(region, zone):
    assert onboard.zone_for(region) == zone


# ------------------------------------------------------------------------------- answers

def test_ask_without_a_terminal_takes_suggestions_for_what_is_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    monkeypatch.setenv("LANG", "en_US.UTF-8")
    answers = onboard.ask(tmp_path, sets=[f"company.{k}={v}" for k, v in ACME["company"].items()])
    assert answers["timezone"] == "Asia/Singapore"
    assert answers["sender"] == "Dora <dora@kopilane.example>"
    assert answers["goal"]["per_week"] == 3
    assert json.loads(onboard.answers_path(tmp_path).read_text()) == answers


def test_ask_refuses_an_incomplete_or_wrong_profile(tmp_path, monkeypatch):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    with pytest.raises(onboard.OnboardError, match="company.sells"):
        onboard.ask(tmp_path, sets=["company.name=Acme", "company.customers=x", "company.region=y"])
    with pytest.raises(onboard.OnboardError, match="timezone: a time zone"):
        onboard.ask(tmp_path, sets=[*(f"company.{k}={v}" for k, v in ACME["company"].items()), "timezone=Mars/Base"])


def test_interview_asks_only_what_is_missing_and_checks_answers(tmp_path, monkeypatch):
    replies = iter(["", "Bean Co", "Single-origin beans", "Cafes", "Tokyo", "", "fr", "en", "", "zero", "5", "", ""])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(replies))
    monkeypatch.setattr(onboard, "_ZH", False)
    answers = onboard.interview({"company": {"website": "bean.example"}}, ask_all=False)
    assert answers["company"]["name"] == "Bean Co" and answers["company"]["region"] == "Tokyo"
    assert answers["timezone"] == "Asia/Tokyo"                 # suggested from the region, accepted
    assert answers["boss_language"] == "en" and answers["goal"]["per_week"] == 5
    assert answers["sender"] == "Dora <dora@bean.example>"
    assert "proof" not in answers["company"]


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
    (tmp_path / "SOUL.md").write_text("Hermes's default\n")     # what `hermes profile create` leaves
    report = onboard.render(tmp_path)
    assert report["backed_up"] == ["SOUL.md"]
    assert (tmp_path / "SOUL.md").read_text().startswith("# Dora：Kopi Lane Roasters 的 AI 销售员工")
    assert (tmp_path / "employee/skills/plan-work/SKILL.md").is_file()
    assert "新加坡时间" in (tmp_path / "desk/knowledge/company.md").read_text()
    assert [state for _, state in onboard.status(tmp_path)] == ["ok"] * len(report["written"])
    again = onboard.render(tmp_path)
    assert again["written"] == [] and len(again["unchanged"]) == len(report["written"])


def test_render_keeps_what_the_boss_changed(tmp_path):
    answer(tmp_path, ACME)
    onboard.render(tmp_path)
    notes = tmp_path / "desk/knowledge/company.md"
    notes.write_text(notes.read_text() + "- 老板补充：40 多家咖啡店在用。\n")

    quiet = onboard.render(tmp_path)                               # nothing new to offer: no pending copy
    assert quiet["edited"] == ["knowledge/company.md"] and not (tmp_path / "employee/pending").exists()

    changed = json.loads(json.dumps(ACME))
    changed["company"]["sells"] = "Coffee beans and grinders"
    answer(tmp_path, changed)
    report = onboard.render(tmp_path)
    assert report["kept"] == ["knowledge/company.md"] and "40 多家" in notes.read_text()
    assert "grinders" in (tmp_path / "employee/pending/knowledge/company.md").read_text()
    assert "grinders" in (tmp_path / "SOUL.md").read_text()      # untouched files follow the answers
    assert dict(onboard.status(tmp_path))["knowledge/company.md"] == "changed"

    forced = onboard.render(tmp_path, force=True)
    assert "knowledge/company.md" in forced["backed_up"] and "40 多家" not in notes.read_text()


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
    assert (onboard.REPO / "employee/knowledge/company.md").read_text().startswith("# {{company.name}}")
    assert not list((elsewhere / "skills").iterdir())              # never written through
    assert all("is a link" in line for line in report["kept"]) and len(report["kept"]) >= 9


def test_command_line(tmp_path):
    run = lambda *args: subprocess.run([sys.executable, str(HERE / "onboard.py"), *args], capture_output=True,
                                       text=True, stdin=subprocess.DEVNULL)
    done = run("ask", str(tmp_path), "--yes", *(f"--set=company.{k}={v}" for k, v in ACME["company"].items()))
    assert done.returncode == 0, done.stderr
    assert run("render", str(tmp_path)).returncode == 0
    assert run("get", str(tmp_path), "tz.label").stdout.strip() == "新加坡时间"
    failed = run("get", str(tmp_path), "company.nmae")
    assert failed.returncode == 1 and "no value" in failed.stderr
