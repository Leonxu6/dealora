"""The simulated market: who replies, how the conversation carries on, and how replies arrive."""

from __future__ import annotations

import collections
import hashlib
import hmac
import json
import random
import sys
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "simulator"))

import buyer_sim  # noqa: E402
from dealora import clock  # noqa: E402

clock.use("Asia/Singapore")


@pytest.fixture
def home(tmp_path, monkeypatch):
    """An employee's profile folder selling coffee in Singapore."""
    for name in ("SIM_LOG", "SIM_API_KEY", "DEEPSEEK_API_KEY", "HERMES_WEBHOOK_URL", "HERMES_WEBHOOK_SECRET",
                 "SIM_REACTIONS", "SIM_MODEL", "SIM_MIN_DELAY_MIN", "SIM_MAX_DELAY_MIN"):
        monkeypatch.delenv(name, raising=False)
    profile = tmp_path / "profiles" / "kopi"
    (profile / "employee").mkdir(parents=True)
    (profile / "employee" / "company.json").write_text(json.dumps({
        "company": {"name": "Kopi Lane Roasters", "sells": "Specialty coffee beans", "region": "Singapore"},
        "goal": {"meeting": "a free tasting"},
    }))
    buyer_sim.configure(profile)
    return profile


@pytest.fixture
def store(home):
    return buyer_sim.Store(home / "plugin-data" / "dealora" / "dealora.db")


@pytest.fixture
def company(store):
    return store.add_company("Tiong Bahru Bakes", website="https://tbb.example", stage="emailed",
                             contact_email="hello@tbb.example")


def first_email(store, company, kind="first"):
    return store.send_email(company["id"], "hello@tbb.example", "Beans for your bakes", "Hi…",
                            from_addr="Dora <dora@kopilane.example>", kind=kind)


def with_reaction(store, company, reaction):
    with store.connect() as db:
        db.execute("INSERT INTO sim_personas (company_id, reaction, persona, created_at) VALUES (?, ?, '{}', ?)",
                   (company["id"], reaction, buyer_sim.now_iso()))


# ------------------------------------------------------------------------------- who replies

def test_reactions_follow_their_weights():
    random.seed(7)
    draws = collections.Counter(buyer_sim.draw_reaction() for _ in range(20_000))
    for reaction, weight in buyer_sim.DEFAULT_REACTIONS.items():
        assert abs(draws[reaction] / 20_000 - weight) < 0.015, reaction
    assert sum(buyer_sim.DEFAULT_REACTIONS.values()) == pytest.approx(1.0)


def test_reaction_weights_can_be_overridden(monkeypatch):
    monkeypatch.setenv("SIM_REACTIONS", json.dumps({"interested": 1}))
    assert {buyer_sim.draw_reaction() for _ in range(50)} == {"interested"}


def test_a_silent_buyer_stays_silent_except_sometimes_after_a_follow_up(store, company, monkeypatch):
    with_reaction(store, company, "no_reply")
    email = first_email(store, company)
    assert buyer_sim.decide(store, email) == ("ignore", None)
    follow_up = first_email(store, company, kind="follow_up")
    monkeypatch.setattr(buyer_sim.random, "random", lambda: 0.10)       # inside the 15%
    decision, stance = buyer_sim.decide(store, follow_up)
    assert decision == "reply" and stance in ("interested", "timing", "not_interested", "price")
    monkeypatch.setattr(buyer_sim.random, "random", lambda: 0.20)
    assert buyer_sim.decide(store, follow_up) == ("ignore", None)


def test_the_first_reply_is_the_personas_reaction(store, company):
    with_reaction(store, company, "price")
    assert buyer_sim.decide(store, first_email(store, company)) == ("reply", "price")


# ------------------------------------------------------------------------------- the conversation

