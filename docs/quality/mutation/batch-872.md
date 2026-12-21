# Mutation testing, batch 872

A targeted re-score of the local engine's T-SQL translator, `localdata/tsql.py`, aimed at the code merged this week. This batch takes every mutant on the lines that two commits last changed:
- 11153d33b (#4074, WR-801, WR-802, WR-804): text built with `+` is compared and matched as T-SQL compares it, and LEN, CASE, COALESCE and NULLIF have T-SQL's int types. The comparisons' trailing-space padding is now written after `+` on text is joined, so a LIKE's copies of its value no longer copy a `+` DuckDB can't run on text (`_typed`). `_texty` reads a `+` of text, and a COALESCE, ISNULL or CASE whose values are all text or NULL, as text where sqlglot leaves it untyped. `_tsql_int` gives LEN an int (a bigint for varchar(max), `_len_is_an_int` and `_is_max_text`), NULLIF its value's type, and a CASE, IIF or COALESCE its values' widest type, and `_int_operands` brings a side DuckDB holds wider than T-SQL back to T-SQL's type, so an int sum past an int stops with Msg 8115.
- 984f474c6 (#4066, WR-1031): DELETE with a second FROM, such as `DELETE t FROM dbo.t AS t JOIN dbo.s AS s ON ...`, is refused by name, as a Fabric Warehouse refuses it, and `DELETE dbo.t WHERE ...` runs as `DELETE FROM dbo.t` (`_delete_from_a_join` and its call in `_one`).

The module's earlier pages: batch 860, the latest, at **88.0%**, then **98.0%** (50 of 3,462, targeted), with 1 equivalent; batch 852 at **0%** on DuckDB 1.5.6 and **100%** on 2.0.1 (2 of 3,412, targeted); batch 223 (uncapped) at **66.9%**, then **93.9%**.

The run was at `main` 80b411099 (2026-12-21), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 91 of the module's 3,538 mutants (107 lines). A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The 18 test files were found with grep for the functions the commits changed: the commits' own test_tsql_fuzz_round5_wr801, test_tsql_dateadd_guard_pin_wr798, test_tsql_changes, test_tsql_statement_values, test_tsql_cov2, test_tsql_loud_gaps, test_local_tsql_boundary and test_local_tsql_uncapped, and test_tsql_int_sizes_and_builtins, test_tsql_text_comparisons, test_tsql_strings, test_tsql_arithmetic, test_local_tsql, test_tsql_null_arguments, test_tsql_ctes, test_tsql_tables, test_local_tsql_mutation2 and test_tsql_data_types. Three tests of test_tsql_loud_gaps read `docs/local-data.md` and were deselected: test_the_refused_list_in_the_docs_names_every_refused_function, test_the_docs_refused_list_names_exactly_the_refusals_checked_here and test_every_function_refused_whole_is_in_the_docs_refused_list.

One kill was checked by hand on a mutated copy: mutant 2038 (line 1938, `kind != to` to `kind == to` in `_int_operands`) fails test_regexp_count_is_an_int_so_a_division_of_it_is_an_integer_division. The kills came in at a steady rate, with no late streak of quick kills. The "after" run reran the 18 survivors with `--only`, with the new file added. The new tests pass on DuckDB 1.5.6 and 2.0.1, with sqlglot 30.23 and 30.27, and against the module as `ast.unparse` writes it. The new file is `test_localdata_tsql_mutation_c.py`, as `_b` is taken by batch 860.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `localdata/tsql.py` | the 18 files above (+ test_localdata_tsql_mutation_c) | 91 of 3,538, targeted (90 + 1) | 73 / 18 | **80.2%** | 73/90 → 87/90 | 0/1 → 0/1 | 87 / 4 | **95.6%** | 3 equivalent, 1 on a bug's line |

One bug was found, now WR-1034 (Warehouse B): a DELETE with a second FROM runs when the alias it deletes through is written `[top]` (see below, and "Left").

### What the survivors were, and the tests that now kill them

- **`_tsql_int`, a CASE, IIF, COALESCE or NULLIF of ints** (WR-802). The tests gave a CASE with an ELSE, a COALESCE and a NULLIF of int columns, where DuckDB's own type was T-SQL's.
  - Line 1914, `v is not None and not _null(v)` to `or`, and `v is not None` to `v is None`: a CASE with no ELSE has None as its default, and either mutant reads it. `i + CASE WHEN id = 1 THEN j END` then stops with a Python error, not Msg 8115.
  - Line 1913, `typed.args.get("ifs") or []` to `and`: the CASE's WHEN values are dropped, so `i + CASE WHEN id = 1 THEN CAST(j AS BIGINT) ELSE j END` is read as an int and stops with Msg 8115, where T-SQL gives the bigint 2147483649.
  - Line 1908, the COALESCE branch's condition negated: a simple CASE (`CASE id WHEN 1 THEN si END`) is read as a COALESCE, so the id it compares counts as a value, and `si + CASE id WHEN 1 THEN si END` of a smallint 32767 answers 65534, where T-SQL stops with Msg 8115 in smallint.
  - Line 1916, the CASE's type dropped, and line 1906, NULLIF's: the sum is left to DuckDB, which holds LEN as a bigint. `i + COALESCE(LEN(s), 1)`, `i + CASE WHEN id = 1 THEN LEN(s) ELSE 1 END`, `i + IIF(id = 1, LEN(s), 1)` and `i + NULLIF(LEN(s), 0)` of an int 2147483647 then answer, where T-SQL stops with Msg 8115.
- **`_len_is_an_int`** (WR-802). Line 1866, `return not _is_max_text(value.to)` dropped: `LEN(CAST(m AS VARCHAR(10)))` of a varchar(max) column is an int, so `i + LEN(CAST(m AS VARCHAR(10)))` stops with Msg 8115. Line 1870, `kind is None` to `is not None`: LEN of a varchar(max) column is a bigint, so `i + LEN(m)` answers 2147483649. The tests cast to varchar(max), never from it, and never took LEN of a varchar(max) column.
- **`_texty`, a CASE sqlglot leaves untyped** (WR-804). sqlglot types a CASE of text columns as text, so the CASE branch is reached only when a value is untyped, as LEFT is. The tests had no such CASE.
  - Line 1846, the CASE branch's condition negated; line 1847, `+` to `-` between the WHEN values and the ELSE, and `typed.args.get("ifs") or []` to `and`; line 1848, the default's condition negated, and `is not None` to `is None`. Each either stops with a Python error or reads the CASE as not text, and DuckDB then has no `+` for the two texts.
  - Line 1852, `bool(values) and all(...)` to `or`: a CASE with any value is read as text, so `'7' + CASE WHEN id = 1 THEN LEFT('8', 1) + 1 END` is joined as '79'. In T-SQL `LEFT('8', 1) + 1` is the int 9, and the answer is 16.
  - → `test_localdata_tsql_mutation_c.py`: `'a' + CASE WHEN id = 1 THEN LEFT(s, 2) END` is 'aab', and the same with the CASE first, with NULL in a WHEN, with an ELSE, and with two WHENs; the CASE holding a number is never joined as '79'. The engine stops on that query today, with a DuckDB binder error, so the test takes a stop or T-SQL's 16. The file also holds the int and LEN cases above, and a bigint sum that answers.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `localdata/tsql.py` | 1841 | `_texty`'s `return False` (a typed value that isn't text) to `return None` | Equivalent: every caller reads it as a truth value (`and`, `or` and `all`), and None is false. |
| `localdata/tsql.py` | 1850 | `_texty`'s last `return False` (a node that is none of +, COALESCE or CASE) to `return None` | Equivalent, the same way. |
| `localdata/tsql.py` | 1939 | `_INT_RANK.index(held.this) > _INT_RANK.index(to)` to `>=` | Equivalent: the line above requires `held.this != to`, and each type has its own place in `_INT_RANK`, so the two indexes are never equal there. |
| `localdata/tsql.py` | 382 | `isinstance(t, exp.Table) and t.name.upper() != "TOP"` to `or` | On a bug's line. A DELETE TOP (n), which sqlglot reads as a table named TOP, is refused by name before this check, and every entry of a DELETE's `tables` is a table, so the mutant differs only for a table named TOP. That is `DELETE [top] FROM dbo.t AS [top] ...`: the check skips it, as if it were TOP (n), and the DELETE runs, where a Fabric Warehouse refuses it as a DELETE with a second FROM. The mutant refuses it. When the check reads the quoted flag, as the branch above it does, a test of that DELETE kills this mutant. |

These are new lines, so no earlier batch's reason is reused or withdrawn.

### The bug

`DELETE [top] FROM dbo.t AS [top] JOIN dbo.s AS s ON s.id = [top].id` deletes the joined rows on the local engine, and `DELETE [TOP] FROM dbo.t AS [TOP]` deletes every row. A Fabric Warehouse refuses both, as it refuses `DELETE x FROM dbo.t AS x JOIN ...`, which the local engine refuses too. `_delete_from_a_join` leaves a table named TOP to the TOP (n) check, without looking at whether the name is quoted. It is not fixed here, and no test pins it.
