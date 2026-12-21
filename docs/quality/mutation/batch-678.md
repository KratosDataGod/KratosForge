# Mutation testing, batch 678

This batch scores one module for the first time: `snowflake_credits.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds, and the table shows each part separately.
- The module reads Snowflake warehouse credits (SF-006) from `SNOWFLAKE.ACCOUNT_USAGE.WAREHOUSE_METERING_HISTORY`. It covers the fixed query with its bounded window and rows, the confirm step, a role that can't read ACCOUNT_USAGE, and the credits-only result with the view's documented latency (`engines/snowflake_credits.py`).

The run was at `main` aa25ca38e (2026-12-03), using `sidecar/tools/mutate.py` with the same method as earlier batches (`--cap 150 --seed 7 --kinds all`). Every mutant ran, since the module has fewer than 150. Test files were given to the tool as paths relative to `sidecar/`. The tests passed once on the unmutated copy first. Each pytest session got a new temporary folder, which was removed when the session ended, and no folder 40 or more levels deep was left. No `-k` filter was used. None of the test files reads `docs/`, `examples/` or `app/`, so nothing was deselected. No mutant's run timed out. Every test runs against a fake of Snowflake's SQL API or a stub client, so nothing reaches a network or an account.

Before the "before" run, the tests passed in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it, so the run can't score a false 100%. The new tests also pass on DuckDB 2.0.0.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `engines/snowflake_credits.py` | test_snowflake_credits (+ test_snowflake_credits_mut678) | 81 of 81 (77 + 4) | 60 / 21 | **74.1%** | 59/77 → 76/77 | 1/4 → 4/4 | 80 / 1 | **98.8%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- By default the read covers 7 days and 500 rows. The query asks for one row more than the limit, so it can tell when the list was cut.
- Both ends of each range are allowed: 1 and 31 days, and 1 and 5,000 rows. 5,001 rows is refused.
- The statement runs with a 120-second timeout and is followed for 30 seconds more (150).
- A blank or missing figure counts as 0 credits. The row is kept, not dropped.
- Figures are rounded to six places, and a day is cut to ten characters.
- Exactly the limit of rows isn't "more", and the note doesn't say the list was cut.
- The result names the account.
- A refusal about ACCOUNT_USAGE is recognised by Snowflake's code alone (002003 with no "not authorized" in the text). It is also recognised by its words alone ("not authorized", or "Insufficient privileges") under another code. When neither the code nor the words match, the error stays as it was.
- A long role name is cut to 120 characters in both places the refusal names it.
- These tests are in `test_snowflake_credits_mut678.py`.

### Mutants left, and why

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `engines/snowflake_credits.py` | 192 | `one_line(note, 1200)` to `1201` | Equivalent: the longest note the function can build is about 900 characters. That is with a 300-character warehouse name (the most `_text` keeps), the "only the newest" sentence, and the "left out" sentence. So the note is never cut. |
