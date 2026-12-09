# Backlog

Story ids come from the lane's block WR-850 to WR-879 (`docs/product/operations/story-ids.json`, lane
`forge-blocks`). "Gate" says what must happen before the story is built: *none*, a *mockup* Chris approves
on a card, a *card* tap for a new subsystem or live run, or *Security* (a read before merge). Every story
is one pull request, reviewed by Quality, plus Security where marked and UX for any user-facing words.

## Priority list

| Id | Story | Priority | Gate | Owner |
| --- | --- | --- | --- | --- |
| WR-850 | Program docs (this folder), lane in story-ids.json | P0 | none | this lane |
| WR-851 | Engine: block spec, template language, 8 blocks x 3 engines, verifier, library, CLI | P0 | Security | this lane |
| WR-852 | Notebook blocks panel: search, configure, preview, insert, reopen | P0 | mockup | this lane with UX |
| WR-853 | Library screens and service: personal and project libraries | P0 | mockup + Security | this lane with UX |
| WR-854 | Academy "Open in notebook", lesson and block links, "Save to my library" | P0 | mockup; Academy program agreement | this lane with Academy program |
| WR-855 | P0 lesson: required fields and quarantine, in the standard lesson structure | P0 | Academy follow-ups review | Academy follow-ups with this lane |
| WR-856 | Contextual dataframe actions (no AI) | P1 | mockup | this lane with UX |
| WR-857 | Palette entries for blocks | P1 | none (existing palette) | this lane |
| WR-858 | Read-only block capabilities for agents (MCP and local API) | P1 | Security | this lane with integrations owner |
| WR-859 | Compose a notebook from a recipe of block configurations (CLI and API) | P2 | none | this lane |
| WR-860 | Portability assessment before deployment | P1 | mockup | this lane with Deployment preview |
| WR-861 | Live verification on Fabric (Python and Spark) in kf_tenant_test | P1 | card (live run) | this lane |
| WR-862 | Live verification on Databricks | P1 | card + workspace | this lane with Dbx parity |
| WR-863 | Watermark checkpoint block and incremental scenario | P1 | Security (file I/O) | this lane |
| WR-864 | Align the business key registry's trim rule with the cross-engine rule | P1 | card (changes key text for rare keys) | Central platform with this lane |
| WR-865 | Block batch: ingestion (CSV, JSON, Parquet, Delta, SQL source, REST, schema discovery and enforcement) | P1 | Security (connections, file I/O) | this lane |
| WR-866 | Block batch: cleansing and transformation (nulls, dates, numbers, types, joins, aggregations, windows, pivot, flatten, mapping, schema alignment) | P1 | none | this lane with SQL translator for SQL forms |
| WR-867 | Block batch: quality (range, pattern, referential integrity, freshness, schema validation, quality score) | P1 | none | this lane with Governance |
| WR-868 | Block batch: keys (surrogate assignment, unknown members, registry lookup) and modeling (SCD 1, SCD 2, date dimension, fiscal calendar, fact lookups, late-arriving dimensions) | P1 | Security for registry access | this lane with Central platform |
| WR-869 | Block batch: incremental (composite watermarks, CDC, late records, idempotent Delta merge, retry and recovery) | P1 | Security (writes) | this lane with Local engine |
| WR-870 | Block batch: operations (execution logging, audit records, error handling, retry, performance timing, environment configuration, synthetic data) | P1 | none | this lane |
| WR-871 | Five end-to-end scenarios | P1 | none | this lane with Academy program |
| WR-872 | Enterprise library through the central workspace | P2 | card + Security | Central platform with this lane |
| WR-873 | Achievements for validated outcomes | P2 | mockup | Mastery with this lane |
| WR-874 | Success measures: baseline and tracking (on this PC only) | P1 | none | this lane |
| WR-875 | Save selected cells or a notebook as an asset | P1 | mockup | this lane with UX |
| WR-876 | PySpark blocks on KratosForge's local spark (DuckDB API) | P2 | none | this lane with Local engine |
| WR-877 | Progressive learning paths index | P2 | mockup | Academy program |
| WR-878, WR-879 | Reserved | | | |

The P0 vertical slice is WR-851 + WR-852 + WR-853 + WR-854 + WR-855: a learner opens the required-fields
lesson, the notebook opens with the block configured, runs locally, passes the check, saves the block to
the personal library and sees its portability before deployment.

## Stories

### WR-851 Engine

*As a developer, I want reusable components that write readable code for my engine, so I stop rewriting
standard logic.*

Acceptance criteria:

- Eight blocks (required fields, accepted values, unique key, deduplicate, standardize text, hash key,
  watermark filter, row count reconcile), each with Polars, DuckDB and PySpark implementations.
- Every block meets the spec; a block that doesn't fails to load.
- A configuration with any problem produces no code and lists every problem by parameter.
- Generated code imports only its engine and the standard library, holds no credentials, and parses with
  hostile names (quotes, backslashes, braces, injection attempts) as data.
- Each runtime shows verified only from a recorded green run; cloud runtimes stay unverified.
- The same tests give the same results on Polars, DuckDB (1.5.6 and 2.0) and Apache Spark 4.1.
- Library: new assets never replace others; stale saves are refused; 20 versions kept; imports untrusted
  with a new id; status shows customized and update available.
