<div align="center">
  <h1><sub><img src="docs/images/logo.svg" alt="" width="36" height="36"></sub> Dealora</h1>
  <h2>A sales employee who works 24 hours a day.</h2>
  <h3>She finds the companies that need what you sell, researches them and writes to them,<br>books the meeting and brings it to you. Then she goes after the next one.</h3>
  <p>Open source. She runs on your computer, writes from your mailbox and thinks with the model you choose.</p>
  <p>
    <a href="https://dealora-ai.xyz">Website</a> ·
    <a href="#what-she-does">What she does</a> ·
    <a href="#her-workbench">Her workbench</a> ·
    <a href="#quick-start">Quick start</a> ·
    <a href="#how-it-works">How it works</a> ·
    <a href="#engineering-highlights">Engineering</a> ·
    <a href="#community">Community</a>
  </p>
  <p><sub><strong>English</strong> · <a href="README.zh-CN.md">简体中文</a></sub></p>
  <p>
    <a href="https://github.com/Leonxu6/dealora/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/Leonxu6/dealora/actions/workflows/ci.yml/badge.svg"></a>
    <a href="https://github.com/Leonxu6/dealora/releases"><img alt="Release" src="https://img.shields.io/github/v/release/Leonxu6/dealora?include_prereleases&labelColor=27272a&color=4f46e5"></a>
    <a href="LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-52525b?labelColor=27272a"></a>
    <a href="https://chat.whatsapp.com/CwvYfulp3Fd4Ucwm2PstLZ"><img alt="Chat on WhatsApp" src="https://img.shields.io/badge/chat-WhatsApp-25d366?labelColor=27272a&logo=whatsapp&logoColor=white"></a>
    <img alt="Runs on macOS, Linux, Windows and Docker" src="https://img.shields.io/badge/runs%20on-macOS%20·%20Linux%20·%20Windows%20·%20Docker-52525b?labelColor=27272a">
  </p>
  <br>
</div>

<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/images/tour-still.png">
    <img src="docs/images/tour.gif" alt="Her workbench in a real test run, seven screens: at 23:39 the customer list is empty and she sends three helpers to find companies; her research notes on a hotel; at 23:43 a buyer agrees to meet and she asks the boss to confirm and send the invite; the bakery's record, marked meeting booked; the buyer's email; at 06:09 she checks the next three hotels and schedules seventeen emails; her log for the day" width="100%">
  </picture><br>
  <sub>Her workbench through one night of a real test run, from an empty customer list at 23:39 to the next morning's work.<br>The businesses' names and details are changed, and her records are translated from Chinese. The test had her sending hours switched off.</sub>
</p>

<p align="center">
  <a href="#quick-start"><img src="https://img.shields.io/badge/Quick%20start-4f46e5?style=for-the-badge" alt="Quick start" height="28"></a>
  <a href="https://dealora-ai.xyz"><img src="https://img.shields.io/badge/Website-27272a?style=for-the-badge" alt="Website" height="28"></a>
  <a href="https://github.com/Leonxu6/dealora/releases/latest"><img src="https://img.shields.io/badge/What's%20new%20in%20v0.2-27272a?style=for-the-badge" alt="What's new in v0.2" height="28"></a>
</p>

## A digital employee, not an agent you operate

An agent waits for your prompt, does what it is told and stops. Dora has a job instead: bring you meetings
with buyers. She plans her own work toward it and keeps at it day and night, whether or not you are at your
desk.

- **She works while you are away.** She keeps her own agenda, and when an hour passes with nothing on it, she
  looks for useful work herself. Replies are read as they arrive, day or night; what she writes at night
  waits for working hours.
- **She finishes the job.** When a buyer agrees to a time, she records it, tells you, and asks you to confirm
  and send the invite from your calendar (she cannot see your calendar).
- **Then she goes after the next one.** A booked meeting does not end her day: she goes back to her list and
  moves every other company a step forward.
- **When the list runs low, she goes looking.** With fewer than five companies ready for a first email, she
  sends helpers out, up to three at a time, to research the ones waiting or to find new ones. She looks for
  companies with a reason to buy now: a new branch, a job ad for a buyer, a new product line.
