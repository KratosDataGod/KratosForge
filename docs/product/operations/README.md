# Development operations

How the KratosForge development organization runs: six workstreams, one backlog in GitHub Issues, work queues, a weekly review, quality gates and how capacity is reported. Set up on 2026-10-28 from Chris's orchestrator brief. The [12-week roadmap](roadmap.md) is updated at every weekly review.

## The loop

Discover, prioritize, assign, build, test, review, merge, release, repeat. The orchestrator thread ("Orchestrate KratosForge product and development") owns the queues and the weekly review. Leads own delivery in their workstream. Release management is the only thread that merges.

## Six workstreams

Each workstream has one lead thread, which owns its queue and hands stories to the member threads. Shared files get one owner; when two threads need the same component, the lead decides who changes it.

| Workstream | Scope | Lead thread | Member threads |
| --- | --- | --- | --- |
| 1. Local Execution | DuckDB, Polars, Python, Spark API, Delta Lake, engines, hardware use, performance | Local data engine and OneLake publishing | Local TPC-H run slowdown (performance and cost evidence) |
| 2. Microsoft Fabric | Notebooks, pipelines, lakehouses, warehouses, semantic models, Direct Lake, OneLake, deployment | Build full warehouse development experience | Data Factory, Local Fabric pipeline execution, Git-native development, Best Practice Analyzer, TMDL and OSI conversion, Staging cleaner, Pin sync |
| 3. Databricks and Snowflake | Platform adapters, notebook compatibility, SQL, Snowpark, Spark, deployment | Fabric and Databricks unified development | Snowflake local-first development (research first) |
| 4. Enterprise Services | Metadata, governance, business keys, shared data assets, data quality, lineage, central optimization | Finish governance follow-ups | Metadata-driven data mesh, Workload management |
| 5. Developer Experience | UI and UX, debugging, testing, docs, project management, diagnostics | UX and simplicity oversight | VS Code integration, Action-first experience, Run continuous product management (backlog, inventory, docs audits) |
| 6. Platform Engineering | Architecture, security, tests, CI/CD, dependencies, code review, releases | Codebase audit and hardening | Release management, Engineering quality review, Bug fix and security QC, Enterprise readiness |

## Work queues

[workstreams.json](workstreams.json) is the machine-readable state: for each workstream its active story, the next two ready stories, more backlog, dependencies, blockers, the last completed work and the next action. A story is ready only when nothing it needs is waiting on Chris. A queue slot names a backlog story (`"story": "PB-031"`), or, for a story that has no PB id yet, its issue and title. `python docs/product/operations/tools/queues.py all` renders the table below and checks that each slot names a real story and that no story sits in two queues; the Docs workflow fails on those errors. A workstream short of an active or two ready stories is reported, not failed: the weekly report lists it and the lead or the orchestrator refills it.

Leads top up their own ready stories when they drop below two: no-go, no-mockup, no-spend work only, as an issue in the same format and labels, checked against main first. Work that needs a mockup, Chris's go or capacity spend goes to the orchestrator to batch for Chris. Leads keep each story's `status:` label current (`active` when started, `review` when its PR is open), so the weekly report's counts are right.

**Open issues.** Since 2026-11-02 fewer than five issues stay open, and only for work someone is doing now. A queued story's issue stays closed until its lead starts it: the lead reopens it, or links the PR to it. Its place in the queue is kept here and in [workstreams.json](workstreams.json).

