# Configuration

Everything about your employee lives in one Hermes profile folder: `~/.dealora/hermes/profiles/dora`
after `install.sh` (or `<HERMES_HOME>/profiles/<profile>` if you installed into an existing Hermes).
Below, `dealora` is the command `install.sh` puts on your PATH.

## The company profile

`dealora setup` asks about your company once and writes the answers to `employee/company.json` in the
profile. The job description, the nine skills and the company notes are rendered from these answers.

| Answer | Used for |
|---|---|
| `company.name`, `company.website` | who she works for, in every email and report |
| `company.sells` | what she sells, in one sentence a buyer understands |
| `company.customers` | who buys it: the kinds of companies or organisations she looks for |
| `company.region` | where those customers are; also picks a region pack (below) |
| `company.proof` | what she may truthfully claim: customers she may name, numbers, awards |
| `timezone` | her clock: office hours, the daily review, every timestamp (an IANA name, e.g. `Asia/Singapore`) |
| `boss_language` | the language she uses with you: `en`, `zh-hant` (繁體) or `zh` (简体) |
| `goal.meeting`, `goal.per_week` | the first step a buyer should agree to (a call, a tasting, a site visit) and how many a week |
| `first_ask` | the one request in a first email (default: a `goal.meeting`) |
| `emails.language` | the language rule for her emails (default: the buyer's own language) |
| `sender` | the From line of her emails |

Change them with `dealora setup --again` (every question, your current answers offered), or one at a
time: `dealora setup --set goal.per_week=5`. Then restart her: `dealora restart`.

Without questions (scripts, CI): `dealora setup --yes --set company.name=… --set company.sells=… --set
company.customers=… --set company.region=…`, or `--answers company.json`.

### What gets rendered

| File in the profile | From |
|---|---|
| `SOUL.md` | `employee/SOUL.md`: her job description |
| `employee/skills/<skill>/SKILL.md` | `employee/skills/`: the nine skills |
| `desk/knowledge/company.md` | `employee/knowledge/company.md`: the company notes she works from |

Templates use `{{dotted.keys}}`. A key nobody defines stops the render, so a typo never reaches her
prompt. If you or she edit a rendered file, the next `dealora setup` keeps your version and puts the new
one in `employee/pending/` (`dealora setup --force` replaces it after a backup in `employee/backup/`).
`dealora doctor` lists the files that changed.

### Region packs

What only works in one market (its trade directories, company registry, job boards) is in a region pack,
`employee/regions/<name>/`: `region.json` says which region names it matches and its defaults (time zone,
email language); each `.md` file fills the slot of the same name in the skills. There is one for Hong
Kong. A region without a pack works the same, without those shortcuts.

### Presets

A preset, `employee/presets/<name>/`, is one company's answers (`company.json`) plus its own copy of any
part of the employee (SOUL.md, a skill folder, the knowledge folder), which replaces the rendered part
whole. `dealora setup --preset dealora` makes Dora, Dealora's own sales employee.

## Her settings

Tunable settings are Hermes config keys under `plugins.entries.dealora.settings`. Setup writes a default
only when a key is not set, so your changes survive re-running it. Change one with:

```bash
dealora hermes -p dora config set plugins.entries.dealora.settings.daily_cap_cny 5
dealora restart
```

| Setting | Default | What it does |
|---|---|---|
| `daily_cap_cny` | `10` | daily model spend cap in CNY. At the cap only buyer replies, your messages and the daily review get through; new work waits for midnight |
| `usd_cny` | `7.2` | exchange rate for the cap (the runtime estimates cost in USD) |
| `follow_up_hours` | `3` (setup), `72` (plugin) | when an unanswered email is chased. Setup uses 3 hours because the market is simulated |
| `send_window` | `always` | `business_hours`: emails go out Monday to Friday, 9:00 to 18:00 on her clock |
| `review_time` | `18:00` | when the daily review is due (also changeable in the workbench) |
| `idle_minutes` | `60` | after this long with nothing to do she is woken to look for work |
| `low_water` | `5` | fewer companies ready for a first email than this: she goes to find more |
| `max_workers` | `3` | sub-agents running at once |
| `worker_overdue_minutes` | `45` | a sub-agent running longer than this is reported to her |
| `language` | from setup | the boss's language (the workbench's language switch wins) |
| `sender` | from setup | the From line of her emails |

## The model

This release is tested with DeepSeek (`model.provider deepseek`, `model.default deepseek-flash`); the key
is `DEEPSEEK_API_KEY` in the profile's `.env`. Other providers Hermes supports can be set with
`dealora hermes -p dora model`, but are not tested yet.

The simulated buyers call their own model, by default with the same DeepSeek key. Their settings go
in the profile's `.env`, next to the key:

| Variable | Default |
|---|---|
| `SIM_MODEL` | `deepseek-flash` |
| `SIM_BASE_URL` | `https://api.deepseek.com` (any OpenAI-compatible endpoint) |
| `SIM_API_KEY` | `DEEPSEEK_API_KEY` |
| `SIM_MIN_DELAY_MIN`, `SIM_MAX_DELAY_MIN` | `10`, `120`: how long a buyer takes to answer |
| `SIM_REACTIONS` | JSON weights of the first reaction, e.g. `{"no_reply": 0.6, "interested": 0.12, …}` |

## Ports

| Variable | Default | |
|---|---|---|
| `WEBAPP_PORT` | 9120, or 9130 next to another Hermes installation | the workbench |
| `WEBHOOK_PORT` | 8644, or 8654 next to another Hermes installation | where buyer replies arrive (local only) |

Set them before the first `install.sh` or `dealora setup`; later runs keep what was set.