- **She comes to you only with what is yours to decide.** Price, samples, anything she cannot do herself: a
  question with her recommendation, in the workbench and on your phone.

## What she does

Five moments from the run above.

### She finds customers, even from an empty list

The customer list was empty, so she split the market three ways (independent cafés, bakeries and dessert
shops, hotels and restaurants) and sent a helper after each. Every helper was back within two minutes.

<p align="center">
  <img src="docs/images/feature-finds.png" alt="Her conversation at 23:39: the customer list is empty, so she sends one helper after independent cafés, one after bakeries and dessert shops and one after hotels and restaurants; each comes back done in two minutes" width="720">
</p>

### She researches what each one needs

Before she writes, she studies the company: who decides the buying, what they use now, how much they need.
Each finding carries its evidence; what she inferred is marked as inferred, and what she could not find, she
says.

<p align="center">
  <img src="docs/images/feature-research.png" alt="Her research notes on a hotel: where the buying is decided, with the evidence and her judgement, marked as an inference; what beans they use now, which she could not find, and the spending habit she found instead" width="600">
</p>

### She writes from your mailbox and reads every reply

Each first email is written for one company, in your name, from your own mailbox: Gmail, QQ Mail, 163, your
company's mail server and most others ([which ones](#faq)). Here a buyer answers hers: samples, a price, and a
time to meet.

<p align="center">
  <img src="docs/images/feature-email.png" alt="A buyer's reply as she sees it: three shops, about 15 kg of beans a week, a supplier who has been late twice; could she send samples, what are the price range and the minimum order; next Wednesday at 3 pm works for a call. Her first email is quoted below" width="600">
</p>

### She books the meeting and brings it to you

The buyer offered Wednesday at 3 pm. She noted the time, marked the bakery "meeting booked", scheduled her
preparation, and brought it to you: confirm, and send the invite from your calendar. Samples and price are
yours to decide, so they came as a separate question.

<p align="center">
  <img src="docs/images/feature-booked.png" alt="She reports that the buyer agreed to meet and that samples and the quote are with the boss; she has scheduled the preparation; a decision card asks the boss to confirm Wednesday 16 December at 15:00 and send the calendar invite, with three options and her recommendation" width="720">
</p>

### Then she goes after the next one

At 06:09 nobody had asked her anything. Before the buyers' working day she checked the three hotels due the
day after tomorrow, found that two of them share an owner, changed the order she will write to them in, and
scheduled next week's emails: seventeen of them.

<p align="center">
  <img src="docs/images/feature-next.png" alt="At 06:09 she checks three hotels ahead of time, finds that two share an owner and one purchasing system, moves one hotel's email after the other's, and schedules seventeen emails for next week" width="720">
</p>

## On your phone

Ask her anything on Telegram, or on WhatsApp from a spare number. Every decision comes with a button per
option; a notice comes when a buyer is interested or something breaks, and so do her daily and weekly reports.

<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/images/telegram-still.png">
    <img src="docs/images/telegram.gif" alt="Telegram on a phone: the boss asks Dora which lead is the hottest and she answers from her records; then the boss sends /decisions, she lays out a decision with three options and her recommendation, and the boss taps the first option" width="420">
  </picture><br>
  <sub>A real test run on Telegram: the waits are cut, and the businesses' names are changed.</sub>
</p>

## Through the night

<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/images/night-shift-still.png">
    <img src="docs/images/night-shift.gif" alt="A pixel-art office through one night: Dora finds companies and researches one, writes to it and to five others, reads a reply at 2 a.m. and prepares her answer, leaves one decision for the boss, and when working hours start sends everything she prepared" width="666">
  </picture><br>
  <sub>One night in her office, as an illustration, sped up; the company in it is made up.<br>What she writes at night waits for working hours: nothing goes out before 9:00.</sub>
</p>

## Her workbench

One conversation with her on the left; on the right, everything she is doing, panel by panel.

