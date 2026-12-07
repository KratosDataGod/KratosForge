# Mutation testing, batch 650

One module, run uncapped: every mutant, not a sample. This is the first mutation run of this module.
- Snowflake object listing: databases, schemas, tables, views and a table's or view's columns as the connection's role sees them, one capped page at a time through SHOW commands, with no warehouse (`engines/snowflake_objects.py`, SF-004).

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` as it is there, and `--cap 100000 --seed 7 --kinds all`, so all 123 of 123 mutants ran (114 point + 9 boundary). Test files were given as paths relative to `sidecar/`, and the tests first passed once on the unmutated copy. Each pytest session got a new temporary folder of its own, removed when the session ended, and a second plugin refused any connection to an address other than this machine and logged it. Both plugins are small and not committed. The log stayed empty.

The set is test_snowflake_loading_validate, test_snowflake_objects, test_snowflake_objects_validate and test_snowflake_screens_rpc, about 10 s a session. Their Snowflake is a fake of the documented SQL API. None of them reads `docs/`, `examples/` or `app/`. The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. No `-k` filter was used, and no mutant's run timed out. Three kills, picked at random (55, 110 and 0), were run again by hand without `-x`, and each failed real tests.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `engines/snowflake_objects.py` | test_snowflake_loading_validate, test_snowflake_objects, test_snowflake_objects_validate, test_snowflake_screens_rpc (+ test_snowflake_objects_mutation) | 123 of 123 (114 + 9) | 101 / 22 | **82.1%** | 96/114 → 114/114 | 5/9 → 9/9 | 123 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **engines/snowflake_objects.py**:
  - The limits have their documented values (a page of 200, at most 1,000, SHOW's 10,000, 100 partitions, 300 characters), and a page of 1 and of 1,000 are both allowed.
  - A hundred result partitions are read; a partition with no rows where they belong is an error; once the cap is reached no later partition is asked for.
  - Text is kept whole at its limit and cut one character short of it with an ellipsis past it. A name in a message is one line of at most 120 characters.
  - A column's nullability comes from Snowflake's type JSON when it says, and otherwise from `null?` (`Y` or `true`).
  - A schema, table or view row with no database or schema name falls back to the ones asked for.
  - A view says whether it is secure and whether it is materialized, and a missing flag is false.
  - → `test_snowflake_objects_mutation.py`.

### Left

None.
