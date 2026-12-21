# Mutation testing, batch 687

This batch scores one module for the first time: `snowflake_udf.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds, and the table shows each part separately.
- The module holds the Snowflake functions that a Snowflake SQL cell can't write in DuckDB SQL alone, registered as DuckDB functions (WR-333). They are PARSE_IP of INET, and DECOMPRESS_BINARY and DECOMPRESS_STRING with SNAPPY. Each has fixed error text and limits that stop a value before any work is done (`snowflake_udf.py`).

The run was at `main` aa25ca38e (2026-12-03), using `sidecar/tools/mutate.py` with the same method as earlier batches (`--cap 150 --seed 7 --kinds all`). Every mutant ran, since the module has fewer than 150. Test files were given to the tool as paths relative to `sidecar/`. The tests passed once on the unmutated copy first. Each pytest session got a new temporary folder, which was removed when the session ended, and no folder 40 or more levels deep was left. No `-k` filter was used. None of the test files reads `docs/`, `examples/` or `app/`, so nothing was deselected. No mutant's run timed out.

Before the "before" run, the tests passed in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it, so the run can't score a false 100%. The new tests also pass on DuckDB 2.0.0.

Two survivors of the "after" run were then killed by tests added after that run. One drops the stop when the output's length differs from the declared one (line 99). The other moves the 64 MiB bound to `>=` (line 91). Both were run again on their own with `--only`. Adding a test can't revive a killed mutant, so that re-run gives the final count.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `snowflake_udf.py` | test_snowflake_udf (+ test_snowflake_udf_mut687) | 95 of 95 (89 + 6) | 63 / 32 | **66.3%** | 62/89 → 87/89 | 1/6 → 6/6 | 93 / 2 | **97.9%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- PARSE_IP of an IPv4 address gives the whole OBJECT, with `ip_fields` as the address then three zeros, in Snowflake's sorted key order.
- An IPv6 address is split into four 32-bit fields, highest first.
- Which check stops a value first: a control character (below 32, or DEL) stops it as unreadable before any zone is looked at. A space and the character after DEL aren't control characters, so a zone after them is refused as a zone. 100 characters are read, and 101 aren't.
- SNAPPY runs in any case and with any level, as in `snappy ( 12 )`.
- A Snappy block's length is read for any size and parity, including lengths of more than one varint byte.
- 4294967295 is the largest length read, and it then stops as more than 64 MiB. 4294967296 is past 32 bits and stops as not SNAPPY data.
- Both limits are the 64 MiB the message names.
- The input limit counts two hex digits for each byte, and a value of exactly the limit is read.
- A block that declares exactly 64 MiB is decompressed. Output of another length than the declared one stops. Both of these use a stand-in for pyarrow's codec, so nothing of that size is made.
- The functions are registered without side effects (`has_side_effects` is false in `duckdb_functions()`).
- These tests are in `test_snowflake_udf_mut687.py`.

### Mutants left, and why

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `snowflake_udf.py` | 95 | `asbytes=True` to `asbytes=False` | Equivalent: pyarrow then gives a Buffer instead of bytes. `len()` and `bytes()` give the same for both. |
| `snowflake_udf.py` | 111 | `data[:5]` to `data[:6]` | Equivalent: a length varint of six bytes reaches pyarrow, and Snappy's own decoder refuses a length of more than five bytes. So the value stops with the same fixed text either way. |