@pytest.mark.parametrize("intent, roll, expected", [
    ("interested", 0.5, ("reply", "meeting_agreed")),
    ("interested", 0.9, ("reply", "question")),
    ("price", 0.3, ("reply", "meeting_agreed")),
    ("price", 0.6, ("reply", "not_interested")),
    ("price", 0.9, ("ignore", None)),
    ("wrong_person", 0.4, ("reply", "interested")),
    ("unsubscribe", 0.1, ("ignore", None)),
    ("not_interested", 0.2, ("reply", "close_politely")),
    ("not_interested", 0.5, ("ignore", None)),
])
def test_the_next_reply_carries_on_from_the_buyers_last_intent(store, company, monkeypatch, intent, roll, expected):
    with_reaction(store, company, "interested")
    email = first_email(store, company)
    reply = store.receive_email(company["id"], "hello@tbb.example", "dora@kopilane.example", "Re: Beans", "Tell me more",
                                in_reply_to=email["id"])
    store.mark_email_handled(reply["id"], intent=intent)
    answer = store.send_email(company["id"], "hello@tbb.example", "Re: Beans", "Sure…",
                              from_addr="Dora <dora@kopilane.example>", kind="reply", in_reply_to=reply["id"])
    monkeypatch.setattr(buyer_sim.random, "random", lambda: roll)
    assert buyer_sim.decide(store, answer) == expected


def test_a_buyer_stops_after_four_replies(store, company):
    with_reaction(store, company, "interested")
    email = first_email(store, company)
    for _ in range(buyer_sim.MAX_INBOUND_PER_COMPANY):
        store.receive_email(company["id"], "hello@tbb.example", "dora@kopilane.example", "Re", "…", in_reply_to=email["id"])
    assert buyer_sim.decide(store, email) == ("ignore", None)


# ------------------------------------------------------------------------------- who is writing

def test_buyers_know_the_seller_and_its_market(home, store, company, monkeypatch):
    prompts = []

    def chat(messages, **kwargs):
        prompts.append(messages[0]["content"])
        return {"name": "Mei", "role": "Owner", "subject": "Re: Beans", "body": "Sounds good."}

    monkeypatch.setattr(buyer_sim, "chat", chat)
    persona = buyer_sim.make_persona(company, "hello@tbb.example", "interested")
    buyer_sim.write_reply(company, persona, [first_email(store, company)], "meeting_agreed")
    for prompt in prompts:
        assert "Kopi Lane Roasters" in prompt and "Singapore" in prompt
        assert "Hong Kong" not in prompt and "Dealora" not in prompt
    assert "Specialty coffee beans" in prompts[0] and "约一次a free tasting" in prompts[1]


def test_without_a_company_profile_the_wording_stays_plain(tmp_path):
    seller = buyer_sim.load_seller(tmp_path)
    assert seller == {"name": "a company", "sells": "", "region": "", "ask": "a short call"}


def test_the_api_key_comes_from_the_environment_or_the_profile(home, monkeypatch):
    (home.parent.parent / ".env").write_text("DEEPSEEK_API_KEY=root-key\n")
    assert buyer_sim.load_api_key() == "root-key"
    (home / ".env").write_text("OTHER=1\nDEEPSEEK_API_KEY='profile-key'\n")
    assert buyer_sim.load_api_key() == "profile-key"
    monkeypatch.setenv("SIM_API_KEY", "sim-key")
    assert buyer_sim.load_api_key() == "sim-key"


def test_settings_in_the_profiles_env_reach_the_simulator(home, monkeypatch):
    """Inside the gateway the simulator's script gets a cleaned-up environment: what the boss wrote
    in the profile's .env still counts, and the process environment wins over it."""
    assert buyer_sim.model() == "deepseek-flash"
    assert buyer_sim.delay_minutes() == (10.0, 120.0)
    (home / ".env").write_text('DEEPSEEK_API_KEY=k\nexport SIM_MODEL="other-model"\nSIM_MIN_DELAY_MIN=1\n'
                               "SIM_MAX_DELAY_MIN=2\nSIM_REACTIONS='{\"price\": 1}'\n")
    assert buyer_sim.model() == "other-model"
    assert buyer_sim.delay_minutes() == (1.0, 2.0)
    assert buyer_sim.draw_reaction() == "price"
    monkeypatch.setenv("SIM_MODEL", "from-the-environment")
    assert buyer_sim.model() == "from-the-environment"


# ------------------------------------------------------------------------------- delivery

class _Catch(BaseHTTPRequestHandler):
    seen: list = []

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        _Catch.seen.append((self.path, self.headers, body))   # header names match in any case
        self.send_response(202)
        self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture
def gateway():
    _Catch.seen = []
    server = HTTPServer(("127.0.0.1", 0), _Catch)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()


