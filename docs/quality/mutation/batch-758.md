# Mutation testing, batch 758

A re-score of `academy_service.py`, the Academy's engine service: certification packs, exercises, the learner's workspaces, hints and explanations, recording a pass in Profile without ever changing the result, and now the Readiness estimate and its exported report. It was last scored in batch 409 at **93.9%** (kinds all, 33 of 33, with 2 equivalent), its first score. Since batch 409's `main` (ea988e99, 2026-11-23), two commits changed it: #3404 (the Readiness dashboard, ACD-015, with `academy_readiness` and `academy_readiness_export`, which writes a new Markdown file in Downloads) and #3614 (WR-751: DP-600, PL-300 and DP-900 as planned packs, hidden from learners). The module grew from 33 to 43 mutants. No open fix on `main` touches it.

The run was at `main` 6b421d441 (2026-12-06), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 43 mutants, all point mutants, so all were run. The test set was batch 409's (test_academy_lab, test_academy_configlab, test_academy_quizlab, test_academy_sqlprojlab, test_academy_lab_python, test_academy_gitlab, test_academy_appcontainer and test_academy_service_mutation_b) and the two files that came with the new code and call the service: test_academy_readiness (#3404) and test_academy_planned_packs (#3614). Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. test_academy_appcontainer skips itself off Windows. The "after" run reran the 7 survivors with `--only`, with the new file added.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. They fix the report's date by giving the module its own `dt`, so they don't depend on today's date.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `academy_service.py` | test_academy_lab, test_academy_configlab, test_academy_quizlab, test_academy_sqlprojlab, test_academy_lab_python, test_academy_gitlab, test_academy_appcontainer, test_academy_service_mutation_b, test_academy_readiness, test_academy_planned_packs (+ test_academy_service_mutation_c) | 43 of 43 (43 + 0) | 36 / 7 | **83.7%** | 36/43 → 41/43 | none | 41 / 2 | **95.3%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

All five new survivors are in the readiness report's export (#3404).

- **academy_service.py**:
  - The report's first file name has no number; the 999th name, `(999)`, is the last one tried. With all 999 taken, the export is refused by name ("Couldn't find a free file name in Downloads for the report.") and no file is replaced.
  - The report is titled with the certification's title, not the pack's id.
  - Downloads is made when it isn't there, with its parent folder, and an existing Downloads is used as it is.
  - → `test_academy_service_mutation_c.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `academy_service.py` | 91 | `answers_changed` default `False` to `True` | Equivalent, as batch 409 said (its line 89): `lab.validate` always returns `answers_changed`, so the default is never used. |
| `academy_service.py` | 98 | hint `level` default 1 to 0 | Equivalent, as batch 409 said (its line 96): `lab.hint` raises the level to at least 1. |
