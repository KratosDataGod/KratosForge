# Mutation testing, batch 552

A re-score of `localdata/tsql_format.py`, which runs T-SQL's `FORMAT` on the local engine: .NET date formats, the standard and custom number formats, the `en-US`, `en-GB` and `de-DE` cultures, and, since #2952, `PARSE` and `TRY_PARSE`. Anything it can't answer as .NET does is refused by name. It was last scored in batch 31 at **94.0%** (point mutants only, 150 of 206, with 9 equivalent), and its boundary mutants in batch 36 at **100%** (12 of 12). Since batch 31's `main` (46d790e27, 2026-11-15), two commits changed it: 266bade15 (#2944, the product data check, which carried the module) and 3509f25a5 (#2952, WR-229: FORMAT with a culture and custom patterns, and PARSE / TRY_PARSE). The module grew from 206 to 571 mutants. No open fix touches it.

The run was at `main` 42631cfc5 (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 571 mutants, so a sample of 150 was run (144 point, 6 boundary). The test set was batch 31's (test_tsql_loud_gaps, test_local_tsql, test_local_tsql_more_edges, test_sql_editor and test_tsql_format_mutation), batch 36's test_boundary_mutation, and test_tsql_formatting, which came with #2952. They first passed once on the unmutated copy. Three tests in test_tsql_loud_gaps read `docs/local-data.md`, so they were left out with `--deselect`, as in batch 31: `test_the_refused_list_in_the_docs_names_every_refused_function`, `test_the_docs_refused_list_names_exactly_the_refusals_checked_here` and `test_every_function_refused_whole_is_in_the_docs_refused_list`. No other test in the set reads `docs/`, `examples/` or `app/`.

Two mutants loop for ever (`end += 1` and `i += 1` to `+= 0` in the date format's reader). Their runs failed after 156 and 291 seconds, growing a list until memory ran out. They count as killed, which is right: the query never ends.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" run gave the 12 non-equivalent survivors with the new file first; each one fails on it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `localdata/tsql_format.py` | test_tsql_loud_gaps (3 deselected), test_local_tsql, test_local_tsql_more_edges, test_sql_editor, test_tsql_format_mutation, test_boundary_mutation, test_tsql_formatting (+ test_localdata_tsql_format_mutation_b) | 150 of 571 (144 + 6) | 129 / 21 | **86.0%** | 124/144 → 136/144 | 5/6 → 5/6 | 141 / 9 | **94.0%** | 9 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **localdata/tsql_format.py**:
  - Custom number formats: `'0.0#'` writes the decimals up to the last 0 and then the rest (1.25 is `1.25`, 1.20 is `1.2`). A point as the last mark (`'0.'`) is part of the digits. An escaped `;` (`'0\;0'`, `'\;0'`) is text, not a second section, also at the very start.
  - `'#,.00'` is refused by name as a `,` before the point (which divides by 1,000), as a ValueError with that text.
  - `'#E+0'` is refused as scientific notation, as `'0E0'` was.
  - `'C'` of 0.5 is `$0.50`: only a value below zero stops.
  - `PARSE` and `TRY_PARSE` with no type after `AS` are refused by name. An uncarried culture names `PARSE:` in the message.
  - `PARSE` and `TRY_PARSE` to an integer add no "Couldn't tell the type" note: their digits are checked first.
  - → `test_localdata_tsql_format_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `localdata/tsql_format.py` | 73 | `culture` marked required in `TsqlFormat` | Equivalent: `build` makes the node directly, so sqlglot never checks its arguments (as batch 31 said). |
| `localdata/tsql_format.py` | 604 | `culture` marked required in `TsqlParse` | Equivalent for the same reason: the PARSE parser makes the node directly. |
| `localdata/tsql_format.py` | 286 | the empty-format return dropped | Equivalent: unreachable, since an empty format is refused first and every format character adds a part (as batch 31 said, then line 192). |
| `localdata/tsql_format.py` | 362, 369, 405, 595, 679 (5) | `safe=False` to `True` on `||`, and `copy=False` to `True` on a bracket | Equivalent: DuckDB writes `||` the same either way and a NULL is answered before (as batch 31 said); the copy only changes which object is used, not the SQL. |
| `localdata/tsql_format.py` | 431 | `end < 0` to `end <= 0` (boundary) | Equivalent: `find` starts at `i + 1`, so it gives -1 or at least 1, never 0. |

**Main changed after this run (2026-12-03):** #3498 changed `localdata/tsql_format.py` after the run. The score above is for the module at the run's `main`, as named on this page, and it was not run again on the new module. The new tests pass unchanged on today's main.
