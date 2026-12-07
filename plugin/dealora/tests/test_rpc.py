"""RPC methods the workbench calls that change something (the read-only ones are pinned in test_contract.py)."""

import pytest

from dealora import core, rpc


@pytest.fixture
def emailed(store, company, monkeypatch):
    """Dora has written to Acme, and the simulated buyer has a reply of their own on the way."""
    monkeypatch.setattr(core, "_store", store)
    first = store.send_email(company["id"], "buyer@acme.example", "Beans for your bakes", "Hello from Dora",
                             from_addr="dora@dealora.example")
    with store.connect() as db:
        db.execute("INSERT INTO sim_queue (email_id, company_id, decision, due_at, status, created_at)"
                   " VALUES (?, ?, 'reply:curious', '2026-12-04T11:00:00+08:00', 'scheduled', '2026-12-04T10:00:00+08:00')",
                   (first["id"], company["id"]))
    return first


def _queue_status(store, email_id):
    with store.connect() as db:
        return db.execute("SELECT status FROM sim_queue WHERE email_id = ?", (email_id,)).fetchone()["status"]


def test_the_boss_answering_as_the_buyer_replaces_the_simulated_reply(store, company, emailed):
    result = rpc.buyer_reply({"company": company["slug"], "body": "Send me your price list"})

    reply = store.get_email(result["email_id"])
    assert reply["direction"] == "in" and reply["in_reply_to"] == emailed["id"]
    assert reply["subject"] == "Re: Beans for your bakes"
    assert _queue_status(store, emailed["id"]) == "superseded"       # the buyer does not answer twice
    assert store.inbox_get(result["event_id"])["kind"] == "reply"


def test_an_answer_to_an_answer_keeps_one_re(store, company, emailed):
    store.send_email(company["id"], "buyer@acme.example", "Re: Beans for your bakes", "Following up",
                     from_addr="dora@dealora.example", kind="follow_up")

    result = rpc.buyer_reply({"company": company["slug"], "body": "Still thinking"})

    assert store.get_email(result["email_id"])["subject"] == "Re: Beans for your bakes"


def test_a_reply_needs_words_and_an_email_to_answer(store, company, monkeypatch):
    monkeypatch.setattr(core, "_store", store)
    with pytest.raises(ValueError, match="has not emailed"):
        rpc.buyer_reply({"company": company["slug"], "body": "Hi"})
    store.send_email(company["id"], "buyer@acme.example", "Hello", "Body", from_addr="dora@dealora.example")
    with pytest.raises(ValueError, match="body is required"):
        rpc.buyer_reply({"company": company["slug"], "body": "  "})
