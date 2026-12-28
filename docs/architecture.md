# Architecture

This is the engineer's view of Dealora, one level below the README's [How it works](../README.md#how-it-works) and
[Engineering highlights](../README.md#engineering-highlights). It states what the code does, with the numbers the
code uses. Links point at the files; paths are relative to this folder.

## 1. Overview and layers

| Layer | Code | What it is |
|---|---|---|
| Agent runtime | installed in `~/.dealora/hermes` | Hermes Agent v0.23.5 (MIT), unmodified, at the commit in [`workbench/HERMES_REF`](../workbench/HERMES_REF). It owns the agent loop, model calls, tools, sessions, sub-agents, command approvals, the Telegram and WhatsApp adapters and the gateway process. |
| Plugin | [`plugin/dealora/`](../plugin/dealora) | 20 tools, 9 hooks, 2 middlewares, 23 RPC methods, a Telegram button handler and a scheduler thread, registered in [`__init__.py`](../plugin/dealora/__init__.py). Business and operations state live in one SQLite file. |
| Employee | [`employee/`](../employee) | Her job description, nine skills and company notes, rendered from a company profile by [`onboard.py`](../employee/onboard.py). [`setup.sh`](../employee/setup.sh) and its wizard configure the runtime profile she lives in; the binders connect her model, the mailbox and the phone. |
| Mailbox and phone | [`plugin/dealora/mail/`](../plugin/dealora/mail), [`mailer.py`](../plugin/dealora/mailer.py), [`phone.py`](../plugin/dealora/phone.py), [`notifier.py`](../plugin/dealora/notifier.py) | The owner's own mailbox, which she sends from over SMTP and reads over IMAP; the boss's Telegram or WhatsApp, received by the runtime's adapters and taken over by the plugin (section 12). |
| Workbench | [`workbench/`](../workbench) | The boss's web app: an overlay and one patch over the desktop app in the runtime's repository, built at the same commit. |

```mermaid
flowchart LR
    boss(["Boss<br/>browser"])
    phone(["Boss's phone<br/>Telegram or WhatsApp"])
    subgraph gw["Gateway process: the agent runtime"]
        direction TB
        web["Web app and WebSocket<br/>port 9120"]
        msg["Telegram and WhatsApp<br/>adapters"]
        main["Main session<br/>Dora's one conversation"]
        subs["Sub-agents"]
        subgraph plug["dealora plugin"]
            hooks["9 hooks, 2 middlewares<br/>Job Governor, guards, Purpose Channel"]
            sched["Scheduler thread<br/>tick every 10 s"]
            tools["20 business tools"]
            mail["Mail reader and sender"]
            notify["Notifier"]
            rpc["23 RPC methods"]
        end
    end
    db[("dealora.db<br/>business and operations")]
    state[("state.db<br/>sessions and admissions")]
    box(["Owner's mailbox<br/>IMAP and SMTP"])
    llm(["Model provider"])
    boss <--> web
    phone -->|the boss's messages| msg -->|pre_gateway_dispatch| hooks
    web -->|conversation| main
    web -->|plugin.dealora.*| rpc
    sched -->|one event with a delivery id| main
    sched -.->|admissions, usage| state
    sched -->|a read every 90 s| mail
    main -->|delegate_task| hooks -->|allowed hand-off| subs
    main & subs --> tools
    tools -->|email_send| mail
    mail <--> box
    tools & hooks --> notify
    notify -->|reports, decisions, her answers| phone
    tools & rpc & sched & mail <--> db
    main & subs -.-> llm
```

**One scheduler.** The runtime loads the plugin in other commands too (`chat`, `cron`, `gateway status`). The
scheduler thread starts only under `gateway run`, holding an exclusive `flock` on `plugin-data/dealora/scheduler.lock`
([`scheduler.start`](../plugin/dealora/scheduler.py)), and the mail reader runs from it, so one process reads the
mailbox. The middlewares need `register_middleware` and `purpose_field`; the Telegram button handler needs
`register_telegram_handler`.

**Hooks.** The runtime calls them; Dealora decides what happens there ([`hooks.py`](../plugin/dealora/hooks.py)):

| Hook | What Dealora does there |
|---|---|
| `pre_gateway_dispatch` | Takes over every Telegram and WhatsApp message once that app is connected through Dealora ([`phone.py`](../plugin/dealora/phone.py)): the boss's words become a `boss_message` event, a command is answered from the database, a number answering a decision on WhatsApp becomes the boss's words, a message from anyone else is dropped. The runtime is told to skip each one, also when the plugin fails on it. (A Telegram decision button reaches the plugin's own button handler instead.) |
| `pre_llm_call` | Main session: reloads the settings, classifies the turn (event, boss, helper result, other; a `boss_message` counts as the boss), marks its event running, records the turn, returns the status note (and the pause note while she is paused). A helper's first turn: returns its ground rules and skill. |
| `post_llm_call` | Keeps her final reply, for the boss's phone; finds the boss's interjections in the turn that just ran. |
| `pre_tool_call` | Blocks Dora-only tools in helpers, applies the guards, refuses new helpers while she is paused, runs the Job Governor on `delegate_task`. |
| `post_tool_call` | Records a hand-off's dispatch id, the companies a call touched, the cards to show. |
| `transform_llm_output` | Main session: replaces internal ids in her reply and appends cards. |
| `on_session_end` | Closes the turn, settles or retries its event, sends her reply back to the phone the boss wrote from, raises follow-up events, checks next steps. |
| `subagent_start`, `subagent_stop` | Link a helper's session to its work order; file the result. |

The 20 [tools](../plugin/dealora/tools.py) are `company_add/update/get/list`, `email_send/inbox/thread/mark_handled`,
`agenda_add/cancel/reschedule/list`, `decision_ask/resolve/list`, `report_to_boss`, `answer_later`,
`work_order_list/get` and `worklog_get`. Their schemas, the event texts, the job description and the skills are
written in Chinese for the model. What the boss reads follows the `language` setting: `zh-hant` (default), `zh`, `en`.

The runtime internals the plugin depends on are kept in [`hermes_bridge.py`](../plugin/dealora/hermes_bridge.py) (plus
`agent.secret_scope.load_env_file` in [`envfile.py`](../plugin/dealora/envfile.py), which falls back to a standard-library
reader):
the Bot Chat delivery functions; four tables of the runtime's `state.db`, opened read-only (`session_admissions`,
`sessions`, `messages`, and `session_model_usage` for spend); its time-zone function; the gateway's outbound send
function and its WhatsApp alias lookup, for the boss's WhatsApp; and the `sessions discard` command. They are
imported inside functions, so the plugin loads without the runtime.

## 2. Life of a buyer reply

```mermaid
sequenceDiagram
    autonumber
    participant Box as Owner's mailbox
    participant PL as dealora plugin
    participant DB as dealora.db
    participant GW as Runtime gateway
    participant Dora as Main session
    participant WB as Workbench
    PL->>Box: a read is due, so a thread of its own opens INBOX read-only over IMAP
    Box-->>PL: the messages above the last UID handled, fetched with BODY.PEEK
    PL->>DB: matched to a company by thread headers, address or domain, stored as unread
    PL->>DB: cancels open follow-ups, moves the stage to replied, queues a reply event
    PL->>DB: next scheduler tick, nothing in flight, takes the top pending event
    PL->>GW: delivers to the Bot Chat with the event's delivery id
    GW->>Dora: a new turn, after any turn already running
    GW->>PL: pre_llm_call marks the event running and adds the status note
    Dora->>PL: email_thread, email_send, email_mark_handled, agenda_add
    PL->>DB: her answer recorded as sending, in one write transaction
    PL->>Box: SMTP from the owner's address, then a copy in the sent folder
    PL->>DB: marked sent, a follow-up reminder set 3 working days on
    GW->>PL: transform_llm_output replaces ids and appends cards
    GW->>PL: on_session_end settles the event and checks next steps with no grace
    WB->>PL: board RPC, every 4 s
    PL-->>WB: the new emails, the stage, the cards
```

- **Reading.** Each tick calls [`mailer.kick`](../plugin/dealora/mailer.py), which starts a read in a thread of its
  own when `mail_poll_seconds` (90) have passed and none is running, so a slow server never holds up the tick.
  [`MailSync`](../plugin/dealora/mail/sync.py) reads INBOX, then the sent folder (the `mail_sent_folder` setting,
  else the folder flagged `\Sent`, else one with a known name). Folders are opened read-only and messages fetched
  with `BODY.PEEK[]`, so nothing is marked read in the owner's mail program. Per address and folder, `meta` keeps the
  folder's UIDVALIDITY and the last UID handled; the first look at a folder, or at one the server renumbered, only
  notes where it ends, so mail already there is never read. At most 50 messages per folder per pass, oldest first;
  the rest come next pass. A message that cannot be handled, or that the server will not hand over, stops the pass
  there, and the next pass starts from it; after five failed passes it is logged and passed over, so one message
  that can never be read does not hold up the rest.
- **Matching.** A message from the owner's own address, or with a Message-ID already recorded, is skipped (a reply
  recorded by a pass that stopped before raising its event gets the event then). Otherwise it is matched to a company
  by its `In-Reply-To`, then its `References` (nearest first), against the Message-IDs she sent; then by the
  sender's or `Reply-To` address; then by either one's domain, unless it is a free-mail domain. Addresses and domains
  match only companies she has written to, so the rest of the owner's mail is left alone. A match is stored with its
  CC, `Reply-To`, headers and attachment names; she sees the names, not the contents.
- **Automatic replies** (`Auto-Submitted` other than `no`, `X-Autoreply`, `X-Autorespond`, a `Precedence` of
  `auto_reply`, `bulk` or `junk`, or an out-of-office subject) still raise a `reply` event, but the follow-ups stay,
  the stage does not move, and she is told to record `auto_reply` and not to answer.
- **Bounces** (a delivery-status report, or mail from a mailer daemon or `postmaster` with a bounce subject) are
  matched to the email they return, by thread headers or the failed recipient. That email becomes `bounced`; the
  company's follow-ups are cancelled, its contact address is cleared if it was that one, and a company in `new`,
  `researched` or `emailed` goes back to `needs_contact`. A `bounce` event asks her to find another contact.
- **The owner's own mail.** A message in the sent folder with a Message-ID she did not record, to a company she has
  written to, is stored as sent by the owner. The company's follow-ups are cancelled, and an `owner_mail` event tells
  her the owner's email stands and not to write the same.
- **Failures.** A failed read is tried again after 120 s, then 300, 600 and 1,800 s. A refused password, a third
  failed read in a row, or a send that cannot reach the server is recorded as a mailbox problem: shown by
  `dealora status` and `dealora doctor`, and told to the boss once in a notice when it is a refused password, a
  connection, a timeout or TLS. A refused password stops all reading and sending until the mailbox is bound again,
  because providers lock a mailbox after repeated failed sign-ins. A read that works clears a reading problem, and a
  send that works a sending one.
- **Urgency.** A reply is urgent: it waits for a Dealora event already in flight, not for the conversation to be
  idle. While the boss has paused her, it waits.

## 3. Event Spine

The conversation is one runtime session, the Bot Chat, that lives for weeks and runs one turn at a time. Triggers
arrive concurrently, a crash can land between "handed over" and "recorded", and feeding an event twice can mean two
emails. [`inbox.py`](../plugin/dealora/inbox.py) defines the events; [`scheduler.py`](../plugin/dealora/scheduler.py)
feeds them.

Not every trigger is an event. The boss's messages in the workbench and helpers' results enter the conversation
through the runtime's own admission queue. The scheduler reads that queue: while it holds anything queued or running
for the main session (`main_busy`), routine events wait. The boss's messages from a phone are events: the plugin takes
them over before the runtime sees them (section 12).

| Kind | Priority | Class | Raised by | She is asked to |
|---|---|---|---|---|
| `steer_resume` | 0 | urgent, fed at the cap | turn end: the boss interjected in a turn opened by an event or a helper result, she answered, and the turn ended without another tool call | finish the interrupted work, or say it is done |
| `boss_message` | 1 | urgent, fed at the cap and while paused | `pre_gateway_dispatch`: the boss wrote on Telegram or WhatsApp, or answered a decision on WhatsApp; the Telegram button handler: a decision answered there | answer the boss; her last reply of the turn goes to that app, without the workbench's cards |
| `boss_followup` | 1 | urgent, fed at the cap and while paused | turn end: an open boss question without an event; boot: a workbench boss turn cut by a restart | answer the boss now |
| `onboarding` | 5 | urgent | defined, but no shipped code raises it; while one is open, due reminders are held | take stock |
| `reply` | 10 | urgent, fed at the cap | the mail reader: a message matched to a company, automatic replies included | handle it per `handle-reply`, record the intent, leave a next step; an automatic reply is recorded as `auto_reply` and not answered |
| `worker_problem` | 20 | routine | boot (jobs cut by a restart); sweep (running over 45 min; failed or lost and unseen 5 min after finishing) | check each job, re-dispatch or say why not |
| `bounce` | 25 | routine | the mail reader: one of her emails came back undelivered | find another contact per `find-contact`, or close the company |
| `decision_due` | 30 | routine | tick: a decision past its deadline | act on her stated default, close it, notify the boss |
| `owner_mail` | 35 | routine | the mail reader: the owner wrote to a company from their own mail program | take the owner's email as it stands, update the notes, leave a next step |
| `agenda_due` | 40 | routine | tick: due reminders, at most 5 per event | do, delegate, reschedule or cancel each |
| `missing_next_step` | 45 | routine | turn end and sweep: up to 8 companies without a next step | leave each a next step, or close it |
| `prospects_low` | 50 | routine | sweep: fewer than `low_water` (5) companies ready for a first email, no prospecting job running, none raised in 2 h | research or find companies |
| `daily_review` | 60 | routine, fed at the cap when idle | tick: the system's recurring review reminder is due (18:00 by default) | review the day, put tomorrow's top 3 to 5 on the agenda, report |
| `idle` | 90 | routine | tick: nothing queued or running for `idle_minutes` (60) since the last turn, idle event or start | find useful work, or answer 无事 ("nothing to do") |

Events with a dedupe key are stored once, ever (`INSERT OR IGNORE` on a unique column): `reply:<email>`,
`bounce:<email>`, `owner_mail:<email>`, `<app>:<chat>:<message id>` for the boss's phone messages (a decision answered
there has the message id `decision-<id>`), `agenda:<ids>@<due>`, `review:<day>`, `decision:<id>`, `resume:<turn>`,
`boss:<question>`, `onboarding`.