**Work in progress.** Review and CI, not building, are the bottleneck. A workstream keeps at most four PRs waiting for a quality or security verdict (a PR with a PASS that only waits to merge doesn't count); past that, it works review findings before opening another. Review fixes go up as one push per PR, stacks are rebased only when their base merges, and a PR is stacked on another only when both change the same code.

<!-- BEGIN GENERATED: queues -->
| Workstream | Lead thread | Active | Ready next | Blockers | Next action |
| --- | --- | --- | --- | --- | --- |
| Local Execution | Local data engine and OneLake publishing | WR-1150 createDataFrame with a timestamp schema and the F functions answer as Spark on DuckDB 1.x, the engine the app ships (with WR-1151) (no issue yet) | WR-1069 Text in arithmetic is read as Spark's double, including Databricks parity's WR-1086 cases (no issue yet)<br>WR-1053 Higher-order F functions take Python lambdas (transform, filter, exists, forall, aggregate, zip_with), as PySpark does (no issue yet) | PB-015 live Prove run waits on Chris's yes (state kept in the backlog; its issue is closed until approved)<br>DuckDB for OneLake writes: route decision card with Chris (DuckDB 2 opt-in recommended); the DuckDB 2 pin move and any local test of the extension wait on it<br>Delta compatibility profile thread: the default-profile decision is with Chris | WR-1150 and WR-1151 (#4109, DuckDB 1.x parity, the shipping engine) and WR-833/834 (#4110) are in review. #4084 (WR-1061, WR-1062) merges next, then WR-1069, WR-1065 and WR-1152 open in that order (they stack on it). Local engine B: fix #4077 (WR-1051) for Security's hold and Parallel's 8.2, then #4081 (WR-1052), WR-1053, WR-1054. PB-147 stateful streaming on this PC (WR-1104) is approved to plan and build after the wrong-answer fixes; a new screen needs its own mockup and card. Next free ids WR-1153 (Local) and WR-1055 (Local engine B). |
| Microsoft Fabric | Build full warehouse development experience | WR-1111 Binary CAST/CONVERT and padded CHAR(n) columns give a warehouse's answers in local T-SQL (with WR-1112) (no issue yet) | WR-1113 DATEADD and DATEPART of a date part on a time value give Msg 9810, as a warehouse does (no issue yet)<br>WR-1033 JSON_MODIFY gives T-SQL's answer locally (no issue yet) | PB-002, PB-003, PB-049 and PB-052 live runs wait on Chris's yes (issues closed until approved)<br>WR-218's live check and Run 11 part 2 wait on Chris's yes (kf_tenant_test only)<br>The T-SQL variables and control-flow interpreter is a new capability: waits on Chris's go<br>#799 staging cleaner held<br>WR-796's live check on kf_tenant_test waits on Chris's tap | #4120 (WR-1111, WR-1112) is with Second and Security; #4075 (WR-800), then WR-809 on it. Warehouse B: #4083 (WR-1030), #4116 (WR-1032 HASHBYTES, after #4120), WR-1163 after #4083, then WR-1033. Checking the 11-28 work that never reached main (WR-725 to WR-736) against main left four silent gaps: a date part on a time (WR-1113, built on a branch), CONVERT styles 9 and 109, RANK with a frame (Msg 10752) and a frame with no ORDER BY (Msg 10756); Warehouse takes the last three from WR-1114. PB-150 (WR-1142), seeing and stopping running warehouse queries, is built against fakes with Security's pre-PR read and opens when a slot frees; a live stop needs its own card. BPA #4094 (WR-1120 to WR-1128), then WR-1129. TMDL #4091 (WR-1130 to WR-1132), WR-1133 waits on a card. Lakehouse optimize: #4113 (WR-831, WR-832), then WR-1022 to WR-1025 one at a time. SQL parity #4095, #4096. Next free ids WR-1114 (Warehouse), WR-1034 (Warehouse B), WR-1129 (BPA), WR-1134 (TMDL). |
| Databricks and Snowflake | Fabric and Databricks unified development | WR-1146 Set operations and calls type their columns as Spark does (fuzz round 7: WR-1146 to WR-1149, WR-1160, WR-1161, WR-1083, WR-1085) (no issue yet) | PB-143 Plan and deploy Snowflake object changes from a project (no issue yet)<br>WR-1044 Snowflake CTAS with a typed column list, SECURE VIEW, sequences, FLATTEN RECURSIVE and PIVOT ANY run locally (WR-1044 to WR-1049, WR-1078) (no issue yet) | Databricks live runs need a workspace and Chris's yes<br>Snowflake live runs need an account and Chris's yes<br>PB-149 (WR-1141) is mockup only until Chris taps a build | #4119 (fuzz round 7) is with Fourth and Security; #4101 (WR-1084) waits on Security. PB-143 (WR-1100) Snowflake plan and deploy is tapped: build it against fakes. SQL translator: #4098 (WR-1072 to WR-1077), then its second PR (WR-1044 to WR-1049, WR-1078, WR-1162) and WR-1079. PB-144 Monitor (#4105) and PB-146 access review (#4092) are fully reviewed. Next free ids WR-1087 (Databricks parity, then its new block WR-1210 to WR-1229) and WR-1170 (SQL translator). |
| Enterprise Services | Finish governance follow-ups | WR-1140 Lineage across Unity Catalog and Snowflake access history (PB-148), built and tested against fakes (no issue yet) | WR-1167 Rename and fix them in Impact: renaming a column rewrites the entity files that read it, after a preview (Preview) (no issue yet)<br>WR-1008 A never-loaded freshness promise on a declared-critical table opens an incident (no issue yet) | MSI or MSIX packaging is a new capability: decision card with Chris (MSI recommended)<br>Email notices for requests: decision card with Chris on how to send without an app registration (Power Automate flow recommended)<br>EA-024 rollback check runs on Chris's PC (he chose to check it on 2026-11-29)<br>Save support bundle (#1679) is merged; Chris's Windows click test isn't recorded | WR-456 (#4102) and WR-455 (#4052) are fully reviewed and wait for Release management; PB-146 (#4092) too. Lineage: #4072 (WR-1012) merges, then WR-1140 (PB-148) opens on its branch; WR-1167 is draft #4122 (Parallel and Security). Workload management: #4115 (WR-1008), #4114 (WR-1027), #4118 (WR-1028), #4082 (WR-1010), #4103 (WR-1011), #4105 (PB-144). Next free Governance id WR-457. |
| Developer Experience | UX and simplicity oversight | WR-1180 New installs skip the KratosForge rename splash and What's new (no issue yet) | WR-1181 Getting started asks for sign-in only once, on Home (no issue yet)<br>WR-543 Keyboard, focus and screen-reader fixes on the SQL page and Academy (WR-543 to WR-546) (no issue yet) | EA-030 Narrator pass runs on Chris's PC (he chose to check it on 2026-11-29)<br>Embed Studio (#1136) is merged as Preview; Chris's live report test isn't recorded | New-user walkthrough: #4099 (WR-1180), draft #4121 (WR-1181), then WR-1182 (UI parity) and WR-1183 to WR-1185 (UX). Keyboard sweeps: #4070 (WR-539 to WR-542) after #4072, #4106 (WR-543 to WR-546). UI parity: #4054 (WR-1091), then WR-1092. UX: #4111, then WR-535 ellipsis and WR-536 US spelling. Next free ids WR-547 (DevEx), WR-1092 (UI parity), WR-1187 (walkthrough). |
| Platform Engineering | Codebase audit and hardening | WR-1165 Run records change only under the run's lock (no issue yet) | WR-1166 The Snowflake nesting time test interleaves its depths, so a busy spell can't fail it (no issue yet)<br>PB-145 Run project checks and deploys in a team's CI pipeline (no issue yet) | PB-001 / EA-009 code signing waits on Microsoft identity validation (Chris)<br>#744 HD-030 waits on Chris's fail-closed decision | #4117 (WR-1165) has Fifth and Security; WR-1166 is opening. #4107 (WR-1164), #4108 (WR-1016) and #4112 (WR-1021) are in review. PB-145 stage 1 is #4093; stages 2 and 3 follow. Coverage WR-1026 opens in its next free slot. Next free ids WR-1190 (block WR-1190 to WR-1209). |
<!-- END GENERATED: queues -->

### Side programs

A side program is a separate thread's work that Chris approved under one workstream, such as Learn or Power BI Embed Studio. It has its own cap on PRs waiting for review, so it neither waits behind the workstream's four nor takes their slots. Its stories are issues labelled with the workstream and a status. They are listed under `side_programs` in [workstreams.json](workstreams.json), and the Docs workflow checks that each one names a real workstream, a cap of 1 to 4, and stories with an issue, a title and a status. More stories at review than the cap is reported, not failed, like a short queue. The orchestrator adds a program when Chris gives it a go and updates its statuses at the weekly review.

<!-- BEGIN GENERATED: side-programs -->
| Side program | Workstream | Thread | Review cap | Stories |
| --- | --- | --- | --- | --- |
| Semantic engineering (Ossie, Semantic Views, TMDL) | Microsoft Fabric | TMDL and OSI conversion | 2 | ready: OSSIE-007a One TMDL emitter for the Direct Lake model ([#3278](https://github.com/KratosDataGod/KratosForge/issues/3278))<br>ready: OSSIE-012a Semantic fixture corpus per version profile ([#3279](https://github.com/KratosDataGod/KratosForge/issues/3279))<br>blocked: OSSIE-002a New and open Ossie files in the project ([#3280](https://github.com/KratosDataGod/KratosForge/issues/3280))<br>blocked: OSSIE-006d Semantic parity L3, live DAX side ([#3281](https://github.com/KratosDataGod/KratosForge/issues/3281)) |
| Central control plane | Enterprise Services | Central control plane | 2 | blocked: CP-012 First live Create of a KratosForge Environment ([#3283](https://github.com/KratosDataGod/KratosForge/issues/3283))<br>blocked: CP-011 Environment cost and inventory panels on the Environment screen ([#3284](https://github.com/KratosDataGod/KratosForge/issues/3284)) |
| KratosForge Academy DP-700 | Developer Experience | KratosForge Academy | 2 | ready: E54 Eventstream loses events after a source schema change ([#3287](https://github.com/KratosDataGod/KratosForge/issues/3287))<br>blocked: ACD-014 Fabric-verified exercises ([#3288](https://github.com/KratosDataGod/KratosForge/issues/3288))<br>blocked: ACD-016 Real-Time Intelligence exercises with local KQL ([#3289](https://github.com/KratosDataGod/KratosForge/issues/3289)) |
| Fabric Excellence Assessment | Enterprise Services | Fabric Excellence Assessment | 2 | ready: FEA-106 Fabric API capability matrix for the assessment ([#3292](https://github.com/KratosDataGod/KratosForge/issues/3292))<br>blocked: FEA-205 Live assessment check in the test workspace ([#3293](https://github.com/KratosDataGod/KratosForge/issues/3293)) |
| Enterprise Savings Intelligence | Enterprise Services | Enterprise Savings Intelligence | 2 | ready: ESI-301 Optimization records with lifecycle and rollback ([#3294](https://github.com/KratosDataGod/KratosForge/issues/3294))<br>ready: ESI-402 Capacity headroom from imported timepoints ([#3295](https://github.com/KratosDataGod/KratosForge/issues/3295))<br>blocked: ESI-502 Cost and savings screens mockup ([#3296](https://github.com/KratosDataGod/KratosForge/issues/3296))<br>blocked: ESI-108 Live check of two installations writing at once ([#3297](https://github.com/KratosDataGod/KratosForge/issues/3297)) |
| Three-platform parity | Databricks and Snowflake | Three-platform parity | 2 | ready: PAR-003 Unified connection check across the three platforms ([#3300](https://github.com/KratosDataGod/KratosForge/issues/3300))<br>ready: SF-009 Snowflake stages and data loading ([#3301](https://github.com/KratosDataGod/KratosForge/issues/3301)) |
<!-- END GENERATED: side-programs -->

### Story ids

WR story ids come from a ledger, [story-ids.json](story-ids.json), so two lanes never give two stories the same id. Each lane owns blocks of ids and takes its next id from them; a smaller block inside a larger one belongs to its own lane. The table shows the ledger at the 2026-12-21 weekly review; the ledger wins where they differ. A lane with no next asks the orchestrator for its next id.

| Lane | Workstream | Ids | Next |
| --- | --- | --- | --- |
| Local engine | Local Execution | WR-100 to WR-199, WR-833 to WR-834, WR-920 to WR-939, WR-1060 to WR-1069, WR-1104, WR-1150 to WR-1159 | WR-1153 |
| Local engine B | Local Execution | WR-190 to WR-199, WR-1050 to WR-1059 | WR-1055 |
| Notebook parity | Developer Experience | WR-130 to WR-139 | ask the orchestrator |
| Warehouse | Microsoft Fabric | WR-200 to WR-269, WR-700 to WR-749, WR-790 to WR-809, WR-1110 to WR-1119, WR-1142 | WR-1114 |
| Warehouse B | Microsoft Fabric | WR-740 to WR-749, WR-1030 to WR-1039, WR-1163 | WR-1034 |
| SQL translator | Microsoft Fabric | WR-270 to WR-299 | ask the orchestrator |
| Dbx parity | Databricks and Snowflake | WR-300 to WR-399, WR-970 to WR-999, WR-1080 to WR-1089, WR-1100, WR-1141, WR-1146 to WR-1149, WR-1160 to WR-1161, WR-1210 to WR-1229 | WR-1087 |
| Governance | Enterprise Services | WR-400 to WR-499, WR-1103 | WR-457 |
| DevEx | Developer Experience | WR-500 to WR-599 | WR-547 |
| Platform | Platform Engineering | WR-600 to WR-699, WR-940 to WR-969, WR-1000 to WR-1029, WR-1164 to WR-1166, WR-1190 to WR-1209 | WR-1190 |
| Academy program | Developer Experience | WR-750 to WR-769 | WR-756 |
| App Studio program | Developer Experience | WR-770 to WR-789 | WR-780 |
| Commercialization and product growth | Platform Engineering | WR-900 to WR-919 | WR-904 |
| PC live test | Platform Engineering | WR-810 to WR-849 | ask the orchestrator |
| Forge Blocks | Developer Experience | WR-850 to WR-879 | ask the orchestrator |
| Academy DP-600 | Developer Experience | WR-880 to WR-899 | ask the orchestrator |
| SQL translator (Snowflake) | Databricks and Snowflake | WR-1040 to WR-1049, WR-1070 to WR-1079, WR-1162, WR-1170 to WR-1179 | WR-1170 |
| Workload management | Enterprise Services | WR-1007 to WR-1011, WR-1027 to WR-1028, WR-1101 | ask the orchestrator |
| Lineage | Enterprise Services | WR-1006, WR-1012, WR-1140, WR-1167 | ask the orchestrator |
| Lakehouse optimize | Microsoft Fabric | WR-831 to WR-832, WR-1022 to WR-1025 | ask the orchestrator |
| UI parity | Developer Experience | WR-1090 to WR-1099, WR-1144 | WR-1092 |
| Best Practice Analyzer | Microsoft Fabric | WR-1120 to WR-1129 | WR-1129 |
| TMDL | Microsoft Fabric | WR-1130 to WR-1139 | WR-1134 |
| SQL parity | Microsoft Fabric | WR-1143, WR-1145 | ask the orchestrator |
| Central platform | Platform Engineering | WR-1102 | ask the orchestrator |
| New-user walkthrough | Developer Experience | WR-1180 to WR-1189 | WR-1187 |

`queues.py check` fails when a WR id in [workstreams.json](workstreams.json) is in no block, when a queued story's id is outside the blocks of its workstream's lanes, or when one id names two stories (two `new_stories` entries, or a slot or side-program title that starts with an id another story already has). Each error names the id and both places. Past collisions keep their ids and are recorded under `exceptions` with a note: WR-250 to WR-259 (Warehouse and the SQL translator) and WR-410 (the capacity hard stop and Governance's audit story). A lane's `next`, where set, must be in its own blocks. A new lane, or a lane that runs out of ids, gets a block in the ledger before its first story.

## One backlog

- **Stories live in GitHub Issues**, labelled `story`, a priority (`P0` to `P4`), a workstream (`ws:local-exec`, `ws:fabric`, `ws:dbx-snow`, `ws:enterprise`, `ws:devex`, `ws:platform`), a pillar and a status (`status:active`, `status:ready`, `status:blocked`, `status:review`). `queues.py body <story>` writes the issue body: workstream, platform, business value, requirements, acceptance criteria, dependencies, priority, agent, tests required and definition of done.
- **Scoring and inventory stay in the repo**: [PRODUCT_BACKLOG.json](../PRODUCT_BACKLOG.json) and [FEATURE_INVENTORY.json](../FEATURE_INVENTORY.json), maintained by the product check. A story's issue names its PB id; a new story gets a PB id at the next product check.
- **Never in issues:** security findings and anything that could help an attacker. The repository is public. Those stay private with Bug fix and security QC until fixed.
- PRs say `Fixes #<issue>` so merging closes the story.

## Weekly review (Mondays)

1. **About 15:17 UTC, automatic:** the [Weekly review workflow](https://github.com/KratosDataGod/KratosForge/actions/workflows/weekly-review.yml) runs `queues.py report` and opens an issue labelled `weekly-review`: PRs merged and opened, main CI, open PRs, story issues by status, the queue table, the queue check and the token note. The issue is titled by that week's Monday, so a run that starts late (or a second one) updates it, and the open issues of earlier weeks are closed.
2. **17:00 UTC, scheduled Claude task:** the orchestrator thread reads that issue and does the review: audit merged work, reconcile feature status against the code, find defects and debt, look for Fabric, Databricks and Snowflake opportunities, reprioritize, write new stories, refill every queue, update the [roadmap](roadmap.md) and post the next seven days of assignments. It comments the recommendations and the decisions for Chris on the issue and messages each lead.

The twice-daily product check (11:42 and 23:42 UTC) keeps reconciling the inventory between reviews. Docs are audited every 50 merged PRs.

## Handoffs and quality gates

Every finished story ends with a handoff note on its PR: summary, files changed, tests run with results, known limits, remaining issues and follow-ups. A story is done only when:

- CI passes on the PR head (engine tests, UI tests, browser tests, cargo test, audit).
- Its tests fail without the change and cover the acceptance criteria.
- Engineering quality review gives a PASS on the exact head; a push after a PASS needs a new check.
- Bug fix and security QC reads it when it touches inbound surfaces, generated scripts, destructive actions, credentials, or process and ctypes code. Workload changes get Workload management's sign-off.
- Docs and the feature inventory are updated.
- Release management merges it. Merged moves the backlog item to In review; only Chris accepts.

New user-facing features need a mockup and Chris's typed go. Anything that spends Fabric capacity or cloud money needs his typed yes. Untested features are tagged Preview.

## Capacity and token use

Claude threads and GitHub can't read the Claude subscription's allocation, use or reset time, so no utilization percentage is reported. The weekly report shows proxies instead: story issues by status, workstreams short of ready work, PRs merged and main CI. When usage caps are tight, Release management and quality re-confirms go first, then small stories that can finish before the reset. A thread that stops mid-story leaves its branch, PR and next step on the story's issue so any thread can resume.
