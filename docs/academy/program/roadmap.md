# Release roadmap and coordination

Dates are not promised; each phase ends when its definition of done is met. Academy stays in Preview
until DP-700 meets the [definition of done](quality.md#definition-of-done).

## Phases

| Phase | Goal | Contents | Exit |
| --- | --- | --- | --- |
| 1 Foundation (now) | DP-700 usable end to end | Publish DP-700 drafts (Academy follow-ups); #3612; registry catalog fields and planned registries (ACP-02); shared competencies (ACP-03); execution labels (ACP-08); program docs (ACP-01) | DP-700 live exercises on every objective; registries for four certifications |
| 2 Core coverage | A learner can plan and prepare | Study planner (ACP-05); spaced review (ACP-04); plan, review and catalog screens (ACP-07); DP-600 content (ACP-10); dataset generator (ACP-06); capstone export (ACP-42) | DP-600 path in Preview; plans and reviews working offline |
| 3 Advanced learning | Practice like the job | Challenge Arena and Boss Battles (ACP-40); Power BI Desktop bridge (ACP-30); PL-300 (ACP-31); DP-900 (ACP-11); learner profiles (ACP-21) | PL-300 in Preview with external-app labs |
| 4 Ecosystem | Grow beyond one team | Packages (ACP-20); playground (ACP-41); learn while you work (ACP-43); APL-3008 after the KQL decision; optional sync (ACP-50); community packages (ACP-51) | Packages install without a release |

## Coordination

| Who | Owns | How this lane works with it |
| --- | --- | --- |
| Academy follow-ups thread | DP-700 exercises and publishing, boards 5 to 7, readiness fixes (#3612), E101+ | This lane never edits `packs/dp-700/` exercises, grading or questions; planner and review read its evidence rows |
| Orchestrator | WR ids | This lane: WR-750 to WR-769 |
| Mastery thread | Classes, skill trees, achievements | Academy evidence feeds existing hooks; new achievements go through Mastery |
| UX | Mockups and UI copy | Boards 8 to 11 go to UX before Chris |
| Second, Parallel, Fourth, Fifth quality | PR reviews | Every PR |
| Security QC | Sandbox, packages, file I/O, imports, exports, Power BI bridge | Before merge where listed |
| Release management | Merges | Only RM merges |
| Local engine, SQL translator | Engine behaviour and parity evidence | Capability matrix cites their evidence |
| TMDL, BPA threads | Semantic model tools | DP-600 labs reuse them |
| Codebase audit | Flaky tests (AppContainer re-grant) | No changes from this lane |
| Codex | Public website | No website changes from this lane |

## Decisions needed from Chris

| Decision | Recommendation | Why |
| --- | --- | --- |
| Publish DP-700 drafts (card in Academy follow-ups) | Reviewed batches | Biggest learner impact for the least new code |
| Build the Phase 2 engines (planner, spaced review, dataset generator) | Approve | Engine only; screens still need mockups |
| Fabric-verified checks and local KQL (open since 11-20) | Decide | 36 objectives and APL-3008 depend on them |
| Power BI Desktop bridge design | Approve the design step | PL-300 depends on it |
