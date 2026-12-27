# Mutation testing, batch 880

A targeted score of the Warehouse engine's datetime2(n) and time(n) code, merged on 2026-12-21. #4075 (WR-800, commit cbf78d144) makes a `datetime2(n)` or `time(n)` column keep n digits of a second, as a Fabric Warehouse's does. DuckDB holds 0, 3 and 6 digits itself, so a column of 1, 2, 4 or 5 digits used to keep every digit it was given. The new `localdata/tsql_precision.py` does three things:
- `CREATE TABLE` gives each such column a CHECK. The check stops a value with more digits than n, says how to round it, and records n so the engine can read the column's type back.
- An `INSERT` (VALUES, or a SELECT with its columns listed), an `UPDATE ... SET` and a `MERGE`'s UPDATE and INSERT write each value for such a column as `CAST(value AS datetime2(n))`, which rounds as T-SQL rounds. Text with 7 digits of a second is rounded to n from all 7 digits, and a value that rounds up into the next second becomes that second.
- `ALTER TABLE ... ADD` of such a column is refused by name.

#4075 also changed `localdata/engine.py`, which reads the recorded n back as the column's type and refuses a column rename the check would block, and `localdata/tsql.py`, which calls the new module and types such a column for sqlglot.

`tsql_precision.py` is a new module, so it has no earlier page. The latest pages for the other two are batch 852 (targeted at #3974 and #3968): `localdata/engine.py` went from **60.0%** to **100%** (5 mutants), and `localdata/tsql.py` scored **0%** on DuckDB 1.5.6 (2 mutants, both equivalent there).

The run was at `main` 5f1caa06e (2026-12-27), with `sidecar/tools/mutate.py` and the method of earlier batches (seed 7, `--kinds all`), on DuckDB 1.5.6. The cap was raised to 100000 and the mutants were picked with `--only`: all 149 in `tsql_precision.py`, and every mutant on the lines #4075 last changed in the other two modules (13 in `engine.py`, 4 in `tsql.py`). No sample was drawn. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The test set was #4075's own test_tsql_datetime2_n_columns_wr800, plus test_tsql_tables, test_tsql_data_types, test_localdata_engine_cov3, test_localdata_engine_cov4, test_tsql_datetime2_range_mutation, test_tsql_dateadd_datetime2_7_wr798, test_tsql_datetime2_7_range_wr799, test_tsql_fractions_and_datetrunc and test_tsql_routines. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. The "after" run reran the 24 survivors with `--only`, with the new file added.

The new tests pass on DuckDB 1.5.6 and 2.0.1, on sqlglot 30.23 and 30.27, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `localdata/tsql_precision.py` | the ten above (+ test_localdata_tsql_precision_mutation) | 149 of 149, whole module (147 + 2) | 125 / 24 | **83.9%** | 123/147 → 139/147 | 2/2 → 2/2 | 141 / 8 | **94.6%** | 8 equivalent |
| `localdata/engine.py` | the same | 13 of 1,360, targeted (13 + 0) | 13 / 0 | **100%** | 13/13 → 13/13 | none | 13 / 0 | **100%** | none |
| `localdata/tsql.py` | the same | 4 of 3,542, targeted (4 + 0) | 4 / 0 | **100%** | 4/4 → 4/4 | none | 4 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

All in `localdata/tsql_precision.py`. The tests are in `test_localdata_tsql_precision_mutation.py`.
- **INSERT ... SELECT.** No test wrote a SELECT of plain column references, a SELECT with a star, or a rounded value with an alias. So a column reference could be taken for a star (the value then met the check instead of being rounded), a star could be missed (`CAST(*)` reached DuckDB), the star check could be skipped and leave `zip` to fail on the lengths, and the rounded value could lose its alias or have it written unquoted (`ORDER BY w` or `ORDER BY [Sort Key]` then failed). Tests now insert `SELECT id, a`, `SELECT *`, `SELECT 2, *` and two aliased forms ordered by their alias.
- **DEFAULT.** Only a bare `DEFAULT` is the keyword. No test wrote a source column quoted as `"DEFAULT"`, so the check of the quotes could go. A test now rounds such a column.
- **The table's schema.** No test wrote a table without its schema, or a table of the same name in another schema. So `table.db or "dbo"` could become `table.db and "dbo"`. Tests now insert into `m` and into `s.m`.
- **UPDATE ... FROM.** The engine folds `UPDATE alias ... FROM table AS alias` into `UPDATE table AS alias` before this module runs, so the alias search was only reached in other forms. No test updated a table named without its schema from another table (`UPDATE m ... FROM dbo.o AS o`), or gave the joined table an alias equal to the target's name (`UPDATE x ... FROM dbo.m AS x JOIN dbo.o AS m`). Mutants then rounded for the wrong table, or none, and the check stopped the write. Tests now run both. One test calls `round_writes` on its own with an aliased UPDATE, the form the engine folds, so the search's own `return` is held too.
- **MERGE into a table the engine doesn't know.** `not kinds or whens is None` could become `and`, and the engine then failed on `None.get` in place of Msg 208. A test now merges into a missing table.
- **`digits`.** A size that isn't a whole number (`DATETIME2('4')`) is no n. The engine refuses such a column before this module reads it, so a test calls `digits` directly.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `localdata/tsql_precision.py` | 114 | `_held_digits` returns None for a recorded `DATETIME2(n)` or `TIME(n)` | Equivalent: such a column still gets `CAST(value AS datetime2(n))`. DuckDB cuts text after 6 digits and the cast then rounds to n, so for n of 5 or less it reads the same digit (n + 1) as the 7-digit rounding does. Text with 8 or more digits is Msg 241 either way. Checked on DuckDB 1.5.6 and 2.0.1. |
| `localdata/tsql_precision.py` | 114 | `found.group(1)` to `found.group(0)` (the name becomes `DATETIME2(4)`) | Equivalent: sqlglot 30.23 and 30.27 both build `DATETIME2(4)(4)` as `DATETIME2(4)`. |
| `localdata/tsql_precision.py` | 123 | `isinstance(value, exp.Literal) and value.is_string` to `or` | Equivalent: a number literal's text has no colon, so neither pattern matches it and it comes back unchanged. |
| `localdata/tsql_precision.py` | 156 | `zip(..., strict=True)` to `False` in `_round_values` | Equivalent: a row whose length doesn't match is skipped just above. |
| `localdata/tsql_precision.py` | 169 | `zip(..., strict=True)` to `False` in `_round_select` | Equivalent: a SELECT whose length doesn't match returns just above. |
| `localdata/tsql_precision.py` | 212 | `isinstance(item, exp.EQ) and isinstance(item.this, exp.Column)` to `or` | Equivalent: every SET item sqlglot reads is an EQ, and the only one without a column is `SET @v = ...`, which the engine refuses earlier (it doesn't run variables). |
| `localdata/tsql_precision.py` | 229 | `isinstance(tree, exp.Merge) and isinstance(tree.this, exp.Table)` to `or` | Equivalent: only a MERGE has `whens`. Any other statement with a table returns at `whens is None`. |
| `localdata/tsql_precision.py` | 238 | `isinstance(then, exp.Insert) and isinstance(then.expression, exp.Tuple)` to `or` | Equivalent: a MERGE's DELETE has no expression. The only INSERT without a tuple is `INSERT DEFAULT VALUES`, which the engine refuses earlier, as a Fabric Warehouse's MERGE does. |
