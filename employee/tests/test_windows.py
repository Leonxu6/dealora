"""Dealora on Windows: the dealora command (dealora_win.py), its runner (scripts/run_gateway.py), starting
by herself at login (service.py's WindowsLogin), the computer's own parts (winsys.py), the workbench's
download (workbench/scripts/get.py), and the picture (brand.py), which must stay brand.sh's.

These run everywhere: what only Windows has (its registry, its processes) is stood in for."""

from __future__ import annotations

import io
import json
import os
import re
import subprocess
import sys
import tarfile
import threading
import time
import types
import urllib.error
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]          # <repo>/employee
REPO = HERE.parent
sys.path[:0] = [str(HERE), str(HERE / "scripts"), str(REPO / "workbench" / "scripts")]

import brand  # noqa: E402
import bindkit  # noqa: E402
import dealora_win  # noqa: E402
import lines  # noqa: E402
import run_gateway  # noqa: E402
import service  # noqa: E402
import winsys  # noqa: E402

BRAND_SH = (HERE / "brand.sh").read_text(encoding="utf-8")


# ---------------------------------------------------------------- the picture is brand.sh's

def test_the_logo_and_dora_are_brand_sh_s():
    rows = re.findall(r"'([#=|7FJL ]+)'", re.search(r"DL_ROWS=\(\n(.*?)\n\)", BRAND_SH, re.S).group(1))
    assert tuple(rows) == brand.ROWS
    body = re.findall(r"'([.bhl]+)'", re.search(r"DL_BODY=\(\n(.*?)\n\)", BRAND_SH, re.S).group(1))
    assert tuple(body) == brand.BODY
    at = re.search(r"DL_AT=\(([0-9 ]+)\)", BRAND_SH).group(1).split()
    assert tuple(int(x) for x in at) == brand.AT
    for name, rgb, n in re.findall(r"^\s+([bhlwd])\) rgb='(\d+;\d+;\d+)' n=(\d+)", BRAND_SH, re.M):
        assert brand.COLOURS[name] == (tuple(int(c) for c in rgb.split(";")), int(n)), name
    cyan = re.search(r"\*\) rgb='(\d+;\d+;\d+)' n=(\d+)", BRAND_SH)
    assert brand.COLOURS["c"] == (tuple(int(c) for c in cyan.group(1).split(";")), int(cyan.group(2)))


@pytest.mark.skipif(os.name == "nt", reason="runs brand.sh in bash")
def test_the_introductions_and_the_plain_line_are_brand_sh_s():
    for lang in ("zh-hant", "zh", "en"):
        done = subprocess.run(["bash", "-c", f". {HERE / 'brand.sh'}; dl_init; dl_tagline {lang}; "
                               "printf '%s|' \"${DL_TAG[@]}\"; echo; dl_logo " + lang],
                              capture_output=True, text=True, stdin=subprocess.DEVNULL, env={"PATH": os.environ["PATH"]})
        tags, plain = done.stdout.split("\n")[:2]
        assert tags.rstrip("|") == brand.TAGLINES[lang]
        out = io.StringIO()
        brand.Look(out).logo(lang, animate=True)
        assert out.getvalue() == plain + "\n"


class Tty(io.StringIO):
    def isatty(self):
        return True


