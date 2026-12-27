# Optimization engine (OE-001, OE-003 and OE-004, Preview)

The optimization engine looks at a Fabric workspace, or every workspace on a capacity that you can
see, and finds work that doesn't need to run, runs twice, or could run better. Every finding is an
**opportunity** with its evidence, how sure the engine is, what it is worth (measured, estimated or
Unknown), what to do next, how to check it and how to undo it.

Use it in **Optimize > Assessment > Opportunities** (Preview): pick a workspace or a capacity and the run history period (7, 30 or 90 days), then choose **Assess**, or try the demonstration fixture first. The engine call behind it is `optimization_assess`. The inventory, gap analysis, backlog and architecture are in [engine-plan.md](engine-plan.md).

## What it reads

Reads only. No Fabric job starts, and nothing is written to Fabric or OneLake.

| Read | Fabric API | Why |
| --- | --- | --- |
| The workspace, or the workspaces on a capacity | `GET /workspaces/{id}`, `GET /workspaces` | What to assess. A capacity assessment covers only the workspaces you can see, up to 25. |
| Its items | `GET /workspaces/{id}/items` | The workloads. |
| Notebook and pipeline definitions | `POST /workspaces/{id}/items/{id}/getDefinition` | The code and activities to analyze. Up to 300 per workspace. |
| Their job history | `GET /workspaces/{id}/items/{id}/jobs/instances` | How often they run, on a schedule or not, and for how long. |

One assessment makes at most 1,500 Fabric reads and stops reading after 4 minutes. Anything past that budget is listed as not read, and `scope.budget` says the budget was reached.

On this PC it also reads the usage files you imported (Optimize > Cost and savings), which are the only
source of measured CU, and the price per CU hour.

No new permission is needed: getDefinition uses the Item.ReadWrite.All scope sign-in already asks for
(see docs/permissions.md), and the call never writes. A definition or history you can't read is listed in
the result's `coverage`, never guessed.

