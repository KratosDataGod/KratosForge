# Quality: test strategy, content governance and definition of done

## Test strategy

| Layer | What is tested | How | Where |
| --- | --- | --- | --- |
| Registry and packs | Schemas, objective words and hashes, links between objectives, exercises, questions, gaps | `problems()` must be empty | `tests/test_academy_registry.py`, `test_academy_exam.py` |
| Exercises | Reference solution passes; every planted wrong answer fails with a message that names the problem; hidden checks catch hard-coding | Self-test per exercise, offline | existing exercise self-tests |
| Sandbox | Escape attempts: traversal, symlinks, sockets, tokens in the environment, time and memory limits, grading folder reads | Tests under `-I`, Windows CI | `test_academy_sandbox.py`, `test_academy_appcontainer.py` |
| Engines (planner, review, datagen) | Determinism, golden outputs, edge dates, infeasible inputs | Unit tests with fixed clocks and seeds; mutation testing for scoring rules | new test files per module |
| Packages | Zip-slip, symlink, oversize, hash mismatch, signature, compatibility | Fixture packages | new |
| Offline | Every live activity runs with no network and no Fabric credentials | The offline audit harness, run before each publish batch | `/mnt/project-files/academy/offline-audit-harness` |
| UI | Keyboard, axe, light and dark, reduced motion, restart restores state | Browser tests; Narrator checklist rows | `app/tests/browser/academy*.cjs` |
| Engines | Tests pass on DuckDB 1.5.6 and 2.0, Python 3.12 and 3.13 | CI lanes | CI |
| No cloud use | Academy code paths never call Fabric APIs unless cloud validation is chosen | A test that fails if academy modules import Fabric clients outside the opt-in path | new |

## Content governance

Every published item carries a review record (`review_notes` today, `reviewers` in packages). Before an
item is `live`:

| Check | Who | Evidence |
| --- | --- | --- |
| Technical accuracy against current Microsoft documentation | An independent reviewer | Doc links in the item |
| Current certification alignment | Registry objective ids and study guide version | `problems()` |
| Instructional quality: clear goal, scenario, hints that teach | Reviewer | Review notes |
| Practical relevance | Reviewer | Scenario is a business problem |
| Local execution compatibility and label | Self-test + offline audit | CI |
| Accessibility | UX / axe for any new UI text or diagram alt text | CI |
| Security | Security QC where code runs or files move | Verdict on the PR |
| Licensing | Original work or compatible licence; sources listed | Manifest |
| Assessment validity | Multiple valid solutions accepted; wrong answers rejected; explanations for every option | Self-test fixtures |
| Clarity and completeness | Reviewer | Review notes |

**Original questions only.** Writers work from documentation, never from recalled exam items, dumps or
paid practice tests. A question that resembles a known exam item is rewritten or dropped.

**Staleness.** When the weekly study guide check finds a change, affected objectives turn `review` and
their content shows "written for the <date> study guide" until reviewed. Content older than 12 months
since its last review is flagged in the next weekly review. Retired certifications stay readable with a
retired banner and earn no new readiness.

## Definition of done

This applies to a whole certification path.

A path leaves Preview only when every line is true and evidenced on a PR:

1. Every current objective is mapped; gaps are resolved or recorded with a reason.
2. All published modules and questions are reviewed and original.
3. Every locally executable lab passes its self-test offline.
4. Simulated, external and cloud-only activities are labelled.
5. Practical exercises give actionable feedback for each planted wrong answer.
6. Progress persists across restarts and survives an app update.
7. Accessibility checks pass.
8. Capstones are complete with acceptance tests.
9. No Academy path consumes cloud resources unless the learner chose cloud validation.
10. Docs updated; automated regression tests pass; the rest of KratosForge still passes CI.

## Success metrics

Measured on the learner's PC and shown only to them (no telemetry unless they opt in):

| Metric | Definition |
| --- | --- |
| Objective coverage | Objectives with live practical activities ÷ objectives |
| Lab reliability | Self-test pass rate across live labs, per release |
| Time to first successful lab | From first Academy open to first pass |
| Time to independent problem-solving | From first pass to first challenge passed without hints |
| Demonstrated competency | Objectives "shown" (knowledge and practical evidence) |
| Retention | Share of review items answered correctly with "sure" at the 16-day interval or later |
| Content freshness | Share of live items reviewed within 12 months and on the current study guide |
| Offline coverage | Share of live activities that pass offline |
| Self-reported outcome | Optional "I passed / didn't pass" with a date; never required |

No metric counts minutes spent, pages read or videos watched.