**Feeding** (`Engine.feed`, every tick):

1. If an event is `delivered` or `running`, stop: one Dealora event is in flight at a time.
2. If the boss has paused her, take the oldest pending `boss_message` or `boss_followup`, whatever the main session
   is doing.
3. Otherwise take the pending urgent event with the lowest priority number, oldest first. If there is none and the
   main session is not busy, take a routine one the same way.
4. Drop a `worker_problem` whose jobs have all reached her already.
5. A `boss_message` takes along the later pending `boss_message`s from the same chat: their words join its body
   (a blank line between messages), its payload counts them, and they are `cancelled` (their dedupe keys still
   hold). She reads what the boss sent in a row (a tapped option, then typed words that change it) before acting,
   and the boss gets one answer. Her text says how many messages it holds, and that when they disagree the last
   one counts and she asks when unsure; that note sits in the closing line, which the workbench strips from the
   boss's words.
6. Hand it to the runtime's Bot Chat delivery. Admitted: `delivered`. Runtime not ready (queue full, draining,
   session busy and similar): stay pending for the next tick. Refused or any other error: the attempt is used up.

**Delivery ids.** `sha256("<instance>:<event id>:<attempt>")[:32]`; the instance is a UUID kept in the database. The
runtime keeps a receipt per delivery id and does not run the same id twice. If the process dies after the runtime
admitted the turn but before the plugin recorded it, the event is still pending with the same attempt number, the
next tick computes the same id, and the runtime answers with the existing admission instead of a second turn. A retry
is a new attempt with a new id, and its text starts with a note: the last attempt did not finish; check what was
already done and do not repeat it.

