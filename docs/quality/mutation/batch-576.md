# Mutation testing, batch 576

A re-score of `snowflake_sql.py`, the Snowflake SQL translator that runs Snowflake cells on this PC: statements (MERGE, IDENTITY columns, transactions, ALTER SESSION), FLATTEN, positional `$1` columns, regular expressions, number formats and NUMBER division, nanoseconds, the event functions, JSON and VARIANT, and writes to TIMESTAMP_TZ columns with their offsets. It was last scored in batch 186 at **85.5%** (uncapped, 1250 of 1250, kinds all, 95.0% after, 49 equivalent, 9 not reached, 5 not killed). Batch 11 scored a sample of its point mutants at 88.0%. Since batch 186's `main` (75bf5b397, 2026-11-19), twelve commits changed it: 0c50736dc (TO_TIMESTAMP_NTZ and TO_TIMESTAMP of a column, #3133), 6b8d96843 (regular expressions answer or stop by name, WR-257, #3181), ed90c73a4 (CASE, COALESCE and UNION result types, #3188), 688135d54 (substring edges and sub-second timestamps, #3238), 25b96ffbd (fuzz Snowflake SQL text, #3247), 8d4b5a629 (functions marked Differs fixed or refused, #3266), 317796112 (upper-case result names, TIMESTAMP_TZ column writes checked, TYPEOF of zoned timestamps, #3316), 84a36dd63 (nested DIV0, ZEROIFNULL, NULLIFZERO and LENGTH in linear size, #3324), 1ce7ab4c6 (`$1`, `$2` by position, #3331), 23a84a617 (mixed arrays, CURRENT_TIME(p), #3366), 596f9dc22 (numbers as text and text as numbers, WR-272, #3429) and ca54578b0 (an array beside text or a number, #3430). It now has 2,145 mutants, up from 1,250. No open fix touches it.

