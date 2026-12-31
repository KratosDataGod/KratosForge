# Mutation testing, batch 854

A targeted re-score of `snowflake_sql.py`, the Snowflake SQL translator that runs Snowflake cells on this PC, aimed at the code merged this week. This batch takes the mutants on the lines that one commit last changed: 2b0f31b30 (#4047, WR-1040 to WR-1043). With it, Snowflake arrays, VARIANT arrays and INSERT OVERWRITE run locally:

- An ARRAY cast to text is its JSON text, and a VARIANT holding a string cast to text is the string (SFX-088). An array that holds a NULL, decimals, floats, timestamps or nested arrays stops by name (SFN-087). This is `_SEMI_STRUCTURED_TEXT`, `_as_time_text`, `_read_once`, `_maybe_semi_structured`, `_as_semi_structured_text`, their calls in `_rewrite_time_text`, and the JSON branch in `_variant_text`.
- A VARIANT given to an ARRAY function where it takes an array is cast to ARRAY (SFX-089). One that holds anything but an array stops by name (SFN-088). This is `_ARRAY_SLOTS`, `_plainly_variant` and `_variant_array_arguments`.
- INSERT OVERWRITE runs as one MERGE that removes every row and inserts the new ones (SFX-090), with SFD-015 for its row count. This is `_query_width`, `_overwrite` and its call in `_statement`.
- ARRAY_DISTINCT and ARRAY_INSERT are rewritten innermost first and read their array once, so nesting them grows the SQL by a fixed amount (WR-1070). This is `_rewrite_arrays` and `_from_duckdb`'s new `copy` argument.
- ORDER BY a position after SELECT * no longer stops sqlglot's type pass (WR-1043).

The commit also changed 2 lines of `snowflake_coverage.py` (the INSERT OVERWRITE entry in `STAYS`). They hold no mutants, so that module isn't scored here.

The module's earlier pages: `snowflake_sql.py` was scored in full in batch 186 at **85.5%** (uncapped, 1,250 mutants, 95.0% after) and batch 576 at **72.0%** (85.3% with 13 more Snowflake test files), then **93.3%** (a sample of 150 of 2,145, kinds all), with 5 equivalent. It now has 2,714 mutants. No later commit on `main` touches it.

The run was at `main` b067e7f01 (2026-12-20), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 109 of the module's 2,714 mutants (264 lines). The 109 were split into two `--only` runs of 54 and 55, side by side. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was the files that came with #4047 (test_snowflake_array_nesting, test_snowflake_array_text, test_snowflake_insert_overwrite, test_snowflake_variant_arrays, test_snowflake_sql) and the module's mutation files (test_snowflake_sql_mutation, test_snowflake_sql_mutation_b). Two tests that read `docs/` were left out with `--deselect`, as in batch 576: `test_snowflake_sql.py::test_the_docs_table_is_the_codes` and `::test_every_rule_the_code_uses_is_in_the_docs_table`. The 11 survivors were then run with 35 more Snowflake SQL test files on `main` (less `test_snowflake_sql_parity.py::test_the_docs_carry_the_table_and_say_no_account_was_used`, which reads `docs/`). They killed one, mutant 631, through test_snowflake_whole_numbers_and_nulls and test_snowflake_rules_differential (in brackets in the table). The "after" run reran the 11 survivors with `--only`, with the new file added to the first set. The new tests pass on DuckDB 1.5.6 and 2.0.1, with sqlglot 30.23 and 30.27, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The new file is `test_snowflake_sql_mutation_c.py`, as `_b` exists.

The rewrites were also checked for linear growth with nesting, 1 to 5 levels deep, over 17 forms of #4047's code (ARRAY_SLICE, ARRAY_TO_STRING, ARRAY_CAT, ARRAY_INSERT, ARRAY_DISTINCT and TRANSFORM of a VARIANT, casts to VARIANT and on to text, TO_VARCHAR, `||` and CONCAT of arrays). Each of #4047's rewrites adds a fixed amount per level. Two older ones don't (see the bugs below).

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `snowflake_sql.py` | test_snowflake_array_nesting, test_snowflake_array_text, test_snowflake_insert_overwrite, test_snowflake_variant_arrays, test_snowflake_sql, test_snowflake_sql_mutation, test_snowflake_sql_mutation_b (+ the 35 Snowflake SQL files above, test_snowflake_sql_mutation_c) | 109 of 2,714, targeted (109 + 0) | 98 / 11 (99 / 10) | **89.9%** (90.8%) | 98/109 → 104/109 | none | 104 / 5 | **95.4%** | 2 equivalent, 3 left for a bug |

Two bugs were found (below).

### Bugs

- **An ARRAY that reaches a text cast as a column, an `::ARRAY` cast or an element of another array keeps DuckDB's list text.** SFX-088 writes ARRAY_CONSTRUCT(...)::VARCHAR, SPLIT(...)::VARCHAR, `||` and CONCAT as JSON. But an ARRAY column with ::VARCHAR or TO_VARCHAR gives `[1, a]`, where Snowflake gives `[1,"a"]`, and the same column with `|| ''` gives `[1,"a"]` here. `PARSE_JSON('[1,"a"]')::ARRAY::VARCHAR` gives `[1, a]`, and `arr[0]::VARCHAR`, for an element that is itself an array, gives `[1, 2]` where Snowflake gives `[1,2]`. The query runs with no note. A bracket and a cast to ARRAY are neither a possible timestamp nor another rewrite's read-once form, so neither text template is used, and a column of known type is taken by SFX-025's rewrite, which keeps the plain DuckDB cast. These gave DuckDB's text before #4047 too.
- **SPLIT and ARRAY_CONTAINS still grow exponentially with nesting.** sqlglot's DuckDB writer spells SPLIT out with its text twice, and ARRAY_CONTAINS with its array three times and its value twice. So SPLIT nested 4, 8 and 12 deep is 1,215, 20,415 and 327,615 characters, and ARRAY_CONTAINS(1::VARIANT, PARSE_JSON(...)) nested 4, 6 and 8 deep is 7,667, 57,239 and 503,387. The factor per level is the same as before #4047.

### What the survivors were, and the tests that now kill them

- `_query_width` counts a query's columns for INSERT OVERWRITE with a column list:
  - Line 5031, `isinstance(query, exp.Select) and not any(...)` to `or`, and the star test's `or` to `and`: a star counted as one column. The tests gave a star only with a list of two. With a list of one, `INSERT OVERWRITE INTO t (a) SELECT * FROM t` (three columns) ran under the mutants: DuckDB named only the first of the three and inserted it. It is refused by name (SFN-020), with `t.*` and a star over a one-column subquery too.
  - Line 5031, `isinstance(e, exp.Column) and isinstance(e.this, exp.Star)` to `or`: COUNT(*) taken for a star. `INSERT OVERWRITE INTO t (a) SELECT COUNT(*) FROM t` runs.
  - Line 5030, `rows[0]` to `rows[1]` (two mutants): the tests gave only VALUES of two rows. `INSERT OVERWRITE INTO t (a, c) VALUES (7, 8)`, one row, runs.
- `_from_duckdb`'s new `copy` argument, line 2747, default `True` to `False`: SFX-083 puts a node inside its own replacement (COALESCE(LISTAGG(...), '')), and without a copy the wrapper is lost. LISTAGG over no rows, or over NULLs only, is `''`, as Snowflake's reference says.
- → `test_snowflake_sql_mutation_c.py`. Each test checks the table's rows, or the refusal's code and reason.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `snowflake_sql.py` | 1128 | `_as_time_text`'s `column.name == "kf_else" and not column.table` to `or` | Equivalent: sqlglot makes a lambda's parameters identifiers, not columns, so the template's only columns with no table are `kf_arg` and `kf_else`. The same reason as batch 576's `__sf_arg` mutant. Over the 9,949 translations the Snowflake test files make, the SQL differs only in the names of AUTOINCREMENT sequences, which differ between any two loads of the module. |
| `snowflake_sql.py` | 5030 | `rows and isinstance(rows[0], exp.Tuple)` to `or` | Equivalent: sqlglot always reads a VALUES row as a Tuple (`VALUES 7` too), and VALUES has at least one row. |
| `snowflake_sql.py` | 1139 | `_read_once`'s `named == "LIST_TRANSFORM"` to `!=` | Left for the first bug: the mutant takes any `x[0]` or `x[1]` for a read-once form. It changes the answer only for an element that is itself an array, where it gives Snowflake's `[1,2]` and `main` gives `[1, 2]`. A test that kills it would pin the bug. |
| `snowflake_sql.py` | 1138 | `_read_once`'s `inner.name.upper() if isinstance(inner, exp.Anonymous) else ""` negated | Left for the first bug: sqlglot 30.23 and 30.27 read LIST_TRANSFORM as Transform, never Anonymous, so the mutant only adds a column called `list_transform`, and changes the answer only where its element is an array. |
| `snowflake_sql.py` | 1185 | TO_VARCHAR's `format is None and _maybe_semi_structured(...)` to `or` | Left for the first bug: the mutant sends every TO_VARCHAR with no format through the text template, whose last branch is the same cast. It changes the answer only for `TO_VARCHAR(x::ARRAY)` and an element that is an array, where it gives Snowflake's JSON and `main` doesn't. |

These are new lines, so no earlier batch's reason is withdrawn; line 1128's reuses batch 576's.
