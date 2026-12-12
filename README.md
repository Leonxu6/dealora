<p align="center">
  <img src="docs/images/banner.svg" alt="Dealora: an AI sales employee who works around the clock" width="100%">
</p>

<p align="center">
  <b>An AI sales employee who works around the clock.</b><br>
  She finds the companies that need what you sell, researches them, writes to each one, follows up,<br>
  handles the replies, and reports to you. You talk to her the way you would talk to a new hire.
</p>

<p align="center">
  <a href="https://github.com/Leonxu6/dealora/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/Leonxu6/dealora/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-blue"></a>
  <a href="https://github.com/Leonxu6/dealora/releases"><img alt="Release" src="https://img.shields.io/github/v/release/Leonxu6/dealora?include_prereleases"></a>
  <img alt="macOS · Linux · Docker" src="https://img.shields.io/badge/runs%20on-macOS%20·%20Linux%20·%20Docker-555">
</p>

<p align="center">
  English · <a href="README.zh-CN.md">简体中文</a>
</p>

<p align="center">
  <img src="docs/images/workbench.gif" alt="The workbench: one conversation with Dora, her jobs, prospects, emails and decisions" width="900">
</p>

## An employee, not a tool

Sales software hands you a database and a sequence builder, and the work is still yours. Dealora hands you
someone who does the work.

Dora is one employee with a job description, a desk, a daily routine and a boss: you. Tell her about your
company once. From then on she plans her own work, sends helpers out in parallel to research companies and
write first emails, answers every reply herself, keeps every prospect moving, and comes back to you only with
what needs you: a report, or a decision with her recommendation attached. She does not wait for you to log in, and she does not go home.

<p align="center">
  <img src="docs/images/night-shift.gif" alt="A pixel-art office through one night: Dora searches for companies, researches one, writes to it, answers a reply, and leaves one decision on the boss's desk for the morning" width="666"><br>
  <sub>An illustration of one night, sped up. The company in it is made up, and in v0.1 her emails go to a simulated market.</sub>
</p>

## A day with Dora

| | |
|---|---|
| **09:00** | The plan she wrote at last night's review comes due on her agenda: a market to study, companies to research, a follow-up to send. |
| **09:20** | Three helpers research companies in parallel, looking for evidence of need (a second branch, a job ad for a buyer, a new product line), not just evidence that the company exists. |
| **11:00** | First emails go out. Each is written for one company, in that company's language, with one clear ask. |
| **14:30** | A buyer replies: *"What does it cost?"* The reply goes to the front of her queue; she answers it as soon as the task in hand is done, and updates the prospect. |
| **16:00** | A decision for you: *"Two cafés want a tasting on Saturday. Accept both? I recommend yes. If I hear nothing by 18:00, I'll offer Monday instead."* |
| **18:00** | Her daily review: what she did, what it cost, what she learned (with the evidence), and tomorrow's plan, already on her agenda. |
| **all night** | Replies are answered as they arrive, follow-ups come due on her agenda, and nothing waits for you. |

