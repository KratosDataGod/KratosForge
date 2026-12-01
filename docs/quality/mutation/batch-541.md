# Mutation testing, batch 541

A re-score of `parity.py`, the platform parity matrix: each area's five levels kept apart, the rules a cell enforces, the check that a familiar look needs a built-in skin, each area's plan, and the exact text of the tables on the docs page. It was last scored in batch 43 at **95.1%** (kinds all), with 3 equivalent mutants. Since batch 43's `main` c454d6d6b, seven commits changed it: 266bade15 (product data check), 4029fe7a2 (the three-platform parity program, which added `Plan`, `PLANS` and `plan_table`), 0384f9659, 92fcbfe29, ba0caf11a, ffb8ee54a and 25dd44489 (Snowflake cells). No open fix touches it.

The run was at `main` be5ef815c (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 79 mutants, so all of them ran. The test set was batch 43's (test_parity, test_parity_edges, test_parity_mutation), plus test_parity_plan, which pins the plans added since. Four tests read `docs/` and were deselected, so the score is lower than what the whole suite pins: `test_docs_page_matches_the_code` and `test_a_sql_rows_local_claim_follows_its_function_list` (both cases) in test_parity, and `test_the_docs_plan_table_matches_the_code` and `test_every_backlog_item_a_plan_names_is_in_the_backlog` in test_parity_plan. The tests first passed once on the unmutated copy.

The new tests swap in their own areas and plans. Before the "after" run, they passed in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it. They also pass on DuckDB 2.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `parity.py` | test_parity (two docs tests deselected), test_parity_edges, test_parity_mutation, test_parity_plan (two docs tests deselected) (+ test_parity_mutation_b) | 79 of 79 (78 + 1) | 72 / 7 | **91.1%** | 71/78 → 75/78 | 1/1 → 1/1 | 76 / 3 | **96.2%** | 3 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **parity.py**:
  - A `Plan` is frozen: changing one after it is made raises.
  - The plan table's exact text: a row per area with its platform, family, priority and mode, its items joined by commas, a dot when it has none, and one newline at the end. Only the docs test read this table before.
  - → `test_parity_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `parity.py` | 339, 340, 341 | `areas[0]` → `areas[1]` (3 mutants) | Equivalent, as batch 43 said: these are reached only when a platform has more than one area, and a level is shared only when every area's cell equals the first one's, so the first and second areas give the same cell. |

**Main changed after this run (2026-11-29):** #3423 (one connection check result for Fabric, Databricks and Snowflake) changed `parity.py` after the run. The score above is for the module at the run's `main`, as named on this page, and it was not run again on the new module. The new tests pass unchanged on today's main.
