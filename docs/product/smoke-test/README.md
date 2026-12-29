# Tenant smoke test

The live test ([Live testing on your tenant](../../live-testing.md)) checks sign-in, the Fabric API, OneLake and Delta. The smoke test (PB-002) goes further. It runs ten core flows of the app on a real tenant, which is the evidence a launch to about 5,000 people needs. Part of each flow runs unattended from the command line, and a person ticks the rest in the app.

Each run's results are filed as `results-<date>.md` beside this page, such as [Run 11's](results-2026-11-17.md). The [7 and 8 December run](results-2026-12-08.md) covers all 144 features of the inventory, not only the flows.

It runs on a **workspace set aside for tests**, never on a production workspace or on the capacity that hosts one. It writes only through the live test and, with `--platform`, the platform flows. Both use the live test's guards and clean up after themselves (see [Before you start](../../live-testing.md#before-you-start)):

- the workspace's description must contain `fabric-desktop-live-test`;
- names that look like production, and Platform workspaces in the policy file, are refused;
- only `fdlt_<run id>` items it created, and the platform items in its own ledger, are deleted.

## Run it

On the PC where KratosForge is installed, with Settings › Advanced › App ID empty:

```powershell
fabric-desktop smoke-test --workspace <workspace id> --dry-run              # what it would do; writes nothing
fabric-desktop smoke-test --workspace <workspace id> --run-in-fabric        # asks "Run it?", then runs
```

