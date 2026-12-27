# Mutation testing, batch 681

This batch scores one module for the first time: `snowflake_query_credits.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds, and the table shows each part separately.
- The module reads Snowflake credits of tagged queries for Compare platforms (Preview). It runs a fixed QUERY_HISTORY query with checked tags. It works out each query's credits from the published rate for its warehouse size, or gives None with the reason. It also keeps the last read per account on this PC (`engines/snowflake_query_credits.py`).

The run was at `main` aa25ca38e (2026-12-03), using `sidecar/tools/mutate.py` with the same method as earlier batches (`--cap 150 --seed 7 --kinds all`). Every mutant ran, since the module has fewer than 150. Test files were given to the tool as paths relative to `sidecar/`. The tests passed once on the unmutated copy first. Each pytest session got a new temporary folder, which was removed when the session ended, and no folder 40 or more levels deep was left. No `-k` filter was used. None of the test files reads `docs/`, `examples/` or `app/`, so nothing was deselected. No mutant's run timed out. Every test runs against fakes, with no live account.

Before the "before" run, the tests passed in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it, so the run can't score a false 100%. The new tests also pass on DuckDB 2.0.0.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `engines/snowflake_query_credits.py` | test_snowflake_query_credits, test_compare_service (+ test_snowflake_query_credits_mut681) | 88 of 88 (86 + 2) | 58 / 30 | **65.9%** | 58/86 → 86/86 | 0/2 → 2/2 | 88 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- Each warehouse size uses the credits per hour Snowflake publishes, from X-Small (1) to 6X-Large (512).
- An unknown size gives no credits, and the reason names the size. A query with no recorded run time gives no credits, and the reason says so.
- Credits are rounded to six places and seconds to three.
- Bytes scanned keeps 0 and fractions. It drops a negative, endless or non-numeric figure.
- A start time with a time zone is given in UTC, and one without a time zone is read as UTC. A time that comes as text is kept as written, and an empty one gives None.
- A 7-day read is allowed, and so are exactly 20 tags. The query asks for 500 rows.
- The read asks the engine for 500 result rows and no preview, and its duration is rounded to one decimal place.
- The period ends at the time of the read and starts the given number of days before it.
- A long error is cut to 600 characters.
- An account's file name keeps letters and digits, replaces anything else with `_`, and keeps at most 80 characters, followed by a 12-character hash.
- Saving makes the folders as deep as they go, and saving again into folders that exist works.
- These tests are in `test_snowflake_query_credits_mut681.py`.

### Mutants left, and why

None.