**Reconciliation**, every tick, compares each in-flight event with its admission (`request_id` is `bot:` + the id).
An admission that completed settles the event. The attempt fails if the admission ended any other way, is not found
120 s after delivery (`LOST_DELIVERY_SECONDS`), or is still open after 90 min with no turn running (`STUCK_MINUTES`).
A failed attempt returns the event to pending; the third failure is final, and events that failed in the last 24 h
are listed in her status note. Settling is idempotent (the turn-end hook usually gets there first). It closes the
reminders an `agenda_due` or `daily_review` carried that she did not reschedule or cancel (a recurring one moves to its
next time), and marks a `boss_followup`'s question answered.

Timers: the tick (heartbeat, lost turns, starting a mail read, reconciliation, due reminders and decisions, idle
check, feeding) runs every 10 s; spend is read every 60 s; the mailbox every 90 s (`mail_poll_seconds`), in a thread
of its own; the sweep (next steps, helpers, prospects) and the retry of what did not reach the boss's phone every
300 s; the worklog file every 600 s.

**At the daily cap** the urgent set narrows to `steer_resume`, `boss_message`, `boss_followup` and `reply`, and the
routine set to `daily_review` once she is idle. Everything else stays queued until the date changes.

**With each turn** comes a status note ([`worklog.py`](../plugin/dealora/worklog.py)), appended by the runtime to the
turn's user message so the system prompt stays fixed: time, helpers running, events waiting, reminders, pipeline
counts, send window, open decisions and questions, spend against the cap (and tokens, under a token cap), desk path,
the boss's language, failed events, scheduler problems, and, while she is paused, a note saying so.

## 4. Next-Step Invariant

A company in an active stage (`researched`, `needs_contact`, `emailed`, `replied`, `demo_booked`) that is not marked
`do_not_contact` must have at least one of: an open reminder; a due reminder whose event is still pending, delivered
or running; a running job; an open event about it; a pending decision about it
([`companies_missing_next_step`](../plugin/dealora/ops_store.py)).

- **When.** At the end of every main-session turn, for the companies it touched (a `company_*` or `email_*` call
  naming one, or a helper result that opened the turn), with no grace period. In the sweep every 5 minutes, for all
  of them, skipping companies updated in the last 10 minutes.
- **Then.** Up to 8 companies go into one `missing_next_step` event, if none is open. A company reminded twice becomes
  a decision for the boss instead ("keep working it" or "close it"). That system decision has no recommendation,
  deadline or default, and a pending decision counts as a next step, so the company waits for the boss. A full sweep
  forgets the counts of companies that are fine again.
- **What the system owns.** `email_send` cancels the company's open follow-up reminders and, unless the company is
  `demo_booked` or `closed`, sets a new one `follow_up_workdays` (3) working days later at the same time of day,
  Saturdays and Sundays skipped; after two follow-ups the reminder says to close if there is still no answer. A reply
  that is not automatic cancels open follow-ups and moves a company that had not replied yet to `replied`; a bounce
  and the owner's own email cancel them too (section 2). Recording `unsubscribe` sets `do_not_contact`, closes the
  company and cancels its reminders; `meeting_agreed` moves it to `demo_booked` and cancels its follow-ups.

**One first email.** [`Store.send_email`](../plugin/dealora/store.py) takes the write lock (`BEGIN IMMEDIATE`) before
it checks, so the check and the insert commit together. A second first email to a company, or a second reply to one
inbound email, raises `DuplicateEmail`, which the tool turns into an instruction naming the email already sent, and
saying so when the owner sent it. An email that failed to go out does not count, nor does a first email that bounced,
so a company can get one at a new address. `do_not_contact` is checked in the same transaction. Follow-ups are not
deduplicated, and the owner's own emails, recorded from the sent folder, are not checked.

The row starts as `sending` before SMTP submission. A successful submission changes it to `sent`. A connection failure
before submission or an explicit refusal changes it to `failed` and releases the draft for a retry. Losing the
connection during submission can also mean the server accepted the message and its confirmation was lost. In that
case the email and its draft stay `sending` and count against the duplicate guard. The employee is told to check
Sent before doing anything else. The plugin only appends a Sent copy after SMTP success. If the mailbox itself
supplies a copy with the same Message-ID, sender and recipient, mail sync marks both the email and the draft
`sent`. Without that evidence, a timeout alone never releases the draft.

## 5. Work orders and the Job Governor

The runtime runs sub-agents (`delegate_task`, asynchronous; setup allows 3 at once, 80 iterations each, 900 s without
activity). The Job Governor decides whether a hand-off may happen and what the helper is told
([`delegation.py`](../plugin/dealora/delegation.py)). It runs in `pre_tool_call`, after the Purpose Channel's
`tool_request` middleware, so the job's title and company are known. First match wins:

1. `list`, `steer` and `stop` pass.
2. The boss has paused her: refused, `continue` included (checked in the hook, before the rest).
3. Today's spend is at the cap: refused, `continue` included.
4. `max_workers` (3) jobs are running: refused, `continue` included. At its own limit the runtime would run the call
   synchronously inside her turn and block the conversation; this refusal comes first.
5. `continue` (a follow-up to a finished helper) passes, and its work order is reopened.
6. A call with no task passes; the runtime reports it.
7. More than one task in a call: refused, because a batch returns only when its slowest task finishes.
8. A `技能：<name>` (skill) line naming a skill with no `SKILL.md`: refused, with the list of skills.
9. Otherwise a work order `t_xxxxxxxx` is written, the goal is prefixed `[派工单 t_…]` (work order), and the
   call is rewritten with the fixed result schema; a schema she supplied is nested under `details`.

Refusals are logged to `blocked.jsonl`. In helper sessions `delegate_task` and the Dora-only tools
(`agenda_add/cancel/reschedule`, `decision_ask/resolve`, `answer_later`, `report_to_boss`) are blocked. A helper's
first turn gets six ground rules (only this job; no reminders or questions to the boss; findings go in `found` or
`needs_dora`; business tools only, no database files, runtime command line or secrets; no further helpers; the fixed
format), the desk path, the boss's language, the work-order id, and the full `SKILL.md` of the skill the brief names.

**The fixed result.** The runtime validates the helper's final answer against this schema and gives it one retry turn
with the errors; `subagent_stop` parses it again.

| Field | Type | Required |
|---|---|---|
| `status` | `done`, `partial` or `failed` | yes |
| `did` | string | yes |
| `found`, `changed`, `next_step_suggestion`, `needs_dora` | string | no |
| `details` | object | no |

```mermaid
stateDiagram-v2
    [*] --> running: hand-off allowed, order written
    running --> done: result status done
    running --> partial: result status partial
    running --> failed: result status failed
    running --> failed: not_dispatched, stopped_early or bad_format
    running --> lost: restart
    done --> running: continue
    partial --> running: continue
    failed --> running: continue
```

Reasons: `not_dispatched`, no dispatch id came back; `stopped_early`, the helper did not end as completed (timeout,
error, stopped); `bad_format`, no valid `status` and `did`; `restart`, still running when the gateway started again
(`lost`), or stopped by the runtime's shutdown (`failed`). `subagent_start` links a helper's session to its order by
the `[派工单 t_…]` prefix, or else claims the newest running order without a session in a write transaction. A job
whose brief named no company gets the one company its calls touched, if exactly one. When the runtime delivers helper
results into her conversation, those orders are marked as seen and their companies join the turn's next-step check.
Results that finish together come as one message, a block per dispatch under a line saying how many; each block
counts, and the workbench shows the message as one notice. A helper the restart cut off comes back "interrupted while
waiting for model response"; the turn's context names it as cut off by the restart, so she does not blame the model.

## 6. Purpose Channel

The boss should see why each step is taken, in the boss's own language, for her calls and her helpers', without any tool
knowing and without breaking the provider's prompt cache ([`purpose.py`](../plugin/dealora/purpose.py)).

