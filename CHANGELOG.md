# Changelog

## v0.1.0 (2026-12)

The first public release: one AI sales employee, working a simulated market, set up for your company.

- **The employee.** A job description and nine skills rendered for your company from one interview
  (`dealora setup`), with a region pack for market-specific sources (Hong Kong) and a preset for
  Dealora's own Dora.
  Files you edit are kept on every re-run.
- **The plugin.** One lifelong main conversation fed by one prioritised event queue; agenda, work orders
  and decisions; a next step for every company being worked; one first email per company; guardrails on
  the database, the runtime and secrets; a daily spend cap; recovery after a crash; a self-check of the
  runtime it relies on, reported by `dealora doctor`.
- **The workbench.** A boss's desk in English, 简体中文 and 繁體中文: the conversation with her, her jobs in
  plain words, prospects, emails, decisions and her daily log.
- **The simulated market.** Hidden buyer personas, reply rates set high on purpose, replies that follow on
  from where the thread stands, delivered as signed webhooks on a real clock.
- **Install and run.** `install.sh` (macOS, Linux), the `dealora` command (setup, start, open, status,
  logs, doctor, stop, uninstall), Docker.
- Runs on Hermes Agent v0.23.5 and DeepSeek.
