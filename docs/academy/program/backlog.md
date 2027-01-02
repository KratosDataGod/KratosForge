# Backlog

Priorities: **P0** unblocks learners now, **P1** Phase 1 and 2 of the [roadmap](roadmap.md), **P2** Phase
3, **P3** Phase 4. "Gate" says what must happen before building: *none* (engine or content on an approved
direction), *card* (Chris approves on a card that states exactly what the tap approves), *mockup*
(Chris approves a mockup first). Story ids are `ACP-nn`; WR ids come from this lane's block WR-750 to
WR-769 when a story starts.

## Priority list

| Id | Story | Priority | Gate | Owner | WR |
| --- | --- | --- | --- | --- | --- |
| — | Publish the reviewed DP-700 drafts in batches | P0 | Done 2026-12-09 (#3822) | Academy follow-ups | theirs |
| — | Readiness Knowledge from exams, offline profile (#3612); E101 to E104 | P0 | none | Academy follow-ups | theirs |
| ACP-01 | Program docs (this folder) | P0 | none | This lane | WR-750 |
| ACP-02 | Registry catalog fields and DP-600, PL-300, DP-900 planned registries | P1 | none (data; drafts hidden) | This lane | WR-751 |
| ACP-03 | Shared competencies across packs | P1 | none | This lane | |
| ACP-04 | Spaced review engine with confidence ratings | P1 | card | This lane | |
| ACP-05 | Study planner engine (deterministic schedules) | P1 | card | This lane | |
| ACP-06 | Multi-industry dataset generator | P1 | card | This lane | |
| ACP-07 | Plan, review, catalog and dataset screens (boards 8 to 12) | P1 | Mockups approved and build tapped 2026-12-10 | This lane with UX | WR-756 to WR-760 |
| ACP-12 | Certification picker in the header, planned certifications listed as coming (board 17) | P1 | Mockup approved and build tapped 2026-12-28 | This lane with UX | WR-761 |
| ACP-13 | Learn lessons on Path and the exercise page (board 16) | P1 | Mockup approved and build tapped 2026-12-28 | This lane with UX | WR-762 |
| ACP-08 | Five-category execution label and EXTERNAL VERIFIED class | P1 | none (labels on existing data) | This lane | |
| ACP-10 | DP-600 path content: shared exercises linked, new exercises, questions | P1 | none (approved direction: more certification content) after ACP-02 | DP-600 thread since 2026-12-09 ([DP-600 backlog](../dp-600/backlog.md)) | WR-880..899 |
| ACP-11 | DP-900 path content | P2 | after ACP-02 | This lane | |
| ACP-20 | Training package format and installer | P2 | card + Security read | This lane | |
| ACP-21 | Learner profiles, export and import, backup and restore | P2 | card + Security read | This lane | |
| ACP-30 | Power BI Desktop external-application bridge (design, then build) | P2 | card + Security read | This lane | |
| ACP-31 | PL-300 path content | P2 | after ACP-30 | This lane | |
| ACP-40 | Challenge Arena and Boss Battles | P2 | card + mockup | This lane | |
| ACP-41 | Fabric training playground | P3 | card + mockup + design review | This lane | |
| ACP-42 | Capstone portfolio export | P2 | mockup | This lane | |
| ACP-43 | Learn while you work links | P3 | mockup | This lane with UX | |
| ACP-50 | Optional sync of learning records | P3 | card + consent design + Security | Later | |
| ACP-51 | Community packages | P3 | card | Later | |
| — | Fabric-verified checks (ACD-014), local KQL (ACD-016) | — | Chris's decision (open since 11-20) | Academy | |

## Stories

### ACP-02 Registry catalog fields and new planned registries
**As** a learner choosing a certification, **I want** DP-600, PL-300 and DP-900 described from Microsoft's
current study guides, **so that** what Academy plans for them is accurate and checked weekly.

Acceptance:
- `certification.json` for `dp-600` (41 objectives, as of 2026-10-19), `pl-300` (78, as of 2026-04-20),
  `dp-900` (30, as of 2026-07-21), each word for word with weight ranges, source URL, snapshot hash,
  `verified_on` 2026-12-03.
- Packs are `status: planned`; no learner screen lists a planned pack, and exams and readiness refuse one.
- Every objective has a status of `planned`; registry `problems()` is empty.
- The schema stays `@1`: the new fields are optional, and existing packs load unchanged.
- The weekly study guide check covers the new packs.
Tests: registry loads all packs; objective counts; a reworded objective without a new hash fails; draft
packs don't reach the learner catalog; guide-check parser reads each page fixture.

### ACP-03 Shared competencies
Acceptance: `shared_objectives` links objectives across packs; evidence for one counts for the other in
readiness; a link to a missing objective fails `problems()`; both paths show "also counts for".

### ACP-04 Spaced review
**As** a learner, **I want** items I got wrong or guessed to come back at growing intervals, **so that** I
keep what I learned.

Acceptance:
- Leitner boxes with intervals 1, 3, 7, 16, 35 days; a wrong answer goes to box 1; a right answer with
  low confidence stays in its box.
- Each review records confidence (guessed, unsure, sure) and result; "recognised" (question right) is
  tracked apart from "did it" (exercise passed).
- Questions answered in reviews don't raise practice exam readiness by repetition: an item seen more
  than 3 times in 30 days stops counting toward Knowledge.
- Deterministic: same history and date give the same due list. No network, no AI.
Tests: interval table; box moves; due list on fixed clocks; repeat-exposure cap; evidence round-trip.

### ACP-05 Study planner
**As** a learner with an exam date, **I want** a plan for my hours that skips what I've shown, **so that**
I spend time where it matters.

Acceptance:
- Inputs: pack, target date or template (7, 14, 30, 60, 90 days, self-paced), hours per week, evidence,
  diagnostic results.
- Output: a week-by-week list of activities, weighted by domain weight × weakness, prerequisites first,
  objectives already shown skipped (never a platform requirement).
- Recalculates on new evidence; says when the target can't be met with the hours given and what to drop.
- Same inputs give the same plan.
Tests: golden plans for fixtures; skip logic; infeasible date; recalculation after a pass.

### ACP-06 Dataset generator
Acceptance:
- Industries: manufacturing, retail, healthcare, financial services, insurance, hospitality, logistics,
  professional services, government, education.
- Scales S, M, L and custom row counts; seeded and reproducible with a fingerprint.
- Planted problems listed in a manifest: missing values, duplicates, invalid keys, late-arriving rows,
  SCD changes, schema drift, orphans, time zones, currencies, conflicting source systems, synthetic
  sensitive fields (clearly fake).
- Pure DuckDB or Polars; writes only inside the lab workspace; L finishes within limits on a 16 GB PC.
Tests: determinism per seed; manifest matches the data; row counts per scale; no real-looking personal data.

### ACP-08 Execution label
Acceptance: every exercise shows one of native, compatible, simulation, external app, cloud validation,
knowledge; derived from adapter and class; registry rejects an inconsistent pair.

### ACP-20 Package installer
Acceptance: the install rules in [package format](package-format.md); Security read before merge.

### ACP-21 Learner profiles
Acceptance: several named learners per install; switching never mixes evidence; export and import as one
file with a hash; restore refuses a damaged file; nothing leaves the PC.

### ACP-30 Power BI Desktop bridge
Acceptance (design first): documented external tools interface only; read-only DAX queries for grading;
refuses when Power BI Desktop isn't running or the file isn't the lab's; never touches other open files.

### ACP-40 Challenge Arena
Acceptance: challenges reuse adapters and validators; types from the master prompt; difficulty 1 to 5;
timed and untimed; Boss Battles chain at least three skills with a scenario brief; evidence marks
"independent problem-solving".

### ACP-42 Portfolio export
Acceptance: exports the learner's own work and evidence summary; never answer keys, grading files,
credentials or other learners' data.