<table>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/images/panel-decisions.png"><img src="docs/images/panel-decisions.png" alt="Waiting for your decision: one question, the deadline, her recommendation and three options" width="100%"></a><br>
      <b>Waiting for your decision.</b> What only you can decide, with her recommendation, the deadline and what she will do if you say nothing.
    </td>
    <td width="50%" valign="top">
      <a href="docs/images/panel-tasks.png"><img src="docs/images/panel-tasks.png" alt="Tasks: nothing in progress, 44 coming up, each with its time and what it is for" width="100%"></a><br>
      <b>Tasks.</b> Her agenda, which she keeps herself: what is running, what comes next and when, what is done.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/images/panel-customers.png"><img src="docs/images/panel-customers.png" alt="Customers: 58 companies, filtered by stage: researched, contact needed, meeting booked, on hold, closed" width="100%"></a><br>
      <b>Customers.</b> Every company she has found, by stage, from "researched" to "meeting booked".
    </td>
    <td width="50%" valign="top">
      <a href="docs/images/panel-emails.png"><img src="docs/images/panel-emails.png" alt="Emails: every email in and out with the bakery, newest first: the quote and the replies" width="100%"></a><br>
      <b>Emails.</b> Every email in and out, with the bounces and the replies you wrote yourself.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/images/panel-record.png"><img src="docs/images/panel-record.png" alt="The bakery's record: meeting booked; industry, location, fit, need, evidence, contact and source; her next steps, each with its time" width="100%"></a><br>
      <b>A customer's record.</b> What she knows about one company and how she knows it, her next steps for it, her research notes, the emails and the history.
    </td>
    <td width="50%" valign="top">
      <a href="docs/images/panel-log.png"><img src="docs/images/panel-log.png" alt="Log: today's numbers (new customers, researched, emails sent, replies, meetings booked, jobs done) and every step of her day" width="100%"></a><br>
      <b>Log.</b> Her day in numbers, and every step of it.
    </td>
  </tr>
</table>

## The website

<p align="center">
  <a href="https://dealora-ai.xyz"><img src="docs/images/website.png" alt="The home page of dealora-ai.xyz: You clocked out. She's just getting started." width="100%"></a><br>
  <sub><a href="https://dealora-ai.xyz">dealora-ai.xyz</a>: her day, her phone, a recording of her at work and your controls, for anyone who would rather not read a README.</sub>
</p>

## What you get

- **An employee for your company, from one interview.** What you sell, who buys it, where, what she may
  truthfully claim, what she says about price, the first step a buyer should agree to, and who you are: her
  emails carry your name, your title and your signature. Her job description, her nine skills and her
  company notes are written from your answers.
- **A sales method she works by**, as nine skills: plan the work, find companies by need, research a market,
  research a company with evidence, find the right contact, write a first email, handle a reply, follow up,
  review the day.
- **Your mailbox, handled with care.** She sends over SMTP and reads over IMAP. Her emails are plain text,
  in the right thread, sent on working days from 9:00 to 18:00 on her clock, at most 30 first emails a day
  (follow-ups and replies are not counted), with a follow-up after three working days without an answer. A
  bounce sends the company back to "find a contact", a request to stop writing is honoured for good, and a
  buyer you have already answered yourself is not answered twice. Other mail is passed over: never kept,
  never shown to her, and nothing in your mailbox is marked as read.
- **She reaches you on your phone,** on Telegram, or on WhatsApp from a spare number: every decision, with a
  button (or a number) per option; a notice when a buyer is interested or something breaks; the daily and
  weekly report. Write to her there as you would in the workbench, or send `/status`, `/today`,
  `/decisions`, `/pause` or `/resume`.
- **A workbench for the boss.** One conversation with her; her jobs as they run, in plain words; prospects,
  every email in and out, decisions and her daily log. In English, 简体中文 or 繁體中文.
- **The model you choose.** DeepSeek, Qwen, Kimi, GLM, MiniMax, OpenAI, Anthropic, Gemini, OpenRouter, or
  any other OpenAI-compatible API (Doubao, SiliconFlow, a local Ollama…). Setup checks the key with the
  provider before she starts.
