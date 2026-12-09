---
site_group: Internal engineering
---

# Development operations

> **Internal — engineering working material.** This is a dated implementation, design, or planning record. Use the user guides for current instructions and check releases for shipped behavior.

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
| Local Execution | Local data engine and OneLake publishing | WR-184 deltalake 1.7: the unsupported-feature refusal test passes on 1.6 and 1.7 (no issue yet) | WR-185 Support deltalake 1.7: the below-1.7 cap is lifted only when the suite passes on 1.6 and 1.7 (no issue yet) | PB-015 live Prove run waits on Chris's yes (state kept in the backlog; its issue is closed until approved)<br>DuckDB for OneLake writes: route decision card with Chris (DuckDB 2 opt-in recommended); the DuckDB 2 pin move and any local test of the extension wait on it<br>Delta compatibility profile thread: the default-profile decision is with Chris | WR-184 (#3767, test-only, waits on CI), then WR-185 after WR-665 (#3749) merges: full deltalake 1.7 support, including Spark-written deletion vectors. In review: WR-180 (#3768). Merged: WR-181 (#3724), WR-182 (#3741), WR-183 (#3764). Local engine B has WR-191 to WR-194 (#3762, #3763). The DuckDB OneLake route and the Delta profile default wait on Chris. Next free id WR-186. |
| Microsoft Fabric | Build full warehouse development experience | WR-241 Local T-SQL: DATETIMEOFFSET and AT TIME ZONE match a Fabric Warehouse or are refused by name (no issue yet) | WR-737 Local T-SQL loud gaps: each function pinned in test_tsql_loud_gaps.py answers as a Fabric Warehouse or is refused with a next step (no issue yet)<br>WR-738 Local T-SQL errors carry the same error number and state as a Fabric Warehouse for the 20 commonest mistakes (no issue yet) | PB-002, PB-003, PB-049 and PB-052 live runs wait on Chris's yes (issues closed until approved)<br>WR-218's live check and Run 11 part 2 wait on Chris's yes (kf_tenant_test only)<br>The T-SQL variables and control-flow interpreter is a new capability: waits on Chris's go<br>#799 staging cleaner held | WR-241, WR-737 and WR-738 (and WR-739) are built on pushed Warehouse branches; their PRs wait until the Warehouse thread can open PRs (a card with Chris). Order: wr711, wr265 (WR-737), wr738, wr739, wr241. Warehouse B: WR-740 (#3649) and WR-741 (#3658) merged; WR-742 (#3701) and WR-743 (#3746) in review. SQL translator: WR-278/280 (#3731) and WR-283 (#3753) in review. Live runs and the T-SQL interpreter wait on Chris. |
| Databricks and Snowflake | Fabric and Databricks unified development | WR-357 Databricks SQL: an array index uses the same base as Databricks (WR-357), shipped with WR-354 (to_json(reverse(reverse(a)))) and WR-355 (reverse() in a lambda, bug 752) in one PR (no issue yet) | WR-358 Databricks SQL: percentile_cont(), median() and percentile() over a VARIANT stop by name, as Databricks refuses them (no issue yet)<br>WR-359 Spark arrays_zip given the same column twice names its fields as Spark does (no issue yet) | Databricks live runs need a workspace and Chris's yes<br>Snowflake live runs need an account and Chris's yes | WR-357 with WR-354 and WR-355 (bug 752), all built on one branch; the PR waits until the Dbx parity thread can open PRs (a card with Chris). WR-356 (Prod mapping and typed-name confirm before Jobs #3704 leaves Preview) belongs to the three-platform parity thread. Then WR-358 and WR-359, on branches. Next free id WR-360. |
| Enterprise Services | Finish governance follow-ups | WR-435 Hardening: docstrings on the hover card and the signature popup are covered by the credential-masking tests (no issue yet) | WR-436 Hardening: every notebook kernel answer is covered by the output-redaction tests (no issue yet)<br>WR-437 Hardening: runtime-worker engines are covered by the log and support-bundle redaction tests (no issue yet) | MSI or MSIX packaging is a new capability: decision card with Chris (MSI recommended)<br>Email notices for requests: decision card with Chris on how to send without an app registration (Power Automate flow recommended)<br>EA-024 rollback check runs on Chris's PC (he chose to check it on 2026-11-29)<br>Save support bundle (#1679) is merged; Chris's Windows click test isn't recorded | WR-435, then WR-436 and WR-437. WR-434 (#3751) is with Release management. PB-060 sensitive classification has a mockup waiting on Chris. |
| Developer Experience | UX and simplicity oversight | none |  | EA-030 Narrator pass runs on Chris's PC (he chose to check it on 2026-11-29)<br>Embed Studio (#1136) is merged as Preview; Chris's live report test isn't recorded | Queue empty. WR-512 closed with no PR: the Preview-exit sweep's test gaps are all on main (#3495, #3622 and earlier); what keeps the 14 features in Preview is a mockup, a Windows run or a live check, which wait on Chris. WR-139 (#3435), WR-511 (#3504) and WR-514 (#3622) merged. The orchestrator refills this queue; the Debugger lane is free. Next DevEx id WR-518. |
| Platform Engineering | Codebase audit and hardening | WR-671 Tests: the short memory soak checks each loop's steps, not how many loops fit (no issue yet) | WR-672 Tests: the Spark percentile one-pass check is not failed by garbage collection on slow runners (no issue yet) | PB-001 / EA-009 code signing waits on Microsoft identity validation (Chris)<br>#744 HD-030 waits on Chris's fail-closed decision | WR-671 (#3760, in review), then WR-672 (Coverage lands Local engine's patch). WR-670 (#3750) waits on CI; WR-612 (#3487), WR-615 (#3516), WR-618 (#3506), WR-662 (#3733), WR-663 (#3734), WR-669 (#3748) merged. WR-673 and WR-674 are CLI fixes from Chris's PC test. Next free id WR-675. |
<!-- END GENERATED: queues -->

### Side programs

A side program is a separate thread's work that Chris approved under one workstream, such as Learn or Power BI Embed Studio. It has its own cap on PRs waiting for review, so it neither waits behind the workstream's four nor takes their slots. Its stories are issues labelled with the workstream and a status. They are listed under `side_programs` in [workstreams.json](workstreams.json), and the Docs workflow checks that each one names a real workstream, a cap of 1 to 4, and stories with an issue, a title and a status. More stories at review than the cap is reported, not failed, like a short queue. The orchestrator adds a program when Chris gives it a go and updates its statuses at the weekly review.

<!-- BEGIN GENERATED: side-programs -->
| Side program | Workstream | Thread | Review cap | Stories |
| --- | --- | --- | --- | --- |
| Semantic engineering (Ossie, Semantic Views, TMDL) | Microsoft Fabric | TMDL and OSI conversion | 2 | ready: OSSIE-007a One TMDL emitter for the Direct Lake model ([#3278](https://github.com/KratosDataGod/KratosForge/issues/3278))<br>ready: OSSIE-012a Semantic fixture corpus per version profile ([#3279](https://github.com/KratosDataGod/KratosForge/issues/3279))<br>blocked: OSSIE-002a New and open Ossie files in the project ([#3280](https://github.com/KratosDataGod/KratosForge/issues/3280))<br>blocked: OSSIE-006d Semantic parity L3, live DAX side ([#3281](https://github.com/KratosDataGod/KratosForge/issues/3281)) |
| Central control plane | Enterprise Services | Central control plane | 2 | review: CP-015 Service registry and inventory engine ([#3282](https://github.com/KratosDataGod/KratosForge/issues/3282)) (PR #3214)<br>blocked: CP-012 First live Create of a KratosForge Environment ([#3283](https://github.com/KratosDataGod/KratosForge/issues/3283))<br>blocked: CP-011 Environment cost and inventory panels on the Environment screen ([#3284](https://github.com/KratosDataGod/KratosForge/issues/3284)) |
| KratosForge Academy DP-700 | Developer Experience | KratosForge Academy | 2 | review: ACD-013 Practice exam question types with partial credit ([#3286](https://github.com/KratosDataGod/KratosForge/issues/3286)) (PR #3239)<br>ready: E54 Eventstream loses events after a source schema change ([#3287](https://github.com/KratosDataGod/KratosForge/issues/3287))<br>blocked: ACD-014 Fabric-verified exercises ([#3288](https://github.com/KratosDataGod/KratosForge/issues/3288))<br>blocked: ACD-016 Real-Time Intelligence exercises with local KQL ([#3289](https://github.com/KratosDataGod/KratosForge/issues/3289)) |
| Fabric Excellence Assessment | Enterprise Services | Fabric Excellence Assessment | 2 | review: FEA-303 Lakehouse and Warehouse excellence controls ([#3290](https://github.com/KratosDataGod/KratosForge/issues/3290)) (PR #3275)<br>review: FEA-404 Accepted risk and exceptions ([#3291](https://github.com/KratosDataGod/KratosForge/issues/3291)) (PR #3264)<br>ready: FEA-106 Fabric API capability matrix for the assessment ([#3292](https://github.com/KratosDataGod/KratosForge/issues/3292))<br>blocked: FEA-205 Live assessment check in the test workspace ([#3293](https://github.com/KratosDataGod/KratosForge/issues/3293)) |
| Enterprise Savings Intelligence | Enterprise Services | Enterprise Savings Intelligence | 2 | ready: ESI-301 Optimization records with lifecycle and rollback ([#3294](https://github.com/KratosDataGod/KratosForge/issues/3294))<br>ready: ESI-402 Capacity headroom from imported timepoints ([#3295](https://github.com/KratosDataGod/KratosForge/issues/3295))<br>blocked: ESI-502 Cost and savings screens mockup ([#3296](https://github.com/KratosDataGod/KratosForge/issues/3296))<br>blocked: ESI-108 Live check of two installations writing at once ([#3297](https://github.com/KratosDataGod/KratosForge/issues/3297)) |
| Three-platform parity | Databricks and Snowflake | Three-platform parity | 2 | review: SF-005 Snowflake object listing and query history ([#3298](https://github.com/KratosDataGod/KratosForge/issues/3298)) (PR #3215)<br>review: PAR-002 More parity cases, including cases that expect an error ([#3299](https://github.com/KratosDataGod/KratosForge/issues/3299)) (PR #3245)<br>ready: PAR-003 Unified connection check across the three platforms ([#3300](https://github.com/KratosDataGod/KratosForge/issues/3300))<br>ready: SF-009 Snowflake stages and data loading ([#3301](https://github.com/KratosDataGod/KratosForge/issues/3301)) |
<!-- END GENERATED: side-programs -->

### Story ids

WR story ids come from a ledger, [story-ids.json](story-ids.json), so two lanes never give two stories the same id. Each lane owns blocks of ids and takes its next id from them; a smaller block inside a larger one belongs to its own lane.

| Lane | Workstream | Ids |
| --- | --- | --- |
| Local engine | Local Execution | WR-100 to WR-199, apart from Notebook parity's block; next WR-186 (Local engine B holds WR-190 to WR-199), and WR-123 to WR-129 stay free |
| Notebook parity | Developer Experience | WR-130 to WR-139, all used (WR-135 to WR-137 by #3368, WR-139 by #3435) |
| Warehouse | Microsoft Fabric | WR-200 to WR-269 (used up), WR-700 to WR-749 and WR-790 to WR-809; next WR-790 (WR-241 and WR-737 to WR-739 are built on Warehouse branches) |
| SQL translator | Microsoft Fabric | WR-270 to WR-299 |
| Dbx parity | Databricks and Snowflake | WR-300 to WR-399; next WR-360 |
| Governance | Enterprise Services | WR-400 to WR-499; next WR-438 |
| DevEx | Developer Experience | WR-500 to WR-599; next WR-518 (WR-507 is the extension channel fuzz story, WR-510 is #3413) |
| Platform | Platform Engineering | WR-600 to WR-699; next WR-675 |

`queues.py check` fails when a WR id in [workstreams.json](workstreams.json) is in no block, when a queued story's id is outside the blocks of its workstream's lanes, or when one id names two stories (two `new_stories` entries, or a slot or side-program title that starts with an id another story already has). Each error names the id and both places. Past collisions keep their ids and are recorded under `exceptions` with a note: WR-250 to WR-259 (Warehouse and the SQL translator) and WR-410 (the capacity hard stop and Governance's audit story). A lane's `next`, where set, must be in its own blocks. A new lane, or a lane that runs out of ids, gets a block in the ledger before its first story.

## One backlog

- **Stories live in GitHub Issues**, labelled `story`, a priority (`P0` to `P4`), a workstream (`ws:local-exec`, `ws:fabric`, `ws:dbx-snow`, `ws:enterprise`, `ws:devex`, `ws:platform`), a pillar and a status (`status:active`, `status:ready`, `status:blocked`, `status:review`). `queues.py body <story>` writes the issue body: workstream, platform, business value, requirements, acceptance criteria, dependencies, priority, agent, tests required and definition of done.
- **Scoring and inventory stay in the repo**: [PRODUCT_BACKLOG.json](../PRODUCT_BACKLOG.json) and [FEATURE_INVENTORY.json](../FEATURE_INVENTORY.json), maintained by the product check. A story's issue names its PB id; a new story gets a PB id at the next product check.
- **Never in issues:** security findings and anything that could help an attacker. The repository is public. Those stay private with Bug fix and security QC until fixed.
- PRs say `Fixes #<issue>` so merging closes the story.

## Weekly review (Mondays)

1. **About 15:17 UTC, automatic:** the [Weekly review workflow](https://github.com/KratosDataGod/KratosForge/actions/workflows/weekly-review.yml) runs `queues.py report` and opens an issue labelled `weekly-review`: PRs merged and opened, main CI, open PRs, story issues by status, the queue table, the queue check and the token note.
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
