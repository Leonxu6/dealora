"""The owner's own mailbox: which service an address is on, the messages she sends, and what the
mail sync does with what arrives (replies, automatic replies, bounces, the owner's own emails)."""

import json
import os
import smtplib
from datetime import datetime
from email.message import EmailMessage

import pytest

from dealora import core, inbox, mailer, tools
from dealora.clock import TZ
from dealora.mail import MailError, allowed, client, message, providers, read_env_file, signature_text, write_env_value
from dealora.mail.client import send as smtp_send
from dealora.mail.sync import MailSync

NOW = datetime(2026, 12, 3, 10, 0, tzinfo=TZ)          # a Thursday morning in Hong Kong


@pytest.fixture(autouse=True)
def plugin(store, monkeypatch):
    monkeypatch.setattr(core, "_store", store)
    monkeypatch.setattr(core, "_ctx", None)
    monkeypatch.setattr(core, "_settings", {"owner_name": "陳大文", "signature": ["陳大文", "好味麵包 創辦人", "+852 5555 0000"]})
    monkeypatch.setattr(core, "now", lambda: NOW)


def call(tool, /, **args):
    return json.loads(tools.HANDLERS[tool](args))


def raw(sender, to, subject, body, **headers):
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = sender, to, subject
    msg["Message-ID"] = headers.pop("message_id", f"<{abs(hash((sender, subject, body)))}@mail.example>")
    for name, value in headers.items():
        msg[name.replace("_", "-")] = value
    msg.set_content(body)
    return msg.as_bytes()


# ---------------------------------------------------------------- which service

def test_free_mailboxes_are_known_by_their_domain():
    assert providers.identify("someone@gmail.com").provider.key == "gmail"
    assert providers.identify("someone@foxmail.com").provider.key == "qq"
    netease = providers.identify("someone@163.com").provider
    assert netease.imap_id and netease.secret == "auth_code"
    for address in ("a@outlook.com", "a@hotmail.co.uk", "a@live.cn", "a@outlook.com.hk"):
        assert providers.identify(address).provider.supported is False


def test_a_company_domain_is_known_by_its_mail_servers():
    workspace = providers.identify("boss@bakery.example", lookup_mx=lambda d: ("aspmx.l.google.com",))
    assert workspace.provider.key == "google_workspace" and workspace.imap_host == "imap.gmail.com"
    exmail = providers.identify("boss@bakery.example", lookup_mx=lambda d: ("mxbiz1.qq.com", "mxbiz2.qq.com"))
    assert exmail.provider.key == "exmail"
    m365 = providers.identify("boss@bakery.example", lookup_mx=lambda d: ("bakery-example.mail.protection.outlook.com",))
    assert not m365.provider.supported and "微軟" in m365.provider.why_not_in("zh-hant")


@pytest.mark.parametrize("tool, output", [
    ("dig", "10 alt1.mx.bakery.example.\n5 mx.bakery.example.\n"),
    ("nslookup", "Non-authoritative answer:\nbakery.example\tmail exchanger = 10 alt1.mx.bakery.example.\n"
                 "bakery.example\tmail exchanger = 5 mx.bakery.example.\n"),
    ("nslookup", "Non-authoritative answer:\r\n"                          # Windows' own nslookup
                 "bakery.example  MX preference = 10, mail exchanger = alt1.mx.bakery.example\r\n"
                 "bakery.example  MX preference = 5, mail exchanger = mx.bakery.example\r\n"),
])
def test_mail_servers_are_read_from_dig_or_nslookup(monkeypatch, tool, output):
    import builtins
    import subprocess
    real_import = builtins.__import__

    def no_dnspython(name, *args, **kwargs):
        if name.startswith("dns"):
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_dnspython)
    monkeypatch.setattr(providers.shutil, "which", lambda name: name if name == tool else None)
    monkeypatch.setattr(providers.subprocess, "run",
                        lambda command, **kw: subprocess.CompletedProcess(command, 0, stdout=output, stderr=""))
    assert providers.mx_hosts("bakery.example") == ("mx.bakery.example", "alt1.mx.bakery.example")


def test_an_unknown_host_gets_its_servers_guessed():
    found = providers.identify("boss@tiny.example", lookup_mx=lambda d: ("mx.hosting.example",),
                               guess=lambda d: (f"mail.{d}", f"mail.{d}"))
    assert not found.known and (found.imap_host, found.smtp_host) == ("mail.tiny.example", "mail.tiny.example")
    reachable = {("imap.tiny.example", 993), ("smtp.tiny.example", 587)}
    assert providers.guess_servers("tiny.example", reachable=lambda h, p, t: (h, p) in reachable) == \
        ("imap.tiny.example", "smtp.tiny.example")
    with pytest.raises(ValueError):
        providers.split_address("not an address")


def test_steps_come_in_the_wizards_language():
    gmail = providers.PROVIDERS["gmail"]
    assert "apppasswords" in gmail.steps_in("zh")[1] and "Create" in gmail.steps_in("en")[2]
    assert gmail.steps_in("fr") == gmail.steps_in("zh-hant")


def test_the_allowlist_and_the_env_file(tmp_path):
    assert allowed("anyone@x.example", [])
    assert allowed("me@test.example", ["@test.example"]) and allowed("me@test.example", "me@test.example, b@c.example")
    assert not allowed("buyer@real.example", ["@test.example"])
    env = tmp_path / ".env"
    env.write_text('DEEPSEEK_API_KEY=sk-x # the key\nEMAIL_PASSWORD="abcd efgh ijkl mnop"\n# note\n')
    assert read_env_file(env)["EMAIL_PASSWORD"] == "abcd efgh ijkl mnop" and read_env_file(env)["DEEPSEEK_API_KEY"] == "sk-x"
    for password in ("plainAppPassword16", 'we"ird \\ pass #1', "it's ok", "ab-cd-ef"):
        write_env_value(env, "EMAIL_PASSWORD", password)
        assert read_env_file(env)["EMAIL_PASSWORD"] == password and read_env_file(env)["DEEPSEEK_API_KEY"] == "sk-x"
    assert env.read_text().count("EMAIL_PASSWORD") == 1
    assert os.name == "nt" or env.stat().st_mode & 0o777 == 0o600    # Windows: the profile folder's own access rules
    assert signature_text(["A", "B"]) == "A\nB" and signature_text("A\\nB") == "A\nB"


# ---------------------------------------------------------------- messages

def test_an_outgoing_message_is_plain_and_in_the_owners_name():
    msg = message.compose(from_addr="owner@shop.example", from_name="陳大文", to="buyer@acme.example",
                          subject="合作", body="您好", signature="陳大文\n好味麵包")
    text = msg.as_string()
    assert "=?utf-8?" in msg["From"].lower() or "陳大文" in str(msg["From"])
    assert msg["Message-ID"].endswith("@shop.example>") and msg.get_content_type() == "text/plain"
    assert msg.get_content().rstrip().endswith("好味麵包")
    assert "X-Mailer" not in text and "Dora" not in text and "AI" not in text
    again = message.compose(from_addr="o@shop.example", from_name="", to="b@a.example", subject="Re: 合作",
                            body="您好\n\n陳大文\n好味麵包", signature="陳大文\n好味麵包",
                            in_reply_to="<b@a.example>", references=["<first@shop.example>"])
    assert again.get_content().count("好味麵包") == 1                   # not signed twice
    assert again["In-Reply-To"] == "<b@a.example>" and again["References"] == "<first@shop.example> <b@a.example>"


