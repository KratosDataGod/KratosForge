# Install KratosForge

This page takes you from nothing to a running app on one Windows PC. There is no app registration to set up: you sign in with your work account and that's it. If you look after Fabric for a whole organization, [Configure Azure and Fabric](azure-setup.md) lists the few tenant settings worth checking.

> **Before you start:** KratosForge is new. The parts that only talk to your own PC are tested on every build. Several features that talk to Fabric are marked **Preview** in the app because nobody has tried them on a live Fabric tenant yet. See [What is tested and what isn't](README.md#what-is-tested-and-what-isnt).

## What you need

| You need | Why |
| --- | --- |
| Windows 10 or 11 (64-bit) | The desktop app is Windows only. The [headless agent](agent.md) also runs on Linux. |
| Microsoft Edge WebView2 Runtime | The app's window is WebView2. It is already on every up-to-date Windows 11 and most Windows 10 PCs. If the app opens a blank window, install it from [Microsoft](https://developer.microsoft.com/microsoft-edge/webview2/). |
| A work account with Microsoft Fabric | You sign in with the same account you use at `app.fabric.microsoft.com`. |
| A Fabric capacity on your workspaces | Only for creating lakehouses and for the features that run in Fabric. Work that runs on your PC starts no Fabric job; only its OneLake reads and writes use capacity. |
| Disk space | The engine takes several hundred MB, plus local copies of the tables you work on. |

You do **not** need Python, Spark, Java or admin rights on the PC. The app brings its own engine.

## Download and start

1. Download **kratosforge.exe** from the [Stable release](https://github.com/KratosDataGod/KratosForge/releases/tag/stable) (a release made before the name changed has it as `fabric-desktop.exe`, the same app, which takes the new name after its first update).
2. Put it anywhere you like, for example a `Tools` folder or your Desktop. It is a single file; there is no installer.
3. Double-click it.
4. **Windows SmartScreen** may say "Windows protected your PC" because the exe isn't code-signed yet. Choose **More info > Run anyway**. You only see this the first time.
5. The first start installs the local engine. A **Checking components** window shows three lines:

   | Line | What happens |
   | --- | --- |
   | KratosForge | Checks GitHub for a newer build on your channel and installs it straight away, then restarts. |
   | Python | Comes with the engine. Nothing to install. |
   | Local engine | Downloads `fabric-desktop-engine.zip` (Python plus every package) and unpacks it into `%LOCALAPPDATA%\FabricDesktop\engine`. |

   This takes a minute or two the first time. Later starts go straight to Home unless something is updating. Most updates change only the engine's own code, so they download a few MB (`fabric-desktop-engine-update.zip`) rather than the whole engine; the whole engine is downloaded again only when Python or a package changes. The engine is always the one built from the same commit as the exe, so the two match; an engine-only update is swapped into a copy of the installed engine (hard links, so no extra space).
6. **Sign in.** Click **Sign in** on Home (or the **?** circle at the top right). Windows asks which work account to use, or signs you in with the one you use on Windows. There is nothing to paste and no app ID to ask for; KratosForge signs in through Microsoft's own Fabric sign-in, and only ever does what your own Fabric access allows ([Permissions](permissions.md)).

That's it. Home shows a **Get started** list until you set up a metadata project. Go on to the [user guide](user-guide.md).

## If Windows blocks the engine

On some PCs Windows refuses to load parts of the engine. The startup window then says **Windows Smart App Control blocked it** or **An App Control policy on this PC blocked it**, and names the blocked packages.

This isn't a broken install, so reinstalling won't help. The engine's Python packages (pyarrow, Polars, DuckDB and others) aren't code-signed by their makers, and these Windows features only let signed code load.

| What blocked it | What to do |
| --- | --- |
| **Smart App Control** (Windows 11 on a home or personal PC) | It can't allow just one app. Either use a PC without it, or turn it off in **Windows Security > App & browser control > Smart App Control settings** and click **Retry**. Some Windows versions can't turn it back on without a reset, so decide that first. |
| **An App Control policy** (set by your organization) | Ask IT to allow the Python packages in the folder the window names. They see each block in **Event Viewer > Microsoft > Windows > CodeIntegrity > Operational**. Then click **Retry**. |

The lasting fix is code signing: CI signs every file when the repository has an Azure Trusted Signing account set up ([Code signing](https://github.com/KratosDataGod/KratosForge/blob/main/CONTRIBUTING.md#code-signing)). That isn't in place yet.

## Updates

KratosForge updates itself. Each time it starts it asks GitHub whether a newer build is out on your channel. If one is, it downloads it, checks it is the right file, swaps the exe in place and restarts. The account menu shows which build is running. Then a full-window splash shows what changed (you can turn it off in Settings > Updates). You never run an old build by accident.

| Channel | Who it's for | What you get |
| --- | --- | --- |
| **Stable** (default) | Everyone | Builds a maintainer has tried and promoted with the **Promote to stable** workflow. |
| **Preview** | Testers | Every build of `main` as soon as CI is green. Things may change or break. |

Change it in **Settings > Updates**. The change takes effect the next time the app starts. An organization can fix the channel for everyone with a policy file, or turn self-updates off and roll out builds itself ([Enterprise install](enterprise-install.md)).

To update without waiting for the next start, choose **Check for updates** in the account menu or in **Settings > Updates**. It runs the same check, download and swap on demand, and its **Download manually** link opens the channel's release page ([Preview](https://github.com/KratosDataGod/KratosForge/releases/tag/latest), [Stable](https://github.com/KratosDataGod/KratosForge/releases/tag/stable)).

The update check uses GitHub's public API, which allows 60 checks an hour from one internet address. In a large office behind one address you may see "Could not check for a newer build" now and then. The app keeps working on the build you have and checks again at the next start.

## Check a download yourself

Every build of `main` comes with proof of where it came from and a list of what is inside it. Security teams can check both before allowing the app.

- **Build provenance.** GitHub signs a statement that `kratosforge.exe` and `fabric-desktop-engine.zip` were built by this repository's CI workflow from a named commit. With the [GitHub CLI](https://cli.github.com/), check a file you downloaded:

    ```powershell
    gh attestation verify kratosforge.exe -R KratosDataGod/KratosForge
    ```

    It prints the workflow and commit that built it, or fails if the file was changed. A file promoted to Stable is the same file, so the same check works. Builds made before the repository was renamed (October 2026) name the old repository, so check those with `-R KratosDataGod/fabric-desktop`.

- **Software bill of materials.** The Preview (`latest`) release carries `sbom-engine.cdx.json` (the engine's Python and every Python package in the engine, read from the engine itself), `sbom-app.cdx.json` (every Rust crate in the exe), `sbom-ui.cdx.json` (the JavaScript packages bundled into the app's notebook editor and charts) and `sbom-vscode.cdx.json` (the VS Code extension: every file in `kratosforge.vsix` and the tools that built it), in CycloneDX format. Most vulnerability scanners and asset tools read it. Two pieces of third-party code and data ship inside the engine package instead of as their own packages, so they aren't separate SBOM entries: the Apache Ossie Microsoft converter (Apache License 2.0, upstream commit `82b9eff`, in `fabric_desktop/_vendor/ossie_microsoft` with its LICENSE and NOTICE) and the Apache Ossie JSON Schema (Apache License 2.0, upstream commits `21d14d7` and `aa500d3`, in `fabric_desktop/_vendor/ossie_schema` with its LICENSE, NOTICE and SHA-256 hashes).

- **Microsoft's SQL driver.** The engine includes `mssql-python` (MIT), which carries Microsoft ODBC Driver 18 for SQL Server and the Visual C++ runtime (`msvcp140.dll`) under Microsoft's own license terms. Their license files are in the engine at `Lib\site-packages\mssql_python_odbc\libs\windows\x64\`. Nothing connects to a warehouse until you run a warehouse query.

- **Vulnerability scanning.** On every pull request, CI checks the engine's pinned Python packages and the Databricks Connect locks (`pip-audit`), the npm packages behind the UI bundles and the VS Code extension (`npm audit`), and the exe's Rust crates (`cargo audit`).

These prove where a file came from; they don't replace code signing, which is still being set up ([If Windows blocks the engine](#if-windows-blocks-the-engine)).

## Where things are kept on your PC

| Path | What it is |
| --- | --- |
| The folder you put `kratosforge.exe` in | The app. The update replaces this file in place. A copy saved as `fabric-desktop.exe` (its name before KratosForge) renames itself to `kratosforge.exe` after its next update, and its shortcuts follow ([Legacy names](kratosforge.md#the-program-file)). |
| `%LOCALAPPDATA%\FabricDesktop\engine` | The local engine: Python and its packages. |
| `%LOCALAPPDATA%\FabricDesktop\notebooks` | Your notebooks, as `.ipynb` files. Back them up with the rest of this folder ([Back up and restore](backup.md)) or keep them in Git. |
| `%LOCALAPPDATA%\FabricDesktop\msal_cache.bin` | Your sign-in token cache, encrypted for your Windows account. Delete it to force a fresh sign-in. |
| `%LOCALAPPDATA%\FabricDesktop\fabric-view-signin.bin` | The saved sign-in of the embedded Fabric pages, encrypted for your Windows account. |
| `%LOCALAPPDATA%\FabricDesktop\app-settings.json` | What you chose in Settings. |
| `%LOCALAPPDATA%\FabricDesktop\sidecar.log` | The engine's log. Past 20 MB its older half is dropped. Attach it to a problem report if asked. |
| `%LOCALAPPDATA%\FabricDesktop\sidecar.prev.log` | The engine's log from the run before, kept when the app restarts the engine, so a crash's log survives. The support bundle includes both. |
| `%LOCALAPPDATA%\FabricDesktop\engine-crash.log` | Where the engine crashed in native code, by file and function, under a line for each start. On Windows it also lists faults the engine handled and ran on after; past 1 MB only the newest part is kept, and at a start the file becomes `engine-crash.prev.log`. Nothing is uploaded; the support bundle includes it. |
| `%LOCALAPPDATA%\FabricDesktop\app-crash.log` | Only after the app itself has crashed: when, which build and where. Nothing is uploaded; the support bundle includes it. |
| `%LOCALAPPDATA%\FabricDesktop\local-data\` | Local data projects (Preview): each project's settings, registered folders and database. See [Local data projects](local-data.md). |
| `%LOCALAPPDATA%\FabricDesktop\usage_imports\` | Measured usage you imported from Capacity Metrics app and Azure Cost Management exports (Preview), one file per import. See [Measured usage](finops/usage-import.md). |
| `%LOCALAPPDATA%\FabricDesktop\audit\audit-YYYY-MM.jsonl` | The audit trail: one line for each thing you ran or changed. See [Audit trail](user-guide.md#audit-trail). |
| `%LOCALAPPDATA%\FabricDesktop\files`, `onelake-cache` | Local copies of lakehouse data: files notebooks and the metadata framework read. Deleted when unused for 30 days (your organization can change that), or any time with `fabric-desktop clean-local`. |
| `%LOCALAPPDATA%\FabricDesktop\staging` | Nothing, normally. Each table write checks its schema in an empty table here and deletes it straight after; full copies older builds kept are deleted on that table's next write. A notebook's write kept on this PC for a background upload (`staging\_writes`) is deleted when its upload ends, succeeded, failed or cancelled; one left by an engine ended mid-upload goes a day later, whatever the retention setting. Skip unchanged keeps nothing here: its fingerprint is in the table's Delta log in OneLake. **Settings > Advanced > OneLake writes > Files on this PC** shows what's here, opens the folder and has **Delete left-overs**. |
| `%TEMP%\tpch_*` | Nothing, normally. The TPC-H data notebook generates its data here and deletes it when its write cell ends, whether or not the writes worked, or when the engine closes. A folder is only left when the engine was ended mid-run; **Settings > Advanced > OneLake writes > Files on this PC** lists it, opens it and deletes it. |
| `%LOCALAPPDATA%\FabricDesktop\integrations\` | External AI tools: connected tools and approvals (`integrations.sqlite`), their audit trail (`audit\audit-YYYY-MM.jsonl`, one line per request a tool made), and the local API's log (`http.log`, kept as `http.prev.log` past 5 MB). See [Connect your AI tool](ai/README.md). |
| `%LOCALAPPDATA%\FabricDesktop\*.json`, `*.jsonl` | Run history, favorites, pinned workspaces, schedules on this PC, the Estate X-ray's last scan. The run histories (`history.jsonl`, `schedule_runs.jsonl`) keep their newest rows: past 8 MB the older ones are dropped. |
| `%LOCALAPPDATA%\FabricDesktop\replays` | The app's copy of each replay bundle you opened. A bundle can hold a sample of the tables its notebook read, so a copy unused for 30 days (your organization can change that) is deleted like the local copies above; the bundle you opened stays where it was. |
| `%ProgramData%\FabricDesktop\policy.json` | Settings your organization fixed, if any. |
| `%USERPROFILE%\KratosForge\metadata` | The default folder for a new metadata project. You can pick another, outside OneDrive, and you should keep it in Git. Earlier versions used `Documents\FabricDesktop\metadata`, and a project still there in OneDrive is copied here on first use ([Files in OneDrive](troubleshooting.md#files-in-onedrive)). |
| `%USERPROFILE%\KratosForge\Exports` | Exports, only when Windows has moved Downloads into OneDrive. Otherwise they go to Downloads. |

## Use the command line

Some tasks are commands rather than screens, such as `fabric-desktop pipeline schedule` and `fabric-desktop clean-local`. On a PC with the app, run them through the launcher the app keeps at `%LOCALAPPDATA%\FabricDesktop\bin\kratosforge.cmd`. The app writes it each time it starts, pointing at the current engine, so start the app once first. From PowerShell:

```powershell
& "$env:LOCALAPPDATA\FabricDesktop\bin\kratosforge.cmd" --help
```

Put the command in place of `--help`, for example `... kratosforge.cmd clean-local`. Each command takes `--help` too. Where these pages write `fabric-desktop <command>`, this is how to run it on a PC. In a CI pipeline, install the engine with pip and call the `fabric-desktop` command instead ([Project checks in your CI pipeline](ci.md)).

## Uninstall

1. If you added schedules on this PC, remove them in **Monitor > KratosForge > Schedules** first, or let the script below remove them. They live in Windows Task Scheduler under the `FabricDesktop` folder.
2. Close the app. If it came from the MSI, uninstall it from **Settings > Apps > Installed apps** (that removes `kratosforge.exe` and its Start menu shortcut). Otherwise you delete `kratosforge.exe` (or `fabric-desktop.exe` on a copy that kept that name) yourself.
3. Remove the rest with [`uninstall-kratosforge.ps1`](https://github.com/KratosDataGod/KratosForge/blob/main/deploy/windows/uninstall-kratosforge.ps1), run as yourself in PowerShell (not as administrator):

   ```powershell
   .\uninstall-kratosforge.ps1             # keeps your notebooks, settings and stores
   .\uninstall-kratosforge.ps1 -RemoveData # deletes %LOCALAPPDATA%\FabricDesktop as well, except the audit trail
   .\uninstall-kratosforge.ps1 -RemoveData -RemoveAuditTrail # deletes the whole folder, audit trail included
   ```

   `-RemoveData` can't be undone. To keep your notebooks, settings and Academy progress, [make a backup](backup.md) first and save it outside the folder `-RemoveData` deletes.

   `-RemoveData` keeps the audit trails (`audit` and `integrations\audit` in that folder), because your organization may have to keep them. Ship or copy them first if they must outlive the PC, then add `-RemoveAuditTrail`.

   Add `-WhatIf` to see what it would remove, and `-AppPath <path to kratosforge.exe>` to delete a copy you placed yourself.

| The script removes | It keeps |
| --- | --- |
| The app's scheduled tasks (`\FabricDesktop\`, except the agent's task `\FabricDesktop\Agent`) | Your notebooks, settings, stores and backups in `%LOCALAPPDATA%\FabricDesktop`, unless you pass `-RemoveData`; the audit trail, unless you also pass `-RemoveAuditTrail` |
| The `kratosforge://` link handler (`HKCU\Software\Classes\kratosforge`) | `%ProgramData%\FabricDesktop` (your organization's policy file, the agent's folder) |
| The engine (`engine`) and the launchers AI tools and VS Code run (`bin`) | `KratosForge` in your profile, `Documents\FabricDesktop` from earlier versions, and your Git repositories |
| Every saved sign-in and token: `msal_cache.bin`, `fabric-view-signin.bin`, the Fabric view's browser profile (`fabric-view`), the app window's browser profile (`%LOCALAPPDATA%\com.kratosbi.fabricdesktop`), the link listener's token (`link-port`), the VS Code pairing hello (`editor-port`), sealed copies a cut-off save left behind (`*.tmp`), and the mail server password in Windows Credential Manager (`KratosForge/mail-server`) | VS Code's own settings and the KratosForge extension: remove the `fabric-desktop` MCP server and the extension in VS Code |
| `kratosforge.exe`, when you give `-AppPath` | Anything in Fabric: lakehouses, tables and notebooks you published stay where they are |

What stays when you keep your data holds no usable token: connected AI tools' and VS Code windows' tokens are stored only as hashes, and settings that are secrets stay encrypted for your Windows account ([Security](security.md)). Credential Manager entries you named yourself for a Databricks secret (`credman:<name>`) are yours, and stay.

## Going back to an older build

An update keeps everything in `%LOCALAPPDATA%\FabricDesktop`: each store is upgraded in place when the new build first opens it, and older builds can still open what newer ones saved. The folder carries a data format mark (`data-format.json`). If a future build ever has to change your data in a way older builds can't read, it raises that mark, and an older build then refuses to start rather than damage the data: the app and its commands say "saved by a newer KratosForge" and name the folder. To go back past such a build, restore a [backup](backup.md) taken before the upgrade, or run the newer build again. Builds made before the mark don't read it, so this protection starts with the build that adds it: the current Stable build and the builds before it would open the folder whatever its mark says.

## For developers: run from source

To work on KratosForge itself, see [CONTRIBUTING.md](https://github.com/KratosDataGod/KratosForge/blob/main/CONTRIBUTING.md). In short:

```powershell
cd sidecar
python -m pip install -e ".[dev]"
python -m pytest -q                                          # tests, no Fabric needed
$env:FABRIC_DESKTOP_PYTHON = (Get-Command python).Source    # the app uses this Python
cd ..\app\src-tauri
cargo run                                                    # needs Rust and the Tauri prerequisites
```

Builds you make yourself skip the update check and leave the sidecar as you installed it.

To run the sidecar with a Python of your own instead of the app's engine, set `FABRIC_DESKTOP_PYTHON` to its full path and pip-install the sidecar there. With it set, the startup check pip-installs the sidecar into that Python instead (it must be 3.12 or later). It installs the sidecar source published with the app's own build (`sidecar-source.zip` on its `build-<commit>` release), and refuses it unless it matches the SHA-256 in that release's `version.json`. It also leaves an editable (`pip install -e`) install alone.