def test_a_reply_arrives_as_a_signed_webhook_at_the_recorded_route(home, store, company, gateway):
    data = home / "plugin-data" / "dealora"
    url = f"http://127.0.0.1:{gateway.server_port}/p/kopi/webhooks/kopi-email-reply"
    (data / "webhook.json").write_text(json.dumps({"url": url}))
    (data / "webhook-secret").write_text("s3cret\n")
    email = first_email(store, company)
    reply = buyer_sim.deliver(store, company, email, {"subject": "Re: Beans", "body": "Yes please"},
                              from_addr="hello@tbb.example")

    path, headers, body = _Catch.seen[0]
    assert path == "/p/kopi/webhooks/kopi-email-reply"
    assert headers["X-Request-ID"] == f"dealora-reply-{reply['id']}"
    signed = headers["X-Webhook-Timestamp"].encode() + b"." + body
    assert headers["X-Webhook-Signature-V2"] == hmac.new(b"s3cret", signed, hashlib.sha256).hexdigest()
    assert json.loads(body) == {"event_type": "email.reply", "email_id": reply["id"], "company": "Tiong Bahru Bakes",
                                "company_id": company["id"], "from": "hello@tbb.example", "subject": "Re: Beans"}
    assert store.get_email(reply["id"])["in_reply_to"] == email["id"]


def test_an_unreachable_gateway_does_not_lose_the_reply(home, store, company):
    (home / "plugin-data" / "dealora" / "webhook.json").write_text(json.dumps({"url": "http://127.0.0.1:9/x"}))
    reply = buyer_sim.deliver(store, company, first_email(store, company), {"subject": "Re", "body": "Hi"},
                              from_addr="hello@tbb.example")
    assert store.get_email(reply["id"])["status"] == "unread"
    assert any('"webhook_failed"' in line for line in buyer_sim.LOG_PATH.read_text().splitlines())


def test_a_reply_by_hand_needs_the_buyers_words(home, store, company, monkeypatch):
    sent = []
    monkeypatch.setattr(buyer_sim, "notify_hermes", lambda c, r: sent.append(r["id"]))
    first_email(store, company)
    with pytest.raises(SystemExit, match="empty"):
        buyer_sim.cmd_reply(store, company["name"], "  \n", None)
    assert sent == [] and [m["direction"] for m in store.thread(company["id"])] == ["out"]

    buyer_sim.cmd_reply(store, company["name"], "Can you do Friday?", None)
    assert len(sent) == 1 and store.get_email(sent[0])["body"] == "Can you do Friday?"
    assert store.get_email(sent[0])["subject"] == "Re: Beans for your bakes"


def test_an_answer_carries_one_re():
    assert buyer_sim.answer_subject("Beans for your bakes") == "Re: Beans for your bakes"
    assert buyer_sim.answer_subject("Re: Beans for your bakes") == "Re: Beans for your bakes"
    assert buyer_sim.answer_subject("RE: Beans") == "RE: Beans"


def test_one_tick_decides_then_delivers_when_due(home, store, company, monkeypatch):
    monkeypatch.setattr(buyer_sim, "chat", lambda messages, **kw: {"name": "Mei", "role": "Owner",
                                                                   "subject": "Re: Beans", "body": "Interested."})
    monkeypatch.setattr(buyer_sim, "draw_reaction", lambda: "interested")
    sent = []
    monkeypatch.setattr(buyer_sim, "notify_hermes", lambda c, r: sent.append(r["id"]))
    email = first_email(store, company)

    buyer_sim.schedule_new(store)
    buyer_sim.schedule_new(store)                                       # decided once
    with store.connect() as db:
        rows = [dict(r) for r in db.execute("SELECT * FROM sim_queue")]
    assert len(rows) == 1 and rows[0]["decision"] == "reply:interested" and rows[0]["status"] == "scheduled"
    assert buyer_sim.parse_iso(rows[0]["due_at"]) > datetime.now(timezone.utc)

    buyer_sim.deliver_due(store)
    assert sent == []                                                   # not due yet
    past = (datetime.now(timezone.utc) - timedelta(minutes=1)).astimezone(clock.TZ).isoformat(timespec="seconds")
    with store.connect() as db:
        db.execute("UPDATE sim_queue SET due_at = ?", (past,))
    buyer_sim.deliver_due(store)
    inbound = [m for m in store.thread(company["id"]) if m["direction"] == "in"]
    assert sent == [inbound[0]["id"]] and inbound[0]["in_reply_to"] == email["id"]
    with store.connect() as db:
        assert db.execute("SELECT status FROM sim_queue").fetchone()["status"] == "delivered"
