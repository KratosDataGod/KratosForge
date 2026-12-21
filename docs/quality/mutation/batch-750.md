# Mutation testing, batch 750

A re-score of `duckdb_nul.py` on today's `main`. It keeps SQL text holding a NUL character from reaching DuckDB, which on 1.x reads only up to it: a NUL in a plain string is written as CHR(0), any other NUL is refused, and DuckDB's own entry points are wrapped so no path skips it. It was last scored in batch 489 at **92.4%** (kinds all, all 92 mutants), with 7 left: 5 equivalent and 2 not reached on DuckDB 1.5.6. The module hasn't changed on `main` since batch 489. Since then, #3407 added test_duckdb_nul_cov8, which tests `_literal_end` directly, so it was added to the set.

The run was at `main` 6b421d441 (2026-12-06), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 92 mutants, so all of them ran. The test set was batch 489's (test_sql_nul_guard and its test_duckdb_nul_mutation_b) and test_duckdb_nul_cov8. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `duckdb_nul.py` | test_sql_nul_guard, test_duckdb_nul_mutation_b, test_duckdb_nul_cov8 | 92 of 92 (85 + 7) | 88 / 4 | **95.7%** | 83/85 → 83/85 | 5/7 → 5/7 | 88 / 4 | **95.7%** | 4 equivalent |

No bugs were found. No new tests were needed. The three line 65 and 72 mutants that batch 489 left are now killed by test_duckdb_nul_cov8, which calls `_literal_end` on an unclosed string and checks it gives -1. So batch 489's "not reached on DuckDB 1.5.6" for the `return None` and `<=` mutants no longer holds. Its "equivalent" for line 72's `-1` to `-0` holds for `guard`, which still refuses either way, but the direct test now tells them apart.

### What the survivors were, and the tests that now kill them

- **duckdb_nul.py**: no new tests needed. The four survivors are four that batch 489 found equivalent.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `duckdb_nul.py` | 94 | `else -1` to `else -0` for the start before the first token | Equivalent, as batch 489 said: there is then no kind, so the end is -1 and the NUL is refused either way. |
| `duckdb_nul.py` | 96 | `else -1` to `else -0` for the end of a token that isn't a plain string | Equivalent, as batch 489 said: the end is only used in `start < at < end`, and `at` is never below 0, so 0 refuses just as -1 does. |
| `duckdb_nul.py` | 97 | `start < at` to `start <= at` | Equivalent, as batch 489 said: a plain string's start is its opening quote, never the NUL's stand-in. |
| `duckdb_nul.py` | 97 | `at < end` to `at <= end` | Equivalent, as batch 489 said: the end is the closing quote, never the stand-in. |
