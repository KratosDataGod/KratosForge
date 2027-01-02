# Contributing to KratosForge

Thanks for helping. There are several ways in, and most don't need code.

| You want to | Do this |
| --- | --- |
| Suggest a feature | Post it in the [Ideas forum](https://github.com/KratosDataGod/KratosForge/discussions/categories/ideas), or vote for an existing one. How ideas are prioritized: [docs/ideas.md](docs/ideas.md). |
| Report a bug | **Report a problem** in the app, then paste it into a [bug report](https://github.com/KratosDataGod/KratosForge/issues/new/choose). Check [troubleshooting](docs/troubleshooting.md) first. |
| Ask a question | [Q&A](https://github.com/KratosDataGod/KratosForge/discussions/categories/q-a) |
| Try new builds | Switch to the **Preview** channel in **Settings > Updates**, and tick "Would you try an early version?" on ideas you care about. |
| Fix the docs | Edit the file under `docs/` and open a pull request. Small fixes are always welcome. To preview the site, `pip install zensical` then `zensical serve` in the repository root and open http://localhost:8000. The site is built from `docs/` by [Zensical](https://zensical.org) (`zensical.toml`). Links are checked on every pull request. |
| Change the code | Read on. For anything bigger than a small fix, start from an idea or issue so the approach is agreed first. |

## Set up

You need Windows for the desktop app. The Python engine and its tests also run on Linux and macOS.

```powershell
git clone https://github.com/KratosDataGod/KratosForge
cd KratosForge\sidecar
python -m pip install -e ".[dev]"     # Python 3.12 or later
python -m pytest -q                   # every test runs without Fabric or the internet
python -m pytest -q -n auto --dist loadfile --max-worker-restart 0   # the same, one worker per core, as CI runs it
python -m ruff check .               # the lint CI runs: unused or undefined names, syntax errors
python ../.github/scripts/mypy_ratchet.py   # type check: fails on new errors (pip install mypy -c ci-constraints.txt); --update after renaming a file or moving a pin
fabric-desktop preview ..\examples\sales_by_region.toml
fabric-desktop sign-in
fabric-desktop run ..\examples\sales_by_region.toml   # set workspace_id in the job first
```

To run the desktop app from source, install Rust and the [Tauri prerequisites](https://v2.tauri.app/start/prerequisites/), then:

```powershell
$env:FABRIC_DESKTOP_PYTHON = (Get-Command python).Source   # the Python that has the sidecar installed
cd app\src-tauri
cargo run
```

`FABRIC_DESKTOP_PYTHON` must be the full path to `python.exe`. A debug build (`cargo run`) without it falls back to `python` on `PATH`; a release build (`cargo build --release`, `cargo tauri build` or CI) never does, and refuses a bare name such as `python`, so set the full path to test one with your own Python. The browser tests read `FABRIC_DESKTOP_PYTHON` themselves to start the sidecar and don't go through the shell.

The UI is plain HTML and JavaScript in `app/ui/` with no build step; reload the window to see a change. How the pieces fit is in [docs/architecture.md](docs/architecture.md).

## Layout

| Path | What it is |
| --- | --- |
| `sidecar/` | Python package `fabric_desktop`: auth, Fabric REST client, OneLake I/O, notebook kernel, SQL engine, metadata framework, job runner and the JSON-lines server |
| `app/` | Tauri 2 shell (`src-tauri/`) and the Fabric-style UI (`ui/`, plain HTML and JavaScript). The shell starts the sidecar and forwards UI actions to it |
| `docs/` | The [documentation](docs/README.md): install, Azure setup, user guide, notebooks, metadata, teams, troubleshooting and ideas guides, plus architecture, agent, roadmap and the KratosBI logo and Wolf Forge emblem files (`docs/brand/`) |
| `deploy/` | Headless agent packaging: example `agent.toml`, systemd unit and Dockerfile (`linux/`), and the Windows install script (`windows/`) |
| `vscode/` | The VS Code extension that runs notebook cells in KratosForge on this PC ([docs/vscode.md](docs/vscode.md)) |
| `mobile/` | The phone companion's proof of concept (Expo); not released |
| `.github/` | CI workflows, their helper scripts and pinned requirements, and the issue, discussion and pull request templates |
| `examples/` | Sample jobs (`sales_by_region.toml` for DuckDB, `top_products.toml` for Polars), sample data, and the TPC-H benchmark notebooks (`benchmark/`) |

## Rules for changes

- **Tests pass.** `python -m pytest -q` in `sidecar/` and `node --test app/tests/ui.test.cjs` before you push. CI also builds the exe and the engine on Windows, and runs the shell's Rust tests there (`cargo test --release --locked` in `app/src-tauri`; on Linux they need the GTK and WebKitGTK development packages). Pages with browser tests (`app/tests/browser/`, for example the SQL query page) open the real UI in Chromium with the shell stubbed: the SQL and Optimize pages also start the real Python engine, so install the sidecar first. Install Playwright 1.65.0, the version CI uses (`npm install -g playwright@1.65.0`, then `npx playwright install chromium`), and run `node --test --test-concurrency=1 "app/tests/browser/*.test.cjs"` with `NODE_PATH` set to `npm root -g`. CI runs them in the `ui-browser` job. `ui.test.cjs` also fails on a new raw HTML sink in `app/ui` (`innerHTML`, `insertAdjacentHTML`, `document.write`, `srcdoc` and the like): build the element with `h()`, or explain in the test's reviewed list why the new use is safe.
- **SQL dialect changes update the T-SQL contract cases.** A change to the compatibility check, Format SQL or the Spark SQL translation adds or updates a case in `sidecar/tests/tsql_contract/cases.jsonl`; how, and how the scheduled live job is turned on, is in [docs/live-testing.md](docs/live-testing.md#t-sql-contract-cases).
- **Package versions are pinned.** The engine ships the versions in `sidecar/constraints.txt`. To move a package, change it there in its own pull request so CI tests it first. Install with `python -m pip install -e ".[dev]" -c constraints.txt` to test what users get.
- **New UI goes where people already look.** Read [docs/ui-guidelines.md](docs/ui-guidelines.md): register pages and commands in `features.js`, keep the left rail at 8 items or fewer, put new features in an existing page.
- **One visual identity.** Illustration, animation, onboarding and achievement visuals follow [docs/design/KRATOSFORGE_VISUAL_STYLE_GUIDE.md](docs/design/KRATOSFORGE_VISUAL_STYLE_GUIDE.md): answer its eight checks in the pull request, add new images to the [asset manifest](docs/design/assets.md), and give every effect an event in the [catalog](docs/design/animation-events.md).
- **Untested on a tenant means listed.** No feature has shown a Preview tag since Dec 28, 2026 (WR-1375), but a feature that hasn't run against a live Fabric tenant is still added to `PREVIEW_FEATURES` in `app/ui/features.js`, so an organization's policy (`show_preview` false) can turn it off, and to the matching table in [What is tested and what isn't](docs/README.md#what-is-tested-and-what-isnt). A test in `app/tests/ui.test.cjs` keeps the two lists the same.
- **Docs in the same pull request.** A new feature updates [docs/user-guide.md](docs/user-guide.md) (and the notebooks or metadata guide if it belongs there), and its page's **Learn more** link points at that section.
- **Permissions in one place.** A change that asks for a new scope (`sidecar/fabric_desktop/auth.py`) or needs a new agent role adds it to [docs/permissions.md](docs/permissions.md) in alphabetical order, in the same pull request.
- **Plain words.** Errors and labels say what happened and what to do, in words people use. Errors go through `friendlyError` in `activity.js`.
- **No silent failures.** In `sidecar/fabric_desktop`, a broad handler (`except:`, `except Exception` or `except BaseException`) that only passes, continues or returns a constant fails `tests/test_silent_except.py`. Log it (`_log = logging.getLogger(__name__)`, with the exception passed through `redact.describe` so no token reaches the log), catch a narrower exception, or re-raise. Where silence really is right, such as best-effort cleanup, end the `except` line with `# silent-ok: <reason>`; the reason is required and reviewed.
- **No secrets.** Never commit tokens, client secrets, tenant data or real connection strings, including in tests and screenshots. The CI `secrets` job scans the files a pull request changes (`.github/scripts/secret_scan.py`). A test value that looks like a secret either gets `pragma: allowlist secret` on its line, or is added to `.secrets.baseline` by `python .github/scripts/secret_scan.py baseline` (with the pinned scanner from `.github/requirements/secret-scan.txt` installed) and marked `"is_secret": false`, which the review sees.

## Code signing

Smart App Control (and most App Control policies) only lets signed code load, and the Python packages the engine uses (pyarrow, Polars, DuckDB and others) are not signed by their makers. CI signs them, and the exe, with [Azure Trusted Signing](https://learn.microsoft.com/azure/trusted-signing/) when the repository has these settings (**Settings > Secrets and variables > Actions**):

| Kind | Name | Value |
|---|---|---|
| Secret | `AZURE_TENANT_ID` | Tenant of the app registration below |
| Secret | `AZURE_CLIENT_ID` | An app registration with the **Trusted Signing Certificate Profile Signer** role on the signing account |
| Secret | `AZURE_CLIENT_SECRET` | A client secret of that app registration |
| Variable | `TRUSTED_SIGNING_ENDPOINT` | The account's region endpoint, such as `https://eus.codesigning.azure.net/` |
| Variable | `TRUSTED_SIGNING_ACCOUNT` | The Trusted Signing account name |
| Variable | `TRUSTED_SIGNING_PROFILE` | The certificate profile name |

Without them, builds are unsigned and the signing steps are skipped.

## Pull requests

1. Branch from `main`.
2. Keep the change focused; one feature or fix per pull request.
3. Describe what a user sees before and after, and how you tested it, using the sections of the pull request template. Screenshots help for UI changes.
4. Link the idea or issue it comes from.
5. Your contribution is licensed under the [Apache License 2.0](LICENSE), as the rest of the code is (section 5 of the license). You keep the copyright in what you wrote.

Merges to `main` go to the **Preview** channel straight away. A maintainer moves a build to **Stable** with the **Promote to stable** workflow once it has been tried on Preview. The whole path, including how parallel pull requests are integrated, is in [docs/release-management/README.md](docs/release-management/README.md).
