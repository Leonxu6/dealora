#!/usr/bin/env python3
"""Buyer simulator: the market the employee sells into while real email is not wired up.

The employee "sends" email by writing to the Dealora store. This process plays every
recipient: for each company it invents a hidden persona from the employee's real
research, decides whether and when that person replies, writes the reply with a
separate model, stores it as inbound mail, and pings Hermes's inbound webhook so the
employee handles it right away.

The employee never sees personas or decisions (tables sim_personas, sim_queue). The buyers
know who is writing to them from the company profile setup wrote (employee/company.json in
the employee's Hermes profile): the seller's name, what it sells, and where its customers are.

Usage:
  buyer_sim.py run                      # main loop
  buyer_sim.py reply <company> <body>   # the boss plays a buyer by hand
  buyer_sim.py status                   # what is scheduled

Settings, from the environment or the profile's .env (see env()): SIM_MODEL, SIM_BASE_URL (any
OpenAI-compatible endpoint; DeepSeek by default), SIM_API_KEY (else DEEPSEEK_API_KEY),
SIM_MIN_DELAY_MIN / SIM_MAX_DELAY_MIN, SIM_REACTIONS (JSON weights), SIM_POLL_SECONDS, SIM_LOG.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import random
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "plugin"))

from dealora.clock import TZ  # noqa: E402
from dealora.store import Store, default_db_path, now_iso, parse_iso, profile_home  # noqa: E402

MAX_INBOUND_PER_COMPANY = 4

# Real cold-email reply rates are in single digits; these are high on purpose so every
# branch of the employee's reply handling gets exercised in a 24-hour run.
DEFAULT_REACTIONS = {
    "no_reply": 0.60,
    "interested": 0.12,
    "timing": 0.08,
    "price": 0.07,
    "wrong_person": 0.05,
    "has_solution": 0.04,
    "unsubscribe": 0.04,
}

STANCES = {
    "interested": "curious and open; ask one practical question, or ask which times would work",
    "meeting_agreed": "agree to the next step Dora proposed: accept one of the times she offered, or name one specific local time in the next five working days",
    "timing": "not now; you are busy with something else this quarter; maybe in a few months",
    "price": "before agreeing to anything, ask what it costs",
    "wrong_person": "you are not the right person; name the colleague who would decide on this, with a plausible name, role and email at your company's domain",
    "has_solution": "you already have a supplier or an in-house way of doing this; a polite no",
    "not_interested": "a short, polite no",
    "unsubscribe": "mildly annoyed; ask to be removed from their list",
    "close_politely": "a short, polite note ending the conversation for now",
    "question": "ask one more concrete question about how it would work for your company",
}

# The employee's Hermes profile folder and the company she sells for; configure() sets both.
HOME: Path = profile_home()
SELLER: dict[str, str] = {}
LOG_PATH = HOME / "plugin-data" / "dealora" / "simulator.log"


# ---------------------------------------------------------------- config

def configure(home: Path) -> None:
    """Point the simulator at one employee: her profile folder (where the database, the company
    profile, the webhook details and the API key are) and the company she sells for."""
    global HOME, SELLER, LOG_PATH
    HOME = Path(home)
    SELLER = load_seller(HOME)
    LOG_PATH = Path(env("SIM_LOG") or HOME / "plugin-data" / "dealora" / "simulator.log")


def load_seller(home: Path) -> dict[str, str]:
    """Who is writing to the buyers, from the company profile; plain words when there is none."""
    try:
        data = json.loads((home / "employee" / "company.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        data = {}
    company = data.get("company") or {}
    meeting = (data.get("goal") or {}).get("meeting")
    return {
        "name": company.get("name") or "a company",
        "sells": company.get("sells") or "",
        "region": company.get("region") or "",
        "ask": data.get("first_ask") or (f"约一次{meeting}" if meeting else "a short call"),
    }


def _root(home: Path) -> Path:
    return home.parent.parent if home.parent.name == "profiles" else home


def env(name: str, default: str = "") -> str:
    """A simulator setting: the process environment, else the profile's .env, else the .env of the
    Hermes installation the profile is in. The simulator runs as a script job inside the gateway,
    whose scripts get a cleaned-up environment, so a setting written next to the API key in the
    profile's .env reaches it there too."""
    if os.environ.get(name):
        return os.environ[name]
    for env_file in (HOME / ".env", _root(HOME) / ".env"):
        try:
            lines = env_file.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        for line in lines:
            key, sep, value = line.strip().partition("=")
            key = key.strip()
            if key.startswith("export "):
                key = key[len("export "):].strip()
            value = value.strip().strip('"').strip("'")
            if sep and key == name and value:
                return value
    return default


