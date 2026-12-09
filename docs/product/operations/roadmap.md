---
site_group: Internal engineering
---

# 12-week roadmap

> **Internal — engineering working material.** This is a dated implementation, design, or planning record. Use the user guides for current instructions and check releases for shipped behavior.

Rolling plan from week 1 (starting Monday 2026-11-02) to week 12 (ending 2027-01-24). The weekly review moves it on by a week, records what changed and why, and keeps it in line with the [work queues](README.md#work-queues). Items with a PB id are in [the backlog](../PRODUCT_BACKLOG.md). Anything marked *needs Chris* waits for his mockup approval, his go on a new feature, or his yes on capacity spend.

Why this order: as of 2026-11-02 about 650 PRs merged into main since 2026-10-26. The enterprise engineering audit ([scorecard](../../audits/ENTERPRISE_READINESS.md)) scored KratosForge 54 of 100 (64 at the 2026-11-05 re-score) and says it is not enterprise-ready: builds are unsigned, nothing has run against a live tenant, and data integrity, enterprise deployment and performance score lowest. Most audit findings (EA-001 to EA-029) are already fixed. A Fortune 100 rollout needs proof and reliability before breadth, so weeks 1 to 4 close the audit's remaining gaps and turn built work into verified work. Since 2026-11-02, open issues track only work someone can do today; blocked items keep their state in the backlog.

## Weeks 1 to 4: stabilize and verify (2026-11-02 to 2026-11-29)

| Workstream | Goal | Stories |
| --- | --- | --- |
| All | Release-critical | EA-009: signing (waits on Microsoft's identity check, *needs Chris*) and one live run of the FD-101 harness on the non-production workspace (*needs Chris*: capacity yes) |
| Local Execution | Correct numbers, measured speed | Done in week 1: #1861 append guard, benchmark job (#1874, advisory), #2281 reproducible engine zip. Done in week 2: WR-101 first-write race retry (#2273, #2277), WR-102 benchmark regression gate (#2329, #2350). Done in week 3: WR-103 to WR-122, Spark SQL and DataFrame answers value-checked against Spark 3.5 (#2753 to #3120, listed in the [queue file](workstreams.json)), Delta deletion vectors and column mapping read and written (#2924, #2971, #3122), local files kept out of OneDrive (#3191). Now: WR-140 DataFrame API Not checked rows; WR-141 the two pinned wrong answers; WR-142 join column order; DuckDB for OneLake writes (*needs Chris*: route); Delta profile default (*needs Chris*); PB-015 live Prove run and the 8-hour soak (*needs Chris*) |
| Microsoft Fabric | Warehouse parity without surprises | Done in week 1: T-SQL gaps refused by name (#1686, #1711, #1869). Done in week 2: WR-201 Retry-After and long-running limits (#2342, #2394), WR-202 request id and next step (#2494, #2534, #2538, #2570). Done in week 3: WR-203, WR-204 and WR-206 to WR-236 local T-SQL edges, errors and refusals by name, WR-243 to WR-246, WR-248 and WR-249 Prod typed-name guard on every write path (#2757 to #3179); PB-110 TMDL and Ossie slices 2 and 3 (#2910, #3039); PB-115 BPA live test (#2913). WR-218's live check is prepared but not run. Now: WR-238; WR-241 DATETIMEOFFSET and AT TIME ZONE; WR-247 arithmetic error numbers; WR-218 live check, Run 11 part 2 and PB-002 tenant smoke test (*needs Chris*: typed yes); T-SQL control-flow interpreter (*needs Chris*: go) |
| Databricks and Snowflake | Parity a user can read | Done in week 1: Spark DataFrame coverage list (#1668), Databricks SQL Fails at 0 (#2276, #2278). Done in week 2: WR-301 reader options (#1720, #2561). Done in week 3: WR-304 to WR-317 except WR-314 and WR-316: Databricks and Snowflake functions and statements answer as documented or are refused by name, notebook magics, dbutils, change data feed reads (#2760 to #3164); Snowflake sign-in and read-only SQL engine as Preview in the parity program (#3113, #3172). Now: WR-316 Unity Catalog names; WR-318 Snowflake Not checked functions; WR-319 Databricks functions that Differ; Databricks and Snowflake live runs (*needs Chris*: workspace, account and spend) |
| Enterprise Services | Deployment an IT team can trust | Done in week 1: #1685 policy changes recorded, #1688 IT checklist, #2262 data retention, #2280 TLS inspection, #2285 expired sign-ins, #2294 tokens at rest. Done in week 2: WR-401 personal-data inventory (#2282), WR-403 verifiable audit exports (#2336, #2339, #2426, #2427), #2305 audit time limit. Done in week 3: WR-402 (#2752), WR-404 (#2910), WR-405 to WR-409 (#3125, #3126, #3158, #3159), #2258 Group Policy templates, audit-first and notice hardening (#3008, #3032, #3068, #3072, #3088). Now: WR-410 audit fail-closed coverage; WR-411 Event Log anchor failures; WR-412 deletion proof; MSI or MSIX (*needs Chris*); email notices without an app registration (*needs Chris*) |
| Developer Experience | Accessibility that doesn't regress | Done in week 1: keyboard pass (#1690), axe on every dialog (#1886 to #1890), 200% zoom and contrast (#2286). Done in week 2: WR-501 real-world paths in VS Code (#2319, #2519, #2573), WR-503 errors name a next step (#2325). Done in week 3: WR-502 docs audits 22 to 25 (#2807, #2911, #3014, #3142), WR-504 editor parity (#2908, #2956), WR-131 Prod guard on cell writes (#3168), accessibility checks on every page (#3016, #3055, #3094, #3197). Now: WR-130 kernel lifecycle; WR-133 display parity; WR-132 .ipynb round trip; Home and Ranks drafts (*needs Chris*: reaction) |
| Platform Engineering | Shared plumbing, stricter lint | Done in week 1: mypy strict with an empty baseline, pinned runner images (#2268), lock-hash and SBOM guard (#2256), .vsix supply chain (#2303, #2307). Done in week 2: WR-601 to WR-603, scheduled dependency audit (#2681), shell tests (#2682 to #2720). Done in week 3: WR-604 to WR-611 (#2755 to #2869), mutation batches 60 to 260, engine and policy packages at 100% line and branch coverage (#3178), reader and parser fuzzing (#3026, #3030, #3089, #3176). Now: WR-612 strict xfails name their story; WR-615 wall-clock test bounds; WR-616 story-id ledger; ruff BLE second slice stays in backlog |

Exit: signing done or dated, the FD-101 live run done or dated with Chris; audit score re-measured; no P0 or P1 audit finding open without an owner.

## Weeks 5 to 8: expand the three platforms (2026-11-30 to 2026-12-27)

Week 5 starts with the queues in [workstreams.json](workstreams.json): correctness pins first (strict xfails in Spark decimals and T-SQL loud gaps, two translator bugs found by mutation testing), then the two Windows checks Chris chose to run himself (EA-024 update rollback, EA-030 Narrator) made ready for him, PB-067 bounded memory and PB-061 policy keys. The candidate stories below still need Chris's go, workspace or spend where marked.

| Workstream | Goal | Candidate stories |
| --- | --- | --- |
| Databricks and Snowflake | Databricks verified live; Snowflake first slice | Databricks Connect and SQL warehouse on a live workspace (*needs Chris*: workspace and spend); Asset Bundles validate and deploy through the Databricks CLI; first Snowflake slice from its ADRs, likely SQL validation and local execution through a Snowflake SQL dialect (*needs Chris*: go) |
| Local Execution | Pick the right engine for each workload | Engine recommendation across local Python, local SQL, Fabric and Databricks, built on the PB-017 advisor; PB-073 process kernel by default with limits; PB-067 bounded-memory runs; real local Spark detection |
| Microsoft Fabric | Deployment and Git parity | PB-040 Fabric workspace Git integration; PB-041 deployment preview and item deploy; PB-049 pipeline mailbox on a tenant (*needs Chris*); PB-048 schedule editing (*needs Chris*: mockup) |
| Platform Engineering | Release confidence | PB-063 assistive technology audit; PB-061 missing policy keys; release notes from merged PRs |
| Developer Experience | Engine picker in the notebook | Engine picker UI from the approved mockup (*needs Chris*: mockup review) |

## Weeks 9 to 12: developer experience, enterprise services, optimization (2026-12-28 to 2027-01-24)

| Workstream | Goal | Candidate stories |
| --- | --- | --- |
| Developer Experience | Debug and test like a desktop IDE | Debugger maturity (PB-026); PB-085 stale-cell marking; PB-034 notebook wizard from a table; PB-027 column completion |
| Local Execution and Enterprise Services | Defensible savings | Measured vs estimated CU rolled up across installations in the central Optimize lakehouse, with the method documented (PB-089, PB-050) |
| Enterprise Services | Data quality and lineage | PB-060 sensitive data classification beside Fabric sensitivity labels; PB-019 late-arriving rows; PB-031 schema evolution |
| Databricks and Snowflake | Snowflake parity grows | Snowpark local testing, dbt projects, deployment, per the Snowflake plan |
| Platform Engineering | Scale | Multiple workers (workloads design), PB-016 reproducible environments |

## Changes

| Week of | Change | Why |
| --- | --- | --- |
| 2026-10-28 | First version | Orchestrator brief; built from the backlog, inventory and open PRs on main d0747a6 |
| 2026-10-28 (evening) | Queues refreshed after the first day's work; a limit of four PRs waiting for review per workstream | Review and CI became the bottleneck: about 20 drafts waited for review and CI queued over 100 runs |
| 2026-11-02 | Weeks 1 to 4 rebuilt around the enterprise audit's remaining gaps; 12 new story issues #1664 to #1675 | The audit (54/100, not enterprise-ready) replaced the old week-1 plan, most of whose stories had merged; Chris's rule that open issues track only work someone can do today |
| 2026-11-09 | Week 2: the weeks 1 to 4 table shows what week 1 finished; queues refilled with 18 hardening stories, WR-101 to WR-603, kept in workstreams.json (a lead opens the issue when it starts one) | Most of last week's 12 stories merged (689 PRs merged in the week); a Fortune 100 rollout needs hardening first, and new features still wait on Chris's go |
| 2026-11-16 | Week 3: the weeks 1 to 4 table shows what week 2 finished; queues refilled with WR-104, WR-204, WR-205, WR-304, WR-404, WR-504, WR-604 and WR-605; the week's order follows the [execution plan](execution-plan-2026-11-16.md) | 384 PRs merged into main from 2026-11-09 00:00 to 2026-11-16 00:00 UTC (squash commits on main); Chris's go on Best Practice Analyzer and TMDL to and from Ossie (2026-11-13); new features from the plan's bundled list still wait on his go |
| 2026-11-23 | Week 4 (2026-11-23 to 2026-11-29): the weeks 1 to 4 table shows what week 3 finished; queues refilled with WR-140 to WR-142, WR-238, WR-241, WR-247, WR-316, WR-318, WR-319, WR-410 to WR-412, WR-130, WR-132, WR-133, WR-612, WR-615 and WR-616 | 410 PRs merged into main from 2026-11-16 16:00 to 2026-11-23 15:27 UTC (squash commits on main). Slip: the release-critical row hasn't moved: signing still waits on Microsoft's identity check, and no FD-101 live run has a date, so the week 4 exit isn't met on those two; most product work went to local parity and hardening, as planned |
| 2026-11-30 | Week 5 (2026-11-30 to 2026-12-06): queues refilled with WR-146, WR-149, WR-152, WR-241, WR-737, WR-738, WR-324 to WR-326, WR-422, WR-427, WR-428, WR-139, WR-511, WR-512, WR-612, WR-615 and WR-618 | 304 PRs merged in the week (GitHub, merged since 2026-11-23); every story queued on 11-23 merged except WR-241, WR-612 and WR-615. Chris froze new PRs on 11-27 until the backlog cleared (4 open PRs at this review) and accepted EA-016 as a limitation on 11-29. Slip: the weeks 1 to 4 exit isn't met: signing still waits on Microsoft and the FD-101 live run has no date. Main CI: 16 of the last 20 runs were cancelled as superseded by Release management under Chris's 11-28 card, so green runs are fewer but no red main is open |
