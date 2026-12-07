# Architecture

This is the engineer's view of Dealora, one level below the README's [How it works](../README.md#how-it-works) and
[Engineering highlights](../README.md#engineering-highlights). It states what the code does, with the numbers the
code uses. Links point at the files; paths are relative to this folder.

## 1. Overview and layers

| Layer | Code | What it is |
|---|---|---|
| Agent runtime | installed in `~/.dealora/hermes` | Hermes Agent v0.23.5 (MIT), unmodified, at the commit in [`workbench/HERMES_REF`](../workbench/HERMES_REF). It owns the agent loop, model calls, tools, sessions, sub-agents, cron jobs, webhooks, command approvals and the gateway process. |
| Plugin | [`plugin/dealora/`](../plugin/dealora) | 20 tools, 9 hooks, 2 middlewares, 24 RPC methods and a scheduler thread, registered in [`__init__.py`](../plugin/dealora/__init__.py). Business and operations state live in one SQLite file. |
| Employee | [`employee/`](../employee) | Her job description, nine skills and company notes, rendered from a company profile by [`onboard.py`](../employee/onboard.py). [`setup.sh`](../employee/setup.sh) configures the runtime profile she lives in. |
| Synthetic Market | [`simulator/`](../simulator) | Hidden buyer personas that answer her emails through a signed webhook. |
| Workbench | [`workbench/`](../workbench) | The boss's web app: an overlay and one patch over the desktop app in the runtime's repository, built at the same commit. |

```mermaid
flowchart LR
    boss(["Boss<br/>browser"])
    subgraph gw["Gateway process: the agent runtime"]
        direction TB
        web["Web app and WebSocket<br/>port 9120"]
        main["Main session<br/>Dora's one conversation"]
        subs["Sub-agents"]
        wh["Webhook listener<br/>127.0.0.1:8644"]
        subgraph plug["dealora plugin"]
            hooks["9 hooks, 2 middlewares<br/>Job Governor, guards, Purpose Channel"]
            sched["Scheduler thread<br/>tick every 10 s"]
            tools["20 business tools"]
            rpc["24 RPC methods"]
        end
    end
    db[("dealora.db<br/>business and operations")]
    state[("state.db<br/>sessions and admissions")]
    sim["Buyer simulator<br/>run by the runtime's cron every minute"]
    llm(["Model provider"])
    boss <--> web
    web -->|conversation| main
    web -->|plugin.dealora.*| rpc
    sched -->|one event with a delivery id| main
    sched -.->|admissions, cost| state
    main -->|delegate_task| hooks -->|allowed hand-off| subs
    main & subs --> tools
    tools & rpc & sched & sim <--> db
    sim -->|signed POST| wh -->|pre_gateway_dispatch| hooks
    main & subs & sim -.-> llm
```

**One scheduler.** The runtime loads the plugin in other commands too (`chat`, `cron`, `gateway status`). The
scheduler thread starts only under `gateway run`, holding an exclusive `flock` on `plugin-data/dealora/scheduler.lock`
([`scheduler.start`](../plugin/dealora/scheduler.py)). The middlewares need `register_middleware` and `purpose_field`.

**Hooks.** The runtime calls them; Dealora decides what happens there ([`hooks.py`](../plugin/dealora/hooks.py)):

| Hook | What Dealora does there |
|---|---|
| `pre_gateway_dispatch` | Turns a reply webhook into a `reply` event and tells the runtime to skip the message. |
| `pre_llm_call` | Main session: classifies the turn (event, boss, helper result, other), marks its event running, records the turn, returns the status note. A helper's first turn: returns its ground rules and skill. |
| `post_llm_call` | Finds the boss's interjections in the turn that just ran. |
| `pre_tool_call` | Blocks Dora-only tools in helpers, applies the guards, runs the Job Governor on `delegate_task`. |
| `post_tool_call` | Records a hand-off's dispatch id, the companies a call touched, the cards to show. |
| `transform_llm_output` | Main session: replaces internal ids in her reply and appends cards. |
| `on_session_end` | Closes the turn, settles or retries its event, raises follow-up events, checks next steps. |
| `subagent_start`, `subagent_stop` | Link a helper's session to its work order; file the result. |

The 20 [tools](../plugin/dealora/tools.py) are `company_add/update/get/list`, `email_send/inbox/thread/mark_handled`,
`agenda_add/cancel/reschedule/list`, `decision_ask/resolve/list`, `report_to_boss`, `answer_later`,
`work_order_list/get` and `worklog_get`. Their schemas, the event texts, the job description and the skills are
written in Chinese for the model. What the boss reads follows the `language` setting: `zh-hant` (default), `zh`, `en`.

The runtime internals the plugin depends on are kept in [`hermes_bridge.py`](../plugin/dealora/hermes_bridge.py):
the Bot Chat delivery function, three tables of the runtime's `state.db` (opened read-only), its time-zone function
and the `sessions discard` command. They are imported inside functions, so the plugin loads without the runtime.

## 2. Life of a buyer reply

```mermaid
sequenceDiagram
    autonumber
    participant Sim as Buyer simulator
    participant DB as dealora.db
    participant GW as Runtime gateway
    participant PL as dealora plugin
    participant Dora as Main session
    participant WB as Workbench
    Sim->>DB: sees Dora's email, decides reply or ignore, reply due in 10 to 120 min
    Note over Sim,DB: a later one-minute pass, after the due time
    Sim->>DB: stores the model-written reply as unread inbound mail
    Sim->>GW: POST to the reply route, HMAC-SHA256 signature, X-Request-ID
    GW->>PL: pre_gateway_dispatch with DEALORA_EMAIL_REPLY email_id=N
    PL->>DB: cancels open follow-ups, moves the stage to replied, queues a reply event
    PL-->>GW: skip, the webhook itself starts no turn
    PL->>DB: next scheduler tick, nothing in flight, takes the top pending event
    PL->>GW: delivers to the Bot Chat with the event's delivery id
    GW->>Dora: a new turn, after any turn already running
    GW->>PL: pre_llm_call marks the event running and adds the status note
    Dora->>PL: email_thread, email_send, email_mark_handled, agenda_add
    PL->>DB: the reply goes in one write transaction, a new follow-up reminder is set
    GW->>PL: transform_llm_output replaces ids and appends cards
    GW->>PL: on_session_end settles the event and checks next steps with no grace
    WB->>PL: board RPC, every 4 s
    PL-->>WB: the new email, the stage, the cards
```

- The simulator ([`dealora_simulator_tick.py`](../employee/scripts/dealora_simulator_tick.py)) shares `dealora.db`
  with the plugin (SQLite in WAL mode, 15 s busy timeout). The route is `/p/<profile>/webhooks/<profile>-email-reply`
  on 127.0.0.1; the runtime checks the generic V2 signature (HMAC-SHA256 over `<timestamp>.<body>`, secret made by
  `openssl rand -hex 24` at setup) and drops a repeated `X-Request-ID` (`dealora-reply-<email id>`).
- A reply is urgent: it waits for a Dealora event already in flight, not for the conversation to be idle. If the POST
  fails, nothing retries it and no event is raised; the reply stays unread, counted in her status note and the board.

## 3. Event Spine

The conversation is one runtime session, the Bot Chat, that lives for weeks and runs one turn at a time. Triggers
arrive concurrently, a crash can land between "handed over" and "recorded", and feeding an event twice can mean two
emails. [`inbox.py`](../plugin/dealora/inbox.py) defines the events; [`scheduler.py`](../plugin/dealora/scheduler.py)
feeds them.

Not every trigger is an event. The boss's messages and helpers' results enter the conversation through the
runtime's own admission queue. The scheduler reads that queue: while it holds anything queued or running for the
main session (`main_busy`), routine events wait.

| Kind | Priority | Class | Raised by | She is asked to |
|---|---|---|---|---|
| `steer_resume` | 0 | urgent, fed at the cap | turn end: the boss interjected in a turn opened by an event or a helper result, she answered, and the turn ended without another tool call | finish the interrupted work, or say it is done |
| `boss_followup` | 1 | urgent, fed at the cap | turn end: an open boss question without an event; boot: a boss turn cut by a restart | answer the boss now |
| `onboarding` | 5 | urgent | defined, but no shipped code raises it; while one is open, due reminders are held | take stock |
| `reply` | 10 | urgent, fed at the cap | the reply webhook, or the `buyer_reply` RPC | handle it per `handle-reply`, record the intent, leave a next step |
| `worker_problem` | 20 | routine | boot (jobs cut by a restart); sweep (running over 45 min; failed or lost and unseen 5 min after finishing) | check each job, re-dispatch or say why not |
| `decision_due` | 30 | routine | tick: a decision past its deadline | act on her stated default, close it, notify the boss |
| `agenda_due` | 40 | routine | tick: due reminders, at most 5 per event | do, delegate, reschedule or cancel each |
| `missing_next_step` | 45 | routine | turn end and sweep: up to 8 companies without a next step | leave each a next step, or close it |
| `prospects_low` | 50 | routine | sweep: fewer than `low_water` (5) companies ready for a first email, no prospecting job running, none raised in 2 h | research or find companies |
| `daily_review` | 60 | routine, fed at the cap when idle | tick: the system's recurring review reminder is due (18:00 by default) | review the day, put tomorrow's top 3 to 5 on the agenda, report |
| `idle` | 90 | routine | tick: nothing queued or running for `idle_minutes` (60) since the last turn, idle event or start | find useful work, or answer 无事 ("nothing to do") |

Events with a dedupe key are stored once, ever (`INSERT OR IGNORE` on a unique column): `reply:<email>`,
`agenda:<ids>@<due>`, `review:<day>`, `decision:<id>`, `resume:<turn>`, `boss:<question>`, `onboarding`.

**Feeding** (`Engine.feed`, every tick):

1. If an event is `delivered` or `running`, stop: one Dealora event is in flight at a time.
2. Take the pending urgent event with the lowest priority number, oldest first.
3. If there is none and the main session is not busy, take a routine one the same way.
4. Drop a `worker_problem` whose jobs have all reached her already.
5. Hand it to the runtime's Bot Chat delivery. Admitted: `delivered`. Runtime not ready (queue full, draining,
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

Timers: the tick (heartbeat, lost turns, reconciliation, due reminders and decisions, idle check, feeding) runs every
10 s; spend is read every 60 s; the sweep (next steps, helpers, prospects) every 300 s; the worklog file every 600 s.

**At the daily cap** the urgent set narrows to `steer_resume`, `boss_followup` and `reply`, and the routine set to
`daily_review` once she is idle. Everything else stays queued until the date changes.

**With each turn** comes a status note ([`worklog.py`](../plugin/dealora/worklog.py)), appended by the runtime to the
turn's user message so the system prompt stays fixed: time, helpers running, events waiting, reminders, pipeline
counts, send window, open decisions and questions, spend against the cap, desk path, the boss's language, failed
events, scheduler problems.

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
- **What the system owns.** `email_send` cancels the company's open follow-up reminders and sets a new one at now plus
  `follow_up_hours` (72 by default; setup writes 3 for the simulated market) unless it is `demo_booked` or `closed`;
  after two follow-ups the reminder says to close if there is still no answer. A reply cancels open follow-ups;
  recording `unsubscribe` closes the company and cancels its reminders; `meeting_agreed` moves it to `demo_booked`.

**One first email.** [`Store.send_email`](../plugin/dealora/store.py) takes the write lock (`BEGIN IMMEDIATE`) before
it checks, so the check and the insert commit together. A second first email to a company, or a second reply to one
inbound email, raises `DuplicateEmail`, which the tool turns into an instruction naming the email already sent.
`do_not_contact` is checked in the same transaction. Follow-ups are not deduplicated.

## 5. Work orders and the Job Governor

The runtime runs sub-agents (`delegate_task`, asynchronous; setup allows 3 at once, 80 iterations each, 900 s without
activity). The Job Governor decides whether a hand-off may happen and what the helper is told
([`delegation.py`](../plugin/dealora/delegation.py)). It runs in `pre_tool_call`, after the Purpose Channel's
`tool_request` middleware, so the job's title and company are known. First match wins:

1. `list`, `steer` and `stop` pass.
2. Today's spend is at the cap: refused, `continue` included.
3. `max_workers` (3) jobs are running: refused, `continue` included. At its own limit the runtime would run the call
   synchronously inside her turn and block the conversation; this refusal comes first.
4. `continue` (a follow-up to a finished helper) passes, and its work order is reopened.
5. A call with no task passes; the runtime reports it.
6. More than one task in a call: refused, because a batch returns only when its slowest task finishes.
7. A `技能：<name>` (skill) line naming a skill with no `SKILL.md`: refused, with the list of skills.
8. Otherwise a work order `t_xxxxxxxx` is written, the goal is prefixed `[派工单 t_…]` (work order), and the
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

Only she talks to the boss ([`tools.py`](../plugin/dealora/tools.py), [`scrub.py`](../plugin/dealora/scrub.py)).

- **Her replies.** `transform_llm_output` (main session only) rewrites her final text: a job id becomes its title in
  「」, a company code its name; `id=N` notes and `#N` record numbers are dropped; the system's word for helpers becomes
  派出的工作 ("work handed out"). Code, links, email addresses and card directives are left alone. It then appends one
  paragraph per job dispatched, report filed and decision asked since her last reply (`::task{id="…"}`,
  `::report{id="…"}`, `::decision{id="…"}`). Reports and decisions are shown as she wrote them.
- **Reports.** `report_to_boss` takes a kind (`notice`, `completion`, `daily`, `weekly`), a one-line conclusion and a
  body. The [notifier](../plugin/dealora/notifier.py) has one channel, `workbench`: the stored report is the delivery.
- **Decisions.** `decision_ask` is refused unless it has a title, detail, at least two options, a recommendation, a
  default action, and exactly one of `deadline_at` or `deadline_in_hours`, not in the past (5 minutes of grace). A
  pending decision with the same title and company is not stored twice. Past its deadline it raises `decision_due`,
  which tells her to act on the default, close it with `decision_resolve` and send a notice. The boss answers in the
  workbench panel, which sends a message into her conversation (`About "<title>", my decision is: <option>`).
- **Deferred questions.** `answer_later` records the boss's question (one per turn). If she answered an interjection
  with a deferral ("稍等", "做完回你" and similar Chinese phrases) without calling it, the turn-end hook records it for
  her. At turn end every open question without an event gets a `boss_followup`.
- **Interjections.** Setup sets the runtime's `display.busy_input_mode` to `steer`: what the boss types while she
  works lands after her current tool call, without stopping the turn. Dealora finds those messages in the turn and
  raises `steer_resume` when the interrupted work may be unfinished.

## 8. Spend Governor and guardrails

**Spend.** Once a minute the scheduler sums the runtime's `estimated_cost_usd` over all sessions in the profile's
`state.db`. The first reading of a local day is its baseline (the lower of the previous day's last reading and the
current total); a total that drops (sessions pruned) lowers the baseline, so a day's spend never goes down. Spend in
CNY is the difference times `usd_cny` (7.2); the day is capped when `daily_cap_cny` (10) is above 0 and reached.

At the cap the Job Governor refuses new helpers and `continue`, the feed narrows (section 3), and her status note says
so. Still getting through: buyer replies, her deferred answers to the boss and interrupted work; the daily review once
she is idle; the boss's own messages, which never pass the queue; results of helpers dispatched before the cap, and
the turns they open; every tool and model call inside those turns. The cap gates new work, not work in progress, and
the reading is once a minute. The simulator's model calls are direct HTTP requests and are not counted.

**Guardrails** ([`guards.py`](../plugin/dealora/guards.py)). In `pre_tool_call`, in order: a helper calling a
Dora-only tool or `delegate_task` is blocked; then the guards; then the Job Governor. The guards apply to everyone:

| Check | Tools | Refused |
|---|---|---|
| Text of the call | `terminal` (command, workdir), `execute_code`, `browser_exec`, `process_manage` | `dealora.db` or `plugin-data/dealora`; `state.db`, `kanban.db`; the word `hermes` (the runtime's command line); `.env`, `auth.json`, `webhook-secret`, `gateway.sock` |
| Path argument | `read_file`, `write_file`, `patch`, `search_files` | a protected file name anywhere in the path; anything under `plugin-data`; a search rooted at or above the profile home |

Each refusal goes to `plugin-data/dealora/blocked.jsonl` (time, tool, helper or not, session, reason, arguments cut
to 500 characters). It is a pattern check on the call's text and paths, not a sandbox: it stops the direct routes,
and a command that never spells out a protected name is not caught. If the guard check itself raises, the call is
refused and logged like any other refusal. If the rest of the hook raises (the helper rule, the Job Governor), the
call goes through and the error is logged, so a bug there cannot stop all her work.

Setup sets the runtime's command approvals to `manual` with a 30 s timeout, after which the runtime refuses. The
workbench's product shell answers every approval request with "deny" as it arrives
([`decline-approvals.ts`](../workbench/src/app/product/decline-approvals.ts)), so in the product a flagged command is
refused at once. The tools enforce the rest: the send window (`business_hours` is Monday to Friday, 9:00 to 18:00 on
her clock), `do_not_contact`, a contact address before sending, reminders not in the past, and the daily review
reminder cannot be cancelled.

## 9. Recovery and self-check

**At every gateway start**, in the scheduler thread (`Engine.boot`):

1. **Self-check.** The bridge confirms the three Bot Chat delivery functions, the time-zone function and, if
   `state.db` exists, the columns it reads in `session_admissions`, `sessions` and `messages`. On any problem each
   tick writes the heartbeat and returns, feeding nothing; the problem shows in her status note, the `health` and
   `overview` RPCs, `dealora status`, and `dealora doctor`, which counts it as a problem. It runs once per start and does not cover `sessions discard`, hook arguments or the shape of
   delegation results.
2. **The cut turn**, left open by the dead process: a boss turn becomes a recorded question plus a `boss_followup`; a
   turn that carried helper results becomes a `worker_problem`; an event turn is left to reconciliation.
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
| a helper finishing and her reading the result | `worker_problem` at boot |
| the boss's message and her answer | recorded as a question, answered via `boss_followup` |

`on_session_end` restarts the scheduler thread if it died. `dealora start` runs the gateway in a loop that restarts it
5 s after any exit ([`run_gateway.sh`](../employee/scripts/run_gateway.sh)); Docker uses `restart: unless-stopped`.
The workbench calls the employee alive while the heartbeat is under 60 s old.

## 10. Data model

One file, `<profile>/plugin-data/dealora/dealora.db`, shared by the plugin, the simulator, the RPC and the status
scripts ([`store.py`](../plugin/dealora/store.py), [`ops_store.py`](../plugin/dealora/ops_store.py)). Schema version
3; later columns are added in place. Timestamps are ISO-8601 with an offset in the employee's time zone, so comparing
them as text compares times; when the zone changes, stored timestamps are rewritten into the new zone first.

| Table | One row is |
|---|---|
| `meta` | a key and value: instance id, time zone, stored settings, heartbeat, nudge counts, problems |
| `companies` | a prospect: stage (`new` to `closed`, or `parked`), fit, need and evidence, contact, `do_not_contact`, last intent, next action |
| `company_events` | an entry in a company's history: added, updated, stage, email out or in, next step, note |
| `emails` | an email, out or in: kind (`first`, `follow_up`, `reply`), thread link, status, the intent she recorded |
| `inbox` | an event: kind, priority, dedupe key, body, status, attempts, delivery id, turn |
| `agenda` | a reminder: kind (`follow_up`, `next_step`, `reminder`, `recurring`), due time, suggested skill, status, carrying event |
| `work_orders` | a job for a helper: brief, title, company, skill, status and reason, dispatch and session ids, result, tool history |
| `decisions` | a question to the boss: options, recommendation, deadline, default, answer, source (`dora` or `system`) |
| `reports` | a report: kind, conclusion, body, company, job, channels it went out on |
| `boss_questions` | a question she put off: source (`tool` or `detected`), its follow-up event |
| `turns` | a main-session turn: origin (`event`, `boss`, `worker_result`, `other`), outcome, interjected, companies touched |
| `spend_days` | a local day: baseline and latest cost in USD, when the cap was hit |
| `sim_personas` | the simulator's hidden persona and first reaction for one company |
| `sim_queue` | the simulator's decision for one outbound email: reply or ignore, due time, status |
| `company_tasks`, `scheduled_cards`, `card_sessions` | an earlier design's task-board links; no longer written |

Beside it: `scheduler.lock`, `blocked.jsonl`, `webhook-secret`, `webhook.json` (the reply URL) and `simulator.log`.
The worklog is a Markdown file per day on her desk, `desk/worklog/<day>.md`.

## 11. The employee

**Job description.** [`employee/SOUL.md`](../employee/SOUL.md) becomes the profile's `SOUL.md`: who she is, what she
sells and to whom, her goal, how she works (she thinks and decides, helpers execute; one event per turn; every company
keeps a next step), research, email rules, talking to the boss (purpose lines, four report kinds, decisions in four
parts, interjections, `answer_later`), and her bottom lines. She reads and answers replies herself; research, finding
companies and contacts, first emails and due follow-ups go to helpers.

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

**Rendering** ([`onboard.py`](../employee/onboard.py)). `ask` interviews the boss (11 questions; company name, what it
sells, its customers and its region are required) and writes `<profile>/employee/company.json`. `render` fills
`{{dotted.key}}` placeholders from, strongest first, the answers, the matching region pack and built-in defaults. A
value may hold placeholders (nesting deeper than 8 is an error). A key nobody defines, or one that names a group, stops
the render. A preset ([`employee/presets/dealora`](../employee/presets/dealora)) brings its own answers and may
replace `SOUL.md`, a skill folder or the knowledge folder whole, byte for byte.

Outputs go to the profile: `SOUL.md`, `employee/skills/<skill>/SKILL.md` and `desk/knowledge/`, each recorded with its
SHA-256 in `employee/rendered.json`. On the next render a file that no longer matches its record is kept and the new
version goes to `employee/pending/` (emptied at each render). `--force` copies the edited file to
`employee/backup/<stamp>/` and replaces it; a file in the way the first time is backed up the same way. A file no
longer part of the employee is deleted unless it was changed.

**Region packs.** `employee/regions/<name>/region.json` lists the region names it matches and its defaults; each
Markdown file fills the skill slot of the same name. There is one pack, Hong Kong: time zone `Asia/Hong_Kong`, an
email-language rule, and slots for `find_companies`, `market_research` and `research_company`.

**Setup** ([`setup.sh`](../employee/setup.sh)) only writes configuration; it does not start the gateway:

| Area | What it writes |
|---|---|
| Employee files | the profile; `ask` and `render`; desk folders; the plugin linked into the profile and enabled |
| Identity and model | time zone, sender, boss language, `skills.external_dirs`; DeepSeek `deepseek-flash` with reasoning shown; `DEEPSEEK_API_KEY` in the profile's `.env` (mode 600) |
| Conversation and helpers | `sessions.orphan_end_grace_s` 0, compaction at 120,000 tokens, tool search off, busy input as steer; helpers 3 at once, 80 iterations, 900 s |
| Runtime features off | the `kanban`, `cronjob` and `clarify` toolsets (the agenda, the inbox and `decision_ask` replace them); background review, memory and skill nudges, the curator |
| Safety | approvals `manual` with a 30 s timeout; gateway injection allowed for the plugin |
| Plugin settings | `follow_up_hours` 3, `send_window` always, `idle_minutes` 60, `daily_cap_cny` 10, `usd_cny` 7.2, `low_water` 5, `max_workers` 3 |
| Market, webhook, web app | the simulator script and its one-minute cron job; the reply route and its secret, `webhook.json`; `webapp.enabled`, with port, host and public URL when given |

The model and plugin settings are written on a profile's first setup and afterwards only when unset, so tuned values
survive a re-run. Last, setup asks each continuing conversation to rebuild its instructions on its next turn.

## 12. Synthetic Market

[`buyer_sim.py`](../simulator/buyer_sim.py) plays every recipient. Each pass decides on new outbound mail and delivers
replies that are due. Personas and decisions sit in `sim_personas` and `sim_queue`, which the guards keep her out of.

1. **Persona.** The first email to a company draws a fixed reaction and asks the model for a persona built from her
   research on that company (name, website, industry, location, need, evidence).
2. **First reaction weights:** `no_reply` 0.60, `interested` 0.12, `timing` 0.08, `price` 0.07, `wrong_person` 0.05,
   `has_solution` 0.04, `unsubscribe` 0.04; `SIM_REACTIONS` overrides them. A comment in the code says these rates are
   far above real cold email on purpose, so every reply path is exercised.
3. **Decision per outbound email.** Four inbound emails from the company already: ignore. Nothing answered yet: a
   `no_reply` persona ignores it, except that a follow-up gets an answer 15% of the time; other personas answer with
   their reaction. After that, the stance follows the intent Dora recorded on the buyer's last email (else the
   persona's reaction): `unsubscribe` is ignored; `interested`, `question` or `meeting_agreed` agree to meet 70% of the
   time, else ask another question; `price` agrees 40%, declines 30%, ignores 30%; `wrong_person` is interested 50%,
   declines 20%, ignores 30%; anything else closes politely 30% and ignores 70%.
4. **Timing and text.** A reply is due a uniform 10 to 120 minutes later (`SIM_MIN_DELAY_MIN`, `SIM_MAX_DELAY_MIN`) and
   goes out on the first pass after that. The model (`deepseek-flash` by default, JSON output, temperature 0.9, three
   tries) gets the persona, the last 6 emails and the stance, and is told to write 20 to 90 words in the language of
   Dora's last email, with no meeting link. The reply is stored and announced by the signed webhook (section 2).

A person can play a buyer with `buyer_sim.py reply <company> <body>` or the `buyer_reply` RPC. Both refuse an empty
body, answer Dora's latest email with one "Re:" in the subject, and call off the simulated buyer's own reply to that
email if it is still waiting for its time. `buyer_sim.py status` lists the schedule.

## 13. Workbench

The workbench is the desktop app from the runtime's repository with the developer chrome replaced by a boss's desk
([`workbench/README.md`](../workbench/README.md)).

- **Overlay.** [`workbench/src/`](../workbench/src) mirrors upstream's `apps/desktop/src/`: the product shell
  (`app/product/`), the Dealora pane (`plugins/dealora/`), product wording and locale (`i18n/product-*`), and tests.
  It is 64 files and 8,504 lines; without its 14 test files, 50 files and 6,911 lines.
- **Patch.** [`hermes-desktop.patch`](../workbench/patches/hermes-desktop.patch) changes 45 upstream files in 130
  hunks: +588/−178 lines as `git apply --numstat` counts them, +537/−173 without blank lines. Most changes read one
  function, `isProductShell()`: true for the main window unless this browser switched to the developer view
  (`Ctrl+Alt+Shift+D`, which reloads the page). Eleven files change regardless of it, mostly naming: page title,
  wordmark, boot-failure text, the name of upstream's light desktop variant, build configuration, a layout preset.
  [`HERMES_REF`](../workbench/HERMES_REF) is the upstream commit for both the runtime install and the build.

| Script | What it does |
|---|---|
| [`get.sh`](../workbench/scripts/get.sh) | Puts a bundle in `workbench/dist`. One already there is kept if it is this release's, or if the checkout is not a release. Otherwise: the release's `dealora-workbench-<tag>.tar.gz` when nothing under `workbench/` changed since the tag, else a build (`--build` forces one). `DEALORA_WORKBENCH_TARBALL` supplies a bundle. |
| [`build.sh`](../workbench/scripts/build.sh) | Sparse checkout at `HERMES_REF` into `workbench/.build/hermes`, `src/` copied over `apps/desktop/src`, the patch applied, the upstream web build, output to `workbench/dist`. `--test` adds the type check and our tests. Needs Node.js 26+ and pnpm 12. |
| [`sync-from-fork.sh`](../workbench/scripts/sync-from-fork.sh), [`sync-to-fork.sh`](../workbench/scripts/sync-to-fork.sh) | Move committed work between this folder and a full upstream checkout. |

**Data.** The gateway serves `workbench/dist` (`HERMES_WEBAPP_DIST`). The conversation uses the runtime's own session
protocol. Everything else is plugin RPC over the gateway's WebSocket, `plugin.dealora.<method>` routed to the
employee's profile, polled (the board every 4 s, a running job every 3 s). The 24 methods
([`rpc.py`](../plugin/dealora/rpc.py)):

| Area | Methods |
|---|---|
| Overview, records | `overview`, `board`, `health`, `context`, `materials`, `companies`, `company`, `emails`, `email`, `tasks`, `inbox`, `events` |
| Jobs, boss, logs | `job`, `job_card`, `purposes`, `decisions`, `decision`, `reports`, `report`, `worklog`, `day_log` |
| Settings and play | `settings`, `settings_set`, `buyer_reply` |

`settings_set` accepts a known language and an `HH:MM` review time, and moves the daily review reminder. The window
follows the plugin's `language` setting; the browser's stored copy decides only the first paint, and falls back to
the browser's own language.

## 14. Running it

Details: [deployment](deployment.md), [configuration](configuration.md).

| Path | What |
|---|---|
| `~/.dealora/dealora` | this repository (a clone you install from is used in place instead) |
| `~/.dealora/hermes` | the runtime at `HERMES_REF`, its data, the runner's PID file and `logs/` |
| `~/.dealora/hermes/profiles/dora` | the employee: company profile, `SOUL.md`, skills, desk, `.env`, `plugin-data/dealora/` |
| `~/.dealora/dealora.env`, `~/.local/bin/dealora` | which runtime home and profile the command uses; the command itself |

| Command ([`bin/dealora`](../bin/dealora)) | Does |
|---|---|
| `setup` | runs `employee/setup.sh` (`--again`, `--preset`, `--set`, `--yes`, `--force`, `--no-key`) |
| `start` | runs the gateway loop in the background, waits up to 90 s for the web app, then `open` |
| `open [--print]` | a one-use sign-in link, valid once within a minute |
| `status` | today's work, spend, pipeline, unread replies and open decisions, the heartbeat, and anything that stops her being fed, read from `dealora.db` |
| `logs [-f]`, `doctor` | gateway and simulator logs; checks the installation step by step |
| `stop`, `restart` | stop the runner; stop and start |
| `hermes ARGS` | the runtime's own command line for this installation |
| `uninstall [--yes]` | stops her and deletes `~/.dealora` |

`--hermes-home` and `--profile` (default `dora`) point the command at another installation or profile. **Ports:**
workbench 9120, reply webhook 8644 on 127.0.0.1 only; next to an existing `~/.hermes` the installer starts from 9130
and 8654, takes the first free port upward, and later runs keep what was set.

**Docker.** The runtime's official image at the pinned version, with this repository in `/opt/dealora` and her data in
the `dealora-data` volume at `/opt/data`. The web app listens on all interfaces inside the container, is published on
the host's 127.0.0.1:9120 only, and sits behind basic auth (user `boss`, `DEALORA_PASSWORD`).

**CI** ([`ci.yml`](../.github/workflows/ci.yml)): plugin and simulator tests on Python 3.11, onboarding on 3.9 and 3.13;
shellcheck; the workbench built from source with `--test`; `install.sh` on Ubuntu and macOS without a key (start,
sign-in link, page title, `doctor` showing only the missing key, a second install in place); the Docker image built,
set up, and answering 200 with the password and 401 without. Release tags attach the workbench bundle to a release.

## 15. Testing

337 tests: 253 in Python and 84 in TypeScript. The Python suites need neither the runtime
nor the network.

| Suite | Command | Tests |
|---|---|---|
| Plugin | `cd plugin && uv run --no-project --with pytest --with pyyaml python -m pytest -q dealora/tests` | 203, in 13 files |
| Employee scripts, simulator | `uv run --no-project --with pytest python -m pytest -q employee/tests simulator/tests` | 27 + 23 |
| Workbench | `workbench/scripts/build.sh --test` (type check, then `vitest run --project ui` on our files) | 84 cases, in 14 files |

The plugin suite drives the scheduler with a fake runtime bridge and a fake clock (`test_scheduler.py`), on a Hong Kong
clock by default (`conftest.py`). `test_contract.py` checks that the `board` RPC still answers in the shape of the
fixture ([`board.json`](../workbench/src/app/product/contract/board.json)) that `contract.test.tsx` renders, so a
change one side did not follow fails a suite. The largest files are `test_guards.py` (48), `test_hooks.py` (30),
`test_scheduler.py` (25), `product.test.ts` (21) and `steps.test.ts` (13).
