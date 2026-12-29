# Target architecture

The target keeps the shape Academy has today: content is data, execution goes through adapters inside
the sandbox, evidence goes into the one profile ledger, and readiness, plans and progression are
computed from evidence. Everything new below is a module beside the existing ones, not a rewrite.

```
                        ┌──────────────────────────── Training packages (data) ─────────────────────────────┐
                        │ certification.json  modules/  exercises/  grading/  questions/  datasets/  arena/  │
                        │ capstones/  flashcards/  package.json (version, compatibility, licence, hashes)   │
                        └───────────────┬───────────────────────────────────────────────────────────────────┘
                                        │ verified, never executed on install
 ┌──────────────┐   ┌──────────────────▼─────────────────┐   ┌──────────────────────────┐
 │ Package      │──▶│ Registry (registry.py)             │◀──│ Study guide check        │
 │ manager (new)│   │ certifications, objectives, shared │   │ (guide_check.py, weekly) │
 └──────────────┘   │ competencies, lifecycle            │   └──────────────────────────┘
                    └───────┬───────────────┬────────────┘
                            │               │
        ┌───────────────────▼──┐   ┌────────▼──────────────┐   ┌─────────────────────────┐
        │ Lab engine           │   │ Exam engine (exam.py) │   │ Dataset generator (new) │
        │ exercises.py + the   │   │ + spaced review (new) │   │ industries × scales,    │
        │ adapters + sandbox   │   │ + flashcards (new)    │   │ planted problems        │
        └──────────┬───────────┘   └──────────┬────────────┘   └────────────┬────────────┘
                   │ academy.* evidence rows   │                            │ feeds labs
        ┌──────────▼───────────────────────────▼────────────┐
        │ Evidence ledger (progress.py, one per learner)     │──▶ Ranks, classes, skill trees,
        └──────────┬─────────────────────────────────────────┘    achievements (mastery/)
                   │
   ┌───────────────▼──────────┐   ┌─────────────────────────┐   ┌──────────────────────────┐
   │ Readiness (readiness.py) │──▶│ Study planner (new)     │   │ Optional sync (later)    │
   │ six measures             │   │ deterministic schedule  │   │ to the KratosForge       │
   └──────────────────────────┘   └─────────────────────────┘   │ workspace, with consent  │
                                                                └──────────────────────────┘
```

## New components

| Component | Module | What it does | Depends on | Needs |
| --- | --- | --- | --- | --- |
| Registry catalog fields | `academy/registry.py` | Lifecycle, credential type, renewal, verified date, shared competencies, sequence, hours estimate | none | Engine PR |
| More packs | `packs/dp-600`, `packs/pl-300`, `packs/dp-900` | Objectives word for word, status `planned` | Registry catalog fields | Engine PR; hidden from learners while planned |
| Spaced review | `academy/review.py` | Per-item schedule (Leitner boxes, fixed intervals 1, 3, 7, 16, 35 days), confidence ratings, "recognised" vs "did it" | Evidence rows | Chris card (new subsystem) |
| Flashcards | `packs/<id>/flashcards/` + `review.py` | Short recall prompts linked to objectives; reviewed through spaced review | Spaced review | Chris card; mockup for the screen |
| Study planner | `academy/planner.py` | Deterministic plan from target date, weekly hours, diagnostic and evidence; schedule templates 7/14/30/60/90 days and self-paced; recalculates on new evidence | Readiness, registry | Chris card; mockup |
| Dataset generator | `academy/datagen/` | Seeded generator for 10 industries × S/M/L/custom with planted problems and a manifest of every planted defect | none (DuckDB, Polars) | Chris card |
| Package manager | `academy/packages.py` | Install, validate, verify hashes and signature, version compatibility, safe extraction, uninstall; content only, never runs code on install | Registry | Chris card; Security read |
| Power BI Desktop bridge | `academy/pbi_external.py` | Finds a running Power BI Desktop through its documented external tools interface, runs read-only DAX queries for grading | none | Chris card; Security read; design first |
| Challenge Arena | `academy/arena.py` + `packs/<id>/arena/` | Challenges and Boss Battles built from existing exercise adapters; difficulty, timed and untimed | Lab engine | Chris card; mockup |
| Playground | `academy/playground/` | A scenario model of tenant, capacity, workspaces and items where decisions have visible consequences; built on the settings-model adapter | `configlab.py` | Chris card; mockup |
| Learner profiles | `progress_service.py` | Several learners per install, export and import, backup and restore | Evidence ledger | Chris card; Security read |
| Optional sync | control plane | Learner-approved upload of evidence summaries to the KratosForge workspace | Profiles | Later; Chris's approval and a consent design |

## Decisions recorded here

| # | Decision | Why |
| --- | --- | --- |
| AP-1 | No new execution engine. Labs use the existing adapters; Power BI Desktop is an external application, not an engine we ship. | The master prompt asks for justification; none exists that beats reuse. |
| AP-2 | The five execution categories map onto verification classes, with one new class, EXTERNAL VERIFIED. | Learners see one label system, not two. |
| AP-3 | Spaced review uses fixed Leitner intervals, not an adaptive model. | Deterministic, explainable, testable, no AI. |
| AP-4 | Plans are deterministic: same inputs, same plan. | Learners and reviewers can predict and trust it. |
| AP-5 | Packages carry data and reference solutions only. Code in a package (setup scripts, generators) runs only inside the learner sandbox and only when the learner starts that lab. | "Do not automatically execute untrusted code from downloaded packages." |
| AP-6 | Shared competencies are links in the registry, not copied objectives. | Learn once, count everywhere. |
| AP-7 | No mandatory AI anywhere in Academy. | Product principle. |
