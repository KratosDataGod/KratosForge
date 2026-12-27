# Mutation testing, batch 557

A re-score of `delta_dml.py`, which reads a MERGE, UPDATE or DELETE and runs it on one Delta table in one commit: the statement's parts, the refusals for what Delta can't run, the check that each table row matches at most one source row, values that would change in the table's types, and schema evolution. It was last scored in batch 4 at **98.7%** (point mutants, 150 of 222, 2 equivalent, both batch 2's), after batch 2's **98.7%**. Batch 161 found no boundary comparison in it, and there still is none. Since batch 4's `main` (f073d852c, 2026-11-12), four commits changed it: 266bade15 (product data check), 3e38d3298 (local T-SQL MERGE edge cases, WR-244), 8170e36b1 (a column named without `t.` or `s.` placed as a Warehouse does, WR-253 and WR-257) and c5d7c1a63 (time travel survives Delta log cleanup). It now has 272 mutants. No open fix touches it.

The run was at `main` 42631cfc5 (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 272 mutants, all point mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 2's: test_delta_dml_edges, test_local_delta_dml, test_merge_conversions, test_spark_merge and test_delta_dml_mutation, plus test_delta_dml_cov6, which is on `main` today. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. The three local T-SQL MERGE files that came with the two WR commits (test_tsql_merge_edges, test_tsql_merge_late_columns, test_tsql_merge_placement) take about 22 seconds a run, so they were run only on the 6 survivors (in brackets in the table). They killed 1. New tests were written for 2 of the other 5; 3 are equivalent.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" figure is from a run of the 6 survivors with every file above and the new one.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `delta_dml.py` | the 5 files of batch 2, test_delta_dml_cov6 (+ test_tsql_merge_edges, test_tsql_merge_late_columns, test_tsql_merge_placement, test_delta_dml_mutation_b) | 150 of 272 (150 + 0) | 144 / 6 | **96.0%** | 144/150 → 147/150 | none | 147 / 3 | **98.0%** | 3 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **delta_dml.py**:
  - A parsed MERGE, UPDATE or DELETE doesn't evolve the schema and doesn't read as T-SQL until its caller says so. `INSERT *` keeps the table's columns unless the schema evolves, and adds the source's new column when it does. (The schema evolution default was also killed by the T-SQL MERGE files.)
  - Whether a change needs the one-match check is `True` or `False`, not just falsy, for an UPDATE, an insert-only MERGE and a MERGE whose only clause is an unconditional DELETE.
  - → `test_delta_dml_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `delta_dml.py` | 440 | back-cast `safe=False` to `safe=True` | Equivalent, as batch 2 said: the values already came through the safe cast to the table's type, so the cast back to their own type never refuses. |
| `delta_dml.py` | 191 | `zip(columns, values, strict=True)` to `strict=False` | Equivalent, as batch 2 said of this zip (line 180 then): the check just above refuses columns and values of different lengths. |
| `delta_dml.py` | 349 | `zip(target_names, when.values, strict=True)` to `strict=False` | Equivalent: the same; the check just above refuses `INSERT VALUES` that doesn't give one value for each column. |

**Main changed after this run (2026-12-03):** #3464 changed `delta_dml.py` after the run. The score above is for the module at the run's `main`, as named on this page, and it was not run again on the new module. The new tests pass unchanged on today's main.