- **A daily budget,** in yuan, Hong Kong dollars or US dollars. Every model call is priced, model by model:
  hers, her helpers' and the runtime's own background work. Past the cap no new helpers go out, and only
  buyers, you and her daily review still get through.
- **One command to install**, on macOS, Linux and Windows, with a setup wizard in three languages; Docker for
  servers. She can start by herself when you log in.

## Quick start

You need an API key for the model she thinks with (any of the providers above), and a mailbox she can write
from, with the password that mailbox gives mail programs: Gmail calls it an app password, QQ Mail an
authorisation code (授权码). Setup says how to get it.

On macOS or Linux, in Terminal:

```bash
curl -fsSL https://raw.githubusercontent.com/Leonxu6/dealora/main/install.sh | bash
```

On Windows 10 or 11, in PowerShell (no administrator rights needed):

```powershell
irm https://raw.githubusercontent.com/Leonxu6/dealora/main/install.ps1 | iex
```

The installer sets everything up in `~/.dealora` (on Windows, `%USERPROFILE%\.dealora`). On a Mac or on
Windows nothing needs installing first (a Mac without Apple's command line tools is asked to install them); on
Linux, git and curl. It asks your language first, lists what it is about to do, and shows each stage as one
line (the full output goes to `install.log` there). Its wizard then asks for her model, your mailbox, your
company and you, starts her and opens her workbench. Later, `dealora` on its own opens a menu of what you can
do, and `dealora help` lists every command. Or directly:

```bash
dealora open      # the workbench (a new one-use sign-in link each time)
dealora status    # what she did today, what she spent, what waits for you
dealora pause     # she sends nothing and starts nothing new, but still answers you (dealora resume)
dealora doctor    # check the installation, her model, her mailbox and your phone, step by step
dealora stop      # stop her; dealora start to start her again
```

Each part of the setup can be run again on its own: `dealora model`, `dealora mail`, `dealora telegram`,
`dealora whatsapp`. For researching mainland Chinese companies, `dealora doctor` also checks whether
`qcc.com`, `gsxt.gov.cn`, and `xiaohongshu.com` are reachable from this machine's network exit.

Docker (servers):

```bash
git clone https://github.com/Leonxu6/dealora && cd dealora
cp .env.example .env              # a DEALORA_PASSWORD for the workbench
docker compose run --rm setup     # the same wizard, in the terminal
docker compose up -d dealora      # http://localhost:9120
```

[Deployment](docs/deployment.md) · [Configuration](docs/configuration.md) · [Architecture](docs/architecture.md)

## How it works

```mermaid
flowchart LR
    boss(["You<br/>workbench · Telegram · WhatsApp"])
    subgraph dealora["Dealora"]
        direction LR
        spine["Event Spine<br/>one queue, fixed priorities"]
        dora["Dora<br/>one lifelong conversation"]
        gov["Job Governor"]
        helpers["Helpers<br/>research · contacts · writing"]
        records[("Records<br/>prospects · emails · agenda<br/>decisions · work orders")]
        mail["Mail<br/>SMTP out · IMAP in"]
    end
    mailbox[("Your mailbox")]
    boss <-- "reports · decisions · chat" --> dora
    spine -- "one event at a time" --> dora
    dora -- "delegates" --> gov --> helpers
    dora <--> records
    helpers <--> records
    records -- "emails out" --> mail
    mail -- "replies · bounces" --> spine
    mail <--> mailbox
    runtime["agent runtime"]
    dealora -.-> runtime
```

The box is what Dealora adds. The agent runtime underneath (Hermes Agent, MIT, unmodified) runs the model, the
tools, her conversation, the helpers themselves, and the Telegram and WhatsApp connections.

## Engineering highlights

Turning a chat model into someone who holds a job means solving problems a chatbot never meets. Each of these
is a real module you can read.

### Event Spine: an employee is woken by the world, not by a prompt

A language model acts only when spoken to. An employee is woken by everything: a buyer's reply at 2 a.m., a
helper finishing, a reminder coming due, the boss writing from a phone, or an hour of nothing. The
conversation is single-threaded and lives for weeks; events arrive concurrently; a crash can land between
"handed over" and "recorded"; and feeding one event twice means two emails.

What the system raises (a buyer's reply, a bounce, a reminder coming due, a deadline passing, a helper in
trouble, a prospect left without a next step, a quiet hour) becomes an event in one queue with fixed
priorities. Urgent ones (a buyer's reply, a message you sent from your phone, an answer she owes you, the
work you interrupted) go in as soon as nothing of ours is in flight, queuing behind her current turn; routine
ones wait until she is idle. Your messages in the workbench and her helpers' results come in through the
runtime directly, and routine events wait for them. Each hand-over carries an id derived from (instance,
event, attempt) that the runtime refuses to run twice, and every 10 seconds a reconciler checks in-flight
events against the runtime's own admission records: a turn that ended badly is retried with an instruction
to check what was already done; a turn lost in a crash is acknowledged so the conversation unblocks. →
[`scheduler.py`](plugin/dealora/scheduler.py) · [`inbox.py`](plugin/dealora/inbox.py)

### Next-Step Invariant: prompts suggest, invariants guarantee

"Always plan a follow-up" in a prompt works most of the time. Dealora makes it a rule the system checks: every
company she is working must have a next step (a reminder, a running job, a queued event or an open
decision). It is checked for the companies a turn touched the moment the turn ends, and for all of them every
five minutes. A company without one becomes an event for her; after two reminders it goes to you as a
decision.
The same idea guards email. The duplicate check and the insert share one SQLite write transaction, so two
helpers racing, or a re-fed event, still produce exactly one first email, and one answer to each reply. The
sending hours and the day's limit on first emails are checked by the tool that sends, not left to the
prompt. → [`scheduler.py`](plugin/dealora/scheduler.py) · [`store.py`](plugin/dealora/store.py) ·
[`tools.py`](plugin/dealora/tools.py)

### Job Governor: a sub-agent is a blank cheque

When she hands work to a helper, the call is intercepted before it runs. It is refused if it bundles several
jobs, if three helpers are already out, if it names a skill that does not exist, or if today's budget is
spent. Otherwise it becomes a work order: the helper gets its ground rules and the full text of the skill the
brief names, and must answer in a fixed format (a status and what it did, plus what it found, what it changed
and what it suggests next) that the runtime checks. Helpers cannot touch her agenda, ask you anything or send
out helpers of their own. A helper that runs long, fails or is lost in a restart becomes an event for her,
and results are filed against their work order.
→ [`delegation.py`](plugin/dealora/delegation.py) · [`hooks.py`](plugin/dealora/hooks.py)

### Purpose Channel: every step explains itself

You should see *"Checking whether the café is hiring baristas"*, not `web_search(...)`. The tool schemas the
model is offered gain a required `purpose` argument, which is stripped again before the tool runs, so no tool
ever knows it was there. The wording is written in your language and added identically to every request, so
the lines come back in your language and the provider's prompt cache keeps hitting. →
[`purpose.py`](plugin/dealora/purpose.py)

### Boss Protocol: you are never the bottleneck

What she writes to you in chat is cleaned before you see it: internal ids are taken out, and the reply carries
cards for the jobs she started, her reports and her questions. A question she puts to you is refused unless it
has at least two options, her recommendation, a deadline and the default she will act on if you stay silent.
When the deadline passes, she is told, and she acts on that default. On your phone each option is a button
(Telegram) or a number (WhatsApp), and your answer reaches her exactly as the workbench's card sends it. →
[`tools.py`](plugin/dealora/tools.py) · [`scrub.py`](plugin/dealora/scrub.py) ·
[`notifier.py`](plugin/dealora/notifier.py)

### Your mailbox: send with care, read only what is hers

Her emails go out from your mailbox, in your name, without asking you first, so the mail code is strict.
Every email carries the threading headers that keep a conversation together, and a follow-up goes into the
thread of her last email. A send that fails is recorded with its reason and told to her, never counted as
sent. A refused password stops all mail until you bind the mailbox again (providers lock a mailbox after
repeated failed sign-ins), and you are told once.

Of the new mail, only what belongs to her work is kept: replies to her emails (matched by their threading
headers) and mail from people at the companies she has written to. Everything else is passed over without
being stored or shown to her. Nothing is marked as read, and how far the mailbox has been checked is remembered by
message number, so a restart checks nothing twice. A bounce retires the address and sends the company back
to "find a contact". She also reads your Sent folder: when you answer a prospect from your own mail program,
she knows, and does not answer again. → [`mail/`](plugin/dealora/mail) · [`mailer.py`](plugin/dealora/mailer.py)

### Your phone, the same conversation

The runtime's own Telegram and WhatsApp connections receive your messages, and the plugin takes each one over
before the runtime acts on it: your words join her one conversation as an urgent event, so a phone never
starts a second Dora with half the context. The runtime's own commands (new conversation, change model…) are
refused there; `/status`, `/today` and `/decisions` are answered straight from her records. Her answer goes
back to the app you wrote from, and what fails to arrive is tried again for a day. →
[`phone.py`](plugin/dealora/phone.py) · [`telegram_bot.py`](plugin/dealora/telegram_bot.py) ·
[`whatsapp.py`](plugin/dealora/whatsapp.py)

### Recovery and self-check: failing loudly beats acting blind

On start the plugin checks the runtime interfaces and session-database columns its scheduler relies on. If
one is missing, the scheduler feeds her nothing rather than feed her blind, and `dealora doctor` says what is
wrong. A turn cut by a crash is acknowledged and its event retried; a message of yours that the crash cut off
is put back in front of her; work you interrupted by writing to her comes back as *"continue where you left
off"*.
→ [`hermes_bridge.py`](plugin/dealora/hermes_bridge.py)

### Spend Governor and guardrails

A daily budget in your currency. The runtime records the tokens of every model call: her turns, her helpers',
and its own background work, such as condensing her long conversation. It knows the prices of only a few
providers and counts the rest as free, so the plugin prices every call itself, model by model, from the
public [models.dev](https://models.dev) price list the runtime keeps (a price you type in setup wins), and
reads the total every minute. A model with no known price is held by a cap on tokens instead. Past the cap no
new helpers go out and the queue narrows to buyer replies, your messages and the daily review; work already
running may finish, so a day can close a little over. For her and every helper, a check at the tool boundary
refuses shell commands, code and file paths that reach the business database, the runtime's own databases,
its command line or secret files, and logs every refusal; if the check itself breaks, the call is refused
too. It is a pattern check, not a sandbox. Commands the runtime flags as dangerous are never run: the
workbench declines them on the spot. → [`spend.py`](plugin/dealora/spend.py) ·
[`guards.py`](plugin/dealora/guards.py)

### A sales method, compiled into skills

[Nine skills](employee/skills) turn a sales playbook into procedures she and her helpers follow: find companies by the need
they show, not by industry code; research with evidence and say where each fact came from; write in the
buyer's language with one ask; read a reply's intent and keep the thread going; review the day with the
evidence behind every lesson. Her [job description](employee/SOUL.md) reads like an employment contract:
identity, limits, and how to report to the boss. She writes to buyers as you, and promises nothing she
has not been given: a question only you can answer becomes a decision on your desk.

### One interview, one employee

[`wizard.py`](employee/wizard.py) asks the questions, in your language, and checks each answer that can be
checked on the spot: a model key with one call, a mailbox with a test email to itself, a Telegram bot with
your first message to it. [`onboard.py`](employee/onboard.py) then renders the job description, skills and
notes from your company profile, with a region pack for market-specific sources (Hong Kong is the first). A
placeholder nobody defines stops the render, so a typo never reaches her prompt; a file you or she edited is
never overwritten, and the new version waits in `employee/pending/` for you to compare.
[`setup.sh`](employee/setup.sh) then configures the whole employee in one idempotent pass.

### Workbench

A developer's agent app, turned into a boss's desk: 7,000 lines of product shell in 50 files (and 1,700 lines
of tests) over an open-source desktop app, plus a patch to 47 of its files (+687/−191 lines), almost all
behind one switch. The app upstream moves fast; moving to its next release is a rebase of one patch. →
[`workbench/`](workbench)

**By the numbers:** 20 tools · 9 lifecycle hooks · 2 middlewares · 23 workbench RPC methods ·
640 tests (533 Python, 94 TypeScript, 13 JavaScript).

## Cost and safety

- **Cost.** You pay your model's provider directly. The default daily cap is ¥10 (HK$10, or US$1.50 if you
  chose English); change it in setup or with one command ([configuration](docs/configuration.md#what-she-spends)).
  The amount is an estimate from public prices, so your provider's bill can differ a little.
- **Real email, in your name.** She writes without asking you first, within the hours and the daily limit
  above, and only to companies on her list. `dealora pause` (or `/pause` on your phone) stops her
  sending anything; she still answers you.
- **Your records stay with you.** Everything lives in `~/.dealora` on your machine (or in your Docker
  volume). What she reads and writes goes to your model's provider as prompts, as with any hosted model. Your
  model key, your mailbox password and your bot token are kept in her profile's `.env`, readable by you
  only, and the runtime keeps them out of her terminal.
- **Guardrails** as above. Commands the runtime flags as dangerous are declined: by the workbench on the spot,
  or after 30 seconds when no workbench is open.

## Roadmap

- **Next:** Microsoft mailboxes (Outlook, Microsoft 365), and signing in with your Google or Microsoft
  account instead of an app password; lead-data providers behind a swappable interface; an English edition
  of her job description and skills; a name of your choosing for her.
- **Later:** several employees, in roles beyond sales, handing work to each other; hosted in the cloud for
  teams.

Everything open, by area, is in the [roadmap issue](https://github.com/Leonxu6/dealora/issues/77).

## FAQ

**Does she send real emails?** Yes: from your mailbox, in your name, on working days from 9:00 to 18:00, at
most 30 first emails a day. `dealora pause` stops her sending.

**Which mailboxes?** Any with IMAP and SMTP: Gmail and Google Workspace (with an app password), QQ Mail,
163, 126 and other Chinese free mail (with an authorisation code), Tencent and Alibaba business mail,
iCloud, Yahoo, and most company mail servers. Not yet: Microsoft mailboxes (Outlook, Hotmail, Live,
Microsoft 365), Google accounts under Advanced Protection, and free Zoho accounts without IMAP.

**Which models?** Any of the providers above. This release is tested end to end with DeepSeek.

**Can I change how she works?** Yes. Edit her job description or any skill in her profile; re-running setup
keeps your edits. See [configuration](docs/configuration.md).

**Windows?** Yes, with the PowerShell command above, on 64-bit Windows 10 or later. She runs in the
background without a window, `dealora service install` has her start when you log in, and `dealora` works
the same in PowerShell and the Command Prompt. Not yet tried on Windows: WhatsApp.

**Why is she called Dora?** She is Dealora's own sales employee. Buyers never see the name: her emails are
yours. A setting for her name is on the list.

## Community

Join the Dealora community on [WhatsApp](https://chat.whatsapp.com/CwvYfulp3Fd4Ucwm2PstLZ): ask anything, share what she did for you, or
talk through an idea before you build it. English and Chinese are both welcome. Everyone follows the [code of conduct](CODE_OF_CONDUCT.md).

## Contributing

Issues and pull requests are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md). A good place to start is a
[good first issue](https://github.com/Leonxu6/dealora/labels/good%20first%20issue), or [trying her on your machine](https://github.com/Leonxu6/dealora/labels/real-world%20testing)
and telling us what you saw, no code needed. The [roadmap issue](https://github.com/Leonxu6/dealora/issues/77) lists all open work by area.
Security reports: [SECURITY.md](SECURITY.md).

## Acknowledgements

Dealora runs on [Hermes Agent](https://github.com/NousResearch/hermes-agent) by Nous Research (MIT), unmodified,
and its workbench is built over Hermes Desktop. Thank you to everyone who works on it.

## License

[Apache-2.0](LICENSE). The workbench patch and the upstream code it applies to are under the upstream MIT
licence ([workbench/LICENSE-HERMES](workbench/LICENSE-HERMES)); see [NOTICE](NOTICE).
