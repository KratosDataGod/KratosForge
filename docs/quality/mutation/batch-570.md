# Mutation testing, batch 570

A re-score of `model_directlake_service.py`, the service half of the Direct Lake check: a Delta table's numbers from its log and Parquet footers, relationship keys, and the check itself. Since #3343 it also reads each table's recent Delta history for the fallback forecast, shares a budget of commit files between the model's tables, and hands the prediction for every SKU to the card. It was last scored in batch 80 at **98.1%** (kinds all, 104 of 104, with 2 equivalent). Since batch 80's `main` (1b1e47552, 2026-11-17), two commits changed it: 266bade15 (#2944, the product data check) and c1b0a646f (#3343, Direct Lake fallback risk: one verdict for the model, a growth forecast and a SKU what-if). The module grew from 104 to 168 mutants. No open fix touches it.

The run was at `main` 42631cfc5 (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 168 mutants, so a sample of 150 was run (145 point, 5 boundary). The test set was batch 80's (test_model_directlake, test_model_directlake_service_edges and test_model_directlake_service_mutation), plus test_model_directlake_predict, which came with #3343 and tests the history and the prediction. They first passed once on the unmutated copy. Two tests in test_model_directlake_predict read files outside `sidecar/`, so they were left out with `--deselect`: `test_the_docs_limits_table_says_what_the_guardrail_table_says` reads `docs/direct-lake-check.md`, and `test_the_cards_browser_fixture_is_the_engines_output` reads `app/tests/browser/directlake-risk.json`. No other test in the set reads `docs/`, `examples/` or `app/`.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. They write small local Delta tables and edit a commit file with `write_bytes`, so the bytes are the same on every OS. The "after" run gave the 10 non-equivalent survivors with the new file first; each one fails on it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `model_directlake_service.py` | batch 80's set, test_model_directlake_predict (2 deselected) (+ test_model_directlake_service_mutation_b) | 150 of 168 (145 + 5) | 136 / 14 | **90.7%** | 133/145 → 142/145 | 3/5 → 4/5 | 146 / 4 | **97.3%** | 4 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **model_directlake_service.py**:
  - A commit file may hold up to 16 MB, and one of exactly the limit is still read.
  - A commit is placed by its commit time, not by its files' times.
  - A commit with no time at all (none of its own, and its files' times 0), or with no time and no files, ends the history there.
  - The history budget is split between the tables read: with a budget of 100 and two tables, each reads 50 commits.
  - The check hands the prediction the layer of the app's own model (`Gold` for `SM_Gold`), and no sign-in problem when it is signed in.
  - → `test_model_directlake_service_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `model_directlake_service.py` | 75, 78 | `return []` to `return None` for a commit file that is gone or too big | Equivalent: the one caller ends the history on any empty answer (`if not actions`), and `None` is empty too. |
| `model_directlake_service.py` | 109 | `get_add_actions(flatten=True)` to `False` in the history | Equivalent: in deltalake 1.6.6 the path and record count are top-level columns either way (as batch 80 said of the same call in `table_stats`). |
| `model_directlake_service.py` | 60 | `len(sample) < len(paths)` to `<=` (boundary) | Equivalent: when every file is read, the count scaled by the same number of files is the count itself (as batch 80 said). |

**Main changed after this run (2026-12-03):** #3495 changed `model_directlake_service.py` after the run. The score above is for the module at the run's `main`, as named on this page, and it was not run again on the new module. The new tests pass unchanged on today's main.
