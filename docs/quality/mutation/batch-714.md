# Mutation testing, batch 714

A re-score of `sql_format.py`, the SQL editor's Format SQL: it lays a query out with sqlglot in the editor's dialect, keeps `--` comments as `--` comments, and leaves the query as it was, saying why, when formatting would change anything but layout and case (its structure, an identifier, a literal, a function, a comment or a row limit). It was first scored in batch 9 at **98.5%** (point mutants, 134 of 134, 86.6% before, 2 equivalent), and its boundary mutants in batch 206 at **100%** (3 of 3). Since batch 206's `main` (bdf2c177, 2026-11-19), one commit changed it: 3b0034e90 (#3551, WR-627: a line of `/*` openings that never close is read once, not once for each `/*`). The module grew from 137 to 141 mutants. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 141 mutants, so all were run (138 point, 3 boundary). The run was stopped by a time limit after 135 mutants, and the last 6 were run with `--only` (all 6 killed). The test set was batches 9 and 206's: test_sql_format_mutation, test_sql_format_edges, test_sql_editor, test_snowflake_sql_variadic, test_tsql_contract, test_tsql_loud_gaps, test_code_format, test_tsql_formatting and test_tsql_format_mutation. They first passed once on the unmutated copy. As in batch 206, three tests in test_tsql_loud_gaps read `docs/local-data.md` and were left out with `--deselect`: `test_the_refused_list_in_the_docs_names_every_refused_function`, `test_the_docs_refused_list_names_exactly_the_refusals_checked_here` and `test_every_function_refused_whole_is_in_the_docs_refused_list`.

The new test passes on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" run reran both survivors with `--only`, with the new file added.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `sql_format.py` | the 9 files above, 3 tests deselected (+ test_sql_format_mutation_b) | 141 of 141 (138 + 3) | 139 / 2 | **98.6%** | 136/138 → 138/138 | 3/3 → 3/3 | 141 / 0 | **100%** | none |

No bugs were found. The comment scan can loop for ever only under a mutant; no query reaches that on `main`.

### What the survivors were, and the tests that now kill them

Both are in the doubled-quote loop of `_line_comments` (line 156), which looks for `''` inside a string. When a string has no closing quote, `find` gives -1. Both mutants let the loop run on with -1: one turns the `end != -1` test around (`end == -1`), the other makes it `end != -0`. The loop then looks at the query's first character, and when that is a quote it reads a "string" from there and goes back to the start, so the scan never ends.

- **sql_format.py**:
  - A query that starts with a quote and has a string left open later (`'a' -- one` then `|| 'b`) is scanned to its end, and its `--` comment is found. The test runs the scan in a thread and fails if it hasn't ended within 10 seconds.
  - → `test_sql_format_mutation_b.py`.

Batch 9 left two mutants of this loop as equivalent ("the doubled-quote loop turned off (`end == -1`, `end == -0`)": a doubled quote read as a closing quote and an opening one ends the same string). That holds for a string that is closed, but not for one left open in a query that starts with a quote, so it no longer holds and both are now killed.

### Left

None.