def test_on_a_terminal_the_logo_is_drawn_and_the_steps_marked(monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("WT_SESSION", "1")              # Windows Terminal: the real marks
    monkeypatch.setenv("COLUMNS", "100")
    monkeypatch.setattr(brand, "_windows_console", lambda: True)   # on Windows, a console that reads colours
    monkeypatch.setattr(brand, "_wide_boxes", lambda: False)
    out = Tty()
    look = brand.Look(out)
    look.logo("zh")
    look.ok("下载 Dealora")
    text = out.getvalue()
    assert "█" in text and "▀" in text and "你的" in text and "✓" in text
    out = Tty()
    with brand.Look(out).spin("Downloading") as line:
        line.label = "Downloaded"
    assert "Downloaded" in out.getvalue().rsplit("\r", 1)[-1]


def test_windows_own_console_window_gets_marks_its_fonts_have(monkeypatch):
    monkeypatch.setattr(brand.os, "name", "nt")
    monkeypatch.delenv("WT_SESSION", raising=False)
    monkeypatch.delenv("TERM_PROGRAM", raising=False)
    assert brand.marks(Tty()) == brand.PLAIN_MARKS
    assert brand.marks(io.StringIO()) == brand.MARKS       # a file or a pipe: the real ones
    monkeypatch.setenv("WT_SESSION", "1")
    assert brand.marks(Tty()) == brand.MARKS


# ---------------------------------------------------------------- what it says on Windows

def test_windows_lines_name_windows_places_and_commands():
    assert "dealora setup --port 9130" in lines.line("port_taken", "en", windows=True, port="9120")
    assert "WEBAPP_PORT" in lines.line("port_taken", "en", windows=False, port="9120")
    assert "PowerShell" in lines.line("installed", "zh", windows=True)
    assert "~/.local/bin" in lines.line("installed", "zh", windows=False)
    assert "%USERPROFILE%\\.dealora" in lines.line("help", "en", windows=True)
    for key in lines.WINDOWS:
        assert set(lines.WINDOWS[key]) == {"zh-hant", "zh", "en"}


def names(text: str) -> set:
    return set(re.findall(r"\{([a-z]+)\}", text))


# told("key", name=...) and tell("how", "key", name=...) in the Python scripts.
TOLD = re.compile(r"""(?:told\(|tell\("[a-z]+",\s*)"([a-z_]+)"((?:,\s*[a-z]+=[^,)]+)*)\)""")


@pytest.mark.parametrize("script", ["employee/dealora_win.py", "employee/setup_profile.py"])
def test_the_python_scripts_use_lines_that_exist_with_the_values_they_need(script):
    text = (REPO / script).read_text(encoding="utf-8")
    calls = [(m.group(1), set(re.findall(r",\s*([a-z]+)=", m.group(2)))) for m in TOLD.finditer(text)]
    assert len(calls) > 5
    for key, given in calls:
        assert key in lines.TEXT, f"{script}: no line {key}"
        assert given == names(lines.TEXT[key]["en"]), f"{script}: {key} needs {names(lines.TEXT[key]['en'])}"


# ---------------------------------------------------------------- the dealora command

def test_options_before_the_command_and_help(monkeypatch):
    assert dealora_win.parse(["--hermes-home", "D:\\her", "--profile=ann", "status"]) == ("D:\\her", "ann", "status", [])
    assert dealora_win.parse([]) == (None, None, "home", [])
    assert dealora_win.parse(["-h"])[2] == "help"
    assert dealora_win.parse(["start", "--print"])[2:] == ("start", ["--print"])


def test_what_the_installer_recorded_is_read_as_text(tmp_path, monkeypatch):
    monkeypatch.setenv("DEALORA_HOME", str(tmp_path))
    monkeypatch.delenv("DEALORA_HERMES_HOME", raising=False)
    (tmp_path / "dealora.env").write_bytes("\ufeffHERMES_HOME=C:\\Users\\张三\\.dealora\\hermes\r\nPROFILE=dora\r\n"
                                           .encode("utf-8"))
    d = dealora_win.Dealora(None, None)
    assert str(d.root) == "C:\\Users\\张三\\.dealora\\hermes" and d.profile == "dora"
    (tmp_path / "dealora.env").unlink()
    d = dealora_win.Dealora(None, None)
    assert d.root == tmp_path / "hermes" and d.profile == "dora"


def test_the_runtime_is_asked_once_where_its_packages_are(tmp_path, monkeypatch):
    python = tmp_path / "python.exe"
    python.write_text("", encoding="utf-8")
    site = tmp_path / "Lib" / "site-packages"
    site.mkdir(parents=True)
    asked = []

    def runtime_site(hermes):
        asked.append(hermes)
        return [str(site)]

    def run(command, **kwargs):
        return subprocess.CompletedProcess(command, 0, json.dumps([str(python), "-I", "-c", "boot"]), "")

    monkeypatch.setattr(dealora_win, "runtime_site", runtime_site)
    monkeypatch.setattr(dealora_win.subprocess, "run", run)
    assert dealora_win.runtime_info(tmp_path, "hermes.exe") == (str(python), [str(site)])
    assert dealora_win.runtime_info(tmp_path, "hermes.exe") == (str(python), [str(site)])
    assert asked == ["hermes.exe"]                     # the second answer came from the file
    site.rmdir()                                      # a runtime updated since: asked again
    dealora_win.runtime_info(tmp_path, "hermes.exe")
    assert asked == ["hermes.exe", "hermes.exe"]


def test_the_runtimes_search_path_is_read_with_windows_backslashes(monkeypatch):
    report = ("sys.path = [\n    'C:\\\\Users\\\\Ada\\\\hermes\\\\tools\\\\python-3.14\\\\python314.zip',\n"
              "    'C:\\\\Users\\\\Ada\\\\hermes\\\\venv\\\\Lib\\\\site-packages',\n]\n")
    answers = iter([json.dumps(["python.exe", "-I", "-c", "boot"]), report])
    monkeypatch.setattr(bindkit.subprocess, "run",
                        lambda command, **kwargs: subprocess.CompletedProcess(command, 0, next(answers), ""))
    assert bindkit.runtime_site("hermes.exe") == ["C:\\Users\\Ada\\hermes\\venv\\Lib\\site-packages"]


def test_start_restart_and_open_take_print_and_nothing_else(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DEALORA_HOME", str(tmp_path))
    d = dealora_win.Dealora(None, None)
    d.open_args([])
    d.open_args(["--print"])
    with pytest.raises(dealora_win.Stop) as stopped:
        d.open_args(["--now"])
    assert stopped.value.code == 2
    with pytest.raises(dealora_win.Stop) as stopped:
        d.open_args(["--help"])
    assert stopped.value.code == 0


def test_a_line_for_the_installer_in_a_style(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DEALORA_HOME", str(tmp_path))
    monkeypatch.setenv("DEALORA_LANGUAGE", "en")
    d = dealora_win.Dealora(None, None)
    d.run("line", ["install_no_model", "--style", "warn"])
    d.run("line", ["port_taken", "port=9120"])
    out = capsys.readouterr().out
    assert out.startswith("  ! No model chosen yet")
    assert "Port 9120 is taken" in out


def test_uninstall_removes_only_what_the_installer_made(tmp_path, monkeypatch):
    monkeypatch.setenv("DEALORA_HOME", str(tmp_path / ".dealora"))
    d = dealora_win.Dealora(str(tmp_path / "elsewhere"), None)
    with pytest.raises(dealora_win.Stop) as stopped:
        d.cmd_uninstall(["--yes"])
    assert stopped.value.code == 1


@pytest.mark.skipif(os.name == "nt", reason="a symbolic link stands in for the junction")
def test_uninstall_unlinks_the_checkout_before_removing_anything(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    (checkout / "plugin" / "dealora").mkdir(parents=True)
    (checkout / "plugin" / "dealora" / "__init__.py").write_text("", encoding="utf-8")
    home = tmp_path / ".dealora"
    profile = home / "hermes" / "profiles" / "dora"
    (profile / "plugins").mkdir(parents=True)
    winsys.link_folder(checkout / "plugin" / "dealora", profile / "plugins" / "dealora")
    winsys.link_folder(checkout, home / "dealora")
    monkeypatch.setenv("DEALORA_HOME", str(home))
    d = dealora_win.Dealora(None, None)
    monkeypatch.setattr(d, "cmd_stop", lambda: None)
    d.cmd_uninstall(["--yes"])
    assert not home.exists()
    assert (checkout / "plugin" / "dealora" / "__init__.py").is_file()


# ---------------------------------------------------------------- the runner

def test_the_gateway_runs_with_this_installation_and_utf8(tmp_path, monkeypatch):
    layout = run_gateway.Layout(tmp_path)
    (tmp_path / "bin").mkdir()
    hermes = tmp_path / "bin" / "hermes"
    hermes.write_text("", encoding="utf-8")
    monkeypatch.setattr(run_gateway.winsys, "WINDOWS", False)
    env = run_gateway.gateway_env(layout, {"PATH": "/usr/bin", "PYTHONPATH": "x", "PYTHONHOME": "y"})
    assert env["HERMES_HOME"] == str(tmp_path) and env["HERMES"] == str(hermes)
    assert env["PATH"].startswith(str(tmp_path / "bin"))
    assert env["PYTHONUTF8"] == "1" and "PYTHONPATH" not in env and "PYTHONHOME" not in env


@pytest.mark.skipif(os.name == "nt", reason="the stand-in runtime is a shell script")
def test_the_runner_starts_it_again_until_it_is_stopped(tmp_path, monkeypatch):
    (tmp_path / "bin").mkdir()
    hermes = tmp_path / "bin" / "hermes"
    hermes.write_text("#!/bin/sh\necho \"gateway $*\"\nexit 3\n", encoding="utf-8")
    hermes.chmod(0o755)
    layout = run_gateway.Layout(tmp_path)
    monkeypatch.setattr(run_gateway, "PAUSE", 0)
    monkeypatch.setattr(run_gateway.winsys, "alive", lambda pid, *names: pid == os.getpid())
    runner = threading.Thread(target=run_gateway.run, args=(layout,))
    runner.start()
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if layout.out.exists() and layout.out.read_text(encoding="utf-8").count("gateway run -v") >= 2:
            break
        time.sleep(0.05)
    layout.stopfile.write_text("stop\n", encoding="utf-8")
    runner.join(20)
    assert not runner.is_alive()
    runs = layout.runs_log.read_text(encoding="utf-8")
    assert "gateway exited with 3" in runs and runs.rstrip().endswith("stopped by hand")
    assert not layout.pidfile.exists()


def test_a_second_runner_leaves_the_first_alone(tmp_path, monkeypatch):
    layout = run_gateway.Layout(tmp_path)
    layout.pidfile.write_text("4242", encoding="utf-8")
    monkeypatch.setattr(run_gateway.winsys, "alive", lambda pid, *names: pid == 4242)
    assert run_gateway.run(layout) == 0
    assert "another runner (4242)" in layout.runs_log.read_text(encoding="utf-8")


# ---------------------------------------------------------------- starting by herself at login

class Registry:
    """winreg's calls that RunEntry makes, on a dictionary."""
    HKEY_CURRENT_USER, KEY_SET_VALUE, REG_SZ = "HKCU", 2, 1

    def __init__(self):
        self.values = {}

    class _Key:
        def __init__(self, reg):
            self.reg = reg

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def OpenKey(self, root, path, *rest):
        return self._Key(self)

    CreateKey = OpenKey

    def QueryValueEx(self, key, name):
        if name not in self.values:
            raise OSError(name)
        return self.values[name], self.REG_SZ

    def SetValueEx(self, key, name, reserved, kind, value):
        self.values[name] = value

    def DeleteValue(self, key, name):
        if name not in self.values:
            raise OSError(name)
        del self.values[name]


class Runner:
    def __init__(self):
        self.pid, self.started, self.stopped = 0, [], 0

    def Layout(self, root):
        runner = self

        class L:
            def runner_pid(self):
                return runner.pid
        return L()

    def start(self, layout, python):
        self.pid = 77
        self.started.append(python)

    def stop(self, layout):
        self.pid = 0
        self.stopped += 1


def test_at_login_windows_runs_her_runner_without_a_window(tmp_path):
    (tmp_path / "pythonw.exe").write_text("", encoding="utf-8")
    registry, runner = Registry(), Runner()
    login = service.WindowsLogin("dora-abc123", tmp_path / "home", registry, runner, python=str(tmp_path / "python.exe"))
    assert not login.file.exists()
    login.write({}, tmp_path / "out.log")
    command = registry.values["Dealora dora-abc123"]
    assert command.startswith(str(tmp_path / "pythonw.exe")) and "run_gateway.py" in command
    assert command.endswith(f"--root {tmp_path / 'home'}") or command.endswith(f'--root "{tmp_path / "home"}"')
    login.enable(True)
    assert login.active() and runner.started == [str(tmp_path / "python.exe")]
    login.start()                                       # already running: not a second one
    assert len(runner.started) == 1
    login.disable()
    login.file.unlink()
    assert not login.active() and not registry.values
    assert str(login.file).startswith("HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run\\")


# ---------------------------------------------------------------- the computer's own parts

def test_the_computers_proxy_is_passed_on_and_local_addresses_kept_off_it(monkeypatch):
    monkeypatch.setattr(winsys, "system_proxy", lambda: "http://127.0.0.1:7897")
    env = winsys.with_proxy({"NO_PROXY": "corp.example"})
    assert env["HTTPS_PROXY"] == env["HTTP_PROXY"] == "http://127.0.0.1:7897"
    assert env["NO_PROXY"] == "corp.example,localhost,127.0.0.1,::1"
    env = winsys.with_proxy({"https_proxy": "http://mine:1"})
    assert "HTTPS_PROXY" not in env                    # one given is kept as it is


def test_system_proxy_is_an_http_address(monkeypatch):
    monkeypatch.setattr(winsys.urllib.request, "getproxies", lambda: {"https": "127.0.0.1:7897"})
    assert winsys.system_proxy() == "http://127.0.0.1:7897"
    monkeypatch.setattr(winsys.urllib.request, "getproxies", lambda: {"https": "socks5://127.0.0.1:1080"})
    assert winsys.system_proxy() == ""


def test_a_linked_folder_is_removed_without_what_it_points_at(tmp_path):
    target = tmp_path / "plugin"
    target.mkdir()
    (target / "keep.py").write_text("", encoding="utf-8")
    link = tmp_path / "profile" / "plugins" / "dealora"
    how = winsys.link_folder(target, link)
    assert how in ("link", "junction", "copy")
    if how != "copy":
        assert winsys.is_link(link) and winsys.link_target(link) == target.resolve()
        winsys.unlink(link)
        assert not link.exists() and (target / "keep.py").is_file()
    assert winsys.link_target(target) is None


# ---------------------------------------------------------------- the workbench's download

import get as workbench_get  # noqa: E402


def bundle(path: Path, members: dict) -> Path:
    with tarfile.open(path, "w:gz") as tar:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return path


def place(monkeypatch, tmp_path):
    for name, value in (("OUT", tmp_path / "dist"), ("NEW", tmp_path / ".dist-new"),
                        ("STAMP", tmp_path / ".dist-version")):
        monkeypatch.setattr(workbench_get, name, value)
    monkeypatch.setattr(workbench_get.sys, "argv", ["get.py"])


def test_a_supplied_bundle_is_put_in_place_and_kept(tmp_path, monkeypatch):
    place(monkeypatch, tmp_path)
    tarball = bundle(tmp_path / "wb.tar.gz", {"./index.html": b"<title>Dealora</title>", "./assets/app.js": b"1"})
    monkeypatch.setenv("DEALORA_WORKBENCH_TARBALL", str(tarball))
    monkeypatch.setenv("DEALORA_VERSION", "main")         # main is not a release
    assert workbench_get.main() == 0
    assert (tmp_path / "dist" / "assets" / "app.js").read_bytes() == b"1"
    assert (tmp_path / ".dist-version").read_text(encoding="utf-8").strip() == f"bundle {tarball}"
    monkeypatch.delenv("DEALORA_WORKBENCH_TARBALL")
    assert workbench_get.main() == 0                    # in place: kept


def test_a_bundle_reaching_outside_its_folder_is_refused(tmp_path, monkeypatch):
    place(monkeypatch, tmp_path)
    tarball = bundle(tmp_path / "evil.tar.gz", {"../escaped.html": b"x", "index.html": b"y"})
    monkeypatch.setenv("DEALORA_WORKBENCH_TARBALL", str(tarball))
    monkeypatch.setenv("DEALORA_VERSION", "v9.9.9")
    assert workbench_get.main() == 1
    assert not (tmp_path / "escaped.html").exists() and not (tmp_path / "dist").exists()


def test_without_a_release_or_a_bundle_it_says_how_to_get_one(tmp_path, monkeypatch, capsys):
    place(monkeypatch, tmp_path)
    monkeypatch.delenv("DEALORA_WORKBENCH_TARBALL", raising=False)
    monkeypatch.setenv("DEALORA_VERSION", "main")
    assert workbench_get.main() == 1
    assert "DEALORA_WORKBENCH_TARBALL" in capsys.readouterr().err


def answering(monkeypatch, *answers) -> tuple:
    """get.py's downloads answered in turn (an exception is raised, bytes are the body); its waits noted."""
    queue, asked, slept = list(answers), [], []

    def urlopen(url, timeout):
        asked.append(url)
        answer = queue.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(answer)

    monkeypatch.setattr(workbench_get.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(workbench_get, "time", types.SimpleNamespace(sleep=slept.append))
    return asked, slept


def refused(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://github.com/x/wb.tar.gz", code, "refused", {}, None)


def test_a_download_github_turns_away_is_tried_again(tmp_path, monkeypatch):
    asked, slept = answering(monkeypatch, refused(429), ConnectionResetError(), b"bundle")
    workbench_get.download("https://github.com/x/wb.tar.gz", tmp_path / "wb.tar.gz")
    assert (tmp_path / "wb.tar.gz").read_bytes() == b"bundle"
    assert len(asked) == 3 and slept == [5, 10]


def test_after_five_tries_the_download_gives_up(tmp_path, monkeypatch):
    asked, slept = answering(monkeypatch, *[refused(503)] * 5)
    with pytest.raises(urllib.error.HTTPError):
        workbench_get.download("https://github.com/x/wb.tar.gz", tmp_path / "wb.tar.gz")
    assert len(asked) == 5 and slept == [5, 10, 20, 40]


def test_a_missing_bundle_is_not_asked_for_again(tmp_path, monkeypatch):
    asked, slept = answering(monkeypatch, refused(404))
    with pytest.raises(urllib.error.HTTPError):
        workbench_get.download("https://github.com/x/wb.tar.gz", tmp_path / "wb.tar.gz")
    assert len(asked) == 1 and slept == []


def test_the_runtime_is_told_where_the_workbench_is(tmp_path, monkeypatch):
    monkeypatch.setenv("DEALORA_HOME", str(tmp_path))
    monkeypatch.delenv("HERMES_WEBAPP_DIST", raising=False)
    monkeypatch.setattr(dealora_win.run_gateway, "webapp_dist", lambda: str(tmp_path / "dist"))
    monkeypatch.setattr(dealora_win.winsys, "WINDOWS", False)
    for name in ("HERMES_HOME", "HERMES", "PATH", "PYTHONUTF8", "PYTHONIOENCODING"):
        monkeypatch.setenv(name, os.environ.get(name, ""))       # put back after the test
    dealora_win.Dealora(None, None).environment()
    assert os.environ["HERMES_WEBAPP_DIST"] == str(tmp_path / "dist")


def test_on_windows_the_folder_is_renamed_then_removed_once_the_command_has_ended(tmp_path, monkeypatch):
    started = []
    monkeypatch.setattr(dealora_win.winsys, "WINDOWS", True)
    monkeypatch.setattr(dealora_win.winsys, "spawn_detached", lambda command, cwd, env: started.append((command, cwd)))
    home = tmp_path / ".dealora"
    home.mkdir()
    dealora_win.remove_later(home)
    [(command, cwd)] = started
    gone = f"{home}-removing-{os.getpid()}"
    assert command.startswith('cmd.exe /d /s /c "ping') and command.endswith('"')
    assert command.index(f'move "{home}" "{gone}"') < command.index(f'rd /s /q "{gone}"')
    assert f'|| for /l %i in (1,1,15) do @if exist "{home}" (rd /s /q "{home}"' in command   # the rename failed
    assert home.is_dir() and not Path(cwd).is_relative_to(home)


def test_cleanup_leftover_removing_deletes_stale_folders_only(tmp_path):
    home = tmp_path / ".dealora"
    home.mkdir()
    stale = tmp_path / ".dealora-removing-1234"
    (stale / "nested").mkdir(parents=True)
    (stale / "nested" / "file.txt").write_text("leftover", encoding="utf-8")
    unrelated = tmp_path / ".dealora-other"
    unrelated.mkdir()

    dealora_win.cleanup_leftover_removing(home)

    assert not stale.exists()
    assert home.is_dir()
    assert unrelated.is_dir()
