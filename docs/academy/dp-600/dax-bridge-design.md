# Power BI Desktop DAX bridge: design (WR-889, ACP-30)

Status: **design, for Security review.** Chris approved the design and a read-only spike on his PC on
2026-12-09. No product code exists yet. Building `dax_lab` (WR-890) waits for Security's read of this
page and the spike's results.

## Goal

Let a learner write DAX in Academy and have the **real** engine evaluate it. That engine is the Analysis
Services instance that Power BI Desktop (free, Windows) runs on the learner's own PC. Grading compares
the engine's results with the exercise's expected results. KratosForge never evaluates DAX itself, and a
SQL translation is never shown as a DAX result.

## How it works

1. **The lab model is files.** Each DAX exercise ships a small `.pbip` project: TMDL model definition,
   a minimal report and seeded import data. Academy copies it into the learner's exercise workspace
   (the existing `workspace.py` folders), as it does for every exercise.
2. **Open it in Power BI Desktop.** The learner clicks *Open in Power BI Desktop*. KratosForge starts
   `PBIDesktop.exe` with the lab's `.pbip` path, the same way double-clicking the file would. Nothing is
   installed, and no other window is touched.
3. **Confirm the right window.** Through Microsoft's documented
   [Desktop Bridge](https://learn.microsoft.com/power-bi/developer/agentic/power-bi-desktop-bridge-overview)
   (named pipe `pbi-desktop-bridge-{processId}`, JSON-RPC 2.0), Academy calls `application.state.get/v1`
   and continues only when `currentFilePath` is the lab's own `.pbip`. When the learner edits the
   model as TMDL in Academy, `file.reload/v1` reloads it from disk. If the bridge is off by policy
   (`DesktopNamedPipeBridge = 0`), Academy says so and offers the result-prediction fallback.
4. **Find the engine.** Power BI Desktop runs its engine (`msmdsrv.exe`) on a random localhost port with
   a GUID database name. The documented route is the
   [external tools interface](https://learn.microsoft.com/power-bi/transform-model/desktop-external-tools),
   which passes `%server%` and `%database%` to a registered tool; registering needs a file in a
   Program Files folder (administrator rights). The spike checks a non-admin route as well: the engine
   process that is a child of the confirmed Power BI Desktop process, and the port it listens on
   (localhost only). Whichever route ships must be one Microsoft documents or one that only reads
   process and port information; the spike reports which.
5. **Run the query.** A small helper sends the learner's DAX query to `localhost:<port>` with the
   Analysis Services client library (ADOMD.NET), as the current Windows user, and returns rows as JSON
   to the engine. The spike checks whether Power BI Desktop's own installed copy of the client library
   can be used, so KratosForge doesn't need to redistribute it. The licence question goes to Chris
   before any build.
6. **Grade.** `dax_lab` compares the result rows with the expected rows (column names, order when the
   exercise says so, numeric tolerance), and can run fixed test queries over the learner's measure
   (`DEFINE MEASURE ... EVALUATE ...`) for several filter contexts. A pass is EXTERNAL VERIFIED and names
   the engine: "Power BI Desktop (Analysis Services), version x".

## Safety rules

- **Read-only.** Only DAX queries go to the engine: text that starts with `DEFINE` or `EVALUATE` (after
  comments and whitespace). XMLA, TMSL, MDX, DMX and DMV `SELECT` are refused before anything is sent.
  Microsoft says processing commands against the Desktop model aren't supported, and the bridge never
  writes model metadata; model changes go through TMDL files plus `file.reload/v1`.
- **Only the lab's window.** No query is sent unless the bridge confirms that the target Power BI
  Desktop process has the lab's own `.pbip` open. Other open files are never queried, reloaded or read.
- **Localhost only.** The helper connects to `localhost` and the discovered port only; no other server
  names are accepted, including from exercise files.
- **Bounded.** Query text size cap, a timeout (the command is cancelled), a row cap on results and a cap
  on cell text, as the other adapters already have.
- **No secrets.** Windows integrated auth on localhost; no tokens, passwords or connection strings are
  stored or logged.
- **Honest labels.** Without Power BI Desktop, or when the bridge is off, the exercise becomes result
  prediction, labelled knowledge, with reference results recorded from Power BI Desktop.

## Spike (approved 2026-12-09, read-only, Chris's PC)

1. Check Power BI Desktop is installed and record its version (Store or installer edition).
2. Build a tiny `.pbip` (one table, one measure, seeded rows) in a scratch folder.
3. Open it in Power BI Desktop; through the bridge, read `bridge.manifest` and `application.state.get/v1`.
4. Find the engine's port without administrator rights.
5. Run one `EVALUATE` query through the installed client library and compare the result with the
   expected rows.
6. Close Power BI Desktop's window for the scratch file only, and delete the scratch folder.

No Fabric sign-in, no network calls, no changes to Power BI Desktop's settings or the External Tools
folder. Results are below.

## Spike results (2026-12-10)

Run on Chris's PC under Security's four spike conditions (read-only, scratch folder only, nothing
kept). Only versions and yes/no outcomes are recorded here.

| Check | Result |
|---|---|
| Power BI Desktop edition and version | Microsoft Store, 2.160.1151.0 (x64) |
| `PBIDesktop.exe` and the client library signed by Microsoft | Yes |
| Lab `.pbip` opens cleanly | Yes, with a PBIR report (see below) |
| Bridge pipe present, with no setting changed | Yes |
| Bridge methods | `application.state.get/v1`, `report.snapshot.capture/v1`, `report.snapshot.capture/v2`, `file.reload/v1` (no DAX method; `bridge.manifest` has no version or policy fields) |
| `currentFilePath` is the lab `.pbip` | Yes |
| `GetNamedPipeServerProcessId` returns the Power BI Desktop process | Yes |
| Engine found as a child of that process, without administrator rights | Yes (`msmdsrv.exe` 2025.170.97.16, ready in about a second) |
| Engine listens on loopback only | Yes |
| One catalog, name matches the GUID pattern | Yes |
| Installed client library usable without redistributing it | Yes (`Microsoft.PowerBI.AdomdClient.dll` 17.0.97.16, .NET Framework 4.6.2, Windows PowerShell 5.1) |
| `EVALUATE ROW("x", 1+1)` | 2 |
| `SUMMARIZECOLUMNS` over the seeded rows | East 15, West 20 (as expected) |
| `DEFINE MEASURE` average | 11.6666666666667 (as expected) |
| Only the spike's own window closed; scratch folder deleted | Yes |

What this changes in the design:

- **Lab reports must be PBIR.** A hand-written PBIR-Legacy `report.json` made Desktop show an error and
  not load the report; Microsoft documents that `report.json` doesn't support external editing. Lab
  projects use `definition.pbism` 4.2, TMDL (`compatibilityLevel` 1601) and a PBIR `definition/` folder.
- **Queries go through ADOMD to the loopback engine port.** The bridge confirms the window and reloads
  TMDL; it can't run DAX.
- **Engine discovery** uses the non-admin route: the `msmdsrv.exe` whose parent is the confirmed
  Power BI Desktop process, and its loopback listening port. External Tools registration isn't needed.
- **Bridge client details.** Calls need an `args` object in `params`. While a report is broken, every
  call returns `HostNotReady` (retryable) without end, so the client has a total timeout and then
  tells the learner to check Power BI Desktop.
- **Client library loading.** Loading reports a type-load error for the cloud sign-in types (a
  dependency Desktop doesn't ship beside it). Local connections work; the loader ignores only that
  error, for those types.
- Not yet checked: the installer (non-Store) edition, and whether the bridge is on by default on a
  fresh install.

## Security conditions for WR-890 (Security read, 2026-12-09)

1. **Pipe identity.** `GetNamedPipeServerProcessId` equals the confirmed Power BI Desktop process, and its
   image is a Microsoft-signed binary. JSON-RPC replies are size-capped and type-checked. Only
   `application.state.get/v1`, `bridge.manifest` and `file.reload/v1` are called.
2. **Engine identity, before every query.** The port belongs to an `msmdsrv.exe` whose parent is that
   process, listening on loopback only. The connection string holds only the exact loopback address
   the engine listens on (`127.0.0.1` or `[::1]`, never `localhost`), the integer port and a
   GUID-pattern database name.
3. **Query filter.** `//`, `--` and `/* */` comments are stripped before the `DEFINE`/`EVALUATE` check,
   and XML envelope markers are refused. Caps on size, time (with cancel), rows and cells.
4. **Client library.** Loaded only from Power BI Desktop's protected install folder after a Microsoft
   Authenticode check. Any helper starts by its full path, without a shell.
5. **Files.** TMDL writes stay inside the lab workspace, symlinks refused; `file.reload/v1` only for the
   confirmed lab path.
6. **Logs** hold no DAX text or result rows, only counts and timings.

## Open questions

- Installer (non-Store) edition: same results? (check on first WR-890 test run)
- Licence: the spike shows the installed library can be used in place, so no redistribution is
  planned. Chris confirms before WR-890 ships.
- DAX Studio and Tabular Editor: launch them for diagnostics when installed, never embed (no change).
