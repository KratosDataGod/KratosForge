# DP-600 backlog

Lane `academy-dp600`, ids WR-880 to WR-899 (granted 2026-12-09). Priorities: **P0** this phase,
**P1** next, **P2** after. Gates: *none* (docs, content or engine on an approved direction), *request*
(a change to an engine another lane owns), *card* (Chris approves on a card that states exactly what the
tap approves), *mockup* (Chris approves a mockup first), *Security* (Security reads before merge). One PR
per story, at most two open at a time. Only release management merges.

| WR | Story | Phase | Priority | Gate | Owner | Depends on |
| --- | --- | --- | --- | --- | --- | --- |
| WR-880 | Coverage matrix, curriculum plan, local execution, backlog (these docs) | 1 | P0 | none | DP-600 | — |
| WR-881 | `model_lab` adapter: grade TMDL, PBIP, PBIDS and PBIT definitions with `tmdl.py` and model BPA rules | 2 | P0 | request + Security | DP-600, with Academy program's OK | — |
| WR-882 | Exercise schema additions (challenge, mistakes, practice, performance, templates, level) and new question types (matching, ordering, case study) | 2 | P1 | request | Academy program | — |
| WR-883 | Questions batch 1: Domain 3 semantic models (216) | 5 | P0 | none | DP-600 | — |
| WR-884 | Questions batch 2: Domain 1 maintain (210) | 5 | P1 | none | DP-600 | — |
| WR-885 | Questions batch 3: Domain 2 prepare (366) | 5 | P1 | none | DP-600 | — |
| WR-886 | Exercises batch 1: Domain 2 SQL and Python labs (E29, E34, E35, E39–E73, E79–E81) | 3 | P0 | none | DP-600 | — |
| WR-887 | Exercises batch 2: Domain 1 and 2 simulations and Git labs | 3 | P1 | none | DP-600 | — |
| WR-888 | Exercises batch 3: semantic model definitions (24 `model_lab` exercises) | 4 | P1 | none | DP-600 | WR-881 |
| WR-889 | Power BI Desktop DAX bridge: design (ACP-30) | 4 | P0 | card + Security | DP-600, with Academy program | — |
| WR-890 | `dax_lab` adapter: read-only DAX grading through Power BI Desktop | 4 | P1 | card + Security | DP-600 | WR-889 |
| WR-891 | DAX exercises (21) with result-prediction fallback | 4 | P1 | none | DP-600 | WR-890 for execution |
| WR-892 | Capstones C1–C5: datasets, briefs, checks, portfolio output | 6 | P1 | none (content); mockup for any new screen | DP-600 | WR-881, WR-890 |
| WR-893 | Five practice exams and the readiness weighting for DP-600 | 5 | P1 | none | DP-600 | WR-883..885 |
| WR-894 | Fabric architecture sandbox (design workspaces, roles, items, lineage; export a plan) | 2–6 | P2 | card + mockup | DP-600, with Academy program (ACP-41) | — |
| WR-895 | DP-600 screens: catalog variant (board 11), DAX practice, semantic model challenges, readiness | 2 | P1 | mockup | DP-600 with UX | boards 8–12 |
| WR-896 | Learn as you work hooks on relationship, measure, RLS, deployment and notebook screens (ACP-43) | 6 | P2 | mockup | DP-600 with UX | WR-895 |
| WR-897 | 50 templates as Forge Blocks, including DAX and TMDL block kinds | 3–6 | P1 | request | Forge Blocks, content from DP-600 | Forge Blocks engine (WR-851) |
| WR-898 | AI-ready analytics engineering enrichment track (5 lessons) | 6 | P2 | none | DP-600 | WR-881 |
| WR-899 | Release validation: clean-machine run without Fabric, DP-700 regression, transparency report | 7 | P1 | none | DP-600 with Quality | all |

## Acceptance criteria

**WR-880 docs.** Every one of the 41 objectives has planned exercises, a question count, docs and an
execution category; totals meet the targets without counting DP-700 reuse; ACP-10 points here; the lane
is in `story-ids.json`.

**WR-881 model_lab.** Reads the learner's TMDL or PBIP folder with the existing reader only (no code from
the file runs); checks relationships (cardinality, direction, active), hidden columns, roles and filter
expressions, object-level permissions, calculation groups, format string expressions, partitions and
storage modes, refresh policies, descriptions and display folders, and model BPA findings; PBIDS and PBIT
metadata checks; size and depth limits like the other adapters; a pass is LOCAL VERIFIED and says it
checked the definition, not query results; self-tests with a solution and planted wrong answers.

**WR-883..885 questions.** Original stems only; every question has answer, why it is right, why each
distractor is wrong, objective, difficulty, a Microsoft Learn source and related exercises; realistic
distractors; a duplicate check across DP-600 and DP-700 passes; Learn links resolve; independent review
by a Quality reviewer before `live`.

**WR-886..888 exercises.** The 20-part standard in the [curriculum plan](curriculum.md); outcome-based
validation; solution and at least two planted wrong answers self-test in the sandbox; deterministic data;
reset and resume work; engine named on every compatible exercise.

**WR-889 DAX bridge design.** Uses only Microsoft's documented external tools interface and Desktop
Bridge; read-only DAX queries; refuses when Power BI Desktop isn't running, the bridge is turned off by
policy, or the open file isn't the lab's; never touches other open files; licence and install story for
the client library confirmed by Chris; Security reads the design before any code.

**WR-893 exams.** Five exams with non-overlapping pools, domain weights from the study guide, timed and
untimed, review flags, domain scores, remediation links; readiness weighs exercises, capstones, retention
and consistency, not only scores; wording never claims to be Microsoft's exam or score.

**WR-899 release.** A report of what works locally, what needs Power BI Desktop, what is simulated and
what needs Fabric, checked on a clean Windows machine with no Fabric sign-in; DP-700 tests unchanged and
green; Academy navigation, accessibility and offline checks pass.

## Coordination

- Academy program: engines, schemas, boards 8–12, ACP-08 execution labels, ACP-30 and ACP-41 overlap.
  ACP-10 moved to this lane on 2026-12-09.
- Forge Blocks: templates live in the one library; DP-600 supplies content and asks for DAX and TMDL kinds.
- TMDL thread: `model_lab` reuses `tmdl.py` as-is; any reader change is theirs.
- Quality reviewers: technical and instructional review of each content batch.
- UX: copy and screens. Security: `model_lab`, the DAX bridge and anything reading learner files.
