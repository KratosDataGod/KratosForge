# Mutation testing, batch 546

A re-score of `snowflake_coverage.py`, which gives each listed Snowflake function, operator and statement a status on this PC (runs, differs, refused, fails or not checked) and writes `docs/snowflake-functions.md` from it. It was last scored in batch 67 at **100%** (kinds all, 85 mutants). Since batch 67's `main` (9911af348, 2026-11-16), four commits changed it: #2944 (product data evening check), #3015 (value checks for 5 more functions, WR-307), #3266 (functions marked Differs fixed, refused by name or kept with a reason) and #3366 (mixed arrays, `CURRENT_TIME(p)` and three by-name refusals). It now has 92 mutants.

The run was at `main` be5ef815c (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 92 mutants, so all of them ran. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 67's, test_snowflake_coverage_edges and test_snowflake_coverage_mutation, plus test_snowflake_coverage. Batch 67 left that file out because it compares the committed page. Here, as in batch 241, only its three tests that read `docs/` were deselected: `test_what_the_docs_say_runs_still_runs`, `test_the_docs_page_is_up_to_date` and `test_the_docs_link_the_list`.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. Kills were checked by hand: each fails the test written for it. Nothing in them reads `docs/`.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `snowflake_coverage.py` | test_snowflake_coverage_edges, test_snowflake_coverage_mutation, test_snowflake_coverage (3 deselected) (+ test_snowflake_coverage_mutation_b) | 92 of 92 (91 + 1) | 87 / 5 | **94.6%** | 86/91 → 91/91 | 1/1 → 1/1 | 92 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **snowflake_coverage.py**:
  - A sample DuckDB stops with a refusal by name (SFN-071, SFN-072) is refused, not failed. Its note is the error's first line after the first "Error: ", so a later "Error: " in the reason stays.
  - Only a function that is "not checked" and has no note gets the reason it has no value check. One that runs, or one with its own note, keeps its note.
  - → `test_snowflake_coverage_mutation_b.py`.

### Left

None.
