# Mutation testing, batch 860

A targeted re-score of the local engine's T-SQL code, aimed at the code merged this week. This batch takes every mutant on the lines that three commits last changed:
- c1057aa21 (#4034, WR-747): math functions, GREATEST and LEAST give T-SQL's answers. The new `localdata/tsql_math.py` checks each argument of ASIN, ACOS, SQRT, LOG, LOG10 and COT before the call, so a value with no answer stops with T-SQL's error 3622 or 3623 on both DuckDB versions (DuckDB 2.0 gave NaN or infinity), and makes RAND() one value per query. `localdata/tsql_errors.py` gives the two messages their numbers. In `localdata/tsql.py`, ABS of a tinyint or smallint is an int and of a bit a float (`_abs_takes`). `localdata/tsql_parts.py` refuses a column named like the checks' lambda next to a math function.
- d27e38e07 (#4038, WR-748): statements and operators give T-SQL's answers. In `localdata/tsql.py`, `%` with a float on either side stops, as T-SQL stops (`_written_float`, `_float_columns_stop`, `_arithmetic_columns`), and DELETE, UPDATE and INSERT TOP (n), which change any n rows, are refused by name (`_top_in_a_change`, `_top_refusal`, and a line in `_unreadable`). `localdata/tsql_errors.py` passes a refusal raised as the query runs through in the translator's words.
- f95eaa090 (#4057, WR-749): APPROX_COUNT_DISTINCT and NEWID give T-SQL's answers. The new `localdata/tsql_uniques.py` counts APPROX_COUNT_DISTINCT exactly, as a bigint, refuses it with OVER or DISTINCT, and writes a uniqueidentifier as upper case text. `localdata/tsql_parts.py` calls it.

The modules' earlier pages:
- `localdata/tsql.py`: batch 852 at **0%** on DuckDB 1.5.6 and **100%** on 2.0.1 (2 of 3,412, targeted), with 2 equivalent on 1.5.6; batch 223 (uncapped) at **66.9%**, then **93.9%**.
- `localdata/tsql_parts.py`: batch 803 at **95.2%** (21 of 120, targeted), with 1 equivalent; batch 852's lines in it held no mutants.
- `localdata/tsql_errors.py`: batch 267 at **95.0%**, then **100%** (40 of 40).
- `localdata/tsql_math.py` and `localdata/tsql_uniques.py` are new and are scored here for the first time.

The run was at `main` 7b1cdaca1 (2026-12-20), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 50 of `tsql.py`'s 3,462 mutants (87 lines), all 19 of `tsql_math.py`'s, all 27 of `tsql_uniques.py`'s, 5 of `tsql_parts.py`'s 120 (4 lines) and 9 of `tsql_errors.py`'s 232 (8 lines). A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

Every module ran the same 17 files, found with grep for the functions the commits changed: the commits' own test_tsql_math_values, test_tsql_statement_values and test_tsql_unique_values, and test_tsql_errors, test_localdata_tsql_errors_mutation, test_tsql_error_numbers, test_tsql_arithmetic, test_tsql_arithmetic_errors, test_tsql_cov2, test_tsql_loud_gaps, test_tsql_argument_counts, test_tsql_null_arguments, test_tsql_int_sizes_and_builtins, test_tsql_soundex, test_local_tsql, test_local_tsql_uncapped and test_tsql_names. Three tests of test_tsql_loud_gaps read `docs/local-data.md` and were deselected: test_the_refused_list_in_the_docs_names_every_refused_function, test_the_docs_refused_list_names_exactly_the_refusals_checked_here and test_every_function_refused_whole_is_in_the_docs_refused_list. test_tsql_coverage was left out, as it reads `docs/`.

One kill was checked by hand on a mutated copy: mutant 698 of `tsql.py` (the `raise` for DELETE TOP (n) removed) fails test_delete_top_is_refused_by_name. The kills' times showed no late streak of quick kills. The "after" run reran the 9 survivors with `--only`, with the new files added. The new tests pass on DuckDB 1.5.6 and 2.0.1, with sqlglot 30.23 and 30.27, and against `tsql.py`, `tsql_math.py` and `tsql_uniques.py` as `ast.unparse` writes them. The new files are `test_localdata_tsql_mutation_b.py`, `test_localdata_tsql_math_mutation_b.py` and `test_localdata_tsql_uniques_mutation_b.py`.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `localdata/tsql.py` | the 17 files above (+ test_localdata_tsql_mutation_b) | 50 of 3,462, targeted (50 + 0) | 44 / 6 | **88.0%** | 44/50 → 49/50 | none | 49 / 1 | **98.0%** | 1 equivalent |
| `localdata/tsql_math.py` | the same (+ test_localdata_tsql_math_mutation_b) | 19 of 19, targeted (19 + 0) | 18 / 1 | **94.7%** | 18/19 → 19/19 | none | 19 / 0 | **100%** | none |
| `localdata/tsql_uniques.py` | the same (+ test_localdata_tsql_uniques_mutation_b) | 27 of 27, targeted (26 + 1) | 25 / 2 | **92.6%** | 25/26 → 25/26 | 0/1 → 1/1 | 26 / 1 | **96.3%** | 1 equivalent |
| `localdata/tsql_parts.py` | the same | 5 of 120, targeted (5 + 0) | 5 / 0 | **100%** | 5/5 → 5/5 | none | 5 / 0 | **100%** | none |
| `localdata/tsql_errors.py` | the same | 9 of 232, targeted (9 + 0) | 9 / 0 | **100%** | 9/9 → 9/9 | none | 9 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **tsql.py**, WR-748:
  - `_written_float` reads a float in + - * / on either side. Line 1898, the sum's `return` dropped, and `or` to `and`: the tests wrote `%` beside a float alone, never inside a sum, so `5 % (1 + 2e0)` wasn't checked. With either mutant it answers 2.0.
  - Line 1899, `isinstance(node, exp.Literal) and node.is_number` to `or`: text such as 'e' would then be read as a float written as 2e0, because it holds an e. `7 % 'e'` is T-SQL's conversion error (Msg 245) and must stay so.
  - Line 1912, `_top_refusal`'s advice: an INSERT names its rows with INSERT ... SELECT TOP (n) ... ORDER BY, a DELETE or UPDATE with a WHERE. The condition negated, and `==` to `!=`, swap the advice. The tests checked that each refusal names its verb, not what it advises.
  - → `test_localdata_tsql_mutation_b.py`: `5 % (1 + 2e0)`, `5 % (2e0 + 1)` and `(1 + 2e0) % 5` stop as a float; `7 % 'e'` is Msg 245 and `7 % '3'` is 1; each TOP refusal ends with its own advice, and the table keeps its rows.
- **tsql_math.py**, line 71, `isinstance(node.args.get(key), exp.Expression) and not isinstance(node.args[key], exp.Null)` to `or`: a NULL argument is then bound and checked too. The answer is NULL either way, so no answer showed it.
  - → `test_localdata_tsql_math_mutation_b.py`: SQRT(NULL), COT(NULL), ASIN(NULL), ACOS(NULL) and LOG(NULL) are written as they are, while SQRT(4) beside them is checked (read from the translated tree, not its text); LOG(8, NULL) binds only its value; each answers NULL.
- **tsql_uniques.py**, line 58, `kinds <= {"UUID", "UNIQUEIDENTIFIER"}` to `kinds < {...}`: a column that one table types UUID and another UNIQUEIDENTIFIER is a uniqueidentifier in both, so it is written in upper case. The tests' columns had one type.
  - → `test_localdata_tsql_uniques_mutation_b.py`, through `translate` with the tables' columns: that column, a column typed UNIQUEIDENTIFIER alone, and an INTEGER column, which keeps its case.
- **tsql_parts.py** and **tsql_errors.py**: nothing survived.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `localdata/tsql.py` | 1873 | `zip(columns, kinds, strict=True)` to `strict=False` | Equivalent: `kinds` is built one per column on both branches of the line above, so the two lists are always the same length. |
| `localdata/tsql_uniques.py` | 59 | `_is_guid`'s last `return False` to `return None` | Equivalent: its only caller reads it inside an `if ... and _is_guid(...)`, and None is false. |

These are new lines, so no earlier batch's reason is reused or withdrawn.