- It signs in the way the app does, with Microsoft's Fabric CLI client and the Windows sign-in. If the app isn't signed in, the sign-in window opens.
- `--run-in-fabric` also runs the test notebook in Fabric (flow 6), which spends Spark capacity. Without it, that step is skipped.
- `--platform` adds the central platform flows 11 to 16, 18 and 19 (see [The platform flows](#the-platform-flows-11-to-16)).
- `--warehouse <warehouse id>` adds flow 17, the warehouse live check (see [Flow 17](#flow-17-the-warehouse-live-check)).
- `--yes` skips the question. Run with no terminal to answer in (a CI runner, a remote session), it never opens a sign-in window: sign in to KratosForge on that PC first, or a token it can't get without a window fails its step at once. Each step's name is printed as it starts, so a run that stops says where. `--out` picks the results folder (default `smoke-test-results`).
- The exit code is 0 when every automated step passed, 1 when one failed, and 2 when it wasn't run.

The run takes about 10 minutes, or up to 40 with `--run-in-fabric`. The by-hand part takes about an hour.

It writes `smoke-test-results/<run id>/summary.md` and `smoke.json`, with the live test's own results under `live/`. The summary lists every step and every flow, plus the by-hand checklist. None of the files holds a token. They do hold the workspace's name and id, so share them as you would those.

## The ten flows

| # | Flow | Features | Automated | By hand |
| --- | --- | --- | --- | --- |
| 1 | Install from the Preview release and start the engine | FEAT-SHL-01, FEAT-SHL-09 | The engine's version; DuckDB, Polars, delta-rs and PyArrow load | Install the Preview on a clean PC, start the app, check Settings › About |
| 2 | Sign in with Microsoft's Fabric CLI client, no app registration | FEAT-AUTH-01 | No App ID set; tokens for Fabric and OneLake. Tokens for Azure SQL (warehouse queries) and Kusto (warehouse Monitoring) come from Microsoft's Azure CLI sign-in app for the same account; they are recorded but don't fail the flow, since a policy may block that app ([permissions](../../permissions.md)) | Sign in and out from the app |
| 3 | List workspaces and open a lakehouse in the catalog | FEAT-FAB-02, FEAT-ONE-01 | The test workspace is in your workspace list; its items are listed | Open a lakehouse in Workspaces |
| 4 | Create a lakehouse; refuse an invalid name | FEAT-FAB-03 | `1 bad name` is refused before Fabric is called; the live test creates and reads a schema-enabled lakehouse | The refusal and suggestion in Create › Lakehouse |
| 5 | Notebook on the PC writes a table to OneLake | FEAT-NB-02, FEAT-ONE-05 | The live test's OneLake file and Delta checks, two writers at once through the notebook write path, a write lease on OneLake refusing a second writer, and a MERGE that keeps the table in the Fabric-safe profile (PB-003) | Run a notebook's cells on This PC and write a table |
| 6 | Publish the notebook and Run in Fabric; see it in Monitor | FEAT-FAB-06, FEAT-FAB-07 | Publish a notebook and read its cells back; with `--run-in-fabric`, run it in Fabric | Publish and Run in Fabric from the app; the run shows in Monitor › Runs |
| 7 | Prove the notebook on the PC and in Fabric | FEAT-PRV-01 | Nothing | Prove on the notebook from flow 5 |
| 8 | Metadata project: run Dev on the PC, promote to Test | FEAT-META-02, FEAT-META-09, FEAT-META-14 | Nothing | Run Dev on This PC; promote to Test mapped to the test workspace |
| 9 | The live test: dry run, run, cleanup | FEAT-OPS-04, FEAT-FAB-01, FEAT-ORC-04 | The whole live test with every opt-in check that `--all` runs, including the pipeline mailbox (not `model.bpa`, which needs a semantic model); it must pass and leave nothing behind | Optional: `live-test --agent-config` as the agent's identity (FEAT-AUTH-04) |
| 10 | Report a problem and save a support bundle; nothing personal in either | FEAT-SHL-10, FEAT-SHL-11 | A support bundle holds no token, user name, tenant id or workspace id | Read the Report a problem draft |

A flow counts as passed only when its automated part passed **and** every by-hand box is ticked. Flows 7 and 8 are by hand only.

## The platform flows (11 to 16)

With `--platform` (PB-052), the smoke test also sets up the central platform in the test workspace, uses it and deletes it again. Run `--dry-run --platform` first to see what it will make. Creating the items and calling UDF_Platform uses capacity.

| # | Flow | Features | Automated | By hand |
| --- | --- | --- | --- | --- |
| 11 | Finish or repair once, from empty | FEAT-MESH-01 | Refuse a workspace that already holds a platform; create LH_Meta, LH_Landing, SQL_Platform, UDF_Platform and VL_Platform; the platform tables are at this build's schema version | Platform › Settings shows the platform as ready |
| 12 | Finish or repair once, again or from a previous version | FEAT-MESH-01 | Run it again: every item is kept and nothing is created twice. With `--platform-upgrade`, take over the platform a previous build made and bring its schema up | For the upgrade, Finish setup from the Stable build first |
| 13 | Register a data product | FEAT-MESH-04 | Register project `fdlt_<run id>` and its product, and list it | With `--platform-keep`, see it in Data mesh › Products |
| 14 | Issue and look up surrogate keys | FEAT-MESH-02, FEAT-META-05 | Make a key table, issue keys for two business keys twice (same keys back), look one up | None |
| 15 | A policy exception, asked for, approved and ended | FEAT-GOV-03, FEAT-GOV-08 | Publish a warn-only policy, ask for an exception, approve it, see it active, end it | The same in Data mesh › Requests |
| 16 | Restrict a central lakehouse family | FEAT-ADM-11 | Only when a central lakehouse is set up in the test workspace; otherwise skipped | By hand only, for now: Optimize › Access › Who may read it (needs OneLake security on and a lakehouse with schemas), then check the OneLake security role in Fabric |
| 18 | Join the platform, as a team would | FEAT-MESH-01 | Join the platform the run made by workspace id (read only); it finds the same items setup made | On a second PC, Platform › Settings › Join shows it as ready |
| 19 | Import Fabric's domains | FEAT-MESH-04 | As a Fabric administrator: read Fabric's domains (nothing in Fabric changes), import them into the run's SQL_Platform, import again and see nothing change. Skipped, not failed, for someone who isn't a Fabric administrator | The counts flow 19 reports match the domains and subdomains in Fabric's Admin portal › Domains |

How a platform run goes:

1. **The UDF connection is by hand.** Fabric has no API to connect UDF_Platform to SQL_Platform. When the tables step finds no connection, the run stops and asks you to open UDF_Platform › Manage connections and add SQL_Platform with the alias `platform`, then press Enter. With `--yes` it doesn't wait: flow 11 fails and the rest are skipped.
2. **The upgrade from a previous version** can't be faked on a tenant. Before the run, install the Stable build, Finish setup with the test workspace as the platform workspace, then run the candidate with `--platform --platform-upgrade`. The person running it must already be a platform admin of that platform. The run takes over only items whose name and type are the platform's (a lakehouse's own SQL endpoint is fine), and refuses a workspace where another item has one of those names.
3. **Cleanup.** Every item id goes into `platform/platform-ledger.json` as soon as it exists. At the end, the items are deleted by id, what depends on SQL_Platform first, and the ledger marks each one `deleted`. Anything that can't be deleted is listed under "left behind" and fails the run. `--platform-keep` leaves everything in place to look at; delete it in Fabric afterwards.

## Flow 17: the warehouse live check

With `--warehouse <warehouse id>` (WR-218), the smoke test runs each local T-SQL case that [SQL compatibility](../../sql-compatibility.md) lists, from WR-206 to WR-217, in a Warehouse item in the test workspace. There are 31 cases, covering decimals, dates, ordering, text, arithmetic, tables, changes, scripts, views and session settings. Run `--dry-run --warehouse <id>` first to see the plan. The queries use the warehouse's capacity.

| # | Flow | Features | Automated | By hand |
| --- | --- | --- | --- | --- |
| 17 | Local T-SQL gives the test warehouse's answers, or the documented difference | FEAT-FAB-11, FEAT-SQL-01 | Each case's local, documented and warehouse answers, side by side | Send any case marked "docs are wrong" or "local differs" to the warehouse workstream |

For each case it records three answers:

- **Local:** what the local engine gives, worked out on this PC.
- **Documented:** what the docs say a warehouse gives. This is "not documented" where T-SQL's reference doesn't say.
- **Warehouse:** what the test warehouse gives.

Each case gets one of these verdicts:

- **As documented:** local matches the warehouse and the docs.
- **Documented difference:** the warehouse matches the docs, and local differs where the docs say it does.
- **Docs are wrong:** the warehouse doesn't match the docs.
- **Local matches the warehouse:** the case isn't documented, and local matches the warehouse. Its answer can go in the docs.
- **Local differs:** the case isn't documented, and local doesn't match the warehouse.

The last two are findings. They're recorded, but they don't fail the flow.

How it stays safe:

1. **The guards.** The workspace must pass the live test's guards. The warehouse must be a Warehouse item in that workspace, and its name mustn't look like production.
2. **The SQL is checked first.** Before anything connects, every case's SQL is read. A `SELECT` may read anything. Any other statement may only name tables in the scratch schema `fdlt_<run id>`. One case that breaks this stops the whole check.
3. **Only the scratch schema is created.** The scratch schema is the only thing the check creates. Each case runs in a transaction that is rolled back. At the end, whatever is left in the schema is dropped, then the schema itself, and the check makes sure it's gone. If it's still there, flow 17 fails and says so.

The results are in `warehouse/warehouse-check.md` and `warehouse-check.json`.

## Recording a run

1. Copy [RESULTS-TEMPLATE.md](RESULTS-TEMPLATE.md) to `results-<date>.md` in this folder and fill it in from the run's `summary.md` and the by-hand checks.
2. File each failure as a GitHub issue and link it from the results.
3. In `docs/product/FEATURE_INVENTORY.json`, change a feature's verification only when every flow that names it passed. Cite the results file as evidence, then run `python docs/product/tools/product_data.py all`.

Results never include tokens, tenant ids or personal data.