def model() -> str:
    return env("SIM_MODEL", "deepseek-flash")


def delay_minutes() -> tuple[float, float]:
    """How long a buyer takes to answer, at least and at most."""
    return float(env("SIM_MIN_DELAY_MIN", "10")), float(env("SIM_MAX_DELAY_MIN", "120"))


def load_api_key() -> str:
    key = env("SIM_API_KEY") or env("DEEPSEEK_API_KEY")
    if not key:
        raise SystemExit(f"no API key for the simulated buyers: set SIM_API_KEY or DEEPSEEK_API_KEY (or put it in {HOME / '.env'})")
    return key


def _in_region() -> str:
    return f" in {SELLER['region']}" if SELLER.get("region") else ""


def log(event: str, **data: Any) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps({"ts": now_iso(), "event": event, **data}, ensure_ascii=False)
    with LOG_PATH.open("a") as f:
        f.write(line + "\n")
    print(line, flush=True)


# ---------------------------------------------------------------- model

def chat(messages: list[dict[str, str]], *, max_tokens: int = 700) -> dict[str, Any]:
    body = {
        "model": model(),
        "messages": messages,
        "max_tokens": max_tokens,
        "thinking": {"type": "disabled"},
        "temperature": 0.9,
        "response_format": {"type": "json_object"},
    }
    req = urllib.request.Request(
        f"{env('SIM_BASE_URL', 'https://api.deepseek.com').rstrip('/')}/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {load_api_key()}", "Content-Type": "application/json"},
    )
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                data = json.load(resp)
            log("model_usage", usage=data.get("usage", {}))
            return json.loads(data["choices"][0]["message"]["content"])
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, KeyError) as exc:
            if attempt == 2:
                raise
            log("model_retry", error=str(exc))
            time.sleep(5 * (attempt + 1))
    raise RuntimeError("unreachable")


def make_persona(company: dict[str, Any], to_addr: str, reaction: str) -> dict[str, Any]:
    facts = {k: company.get(k) for k in ("name", "website", "industry", "location", "need", "evidence")}
    sells = f", which sells: {SELLER['sells']}" if SELLER.get("sells") else ""
    prompt = (
        f"You simulate the person who receives a cold email at a company{_in_region()}, to test an AI "
        f"sales employee. The email comes from Dora, an AI sales employee at {SELLER.get('name', 'a company')}{sells}.\n"
        "Invent a realistic, specific persona for whoever reads " + to_addr + ".\n"
        "What the sales employee found about the company (may be incomplete or wrong):\n"
        + json.dumps(facts, ensure_ascii=False, indent=1) + "\n"
        f"This person's overall reaction to the outreach is fixed: {reaction}.\n"
        'Return JSON with keys: "name", "role", "personality", "current_situation", '
        '"attitude_to_ai_outreach", "what_would_make_them_say_yes", "reply_style". '
        "Keep every value under 30 words."
    )
    persona = chat([{"role": "user", "content": prompt}], max_tokens=1500)
    persona["email"] = to_addr
    return persona


def answer_subject(subject: str) -> str:
    """The subject of an answer to this email: one "Re:", as a mail client writes it."""
    subject = (subject or "").strip()
    return subject if subject.lower().startswith("re:") else f"Re: {subject}"


