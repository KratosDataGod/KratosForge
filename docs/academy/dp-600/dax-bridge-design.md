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
folder. The results go into this page before WR-890 starts.

## Open questions

- Can the installed client library be loaded without redistributing it, on both editions of Power BI
  Desktop? (spike)
- Is a non-admin engine discovery route reliable across versions? (spike)
- Licence for redistributing ADOMD.NET if needed (Chris).
- DAX Studio and Tabular Editor: launch them for diagnostics when installed, never embed (no change).
