# Feature inventory

This is the registry of what KratosForge actually does, how sure we are, and what
should happen next for each capability. It is the starting point for every product decision in
[the product backlog](PRODUCT_BACKLOG.md) and [the prioritized roadmap](PRIORITIZED_ROADMAP.md).

- **Source of truth:** [FEATURE_INVENTORY.json](FEATURE_INVENTORY.json), validated by
  [schema/feature-inventory.schema.json](schema/feature-inventory.schema.json).
- **This page:** the tables between `BEGIN GENERATED` and `END GENERATED` markers are written by
  `python docs/product/tools/product_data.py render`. Edit the JSON, never those tables.
- **Assessed against:** main at commit `b7b04cc` on 2026-10-17, then refreshed against `9715e28`
  the same day for the PRs merged in between (#89 to #134). The refresh re-read only the features
  those PRs touched and added four new rows. Refreshed again against `be3e45b` on 2026-10-22 for
  the PRs merged from #135 to #559: 25 rows were added for features those PRs shipped, and the
  rows whose status they changed were re-read. Rows neither refresh touched still describe `b7b04cc`.
  Merged is not accepted: these rows wait for the implementation review.

## How this inventory was taken

| What was done | Result |
| --- | --- |
| Read the engine (`sidecar/fabric_desktop`), the UI (`app/ui`), the shell (`app/src-tauri`) and the workflows | Every feature row names the files that implement it |
| Ran the engine test suite with `pytest` on Linux, Python 3.13 | 656 passed, 2 skipped (TPC-H extension, one POSIX-only test) |
| Ran the UI tests with `node --test app/tests/ui.test.cjs` | 23 passed |
| Tried `cargo test` in `app/src-tauri` | Could not build on Linux (`gdk-3.0` missing). CI never runs `cargo test` either, so the Rust tests in `watchdog.rs` and `main.rs` are unverified |
| Drove the engine over its stdin protocol and the `fabric-desktop` CLI with local data only | Settings, notebooks, cell runs, Spark shim, jobs preview, metadata init/run/tests/promote check, CLI help, agent check and support bundle behaved as described in each row's evidence |
| Compared each page in `docs/` with the code | Mismatches are listed as limitations and collected in backlog items PB-010 and PB-077 |

| Refresh at `9715e28`: re-read the code of every PR merged since `b7b04cc`, reran the engine and UI tests | Engine tests: 1405 passed, 2 skipped. UI tests: 51 passed. Browser tests in `app/tests/browser` not run (Playwright not installed; CI does not run them either) |
| Refresh at `be3e45b` (2026-10-22): read the PRs merged from #135 to #559, added rows for what they shipped and re-read rows they changed; ran the engine, UI and browser tests | Engine tests: 3926 passed, 74 skipped (Linux, Python 3.13). `ui.test.cjs` passed. Browser tests: 285 passed (Playwright, Chromium). No tenant, no Windows app |

**Not done:** no Fabric tenant was used, the Windows app was not started, and CI was not run.
Nothing in this inventory claims that local execution is equivalent to Fabric execution; that claim
needs a passing Prove run for the notebook in question.

## Status and verification

Status says what exists. Verification says how sure we are, and is tracked separately so a feature
can be Implemented and still Unverified.

| Status | Meaning |
| --- | --- |
| Implemented | Works as described through its intended surface |
| Partially Implemented | Some of the described capability exists |
| Implemented but Not Exposed | Code exists, but its intended user can't reach it (no screen, no command) |
| Implemented but Unreliable | Exposed, but a known defect makes results untrustworthy |
| Documented Only | Described in docs with no code |
| Missing | Neither docs nor code |
| Planned | An approved plan or open PR exists, but nothing is on main |
| Deprecated | Kept for compatibility and being replaced |

| Verification | Meaning |
| --- | --- |
| Verified | The behavior a user receives was observed working in this assessment, end to end, on its target environment |
| Partially Verified | Automated tests exercise the logic (usually with Fabric faked), or part of the flow was observed |
| Unverified | Code reading only, or someone else's report |

Evidence kinds: `test` (a test that ran and passed here), `smoke` (observed by driving the engine or
CLI here), `code` (read in the source), `doc` (stated in docs), `report` (someone else's
observation, such as the maintainer's tenant), `absent` (looked for and not found).

Because the Windows app and Fabric were out of reach, only features whose user-facing surface is the
engine boundary or the CLI could reach Verified. That is why Verified is small; it is not a judgement
on quality.

<!-- BEGIN GENERATED: summary -->
| Status | Verified | Partially Verified | Unverified | Total |
| --- | ---: | ---: | ---: | ---: |
| Implemented | 3 | 120 | 3 | 126 |
| Partially Implemented | 0 | 11 | 2 | 13 |
| Implemented but Not Exposed | 0 | 4 | 1 | 5 |
| Missing | 0 | 0 | 2 | 2 |
| Planned | 0 | 0 | 4 | 4 |
| **Total** | **3** | **135** | **12** | **150** |
<!-- END GENERATED: summary -->

## What the inventory shows

1. **Breadth is real, live proof is not.** Most features are Implemented and backed by passing
   tests, but those tests fake Fabric. The live test harness (FEAT-OPS-04) has never run, so every
   Fabric-facing row stays Partially Verified until the tenant smoke test (PB-002).
2. **Some capabilities are built but unreachable.** At `b7b04cc` these were the TOML job runner,
   column lineage, reliability objectives and agent status records; since then column lineage
   (#124), agent status (#133) and the incident methods (#125) gained screens, and local data
   projects (FEAT-LDE-01) arrived with no screen yet. A text search of `app/ui` at `b7b04cc` found no caller for
   30 of the 275 methods in the engine's allowlist, including `meta_preflight`, `meta_lineage`,
   the six incident methods, `platform_revoke`, `receipts_list` and
   `run_job`. Some may be called through computed names, so treat 30 as an upper bound.
3. **One feature gives wrong answers:** the compute check flags notebooks that use
   `notebookutils.variableLibrary` as Fabric-only, although they run on the PC (FEAT-NB-07).
   Related parity defects are listed under FEAT-NB-04, FEAT-NB-05, FEAT-SQL-02 and FEAT-ORC-01.
4. **The Rust shell is untested in CI.** The watchdog, embedded sign-in and update integrity checks
   have tests that never run (FEAT-SHL-03, FEAT-FAB-05, FEAT-SHL-09).
5. **Docs and code disagree in places**, mostly docs lagging behind code (security.md says there is
   no redaction or SBOM; agent.md says workload views read agent status) and a few where docs promise
   more than code does (Report a problem, endorsed items, Preview labels).
6. **Specialist programs own most open work.** Planned rows point at the Git-native, enterprise
   readiness, AI integration, SQL, governance and FinOps workstreams rather than restating them.

## Feature index

<!-- BEGIN GENERATED: index -->
### Local Development and Execution

| Id | Feature | Status | Verification | Where people reach it | Next action |
| --- | --- | --- | --- | --- | --- |
| [FEAT-NB-02](#feat-nb-02) | Run cells on this PC | Implemented | Partially Verified | Notebook page | Keep. |
| [FEAT-NB-04](#feat-nb-04) | Spark DataFrame API on this PC | Partially Implemented | Partially Verified | Notebook cells | Close the gaps the supported-API table in notebook-spark-on-this-pc.md lists; a Prove run of a MERGE, UPDATE and DELETE notebook is still to do (PB-015). |
| [FEAT-NB-05](#feat-nb-05) | notebookutils and mssparkutils on this PC | Partially Implemented | Partially Verified | Notebook cells | Blocked only by a live tenant run (WR-502, 2026-11-09): the Preview rows on a tenant. |
| [FEAT-NB-07](#feat-nb-07) | Where a notebook can run (compute check) | Implemented | Partially Verified | Notebook ribbon > Runs on | AST analyzer with an Unknown outcome (PB-014). |
| [FEAT-PRV-04](#feat-prv-04) | Environment profile | Partially Implemented | Partially Verified | Prove > Packages only | Package source is decided (IT wheel folder, then PyPI if policy allows; #1765). Next: Fabric Environment items and drift shown before a run (PB-016). |
| [FEAT-META-02](#feat-meta-02) | Metadata runs on this PC | Implemented | Partially Verified | Data mesh > Entities > Run | Keep; add late-arriving rows and source deletes (FD-117). |
| [FEAT-META-14](#feat-meta-14) | Environments: Tables in and Runs on | Implemented | Partially Verified | Data mesh > Deploy > Environments | Blocked only by a live tenant run (WR-502, 2026-11-09): the runner notebook on a tenant (PB-002). |
| [FEAT-LDE-01](#feat-lde-01) | Local data projects | Implemented but Not Exposed | Partially Verified | None yet (engine calls only) | local_query, local_explain, Delta writes and transformation steps are checked like a managed local run; screens still wait on the mockup. |
| [FEAT-NB-21](#feat-nb-21) | Notebook environments | Implemented | Partially Verified | Notebook status bar > Environment | Blocked only by a live tenant run (WR-502, 2026-11-10): run on a tenant before the Preview tag comes off. #421 and #539 claimed no backlog item, so no implementation review is owed. |
| [FEAT-NB-22](#feat-nb-22) | Notebook sessions | Implemented | Partially Verified | Notebook status bar > Sessions | Blocked only by a live tenant run (WR-502, 2026-11-10): run on a tenant before the Preview tag comes off. #561 claimed no backlog item, so no implementation review is owed. |
| [FEAT-NB-26](#feat-nb-26) | Databricks notebooks on this PC | Implemented | Partially Verified | Notebook cells | Implementation review of PR #371. |

### SQL, Python, and Notebook Development

| Id | Feature | Status | Verification | Where people reach it | Next action |
| --- | --- | --- | --- | --- | --- |
| [FEAT-FAB-11](#feat-fab-11) | Fabric Warehouse development | Partially Implemented | Partially Verified | Workspaces > warehouse > Warehouse page | Blocked only by a live tenant run (WR-502, 2026-11-09): a warehouse query from the app itself on a tenant. The WH-19 Monitoring tab and phases 4-5 are additions that need Chris's go. |
| [FEAT-NB-01](#feat-nb-01) | Notebooks on this PC | Implemented | Partially Verified | Create > Notebook, notebook page | The Parameters bar now applies to Fabric and side by side runs (#635), which closes Chris's 2026-10-23 'later' ask. |
| [FEAT-NB-06](#feat-nb-06) | Run other notebooks and magics | Implemented | Partially Verified | Notebook cells | Implementation review of the magics PRs. |
| [FEAT-SQL-01](#feat-sql-01) | SQL query page | Implemented | Partially Verified | Workspaces > lakehouse > SQL query | SQL editor rows are tracked by the warehouse program now (WH-08 Messages and Chart merged). |
| [FEAT-SQL-02](#feat-sql-02) | %%sql cells | Partially Implemented | Partially Verified | Notebook cells | Make a MERGE/UPDATE/DELETE cell end with a visible 'skipped on this PC' status instead of ok (PB-013). |
| [FEAT-EXT-04](#feat-ext-04) | Debugger for notebooks | Partially Implemented | Partially Verified | Notebook line numbers, Variables pane, View tab | Implementation review of PR #387; decide whether pipeline runs need step-through. |
| [FEAT-SQL-03](#feat-sql-03) | Fabric SQL dialect compatibility analyzer | Implemented | Partially Verified | SQL page | Blocked only by a live tenant run (WR-502, 2026-11-09): its verdicts compared with a Fabric Warehouse run on a tenant (HD-054). |
| [FEAT-NB-12](#feat-nb-12) | Notebook import and export formats | Implemented | Partially Verified | Home > Import; a notebook's Home tab > Export | Blocked only by a live tenant run (WR-502, 2026-11-10): run on a tenant before the Preview tag comes off. #350 claimed no backlog item; the feature's review was done with PB-118 (Accepted). |
| [FEAT-NB-13](#feat-nb-13) | Notebook folders | Implemented | Partially Verified | All notebooks | Implementation review of PR #444. |
| [FEAT-NB-14](#feat-nb-14) | Notebook version history | Implemented | Partially Verified | Notebook ribbon > Versions | Implementation review of PR #346, #461. |
| [FEAT-NB-15](#feat-nb-15) | Notebook comments | Implemented | Partially Verified | Notebook cells and the Comments panel | Implementation review of PR #388. |
| [FEAT-NB-16](#feat-nb-16) | Notebook resources | Implemented | Partially Verified | Notebook > Resources | Implementation review of PR #376. |
| [FEAT-NB-17](#feat-nb-17) | Notebook files and editing Fabric notebooks on this PC | Implemented | Partially Verified | All notebooks; Workspaces item preview > Edit on this PC | Run on a tenant before the Preview tag comes off, and the PB-109 implementation review when that item moves to In review. #320 claimed notebook program ids, not a backlog item. |
| [FEAT-NB-25](#feat-nb-25) | Rich notebook outputs and charts | Implemented | Partially Verified | Notebook cell output | Blocked only by a live tenant run (WR-502, 2026-11-10): run on a tenant before the Preview tag comes off. #385 to #552 claimed no backlog item, so no implementation review is owed. |

### Data Engineering and Transformation

| Id | Feature | Status | Verification | Where people reach it | Next action |
| --- | --- | --- | --- | --- | --- |
| [FEAT-ONE-05](#feat-one-05) | Fabric-safe Delta writes to OneLake | Implemented | Partially Verified | Every write path | Blocked only by a live tenant run (WR-502, 2026-11-09): MERGE on OneLake in the live test (PB-003). Direct Lake on zstd passed a live check on 2026-11-03 (kf_tenant_test). |
| [FEAT-NB-11](#feat-nb-11) | TOML job runner | Implemented but Not Exposed | Partially Verified | CLI only (fabric-desktop preview\|run) | Decide: expose jobs in the app or mark them a CLI/agent feature and document so (PB-079). |
| [FEAT-META-01](#feat-meta-01) | Metadata project, layers and entities | Implemented | Partially Verified | Data mesh > Design | Keep. |
| [FEAT-META-04](#feat-meta-04) | Custom code: hooks, steps and Python checks | Implemented | Partially Verified | Entity TOML | Keep. |

### Pipelines and Orchestration

| Id | Feature | Status | Verification | Where people reach it | Next action |
| --- | --- | --- | --- | --- | --- |
| [FEAT-FAB-08](#feat-fab-08) | Fabric schedules | Implemented | Partially Verified | Notebook ribbon, Monitor > Fabric > Schedules | Allow editing a schedule's time; use the quiet token path in all_schedules. |
| [FEAT-FAB-10](#feat-fab-10) | Data Factory items: pipelines, copy jobs, dataflows and connections | Partially Implemented | Partially Verified | Pipelines page > Open from workspace, Copy jobs, Dataflows and Connections tabs | DF-8 deploy through the platform repo needs Chris's go; confirm the copy job and dataflow portal addresses for Open in Fabric. |
| [FEAT-MESH-03](#feat-mesh-03) | Landing zone and source registry | Partially Implemented | Partially Verified | Platform > Landing zone | Landing copy job requests (stage 4.1) and platform-repo landing zones merged; try on a tenant. |
| [FEAT-ORC-01](#feat-orc-01) | PC schedules | Implemented | Partially Verified | Notebook ribbon, Data mesh, Monitor > KratosForge > Schedules | Agent schedules cover Linux; Windows Task Scheduler runs need a Windows check. |
| [FEAT-ORC-02](#feat-orc-02) | Headless agent | Implemented | Partially Verified | CLI and agent.toml (no UI) | Blocked only by a live tenant run (WR-502, 2026-11-09): the headless agent on a tenant. |
| [FEAT-ORC-04](#feat-orc-04) | Fabric pipeline mailbox | Implemented | Partially Verified | Fabric pipeline notebook + agent | Blocked only by a live tenant run (WR-502, 2026-11-09): the mailbox once on a tenant, recording the writer's identity. |
| [FEAT-ORC-06](#feat-orc-06) | Multiple workers | Partially Implemented | Partially Verified | agent.toml settings; no screen | Run the mailbox on a tenant (PB-049), then build the app labels (multi-worker.md step 4). |
| [FEAT-ORC-07](#feat-orc-07) | Fabric pipeline definitions on this PC | Implemented | Partially Verified | fabric-desktop pipeline (CLI) and the external-tool capabilities; no screen | ORCH-002 activity registry, after Chris approves |
| [FEAT-ORC-08](#feat-orc-08) | Running pipelines on this PC | Implemented | Partially Verified | Create > Pipeline, Pipelines page, Monitor > Runs | P6 PC schedules for pipelines merged (#791); P5 Copy data and P7 rerun from failure need Chris's go. |
| [FEAT-ORC-09](#feat-orc-09) | Pipeline activity compatibility registry | Implemented | Partially Verified | fabric-desktop pipeline (CLI); no screen | Registry v7 on main; review with ORC-08. |
| [FEAT-ORC-10](#feat-orc-10) | Fabric pipeline runs and activity runs | Implemented | Partially Verified | Monitor > Runs (pipeline, copy job and dataflow runs in Fabric) | Run on a tenant before Preview comes off, and #640 and #653 reviewed with PB-107 when that item moves to In review. |

### Fabric Integration and Deployment

| Id | Feature | Status | Verification | Where people reach it | Next action |
| --- | --- | --- | --- | --- | --- |
| [FEAT-FAB-01](#feat-fab-01) | Fabric REST client | Implemented | Partially Verified | Used by most pages | Blocked only by a live tenant run (WR-502, 2026-11-09): the live test harness on a non-production workspace (PB-002). |
| [FEAT-FAB-02](#feat-fab-02) | Workspaces page and item listing | Implemented | Partially Verified | Workspaces | Keep; offer actions beyond Open for non-lakehouse items when their workstreams add them. |
| [FEAT-FAB-03](#feat-fab-03) | Create lakehouses | Implemented | Partially Verified | Create, Home, workspace page, command bar | Keep. |
| [FEAT-FAB-05](#feat-fab-05) | Embedded Fabric portal and Monitoring hub | Implemented | Partially Verified | Fabric, Monitor | Check in the Windows app that a look-alike host opens in the browser (PB-008 review). |
| [FEAT-FAB-06](#feat-fab-06) | Publish notebooks to Fabric | Implemented | Partially Verified | Notebook ribbon > Publish to Fabric | Blocked only by a live tenant run (WR-502, 2026-11-09): publish, and publish after a rename, in the tenant smoke test (PB-002). |
| [FEAT-FAB-07](#feat-fab-07) | Run in Fabric | Implemented | Partially Verified | Notebook ribbon (Runs on: Fabric) | Blocked only by a live tenant run (WR-502, 2026-11-09): Run in Fabric in the tenant smoke test (PB-002). Cancel in Monitor > Runs and the tray (PB-043) is an addition, not a verification gap. |
| [FEAT-FAB-09](#feat-fab-09) | Fabric Environment items and Spark settings | Partially Implemented | Unverified | Engine and CLI: fabric-desktop env-drift (read only); no screen yet | Read on a tenant (PB-002 run); show drift in the run dialog after a UX check; part 2 (pin from an item, attach a notebook) needs Chris's go (PB-016). |
| [FEAT-FAB-12](#feat-fab-12) | Fabric workspace Git integration | Planned | Unverified | None | Owned by the Git-native program (Phase 2). |
| [FEAT-FAB-13](#feat-fab-13) | Deployment pipelines and item-definition deploy | Planned | Unverified | None | Owned by the Git-native program (Phase 3, FD-120); reuse metadata promote gates. |
| [FEAT-ONE-01](#feat-one-01) | OneLake catalog | Implemented | Partially Verified | OneLake > Catalog | Unify environment-word lists between Python and JS (catalog-groups.js vs shortcut_center.py). |
| [FEAT-META-08](#feat-meta-08) | Compare, meaningful diffs and promote impact | Implemented | Partially Verified | Entity > Compare, Deploy > promote impact | Batch the compare for large tables. |
| [FEAT-META-09](#feat-meta-09) | Promote Dev to Test to Prod | Implemented | Partially Verified | Data mesh > Deploy > Environments | Release rollback (scale plan 5.3) and decision D1 (require a pushed commit for Test/Prod). |
| [FEAT-META-10](#feat-meta-10) | Release records | Implemented | Partially Verified | Promote card notes | Merge PR #113 (release records read Git through the Git layer); add a release list view. |
| [FEAT-META-13](#feat-meta-13) | Direct Lake semantic model | Implemented | Partially Verified | Data mesh > Deploy > Semantic model | Blocked only by a live tenant run (WR-502, 2026-11-09): the Direct Lake model in the tenant smoke test (PB-002). |
| [FEAT-NB-23](#feat-nb-23) | Run the last cell on Fabric | Implemented | Partially Verified | Notebook cell ⋯ menu > Run on Fabric (Spark) | Blocked only by a live tenant run (WR-502, 2026-11-09): the Fabric step on a tenant before Preview comes off. |
| [FEAT-META-19](#feat-meta-19) | Semantic models to and from Apache Ossie | Implemented | Partially Verified | Semantic model tab > Apache Ossie card | Blocked only by a live tenant run (WR-502, 2026-11-09): a round trip on a real semantic model before Preview comes off. |
| [FEAT-FAB-14](#feat-fab-14) | App Studio | Implemented | Partially Verified | Create > Applications > App Studio | Live publish on kf_tenant_test, then the acceptance card. |
| [FEAT-META-20](#feat-meta-20) | Semantic model analysis | Implemented but Not Exposed | Partially Verified | None (engine only) | Owned by the TMDL thread; a screen needs a mockup and Chris's tap. |

### Enterprise Shared Services

| Id | Feature | Status | Verification | Where people reach it | Next action |
| --- | --- | --- | --- | --- | --- |
| [FEAT-ONE-03](#feat-one-03) | OneLake shortcut command center | Implemented | Partially Verified | OneLake > Shortcuts | Blocked only by a live tenant run (WR-502, 2026-11-09): the agent's scheduled shortcut check on a tenant (docs/agent.md, Verify on your tenant step 10; PB-053). |
| [FEAT-META-05](#feat-meta-05) | Surrogate keys | Implemented | Partially Verified | Data mesh > Surrogate keys | Merge the batch-limited key reads (PB-068, #847). |
| [FEAT-META-15](#feat-meta-15) | Variable library and source systems | Implemented | Partially Verified | Data mesh > Source systems | Keep. |
| [FEAT-MESH-01](#feat-mesh-01) | Central platform | Implemented | Partially Verified | Platform | Blocked only by a live tenant run (WR-502, 2026-11-09): setup, the UDF executing_user and T-SQL on a tenant (platform.md lists these unverified). |
| [FEAT-MESH-02](#feat-mesh-02) | Central business keys | Implemented | Partially Verified | Settings > Platform > Keys (Create, Join existing, Move keys in); Data mesh > Surrogate keys > Move keys; Platform > Business keys | Blocked only by a live tenant run (WR-502, 2026-11-09): keys moved into the shared Keys workspace on a tenant (PB-002). azure-setup.md and metadata-guide.md already describe the shared keys database first. |
| [FEAT-MESH-04](#feat-mesh-04) | Data mesh: domains, products, links, glossary | Implemented | Partially Verified | Data mesh: Home, Domains, Products, Requests and Project tabs | Blocked only by a live tenant run (WR-502, 2026-11-09): the endorsement live checks on Chris's tenant run. |

### Data Governance and Quality

| Id | Feature | Status | Verification | Where people reach it | Next action |
| --- | --- | --- | --- | --- | --- |
| [FEAT-ONE-02](#feat-one-02) | Endorsed items scope | Missing | Unverified | OneLake > Catalog (greyed out) | The filter stays off and its reason now says where endorsement shows (#856): the admin tenant scan reads only data products' items (#627, FEAT-MESH-04). Reading it for every catalog item is still missing (PB-083). |
| [FEAT-ONE-04](#feat-one-04) | OneLake access review and data access roles | Implemented | Partially Verified | OneLake > Access | Blocked only by a live tenant run (WR-502, 2026-11-09): access review and data access roles in the tenant smoke test (PB-002). |
| [FEAT-PRV-02](#feat-prv-02) | Output verification rules | Implemented | Partially Verified | Prove panel | Reuse for SQL and metadata compare (one comparison engine). |
| [FEAT-META-03](#feat-meta-03) | Checks, quarantine and replay | Implemented | Partially Verified | Entity page > Quarantine | QA-002: replay open and compute change now check the save first (#661). |
| [FEAT-META-07](#feat-meta-07) | Schema drift review and schema evolution | Implemented | Partially Verified | Entity page > Drift | Cover landing and link sources (inference: not read); widen in place once delta-rs writes typeWidening and Fabric readers are proven on such a table. |
| [FEAT-META-16](#feat-meta-16) | Profiling and rule suggestions | Implemented | Partially Verified | Entity > Profile | Keep. |
| [FEAT-META-17](#feat-meta-17) | Column lineage | Implemented | Partially Verified | Entity page > Lineage > Columns | Implementation review of PR #124. |
| [FEAT-GOV-01](#feat-gov-01) | Freshness promises and Teams alerts | Implemented | Partially Verified | Entity > Freshness, Home | Merge with incidents so a late table posts once (agent.md notes duplicates). |
| [FEAT-GOV-02](#feat-gov-02) | Project tests gate promote | Implemented | Partially Verified | Data mesh > Quality > Tests | Fold into the Git program's validation framework (FD-113). |
| [FEAT-GOV-03](#feat-gov-03) | Governance exceptions | Implemented | Partially Verified | Data mesh > Quality > Exceptions, Data mesh > Requests, Platform > Govern > Governance | Product owner decides whether exceptions.toml joins the request flow or FD-129 is narrowed to policy exceptions (PB-059 review finding 1). |
| [FEAT-GOV-05](#feat-gov-05) | Enterprise governance policy registry and offline validation | Partially Implemented | Partially Verified | None | Block deploy on a Block policy too (promote is gated by GOV-003), and the governance stories that follow it |
| [FEAT-GOV-06](#feat-gov-06) | Sensitive data classification | Missing | Unverified | None | Owned by the governance foundation thread; complement Fabric's sensitivity labels, don't duplicate them. |
| [FEAT-GOV-07](#feat-gov-07) | Reliability objectives | Implemented but Not Exposed | Partially Verified | None (agent incidents only) | Show in the workload page with incidents (PB-047). |
| [FEAT-MESH-05](#feat-mesh-05) | Breaking-change check for data products | Implemented | Partially Verified | Promote card | Versioned contracts (#701): accepted versions and deprecation dates block only readers that need it. |
| [FEAT-GOV-08](#feat-gov-08) | Governance requests | Implemented | Partially Verified | Data mesh > Requests | Governance steps 8 and 12 wait on Chris's two read-only PC checks. |
| [FEAT-GOV-09](#feat-gov-09) | Best-practice checks and templates | Implemented | Partially Verified | Platform > Governance > Best practices; data product checklist | Blocked only by a live tenant run (WR-502, 2026-11-09): a live BPA run and central policies on a tenant. |

### Developer Experience and Productivity

| Id | Feature | Status | Verification | Where people reach it | Next action |
| --- | --- | --- | --- | --- | --- |
| [FEAT-SHL-04](#feat-shl-04) | Left rail, pages and command bar | Implemented | Partially Verified | Rail, Ctrl+K | Keep; add keyboard tests for the command bar. |
| [FEAT-SHL-05](#feat-shl-05) | No Preview tags; organization policy can turn off untried features | Implemented | Partially Verified | Settings (a note only when the organization's policy turns features off) | A later clean-up removes the previewTag(), preview() and previewMarked() calls that no longer mark anything. |
| [FEAT-SHL-06](#feat-shl-06) | Plain-language errors and activity tray | Implemented | Partially Verified | Top bar bell | Feed incidents and agent status into the bell once incident screens exist (PB-047). |
| [FEAT-FAB-04](#feat-fab-04) | Item preview panel | Implemented | Partially Verified | Workspaces > item | None for downloads: a previewed file is removed once read, a download stops at 200 MB, and one left behind goes at the next start (PB-087). |
| [FEAT-NB-08](#feat-nb-08) | Autocomplete and variables pane | Implemented | Partially Verified | Notebook editor, View > Variables | Merge the %%sql column completion PR for PB-027, then verify it on a real lakehouse. |
| [FEAT-NB-09](#feat-nb-09) | Cell dependencies and stale cells | Implemented | Partially Verified | Notebook View and Run tabs | Add UI to declare depends_on (engine reads it, no UI sets it); mark stale on a new Delta version. |
| [FEAT-NB-10](#feat-nb-10) | New notebook wizard | Implemented | Partially Verified | Create > Notebook from a template | Add the entry point from a lakehouse table (plan Stage 3). |
| [FEAT-ADM-04](#feat-adm-04) | Ready to work checklist | Implemented | Partially Verified | None | Implementation review of PR #94 |
| [FEAT-REL-02](#feat-rel-02) | Documentation site | Implemented | Unverified | GitHub Pages | Docs audit about every 50 merged PRs; audit 16 (WR-502, 2026-11-09) covers to #2312. |
| [FEAT-GIT-01](#feat-git-01) | Source control | Implemented | Partially Verified | Source control (bottom of the rail) | Capacity repository drift report against Fabric (#696, Preview); Fabric workspace Git (FEAT-FAB-12) still planned. |
| [FEAT-NB-18](#feat-nb-18) | Notebook cell editing | Implemented | Partially Verified | Notebook editor | Implementation review of PR #338, #347, #383, #390, #473. |
| [FEAT-NB-19](#feat-nb-19) | Notebook IntelliSense | Implemented | Partially Verified | Notebook code cells | Implementation review of PR #354. |
| [FEAT-NB-20](#feat-nb-20) | Format code in notebooks | Implemented | Partially Verified | Notebook: Format button on each code cell; Edit and Home tabs > Format notebook; cell ··· menu > Format cell | Implementation review of PR #470, #486, #491. |
| [FEAT-DEV-01](#feat-dev-01) | Profile | Implemented | Partially Verified | Account menu > Profile | Proof Forged from Prove, Journey and Achievements tabs (KF-DX-002); implementation review of #598. |
| [FEAT-DEV-02](#feat-dev-02) | Motion and effects | Implemented | Partially Verified | Settings > Motion and effects | Draft #449 style guide waits on Chris; keep effects subordinate to work (brief section 8). |
| [FEAT-DEV-03](#feat-dev-03) | Pop-out windows | Implemented | Partially Verified | Monitor > Pop out | Blocked only by a live tenant run (WR-502, 2026-11-10): run on a tenant before the Preview tag comes off. #557 and #558 claimed no backlog item, so no implementation review is owed. |
| [FEAT-DEV-04](#feat-dev-04) | Learn | Implemented | Partially Verified | Learn (bottom of the left rail) | Quality reads PB-119 (Learn v1) for the next acceptance card; GD-07 and GD-09 are not built (PB-122). |
| [FEAT-DEV-05](#feat-dev-05) | Academy | Implemented | Partially Verified | Academy (bottom of the left rail) | The DP-600 Academy program extends it; Fabric-verified checks (ACD-014) and a Kusto emulator need Chris's go. |
| [FEAT-DEV-06](#feat-dev-06) | Ranks | Implemented | Partially Verified | Profile > Ranks (when progression is on) | Mastery lane owns further work; rank art comes from Chris. |

### Enterprise Administration and FinOps

| Id | Feature | Status | Verification | Where people reach it | Next action |
| --- | --- | --- | --- | --- | --- |
| [FEAT-SHL-08](#feat-shl-08) | Settings and the organization policy file | Implemented | Partially Verified | Settings (locked values show 'Set by your organization') | Missing keys through the enterprise program (PB-061); #569 closed the ten audit bugs #411 to #420. |
| [FEAT-SHL-10](#feat-shl-10) | Report a problem with redaction | Implemented | Partially Verified | Account menu, Settings > Help, command bar | Keep. The user guide says what a report takes out (tenant name, email addresses), which matches the code. |
| [FEAT-SHL-11](#feat-shl-11) | Support bundle | Implemented | Verified | Settings > Help and about > More help > Save support bundle; CLI fabric-desktop support-bundle | Keep. Settings saves the bundle after showing what it holds (#1679), as FD-138 asks. |
| [FEAT-PRV-05](#feat-prv-05) | Scorecard and run measurement | Implemented | Partially Verified | Prove > Full scorecard | Measure the kernel child process when it is on (FD-119). |
| [FEAT-META-18](#feat-meta-18) | Estate X-ray and adopt | Implemented | Partially Verified | Home > Estate X-ray | Keep. |
| [FEAT-ORC-05](#feat-orc-05) | Agent status records | Implemented | Partially Verified | Monitor > KratosForge > Operations > Agents | Implementation review of PR #133. |
| [FEAT-OPS-01](#feat-ops-01) | Workload inventory and workload page | Implemented | Partially Verified | Monitor > KratosForge > Operations > Workloads, Home > Your workloads | Shared ownership (stage 2B); an 'on agents' view. |
| [FEAT-OPS-02](#feat-ops-02) | Incidents | Implemented | Partially Verified | Monitor > KratosForge > Operations > Incidents (Chris used it in unit testing, 2026-10-18) | Simplified incident management (PB-105) builds on these incidents; implementation review of PRs #125 and #127 |
| [FEAT-OPS-03](#feat-ops-03) | Monitor: runs from every place | Implemented | Partially Verified | Monitor > Runs | Fabric pipeline runs (FEAT-ORC-10) join this list after the Data Factory mockup. |
| [FEAT-ADM-01](#feat-adm-01) | Cost estimates | Implemented | Partially Verified | Optimize > Cost and savings | Calibrate against the Capacity Metrics app and label every number (PB-050) |
| [FEAT-ADM-06](#feat-adm-06) | Opt-in telemetry | Implemented | Partially Verified | None | Implementation review of PR #121; nothing is sent until someone opts in and a connection string exists |
| [FEAT-ADM-07](#feat-adm-07) | Capacity of each environment | Implemented | Partially Verified | Optimize > Cost and savings; Data mesh > Environments | Blocked only by a live tenant run (WR-502, 2026-11-09): a check against a live tenant's capacities (PB-002). |
| [FEAT-ADM-08](#feat-adm-08) | Risk check before a run | Implemented | Partially Verified | Run in Fabric and Data mesh deploy confirms; Settings | Blocked only by a live tenant run (WR-502, 2026-11-09): the risk check on a tenant before the Preview tag comes off. |
| [FEAT-ADM-09](#feat-adm-09) | Where to run a notebook (placement advice) | Implemented | Partially Verified | MCP and local API tool fabric_desktop_placement_advice (read only); no screen yet | Blocked only by a live tenant run (WR-502, 2026-11-10): run on a tenant before the Preview tag comes off. #276's review was done with PB-017 (Accepted). |
| [FEAT-ADM-10](#feat-adm-10) | Measured usage import | Implemented | Partially Verified | Optimize > Cost and savings | Blocked only by a live tenant run (WR-502, 2026-11-10): run on a tenant before the Preview tag comes off. #153's review was done with PB-089 (Accepted). |
| [FEAT-ADM-11](#feat-adm-11) | Optimize and the central lakehouse | Implemented | Partially Verified | Optimize | Blocked only by a live tenant run (WR-502, 2026-11-09): Optimize's central lakehouse set up on a tenant. |
| [FEAT-ADM-12](#feat-adm-12) | Fabric Excellence Assessment | Implemented | Partially Verified | Optimize > Assessment > Excellence | Owned by the FEA thread; a live read on kf_tenant_test needs Chris's go. |
| [FEAT-ADM-13](#feat-adm-13) | Enterprise Savings Intelligence | Partially Implemented | Partially Verified | Optimize > Cost and savings > Compare platforms | Owned by the ESI thread; a ledger view needs a mockup and Chris's tap. |

### Extensibility, APIs, CLI, and MCP

| Id | Feature | Status | Verification | Where people reach it | Next action |
| --- | --- | --- | --- | --- | --- |
| [FEAT-EXT-01](#feat-ext-01) | Command-line interface | Implemented | Verified | Terminal | Add backup/restore (PR #91) and an mcp command (PR-AI-002). |
| [FEAT-EXT-02](#feat-ext-02) | MCP server and local API for external AI tools | Implemented | Partially Verified | None | Finish the client checklist on Windows with a Fabric sign-in for each named AI tool (PB-096); HD-006 and HD-014 harden approvals and workspace limits |
| [FEAT-EXT-03](#feat-ext-03) | Extensions | Planned | Unverified | None | Owned by the Git-native program (FD-132..135). |
| [FEAT-EXT-05](#feat-ext-05) | Engines and connection profiles | Implemented | Partially Verified | Notebook > engine picker; Settings > Connection profiles | Screens after a mockup; never install databricks-connect into the engine (ADR-004). |
| [FEAT-EXT-06](#feat-ext-06) | VS Code integration | Implemented | Partially Verified | Notebook Home > Open in VS Code; Settings > Integrations | Phase 2b (KratosForge · This PC in VS Code's kernel picker) merged; Windows check by a person, then Marketplace. |
| [FEAT-EXT-07](#feat-ext-07) | Mobile companion | Implemented but Not Exposed | Unverified | Settings > Mobile companion tab, shown only when the engine's developer flag is on; phone screens in Expo Go | Chris's own PoC trial on his PC and phone; then decide on the cloud relay (needs his go). |

### Security and Enterprise Readiness

| Id | Feature | Status | Verification | Where people reach it | Next action |
| --- | --- | --- | --- | --- | --- |
| [FEAT-SHL-02](#feat-shl-02) | RPC method allowlist and error redaction | Implemented | Verified | Engine boundary (no UI) | Keep; generate METHODS from the capability registry once PR-AI-003 merges so the two lists can't drift. |
| [FEAT-SHL-07](#feat-shl-07) | Accessibility basics | Implemented | Partially Verified | Whole app | Fix the automated audit's findings (#905), then run the Narrator and keyboard pass on Windows (PB-063 part 2). |
| [FEAT-SHL-09](#feat-shl-09) | Self-update, channels and engine install | Implemented | Partially Verified | Startup check, Settings > Updates | Code signing (PB-001); Rust tests in CI (PB-071). |
| [FEAT-AUTH-01](#feat-auth-01) | Sign-in with no app registration | Implemented | Partially Verified | Sign-in callout, account menu | Blocked only by a live tenant run (WR-502, 2026-11-09): sign-in in the tenant smoke test (PB-002). |
| [FEAT-AUTH-02](#feat-auth-02) | Own app registration and tenant allow-list | Implemented | Partially Verified | Settings > Account | Keep. |
| [FEAT-AUTH-03](#feat-auth-03) | Token cache | Implemented | Partially Verified | None (background) | Chris restarts and signs in on Windows on Stable 3633b4a to confirm (PB-005 review). |
| [FEAT-AUTH-04](#feat-auth-04) | Unattended credentials for the agent | Implemented | Partially Verified | agent.toml (no UI) | Blocked only by a live tenant run (WR-502, 2026-11-09): a service principal on a tenant with the live test's --agent-config (PB-002). |
| [FEAT-PRV-03](#feat-prv-03) | Run receipts | Implemented | Partially Verified | Prove > Receipt | Feed receipts into the audit trail (FD-125, PR #89). |
| [FEAT-GOV-04](#feat-gov-04) | Who can promote and separation of duties | Implemented | Partially Verified | Promote card | The HD-030 switch still lives in each project's environments.toml, where a project can turn it off (#744 moves it to the organization's policy); test the same Entra user promoting from two PCs. |
| [FEAT-ADM-02](#feat-adm-02) | Audit trail | Implemented | Partially Verified | None | HD-017: the chain notices lines deleted from the end, and the user guide says how to clear a reported gap. |
| [FEAT-ADM-05](#feat-adm-05) | Local data retention | Implemented | Partially Verified | None | Implementation review of PR #95 |
| [FEAT-SEC-01](#feat-sec-01) | Code signing | Planned | Unverified | None | Chris creates the Azure Trusted Signing account (D-C3) (PB-001). |
| [FEAT-SEC-02](#feat-sec-02) | Content Security Policy | Implemented | Partially Verified | None | HD-052 checks URL sinks in the UI and shows only picture types as images; check under WebView2 on Windows. |
| [FEAT-SEC-03](#feat-sec-03) | Supply chain: pinned packages, audit, SBOM, provenance | Implemented | Unverified | Releases | SH-8: docs and Codex review workflow actions pinned by commit (#674). |

### Reliability, Testing, and Performance

| Id | Feature | Status | Verification | Where people reach it | Next action |
| --- | --- | --- | --- | --- | --- |
| [FEAT-SHL-01](#feat-shl-01) | Desktop shell and local engine | Implemented | Partially Verified | Whole app | Blocked only by a live tenant run (WR-502, 2026-11-09): the Windows smoke test of ten core flows on a non-production tenant (PB-002). |
| [FEAT-SHL-03](#feat-shl-03) | Watchdog time limits on engine calls | Partially Implemented | Unverified | Every page (implicit) | Move long calls (sign-in, Fabric calls) off the single pipe (PB-072); cargo test runs in CI since #244. |
| [FEAT-NB-03](#feat-nb-03) | Notebooks in their own process | Implemented | Partially Verified | Settings > Preview features (off by default) | Make it the default after a Windows trial; add per-cell time and memory limits (Prove FD-110). |
| [FEAT-PRV-01](#feat-prv-01) | Prove this notebook | Implemented | Partially Verified | Notebook ribbon > Prove | Blocked only by a live tenant run (WR-502, 2026-11-09): one proof on a tenant (PB-002). The column heatmap (plan Stage 3) is an addition. |
| [FEAT-PRV-06](#feat-prv-06) | Side by side and the TPC-H benchmark | Implemented | Partially Verified | Notebook ribbon > Side by side | Chris's SF1 local run is 65 s vs 101 s before (1.9x); keep the benchmark and retire correctness checks into Prove (PB-076). |
| [FEAT-META-06](#feat-meta-06) | Large tables: preflight, batches, merge writes and file manifest | Implemented | Partially Verified | Automatic in runs; batch_by in entity TOML | Build the run dialog (mockup first) and vacuum orphan files after a stopped batch (FD-114). |
| [FEAT-META-11](#feat-meta-11) | Table history and restore | Implemented | Partially Verified | Entity > History | Keep; downstream rebuild guidance in the dialog. |
| [FEAT-META-12](#feat-meta-12) | Table health, optimize and retention | Implemented | Partially Verified | Data mesh > Quality > Table health | Keep. |
| [FEAT-ORC-03](#feat-orc-03) | OneLake write leases | Implemented | Partially Verified | None (agent) | Blocked only by a live tenant run (WR-502, 2026-11-09): OneLake conditional requests in the live test (PB-003). |
| [FEAT-OPS-04](#feat-ops-04) | Live test harness | Implemented | Partially Verified | CLI only | Blocked only by a live tenant run (WR-502, 2026-11-09): Chris runs it on a non-production workspace (PB-002). |
| [FEAT-ADM-03](#feat-adm-03) | Backup and restore of local state | Implemented | Partially Verified | None | Implementation review of PR #91; HD-005 (restore removes the stale WAL and verifies) is a P0 fix |
| [FEAT-REL-01](#feat-rel-01) | Continuous release channels | Implemented | Unverified | Settings > Updates | Per-build release assets for pinning and rollback (PB-064). |
| [FEAT-NB-24](#feat-nb-24) | Validate a notebook | Implemented | Partially Verified | Notebook ribbon > Validate | Blocked only by a live tenant run (WR-502, 2026-11-10): run on a tenant before the Preview tag comes off. #282 claimed no backlog item, so no implementation review is owed. |
<!-- END GENERATED: index -->

## Feature details

<!-- BEGIN GENERATED: details -->
### FEAT-SHL-01

**Desktop shell and local engine.** Tauri 2 exe hosting the plain-JS UI and a Python engine spoken to over JSON lines on stdin/stdout, with no network listener.

- **Pillar and category:** Platform foundation; Reliability, Testing, and Performance
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Whole app
- **Evidence:** test: sidecar/tests/test_local.py::test_server_reports_errors_without_crashing (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_notebook.py::test_server_keeps_prints_out_of_the_protocol_and_speaks_utf8; smoke: python -m fabric_desktop.server driven over stdin in this assessment (environment, notebooks, cells, jobs, metadata calls answered; an unknown method was refused); absent: Windows app not run: this assessment ran on Linux; app/src-tauri cargo test could not build (gdk-3.0 missing); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Smoke flows passed on all three builds; the app restarted its engine by itself after the engine process was stopped)
- **Source:** `app/src-tauri/src/main.rs`, `sidecar/fabric_desktop/server.py`, `sidecar/fabric_desktop/service.py`
- **Tests:** `sidecar/tests/test_local.py`, `sidecar/tests/test_notebook.py`
- **Docs:** [docs/architecture.md](../architecture.md)
- **Known limitations:** All RPC calls are serialized behind one mutex (main.rs rpc); calls outside the watchdog's quick list have no time limit, so a long Fabric call blocks every page. Windows only for the desktop app; the engine and agent also run on Linux.
- **Pull requests and issues:** [#1210](https://github.com/KratosDataGod/KratosForge/pull/1210), [#1254](https://github.com/KratosDataGod/KratosForge/pull/1254), [#1274](https://github.com/KratosDataGod/KratosForge/pull/1274), [#1338](https://github.com/KratosDataGod/KratosForge/pull/1338), [#1342](https://github.com/KratosDataGod/KratosForge/pull/1342), [#1363](https://github.com/KratosDataGod/KratosForge/pull/1363), [#1401](https://github.com/KratosDataGod/KratosForge/pull/1401), [#1430](https://github.com/KratosDataGod/KratosForge/pull/1430), [#1431](https://github.com/KratosDataGod/KratosForge/pull/1431), [#1490](https://github.com/KratosDataGod/KratosForge/pull/1490), [#1502](https://github.com/KratosDataGod/KratosForge/pull/1502), [#1512](https://github.com/KratosDataGod/KratosForge/pull/1512), [#1596](https://github.com/KratosDataGod/KratosForge/pull/1596), [#1699](https://github.com/KratosDataGod/KratosForge/pull/1699), [#1768](https://github.com/KratosDataGod/KratosForge/pull/1768), [#1769](https://github.com/KratosDataGod/KratosForge/pull/1769), [#1836](https://github.com/KratosDataGod/KratosForge/pull/1836), [#1839](https://github.com/KratosDataGod/KratosForge/pull/1839), [#1846](https://github.com/KratosDataGod/KratosForge/pull/1846), [#1872](https://github.com/KratosDataGod/KratosForge/pull/1872), [#1887](https://github.com/KratosDataGod/KratosForge/pull/1887), [#1892](https://github.com/KratosDataGod/KratosForge/pull/1892), [#1956](https://github.com/KratosDataGod/KratosForge/pull/1956), [#1958](https://github.com/KratosDataGod/KratosForge/pull/1958), [#1993](https://github.com/KratosDataGod/KratosForge/pull/1993), [#2021](https://github.com/KratosDataGod/KratosForge/pull/2021), [#2045](https://github.com/KratosDataGod/KratosForge/pull/2045), [#2050](https://github.com/KratosDataGod/KratosForge/pull/2050), [#2055](https://github.com/KratosDataGod/KratosForge/pull/2055), [#2058](https://github.com/KratosDataGod/KratosForge/pull/2058), [#2072](https://github.com/KratosDataGod/KratosForge/pull/2072), [#2078](https://github.com/KratosDataGod/KratosForge/pull/2078), [#2143](https://github.com/KratosDataGod/KratosForge/pull/2143), [#2148](https://github.com/KratosDataGod/KratosForge/pull/2148), [#2161](https://github.com/KratosDataGod/KratosForge/pull/2161), [#2185](https://github.com/KratosDataGod/KratosForge/pull/2185), [#2188](https://github.com/KratosDataGod/KratosForge/pull/2188), [#2191](https://github.com/KratosDataGod/KratosForge/pull/2191), [#2196](https://github.com/KratosDataGod/KratosForge/pull/2196), [#2198](https://github.com/KratosDataGod/KratosForge/pull/2198), [#2205](https://github.com/KratosDataGod/KratosForge/pull/2205), [#2207](https://github.com/KratosDataGod/KratosForge/pull/2207), [#2220](https://github.com/KratosDataGod/KratosForge/pull/2220), [#2223](https://github.com/KratosDataGod/KratosForge/pull/2223), [#2228](https://github.com/KratosDataGod/KratosForge/pull/2228), [#2230](https://github.com/KratosDataGod/KratosForge/pull/2230), [#2231](https://github.com/KratosDataGod/KratosForge/pull/2231), [#2233](https://github.com/KratosDataGod/KratosForge/pull/2233), [#2236](https://github.com/KratosDataGod/KratosForge/pull/2236), [#2256](https://github.com/KratosDataGod/KratosForge/pull/2256), [#2262](https://github.com/KratosDataGod/KratosForge/pull/2262), [#2280](https://github.com/KratosDataGod/KratosForge/pull/2280), [#2281](https://github.com/KratosDataGod/KratosForge/pull/2281), [#2282](https://github.com/KratosDataGod/KratosForge/pull/2282), [#2285](https://github.com/KratosDataGod/KratosForge/pull/2285), [#2287](https://github.com/KratosDataGod/KratosForge/pull/2287), [#2291](https://github.com/KratosDataGod/KratosForge/pull/2291), [#2294](https://github.com/KratosDataGod/KratosForge/pull/2294), [#2300](https://github.com/KratosDataGod/KratosForge/pull/2300), [#2315](https://github.com/KratosDataGod/KratosForge/pull/2315), [#2316](https://github.com/KratosDataGod/KratosForge/pull/2316), [#2317](https://github.com/KratosDataGod/KratosForge/pull/2317), [#2319](https://github.com/KratosDataGod/KratosForge/pull/2319), [#2329](https://github.com/KratosDataGod/KratosForge/pull/2329), [#2330](https://github.com/KratosDataGod/KratosForge/pull/2330), [#2335](https://github.com/KratosDataGod/KratosForge/pull/2335), [#2336](https://github.com/KratosDataGod/KratosForge/pull/2336), [#2339](https://github.com/KratosDataGod/KratosForge/pull/2339), [#2341](https://github.com/KratosDataGod/KratosForge/pull/2341), [#2342](https://github.com/KratosDataGod/KratosForge/pull/2342), [#2343](https://github.com/KratosDataGod/KratosForge/pull/2343), [#2345](https://github.com/KratosDataGod/KratosForge/pull/2345), [#2350](https://github.com/KratosDataGod/KratosForge/pull/2350), [#2374](https://github.com/KratosDataGod/KratosForge/pull/2374), [#2381](https://github.com/KratosDataGod/KratosForge/pull/2381), [#2384](https://github.com/KratosDataGod/KratosForge/pull/2384), [#2386](https://github.com/KratosDataGod/KratosForge/pull/2386), [#2387](https://github.com/KratosDataGod/KratosForge/pull/2387), [#2392](https://github.com/KratosDataGod/KratosForge/pull/2392), [#2398](https://github.com/KratosDataGod/KratosForge/pull/2398), [#2399](https://github.com/KratosDataGod/KratosForge/pull/2399), [#2400](https://github.com/KratosDataGod/KratosForge/pull/2400), [#2401](https://github.com/KratosDataGod/KratosForge/pull/2401), [#2403](https://github.com/KratosDataGod/KratosForge/pull/2403), [#2405](https://github.com/KratosDataGod/KratosForge/pull/2405), [#2407](https://github.com/KratosDataGod/KratosForge/pull/2407), [#2413](https://github.com/KratosDataGod/KratosForge/pull/2413), [#2415](https://github.com/KratosDataGod/KratosForge/pull/2415), [#2418](https://github.com/KratosDataGod/KratosForge/pull/2418), [#2420](https://github.com/KratosDataGod/KratosForge/pull/2420), [#2426](https://github.com/KratosDataGod/KratosForge/pull/2426), [#2427](https://github.com/KratosDataGod/KratosForge/pull/2427), [#2429](https://github.com/KratosDataGod/KratosForge/pull/2429), [#2431](https://github.com/KratosDataGod/KratosForge/pull/2431), [#2432](https://github.com/KratosDataGod/KratosForge/pull/2432), [#2436](https://github.com/KratosDataGod/KratosForge/pull/2436), [#2440](https://github.com/KratosDataGod/KratosForge/pull/2440), [#2442](https://github.com/KratosDataGod/KratosForge/pull/2442), [#2444](https://github.com/KratosDataGod/KratosForge/pull/2444), [#2458](https://github.com/KratosDataGod/KratosForge/pull/2458), [#2460](https://github.com/KratosDataGod/KratosForge/pull/2460), [#2465](https://github.com/KratosDataGod/KratosForge/pull/2465), [#2470](https://github.com/KratosDataGod/KratosForge/pull/2470), [#2476](https://github.com/KratosDataGod/KratosForge/pull/2476), [#2484](https://github.com/KratosDataGod/KratosForge/pull/2484), [#2485](https://github.com/KratosDataGod/KratosForge/pull/2485), [#2494](https://github.com/KratosDataGod/KratosForge/pull/2494), [#2498](https://github.com/KratosDataGod/KratosForge/pull/2498), [#2501](https://github.com/KratosDataGod/KratosForge/pull/2501), [#2509](https://github.com/KratosDataGod/KratosForge/pull/2509), [#2514](https://github.com/KratosDataGod/KratosForge/pull/2514), [#2517](https://github.com/KratosDataGod/KratosForge/pull/2517), [#2523](https://github.com/KratosDataGod/KratosForge/pull/2523), [#2525](https://github.com/KratosDataGod/KratosForge/pull/2525), [#2532](https://github.com/KratosDataGod/KratosForge/pull/2532), [#2534](https://github.com/KratosDataGod/KratosForge/pull/2534), [#2536](https://github.com/KratosDataGod/KratosForge/pull/2536), [#2538](https://github.com/KratosDataGod/KratosForge/pull/2538), [#2547](https://github.com/KratosDataGod/KratosForge/pull/2547), [#2548](https://github.com/KratosDataGod/KratosForge/pull/2548), [#2558](https://github.com/KratosDataGod/KratosForge/pull/2558), [#2567](https://github.com/KratosDataGod/KratosForge/pull/2567), [#2586](https://github.com/KratosDataGod/KratosForge/pull/2586), [#2634](https://github.com/KratosDataGod/KratosForge/pull/2634), [#2636](https://github.com/KratosDataGod/KratosForge/pull/2636), [#2651](https://github.com/KratosDataGod/KratosForge/pull/2651), [#2652](https://github.com/KratosDataGod/KratosForge/pull/2652), [#2653](https://github.com/KratosDataGod/KratosForge/pull/2653), [#2681](https://github.com/KratosDataGod/KratosForge/pull/2681), [#2725](https://github.com/KratosDataGod/KratosForge/pull/2725), [#2730](https://github.com/KratosDataGod/KratosForge/pull/2730), [#2752](https://github.com/KratosDataGod/KratosForge/pull/2752), [#2774](https://github.com/KratosDataGod/KratosForge/pull/2774), [#2776](https://github.com/KratosDataGod/KratosForge/pull/2776), [#2784](https://github.com/KratosDataGod/KratosForge/pull/2784), [#2821](https://github.com/KratosDataGod/KratosForge/pull/2821), [#2823](https://github.com/KratosDataGod/KratosForge/pull/2823), [#2827](https://github.com/KratosDataGod/KratosForge/pull/2827), [#2834](https://github.com/KratosDataGod/KratosForge/pull/2834), [#2849](https://github.com/KratosDataGod/KratosForge/pull/2849), [#2853](https://github.com/KratosDataGod/KratosForge/pull/2853), [#2859](https://github.com/KratosDataGod/KratosForge/pull/2859), [#2869](https://github.com/KratosDataGod/KratosForge/pull/2869), [#2871](https://github.com/KratosDataGod/KratosForge/pull/2871), [#2875](https://github.com/KratosDataGod/KratosForge/pull/2875), [#2897](https://github.com/KratosDataGod/KratosForge/pull/2897), [#2903](https://github.com/KratosDataGod/KratosForge/pull/2903), [#2916](https://github.com/KratosDataGod/KratosForge/pull/2916), [#2917](https://github.com/KratosDataGod/KratosForge/pull/2917), [#2926](https://github.com/KratosDataGod/KratosForge/pull/2926), [#2927](https://github.com/KratosDataGod/KratosForge/pull/2927), [#2929](https://github.com/KratosDataGod/KratosForge/pull/2929), [#2942](https://github.com/KratosDataGod/KratosForge/pull/2942), [#2946](https://github.com/KratosDataGod/KratosForge/pull/2946), [#2947](https://github.com/KratosDataGod/KratosForge/pull/2947), [#2948](https://github.com/KratosDataGod/KratosForge/pull/2948), [#2951](https://github.com/KratosDataGod/KratosForge/pull/2951), [#2961](https://github.com/KratosDataGod/KratosForge/pull/2961), [#2974](https://github.com/KratosDataGod/KratosForge/pull/2974), [#3005](https://github.com/KratosDataGod/KratosForge/pull/3005), [#3008](https://github.com/KratosDataGod/KratosForge/pull/3008), [#3012](https://github.com/KratosDataGod/KratosForge/pull/3012), [#3032](https://github.com/KratosDataGod/KratosForge/pull/3032), [#3038](https://github.com/KratosDataGod/KratosForge/pull/3038), [#3042](https://github.com/KratosDataGod/KratosForge/pull/3042), [#3044](https://github.com/KratosDataGod/KratosForge/pull/3044), [#3051](https://github.com/KratosDataGod/KratosForge/pull/3051), [#3068](https://github.com/KratosDataGod/KratosForge/pull/3068), [#3072](https://github.com/KratosDataGod/KratosForge/pull/3072), [#3086](https://github.com/KratosDataGod/KratosForge/pull/3086), [#3088](https://github.com/KratosDataGod/KratosForge/pull/3088), [#3091](https://github.com/KratosDataGod/KratosForge/pull/3091), [#3093](https://github.com/KratosDataGod/KratosForge/pull/3093), [#3100](https://github.com/KratosDataGod/KratosForge/pull/3100), [#3111](https://github.com/KratosDataGod/KratosForge/pull/3111), [#3114](https://github.com/KratosDataGod/KratosForge/pull/3114), [#3125](https://github.com/KratosDataGod/KratosForge/pull/3125), [#3126](https://github.com/KratosDataGod/KratosForge/pull/3126), [#3127](https://github.com/KratosDataGod/KratosForge/pull/3127), [#3129](https://github.com/KratosDataGod/KratosForge/pull/3129), [#3139](https://github.com/KratosDataGod/KratosForge/pull/3139), [#3144](https://github.com/KratosDataGod/KratosForge/pull/3144), [#3153](https://github.com/KratosDataGod/KratosForge/pull/3153), [#3158](https://github.com/KratosDataGod/KratosForge/pull/3158), [#3159](https://github.com/KratosDataGod/KratosForge/pull/3159), [#3168](https://github.com/KratosDataGod/KratosForge/pull/3168), [#3173](https://github.com/KratosDataGod/KratosForge/pull/3173), [#3174](https://github.com/KratosDataGod/KratosForge/pull/3174), [#3177](https://github.com/KratosDataGod/KratosForge/pull/3177), [#3191](https://github.com/KratosDataGod/KratosForge/pull/3191), [#3202](https://github.com/KratosDataGod/KratosForge/pull/3202), [#3203](https://github.com/KratosDataGod/KratosForge/pull/3203), [#3224](https://github.com/KratosDataGod/KratosForge/pull/3224), [#3225](https://github.com/KratosDataGod/KratosForge/pull/3225), [#3232](https://github.com/KratosDataGod/KratosForge/pull/3232), [#3240](https://github.com/KratosDataGod/KratosForge/pull/3240), [#3241](https://github.com/KratosDataGod/KratosForge/pull/3241), [#3247](https://github.com/KratosDataGod/KratosForge/pull/3247), [#3267](https://github.com/KratosDataGod/KratosForge/pull/3267), [#3268](https://github.com/KratosDataGod/KratosForge/pull/3268), [#3312](https://github.com/KratosDataGod/KratosForge/pull/3312), [#3319](https://github.com/KratosDataGod/KratosForge/pull/3319), [#3321](https://github.com/KratosDataGod/KratosForge/pull/3321), [#3325](https://github.com/KratosDataGod/KratosForge/pull/3325), [#3363](https://github.com/KratosDataGod/KratosForge/pull/3363), [#3379](https://github.com/KratosDataGod/KratosForge/pull/3379), [#3380](https://github.com/KratosDataGod/KratosForge/pull/3380), [#3383](https://github.com/KratosDataGod/KratosForge/pull/3383), [#3405](https://github.com/KratosDataGod/KratosForge/pull/3405), [#3406](https://github.com/KratosDataGod/KratosForge/pull/3406), [#3443](https://github.com/KratosDataGod/KratosForge/pull/3443), [#3450](https://github.com/KratosDataGod/KratosForge/pull/3450), [#3485](https://github.com/KratosDataGod/KratosForge/pull/3485), [#3486](https://github.com/KratosDataGod/KratosForge/pull/3486), [#3502](https://github.com/KratosDataGod/KratosForge/pull/3502), [#3503](https://github.com/KratosDataGod/KratosForge/pull/3503), [#3517](https://github.com/KratosDataGod/KratosForge/pull/3517), [#3520](https://github.com/KratosDataGod/KratosForge/pull/3520), [#3526](https://github.com/KratosDataGod/KratosForge/pull/3526), [#3630](https://github.com/KratosDataGod/KratosForge/pull/3630), [#3631](https://github.com/KratosDataGod/KratosForge/pull/3631), [#3678](https://github.com/KratosDataGod/KratosForge/pull/3678), [#3722](https://github.com/KratosDataGod/KratosForge/pull/3722), [#3737](https://github.com/KratosDataGod/KratosForge/pull/3737), [#3769](https://github.com/KratosDataGod/KratosForge/pull/3769), [#3773](https://github.com/KratosDataGod/KratosForge/pull/3773), [#3782](https://github.com/KratosDataGod/KratosForge/pull/3782), [#3793](https://github.com/KratosDataGod/KratosForge/pull/3793), [#3794](https://github.com/KratosDataGod/KratosForge/pull/3794), [#3801](https://github.com/KratosDataGod/KratosForge/pull/3801), [#3962](https://github.com/KratosDataGod/KratosForge/pull/3962), [#3971](https://github.com/KratosDataGod/KratosForge/pull/3971)
- **Owning workstream:** Master product (foundation)
- **Backlog:** [PB-002](PRODUCT_BACKLOG.md#pb-002), [PB-072](PRODUCT_BACKLOG.md#pb-072)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): the Windows smoke test of ten core flows on a non-production tenant (PB-002).

### FEAT-SHL-02

**RPC method allowlist and error redaction.** server.py only dispatches methods named in METHODS and passes every error through redact.secrets before it reaches the UI.

- **Pillar and category:** Platform foundation; Security and Enterprise Readiness
- **Status:** Implemented. **Verification:** Verified.
- **Where people reach it:** Engine boundary (no UI)
- **Evidence:** test: sidecar/tests/test_redact.py::test_errors_sent_to_the_ui_carry_no_tokens (sidecar suite passed in this assessment (656 passed, 2 skipped)); smoke: no_such_method call returned "unknown method 'no_such_method'"; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Unknown and private method names (os_system, __init__, _save_settings) refused; a token inside an error came back removed)
- **Source:** `sidecar/fabric_desktop/server.py`, `sidecar/fabric_desktop/redact.py`
- **Tests:** `sidecar/tests/test_redact.py`
- **Docs:** [docs/security.md](../security.md)
- **Pull requests and issues:** [#930](https://github.com/KratosDataGod/KratosForge/pull/930), [#1026](https://github.com/KratosDataGod/KratosForge/pull/1026), [#1050](https://github.com/KratosDataGod/KratosForge/pull/1050), [#1089](https://github.com/KratosDataGod/KratosForge/pull/1089), [#1152](https://github.com/KratosDataGod/KratosForge/pull/1152), [#1153](https://github.com/KratosDataGod/KratosForge/pull/1153), [#1156](https://github.com/KratosDataGod/KratosForge/pull/1156), [#1208](https://github.com/KratosDataGod/KratosForge/pull/1208), [#1214](https://github.com/KratosDataGod/KratosForge/pull/1214), [#1555](https://github.com/KratosDataGod/KratosForge/pull/1555), [#1556](https://github.com/KratosDataGod/KratosForge/pull/1556), [#1570](https://github.com/KratosDataGod/KratosForge/pull/1570), [#1606](https://github.com/KratosDataGod/KratosForge/pull/1606), [#1627](https://github.com/KratosDataGod/KratosForge/pull/1627), [#1644](https://github.com/KratosDataGod/KratosForge/pull/1644), [#1729](https://github.com/KratosDataGod/KratosForge/pull/1729)
- **Owning workstream:** Enterprise readiness
- **Backlog:** [PB-010](PRODUCT_BACKLOG.md#pb-010), [PB-098](PRODUCT_BACKLOG.md#pb-098)
- **Recommended next action:** Keep; generate METHODS from the capability registry once PR-AI-003 merges so the two lists can't drift.

### FEAT-SHL-03

**Watchdog time limits on engine calls.** Quick engine calls get a 60-second limit; a call that doesn't answer ends the engine instead of freezing the app.

- **Pillar and category:** Platform foundation; Reliability, Testing, and Performance
- **Status:** Partially Implemented. **Verification:** Unverified.
- **Where people reach it:** Every page (implicit)
- **Evidence:** code: app/src-tauri/src/watchdog.rs QUICK list and read_reply; absent: Rust tests in watchdog.rs are never run by CI (.github/workflows/ci.yml has cargo build, no cargo test) and could not build here; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Froze the engine: a quick call (open a notebook) ended it after about 60 s, a new engine started, and the bell said the engine had stopped answering; the notebook then opened)
- **Source:** `app/src-tauri/src/watchdog.rs`, `app/src-tauri/src/main.rs`
- **Known limitations:** Only about 22 methods are on the quick list; sign-in, Fabric calls and runs have no limit.
- **Pull requests and issues:** [#83](https://github.com/KratosDataGod/KratosForge/pull/83), [#114](https://github.com/KratosDataGod/KratosForge/pull/114), [#115](https://github.com/KratosDataGod/KratosForge/pull/115)
- **Owning workstream:** Prove (FD-110)
- **Backlog:** [PB-071](PRODUCT_BACKLOG.md#pb-071), [PB-072](PRODUCT_BACKLOG.md#pb-072)
- **Recommended next action:** Move long calls (sign-in, Fabric calls) off the single pipe (PB-072); cargo test runs in CI since #244.

### FEAT-SHL-04

**Left rail, pages and command bar.** Pages and commands registered in features.js; an 8-item rail plus a bottom group; Ctrl+K command bar that finds pages, actions, notebooks, workspaces and entities.

- **Pillar and category:** Local development; Developer Experience and Productivity
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Rail, Ctrl+K
- **Evidence:** test: app/tests/ui.test.cjs every UI script parses (sidecar suite passed in this assessment (656 passed, 2 skipped)); code: app/ui/features.js registerFeature, paletteItems, openPalette; test: app/tests/browser/command-bar.test.cjs (Passed at b19b7456 in the 2026-10-28 23:42 product check); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Rail pages and Ctrl+K: Monitor, Settings actions, Power BI in Embed Studio)
- **Source:** `app/ui/features.js`, `app/ui/app.js`
- **Tests:** `app/tests/ui.test.cjs`, `app/tests/browser/command-bar.test.cjs`
- **Docs:** [docs/ui-guidelines.md](../ui-guidelines.md), [docs/user-guide.md](../user-guide.md)
- **Known limitations:** The rail is full (8 of 8); new features must live inside existing pages. Command bar listbox has no aria-activedescendant (inference).
- **Pull requests and issues:** [#702](https://github.com/KratosDataGod/KratosForge/pull/702), [#705](https://github.com/KratosDataGod/KratosForge/pull/705), [#719](https://github.com/KratosDataGod/KratosForge/pull/719), [#722](https://github.com/KratosDataGod/KratosForge/pull/722), [#760](https://github.com/KratosDataGod/KratosForge/pull/760), [#769](https://github.com/KratosDataGod/KratosForge/pull/769), [#776](https://github.com/KratosDataGod/KratosForge/pull/776), [#803](https://github.com/KratosDataGod/KratosForge/pull/803), [#806](https://github.com/KratosDataGod/KratosForge/pull/806), [#825](https://github.com/KratosDataGod/KratosForge/pull/825), [#826](https://github.com/KratosDataGod/KratosForge/pull/826), [#827](https://github.com/KratosDataGod/KratosForge/pull/827), [#865](https://github.com/KratosDataGod/KratosForge/pull/865), [#879](https://github.com/KratosDataGod/KratosForge/pull/879), [#943](https://github.com/KratosDataGod/KratosForge/pull/943), [#974](https://github.com/KratosDataGod/KratosForge/pull/974), [#987](https://github.com/KratosDataGod/KratosForge/pull/987), [#1131](https://github.com/KratosDataGod/KratosForge/pull/1131), [#1147](https://github.com/KratosDataGod/KratosForge/pull/1147), [#1290](https://github.com/KratosDataGod/KratosForge/pull/1290), [#1756](https://github.com/KratosDataGod/KratosForge/pull/1756), [#1759](https://github.com/KratosDataGod/KratosForge/pull/1759), [#1770](https://github.com/KratosDataGod/KratosForge/pull/1770), [#1772](https://github.com/KratosDataGod/KratosForge/pull/1772), [#1773](https://github.com/KratosDataGod/KratosForge/pull/1773), [#1837](https://github.com/KratosDataGod/KratosForge/pull/1837), [#1847](https://github.com/KratosDataGod/KratosForge/pull/1847), [#1879](https://github.com/KratosDataGod/KratosForge/pull/1879), [#1891](https://github.com/KratosDataGod/KratosForge/pull/1891), [#1896](https://github.com/KratosDataGod/KratosForge/pull/1896), [#1904](https://github.com/KratosDataGod/KratosForge/pull/1904), [#1920](https://github.com/KratosDataGod/KratosForge/pull/1920), [#1921](https://github.com/KratosDataGod/KratosForge/pull/1921), [#1922](https://github.com/KratosDataGod/KratosForge/pull/1922), [#1923](https://github.com/KratosDataGod/KratosForge/pull/1923), [#1924](https://github.com/KratosDataGod/KratosForge/pull/1924), [#1925](https://github.com/KratosDataGod/KratosForge/pull/1925), [#1963](https://github.com/KratosDataGod/KratosForge/pull/1963), [#1966](https://github.com/KratosDataGod/KratosForge/pull/1966), [#1967](https://github.com/KratosDataGod/KratosForge/pull/1967), [#2056](https://github.com/KratosDataGod/KratosForge/pull/2056), [#2201](https://github.com/KratosDataGod/KratosForge/pull/2201), [#2202](https://github.com/KratosDataGod/KratosForge/pull/2202), [#2203](https://github.com/KratosDataGod/KratosForge/pull/2203), [#2211](https://github.com/KratosDataGod/KratosForge/pull/2211), [#2213](https://github.com/KratosDataGod/KratosForge/pull/2213), [#2215](https://github.com/KratosDataGod/KratosForge/pull/2215), [#2216](https://github.com/KratosDataGod/KratosForge/pull/2216), [#2218](https://github.com/KratosDataGod/KratosForge/pull/2218), [#2222](https://github.com/KratosDataGod/KratosForge/pull/2222), [#2225](https://github.com/KratosDataGod/KratosForge/pull/2225), [#2226](https://github.com/KratosDataGod/KratosForge/pull/2226), [#2246](https://github.com/KratosDataGod/KratosForge/pull/2246), [#2290](https://github.com/KratosDataGod/KratosForge/pull/2290), [#2410](https://github.com/KratosDataGod/KratosForge/pull/2410), [#2411](https://github.com/KratosDataGod/KratosForge/pull/2411), [#2503](https://github.com/KratosDataGod/KratosForge/pull/2503), [#2600](https://github.com/KratosDataGod/KratosForge/pull/2600), [#2602](https://github.com/KratosDataGod/KratosForge/pull/2602), [#2603](https://github.com/KratosDataGod/KratosForge/pull/2603), [#2684](https://github.com/KratosDataGod/KratosForge/pull/2684), [#2809](https://github.com/KratosDataGod/KratosForge/pull/2809), [#2936](https://github.com/KratosDataGod/KratosForge/pull/2936), [#3420](https://github.com/KratosDataGod/KratosForge/pull/3420)
- **Backlog:** [PB-063](PRODUCT_BACKLOG.md#pb-063), [PB-070](PRODUCT_BACKLOG.md#pb-070), [PB-102](PRODUCT_BACKLOG.md#pb-102)
- **Recommended next action:** Keep; add keyboard tests for the command bar.

### FEAT-SHL-05

**No Preview tags; organization policy can turn off untried features.** Nothing carries a Preview tag since 2026-12-28 (WR-1375). The features that did (app/ui/features.js PREVIEW_FEATURES) show for everyone; an organization's policy (show_preview false) can still turn them off, and Settings says so when it does.

- **Pillar and category:** Platform foundation; Developer Experience and Productivity
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Settings (a note only when the organization's policy turns features off)
- **Evidence:** test: app/tests/ui.test.cjs Workloads is a Preview feature (sidecar suite passed in this assessment (656 passed, 2 skipped)); code: app/ui/features.js PREVIEW_FEATURES; test: app/tests/ui.test.cjs every feature the docs call Preview has a Preview id, or the docs say why not; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Preview off hid Preview rail items, tabs and settings; on restored them; Quiet dots and Tags)
- **Source:** `app/ui/features.js`, `app/ui/settings.js`
- **Tests:** `app/tests/ui.test.cjs`
- **Docs:** [docs/README.md](../README.md), [docs/metadata-guide.md](../metadata-guide.md)
- **Known limitations:** Turning features off by policy hides UI only; engine methods stay callable. Most of the listed features haven't been tried on a live tenant: docs/README.md lists them.
- **Pull requests and issues:** [#699](https://github.com/KratosDataGod/KratosForge/pull/699), [#874](https://github.com/KratosDataGod/KratosForge/pull/874), [#972](https://github.com/KratosDataGod/KratosForge/pull/972)
- **Backlog:** [PB-078](PRODUCT_BACKLOG.md#pb-078)
- **Recommended next action:** A later clean-up removes the previewTag(), preview() and previewMarked() calls that no longer mark anything.

### FEAT-SHL-06

**Plain-language errors and activity tray.** friendlyError maps sign-in, HTTP and capacity errors to plain words; the bell and tray list this app's runs and problems.

- **Pillar and category:** Local development; Developer Experience and Productivity
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Top bar bell
- **Evidence:** test: app/tests/ui.test.cjs an engine ended for not answering says so (sidecar suite passed in this assessment (656 passed, 2 skipped)); code: app/ui/activity.js friendlyError, renderBell, trackFabricJobs; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Bell lists failures, running Fabric jobs with Open in Monitor and Cancel, and engine restarts)
- **Source:** `app/ui/activity.js`
- **Tests:** `app/tests/ui.test.cjs`
- **Known limitations:** Tray lives in this webview's localStorage only (80 items). Not fed by incidents or agent status.
- **Pull requests and issues:** [#122](https://github.com/KratosDataGod/KratosForge/pull/122), [#2325](https://github.com/KratosDataGod/KratosForge/pull/2325), [#2369](https://github.com/KratosDataGod/KratosForge/pull/2369)
- **Backlog:** [PB-047](PRODUCT_BACKLOG.md#pb-047), [PB-102](PRODUCT_BACKLOG.md#pb-102)
- **Recommended next action:** Feed incidents and agent status into the bell once incident screens exist (PB-047).

### FEAT-SHL-07

**Accessibility basics.** Skip link, labelled icon buttons, modal focus trap, focus-visible and reduced-motion styles.

- **Pillar and category:** Platform foundation; Security and Enterprise Readiness
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Whole app. Accessibility: Static checks only; no screen-reader or contrast audit recorded
- **Evidence:** test: app/tests/ui.test.cjs every icon-only button has a name (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: app/tests/ui.test.cjs the page has a skip link and labelled controls; test: app/tests/ui.test.cjs dialogs are modal for keyboard users and focus shows; test: app/tests/browser/a11y-audit.test.cjs (Passed at b19b7456 in the 2026-10-28 23:42 product check); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Keyboard only: Tab shows a focus ring, Enter opens a Settings tab)
- **Source:** `app/ui/index.html`, `app/ui/app.js`, `app/ui/styles.css`
- **Tests:** `app/tests/ui.test.cjs`, `app/tests/browser/a11y-audit.test.cjs`
- **Docs:** [docs/ux/accessibility-audit.md](../ux/accessibility-audit.md)
- **Known limitations:** The automated audit's findings are filed as #905 and #945; no Narrator pass on Windows yet.
- **Pull requests and issues:** [#92](https://github.com/KratosDataGod/KratosForge/pull/92), [#907](https://github.com/KratosDataGod/KratosForge/pull/907), [#926](https://github.com/KratosDataGod/KratosForge/pull/926), [#951](https://github.com/KratosDataGod/KratosForge/pull/951), [#988](https://github.com/KratosDataGod/KratosForge/pull/988), [#990](https://github.com/KratosDataGod/KratosForge/pull/990), [#1294](https://github.com/KratosDataGod/KratosForge/pull/1294), [#1297](https://github.com/KratosDataGod/KratosForge/pull/1297), [#1334](https://github.com/KratosDataGod/KratosForge/pull/1334), [#1339](https://github.com/KratosDataGod/KratosForge/pull/1339), [#1717](https://github.com/KratosDataGod/KratosForge/pull/1717), [#1841](https://github.com/KratosDataGod/KratosForge/pull/1841), [#1854](https://github.com/KratosDataGod/KratosForge/pull/1854), [#1855](https://github.com/KratosDataGod/KratosForge/pull/1855), [#1856](https://github.com/KratosDataGod/KratosForge/pull/1856), [#1858](https://github.com/KratosDataGod/KratosForge/pull/1858), [#1876](https://github.com/KratosDataGod/KratosForge/pull/1876), [#1878](https://github.com/KratosDataGod/KratosForge/pull/1878), [#1884](https://github.com/KratosDataGod/KratosForge/pull/1884), [#1886](https://github.com/KratosDataGod/KratosForge/pull/1886), [#1888](https://github.com/KratosDataGod/KratosForge/pull/1888), [#1890](https://github.com/KratosDataGod/KratosForge/pull/1890), [#1930](https://github.com/KratosDataGod/KratosForge/pull/1930), [#1931](https://github.com/KratosDataGod/KratosForge/pull/1931), [#1932](https://github.com/KratosDataGod/KratosForge/pull/1932), [#1935](https://github.com/KratosDataGod/KratosForge/pull/1935), [#1937](https://github.com/KratosDataGod/KratosForge/pull/1937), [#2286](https://github.com/KratosDataGod/KratosForge/pull/2286), [#3364](https://github.com/KratosDataGod/KratosForge/pull/3364), [#3378](https://github.com/KratosDataGod/KratosForge/pull/3378), [#3439](https://github.com/KratosDataGod/KratosForge/pull/3439), [#3488](https://github.com/KratosDataGod/KratosForge/pull/3488), [#3504](https://github.com/KratosDataGod/KratosForge/pull/3504), [#3562](https://github.com/KratosDataGod/KratosForge/pull/3562), [#3621](https://github.com/KratosDataGod/KratosForge/pull/3621), [#3650](https://github.com/KratosDataGod/KratosForge/pull/3650), [#3672](https://github.com/KratosDataGod/KratosForge/pull/3672), [#3775](https://github.com/KratosDataGod/KratosForge/pull/3775), [#3776](https://github.com/KratosDataGod/KratosForge/pull/3776), [#3789](https://github.com/KratosDataGod/KratosForge/pull/3789), [#3798](https://github.com/KratosDataGod/KratosForge/pull/3798), [#3815](https://github.com/KratosDataGod/KratosForge/pull/3815), [#4070](https://github.com/KratosDataGod/KratosForge/pull/4070), [#4106](https://github.com/KratosDataGod/KratosForge/pull/4106), [#4149](https://github.com/KratosDataGod/KratosForge/pull/4149)
- **Owning workstream:** Enterprise readiness (FD-139)
- **Backlog:** [PB-063](PRODUCT_BACKLOG.md#pb-063)
- **Recommended next action:** Fix the automated audit's findings (#905), then run the Narrator and keyboard pass on Windows (PB-063 part 2).

### FEAT-SHL-08

**Settings and the organization policy file.** Settings resolve policy > environment > user > default; policy.json can lock client id, channel, preview, kernel process, support URL, platform, auto update, Fabric runs and allowed tenants.

- **Pillar and category:** Enterprise services; Enterprise Administration and FinOps
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Settings (locked values show 'Set by your organization')
- **Evidence:** test: sidecar/tests/test_policy.py::test_policy_problems_are_reported_not_applied (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_policy.py::test_fabric_runs_can_be_turned_off; test: sidecar/tests/test_app_settings.py::test_policy_locks_a_setting; smoke: app_settings RPC returned each key with its source; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): A test policy file (show_preview false, auto_update false) applied; Help and about showed its path, SHA-256 and that the signed-in account could change it)
- **Source:** `sidecar/fabric_desktop/app_settings.py`, `app/ui/settings.js`, `app/src-tauri/src/policy_file.rs`
- **Tests:** `sidecar/tests/test_policy.py`, `sidecar/tests/test_app_settings.py`
- **Docs:** [docs/azure-setup.md](../azure-setup.md), [docs/enterprise-install.md](../enterprise-install.md)
- **Known limitations:** The headless agent doesn't read the policy file. `platform` key not in azure-setup.md's key table.
- **Pull requests and issues:** [#90](https://github.com/KratosDataGod/KratosForge/pull/90), [#569](https://github.com/KratosDataGod/KratosForge/pull/569), [#680](https://github.com/KratosDataGod/KratosForge/pull/680), [#699](https://github.com/KratosDataGod/KratosForge/pull/699), [#757](https://github.com/KratosDataGod/KratosForge/pull/757), [#769](https://github.com/KratosDataGod/KratosForge/pull/769), [#843](https://github.com/KratosDataGod/KratosForge/pull/843), [#957](https://github.com/KratosDataGod/KratosForge/pull/957), [#983](https://github.com/KratosDataGod/KratosForge/pull/983), [#1150](https://github.com/KratosDataGod/KratosForge/pull/1150), [#1441](https://github.com/KratosDataGod/KratosForge/pull/1441), [#1474](https://github.com/KratosDataGod/KratosForge/pull/1474), [#1685](https://github.com/KratosDataGod/KratosForge/pull/1685), [#2258](https://github.com/KratosDataGod/KratosForge/pull/2258), [#2305](https://github.com/KratosDataGod/KratosForge/pull/2305), [#2419](https://github.com/KratosDataGod/KratosForge/pull/2419), [#2569](https://github.com/KratosDataGod/KratosForge/pull/2569), [#2577](https://github.com/KratosDataGod/KratosForge/pull/2577), [#2585](https://github.com/KratosDataGod/KratosForge/pull/2585)
- **Owning workstream:** Enterprise readiness (FD-105)
- **Backlog:** [PB-061](PRODUCT_BACKLOG.md#pb-061)
- **Recommended next action:** Missing keys through the enterprise program (PB-061); #569 closed the ten audit bugs #411 to #420.

### FEAT-SHL-09

**Self-update, channels and engine install.** Stable and Preview channels from GitHub Releases, checked against version.json SHA-256 and their build commit; Check for updates in the profile menu updates on demand or offers the download by hand; the program file is kratosforge.exe.

- **Pillar and category:** Platform foundation; Security and Enterprise Readiness
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Startup check, Settings > Updates
- **Evidence:** test: sidecar/tests/test_updater.py::test_download_app_checks_the_checksum (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_updater.py::test_download_app_refuses_when_the_checksum_cant_be_read; test: sidecar/tests/test_updater.py::test_no_stable_release_yet_follows_preview; test: sidecar/tests/test_whats_new.py (passed in the 2026-10-17 refresh run at 9715e28); test: sidecar/tests/test_updater.py (passed in the 2026-10-17 refresh run at 9715e28); code: app/ui/settings.js showWhatsNew; test: sidecar/tests/test_updater.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: app/tests/browser/update-check.test.cjs (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Check for updates: Stable's and Preview's latest builds named; a local build doesn't update itself)
- **Source:** `app/src-tauri/src/updater.py`, `app/src-tauri/src/main.rs`, `app/src-tauri/src/update_guard.rs`, `app/src-tauri/src/exe_name.rs`
- **Tests:** `sidecar/tests/test_updater.py`, `sidecar/tests/test_whats_new.py`, `app/tests/browser/update-check.test.cjs`
- **Docs:** [docs/install.md](../install.md), [docs/enterprise-install.md](../enterprise-install.md), [docs/security.md](../security.md)
- **Known limitations:** Checksums come from the same release, so they don't stop someone who can publish releases. Unsigned until Trusted Signing exists (PB-001). Rust update guard (OneDrive lock wait, engine folder kept while running) has no Linux test run; CI builds it on Windows.
- **Pull requests and issues:** [#51](https://github.com/KratosDataGod/KratosForge/pull/51), [#82](https://github.com/KratosDataGod/KratosForge/pull/82), [#132](https://github.com/KratosDataGod/KratosForge/pull/132), [#565](https://github.com/KratosDataGod/KratosForge/pull/565), [#566](https://github.com/KratosDataGod/KratosForge/pull/566), [#567](https://github.com/KratosDataGod/KratosForge/pull/567), [#569](https://github.com/KratosDataGod/KratosForge/pull/569), [#594](https://github.com/KratosDataGod/KratosForge/pull/594), [#602](https://github.com/KratosDataGod/KratosForge/pull/602), [#607](https://github.com/KratosDataGod/KratosForge/pull/607), [#718](https://github.com/KratosDataGod/KratosForge/pull/718), [#757](https://github.com/KratosDataGod/KratosForge/pull/757), [#768](https://github.com/KratosDataGod/KratosForge/pull/768), [#821](https://github.com/KratosDataGod/KratosForge/pull/821), [#977](https://github.com/KratosDataGod/KratosForge/pull/977), [#1091](https://github.com/KratosDataGod/KratosForge/pull/1091), [#1573](https://github.com/KratosDataGod/KratosForge/pull/1573), [#1575](https://github.com/KratosDataGod/KratosForge/pull/1575), [#1584](https://github.com/KratosDataGod/KratosForge/pull/1584), [#1589](https://github.com/KratosDataGod/KratosForge/pull/1589), [#1636](https://github.com/KratosDataGod/KratosForge/pull/1636), [#1637](https://github.com/KratosDataGod/KratosForge/pull/1637), [#1734](https://github.com/KratosDataGod/KratosForge/pull/1734), [#1811](https://github.com/KratosDataGod/KratosForge/pull/1811), [#1821](https://github.com/KratosDataGod/KratosForge/pull/1821), [#1908](https://github.com/KratosDataGod/KratosForge/pull/1908)
- **Owning workstream:** Fuller What's new dialog (PB-100) and Enterprise readiness
- **Backlog:** [PB-001](PRODUCT_BACKLOG.md#pb-001), [PB-064](PRODUCT_BACKLOG.md#pb-064), [PB-071](PRODUCT_BACKLOG.md#pb-071), [PB-100](PRODUCT_BACKLOG.md#pb-100), [PB-101](PRODUCT_BACKLOG.md#pb-101)
- **Recommended next action:** Code signing (PB-001); Rust tests in CI (PB-071).

### FEAT-SHL-10

**Report a problem with redaction.** Copies build, Python, page and recent errors with secrets, emails, user paths and GUIDs removed, to the policy's support URL or a GitHub issue.

- **Pillar and category:** Platform foundation; Enterprise Administration and FinOps
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Account menu, Settings > Help, command bar
- **Evidence:** test: sidecar/tests/test_redact.py::test_shared_cases (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: app/tests/ui.test.cjs Report a problem takes out secrets; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Report a problem shows what is sent, with request ids removed; cancelled, nothing sent)
- **Source:** `app/ui/settings.js`, `sidecar/fabric_desktop/redact.py`, `app/tests/redact-cases.json`
- **Tests:** `sidecar/tests/test_redact.py`, `app/tests/ui.test.cjs`
- **Docs:** [docs/user-guide.md](../user-guide.md)
- **Pull requests and issues:** [#84](https://github.com/KratosDataGod/KratosForge/pull/84), [#1258](https://github.com/KratosDataGod/KratosForge/pull/1258)
- **Owning workstream:** Enterprise readiness (FD-131a, FD-138)
- **Backlog:** [PB-077](PRODUCT_BACKLOG.md#pb-077)
- **Recommended next action:** Keep. The user guide says what a report takes out (tenant name, email addresses), which matches the code.

### FEAT-SHL-11

**Support bundle.** A zip of versions, settings sources and the last 2,000 log lines with personal details taken out, saved from Settings after a preview of what it holds.

- **Pillar and category:** Enterprise services; Enterprise Administration and FinOps
- **Status:** Implemented. **Verification:** Verified.
- **Where people reach it:** Settings > Help and about > More help > Save support bundle; CLI fabric-desktop support-bundle
- **Evidence:** test: sidecar/tests/test_redact.py::test_support_bundle_holds_versions_and_logs_with_personal_details_taken_out (sidecar suite passed in this assessment (656 passed, 2 skipped)); smoke: fabric-desktop support-bundle --out <dir> wrote about.json and CONTENTS.txt; test: app/tests/browser/support-bundle.test.cjs (the dialog lists each file with its size; Save writes the zip and Show in folder reveals it); test: sidecar/tests/test_support_bundle_save.py (support_bundle_preview and support_bundle_save RPCs); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Bundle from Settings and from Ctrl+K holds about.json, sidecar.log, engine-crash logs and CONTENTS.txt; scanned: no email, tenant, workspace or item ids)
- **Source:** `sidecar/fabric_desktop/support_bundle.py`, `sidecar/fabric_desktop/cli.py`, `sidecar/fabric_desktop/service.py`, `app/ui/settings.js`
- **Tests:** `sidecar/tests/test_redact.py`, `sidecar/tests/test_support_bundle_save.py`, `app/tests/browser/support-bundle.test.cjs`
- **Known limitations:** Non-Windows data folder differs from app_settings' folder.
- **Pull requests and issues:** [#1177](https://github.com/KratosDataGod/KratosForge/pull/1177), [#1379](https://github.com/KratosDataGod/KratosForge/pull/1379), [#1387](https://github.com/KratosDataGod/KratosForge/pull/1387), [#1392](https://github.com/KratosDataGod/KratosForge/pull/1392), [#1679](https://github.com/KratosDataGod/KratosForge/pull/1679), [#1870](https://github.com/KratosDataGod/KratosForge/pull/1870), [#2433](https://github.com/KratosDataGod/KratosForge/pull/2433), [#2457](https://github.com/KratosDataGod/KratosForge/pull/2457), [#2599](https://github.com/KratosDataGod/KratosForge/pull/2599), [#3027](https://github.com/KratosDataGod/KratosForge/pull/3027), [#3182](https://github.com/KratosDataGod/KratosForge/pull/3182), [#3356](https://github.com/KratosDataGod/KratosForge/pull/3356), [#3714](https://github.com/KratosDataGod/KratosForge/pull/3714)
- **Owning workstream:** Enterprise readiness (FD-138)
- **Backlog:** [PB-062](PRODUCT_BACKLOG.md#pb-062)
- **Recommended next action:** Keep. Settings saves the bundle after showing what it holds (#1679), as FD-138 asks.

### FEAT-AUTH-01

**Sign-in with no app registration.** MSAL public client using Microsoft's Fabric CLI app id, with Windows WAM single sign-on; tokens for Fabric and Storage.

- **Pillar and category:** Platform foundation; Security and Enterprise Readiness
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Sign-in callout, account menu
- **Evidence:** test: sidecar/tests/test_local.py::test_microsofts_sign_in_asks_for_default_scopes_and_an_own_app_for_narrow_ones (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_local.py::test_signed_in_tenant_comes_from_the_msal_account; doc: docs/README.md (Not yet tried on a live tenant with Microsoft's app; the maintainer's tenant results used an own app registration); report: docs/platforms.md#live-runs (2026-10-29 KUDP comparison on a Trial capacity test workspace: sign-in, workspace and lakehouse listing, 10 Spark SQL queries in one Fabric Spark session compared with DuckDB (8 match; 2 differ, one fixed by #1144)); code: sidecar/fabric_desktop/claims.py (Continuous access evaluation for sign-in, behind Preview (#2417) on main at ba0bcac7); test: sidecar/tests/test_continuous_access.py (Claims challenges and Preview gating (#2417) on main at ba0bcac7); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Signed in with Microsoft's Fabric CLI client; Fabric and OneLake tokens (Azure SQL and Kusto tokens need an own app registration))
- **Source:** `sidecar/fabric_desktop/auth.py`, `sidecar/fabric_desktop/service.py`
- **Tests:** `sidecar/tests/test_local.py`
- **Docs:** [docs/permissions.md](../permissions.md), [docs/troubleshooting.md](../troubleshooting.md)
- **Known limitations:** Depends on Microsoft keeping the Fabric CLI public client usable by third parties (review item 8). Personal accounts can't sign in (/organizations).
- **Pull requests and issues:** [#42](https://github.com/KratosDataGod/KratosForge/pull/42), [#111](https://github.com/KratosDataGod/KratosForge/pull/111), [#1082](https://github.com/KratosDataGod/KratosForge/pull/1082), [#1410](https://github.com/KratosDataGod/KratosForge/pull/1410), [#2417](https://github.com/KratosDataGod/KratosForge/pull/2417), [#4100](https://github.com/KratosDataGod/KratosForge/pull/4100), issue [#96](https://github.com/KratosDataGod/KratosForge/issues/96)
- **Owning workstream:** Enterprise readiness
- **Backlog:** [PB-002](PRODUCT_BACKLOG.md#pb-002)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): sign-in in the tenant smoke test (PB-002).

### FEAT-AUTH-02

**Own app registration and tenant allow-list.** Optional own client id (policy, environment or Settings) with an admin-consent link; a policy list of allowed tenants signs out others.

- **Pillar and category:** Enterprise services; Security and Enterprise Readiness
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Settings > Account
- **Evidence:** test: sidecar/tests/test_app_settings.py::test_client_id_order (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_policy.py::test_other_tenants_are_signed_out; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Own app registration from the environment variable, shown and explained in Settings > Advanced)
- **Source:** `sidecar/fabric_desktop/app_settings.py`, `sidecar/fabric_desktop/auth.py`, `app/ui/settings.js`
- **Tests:** `sidecar/tests/test_app_settings.py`, `sidecar/tests/test_policy.py`
- **Docs:** [docs/permissions.md](../permissions.md), [docs/azure-setup.md](../azure-setup.md)
- **Known limitations:** Tenant is checked only after a token is issued.
- **Recommended next action:** Keep.

### FEAT-AUTH-03

**Token cache.** MSAL cache in the user profile, written atomically and encrypted with Windows DPAPI for the signed-in Windows user; a damaged cache is ignored.

- **Pillar and category:** Platform foundation; Security and Enterprise Readiness
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** None (background)
- **Evidence:** test: sidecar/tests/test_local.py::test_token_cache_survives_damage_and_is_swapped_in_whole (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_token_cache_dpapi.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Token cache protected with DPAPI; a fresh engine reached Fabric with no prompt)
- **Source:** `sidecar/fabric_desktop/auth.py`
- **Tests:** `sidecar/tests/test_local.py`, `sidecar/tests/test_token_cache_dpapi.py`
- **Docs:** [docs/security.md](../security.md)
- **Known limitations:** Not yet observed on Chris's PC after the Stable promotion (3633b4a); the real DPAPI round trip runs on the Windows CI runner (test_real_dpapi_round_trip). Programs running as the same Windows user can still decrypt the cache (PB-005 review, finding 1).
- **Pull requests and issues:** [#593](https://github.com/KratosDataGod/KratosForge/pull/593), [#1484](https://github.com/KratosDataGod/KratosForge/pull/1484), [#1554](https://github.com/KratosDataGod/KratosForge/pull/1554), [#1557](https://github.com/KratosDataGod/KratosForge/pull/1557), [#1590](https://github.com/KratosDataGod/KratosForge/pull/1590)
- **Owning workstream:** Enterprise readiness (FD-131b)
- **Backlog:** [PB-005](PRODUCT_BACKLOG.md#pb-005)
- **Recommended next action:** Chris restarts and signs in on Windows on Stable 3633b4a to confirm (PB-005 review).

### FEAT-AUTH-04

**Unattended credentials for the agent.** Service principal (certificate or secret from an environment variable), managed identity, or a cached user for the headless agent.

- **Pillar and category:** Enterprise services; Security and Enterprise Readiness
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** agent.toml (no UI)
- **Evidence:** test: sidecar/tests/test_agent.py::test_service_principal_asks_for_each_resource_default (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_agent.py::test_managed_identity_asks_for_the_resource; test: sidecar/tests/test_agent.py::test_service_principal_loads_a_pem_certificate
- **Source:** `sidecar/fabric_desktop/credentials.py`, `sidecar/fabric_desktop/runtime.py`
- **Tests:** `sidecar/tests/test_agent.py`
- **Docs:** [docs/agent.md](../agent.md), [docs/permissions.md](../permissions.md)
- **Known limitations:** No workload identity federation. Live service principal access to OneLake unverified (roadmap FD-1).
- **Pull requests and issues:** [#34](https://github.com/KratosDataGod/KratosForge/pull/34)
- **Backlog:** [PB-002](PRODUCT_BACKLOG.md#pb-002)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): a service principal on a tenant with the live test's --agent-config (PB-002).

### FEAT-FAB-01

**Fabric REST client.** Workspaces, capacities, lakehouses, items, definitions, notebooks, jobs, schedules, table maintenance, semantic models, SQL endpoint refresh, domains, role assignments, data access roles, shortcuts, connections and variable libraries; 429 retry and long-running operation polling.

- **Pillar and category:** Platform foundation; Fabric Integration and Deployment
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Used by most pages
- **Evidence:** test: sidecar/tests/test_fabric_api.py::test_create_lakehouse_enables_schemas_and_follows_lro (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_fabric_api.py::test_create_workspace_puts_it_on_a_capacity_and_explains_a_taken_name; doc: docs/README.md (Listing workspaces and items used on the maintainer's tenant); test: sidecar/tests/test_retry_after.py (Passed at b19b7456 in the 2026-10-28 23:42 product check); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Fabric, OneLake, Azure SQL and Kusto tokens; ItemNotFound and 401 reported)
- **Source:** `sidecar/fabric_desktop/fabric_api.py`
- **Tests:** `sidecar/tests/test_fabric_api.py`, `sidecar/tests/test_cloud.py`, `sidecar/tests/test_retry_after.py`
- **Docs:** [docs/permissions.md](../permissions.md)
- **Known limitations:** No retry on 5xx or 401. Long-running operations give up after 300 s. POWERBI_ADMIN constant unused.
- **Pull requests and issues:** [#918](https://github.com/KratosDataGod/KratosForge/pull/918), [#923](https://github.com/KratosDataGod/KratosForge/pull/923), [#937](https://github.com/KratosDataGod/KratosForge/pull/937), [#939](https://github.com/KratosDataGod/KratosForge/pull/939), [#944](https://github.com/KratosDataGod/KratosForge/pull/944), [#1411](https://github.com/KratosDataGod/KratosForge/pull/1411), [#1416](https://github.com/KratosDataGod/KratosForge/pull/1416), [#2382](https://github.com/KratosDataGod/KratosForge/pull/2382), [#2391](https://github.com/KratosDataGod/KratosForge/pull/2391), [#2394](https://github.com/KratosDataGod/KratosForge/pull/2394)
- **Backlog:** [PB-002](PRODUCT_BACKLOG.md#pb-002), [PB-051](PRODUCT_BACKLOG.md#pb-051)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): the live test harness on a non-production workspace (PB-002).

### FEAT-FAB-02

**Workspaces page and item listing.** Lists workspaces with local favorites and pins, a workspace's lakehouses and items, and a lakehouse explorer tree.

- **Pillar and category:** Local development; Fabric Integration and Deployment
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Workspaces
- **Evidence:** test: sidecar/tests/test_local.py::test_workspace_marks_keep_favorites_and_pin_order (sidecar suite passed in this assessment (656 passed, 2 skipped)); doc: docs/README.md (used on the maintainer's tenant); report: docs/platforms.md#live-runs (2026-10-29 KUDP comparison on a Trial capacity test workspace: sign-in, workspace and lakehouse listing, 10 Spark SQL queries in one Fabric Spark session compared with DuckDB (8 match; 2 differ, one fixed by #1144)); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Workspaces and the test workspace's items listed)
- **Source:** `sidecar/fabric_desktop/service.py`, `app/ui/app.js`
- **Tests:** `sidecar/tests/test_local.py`
- **Docs:** [docs/user-guide.md](../user-guide.md)
- **Known limitations:** Workspace page lists lakehouses, not all items. Favorites and pins are local only. No 'New workspace' outside metadata and platform flows.
- **Pull requests and issues:** [#1758](https://github.com/KratosDataGod/KratosForge/pull/1758)
- **Recommended next action:** Keep; offer actions beyond Open for non-lakehouse items when their workstreams add them.

### FEAT-FAB-03

**Create lakehouses.** Creates schema-enabled lakehouses with Fabric's name rule checked first (letters, numbers, underscores).

- **Pillar and category:** Local development; Fabric Integration and Deployment
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Create, Home, workspace page, command bar
- **Evidence:** test: sidecar/tests/test_fabric_api.py::test_create_lakehouse_refuses_a_name_fabric_would_reject_before_calling_fabric (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: app/tests/ui.test.cjs a lakehouse name Fabric would refuse is caught; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Invalid name refused before Fabric was called; schema-enabled lakehouse created, read and deleted)
- **Source:** `sidecar/fabric_desktop/fabric_api.py`, `app/ui/app.js`
- **Tests:** `sidecar/tests/test_fabric_api.py`
- **Docs:** [docs/user-guide.md](../user-guide.md)
- **Known limitations:** Always schema-enabled; no delete in the UI.
- **Pull requests and issues:** [#109](https://github.com/KratosDataGod/KratosForge/pull/109)
- **Recommended next action:** Keep.

### FEAT-FAB-04

**Item preview panel.** Previews tables (100 rows plus count from the Delta log), files and notebook cells; other item types embed Fabric's own page.

- **Pillar and category:** Local development; Developer Experience and Productivity
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Workspaces > item
- **Evidence:** test: sidecar/tests/test_preview.py::test_table_preview_rows_types_and_count (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_preview.py::test_service_guards_files; test: sidecar/tests/test_preview.py (Passed at b19b7456 in the 2026-10-28 23:42 product check); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Table preview, also through a shortcut); report: verify-next20 run 942b1e3d00 on kf_tenant_test (automated steps passed live, nothing left behind; by-hand checks open (Critic 12-28))
- **Source:** `sidecar/fabric_desktop/preview.py`, `sidecar/fabric_desktop/preview_service.py`, `app/ui/item-preview.js`
- **Tests:** `sidecar/tests/test_preview.py`
- **Docs:** [docs/user-guide.md](../user-guide.md)
- **Known limitations:** Notebook preview shows no outputs.
- **Pull requests and issues:** [#43](https://github.com/KratosDataGod/KratosForge/pull/43), [#885](https://github.com/KratosDataGod/KratosForge/pull/885), [#1414](https://github.com/KratosDataGod/KratosForge/pull/1414)
- **Backlog:** [PB-087](PRODUCT_BACKLOG.md#pb-087)
- **Recommended next action:** None for downloads: a previewed file is removed once read, a download stops at 200 MB, and one left behind goes at the next start (PB-087).

### FEAT-FAB-05

**Embedded Fabric portal and Monitoring hub.** A second WebView2 showing app.fabric.microsoft.com (Fabric page) and the Monitoring hub (Monitor), with sign-in cookies saved under DPAPI.

- **Pillar and category:** Local development; Fabric Integration and Deployment
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Fabric, Monitor
- **Evidence:** code: app/src-tauri/src/main.rs fabric_view_show, mod signin, dpapi; report: docs/README.md: embedded Fabric pages and saved sign-in used on the maintainer's tenant; test: app/src-tauri/src/main.rs (fabric_nav_tests, run by cargo test in the ci.yml shell job (PB-008 review)); test: app/tests/browser/fabric-full-screen.test.cjs (product check 2026-10-27 23:42 at 2225e28: test file named by the merged PR; CI on main runs it); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Fabric's Monitoring hub inside the app, and popped out)
- **Source:** `app/src-tauri/src/main.rs`, `app/ui/app.js`
- **Tests:** `app/tests/browser/fabric-full-screen.test.cjs`
- **Docs:** [docs/user-guide.md](../user-guide.md)
- **Known limitations:** Top-level pages and pop-ups stay on eight exact hosts; every other link opens in the default browser (#259, #455). Windows only.
- **Pull requests and issues:** [#823](https://github.com/KratosDataGod/KratosForge/pull/823), [#1126](https://github.com/KratosDataGod/KratosForge/pull/1126), [#1134](https://github.com/KratosDataGod/KratosForge/pull/1134), [#1135](https://github.com/KratosDataGod/KratosForge/pull/1135), [#1136](https://github.com/KratosDataGod/KratosForge/pull/1136), [#1642](https://github.com/KratosDataGod/KratosForge/pull/1642), [#1715](https://github.com/KratosDataGod/KratosForge/pull/1715), [#1718](https://github.com/KratosDataGod/KratosForge/pull/1718), [#1721](https://github.com/KratosDataGod/KratosForge/pull/1721), [#1727](https://github.com/KratosDataGod/KratosForge/pull/1727), [#1728](https://github.com/KratosDataGod/KratosForge/pull/1728), [#1736](https://github.com/KratosDataGod/KratosForge/pull/1736), [#1842](https://github.com/KratosDataGod/KratosForge/pull/1842), [#1868](https://github.com/KratosDataGod/KratosForge/pull/1868), [#1871](https://github.com/KratosDataGod/KratosForge/pull/1871), [#1897](https://github.com/KratosDataGod/KratosForge/pull/1897), [#2037](https://github.com/KratosDataGod/KratosForge/pull/2037), [#2054](https://github.com/KratosDataGod/KratosForge/pull/2054), [#2524](https://github.com/KratosDataGod/KratosForge/pull/2524), [#2733](https://github.com/KratosDataGod/KratosForge/pull/2733), [#2739](https://github.com/KratosDataGod/KratosForge/pull/2739), [#3059](https://github.com/KratosDataGod/KratosForge/pull/3059), [#3652](https://github.com/KratosDataGod/KratosForge/pull/3652), [#3654](https://github.com/KratosDataGod/KratosForge/pull/3654), [#3673](https://github.com/KratosDataGod/KratosForge/pull/3673), [#3675](https://github.com/KratosDataGod/KratosForge/pull/3675), [#3676](https://github.com/KratosDataGod/KratosForge/pull/3676), [#3697](https://github.com/KratosDataGod/KratosForge/pull/3697), [#3703](https://github.com/KratosDataGod/KratosForge/pull/3703), [#4129](https://github.com/KratosDataGod/KratosForge/pull/4129)
- **Backlog:** [PB-008](PRODUCT_BACKLOG.md#pb-008), [PB-071](PRODUCT_BACKLOG.md#pb-071)
- **Recommended next action:** Check in the Windows app that a look-alike host opens in the browser (PB-008 review).

### FEAT-FAB-06

**Publish notebooks to Fabric.** Creates or updates a Fabric notebook; notebooks using the lakehouse module get a setup cell that makes them run in a Fabric Python notebook.

- **Pillar and category:** Local development; Fabric Integration and Deployment
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook ribbon > Publish to Fabric
- **Evidence:** test: sidecar/tests/test_notebook_publish.py::test_publish_takes_the_app_payload_and_defaults_to_the_lakehouse_workspace (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_cloud.py::test_notebook_using_the_local_module_gets_a_setup_cell_and_a_python_kernel; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Notebook published and its cells read back)
- **Source:** `sidecar/fabric_desktop/fabric_run.py`, `sidecar/fabric_desktop/cloud_service.py`, `app/ui/app.js`
- **Tests:** `sidecar/tests/test_notebook_publish.py`, `sidecar/tests/test_cloud.py`
- **Docs:** [docs/notebooks.md](../notebooks.md)
- **Known limitations:** After the first publish, the item is matched by its recorded id (PB-018); not yet checked against a live tenant. The setup cell pip-installs sqlglot in Fabric. notebooks.md says %%sql notebooks publish as Spark; code converts them (inference).
- **Pull requests and issues:** [#31](https://github.com/KratosDataGod/KratosForge/pull/31), [#685](https://github.com/KratosDataGod/KratosForge/pull/685), [#1576](https://github.com/KratosDataGod/KratosForge/pull/1576), [#1582](https://github.com/KratosDataGod/KratosForge/pull/1582)
- **Backlog:** [PB-002](PRODUCT_BACKLOG.md#pb-002), [PB-018](PRODUCT_BACKLOG.md#pb-018), [PB-077](PRODUCT_BACKLOG.md#pb-077)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): publish, and publish after a rename, in the tenant smoke test (PB-002).

### FEAT-FAB-07

**Run in Fabric.** Publishes and runs a notebook with Fabric's job scheduler and tracks it in Monitor and the tray; IT can turn it off by policy.

- **Pillar and category:** Enterprise services; Fabric Integration and Deployment
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook ribbon (Runs on: Fabric)
- **Evidence:** test: sidecar/tests/test_cloud.py::test_run_item_job_returns_the_job_id_from_location (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_policy.py::test_fabric_runs_can_be_turned_off; test: sidecar/tests/test_cloud.py::test_cancel_fabric_run_asks_fabric_and_marks_the_run_until_it_ends (Passed at b19b7456 in the 2026-10-28 23:42 product check); test: app/tests/browser/fabric-cancel.test.cjs (Passed at b19b7456 in the 2026-10-28 23:42 product check); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Notebook ran in Fabric and completed)
- **Source:** `sidecar/fabric_desktop/cloud_service.py`, `sidecar/fabric_desktop/fabric_api.py`, `app/ui/app.js`
- **Tests:** `sidecar/tests/test_cloud.py`, `sidecar/tests/test_cloud.py::test_cancel_fabric_run_asks_fabric_and_marks_the_run_until_it_ends`, `app/tests/browser/fabric-cancel.test.cjs`
- **Docs:** [docs/notebooks.md](../notebooks.md)
- **Known limitations:** UI requires an attached lakehouse. Cancel from Monitor > Runs and the tray is Preview.
- **Pull requests and issues:** [#875](https://github.com/KratosDataGod/KratosForge/pull/875), [#972](https://github.com/KratosDataGod/KratosForge/pull/972)
- **Backlog:** [PB-002](PRODUCT_BACKLOG.md#pb-002), [PB-043](PRODUCT_BACKLOG.md#pb-043)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): Run in Fabric in the tenant smoke test (PB-002). Cancel in Monitor > Runs and the tray (PB-043) is an addition, not a verification gap.

### FEAT-FAB-08

**Fabric schedules.** Create, list, pause and delete schedules for notebooks; pause, delete and run-now for pipelines and Spark job definitions in workspaces you work in.

- **Pillar and category:** Enterprise services; Pipelines and Orchestration
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook ribbon, Monitor > Fabric > Schedules
- **Evidence:** test: sidecar/tests/test_cloud.py::test_schedule_configuration (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_schedules.py::test_one_list_has_this_pc_and_fabric; test: sidecar/tests/test_time_zones.py (Passed at b19b7456 in the 2026-10-28 23:42 product check); test: sidecar/tests/test_schedules.py (Passed at b19b7456 in the 2026-10-28 23:42 product check); test: app/tests/browser/schedules-edit.test.cjs (Passed at b19b7456 in the 2026-10-28 23:42 product check); test: app/tests/browser/schedules-time-zones.test.cjs (Passed at b19b7456 in the 2026-10-28 23:42 product check); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Daily schedule made, listed and deleted); report: verify-next20 run 942b1e3d00 on kf_tenant_test (automated steps passed live, nothing left behind; by-hand checks open (Critic 12-28))
- **Source:** `sidecar/fabric_desktop/schedule_service.py`, `sidecar/fabric_desktop/fabric_run.py`, `app/ui/schedules.js`, `sidecar/fabric_desktop/time_zones.py`
- **Tests:** `sidecar/tests/test_schedules.py`, `sidecar/tests/test_time_zones.py`, `app/tests/browser/schedules-edit.test.cjs`, `app/tests/browser/schedules-time-zones.test.cjs`
- **Docs:** [docs/notebooks.md](../notebooks.md)
- **Known limitations:** all_schedules may prompt a sign-in (inference).
- **Pull requests and issues:** [#881](https://github.com/KratosDataGod/KratosForge/pull/881)
- **Backlog:** [PB-048](PRODUCT_BACKLOG.md#pb-048)
- **Recommended next action:** Allow editing a schedule's time; use the quiet token path in all_schedules.

### FEAT-FAB-09

**Fabric Environment items and Spark settings.** Attach a notebook to a Fabric Environment item, read its libraries and Spark settings, or create one.

- **Pillar and category:** Local development; Fabric Integration and Deployment
- **Status:** Partially Implemented. **Verification:** Unverified.
- **Where people reach it:** Engine and CLI: fabric-desktop env-drift (read only); no screen yet
- **Evidence:** code: sidecar/fabric_desktop/fabric_environment.py; test: sidecar/tests/test_fabric_environment.py (passed at the PB-016 part 1 head; fakes only, not yet read on a tenant); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Environment item made and its drift read)
- **Source:** `sidecar/fabric_desktop/fabric_environment.py`, `sidecar/fabric_desktop/environment_service.py`, `sidecar/fabric_desktop/fabric_api.py`
- **Pull requests and issues:** [#942](https://github.com/KratosDataGod/KratosForge/pull/942)
- **Owning workstream:** Microsoft Fabric
- **Backlog:** [PB-016](PRODUCT_BACKLOG.md#pb-016)
- **Recommended next action:** Read on a tenant (PB-002 run); show drift in the run dialog after a UX check; part 2 (pin from an item, attach a notebook) needs Chris's go (PB-016).

### FEAT-FAB-10

**Data Factory items: pipelines, copy jobs, dataflows and connections.** Open a Fabric workspace's pipeline on this PC (DF-2); Copy jobs (DF-6) and Dataflows (DF-7) tabs with source, destination, queries and run history; Run in Fabric and Refresh in Fabric buttons after a confirm (#737, #739); a Connections tab with what uses each connection, gateway names when Gateway.Read.All is granted (DF-5, #709, #736). Preview.

- **Pillar and category:** Enterprise services; Pipelines and Orchestration
- **Status:** Partially Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Pipelines page > Open from workspace, Copy jobs, Dataflows and Connections tabs
- **Evidence:** test: sidecar/tests/test_workspace_pipelines.py (daily check 2026-10-25 at 5ae85e5: engine test files passed here (137 tests); browser test files run by CI on main); test: sidecar/tests/test_fabric_connections.py (daily check 2026-10-25 at 5ae85e5: engine test files passed here (137 tests); browser test files run by CI on main); test: sidecar/tests/test_workspace_dataflows.py (daily check 2026-10-25 at 5ae85e5: engine test files passed here (137 tests); browser test files run by CI on main); test: app/tests/browser/workspace-pipelines.test.cjs (daily check 2026-10-25 at 5ae85e5: engine test files passed here (137 tests); browser test files run by CI on main); test: app/tests/browser/df-connections.test.cjs (daily check 2026-10-25 at 5ae85e5: engine test files passed here (137 tests); browser test files run by CI on main); test: sidecar/tests/test_workspace_copy_jobs.py (product check 2026-10-26 at bb084c6: test file named by the merged PR; CI on main runs it); test: app/tests/browser/df-copy-jobs.test.cjs (product check 2026-10-26 at bb084c6: test file named by the merged PR; CI on main runs it); test: app/tests/browser/df-dataflows.test.cjs (product check 2026-10-26 at bb084c6: test file named by the merged PR; CI on main runs it); doc: docs/orchestration/data-factory.md#tested-on-a-tenant (tenant run 2026-10-27 at 21d318fc: the DF-6 engine checks passed (copy job run, dataflow refresh, a second run deduped by Fabric); the viewer check was skipped); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Pipelines, copy jobs and dataflows listed; definitions and runs read); report: verify-next20 run 942b1e3d00 on kf_tenant_test (automated steps passed live, nothing left behind; by-hand checks open (Critic 12-28))
- **Source:** `sidecar/fabric_desktop/workspace_pipelines_service.py`, `sidecar/fabric_desktop/fabric_connections_service.py`, `sidecar/fabric_desktop/workspace_dataflows_service.py`, `sidecar/fabric_desktop/orchestration/mashup.py`, `app/ui/df-connections.js`, `sidecar/fabric_desktop/orchestration/copyjob.py`, `app/ui/df-copy-jobs.js`, `app/ui/df-dataflows.js`
- **Tests:** `sidecar/tests/test_workspace_pipelines.py`, `sidecar/tests/test_fabric_connections.py`, `sidecar/tests/test_workspace_dataflows.py`, `app/tests/browser/workspace-pipelines.test.cjs`, `app/tests/browser/df-connections.test.cjs`, `sidecar/tests/test_workspace_copy_jobs.py`, `app/tests/browser/df-copy-jobs.test.cjs`, `app/tests/browser/df-dataflows.test.cjs`
- **Docs:** [docs/orchestration/data-factory.md](../orchestration/data-factory.md)
- **Known limitations:** No authoring or deploy of Data Factory items yet (DF-8, DF-10). Run in Fabric and Refresh in Fabric were checked on a tenant through the engine only (2026-10-27), not by clicking the buttons, and not with a viewer account. Open in Fabric opens the workspace: the copy job and dataflow portal addresses aren't confirmed.
- **Pull requests and issues:** [#665](https://github.com/KratosDataGod/KratosForge/pull/665), [#666](https://github.com/KratosDataGod/KratosForge/pull/666), [#667](https://github.com/KratosDataGod/KratosForge/pull/667), [#668](https://github.com/KratosDataGod/KratosForge/pull/668), [#669](https://github.com/KratosDataGod/KratosForge/pull/669), [#700](https://github.com/KratosDataGod/KratosForge/pull/700), [#709](https://github.com/KratosDataGod/KratosForge/pull/709), [#714](https://github.com/KratosDataGod/KratosForge/pull/714), [#724](https://github.com/KratosDataGod/KratosForge/pull/724), [#732](https://github.com/KratosDataGod/KratosForge/pull/732), [#736](https://github.com/KratosDataGod/KratosForge/pull/736), [#737](https://github.com/KratosDataGod/KratosForge/pull/737), [#739](https://github.com/KratosDataGod/KratosForge/pull/739), [#740](https://github.com/KratosDataGod/KratosForge/pull/740), [#741](https://github.com/KratosDataGod/KratosForge/pull/741), [#1798](https://github.com/KratosDataGod/KratosForge/pull/1798)
- **Owning workstream:** Build full Data Factory experience (DF-1..10)
- **Backlog:** [PB-030](PRODUCT_BACKLOG.md#pb-030), [PB-035](PRODUCT_BACKLOG.md#pb-035)
- **Recommended next action:** DF-8 deploy through the platform repo needs Chris's go; confirm the copy job and dataflow portal addresses for Open in Fabric.

### FEAT-FAB-11

**Fabric Warehouse development.** A Warehouse page opened from Workspaces: T-SQL on a Fabric warehouse or SQL analytics endpoint through mssql-python, an object explorer with Script as, templates, saved and shared queries, history with query insights, an estimated plan (WH-09), changes after a preview and confirm in one transaction (WH-10, D1: Prod also asks for the warehouse name), and a Project tab that keeps the warehouse as files in Fabric's Git layout, compares them object by object and deploys after a preview (WH-11..13). A Monitoring tab reads Fabric's workspace monitoring and can build monitoring views in Fabric after a confirm (WH-19). Preview.

- **Pillar and category:** Local development; SQL, Python, and Notebook Development
- **Status:** Partially Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Workspaces > warehouse > Warehouse page
- **Evidence:** doc: SQL development sprint thread (SQL-001..006), 2026-10-17; test: sidecar/tests/test_warehouse_queries.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: sidecar/tests/test_warehouse_driver.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: sidecar/tests/test_sql_templates.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: app/tests/browser/warehouse-page.test.cjs (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: app/tests/browser/sql-templates.test.cjs (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: sidecar/tests/test_sql_queries.py (daily check 2026-10-25 at 5ae85e5: engine test files passed here (137 tests); browser test files run by CI on main); test: app/tests/browser/saved-queries.test.cjs (daily check 2026-10-25 at 5ae85e5: engine test files passed here (137 tests); browser test files run by CI on main); test: app/tests/browser/query-history.test.cjs (daily check 2026-10-25 at 5ae85e5: engine test files passed here (137 tests); browser test files run by CI on main); test: app/tests/browser/warehouse-changes.test.cjs (product check 2026-10-26 at bb084c6: test file named by the merged PR; CI on main runs it); test: app/tests/browser/warehouse-project.test.cjs (product check 2026-10-26 at bb084c6: test file named by the merged PR; CI on main runs it); test: app/tests/browser/warehouse-deploy.test.cjs (product check 2026-10-26 at bb084c6: test file named by the merged PR; CI on main runs it); test: app/tests/browser/warehouse-plan.test.cjs (product check 2026-10-26 at bb084c6: test file named by the merged PR; CI on main runs it); test: sidecar/tests/test_warehouse_monitoring.py (product check 2026-10-26 23:42 at 73c4ae4: test file named by the merged PR; CI on main runs it); test: app/tests/browser/warehouse-monitoring.test.cjs (product check 2026-10-26 23:42 at 73c4ae4: test file named by the merged PR; CI on main runs it); doc: docs/warehouse.md#tested-on-a-tenant (tenant run 2026-10-27 at 21d318fc: 25 of 26 checks passed; WH-10.7 failed and was fixed by #808); test: sidecar/tests/test_warehouse_connect.py (Passed at b19b7456 in the 2026-10-28 23:42 product check); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Warehouse queries, plan and a dry-run DELETE refused; 39 T-SQL cases compared (flow 17))
- **Source:** `sidecar/fabric_desktop/warehouse.py`, `sidecar/fabric_desktop/sql_worker.py`, `sidecar/fabric_desktop/sql_templates_service.py`, `app/ui/warehouse.js`, `app/ui/query.js`, `app/ui/sqltemplates.js`, `app/ui/sqlchart.js`, `app/ui/sqlqueries.js`, `app/ui/sqlhistory.js`, `app/ui/sqlchanges.js`, `app/ui/whproject.js`, `app/ui/sqlplan.js`, `sidecar/fabric_desktop/warehouse_monitoring.py`
- **Tests:** `sidecar/tests/test_warehouse_queries.py`, `sidecar/tests/test_warehouse_driver.py`, `sidecar/tests/test_sql_templates.py`, `app/tests/browser/warehouse-page.test.cjs`, `app/tests/browser/sql-templates.test.cjs`, `sidecar/tests/test_sql_queries.py`, `app/tests/browser/saved-queries.test.cjs`, `app/tests/browser/query-history.test.cjs`, `app/tests/browser/warehouse-changes.test.cjs`, `app/tests/browser/warehouse-project.test.cjs`, `app/tests/browser/warehouse-deploy.test.cjs`, `app/tests/browser/warehouse-plan.test.cjs`, `sidecar/tests/test_warehouse_monitoring.py`, `app/tests/browser/warehouse-monitoring.test.cjs`, `sidecar/tests/test_warehouse_connect.py`
- **Docs:** [docs/warehouse.md](../warehouse.md), [docs/sql-execution.md](../sql-execution.md)
- **Known limitations:** Not yet run through the app's own Azure SQL sign-in: the 2026-10-27 tenant run used the Azure CLI's token. The Monitoring tab (WH-19) is not yet checked on a tenant. One result set per run: the engine refuses a second statement. No Fabric SQL database, no Snowflake.
- **Pull requests and issues:** [#580](https://github.com/KratosDataGod/KratosForge/pull/580), [#581](https://github.com/KratosDataGod/KratosForge/pull/581), [#636](https://github.com/KratosDataGod/KratosForge/pull/636), [#637](https://github.com/KratosDataGod/KratosForge/pull/637), [#638](https://github.com/KratosDataGod/KratosForge/pull/638), [#639](https://github.com/KratosDataGod/KratosForge/pull/639), [#641](https://github.com/KratosDataGod/KratosForge/pull/641), [#645](https://github.com/KratosDataGod/KratosForge/pull/645), [#660](https://github.com/KratosDataGod/KratosForge/pull/660), [#662](https://github.com/KratosDataGod/KratosForge/pull/662), [#703](https://github.com/KratosDataGod/KratosForge/pull/703), [#723](https://github.com/KratosDataGod/KratosForge/pull/723), [#727](https://github.com/KratosDataGod/KratosForge/pull/727), [#728](https://github.com/KratosDataGod/KratosForge/pull/728), [#729](https://github.com/KratosDataGod/KratosForge/pull/729), [#730](https://github.com/KratosDataGod/KratosForge/pull/730), [#731](https://github.com/KratosDataGod/KratosForge/pull/731), [#743](https://github.com/KratosDataGod/KratosForge/pull/743), [#745](https://github.com/KratosDataGod/KratosForge/pull/745), [#747](https://github.com/KratosDataGod/KratosForge/pull/747), [#755](https://github.com/KratosDataGod/KratosForge/pull/755), [#774](https://github.com/KratosDataGod/KratosForge/pull/774), [#783](https://github.com/KratosDataGod/KratosForge/pull/783), [#787](https://github.com/KratosDataGod/KratosForge/pull/787), [#808](https://github.com/KratosDataGod/KratosForge/pull/808), [#809](https://github.com/KratosDataGod/KratosForge/pull/809), [#823](https://github.com/KratosDataGod/KratosForge/pull/823), [#833](https://github.com/KratosDataGod/KratosForge/pull/833), [#835](https://github.com/KratosDataGod/KratosForge/pull/835), [#912](https://github.com/KratosDataGod/KratosForge/pull/912), [#949](https://github.com/KratosDataGod/KratosForge/pull/949), [#985](https://github.com/KratosDataGod/KratosForge/pull/985), [#1181](https://github.com/KratosDataGod/KratosForge/pull/1181), [#1471](https://github.com/KratosDataGod/KratosForge/pull/1471), [#1641](https://github.com/KratosDataGod/KratosForge/pull/1641), [#1893](https://github.com/KratosDataGod/KratosForge/pull/1893)
- **Owning workstream:** Build full warehouse development experience (WH-01..21)
- **Backlog:** [PB-020](PRODUCT_BACKLOG.md#pb-020), [PB-022](PRODUCT_BACKLOG.md#pb-022), [PB-024](PRODUCT_BACKLOG.md#pb-024), [PB-025](PRODUCT_BACKLOG.md#pb-025)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): a warehouse query from the app itself on a tenant. The WH-19 Monitoring tab and phases 4-5 are additions that need Chris's go.

### FEAT-FAB-12

**Fabric workspace Git integration.** Show and drive a workspace's Git connection, status, commit and update from Git.

- **Pillar and category:** Enterprise services; Fabric Integration and Deployment
- **Status:** Planned. **Verification:** Unverified.
- **Where people reach it:** None
- **Evidence:** doc: docs/git-integration-plan.md (Phase 2, waiting on Chris's go)
- **Pull requests and issues:** [#1740](https://github.com/KratosDataGod/KratosForge/pull/1740), [#1761](https://github.com/KratosDataGod/KratosForge/pull/1761), [#1762](https://github.com/KratosDataGod/KratosForge/pull/1762), [#1763](https://github.com/KratosDataGod/KratosForge/pull/1763), [#1766](https://github.com/KratosDataGod/KratosForge/pull/1766), [#2149](https://github.com/KratosDataGod/KratosForge/pull/2149)
- **Owning workstream:** Git-native development
- **Backlog:** [PB-040](PRODUCT_BACKLOG.md#pb-040)
- **Recommended next action:** Owned by the Git-native program (Phase 2).

### FEAT-FAB-13

**Deployment pipelines and item-definition deploy.** Deploy items between workspaces through Fabric deployment pipelines or item definition APIs with preview and validation.

- **Pillar and category:** Enterprise services; Fabric Integration and Deployment
- **Status:** Planned. **Verification:** Unverified.
- **Where people reach it:** None
- **Evidence:** doc: docs/git-integration-plan.md (Phase 3)
- **Pull requests and issues:** [#3838](https://github.com/KratosDataGod/KratosForge/pull/3838), [#3843](https://github.com/KratosDataGod/KratosForge/pull/3843), [#3886](https://github.com/KratosDataGod/KratosForge/pull/3886), [#3907](https://github.com/KratosDataGod/KratosForge/pull/3907)
- **Owning workstream:** Git-native development
- **Backlog:** [PB-041](PRODUCT_BACKLOG.md#pb-041)
- **Recommended next action:** Owned by the Git-native program (Phase 3, FD-120); reuse metadata promote gates.

### FEAT-ONE-01

**OneLake catalog.** Lakehouses across workspaces in one list, table search, group by environment and solution, local favorites.

- **Pillar and category:** Local development; Fabric Integration and Deployment
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** OneLake > Catalog
- **Evidence:** test: sidecar/tests/test_local.py::test_catalog_lists_lakehouses_across_workspaces_and_keeps_favorites (sidecar suite passed in this assessment (656 passed, 2 skipped)); doc: docs/README.md (used on the maintainer's tenant); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Tables, files and the catalog index of a lakehouse)
- **Source:** `sidecar/fabric_desktop/service.py`, `app/ui/app.js`, `app/ui/catalog-groups.js`
- **Tests:** `sidecar/tests/test_local.py`
- **Docs:** [docs/user-guide.md](../user-guide.md)
- **Known limitations:** Table names cached once per session; errors swallowed.
- **Pull requests and issues:** [#43](https://github.com/KratosDataGod/KratosForge/pull/43)
- **Recommended next action:** Unify environment-word lists between Python and JS (catalog-groups.js vs shortcut_center.py).

### FEAT-ONE-02

**Endorsed items scope.** Filter the catalog to endorsed (promoted, certified) items.

- **Pillar and category:** Enterprise services; Data Governance and Quality
- **Status:** Missing. **Verification:** Unverified.
- **Where people reach it:** OneLake > Catalog (greyed out)
- **Evidence:** code: sidecar/fabric_desktop/service.py endorsements always returns available:false, with ENDORSED_FILTER_REASON naming where endorsement shows
- **Source:** `sidecar/fabric_desktop/service.py`
- **Docs:** [docs/troubleshooting.md](../troubleshooting.md)
- **Backlog:** [PB-083](PRODUCT_BACKLOG.md#pb-083)
- **Recommended next action:** The filter stays off and its reason now says where endorsement shows (#856): the admin tenant scan reads only data products' items (#627, FEAT-MESH-04). Reading it for every catalog item is still missing (PB-083).

### FEAT-ONE-03

**OneLake shortcut command center.** Every shortcut with health checks, readers, rules (no Dev to Prod), change history with undo, repoint (one or many), finding a moved lakehouse, accepting a crossed environment, and requests. The agent can check its environments' shortcuts on a schedule and post each break to Teams once.

- **Pillar and category:** Enterprise services; Enterprise Shared Services
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** OneLake > Shortcuts
- **Evidence:** test: sidecar/tests/test_shortcut_center.py::test_repoint_puts_the_old_shortcut_back_when_the_new_one_fails (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_shortcut_center.py::test_rules_stop_dev_pointing_at_prod_and_flag_it; test: sidecar/tests/test_shortcut_fixes.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: app/tests/browser/shortcut-fixes.test.cjs (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: sidecar/tests/test_shortcut_watch.py (Passed at b19b7456 in the 2026-10-28 23:42 product check); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Shortcut made, listed with health, read through and deleted); report: verify-next20 run 942b1e3d00 on kf_tenant_test (automated steps passed live, nothing left behind; by-hand checks open (Critic 12-28))
- **Source:** `sidecar/fabric_desktop/shortcut_service.py`, `sidecar/fabric_desktop/shortcut_center.py`, `sidecar/fabric_desktop/shortcut_watch.py`, `app/ui/shortcuts.js`
- **Tests:** `sidecar/tests/test_shortcut_center.py`, `sidecar/tests/test_shortcut_fixes.py`, `sidecar/tests/test_shortcut_watch.py`, `app/tests/browser/shortcut-fixes.test.cjs`
- **Docs:** [docs/shortcuts.md](../shortcuts.md), [docs/agent.md](../agent.md)
- **Known limitations:** The scheduled check runs in the agent only (not the desktop app), on the shortcuts of the agent's own environments. The agent's scheduled check is Preview: not yet run on a live tenant. Approved request creates the shortcut in one lakehouse only. OneLake error codes unseen on a tenant.
- **Pull requests and issues:** [#53](https://github.com/KratosDataGod/KratosForge/pull/53), [#595](https://github.com/KratosDataGod/KratosForge/pull/595), [#902](https://github.com/KratosDataGod/KratosForge/pull/902), [#1044](https://github.com/KratosDataGod/KratosForge/pull/1044), [#1291](https://github.com/KratosDataGod/KratosForge/pull/1291), [#1432](https://github.com/KratosDataGod/KratosForge/pull/1432), [#1434](https://github.com/KratosDataGod/KratosForge/pull/1434), [#1719](https://github.com/KratosDataGod/KratosForge/pull/1719), [#1724](https://github.com/KratosDataGod/KratosForge/pull/1724)
- **Backlog:** [PB-053](PRODUCT_BACKLOG.md#pb-053)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): the agent's scheduled shortcut check on a tenant (docs/agent.md, Verify on your tenant step 10; PB-053).

### FEAT-ONE-04

**OneLake access review and data access roles.** Who can read a lakehouse, workspace roles and OneLake data access roles, with grant by email.

- **Pillar and category:** Enterprise services; Data Governance and Quality
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** OneLake > Access
- **Evidence:** test: sidecar/tests/test_estate.py::test_access_review_flags_what_needs_a_second_look (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_estate.py::test_data_access_roles_and_who_can_read; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Who can read a table explained; a schema-level role saved and deleted; schema-less paths handled (#3782)); report: verify-next20 run 942b1e3d00 on kf_tenant_test (automated steps passed live, nothing left behind; by-hand checks open (Critic 12-28); role write not run)
- **Source:** `sidecar/fabric_desktop/access.py`, `sidecar/fabric_desktop/estate_service.py`, `app/ui/estate.js`
- **Tests:** `sidecar/tests/test_estate.py`
- **Docs:** [docs/user-guide.md](../user-guide.md)
- **Known limitations:** Viewers can't list roles.
- **Pull requests and issues:** [#1458](https://github.com/KratosDataGod/KratosForge/pull/1458), [#1500](https://github.com/KratosDataGod/KratosForge/pull/1500)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): access review and data access roles in the tenant smoke test (PB-002).

### FEAT-ONE-05

**Fabric-safe Delta writes to OneLake.** Every write is staged locally, checked against the Fabric Delta profile and committed atomically with a version check. Notebook tables can be written on this PC and uploaded in the background (zstd, unchanged rewrites skipped); the log loads once per write; nothing from a write stays on disk; Fabric runs stream batch by batch.

- **Pillar and category:** Local development; Data Engineering and Transformation
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Every write path
- **Evidence:** smoke: Direct Lake live check on the test workspace, 2026-11-03 (a 100-row zstd Delta table written by publish() framed in a Direct Lake model; a DAX COUNTROWS and SUM returned the rows written); test: sidecar/tests/test_meta.py::test_00b_tables_follow_the_fabric_delta_profile (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_local.py::test_profile_rejects_v2_checkpoints; test: sidecar/tests/test_agent.py::test_an_overwrite_from_a_stale_read_is_refused; doc: docs/README.md (writing tables to OneLake used on the maintainer's tenant); test: sidecar/tests/test_onelake_writes.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: sidecar/tests/test_delta_profile_writes.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: app/tests/browser/onelake-writes.test.cjs (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Delta write, append, MERGE, time travel, two writers at once, Fabric-safe profile kept)
- **Source:** `sidecar/fabric_desktop/publish.py`, `sidecar/fabric_desktop/delta_profile.py`, `sidecar/fabric_desktop/meta/store.py`, `sidecar/fabric_desktop/write_queue.py`
- **Tests:** `sidecar/tests/test_meta.py`, `sidecar/tests/test_local.py`, `sidecar/tests/test_onelake_writes.py`, `sidecar/tests/test_delta_profile_writes.py`, `app/tests/browser/onelake-writes.test.cjs`
- **Docs:** [docs/architecture.md](../architecture.md)
- **Known limitations:** Writes Delta features Fabric reads; newer Delta features are refused rather than written.
- **Pull requests and issues:** [#51](https://github.com/KratosDataGod/KratosForge/pull/51), [#54](https://github.com/KratosDataGod/KratosForge/pull/54), [#588](https://github.com/KratosDataGod/KratosForge/pull/588), [#609](https://github.com/KratosDataGod/KratosForge/pull/609), [#610](https://github.com/KratosDataGod/KratosForge/pull/610), [#612](https://github.com/KratosDataGod/KratosForge/pull/612), [#622](https://github.com/KratosDataGod/KratosForge/pull/622), [#625](https://github.com/KratosDataGod/KratosForge/pull/625), [#711](https://github.com/KratosDataGod/KratosForge/pull/711), [#784](https://github.com/KratosDataGod/KratosForge/pull/784), [#786](https://github.com/KratosDataGod/KratosForge/pull/786), [#994](https://github.com/KratosDataGod/KratosForge/pull/994), [#999](https://github.com/KratosDataGod/KratosForge/pull/999), [#1027](https://github.com/KratosDataGod/KratosForge/pull/1027), [#1293](https://github.com/KratosDataGod/KratosForge/pull/1293), [#1326](https://github.com/KratosDataGod/KratosForge/pull/1326)
- **Backlog:** [PB-002](PRODUCT_BACKLOG.md#pb-002), [PB-003](PRODUCT_BACKLOG.md#pb-003), [PB-099](PRODUCT_BACKLOG.md#pb-099), [PB-101](PRODUCT_BACKLOG.md#pb-101)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): MERGE on OneLake in the live test (PB-003). Direct Lake on zstd passed a live check on 2026-11-03 (kf_tenant_test).

### FEAT-NB-01

**Notebooks on this PC.** Create, open, save (ipynb, stable cell ids, other tools' metadata kept), rename and delete notebooks; ribbon, command mode, parameters, freeze, outline, find and replace.

- **Pillar and category:** Local development; SQL, Python, and Notebook Development
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Create > Notebook, notebook page
- **Evidence:** test: sidecar/tests/test_notebook.py::test_ipynb_round_trip_keeps_cells_and_lakehouse (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_notebook.py::test_saving_keeps_metadata_other_tools_wrote; smoke: new_notebook and list_notebooks over the engine pipe; test: sidecar/tests/test_notebook_publish.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Notebooks on this PC reading OneLake tables)
- **Source:** `sidecar/fabric_desktop/notebook.py`, `app/ui/notebook.js`
- **Tests:** `sidecar/tests/test_notebook.py`, `sidecar/tests/test_notebook_publish.py`
- **Docs:** [docs/notebooks.md](../notebooks.md)
- **Known limitations:** Outputs are not saved with the notebook. No notebook-editor UI tests.
- **Pull requests and issues:** [#30](https://github.com/KratosDataGod/KratosForge/pull/30), [#635](https://github.com/KratosDataGod/KratosForge/pull/635), [#702](https://github.com/KratosDataGod/KratosForge/pull/702), [#1493](https://github.com/KratosDataGod/KratosForge/pull/1493), [#1767](https://github.com/KratosDataGod/KratosForge/pull/1767)
- **Backlog:** [PB-070](PRODUCT_BACKLOG.md#pb-070)
- **Recommended next action:** The Parameters bar now applies to Fabric and side by side runs (#635), which closes Chris's 2026-10-23 'later' ask.

### FEAT-NB-02

**Run cells on this PC.** One shared Python namespace, streamed output, cancel that keeps variables, tables, charts, HTML in sandboxed frames.

- **Pillar and category:** Local development; Local Development and Execution
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook page
- **Evidence:** test: sidecar/tests/test_notebook.py::test_kernel_keeps_state_and_shows_last_expression (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_notebook_parity.py::test_output_streams_while_a_cell_runs_and_cancel_keeps_variables; smoke: run_cell ran DuckDB and Polars code, reported a ZeroDivisionError and kept the kernel alive; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Cells on this PC, state kept after a failing cell)
- **Source:** `sidecar/fabric_desktop/notebook.py`, `app/ui/notebook.js`
- **Tests:** `sidecar/tests/test_notebook.py`, `sidecar/tests/test_notebook_parity.py`
- **Docs:** [docs/notebooks.md](../notebooks.md)
- **Known limitations:** input() unsupported. One cell at a time. Stop in the in-engine kernel restarts the whole engine.
- **Recommended next action:** Keep.

### FEAT-NB-03

**Notebooks in their own process.** Optional child-process kernel: Stop or a crash ends only that process.

- **Pillar and category:** Local development; Reliability, Testing, and Performance
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Settings > Preview features (off by default)
- **Evidence:** test: sidecar/tests/test_kernel_process.py::test_cancel_keeps_variables_and_stop_ends_only_the_process (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_kernel_process.py::test_a_crash_ends_the_cell_with_a_reason_and_the_next_cell_gets_a_fresh_kernel; test: sidecar/tests/test_kernel_process.py (passed in the 2026-10-17 refresh run at 9715e28); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Two notebooks in separate processes); report: verify-next20 run 98d76a7b69 on kf_tenant_test (automated steps passed live, nothing left behind; by-hand check open (Critic 12-28))
- **Source:** `sidecar/fabric_desktop/kernel_proc.py`, `sidecar/fabric_desktop/kernel_host.py`
- **Tests:** `sidecar/tests/test_kernel_process.py`
- **Docs:** [docs/notebooks.md](../notebooks.md)
- **Known limitations:** Off by default. No memory or CPU limits. Cell time and memory limits are Preview settings (PR #115).
- **Pull requests and issues:** [#67](https://github.com/KratosDataGod/KratosForge/pull/67), [#115](https://github.com/KratosDataGod/KratosForge/pull/115), [#1209](https://github.com/KratosDataGod/KratosForge/pull/1209), [#1212](https://github.com/KratosDataGod/KratosForge/pull/1212), [#1215](https://github.com/KratosDataGod/KratosForge/pull/1215), [#2601](https://github.com/KratosDataGod/KratosForge/pull/2601)
- **Owning workstream:** Prove (FD-110)
- **Backlog:** [PB-073](PRODUCT_BACKLOG.md#pb-073)
- **Recommended next action:** Make it the default after a Windows trial; add per-cell time and memory limits (Prove FD-110).

### FEAT-NB-04

**Spark DataFrame API on this PC.** `spark` is DuckDB's Spark-compatible API wired to the lakehouse, with KratosForge's additions written as the Spark SQL they stand for: windows, aggregates, pivot, time travel and history, structured streaming as availableNow, and Spark's argument checks. A supported-API table is published.

- **Pillar and category:** Local development; Local Development and Execution
- **Status:** Partially Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook cells
- **Evidence:** test: sidecar/tests/test_spark_local.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_spark_compat.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_spark_writer.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_spark_stream.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_time_travel.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_notebook_parity.py::test_spark_reads_and_writes_lakehouse_tables (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_notebook_parity.py::test_pyspark_runs_locally_but_scala_rdds_and_merge_stay_in_fabric; smoke: SparkSession.builder.getOrCreate().createDataFrame(...).filter(...).count() ran and returned 1; test: sidecar/tests/test_spark_compat.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Spark DataFrame API (groupBy, window) on OneLake data)
- **Source:** `sidecar/fabric_desktop/spark_local.py`, `sidecar/fabric_desktop/spark_compat.py`, `sidecar/fabric_desktop/spark_stream.py`
- **Tests:** `sidecar/tests/test_notebook_parity.py`, `sidecar/tests/test_spark_local.py`, `sidecar/tests/test_spark_compat.py`, `sidecar/tests/test_spark_writer.py`, `sidecar/tests/test_spark_stream.py`, `sidecar/tests/test_time_travel.py`
- **Docs:** [docs/notebooks.md](../notebooks.md), [docs/notebook-spark-on-this-pc.md](../notebook-spark-on-this-pc.md)
- **Known limitations:** MERGE INTO, UPDATE and DELETE run on this PC (Preview, PB-015, #848; not yet proved against Fabric). partitionBy and reader schema() are ignored. insertInto defaults to errorifexists, unlike Spark's append (inference). No RDD, UDF, streaming; Scala/R refused.
- **Pull requests and issues:** [#177](https://github.com/KratosDataGod/KratosForge/pull/177), [#393](https://github.com/KratosDataGod/KratosForge/pull/393), [#409](https://github.com/KratosDataGod/KratosForge/pull/409), [#422](https://github.com/KratosDataGod/KratosForge/pull/422), [#488](https://github.com/KratosDataGod/KratosForge/pull/488), [#497](https://github.com/KratosDataGod/KratosForge/pull/497), [#520](https://github.com/KratosDataGod/KratosForge/pull/520), [#534](https://github.com/KratosDataGod/KratosForge/pull/534), [#551](https://github.com/KratosDataGod/KratosForge/pull/551), [#592](https://github.com/KratosDataGod/KratosForge/pull/592), [#596](https://github.com/KratosDataGod/KratosForge/pull/596), [#1028](https://github.com/KratosDataGod/KratosForge/pull/1028), [#1054](https://github.com/KratosDataGod/KratosForge/pull/1054), [#1157](https://github.com/KratosDataGod/KratosForge/pull/1157), [#1263](https://github.com/KratosDataGod/KratosForge/pull/1263), [#1343](https://github.com/KratosDataGod/KratosForge/pull/1343), [#1344](https://github.com/KratosDataGod/KratosForge/pull/1344), [#1345](https://github.com/KratosDataGod/KratosForge/pull/1345), [#1346](https://github.com/KratosDataGod/KratosForge/pull/1346), [#1349](https://github.com/KratosDataGod/KratosForge/pull/1349), [#1356](https://github.com/KratosDataGod/KratosForge/pull/1356), [#1357](https://github.com/KratosDataGod/KratosForge/pull/1357), [#1400](https://github.com/KratosDataGod/KratosForge/pull/1400), [#1412](https://github.com/KratosDataGod/KratosForge/pull/1412), [#1415](https://github.com/KratosDataGod/KratosForge/pull/1415), [#1420](https://github.com/KratosDataGod/KratosForge/pull/1420), [#1450](https://github.com/KratosDataGod/KratosForge/pull/1450), [#1479](https://github.com/KratosDataGod/KratosForge/pull/1479), [#1559](https://github.com/KratosDataGod/KratosForge/pull/1559), [#1562](https://github.com/KratosDataGod/KratosForge/pull/1562), [#1566](https://github.com/KratosDataGod/KratosForge/pull/1566), [#1568](https://github.com/KratosDataGod/KratosForge/pull/1568), [#1572](https://github.com/KratosDataGod/KratosForge/pull/1572), [#1579](https://github.com/KratosDataGod/KratosForge/pull/1579), [#1587](https://github.com/KratosDataGod/KratosForge/pull/1587), [#1593](https://github.com/KratosDataGod/KratosForge/pull/1593), [#1600](https://github.com/KratosDataGod/KratosForge/pull/1600), [#1601](https://github.com/KratosDataGod/KratosForge/pull/1601), [#1607](https://github.com/KratosDataGod/KratosForge/pull/1607), [#1609](https://github.com/KratosDataGod/KratosForge/pull/1609), [#1624](https://github.com/KratosDataGod/KratosForge/pull/1624), [#1625](https://github.com/KratosDataGod/KratosForge/pull/1625), [#1626](https://github.com/KratosDataGod/KratosForge/pull/1626), [#1643](https://github.com/KratosDataGod/KratosForge/pull/1643), [#1645](https://github.com/KratosDataGod/KratosForge/pull/1645), [#1646](https://github.com/KratosDataGod/KratosForge/pull/1646), [#1648](https://github.com/KratosDataGod/KratosForge/pull/1648), [#1649](https://github.com/KratosDataGod/KratosForge/pull/1649), [#1703](https://github.com/KratosDataGod/KratosForge/pull/1703), [#1705](https://github.com/KratosDataGod/KratosForge/pull/1705), [#1720](https://github.com/KratosDataGod/KratosForge/pull/1720), [#1731](https://github.com/KratosDataGod/KratosForge/pull/1731), [#1732](https://github.com/KratosDataGod/KratosForge/pull/1732), [#1745](https://github.com/KratosDataGod/KratosForge/pull/1745), [#1787](https://github.com/KratosDataGod/KratosForge/pull/1787), [#1792](https://github.com/KratosDataGod/KratosForge/pull/1792), [#1845](https://github.com/KratosDataGod/KratosForge/pull/1845), [#1851](https://github.com/KratosDataGod/KratosForge/pull/1851), [#1853](https://github.com/KratosDataGod/KratosForge/pull/1853), [#1860](https://github.com/KratosDataGod/KratosForge/pull/1860), [#1866](https://github.com/KratosDataGod/KratosForge/pull/1866), [#1880](https://github.com/KratosDataGod/KratosForge/pull/1880), [#1905](https://github.com/KratosDataGod/KratosForge/pull/1905), [#1906](https://github.com/KratosDataGod/KratosForge/pull/1906), [#1919](https://github.com/KratosDataGod/KratosForge/pull/1919), [#1927](https://github.com/KratosDataGod/KratosForge/pull/1927), [#1928](https://github.com/KratosDataGod/KratosForge/pull/1928), [#1941](https://github.com/KratosDataGod/KratosForge/pull/1941), [#1971](https://github.com/KratosDataGod/KratosForge/pull/1971), [#2008](https://github.com/KratosDataGod/KratosForge/pull/2008), [#2154](https://github.com/KratosDataGod/KratosForge/pull/2154), [#2178](https://github.com/KratosDataGod/KratosForge/pull/2178), [#2240](https://github.com/KratosDataGod/KratosForge/pull/2240), [#2250](https://github.com/KratosDataGod/KratosForge/pull/2250), [#2266](https://github.com/KratosDataGod/KratosForge/pull/2266), [#2271](https://github.com/KratosDataGod/KratosForge/pull/2271), [#2272](https://github.com/KratosDataGod/KratosForge/pull/2272), [#2302](https://github.com/KratosDataGod/KratosForge/pull/2302), [#2328](https://github.com/KratosDataGod/KratosForge/pull/2328), [#2340](https://github.com/KratosDataGod/KratosForge/pull/2340), [#2372](https://github.com/KratosDataGod/KratosForge/pull/2372), [#2373](https://github.com/KratosDataGod/KratosForge/pull/2373), [#2379](https://github.com/KratosDataGod/KratosForge/pull/2379), [#2383](https://github.com/KratosDataGod/KratosForge/pull/2383), [#2388](https://github.com/KratosDataGod/KratosForge/pull/2388), [#2389](https://github.com/KratosDataGod/KratosForge/pull/2389), [#2416](https://github.com/KratosDataGod/KratosForge/pull/2416), [#2446](https://github.com/KratosDataGod/KratosForge/pull/2446), [#2449](https://github.com/KratosDataGod/KratosForge/pull/2449), [#2454](https://github.com/KratosDataGod/KratosForge/pull/2454), [#2456](https://github.com/KratosDataGod/KratosForge/pull/2456), [#2459](https://github.com/KratosDataGod/KratosForge/pull/2459), [#2477](https://github.com/KratosDataGod/KratosForge/pull/2477), [#2535](https://github.com/KratosDataGod/KratosForge/pull/2535), [#2539](https://github.com/KratosDataGod/KratosForge/pull/2539), [#2551](https://github.com/KratosDataGod/KratosForge/pull/2551), [#2553](https://github.com/KratosDataGod/KratosForge/pull/2553), [#2561](https://github.com/KratosDataGod/KratosForge/pull/2561), [#2581](https://github.com/KratosDataGod/KratosForge/pull/2581), [#2584](https://github.com/KratosDataGod/KratosForge/pull/2584), [#2588](https://github.com/KratosDataGod/KratosForge/pull/2588), [#2589](https://github.com/KratosDataGod/KratosForge/pull/2589), [#2594](https://github.com/KratosDataGod/KratosForge/pull/2594), [#2597](https://github.com/KratosDataGod/KratosForge/pull/2597), [#2608](https://github.com/KratosDataGod/KratosForge/pull/2608), [#2615](https://github.com/KratosDataGod/KratosForge/pull/2615), [#2617](https://github.com/KratosDataGod/KratosForge/pull/2617), [#2619](https://github.com/KratosDataGod/KratosForge/pull/2619), [#2620](https://github.com/KratosDataGod/KratosForge/pull/2620), [#2626](https://github.com/KratosDataGod/KratosForge/pull/2626), [#2627](https://github.com/KratosDataGod/KratosForge/pull/2627), [#2631](https://github.com/KratosDataGod/KratosForge/pull/2631), [#2633](https://github.com/KratosDataGod/KratosForge/pull/2633), [#2635](https://github.com/KratosDataGod/KratosForge/pull/2635), [#2637](https://github.com/KratosDataGod/KratosForge/pull/2637), [#2639](https://github.com/KratosDataGod/KratosForge/pull/2639), [#2667](https://github.com/KratosDataGod/KratosForge/pull/2667), [#2680](https://github.com/KratosDataGod/KratosForge/pull/2680), [#2690](https://github.com/KratosDataGod/KratosForge/pull/2690), [#2692](https://github.com/KratosDataGod/KratosForge/pull/2692), [#2745](https://github.com/KratosDataGod/KratosForge/pull/2745), [#2747](https://github.com/KratosDataGod/KratosForge/pull/2747), [#2759](https://github.com/KratosDataGod/KratosForge/pull/2759), [#2760](https://github.com/KratosDataGod/KratosForge/pull/2760), [#2766](https://github.com/KratosDataGod/KratosForge/pull/2766), [#2772](https://github.com/KratosDataGod/KratosForge/pull/2772), [#2785](https://github.com/KratosDataGod/KratosForge/pull/2785), [#2797](https://github.com/KratosDataGod/KratosForge/pull/2797), [#2803](https://github.com/KratosDataGod/KratosForge/pull/2803), [#2818](https://github.com/KratosDataGod/KratosForge/pull/2818), [#2822](https://github.com/KratosDataGod/KratosForge/pull/2822), [#2846](https://github.com/KratosDataGod/KratosForge/pull/2846), [#2851](https://github.com/KratosDataGod/KratosForge/pull/2851), [#2857](https://github.com/KratosDataGod/KratosForge/pull/2857), [#2864](https://github.com/KratosDataGod/KratosForge/pull/2864), [#2868](https://github.com/KratosDataGod/KratosForge/pull/2868), [#2873](https://github.com/KratosDataGod/KratosForge/pull/2873), [#2877](https://github.com/KratosDataGod/KratosForge/pull/2877), [#2879](https://github.com/KratosDataGod/KratosForge/pull/2879), [#2883](https://github.com/KratosDataGod/KratosForge/pull/2883), [#2884](https://github.com/KratosDataGod/KratosForge/pull/2884), [#2886](https://github.com/KratosDataGod/KratosForge/pull/2886), [#2894](https://github.com/KratosDataGod/KratosForge/pull/2894), [#2900](https://github.com/KratosDataGod/KratosForge/pull/2900), [#2906](https://github.com/KratosDataGod/KratosForge/pull/2906), [#2914](https://github.com/KratosDataGod/KratosForge/pull/2914), [#2931](https://github.com/KratosDataGod/KratosForge/pull/2931), [#2933](https://github.com/KratosDataGod/KratosForge/pull/2933), [#2945](https://github.com/KratosDataGod/KratosForge/pull/2945), [#2966](https://github.com/KratosDataGod/KratosForge/pull/2966), [#2973](https://github.com/KratosDataGod/KratosForge/pull/2973), [#2980](https://github.com/KratosDataGod/KratosForge/pull/2980), [#2988](https://github.com/KratosDataGod/KratosForge/pull/2988), [#2991](https://github.com/KratosDataGod/KratosForge/pull/2991), [#2995](https://github.com/KratosDataGod/KratosForge/pull/2995), [#3003](https://github.com/KratosDataGod/KratosForge/pull/3003), [#3011](https://github.com/KratosDataGod/KratosForge/pull/3011), [#3028](https://github.com/KratosDataGod/KratosForge/pull/3028), [#3031](https://github.com/KratosDataGod/KratosForge/pull/3031), [#3046](https://github.com/KratosDataGod/KratosForge/pull/3046), [#3050](https://github.com/KratosDataGod/KratosForge/pull/3050), [#3054](https://github.com/KratosDataGod/KratosForge/pull/3054), [#3069](https://github.com/KratosDataGod/KratosForge/pull/3069), [#3073](https://github.com/KratosDataGod/KratosForge/pull/3073), [#3074](https://github.com/KratosDataGod/KratosForge/pull/3074), [#3090](https://github.com/KratosDataGod/KratosForge/pull/3090), [#3101](https://github.com/KratosDataGod/KratosForge/pull/3101), [#3118](https://github.com/KratosDataGod/KratosForge/pull/3118), [#3120](https://github.com/KratosDataGod/KratosForge/pull/3120), [#3132](https://github.com/KratosDataGod/KratosForge/pull/3132), [#3150](https://github.com/KratosDataGod/KratosForge/pull/3150), [#3151](https://github.com/KratosDataGod/KratosForge/pull/3151), [#3161](https://github.com/KratosDataGod/KratosForge/pull/3161), [#3181](https://github.com/KratosDataGod/KratosForge/pull/3181), [#3185](https://github.com/KratosDataGod/KratosForge/pull/3185), [#3190](https://github.com/KratosDataGod/KratosForge/pull/3190), [#3195](https://github.com/KratosDataGod/KratosForge/pull/3195), [#3196](https://github.com/KratosDataGod/KratosForge/pull/3196), [#3216](https://github.com/KratosDataGod/KratosForge/pull/3216), [#3220](https://github.com/KratosDataGod/KratosForge/pull/3220), [#3233](https://github.com/KratosDataGod/KratosForge/pull/3233), [#3243](https://github.com/KratosDataGod/KratosForge/pull/3243), [#3262](https://github.com/KratosDataGod/KratosForge/pull/3262), [#3273](https://github.com/KratosDataGod/KratosForge/pull/3273), [#3314](https://github.com/KratosDataGod/KratosForge/pull/3314), [#3315](https://github.com/KratosDataGod/KratosForge/pull/3315), [#3320](https://github.com/KratosDataGod/KratosForge/pull/3320), [#3328](https://github.com/KratosDataGod/KratosForge/pull/3328), [#3329](https://github.com/KratosDataGod/KratosForge/pull/3329), [#3338](https://github.com/KratosDataGod/KratosForge/pull/3338), [#3354](https://github.com/KratosDataGod/KratosForge/pull/3354), [#3357](https://github.com/KratosDataGod/KratosForge/pull/3357), [#3362](https://github.com/KratosDataGod/KratosForge/pull/3362), [#3368](https://github.com/KratosDataGod/KratosForge/pull/3368), [#3372](https://github.com/KratosDataGod/KratosForge/pull/3372), [#3373](https://github.com/KratosDataGod/KratosForge/pull/3373), [#3382](https://github.com/KratosDataGod/KratosForge/pull/3382), [#3384](https://github.com/KratosDataGod/KratosForge/pull/3384), [#3386](https://github.com/KratosDataGod/KratosForge/pull/3386), [#3387](https://github.com/KratosDataGod/KratosForge/pull/3387), [#3393](https://github.com/KratosDataGod/KratosForge/pull/3393), [#3395](https://github.com/KratosDataGod/KratosForge/pull/3395), [#3397](https://github.com/KratosDataGod/KratosForge/pull/3397), [#3400](https://github.com/KratosDataGod/KratosForge/pull/3400), [#3412](https://github.com/KratosDataGod/KratosForge/pull/3412), [#3427](https://github.com/KratosDataGod/KratosForge/pull/3427), [#3432](https://github.com/KratosDataGod/KratosForge/pull/3432), [#3433](https://github.com/KratosDataGod/KratosForge/pull/3433), [#3435](https://github.com/KratosDataGod/KratosForge/pull/3435), [#3451](https://github.com/KratosDataGod/KratosForge/pull/3451), [#3457](https://github.com/KratosDataGod/KratosForge/pull/3457), [#3462](https://github.com/KratosDataGod/KratosForge/pull/3462), [#3463](https://github.com/KratosDataGod/KratosForge/pull/3463), [#3464](https://github.com/KratosDataGod/KratosForge/pull/3464), [#3496](https://github.com/KratosDataGod/KratosForge/pull/3496), [#3511](https://github.com/KratosDataGod/KratosForge/pull/3511), [#3528](https://github.com/KratosDataGod/KratosForge/pull/3528), [#3538](https://github.com/KratosDataGod/KratosForge/pull/3538), [#3546](https://github.com/KratosDataGod/KratosForge/pull/3546), [#3550](https://github.com/KratosDataGod/KratosForge/pull/3550), [#3552](https://github.com/KratosDataGod/KratosForge/pull/3552), [#3559](https://github.com/KratosDataGod/KratosForge/pull/3559), [#3565](https://github.com/KratosDataGod/KratosForge/pull/3565), [#3569](https://github.com/KratosDataGod/KratosForge/pull/3569), [#3570](https://github.com/KratosDataGod/KratosForge/pull/3570), [#3571](https://github.com/KratosDataGod/KratosForge/pull/3571), [#3583](https://github.com/KratosDataGod/KratosForge/pull/3583), [#3584](https://github.com/KratosDataGod/KratosForge/pull/3584), [#3586](https://github.com/KratosDataGod/KratosForge/pull/3586), [#3588](https://github.com/KratosDataGod/KratosForge/pull/3588), [#3593](https://github.com/KratosDataGod/KratosForge/pull/3593), [#3595](https://github.com/KratosDataGod/KratosForge/pull/3595), [#3600](https://github.com/KratosDataGod/KratosForge/pull/3600), [#3603](https://github.com/KratosDataGod/KratosForge/pull/3603), [#3606](https://github.com/KratosDataGod/KratosForge/pull/3606), [#3608](https://github.com/KratosDataGod/KratosForge/pull/3608), [#3609](https://github.com/KratosDataGod/KratosForge/pull/3609), [#3615](https://github.com/KratosDataGod/KratosForge/pull/3615), [#3619](https://github.com/KratosDataGod/KratosForge/pull/3619), [#3637](https://github.com/KratosDataGod/KratosForge/pull/3637), [#3656](https://github.com/KratosDataGod/KratosForge/pull/3656), [#3660](https://github.com/KratosDataGod/KratosForge/pull/3660), [#3668](https://github.com/KratosDataGod/KratosForge/pull/3668), [#3696](https://github.com/KratosDataGod/KratosForge/pull/3696), [#3717](https://github.com/KratosDataGod/KratosForge/pull/3717), [#3724](https://github.com/KratosDataGod/KratosForge/pull/3724), [#3741](https://github.com/KratosDataGod/KratosForge/pull/3741), [#3749](https://github.com/KratosDataGod/KratosForge/pull/3749), [#3762](https://github.com/KratosDataGod/KratosForge/pull/3762), [#3763](https://github.com/KratosDataGod/KratosForge/pull/3763), [#3764](https://github.com/KratosDataGod/KratosForge/pull/3764), [#3767](https://github.com/KratosDataGod/KratosForge/pull/3767), [#3768](https://github.com/KratosDataGod/KratosForge/pull/3768), [#3772](https://github.com/KratosDataGod/KratosForge/pull/3772), [#3780](https://github.com/KratosDataGod/KratosForge/pull/3780), [#3813](https://github.com/KratosDataGod/KratosForge/pull/3813), [#3845](https://github.com/KratosDataGod/KratosForge/pull/3845), [#3874](https://github.com/KratosDataGod/KratosForge/pull/3874), [#3875](https://github.com/KratosDataGod/KratosForge/pull/3875), [#3894](https://github.com/KratosDataGod/KratosForge/pull/3894), [#3902](https://github.com/KratosDataGod/KratosForge/pull/3902), [#3911](https://github.com/KratosDataGod/KratosForge/pull/3911), [#3915](https://github.com/KratosDataGod/KratosForge/pull/3915), [#3918](https://github.com/KratosDataGod/KratosForge/pull/3918), [#3923](https://github.com/KratosDataGod/KratosForge/pull/3923), [#3927](https://github.com/KratosDataGod/KratosForge/pull/3927), [#3934](https://github.com/KratosDataGod/KratosForge/pull/3934), [#3939](https://github.com/KratosDataGod/KratosForge/pull/3939), [#3944](https://github.com/KratosDataGod/KratosForge/pull/3944), [#3945](https://github.com/KratosDataGod/KratosForge/pull/3945), [#3947](https://github.com/KratosDataGod/KratosForge/pull/3947), [#3955](https://github.com/KratosDataGod/KratosForge/pull/3955), [#3958](https://github.com/KratosDataGod/KratosForge/pull/3958), [#3967](https://github.com/KratosDataGod/KratosForge/pull/3967), [#3970](https://github.com/KratosDataGod/KratosForge/pull/3970), [#3977](https://github.com/KratosDataGod/KratosForge/pull/3977), [#4035](https://github.com/KratosDataGod/KratosForge/pull/4035), [#4039](https://github.com/KratosDataGod/KratosForge/pull/4039), [#4041](https://github.com/KratosDataGod/KratosForge/pull/4041), [#4044](https://github.com/KratosDataGod/KratosForge/pull/4044), [#4060](https://github.com/KratosDataGod/KratosForge/pull/4060), [#4067](https://github.com/KratosDataGod/KratosForge/pull/4067), [#4077](https://github.com/KratosDataGod/KratosForge/pull/4077), [#4081](https://github.com/KratosDataGod/KratosForge/pull/4081), [#4084](https://github.com/KratosDataGod/KratosForge/pull/4084), [#4086](https://github.com/KratosDataGod/KratosForge/pull/4086), [#4101](https://github.com/KratosDataGod/KratosForge/pull/4101), [#4109](https://github.com/KratosDataGod/KratosForge/pull/4109), [#4119](https://github.com/KratosDataGod/KratosForge/pull/4119), [#4132](https://github.com/KratosDataGod/KratosForge/pull/4132), [#4153](https://github.com/KratosDataGod/KratosForge/pull/4153), [#4156](https://github.com/KratosDataGod/KratosForge/pull/4156), [#4177](https://github.com/KratosDataGod/KratosForge/pull/4177), [#4186](https://github.com/KratosDataGod/KratosForge/pull/4186), [#4206](https://github.com/KratosDataGod/KratosForge/pull/4206), [#4209](https://github.com/KratosDataGod/KratosForge/pull/4209), [#4212](https://github.com/KratosDataGod/KratosForge/pull/4212), [#4258](https://github.com/KratosDataGod/KratosForge/pull/4258), [#4259](https://github.com/KratosDataGod/KratosForge/pull/4259)
- **Backlog:** [PB-012](PRODUCT_BACKLOG.md#pb-012), [PB-013](PRODUCT_BACKLOG.md#pb-013), [PB-015](PRODUCT_BACKLOG.md#pb-015), [PB-103](PRODUCT_BACKLOG.md#pb-103)
- **Recommended next action:** Close the gaps the supported-API table in notebook-spark-on-this-pc.md lists; a Prove run of a MERGE, UPDATE and DELETE notebook is still to do (PB-015).

### FEAT-NB-05

**notebookutils and mssparkutils on this PC.** fs (ls, head, put, append, cp, mv, rm, mkdirs, exists), credentials (getToken, getSecret, isValidToken), notebook (run, exit, runMultiple, validateDAG; Fabric items read-only, Preview), runtime.context, session, lakehouse (read-only, Preview), udf.getFunctions (read-only, Preview), nbResPath and variableLibrary.

- **Pillar and category:** Local development; Local Development and Execution
- **Status:** Partially Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook cells
- **Evidence:** test: sidecar/tests/test_notebookutils_fs.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_notebookutils_helpers.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_notebook_parity.py::test_notebookutils_fs_runtime_and_exit (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_notebook_parity.py::test_notebookutils_get_token_uses_the_sign_in; smoke: notebookutils was present in a fresh kernel namespace; test: sidecar/tests/test_notebookutils_fs.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): notebookutils fs.ls and runtime context)
- **Source:** `sidecar/fabric_desktop/notebookutils_local.py`
- **Tests:** `sidecar/tests/test_notebook_parity.py`, `sidecar/tests/test_notebookutils_fs.py`, `sidecar/tests/test_notebookutils_helpers.py`
- **Docs:** [docs/notebooks.md](../notebooks.md)
- **Known limitations:** mount/unmount, warehouse and connections run in Fabric. runMultiple runs one notebook at a time. Changes to Fabric items (create, update, delete) run in Fabric.
- **Pull requests and issues:** [#446](https://github.com/KratosDataGod/KratosForge/pull/446), [#477](https://github.com/KratosDataGod/KratosForge/pull/477), [#481](https://github.com/KratosDataGod/KratosForge/pull/481), [#483](https://github.com/KratosDataGod/KratosForge/pull/483), [#541](https://github.com/KratosDataGod/KratosForge/pull/541), [#545](https://github.com/KratosDataGod/KratosForge/pull/545), [#547](https://github.com/KratosDataGod/KratosForge/pull/547), [#585](https://github.com/KratosDataGod/KratosForge/pull/585), [#633](https://github.com/KratosDataGod/KratosForge/pull/633), [#890](https://github.com/KratosDataGod/KratosForge/pull/890), [#1446](https://github.com/KratosDataGod/KratosForge/pull/1446), [#1449](https://github.com/KratosDataGod/KratosForge/pull/1449), [#1548](https://github.com/KratosDataGod/KratosForge/pull/1548)
- **Backlog:** [PB-012](PRODUCT_BACKLOG.md#pb-012), [PB-013](PRODUCT_BACKLOG.md#pb-013), [PB-103](PRODUCT_BACKLOG.md#pb-103)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): the Preview rows on a tenant.

### FEAT-NB-06

**Run other notebooks and magics.** %run and notebookutils.notebook.run with parameters; %%sql with _sqldf, %sql inside Python, %pip into the notebook's environment, %env, %timeit, %who, %%writefile, %autoreload, %history and In/Out, and Databricks' %md/%sql/%python cells.

- **Pillar and category:** Local development; SQL, Python, and Notebook Development
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook cells
- **Evidence:** test: sidecar/tests/test_notebook_magics.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_notebook_magics_windows.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_notebook_autoreload.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_notebook_history.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_notebook_parity.py::test_run_another_notebook_with_parameters_and_percent_run (sidecar suite passed in this assessment (656 passed, 2 skipped)); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): %%sql, %time and %run)
- **Source:** `sidecar/fabric_desktop/notebook.py`, `sidecar/fabric_desktop/magics.py`, `sidecar/fabric_desktop/pip_magic.py`, `sidecar/fabric_desktop/autoreload.py`
- **Tests:** `sidecar/tests/test_notebook_parity.py`, `sidecar/tests/test_notebook_magics.py`, `sidecar/tests/test_notebook_magics_windows.py`, `sidecar/tests/test_notebook_autoreload.py`, `sidecar/tests/test_notebook_history.py`
- **Docs:** [docs/notebooks.md](../notebooks.md), [docs/notebook-magics.md](../notebook-magics.md)
- **Known limitations:** %%spark, %%sparkr and %%csharp run in Fabric.
- **Pull requests and issues:** [#352](https://github.com/KratosDataGod/KratosForge/pull/352), [#440](https://github.com/KratosDataGod/KratosForge/pull/440), [#467](https://github.com/KratosDataGod/KratosForge/pull/467), [#478](https://github.com/KratosDataGod/KratosForge/pull/478), [#513](https://github.com/KratosDataGod/KratosForge/pull/513), [#514](https://github.com/KratosDataGod/KratosForge/pull/514), [#515](https://github.com/KratosDataGod/KratosForge/pull/515), [#516](https://github.com/KratosDataGod/KratosForge/pull/516), [#517](https://github.com/KratosDataGod/KratosForge/pull/517), [#518](https://github.com/KratosDataGod/KratosForge/pull/518), [#519](https://github.com/KratosDataGod/KratosForge/pull/519), [#692](https://github.com/KratosDataGod/KratosForge/pull/692), [#1307](https://github.com/KratosDataGod/KratosForge/pull/1307)
- **Backlog:** [PB-028](PRODUCT_BACKLOG.md#pb-028), [PB-103](PRODUCT_BACKLOG.md#pb-103)
- **Recommended next action:** Implementation review of the magics PRs.

### FEAT-NB-07

**Where a notebook can run (compute check).** A saved This PC / Fabric choice per notebook and a check that reads each cell's Python (aliased and from-imports, SQL in variables) and names the cells that block each side, or that it can't read (Unknown, never taken as runs here).

- **Pillar and category:** Local development; Local Development and Execution
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook ribbon > Runs on
- **Evidence:** test: sidecar/tests/test_fabric_compute.py (passed in the 2026-10-22 refresh run at be3e45b); code: sidecar/fabric_desktop/fabric_run.py _FABRIC_ONLY no longer lists variableLibrary; test: sidecar/tests/test_notebook.py::test_open_and_save_say_where_the_notebook_can_run (sidecar suite passed in this assessment (656 passed, 2 skipped)); code: sidecar/fabric_desktop/fabric_run.py _FABRIC_ONLY lists notebookutils.variableLibrary, which notebookutils_local implements; test: sidecar/tests/test_compute_check_ast.py (30 tests (aliases, Unknown, Prove/validate/advice/risk read the same result); passed on the PB-014 branch, fail on main); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Compute check names the cell that blocks this PC or Fabric)
- **Source:** `sidecar/fabric_desktop/fabric_run.py`, `app/ui/app.js`
- **Tests:** `sidecar/tests/test_notebook.py`, `sidecar/tests/test_fabric_compute.py`, `sidecar/tests/test_compute_check_ast.py`
- **Docs:** [docs/notebooks.md](../notebooks.md)
- **Known limitations:** Regex-based. No 'unknown' outcome.
- **Pull requests and issues:** [#29](https://github.com/KratosDataGod/KratosForge/pull/29), [#410](https://github.com/KratosDataGod/KratosForge/pull/410), [#1190](https://github.com/KratosDataGod/KratosForge/pull/1190), [#1262](https://github.com/KratosDataGod/KratosForge/pull/1262), [#1275](https://github.com/KratosDataGod/KratosForge/pull/1275), [#1300](https://github.com/KratosDataGod/KratosForge/pull/1300), [#1305](https://github.com/KratosDataGod/KratosForge/pull/1305), [#1324](https://github.com/KratosDataGod/KratosForge/pull/1324), [#1663](https://github.com/KratosDataGod/KratosForge/pull/1663)
- **Owning workstream:** Prove (FD-111)
- **Backlog:** [PB-013](PRODUCT_BACKLOG.md#pb-013), [PB-014](PRODUCT_BACKLOG.md#pb-014), [PB-017](PRODUCT_BACKLOG.md#pb-017)
- **Recommended next action:** AST analyzer with an Unknown outcome (PB-014).

### FEAT-NB-08

**Autocomplete and variables pane.** Completion from the live kernel plus table names, and in %%sql cells the columns of an aliased table (cached for offline use); variables pane hides secret-looking values.

- **Pillar and category:** Local development; Developer Experience and Productivity
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook editor, View > Variables
- **Evidence:** test: sidecar/tests/test_notebook_parity.py::test_variables_hide_secrets_and_completion_lists_attributes (sidecar suite passed in this assessment (656 passed, 2 skipped)); smoke: kernel_variables listed df; kernel_complete returned items only for names in the namespace; test: sidecar/tests/test_debugging.py (passed in the 2026-10-17 refresh run at 9715e28); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Completion after reading OneLake data; Variables hides secrets)
- **Source:** `sidecar/fabric_desktop/notebook.py`, `app/ui/notebook.js`, `app/ui/debugging.js`, `sidecar/fabric_desktop/kernel_host.py`, `sidecar/fabric_desktop/schema_cache.py`
- **Tests:** `sidecar/tests/test_notebook_parity.py`, `sidecar/tests/test_debugging.py`, `app/tests/browser/notebook-sql-complete.test.cjs`, `sidecar/tests/test_schema_cache.py`
- **Docs:** [docs/notebooks.md](../notebooks.md)
- **Known limitations:** Python completes only what the kernel has run; %%sql cells complete columns from the lakehouse's Delta schemas. No completion when Runs on is Fabric. Variable history, watches and hidden-state warnings are Preview (PR #129).
- **Pull requests and issues:** [#129](https://github.com/KratosDataGod/KratosForge/pull/129), [#901](https://github.com/KratosDataGod/KratosForge/pull/901), [#1508](https://github.com/KratosDataGod/KratosForge/pull/1508), [#1511](https://github.com/KratosDataGod/KratosForge/pull/1511)
- **Backlog:** [PB-027](PRODUCT_BACKLOG.md#pb-027)
- **Recommended next action:** Merge the %%sql column completion PR for PB-027, then verify it on a real lakehouse.

### FEAT-NB-09

**Cell dependencies and stale cells.** Static analysis of what each cell defines, reads and writes; stale cells marked; Run stale cells asks before side effects.

- **Pillar and category:** Local development; Developer Experience and Productivity
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook View and Run tabs
- **Evidence:** test: sidecar/tests/test_depgraph.py::test_tables_written_by_one_cell_and_read_by_another (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: app/tests/ui.test.cjs stale cells; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Uses and defines shown; a cell marked stale after the cell it uses ran again; Run stale cells)
- **Source:** `sidecar/fabric_desktop/depgraph.py`, `app/ui/deps.js`
- **Tests:** `sidecar/tests/test_depgraph.py`
- **Docs:** [docs/notebooks.md](../notebooks.md)
- **Known limitations:** Declared dependencies have no UI. External table changes don't mark cells stale.
- **Pull requests and issues:** [#68](https://github.com/KratosDataGod/KratosForge/pull/68), [#1298](https://github.com/KratosDataGod/KratosForge/pull/1298), [#3726](https://github.com/KratosDataGod/KratosForge/pull/3726), [#3840](https://github.com/KratosDataGod/KratosForge/pull/3840), [#4015](https://github.com/KratosDataGod/KratosForge/pull/4015), [#4076](https://github.com/KratosDataGod/KratosForge/pull/4076)
- **Owning workstream:** Prove
- **Backlog:** [PB-085](PRODUCT_BACKLOG.md#pb-085)
- **Recommended next action:** Add UI to declare depends_on (engine reads it, no UI sets it); mark stale on a new Delta version.

### FEAT-NB-10

**New notebook wizard.** Three templates (clean, join and aggregate, load a file) that write runnable lakehouse-module code and a proof contract.

- **Pillar and category:** Local development; Developer Experience and Productivity
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Create > Notebook from a template
- **Evidence:** test: sidecar/tests/test_wizard.py::test_every_template_writes_code_that_parses_and_uses_the_lakehouse_module (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_wizard.py::test_a_wizard_notebook_proves_the_same_with_its_contract; smoke: wizard_templates listed clean, join_aggregate, load_file; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Wizard cells ran on OneLake data; the overwrite waited for the typed confirm)
- **Source:** `sidecar/fabric_desktop/wizard.py`, `app/ui/wizard.js`
- **Tests:** `sidecar/tests/test_wizard.py`
- **Docs:** [docs/notebooks.md](../notebooks.md)
- **Known limitations:** Three fixed templates. No launch from a table.
- **Pull requests and issues:** [#65](https://github.com/KratosDataGod/KratosForge/pull/65), [#1332](https://github.com/KratosDataGod/KratosForge/pull/1332), [#3808](https://github.com/KratosDataGod/KratosForge/pull/3808)
- **Owning workstream:** Prove
- **Backlog:** [PB-034](PRODUCT_BACKLOG.md#pb-034)
- **Recommended next action:** Add the entry point from a lakehouse table (plan Stage 3).

### FEAT-NB-11

**TOML job runner.** A job file runs DuckDB SQL or a Polars transform locally, checks the result and publishes Delta to OneLake.

- **Pillar and category:** Local development; Data Engineering and Transformation
- **Status:** Implemented but Not Exposed. **Verification:** Partially Verified.
- **Where people reach it:** CLI only (fabric-desktop preview|run)
- **Evidence:** test: sidecar/tests/test_local.py::test_duckdb_job_runs_locally (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_local.py::test_polars_job_runs_locally; smoke: preview_job on examples/sales_by_region.toml returned 3 rows; CLI lists preview/run; test: sidecar/tests/test_measurement.py (Passed at b19b7456 in the 2026-10-28 23:42 product check)
- **Source:** `sidecar/fabric_desktop/jobs.py`, `sidecar/fabric_desktop/publish.py`, `sidecar/fabric_desktop/cli.py`
- **Tests:** `sidecar/tests/test_local.py`, `sidecar/tests/test_measurement.py`
- **Docs:** [docs/notebooks.md](../notebooks.md)
- **Known limitations:** No managed-table write guard (inference). No UI; Monitor and Optimize label its runs Job run.
- **Pull requests and issues:** [#908](https://github.com/KratosDataGod/KratosForge/pull/908)
- **Backlog:** [PB-079](PRODUCT_BACKLOG.md#pb-079), [PB-099](PRODUCT_BACKLOG.md#pb-099)
- **Recommended next action:** Decide: expose jobs in the app or mark them a CLI/agent feature and document so (PB-079).

### FEAT-SQL-01

**SQL query page.** Spark SQL per lakehouse translated by sqlglot to DuckDB over OneLake Delta; first 1,000 rows, Copy, Download CSV, Save as table, Open in notebook.

- **Pillar and category:** Local development; SQL, Python, and Notebook Development
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Workspaces > lakehouse > SQL query
- **Evidence:** test: sidecar/tests/test_notebook.py::test_sql_runs_spark_sql_over_lakehouse_tables (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_notebook.py::test_sql_result_saves_as_a_table_and_exports_csv; test: sidecar/tests/test_sql_editor.py (passed in the 2026-10-17 refresh run at 9715e28); test: sidecar/tests/test_sql_exec.py (passed in the 2026-10-17 refresh run at 9715e28); test: app/tests/browser/sql-editor.test.cjs (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Read-only query on a lakehouse table with its snapshot version)
- **Source:** `sidecar/fabric_desktop/sql.py`, `sidecar/fabric_desktop/service.py`, `app/ui/app.js`, `app/ui/sqleditor.js`, `sidecar/fabric_desktop/sql_exec.py`, `sidecar/fabric_desktop/sql_worker.py`, `sidecar/fabric_desktop/sql_format.py`
- **Tests:** `sidecar/tests/test_notebook.py`, `sidecar/tests/test_sql_editor.py`, `sidecar/tests/test_sql_exec.py`, `app/tests/browser/sql-editor.test.cjs`
- **Docs:** [docs/notebooks.md](../notebooks.md), [docs/sql-execution.md](../sql-execution.md)
- **Known limitations:** Read-only. Download CSV re-runs the query. Engine and browser tests run with Fabric faked.
- **Pull requests and issues:** [#118](https://github.com/KratosDataGod/KratosForge/pull/118), [#134](https://github.com/KratosDataGod/KratosForge/pull/134), [#639](https://github.com/KratosDataGod/KratosForge/pull/639), [#676](https://github.com/KratosDataGod/KratosForge/pull/676), [#703](https://github.com/KratosDataGod/KratosForge/pull/703), [#1245](https://github.com/KratosDataGod/KratosForge/pull/1245), [#1268](https://github.com/KratosDataGod/KratosForge/pull/1268), [#1622](https://github.com/KratosDataGod/KratosForge/pull/1622), [#1632](https://github.com/KratosDataGod/KratosForge/pull/1632), [#1633](https://github.com/KratosDataGod/KratosForge/pull/1633), [#1635](https://github.com/KratosDataGod/KratosForge/pull/1635), [#1852](https://github.com/KratosDataGod/KratosForge/pull/1852), [#1869](https://github.com/KratosDataGod/KratosForge/pull/1869), [#1898](https://github.com/KratosDataGod/KratosForge/pull/1898), [#1900](https://github.com/KratosDataGod/KratosForge/pull/1900), [#1912](https://github.com/KratosDataGod/KratosForge/pull/1912), [#1913](https://github.com/KratosDataGod/KratosForge/pull/1913), [#1939](https://github.com/KratosDataGod/KratosForge/pull/1939), [#2194](https://github.com/KratosDataGod/KratosForge/pull/2194), [#2212](https://github.com/KratosDataGod/KratosForge/pull/2212), [#2248](https://github.com/KratosDataGod/KratosForge/pull/2248), [#2273](https://github.com/KratosDataGod/KratosForge/pull/2273), [#2277](https://github.com/KratosDataGod/KratosForge/pull/2277), [#2375](https://github.com/KratosDataGod/KratosForge/pull/2375), [#2406](https://github.com/KratosDataGod/KratosForge/pull/2406), [#2439](https://github.com/KratosDataGod/KratosForge/pull/2439), [#2451](https://github.com/KratosDataGod/KratosForge/pull/2451), [#2475](https://github.com/KratosDataGod/KratosForge/pull/2475), [#2478](https://github.com/KratosDataGod/KratosForge/pull/2478), [#2490](https://github.com/KratosDataGod/KratosForge/pull/2490), [#2496](https://github.com/KratosDataGod/KratosForge/pull/2496), [#2497](https://github.com/KratosDataGod/KratosForge/pull/2497), [#2502](https://github.com/KratosDataGod/KratosForge/pull/2502), [#2519](https://github.com/KratosDataGod/KratosForge/pull/2519), [#2528](https://github.com/KratosDataGod/KratosForge/pull/2528), [#2542](https://github.com/KratosDataGod/KratosForge/pull/2542), [#2582](https://github.com/KratosDataGod/KratosForge/pull/2582), [#2583](https://github.com/KratosDataGod/KratosForge/pull/2583), [#2587](https://github.com/KratosDataGod/KratosForge/pull/2587), [#2596](https://github.com/KratosDataGod/KratosForge/pull/2596), [#2598](https://github.com/KratosDataGod/KratosForge/pull/2598), [#2604](https://github.com/KratosDataGod/KratosForge/pull/2604), [#2610](https://github.com/KratosDataGod/KratosForge/pull/2610), [#2616](https://github.com/KratosDataGod/KratosForge/pull/2616), [#2618](https://github.com/KratosDataGod/KratosForge/pull/2618), [#2632](https://github.com/KratosDataGod/KratosForge/pull/2632), [#2677](https://github.com/KratosDataGod/KratosForge/pull/2677), [#2678](https://github.com/KratosDataGod/KratosForge/pull/2678), [#2679](https://github.com/KratosDataGod/KratosForge/pull/2679), [#2694](https://github.com/KratosDataGod/KratosForge/pull/2694), [#2722](https://github.com/KratosDataGod/KratosForge/pull/2722), [#2723](https://github.com/KratosDataGod/KratosForge/pull/2723), [#2753](https://github.com/KratosDataGod/KratosForge/pull/2753), [#2754](https://github.com/KratosDataGod/KratosForge/pull/2754), [#2757](https://github.com/KratosDataGod/KratosForge/pull/2757), [#2763](https://github.com/KratosDataGod/KratosForge/pull/2763), [#2770](https://github.com/KratosDataGod/KratosForge/pull/2770), [#2779](https://github.com/KratosDataGod/KratosForge/pull/2779), [#2783](https://github.com/KratosDataGod/KratosForge/pull/2783), [#2790](https://github.com/KratosDataGod/KratosForge/pull/2790), [#2791](https://github.com/KratosDataGod/KratosForge/pull/2791), [#2792](https://github.com/KratosDataGod/KratosForge/pull/2792), [#2794](https://github.com/KratosDataGod/KratosForge/pull/2794), [#2795](https://github.com/KratosDataGod/KratosForge/pull/2795), [#2796](https://github.com/KratosDataGod/KratosForge/pull/2796), [#2798](https://github.com/KratosDataGod/KratosForge/pull/2798), [#2799](https://github.com/KratosDataGod/KratosForge/pull/2799), [#2804](https://github.com/KratosDataGod/KratosForge/pull/2804), [#2810](https://github.com/KratosDataGod/KratosForge/pull/2810), [#2814](https://github.com/KratosDataGod/KratosForge/pull/2814), [#2817](https://github.com/KratosDataGod/KratosForge/pull/2817), [#2826](https://github.com/KratosDataGod/KratosForge/pull/2826), [#2829](https://github.com/KratosDataGod/KratosForge/pull/2829), [#2832](https://github.com/KratosDataGod/KratosForge/pull/2832), [#2837](https://github.com/KratosDataGod/KratosForge/pull/2837), [#2840](https://github.com/KratosDataGod/KratosForge/pull/2840), [#2841](https://github.com/KratosDataGod/KratosForge/pull/2841), [#2847](https://github.com/KratosDataGod/KratosForge/pull/2847), [#2861](https://github.com/KratosDataGod/KratosForge/pull/2861), [#2865](https://github.com/KratosDataGod/KratosForge/pull/2865), [#2870](https://github.com/KratosDataGod/KratosForge/pull/2870), [#2874](https://github.com/KratosDataGod/KratosForge/pull/2874), [#2887](https://github.com/KratosDataGod/KratosForge/pull/2887), [#2888](https://github.com/KratosDataGod/KratosForge/pull/2888), [#2890](https://github.com/KratosDataGod/KratosForge/pull/2890), [#2898](https://github.com/KratosDataGod/KratosForge/pull/2898), [#2915](https://github.com/KratosDataGod/KratosForge/pull/2915), [#2924](https://github.com/KratosDataGod/KratosForge/pull/2924), [#2925](https://github.com/KratosDataGod/KratosForge/pull/2925), [#2932](https://github.com/KratosDataGod/KratosForge/pull/2932), [#2943](https://github.com/KratosDataGod/KratosForge/pull/2943), [#2952](https://github.com/KratosDataGod/KratosForge/pull/2952), [#2954](https://github.com/KratosDataGod/KratosForge/pull/2954), [#2965](https://github.com/KratosDataGod/KratosForge/pull/2965), [#2971](https://github.com/KratosDataGod/KratosForge/pull/2971), [#2972](https://github.com/KratosDataGod/KratosForge/pull/2972), [#2978](https://github.com/KratosDataGod/KratosForge/pull/2978), [#2981](https://github.com/KratosDataGod/KratosForge/pull/2981), [#2992](https://github.com/KratosDataGod/KratosForge/pull/2992), [#2993](https://github.com/KratosDataGod/KratosForge/pull/2993), [#2996](https://github.com/KratosDataGod/KratosForge/pull/2996), [#2999](https://github.com/KratosDataGod/KratosForge/pull/2999), [#3004](https://github.com/KratosDataGod/KratosForge/pull/3004), [#3007](https://github.com/KratosDataGod/KratosForge/pull/3007), [#3043](https://github.com/KratosDataGod/KratosForge/pull/3043), [#3045](https://github.com/KratosDataGod/KratosForge/pull/3045), [#3058](https://github.com/KratosDataGod/KratosForge/pull/3058), [#3067](https://github.com/KratosDataGod/KratosForge/pull/3067), [#3075](https://github.com/KratosDataGod/KratosForge/pull/3075), [#3076](https://github.com/KratosDataGod/KratosForge/pull/3076), [#3081](https://github.com/KratosDataGod/KratosForge/pull/3081), [#3122](https://github.com/KratosDataGod/KratosForge/pull/3122), [#3135](https://github.com/KratosDataGod/KratosForge/pull/3135), [#3145](https://github.com/KratosDataGod/KratosForge/pull/3145), [#3164](https://github.com/KratosDataGod/KratosForge/pull/3164), [#3179](https://github.com/KratosDataGod/KratosForge/pull/3179), [#3184](https://github.com/KratosDataGod/KratosForge/pull/3184), [#3230](https://github.com/KratosDataGod/KratosForge/pull/3230), [#3242](https://github.com/KratosDataGod/KratosForge/pull/3242), [#3248](https://github.com/KratosDataGod/KratosForge/pull/3248), [#3250](https://github.com/KratosDataGod/KratosForge/pull/3250), [#3274](https://github.com/KratosDataGod/KratosForge/pull/3274), [#3304](https://github.com/KratosDataGod/KratosForge/pull/3304), [#3361](https://github.com/KratosDataGod/KratosForge/pull/3361), [#3391](https://github.com/KratosDataGod/KratosForge/pull/3391), [#3431](https://github.com/KratosDataGod/KratosForge/pull/3431), [#3437](https://github.com/KratosDataGod/KratosForge/pull/3437), [#3445](https://github.com/KratosDataGod/KratosForge/pull/3445), [#3446](https://github.com/KratosDataGod/KratosForge/pull/3446), [#3447](https://github.com/KratosDataGod/KratosForge/pull/3447), [#3453](https://github.com/KratosDataGod/KratosForge/pull/3453), [#3638](https://github.com/KratosDataGod/KratosForge/pull/3638), [#3649](https://github.com/KratosDataGod/KratosForge/pull/3649), [#3658](https://github.com/KratosDataGod/KratosForge/pull/3658), [#3701](https://github.com/KratosDataGod/KratosForge/pull/3701), [#3746](https://github.com/KratosDataGod/KratosForge/pull/3746), [#3835](https://github.com/KratosDataGod/KratosForge/pull/3835), [#3836](https://github.com/KratosDataGod/KratosForge/pull/3836), [#3850](https://github.com/KratosDataGod/KratosForge/pull/3850), [#3857](https://github.com/KratosDataGod/KratosForge/pull/3857), [#3860](https://github.com/KratosDataGod/KratosForge/pull/3860), [#3862](https://github.com/KratosDataGod/KratosForge/pull/3862), [#3863](https://github.com/KratosDataGod/KratosForge/pull/3863), [#3865](https://github.com/KratosDataGod/KratosForge/pull/3865), [#3871](https://github.com/KratosDataGod/KratosForge/pull/3871), [#3964](https://github.com/KratosDataGod/KratosForge/pull/3964), [#3965](https://github.com/KratosDataGod/KratosForge/pull/3965), [#3968](https://github.com/KratosDataGod/KratosForge/pull/3968), [#3974](https://github.com/KratosDataGod/KratosForge/pull/3974), [#4030](https://github.com/KratosDataGod/KratosForge/pull/4030), [#4032](https://github.com/KratosDataGod/KratosForge/pull/4032), [#4034](https://github.com/KratosDataGod/KratosForge/pull/4034), [#4038](https://github.com/KratosDataGod/KratosForge/pull/4038), [#4057](https://github.com/KratosDataGod/KratosForge/pull/4057), [#4066](https://github.com/KratosDataGod/KratosForge/pull/4066), [#4074](https://github.com/KratosDataGod/KratosForge/pull/4074), [#4075](https://github.com/KratosDataGod/KratosForge/pull/4075), [#4083](https://github.com/KratosDataGod/KratosForge/pull/4083), [#4116](https://github.com/KratosDataGod/KratosForge/pull/4116), [#4120](https://github.com/KratosDataGod/KratosForge/pull/4120), [#4148](https://github.com/KratosDataGod/KratosForge/pull/4148), [#4155](https://github.com/KratosDataGod/KratosForge/pull/4155), [#4204](https://github.com/KratosDataGod/KratosForge/pull/4204), [#4218](https://github.com/KratosDataGod/KratosForge/pull/4218), [#4219](https://github.com/KratosDataGod/KratosForge/pull/4219), [#4257](https://github.com/KratosDataGod/KratosForge/pull/4257)
- **Owning workstream:** SQL development sprint
- **Backlog:** [PB-021](PRODUCT_BACKLOG.md#pb-021), [PB-022](PRODUCT_BACKLOG.md#pb-022), [PB-023](PRODUCT_BACKLOG.md#pb-023), [PB-099](PRODUCT_BACKLOG.md#pb-099)
- **Recommended next action:** SQL editor rows are tracked by the warehouse program now (WH-08 Messages and Chart merged).

### FEAT-SQL-02

**%%sql cells.** Spark SQL cells over the attached lakehouse through the local Spark session.

- **Pillar and category:** Local development; SQL, Python, and Notebook Development
- **Status:** Partially Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook cells
- **Evidence:** test: sidecar/tests/test_notebook_parity.py::test_spark_session_builder_and_temp_views_and_sql_cells (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_notebook.py::test_sql_uses_utc_whatever_this_pc_time_zone_is; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): %%sql cells on OneLake data)
- **Source:** `sidecar/fabric_desktop/notebook.py`, `sidecar/fabric_desktop/sql.py`
- **Tests:** `sidecar/tests/test_notebook_parity.py`
- **Docs:** [docs/notebooks.md](../notebooks.md)
- **Known limitations:** MERGE, UPDATE and DELETE in a %%sql cell stop the run and say they run in Fabric.
- **Backlog:** [PB-012](PRODUCT_BACKLOG.md#pb-012), [PB-013](PRODUCT_BACKLOG.md#pb-013)
- **Recommended next action:** Make a MERGE/UPDATE/DELETE cell end with a visible 'skipped on this PC' status instead of ok (PB-013).

### FEAT-PRV-01

**Prove this notebook.** Pins input versions, runs the notebook on the PC and in Fabric into sandboxes, verifies outputs per table and records a verdict.

- **Pillar and category:** Local development; Reliability, Testing, and Performance
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook ribbon > Prove
- **Evidence:** test: sidecar/tests/test_prove.py::test_a_proof_runs_both_sides_from_pinned_inputs_without_touching_shared_tables (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_prove.py::test_a_write_to_an_input_during_the_proof_makes_it_inconclusive; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Same results on this PC and in Fabric, every row compared (fixed by #3772))
- **Source:** `sidecar/fabric_desktop/prove_service.py`, `sidecar/fabric_desktop/proof.py`, `sidecar/fabric_desktop/proof_runtime.py`, `sidecar/fabric_desktop/proof_spark.py`, `app/ui/prove.js`
- **Tests:** `sidecar/tests/test_prove.py`, `sidecar/tests/test_prove_spark.py`
- **Docs:** [docs/prove/how-proofs-work.md](../prove/how-proofs-work.md), [docs/prove/plan.md](../prove/plan.md)
- **Known limitations:** Spark notebooks proven with a real Spark standing in for Fabric's, not yet on a live tenant. One proof at a time. TZ fixed only where time.tzset exists (not Windows).
- **Pull requests and issues:** [#59](https://github.com/KratosDataGod/KratosForge/pull/59), [#62](https://github.com/KratosDataGod/KratosForge/pull/62), [#65](https://github.com/KratosDataGod/KratosForge/pull/65), [#683](https://github.com/KratosDataGod/KratosForge/pull/683), [#708](https://github.com/KratosDataGod/KratosForge/pull/708), [#717](https://github.com/KratosDataGod/KratosForge/pull/717), [#733](https://github.com/KratosDataGod/KratosForge/pull/733), [#771](https://github.com/KratosDataGod/KratosForge/pull/771), [#778](https://github.com/KratosDataGod/KratosForge/pull/778), [#1035](https://github.com/KratosDataGod/KratosForge/pull/1035), [#1157](https://github.com/KratosDataGod/KratosForge/pull/1157), [#1272](https://github.com/KratosDataGod/KratosForge/pull/1272), [#1436](https://github.com/KratosDataGod/KratosForge/pull/1436)
- **Owning workstream:** Prove
- **Backlog:** [PB-002](PRODUCT_BACKLOG.md#pb-002)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): one proof on a tenant (PB-002). The column heatmap (plan Stage 3) is an addition.

### FEAT-PRV-02

**Output verification rules.** Keyed or whole-row comparison with tolerances, ignored columns and a fingerprint level above a row limit.

- **Pillar and category:** Local development; Data Governance and Quality
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Prove panel
- **Evidence:** test: sidecar/tests/test_prove.py::test_tiny_floating_point_drift_passes_the_default_tolerance (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_prove.py::test_verify_whole_rows_counts_duplicates_and_reports_levels; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Rules set and read back; a bad rule name refused)
- **Source:** `sidecar/fabric_desktop/verify.py`
- **Tests:** `sidecar/tests/test_prove.py`
- **Docs:** [docs/prove/how-proofs-work.md](../prove/how-proofs-work.md)
- **Owning workstream:** Prove
- **Recommended next action:** Reuse for SQL and metadata compare (one comparison engine).

### FEAT-PRV-03

**Run receipts.** Tamper-evident receipts (SHA-256 id) of what ran where, exported to Markdown or HTML with chosen redactions.

- **Pillar and category:** Enterprise services; Security and Enterprise Readiness
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Prove > Receipt
- **Evidence:** test: sidecar/tests/test_receipts_env.py::test_store_writes_once_and_detects_tampering (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_receipts_env.py::test_export_redacts_what_was_chosen_and_keeps_the_id; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Receipt with cost and limits)
- **Source:** `sidecar/fabric_desktop/receipts.py`, `sidecar/fabric_desktop/prove_service.py`
- **Tests:** `sidecar/tests/test_receipts_env.py`
- **Docs:** [docs/prove/how-proofs-work.md](../prove/how-proofs-work.md)
- **Known limitations:** No receipt list UI (receipts_list has no caller).
- **Owning workstream:** Prove
- **Backlog:** [PB-007](PRODUCT_BACKLOG.md#pb-007)
- **Recommended next action:** Feed receipts into the audit trail (FD-125, PR #89).

### FEAT-PRV-04

**Environment profile.** Imports found per cell and classified for this PC and Fabric; observed Fabric versions remembered.

- **Pillar and category:** Local development; Local Development and Execution
- **Status:** Partially Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Prove > Packages only
- **Evidence:** test: sidecar/tests/test_receipts_env.py::test_check_classifies_each_module_for_both_places (sidecar suite passed in this assessment (656 passed, 2 skipped)); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Environment check per module)
- **Source:** `sidecar/fabric_desktop/envprofile.py`
- **Tests:** `sidecar/tests/test_receipts_env.py`
- **Docs:** [docs/prove/how-proofs-work.md](../prove/how-proofs-work.md)
- **Known limitations:** Nothing installs packages. Fabric runtime list is documented, not queried.
- **Owning workstream:** Prove (FD-109)
- **Backlog:** [PB-016](PRODUCT_BACKLOG.md#pb-016)
- **Recommended next action:** Package source is decided (IT wheel folder, then PyPI if policy allows; #1765). Next: Fabric Environment items and drift shown before a run (PB-016).

### FEAT-PRV-05

**Scorecard and run measurement.** Correctness, time, resources and cost labelled measured, estimated or not available.

- **Pillar and category:** Local development; Enterprise Administration and FinOps
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Prove > Full scorecard
- **Evidence:** test: app/tests/ui.test.cjs a scorecard never shows an estimate or a missing number as measured (sidecar suite passed in this assessment (656 passed, 2 skipped)); code: sidecar/fabric_desktop/measure.py RunMeter; test: sidecar/tests/test_kernel_process.py (Passed at b19b7456 in the 2026-10-28 23:42 product check); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Scorecard with measured PC and Fabric times)
- **Source:** `sidecar/fabric_desktop/scorecard.py`, `sidecar/fabric_desktop/measure.py`
- **Tests:** `app/tests/ui.test.cjs`, `sidecar/tests/test_kernel_process.py`
- **Docs:** [docs/prove/how-proofs-work.md](../prove/how-proofs-work.md)
- **Known limitations:** Fabric CPU/memory not available. CPU and memory are the kernel process's own, not processes its cells start.
- **Pull requests and issues:** [#895](https://github.com/KratosDataGod/KratosForge/pull/895)
- **Owning workstream:** Prove (FD-119)
- **Backlog:** [PB-050](PRODUCT_BACKLOG.md#pb-050), [PB-094](PRODUCT_BACKLOG.md#pb-094)
- **Recommended next action:** Measure the kernel child process when it is on (FD-119).

### FEAT-PRV-06

**Side by side and the TPC-H benchmark.** Runs a notebook on the PC and in Fabric against the real lakehouse after confirming the tables it overwrites; compares checksums, speed and cost, splits This PC's time into processing and OneLake upload wait, and says plainly when a table is missing. TPC-H data generates on every core and is always deleted afterwards. Cores on this PC (All cores, Match Fabric or a number) holds the PC's run to that many cores, and the result says whether both sides matched.

- **Pillar and category:** Local development; Reliability, Testing, and Performance
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook ribbon > Side by side
- **Evidence:** test: sidecar/tests/test_side_by_side.py::test_side_by_side_runs_only_with_the_tables_it_overwrites_confirmed (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_side_by_side.py::test_benchmark_notebooks_run_end_to_end; test: sidecar/tests/test_side_by_side.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: sidecar/tests/test_side_by_side_cores.py (product check 2026-10-28 11:42 at cdbb967: test file named by the merged PR; CI on main runs it); test: app/tests/browser/sbs-cores.test.cjs (product check 2026-10-28 11:42 at cdbb967: test file named by the merged PR; CI on main runs it); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Side by side on this PC and in Fabric, same answers)
- **Source:** `sidecar/fabric_desktop/side_by_side.py`, `sidecar/fabric_desktop/side_by_side_service.py`, `sidecar/fabric_desktop/benchmark.py`, `app/ui/sidebyside.js`, `sidecar/fabric_desktop/cpu_cap.py`
- **Tests:** `sidecar/tests/test_side_by_side.py`, `sidecar/tests/test_side_by_side_cores.py`, `app/tests/browser/sbs-cores.test.cjs`
- **Docs:** [docs/side-by-side.md](../side-by-side.md)
- **Known limitations:** Writes the real tables twice (confirmed first). Files/ not compared. On a PC with more than 64 logical processors, a capped run is held to cores in one Windows processor group.
- **Pull requests and issues:** [#44](https://github.com/KratosDataGod/KratosForge/pull/44), [#81](https://github.com/KratosDataGod/KratosForge/pull/81), [#114](https://github.com/KratosDataGod/KratosForge/pull/114), [#564](https://github.com/KratosDataGod/KratosForge/pull/564), [#622](https://github.com/KratosDataGod/KratosForge/pull/622), [#625](https://github.com/KratosDataGod/KratosForge/pull/625), [#634](https://github.com/KratosDataGod/KratosForge/pull/634), [#635](https://github.com/KratosDataGod/KratosForge/pull/635), [#673](https://github.com/KratosDataGod/KratosForge/pull/673), [#683](https://github.com/KratosDataGod/KratosForge/pull/683), [#819](https://github.com/KratosDataGod/KratosForge/pull/819), [#822](https://github.com/KratosDataGod/KratosForge/pull/822), [#829](https://github.com/KratosDataGod/KratosForge/pull/829), [#1457](https://github.com/KratosDataGod/KratosForge/pull/1457), [#3728](https://github.com/KratosDataGod/KratosForge/pull/3728), [#4110](https://github.com/KratosDataGod/KratosForge/pull/4110), [#4113](https://github.com/KratosDataGod/KratosForge/pull/4113)
- **Owning workstream:** Prove (FD-112)
- **Backlog:** [PB-076](PRODUCT_BACKLOG.md#pb-076)
- **Recommended next action:** Chris's SF1 local run is 65 s vs 101 s before (1.9x); keep the benchmark and retire correctness checks into Prove (PB-076).

### FEAT-META-01

**Metadata project, layers and entities.** TOML project of 2-10 medallion layers (one lakehouse each) and entities from templates, edited in the app with validation and save gates.

- **Pillar and category:** Local development; Data Engineering and Transformation
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Data mesh > Design
- **Evidence:** test: sidecar/tests/test_meta.py::test_06_no_reads_from_a_later_layer (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_meta.py::test_templates_meet_the_standards; smoke: meta_init created a 3-layer sample project; meta_project returned its layers; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Three-layer project promoted to Test and run in OneLake)
- **Source:** `sidecar/fabric_desktop/meta/project.py`, `sidecar/fabric_desktop/meta/templates.py`, `sidecar/fabric_desktop/meta_service.py`, `app/ui/meta.js`
- **Tests:** `sidecar/tests/test_meta.py`
- **Docs:** [docs/metadata-guide.md](../metadata-guide.md)
- **Known limitations:** Deleting an entity leaves its table.
- **Pull requests and issues:** [#1213](https://github.com/KratosDataGod/KratosForge/pull/1213)
- **Recommended next action:** Keep.

### FEAT-META-02

**Metadata runs on this PC.** Runs entities in dependency order with full, incremental, SCD1 and SCD2 loads; Dev defaults to local Delta in the project's .local folder.

- **Pillar and category:** Local development; Local Development and Execution
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Data mesh > Entities > Run
- **Evidence:** test: sidecar/tests/test_meta.py::test_04_type1_dimension_becomes_type2 (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_large_tables.py::test_an_update_merges_into_the_table_and_rewrites_only_the_files_it_touches; test: sidecar/tests/test_meta_late_rows_deletes.py::test_a_late_row_inside_the_lookback_lands_exactly_once (PB-019: [load] lookback and deletes (soft or hard), MERGE and rewrite paths); smoke: meta_run env=dev ran every sample entity locally with status ok in under a second; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): All six Test entities ran in OneLake (fixed by #3780))
- **Source:** `sidecar/fabric_desktop/meta/engine.py`, `sidecar/fabric_desktop/meta/store.py`
- **Tests:** `sidecar/tests/test_meta.py`, `sidecar/tests/test_large_tables.py`, `sidecar/tests/test_meta_late_rows_deletes.py`
- **Docs:** [docs/metadata-guide.md](../metadata-guide.md)
- **Known limitations:** Watermark filter is strictly > unless [load] lookback is set; rows older than the lookback are still missed. Source deletes ([load] deletes) are found only on incremental runs of a Delta source with keys, by reading every source key; a run that would delete more than [load] max_deletes (20% of live keys by default) or meets an unreadable source key stops instead. Type 2 source repeating a key fails (plan).
- **Pull requests and issues:** [#56](https://github.com/KratosDataGod/KratosForge/pull/56), [#61](https://github.com/KratosDataGod/KratosForge/pull/61), [#1013](https://github.com/KratosDataGod/KratosForge/pull/1013), [#1019](https://github.com/KratosDataGod/KratosForge/pull/1019), [#1023](https://github.com/KratosDataGod/KratosForge/pull/1023), [#1030](https://github.com/KratosDataGod/KratosForge/pull/1030)
- **Backlog:** [PB-019](PRODUCT_BACKLOG.md#pb-019)
- **Recommended next action:** Keep; add late-arriving rows and source deletes (FD-117).

### FEAT-META-03

**Checks, quarantine and replay.** not_null, unique, exists_in, accepted_values, range, expr and Python checks; stop, quarantine or warn; fix and replay quarantined rows.

- **Pillar and category:** Local development; Data Governance and Quality
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Entity page > Quarantine
- **Evidence:** test: sidecar/tests/test_dataops.py::test_fix_and_replay_a_quarantined_row (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_meta.py::test_03b_a_stop_check_writes_nothing; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): A quarantined row replayed and merged on Test); report: verify-ga-writes run 6f4668d992 on kf_tenant_test (automated steps passed live on dd9770e5b; by-hand check open (Critic 12-29))
- **Source:** `sidecar/fabric_desktop/meta/engine.py`, `sidecar/fabric_desktop/dataops_service.py`, `app/ui/dataops.js`
- **Tests:** `sidecar/tests/test_dataops.py`, `sidecar/tests/test_meta.py`
- **Docs:** [docs/metadata-guide.md](../metadata-guide.md)
- **Known limitations:** exists_in with a missing reference table marks every row bad.
- **Pull requests and issues:** [#661](https://github.com/KratosDataGod/KratosForge/pull/661), [#1211](https://github.com/KratosDataGod/KratosForge/pull/1211), [#1302](https://github.com/KratosDataGod/KratosForge/pull/1302), [#1304](https://github.com/KratosDataGod/KratosForge/pull/1304), [#1444](https://github.com/KratosDataGod/KratosForge/pull/1444)
- **Recommended next action:** QA-002: replay open and compute change now check the save first (#661).

### FEAT-META-04

**Custom code: hooks, steps and Python checks.** after_clean and before_write hooks, custom steps and Python checks that read only declared tables and can't write.

- **Pillar and category:** Local development; Data Engineering and Transformation
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Entity TOML
- **Evidence:** test: sidecar/tests/test_meta.py::test_05b_hook_guardrails (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_meta.py::test_05d_custom_step_output_is_still_checked; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Hook with owner and test; a hook column missing from the contract refused by name (#3790))
- **Source:** `sidecar/fabric_desktop/meta/engine.py`, `sidecar/fabric_desktop/meta/project.py`
- **Tests:** `sidecar/tests/test_meta.py`
- **Docs:** [docs/metadata-guide.md](../metadata-guide.md)
- **Recommended next action:** Keep.

### FEAT-META-05

**Surrogate keys.** One key table per business key in LH_Keys, merged with retry; one business key never gets two keys.

- **Pillar and category:** Enterprise services; Enterprise Shared Services
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Data mesh > Surrogate keys
- **Evidence:** test: sidecar/tests/test_keys.py::test_runs_at_once_never_give_two_business_keys_one_key (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_keys.py::test_merge_keys_never_gives_a_business_key_two_keys; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Surrogate key lookup on Test)
- **Source:** `sidecar/fabric_desktop/meta/keys.py`, `sidecar/fabric_desktop/meta_service.py`, `app/ui/meta.js`
- **Tests:** `sidecar/tests/test_keys.py`
- **Docs:** [docs/metadata-guide.md](../metadata-guide.md)
- **Known limitations:** Local and lakehouse key runs read only the batch's key rows (PB-068, #847); the platform key service is unchanged.
- **Pull requests and issues:** [#23](https://github.com/KratosDataGod/KratosForge/pull/23), [#52](https://github.com/KratosDataGod/KratosForge/pull/52), [#866](https://github.com/KratosDataGod/KratosForge/pull/866), [#976](https://github.com/KratosDataGod/KratosForge/pull/976), [#1043](https://github.com/KratosDataGod/KratosForge/pull/1043)
- **Owning workstream:** Staged roadmap (FD-115)
- **Backlog:** [PB-068](PRODUCT_BACKLOG.md#pb-068)
- **Recommended next action:** Merge the batch-limited key reads (PB-068, #847).

### FEAT-META-06

**Large tables: preflight, batches, merge writes and file manifest.** Memory estimate from the Delta log stops runs that won't fit; batch_by streams a full load into one commit; MERGE writes rewrite only touched files; landing files are read once.

- **Pillar and category:** Local development; Reliability, Testing, and Performance
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Automatic in runs; batch_by in entity TOML
- **Evidence:** test: sidecar/tests/test_preflight.py::test_a_run_shows_the_estimate_and_stops_when_it_cannot_fit (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_batches.py::test_a_batched_full_load_writes_the_same_rows_in_one_commit; test: sidecar/tests/test_landing_manifest.py::test_a_run_reads_only_files_it_has_not_loaded; smoke: meta_runs step detail showed 'about 5 rows ... 0.1 MB in memory' estimates; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Preflight on Test with the memory guard)
- **Source:** `sidecar/fabric_desktop/meta/preflight.py`, `sidecar/fabric_desktop/meta/batches.py`, `sidecar/fabric_desktop/meta/engine.py`
- **Tests:** `sidecar/tests/test_preflight.py`, `sidecar/tests/test_batches.py`, `sidecar/tests/test_landing_manifest.py`
- **Docs:** [docs/metadata-guide.md](../metadata-guide.md), [docs/scale-and-operations-plan.md](../scale-and-operations-plan.md)
- **Known limitations:** meta_preflight has no UI caller. Only Delta sources are estimated. No physical partitioning. Batching excludes SCD modes.
- **Pull requests and issues:** [#56](https://github.com/KratosDataGod/KratosForge/pull/56), [#69](https://github.com/KratosDataGod/KratosForge/pull/69), [#70](https://github.com/KratosDataGod/KratosForge/pull/70), [#87](https://github.com/KratosDataGod/KratosForge/pull/87), [#950](https://github.com/KratosDataGod/KratosForge/pull/950), [#980](https://github.com/KratosDataGod/KratosForge/pull/980), [#1006](https://github.com/KratosDataGod/KratosForge/pull/1006), [#2063](https://github.com/KratosDataGod/KratosForge/pull/2063), [#2144](https://github.com/KratosDataGod/KratosForge/pull/2144), [#2145](https://github.com/KratosDataGod/KratosForge/pull/2145), [#2434](https://github.com/KratosDataGod/KratosForge/pull/2434), [#2486](https://github.com/KratosDataGod/KratosForge/pull/2486), [#3497](https://github.com/KratosDataGod/KratosForge/pull/3497), [#3521](https://github.com/KratosDataGod/KratosForge/pull/3521)
- **Owning workstream:** Staged roadmap (FD-114)
- **Backlog:** [PB-067](PRODUCT_BACKLOG.md#pb-067), [PB-090](PRODUCT_BACKLOG.md#pb-090)
- **Recommended next action:** Build the run dialog (mockup first) and vacuum orphan files after a stopped batch (FD-114).

### FEAT-META-07

**Schema drift review and schema evolution.** Detects renamed, new and retyped columns against the contract with evolve, ignore_new or strict per layer, and settles them through the save gate. Runs add new columns in place, rewrite the table to widen a type, refuse a narrowing or a change of kind unless [contract] overwrite_schema = true, and record each schema change in meta.schema_history with its Delta version and schema version.

- **Pillar and category:** Local development; Data Governance and Quality
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Entity page > Drift
- **Evidence:** test: sidecar/tests/test_dataops.py::test_drift_review_shows_renamed_new_and_retyped_columns_and_settles_them (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_schema_evolution.py (PB-031: added columns in place, widening rewrite inside the Fabric-safe profile, narrowing refused without overwrite_schema, versioned schema history; on this PC only); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Drift check on Test)
- **Source:** `sidecar/fabric_desktop/meta/drift.py`, `sidecar/fabric_desktop/meta/engine.py`, `sidecar/fabric_desktop/dataops_service.py`, `app/ui/dataops.js`
- **Tests:** `sidecar/tests/test_dataops.py`, `sidecar/tests/test_schema_evolution.py`
- **Docs:** [docs/metadata-guide.md](../metadata-guide.md)
- **Known limitations:** landing and link sources not checked (inference). widening a type still rewrites the table: the installed delta-rs (1.6.6) can't write Delta type widening, and Fabric reader support for it is unproven. not run against OneLake or read by Fabric's SQL analytics endpoint, Direct Lake or Spark.
- **Pull requests and issues:** [#1008](https://github.com/KratosDataGod/KratosForge/pull/1008), [#1010](https://github.com/KratosDataGod/KratosForge/pull/1010), [#1014](https://github.com/KratosDataGod/KratosForge/pull/1014), [#1015](https://github.com/KratosDataGod/KratosForge/pull/1015), [#1017](https://github.com/KratosDataGod/KratosForge/pull/1017)
- **Backlog:** [PB-031](PRODUCT_BACKLOG.md#pb-031)
- **Recommended next action:** Cover landing and link sources (inference: not read); widen in place once delta-rs writes typeWidening and Fabric readers are proven on such a table.

### FEAT-META-08

**Compare, meaningful diffs and promote impact.** Compare a table between environments or versions; TOML and notebook diffs by meaning; promote impact lists changed entities.

- **Pillar and category:** Local development; Fabric Integration and Deployment
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Entity > Compare, Deploy > promote impact
- **Evidence:** test: sidecar/tests/test_dataops.py::test_compare_dev_with_test_shows_what_a_logic_change_does (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_meaningful_diffs.py::test_comments_order_and_spacing_are_not_changes; test: sidecar/tests/test_dataops.py (Passed at b19b7456 in the 2026-10-28 23:42 product check); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Compare Dev and Test, promote impact)
- **Source:** `sidecar/fabric_desktop/meta/compare.py`, `sidecar/fabric_desktop/meta/diff.py`, `sidecar/fabric_desktop/dataops_service.py`, `app/ui/dataops.js`
- **Tests:** `sidecar/tests/test_dataops.py`, `sidecar/tests/test_meaningful_diffs.py`
- **Docs:** [docs/metadata-guide.md](../metadata-guide.md)
- **Known limitations:** meta_diff against Git head has no UI caller. Above 5,000,000 rows a compare is counts, totals and a row checksum, so it says that tables differ, not which rows.
- **Pull requests and issues:** [#75](https://github.com/KratosDataGod/KratosForge/pull/75), [#897](https://github.com/KratosDataGod/KratosForge/pull/897)
- **Backlog:** [PB-069](PRODUCT_BACKLOG.md#pb-069)
- **Recommended next action:** Batch the compare for large tables.

### FEAT-META-09

**Promote Dev to Test to Prod.** Gated promote of configuration: every entity ran and passed on current logic, tests pass, keys workspace set; creates lakehouses, syncs keys, publishes VL_Sources and products.

- **Pillar and category:** Enterprise services; Fabric Integration and Deployment
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Data mesh > Deploy > Environments
- **Evidence:** test: sidecar/tests/test_meta.py::test_08_promote_dev_to_test_to_prod (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_meta.py::test_08b_a_failed_run_blocks_promote; smoke: meta_promote_check dev->test returned a plain error (no Keys workspace) and a Git note; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Promote Dev to Test with the typed confirm; promote_check clean (#3773)); report: verify-ga-writes run bc3a35abe9 on kf_tenant_test (automated steps passed live on dd9770e5b; by-hand check open (Critic 12-29))
- **Source:** `sidecar/fabric_desktop/meta/promote.py`, `sidecar/fabric_desktop/meta_service.py`, `app/ui/meta.js`
- **Tests:** `sidecar/tests/test_meta.py`
- **Docs:** [docs/metadata-guide.md](../metadata-guide.md)
- **Known limitations:** Copies configuration only, never data. No release-level rollback.
- **Pull requests and issues:** [#688](https://github.com/KratosDataGod/KratosForge/pull/688), [#707](https://github.com/KratosDataGod/KratosForge/pull/707)
- **Owning workstream:** Staged roadmap (FD-121)
- **Backlog:** [PB-042](PRODUCT_BACKLOG.md#pb-042)
- **Recommended next action:** Release rollback (scale plan 5.3) and decision D1 (require a pushed commit for Test/Prod).

### FEAT-META-10

**Release records.** Each promote records environment, version, commit, branch, who, app and engine version in meta.deployments.

- **Pillar and category:** Enterprise services; Fabric Integration and Deployment
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Promote card notes
- **Evidence:** test: sidecar/tests/test_release.py::test_a_promote_from_a_pushed_commit_records_it_and_the_record_checks_out (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_release.py::test_uncommitted_files_are_a_note_unless_the_target_requires_a_commit; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Release record with a verified receipt hash); report: verify-ga-writes run bc3a35abe9 on kf_tenant_test (automated steps passed live on dd9770e5b; by-hand check open (Critic 12-29))
- **Source:** `sidecar/fabric_desktop/meta/release.py`, `sidecar/fabric_desktop/meta_service.py`
- **Tests:** `sidecar/tests/test_release.py`
- **Docs:** [docs/metadata-guide.md](../metadata-guide.md)
- **Known limitations:** No list of releases in the UI. Docs say Preview; no Preview id.
- **Pull requests and issues:** [#73](https://github.com/KratosDataGod/KratosForge/pull/73), [#113](https://github.com/KratosDataGod/KratosForge/pull/113), [#124](https://github.com/KratosDataGod/KratosForge/pull/124)
- **Owning workstream:** Staged roadmap
- **Backlog:** [PB-042](PRODUCT_BACKLOG.md#pb-042)
- **Recommended next action:** Merge PR #113 (release records read Git through the Git layer); add a release list view.

### FEAT-META-11

**Table history and restore.** Lists a table's Delta versions and restores one, moving the watermark back and logging the restore.

- **Pillar and category:** Enterprise services; Reliability, Testing, and Performance
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Entity > History
- **Evidence:** test: sidecar/tests/test_estate.py::test_restore_a_bad_load_and_move_the_watermark_back (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_estate.py::test_versions_vacuumed_away_cannot_be_restored; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Restore of a table version in OneLake); report: verify-ga-writes run 6f4668d992 on kf_tenant_test (automated steps passed live on dd9770e5b; by-hand check open (Critic 12-29))
- **Source:** `sidecar/fabric_desktop/meta/restore.py`, `sidecar/fabric_desktop/estate_service.py`, `app/ui/estate.js`
- **Tests:** `sidecar/tests/test_estate.py`
- **Docs:** [docs/metadata-guide.md](../metadata-guide.md)
- **Known limitations:** Per table; downstream tables not changed.
- **Recommended next action:** Keep; downstream rebuild guidance in the dialog.

### FEAT-META-12

**Table health, optimize and retention.** Small-file and retention advice; Fabric table maintenance (V-Order, VACUUM) for OneLake tables and delta-rs compaction on the PC.

- **Pillar and category:** Enterprise services; Reliability, Testing, and Performance
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Data mesh > Quality > Table health
- **Evidence:** test: sidecar/tests/test_cloud.py::test_health_advises_compaction_and_compact_local_fixes_it (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_estate.py::test_layer_retention_is_saved_checked_and_used_by_maintenance; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Health and Optimize; the app's own maintenance jobs no longer block it (#3786))
- **Source:** `sidecar/fabric_desktop/maintenance.py`, `sidecar/fabric_desktop/cloud_service.py`, `app/ui/meta.js`
- **Tests:** `sidecar/tests/test_cloud.py`, `sidecar/tests/test_estate.py`
- **Docs:** [docs/metadata-guide.md](../metadata-guide.md)
- **Known limitations:** Local compaction has no V-Order.
- **Recommended next action:** Keep.

### FEAT-META-13

**Direct Lake semantic model.** Builds a Direct Lake semantic model over a layer's tables, with measures, relationships and catalog descriptions written into the TMDL. The Semantic model tab adds Direct Lake fallback risk (a verdict for the model, a forecast from the Delta log, the smallest capacity that fits, blank rows from facts with no match) and a data dictionary to export, edit and import descriptions.

- **Pillar and category:** Enterprise services; Fabric Integration and Deployment
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Data mesh > Deploy > Semantic model
- **Evidence:** test: sidecar/tests/test_cloud.py::test_save_semantic_model_updates_an_existing_one (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_cloud.py::test_onelake_run_queues_maintenance_and_builds_the_model; test: sidecar/tests/test_model_directlake.py (product check 2026-10-26 23:42 at 73c4ae4: test file named by the merged PR; CI on main runs it); test: sidecar/tests/test_model_dictionary.py (product check 2026-10-26 23:42 at 73c4ae4: test file named by the merged PR; CI on main runs it); test: app/tests/browser/directlake-card.test.cjs (product check 2026-10-26 23:42 at 73c4ae4: test file named by the merged PR; CI on main runs it); test: app/tests/browser/dictionary-card.test.cjs (product check 2026-10-26 23:42 at 73c4ae4: test file named by the merged PR; CI on main runs it); test: sidecar/tests/test_model_date_table.py (product check 2026-10-27 at 6159e50: test file named by the merged PR; CI on main runs it); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Direct Lake model built on Gold)
- **Source:** `sidecar/fabric_desktop/semantic.py`, `sidecar/fabric_desktop/cloud_service.py`, `app/ui/meta.js`
- **Tests:** `sidecar/tests/test_cloud.py`, `sidecar/tests/test_model_directlake.py`, `sidecar/tests/test_model_dictionary.py`, `app/tests/browser/directlake-card.test.cjs`, `app/tests/browser/dictionary-card.test.cjs`, `sidecar/tests/test_model_date_table.py`
- **Docs:** [docs/metadata-guide.md](../metadata-guide.md), [docs/direct-lake-check.md](../direct-lake-check.md), [docs/data-dictionary.md](../data-dictionary.md)
- **Known limitations:** Refused for Dev on the PC. Only facts get a row-count measure. Arrays and structs skipped.
- **Pull requests and issues:** [#725](https://github.com/KratosDataGod/KratosForge/pull/725), [#726](https://github.com/KratosDataGod/KratosForge/pull/726), [#748](https://github.com/KratosDataGod/KratosForge/pull/748), [#788](https://github.com/KratosDataGod/KratosForge/pull/788), [#1755](https://github.com/KratosDataGod/KratosForge/pull/1755), [#3343](https://github.com/KratosDataGod/KratosForge/pull/3343), [#3495](https://github.com/KratosDataGod/KratosForge/pull/3495), [#3969](https://github.com/KratosDataGod/KratosForge/pull/3969)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): the Direct Lake model in the tenant smoke test (PB-002).

### FEAT-META-14

**Environments: Tables in and Runs on.** Each environment has its own workspace, keeps tables on the PC or in OneLake, and runs on this PC or in Fabric through the runner notebook.

- **Pillar and category:** Enterprise services; Local Development and Execution
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Data mesh > Deploy > Environments
- **Evidence:** test: sidecar/tests/test_fabric_compute.py::test_run_in_fabric_uploads_once_starts_the_runner_and_reads_results (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_fabric_compute.py::test_bundle_has_the_engine_and_the_project_but_no_local_data; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Test set to OneLake and run from this PC)
- **Source:** `sidecar/fabric_desktop/meta_service.py`, `sidecar/fabric_desktop/cloud_service.py`, `sidecar/fabric_desktop/fabric_compute.py`, `app/ui/meta.js`
- **Tests:** `sidecar/tests/test_fabric_compute.py`
- **Docs:** [docs/metadata-guide.md](../metadata-guide.md)
- **Known limitations:** Runs on Fabric is Preview. Bundle re-uploaded whole. Runner pip-installs deltalake/polars in Fabric when older.
- **Pull requests and issues:** [#25](https://github.com/KratosDataGod/KratosForge/pull/25), [#32](https://github.com/KratosDataGod/KratosForge/pull/32)
- **Backlog:** [PB-002](PRODUCT_BACKLOG.md#pb-002), [PB-017](PRODUCT_BACKLOG.md#pb-017)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): the runner notebook on a tenant (PB-002).

### FEAT-META-15

**Variable library and source systems.** Source systems with per-environment connection fields (no secrets) published as the VL_Sources variable library.

- **Pillar and category:** Enterprise services; Enterprise Shared Services
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Data mesh > Source systems
- **Evidence:** test: sidecar/tests/test_estate.py::test_variable_library_definition_has_a_value_set_per_environment (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_estate.py::test_publish_variable_library_and_read_it_in_a_notebook; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Variable library updated by promote)
- **Source:** `sidecar/fabric_desktop/meta/varlib.py`, `sidecar/fabric_desktop/estate_service.py`, `sidecar/fabric_desktop/meta/keys.py`
- **Tests:** `sidecar/tests/test_estate.py`
- **Docs:** [docs/metadata-guide.md](../metadata-guide.md)
- **Known limitations:** Promote publishes VL_Sources best-effort.
- **Recommended next action:** Keep.

### FEAT-META-16

**Profiling and rule suggestions.** Profiles a table locally and suggests clean and check blocks that the engine runs.

- **Pillar and category:** Local development; Data Governance and Quality
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Entity > Profile
- **Evidence:** test: sidecar/tests/test_cloud.py::test_profile_suggests_rules_the_engine_runs (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_cloud.py::test_profile_preview_and_add_rules_round_trip; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Profile on Test found untrimmed values; trim rule previewed)
- **Source:** `sidecar/fabric_desktop/profiling.py`, `sidecar/fabric_desktop/cloud_service.py`
- **Tests:** `sidecar/tests/test_cloud.py`
- **Docs:** [docs/metadata-guide.md](../metadata-guide.md)
- **Known limitations:** Reads every row locally.
- **Recommended next action:** Keep.

### FEAT-META-17

**Column lineage.** Where each column comes from (declared, inferred or opaque) upstream and downstream.

- **Pillar and category:** Enterprise services; Data Governance and Quality
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Entity page > Lineage > Columns
- **Evidence:** test: sidecar/tests/test_lineage.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_lineage.py::test_every_column_says_where_it_comes_from (sidecar suite passed in this assessment (656 passed, 2 skipped)); code: sidecar/fabric_desktop/meta_service.py meta_lineage has no caller in app/ui; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Column lineage, hook columns opaque)
- **Source:** `sidecar/fabric_desktop/meta/lineage.py`, `app/ui/dataops.js`
- **Tests:** `sidecar/tests/test_lineage.py`
- **Docs:** [docs/metadata-guide.md](../metadata-guide.md)
- **Known limitations:** Python-added columns are opaque.
- **Pull requests and issues:** [#76](https://github.com/KratosDataGod/KratosForge/pull/76), [#124](https://github.com/KratosDataGod/KratosForge/pull/124), [#2949](https://github.com/KratosDataGod/KratosForge/pull/2949), [#3156](https://github.com/KratosDataGod/KratosForge/pull/3156), [#3221](https://github.com/KratosDataGod/KratosForge/pull/3221), [#3402](https://github.com/KratosDataGod/KratosForge/pull/3402), [#3591](https://github.com/KratosDataGod/KratosForge/pull/3591), [#3917](https://github.com/KratosDataGod/KratosForge/pull/3917), [#3941](https://github.com/KratosDataGod/KratosForge/pull/3941), [#4026](https://github.com/KratosDataGod/KratosForge/pull/4026), [#4028](https://github.com/KratosDataGod/KratosForge/pull/4028), [#4029](https://github.com/KratosDataGod/KratosForge/pull/4029), [#4071](https://github.com/KratosDataGod/KratosForge/pull/4071), [#4072](https://github.com/KratosDataGod/KratosForge/pull/4072), [#4088](https://github.com/KratosDataGod/KratosForge/pull/4088)
- **Owning workstream:** Staged roadmap (FD-128)
- **Backlog:** [PB-081](PRODUCT_BACKLOG.md#pb-081)
- **Recommended next action:** Implementation review of PR #124.

### FEAT-META-18

**Estate X-ray and adopt.** Scans lakehouses for small files, unidentified and stale tables, vacuum and access findings; optimize, vacuum with preview, adopt existing tables as entities.

- **Pillar and category:** Enterprise services; Enterprise Administration and FinOps
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Home > Estate X-ray
- **Evidence:** test: sidecar/tests/test_xray.py::test_scan_finds_what_needs_attention (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_xray.py::test_vacuum_preview_counts_what_it_would_delete; test: sidecar/tests/test_xray.py::test_adopt_writes_entities_and_skips_what_exists; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Read-only scan of every visible workspace; nothing changed); report: verify-ga-writes run 6f4668d992 on kf_tenant_test (automated steps passed live on dd9770e5b; by-hand check open (Critic 12-29); dry run only; vacuum job not run)
- **Source:** `sidecar/fabric_desktop/xray.py`, `sidecar/fabric_desktop/xray_service.py`, `app/ui/xray.js`
- **Tests:** `sidecar/tests/test_xray.py`
- **Docs:** [docs/xray-fixes.md](../xray-fixes.md)
- **Known limitations:** Stops at 500 tables. Paused capacities skipped.
- **Pull requests and issues:** [#41](https://github.com/KratosDataGod/KratosForge/pull/41), [#678](https://github.com/KratosDataGod/KratosForge/pull/678), [#799](https://github.com/KratosDataGod/KratosForge/pull/799), [#1452](https://github.com/KratosDataGod/KratosForge/pull/1452), [#1454](https://github.com/KratosDataGod/KratosForge/pull/1454)
- **Recommended next action:** Keep.

### FEAT-GOV-01

**Freshness promises and Teams alerts.** Per-entity freshness promise with late alerts sent once to a Teams webhook.

- **Pillar and category:** Enterprise services; Data Governance and Quality
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Entity > Freshness, Home
- **Evidence:** test: sidecar/tests/test_dataops.py::test_late_tables_are_posted_to_teams_once (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_dataops.py::test_freshness_within_hours; test: sidecar/tests/test_sealed_settings.py (Passed at b19b7456 in the 2026-10-28 23:42 product check); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Freshness promise on Test shown fresh with its due time)
- **Source:** `sidecar/fabric_desktop/meta/freshness.py`, `sidecar/fabric_desktop/dataops_service.py`, `app/ui/dataops.js`
- **Tests:** `sidecar/tests/test_dataops.py`, `sidecar/tests/test_sealed_settings.py`
- **Docs:** [docs/metadata-guide.md](../metadata-guide.md)
- **Known limitations:** Checked only while the app is open (agent covers unattended). May post twice alongside incidents.
- **Pull requests and issues:** [#957](https://github.com/KratosDataGod/KratosForge/pull/957), [#1231](https://github.com/KratosDataGod/KratosForge/pull/1231), [#1553](https://github.com/KratosDataGod/KratosForge/pull/1553), [#1737](https://github.com/KratosDataGod/KratosForge/pull/1737), [#1744](https://github.com/KratosDataGod/KratosForge/pull/1744), [#1800](https://github.com/KratosDataGod/KratosForge/pull/1800), [#2912](https://github.com/KratosDataGod/KratosForge/pull/2912), [#2919](https://github.com/KratosDataGod/KratosForge/pull/2919), [#2968](https://github.com/KratosDataGod/KratosForge/pull/2968)
- **Backlog:** [PB-084](PRODUCT_BACKLOG.md#pb-084)
- **Recommended next action:** Merge with incidents so a late table posts once (agent.md notes duplicates).

### FEAT-GOV-02

**Project tests gate promote.** pytest-style project tests discovered, run and required to pass before promote.

- **Pillar and category:** Enterprise services; Data Governance and Quality
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Data mesh > Quality > Tests
- **Evidence:** test: sidecar/tests/test_estate.py::test_failing_project_test_blocks_promote (sidecar suite passed in this assessment (656 passed, 2 skipped)); smoke: meta_promote_check reported 1 test passed in the sample project; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Project tests ran in promote_check)
- **Source:** `sidecar/fabric_desktop/meta/testing.py`, `sidecar/fabric_desktop/estate_service.py`, `app/ui/estate.js`
- **Tests:** `sidecar/tests/test_estate.py`
- **Docs:** [docs/metadata-guide.md](../metadata-guide.md)
- **Known limitations:** Only the tmp_path fixture.
- **Owning workstream:** Git-native (FD-113)
- **Recommended next action:** Fold into the Git program's validation framework (FD-113).

### FEAT-GOV-03

**Governance exceptions.** exceptions.toml with reason, approver and expiry that lets a gate pass until it expires, shown on Data mesh > Quality > Exceptions and warned about before they end. Policy exceptions are requested on Data mesh > Requests and approved by a platform admin; Check now marks the findings they cover as excepted, they warn the requester and the project 14 days before they end, and a platform admin can end one early with a reason (ended ones stay listed with Include ended).

- **Pillar and category:** Enterprise services; Data Governance and Quality
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Data mesh > Quality > Exceptions, Data mesh > Requests, Platform > Govern > Governance
- **Evidence:** test: sidecar/tests/test_meta.py::test_05e_exceptions_expire (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_meta.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: sidecar/tests/test_requests_core_four.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: app/tests/browser/policy-exceptions.test.cjs (product check 2026-10-28 11:42 at cdbb967: test file named by the merged PR; CI on main runs it); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Policy exception asked, approved, active and ended (flow 15))
- **Source:** `sidecar/fabric_desktop/meta/project.py`, `sidecar/fabric_desktop/central/policy.py`, `sidecar/fabric_desktop/central/governance_service.py`
- **Tests:** `sidecar/tests/test_meta.py`, `sidecar/tests/test_requests_core_four.py`, `app/tests/browser/policy-exceptions.test.cjs`
- **Docs:** [docs/metadata-guide.md](../metadata-guide.md), [docs/governance.md](../governance.md), [docs/governance-guide.md](../governance-guide.md)
- **Known limitations:** Adding an exception to exceptions.toml records no request, approval or audit entry, and its approver is free text (PB-059 review finding 1, waiting on the FD-129 owner). FD-129 narrowed to policy exceptions (Chris, 2026-10-28): exceptions.toml stays outside the request flow.
- **Pull requests and issues:** [#603](https://github.com/KratosDataGod/KratosForge/pull/603), [#605](https://github.com/KratosDataGod/KratosForge/pull/605), [#838](https://github.com/KratosDataGod/KratosForge/pull/838)
- **Owning workstream:** Enterprise governance foundation (FD-129)
- **Backlog:** [PB-059](PRODUCT_BACKLOG.md#pb-059)
- **Recommended next action:** Product owner decides whether exceptions.toml joins the request flow or FD-129 is narrowed to policy exceptions (PB-059 review finding 1).

### FEAT-GOV-04

**Who can promote and separation of duties.** Checks Fabric roles in every target workspace and that the person who promoted to Test doesn't promote to Prod.

- **Pillar and category:** Enterprise services; Security and Enterprise Readiness
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Promote card
- **Evidence:** test: sidecar/tests/test_duties.py::test_the_person_who_promoted_to_test_cant_promote_to_prod (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_duties.py::test_promote_checks_roles_in_every_target_workspace; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Separation of duties refused the same person promoting to Prod in a second test workspace)
- **Source:** `sidecar/fabric_desktop/duties.py`, `sidecar/fabric_desktop/meta_service.py`
- **Tests:** `sidecar/tests/test_duties.py`
- **Docs:** [docs/metadata-guide.md](../metadata-guide.md)
- **Known limitations:** Not a security boundary. Group roles become notes. separate_promoter treats a matching Entra object id or PC login name as the same person (HD-030); it can be switched off in environments.toml.
- **Pull requests and issues:** [#93](https://github.com/KratosDataGod/KratosForge/pull/93), [#721](https://github.com/KratosDataGod/KratosForge/pull/721)
- **Owning workstream:** Enterprise readiness (FD-130)
- **Backlog:** [PB-065](PRODUCT_BACKLOG.md#pb-065)
- **Recommended next action:** The HD-030 switch still lives in each project's environments.toml, where a project can turn it off (#744 moves it to the organization's policy); test the same Entra user promoting from two PCs.

### FEAT-GOV-05

**Enterprise governance policy registry and offline validation.** Central versioned policies (naming, schema, quality, classification, ownership, contracts, deployment readiness) inherited enterprise to entity and validated offline.

- **Pillar and category:** Enterprise services; Data Governance and Quality
- **Status:** Partially Implemented. **Verification:** Partially Verified.
- **Where people reach it:** None
- **Evidence:** doc: Enterprise governance foundation thread (GOV-001..005), 2026-10-17; test: sidecar/tests/test_governance.py (passed in the 2026-10-17 refresh run at 9715e28); code: sidecar/fabric_desktop/central/policy.py; code: sidecar/fabric_desktop/central/governance_service.py; test: sidecar/tests/test_policy_package.py (GOV-002: policy package, tamper check, offline Check now, CLI exit codes and no platform, Fabric or OneLake call (PB-057)); code: sidecar/fabric_desktop/central/policy_package.py; test: sidecar/tests/test_policy_promote_gate.py (GOV-003: a Block finding no exception covers stops promote and names the policy and finding; Warn and Advisory never do; an exception lets it through and is named; Prod fails closed when the policies can't be read, Test warns); test: sidecar/tests/test_policy_package.py (Passed at b19b7456 in the 2026-10-28 23:42 product check); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Governance registry overview)
- **Source:** `sidecar/fabric_desktop/central/policy.py`, `sidecar/fabric_desktop/central/governance_service.py`, `app/ui/governance.js`, `sidecar/fabric_desktop/central/policy_package.py`, `sidecar/fabric_desktop/central/checks_service.py`, `sidecar/fabric_desktop/cli.py`, `sidecar/fabric_desktop/meta_service.py`
- **Tests:** `sidecar/tests/test_governance.py`, `sidecar/tests/test_policy_package.py`, `sidecar/tests/test_policy_promote_gate.py`
- **Docs:** [docs/governance.md](../governance.md), [docs/governance-guide.md](../governance-guide.md)
- **Known limitations:** GOV-001 registry, GOV-002 offline validation and GOV-003 Block at promote are built: a Block finding no exception covers stops promote, and HD-031's "not enforced yet" label is removed. Deploy isn't gated by policies. Policy packages are hash-checked, not signed: signing needs a key, and there are no app registrations; a CI gate pins the package SHA-256 (--expect-sha256) in a protected variable. An offline package keeps the assignments, exceptions and domain chain from when it was taken. An offline check doesn't read catalog text, product terms, endorsement or run logs, so those rules say unknown; there is no screen to take or pick a package (Check now refreshes it, the CLI takes and uses it). A Prod promote stops whenever the policies can't be read (no platform and no valid package, or a platform error), since it can't tell which are assigned; Test and Dev only warn. A rule that says unknown, and a checker that runs in Fabric, don't stop a promote. It holds for promotes through KratosForge, not for writes in the Fabric portal.
- **Pull requests and issues:** [#119](https://github.com/KratosDataGod/KratosForge/pull/119), [#844](https://github.com/KratosDataGod/KratosForge/pull/844), [#882](https://github.com/KratosDataGod/KratosForge/pull/882)
- **Owning workstream:** Enterprise governance foundation
- **Backlog:** [PB-056](PRODUCT_BACKLOG.md#pb-056), [PB-057](PRODUCT_BACKLOG.md#pb-057)
- **Recommended next action:** Block deploy on a Block policy too (promote is gated by GOV-003), and the governance stories that follow it

### FEAT-GOV-06

**Sensitive data classification.** Classify columns and carry labels into products.

- **Pillar and category:** Enterprise services; Data Governance and Quality
- **Status:** Missing. **Verification:** Unverified.
- **Where people reach it:** None
- **Evidence:** absent: udf.py set_classification exists with no caller in the repo
- **Source:** `sidecar/fabric_desktop/central/udf.py`
- **Pull requests and issues:** [#3777](https://github.com/KratosDataGod/KratosForge/pull/3777), [#3778](https://github.com/KratosDataGod/KratosForge/pull/3778)
- **Owning workstream:** Enterprise governance foundation
- **Backlog:** [PB-060](PRODUCT_BACKLOG.md#pb-060)
- **Recommended next action:** Owned by the governance foundation thread; complement Fabric's sensitivity labels, don't duplicate them.

### FEAT-GOV-07

**Reliability objectives.** Per-entity success-rate objectives evaluated into incidents.

- **Pillar and category:** Enterprise services; Data Governance and Quality
- **Status:** Implemented but Not Exposed. **Verification:** Partially Verified.
- **Where people reach it:** None (agent incidents only)
- **Evidence:** test: sidecar/tests/test_incidents.py::test_success_rate_against_the_objective (sidecar suite passed in this assessment (656 passed, 2 skipped)); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Objective set on an entity; after one forced failure an incident said it was below its objective (5 of 6 runs); resolved)
- **Source:** `sidecar/fabric_desktop/meta/objectives.py`, `sidecar/fabric_desktop/workloads/evaluate.py`
- **Tests:** `sidecar/tests/test_incidents.py`
- **Docs:** [docs/metadata-guide.md](../metadata-guide.md)
- **Pull requests and issues:** [#1176](https://github.com/KratosDataGod/KratosForge/pull/1176), [#1232](https://github.com/KratosDataGod/KratosForge/pull/1232)
- **Owning workstream:** Workloads
- **Backlog:** [PB-047](PRODUCT_BACKLOG.md#pb-047)
- **Recommended next action:** Show in the workload page with incidents (PB-047).

### FEAT-MESH-01

**Central platform.** Per-environment Platform workspace with LH_Meta, LH_Landing, SQL_Platform (Fabric SQL database) and a User Data Functions app; admins, requests, grants and audit.

- **Pillar and category:** Enterprise services; Enterprise Shared Services
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Platform
- **Evidence:** test: sidecar/tests/test_platform.py::test_only_platform_admins_create_domains_key_tables_and_sources (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_platform.py::test_requests_for_key_tables_sources_and_access; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Platform built from empty, repaired, joined and deleted (flows 11, 12, 18))
- **Source:** `sidecar/fabric_desktop/central/core.py`, `sidecar/fabric_desktop/central/service.py`, `sidecar/fabric_desktop/central/setup.py`, `sidecar/fabric_desktop/central/udf.py`, `app/ui/platform.js`
- **Tests:** `sidecar/tests/test_platform.py`
- **Docs:** [docs/platform.md](../platform.md)
- **Known limitations:** T-SQL tested on SQLite only. Whether UDF context exposes executing_user is unverified. setup()/join() have no tests. No screen lists the source registry (PB-054's other half).
- **Pull requests and issues:** [#48](https://github.com/KratosDataGod/KratosForge/pull/48), [#50](https://github.com/KratosDataGod/KratosForge/pull/50), [#694](https://github.com/KratosDataGod/KratosForge/pull/694), [#705](https://github.com/KratosDataGod/KratosForge/pull/705), [#765](https://github.com/KratosDataGod/KratosForge/pull/765), [#806](https://github.com/KratosDataGod/KratosForge/pull/806), [#992](https://github.com/KratosDataGod/KratosForge/pull/992), [#1033](https://github.com/KratosDataGod/KratosForge/pull/1033), [#1036](https://github.com/KratosDataGod/KratosForge/pull/1036), [#1038](https://github.com/KratosDataGod/KratosForge/pull/1038), [#1041](https://github.com/KratosDataGod/KratosForge/pull/1041), [#1045](https://github.com/KratosDataGod/KratosForge/pull/1045), [#1062](https://github.com/KratosDataGod/KratosForge/pull/1062), [#1072](https://github.com/KratosDataGod/KratosForge/pull/1072), [#1074](https://github.com/KratosDataGod/KratosForge/pull/1074), [#1081](https://github.com/KratosDataGod/KratosForge/pull/1081), [#1100](https://github.com/KratosDataGod/KratosForge/pull/1100), [#1112](https://github.com/KratosDataGod/KratosForge/pull/1112), [#1166](https://github.com/KratosDataGod/KratosForge/pull/1166), [#1200](https://github.com/KratosDataGod/KratosForge/pull/1200), [#1223](https://github.com/KratosDataGod/KratosForge/pull/1223), [#1239](https://github.com/KratosDataGod/KratosForge/pull/1239), [#1243](https://github.com/KratosDataGod/KratosForge/pull/1243), [#1244](https://github.com/KratosDataGod/KratosForge/pull/1244), [#1255](https://github.com/KratosDataGod/KratosForge/pull/1255), [#1259](https://github.com/KratosDataGod/KratosForge/pull/1259), [#1354](https://github.com/KratosDataGod/KratosForge/pull/1354), [#1418](https://github.com/KratosDataGod/KratosForge/pull/1418), [#1567](https://github.com/KratosDataGod/KratosForge/pull/1567), [#1716](https://github.com/KratosDataGod/KratosForge/pull/1716), [#1754](https://github.com/KratosDataGod/KratosForge/pull/1754), [#1813](https://github.com/KratosDataGod/KratosForge/pull/1813), [#1819](https://github.com/KratosDataGod/KratosForge/pull/1819), [#3109](https://github.com/KratosDataGod/KratosForge/pull/3109), [#3110](https://github.com/KratosDataGod/KratosForge/pull/3110), [#3121](https://github.com/KratosDataGod/KratosForge/pull/3121), [#3131](https://github.com/KratosDataGod/KratosForge/pull/3131), [#3137](https://github.com/KratosDataGod/KratosForge/pull/3137), [#3146](https://github.com/KratosDataGod/KratosForge/pull/3146), [#3169](https://github.com/KratosDataGod/KratosForge/pull/3169), [#3214](https://github.com/KratosDataGod/KratosForge/pull/3214), [#3424](https://github.com/KratosDataGod/KratosForge/pull/3424), [#3662](https://github.com/KratosDataGod/KratosForge/pull/3662), [#3695](https://github.com/KratosDataGod/KratosForge/pull/3695), [#3784](https://github.com/KratosDataGod/KratosForge/pull/3784), [#3811](https://github.com/KratosDataGod/KratosForge/pull/3811)
- **Backlog:** [PB-052](PRODUCT_BACKLOG.md#pb-052), [PB-054](PRODUCT_BACKLOG.md#pb-054)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): setup, the UDF executing_user and T-SQL on a tenant (platform.md lists these unverified).

### FEAT-MESH-02

**Central business keys.** Keys issued in batches by SQL database UDFs, either per environment (SQL_Platform) or one keys database shared by Dev, Test and Prod (SQL_Keys in a Keys workspace), with numbers kept when moved.

- **Pillar and category:** Enterprise services; Enterprise Shared Services
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Settings > Platform > Keys (Create, Join existing, Move keys in); Data mesh > Surrogate keys > Move keys; Platform > Business keys
- **Evidence:** test: sidecar/tests/test_platform.py::test_keys_are_issued_in_batches (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_platform.py::test_keys_move_to_the_platform_with_their_numbers; test: sidecar/tests/test_shared_keys.py (PR #293) (18 passed when run on 2026-10-26 against main bb084c6b; SQLite stand-in, no tenant); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Keys issued and looked up; 4 parallel issues of 200 keys got the same keys (flow 14, fixed for 721121c))
- **Source:** `sidecar/fabric_desktop/central/core.py`, `sidecar/fabric_desktop/central/client.py`, `sidecar/fabric_desktop/central/migrate.py`, `sidecar/fabric_desktop/central/keys_home.py`
- **Tests:** `sidecar/tests/test_platform.py`, `sidecar/tests/test_shared_keys.py`
- **Docs:** [docs/platform.md](../platform.md)
- **Known limitations:** Moving back to LH_Keys refused once new keys are issued. One keys database for Dev, Test and Prod (Chris's unit testing item 25, chosen 2026-10-20) is built in PR #293: Settings > Platform > Keys creates or joins the Keys workspace (SQL_Keys, UDF_Keys) and Move keys in brings existing keys over. Built and tested against SQLite only; the move on a live tenant has not been done.
- **Pull requests and issues:** [#293](https://github.com/KratosDataGod/KratosForge/pull/293), [#750](https://github.com/KratosDataGod/KratosForge/pull/750), [#751](https://github.com/KratosDataGod/KratosForge/pull/751)
- **Backlog:** [PB-052](PRODUCT_BACKLOG.md#pb-052)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): keys moved into the shared Keys workspace on a tenant (PB-002). azure-setup.md and metadata-guide.md already describe the shared keys database first.

### FEAT-MESH-03

**Landing zone and source registry.** One central landing workspace for Dev, Test and Prod with one lakehouse per zone, optional domain zones and Prod-only secure zones, registered sources and late-file flags.

- **Pillar and category:** Enterprise services; Pipelines and Orchestration
- **Status:** Partially Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Platform > Landing zone
- **Evidence:** test: sidecar/tests/test_platform.py::test_teams_build_bronze_from_the_one_landing_zone (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_landing_zones.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: app/tests/browser/landing-zones.test.cjs (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: sidecar/tests/test_landing_copy_requests.py (product check 2026-10-27 at 6159e50: test file named by the merged PR; CI on main runs it); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Landing zones in a second test workspace; a late source flagged)
- **Source:** `sidecar/fabric_desktop/central/service.py`, `app/ui/platform.js`
- **Tests:** `sidecar/tests/test_platform.py`, `sidecar/tests/test_landing_zones.py`, `app/tests/browser/landing-zones.test.cjs`, `sidecar/tests/test_landing_copy_requests.py`
- **Docs:** [docs/platform.md](../platform.md)
- **Known limitations:** Copy job requests (#794) are approved in the app but the copy job is built in Fabric; no extractors of its own. Not yet set up on a tenant.
- **Pull requests and issues:** [#597](https://github.com/KratosDataGod/KratosForge/pull/597), [#792](https://github.com/KratosDataGod/KratosForge/pull/792), [#794](https://github.com/KratosDataGod/KratosForge/pull/794), [#1213](https://github.com/KratosDataGod/KratosForge/pull/1213), [#1322](https://github.com/KratosDataGod/KratosForge/pull/1322), [#1328](https://github.com/KratosDataGod/KratosForge/pull/1328), [#1335](https://github.com/KratosDataGod/KratosForge/pull/1335), [#1348](https://github.com/KratosDataGod/KratosForge/pull/1348)
- **Owning workstream:** Staged roadmap (FD-116)
- **Backlog:** [PB-030](PRODUCT_BACKLOG.md#pb-030)
- **Recommended next action:** Landing copy job requests (stage 4.1) and platform-repo landing zones merged; try on a tenant.

### FEAT-MESH-04

**Data mesh: domains, products, links, glossary.** Domains imported from and created in Fabric, data products with ports, endorsement badges, last scan and mixed endorsement on the product page, links between teams' products, glossary, About text and a mesh map on Home. Projects have owners and members (Domains > This project), and joining a domain is a request its owners approve.

- **Pillar and category:** Enterprise services; Enterprise Shared Services
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Data mesh: Home, Domains, Products, Requests and Project tabs
- **Evidence:** test: sidecar/tests/test_platform.py::test_an_entity_reads_another_teams_table_through_a_link (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_platform.py::test_mesh_map_lists_domains_projects_products_and_links; test: sidecar/tests/test_domain_in_fabric.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: sidecar/tests/test_trust_badges.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: app/tests/browser/domain-in-fabric.test.cjs (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: app/tests/browser/trust-badges.test.cjs (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: app/tests/browser/follow-product.test.cjs (product check 2026-10-26 23:42 at 73c4ae4: test file named by the merged PR; CI on main runs it); test: app/tests/browser/data-requests.test.cjs (product check 2026-10-26 23:42 at 73c4ae4: test file named by the merged PR; CI on main runs it); test: sidecar/tests/test_versioned_contracts.py (product check 2026-10-27 at 6159e50: test file named by the merged PR; CI on main runs it); test: sidecar/tests/test_entra_groups.py (product check 2026-10-27 at 6159e50: test file named by the merged PR; CI on main runs it); test: app/tests/browser/access-reviews.test.cjs (product check 2026-10-27 at 6159e50: test file named by the merged PR; CI on main runs it); test: app/tests/browser/owner-coverage.test.cjs (product check 2026-10-27 at 6159e50: test file named by the merged PR; CI on main runs it); test: app/tests/browser/mesh-home.test.cjs (product check 2026-10-27 at 6159e50: test file named by the merged PR; CI on main runs it); test: app/tests/browser/mesh-products.test.cjs (product check 2026-10-27 at 6159e50: test file named by the merged PR; CI on main runs it); test: app/tests/browser/mesh-requests.test.cjs (product check 2026-10-27 at 6159e50: test file named by the merged PR; CI on main runs it); test: app/tests/browser/mesh-layout.test.cjs (product check 2026-10-27 23:42 at 2225e28: test file named by the merged PR; CI on main runs it); test: sidecar/tests/test_mesh_home.py (product check 2026-10-27 23:42 at 2225e28: test file named by the merged PR; CI on main runs it); test: app/tests/browser/mesh-members.test.cjs (product check 2026-10-28 11:42 at cdbb967: test file named by the merged PR; CI on main runs it); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Data product registered (flow 13); Fabric's domains imported (flow 19))
- **Source:** `sidecar/fabric_desktop/meta/mesh.py`, `sidecar/fabric_desktop/central/service.py`, `app/ui/mesh.js`, `app/ui/meshmap.js`, `sidecar/fabric_desktop/central/trust_service.py`
- **Tests:** `sidecar/tests/test_platform.py`, `sidecar/tests/test_domain_in_fabric.py`, `sidecar/tests/test_trust_badges.py`, `app/tests/browser/domain-in-fabric.test.cjs`, `app/tests/browser/trust-badges.test.cjs`, `app/tests/browser/follow-product.test.cjs`, `app/tests/browser/data-requests.test.cjs`, `sidecar/tests/test_versioned_contracts.py`, `sidecar/tests/test_entra_groups.py`, `app/tests/browser/access-reviews.test.cjs`, `app/tests/browser/owner-coverage.test.cjs`, `app/tests/browser/mesh-home.test.cjs`, `app/tests/browser/mesh-products.test.cjs`, `app/tests/browser/mesh-requests.test.cjs`, `app/tests/browser/mesh-layout.test.cjs`, `sidecar/tests/test_mesh_home.py`, `app/tests/browser/mesh-members.test.cjs`
- **Docs:** [docs/data-mesh.md](../data-mesh.md)
- **Known limitations:** Fabric domain import needs Tenant.Read.All and its shape is unverified. Direction change (Chris's unit testing, 2026-10-18, item 27): the glossary should come from an external catalog such as Collibra instead of KratosForge's own; the built-in glossary becomes a fallback or is retired.
- **Pull requests and issues:** [#48](https://github.com/KratosDataGod/KratosForge/pull/48), [#50](https://github.com/KratosDataGod/KratosForge/pull/50), [#591](https://github.com/KratosDataGod/KratosForge/pull/591), [#627](https://github.com/KratosDataGod/KratosForge/pull/627), [#642](https://github.com/KratosDataGod/KratosForge/pull/642), [#694](https://github.com/KratosDataGod/KratosForge/pull/694), [#701](https://github.com/KratosDataGod/KratosForge/pull/701), [#749](https://github.com/KratosDataGod/KratosForge/pull/749), [#761](https://github.com/KratosDataGod/KratosForge/pull/761), [#763](https://github.com/KratosDataGod/KratosForge/pull/763), [#765](https://github.com/KratosDataGod/KratosForge/pull/765), [#770](https://github.com/KratosDataGod/KratosForge/pull/770), [#793](https://github.com/KratosDataGod/KratosForge/pull/793), [#801](https://github.com/KratosDataGod/KratosForge/pull/801), [#802](https://github.com/KratosDataGod/KratosForge/pull/802), [#803](https://github.com/KratosDataGod/KratosForge/pull/803), [#804](https://github.com/KratosDataGod/KratosForge/pull/804), [#805](https://github.com/KratosDataGod/KratosForge/pull/805), [#806](https://github.com/KratosDataGod/KratosForge/pull/806), [#814](https://github.com/KratosDataGod/KratosForge/pull/814), [#817](https://github.com/KratosDataGod/KratosForge/pull/817), [#818](https://github.com/KratosDataGod/KratosForge/pull/818), [#824](https://github.com/KratosDataGod/KratosForge/pull/824), [#825](https://github.com/KratosDataGod/KratosForge/pull/825), [#827](https://github.com/KratosDataGod/KratosForge/pull/827), [#828](https://github.com/KratosDataGod/KratosForge/pull/828), [#834](https://github.com/KratosDataGod/KratosForge/pull/834), [#836](https://github.com/KratosDataGod/KratosForge/pull/836), [#844](https://github.com/KratosDataGod/KratosForge/pull/844), [#1031](https://github.com/KratosDataGod/KratosForge/pull/1031), [#1037](https://github.com/KratosDataGod/KratosForge/pull/1037), [#1046](https://github.com/KratosDataGod/KratosForge/pull/1046), [#1737](https://github.com/KratosDataGod/KratosForge/pull/1737), [#1744](https://github.com/KratosDataGod/KratosForge/pull/1744), [#1774](https://github.com/KratosDataGod/KratosForge/pull/1774), [#1775](https://github.com/KratosDataGod/KratosForge/pull/1775), [#1780](https://github.com/KratosDataGod/KratosForge/pull/1780), [#1828](https://github.com/KratosDataGod/KratosForge/pull/1828)
- **Backlog:** [PB-052](PRODUCT_BACKLOG.md#pb-052)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): the endorsement live checks on Chris's tenant run.

### FEAT-MESH-05

**Breaking-change check for data products.** Promote stops when a change drops or narrows a column another project reads, unless the product version is raised.

- **Pillar and category:** Enterprise services; Data Governance and Quality
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Promote card
- **Evidence:** test: sidecar/tests/test_breaking_changes.py::test_dropping_a_column_another_project_reads_blocks_the_promote (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_versioned_contracts.py (product check 2026-10-28 11:42 at cdbb967: test file named by the merged PR; CI on main runs it); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Breaking-change check lists what breaks)
- **Source:** `sidecar/fabric_desktop/meta/mesh.py`, `sidecar/fabric_desktop/meta_service.py`
- **Tests:** `sidecar/tests/test_breaking_changes.py`, `sidecar/tests/test_versioned_contracts.py`
- **Docs:** [docs/data-mesh.md](../data-mesh.md)
- **Known limitations:** 8.2's catalog changes not yet tried in Fabric.
- **Pull requests and issues:** [#71](https://github.com/KratosDataGod/KratosForge/pull/71), [#701](https://github.com/KratosDataGod/KratosForge/pull/701), [#817](https://github.com/KratosDataGod/KratosForge/pull/817), [#836](https://github.com/KratosDataGod/KratosForge/pull/836)
- **Owning workstream:** Staged roadmap (FD-127)
- **Backlog:** [PB-082](PRODUCT_BACKLOG.md#pb-082)
- **Recommended next action:** Versioned contracts (#701): accepted versions and deprecation dates block only readers that need it.

### FEAT-ORC-01

**PC schedules.** Notebook and metadata schedules on this PC through Windows Task Scheduler, with a lock so a run still going isn't started twice.

- **Pillar and category:** Local development; Pipelines and Orchestration
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook ribbon, Data mesh, Monitor > KratosForge > Schedules
- **Evidence:** test: sidecar/tests/test_schedules.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_schedules.py::test_task_definition_runs_the_sidecar_quietly (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_schedules.py::test_a_run_still_going_is_not_started_twice; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): PC schedule ran a Test metadata run into OneLake)
- **Source:** `sidecar/fabric_desktop/local_schedules.py`, `sidecar/fabric_desktop/schedule_service.py`, `app/ui/schedules.js`
- **Tests:** `sidecar/tests/test_schedules.py`
- **Docs:** [docs/notebooks.md](../notebooks.md)
- **Pull requests and issues:** [#791](https://github.com/KratosDataGod/KratosForge/pull/791), [#826](https://github.com/KratosDataGod/KratosForge/pull/826), [#984](https://github.com/KratosDataGod/KratosForge/pull/984), [#1222](https://github.com/KratosDataGod/KratosForge/pull/1222), [#1467](https://github.com/KratosDataGod/KratosForge/pull/1467), [#1477](https://github.com/KratosDataGod/KratosForge/pull/1477), [#1492](https://github.com/KratosDataGod/KratosForge/pull/1492), [#1574](https://github.com/KratosDataGod/KratosForge/pull/1574), [#1581](https://github.com/KratosDataGod/KratosForge/pull/1581), [#1617](https://github.com/KratosDataGod/KratosForge/pull/1617)
- **Backlog:** [PB-013](PRODUCT_BACKLOG.md#pb-013), [PB-048](PRODUCT_BACKLOG.md#pb-048)
- **Recommended next action:** Agent schedules cover Linux; Windows Task Scheduler runs need a Windows check.

### FEAT-ORC-02

**Headless agent.** fabric-desktop agent run/check/status/enqueue on Windows or Linux: SQLite queue with retries, dead letter, recovery, schedules and Teams alerts.

- **Pillar and category:** Enterprise services; Pipelines and Orchestration
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** CLI and agent.toml (no UI)
- **Evidence:** test: sidecar/tests/test_agent.py::test_queue_retries_with_backoff_then_gives_up (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_agent.py::test_a_job_from_a_crashed_agent_runs_again_after_restart; smoke: fabric-desktop agent check without a config said where to put agent.toml; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Headless agent ran a Test job)
- **Source:** `sidecar/fabric_desktop/agent.py`, `sidecar/fabric_desktop/jobqueue.py`, `sidecar/fabric_desktop/agent_config.py`, `sidecar/fabric_desktop/runtime.py`, `deploy/agent.example.toml`
- **Tests:** `sidecar/tests/test_agent.py`
- **Docs:** [docs/agent.md](../agent.md)
- **Known limitations:** Never run against a live tenant. Runs metadata environments only, not notebooks or jobs. Finished jobs leave the queue after queue_retention_days, and `agent requeue` revives a dead or failed job (PB-044).
- **Pull requests and issues:** [#34](https://github.com/KratosDataGod/KratosForge/pull/34), [#689](https://github.com/KratosDataGod/KratosForge/pull/689), [#1577](https://github.com/KratosDataGod/KratosForge/pull/1577)
- **Backlog:** [PB-044](PRODUCT_BACKLOG.md#pb-044)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): the headless agent on a tenant.

### FEAT-ORC-03

**OneLake write leases.** Per-table lease files in LH_Meta with conditional create, renew and delete so two writers don't collide.

- **Pillar and category:** Enterprise services; Reliability, Testing, and Performance
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** None (agent)
- **Evidence:** test: sidecar/tests/test_agent.py::test_leases_block_a_second_writer_until_released_or_expired (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_agent.py::test_onelake_leases_use_conditional_requests; test: sidecar/tests/test_lease_before_commit.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Write lease refused a second writer and a stale replace)
- **Source:** `sidecar/fabric_desktop/leases.py`
- **Tests:** `sidecar/tests/test_agent.py`, `sidecar/tests/test_lease_before_commit.py`
- **Docs:** [docs/agent.md](../agent.md)
- **Known limitations:** Whether OneLake honors conditional requests is unverified. The desktop app and Fabric runs take no leases. Expiry uses the holder's clock.
- **Pull requests and issues:** [#624](https://github.com/KratosDataGod/KratosForge/pull/624), [#626](https://github.com/KratosDataGod/KratosForge/pull/626), [#1327](https://github.com/KratosDataGod/KratosForge/pull/1327), [#1578](https://github.com/KratosDataGod/KratosForge/pull/1578), [#1585](https://github.com/KratosDataGod/KratosForge/pull/1585), [#1594](https://github.com/KratosDataGod/KratosForge/pull/1594), [#1605](https://github.com/KratosDataGod/KratosForge/pull/1605), [#1611](https://github.com/KratosDataGod/KratosForge/pull/1611), [#1613](https://github.com/KratosDataGod/KratosForge/pull/1613), [#1614](https://github.com/KratosDataGod/KratosForge/pull/1614), [#1615](https://github.com/KratosDataGod/KratosForge/pull/1615), [#1619](https://github.com/KratosDataGod/KratosForge/pull/1619)
- **Backlog:** [PB-003](PRODUCT_BACKLOG.md#pb-003)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): OneLake conditional requests in the live test (PB-003).

### FEAT-ORC-04

**Fabric pipeline mailbox.** A Fabric pipeline drops a request in LH_Meta; an agent claims it once, runs it, and writes status; cancel and expiry supported.

- **Pillar and category:** Enterprise services; Pipelines and Orchestration
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Fabric pipeline notebook + agent
- **Evidence:** test: sidecar/tests/test_mailbox.py::test_a_pipeline_request_runs_and_reports_back (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_mailbox.py::test_the_same_request_runs_once_however_often_it_is_sent_or_read; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Pipeline request taken by one agent only, then cancelled)
- **Source:** `sidecar/fabric_desktop/mailbox.py`, `examples/pipeline/run_on_agent.ipynb`
- **Tests:** `sidecar/tests/test_mailbox.py`
- **Docs:** [docs/agent.md](../agent.md)
- **Known limitations:** Not run live. submitted_by is free text. enterprise-roadmap.md still calls it unbuilt.
- **Pull requests and issues:** [#64](https://github.com/KratosDataGod/KratosForge/pull/64), [#931](https://github.com/KratosDataGod/KratosForge/pull/931), [#1059](https://github.com/KratosDataGod/KratosForge/pull/1059)
- **Backlog:** [PB-049](PRODUCT_BACKLOG.md#pb-049), [PB-077](PRODUCT_BACKLOG.md#pb-077)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): the mailbox once on a tenant, recording the writer's identity.

### FEAT-ORC-05

**Agent status records.** Each agent publishes agents/<name>.json with state, counts, running jobs and recent jobs; stale after 3 status periods.

- **Pillar and category:** Enterprise services; Enterprise Administration and FinOps
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Monitor > KratosForge > Operations > Agents
- **Evidence:** test: sidecar/tests/test_agent_status.py::test_the_agent_publishes_what_it_is_doing (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_agent_fleet.py (passed in the 2026-10-17 refresh run at 9715e28); code: app/ui/agents.js; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Agent status records by environment)
- **Source:** `sidecar/fabric_desktop/agent_status.py`, `sidecar/fabric_desktop/workloads/agents.py`, `app/ui/agents.js`
- **Tests:** `sidecar/tests/test_agent_status.py`, `sidecar/tests/test_agent_fleet.py`
- **Docs:** [docs/agent.md](../agent.md)
- **Pull requests and issues:** [#66](https://github.com/KratosDataGod/KratosForge/pull/66), [#133](https://github.com/KratosDataGod/KratosForge/pull/133)
- **Owning workstream:** Workloads (FD-122)
- **Backlog:** [PB-077](PRODUCT_BACKLOG.md#pb-077), [PB-091](PRODUCT_BACKLOG.md#pb-091)
- **Recommended next action:** Implementation review of PR #133.

### FEAT-ORC-06

**Multiple workers.** Agents share schedules through the mailbox (shared = true) and can take a request only with a worker free (claim = when_free) or take over a stopped agent's request (take_over = true). All off by default.

- **Pillar and category:** Enterprise services; Pipelines and Orchestration
- **Status:** Partially Implemented. **Verification:** Partially Verified.
- **Where people reach it:** agent.toml settings; no screen
- **Evidence:** test: sidecar/tests/test_shared_schedules.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_agent_takeover.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_agent_fleet.py (passed in the 2026-10-22 refresh run at be3e45b); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Two agents shared a 5-minute schedule: each slot ran once)
- **Source:** `sidecar/fabric_desktop/shared_schedules.py`, `sidecar/fabric_desktop/agent.py`, `sidecar/fabric_desktop/agent_config.py`, `sidecar/fabric_desktop/mailbox.py`
- **Tests:** `sidecar/tests/test_shared_schedules.py`, `sidecar/tests/test_agent_takeover.py`, `sidecar/tests/test_agent_fleet.py`
- **Docs:** [docs/agent.md](../agent.md), [docs/workloads/multi-worker.md](../workloads/multi-worker.md)
- **Known limitations:** Conditional requests on OneLake are unproven on a tenant (FD-2). Step 4 of the design (app labels) is not built.
- **Pull requests and issues:** [#146](https://github.com/KratosDataGod/KratosForge/pull/146), [#149](https://github.com/KratosDataGod/KratosForge/pull/149)
- **Owning workstream:** Workloads (FD-124)
- **Backlog:** [PB-045](PRODUCT_BACKLOG.md#pb-045)
- **Recommended next action:** Run the mailbox on a tenant (PB-049), then build the app labels (multi-worker.md step 4).

### FEAT-OPS-01

**Workload inventory and workload page.** One list of metadata entities, notebooks and Fabric notebooks, pipelines and Spark jobs with health, owners, links and actions with preflight.

- **Pillar and category:** Enterprise services; Enterprise Administration and FinOps
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Monitor > KratosForge > Operations > Workloads, Home > Your workloads
- **Evidence:** test: sidecar/tests/test_workloads.py::test_a_source_that_cant_be_read_is_unknown_never_failing (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_workloads.py::test_ten_thousand_workloads_filter_and_page_quickly; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Workloads and their views)
- **Source:** `sidecar/fabric_desktop/workload_service.py`, `sidecar/fabric_desktop/workloads/inventory.py`, `sidecar/fabric_desktop/workloads/store.py`, `app/ui/workloads.js`
- **Tests:** `sidecar/tests/test_workloads.py`
- **Docs:** [docs/workloads/plan.md](../workloads/plan.md)
- **Known limitations:** Ownership is per PC. No agent location or queue view.
- **Pull requests and issues:** [#63](https://github.com/KratosDataGod/KratosForge/pull/63), [#72](https://github.com/KratosDataGod/KratosForge/pull/72), [#842](https://github.com/KratosDataGod/KratosForge/pull/842), [#934](https://github.com/KratosDataGod/KratosForge/pull/934), [#986](https://github.com/KratosDataGod/KratosForge/pull/986), [#1478](https://github.com/KratosDataGod/KratosForge/pull/1478), [#1522](https://github.com/KratosDataGod/KratosForge/pull/1522), [#1698](https://github.com/KratosDataGod/KratosForge/pull/1698), [#4082](https://github.com/KratosDataGod/KratosForge/pull/4082), [#4103](https://github.com/KratosDataGod/KratosForge/pull/4103), [#4114](https://github.com/KratosDataGod/KratosForge/pull/4114), [#4118](https://github.com/KratosDataGod/KratosForge/pull/4118)
- **Owning workstream:** Workloads
- **Backlog:** [PB-092](PRODUCT_BACKLOG.md#pb-092)
- **Recommended next action:** Shared ownership (stage 2B); an 'on agents' view.

### FEAT-OPS-02

**Incidents.** Incident engine shared by app and agents: run failed, late, objective, agent offline; acknowledge, assign, resolve, escalate; Teams routing with digest, quiet hours and outbox. Numbers per environment, priority P1-P4, SLA targets from policy (incident_sla), a timeline and reported incidents (engine only, no screens yet).

- **Pillar and category:** Enterprise services; Enterprise Administration and FinOps
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Monitor > KratosForge > Operations > Incidents (Chris used it in unit testing, 2026-10-18)
- **Evidence:** test: sidecar/tests/test_incidents.py::test_the_app_and_the_agent_share_one_incident_list (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_incidents.py::test_quiet_hours_hold_messages_until_they_end_except_critical_and_escalations; test: sidecar/tests/test_incidents.py (passed in the 2026-10-17 refresh run at 9715e28); code: app/ui/incidents.js; test: sidecar/tests/test_incident_desk.py (19 tests, Fabric faked; incidents stage 1); test: app/tests/browser/incident-impact.test.cjs (product check 2026-10-26 23:42 at 73c4ae4: test file named by the merged PR; CI on main runs it); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Incidents evaluated and listed)
- **Source:** `sidecar/fabric_desktop/workloads/incidents.py`, `sidecar/fabric_desktop/workloads/notify.py`, `sidecar/fabric_desktop/incident_service.py`, `app/ui/incidents.js`, `sidecar/fabric_desktop/workloads/sla.py`, `sidecar/fabric_desktop/incident_desk.py`
- **Tests:** `sidecar/tests/test_incidents.py`, `sidecar/tests/test_incident_desk.py`, `app/tests/browser/incident-impact.test.cjs`
- **Docs:** [docs/agent.md](../agent.md), [docs/incidents.md](../incidents.md)
- **Known limitations:** Metadata tables only. workloads/plan.md describes a Delta table; code uses a JSON document. Direction (Chris's unit testing, 2026-10-18, item 33): a simplified incident management capability (detect, triage, hand off) is now its own workstream. Numbers, priority and SLAs are in the engine only; the list doesn't show them yet.
- **Pull requests and issues:** [#74](https://github.com/KratosDataGod/KratosForge/pull/74), [#79](https://github.com/KratosDataGod/KratosForge/pull/79), [#125](https://github.com/KratosDataGod/KratosForge/pull/125), [#127](https://github.com/KratosDataGod/KratosForge/pull/127), [#682](https://github.com/KratosDataGod/KratosForge/pull/682), [#770](https://github.com/KratosDataGod/KratosForge/pull/770), [#842](https://github.com/KratosDataGod/KratosForge/pull/842), [#1336](https://github.com/KratosDataGod/KratosForge/pull/1336), [#1735](https://github.com/KratosDataGod/KratosForge/pull/1735), [#1799](https://github.com/KratosDataGod/KratosForge/pull/1799), [#1800](https://github.com/KratosDataGod/KratosForge/pull/1800), [#1802](https://github.com/KratosDataGod/KratosForge/pull/1802), [#1867](https://github.com/KratosDataGod/KratosForge/pull/1867), [#1954](https://github.com/KratosDataGod/KratosForge/pull/1954), [#1970](https://github.com/KratosDataGod/KratosForge/pull/1970), [#1986](https://github.com/KratosDataGod/KratosForge/pull/1986), [#1990](https://github.com/KratosDataGod/KratosForge/pull/1990), [#1992](https://github.com/KratosDataGod/KratosForge/pull/1992), [#1994](https://github.com/KratosDataGod/KratosForge/pull/1994), [#1996](https://github.com/KratosDataGod/KratosForge/pull/1996), [#2006](https://github.com/KratosDataGod/KratosForge/pull/2006), [#2007](https://github.com/KratosDataGod/KratosForge/pull/2007), [#2044](https://github.com/KratosDataGod/KratosForge/pull/2044), [#2467](https://github.com/KratosDataGod/KratosForge/pull/2467), [#2979](https://github.com/KratosDataGod/KratosForge/pull/2979), [#3000](https://github.com/KratosDataGod/KratosForge/pull/3000), [#3009](https://github.com/KratosDataGod/KratosForge/pull/3009), [#3049](https://github.com/KratosDataGod/KratosForge/pull/3049), [#3244](https://github.com/KratosDataGod/KratosForge/pull/3244), [#3259](https://github.com/KratosDataGod/KratosForge/pull/3259), [#3353](https://github.com/KratosDataGod/KratosForge/pull/3353), [#3374](https://github.com/KratosDataGod/KratosForge/pull/3374), [#3461](https://github.com/KratosDataGod/KratosForge/pull/3461), [#4052](https://github.com/KratosDataGod/KratosForge/pull/4052), [#4064](https://github.com/KratosDataGod/KratosForge/pull/4064), [#4069](https://github.com/KratosDataGod/KratosForge/pull/4069), [#4115](https://github.com/KratosDataGod/KratosForge/pull/4115)
- **Owning workstream:** Workloads (FD-123)
- **Backlog:** [PB-047](PRODUCT_BACKLOG.md#pb-047), [PB-077](PRODUCT_BACKLOG.md#pb-077), [PB-084](PRODUCT_BACKLOG.md#pb-084), [PB-105](PRODUCT_BACKLOG.md#pb-105)
- **Recommended next action:** Simplified incident management (PB-105) builds on these incidents; implementation review of PRs #125 and #127

### FEAT-OPS-03

**Monitor: runs from every place.** One list of metadata runs, Fabric jobs started here, PC schedule runs and notebook writes, plus the Fabric Monitoring hub.

- **Pillar and category:** Local development; Enterprise Administration and FinOps
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Monitor > Runs
- **Evidence:** test: sidecar/tests/test_cloud.py::test_monitor_never_signs_in_to_refresh (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_fabric_compute.py::test_runs_from_every_environment; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Monitor lists runs; Fabric run times read as UTC (WR-441))
- **Source:** `sidecar/fabric_desktop/cloud_service.py`, `app/ui/app.js`
- **Tests:** `sidecar/tests/test_cloud.py`
- **Docs:** [docs/user-guide.md](../user-guide.md)
- **Known limitations:** Only jobs started from this app are tracked. fabric_runs.jsonl keeps 500 entries.
- **Pull requests and issues:** [#58](https://github.com/KratosDataGod/KratosForge/pull/58), [#579](https://github.com/KratosDataGod/KratosForge/pull/579), [#704](https://github.com/KratosDataGod/KratosForge/pull/704), [#735](https://github.com/KratosDataGod/KratosForge/pull/735), [#1299](https://github.com/KratosDataGod/KratosForge/pull/1299), [#1741](https://github.com/KratosDataGod/KratosForge/pull/1741)
- **Recommended next action:** Fabric pipeline runs (FEAT-ORC-10) join this list after the Data Factory mockup.

### FEAT-OPS-04

**Live test harness.** fabric-desktop live-test: guarded checks of sign-in, the Fabric API, OneLake files and Delta on a workspace marked for tests, with a ledger and cleanup.

- **Pillar and category:** Enterprise services; Reliability, Testing, and Performance
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** CLI only
- **Evidence:** test: sidecar/tests/test_livetest.py::test_refuses_a_workspace_not_marked_for_tests_or_that_looks_like_production (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_livetest.py::test_a_failure_midway_still_cleans_up_and_keeps_tokens_out; smoke: fabric-desktop live-test --help listed --dry-run, --cleanup and --agent-config; test: sidecar/tests/test_livetest.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Live test passed and left nothing behind)
- **Source:** `sidecar/fabric_desktop/livetest.py`, `sidecar/fabric_desktop/cli.py`
- **Tests:** `sidecar/tests/test_livetest.py`
- **Docs:** [docs/live-testing.md](../live-testing.md)
- **Known limitations:** Never run. Doesn't test leases, concurrent writers, mailbox, Run in Fabric.
- **Pull requests and issues:** [#80](https://github.com/KratosDataGod/KratosForge/pull/80), [#630](https://github.com/KratosDataGod/KratosForge/pull/630), [#884](https://github.com/KratosDataGod/KratosForge/pull/884), [#892](https://github.com/KratosDataGod/KratosForge/pull/892), [#919](https://github.com/KratosDataGod/KratosForge/pull/919), [#1058](https://github.com/KratosDataGod/KratosForge/pull/1058), [#1071](https://github.com/KratosDataGod/KratosForge/pull/1071)
- **Owning workstream:** Enterprise readiness (FD-101)
- **Backlog:** [PB-002](PRODUCT_BACKLOG.md#pb-002)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): Chris runs it on a non-production workspace (PB-002).

### FEAT-ADM-01

**Cost estimates.** CU-seconds per Fabric run at a configurable price, what PC runs saved, capacity share by SKU.

- **Pillar and category:** Enterprise services; Enterprise Administration and FinOps
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Optimize > Cost and savings
- **Evidence:** test: sidecar/tests/test_estate.py::test_cost_estimates_fabric_runs_and_what_local_runs_saved (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: sidecar/tests/test_measurement.py (passed in the 2026-10-17 refresh run at 9715e28); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Cost estimates labelled Estimated)
- **Source:** `sidecar/fabric_desktop/costs.py`, `sidecar/fabric_desktop/estate_service.py`, `app/ui/estate.js`, `sidecar/fabric_desktop/measurement.py`
- **Tests:** `sidecar/tests/test_estate.py`, `sidecar/tests/test_measurement.py`
- **Docs:** [docs/finops/cost-evidence.md](../finops/cost-evidence.md)
- **Known limitations:** Estimates only (default $0.18/CU-hour, Python 1 CU, Spark 8 CU). Agent runs counted as local with no measured cost. Direction change (Chris's unit testing, 2026-10-18, item 36, decided 10:10Z): Monitor > Cost moves to the Optimize page's Cost and savings tab, without Fabric's Monitoring hub underneath.
- **Pull requests and issues:** [#117](https://github.com/KratosDataGod/KratosForge/pull/117), [#1742](https://github.com/KratosDataGod/KratosForge/pull/1742), [#2061](https://github.com/KratosDataGod/KratosForge/pull/2061), [#2147](https://github.com/KratosDataGod/KratosForge/pull/2147), [#2163](https://github.com/KratosDataGod/KratosForge/pull/2163), [#2165](https://github.com/KratosDataGod/KratosForge/pull/2165), [#2217](https://github.com/KratosDataGod/KratosForge/pull/2217), [#2425](https://github.com/KratosDataGod/KratosForge/pull/2425), [#2428](https://github.com/KratosDataGod/KratosForge/pull/2428), [#2468](https://github.com/KratosDataGod/KratosForge/pull/2468), [#2593](https://github.com/KratosDataGod/KratosForge/pull/2593), [#2607](https://github.com/KratosDataGod/KratosForge/pull/2607), [#3303](https://github.com/KratosDataGod/KratosForge/pull/3303), [#3410](https://github.com/KratosDataGod/KratosForge/pull/3410), [#3411](https://github.com/KratosDataGod/KratosForge/pull/3411), [#3626](https://github.com/KratosDataGod/KratosForge/pull/3626), [#3643](https://github.com/KratosDataGod/KratosForge/pull/3643), [#3694](https://github.com/KratosDataGod/KratosForge/pull/3694), [#3708](https://github.com/KratosDataGod/KratosForge/pull/3708), [#3715](https://github.com/KratosDataGod/KratosForge/pull/3715), [#3738](https://github.com/KratosDataGod/KratosForge/pull/3738), [#3786](https://github.com/KratosDataGod/KratosForge/pull/3786), [#3799](https://github.com/KratosDataGod/KratosForge/pull/3799), [#3891](https://github.com/KratosDataGod/KratosForge/pull/3891), [#3966](https://github.com/KratosDataGod/KratosForge/pull/3966), [#3975](https://github.com/KratosDataGod/KratosForge/pull/3975), [#3980](https://github.com/KratosDataGod/KratosForge/pull/3980), [#4157](https://github.com/KratosDataGod/KratosForge/pull/4157)
- **Owning workstream:** Administration and FinOps sprint (FINOPS-001)
- **Backlog:** [PB-050](PRODUCT_BACKLOG.md#pb-050), [PB-104](PRODUCT_BACKLOG.md#pb-104)
- **Recommended next action:** Calibrate against the Capacity Metrics app and label every number (PB-050)

### FEAT-ADM-02

**Audit trail.** One hash-chained line per call that runs or changes something.

- **Pillar and category:** Enterprise services; Security and Enterprise Readiness
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** None
- **Evidence:** test: sidecar/tests/test_audit.py (passed in the 2026-10-17 refresh run at 9715e28); code: sidecar/fabric_desktop/audit.py; test: sidecar/tests/test_audit_chain.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Audit chain intact after live calls; an edited line found)
- **Source:** `sidecar/fabric_desktop/audit.py`
- **Tests:** `sidecar/tests/test_audit.py`, `sidecar/tests/test_audit_chain.py`
- **Pull requests and issues:** [#89](https://github.com/KratosDataGod/KratosForge/pull/89), [#623](https://github.com/KratosDataGod/KratosForge/pull/623), [#629](https://github.com/KratosDataGod/KratosForge/pull/629), [#1259](https://github.com/KratosDataGod/KratosForge/pull/1259), [#1351](https://github.com/KratosDataGod/KratosForge/pull/1351), [#1354](https://github.com/KratosDataGod/KratosForge/pull/1354)
- **Owning workstream:** Enterprise readiness (FD-125)
- **Backlog:** [PB-007](PRODUCT_BACKLOG.md#pb-007)
- **Recommended next action:** HD-017: the chain notices lines deleted from the end, and the user guide says how to clear a reported gap.

### FEAT-ADM-03

**Backup and restore of local state.** Back up and restore settings, schedules, queue, workloads and receipts without sign-in tokens.

- **Pillar and category:** Enterprise services; Reliability, Testing, and Performance
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** None
- **Evidence:** test: sidecar/tests/test_backup.py (passed in the 2026-10-17 refresh run at 9715e28); code: sidecar/fabric_desktop/backup.py; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Backup without the sign-in cache; restore preview changed nothing)
- **Source:** `sidecar/fabric_desktop/backup.py`
- **Tests:** `sidecar/tests/test_backup.py`
- **Docs:** [docs/backup.md](../backup.md)
- **Pull requests and issues:** [#91](https://github.com/KratosDataGod/KratosForge/pull/91)
- **Owning workstream:** Enterprise readiness (FD-126)
- **Backlog:** [PB-066](PRODUCT_BACKLOG.md#pb-066)
- **Recommended next action:** Implementation review of PR #91; HD-005 (restore removes the stale WAL and verifies) is a P0 fix

### FEAT-ADM-04

**Ready to work checklist.** First-run checklist of sign-in, capacity, workspace access and OneLake reach with fixes.

- **Pillar and category:** Enterprise services; Developer Experience and Productivity
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** None
- **Evidence:** test: sidecar/tests/test_readiness.py (passed in the 2026-10-17 refresh run at 9715e28); code: sidecar/fabric_desktop/readiness.py; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Ready to work checklist)
- **Source:** `sidecar/fabric_desktop/readiness.py`
- **Tests:** `sidecar/tests/test_readiness.py`
- **Pull requests and issues:** [#94](https://github.com/KratosDataGod/KratosForge/pull/94)
- **Owning workstream:** Enterprise readiness (FD-136)
- **Backlog:** [PB-086](PRODUCT_BACKLOG.md#pb-086)
- **Recommended next action:** Implementation review of PR #94

### FEAT-ADM-05

**Local data retention.** Delete local copies of lakehouse data after a policy period.

- **Pillar and category:** Enterprise services; Security and Enterprise Readiness
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** None
- **Evidence:** test: sidecar/tests/test_retention.py (passed in the 2026-10-17 refresh run at 9715e28); code: sidecar/fabric_desktop/retention.py; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Retention sweep of aged landing copies)
- **Source:** `sidecar/fabric_desktop/retention.py`
- **Tests:** `sidecar/tests/test_retention.py`
- **Pull requests and issues:** [#95](https://github.com/KratosDataGod/KratosForge/pull/95), [#687](https://github.com/KratosDataGod/KratosForge/pull/687), [#706](https://github.com/KratosDataGod/KratosForge/pull/706), [#3963](https://github.com/KratosDataGod/KratosForge/pull/3963)
- **Owning workstream:** Enterprise readiness (FD-131b)
- **Backlog:** [PB-009](PRODUCT_BACKLOG.md#pb-009)
- **Recommended next action:** Implementation review of PR #95

### FEAT-ADM-06

**Opt-in telemetry.** Consent-based usage telemetry with a policy switch.

- **Pillar and category:** Enterprise services; Enterprise Administration and FinOps
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** None
- **Evidence:** test: sidecar/tests/test_telemetry.py (passed in the 2026-10-17 refresh run at 9715e28); doc: docs/telemetry.md (off until turned on in Settings > Usage data); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Telemetry off, nothing waiting)
- **Source:** `sidecar/fabric_desktop/telemetry.py`, `app/ui/settings.js`
- **Tests:** `sidecar/tests/test_telemetry.py`
- **Docs:** [docs/telemetry.md](../telemetry.md)
- **Pull requests and issues:** [#121](https://github.com/KratosDataGod/KratosForge/pull/121)
- **Owning workstream:** Enterprise readiness (FD-137)
- **Backlog:** [PB-093](PRODUCT_BACKLOG.md#pb-093)
- **Recommended next action:** Implementation review of PR #121; nothing is sent until someone opts in and a connection string exists

### FEAT-SEC-01

**Code signing.** Signed exe and engine DLLs so Smart App Control and WDAC allow the engine.

- **Pillar and category:** Platform foundation; Security and Enterprise Readiness
- **Status:** Planned. **Verification:** Unverified.
- **Where people reach it:** None
- **Evidence:** code: .github/workflows/ci.yml signs only when Trusted Signing secrets exist; doc: PR #28 blocked on the Trusted Signing account
- **Source:** `.github/workflows/ci.yml`
- **Pull requests and issues:** [#28](https://github.com/KratosDataGod/KratosForge/pull/28)
- **Owning workstream:** Enterprise readiness (FD-103, FD-104)
- **Backlog:** [PB-001](PRODUCT_BACKLOG.md#pb-001)
- **Recommended next action:** Chris creates the Azure Trusted Signing account (D-C3) (PB-001).

### FEAT-SEC-02

**Content Security Policy.** A Content Security Policy in the main webview, behind escaping; notebook HTML output runs on its own origin (nbout:) so it can't reach the app.

- **Pillar and category:** Platform foundation; Security and Enterprise Readiness
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** None
- **Evidence:** test: app/tests/browser/csp.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); code: app/src-tauri/tauri.conf.json security.csp (default-src 'none', script-src 'self', frame-src nbout:); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): CSP built into the exe; the app runs under it)
- **Source:** `app/src-tauri/tauri.conf.json`
- **Tests:** `app/tests/browser/csp.test.cjs`
- **Docs:** [docs/security.md](../security.md)
- **Known limitations:** On Windows the output frame's protection rests on its opaque origin and frame policy, not on the frame lacking Tauri's invoke key (PB-006 review, finding 1).
- **Pull requests and issues:** [#250](https://github.com/KratosDataGod/KratosForge/pull/250), [#445](https://github.com/KratosDataGod/KratosForge/pull/445), [#618](https://github.com/KratosDataGod/KratosForge/pull/618), [#619](https://github.com/KratosDataGod/KratosForge/pull/619)
- **Owning workstream:** Codebase audit and hardening (HD-020)
- **Backlog:** [PB-006](PRODUCT_BACKLOG.md#pb-006)
- **Recommended next action:** HD-052 checks URL sinks in the UI and shows only picture types as images; check under WebView2 on Windows.

### FEAT-SEC-03

**Supply chain: pinned packages, audit, SBOM, provenance.** Pinned Python packages, pip-audit and cargo-audit, CycloneDX SBOMs for app and engine, build provenance attestation, SHA-pinned actions in CI.

- **Pillar and category:** Platform foundation; Security and Enterprise Readiness
- **Status:** Implemented. **Verification:** Unverified.
- **Where people reach it:** Releases
- **Evidence:** code: .github/workflows/ci.yml audit, sbom-app, engine, release jobs; test: sidecar/tests/test_audit_exceptions.py (Passed at b19b7456 in the 2026-10-28 23:42 product check); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): SBOMs and build attestations on the release)
- **Source:** `.github/workflows/ci.yml`, `sidecar/constraints.txt`
- **Tests:** `sidecar/tests/test_audit_exceptions.py`
- **Docs:** [docs/security.md](../security.md), `.github/audit-exceptions.txt`
- **Known limitations:** docs.yml and codex-review.yml use tag-pinned actions; zensical install unpinned.
- **Pull requests and issues:** [#86](https://github.com/KratosDataGod/KratosForge/pull/86), [#88](https://github.com/KratosDataGod/KratosForge/pull/88), [#674](https://github.com/KratosDataGod/KratosForge/pull/674), [#679](https://github.com/KratosDataGod/KratosForge/pull/679), [#715](https://github.com/KratosDataGod/KratosForge/pull/715), [#768](https://github.com/KratosDataGod/KratosForge/pull/768), [#867](https://github.com/KratosDataGod/KratosForge/pull/867), [#911](https://github.com/KratosDataGod/KratosForge/pull/911), [#917](https://github.com/KratosDataGod/KratosForge/pull/917), [#1000](https://github.com/KratosDataGod/KratosForge/pull/1000), [#1047](https://github.com/KratosDataGod/KratosForge/pull/1047)
- **Owning workstream:** Enterprise readiness (FD-103)
- **Backlog:** [PB-010](PRODUCT_BACKLOG.md#pb-010), [PB-074](PRODUCT_BACKLOG.md#pb-074)
- **Recommended next action:** SH-8: docs and Codex review workflow actions pinned by commit (#674).

### FEAT-REL-01

**Continuous release channels.** Every green main build replaces the Preview release; Promote to stable copies it to Stable.

- **Pillar and category:** Platform foundation; Reliability, Testing, and Performance
- **Status:** Implemented. **Verification:** Unverified.
- **Where people reach it:** Settings > Updates
- **Evidence:** code: .github/workflows/ci.yml release job; code: .github/workflows/promote.yml; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Preview serves the newest build, Stable the release; the in-app channel switch reads each)
- **Source:** `.github/workflows/ci.yml`, `.github/workflows/promote.yml`
- **Docs:** [docs/install.md](../install.md)
- **Known limitations:** No policy setting pins one build: IT turns off auto_update and installs the build-<commit> release it wants.
- **Pull requests and issues:** [#111](https://github.com/KratosDataGod/KratosForge/pull/111), [#911](https://github.com/KratosDataGod/KratosForge/pull/911), [#952](https://github.com/KratosDataGod/KratosForge/pull/952)
- **Backlog:** [PB-064](PRODUCT_BACKLOG.md#pb-064), [PB-071](PRODUCT_BACKLOG.md#pb-071)
- **Recommended next action:** Per-build release assets for pinning and rollback (PB-064).

### FEAT-REL-02

**Documentation site.** Zensical site from docs/ with strict link checking, published to GitHub Pages.

- **Pillar and category:** Platform foundation; Developer Experience and Productivity
- **Status:** Implemented. **Verification:** Unverified.
- **Where people reach it:** GitHub Pages
- **Evidence:** code: .github/workflows/docs.yml; code: zensical.toml strict = true; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Docs site loads, links fixed (#3779))
- **Source:** `zensical.toml`, `.github/workflows/docs.yml`
- **Docs:** [docs/README.md](../README.md), [docs/end-user-terms.md](../end-user-terms.md)
- **Pull requests and issues:** [#40](https://github.com/KratosDataGod/KratosForge/pull/40), [#562](https://github.com/KratosDataGod/KratosForge/pull/562), [#590](https://github.com/KratosDataGod/KratosForge/pull/590), [#617](https://github.com/KratosDataGod/KratosForge/pull/617), [#998](https://github.com/KratosDataGod/KratosForge/pull/998)
- **Recommended next action:** Docs audit about every 50 merged PRs; audit 16 (WR-502, 2026-11-09) covers to #2312.

### FEAT-GIT-01

**Source control.** Git on the PC: clone, status, diffs (notebook-aware), branches, commit with a secret scan, pull and push in the background.

- **Pillar and category:** Local development; Developer Experience and Productivity
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Source control (bottom of the rail)
- **Evidence:** test: sidecar/tests/test_git.py::test_notebook_diffs_compare_code_and_leave_outputs_out (sidecar suite passed in this assessment (656 passed, 2 skipped)); test: app/tests/browser/git-hunks.test.cjs (product check 2026-10-27 at 6159e50: test file named by the merged PR; CI on main runs it); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Commit, branch, log; a staged secret blocked)
- **Source:** `sidecar/fabric_desktop/git_service.py`, `sidecar/fabric_desktop/git/repo.py`, `sidecar/fabric_desktop/git/secrets.py`, `app/ui/git.js`
- **Tests:** `sidecar/tests/test_git.py`, `app/tests/browser/git-hunks.test.cjs`
- **Docs:** [docs/source-control.md](../source-control.md)
- **Known limitations:** Not tried with Git Credential Manager and SSH on many PCs. No rebase or tags.
- **Pull requests and issues:** [#85](https://github.com/KratosDataGod/KratosForge/pull/85), [#696](https://github.com/KratosDataGod/KratosForge/pull/696), [#789](https://github.com/KratosDataGod/KratosForge/pull/789), [#792](https://github.com/KratosDataGod/KratosForge/pull/792), [#1406](https://github.com/KratosDataGod/KratosForge/pull/1406), [#1435](https://github.com/KratosDataGod/KratosForge/pull/1435), [#1692](https://github.com/KratosDataGod/KratosForge/pull/1692), [#1747](https://github.com/KratosDataGod/KratosForge/pull/1747), [#1762](https://github.com/KratosDataGod/KratosForge/pull/1762)
- **Owning workstream:** Git-native development
- **Recommended next action:** Capacity repository drift report against Fabric (#696, Preview); Fabric workspace Git (FEAT-FAB-12) still planned.

### FEAT-EXT-01

**Command-line interface.** fabric-desktop serve, sign-in, preview, run, history, run-schedule, agent, live-test, support-bundle.

- **Pillar and category:** Platform foundation; Extensibility, APIs, CLI, and MCP
- **Status:** Implemented. **Verification:** Verified.
- **Where people reach it:** Terminal
- **Evidence:** test: sidecar/tests/test_agent.py::test_cli_check_enqueue_and_status (sidecar suite passed in this assessment (656 passed, 2 skipped)); smoke: fabric-desktop --help listed all nine commands; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): CLI live-test: all 14 checks passed)
- **Source:** `sidecar/fabric_desktop/cli.py`
- **Tests:** `sidecar/tests/test_agent.py`
- **Docs:** [docs/agent.md](../agent.md)
- **Pull requests and issues:** [#2074](https://github.com/KratosDataGod/KratosForge/pull/2074), [#2077](https://github.com/KratosDataGod/KratosForge/pull/2077), [#2156](https://github.com/KratosDataGod/KratosForge/pull/2156), [#2167](https://github.com/KratosDataGod/KratosForge/pull/2167), [#2199](https://github.com/KratosDataGod/KratosForge/pull/2199), [#3306](https://github.com/KratosDataGod/KratosForge/pull/3306), [#3322](https://github.com/KratosDataGod/KratosForge/pull/3322), [#3365](https://github.com/KratosDataGod/KratosForge/pull/3365), [#3385](https://github.com/KratosDataGod/KratosForge/pull/3385)
- **Recommended next action:** Add backup/restore (PR #91) and an mcp command (PR-AI-002).

### FEAT-EXT-02

**MCP server and local API for external AI tools.** Read-only MCP over stdio, a capability registry, permissions and approvals, REST and MCP over HTTP on 127.0.0.1, resources, approved execution, Settings > Integrations, audit, conformance tests.

- **Pillar and category:** Enterprise services; Extensibility, APIs, CLI, and MCP
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** None
- **Evidence:** test: sidecar/tests/test_integrations_mcp.py (passed in the 2026-10-17 refresh run at 9715e28); test: sidecar/tests/test_integrations_http.py (passed in the 2026-10-17 refresh run at 9715e28); test: sidecar/tests/test_integrations_conformance.py (passed in the 2026-10-17 refresh run at 9715e28); test: sidecar/tests/test_integrations_permissions.py (passed in the 2026-10-17 refresh run at 9715e28); test: sidecar/tests/test_integrations_executions.py (passed in the 2026-10-17 refresh run at 9715e28); test: sidecar/tests/test_integrations_audit.py (passed in the 2026-10-17 refresh run at 9715e28); report: docs/product/ai-integration-compatibility.md#checklist-runs (Claude Code 2.1.314 and curl partly tested by hand on Linux, 2026-10-30 (PB-096)); absent: No named AI tool has run the whole checklist on Windows with a Fabric sign-in (docs/product/ai-integration-client-checklist.md, PB-096); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): MCP client limited to one workspace; another workspace denied)
- **Source:** `sidecar/fabric_desktop/integrations/mcp_server.py`, `sidecar/fabric_desktop/integrations/http_server.py`, `sidecar/fabric_desktop/integrations/registry.py`, `sidecar/fabric_desktop/integrations/permissions.py`, `sidecar/fabric_desktop/integrations/executions.py`, `app/ui/integrations.js`
- **Tests:** `sidecar/tests/test_integrations_conformance.py`
- **Docs:** [docs/architecture/ai-integration.md](../architecture/ai-integration.md), [docs/ai/README.md](../ai/README.md)
- **Pull requests and issues:** [#98](https://github.com/KratosDataGod/KratosForge/pull/98), [#99](https://github.com/KratosDataGod/KratosForge/pull/99), [#100](https://github.com/KratosDataGod/KratosForge/pull/100), [#101](https://github.com/KratosDataGod/KratosForge/pull/101), [#102](https://github.com/KratosDataGod/KratosForge/pull/102), [#103](https://github.com/KratosDataGod/KratosForge/pull/103), [#104](https://github.com/KratosDataGod/KratosForge/pull/104), [#105](https://github.com/KratosDataGod/KratosForge/pull/105), [#106](https://github.com/KratosDataGod/KratosForge/pull/106), [#107](https://github.com/KratosDataGod/KratosForge/pull/107), [#108](https://github.com/KratosDataGod/KratosForge/pull/108), [#110](https://github.com/KratosDataGod/KratosForge/pull/110), [#112](https://github.com/KratosDataGod/KratosForge/pull/112), [#758](https://github.com/KratosDataGod/KratosForge/pull/758), [#767](https://github.com/KratosDataGod/KratosForge/pull/767), [#779](https://github.com/KratosDataGod/KratosForge/pull/779), [#982](https://github.com/KratosDataGod/KratosForge/pull/982), [#991](https://github.com/KratosDataGod/KratosForge/pull/991), [#1111](https://github.com/KratosDataGod/KratosForge/pull/1111), [#1185](https://github.com/KratosDataGod/KratosForge/pull/1185), [#1187](https://github.com/KratosDataGod/KratosForge/pull/1187), [#1230](https://github.com/KratosDataGod/KratosForge/pull/1230), [#1468](https://github.com/KratosDataGod/KratosForge/pull/1468), [#1520](https://github.com/KratosDataGod/KratosForge/pull/1520), [#1521](https://github.com/KratosDataGod/KratosForge/pull/1521), [#1689](https://github.com/KratosDataGod/KratosForge/pull/1689), [#2976](https://github.com/KratosDataGod/KratosForge/pull/2976), [#3006](https://github.com/KratosDataGod/KratosForge/pull/3006), [#3057](https://github.com/KratosDataGod/KratosForge/pull/3057), [#3071](https://github.com/KratosDataGod/KratosForge/pull/3071), [#3087](https://github.com/KratosDataGod/KratosForge/pull/3087), [#3175](https://github.com/KratosDataGod/KratosForge/pull/3175), [#3235](https://github.com/KratosDataGod/KratosForge/pull/3235), [#3342](https://github.com/KratosDataGod/KratosForge/pull/3342), [#3419](https://github.com/KratosDataGod/KratosForge/pull/3419), [#3456](https://github.com/KratosDataGod/KratosForge/pull/3456)
- **Owning workstream:** Bring your own AI integration
- **Backlog:** [PB-095](PRODUCT_BACKLOG.md#pb-095), [PB-096](PRODUCT_BACKLOG.md#pb-096)
- **Recommended next action:** Finish the client checklist on Windows with a Fabric sign-in for each named AI tool (PB-096); HD-006 and HD-014 harden approvals and workspace limits

### FEAT-EXT-03

**Extensions.** Extension manifest, validators, templates and third-party commands in their own process.

- **Pillar and category:** Enterprise services; Extensibility, APIs, CLI, and MCP
- **Status:** Planned. **Verification:** Unverified.
- **Where people reach it:** None
- **Evidence:** doc: docs/git-integration-plan.md (Phase 4)
- **Owning workstream:** Git-native development
- **Backlog:** [PB-097](PRODUCT_BACKLOG.md#pb-097)
- **Recommended next action:** Owned by the Git-native program (FD-132..135).

### FEAT-EXT-04

**Debugger for notebooks.** Breakpoints on notebook line numbers, F5/F10/F11 stepping, variable history and watches in the notebook's own process. Pipelines have no debugger.

- **Pillar and category:** Local development; SQL, Python, and Notebook Development
- **Status:** Partially Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook line numbers, Variables pane, View tab
- **Evidence:** test: sidecar/tests/test_debugger.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_debugging.py (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/debugger.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Breakpoint paused a cell, Continue finished it; Variables pane)
- **Source:** `sidecar/fabric_desktop/debugger.py`, `app/ui/debugging.js`
- **Tests:** `sidecar/tests/test_debugger.py`, `sidecar/tests/test_debugging.py`, `app/tests/browser/debugger.test.cjs`
- **Docs:** [docs/notebooks.md](../notebooks.md)
- **Known limitations:** Notebooks only: pipelines have no breakpoints. Needs Run notebooks in their own process.
- **Pull requests and issues:** [#387](https://github.com/KratosDataGod/KratosForge/pull/387)
- **Owning workstream:** Prove
- **Backlog:** [PB-026](PRODUCT_BACKLOG.md#pb-026)
- **Recommended next action:** Implementation review of PR #387; decide whether pipeline runs need step-through.

### FEAT-SQL-03

**Fabric SQL dialect compatibility analyzer.** Checks a SQL script against Fabric SQL dialect profiles and reports what will and won't run, with an Unknown outcome when it can't tell.

- **Pillar and category:** Local development; SQL, Python, and Notebook Development
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** SQL page
- **Evidence:** test: sidecar/tests/test_sql_compat.py (passed in the 2026-10-17 refresh run at 9715e28); absent: app/tests/browser/*.test.cjs not run: Playwright is not installed here and CI does not run them (HD-052); code: sidecar/fabric_desktop/sqlcompat/analyzer.py; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Analyzer flags what the warehouse rejects)
- **Source:** `sidecar/fabric_desktop/sqlcompat/analyzer.py`, `sidecar/fabric_desktop/sqlcompat/profiles.py`, `sidecar/fabric_desktop/sqlcompat/rules.py`, `app/ui/sqleditor.js`
- **Tests:** `sidecar/tests/test_sql_compat.py`
- **Docs:** [docs/sql-compatibility.md](../sql-compatibility.md)
- **Pull requests and issues:** [#120](https://github.com/KratosDataGod/KratosForge/pull/120), [#1118](https://github.com/KratosDataGod/KratosForge/pull/1118)
- **Owning workstream:** SQL development sprint (SQL-002)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): its verdicts compared with a Fabric Warehouse run on a tenant (HD-054).

### FEAT-ADM-07

**Capacity of each environment.** Read-only list of the Fabric capacity each environment's workspace is on and whether it is running, on Optimize > Cost and savings and each environment card.

- **Pillar and category:** Enterprise services; Enterprise Administration and FinOps
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Optimize > Cost and savings; Data mesh > Environments
- **Evidence:** test: sidecar/tests/test_capacity.py (passed in the 2026-10-17 refresh run at 9715e28); doc: docs/finops/capacity.md (running is not the same as having room); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Capacity of each environment); report: verify-next20 run 942b1e3d00 on kf_tenant_test (automated steps passed live, nothing left behind; by-hand checks open (Critic 12-28))
- **Source:** `sidecar/fabric_desktop/capacity.py`, `sidecar/fabric_desktop/estate_service.py`, `app/ui/estate.js`
- **Tests:** `sidecar/tests/test_capacity.py`
- **Docs:** [docs/finops/capacity.md](../finops/capacity.md)
- **Pull requests and issues:** [#123](https://github.com/KratosDataGod/KratosForge/pull/123)
- **Owning workstream:** Administration and FinOps sprint (FINOPS-002)
- **Backlog:** [PB-088](PRODUCT_BACKLOG.md#pb-088)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): a check against a live tenant's capacities (PB-002).

### FEAT-LDE-01

**Local data projects.** A persistent DuckDB project on the PC over registered folders of CSV, JSON and Parquet files, with memory, thread and time limits, spill to disk and cancel.

- **Pillar and category:** Local development; Local Development and Execution
- **Status:** Implemented but Not Exposed. **Verification:** Partially Verified.
- **Where people reach it:** None yet (engine calls only)
- **Evidence:** test: sidecar/tests/test_local_data.py (passed in the 2026-10-17 refresh run at 9715e28); doc: docs/local-data.md (the screens come after the mockup is agreed); test: sidecar/tests/test_local_data.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: sidecar/tests/test_local_transform.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: sidecar/tests/test_sql_exec.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Local project over a copy of a OneLake table)
- **Source:** `sidecar/fabric_desktop/localdata/engine.py`, `sidecar/fabric_desktop/localdata/discovery.py`, `sidecar/fabric_desktop/localdata/projects.py`, `sidecar/fabric_desktop/localdata_service.py`
- **Tests:** `sidecar/tests/test_local_data.py`, `sidecar/tests/test_local_transform.py`, `sidecar/tests/test_sql_exec.py`
- **Docs:** [docs/local-data.md](../local-data.md), [docs/local-data-engine-plan.md](../local-data-engine-plan.md)
- **Pull requests and issues:** [#126](https://github.com/KratosDataGod/KratosForge/pull/126), [#620](https://github.com/KratosDataGod/KratosForge/pull/620), [#628](https://github.com/KratosDataGod/KratosForge/pull/628), [#631](https://github.com/KratosDataGod/KratosForge/pull/631), [#676](https://github.com/KratosDataGod/KratosForge/pull/676), [#691](https://github.com/KratosDataGod/KratosForge/pull/691), [#1583](https://github.com/KratosDataGod/KratosForge/pull/1583), [#1586](https://github.com/KratosDataGod/KratosForge/pull/1586), [#1588](https://github.com/KratosDataGod/KratosForge/pull/1588), [#1591](https://github.com/KratosDataGod/KratosForge/pull/1591), [#1598](https://github.com/KratosDataGod/KratosForge/pull/1598), [#1599](https://github.com/KratosDataGod/KratosForge/pull/1599), [#1602](https://github.com/KratosDataGod/KratosForge/pull/1602), [#1608](https://github.com/KratosDataGod/KratosForge/pull/1608), [#1610](https://github.com/KratosDataGod/KratosForge/pull/1610), [#1612](https://github.com/KratosDataGod/KratosForge/pull/1612), [#1616](https://github.com/KratosDataGod/KratosForge/pull/1616), [#1618](https://github.com/KratosDataGod/KratosForge/pull/1618), [#1620](https://github.com/KratosDataGod/KratosForge/pull/1620), [#1621](https://github.com/KratosDataGod/KratosForge/pull/1621), [#1623](https://github.com/KratosDataGod/KratosForge/pull/1623), [#1628](https://github.com/KratosDataGod/KratosForge/pull/1628), [#1629](https://github.com/KratosDataGod/KratosForge/pull/1629), [#1631](https://github.com/KratosDataGod/KratosForge/pull/1631), [#1639](https://github.com/KratosDataGod/KratosForge/pull/1639), [#1654](https://github.com/KratosDataGod/KratosForge/pull/1654), [#1686](https://github.com/KratosDataGod/KratosForge/pull/1686), [#1711](https://github.com/KratosDataGod/KratosForge/pull/1711), [#1712](https://github.com/KratosDataGod/KratosForge/pull/1712)
- **Owning workstream:** Local data engine and OneLake publishing (FD-LDE-001, FD-LDE-002)
- **Recommended next action:** local_query, local_explain, Delta writes and transformation steps are checked like a managed local run; screens still wait on the mockup.

### FEAT-ORC-07

**Fabric pipeline definitions on this PC.** Reads, checks and exports Fabric Data pipeline definitions (pipeline-content.json, getDefinition results or Git folders) without running anything.

- **Pillar and category:** Local development; Pipelines and Orchestration
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** fabric-desktop pipeline (CLI) and the external-tool capabilities; no screen
- **Evidence:** test: sidecar/tests/test_pipeline_definitions.py (passed in the 2026-10-17 refresh run at 9715e28); code: sidecar/fabric_desktop/cli.py pipeline command; report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Pipeline definition made, read back and re-exported)
- **Source:** `sidecar/fabric_desktop/orchestration/definition.py`, `sidecar/fabric_desktop/orchestration/expressions.py`, `sidecar/fabric_desktop/orchestration/validate.py`, `sidecar/fabric_desktop/pipeline_service.py`, `sidecar/fabric_desktop/cli.py`
- **Tests:** `sidecar/tests/test_pipeline_definitions.py`
- **Docs:** [docs/orchestration/pipeline-definitions.md](../orchestration/pipeline-definitions.md)
- **Pull requests and issues:** [#130](https://github.com/KratosDataGod/KratosForge/pull/130), [#686](https://github.com/KratosDataGod/KratosForge/pull/686)
- **Owning workstream:** Local Fabric pipeline execution (ORCH-001)
- **Recommended next action:** ORCH-002 activity registry, after Chris approves

### FEAT-NB-12

**Notebook import and export formats.** Import Fabric and Databricks notebook source and .dbc archives; export as .ipynb, Fabric source or Databricks source.

- **Pillar and category:** Local development; SQL, Python, and Notebook Development
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Home > Import; a notebook's Home tab > Export
- **Evidence:** test: sidecar/tests/test_notebook_formats.py (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/notebook-formats.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Export as .ipynb, Fabric and Databricks source; import back); report: verify-next20 run 942b1e3d00 on kf_tenant_test (automated steps passed live, nothing left behind; by-hand checks open (Critic 12-28))
- **Source:** `sidecar/fabric_desktop/notebook_formats.py`, `sidecar/fabric_desktop/notebook_formats_service.py`, `app/ui/notebook-formats.js`
- **Tests:** `sidecar/tests/test_notebook_formats.py`, `app/tests/browser/notebook-formats.test.cjs`
- **Docs:** [docs/notebook-import-export.md](../notebook-import-export.md)
- **Pull requests and issues:** [#350](https://github.com/KratosDataGod/KratosForge/pull/350), [#1053](https://github.com/KratosDataGod/KratosForge/pull/1053), [#1146](https://github.com/KratosDataGod/KratosForge/pull/1146), [#1242](https://github.com/KratosDataGod/KratosForge/pull/1242), [#1289](https://github.com/KratosDataGod/KratosForge/pull/1289)
- **Owning workstream:** Notebook development program
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-10): run on a tenant before the Preview tag comes off. #350 claimed no backlog item; the feature's review was done with PB-118 (Accepted).

### FEAT-NB-13

**Notebook folders.** Group notebooks into folders, move notebooks between them, rename and delete empty folders; publish names the item without its folder.

- **Pillar and category:** Local development; SQL, Python, and Notebook Development
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** All notebooks
- **Evidence:** test: sidecar/tests/test_notebook_folders.py (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/notebook-folders.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Folders)
- **Source:** `sidecar/fabric_desktop/notebook_folders.py`, `sidecar/fabric_desktop/notebook_folders_service.py`
- **Tests:** `sidecar/tests/test_notebook_folders.py`, `app/tests/browser/notebook-folders.test.cjs`
- **Docs:** [docs/notebook-folders.md](../notebook-folders.md)
- **Pull requests and issues:** [#444](https://github.com/KratosDataGod/KratosForge/pull/444)
- **Owning workstream:** Notebook development program
- **Recommended next action:** Implementation review of PR #444.

### FEAT-NB-14

**Notebook version history.** A version per save and named checkpoints, with Compare and Restore.

- **Pillar and category:** Local development; SQL, Python, and Notebook Development
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook ribbon > Versions
- **Evidence:** test: sidecar/tests/test_notebook_versions.py (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/notebook-versions.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Checkpoint, compare and restore)
- **Source:** `sidecar/fabric_desktop/notebook_versions.py`, `sidecar/fabric_desktop/notebook_versions_service.py`, `app/ui/notebook-versions.js`
- **Tests:** `sidecar/tests/test_notebook_versions.py`, `app/tests/browser/notebook-versions.test.cjs`
- **Docs:** [docs/notebook-versions.md](../notebook-versions.md)
- **Pull requests and issues:** [#346](https://github.com/KratosDataGod/KratosForge/pull/346), [#461](https://github.com/KratosDataGod/KratosForge/pull/461), [#650](https://github.com/KratosDataGod/KratosForge/pull/650)
- **Owning workstream:** Notebook development program
- **Recommended next action:** Implementation review of PR #346, #461.

### FEAT-NB-15

**Notebook comments.** Comment threads on a cell or lines of its code, with replies, resolve and a Comments panel, kept in the notebook file.

- **Pillar and category:** Local development; SQL, Python, and Notebook Development
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook cells and the Comments panel
- **Evidence:** test: sidecar/tests/test_notebook_comments.py (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/notebook-comments.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Comment on a cell, then resolved)
- **Source:** `sidecar/fabric_desktop/comments_service.py`, `app/ui/notebook-comments.js`
- **Tests:** `sidecar/tests/test_notebook_comments.py`, `app/tests/browser/notebook-comments.test.cjs`
- **Docs:** [docs/notebook-comments.md](../notebook-comments.md)
- **Pull requests and issues:** [#388](https://github.com/KratosDataGod/KratosForge/pull/388)
- **Owning workstream:** Notebook development program
- **Recommended next action:** Implementation review of PR #388.

### FEAT-NB-16

**Notebook resources.** Files kept beside a notebook and read as builtin/<file>, like Fabric's built-in resources.

- **Pillar and category:** Local development; SQL, Python, and Notebook Development
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook > Resources
- **Evidence:** test: sidecar/tests/test_notebook_resources.py (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/notebook-resources.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Resource added and used with %run -b)
- **Source:** `sidecar/fabric_desktop/notebook_resources.py`, `sidecar/fabric_desktop/notebook_resources_service.py`, `app/ui/nbresources.js`
- **Tests:** `sidecar/tests/test_notebook_resources.py`, `app/tests/browser/notebook-resources.test.cjs`
- **Docs:** [docs/notebook-resources.md](../notebook-resources.md)
- **Pull requests and issues:** [#376](https://github.com/KratosDataGod/KratosForge/pull/376)
- **Owning workstream:** Notebook development program
- **Recommended next action:** Implementation review of PR #376.

### FEAT-NB-17

**Notebook files and editing Fabric notebooks on this PC.** Search inside notebooks, open a notebook file, save a copy, delete and restore, and edit a Fabric notebook item on this PC.

- **Pillar and category:** Local development; SQL, Python, and Notebook Development
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** All notebooks; Workspaces item preview > Edit on this PC
- **Evidence:** test: sidecar/tests/test_notebook_files.py (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/notebook-files.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/notebook-disk-change.test.cjs (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: sidecar/tests/test_notebook_versions.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Fabric notebook opened, copied, deleted and restored); report: verify-next20 run 942b1e3d00 on kf_tenant_test (automated steps passed live, nothing left behind; by-hand checks open (Critic 12-28))
- **Source:** `sidecar/fabric_desktop/notebook_files.py`, `sidecar/fabric_desktop/notebook_files_service.py`, `app/ui/notebook-files.js`
- **Tests:** `sidecar/tests/test_notebook_files.py`, `app/tests/browser/notebook-files.test.cjs`, `app/tests/browser/notebook-disk-change.test.cjs`, `sidecar/tests/test_notebook_versions.py`
- **Docs:** [docs/notebook-files.md](../notebook-files.md)
- **Known limitations:** Edits made in another program while the notebook is open are kept: the app never saves over them (#650); VS Code integration builds on this.
- **Pull requests and issues:** [#320](https://github.com/KratosDataGod/KratosForge/pull/320), [#650](https://github.com/KratosDataGod/KratosForge/pull/650)
- **Owning workstream:** Notebook development program
- **Recommended next action:** Run on a tenant before the Preview tag comes off, and the PB-109 implementation review when that item moves to In review. #320 claimed notebook program ids, not a backlog item.

### FEAT-NB-18

**Notebook cell editing.** Select several cells to run, copy, merge, freeze or delete; run selected text; collapse heading sections, cell titles and tags; find and replace across cells; drag tables and files into cells.

- **Pillar and category:** Local development; Developer Experience and Productivity
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook editor
- **Evidence:** test: app/tests/browser/notebook-select.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/notebook-cells.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/notebook-find.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/notebook-drag.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/notebook-folded.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Cells added, edited, run and moved between modes)
- **Source:** `app/ui/nbselect.js`, `app/ui/nbcells.js`, `app/ui/nbfind.js`, `app/ui/nbdrag.js`
- **Tests:** `app/tests/browser/notebook-select.test.cjs`, `app/tests/browser/notebook-cells.test.cjs`, `app/tests/browser/notebook-find.test.cjs`, `app/tests/browser/notebook-drag.test.cjs`, `app/tests/browser/notebook-folded.test.cjs`
- **Docs:** [docs/notebook-editor/select-and-run-parts.md](../notebook-editor/select-and-run-parts.md), [docs/notebook-editor/organise-cells.md](../notebook-editor/organise-cells.md), [docs/notebook-editor/find-and-replace.md](../notebook-editor/find-and-replace.md), [docs/notebook-editor/load-data-items.md](../notebook-editor/load-data-items.md)
- **Pull requests and issues:** [#338](https://github.com/KratosDataGod/KratosForge/pull/338), [#347](https://github.com/KratosDataGod/KratosForge/pull/347), [#383](https://github.com/KratosDataGod/KratosForge/pull/383), [#390](https://github.com/KratosDataGod/KratosForge/pull/390), [#473](https://github.com/KratosDataGod/KratosForge/pull/473), [#776](https://github.com/KratosDataGod/KratosForge/pull/776), [#790](https://github.com/KratosDataGod/KratosForge/pull/790)
- **Owning workstream:** Notebook editor
- **Recommended next action:** Implementation review of PR #338, #347, #383, #390, #473.

### FEAT-NB-19

**Notebook IntelliSense.** Hover docs, signature help, docs in autocomplete and syntax errors as you type, from the notebook's own kernel.

- **Pillar and category:** Local development; Developer Experience and Productivity
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook code cells
- **Evidence:** test: sidecar/tests/test_intellisense.py (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/notebook-intellisense.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Completion with signature docs)
- **Source:** `sidecar/fabric_desktop/intellisense.py`, `app/ui/nbintel.js`
- **Tests:** `sidecar/tests/test_intellisense.py`, `app/tests/browser/notebook-intellisense.test.cjs`
- **Docs:** [docs/notebook-editor/intellisense.md](../notebook-editor/intellisense.md)
- **Pull requests and issues:** [#354](https://github.com/KratosDataGod/KratosForge/pull/354)
- **Owning workstream:** Notebook editor
- **Recommended next action:** Implementation review of PR #354.

### FEAT-NB-20

**Format code in notebooks.** Format a cell or the whole notebook: Python in Black's style with ruff, and %%sql and %%tsql cells as Format SQL lays them out.

- **Pillar and category:** Local development; Developer Experience and Productivity
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook: Format button on each code cell; Edit and Home tabs > Format notebook; cell ··· menu > Format cell
- **Evidence:** test: sidecar/tests/test_code_format.py (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/notebook-format.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Format rewrote a cell)
- **Source:** `sidecar/fabric_desktop/code_format.py`, `app/ui/nbformat.js`
- **Tests:** `sidecar/tests/test_code_format.py`, `app/tests/browser/notebook-format.test.cjs`
- **Docs:** [docs/notebook-editor/format-code.md](../notebook-editor/format-code.md)
- **Pull requests and issues:** [#470](https://github.com/KratosDataGod/KratosForge/pull/470), [#486](https://github.com/KratosDataGod/KratosForge/pull/486), [#491](https://github.com/KratosDataGod/KratosForge/pull/491), [#2578](https://github.com/KratosDataGod/KratosForge/pull/2578)
- **Owning workstream:** Notebook editor
- **Recommended next action:** Implementation review of PR #470, #486, #491.

### FEAT-NB-21

**Notebook environments.** Extra Python packages per notebook, installed with pip after a confirm; the app's own packages always win; Spark packages are refused.

- **Pillar and category:** Local development; Local Development and Execution
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook status bar > Environment
- **Evidence:** test: sidecar/tests/test_environments.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_environment_isolation.py (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/environments.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Environment with a PyPI package attached); report: verify-next20 run 942b1e3d00 on kf_tenant_test (automated steps passed live, nothing left behind; by-hand checks open (Critic 12-28); env-drift (FAB-09) not run)
- **Source:** `sidecar/fabric_desktop/environments.py`, `sidecar/fabric_desktop/environment_service.py`, `app/ui/nbenv.js`
- **Tests:** `sidecar/tests/test_environments.py`, `sidecar/tests/test_environment_isolation.py`, `app/tests/browser/environments.test.cjs`
- **Docs:** [docs/notebooks.md](../notebooks.md)
- **Known limitations:** Not published with the notebook: in Fabric, attach a Fabric Environment with the same packages.
- **Pull requests and issues:** [#421](https://github.com/KratosDataGod/KratosForge/pull/421), [#539](https://github.com/KratosDataGod/KratosForge/pull/539), [#1481](https://github.com/KratosDataGod/KratosForge/pull/1481), [#1765](https://github.com/KratosDataGod/KratosForge/pull/1765)
- **Owning workstream:** Notebook runtime
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-10): run on a tenant before the Preview tag comes off. #421 and #539 claimed no backlog item, so no implementation review is owed.

### FEAT-NB-22

**Notebook sessions.** A session per notebook, several running at once, with limits in Settings; notebooks can share one session like Fabric's high-concurrency mode.

- **Pillar and category:** Local development; Local Development and Execution
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook status bar > Sessions
- **Evidence:** test: sidecar/tests/test_kernel_sessions.py (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/sessions.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_shared_sessions.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Sessions of two notebooks); report: verify-next20 run 942b1e3d00 on kf_tenant_test (automated steps passed live, nothing left behind; by-hand checks open (Critic 12-28))
- **Source:** `sidecar/fabric_desktop/kernel_sessions.py`, `app/ui/sessions.js`
- **Tests:** `sidecar/tests/test_kernel_sessions.py`, `app/tests/browser/sessions.test.cjs`, `sidecar/tests/test_shared_sessions.py`
- **Docs:** [docs/notebooks.md](../notebooks.md)
- **Pull requests and issues:** [#379](https://github.com/KratosDataGod/KratosForge/pull/379), [#464](https://github.com/KratosDataGod/KratosForge/pull/464), [#490](https://github.com/KratosDataGod/KratosForge/pull/490), [#561](https://github.com/KratosDataGod/KratosForge/pull/561)
- **Owning workstream:** Notebook runtime
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-10): run on a tenant before the Preview tag comes off. #561 claimed no backlog item, so no implementation review is owed.

### FEAT-NB-23

**Run the last cell on Fabric.** Run every cell on this PC, then the last cell on Fabric Spark, so tables are V-Ordered for Direct Lake.

- **Pillar and category:** Local development; Fabric Integration and Deployment
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook cell ⋯ menu > Run on Fabric (Spark)
- **Evidence:** test: sidecar/tests/test_fabric_step.py (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/fabric-step.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_fabric_step.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: app/tests/browser/fabric-step.test.cjs (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Last cell ran in Fabric)
- **Source:** `sidecar/fabric_desktop/fabric_step.py`, `app/ui/fabricstep.js`
- **Tests:** `sidecar/tests/test_fabric_step.py`, `app/tests/browser/fabric-step.test.cjs`
- **Docs:** [docs/notebook-fabric-step.md](../notebook-fabric-step.md)
- **Known limitations:** Not yet run on a tenant: the Fabric half is tested against a faked Fabric.
- **Pull requests and issues:** [#550](https://github.com/KratosDataGod/KratosForge/pull/550), [#570](https://github.com/KratosDataGod/KratosForge/pull/570), [#577](https://github.com/KratosDataGod/KratosForge/pull/577), [#584](https://github.com/KratosDataGod/KratosForge/pull/584), [#762](https://github.com/KratosDataGod/KratosForge/pull/762), [#779](https://github.com/KratosDataGod/KratosForge/pull/779)
- **Owning workstream:** Notebook runtime
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): the Fabric step on a tenant before Preview comes off.

### FEAT-NB-24

**Validate a notebook.** Code checks, a clean run from the top with sandboxed writes, and Clean up for imports, spacing and suggestions.

- **Pillar and category:** Local development; Reliability, Testing, and Performance
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook ribbon > Validate
- **Evidence:** test: sidecar/tests/test_validate.py (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/validate.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Validate names the reads and writes); report: verify-next20 run 942b1e3d00 on kf_tenant_test (automated steps passed live, nothing left behind; by-hand checks open (Critic 12-28))
- **Source:** `sidecar/fabric_desktop/validate.py`, `sidecar/fabric_desktop/validate_service.py`, `app/ui/validate.js`
- **Tests:** `sidecar/tests/test_validate.py`, `app/tests/browser/validate.test.cjs`
- **Docs:** [docs/validate-notebook.md](../validate-notebook.md)
- **Pull requests and issues:** [#282](https://github.com/KratosDataGod/KratosForge/pull/282), [#762](https://github.com/KratosDataGod/KratosForge/pull/762)
- **Owning workstream:** Prove
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-10): run on a tenant before the Preview tag comes off. #282 claimed no backlog item, so no implementation review is owed.

### FEAT-NB-25

**Rich notebook outputs and charts.** displayHTML and IPython display (with display handles), matplotlib, plotly, bokeh, seaborn and Altair in the cell, several charts per result, the chart builder, result downloads, Data Wrangler and ipywidgets, with per-cell output caps.

- **Pillar and category:** Local development; SQL, Python, and Notebook Development
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook cell output
- **Evidence:** test: sidecar/tests/test_rich_outputs.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_chart_libraries.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_display_handles.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_ipywidgets.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_wrangler.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_outputs_hardening.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_output_cap.py (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/altair.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/ipywidgets.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/several-charts.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/result-viewer.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/plotly.test.cjs (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): display() table and a chart)
- **Source:** `sidecar/fabric_desktop/ipython_display.py`, `sidecar/fabric_desktop/chart_output.py`, `sidecar/fabric_desktop/widgets.py`, `sidecar/fabric_desktop/wrangler.py`, `app/ui/charts.js`, `app/ui/ipywidgets.js`, `app/ui/wrangler.js`
- **Tests:** `sidecar/tests/test_rich_outputs.py`, `sidecar/tests/test_chart_libraries.py`, `sidecar/tests/test_display_handles.py`, `sidecar/tests/test_ipywidgets.py`, `sidecar/tests/test_wrangler.py`, `sidecar/tests/test_outputs_hardening.py`, `sidecar/tests/test_output_cap.py`, `app/tests/browser/altair.test.cjs`, `app/tests/browser/ipywidgets.test.cjs`, `app/tests/browser/several-charts.test.cjs`, `app/tests/browser/result-viewer.test.cjs`, `app/tests/browser/plotly.test.cjs`
- **Docs:** [docs/notebooks.md](../notebooks.md)
- **Known limitations:** Altair, ipywidgets, Data Wrangler, the chart builder, result downloads and several charts per result carry Preview tags.
- **Pull requests and issues:** [#385](https://github.com/KratosDataGod/KratosForge/pull/385), [#386](https://github.com/KratosDataGod/KratosForge/pull/386), [#427](https://github.com/KratosDataGod/KratosForge/pull/427), [#430](https://github.com/KratosDataGod/KratosForge/pull/430), [#448](https://github.com/KratosDataGod/KratosForge/pull/448), [#472](https://github.com/KratosDataGod/KratosForge/pull/472), [#479](https://github.com/KratosDataGod/KratosForge/pull/479), [#490](https://github.com/KratosDataGod/KratosForge/pull/490), [#546](https://github.com/KratosDataGod/KratosForge/pull/546), [#552](https://github.com/KratosDataGod/KratosForge/pull/552), [#632](https://github.com/KratosDataGod/KratosForge/pull/632)
- **Owning workstream:** Notebook outputs
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-10): run on a tenant before the Preview tag comes off. #385 to #552 claimed no backlog item, so no implementation review is owed.

### FEAT-NB-26

**Databricks notebooks on this PC.** dbutils (fs, notebook, widgets, secrets from Azure Key Vault, jobs.taskValues, library, data) so Databricks notebooks run here where the same thing exists.

- **Pillar and category:** Local development; Local Development and Execution
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook cells
- **Evidence:** test: sidecar/tests/test_dbutils.py (passed in the 2026-10-22 refresh run at be3e45b); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Databricks notebook APIs on this PC)
- **Source:** `sidecar/fabric_desktop/dbutils_local.py`
- **Tests:** `sidecar/tests/test_dbutils.py`
- **Docs:** [docs/notebooks.md](../notebooks.md)
- **Known limitations:** dbfs:/, /dbfs/ and /Volumes/ paths can't be reached from this PC. Databricks-backed secret scopes can't be read.
- **Pull requests and issues:** [#371](https://github.com/KratosDataGod/KratosForge/pull/371), [#1053](https://github.com/KratosDataGod/KratosForge/pull/1053), [#1104](https://github.com/KratosDataGod/KratosForge/pull/1104), [#1106](https://github.com/KratosDataGod/KratosForge/pull/1106), [#1144](https://github.com/KratosDataGod/KratosForge/pull/1144), [#1145](https://github.com/KratosDataGod/KratosForge/pull/1145), [#1146](https://github.com/KratosDataGod/KratosForge/pull/1146), [#1180](https://github.com/KratosDataGod/KratosForge/pull/1180), [#1443](https://github.com/KratosDataGod/KratosForge/pull/1443), [#1746](https://github.com/KratosDataGod/KratosForge/pull/1746)
- **Owning workstream:** Fabric and Databricks unified development
- **Recommended next action:** Implementation review of PR #371.

### FEAT-ORC-08

**Running pipelines on this PC.** Runs a Fabric pipeline's control flow on the PC (dependencies, conditions, loops, variables, failure handling, child pipelines); Lookup and Get Metadata read a lakehouse and Script runs through the SQL runner; Create > Pipeline, the Pipelines page, a Run dialog and run view, and runs in Monitor > Runs. Starts no Fabric job.

- **Pillar and category:** Local development; Pipelines and Orchestration
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Create > Pipeline, Pipelines page, Monitor > Runs
- **Evidence:** test: sidecar/tests/test_pipeline_runs.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_pipeline_notebooks.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_pipeline_runs.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: app/tests/browser/pipelines-page.test.cjs (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: app/tests/browser/pipeline-runs.test.cjs (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: sidecar/tests/test_pipeline_script.py (daily check 2026-10-25 at 5ae85e5: engine test files passed here (137 tests); browser test files run by CI on main); test: sidecar/tests/test_pipeline_schedules.py (product check 2026-10-26 23:42 at 73c4ae4: test file named by the merged PR; CI on main runs it); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Local pipeline read OneLake with no Fabric job); report: verify-next20 run 942b1e3d00 on kf_tenant_test (automated steps passed live, nothing left behind; by-hand checks open (Critic 12-28))
- **Source:** `sidecar/fabric_desktop/orchestration/runner.py`, `sidecar/fabric_desktop/orchestration/runs.py`, `sidecar/fabric_desktop/pipeline_notebooks.py`, `app/ui/pipelines.js`, `app/ui/pipeline-runs.js`, `sidecar/fabric_desktop/pipeline_service.py`
- **Tests:** `sidecar/tests/test_pipeline_runs.py`, `sidecar/tests/test_pipeline_notebooks.py`, `app/tests/browser/pipelines-page.test.cjs`, `app/tests/browser/pipeline-runs.test.cjs`, `sidecar/tests/test_pipeline_script.py`, `sidecar/tests/test_pipeline_schedules.py`
- **Docs:** [docs/orchestration/local-runs.md](../orchestration/local-runs.md)
- **Known limitations:** Not yet compared with a run in Fabric (verified_against_fabric: false). Copy data runs only in Fabric until P5. Lookup, Get Metadata, Script and notebook steps read or write OneLake, which uses capacity.
- **Pull requests and issues:** [#218](https://github.com/KratosDataGod/KratosForge/pull/218), [#319](https://github.com/KratosDataGod/KratosForge/pull/319), [#559](https://github.com/KratosDataGod/KratosForge/pull/559), [#563](https://github.com/KratosDataGod/KratosForge/pull/563), [#568](https://github.com/KratosDataGod/KratosForge/pull/568), [#578](https://github.com/KratosDataGod/KratosForge/pull/578), [#579](https://github.com/KratosDataGod/KratosForge/pull/579), [#606](https://github.com/KratosDataGod/KratosForge/pull/606), [#657](https://github.com/KratosDataGod/KratosForge/pull/657), [#663](https://github.com/KratosDataGod/KratosForge/pull/663), [#675](https://github.com/KratosDataGod/KratosForge/pull/675), [#684](https://github.com/KratosDataGod/KratosForge/pull/684), [#686](https://github.com/KratosDataGod/KratosForge/pull/686), [#791](https://github.com/KratosDataGod/KratosForge/pull/791), [#1250](https://github.com/KratosDataGod/KratosForge/pull/1250), [#1251](https://github.com/KratosDataGod/KratosForge/pull/1251), [#1256](https://github.com/KratosDataGod/KratosForge/pull/1256), [#1333](https://github.com/KratosDataGod/KratosForge/pull/1333), [#1382](https://github.com/KratosDataGod/KratosForge/pull/1382), [#1383](https://github.com/KratosDataGod/KratosForge/pull/1383), [#1399](https://github.com/KratosDataGod/KratosForge/pull/1399), [#1451](https://github.com/KratosDataGod/KratosForge/pull/1451), [#1936](https://github.com/KratosDataGod/KratosForge/pull/1936), [#1965](https://github.com/KratosDataGod/KratosForge/pull/1965), [#2041](https://github.com/KratosDataGod/KratosForge/pull/2041), [#2042](https://github.com/KratosDataGod/KratosForge/pull/2042), [#2043](https://github.com/KratosDataGod/KratosForge/pull/2043), [#2183](https://github.com/KratosDataGod/KratosForge/pull/2183), [#2214](https://github.com/KratosDataGod/KratosForge/pull/2214), [#4224](https://github.com/KratosDataGod/KratosForge/pull/4224), [#4231](https://github.com/KratosDataGod/KratosForge/pull/4231), [#4256](https://github.com/KratosDataGod/KratosForge/pull/4256)
- **Owning workstream:** Local Fabric pipeline execution (ORCH-004)
- **Backlog:** [PB-037](PRODUCT_BACKLOG.md#pb-037)
- **Recommended next action:** P6 PC schedules for pipelines merged (#791); P5 Copy data and P7 rerun from failure need Chris's go.

### FEAT-ORC-09

**Pipeline activity compatibility registry.** A versioned registry of Data Factory activity types saying which run on this PC, are only checked, or run only in Fabric.

- **Pillar and category:** Local development; Pipelines and Orchestration
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** fabric-desktop pipeline (CLI); no screen
- **Evidence:** test: sidecar/tests/test_activity_registry.py (passed in the 2026-10-22 refresh run at be3e45b); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Activities of a pipeline read from Fabric classified)
- **Source:** `sidecar/fabric_desktop/orchestration/registry.py`
- **Tests:** `sidecar/tests/test_activity_registry.py`
- **Docs:** [docs/orchestration/activity-registry.md](../orchestration/activity-registry.md)
- **Pull requests and issues:** [#150](https://github.com/KratosDataGod/KratosForge/pull/150), [#563](https://github.com/KratosDataGod/KratosForge/pull/563), [#568](https://github.com/KratosDataGod/KratosForge/pull/568), [#1120](https://github.com/KratosDataGod/KratosForge/pull/1120)
- **Owning workstream:** Local Fabric pipeline execution (ORCH-002)
- **Backlog:** [PB-036](PRODUCT_BACKLOG.md#pb-036)
- **Recommended next action:** Registry v7 on main; review with ORC-08.

### FEAT-ADM-08

**Risk check before a run.** Pass, warning, blocked or unknown before a capacity-spending run, with evidence for each finding; a check that can't run asks with its reason instead of going ahead silently. Advice only, never blocks.

- **Pillar and category:** Enterprise services; Enterprise Administration and FinOps
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Run in Fabric and Data mesh deploy confirms; Settings
- **Evidence:** test: sidecar/tests/test_risk.py (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/risk.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_risk.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: app/tests/browser/risk.test.cjs (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Risk check with evidence before a Fabric run); report: verify-next20 run 942b1e3d00 on kf_tenant_test (automated steps passed live, nothing left behind; by-hand checks open (Critic 12-28))
- **Source:** `sidecar/fabric_desktop/risk.py`, `sidecar/fabric_desktop/risk_service.py`, `app/ui/risk.js`
- **Tests:** `sidecar/tests/test_risk.py`, `app/tests/browser/risk.test.cjs`
- **Docs:** [docs/finops/risk-check.md](../finops/risk-check.md)
- **Pull requests and issues:** [#167](https://github.com/KratosDataGod/KratosForge/pull/167), [#459](https://github.com/KratosDataGod/KratosForge/pull/459), [#462](https://github.com/KratosDataGod/KratosForge/pull/462), [#584](https://github.com/KratosDataGod/KratosForge/pull/584), [#589](https://github.com/KratosDataGod/KratosForge/pull/589)
- **Owning workstream:** Administration and FinOps (FINOPS-005)
- **Backlog:** [PB-090](PRODUCT_BACKLOG.md#pb-090)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): the risk check on a tenant before the Preview tag comes off.

### FEAT-ADM-09

**Where to run a notebook (placement advice).** Advice on running a notebook on this PC or in Fabric, with the evidence behind it.

- **Pillar and category:** Enterprise services; Enterprise Administration and FinOps
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** MCP and local API tool fabric_desktop_placement_advice (read only); no screen yet
- **Evidence:** test: sidecar/tests/test_advisor.py (passed in the 2026-10-22 refresh run at be3e45b); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): After a proof: run it on this PC, with the measured speed-up)
- **Source:** `sidecar/fabric_desktop/advisor.py`
- **Tests:** `sidecar/tests/test_advisor.py`
- **Docs:** [docs/finops/placement-advice.md](../finops/placement-advice.md)
- **Pull requests and issues:** [#276](https://github.com/KratosDataGod/KratosForge/pull/276)
- **Owning workstream:** Administration and FinOps (FINOPS-005)
- **Backlog:** [PB-017](PRODUCT_BACKLOG.md#pb-017)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-10): run on a tenant before the Preview tag comes off. #276's review was done with PB-017 (Accepted).

### FEAT-ADM-10

**Measured usage import.** Measured CU from a Capacity Metrics app export, matched to this app's runs beside their estimates, with billed CU hours.

- **Pillar and category:** Enterprise services; Enterprise Administration and FinOps
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Optimize > Cost and savings
- **Evidence:** test: sidecar/tests/test_usage_import.py (passed in the 2026-10-22 refresh run at be3e45b)
- **Source:** `sidecar/fabric_desktop/usage_service.py`, `sidecar/fabric_desktop/usage`
- **Tests:** `sidecar/tests/test_usage_import.py`
- **Docs:** [docs/finops/usage-import.md](../finops/usage-import.md)
- **Pull requests and issues:** [#153](https://github.com/KratosDataGod/KratosForge/pull/153), [#1421](https://github.com/KratosDataGod/KratosForge/pull/1421), [#1461](https://github.com/KratosDataGod/KratosForge/pull/1461), [#1501](https://github.com/KratosDataGod/KratosForge/pull/1501), [#1504](https://github.com/KratosDataGod/KratosForge/pull/1504), [#1560](https://github.com/KratosDataGod/KratosForge/pull/1560)
- **Owning workstream:** Administration and FinOps (FINOPS-003)
- **Backlog:** [PB-089](PRODUCT_BACKLOG.md#pb-089)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-10): run on a tenant before the Preview tag comes off. #153's review was done with PB-089 (Accepted).

### FEAT-ADM-11

**Optimize and the central lakehouse.** One central lakehouse (FabricDesktop_Central) for every installation: opportunities, local run records, access and incident caches, with roles changed only through central_restrict.

- **Pillar and category:** Enterprise services; Enterprise Administration and FinOps
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Optimize
- **Evidence:** test: sidecar/tests/test_optimize_service.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_optimize_setup.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_optimize_roles.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_optimize_shared.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_optimize_local_runs.py (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/optimize.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/settings-history.test.cjs (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Central lakehouse made and connected; limiting who reads it (flow 16) showed the change, waited for a confirm, and Fabric's roles matched)
- **Source:** `sidecar/fabric_desktop/optimize`, `sidecar/fabric_desktop/optimize_service.py`, `app/ui/optimize.js`
- **Tests:** `sidecar/tests/test_optimize_service.py`, `sidecar/tests/test_optimize_setup.py`, `sidecar/tests/test_optimize_roles.py`, `sidecar/tests/test_optimize_shared.py`, `sidecar/tests/test_optimize_local_runs.py`, `app/tests/browser/optimize.test.cjs`, `app/tests/browser/settings-history.test.cjs`
- **Docs:** [docs/optimize/README.md](../optimize/README.md)
- **Known limitations:** Not a security boundary: anyone with access to the lakehouse can read it. Not yet set up on a tenant.
- **Pull requests and issues:** [#186](https://github.com/KratosDataGod/KratosForge/pull/186), [#228](https://github.com/KratosDataGod/KratosForge/pull/228), [#262](https://github.com/KratosDataGod/KratosForge/pull/262), [#349](https://github.com/KratosDataGod/KratosForge/pull/349), [#613](https://github.com/KratosDataGod/KratosForge/pull/613), [#1472](https://github.com/KratosDataGod/KratosForge/pull/1472), [#1833](https://github.com/KratosDataGod/KratosForge/pull/1833), [#1834](https://github.com/KratosDataGod/KratosForge/pull/1834), [#2040](https://github.com/KratosDataGod/KratosForge/pull/2040), [#2941](https://github.com/KratosDataGod/KratosForge/pull/2941), [#2957](https://github.com/KratosDataGod/KratosForge/pull/2957), [#2962](https://github.com/KratosDataGod/KratosForge/pull/2962), [#2969](https://github.com/KratosDataGod/KratosForge/pull/2969), [#2977](https://github.com/KratosDataGod/KratosForge/pull/2977), [#2986](https://github.com/KratosDataGod/KratosForge/pull/2986), [#2990](https://github.com/KratosDataGod/KratosForge/pull/2990), [#2998](https://github.com/KratosDataGod/KratosForge/pull/2998), [#3010](https://github.com/KratosDataGod/KratosForge/pull/3010), [#3013](https://github.com/KratosDataGod/KratosForge/pull/3013), [#3066](https://github.com/KratosDataGod/KratosForge/pull/3066), [#3083](https://github.com/KratosDataGod/KratosForge/pull/3083), [#3085](https://github.com/KratosDataGod/KratosForge/pull/3085), [#3096](https://github.com/KratosDataGod/KratosForge/pull/3096), [#3098](https://github.com/KratosDataGod/KratosForge/pull/3098), [#3105](https://github.com/KratosDataGod/KratosForge/pull/3105), [#3155](https://github.com/KratosDataGod/KratosForge/pull/3155), [#3162](https://github.com/KratosDataGod/KratosForge/pull/3162), [#3165](https://github.com/KratosDataGod/KratosForge/pull/3165), [#3212](https://github.com/KratosDataGod/KratosForge/pull/3212), [#3222](https://github.com/KratosDataGod/KratosForge/pull/3222), [#3227](https://github.com/KratosDataGod/KratosForge/pull/3227), [#3264](https://github.com/KratosDataGod/KratosForge/pull/3264), [#3275](https://github.com/KratosDataGod/KratosForge/pull/3275), [#3305](https://github.com/KratosDataGod/KratosForge/pull/3305), [#3317](https://github.com/KratosDataGod/KratosForge/pull/3317), [#3367](https://github.com/KratosDataGod/KratosForge/pull/3367), [#3376](https://github.com/KratosDataGod/KratosForge/pull/3376), [#3389](https://github.com/KratosDataGod/KratosForge/pull/3389), [#3394](https://github.com/KratosDataGod/KratosForge/pull/3394), [#3417](https://github.com/KratosDataGod/KratosForge/pull/3417), [#3425](https://github.com/KratosDataGod/KratosForge/pull/3425), [#3448](https://github.com/KratosDataGod/KratosForge/pull/3448), [#3475](https://github.com/KratosDataGod/KratosForge/pull/3475), [#3494](https://github.com/KratosDataGod/KratosForge/pull/3494), [#3514](https://github.com/KratosDataGod/KratosForge/pull/3514), [#3524](https://github.com/KratosDataGod/KratosForge/pull/3524), [#3530](https://github.com/KratosDataGod/KratosForge/pull/3530), [#3627](https://github.com/KratosDataGod/KratosForge/pull/3627), [#3639](https://github.com/KratosDataGod/KratosForge/pull/3639), [#3686](https://github.com/KratosDataGod/KratosForge/pull/3686), [#3699](https://github.com/KratosDataGod/KratosForge/pull/3699), [#3709](https://github.com/KratosDataGod/KratosForge/pull/3709), [#3719](https://github.com/KratosDataGod/KratosForge/pull/3719), [#3723](https://github.com/KratosDataGod/KratosForge/pull/3723)
- **Owning workstream:** Optimize central lakehouse (PB-104)
- **Backlog:** [PB-104](PRODUCT_BACKLOG.md#pb-104)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): Optimize's central lakehouse set up on a tenant.

### FEAT-DEV-01

**Profile.** A private record of verified work, levels and achievements, and a review-ready professional report.

- **Pillar and category:** Local development; Developer Experience and Productivity
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Account menu > Profile
- **Evidence:** test: sidecar/tests/test_profile.py (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/profile.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/profile.test.cjs (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Profile with accomplishments from proofs)
- **Source:** `app/ui/profile.js`
- **Tests:** `sidecar/tests/test_profile.py`, `app/tests/browser/profile.test.cjs`
- **Docs:** [docs/profile.md](../profile.md)
- **Pull requests and issues:** [#327](https://github.com/KratosDataGod/KratosForge/pull/327), [#598](https://github.com/KratosDataGod/KratosForge/pull/598), [#1186](https://github.com/KratosDataGod/KratosForge/pull/1186), [#1464](https://github.com/KratosDataGod/KratosForge/pull/1464), [#1513](https://github.com/KratosDataGod/KratosForge/pull/1513), [#1722](https://github.com/KratosDataGod/KratosForge/pull/1722), [#2206](https://github.com/KratosDataGod/KratosForge/pull/2206), [#2934](https://github.com/KratosDataGod/KratosForge/pull/2934), [#2955](https://github.com/KratosDataGod/KratosForge/pull/2955), [#3229](https://github.com/KratosDataGod/KratosForge/pull/3229), [#3277](https://github.com/KratosDataGod/KratosForge/pull/3277), [#3401](https://github.com/KratosDataGod/KratosForge/pull/3401), [#3438](https://github.com/KratosDataGod/KratosForge/pull/3438), [#3633](https://github.com/KratosDataGod/KratosForge/pull/3633), [#3646](https://github.com/KratosDataGod/KratosForge/pull/3646)
- **Owning workstream:** Developer profile
- **Recommended next action:** Proof Forged from Prove, Journey and Achievements tabs (KF-DX-002); implementation review of #598.

### FEAT-DEV-02

**Motion and effects.** Four visual intensity levels (0 to 3) for the forge, wolf and ember effects on notebooks, SQL, Fabric runs, pipelines, data mesh runs, saves and deploys, with panel transitions; reduced motion and load drop honored; Achievement Reveal off by default.

- **Pillar and category:** Local development; Developer Experience and Productivity
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Settings > Motion and effects
- **Evidence:** test: app/tests/browser/forge-animations.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/motion-effects.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); test: app/tests/browser/forge-animations.test.cjs (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: app/tests/browser/cooling-spark.test.cjs (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: app/tests/browser/pipeline-flow.test.cjs (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Effects previewed from Settings and Ctrl+K)
- **Source:** `app/ui/motion.js`
- **Tests:** `app/tests/browser/forge-animations.test.cjs`, `app/tests/browser/motion-effects.test.cjs`
- **Docs:** [docs/forge-animations.md](../forge-animations.md)
- **Pull requests and issues:** [#325](https://github.com/KratosDataGod/KratosForge/pull/325), [#372](https://github.com/KratosDataGod/KratosForge/pull/372), [#449](https://github.com/KratosDataGod/KratosForge/pull/449), [#571](https://github.com/KratosDataGod/KratosForge/pull/571), [#572](https://github.com/KratosDataGod/KratosForge/pull/572), [#573](https://github.com/KratosDataGod/KratosForge/pull/573), [#574](https://github.com/KratosDataGod/KratosForge/pull/574), [#575](https://github.com/KratosDataGod/KratosForge/pull/575), [#576](https://github.com/KratosDataGod/KratosForge/pull/576), [#582](https://github.com/KratosDataGod/KratosForge/pull/582), [#583](https://github.com/KratosDataGod/KratosForge/pull/583), [#600](https://github.com/KratosDataGod/KratosForge/pull/600), [#614](https://github.com/KratosDataGod/KratosForge/pull/614), [#644](https://github.com/KratosDataGod/KratosForge/pull/644), [#646](https://github.com/KratosDataGod/KratosForge/pull/646), [#647](https://github.com/KratosDataGod/KratosForge/pull/647), [#655](https://github.com/KratosDataGod/KratosForge/pull/655), [#656](https://github.com/KratosDataGod/KratosForge/pull/656), [#658](https://github.com/KratosDataGod/KratosForge/pull/658), [#672](https://github.com/KratosDataGod/KratosForge/pull/672), [#678](https://github.com/KratosDataGod/KratosForge/pull/678), [#688](https://github.com/KratosDataGod/KratosForge/pull/688), [#693](https://github.com/KratosDataGod/KratosForge/pull/693), [#697](https://github.com/KratosDataGod/KratosForge/pull/697), [#766](https://github.com/KratosDataGod/KratosForge/pull/766)
- **Owning workstream:** Forge and wolf animations
- **Recommended next action:** Draft #449 style guide waits on Chris; keep effects subordinate to work (brief section 8).

### FEAT-DEV-03

**Pop-out windows.** Monitor's sections in windows of their own.

- **Pillar and category:** Local development; Developer Experience and Productivity
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Monitor > Pop out
- **Evidence:** test: app/tests/browser/pop-out.test.cjs (passed in the 2026-10-22 refresh run at be3e45b); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Pop-out window closes with its X and the app restarts cleanly (fixed by #3810))
- **Source:** `app/ui/popout.js`
- **Tests:** `app/tests/browser/pop-out.test.cjs`
- **Docs:** [docs/user-guide.md](../user-guide.md)
- **Known limitations:** Needs a check in the Windows shell: the browser test runs in Chromium.
- **Pull requests and issues:** [#557](https://github.com/KratosDataGod/KratosForge/pull/557), [#558](https://github.com/KratosDataGod/KratosForge/pull/558), [#827](https://github.com/KratosDataGod/KratosForge/pull/827), [#831](https://github.com/KratosDataGod/KratosForge/pull/831)
- **Owning workstream:** UX and simplicity oversight
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-10): run on a tenant before the Preview tag comes off. #557 and #558 claimed no backlog item, so no implementation review is owed.

### FEAT-EXT-05

**Engines and connection profiles.** Execution engines with honest capability levels, remote compute approval, and connection profiles for Fabric, Databricks or both.

- **Pillar and category:** Local development; Extensibility, APIs, CLI, and MCP
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook > engine picker; Settings > Connection profiles
- **Evidence:** test: sidecar/tests/test_engines.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_connprofiles.py (passed in the 2026-10-22 refresh run at be3e45b); test: sidecar/tests/test_databricks_sql.py (product check 2026-10-26 23:42 at 73c4ae4: test file named by the merged PR; CI on main runs it); report: docs/platforms.md#live-runs (2026-10-29 KUDP comparison on a Trial capacity test workspace: sign-in, workspace and lakehouse listing, 10 Spark SQL queries in one Fabric Spark session compared with DuckDB (8 match; 2 differ, one fixed by #1144)); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Connection profile check: Ready)
- **Source:** `sidecar/fabric_desktop/engines`, `sidecar/fabric_desktop/connprofiles.py`
- **Tests:** `sidecar/tests/test_engines.py`, `sidecar/tests/test_connprofiles.py`, `sidecar/tests/test_databricks_sql.py`, `sidecar/tests/test_engine_conformance.py`, `sidecar/tests/test_engine_compare.py`, `sidecar/tests/test_fabric_spark.py`, `app/tests/browser/engine-picker.test.cjs`
- **Docs:** [docs/engines.md](../engines.md), [docs/platforms.md](../platforms.md)
- **Known limitations:** Databricks SQL warehouse and Databricks Connect have a live test (#1058) but no recorded live run yet; Fabric Spark has one (2026-10-29).
- **Pull requests and issues:** [#380](https://github.com/KratosDataGod/KratosForge/pull/380), [#690](https://github.com/KratosDataGod/KratosForge/pull/690), [#764](https://github.com/KratosDataGod/KratosForge/pull/764), [#780](https://github.com/KratosDataGod/KratosForge/pull/780), [#782](https://github.com/KratosDataGod/KratosForge/pull/782), [#891](https://github.com/KratosDataGod/KratosForge/pull/891), [#1056](https://github.com/KratosDataGod/KratosForge/pull/1056), [#1078](https://github.com/KratosDataGod/KratosForge/pull/1078), [#1096](https://github.com/KratosDataGod/KratosForge/pull/1096), [#1115](https://github.com/KratosDataGod/KratosForge/pull/1115), [#1124](https://github.com/KratosDataGod/KratosForge/pull/1124), [#1125](https://github.com/KratosDataGod/KratosForge/pull/1125), [#1133](https://github.com/KratosDataGod/KratosForge/pull/1133), [#1142](https://github.com/KratosDataGod/KratosForge/pull/1142), [#1183](https://github.com/KratosDataGod/KratosForge/pull/1183), [#1191](https://github.com/KratosDataGod/KratosForge/pull/1191), [#1201](https://github.com/KratosDataGod/KratosForge/pull/1201), [#1202](https://github.com/KratosDataGod/KratosForge/pull/1202), [#1225](https://github.com/KratosDataGod/KratosForge/pull/1225), [#1228](https://github.com/KratosDataGod/KratosForge/pull/1228), [#1234](https://github.com/KratosDataGod/KratosForge/pull/1234), [#1238](https://github.com/KratosDataGod/KratosForge/pull/1238), [#1240](https://github.com/KratosDataGod/KratosForge/pull/1240), [#1248](https://github.com/KratosDataGod/KratosForge/pull/1248), [#1271](https://github.com/KratosDataGod/KratosForge/pull/1271), [#1276](https://github.com/KratosDataGod/KratosForge/pull/1276), [#1277](https://github.com/KratosDataGod/KratosForge/pull/1277), [#1279](https://github.com/KratosDataGod/KratosForge/pull/1279), [#1292](https://github.com/KratosDataGod/KratosForge/pull/1292), [#1321](https://github.com/KratosDataGod/KratosForge/pull/1321), [#1323](https://github.com/KratosDataGod/KratosForge/pull/1323), [#1329](https://github.com/KratosDataGod/KratosForge/pull/1329), [#1355](https://github.com/KratosDataGod/KratosForge/pull/1355), [#1380](https://github.com/KratosDataGod/KratosForge/pull/1380), [#1388](https://github.com/KratosDataGod/KratosForge/pull/1388), [#1395](https://github.com/KratosDataGod/KratosForge/pull/1395), [#1439](https://github.com/KratosDataGod/KratosForge/pull/1439), [#1480](https://github.com/KratosDataGod/KratosForge/pull/1480), [#1485](https://github.com/KratosDataGod/KratosForge/pull/1485), [#1486](https://github.com/KratosDataGod/KratosForge/pull/1486), [#1487](https://github.com/KratosDataGod/KratosForge/pull/1487), [#1488](https://github.com/KratosDataGod/KratosForge/pull/1488), [#1491](https://github.com/KratosDataGod/KratosForge/pull/1491), [#1495](https://github.com/KratosDataGod/KratosForge/pull/1495), [#1496](https://github.com/KratosDataGod/KratosForge/pull/1496), [#1497](https://github.com/KratosDataGod/KratosForge/pull/1497), [#1498](https://github.com/KratosDataGod/KratosForge/pull/1498), [#1499](https://github.com/KratosDataGod/KratosForge/pull/1499), [#1505](https://github.com/KratosDataGod/KratosForge/pull/1505), [#1506](https://github.com/KratosDataGod/KratosForge/pull/1506), [#1514](https://github.com/KratosDataGod/KratosForge/pull/1514), [#1517](https://github.com/KratosDataGod/KratosForge/pull/1517), [#1518](https://github.com/KratosDataGod/KratosForge/pull/1518), [#1523](https://github.com/KratosDataGod/KratosForge/pull/1523), [#1528](https://github.com/KratosDataGod/KratosForge/pull/1528), [#1529](https://github.com/KratosDataGod/KratosForge/pull/1529), [#1531](https://github.com/KratosDataGod/KratosForge/pull/1531), [#1535](https://github.com/KratosDataGod/KratosForge/pull/1535), [#1545](https://github.com/KratosDataGod/KratosForge/pull/1545), [#1738](https://github.com/KratosDataGod/KratosForge/pull/1738), [#1816](https://github.com/KratosDataGod/KratosForge/pull/1816), [#1863](https://github.com/KratosDataGod/KratosForge/pull/1863), [#1864](https://github.com/KratosDataGod/KratosForge/pull/1864), [#1929](https://github.com/KratosDataGod/KratosForge/pull/1929), [#1933](https://github.com/KratosDataGod/KratosForge/pull/1933), [#1934](https://github.com/KratosDataGod/KratosForge/pull/1934), [#1938](https://github.com/KratosDataGod/KratosForge/pull/1938), [#2011](https://github.com/KratosDataGod/KratosForge/pull/2011), [#2150](https://github.com/KratosDataGod/KratosForge/pull/2150), [#2174](https://github.com/KratosDataGod/KratosForge/pull/2174), [#2189](https://github.com/KratosDataGod/KratosForge/pull/2189), [#2193](https://github.com/KratosDataGod/KratosForge/pull/2193), [#2221](https://github.com/KratosDataGod/KratosForge/pull/2221), [#2224](https://github.com/KratosDataGod/KratosForge/pull/2224), [#2227](https://github.com/KratosDataGod/KratosForge/pull/2227), [#2232](https://github.com/KratosDataGod/KratosForge/pull/2232), [#2234](https://github.com/KratosDataGod/KratosForge/pull/2234), [#2243](https://github.com/KratosDataGod/KratosForge/pull/2243), [#2255](https://github.com/KratosDataGod/KratosForge/pull/2255), [#2263](https://github.com/KratosDataGod/KratosForge/pull/2263), [#2276](https://github.com/KratosDataGod/KratosForge/pull/2276), [#2278](https://github.com/KratosDataGod/KratosForge/pull/2278), [#2293](https://github.com/KratosDataGod/KratosForge/pull/2293), [#2332](https://github.com/KratosDataGod/KratosForge/pull/2332), [#2338](https://github.com/KratosDataGod/KratosForge/pull/2338), [#2665](https://github.com/KratosDataGod/KratosForge/pull/2665), [#2666](https://github.com/KratosDataGod/KratosForge/pull/2666), [#2669](https://github.com/KratosDataGod/KratosForge/pull/2669), [#2671](https://github.com/KratosDataGod/KratosForge/pull/2671), [#2689](https://github.com/KratosDataGod/KratosForge/pull/2689), [#2771](https://github.com/KratosDataGod/KratosForge/pull/2771), [#2844](https://github.com/KratosDataGod/KratosForge/pull/2844), [#2852](https://github.com/KratosDataGod/KratosForge/pull/2852), [#2858](https://github.com/KratosDataGod/KratosForge/pull/2858), [#2860](https://github.com/KratosDataGod/KratosForge/pull/2860), [#2896](https://github.com/KratosDataGod/KratosForge/pull/2896), [#2920](https://github.com/KratosDataGod/KratosForge/pull/2920), [#2930](https://github.com/KratosDataGod/KratosForge/pull/2930), [#2959](https://github.com/KratosDataGod/KratosForge/pull/2959), [#2960](https://github.com/KratosDataGod/KratosForge/pull/2960), [#2994](https://github.com/KratosDataGod/KratosForge/pull/2994), [#3015](https://github.com/KratosDataGod/KratosForge/pull/3015), [#3018](https://github.com/KratosDataGod/KratosForge/pull/3018), [#3020](https://github.com/KratosDataGod/KratosForge/pull/3020), [#3047](https://github.com/KratosDataGod/KratosForge/pull/3047), [#3048](https://github.com/KratosDataGod/KratosForge/pull/3048), [#3065](https://github.com/KratosDataGod/KratosForge/pull/3065), [#3106](https://github.com/KratosDataGod/KratosForge/pull/3106), [#3112](https://github.com/KratosDataGod/KratosForge/pull/3112), [#3113](https://github.com/KratosDataGod/KratosForge/pull/3113), [#3133](https://github.com/KratosDataGod/KratosForge/pull/3133), [#3141](https://github.com/KratosDataGod/KratosForge/pull/3141), [#3163](https://github.com/KratosDataGod/KratosForge/pull/3163), [#3171](https://github.com/KratosDataGod/KratosForge/pull/3171), [#3172](https://github.com/KratosDataGod/KratosForge/pull/3172), [#3188](https://github.com/KratosDataGod/KratosForge/pull/3188), [#3215](https://github.com/KratosDataGod/KratosForge/pull/3215), [#3219](https://github.com/KratosDataGod/KratosForge/pull/3219), [#3238](https://github.com/KratosDataGod/KratosForge/pull/3238), [#3245](https://github.com/KratosDataGod/KratosForge/pull/3245), [#3266](https://github.com/KratosDataGod/KratosForge/pull/3266), [#3285](https://github.com/KratosDataGod/KratosForge/pull/3285), [#3316](https://github.com/KratosDataGod/KratosForge/pull/3316), [#3323](https://github.com/KratosDataGod/KratosForge/pull/3323), [#3324](https://github.com/KratosDataGod/KratosForge/pull/3324), [#3331](https://github.com/KratosDataGod/KratosForge/pull/3331), [#3337](https://github.com/KratosDataGod/KratosForge/pull/3337), [#3339](https://github.com/KratosDataGod/KratosForge/pull/3339), [#3366](https://github.com/KratosDataGod/KratosForge/pull/3366), [#3371](https://github.com/KratosDataGod/KratosForge/pull/3371), [#3377](https://github.com/KratosDataGod/KratosForge/pull/3377), [#3388](https://github.com/KratosDataGod/KratosForge/pull/3388), [#3390](https://github.com/KratosDataGod/KratosForge/pull/3390), [#3418](https://github.com/KratosDataGod/KratosForge/pull/3418), [#3422](https://github.com/KratosDataGod/KratosForge/pull/3422), [#3423](https://github.com/KratosDataGod/KratosForge/pull/3423), [#3429](https://github.com/KratosDataGod/KratosForge/pull/3429), [#3430](https://github.com/KratosDataGod/KratosForge/pull/3430), [#3440](https://github.com/KratosDataGod/KratosForge/pull/3440), [#3468](https://github.com/KratosDataGod/KratosForge/pull/3468), [#3469](https://github.com/KratosDataGod/KratosForge/pull/3469), [#3471](https://github.com/KratosDataGod/KratosForge/pull/3471), [#3476](https://github.com/KratosDataGod/KratosForge/pull/3476), [#3479](https://github.com/KratosDataGod/KratosForge/pull/3479), [#3489](https://github.com/KratosDataGod/KratosForge/pull/3489), [#3490](https://github.com/KratosDataGod/KratosForge/pull/3490), [#3493](https://github.com/KratosDataGod/KratosForge/pull/3493), [#3498](https://github.com/KratosDataGod/KratosForge/pull/3498), [#3499](https://github.com/KratosDataGod/KratosForge/pull/3499), [#3513](https://github.com/KratosDataGod/KratosForge/pull/3513), [#3515](https://github.com/KratosDataGod/KratosForge/pull/3515), [#3519](https://github.com/KratosDataGod/KratosForge/pull/3519), [#3531](https://github.com/KratosDataGod/KratosForge/pull/3531), [#3532](https://github.com/KratosDataGod/KratosForge/pull/3532), [#3533](https://github.com/KratosDataGod/KratosForge/pull/3533), [#3537](https://github.com/KratosDataGod/KratosForge/pull/3537), [#3540](https://github.com/KratosDataGod/KratosForge/pull/3540), [#3543](https://github.com/KratosDataGod/KratosForge/pull/3543), [#3544](https://github.com/KratosDataGod/KratosForge/pull/3544), [#3545](https://github.com/KratosDataGod/KratosForge/pull/3545), [#3547](https://github.com/KratosDataGod/KratosForge/pull/3547), [#3556](https://github.com/KratosDataGod/KratosForge/pull/3556), [#3557](https://github.com/KratosDataGod/KratosForge/pull/3557), [#3563](https://github.com/KratosDataGod/KratosForge/pull/3563), [#3567](https://github.com/KratosDataGod/KratosForge/pull/3567), [#3568](https://github.com/KratosDataGod/KratosForge/pull/3568), [#3573](https://github.com/KratosDataGod/KratosForge/pull/3573), [#3575](https://github.com/KratosDataGod/KratosForge/pull/3575), [#3579](https://github.com/KratosDataGod/KratosForge/pull/3579), [#3580](https://github.com/KratosDataGod/KratosForge/pull/3580), [#3582](https://github.com/KratosDataGod/KratosForge/pull/3582), [#3585](https://github.com/KratosDataGod/KratosForge/pull/3585), [#3587](https://github.com/KratosDataGod/KratosForge/pull/3587), [#3590](https://github.com/KratosDataGod/KratosForge/pull/3590), [#3592](https://github.com/KratosDataGod/KratosForge/pull/3592), [#3594](https://github.com/KratosDataGod/KratosForge/pull/3594), [#3596](https://github.com/KratosDataGod/KratosForge/pull/3596), [#3602](https://github.com/KratosDataGod/KratosForge/pull/3602), [#3607](https://github.com/KratosDataGod/KratosForge/pull/3607), [#3610](https://github.com/KratosDataGod/KratosForge/pull/3610), [#3620](https://github.com/KratosDataGod/KratosForge/pull/3620), [#3634](https://github.com/KratosDataGod/KratosForge/pull/3634), [#3644](https://github.com/KratosDataGod/KratosForge/pull/3644), [#3647](https://github.com/KratosDataGod/KratosForge/pull/3647), [#3651](https://github.com/KratosDataGod/KratosForge/pull/3651), [#3659](https://github.com/KratosDataGod/KratosForge/pull/3659), [#3669](https://github.com/KratosDataGod/KratosForge/pull/3669), [#3684](https://github.com/KratosDataGod/KratosForge/pull/3684), [#3687](https://github.com/KratosDataGod/KratosForge/pull/3687), [#3704](https://github.com/KratosDataGod/KratosForge/pull/3704), [#3711](https://github.com/KratosDataGod/KratosForge/pull/3711), [#3729](https://github.com/KratosDataGod/KratosForge/pull/3729), [#3731](https://github.com/KratosDataGod/KratosForge/pull/3731), [#3753](https://github.com/KratosDataGod/KratosForge/pull/3753), [#3755](https://github.com/KratosDataGod/KratosForge/pull/3755), [#3787](https://github.com/KratosDataGod/KratosForge/pull/3787), [#3802](https://github.com/KratosDataGod/KratosForge/pull/3802), [#3818](https://github.com/KratosDataGod/KratosForge/pull/3818), [#3823](https://github.com/KratosDataGod/KratosForge/pull/3823), [#3827](https://github.com/KratosDataGod/KratosForge/pull/3827), [#3833](https://github.com/KratosDataGod/KratosForge/pull/3833), [#3834](https://github.com/KratosDataGod/KratosForge/pull/3834), [#3848](https://github.com/KratosDataGod/KratosForge/pull/3848), [#3849](https://github.com/KratosDataGod/KratosForge/pull/3849), [#3851](https://github.com/KratosDataGod/KratosForge/pull/3851), [#3853](https://github.com/KratosDataGod/KratosForge/pull/3853), [#3854](https://github.com/KratosDataGod/KratosForge/pull/3854), [#3855](https://github.com/KratosDataGod/KratosForge/pull/3855), [#3856](https://github.com/KratosDataGod/KratosForge/pull/3856), [#3859](https://github.com/KratosDataGod/KratosForge/pull/3859), [#3861](https://github.com/KratosDataGod/KratosForge/pull/3861), [#3864](https://github.com/KratosDataGod/KratosForge/pull/3864), [#3867](https://github.com/KratosDataGod/KratosForge/pull/3867), [#3870](https://github.com/KratosDataGod/KratosForge/pull/3870), [#3872](https://github.com/KratosDataGod/KratosForge/pull/3872), [#3873](https://github.com/KratosDataGod/KratosForge/pull/3873), [#3876](https://github.com/KratosDataGod/KratosForge/pull/3876), [#3877](https://github.com/KratosDataGod/KratosForge/pull/3877), [#3878](https://github.com/KratosDataGod/KratosForge/pull/3878), [#3879](https://github.com/KratosDataGod/KratosForge/pull/3879), [#3896](https://github.com/KratosDataGod/KratosForge/pull/3896), [#3897](https://github.com/KratosDataGod/KratosForge/pull/3897), [#3910](https://github.com/KratosDataGod/KratosForge/pull/3910), [#3913](https://github.com/KratosDataGod/KratosForge/pull/3913), [#3919](https://github.com/KratosDataGod/KratosForge/pull/3919), [#3920](https://github.com/KratosDataGod/KratosForge/pull/3920), [#3924](https://github.com/KratosDataGod/KratosForge/pull/3924), [#3925](https://github.com/KratosDataGod/KratosForge/pull/3925), [#3928](https://github.com/KratosDataGod/KratosForge/pull/3928), [#3929](https://github.com/KratosDataGod/KratosForge/pull/3929), [#3930](https://github.com/KratosDataGod/KratosForge/pull/3930), [#3931](https://github.com/KratosDataGod/KratosForge/pull/3931), [#3932](https://github.com/KratosDataGod/KratosForge/pull/3932), [#3935](https://github.com/KratosDataGod/KratosForge/pull/3935), [#3949](https://github.com/KratosDataGod/KratosForge/pull/3949), [#3950](https://github.com/KratosDataGod/KratosForge/pull/3950), [#3956](https://github.com/KratosDataGod/KratosForge/pull/3956), [#3961](https://github.com/KratosDataGod/KratosForge/pull/3961), [#3973](https://github.com/KratosDataGod/KratosForge/pull/3973), [#3976](https://github.com/KratosDataGod/KratosForge/pull/3976), [#3982](https://github.com/KratosDataGod/KratosForge/pull/3982), [#3983](https://github.com/KratosDataGod/KratosForge/pull/3983), [#3985](https://github.com/KratosDataGod/KratosForge/pull/3985), [#3986](https://github.com/KratosDataGod/KratosForge/pull/3986), [#3988](https://github.com/KratosDataGod/KratosForge/pull/3988), [#3989](https://github.com/KratosDataGod/KratosForge/pull/3989), [#3993](https://github.com/KratosDataGod/KratosForge/pull/3993), [#3994](https://github.com/KratosDataGod/KratosForge/pull/3994), [#3996](https://github.com/KratosDataGod/KratosForge/pull/3996), [#3997](https://github.com/KratosDataGod/KratosForge/pull/3997), [#3999](https://github.com/KratosDataGod/KratosForge/pull/3999), [#4000](https://github.com/KratosDataGod/KratosForge/pull/4000), [#4002](https://github.com/KratosDataGod/KratosForge/pull/4002), [#4003](https://github.com/KratosDataGod/KratosForge/pull/4003), [#4005](https://github.com/KratosDataGod/KratosForge/pull/4005), [#4006](https://github.com/KratosDataGod/KratosForge/pull/4006), [#4007](https://github.com/KratosDataGod/KratosForge/pull/4007), [#4009](https://github.com/KratosDataGod/KratosForge/pull/4009), [#4012](https://github.com/KratosDataGod/KratosForge/pull/4012), [#4013](https://github.com/KratosDataGod/KratosForge/pull/4013), [#4016](https://github.com/KratosDataGod/KratosForge/pull/4016), [#4017](https://github.com/KratosDataGod/KratosForge/pull/4017), [#4019](https://github.com/KratosDataGod/KratosForge/pull/4019), [#4020](https://github.com/KratosDataGod/KratosForge/pull/4020), [#4031](https://github.com/KratosDataGod/KratosForge/pull/4031), [#4045](https://github.com/KratosDataGod/KratosForge/pull/4045), [#4047](https://github.com/KratosDataGod/KratosForge/pull/4047), [#4051](https://github.com/KratosDataGod/KratosForge/pull/4051), [#4054](https://github.com/KratosDataGod/KratosForge/pull/4054), [#4058](https://github.com/KratosDataGod/KratosForge/pull/4058), [#4061](https://github.com/KratosDataGod/KratosForge/pull/4061), [#4079](https://github.com/KratosDataGod/KratosForge/pull/4079), [#4085](https://github.com/KratosDataGod/KratosForge/pull/4085), [#4089](https://github.com/KratosDataGod/KratosForge/pull/4089), [#4098](https://github.com/KratosDataGod/KratosForge/pull/4098), [#4127](https://github.com/KratosDataGod/KratosForge/pull/4127), [#4131](https://github.com/KratosDataGod/KratosForge/pull/4131), [#4136](https://github.com/KratosDataGod/KratosForge/pull/4136), [#4138](https://github.com/KratosDataGod/KratosForge/pull/4138), [#4151](https://github.com/KratosDataGod/KratosForge/pull/4151), [#4158](https://github.com/KratosDataGod/KratosForge/pull/4158), [#4159](https://github.com/KratosDataGod/KratosForge/pull/4159), [#4165](https://github.com/KratosDataGod/KratosForge/pull/4165), [#4168](https://github.com/KratosDataGod/KratosForge/pull/4168), [#4169](https://github.com/KratosDataGod/KratosForge/pull/4169), [#4183](https://github.com/KratosDataGod/KratosForge/pull/4183), [#4184](https://github.com/KratosDataGod/KratosForge/pull/4184), [#4192](https://github.com/KratosDataGod/KratosForge/pull/4192), [#4197](https://github.com/KratosDataGod/KratosForge/pull/4197), [#4205](https://github.com/KratosDataGod/KratosForge/pull/4205), [#4220](https://github.com/KratosDataGod/KratosForge/pull/4220), [#4228](https://github.com/KratosDataGod/KratosForge/pull/4228), [#4253](https://github.com/KratosDataGod/KratosForge/pull/4253), [#4260](https://github.com/KratosDataGod/KratosForge/pull/4260)
- **Owning workstream:** Fabric and Databricks unified development
- **Recommended next action:** Screens after a mockup; never install databricks-connect into the engine (ADR-004).

### FEAT-ORC-10

**Fabric pipeline runs and activity runs.** Reads the Fabric pipeline runs of a workspace and each run's activity runs (queryactivityruns), in a background scan, for Monitor. Engine only (Data Factory DF-1).

- **Pillar and category:** Enterprise services; Pipelines and Orchestration
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Monitor > Runs (pipeline, copy job and dataflow runs in Fabric)
- **Evidence:** test: sidecar/tests/test_fabric_pipeline_runs.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: app/tests/browser/fabric-pipeline-runs.test.cjs (daily check 2026-10-25 at 5ae85e5: engine test files passed here (137 tests); browser test files run by CI on main); test: app/tests/browser/fabric-pipeline-runs.test.cjs (product check 2026-10-26 at bb084c6: test file named by the merged PR; CI on main runs it); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Copy job run through the workload with a preflight)
- **Source:** `sidecar/fabric_desktop/fabric_pipeline_runs_service.py`, `sidecar/fabric_desktop/fabric_api.py`
- **Tests:** `sidecar/tests/test_fabric_pipeline_runs.py`, `app/tests/browser/fabric-pipeline-runs.test.cjs`
- **Docs:** [docs/orchestration/data-factory.md](../orchestration/data-factory.md)
- **Known limitations:** Fabric API faked in tests; not run on a tenant.
- **Pull requests and issues:** [#640](https://github.com/KratosDataGod/KratosForge/pull/640), [#653](https://github.com/KratosDataGod/KratosForge/pull/653), [#734](https://github.com/KratosDataGod/KratosForge/pull/734), [#735](https://github.com/KratosDataGod/KratosForge/pull/735), [#746](https://github.com/KratosDataGod/KratosForge/pull/746)
- **Owning workstream:** Build full Data Factory experience (DF-1..10)
- **Recommended next action:** Run on a tenant before Preview comes off, and #640 and #653 reviewed with PB-107 when that item moves to In review.

### FEAT-GOV-08

**Governance requests.** Request a workspace, workspace access, a domain or a policy exception; approving creates it in Fabric (a domain request creates the domain), with notifications. Preview.

- **Pillar and category:** Enterprise services; Data Governance and Quality
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Data mesh > Requests
- **Evidence:** test: sidecar/tests/test_requests_core_four.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); test: app/tests/browser/requests-core-four.test.cjs (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Requests asked and decided (flow 15))
- **Source:** `sidecar/fabric_desktop/central/requests_service.py`, `sidecar/fabric_desktop/central/governance_service.py`, `app/ui/governance.js`
- **Tests:** `sidecar/tests/test_requests_core_four.py`, `app/tests/browser/requests-core-four.test.cjs`
- **Docs:** [docs/governance.md](../governance.md), [docs/governance-guide.md](../governance-guide.md), [docs/platform.md](../platform.md)
- **Known limitations:** Fabric API faked in tests; not run on a tenant.
- **Pull requests and issues:** [#605](https://github.com/KratosDataGod/KratosForge/pull/605), [#642](https://github.com/KratosDataGod/KratosForge/pull/642), [#1205](https://github.com/KratosDataGod/KratosForge/pull/1205), [#1241](https://github.com/KratosDataGod/KratosForge/pull/1241), [#1265](https://github.com/KratosDataGod/KratosForge/pull/1265), [#1267](https://github.com/KratosDataGod/KratosForge/pull/1267), [#1308](https://github.com/KratosDataGod/KratosForge/pull/1308), [#1309](https://github.com/KratosDataGod/KratosForge/pull/1309), [#1351](https://github.com/KratosDataGod/KratosForge/pull/1351), [#1353](https://github.com/KratosDataGod/KratosForge/pull/1353)
- **Owning workstream:** Enterprise governance foundation
- **Recommended next action:** Governance steps 8 and 12 wait on Chris's two read-only PC checks.

### FEAT-META-19

**Semantic models to and from Apache Ossie.** Exports a semantic model (TMSL from Fabric getDefinition) to an Apache Ossie YAML file and previews or imports one back, with Microsoft's vendored Apache-2.0 converter. Engine only.

- **Pillar and category:** Enterprise services; Fabric Integration and Deployment
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Semantic model tab > Apache Ossie card
- **Evidence:** test: sidecar/tests/test_model_ossie.py (CI run 2235 on main at 524e6a3 passed (engine, UI, browser and Rust jobs)); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Model exported to Ossie YAML and previewed back)
- **Source:** `sidecar/fabric_desktop/model_ossie.py`, `sidecar/fabric_desktop/model_ossie_service.py`, `sidecar/fabric_desktop/_vendor/ossie_microsoft`
- **Tests:** `sidecar/tests/test_model_ossie.py`
- **Docs:** [docs/semantic-model-ossie.md](../semantic-model-ossie.md)
- **Known limitations:** Ossie spec 0.2 is a draft and still changes. TMDL through Fabric's TMSL bridge, or read offline from a model kept in Git (#777).
- **Pull requests and issues:** [#599](https://github.com/KratosDataGod/KratosForge/pull/599), [#681](https://github.com/KratosDataGod/KratosForge/pull/681), [#716](https://github.com/KratosDataGod/KratosForge/pull/716), [#758](https://github.com/KratosDataGod/KratosForge/pull/758), [#777](https://github.com/KratosDataGod/KratosForge/pull/777), [#2592](https://github.com/KratosDataGod/KratosForge/pull/2592), [#2910](https://github.com/KratosDataGod/KratosForge/pull/2910), [#3039](https://github.com/KratosDataGod/KratosForge/pull/3039), [#3064](https://github.com/KratosDataGod/KratosForge/pull/3064), [#3077](https://github.com/KratosDataGod/KratosForge/pull/3077), [#3107](https://github.com/KratosDataGod/KratosForge/pull/3107), [#3128](https://github.com/KratosDataGod/KratosForge/pull/3128), [#3152](https://github.com/KratosDataGod/KratosForge/pull/3152), [#3166](https://github.com/KratosDataGod/KratosForge/pull/3166), [#3205](https://github.com/KratosDataGod/KratosForge/pull/3205), [#3223](https://github.com/KratosDataGod/KratosForge/pull/3223), [#3255](https://github.com/KratosDataGod/KratosForge/pull/3255), [#3341](https://github.com/KratosDataGod/KratosForge/pull/3341), [#3344](https://github.com/KratosDataGod/KratosForge/pull/3344), [#3346](https://github.com/KratosDataGod/KratosForge/pull/3346), [#3347](https://github.com/KratosDataGod/KratosForge/pull/3347), [#3349](https://github.com/KratosDataGod/KratosForge/pull/3349), [#3350](https://github.com/KratosDataGod/KratosForge/pull/3350), [#3351](https://github.com/KratosDataGod/KratosForge/pull/3351), [#3369](https://github.com/KratosDataGod/KratosForge/pull/3369), [#3370](https://github.com/KratosDataGod/KratosForge/pull/3370), [#3392](https://github.com/KratosDataGod/KratosForge/pull/3392), [#3441](https://github.com/KratosDataGod/KratosForge/pull/3441), [#3442](https://github.com/KratosDataGod/KratosForge/pull/3442), [#3632](https://github.com/KratosDataGod/KratosForge/pull/3632), [#3682](https://github.com/KratosDataGod/KratosForge/pull/3682), [#3846](https://github.com/KratosDataGod/KratosForge/pull/3846), [#4091](https://github.com/KratosDataGod/KratosForge/pull/4091), [#4150](https://github.com/KratosDataGod/KratosForge/pull/4150)
- **Owning workstream:** TMDL and OSI semantic model conversion
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): a round trip on a real semantic model before Preview comes off.

### FEAT-GOV-09

**Best-practice checks and templates.** Notebook rules NB001-NB012 and NB018-NB020, T-SQL rules SQ001-SQ010 read on this PC without running anything; governance policies name the rules they check, people add their own templates, and Check now runs them with a product checklist. Naming checks use RE2, so no pattern can stall a check.

- **Pillar and category:** Enterprise services; Data Governance and Quality
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Platform > Governance > Best practices; data product checklist
- **Evidence:** test: sidecar/tests/test_notebook_practices.py (daily check 2026-10-25 at 5ae85e5: engine test files passed here (137 tests); browser test files run by CI on main); test: sidecar/tests/test_sql_practices.py (daily check 2026-10-25 at 5ae85e5: engine test files passed here (137 tests); browser test files run by CI on main); test: sidecar/tests/test_best_practice_checks.py (daily check 2026-10-25 at 5ae85e5: engine test files passed here (137 tests); browser test files run by CI on main); test: sidecar/tests/test_best_practice_checkers.py (daily check 2026-10-25 at 5ae85e5: engine test files passed here (137 tests); browser test files run by CI on main); test: app/tests/browser/best-practice-checks.test.cjs (daily check 2026-10-25 at 5ae85e5: engine test files passed here (137 tests); browser test files run by CI on main); doc: docs/product/reviews/PB-108-643.md (implementation review: Accepted with Documented Limitations, 2026-10-26); test: sidecar/tests/test_model_practices.py (product check 2026-10-26 23:42 at 73c4ae4: test file named by the merged PR; CI on main runs it); test: sidecar/tests/test_notebook_practices.py (product check 2026-10-26 23:42 at 73c4ae4: test file named by the merged PR; CI on main runs it); test: app/tests/browser/notebook-practices.test.cjs (product check 2026-10-26 23:42 at 73c4ae4: test file named by the merged PR; CI on main runs it); test: sidecar/tests/test_model_bpa.py (product check 2026-10-27 at 6159e50: test file named by the merged PR; CI on main runs it); test: app/tests/browser/sql-practices.test.cjs (product check 2026-10-27 at 6159e50: test file named by the merged PR; CI on main runs it); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): Best-practice findings on Fabric notebooks and warehouse SQL)
- **Source:** `sidecar/fabric_desktop/notebook_practices.py`, `sidecar/fabric_desktop/sqlcompat/practices.py`, `sidecar/fabric_desktop/governance_checks.py`, `sidecar/fabric_desktop/best_practice_checkers.py`, `sidecar/fabric_desktop/central/checks_service.py`, `app/ui/governance-checks.js`
- **Tests:** `sidecar/tests/test_notebook_practices.py`, `sidecar/tests/test_sql_practices.py`, `sidecar/tests/test_best_practice_checks.py`, `sidecar/tests/test_best_practice_checkers.py`, `app/tests/browser/best-practice-checks.test.cjs`, `sidecar/tests/test_model_practices.py`, `app/tests/browser/notebook-practices.test.cjs`, `sidecar/tests/test_model_bpa.py`, `app/tests/browser/sql-practices.test.cjs`
- **Docs:** [docs/notebook-best-practices.md](../notebook-best-practices.md), [docs/sql-best-practices.md](../sql-best-practices.md), [docs/governance.md](../governance.md), [docs/governance-guide.md](../governance-guide.md), [docs/semantic-model-rules.md](../semantic-model-rules.md), [docs/semantic-model-best-practices.md](../semantic-model-best-practices.md)
- **Known limitations:** Check now reads only this PC's schedules (notebook schedules and the Notebook steps of pipeline schedules): a notebook run only by a Fabric schedule isn't checked by NB004 and NB008. The Fabric BPA run (#560) needs semantic-link-labs in Fabric and hasn't run live. Central policies not yet set up on a tenant.
- **Pull requests and issues:** [#560](https://github.com/KratosDataGod/KratosForge/pull/560), [#643](https://github.com/KratosDataGod/KratosForge/pull/643), [#648](https://github.com/KratosDataGod/KratosForge/pull/648), [#649](https://github.com/KratosDataGod/KratosForge/pull/649), [#651](https://github.com/KratosDataGod/KratosForge/pull/651), [#664](https://github.com/KratosDataGod/KratosForge/pull/664), [#671](https://github.com/KratosDataGod/KratosForge/pull/671), [#713](https://github.com/KratosDataGod/KratosForge/pull/713), [#720](https://github.com/KratosDataGod/KratosForge/pull/720), [#753](https://github.com/KratosDataGod/KratosForge/pull/753), [#788](https://github.com/KratosDataGod/KratosForge/pull/788), [#790](https://github.com/KratosDataGod/KratosForge/pull/790), [#798](https://github.com/KratosDataGod/KratosForge/pull/798), [#800](https://github.com/KratosDataGod/KratosForge/pull/800), [#813](https://github.com/KratosDataGod/KratosForge/pull/813), [#1063](https://github.com/KratosDataGod/KratosForge/pull/1063), [#1116](https://github.com/KratosDataGod/KratosForge/pull/1116), [#1818](https://github.com/KratosDataGod/KratosForge/pull/1818), [#2913](https://github.com/KratosDataGod/KratosForge/pull/2913), [#3210](https://github.com/KratosDataGod/KratosForge/pull/3210), [#3218](https://github.com/KratosDataGod/KratosForge/pull/3218), [#3257](https://github.com/KratosDataGod/KratosForge/pull/3257), [#3409](https://github.com/KratosDataGod/KratosForge/pull/3409), [#4094](https://github.com/KratosDataGod/KratosForge/pull/4094), [#4147](https://github.com/KratosDataGod/KratosForge/pull/4147), [#4194](https://github.com/KratosDataGod/KratosForge/pull/4194)
- **Owning workstream:** Enterprise governance foundation; Best Practice Analyzer (checkers)
- **Backlog:** [PB-108](PRODUCT_BACKLOG.md#pb-108), [PB-111](PRODUCT_BACKLOG.md#pb-111), [PB-112](PRODUCT_BACKLOG.md#pb-112)
- **Recommended next action:** Blocked only by a live tenant run (WR-502, 2026-11-09): a live BPA run and central policies on a tenant.

### FEAT-EXT-06

**VS Code integration.** Open a notebook or folder in VS Code from the notebook's Home tab, set up a repository for VS Code with `kratosforge nb validate`, kratosforge:// links back into the app (local drive paths only, one running copy), and Add to VS Code for the MCP tools.

- **Pillar and category:** Local development; Extensibility, APIs, CLI, and MCP
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Notebook Home > Open in VS Code; Settings > Integrations
- **Evidence:** test: app/tests/browser/notebook-vscode.test.cjs (daily check 2026-10-25 at 5ae85e5: engine test files passed here (137 tests); browser test files run by CI on main); test: app/tests/browser/notebook-disk-change.test.cjs (daily check 2026-10-25 at 5ae85e5: engine test files passed here (137 tests); browser test files run by CI on main); test: app/tests/browser/deep-link.test.cjs (product check 2026-10-26 at bb084c6: test file named by the merged PR; CI on main runs it); test: app/tests/browser/vscode-setup.test.cjs (product check 2026-10-26 at bb084c6: test file named by the merged PR; CI on main runs it); test: app/tests/browser/editor-pairing.test.cjs (product check 2026-10-26 23:42 at 73c4ae4: test file named by the merged PR; CI on main runs it); test: sidecar/tests/test_editor_channel.py (product check 2026-10-27 at 6159e50: test file named by the merged PR; CI on main runs it)
- **Source:** `app/src-tauri/src/vscode_link.rs`, `app/ui/vscode.js`, `app/ui/integrations.js`, `app/src-tauri/src/deep_link.rs`
- **Tests:** `app/tests/browser/notebook-vscode.test.cjs`, `app/tests/browser/notebook-disk-change.test.cjs`, `app/tests/browser/deep-link.test.cjs`, `app/tests/browser/vscode-setup.test.cjs`, `app/tests/browser/editor-pairing.test.cjs`, `sidecar/tests/test_editor_channel.py`
- **Docs:** [docs/vscode.md](../vscode.md), [docs/ai/README.md](../ai/README.md)
- **Known limitations:** The extension isn't on the Marketplace yet; it installs from the release. Links, hand-off, pairing and the kernel picker not yet checked on Windows by a person.
- **Pull requests and issues:** [#650](https://github.com/KratosDataGod/KratosForge/pull/650), [#652](https://github.com/KratosDataGod/KratosForge/pull/652), [#670](https://github.com/KratosDataGod/KratosForge/pull/670), [#695](https://github.com/KratosDataGod/KratosForge/pull/695), [#710](https://github.com/KratosDataGod/KratosForge/pull/710), [#712](https://github.com/KratosDataGod/KratosForge/pull/712), [#742](https://github.com/KratosDataGod/KratosForge/pull/742), [#754](https://github.com/KratosDataGod/KratosForge/pull/754), [#795](https://github.com/KratosDataGod/KratosForge/pull/795), [#811](https://github.com/KratosDataGod/KratosForge/pull/811), [#1569](https://github.com/KratosDataGod/KratosForge/pull/1569), [#1707](https://github.com/KratosDataGod/KratosForge/pull/1707), [#1832](https://github.com/KratosDataGod/KratosForge/pull/1832), [#2292](https://github.com/KratosDataGod/KratosForge/pull/2292), [#2303](https://github.com/KratosDataGod/KratosForge/pull/2303), [#2307](https://github.com/KratosDataGod/KratosForge/pull/2307), [#2309](https://github.com/KratosDataGod/KratosForge/pull/2309), [#2377](https://github.com/KratosDataGod/KratosForge/pull/2377), [#2402](https://github.com/KratosDataGod/KratosForge/pull/2402), [#2404](https://github.com/KratosDataGod/KratosForge/pull/2404), [#2412](https://github.com/KratosDataGod/KratosForge/pull/2412), [#2421](https://github.com/KratosDataGod/KratosForge/pull/2421), [#2422](https://github.com/KratosDataGod/KratosForge/pull/2422), [#2481](https://github.com/KratosDataGod/KratosForge/pull/2481), [#2531](https://github.com/KratosDataGod/KratosForge/pull/2531), [#2923](https://github.com/KratosDataGod/KratosForge/pull/2923), [#3413](https://github.com/KratosDataGod/KratosForge/pull/3413), [#3622](https://github.com/KratosDataGod/KratosForge/pull/3622), [#3743](https://github.com/KratosDataGod/KratosForge/pull/3743), [#3761](https://github.com/KratosDataGod/KratosForge/pull/3761)
- **Owning workstream:** Bring VS Code developers to KratosForge
- **Recommended next action:** Phase 2b (KratosForge · This PC in VS Code's kernel picker) merged; Windows check by a person, then Marketplace.

### FEAT-DEV-04

**Learn.** Lessons, paths and practice labs that run on this PC with generated data, the best-practice rules with their explanations, guidance levels (Expert, Professional, Guided) and Learn evidence in Profile.

- **Pillar and category:** Local development; Developer Experience and Productivity
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Learn (bottom of the left rail)
- **Evidence:** test: app/tests/browser/learn.test.cjs (Passed at 02118fa4 in the 2026-10-29 23:42 product check); test: sidecar/tests/test_learn_content.py (Passed at 02118fa4 in the 2026-10-29 23:42 product check); test: sidecar/tests/test_learn_labs.py (Passed at 02118fa4 in the 2026-10-29 23:42 product check); test: sidecar/tests/test_learn_service.py (Passed at 02118fa4 in the 2026-10-29 23:42 product check); test: sidecar/tests/test_profile_learn.py (Passed at 02118fa4 in the 2026-10-29 23:42 product check); report: docs/product/smoke-test/results-2026-12-08.md#every-feature (2026-12-07/08 live run on a test workspace (main 1b80681, 89ef6b1, 721121c): A Learn lab checked and passed)
- **Source:** `sidecar/fabric_desktop/learn_service.py`, `sidecar/fabric_desktop/learn/`, `app/ui/learn.js`
- **Tests:** `app/tests/browser/learn.test.cjs`, `sidecar/tests/test_learn_content.py`, `sidecar/tests/test_learn_labs.py`, `sidecar/tests/test_learn_service.py`, `sidecar/tests/test_profile_learn.py`
- **Docs:** [docs/learn.md](../learn.md), [docs/learn/writing-lessons.md](../learn/writing-lessons.md)
- **Known limitations:** Some lessons are drafts. A lab run or check stops after 30 seconds and a lab is capped at 1 GB of memory.
- **Pull requests and issues:** [#1063](https://github.com/KratosDataGod/KratosForge/pull/1063), [#1076](https://github.com/KratosDataGod/KratosForge/pull/1076), [#1083](https://github.com/KratosDataGod/KratosForge/pull/1083), [#1137](https://github.com/KratosDataGod/KratosForge/pull/1137), [#1138](https://github.com/KratosDataGod/KratosForge/pull/1138), [#1139](https://github.com/KratosDataGod/KratosForge/pull/1139), [#1140](https://github.com/KratosDataGod/KratosForge/pull/1140), [#1158](https://github.com/KratosDataGod/KratosForge/pull/1158), [#1159](https://github.com/KratosDataGod/KratosForge/pull/1159), [#1160](https://github.com/KratosDataGod/KratosForge/pull/1160), [#1161](https://github.com/KratosDataGod/KratosForge/pull/1161), [#1162](https://github.com/KratosDataGod/KratosForge/pull/1162), [#1175](https://github.com/KratosDataGod/KratosForge/pull/1175), [#1182](https://github.com/KratosDataGod/KratosForge/pull/1182), [#1184](https://github.com/KratosDataGod/KratosForge/pull/1184), [#1186](https://github.com/KratosDataGod/KratosForge/pull/1186), [#1216](https://github.com/KratosDataGod/KratosForge/pull/1216), [#1233](https://github.com/KratosDataGod/KratosForge/pull/1233), [#1463](https://github.com/KratosDataGod/KratosForge/pull/1463), [#1552](https://github.com/KratosDataGod/KratosForge/pull/1552), [#1657](https://github.com/KratosDataGod/KratosForge/pull/1657), [#1658](https://github.com/KratosDataGod/KratosForge/pull/1658), [#1659](https://github.com/KratosDataGod/KratosForge/pull/1659), [#1660](https://github.com/KratosDataGod/KratosForge/pull/1660), [#1677](https://github.com/KratosDataGod/KratosForge/pull/1677), [#1684](https://github.com/KratosDataGod/KratosForge/pull/1684), [#1687](https://github.com/KratosDataGod/KratosForge/pull/1687), [#1713](https://github.com/KratosDataGod/KratosForge/pull/1713), [#1771](https://github.com/KratosDataGod/KratosForge/pull/1771), [#1776](https://github.com/KratosDataGod/KratosForge/pull/1776), [#1777](https://github.com/KratosDataGod/KratosForge/pull/1777), [#1778](https://github.com/KratosDataGod/KratosForge/pull/1778), [#1779](https://github.com/KratosDataGod/KratosForge/pull/1779), [#1781](https://github.com/KratosDataGod/KratosForge/pull/1781), [#1782](https://github.com/KratosDataGod/KratosForge/pull/1782), [#1783](https://github.com/KratosDataGod/KratosForge/pull/1783), [#1784](https://github.com/KratosDataGod/KratosForge/pull/1784), [#1785](https://github.com/KratosDataGod/KratosForge/pull/1785), [#1786](https://github.com/KratosDataGod/KratosForge/pull/1786), [#1788](https://github.com/KratosDataGod/KratosForge/pull/1788), [#1790](https://github.com/KratosDataGod/KratosForge/pull/1790), [#1791](https://github.com/KratosDataGod/KratosForge/pull/1791), [#1793](https://github.com/KratosDataGod/KratosForge/pull/1793), [#1794](https://github.com/KratosDataGod/KratosForge/pull/1794), [#1795](https://github.com/KratosDataGod/KratosForge/pull/1795), [#1796](https://github.com/KratosDataGod/KratosForge/pull/1796), [#1797](https://github.com/KratosDataGod/KratosForge/pull/1797), [#1801](https://github.com/KratosDataGod/KratosForge/pull/1801), [#1804](https://github.com/KratosDataGod/KratosForge/pull/1804), [#1806](https://github.com/KratosDataGod/KratosForge/pull/1806), [#1807](https://github.com/KratosDataGod/KratosForge/pull/1807), [#1808](https://github.com/KratosDataGod/KratosForge/pull/1808), [#1809](https://github.com/KratosDataGod/KratosForge/pull/1809), [#1812](https://github.com/KratosDataGod/KratosForge/pull/1812), [#1814](https://github.com/KratosDataGod/KratosForge/pull/1814), [#1815](https://github.com/KratosDataGod/KratosForge/pull/1815), [#1817](https://github.com/KratosDataGod/KratosForge/pull/1817), [#1820](https://github.com/KratosDataGod/KratosForge/pull/1820), [#1823](https://github.com/KratosDataGod/KratosForge/pull/1823), [#1824](https://github.com/KratosDataGod/KratosForge/pull/1824), [#1825](https://github.com/KratosDataGod/KratosForge/pull/1825), [#1827](https://github.com/KratosDataGod/KratosForge/pull/1827), [#1840](https://github.com/KratosDataGod/KratosForge/pull/1840), [#1843](https://github.com/KratosDataGod/KratosForge/pull/1843), [#1844](https://github.com/KratosDataGod/KratosForge/pull/1844), [#1848](https://github.com/KratosDataGod/KratosForge/pull/1848), [#1850](https://github.com/KratosDataGod/KratosForge/pull/1850), [#1877](https://github.com/KratosDataGod/KratosForge/pull/1877), [#1910](https://github.com/KratosDataGod/KratosForge/pull/1910), [#1915](https://github.com/KratosDataGod/KratosForge/pull/1915), [#1916](https://github.com/KratosDataGod/KratosForge/pull/1916), [#1917](https://github.com/KratosDataGod/KratosForge/pull/1917), [#1918](https://github.com/KratosDataGod/KratosForge/pull/1918), [#1926](https://github.com/KratosDataGod/KratosForge/pull/1926), [#1951](https://github.com/KratosDataGod/KratosForge/pull/1951), [#1955](https://github.com/KratosDataGod/KratosForge/pull/1955), [#1957](https://github.com/KratosDataGod/KratosForge/pull/1957), [#1968](https://github.com/KratosDataGod/KratosForge/pull/1968), [#1973](https://github.com/KratosDataGod/KratosForge/pull/1973), [#1981](https://github.com/KratosDataGod/KratosForge/pull/1981), [#1984](https://github.com/KratosDataGod/KratosForge/pull/1984), [#1985](https://github.com/KratosDataGod/KratosForge/pull/1985), [#1988](https://github.com/KratosDataGod/KratosForge/pull/1988), [#1989](https://github.com/KratosDataGod/KratosForge/pull/1989), [#2010](https://github.com/KratosDataGod/KratosForge/pull/2010), [#2039](https://github.com/KratosDataGod/KratosForge/pull/2039), [#2047](https://github.com/KratosDataGod/KratosForge/pull/2047), [#2059](https://github.com/KratosDataGod/KratosForge/pull/2059), [#2152](https://github.com/KratosDataGod/KratosForge/pull/2152), [#2153](https://github.com/KratosDataGod/KratosForge/pull/2153), [#2159](https://github.com/KratosDataGod/KratosForge/pull/2159), [#2170](https://github.com/KratosDataGod/KratosForge/pull/2170), [#2173](https://github.com/KratosDataGod/KratosForge/pull/2173), [#2200](https://github.com/KratosDataGod/KratosForge/pull/2200), [#2219](https://github.com/KratosDataGod/KratosForge/pull/2219), [#2229](https://github.com/KratosDataGod/KratosForge/pull/2229), [#2238](https://github.com/KratosDataGod/KratosForge/pull/2238), [#2244](https://github.com/KratosDataGod/KratosForge/pull/2244), [#2245](https://github.com/KratosDataGod/KratosForge/pull/2245), [#2247](https://github.com/KratosDataGod/KratosForge/pull/2247), [#2257](https://github.com/KratosDataGod/KratosForge/pull/2257), [#2265](https://github.com/KratosDataGod/KratosForge/pull/2265), [#2269](https://github.com/KratosDataGod/KratosForge/pull/2269), [#2299](https://github.com/KratosDataGod/KratosForge/pull/2299), [#2301](https://github.com/KratosDataGod/KratosForge/pull/2301), [#2304](https://github.com/KratosDataGod/KratosForge/pull/2304), [#2318](https://github.com/KratosDataGod/KratosForge/pull/2318), [#2395](https://github.com/KratosDataGod/KratosForge/pull/2395), [#2435](https://github.com/KratosDataGod/KratosForge/pull/2435), [#2437](https://github.com/KratosDataGod/KratosForge/pull/2437), [#2438](https://github.com/KratosDataGod/KratosForge/pull/2438), [#2441](https://github.com/KratosDataGod/KratosForge/pull/2441), [#2445](https://github.com/KratosDataGod/KratosForge/pull/2445), [#2447](https://github.com/KratosDataGod/KratosForge/pull/2447), [#2455](https://github.com/KratosDataGod/KratosForge/pull/2455), [#2461](https://github.com/KratosDataGod/KratosForge/pull/2461), [#2463](https://github.com/KratosDataGod/KratosForge/pull/2463), [#2513](https://github.com/KratosDataGod/KratosForge/pull/2513), [#2529](https://github.com/KratosDataGod/KratosForge/pull/2529), [#2541](https://github.com/KratosDataGod/KratosForge/pull/2541), [#2566](https://github.com/KratosDataGod/KratosForge/pull/2566), [#2612](https://github.com/KratosDataGod/KratosForge/pull/2612), [#3019](https://github.com/KratosDataGod/KratosForge/pull/3019), [#3024](https://github.com/KratosDataGod/KratosForge/pull/3024), [#3029](https://github.com/KratosDataGod/KratosForge/pull/3029), [#3052](https://github.com/KratosDataGod/KratosForge/pull/3052), [#3053](https://github.com/KratosDataGod/KratosForge/pull/3053), [#3180](https://github.com/KratosDataGod/KratosForge/pull/3180), [#3183](https://github.com/KratosDataGod/KratosForge/pull/3183), [#3237](https://github.com/KratosDataGod/KratosForge/pull/3237), [#3239](https://github.com/KratosDataGod/KratosForge/pull/3239), [#3256](https://github.com/KratosDataGod/KratosForge/pull/3256), [#3302](https://github.com/KratosDataGod/KratosForge/pull/3302), [#3335](https://github.com/KratosDataGod/KratosForge/pull/3335), [#3355](https://github.com/KratosDataGod/KratosForge/pull/3355), [#3360](https://github.com/KratosDataGod/KratosForge/pull/3360), [#3404](https://github.com/KratosDataGod/KratosForge/pull/3404), [#3428](https://github.com/KratosDataGod/KratosForge/pull/3428), [#3436](https://github.com/KratosDataGod/KratosForge/pull/3436), [#3505](https://github.com/KratosDataGod/KratosForge/pull/3505), [#3507](https://github.com/KratosDataGod/KratosForge/pull/3507), [#3612](https://github.com/KratosDataGod/KratosForge/pull/3612), [#3613](https://github.com/KratosDataGod/KratosForge/pull/3613), [#3614](https://github.com/KratosDataGod/KratosForge/pull/3614), [#3617](https://github.com/KratosDataGod/KratosForge/pull/3617), [#3625](https://github.com/KratosDataGod/KratosForge/pull/3625), [#3648](https://github.com/KratosDataGod/KratosForge/pull/3648), [#3666](https://github.com/KratosDataGod/KratosForge/pull/3666), [#3667](https://github.com/KratosDataGod/KratosForge/pull/3667), [#3671](https://github.com/KratosDataGod/KratosForge/pull/3671), [#3727](https://github.com/KratosDataGod/KratosForge/pull/3727), [#3752](https://github.com/KratosDataGod/KratosForge/pull/3752), [#3788](https://github.com/KratosDataGod/KratosForge/pull/3788), [#3804](https://github.com/KratosDataGod/KratosForge/pull/3804), [#3805](https://github.com/KratosDataGod/KratosForge/pull/3805), [#3822](https://github.com/KratosDataGod/KratosForge/pull/3822), [#3828](https://github.com/KratosDataGod/KratosForge/pull/3828), [#3829](https://github.com/KratosDataGod/KratosForge/pull/3829), [#3830](https://github.com/KratosDataGod/KratosForge/pull/3830), [#3842](https://github.com/KratosDataGod/KratosForge/pull/3842), [#3847](https://github.com/KratosDataGod/KratosForge/pull/3847), [#3866](https://github.com/KratosDataGod/KratosForge/pull/3866), [#3887](https://github.com/KratosDataGod/KratosForge/pull/3887), [#4036](https://github.com/KratosDataGod/KratosForge/pull/4036), [#4122](https://github.com/KratosDataGod/KratosForge/pull/4122), [#4141](https://github.com/KratosDataGod/KratosForge/pull/4141), [#4142](https://github.com/KratosDataGod/KratosForge/pull/4142), [#4146](https://github.com/KratosDataGod/KratosForge/pull/4146), [#4187](https://github.com/KratosDataGod/KratosForge/pull/4187), [#4188](https://github.com/KratosDataGod/KratosForge/pull/4188), [#4234](https://github.com/KratosDataGod/KratosForge/pull/4234), [#4245](https://github.com/KratosDataGod/KratosForge/pull/4245), [#4250](https://github.com/KratosDataGod/KratosForge/pull/4250)
- **Owning workstream:** Learning experience (LX)
- **Backlog:** [PB-119](PRODUCT_BACKLOG.md#pb-119), [PB-122](PRODUCT_BACKLOG.md#pb-122), [PB-123](PRODUCT_BACKLOG.md#pb-123), [PB-125](PRODUCT_BACKLOG.md#pb-125), [PB-126](PRODUCT_BACKLOG.md#pb-126)
- **Recommended next action:** Quality reads PB-119 (Learn v1) for the next acceptance card; GD-07 and GD-09 are not built (PB-122).

### FEAT-EXT-07

**Mobile companion.** A phone companion that shows what is running and what ran on this PC and can start allowed runs, paired over an encrypted (Noise) channel on the LAN, with a LAN-only relay PoC and no cloud resources.

- **Pillar and category:** Local development; Extensibility, APIs, CLI, and MCP
- **Status:** Implemented but Not Exposed. **Verification:** Unverified.
- **Where people reach it:** Settings > Mobile companion tab, shown only when the engine's developer flag is on; phone screens in Expo Go
- **Evidence:** test: sidecar/tests/test_companion_feed.py (MC-001 read-only run feed (#3408) on main at 26c78c04; CI on main runs it)
- **Source:** `sidecar/fabric_desktop/companion/`, `sidecar/fabric_desktop/companion_service.py`, `app/ui/companion.js`, `mobile/`
- **Tests:** `sidecar/tests/test_companion_feed.py`, `sidecar/tests/test_companion_channel.py`, `sidecar/tests/test_companion_listener.py`, `sidecar/tests/test_companion_noise.py`, `sidecar/tests/test_companion_golden.py`, `sidecar/tests/test_companion_netprofile.py`, `app/tests/browser/companion-settings.test.cjs`
- **Docs:** [docs/product/mobile-companion-plan.md](../product/mobile-companion-plan.md), [docs/product/mobile-companion-backlog.md](../product/mobile-companion-backlog.md)
- **Known limitations:** Behind an off-by-default developer flag (#3491): Chris's PC and phone only. Relay runs on the LAN only; any cloud relay or cost needs the product owner's go. Not yet tried on Windows with a real phone.
- **Pull requests and issues:** [#3194](https://github.com/KratosDataGod/KratosForge/pull/3194), [#3408](https://github.com/KratosDataGod/KratosForge/pull/3408), [#3491](https://github.com/KratosDataGod/KratosForge/pull/3491), [#3629](https://github.com/KratosDataGod/KratosForge/pull/3629), [#3683](https://github.com/KratosDataGod/KratosForge/pull/3683)
- **Owning workstream:** Mobile companion
- **Backlog:** [PB-141](PRODUCT_BACKLOG.md#pb-141)
- **Recommended next action:** Chris's own PoC trial on his PC and phone; then decide on the cloud relay (needs his go).

### FEAT-DEV-05

**Academy.** Certification packs over Learn: DP-700 and Databricks exercises graded in a sandbox on this PC, practice and simulated exams with review, hints and explanations, and a readiness view per exam domain.

- **Pillar and category:** Local development; Developer Experience and Productivity
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Academy (bottom of the left rail)
- **Evidence:** test: sidecar/tests/test_academy_exercises.py (Academy engine: 170 passed at 56edebf6 in the 2026-12-11 23:42 product check (test_academy_exercises.py, test_academy_exam_service.py, test_academy_offline.py)); test: app/tests/browser/academy.test.cjs (8 passed at 56edebf6 in the 2026-12-11 23:42 product check); doc: docs/product/reviews/PB-128-academy.md (PB-128 accepted with documented limits by Chris, 2026-12-09)
- **Source:** `sidecar/fabric_desktop/academy/`, `sidecar/fabric_desktop/academy_service.py`, `sidecar/fabric_desktop/academy_exam_service.py`, `app/ui/academy.js`, `app/ui/academy-assessments.js`
- **Tests:** `sidecar/tests/test_academy_exercises.py`, `sidecar/tests/test_academy_exam_service.py`, `sidecar/tests/test_academy_offline.py`, `app/tests/browser/academy.test.cjs`, `app/tests/browser/academy-assessments.test.cjs`
- **Docs:** [docs/academy/README.md](../academy/README.md), [docs/academy/dp-700-coverage.md](../academy/dp-700-coverage.md), [docs/academy/fabric-gaps.md](../academy/fabric-gaps.md)
- **Known limitations:** No Fabric-verified checks (ACD-014 in docs/academy/backlog.md). No local KQL engine: KQL objectives are covered by questions and simulated exercises only. Exams are simulations, labelled as such.
- **Pull requests and issues:** [#3700](https://github.com/KratosDataGod/KratosForge/pull/3700), [#3837](https://github.com/KratosDataGod/KratosForge/pull/3837), [#3841](https://github.com/KratosDataGod/KratosForge/pull/3841), [#3844](https://github.com/KratosDataGod/KratosForge/pull/3844), [#3868](https://github.com/KratosDataGod/KratosForge/pull/3868), [#3888](https://github.com/KratosDataGod/KratosForge/pull/3888), [#3889](https://github.com/KratosDataGod/KratosForge/pull/3889), [#3890](https://github.com/KratosDataGod/KratosForge/pull/3890), [#3898](https://github.com/KratosDataGod/KratosForge/pull/3898), [#3943](https://github.com/KratosDataGod/KratosForge/pull/3943), [#4004](https://github.com/KratosDataGod/KratosForge/pull/4004), [#4010](https://github.com/KratosDataGod/KratosForge/pull/4010), [#4022](https://github.com/KratosDataGod/KratosForge/pull/4022), [#4145](https://github.com/KratosDataGod/KratosForge/pull/4145), [#4152](https://github.com/KratosDataGod/KratosForge/pull/4152), [#4161](https://github.com/KratosDataGod/KratosForge/pull/4161), [#4167](https://github.com/KratosDataGod/KratosForge/pull/4167), [#4195](https://github.com/KratosDataGod/KratosForge/pull/4195), [#4203](https://github.com/KratosDataGod/KratosForge/pull/4203), [#4211](https://github.com/KratosDataGod/KratosForge/pull/4211), [#4215](https://github.com/KratosDataGod/KratosForge/pull/4215), [#4227](https://github.com/KratosDataGod/KratosForge/pull/4227), [#4243](https://github.com/KratosDataGod/KratosForge/pull/4243), [#4247](https://github.com/KratosDataGod/KratosForge/pull/4247), [#4248](https://github.com/KratosDataGod/KratosForge/pull/4248)
- **Owning workstream:** Academy program
- **Backlog:** [PB-128](PRODUCT_BACKLOG.md#pb-128)
- **Recommended next action:** The DP-600 Academy program extends it; Fabric-verified checks (ACD-014) and a Kusto emulator need Chris's go.

### FEAT-FAB-14

**App Studio.** Describe an app or start from a template, edit it visually or with your own AI model as patch operations on one application specification, preview it with sample numbers, keep every version, and publish it to Fabric.

- **Pillar and category:** Enterprise services; Fabric Integration and Deployment
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Create > Applications > App Studio
- **Evidence:** test: sidecar/tests/test_appstudio.py (App Studio engine: 103 passed at 56edebf6 in the 2026-12-11 23:42 product check (test_appstudio.py, test_appstudio_service.py, test_appstudio_publish.py)); test: app/tests/browser/appstudio.test.cjs (6 passed at 56edebf6 in the 2026-12-11 23:42 product check)
- **Source:** `sidecar/fabric_desktop/appstudio/`, `sidecar/fabric_desktop/appstudio_service.py`, `sidecar/fabric_desktop/appstudio_ai_service.py`, `app/ui/appstudio.js`, `app/ui/appstudio-ai.js`, `app/ui/appstudio-fabric.js`
- **Tests:** `sidecar/tests/test_appstudio.py`, `sidecar/tests/test_appstudio_service.py`, `sidecar/tests/test_appstudio_publish.py`, `app/tests/browser/appstudio.test.cjs`, `app/tests/browser/appstudio-publish.test.cjs`
- **Docs:** [docs/app-studio.md](../app-studio.md), [docs/architecture/app-studio.md](../architecture/app-studio.md), [docs/app-studio/program/current-state.md](../app-studio/program/current-state.md)
- **Known limitations:** A live publish to a Fabric workspace was not observed in this assessment. AI edits need the person's own model connection.
- **Owning workstream:** App Studio program
- **Backlog:** [PB-127](PRODUCT_BACKLOG.md#pb-127)
- **Recommended next action:** Live publish on kf_tenant_test, then the acceptance card.

### FEAT-ADM-12

**Fabric Excellence Assessment.** Scores one workspace against versioned controls in ten dimensions from read-only evidence (items, definitions, job history, roles, capacities, lakehouse properties, Git), with findings, plans, exceptions and trends; a failed critical control caps the rating.

- **Pillar and category:** Enterprise services; Enterprise Administration and FinOps
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Optimize > Assessment > Excellence
- **Evidence:** test: sidecar/tests/test_excellence.py (FEA engine: 82 passed at 56edebf6 in the 2026-12-11 23:42 product check (test_excellence.py, test_excellence_catalog.py)); test: app/tests/browser/optimize-excellence.test.cjs (4 passed at 56edebf6 in the 2026-12-11 23:42 product check)
- **Source:** `sidecar/fabric_desktop/excellence/`, `sidecar/fabric_desktop/excellence_service.py`, `app/ui/optimize-excellence.js`
- **Tests:** `sidecar/tests/test_excellence.py`, `sidecar/tests/test_excellence_catalog.py`, `app/tests/browser/optimize-excellence.test.cjs`
- **Docs:** [docs/optimize/excellence-assessment.md](../optimize/excellence-assessment.md), [docs/optimize/excellence-api-matrix.md](../optimize/excellence-api-matrix.md), [docs/product/fabric-excellence-assessment-plan.md](../product/fabric-excellence-assessment-plan.md)
- **Known limitations:** Reads only; a run against a live workspace was not observed in this assessment.
- **Owning workstream:** Fabric Excellence Assessment
- **Backlog:** [PB-138](PRODUCT_BACKLOG.md#pb-138)
- **Recommended next action:** Owned by the FEA thread; a live read on kf_tenant_test needs Chris's go.

### FEAT-ADM-13

**Enterprise Savings Intelligence.** Savings computed only from measured runs: an attribution waterfall of avoided CU, accruals as ledger events, baselines, corrections, headroom, pricing per platform and exports; Compare platforms puts one workload's measured cost side by side.

- **Pillar and category:** Enterprise services; Enterprise Administration and FinOps
- **Status:** Partially Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Optimize > Cost and savings > Compare platforms
- **Evidence:** test: sidecar/tests/test_savings_attribution.py (Savings engine: 74 passed at 56edebf6 in the 2026-12-11 23:42 product check (test_savings_attribution.py, test_savings_accruals.py, test_compare_service.py)); test: app/tests/browser/platform-compare.test.cjs (11 passed at 56edebf6 in the 2026-12-11 23:42 product check); code: sidecar/fabric_desktop/savings/ (Only Compare platforms (compare_service.py, compare_store.py) and the Excellence pricing check (excellence/verification.py) use the savings package; the ledger has no screen of its own)
- **Source:** `sidecar/fabric_desktop/savings/`, `sidecar/fabric_desktop/compare_service.py`, `sidecar/fabric_desktop/compare_store.py`, `app/ui/platform-compare.js`
- **Tests:** `sidecar/tests/test_savings_attribution.py`, `sidecar/tests/test_savings_accruals.py`, `sidecar/tests/test_compare_service.py`, `app/tests/browser/platform-compare.test.cjs`
- **Docs:** [docs/product/enterprise-savings-intelligence-plan.md](../product/enterprise-savings-intelligence-plan.md), [docs/product/savings-reporting-schema.md](../product/savings-reporting-schema.md)
- **Known limitations:** The savings ledger (attribution, accruals, realized savings) is engine only. Never shows a saving it did not measure.
- **Owning workstream:** Enterprise Savings Intelligence
- **Backlog:** [PB-137](PRODUCT_BACKLOG.md#pb-137)
- **Recommended next action:** Owned by the ESI thread; a ledger view needs a mockup and Chris's tap.

### FEAT-META-20

**Semantic model analysis.** Compares semantic definitions (TMSL, TMDL, Apache Ossie, Semantic View): structural and property parity (L1, L2), measures run on the same generated data (L3), a compatibility matrix per target, and what changed between two versions.

- **Pillar and category:** Enterprise services; Fabric Integration and Deployment
- **Status:** Implemented but Not Exposed. **Verification:** Partially Verified.
- **Where people reach it:** None (engine only)
- **Evidence:** test: sidecar/tests/test_semantic_parity.py (Semantic analysis engine: 207 passed at 56edebf6 in the 2026-12-11 23:42 product check (test_semantic_parity.py, test_semantic_parity_l3.py, test_semantic_matrix.py, test_ossie_compare.py)); code: sidecar/fabric_desktop/semantic_parity.py (No engine method or screen calls parity, the matrix or version compare yet)
- **Source:** `sidecar/fabric_desktop/semantic_parity.py`, `sidecar/fabric_desktop/semantic_parity_l3.py`, `sidecar/fabric_desktop/semantic_matrix.py`, `sidecar/fabric_desktop/ossie_compare.py`
- **Tests:** `sidecar/tests/test_semantic_parity.py`, `sidecar/tests/test_semantic_parity_l3.py`, `sidecar/tests/test_semantic_matrix.py`, `sidecar/tests/test_ossie_compare.py`
- **Docs:** [docs/product/semantic-engineering-plan.md](../product/semantic-engineering-plan.md), [docs/semantic-model-ossie.md](../semantic-model-ossie.md)
- **Depends on:** [FEAT-META-19](#feat-meta-19)
- **Known limitations:** Engine only: no screen yet. L3 runs SQL measures only.
- **Owning workstream:** Semantic engineering (TMDL thread)
- **Backlog:** [PB-110](PRODUCT_BACKLOG.md#pb-110)
- **Recommended next action:** Owned by the TMDL thread; a screen needs a mockup and Chris's tap.

### FEAT-DEV-06

**Ranks.** Thirteen ranks earned only from work verified on this PC (Learn exercises and lessons, clean Validate runs, fixes checked with Compare, achievements), shown as tiers with art on Profile; the rank is the profile's title.

- **Pillar and category:** Local development; Developer Experience and Productivity
- **Status:** Implemented. **Verification:** Partially Verified.
- **Where people reach it:** Profile > Ranks (when progression is on)
- **Evidence:** test: sidecar/tests/test_ranks.py (21 passed at 56edebf6 in the 2026-12-11 23:42 product check); test: app/tests/browser/profile.test.cjs (10 passed at 56edebf6 in the 2026-12-11 23:42 product check)
- **Source:** `sidecar/fabric_desktop/ranks.py`, `sidecar/fabric_desktop/progress_service.py`, `app/ui/profile.js`
- **Tests:** `sidecar/tests/test_ranks.py`, `sidecar/tests/test_ranks_mutation.py`, `app/tests/browser/profile.test.cjs`
- **Docs:** [docs/profile.md](../profile.md)
- **Depends on:** [FEAT-DEV-01](#feat-dev-01)
- **Known limitations:** Counts only what this PC's profile records; nothing counts time, runs or lines of code.
- **Owning workstream:** Developer classes and mastery
- **Backlog:** [PB-125](PRODUCT_BACKLOG.md#pb-125), [PB-134](PRODUCT_BACKLOG.md#pb-134)
- **Recommended next action:** Mastery lane owns further work; rank art comes from Chris.
<!-- END GENERATED: details -->

## Keeping this inventory current

Follow [the product management process](PRODUCT_MANAGEMENT_PROCESS.md): after each merged PR the
implementation review updates the affected rows, adds evidence, and runs
`python docs/product/tools/product_data.py all`, which must end with "Product data is consistent."
Re-take the whole inventory at the start of each development cycle and record the new commit in
`assessed`.
