"""Reading the owner's mailbox: replies to her emails become inbox events; bounces send a company
back to "find a contact"; what the owner writes to a prospect from their own mail program is
recorded, so she does not answer twice.

Only mail that belongs to her work is touched, and nothing is marked read: a message counts when
it answers one of her emails (by its threading headers), comes from a company's contact or from
a colleague at a company she has written to. Everything else in the box is left alone.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Any, Callable

from . import client, message, providers
from .client import Account, MailError

logger = logging.getLogger(__name__)

INBOX = "INBOX"
ATTEMPTS = 5          # passes a message that cannot be read is tried in before it is passed over
STALE_SENDING_MINUTES = 5


class MailSync:
    def __init__(self, store: Any, account: Callable[[], Account | None], setting: Callable[[str], Any],
                 events: Any, now: Callable[[], str]):
        self.store, self.account, self.setting, self.events, self.now = store, account, setting, events, now

    # ---------- one pass ----------

    def run_once(self) -> dict[str, int]:
        """Read what is new in the inbox and in the sent folder. MailError goes to the caller."""
        account = self.account()
        if account is None:
            return {}
        counts = {"replies": 0, "bounces": 0, "owner": 0}
        conn = client.imap_connect(account)
        try:
            self._folder(conn, account, INBOX, lambda raw: self._inbound(account, raw, counts))
            sent = str(self.setting("mail_sent_folder") or "") or client.sent_folder(conn)
            if sent:
                self._folder(conn, account, sent, lambda raw: self._sent_by_owner(account, raw, counts))
            self._reconcile_sending(conn, account, sent)
        except MailError:
            raise
        except Exception as exc:
            raise client._wrap("imap", exc) from None
        finally:
            client.imap_close(conn)
        self.store.meta_set("mail_checked_at", self.now())
        return counts

    def _folder(self, conn: Any, account: Account, folder: str, handle: Callable[[bytes], None]) -> None:
        key = f"mail.seen.{account.address.lower()}.{folder}"       # another mailbox starts afresh
        state = json.loads(self.store.meta_get(key) or "{}")
        validity, uidnext = client.folder_state(conn, folder)
        if not state or state.get("validity") != validity:
            # The first look at this folder, or the server renumbered it: start from what is there now.
            self.store.meta_set(key, json.dumps({"validity": validity, "last": max(0, uidnext - 1)}))
            if state:
                logger.warning("dealora: mail folder %s was renumbered; reading from now on", folder)
            return
        last = int(state.get("last") or 0)
        for uid, raw in client.new_messages(conn, folder, last):
            try:
                if raw is None:
                    raise MailError("server", f"the server did not hand over message {uid}", "imap")
                handle(raw)
            except Exception:
                tries = int(state.get("tries") or 0) + 1 if state.get("failing") == uid else 1
                if tries < ATTEMPTS:
                    # Read it again on the next pass (a server's hiccup, a busy database): a reply passed
                    # over is lost for good. The messages after it wait their turn.
                    logger.warning("dealora: could not process message %s in %s (attempt %d of %d)",
                                   uid, folder, tries, ATTEMPTS, exc_info=True)
                    self.store.meta_set(key, json.dumps({"validity": validity, "last": last,
                                                         "failing": uid, "tries": tries}))
                    return
                # One message that can never be read must not hold up the ones after it.
                logger.error("dealora: passed over message %s in %s after %d attempts", uid, folder, tries,
                             exc_info=True)
            last, state = uid, {}
            self.store.meta_set(key, json.dumps({"validity": validity, "last": uid}))

    # ---------- the inbox ----------

    def _match(self, incoming: message.Incoming, addresses: list[str]) -> tuple[dict | None, dict | None]:
        """(company, the email of ours it answers) by threading headers, then by address, then by
        the sender's company domain."""
        for message_id in incoming.thread_ids():
            known = self.store.email_by_message_id(message_id)
            if known:
                return self.store.get_company(known["company_id"]), known
        for address in addresses:
            company = self.store.company_by_address(address)
            if company:
                return company, self.store.last_email(company["id"], "out")
        for address in addresses:
            domain = address.rsplit("@", 1)[-1]
            if domain and domain not in providers.FREE_DOMAINS:
                company = self.store.company_by_domain(domain)
                if company:
                    return company, self.store.last_email(company["id"], "out")
        return None, None

    def _inbound(self, account: Account, raw: bytes, counts: dict[str, int]) -> None:
        incoming = message.parse(raw)
        own = account.address.lower()
        if incoming.from_addr == own:
            return                          # a copy of the owner's own mail, or the setup test
        known = self.store.email_by_message_id(incoming.message_id) if incoming.message_id else None
        if known:
            if known["direction"] == "in" and not self.store.inbox_by_dedupe_key(f"reply:{known['id']}"):
                # Recorded by a pass that stopped before telling her: tell her now.
                self.events.reply_arrived(self.store, known["id"], auto=incoming.auto_reply)
                counts["replies"] += 1
            return                          # already recorded
        if incoming.bounce:
            if self._bounce(account, incoming):
                counts["bounces"] += 1
            return
        company, answered = self._match(incoming, [a for a in (incoming.from_addr, incoming.reply_to) if a])
        if not company:
            return
        if answered and answered["direction"] == "in":
            answered = self.store.last_email(company["id"], "out") or answered
        email = self.store.receive_email(
            company["id"], from_addr=incoming.from_addr, to_addr=", ".join(incoming.to) or own,
            subject=incoming.subject, body=incoming.text, in_reply_to=answered["id"] if answered else None,
            message_id=incoming.message_id or None, refs=incoming.references or None, cc=incoming.cc or None,
            from_name=incoming.from_name or None, reply_to=incoming.reply_to or None, headers=incoming.headers,
            attachments=incoming.attachments or None)
        self.events.reply_arrived(self.store, email["id"], auto=incoming.auto_reply)
        counts["replies"] += 1

    def _bounce(self, account: Account, incoming: message.Incoming) -> bool:
        """A message of hers came back undelivered: that address does not work."""
        bounced: dict | None = None
        for message_id in incoming.thread_ids():
            known = self.store.email_by_message_id(message_id)
            if known and known["direction"] == "out":
                bounced = known
                break
        failed = [a for a in incoming.failed_recipients if a != account.address.lower()]
        if bounced is None:
            for address in failed:
                company = self.store.company_by_address(address)
                last = self.store.last_email(company["id"], "out") if company else None
                if last and last["to_addr"].strip().lower() == address:
                    bounced = last
                    break
        if bounced is None:
            return False
        address = bounced["to_addr"].strip().lower()
        if failed and address not in failed:
            address = failed[0]
        reason = message.new_text(incoming.text).splitlines()
        reason_text = next((line.strip() for line in reason if line.strip()), incoming.subject)[:300]
        self.store.email_set_status(bounced["id"], "bounced", error=reason_text)
        company = self.store.get_company(bounced["company_id"])
        self.store.receive_email(
            company["id"], from_addr=incoming.from_addr or "mailer-daemon", to_addr=account.address,
            subject=incoming.subject, body=incoming.text, in_reply_to=bounced["id"], kind="bounce",
            status="handled", message_id=incoming.message_id or None, headers=incoming.headers)
        self.events.bounced(self.store, company, bounced, address, reason_text)
        return True

    # ---------- the sent folder ----------

    def _sent_by_owner(self, account: Account, raw: bytes, counts: dict[str, int]) -> None:
        incoming = message.parse(raw)
        if not incoming.message_id:
            return
        known = self.store.email_by_message_id(incoming.message_id)
        if known:
            if (known["direction"] == "out" and known["status"] == "sending"
                    and known["from_addr"].lower() == incoming.from_addr == account.address.lower()
                    and known["to_addr"].lower() in incoming.to):
                if self.store.confirm_sent_copy(known["id"]):
                    self.events.sent_confirmed(self.store, known)
            elif (known["direction"] == "out" and known.get("sent_by") == "owner"
                    and not self.store.inbox_by_dedupe_key(f"owner_mail:{known['id']}")):
                company = self.store.get_company(known["company_id"])
                if company:
                    # Recorded by a pass that stopped before telling her: tell her now.
                    self.events.owner_mail(self.store, company, known)
                    counts["owner"] += 1
            return                          # hers (recorded when she sent it), or already noted
        recipients = [a for a in incoming.to + incoming.cc if a and a != account.address.lower()]
        if not recipients:
            return
        company, answered = self._match(incoming, recipients)
        if not company:
            return
        inbound = self.store.last_email(company["id"], "in")
        has_out = self.store.last_email(company["id"], "out") is not None
        kind = "reply" if inbound else ("follow_up" if has_out else "first")
        to = next((a for a in recipients if self.store.company_by_address(a)), recipients[0])
        email = self.store.send_email(
            company["id"], to, incoming.subject, incoming.text, from_addr=account.address,
            kind=kind, in_reply_to=inbound["id"] if inbound else None, status="sent",
            message_id=incoming.message_id, refs=incoming.references or None,
            from_name=incoming.from_name or None, sent_by="owner", check_duplicates=False)
        self.events.owner_mail(self.store, company, email)
        counts["owner"] += 1

    def _reconcile_sending(self, conn: Any, account: Account, sent: str | None) -> None:
        """Emails still 'sending' after a few minutes (e.g. process died mid-SMTP): confirm from
        Sent by Message-ID if present; otherwise keep the duplicate guard and alert her and the
        owner once."""
        cutoff = (datetime.fromisoformat(self.now()) - timedelta(minutes=STALE_SENDING_MINUTES)).isoformat(
            timespec="seconds")
        own = account.address.lower()
        for email in self.store.stale_sending_emails(cutoff):
            if self.store.inbox_by_dedupe_key(f"mail_uncertain:{email['id']}"):
                continue
            confirmed = False
            if sent and email.get("message_id"):
                for raw in client.fetch_by_message_id(conn, sent, email["message_id"]):
                    incoming = message.parse(raw)
                    if (incoming.from_addr == own
                            and email["to_addr"].strip().lower() in incoming.to):
                        if self.store.confirm_sent_copy(email["id"], force=True):
                            self.events.sent_confirmed(self.store, email)
                        confirmed = True
                        break
            if confirmed:
                continue
            if not email.get("error"):
                self.store.email_set_status(
                    email["id"], "sending",
                    error="delivery uncertain: cut off before confirmation and not found in Sent")
            company = self.store.get_company(email["company_id"])
            if company:
                self.events.mail_uncertain(self.store, company, email)
