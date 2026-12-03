# Current-state assessment

Audited on main at `124648e` (2026-12-03), with the earlier [capability audit](../capability-audit.md)
(2026-11-03), the offline audit of 2026-11-26 (all exercises passed with the network blocked) and the project's own threads as
inputs. Each finding names where it lives so the next person can check it.

## Summary

Academy is further along than most of the master prompt assumes, and narrower. It has a real engine
for one certification: a verified objective registry, 102 DP-700 exercises across eight execution
adapters, a sandbox with grading material kept out of reach, a 534-question original bank with
partial credit, six-measure readiness and an export. What it lacks is breadth (one Microsoft
certification), publication (99 of the 102 exercises are still drafts), a learner-facing plan
(no schedule, no spaced review), and the parts the master prompt adds that never existed (multi-industry
datasets, a training package format that installs without a release, a Challenge Arena, a
Fabric playground, multiple learner profiles, optional sync).

The single most valuable step is not new code: it is getting the drafted DP-700 exercises reviewed and
published, which the Academy follow-ups thread owns and Chris has already approved in principle.

## What exists

### Engine (sidecar/fabric_desktop/academy/)

| Area | Where | State |
| --- | --- | --- |
| Certification registry | `registry.py`, `packs/<id>/certification.json` | Objective hierarchy word for word, weight ranges, competency, `fabric_required`, best local class, exercises, docs links, gap records, snapshot hash. CI fails on a missing or reworded objective. Two packs: `dp-700` (49 objectives, study guide 2026-10-30, still current on 2026-12-03) and `dbx-de-associate` (draft). |
| Exercise format | `exercises.py`, schema `kratosforge/academy-exercise@1` | Scenario, requirements, expected output, `verifies` and `does_not_verify`, hints, explanation, troubleshooting, remediation, reset, review notes, mode (guided, challenge, troubleshoot), minutes. |
| Execution adapters | `lab.py`, `pylab.py`, `pyspark_lab.py`, `pyspark_delta.py`, `pyspark_stream.py`, `pipelab.py`, `configlab.py`, `gitlab.py`, `sqlprojlab.py`, `dbsql_lab.py`, `quizlab.py`, `notebookutils_lab.py` | DuckDB SQL, Python, the local PySpark API, Delta (delta-rs), streaming `availableNow`, pipelines with mocks, settings models, Git, database projects, Databricks SQL, knowledge quizzes. |
| Sandbox | `sandbox.py`, `appcontainer.py`, `acl.py`, `workspace.py`, `learner_pkg.py` | Scrubbed environment, workspace-only writes, network refused, time and memory limits, Windows AppContainer, grading material never in the workspace. Security-reviewed; fixes merged. One open flake: an AppContainer re-grant run exits non-zero about 1 time in 42 in CI (under investigation). |
| Validators | `validators.py` | result, schema, data quality, Delta table, notebook ran, pipeline outcome, config, artifact, faster-than, unchanged, idempotent, and more. Each passes the reference and fails planted wrong answers. |
| Exam engine | `exam.py` | Single, multiple, ordering, matching, hot area, yes/no, code completion; case studies; timed and untimed; pause and resume; flags; review; partial credit (k of n per part); evidence rows. |
| Readiness | `readiness.py` | Six measures by objective: knowledge, guided, independent, troubleshooting, platform verified, retention (a pass repeated 7+ days later). Never shown as a score or pass probability. |
| Change detection | `guide_check.py`, weekly workflow | Compares the live study guide with the registry hash and opens a draft PR with a crosswalk. |

### Content (packs/dp-700/)

| Item | Count | Note |
| --- | --- | --- |
| Objectives | 49 | All mapped; 36 marked `fabric_required` with gap records |
| Exercises | 102 (E01 to E104, some ids unused) | 44 local verified, 46 simulated, 12 knowledge only. 30 guided, 56 challenge, 16 troubleshoot. **3 live, 99 draft.** |
| Objectives with only 1 exercise | 1 (3.2.5 eventstream errors) | All others have 2 to 9 |
| Questions | 534 original | 432 single, 80 multiple, 14 ordering, 8 multi-part; 10 to 14 per objective |
| Case studies | 8 | |
| Capstones | 3 (C1 to C3) | Multi-stage projects; no portfolio export yet |