Code is parsed, never run. The result keeps no notebook code or pipeline JSON beyond the evidence each
opportunity cites (a Copy activity's source settings, a cell and line number).

## What it finds (this slice)

| Rule | Finds | Action | Confidence |
| --- | --- | --- | --- |
| OE-DUP-NB | Notebooks on the same default lakehouse with the same code once comments, docstrings, spacing, quote style and SQL keyword case are set aside (string literals keep their case), compared by Python syntax tree, cell by cell | Eliminate the copies' runs | Proven; High when run history is missing |
| OE-DUP-NB-SUSPECT | The same code with no default lakehouse in the definitions: which data each reads isn't known | Check, then consolidate; nothing is marked to remove and no saving is claimed | Medium |
| OE-DUP-NB-PARAM | The same code on different default lakehouses: not duplicate processing, but duplicate maintenance | Consolidate into one parameterized notebook | Proven (no capacity is claimed) |
| OE-NEAR-NB | Two notebooks share at least 80% of their code cells (compared as above, 3 cells or more) but aren't identical. The evidence lists which cells differ. Cells found in more than 50 notebooks don't make a pair; notebooks made of at least 80% such cells (many copies of one template) are reported once as a group instead ("N notebooks are mostly the same code"). The set of such cells the most notebooks hold is taken as the template. A copy that holds at least 80% of a template's cells, with no more than 20% of its own, joins that template's group whatever order the notebooks are read in, and the evidence counts the copies that leave template cells out. A copy that matches no template starts one of its own, which is reported once another copy joins it. At most 200 pairs and 200 groups are listed, most alike and largest first | Compare the differing cells, then keep one or make one parameterized notebook | Medium (no capacity saving is claimed, because the code doesn't show what the difference does) |
| OE-DUP-COPY | Copy activities in different pipelines with the same source and the same sink | Eliminate one | High; Medium when the source uses expressions |
| OE-REPEAT-EXTRACT | Copy activities with the same source and different sinks | Consolidate: land once, share (shortcut) | Medium |
| OE-FULL-REFRESH | Workloads that run on a schedule and rewrite whole tables: an overwrite with no replaceWhere (rule NB007), INSERT OVERWRITE without a partition, CREATE OR REPLACE TABLE ... AS SELECT, a Copy whose table action is Overwrite | Optimize in place (incremental) | Medium |
| OE-RUN-TWICE | A notebook that runs on its own schedule and is also run by a pipeline that runs on a schedule (both job histories read, both with scheduled runs). Only a notebook activity that names the notebook by id counts, not one named by an expression, and an inactive activity doesn't count. A notebook run that started while a pipeline that runs it was running is counted as the pipeline's, however Fabric labels it, so only runs its own schedule started count. With more than 2,000 scheduled runs on either side, who started a run isn't worked out and nothing is flagged. Runs are judged, not the current schedule, so a schedule turned off during the period is still flagged. One finding per notebook, naming every such pipeline | Eliminate one of the two triggers | Medium; Low when the pipeline passes parameters or runs it inside a branch or loop. No saving is claimed, because which runs are redundant isn't measured |
| OE-SLOW-CODE | A notebook that runs on a schedule (job history read, with scheduled runs) whose code the notebook rules flag for making Spark do more work than it needs to: collect() or toPandas() without a limit (NB003), a table written inside a loop (NB010), count() again and again on one DataFrame (NB011), a Python UDF (NB018). One finding per notebook, listing the first 10 places in cell order and counting the rest | Optimize in place | Medium. No saving is claimed, because how much faster the changed code runs depends on the data and isn't measured |
| OE-SCHED-OVERLAP | A notebook or pipeline (job history read) with at least 2 scheduled runs that started while an earlier scheduled run of the same item was still running, from Fabric's start and end times; a run Fabric says is in progress counts as running until the assessment, and a run that ended without an end time (failed, cancelled, deduped, never started) takes no time. A run that starts exactly when the last one ends doesn't overlap. Caused by two schedules on one item or a schedule more frequent than a run takes; a run that started within a minute of the one before points to a second schedule. With more than 2,000 scheduled runs, run times aren't kept and nothing is flagged. One finding per item, listing the first 5 overlapping runs and counting the rest | Eliminate the second schedule when runs start within a minute of each other; otherwise optimize the schedule in place | Medium when runs start within a minute of each other; Low otherwise. No saving is claimed, because which runs are redundant isn't measured |
| OE-FULL-LOAD | A pipeline that runs on a schedule (job history read) with a Copy activity that reads a whole database table every run: a SQL-family source (SQL Server, Azure SQL, Warehouse, Lakehouse table, Oracle, PostgreSQL and the like) with a table and no query, or a SELECT with no WHERE and no row limit (TOP, LIMIT, FETCH FIRST, TABLESAMPLE), once comments and strings are set aside. A source that uses an expression (often a watermark), a stored procedure, or any other source type (files, APIs, OData, Dataverse, Mongo, Kusto) isn't flagged, and a Copy that overwrites its table is OE-FULL-REFRESH. The evidence says when the sink empties the table first or appends. One finding per pipeline, naming each such Copy | Optimize in place (copy only what changed, with a watermark) | Low, because small lookup tables are often loaded whole on purpose and row counts aren't read. No saving is claimed, because how much of the table changes between runs isn't measured |
| OE-XRAY-SMALL-FILES, OE-XRAY-VACUUM, OE-XRAY-STALE, OE-XRAY-EMPTY, OE-XRAY-STAGING | Estate X-ray's own table and lakehouse findings (small files, vacuum due, not written for 30 days, empty lakehouse, older Dataflow Gen2 staging lakehouse), taken from the last X-ray scan on this PC for the assessed workspaces, leaving out findings dismissed or removed in X-ray. Nothing is scanned again, and the coverage names the scan's time. One per X-ray finding, keyed by lakehouse and table. Access, cost and not-Delta findings aren't included | Optimize in place (small files, vacuum); Eliminate (stale, empty, staging) | High for small files and vacuum (read from the Delta log); Medium for empty and staging; Low for stale. No run time or CU is claimed and none is counted in the totals, because a lakehouse isn't a scheduled workload and what compaction or a vacuum is worth isn't measured |
| OE-DUP-TABLE | Tables in different lakehouses (in the assessed workspaces, from the last X-ray scan) with the same columns, names in any case and order with their types, and the same row count of at least 1,000, all read from each table's Delta log (no data file is opened). Tables in one lakehouse aren't compared, and tables with the same version, size, files and last write are counted once, because a OneLake shortcut reads its target's log. A table whose protocol allows deletion vectors has no row count (its files' counts may include deleted rows) and isn't compared. One finding per group, naming the first 20 tables and counting the rest | Consolidate: keep one and let the others read it through a OneLake shortcut | Medium; Low when the tables are in different workspaces, which may keep them apart on purpose. No saving is claimed and nothing is counted in the totals, because matching columns and counts doesn't prove the rows are the same |
| OE-MODEL-PERF | A semantic model in the assessed workspaces whose last best practices check (semantic-link-labs, run in Fabric, kept on this PC) found Performance rules at Error or Warning. One finding per model, listing the first 10 findings and counting the rest. A check kept before this change takes its workspace and model from its file name, and shows the model by its id until the next check. Text from the results file is cut to 500 characters, only https help links are kept, and a check whose ids aren't Fabric ids is left out. When rules couldn't check every object, the evidence says the list may be incomplete | Optimize in place | High (the rules read the model itself). No run time or CU is claimed and nothing is counted in the totals, because how much faster the model refreshes or answers isn't measured |

Names are never compared. Two notebooks called the same thing with different code are not duplicates.

## What an opportunity is worth

Impact uses the measurement model (docs/finops/plan.md): measured, estimated, scenario or Unknown.

- **Run time** is measured from Fabric's job history (end minus start of each finished run).
- **CU** is measured only from an imported Capacity Metrics or Cost Management export, matched to the item
  by workspace and item name. Without one, CU is **Unknown**, never 0.
- **Per month** figures are estimates: the measured period scaled to 30 days.
- When an opportunity removes only part of a workload (an incremental load instead of a full one), how
  much is Unknown until it's measured with a before and after run. No percentage is assumed.
- **CU value** is the CU at your price per CU hour (or the default list price, and the result says which).
  It is never called a saving: `realizable` is false, because money is saved only when a capacity is
  resized, paused or retired, or on pay-as-you-go. **Verified** is Unknown until a change is implemented
  and measured.

## Totals never count twice

Totals add up per workload, not per opportunity. When two opportunities touch the same workload, the one
earlier in the six-question order counts (eliminate, consolidate, optimize in place, redesign, reschedule,
run locally, hybrid, keep in Fabric), then the surer one; the other is marked `counted: false` with
`overlaps` naming it. A workload whose saving isn't measured yet adds an Unknown part, which makes the
total incomplete (`complete: false`, `unknown_parts`), never bigger.

## The Opportunities view

- **Highest-value next action**: the top counted opportunity, what's there now and what to do.
- **Totals per month**: Fabric run time freed, capacity freed, CU value and Verified, each labelled Measured, Estimated or Unknown, with **Incomplete** when part is Unknown, and the reminder that freed capacity is not money saved.
- **What was read**: items, what was analyzed, what couldn't be read and why, item types not analyzed yet, and every workload's runs.
- **Opportunities**: ranked; rows not counted in the totals are dimmed and say why.
- Choosing an opportunity opens its evidence (with sources), what it's worth and how that was worked out, the checks before changing anything, how to undo it, other ways, and buttons that open its items in Fabric. A demonstration item has nothing to open.

## The call

`optimization_assess(workspace_id="", capacity_id="", days=30, demo=False)`

Returns `workloads`, `opportunities` (ranked: counted first, then by confidence, known size, effort, risk),
`totals`, `counts`, `coverage` (what was and wasn't read, which item types aren't analyzed yet), `price`,
and `next_action` (the top opportunity's next step, or what to fix when nothing could be read). When
nothing is found it says that isn't proof there is nothing.

A definition left unread by the assessment's own limits carries `limit` in `coverage.not_read`: `budget`
(the read budget ran out) or `cap` (past the first 300 notebooks and pipelines in a workspace). If every
unread definition is a limit, `next_action` is `read_limit`: it says why, and that it isn't about access.
Only definitions that failed to read get `fix_access`, which asks you to check your access to them.

`demo=True` runs a **demonstration fixture**: a made-up workspace, runs and usage file, labelled as a
fixture on the result and on every opportunity. It makes no Fabric call. It shows how the engine works;
nothing in it is a finding or a saving.

## Sharing an assessment (OE-004)

`optimization_share(share_id, approve=False, confirm="")` adds an assessment made on this PC to the
central Optimize lakehouse, so a team sees one list. An assessment returns its `share_id`. This PC keeps
its last 5 assessments in memory. After a restart, or once 5 newer ones are made, assess again. The rows
are rebuilt from what this PC kept, never taken from the app.

- Optimize's own writer and ask do the writing (the Opportunities tab reads the same tables). Without
  `approve`, nothing is written: the call says what it would add and gives a `confirm`. It writes only
  with `approve` and that `confirm`. If the assessment changed since, it asks again. The call is
  audited fail-closed: its audit line is written first, and it is refused if that line can't be written.
- Each opportunity becomes one finding and one recommendation in `fdopt_findings` and
  `fdopt_recommendations`:
  - rule `oe.<rule>` (for example `oe.dup-nb`);
  - the item to keep, or else the first by id, as its item;
  - the opportunity id as its target.
  The same rule on the same items is the same finding on every PC. If one is **dismissed** in Optimize,
  it stays dismissed when it's found again. If the set of items changes, it is a new opportunity.
- Severity: High for proven or high confidence, then Medium and Low. Info is for an opportunity not
  counted in the totals.
- The evidence and impact are kept as JSON. Anything that looks like a secret is removed from them
  and from all text, both before the rows reach the writer and again in the writer. No code or data
  is shared.
- A demonstration fixture is never shared.

In the app (Preview), **Share with your team...** sits on the Opportunities header of Assessment. It
calls `optimization_share_preview(share_id)`, which writes nothing and returns the ask instead of raising
it: the counts, the engine's own sentence (`text`), the `confirm`, and the lakehouse. The dialog shows that
sentence word for word, and **Share** sends back that `confirm` unchanged. If the findings changed, the
engine asks again and the dialog says so. The line under the header says what happened: shared, waiting
on this PC because the lakehouse couldn't be reached, refused (nothing shared), or that the assessment
must be made again after a restart. With no central lakehouse, or read-only access to it, the button is
off and the line says why. The demonstration fixture has no Share.

## Not done yet

A background job with progress and Stop for large capacities, duplicate tables and semantic models, SQL and Spark analyzers,
local execution classes and the network model, the capacity planner and the savings ledger. See the
backlog in [engine-plan.md](engine-plan.md).
