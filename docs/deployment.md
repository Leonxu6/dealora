# Deployment

Three ways to run Dealora. All of them run the same employee; they differ in where she lives.

## On your computer (macOS or Linux)

```bash
curl -fsSL https://raw.githubusercontent.com/Leonxu6/dealora/main/install.sh | bash
```

It installs everything under `~/.dealora`:

| Path | What |
|---|---|
| `~/.dealora/dealora` | this repository, at the latest release |
| `~/.dealora/hermes` | the agent runtime (Hermes Agent, the version in `workbench/HERMES_REF`) and its data: profiles, sessions, logs |
| `~/.dealora/hermes/profiles/dora` | your employee: company profile, job description, skills, notes, records |
| `~/.local/bin/dealora` | the `dealora` command |

An existing `~/.hermes` and its `hermes` command are not touched. Next to one, Dealora takes ports 9130
and 8654 instead of 9120 and 8644.

Then `dealora start` keeps her running in the background (the gateway restarts itself if it exits). On a
Mac the computer is kept awake while she runs; a closed lid still sleeps. To keep her running across
reboots, start her from a login item or a systemd user unit that runs `dealora start`.

Install options: `--version v0.1.0`, `--no-start`, `--build-workbench` (build the workbench from source:
needs Node.js 26 and pnpm), and the setup options (`--yes --set company.name=…`, `--no-key`).

From a clone instead of curl:

```bash
git clone https://github.com/Leonxu6/dealora && cd dealora && ./install.sh
```

The clone is used where it is. Its workbench is downloaded when it is a release's (nothing under
`workbench/` changed since the release tag) and built from source otherwise.

### Into an existing Hermes installation

If you already run Hermes Agent at the version in `workbench/HERMES_REF`:

```bash
git clone https://github.com/Leonxu6/dealora && cd dealora
workbench/scripts/get.sh                      # the workbench
bin/dealora --hermes-home ~/.hermes setup
bin/dealora --hermes-home ~/.hermes start
```

Her profile is `~/.hermes/profiles/dora` (`--profile` for another name). Outside her profile, setup
changes the host config in three places: a webhook route for her replies (`platforms.webhook`), the
webapp turned on (`webapp.enabled`), and, only if it is not set, `kanban.dispatch_profiles` limited to
the host profile so the shared task board never starts workers for her.

## Docker (Linux servers, Windows)

```bash
git clone https://github.com/Leonxu6/dealora && cd dealora
cp .env.example .env              # fill in DEEPSEEK_API_KEY and DEALORA_PASSWORD
docker compose run --rm setup     # tell her about your company (asks in the terminal)
docker compose up -d dealora
```

The image is the official `nousresearch/hermes-agent` image of the pinned version with this repository
in `/opt/dealora`. Her data lives in the `dealora-data` volume. The workbench is on
`http://localhost:9120`, behind a sign-in page: user `boss`, the password from `.env`.

The `dealora` command works in the container too; run it as the image's user so her files stay hers:
`docker compose exec -u hermes dealora /opt/dealora/bin/dealora status`. After changing her company
profile (`docker compose run --rm setup --again`), restart her: `docker compose restart dealora`.

To serve it on a domain, put it behind a reverse proxy with HTTPS and set `DEALORA_PUBLIC_URL` to the
address the browser opens. Docker support is new in this release and tested by CI only on Linux.

## Updating

Run the installer again (from a clone: `git pull && ./install.sh`):

```bash
curl -fsSL https://raw.githubusercontent.com/Leonxu6/dealora/main/install.sh | bash
```

It moves to the latest release (`--version` for another), and the agent runtime and the workbench with
it, then restarts her. Her company profile, your settings and any file you or she edited are kept; a
new version of an edited file waits in `employee/pending/`.

Do not run `hermes update` on `~/.dealora/hermes`: Dealora is tested against the pinned runtime, and
each Dealora release moves the pin.

## Removing

```bash
dealora uninstall
```

It stops her and deletes `~/.dealora`: her records and notes go with it. Back up
`~/.dealora/hermes/profiles/dora` first if you want to keep them.