### Learner experience (app/ui/academy.js, academy-assessments.js)

Six tabs: Home, Path, Practice, Assessments, Readiness, Portfolio, plus an exercise workspace. Preview.
Approved mockup v7 (2026-11-03). Readiness export writes Markdown to Downloads.

### Reusable systems outside Academy

| System | Where | Use for Academy |
| --- | --- | --- |
| Learn | `learn/` | 36 modules and 12 labs, DuckDB lab runner, checks, hints. Academy already sits on it. |
| Datasets | `learn/datasets.py` | One deterministic, seeded `shop` dataset (S 1k, M 100k, L 2M orders) with six planted defects and a fingerprint. Only one industry. |
| Progression | `progress.py`, `ranks.py`, `mastery/` | Evidence ledger, 13 ranks, 14 professional classes with skill trees (#2955), class achievements. The only progression system; Academy must feed it, not compete with it. |
| Semantic models | `tmdl.py`, `model_bpa*.py`, `model_directlake*.py`, `semantic_parity*.py`, vendored OSSIE DAX-to-SQL | TMDL read and write, best-practice rules, Direct Lake fallback checks, a DAX-to-SQL translator for a subset of DAX. **No DAX engine.** |
| Reports | `appstudio/pbir.py` | PBIR report definitions (App Studio). |
| Fabric runs | `prove_service.py` | The existing confirm-and-risk path for any run that touches Fabric. |
| Enterprise services | control plane, ESI, FEA | Central workspace and lakehouse for optional sync later. |

## Findings

| # | Finding | Severity | Owner today |
| --- | --- | --- | --- |
| F1 | 99 of 102 DP-700 exercises are drafts, so learners see 3. Practice, readiness and most class achievements stay thin until they are published. | High | Academy follow-ups (publish batches) |
| F2 | Only one Microsoft certification. DP-600, PL-300 and DP-900 have no registry; Applied Skills are not tracked at all. | High | This program |
| F3 | No study plan: no target date, available hours, schedule or recalculation. Home suggests one next exercise. | High | This program |
| F4 | No spaced review. Retention is measured (repeat after 7 days) but nothing schedules the repeat, and there are no flashcards or confidence ratings. | High | This program |
| F5 | One dataset, one industry. The master prompt's multi-industry, multi-scale generator with SCD, late data, time zones, currencies and inconsistent sources does not exist. | Medium | This program |
| F6 | Content ships inside the app. There is no installable, versioned, integrity-checked training package, so a new path needs a full release. | Medium | This program (needs Security) |
| F7 | No local DAX or Power Query (M) engine. PL-300 and DP-600 hands-on work needs Power BI Desktop as an external application, or a clearly labelled simulation. | High for PL-300 | This program (design) |
| F8 | One learner per Windows account. No learner profiles, no import and export of progress, no optional sync. | Medium | This program |
| F9 | Troubleshoot exercises exist (16) but there is no Challenge Arena, difficulty ladder, timed mode or Boss Battle. | Medium | This program |
| F10 | No Fabric playground: the architecture-level workflows (capacity, workspace roles, deployment pipelines, cross-workspace dependencies) are taught only through settings models per exercise. | Medium | This program (design first) |
| F11 | Fabric-verified exercises (ACD-014) and the local KQL emulator (ACD-016) are still waiting on Chris's decision. 36 objectives can only reach "practised" without them. | Known | Chris |
| F12 | Capstones have no portfolio export, and the Portfolio tab lists passes only. | Low | This program, after F1 |
| F13 | Learn-while-you-work is absent: editor features don't link to the objectives and exercises they relate to. | Low | This program (later) |

## What not to build

- A second registry, exam engine, sandbox, readiness model or progression system.
- A Fabric look-alike UI made for visual similarity.
- AI-required features. Hints, plans, remediation and feedback are deterministic.
- A local "DAX engine" claimed equivalent to Analysis Services. Where DAX must run, use Power BI
  Desktop through its documented external tools interface, or label the activity a simulation.