def test_parsing_a_reply_html_cc_and_attachments():
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Cc"] = "Mary Lee <Mary@Acme.example>", "owner@shop.example", "boss@acme.example"
    msg["Subject"], msg["Message-ID"] = "Re: 合作", "<r1@acme.example>"
    msg["In-Reply-To"], msg["References"] = "<o1@shop.example>", "<o0@shop.example> <o1@shop.example>"
    msg.set_content("Plain part")
    msg.add_alternative("<html><body><p>Hello <b>there</b></p><div>Price?</div><style>p{}</style></body></html>",
                        subtype="html")
    msg.add_attachment(b"%PDF-1", maintype="application", subtype="pdf", filename="menu.pdf")
    parsed = message.parse(msg.as_bytes())
    assert (parsed.from_addr, parsed.from_name, parsed.cc) == ("mary@acme.example", "Mary Lee", ["boss@acme.example"])
    assert parsed.thread_ids() == ["<o1@shop.example>", "<o0@shop.example>"]
    assert parsed.text == "Plain part" and parsed.attachments[0]["filename"] == "menu.pdf"
    assert not parsed.auto_reply and not parsed.bounce
    assert message.html_to_text("<p>Hello <b>there</b></p><div>Price?</div>") == "Hello there\n\nPrice?"


def test_automatic_replies_and_quoted_text():
    away = message.parse(raw("mary@acme.example", "owner@shop.example", "自動回覆：休假中", "1 月 5 日回來",
                             Auto_Submitted="auto-replied"))
    assert away.auto_reply
    reply = "好的，請報價。\n\nOn Thu, 3 Dec 2026 at 10:00, Owner <owner@shop.example> wrote:\n> 您好\n> 我們做麵包"
    assert message.new_text(reply) == "好的，請報價。"
    assert message.new_text("可以\n\n在 2026年12月3日 週四 10:00，Owner <owner@shop.example> 寫道：\n> 舊的") == "可以"
    assert message.new_text("> 只有引用") == "> 只有引用"                 # nothing new: keep it all


def test_a_bounce_names_the_address_that_failed():
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = "Mail Delivery System <MAILER-DAEMON@mx.example>", "owner@shop.example", \
        "Undelivered Mail Returned to Sender"
    msg["Content-Type"] = 'multipart/report; report-type=delivery-status; boundary="b"'
    body = ('--b\nContent-Type: text/plain\n\nThe mail could not be delivered.\n\n'
            '--b\nContent-Type: message/delivery-status\n\nReporting-MTA: dns; mx.example\n\n'
            'Final-Recipient: rfc822; nobody@acme.example\nAction: failed\nStatus: 5.1.1\n\n'
            '--b\nContent-Type: text/rfc822-headers\n\nMessage-ID: <o1@shop.example>\nSubject: 合作\n\n--b--\n')
    bounce = message.parse(msg.as_bytes().split(b"\n\n", 1)[0] + b"\n\n" + body.encode())
    assert bounce.bounce and bounce.failed_recipients == ["nobody@acme.example"]
    assert bounce.original_message_id == "<o1@shop.example>" and "<o1@shop.example>" in bounce.thread_ids()


# ---------------------------------------------------------------- sending

def test_she_writes_from_the_owners_mailbox(store, company, mailbox):
    out = call("email_send", company="acme-ltd", subject="合作", body="您好，我們做麵包。", kind="first")
    [(msg, recipients)] = mailbox.sent
    assert out["sent"] and recipients == ["buyer@acme.example"] and msg["To"] == "buyer@acme.example"
    assert "owner@shop.example" in msg["From"] and msg.get_content().rstrip().endswith("+852 5555 0000")
    stored = store.get_email(out["email_id"])
    assert (stored["status"], stored["from_addr"], stored["from_name"]) == ("sent", "owner@shop.example", "陳大文")
    assert stored["message_id"] == msg["Message-ID"] and stored["body"].endswith("+852 5555 0000")


def test_line_breaks_the_model_escaped_twice_never_reach_a_customer(store, company, mailbox):
    # Some models write a line break as the two characters backslash and n.
    out = call("email_send", company="acme-ltd", subject="合作", body="Dear Mary,\\n\\nWe bake bread.", kind="first")
    [(msg, _)] = mailbox.sent
    assert msg.get_content().startswith("Dear Mary,\n\nWe bake bread.") and "\\n" not in msg.get_content()
    assert store.get_email(out["email_id"])["body"].startswith("Dear Mary,\n\nWe bake bread.")


def test_a_reply_answers_whoever_wrote_in_the_same_thread(store, company, mailbox):
    first = call("email_send", company="acme-ltd", subject="合作", body="您好", kind="first")
    sent_id = store.get_email(first["email_id"])["message_id"]
    inbound = store.receive_email(company["id"], "mary@acme.example", "owner@shop.example", "Re: 合作", "請報價",
                                  in_reply_to=first["email_id"], message_id="<r1@acme.example>",
                                  refs=[sent_id], reply_to="sales@acme.example")
    out = call("email_send", company="acme-ltd", subject="Re: 合作", body="報價如下", kind="reply")
    msg, recipients = mailbox.sent[-1]
    assert out["to"] == "sales@acme.example" and recipients == ["sales@acme.example"]
    assert msg["In-Reply-To"] == "<r1@acme.example>" and msg["References"] == f"{sent_id} <r1@acme.example>"
    assert store.get_email(out["email_id"])["in_reply_to"] == inbound["id"]
    follow = call("email_send", company="acme-ltd", subject="Re: 合作", body="想跟進一下", kind="follow_up")
    assert mailbox.sent[-1][0]["In-Reply-To"] == store.get_email(out["email_id"])["message_id"]
    assert follow["sent"]


def test_test_settings_limits_and_dead_addresses(store, company, mailbox, monkeypatch):
    core._settings["mail_allowlist"] = ["@test.example"]
    out = call("email_send", company="acme-ltd", subject="合作", body="您好", kind="first")
    assert "测试设置" in out["error"] and not mailbox.sent and store.thread(company["id"]) == []
    core._settings["mail_allowlist"] = []

    core._settings["daily_first_emails"] = 1
    assert call("email_send", company="acme-ltd", subject="合作", body="您好", kind="first")["sent"]
    other = store.add_company("Beta Co", stage="researched", contact_email="hi@beta.example")
    assert "上限" in call("email_send", company=other["slug"], subject="合作", body="您好", kind="first")["error"]

    store.email_set_status(store.thread(company["id"])[0]["id"], "bounced")
    gamma = store.add_company("Gamma Co", stage="researched", contact_email="buyer@acme.example")
    core._settings["daily_first_emails"] = 30
    assert "退过信" in call("email_send", company=gamma["slug"], subject="合作", body="您好", kind="first")["error"]