- **Add** (`llm_request` middleware, every model request): every offered tool except `tool_search`, `tool_describe`,
  `report_to_boss` and `decision_ask` gets a `purpose` string, first in `properties` and in `required`.
  `delegate_task` also gets `title` and `company`. The description is fixed text in the boss's language, with
  examples in it (`zh-hant`, `zh`: at most 30 characters; `en`: at most 15 words; titles 16 characters or 6 words).
- **Leave alone** a tool that defines its own `purpose`. Our own fields, in any of the three languages, are
  recognised when the runtime offers a tool list again, and replaced instead of added twice.
- **Strip** (`tool_request` middleware, before the tool and before `pre_tool_call`): the fields are removed, and what
  was said is kept by tool-call id (the last 3,000) and as the latest line per session.
- **Show.** The runtime stores a call as the model wrote it, so finished steps keep their purpose in the session
  store, where the workbench reads them. A running call's live event is built after stripping, so the workbench asks
  the `purposes` RPC for those.
- **Cache.** The added text depends only on the boss's language and goes in a fixed order, so the tool block is
  identical from request to request until the boss changes language. Setup turns the runtime's tool search off, so
  the full tool list is offered every time.

## 7. Boss Protocol

Of her and her helpers, only she talks to the boss ([`tools.py`](../plugin/dealora/tools.py),
[`scrub.py`](../plugin/dealora/scrub.py)).

- **Her replies.** `transform_llm_output` (main session only) rewrites her final text: a job id becomes its title in
  「」, a company code its name; `id=N` notes and `#N` record numbers are dropped; the system's word for helpers becomes
  派出的工作 ("work handed out"). Code, links, email addresses and card directives are left alone. It then appends one
  paragraph per job dispatched, report filed and decision asked since her last reply (`::task{id="…"}`,
  `::report{id="…"}`, `::decision{id="…"}`). Reports and decisions are shown as she wrote them.
- **Reports.** `report_to_boss` takes a kind (`notice`, `completion`, `daily`, `weekly`), a one-line conclusion and a
  body. The [notifier](../plugin/dealora/notifier.py) has three channels. `workbench` takes every report: the stored
  report is the delivery, shown as a card. `telegram` and `whatsapp`, when connected, get notices and the daily and
  weekly reports; completion reports stay in the workbench. The system files notices of its own: a mailbox that
  stopped working, a model with no known price.
- **Decisions.** `decision_ask` is refused unless it has a title, detail, at least two options, a recommendation, a
  default action, and exactly one of `deadline_at` or `deadline_in_hours`, not in the past (5 minutes of grace). A
  pending decision with the same title and company is not stored twice. Past its deadline it raises `decision_due`,
  which tells her to act on the default, close it with `decision_resolve` and send a notice. The boss answers in the
  workbench panel, which sends a message into her conversation (`About "<title>", I pick the option you gave:
  "<option>"`; the option is quoted, since she wrote it and its "you" is the boss), or on a phone: each new decision
  goes to every connected one, with a button per option on Telegram and numbered options on WhatsApp, and the choice
  reaches her as the same sentence, once per app.
- **The phone.** What the boss writes on Telegram or WhatsApp reaches her as a `boss_message` event, and her last
  reply of that turn goes back to the same chat, without the cards: a decision reaches the phone on its own, with its
  options. Commands are answered by the plugin without her (section 12).
- **Pause.** `/pause` on the phone, or `dealora pause`, records when. While she is paused, `email_send` refuses, no new
  helper starts (`continue` included), and only the boss's own messages and follow-ups are fed to her, so she still
  answers the boss. `/resume` or `dealora resume` lets her carry on.
- **Deferred questions.** Each `answer_later` call records a separate question, even in the same turn. If she answered an interjection
  with a deferral ("稍等", "做完回你" and similar Chinese phrases) without calling it, the turn-end hook records it for
  her. At turn end every open question without an event gets a `boss_followup`.
- **Interjections.** Setup sets the runtime's `display.busy_input_mode` to `steer`: what the boss types while she
  works lands after her current tool call, without stopping the turn. Dealora finds those messages in the turn and
  raises `steer_resume` when the interrupted work may be unfinished.

## 8. Spend Governor and guardrails

**Spend.** Once a minute the scheduler reads the runtime's token counts for the whole profile, per model and
provider: `session_model_usage` in `state.db`, or `sessions` on a runtime without that table. They cover her turns,
her helpers and the runtime's own background calls. [`spend.py`](../plugin/dealora/spend.py) prices input, output,
cache reads and cache writes per million tokens, from the first of: the boss's own price for that model
(`model_price`, set by `dealora model`); the models.dev catalogue the runtime keeps on disk
(`models_dev_cache.json`); a snapshot of the suggested models' prices in
[`llm/pricing.py`](../plugin/dealora/llm/pricing.py); the runtime's own estimate. A model nobody prices counts in
tokens only, and the boss is told once, unless a token cap is set.

The running total is in US dollars. A local day counts from the previous day's last reading, or from its own first
reading when that is lower, when there is no earlier day, or when the prices changed overnight. A total that drops
(sessions pruned) lowers the baseline with it, so a day's spend never goes down; when the prices change during the
day, what was spent stays and only new calls count at the new prices. The cap is in the boss's `currency` (CNY, HKD
or USD; unset, it follows the language: `zh` CNY, `zh-hant` HKD, `en` USD), at fixed rates of 7.2 CNY and 7.8 HKD
to the dollar. `daily_cap` defaults to 10 CNY, 10 HKD or 1.5 USD, and 0 means no money
cap. `daily_cap_tokens` caps new input, output and cache-write tokens; cache hits are left out. The day is capped when
either is reached.

At the cap the Job Governor refuses new helpers and `continue`, the feed narrows (section 3), and her status note says
so. Still getting through: buyer replies, the boss's phone messages, her deferred answers to the boss and interrupted
work; the daily review once she is idle; the boss's messages in the workbench, which never pass the queue; results of
helpers dispatched before the cap, and the turns they open; every tool and model call inside those turns. The cap
gates new work, not work in progress, and the reading is once a minute.

**Guardrails** ([`guards.py`](../plugin/dealora/guards.py)). In `pre_tool_call`, in order: a helper calling a
Dora-only tool or `delegate_task` is blocked; then the guards; then, for `delegate_task`, the pause and the Job
Governor. The guards apply to everyone:

