# Academy integration design

Academy and the notebook become one path: a lesson teaches a concept with a block, opens a real notebook,
checks the result and saves what the learner built. This page is the design; Academy's own engine,
content and grading stay with the Academy program and Academy follow-ups threads, and this lane changes
none of them without that thread's agreement.

## The learner's path (the P0 vertical slice)

1. **Learn.** A lesson (for example "Check required fields and quarantine bad rows") answers the ten
   questions below and links the block it teaches.
2. **Open in notebook.** One button creates a new local notebook from the lesson: a Markdown cell with the
   problem, a cell that loads the lesson's sample data (generated locally, no cloud), and the block's cells
   with the lesson's configuration. The learner sees and owns all the code.
3. **Run locally.** The notebook's own kernel runs it on this PC (Polars or DuckDB by default; Spark
   lessons on the local `spark`).
4. **Inspect.** The existing data preview and profile show the data before and after each step;
   the metrics dict shows counts.
5. **Experiment.** The learner reopens the block's panel from its cell, changes a setting (threshold,
   severity), and sees the code change.
6. **Validate.** "Check my work" runs the exercise's grading predicate against the notebook's outputs in
   Academy's sandbox (grading material stays out of the workspace, as today).
7. **Understand mistakes.** Wrong-implementation examples and hints come from the exercise; the block's
   own error messages say what failed and by how much.
8. **Save.** After a passing check, "Save to my library" stores the configured block (and any cells the
   learner chooses) as a personal asset, tagged with the lesson.
9. **Reuse.** In any notebook, the asset inserts from the panel or the palette.
10. **Prepare for deployment.** The portability assessment shows which runtimes the cells are verified on
    and what changes for Fabric or Databricks; deploying uses the existing publish paths and needs the
    usual confirmations (and a tap for any live run).

## Standard lesson structure

Every practical lesson answers, in this order:

1. What problem are we solving?
2. Why does it matter?
3. What happens when it is done wrong? (a wrong implementation the learner runs and sees fail)
4. What patterns exist? (links to `learn/patterns.json` entries)
5. Which pattern do we use here, and why?
6. How does the code work? (the block's generated code, explained cell by cell)
7. How do we run it locally?
8. How do we validate the result? (the automated check)
9. How does it differ across platforms? (the block's compatibility and notes)
10. How do we reuse it? (save to library, insert elsewhere)

Each lesson has a guided exercise, an independent challenge, at least one intentionally wrong
implementation, hints, and automated validation. Sample data is synthetic (Academy's `datagen.py`) or
appropriately licensed. No certification exam questions are reproduced.

## Links both ways

- A block's `academy` field lists lesson ids; the panel shows "Learn this" when a lesson exists.
- A lesson lists block ids; the lesson page shows "Use this block" and "Open in notebook".
- Both are plain ids validated by tests (a lesson id a block names must exist once lessons ship).

## Paths

The four progressive paths map existing and planned content; they are an index over lessons, not a
separate course system:

| Path | Example lessons (blocks) |
| --- | --- |
| Foundations | Notebooks, Python and SQL, dataframes, types, reading and writing, basic transforms |
| Practitioner | Cleansing (standardize text, deduplicate), quality (required fields, accepted values, unique key), business keys (hash key), incremental (watermark filter), dimensional modeling, operational logging (row count reconcile) |
| Advanced | CDC, complex incremental with checkpoints, SCD Type 2, performance, recovery, schema evolution |
| Enterprise architect | Shared services, reusable assets, enterprise key management, governance, deployment architecture, cost |

Certification mapping uses the existing registry (DP-700 objectives verified on Microsoft Learn) and the
Databricks associate draft; mapping is by objective id, never by copying exam content.

## Scenarios

Five end-to-end scenarios (WR-871) reuse the same blocks: Bronze-Silver-Gold lakehouse; customer
dimension with SCD Type 2; incremental ingestion pipeline with checkpoints; data quality and quarantine
framework; sales star schema. Two migration scenarios (local to Fabric, local to Databricks) follow the
live verification stories. Each has sample data, expected outputs, an automated check and deployment notes.

## Recognition

Achievements go through the existing ranks and mastery system and count validated outcomes only: a lesson
check passed, a scenario's check green, a block saved after a passing check. Repeated runs earn nothing.
Because saved exam and check results can be edited on the PC, anything that would ever leave the PC or
feed organizational reliance must re-score from saved answers (the Security note on Academy results).

## Cloud

All core lessons run on this PC. Lessons that need Fabric or Databricks are labelled "Needs Fabric" or
"Needs Databricks" with the expected cost class, are optional, and run only after the learner confirms.