def write_reply(company: dict[str, Any], persona: dict[str, Any], thread: list[dict[str, Any]], stance: str) -> dict[str, str]:
    lines = []
    for mail in thread[-6:]:
        who = f"Dora ({SELLER.get('name', 'the seller')})" if mail["direction"] == "out" else persona.get("name", "you")
        lines.append(f"--- {who} | {mail['created_at']}\nSubject: {mail['subject']}\n{mail['body']}")
    prompt = (
        f"You are {persona.get('name')}, {persona.get('role')} at {company['name']}{_in_region()}.\n"
        f"Persona: {json.dumps(persona, ensure_ascii=False)}\n\n"
        f"Email thread with Dora, an AI sales employee at {SELLER.get('name', 'a company')}, who hopes you will "
        f"agree to: {SELLER.get('ask', 'a short call')} (oldest first):\n"
        + "\n\n".join(lines) + "\n\n"
        f"Write your reply email. Your stance this time: {STANCES[stance]}.\n"
        f"Rules: sound like a real, busy business person{_in_region()}; 20-90 words; no hint that this is a "
        "simulation; reply in the language of Dora's last email (if she wrote in Chinese, in the script "
        f"people{_in_region()} write); never include a meeting link.\n"
        'Return JSON: {"subject": "...", "body": "..."}'
    )
    reply = chat([{"role": "user", "content": prompt}], max_tokens=1500)
    return {"subject": str(reply.get("subject") or answer_subject(thread[-1]["subject"])), "body": str(reply["body"])}


# ---------------------------------------------------------------- decisions

def draw_reaction() -> str:
    weights = DEFAULT_REACTIONS
    override = env("SIM_REACTIONS")
    if override:
        weights = json.loads(override)
    return random.choices(list(weights), weights=list(weights.values()))[0]


def decide(store: Store, email: dict[str, Any]) -> tuple[str, str | None]:
    """Return (decision, stance) for one outbound email: ('reply', stance) or ('ignore', None)."""
    thread = store.thread(email["company_id"])
    inbound = [m for m in thread if m["direction"] == "in"]
    if len(inbound) >= MAX_INBOUND_PER_COMPANY:
        return "ignore", None
    with store.connect() as db:
        row = db.execute("SELECT reaction FROM sim_personas WHERE company_id = ?", (email["company_id"],)).fetchone()
    reaction = row["reaction"] if row else None

    if not inbound:  # no conversation yet: first email or a follow-up
        if reaction is None or reaction == "no_reply":
            if email["kind"] == "follow_up" and random.random() < 0.15:
                return "reply", random.choice(["interested", "timing", "not_interested", "price"])
            return "ignore", None
        return "reply", reaction

    last_intent = (inbound[-1].get("intent") or reaction or "interested")
    roll = random.random()
    if last_intent in ("unsubscribe",):
        return "ignore", None
    if last_intent in ("interested", "question", "meeting_agreed"):
        return "reply", "meeting_agreed" if roll < 0.7 else "question"
    if last_intent == "price":
        if roll < 0.4:
            return "reply", "meeting_agreed"
        return ("reply", "not_interested") if roll < 0.7 else ("ignore", None)
    if last_intent == "wrong_person":  # Dora wrote to the colleague
        if roll < 0.5:
            return "reply", "interested"
        return ("reply", "not_interested") if roll < 0.7 else ("ignore", None)
    return ("reply", "close_politely") if roll < 0.3 else ("ignore", None)


# ---------------------------------------------------------------- delivery

