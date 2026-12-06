# Workbench

The boss's desk: one conversation with Dora, her jobs, prospects, emails, decisions and daily log, in a dark,
dense desktop UI. It runs in the browser (served by the gateway at `http://127.0.0.1:9120/`) and as a Mac app.

## How this folder is organised

The workbench is a **product shell** built on top of an open-source desktop agent app
([Hermes Desktop](https://github.com/NousResearch/hermes-agent), MIT). Instead of forking that whole app into
this repository, we keep only what we wrote and replay it onto a pinned upstream commit at build time:

| Path | What it is |
|---|---|
| `src/` | Everything we added: the product shell (`src/app/product/`), the Dealora plugin pane (`src/plugins/dealora/`), product wording and locale (`src/i18n/product-*`) and their tests. Paths mirror `apps/desktop/src/` upstream. |
| `patches/hermes-desktop.patch` | Our changes to upstream files. Almost every hunk is behind `isProductShell()`, so the same build still runs the stock developer UI (Ctrl+Alt+Shift+D). |
| `HERMES_REF` | The upstream commit the patch applies to. |
| `LICENSE-HERMES` | The upstream licence (MIT, © Nous Research), which covers the patched upstream code. |
| `scripts/` | `get.sh` puts the bundle in `dist/` (a release's prebuilt one, or a build); `build.sh` builds it; `sync-from-fork.sh` / `sync-to-fork.sh` move work between this folder and a full checkout. |

Keeping the shell as an overlay means the upstream app can move fast underneath it: moving to a new upstream
release is a rebase of one patch, not a merge of tens of thousands of commits.

## Build

```bash
workbench/scripts/get.sh            # → workbench/dist: the release's prebuilt bundle when this checkout is a release
workbench/scripts/build.sh          # → workbench/dist, built from source
```

Building needs git, Node.js 26+ and pnpm 12 (the script finds or installs the exact pnpm the upstream lockfile
pins). The installer calls `get.sh`, so people who install a release never build.

## Develop

Work in a full checkout of the upstream repository on a branch based on `HERMES_REF`, where hot reload and the
upstream test runner work as usual:

```bash
git clone https://github.com/NousResearch/hermes-agent ~/code/hermes-agent
cd ~/code/hermes-agent && git switch -c dealora $(awk '{print $1; exit}' /path/to/dealora/workbench/HERMES_REF)
/path/to/dealora/workbench/scripts/sync-to-fork.sh ~/code/hermes-agent   # put the shell into the checkout
# ... develop, commit there ...
/path/to/dealora/workbench/scripts/sync-from-fork.sh ~/code/hermes-agent # bring the commits back here
```

Product-shell tests run in the checkout with `pnpm run test:ui` (in `apps/desktop`).