def test_a_failed_send_is_not_counted_and_a_refused_password_stops_mail(store, company, mailbox):
    mailbox.fail = MailError("connect", "Connection refused", "smtp")
    out = call("email_send", company="acme-ltd", subject="合作", body="您好", kind="first")
    assert "连不上" in out["error"]
    [failed] = store.thread(company["id"])
    assert failed["status"] == "failed" and store.get_company(company["id"])["stage"] == "researched"
    assert store.agenda_list(company_id=company["id"]) == []
    assert store.report_list()[0]["title"] == "連不上郵箱"            # the boss hears it, once

    assert call("email_send", company="acme-ltd", subject="合作", body="您好", kind="first")["sent"]   # a retry is allowed
    mailbox.fail = MailError("auth", "535 Login fail", "smtp")
    other = store.add_company("Beta Co", stage="researched", contact_email="hi@beta.example")
    assert "密码" in call("email_send", company=other["slug"], subject="合作", body="您好", kind="first")["error"]
    assert mailer.blocked(mailbox.account)
    assert "密码" in call("email_send", company=other["slug"], subject="合作", body="再試", kind="first")["error"]
    assert len(mailbox.sent) == 1                                     # nothing more was tried


def test_binding_the_mailbox_again_lifts_the_stop(store, company, mailbox, monkeypatch):
    mailbox.fail = MailError("auth", "535 Login fail", "smtp")
    call("email_send", company="acme-ltd", subject="合作", body="您好", kind="first")
    assert mailer.blocked(mailbox.account) and not mailer.kick()
    from dealora.mail import Account
    mailbox.account = Account(address="owner@shop.example", password="new-app-password", imap_host="imap.shop.example",
                              smtp_host="smtp.shop.example")
    monkeypatch.setattr(mailer, "_run", lambda: None)
    mailer._sync_state.update(next=0.0, thread=None)
    assert mailer.kick() and mailer.problem() is None
    assert call("email_send", company="acme-ltd", subject="合作", body="您好", kind="first")["sent"]


def test_mail_goes_out_on_working_days_only_by_default(store, company, mailbox, monkeypatch):
    monkeypatch.setattr(core, "now", lambda: datetime(2026, 12, 5, 11, 0, tzinfo=TZ))     # a Saturday
    out = call("email_send", company="acme-ltd", subject="合作", body="您好", kind="first")
    assert "不在工作时间" in out["error"] and not mailbox.sent


SATURDAY = datetime(2026, 12, 5, 23, 40, tzinfo=TZ)
MONDAY = datetime(2026, 12, 7, 9, 5, tzinfo=TZ)
LETTER = "陳先生您好：\n\n我是拾帧 AI 的創辦人，想跟您聊聊。"


def test_a_letter_written_out_of_hours_goes_out_as_it_was_written(store, company, mailbox, monkeypatch):
    monkeypatch.setattr(core, "now", lambda: SATURDAY)
    held = call("email_send", company="acme-ltd", subject="合作", body=LETTER, kind="first")
    assert held["sent"] is False and "不在工作时间" in held["error"] and not mailbox.sent
    draft = held["draft"]
    assert (draft["subject"], draft["body"], draft["to"]) == ("合作", LETTER, "buyer@acme.example")
    assert f"draft={draft['id']}" in held["error"]
    assert call("company_get", company="acme-ltd")["drafts"] == [draft]

    monkeypatch.setattr(core, "now", lambda: MONDAY)
    # Written again from the notes in the morning, the product's name came out wrong: refused, and shown the stored one.
    rewrite = call("email_send", company="acme-ltd", subject="合作", body=LETTER.replace("拾帧", "帧悦"), kind="first")
    assert "error" in rewrite and LETTER in rewrite["error"] and not mailbox.sent

    out = call("email_send", company="acme-ltd", draft=draft["id"])
    [(msg, recipients)] = mailbox.sent
    assert out["sent"] and recipients == ["buyer@acme.example"] and msg["Subject"] == "合作"
    assert msg.get_content().startswith(LETTER)
    assert store.draft_get(draft["id"])["status"] == "sent" and store.draft_get(draft["id"])["email_id"] == out["email_id"]
    assert call("company_get", company="acme-ltd")["drafts"] == []
    assert "已经发出" in call("email_send", company="acme-ltd", draft=draft["id"])["error"] and len(mailbox.sent) == 1


def test_the_same_letter_given_again_goes_out_and_a_named_draft_can_be_changed(store, company, mailbox, monkeypatch):
    monkeypatch.setattr(core, "now", lambda: SATURDAY)
    first = call("email_send", company="acme-ltd", subject="合作", body=LETTER, kind="first")["draft"]
    again = call("email_send", company="acme-ltd", subject="合作", body=LETTER, kind="first")["draft"]
    assert again["id"] == first["id"]                                  # still one letter waiting, not two

    monkeypatch.setattr(core, "now", lambda: MONDAY)
    beta = store.add_company("Beta Co", stage="researched", contact_email="hi@beta.example")
    monkeypatch.setattr(core, "now", lambda: SATURDAY)
    beta_draft = call("email_send", company=beta["slug"], subject="合作", body="您好", kind="first")["draft"]
    monkeypatch.setattr(core, "now", lambda: MONDAY)
    assert "没有草稿" in call("email_send", company="acme-ltd", draft=beta_draft["id"])["error"]

    # The same text with other line breaks is the same letter: it goes out, and the draft is done.
    assert call("email_send", company="acme-ltd", subject="合作", body=LETTER.replace("\n\n", "\n"), kind="first")["sent"]
    assert mailbox.sent[-1][0].get_content().startswith(LETTER)
    assert store.draft_get(first["id"])["status"] == "sent"

    # Naming the draft is how she changes it on purpose.
    out = call("email_send", company=beta["slug"], draft=beta_draft["id"], subject="合作", body="您好，改過的版本")
    assert out["sent"] and mailbox.sent[-1][0].get_content().startswith("您好，改過的版本")
    assert store.draft_get(beta_draft["id"])["note"] == "发出前改过"


@pytest.mark.parametrize("contact", ["purchasing@acme.example", None])
def test_a_draft_requires_a_confirmed_address_when_the_contact_changes(store, company, mailbox, monkeypatch, contact):
    monkeypatch.setattr(core, "now", lambda: SATURDAY)
    letter = dict(company="acme-ltd", subject="合作", body=LETTER, kind="first")
    draft = call("email_send", **letter)["draft"]
    call("company_update", company="acme-ltd", contact_email=contact)
    monkeypatch.setattr(core, "now", lambda: MONDAY)
    assert "收件地址" in call("email_send", **letter)["error"]
    assert "收件地址" in call("email_send", company="acme-ltd", draft=draft["id"])["error"]
    assert not mailbox.sent and store.draft_get(draft["id"])["status"] == "waiting"
    address = contact or "new@acme.example"
    assert call("email_send", company="acme-ltd", draft=draft["id"], to=address)["sent"]
    [(msg, recipients)] = mailbox.sent
    assert recipients == [address] and msg.get_content().startswith(LETTER)