- CLI: `blocks list|show|generate|verify|save|library`.

Tests: `tests/test_forge_blocks.py` (spec, template language, filters, configuration, hostile names,
portability, marker round trip, re-run of every recorded claim, library, CLI, packaging).

### WR-852 Notebook blocks panel

Acceptance criteria: search finds a block by name, tag or category in under a second for 50+ blocks;
the configuration form is generated from parameters with column pickers from the selected dataframe;
problems show per field; the code preview equals what is inserted; Insert adds the Markdown and code
cells below the current cell and runs nothing; "Edit block settings" on a block cell reopens the panel
with its configuration; compatibility chips per target; keyboard only works end to end; axe finds no
violations. Tests: browser tests for search, configure, insert, reopen; a timed insert under 10 seconds.

### WR-853 Library screens and service

Acceptance criteria: personal library in the app data folder works with the network off; project
libraries appear for each Git repository opened in Source control; search, tags, favorites; history
with restore as a new version; badges for customized, update available, untrusted; import from a picked
file (untrusted) and export to Downloads (never replacing a file); a folder that is a link elsewhere is
refused (as SQL templates do). Tests: service tests with temp folders; Security read.

### WR-854 Academy to notebook

Acceptance criteria: "Open in notebook" creates a new local notebook named after the lesson with the
problem, the sample data cell and the block cells; the lesson's check validates the notebook's outputs in
the sandbox; "Save to my library" appears only after a passing check and tags the asset with the lesson;
blocks show "Learn this" when a lesson exists. Agreed with the Academy program thread before building.

### WR-855 P0 lesson: required fields and quarantine

Acceptance criteria: answers the ten lesson questions; synthetic customer data with missing and blank
values; a wrong implementation (dropping nulls silently) the learner runs and sees fail the check;
guided exercise, independent challenge (accepted values), hints; automated validation; runs offline.

### WR-858 Agent capabilities

Acceptance criteria: `blocks.list`, `blocks.describe`, `blocks.generate` registered in the integration
registry as read-only (no execution, no file writes), with JSON Schemas; appear in MCP and the local API
from the registry; argument limits; tests through `invoke`.

### WR-860 Portability assessment

Acceptance criteria: for a notebook and a target (Fabric Python, Fabric Spark, Databricks), lists each
block cell with its status on the target, required settings, cells that need a different engine, and
non-block cells as "not assessed"; nothing deploys from this screen.

### WR-861 / WR-862 Live verification

Acceptance criteria: after Chris's tap, each block's tests run as a notebook in `kf_tenant_test` (Fabric
Python and Spark) or the approved Databricks workspace; results are recorded with run id, runtime version
and date in a cloud section of `verification.json`; red runs are recorded as findings, never hidden.
Cost: capacity minutes on the test workspace only, stated on the card.

### WR-863 Watermark checkpoint

Acceptance criteria: load and commit a watermark in a JSON file at a path the developer gives; commit
only when given a passing validation result; atomic write; a failed or partial run leaves the old
watermark; replay with the same watermark is idempotent with a merge; duplicate timestamps handled by
`include`; tests for crash between load and commit.

### WR-864 Key registry trim alignment

Acceptance criteria: one written rule for which characters are trimmed in business key text, used by the
registry, templates and the hash key block; a migration note for keys whose text changes; Chris's tap
before the registry changes, because existing rare keys could get new surrogate keys.

### WR-865 to WR-870 Block batches

Each batch adds blocks to the spec with tests on all three local engines, the hostile-name and portability
tests, recorded verification, UX copy review and a Security read where the batch touches files,
connections or writes. Target after all batches: 50 or more blocks.

### WR-871 Scenarios

Acceptance criteria per scenario: sample data, a notebook built only from blocks plus explained glue code,
expected outputs, an automated check, and deployment notes per platform; runs offline.

### WR-874 Success measures

Acceptance criteria: counts kept on this PC only (inserts per asset, configurations refused, lesson
checks passed, time from "Open in notebook" to first passing check); a report page or CLI output;
estimated cloud capacity avoided always labelled as an estimate with its formula; nothing sent anywhere.

## Ownership

The initiative names agent roles; in this project they map to existing threads, and no new agent is
created.

| Role | Thread in this project | Owns here |
| --- | --- | --- |
| Product Manager | Product check (twice daily) | Priorities, acceptance criteria, backlog order |
| Training and Academy | Academy program; Academy follow-ups | Paths, lesson quality, certification mapping, WR-855, WR-877 |
| Notebook Experience | this lane, with Notebook parity owners | WR-852, WR-856, WR-857, WR-875 |
| Data Engineering | this lane | Blocks and patterns, WR-851, WR-863, WR-865..870 |
| Enterprise Data Architect | Central platform | Enterprise library, key registry alignment, WR-864, WR-872 |
| SQL and Warehouse | SQL translator; Warehouse | SQL dialect forms of blocks |
| Data Governance | Governance; Security | Quality standards, security reads |
| DevOps and Platform | Release Manager; Codebase audit | Packaging, CI on both DuckDB lines, versioning |
| Visual Experience | UX | Mockups, copy, accessibility |
| Overseer | Quality reviewers | Challenge complexity and duplication in review |
| Release Manager | RM | Merges, regression, release notes |
