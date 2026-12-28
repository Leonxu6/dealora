#!/usr/bin/env python3
"""dealora on Windows: set up, run and look after an AI sales employee, from PowerShell or the
Command Prompt.

install.ps1 puts %USERPROFILE%\\.dealora\\bin\\dealora.cmd on your PATH, which runs this file on the
agent runtime's own Python. Its commands, their options and what they say are those of bin/dealora,
the command on macOS and Linux (`dealora help` lists them):

    dealora                      the menu (on a terminal), else dealora help
    dealora setup [--again] ...  the wizard; then she starts
    dealora model | mail | telegram | whatsapp
    dealora start | open [--print] | stop | restart | status | pause | resume | logs [-f]
    dealora service install|remove|status
    dealora doctor | hermes ARGS... | uninstall

What differs on Windows: she runs in the background without a window (employee/scripts/
run_gateway.py), `dealora service install` puts her among your Windows account's startup apps, and
`dealora setup --port N` gives her workbench another port. Options before the command, as on macOS:
--hermes-home PATH and --profile NAME.

Standard library only, with the runtime's own packages within reach (prompt_toolkit and rich for the
menus, tzdata for time zones): the runtime is asked once where they are, and the answer is kept in
HERMES_HOME/dealora-runtime.json.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Tuple

HERE = Path(__file__).resolve().parent                # <repo>/employee
REPO = HERE.parent
sys.path[:0] = [str(HERE), str(HERE / "scripts")]

import brand  # noqa: E402
import lines  # noqa: E402
import run_gateway  # noqa: E402
import service  # noqa: E402
import winsys  # noqa: E402
from bindkit import LANGUAGES, NEUTRAL, runtime_site  # noqa: E402

PY = sys.executable
START_WAIT = 300          # seconds `dealora start` waits for the workbench (antivirus scans slow a first start)
OPEN_ARGS = ("", "--print")


class Stop(Exception):
    """End the command with this exit status (its message is already printed)."""

    def __init__(self, code: int = 1):
        super().__init__(code)
        self.code = code


def same_file(a: str, b: str) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def runtime_info(root: Path, hermes: str) -> Tuple[str, List[str]]:
    """The runtime's Python and its package folders, as the runtime reports them (kept in
    ROOT/dealora-runtime.json until one of them is gone)."""
    cache = root / "dealora-runtime.json"
    try:
        known = json.loads(cache.read_text(encoding="utf-8"))
        python, site = str(known["python"]), [str(folder) for folder in known["site"]]
        if Path(python).is_file() and site and all(Path(folder).is_dir() for folder in site):
            return python, site
    except (OSError, ValueError, KeyError, TypeError):
        pass
    if not hermes:
        return "", []
    try:
        command = json.loads(subprocess.run([hermes, "--print-runtime-command"], cwd=NEUTRAL, capture_output=True,
                                            text=True, encoding="utf-8", errors="replace", timeout=120,
                                            creationflags=winsys.hidden()).stdout)
        python = str(command[0])
    except (OSError, ValueError, TypeError, IndexError, subprocess.SubprocessError):
        return "", []
    site = runtime_site(hermes)
    if python and site:
        try:
            cache.write_text(json.dumps({"python": python, "site": site}, indent=1), encoding="utf-8")
        except OSError:
            pass
    return python, site


class Dealora:
    def __init__(self, root: Optional[str], profile: Optional[str]):
        self.dealora_home = Path(os.environ.get("DEALORA_HOME") or Path.home() / ".dealora").expanduser()
        self.conf = self.dealora_home / "dealora.env"
        root = root or os.environ.get("DEALORA_HERMES_HOME") or self.conf_get("HERMES_HOME") or ""
        self.root = Path(root or self.dealora_home / "hermes").expanduser()
        self.profile = profile or self.conf_get("PROFILE") or "dora"
        self.profile_home = self.root / "profiles" / self.profile
        self.layout = run_gateway.Layout(self.root)
        self.hermes = self.layout.hermes() or ""
        self.look = brand.Look()
        self.problems = 0
        self._port: Optional[str] = None

    # ----------------------------------------------------------------- where things are
    def conf_get(self, key: str) -> str:
        """A setting the installer recorded: KEY=VALUE lines, read as text."""
        try:
            text = self.conf.read_text(encoding="utf-8-sig")
        except OSError:
            return ""
        found = ""
        for line in text.splitlines():
            if line.startswith(f"{key}="):
                found = line[len(key) + 1:].strip()
        return found

    def environment(self) -> None:
        """What every command run from here gets: this installation's home and runtime command, UTF-8,
        the runtime's packages for our scripts, and the computer's proxy."""
        os.environ["HERMES_HOME"] = str(self.root)
        if self.hermes:
            os.environ["HERMES"] = self.hermes
            os.environ["PATH"] = os.pathsep.join([str(Path(self.hermes).parent), os.environ.get("PATH", "")])
        os.environ["PYTHONUTF8"] = "1"
        os.environ["PYTHONIOENCODING"] = "utf-8"
        os.environ.pop("PYTHONHOME", None)
        dist = run_gateway.webapp_dist()                 # the workbench bundle, for `hermes webapp` and the gateway
        if dist and not os.environ.get("HERMES_WEBAPP_DIST"):
            os.environ["HERMES_WEBAPP_DIST"] = dist
        if winsys.WINDOWS:
            os.environ.update(winsys.with_proxy(dict(os.environ)))

    def use_runtime_packages(self, argv: List[str]) -> None:
        """Run on the runtime's own Python, with its packages within reach (here and in every script
        started from here)."""
        python, site = runtime_info(self.root, self.hermes)
        if python and not same_file(python, PY) and Path(python).is_file() and not os.environ.get("DEALORA_REEXEC"):
            env = dict(os.environ, DEALORA_REEXEC="1")
            raise Stop(subprocess.call([python, "-X", "utf8", str(Path(__file__).resolve()), *argv], env=env))
        for folder in site:
            if folder not in sys.path:
                sys.path.append(folder)
        if site:
            os.environ["PYTHONPATH"] = os.pathsep.join(site)

    def lang(self) -> str:
        given = os.environ.get("DEALORA_LANGUAGE")
        return given if given in LANGUAGES else lines.boss_language(self.profile_home)

    # ----------------------------------------------------------------- what it says
    def told(self, key: str, **values: str) -> str:
        try:
            return lines.line(key, self.lang(), **values)
        except Exception:
            return key

    def say(self, text: str) -> None:
        self.look.say(text)

    def ok(self, text: str) -> None:
        self.look.ok(text)

    def bad(self, text: str) -> None:
        self.look.bad(text)
        self.problems += 1

    def warn(self, text: str) -> None:
        self.look.warn(text)

    def info(self, text: str) -> None:
        self.look.write(f"  · {text}\n")

    def echo(self, text: str) -> None:
        self.look.write(f"{text}\n")

    def die(self, text: str) -> None:
        err = brand.Look(sys.stderr)
        err.write(f"{err.red}{err.marks['bad']}{err.r} {text}\n")
        raise Stop(1)

    def tell(self, how: str, key: str, **values: str) -> None:
        getattr(self, how)(self.told(key, **values))

    # ----------------------------------------------------------------- the runtime and our scripts
    def need_hermes(self) -> None:
        if not self.hermes:
            self.die(f"Hermes is not installed in {self.root} (run the installer again, or pass --hermes-home)")

    def need_employee(self) -> None:
        if not self.profile_home.is_dir():
            self.tell("die", "no_employee")

    def h(self, *args: str, timeout: float = 300) -> subprocess.CompletedProcess:
        """A runtime command, its output captured."""
        try:
            return subprocess.run([self.hermes, *args], cwd=NEUTRAL, capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", stdin=subprocess.DEVNULL, timeout=timeout,
                                  creationflags=winsys.hidden())
        except (OSError, subprocess.SubprocessError) as exc:
            return subprocess.CompletedProcess([self.hermes, *args], 1, "", str(exc))

    def script(self, name: str, *args: str, quiet: bool = False, env: Optional[Dict[str, str]] = None) -> int:
        """One of our scripts (employee/NAME), on this Python, in this console."""
        out = subprocess.DEVNULL if quiet else None
        return subprocess.call([PY, str(HERE / name), *args], stdout=out, stderr=out, env=env)

    def binder(self, name: str, *args: str, quiet: bool = False) -> int:
        return self.script(f"{name}bind.py", str(self.profile_home), "--profile", self.profile, *args, quiet=quiet)

    def webapp_port(self) -> str:
        if self._port is None:
            done = self.h("config", "get", "webapp.port") if self.hermes else None
            value = (done.stdout.strip() if done is not None and done.returncode == 0 else "")
            self._port = value if value.isdigit() else "9120"
        return self._port

    def webapp_dist(self) -> Optional[str]:
        return run_gateway.webapp_dist()

    # ----------------------------------------------------------------- how she is
    def service_found(self):
        try:
            found = service.manager(self.root, self.profile)
        except Exception:
            return None
        return found if found is not None and found.file.exists() else None

    def runner_alive(self) -> bool:
        return bool(self.layout.runner_pid())

    def running(self) -> bool:
        if self.runner_alive():
            return True
        found = self.service_found()
        return bool(found is not None and found.active())

    def gateway_up(self) -> bool:
        return bool(self.layout.gateway_pid())

    def answering(self) -> bool:
        """The workbench port answers (any HTTP status)."""
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            opener.open(f"http://127.0.0.1:{self.webapp_port()}/", timeout=3)
            return True
        except urllib.error.HTTPError:
            return True
        except (urllib.error.URLError, OSError, ValueError):
            return False

    def port_taken(self) -> bool:
        return not self.gateway_up() and self.answering()

    def env_file(self) -> str:
        try:
            return (self.profile_home / ".env").read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""

    def mail_bound(self) -> bool:
        if not re.search(r"^EMAIL_PASSWORD=.+", self.env_file(), re.M):
            return False
        done = self.h("-p", self.profile, "config", "get", "plugins.entries.dealora.settings.mail_address")
        return done.returncode == 0 and "@" in done.stdout

    def telegram_bound(self) -> bool:
        return bool(re.search(r"^TELEGRAM_BOT_TOKEN=.+", self.env_file(), re.M))

    def whatsapp_bound(self) -> bool:
        return bool(re.search(r"^WHATSAPP_ENABLED=true", self.env_file(), re.M))

    def model_ready(self) -> bool:
        return self.binder("model", "--check", "--offline", quiet=True) == 0

    # ----------------------------------------------------------------- commands
    def cmd_setup(self, args: List[str]) -> None:
        self.need_hermes()
        args = list(args)
        for i, arg in enumerate(list(args)):           # --port N: her workbench's port (WEBAPP_PORT)
            if arg == "--port" or arg.startswith("--port="):
                value = arg.split("=", 1)[1] if "=" in arg else (args[i + 1] if i + 1 < len(args) else "")
                if not value.isdigit():
                    self.die("--port needs a number, such as --port 9130")
                os.environ["WEBAPP_PORT"] = value
                del args[i:i + (1 if "=" in arg else 2)]
                break
        asked = sys.stdin.isatty() and "--yes" not in args
        if asked and not os.environ.get("DEALORA_FROM_INSTALL"):
            self.look.logo(self.lang(), animate=True)
        if (self.profile_home / "plugin-data" / "dealora" / "webhook.json").exists() and self.running():
            self.tell("say", "upgrade_stopping")
            self.cmd_stop()
        code = self.script("setup_profile.py", *args, env=dict(os.environ, PROFILE=self.profile))
        if code:
            raise Stop(code)
        if not self.conf_get("HERMES_HOME") and same_file(str(self.root), str(self.dealora_home / "hermes")):
            self.dealora_home.mkdir(parents=True, exist_ok=True)
            self.conf.write_text(f"HERMES_HOME={self.root}\nPROFILE={self.profile}\n", encoding="utf-8")
        if os.environ.get("DEALORA_FROM_INSTALL"):
            return                                       # the installer starts her and says what comes next
        if self.running() or self.gateway_up():
            self.tell("say", "restart")
        elif asked and self.model_ready():
            self.cmd_start([])                           # and the workbench opens
        else:
            self.tell("say", "next_start")

    def cmd_binder(self, name: str, args: List[str]) -> None:
        self.need_hermes()
        self.need_employee()
        code = self.binder(name, "--lang", self.lang(), *args)
        if code:
            raise Stop(code)
        if "--check" in args and name != "mail":
            return
        if self.running():
            self.tell("say", "restart")

    def cmd_pause(self, flag: str) -> None:
        self.need_employee()
        raise Stop(self.script("scripts/status.py", str(self.profile_home), flag))

    def cmd_start(self, args: List[str]) -> None:
        self.need_hermes()
        self.need_employee()
        if (self.profile_home / "gateway.parked").exists():
            self.die(f"profile {self.profile} is parked: remove {self.profile_home / 'gateway.parked'} first")
        if not self.model_ready():
            self.tell("warn", "start_no_model")
        if not self.mail_bound():
            self.tell("warn", "start_no_mail")
        if self.running() or self.gateway_up():
            self.tell("say", "already_running")
        elif self.port_taken():
            self.tell("die", "port_taken", port=self.webapp_port())
        else:
            found = self.service_found()
            if found is not None:
                self.tell("say", "starting_service", how=f"{found.kind} {found.file}")
            elif not self.webapp_dist():
                self.tell("warn", "no_bundle", folder=str(REPO / "workbench" / "dist"))
            try:
                if found is not None:
                    found.start()
                else:
                    pid = run_gateway.start(self.layout, PY)
                    self.layout.pidfile.write_text(str(pid), encoding="utf-8")
            except Exception as exc:
                if found is not None:
                    self.tell("die", "service_failed")
                self.die(f"she did not start: {exc}")
        up = 0
        with self.look.spin(self.told("starting")) as line:
            deadline = time.monotonic() + START_WAIT
            while time.monotonic() < deadline:
                if self.gateway_up() and self.answering():
                    up = 1
                    break
                if not self.running():
                    time.sleep(2)                        # a runner may take a moment to show as running
                    if not self.running():
                        up = 2
                        break
                time.sleep(1)
            if up == 1:
                line.label = self.told("at_work")
            line.done(up == 1)
        if up == 2:
            self.tell("die", "gateway_stopped")
        if up != 1:
            self.look.note(self.told("start_log", log=str(self.layout.out)))
            self.tell("die", "no_answer")
        self.cmd_open(args)

    def cmd_open(self, args: List[str]) -> None:
        self.need_hermes()
        if not self.gateway_up():
            self.tell("die", "not_running")
        if not self.answering():
            self.tell("die", "open_not_answering", port=self.webapp_port())
        done = self.h("webapp", "--skip-build", "--no-open", timeout=120)
        links = [link.rstrip(".,;)") for link in re.findall(r"https?://\S+", f"{done.stdout}\n{done.stderr}")]
        link = ([link for link in links if "ticket=" in link] or links or [""])[-1]
        if not link:
            said = [line for line in f"{done.stdout}\n{done.stderr}".splitlines() if line.strip()]
            for line in said[-8:]:                       # what the runtime said instead
                sys.stderr.write(f"    {line}\n")
            self.tell("die", "no_link")
        self.tell("echo", "workbench_link", link=link)
        self.tell("echo", "link_once")
        if "--print" not in args:
            winsys.open_url(link)

    def cmd_stop(self) -> None:
        found = self.service_found()
        if found is not None and found.active():
            self.tell("say", "stopping_service")
            found.stop()
        elif self.runner_alive() or self.gateway_up():
            self.tell("say", "stopping", pid=str(self.layout.runner_pid() or self.layout.gateway_pid()))
            run_gateway.stop(self.layout)
        else:
            self.tell("say", "not_running_stop")

    def cmd_service(self, args: List[str]) -> None:
        self.need_hermes()
        self.need_employee()
        action = args[0] if args else "status"
        if action == "install":
            try:
                found = service.install(self.root, self.profile, self.hermes, start=True)
            except service.ServiceError as exc:
                self.die(f"service: {exc}")
            self.echo(self.told("service_on", how=f"{found.kind}: {found.file}"))
        elif action == "remove":
            self.echo(self.told("service_off" if service.remove(self.root, self.profile) else "service_none"))
            self.tell("say", "service_removed")
        elif action == "status":
            found = self.service_found()
            if found is not None:
                self.tell("echo", "service_status_on", how=f"{found.kind} {found.file}")
            else:
                self.tell("echo", "service_status_off")
        else:
            self.die("dealora service install|remove|status")

    def cmd_status(self) -> None:
        self.need_hermes()
        key = "status_running" if self.gateway_up() else "status_stopped"
        self.tell("echo", key, profile=self.profile, root=str(self.root))
        if (self.profile_home / "employee" / "company.json").is_file():
            company = lines.company_name(self.profile_home)
            if company:
                self.tell("echo", "sells_for", company=company)
        self.script("scripts/status.py", str(self.profile_home), "--profile", self.profile)
        if self.gateway_up() and self.answering():
            self.tell("echo", "status_workbench", port=self.webapp_port())
        elif self.port_taken():
            self.tell("echo", "status_port_other", port=self.webapp_port())

    def cmd_logs(self, args: List[str]) -> None:
        files = [f for f in (self.layout.out, self.layout.runs_log) if f.is_file()]
        if not files:
            self.die("no logs yet")
        for f in files:
            if len(files) > 1:
                self.echo(f"==> {f} <==")
            with open(f, "rb") as handle:
                self.echo(b"\n".join(handle.read().splitlines()[-40:]).decode("utf-8", "replace"))
        if args[:1] == ["-f"]:
            follow(files)

    def version(self) -> str:
        try:
            stamp = (REPO / ".dealora-version").read_text(encoding="utf-8").strip()
            if stamp:
                return stamp
        except OSError:
            pass
        git = shutil.which("git")
        if git:
            done = subprocess.run([git, "-C", str(REPO), "describe", "--tags", "--always"], capture_output=True,
                                  text=True, creationflags=winsys.hidden())
            if done.returncode == 0 and done.stdout.strip():
                return done.stdout.strip()
        return "?"

    def cmd_doctor(self) -> None:
        self.echo(f"Dealora {self.version()} at {REPO}")
        self.echo(f"Hermes home: {self.root}, profile: {self.profile}")
        self.ok(f"Python: {sys.version.split()[0]} ({PY})")

        try:
            want = (REPO / "workbench" / "HERMES_REF").read_text(encoding="utf-8").split()[-1]
        except (OSError, IndexError):
            want = "?"
        if self.hermes:
            found = re.search(r"v\d+\.\d+\.\d+", self.h("--version").stdout or "")
            version = found.group(0) if found else ""
            if version == want:
                self.ok(f"Hermes Agent {version}")
            else:
                self.warn(f"Hermes Agent {version or 'unknown'}; this release is tested with {want}")
            bridge_problems = [
                line for line in self.capture("scripts/status.py", str(self.profile_home), "--check-runtime").splitlines()
                if line.strip()
            ]
            if bridge_problems:
                for problem in bridge_problems:
                    self.bad(problem)
            else:
                self.ok("Hermes runtime interfaces")
        else:
            self.bad(f"Hermes not found in {self.root}")

        home = self.profile_home
        if home.is_dir():
            self.ok(f"profile {self.profile}")
        else:
            self.bad(f"no profile {self.profile}: run dealora setup")
        if (home / "employee" / "company.json").is_file():
            company = self.onboard("get", "company.name")
            zone = self.onboard("get", "tz.name")
            self.ok(f"company profile: {company} ({zone})")
            states = [line for line in self.onboard("show").splitlines() if re.match(r"^  (missing|changed) ", line)]
            if not states:
                self.ok("job description, skills and notes as rendered")
            else:
                self.warn("employee files changed since setup (kept as they are):")
                for line in states:
                    self.echo(f"      {line}")
        else:
            self.bad("no company profile: run dealora setup")

        plugin = home / "plugins" / "dealora"
        target = winsys.link_target(plugin)
        if target is not None and same_file(str(target.resolve()), str((REPO / "plugin" / "dealora").resolve())):
            self.ok("dealora plugin linked from this checkout")
        elif target is None and (plugin / "__init__.py").is_file():
            self.warn("dealora plugin copied from this checkout (this drive cannot link folders): "
                      "dealora setup copies it again after an update")
        else:
            self.bad(f"dealora plugin not linked from {REPO}: run dealora setup")
        if self.hermes and home.is_dir():
            for name in ("model", "mail"):                 # one short call to her model, a sign-in to her mailbox
                if self.binder(name, "--lang", "en", "--check"):
                    self.problems += 1
            if self.telegram_bound() and self.binder("telegram", "--lang", "en", "--check"):
                self.problems += 1
            if self.whatsapp_bound() and self.binder("whatsapp", "--lang", "en", "--check"):
                self.problems += 1
            if not self.telegram_bound() and not self.whatsapp_bound():
                self.info("no phone connected: what needs you waits in the workbench "
                          "(dealora telegram or dealora whatsapp: on your phone too)")

        if self.webapp_dist():
            self.ok("workbench bundle")
        else:
            self.bad("no workbench bundle: run the installer again "
                     f"(or {PY} {REPO / 'workbench' / 'scripts' / 'get.py'})")
        if home.is_dir():
            found = self.service_found()
            if found is not None:
                self.ok(f"she starts by herself at login ({found.kind} {found.file})")
            else:
                self.info("she starts only with dealora start (dealora service install: by herself at login)")
        if self.gateway_up() and self.answering():
            self.ok(f"gateway running, workbench on port {self.webapp_port()}")
        elif self.gateway_up() or self.running():
            self.warn("gateway starting (or stuck): dealora logs")
        elif self.port_taken():
            self.bad(f"port {self.webapp_port()} is taken by another program (another Hermes?): "
                     "run dealora setup --port 9130")
        else:
            self.warn("gateway not running: dealora start")

        if (home / "plugin-data" / "dealora" / "dealora.db").is_file():
            report = self.capture("scripts/status.py", str(home), "--profile", self.profile, "--lang", "en")
            for line in report.splitlines():
                if re.match(r"^  (Spent today|Scheduler):", line):
                    self.echo(f"  · {line[2:]}")
            for problem in self.capture("scripts/status.py", str(home), "--problems", "--lang", "en").splitlines():
                if problem.strip():
                    self.bad(problem)
        if self.problems == 0:
            self.echo("No problems found.")
        else:
            self.echo(f"{self.problems} problem(s) found.")
            raise Stop(1)

    def onboard(self, *args: str) -> str:
        return self.capture("onboard.py", args[0], str(self.profile_home), *args[1:]).rstrip("\r\n")

    def capture(self, name: str, *args: str) -> str:
        done = subprocess.run([PY, str(HERE / name), *args], capture_output=True, text=True, encoding="utf-8",
                              errors="replace")
        return done.stdout or ""

    def cmd_uninstall(self, args: List[str]) -> None:
        try:
            Path(self.root).resolve().relative_to(self.dealora_home.resolve())
        except ValueError:
            self.die(f"{self.root} was not made by the installer; remove her yourself: dealora stop, then "
                     f"hermes profile delete {self.profile}")
        self.echo(f"This removes {self.dealora_home}: her Hermes installation, her company profile, her notes "
                  "and her records.")
        if args[:1] != ["--yes"]:
            try:
                answer = input('Type "remove" to go ahead: ').strip()
            except EOFError:
                answer = ""
            if answer != "remove":
                self.die("nothing removed")
        self.cmd_stop()
        if self.service_found() is not None:
            try:
                service.remove(self.root, self.profile)
            except Exception:
                pass
        for folder in winsys.user_path() if winsys.WINDOWS else []:
            if inside(folder, self.dealora_home):
                winsys.remove_from_user_path(folder)
        # Links first, so nothing is removed through them (a checkout an installation was made from).
        for link in [*self.root.glob("profiles/*/plugins/*"), self.root / "plugins" / "dealora",
                     self.dealora_home / "dealora"]:
            if winsys.is_link(link):
                winsys.unlink(link)
        cleanup_leftover_removing(self.dealora_home)
        remove_later(self.dealora_home)
        self.say(f"removed {self.dealora_home}" if not winsys.WINDOWS else
                 f"removing {self.dealora_home}: Windows deletes its files in the background, in a minute or two")

    def cmd_help(self) -> None:
        self.echo(self.told("help"))

    def cmd_home(self) -> None:
        """No command: her logo, how she is, and a menu. Each choice runs the command it names."""
        if not (self.look.tty and sys.stdin.isatty()):
            self.cmd_help()
            return
        from bindkit import make_terminal
        lang = self.lang()
        company = lines.company_name(self.profile_home) if self.profile_home.is_dir() else ""

        def text(key: str) -> str:
            return lines.line(key, lang, company=company)

        self.look.logo(lang)
        if not company:
            self.look.note(text("home_new"))
            menu = [("setup", "menu_setup"), ("help", "menu_help"), ("quit", "menu_quit")]
        else:
            working = self.gateway_up()
            if working:
                self.look.write(f"  {self.look.green}●{self.look.r} {text('home_working')}\n")
                menu = [("open", "menu_open")]
            else:
                self.look.write(f"  {self.look.dim}○{self.look.r} {text('home_stopped')}\n")
                menu = [("start", "menu_start")]
            menu += [("status", "menu_status"), ("phone", "menu_phone"), ("model", "menu_model"),
                     ("mail", "menu_mail"), ("again", "menu_again"), ("doctor", "menu_doctor")]
            if working:
                menu.append(("stop", "menu_stop"))
            menu += [("help", "menu_help"), ("quit", "menu_quit")]
        ui = make_terminal(self.hermes)
        picked = menu[ui.choose(text("home_ask"), [text(key) for _, key in menu], 0)][0]
        self.echo("")
        if picked == "phone":
            picked = "telegram" if ui.choose(text("phone_ask"), ["Telegram", "WhatsApp"], 0) == 0 else "whatsapp"
            self.echo("")
        actions = {"setup": lambda: self.cmd_setup([]), "again": lambda: self.cmd_setup(["--again"]),
                   "open": lambda: self.cmd_open([]), "start": lambda: self.cmd_start([]), "stop": self.cmd_stop,
                   "status": self.cmd_status, "model": lambda: self.cmd_binder("model", []),
                   "mail": lambda: self.cmd_binder("mail", []), "telegram": lambda: self.cmd_binder("telegram", []),
                   "whatsapp": lambda: self.cmd_binder("whatsapp", []), "doctor": self.cmd_doctor,
                   "help": self.cmd_help}
        if picked in actions:
            actions[picked]()

    def open_args(self, args: List[str]) -> None:
        """start, restart and open take --print and nothing else: anything else lists the commands."""
        if (args[0] if args else "") in OPEN_ARGS and len(args) <= 1:
            return
        self.cmd_help()
        raise Stop(0 if args[0] in ("-h", "--help") else 2)

    def run(self, command: str, args: List[str]) -> None:
        if command == "home":
            self.cmd_home()
        elif command == "help":
            self.cmd_help()
        elif command == "setup":
            self.cmd_setup(args)
        elif command in ("start", "open", "restart"):
            self.open_args(args)
            if command == "restart":
                self.cmd_stop()
            (self.cmd_open if command == "open" else self.cmd_start)(args)
        elif command == "stop":
            self.cmd_stop()
        elif command == "service":
            self.cmd_service(args)
        elif command == "is-running":
            raise Stop(0 if self.running() else 1)
        elif command == "line":                           # for install.ps1: KEY [NAME=VALUE...] [--style warn|note|say]
            style = "echo"
            if "--style" in args and args.index("--style") + 1 < len(args):
                at = args.index("--style")
                style = args[at + 1] if args[at + 1] in ("warn", "note", "say", "ok") else "echo"
                args = args[:at] + args[at + 2:]
            values = dict(item.split("=", 1) for item in args[1:] if "=" in item)
            text = self.told(args[0], **values) if args else ""
            (self.look.note if style == "note" else getattr(self, style))(text)
        elif command == "status":
            self.cmd_status()
        elif command == "logs":
            self.cmd_logs(args)
        elif command == "doctor":
            self.cmd_doctor()
        elif command in ("model", "mail", "telegram", "whatsapp"):
            self.cmd_binder(command, args)
        elif command in ("pause", "resume"):
            self.cmd_pause(f"--{command}")
        elif command == "hermes":
            self.need_hermes()
            raise Stop(subprocess.call([self.hermes, *args]))
        elif command == "uninstall":
            self.cmd_uninstall(args)
        else:
            print(f"unknown command: {command}", file=sys.stderr)
            self.cmd_help()
            raise Stop(2)


def inside(folder: str, parent: Path) -> bool:
    try:
        Path(folder).resolve().relative_to(parent.resolve())
        return True
    except (ValueError, OSError):
        return False


def cleanup_leftover_removing(folder: Path) -> None:
    """Remove any half-deleted `<folder.name>-removing-*` folders left by an interrupted uninstall."""
    parent = folder.parent
    if not parent.is_dir():
        return
    for stale in parent.glob(f"{folder.name}-removing-*"):
        if stale.is_dir() and not winsys.is_link(stale):
            shutil.rmtree(stale, ignore_errors=True)


def remove_later(folder: Path) -> None:
    """Remove FOLDER once this command has ended: on Windows, the Python running it lives inside, and
    deleting the runtime's tens of thousands of files takes a minute or two. The folder is renamed
    first, so an installation made again meanwhile is not removed with it (where the rename fails, the
    folder is removed where it is). Each pass of `rd` takes what a virus scanner held open in the last."""
    if not winsys.WINDOWS:
        shutil.rmtree(folder, ignore_errors=True)
        return
    gone = folder.with_name(f"{folder.name}-removing-{os.getpid()}")
    pause = "ping -n 3 127.0.0.1 >nul"                       # about two seconds
    command = (f'cmd.exe /d /s /c "{pause} & (move "{folder}" "{gone}" >nul 2>&1 || '
               f'for /l %i in (1,1,15) do @if exist "{folder}" (rd /s /q "{folder}" & {pause})) & '
               f'for /l %j in (1,1,15) do @if exist "{gone}" (rd /s /q "{gone}" & {pause})"')
    winsys.spawn_detached(command, tempfile.gettempdir(), dict(os.environ))


def follow(files: List[Path]) -> None:
    """What the logs gain from now on, until Ctrl+C."""
    sizes = {f: f.stat().st_size for f in files}
    try:
        while True:
            for f in files:
                try:
                    size = f.stat().st_size
                except OSError:
                    continue
                if size < sizes[f]:
                    sizes[f] = 0                       # started afresh
                if size > sizes[f]:
                    with open(f, "rb") as handle:
                        handle.seek(sizes[f])
                        data = handle.read()
                        sizes[f] = handle.tell()
                    sys.stdout.write(data.decode("utf-8", "replace"))
                    sys.stdout.flush()
            time.sleep(1)
    except KeyboardInterrupt:
        return


def parse(argv: List[str]) -> Tuple[Optional[str], Optional[str], str, List[str]]:
    """--hermes-home and --profile before the command, the command, and its arguments."""
    root = profile = None
    args = list(argv)
    while args:
        arg = args[0]
        if arg in ("--hermes-home", "--profile"):
            if len(args) < 2:
                print(f"{arg} needs a value", file=sys.stderr)
                raise Stop(1)
            if arg == "--hermes-home":
                root = args[1]
            else:
                profile = args[1]
            args = args[2:]
        elif arg.startswith("--hermes-home="):
            root, args = arg.split("=", 1)[1], args[1:]
        elif arg.startswith("--profile="):
            profile, args = arg.split("=", 1)[1], args[1:]
        elif arg in ("-h", "--help"):
            args = ["help"]
            break
        else:
            break
    command = args[0] if args else "home"
    return root, profile, command, args[1:]


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")      # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
    try:
        root, profile, command, args = parse(argv)
        dealora = Dealora(root, profile)
        dealora.environment()
        if command not in ("help", "line", "is-running"):
            dealora.use_runtime_packages(argv)
        dealora.run(command, args)
        return 0
    except Stop as stop:
        return stop.code
    except KeyboardInterrupt:
        print()
        return 130


if __name__ == "__main__":
    sys.exit(main())