def test_an_explicit_draft_recipient_does_not_become_the_default_for_new_mail(company, mailbox, monkeypatch):
    monkeypatch.setattr(core, "now", lambda: SATURDAY)
    letter = dict(company="acme-ltd", subject="合作", body=LETTER, kind="first")
    draft = call("email_send", **letter, to="mary@acme.example")["draft"]
    monkeypatch.setattr(core, "now", lambda: MONDAY)
    assert "error" in call("email_send", **letter) and not mailbox.sent
    assert call("email_send", company="acme-ltd", draft=draft["id"])["to"] == "mary@acme.example"


def test_a_multiline_subject_cannot_lock_a_draft(store, company, mailbox, monkeypatch):
    monkeypatch.setattr(core, "now", lambda: SATURDAY)
    letter = dict(company="acme-ltd", body=LETTER, kind="first")
    assert "一行" in call("email_send", **letter, subject="合作\n提案")["error"]
    assert not store.drafts_waiting(company["id"])
    draft = call("email_send", **letter, subject="合作")["draft"]
    monkeypatch.setattr(core, "now", lambda: MONDAY)
    assert "一行" in call("email_send", **letter, draft=draft["id"], subject="新\r\n标题")["error"]
    assert not mailbox.sent and store.draft_get(draft["id"])["status"] == "waiting"
    assert call("email_send", **letter, draft=draft["id"], subject="新标题")["sent"]
    assert mailbox.sent[0][0]["Subject"] == "新标题"


def test_a_legacy_multiline_subject_can_be_corrected_outside_hours(store, company, mailbox, monkeypatch):
    draft = store.draft_hold(company["id"], "first", company["contact_email"], "A\nB", LETTER, None, None)
    monkeypatch.setattr(core, "now", lambda: SATURDAY)
    fixed = call("email_send", company="acme-ltd", draft=draft["id"], subject="A B", body=LETTER)
    assert fixed["draft"]["subject"] == "A B"
    monkeypatch.setattr(core, "now", lambda: MONDAY)
    assert call("email_send", company="acme-ltd", draft=draft["id"])["sent"]
    assert mailbox.sent[0][0]["Subject"] == "A B"


def test_an_automatic_notice_cannot_redirect_a_held_reply(store, company, mailbox, monkeypatch):
    customer = store.receive_email(company["id"], "buyer@acme.example", "owner@shop.example", "Prices?", "Quote",
                                   message_id="<buyer@acme.example>", reply_to="purchasing@acme.example")
    monkeypatch.setattr(core, "now", lambda: SATURDAY)
    draft = call("email_send", company="acme-ltd", subject="Re: Prices?", body="Offer", kind="reply")["draft"]
    away = store.receive_email(company["id"], "no-reply@acme.example", "owner@shop.example", "Re: Prices?", "Away",
                               message_id="<auto@acme.example>", headers="Auto-Submitted: auto-replied\n")
    inbox.reply_arrived(store, away["id"], auto=True)
    monkeypatch.setattr(core, "now", lambda: MONDAY)
    assert call("email_send", company="acme-ltd", draft=draft["id"])["sent"]
    [(msg, recipients)] = mailbox.sent
    assert recipients == [customer["reply_to"]] and msg["In-Reply-To"] == customer["message_id"]


def test_a_held_reply_that_new_mail_overtook_is_not_sent_as_it_was(store, company, mailbox, monkeypatch):
    first = call("email_send", company="acme-ltd", subject="合作", body="您好", kind="first")
    store.receive_email(company["id"], "mary@acme.example", "owner@shop.example", "Re: 合作", "請報價",
                        in_reply_to=first["email_id"])
    monkeypatch.setattr(core, "now", lambda: SATURDAY)
    draft = call("email_send", company="acme-ltd", subject="Re: 合作", body="報價如下", kind="reply")["draft"]
    store.receive_email(company["id"], "mary@acme.example", "owner@shop.example", "Re: 合作", "其實我們要兩千件")
    monkeypatch.setattr(core, "now", lambda: MONDAY)
    assert "接不上" in call("email_send", company="acme-ltd", draft=draft["id"])["error"] and len(mailbox.sent) == 1
    out = call("email_send", company="acme-ltd", draft=draft["id"], subject="Re: 合作", body="兩千件的報價如下")
    assert out["sent"] and mailbox.sent[-1][0].get_content().startswith("兩千件的報價如下")


def test_the_days_cap_holds_the_letter_and_closing_the_company_drops_it(store, company, mailbox):
    core._settings["daily_first_emails"] = 1
    other = store.add_company("Beta Co", stage="researched", contact_email="hi@beta.example")
    assert call("email_send", company=other["slug"], subject="合作", body="您好", kind="first")["sent"]
    held = call("email_send", company="acme-ltd", subject="合作", body=LETTER, kind="first")
    assert "上限" in held["error"] and held["draft"]["body"] == LETTER
    call("company_update", company="acme-ltd", stage="closed", close_reason="不合適")
    assert store.draft_get(held["draft"]["id"])["status"] == "dropped"
    assert call("company_get", company="acme-ltd")["drafts"] == []