> **v0.1 works a simulated market.** Every company she writes to gets a hidden buyer who replies, or ignores
> her, on a real clock. You watch the full sales cycle, end to end, before she ever touches a real inbox.
> Real email is the next phase ([roadmap](#roadmap)).

## What you get

- **An employee for your company, from one interview.** What you sell, who buys it, where, what she may
  truthfully claim, the first step a buyer should agree to, the language she uses with you. Her job
  description, her nine skills and her company notes are written from your answers.
- **A sales method she works by**, as nine skills: plan the work, find companies by need, research a market,
  research a company with evidence, find the right contact, write a first email, handle a reply, follow up,
  review the day.
- **A workbench for the boss.** One conversation with her; her jobs as they run, in plain words; prospects,
  emails, decisions and her daily log. In English, 简体中文 or 繁體中文.
- **A market to practise on.** Buyer personas built from her own research, replies that follow on from where
  the thread stands, delivered on a real clock. Reply rates are set high on purpose, so one day's run
  exercises every branch.
- **A daily budget.** A cap in CNY, checked every minute. Past it no new helpers go out, and only buyers, you
  and her daily review still get through.
- **One command to install**, on macOS and Linux; Docker for servers and Windows.

<p align="center">
  <img src="docs/images/workbench-desk.png" alt="A decision on the boss's desk: Dora's question, three options, her recommendation, a deadline and what she will do if nobody answers" width="900"><br>
  <sub>A decision on your desk: her question, the options, her recommendation, a deadline, and what she does if you say nothing.</sub>
</p>

<p align="center">
  <img src="docs/images/workbench-panels.png" alt="The customers, emails and log tabs of the workbench" width="900"><br>
  <sub>Prospects by stage, every email in and out, and her day step by step. From a test run in the simulated market; the businesses' names are changed.</sub>
</p>

## Quick start

You need a [DeepSeek API key](https://platform.deepseek.com/api_keys).

```bash
curl -fsSL https://raw.githubusercontent.com/Leonxu6/dealora/main/install.sh | bash
```

The installer sets everything up in `~/.dealora`, asks about your company (about two minutes), starts her
and opens her workbench. Then:

```bash
dealora open      # the workbench (a new one-use sign-in link each time)
dealora status    # what she did today, what she spent, what waits for you
dealora doctor    # check the installation, step by step
dealora stop      # stop her; dealora start to start her again
```

Docker (Linux servers, Windows):

```bash
git clone https://github.com/Leonxu6/dealora && cd dealora
cp .env.example .env              # DEEPSEEK_API_KEY and a DEALORA_PASSWORD for the workbench
docker compose run --rm setup     # tell her about your company
docker compose up -d dealora      # http://localhost:9120
```

[Deployment](docs/deployment.md) · [Configuration](docs/configuration.md) · [Architecture](docs/architecture.md)

## How it works

```mermaid
flowchart LR
    boss(["You<br/>the workbench"])
    subgraph dealora["Dealora"]
        direction LR
        spine["Event Spine<br/>one queue, fixed priorities"]
        dora["Dora<br/>one lifelong conversation"]
        gov["Job Governor"]
        helpers["Helpers<br/>research · contacts · writing"]
        records[("Records<br/>prospects · emails · agenda<br/>decisions · work orders")]
        market["Synthetic Market<br/>hidden buyer personas"]
    end
    boss <-- "reports · decisions · chat" --> dora
    spine -- "one event at a time" --> dora
    dora -- "delegates" --> gov --> helpers
    dora <--> records
    helpers <--> records
    records -- "emails out" --> market
    market -- "signed replies" --> spine
    runtime["agent runtime"]
    dealora -.-> runtime
```

The box is what Dealora adds. The agent runtime underneath (Hermes Agent, MIT, unmodified) runs the model, the
tools, her conversation and the helpers themselves.

## Engineering highlights

Turning a chat model into someone who holds a job means solving problems a chatbot never meets. Each of these
is a real module you can read.

### Event Spine: an employee is woken by the world, not by a prompt

A language model acts only when spoken to. An employee is woken by everything: a buyer's reply at 2 a.m., a
helper finishing, a reminder coming due, the boss walking in, or an hour of nothing. The conversation is
single-threaded and lives for weeks; events arrive concurrently; a crash can land between "handed over" and
"recorded"; and feeding one event twice means two emails.

What the system raises (a buyer's reply, a reminder coming due, a deadline passing, a helper in trouble, a
prospect left without a next step, a quiet hour) becomes an event in one queue with fixed priorities. Urgent
ones (a buyer's reply, an answer she owes you, the work you interrupted) go in as soon as nothing of ours is
in flight, queuing behind her current turn; routine ones wait until she is idle. Your own messages and her
helpers' results come in through the runtime directly, and routine events wait for them. Each hand-over carries an id derived from (instance, event, attempt) that the runtime refuses to run twice,
and every 10 seconds a reconciler checks in-flight events against the runtime's own admission records: a turn
that ended badly is retried with an instruction to check what was already done; a turn lost in a crash is
acknowledged so the conversation unblocks. → [`scheduler.py`](plugin/dealora/scheduler.py) ·
[`inbox.py`](plugin/dealora/inbox.py)

### Next-Step Invariant: prompts suggest, invariants guarantee

"Always plan a follow-up" in a prompt works most of the time. Dealora makes it a rule the system checks: every
company she is working must have a next step (a reminder, a running job, a queued event or an open
decision). It is checked for the companies a turn touched the moment the turn ends, and for all of them every
five minutes. A company without one becomes an event for her; after two reminders it goes to you as a
decision.
The same idea guards email: the duplicate check and the insert share one SQLite write transaction, so two
helpers racing, or a re-fed event, still produce exactly one first email. →
[`scheduler.py`](plugin/dealora/scheduler.py) · [`store.py`](plugin/dealora/store.py)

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
When the deadline passes, she is told, and she acts on that default. → [`tools.py`](plugin/dealora/tools.py) · [`scrub.py`](plugin/dealora/scrub.py)

### Recovery and self-check: failing loudly beats acting blind

On start the plugin checks the runtime interfaces and session-database columns its scheduler relies on. If
one is missing, the scheduler feeds her nothing rather than feed her blind, and `dealora doctor` says what is
wrong. A turn cut by a crash is acknowledged and its event retried; a message of yours that the crash cut off
is put back in front of her; work you interrupted by writing to her comes back as *"continue where you left
off"*.
→ [`hermes_bridge.py`](plugin/dealora/hermes_bridge.py)

### Spend Governor and guardrails

A daily budget, read every minute from the runtime's own per-conversation cost. Past the cap no new helpers
go out and the queue narrows to buyer replies, your messages and the daily review; work already running may
finish, so a day can close a little over. (The simulated buyers' own model calls are not counted.) For her
and every helper, a check at the tool boundary refuses shell commands, code and file paths that reach the
business database, the runtime's own databases, its command line or secret files, and logs every refusal; if
the check itself breaks, the call is refused too. It is a pattern check, not a sandbox. Commands the runtime
flags as dangerous are never run: the workbench declines them on the spot. →
[`guards.py`](plugin/dealora/guards.py)

### A sales method, compiled into skills

[Nine skills](employee/skills) turn a sales playbook into procedures she and her helpers follow: find companies by the need
they show, not by industry code; research with evidence and say where each fact came from; write in the
buyer's language with one ask; read a reply's intent and keep the thread going; review the day with the
evidence behind every lesson. Her [job description](employee/SOUL.md) reads like an employment contract:
identity, limits, and how to report to the boss.

### One interview, one employee

[`onboard.py`](employee/onboard.py) renders the job description, skills and notes from your company profile,
with a region pack for market-specific sources (Hong Kong is the first). A placeholder nobody defines stops
the render, so a typo never reaches her prompt; a file you or she edited is never overwritten, and the new
version waits in `employee/pending/` for you to compare.
[`setup.sh`](employee/setup.sh) then configures the whole employee in one idempotent pass.

### Synthetic Market

You cannot A/B test on real customers, so Dealora ships a market. Each company she writes to gets a hidden
persona built from her own research. Six in ten ignore the first email, and each follow-up still wins a
reply from 15% of them; once a thread is going, the buyer's next move follows from the intent of the last
reply, and no buyer writes more than four times. The rates are high on purpose, so one day's run exercises
every branch. Replies arrive 10 to 120 minutes later, as HMAC-signed webhooks: the door real replies are
meant to come through. → [`buyer_sim.py`](simulator/buyer_sim.py)

### Workbench

A developer's agent app, turned into a boss's desk: 6,900 lines of product shell in 50 files (and 1,600 lines
of tests) over an open-source desktop app, plus a patch to 45 of its files (+588/−178 lines), almost all
behind one switch. The app
upstream moves fast; moving to its next release is a rebase of one patch. → [`workbench/`](workbench)

**By the numbers:** 20 tools · 9 lifecycle hooks · 2 middlewares · 24 workbench RPC methods ·
337 tests (253 Python, 84 TypeScript).

## Cost and safety

- **Cost.** She thinks with DeepSeek. Our whole clean-install test cost about ¥2.7 (around US$0.40), simulated
  buyers included: a market study, 18 companies found, 8 researched with evidence, 6 emails, 4 replies handled,
  3 decisions answered, a tasting booked, and two forced crashes. The default daily cap is ¥10; change it with
  one command ([configuration](docs/configuration.md#her-settings)).
- **Your records stay with you.** Everything lives in `~/.dealora` on your machine (or in your Docker volume).
  What she reads and writes goes to DeepSeek as prompts, as with any hosted model. The API key is stored in
  her profile's `.env` (with Docker, also in the `.env` you start it from).
- **No real email in v0.1.** Her emails go to the simulated market only.
- **Guardrails** as above. Commands the runtime flags as dangerous are declined: by the workbench on the spot,
  or after 30 seconds when no workbench is open.

## Roadmap

- **Phase 2:** real email (SMTP/IMAP, Gmail, Microsoft 365) with approval rules you set; channels to reach
  you (WhatsApp Business, Telegram, Slack, an email digest); lead-data providers behind a swappable interface;
  an English edition of her job description and skills.
- **Phase 3:** several employees, in roles beyond sales, handing work to each other; hosted in the cloud for
  teams.

## FAQ

**Does she send real emails?** Not in v0.1. She works a simulated market, so you can watch a full cycle
safely.

**Which models?** DeepSeek is what this release is tested with. Other providers the runtime supports can be
configured, but are not tested yet.

**Can I change how she works?** Yes. Edit her job description or any skill in her profile; re-running setup
keeps your edits. See [configuration](docs/configuration.md).

**Windows?** Use Docker, or WSL.

**Why is she called Dora?** She is Dealora's own sales employee. A setting for her name is on the list.

## Contributing

Issues and pull requests are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md). Security reports:
[SECURITY.md](SECURITY.md).

## Acknowledgements

Dealora runs on [Hermes Agent](https://github.com/NousResearch/hermes-agent) by Nous Research (MIT), unmodified,
and its workbench is built over Hermes Desktop. Thank you to everyone who works on it.

## License

[Apache-2.0](LICENSE). The workbench patch and the upstream code it applies to are under the upstream MIT
licence ([workbench/LICENSE-HERMES](workbench/LICENSE-HERMES)); see [NOTICE](NOTICE).