The run was at `main` 26c78c04d (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 2,145 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 186's: test_snowflake_sql_mutation, test_snowflake_sql_parity_mutation, test_snowflake_coverage_mutation, test_snowflake_sql, _edges, _variadic, test_snowflake_coverage_edges, test_snowflake_documented_edges, test_sql_lambdas, test_local_sql_mutation and test_snowflake_sql_parity, with its own test_snowflake_sql_uncapped. As in batch 186, four tests that read `docs/` were left out with `--deselect`: `test_snowflake_sql.py::test_the_docs_table_is_the_codes` and `::test_every_rule_the_code_uses_is_in_the_docs_table`, `test_snowflake_coverage_mutation.py::test_the_page_is_the_repositorys_docs_snowflake_functions_md` and `test_snowflake_sql_parity.py::test_the_docs_carry_the_table_and_say_no_account_was_used`. Much of the code since batch 186 is tested in files added with it, so 42 mutants survived this set. Thirteen other Snowflake SQL test files on `main` were then run on those 42 (in brackets in the table): test_snowflake_names_and_zones, _sql_statements, _sql_cov3, _sql_engine, _numbers_text, _nesting_growth, _positions, _regex_refusals, _unchecked, _variant_columns, _objects, _rules_differential and test_snowflake_coverage, less its three tests that read `docs/` (`test_what_the_docs_say_runs_still_runs`, `test_the_docs_page_is_up_to_date`, `test_the_docs_link_the_list`). They killed 20. New tests were written for 12 of the other 22.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" figure is from a run of the 22 survivors with the first set and the new file.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `snowflake_sql.py` | the 12 files of batch 186 (+ the 13 Snowflake SQL files above, test_snowflake_sql_mutation_b) | 150 of 2,145 (149 + 1) | 108 / 42 (128 / 22) | **72.0%** (85.3%) | 108/149 → 139/149 | 0/1 → 1/1 | 140 / 10 | **93.3%** | 5 equivalent, 3 not killed, 2 left for a bug |

One bug was found (below). #3489 has since fixed it on `main`.

### What the survivors were, and the tests that now kill them

- **snowflake_sql.py**:
  - A number format may have 38 digit places and no more (the boundary mutant), and one without a point has none.
  - Text with nanoseconds cast to a timestamp of nine digits, or of no size, is refused (SFN-033), and to one of six it isn't.
  - DATEADD by nanoseconds that aren't whole microseconds is refused, and by 1,000 it isn't.
  - A timestamp cast to text, and TO_VARCHAR of one, are in Snowflake's output format.
  - `$1` inside a call (`concat($1, $2)`) isn't named like a column; on its own it is.
  - Another error message is given back as it is, and sums and products of written numbers are written numbers.
  - A cast to TIMESTAMP_TZ is checked for its offset, so it carries no SFD-002 label. A star written to a TIMESTAMP_TZ column keeps the label (its columns go by place); a plain value doesn't. A column called `DEFAULT` written to one keeps it too.
  - Only a table made with its columns written out is tracked for SFX-074, not one made with AS, and a column that isn't a timestamp with a zone is tracked as OTHER. A temporary table hides one of the same name in the session's tables.
  - TRY_TO_TIMESTAMP_TZ of a column gives NULL for bad text, and TO_TIMESTAMP_TZ stops.
  - In a regular expression, a `]` first in a class (after `[` or `[^`) is one of its characters, and a `]` later closes the class only after its first character.
  - FLATTEN follows a path of names, and a division rounds its last digit half away from zero (these two pass, but kill nothing: see "Left").
  - → `test_snowflake_sql_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `snowflake_sql.py` | 3346 | `_rewrite_zoned_writes`'s last `return False` to `return None` | Equivalent: its one caller reads it only for truth. |
| `snowflake_sql.py` | 3380 | the template's `column.name == '__sf_arg' and not column.table` to `or` | Equivalent: the other columns with no table are the lambda's `__sf_tz`, bound to `[__sf_arg][1]`, the same value, so putting the value in their place gives the same answer. |
| `snowflake_sql.py` | 713 | FLATTEN's JSON path start `'$' if path.startswith('[') else '$.'`, negated | Equivalent: a path always starts with a name (FLATTEN refuses any other), and sqlglot reads `'$a.b'` in the template as the path `$.a.b`, so the SQL is the same. |
| `snowflake_sql.py` | 2846 | NUMBER division's `DECIMAL(scale + 1, scale)` to `DECIMAL(scale, scale)` | Equivalent: the constant is `0.0…01`, below 1, which fits `DECIMAL(scale, scale)` as well. |
| `snowflake_sql.py` | 3376 | the TRY_CAST guard `AND TRY_CAST(__sf_tz AS TIMESTAMPTZ) IS NOT NULL`, moved to CAST | Equivalent: it changes only text DuckDB reads as a TIMESTAMP but not as a TIMESTAMPTZ, and none was found; for CAST the cast before it fails first on bad text either way. |
| `snowflake_sql.py` | 1014 | the VALUES width's `else 1` to `0` | Not killed (not reached), as batch 186 said (line 686 then): sqlglot reads every VALUES row as a tuple. |
| `snowflake_sql.py` | 1223 | TO_DATE's digit-text check `and` to `or` | Not killed, as batch 186 said (line 895 then): it changes only `to_date(1700006400)`, a NUMBER, which stops here with DuckDB's error and gives a date with the mutant; a test would pin the stop. |
| `snowflake_sql.py` | 2809 | `_fixed`'s `len(p.name) <= 3` to `<= 4` | Not killed: the only 4-digit precision or scale in range is one with leading zeros (`NUMBER(0010, 0)`); a test would pin that such a type isn't rewritten. |
| `snowflake_sql.py` | 1761, 1765 | `_unsupported_regex`: where it looks for the `.]` or `:]` that closes `[.`, `[:` or `[=`, and which opener it marks as unclosed | Left for the bug: they change only patterns with `[. .]`, `[= =]` or an empty `[::]` inside a class, which RE2 reads otherwise anyway (the bug below). A test now would pin that reading. |

### Bug

**Fixed after this run:** #3489 makes such a pattern stop by name (SFN-031) instead of running with RE2's other answer.

`regexp_like('x', '[[.x.]]')` runs here with no note and gives FALSE, and `regexp_like('x]', '[[.x.]]')` gives TRUE; `[[=x=]]` the same. POSIX ERE reads both as a bracket matching `x` (TRUE, then FALSE). `_unsupported_regex` reads `[.x.]` and `[=x=]` as POSIX does, but RE2, which runs the pattern, has neither and reads `[[.x.]]` as the class `[.x` and a literal `]`. Such a pattern should give POSIX's answer or stop by name. `regexp_like('c', '[[.x.](?=c)]')` stops with RE2's own "invalid perl operator" instead of SFX-001. The repro is in the bug below. No test pins it.

**Main changed after this run (2026-12-03):** #3590, #3585, #3580, #3575, #3568, #3567, #3557, #3545, #3544, #3531, #3519, #3498, #3489 changed `snowflake_sql.py` after the run. The score above is for the module at the run's `main`, as named on this page, and it was not run again on the new module. The new tests pass unchanged on today's main.