def _webhook_target() -> tuple[str, str | None]:
    """The employee's reply route on the host gateway (multiplexed: /p/<profile>/webhooks/<route>),
    as setup recorded it in plugin-data/dealora/webhook.json; the environment can override it."""
    data_dir = HOME / "plugin-data" / "dealora"
    try:
        recorded = json.loads((data_dir / "webhook.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        recorded = {}
    profile = HOME.name
    url = (os.environ.get("HERMES_WEBHOOK_URL") or recorded.get("url")
           or f"http://127.0.0.1:8644/p/{profile}/webhooks/{profile}-email-reply")
    secret = os.environ.get("HERMES_WEBHOOK_SECRET")
    if not secret:
        secret_file = data_dir / "webhook-secret"
        secret = secret_file.read_text().strip() if secret_file.exists() else None
    return url, secret


def notify_hermes(company: dict[str, Any], reply: dict[str, Any]) -> None:
    """Tell Hermes a reply arrived (signed webhook). If it can't be reached, the employee
    still finds the mail in its inbox at the next heartbeat."""
    url, secret = _webhook_target()
    payload = json.dumps({
        "event_type": "email.reply",
        "email_id": reply["id"],
        "company": company["name"],
        "company_id": company["id"],
        "from": reply["from_addr"],
        "subject": reply["subject"],
    }, ensure_ascii=False).encode()
    # X-Request-ID is the delivery id Hermes dedupes on, so a retried POST is processed once.
    headers = {"Content-Type": "application/json", "X-Request-ID": f"dealora-reply-{reply['id']}"}
    if secret:
        # Hermes "generic" V2 scheme: HMAC-SHA256 of "<timestamp>.<raw body>".
        ts = str(int(time.time()))
        headers["X-Webhook-Timestamp"] = ts
        headers["X-Webhook-Signature-V2"] = hmac.new(secret.encode(), ts.encode() + b"." + payload,
                                                     hashlib.sha256).hexdigest()
    req = urllib.request.Request(url, data=payload, headers=headers)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # localhost: never via proxy
    try:
        with opener.open(req, timeout=30) as resp:
            log("webhook_sent", email_id=reply["id"], status=resp.status)
    except urllib.error.URLError as exc:
        log("webhook_failed", email_id=reply["id"], error=str(exc))


def deliver(store: Store, company: dict[str, Any], to_reply: dict[str, Any], body: dict[str, str],
            from_addr: str) -> dict[str, Any]:
    reply = store.receive_email(
        company["id"], from_addr=from_addr, to_addr=to_reply["from_addr"],
        subject=body["subject"], body=body["body"], in_reply_to=to_reply["id"],
    )
    notify_hermes(company, reply)
    return reply


def schedule_new(store: Store) -> None:
    with store.connect() as db:
        rows = db.execute(
            "SELECT e.* FROM emails e LEFT JOIN sim_queue q ON q.email_id = e.id"
            " WHERE e.direction = 'out' AND q.email_id IS NULL ORDER BY e.id"
        ).fetchall()
    for email in map(dict, rows):
        company = store.get_company(email["company_id"])
        with store.connect() as db:
            has_persona = db.execute("SELECT 1 FROM sim_personas WHERE company_id = ?", (company["id"],)).fetchone()
        if not has_persona:
            reaction = draw_reaction()
            persona = make_persona(company, email["to_addr"], reaction)
            with store.connect() as db:
                db.execute(
                    "INSERT OR IGNORE INTO sim_personas (company_id, reaction, persona, created_at) VALUES (?, ?, ?, ?)",
                    (company["id"], reaction, json.dumps(persona, ensure_ascii=False), now_iso()),
                )
            log("persona", company=company["name"], reaction=reaction)
        decision, stance = decide(store, email)
        due = None
        if decision == "reply":
            delay = random.uniform(*delay_minutes())
            due = (datetime.now(timezone.utc) + timedelta(minutes=delay)).astimezone(TZ).isoformat(timespec="seconds")
        with store.connect() as db:
            db.execute(
                "INSERT INTO sim_queue (email_id, company_id, decision, due_at, status, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (email["id"], company["id"], f"{decision}:{stance}" if stance else decision, due,
                 "scheduled" if decision == "reply" else "ignored", now_iso()),
            )
        log("decided", company=company["name"], email_id=email["id"], kind=email["kind"],
            decision=decision, stance=stance, due_at=due)


def deliver_due(store: Store) -> None:
    now = datetime.now(timezone.utc)
    with store.connect() as db:
        rows = db.execute("SELECT * FROM sim_queue WHERE status = 'scheduled' ORDER BY due_at").fetchall()
    for item in map(dict, rows):
        if parse_iso(item["due_at"]) > now:
            continue
        email = store.get_email(item["email_id"])
        company = store.get_company(item["company_id"])
        stance = item["decision"].split(":", 1)[1]
        with store.connect() as db:
            persona = json.loads(db.execute(
                "SELECT persona FROM sim_personas WHERE company_id = ?", (company["id"],)).fetchone()["persona"])
        try:
            body = write_reply(company, persona, store.thread(company["id"]), stance)
            reply = deliver(store, company, email, body, from_addr=email["to_addr"])
            status, reply_id = "delivered", reply["id"]
            log("replied", company=company["name"], stance=stance, reply_id=reply["id"])
        except Exception as exc:  # keep the loop alive; record and move on
            status, reply_id = "failed", None
            log("reply_failed", company=company["name"], error=str(exc))
        with store.connect() as db:
            db.execute("UPDATE sim_queue SET status = ?, reply_id = ? WHERE email_id = ?",
                       (status, reply_id, item["email_id"]))


# ---------------------------------------------------------------- commands

def cmd_run(store: Store) -> None:
    log("start", db=str(store.path), model=model(), delay_min=list(delay_minutes()))
    while True:
        try:
            schedule_new(store)
            deliver_due(store)
        except Exception as exc:
            log("loop_error", error=repr(exc))
        time.sleep(float(env("SIM_POLL_SECONDS", "20")))


def cmd_reply(store: Store, company_ref: str, body: str, subject: str | None) -> None:
    if not body.strip():
        raise SystemExit("the reply is empty: give the buyer's words, in quotes")
    company = store.get_company(company_ref)
    if not company:
        raise SystemExit(f"no company {company_ref!r}")
    outbound = [m for m in store.thread(company["id"]) if m["direction"] == "out"]
    if not outbound:
        raise SystemExit(f"Dora has not emailed {company['name']} yet")
    last = outbound[-1]
    reply = deliver(store, company, last, {"subject": subject or answer_subject(last["subject"]), "body": body},
                    from_addr=last["to_addr"])
    with store.connect() as db:
        db.execute("UPDATE sim_queue SET status = 'superseded' WHERE email_id = ? AND status = 'scheduled'", (last["id"],))
    log("manual_reply", company=company["name"], reply_id=reply["id"])


def cmd_status(store: Store) -> None:
    with store.connect() as db:
        rows = db.execute(
            "SELECT q.*, c.name FROM sim_queue q JOIN companies c ON c.id = q.company_id ORDER BY q.created_at DESC LIMIT 30"
        ).fetchall()
    for r in rows:
        print(f"{r['created_at']}  {r['name']:<30} email#{r['email_id']:<4} {r['decision']:<24} {r['status']:<10} due {r['due_at']}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--db", help="path to dealora.db (default: $DEALORA_DB or the Hermes profile)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run")
    p_reply = sub.add_parser("reply")
    p_reply.add_argument("company")
    p_reply.add_argument("body")
    p_reply.add_argument("--subject")
    sub.add_parser("status")
    args = parser.parse_args()
    store = Store(args.db or default_db_path(os.environ.get("HERMES_PROFILE", "dora")))
    configure(Path(store.path).parents[2])     # <profile>/plugin-data/dealora/dealora.db
    store.use_recorded_zone()
    if args.cmd == "run":
        cmd_run(store)
    elif args.cmd == "reply":
        cmd_reply(store, args.company, args.body, args.subject)
    else:
        cmd_status(store)


if __name__ == "__main__":
    main()
