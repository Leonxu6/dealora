"""Telegram: the Bot API calls the plugin makes, against a fake Bot API, and what it sends."""

from __future__ import annotations

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from dealora import telegram


class FakeBotApi(BaseHTTPRequestHandler):
    """Token "good" works; chat "blocked" has blocked the bot; chat "busy" is rate limited; chat "picky"
    refuses formatted text, as Telegram does HTML it cannot parse."""

    sent: list = []

    def log_message(self, *args):
        pass

    def _answer(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        params = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        token, method = self.path.split("/")[1][3:], self.path.split("/")[2]
        if token != "good":
            return self._answer(401, {"ok": False, "error_code": 401, "description": "Unauthorized"})
        if method == "getMe":
            return self._answer(200, {"ok": True, "result": {"id": 1, "is_bot": True, "username": "dora_bot"}})
        if params.get("chat_id") == "blocked":
            return self._answer(403, {"ok": False, "error_code": 403, "description": "Forbidden: bot was blocked by the user"})
        if params.get("chat_id") == "busy":
            return self._answer(429, {"ok": False, "error_code": 429, "description": "Too Many Requests",
                                      "parameters": {"retry_after": 7}})
        if params.get("chat_id") == "picky" and params.get("parse_mode"):
            return self._answer(400, {"ok": False, "error_code": 400,
                                      "description": "Bad Request: can't parse entities"})
        FakeBotApi.sent.append((method, params))
        return self._answer(200, {"ok": True, "result": {"message_id": len(FakeBotApi.sent)}})


@pytest.fixture
def api(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeBotApi)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(telegram, "API", f"http://127.0.0.1:{server.server_address[1]}")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    FakeBotApi.sent = []
    yield FakeBotApi.sent
    server.shutdown()


def test_a_message_is_escaped_and_fits_in_one(api):
    text = telegram.text_of("Price for <Acme> & co", "A & B <c> " * 1000, footer="reply here")
    assert text.startswith("<b>Price for &lt;Acme&gt; &amp; co</b>\n\nA &amp; B &lt;c&gt;")
    assert len(text) <= telegram.LIMIT and text.endswith("…\n\n<i>reply here</i>")
    assert telegram.text_of("Short", "fine") == "<b>Short</b>\n\nfine"


def test_a_decisions_buttons_say_which_decision_and_option():
    buttons = telegram.decision_buttons(12, ["Offer 10% off", "Hold the price"])
    assert buttons == {"inline_keyboard": [[{"text": "Offer 10% off", "callback_data": "dealora:d:12:0"}],
                                           [{"text": "Hold the price", "callback_data": "dealora:d:12:1"}]]}
    assert telegram.parse_decision_button("dealora:d:12:1") == (12, 1)
    assert telegram.parse_decision_button("dealora:d:x:1") is None and telegram.parse_decision_button("other") is None


def test_a_button_shows_a_long_text_cut_at_a_word():
    assert telegram.label("Hold  the\nprice") == "Hold the price"
    assert telegram.label("Ship Monday 12-21 instead, and say it plainly: address in hand means it ships") == (
        "Ship Monday 12-21 instead, and say it plainly: address in…")
    chinese = telegram.label("周三会谈时当面定，邮件里只说「会谈时谈」" * 4)
    assert len(chinese) == telegram.BUTTON and chinese.endswith("谈…")
    assert telegram.options_in_full(["Offer 10% off", "Hold the price"]) == ""


def test_each_failure_says_what_kind_it_is(api):
    assert telegram.call("good", "getMe")["username"] == "dora_bot"
    with pytest.raises(telegram.TelegramError) as refused:
        telegram.call("bad", "getMe")
    assert refused.value.kind == "auth"
    with pytest.raises(telegram.TelegramError) as blocked:
        telegram.send("good", "blocked", "hi")
    assert blocked.value.kind == "blocked"
    with pytest.raises(telegram.TelegramError) as busy:
        telegram.send("good", "busy", "hi")
    assert busy.value.kind == "rate" and busy.value.retry_after == 7
    with pytest.raises(telegram.TelegramError) as empty:
        telegram.call("", "getMe")
    assert empty.value.kind == "auth"


def test_nobody_answering_is_a_connection_problem(monkeypatch):
    with socket.socket() as spare:
        spare.bind(("127.0.0.1", 0))
        port = spare.getsockname()[1]
    monkeypatch.setattr(telegram, "API", f"http://127.0.0.1:{port}")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    with pytest.raises(telegram.TelegramError) as failed:
        telegram.call("good", "getMe", timeout=3)
    assert failed.value.kind == "connect"


def test_her_long_answer_goes_out_in_pieces_cut_at_lines(api):
    answer = "\n".join(f"line {n}: " + "x" * 60 for n in range(150))
    telegram.send_plain("good", "42", answer)
    pieces = [params["text"] for method, params in api]
    assert len(pieces) == 3 and all(len(piece) <= telegram.LIMIT for piece in pieces)
    assert "\n".join(pieces) == answer and all("parse_mode" not in params for _, params in api)
    telegram.send("good", "42", telegram.text_of("Decide", "a or b"), telegram.decision_buttons(3, ["a", "b"]))
    method, params = api[-1]
    assert params["parse_mode"] == "HTML" and params["reply_markup"]["inline_keyboard"][1][0]["callback_data"] == "dealora:d:3:1"


def test_her_markdown_becomes_telegrams_formatting():
    text = ("## Today\n- **Acme** replied: <yes> & more\n* see [their site](https://acme.example/a?b=1&c=2)\n"
            "run `dealora status` for **all `of` it**\n```\n**not bold** <x>\n```\n| a | b |")
    assert telegram.from_markdown(text) == (
        "<b>Today</b>\n• <b>Acme</b> replied: &lt;yes&gt; &amp; more\n"
        '• see <a href="https://acme.example/a?b=1&amp;c=2">their site</a>\n'
        "run <code>dealora status</code> for <b>all <code>of</code> it</b>\n**not bold** &lt;x&gt;\n| a | b |")
    assert telegram.from_markdown("2 * 3 * 4 and a_b_c") == "2 * 3 * 4 and a_b_c"


def test_an_answer_telegram_will_not_take_formatted_goes_plain(api):
    telegram.send_answer("good", "42", "**Bold** answer")
    assert api[-1][1] == {"chat_id": "42", "text": "<b>Bold</b> answer", "parse_mode": "HTML",
                          "disable_web_page_preview": True}
    telegram.send_answer("good", "picky", "**Bold** answer")
    assert api[-1][1] == {"chat_id": "picky", "text": "**Bold** answer", "disable_web_page_preview": True}


def test_markdown_tables_become_readable_lines():
    md = (
        "| Buyer | Stage | Next |\n"
        "| --- | --- | --- |\n"
        "| **Team Maple** | replied | call on Friday |\n"
        "```\n| a | b |\n| --- | --- |\n| 1 | 2 |\n```"
    )
    assert telegram.from_markdown(md) == (
        "<b>Team Maple</b> · stage: replied · next: call on Friday\n"
        "| a | b |\n| --- | --- |\n| 1 | 2 |"
    )
