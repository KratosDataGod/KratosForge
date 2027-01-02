# Training package format

A training package is a versioned folder (or a `.kfpack` zip of that folder) that holds everything one
certification path needs, separate from application code. Today's `packs/<id>/` folders are already
almost this; the format adds a manifest, integrity, compatibility and licensing so a pack can be
installed without a new KratosForge release. Status: **specification**. Building the installer needs
Chris's approval and a Security read.

## Layout

```
dp-600/
  package.json            manifest (below)
  certification.json      registry entry, kratosforge/academy-certification@1
  modules/<M-id>/         module.json, lesson.md, diagrams (SVG), no HTML
  exercises/<E-id>/       exercise.json, lesson.md, starter files
  grading/<E-id>/         reference solution, wrong answers, hidden checks (never copied to a workspace)
  questions/<objective>.json
  cases.json
  exams.json              fixed practice exam forms (optional), kratosforge/academy-exams@1
  flashcards/<objective>.json
  datasets/               dataset recipes (generator name, industry, scale, seed), not data
  arena/<C-id>/           challenge.json (+ grading/)
  capstones/<C-id>/       project.json, stages, acceptance tests
  templates/<T-id>/       template.json (kratosforge/academy-template@1: id, title, objectives, files,
                          sources, label "Native local: ...") and the text files it lists; nothing runs
  achievements.json       links to mastery achievement ids only; no new progression
  locales/<lang>/         translated text keyed by id
  LICENSE, NOTICE
```

## Manifest (`kratosforge/academy-package@1`)

| Field | Example | Rule |
| --- | --- | --- |
| `id` | `dp-600` | Pack id rule as today |
| `version` | `2026.12.1` | Calendar version; a newer version never rewrites earned evidence |
| `content_version` | `2026-10-19` | Study guide version it follows |
| `requires` | `{"kratosforge": ">=0.9", "adapters": ["duckdb_lab","config_model"]}` | Install refused when an adapter is missing |
| `status` | `draft`, `live`, `retired` | Draft packs are hidden from learners |
| `licence` | `CC-BY-4.0` or `proprietary` | Required; shown on install |
| `authors`, `reviewers` | names or handles | At least one reviewer for `live` |
| `sources` | URLs | Documentation the content was written from |
| `files` | path → SHA-256 | Every file listed; an unlisted or changed file fails install |
| `signature` | detached signature over `package.json` | Required for packages not bundled with the app |
| `locales` | `["en"]` | |

## Practice exam forms and weights (WR-894)

`exams.json` fixes which questions each practice exam uses, so every learner taking "Practice exam 1" gets
the same questions and the exams share none:

```json
{"schema": "kratosforge/academy-exams@1", "minutes": 100,
 "exams": [{"id": "p1", "title": "Practice exam 1", "domains": {"1": 13, "2": 24, "3": 13},
            "questions": ["1.1.1-q3", "..."], "case": "<cases.json id>"}]}
```

`exam.problems()` checks it:
- Every id is a live question of the pack, and no question is in two exams.
- Each exam's count by domain matches `domains`.
- Each exam's case-study questions all belong to its one `case`.

`exam.build(form=...)` takes exactly a form's questions. The seed still sets their order and the order of the options. A retake's history doesn't change which questions come, and the session says so.

A pack may declare `knowledge_weights` in `pack.json`: one weight per domain, each within the study guide's
range, such as `{"1": 27.5, "2": 47.5, "3": 27.5}`. With those, readiness adds an overall knowledge estimate
weighted by them, still labeled as KratosForge's estimate. Packs without weights show none.

## Install rules

1. Read the zip without extracting: reject absolute paths, `..`, symlinks, device names, alternate data
   streams, names over the long-path limit, more than 5,000 files or 200 MB unpacked.
2. Check the signature, then every file hash, then `problems()` for each schema.
3. Extract into a new folder under the KratosForge data folder on `C:`, never in OneDrive, then swap it in
   atomically. The previous version stays until the new one validates.
4. Nothing in the package runs on install. Starter and grading code runs only in the sandbox when a
   learner starts that lab, under the same limits as built-in content.
5. Results keep their version. Uninstalling a package keeps the learner's evidence rows.

## Tests the format requires

Schema and `problems()` tests on good and broken fixtures; zip-slip, symlink, oversized and hash-mismatch
fixtures; every exercise's reference passes and planted wrong answers fail; every question has an
objective, explanation, wrong-answer explanations, a reference link and a review status.
