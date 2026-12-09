# Current-state capability assessment

Audited on main at `aff1deb` (2026-12-09) with the shared `ai-commons` repository (standards, KratosForge
project status, mission prompt) and the project's existing lanes as inputs. Each finding names where it
lives so the next person can check it.

## Summary

KratosForge already has most of the raw parts this initiative needs, scattered across features that
don't know about each other. The notebook editor is at about 99% of its parity matrix
(`docs/product/editor-parity.md`). Data Wrangler already generates readable Polars code from a no-code
step list with every value passed through `repr()`. SQL templates already live in two places (this PC
and a Git repository) with import and export. Enterprise notebook templates already carry machine-readable
markup and refuse silent changes to released cells. Academy has a real exercise engine and sandbox.

What is missing is the layer that joins them: a **reusable, configurable, tested component** that a
lesson, the notebook, the CLI and an AI agent can all use; a **library** a developer keeps; and a
**path from a lesson into a real notebook**. Code snippets today are a fixed list of fourteen strings in
`app/ui/notebook.js` (`SNIPPETS`), with no parameters, tests, engines or compatibility.

## What exists

| Area | Where | State | Reuse for this program |
| --- | --- | --- | --- |
| Notebook editor | `app/ui/notebook.js`, `nb*.js` | Cells, multi-select, run above/below, interrupt, variables (`nbvars.js`), data preview and profile (`frame_page`, `frame_profile`), inputs (`nbinputs.js`), versions, Git diff, import/export (`notebook_formats.py`: .ipynb, Fabric and Databricks .py, .dbc). | Insert generated cells with the existing cell model `{type, source, meta}`. |
| Code snippets | `notebook.js` `SNIPPETS` | 14 fixed strings in the explorer's Resources tab. | Replaced over time by block search; kept until the panel ships. |
| Data Wrangler | `sidecar/fabric_desktop/wrangler.py`, `app/ui/wrangler.js` | No-code steps on a table output, written as Polars with `repr()`-quoted values; preview runs the same code. | The safety model Forge Blocks generalizes; contextual entry point for dataframe actions. |
| Command palette | `app/ui/app.js` `openPalette` | Global palette and rebindable shortcuts. | Add "Insert block" entries (no new palette). |
| SQL templates | `sql_templates_service.py` | Two places: `mine` (app data) and each Git repository opened in Source control; export to Downloads, import from a picked file. | The same two places for the personal and project asset libraries. |
| Notebook templates | `sidecar/fabric_desktop/notebook_templates/` | Silver, Gold dim T1/T2, Gold fact for Fabric, Databricks and Snowflake; `# kratosforge:standard` markup; `standards.json` hashes; CLI `templates`. Picker UI never got a mockup. | Complete-notebook assets in the standard library; same markup idea for block provenance. |
| Business key registry | `meta/keys.py`, `central/` (`issue_keys`) | Centralized surrogate keys in `LH_Keys`; composite key text rule (trim, `||`, escape `\|`). | The hash key block uses the same text rule (see the trim finding below). |
| Spark hash parity | `spark_hash.py` | Spark's `hash()`/`xxhash64()` reproduced on DuckDB, checked against Spark 3.5.3. | Precedent for proving cross-engine hash equality by test, not assumption. |
| Academy engine | `sidecar/fabric_desktop/academy/` | Registry, 102 DP-700 exercises, eight execution adapters, sandbox with grading kept out of reach, readiness. | Lessons link to blocks; exercises open as notebooks; completed work saves to the library. |
| Learn patterns | `learn/patterns.json` | Design patterns (for example DP-01 incremental or full refresh) with explanations. | Patterns link to the blocks that implement them. |
| Integration registry | `integrations/registry.py` | One capability registry generates MCP tools and the local API. | Read-only block tools for external AI agents (no new transport). |
| Local Spark | `spark_local.py` | DuckDB's PySpark-compatible API as `spark` on this PC. | A later runtime row for PySpark blocks (not counted as Apache Spark). |
| Ranks and mastery | `ranks.py`, `mastery/` | Ranks, classes, achievements. | Reward validated block and lesson outcomes. |

## Findings that change the plan

1. **The engines don't trim the same characters.** `meta/keys.py` strips all Unicode whitespace
   (Polars `strip_chars()`), Spark's `trim()` strips spaces only, DuckDB's `trim()` spaces only. A
   business key with a tab or non-breaking space gets different text, and a different hash, depending on
   the engine. The hash key block fixes one rule (space, tab, CR, LF on every engine) and proves it on
   three engines; aligning the registry is story WR-864.
2. **Real Apache Spark runs on a developer machine.** PySpark 4.1.4 with Java 21 ran every block's tests
   locally (the same Spark line as Fabric Runtime 2.0). That gives a meaningful *Apache Spark (local)*
   verification, still distinct from *Fabric Spark* or *Databricks*, which stay unverified until live.
3. **Fabric Runtime 1.3 is end-of-support-announced; Runtime 2.0 (Spark 4.1, Delta 4.2, Python 3.13) is
   the GA default** ([Microsoft Learn](https://learn.microsoft.com/fabric/data-engineering/runtime)).
   Compatibility targets Runtime 2.0 first.
4. **DuckDB 2.0 removed `fetchone()` on relations.** Generated DuckDB code uses `fetchall()`, which works
   on 1.5.6 and 2.0 (both tested).
5. **Polars 2.0 changed `is_in` with a Series.** Generated Polars code uses semi and anti joins instead,
   which mean the same thing on 1.x and 2.x.

## Baseline measurements

Measured on 2026-12-09 unless marked as a method still to measure. Estimates are labelled as estimates.

| Measure | Baseline | Target | How it is measured |
| --- | --- | --- | --- |
| Tested reusable components | 0 (snippets have no tests) → 8 in the engine PR | 50 | Blocks whose local runtimes are all recorded *verified* (`blocks list`). |
| Verified runtime implementations | 0 → 24 local (8 blocks x Polars, DuckDB, Apache Spark 4.1) | every block on every local runtime; representative cloud | `verification.json`, re-run by the test suite. |
| Verified cloud implementations | 0 | representative blocks on Fabric Spark and Databricks | Live-run records (WR-861, WR-862). |
| Complete end-to-end scenarios | 0 (four notebook templates are parts, not scenarios) | 5 | Scenario folders with sample data, expected outputs and a passing check (WR-871). |
| Core exercises executable locally | DP-700: 66 of 66 items self-test with the network blocked (2026-11-10 offline audit) | 100% of designated core | Academy offline audit, repeated per path. |
| Time to insert a common component | not measurable (no panel) | under 10 seconds from search | Timed UI test on the panel (WR-852). |
| Time to first practical exercise / first working notebook | to measure | to be set from the baseline | Scripted walk-through timed on the reference PC (WR-874). |
| Template reuse | not tracked | tracked | Library counts of inserts per asset, on this PC only (WR-874). |
| Developer errors prevented | not tracked | tracked | Count of configurations refused by validation before code was written (WR-874). |
| Cloud capacity avoided by local practice | not measured | reported as an **estimate** | Local run time x a stated CU rate, always labelled estimated, never as savings (WR-874). |
| AI subscription needed for core learning and blocks | none | none | Blocks and lessons have no AI dependency (design rule). |
