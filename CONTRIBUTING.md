# Contributing

Thank you for helping. Issues, ideas and pull requests are all welcome.

## Where things are

| Folder | What |
|---|---|
| `plugin/dealora/` | The runtime plugin: event queue and scheduler, tools, hooks, guardrails, workbench RPC |
| `employee/` | Her job description, skills, company-notes template, region packs, presets, `onboard.py`, `setup.sh` |
| `simulator/` | The simulated market |
| `workbench/` | The boss's web app, as an overlay on the upstream desktop app (see [workbench/README.md](workbench/README.md)) |
| `bin/dealora`, `install.sh`, `deploy/` | Installing and running |
| `docs/` | Architecture, configuration, deployment; `design-notes/` are the original design documents (Chinese) |

## Running the tests

```bash
# plugin (Python 3.11+)
cd plugin && uv run --no-project --with pytest --with pyyaml python -m pytest -q dealora/tests && cd ..
# onboarding and the simulated market
uv run --no-project --with pytest python -m pytest -q employee/tests simulator/tests
# the workbench: build from the pinned upstream source, type-check, run its tests (Node.js 26)
workbench/scripts/build.sh --test
```

CI runs all of these, shellcheck, an `install.sh` run on Linux and macOS, and the Docker image.

## Pull requests

- One change per pull request, with a test when it changes behaviour.
- Keep what she reads (her job description and skills) and what the boss sees in plain words: no internal
  ids, tool names or file paths in either.
- Changes to the workbench are made in a full checkout of the upstream app and brought back with
  `workbench/scripts/sync-from-fork.sh`; see [workbench/README.md](workbench/README.md).

By contributing you agree that your contribution is licensed under the Apache License 2.0.