def at_the_same_time(store, monkeypatch, method, *calls):
    """Run the tool calls in two workers that both finish reading before either reaches *method*."""
    import threading
    barrier, original = threading.Barrier(len(calls)), getattr(store, method)

    def waiting(*args, **kwargs):
        barrier.wait(timeout=5)
        return original(*args, **kwargs)
    monkeypatch.setattr(store, method, waiting)
    results = [None] * len(calls)

    def run(i, kwargs):
        results[i] = call("email_send", **kwargs)
    workers = [threading.Thread(target=run, args=(i, kwargs)) for i, kwargs in enumerate(calls)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(timeout=10)
    monkeypatch.setattr(store, method, original)
    return results


def test_a_changed_reply_goes_to_whoever_wrote_last(store, company, mailbox, monkeypatch):
    first = call("email_send", company="acme-ltd", subject="合作", body="您好", kind="first")
    store.receive_email(company["id"], "mary@acme.example", "owner@shop.example", "Re: 合作", "請報價",
                        in_reply_to=first["email_id"], message_id="<a1@acme.example>")
    monkeypatch.setattr(core, "now", lambda: SATURDAY)
    draft = call("email_send", company="acme-ltd", subject="Re: 合作", body="報價如下", kind="reply")["draft"]
    assert draft["to"] == "mary@acme.example"
    store.receive_email(company["id"], "bob@acme.example", "owner@shop.example", "Re: 合作", "報價請寄採購部",
                        in_reply_to=first["email_id"], message_id="<b1@acme.example>",
                        reply_to="purchasing@acme.example")
    monkeypatch.setattr(core, "now", lambda: MONDAY)
    assert "接不上" in call("email_send", company="acme-ltd", draft=draft["id"])["error"]
    out = call("email_send", company="acme-ltd", draft=draft["id"], subject="Re: 合作", body="採購部您好，報價如下")
    msg, recipients = mailbox.sent[-1]
    assert out["sent"] and out["to"] == "purchasing@acme.example" and recipients == ["purchasing@acme.example"]
    assert msg["In-Reply-To"] == "<b1@acme.example>"


def test_a_held_follow_up_is_not_sent_once_they_answered(store, company, mailbox, monkeypatch):
    first = call("email_send", company="acme-ltd", subject="合作", body="您好", kind="first")
    monkeypatch.setattr(core, "now", lambda: SATURDAY)
    dropped = call("email_send", company="acme-ltd", subject="Re: 合作", body="想跟進一下", kind="follow_up")["draft"]
    reply = store.receive_email(company["id"], "mary@acme.example", "owner@shop.example", "Re: 合作", "有興趣",
                                in_reply_to=first["email_id"])
    inbox.reply_arrived(store, reply["id"])
    assert store.draft_get(dropped["id"])["status"] == "dropped"
    assert call("company_get", company="acme-ltd")["drafts"] == []
    monkeypatch.setattr(core, "now", lambda: MONDAY)
    assert "作废" in call("email_send", company="acme-ltd", draft=dropped["id"])["error"] and len(mailbox.sent) == 1


def test_a_held_follow_up_is_checked_against_newer_mail_and_out_of_office_is_no_answer(store, company, mailbox,
                                                                                         monkeypatch):
    first = call("email_send", company="acme-ltd", subject="合作", body="您好", kind="first")
    monkeypatch.setattr(core, "now", lambda: SATURDAY)
    draft = call("email_send", company="acme-ltd", subject="Re: 合作", body="想跟進一下", kind="follow_up")["draft"]
    away = store.receive_email(company["id"], "mary@acme.example", "owner@shop.example", "Out of Office: 合作",
                               "I am away until Monday.", in_reply_to=first["email_id"],
                               headers="Auto-Submitted: auto-replied\nSubject: Out of Office: 合作\n")
    inbox.reply_arrived(store, away["id"], auto=True)
    assert store.draft_get(draft["id"])["status"] == "waiting"
    # A real answer the reply event never reached (a pass cut short): the send itself notices it.
    store.receive_email(company["id"], "mary@acme.example", "owner@shop.example", "Re: 合作", "有興趣",
                        in_reply_to=first["email_id"])
    monkeypatch.setattr(core, "now", lambda: MONDAY)
    assert "接不上" in call("email_send", company="acme-ltd", draft=draft["id"])["error"] and len(mailbox.sent) == 1


def test_out_of_office_leaves_a_held_follow_up_sendable(store, company, mailbox, monkeypatch):
    first = call("email_send", company="acme-ltd", subject="合作", body="您好", kind="first")
    monkeypatch.setattr(core, "now", lambda: SATURDAY)
    draft = call("email_send", company="acme-ltd", subject="Re: 合作", body="想跟進一下", kind="follow_up")["draft"]
    away = store.receive_email(company["id"], "mary@acme.example", "owner@shop.example", "Automatic reply: 合作",
                               "I am away.", in_reply_to=first["email_id"], headers="X-Autoreply: yes\n")
    inbox.reply_arrived(store, away["id"], auto=True)
    monkeypatch.setattr(core, "now", lambda: MONDAY)
    assert call("email_send", company="acme-ltd", draft=draft["id"])["sent"]


def test_two_workers_sending_one_draft_send_it_once(store, company, mailbox, monkeypatch):
    call("email_send", company="acme-ltd", subject="合作", body="您好", kind="first")
    monkeypatch.setattr(core, "now", lambda: SATURDAY)
    draft = call("email_send", company="acme-ltd", subject="Re: 合作", body="想跟進一下", kind="follow_up")["draft"]
    monkeypatch.setattr(core, "now", lambda: MONDAY)
    results = at_the_same_time(store, monkeypatch, "draft_claim",
                               {"company": "acme-ltd", "draft": draft["id"]}, {"company": "acme-ltd", "draft": draft["id"]})
    assert sorted(bool(r.get("sent")) for r in results) == [False, True]
    assert "另一项工作" in next(r["error"] for r in results if not r.get("sent"))
    assert len(mailbox.sent) == 2                                      # the first email and one follow-up
    assert store.draft_get(draft["id"])["status"] == "sent"


def test_a_correction_whose_send_failed_is_what_a_retry_sends(store, company, mailbox, monkeypatch):
    monkeypatch.setattr(core, "now", lambda: SATURDAY)
    wrong = LETTER.replace("拾帧", "帧悦")
    draft = call("email_send", company="acme-ltd", subject="合作", body=wrong, kind="first")["draft"]
    monkeypatch.setattr(core, "now", lambda: MONDAY)
    mailbox.fail = MailError("rejected", "451 4.7.1 Try again later", "smtp")
    assert "拒收" in call("email_send", company="acme-ltd", draft=draft["id"], subject="合作", body=LETTER)["error"]
    kept = store.draft_get(draft["id"])
    assert (kept["status"], kept["body"]) == ("waiting", LETTER)
    out = call("email_send", company="acme-ltd", draft=draft["id"])
    assert out["sent"] and mailbox.sent[-1][0].get_content().startswith(LETTER)


def test_two_letters_held_at_once_do_not_overwrite_each_other(store, company, mailbox, monkeypatch):
    monkeypatch.setattr(core, "now", lambda: SATURDAY)
    results = at_the_same_time(store, monkeypatch, "draft_hold",
                               {"company": "acme-ltd", "subject": "合作", "body": "版本一", "kind": "first"},
                               {"company": "acme-ltd", "subject": "合作", "body": "版本二", "kind": "first"})
    [saved] = [r for r in results if "draft" in r]
    [refused] = [r for r in results if "draft" not in r]
    assert "没有存" in refused["error"] and saved["draft"]["body"] in refused["error"]
    assert store.draft_get(saved["draft"]["id"])["body"] == saved["draft"]["body"]

    # The same letter twice is one letter; two changes to one draft at once: only the first counts.
    beta = store.add_company("Beta Co", stage="researched", contact_email="hi@beta.example")
    same = at_the_same_time(store, monkeypatch, "draft_hold",
                            *[{"company": beta["slug"], "subject": "合作", "body": "您好", "kind": "first"}] * 2)
    assert same[0]["draft"]["id"] == same[1]["draft"]["id"]
    changes = at_the_same_time(store, monkeypatch, "draft_hold",
                               {"company": beta["slug"], "draft": same[0]["draft"]["id"], "subject": "合作", "body": "改一"},
                               {"company": beta["slug"], "draft": same[0]["draft"]["id"], "subject": "合作", "body": "改二"})
    [kept] = [r["draft"]["body"] for r in changes if "draft" in r]
    assert store.draft_get(same[0]["draft"]["id"])["body"] == kept


def test_a_bare_call_sends_nothing(store, company, mailbox, monkeypatch):
    monkeypatch.setattr(core, "now", lambda: SATURDAY)
    draft = call("email_send", company="acme-ltd", subject="合作", body=LETTER, kind="first")["draft"]
    monkeypatch.setattr(core, "now", lambda: MONDAY)
    assert "kind、subject、body" in call("email_send", company="acme-ltd")["error"]
    assert "kind、subject、body" in call("email_send", company="acme-ltd", kind="first")["error"]
    assert "kind、subject、body" in call("email_send", company="acme-ltd", subject="合作", body=LETTER)["error"]
    assert not mailbox.sent and store.draft_get(draft["id"])["status"] == "waiting"


def test_unsubscribing_drops_held_letters(store, company, mailbox, monkeypatch):
    first = call("email_send", company="acme-ltd", subject="合作", body="您好", kind="first")
    monkeypatch.setattr(core, "now", lambda: SATURDAY)
    draft = call("email_send", company="acme-ltd", subject="Re: 合作", body="想跟進一下", kind="follow_up")["draft"]
    stop = store.receive_email(company["id"], "mary@acme.example", "owner@shop.example", "Re: 合作", "請別再發了",
                               in_reply_to=first["email_id"])
    call("email_mark_handled", email_id=stop["id"], intent="unsubscribe")
    assert store.draft_get(draft["id"])["status"] == "dropped"
    assert call("company_get", company="acme-ltd")["drafts"] == []


def test_no_mailbox_yet(store, company, mailbox, monkeypatch):
    monkeypatch.setattr(mailer, "account", lambda: None)
    assert "dealora mail" in call("email_send", company="acme-ltd", subject="合作", body="您好", kind="first")["error"]


def test_working_days():
    thursday = datetime(2026, 12, 3, 10, 0, tzinfo=TZ)
    assert tools.workdays_later(thursday, 3).date().isoformat() == "2026-12-08"
    assert tools.workdays_later(datetime(2026, 12, 5, 12, 0, tzinfo=TZ), 1).date().isoformat() == "2026-12-07"


# ---------------------------------------------------------------- reading

class Server:
    """An IMAP server in memory: folders of (uid, raw message)."""

    def __init__(self):
        self.folders = {"INBOX": [], "Sent Messages": []}
        self.validity = {"INBOX": 7, "Sent Messages": 9}

    def put(self, folder, data):
        uid = (self.folders[folder][-1][0] if self.folders[folder] else 0) + 1
        self.folders[folder].append((uid, data))
        return uid


@pytest.fixture
def server(monkeypatch):
    srv = Server()
    monkeypatch.setattr(client, "imap_connect", lambda account: srv)
    monkeypatch.setattr(client, "imap_close", lambda conn: None)
    monkeypatch.setattr(client, "sent_folder", lambda conn: "Sent Messages")
    monkeypatch.setattr(client, "folder_state", lambda conn, folder: (
        srv.validity[folder], (srv.folders[folder][-1][0] if srv.folders[folder] else 0) + 1))
    monkeypatch.setattr(client, "new_messages", lambda conn, folder, after: iter(
        [(uid, data) for uid, data in srv.folders[folder] if uid > after]))
    monkeypatch.setattr(client, "fetch_by_message_id", lambda conn, folder, mid, recent=30: [
        data for _, data in srv.folders[folder] if message.parse(data).message_id == mid])
    return srv


def sync(store, mailbox):
    return MailSync(store, lambda: mailbox.account, core.setting, inbox, lambda: "2026-12-03T10:00:00+08:00")


@pytest.mark.parametrize("error", [TimeoutError("lost reply"), smtplib.SMTPServerDisconnected("lost connection")])
def test_lost_smtp_confirmation_waits_for_the_sent_copy(store, company, mailbox, server, monkeypatch, error):
    class LostConfirmation:
        def send_message(self, msg, from_addr, to_addrs):
            mailbox.sent.append((msg, to_addrs))
            raise error

        def quit(self):
            pass

    sync(store, mailbox).run_once()
    monkeypatch.setattr(client, "_smtp", lambda account: LostConfirmation())
    monkeypatch.setattr(client, "send", smtp_send)
    monkeypatch.setattr(core, "now", lambda: SATURDAY)
    letter = dict(company="acme-ltd", subject="合作", body=LETTER, kind="first")
    draft = call("email_send", **letter)["draft"]
    monkeypatch.setattr(core, "now", lambda: MONDAY)
    result = call("email_send", company="acme-ltd", draft=draft["id"])
    assert "不要重发" in result["error"] and result["status"] == "sending"
    assert store.agenda_list(company_id=company["id"]) == []
    assert store.draft_get(draft["id"])["email_id"] == result["email_id"]
    assert "error" in call("email_send", company="acme-ltd", draft=draft["id"])
    assert "error" in call("email_send", **letter)
    assert "error" in call("email_send", company="acme-ltd", subject="Re", body=LETTER, kind="follow_up")
    [(msg, recipients)] = mailbox.sent
    server.put("Sent Messages", raw(mailbox.account.address, "other@acme.example", "Other", "Hi",
                                    message_id=msg["Message-ID"]))
    sync(store, mailbox).run_once()
    assert store.get_email(result["email_id"])["status"] == "sending"
    server.put("Sent Messages", msg.as_bytes())
    assert sync(store, mailbox).run_once()["owner"] == 0
    [sent] = store.thread(company["id"])
    assert sent["status"] == "sent" and sent["error"] is None
    assert store.draft_get(draft["id"])["status"] == "sent"
    assert store.get_company(company["id"])["stage"] == "emailed"
    assert [item["kind"] for item in store.agenda_list(company_id=company["id"])] == ["follow_up"]
    assert "已经发出" in call("email_send", company="acme-ltd", draft=draft["id"])["error"]
    assert len(mailbox.sent) == 1


def test_timeout_before_smtp_login_allows_a_retry(store, company, mailbox, monkeypatch):
    def offline(account):
        raise TimeoutError("not connected")

    monkeypatch.setattr(core, "now", lambda: SATURDAY)
    draft = call("email_send", company="acme-ltd", kind="first", subject="合作", body=LETTER)["draft"]
    monkeypatch.setattr(core, "now", lambda: MONDAY)
    with monkeypatch.context() as smtp:
        smtp.setattr(client, "_smtp", offline)
        smtp.setattr(client, "send", smtp_send)
        assert "error" in call("email_send", company="acme-ltd", draft=draft["id"])
    assert not mailbox.sent and store.draft_get(draft["id"])["status"] == "waiting"
    assert store.draft_get(draft["id"])["email_id"] is None
    assert call("email_send", company="acme-ltd", draft=draft["id"])["sent"]
    assert len(mailbox.sent) == 1


def test_the_first_look_starts_from_now_and_replies_after_that_are_read(store, company, mailbox, server):
    first = call("email_send", company="acme-ltd", subject="合作", body="您好", kind="first")
    ours = store.get_email(first["email_id"])["message_id"]
    server.put("INBOX", raw("old@acme.example", "owner@shop.example", "舊信", "之前的信"))
    assert sync(store, mailbox).run_once() == {"replies": 0, "bounces": 0, "owner": 0}

    server.put("INBOX", raw("friend@family.example", "owner@shop.example", "晚飯", "今晚吃什麼"))   # not hers
    server.put("INBOX", raw("owner@shop.example", "owner@shop.example", "Dealora 測試", "test"))  # the owner's own
    server.put("INBOX", raw("Mary <mary@acme.example>", "owner@shop.example", "Re: 合作", "多少錢？\n\n> 您好",
                            In_Reply_To=ours, message_id="<r1@acme.example>"))
    counts = sync(store, mailbox).run_once()
    assert counts["replies"] == 1
    [reply] = [m for m in store.thread(company["id"]) if m["direction"] == "in"]
    assert (reply["from_name"], reply["message_id"], reply["in_reply_to"]) == ("Mary", "<r1@acme.example>", first["email_id"])
    [event] = store.inbox_list()
    assert event["kind"] == "reply" and "多少錢？" in event["body"] and "> 您好" not in event["body"]
    assert store.get_company(company["id"])["stage"] == "replied"
    assert sync(store, mailbox).run_once()["replies"] == 0                 # read once only


def test_a_colleague_at_the_same_company_counts_but_a_free_mailbox_does_not(store, company, mailbox, server):
    call("email_send", company="acme-ltd", subject="合作", body="您好", kind="first")
    sync(store, mailbox).run_once()
    server.put("INBOX", raw("ceo@acme.example", "owner@shop.example", "About your email", "Call me"))
    server.put("INBOX", raw("someone@gmail.com", "owner@shop.example", "Hi", "spam"))
    assert sync(store, mailbox).run_once()["replies"] == 1
    assert [m["from_addr"] for m in store.thread(company["id"]) if m["direction"] == "in"] == ["ceo@acme.example"]


def test_an_automatic_reply_keeps_the_follow_up(store, company, mailbox, server):
    call("email_send", company="acme-ltd", subject="合作", body="您好", kind="first")
    sync(store, mailbox).run_once()
    server.put("INBOX", raw("buyer@acme.example", "owner@shop.example", "Automatic reply: 合作", "Away until Monday"))
    sync(store, mailbox).run_once()
    assert store.inbox_list()[0]["title"] == "Acme Ltd 自动回复"
    assert len([a for a in store.agenda_list(company_id=company["id"]) if a["kind"] == "follow_up"]) == 1
    assert store.get_company(company["id"])["stage"] == "emailed"


def test_a_bounce_sends_the_company_back_to_finding_a_contact(store, company, mailbox, server):
    first = call("email_send", company="acme-ltd", subject="合作", body="您好", kind="first")
    ours = store.get_email(first["email_id"])["message_id"]
    sync(store, mailbox).run_once()
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = "MAILER-DAEMON@mx.example", "owner@shop.example", "Delivery Status Notification (Failure)"
    msg["X-Failed-Recipients"], msg["References"] = "buyer@acme.example", ours
    msg.set_content("Address not found: buyer@acme.example")
    server.put("INBOX", msg.as_bytes())
    assert sync(store, mailbox).run_once()["bounces"] == 1
    assert store.get_email(first["email_id"])["status"] == "bounced"
    saved = store.get_company(company["id"])
    assert saved["stage"] == "needs_contact" and saved["contact_email"] == "" and saved["contact_attempts"] == 1
    assert [e["kind"] for e in store.inbox_list()] == ["bounce"]
    assert not [a for a in store.agenda_list(company_id=company["id"]) if a["kind"] == "follow_up"]
    store.update_company(company["id"], contact_email="mary@acme.example")
    assert call("email_send", company="acme-ltd", subject="合作", body="您好", kind="first")["sent"]   # a new address may be tried


def test_what_the_owner_writes_himself_is_recorded_and_she_is_told(store, company, mailbox, server):
    first = call("email_send", company="acme-ltd", subject="合作", body="您好", kind="first")
    sync(store, mailbox).run_once()
    server.put("INBOX", raw("buyer@acme.example", "owner@shop.example", "Re: 合作", "多少錢？",
                            In_Reply_To=store.get_email(first["email_id"])["message_id"], message_id="<r1@acme.example>"))
    server.put("Sent Messages", raw("owner@shop.example", "buyer@acme.example", "Re: 合作", "我打給你",
                                    In_Reply_To="<r1@acme.example>", message_id="<own1@shop.example>"))
    counts = sync(store, mailbox).run_once()
    assert counts == {"replies": 1, "bounces": 0, "owner": 1}
    owner = store.email_by_message_id("<own1@shop.example>")
    assert (owner["sent_by"], owner["kind"], owner["direction"]) == ("owner", "reply", "out")
    assert {e["kind"] for e in store.inbox_list()} == {"reply", "owner_mail"}
    answer = call("email_send", company="acme-ltd", subject="Re: 合作", body="報價如下", kind="reply")
    assert "老板亲自回的" in answer["error"]                              # she does not answer twice
    server.put("Sent Messages", raw("owner@shop.example", "buyer@acme.example", "Re: 合作", "她發的",
                                    message_id=store.get_email(first["email_id"])["message_id"]))
    assert sync(store, mailbox).run_once()["owner"] == 0                   # her own mail is not the owner's


def test_who_wrote_it_is_shown_only_on_mail_that_went_out(store, company, mailbox, server):
    first = call("email_send", company="acme-ltd", subject="合作", body="您好", kind="first")
    sync(store, mailbox).run_once()
    server.put("INBOX", raw("buyer@acme.example", "owner@shop.example", "Re: 合作", "多少錢？",
                            In_Reply_To=store.get_email(first["email_id"])["message_id"], message_id="<r1@acme.example>"))
    server.put("Sent Messages", raw("owner@shop.example", "buyer@acme.example", "Re: 合作", "我打給你",
                                    In_Reply_To="<r1@acme.example>", message_id="<own1@shop.example>"))
    sync(store, mailbox).run_once()
    thread = call("email_thread", company="acme-ltd")["emails"]
    assert [(e["direction"], e.get("sent_by")) for e in thread] == [("out", "dora"), ("in", None), ("out", "owner")]


def test_a_renumbered_folder_starts_again_from_now(store, company, mailbox, server):
    sync(store, mailbox).run_once()
    server.put("INBOX", raw("buyer@acme.example", "owner@shop.example", "Re", "x"))
    server.validity["INBOX"] = 8
    assert sync(store, mailbox).run_once()["replies"] == 0
    assert json.loads(store.meta_get("mail.seen.owner@shop.example.INBOX")) == {"validity": 8, "last": 1}


def test_a_message_that_cannot_be_read_now_is_read_again_on_the_next_pass(store, company, mailbox, server,
                                                                          monkeypatch):
    ours = store.get_email(call("email_send", company="acme-ltd", subject="合作", body="您好",
                                kind="first")["email_id"])["message_id"]
    sync(store, mailbox).run_once()                                        # the first look
    server.put("INBOX", raw("mary@acme.example", "owner@shop.example", "Re: 合作", "多少錢？", In_Reply_To=ours))
    server.put("INBOX", raw("tom@acme.example", "owner@shop.example", "Re: 合作", "我也想知道", In_Reply_To=ours))
    receive, busy = store.receive_email, [True]

    def receive_once_busy(*args, **kwargs):
        if busy.pop() if busy else False:
            raise RuntimeError("database is locked")
        return receive(*args, **kwargs)

    monkeypatch.setattr(store, "receive_email", receive_once_busy)
    assert sync(store, mailbox).run_once()["replies"] == 0                 # stopped at the first; none lost
    assert json.loads(store.meta_get("mail.seen.owner@shop.example.INBOX"))["tries"] == 1
    assert sync(store, mailbox).run_once()["replies"] == 2
    assert [e["kind"] for e in store.inbox_list()] == ["reply", "reply"]

    # A message the server will not hand over is asked for again too.
    uid = server.put("INBOX", None)
    assert sync(store, mailbox).run_once()["replies"] == 0
    server.folders["INBOX"][-1] = (uid, raw("ann@acme.example", "owner@shop.example", "Re: 合作", "好", In_Reply_To=ours))
    assert sync(store, mailbox).run_once()["replies"] == 1


def test_a_message_that_never_reads_is_passed_over_after_five_tries(store, company, mailbox, server, monkeypatch):
    ours = store.get_email(call("email_send", company="acme-ltd", subject="合作", body="您好",
                                kind="first")["email_id"])["message_id"]
    sync(store, mailbox).run_once()
    server.put("INBOX", b"broken")
    server.put("INBOX", raw("mary@acme.example", "owner@shop.example", "Re: 合作", "多少錢？", In_Reply_To=ours))
    parse = message.parse
    monkeypatch.setattr(message, "parse", lambda data: parse(data) if data != b"broken" else 1 / 0)
    for _ in range(4):
        assert sync(store, mailbox).run_once()["replies"] == 0
    assert sync(store, mailbox).run_once()["replies"] == 1                 # the fifth try passes it over


def test_a_reply_recorded_by_a_pass_that_stopped_still_reaches_her(store, company, mailbox, server, monkeypatch):
    ours = store.get_email(call("email_send", company="acme-ltd", subject="合作", body="您好",
                                kind="first")["email_id"])["message_id"]
    sync(store, mailbox).run_once()
    server.put("INBOX", raw("mary@acme.example", "owner@shop.example", "Re: 合作", "多少錢？", In_Reply_To=ours))
    arrived = inbox.reply_arrived
    monkeypatch.setattr(inbox, "reply_arrived", lambda *a, **k: 1 / 0)
    assert sync(store, mailbox).run_once()["replies"] == 0                 # recorded, but she was not told
    assert store.inbox_list() == []
    monkeypatch.setattr(inbox, "reply_arrived", arrived)
    assert sync(store, mailbox).run_once()["replies"] == 1
    [event] = store.inbox_list()
    assert event["kind"] == "reply" and "多少錢？" in event["body"]
    assert sync(store, mailbox).run_once()["replies"] == 0                 # once only


def test_an_owner_email_recorded_by_a_pass_that_stopped_still_reaches_her(store, company, mailbox, server,
                                                                          monkeypatch):
    ours = store.get_email(call("email_send", company="acme-ltd", subject="合作", body="您好",
                                kind="first")["email_id"])["message_id"]
    sync(store, mailbox).run_once()
    server.put("Sent Messages", raw("owner@shop.example", "buyer@acme.example", "Re: 合作", "我打給你",
                                    In_Reply_To=ours, message_id="<own-lost@shop.example>"))
    server.put("Sent Messages", raw("owner@shop.example", "buyer@acme.example", "合作", "她發的",
                                    message_id=ours))
    owner_mail = inbox.owner_mail
    monkeypatch.setattr(inbox, "owner_mail", lambda *a, **k: 1 / 0)
    assert sync(store, mailbox).run_once()["owner"] == 0                   # recorded, but she was not told
    assert store.inbox_list() == []
    monkeypatch.setattr(inbox, "owner_mail", owner_mail)
    assert sync(store, mailbox).run_once()["owner"] == 1
    [event] = store.inbox_list()
    assert event["kind"] == "owner_mail" and "我打給你" in event["body"]
    assert sync(store, mailbox).run_once()["owner"] == 0                   # once only


def test_a_stale_sending_email_found_in_sent_is_confirmed_and_schedules_follow_up(store, company, mailbox, server):
    # A copy already sitting in Sent from before the reader's UID cursor (e.g. after a crash/restart).
    mid = "<crashed-found@shop.example>"
    server.put("Sent Messages", raw(mailbox.account.address, "other@acme.example", "Other", "Wrong recipient",
                                    message_id=mid))
    server.put("Sent Messages", raw(mailbox.account.address, "buyer@acme.example", "合作", "您好",
                                    message_id=mid))
    # First pass advances the Sent cursor past those older UIDs.
    assert sync(store, mailbox).run_once() == {"replies": 0, "bounces": 0, "owner": 0}
    email = store.send_email(company["id"], "buyer@acme.example", "合作", "您好",
                             from_addr=mailbox.account.address, kind="first", status="sending", message_id=mid)
    with store.connect() as db:
        db.execute("UPDATE emails SET created_at = ? WHERE id = ?", ("2026-12-03T09:50:00+08:00", email["id"]))
    assert sync(store, mailbox).run_once() == {"replies": 0, "bounces": 0, "owner": 0}
    saved = store.get_email(email["id"])
    assert saved["status"] == "sent" and saved["error"] is None
    assert [item["kind"] for item in store.agenda_list(company_id=company["id"])] == ["follow_up"]
    assert store.inbox_list() == [] and store.report_list() == []


def test_a_stale_sending_email_missing_from_sent_stays_guarded_and_alerts_once(store, company, mailbox, server):
    sync(store, mailbox).run_once()
    mid = "<crashed-missing@shop.example>"
    email = store.send_email(company["id"], "buyer@acme.example", "合作", "您好",
                             from_addr=mailbox.account.address, kind="first", status="sending", message_id=mid)
    # Still fresh (< 5 minutes): left alone while SMTP may still be running.
    with store.connect() as db:
        db.execute("UPDATE emails SET created_at = ? WHERE id = ?", ("2026-12-03T09:58:00+08:00", email["id"]))
    sync(store, mailbox).run_once()
    assert store.inbox_list() == [] and store.report_list() == []

    # Older than 5 minutes and not in Sent (even with a colliding Message-ID to another recipient):
    # keep the duplicate guard, alert Dora and the owner once.
    server.put("Sent Messages", raw(mailbox.account.address, "other@acme.example", "Other", "Wrong recipient",
                                    message_id=mid))
    with store.connect() as db:
        db.execute("UPDATE emails SET created_at = ? WHERE id = ?", ("2026-12-03T09:50:00+08:00", email["id"]))
    sync(store, mailbox).run_once()
    saved = store.get_email(email["id"])
    assert saved["status"] == "sending" and saved["error"]
    assert "error" in call("email_send", company="acme-ltd", subject="合作", body="您好", kind="first")
    assert "error" in call("email_send", company="acme-ltd", subject="Re: 合作", body="跟进", kind="follow_up")
    [event] = store.inbox_list()
    assert event["kind"] == "mail_uncertain" and "不要重发" in event["body"]
    [report] = store.report_list()
    assert report["kind"] == "notice" and "Acme Ltd" in report["title"]

    # Repeated passes do not alert a second time.
    sync(store, mailbox).run_once()
    assert len(store.inbox_list()) == 1 and len(store.report_list()) == 1

    # If the Sent copy later appears, it still confirms and schedules the follow-up.
    server.put("Sent Messages", raw(mailbox.account.address, "buyer@acme.example", "合作", "您好",
                                    message_id=mid))
    sync(store, mailbox).run_once()
    assert store.get_email(email["id"])["status"] == "sent"
    assert [item["kind"] for item in store.agenda_list(company_id=company["id"])] == ["follow_up"]
