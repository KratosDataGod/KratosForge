---
site_group: Internal engineering
---

# Product backlog

> **Internal — engineering working material.** This is a dated implementation, design, or planning record. Use the user guides for current instructions and check releases for shipped behavior.

One backlog for KratosForge, in twelve categories. It consolidates the gaps found in
[the feature inventory](FEATURE_INVENTORY.md) with the backlogs that specialist programs already
keep, without restating their requirements.

- **Source of truth:** [PRODUCT_BACKLOG.json](PRODUCT_BACKLOG.json), validated by
  [schema/product-backlog.schema.json](schema/product-backlog.schema.json).
- **Scores and priorities** are computed by `python docs/product/tools/product_data.py score` using
  the model in [the prioritized roadmap](PRIORITIZED_ROADMAP.md#scoring-model). Never edit
  `computed` by hand.
- **Tables below** are generated between the markers; edit the JSON instead.

## How items are owned

Every item names the workstream that builds it. When a specialist program already owns the work, the
item here is a tracking row: its capability says "owned and specified by", its acceptance criteria
point at that program's definition, and `source_refs` holds that program's own ids. This keeps one
place to rank all work without creating a second, drifting copy of anyone's requirements.

| Workstream | Ids it uses | Where its own plan lives |
| --- | --- | --- |
| Git-native development | Git phase 1-4, FD-113, FD-120, FD-132..135 | [git-integration-plan.md](../git-integration-plan.md) |
| Enterprise readiness | FD-101..105, 125, 126, 130, 131, 136..140 | [enterprise-backlog.md](enterprise-backlog.md), [enterprise-gap-analysis.md](enterprise-gap-analysis.md) |
| Staged roadmap | FD-114..118, 121, 127, 128 | [scale-and-operations-plan.md](../scale-and-operations-plan.md) |
| Prove | FD-109..112, 119, Prove plan #n | [prove/plan.md](../prove/plan.md) |
| Workload management | FD-122..124, Workloads stage n | [workloads/plan.md](../workloads/plan.md) |
| Bring your own AI integration | PR-AI-001..012 | [ai-integration-backlog.md](ai-integration-backlog.md) |
| SQL development sprint | SQL-001..006 | Its project thread |
| Enterprise governance foundation | GOV-001..005, FD-129 (moved from Enterprise readiness on 2026-10-17) | Its project thread |
| Administration and FinOps sprint | FINOPS-001..005 | Its project thread |
| Local Fabric pipeline execution | ORCH-001..010 | Its project thread |
| Local data engine and OneLake publishing | FD-LDE-001..020 | Its project thread; tracked here as PB-099, with overlaps noted on PB-015, PB-019..PB-024, PB-067 and PB-079 |
| Fuller What's new dialog | none (one thread) | Its project thread; tracked here as PB-100 |
| Codebase audit and hardening | HD-001..057 | Its project thread (docs/hardening/backlog.md); tracked here as PB-101, which now also owns PB-010, PB-051 and PB-071, with overlaps noted on the items listed in PB-101 |
| Release management | none yet | Its project thread (docs/release-management/): release engineering and integration order; ids recorded when it sends them |
| UX and simplicity oversight | UX-001..021 | Its project thread ([docs/ux/backlog.md](https://github.com/KratosDataGod/KratosForge/pull/166)); tracked here as PB-102. Routed to other owners: UX-010 and UX-014 Workload management; UX-003, UX-005 and UX-012 Enterprise readiness; UX-004 Local data engine; UX-009 Staged roadmap (keys); UX-002 and UX-013 Codebase audit and hardening; UX-007 Release management. UX-021 (Preview tags on untested Fabric writes, absorbs QA-020): Prove for Publish and Run all in Fabric, Staged roadmap for Promote, Sync keys, variable library and quarantine replay, Codebase audit and hardening for Create workspace; UX-018 (absorbs QA-019) stays with this thread |
| Engineering quality review | QA-001..030, PR-QA-01..14 | Its project thread ([docs/quality/](https://github.com/KratosDataGod/KratosForge/pull/176)): the independent code-quality gate that gives the release manager PASS, CONDITIONAL PASS or FAIL; tracked here as PB-103, a blocker because QA-001 and QA-002 lose data. Routed to other owners: QA-001, QA-002 and QA-009 Prove; QA-003, QA-004, QA-006, QA-007 and QA-010 Codebase audit and hardening; QA-005 Enterprise governance; QA-008 wording FinOps first (PR #174), then Prove, Local data engine, governance and Codebase audit and hardening for their own files, and UX and simplicity oversight for the README and top-level docs; QA-012 and QA-016 Enterprise readiness; QA-015 Release management; QA-019 folded into UX-018 and QA-020 into UX-021 |
| Optimize central lakehouse | PR-OPT-001..009 | Its project thread, from Chris's Optimize brief of 2026-10-18: a shared optimization lakehouse (fdopt_ tables), local execution and optimization savings tracking, reporting, offline sync, multiple lakehouses, security and its own cost accounting; tracked here as PB-104. Works with the Administration and FinOps sprint on CU labels (PB-050) and measured CU import (PB-089). Its Cost and savings tab replaces Monitor > Cost (unit testing item 36) |
| Simplified incident management | none yet | Its project thread, from Chris's unit testing on 2026-10-18 (item 33): detect, triage and hand off incidents, stored in a central lakehouse or handed to ServiceNow or Jira; tracked here as PB-105. Builds on the Workload management thread's incidents (PB-047) |
| Master product (unassigned) | none | Items found in this assessment that no program owns yet; the product owner assigns them |

Git functionality appears only as tracking rows owned by the Git-native program (PB-040, PB-041,
PB-097). AI capabilities are provider-neutral: the backlog contains no embedded assistant, model
API key or provider-specific integration, only the MCP and local API work of the AI integration
program.

## Deduplication

Before adding an item, search this file and each program's plan for the same problem. When two
requests describe one problem, keep one item, list the other in `duplicates` with where it came
from, and keep the stricter acceptance criteria. In this first pass:

- The "calibrate cost estimates" gap from the inventory is merged into FINOPS-001 (PB-050).
- The "column completion" and "debugger" gaps were already Prove plan items (#12, #44); they are
  tracked, not restated (PB-027, PB-026).
- Enterprise gap-analysis rows marked DUPLICATE (FD-109..124, 127, 128, 132..135) are tracked once,
  under the program the gap analysis already names.
- The ten-flow tenant smoke test (PB-002) and FD-101's live test harness overlap: the harness is the
  tool, the smoke test is the run. PB-002 covers the run; FD-101 stays with enterprise readiness.

## Summary

<!-- BEGIN GENERATED: summary -->
| Category | P0 | P1 | P2 | P3 | Total |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Local Development and Execution](#local-development-and-execution) | 1 | 3 | 2 | 1 | 7 |
| [SQL, Python, and Notebook Development](#sql-python-and-notebook-development) | 0 | 1 | 6 | 5 | 12 |
| [Data Engineering and Transformation](#data-engineering-and-transformation) | 0 | 0 | 5 | 0 | 5 |
| [Pipelines and Orchestration](#pipelines-and-orchestration) | 0 | 1 | 4 | 4 | 9 |
| [Fabric Integration and Deployment](#fabric-integration-and-deployment) | 1 | 1 | 6 | 5 | 13 |
| [Enterprise Shared Services](#enterprise-shared-services) | 0 | 1 | 2 | 2 | 5 |
| [Data Governance and Quality](#data-governance-and-quality) | 0 | 3 | 9 | 0 | 12 |
| [Developer Experience and Productivity](#developer-experience-and-productivity) | 0 | 3 | 11 | 4 | 18 |
| [Enterprise Administration and FinOps](#enterprise-administration-and-finops) | 0 | 4 | 5 | 5 | 14 |
| [Extensibility, APIs, CLI, and MCP](#extensibility-apis-cli-and-mcp) | 0 | 3 | 2 | 3 | 8 |
| [Security and Enterprise Readiness](#security-and-enterprise-readiness) | 3 | 8 | 2 | 0 | 13 |
| [Reliability, Testing, and Performance](#reliability-testing-and-performance) | 2 | 5 | 6 | 0 | 13 |
| **Total** | **7** | **33** | **60** | **29** | **129** |
<!-- END GENERATED: summary -->

States: Proposed (not yet approved), Approved (the product owner said go), In progress, In review
(a PR exists), Accepted (passed the [implementation review](IMPLEMENTATION_REVIEW_PROCESS.md)),
Rejected, Deferred. Only the product owner moves an item to Approved, and only an implementation
review moves it to Accepted; a merge alone does neither.

<!-- BEGIN GENERATED: items -->
## Local Development and Execution

| Id | Item | Priority | Owner | Effort | State |
| --- | --- | --- | --- | --- | --- |
| [PB-012](#pb-012) | Published Spark API compatibility matrix for this PC | P1 | Prove | M | Accepted |
| [PB-013](#pb-013) | Fix local-parity defects that give wrong answers | P1 | Master product (unassigned) | M | Accepted |
| [PB-014](#pb-014) | AST-based compatibility analyzer with an Unknown outcome | P1 | Prove | M | Accepted |
| [PB-015](#pb-015) | Write semantics for MERGE, UPDATE and DELETE on this PC | P2 | Prove | L | In progress |
| [PB-016](#pb-016) | Reproducible environments and Fabric Environment items | P2 | Prove | L | In progress |
| [PB-099](#pb-099) | Local data engine and OneLake publishing program | P0 | Local data engine and OneLake publishing | XL | In progress |
| [PB-117](#pb-117) | Snowflake pillar: audit, ADRs and parity matrix | P3 | Fabric and Databricks unified development | M | Accepted |

### PB-012

**Published Spark API compatibility matrix for this PC** · P1 (score 3.51) · M · confidence High · Accepted

- **Problem:** Notebook authors can't tell which PySpark and notebookutils calls work on the PC before they hit an error; docs list some gaps by hand and the code differs from them in places.
- **Proposed capability:** A matrix of every supported, partial and refused Spark, Spark SQL and notebookutils call, generated from the parity tests on each build and published in the docs and the Prove panel.
- **Current-state evidence:** sidecar/fabric_desktop/spark_local.py raises for MERGE/UPDATE/DELETE and ignores partitionBy and reader schema(); docs/notebooks.md lists limits by hand; No generated list exists; No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted with Documented Limitations (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4); limitations: MERGE, UPDATE and DELETE, partitionBy and RDDs aren't supported. The page says local results aren't claimed to match Fabric.
- **Inventory features:** [FEAT-NB-04](FEATURE_INVENTORY.md#feat-nb-04), [FEAT-NB-05](FEATURE_INVENTORY.md#feat-nb-05), [FEAT-SQL-02](FEATURE_INVENTORY.md#feat-sql-02)
- **Dependencies:** none
- **Owner:** Prove (FD-111, Prove plan Stage 2)
- **Pull requests:** [#393](https://github.com/KratosDataGod/KratosForge/pull/393)
- **Acceptance criteria:**
    - Each row names the call, its status on the PC (works, differs, refused) and the test that proves it
    - CI fails when a test-backed row changes status without the matrix changing
    - The docs page states that local results are not claimed equivalent to Fabric unless a proof says so

### PB-013

**Fix local-parity defects that give wrong answers** · P1 (score 2.56) · M · confidence High · Accepted

- **Problem:** Several local behaviors differ silently from Fabric or from the app's own UI: a notebook using variableLibrary is flagged Fabric-only, %%sql MERGE cells report ok, notebookutils.session is missing though documented, insertInto defaults to errorifexists, and scheduled runs execute frozen cells that UI runs skip.
- **Proposed capability:** Each defect fixed or turned into an explicit, visible refusal, with a regression test per defect.
- **Current-state evidence:** fabric_run.py _FABRIC_ONLY includes notebookutils.variableLibrary; notebook.py %%sql MERGE path prints a note and returns ok; notebookutils_local.py docstring names session; attribute absent; local_schedules.py runs all cells; notebook.js skips frozen cells (inference from code reading); Re-checked 2026-10-25: all five defects are fixed on main (pr-ready/PB-013.md); No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4)
- **Inventory features:** [FEAT-NB-04](FEATURE_INVENTORY.md#feat-nb-04), [FEAT-NB-05](FEATURE_INVENTORY.md#feat-nb-05), [FEAT-NB-07](FEATURE_INVENTORY.md#feat-nb-07), [FEAT-SQL-02](FEATURE_INVENTORY.md#feat-sql-02), [FEAT-ORC-01](FEATURE_INVENTORY.md#feat-orc-01)
- **Dependencies:** none
- **Owner:** Master product (unassigned) (FD-111 (analyzer is separate, PB-014))
- **Mandatory (required):** Wrong-answer defects in local execution undermine the core promise and the rule that local results are never claimed equivalent without proof.
- **Pull requests:** [#410](https://github.com/KratosDataGod/KratosForge/pull/410), [#692](https://github.com/KratosDataGod/KratosForge/pull/692), [#762](https://github.com/KratosDataGod/KratosForge/pull/762), [#771](https://github.com/KratosDataGod/KratosForge/pull/771), [#890](https://github.com/KratosDataGod/KratosForge/pull/890)
- **Story issues:** [#851](https://github.com/KratosDataGod/KratosForge/issues/851)
- **Implementation package:** [pr-ready/PB-013.md](pr-ready/PB-013.md)
- **Acceptance criteria:**
    - compute_check reports a variableLibrary notebook as able to run on the PC
    - A %%sql MERGE, UPDATE or DELETE cell ends with a 'skipped on this PC' status and Run all stops
    - notebookutils.session, lakehouse and connections raise a message that says what to do instead
    - Scheduled and UI runs treat frozen cells the same way, covered by one test

### PB-014

**AST-based compatibility analyzer with an Unknown outcome** · P1 (score 2.73) · M · confidence Medium · Accepted

- **Problem:** The compute check is a regex scan, so it misses aliased imports and can't say 'not sure'.
- **Proposed capability:** A Python AST analyzer that reports, per cell, runs on PC / runs in Fabric / unknown with the reason, shared by Runs on, Prove and the advisor.
- **Current-state evidence:** fabric_run.py compute_check reads Python cells' AST (PB-014 branch): aliased and from-imports, SQL kept in variables, an Unknown status per side; Prove, Validate, the advisor and the risk check read it. Unknown in the ribbon is not built yet.; docs/product/enterprise-gap-analysis.md FD-111 partial; compute_check parses each Python cell, follows aliases and assignments, follows %run and notebook.run into notebooks on this PC, and reports Unknown with a reason; Prove, Validate, the advisor and the risk check read Unknown as not blocked and not fine (#1190, #1262, #1275, #1300, #1305, #1324) on main at b3c5b223. Criterion 2 (Unknown shown in the ribbon) not confirmed here: the notebook's note shows only for blockers; Implementation review docs/product/reviews/PB-014-1190.md (2026-10-31): Changes Required on criterion 2 only; the notebook doesn't show Unknown cells. Criteria 1 and 3 are met; Chris chose 'UX mockup first' for showing Unknown cells in the notebook on the decision card, 2026-11-02, project message cmsg_018T4o2pQdpbLBNhHpgVNNGp7wX9jGv3RDs2b4yLmUw237; criterion 2 stays as written; The notebook names the cells the check can't read in a grey note of their own, with reason and line, built from the mockup Chris approved on 2026-11-02 (#1663) on main at 9367abf7; criterion 2 to be re-reviewed; Re-review of criterion 2 in docs/product/reviews/PB-014-1190.md (2026-11-02): met (#1663); recommend Accept; Re-review in docs/product/reviews/PB-014-1190.md: Accepted (Chris chose 'Accept all four as recommended' on the decision card, 2026-11-03, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpUAPuMuwCvujJpe76xnHm5f); criterion 2's ribbon is met by the notebook's compute note, per the mockup Chris approved
- **Inventory features:** [FEAT-NB-07](FEATURE_INVENTORY.md#feat-nb-07)
- **Dependencies:** [PB-013](#pb-013)
- **Owner:** Prove (FD-111)
- **Pull requests:** [#1190](https://github.com/KratosDataGod/KratosForge/pull/1190), [#1262](https://github.com/KratosDataGod/KratosForge/pull/1262), [#1275](https://github.com/KratosDataGod/KratosForge/pull/1275), [#1300](https://github.com/KratosDataGod/KratosForge/pull/1300), [#1305](https://github.com/KratosDataGod/KratosForge/pull/1305), [#1324](https://github.com/KratosDataGod/KratosForge/pull/1324), [#1663](https://github.com/KratosDataGod/KratosForge/pull/1663)
- **Acceptance criteria:**
    - Aliased and from-imports are recognized
    - Unknown is a distinct result shown in the ribbon
    - Prove and Runs on read the same analyzer output

### PB-015

**Write semantics for MERGE, UPDATE and DELETE on this PC** · P2 (score 2.25) · L · confidence Medium · In progress

- **Problem:** Spark notebooks that MERGE or UPDATE must run in Fabric today, so the most common incremental pattern costs capacity during development.
- **Proposed capability:** spark.sql MERGE/UPDATE/DELETE and DeltaTable merge executed through delta-rs on the PC, with the Fabric Delta profile check, behind a Preview flag.
- **Current-state evidence:** spark_local.py raises for MERGE, UPDATE, DELETE; meta/engine.py already merges with delta-rs for metadata runs; MERGE INTO (#933) and UPDATE and DELETE (#1028) run on this PC as Preview, and the run check judges them against the notebook's lakehouse (#1054) on main at 02118fa4. Criterion 4: Prove takes Spark notebooks (proof_spark.py), and a MERGE, UPDATE and DELETE proof matched with Apache Spark 3.5 and Delta 3.2 standing in for Fabric; the live run in Fabric waits on Chris's yes; Prove takes Spark notebooks with MERGE, UPDATE and DELETE: in Fabric the proof copy's first cell points Spark at the proof, tested with a real Spark and Delta standing in for Fabric (#1157) on main at 0c96c9ce. Criterion 4's live Prove run is still to do; MERGE on deletion-vector and column-mapped tables; DeltaTable.merge without .alias() refused as in delta-spark (#3464) on main at c8511f1b; A merge's struct field isn't taken for an unknown qualifier (#3528) on main at ef315da8; MERGE, UPDATE and DELETE give Spark's answers and every refusal is named (#3637) on main at d126dc08
- **Inventory features:** [FEAT-NB-04](FEATURE_INVENTORY.md#feat-nb-04)
- **Dependencies:** [PB-012](#pb-012), Overlaps FD-LDE-005 local Delta: the LDE thread builds create, append, overwrite and time travel; MERGE, UPDATE and DELETE semantics stay with this item (owners per docs/local-data-engine-plan.md section 3, PR #126)
- **Owner:** Prove (Prove plan (local Spark coverage))
- **Pull requests:** [#933](https://github.com/KratosDataGod/KratosForge/pull/933), [#1028](https://github.com/KratosDataGod/KratosForge/pull/1028), [#1054](https://github.com/KratosDataGod/KratosForge/pull/1054), [#1157](https://github.com/KratosDataGod/KratosForge/pull/1157), [#1272](https://github.com/KratosDataGod/KratosForge/pull/1272), [#3464](https://github.com/KratosDataGod/KratosForge/pull/3464), [#3528](https://github.com/KratosDataGod/KratosForge/pull/3528), [#3637](https://github.com/KratosDataGod/KratosForge/pull/3637)
- **Story issues:** [#848](https://github.com/KratosDataGod/KratosForge/issues/848)
- **Acceptance criteria:**
    - The parity suite covers MERGE with matched/not-matched clauses, UPDATE and DELETE
    - Written tables pass the Fabric Delta profile check
    - Unsupported clauses are refused with a named reason
    - A Prove run of a MERGE notebook verifies equal outputs on PC and Fabric before the Preview tag is removed

### PB-016

**Reproducible environments and Fabric Environment items** · P2 (score 1.9) · L · confidence Low · In progress

- **Problem:** Packages differ between the PC and Fabric and nothing installs or pins them; Fabric Environment items can't be read or attached.
- **Proposed capability:** Environment profiles that pin packages for the PC and map to a Fabric Environment item's libraries and Spark settings.
- **Current-state evidence:** envprofile.py classifies imports only; fabric_api.py has no Environment item calls; Notebook environments install from the IT wheel folder, then PyPI if policy allows (#1765, Preview) on main at 9b7848eb; Package source decided by the product owner on 2026-11-03 (10:09 UTC): the IT-approved wheel folder first, then PyPI only if policy allows; shipped in #1765
- **Inventory features:** [FEAT-PRV-04](FEATURE_INVENTORY.md#feat-prv-04), [FEAT-FAB-09](FEATURE_INVENTORY.md#feat-fab-09)
- **Dependencies:** none
- **Owner:** Prove (FD-109)
- **Pull requests:** [#906](https://github.com/KratosDataGod/KratosForge/pull/906), [#942](https://github.com/KratosDataGod/KratosForge/pull/942), [#1765](https://github.com/KratosDataGod/KratosForge/pull/1765)
- **Story issues:** [#899](https://github.com/KratosDataGod/KratosForge/issues/899), [#941](https://github.com/KratosDataGod/KratosForge/issues/941)
- **Acceptance criteria:**
    - A notebook's profile installs the same versions on the PC that its Fabric Environment declares
    - The app can attach a notebook to an existing Environment item
    - Drift between PC and Fabric versions is shown before a run

### PB-099

**Local data engine and OneLake publishing program** · P0 (score 2.3) · XL · confidence Low · In progress

- **Problem:** Local files and SQL transformations can't be developed in a persistent local engine and published to OneLake with validation, publish history and incremental sync, without Fabric capacity.
- **Proposed capability:** Owned and specified by the Local data engine and OneLake publishing thread (FD-LDE-001..020); not restated here. Its plan (docs/local-data-engine-plan.md section 3) names the owner of each story; stories owned by other threads are FD-LDE-003 and 014 (SQL thread) and the FD-114/117 base of FD-LDE-011 (staged roadmap).
- **Current-state evidence:** DuckDB, sqlglot and delta-rs already in the engine (sql.py, spark_local.py, publish.py, meta/store.py); Audit, story owners and PR plan in docs/local-data-engine-plan.md (PR #126, which also carries FD-LDE-001/002); DuckDB 2.0 readiness (#1341 parts: #1343 to #1357), sqlglot range tested at both ends (#1274), and OneLake reads, writes, shortcut checks and leases wait out throttling (#1291, #1293, #1327) on main at b3c5b223; DuckDB 2.0: every engine Arrow reader, notebook SQL cells and the TPC-H notebook read relations, and CI runs the engine suite on 2.0 (#1355, #1490, #1498, #1502) on main at 063b84ed; 2.0 is still not allowed in pyproject; pyproject allows DuckDB 2 after the whole engine suite passed on 2.0 (#1401, decision D-E10); the app keeps duckdb==1.5.6 on main at 761a7949; Local T-SQL casts, LIKE ranges, DATEDIFF and window averages; OneLake leases judged on OneLake's clock; publish overwrites commit against the version read; value-changing appends stop; a start-up and SQL benchmark with a baseline (#1608) on main at 32cbd98f; Direct Lake reads the zstd tables this app writes, checked live (#1755) on main at 9b7848eb; A seeded kill test for local Delta writes runs in CI on Linux and Windows (#2375) on main at d5a867c0; OneLake table writes outlast their token (#2439); local data projects flush each Delta commit to disk and their database is tested after a killed engine (#2490, #2497) and say a full temp drive instead of Out of Memory (#2478); a DuckDB relation result pages, searches and downloads (#2475) on main at 47416473; Local data projects read Delta tables under folders with a space, a non-ASCII letter or % (#2502) and refuse a Delta write Windows can't read back with long paths off (#2519) on main at 86c07814; A refused or failed Delta write closes its reader so the next query works (#2542); local MERGE with no ON clause says so (#2528) on main at 7c3dbd0e; Local data finishes a query's record in one step and reads it under a lock (#2677) on main at a13d0a0f; A Delta reader matrix for the Fabric-safe profile's features (#2722); a table outside the profile names the feature and the readers it would break (#2723) on main at 7bd752a5; One data-integrity test per Delta reader-matrix row (#2753); a query past its memory limit names the setting to change (#2754) on main at 58a112e4; FOR TIMESTAMP AS OF reads local Delta tables as they were (#2865); a folder whose name contains _delta_log lists its files (#2890) on main at 8838a247; Delta tables with deletion vectors and column mapping read correctly (#2924); a local Delta write killed at each commit step, and Compact clears a staged _last_checkpoint (#2972) on main at 7be2906d; Writes to Delta tables use deletion vectors and column mapping by default, and a refused table names the reader that can't read it (#2971, the product owner's typed 2026-11-17 'new delta features should be on by default') on main at ad1ac4cf; The local table list doesn't wait for a running query (#3045) on main at 1719d5db; The next statement reads another writer's commit to a project Delta table (#3075, WR-243); change data feed reads answer as Databricks documents (#3076, WR-317) on main at 75bf5b39; Each table chooses its Delta features at publish, with a typed confirm when a reader can't read them (#3122) on main at ea988e99; Change data feed caps version digits before reading them (#3164, WR-317 follow-ups) on main at 0fdeb4d7; Delta file paths compared and opened by every spelling across cleanup, preview, V-Order and readStream (#3230) on main at a73ebb71; One OPTIMIZE, VACUUM or RESTORE of a table at a time on this PC, so overlapping compactions no longer double rows (#3391); time travel inside the kept history survives Delta log cleanup (#3361) on main at 3b422564; Local data project names like NUL or COM1 allowed, and a folder with a device-name part refused by name (#3453) on main at 26c78c04; A script that creates a Delta table can write it in its later statements (#3447) on main at c8511f1b
- **Inventory features:** [FEAT-SQL-01](FEATURE_INVENTORY.md#feat-sql-01), [FEAT-NB-11](FEATURE_INVENTORY.md#feat-nb-11), [FEAT-ONE-05](FEATURE_INVENTORY.md#feat-one-05)
- **Dependencies:** Overlaps UX-004 screens for local data projects (Local data engine) (UX and simplicity backlog, PB-102), Overlaps HD-034 fresh token before long writes (local data engine); HD-001..004 Delta commit, profile and OneLake path guards (P0, hardening thread) (Codebase audit and hardening backlog, PB-101)
- **Owner:** Local data engine and OneLake publishing (FD-LDE-001..020)
- **Priority set by the product owner:** P0 (Chris (product owner), 2026-10-17): Local execution without Fabric capacity is the product's core mission; build FD-LDE-001..020 as P0 despite its size
- **Merged duplicates:** Overlaps PB-021..PB-025 and PB-020 (SQL sprint: SQL editor, dialect, execution, connectivity, local Warehouse); Overlaps PB-015 (local Delta writes), PB-019 (incremental), PB-067 (large datasets), PB-050/PB-090 (FinOps), PB-079 (TOML job runner) and the metadata framework
- **Pull requests:** [#580](https://github.com/KratosDataGod/KratosForge/pull/580), [#588](https://github.com/KratosDataGod/KratosForge/pull/588), [#609](https://github.com/KratosDataGod/KratosForge/pull/609), [#610](https://github.com/KratosDataGod/KratosForge/pull/610), [#612](https://github.com/KratosDataGod/KratosForge/pull/612), [#620](https://github.com/KratosDataGod/KratosForge/pull/620), [#622](https://github.com/KratosDataGod/KratosForge/pull/622), [#628](https://github.com/KratosDataGod/KratosForge/pull/628), [#631](https://github.com/KratosDataGod/KratosForge/pull/631), [#1210](https://github.com/KratosDataGod/KratosForge/pull/1210), [#1254](https://github.com/KratosDataGod/KratosForge/pull/1254), [#1268](https://github.com/KratosDataGod/KratosForge/pull/1268), [#1274](https://github.com/KratosDataGod/KratosForge/pull/1274), [#1291](https://github.com/KratosDataGod/KratosForge/pull/1291), [#1293](https://github.com/KratosDataGod/KratosForge/pull/1293), [#1304](https://github.com/KratosDataGod/KratosForge/pull/1304), [#1326](https://github.com/KratosDataGod/KratosForge/pull/1326), [#1327](https://github.com/KratosDataGod/KratosForge/pull/1327), [#1338](https://github.com/KratosDataGod/KratosForge/pull/1338), [#1342](https://github.com/KratosDataGod/KratosForge/pull/1342), [#1343](https://github.com/KratosDataGod/KratosForge/pull/1343), [#1344](https://github.com/KratosDataGod/KratosForge/pull/1344), [#1345](https://github.com/KratosDataGod/KratosForge/pull/1345), [#1346](https://github.com/KratosDataGod/KratosForge/pull/1346), [#1349](https://github.com/KratosDataGod/KratosForge/pull/1349), [#1355](https://github.com/KratosDataGod/KratosForge/pull/1355), [#1356](https://github.com/KratosDataGod/KratosForge/pull/1356), [#1357](https://github.com/KratosDataGod/KratosForge/pull/1357), [#1363](https://github.com/KratosDataGod/KratosForge/pull/1363), [#1401](https://github.com/KratosDataGod/KratosForge/pull/1401), [#1490](https://github.com/KratosDataGod/KratosForge/pull/1490), [#1498](https://github.com/KratosDataGod/KratosForge/pull/1498), [#1502](https://github.com/KratosDataGod/KratosForge/pull/1502), [#1512](https://github.com/KratosDataGod/KratosForge/pull/1512), [#1572](https://github.com/KratosDataGod/KratosForge/pull/1572), [#1573](https://github.com/KratosDataGod/KratosForge/pull/1573), [#1576](https://github.com/KratosDataGod/KratosForge/pull/1576), [#1578](https://github.com/KratosDataGod/KratosForge/pull/1578), [#1582](https://github.com/KratosDataGod/KratosForge/pull/1582), [#1583](https://github.com/KratosDataGod/KratosForge/pull/1583), [#1585](https://github.com/KratosDataGod/KratosForge/pull/1585), [#1586](https://github.com/KratosDataGod/KratosForge/pull/1586), [#1588](https://github.com/KratosDataGod/KratosForge/pull/1588), [#1591](https://github.com/KratosDataGod/KratosForge/pull/1591), [#1598](https://github.com/KratosDataGod/KratosForge/pull/1598), [#1599](https://github.com/KratosDataGod/KratosForge/pull/1599), [#1600](https://github.com/KratosDataGod/KratosForge/pull/1600), [#1602](https://github.com/KratosDataGod/KratosForge/pull/1602), [#1608](https://github.com/KratosDataGod/KratosForge/pull/1608), [#1610](https://github.com/KratosDataGod/KratosForge/pull/1610), [#1611](https://github.com/KratosDataGod/KratosForge/pull/1611), [#1612](https://github.com/KratosDataGod/KratosForge/pull/1612), [#1613](https://github.com/KratosDataGod/KratosForge/pull/1613), [#1615](https://github.com/KratosDataGod/KratosForge/pull/1615), [#1616](https://github.com/KratosDataGod/KratosForge/pull/1616), [#1618](https://github.com/KratosDataGod/KratosForge/pull/1618), [#1619](https://github.com/KratosDataGod/KratosForge/pull/1619), [#1620](https://github.com/KratosDataGod/KratosForge/pull/1620), [#1621](https://github.com/KratosDataGod/KratosForge/pull/1621), [#1623](https://github.com/KratosDataGod/KratosForge/pull/1623), [#1628](https://github.com/KratosDataGod/KratosForge/pull/1628), [#1629](https://github.com/KratosDataGod/KratosForge/pull/1629), [#1631](https://github.com/KratosDataGod/KratosForge/pull/1631), [#1639](https://github.com/KratosDataGod/KratosForge/pull/1639), [#1654](https://github.com/KratosDataGod/KratosForge/pull/1654), [#1686](https://github.com/KratosDataGod/KratosForge/pull/1686), [#1711](https://github.com/KratosDataGod/KratosForge/pull/1711), [#1712](https://github.com/KratosDataGod/KratosForge/pull/1712), [#1755](https://github.com/KratosDataGod/KratosForge/pull/1755), [#2194](https://github.com/KratosDataGod/KratosForge/pull/2194), [#2212](https://github.com/KratosDataGod/KratosForge/pull/2212), [#2248](https://github.com/KratosDataGod/KratosForge/pull/2248), [#2273](https://github.com/KratosDataGod/KratosForge/pull/2273), [#2277](https://github.com/KratosDataGod/KratosForge/pull/2277), [#2375](https://github.com/KratosDataGod/KratosForge/pull/2375), [#2439](https://github.com/KratosDataGod/KratosForge/pull/2439), [#2475](https://github.com/KratosDataGod/KratosForge/pull/2475), [#2478](https://github.com/KratosDataGod/KratosForge/pull/2478), [#2490](https://github.com/KratosDataGod/KratosForge/pull/2490), [#2497](https://github.com/KratosDataGod/KratosForge/pull/2497), [#2502](https://github.com/KratosDataGod/KratosForge/pull/2502), [#2519](https://github.com/KratosDataGod/KratosForge/pull/2519), [#2528](https://github.com/KratosDataGod/KratosForge/pull/2528), [#2542](https://github.com/KratosDataGod/KratosForge/pull/2542), [#2677](https://github.com/KratosDataGod/KratosForge/pull/2677), [#2722](https://github.com/KratosDataGod/KratosForge/pull/2722), [#2723](https://github.com/KratosDataGod/KratosForge/pull/2723), [#2753](https://github.com/KratosDataGod/KratosForge/pull/2753), [#2754](https://github.com/KratosDataGod/KratosForge/pull/2754), [#2865](https://github.com/KratosDataGod/KratosForge/pull/2865), [#2890](https://github.com/KratosDataGod/KratosForge/pull/2890), [#2924](https://github.com/KratosDataGod/KratosForge/pull/2924), [#2971](https://github.com/KratosDataGod/KratosForge/pull/2971), [#2972](https://github.com/KratosDataGod/KratosForge/pull/2972), [#3045](https://github.com/KratosDataGod/KratosForge/pull/3045), [#3075](https://github.com/KratosDataGod/KratosForge/pull/3075), [#3076](https://github.com/KratosDataGod/KratosForge/pull/3076), [#3122](https://github.com/KratosDataGod/KratosForge/pull/3122), [#3164](https://github.com/KratosDataGod/KratosForge/pull/3164), [#3230](https://github.com/KratosDataGod/KratosForge/pull/3230), [#3361](https://github.com/KratosDataGod/KratosForge/pull/3361), [#3391](https://github.com/KratosDataGod/KratosForge/pull/3391), [#3447](https://github.com/KratosDataGod/KratosForge/pull/3447), [#3453](https://github.com/KratosDataGod/KratosForge/pull/3453)
- **Acceptance criteria:**
    - As defined in FD-LDE-001..020 by its owning thread
    - Each story's overlap with an existing item follows the owner named in that plan

### PB-117

**Snowflake pillar: audit, ADRs and parity matrix** · P3 (score 1.56) · M · confidence Medium · Accepted

- **Problem:** Snowflake is one of the three target platforms and has no work at all.
- **Proposed capability:** An evidence-based plan: what Snowflake development can run on the PC, what needs a live account, and how it fits the engine registry and connection profiles.
- **Current-state evidence:** No Snowflake code or docs on main; Story KF-SNOWFLAKE-RESEARCH in the orchestration plan (#864), queue priority P4; #993 (SF-00 engine registry) and #995 (SF-04 SQL on this PC) merged as Preview; 114 Snowflake function calls are compared with the values Snowflake's SQL reference documents, and the docs table is generated from that check (#1202, no Snowflake account used) on main at f3750b9d; Checked in the acceptance review /mnt/project-files/orchestrator/acceptance-review-2026-10-30.md: Accepted (Chris chose 'Accept all six' on the decision card, 2026-11-01, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpHEi2797KQ2xEh3mRcFsM8K)
- **Inventory features:** [FEAT-EXT-05](FEATURE_INVENTORY.md#feat-ext-05)
- **Dependencies:** No code and no Snowflake account spend before Chris's go
- **Owner:** Fabric and Databricks unified development (KF-SNOWFLAKE-RESEARCH)
- **Pull requests:** [#993](https://github.com/KratosDataGod/KratosForge/pull/993), [#995](https://github.com/KratosDataGod/KratosForge/pull/995), [#1202](https://github.com/KratosDataGod/KratosForge/pull/1202), [#1225](https://github.com/KratosDataGod/KratosForge/pull/1225), [#1248](https://github.com/KratosDataGod/KratosForge/pull/1248), [#1321](https://github.com/KratosDataGod/KratosForge/pull/1321)
- **Story issues:** [#853](https://github.com/KratosDataGod/KratosForge/issues/853)
- **Acceptance criteria:**
    - A parity matrix like databricks/parity-matrix.md, with official sources for each row
    - ADRs for sign-in, the engine adapter and what never runs inside the engine process
    - A sliced plan of independently reviewable PRs

## SQL, Python, and Notebook Development

| Id | Item | Priority | Owner | Effort | State |
| --- | --- | --- | --- | --- | --- |
| [PB-020](#pb-020) | Local Warehouse simulation | P3 | SQL development sprint | XL | Proposed |
| [PB-021](#pb-021) | SQL editor with IntelliSense and formatting | P2 | SQL development sprint | M | Accepted |
| [PB-022](#pb-022) | Fabric SQL dialect compatibility analyzer | P1 | SQL development sprint | M | Accepted |
| [PB-023](#pb-023) | Managed SQL execution with cancel and streaming | P2 | SQL development sprint | M | Accepted |
| [PB-024](#pb-024) | Native Warehouse connectivity | P3 | Build full warehouse development experience | L | In review |
| [PB-025](#pb-025) | SQL object explorer | P2 | Build full warehouse development experience | M | Accepted |
| [PB-026](#pb-026) | Notebook debugger | P3 | Prove | L | Accepted |
| [PB-027](#pb-027) | Column completion for attached tables | P2 | Prove | S | Accepted |
| [PB-028](#pb-028) | Package install magics that work on this PC | P2 | Prove | S | Accepted |
| [PB-106](#pb-106) | Warehouse development program | P2 | Build full warehouse development experience | XL | In progress |
| [PB-114](#pb-114) | Fabric SQL database connectivity | P3 | Build full warehouse development experience | L | Proposed |
| [PB-118](#pb-118) | Databricks notebook conversion says what it could not carry over | P3 | Fabric and Databricks unified development | S | Accepted |

### PB-020

**Local Warehouse simulation** · P3 (score 1.21) · XL · confidence Low · Proposed

- **Problem:** Warehouse T-SQL can only be tested against Fabric compute.
- **Proposed capability:** Owned and specified by the SQL development sprint (SQL-006).
- **Current-state evidence:** No local T-SQL engine in the repo
- **Inventory features:** [FEAT-FAB-11](FEATURE_INVENTORY.md#feat-fab-11)
- **Dependencies:** [PB-022](#pb-022), Overlaps FD-LDE-004 T-SQL compatibility (LDE thread, on SQL-002's profiles) and FD-LDE-012 local TDS endpoint (LDE thread, only after Chris's go) (owners per docs/local-data-engine-plan.md section 3, PR #126)
- **Owner:** SQL development sprint (SQL-006)
- **Acceptance criteria:**
    - As defined in SQL-006 by its owning thread

### PB-021

**SQL editor with IntelliSense and formatting** · P2 (score 2.42) · M · confidence High · Accepted

- **Problem:** The SQL page is a plain textarea with no completion or formatting.
- **Proposed capability:** Owned and specified by the SQL development sprint (SQL-001).
- **Current-state evidence:** app/ui/app.js SQL page uses a textarea; PR #118 merged 2026-10-17; awaiting implementation review; No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4)
- **Inventory features:** [FEAT-SQL-01](FEATURE_INVENTORY.md#feat-sql-01)
- **Dependencies:** Overlaps FD-LDE-003 local SQL in the editor: the SQL thread owns the editor; the LDE thread supplies the local engine calls (owners per docs/local-data-engine-plan.md section 3, PR #126)
- **Owner:** SQL development sprint (SQL-001)
- **Pull requests:** [#118](https://github.com/KratosDataGod/KratosForge/pull/118)
- **Acceptance criteria:**
    - As defined in SQL-001 by its owning thread

### PB-022

**Fabric SQL dialect compatibility analyzer** · P1 (score 2.73) · M · confidence Medium · Accepted

- **Problem:** Spark SQL translated to DuckDB can succeed locally and still fail in Fabric (or the reverse), and nothing says so.
- **Proposed capability:** Owned and specified by the SQL development sprint (SQL-002).
- **Current-state evidence:** sql.py translates with sqlglot without a compatibility report; PR #120 merged 2026-10-17; awaiting implementation review; No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4)
- **Inventory features:** [FEAT-SQL-01](FEATURE_INVENTORY.md#feat-sql-01), [FEAT-FAB-11](FEATURE_INVENTORY.md#feat-fab-11)
- **Dependencies:** Overlaps FD-LDE-004 T-SQL translation (LDE thread, built on SQL-002's profiles) and FD-LDE-014 SQL compatibility validation (SQL thread) (owners per docs/local-data-engine-plan.md section 3, PR #126)
- **Owner:** SQL development sprint (SQL-002)
- **Pull requests:** [#120](https://github.com/KratosDataGod/KratosForge/pull/120)
- **Acceptance criteria:**
    - As defined in SQL-002 by its owning thread

### PB-023

**Managed SQL execution with cancel and streaming** · P2 (score 2.27) · M · confidence High · Accepted

- **Problem:** SQL queries can't be cancelled, show only the first 1,000 rows, and Download CSV runs the query again.
- **Proposed capability:** Owned and specified by the SQL development sprint (SQL-003).
- **Current-state evidence:** service.py run_sql returns a fixed page; No cancel RPC for SQL; PR #134 merged 2026-10-17; awaiting implementation review; No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4)
- **Inventory features:** [FEAT-SQL-01](FEATURE_INVENTORY.md#feat-sql-01)
- **Dependencies:** Overlaps FD-LDE-003 and FD-LDE-019: the SQL thread owns execution and streaming (SQL-003); the LDE thread supplies engine calls and large-dataset export (owners per docs/local-data-engine-plan.md section 3, PR #126), Overlaps HD-015 external SQL timeout interrupts (Codebase audit and hardening backlog, PB-101)
- **Owner:** SQL development sprint (SQL-003)
- **Pull requests:** [#134](https://github.com/KratosDataGod/KratosForge/pull/134)
- **Acceptance criteria:**
    - As defined in SQL-003 by its owning thread

### PB-024

**Native Warehouse connectivity** · P3 (score 1.55) · L · confidence Medium · In review

- **Problem:** T-SQL developers can't reach a Warehouse, SQL analytics endpoint or Fabric SQL database from the app.
- **Proposed capability:** Owned and specified by the SQL development sprint (SQL-004).
- **Current-state evidence:** SQL-004 read-only warehouse queries (#581) with mssql-python (#580); Warehouse page WH-01 (#636); mssql-python is in sidecar/constraints.txt (#580); a first tenant run on 2026-10-27 led to #808 and #809; Narrowed to warehouses and SQL analytics endpoints (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4); Fabric SQL database moved to PB-114. Stays In review until the ODBC driver licence terms (PB-024 review, finding 2) are settled; acceptance batch 2 of 2026-10-29 (product-management/in-review-acceptance-batch-2.html): kept In review (Chris chose 'Accept all as recommended' on the decision card, 2026-10-30, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpKnZygxfq5AA9Hd5e1zTC9b): Stays open until the end-user terms are settled.
- **Inventory features:** [FEAT-FAB-11](FEATURE_INVENTORY.md#feat-fab-11)
- **Dependencies:** [PB-021](#pb-021), Overlaps FD-LDE-012 and FD-LDE-013 local TDS endpoint and Power BI Desktop (LDE thread, only after Chris's go) (owners per docs/local-data-engine-plan.md section 3, PR #126), End-user terms for the Microsoft ODBC driver the engine ships (counsel)
- **Owner:** Build full warehouse development experience (SQL-004)
- **Pull requests:** [#580](https://github.com/KratosDataGod/KratosForge/pull/580), [#581](https://github.com/KratosDataGod/KratosForge/pull/581), [#636](https://github.com/KratosDataGod/KratosForge/pull/636)
- **Acceptance criteria:**
    - As defined in SQL-004 by its owning thread

### PB-025

**SQL object explorer** · P2 (score 2.29) · M · confidence Medium · Accepted

- **Problem:** There is no tree of schemas, tables, views and procedures for SQL work.
- **Proposed capability:** Owned and specified by the SQL development sprint (SQL-005).
- **Current-state evidence:** Lakehouse explorer lists tables only; WH-02 object explorer (#637) and WH-03 Script as (#638) on the Warehouse page; Implementation review docs/product/reviews/PB-025-637.md: Accepted with Documented Limitations (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4); limitations: None blocking. Findings 1 and 2 (wording, keyboard tree) were fixed in #835.
- **Inventory features:** [FEAT-FAB-11](FEATURE_INVENTORY.md#feat-fab-11)
- **Dependencies:** [PB-024](#pb-024)
- **Owner:** Build full warehouse development experience (SQL-005)
- **Pull requests:** [#637](https://github.com/KratosDataGod/KratosForge/pull/637), [#638](https://github.com/KratosDataGod/KratosForge/pull/638), [#833](https://github.com/KratosDataGod/KratosForge/pull/833), [#835](https://github.com/KratosDataGod/KratosForge/pull/835)
- **Acceptance criteria:**
    - As defined in SQL-005 by its owning thread

### PB-026

**Notebook debugger** · P3 (score 1.6) · L · confidence Medium · Accepted

- **Problem:** There are no breakpoints, stepping or watches; competitors (Databricks, Snowflake, VS Code) offer debugging.
- **Proposed capability:** Breakpoints and stepping in the process kernel, planned by the Prove program.
- **Current-state evidence:** No debugger code; docs/prove/plan.md Stage 5 backlog #44; No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted with Documented Limitations (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4); limitations: Notebooks only, and it needs Run notebooks in their own process.
- **Inventory features:** [FEAT-EXT-04](FEATURE_INVENTORY.md#feat-ext-04)
- **Dependencies:** [PB-073](#pb-073)
- **Owner:** Prove (Prove plan #44)
- **Pull requests:** [#387](https://github.com/KratosDataGod/KratosForge/pull/387)
- **Acceptance criteria:**
    - Set a breakpoint in a cell, step, inspect variables, continue
    - Works only in the process kernel; the ribbon says so otherwise

### PB-027

**Column completion for attached tables** · P2 (score 2.21) · S · confidence High · Accepted

- **Problem:** Completion knows only what the kernel has run, so column names of attached tables aren't offered.
- **Proposed capability:** Completion of table and column names from the attached lakehouse's Delta schemas.
- **Current-state evidence:** notebook.py kernel_complete returned nothing for names not yet in the namespace (smoke); A %%sql cell completes an alias's columns from the table's Delta schema without running a cell, and falls back on cached names offline (#901; test_schema_cache.py, notebook-sql-complete.test.cjs) on main at 0c96c9ce; Checked in the acceptance review /mnt/project-files/orchestrator/acceptance-review-2026-10-30.md: Accepted (Chris chose 'Accept all six' on the decision card, 2026-11-01, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpHEi2797KQ2xEh3mRcFsM8K)
- **Inventory features:** [FEAT-NB-08](FEATURE_INVENTORY.md#feat-nb-08)
- **Dependencies:** none
- **Owner:** Prove (Prove plan #12)
- **Pull requests:** [#901](https://github.com/KratosDataGod/KratosForge/pull/901)
- **Story issues:** [#878](https://github.com/KratosDataGod/KratosForge/issues/878)
- **Acceptance criteria:**
    - Typing a table alias offers its columns without running a cell
    - Works offline from cached schemas

### PB-028

**Package install magics that work on this PC** · P2 (score 2.0) · S · confidence Medium · Accepted

- **Problem:** %pip is skipped with a note, so a missing package fails later; !pip and %%time would be syntax errors.
- **Proposed capability:** %pip and !pip install into the notebook's environment profile, %%time supported.
- **Current-state evidence:** notebook.py magic handling (code reading); No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted with Documented Limitations (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4); limitations: %%spark, %%sparkr and %%csharp still run in Fabric.
- **Inventory features:** [FEAT-NB-06](FEATURE_INVENTORY.md#feat-nb-06)
- **Dependencies:** [PB-016](#pb-016)
- **Owner:** Prove (FD-109)
- **Pull requests:** [#440](https://github.com/KratosDataGod/KratosForge/pull/440), [#515](https://github.com/KratosDataGod/KratosForge/pull/515)
- **Acceptance criteria:**
    - %pip install x installs into the active profile or explains why it can't
    - !pip and %%time no longer raise syntax errors

### PB-106

**Warehouse development program** · P2 (score 2.52) · XL · confidence Medium · In progress

- **Problem:** Fabric warehouse developers write T-SQL in the browser with no local checking, templates, saved work or Git deploy preview.
- **Proposed capability:** Owned and specified by the 'Build full warehouse development experience' thread (WH-01..21, SF-01..06); not restated here. Phases: connect and query, templates and saved work, build and deploy from Git, manage data, then Snowflake.
- **Current-state evidence:** Chris's go 2026-10-24 18:16Z for phases 1-2; WH-01/02/03/04/05/04b/08 merged as #636-#641, #645; Local T-SQL answers as T-SQL for text compares, float text, CONVERT and FORMAT styles, LEFT/RIGHT/TRANSLATE errors and CONCAT (#1622, #1632, #1633, #1635, #1852, #1898), the refused list in the docs is checked by a test (#1869), queries about 3x faster (#1900); Warehouse table detail with profile, a read at a past time and a clone script (#755) on main at a7631920; T-SQL functions on this PC: a generated page checked by CI (#1912), TIMEFROMPARTS runs and OPENJSON is refused by name (#1913), math functions keep T-SQL's types (#1939) on main at de881016; SQL editor: run the statement at the cursor, maximize or hide results, hover cards and signature help (#2582, #2583, #2598); export results as Excel or JSON (#2587); Open in SSMS from the Warehouse page (#2596) on main at af7d786b; SQL page: Plan and Profile for lakehouse queries (#2604, Preview), Copy as rows, CSV, JSON or INSERT statements (#2616); F12 shows the table under the cursor (#2610) on main at 2dc0bc43; SQL editor bookmarks with Ctrl+F2, F2 and Shift+F2 (#2618); the SQL compatibility check reads db..table names and handles SELECT ... INTO (#2632) on main at 7178e900; SQL check: GO splits only on its own line and syntax findings point at the failing token (#2679), clearer Spark SQL wording (#2678); local T-SQL FORMAT N and F keep the whole part at high precision (#2694) on main at a13d0a0f; Local T-SQL matches a Fabric Warehouse at its edges: dates and times (#2783), arithmetic and conversion (#2794), decimal precision and scale (#2770), functions DuckDB runs with another meaning refused by name (#2757); warehouse scripts in BEGIN TRAN ... COMMIT run as one transaction (#2763), a run cut off part way ends with a named error (#2779); editor settings for word wrap, font size and Vim (#2791, Preview) on main at 58a112e4; SQL page (Preview): several statements per run, query parameters, .sql files and result history (#2799), a read-only table diagram (#2795); result grid sort, filter, select, Copy as, value viewer, column statistics and column layout (#2792, #2796, #2798). Local T-SQL matches a Fabric Warehouse or refuses by name: collation (#2790), percentiles (#2804), MERGE and joined UPDATE/DELETE (#2810), declared lengths (#2814), scripts and control flow (#2817), names and views (#2826), security and SET options (#2829), JSON functions (#2841); a live check against a test warehouse as smoke-test flow 17 (#2840) on main at 80cebf61; Local T-SQL matches a Fabric Warehouse or refuses by name: COPY INTO, BULK INSERT and OPENROWSET (#2847), data types (#2870), procedures and functions (#2874), clones and snapshots (#2888), table-valued forms (#2898); exports keep exact values (#2861) and large results never come out short without saying so (#2887) on main at 8838a247; SQL page peek definition (Alt+F12) and F12 to warehouse procedures and functions (#2915); local T-SQL N'...' text (#2925), CTEs (#2954), hints, labels and statistics (#2965); CSV exports guard against formula cells (#2932, the product owner's card 2026-11-17) on main at 7be2906d; SQL page script splitting and stop/restart pinned by tests (#2943); result grid follow-ups (#3004); local T-SQL FORMAT and PARSE (#2952), a named write-write race (#2981), SPACE/REPLICATE, ASCII/UNICODE/CHAR edges (#2978, #3007), TOP PERCENT checks (#2992) on main at ad1ac4cf; Local T-SQL: wide tables and long values (#2999, WR-235), SQL Server's own missing-object messages (#2993, WR-233), CHAR/SPACE/REPLICATE arguments (#3043) on main at 1719d5db; Local T-SQL: SQL Server error numbers and severity (#2996, WR-234), a fuzzed splitter (#3067, WR-236), long leading-zero literals (#3081) on main at 75bf5b39; T-SQL transactions: a failed change keeps nothing, on a warehouse and on this PC (#3135, WR-245); UPPER keeps ß, table PRIMARY KEY, CONVERT of a TIME with a style (#3058) on main at bdb6f251; Local T-SQL MERGE edge cases follow Fabric Warehouse or are refused by name (#3145, WR-244) on main at ea988e99; Local T-SQL pads and collates as Latin1_General_100_BIN2_UTF8 in more places, or says why not (#3179, WR-246) on main at 0fdeb4d7; Local T-SQL overflow and conversion errors in SQL Server's numbers and words (#3248, WR-247); MERGE column placement as a Warehouse does (#3274, WR-253, WR-257) on main at a73ebb71; A refused statement of a T-SQL script is named by its place (#3184, WR-238); a DuckDB query parameter can come first in the select list (#3242) on main at 84a36dd6; A T-SQL MERGE INSERT with no VALUES is refused, not run (#3250) on main at 7b43ff88; Compare data between two tables or queries on the SQL page (#3304, S34, Preview) on main at f679a9ca; Local T-SQL MERGE after WITH gets a warehouse's checks, error 8672 included (#3446, WR-259); DEFAULT flagged as unsupported on Warehouse and the endpoint (#3445, WR-700); Compare data tolerance and page counts fixed (#3431) on main at 26c78c04; Compare data on the warehouse SQL page with its browser tests (#3437, S34, Preview) on main at c8511f1b; DATETIME2FROMPARTS and SMALLDATETIMEFROMPARTS run on the local engine (#3649, WR-740) on main at d126dc08; ISDATE runs on the local engine with a warehouse's rules (#3658, WR-741) on main at 40082b8f
- **Inventory features:** [FEAT-FAB-11](FEATURE_INVENTORY.md#feat-fab-11), [FEAT-SQL-01](FEATURE_INVENTORY.md#feat-sql-01), [FEAT-SQL-03](FEATURE_INVENTORY.md#feat-sql-03)
- **Dependencies:** [PB-024](#pb-024), [PB-025](#pb-025), Decision D1 warehouse writes (Chris), Decision D3 live read query (Chris), Phases 3-5 need Chris's go
- **Owner:** Build full warehouse development experience (WH-01..21, SF-01..06)
- **Merged duplicates:** Absorbs PB-020 local warehouse simulation and the SQL sprint's SQL-004/005 screens
- **Pull requests:** [#636](https://github.com/KratosDataGod/KratosForge/pull/636), [#637](https://github.com/KratosDataGod/KratosForge/pull/637), [#638](https://github.com/KratosDataGod/KratosForge/pull/638), [#639](https://github.com/KratosDataGod/KratosForge/pull/639), [#641](https://github.com/KratosDataGod/KratosForge/pull/641), [#645](https://github.com/KratosDataGod/KratosForge/pull/645), [#660](https://github.com/KratosDataGod/KratosForge/pull/660), [#662](https://github.com/KratosDataGod/KratosForge/pull/662), [#723](https://github.com/KratosDataGod/KratosForge/pull/723), [#727](https://github.com/KratosDataGod/KratosForge/pull/727), [#728](https://github.com/KratosDataGod/KratosForge/pull/728), [#729](https://github.com/KratosDataGod/KratosForge/pull/729), [#730](https://github.com/KratosDataGod/KratosForge/pull/730), [#731](https://github.com/KratosDataGod/KratosForge/pull/731), [#743](https://github.com/KratosDataGod/KratosForge/pull/743), [#745](https://github.com/KratosDataGod/KratosForge/pull/745), [#747](https://github.com/KratosDataGod/KratosForge/pull/747), [#755](https://github.com/KratosDataGod/KratosForge/pull/755), [#774](https://github.com/KratosDataGod/KratosForge/pull/774), [#783](https://github.com/KratosDataGod/KratosForge/pull/783), [#787](https://github.com/KratosDataGod/KratosForge/pull/787), [#808](https://github.com/KratosDataGod/KratosForge/pull/808), [#809](https://github.com/KratosDataGod/KratosForge/pull/809), [#823](https://github.com/KratosDataGod/KratosForge/pull/823), [#912](https://github.com/KratosDataGod/KratosForge/pull/912), [#949](https://github.com/KratosDataGod/KratosForge/pull/949), [#985](https://github.com/KratosDataGod/KratosForge/pull/985), [#1112](https://github.com/KratosDataGod/KratosForge/pull/1112), [#1181](https://github.com/KratosDataGod/KratosForge/pull/1181), [#1622](https://github.com/KratosDataGod/KratosForge/pull/1622), [#1632](https://github.com/KratosDataGod/KratosForge/pull/1632), [#1633](https://github.com/KratosDataGod/KratosForge/pull/1633), [#1635](https://github.com/KratosDataGod/KratosForge/pull/1635), [#1641](https://github.com/KratosDataGod/KratosForge/pull/1641), [#1852](https://github.com/KratosDataGod/KratosForge/pull/1852), [#1869](https://github.com/KratosDataGod/KratosForge/pull/1869), [#1893](https://github.com/KratosDataGod/KratosForge/pull/1893), [#1898](https://github.com/KratosDataGod/KratosForge/pull/1898), [#1900](https://github.com/KratosDataGod/KratosForge/pull/1900), [#1912](https://github.com/KratosDataGod/KratosForge/pull/1912), [#1913](https://github.com/KratosDataGod/KratosForge/pull/1913), [#1939](https://github.com/KratosDataGod/KratosForge/pull/1939), [#2451](https://github.com/KratosDataGod/KratosForge/pull/2451), [#2496](https://github.com/KratosDataGod/KratosForge/pull/2496), [#2582](https://github.com/KratosDataGod/KratosForge/pull/2582), [#2583](https://github.com/KratosDataGod/KratosForge/pull/2583), [#2587](https://github.com/KratosDataGod/KratosForge/pull/2587), [#2596](https://github.com/KratosDataGod/KratosForge/pull/2596), [#2598](https://github.com/KratosDataGod/KratosForge/pull/2598), [#2604](https://github.com/KratosDataGod/KratosForge/pull/2604), [#2610](https://github.com/KratosDataGod/KratosForge/pull/2610), [#2616](https://github.com/KratosDataGod/KratosForge/pull/2616), [#2618](https://github.com/KratosDataGod/KratosForge/pull/2618), [#2632](https://github.com/KratosDataGod/KratosForge/pull/2632), [#2678](https://github.com/KratosDataGod/KratosForge/pull/2678), [#2679](https://github.com/KratosDataGod/KratosForge/pull/2679), [#2694](https://github.com/KratosDataGod/KratosForge/pull/2694), [#2757](https://github.com/KratosDataGod/KratosForge/pull/2757), [#2763](https://github.com/KratosDataGod/KratosForge/pull/2763), [#2770](https://github.com/KratosDataGod/KratosForge/pull/2770), [#2779](https://github.com/KratosDataGod/KratosForge/pull/2779), [#2783](https://github.com/KratosDataGod/KratosForge/pull/2783), [#2790](https://github.com/KratosDataGod/KratosForge/pull/2790), [#2791](https://github.com/KratosDataGod/KratosForge/pull/2791), [#2792](https://github.com/KratosDataGod/KratosForge/pull/2792), [#2794](https://github.com/KratosDataGod/KratosForge/pull/2794), [#2795](https://github.com/KratosDataGod/KratosForge/pull/2795), [#2796](https://github.com/KratosDataGod/KratosForge/pull/2796), [#2798](https://github.com/KratosDataGod/KratosForge/pull/2798), [#2799](https://github.com/KratosDataGod/KratosForge/pull/2799), [#2804](https://github.com/KratosDataGod/KratosForge/pull/2804), [#2810](https://github.com/KratosDataGod/KratosForge/pull/2810), [#2814](https://github.com/KratosDataGod/KratosForge/pull/2814), [#2817](https://github.com/KratosDataGod/KratosForge/pull/2817), [#2826](https://github.com/KratosDataGod/KratosForge/pull/2826), [#2829](https://github.com/KratosDataGod/KratosForge/pull/2829), [#2832](https://github.com/KratosDataGod/KratosForge/pull/2832), [#2837](https://github.com/KratosDataGod/KratosForge/pull/2837), [#2840](https://github.com/KratosDataGod/KratosForge/pull/2840), [#2841](https://github.com/KratosDataGod/KratosForge/pull/2841), [#2847](https://github.com/KratosDataGod/KratosForge/pull/2847), [#2861](https://github.com/KratosDataGod/KratosForge/pull/2861), [#2870](https://github.com/KratosDataGod/KratosForge/pull/2870), [#2874](https://github.com/KratosDataGod/KratosForge/pull/2874), [#2887](https://github.com/KratosDataGod/KratosForge/pull/2887), [#2888](https://github.com/KratosDataGod/KratosForge/pull/2888), [#2898](https://github.com/KratosDataGod/KratosForge/pull/2898), [#2915](https://github.com/KratosDataGod/KratosForge/pull/2915), [#2925](https://github.com/KratosDataGod/KratosForge/pull/2925), [#2932](https://github.com/KratosDataGod/KratosForge/pull/2932), [#2943](https://github.com/KratosDataGod/KratosForge/pull/2943), [#2952](https://github.com/KratosDataGod/KratosForge/pull/2952), [#2954](https://github.com/KratosDataGod/KratosForge/pull/2954), [#2965](https://github.com/KratosDataGod/KratosForge/pull/2965), [#2978](https://github.com/KratosDataGod/KratosForge/pull/2978), [#2981](https://github.com/KratosDataGod/KratosForge/pull/2981), [#2992](https://github.com/KratosDataGod/KratosForge/pull/2992), [#2993](https://github.com/KratosDataGod/KratosForge/pull/2993), [#2996](https://github.com/KratosDataGod/KratosForge/pull/2996), [#2999](https://github.com/KratosDataGod/KratosForge/pull/2999), [#3004](https://github.com/KratosDataGod/KratosForge/pull/3004), [#3007](https://github.com/KratosDataGod/KratosForge/pull/3007), [#3043](https://github.com/KratosDataGod/KratosForge/pull/3043), [#3058](https://github.com/KratosDataGod/KratosForge/pull/3058), [#3067](https://github.com/KratosDataGod/KratosForge/pull/3067), [#3081](https://github.com/KratosDataGod/KratosForge/pull/3081), [#3135](https://github.com/KratosDataGod/KratosForge/pull/3135), [#3145](https://github.com/KratosDataGod/KratosForge/pull/3145), [#3179](https://github.com/KratosDataGod/KratosForge/pull/3179), [#3184](https://github.com/KratosDataGod/KratosForge/pull/3184), [#3242](https://github.com/KratosDataGod/KratosForge/pull/3242), [#3248](https://github.com/KratosDataGod/KratosForge/pull/3248), [#3250](https://github.com/KratosDataGod/KratosForge/pull/3250), [#3274](https://github.com/KratosDataGod/KratosForge/pull/3274), [#3304](https://github.com/KratosDataGod/KratosForge/pull/3304), [#3431](https://github.com/KratosDataGod/KratosForge/pull/3431), [#3437](https://github.com/KratosDataGod/KratosForge/pull/3437), [#3445](https://github.com/KratosDataGod/KratosForge/pull/3445), [#3446](https://github.com/KratosDataGod/KratosForge/pull/3446), [#3649](https://github.com/KratosDataGod/KratosForge/pull/3649), [#3658](https://github.com/KratosDataGod/KratosForge/pull/3658)
- **Story issues:** [#810](https://github.com/KratosDataGod/KratosForge/issues/810), [#946](https://github.com/KratosDataGod/KratosForge/issues/946), [#947](https://github.com/KratosDataGod/KratosForge/issues/947)
- **Acceptance criteria:**
    - As defined in WH-01..21 by its owning thread

### PB-114

**Fabric SQL database connectivity** · P3 (score 1.55) · L · confidence Medium · Proposed

- **Problem:** The Warehouse page and the engine reach warehouses and SQL analytics endpoints only; a Fabric SQL database can't be queried (PB-024 review, finding 1).
- **Proposed capability:** Resolve and connect to Fabric SQL database items the same way as warehouses, with the same read-only rule and write confirms.
- **Current-state evidence:** Split from PB-024 on Chris's acceptance of the 2026-10-28 batch; warehouse.resolve accepts warehouse and endpoint kinds and *.datawarehouse.fabric.microsoft.com hosts only (PB-024 review)
- **Inventory features:** [FEAT-FAB-11](FEATURE_INVENTORY.md#feat-fab-11)
- **Dependencies:** [PB-024](#pb-024)
- **Owner:** Build full warehouse development experience (docs/product/reviews/PB-024-581.md finding 1)
- **Acceptance criteria:**
    - A Fabric SQL database opens on the Warehouse page and runs a read-only query
    - Writes follow the same preview and confirm as warehouses

### PB-118

**Databricks notebook conversion says what it could not carry over** · P3 (score 1.76) · S · confidence Medium · Accepted

- **Problem:** Importing or exporting Databricks notebooks drops widgets, magics and dbutils calls without telling the developer.
- **Proposed capability:** A loss report on every Databricks import and export, extending the existing converter.
- **Current-state evidence:** Story KF-DBX-LOSS-REPORT in the orchestration plan (#864); Databricks import and export list every construct that didn't carry over, cell by cell, and name the Fabric migration gotchas (#1053, #1146; test_notebook_formats.py) on main at 02118fa4; Implementation review docs/product/reviews/PB-118-1053.md (2026-11-01): all three criteria met; recommended Accept; Implementation review docs/product/reviews/PB-118-1053.md: Accepted (Chris chose 'Accept all six' on the decision card, 2026-11-01, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpHEi2797KQ2xEh3mRcFsM8K)
- **Inventory features:** [FEAT-NB-26](FEATURE_INVENTORY.md#feat-nb-26), [FEAT-NB-12](FEATURE_INVENTORY.md#feat-nb-12)
- **Dependencies:** none
- **Owner:** Fabric and Databricks unified development (KF-DBX-LOSS-REPORT)
- **Pull requests:** [#1053](https://github.com/KratosDataGod/KratosForge/pull/1053), [#1146](https://github.com/KratosDataGod/KratosForge/pull/1146), [#1242](https://github.com/KratosDataGod/KratosForge/pull/1242), [#1289](https://github.com/KratosDataGod/KratosForge/pull/1289)
- **Story issues:** [#854](https://github.com/KratosDataGod/KratosForge/issues/854)
- **Acceptance criteria:**
    - Each dropped or changed construct is listed with its cell
    - Round-trip tests cover widgets, %sh, %fs and dbutils
    - Docs list what converts and what doesn't

## Data Engineering and Transformation

| Id | Item | Priority | Owner | Effort | State |
| --- | --- | --- | --- | --- | --- |
| [PB-019](#pb-019) | Late-arriving rows and source deletes in incremental loads | P2 | Staged roadmap | M | Accepted |
| [PB-031](#pb-031) | Schema evolution without full rewrites | P2 | Staged roadmap | M | Accepted |
| [PB-067](#pb-067) | Bounded-memory runs: run dialog and orphan-file cleanup | P2 | Staged roadmap | M | In progress |
| [PB-068](#pb-068) | Key lookups without reading whole key tables | P2 | Staged roadmap | M | Accepted |
| [PB-079](#pb-079) | Decide the future of the TOML job runner | P2 | Master product (unassigned) | S | In progress |

### PB-019

**Late-arriving rows and source deletes in incremental loads** · P2 (score 2.19) · M · confidence Medium · Accepted

- **Problem:** The watermark filter is strictly greater-than, so rows that arrive late are dropped, and deletes at the source never reach the table.
- **Proposed capability:** A lookback window and soft- or hard-delete handling per entity.
- **Current-state evidence:** meta/engine.py watermark comparison; docs/scale-and-operations-plan.md capability 3; Late-arriving rows and source deletes in incremental loads merged (#914) on main at 4eb1f509; No implementation review; checked against product data and main in acceptance batch 2 of 2026-10-29 (product-management/in-review-acceptance-batch-2.html): Accepted with Documented Limitations (Chris chose 'Accept all as recommended' on the decision card, 2026-10-30, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpKnZygxfq5AA9Hd5e1zTC9b); limitations: Opt-in, for Delta sources with keys only. An empty source stops a deletes run instead of deleting everything. Not run on a tenant.
- **Inventory features:** [FEAT-META-02](FEATURE_INVENTORY.md#feat-meta-02)
- **Dependencies:** Overlaps FD-LDE-011 incremental and MERGE: this item's owner keeps FD-114/117; the LDE thread builds dataset-level publish on top of them (owners per docs/local-data-engine-plan.md section 3, PR #126)
- **Owner:** Staged roadmap (FD-117)
- **Pull requests:** [#914](https://github.com/KratosDataGod/KratosForge/pull/914), [#1013](https://github.com/KratosDataGod/KratosForge/pull/1013)
- **Story issues:** [#883](https://github.com/KratosDataGod/KratosForge/issues/883)
- **Acceptance criteria:**
    - A late row inside the lookback lands exactly once
    - A source delete marks or removes the row per the entity setting
    - Tests cover both on the PC

### PB-031

**Schema evolution without full rewrites** · P2 (score 2.04) · M · confidence Medium · Accepted

- **Problem:** Type changes rewrite whole tables and contracts aren't versioned per change.
- **Proposed capability:** Additive and widening changes applied in place; versioned schema history tied to the breaking-change check.
- **Current-state evidence:** meta/drift.py; docs/scale-and-operations-plan.md FD-118; Each schema change is recorded in meta.schema_history with its version, and narrowing is refused unless overwrite_schema (#979) on main at 188d5a93. Widening still rewrites the table: delta-rs 1.6.6 can't write typeWidening, and it would leave the Fabric-safe profile. Criterion 1 can't be met as written; Chris decides at acceptance; acceptance batch 2 of 2026-10-29 (product-management/in-review-acceptance-batch-2.html): criterion 1 changed and Accepted with Documented Limitations (Chris chose 'Accept all as recommended' on the decision card, 2026-10-30, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpKnZygxfq5AA9Hd5e1zTC9b); limitations: widening rewrites the table, because delta-rs 1.6.6 can't write Delta's typeWidening and it would leave the Fabric-safe profile
- **Inventory features:** [FEAT-META-07](FEATURE_INVENTORY.md#feat-meta-07)
- **Dependencies:** none
- **Owner:** Staged roadmap (FD-118)
- **Pull requests:** [#979](https://github.com/KratosDataGod/KratosForge/pull/979)
- **Story issues:** [#904](https://github.com/KratosDataGod/KratosForge/issues/904)
- **Acceptance criteria:**
    - Widening a type rewrites the table, narrowing is refused unless overwrite_schema
    - Each schema change is recorded with its version

### PB-067

**Bounded-memory runs: run dialog and orphan-file cleanup** · P2 (score 2.52) · M · confidence High · In progress

- **Problem:** The preflight estimate exists but has no screen, and a stopped batch can leave orphan files.
- **Proposed capability:** A run dialog showing the estimate and choices, and cleanup of files a stopped batch wrote.
- **Current-state evidence:** meta_preflight has no caller in app/ui; meta/batches.py; Delete left-overs in Settings and Runs on (#687, #706) removes orphan local write files; the run dialog is still open; A stopped batched load removes the files it wrote, or leaves them for VACUUM when another writer committed (#950) on main at 188d5a93. The run dialog (criterion 1) is still to build: meta_preflight has no caller in app/ui; A stopped local Delta write's leftover files are reported and removed (#2063); each local Delta commit is flushed to disk before the write returns (#2145); the next run records a run that stopped after its commit (#2144) on main at 56e3826b; The files a run that ended mid-write left are listed as a dry run (#2434); DuckDB spill files a killed engine left are removed (#2486) on main at 47416473; Compact cleans up what a first load that stopped before committing left (#3497, Preview) on main at ef315da8; Local DuckDB runs take their memory limit from free memory and spill outside OneDrive (#3521, WR-152) on main at e19d5e2d
- **Inventory features:** [FEAT-META-06](FEATURE_INVENTORY.md#feat-meta-06)
- **Dependencies:** Overlaps FD-LDE-019 large datasets: the LDE thread with the SQL thread (SQL-003) (owners per docs/local-data-engine-plan.md section 3, PR #126), Overlaps HD-033 bounded previews (staged roadmap) (Codebase audit and hardening backlog, PB-101)
- **Owner:** Staged roadmap (FD-114)
- **Pull requests:** [#687](https://github.com/KratosDataGod/KratosForge/pull/687), [#706](https://github.com/KratosDataGod/KratosForge/pull/706), [#950](https://github.com/KratosDataGod/KratosForge/pull/950), [#2063](https://github.com/KratosDataGod/KratosForge/pull/2063), [#2144](https://github.com/KratosDataGod/KratosForge/pull/2144), [#2145](https://github.com/KratosDataGod/KratosForge/pull/2145), [#2434](https://github.com/KratosDataGod/KratosForge/pull/2434), [#2486](https://github.com/KratosDataGod/KratosForge/pull/2486), [#3497](https://github.com/KratosDataGod/KratosForge/pull/3497), [#3521](https://github.com/KratosDataGod/KratosForge/pull/3521)
- **Story issues:** [#915](https://github.com/KratosDataGod/KratosForge/issues/915)
- **Acceptance criteria:**
    - The run dialog shows the estimate before a large run (after a mockup)
    - Files from a stopped batch are removed or vacuumed

### PB-068

**Key lookups without reading whole key tables** · P2 (score 2.42) · M · confidence High · Accepted

- **Problem:** Every keyed run reads the whole key table, which grows with the business.
- **Proposed capability:** Key lookups limited to the business keys in the batch.
- **Current-state evidence:** meta/keys.py read_keys; No implementation review; checked against product data and main in acceptance batch 2 of 2026-10-29 (product-management/in-review-acceptance-batch-2.html): Accepted (Chris chose 'Accept all as recommended' on the decision card, 2026-10-30, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpKnZygxfq5AA9Hd5e1zTC9b)
- **Inventory features:** [FEAT-META-05](FEATURE_INVENTORY.md#feat-meta-05)
- **Dependencies:** Overlaps HD-032 T-SQL key import fails above 699 rows (staged roadmap) (Codebase audit and hardening backlog, PB-101), Direction change (Chris's unit testing, 2026-10-18, item 25): one Fabric SQL database in a dedicated Keys workspace shared by all environments (Chris, 2026-10-20: one for all); built in PR #293, not yet moved on a live tenant
- **Owner:** Staged roadmap (FD-115)
- **Pull requests:** [#913](https://github.com/KratosDataGod/KratosForge/pull/913)
- **Story issues:** [#847](https://github.com/KratosDataGod/KratosForge/issues/847)
- **Acceptance criteria:**
    - A keyed run reads only matching key rows, shown by a test on a large key table

### PB-079

**Decide the future of the TOML job runner** · P2 (score 1.85) · S · confidence High · In progress

- **Problem:** Job files run from the CLI only; the app labels their history as a notebook write and nothing in the UI creates them.
- **Proposed capability:** A product decision: expose jobs in the app, or keep them a CLI and agent feature and document it so.
- **Current-state evidence:** jobs.py, cli.py preview/run; no UI caller of preview_job or run_job; Labels made honest: Monitor and Optimize call a job file's run a Job run (#908). The decision isn't recorded in implementation-decisions.md yet on main at b19b7456
- **Inventory features:** [FEAT-NB-11](FEATURE_INVENTORY.md#feat-nb-11)
- **Dependencies:** Overlaps FD-LDE-006 local transformations: the LDE thread builds parameterized SQL scripts; pipeline orchestration stays with the ORCH thread (owners per docs/local-data-engine-plan.md section 3, PR #126)
- **Owner:** Master product (unassigned)
- **Pull requests:** [#908](https://github.com/KratosDataGod/KratosForge/pull/908)
- **Story issues:** [#900](https://github.com/KratosDataGod/KratosForge/issues/900)
- **Acceptance criteria:**
    - Decision recorded in docs/product/implementation-decisions.md
    - Docs and Monitor labels match the decision

## Pipelines and Orchestration

| Id | Item | Priority | Owner | Effort | State |
| --- | --- | --- | --- | --- | --- |
| [PB-030](#pb-030) | Data pipeline and Copy job scope after decision D2 | P3 | Staged roadmap | L | Proposed |
| [PB-035](#pb-035) | Pipeline definition engine | P2 | Local Fabric pipeline execution | L | Accepted |
| [PB-036](#pb-036) | Pipeline activity compatibility registry | P1 | Local Fabric pipeline execution | M | Accepted |
| [PB-037](#pb-037) | Local DAG execution engine | P3 | Local Fabric pipeline execution | XL | Accepted |
| [PB-044](#pb-044) | Agent queue pruning and dead-job requeue | P2 | Master product (unassigned) | S | Accepted |
| [PB-045](#pb-045) | Shared queue for several workers | P3 | Workload management | L | In review |
| [PB-048](#pb-048) | Schedule editing and safer schedule removal | P2 | Master product (unassigned) | M | Accepted |
| [PB-049](#pb-049) | Run the pipeline mailbox once on a tenant | P2 | Staged roadmap | S | In progress |
| [PB-107](#pb-107) | Data Factory program | P3 | Build full Data Factory experience | XL | In progress |

### PB-030

**Data pipeline and Copy job scope after decision D2** · P3 (score 1.6) · L · confidence Low · Proposed

- **Problem:** Nobody creates Copy jobs or pipelines from the app, and who lands data into LH_Landing is undecided.
- **Proposed capability:** Decision D2 first; then guided ingestion as the staged roadmap defines it.
- **Current-state evidence:** fabric_api.py has no pipeline or Copy job create; Open question D2 in project memory
- **Inventory features:** [FEAT-FAB-10](FEATURE_INVENTORY.md#feat-fab-10), [FEAT-MESH-03](FEATURE_INVENTORY.md#feat-mesh-03)
- **Dependencies:** Product-owner decision D2: who lands data and creates Copy jobs, Direction change (Chris's unit testing, 2026-10-18, item 24): one landing workspace shared by Dev, Test and Prod, split by domain with secure zones; who writes to it is still D2
- **Owner:** Staged roadmap (FD-116)
- **Acceptance criteria:**
    - D2 answered by the product owner
    - Guided ingestion stages updated to match

### PB-035

**Pipeline definition engine** · P2 (score 2.15) · L · confidence Medium · Accepted

- **Problem:** Fabric Data pipeline definitions can't be read, validated or run outside Fabric.
- **Proposed capability:** Owned and specified by the Local Fabric pipeline execution thread (ORCH-001).
- **Current-state evidence:** No pipeline definition parsing in the repo; PR #130 merged 2026-10-17; awaiting implementation review; No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted with Documented Limitations (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4); limitations: Run in Fabric and Refresh in Fabric haven't run on a tenant.
- **Inventory features:** [FEAT-FAB-10](FEATURE_INVENTORY.md#feat-fab-10)
- **Dependencies:** none
- **Owner:** Local Fabric pipeline execution (ORCH-001)
- **Pull requests:** [#130](https://github.com/KratosDataGod/KratosForge/pull/130)
- **Acceptance criteria:**
    - As defined in ORCH-001 by its owning thread

### PB-036

**Pipeline activity compatibility registry** · P1 (score 2.76) · M · confidence Medium · Accepted

- **Problem:** There is no list of which pipeline activities can run locally.
- **Proposed capability:** Owned and specified by the Local Fabric pipeline execution thread (ORCH-002).
- **Current-state evidence:** sidecar/fabric_desktop/orchestration/registry.py and activities.py: 28 entries at registry version 7 (15 local, 5 static, 8 cloud), with the overclaim rules and a fingerprint test; sidecar/tests/test_activity_registry.py: 77 tests pass on main at d0747a66 (2026-10-28); fabric-desktop pipeline compat|activities, Service pipeline_compatibility and pipeline_activity_registry, two Preview capabilities; docs/orchestration/activity-registry.md; No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4)
- **Inventory features:** [FEAT-ORC-09](FEATURE_INVENTORY.md#feat-orc-09)
- **Dependencies:** [PB-035](#pb-035)
- **Owner:** Local Fabric pipeline execution (ORCH-002)
- **Pull requests:** [#150](https://github.com/KratosDataGod/KratosForge/pull/150), [#563](https://github.com/KratosDataGod/KratosForge/pull/563), [#568](https://github.com/KratosDataGod/KratosForge/pull/568), [#871](https://github.com/KratosDataGod/KratosForge/pull/871)
- **Story issues:** [#868](https://github.com/KratosDataGod/KratosForge/issues/868)
- **Acceptance criteria:**
    - As defined in ORCH-002 by its owning thread

### PB-037

**Local DAG execution engine** · P3 (score 1.35) · XL · confidence Low · Accepted

- **Problem:** Pipelines run only in Fabric.
- **Proposed capability:** Owned and specified by the Local Fabric pipeline execution thread (ORCH-003; ORCH-004..010 follow in that thread).
- **Current-state evidence:** Metadata runs order entities by dependency; no general DAG runner; No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted with Documented Limitations (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4); limitations: Copy data runs only in Fabric until P5. Steps that read or write OneLake use capacity.
- **Inventory features:** [FEAT-ORC-08](FEATURE_INVENTORY.md#feat-orc-08)
- **Dependencies:** [PB-035](#pb-035), [PB-036](#pb-036)
- **Owner:** Local Fabric pipeline execution (ORCH-003, ORCH-004..010)
- **Pull requests:** [#218](https://github.com/KratosDataGod/KratosForge/pull/218), [#319](https://github.com/KratosDataGod/KratosForge/pull/319), [#559](https://github.com/KratosDataGod/KratosForge/pull/559), [#563](https://github.com/KratosDataGod/KratosForge/pull/563), [#568](https://github.com/KratosDataGod/KratosForge/pull/568), [#578](https://github.com/KratosDataGod/KratosForge/pull/578), [#579](https://github.com/KratosDataGod/KratosForge/pull/579), [#791](https://github.com/KratosDataGod/KratosForge/pull/791)
- **Acceptance criteria:**
    - As defined in ORCH-003 by its owning thread

### PB-044

**Agent queue pruning and dead-job requeue** · P2 (score 2.3) · S · confidence High · Accepted

- **Problem:** The agent's SQLite queue is never pruned and a dead job can't be revived without editing the database.
- **Proposed capability:** Retention for finished jobs and an agent requeue command.
- **Current-state evidence:** jobqueue.py has no prune (inference from code reading); agent CLI has no requeue; PR #689: finished agent jobs are pruned and `agent requeue` revives a dead job; Implementation review docs/product/reviews/PB-044-689.md: Accepted with Documented Limitations (Chris 'I accept all 4', 2026-10-26, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpREfN9JPWyocAdUEQR2tzj9); limitations: the package's manual requeue check and a live agent run are still to do
- **Inventory features:** [FEAT-ORC-02](FEATURE_INVENTORY.md#feat-orc-02)
- **Dependencies:** none
- **Owner:** Master product (unassigned)
- **Pull requests:** [#689](https://github.com/KratosDataGod/KratosForge/pull/689)
- **Implementation package:** [pr-ready/PB-044.md](pr-ready/PB-044.md)
- **Acceptance criteria:**
    - Finished jobs older than the retention are removed on start
    - `fabric-desktop agent requeue <id>` moves a dead job back to queued
    - Tests cover both

### PB-045

**Shared queue for several workers** · P3 (score 0.9) · L · confidence Low · In review

- **Problem:** Each agent has its own queue, so work can't spread across machines.
- **Proposed capability:** A worker registry and shared claims, as the Workload management program plans.
- **Current-state evidence:** jobqueue.py per machine; docs/agent.md; acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): kept In review (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4): The mechanism that makes it safe hasn't been tried on a tenant yet.; acceptance batch 2 of 2026-10-29 (product-management/in-review-acceptance-batch-2.html): kept In review (Chris chose 'Accept all as recommended' on the decision card, 2026-10-30, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpKnZygxfq5AA9Hd5e1zTC9b): Waits on the live check (your PB-002/PB-003 yes).
- **Inventory features:** [FEAT-ORC-06](FEATURE_INVENTORY.md#feat-orc-06)
- **Dependencies:** [PB-003](#pb-003)
- **Owner:** Workload management (FD-124)
- **Pull requests:** [#146](https://github.com/KratosDataGod/KratosForge/pull/146), [#149](https://github.com/KratosDataGod/KratosForge/pull/149)
- **Acceptance criteria:**
    - As defined in FD-124 by its owning program

### PB-048

**Schedule editing and safer schedule removal** · P2 (score 1.84) · M · confidence High · Accepted

- **Problem:** Schedules can't be edited, removal has no confirmation, and only 12 time zones are offered.
- **Proposed capability:** Edit time and frequency, confirm removal, full time-zone list; PC schedules that run when the user is signed out.
- **Current-state evidence:** schedules.js; local_schedules.py; A schedule's time edits in place, Remove asks with a danger confirm, every Windows time zone (time_zones.py) on main at b19b7456; No implementation review; checked against product data and main in acceptance batch 2 of 2026-10-29 (product-management/in-review-acceptance-batch-2.html): Accepted with Documented Limitations (Chris chose 'Accept all as recommended' on the decision card, 2026-10-30, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpKnZygxfq5AA9Hd5e1zTC9b); limitations: Editing a Fabric schedule in place hasn't been tried on a tenant.
- **Inventory features:** [FEAT-FAB-08](FEATURE_INVENTORY.md#feat-fab-08), [FEAT-ORC-01](FEATURE_INVENTORY.md#feat-orc-01)
- **Dependencies:** none
- **Owner:** Master product (unassigned)
- **Pull requests:** [#881](https://github.com/KratosDataGod/KratosForge/pull/881)
- **Story issues:** [#869](https://github.com/KratosDataGod/KratosForge/issues/869)
- **Acceptance criteria:**
    - A schedule's time can be changed in place
    - Remove asks for confirmation
    - Every Windows time zone can be picked

### PB-049

**Run the pipeline mailbox once on a tenant** · P2 (score 2.21) · S · confidence Medium · In progress

- **Problem:** The pipeline-to-agent mailbox has only run against fakes and records free-text submitters.
- **Proposed capability:** One live run per the live test, and the writer's identity recorded.
- **Current-state evidence:** mailbox.py tests use fakes; docs/enterprise-roadmap.md still calls it unbuilt; Acceptance changed 2026-10-28 from 'submitted_by comes from the token': OneLake reports every writer as $superuser (OneLake API parity), so draft #931 (issue #920) checks the named pipeline run instead. Needs Chris's acceptance of the change; Part 1 merged (#931): the agent checks the named pipeline run, and [pipeline] require_run (Preview) refuses requests it can't check on main at 188d5a93. Part 2 is the live run (with PB-002's yes); One pipeline run vouches for one request (#1059, issue #969) on main at 02118fa4; acceptance batch 2 of 2026-10-29 (product-management/in-review-acceptance-batch-2.html): changed criterion 2 (check the named run against Fabric's job history) approved (Chris chose 'Accept all as recommended' on the decision card, 2026-10-30, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpKnZygxfq5AA9Hd5e1zTC9b); stays In progress for the live run
- **Inventory features:** [FEAT-ORC-04](FEATURE_INVENTORY.md#feat-orc-04)
- **Dependencies:** [PB-002](#pb-002)
- **Owner:** Staged roadmap (Scale plan capability 7)
- **Pull requests:** [#931](https://github.com/KratosDataGod/KratosForge/pull/931), [#1059](https://github.com/KratosDataGod/KratosForge/pull/1059)
- **Story issues:** [#920](https://github.com/KratosDataGod/KratosForge/issues/920), [#969](https://github.com/KratosDataGod/KratosForge/issues/969)
- **Acceptance criteria:**
    - A Fabric pipeline request runs once on an agent and reports back on the maintainer's tenant
    - The agent checks the pipeline run a request names against Fabric's job history and records whether it checked out

### PB-107

**Data Factory program** · P3 (score 1.66) · XL · confidence Medium · In progress

- **Problem:** Pipelines, copy jobs, dataflows and connections are authored and watched only in the Fabric portal.
- **Proposed capability:** Owned and specified by the 'Build full Data Factory experience' thread (DF-1..10), built on the local pipeline runner's P-stages; not restated here.
- **Current-state evidence:** Chris's 'Go' 2026-10-24 18:16Z; DF-1 engine merged as #640; Mockup waits on Chris; Open in Fabric goes to the dataflow itself (#1798) on main at 9b7848eb; A generated local pipeline coverage list, checked in CI (#1936) on main at de881016
- **Inventory features:** [FEAT-FAB-10](FEATURE_INVENTORY.md#feat-fab-10), [FEAT-ORC-10](FEATURE_INVENTORY.md#feat-orc-10), [FEAT-ORC-08](FEATURE_INVENTORY.md#feat-orc-08)
- **Dependencies:** [PB-037](#pb-037), Chris reacts to the Data Factory mockup before any UI, Plan decision 3 (real exports)
- **Owner:** Build full Data Factory experience (DF-1..10, Pipelines P5-P11)
- **Merged duplicates:** Absorbs PB-030 (Copy job scope after D2) and the pipeline-authoring half of PB-035
- **Pull requests:** [#640](https://github.com/KratosDataGod/KratosForge/pull/640), [#653](https://github.com/KratosDataGod/KratosForge/pull/653), [#665](https://github.com/KratosDataGod/KratosForge/pull/665), [#666](https://github.com/KratosDataGod/KratosForge/pull/666), [#667](https://github.com/KratosDataGod/KratosForge/pull/667), [#668](https://github.com/KratosDataGod/KratosForge/pull/668), [#669](https://github.com/KratosDataGod/KratosForge/pull/669), [#700](https://github.com/KratosDataGod/KratosForge/pull/700), [#709](https://github.com/KratosDataGod/KratosForge/pull/709), [#714](https://github.com/KratosDataGod/KratosForge/pull/714), [#724](https://github.com/KratosDataGod/KratosForge/pull/724), [#732](https://github.com/KratosDataGod/KratosForge/pull/732), [#735](https://github.com/KratosDataGod/KratosForge/pull/735), [#736](https://github.com/KratosDataGod/KratosForge/pull/736), [#737](https://github.com/KratosDataGod/KratosForge/pull/737), [#739](https://github.com/KratosDataGod/KratosForge/pull/739), [#740](https://github.com/KratosDataGod/KratosForge/pull/740), [#741](https://github.com/KratosDataGod/KratosForge/pull/741), [#746](https://github.com/KratosDataGod/KratosForge/pull/746), [#1222](https://github.com/KratosDataGod/KratosForge/pull/1222), [#1250](https://github.com/KratosDataGod/KratosForge/pull/1250), [#1251](https://github.com/KratosDataGod/KratosForge/pull/1251), [#1256](https://github.com/KratosDataGod/KratosForge/pull/1256), [#1333](https://github.com/KratosDataGod/KratosForge/pull/1333), [#1798](https://github.com/KratosDataGod/KratosForge/pull/1798), [#1936](https://github.com/KratosDataGod/KratosForge/pull/1936), [#1965](https://github.com/KratosDataGod/KratosForge/pull/1965), [#2041](https://github.com/KratosDataGod/KratosForge/pull/2041), [#2042](https://github.com/KratosDataGod/KratosForge/pull/2042), [#2043](https://github.com/KratosDataGod/KratosForge/pull/2043), [#2183](https://github.com/KratosDataGod/KratosForge/pull/2183), [#2214](https://github.com/KratosDataGod/KratosForge/pull/2214)
- **Acceptance criteria:**
    - As defined in DF-1..10 by its owning thread

## Fabric Integration and Deployment

| Id | Item | Priority | Owner | Effort | State |
| --- | --- | --- | --- | --- | --- |
| [PB-018](#pb-018) | Publish matches Fabric items by id, not display name | P2 | Master product (unassigned) | S | Accepted |
| [PB-040](#pb-040) | Fabric workspace Git integration | P2 | Git-native development | L | In progress |
| [PB-041](#pb-041) | Deployment preview and item deploy | P2 | Git-native development | L | Proposed |
| [PB-042](#pb-042) | Release rollback and the committed-revision rule | P2 | Staged roadmap | M | Accepted |
| [PB-043](#pb-043) | Cancel a Fabric run from the app | P2 | Master product (unassigned) | S | Accepted |
| [PB-051](#pb-051) | Fabric REST client resilience | P1 | Codebase audit and hardening | S | Accepted |
| [PB-110](#pb-110) | Semantic model interchange (Apache Ossie) | P3 | TMDL and OSI semantic model conversion | M | In progress |
| [PB-116](#pb-116) | Fabric Spark interactive sessions (Livy) as a Preview engine | P2 | Fabric and Databricks unified development | M | Accepted |
| [PB-121](#pb-121) | Power BI embedding (Embed Studio) | P3 | Power BI embedding (PBE) | L | In progress |
| [PB-127](#pb-127) | Fabric App Studio | P3 | Fabric App Studio (AS) | L | In progress |
| [PB-129](#pb-129) | Platform skins and experience parity | P0 | Platform skins | L | Accepted |
| [PB-132](#pb-132) | Choose a skin's colors and rail separately | P3 | Platform skins | M | Proposed |
| [PB-133](#pb-133) | Import and export skins in Settings | P3 | Platform skins | S | Proposed |

### PB-018

**Publish matches Fabric items by id, not display name** · P2 (score 2.16) · S · confidence Medium · Accepted

- **Problem:** Publishing finds the Fabric notebook by display name, so a rename in either place makes a duplicate.
- **Proposed capability:** Record the Fabric item id on first publish and update that item afterwards.
- **Current-state evidence:** fabric_api.py save_notebook matches an existing notebook by displayName; workload_service.py _record_notebook_item already records the item id after publish, but publish doesn't use it; PR #685: publish updates the Fabric notebook it published before, even after a rename; Implementation review docs/product/reviews/PB-018-685.md: Accepted with Documented Limitations (Chris 'I accept all 4', 2026-10-26, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpREfN9JPWyocAdUEQR2tzj9); limitations: publish after a rename not yet run on a tenant
- **Inventory features:** [FEAT-FAB-06](FEATURE_INVENTORY.md#feat-fab-06)
- **Dependencies:** none
- **Owner:** Master product (unassigned)
- **Pull requests:** [#685](https://github.com/KratosDataGod/KratosForge/pull/685)
- **Implementation package:** [pr-ready/PB-018.md](pr-ready/PB-018.md)
- **Acceptance criteria:**
    - Renaming the local notebook and publishing again updates the same Fabric item
    - A deleted Fabric item is recreated with a note

### PB-040

**Fabric workspace Git integration** · P2 (score 2.31) · L · confidence High · In progress

- **Problem:** Workspaces connected to Git can't be seen or driven from the app.
- **Proposed capability:** Owned and specified by the Git-native program (Phase 2); not restated here.
- **Current-state evidence:** docs/git-integration-plan.md Phase 2; A registry of which item types work with Fabric Git, deployment pipelines and KratosForge (#1739) on main at 5f8144f7; Link a repository to a workspace (#1740), which items differ and conflict (#1761), a Fabric workspace tab in Source control (#1762), Update from Git only after a fresh status check with conflicts chosen and the workspace name typed (#1763) and its dialog (#1766, Preview) on main at 9b7848eb; deployment pipelines are PB-041
- **Inventory features:** [FEAT-FAB-12](FEATURE_INVENTORY.md#feat-fab-12)
- **Dependencies:** Product-owner go for Phase 2
- **Owner:** Git-native development (Git phase 2)
- **Pull requests:** [#1739](https://github.com/KratosDataGod/KratosForge/pull/1739), [#1740](https://github.com/KratosDataGod/KratosForge/pull/1740), [#1761](https://github.com/KratosDataGod/KratosForge/pull/1761), [#1762](https://github.com/KratosDataGod/KratosForge/pull/1762), [#1763](https://github.com/KratosDataGod/KratosForge/pull/1763), [#1766](https://github.com/KratosDataGod/KratosForge/pull/1766), [#2149](https://github.com/KratosDataGod/KratosForge/pull/2149)
- **Acceptance criteria:**
    - As defined in the Git-native plan Phase 2

### PB-041

**Deployment preview and item deploy** · P2 (score 1.93) · L · confidence Medium · Proposed

- **Problem:** Promote copies metadata configuration only; other items move by hand.
- **Proposed capability:** Owned and specified by the Git-native program (FD-120, Phase 3).
- **Current-state evidence:** docs/git-integration-plan.md Phase 3
- **Inventory features:** [FEAT-FAB-13](FEATURE_INVENTORY.md#feat-fab-13)
- **Dependencies:** [PB-040](#pb-040)
- **Owner:** Git-native development (FD-120, Git phase 3)
- **Acceptance criteria:**
    - As defined in FD-120 by its owning program

### PB-042

**Release rollback and the committed-revision rule** · P2 (score 1.95) · M · confidence Medium · Accepted

- **Problem:** A bad promote can be undone only table by table, and Test/Prod can be promoted from uncommitted files.
- **Proposed capability:** Release-level rollback from meta.deployments and decision D1 enforced.
- **Current-state evidence:** meta/release.py; docs/scale-and-operations-plan.md D1; PR #707 (D1): Test and Prod in OneLake take only files a pushed commit holds; rollback is still open; Roll back... on a Test or Prod release card restores a kept release and records it as a new release (meta/promote.py rollback, #508); D1 enforced by #707 on main at b19b7456; No implementation review; checked against product data and main in acceptance batch 2 of 2026-10-29 (product-management/in-review-acceptance-batch-2.html): Accepted with Documented Limitations (Chris chose 'Accept all as recommended' on the decision card, 2026-10-30, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpKnZygxfq5AA9Hd5e1zTC9b); limitations: Only releases that kept their files can be rolled back. Tables keep their rows until their next run. Not run on a tenant.
- **Inventory features:** [FEAT-META-09](FEATURE_INVENTORY.md#feat-meta-09), [FEAT-META-10](FEATURE_INVENTORY.md#feat-meta-10)
- **Dependencies:** Product-owner decision D1, Overlaps HD-023 promote a named commit (Codebase audit and hardening backlog, PB-101)
- **Owner:** Staged roadmap (FD-121)
- **Pull requests:** [#113](https://github.com/KratosDataGod/KratosForge/pull/113), [#508](https://github.com/KratosDataGod/KratosForge/pull/508), [#707](https://github.com/KratosDataGod/KratosForge/pull/707)
- **Acceptance criteria:**
    - D1 answered
    - Rolling back a release restores the previous configuration in every target
    - Rollback is recorded as its own release

### PB-043

**Cancel a Fabric run from the app** · P2 (score 2.45) · S · confidence High · Accepted

- **Problem:** A Fabric run started here can be cancelled only as a workload action in Monitor > KratosForge > Operations > Workloads (Preview); Monitor > Runs and the activity tray, where people watch the run, offer no Cancel.
- **Proposed capability:** A Cancel action on running Fabric jobs in Monitor > Runs and the tray, reusing cancel_fabric_run.
- **Current-state evidence:** cloud_service.py cancel_fabric_run is called only from workload_service.py workload_act; app/ui/workloads.js offers cancel through workload actions; Re-checked 2026-10-25: the Fabric step card cancels a run; Monitor > Runs and the tray still can't; Cancel in Monitor > Runs and the tray (Preview id fabric-cancel), tested in test_cloud.py and fabric-cancel.test.cjs on main at b19b7456; No implementation review; checked against product data and main in acceptance batch 2 of 2026-10-29 (product-management/in-review-acceptance-batch-2.html): Accepted with Documented Limitations (Chris chose 'Accept all as recommended' on the decision card, 2026-10-30, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpKnZygxfq5AA9Hd5e1zTC9b); limitations: Preview. Not yet tried against a real Fabric run.
- **Inventory features:** [FEAT-FAB-07](FEATURE_INVENTORY.md#feat-fab-07)
- **Dependencies:** none
- **Owner:** Master product (unassigned)
- **Pull requests:** [#875](https://github.com/KratosDataGod/KratosForge/pull/875), [#972](https://github.com/KratosDataGod/KratosForge/pull/972)
- **Story issues:** [#850](https://github.com/KratosDataGod/KratosForge/issues/850)
- **Implementation package:** [pr-ready/PB-043.md](pr-ready/PB-043.md)
- **Acceptance criteria:**
    - Cancel in Monitor > Runs and the tray stops the Fabric job and the run shows Cancelled
    - A test covers cancel_fabric_run

### PB-051

**Fabric REST client resilience** · P1 (score 2.16) · S · confidence High · Accepted

- **Problem:** The client retries only 429s; a 5xx or expired token fails the action, and long-running operations give up after 300 seconds.
- **Proposed capability:** Bounded retries on safe 5xx for idempotent calls, one token refresh on 401, configurable LRO timeout.
- **Current-state evidence:** fabric_api.py retry handles 429 only (code reading); send_with_retry retries safe methods on 5xx and 429; a 401 gets one new token and one resend (#923); LRO poll_timeout is a FabricClient setting on main at b19b7456; No implementation review; checked against product data and main in acceptance batch 2 of 2026-10-29 (product-management/in-review-acceptance-batch-2.html): Accepted (Chris chose 'Accept all as recommended' on the decision card, 2026-10-30, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpKnZygxfq5AA9Hd5e1zTC9b)
- **Inventory features:** [FEAT-FAB-01](FEATURE_INVENTORY.md#feat-fab-01)
- **Dependencies:** Overlaps HD-039 honour Retry-After; HD-051 shared HTTP retry; HD-035 bounded status polling (Prove) (Codebase audit and hardening backlog, PB-101)
- **Owner:** Codebase audit and hardening (HD-039/HD-051)
- **Mandatory (required):** Unsafe or missing retries are a reliability defect on every Fabric call; AGENTS.md asks reviewers to flag unsafe retries.
- **Pull requests:** [#923](https://github.com/KratosDataGod/KratosForge/pull/923), [#937](https://github.com/KratosDataGod/KratosForge/pull/937), [#939](https://github.com/KratosDataGod/KratosForge/pull/939), [#944](https://github.com/KratosDataGod/KratosForge/pull/944), [#1055](https://github.com/KratosDataGod/KratosForge/pull/1055)
- **Story issues:** [#863](https://github.com/KratosDataGod/KratosForge/issues/863)
- **Implementation package:** [pr-ready/PB-051.md](pr-ready/PB-051.md)
- **Acceptance criteria:**
    - GETs retry on 500/502/503/504 with backoff; writes don't retry unless idempotent
    - A 401 refreshes once and retries
    - No write is retried in a way that could duplicate an item (test)

### PB-110

**Semantic model interchange (Apache Ossie)** · P3 (score 1.65) · M · confidence Medium · In progress

- **Problem:** Semantic models are locked in TMDL/TMSL and can't move to or from other semantic layers.
- **Proposed capability:** Owned by the 'TMDL and OSI semantic model conversion' thread: engine merged (#599); a Deploy > Semantic model card waits on the mockup.
- **Current-state evidence:** #599 merged, vendored converter at 82b9eff; TMDL to and from Apache Ossie on this PC, nothing dropped silently (#2592) on main at af7d786b; Save an Ossie file as TMDL in the project on this PC (#2910, slice 2); vendored converter round-trip tests (#3025) on main at ad1ac4cf; Semantic model card: Ossie file to TMDL and the Round-trip check (#3039, slice 3); randomized hostile round-trip tests and the bugs they found (#3064) on main at 1719d5db; TMDL cultures round-trip, and Ossie to TMDL keeps culture files it can't read (#3077) on main at 75bf5b39; Ossie keeps what the file doesn't set, with a conversion fidelity report, schema validation and version profiles (#3107, OSSIE-004a, 003a, 003b) on main at bdb6f251; Semantic parity levels L1 and L2, Fabric Semantic View files, the publish-steps card and the semantic engineering plan (#3128, OSSIE-005a, 005b, 006a, 006b) on main at ea988e99; Semantic parity L3, SQL side: measures run on controlled datasets (#3152, OSSIE-006c); conversion reports only the converter's own warnings (#3205) on main at 0fdeb4d7; Version compare: what changed between two versions of one model (#3223, OSSIE-002b) on main at a73ebb71; Direct Lake fallback risk with one verdict for the model, a growth forecast and a SKU what-if (#3343, Preview); compatibility matrix across Power BI, Ossie 0.2, a Semantic View and Snowflake (#3344, OSSIE-015a) and Snowflake export profile (#3341, OSSIE-010a), both engine only; Ossie conversion refuses malformed input with a plain error (#3255) on main at 9ea9dfde; One TMDL writer: the Direct Lake model builder writes through tmdl.from_bim (#3346, OSSIE-007a); fixture corpus and converter-upgrade check (#3347, OSSIE-012a, 012c); large-model scale tests and a timing baseline (#3349, OSSIE-012b); every writer refuses wrong-typed parts (#3350); YAML and L3 speed-ups (#3351) on main at 046f9d3e; Direct Lake fallback check from the command line (#3369, offline, Preview); Power BI-only roles preserved through extensions and Semantic View relationships reach TMDL (#3370) on main at 3b422564; Role filters and members are withheld from the AI tools' Ossie export and preview (#3392) on main at f679a9ca; A deployment record for each confirmed Ossie import (#3441, OSSIE-015b, engine only) on main at c8511f1b; Metric registry across models with conflict detection (#3442, OSSIE-008a, engine only) on main at e034465c; Direct Lake card covers a failed check and one unreadable table, with tests (#3495, #3343 Preview-exit gaps) on main at ba0bcac7; Semantic findings for Optimize: metric conflicts, duplicate measures and tables (#3632, OSSIE-009a, engine only) on main at d126dc08; Semantic findings preview and share through the Optimize consent step, engine methods (#3682, OSSIE-009a) on main at 40082b8f
- **Inventory features:** [FEAT-META-19](FEATURE_INVENTORY.md#feat-meta-19), [FEAT-META-13](FEATURE_INVENTORY.md#feat-meta-13)
- **Dependencies:** Chris reacts to the mockup, Chris decides whether Import may create new models
- **Owner:** TMDL and OSI semantic model conversion (model_ossie_*)
- **Pull requests:** [#599](https://github.com/KratosDataGod/KratosForge/pull/599), [#681](https://github.com/KratosDataGod/KratosForge/pull/681), [#716](https://github.com/KratosDataGod/KratosForge/pull/716), [#758](https://github.com/KratosDataGod/KratosForge/pull/758), [#777](https://github.com/KratosDataGod/KratosForge/pull/777), [#2592](https://github.com/KratosDataGod/KratosForge/pull/2592), [#2910](https://github.com/KratosDataGod/KratosForge/pull/2910), [#3039](https://github.com/KratosDataGod/KratosForge/pull/3039), [#3064](https://github.com/KratosDataGod/KratosForge/pull/3064), [#3077](https://github.com/KratosDataGod/KratosForge/pull/3077), [#3107](https://github.com/KratosDataGod/KratosForge/pull/3107), [#3128](https://github.com/KratosDataGod/KratosForge/pull/3128), [#3152](https://github.com/KratosDataGod/KratosForge/pull/3152), [#3166](https://github.com/KratosDataGod/KratosForge/pull/3166), [#3205](https://github.com/KratosDataGod/KratosForge/pull/3205), [#3223](https://github.com/KratosDataGod/KratosForge/pull/3223), [#3255](https://github.com/KratosDataGod/KratosForge/pull/3255), [#3341](https://github.com/KratosDataGod/KratosForge/pull/3341), [#3343](https://github.com/KratosDataGod/KratosForge/pull/3343), [#3344](https://github.com/KratosDataGod/KratosForge/pull/3344), [#3346](https://github.com/KratosDataGod/KratosForge/pull/3346), [#3347](https://github.com/KratosDataGod/KratosForge/pull/3347), [#3349](https://github.com/KratosDataGod/KratosForge/pull/3349), [#3350](https://github.com/KratosDataGod/KratosForge/pull/3350), [#3351](https://github.com/KratosDataGod/KratosForge/pull/3351), [#3369](https://github.com/KratosDataGod/KratosForge/pull/3369), [#3370](https://github.com/KratosDataGod/KratosForge/pull/3370), [#3392](https://github.com/KratosDataGod/KratosForge/pull/3392), [#3441](https://github.com/KratosDataGod/KratosForge/pull/3441), [#3442](https://github.com/KratosDataGod/KratosForge/pull/3442), [#3495](https://github.com/KratosDataGod/KratosForge/pull/3495), [#3632](https://github.com/KratosDataGod/KratosForge/pull/3632), [#3682](https://github.com/KratosDataGod/KratosForge/pull/3682)
- **Acceptance criteria:**
    - Export, preview and import from the Semantic model tab with a confirm; Save TMDL to Git

### PB-116

**Fabric Spark interactive sessions (Livy) as a Preview engine** · P2 (score 1.8) · M · confidence Medium · Accepted

- **Problem:** Notebooks that need real Spark can only run as a whole Fabric job; there is no interactive Fabric Spark session from the app.
- **Proposed capability:** A Preview engine that runs cells in a Fabric Spark session through the Livy API, with remote-compute confirmation.
- **Current-state evidence:** Story KF-FABRIC-SPARK in the orchestration plan (#864); Livy sessions run as a Preview engine behind remote compute confirmation, tested with Fabric faked (test_fabric_spark.py, 34 tests) on main at 02118fa4. One recorded live run on 2026-10-29 ran 10 queries in a Fabric Spark session (docs/platforms.md); Implementation review docs/product/reviews/PB-116-891.md (2026-11-01): all three criteria met; recommended Accept with Documented Limitations (one live run; a policy-approved engine skips the per-session confirm); Implementation review docs/product/reviews/PB-116-891.md: Accepted with Documented Limitations (Chris chose 'Accept all six' on the decision card, 2026-11-01, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpHEi2797KQ2xEh3mRcFsM8K); limitations: one recorded live run (2026-10-29); a policy-approved engine skips the per-session confirm; capacity use shows in Fabric's Capacity Metrics app
- **Inventory features:** [FEAT-EXT-05](FEATURE_INVENTORY.md#feat-ext-05), [FEAT-NB-07](FEATURE_INVENTORY.md#feat-nb-07)
- **Dependencies:** none
- **Owner:** Fabric and Databricks unified development (KF-FABRIC-SPARK)
- **Pull requests:** [#891](https://github.com/KratosDataGod/KratosForge/pull/891), [#1133](https://github.com/KratosDataGod/KratosForge/pull/1133)
- **Story issues:** [#852](https://github.com/KratosDataGod/KratosForge/issues/852)
- **Acceptance criteria:**
    - Every remote session start goes through the remote compute confirmation and risk check
    - Tests with Fabric faked cover start, run, cancel and stop
    - Docs say it uses Fabric capacity and is Preview

### PB-121

**Power BI embedding (Embed Studio)** · P3 (score 1.56) · L · confidence Medium · In progress

- **Problem:** Reports and semantic models can't be viewed or tested inside the app.
- **Proposed capability:** An isolated Power BI embed host frame with its own policy, tokens kept in memory, and no service principal secrets.
- **Current-state evidence:** PBE-02 design proposed (docs/architecture/power-bi-embedding.md); PBE-03 host frame and PBE-04 engine calls merged; no screen yet on main at 02118fa4; Workspaces > Power BI and Embed Studio (PBE-06, #1136, Preview) on main at a7631920
- **Inventory features:** [FEAT-FAB-05](FEATURE_INVENTORY.md#feat-fab-05)
- **Dependencies:** none
- **Owner:** Power BI embedding (PBE) (PBE-02..04)
- **Pull requests:** [#1126](https://github.com/KratosDataGod/KratosForge/pull/1126), [#1134](https://github.com/KratosDataGod/KratosForge/pull/1134), [#1135](https://github.com/KratosDataGod/KratosForge/pull/1135), [#1136](https://github.com/KratosDataGod/KratosForge/pull/1136), [#1642](https://github.com/KratosDataGod/KratosForge/pull/1642)
- **Acceptance criteria:**
    - Owned and specified by the Power BI embedding program (PBE)

### PB-127

**Fabric App Studio** · P3 (score 0.97) · L · confidence Medium · In progress

- **Problem:** People can't describe an application and get a Power BI report or app they can preview, change, save in Git and publish.
- **Proposed capability:** Describe an application, have the person's own AI model turn it into a structured specification, preview it on this PC, edit it by asking or by hand, save it as a Git-friendly project and publish it to a destination Microsoft supports (docs/architecture/app-studio.md).
- **Current-state evidence:** AS-01 design and capability matrix (#1715), AS-02 to AS-04 specification, patches with undo and project folder (#1718), AS-05 model connections with key references, consent and spend limits (#1721), AS-09 sanitized semantic model metadata (#1728) and AS-12 the PBIR compiler (#1727) on main at 5f8144f7; Go: Chris's Fabric App Studio Director brief of 2026-11-03 (App Studio thread cmsg_018T4o2pQdpbLBNhHpgVNNGp6tmjZ4UQETaviwxEwUuqYG) covers its engine and docs PRs; the App Studio page and preview mockup card was approved by Chris's tap at about 10:11Z on 2026-11-03; First place KratosForge itself calls a model: off until the person connects their own model and key; every other page works without one; Not built: AS-06 to AS-08, AS-10, AS-11 and AS-13 to AS-20; Scores set by the App Studio owner on 2026-11-03: developer value 3 (report and app authors, not every developer's day), CU reduction 2 (building and previewing on this PC avoids some publish-and-check rounds in Fabric), enterprise value 3 (governed BYO model with an IT policy, consent and audit, but not a rollout condition), differentiation 5 (no Fabric tool builds a report from a description with the customer's own model and a local preview), strategic alignment 4 (build locally, deploy to Fabric; AI-ready, not AI-dependent), complexity 5 (a program of its own: providers, specification, preview, publish targets), risk 4 (metadata goes to an external model, and the org app definition and some PBIR parts are unverified until a live publish); AS-06 page shell, Design and local preview on sample data (#1736, Preview) on main at 9b7848eb; AS-06 model connections behind the organization's AI policy (#1842), AS-10 describe an app and approve a plan into a project (#1868), AS-11 ask for a change and apply it as one undoable step (#1871), AS-13 publish as a Power BI report behind a check and a typed confirm (#1897) on main at a7631920; App Studio: Model connections screen and a working Publish dialog (#2054, Preview) on main at 86c07814; App Studio: Describe an app and Ask for a change screens (#2524, Preview) on main at af7d786b; App Studio PBIR checks page ids as folder-safe names (#2733) on main at 7bd752a5; App Studio discovery removes an expression's emails and user paths too (#2739) on main at 58a112e4; Two components added in one change don't share a row (#3059) on main at 1719d5db; App Studio program plan for Microsoft Fabric Apps (#3652, WR-770, docs only); a Rayfin project read into an App Studio app manifest in the engine (#3654, WR-771) on main at afdd92f3; App Studio opens, checks and dry-runs a Fabric App project (#3673, WR-772, WR-773, WR-775) on main at 542d5a41; App Studio connects an AI from provider tiles with in-app sign-in and starts a new Fabric App with its own Node.js (#3675, #3676, WR-776, WR-777) on main at d126dc08
- **Inventory features:** [FEAT-FAB-05](FEATURE_INVENTORY.md#feat-fab-05)
- **Dependencies:** none
- **Owner:** Fabric App Studio (AS) (AS-01..20)
- **Pull requests:** [#1715](https://github.com/KratosDataGod/KratosForge/pull/1715), [#1718](https://github.com/KratosDataGod/KratosForge/pull/1718), [#1721](https://github.com/KratosDataGod/KratosForge/pull/1721), [#1727](https://github.com/KratosDataGod/KratosForge/pull/1727), [#1728](https://github.com/KratosDataGod/KratosForge/pull/1728), [#1736](https://github.com/KratosDataGod/KratosForge/pull/1736), [#1842](https://github.com/KratosDataGod/KratosForge/pull/1842), [#1868](https://github.com/KratosDataGod/KratosForge/pull/1868), [#1871](https://github.com/KratosDataGod/KratosForge/pull/1871), [#1897](https://github.com/KratosDataGod/KratosForge/pull/1897), [#2037](https://github.com/KratosDataGod/KratosForge/pull/2037), [#2054](https://github.com/KratosDataGod/KratosForge/pull/2054), [#2524](https://github.com/KratosDataGod/KratosForge/pull/2524), [#2733](https://github.com/KratosDataGod/KratosForge/pull/2733), [#2739](https://github.com/KratosDataGod/KratosForge/pull/2739), [#3059](https://github.com/KratosDataGod/KratosForge/pull/3059), [#3652](https://github.com/KratosDataGod/KratosForge/pull/3652), [#3654](https://github.com/KratosDataGod/KratosForge/pull/3654), [#3673](https://github.com/KratosDataGod/KratosForge/pull/3673), [#3675](https://github.com/KratosDataGod/KratosForge/pull/3675), [#3676](https://github.com/KratosDataGod/KratosForge/pull/3676)
- **Acceptance criteria:**
    - As defined for AS-01 to AS-20 in docs/architecture/app-studio.md
    - App Studio is off until a model connection is added, and every other page works without one
    - Only schema and sanitized metadata go to a model by default; sample rows need per-connection consent and are redacted
    - Model output is validated against the specification schema before anything is previewed or published

### PB-129

**Platform skins and experience parity** · P0 (score 1.82) · L · confidence Medium · Accepted

- **Problem:** Fabric, Databricks and Snowflake developers each expect their own platform's navigation, and the app offers one look and one way of working.
- **Proposed capability:** One app with interchangeable skins (KratosForge, Fabric-familiar, Databricks-familiar, Snowflake-familiar) kept separate from platform and engine, declarative and checked skin manifests, and five parity levels per platform area.
- **Current-state evidence:** Go: Chris's Platform Skins and Experience Parity brief of 2026-11-03 13:41 UTC, set as P0 (Platform skins thread cmsg_018T4o2pQdpbLBNhHpgVNNGp2RXWZE4bjmFwbEhenXh44y); Performance baseline and budgets before skins (#1756), named design tokens (#1759), checked declarative skin manifest and settings (#1770), five parity levels per platform area generated into docs/parity.md (#1772), Settings > Appearance > Skin with the KratosForge and Fabric-familiar skins (#1773, Preview) on main at 9b7848eb; A skin switch never reloads the page: skin-switch.test.cjs (#1773) shows an open notebook with an unsaved edit, the settings and the rail survive a switch and a restart. Not built: the Databricks and Snowflake skins, dark mode, the Runs on chip and the recorded end-to-end demonstration; Scores set by the Platform skins owner on 2026-11-03: developer value 4 (each platform's developers get navigation they know, with local runs), CU reduction 2 (skins don't cut capacity themselves), enterprise value 3 (skin can be locked by policy; skin files can't touch credentials or engines), differentiation 5 (switch platform workflows over one local engine), strategic alignment 5 (P0 in Chris's brief), complexity 4 (foundations done; per-skin manifests, dark mode, Runs on chip and the demo left), risk 3 (manifest read by Security, 64 KB cap, contrast checks; Windows WebView2 check and vendor drift remain); Databricks jobs, bundles and cost assessed in the parity levels now their screens are on main (#1816) on main at 03d2b53a; Databricks-familiar and Snowflake-familiar skins (#1879, Preview), a KratosForge label over the app's own pages and an engine chip saying 'This PC · no Fabric job' (#1847), capabilities by engine generated into docs/capabilities.md (#1837), tokens for shared shades and the rail stripe (#1891, #1896) on main at a7631920; End-to-end demonstration with mocked cloud parts (#1904); keyboard, axe and reduced-motion checks in every built-in skin (#1922); parity levels updated for the Fabric, Databricks and Snowflake looks (#1921, #1923); warning and ok shades on tokens (#1924, #1925) on main at de881016; Implementation review docs/product/reviews/PB-129-skins.md recommends Accept with documented limitations: appearance and workflow come in one skin, no Import skin screen yet, and the demonstration mocks the cloud parts; Implementation review docs/product/reviews/PB-129-skins.md: Accepted with Documented Limitations (Chris chose 'Accept with limits' on the decision card, 2026-11-06 19:18 UTC, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpGnum6rorUUxKrjte6fjpjv); limitations: appearance and workflow come in one skin; no Import skin screen yet; the demonstration mocks the cloud parts. Mix and match and the Import skin screen follow as their own items; Color token batches 3 to 5 done (#1963, #1966, #1967); Databricks- and Snowflake-familiar mark the active page in their own blue (#1920) on main at c750da45
- **Inventory features:** [FEAT-SHL-04](FEATURE_INVENTORY.md#feat-shl-04), [FEAT-EXT-05](FEATURE_INVENTORY.md#feat-ext-05)
- **Dependencies:** none
- **Owner:** Platform skins (Chris's Platform Skins brief, 2026-11-03 13:41Z (P0))
- **Mandatory (blocker):** The product owner set platform skins and experience parity as P0 in the Platform Skins brief of 2026-11-03 13:41 UTC.
- **Pull requests:** [#1756](https://github.com/KratosDataGod/KratosForge/pull/1756), [#1759](https://github.com/KratosDataGod/KratosForge/pull/1759), [#1770](https://github.com/KratosDataGod/KratosForge/pull/1770), [#1772](https://github.com/KratosDataGod/KratosForge/pull/1772), [#1773](https://github.com/KratosDataGod/KratosForge/pull/1773), [#1816](https://github.com/KratosDataGod/KratosForge/pull/1816), [#1837](https://github.com/KratosDataGod/KratosForge/pull/1837), [#1847](https://github.com/KratosDataGod/KratosForge/pull/1847), [#1879](https://github.com/KratosDataGod/KratosForge/pull/1879), [#1891](https://github.com/KratosDataGod/KratosForge/pull/1891), [#1896](https://github.com/KratosDataGod/KratosForge/pull/1896), [#1904](https://github.com/KratosDataGod/KratosForge/pull/1904), [#1920](https://github.com/KratosDataGod/KratosForge/pull/1920), [#1921](https://github.com/KratosDataGod/KratosForge/pull/1921), [#1922](https://github.com/KratosDataGod/KratosForge/pull/1922), [#1923](https://github.com/KratosDataGod/KratosForge/pull/1923), [#1924](https://github.com/KratosDataGod/KratosForge/pull/1924), [#1925](https://github.com/KratosDataGod/KratosForge/pull/1925), [#1963](https://github.com/KratosDataGod/KratosForge/pull/1963), [#1966](https://github.com/KratosDataGod/KratosForge/pull/1966), [#1967](https://github.com/KratosDataGod/KratosForge/pull/1967)
- **Acceptance criteria:**
    - Appearance, workflow, platform and engine are independent settings
    - A skin is declarative configuration, validated on import, and can't change credentials, permissions, engine behaviour or project data
    - Switching skins keeps open work, connections and execution settings
    - Every skin keeps local-first, multi-engine, optimization, training and deployment features reachable
    - The end-to-end demonstration in the brief is recorded, with mocked parts named

### PB-132

**Choose a skin's colors and rail separately** · P3 (score 1.75) · M · confidence Medium · Proposed

- **Problem:** A skin bundles appearance and workflow, so a person can't pair one platform's navigation with another's colors.
- **Proposed capability:** Appearance (colors) and workflow (rail order and labels) can be chosen separately in Settings > Appearance, alongside the color mode.
- **Current-state evidence:** Follow-up named in PB-129's acceptance (2026-11-06); not started
- **Inventory features:** [FEAT-SHL-04](FEATURE_INVENTORY.md#feat-shl-04), [FEAT-EXT-05](FEATURE_INVENTORY.md#feat-ext-05)
- **Dependencies:** none
- **Owner:** Platform skins (PB-129 acceptance limitations)
- **Acceptance criteria:**
    - Appearance and workflow are separate settings, and any pair works
    - Switching either keeps open work, connections and execution settings
    - Both persist across restarts

### PB-133

**Import and export skins in Settings** · P3 (score 1.75) · S · confidence Medium · Proposed

- **Problem:** Skin validation exists in the engine, but people can only choose the four built-in skins.
- **Proposed capability:** Settings > Appearance can import a skin file through skins.parse and export the current skin; a refused file says why.
- **Current-state evidence:** Follow-up named in PB-129's acceptance (2026-11-06); not started
- **Inventory features:** [FEAT-SHL-04](FEATURE_INVENTORY.md#feat-shl-04), [FEAT-EXT-05](FEATURE_INVENTORY.md#feat-ext-05)
- **Dependencies:** none
- **Owner:** Platform skins (PB-129 acceptance limitations)
- **Acceptance criteria:**
    - Import goes through skins.parse and refuses anything the validator refuses, saying why
    - An imported skin can't change credentials, permissions, engine behaviour or project data
    - Export writes a file that imports again unchanged
    - Reset to defaults removes imported skins

## Enterprise Shared Services

| Id | Item | Priority | Owner | Effort | State |
| --- | --- | --- | --- | --- | --- |
| [PB-052](#pb-052) | Verify the central platform on a tenant | P1 | Master product (unassigned) | M | In progress |
| [PB-053](#pb-053) | Scheduled shortcut health check with alerts | P2 | Master product (unassigned) | S | Accepted |
| [PB-054](#pb-054) | Screens for platform revoke and source list | P2 | Master product (unassigned) | S | Accepted |
| [PB-105](#pb-105) | Simplified incident management | P3 | Simplified incident management | L | In progress |
| [PB-130](#pb-130) | Data product promises, status and change windows | P3 | Data mesh | M | Accepted |

### PB-052

**Verify the central platform on a tenant** · P1 (score 1.8) · M · confidence Medium · In progress

- **Problem:** SQL_Platform T-SQL runs only on SQLite in tests; whether User Data Functions expose the executing user is unverified; domain import shape is unverified.
- **Proposed capability:** A live check of setup, join, key issue, requests and domain import on a non-production tenant before anyone moves real keys.
- **Current-state evidence:** docs/platform.md lists the unverified points; central/setup.py setup() and join() have no tests; Smoke flows 11 to 16 merged (#919); upgrade, retry and role proofs with Fabric faked (#1036, #1038, #1041, #1045) on main at 188d5a93; A test runs every role write in the role matrix and requires an audit row naming the caller; three unaudited writes are now audited (#1200) on main at f3750b9d; Requests record what their approval made, declines and withdrawals say what stays in Fabric, deletes refuse while something still uses the domain, landing zone or source, and changes anyone may make are on the audit trail (#1205 to #1354, with Fabric faked) on main at b3c5b223; not run on a tenant; UDF_Platform's connected data source names SqlDbNative too (#1754) on main at 9b7848eb; UDF_Platform: the SQL connection's type in artifactType as Fabric documents, and parameter names without underscores (#1813, #1819) on main at 03d2b53a; Central platform dry run with Fabric faked, plus the live check plan (#3662); no tenant run yet on main at d126dc08
- **Inventory features:** [FEAT-MESH-01](FEATURE_INVENTORY.md#feat-mesh-01), [FEAT-MESH-02](FEATURE_INVENTORY.md#feat-mesh-02), [FEAT-MESH-04](FEATURE_INVENTORY.md#feat-mesh-04)
- **Dependencies:** [PB-002](#pb-002), Direction changes (Chris's unit testing, 2026-10-18, item 24 and 25): shared landing workspace and a keys database in a dedicated workspace change what the tenant check sets up
- **Owner:** Master product (unassigned)
- **Mandatory (required):** Central business keys are shared data; a defect would corrupt keys across every domain.
- **Pull requests:** [#919](https://github.com/KratosDataGod/KratosForge/pull/919), [#1036](https://github.com/KratosDataGod/KratosForge/pull/1036), [#1038](https://github.com/KratosDataGod/KratosForge/pull/1038), [#1041](https://github.com/KratosDataGod/KratosForge/pull/1041), [#1045](https://github.com/KratosDataGod/KratosForge/pull/1045), [#1166](https://github.com/KratosDataGod/KratosForge/pull/1166), [#1200](https://github.com/KratosDataGod/KratosForge/pull/1200), [#1205](https://github.com/KratosDataGod/KratosForge/pull/1205), [#1213](https://github.com/KratosDataGod/KratosForge/pull/1213), [#1239](https://github.com/KratosDataGod/KratosForge/pull/1239), [#1241](https://github.com/KratosDataGod/KratosForge/pull/1241), [#1243](https://github.com/KratosDataGod/KratosForge/pull/1243), [#1244](https://github.com/KratosDataGod/KratosForge/pull/1244), [#1255](https://github.com/KratosDataGod/KratosForge/pull/1255), [#1259](https://github.com/KratosDataGod/KratosForge/pull/1259), [#1265](https://github.com/KratosDataGod/KratosForge/pull/1265), [#1267](https://github.com/KratosDataGod/KratosForge/pull/1267), [#1308](https://github.com/KratosDataGod/KratosForge/pull/1308), [#1309](https://github.com/KratosDataGod/KratosForge/pull/1309), [#1322](https://github.com/KratosDataGod/KratosForge/pull/1322), [#1328](https://github.com/KratosDataGod/KratosForge/pull/1328), [#1335](https://github.com/KratosDataGod/KratosForge/pull/1335), [#1348](https://github.com/KratosDataGod/KratosForge/pull/1348), [#1351](https://github.com/KratosDataGod/KratosForge/pull/1351), [#1353](https://github.com/KratosDataGod/KratosForge/pull/1353), [#1354](https://github.com/KratosDataGod/KratosForge/pull/1354), [#1716](https://github.com/KratosDataGod/KratosForge/pull/1716), [#1754](https://github.com/KratosDataGod/KratosForge/pull/1754), [#1813](https://github.com/KratosDataGod/KratosForge/pull/1813), [#1819](https://github.com/KratosDataGod/KratosForge/pull/1819), [#3662](https://github.com/KratosDataGod/KratosForge/pull/3662)
- **Story issues:** [#909](https://github.com/KratosDataGod/KratosForge/issues/909)
- **Acceptance criteria:**
    - Setup and join run on the maintainer's tenant and are recorded
    - Two concurrent key requests never share a key on Fabric SQL database
    - UDF caller identity confirmed or the design changed

### PB-053

**Scheduled shortcut health check with alerts** · P2 (score 2.12) · S · confidence Medium · Accepted

- **Problem:** Broken shortcuts are found only when someone opens the page.
- **Proposed capability:** A scheduled check (app or agent) that posts to Teams once per break.
- **Current-state evidence:** docs/shortcuts.md lists it as not built; [shortcut_health] in agent.toml runs the check on a schedule and posts each break once through platform_notify's ledger (#902) on main at b19b7456; No implementation review; checked against product data and main in acceptance batch 2 of 2026-10-29 (product-management/in-review-acceptance-batch-2.html): Accepted with Documented Limitations (Chris chose 'Accept all as recommended' on the decision card, 2026-10-30, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpKnZygxfq5AA9Hd5e1zTC9b); limitations: Runs in the agent only, not the desktop app, and only on the agent's own environments. Preview, not run on a tenant.
- **Inventory features:** [FEAT-ONE-03](FEATURE_INVENTORY.md#feat-one-03)
- **Dependencies:** none
- **Owner:** Master product (unassigned)
- **Pull requests:** [#902](https://github.com/KratosDataGod/KratosForge/pull/902)
- **Story issues:** [#857](https://github.com/KratosDataGod/KratosForge/issues/857)
- **Acceptance criteria:**
    - The agent runs the check on a schedule
    - A new break posts once

### PB-054

**Screens for platform revoke and source list** · P2 (score 2.07) · S · confidence High · Accepted

- **Problem:** Platform admins can't revoke a grant or list sources from the app though the engine supports both.
- **Proposed capability:** Revoke in Platform > Access and a sources list.
- **Current-state evidence:** platform_revoke and platform_sources have no caller in app/ui; PR #694: a product's page takes a project's access away (Preview); the source list screen is not checked here; Implementation review docs/product/reviews/PB-054-694.md: Accepted with Documented Limitations (Chris 'I accept all 4', 2026-10-26, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpREfN9JPWyocAdUEQR2tzj9); limitations: the sources list isn't built and revoke hasn't run against a tenant's UDF_Platform
- **Inventory features:** [FEAT-MESH-01](FEATURE_INVENTORY.md#feat-mesh-01)
- **Dependencies:** none
- **Owner:** Master product (unassigned)
- **Pull requests:** [#694](https://github.com/KratosDataGod/KratosForge/pull/694)
- **Acceptance criteria:**
    - An admin revokes a grant with confirmation and it is audited

### PB-105

**Simplified incident management** · P3 (score 1.43) · L · confidence Low · In progress

- **Problem:** Incidents open automatically from workload health, but there is no simple way to triage them across teams or hand them to the service desk an organization already uses; ServiceNow-style tools are complex.
- **Proposed capability:** Owned and specified by the Simplified incident management thread, from Chris's unit testing on 2026-10-18 (item 33): detect, triage and hand off, either stored in a central lakehouse or handed to ServiceNow or Jira. Not restated here.
- **Current-state evidence:** Chris's unit testing, 2026-10-18, item 33; Incidents today: sidecar/fabric_desktop/workloads/incidents.py (PRs #74, #79, #125, #127); Stage 2: numbers, priorities and SLAs on screen, Report an incident and Change priority (#1735) on main at 9b7848eb; Stage 3: incidents assigned to you in the bell, with Teams or email delivery (#1799, Preview); notices can go by Teams, a Power Automate flow or the company mail server (#1800); a saved alert address never comes back to the page (#1802) on main at 1ca71e38; Stage 4 engine: time to acknowledge, time to resolve and SLAs met from the incident tables (#2467) on main at 47416473. Left, per the owning thread on 2026-11-11: the stage 4 reports screen (needs a UX mockup) and stage 5, opening tickets in ServiceNow or Jira Service Management (needs Chris's go and a Security read); Data health (owned by Workload management): an engine for freshness, volume and schema from the Delta log (#2912), Monitor > Data health watches tables (#2919), and an alert can open an incident (#2968) on main at 7be2906d; Data health saves survive crashes and other processes (#2979); a hanging check shows as not finished (#3000); incidents keep an opening or a told-downstream note when a write fails partway (#3009) on main at ad1ac4cf; An incident opening reaches Teams even if a later step fails, with end-to-end tests from Data health to Teams (#3049) on main at 1719d5db; A time with no zone no longer breaks the incident board; watch and SLA error paths tested (#3244) on main at a73ebb71; A time with no zone is UTC everywhere in incidents; desk, history and evaluate error paths tested (#3259) on main at b4bc548d; Stage 4 reports screen built (Preview): Monitor > KratosForge > Operations > Incidents > Reports, beside Board, shows incidents_measures for one environment over 7, 30 or 90 days (summary, one row per priority, No target, Nothing to measure and None judged yet, never 0), from the UX mockup Chris approved on 2026-11-24 with ticket integration left out. Stage 5, opening tickets in ServiceNow or Jira Service Management, still waits on Chris's go and a Security read; SLA report screen under Reports, beside Board (#3353, stage 4, Preview); data health failure tests fixed three bugs (#3374) on main at f679a9ca; Data health proves the list checks four tables at a time (#3461) on main at c8511f1b
- **Inventory features:** [FEAT-OPS-02](FEATURE_INVENTORY.md#feat-ops-02)
- **Dependencies:** none
- **Owner:** Simplified incident management
- **Merged duplicates:** Builds on PB-047 incident screens (Workload management)
- **Pull requests:** [#1735](https://github.com/KratosDataGod/KratosForge/pull/1735), [#1799](https://github.com/KratosDataGod/KratosForge/pull/1799), [#1800](https://github.com/KratosDataGod/KratosForge/pull/1800), [#1802](https://github.com/KratosDataGod/KratosForge/pull/1802), [#1867](https://github.com/KratosDataGod/KratosForge/pull/1867), [#1954](https://github.com/KratosDataGod/KratosForge/pull/1954), [#1970](https://github.com/KratosDataGod/KratosForge/pull/1970), [#1986](https://github.com/KratosDataGod/KratosForge/pull/1986), [#1990](https://github.com/KratosDataGod/KratosForge/pull/1990), [#1992](https://github.com/KratosDataGod/KratosForge/pull/1992), [#1994](https://github.com/KratosDataGod/KratosForge/pull/1994), [#1996](https://github.com/KratosDataGod/KratosForge/pull/1996), [#2006](https://github.com/KratosDataGod/KratosForge/pull/2006), [#2007](https://github.com/KratosDataGod/KratosForge/pull/2007), [#2044](https://github.com/KratosDataGod/KratosForge/pull/2044), [#2467](https://github.com/KratosDataGod/KratosForge/pull/2467), [#2912](https://github.com/KratosDataGod/KratosForge/pull/2912), [#2919](https://github.com/KratosDataGod/KratosForge/pull/2919), [#2968](https://github.com/KratosDataGod/KratosForge/pull/2968), [#2979](https://github.com/KratosDataGod/KratosForge/pull/2979), [#3000](https://github.com/KratosDataGod/KratosForge/pull/3000), [#3009](https://github.com/KratosDataGod/KratosForge/pull/3009), [#3049](https://github.com/KratosDataGod/KratosForge/pull/3049), [#3244](https://github.com/KratosDataGod/KratosForge/pull/3244), [#3259](https://github.com/KratosDataGod/KratosForge/pull/3259), [#3353](https://github.com/KratosDataGod/KratosForge/pull/3353), [#3374](https://github.com/KratosDataGod/KratosForge/pull/3374), [#3461](https://github.com/KratosDataGod/KratosForge/pull/3461)
- **Acceptance criteria:**
    - As defined by its owning thread

### PB-130

**Data product promises, status and change windows** · P3 (score 1.56) · M · confidence Medium · Accepted

- **Problem:** Readers of a data product can't see what its team promises about freshness and quality, or whether the promise is kept.
- **Proposed capability:** A data product can promise readers how fresh and clean its data is; its page shows Kept or Broken, a broken promise opens an incident, a Status view shows Red, Amber or Green, and Platform > Govern shows the change window.
- **Current-state evidence:** Promises and incidents (#1737), input checks (#1744), promise on the product page and dialog (#1774), change window card (#1775), Status view (#1780), all Preview on main at 9b7848eb; Owner scores (Data mesh, 2026-11-07, from the code on main and the Wave 2 reviews; they replace values copied from PB-052): developer value 2, product teams set a promise in the product dialog and readers open a Status view, not daily work for most developers; CU reduction 1, no Fabric compute moves, and status reports add a UDF_Platform call only when a status changes (incident_service._report_product_status); enterprise value 4, promises, Red/Amber/Green status and a change window are governance signals buyers ask for, but all are Preview, warn only and not a rollout condition; differentiation 3, UNVERIFIED, COMPETITIVE_CAPABILITY_MATRIX.md has no row for data product promises or status; strategic alignment 3, data mesh governance supports deploying to Fabric but isn't the local develop-and-run core; complexity 3, five PRs adding catalog.product.promise and catalog.product_status, a promise incident kind, platform operations and screens on three pages; risk 3, writes are limited to new catalog rows behind require_member and changes only warn, but the new UDF_Platform operations haven't run on a tenant and core.py needs Finish or repair; Implementation review docs/product/reviews/PB-130-promises.md recommends Accept with documented limitations: the screens are Preview and untested on a tenant, Status is only as current as the team's own incident check, and the change window advises without blocking. 408 engine tests and 18 browser tests pass on main at 56e3826b; Implementation review docs/product/reviews/PB-130-promises.md: Accepted with Documented Limitations (Chris chose 'Accept with limits' on the decision card, 2026-11-07 13:17 UTC, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpTcvHfkEFgjqcbKt2fwWMst); limitations: all three screens are Preview and untested on a Fabric tenant; Status is only as current as the team's own incident check; the change window warns and never blocks a promote; Data product and link names, and integration patterns, checked as they are used (#3017) on main at 1719d5db; Product and link names checked first, never a Windows device name (#3070) on main at 75bf5b39
- **Inventory features:** [FEAT-MESH-04](FEATURE_INVENTORY.md#feat-mesh-04), [FEAT-GOV-01](FEATURE_INVENTORY.md#feat-gov-01), [FEAT-MESH-05](FEATURE_INVENTORY.md#feat-mesh-05)
- **Dependencies:** [PB-002](#pb-002)
- **Owner:** Data mesh (Data mesh Wave 2)
- **Pull requests:** [#1737](https://github.com/KratosDataGod/KratosForge/pull/1737), [#1744](https://github.com/KratosDataGod/KratosForge/pull/1744), [#1774](https://github.com/KratosDataGod/KratosForge/pull/1774), [#1775](https://github.com/KratosDataGod/KratosForge/pull/1775), [#1780](https://github.com/KratosDataGod/KratosForge/pull/1780), [#3017](https://github.com/KratosDataGod/KratosForge/pull/3017), [#3070](https://github.com/KratosDataGod/KratosForge/pull/3070)
- **Acceptance criteria:**
    - A product's promise is shown to readers and its team sees Kept or Broken
    - A broken promise opens one incident
    - Status and change window views read the same records

## Data Governance and Quality

| Id | Item | Priority | Owner | Effort | State |
| --- | --- | --- | --- | --- | --- |
| [PB-056](#pb-056) | Enterprise policy registry | P2 | Enterprise governance foundation | M | Accepted |
| [PB-057](#pb-057) | Offline policy validation | P1 | Enterprise governance foundation | M | Accepted |
| [PB-059](#pb-059) | Governance exception requests and approvals | P2 | Enterprise governance foundation | M | Accepted |
| [PB-060](#pb-060) | Sensitive data classification that complements Fabric sensitivity labels | P2 | Enterprise readiness | L | Proposed |
| [PB-081](#pb-081) | Column lineage view | P1 | Staged roadmap | M | Accepted |
| [PB-082](#pb-082) | Versioned data contracts with consumer declarations | P2 | Staged roadmap | M | Accepted |
| [PB-083](#pb-083) | Endorsed items scope in the catalog | P2 | Master product (unassigned) | S | Accepted |
| [PB-084](#pb-084) | One late-table alert, not two | P2 | Workload management | S | Accepted |
| [PB-108](#pb-108) | Best-practice checks and governance templates | P1 | Enterprise governance foundation | L | Accepted |
| [PB-111](#pb-111) | Check now covers SQL scripts and scheduled notebooks | P2 | Enterprise governance foundation | S | Accepted |
| [PB-112](#pb-112) | Semantic model best-practice checks in governance policies | P2 | Best Practice Analyzer | M | Accepted |
| [PB-115](#pb-115) | Run the Fabric Best Practice Analyzer live | P2 | Best Practice Analyzer | M | In progress |

### PB-056

**Enterprise policy registry** · P2 (score 2.38) · M · confidence Medium · Accepted

- **Problem:** Policies (naming, schema, quality, classification, ownership) live in project files with no central, versioned source.
- **Proposed capability:** Owned and specified by the Enterprise governance foundation thread (GOV-001).
- **Current-state evidence:** No policy registry in the repo; PR #119 merged 2026-10-17; awaiting implementation review; No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4)
- **Inventory features:** [FEAT-GOV-05](FEATURE_INVENTORY.md#feat-gov-05)
- **Dependencies:** Overlaps HD-031 label Block as not enforced (governance) (Codebase audit and hardening backlog, PB-101)
- **Owner:** Enterprise governance foundation (GOV-001)
- **Pull requests:** [#119](https://github.com/KratosDataGod/KratosForge/pull/119)
- **Acceptance criteria:**
    - As defined in GOV-001 by its owning thread

### PB-057

**Offline policy validation** · P1 (score 2.8) · M · confidence Medium · Accepted

- **Problem:** Policy checks need Fabric today or don't exist.
- **Proposed capability:** Owned and specified by the Enterprise governance foundation thread (GOV-002; GOV-003..005 follow there).
- **Current-state evidence:** No offline validator; GOV-002 built: hash-checked policy packages and offline Check (#882); GOV-003 enforcement is issue #903 on main at b19b7456; No implementation review; checked against product data and main in acceptance batch 2 of 2026-10-29 (product-management/in-review-acceptance-batch-2.html): Accepted with Documented Limitations (Chris chose 'Accept all as recommended' on the decision card, 2026-10-30, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpKnZygxfq5AA9Hd5e1zTC9b); limitations: Packages are hash-checked, not signed. An offline check can't read catalog text, product terms, endorsement or run logs, so those rules say unknown. No screen to pick a package.
- **Inventory features:** [FEAT-GOV-05](FEATURE_INVENTORY.md#feat-gov-05)
- **Dependencies:** [PB-056](#pb-056)
- **Owner:** Enterprise governance foundation (GOV-002, GOV-003..005)
- **Pull requests:** [#882](https://github.com/KratosDataGod/KratosForge/pull/882), [#924](https://github.com/KratosDataGod/KratosForge/pull/924)
- **Story issues:** [#855](https://github.com/KratosDataGod/KratosForge/issues/855), [#903](https://github.com/KratosDataGod/KratosForge/issues/903)
- **Acceptance criteria:**
    - As defined in GOV-002 by its owning thread

### PB-059

**Governance exception requests and approvals** · P2 (score 1.96) · M · confidence Medium · Accepted

- **Problem:** Exceptions are lines in a project file with no request, approval or history.
- **Proposed capability:** Request, approve and expire exceptions with history, aligned with the policy registry.
- **Current-state evidence:** meta/project.py exceptions.toml; PR #603 shows approved exceptions and warns before they end; #605 adds exception requests on the Governance tab; Implementation review docs/product/reviews/PB-059-605.md: FD-129 narrowed to policy exceptions and Accepted with Documented Limitations (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4); limitation: exceptions.toml entries have no request, approval or audit entry, and their approver is free text
- **Inventory features:** [FEAT-GOV-03](FEATURE_INVENTORY.md#feat-gov-03)
- **Dependencies:** [PB-056](#pb-056)
- **Owner:** Enterprise governance foundation (FD-129)
- **Pull requests:** [#603](https://github.com/KratosDataGod/KratosForge/pull/603), [#605](https://github.com/KratosDataGod/KratosForge/pull/605), [#838](https://github.com/KratosDataGod/KratosForge/pull/838)
- **Acceptance criteria:**
    - As defined in FD-129 by the Enterprise governance foundation thread (moved from Enterprise readiness on 2026-10-17), built on the GOV-001 policy registry

### PB-060

**Sensitive data classification that complements Fabric sensitivity labels** · P2 (score 1.8) · L · confidence Low · Proposed

- **Problem:** Columns carry no classification; a UDF exists with no caller.
- **Proposed capability:** Classification captured in contracts and carried to products, reading and writing Fabric sensitivity labels rather than replacing them.
- **Current-state evidence:** central/udf.py set_classification has no caller
- **Inventory features:** [FEAT-GOV-06](FEATURE_INVENTORY.md#feat-gov-06)
- **Dependencies:** [PB-056](#pb-056), Direction (Chris's unit testing, 2026-10-18, item 27): integrate with external catalogs such as Collibra rather than build catalog features
- **Owner:** Enterprise readiness (FD-131, GOV-00x)
- **Acceptance criteria:**
    - As defined in FD-131 and the governance foundation thread

### PB-081

**Column lineage view** · P1 (score 3.06) · M · confidence High · Accepted

- **Problem:** Column lineage is computed but no screen shows it.
- **Proposed capability:** A lineage view after a mockup, as the staged roadmap plans.
- **Current-state evidence:** dataops.js calls meta_lineage; PR #124 merged 2026-10-17; awaiting implementation review; No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted with Documented Limitations (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4); limitations: Columns added by Python code can't be traced.; Lineage impact: what a column change breaks, before you make it (#2918, Preview) on main at 7be2906d; Export lineage as OpenLineage run events (#2949, Preview) on main at bdb6f251; An expression too long to parse no longer crashes the engine; unreadable ones show as unknown (#3156) on main at 0fdeb4d7; Lineage and metadata hardening for large projects, list sources and save rollback (#3221) on main at 3b422564; OpenLineage export to spec, column impact without misses, and source renames that save and run (#3402) on main at c8511f1b; Change impact gathers checks and readers once, not per reached column (#3591, WR-643) on main at be20c203
- **Inventory features:** [FEAT-META-17](FEATURE_INVENTORY.md#feat-meta-17)
- **Dependencies:** none
- **Owner:** Staged roadmap (FD-128)
- **Pull requests:** [#124](https://github.com/KratosDataGod/KratosForge/pull/124), [#2918](https://github.com/KratosDataGod/KratosForge/pull/2918), [#2949](https://github.com/KratosDataGod/KratosForge/pull/2949), [#3156](https://github.com/KratosDataGod/KratosForge/pull/3156), [#3221](https://github.com/KratosDataGod/KratosForge/pull/3221), [#3402](https://github.com/KratosDataGod/KratosForge/pull/3402), [#3591](https://github.com/KratosDataGod/KratosForge/pull/3591)
- **Acceptance criteria:**
    - As defined in FD-128 by its owning program

### PB-082

**Versioned data contracts with consumer declarations** · P2 (score 2.38) · M · confidence Medium · Accepted

- **Problem:** Breaking changes are blocked, but consumers can't declare what they read or see deprecations.
- **Proposed capability:** Consumer declarations and deprecation windows on product ports.
- **Current-state evidence:** meta/mesh.py breaking-change check; PR #701 (FD-127 8.2): port version history, accepted versions on links, deprecation dates with Teams notices, in the engine; Implementation review docs/product/reviews/PB-082-701.md: Accepted with Documented Limitations (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4); limitations: Every finding is fixed (#817, #836).
- **Inventory features:** [FEAT-MESH-05](FEATURE_INVENTORY.md#feat-mesh-05)
- **Dependencies:** none
- **Owner:** Staged roadmap (FD-127)
- **Pull requests:** [#701](https://github.com/KratosDataGod/KratosForge/pull/701), [#836](https://github.com/KratosDataGod/KratosForge/pull/836)
- **Acceptance criteria:**
    - As defined in FD-127 by its owning program

### PB-083

**Endorsed items scope in the catalog** · P2 (score 1.9) · S · confidence High · Accepted

- **Problem:** The Endorsed filter is always unavailable and its reason text points at an embedded catalog that doesn't exist.
- **Proposed capability:** Fix the text now; read endorsements when a supported API is confirmed.
- **Current-state evidence:** service.py endorsements returns available:false; docs/troubleshooting.md; Endorsement badges show on data products (#627); the catalog filter is still missing; The Endorsed filter's reason text and troubleshooting.md say what happens (#889) on main at 188d5a93; No implementation review; checked against product data and main in acceptance batch 2 of 2026-10-29 (product-management/in-review-acceptance-batch-2.html): Accepted (Chris chose 'Accept all as recommended' on the decision card, 2026-10-30, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpKnZygxfq5AA9Hd5e1zTC9b)
- **Inventory features:** [FEAT-ONE-02](FEATURE_INVENTORY.md#feat-one-02)
- **Dependencies:** none
- **Owner:** Master product (unassigned)
- **Pull requests:** [#889](https://github.com/KratosDataGod/KratosForge/pull/889)
- **Story issues:** [#856](https://github.com/KratosDataGod/KratosForge/issues/856)
- **Acceptance criteria:**
    - Reason text and troubleshooting.md describe what actually happens

### PB-084

**One late-table alert, not two** · P2 (score 1.84) · S · confidence High · Accepted

- **Problem:** Freshness alerts and incidents can both post the same late table to Teams.
- **Proposed capability:** Freshness evaluated as incidents with one routing path.
- **Current-state evidence:** docs/agent.md notes duplicates; meta/freshness.py and workloads/incidents.py; PR #127 merged 2026-10-17; awaiting implementation review; acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): kept In review (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4): The criterion, one Teams message per late table, isn't met yet.; acceptance batch 2 of 2026-10-29 (product-management/in-review-acceptance-batch-2.html): kept In review (Chris chose 'Accept all as recommended' on the decision card, 2026-10-30, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpKnZygxfq5AA9Hd5e1zTC9b): The criterion isn't met yet.; Chris chose fix (a), only incidents post to Teams (#1553), on the decision card, 2026-11-02, project message cmsg_018T4o2pQdpbLBNhHpgVNNGp9E69mHnrLDZd1KveHm86SM; stays In review until #1553 merges; Fix (a) merged: only incidents post to Teams, once when a table goes late and once when it recovers, with Preview on or off (#1553) on main at 9367abf7; Implementation review docs/product/reviews/PB-084-1553.md (2026-11-02): criteria met; recommend Accept with Documented Limitations; Implementation review docs/product/reviews/PB-084-1553.md: Accepted with Documented Limitations (Chris chose 'Accept all four as recommended' on the decision card, 2026-11-03, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpUAPuMuwCvujJpe76xnHm5f); limitations: no Windows or live Teams run; with Preview off the incident list uses capacity for an environment in Fabric
- **Inventory features:** [FEAT-GOV-01](FEATURE_INVENTORY.md#feat-gov-01), [FEAT-OPS-02](FEATURE_INVENTORY.md#feat-ops-02)
- **Dependencies:** none
- **Owner:** Workload management (FD-123)
- **Pull requests:** [#127](https://github.com/KratosDataGod/KratosForge/pull/127), [#1553](https://github.com/KratosDataGod/KratosForge/pull/1553)
- **Acceptance criteria:**
    - A late table produces one Teams message

### PB-108

**Best-practice checks and governance templates** · P1 (score 2.83) · L · confidence Medium · Accepted

- **Problem:** Teams have no shared, editable best-practice rules that check notebooks, SQL and semantic models before they reach Fabric.
- **Proposed capability:** Governance owns templates (policies with Check now, user-added rules, locks, exceptions); the Best Practice Analyzer thread owns the checkers (notebook NB001-012, SQL SQ001-010, semantic model BPA through semantic-link-labs in Fabric).
- **Current-state evidence:** Chris 2026-10-24: 'more on governance and best practices. Allow for people to add their own templates'; Draft PRs #560 (BPA engine), #643 (notebook rules), #648 (templates and Check now), #649 (SQL rules), #651 (RE2 naming checks); Implementation review docs/product/reviews/PB-108-643.md: Accepted with Documented Limitations (Chris 'Go on all', 2026-10-26, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpVYtS9wxoAC4YeAMMvSdTtB); limitations tracked in PB-111 and PB-112
- **Inventory features:** [FEAT-GOV-05](FEATURE_INVENTORY.md#feat-gov-05), [FEAT-GOV-09](FEATURE_INVENTORY.md#feat-gov-09)
- **Dependencies:** [PB-056](#pb-056)
- **Owner:** Enterprise governance foundation (NB001-012, SQ001-010, GOV templates)
- **Pull requests:** [#643](https://github.com/KratosDataGod/KratosForge/pull/643), [#648](https://github.com/KratosDataGod/KratosForge/pull/648), [#649](https://github.com/KratosDataGod/KratosForge/pull/649), [#651](https://github.com/KratosDataGod/KratosForge/pull/651), [#664](https://github.com/KratosDataGod/KratosForge/pull/664), [#671](https://github.com/KratosDataGod/KratosForge/pull/671), [#713](https://github.com/KratosDataGod/KratosForge/pull/713)
- **Acceptance criteria:**
    - Each rule set registers through governance_checks.register and is off unless a policy names it
    - Check now runs offline for notebooks and SQL; model checks say they run in Fabric and use capacity

### PB-111

**Check now covers SQL scripts and scheduled notebooks** · P2 (score 2.43) · S · confidence Medium · Accepted

- **Problem:** Check now has no SQL scripts to give the SQL rules SQ001-SQ010, and checks notebooks as unscheduled, so a policy naming SQ rules or NB004/NB008 always shows not checked.
- **Proposed capability:** Check now collects this PC's SQL scripts (project .sql files and saved queries) for the SQL rules, and marks notebooks that have a schedule so the scheduled-only rules NB004 and NB008 run on them.
- **Current-state evidence:** PB-108 implementation review, findings 2 and 5 (docs/product/reviews/PB-108-643.md); docs/governance.md: Check now has no SQL scripts yet; NB004 and NB008 are for scheduled runs; PR #798: Check now gives the SQL rules this PC's SQL scripts and runs NB004 and NB008 on notebooks with a PC schedule; a Fabric-only schedule isn't read yet; Implementation review docs/product/reviews/PB-111-798.md: Accepted with Documented Limitations (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4); limitations: A notebook run only by a Fabric schedule isn't checked. #844 now covers notebooks run by a pipeline scheduled on this PC (the review's finding 1).
- **Inventory features:** [FEAT-GOV-09](FEATURE_INVENTORY.md#feat-gov-09)
- **Dependencies:** [PB-108](#pb-108)
- **Owner:** Enterprise governance foundation (central/checks_service.py governance_check_now)
- **Pull requests:** [#798](https://github.com/KratosDataGod/KratosForge/pull/798)
- **Acceptance criteria:**
    - A policy naming SQ rules shows pass or findings from this PC's SQL scripts, never not checked when scripts exist
    - NB004 and NB008 run in Check now on notebooks that have a schedule

### PB-112

**Semantic model best-practice checks in governance policies** · P2 (score 1.8) · M · confidence Medium · Accepted

- **Problem:** No semantic model checker is registered, so a policy can't name Best Practice Analyzer rules and Check now can't run them.
- **Proposed capability:** The BPA engine (#560) registers through governance_checks.register with runs_in="fabric"; Check now says those checks run in Fabric and use capacity, and stores their findings with store_fabric_findings.
- **Current-state evidence:** PB-108 implementation review, finding 1 (docs/product/reviews/PB-108-643.md); PR #753 registers SM001-SM007 so a policy can name them; they read the model on this PC, so no capacity is used, unlike the criterion's Fabric run; PR #560 merged: the Fabric BPA run with semantic-link-labs (engine); not yet run live; Implementation review docs/product/reviews/PB-112-753.md: Accepted with Documented Limitations (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4); limitations: The Fabric half of the criterion (BPA rules that need VertiPaq statistics) isn't proven live.
- **Inventory features:** [FEAT-GOV-09](FEATURE_INVENTORY.md#feat-gov-09), [FEAT-META-13](FEATURE_INVENTORY.md#feat-meta-13)
- **Dependencies:** [PB-108](#pb-108), Chris pastes the BPA cell error from the 2026-10-23 live run
- **Owner:** Best Practice Analyzer (#560 model_bpa)
- **Pull requests:** [#560](https://github.com/KratosDataGod/KratosForge/pull/560), [#753](https://github.com/KratosDataGod/KratosForge/pull/753)
- **Acceptance criteria:**
    - A policy can name semantic model rules; Check now says they run in Fabric and use capacity before running them

### PB-115

**Run the Fabric Best Practice Analyzer live** · P2 (score 1.8) · M · confidence Medium · In progress

- **Problem:** The Fabric half of PB-112 (BPA rules that need VertiPaq statistics, run on the deployed model with a capacity warning) has not run live; #560's engine run failed on 2026-10-23.
- **Proposed capability:** Check now runs the Fabric BPA (#560) on a deployed model after the capacity warning and stores its findings.
- **Current-state evidence:** Split from PB-112 when it was accepted with limitations on 2026-10-28 (PB-112 review, finding 1); PR #560 merged; not yet run live; The semantic model check notebook saves its error for the app when it fails (#1818) on main at 03d2b53a; The live test runs the semantic model best practices check once as model.bpa (#2913), built after the product owner's typed go of 2026-11-13; he typed 'yes, run it' for the live run on 2026-11-20 21:42Z, and it waits on his Allow on his PC on main at 0fdeb4d7; Semantic model Best practices check card, from the approved mockup (#3210, Preview) on main at 293fb38d; Review follow-ups to #3003 and #2913: DM002 CONVERT and the live test's model.bpa (#3218) on main at a73ebb71; A model's last best-practice check appears in Optimize > Opportunities (#3257, model_bpa_share) on main at be5ef815; The smoke test says it leaves out model.bpa, and two share rules are pinned in tests (#3409) on main at 42631cfc
- **Inventory features:** [FEAT-GOV-09](FEATURE_INVENTORY.md#feat-gov-09), [FEAT-META-13](FEATURE_INVENTORY.md#feat-meta-13)
- **Dependencies:** [PB-112](#pb-112), Chris pastes the BPA cell error from the live run
- **Owner:** Best Practice Analyzer (docs/product/reviews/PB-112-753.md finding 1)
- **Pull requests:** [#560](https://github.com/KratosDataGod/KratosForge/pull/560), [#1818](https://github.com/KratosDataGod/KratosForge/pull/1818), [#2913](https://github.com/KratosDataGod/KratosForge/pull/2913), [#3210](https://github.com/KratosDataGod/KratosForge/pull/3210), [#3218](https://github.com/KratosDataGod/KratosForge/pull/3218), [#3257](https://github.com/KratosDataGod/KratosForge/pull/3257), [#3409](https://github.com/KratosDataGod/KratosForge/pull/3409)
- **Acceptance criteria:**
    - A policy naming a VertiPaq-based BPA rule runs it in Fabric after the capacity warning and shows its findings

## Developer Experience and Productivity

| Id | Item | Priority | Owner | Effort | State |
| --- | --- | --- | --- | --- | --- |
| [PB-034](#pb-034) | Start the notebook wizard from a table | P2 | Prove | S | Proposed |
| [PB-062](#pb-062) | Save a support bundle from Settings | P2 | Enterprise readiness | S | In progress |
| [PB-077](#pb-077) | User and agent docs match the code | P2 | Master product (unassigned) | S | Accepted |
| [PB-078](#pb-078) | Preview tags match the docs | P1 | Master product (unassigned) | S | Accepted |
| [PB-085](#pb-085) | Declare cell dependencies and mark stale on new table versions | P2 | Prove | S | In progress |
| [PB-086](#pb-086) | Ready to work checklist | P1 | Enterprise readiness | S | Accepted |
| [PB-087](#pb-087) | Clean up downloaded preview files | P2 | Master product (unassigned) | S | Accepted |
| [PB-100](#pb-100) | Fuller What's new dialog | P3 | Fuller What's new dialog | S | Accepted |
| [PB-102](#pb-102) | UX and simplicity program | P1 | UX and simplicity oversight | XL | In progress |
| [PB-113](#pb-113) | Action-first experience program | P2 | Action-first experience | L | In progress |
| [PB-119](#pb-119) | Learn v1: lessons, labs and finding actions | P2 | Learning experience (LX) | L | Accepted |
| [PB-122](#pb-122) | Guided Development: levels, Try the fix and Compare | P2 | Guided development (GD) | L | In progress |
| [PB-123](#pb-123) | Learn phase 2: rule batches, Profile v2 and comparison lessons | P2 | Learning experience (LX) | L | In progress |
| [PB-125](#pb-125) | Learn ranks and profile pictures | P2 | Learning experience (LX) | M | Accepted |
| [PB-126](#pb-126) | Learn curriculum content batches by path | P2 | Learning experience (LX) | L | Accepted |
| [PB-128](#pb-128) | KratosForge Academy: DP-700 certification preparation | P3 | Academy | L | Accepted |
| [PB-134](#pb-134) | Developer classes and mastery | P3 | Build developer class and mastery system | L | In progress |
| [PB-135](#pb-135) | KratosForge Academy: Databricks Data Engineer Associate track | P3 | Academy | L | In progress |

### PB-034

**Start the notebook wizard from a table** · P2 (score 2.4) · S · confidence High · Proposed

- **Problem:** The wizard can't be launched from a lakehouse table, where most people start.
- **Proposed capability:** Open the wizard pre-filled from a table in the catalog or explorer.
- **Current-state evidence:** wizard.js entry points
- **Inventory features:** [FEAT-NB-10](FEATURE_INVENTORY.md#feat-nb-10)
- **Dependencies:** none
- **Owner:** Prove (Prove plan Stage 3)
- **Acceptance criteria:**
    - Right-click a table > New notebook from this table opens the wizard with it selected

### PB-062

**Save a support bundle from Settings** · P2 (score 2.3) · S · confidence High · In progress

- **Problem:** The support bundle was CLI only, so most users and help desks couldn't produce one.
- **Proposed capability:** Settings > Help > Save support bundle with a contents preview, as FD-138 asks.
- **Current-state evidence:** Smoke: CLI wrote about.json and CONTENTS.txt; Slice 1 merged: about.json records the policy state, secret settings show only whether they are set, and support_bundle.preview() and `support-bundle --preview` list the contents (#1177) on main at b3c5b223. The Settings button follows a mockup; Save support bundle shows what the zip holds and saves it to a chosen folder (#1679); the bundle records the policy file's SHA-256 and last change (#1870) on main at a7631920; Support bundles: proven to carry no secrets, a private key cut by the log tail is dropped (#2433), subscription keys and embed tokens hidden and UTF-16 logs read (#2457) on main at 47416473; Support-text redaction reads long text once (#3027) on main at ad1ac4cf; PEM blocks on Cookie-style lines are redacted (#3182) on main at 293fb38d; The support bundle is listed as saved from Settings, with two Home copy fixes (#3356) on main at 7b43ff88; The CLI and Settings support bundles hold the same files (#3714) on main at 5d5a87c0
- **Inventory features:** [FEAT-SHL-11](FEATURE_INVENTORY.md#feat-shl-11)
- **Dependencies:** none
- **Owner:** Enterprise readiness (FD-138)
- **Pull requests:** [#1177](https://github.com/KratosDataGod/KratosForge/pull/1177), [#1679](https://github.com/KratosDataGod/KratosForge/pull/1679), [#1870](https://github.com/KratosDataGod/KratosForge/pull/1870), [#2433](https://github.com/KratosDataGod/KratosForge/pull/2433), [#2457](https://github.com/KratosDataGod/KratosForge/pull/2457), [#2599](https://github.com/KratosDataGod/KratosForge/pull/2599), [#3027](https://github.com/KratosDataGod/KratosForge/pull/3027), [#3182](https://github.com/KratosDataGod/KratosForge/pull/3182), [#3356](https://github.com/KratosDataGod/KratosForge/pull/3356), [#3714](https://github.com/KratosDataGod/KratosForge/pull/3714)
- **Acceptance criteria:**
    - The bundle is saved from Settings after showing what it contains
    - Contents match the CLI bundle

### PB-077

**User and agent docs match the code** · P2 (score 2.45) · S · confidence High · Accepted

- **Problem:** Several docs describe behavior the code doesn't have (Report a problem adds the tenant id; workload views read agent status; the mailbox is unbuilt; incidents are a Delta table; %%sql publish).
- **Proposed capability:** Each mismatch fixed in the docs, with a doc-claims checklist added to the review template.
- **Current-state evidence:** See FEATURE_INVENTORY.md limitations for FEAT-SHL-10, FEAT-ORC-04, FEAT-ORC-05, FEAT-OPS-02, FEAT-FAB-06; The package's mismatches corrected (#876) on main at b19b7456; No implementation review; checked against product data and main in acceptance batch 2 of 2026-10-29 (product-management/in-review-acceptance-batch-2.html): Accepted (Chris chose 'Accept all as recommended' on the decision card, 2026-10-30, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpKnZygxfq5AA9Hd5e1zTC9b)
- **Inventory features:** [FEAT-SHL-10](FEATURE_INVENTORY.md#feat-shl-10), [FEAT-ORC-04](FEATURE_INVENTORY.md#feat-orc-04), [FEAT-ORC-05](FEATURE_INVENTORY.md#feat-orc-05), [FEAT-OPS-02](FEATURE_INVENTORY.md#feat-ops-02), [FEAT-FAB-06](FEATURE_INVENTORY.md#feat-fab-06)
- **Dependencies:** Overlaps UX-002 broken help links and a test for every link; UX-019 help on every screen (UX and simplicity backlog, PB-102), Theme (Chris's unit testing, 2026-10-18, items 9, 14, 18, 28, 34): a docs page per area, linked from each page's in-app guidance
- **Owner:** Master product (unassigned)
- **Pull requests:** [#876](https://github.com/KratosDataGod/KratosForge/pull/876)
- **Story issues:** [#859](https://github.com/KratosDataGod/KratosForge/issues/859)
- **Implementation package:** [pr-ready/PB-077.md](pr-ready/PB-077.md)
- **Acceptance criteria:**
    - Every mismatch listed in the package is corrected
    - zensical build --strict passes

### PB-078

**Preview tags match the docs** · P1 (score 2.45) · S · confidence High · Accepted

- **Problem:** Docs call batch_by, release records, who-can-promote, objectives and column lineage Preview, but the app has no Preview id for them, so they can't be hidden by policy.
- **Proposed capability:** A PREVIEW_FEATURES id for each, or the docs changed where the feature is not exposed in the UI.
- **Current-state evidence:** app/ui/features.js PREVIEW_FEATURES has 19 ids; docs/metadata-guide.md Preview labels; Re-checked 2026-10-25: the docs Preview table is the app's list (UX-019, ui.test.cjs); only metadata-guide.md's engine-behavior Preview labels are left; Every docs Preview heading maps to a PREVIEW_FEATURES id or a stated reason, kept by a UI test (#874) on main at b19b7456; No implementation review; checked against product data and main in acceptance batch 2 of 2026-10-29 (product-management/in-review-acceptance-batch-2.html): Accepted (Chris chose 'Accept all as recommended' on the decision card, 2026-10-30, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpKnZygxfq5AA9Hd5e1zTC9b)
- **Inventory features:** [FEAT-SHL-05](FEATURE_INVENTORY.md#feat-shl-05)
- **Dependencies:** Overlaps UX-019 one generated Preview list (UX and simplicity backlog, PB-102)
- **Owner:** Master product (unassigned)
- **Mandatory (required):** AGENTS.md requires untested Fabric integrations to keep Preview labels; enterprises rely on hiding Preview by policy.
- **Pull requests:** [#874](https://github.com/KratosDataGod/KratosForge/pull/874)
- **Story issues:** [#858](https://github.com/KratosDataGod/KratosForge/issues/858)
- **Implementation package:** [pr-ready/PB-078.md](pr-ready/PB-078.md)
- **Acceptance criteria:**
    - Every feature the docs call Preview has an id or the docs say why not
    - A UI test lists docs-Preview features against the ids

### PB-085

**Declare cell dependencies and mark stale on new table versions** · P2 (score 2.04) · S · confidence Medium · In progress

- **Problem:** Declared dependencies are read by the engine but nothing sets them, and new Delta versions don't mark cells stale.
- **Proposed capability:** UI to declare a dependency and staleness driven by Delta versions.
- **Current-state evidence:** depgraph.py depends_on; deps.js; Started on Chris's go (card tap 2026-12-03 23:45Z, 'Start the 5 P2 items only'); notebook cells go stale when a table they read gets a new version (#3726) on main at 40082b8f
- **Inventory features:** [FEAT-NB-09](FEATURE_INVENTORY.md#feat-nb-09)
- **Dependencies:** none
- **Owner:** Prove
- **Pull requests:** [#3726](https://github.com/KratosDataGod/KratosForge/pull/3726)
- **Acceptance criteria:**
    - A declared dependency is saved and shown
    - A new version of a read table marks its cells stale

### PB-086

**Ready to work checklist** · P1 (score 2.75) · S · confidence High · Accepted

- **Problem:** First-run failures (no capacity, no workspace access) appear as errors later.
- **Proposed capability:** Built by the enterprise program as FD-136 (PR #94).
- **Current-state evidence:** PR #94 merged; awaiting implementation review; No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4)
- **Inventory features:** [FEAT-ADM-04](FEATURE_INVENTORY.md#feat-adm-04)
- **Dependencies:** Overlaps UX-005 one first-run card on Home (Enterprise readiness) (UX and simplicity backlog, PB-102)
- **Owner:** Enterprise readiness (FD-136)
- **Pull requests:** [#94](https://github.com/KratosDataGod/KratosForge/pull/94)
- **Acceptance criteria:**
    - Accepted through the implementation review process

### PB-087

**Clean up downloaded preview files** · P2 (score 1.9) · S · confidence Medium · Accepted

- **Problem:** File previews download whole into the app data folder and are never removed (inference).
- **Proposed capability:** Size limit and cleanup on close.
- **Current-state evidence:** preview_service.py (code reading); Previews download to their own folder, removed once read; 200 MB cap; leftovers go at next start (#885) on main at b19b7456; No implementation review; checked against product data and main in acceptance batch 2 of 2026-10-29 (product-management/in-review-acceptance-batch-2.html): Accepted with Documented Limitations (Chris chose 'Accept all as recommended' on the decision card, 2026-10-30, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpKnZygxfq5AA9Hd5e1zTC9b); limitations: A file over 200 MB isn't previewed at all, rather than previewing its head.
- **Inventory features:** [FEAT-FAB-04](FEATURE_INVENTORY.md#feat-fab-04)
- **Dependencies:** none
- **Owner:** Master product (unassigned)
- **Pull requests:** [#885](https://github.com/KratosDataGod/KratosForge/pull/885)
- **Story issues:** [#877](https://github.com/KratosDataGod/KratosForge/issues/877)
- **Acceptance criteria:**
    - Preview files are removed when the panel closes or on next start
    - Files over a limit preview their head only

### PB-100

**Fuller What's new dialog** · P3 (score 1.65) · S · confidence Medium · Accepted

- **Problem:** The What's new dialog shows only the current build, so people who skip updates miss what changed.
- **Proposed capability:** Owned and specified by the Fuller What's new dialog thread: list the last 30 days of builds, show the 10 newest, and link to the repository. Not restated here.
- **Current-state evidence:** app/ui/settings.js showWhatsNew (What's new menu item and Settings link); PR #132 merged 2026-10-17; awaiting implementation review; No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4)
- **Inventory features:** [FEAT-SHL-09](FEATURE_INVENTORY.md#feat-shl-09)
- **Dependencies:** none
- **Owner:** Fuller What's new dialog
- **Pull requests:** [#132](https://github.com/KratosDataGod/KratosForge/pull/132)
- **Acceptance criteria:**
    - As defined by its owning thread

### PB-102

**UX and simplicity program** · P1 (score 2.66) · XL · confidence Medium · In progress

- **Problem:** Features built by separate programs don't yet share navigation, errors, first-run, help or confirmation patterns, and some screens ask for typed ids or claim all is well when they couldn't check.
- **Proposed capability:** Owned and specified by the UX and simplicity oversight thread (UX-001..021, specs in docs/ux/backlog.md, PR #166); not restated here. UX-021 (PR-UX-13, P1) adds Preview tags to untested Fabric writes and absorbs QA-020; UX-018 absorbs QA-019. Items it routes to other programs are built by those owners.
- **Current-state evidence:** UX audit by the oversight thread, 2026-10-18 (PR #166); Living Experience, all Preview: the Home hero and progression panel (#2213, #2222), the Forge Activity view on Runs (#2215, #2226), spot illustrations for empty states (#2216), motion modes Professional to Legendary (#2211), and celebrations that are on by default and hold off while you type (#2201, #2225) on main at e5e6bec4; Header art only on Academy and Profile, with a rotating pool (#2246); Monitor run progress is a plain panel (#2411) on main at 47416473; Skins choose their look from fixed choices: typefaces, corners, icon weight, header, rail, tabs and cells (#2202, #2203, #2600, #2602, Preview) on main at af7d786b; Each skin card's picture shows that skin's real look, finishing the five-part skin look series (#2603, Preview) on main at 2dc0bc43; Home's banner art and progress panel are back (#2684) on main at a13d0a0f; The Monitor run banner is back in the Forge Activity view (#2809) on main at 80cebf61; Header art is back on every tab (#2936) on main at 7be2906d; Home has one status strip, no Start something row, and Getting started folds once you have a notebook (#3420) on main at 26c78c04
- **Inventory features:** [FEAT-SHL-04](FEATURE_INVENTORY.md#feat-shl-04), [FEAT-SHL-06](FEATURE_INVENTORY.md#feat-shl-06)
- **Dependencies:** Theme (Chris's unit testing, 2026-10-18, items 9, 12, 13, 17, 18, 20): best-practice actions and in-app guidance on every page (item 18 routed to this thread)
- **Owner:** UX and simplicity oversight (UX-001..021, PR-UX-13)
- **Merged duplicates:** Overlaps PB-063, PB-072, PB-077, PB-078, PB-086 and PB-099 (noted on each item)
- **Pull requests:** [#684](https://github.com/KratosDataGod/KratosForge/pull/684), [#699](https://github.com/KratosDataGod/KratosForge/pull/699), [#702](https://github.com/KratosDataGod/KratosForge/pull/702), [#703](https://github.com/KratosDataGod/KratosForge/pull/703), [#704](https://github.com/KratosDataGod/KratosForge/pull/704), [#705](https://github.com/KratosDataGod/KratosForge/pull/705), [#719](https://github.com/KratosDataGod/KratosForge/pull/719), [#747](https://github.com/KratosDataGod/KratosForge/pull/747), [#769](https://github.com/KratosDataGod/KratosForge/pull/769), [#801](https://github.com/KratosDataGod/KratosForge/pull/801), [#802](https://github.com/KratosDataGod/KratosForge/pull/802), [#803](https://github.com/KratosDataGod/KratosForge/pull/803), [#804](https://github.com/KratosDataGod/KratosForge/pull/804), [#805](https://github.com/KratosDataGod/KratosForge/pull/805), [#806](https://github.com/KratosDataGod/KratosForge/pull/806), [#814](https://github.com/KratosDataGod/KratosForge/pull/814), [#825](https://github.com/KratosDataGod/KratosForge/pull/825), [#826](https://github.com/KratosDataGod/KratosForge/pull/826), [#827](https://github.com/KratosDataGod/KratosForge/pull/827), [#831](https://github.com/KratosDataGod/KratosForge/pull/831), [#842](https://github.com/KratosDataGod/KratosForge/pull/842), [#843](https://github.com/KratosDataGod/KratosForge/pull/843), [#865](https://github.com/KratosDataGod/KratosForge/pull/865), [#932](https://github.com/KratosDataGod/KratosForge/pull/932), [#943](https://github.com/KratosDataGod/KratosForge/pull/943), [#974](https://github.com/KratosDataGod/KratosForge/pull/974), [#987](https://github.com/KratosDataGod/KratosForge/pull/987), [#988](https://github.com/KratosDataGod/KratosForge/pull/988), [#990](https://github.com/KratosDataGod/KratosForge/pull/990), [#991](https://github.com/KratosDataGod/KratosForge/pull/991), [#998](https://github.com/KratosDataGod/KratosForge/pull/998), [#1088](https://github.com/KratosDataGod/KratosForge/pull/1088), [#1131](https://github.com/KratosDataGod/KratosForge/pull/1131), [#2056](https://github.com/KratosDataGod/KratosForge/pull/2056), [#2201](https://github.com/KratosDataGod/KratosForge/pull/2201), [#2202](https://github.com/KratosDataGod/KratosForge/pull/2202), [#2203](https://github.com/KratosDataGod/KratosForge/pull/2203), [#2211](https://github.com/KratosDataGod/KratosForge/pull/2211), [#2213](https://github.com/KratosDataGod/KratosForge/pull/2213), [#2215](https://github.com/KratosDataGod/KratosForge/pull/2215), [#2216](https://github.com/KratosDataGod/KratosForge/pull/2216), [#2218](https://github.com/KratosDataGod/KratosForge/pull/2218), [#2222](https://github.com/KratosDataGod/KratosForge/pull/2222), [#2225](https://github.com/KratosDataGod/KratosForge/pull/2225), [#2226](https://github.com/KratosDataGod/KratosForge/pull/2226), [#2246](https://github.com/KratosDataGod/KratosForge/pull/2246), [#2290](https://github.com/KratosDataGod/KratosForge/pull/2290), [#2410](https://github.com/KratosDataGod/KratosForge/pull/2410), [#2411](https://github.com/KratosDataGod/KratosForge/pull/2411), [#2503](https://github.com/KratosDataGod/KratosForge/pull/2503), [#2600](https://github.com/KratosDataGod/KratosForge/pull/2600), [#2602](https://github.com/KratosDataGod/KratosForge/pull/2602), [#2603](https://github.com/KratosDataGod/KratosForge/pull/2603), [#2684](https://github.com/KratosDataGod/KratosForge/pull/2684), [#2809](https://github.com/KratosDataGod/KratosForge/pull/2809), [#2936](https://github.com/KratosDataGod/KratosForge/pull/2936), [#3420](https://github.com/KratosDataGod/KratosForge/pull/3420)
- **Story issues:** [#928](https://github.com/KratosDataGod/KratosForge/issues/928), [#929](https://github.com/KratosDataGod/KratosForge/issues/929), [#948](https://github.com/KratosDataGod/KratosForge/issues/948), [#955](https://github.com/KratosDataGod/KratosForge/issues/955), [#956](https://github.com/KratosDataGod/KratosForge/issues/956), [#961](https://github.com/KratosDataGod/KratosForge/issues/961), [#971](https://github.com/KratosDataGod/KratosForge/issues/971)
- **Acceptance criteria:**
    - As defined in UX-001..021 by its owning thread
    - Routed items follow the owner named in docs/ux/backlog.md

### PB-113

**Action-first experience program** · P2 (score 2.48) · L · confidence Medium · In progress

- **Problem:** Pages open on information and settings, so people hunt for the next thing to do.
- **Proposed capability:** Owned and specified by the action-first thread (AF-1..AF-5); not restated here. AF-1 adds a shared action framework, the action-first standard and a baseline.
- **Current-state evidence:** AF-1 merged as #722
- **Inventory features:** [FEAT-SHL-04](FEATURE_INVENTORY.md#feat-shl-04)
- **Dependencies:** [PB-102](#pb-102)
- **Owner:** Action-first experience (AF-1..AF-5)
- **Pull requests:** [#722](https://github.com/KratosDataGod/KratosForge/pull/722), [#760](https://github.com/KratosDataGod/KratosForge/pull/760), [#776](https://github.com/KratosDataGod/KratosForge/pull/776), [#865](https://github.com/KratosDataGod/KratosForge/pull/865), [#1147](https://github.com/KratosDataGod/KratosForge/pull/1147)
- **Acceptance criteria:**
    - As defined in AF-1..AF-5 by its owning thread

### PB-119

**Learn v1: lessons, labs and finding actions** · P2 (score 2.34) · L · confidence Medium · Accepted

- **Problem:** People new to Fabric, Databricks or the app have no guided way to learn them inside KratosForge.
- **Proposed capability:** A Learn page (Preview) with paths, lessons and labs that run on this PC with generated data, Explain, Show example, Lesson and Dismiss beside findings, the Microsoft Fabric path, and Learn evidence in Profile.
- **Current-state evidence:** LX-01 to LX-08 merged (#1063 to #1140): docs/learn.md, learn_service.py, learn.test.cjs and test_learn_*.py on main at 02118fa4; LX-09 finding actions (#1160), the one-time guidance question (#1158) and the Microsoft Fabric path (#1159) merged on main at 0c96c9ce; Split on 2026-11-01: Guided Development (GD-01 to GD-10) moved to PB-122 and Learn phase 2 (LX-11 to LX-16) to PB-123; the Learn thread checked the criteria. 146 Learn engine tests pass (test_learn_* and test_profile_learn); Lab time and memory limits now have tests (#1552) on main at 32cbd98f; Implementation review docs/product/reviews/PB-119-learn-v1.md (2026-11-02): all five criteria met; recommend Accept; Implementation review docs/product/reviews/PB-119-learn-v1.md: Accepted (Chris chose 'Accept both as recommended' on the decision card, 2026-11-02, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpM5rfV2KseWoz8TKdhyNGeZ)
- **Inventory features:** [FEAT-DEV-04](FEATURE_INVENTORY.md#feat-dev-04), [FEAT-GOV-09](FEATURE_INVENTORY.md#feat-gov-09)
- **Dependencies:** none
- **Owner:** Learning experience (LX) (LX-01..09)
- **Pull requests:** [#1063](https://github.com/KratosDataGod/KratosForge/pull/1063), [#1076](https://github.com/KratosDataGod/KratosForge/pull/1076), [#1083](https://github.com/KratosDataGod/KratosForge/pull/1083), [#1137](https://github.com/KratosDataGod/KratosForge/pull/1137), [#1138](https://github.com/KratosDataGod/KratosForge/pull/1138), [#1139](https://github.com/KratosDataGod/KratosForge/pull/1139), [#1140](https://github.com/KratosDataGod/KratosForge/pull/1140), [#1158](https://github.com/KratosDataGod/KratosForge/pull/1158), [#1159](https://github.com/KratosDataGod/KratosForge/pull/1159), [#1160](https://github.com/KratosDataGod/KratosForge/pull/1160), [#1552](https://github.com/KratosDataGod/KratosForge/pull/1552)
- **Acceptance criteria:**
    - The Learn page (Preview) lists paths, lessons and labs, and every rule id a lesson names resolves in the catalog (test_learn_content)
    - A lab runs on this PC with generated data, with no file or network access, and a run or check stops at 30 seconds with memory held at 1 GB (test_learn_labs, including test_a_run_and_a_check_are_stopped_at_the_time_limit and test_the_limits_are_30_seconds_and_1gb_and_an_answer_cant_raise_the_memory)
    - Beside notebook and SQL findings: Explain, Show example, Lesson; Dismiss (this line, or the rule everywhere), except for a rule a policy names (finding-actions.test.cjs)
    - Learn evidence shows in Profile and comes only from things the person did (test_profile_learn)
    - docs/learn.md and docs/learn/writing-lessons.md match the code

### PB-122

**Guided Development: levels, Try the fix and Compare** · P2 (score 2.34) · L · confidence Medium · In progress

- **Problem:** Findings tell people what is wrong but not why it matters or how to check a fix, and experienced people want less guidance than new ones.
- **Proposed capability:** Guidance levels Expert, Professional (default) and Guided, Try the fix and Compare beside SQL findings, rule guides, Query profile notes, decision patterns, level by subject, and "fixed and checked" evidence in Profile.
- **Current-state evidence:** Split from PB-119 on 2026-11-01. 8 of 10 rows merged: GD-01 levels (#1161), GD-02 Try the fix and Compare (#1162), GD-03 guide fields (#1175), GD-04 Query profile notes (#1182), GD-05 decision patterns (#1184), GD-06 fixed-and-checked evidence (#1186), GD-08 level by subject (#1216); GD-10 first lessons only (#1233), Enterprise Architecture has no lesson yet. All on main at 761a7949; Not built: GD-07 (model rules and gotchas Explain) and GD-09 (team guidance packages); GD-09: a governance policy sets a team's default guidance level (#1713, Preview) on main at 5f8144f7; GD-07 still to build; Best practices for SQL and notebooks (#2435, #2438) on main at af7d786b; Explain beside model findings in Check now, and team notes in Explain (#2461, GD-07, GD-09) on main at 7be2906d
- **Inventory features:** [FEAT-DEV-04](FEATURE_INVENTORY.md#feat-dev-04)
- **Dependencies:** none
- **Owner:** Guided development (GD) (GD-01..10)
- **Pull requests:** [#1161](https://github.com/KratosDataGod/KratosForge/pull/1161), [#1162](https://github.com/KratosDataGod/KratosForge/pull/1162), [#1175](https://github.com/KratosDataGod/KratosForge/pull/1175), [#1182](https://github.com/KratosDataGod/KratosForge/pull/1182), [#1184](https://github.com/KratosDataGod/KratosForge/pull/1184), [#1186](https://github.com/KratosDataGod/KratosForge/pull/1186), [#1216](https://github.com/KratosDataGod/KratosForge/pull/1216), [#1233](https://github.com/KratosDataGod/KratosForge/pull/1233), [#1713](https://github.com/KratosDataGod/KratosForge/pull/1713), [#2435](https://github.com/KratosDataGod/KratosForge/pull/2435), [#2437](https://github.com/KratosDataGod/KratosForge/pull/2437), [#2438](https://github.com/KratosDataGod/KratosForge/pull/2438), [#2441](https://github.com/KratosDataGod/KratosForge/pull/2441), [#2461](https://github.com/KratosDataGod/KratosForge/pull/2461)
- **Acceptance criteria:**
    - The levels Expert, Professional (default) and Guided are preferences only, and policy always wins
    - Compare runs only on warehouse and SQL endpoint tabs and asks for confirmation every time; on a lakehouse tab, Try the fix previews and applies without Compare
    - Profile records "fixed and checked" only after a matching Compare
    - GD-07 and GD-09 are built or split out, and GD-10 has a lesson for every path it names
    - No built-in AI, no invented problems, and every number is labelled as measured or estimated

### PB-123

**Learn phase 2: rule batches, Profile v2 and comparison lessons** · P2 (score 2.34) · L · confidence Medium · In progress

- **Problem:** Learn v1 covers the first rule catalog and paths only.
- **Proposed capability:** New rule batches, Profile v2 and the professional report (LX-11 to LX-16); the platform comparison lessons moved to PB-126.
- **Current-state evidence:** Split from PB-119 on 2026-11-01; nothing built. Each slice needs Chris's go before it is built; 2026-11-02: the platform comparison lessons (Databricks and Snowflake porting) moved to PB-126 (LM-26 to LM-29, LAB-08, LAB-09); rule batches and Profile v2 stay here; Profile v2 started: Impact tab, goals with a development roadmap and the report as PDF (#1722) on main at 9b7848eb
- **Inventory features:** [FEAT-DEV-04](FEATURE_INVENTORY.md#feat-dev-04)
- **Dependencies:** none
- **Owner:** Learning experience (LX) (LX-11..16)
- **Pull requests:** [#1722](https://github.com/KratosDataGod/KratosForge/pull/1722), [#2247](https://github.com/KratosDataGod/KratosForge/pull/2247), [#2612](https://github.com/KratosDataGod/KratosForge/pull/2612)
- **Acceptance criteria:**
    - As the LX proposal sets them for each slice; each slice needs Chris's go before it is built

### PB-125

**Learn ranks and profile pictures** · P2 (score 2.34) · M · confidence Medium · Accepted

- **Problem:** Learn records what a person has done, but there is no earned rank to show progress, and Profile has no picture.
- **Proposed capability:** Earned ranks on the Profile page, themed on the Kratos Forge, wolves and Greek myth (no rank is "Data God"), each with a prompt people can use to generate a profile picture, and a profile picture people upload themselves.
- **Current-state evidence:** Chris asked for a full curriculum, ranks, picture prompts and profile pictures on 2026-11-02 15:28Z (project message cmsg_018T4o2pQdpbLBNhHpgVNNGpHu3o5eNMTWVc6SYVukbYHV, and cmsg_018T4o2pQdpbLBNhHpgVNNGp1k35SemD6R8jw5XvsfWGDS for pictures). Design doc by the Learn curriculum thread: https://claude.ai/artifact/Y2v967W2BQnbbF4Hsvbesp; Nothing built. Builds as draft PRs once Chris approves the rank ladder; Thirteen ranks in three tiers (the Forge, the Pack, the Myth) earned from verified work on this PC, a Copy picture prompt per rank, and a profile picture kept as a 256 px PNG of at most 512 KB (#1657) on main at 9367abf7; Implementation review docs/product/reviews/PB-125-1657.md (2026-11-02): criteria met; recommend Accept; Implementation review docs/product/reviews/PB-125-1657.md: Accepted (Chris chose 'Accept all four as recommended' on the decision card, 2026-11-03, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpUAPuMuwCvujJpe76xnHm5f); Profile > Ranks shows tiers, rank shields, the next rank and the next step (#2245) on main at e034465c; Ranks page passes main's accessibility audit (#3505) on main at ba0bcac7; The hero's contrast verdict narrowed (#3507) on main at ef315da8
- **Inventory features:** [FEAT-DEV-04](FEATURE_INVENTORY.md#feat-dev-04)
- **Dependencies:** none
- **Owner:** Learning experience (LX) (Learn curriculum design 2026-11-02)
- **Pull requests:** [#1657](https://github.com/KratosDataGod/KratosForge/pull/1657), [#2245](https://github.com/KratosDataGod/KratosForge/pull/2245), [#3505](https://github.com/KratosDataGod/KratosForge/pull/3505), [#3507](https://github.com/KratosDataGod/KratosForge/pull/3507)
- **Acceptance criteria:**
    - A rank is earned only from the person's own verified evidence on this PC (Learn passes, clean Validate runs and checked fixes), never set by hand; Proof Forged is never required
    - Ranks follow the Developer progression switch (Settings > Developer progression)
    - Every rank name and picture prompt follows the approved ladder; no rank name contains god, deity or divine, and a test enforces it
    - A person can add, change and remove their own profile picture; it stays on this PC and is checked for type and size
    - The picture prompts are text only: the app generates no images and calls no AI service

### PB-126

**Learn curriculum content batches by path** · P2 (score 2.34) · L · confidence Medium · Accepted

- **Problem:** Learn v1 has the first lessons and labs only, so no path is a full curriculum.
- **Proposed capability:** A full curriculum by path: lessons LM-13 to LM-35 and labs LAB-05 to LAB-12, landed in six content PRs, each lesson tied to catalog rules and each lab run on this PC with generated data.
- **Current-state evidence:** From the Learn curriculum design of 2026-11-02 (https://claude.ai/artifact/Y2v967W2BQnbbF4Hsvbesp), after Chris's ask the same day (cmsg_018T4o2pQdpbLBNhHpgVNNGpHu3o5eNMTWVc6SYVukbYHV). Takes over PB-123's platform comparison lessons (Databricks and Snowflake porting, LM-26 to LM-29, LAB-08, LAB-09); Nothing built. Each batch needs Chris's go before it is built; All six batches merged: Data Fundamentals and SQL (#1658), Python and Data Engineering (#1659), Microsoft Fabric (#1660), Databricks and Snowflake porting (#1677), Enterprise Architecture (#1684) and The Forge Trial capstone lab LAB-12 (#1687) on main at 9367abf7; Implementation review docs/product/reviews/PB-126-curriculum.md (2026-11-02): criteria met; recommend Accept; Implementation review docs/product/reviews/PB-126-curriculum.md: Accepted (Chris chose 'Accept all four as recommended' on the decision card, 2026-11-03, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpUAPuMuwCvujJpe76xnHm5f)
- **Inventory features:** [FEAT-DEV-04](FEATURE_INVENTORY.md#feat-dev-04)
- **Dependencies:** none
- **Owner:** Learning experience (LX) (LM-13..35, LAB-05..12)
- **Pull requests:** [#1658](https://github.com/KratosDataGod/KratosForge/pull/1658), [#1659](https://github.com/KratosDataGod/KratosForge/pull/1659), [#1660](https://github.com/KratosDataGod/KratosForge/pull/1660), [#1677](https://github.com/KratosDataGod/KratosForge/pull/1677), [#1684](https://github.com/KratosDataGod/KratosForge/pull/1684), [#1687](https://github.com/KratosDataGod/KratosForge/pull/1687)
- **Acceptance criteria:**
    - Every lesson names rule ids that resolve in the catalog (test_learn_content)
    - Every lab runs on this PC with generated data inside the lab limits (test_learn_labs)
    - docs/learn.md lists the paths and lessons as shipped

### PB-128

**KratosForge Academy: DP-700 certification preparation** · P3 (score 1.48) · L · confidence Medium · Accepted

- **Problem:** Learn teaches concepts, but people preparing for DP-700 or the Databricks Data Engineer Associate exam can't practise each exam objective, get graded on what they build, or see how ready they are.
- **Proposed capability:** An Academy over Learn: objective registries per certification, exercises graded on the tables and files a learner writes on this PC, practice exams on one exam engine, and readiness by objective (docs/academy/).
- **Current-state evidence:** Go: Chris's KratosForge Academy DP-700 directive of 2026-11-03 15:10 UTC (Academy lead thread cmsg_018T4o2pQdpbLBNhHpgVNNGpXsbptXi2rUXcTS8d6cQKT7); his taps approved the Assessment Center mockup (about 16:26Z) and the built screen (21:17Z); Plans for DP-700 (#1771) and the Databricks path (#1783); DP-700 registry (#1776), validators that read learner output as untrusted input (#1777), exercise format (#1778), readiness by objective (#1779), exam engine and question bank (#1781), learner workspace (#1782), platform-aware registry and Databricks pack (#1784), Academy replaces Learn in the rail (#1785, Preview), Python exercises in their own limited process (#1793, #1795), Assessments page (#1791, Preview), Databricks SQL exercises and questions (#1788, #1796, #1801), checks on the write-ahead log and answer size (#1794) on main at 9b7848eb; Gaps: objectives that need Fabric itself have gap records (docs/academy/fabric-gaps.md); nothing here runs on a tenant; Scores set by the Academy exam engine owner on 2026-11-03: developer value 3 (engineers preparing for DP-700 or the Databricks Associate), CU reduction 2 (practice and grading run on this PC; FABRIC VERIFIED checks still need Fabric), enterprise value 3 (per-objective readiness evidence, not a rollout condition), differentiation 4 (exercise-first local practice with LOCAL VERIFIED, SIMULATED, FABRIC VERIFIED and KNOWLEDGE ONLY labels, two vendors on one engine), strategic alignment 3 (adjacent to the build-locally, deploy-to-Fabric loop), complexity 4 (registry, sandboxed grading, exam engine, 369 questions to maintain), risk 3 (content accuracy and vendor drift, running learner code, 'not the vendor's exam or score' wording); PySpark exercises graded on the Delta tables they leave (#1786) and a first Databricks PySpark batch (#1790), pipeline and runMultiple exercises (#1804), Python exercises run and checked from the Academy page (#1806), learner process follow-ups (#1797), an opt-in AppContainer for exercise scripts on Windows whose guards fail closed (#1807, #1809), and the docs list a way to remove its grants before it is on by default (#1808) on main at 1ca71e38; Priority: the owner's scores give P3. Chris's directive of 2026-11-03 15:10 UTC is the go to build Academy and sets no priority, so the score stands; Chris can raise it.; AppContainer hardening: no AppContainer let into the engine package, with a test (#1812, #1815), sandbox status shows whether it is on and how many paths hold its grant (#1814), Delta exercises run the v1 way where it is on (#1817) on main at 03d2b53a; AppContainer: nothing removed mid-run with a Windows test of grants before and after (#1823), a starting exercise counted with its grant (#1824), the DPAPI rule enforced and package ACLs read as SIDs (#1825) on main at 7c7ed9e2; Exercise scripts run in the AppContainer by default on Windows (#1827); DP-700 exercises on DuckDB, pipelines, Delta and broken environments (#1840, #1844, #1848, #1850, #1877) and checks that nothing else changed (#1843) on main at a7631920; Question and settings-model exercise adapters (#1915, #1916), a quiz pass after changing a checked answer isn't independent (#1918), more DP-700 exercises and broken environments (#1910, #1917, #1926) on main at de881016; Git, database project, access control and choose-the-tool exercises with git_lab and sqlproj_lab grading (#1951, #1957, #1968, #1973), git commands in a Job Object with limits (#2010), PySpark lab notebookutils, Structured Streaming and DeltaTable merge (#1955), built exercises pinned one file per id (#2039) on main at c750da45; DP-700 exercises E01-E05, E09, E14, E16, E18, E20, E26, E29-E31, E34, E41, E42, E46, E07 and E55 merged (#1981, #1984, #1985, #1988, #2047, #2059, #2153); the exercise runtime grant runs in process and only where missing (#2159) on main at 56e3826b; Question bank re-checked against Learn and grown to 498 (#2219); retakes draw unseen questions first (#2200); distractors as specific as the answer (#2229); exercises E45, E47, E52 and E60 (#2173, #2238) on main at e5e6bec4; DP-700 capstones C1 (retail lakehouse to a Gold star), C2 (real-time telemetry) and C3 (governed warehouse release) (#2257, #2265, #2269) on main at 2bf8ea1b; Implementation review docs/product/reviews/PB-128-academy.md recommends accepting the DP-700 track with documented limitations: 48 of 49 objectives have built exercises and 3.2.5 has gap G-02. The Databricks track meets criterion 1 for 26 of 33 objectives, so it would move to an item of its own. 779 Academy tests pass; Implementation review docs/product/reviews/PB-128-academy.md: Accepted with Documented Limitations for the DP-700 track (Chris chose 'Accept DP-700, split Databricks' on the decision card, 2026-11-09 11:53 UTC, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpWJvTSwjZgg8u8nKCFkg9vR); limitations: objective 3.2.5 (eventstream errors) has gap G-02 until E54 can be written; objectives that need Fabric complete only with Fabric runs. The Databricks Data Engineer Associate track moves to PB-135; Exercise E68, a notebook MERGE with two source rows for one key (#3024) on main at ad1ac4cf; Exercises E65, E66 (#3019) and E67 (#3053); 26 planted wrong answers closed 7 grading holes (#3052) on main at 1719d5db; Exercises E69 to E72 (#3180) and hands-on practice for five knowledge-only objectives, E73 to E76 (#3183) on main at 0fdeb4d7; Practice exams with matching, hot area, yes/no and code completion questions and partial credit (#3239); five case studies with 28 questions (#3237); second exercises for eight objectives, E77 to E84 (#3256) on main at a73ebb71; How this works for an open exercise, behind the title bar's info button (#3302) on main at 84a36dd6; The PySpark learner process ends cleanly on Windows (#3335) on main at 9ea9dfde; Second exercises for settings, pipelines and monitoring, E85 to E92 (#3360); a diagnostic from Home with one screen for a domain or all (#3355) on main at f679a9ca; The Readiness dashboard with an exported report (#3404, ACD-015) on main at 26c78c04; Second exercises for streaming, KQL and troubleshooting, E93 to E100 (#3436); learner DuckDB keeps extensions outside the exercise folder (#3428) on main at c8511f1b; Academy program plan: current state, certification catalog, capability matrix, architecture and backlog (#3613, WR-750, docs only) on main at aa25ca38; Academy spaced review engine (#3617, WR-752); DP-600, PL-300 and DP-900 as planned packs hidden from learners (#3614, WR-751); finished exams count toward Readiness and a signed-in learner keeps their profile offline (#3612) on main at afdd92f3; DP-700 batch 1 published: fifteen SQL exercises that run on this PC (#3671); multi-industry dataset generator (#3667, WR-754) on main at d126dc08; Academy study planner (#3666, WR-753); learner data readers open only files in the exercise folder (#3625) on main at 5d5a87c0
- **Inventory features:** [FEAT-DEV-04](FEATURE_INVENTORY.md#feat-dev-04)
- **Dependencies:** none
- **Owner:** Academy (ACD-001..020)
- **Pull requests:** [#1771](https://github.com/KratosDataGod/KratosForge/pull/1771), [#1776](https://github.com/KratosDataGod/KratosForge/pull/1776), [#1777](https://github.com/KratosDataGod/KratosForge/pull/1777), [#1778](https://github.com/KratosDataGod/KratosForge/pull/1778), [#1779](https://github.com/KratosDataGod/KratosForge/pull/1779), [#1781](https://github.com/KratosDataGod/KratosForge/pull/1781), [#1782](https://github.com/KratosDataGod/KratosForge/pull/1782), [#1783](https://github.com/KratosDataGod/KratosForge/pull/1783), [#1784](https://github.com/KratosDataGod/KratosForge/pull/1784), [#1785](https://github.com/KratosDataGod/KratosForge/pull/1785), [#1786](https://github.com/KratosDataGod/KratosForge/pull/1786), [#1788](https://github.com/KratosDataGod/KratosForge/pull/1788), [#1790](https://github.com/KratosDataGod/KratosForge/pull/1790), [#1791](https://github.com/KratosDataGod/KratosForge/pull/1791), [#1793](https://github.com/KratosDataGod/KratosForge/pull/1793), [#1794](https://github.com/KratosDataGod/KratosForge/pull/1794), [#1795](https://github.com/KratosDataGod/KratosForge/pull/1795), [#1796](https://github.com/KratosDataGod/KratosForge/pull/1796), [#1797](https://github.com/KratosDataGod/KratosForge/pull/1797), [#1801](https://github.com/KratosDataGod/KratosForge/pull/1801), [#1804](https://github.com/KratosDataGod/KratosForge/pull/1804), [#1806](https://github.com/KratosDataGod/KratosForge/pull/1806), [#1807](https://github.com/KratosDataGod/KratosForge/pull/1807), [#1808](https://github.com/KratosDataGod/KratosForge/pull/1808), [#1809](https://github.com/KratosDataGod/KratosForge/pull/1809), [#1812](https://github.com/KratosDataGod/KratosForge/pull/1812), [#1814](https://github.com/KratosDataGod/KratosForge/pull/1814), [#1815](https://github.com/KratosDataGod/KratosForge/pull/1815), [#1817](https://github.com/KratosDataGod/KratosForge/pull/1817), [#1820](https://github.com/KratosDataGod/KratosForge/pull/1820), [#1821](https://github.com/KratosDataGod/KratosForge/pull/1821), [#1823](https://github.com/KratosDataGod/KratosForge/pull/1823), [#1824](https://github.com/KratosDataGod/KratosForge/pull/1824), [#1825](https://github.com/KratosDataGod/KratosForge/pull/1825), [#1827](https://github.com/KratosDataGod/KratosForge/pull/1827), [#1840](https://github.com/KratosDataGod/KratosForge/pull/1840), [#1843](https://github.com/KratosDataGod/KratosForge/pull/1843), [#1844](https://github.com/KratosDataGod/KratosForge/pull/1844), [#1848](https://github.com/KratosDataGod/KratosForge/pull/1848), [#1850](https://github.com/KratosDataGod/KratosForge/pull/1850), [#1877](https://github.com/KratosDataGod/KratosForge/pull/1877), [#1910](https://github.com/KratosDataGod/KratosForge/pull/1910), [#1915](https://github.com/KratosDataGod/KratosForge/pull/1915), [#1916](https://github.com/KratosDataGod/KratosForge/pull/1916), [#1917](https://github.com/KratosDataGod/KratosForge/pull/1917), [#1918](https://github.com/KratosDataGod/KratosForge/pull/1918), [#1926](https://github.com/KratosDataGod/KratosForge/pull/1926), [#1951](https://github.com/KratosDataGod/KratosForge/pull/1951), [#1955](https://github.com/KratosDataGod/KratosForge/pull/1955), [#1957](https://github.com/KratosDataGod/KratosForge/pull/1957), [#1968](https://github.com/KratosDataGod/KratosForge/pull/1968), [#1973](https://github.com/KratosDataGod/KratosForge/pull/1973), [#1981](https://github.com/KratosDataGod/KratosForge/pull/1981), [#1984](https://github.com/KratosDataGod/KratosForge/pull/1984), [#1985](https://github.com/KratosDataGod/KratosForge/pull/1985), [#1988](https://github.com/KratosDataGod/KratosForge/pull/1988), [#1989](https://github.com/KratosDataGod/KratosForge/pull/1989), [#2010](https://github.com/KratosDataGod/KratosForge/pull/2010), [#2039](https://github.com/KratosDataGod/KratosForge/pull/2039), [#2047](https://github.com/KratosDataGod/KratosForge/pull/2047), [#2059](https://github.com/KratosDataGod/KratosForge/pull/2059), [#2152](https://github.com/KratosDataGod/KratosForge/pull/2152), [#2153](https://github.com/KratosDataGod/KratosForge/pull/2153), [#2159](https://github.com/KratosDataGod/KratosForge/pull/2159), [#2170](https://github.com/KratosDataGod/KratosForge/pull/2170), [#2173](https://github.com/KratosDataGod/KratosForge/pull/2173), [#2200](https://github.com/KratosDataGod/KratosForge/pull/2200), [#2219](https://github.com/KratosDataGod/KratosForge/pull/2219), [#2229](https://github.com/KratosDataGod/KratosForge/pull/2229), [#2238](https://github.com/KratosDataGod/KratosForge/pull/2238), [#2244](https://github.com/KratosDataGod/KratosForge/pull/2244), [#2257](https://github.com/KratosDataGod/KratosForge/pull/2257), [#2265](https://github.com/KratosDataGod/KratosForge/pull/2265), [#2269](https://github.com/KratosDataGod/KratosForge/pull/2269), [#3019](https://github.com/KratosDataGod/KratosForge/pull/3019), [#3024](https://github.com/KratosDataGod/KratosForge/pull/3024), [#3052](https://github.com/KratosDataGod/KratosForge/pull/3052), [#3053](https://github.com/KratosDataGod/KratosForge/pull/3053), [#3180](https://github.com/KratosDataGod/KratosForge/pull/3180), [#3183](https://github.com/KratosDataGod/KratosForge/pull/3183), [#3237](https://github.com/KratosDataGod/KratosForge/pull/3237), [#3239](https://github.com/KratosDataGod/KratosForge/pull/3239), [#3256](https://github.com/KratosDataGod/KratosForge/pull/3256), [#3302](https://github.com/KratosDataGod/KratosForge/pull/3302), [#3335](https://github.com/KratosDataGod/KratosForge/pull/3335), [#3355](https://github.com/KratosDataGod/KratosForge/pull/3355), [#3360](https://github.com/KratosDataGod/KratosForge/pull/3360), [#3404](https://github.com/KratosDataGod/KratosForge/pull/3404), [#3428](https://github.com/KratosDataGod/KratosForge/pull/3428), [#3436](https://github.com/KratosDataGod/KratosForge/pull/3436), [#3612](https://github.com/KratosDataGod/KratosForge/pull/3612), [#3613](https://github.com/KratosDataGod/KratosForge/pull/3613), [#3614](https://github.com/KratosDataGod/KratosForge/pull/3614), [#3617](https://github.com/KratosDataGod/KratosForge/pull/3617), [#3625](https://github.com/KratosDataGod/KratosForge/pull/3625), [#3666](https://github.com/KratosDataGod/KratosForge/pull/3666), [#3667](https://github.com/KratosDataGod/KratosForge/pull/3667), [#3671](https://github.com/KratosDataGod/KratosForge/pull/3671)
- **Acceptance criteria:**
    - Every objective in a certification's registry has exercises or a recorded gap
    - An exercise is graded on what the learner made, read as untrusted input, in a limited process
    - Practice exams, diagnostics and drills run on one exam engine with original questions
    - Nothing in Academy writes to Fabric or spends capacity

### PB-134

**Developer classes and mastery** · P3 (score 1.1) · L · confidence Medium · In progress

- **Problem:** The profile turns verified evidence into XP, a level, ranks and achievements, but it doesn't say which data engineering skills someone has shown, to what depth, or what to learn next. So it can't back a competency conversation with a manager.
- **Proposed capability:** Developer classes (for example Lakehouse Warden, an enterprise data engineer) with specializations as talent trees. Each talent has a mastery level from Initiate to Grandmaster, worked out from the evidence the app already verifies. There's an interactive, accessible talent tree in a Profile tab, and a professional competency report. Character level stays separate from mastery, and nothing claims to be a certification.
- **Current-state evidence:** Go: Chris's Developer Class and Mastery System brief, typed 2026-11-07 14:17 UTC (thread cmsg_018T4o2pQdpbLBNhHpgVNNGpAQRcfqrWxrjQm7BZbDcnct). The plan, mockup and 27-story backlog (CM-01..27) are in that thread. New screens wait for his reaction to the mockup; First PR: draft #2206 (CM-02, CM-03) adds an engine-only class catalog with talent graph checks and evidence-based mastery levels, plus Lakehouse Warden as the first class (3 specializations x 10 talents). It has no UI and stores no data; Scores set by the owner (Build developer class and mastery system) on 2026-11-09: developer value 3 (shows each engineer which data engineering skills their own verified work proves and what to learn next, but it isn't part of building or running Fabric work), CU reduction 1 (it reads evidence already on this PC and starts no Fabric job), enterprise value 3 (a professional competency report backed by verified evidence for manager conversations, not a rollout condition), differentiation 4 (talent trees and mastery levels tied to locally verified exercises, labs and checks; no other Fabric developer tool has this), strategic alignment 3 (builds on Academy, Learn and the Living Experience work, beside the core build loop), complexity 5 (the engine and the first class, Lakehouse Warden, are built and tested in #2206; the other 13 class catalogs are drafted but not yet in a pull request, and the talent tree UI, evidence ledger states, the report and art all remain), risk 3 (anti-farming rules, keeping levels distinct from certifications, and art originality); Owner's notes (2026-11-07): Phase 1 is S to M and engine-only. The main risks are the art source (decision pending with the product owner) and reviewer verification for Grandmaster (an architecture call later). It depends on progress.py, ranks.py, Academy and Learn content and the effects API. The owner asked for P2; Class catalog, talent graph checks and evidence-based mastery levels, engine only (#2206) on main at ad1ac4cf; The other 13 developer class catalogs, engine only (#2934); Profile > Skill trees shows the classes as forged talent trees (#2955, Preview), as the product owner asked on 2026-11-17 on main at 0fdeb4d7; Class achievements earned from a rule and 61 more skills hooked to existing content (#3229, engine only); class achievement cards above the skill trees (#3277, Preview) on main at 84a36dd6; Skill trees zoom, pan and fit to view (#3401) on main at 42631cfc; Class achievements say 'can be earned' only when published content gets there, with six evidence hooks (#3438) on main at c8511f1b; Checked notebook work reaches Journeyman (rules v2, #3646); second published sources open seven more class achievements (#3633) on main at d126dc08
- **Inventory features:** [FEAT-DEV-01](FEATURE_INVENTORY.md#feat-dev-01), [FEAT-DEV-04](FEATURE_INVENTORY.md#feat-dev-04)
- **Dependencies:** none
- **Owner:** Build developer class and mastery system (CM-01..27, Chris's Developer Class and Mastery System brief, 2026-11-07 14:17Z)
- **Pull requests:** [#2206](https://github.com/KratosDataGod/KratosForge/pull/2206), [#2934](https://github.com/KratosDataGod/KratosForge/pull/2934), [#2955](https://github.com/KratosDataGod/KratosForge/pull/2955), [#3229](https://github.com/KratosDataGod/KratosForge/pull/3229), [#3277](https://github.com/KratosDataGod/KratosForge/pull/3277), [#3401](https://github.com/KratosDataGod/KratosForge/pull/3401), [#3438](https://github.com/KratosDataGod/KratosForge/pull/3438), [#3633](https://github.com/KratosDataGod/KratosForge/pull/3633), [#3646](https://github.com/KratosDataGod/KratosForge/pull/3646)
- **Acceptance criteria:**
    - The class catalog is checked as data: unique ids, prerequisites form a DAG with no cycles or unreachable talents, and every evidence hook points at real Learn, Academy or rule content
    - Mastery levels come only from verified evidence with versioned rules: time spent, repeats, duplicate or revoked evidence add nothing, and Grandmaster needs reviewer verification
    - The talent tree is generated from the catalog, shows locked, available, in progress and mastered, and works by keyboard and screen reader
    - Every class screen and report says that levels aren't professional certifications
    - Everything works locally; sharing or sync is opt-in

### PB-135

**KratosForge Academy: Databricks Data Engineer Associate track** · P3 (score 1.68) · L · confidence Medium · In progress

- **Problem:** People preparing for the Databricks Data Engineer Associate exam can't practise every objective yet: 7 of its 33 objectives name exercises that aren't built and have no recorded gap.
- **Proposed capability:** The Databricks Data Engineer Associate pack in Academy (packs/dbx-de-associate) on the same exam engine, graders and sandbox as DP-700, with an exercise or a recorded gap for every objective (docs/academy/databricks/).
- **Current-state evidence:** Split from PB-128 (Chris chose 'Accept DP-700, split Databricks' on the decision card, 2026-11-09 11:53 UTC, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpWJvTSwjZgg8u8nKCFkg9vR). At main 2bf8ea1b, 6 of 33 objectives have built exercises and 20 rely on recorded gaps G-01 to G-10. Objectives 1.1, 2.5, 2.6, 2.7, 4.4, 5.2 and 5.4 name planned exercises (E01, E02, E14 to E17, E41, E46, E48 to E50) that aren't built and have no gap; Scores set by the Databricks parity lead (track owner) on 2026-11-09: developer value 3 (engineers preparing for the Databricks Data Engineer Associate), CU reduction 2 (practice and grading run on this PC and start no Databricks or Fabric compute), enterprise value 3 (per-objective readiness evidence for mixed Databricks and Fabric teams, not a rollout condition), differentiation 3 (exercise-first local practice on the same engine as DP-700; the vendor has its own training), strategic alignment 3 (part of Databricks parity, beside the Fabric loop), complexity 3 (reuses PB-128's registry, graders, sandbox and exam engine; the work is content), risk 3 (content accuracy and vendor drift in a fast-renamed product, 'not the vendor's exam or score' wording); Exercises E01, E16, E41 and E17 for objectives 1.1, 2.6, 4.4 and 2.7 (#2301), and E14, E46 and E48 for 2.5, 5.2 and 5.4 (#2304): every objective has a built exercise or a recorded gap; Databricks Associate exercises E01, E14, E16, E17, E41, E46 and E48 (#2301, #2304); objective statuses tied to built exercises (#2299); E14 runs as delta_lab (#2318) on main at d5a867c0; Academy PySpark lab runs replaceWhere as the notebook runner does (#3029) on main at ad1ac4cf
- **Inventory features:** [FEAT-DEV-04](FEATURE_INVENTORY.md#feat-dev-04)
- **Dependencies:** none
- **Owner:** Academy (DBA-001..016)
- **Pull requests:** [#2299](https://github.com/KratosDataGod/KratosForge/pull/2299), [#2301](https://github.com/KratosDataGod/KratosForge/pull/2301), [#2304](https://github.com/KratosDataGod/KratosForge/pull/2304), [#2318](https://github.com/KratosDataGod/KratosForge/pull/2318), [#2395](https://github.com/KratosDataGod/KratosForge/pull/2395), [#2445](https://github.com/KratosDataGod/KratosForge/pull/2445), [#2447](https://github.com/KratosDataGod/KratosForge/pull/2447), [#2455](https://github.com/KratosDataGod/KratosForge/pull/2455), [#2463](https://github.com/KratosDataGod/KratosForge/pull/2463), [#2513](https://github.com/KratosDataGod/KratosForge/pull/2513), [#2529](https://github.com/KratosDataGod/KratosForge/pull/2529), [#2541](https://github.com/KratosDataGod/KratosForge/pull/2541), [#2566](https://github.com/KratosDataGod/KratosForge/pull/2566), [#3029](https://github.com/KratosDataGod/KratosForge/pull/3029)
- **Acceptance criteria:**
    - Every objective in a certification's registry has exercises or a recorded gap
    - An exercise is graded on what the learner made, read as untrusted input, in a limited process
    - Practice exams, diagnostics and drills run on one exam engine with original questions
    - Nothing in Academy writes to Fabric or spends capacity

## Enterprise Administration and FinOps

| Id | Item | Priority | Owner | Effort | State |
| --- | --- | --- | --- | --- | --- |
| [PB-017](#pb-017) | Local vs Fabric execution advisor | P1 | Administration and FinOps sprint | M | Accepted |
| [PB-047](#pb-047) | Incident screens | P2 | Workload management | M | Accepted |
| [PB-050](#pb-050) | Label every CU number measured, estimated, scenario or unknown | P1 | Administration and FinOps sprint | M | Accepted |
| [PB-088](#pb-088) | Capacity inventory and health | P2 | Administration and FinOps sprint | M | Accepted |
| [PB-089](#pb-089) | Measured CU import and reconciliation | P2 | Administration and FinOps sprint | L | Accepted |
| [PB-090](#pb-090) | Preflight risk analyzer | P1 | Administration and FinOps sprint | M | Accepted |
| [PB-091](#pb-091) | Agent dashboard | P2 | Workload management | M | Accepted |
| [PB-092](#pb-092) | Shared workload ownership | P3 | Workload management | M | Proposed |
| [PB-093](#pb-093) | Telemetry decision | P3 | Enterprise readiness | M | Accepted |
| [PB-094](#pb-094) | Measure the process kernel, not the engine | P2 | Prove | S | Accepted |
| [PB-104](#pb-104) | Optimize central lakehouse program | P1 | Optimize central lakehouse | XL | In progress |
| [PB-137](#pb-137) | Enterprise Savings Intelligence | P3 | Enterprise Savings Intelligence | XL | In progress |
| [PB-138](#pb-138) | Fabric Excellence Assessment | P3 | Fabric Excellence Assessment | XL | In progress |
| [PB-139](#pb-139) | Central control plane: the KratosForge Environment | P3 | Central control plane | XL | In progress |

### PB-017

**Local vs Fabric execution advisor** · P1 (score 3.15) · M · confidence Medium · Accepted

- **Problem:** Choosing This PC or Fabric is a manual guess.
- **Proposed capability:** Owned and specified by the Administration and FinOps sprint (FINOPS-005), using the compatibility analyzer and measured costs.
- **Current-state evidence:** Runs on is a saved choice; no recommendation; No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted with Documented Limitations (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4); limitations: The advice is only offered to AI tools (fabric_desktop_placement_advice) and has no screen.
- **Inventory features:** [FEAT-NB-07](FEATURE_INVENTORY.md#feat-nb-07), [FEAT-META-14](FEATURE_INVENTORY.md#feat-meta-14), [FEAT-ADM-09](FEATURE_INVENTORY.md#feat-adm-09)
- **Dependencies:** [PB-050](#pb-050), [PB-014](#pb-014)
- **Owner:** Administration and FinOps sprint (FINOPS-005)
- **Pull requests:** [#276](https://github.com/KratosDataGod/KratosForge/pull/276)
- **Acceptance criteria:**
    - As defined in FINOPS-005 by its owning thread

### PB-047

**Incident screens** · P2 (score 2.27) · M · confidence High · Accepted

- **Problem:** The incident engine runs only in the agent; the app has six incident methods and no screen.
- **Proposed capability:** Incident list and detail with acknowledge, assign, resolve, after a mockup.
- **Current-state evidence:** incidents.js calls the incident RPCs (Monitor > KratosForge > Operations > Incidents); PR #125 merged 2026-10-17; awaiting implementation review; No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted with Documented Limitations (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4); limitations: Numbers, priority and SLAs exist in the engine but aren't shown in the list.
- **Inventory features:** [FEAT-OPS-02](FEATURE_INVENTORY.md#feat-ops-02), [FEAT-GOV-07](FEATURE_INVENTORY.md#feat-gov-07), [FEAT-SHL-06](FEATURE_INVENTORY.md#feat-shl-06)
- **Dependencies:** Simplified incident management (PB-105, Chris's unit testing, 2026-10-18, item 33) extends these screens
- **Owner:** Workload management (FD-123, Workloads stage 2.3B)
- **Pull requests:** [#125](https://github.com/KratosDataGod/KratosForge/pull/125)
- **Acceptance criteria:**
    - As defined in FD-123 by its owning program

### PB-050

**Label every CU number measured, estimated, scenario or unknown** · P1 (score 3.48) · M · confidence High · Accepted

- **Problem:** Cost panel figures are estimates from fixed defaults and aren't calibrated against the Capacity Metrics app.
- **Proposed capability:** Owned and specified by the Administration and FinOps sprint (FINOPS-001).
- **Current-state evidence:** costs.py defaults: $0.18/CU-hour, Python 1 CU, Spark 8 CU; PR #117 merged 2026-10-17; awaiting implementation review; No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4)
- **Inventory features:** [FEAT-ADM-01](FEATURE_INVENTORY.md#feat-adm-01), [FEAT-PRV-05](FEATURE_INVENTORY.md#feat-prv-05)
- **Dependencies:** Overlaps PR-OPT-003 and PR-OPT-004, whose savings categories reuse these CU labels (Optimize central lakehouse, PB-104), Monitor > Cost moves to Optimize > Cost and savings (Chris's unit testing, 2026-10-18, item 36; PB-104)
- **Owner:** Administration and FinOps sprint (FINOPS-001)
- **Merged duplicates:** Calibrate cost estimates against the Capacity Metrics app (feature inventory, FEAT-ADM-01)
- **Pull requests:** [#117](https://github.com/KratosDataGod/KratosForge/pull/117)
- **Acceptance criteria:**
    - As defined in FINOPS-001 by its owning thread

### PB-088

**Capacity inventory and health** · P2 (score 2.52) · M · confidence Medium · Accepted

- **Problem:** Admins can't see their capacities' size, state and load from the app.
- **Proposed capability:** Owned and specified by the Administration and FinOps sprint (FINOPS-002).
- **Current-state evidence:** fabric_api.py lists capacities only; PR #123 merged 2026-10-17; awaiting implementation review; No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted with Documented Limitations (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4); limitations: none recorded; linked to FEAT-ADM-07 at the evening check
- **Inventory features:** [FEAT-ADM-07](FEATURE_INVENTORY.md#feat-adm-07)
- **Dependencies:** [PB-050](#pb-050)
- **Owner:** Administration and FinOps sprint (FINOPS-002)
- **Pull requests:** [#123](https://github.com/KratosDataGod/KratosForge/pull/123)
- **Acceptance criteria:**
    - As defined in FINOPS-002 by its owning thread

### PB-089

**Measured CU import and reconciliation** · P2 (score 2.05) · L · confidence Low · Accepted

- **Problem:** Estimates are never reconciled with what Fabric actually charged.
- **Proposed capability:** Owned and specified by the Administration and FinOps sprint (FINOPS-003).
- **Current-state evidence:** No Capacity Metrics import; No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted with Documented Limitations (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4); limitations: Not yet tried with an export from your tenant.
- **Inventory features:** [FEAT-ADM-10](FEATURE_INVENTORY.md#feat-adm-10)
- **Dependencies:** [PB-050](#pb-050), Overlaps PR-OPT-004, whose measured CU savings need this import (Optimize central lakehouse, PB-104)
- **Owner:** Administration and FinOps sprint (FINOPS-003)
- **Pull requests:** [#153](https://github.com/KratosDataGod/KratosForge/pull/153)
- **Acceptance criteria:**
    - As defined in FINOPS-003 by its owning thread

### PB-090

**Preflight risk analyzer** · P1 (score 3.04) · M · confidence Medium · Accepted

- **Problem:** People learn a run was expensive or too big after it runs.
- **Proposed capability:** Owned and specified by the Administration and FinOps sprint (FINOPS-004).
- **Current-state evidence:** meta/preflight.py estimates memory only; No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted with Documented Limitations (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4); limitations: The memory preflight (meta_preflight) has no screen of its own.
- **Inventory features:** [FEAT-META-06](FEATURE_INVENTORY.md#feat-meta-06), [FEAT-ADM-08](FEATURE_INVENTORY.md#feat-adm-08)
- **Dependencies:** [PB-050](#pb-050)
- **Owner:** Administration and FinOps sprint (FINOPS-004)
- **Pull requests:** [#167](https://github.com/KratosDataGod/KratosForge/pull/167)
- **Acceptance criteria:**
    - As defined in FINOPS-004 by its owning thread

### PB-091

**Agent dashboard** · P2 (score 2.4) · M · confidence High · Accepted

- **Problem:** Agent status records are written but nothing shows them.
- **Proposed capability:** Agent list, queue and availability view.
- **Current-state evidence:** agent_status.py; workloads/agents.py read only by incidents; PR #133 merged 2026-10-17; awaiting implementation review; No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4)
- **Inventory features:** [FEAT-ORC-05](FEATURE_INVENTORY.md#feat-orc-05)
- **Dependencies:** none
- **Owner:** Workload management (FD-122)
- **Pull requests:** [#133](https://github.com/KratosDataGod/KratosForge/pull/133)
- **Acceptance criteria:**
    - As defined in FD-122 by its owning program

### PB-092

**Shared workload ownership** · P3 (score 1.72) · M · confidence Medium · Proposed

- **Problem:** Workload owners are stored per PC, so teams see different owners.
- **Proposed capability:** Ownership stored centrally, as the workloads plan stage 2B defines.
- **Current-state evidence:** workloads/store.py local
- **Inventory features:** [FEAT-OPS-01](FEATURE_INVENTORY.md#feat-ops-01)
- **Dependencies:** none
- **Owner:** Workload management (Workloads stage 2B)
- **Acceptance criteria:**
    - As defined in Workloads stage 2B

### PB-093

**Telemetry decision** · P3 (score 1.15) · M · confidence Low · Accepted

- **Problem:** There is no usage data, and whether to collect any is undecided.
- **Proposed capability:** Decision D-C1, then build only what it allows.
- **Current-state evidence:** No telemetry code; PR #121 merged 2026-10-17; awaiting implementation review; No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4)
- **Inventory features:** [FEAT-ADM-06](FEATURE_INVENTORY.md#feat-adm-06)
- **Dependencies:** Product-owner decision D-C1
- **Owner:** Enterprise readiness (FD-137)
- **Pull requests:** [#121](https://github.com/KratosDataGod/KratosForge/pull/121)
- **Acceptance criteria:**
    - D-C1 recorded
    - Nothing is collected without consent and a policy switch

### PB-094

**Measure the process kernel, not the engine** · P2 (score 2.48) · S · confidence Medium · Accepted

- **Problem:** With the process kernel on, CPU and memory are measured from the engine process (inference), so scorecards can be wrong.
- **Proposed capability:** Measure the child kernel's resources.
- **Current-state evidence:** measure.py RunMeter; RunMeter reads the kernel process's CPU and memory (#895) on main at b19b7456; No implementation review; checked against product data and main in acceptance batch 2 of 2026-10-29 (product-management/in-review-acceptance-batch-2.html): Accepted with Documented Limitations (Chris chose 'Accept all as recommended' on the decision card, 2026-10-30, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpKnZygxfq5AA9Hd5e1zTC9b); limitations: Processes a cell starts aren't counted.
- **Inventory features:** [FEAT-PRV-05](FEATURE_INVENTORY.md#feat-prv-05)
- **Dependencies:** none
- **Owner:** Prove (FD-119)
- **Pull requests:** [#895](https://github.com/KratosDataGod/KratosForge/pull/895)
- **Story issues:** [#846](https://github.com/KratosDataGod/KratosForge/issues/846)
- **Acceptance criteria:**
    - Scorecard resources match the kernel process in a test

### PB-104

**Optimize central lakehouse program** · P1 (score 1.27) · XL · confidence Low · In progress

- **Problem:** Optimization findings, CU measurements and local execution savings stay on each PC, so an organization can't see them across developers and workspaces or show what local execution saved.
- **Proposed capability:** Owned and specified by the Optimize central lakehouse thread from Chris's brief of 2026-10-18 (PR-OPT-001..009); not restated here. It covers initializing or attaching a shared optimization lakehouse (fdopt_ tables), the central data model, local execution savings tracking (Chris calls it a flagship feature), optimization savings tracking, reporting, offline sync, multiple lakehouse management, security and governance, and the optimization system's own cost accounting. Its Cost and savings tab replaces Monitor > Cost, without Fabric's Monitoring hub (Chris's unit testing, 2026-10-18, item 36).
- **Current-state evidence:** Chris's Optimize brief, 2026-10-18 08:55Z; Merged: PR-OPT-001a (#186), 001b (#200), 002 (#189), central lakehouse families (#228, #262), X-ray findings in the central lakehouse (#343, #865, #1454), local runs engine (#356); FinOps' calibration.py; Not built (closed-thread audit, 2026-11-03): OPT-003 part 2, 004, 005, 006, 007 rest, 008, 009, plus OPT-010 Effort and Dismiss, OPT-011 X-ray actions for every finding, OPT-012 motion events, OPT-013 advisor screen; status in docs/optimize/plan.md section 4; Plan merged (#1708): what's merged, what's left, the audit's four gaps, and no CU savings claim without a measured baseline; results wait on this PC when the lakehouse can't be reached (#1726, #1733) on main at 5f8144f7; Estate X-ray: tick small-files findings and Optimize them together (#2425); Optimize and Vacuum under concurrency in real processes, and VACUUM and table retention refuse less than 7 days (#2428, #2468) on main at 47416473; Optimization engine: assess a workspace or capacity for duplicate work and full refreshes (#2217, Preview), and share an assessment to the central Optimize lakehouse behind one confirm (#2593, #2607) on main at af7d786b; Extended by PB-137 (Enterprise Savings Intelligence) and PB-138 (Fabric Excellence Assessment), each with its own plan (#2940, #2939) on main at 7be2906d; Monthly figures computed from unrounded values; pipeline activities keep policy and dependsOn (#3098) on main at 75bf5b39; A job can V-Order its table in Fabric after it publishes, once the capacity check allows it (#3096) on main at bdb6f251; Optimize > Assessment can be shared with your team (#3303, OE-004, Preview) on main at f679a9ca; An item left unread by the read limits isn't reported as an access problem (#3411) on main at 42631cfc; A recommendation state a newer version wrote is refused, not a KeyError (#3410) on main at 26c78c04; Share with your team on the Best practices card (#3475, Preview) on main at e034465c; Near-identical notebooks and template copies grouped with their fixed template (#3514, #3524, #3530); the share line and dialog fit the narrowest window (#3494) on main at ef315da8; Optimization engine finds a notebook run both by its own schedule and by a scheduled pipeline (#3643, OE-RUN-TWICE) on main at d126dc08; Table maintenance keeps a table's own longer retention and clock-skew days and starts no job for a table not yet in OneLake (#3708); X-ray Vacuum counts what Fabric's VACUUM deletes and never undersizes it (#3626) on main at 5d5a87c0; Table maintenance waits while a run is going on the table (#3738, WR-664); review follow-ups: redacted history error, 7-day refusal pinned, bounded state, partly listed vacuum stays unsized (#3715); optimization engine flags scheduled notebooks whose code makes Spark do more work (#3694, OE-SLOW-CODE) on main at 40082b8f
- **Inventory features:** [FEAT-ADM-01](FEATURE_INVENTORY.md#feat-adm-01)
- **Dependencies:** none
- **Owner:** Optimize central lakehouse (PR-OPT-001..013)
- **Priority set by the product owner:** P1 (Chris (product owner), 2026-10-18): Local execution savings tracking is a flagship feature; its score (1.27) alone would put it at P3
- **Merged duplicates:** Overlaps PB-050 and PB-089 (CU labels and measured CU import, Administration and FinOps sprint); noted on each item
- **Pull requests:** [#1708](https://github.com/KratosDataGod/KratosForge/pull/1708), [#1726](https://github.com/KratosDataGod/KratosForge/pull/1726), [#1733](https://github.com/KratosDataGod/KratosForge/pull/1733), [#1833](https://github.com/KratosDataGod/KratosForge/pull/1833), [#1834](https://github.com/KratosDataGod/KratosForge/pull/1834), [#2040](https://github.com/KratosDataGod/KratosForge/pull/2040), [#2061](https://github.com/KratosDataGod/KratosForge/pull/2061), [#2147](https://github.com/KratosDataGod/KratosForge/pull/2147), [#2163](https://github.com/KratosDataGod/KratosForge/pull/2163), [#2165](https://github.com/KratosDataGod/KratosForge/pull/2165), [#2217](https://github.com/KratosDataGod/KratosForge/pull/2217), [#2425](https://github.com/KratosDataGod/KratosForge/pull/2425), [#2428](https://github.com/KratosDataGod/KratosForge/pull/2428), [#2468](https://github.com/KratosDataGod/KratosForge/pull/2468), [#2593](https://github.com/KratosDataGod/KratosForge/pull/2593), [#2607](https://github.com/KratosDataGod/KratosForge/pull/2607), [#3096](https://github.com/KratosDataGod/KratosForge/pull/3096), [#3098](https://github.com/KratosDataGod/KratosForge/pull/3098), [#3303](https://github.com/KratosDataGod/KratosForge/pull/3303), [#3410](https://github.com/KratosDataGod/KratosForge/pull/3410), [#3411](https://github.com/KratosDataGod/KratosForge/pull/3411), [#3475](https://github.com/KratosDataGod/KratosForge/pull/3475), [#3494](https://github.com/KratosDataGod/KratosForge/pull/3494), [#3514](https://github.com/KratosDataGod/KratosForge/pull/3514), [#3524](https://github.com/KratosDataGod/KratosForge/pull/3524), [#3530](https://github.com/KratosDataGod/KratosForge/pull/3530), [#3626](https://github.com/KratosDataGod/KratosForge/pull/3626), [#3643](https://github.com/KratosDataGod/KratosForge/pull/3643), [#3694](https://github.com/KratosDataGod/KratosForge/pull/3694), [#3708](https://github.com/KratosDataGod/KratosForge/pull/3708), [#3715](https://github.com/KratosDataGod/KratosForge/pull/3715), [#3738](https://github.com/KratosDataGod/KratosForge/pull/3738)
- **Acceptance criteria:**
    - As defined in PR-OPT-001..013 in docs/optimize/plan.md section 4
    - Savings follow the brief's rule: no CU savings without a measured Fabric baseline, and estimated savings are never labelled realized

### PB-137

**Enterprise Savings Intelligence** · P3 (score 1.35) · XL · confidence Low · In progress

- **Problem:** Savings from optimization and local execution can't be attributed, tracked across devices or reported as one ledger an organization trusts.
- **Proposed capability:** Owned and specified by the Enterprise Savings Intelligence program (docs/product/enterprise-savings-intelligence-plan.md, ESI-101 to ESI-603, Chris's master prompt 2026-11-17); not restated here. It extends the fdopt_ table family, measurement.py and calibration.py rather than adding a second store or calculator.
- **Current-state evidence:** Plan merged in #2940 (2026-11-18); fdopt_ schema version 2 for savings intelligence (#2962, ESI-101) and the savings attribution waterfall, engine only (#2969, ESI-303) on main at 7be2906d; Sync states for results waiting on this PC (#2977, ESI-105), period figures and the recurring monthly benefit (#2986, ESI-304), versioned pricing scenarios and capacity value (#2998, ESI-401), engine only on main at ad1ac4cf; Overhead per run, corrections and reconciliation, and the reporting schema (#3083, ESI-202, ESI-404, ESI-501; engine and docs only) on main at 75bf5b39; Versioned baselines and before-and-after validation, collector feasibility note (#3155, ESI-302, ESI-109; engine and docs only) on main at 0fdeb4d7; Comparison rules, accrual events, realized savings, assessment links, what to optimize next and security notes (#3212, ESI-201, 203, 403, 601, 603, 107; engine and docs only) on main at a73ebb71; Capacity planner inputs and savings report CSVs (#3317, ESI-602, ESI-507; engine only) on main at 84a36dd6; Compare platforms for one workload: Fabric CU, Databricks DBU and Snowflake credits (#3376, Preview) on main at f679a9ca; Capacity headroom and optimization records with the person as a (tid, oid) label (#3448, ESI-402, ESI-301; engine only) on main at c8511f1b
- **Inventory features:** [FEAT-ADM-11](FEATURE_INVENTORY.md#feat-adm-11)
- **Dependencies:** none
- **Owner:** Enterprise Savings Intelligence (ESI-101..603, PB-104)
- **Merged duplicates:** Extends PB-104 (Optimize central lakehouse program); noted on both
- **Pull requests:** [#2962](https://github.com/KratosDataGod/KratosForge/pull/2962), [#2969](https://github.com/KratosDataGod/KratosForge/pull/2969), [#2977](https://github.com/KratosDataGod/KratosForge/pull/2977), [#2986](https://github.com/KratosDataGod/KratosForge/pull/2986), [#2998](https://github.com/KratosDataGod/KratosForge/pull/2998), [#3083](https://github.com/KratosDataGod/KratosForge/pull/3083), [#3155](https://github.com/KratosDataGod/KratosForge/pull/3155), [#3212](https://github.com/KratosDataGod/KratosForge/pull/3212), [#3317](https://github.com/KratosDataGod/KratosForge/pull/3317), [#3376](https://github.com/KratosDataGod/KratosForge/pull/3376), [#3448](https://github.com/KratosDataGod/KratosForge/pull/3448)
- **Acceptance criteria:**
    - As defined in ESI-101 to ESI-603 in docs/product/enterprise-savings-intelligence-plan.md
    - No CU savings without a measured baseline; estimated savings are never labelled realized

### PB-138

**Fabric Excellence Assessment** · P3 (score 1.29) · XL · confidence Low · In progress

- **Problem:** Optimize > Assessment finds optimizations but doesn't assess a Fabric estate against expert, versioned controls across reliability, security, cost and the other dimensions.
- **Proposed capability:** Owned and specified by the Fabric Excellence Assessment program (docs/product/fabric-excellence-assessment-plan.md, FEA stories, Chris's master prompt 2026-11-17); not restated here. Read-only and deterministic by default; remediation is a separate approval-gated phase.
- **Current-state evidence:** Plan merged in #2939 (2026-11-18); Assessment engine: evidence, versioned controls, scoring and snapshots (#2941, FEA-101 to FEA-104) on main at 7be2906d; First 10 controls and the read-only engine call (#2957, FEA-105) and architecture controls (#3010, FEA-203) on main at ad1ac4cf; Excellence scorecard on Optimize > Assessment (#2990, FEA-109, Preview); notebook and pipeline controls (#3013, FEA-301, FEA-302) on main at 1719d5db; Capacity and FinOps controls from imported Capacity Metrics exports (#3085, FEA-202); semantic model controls (#3066, FEA-304); the Excellence screen names every evidence kind (#3105) on main at 75bf5b39; Pipeline retry, timeout and failure-path controls (#3162, FEA-302) and DevOps controls from the workspace's Git connection (#3165, FEA-305) on main at 0fdeb4d7; Performance controls from lakehouse table layout (#3222, FEA-204) on main at 293fb38d; Accepted risk and exceptions (#3264, FEA-404); malformed evidence never passes and odd inputs never crash (#3227) on main at a73ebb71; A failed critical control caps the rating below Exemplary (#3305), as Chris chose on 2026-11-24; Warehouse and SQL analytics endpoint controls (#3275, FEA-303) on main at 84a36dd6; Fabric API capability matrix for the assessment (#3367, FEA-106); Direct Lake table counts read correctly (#3389, FEA-SM-003) on main at 3b422564; Excellence coverage per item type (#3394, FEA-306) on main at f679a9ca; Change templates per control shown as proposals on findings (#3425, FEA-402); trends across snapshots and capacity scores (#3417, FEA-603, FEA-503; engine only) on main at 42631cfc; Remediation plans for findings (#3627, FEA-401) and organization policy packs (#3639, FEA-504), engine only on main at d126dc08; Change-based reassessment engine (#3686, FEA-506), optimization planning handoff without double counting (#3709, FEA-604), controls mapped to Academy lessons and exercises with a progress rule (#3699, FEA-601) on main at 5d5a87c0; Remediation verification: before/after, billed savings only (#3723, FEA-602) on main at 40082b8f
- **Inventory features:** [FEAT-ADM-11](FEATURE_INVENTORY.md#feat-adm-11)
- **Dependencies:** none
- **Owner:** Fabric Excellence Assessment (FEA-101..)
- **Pull requests:** [#2941](https://github.com/KratosDataGod/KratosForge/pull/2941), [#2957](https://github.com/KratosDataGod/KratosForge/pull/2957), [#2990](https://github.com/KratosDataGod/KratosForge/pull/2990), [#3010](https://github.com/KratosDataGod/KratosForge/pull/3010), [#3013](https://github.com/KratosDataGod/KratosForge/pull/3013), [#3066](https://github.com/KratosDataGod/KratosForge/pull/3066), [#3085](https://github.com/KratosDataGod/KratosForge/pull/3085), [#3105](https://github.com/KratosDataGod/KratosForge/pull/3105), [#3162](https://github.com/KratosDataGod/KratosForge/pull/3162), [#3165](https://github.com/KratosDataGod/KratosForge/pull/3165), [#3222](https://github.com/KratosDataGod/KratosForge/pull/3222), [#3227](https://github.com/KratosDataGod/KratosForge/pull/3227), [#3264](https://github.com/KratosDataGod/KratosForge/pull/3264), [#3275](https://github.com/KratosDataGod/KratosForge/pull/3275), [#3305](https://github.com/KratosDataGod/KratosForge/pull/3305), [#3367](https://github.com/KratosDataGod/KratosForge/pull/3367), [#3389](https://github.com/KratosDataGod/KratosForge/pull/3389), [#3394](https://github.com/KratosDataGod/KratosForge/pull/3394), [#3417](https://github.com/KratosDataGod/KratosForge/pull/3417), [#3425](https://github.com/KratosDataGod/KratosForge/pull/3425), [#3627](https://github.com/KratosDataGod/KratosForge/pull/3627), [#3639](https://github.com/KratosDataGod/KratosForge/pull/3639), [#3686](https://github.com/KratosDataGod/KratosForge/pull/3686), [#3699](https://github.com/KratosDataGod/KratosForge/pull/3699), [#3709](https://github.com/KratosDataGod/KratosForge/pull/3709), [#3723](https://github.com/KratosDataGod/KratosForge/pull/3723)
- **Acceptance criteria:**
    - As defined in the FEA stories in docs/product/fabric-excellence-assessment-plan.md
    - A control that couldn't be checked is not evaluated, never passed; no invented findings

### PB-139

**Central control plane: the KratosForge Environment** · P3 (score 1.12) · XL · confidence Low · In progress

- **Problem:** An organization's central stores (Platform database, central lakehouse, optimize tables) have no single description an install can discover, adopt and check, so each install wires them up by hand.
- **Proposed capability:** Owned and specified by the Central control plane program (docs/product/central-control-plane-plan.md, -decisions.md and -backlog.md, stories CP-001 to CP-017, Chris's master prompt 2026-11-19); not restated here. No new store: an environment manifest in the central lakehouse plus provider contracts over the existing central and optimize families.
- **Current-state evidence:** Phase 0: audit of every central and local store, target architecture, manifest v1 spec, provider contracts, nine ADRs and stories CP-001 to CP-017 (#3109, docs only) on main at 75bf5b39; Environment manifest, conditional store, provider declarations and read-only Fabric discovery (#3110, CP-001 to CP-004); Fabric provisioning plan, adopt preview, compatibility and status (#3121, CP-005 to CP-008); engine methods (#3131, CP-009) on main at bdb6f251; The environment's own cost, kept apart from savings (#3137, CP-011); Settings > Environment screen with Upgrade's plan and confirm (#3146, CP-010) on main at ea988e99; Control plane hardening: fuzz and edge-case tests, seven engine fixes and Environment failure-path browser tests (#3169) on main at 0fdeb4d7; Adopt links the Prod Platform database; CP-012 live-run runbook; CP-015 inventory engine (#3214) on main at be5ef815; Export configuration engine (#3424, cp_export, cp_connect_file) on main at 26c78c04
- **Inventory features:** [FEAT-MESH-01](FEATURE_INVENTORY.md#feat-mesh-01), [FEAT-ADM-11](FEATURE_INVENTORY.md#feat-adm-11)
- **Dependencies:** none
- **Owner:** Central control plane (CP-001..017, CP-ADR-001..009)
- **Merged duplicates:** Builds on PB-104 (central lakehouse) and the central platform (FEAT-MESH-01); extends, doesn't replace
- **Pull requests:** [#3109](https://github.com/KratosDataGod/KratosForge/pull/3109), [#3110](https://github.com/KratosDataGod/KratosForge/pull/3110), [#3121](https://github.com/KratosDataGod/KratosForge/pull/3121), [#3131](https://github.com/KratosDataGod/KratosForge/pull/3131), [#3137](https://github.com/KratosDataGod/KratosForge/pull/3137), [#3146](https://github.com/KratosDataGod/KratosForge/pull/3146), [#3169](https://github.com/KratosDataGod/KratosForge/pull/3169), [#3214](https://github.com/KratosDataGod/KratosForge/pull/3214), [#3424](https://github.com/KratosDataGod/KratosForge/pull/3424)
- **Acceptance criteria:**
    - As defined in CP-001 to CP-017 in docs/product/central-control-plane-backlog.md
    - Live validation only in kf_tenant_test with a typed 'yes, run it' (CP-012); the Settings screen only after an approved mockup (CP-010)

## Extensibility, APIs, CLI, and MCP

| Id | Item | Priority | Owner | Effort | State |
| --- | --- | --- | --- | --- | --- |
| [PB-095](#pb-095) | MCP server and local API for external AI tools | P2 | Bring your own AI integration | XL | Accepted |
| [PB-096](#pb-096) | Run the AI client checklist for each named tool | P1 | Bring your own AI integration | S | Accepted |
| [PB-097](#pb-097) | Extensions | P3 | Git-native development | XL | Proposed |
| [PB-098](#pb-098) | One list of engine methods | P1 | Bring your own AI integration | S | Accepted |
| [PB-109](#pb-109) | VS Code developer integration | P2 | Bring VS Code developers to KratosForge | XL | In progress |
| [PB-120](#pb-120) | Platform support levels and one engine contract | P1 | Fabric and Databricks unified development | L | Accepted |
| [PB-140](#pb-140) | Three-platform parity: Fabric, Databricks and Snowflake | P3 | Three-platform parity | XL | In progress |
| [PB-141](#pb-141) | Mobile companion PoC: see and run local work from a phone | P3 | Mobile companion | L | In progress |

### PB-095

**MCP server and local API for external AI tools** · P2 (score 1.95) · XL · confidence Medium · Accepted

- **Problem:** External AI tools can't see or drive the app's capabilities.
- **Proposed capability:** The bring-your-own-AI stack PR-AI-001..012, built and specified by its program.
- **Current-state evidence:** PRs #98-#108, #110, #112 merged (PR-AI-001..012); awaiting implementation review; No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4); MCP server: read-only tools for metadata lineage, runs and quality results (#2907) and for local data projects, tables and Delta history (#2958) on main at 7be2906d; Docs say what a connected AI tool can read and what stays on this PC (#2976); registry-wide MCP tool guard tests and a generated tools page (#3006) on main at ad1ac4cf; MCP server multi-client isolation and framing fuzz (#3057); every tool's limits tested and a tighter audit execution id (#3071) on main at 1719d5db; The AI docs' examples run as tests, and the audit execution id's shape is checked everywhere (#3087) on main at 75bf5b39; MCP server: hostile arguments, output leaks, an audit line for every call and request-parser fuzz, with fixes (#3175) on main at 0fdeb4d7; The local API takes the caller's address from the socket only (#3342) on main at 9ea9dfde; Damaged or changing data gives clean errors, the local API's per-client maps stay bounded, and the integrations core has mutation tests (#3235) on main at f679a9ca; MCP audit lines match what the client saw, idle HTTP sessions close after 5 minutes, and a damaged file is failed (#3419); the local API half-closes after a 400 so the client reads the answer (#3456) on main at 26c78c04
- **Inventory features:** [FEAT-EXT-02](FEATURE_INVENTORY.md#feat-ext-02)
- **Dependencies:** Overlaps HD-006 run-notebook approval shows and binds the code (P0); HD-014 workspace limits on every capability (Codebase audit and hardening backlog, PB-101)
- **Owner:** Bring your own AI integration (PR-AI-001..012)
- **Pull requests:** [#99](https://github.com/KratosDataGod/KratosForge/pull/99), [#100](https://github.com/KratosDataGod/KratosForge/pull/100), [#101](https://github.com/KratosDataGod/KratosForge/pull/101), [#102](https://github.com/KratosDataGod/KratosForge/pull/102), [#103](https://github.com/KratosDataGod/KratosForge/pull/103), [#104](https://github.com/KratosDataGod/KratosForge/pull/104), [#105](https://github.com/KratosDataGod/KratosForge/pull/105), [#106](https://github.com/KratosDataGod/KratosForge/pull/106), [#107](https://github.com/KratosDataGod/KratosForge/pull/107), [#108](https://github.com/KratosDataGod/KratosForge/pull/108), [#110](https://github.com/KratosDataGod/KratosForge/pull/110), [#112](https://github.com/KratosDataGod/KratosForge/pull/112), [#2907](https://github.com/KratosDataGod/KratosForge/pull/2907), [#2958](https://github.com/KratosDataGod/KratosForge/pull/2958), [#2976](https://github.com/KratosDataGod/KratosForge/pull/2976), [#3006](https://github.com/KratosDataGod/KratosForge/pull/3006), [#3057](https://github.com/KratosDataGod/KratosForge/pull/3057), [#3071](https://github.com/KratosDataGod/KratosForge/pull/3071), [#3087](https://github.com/KratosDataGod/KratosForge/pull/3087), [#3175](https://github.com/KratosDataGod/KratosForge/pull/3175), [#3235](https://github.com/KratosDataGod/KratosForge/pull/3235), [#3342](https://github.com/KratosDataGod/KratosForge/pull/3342), [#3419](https://github.com/KratosDataGod/KratosForge/pull/3419), [#3456](https://github.com/KratosDataGod/KratosForge/pull/3456)
- **Acceptance criteria:**
    - As defined in PR-AI-001..012
    - Each PR passes the implementation review

### PB-096

**Run the AI client checklist for each named tool** · P1 (score 2.75) · S · confidence High · Accepted

- **Problem:** Only the MCP SDK client and plain HTTP were tested; named AI tools are marked Untested.
- **Proposed capability:** Each client run through docs/product/ai-integration-client-checklist.md and recorded.
- **Current-state evidence:** AI integration thread notes; Claude Code and curl ran the client checklist step by step, and Codex CLI reads the setup and starts the server; the results are in ai-integration-compatibility.md, and other clients stay Untested (#1185) on main at 0c96c9ce. Run on Linux with no Fabric sign-in; Checked in the acceptance review /mnt/project-files/orchestrator/acceptance-review-2026-10-30.md: Accepted with Documented Limitations (Chris chose 'Accept all six' on the decision card, 2026-11-01, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpHEi2797KQ2xEh3mRcFsM8K); limitations: Claude Code and curl ran without a Fabric sign-in on Linux; the sign-in steps, step 12 and a Windows run are still to do, and clients not run stay Untested
- **Inventory features:** [FEAT-EXT-02](FEATURE_INVENTORY.md#feat-ext-02)
- **Dependencies:** [PB-095](#pb-095)
- **Owner:** Bring your own AI integration (PR-AI-011)
- **Pull requests:** [#1185](https://github.com/KratosDataGod/KratosForge/pull/1185)
- **Acceptance criteria:**
    - Each named client has a recorded result or stays Untested

### PB-097

**Extensions** · P3 (score 1.2) · XL · confidence Low · Proposed

- **Problem:** Organizations can't add validators, templates or commands.
- **Proposed capability:** Owned and specified by the Git-native program (FD-132..135).
- **Current-state evidence:** docs/git-integration-plan.md Phase 4
- **Inventory features:** [FEAT-EXT-03](FEATURE_INVENTORY.md#feat-ext-03)
- **Dependencies:** none
- **Owner:** Git-native development (FD-132..135, Git phase 4)
- **Acceptance criteria:**
    - As defined in FD-132..135

### PB-098

**One list of engine methods** · P1 (score 2.6) · S · confidence Medium · Accepted

- **Problem:** server.py METHODS and the capability registry can drift apart.
- **Proposed capability:** METHODS generated from, or checked against, the capability registry.
- **Current-state evidence:** server.py METHODS; Checked in the acceptance review /mnt/project-files/orchestrator/acceptance-review-2026-10-30.md: Accepted with Documented Limitations (Chris chose 'Accept all six' on the decision card, 2026-11-01, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpHEi2797KQ2xEh3mRcFsM8K); limitations: criterion reworded to 'A test fails when lists meant to agree disagree'; METHODS and the registry differ by design
- **Inventory features:** [FEAT-SHL-02](FEATURE_INVENTORY.md#feat-shl-02)
- **Dependencies:** [PB-095](#pb-095)
- **Owner:** Bring your own AI integration (PR-AI-003)
- **Pull requests:** [#1152](https://github.com/KratosDataGod/KratosForge/pull/1152)
- **Acceptance criteria:**
    - A test fails when lists meant to agree disagree

### PB-109

**VS Code developer integration** · P2 (score 1.9) · XL · confidence Low · In progress

- **Problem:** Developers who live in VS Code can't use KratosForge's local runs without leaving their editor.
- **Proposed capability:** Owned by the 'Bring VS Code developers to KratosForge' thread: phase 0 on-disk change guard (#650, merged), MCP in VS Code and an Add to VS Code button; later phases need Chris's go and three decisions.
- **Current-state evidence:** Proposal 2026-10-24; #650 merged: the app never saves over a file another program changed; An installable .vsix on every Preview release (Phase 2d, #1707) on main at 5f8144f7; VS Code: a cell over 1 MB says so before anything is sent, a dropped check is asked again, and the editor channel bounds a refused request's body (#2402, #2404, #2412, #2421) on main at 17e7ea06; Every pairing and handshake failure names a next step; a cell setting changed in VS Code isn't overwritten (#2923) on main at 7be2906d; A notebook changed in VS Code and here merges by cell (#3306, Preview); the extension's inputs from the app are fuzzed and checked (#3322) on main at 84a36dd6; The extension never sends a garbled kept token, cuts long app messages and names a broken table (#3365); an unknown cell status isn't ok and polls are paced (#3385) on main at 3b422564; The VS Code extension accepts only the cell statuses the app sends (#3413, WR-510) on main at ba0bcac7; Notebook merge by cell never applies picks to an unseen VS Code save (#3622, WR-514) on main at 40082b8f
- **Inventory features:** [FEAT-EXT-01](FEATURE_INVENTORY.md#feat-ext-01), [FEAT-EXT-02](FEATURE_INVENTORY.md#feat-ext-02), [FEAT-EXT-06](FEATURE_INVENTORY.md#feat-ext-06), [FEAT-NB-17](FEATURE_INVENTORY.md#feat-nb-17)
- **Dependencies:** Chris decides paired-editor runs without per-run approval, .vsix first then Marketplace (publisher account is Chris-only), DuckDB extension later
- **Owner:** Bring VS Code developers to KratosForge (VS phases 0-4)
- **Pull requests:** [#650](https://github.com/KratosDataGod/KratosForge/pull/650), [#652](https://github.com/KratosDataGod/KratosForge/pull/652), [#670](https://github.com/KratosDataGod/KratosForge/pull/670), [#695](https://github.com/KratosDataGod/KratosForge/pull/695), [#710](https://github.com/KratosDataGod/KratosForge/pull/710), [#712](https://github.com/KratosDataGod/KratosForge/pull/712), [#742](https://github.com/KratosDataGod/KratosForge/pull/742), [#754](https://github.com/KratosDataGod/KratosForge/pull/754), [#795](https://github.com/KratosDataGod/KratosForge/pull/795), [#1707](https://github.com/KratosDataGod/KratosForge/pull/1707), [#1832](https://github.com/KratosDataGod/KratosForge/pull/1832), [#2074](https://github.com/KratosDataGod/KratosForge/pull/2074), [#2077](https://github.com/KratosDataGod/KratosForge/pull/2077), [#2156](https://github.com/KratosDataGod/KratosForge/pull/2156), [#2167](https://github.com/KratosDataGod/KratosForge/pull/2167), [#2199](https://github.com/KratosDataGod/KratosForge/pull/2199), [#2292](https://github.com/KratosDataGod/KratosForge/pull/2292), [#2303](https://github.com/KratosDataGod/KratosForge/pull/2303), [#2307](https://github.com/KratosDataGod/KratosForge/pull/2307), [#2309](https://github.com/KratosDataGod/KratosForge/pull/2309), [#2377](https://github.com/KratosDataGod/KratosForge/pull/2377), [#2402](https://github.com/KratosDataGod/KratosForge/pull/2402), [#2404](https://github.com/KratosDataGod/KratosForge/pull/2404), [#2412](https://github.com/KratosDataGod/KratosForge/pull/2412), [#2421](https://github.com/KratosDataGod/KratosForge/pull/2421), [#2422](https://github.com/KratosDataGod/KratosForge/pull/2422), [#2481](https://github.com/KratosDataGod/KratosForge/pull/2481), [#2531](https://github.com/KratosDataGod/KratosForge/pull/2531), [#2923](https://github.com/KratosDataGod/KratosForge/pull/2923), [#3306](https://github.com/KratosDataGod/KratosForge/pull/3306), [#3322](https://github.com/KratosDataGod/KratosForge/pull/3322), [#3365](https://github.com/KratosDataGod/KratosForge/pull/3365), [#3385](https://github.com/KratosDataGod/KratosForge/pull/3385), [#3413](https://github.com/KratosDataGod/KratosForge/pull/3413), [#3622](https://github.com/KratosDataGod/KratosForge/pull/3622)
- **Acceptance criteria:**
    - As defined in the thread's phases 0-4

### PB-120

**Platform support levels and one engine contract** · P1 (score 2.62) · L · confidence Medium · Accepted

- **Problem:** Each engine claimed its own capabilities, and nothing said how far each platform was really proven.
- **Proposed capability:** A conformance check every engine adapter passes, one manifest per platform with support levels from evidence, SQL portability per statement, and comparing one query on two engines.
- **Current-state evidence:** KUDP-01, 02, 05 and 06 merged; docs/platforms.md records Fabric at level 2 from the 2026-10-29 live run on main at 02118fa4; Databricks and Snowflake CLI connections in a profile (#1738, Preview); KUDP re-run, 9 of 10 match (#1760) on main at 9b7848eb; Databricks on Preview screens: job runs and Lakeflow updates in Monitor (#1741), DBUs from billing read only after a confirm in Optimize > Cost (#1742), notebook folder sync with a workspace folder (#1746), Asset Bundle validate, plan and deploy in Source control (#1747); parity levels re-assessed for jobs, bundles and cost (#1816) on main at 03d2b53a; Snowflake on this PC: divide by zero stops as in Snowflake and a generated, CI-checked function coverage list (#1863, #1864) on main at a7631920; Snowflake SQL: account and session functions refused by name (SFN-014, #1929), IS_ and AS_ type functions on VARIANT (#1933) on main at de881016; Databricks SQL: the last Fails closed (#2276); IP address, UTF-8, VARIANT and counter_diff functions run with Databricks' values (#2243, #2255, #2263, #2278) on main at 2bf8ea1b; Implementation review docs/product/reviews/PB-120-kudp.md recommends Accept with documented limitations: only Fabric has live evidence (level 2), Databricks and Snowflake are verified at level 0, and the portability report and two-engine comparison have no screen. Databricks functions at 013281be: 440 run, 0 differ, 0 fail, 92 refused by name, 57 not checked. 1,404 engine tests and 4 browser tests pass on main at bddb5b27; Databricks SQL value checks for 15 more functions (#2293); the parity page's Databricks and Snowflake SQL rows rest on the generated function lists, with a guard (#2332); generated Databricks notebook helpers list (#2338); implementation review PB-120-kudp.md (#2306) on main at d5a867c0; Implementation review docs/product/reviews/PB-120-kudp.md: Accepted with Documented Limitations (Chris chose 'Accept with limits' on the decision card, 2026-11-10 20:29 UTC, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpYRYGUPQ2mE64P6mQ1JuT64); limitations: only Fabric is proven live, to level 2, with Databricks and Snowflake verified at level 0; the portability report and two-engine comparison have no screen; function checks use one documented example per function on this PC; Databricks parity: Databricks SQL cells read widgets (#2666), parse_json keeps decimals of up to 38 digits (#2665), concat and || write timestamps and doubles as Spark does (#2669), review follow-ups for getArgument, unreadable SQL cells and wide decimals (#2671) on main at b76c42d2; IP functions name the CIDR block they need when they refuse an argument (#2689) on main at a13d0a0f; Snowflake: 119 more functions checked against documented values (#2771) on main at 58a112e4; Databricks: the last 24 functions checked against the SQL reference (#2844); Snowflake: 85 more functions checked (#2852) on main at 80cebf61; Parity follow-ups (#2858), Snowflake ARRAY and OBJECT columns and casts (#2860), Databricks try_divide of decimals and decimal sum overflow (#2896) on main at 8838a247; Snowflake statements: MERGE duplicates, VARIANT, PIVOT names and variables (#2920), POSITION and LPAD edges (#2960); Databricks SQL table statements (#2930, #2959) on main at 7be2906d; Snowflake functions: value checks, ARRAY_INSERT, SAMPLE (#3015) and eight documented edge rules (#3020); Databricks table statements: generated columns, identity check, sequence cleanup (#2994) on main at ad1ac4cf; Databricks SQL statements (#3018) and notebook magics (#3047, WR-311) answer as documented or are refused by name; Snowflake ARRAY and VARIANT show as JSON (#3048, WR-312) on main at 1719d5db; Snowflake SQL statements answer as documented or are refused by name (#3065, WR-313); dbutils answers as the Databricks reference documents and notebook output redacts secret values (#3106, WR-315) on main at 75bf5b39; Snowflake TO_TIMESTAMP_NTZ and TO_TIMESTAMP of a column answer by the value's type (#3133) on main at bdb6f251; Unity Catalog names in Databricks SQL cells on this PC: three-part names, USE CATALOG/SCHEMA and current_schema() (#3163, WR-316) on main at 293fb38d; Databricks and Snowflake functions marked Differs fixed, refused by name or kept with a reason (#3266, WR-318/WR-319) on main at a73ebb71; Databricks Asset Bundle check on this PC (#3285, WR-321, Preview); Snowflake result columns in upper case, TIMESTAMP_TZ writes and TYPEOF (#3316); nested Snowflake functions translate in linear size (#3324) on main at 84a36dd6; Unity Catalog volumes on this PC with a Volumes screen (#3323, Preview); Snowflake $1, $2 positional columns and OBJECT_CONSTRUCT (#3331); CASE, coalesce and UNION take the source dialect's result type and T-SQL RANGE with an offset is refused (#3188, WR-255, WR-259) on main at b4bc548d; T-SQL translator sweep (#3339, WR-274); Volumes Size column colour fix (#3337) on main at 9ea9dfde; Substring edges and sub-second timestamps match T-SQL, Spark and Snowflake (#3238) on main at 046f9d3e; UC Volumes link deletes are all or nothing (#3388); NULLs in T-SQL date and text functions give NULL (#3377, WR-270); Snowflake mixed arrays, CURRENT_TIME(p) and by-name refusals (#3366) on main at 3b422564; Snowflake ARRAY or VARIANT columns whose names differ only in case show as JSON (#3219) on main at f679a9ca; Nested Snowflake arrays kept as written (#3430); Snowflake numbers as text and text as numbers (#3429, WR-272); Lakeflow pipeline settings, datasets and flows checked in Databricks bundles on this PC (#3422, WR-322) on main at 26c78c04; T-SQL integer sizes, text + NULL and built-ins refused by name (#3440, WR-276) on main at c8511f1b; Databricks SQL time_from_seconds no longer overflows (#3469, WR-323); UC Volumes on this PC tested for failed reads, refused downloads and failed or cut-short uploads (#3468) on main at e034465c; Databricks bundles warn about unknown keys in clusters and dashboards on this PC (#3490) on main at ba0bcac7; Snowflake SQL regex constructs RE2 reads differently are named and refused (#3489, #3519, WR-324, WR-326); integers widened before multiplying in three translators (#3498, WR-325) on main at ef315da8; Databricks SQL aes_encrypt, aes_decrypt, try_aes_decrypt, zstd and vector_sum/avg run as in Databricks (#3556, WR-330); session functions refused by name (#3533, WR-327); Snowflake functions marked Differs or Not checked get value checks or are refused by name (#3544, #3545, WR-328, WR-329); RE2 {,} refused (#3531) on main at e19d5e2d; Snowflake REDUCE, GET_IGNORE_CASE, MAP_INSERT, ARRAY_UNION_AGG, PARSE_URL, PARSE_IP and DECOMPRESS_* run as in Snowflake (#3557, #3568, WR-331, WR-333); ARRAY_UNION_AGG in linear time (#3567, WR-332) on main at d5980e9d; Snowflake compares VARIANT values by value (#3575, WR-334a); Databricks no longer orders a VARIANT by name (#3573, WR-335) on main at 9ef36fe6; VARIANT semantics: Snowflake ORDER BY sorts by value and FLATTEN's VALUE is a VARIANT, empty ARRAY_AGG is an empty array (#3580, #3585, #3590, WR-334b, WR-337, WR-340); Databricks refuses grouping, comparing or lambda-comparing a VARIANT by name, and a path on a STRING is a STRING (#3579, #3582, #3587, #3592, WR-336, WR-338, WR-339, WR-341) on main at be20c203; Databricks stops by name on a set, ordering, or array, struct or map of VARIANTs, and a column declared VARIANT is treated as one by every stop (#3594, #3602, #3607, #3610, WR-342, WR-343, WR-345, WR-346); a typed column's VARIANT stop is removed so DuckDB 2 decorrelates EXISTS (#3596, WR-344) on main at aa25ca38; Databricks VARIANT passed on by a lambda, aggregate or window stops by name (#3620, WR-347, WR-349) on main at afdd92f3; Databricks lambda variables with reserved prefixes stop by name (#3669, WR-351) on main at d126dc08; SQL translator sweeps WR-275, WR-277, WR-279: T-SQL date text and datetime arithmetic, Snowflake text to BOOLEAN, epoch date parts, INT as NUMBER(38, 0), MONTHS_BETWEEN and NULLs in LISTAGG (#3644, #3647, #3711); reverse() of an array in Databricks and Spark SQL cells (#3659, WR-348) on main at 5d5a87c0; SQL translator sweep WR-281: T-SQL window functions, aggregates, TOP and OFFSET/FETCH (#3729) on main at 40082b8f
- **Inventory features:** [FEAT-EXT-05](FEATURE_INVENTORY.md#feat-ext-05), [FEAT-SQL-03](FEATURE_INVENTORY.md#feat-sql-03)
- **Dependencies:** none
- **Owner:** Fabric and Databricks unified development (KUDP-01, KUDP-02, KUDP-05, KUDP-06)
- **Pull requests:** [#1056](https://github.com/KratosDataGod/KratosForge/pull/1056), [#1078](https://github.com/KratosDataGod/KratosForge/pull/1078), [#1115](https://github.com/KratosDataGod/KratosForge/pull/1115), [#1118](https://github.com/KratosDataGod/KratosForge/pull/1118), [#1124](https://github.com/KratosDataGod/KratosForge/pull/1124), [#1125](https://github.com/KratosDataGod/KratosForge/pull/1125), [#1142](https://github.com/KratosDataGod/KratosForge/pull/1142), [#1180](https://github.com/KratosDataGod/KratosForge/pull/1180), [#1183](https://github.com/KratosDataGod/KratosForge/pull/1183), [#1191](https://github.com/KratosDataGod/KratosForge/pull/1191), [#1201](https://github.com/KratosDataGod/KratosForge/pull/1201), [#1202](https://github.com/KratosDataGod/KratosForge/pull/1202), [#1228](https://github.com/KratosDataGod/KratosForge/pull/1228), [#1238](https://github.com/KratosDataGod/KratosForge/pull/1238), [#1263](https://github.com/KratosDataGod/KratosForge/pull/1263), [#1271](https://github.com/KratosDataGod/KratosForge/pull/1271), [#1276](https://github.com/KratosDataGod/KratosForge/pull/1276), [#1277](https://github.com/KratosDataGod/KratosForge/pull/1277), [#1279](https://github.com/KratosDataGod/KratosForge/pull/1279), [#1292](https://github.com/KratosDataGod/KratosForge/pull/1292), [#1323](https://github.com/KratosDataGod/KratosForge/pull/1323), [#1329](https://github.com/KratosDataGod/KratosForge/pull/1329), [#1380](https://github.com/KratosDataGod/KratosForge/pull/1380), [#1388](https://github.com/KratosDataGod/KratosForge/pull/1388), [#1400](https://github.com/KratosDataGod/KratosForge/pull/1400), [#1412](https://github.com/KratosDataGod/KratosForge/pull/1412), [#1415](https://github.com/KratosDataGod/KratosForge/pull/1415), [#1420](https://github.com/KratosDataGod/KratosForge/pull/1420), [#1439](https://github.com/KratosDataGod/KratosForge/pull/1439), [#1450](https://github.com/KratosDataGod/KratosForge/pull/1450), [#1484](https://github.com/KratosDataGod/KratosForge/pull/1484), [#1485](https://github.com/KratosDataGod/KratosForge/pull/1485), [#1486](https://github.com/KratosDataGod/KratosForge/pull/1486), [#1488](https://github.com/KratosDataGod/KratosForge/pull/1488), [#1491](https://github.com/KratosDataGod/KratosForge/pull/1491), [#1495](https://github.com/KratosDataGod/KratosForge/pull/1495), [#1496](https://github.com/KratosDataGod/KratosForge/pull/1496), [#1497](https://github.com/KratosDataGod/KratosForge/pull/1497), [#1505](https://github.com/KratosDataGod/KratosForge/pull/1505), [#1506](https://github.com/KratosDataGod/KratosForge/pull/1506), [#1517](https://github.com/KratosDataGod/KratosForge/pull/1517), [#1518](https://github.com/KratosDataGod/KratosForge/pull/1518), [#1528](https://github.com/KratosDataGod/KratosForge/pull/1528), [#1531](https://github.com/KratosDataGod/KratosForge/pull/1531), [#1562](https://github.com/KratosDataGod/KratosForge/pull/1562), [#1566](https://github.com/KratosDataGod/KratosForge/pull/1566), [#1579](https://github.com/KratosDataGod/KratosForge/pull/1579), [#1587](https://github.com/KratosDataGod/KratosForge/pull/1587), [#1601](https://github.com/KratosDataGod/KratosForge/pull/1601), [#1607](https://github.com/KratosDataGod/KratosForge/pull/1607), [#1609](https://github.com/KratosDataGod/KratosForge/pull/1609), [#1625](https://github.com/KratosDataGod/KratosForge/pull/1625), [#1626](https://github.com/KratosDataGod/KratosForge/pull/1626), [#1643](https://github.com/KratosDataGod/KratosForge/pull/1643), [#1648](https://github.com/KratosDataGod/KratosForge/pull/1648), [#1649](https://github.com/KratosDataGod/KratosForge/pull/1649), [#1720](https://github.com/KratosDataGod/KratosForge/pull/1720), [#1738](https://github.com/KratosDataGod/KratosForge/pull/1738), [#1741](https://github.com/KratosDataGod/KratosForge/pull/1741), [#1742](https://github.com/KratosDataGod/KratosForge/pull/1742), [#1746](https://github.com/KratosDataGod/KratosForge/pull/1746), [#1747](https://github.com/KratosDataGod/KratosForge/pull/1747), [#1760](https://github.com/KratosDataGod/KratosForge/pull/1760), [#1816](https://github.com/KratosDataGod/KratosForge/pull/1816), [#1863](https://github.com/KratosDataGod/KratosForge/pull/1863), [#1864](https://github.com/KratosDataGod/KratosForge/pull/1864), [#1929](https://github.com/KratosDataGod/KratosForge/pull/1929), [#1933](https://github.com/KratosDataGod/KratosForge/pull/1933), [#1934](https://github.com/KratosDataGod/KratosForge/pull/1934), [#1938](https://github.com/KratosDataGod/KratosForge/pull/1938), [#2011](https://github.com/KratosDataGod/KratosForge/pull/2011), [#2150](https://github.com/KratosDataGod/KratosForge/pull/2150), [#2174](https://github.com/KratosDataGod/KratosForge/pull/2174), [#2189](https://github.com/KratosDataGod/KratosForge/pull/2189), [#2193](https://github.com/KratosDataGod/KratosForge/pull/2193), [#2221](https://github.com/KratosDataGod/KratosForge/pull/2221), [#2224](https://github.com/KratosDataGod/KratosForge/pull/2224), [#2227](https://github.com/KratosDataGod/KratosForge/pull/2227), [#2232](https://github.com/KratosDataGod/KratosForge/pull/2232), [#2234](https://github.com/KratosDataGod/KratosForge/pull/2234), [#2243](https://github.com/KratosDataGod/KratosForge/pull/2243), [#2255](https://github.com/KratosDataGod/KratosForge/pull/2255), [#2263](https://github.com/KratosDataGod/KratosForge/pull/2263), [#2276](https://github.com/KratosDataGod/KratosForge/pull/2276), [#2278](https://github.com/KratosDataGod/KratosForge/pull/2278), [#2293](https://github.com/KratosDataGod/KratosForge/pull/2293), [#2332](https://github.com/KratosDataGod/KratosForge/pull/2332), [#2338](https://github.com/KratosDataGod/KratosForge/pull/2338), [#2665](https://github.com/KratosDataGod/KratosForge/pull/2665), [#2666](https://github.com/KratosDataGod/KratosForge/pull/2666), [#2669](https://github.com/KratosDataGod/KratosForge/pull/2669), [#2671](https://github.com/KratosDataGod/KratosForge/pull/2671), [#2689](https://github.com/KratosDataGod/KratosForge/pull/2689), [#2771](https://github.com/KratosDataGod/KratosForge/pull/2771), [#2844](https://github.com/KratosDataGod/KratosForge/pull/2844), [#2852](https://github.com/KratosDataGod/KratosForge/pull/2852), [#2858](https://github.com/KratosDataGod/KratosForge/pull/2858), [#2860](https://github.com/KratosDataGod/KratosForge/pull/2860), [#2896](https://github.com/KratosDataGod/KratosForge/pull/2896), [#2920](https://github.com/KratosDataGod/KratosForge/pull/2920), [#2930](https://github.com/KratosDataGod/KratosForge/pull/2930), [#2959](https://github.com/KratosDataGod/KratosForge/pull/2959), [#2960](https://github.com/KratosDataGod/KratosForge/pull/2960), [#2994](https://github.com/KratosDataGod/KratosForge/pull/2994), [#3015](https://github.com/KratosDataGod/KratosForge/pull/3015), [#3018](https://github.com/KratosDataGod/KratosForge/pull/3018), [#3020](https://github.com/KratosDataGod/KratosForge/pull/3020), [#3047](https://github.com/KratosDataGod/KratosForge/pull/3047), [#3048](https://github.com/KratosDataGod/KratosForge/pull/3048), [#3065](https://github.com/KratosDataGod/KratosForge/pull/3065), [#3106](https://github.com/KratosDataGod/KratosForge/pull/3106), [#3133](https://github.com/KratosDataGod/KratosForge/pull/3133), [#3163](https://github.com/KratosDataGod/KratosForge/pull/3163), [#3188](https://github.com/KratosDataGod/KratosForge/pull/3188), [#3219](https://github.com/KratosDataGod/KratosForge/pull/3219), [#3238](https://github.com/KratosDataGod/KratosForge/pull/3238), [#3266](https://github.com/KratosDataGod/KratosForge/pull/3266), [#3285](https://github.com/KratosDataGod/KratosForge/pull/3285), [#3316](https://github.com/KratosDataGod/KratosForge/pull/3316), [#3323](https://github.com/KratosDataGod/KratosForge/pull/3323), [#3324](https://github.com/KratosDataGod/KratosForge/pull/3324), [#3331](https://github.com/KratosDataGod/KratosForge/pull/3331), [#3337](https://github.com/KratosDataGod/KratosForge/pull/3337), [#3339](https://github.com/KratosDataGod/KratosForge/pull/3339), [#3366](https://github.com/KratosDataGod/KratosForge/pull/3366), [#3377](https://github.com/KratosDataGod/KratosForge/pull/3377), [#3388](https://github.com/KratosDataGod/KratosForge/pull/3388), [#3422](https://github.com/KratosDataGod/KratosForge/pull/3422), [#3429](https://github.com/KratosDataGod/KratosForge/pull/3429), [#3430](https://github.com/KratosDataGod/KratosForge/pull/3430), [#3440](https://github.com/KratosDataGod/KratosForge/pull/3440), [#3468](https://github.com/KratosDataGod/KratosForge/pull/3468), [#3469](https://github.com/KratosDataGod/KratosForge/pull/3469), [#3489](https://github.com/KratosDataGod/KratosForge/pull/3489), [#3490](https://github.com/KratosDataGod/KratosForge/pull/3490), [#3498](https://github.com/KratosDataGod/KratosForge/pull/3498), [#3519](https://github.com/KratosDataGod/KratosForge/pull/3519), [#3531](https://github.com/KratosDataGod/KratosForge/pull/3531), [#3533](https://github.com/KratosDataGod/KratosForge/pull/3533), [#3544](https://github.com/KratosDataGod/KratosForge/pull/3544), [#3545](https://github.com/KratosDataGod/KratosForge/pull/3545), [#3556](https://github.com/KratosDataGod/KratosForge/pull/3556), [#3557](https://github.com/KratosDataGod/KratosForge/pull/3557), [#3567](https://github.com/KratosDataGod/KratosForge/pull/3567), [#3568](https://github.com/KratosDataGod/KratosForge/pull/3568), [#3573](https://github.com/KratosDataGod/KratosForge/pull/3573), [#3575](https://github.com/KratosDataGod/KratosForge/pull/3575), [#3579](https://github.com/KratosDataGod/KratosForge/pull/3579), [#3580](https://github.com/KratosDataGod/KratosForge/pull/3580), [#3582](https://github.com/KratosDataGod/KratosForge/pull/3582), [#3585](https://github.com/KratosDataGod/KratosForge/pull/3585), [#3587](https://github.com/KratosDataGod/KratosForge/pull/3587), [#3590](https://github.com/KratosDataGod/KratosForge/pull/3590), [#3592](https://github.com/KratosDataGod/KratosForge/pull/3592), [#3594](https://github.com/KratosDataGod/KratosForge/pull/3594), [#3596](https://github.com/KratosDataGod/KratosForge/pull/3596), [#3602](https://github.com/KratosDataGod/KratosForge/pull/3602), [#3607](https://github.com/KratosDataGod/KratosForge/pull/3607), [#3610](https://github.com/KratosDataGod/KratosForge/pull/3610), [#3620](https://github.com/KratosDataGod/KratosForge/pull/3620), [#3644](https://github.com/KratosDataGod/KratosForge/pull/3644), [#3647](https://github.com/KratosDataGod/KratosForge/pull/3647), [#3659](https://github.com/KratosDataGod/KratosForge/pull/3659), [#3669](https://github.com/KratosDataGod/KratosForge/pull/3669), [#3711](https://github.com/KratosDataGod/KratosForge/pull/3711), [#3729](https://github.com/KratosDataGod/KratosForge/pull/3729)
- **Acceptance criteria:**
    - KUDP-01: one contract check every engine adapter passes; an adapter that overclaims fails it, and a new adapter without a check run fails the coverage test
    - KUDP-02: a platform's support level can't exceed its evidence, the docs table equals the code, and Fabric verified shows level 2
    - KUDP-05: a static SQL portability report per statement, with reasons, that never rewrites the user's SQL
    - KUDP-06: one query compared on two engines finds a planted difference, and a remote side runs only after its copy confirm

### PB-140

**Three-platform parity: Fabric, Databricks and Snowflake** · P3 (score 1.14) · XL · confidence Low · In progress

- **Problem:** Fabric, Databricks and Snowflake support grew feature by feature, so there's no one scored view of what each platform can do, how it's verified and what's missing.
- **Proposed capability:** Owned and specified by the three-platform parity program (docs/product/platform-parity-assessment.md and platform-parity-backlog.md: PAR-001 to PAR-005, SF-001 onwards, DBX-001 onwards, FAB-001 onwards; Chris's master prompt 2026-11-19); not restated here. It extends the parity registry (sidecar/fabric_desktop/parity.py, docs/parity.md) rather than adding a second one. Local runtime parity on this PC stays with the Databricks and Snowflake parity work under PB-120.
- **Current-state evidence:** Phase 0: assessment, scored backlog and a plan per parity area, with registry plan metadata on the parity page (#3112, PAR-001); Snowflake key-pair and PAT sign-in and a connection check through the SQL API (#3113, SF-001, SF-002, Preview) on main at bdb6f251; Parity page: Snowflake sign-in's cloud API is Partial now that the connection check is on main (#3141) on main at ea988e99; Read-only Snowflake SQL warehouse engine (#3172, SF-003, Preview) on main at 0fdeb4d7; Parity cases, a local runner and run records (#3171, PAR-002) on main at 293fb38d; 21 more parity cases, including cases that expect an error (#3245, PAR-002) on main at 7b43ff88; Snowflake object listing and query history (#3215, SF-004, SF-005; engine only, Preview); Snowpark API compatibility check and Snowpark on this PC, simulated (#3371, SF-007, Preview) on main at 3b422564; Snowflake warehouse credits (#3390, SF-006, engine only, Preview) on main at f679a9ca; One connection check result for Fabric, Databricks and Snowflake (#3423, PAR-003, engine only, Preview) on main at 26c78c04; Snowflake tasks, streams and dynamic tables checked on this PC (#3418, SF-008, validation only, Preview) on main at c8511f1b; Parity cases run read-only on Snowflake and Databricks SQL warehouses (#3479, PAR-002, Preview, tested against fakes); Snowflake stages, file formats and COPY INTO checked on this PC (#3476, SF-009, Preview); Snowflake screens in Workspaces, Monitor and Optimize > Cost (#3471, Preview) on main at e034465c; One registry answer for where an action can run (#3493, PAR-005, library only) on main at ba0bcac7; Settings > Platform parity (#3532, PAR-004, Preview, from the approved mockup); Unity Catalog objects listed read-only (#3499, DBX-002, engine side); Databricks jobs validated, created paused and started (#3513, DBX-003, engine side, Preview) on main at ef315da8; Settings > Connections > Check (#3537, PAR-003, Preview, from the approved mockup); Workspaces > Databricks > Catalog (#3543, DBX-002, Preview); clusters and SQL warehouses listed with a Databricks Connect verdict (#3515, DBX-005, engine side, read only); Platform parity Preview-exit tests for an unreadable matrix, focus and narrow windows (#3540) and follow-ups (#3547) on main at e19d5e2d; Keyboard focus on Check and the Catalog tree, with announced evidence (#3563, Preview-exit gaps) on main at d5980e9d; DBX-004 Lakeflow pipeline update, engine side, Preview (#3634); DBX-005 Workspaces > Databricks > Compute, read only, Preview (#3651) on main at d126dc08; SF-008: a long CREATE TASK header keeps its scripting block in one statement (#3687) on main at 5d5a87c0
- **Inventory features:** [FEAT-EXT-05](FEATURE_INVENTORY.md#feat-ext-05)
- **Dependencies:** none
- **Owner:** Three-platform parity (PAR-001..005, SF-001.., DBX-001..)
- **Merged duplicates:** Extends PB-120 (platform support levels and one engine contract); split agreed with the Databricks parity work 2026-11-19
- **Pull requests:** [#3112](https://github.com/KratosDataGod/KratosForge/pull/3112), [#3113](https://github.com/KratosDataGod/KratosForge/pull/3113), [#3141](https://github.com/KratosDataGod/KratosForge/pull/3141), [#3171](https://github.com/KratosDataGod/KratosForge/pull/3171), [#3172](https://github.com/KratosDataGod/KratosForge/pull/3172), [#3215](https://github.com/KratosDataGod/KratosForge/pull/3215), [#3245](https://github.com/KratosDataGod/KratosForge/pull/3245), [#3371](https://github.com/KratosDataGod/KratosForge/pull/3371), [#3390](https://github.com/KratosDataGod/KratosForge/pull/3390), [#3418](https://github.com/KratosDataGod/KratosForge/pull/3418), [#3423](https://github.com/KratosDataGod/KratosForge/pull/3423), [#3471](https://github.com/KratosDataGod/KratosForge/pull/3471), [#3476](https://github.com/KratosDataGod/KratosForge/pull/3476), [#3479](https://github.com/KratosDataGod/KratosForge/pull/3479), [#3493](https://github.com/KratosDataGod/KratosForge/pull/3493), [#3499](https://github.com/KratosDataGod/KratosForge/pull/3499), [#3513](https://github.com/KratosDataGod/KratosForge/pull/3513), [#3515](https://github.com/KratosDataGod/KratosForge/pull/3515), [#3532](https://github.com/KratosDataGod/KratosForge/pull/3532), [#3537](https://github.com/KratosDataGod/KratosForge/pull/3537), [#3540](https://github.com/KratosDataGod/KratosForge/pull/3540), [#3543](https://github.com/KratosDataGod/KratosForge/pull/3543), [#3547](https://github.com/KratosDataGod/KratosForge/pull/3547), [#3563](https://github.com/KratosDataGod/KratosForge/pull/3563), [#3634](https://github.com/KratosDataGod/KratosForge/pull/3634), [#3651](https://github.com/KratosDataGod/KratosForge/pull/3651), [#3687](https://github.com/KratosDataGod/KratosForge/pull/3687)
- **Acceptance criteria:**
    - As defined in docs/product/platform-parity-backlog.md
    - Live checks only with a typed 'yes, run it' (DBX-001 and the SF live checks); the parity view only after an approved mockup (PAR-004)

### PB-141

**Mobile companion PoC: see and run local work from a phone** · P3 (score 1.1) · L · confidence Low · In progress

- **Problem:** When away from the PC there is no way to see what is running, what failed, or to start a known job.
- **Proposed capability:** Owned and specified by the mobile companion program (docs/product/mobile-companion-plan.md, -decisions.md, -security.md, -ux.md and -backlog.md: MC-001 onwards); not restated here. The product owner approved the $0 PoC build by card on 2026-11-28; any cloud relay or other cost still needs his go.
- **Current-state evidence:** Architecture evaluation, ADRs, UX spec, security design and stories (#3194, docs only); MC-001 read-only run feed over the existing run types (#3408, engine only) on main at 26c78c04; PoC merged behind the developer flag: pairing, LAN listener, phone clients, relay, PC page and phone screens (#3491); no cloud resources on main at ef315da8; Relay: bounded frames, a queue per phone, LAN-only PoC host (#3629) on main at d126dc08; Listener and relay rate tables stay bounded (#3683) on main at 5d5a87c0
- **Inventory features:** [FEAT-EXT-07](FEATURE_INVENTORY.md#feat-ext-07)
- **Dependencies:** none
- **Owner:** Mobile companion (MC-001..)
- **Pull requests:** [#3194](https://github.com/KratosDataGod/KratosForge/pull/3194), [#3408](https://github.com/KratosDataGod/KratosForge/pull/3408), [#3491](https://github.com/KratosDataGod/KratosForge/pull/3491), [#3629](https://github.com/KratosDataGod/KratosForge/pull/3629), [#3683](https://github.com/KratosDataGod/KratosForge/pull/3683)
- **Acceptance criteria:**
    - As defined in docs/product/mobile-companion-backlog.md for the PoC stories
    - No cloud resources or spend without the product owner's go
    - New phone screens follow the approved UX spec

## Security and Enterprise Readiness

| Id | Item | Priority | Owner | Effort | State |
| --- | --- | --- | --- | --- | --- |
| [PB-001](#pb-001) | Sign the app and engine | P0 | Enterprise readiness | S | Proposed |
| [PB-005](#pb-005) | Encrypt the token cache | P1 | Enterprise readiness | S | Accepted |
| [PB-006](#pb-006) | Content Security Policy for the main window | P1 | Enterprise readiness | M | Accepted |
| [PB-007](#pb-007) | Audit trail of runs and changes | P1 | Enterprise readiness | M | Accepted |
| [PB-008](#pb-008) | Keep the embedded Fabric view on Fabric hosts | P1 | Enterprise readiness | S | Accepted |
| [PB-009](#pb-009) | Local data retention | P1 | Enterprise readiness | S | Accepted |
| [PB-010](#pb-010) | Security and network docs match the shipped app | P1 | Codebase audit and hardening | S | Accepted |
| [PB-061](#pb-061) | Missing policy keys | P2 | Enterprise readiness | M | Accepted |
| [PB-063](#pb-063) | Assistive technology audit | P1 | Enterprise readiness | M | In progress |
| [PB-065](#pb-065) | Separation of duties by signed-in identity | P2 | Enterprise readiness | S | Accepted |
| [PB-101](#pb-101) | Codebase audit and hardening program | P0 | Codebase audit and hardening | XL | In progress |
| [PB-124](#pb-124) | Enterprise audit remediation (EA backlog) | P0 | Enterprise readiness | L | In progress |
| [PB-131](#pb-131) | Let people remove Academy's runtime access grants | P1 | Academy | S | Accepted |

### PB-001

**Sign the app and engine** · P0 (score 2.48) · S · confidence High · Proposed

- **Problem:** Unsigned binaries are blocked by Smart App Control and WDAC on many PCs, so the engine doesn't start.
- **Proposed capability:** Azure Trusted Signing in the release workflow for the exe and engine binaries.
- **Current-state evidence:** ci.yml signs only when Trusted Signing secrets exist; PR #28 blocked
- **Inventory features:** [FEAT-SEC-01](FEATURE_INVENTORY.md#feat-sec-01), [FEAT-SHL-09](FEATURE_INVENTORY.md#feat-shl-09)
- **Dependencies:** Chris creates the Azure Trusted Signing account (D-C3), Overlaps HD-021 enforce signing (waits on Chris, D-C3) (Codebase audit and hardening backlog, PB-101)
- **Owner:** Enterprise readiness (FD-103, FD-104)
- **Mandatory (blocker):** Without signing the app does not run on many managed PCs; the launch audience is about 5,000 people.
- **Pull requests:** [#28](https://github.com/KratosDataGod/KratosForge/pull/28)
- **Acceptance criteria:**
    - Released exe and engine DLLs carry a valid signature
    - A Smart App Control PC starts the engine

### PB-005

**Encrypt the token cache** · P1 (score 1.96) · S · confidence High · Accepted

- **Problem:** The MSAL token cache is a plain file on Windows.
- **Proposed capability:** DPAPI-protected cache through msal-extensions.
- **Current-state evidence:** auth.py writes a plain cache file; PR #593 encrypts the cache with DPAPI (HD-013); merged and promoted to Stable 3633b4a; acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): kept In review (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4): Quality's blocking finding is still open. A small fix PR (lock and merge on save) would let this go to Accept with limits.; acceptance batch 2 of 2026-10-29 (product-management/in-review-acceptance-batch-2.html): kept In review (Chris chose 'Accept all as recommended' on the decision card, 2026-10-30, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpKnZygxfq5AA9Hd5e1zTC9b): Needs a small fix PR (lock and merge on save).; Review finding 1 fixed: the sign-in cache is changed under a lock on the file's latest contents (#1554), flushed to disk before it is swapped in (#1590), and sign-out says so when the file can't be changed (#1557) on main at 32cbd98f; Re-review of criterion 2 in docs/product/reviews/PB-005-593.md (2026-11-02): met (#1554, #1590, #1557); recommend Accept with Documented Limitations, since criterion 1 still waits on the product owner's Windows check; Re-review in docs/product/reviews/PB-005-593.md: Accepted with Documented Limitations (Chris chose 'Accept both as recommended' on the decision card, 2026-11-02, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpM5rfV2KseWoz8TKdhyNGeZ); limitations: criterion 1 and the Windows file-lock behaviour aren't checked on Windows (the product owner's check with a second Windows account is still to do), and the plain cache from before encryption isn't wiped
- **Inventory features:** [FEAT-AUTH-03](FEATURE_INVENTORY.md#feat-auth-03)
- **Dependencies:** Decision D-C2, Overlaps HD-013 DPAPI token cache (waits on Chris, D-C2) (Codebase audit and hardening backlog, PB-101)
- **Owner:** Enterprise readiness (FD-131b)
- **Mandatory (required):** Refresh tokens on disk unencrypted are a security finding any enterprise review will raise.
- **Pull requests:** [#593](https://github.com/KratosDataGod/KratosForge/pull/593), [#1554](https://github.com/KratosDataGod/KratosForge/pull/1554), [#1557](https://github.com/KratosDataGod/KratosForge/pull/1557), [#1590](https://github.com/KratosDataGod/KratosForge/pull/1590)
- **Acceptance criteria:**
    - The cache is unreadable to another Windows user
    - Scheduled runs and the app share it safely

### PB-006

**Content Security Policy for the main window** · P1 (score 1.47) · M · confidence Medium · Accepted

- **Problem:** The main webview runs with csp: null and the Tauri global, so escaping is the only defense against injected HTML.
- **Proposed capability:** Move notebook HTML output to another origin, then set a CSP.
- **Current-state evidence:** tauri.conf.json csp: null, withGlobalTauri: true; Implementation review docs/product/reviews/PB-006-250.md: Accepted with Documented Limitations (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4); limitations: No committed test renders HTML output and proves the frame can't reach the app. Windows check still to do.
- **Inventory features:** [FEAT-SEC-02](FEATURE_INVENTORY.md#feat-sec-02)
- **Dependencies:** Overlaps HD-020 Content Security Policy (Codebase audit and hardening backlog, PB-101)
- **Owner:** Enterprise readiness (FD-102b)
- **Mandatory (required):** Defense in depth for a webview that renders user and notebook content.
- **Pull requests:** [#250](https://github.com/KratosDataGod/KratosForge/pull/250), [#445](https://github.com/KratosDataGod/KratosForge/pull/445)
- **Acceptance criteria:**
    - A CSP is set and the UI test suite passes
    - Notebook HTML output can't call Tauri commands

### PB-007

**Audit trail of runs and changes** · P1 (score 2.08) · M · confidence High · Accepted

- **Problem:** Nothing records who ran or changed what in a tamper-evident way.
- **Proposed capability:** Hash-chained audit lines, built in PR #89.
- **Current-state evidence:** PR #89 merged; awaiting implementation review; No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted with Documented Limitations (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4); limitations: Proof receipts have no list screen.
- **Inventory features:** [FEAT-ADM-02](FEATURE_INVENTORY.md#feat-adm-02), [FEAT-PRV-03](FEATURE_INVENTORY.md#feat-prv-03)
- **Dependencies:** Overlaps HD-007 log redaction before JSON encoding (P0); HD-017 audit chain across processes (Codebase audit and hardening backlog, PB-101)
- **Owner:** Enterprise readiness (FD-125)
- **Mandatory (required):** Enterprise compliance needs an audit record of changes to shared data.
- **Pull requests:** [#89](https://github.com/KratosDataGod/KratosForge/pull/89)
- **Acceptance criteria:**
    - As defined in FD-125
    - Accepted through the implementation review

### PB-008

**Keep the embedded Fabric view on Fabric hosts** · P1 (score 1.84) · S · confidence Medium · Accepted

- **Problem:** The embedded view's allow-list accepts any *.microsoft.com and *.live.com page.
- **Proposed capability:** Navigation limited to Fabric, Power BI and sign-in hosts; others open in the browser.
- **Current-state evidence:** main.rs fabric_view host check (code reading); The Fabric view opens only Fabric and sign-in hosts (SH-12, #259; #455); readiness gate 1 lists SH-12 closed; Implementation review docs/product/reviews/PB-008-455.md: Accepted with Documented Limitations (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4); limitations: Only top-level pages and pop-ups are filtered. A refused link does nothing visible.
- **Inventory features:** [FEAT-FAB-05](FEATURE_INVENTORY.md#feat-fab-05)
- **Dependencies:** [PB-071](#pb-071), Overlaps HD-027 Fabric view navigation filter (Codebase audit and hardening backlog, PB-101)
- **Owner:** Enterprise readiness (FD-102)
- **Mandatory (required):** The embedded view holds saved Fabric sign-in cookies.
- **Pull requests:** [#259](https://github.com/KratosDataGod/KratosForge/pull/259), [#455](https://github.com/KratosDataGod/KratosForge/pull/455)
- **Acceptance criteria:**
    - A link to another Microsoft site opens outside the app
    - Covered by a Rust test run in CI

### PB-009

**Local data retention** · P1 (score 1.72) · S · confidence High · Accepted

- **Problem:** Copies of lakehouse data stay on PCs indefinitely.
- **Proposed capability:** Built in PR #95 (FD-131b).
- **Current-state evidence:** PR #95 merged; awaiting implementation review; No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4)
- **Inventory features:** [FEAT-ADM-05](FEATURE_INVENTORY.md#feat-adm-05)
- **Dependencies:** none
- **Owner:** Enterprise readiness (FD-131b)
- **Mandatory (required):** Sensitive data protection policy needs bounded local copies.
- **Pull requests:** [#95](https://github.com/KratosDataGod/KratosForge/pull/95)
- **Acceptance criteria:**
    - As defined in FD-131b
    - A dry run deletes nothing

### PB-010

**Security and network docs match the shipped app** · P1 (score 2.2) · S · confidence High · Accepted

- **Problem:** docs/security.md says there is no redaction, scanning, SBOM or provenance (all exist); enterprise-install.md's host list omits hosts the app calls and misattributes one.
- **Proposed capability:** Corrected security and network documentation that IT can rely on.
- **Current-state evidence:** docs/security.md:41; ci.yml audit and SBOM jobs; docs/enterprise-install.md hosts table; security.md and enterprise-install.md corrected (#917); #925 closed as a duplicate; a test for the host list is #959 on main at b19b7456; A test keeps the firewall host list in step with the code (#1047, issue #959) on main at 188d5a93; No implementation review; checked against product data and main in acceptance batch 2 of 2026-10-29 (product-management/in-review-acceptance-batch-2.html): Accepted (Chris chose 'Accept all as recommended' on the decision card, 2026-10-30, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpKnZygxfq5AA9Hd5e1zTC9b)
- **Inventory features:** [FEAT-SEC-03](FEATURE_INVENTORY.md#feat-sec-03), [FEAT-SHL-02](FEATURE_INVENTORY.md#feat-shl-02)
- **Dependencies:** Overlaps HD-009 correct false statements in the security docs (P0) (Codebase audit and hardening backlog, PB-101)
- **Owner:** Codebase audit and hardening (HD-009)
- **Mandatory (required):** Security reviewers and firewall teams act on these documents; wrong docs block or mislead deployment.
- **Pull requests:** [#917](https://github.com/KratosDataGod/KratosForge/pull/917), [#1047](https://github.com/KratosDataGod/KratosForge/pull/1047)
- **Story issues:** [#886](https://github.com/KratosDataGod/KratosForge/issues/886), [#925](https://github.com/KratosDataGod/KratosForge/issues/925), [#959](https://github.com/KratosDataGod/KratosForge/issues/959)
- **Implementation package:** [pr-ready/PB-010.md](pr-ready/PB-010.md)
- **Acceptance criteria:**
    - Every claim in security.md matches the code at the time of the PR
    - The hosts list matches every host in fabric_api.py, auth.py, updater.py and main.rs

### PB-061

**Missing policy keys** · P2 (score 1.96) · M · confidence High · Accepted

- **Problem:** Docs describe policy keys (allowed hosts, retention days, telemetry, three-value allowed compute) the app doesn't read.
- **Proposed capability:** Implement or remove each documented key.
- **Current-state evidence:** app_settings.py key list; docs/enterprise-install.md; The three remaining allow_ switches fail closed, and a test keeps every allow_ key in RESTRICTED (#1150) on main at 0c96c9ce. The policy keys FD-105 lists (approved endpoints, execution location, updates, retention, telemetry) are still to decide; Policy key docs match what the app reads, and a test keeps them in step (#2569) on main at 6cab0dc3; The product owner settled the open policy-key decisions on 2026-11-13: no general allowed_hosts filter and no "Fabric only" compute key (IT keeps the per-feature keys and the proxy host list); ui_color_mode gets applied through the platform skins work after a mockup. Still to land before review: ui_color_mode applied, and the audit and receipt retention keys with #2258 and #2305, which wait on the product owner's go; ui_color_mode applied: Settings > Appearance > Color mode, and IT can set it for everyone (#2585, Preview); audit trail and run receipt time limits, off by default (#2305); a choice set by policy stays readable (#2577) on main at af7d786b. Left: the Group Policy templates (#2258); Group Policy ADMX templates generated from the policy schema, and the app reads them from HKLM (#2258, with the product owner's typed go 2026-11-17 20:53Z) on main at 7be2906d. This was the last open key; the item is ready for its implementation review; Implementation review docs/product/reviews/PB-061-policy-keys.md recommends Accept with documented limitations: every FD-105 gap is implemented or closed by the product owner's 2026-11-13 decision; 167 policy tests passed on main at 7be2906d; the Group Policy templates haven't been applied from a live domain or Intune; Accepted with documented limitations by the product owner: Chris chose 'Accept with limits' on the decision card, 2026-11-18 12:55 UTC (project message cmsg_018T4o2pQdpbLBNhHpgVNNGpW8w5WXN3RwyDgeWHebeYDZ). Limits: the Group Policy templates haven't been applied from a live domain or Intune, and the sign-in tenant key (#2419) joins LOOSENING when it lands; Guest accounts can sign in to the organization that invited them (#2419, Preview); sign_in_tenant is in LOOSENING in app_settings.py, so the limit recorded at acceptance is met on main at c8511f1b
- **Inventory features:** [FEAT-SHL-08](FEATURE_INVENTORY.md#feat-shl-08)
- **Dependencies:** Overlaps HD-010 policy fails closed; HD-057 ADMX policy (Codebase audit and hardening backlog, PB-101)
- **Owner:** Enterprise readiness (FD-105)
- **Pull requests:** [#1150](https://github.com/KratosDataGod/KratosForge/pull/1150), [#2258](https://github.com/KratosDataGod/KratosForge/pull/2258), [#2305](https://github.com/KratosDataGod/KratosForge/pull/2305), [#2419](https://github.com/KratosDataGod/KratosForge/pull/2419), [#2569](https://github.com/KratosDataGod/KratosForge/pull/2569), [#2577](https://github.com/KratosDataGod/KratosForge/pull/2577), [#2585](https://github.com/KratosDataGod/KratosForge/pull/2585)
- **Story issues:** [#960](https://github.com/KratosDataGod/KratosForge/issues/960)
- **Acceptance criteria:**
    - As defined in FD-105

### PB-063

**Assistive technology audit** · P1 (score 2.21) · M · confidence Medium · In progress

- **Problem:** Accessibility is checked statically only; no screen-reader or contrast audit is recorded.
- **Proposed capability:** A Narrator and keyboard audit on Windows with fixes.
- **Current-state evidence:** app/tests/ui.test.cjs static checks; Part 1 merged: automated axe-core, keyboard and focus audit of every page (#907); findings in #905 and #945; Narrator pass not done on main at b19b7456; The audit's findings fixed (#926), and every check axe can't decide has a verdict (#951) on main at 188d5a93; no Narrator pass on Windows yet; The automated audit covers Preview screens and common dialogs, and axe checks wait for animations to end (#1294, #1334, #1339) on main at b3c5b223; no Narrator pass on Windows yet; Keyboard-only pass over every rail page (#1690) and the How to choose dialog in the accessibility audit (#1640) on main at 9367abf7; Ctrl+= and Ctrl+- zoom the window and every page fits at 200% (#1717) on main at 5f8144f7; Axe cases for the dialogs people open most and a guard that fails when a new dialog has none (#1673, #1854, #1855, #1856, #1858, #1876); every rail page reflows at 320 px and stays whole at 200% (#1681) on main at a7631920; Axe runs on every dialog and the baseline is empty (#1878, #1884, #1886, #1888, #1890); a 20-minute Narrator checklist for the Windows pass (EA-030, #1930) on main at de881016; Screen readers: dialogs read their lead sentence, the command bar announces the chosen result, OneLake has a level 1 heading, and a page change moves focus to its heading (#1931, #1932, #1935, #1937); Narrator check on Windows still pending on main at c750da45; Accessibility at 200% zoom and in a Windows contrast theme (#2286) on main at 2bf8ea1b; Accessibility audit of Profile > Skill trees at 200% and in a contrast theme (#3364); the audit checks every tab of every rail page (#3378) on main at 3b422564; The accessibility audit opens every tab and sub-tab on every page (#3439); the Narrator checklist has one table per rail page with every tab (#3488, WR-511); the Windows Narrator pass itself is still open on main at ba0bcac7; Enter or Space on a tab keeps focus on it (#3504, WR-511) on main at ef315da8; Narrator checklist rows for Platform parity, Connections Check and Databricks Catalog (#3562) on main at d5980e9d; Narrator checklist rows checked against the accessibility tree, 10 rows automated, catalog tree names and Check announcement fixed (#3650, #3672, WR-656, WR-657); EA-030 still needs Chris's Narrator pass on main at d126dc08
- **Inventory features:** [FEAT-SHL-07](FEATURE_INVENTORY.md#feat-shl-07), [FEAT-SHL-04](FEATURE_INVENTORY.md#feat-shl-04)
- **Dependencies:** Overlaps UX-012 keyboard access for rows, menus and tabs (Enterprise readiness) (UX and simplicity backlog, PB-102), Overlaps HD-042..044 UI dialog, test and accessibility fixes (Codebase audit and hardening backlog, PB-101)
- **Owner:** Enterprise readiness (FD-139)
- **Mandatory (required):** Enterprise procurement often requires an accessibility conformance statement.
- **Pull requests:** [#907](https://github.com/KratosDataGod/KratosForge/pull/907), [#926](https://github.com/KratosDataGod/KratosForge/pull/926), [#951](https://github.com/KratosDataGod/KratosForge/pull/951), [#1294](https://github.com/KratosDataGod/KratosForge/pull/1294), [#1297](https://github.com/KratosDataGod/KratosForge/pull/1297), [#1334](https://github.com/KratosDataGod/KratosForge/pull/1334), [#1339](https://github.com/KratosDataGod/KratosForge/pull/1339), [#1640](https://github.com/KratosDataGod/KratosForge/pull/1640), [#1690](https://github.com/KratosDataGod/KratosForge/pull/1690), [#1717](https://github.com/KratosDataGod/KratosForge/pull/1717), [#1841](https://github.com/KratosDataGod/KratosForge/pull/1841), [#1854](https://github.com/KratosDataGod/KratosForge/pull/1854), [#1855](https://github.com/KratosDataGod/KratosForge/pull/1855), [#1856](https://github.com/KratosDataGod/KratosForge/pull/1856), [#1858](https://github.com/KratosDataGod/KratosForge/pull/1858), [#1876](https://github.com/KratosDataGod/KratosForge/pull/1876), [#1878](https://github.com/KratosDataGod/KratosForge/pull/1878), [#1884](https://github.com/KratosDataGod/KratosForge/pull/1884), [#1886](https://github.com/KratosDataGod/KratosForge/pull/1886), [#1888](https://github.com/KratosDataGod/KratosForge/pull/1888), [#1890](https://github.com/KratosDataGod/KratosForge/pull/1890), [#1930](https://github.com/KratosDataGod/KratosForge/pull/1930), [#1931](https://github.com/KratosDataGod/KratosForge/pull/1931), [#1932](https://github.com/KratosDataGod/KratosForge/pull/1932), [#1935](https://github.com/KratosDataGod/KratosForge/pull/1935), [#1937](https://github.com/KratosDataGod/KratosForge/pull/1937), [#2286](https://github.com/KratosDataGod/KratosForge/pull/2286), [#3364](https://github.com/KratosDataGod/KratosForge/pull/3364), [#3378](https://github.com/KratosDataGod/KratosForge/pull/3378), [#3439](https://github.com/KratosDataGod/KratosForge/pull/3439), [#3488](https://github.com/KratosDataGod/KratosForge/pull/3488), [#3504](https://github.com/KratosDataGod/KratosForge/pull/3504), [#3562](https://github.com/KratosDataGod/KratosForge/pull/3562), [#3650](https://github.com/KratosDataGod/KratosForge/pull/3650), [#3672](https://github.com/KratosDataGod/KratosForge/pull/3672)
- **Story issues:** [#880](https://github.com/KratosDataGod/KratosForge/issues/880), [#905](https://github.com/KratosDataGod/KratosForge/issues/905), [#945](https://github.com/KratosDataGod/KratosForge/issues/945), [#962](https://github.com/KratosDataGod/KratosForge/issues/962)
- **Acceptance criteria:**
    - Audit results recorded per page
    - Blocking findings fixed

### PB-065

**Separation of duties by signed-in identity** · P2 (score 2.05) · S · confidence High · Accepted

- **Problem:** separate_promoter compares PC login names, not signed-in identities.
- **Proposed capability:** Compare Entra object ids.
- **Current-state evidence:** duties.py; PR #721 (HD-030): the separate promoter compares Entra object ids; Implementation review docs/product/reviews/PB-065-721.md: Accepted with Documented Limitations (Chris 'I accept all 4', 2026-10-26, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpREfN9JPWyocAdUEQR2tzj9); limitations: not a security boundary, the switch is still in environments.toml, not tried with two PCs and one Entra account
- **Inventory features:** [FEAT-GOV-04](FEATURE_INVENTORY.md#feat-gov-04)
- **Dependencies:** Overlaps HD-030 separation of duties by Entra id (staged roadmap) (Codebase audit and hardening backlog, PB-101)
- **Owner:** Enterprise readiness (FD-130)
- **Pull requests:** [#721](https://github.com/KratosDataGod/KratosForge/pull/721)
- **Acceptance criteria:**
    - The same Entra user on two PCs is recognized as one person

### PB-101

**Codebase audit and hardening program** · P0 (score 1.75) · XL · confidence Medium · In progress

- **Problem:** An enterprise audit of main at 1248ccd found data-safety, security and update defects: a table rewrite after commit, Delta profile checks after writes, unguarded OneLake paths, approvals that don't bind the code, redaction after JSON encoding, and updates without checksums.
- **Proposed capability:** Owned and specified by the Codebase audit and hardening thread (HD-001..057, backlog in docs/hardening/backlog.md on its branch); not restated here. Its P0s are HD-001..009; P1 HD-010..035; P2 HD-036..054; P3 HD-050, 055..057.
- **Current-state evidence:** Audit of main at 1248ccd by the hardening thread, 2026-10-17; Backlog not yet pushed (push freeze); Enterprise engineering audit baseline (#1571, docs/audits/): readiness scorecard 54/100 at b75dcf5 and the EA-nnn remediation backlog; EA fixes, the hashed engine build (#1573, #1636, #1637), type-check slices and redaction merged on main at 32cbd98f; The mypy baseline is empty: every engine module type-checks (#2069 to #2171); credentials kept out of the engine log and backups (#2161); restore checks the same roles as rollback (#2053) on main at 56e3826b; Mutation testing batches 6 to 10 pin the policy and approval gates, SQL translation, local PySpark and notebook formats (#2545, #2550, #2559, #2564, #2565); a script drafts release notes from merged PRs (#2563) on main at 36844275; Mutation testing batches 11 to 19 (#2629, #2630, #2638, #2641, #2643, #2644, #2645, #2647, #2648) on main at 7178e900; Mutation testing batches 20 to 31 (#2649, #2654 to #2657, #2659 to #2661, #2664, #2668, #2670, #2672); editor parity docs rows (#2658) on main at b76c42d2; Mutation testing batches 32 to 38; shell tests for the engine bridge, shutdown, refused links, update signatures, policy trust and restores, with Windows line coverage measured daily (#2682, #2685, #2686); a Windows proxy test against a local PAC file (#2697) on main at a13d0a0f; Mutation batches 39 to 54; shell code split out so it can be tested (#2705 to #2718); Windows tests for signature and policy checks, the engine folder, disk space and shortcuts (#2696, #2703); shell coverage notes (#2720) on main at 7bd752a5; Mutation batches 55 to 67; every Fabric and OneLake write tested failing (#2782); a guard test for warehouse write paths (#2787); failed tests named on CI's summary page (#2767); a new-advisory runbook dry run (#2755) on main at 58a112e4; Mutation batches 68 to 80 and a no-bytecode-cache fix to the mutation tool (#2839); a main fix for windowed percentile tests (#2812) on main at 80cebf61; Mutation batches 81 to 87 and the mutation tool stops when unmutated tests fail (#2902); every UI Fabric write checked against the engine's list (#2880, #2891); heartbeat test fix (#2905); editor parity docs at 92% (#2909) on main at 8838a247; Differential tests against Spark 3.5.3 and documented rules (#2921); mutation batches 88 to 90; path and concurrency tests (#2950, #2963, #2970); DuckDB 2.0 lane fix (#2953); editor parity notebook score 96% (#2908) on main at 7be2906d; Mutation batches 91 to 93; tests for file locks, the kernel process, OneLake upload retries and the Ossie converter (#3022, #3023, #2987, #3025); accessibility audit of every page with three keyboard fixes (#3016) on main at ad1ac4cf; Mutation batches 94 to 148 (#3037, #3040); branch coverage tests (#3060, #3062); fuzzing of readers and settings files (#3030, #3026); keyboard-only task tests (#3055); editor parity SQL 93% (#2956); main fixed (#3078) on main at 1719d5db; Mutation batches 109 and 151 to 170 (#3063, #3041); browser tests for 14 pages with four UI fixes (#3092); screen reader announcements and reduced-motion audit (#3094); Spark SQL parser fuzzing (#3089); coverage and test fixes (#3061, #3082, #3104); sqlglot floor 30.23 (#3095); DuckDB 2 lane fix (#3079) on main at 75bf5b39; Mutation batches 171 to 196 (#3084, #3108, #3099); line and branch coverage for 31 engine modules (#3117, #3123); test stability fixes (#3115, #3116, #3124, #3130, #3134) on main at bdb6f251; Property tests: savings and the optimizer never invent a saving (#3097); mutation batches 162, 191 to 210 (#3097, #3102, #3136); coverage for 13 modules (#3154); accessibility report wording (#3143); timing-free test fixes (#3002, #3138, #3147, #3148, #3149) on main at ea988e99; Mutation batches 97 to 100, 177 to 187 and 251 to 260 (#3160, #3167, #3186, #3187); engines/ and policy packages at 100% coverage (#3178); test stability fixes (#3157, #3170, #3204); url crate update (#3200) on main at 0fdeb4d7; Mutation batches 231 to 250 and 310 to 319 (#3189, #3209); WCAG 2.2 target size and text spacing checks (#3197); reader fuzzing (#3176); browser test fix (#3206); cookie crate update (#3208) on main at 293fb38d; Browser tests for 77 pages and panels with 10 UI fixes (#3236); WCAG 2.2.1 and 1.4.13 fixes (#3254, #3231); mutation batches 213 to 340 (#3211, #3249) and a per-batch log (#3270); coverage to 100% for several modules (#3246, #3265); CI time limits (#3252, #3272); test stability (#3213, #3261) on main at a73ebb71; Mutation batches 263 to 279, 320 to 324, 350 to 361, 368 to 374 and 406 to 411 (#3251, #3258, #3260); a dead test worker stops the run instead of hanging (#3313); MERGE checks pass on DuckDB 2.0.1 (#3318) on main at 84a36dd6; Test stability: exam answer draw (#3326), worker-crash order (#3330), Home batch toast (#3332), computing-cell write wait (#3333); no test reaches the network (#3311) on main at b4bc548d; Spark differential and value checks split so no test nears the time limit (#3340, #3345); learner-package probes end cleanly on Windows (#3334) on main at 9ea9dfde; Mutation batch 261 for the Excellence Assessment controls (#3358); a story-id ledger so each lane takes WR ids from its own block (#3263, WR-616) on main at 7b43ff88; Mutation batches 300, 301, 362 to 367, 400 to 405 and 412 to 424 (#3217, #3359); UI guard paths on eight pages (#3217); the shared Spark session returns to UTC after each test (#3381) on main at 3b422564; Mutation batches 219 to 474 across #3308, #3309 and #3375; Profile header art test waits for the final draw (#3396); Windows child-process tests get only the engine folder on PYTHONPATH (#3398) on main at f679a9ca; Academy exam service tests answer only items that take picked options (#3399) on main at be5ef815; Line and branch tests for 40 sidecar modules, with 4 small engine fixes (#3198) on main at 42631cfc; Mutation batches 476 to 500 and 522 (#3414, #3449); coverage for 5 modules to 99-100% and 27 app pages (#3407); UI guard paths on five more pages (#3415); odd agent records (#3426); four flaky tests fixed (#3444, #3452, #3454, #3455) on main at 26c78c04; Mutation batches 475 and 526 to 538 (#3465, #3458); five fixes for odd agent records (#3434); test fixes for main (#3459, #3472, #3473) on main at c8511f1b; Mutation batches 501 to 519, 523, 524 and 539 to 550 (#3416, #3467, #3474); debugger, kernel and Variables tests on Python 3.13 in CI, advisory (#3466); soak test fixes (#3470, #3477) on main at e034465c; 13 sidecar modules to 97-100% coverage, tests only (#3481); Snowflake filter test waits for the prefixed call (#3492); every strict xfail names the story or issue that will fix it (#3487, WR-612) on main at ba0bcac7; Mutation: 22 more modules scored (#3508); tests count work instead of timing it (#3501, #3516, WR-615); tests that change the working folder, environment or time zone fail (#3506, WR-618); test isolation and wait fixes (#3500, #3518, #3523, #3529, #3534); disabled primary buttons look disabled and UX follow-ups (#3525, #3510) on main at ef315da8; Test hardening WR-621 to WR-629: scoped patches, own fake clocks and thread counts, deep input read with a stack or refused by name, slow text patterns read once, a faster notebook check (#3535, #3536, #3541, #3542, #3548, #3549, #3551, #3553, #3555); pinned limits (#3554) on main at e19d5e2d; Test hardening WR-630 to WR-633: integrations store writers take turns, sleep faked per module, a midnight-safe history test, browser tests wait for the engine (#3558, #3560, #3564, #3566) on main at d5980e9d; Test hardening WR-634 to WR-640: os faked per module, thread CPU time bounds, scoped batch thread counts, grant-run failures explained, a call that couldn't record its start says why (#3572, #3574, #3578); sqlglot-range and next-DuckDB suites run as their own CI jobs (#3577, WR-640) on main at 9ef36fe6; A wide select list read in linear time (#3589, WR-642) on main at be20c203; Reads cached for a connection or account are dropped when it changes (#3605, WR-650); Snowflake objects survive a page redraw during a list read (#3604, WR-649); wide select read bounded by its ratio to a narrower one (#3611, WR-654); tests hold the ports they pick (#3601, WR-647); soak counts held AnyIO workers only (#3597, WR-645); receipt masking scan skips the receipt id hash (#3599, WR-646) on main at aa25ca38; Pages drop what they read for a Fabric account when it changes (#3618, WR-651); the Variables listing budget counts the hidden share (#3665, WR-658); wide-select ratio test reads the two sizes in turn (#3616, WR-655); mutation batch 223 (localdata/tsql.py, 66.9% to 93.9%) and re-scores 551 to 575 (#3623, #3624) on main at afdd92f3; Fuzzing of metadata, mesh, outbox, X-ray, estate, pipeline expression, export and App Studio readers (#3661, #3664); work queue tolerates odd agent records and calendar-edge times (#3636, #3640); mutation batches 576-625 re-scores and 676-689 first scores (#3628, #3655, #3657, #3670) on main at d126dc08; Saved queries on the lakehouse SQL page, Preview (#3638, S37); Windows hardening round 9 (#3653); notebook watches mask secrets like the Variables pane (#3642); AI tools page large notebooks and findings (#3641); Explorer scroll keeps focus in view (#3692, WR-660); fuzzing (#3688, #3690, #3718); workload error-path and bad-record tests (#3685, #3702, #3712); UI, debugger and CPU-bound test fixes (#3677, #3680, #3681); mutation batches 176, 627-650, 651-675, 690-739 (#3679, #3689, #3691, #3693, #3707) on main at 5d5a87c0; Account change drops every page's Fabric data and late answers (#3710, WR-653); run log keeps the starting account (#3733, WR-662); SQLite writer turn fairness (#3734, WR-663); pipelines refuse two content parts (#3706, WR-661); workloads and source systems tolerate bad settings (#3716, #3735, #3739); one Windows device-name list (#3732); fuzzing (#3713, #3736); tests and mutation batches (#3698, #3705, #3721, #3725, #3730, #3740) on main at 40082b8f
- **Inventory features:** [FEAT-SHL-09](FEATURE_INVENTORY.md#feat-shl-09), [FEAT-ONE-05](FEATURE_INVENTORY.md#feat-one-05)
- **Dependencies:** none
- **Owner:** Codebase audit and hardening (HD-001..057)
- **Mandatory (blocker):** HD-001..009 fix data-loss, security and update-integrity defects; AGENTS.md requires protecting OneLake data and update provenance.
- **Merged duplicates:** Overlaps PB-001, PB-002, PB-003, PB-005..PB-008, PB-010, PB-042, PB-051, PB-064..PB-066, PB-068, PB-071, PB-073, PB-074 and others (noted on each item)
- **Pull requests:** [#593](https://github.com/KratosDataGod/KratosForge/pull/593), [#618](https://github.com/KratosDataGod/KratosForge/pull/618), [#619](https://github.com/KratosDataGod/KratosForge/pull/619), [#621](https://github.com/KratosDataGod/KratosForge/pull/621), [#623](https://github.com/KratosDataGod/KratosForge/pull/623), [#624](https://github.com/KratosDataGod/KratosForge/pull/624), [#626](https://github.com/KratosDataGod/KratosForge/pull/626), [#659](https://github.com/KratosDataGod/KratosForge/pull/659), [#674](https://github.com/KratosDataGod/KratosForge/pull/674), [#676](https://github.com/KratosDataGod/KratosForge/pull/676), [#679](https://github.com/KratosDataGod/KratosForge/pull/679), [#689](https://github.com/KratosDataGod/KratosForge/pull/689), [#691](https://github.com/KratosDataGod/KratosForge/pull/691), [#698](https://github.com/KratosDataGod/KratosForge/pull/698), [#708](https://github.com/KratosDataGod/KratosForge/pull/708), [#715](https://github.com/KratosDataGod/KratosForge/pull/715), [#717](https://github.com/KratosDataGod/KratosForge/pull/717), [#721](https://github.com/KratosDataGod/KratosForge/pull/721), [#757](https://github.com/KratosDataGod/KratosForge/pull/757), [#768](https://github.com/KratosDataGod/KratosForge/pull/768), [#786](https://github.com/KratosDataGod/KratosForge/pull/786), [#799](https://github.com/KratosDataGod/KratosForge/pull/799), [#911](https://github.com/KratosDataGod/KratosForge/pull/911), [#916](https://github.com/KratosDataGod/KratosForge/pull/916), [#918](https://github.com/KratosDataGod/KratosForge/pull/918), [#930](https://github.com/KratosDataGod/KratosForge/pull/930), [#934](https://github.com/KratosDataGod/KratosForge/pull/934), [#938](https://github.com/KratosDataGod/KratosForge/pull/938), [#952](https://github.com/KratosDataGod/KratosForge/pull/952), [#984](https://github.com/KratosDataGod/KratosForge/pull/984), [#989](https://github.com/KratosDataGod/KratosForge/pull/989), [#992](https://github.com/KratosDataGod/KratosForge/pull/992), [#1003](https://github.com/KratosDataGod/KratosForge/pull/1003), [#1011](https://github.com/KratosDataGod/KratosForge/pull/1011), [#1026](https://github.com/KratosDataGod/KratosForge/pull/1026), [#1030](https://github.com/KratosDataGod/KratosForge/pull/1030), [#1032](https://github.com/KratosDataGod/KratosForge/pull/1032), [#1048](https://github.com/KratosDataGod/KratosForge/pull/1048), [#1050](https://github.com/KratosDataGod/KratosForge/pull/1050), [#1055](https://github.com/KratosDataGod/KratosForge/pull/1055), [#1089](https://github.com/KratosDataGod/KratosForge/pull/1089), [#1122](https://github.com/KratosDataGod/KratosForge/pull/1122), [#1153](https://github.com/KratosDataGod/KratosForge/pull/1153), [#1156](https://github.com/KratosDataGod/KratosForge/pull/1156), [#1208](https://github.com/KratosDataGod/KratosForge/pull/1208), [#1209](https://github.com/KratosDataGod/KratosForge/pull/1209), [#1211](https://github.com/KratosDataGod/KratosForge/pull/1211), [#1212](https://github.com/KratosDataGod/KratosForge/pull/1212), [#1214](https://github.com/KratosDataGod/KratosForge/pull/1214), [#1215](https://github.com/KratosDataGod/KratosForge/pull/1215), [#1231](https://github.com/KratosDataGod/KratosForge/pull/1231), [#1245](https://github.com/KratosDataGod/KratosForge/pull/1245), [#1359](https://github.com/KratosDataGod/KratosForge/pull/1359), [#1377](https://github.com/KratosDataGod/KratosForge/pull/1377), [#1378](https://github.com/KratosDataGod/KratosForge/pull/1378), [#1379](https://github.com/KratosDataGod/KratosForge/pull/1379), [#1381](https://github.com/KratosDataGod/KratosForge/pull/1381), [#1382](https://github.com/KratosDataGod/KratosForge/pull/1382), [#1383](https://github.com/KratosDataGod/KratosForge/pull/1383), [#1385](https://github.com/KratosDataGod/KratosForge/pull/1385), [#1387](https://github.com/KratosDataGod/KratosForge/pull/1387), [#1392](https://github.com/KratosDataGod/KratosForge/pull/1392), [#1399](https://github.com/KratosDataGod/KratosForge/pull/1399), [#1402](https://github.com/KratosDataGod/KratosForge/pull/1402), [#1406](https://github.com/KratosDataGod/KratosForge/pull/1406), [#1411](https://github.com/KratosDataGod/KratosForge/pull/1411), [#1416](https://github.com/KratosDataGod/KratosForge/pull/1416), [#1429](https://github.com/KratosDataGod/KratosForge/pull/1429), [#1430](https://github.com/KratosDataGod/KratosForge/pull/1430), [#1431](https://github.com/KratosDataGod/KratosForge/pull/1431), [#1433](https://github.com/KratosDataGod/KratosForge/pull/1433), [#1434](https://github.com/KratosDataGod/KratosForge/pull/1434), [#1451](https://github.com/KratosDataGod/KratosForge/pull/1451), [#1454](https://github.com/KratosDataGod/KratosForge/pull/1454), [#1471](https://github.com/KratosDataGod/KratosForge/pull/1471), [#1499](https://github.com/KratosDataGod/KratosForge/pull/1499), [#1501](https://github.com/KratosDataGod/KratosForge/pull/1501), [#1504](https://github.com/KratosDataGod/KratosForge/pull/1504), [#1508](https://github.com/KratosDataGod/KratosForge/pull/1508), [#1509](https://github.com/KratosDataGod/KratosForge/pull/1509), [#1511](https://github.com/KratosDataGod/KratosForge/pull/1511), [#1513](https://github.com/KratosDataGod/KratosForge/pull/1513), [#1516](https://github.com/KratosDataGod/KratosForge/pull/1516), [#1519](https://github.com/KratosDataGod/KratosForge/pull/1519), [#1521](https://github.com/KratosDataGod/KratosForge/pull/1521), [#1522](https://github.com/KratosDataGod/KratosForge/pull/1522), [#1523](https://github.com/KratosDataGod/KratosForge/pull/1523), [#1524](https://github.com/KratosDataGod/KratosForge/pull/1524), [#1534](https://github.com/KratosDataGod/KratosForge/pull/1534), [#1538](https://github.com/KratosDataGod/KratosForge/pull/1538), [#1539](https://github.com/KratosDataGod/KratosForge/pull/1539), [#1540](https://github.com/KratosDataGod/KratosForge/pull/1540), [#1541](https://github.com/KratosDataGod/KratosForge/pull/1541), [#1542](https://github.com/KratosDataGod/KratosForge/pull/1542), [#1543](https://github.com/KratosDataGod/KratosForge/pull/1543), [#1545](https://github.com/KratosDataGod/KratosForge/pull/1545), [#1546](https://github.com/KratosDataGod/KratosForge/pull/1546), [#1547](https://github.com/KratosDataGod/KratosForge/pull/1547), [#1548](https://github.com/KratosDataGod/KratosForge/pull/1548), [#1549](https://github.com/KratosDataGod/KratosForge/pull/1549), [#1555](https://github.com/KratosDataGod/KratosForge/pull/1555), [#1556](https://github.com/KratosDataGod/KratosForge/pull/1556), [#1559](https://github.com/KratosDataGod/KratosForge/pull/1559), [#1560](https://github.com/KratosDataGod/KratosForge/pull/1560), [#1561](https://github.com/KratosDataGod/KratosForge/pull/1561), [#1563](https://github.com/KratosDataGod/KratosForge/pull/1563), [#1564](https://github.com/KratosDataGod/KratosForge/pull/1564), [#1567](https://github.com/KratosDataGod/KratosForge/pull/1567), [#1569](https://github.com/KratosDataGod/KratosForge/pull/1569), [#1570](https://github.com/KratosDataGod/KratosForge/pull/1570), [#1571](https://github.com/KratosDataGod/KratosForge/pull/1571), [#1574](https://github.com/KratosDataGod/KratosForge/pull/1574), [#1575](https://github.com/KratosDataGod/KratosForge/pull/1575), [#1577](https://github.com/KratosDataGod/KratosForge/pull/1577), [#1581](https://github.com/KratosDataGod/KratosForge/pull/1581), [#1584](https://github.com/KratosDataGod/KratosForge/pull/1584), [#1589](https://github.com/KratosDataGod/KratosForge/pull/1589), [#1593](https://github.com/KratosDataGod/KratosForge/pull/1593), [#1597](https://github.com/KratosDataGod/KratosForge/pull/1597), [#1606](https://github.com/KratosDataGod/KratosForge/pull/1606), [#1617](https://github.com/KratosDataGod/KratosForge/pull/1617), [#1624](https://github.com/KratosDataGod/KratosForge/pull/1624), [#1627](https://github.com/KratosDataGod/KratosForge/pull/1627), [#1630](https://github.com/KratosDataGod/KratosForge/pull/1630), [#1634](https://github.com/KratosDataGod/KratosForge/pull/1634), [#1636](https://github.com/KratosDataGod/KratosForge/pull/1636), [#1637](https://github.com/KratosDataGod/KratosForge/pull/1637), [#1638](https://github.com/KratosDataGod/KratosForge/pull/1638), [#1644](https://github.com/KratosDataGod/KratosForge/pull/1644), [#1655](https://github.com/KratosDataGod/KratosForge/pull/1655), [#1662](https://github.com/KratosDataGod/KratosForge/pull/1662), [#1683](https://github.com/KratosDataGod/KratosForge/pull/1683), [#1685](https://github.com/KratosDataGod/KratosForge/pull/1685), [#1688](https://github.com/KratosDataGod/KratosForge/pull/1688), [#1689](https://github.com/KratosDataGod/KratosForge/pull/1689), [#1691](https://github.com/KratosDataGod/KratosForge/pull/1691), [#1692](https://github.com/KratosDataGod/KratosForge/pull/1692), [#1693](https://github.com/KratosDataGod/KratosForge/pull/1693), [#1694](https://github.com/KratosDataGod/KratosForge/pull/1694), [#1695](https://github.com/KratosDataGod/KratosForge/pull/1695), [#1696](https://github.com/KratosDataGod/KratosForge/pull/1696), [#1698](https://github.com/KratosDataGod/KratosForge/pull/1698), [#1699](https://github.com/KratosDataGod/KratosForge/pull/1699), [#1703](https://github.com/KratosDataGod/KratosForge/pull/1703), [#1704](https://github.com/KratosDataGod/KratosForge/pull/1704), [#1705](https://github.com/KratosDataGod/KratosForge/pull/1705), [#1719](https://github.com/KratosDataGod/KratosForge/pull/1719), [#1724](https://github.com/KratosDataGod/KratosForge/pull/1724), [#1729](https://github.com/KratosDataGod/KratosForge/pull/1729), [#1730](https://github.com/KratosDataGod/KratosForge/pull/1730), [#1743](https://github.com/KratosDataGod/KratosForge/pull/1743), [#1757](https://github.com/KratosDataGod/KratosForge/pull/1757), [#1758](https://github.com/KratosDataGod/KratosForge/pull/1758), [#1764](https://github.com/KratosDataGod/KratosForge/pull/1764), [#1767](https://github.com/KratosDataGod/KratosForge/pull/1767), [#1789](https://github.com/KratosDataGod/KratosForge/pull/1789), [#1831](https://github.com/KratosDataGod/KratosForge/pull/1831), [#1835](https://github.com/KratosDataGod/KratosForge/pull/1835), [#1838](https://github.com/KratosDataGod/KratosForge/pull/1838), [#1849](https://github.com/KratosDataGod/KratosForge/pull/1849), [#1857](https://github.com/KratosDataGod/KratosForge/pull/1857), [#1859](https://github.com/KratosDataGod/KratosForge/pull/1859), [#1861](https://github.com/KratosDataGod/KratosForge/pull/1861), [#1862](https://github.com/KratosDataGod/KratosForge/pull/1862), [#1865](https://github.com/KratosDataGod/KratosForge/pull/1865), [#1873](https://github.com/KratosDataGod/KratosForge/pull/1873), [#1874](https://github.com/KratosDataGod/KratosForge/pull/1874), [#1875](https://github.com/KratosDataGod/KratosForge/pull/1875), [#1882](https://github.com/KratosDataGod/KratosForge/pull/1882), [#1883](https://github.com/KratosDataGod/KratosForge/pull/1883), [#1885](https://github.com/KratosDataGod/KratosForge/pull/1885), [#1889](https://github.com/KratosDataGod/KratosForge/pull/1889), [#1894](https://github.com/KratosDataGod/KratosForge/pull/1894), [#1895](https://github.com/KratosDataGod/KratosForge/pull/1895), [#1899](https://github.com/KratosDataGod/KratosForge/pull/1899), [#1901](https://github.com/KratosDataGod/KratosForge/pull/1901), [#1907](https://github.com/KratosDataGod/KratosForge/pull/1907), [#1909](https://github.com/KratosDataGod/KratosForge/pull/1909), [#1911](https://github.com/KratosDataGod/KratosForge/pull/1911), [#1914](https://github.com/KratosDataGod/KratosForge/pull/1914), [#1940](https://github.com/KratosDataGod/KratosForge/pull/1940), [#1942](https://github.com/KratosDataGod/KratosForge/pull/1942), [#1944](https://github.com/KratosDataGod/KratosForge/pull/1944), [#1945](https://github.com/KratosDataGod/KratosForge/pull/1945), [#1946](https://github.com/KratosDataGod/KratosForge/pull/1946), [#1947](https://github.com/KratosDataGod/KratosForge/pull/1947), [#1948](https://github.com/KratosDataGod/KratosForge/pull/1948), [#1949](https://github.com/KratosDataGod/KratosForge/pull/1949), [#1950](https://github.com/KratosDataGod/KratosForge/pull/1950), [#1952](https://github.com/KratosDataGod/KratosForge/pull/1952), [#1953](https://github.com/KratosDataGod/KratosForge/pull/1953), [#1959](https://github.com/KratosDataGod/KratosForge/pull/1959), [#1960](https://github.com/KratosDataGod/KratosForge/pull/1960), [#1961](https://github.com/KratosDataGod/KratosForge/pull/1961), [#1969](https://github.com/KratosDataGod/KratosForge/pull/1969), [#1972](https://github.com/KratosDataGod/KratosForge/pull/1972), [#1974](https://github.com/KratosDataGod/KratosForge/pull/1974), [#1975](https://github.com/KratosDataGod/KratosForge/pull/1975), [#1976](https://github.com/KratosDataGod/KratosForge/pull/1976), [#1977](https://github.com/KratosDataGod/KratosForge/pull/1977), [#1978](https://github.com/KratosDataGod/KratosForge/pull/1978), [#1979](https://github.com/KratosDataGod/KratosForge/pull/1979), [#1980](https://github.com/KratosDataGod/KratosForge/pull/1980), [#1982](https://github.com/KratosDataGod/KratosForge/pull/1982), [#1983](https://github.com/KratosDataGod/KratosForge/pull/1983), [#1987](https://github.com/KratosDataGod/KratosForge/pull/1987), [#1991](https://github.com/KratosDataGod/KratosForge/pull/1991), [#1995](https://github.com/KratosDataGod/KratosForge/pull/1995), [#1997](https://github.com/KratosDataGod/KratosForge/pull/1997), [#1998](https://github.com/KratosDataGod/KratosForge/pull/1998), [#1999](https://github.com/KratosDataGod/KratosForge/pull/1999), [#2000](https://github.com/KratosDataGod/KratosForge/pull/2000), [#2001](https://github.com/KratosDataGod/KratosForge/pull/2001), [#2002](https://github.com/KratosDataGod/KratosForge/pull/2002), [#2009](https://github.com/KratosDataGod/KratosForge/pull/2009), [#2012](https://github.com/KratosDataGod/KratosForge/pull/2012), [#2013](https://github.com/KratosDataGod/KratosForge/pull/2013), [#2014](https://github.com/KratosDataGod/KratosForge/pull/2014), [#2015](https://github.com/KratosDataGod/KratosForge/pull/2015), [#2016](https://github.com/KratosDataGod/KratosForge/pull/2016), [#2017](https://github.com/KratosDataGod/KratosForge/pull/2017), [#2018](https://github.com/KratosDataGod/KratosForge/pull/2018), [#2019](https://github.com/KratosDataGod/KratosForge/pull/2019), [#2020](https://github.com/KratosDataGod/KratosForge/pull/2020), [#2022](https://github.com/KratosDataGod/KratosForge/pull/2022), [#2023](https://github.com/KratosDataGod/KratosForge/pull/2023), [#2024](https://github.com/KratosDataGod/KratosForge/pull/2024), [#2025](https://github.com/KratosDataGod/KratosForge/pull/2025), [#2026](https://github.com/KratosDataGod/KratosForge/pull/2026), [#2027](https://github.com/KratosDataGod/KratosForge/pull/2027), [#2028](https://github.com/KratosDataGod/KratosForge/pull/2028), [#2029](https://github.com/KratosDataGod/KratosForge/pull/2029), [#2030](https://github.com/KratosDataGod/KratosForge/pull/2030), [#2031](https://github.com/KratosDataGod/KratosForge/pull/2031), [#2032](https://github.com/KratosDataGod/KratosForge/pull/2032), [#2033](https://github.com/KratosDataGod/KratosForge/pull/2033), [#2035](https://github.com/KratosDataGod/KratosForge/pull/2035), [#2036](https://github.com/KratosDataGod/KratosForge/pull/2036), [#2046](https://github.com/KratosDataGod/KratosForge/pull/2046), [#2048](https://github.com/KratosDataGod/KratosForge/pull/2048), [#2049](https://github.com/KratosDataGod/KratosForge/pull/2049), [#2051](https://github.com/KratosDataGod/KratosForge/pull/2051), [#2052](https://github.com/KratosDataGod/KratosForge/pull/2052), [#2053](https://github.com/KratosDataGod/KratosForge/pull/2053), [#2057](https://github.com/KratosDataGod/KratosForge/pull/2057), [#2060](https://github.com/KratosDataGod/KratosForge/pull/2060), [#2062](https://github.com/KratosDataGod/KratosForge/pull/2062), [#2064](https://github.com/KratosDataGod/KratosForge/pull/2064), [#2065](https://github.com/KratosDataGod/KratosForge/pull/2065), [#2066](https://github.com/KratosDataGod/KratosForge/pull/2066), [#2067](https://github.com/KratosDataGod/KratosForge/pull/2067), [#2068](https://github.com/KratosDataGod/KratosForge/pull/2068), [#2069](https://github.com/KratosDataGod/KratosForge/pull/2069), [#2070](https://github.com/KratosDataGod/KratosForge/pull/2070), [#2073](https://github.com/KratosDataGod/KratosForge/pull/2073), [#2079](https://github.com/KratosDataGod/KratosForge/pull/2079), [#2080](https://github.com/KratosDataGod/KratosForge/pull/2080), [#2081](https://github.com/KratosDataGod/KratosForge/pull/2081), [#2082](https://github.com/KratosDataGod/KratosForge/pull/2082), [#2083](https://github.com/KratosDataGod/KratosForge/pull/2083), [#2084](https://github.com/KratosDataGod/KratosForge/pull/2084), [#2085](https://github.com/KratosDataGod/KratosForge/pull/2085), [#2086](https://github.com/KratosDataGod/KratosForge/pull/2086), [#2087](https://github.com/KratosDataGod/KratosForge/pull/2087), [#2088](https://github.com/KratosDataGod/KratosForge/pull/2088), [#2089](https://github.com/KratosDataGod/KratosForge/pull/2089), [#2090](https://github.com/KratosDataGod/KratosForge/pull/2090), [#2091](https://github.com/KratosDataGod/KratosForge/pull/2091), [#2092](https://github.com/KratosDataGod/KratosForge/pull/2092), [#2093](https://github.com/KratosDataGod/KratosForge/pull/2093), [#2094](https://github.com/KratosDataGod/KratosForge/pull/2094), [#2095](https://github.com/KratosDataGod/KratosForge/pull/2095), [#2096](https://github.com/KratosDataGod/KratosForge/pull/2096), [#2097](https://github.com/KratosDataGod/KratosForge/pull/2097), [#2135](https://github.com/KratosDataGod/KratosForge/pull/2135), [#2136](https://github.com/KratosDataGod/KratosForge/pull/2136), [#2137](https://github.com/KratosDataGod/KratosForge/pull/2137), [#2138](https://github.com/KratosDataGod/KratosForge/pull/2138), [#2139](https://github.com/KratosDataGod/KratosForge/pull/2139), [#2140](https://github.com/KratosDataGod/KratosForge/pull/2140), [#2141](https://github.com/KratosDataGod/KratosForge/pull/2141), [#2142](https://github.com/KratosDataGod/KratosForge/pull/2142), [#2146](https://github.com/KratosDataGod/KratosForge/pull/2146), [#2151](https://github.com/KratosDataGod/KratosForge/pull/2151), [#2155](https://github.com/KratosDataGod/KratosForge/pull/2155), [#2157](https://github.com/KratosDataGod/KratosForge/pull/2157), [#2158](https://github.com/KratosDataGod/KratosForge/pull/2158), [#2160](https://github.com/KratosDataGod/KratosForge/pull/2160), [#2162](https://github.com/KratosDataGod/KratosForge/pull/2162), [#2164](https://github.com/KratosDataGod/KratosForge/pull/2164), [#2166](https://github.com/KratosDataGod/KratosForge/pull/2166), [#2168](https://github.com/KratosDataGod/KratosForge/pull/2168), [#2169](https://github.com/KratosDataGod/KratosForge/pull/2169), [#2171](https://github.com/KratosDataGod/KratosForge/pull/2171), [#2172](https://github.com/KratosDataGod/KratosForge/pull/2172), [#2175](https://github.com/KratosDataGod/KratosForge/pull/2175), [#2176](https://github.com/KratosDataGod/KratosForge/pull/2176), [#2177](https://github.com/KratosDataGod/KratosForge/pull/2177), [#2179](https://github.com/KratosDataGod/KratosForge/pull/2179), [#2180](https://github.com/KratosDataGod/KratosForge/pull/2180), [#2186](https://github.com/KratosDataGod/KratosForge/pull/2186), [#2187](https://github.com/KratosDataGod/KratosForge/pull/2187), [#2190](https://github.com/KratosDataGod/KratosForge/pull/2190), [#2192](https://github.com/KratosDataGod/KratosForge/pull/2192), [#2195](https://github.com/KratosDataGod/KratosForge/pull/2195), [#2197](https://github.com/KratosDataGod/KratosForge/pull/2197), [#2204](https://github.com/KratosDataGod/KratosForge/pull/2204), [#2210](https://github.com/KratosDataGod/KratosForge/pull/2210), [#2235](https://github.com/KratosDataGod/KratosForge/pull/2235), [#2237](https://github.com/KratosDataGod/KratosForge/pull/2237), [#2239](https://github.com/KratosDataGod/KratosForge/pull/2239), [#2241](https://github.com/KratosDataGod/KratosForge/pull/2241), [#2242](https://github.com/KratosDataGod/KratosForge/pull/2242), [#2251](https://github.com/KratosDataGod/KratosForge/pull/2251), [#2254](https://github.com/KratosDataGod/KratosForge/pull/2254), [#2259](https://github.com/KratosDataGod/KratosForge/pull/2259), [#2260](https://github.com/KratosDataGod/KratosForge/pull/2260), [#2261](https://github.com/KratosDataGod/KratosForge/pull/2261), [#2267](https://github.com/KratosDataGod/KratosForge/pull/2267), [#2268](https://github.com/KratosDataGod/KratosForge/pull/2268), [#2270](https://github.com/KratosDataGod/KratosForge/pull/2270), [#2274](https://github.com/KratosDataGod/KratosForge/pull/2274), [#2275](https://github.com/KratosDataGod/KratosForge/pull/2275), [#2279](https://github.com/KratosDataGod/KratosForge/pull/2279), [#2283](https://github.com/KratosDataGod/KratosForge/pull/2283), [#2284](https://github.com/KratosDataGod/KratosForge/pull/2284), [#2288](https://github.com/KratosDataGod/KratosForge/pull/2288), [#2289](https://github.com/KratosDataGod/KratosForge/pull/2289), [#2296](https://github.com/KratosDataGod/KratosForge/pull/2296), [#2308](https://github.com/KratosDataGod/KratosForge/pull/2308), [#2310](https://github.com/KratosDataGod/KratosForge/pull/2310), [#2311](https://github.com/KratosDataGod/KratosForge/pull/2311), [#2312](https://github.com/KratosDataGod/KratosForge/pull/2312), [#2313](https://github.com/KratosDataGod/KratosForge/pull/2313), [#2314](https://github.com/KratosDataGod/KratosForge/pull/2314), [#2346](https://github.com/KratosDataGod/KratosForge/pull/2346), [#2347](https://github.com/KratosDataGod/KratosForge/pull/2347), [#2351](https://github.com/KratosDataGod/KratosForge/pull/2351), [#2370](https://github.com/KratosDataGod/KratosForge/pull/2370), [#2371](https://github.com/KratosDataGod/KratosForge/pull/2371), [#2380](https://github.com/KratosDataGod/KratosForge/pull/2380), [#2385](https://github.com/KratosDataGod/KratosForge/pull/2385), [#2406](https://github.com/KratosDataGod/KratosForge/pull/2406), [#2409](https://github.com/KratosDataGod/KratosForge/pull/2409), [#2443](https://github.com/KratosDataGod/KratosForge/pull/2443), [#2448](https://github.com/KratosDataGod/KratosForge/pull/2448), [#2452](https://github.com/KratosDataGod/KratosForge/pull/2452), [#2453](https://github.com/KratosDataGod/KratosForge/pull/2453), [#2462](https://github.com/KratosDataGod/KratosForge/pull/2462), [#2464](https://github.com/KratosDataGod/KratosForge/pull/2464), [#2466](https://github.com/KratosDataGod/KratosForge/pull/2466), [#2469](https://github.com/KratosDataGod/KratosForge/pull/2469), [#2472](https://github.com/KratosDataGod/KratosForge/pull/2472), [#2473](https://github.com/KratosDataGod/KratosForge/pull/2473), [#2479](https://github.com/KratosDataGod/KratosForge/pull/2479), [#2480](https://github.com/KratosDataGod/KratosForge/pull/2480), [#2483](https://github.com/KratosDataGod/KratosForge/pull/2483), [#2487](https://github.com/KratosDataGod/KratosForge/pull/2487), [#2488](https://github.com/KratosDataGod/KratosForge/pull/2488), [#2489](https://github.com/KratosDataGod/KratosForge/pull/2489), [#2491](https://github.com/KratosDataGod/KratosForge/pull/2491), [#2492](https://github.com/KratosDataGod/KratosForge/pull/2492), [#2499](https://github.com/KratosDataGod/KratosForge/pull/2499), [#2500](https://github.com/KratosDataGod/KratosForge/pull/2500), [#2504](https://github.com/KratosDataGod/KratosForge/pull/2504), [#2508](https://github.com/KratosDataGod/KratosForge/pull/2508), [#2510](https://github.com/KratosDataGod/KratosForge/pull/2510), [#2512](https://github.com/KratosDataGod/KratosForge/pull/2512), [#2515](https://github.com/KratosDataGod/KratosForge/pull/2515), [#2516](https://github.com/KratosDataGod/KratosForge/pull/2516), [#2518](https://github.com/KratosDataGod/KratosForge/pull/2518), [#2520](https://github.com/KratosDataGod/KratosForge/pull/2520), [#2526](https://github.com/KratosDataGod/KratosForge/pull/2526), [#2540](https://github.com/KratosDataGod/KratosForge/pull/2540), [#2543](https://github.com/KratosDataGod/KratosForge/pull/2543), [#2544](https://github.com/KratosDataGod/KratosForge/pull/2544), [#2545](https://github.com/KratosDataGod/KratosForge/pull/2545), [#2550](https://github.com/KratosDataGod/KratosForge/pull/2550), [#2556](https://github.com/KratosDataGod/KratosForge/pull/2556), [#2559](https://github.com/KratosDataGod/KratosForge/pull/2559), [#2560](https://github.com/KratosDataGod/KratosForge/pull/2560), [#2562](https://github.com/KratosDataGod/KratosForge/pull/2562), [#2563](https://github.com/KratosDataGod/KratosForge/pull/2563), [#2564](https://github.com/KratosDataGod/KratosForge/pull/2564), [#2565](https://github.com/KratosDataGod/KratosForge/pull/2565), [#2568](https://github.com/KratosDataGod/KratosForge/pull/2568), [#2570](https://github.com/KratosDataGod/KratosForge/pull/2570), [#2571](https://github.com/KratosDataGod/KratosForge/pull/2571), [#2575](https://github.com/KratosDataGod/KratosForge/pull/2575), [#2579](https://github.com/KratosDataGod/KratosForge/pull/2579), [#2591](https://github.com/KratosDataGod/KratosForge/pull/2591), [#2605](https://github.com/KratosDataGod/KratosForge/pull/2605), [#2606](https://github.com/KratosDataGod/KratosForge/pull/2606), [#2609](https://github.com/KratosDataGod/KratosForge/pull/2609), [#2613](https://github.com/KratosDataGod/KratosForge/pull/2613), [#2614](https://github.com/KratosDataGod/KratosForge/pull/2614), [#2629](https://github.com/KratosDataGod/KratosForge/pull/2629), [#2630](https://github.com/KratosDataGod/KratosForge/pull/2630), [#2638](https://github.com/KratosDataGod/KratosForge/pull/2638), [#2641](https://github.com/KratosDataGod/KratosForge/pull/2641), [#2643](https://github.com/KratosDataGod/KratosForge/pull/2643), [#2644](https://github.com/KratosDataGod/KratosForge/pull/2644), [#2645](https://github.com/KratosDataGod/KratosForge/pull/2645), [#2647](https://github.com/KratosDataGod/KratosForge/pull/2647), [#2648](https://github.com/KratosDataGod/KratosForge/pull/2648), [#2649](https://github.com/KratosDataGod/KratosForge/pull/2649), [#2654](https://github.com/KratosDataGod/KratosForge/pull/2654), [#2655](https://github.com/KratosDataGod/KratosForge/pull/2655), [#2656](https://github.com/KratosDataGod/KratosForge/pull/2656), [#2657](https://github.com/KratosDataGod/KratosForge/pull/2657), [#2658](https://github.com/KratosDataGod/KratosForge/pull/2658), [#2659](https://github.com/KratosDataGod/KratosForge/pull/2659), [#2660](https://github.com/KratosDataGod/KratosForge/pull/2660), [#2661](https://github.com/KratosDataGod/KratosForge/pull/2661), [#2664](https://github.com/KratosDataGod/KratosForge/pull/2664), [#2668](https://github.com/KratosDataGod/KratosForge/pull/2668), [#2670](https://github.com/KratosDataGod/KratosForge/pull/2670), [#2672](https://github.com/KratosDataGod/KratosForge/pull/2672), [#2675](https://github.com/KratosDataGod/KratosForge/pull/2675), [#2682](https://github.com/KratosDataGod/KratosForge/pull/2682), [#2683](https://github.com/KratosDataGod/KratosForge/pull/2683), [#2685](https://github.com/KratosDataGod/KratosForge/pull/2685), [#2686](https://github.com/KratosDataGod/KratosForge/pull/2686), [#2687](https://github.com/KratosDataGod/KratosForge/pull/2687), [#2688](https://github.com/KratosDataGod/KratosForge/pull/2688), [#2693](https://github.com/KratosDataGod/KratosForge/pull/2693), [#2695](https://github.com/KratosDataGod/KratosForge/pull/2695), [#2696](https://github.com/KratosDataGod/KratosForge/pull/2696), [#2697](https://github.com/KratosDataGod/KratosForge/pull/2697), [#2698](https://github.com/KratosDataGod/KratosForge/pull/2698), [#2701](https://github.com/KratosDataGod/KratosForge/pull/2701), [#2702](https://github.com/KratosDataGod/KratosForge/pull/2702), [#2703](https://github.com/KratosDataGod/KratosForge/pull/2703), [#2704](https://github.com/KratosDataGod/KratosForge/pull/2704), [#2705](https://github.com/KratosDataGod/KratosForge/pull/2705), [#2706](https://github.com/KratosDataGod/KratosForge/pull/2706), [#2707](https://github.com/KratosDataGod/KratosForge/pull/2707), [#2708](https://github.com/KratosDataGod/KratosForge/pull/2708), [#2709](https://github.com/KratosDataGod/KratosForge/pull/2709), [#2710](https://github.com/KratosDataGod/KratosForge/pull/2710), [#2711](https://github.com/KratosDataGod/KratosForge/pull/2711), [#2712](https://github.com/KratosDataGod/KratosForge/pull/2712), [#2713](https://github.com/KratosDataGod/KratosForge/pull/2713), [#2714](https://github.com/KratosDataGod/KratosForge/pull/2714), [#2715](https://github.com/KratosDataGod/KratosForge/pull/2715), [#2716](https://github.com/KratosDataGod/KratosForge/pull/2716), [#2717](https://github.com/KratosDataGod/KratosForge/pull/2717), [#2718](https://github.com/KratosDataGod/KratosForge/pull/2718), [#2719](https://github.com/KratosDataGod/KratosForge/pull/2719), [#2720](https://github.com/KratosDataGod/KratosForge/pull/2720), [#2721](https://github.com/KratosDataGod/KratosForge/pull/2721), [#2724](https://github.com/KratosDataGod/KratosForge/pull/2724), [#2726](https://github.com/KratosDataGod/KratosForge/pull/2726), [#2727](https://github.com/KratosDataGod/KratosForge/pull/2727), [#2729](https://github.com/KratosDataGod/KratosForge/pull/2729), [#2731](https://github.com/KratosDataGod/KratosForge/pull/2731), [#2732](https://github.com/KratosDataGod/KratosForge/pull/2732), [#2734](https://github.com/KratosDataGod/KratosForge/pull/2734), [#2735](https://github.com/KratosDataGod/KratosForge/pull/2735), [#2737](https://github.com/KratosDataGod/KratosForge/pull/2737), [#2738](https://github.com/KratosDataGod/KratosForge/pull/2738), [#2740](https://github.com/KratosDataGod/KratosForge/pull/2740), [#2741](https://github.com/KratosDataGod/KratosForge/pull/2741), [#2742](https://github.com/KratosDataGod/KratosForge/pull/2742), [#2744](https://github.com/KratosDataGod/KratosForge/pull/2744), [#2748](https://github.com/KratosDataGod/KratosForge/pull/2748), [#2755](https://github.com/KratosDataGod/KratosForge/pull/2755), [#2758](https://github.com/KratosDataGod/KratosForge/pull/2758), [#2761](https://github.com/KratosDataGod/KratosForge/pull/2761), [#2767](https://github.com/KratosDataGod/KratosForge/pull/2767), [#2775](https://github.com/KratosDataGod/KratosForge/pull/2775), [#2777](https://github.com/KratosDataGod/KratosForge/pull/2777), [#2781](https://github.com/KratosDataGod/KratosForge/pull/2781), [#2782](https://github.com/KratosDataGod/KratosForge/pull/2782), [#2787](https://github.com/KratosDataGod/KratosForge/pull/2787), [#2788](https://github.com/KratosDataGod/KratosForge/pull/2788), [#2800](https://github.com/KratosDataGod/KratosForge/pull/2800), [#2801](https://github.com/KratosDataGod/KratosForge/pull/2801), [#2805](https://github.com/KratosDataGod/KratosForge/pull/2805), [#2811](https://github.com/KratosDataGod/KratosForge/pull/2811), [#2812](https://github.com/KratosDataGod/KratosForge/pull/2812), [#2815](https://github.com/KratosDataGod/KratosForge/pull/2815), [#2820](https://github.com/KratosDataGod/KratosForge/pull/2820), [#2824](https://github.com/KratosDataGod/KratosForge/pull/2824), [#2830](https://github.com/KratosDataGod/KratosForge/pull/2830), [#2831](https://github.com/KratosDataGod/KratosForge/pull/2831), [#2833](https://github.com/KratosDataGod/KratosForge/pull/2833), [#2835](https://github.com/KratosDataGod/KratosForge/pull/2835), [#2838](https://github.com/KratosDataGod/KratosForge/pull/2838), [#2839](https://github.com/KratosDataGod/KratosForge/pull/2839), [#2843](https://github.com/KratosDataGod/KratosForge/pull/2843), [#2848](https://github.com/KratosDataGod/KratosForge/pull/2848), [#2854](https://github.com/KratosDataGod/KratosForge/pull/2854), [#2862](https://github.com/KratosDataGod/KratosForge/pull/2862), [#2866](https://github.com/KratosDataGod/KratosForge/pull/2866), [#2880](https://github.com/KratosDataGod/KratosForge/pull/2880), [#2881](https://github.com/KratosDataGod/KratosForge/pull/2881), [#2889](https://github.com/KratosDataGod/KratosForge/pull/2889), [#2891](https://github.com/KratosDataGod/KratosForge/pull/2891), [#2901](https://github.com/KratosDataGod/KratosForge/pull/2901), [#2902](https://github.com/KratosDataGod/KratosForge/pull/2902), [#2904](https://github.com/KratosDataGod/KratosForge/pull/2904), [#2905](https://github.com/KratosDataGod/KratosForge/pull/2905), [#2908](https://github.com/KratosDataGod/KratosForge/pull/2908), [#2909](https://github.com/KratosDataGod/KratosForge/pull/2909), [#2921](https://github.com/KratosDataGod/KratosForge/pull/2921), [#2935](https://github.com/KratosDataGod/KratosForge/pull/2935), [#2938](https://github.com/KratosDataGod/KratosForge/pull/2938), [#2950](https://github.com/KratosDataGod/KratosForge/pull/2950), [#2953](https://github.com/KratosDataGod/KratosForge/pull/2953), [#2956](https://github.com/KratosDataGod/KratosForge/pull/2956), [#2963](https://github.com/KratosDataGod/KratosForge/pull/2963), [#2964](https://github.com/KratosDataGod/KratosForge/pull/2964), [#2967](https://github.com/KratosDataGod/KratosForge/pull/2967), [#2970](https://github.com/KratosDataGod/KratosForge/pull/2970), [#2975](https://github.com/KratosDataGod/KratosForge/pull/2975), [#2985](https://github.com/KratosDataGod/KratosForge/pull/2985), [#2987](https://github.com/KratosDataGod/KratosForge/pull/2987), [#3002](https://github.com/KratosDataGod/KratosForge/pull/3002), [#3016](https://github.com/KratosDataGod/KratosForge/pull/3016), [#3022](https://github.com/KratosDataGod/KratosForge/pull/3022), [#3023](https://github.com/KratosDataGod/KratosForge/pull/3023), [#3025](https://github.com/KratosDataGod/KratosForge/pull/3025), [#3026](https://github.com/KratosDataGod/KratosForge/pull/3026), [#3030](https://github.com/KratosDataGod/KratosForge/pull/3030), [#3037](https://github.com/KratosDataGod/KratosForge/pull/3037), [#3040](https://github.com/KratosDataGod/KratosForge/pull/3040), [#3041](https://github.com/KratosDataGod/KratosForge/pull/3041), [#3055](https://github.com/KratosDataGod/KratosForge/pull/3055), [#3060](https://github.com/KratosDataGod/KratosForge/pull/3060), [#3061](https://github.com/KratosDataGod/KratosForge/pull/3061), [#3062](https://github.com/KratosDataGod/KratosForge/pull/3062), [#3063](https://github.com/KratosDataGod/KratosForge/pull/3063), [#3078](https://github.com/KratosDataGod/KratosForge/pull/3078), [#3079](https://github.com/KratosDataGod/KratosForge/pull/3079), [#3082](https://github.com/KratosDataGod/KratosForge/pull/3082), [#3084](https://github.com/KratosDataGod/KratosForge/pull/3084), [#3089](https://github.com/KratosDataGod/KratosForge/pull/3089), [#3092](https://github.com/KratosDataGod/KratosForge/pull/3092), [#3094](https://github.com/KratosDataGod/KratosForge/pull/3094), [#3095](https://github.com/KratosDataGod/KratosForge/pull/3095), [#3097](https://github.com/KratosDataGod/KratosForge/pull/3097), [#3099](https://github.com/KratosDataGod/KratosForge/pull/3099), [#3102](https://github.com/KratosDataGod/KratosForge/pull/3102), [#3103](https://github.com/KratosDataGod/KratosForge/pull/3103), [#3104](https://github.com/KratosDataGod/KratosForge/pull/3104), [#3108](https://github.com/KratosDataGod/KratosForge/pull/3108), [#3115](https://github.com/KratosDataGod/KratosForge/pull/3115), [#3116](https://github.com/KratosDataGod/KratosForge/pull/3116), [#3117](https://github.com/KratosDataGod/KratosForge/pull/3117), [#3123](https://github.com/KratosDataGod/KratosForge/pull/3123), [#3124](https://github.com/KratosDataGod/KratosForge/pull/3124), [#3130](https://github.com/KratosDataGod/KratosForge/pull/3130), [#3134](https://github.com/KratosDataGod/KratosForge/pull/3134), [#3136](https://github.com/KratosDataGod/KratosForge/pull/3136), [#3138](https://github.com/KratosDataGod/KratosForge/pull/3138), [#3143](https://github.com/KratosDataGod/KratosForge/pull/3143), [#3147](https://github.com/KratosDataGod/KratosForge/pull/3147), [#3148](https://github.com/KratosDataGod/KratosForge/pull/3148), [#3149](https://github.com/KratosDataGod/KratosForge/pull/3149), [#3154](https://github.com/KratosDataGod/KratosForge/pull/3154), [#3157](https://github.com/KratosDataGod/KratosForge/pull/3157), [#3160](https://github.com/KratosDataGod/KratosForge/pull/3160), [#3167](https://github.com/KratosDataGod/KratosForge/pull/3167), [#3170](https://github.com/KratosDataGod/KratosForge/pull/3170), [#3176](https://github.com/KratosDataGod/KratosForge/pull/3176), [#3178](https://github.com/KratosDataGod/KratosForge/pull/3178), [#3186](https://github.com/KratosDataGod/KratosForge/pull/3186), [#3187](https://github.com/KratosDataGod/KratosForge/pull/3187), [#3189](https://github.com/KratosDataGod/KratosForge/pull/3189), [#3197](https://github.com/KratosDataGod/KratosForge/pull/3197), [#3198](https://github.com/KratosDataGod/KratosForge/pull/3198), [#3200](https://github.com/KratosDataGod/KratosForge/pull/3200), [#3204](https://github.com/KratosDataGod/KratosForge/pull/3204), [#3206](https://github.com/KratosDataGod/KratosForge/pull/3206), [#3208](https://github.com/KratosDataGod/KratosForge/pull/3208), [#3209](https://github.com/KratosDataGod/KratosForge/pull/3209), [#3211](https://github.com/KratosDataGod/KratosForge/pull/3211), [#3213](https://github.com/KratosDataGod/KratosForge/pull/3213), [#3217](https://github.com/KratosDataGod/KratosForge/pull/3217), [#3231](https://github.com/KratosDataGod/KratosForge/pull/3231), [#3236](https://github.com/KratosDataGod/KratosForge/pull/3236), [#3246](https://github.com/KratosDataGod/KratosForge/pull/3246), [#3249](https://github.com/KratosDataGod/KratosForge/pull/3249), [#3251](https://github.com/KratosDataGod/KratosForge/pull/3251), [#3252](https://github.com/KratosDataGod/KratosForge/pull/3252), [#3254](https://github.com/KratosDataGod/KratosForge/pull/3254), [#3258](https://github.com/KratosDataGod/KratosForge/pull/3258), [#3260](https://github.com/KratosDataGod/KratosForge/pull/3260), [#3261](https://github.com/KratosDataGod/KratosForge/pull/3261), [#3263](https://github.com/KratosDataGod/KratosForge/pull/3263), [#3265](https://github.com/KratosDataGod/KratosForge/pull/3265), [#3270](https://github.com/KratosDataGod/KratosForge/pull/3270), [#3272](https://github.com/KratosDataGod/KratosForge/pull/3272), [#3308](https://github.com/KratosDataGod/KratosForge/pull/3308), [#3309](https://github.com/KratosDataGod/KratosForge/pull/3309), [#3311](https://github.com/KratosDataGod/KratosForge/pull/3311), [#3313](https://github.com/KratosDataGod/KratosForge/pull/3313), [#3318](https://github.com/KratosDataGod/KratosForge/pull/3318), [#3326](https://github.com/KratosDataGod/KratosForge/pull/3326), [#3330](https://github.com/KratosDataGod/KratosForge/pull/3330), [#3332](https://github.com/KratosDataGod/KratosForge/pull/3332), [#3333](https://github.com/KratosDataGod/KratosForge/pull/3333), [#3334](https://github.com/KratosDataGod/KratosForge/pull/3334), [#3340](https://github.com/KratosDataGod/KratosForge/pull/3340), [#3345](https://github.com/KratosDataGod/KratosForge/pull/3345), [#3358](https://github.com/KratosDataGod/KratosForge/pull/3358), [#3359](https://github.com/KratosDataGod/KratosForge/pull/3359), [#3375](https://github.com/KratosDataGod/KratosForge/pull/3375), [#3381](https://github.com/KratosDataGod/KratosForge/pull/3381), [#3396](https://github.com/KratosDataGod/KratosForge/pull/3396), [#3398](https://github.com/KratosDataGod/KratosForge/pull/3398), [#3399](https://github.com/KratosDataGod/KratosForge/pull/3399), [#3407](https://github.com/KratosDataGod/KratosForge/pull/3407), [#3414](https://github.com/KratosDataGod/KratosForge/pull/3414), [#3415](https://github.com/KratosDataGod/KratosForge/pull/3415), [#3416](https://github.com/KratosDataGod/KratosForge/pull/3416), [#3426](https://github.com/KratosDataGod/KratosForge/pull/3426), [#3434](https://github.com/KratosDataGod/KratosForge/pull/3434), [#3444](https://github.com/KratosDataGod/KratosForge/pull/3444), [#3449](https://github.com/KratosDataGod/KratosForge/pull/3449), [#3452](https://github.com/KratosDataGod/KratosForge/pull/3452), [#3454](https://github.com/KratosDataGod/KratosForge/pull/3454), [#3455](https://github.com/KratosDataGod/KratosForge/pull/3455), [#3458](https://github.com/KratosDataGod/KratosForge/pull/3458), [#3459](https://github.com/KratosDataGod/KratosForge/pull/3459), [#3465](https://github.com/KratosDataGod/KratosForge/pull/3465), [#3466](https://github.com/KratosDataGod/KratosForge/pull/3466), [#3467](https://github.com/KratosDataGod/KratosForge/pull/3467), [#3470](https://github.com/KratosDataGod/KratosForge/pull/3470), [#3472](https://github.com/KratosDataGod/KratosForge/pull/3472), [#3473](https://github.com/KratosDataGod/KratosForge/pull/3473), [#3474](https://github.com/KratosDataGod/KratosForge/pull/3474), [#3477](https://github.com/KratosDataGod/KratosForge/pull/3477), [#3481](https://github.com/KratosDataGod/KratosForge/pull/3481), [#3487](https://github.com/KratosDataGod/KratosForge/pull/3487), [#3492](https://github.com/KratosDataGod/KratosForge/pull/3492), [#3500](https://github.com/KratosDataGod/KratosForge/pull/3500), [#3501](https://github.com/KratosDataGod/KratosForge/pull/3501), [#3506](https://github.com/KratosDataGod/KratosForge/pull/3506), [#3508](https://github.com/KratosDataGod/KratosForge/pull/3508), [#3510](https://github.com/KratosDataGod/KratosForge/pull/3510), [#3516](https://github.com/KratosDataGod/KratosForge/pull/3516), [#3518](https://github.com/KratosDataGod/KratosForge/pull/3518), [#3523](https://github.com/KratosDataGod/KratosForge/pull/3523), [#3525](https://github.com/KratosDataGod/KratosForge/pull/3525), [#3529](https://github.com/KratosDataGod/KratosForge/pull/3529), [#3534](https://github.com/KratosDataGod/KratosForge/pull/3534), [#3535](https://github.com/KratosDataGod/KratosForge/pull/3535), [#3536](https://github.com/KratosDataGod/KratosForge/pull/3536), [#3541](https://github.com/KratosDataGod/KratosForge/pull/3541), [#3542](https://github.com/KratosDataGod/KratosForge/pull/3542), [#3548](https://github.com/KratosDataGod/KratosForge/pull/3548), [#3549](https://github.com/KratosDataGod/KratosForge/pull/3549), [#3551](https://github.com/KratosDataGod/KratosForge/pull/3551), [#3553](https://github.com/KratosDataGod/KratosForge/pull/3553), [#3554](https://github.com/KratosDataGod/KratosForge/pull/3554), [#3555](https://github.com/KratosDataGod/KratosForge/pull/3555), [#3558](https://github.com/KratosDataGod/KratosForge/pull/3558), [#3560](https://github.com/KratosDataGod/KratosForge/pull/3560), [#3564](https://github.com/KratosDataGod/KratosForge/pull/3564), [#3566](https://github.com/KratosDataGod/KratosForge/pull/3566), [#3572](https://github.com/KratosDataGod/KratosForge/pull/3572), [#3574](https://github.com/KratosDataGod/KratosForge/pull/3574), [#3577](https://github.com/KratosDataGod/KratosForge/pull/3577), [#3578](https://github.com/KratosDataGod/KratosForge/pull/3578), [#3589](https://github.com/KratosDataGod/KratosForge/pull/3589), [#3597](https://github.com/KratosDataGod/KratosForge/pull/3597), [#3599](https://github.com/KratosDataGod/KratosForge/pull/3599), [#3601](https://github.com/KratosDataGod/KratosForge/pull/3601), [#3604](https://github.com/KratosDataGod/KratosForge/pull/3604), [#3605](https://github.com/KratosDataGod/KratosForge/pull/3605), [#3611](https://github.com/KratosDataGod/KratosForge/pull/3611), [#3616](https://github.com/KratosDataGod/KratosForge/pull/3616), [#3618](https://github.com/KratosDataGod/KratosForge/pull/3618), [#3623](https://github.com/KratosDataGod/KratosForge/pull/3623), [#3624](https://github.com/KratosDataGod/KratosForge/pull/3624), [#3628](https://github.com/KratosDataGod/KratosForge/pull/3628), [#3636](https://github.com/KratosDataGod/KratosForge/pull/3636), [#3638](https://github.com/KratosDataGod/KratosForge/pull/3638), [#3640](https://github.com/KratosDataGod/KratosForge/pull/3640), [#3641](https://github.com/KratosDataGod/KratosForge/pull/3641), [#3642](https://github.com/KratosDataGod/KratosForge/pull/3642), [#3653](https://github.com/KratosDataGod/KratosForge/pull/3653), [#3655](https://github.com/KratosDataGod/KratosForge/pull/3655), [#3657](https://github.com/KratosDataGod/KratosForge/pull/3657), [#3661](https://github.com/KratosDataGod/KratosForge/pull/3661), [#3664](https://github.com/KratosDataGod/KratosForge/pull/3664), [#3665](https://github.com/KratosDataGod/KratosForge/pull/3665), [#3670](https://github.com/KratosDataGod/KratosForge/pull/3670), [#3677](https://github.com/KratosDataGod/KratosForge/pull/3677), [#3679](https://github.com/KratosDataGod/KratosForge/pull/3679), [#3680](https://github.com/KratosDataGod/KratosForge/pull/3680), [#3681](https://github.com/KratosDataGod/KratosForge/pull/3681), [#3685](https://github.com/KratosDataGod/KratosForge/pull/3685), [#3688](https://github.com/KratosDataGod/KratosForge/pull/3688), [#3689](https://github.com/KratosDataGod/KratosForge/pull/3689), [#3690](https://github.com/KratosDataGod/KratosForge/pull/3690), [#3691](https://github.com/KratosDataGod/KratosForge/pull/3691), [#3692](https://github.com/KratosDataGod/KratosForge/pull/3692), [#3693](https://github.com/KratosDataGod/KratosForge/pull/3693), [#3698](https://github.com/KratosDataGod/KratosForge/pull/3698), [#3702](https://github.com/KratosDataGod/KratosForge/pull/3702), [#3705](https://github.com/KratosDataGod/KratosForge/pull/3705), [#3706](https://github.com/KratosDataGod/KratosForge/pull/3706), [#3707](https://github.com/KratosDataGod/KratosForge/pull/3707), [#3710](https://github.com/KratosDataGod/KratosForge/pull/3710), [#3712](https://github.com/KratosDataGod/KratosForge/pull/3712), [#3713](https://github.com/KratosDataGod/KratosForge/pull/3713), [#3716](https://github.com/KratosDataGod/KratosForge/pull/3716), [#3718](https://github.com/KratosDataGod/KratosForge/pull/3718), [#3721](https://github.com/KratosDataGod/KratosForge/pull/3721), [#3725](https://github.com/KratosDataGod/KratosForge/pull/3725), [#3730](https://github.com/KratosDataGod/KratosForge/pull/3730), [#3732](https://github.com/KratosDataGod/KratosForge/pull/3732), [#3733](https://github.com/KratosDataGod/KratosForge/pull/3733), [#3734](https://github.com/KratosDataGod/KratosForge/pull/3734), [#3735](https://github.com/KratosDataGod/KratosForge/pull/3735), [#3736](https://github.com/KratosDataGod/KratosForge/pull/3736), [#3739](https://github.com/KratosDataGod/KratosForge/pull/3739), [#3740](https://github.com/KratosDataGod/KratosForge/pull/3740)
- **Story issues:** [#910](https://github.com/KratosDataGod/KratosForge/issues/910), [#916](https://github.com/KratosDataGod/KratosForge/issues/916), [#927](https://github.com/KratosDataGod/KratosForge/issues/927), [#935](https://github.com/KratosDataGod/KratosForge/issues/935), [#936](https://github.com/KratosDataGod/KratosForge/issues/936), [#963](https://github.com/KratosDataGod/KratosForge/issues/963), [#964](https://github.com/KratosDataGod/KratosForge/issues/964), [#965](https://github.com/KratosDataGod/KratosForge/issues/965), [#968](https://github.com/KratosDataGod/KratosForge/issues/968), [#1049](https://github.com/KratosDataGod/KratosForge/issues/1049), [#1087](https://github.com/KratosDataGod/KratosForge/issues/1087)
- **Acceptance criteria:**
    - As defined in HD-001..057 by its owning thread
    - Overlapping items here follow the owner named in that backlog

### PB-124

**Enterprise audit remediation (EA backlog)** · P0 (score 1.75) · L · confidence Medium · In progress

- **Problem:** The enterprise engineering audit (#1571) scored readiness 54/100 and found defects in data integrity, engine compatibility, release integrity and operations that a Fortune 100 rollout needs closed.
- **Proposed capability:** Each EA-nnn finding in docs/audits/REMEDIATION_BACKLOG.md fixed or recorded as an explicit refusal or limitation, with a test per fix, and the readiness scorecard re-scored.
- **Current-state evidence:** Audit baseline, scorecard and remediation backlog (#1571, docs/audits/) at b75dcf5; progress table updated in #1638; Fixes merged on main at 375e27c4: EA-001 value-changing appends stop (#1576, #1600); EA-003, EA-004, EA-012 to EA-017 Spark semantics; EA-008, EA-011, EA-023 schedules and the agent queue; EA-020 hashed engine build (#1573, #1636, #1637); EA-021 log bounds; EA-022 durable saves; EA-025 OneLake clock for leases; EA-027 lint; EA-028 shared writers; EA-029 benchmark (#1608); Still open at this check: #1592, #1596 (EA-024 needs a Windows check before Stable), #1604, #1614; EA-009 waits on the product owner (signing, live harness); EA-030 needs a Windows PC; Tracked as its own item from 2026-11-02 at Enterprise readiness's request; it tracks fixes only, so it needed no product-owner go; Scores and the blocker flag were set to match PB-101, the hardening program it overlaps; More EA fixes merged: EA-004 sums and decimals (#1645, #1646, #1647), EA-023 (#1580), uploads and leases (#1594, #1604, #1605, #1614) on main at 9367abf7; #1592 merged (EA-022's cache half is done); damaged-file handling for the platform file and set-aside copies (#1710, #1714), the engine starts without PyYAML (#1723), agent takeover on OneLake's clock (#1709) on main at 5f8144f7; A per-user MSI for Intune and Configuration Manager (#1734) on main at 9b7848eb; The audit summary now says a per-user MSI ships (#1811) on main at 03d2b53a; Audit re-scored to 64 after the P1 data-integrity fixes (#1846); one transaction helper for the workloads file, outbox, ledger and local platform file (EA-028, #1839, #1872); pages get only the Tauri permissions they use and commands answer only the app's own page (#1768, #1769); the previous build is kept until the new engine answers (#1596); updates remove partial downloads (#1836); redaction covers more key shapes and the five redactors are characterized (#1887, #1892) on main at a7631920; Enterprise install: MSI silent install, uninstall and detection, and what the support bundle collects (#1908) on main at de881016; Every outbound call works behind a corporate proxy and says why it failed (#1993); supply-chain inventory, pinned deploy base image and hashed build tools (#2050, #2055, #2058); removing a platform admin reaches every environment or says which it didn't (#2021); more redaction shapes (#1956, #1958) on main at c750da45; Prod and confirmed actions write their audit line first and don't run without it (#2205); an authorization matrix lists every state-changing call and its check (#2045); refused changes and returned failures leave audit rows (#2196, #2231); SBOMs cover npm and Python with checksums (#2191) on main at e5e6bec4; Hardening from the weekly review (WR-201, WR-202, WR-503): retry loops through retrying.py (#2330, #2342), Fabric errors name what to do (#2335), UI errors name a next step with a guard (#2325), lost-reply writes never made twice (#2345), audit exports IT can check (#2336), lock files scanned (#2315), sign-in and profile-disk messages (#2317, #2316, #2369, #2343) on main at d5a867c0; Every outbound request retries throttling or says why it's sent once (#2394); Fabric reads sent as POST retry like a GET (#2391); lists follow continuationToken (#2382); CI scans for secrets with a reviewed allow-list (#2384, #2387); a memory soak in CI, advisory, on Linux and Windows (#2381, #2386); out of memory under a Windows job-object cap (#2392) on main at 5d2fc045; Secret scan in CI: commit ids aren't findings, and a pull request's reviewers are warned about filter changes and values added then removed (#2398, #2399, #2400); the agent's crash log tells a crash from a handled fault (#2405, #2407, #2418); expired local copies swept daily (#2401, #2403); a full disk tested on a real Windows volume (#2413) on main at 17e7ea06; Sign-in survives a damaged saved sign-in, an unreachable Microsoft sign-in and a late refusal (#2444, #2484, #2498); Windows proxy with PAC and WPAD (#2436); tools started by full path (#2470, #2476); agent queue holds work with its reason (#2432, #2465); the app's stores tested after a killed writer (#2426, #2485); MSI lifecycle on the Windows runner (#2420) on main at 47416473; CI installs engine packages from hashed lock files (#2517); workflows pin actions to a commit with scoped tokens (#2514); the shell's Rust crates gated by clippy and cargo-deny (#2509); an unreadable request line gets an error reply instead of ending the engine (#2501); a republish inside Fabric's publish cooldown waits and is sent once more (#2523) on main at 86c07814; Application control names AppLocker or WDAC when a file is blocked (#2536); Windows FIPS policy explained and the engine's ids run under a FIPS stand-in (#2532); Fabric and OneLake errors cite a request id only when one was sent (#2534, #2538); every CI job installs from hashed locks (#2525) on main at 7c3dbd0e; Engine in a folder only administrators can write, by policy (#2198, Preview); Activity says when the app stopped the engine on purpose (#2586) on main at af7d786b; Base64 from the app and from definitions is decoded strictly everywhere (#2636) on main at 7178e900; Correctness fixes: a rooted source path is local on Windows (#2651), shortcut request times compared as times (#2652), SQL parity checks compare whole numbers exactly (#2653) on main at b76c42d2; CI audits main's dependency locks every 6 hours (#2681) on main at a13d0a0f; A data dictionary file csv can't parse is refused with the usual error (#2730); the shared schedule id limit is read from one place (#2725) on main at 7bd752a5; Every SQLite store commits durably through one helper (#2774); OneLake table addresses are built in one checked place (#2784); each agent start-log stop names its runbook section (#2752); an install line below blank lines is reported on its own line (#2776) on main at 58a112e4; Names, ids and sign-ins are checked whole, so a value ending in a line break is refused (#2821, #2823, #2827, #2834, #2849) on main at 80cebf61; Untested Fabric writes are tagged Preview and every Fabric write is guarded (#2875); engine methods with no screen wait for a recorded go-ahead (#2871); fullmatch checks finished (#2853, #2859, #2869); container free memory counts inactive file cache (#2903); a build-time advisory allowed to 2026-12-17 (#2897) on main at 8838a247; Notebook cells wait for the typed name before changing or overwriting a Prod-marked workspace (#2929, #2951, the product owner's card 2026-11-17); approvals and notices are atomic and audited (#2926, #2927); app update and Windows folder hardening (#2917, #2948, #2961); Optimize, Vacuum and Z-Order failure paths recorded (#2916); settings history prompt fixed (#2942) on main at 7be2906d; A delete, removed access or replace go-ahead runs only once audited (#3008); notices never sent twice (#3032); a guard over every policy-lockable setting (#2946); Maintain's Optimize stops on a Blocked capacity (#2947); a refused Windows save names the program holding the file (#2974) on main at ad1ac4cf; Prod schedules and agent Prod jobs write their started line first (#3068); audit trail tamper tests (#3044); retention purges keep the record at the limit (#3051); Windows hardening for read-only saves, network paths and clock changes (#3012); quiet hours refuse bad times (#3042); Optimize asks first on a capacity warning (#3038) on main at 1719d5db; Every Prod write path listed with its guard, two gaps closed (#3100, WR-248); Prod PC schedules decide fail-closed before the overlap lock (#3091); the audit trail's end anchored in the Windows event log (#3088); a locked alerts outbox never sends twice (#3072); Windows hardening for failed updates and power cuts (#3086) on main at 75bf5b39; Promote, rollback and restore wait for the Prod workspace's typed name (#3114, WR-250), also for a workspace another project named Prod (#3129, WR-251); Save as table in Prod asks for the name (#3111, WR-249); every setting classed loosening or restricting, and bad policy fails closed (#3125); notices not resent after a 5xx that may have arrived (#3126); VACUUM and OPTIMIZE clock-skew and commit-race hardening (#3093, #3127) on main at bdb6f251; Rollback and restore typed-name dialogs say why they ask (#3144, WR-252); settings load when a removed policy file's saved copy is briefly held (#3139) on main at ea988e99; Every cell write path waits for a Prod workspace's name (#3168, WR-131), also from threads and control handlers (#3005); Group Policy values fail closed and the shell uses only the built-in engine source when policy can't be read (#3177, #3153); audit checks survive moved and rotated files (#3158); local files stay out of OneDrive (#3191); maintenance and Compact hardening (#3173, #3203); privacy inventory test (#3159); a CU hours threshold of 0 turns the risk warning off (#3202) on main at 0fdeb4d7; The secret scan reads a file too deep for YAML line by line instead of crashing (#3174) on main at 293fb38d; Every Prod, approve, confirm and typed-name action proven to fail closed (#3224, WR-410); delete-my-data removes every inventoried store (#3267, WR-412); link and pairing fuzz (#3268, WR-413); junk replies from Fabric, OneLake, Databricks and Snowflake refused by name (#3241); Windows hardening (#3240); the audit trail says when the event log couldn't record its end (#3225) on main at a73ebb71; Governance errors name the setting and what IT can do (#3319, WR-414); command-line pipeline runs use the audited, fail-closed call (#3321, WR-416); stricter checks for backups, samples, CSV export and redaction (#3312); SQL text fuzz (#3247) and reader fuzz round 3 (#3232) on main at 84a36dd6; Command-line restore is audited and restore leaves the audit trails as they are (#3325, WR-418) on main at b4bc548d; Policy and trust edge tests (#3363, WR-417; #3383, WR-419); damaged Git folder, Databricks bundle and app state files refused by name (#3379, #3380) on main at 3b422564; A person's own settings never loosen an organization's policy (#3406, WR-421); mutation batch 520 for policy trust, audit chain, SQL policy and secret redaction (#3405, WR-420) on main at 42631cfc; Fuzz of Delta logs, variable libraries, pipeline imports, App Studio and skins (#3450); Windows hardening rounds 7 and 8: quick shutdown, device names, held files and dropped OneLake uploads (#3443) on main at 26c78c04; Remediation progress re-checked row by row: EA-028 multi-file changes through one transaction helper (#1839, #1872), EA-030 Narrator checklist written (#1930) with the pass still to do on a Windows PC, EA-024 merged (#1596) but not yet checked on Windows, EA-009 still blocked on the maintainer (signing identity check, live harness run); EA-016 accepted by the product owner as a documented limitation (Polars and other native code finish before Cancel takes effect), 2026-11-29; Secret values shown masked in every view, with property tests (#3485, WR-422); logs and receipts mask remembered secrets in long lines and encoded forms (#3486, WR-424); EA-016 closed as a documented limitation and progress re-checked (#3484) on main at ba0bcac7; Enterprise hardening WR-420 to WR-428 all merged: policy keys follow their documented classification (#3520, WR-423), list restrictions take their safest value while Group Policy can't be read (#3526, WR-425), receipt exports mask secrets a kernel read (#3503, WR-426), a Windows check that a failed update rolls back (#3502, WR-427, EA-024; Chris still runs it on his PC), each Group Policy template setting reaches the app (#3517, WR-428) on main at ef315da8; Reviewer follow-ups for WR-426 to WR-428 (#3631, WR-430) on main at afdd92f3; A secret a Databricks Connect cell reads is masked by the engine (#3630, WR-429) on main at d126dc08; A secret read through the SDK's secrets.get_secret is masked too (#3678, WR-431) on main at 5d5a87c0; Secret masking: unpadded secrets API values decoded, every value sent to the engine fits a line it reads (#3722, #3737, WR-432, WR-433) on main at 40082b8f
- **Inventory features:** [FEAT-SHL-01](FEATURE_INVENTORY.md#feat-shl-01)
- **Dependencies:** none
- **Owner:** Enterprise readiness (EA-001..030)
- **Mandatory (blocker):** EA-001 (appends quietly changed values in lakehouse tables) and EA-020 (engine packages and sources installed without hash checks) are data-integrity and release-integrity defects; AGENTS.md requires protecting OneLake data and update provenance.
- **Merged duplicates:** Overlaps PB-101 (codebase audit and hardening): where an EA item repeats an earlier HD finding, REMEDIATION_BACKLOG.md cites it
- **Pull requests:** [#1571](https://github.com/KratosDataGod/KratosForge/pull/1571), [#1572](https://github.com/KratosDataGod/KratosForge/pull/1572), [#1573](https://github.com/KratosDataGod/KratosForge/pull/1573), [#1574](https://github.com/KratosDataGod/KratosForge/pull/1574), [#1575](https://github.com/KratosDataGod/KratosForge/pull/1575), [#1576](https://github.com/KratosDataGod/KratosForge/pull/1576), [#1578](https://github.com/KratosDataGod/KratosForge/pull/1578), [#1579](https://github.com/KratosDataGod/KratosForge/pull/1579), [#1580](https://github.com/KratosDataGod/KratosForge/pull/1580), [#1581](https://github.com/KratosDataGod/KratosForge/pull/1581), [#1582](https://github.com/KratosDataGod/KratosForge/pull/1582), [#1584](https://github.com/KratosDataGod/KratosForge/pull/1584), [#1585](https://github.com/KratosDataGod/KratosForge/pull/1585), [#1586](https://github.com/KratosDataGod/KratosForge/pull/1586), [#1588](https://github.com/KratosDataGod/KratosForge/pull/1588), [#1589](https://github.com/KratosDataGod/KratosForge/pull/1589), [#1590](https://github.com/KratosDataGod/KratosForge/pull/1590), [#1591](https://github.com/KratosDataGod/KratosForge/pull/1591), [#1592](https://github.com/KratosDataGod/KratosForge/pull/1592), [#1593](https://github.com/KratosDataGod/KratosForge/pull/1593), [#1594](https://github.com/KratosDataGod/KratosForge/pull/1594), [#1596](https://github.com/KratosDataGod/KratosForge/pull/1596), [#1597](https://github.com/KratosDataGod/KratosForge/pull/1597), [#1598](https://github.com/KratosDataGod/KratosForge/pull/1598), [#1599](https://github.com/KratosDataGod/KratosForge/pull/1599), [#1600](https://github.com/KratosDataGod/KratosForge/pull/1600), [#1601](https://github.com/KratosDataGod/KratosForge/pull/1601), [#1602](https://github.com/KratosDataGod/KratosForge/pull/1602), [#1604](https://github.com/KratosDataGod/KratosForge/pull/1604), [#1605](https://github.com/KratosDataGod/KratosForge/pull/1605), [#1606](https://github.com/KratosDataGod/KratosForge/pull/1606), [#1607](https://github.com/KratosDataGod/KratosForge/pull/1607), [#1608](https://github.com/KratosDataGod/KratosForge/pull/1608), [#1609](https://github.com/KratosDataGod/KratosForge/pull/1609), [#1613](https://github.com/KratosDataGod/KratosForge/pull/1613), [#1614](https://github.com/KratosDataGod/KratosForge/pull/1614), [#1615](https://github.com/KratosDataGod/KratosForge/pull/1615), [#1617](https://github.com/KratosDataGod/KratosForge/pull/1617), [#1624](https://github.com/KratosDataGod/KratosForge/pull/1624), [#1625](https://github.com/KratosDataGod/KratosForge/pull/1625), [#1626](https://github.com/KratosDataGod/KratosForge/pull/1626), [#1627](https://github.com/KratosDataGod/KratosForge/pull/1627), [#1630](https://github.com/KratosDataGod/KratosForge/pull/1630), [#1636](https://github.com/KratosDataGod/KratosForge/pull/1636), [#1637](https://github.com/KratosDataGod/KratosForge/pull/1637), [#1638](https://github.com/KratosDataGod/KratosForge/pull/1638), [#1645](https://github.com/KratosDataGod/KratosForge/pull/1645), [#1646](https://github.com/KratosDataGod/KratosForge/pull/1646), [#1647](https://github.com/KratosDataGod/KratosForge/pull/1647), [#1709](https://github.com/KratosDataGod/KratosForge/pull/1709), [#1710](https://github.com/KratosDataGod/KratosForge/pull/1710), [#1714](https://github.com/KratosDataGod/KratosForge/pull/1714), [#1723](https://github.com/KratosDataGod/KratosForge/pull/1723), [#1734](https://github.com/KratosDataGod/KratosForge/pull/1734), [#1768](https://github.com/KratosDataGod/KratosForge/pull/1768), [#1769](https://github.com/KratosDataGod/KratosForge/pull/1769), [#1811](https://github.com/KratosDataGod/KratosForge/pull/1811), [#1836](https://github.com/KratosDataGod/KratosForge/pull/1836), [#1839](https://github.com/KratosDataGod/KratosForge/pull/1839), [#1846](https://github.com/KratosDataGod/KratosForge/pull/1846), [#1872](https://github.com/KratosDataGod/KratosForge/pull/1872), [#1887](https://github.com/KratosDataGod/KratosForge/pull/1887), [#1892](https://github.com/KratosDataGod/KratosForge/pull/1892), [#1908](https://github.com/KratosDataGod/KratosForge/pull/1908), [#1930](https://github.com/KratosDataGod/KratosForge/pull/1930), [#1956](https://github.com/KratosDataGod/KratosForge/pull/1956), [#1958](https://github.com/KratosDataGod/KratosForge/pull/1958), [#1993](https://github.com/KratosDataGod/KratosForge/pull/1993), [#2021](https://github.com/KratosDataGod/KratosForge/pull/2021), [#2045](https://github.com/KratosDataGod/KratosForge/pull/2045), [#2050](https://github.com/KratosDataGod/KratosForge/pull/2050), [#2055](https://github.com/KratosDataGod/KratosForge/pull/2055), [#2058](https://github.com/KratosDataGod/KratosForge/pull/2058), [#2072](https://github.com/KratosDataGod/KratosForge/pull/2072), [#2078](https://github.com/KratosDataGod/KratosForge/pull/2078), [#2143](https://github.com/KratosDataGod/KratosForge/pull/2143), [#2148](https://github.com/KratosDataGod/KratosForge/pull/2148), [#2161](https://github.com/KratosDataGod/KratosForge/pull/2161), [#2185](https://github.com/KratosDataGod/KratosForge/pull/2185), [#2188](https://github.com/KratosDataGod/KratosForge/pull/2188), [#2191](https://github.com/KratosDataGod/KratosForge/pull/2191), [#2196](https://github.com/KratosDataGod/KratosForge/pull/2196), [#2198](https://github.com/KratosDataGod/KratosForge/pull/2198), [#2205](https://github.com/KratosDataGod/KratosForge/pull/2205), [#2207](https://github.com/KratosDataGod/KratosForge/pull/2207), [#2220](https://github.com/KratosDataGod/KratosForge/pull/2220), [#2223](https://github.com/KratosDataGod/KratosForge/pull/2223), [#2228](https://github.com/KratosDataGod/KratosForge/pull/2228), [#2230](https://github.com/KratosDataGod/KratosForge/pull/2230), [#2231](https://github.com/KratosDataGod/KratosForge/pull/2231), [#2233](https://github.com/KratosDataGod/KratosForge/pull/2233), [#2236](https://github.com/KratosDataGod/KratosForge/pull/2236), [#2256](https://github.com/KratosDataGod/KratosForge/pull/2256), [#2262](https://github.com/KratosDataGod/KratosForge/pull/2262), [#2280](https://github.com/KratosDataGod/KratosForge/pull/2280), [#2281](https://github.com/KratosDataGod/KratosForge/pull/2281), [#2282](https://github.com/KratosDataGod/KratosForge/pull/2282), [#2285](https://github.com/KratosDataGod/KratosForge/pull/2285), [#2287](https://github.com/KratosDataGod/KratosForge/pull/2287), [#2291](https://github.com/KratosDataGod/KratosForge/pull/2291), [#2294](https://github.com/KratosDataGod/KratosForge/pull/2294), [#2300](https://github.com/KratosDataGod/KratosForge/pull/2300), [#2315](https://github.com/KratosDataGod/KratosForge/pull/2315), [#2316](https://github.com/KratosDataGod/KratosForge/pull/2316), [#2317](https://github.com/KratosDataGod/KratosForge/pull/2317), [#2319](https://github.com/KratosDataGod/KratosForge/pull/2319), [#2325](https://github.com/KratosDataGod/KratosForge/pull/2325), [#2329](https://github.com/KratosDataGod/KratosForge/pull/2329), [#2330](https://github.com/KratosDataGod/KratosForge/pull/2330), [#2335](https://github.com/KratosDataGod/KratosForge/pull/2335), [#2336](https://github.com/KratosDataGod/KratosForge/pull/2336), [#2339](https://github.com/KratosDataGod/KratosForge/pull/2339), [#2341](https://github.com/KratosDataGod/KratosForge/pull/2341), [#2342](https://github.com/KratosDataGod/KratosForge/pull/2342), [#2343](https://github.com/KratosDataGod/KratosForge/pull/2343), [#2345](https://github.com/KratosDataGod/KratosForge/pull/2345), [#2350](https://github.com/KratosDataGod/KratosForge/pull/2350), [#2369](https://github.com/KratosDataGod/KratosForge/pull/2369), [#2374](https://github.com/KratosDataGod/KratosForge/pull/2374), [#2381](https://github.com/KratosDataGod/KratosForge/pull/2381), [#2382](https://github.com/KratosDataGod/KratosForge/pull/2382), [#2384](https://github.com/KratosDataGod/KratosForge/pull/2384), [#2386](https://github.com/KratosDataGod/KratosForge/pull/2386), [#2387](https://github.com/KratosDataGod/KratosForge/pull/2387), [#2391](https://github.com/KratosDataGod/KratosForge/pull/2391), [#2392](https://github.com/KratosDataGod/KratosForge/pull/2392), [#2394](https://github.com/KratosDataGod/KratosForge/pull/2394), [#2398](https://github.com/KratosDataGod/KratosForge/pull/2398), [#2399](https://github.com/KratosDataGod/KratosForge/pull/2399), [#2400](https://github.com/KratosDataGod/KratosForge/pull/2400), [#2401](https://github.com/KratosDataGod/KratosForge/pull/2401), [#2403](https://github.com/KratosDataGod/KratosForge/pull/2403), [#2405](https://github.com/KratosDataGod/KratosForge/pull/2405), [#2407](https://github.com/KratosDataGod/KratosForge/pull/2407), [#2413](https://github.com/KratosDataGod/KratosForge/pull/2413), [#2415](https://github.com/KratosDataGod/KratosForge/pull/2415), [#2418](https://github.com/KratosDataGod/KratosForge/pull/2418), [#2420](https://github.com/KratosDataGod/KratosForge/pull/2420), [#2426](https://github.com/KratosDataGod/KratosForge/pull/2426), [#2427](https://github.com/KratosDataGod/KratosForge/pull/2427), [#2429](https://github.com/KratosDataGod/KratosForge/pull/2429), [#2431](https://github.com/KratosDataGod/KratosForge/pull/2431), [#2432](https://github.com/KratosDataGod/KratosForge/pull/2432), [#2436](https://github.com/KratosDataGod/KratosForge/pull/2436), [#2440](https://github.com/KratosDataGod/KratosForge/pull/2440), [#2442](https://github.com/KratosDataGod/KratosForge/pull/2442), [#2444](https://github.com/KratosDataGod/KratosForge/pull/2444), [#2458](https://github.com/KratosDataGod/KratosForge/pull/2458), [#2460](https://github.com/KratosDataGod/KratosForge/pull/2460), [#2465](https://github.com/KratosDataGod/KratosForge/pull/2465), [#2470](https://github.com/KratosDataGod/KratosForge/pull/2470), [#2476](https://github.com/KratosDataGod/KratosForge/pull/2476), [#2484](https://github.com/KratosDataGod/KratosForge/pull/2484), [#2485](https://github.com/KratosDataGod/KratosForge/pull/2485), [#2494](https://github.com/KratosDataGod/KratosForge/pull/2494), [#2498](https://github.com/KratosDataGod/KratosForge/pull/2498), [#2501](https://github.com/KratosDataGod/KratosForge/pull/2501), [#2509](https://github.com/KratosDataGod/KratosForge/pull/2509), [#2514](https://github.com/KratosDataGod/KratosForge/pull/2514), [#2517](https://github.com/KratosDataGod/KratosForge/pull/2517), [#2523](https://github.com/KratosDataGod/KratosForge/pull/2523), [#2525](https://github.com/KratosDataGod/KratosForge/pull/2525), [#2532](https://github.com/KratosDataGod/KratosForge/pull/2532), [#2534](https://github.com/KratosDataGod/KratosForge/pull/2534), [#2536](https://github.com/KratosDataGod/KratosForge/pull/2536), [#2538](https://github.com/KratosDataGod/KratosForge/pull/2538), [#2547](https://github.com/KratosDataGod/KratosForge/pull/2547), [#2548](https://github.com/KratosDataGod/KratosForge/pull/2548), [#2558](https://github.com/KratosDataGod/KratosForge/pull/2558), [#2567](https://github.com/KratosDataGod/KratosForge/pull/2567), [#2586](https://github.com/KratosDataGod/KratosForge/pull/2586), [#2634](https://github.com/KratosDataGod/KratosForge/pull/2634), [#2636](https://github.com/KratosDataGod/KratosForge/pull/2636), [#2651](https://github.com/KratosDataGod/KratosForge/pull/2651), [#2652](https://github.com/KratosDataGod/KratosForge/pull/2652), [#2653](https://github.com/KratosDataGod/KratosForge/pull/2653), [#2681](https://github.com/KratosDataGod/KratosForge/pull/2681), [#2725](https://github.com/KratosDataGod/KratosForge/pull/2725), [#2730](https://github.com/KratosDataGod/KratosForge/pull/2730), [#2752](https://github.com/KratosDataGod/KratosForge/pull/2752), [#2774](https://github.com/KratosDataGod/KratosForge/pull/2774), [#2776](https://github.com/KratosDataGod/KratosForge/pull/2776), [#2784](https://github.com/KratosDataGod/KratosForge/pull/2784), [#2821](https://github.com/KratosDataGod/KratosForge/pull/2821), [#2823](https://github.com/KratosDataGod/KratosForge/pull/2823), [#2827](https://github.com/KratosDataGod/KratosForge/pull/2827), [#2834](https://github.com/KratosDataGod/KratosForge/pull/2834), [#2849](https://github.com/KratosDataGod/KratosForge/pull/2849), [#2853](https://github.com/KratosDataGod/KratosForge/pull/2853), [#2859](https://github.com/KratosDataGod/KratosForge/pull/2859), [#2869](https://github.com/KratosDataGod/KratosForge/pull/2869), [#2871](https://github.com/KratosDataGod/KratosForge/pull/2871), [#2875](https://github.com/KratosDataGod/KratosForge/pull/2875), [#2897](https://github.com/KratosDataGod/KratosForge/pull/2897), [#2903](https://github.com/KratosDataGod/KratosForge/pull/2903), [#2916](https://github.com/KratosDataGod/KratosForge/pull/2916), [#2917](https://github.com/KratosDataGod/KratosForge/pull/2917), [#2926](https://github.com/KratosDataGod/KratosForge/pull/2926), [#2927](https://github.com/KratosDataGod/KratosForge/pull/2927), [#2929](https://github.com/KratosDataGod/KratosForge/pull/2929), [#2942](https://github.com/KratosDataGod/KratosForge/pull/2942), [#2946](https://github.com/KratosDataGod/KratosForge/pull/2946), [#2947](https://github.com/KratosDataGod/KratosForge/pull/2947), [#2948](https://github.com/KratosDataGod/KratosForge/pull/2948), [#2951](https://github.com/KratosDataGod/KratosForge/pull/2951), [#2961](https://github.com/KratosDataGod/KratosForge/pull/2961), [#2974](https://github.com/KratosDataGod/KratosForge/pull/2974), [#3005](https://github.com/KratosDataGod/KratosForge/pull/3005), [#3008](https://github.com/KratosDataGod/KratosForge/pull/3008), [#3012](https://github.com/KratosDataGod/KratosForge/pull/3012), [#3032](https://github.com/KratosDataGod/KratosForge/pull/3032), [#3038](https://github.com/KratosDataGod/KratosForge/pull/3038), [#3042](https://github.com/KratosDataGod/KratosForge/pull/3042), [#3044](https://github.com/KratosDataGod/KratosForge/pull/3044), [#3051](https://github.com/KratosDataGod/KratosForge/pull/3051), [#3068](https://github.com/KratosDataGod/KratosForge/pull/3068), [#3072](https://github.com/KratosDataGod/KratosForge/pull/3072), [#3086](https://github.com/KratosDataGod/KratosForge/pull/3086), [#3088](https://github.com/KratosDataGod/KratosForge/pull/3088), [#3091](https://github.com/KratosDataGod/KratosForge/pull/3091), [#3093](https://github.com/KratosDataGod/KratosForge/pull/3093), [#3100](https://github.com/KratosDataGod/KratosForge/pull/3100), [#3111](https://github.com/KratosDataGod/KratosForge/pull/3111), [#3114](https://github.com/KratosDataGod/KratosForge/pull/3114), [#3125](https://github.com/KratosDataGod/KratosForge/pull/3125), [#3126](https://github.com/KratosDataGod/KratosForge/pull/3126), [#3127](https://github.com/KratosDataGod/KratosForge/pull/3127), [#3129](https://github.com/KratosDataGod/KratosForge/pull/3129), [#3139](https://github.com/KratosDataGod/KratosForge/pull/3139), [#3144](https://github.com/KratosDataGod/KratosForge/pull/3144), [#3153](https://github.com/KratosDataGod/KratosForge/pull/3153), [#3158](https://github.com/KratosDataGod/KratosForge/pull/3158), [#3159](https://github.com/KratosDataGod/KratosForge/pull/3159), [#3168](https://github.com/KratosDataGod/KratosForge/pull/3168), [#3173](https://github.com/KratosDataGod/KratosForge/pull/3173), [#3174](https://github.com/KratosDataGod/KratosForge/pull/3174), [#3177](https://github.com/KratosDataGod/KratosForge/pull/3177), [#3191](https://github.com/KratosDataGod/KratosForge/pull/3191), [#3202](https://github.com/KratosDataGod/KratosForge/pull/3202), [#3203](https://github.com/KratosDataGod/KratosForge/pull/3203), [#3224](https://github.com/KratosDataGod/KratosForge/pull/3224), [#3225](https://github.com/KratosDataGod/KratosForge/pull/3225), [#3232](https://github.com/KratosDataGod/KratosForge/pull/3232), [#3240](https://github.com/KratosDataGod/KratosForge/pull/3240), [#3241](https://github.com/KratosDataGod/KratosForge/pull/3241), [#3247](https://github.com/KratosDataGod/KratosForge/pull/3247), [#3267](https://github.com/KratosDataGod/KratosForge/pull/3267), [#3268](https://github.com/KratosDataGod/KratosForge/pull/3268), [#3312](https://github.com/KratosDataGod/KratosForge/pull/3312), [#3319](https://github.com/KratosDataGod/KratosForge/pull/3319), [#3321](https://github.com/KratosDataGod/KratosForge/pull/3321), [#3325](https://github.com/KratosDataGod/KratosForge/pull/3325), [#3363](https://github.com/KratosDataGod/KratosForge/pull/3363), [#3379](https://github.com/KratosDataGod/KratosForge/pull/3379), [#3380](https://github.com/KratosDataGod/KratosForge/pull/3380), [#3383](https://github.com/KratosDataGod/KratosForge/pull/3383), [#3405](https://github.com/KratosDataGod/KratosForge/pull/3405), [#3406](https://github.com/KratosDataGod/KratosForge/pull/3406), [#3443](https://github.com/KratosDataGod/KratosForge/pull/3443), [#3450](https://github.com/KratosDataGod/KratosForge/pull/3450), [#3484](https://github.com/KratosDataGod/KratosForge/pull/3484), [#3485](https://github.com/KratosDataGod/KratosForge/pull/3485), [#3486](https://github.com/KratosDataGod/KratosForge/pull/3486), [#3502](https://github.com/KratosDataGod/KratosForge/pull/3502), [#3503](https://github.com/KratosDataGod/KratosForge/pull/3503), [#3517](https://github.com/KratosDataGod/KratosForge/pull/3517), [#3520](https://github.com/KratosDataGod/KratosForge/pull/3520), [#3526](https://github.com/KratosDataGod/KratosForge/pull/3526), [#3630](https://github.com/KratosDataGod/KratosForge/pull/3630), [#3631](https://github.com/KratosDataGod/KratosForge/pull/3631), [#3678](https://github.com/KratosDataGod/KratosForge/pull/3678), [#3722](https://github.com/KratosDataGod/KratosForge/pull/3722), [#3737](https://github.com/KratosDataGod/KratosForge/pull/3737)
- **Acceptance criteria:**
    - Every EA item in docs/audits/REMEDIATION_BACKLOG.md is merged with a test, withdrawn with a reason, or accepted by the product owner as a documented limitation
    - The scorecard in docs/audits/ENTERPRISE_READINESS.md is re-scored after EA-001, EA-002 and EA-004 merge
    - Items that need Windows or the product owner (EA-009, EA-024, EA-030) are checked there or listed as limitations
    - Private security items stay out of public docs and are closed with the security owner

### PB-131

**Let people remove Academy's runtime access grants** · P1 (score 1.84) · S · confidence Medium · Accepted

- **Problem:** The opt-in AppContainer for Academy exercise scripts grants its capability access to the person's Python runtime, and nothing removes those grants when KratosForge is uninstalled.
- **Proposed capability:** Settings > Advanced > Exercise sandbox > Remove exercise permissions removes the grants after a confirm, using revoke_runtime(); nothing is removed while an exercise runs. By Security's decision there is no uninstall step, because a grant on the app-owned engine is inert after uninstall.
- **Current-state evidence:** Grants added by #1807; revoke_runtime() exists but nothing calls it on uninstall; docs list the gap (#1808) on main at 1ca71e38; Settings > Advanced > Exercise sandbox > Remove exercise permissions removes the grant after a confirm, with a Try again for paths Windows wouldn't change (#1820); enterprise-install.md says to run it before uninstalling, and Security (2026-11-04) chose no uninstall step because grants on the app-owned engine are inert after uninstall (#1821) on main at 03d2b53a; Windows CI on #1823: test_settings_shows_the_grants_and_removes_them shows grants > 0 after an AppContainer exercise and none after Remove, with no ACE left; test_nothing_is_removed_while_an_exercise_runs (#1823) on main; Implementation review docs/product/reviews/PB-131-1820.md: Accepted (Chris chose 'Accept' on the decision card, 2026-11-05 10:37 UTC, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpB4XRzCAsSpmhCo8uxSe7Zv)
- **Inventory features:** [FEAT-DEV-04](FEATURE_INVENTORY.md#feat-dev-04), [FEAT-SHL-09](FEATURE_INVENTORY.md#feat-shl-09)
- **Dependencies:** none
- **Owner:** Academy (ACD-005b)
- **Mandatory (required):** The opt-in AppContainer (#1807) leaves access grants on the person's Python runtime after uninstall, and Academy's docs say a way to remove them must exist before it is on by default (#1808).
- **Pull requests:** [#1820](https://github.com/KratosDataGod/KratosForge/pull/1820), [#1821](https://github.com/KratosDataGod/KratosForge/pull/1821), [#1823](https://github.com/KratosDataGod/KratosForge/pull/1823)
- **Acceptance criteria:**
    - Uninstall removes every grant the AppContainer added, or a confirmed Diagnostics action does
    - Removal is idempotent and leaves no grant behind on a runtime that is still in use elsewhere
    - A test shows grants before and none after

## Reliability, Testing, and Performance

| Id | Item | Priority | Owner | Effort | State |
| --- | --- | --- | --- | --- | --- |
| [PB-002](#pb-002) | Tenant smoke test of ten core flows | P0 | Master product (unassigned) | M | In progress |
| [PB-003](#pb-003) | Prove OneLake leases and MERGE writes live | P1 | Enterprise readiness | S | In progress |
| [PB-064](#pb-064) | Per-build release assets, pinning and rollback | P1 | Enterprise readiness | M | Accepted |
| [PB-066](#pb-066) | Backup and restore of local state | P2 | Enterprise readiness | S | Accepted |
| [PB-069](#pb-069) | Compare large tables in batches | P2 | Staged roadmap | M | Accepted |
| [PB-070](#pb-070) | UI tests for the notebook editor and command bar | P2 | Master product (unassigned) | M | Accepted |
| [PB-071](#pb-071) | Run the Rust tests in CI | P1 | Codebase audit and hardening | S | Accepted |
| [PB-072](#pb-072) | Long engine calls stop blocking the app | P1 | Master product (unassigned) | L | Accepted |
| [PB-073](#pb-073) | Process kernel by default with limits | P2 | Prove | M | Accepted |
| [PB-074](#pb-074) | Release pipeline hardening | P1 | Enterprise readiness | S | Accepted |
| [PB-076](#pb-076) | Retire side by side into Prove | P2 | Prove | S | Proposed |
| [PB-103](#pb-103) | Engineering quality program | P0 | Engineering quality review | XL | In progress |
| [PB-136](#pb-136) | Process kernel by default after a clean Windows trial | P2 | Prove | S | Accepted |

### PB-002

**Tenant smoke test of ten core flows** · P0 (score 2.76) · M · confidence High · In progress

- **Problem:** Almost every Fabric-facing feature has only been tested with Fabric faked; the live test harness has never run.
- **Proposed capability:** A scripted ten-flow smoke test on the maintainer's non-production workspace, plus one live-test harness run, with results recorded in the inventory.
- **Current-state evidence:** livetest.py never run; docs/README.md lists features tried on the maintainer's tenant; The ten-flow smoke-test harness merged (#884) on main at 188d5a93; the live run waits on Chris's yes; Run 10 on the non-production Trial workspace, 2026-11-13 at e9e8e3e8: flows 1 to 6, 9, 10 and 11 passed (schema v5, 37 tables), the 401 check passed and cleanup left the workspace as it was; flow 12 failed when Fabric refused the UDF library list on update (fixed in #2591), and flows 13 to 15 were skipped. Run 11 waits on the product owner's typed go; Run 11 (product owner's typed 'yes, run it' 2026-11-17 20:53Z): local T-SQL takes a Fabric Warehouse's answers from the live check (#2922) on main at 7be2906d
- **Inventory features:** [FEAT-SHL-01](FEATURE_INVENTORY.md#feat-shl-01), [FEAT-AUTH-01](FEATURE_INVENTORY.md#feat-auth-01), [FEAT-AUTH-04](FEATURE_INVENTORY.md#feat-auth-04), [FEAT-FAB-01](FEATURE_INVENTORY.md#feat-fab-01), [FEAT-FAB-06](FEATURE_INVENTORY.md#feat-fab-06), [FEAT-FAB-07](FEATURE_INVENTORY.md#feat-fab-07), [FEAT-ONE-05](FEATURE_INVENTORY.md#feat-one-05), [FEAT-META-14](FEATURE_INVENTORY.md#feat-meta-14), [FEAT-OPS-04](FEATURE_INVENTORY.md#feat-ops-04), [FEAT-PRV-01](FEATURE_INVENTORY.md#feat-prv-01)
- **Dependencies:** Chris runs it on his non-production workspace, Overlaps HD-029 live harness run (Chris); HD-053 OneLake contract tests; HD-054 T-SQL harness and live job (Codebase audit and hardening backlog, PB-101)
- **Owner:** Master product (unassigned) (FD-101, FD-140)
- **Mandatory (blocker):** Launch to about 5,000 people needs evidence the core flows work on a real tenant.
- **Merged duplicates:** Ten-flow smoke test (honest review, 2026-10-16); Running the FD-101 harness once (enterprise readiness)
- **Pull requests:** [#884](https://github.com/KratosDataGod/KratosForge/pull/884), [#2922](https://github.com/KratosDataGod/KratosForge/pull/2922)
- **Story issues:** [#849](https://github.com/KratosDataGod/KratosForge/issues/849)
- **Implementation package:** [pr-ready/PB-002.md](pr-ready/PB-002.md)
- **Acceptance criteria:**
    - Ten flows pass or have recorded defects
    - The inventory's verification moves only for flows that passed
    - No production workspace is touched

### PB-003

**Prove OneLake leases and MERGE writes live** · P1 (score 2.08) · S · confidence Medium · In progress

- **Problem:** Leases depend on OneLake honoring conditional requests, which has never been tried.
- **Proposed capability:** The live test extended to leases, two writers and MERGE.
- **Current-state evidence:** leases.py; livetest.py lacks lease and MERGE checks; Live-test checks for a second writer refused by the lease and a Fabric-safe MERGE merged (#892) on main at 188d5a93; not run on a tenant
- **Inventory features:** [FEAT-ORC-03](FEATURE_INVENTORY.md#feat-orc-03), [FEAT-ONE-05](FEATURE_INVENTORY.md#feat-one-05)
- **Dependencies:** [PB-002](#pb-002), Overlaps HD-016 cross-process leases; HD-029 live harness run (Codebase audit and hardening backlog, PB-101)
- **Owner:** Enterprise readiness (FD-101)
- **Mandatory (required):** If OneLake ignores conditional requests, concurrent writers can overwrite data.
- **Pull requests:** [#892](https://github.com/KratosDataGod/KratosForge/pull/892)
- **Story issues:** [#887](https://github.com/KratosDataGod/KratosForge/issues/887)
- **Acceptance criteria:**
    - A second writer is refused while a lease is held on OneLake
    - A MERGE write on OneLake passes the profile check

### PB-064

**Per-build release assets, pinning and rollback** · P1 (score 1.72) · M · confidence Medium · Accepted

- **Problem:** Only the newest build per channel exists, so IT can't pin or roll back.
- **Proposed capability:** Keep each build's assets and let policy pin a version.
- **Current-state evidence:** ci.yml release job replaces assets; promote.yml; No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted with Documented Limitations (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4); limitations: There's no policy setting to pin one build. IT turns off auto_update and installs the build it wants instead. The inventory's REL-01 limitations are out of date.
- **Inventory features:** [FEAT-REL-01](FEATURE_INVENTORY.md#feat-rel-01), [FEAT-SHL-09](FEATURE_INVENTORY.md#feat-shl-09)
- **Dependencies:** Overlaps HD-022 no downgrade, keep the previous exe; HD-028 per-build releases for pinning and rollback (Codebase audit and hardening backlog, PB-101)
- **Owner:** Enterprise readiness (FD-104)
- **Mandatory (required):** Enterprise update control needs rollback.
- **Pull requests:** [#241](https://github.com/KratosDataGod/KratosForge/pull/241)
- **Acceptance criteria:**
    - A previous build can be installed and pinned by policy
    - Promote to stable names the build it promotes

### PB-066

**Backup and restore of local state** · P2 (score 1.84) · S · confidence High · Accepted

- **Problem:** Settings, schedules, queue and receipts can't be backed up.
- **Proposed capability:** Built in PR #91 (FD-126).
- **Current-state evidence:** PR #91 merged; awaiting implementation review; No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4)
- **Inventory features:** [FEAT-ADM-03](FEATURE_INVENTORY.md#feat-adm-03)
- **Dependencies:** Overlaps HD-005 restore removes the stale WAL and verifies (P0) (Codebase audit and hardening backlog, PB-101)
- **Owner:** Enterprise readiness (FD-126)
- **Pull requests:** [#91](https://github.com/KratosDataGod/KratosForge/pull/91)
- **Acceptance criteria:**
    - As defined in FD-126

### PB-069

**Compare large tables in batches** · P2 (score 1.99) · M · confidence Medium · Accepted

- **Problem:** Environment compare reads whole tables.
- **Proposed capability:** Batched or sampled compare.
- **Current-state evidence:** meta/compare.py; Above 5,000,000 rows the compare streams counts, totals and a row checksum through DuckDB (#897) on main at b19b7456; No implementation review; checked against product data and main in acceptance batch 2 of 2026-10-29 (product-management/in-review-acceptance-batch-2.html): Accepted with Documented Limitations (Chris chose 'Accept all as recommended' on the decision card, 2026-10-30, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpKnZygxfq5AA9Hd5e1zTC9b); limitations: Above 5,000,000 rows a compare says whether tables differ (counts, totals, a row checksum), not which rows.
- **Inventory features:** [FEAT-META-08](FEATURE_INVENTORY.md#feat-meta-08)
- **Dependencies:** none
- **Owner:** Staged roadmap (FD-114)
- **Pull requests:** [#897](https://github.com/KratosDataGod/KratosForge/pull/897)
- **Story issues:** [#888](https://github.com/KratosDataGod/KratosForge/issues/888)
- **Acceptance criteria:**
    - Compare of a table larger than memory finishes

### PB-070

**UI tests for the notebook editor and command bar** · P2 (score 2.07) · M · confidence High · Accepted

- **Problem:** UI tests check parsing, names and a few behaviors; the editor and keyboard flows have none.
- **Proposed capability:** Behavior tests for the editor, command mode and command bar.
- **Current-state evidence:** app/tests/ui.test.cjs has 23 tests; command-bar.test.cjs adds Ctrl+K browser tests; editor and command mode tests already existed on main at b19b7456; No implementation review; checked against product data and main in acceptance batch 2 of 2026-10-29 (product-management/in-review-acceptance-batch-2.html): Accepted (Chris chose 'Accept all as recommended' on the decision card, 2026-10-30, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpKnZygxfq5AA9Hd5e1zTC9b)
- **Inventory features:** [FEAT-NB-01](FEATURE_INVENTORY.md#feat-nb-01), [FEAT-SHL-04](FEATURE_INVENTORY.md#feat-shl-04)
- **Dependencies:** Overlaps HD-052 browser tests in CI (Codebase audit and hardening backlog, PB-101)
- **Owner:** Master product (unassigned)
- **Pull requests:** [#879](https://github.com/KratosDataGod/KratosForge/pull/879)
- **Story issues:** [#860](https://github.com/KratosDataGod/KratosForge/issues/860)
- **Acceptance criteria:**
    - Editor, command mode and Ctrl+K have tests that fail on regressions

### PB-071

**Run the Rust tests in CI** · P1 (score 2.45) · S · confidence High · Accepted

- **Problem:** The Rust shell has tests (watchdog, sign-in, integrity) that CI never runs.
- **Proposed capability:** A Windows cargo test job.
- **Current-state evidence:** ci.yml has cargo audit and cargo build, no cargo test; cargo test failed to build on Linux (gdk-3.0); No implementation review; checked against product data and main in the acceptance batch of 2026-10-28 (product-management/in-review-acceptance-batch.html): Accepted (Chris 'I approve all of these move these forward', 2026-10-28, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpFeQHvbSrE9FwPZyTzr8ao4)
- **Inventory features:** [FEAT-SHL-03](FEATURE_INVENTORY.md#feat-shl-03), [FEAT-SHL-09](FEATURE_INVENTORY.md#feat-shl-09), [FEAT-FAB-05](FEATURE_INVENTORY.md#feat-fab-05), [FEAT-REL-01](FEATURE_INVENTORY.md#feat-rel-01)
- **Dependencies:** Overlaps HD-011 cargo test runs in CI (Codebase audit and hardening backlog, PB-101)
- **Owner:** Codebase audit and hardening (HD-011)
- **Mandatory (required):** The watchdog, sign-in and update integrity code is security- and reliability-critical and untested in CI.
- **Pull requests:** [#244](https://github.com/KratosDataGod/KratosForge/pull/244)
- **Implementation package:** [pr-ready/PB-071.md](pr-ready/PB-071.md)
- **Acceptance criteria:**
    - cargo test runs on windows-latest on every PR
    - Existing Rust tests pass or failures are fixed

### PB-072

**Long engine calls stop blocking the app** · P1 (score 1.48) · L · confidence Medium · Accepted

- **Problem:** All engine calls share one pipe behind a mutex; anything off the watchdog's quick list has no time limit, so a slow Fabric call freezes every page.
- **Proposed capability:** Concurrent or cancellable long calls with time limits.
- **Current-state evidence:** main.rs rpc mutex; watchdog.rs QUICK list; The engine runs quick calls in their own lane (server.py, test_server_lanes.py, #508), so a slow Fabric call doesn't block them on main at b19b7456; #898 bounds four more calls (open); Acceptance changed 2026-10-28 from 'Every call has a limit': runs can take hours by design (watchdog.rs). Needs Chris's acceptance of the change; #898 bounds Monitor's status refresh (30 s), the drift card's read and the sign-in window (10 min) on main at 188d5a93. The changed acceptance (quick calls 60 s, long calls end with Stop) still needs Chris; acceptance batch 2 of 2026-10-29 (product-management/in-review-acceptance-batch-2.html): changed criterion 2 (quick calls 60 s, long calls end with Stop) approved and Accepted (Chris chose 'Accept all as recommended' on the decision card, 2026-10-30, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpKnZygxfq5AA9Hd5e1zTC9b)
- **Inventory features:** [FEAT-SHL-01](FEATURE_INVENTORY.md#feat-shl-01), [FEAT-SHL-03](FEATURE_INVENTORY.md#feat-shl-03)
- **Dependencies:** [PB-071](#pb-071), Overlaps UX-013 show when the engine is busy and let people stop it (Codebase audit and hardening) (UX and simplicity backlog, PB-102), Overlaps HD-041 RPC reply ids (Codebase audit and hardening backlog, PB-101)
- **Owner:** Master product (unassigned)
- **Mandatory (required):** A frozen app with no way out is the most visible reliability failure.
- **Pull requests:** [#508](https://github.com/KratosDataGod/KratosForge/pull/508), [#898](https://github.com/KratosDataGod/KratosForge/pull/898)
- **Story issues:** [#862](https://github.com/KratosDataGod/KratosForge/issues/862)
- **Acceptance criteria:**
    - A slow Fabric call doesn't block a quick call (test)
    - Quick calls have a 60-second limit; long calls (runs, publishing, Fabric) have no limit and Stop ends them

### PB-073

**Process kernel by default with limits** · P2 (score 1.86) · M · confidence Medium · Accepted

- **Problem:** The in-engine kernel restarts the whole engine on Stop; the process kernel is opt-in with no limits.
- **Proposed capability:** Process kernel default after a Windows trial, with time and memory limits.
- **Current-state evidence:** kernel_proc.py; Settings > Preview; Implementation review docs/product/reviews/PB-073-kernel-limits.md recommends Accept with documented limitations: cell time and memory limits shipped and tested (#115, #996, #1084; 53 kernel tests passed on main at 47416473); the default flip waits on a clean Windows trial rerun and Chris's go (#896 closed 2026-11-02) and moves to PB-136; Accepted with documented limitations by the product owner: Chris chose 'Accept with limits' on the decision card, 2026-11-13 12:39 UTC (project message cmsg_018T4o2pQdpbLBNhHpgVNNGp3ZUBsK6r4QNz6DBouE86Ey). The default flip is PB-136
- **Inventory features:** [FEAT-NB-03](FEATURE_INVENTORY.md#feat-nb-03)
- **Dependencies:** Overlaps HD-012 kernel environment allowlist; HD-037 stop kills the whole process tree (Prove) (Codebase audit and hardening backlog, PB-101)
- **Owner:** Prove (FD-110)
- **Pull requests:** [#115](https://github.com/KratosDataGod/KratosForge/pull/115), [#996](https://github.com/KratosDataGod/KratosForge/pull/996), [#1084](https://github.com/KratosDataGod/KratosForge/pull/1084)
- **Story issues:** [#896](https://github.com/KratosDataGod/KratosForge/issues/896)
- **Acceptance criteria:**
    - As defined in FD-110

### PB-074

**Release pipeline hardening** · P1 (score 2.2) · S · confidence High · Accepted

- **Problem:** Release doesn't wait for the audit job; docs.yml and codex-review.yml use tag-pinned actions; zensical installs unpinned.
- **Proposed capability:** Release depends on audit; all actions SHA-pinned; tool versions pinned.
- **Current-state evidence:** ci.yml; docs.yml; codex-review.yml; Release needs the audit job, with dated exceptions in .github/audit-exceptions.txt (#867); actions are SHA-pinned on main at b19b7456; No implementation review; checked against product data and main in acceptance batch 2 of 2026-10-29 (product-management/in-review-acceptance-batch-2.html): Accepted (Chris chose 'Accept all as recommended' on the decision card, 2026-10-30, project message cmsg_018T4o2pQdpbLBNhHpgVNNGpKnZygxfq5AA9Hd5e1zTC9b)
- **Inventory features:** [FEAT-SEC-03](FEATURE_INVENTORY.md#feat-sec-03)
- **Dependencies:** Overlaps HD-008 update checksums, no Stable-to-Preview fallback (P0); HD-024 pin actions; HD-025 agent installer constraints and ACL; HD-026 no bare python fallback (Codebase audit and hardening backlog, PB-101)
- **Owner:** Enterprise readiness (FD-103)
- **Mandatory (required):** Supply-chain controls are only as strong as the weakest workflow.
- **Pull requests:** [#867](https://github.com/KratosDataGod/KratosForge/pull/867)
- **Story issues:** [#861](https://github.com/KratosDataGod/KratosForge/issues/861)
- **Acceptance criteria:**
    - Release needs audit
    - No tag-pinned action remains

### PB-076

**Retire side by side into Prove** · P2 (score 1.8) · S · confidence Medium · Proposed

- **Problem:** Side by side writes real tables twice; Prove does the same check in sandboxes.
- **Proposed capability:** Keep the benchmark, retire the correctness path.
- **Current-state evidence:** side_by_side.py; PR #114 merged
- **Inventory features:** [FEAT-PRV-06](FEATURE_INVENTORY.md#feat-prv-06)
- **Dependencies:** none
- **Owner:** Prove (FD-112)
- **Acceptance criteria:**
    - As defined in FD-112

### PB-103

**Engineering quality program** · P0 (score 1.85) · XL · confidence Medium · In progress

- **Problem:** An independent quality review of main at 3bee0db found defects that lose or overwrite data while reporting success, fail-open checks, and services re-solved per feature: Spark writer options are ignored so replaceWhere replaces the whole table, a failed notebook save shows Saved and closing drops the edits.
- **Proposed capability:** Owned and specified by the Engineering quality review thread (findings QA-001..030 and remediation PR-QA-01..14 in docs/quality/, PR #176); not restated here. Its P0s are PR-QA-01 and PR-QA-02. Routed owners: QA-001, QA-002, QA-009 Prove; QA-003, QA-004, QA-006, QA-007, QA-010 Codebase audit and hardening; QA-005 Enterprise governance; QA-008 wording FinOps first (PR #174), then Prove, Local data engine, governance and Codebase audit and hardening for their own files, and UX and simplicity oversight for the README and top-level docs; QA-012, QA-016 Enterprise readiness; QA-015 Release management; QA-019 folded into UX-018 and QA-020 into UX-021 (PB-102).
- **Current-state evidence:** Quality review by the oversight thread, 2026-10-18 (PR #176): release decision FAIL for main at 3bee0db; QA-001, QA-006 and QA-016 reproduced against the engine code by that thread; not re-run here; Real-browser tests now reach the remaining screens and their writes (42 PRs from #1381 to #1523) on main at 063b84ed; Spark results on this PC: decimal arithmetic and F.expr types (#1731), a generated function coverage list checked in CI (#1732), built-ins DuckDB lacks answer like Spark or are refused by name (#1745), to_date formats (#1787), windows ordered by F.col and getItem/getField (#1792) on main at 9b7848eb; Spark SQL on this PC: extract, date_part, to_unix_timestamp, parse_url, binary literals, bitmap functions, tumbling window(), number formats and hash()/xxhash64() give Spark's values (#1845, #1851, #1853, #1860, #1866, #1880); type-checked compatibility layer (#1568) on main at a7631920; PySpark DataFrame API coverage list checked against Spark 3.5.3 (#1906); Row, Column and GroupedData imports, df.show() as Spark prints it, cube/rollup with grouping, and Column helpers (#1919, #1927, #1928, #1941); QUALIFY applies ORDER BY and LIMIT after its filter (#1905) on main at de881016; spark.catalog answers about the lakehouse or refuses by name (#2389); Unity Catalog style names read or write the table they name, or refuse (#2379); Column.withField and dropFields (#2383) on main at 5d2fc045; Spark on this PC: storage levels, sameSemantics, Observation, struct stars, drop after a join, temp views and createDataFrame types answer as Spark (#2446, #2454, #2456, #2459, #2477); notebooks keep the .ipynb as other tools wrote it (#2449) on main at 47416473; Spark SQL session, clock and random functions answer as in Fabric (#2535), and columns without AS are named as Spark names them (#2539) on main at 7c3dbd0e; Spark on this PC: extract on text, NaN literals and read.csv's default comma (#2561); SQL cells ending in comments run, and a cell with no statement is done (#2551, #2553) on main at 36844275; Notebooks: find searches outputs, export as PDF, Markdown cells render tables, math and images, Cancel releases an unread result (#2581, #2584, #2589, #2608); spark.sql args and CAST to STRING as Spark (#2594, #2597) on main at af7d786b; Notebook templates for Silver tables and Gold dimensions and facts, with enterprise handover (#2588) on main at 2dc0bc43; Notebook Spark on this PC (Preview): Python UDFs (#2617), mapInPandas, mapInArrow, applyInPandas and foreach (#2619), freqItems, inputFiles, to, withMetadata and writeTo (#2626), spark.catalog listings (#2627), dynamic partition overwrite (#2635), MERGE with schema evolution (#2631), OPTIMIZE, VACUUM and RESTORE (#2639), notebookutils.lakehouse.loadTable (#2637); go to definition, find references and rename across cells (#2615) on main at 7178e900; Spark decimals find mixed-case table and column names (#2667) on main at b76c42d2; Cancel resends its interrupt when a cell never caught it (#2690) and keeps a cell's writes when it lands while the cell waits on them (#2692); Column.cast("string") writes a double as Spark does (#2680) on main at a13d0a0f; Spark on this PC: the last Fails rows of the DataFrame API list cleared (#2766), file writes are folders of part files (#2760), decimal %, pmod, div, round and floor give Spark's types (#2772); %sql lines in Fabric step cells become spark.sql (#2759); the Runs panel reads Fabric end times (#2785); two notebook editor syntax fixes (#2745, #2747) on main at 58a112e4; Notebooks: Open as report (#2797, Preview), Scratch console (#2803, Preview), result table filter, select, copy and column layout (#2818, #2822); Spark SQL date and time functions give Spark's values (#2846) on main at 80cebf61; Spark on this PC gives Spark's answers for regular expressions and strings (#2851), aggregates (#2857), arrays, maps and generators (#2864, #2879), window functions (#2886) and ANSI-off casts with Spark's decimal types on the DuckDB engine (#2894); MERGE's one-match rule checked on every path and replaceWhere runs locally (#2900); smaller fixes #2868, #2873, #2877, #2883, #2884, #2906 on main at 8838a247; Notebook debugger: saved breakpoints, Debug from here (#2914), hardening (#2945), Preview; Spark SQL built-ins fixed where differential tests found silent wrong answers (#2933), try_to_date refused by name (#2966) on main at 7be2906d; Spark SQL on this PC answers as Spark 3.5 does for JSON (#2973), hashing and encoding (#2980), session time zone (#2995) and initcap, soundex, trunc, make_date, sqrt (#2931, #2988); pandas_udf arrays and datetimes (#2991, #3028) on main at ad1ac4cf; Spark SQL whole-number arithmetic wraps as Spark does (#3031, WR-116) and nested text functions translate (#3046); NB003 accepts collect after aggregating (#3054); the notebook debugger survives malformed messages and a dead process (#3011) on main at 1719d5db; Spark functions listed Not checked are value-checked or refused (#3074, WR-122); array and string edges (#3050), SET TIME ZONE (#3073, WR-120), nested calls read once (#3069); silent wrong answers in double rounding and text-to-number comparisons fixed across Spark, T-SQL and Snowflake (#3101, WR-250 to WR-254); debugger soak hardening (#3090) on main at 75bf5b39; Spark SQL math edges (#3120, WR-116), instr, locate and concat_ws (#3132); pandas_udf numbers keep their rows beside a null (#3118) on main at bdb6f251; Spark SQL date and time functions (#3151), int shifts, rank casts and TIMESTAMP literals (#3150) answer as Spark 3.5 does; debugger stop, restart and process-death tests (#3161) on main at ea988e99; Notebook Cancel releases a partly read result (#3185); the debugger steps through awaits (#3196) and variables hide secrets inside lists and objects (#3195); NB015 and DM002 best-practice fixes (#3003) on main at 0fdeb4d7; Regular expressions answer as Spark, Snowflake and T-SQL do or stop by name (#3181, WR-257); NULL concatenations and nested shifts (#3220); a finished cell never reports a pause (#3216) on main at 293fb38d; Notebook debugger hardening rounds 6 to 7 (#3233, #3243, #3273); Spark joins on column names put the keys first (#3262) on main at a73ebb71; A crashed kernel leaves no process behind (#3314, WR-130); an .ipynb edit keeps key order (#3320, WR-132); df.show() matches Spark 3.5 (#3315, WR-133); pandas_udf type checks as in Spark (#3190) on main at 84a36dd6; Markdown toolbar and preview for Markdown cells (#3329, N23, Preview) on main at b4bc548d; Notebook Present mode, slides from headings or marked cells (#3338, N49, Preview); a 2,000-cell notebook opens, scrolls and saves within a measured budget (#3328, WR-134) on main at 9ea9dfde; Cell code can't read the app's request stream through fd 0 or sys.__stdin__ (#3362, hardening round 9); an ended notebook process is marked gone (#3354) on main at 7b43ff88; Debugger hardening: Stop and output no longer wait behind a hanging Evaluate (#3357, reverted by #3395 after intermittent browser test failures on main); Evaluate changes persist on Python 3.12 (#3382); breakpoints survive .py round trips (#3384). Present mode and the Markdown toolbar on 2,000-cell notebooks (#3368, WR-135); seeded .ipynb fuzz (#3373, WR-136); Spark sha2 faster (#3372) on main at 3b422564; Spark DDL schemas with reserved-word columns, schema strings and empty folder reads (#3393); eqNullSafe between text and a number as Spark answers (#3387); while presenting, no key reaches the notebook, debugger or app (#3386, WR-137); notebook sync bases stay newest-first on equal file times (#3397) on main at f679a9ca; Stop and cell output no longer wait behind a hanging Evaluate, re-landed with the fix for what #3357 broke (#3412); breakpoint() in a %%capture cell behaves as in any cell (#3400) on main at 42631cfc; Scroll output keeps a cell's output to a fixed height (#3433); more than one cursor in a cell (#3432); find and replace at its edges (#3427, WR-138) on main at 26c78c04; One-click Format button on code cells and %%tsql formatting (#2578, FEAT-NB-20); N23 and N49 Preview-exit work with edge tests and UX's mockup departures (#3457); every Spark DataFrame method checked, 24 Not checked to 0, and cogroup runs (#3451) on main at c8511f1b; Code cells underline undefined names and best-practice findings (#3463); paste or drop an image into a Markdown cell (#3462) on main at e034465c; Command-mode keys rebindable in Settings > Editor (#3511, N19); notebook magics fuzzed at their edges (#3435, WR-139); Spark decimals and round() give Spark's answers (#3496) on main at ef315da8; Spark set operations widen inner values before an outer cast (#3552, WR-148); out-of-range double literals refused as in Spark (#3550, WR-147); type rewrite handles deep nesting (#3538, WR-146); same-line refusal checks run in linear time (#3546) on main at e19d5e2d; Local Spark ceil and floor typed as Spark 3.5 (#3569, WR-156, WR-157); csv nullValue on write and applyInPandas on an expression (#3565, WR-155); explain prints Spark's plan headings and each differing DataFrame method records why (#3559, WR-153) on main at d5980e9d; Decimal text written and exponent text read as Spark does in casts and text functions (#3570, #3571, WR-158 to WR-160) on main at 9ef36fe6; Local Spark decimal text in concat, double-to-decimal rounding, and nested decimals cast to string as Spark writes them (#3583, #3584, #3588, WR-161 to WR-163); near editors put in one per frame (#3586, WR-641) on main at be20c203; Local Spark: window keys and named windows (plain and chained) holding ANSI casts bind on DuckDB 2 (#3593, #3606, #3608, WR-164, WR-167, WR-168); arrays, maps and structs cast to string as Spark writes them (#3600, WR-165); a dollar-quoted string column is left as is (#3603, WR-166); array set functions read a nested argument once (#3595, WR-644) on main at aa25ca38; Local Spark median and percentile of a decimal give Spark's exact double (#3615, WR-172); chained named windows keep the partition on DuckDB 1.5 and bind in any order on 2.0 (#3609, WR-170, WR-176) on main at afdd92f3; Decimal +, - and * past 38 digits and interval median/percentile match Spark (#3656, #3660, WR-174, WR-178) on main at d126dc08; -0.0 float keys from GROUP BY or DISTINCT come back as 0.0 (#3668, WR-173); the DuckDB 2 lane runs exercises on DuckDB 2 too (#3619, WR-179) on main at 5d5a87c0; Spark percentile() with a frequency is refused instead of giving a wrong answer (#3717, WR-177) on main at 40082b8f
- **Inventory features:** [FEAT-NB-04](FEATURE_INVENTORY.md#feat-nb-04), [FEAT-NB-05](FEATURE_INVENTORY.md#feat-nb-05), [FEAT-NB-06](FEATURE_INVENTORY.md#feat-nb-06)
- **Dependencies:** none
- **Owner:** Engineering quality review (QA-001..030, PR-QA-01..14)
- **Mandatory (blocker):** QA-001 (Critical) and QA-002 lose data while reporting success; AGENTS.md requires protecting OneLake data. The quality review's release decision for main is FAIL on QA-001.
- **Merged duplicates:** Overlaps the hardening and UX backlogs where docs/quality/ cites HD- or UX- ids; those owners keep them
- **Pull requests:** [#585](https://github.com/KratosDataGod/KratosForge/pull/585), [#616](https://github.com/KratosDataGod/KratosForge/pull/616), [#661](https://github.com/KratosDataGod/KratosForge/pull/661), [#680](https://github.com/KratosDataGod/KratosForge/pull/680), [#711](https://github.com/KratosDataGod/KratosForge/pull/711), [#733](https://github.com/KratosDataGod/KratosForge/pull/733), [#738](https://github.com/KratosDataGod/KratosForge/pull/738), [#766](https://github.com/KratosDataGod/KratosForge/pull/766), [#775](https://github.com/KratosDataGod/KratosForge/pull/775), [#778](https://github.com/KratosDataGod/KratosForge/pull/778), [#781](https://github.com/KratosDataGod/KratosForge/pull/781), [#784](https://github.com/KratosDataGod/KratosForge/pull/784), [#975](https://github.com/KratosDataGod/KratosForge/pull/975), [#981](https://github.com/KratosDataGod/KratosForge/pull/981), [#1012](https://github.com/KratosDataGod/KratosForge/pull/1012), [#1018](https://github.com/KratosDataGod/KratosForge/pull/1018), [#1021](https://github.com/KratosDataGod/KratosForge/pull/1021), [#1024](https://github.com/KratosDataGod/KratosForge/pull/1024), [#1025](https://github.com/KratosDataGod/KratosForge/pull/1025), [#1029](https://github.com/KratosDataGod/KratosForge/pull/1029), [#1075](https://github.com/KratosDataGod/KratosForge/pull/1075), [#1086](https://github.com/KratosDataGod/KratosForge/pull/1086), [#1093](https://github.com/KratosDataGod/KratosForge/pull/1093), [#1095](https://github.com/KratosDataGod/KratosForge/pull/1095), [#1097](https://github.com/KratosDataGod/KratosForge/pull/1097), [#1107](https://github.com/KratosDataGod/KratosForge/pull/1107), [#1154](https://github.com/KratosDataGod/KratosForge/pull/1154), [#1155](https://github.com/KratosDataGod/KratosForge/pull/1155), [#1164](https://github.com/KratosDataGod/KratosForge/pull/1164), [#1230](https://github.com/KratosDataGod/KratosForge/pull/1230), [#1234](https://github.com/KratosDataGod/KratosForge/pull/1234), [#1240](https://github.com/KratosDataGod/KratosForge/pull/1240), [#1246](https://github.com/KratosDataGod/KratosForge/pull/1246), [#1258](https://github.com/KratosDataGod/KratosForge/pull/1258), [#1290](https://github.com/KratosDataGod/KratosForge/pull/1290), [#1298](https://github.com/KratosDataGod/KratosForge/pull/1298), [#1299](https://github.com/KratosDataGod/KratosForge/pull/1299), [#1302](https://github.com/KratosDataGod/KratosForge/pull/1302), [#1332](https://github.com/KratosDataGod/KratosForge/pull/1332), [#1336](https://github.com/KratosDataGod/KratosForge/pull/1336), [#1364](https://github.com/KratosDataGod/KratosForge/pull/1364), [#1384](https://github.com/KratosDataGod/KratosForge/pull/1384), [#1389](https://github.com/KratosDataGod/KratosForge/pull/1389), [#1390](https://github.com/KratosDataGod/KratosForge/pull/1390), [#1394](https://github.com/KratosDataGod/KratosForge/pull/1394), [#1395](https://github.com/KratosDataGod/KratosForge/pull/1395), [#1403](https://github.com/KratosDataGod/KratosForge/pull/1403), [#1405](https://github.com/KratosDataGod/KratosForge/pull/1405), [#1410](https://github.com/KratosDataGod/KratosForge/pull/1410), [#1414](https://github.com/KratosDataGod/KratosForge/pull/1414), [#1418](https://github.com/KratosDataGod/KratosForge/pull/1418), [#1421](https://github.com/KratosDataGod/KratosForge/pull/1421), [#1432](https://github.com/KratosDataGod/KratosForge/pull/1432), [#1435](https://github.com/KratosDataGod/KratosForge/pull/1435), [#1436](https://github.com/KratosDataGod/KratosForge/pull/1436), [#1441](https://github.com/KratosDataGod/KratosForge/pull/1441), [#1443](https://github.com/KratosDataGod/KratosForge/pull/1443), [#1444](https://github.com/KratosDataGod/KratosForge/pull/1444), [#1446](https://github.com/KratosDataGod/KratosForge/pull/1446), [#1449](https://github.com/KratosDataGod/KratosForge/pull/1449), [#1452](https://github.com/KratosDataGod/KratosForge/pull/1452), [#1457](https://github.com/KratosDataGod/KratosForge/pull/1457), [#1458](https://github.com/KratosDataGod/KratosForge/pull/1458), [#1461](https://github.com/KratosDataGod/KratosForge/pull/1461), [#1463](https://github.com/KratosDataGod/KratosForge/pull/1463), [#1464](https://github.com/KratosDataGod/KratosForge/pull/1464), [#1467](https://github.com/KratosDataGod/KratosForge/pull/1467), [#1468](https://github.com/KratosDataGod/KratosForge/pull/1468), [#1472](https://github.com/KratosDataGod/KratosForge/pull/1472), [#1474](https://github.com/KratosDataGod/KratosForge/pull/1474), [#1477](https://github.com/KratosDataGod/KratosForge/pull/1477), [#1478](https://github.com/KratosDataGod/KratosForge/pull/1478), [#1479](https://github.com/KratosDataGod/KratosForge/pull/1479), [#1480](https://github.com/KratosDataGod/KratosForge/pull/1480), [#1481](https://github.com/KratosDataGod/KratosForge/pull/1481), [#1487](https://github.com/KratosDataGod/KratosForge/pull/1487), [#1492](https://github.com/KratosDataGod/KratosForge/pull/1492), [#1493](https://github.com/KratosDataGod/KratosForge/pull/1493), [#1500](https://github.com/KratosDataGod/KratosForge/pull/1500), [#1514](https://github.com/KratosDataGod/KratosForge/pull/1514), [#1515](https://github.com/KratosDataGod/KratosForge/pull/1515), [#1520](https://github.com/KratosDataGod/KratosForge/pull/1520), [#1529](https://github.com/KratosDataGod/KratosForge/pull/1529), [#1533](https://github.com/KratosDataGod/KratosForge/pull/1533), [#1535](https://github.com/KratosDataGod/KratosForge/pull/1535), [#1536](https://github.com/KratosDataGod/KratosForge/pull/1536), [#1537](https://github.com/KratosDataGod/KratosForge/pull/1537), [#1544](https://github.com/KratosDataGod/KratosForge/pull/1544), [#1565](https://github.com/KratosDataGod/KratosForge/pull/1565), [#1568](https://github.com/KratosDataGod/KratosForge/pull/1568), [#1697](https://github.com/KratosDataGod/KratosForge/pull/1697), [#1731](https://github.com/KratosDataGod/KratosForge/pull/1731), [#1732](https://github.com/KratosDataGod/KratosForge/pull/1732), [#1745](https://github.com/KratosDataGod/KratosForge/pull/1745), [#1787](https://github.com/KratosDataGod/KratosForge/pull/1787), [#1792](https://github.com/KratosDataGod/KratosForge/pull/1792), [#1845](https://github.com/KratosDataGod/KratosForge/pull/1845), [#1851](https://github.com/KratosDataGod/KratosForge/pull/1851), [#1853](https://github.com/KratosDataGod/KratosForge/pull/1853), [#1860](https://github.com/KratosDataGod/KratosForge/pull/1860), [#1866](https://github.com/KratosDataGod/KratosForge/pull/1866), [#1880](https://github.com/KratosDataGod/KratosForge/pull/1880), [#1905](https://github.com/KratosDataGod/KratosForge/pull/1905), [#1906](https://github.com/KratosDataGod/KratosForge/pull/1906), [#1919](https://github.com/KratosDataGod/KratosForge/pull/1919), [#1927](https://github.com/KratosDataGod/KratosForge/pull/1927), [#1928](https://github.com/KratosDataGod/KratosForge/pull/1928), [#1941](https://github.com/KratosDataGod/KratosForge/pull/1941), [#1971](https://github.com/KratosDataGod/KratosForge/pull/1971), [#2008](https://github.com/KratosDataGod/KratosForge/pull/2008), [#2154](https://github.com/KratosDataGod/KratosForge/pull/2154), [#2178](https://github.com/KratosDataGod/KratosForge/pull/2178), [#2240](https://github.com/KratosDataGod/KratosForge/pull/2240), [#2250](https://github.com/KratosDataGod/KratosForge/pull/2250), [#2266](https://github.com/KratosDataGod/KratosForge/pull/2266), [#2271](https://github.com/KratosDataGod/KratosForge/pull/2271), [#2272](https://github.com/KratosDataGod/KratosForge/pull/2272), [#2302](https://github.com/KratosDataGod/KratosForge/pull/2302), [#2328](https://github.com/KratosDataGod/KratosForge/pull/2328), [#2340](https://github.com/KratosDataGod/KratosForge/pull/2340), [#2372](https://github.com/KratosDataGod/KratosForge/pull/2372), [#2373](https://github.com/KratosDataGod/KratosForge/pull/2373), [#2379](https://github.com/KratosDataGod/KratosForge/pull/2379), [#2383](https://github.com/KratosDataGod/KratosForge/pull/2383), [#2388](https://github.com/KratosDataGod/KratosForge/pull/2388), [#2389](https://github.com/KratosDataGod/KratosForge/pull/2389), [#2416](https://github.com/KratosDataGod/KratosForge/pull/2416), [#2446](https://github.com/KratosDataGod/KratosForge/pull/2446), [#2449](https://github.com/KratosDataGod/KratosForge/pull/2449), [#2454](https://github.com/KratosDataGod/KratosForge/pull/2454), [#2456](https://github.com/KratosDataGod/KratosForge/pull/2456), [#2459](https://github.com/KratosDataGod/KratosForge/pull/2459), [#2477](https://github.com/KratosDataGod/KratosForge/pull/2477), [#2535](https://github.com/KratosDataGod/KratosForge/pull/2535), [#2539](https://github.com/KratosDataGod/KratosForge/pull/2539), [#2551](https://github.com/KratosDataGod/KratosForge/pull/2551), [#2553](https://github.com/KratosDataGod/KratosForge/pull/2553), [#2561](https://github.com/KratosDataGod/KratosForge/pull/2561), [#2578](https://github.com/KratosDataGod/KratosForge/pull/2578), [#2581](https://github.com/KratosDataGod/KratosForge/pull/2581), [#2584](https://github.com/KratosDataGod/KratosForge/pull/2584), [#2588](https://github.com/KratosDataGod/KratosForge/pull/2588), [#2589](https://github.com/KratosDataGod/KratosForge/pull/2589), [#2594](https://github.com/KratosDataGod/KratosForge/pull/2594), [#2597](https://github.com/KratosDataGod/KratosForge/pull/2597), [#2608](https://github.com/KratosDataGod/KratosForge/pull/2608), [#2615](https://github.com/KratosDataGod/KratosForge/pull/2615), [#2617](https://github.com/KratosDataGod/KratosForge/pull/2617), [#2619](https://github.com/KratosDataGod/KratosForge/pull/2619), [#2620](https://github.com/KratosDataGod/KratosForge/pull/2620), [#2626](https://github.com/KratosDataGod/KratosForge/pull/2626), [#2627](https://github.com/KratosDataGod/KratosForge/pull/2627), [#2631](https://github.com/KratosDataGod/KratosForge/pull/2631), [#2633](https://github.com/KratosDataGod/KratosForge/pull/2633), [#2635](https://github.com/KratosDataGod/KratosForge/pull/2635), [#2637](https://github.com/KratosDataGod/KratosForge/pull/2637), [#2639](https://github.com/KratosDataGod/KratosForge/pull/2639), [#2667](https://github.com/KratosDataGod/KratosForge/pull/2667), [#2680](https://github.com/KratosDataGod/KratosForge/pull/2680), [#2690](https://github.com/KratosDataGod/KratosForge/pull/2690), [#2692](https://github.com/KratosDataGod/KratosForge/pull/2692), [#2745](https://github.com/KratosDataGod/KratosForge/pull/2745), [#2747](https://github.com/KratosDataGod/KratosForge/pull/2747), [#2759](https://github.com/KratosDataGod/KratosForge/pull/2759), [#2760](https://github.com/KratosDataGod/KratosForge/pull/2760), [#2766](https://github.com/KratosDataGod/KratosForge/pull/2766), [#2772](https://github.com/KratosDataGod/KratosForge/pull/2772), [#2785](https://github.com/KratosDataGod/KratosForge/pull/2785), [#2797](https://github.com/KratosDataGod/KratosForge/pull/2797), [#2803](https://github.com/KratosDataGod/KratosForge/pull/2803), [#2818](https://github.com/KratosDataGod/KratosForge/pull/2818), [#2822](https://github.com/KratosDataGod/KratosForge/pull/2822), [#2846](https://github.com/KratosDataGod/KratosForge/pull/2846), [#2851](https://github.com/KratosDataGod/KratosForge/pull/2851), [#2857](https://github.com/KratosDataGod/KratosForge/pull/2857), [#2864](https://github.com/KratosDataGod/KratosForge/pull/2864), [#2868](https://github.com/KratosDataGod/KratosForge/pull/2868), [#2873](https://github.com/KratosDataGod/KratosForge/pull/2873), [#2877](https://github.com/KratosDataGod/KratosForge/pull/2877), [#2879](https://github.com/KratosDataGod/KratosForge/pull/2879), [#2883](https://github.com/KratosDataGod/KratosForge/pull/2883), [#2884](https://github.com/KratosDataGod/KratosForge/pull/2884), [#2886](https://github.com/KratosDataGod/KratosForge/pull/2886), [#2894](https://github.com/KratosDataGod/KratosForge/pull/2894), [#2900](https://github.com/KratosDataGod/KratosForge/pull/2900), [#2906](https://github.com/KratosDataGod/KratosForge/pull/2906), [#2914](https://github.com/KratosDataGod/KratosForge/pull/2914), [#2931](https://github.com/KratosDataGod/KratosForge/pull/2931), [#2933](https://github.com/KratosDataGod/KratosForge/pull/2933), [#2945](https://github.com/KratosDataGod/KratosForge/pull/2945), [#2966](https://github.com/KratosDataGod/KratosForge/pull/2966), [#2973](https://github.com/KratosDataGod/KratosForge/pull/2973), [#2980](https://github.com/KratosDataGod/KratosForge/pull/2980), [#2988](https://github.com/KratosDataGod/KratosForge/pull/2988), [#2991](https://github.com/KratosDataGod/KratosForge/pull/2991), [#2995](https://github.com/KratosDataGod/KratosForge/pull/2995), [#3003](https://github.com/KratosDataGod/KratosForge/pull/3003), [#3011](https://github.com/KratosDataGod/KratosForge/pull/3011), [#3028](https://github.com/KratosDataGod/KratosForge/pull/3028), [#3031](https://github.com/KratosDataGod/KratosForge/pull/3031), [#3046](https://github.com/KratosDataGod/KratosForge/pull/3046), [#3050](https://github.com/KratosDataGod/KratosForge/pull/3050), [#3054](https://github.com/KratosDataGod/KratosForge/pull/3054), [#3069](https://github.com/KratosDataGod/KratosForge/pull/3069), [#3073](https://github.com/KratosDataGod/KratosForge/pull/3073), [#3074](https://github.com/KratosDataGod/KratosForge/pull/3074), [#3090](https://github.com/KratosDataGod/KratosForge/pull/3090), [#3101](https://github.com/KratosDataGod/KratosForge/pull/3101), [#3118](https://github.com/KratosDataGod/KratosForge/pull/3118), [#3120](https://github.com/KratosDataGod/KratosForge/pull/3120), [#3132](https://github.com/KratosDataGod/KratosForge/pull/3132), [#3150](https://github.com/KratosDataGod/KratosForge/pull/3150), [#3151](https://github.com/KratosDataGod/KratosForge/pull/3151), [#3161](https://github.com/KratosDataGod/KratosForge/pull/3161), [#3181](https://github.com/KratosDataGod/KratosForge/pull/3181), [#3185](https://github.com/KratosDataGod/KratosForge/pull/3185), [#3190](https://github.com/KratosDataGod/KratosForge/pull/3190), [#3195](https://github.com/KratosDataGod/KratosForge/pull/3195), [#3196](https://github.com/KratosDataGod/KratosForge/pull/3196), [#3216](https://github.com/KratosDataGod/KratosForge/pull/3216), [#3220](https://github.com/KratosDataGod/KratosForge/pull/3220), [#3233](https://github.com/KratosDataGod/KratosForge/pull/3233), [#3243](https://github.com/KratosDataGod/KratosForge/pull/3243), [#3262](https://github.com/KratosDataGod/KratosForge/pull/3262), [#3273](https://github.com/KratosDataGod/KratosForge/pull/3273), [#3314](https://github.com/KratosDataGod/KratosForge/pull/3314), [#3315](https://github.com/KratosDataGod/KratosForge/pull/3315), [#3320](https://github.com/KratosDataGod/KratosForge/pull/3320), [#3328](https://github.com/KratosDataGod/KratosForge/pull/3328), [#3329](https://github.com/KratosDataGod/KratosForge/pull/3329), [#3338](https://github.com/KratosDataGod/KratosForge/pull/3338), [#3354](https://github.com/KratosDataGod/KratosForge/pull/3354), [#3357](https://github.com/KratosDataGod/KratosForge/pull/3357), [#3362](https://github.com/KratosDataGod/KratosForge/pull/3362), [#3368](https://github.com/KratosDataGod/KratosForge/pull/3368), [#3372](https://github.com/KratosDataGod/KratosForge/pull/3372), [#3373](https://github.com/KratosDataGod/KratosForge/pull/3373), [#3382](https://github.com/KratosDataGod/KratosForge/pull/3382), [#3384](https://github.com/KratosDataGod/KratosForge/pull/3384), [#3386](https://github.com/KratosDataGod/KratosForge/pull/3386), [#3387](https://github.com/KratosDataGod/KratosForge/pull/3387), [#3393](https://github.com/KratosDataGod/KratosForge/pull/3393), [#3395](https://github.com/KratosDataGod/KratosForge/pull/3395), [#3397](https://github.com/KratosDataGod/KratosForge/pull/3397), [#3400](https://github.com/KratosDataGod/KratosForge/pull/3400), [#3412](https://github.com/KratosDataGod/KratosForge/pull/3412), [#3427](https://github.com/KratosDataGod/KratosForge/pull/3427), [#3432](https://github.com/KratosDataGod/KratosForge/pull/3432), [#3433](https://github.com/KratosDataGod/KratosForge/pull/3433), [#3435](https://github.com/KratosDataGod/KratosForge/pull/3435), [#3451](https://github.com/KratosDataGod/KratosForge/pull/3451), [#3457](https://github.com/KratosDataGod/KratosForge/pull/3457), [#3462](https://github.com/KratosDataGod/KratosForge/pull/3462), [#3463](https://github.com/KratosDataGod/KratosForge/pull/3463), [#3496](https://github.com/KratosDataGod/KratosForge/pull/3496), [#3511](https://github.com/KratosDataGod/KratosForge/pull/3511), [#3538](https://github.com/KratosDataGod/KratosForge/pull/3538), [#3546](https://github.com/KratosDataGod/KratosForge/pull/3546), [#3550](https://github.com/KratosDataGod/KratosForge/pull/3550), [#3552](https://github.com/KratosDataGod/KratosForge/pull/3552), [#3559](https://github.com/KratosDataGod/KratosForge/pull/3559), [#3565](https://github.com/KratosDataGod/KratosForge/pull/3565), [#3569](https://github.com/KratosDataGod/KratosForge/pull/3569), [#3570](https://github.com/KratosDataGod/KratosForge/pull/3570), [#3571](https://github.com/KratosDataGod/KratosForge/pull/3571), [#3583](https://github.com/KratosDataGod/KratosForge/pull/3583), [#3584](https://github.com/KratosDataGod/KratosForge/pull/3584), [#3586](https://github.com/KratosDataGod/KratosForge/pull/3586), [#3588](https://github.com/KratosDataGod/KratosForge/pull/3588), [#3593](https://github.com/KratosDataGod/KratosForge/pull/3593), [#3595](https://github.com/KratosDataGod/KratosForge/pull/3595), [#3600](https://github.com/KratosDataGod/KratosForge/pull/3600), [#3603](https://github.com/KratosDataGod/KratosForge/pull/3603), [#3606](https://github.com/KratosDataGod/KratosForge/pull/3606), [#3608](https://github.com/KratosDataGod/KratosForge/pull/3608), [#3609](https://github.com/KratosDataGod/KratosForge/pull/3609), [#3615](https://github.com/KratosDataGod/KratosForge/pull/3615), [#3619](https://github.com/KratosDataGod/KratosForge/pull/3619), [#3656](https://github.com/KratosDataGod/KratosForge/pull/3656), [#3660](https://github.com/KratosDataGod/KratosForge/pull/3660), [#3668](https://github.com/KratosDataGod/KratosForge/pull/3668), [#3717](https://github.com/KratosDataGod/KratosForge/pull/3717)
- **Acceptance criteria:**
    - As defined in QA-001..030 and PR-QA-01..14 by its owning thread
    - Routed items follow the owner named in docs/quality/remediation.md

### PB-136

**Process kernel by default after a clean Windows trial** · P2 (score 2.17) · S · confidence Medium · Accepted

- **Problem:** Notebooks share the in-engine kernel unless a Preview setting is on, so Stop restarts the whole engine and the cell limits don't apply.
- **Proposed capability:** Rerun the Windows trial from issue #896 on Python 3.12 with the #996 fix; only if it is clean, make the process kernel the default in its own PR and keep the in-engine kernel as a setting.
- **Current-state evidence:** Issue #896 trial, 2026-10-28; closed 2026-11-02 waiting on Chris's go; PB-073 review docs/product/reviews/PB-073-kernel-limits.md; Notebooks run in a process of their own by default; a user's or a policy's choice still wins (#2601) on main at af7d786b. Trial results per area on Windows are still to be recorded for review; Implementation review docs/product/reviews/PB-136-kernel-default.md recommends Accept with documented limitations: the Windows trial on Python 3.12.10 (2026-11-13, after the product owner's go) passed in every area with no product defects; #2601 flipped the default in its own PR; test_kernel_default.py shows unchanged results on main at af7d786b; Accepted with documented limitations by the product owner: Chris chose 'Accept with limits' on the decision card, 2026-11-17 21:46 UTC (project message cmsg_018T4o2pQdpbLBNhHpgVNNGpEtcrZXWaMEYBQ8vWkddrHx). Limits: a per-user 3.12 venv, the two #2601 fixes on that PC and a live tenant were not covered by the trial
- **Inventory features:** [FEAT-NB-03](FEATURE_INVENTORY.md#feat-nb-03)
- **Dependencies:** Chris's go for a Windows trial on his PC through Remote Control
- **Owner:** Prove (FD-110, PB-073)
- **Pull requests:** [#2601](https://github.com/KratosDataGod/KratosForge/pull/2601)
- **Acceptance criteria:**
    - Trial results recorded per area on Windows with Python 3.12, defects filed
    - The default flips only after a clean trial, in its own PR
    - Existing notebooks run unchanged under the new default (test)
<!-- END GENERATED: items -->
