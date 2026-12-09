# DP-600 in KratosForge Academy

DP-600 (*Implementing Analytics Solutions Using Microsoft Fabric*, the Fabric Analytics Engineer
Associate certification) is the second Microsoft path in Academy, after DP-700. It extends the existing
Academy; it is not a separate application. The pack lives in
`sidecar/fabric_desktop/academy/packs/dp-600/` and is still `planned`, so learners don't see it yet.

**Learn it. Build it. Understand it. Optimize it. Reuse it.**

## Documents

| Document | What it holds |
| --- | --- |
| [Coverage matrix](coverage.md) | All 41 objectives (skills measured as of October 19, 2026) mapped to exercises, questions, templates, capstones, local execution, cloud needs, KratosForge features and Microsoft Learn docs |
| [Curriculum plan](curriculum.md) | The 125 planned exercises, 50 templates, 5 capstones, 5 practice exams, the question bank and the AI-ready enrichment track |
| [Local execution](local-execution.md) | What runs on the learner's PC, what needs Power BI Desktop, what is simulated, what needs Fabric; the DAX engine options |
| [DAX bridge design](dax-bridge-design.md) | How Academy runs real DAX through Power BI Desktop, read-only; for Security review |
| [Backlog](backlog.md) | Stories WR-880 to WR-899 with owners, gates and acceptance criteria |

## What already exists and is reused

The audit on 2026-12-09 (main `449ada2`) found most of the training platform already built:

- **Engines:** registry with shared competencies across packs (`registry.py`), exercise runner and
  adapters (DuckDB, Python/Polars, local PySpark API, Delta, pipelines, Git, .sqlproj, settings models,
  quiz), sandboxed grading, exam engine, readiness, spaced review (WR-752), study planner (WR-753),
  dataset generator (WR-754), study guide change check (ACD-020).
- **DP-700 content:** 102 live exercises and 574 questions. Thirteen DP-600 objectives share a
  competency with DP-700, so a learner who did those exercises keeps the evidence on both paths.
- **Product features DP-600 teaches with:** TMDL reader and writer (`tmdl.py`), model best-practice
  rules (`model_bpa.py`), Direct Lake fallback predictor and guardrails (`model_directlake.py`), model
  dictionary, OSSIE semantic conversions, lineage (`depgraph.py`), profiling, notebook templates and the
  surrogate and business key standards, and the Forge Blocks asset library (in review).
- **Not there yet:** a model-definition grader (TMDL, PBIP, PBIDS, PBIT), any DAX evaluation, local KQL,
  and question types beyond single and multiple choice.

## Principles

- **The default path needs no Fabric subscription.** Every objective has local practice. Cloud-only
  behaviour is taught as a labelled simulation, with optional learner-started cloud labs later.
- **Never call a simulation Fabric execution,** and never call a SQL translation of DAX "DAX".
- **Original content only.** No exam dumps, no recalled questions, no claims of being official or of
  guaranteeing a pass. KratosForge readiness is an estimate, not Microsoft's score.
- **Exam objectives and professional extras are kept apart.** Extras are marked and never count as
  exam coverage.
- **Reuse before building:** shared exercises through registry links, templates through Forge Blocks,
  screens as variants of the program's boards.

## Ownership

| Area | Owner |
| --- | --- |
| `packs/dp-600/`, `docs/academy/dp-600/`, story ACP-10 | DP-600 thread (lane `academy-dp600`, WR-880..899) |
| Academy engines, schemas, plan/review/catalog screens | Academy program thread (WR-750..769) |
| DP-700 content | Academy follow-ups thread |
| Template library | Forge Blocks thread (WR-850..879) |
| TMDL and semantic model tools | TMDL thread |
| Copy and screens | UX review |
| Merges | Release management only |

## Gates

New screens need a mockup and Chris's card tap. Any Fabric-verified check, any KQL execution and any
live Fabric run need Chris's decision first, and live runs only ever use `kf_tenant_test`. Engine
changes in `academy/` go through the Academy program thread. Grading follows DP-700's sandbox rules.
