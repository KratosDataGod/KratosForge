# Mutation testing, batch 761

A re-score of `localdata/tsql_format.py`, which runs T-SQL's `FORMAT` on the local engine: .NET date formats, the standard and custom number formats, the `en-US`, `en-GB` and `de-DE` cultures, and `PARSE` and `TRY_PARSE`. Anything it can't answer as .NET does is refused by name. Batch 31 scored its point mutants at **94.0%**, batch 36 its boundary mutants at **100%**, and batch 552 the module at **94.0%** (kinds all, 150 of 571, with 9 equivalent). Batch 552's page noted that #3498 (WR-325: widen integers before multiplying in three translators) changed the module after its run: a percent format now multiplies by 100 as HUGEINT, so an INT's percent is multiplied wide, as .NET does. This batch is the first run on the module since that change. The change added two lines, so the lines below line 528 moved by 2; the mutant count is still 571. No open fix on `main` touches it.

The run was at `main` 6b421d441 (2026-12-06), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 571 mutants, so a sample of 150 was run (144 point, 6 boundary), the same sample as batch 552's. The test set was batch 552's after set (test_tsql_loud_gaps, test_local_tsql, test_local_tsql_more_edges, test_sql_editor, test_tsql_format_mutation, test_boundary_mutation, test_tsql_formatting and test_localdata_tsql_format_mutation_b) and test_int_multiply_widening, which came with #3498. Three tests in test_tsql_loud_gaps read `docs/local-data.md`, so they were left out with `--deselect`, as in batches 31 and 552: `test_the_refused_list_in_the_docs_names_every_refused_function`, `test_the_docs_refused_list_names_exactly_the_refusals_checked_here` and `test_every_function_refused_whole_is_in_the_docs_refused_list`. No other test in the set reads `docs/`, `examples/` or `app/`. The set first passed once on the unmutated copy.

The slowest mutant (line 228, in the date format's reader) failed after 172 seconds, as batch 552 saw for the mutants that loop for ever and grow a list until memory runs out. It counts as killed, which is right: the query never ends.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `localdata/tsql_format.py` | test_tsql_loud_gaps (3 deselected), test_local_tsql, test_local_tsql_more_edges, test_sql_editor, test_tsql_format_mutation, test_boundary_mutation, test_tsql_formatting, test_localdata_tsql_format_mutation_b, test_int_multiply_widening | 150 of 571 (144 + 6) | 141 / 9 | **94.0%** | 136/144 → 136/144 | 5/6 → 5/6 | 141 / 9 | **94.0%** | 9 equivalent |

No bugs were found. No new tests were needed: the nine survivors are the nine that batch 552 found equivalent. #3498's new HUGEINT cast is a constant the tool doesn't mutate.

### What the survivors were, and the tests that now kill them

- **localdata/tsql_format.py**: no new tests needed.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `localdata/tsql_format.py` | 73 | `culture` marked required in `TsqlFormat` | Equivalent, as batches 31 and 552 said: `build` makes the node directly, so sqlglot never checks its arguments. |
| `localdata/tsql_format.py` | 606 | `culture` marked required in `TsqlParse` | Equivalent, as batch 552 said (its line 604): the PARSE parser makes the node directly. |
| `localdata/tsql_format.py` | 286 | the empty-format return dropped | Equivalent, as batches 31 and 552 said: unreachable, since an empty format is refused first and every format character adds a part. |
| `localdata/tsql_format.py` | 362, 369, 371, 597, 681 (5) | `safe=False` to `True` on `\|\|`, and `copy=False` to `True` on a bracket | Equivalent, as batches 31 and 552 said (552's lines 595 and 679 are 597 and 681 now; its page named line 405 where this run's mutant is on line 371, the same `copy=False` kind): DuckDB writes `\|\|` the same either way and a NULL is answered before; the copy only changes which object is used, not the SQL. |
| `localdata/tsql_format.py` | 431 | `end < 0` to `end <= 0` (boundary) | Equivalent, as batch 552 said: `find` starts at `i + 1`, so it gives -1 or at least 1, never 0. |
