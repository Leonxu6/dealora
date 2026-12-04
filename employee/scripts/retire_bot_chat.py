#!/usr/bin/env python3
"""One-off: retire a profile's Bot Chat so the employee starts in a fresh one, and keep the old
one under a name you can find.

Hermes freezes the employee's instructions into a conversation when it is created, and it refuses
to rename a bot's Bot Chat (`hermes sessions rename` says the name is its identity). What it does
support is a per-chat archive: an archived Bot Chat gives up the name, and the next delivery or
click on the bot opens a new one. This does that archive through Hermes's own session store (the
call the desktop app's Archive makes), then names the old conversation. Its messages are all kept;
it is listed under Archived.

Run it with Hermes's interpreter, while the gateway is not running, from outside the repo:

    cd /tmp && "$(sed -n 2p ~/.hermes/hermes-agent/.hermes/bin/hermes | cut -d' ' -f2)" -I \\
        ~/sales/employee/scripts/retire_bot_chat.py dora "Bot Chat（旧架构）"            # look only
        ... retire_bot_chat.py dora "Bot Chat（旧架构）" --apply                         # do it

The first argument must be the name of a profile under ~/.hermes/profiles. Do not point it at a
copy somewhere else: Hermes then takes that folder for a new installation and starts installing
itself into it. To rehearse, copy state.db into a scratch profile folder with a gateway.parked file.
"""
import os, sys
from pathlib import Path

profile, new_title, apply = sys.argv[1], sys.argv[2], "--apply" in sys.argv
home = Path.home() / ".hermes" / "profiles" / profile
if "/" in profile or not home.is_dir():
    raise SystemExit(f"not a profile under ~/.hermes/profiles: {profile}")
os.environ["HERMES_HOME"] = str(home)
sys.path.insert(0, str(Path.home() / ".hermes" / "hermes-agent"))
import hermes_bootstrap  # noqa: F401  (puts Hermes's installed packages on the path)
from persistence_assembly import open_persistence, profile_scope

store = open_persistence(profile_scope(home=home), eager=True)
row = store.sessions.get_by_title("Bot Chat")
if row is None:
    print("no live Bot Chat in this profile: nothing to retire")
    raise SystemExit(0)
sid = row.session_id
print("live Bot Chat:", sid, "| messages:", row.message_count, "| archived:", row.archived, "| hidden:", getattr(row, "hidden", "?"))
if not apply:
    print("dry run: pass --apply to archive it and name it", new_title)
    raise SystemExit(0)
change = store.sessions.set_archived(sid, True)
print("archived:", change)
print("renamed:", store.sessions.set_title(sid, new_title))
after = store.sessions.get(sid)
print("old chat now -> title:", after.title, "| archived:", after.archived, "| hidden:", getattr(after, "hidden", "?"), "| messages:", after.message_count)
print("live Bot Chat now:", store.sessions.get_by_title("Bot Chat"))