| Check | Tools | Refused |
|---|---|---|
| Text of the call | `terminal` (command, workdir), `execute_code`, `browser_exec`, `process_manage` | `dealora.db`, `dealora-host.db` or `plugin-data/dealora`; `state.db`, `kanban.db`; the word `hermes` (the runtime's command line); `.env`, `auth.json`, `gateway.sock` |
| Path argument | `read_file`, `write_file`, `patch`, `search_files` | a protected file name anywhere in the path; anything under `plugin-data`; a search rooted at or above the profile home |

Each refusal goes to `plugin-data/dealora/blocked.jsonl` (time, tool, helper or not, session, reason, arguments cut
to 500 characters). It is a pattern check on the call's text and paths, not a sandbox: it stops the direct routes,
and a command that never spells out a protected name is not caught. If the guard check itself raises, the call is
refused and logged like any other refusal. If the rest of the hook raises (the helper rule, the pause, the Job
Governor), the call goes through and the error is logged, so a bug there cannot stop all her work.

Setup sets the runtime's command approvals to `manual` with a 30 s timeout, after which the runtime refuses. The
workbench's product shell answers every approval request with "deny" as it arrives
([`decline-approvals.ts`](../workbench/src/app/product/decline-approvals.ts)), so in the product a flagged command is
refused at once. The tools enforce the rest. `email_send` takes either a held draft's number or a whole new email
(`kind`, `subject` and `body`); nothing is filled in from a draft she did not name. It refuses, in this order: while
she is paused; a `do_not_contact` company; a reply with nothing to answer, or a follow-up with nothing to follow; a
letter that differs from the company's held draft of that kind, or a held draft that newer mail has overtaken
(below); a recipient that is not one valid address (a reply goes to the buyer's `Reply-To`, else the sender; any
other email to the company's contact); an address that bounced before; an address not on `mail_allowlist`, when that
test setting lists any; an empty subject or body. Outside the send window (`business_hours` is Monday to Friday, 9:00
to 18:00 on her clock, and holds for replies too), or for a first email past `daily_first_emails` (30; 0 turns the
limit off) since local midnight, the letter is not sent but held word for word in `email_drafts`, and she is given its
number. A company holds at most one letter of each kind: the same letter again is the same draft, and a different one
is refused, with the held one shown, also when two are saved at once (the check is made inside the write). Later she
sends the draft by its number alone, and the stored subject, body and recipient go out as they are. A change to
the contact address used for a draft requires an explicit, verified `to` with the draft number. A new submission
without a draft number resolves its own recipient before comparison. Subjects must fit on one line. Naming the draft
with new text is how she changes it on purpose; a change is made only to the version she read. A held letter is
overtaken when the email it continues is no longer the latest one (a newer reply, her own or the owner's newer email),
or when someone wrote in since, not automatically (an out-of-office reply leaves it as it was); it goes only once she
gives its whole text again, and then a reply goes to the last human sender unless she names the address. Before anything
is sent, the draft is claimed (`waiting` to `sending`, at the version read): of two senders at once only one sends,
and the claimed text, a change included, waits again if the server refuses the send. A reply that is not automatic drops the
company's held follow-ups; closing a company or marking it not to be contacted, by any path, drops all its held
letters. The mailer refuses when no mailbox is bound or its password was refused. Reminders cannot be set in the past (5
minutes of grace), and the daily review reminder cannot be cancelled.

## 9. Recovery and self-check

**At every gateway start**, in the scheduler thread (`Engine.boot`):

1. **Self-check.** The bridge confirms the three Bot Chat delivery functions, the time-zone function and, if
   `state.db` exists, the columns it reads in `session_admissions`, `sessions` (including `archived`),
   `session_model_usage` (so a renamed usage column never quietly freezes the day's spend estimate below the cap) and
   `messages`. On any problem each tick writes the heartbeat and does nothing else, so nothing is fed and no mail is
   read; the problem shows in her status note, the `health` and `overview` RPCs, `dealora status`, and
   `dealora doctor`, which counts it as a problem. Non-scheduler touches (`send_message_tool` and
   `expand_whatsapp_aliases` for WhatsApp, and `agent.secret_scope.load_env_file` for `.env` files) are checked by
   `dealora doctor` instead of stopping the scheduler. Self-check runs once per start and does not cover
   `sessions discard`, hook arguments or the shape of delegation results.
2. **The cut turn**, left open by the dead process: a boss turn from the workbench becomes a recorded question plus a
   `boss_followup`; a turn that carried helper results becomes a `worker_problem`; an event turn, the boss's phone
   messages included, is left to reconciliation.
3. Open turn records are closed. Helpers the runtime stopped in the shutdown (ended "interrupted" after the last
   heartbeat minus 30 s) get reason `restart`.
4. Jobs still `running` become `lost` (reason `restart`), with one `worker_problem` for all of them.
5. The daily review reminder is created if missing; the start time is recorded (the last 50 are kept).

**Every tick**, a turn the runtime marks lost (admission status `unknown`) blocks the conversation until it is
acknowledged, so the plugin runs `sessions discard` for the main session, at most once a minute. Reconciliation then
requeues whatever the crash left in flight. A failed discard is retried each minute and reported by
`dealora status` and `dealora doctor` until one succeeds.

| Crash between | What happens |
|---|---|
| the runtime admitting a delivery and the plugin recording it | same attempt, same id; the runtime returns the existing admission |
| recording "delivered" and the turn starting | not found after 120 s, or still open after 90 min: retried |
| two tool calls in her turn | lost turn acknowledged; event retried with "check what was already done"; a repeated first email or reply is refused by the store |
| the SMTP server taking an email and the plugin marking it sent | the row stays `sending`, which counts as sent: the email is not sent again |
| a helper finishing and her reading the result | `worker_problem` at boot |
| the boss's message in the workbench and her answer | recorded as a question, answered via `boss_followup` |
| the boss's message from a phone and her answer | an event like any other: retried, and her answer goes back at the end of the retried turn |

`on_session_end` restarts the scheduler thread if it died. `dealora start` runs the gateway in a loop that restarts it
5 s after any exit ([`run_gateway.sh`](../employee/scripts/run_gateway.sh); on Windows
[`run_gateway.py`](../employee/scripts/run_gateway.py)), and the service `dealora service install` sets up runs the same
loop; Docker uses `restart: unless-stopped`. The workbench calls the employee alive while the
heartbeat is under 60 s old.

### Upgrading the runtime

The runtime is pinned in [`workbench/HERMES_REF`](../workbench/HERMES_REF) (and in [`deploy/Dockerfile`](../deploy/Dockerfile)). Before bumping the pin:

1. **Check every private runtime touch** in [`hermes_bridge.py`](../plugin/dealora/hermes_bridge.py) and [`envfile.py`](../plugin/dealora/envfile.py): `tools.bot_live_delivery`, the four `state.db` tables (`session_admissions`, `sessions`, `session_model_usage`, `messages`), `hermes_time.get_timezone_name`, `gateway.outbound.send.send_message_tool`, `gateway.whatsapp_identity.expand_whatsapp_aliases`, and `agent.secret_scope.load_env_file`.
2. **Check public and hook contracts** that `self_check` cannot inspect statically: hook names and keyword arguments in [`hooks.py`](../plugin/dealora/hooks.py), the `[ASYNC DELEGATION BATCH COMPLETE — …]` header and `delegate_task` arguments in [`delegation.py`](../plugin/dealora/delegation.py), `hermes sessions discard <id> --yes`, and `--print-runtime-command`.
3. **Rebuild the workbench overlay** (`workbench/scripts/build.sh --test`) to confirm [`hermes-desktop.patch`](../workbench/patches/hermes-desktop.patch) applies cleanly and the contract tests pass.
4. **Boot a test profile and run `dealora doctor` and `dealora status`** after the gateway creates `state.db`, confirming `Hermes runtime interfaces` passes and `scheduler_problems` is empty.

## 10. Data model

One file, `<profile>/plugin-data/dealora/dealora.db`, shared by the plugin (its tools, scheduler, mail reader and
RPC) and the status script ([`store.py`](../plugin/dealora/store.py), [`ops_store.py`](../plugin/dealora/ops_store.py)).
Schema version 4; later columns are added in place. Timestamps are ISO-8601 with an offset in the employee's time
zone, so comparing them as text compares times; when the zone changes, stored timestamps are rewritten into the new
zone first.

| Table | One row is |
|---|---|
| `meta` | a key and value: instance id, time zone, stored settings, heartbeat, nudge counts, problems, how far the mail reader has read each folder, the pause, what waits for the boss's phone |
| `companies` | a prospect: stage (`new` to `closed`, or `parked`), fit, need and evidence, contact, `do_not_contact`, last intent, next action |
| `company_events` | an entry in a company's history: added, updated, stage, email out or in, bounce, next step, note |
| `emails` | an email, out or in: kind (`first`, `follow_up`, `reply`; `bounce` for one that came back), thread link, Message-ID and References, status (`sending`, `sent`, `failed` with its error, `bounced`; `unread`, `handled`), who sent it (`dora` or `owner`), names, and an inbound email's CC, `Reply-To`, headers and attachment names; the intent she recorded |
| `inbox` | an event: kind, priority, dedupe key, body, status, attempts, delivery id, turn |
| `agenda` | a reminder: kind (`follow_up`, `next_step`, `reminder`, `recurring`), due time, suggested skill, status, carrying event |
| `work_orders` | a job for a helper: brief, title, company, skill, status and reason, dispatch and session ids, result, tool history |
| `decisions` | a question to the boss: options, recommendation, deadline, default, answer, source (`dora` or `system`) |
| `reports` | a report: kind, conclusion, body, company, job, channels it went out on |
| `boss_questions` | a question she put off: source (`tool` or `detected`), its follow-up event |
| `turns` | a main-session turn: origin (`event`, `boss`, `worker_result`, `other`), outcome, interjected, companies touched |
| `email_drafts` | a letter held until it may go out: kind, recipient, subject and body as she wrote them, the email it continues and the newest email of the thread then, version, status (`waiting`, `sending` while one sender has claimed it, `sent` with the email it went out as, `dropped`) |
| `spend_days` | a local day: baseline and latest cost in USD and in tokens, the fingerprint of the prices used, when the cap was hit |
| `company_tasks`, `scheduled_cards`, `card_sessions` | an earlier design's task-board links; no longer written |

Beside it: `scheduler.lock` and `blocked.jsonl`. The worklog is a Markdown file per day on her desk,
`desk/worklog/<day>.md`.

## 11. The employee

**Job description.** [`employee/SOUL.md`](../employee/SOUL.md) becomes the profile's `SOUL.md`: who she is, what she
sells and to whom, her goal, how she works (she thinks and decides, helpers execute; one event per turn; every company
keeps a next step), research, email rules (written as the owner, in the first person, never naming her or AI; the
system adds the owner's signature; what she cannot deliver goes to the boss as a decision), talking to the boss
(purpose lines, four report kinds, decisions in four parts, interjections, `answer_later`), and her bottom lines. She
reads and answers replies herself; research, finding companies and contacts, first emails and due follow-ups go to
helpers.

| Skill ([`employee/skills/`](../employee/skills)) | Used for |
|---|---|
| `plan-work` | woken by `idle` or `prospects_low`: look at everything, fill free helper slots |
| `market-research` | which kinds of companies in the region need what she sells, and why |
| `find-companies` | find specific companies by a need, verify them, add them |
| `research-company` | evidence of need, size and situation; worth contacting or not |
| `find-contact` | a public business contact; otherwise the company waits in a pool |
| `write-first-email` | choose the approach, write the first email, send it |
| `handle-reply` | read the intent, update the record, reply and move it forward |
| `follow-up` | at most two follow-ups, each bringing something new |
| `daily-review` | the day's numbers, lessons with evidence, tomorrow's plan, a short report |

**Rendering** ([`onboard.py`](../employee/onboard.py)). On a terminal the setup wizard
([`wizard.py`](../employee/wizard.py)) asks the boss; otherwise `ask` takes the answers given (a preset, an answers
file, `--set`) and asks nothing. The company profile has 13 answers (company name, website, what it sells, its
customers, its region, time zone, the meeting she aims for and how many a week, proof; the owner's name, title and
signature; pricing). Company name, what it sells, its customers and its region are required. It is written to
`<profile>/employee/company.json`. `render` fills `{{dotted.key}}` placeholders from, strongest first, the answers,
the matching region pack and built-in defaults. A value may hold placeholders (nesting deeper than 8 is an error). A
key nobody defines, or one that names a group, stops the render. A preset
([`employee/presets/dealora`](../employee/presets/dealora)) brings its own answers and may replace `SOUL.md`, a skill
folder or the knowledge folder whole, byte for byte.

Outputs go to the profile: `SOUL.md`, `employee/skills/<skill>/SKILL.md` and `desk/knowledge/`, each recorded with its
SHA-256 in `employee/rendered.json`. On the next render a file that no longer matches its record is kept and the new
version goes to `employee/pending/` (emptied at each render). `--force` copies the edited file to
`employee/backup/<stamp>/` and replaces it; a file in the way the first time is backed up the same way. A file no
longer part of the employee is deleted unless it was changed.

**Region packs.** `employee/regions/<name>/region.json` lists the region names it matches and its defaults; each
Markdown file fills the skill slot of the same name. There is one pack, Hong Kong: time zone `Asia/Hong_Kong`, an
email-language rule, and slots for `find_companies`, `market_research` and `research_company`.

**The wizard** asks, on a first setup or with `--again`: the boss's language, her model, the mailbox, the company, the
owner, pricing, limits (first emails a day, currency, daily cap), the phone, and whether she starts by herself at
login (not in Docker, nor when a service is already installed). Later runs ask only what is missing. The model,
mailbox and phone steps run the same binders as `dealora model`, `dealora mail`, `dealora telegram` and
`dealora whatsapp` (section 12). Run on their own, those speak the boss's language as
[`lines.py`](../employee/lines.py) finds it: the one chosen in the workbench, else in the wizard, else the terminal's.
`dealora model` lists the providers, checks the key, makes one short call to the chosen model and shows the price the
cap will count with; a different price can be typed in, and a model with no known price gets a cap on tokens instead.

**The terminal's look** ([`brand.sh`](../employee/brand.sh); [`brand.py`](../employee/brand.py) on Windows, tested to
draw the same) is shared by `install.sh`, `bin/dealora` and `setup.sh`: the logo (Dora and the name, played once as an animation by the installer and by `dealora setup`),
headings, stages shown as one line with a spinner and a timer (their output goes to a log, whose last lines are
shown if the stage fails), and the arrow-key menu. `install.sh` carries a copy of it, since it runs before anything
is downloaded; a test keeps the two the same. Without a terminal it prints plain lines and asks nothing. The wizard
draws its own steps with the same colours: the list of steps first, a progress bar and one line on what each step is
for, and a card of what was set up at the end.

**Setup** ([`setup.sh`](../employee/setup.sh)) only writes configuration; it does not start the gateway
(`dealora setup` starts her afterwards when it asked on a terminal and her model is ready):

| Area | What it writes |
|---|---|
| Employee files | the profile; the wizard on a terminal, else `ask`; `render`; desk folders; the plugin linked into the profile and enabled |
| Identity | time zone, boss language, the owner's name, title and signature, `skills.external_dirs`; reasoning shown |
| Model | from the wizard, or, while she has none that works, from `DEALORA_MODEL_PROVIDER`, `DEALORA_MODEL`, `DEALORA_MODEL_BASE_URL` and the provider's key variable (`DEEPSEEK_API_KEY` alone means DeepSeek); the key in the profile's `.env` |
| Conversation and helpers | `sessions.orphan_end_grace_s` 0, compaction at 120,000 tokens, tool search off, busy input as steer; helpers 3 at once, 80 iterations, 900 s |
| Runtime features off | the `kanban`, `cronjob` and `clarify` toolsets (the agenda, the inbox and `decision_ask` replace them); background review, memory and skill nudges, the curator; the runtime's own email platform, so only the plugin reads the owner's mailbox |
| Safety | approvals `manual` with a 30 s timeout; gateway injection allowed for the plugin |
| Plugin settings | `send_window` business_hours, `daily_first_emails` 30, `follow_up_workdays` 3, `idle_minutes` 60, `low_water` 5, `max_workers` 3; an old `daily_cap_cny` becomes `daily_cap` in CNY |
| Web app | `webapp.enabled`, with port, host and public URL when given |
| Upgrade from 0.1 | with her gateway stopped: the practice market's records (`plugin-data` and the desk's `companies`, `market`, `reviews` and `worklog`) moved to `<profile>/archive/practice-market-<stamp>/`; the simulator's cron job and script removed; the old Bot Chat archived; the reply webhook route removed, and the webhook platform switched off when no other route uses it; `send_window` set to business_hours |

The plugin's settings, the reasoning display, compaction and the helpers' iterations and timeout are written on a
profile's first setup (until its files are first rendered) and afterwards only when unset, so tuned values survive a
re-run; `daily_first_emails` is only ever filled in, and the upgrade from 0.1 resets the send window. Last, setup asks
each continuing conversation to rebuild its instructions on its next turn, and says whether her model or the mailbox
is still missing.

## 12. The owner's mailbox and the boss's phone

She has no mailbox or chat account of her own. She writes from the owner's mailbox, in the owner's name, and the
boss reaches her from their own phone. Each is bound by a command that checks it live before saving it.

**The mailbox** ([`mail/`](../plugin/dealora/mail), [`mailer.py`](../plugin/dealora/mailer.py)).

- **Binding.** `dealora mail` ([`mailbind.py`](../employee/mailbind.py)) asks for the address and works out the
  service that runs it: by the domain, else by the domain's MX records, else by trying the usual server names.
  [`providers.py`](../plugin/dealora/mail/providers.py) knows 16 services, among them Gmail and Google Workspace, QQ
  and NetEase mail, the business mail of Tencent, NetEase and Alibaba, iCloud, Yahoo and Zoho. It says how to get
  the password the service gives mail programs (an app password, an authorisation code or the mailbox password),
  then signs in to both servers, sends a test email to the mailbox itself and finds it there. The address and
  servers go into the plugin's settings, the password into the profile's `.env` as `EMAIL_PASSWORD` and nowhere else,
  a name the runtime keeps out of her terminal. Microsoft mailboxes (Outlook, Hotmail, Microsoft 365) no longer take
  passwords from mail programs and are refused.
- **Sending** ([`message.py`](../plugin/dealora/mail/message.py), [`client.py`](../plugin/dealora/mail/client.py)).
  Plain text in UTF-8: `From` with the owner's name, a Message-ID on the owner's domain, `In-Reply-To` and
  `References` (the last 20) when it continues a thread, and the owner's signature unless the body already ends with
  it. No mailer header or other marker says who typed it. SMTP over TLS, or STARTTLS where the service asks for it,
  with a 30 s timeout. A copy goes into the sent folder unless the server filed one itself (it looks 3 s later). A
  recipient the server refuses fails that one email; a refused password or an unreachable server is a mailbox
  problem (section 2).
- **Reading**: section 2.
- **A test setting.** `mail_allowlist` (addresses, or domains written `@example.com` or `example.com`) limits whom she
  may write to; empty, the default, lets everyone through.

**The phone** ([`phone.py`](../plugin/dealora/phone.py), [`notifier.py`](../plugin/dealora/notifier.py)): Telegram,
WhatsApp or both. The runtime's adapters receive and let only the boss through (`TELEGRAM_ALLOWED_USERS`,
`WHATSAPP_ALLOWED_USERS`); `pre_gateway_dispatch` then takes every message over before the runtime does anything with
it, and accepts it only from the boss's own chat.

- **Telegram** ([`telegram.py`](../plugin/dealora/telegram.py), [`telegrambind.py`](../employee/telegrambind.py)).
  The boss makes a bot with BotFather. `dealora telegram` checks its token (`getMe`), waits for the boss to press Start
  to learn who they are, and saves the token and the boss's id in `.env` and the chat in the plugin's settings;
  `TELEGRAM_PROXY` is saved too where Telegram is blocked. The runtime's adapter long-polls; the plugin only sends,
  straight to the Bot API. A decision carries a button per option, and a tap reaches the plugin's own handler,
  registered ahead of the runtime's ([`telegram_bot.py`](../plugin/dealora/telegram_bot.py)). The command menu is set
  once per start.
- **WhatsApp** ([`whatsapp.py`](../plugin/dealora/whatsapp.py), [`whatsappbind.py`](../employee/whatsappbind.py)).
  `dealora whatsapp` links a spare number as one more device, by QR code, for the runtime's WhatsApp bridge. The
  pairing is Dealora's ([`whatsapp_pair.mjs`](../employee/whatsapp_pair.mjs)), on the Baileys the bridge installed:
  since July 2026 WhatsApp answers a scan with a `companion_reg_refresh` notification that retires the secret in the
  code, and the runtime's Baileys 7.0.0-rc13 ignores it, so the bridge's own pairing never links. The script does
  what WhatsApp Web does (a new secret, the same code drawn again, the acknowledgement) and leaves it to Baileys from
  7.2.0 on. The bridge is not WhatsApp's official interface and WhatsApp may ban a number that uses it, so the number
  is never the boss's own. Only the boss's number gets through, in a direct chat; groups are off. The bridge gets a
  port of its own on 127.0.0.1, the first free one from 3001 that no other profile's bridge has claimed. Her messages
  go out through the runtime's send function. Options are numbered: a bare number answers the decision she asked
  last, if she has sent nothing since; a reply to a decision's own message answers that one, and words written in
  such a reply reach her as "About <title>: …". She greets the boss once per binding.
- **What reaches the boss.** Notices, the daily and weekly reports and every new decision, as they are filed; and her
  last reply of a turn opened by a message from the phone, to that chat, without the workbench's card lines
  (`::task{…}` and the like). Her Markdown is turned into each app's own
  formatting, and Telegram gets a long answer in several messages. What did not go out is tried again every 5 minutes:
  reports and decisions for a day, only those made since that app was bound; her answers from an outbox of the last
  20, in order.
- **What reaches her.** The boss's words, as a `boss_message` (section 3). Pictures and files are not passed on: one
  without words is answered "text only", and one with words reaches her with a note that something else came. If she
  is busy, the boss is told she will read it after what she is doing, at most once every 2 minutes.
- **Commands**, answered by the plugin from the database, without her: `/status` (the pause, what she is doing,
  helpers, events waiting, decisions, today's spend, whether a mailbox is bound), `/today` (companies found and
  researched, first emails, follow-ups, replies, meetings), `/decisions` (up to 5 pending ones sent again, with their
  buttons or numbers), `/pause`, `/resume`, `/help`. The runtime's own commands are refused: the boss has one Dora with
  one conversation.

## 13. Workbench

The workbench is the desktop app from the runtime's repository with the developer chrome replaced by a boss's desk
([`workbench/README.md`](../workbench/README.md)).

- **Overlay.** [`workbench/src/`](../workbench/src) mirrors upstream's `apps/desktop/src/`: the product shell
  (`app/product/`), the Dealora pane (`plugins/dealora/`), product wording and locale (`i18n/product-*`), and tests.
  It is 65 files and 8,822 lines; without its 15 test files, 50 files and 7,077 lines.
- **Patch.** [`hermes-desktop.patch`](../workbench/patches/hermes-desktop.patch) changes 47 upstream files in 141
  hunks: +687/−191 lines as `git apply --numstat` counts them, +625/−186 without blank lines. Most changes read one
  function, `isProductShell()`: true for the main window unless this browser switched to the developer view
  (`Ctrl+Alt+Shift+D`, which reloads the page). 32 files read or define it and two upstream tests set it. Of the other
  13, two follow the shell another way (style rules keyed on the attribute it sets on the page, and an attach-only
  option of the composer's menu that only it turns on). Eleven change regardless of it, mostly naming: page title,
  wordmark, boot-failure text, the name, menus, data folder and update source of upstream's light desktop variant
  (which becomes the Dealora Mac app), build configuration, a layout preset, one Traditional Chinese string, and two
  tests of these. [`HERMES_REF`](../workbench/HERMES_REF) is the upstream commit for both the runtime install and the
  build.

| Script | What it does |
|---|---|
| [`get.sh`](../workbench/scripts/get.sh) | Puts a bundle in `workbench/dist`. One already there is kept if it is this release's, if it was built here from the same source (the pinned upstream ref, `src/`, `patches/` and `build.sh`, fingerprinted in `workbench/.dist-version`), or if it was supplied. Otherwise: the release's `dealora-workbench-<tag>.tar.gz` when nothing under `workbench/` changed since the tag, else a build (`--build` forces one). `DEALORA_WORKBENCH_TARBALL` supplies a bundle. |
| [`build.sh`](../workbench/scripts/build.sh) | Sparse checkout at `HERMES_REF` into `workbench/.build/hermes`, `src/` copied over `apps/desktop/src`, the patch applied, the upstream web build, output to `workbench/dist`. `--test` adds the type check and our tests. Needs Node.js 26+ and pnpm 12. |
| [`sync-from-fork.sh`](../workbench/scripts/sync-from-fork.sh), [`sync-to-fork.sh`](../workbench/scripts/sync-to-fork.sh) | Move committed work between this folder and a full upstream checkout. |

**Data.** The gateway serves `workbench/dist` (`HERMES_WEBAPP_DIST`). The conversation uses the runtime's own session
protocol. Everything else is plugin RPC over the gateway's WebSocket, `plugin.dealora.<method>` routed to the
employee's profile, polled (the board every 4 s, a running job every 3 s). The 23 methods
([`rpc.py`](../plugin/dealora/rpc.py)):

| Area | Methods |
|---|---|
| Overview, records | `overview`, `board`, `health`, `context`, `materials`, `companies`, `company`, `emails`, `email`, `tasks`, `inbox`, `events` |
| Jobs, boss, logs | `job`, `job_card`, `purposes`, `decisions`, `decision`, `reports`, `report`, `worklog`, `day_log` |
| Settings | `settings`, `settings_set` |

`settings_set` accepts a known language and an `HH:MM` review time, and moves the daily review reminder. The window
follows the plugin's `language` setting; the browser's stored copy decides only the first paint, and falls back to
the browser's own language.

## 14. Running it

Details: [deployment](deployment.md), [configuration](configuration.md).

| Path | What |
|---|---|
| `~/.dealora/dealora` | this repository (a clone you install from is used in place instead) |
| `~/.dealora/hermes` | the runtime at `HERMES_REF`, its data, the runner's PID file and `logs/` |
| `~/.dealora/hermes/profiles/dora` | the employee: company profile, `SOUL.md`, skills, desk, `.env`, `plugin-data/dealora/`, and after an upgrade from 0.1, `archive/` |
| `~/.dealora/dealora.env`, `~/.local/bin/dealora` | which runtime home and profile the command uses; the command itself |

| Command ([`bin/dealora`](../bin/dealora)) | Does |
|---|---|
| (none) | on a terminal, a menu: the logo, whether she is working, and the everyday commands below to pick with the arrow keys or a number; without a terminal, `help` |
| `help` | the commands, grouped, in the boss's language |
| `setup` | runs `employee/setup.sh` (`--again`, `--preset`, `--answers`, `--set`, `--yes`, `--force`, `--no-model`, `--no-mail`, `--no-phone`) |
| `model`, `mail` | choose her model (provider, key, model, price); bind the owner's mailbox. Each checks live before saving |
| `telegram`, `whatsapp` | connect the boss's phone; `--check` looks without changing anything, `--remove` disconnects |
| `start` | runs the gateway loop in the background, or starts the service when one is installed; warns when her model or the mailbox is missing; waits up to about 90 s for the web app, then `open` |
| `open [--print]` | a one-use sign-in link, valid once within a minute |
| `status` | the time, today's work, spend against the cap, the pipeline, replies and decisions waiting, the heartbeat, when the mailbox was last read, the pause, and anything that stops her working (the bridge, a turn it could not clear, the mailbox), read from `dealora.db` |
| `pause`, `resume` | as `/pause` and `/resume` on the phone |
| `logs [-f]` | the last 40 lines of the gateway's output and of the runner's start and exit log; `-f` follows them |
| `doctor` | checks the installation step by step, with one short call to her model, a sign-in to the mailbox and a check of each connected phone |
| `stop`, `restart` | stop the runner or the service; stop and start |
| `service install\|remove\|status` | a launchd agent (macOS), a systemd user service (Linux) or a startup entry (Windows) that runs the same loop at login; on Linux also at boot when lingering is allowed |
| `hermes ARGS` | the runtime's own command line for this installation |
| `uninstall [--yes]` | stops her, removes the service and the commands it put in `~/.local/bin` (on Windows, its folder on the PATH), and deletes `~/.dealora` |

`--hermes-home` and `--profile` (default `dora`) point the command at another installation or profile. **Ports:** the
workbench on 9120; next to an existing `~/.hermes` the installer starts from 9130. Either way it takes the first free
port upward, and later runs keep what was set. A WhatsApp bridge listens on 127.0.0.1, on the first free port from
3001.

**Windows** ([`install.ps1`](../install.ps1), [`dealora_win.py`](../employee/dealora_win.py)). The same commands,
saying the same lines, in Python: `%USERPROFILE%\.dealora\bin\dealora.cmd`, the one folder put on the user's PATH,
runs `employee/dealora_win.py` on the Python the runtime's own Windows installer brought, with the runtime's packages
within reach. Setup is [`setup_profile.py`](../employee/setup_profile.py), which makes `setup.sh`'s settings in the
same order (a test compares the two) and links the plugin with a junction, which needs no administrator rights. The
gateway loop runs on `pythonw.exe`, detached and without a window, and keeps the computer awake; `dealora service
install` puts a value under `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` that starts it at login. The
computer's proxy is passed on as `HTTPS_PROXY`, with local addresses kept off it, and her clock reads the zone Windows
is set to. `install.ps1` is ASCII, its Chinese written as `\u` escapes, because Windows PowerShell 5.1 reads a script
file in the computer's own code page; a test keeps its lines those of `install.sh`. The runtime's installer puts its
folder first on the user's PATH; `install.ps1` puts the PATH back as it was.

**Docker.** The runtime's official image at the pinned version, with this repository in `/opt/dealora` and her data in
the `dealora-data` volume at `/opt/data`. The web app listens on all interfaces inside the container, is published on
the host's 127.0.0.1:9120 only, and sits behind the runtime's sign-in page (user `boss`, password `DEALORA_PASSWORD`).

**CI** ([`ci.yml`](../.github/workflows/ci.yml)): plugin tests on Python 3.11, the employee tests on 3.9 and 3.13;
shellcheck; gitleaks over every commit; the workbench built from source with `--test`; `install.sh` on Ubuntu and
macOS without a model (start, status, the sign-in link, the page title, the job description naming the company,
`doctor` finding exactly two problems, no model and no mailbox, a second install in place); the Docker image built,
set up without questions, its sign-in page answering 401 to a wrong password and 200 to the right one, then the
workbench and `doctor`; on Windows, the plugin and employee tests (those that need bash or POSIX skip) and `install.ps1`
in Windows PowerShell 5.1 without a model (start, status, the sign-in link, the page title, the job description,
`doctor` finding exactly the same two problems, the startup entry added and removed, no process of hers left after
`stop`, a release `.zip` installed over the checkout, and `dealora uninstall` leaving nothing behind). After each
release, [`oneliner.yml`](../.github/workflows/oneliner.yml) runs the README's one-line installs against GitHub on
Windows, macOS and Ubuntu. A version tag builds the workbench bundle and attaches it to the tag's release, created as a
draft when there is none, after checking that `deploy/Dockerfile` names that release
([`release.yml`](../.github/workflows/release.yml)).

## 15. Testing

640 tests: 533 in Python, 94 in TypeScript and 13 in JavaScript. The Python suites need neither the runtime nor the network.

| Suite | Command | Tests |
|---|---|---|
| Plugin | `cd plugin && uv run --no-project --python 3.11 --with pytest --with pyyaml python -m pytest -q -p no:cacheprovider dealora/tests` | 294, in 17 files |
| Employee: setup, binders, service, status | `uv run --no-project --python 3.9 --with pytest --with rich python -m pytest -q -p no:cacheprovider employee/tests` (without rich, `test_bindkit.py` is skipped) | 239, in 15 files |
| WhatsApp pairing step | `node --test employee/tests/whatsapp_pair.test.mjs` | 13, in 1 file |
| Workbench | `workbench/scripts/build.sh --test` (type check, then `vitest run --project ui` on the overlay's own test files) | 94, in 15 files |

The plugin suite drives the scheduler with a fake runtime bridge and a fake clock (`test_scheduler.py`), on a Hong Kong
clock by default (`conftest.py`). The mailbox in tests is a fake that keeps what would have been sent (`conftest.py`),
and `test_mail.py` replaces the IMAP calls. `test_contract.py` checks that the `board` RPC still answers in the shape
of the fixture ([`board.json`](../workbench/src/app/product/contract/board.json)) that `contract.test.tsx` renders, so a
change one side did not follow fails a suite. The largest files are `test_lines.py` (101, a case for each line the
commands print), `test_guards.py` (48), `test_hooks.py` (31), `test_mail.py` (28), `test_onboard.py` and
`test_scheduler.py` (27 each) and `product.test.ts` (24).
